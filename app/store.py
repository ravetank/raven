"""
app/store.py
Keeps the passages, and knows which folders make up a collection.

In the data folder there are:
  passages/       LanceDB: a table for each embedder with every passage and its vector, and one with the facts
  library.db      SQLite: which folders a collection has, and which table each folder is in
  unfinished.db   what an ingest that isn't done yet has made so far
  facts.db        what a model found in each passage it read for facts

A folder changes in a single commit. Until then questions are answered from
what was there before, so an ingest that is stopped changes nothing, and the
next one goes on with what was made already. Proofcrow sees a commit
straight away, also when another program made it.
"""

import contextlib
import functools
import hashlib
import itertools
import json
import os
import sqlite3
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

os.environ.setdefault("LANCEDB_LOG", "error")  # it reports on its own inner workings otherwise

import lancedb  # noqa: E402
import numpy as np  # noqa: E402
import pyarrow as pa  # noqa: E402
from lancedb.index import FTS, IvfRq  # noqa: E402
from lancedb.query import MatchQuery  # noqa: E402

from app.errors import ProofcrowError  # noqa: E402
from config.settings import DATA_DIR  # noqa: E402

EVERYTHING = "all"  # the name that searches every collection
LAYOUT = 2  # raise this when the columns change
WRITE_AT_ONCE = 1000  # passages per batch
# From this many passages on, comparing a question with every vector takes too long.
INDEX_FROM = 20_000
# A question may still be reading what was there before a commit, but not for this long.
KEEP_OLD = timedelta(minutes=10)
KEEP_UNFINISHED = timedelta(days=7)


@dataclass
class Passage:
    """A piece of a document, with what is known about the document."""
    id: str
    source: str   # the folder under data/raw
    file: str     # the document's path in that folder
    version: str  # changes whenever the document does
    number: int   # its place in the document
    text: str
    about: str = ""  # its document's title, its headings and a note, which say what the text is about
    details: dict = field(default_factory=dict)  # title, link and whatever else a collector noted
    score: float = 0.0  # how well it fits, as whatever judged it last says

    @property
    def about_and_text(self) -> str:
        """What the embedder, the keyword search and the reranker go by."""
        return f"{self.about}\n\n{self.text}" if self.about else self.text


@dataclass
class Fact:
    """One thing that a passage says about something, with the words that say so."""
    passage: str  # the id of the passage
    source: str
    file: str
    key: str      # the name in `about` as it is compared with others
    about: str
    version: str  # what it holds for, such as "firmware 2.1", or nothing
    what: str
    value: str
    date: str     # 2026, 2026-03 or 2026-03-14, or nothing
    quote: str

    @property
    def id(self) -> str:
        return hashlib.sha256(json.dumps(list(vars(self).values())).encode()).hexdigest()[:32]

    @property
    def as_text(self) -> str:
        """What the embedder, the keyword search and the reranker go by."""
        about = ", ".join(filter(None, (self.about, self.version, self.date)))
        return f"{about}: {self.what}: {self.value}"

    @property
    def as_row(self) -> str:
        """What the answering model reads."""
        cells = (self.about, self.version, self.what, self.value, self.date, " ".join(self.quote.split()))
        return f"| {' | '.join(cell.replace('|', '/') for cell in cells)} |"


# ── the library ────────────────────────────────────────────────────────────────

