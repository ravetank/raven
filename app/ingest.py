"""
app/ingest.py
Reads the documents in a folder under data/raw/ into a collection.

Running it again is cheap. Files that haven't changed are left alone, a
changed file replaces its own passages, and a deleted file's passages go. All
of that happens at once, at the end. If it is stopped before then, nothing has
changed, and the next run carries on where it left off.

Usage:
    uv run python -m app.ingest                          # ingest all raw subdirs
    uv run python -m app.ingest --corpus my_manuals      # ingest one folder
    uv run python -m app.ingest --collection my_name     # override collection name
    uv run python -m app.ingest --reset                  # embed everything again
"""

import argparse
import contextlib
import glob
import hashlib
import json
import os
import re
import shutil
import sys
from collections.abc import Callable, Iterator
from pathlib import Path

import numpy as np
from filelock import FileLock, Timeout

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from config.settings import (
    ALLOWED_FOLDERS,
    CHUNK_OVERLAP,
    CHUNK_SIZE,
    DATA_DIR,
    PASSAGE_NOTES,
    RAW_DIR,
)
from app import notes, ordering, places, splitting, store, unanswered
from app.embedder import Embedder, get_embedder
from app.asking import whole
from app.errors import ProofcrowError
from app.store import Passage

# Raise this when the way documents are split or stored changes, so that the
# next ingest does every file again.
PIPELINE_VERSION = 4

READABLE = {".md", ".txt"}
# What the collectors save beside a document: notes about it, and the PDF or picture it was read from
COLLECTOR_NOTES = re.compile(r"\.(meta|captions|pages)\.json$|\.original\.\w+$")

EMBED_AT_ONCE = 64  # passages in a round of embedding
Tell = Callable[[int, int], None]  # hears how many passages of how many are embedded


# ── names ──────────────────────────────────────────────────────────────────────

def collection_for(corpus: str) -> str:
    """The collection a folder goes to, unless one is given: the one it is in already, or one of its own name."""
    already = store.collections_with(corpus)
    return already[0] if len(already) == 1 else corpus.lower().replace("-", "_")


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
        raise ProofcrowError(f"There is no folder named '{name}' under data/raw.{known}", 404, "corpus_not_found")
    return folders[name]


def find_document(folder: str, file: str) -> Path:
    """A document that find_files would take in, by its folder and its path in there."""
    inside = source_folder(folder)
    path = inside / file
    known = path.suffix.lower() in READABLE and not any(part.startswith(".") for part in Path(file).parts)
    if not known or not path.is_file() or not is_allowed(path) or not is_allowed(original_of(path) or path):
        raise ProofcrowError(f"There is no document '{file}' in '{folder}'.", 404, "document_not_found")
    return path


def is_allowed(path: Path) -> bool:
    """Whether a path really is in data/raw or an allowed folder, once links are followed."""
    real = path.resolve()
    return any(real.is_relative_to(Path(folder).resolve()) for folder in (RAW_DIR, *ALLOWED_FOLDERS))


def find_files(corpus_dir: Path) -> list[Path]:
    """
    The documents in a folder and the folders in it, apart from hidden ones.
    A downloaded folder can hold links to private files elsewhere on the
    computer, so those are left out. Files Proofcrow can't read are named.
    """
    files, unreadable = [], []
    for path in sorted(corpus_dir.rglob("*")):
        name = path.relative_to(corpus_dir)
        if any(part.startswith(".") for part in name.parts) or not path.is_file():
            continue
        if path.suffix.lower() not in READABLE:
            if not COLLECTOR_NOTES.search(path.name):
                unreadable.append(name.as_posix())
        elif is_allowed(path) and is_allowed(_sidecar(path)):
            files.append(path)
        else:
            print(f"  ! {name.as_posix()} was skipped, because it is a link to somewhere outside data/raw")
    if unreadable:
        print(f"  ! Proofcrow can't read {len(unreadable)} of the files here: {', '.join(unreadable[:20])}"
              f"{' and more' if len(unreadable) > 20 else ''}")
        print("    preprocess.py turns PDFs and pictures into text. Other files have to be saved as .md or .txt first.")
    return files


def _sidecar(path: Path) -> Path:
    """The file that holds a document's title and link."""
    return path.parent / f"{path.stem}.meta.json"


def _captions(path: Path) -> Path:
    """When each line of a video was said."""
    return path.parent / f"{path.stem}.captions.json"


def original_of(path: Path) -> Path | None:
    """The PDF or picture that a text was read from, if it was kept."""
    return next(iter(sorted(path.parent.glob(f"{glob.escape(path.stem)}.original.*"))), None)


