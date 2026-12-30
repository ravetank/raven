"""
benchmark/materials.py
Gets the benchmark's documents and reads them with Proofcrow's own readers, so a
fault in a reader costs points like any other. Everything goes to
data/benchmark, apart from your own collections.
"""

import fnmatch
import gzip
import hashlib
import io
import json
import shutil
import tarfile
import tomllib
from collections.abc import Iterator
from pathlib import Path, PurePosixPath
from urllib.parse import quote

import httpx
from bs4 import BeautifulSoup

from app.collecting import page_anchors, page_text, page_title, read_text, save_document
from benchmark.question_set import HERE
from config.settings import BASE_DIR

HOME = BASE_DIR / "data" / "benchmark"
DOWNLOADS = HOME / "downloads"
ORIGINALS = HOME / "originals"
READ = HOME / "raw"  # what Proofcrow's readers made, one folder for each collection
WRITTEN = HERE / "documents"
LIST = HERE / "materials.toml"
BIGGEST = 200_000_000  # bytes a package may unpack to
use_models = True  # turned off where the models that read pages can't run


class MaterialError(Exception):
    """A document that can't be fetched or isn't the one that is expected."""


# ── fetching ───────────────────────────────────────────────────────────────────

def packages() -> list[dict]:
    return tomllib.loads(LIST.read_text(encoding="utf-8"))["package"]


def fetch(package: dict) -> bytes:
    """The package, from disk or from the first address that still has the right one."""
    kept = DOWNLOADS / f"{package['sha256'][:16]}-{package['urls'][0].rsplit('/', 1)[1]}"
    if kept.exists():
        data = kept.read_bytes()
        if hashlib.sha256(data).hexdigest() == package["sha256"]:
            return data
    troubles = []
    for url in package["urls"]:
        print(f"  fetching {url}")
        try:
            reply = httpx.get(url, follow_redirects=True, timeout=120)
            reply.raise_for_status()
        except httpx.HTTPError as error:
            troubles.append(f"{url}: {error}")
            continue
        if hashlib.sha256(reply.content).hexdigest() != package["sha256"]:
            troubles.append(f"{url}: the file has changed, so it was not used")
            continue
        DOWNLOADS.mkdir(parents=True, exist_ok=True)
        unfinished = kept.with_suffix(".part")
        unfinished.write_bytes(reply.content)
        unfinished.replace(kept)
        return reply.content
    raise MaterialError(f"{package['title']} can't be fetched.\n    " + "\n    ".join(troubles))


def _open_tar(data: bytes, name: str) -> tarfile.TarFile:
    """The files inside a Python source package or a Debian package."""
    if not name.endswith(".deb"):
        return tarfile.open(fileobj=io.BytesIO(data))
    # A Debian package is an "ar" archive: a short header before every member
    place = 8
    while place < len(data):
        header = data[place:place + 60]
        member, size = header[:16].decode("ascii").strip().rstrip("/"), int(header[48:58])
        body = data[place + 60:place + 60 + size]
        if member.startswith("data.tar"):
            if member.endswith(".zst"):
                import zstandard
                body = zstandard.ZstdDecompressor().stream_reader(io.BytesIO(body)).read(BIGGEST)
            return tarfile.open(fileobj=io.BytesIO(body))
        place += 60 + size + size % 2
    raise MaterialError(f"{name} holds no files")


def wanted_files(package: dict, data: bytes) -> Iterator[tuple[str, bytes]]:
    """The files a package is wanted for, each with its name counted from `under`."""
    under = PurePosixPath(package["under"])
    with _open_tar(data, package["urls"][0]) as tar:
        for member in tar:
            path = PurePosixPath(member.name)  # "./usr" and "usr" are the same to it
            if not member.isfile() or not path.is_relative_to(under) or ".." in path.parts:
                continue
            name = path.relative_to(under).as_posix()
            if not any(fnmatch.fnmatch(name, wish) for wish in package["take"]) or path.name in package.get("skip", ()):
                continue
            content = tar.extractfile(member).read()
            name = package.get("name", {}).get(name, name)
            if name.endswith(".gz"):
                name, content = name.removesuffix(".gz"), gzip.decompress(content)
            yield name, content


# ── reading ────────────────────────────────────────────────────────────────────