@contextlib.contextmanager
def _sqlite(name: str, tables: str) -> Iterator[sqlite3.Connection]:
    """An SQLite file, for one piece of work that happens completely or not at all."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with contextlib.closing(sqlite3.connect(DATA_DIR / name, timeout=30)) as opened:
        opened.executescript(tables)
        with opened:
            yield opened


def _library():
    return _sqlite("library.db", """
        CREATE TABLE IF NOT EXISTS folders (
            name TEXT PRIMARY KEY, embedder TEXT NOT NULL, passages_in TEXT NOT NULL, passages INTEGER NOT NULL,
            updated TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS collections (
            name TEXT NOT NULL, folder TEXT NOT NULL REFERENCES folders (name), PRIMARY KEY (name, folder)
        );
        CREATE TABLE IF NOT EXISTS set_aside (
            name TEXT NOT NULL, folder TEXT NOT NULL, since TEXT NOT NULL, PRIMARY KEY (name, folder)
        );
    """)


IN_USE = "name IN (SELECT folder FROM collections)"  # not only in a collection that was set aside


def sizes() -> dict[str, int]:
    """Every collection, with its number of passages."""
    with _library() as library:
        return dict(library.execute(
            "SELECT collections.name, SUM(passages) FROM collections JOIN folders ON folders.name = folder "
            "GROUP BY collections.name ORDER BY collections.name"
        ).fetchall())


def folders(embedder: str) -> list[str]:
    """The folders that this embedder has read."""
    with _library() as library:
        return [name for name, in library.execute(f"SELECT name FROM folders WHERE embedder = ? AND {IN_USE} ORDER BY name", (embedder,))]


def old_collections() -> list[str]:
    """The collections in a database from before Proofcrow moved to LanceDB."""
    path = DATA_DIR / "chroma" / "chroma.sqlite3"
    if not path.exists():
        return []
    try:
        with contextlib.closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as opened:
            return [name for name, in opened.execute("SELECT name FROM collections ORDER BY name")]
    except sqlite3.Error:
        return []


def _folders_of(collection: str) -> list[tuple[str, str, str]]:
    """The folders in a collection, or in several with commas between them: their name, embedder and table."""
    names = collection.split(",")
    with _library() as library:
        if collection == EVERYTHING:
            return library.execute(f"SELECT name, embedder, passages_in FROM folders WHERE {IN_USE} ORDER BY name").fetchall()
        return library.execute(
            "SELECT DISTINCT folders.name, embedder, passages_in FROM folders JOIN collections ON folder = folders.name "
            f"WHERE collections.name IN ({', '.join('?' * len(names))}) ORDER BY folders.name", names,
        ).fetchall()


def embedders() -> dict[str, str]:
    """Which embedder read each folder."""
    with _library() as library:
        return dict(library.execute(f"SELECT name, embedder FROM folders WHERE {IN_USE}").fetchall())


# ── the passages ───────────────────────────────────────────────────────────────

@functools.cache
def _database() -> lancedb.DBConnection:
    path = DATA_DIR / "passages"
    path.mkdir(parents=True, exist_ok=True)
    # Zero means that every read looks for commits by other programs first.
    return lancedb.connect(path, read_consistency_interval=timedelta(0))


def _tables() -> list[str]:
    return list(_database().list_tables(limit=10_000).tables)


def _table_for(embedder: str, size: int) -> lancedb.table.Table:
    """The table for the vectors of an embedder, made if it isn't there."""
    name = f"passages_{hashlib.sha256(f'{LAYOUT} {embedder} {size}'.encode()).hexdigest()[:12]}"
    table = _database().create_table(name, exist_ok=True, schema=pa.schema([
        ("id", pa.string()), ("source", pa.string()), ("file", pa.string()), ("version", pa.string()),
        ("number", pa.int32()), ("text", pa.string()), ("about", pa.string()), ("words", pa.string()),
        ("details", pa.string()), ("vector", pa.list_(pa.float32(), size)),
    ]))
    if not table.list_indices():
        table.create_index("words", config=FTS(
            base_tokenizer="icu/split",  # knows where words begin in every language
            stem=True, remove_stop_words=False,
        ))
        table.create_index("source", config=lancedb.index.Bitmap())
    return table


def _from(folders: Iterable[str]) -> str:
    """The condition that a passage is from one of these folders."""
    return f"source IN ({', '.join(map(_quoted, folders))})"


def _quoted(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


class Collection:
    """What a collection holds at one moment. A commit made meanwhile doesn't change it."""

    def __init__(self, name: str, embedder: str) -> None:
        folders = _folders_of(name)
        while True:
            if not folders:
                raise ProofcrowError(f"There is no collection named '{name}'.", 404, "collection_not_found")
            if others := sorted({other for _, other, _ in folders} - {embedder}):
                stale = ", ".join(folder for folder, other, _ in folders if other != embedder)
                raise ProofcrowError(
                    f"These folders were read with the embedder '{', '.join(others)}', and Proofcrow now uses "
                    f"'{embedder}': {stale}. The two can't be compared. Ingest them again with "
                    "proofcrow ingest, or set EMBED_MODEL back.", 409, "embedder_changed",
                )
            if len({place for _, _, place in folders}) > 1:
                raise ProofcrowError(
                    f"The embedder '{embedder}' has changed the size of its vectors, and only some folders were read "
                    "again since. Do the rest with: proofcrow ingest --reset", 409, "embedder_changed",
                )
            self._table = _database().open_table(folders[0][2])
            self._table.checkout(self._table.version)
            # An ingest may have moved a folder to another table between the two looks.
            now = _folders_of(name)
            if now == folders:
                break
            folders = now
        self._here = _from(folder for folder, _, _ in folders)
        self._facts = _facts_for(embedder, self._table.schema.field("vector").type.list_size, make=False)

    def by_meaning(self, vector: list[float], limit: int) -> list[Passage]:
        found = self._table.search(vector, vector_column_name="vector").distance_type("cosine")
        return self._read(found.nprobes(40).refine_factor(5), limit, "_distance")

    def by_words(self, words: str, limit: int) -> list[Passage]:
        return self._read(self._table.search(MatchQuery(words, "words"), query_type="fts"), limit, "_score")

    def around(self, passages: list[Passage], distance: int) -> list[Passage]:
        """These passages, with the ones up to this far before and after them in the same document."""
        wanted: dict[tuple[str, str, str], set[int]] = {}
        for p in passages:
            numbers = wanted.setdefault((p.source, p.file, p.version), set())
            numbers.update(range(max(0, p.number - distance), p.number + distance + 1))
        conditions = [
            f"(source = {_quoted(source)} AND file = {_quoted(file)} AND version = {_quoted(version)} "
            f"AND number IN ({', '.join(map(str, sorted(numbers)))}))"
            for (source, file, version), numbers in wanted.items()
        ]
        return self._read(self._table.search(), None, where=" OR ".join(conditions)) if wanted else []

    def by_id(self, ids: list[str]) -> list[Passage]:
        """These passages, for as far as they are still there."""
        wanted = ", ".join(map(_quoted, dict.fromkeys(ids)))
        return self._read(self._table.search(), None, where=f"id IN ({wanted})") if ids else []

    def everything(self) -> list[Passage]:
        """Every passage, in no particular order."""
        return self._read(self._table.search(), None)

    @property
    def has_facts(self) -> bool:
        return self._facts is not None

    def facts_by_meaning(self, vector: list[float], limit: int, about: list[str] | None = None) -> list[Fact]:
        """The facts that fit best, if there are any. `about` names the things they have to be about."""
        if not self.has_facts:
            return []
        where = f"{self._here} AND key IN ({', '.join(map(_quoted, about))})" if about else self._here
        found = self._facts.search(vector, vector_column_name="vector").distance_type("cosine")
        return _facts_in(found.where(where, prefilter=True), limit, "_distance")

    def facts_by_words(self, words: str, limit: int) -> list[Fact]:
        if not self.has_facts:
            return []
        found = self._facts.search(MatchQuery(words, "words"), query_type="fts")
        return _facts_in(found.where(self._here, prefilter=True), limit, "_score")

    def names(self) -> list[str]:
        """Everything that there are facts about."""
        if not self.has_facts:
            return []
        return sorted({row["key"] for row in self._facts.search().where(self._here).select(["key"]).limit(None).to_list()})

    def _read(self, search, limit: int | None, *order: str, where: str = "") -> list[Passage]:
        columns = ["id", "source", "file", "version", "number", "text", "about", "details"]
        rows = search.where(f"{self._here} AND ({where})" if where else self._here, prefilter=True).select([*columns, *order]).limit(limit).to_list()
        how_good = (lambda row: 1.0 - row["_distance"]) if "_distance" in order else (lambda row: row.get("_score", 0.0))
        return [Passage(**{c: row[c] for c in columns[:-1]}, details=json.loads(row["details"]), score=how_good(row)) for row in rows]


# ── changing what is stored ────────────────────────────────────────────────────

def _place_of(folder: str, embedder: str) -> str | None:
    """The table a folder is in, if this embedder read it."""
    with _library() as library:
        place = library.execute(
            "SELECT passages_in FROM folders WHERE name = ? AND embedder = ?", (folder, embedder)
        ).fetchone()
    return place[0] if place else None


def stored(folder: str, embedder: str) -> dict[str, dict[str, list[str]]]:
    """What is there from a folder: {file: {version: [ids]}}. Empty when another embedder read it."""
    found: dict[str, dict[str, list[str]]] = {}
    if place := _place_of(folder, embedder):
        rows = _database().open_table(place).search().where(_from([folder])).select(["id", "file", "version"])
        for row in rows.limit(None).to_list():
            found.setdefault(row["file"], {}).setdefault(row["version"], []).append(row["id"])
    return found


def counts(folder: str, embedder: str) -> dict[str, int]:
    """How many passages each document of a folder has."""
    if not (place := _place_of(folder, embedder)):
        return {}
    rows = _database().open_table(place).search().where(_from([folder])).select(["file"]).limit(None).to_arrow()
    return {each["values"]: each["counts"] for each in rows["file"].value_counts().to_pylist()}


def replace_folder(folder: str, embedder: str, staying: list[str], new: Iterator[tuple[Passage, bytes]]) -> None:
    """
    Make a folder hold the passages named in `staying` and the new ones, and
    nothing else, in one commit. Each new passage comes with its vector.
    """
    first = next(new, None)
    if first:
        table = _table_for(embedder, len(first[1]) // 4)
        new = itertools.chain([first], new)
    else:
        table = _database().open_table(_place_of(folder, embedder))
    if staying and table.name != _place_of(folder, embedder):
        raise ProofcrowError(
            f"The embedder '{embedder}' now makes vectors of another size than before. Read the whole folder "
            f"again with: proofcrow ingest --corpus {folder} --reset", 409, "embedder_changed",
        )
    size = table.schema.field("vector").type.list_size
    count = 0

    def batches() -> Iterator[pa.RecordBatch]:
        nonlocal count
        for start in range(0, len(staying), WRITE_AT_ONCE):
            some = staying[start:start + WRITE_AT_ONCE]
            count += len(some)
            row = {name: pa.nulls(len(some), table.schema.field(name).type) for name in table.schema.names}
            row |= {"id": pa.array(some), "vector": _vectors(bytes(4 * size * len(some)), size)}
            yield pa.record_batch(row, schema=table.schema)
        for some in _by(WRITE_AT_ONCE, new):
            count += len(some)
            passages = [passage for passage, _ in some]
            yield pa.record_batch([
                pa.array([p.id for p in passages]), pa.array([p.source for p in passages]),
                pa.array([p.file for p in passages]), pa.array([p.version for p in passages]),
                pa.array([p.number for p in passages], pa.int32()), pa.array([p.text for p in passages]),
                pa.array([p.about for p in passages]), pa.array([p.about_and_text for p in passages]),
                pa.array([json.dumps(p.details, ensure_ascii=False) for p in passages]),
                _vectors(b"".join(vector for _, vector in some), size),
            ], schema=table.schema)

    # A staying passage only has its id here, so it is matched and left as it is.
    table.merge_insert("id").when_matched_update_all(where="source.version IS NOT NULL").when_not_matched_insert_all() \
        .when_not_matched_by_source_delete(_from([folder])) \
        .execute(pa.RecordBatchReader.from_batches(table.schema, batches()))
    with _library() as library:
        library.execute("INSERT OR REPLACE INTO folders VALUES (?, ?, ?, ?, ?)", (
            folder, embedder, table.name, count, datetime.now(timezone.utc).isoformat(timespec="seconds"),
        ))


def _vectors(data: bytes, size: int) -> pa.Array:
    return pa.FixedSizeListArray.from_arrays(pa.array(np.frombuffer(data, dtype=np.float32)), size)


def _by(size: int, items: Iterable) -> Iterator[list]:
    some = []
    for item in items:
        some.append(item)
        if len(some) == size:
            yield some
            some = []
    if some:
        yield some


def add_to_collection(collection: str, folder: str) -> None:
    with _library() as library:
        library.execute("INSERT OR IGNORE INTO collections VALUES (?, ?)", (collection, folder))


def collections_with(folder: str) -> list[str]:
    """The collections that a folder is in."""
    with _library() as library:
        return [name for name, in library.execute("SELECT name FROM collections WHERE folder = ? ORDER BY name", (folder,))]


def folders_in(collection: str) -> list[str]:
    """The folders that make up a collection."""
    with _library() as library:
        return [folder for folder, in library.execute("SELECT folder FROM collections WHERE name = ? ORDER BY folder", (collection,))]


def set_aside(collection: str) -> None:
    """Take a collection away in a way that can be undone: nothing finds it, and everything of it is still there."""
    with _library() as library:
        library.execute("INSERT OR REPLACE INTO set_aside SELECT name, folder, ? FROM collections WHERE name = ?",
                        (datetime.now(timezone.utc).isoformat(timespec="seconds"), collection))
        library.execute("DELETE FROM collections WHERE name = ?", (collection,))


def bring_back(collection: str) -> bool:
    """Undo that. False when it is gone for good."""
    with _library() as library:
        library.execute("INSERT OR IGNORE INTO collections SELECT name, folder FROM set_aside WHERE name = ?", (collection,))
        return library.execute("DELETE FROM set_aside WHERE name = ?", (collection,)).rowcount > 0


def aside() -> dict[str, str]:
    """The collections that were set aside, with the moment."""
    with _library() as library:
        return dict(library.execute("SELECT name, MAX(since) FROM set_aside GROUP BY name").fetchall())


def updated(collection: str) -> str:
    """When something in it changed last."""
    with _library() as library:
        return library.execute("SELECT COALESCE(MAX(updated), '') FROM folders JOIN collections ON folder = folders.name "
                               "WHERE collections.name = ?", (collection,)).fetchone()[0]


def forget_collection(collection: str) -> list[str]:
    """
    Take a collection away, with the passages and facts of its folders. A
    folder that is in another collection too stays. Returns the ones that went.
    """
    with _library() as library:
        inside = [folder for folder, in library.execute("SELECT folder FROM collections WHERE name = ?", (collection,)).fetchall()]
        library.execute("DELETE FROM collections WHERE name = ?", (collection,))
        still = {folder for folder, in library.execute("SELECT folder FROM collections UNION SELECT folder FROM set_aside")}
        gone = sorted(set(inside) - still)
        library.executemany("DELETE FROM folders WHERE name = ?", [(folder,) for folder in gone])
    tidy()
    for folder in gone:
        forget_read(folder, keep=set())
    return gone


def tidy() -> None:
    """
    Take new passages into the indexes, remove what no folder uses any more,
    and give its room on the disk back.
    """
    with _library() as library:
        places = library.execute("SELECT name, passages_in FROM folders").fetchall()
    for name in _tables():
        if name.startswith("facts_"):
            table = _database().open_table(name)
            table.delete(f"NOT ({_from(folder for folder, _ in places)})" if places else "true")
            table.optimize(cleanup_older_than=KEEP_OLD)
            continue
        here = [folder for folder, place in places if place == name]
        if not here:
            _database().drop_table(name)
            continue
        table = _database().open_table(name)
        if table.count_rows(gone := f"NOT ({_from(here)})"):
            table.delete(gone)
        if table.count_rows() >= INDEX_FROM and not any(index.columns == ["vector"] for index in table.list_indices()):
            table.create_index("vector", config=IvfRq(distance_type="cosine"))
        table.optimize(cleanup_older_than=KEEP_OLD)


# ── facts ──────────────────────────────────────────────────────────────────────

FACT = list(Fact.__dataclass_fields__)


def _facts_for(embedder: str, size: int, make: bool = True) -> lancedb.table.Table | None:
    """The table for the facts whose vectors an embedder made."""
    name = f"facts_{hashlib.sha256(f'{LAYOUT} {embedder} {size}'.encode()).hexdigest()[:12]}"
    if name not in _tables():
        if not make:
            return None
        _database().create_table(name, exist_ok=True, schema=pa.schema([
            ("id", pa.string()), *((column, pa.string()) for column in FACT), ("words", pa.string()),
            ("vector", pa.list_(pa.float32(), size)),
        ]))
    table = _database().open_table(name)
    if make and not table.list_indices():
        table.create_index("words", config=FTS(base_tokenizer="icu/split", stem=True, remove_stop_words=False))
    return table


def _facts_in(search, limit: int | None, *order: str) -> list[Fact]:
    return [Fact(**{c: row[c] for c in FACT}) for row in search.select([*FACT, *order]).limit(limit).to_list()]


def passages_of(folder: str, embedder: str) -> list[Passage]:
    """Every passage of a folder, in the order of its documents."""
    place = _place_of(folder, embedder)
    if place is None:
        return []
    columns = ["id", "source", "file", "version", "number", "text", "about", "details"]
    rows = _database().open_table(place).search().where(_from([folder])).select(columns).limit(None).to_list()
    found = [Passage(**{**row, "details": json.loads(row["details"])}) for row in rows]
    return sorted(found, key=lambda passage: (passage.file, passage.number))


def _size_in(folder: str, embedder: str) -> int | None:
    """How long the vectors of a folder are."""
    place = _place_of(folder, embedder)
    return _database().open_table(place).schema.field("vector").type.list_size if place else None


def facts_of(folder: str, embedder: str) -> list[Fact]:
    size = _size_in(folder, embedder)
    table = _facts_for(embedder, size, make=False) if size else None
    return _facts_in(table.search().where(_from([folder])), None) if table else []


def replace_facts(folder: str, embedder: str, staying: list[str], new: list[tuple[Fact, bytes]]) -> None:
    """Make a folder have the facts named in `staying` and the new ones, and no others."""
    size = _size_in(folder, embedder)
    table = _facts_for(embedder, size, make=bool(new)) if size else None
    if table is None:
        return
    kept = f" AND id NOT IN ({', '.join(map(_quoted, staying))})" if staying else ""
    facts = [fact for fact, _ in new]
    rows = pa.record_batch([
        pa.array([f.id for f in facts], pa.string()),
        *(pa.array([getattr(f, column) for f in facts], pa.string()) for column in FACT),
        pa.array([f"{f.as_text} {f.quote}" for f in facts], pa.string()),
        _vectors(b"".join(vector for _, vector in new), size),
    ], schema=table.schema)
    table.merge_insert("id").when_matched_update_all().when_not_matched_insert_all() \
        .when_not_matched_by_source_delete(_from([folder]) + kept).execute(rows)
    table.optimize(cleanup_older_than=KEEP_OLD)


def _facts_read():
    return _sqlite("facts.db", """
        CREATE TABLE IF NOT EXISTS read (folder TEXT NOT NULL, mark TEXT NOT NULL, facts TEXT NOT NULL, PRIMARY KEY (folder, mark));
    """)


def read_for_facts(folder: str) -> dict[str, list[dict]]:
    """What a model listed for every passage it has read, by the mark of the passage."""
    with _facts_read() as opened:
        rows = opened.execute("SELECT mark, facts FROM read WHERE folder = ?", (folder,)).fetchall()
    return {mark: json.loads(facts) for mark, facts in rows}


def keep_read(folder: str, mark: str, facts: list[dict]) -> None:
    with _facts_read() as opened:
        opened.execute("INSERT OR REPLACE INTO read VALUES (?, ?, ?)", (folder, mark, json.dumps(facts, ensure_ascii=False)))


def forget_read(folder: str, keep: set[str]) -> None:
    """Forget passages that aren't there any more."""
    with _facts_read() as opened:
        marks = [mark for mark, in opened.execute("SELECT mark FROM read WHERE folder = ?", (folder,)).fetchall()]
        opened.executemany("DELETE FROM read WHERE folder = ? AND mark = ?", [(folder, m) for m in marks if m not in keep])


# ── work of an ingest that isn't done ──────────────────────────────────────────

def _unfinished():
    return _sqlite("unfinished.db", "CREATE TABLE IF NOT EXISTS work (key TEXT PRIMARY KEY, result BLOB, made TEXT);")


def keep(work: dict[str, bytes]) -> None:
    """Keep what took long to make, such as vectors, in case the ingest is stopped."""
    now = datetime.now(timezone.utc)
    with _unfinished() as opened:
        opened.execute("DELETE FROM work WHERE made < ?", ((now - KEEP_UNFINISHED).isoformat(),))
        opened.executemany("INSERT OR REPLACE INTO work VALUES (?, ?, ?)",
                           [(key, result, now.isoformat()) for key, result in work.items()])


def kept(keys: list[str]) -> dict[str, bytes]:
    """What is there already of this work."""
    found = {}
    with _unfinished() as opened:
        for some in _by(500, keys):
            marks = ", ".join("?" * len(some))
            found.update(opened.execute(f"SELECT key, result FROM work WHERE key IN ({marks})", some).fetchall())
    return found


def forget_unfinished() -> None:
    (DATA_DIR / "unfinished.db").unlink(missing_ok=True)
