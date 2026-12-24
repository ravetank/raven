"""
app/ingest.py
Reads the documents in a folder under data/raw/ into a ChromaDB collection.

Running it again is cheap. Files that haven't changed are left alone, a
changed file replaces its own passages, and a deleted file's passages go. If
it is stopped, the next run carries on where it left off.

Usage:
    uv run python -m app.ingest                          # ingest all raw subdirs
    uv run python -m app.ingest --corpus kwaroran_RisuAI # ingest one corpus
    uv run python -m app.ingest --collection my_name     # override collection name
    uv run python -m app.ingest --reset                  # embed everything again
"""

import argparse
import hashlib
import json
import logging
import re
import sys
from pathlib import Path

import chromadb
import tiktoken
from filelock import FileLock, Timeout
from llama_index.core import Document, SimpleDirectoryReader
from llama_index.core.node_parser import MarkdownNodeParser, SentenceSplitter
from llama_index.core.schema import MetadataMode, TextNode
from llama_index.vector_stores.chroma import ChromaVectorStore

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from config.settings import (
    ALLOWED_FOLDERS,
    CHUNK_OVERLAP,
    CHUNK_SIZE,
    DATA_DIR,
    DEFAULT_COLLECTION,
    EMBED_MODEL,
    RAW_DIR,
)
from app import store
from app.embedder import get_embedder
from app.errors import RavenError

# It warns about optional readers for other file types, once per file.
logging.getLogger("llama_index.core.readers.file.base").setLevel(logging.ERROR)

# Raise this when the way documents are split or stored changes, so that the
# next ingest does every file again.
PIPELINE_VERSION = 1

# Raven's own notes on each passage: where it came from, and which version of
# the file it belongs to. Neither the embedder nor the model sees them.
SOURCE, FILE, VERSION, PARTS = "raven_source", "raven_file", "raven_version", "raven_parts"
OWN_NOTES = [SOURCE, FILE, VERSION, PARTS]

READABLE = {".md", ".txt"}
COLLECTOR_NOTES = (".meta.json", ".captions.json", ".pages.json")  # what the collectors save beside a document

EMBED_AT_ONCE = 64    # passages collected before a round of embedding
WRITE_AT_ONCE = 1000  # passages per database write


# ── names ──────────────────────────────────────────────────────────────────────

def collection_for(corpus: str) -> str:
    """The collection a source folder belongs in, unless one is given."""
    name = corpus.lower().replace("-", "_")
    # map known corpus dirs to friendly names
    if "risuai" in name or "kwaroran" in name:
        return DEFAULT_COLLECTION
    return name


# ── reading files ──────────────────────────────────────────────────────────────

def source_folder(name: str) -> Path:
    """
    The folder under data/raw with this name. The name is looked up in the list
    of folders, never made into a path, so "../elsewhere" is just a name that
    doesn't exist.
    """
    folders = {folder.name: folder for folder in RAW_DIR.iterdir() if folder.is_dir()} if RAW_DIR.exists() else {}
    if name not in folders:
        known = f" Folders: {', '.join(sorted(folders))}." if folders else ""
        raise RavenError(f"There is no folder named '{name}' under data/raw.{known}", 404, "corpus_not_found")
    return folders[name]


def is_allowed(path: Path) -> bool:
    """Whether a path really is in data/raw or an allowed folder, once links are followed."""
    real = path.resolve()
    return any(real.is_relative_to(Path(folder).resolve()) for folder in (RAW_DIR, *ALLOWED_FOLDERS))


def find_files(corpus_dir: Path) -> list[Path]:
    """
    The documents in a folder and the folders in it, apart from hidden ones.
    A downloaded folder can hold links to private files elsewhere on the
    computer, so those are left out. Files Raven can't read are named.
    """
    files, unreadable = [], []
    for path in sorted(corpus_dir.rglob("*")):
        name = path.relative_to(corpus_dir)
        if any(part.startswith(".") for part in name.parts) or not path.is_file():
            continue
        if path.suffix.lower() not in READABLE:
            if not path.name.endswith(COLLECTOR_NOTES):
                unreadable.append(name.as_posix())
        elif is_allowed(path) and is_allowed(_sidecar(path)):
            files.append(path)
        else:
            print(f"  ! {name.as_posix()} was skipped, because it is a link to somewhere outside data/raw")
    if unreadable:
        print(f"  ! Raven can't read {len(unreadable)} of the files here: {', '.join(unreadable[:20])}"
              f"{' and more' if len(unreadable) > 20 else ''}")
        print("    preprocess.py turns PDFs and pictures into text. Other files have to be saved as .md or .txt first.")
    return files