def version_of(path: Path, embedder: Embedder) -> str:
    """A mark that changes when the file, its title file or the settings do."""
    settings = json.dumps([PIPELINE_VERSION, embedder.name, embedder.text_format, CHUNK_SIZE, CHUNK_OVERLAP, PASSAGE_NOTES])
    digest = hashlib.sha256(settings.encode())
    for part in (path, _sidecar(path), _captions(path)):
        content = part.read_bytes() if part.exists() else b""
        digest.update(b"\0" + content.replace(b"\r\n", b"\n"))
    return digest.hexdigest()[:32]


def _read_sidecar(path: Path) -> dict:
    sidecar = _sidecar(path)
    if not sidecar.exists():
        return {}
    try:
        data = whole(json.loads(sidecar.read_text(encoding="utf-8")))
    except ValueError as error:
        print(f"  ! {sidecar.name} can't be read, so {path.name} has no title or link: {error}")
        return {}
    return data if isinstance(data, dict) else {}


def _read_captions(path: Path) -> places.Captions | None:
    if not _captions(path).exists():
        return None
    try:
        return places.Captions(_captions(path))
    except (ValueError, TypeError, AttributeError) as error:
        print(f"  ! {_captions(path).name} can't be read, so answers can't link to moments in {path.name}: {error}")
        return None


# ── making passages ────────────────────────────────────────────────────────────

def split_file(path: Path, source: str, file: str, version: str) -> list[Passage]:
    """
    Cut one document into passages. A passage's id comes from its place and the
    file's version, so the same file always gives the same ids. `file` is its
    path inside the source folder.
    """
    text = path.read_text(encoding="utf-8", errors="replace").removeprefix("\ufeff")
    details = _read_sidecar(path)
    title = " ".join(str(details.get("title") or "").split())
    anchors = details.pop("anchors", None) or {}
    if original := original_of(path):
        details["original"] = original.name
    spoken = _read_captions(path)
    passages: list[Passage] = []
    for number, piece in enumerate(splitting.split(text, CHUNK_SIZE, CHUNK_OVERLAP)):
        name = f"{source}/{file}#{number}@{version}"
        place: dict = {"section": list(piece.headings)}
        if piece.page:
            place["page"] = piece.page
        if piece.in_code:
            place["in_code"] = True
        if piece.pages_at:
            place["pages_at"] = piece.pages_at
        if spoken and (times := spoken.times(piece.text)):
            place["times_at"] = times
        if anchor := next((anchors[h] for h in reversed(piece.headings) if h in anchors), None):
            place["anchor"] = anchor
        passages.append(Passage(
            id=hashlib.sha256(name.encode()).hexdigest()[:32], source=source, file=file, version=version,
            number=number, text=piece.text, about="\n".join(filter(None, (title, " > ".join(piece.headings)))),
            details=details | place,
        ))
    return passages


def _embed(passages: list[Passage], embedder: Embedder, again: bool, tell: Tell = lambda done, all_: None) -> dict[str, str]:
    """
    See to it that there is a vector for every passage. They are kept on disk
    until all of the folder is done. Returns the key of each passage's vector.
    """
    texts = {passage.id: passage.about_and_text for passage in passages}
    # A rebuild makes every vector again, so it doesn't use those of a stopped update.
    keys = {i: hashlib.sha256(json.dumps([embedder.name, embedder.text_format, again, text]).encode()).hexdigest() for i, text in texts.items()}
    wanted = {key: texts[i] for i, key in keys.items()}
    for key in store.kept(list(wanted)):
        del wanted[key]
    if keys and len(wanted) < len(set(keys.values())):
        print(f"  Going on where the last run stopped: {len(wanted)} passages left to embed")
    left = list(wanted)
    for start in range(0, len(left), EMBED_AT_ONCE):
        some = left[start:start + EMBED_AT_ONCE]
        vectors = embedder.passages([wanted[key] for key in some])
        store.keep({key: np.asarray(v, np.float32).tobytes() for key, v in zip(some, vectors, strict=True)})
        done = start + len(some)
        tell(done, len(left))
        if done % (EMBED_AT_ONCE * 10) == 0 or done == len(left):
            print(f"  {done} of {len(left)} passages embedded")
    return keys


# ── ingestion ──────────────────────────────────────────────────────────────────

def ingest_corpus(corpus_dir: Path, collection_name: str, reset: bool = False, tell: Tell = lambda done, all_: None) -> int:
    """
    Bring a collection up to date with the documents in corpus_dir.
    Returns the number of passages in the collection afterwards.

    With reset, every file is split and embedded again, also those that
    haven't changed. What came from other folders stays. `tell` hears how far
    it is, and may stop it by raising something: then nothing has changed.
    """
    if not is_allowed(corpus_dir):
        raise ProofcrowError(
            f"The folder '{corpus_dir.name}' is outside data/raw. To use it, "
            "add the place it leads to to ALLOWED_FOLDERS in settings.toml.", 403, "folder_not_allowed",
        )
    if collection_name == store.EVERYTHING:
        raise ProofcrowError(
            f"'{store.EVERYTHING}' is the name that searches every collection. Choose another one with --collection, "
            "or rename the folder.", 400, "name_taken",
        )
    with _alone():
        return _ingest(corpus_dir, collection_name, reset, tell)


