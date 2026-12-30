"""
benchmark/stores.py
Compares places to keep passages: how fast they take them in and find them, how
often they find the right ones, and how much disk they need.

    uv run python -m benchmark.stores lancedb
    uv pip install chromadb sqlite-vec      # the others don't come with Proofcrow
    uv run --no-sync python -m benchmark.stores chroma sqlite

The vectors are made up, in a way that has the same shape as real ones: many
documents about a few hundred subjects. The words follow how often words are
used in real text. Every store gets the same passages and questions.
"""

import argparse
import json
import shutil
import statistics
import tempfile
import time
from pathlib import Path

import numpy as np

SIZE = 1024  # numbers in a vector, as Proofcrow's embedder makes
FOLDERS = 20
QUESTIONS = 200
WANTED = 20  # passages per question


class Passages:
    def __init__(self, count: int) -> None:
        chance = np.random.default_rng(8)
        spread = chance.normal(size=(40, SIZE)).astype(np.float32)
        subjects = chance.normal(size=(300, 40)).astype(np.float32) * 1.5

        def vectors(number: int) -> np.ndarray:
            places = subjects[chance.integers(0, 300, number)] + chance.normal(size=(number, 40)).astype(np.float32)
            made = places @ spread + chance.normal(size=(number, SIZE)).astype(np.float32) * 0.8
            return made / np.linalg.norm(made, axis=1, keepdims=True)

        self.vectors, self.questions = vectors(count), vectors(QUESTIONS)
        words = [f"{a}{b}{c}" for a in "bdfgklmnprst" for b in ("a", "ei", "o", "u") for c in
                 ("ck", "ll", "mber", "nd", "rst", "ttle", "x", "ph", "gger", "dow", "sh", "vel")]
        often = 1 / np.arange(1, len(words) + 1)
        picked = chance.choice(len(words), (count, 80), p=often / often.sum())
        self.texts = [" ".join(words[i] for i in row) for row in picked]
        self.searches = [" ".join(words[i] for i in chance.choice(len(words), 5, p=often / often.sum()))
                         for _ in range(QUESTIONS)]
        self.folders = [f"folder {n % FOLDERS}" for n in range(count)]
        self.ids = [str(n) for n in range(count)]


class LanceDB:
    """Proofcrow's own storage."""

    def __init__(self, home: Path, passages: Passages) -> None:
        from config import settings

        settings.DATA_DIR = home
        from app import store

        self.store = store
        for folder in range(FOLDERS):
            name = f"folder {folder}"
            store.replace_folder(name, "test", [], iter([
                (store.Passage(passages.ids[n], name, f"{n // 10}.md", "1", n % 10, passages.texts[n]),
                 passages.vectors[n].tobytes()) for n in range(folder, len(passages.ids), FOLDERS)
            ]))
            store.add_to_collection(name, name)
        store.tidy()

    def by_meaning(self, vector: np.ndarray, folder: str = "") -> list[str]:
        return [p.id for p in self.store.Collection(folder or "all", "test").by_meaning(vector.tolist(), WANTED)]

    def by_words(self, words: str) -> list[str]:
        return [p.id for p in self.store.Collection("all", "test").by_words(words, WANTED)]


class Chroma:
    """What Proofcrow used before, with the same keyword index in memory."""

    def __init__(self, home: Path, passages: Passages) -> None:
        import chromadb

        self.passages = chromadb.PersistentClient(str(home)).create_collection("all", metadata={"hnsw:space": "cosine"})
        for start in range(0, len(passages.ids), 1000):
            some = slice(start, start + 1000)
            self.passages.add(ids=passages.ids[some], documents=passages.texts[some], embeddings=passages.vectors[some],
                              metadatas=[{"folder": folder} for folder in passages.folders[some]])

    def by_meaning(self, vector: np.ndarray, folder: str = "") -> list[str]:
        where = {"folder": folder} if folder else None
        return self.passages.query(query_embeddings=[vector.tolist()], n_results=WANTED, where=where)["ids"][0]

    by_words = None  # Chroma on your own PC can't rank by keyword