def _sidecar(path: Path) -> Path:
    """The file that holds a document's title and link."""
    return path.parent / f"{path.stem}.meta.json"


def version_of(path: Path) -> str:
    """A mark that changes when the file, its title file or the settings do."""
    settings = json.dumps([PIPELINE_VERSION, EMBED_MODEL, CHUNK_SIZE, CHUNK_OVERLAP])
    digest = hashlib.sha256(settings.encode())
    for part in (path, _sidecar(path)):
        content = part.read_bytes() if part.exists() else b""
        digest.update(b"\0" + content.replace(b"\r\n", b"\n"))
    return digest.hexdigest()[:32]


def _sanitize_meta(meta: dict) -> dict:
    """
    ChromaDB only accepts str/int/float/None as metadata values.
    Convert lists to comma-separated strings, and anything else to text.
    """
    clean = {}
    for k, v in meta.items():
        if isinstance(v, (str, int, float)) or v is None:
            clean[k] = v
        elif isinstance(v, list):
            clean[k] = ", ".join(str(i) for i in v)
        else:
            clean[k] = str(v)
    return clean


def _read_sidecar(path: Path) -> dict:
    sidecar = _sidecar(path)
    if not sidecar.exists():
        return {}
    try:
        data = json.loads(sidecar.read_text(encoding="utf-8"))
    except ValueError as error:
        print(f"  ! {sidecar.name} can't be read, so {path.name} has no title or link: {error}")
        return {}
    return _sanitize_meta(data) if isinstance(data, dict) else {}


# ── splitting ──────────────────────────────────────────────────────────────────

def _count_tokens(text: str) -> int:
    # Use cl100k_base as a conservative token counter (nomic uses similar BPE)
    return len(tiktoken.get_encoding("cl100k_base").encode(text, disallowed_special=()))


def split_file(path: Path, source: str, file: str) -> list[TextNode]:
    """
    Split one document at its headings, then by length where a section is still
    too long. Each passage gets an id made from its place and the file's
    version, so the same file always gives the same ids. `file` is its path
    inside the source folder.
    """
    version = version_of(path)  # first, so that an edit made meanwhile is seen next time
    documents = SimpleDirectoryReader(input_files=[str(path)], encoding="utf-8").load_data()
    details = _read_sidecar(path)
    for document in documents:
        document.set_content(document.text.replace("\r\n", "\n"))
        document.metadata.update(details)

    splitter = SentenceSplitter(chunk_size=CHUNK_SIZE, chunk_overlap=CHUNK_OVERLAP)
    passages: list[TextNode] = []
    for node in MarkdownNodeParser().get_nodes_from_documents(documents):
        if _count_tokens(node.text) > CHUNK_SIZE:
            section = Document(text=node.text, metadata=node.metadata)
            pieces = splitter.get_nodes_from_documents([section])
            for piece in pieces:
                piece.metadata.update(node.metadata)
            passages.extend(pieces)
        else:
            passages.append(node)
    passages = [passage for passage in passages if passage.text.strip()]

    for number, passage in enumerate(passages):
        name = f"{source}/{file}#{number}@{version}"
        passage.id_ = hashlib.sha256(name.encode()).hexdigest()[:32]
        passage.metadata.update({SOURCE: source, FILE: file, VERSION: version, PARTS: len(passages)})
        passage.excluded_embed_metadata_keys = [*passage.excluded_embed_metadata_keys, *OWN_NOTES]
        passage.excluded_llm_metadata_keys = [*passage.excluded_llm_metadata_keys, *OWN_NOTES]
    return passages


# ── what is stored already ─────────────────────────────────────────────────────

def _origin(meta: dict) -> tuple[str, str, str]:
    """
    The source, file and version a stored passage came from. Passages from
    before Raven kept notes only have the file's full path, and no version.
    """
    if SOURCE in meta:
        return meta[SOURCE], meta[FILE], meta[VERSION]
    parts = re.split(r"[\\/]", str(meta.get("file_path", "")))
    return (parts[-2] if len(parts) > 1 else ""), parts[-1], ""