@contextlib.contextmanager
def _alone() -> Iterator[None]:
    """Nobody else changes the collections meanwhile."""
    lock = FileLock(DATA_DIR / "ingest.lock")
    try:
        lock.acquire(timeout=0)
    except Timeout as error:
        raise ProofcrowError("Another ingest is still running. Try again when it is done.", 409, "ingest_running") from error
    try:
        yield
    finally:
        lock.release()


def only_in(collection: str) -> list[str]:
    """The folders that no other collection has."""
    return [folder for folder in store.folders_in(collection) if store.collections_with(folder) == [collection]]


def remove_collection(collection: str, documents: bool = True) -> list[str]:
    """
    Take a collection out of Proofcrow, and with `documents` also Proofcrow's own copy
    of what is in it. Files outside Proofcrow's data folder are never touched.
    Returns the folders that are gone.
    """
    if collection not in store.sizes():
        raise ProofcrowError(f"There is no collection named '{collection}'.", 404, "collection_not_found")
    with _alone():
        gone = store.forget_collection(collection)
        unanswered.forget(collection)
        ordering.forget(collection)
        for folder in gone if documents else []:
            place = RAW_DIR / folder
            if place.parent != RAW_DIR or folder.startswith("."):
                continue
            if place.is_symlink():
                place.unlink()  # the link, and not what it leads to
            elif place.is_dir():
                shutil.rmtree(place)
    return gone


def _ingest(corpus_dir: Path, collection_name: str, reset: bool, tell: Tell) -> int:
    print(f"\nIngesting corpus: {corpus_dir.name}")
    print(f"  → collection: {collection_name}")

    files = {path.relative_to(corpus_dir).as_posix(): path for path in find_files(corpus_dir)}
    if not files:
        # An emptied folder is more likely a mistake than a wish to lose everything.
        print("  ✗ No .md or .txt files here, so nothing was changed")
        return store.sizes().get(collection_name, 0)

    source, embedder = corpus_dir.name, get_embedder()
    stored = store.stored(source, embedder.name)
    wanted = {file: version_of(path, embedder) for file, path in files.items()}
    unchanged = {} if reset else {file for file, version in wanted.items() if version in stored.get(file, {})}
    gone = set(stored) - set(files)

    if len(unchanged) == len(files) and not gone:
        print(f"  Nothing changed in {len(files)} files")
    else:
        passages: list[Passage] = []
        for number, (file, path) in enumerate(files.items(), 1):
            if file not in unchanged:
                made = split_file(path, source, file, wanted[file])
                print(f"  [{number}/{len(files)}] {file}: {len(made)} passages")
                passages += made
        kept = [i for file in unchanged for i in stored[file][wanted[file]]]
        if not passages and not kept:
            print("  ✗ These files are empty, so nothing was changed")
            return store.sizes().get(collection_name, 0)

        if PASSAGE_NOTES:
            notes.write_notes(passages)
        keys = _embed(passages, embedder, reset, tell)
        store.replace_folder(source, embedder.name, kept, _with_vectors(passages, keys))
        store.forget_unfinished()
        new = len(wanted.keys() - stored.keys())
        print(f"  {new} new, {len(files) - len(unchanged) - new} changed, {len(unchanged)} unchanged, {len(gone)} removed")

    store.add_to_collection(collection_name, source)
    try:
        store.tidy()
    except Exception as error:  # everything is stored, and searching works without it
        print(f"  ! Tidying up didn't work, so the next ingest does it: {error}")
    count = store.sizes()[collection_name]
    print(f"  ✓ Collection '{collection_name}' now contains {count} passages")
    return count


def _with_vectors(passages: list[Passage], keys: dict[str, str]) -> Iterator[tuple[Passage, bytes]]:
    for start in range(0, len(passages), store.WRITE_AT_ONCE):
        some = passages[start:start + store.WRITE_AT_ONCE]
        vectors = store.kept([keys[passage.id] for passage in some])
        for passage in some:
            yield passage, vectors[keys[passage.id]]


# ── entry point ────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(prog=os.environ.get("PROOFCROW_COMMAND"), description="Make what was collected searchable")
    parser.add_argument(
        "--corpus",
        default=None,
        help="Name of subdirectory under data/raw/ to ingest (default: all)",
    )
    parser.add_argument(
        "--collection",
        default=None,
        help="Name of the collection (default: derived from corpus dir name)",
    )
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Split and embed every file again, also those that haven't changed",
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
    print(f"Ingestion complete. Passages in these collections: {sum(totals.values())}")


if __name__ == "__main__":
    try:
        main()
    except ProofcrowError as error:
        sys.exit(f"\n✗ {error.message}")