class SQLite:
    """SQLite with sqlite-vec for meaning and its own full-text search for words."""

    def __init__(self, home: Path, passages: Passages) -> None:
        import sqlite3

        import sqlite_vec

        self.database = sqlite3.connect(home / "passages.db")
        self.database.enable_load_extension(True)
        sqlite_vec.load(self.database)
        with self.database:
            self.database.execute(f"CREATE VIRTUAL TABLE vectors USING vec0 (id INTEGER PRIMARY KEY, folder TEXT, "
                                  f"vector FLOAT[{SIZE}] distance_metric=cosine)")
            self.database.execute("CREATE VIRTUAL TABLE words USING fts5 (text, tokenize='porter unicode61')")
            self.database.executemany("INSERT INTO vectors VALUES (?, ?, ?)", (
                (int(i), folder, vector.tobytes())
                for i, folder, vector in zip(passages.ids, passages.folders, passages.vectors, strict=True)))
            self.database.executemany("INSERT INTO words (rowid, text) VALUES (?, ?)",
                                      zip(map(int, passages.ids), passages.texts, strict=True))

    def by_meaning(self, vector: np.ndarray, folder: str = "") -> list[str]:
        where, values = ("AND folder = ?", (folder,)) if folder else ("", ())
        return [str(i) for i, in self.database.execute(
            f"SELECT id FROM vectors WHERE vector MATCH ? AND k = {WANTED} {where} ORDER BY distance",
            (vector.tobytes(), *values))]

    def by_words(self, words: str) -> list[str]:
        return [str(i) for i, in self.database.execute(
            f"SELECT rowid FROM words WHERE words MATCH ? ORDER BY rank LIMIT {WANTED}", (" OR ".join(words.split()),))]


STORES = {"lancedb": LanceDB, "chroma": Chroma, "sqlite": SQLite}


def measure(kind: str, passages: Passages, home: Path) -> dict[str, float]:
    began = time.perf_counter()
    store = STORES[kind](home, passages)
    result = {"take in, s": time.perf_counter() - began}

    def ask(name: str, questions, search, right) -> None:
        times, found = [], []
        search(questions[0])  # opening files the first time isn't timed
        for number, question in enumerate(questions):
            began = time.perf_counter()
            hits = search(question)
            times.append((time.perf_counter() - began) * 1000)
            if right:
                found.append(len(right(number) & set(hits)) / WANTED * 100)
        result[f"{name}, ms"] = statistics.median(times)
        result[f"{name}, slowest 5%, ms"] = statistics.quantiles(times, n=20)[-1]
        if right:
            result[f"{name}, right ones found, %"] = statistics.mean(found)

    def nearest(among: np.ndarray):
        closeness = passages.questions @ passages.vectors[among].T
        best = np.argpartition(-closeness, WANTED - 1, axis=1)[:, :WANTED]
        return lambda number: {passages.ids[i] for i in among[best[number]]}

    everything = np.arange(len(passages.ids))
    ask("meaning", passages.questions, store.by_meaning, nearest(everything))
    ask("meaning in one folder", passages.questions, lambda q: store.by_meaning(q, "folder 3"), nearest(everything[3::FOLDERS]))
    if store.by_words:
        ask("words", passages.searches, store.by_words, None)
    result["disk, MB"] = sum(file.stat().st_size for file in home.rglob("*") if file.is_file()) / 1e6
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="Compare places to keep passages")
    parser.add_argument("stores", nargs="+", choices=STORES)
    parser.add_argument("--passages", type=int, default=100_000)
    parser.add_argument("--save", type=Path, help="a file for the results")
    args = parser.parse_args()

    passages = Passages(args.passages)
    results = {}
    for kind in args.stores:
        home = Path(tempfile.mkdtemp(prefix=f"{kind}-"))
        try:
            results[kind] = {name: round(value, 1) for name, value in measure(kind, passages, home).items()}
        finally:
            shutil.rmtree(home, ignore_errors=True)
        print(f"\n{kind}, {args.passages:,} passages")
        for name, value in results[kind].items():
            print(f"  {name:45}{value:>10}", flush=True)
    if args.save:
        args.save.write_text(json.dumps(results, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