def _pages(collection: chromadb.Collection, include: list[str]):
    """Read a whole collection a page at a time."""
    for start in range(0, collection.count(), WRITE_AT_ONCE):
        yield collection.get(include=include, limit=WRITE_AT_ONCE, offset=start)


def _stored(collection: chromadb.Collection, source: str) -> dict[str, dict[str, list[str]]]:
    """
    What a collection holds from one source: {file: {version: [ids]}}.
    A version that was only partly written is listed under "", so it counts as
    out of date.
    """
    found: dict[str, dict[str, list[str]]] = {}
    expected: dict[tuple[str, str], int] = {}
    for page in _pages(collection, ["metadatas"]):
        for passage_id, meta in zip(page["ids"], page["metadatas"], strict=True):
            origin, file, version = _origin(meta or {})
            if origin == source:
                found.setdefault(file, {}).setdefault(version, []).append(passage_id)
                expected[file, version] = (meta or {}).get(PARTS, 0)
    for file, versions in found.items():
        for version in [v for v in versions if v and len(versions[v]) != expected[file, v]]:
            versions.setdefault("", []).extend(versions.pop(version))
    return found


def _delete(collection: chromadb.Collection, ids: list[str]) -> None:
    for start in range(0, len(ids), WRITE_AT_ONCE):
        collection.delete(ids=ids[start:start + WRITE_AT_ONCE])


def _carry_over(old: chromadb.Collection, new: chromadb.Collection, source: str) -> int:
    """Copy the passages that came from other sources into a rebuild."""
    copied = 0
    for page in _pages(old, ["documents", "metadatas", "embeddings"]):
        keep = [i for i, meta in enumerate(page["metadatas"]) if _origin(meta or {})[0] != source]
        if keep:
            new.upsert(
                ids=[page["ids"][i] for i in keep],
                documents=[page["documents"][i] for i in keep],
                metadatas=[page["metadatas"][i] for i in keep],
                embeddings=[page["embeddings"][i] for i in keep],
            )
            copied += len(keep)
    return copied


# ── writing ────────────────────────────────────────────────────────────────────

def _write(collection: chromadb.Collection, embedder, waiting: list[tuple[list[TextNode], list[str]]]) -> None:
    """
    Embed the passages of a few files, store them, and remove what they
    replace, in that order. Being stopped in between leaves files stored twice
    or in part, and the next run puts that right.
    """
    passages = [passage for file_passages, _ in waiting for passage in file_passages]
    texts = [passage.get_content(metadata_mode=MetadataMode.EMBED) for passage in passages]
    for passage, vector in zip(passages, embedder.get_text_embedding_batch(texts), strict=True):
        passage.embedding = vector

    fresh = {passage.node_id for passage in passages}
    outdated = [i for _, old in waiting for i in old]
    _delete(collection, [i for i in outdated if i in fresh])  # half-written last time
    target = ChromaVectorStore(chroma_collection=collection)
    for start in range(0, len(passages), WRITE_AT_ONCE):
        target.add(passages[start:start + WRITE_AT_ONCE])
    _delete(collection, [i for i in outdated if i not in fresh])


def _bring_up_to_date(collection: chromadb.Collection, files: dict[str, Path], source: str) -> None:
    """
    Make a collection hold exactly these files from this source. The files are
    listed by their path inside the source folder.
    """
    stored = _stored(collection, source)
    wanted = {file: version_of(path) for file, path in files.items()}
    if {name: list(versions) for name, versions in stored.items()} == {n: [v] for n, v in wanted.items()}:
        print(f"  Nothing changed in {len(files)} files")
        return
    store.mark_updating(collection)
    embedder = get_embedder()
    counts = {"new": 0, "changed": 0, "unchanged": 0}
    waiting: list[tuple[list[TextNode], list[str]]] = []

    for number, (file, path) in enumerate(files.items(), 1):
        versions = stored.pop(file, {})
        current = wanted[file]
        if current in versions:
            counts["unchanged"] += 1
            leftovers = [i for version, ids in versions.items() if version != current for i in ids]
            _delete(collection, leftovers)
            continue
        passages = split_file(path, source, file)
        counts["changed" if versions else "new"] += 1
        print(f"  [{number}/{len(files)}] {file}: {len(passages)} passages")
        waiting.append((passages, [i for ids in versions.values() for i in ids]))
        if sum(len(file_passages) for file_passages, _ in waiting) >= EMBED_AT_ONCE:
            _write(collection, embedder, waiting)
            waiting = []
    if waiting:
        _write(collection, embedder, waiting)

    gone = [i for versions in stored.values() for ids in versions.values() for i in ids]
    _delete(collection, gone)
    print(f"  {counts['new']} new, {counts['changed']} changed, {counts['unchanged']} unchanged, "
          f"{len(stored)} removed")