def _read_page(original: Path, name: str, out: Path) -> None:
    """A page, as Proofcrow's website collector reads it."""
    soup = BeautifulSoup(original.read_bytes(), "html.parser")
    title, anchors = page_title(soup, original.stem), page_anchors(soup)
    save_document(
        out / f"{name}.md", f"# {title}\n\n{page_text(soup)}", title=title, source_type="website",
        url=f"https://{out.name}.example/{quote(name)}", anchors=anchors or None,
    )


def _read_pdf(original: Path, name: str, out: Path) -> None:
    text = out / f"{PurePosixPath(name).with_suffix('.txt')}"
    if use_models:
        from preprocess import process_file

        process_file(original, text)
    else:
        from app.reading import text_in

        save_document(text, text_in(original), title=original.stem, source_type="pdf", original=original.name)


def _read_captions(original: Path, name: str, out: Path) -> None:
    from yt_fetch_transcripts import _paragraphs, _spoken_lines

    notes = {video["file"]: video for video in json.loads((original.parent / "videos.json").read_text("utf-8"))}
    video = notes[original.name]
    spoken = _spoken_lines(original.read_text("utf-8"))
    text, url = _paragraphs(spoken), f"https://www.youtube.com/watch?v={quote(original.stem)}"
    (out / f"{name}.captions.json").write_text(json.dumps({"url": url, "lines": spoken}), encoding="utf-8")
    save_document(
        out / f"{name}.md", f"# {video['title']}\n\n{text}", title=video["title"],
        source_type="youtube_transcript", date=video["date"], url=url,
    )


def _read_text(original: Path, name: str, out: Path) -> None:
    (out / name).write_bytes(original.read_bytes())


READERS = {".html": _read_page, ".pdf": _read_pdf, ".vtt": _read_captions, ".md": _read_text, ".txt": _read_text}


def read_folder(originals: Path, collection: str) -> int:
    """Read every document in a folder into a fresh collection folder. Returns how many there are."""
    out = READ / collection
    shutil.rmtree(out, ignore_errors=True)
    count = 0
    for original in sorted(originals.rglob("*")):
        reader = READERS.get(original.suffix.lower())
        if original.is_file() and reader:
            name = original.relative_to(originals).as_posix()
            (out / name).parent.mkdir(parents=True, exist_ok=True)
            reader(original, name, out)
            count += 1
    return count


def prepare(only: list[str] | None = None) -> dict[str, int]:
    """Fetch, unpack and read every collection. Returns the number of documents in each."""
    counts: dict[str, int] = {}
    collections: dict[str, list[dict]] = {}
    for package in packages():
        collections.setdefault(package["collection"], []).append(package)
    written = {folder.name: [] for folder in sorted(WRITTEN.iterdir()) if folder.is_dir()}

    for collection, needed in {**collections, **written}.items():
        if only and collection not in only:
            continue
        print(f"{collection}")
        folder = WRITTEN / collection
        if needed:
            folder = ORIGINALS / collection
            shutil.rmtree(folder, ignore_errors=True)
            for package in needed:
                files = list(wanted_files(package, fetch(package)))
                if not files:
                    raise MaterialError(f"{package['title']}: none of the files it is wanted for are in it")
                for name, content in files:
                    (folder / name).parent.mkdir(parents=True, exist_ok=True)
                    (folder / name).write_bytes(content)
        counts[collection] = read_folder(folder, collection)
        print(f"  {counts[collection]} documents")
    note = READ / "without_models"
    note.unlink(missing_ok=True)
    if not use_models:
        note.touch()
    return counts


def documents(root: Path | None = None) -> dict[str, dict[str, str]]:
    """The text of every prepared document, by collection and then by file name."""
    root = root or READ
    if not root.is_dir():
        return {}
    return {
        folder.name: {
            path.relative_to(folder).as_posix(): read_text(path)
            for path in sorted(folder.rglob("*")) if path.suffix in (".md", ".txt")
        }
        for folder in sorted(root.iterdir()) if folder.is_dir()
    }


def mark_of_documents(root: Path | None = None) -> str:
    """Changes when any document does, or the way it is read."""
    digest = hashlib.sha256()
    for collection, files in documents(root).items():
        for name, text in files.items():
            digest.update(f"\0{collection}/{name}\0{text}".encode())
    return digest.hexdigest()[:12]
