"""
benchmark/rerankers.py
Compares rerankers: every one sorts the same passages for the same questions.

    uv run python -m benchmark prepare
    uv run python -m benchmark.rerankers cross-encoder/ms-marco-MiniLM-L-6-v2 BAAI/bge-reranker-v2-m3

The passages come from Proofcrow's own search with the small embedder, so the
comparison needs no server and leaves only one thing to differ.
"""

import argparse
import json
import random
import statistics
import time
from pathlib import Path

from benchmark.question_set import proves, read_all
from benchmark.scoring import in_top

FOUND = 30  # passages to sort. Proofcrow gives its reranker the best 20 of them
DEPTHS = (1, 3, 10)


def candidates() -> list[dict]:
    """For every question that can be answered, the passages that search finds for it."""
    from benchmark import run

    questions = [q for q in read_all() if q.answerable]
    run.set_up([])
    run.use_small_embedder()
    run.build(list(dict.fromkeys(q.collection for q in questions)))
    from app.retriever import HybridRetriever

    made = []
    for q in questions:
        search = HybridRetriever(f"benchmark_{q.collection}")
        passages = search.retrieve(q.ask, FOUND, FOUND, FOUND, rerank=False)
        made.append({
            "id": q.id, "ask": q.ask, "parts": len(q.proof), "texts": [p.about_and_text for p in passages],
            "proves": [sorted(proves(p.source, p.file, p.text, q)) for p in passages],
        })
    return made


class CrossEncoder:
    """Reads the question and a passage together."""

    def __init__(self, name: str, length: int) -> None:
        from sentence_transformers import CrossEncoder

        self.model = CrossEncoder(name, max_length=length, model_kwargs={"dtype": "float32"})

    def score(self, question: str, texts: list[str]) -> list[float]:
        return self.model.predict([(question, text) for text in texts], batch_size=8, show_progress_bar=False).tolist()


class LateInteraction:
    """Compares the words of the question with the words of a passage, each read on its own."""

    def __init__(self, name: str, length: int) -> None:
        from sentence_transformers import MultiVectorEncoder

        self.model = MultiVectorEncoder(name, model_kwargs={"dtype": "float32"})

    def score(self, question: str, texts: list[str]) -> list[float]:
        asked = self.model.encode_query([question], show_progress_bar=False)
        read = self.model.encode_document(texts, batch_size=8, show_progress_bar=False)
        return self.model.similarity(asked, read)[0].tolist()


def places(found: dict, order: list[int]) -> list[int | None]:
    """For each part of the proof, the place of the first passage in this order that holds it."""
    first: list[int | None] = [None] * found["parts"]
    for place, number in enumerate(order, 1):
        for part in found["proves"][number]:
            first[part] = first[part] or place
    return first


def measure(name: str, found: list[dict], length: int, minutes: float) -> dict:
    """Sort the passages of every question, until the time is up."""
    reranker = (LateInteraction if "lateon" in name.lower() or "colbert" in name.lower() else CrossEncoder)(name, length)
    reranker.score(found[0]["ask"], found[0]["texts"][:2])  # so that loading isn't timed
    began, seconds, scores = time.perf_counter(), [], {}
    for question in found:
        if time.perf_counter() - began > minutes * 60:
            break
        start = time.perf_counter()
        scores[question["id"]] = [round(score, 5) for score in reranker.score(question["ask"], question["texts"])]
        seconds.append((time.perf_counter() - start) / max(1, len(question["texts"])) * 20)
    return {"scores": scores, "seconds_for_20": round(statistics.median(seconds), 2)}


def show(name: str, found: list[dict], scores: dict[str, list[float]] | None, among: int) -> None:
    """One line of the table. Without scores, the order that the search itself gave."""
    asked = [f for f in found if scores is None or f["id"] in scores]
    ranks = []
    for f in asked:
        numbers = range(min(among, len(f["texts"])))
        ranks.append(places(f, sorted(numbers, key=lambda n, f=f: -scores[f["id"]][n]) if scores else list(numbers)))
    cells = "".join(f"{100 * statistics.mean(in_top(r, depth) for r in ranks):>8.1f}" for depth in DEPTHS)
    print(f"{name:<52}{among:>6}{cells}{len(asked):>11}")


def main(arguments: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Compare rerankers on the benchmark's questions")
    parser.add_argument("names", nargs="+")
    parser.add_argument("--length", type=int, default=1024, help="tokens of the question and the passage together")
    parser.add_argument("--minutes", type=float, default=240, help="stop asking after this long")
    parser.add_argument("--save", type=Path, help="keep every score in this file")
    args = parser.parse_args(arguments)

    found = candidates()
    random.Random(4).shuffle(found)  # a run that stops early has still asked a bit of everything
    made = {name: measure(name, found, args.length, args.minutes) for name in args.names}
    print(f"\n{'':<52}{'among':>6}" + "".join(f"{f'top {depth}':>8}" for depth in DEPTHS) + f"{'questions':>11}")
    for among in (20, FOUND):
        show("no reranker", found, None, among)
        for name, one in made.items():
            show(name, found, one["scores"], among)
    for name, one in made.items():
        print(f"{name} needs {one['seconds_for_20']} s for a question and 20 passages")
    if args.save:
        args.save.write_text(json.dumps(made), encoding="utf-8")


if __name__ == "__main__":
    main()