# ── ingestion ──────────────────────────────────────────────────────────────────

def ingest_corpus(
    corpus_dir: Path,
    collection_name: str,
    reset: bool = False,
) -> int:
    """
    Bring a collection up to date with the documents in corpus_dir.
    Returns the number of passages in the collection afterwards.

    With reset, every file is embedded again, in a new collection that takes
    the old one's place once it is complete. Passages that came from other
    folders are carried over.
    """
    if not is_allowed(corpus_dir):
        raise RavenError(
            f"The folder '{corpus_dir.name}' is outside data/raw. To use it, "
            "add the place it leads to to ALLOWED_FOLDERS in config/settings.py.", 403, "folder_not_allowed",
        )
    lock = FileLock(DATA_DIR / "ingest.lock")
    try:
        with lock.acquire(timeout=0):
            return _ingest(corpus_dir, collection_name, reset)
    except Timeout as error:
        raise RavenError("Another ingest is still running. Try again when it is done.", 409, "ingest_running") \
            from error


def _ingest(corpus_dir: Path, collection_name: str, reset: bool) -> int:
    print(f"\nIngesting corpus: {corpus_dir.name}")
    print(f"  → collection: {collection_name}")

    files = {path.relative_to(corpus_dir).as_posix(): path for path in find_files(corpus_dir)}
    if not files:
        # An emptied folder is more likely a mistake than a wish to lose everything.
        print("  ✗ No .md or .txt files here, so nothing was changed")
        return 0

    database = store.open_database(fresh=True)
    store.finish_replacing(database)
    target_name = collection_name + store.BUILDING if reset else collection_name
    collection = database.get_or_create_collection(name=target_name, metadata={"hnsw:space": "cosine"})

    _bring_up_to_date(collection, files, corpus_dir.name)
    if reset:
        if collection_name in store.collection_names(database):
            kept = _carry_over(database.get_collection(collection_name), collection, corpus_dir.name)
            if kept:
                print(f"  {kept} passages from other folders kept")
        store.replace(database, collection_name)
    elif store.was_interrupted(collection):  # by this run, or by one that was stopped
        store.mark_changed(collection)

    count = database.get_collection(collection_name).count()
    print(f"  ✓ Collection '{collection_name}' now contains {count} vectors")
    return count


# ── entry point ────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="RAG ingestion pipeline")
    parser.add_argument(
        "--corpus",
        default=None,
        help="Name of subdirectory under data/raw/ to ingest (default: all)",
    )
    parser.add_argument(
        "--collection",
        default=None,
        help="ChromaDB collection name (default: derived from corpus dir name)",
    )
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Embed every file again, then swap the new collection in",
    )
    args = parser.parse_args()

    if args.corpus:
        corpus_dirs = [source_folder(args.corpus)]
    else:
        corpus_dirs = sorted(d for d in RAW_DIR.glob("*") if d.is_dir())

    if not corpus_dirs:
        print(f"No corpus directories found under {RAW_DIR}")
        sys.exit(1)

    totals: dict[str, int] = {}
    for corpus_dir in corpus_dirs:
        # derive collection name: use explicit arg only if single corpus
        if args.collection and len(corpus_dirs) == 1:
            collection_name = args.collection
        else:
            collection_name = collection_for(corpus_dir.name)

        totals[collection_name] = ingest_corpus(corpus_dir, collection_name, reset=args.reset)

    print(f"\n{'─'*60}")
    print(f"Ingestion complete. Total vectors in store: {sum(totals.values())}")


if __name__ == "__main__":
    try:
        main()
    except RavenError as error:
        sys.exit(f"\n✗ {error.message}")