"""
app/library.py
What Proofcrow's own app shows of the collections: their names as you wrote them,
their documents with the state of each, and taking things out with a way back.

A collection keeps the plain name that chat apps know it by, such as
house_papers. What you call it, such as "House papers", stands beside that.
"""

import json
import re
import secrets
import shutil
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app import adding, ingest, store
from app.errors import ProofcrowError
from config import settings

UNDO = timedelta(days=1)  # what was removed can come back for this long
KINDS = {  # what a document is, by what its collector or its file name says
    "pdf": "PDF", "picture": "Picture", "docx": "Word", "pptx": "PowerPoint", "xlsx": "Excel", "html": "Web page", "htm": "Web page",
    "youtube_transcript": "Video", "issue": "GitHub", "discussion": "GitHub", "release": "GitHub", "website": "Web page", "plugin": "Web page",
}
READY, WAITING, CHANGED, GONE, DOUBTFUL, FAILED = "ready", "waiting", "changed", "gone", "doubtful", "failed"
TROUBLED = (CHANGED, GONE, DOUBTFUL, FAILED)


@dataclass
class Document:
    """One document as the library shows it."""
    folder: str
    file: str       # its path in the folder
    title: str
    kind: str
    added: str      # when Proofcrow read it
    passages: int
    pages: int
    state: str
    note: str       # why, when something is the matter
    place: str      # where the file is that it came from, or its address on the web


# ── names ──────────────────────────────────────────────────────────────────────

def _names():
    return store._sqlite("library.db", "CREATE TABLE IF NOT EXISTS titles (name TEXT PRIMARY KEY, title TEXT NOT NULL, about TEXT NOT NULL, used TEXT NOT NULL);")


def _plain(title: str) -> str:
    return re.sub(r"\W+", "_", title.casefold()).strip("_")


def title_of(name: str) -> str:
    with _names() as names:
        row = names.execute("SELECT title FROM titles WHERE name = ?", (name,)).fetchone()
    return row[0] if row and row[0] else _readable(name)


def _readable(name: str) -> str:
    words = name.replace("_", " ").strip()
    return words[:1].upper() + words[1:]


def name_for(title: str) -> str:
    """
    The plain name of the collection that is called this. One that is there
    already is found by what you call it, and by its plain name.
    """
    title = " ".join(title.split())
    with _names() as names:
        known = {shown.casefold(): name for name, shown in names.execute("SELECT name, title FROM titles")}
    there = store.sizes()
    if known.get(title.casefold()) in there:
        return known[title.casefold()]
    name = _plain(title)
    if not name:
        raise ProofcrowError("Give the collection a name with letters or numbers in it.", 400, "no_name")
    if name == store.EVERYTHING:
        raise ProofcrowError(f"'{title}' is the name for all collections together. Choose another one.", 400, "name_taken")
    return name


def describe(name: str, title: str | None = None, about: str | None = None) -> None:
    """Change what a collection is called, or what is said about it. Chat apps go on knowing it by its plain name."""
    if title is not None:
        title = " ".join(title.split())[:120]
        if not title:
            raise ProofcrowError("A collection needs a name.", 400, "no_name")
        others = {each["title"].casefold() for each in collections() if each["name"] != name}
        if title.casefold() in others:
            raise ProofcrowError(f"There is another collection called '{title}'.", 409, "name_taken")
    with _names() as names:
        names.execute("INSERT OR IGNORE INTO titles VALUES (?, '', '', '')", (name,))
        if title is not None:
            names.execute("UPDATE titles SET title = ? WHERE name = ?", (title, name))
        if about is not None:
            names.execute("UPDATE titles SET about = ? WHERE name = ?", (" ".join(about.split())[:300], name))


def note_use(name: str) -> None:
    with _names() as names:
        names.execute("INSERT INTO titles VALUES (?, '', '', ?) ON CONFLICT (name) DO UPDATE SET used = excluded.used",
                      (name, datetime.now(timezone.utc).isoformat(timespec="seconds")))


def collections() -> list[dict]:
    """Every collection, the last used first."""
    with _names() as names:
        said = {name: (title, about, used) for name, title, about, used in names.execute("SELECT * FROM titles")}
    found = []
    for name, passages in store.sizes().items():
        title, about, used = said.get(name, ("", "", ""))
        found.append({"name": name, "title": title or _readable(name), "about": about, "passages": passages,
                      "documents": sum(1 for folder in store.folders_in(name) for _ in _texts(folder)),
                      "updated": store.updated(name), "used": used})
    return sorted(found, key=lambda each: (max(each["used"], each["updated"]), each["name"]), reverse=True)


# ── documents ──────────────────────────────────────────────────────────────────

def _texts(folder: str):
    """The documents in a folder, by the rules that reading it goes by, and without its remarks."""
    place = settings.RAW_DIR / folder
    for path in place.rglob("*") if place.is_dir() else ():
        inside = path.relative_to(place)
        if path.suffix.lower() in ingest.READABLE and not any(part.startswith(".") for part in inside.parts) and path.is_file():
            yield inside.as_posix(), path


def documents(name: str) -> list[Document]:
    """Everything in a collection, with files that couldn't be read."""
    from app.embedder import get_embedder

    found, embedder = [], get_embedder().name
    for folder in store.folders_in(name):
        place = settings.RAW_DIR / folder
        listed, stored = adding._list_of(place), store.counts(folder, embedder)
        for file, path in _texts(folder):
            found.append(_document(folder, file, path, listed.get(file), stored.get(file, 0)))
        for file, why in dict(adding._kept(place, adding.TROUBLE, {})).items():
            where = Path(file)
            found.append(Document(folder, "", where.name, KINDS.get(where.suffix.lower()[1:], where.suffix[1:].upper()), "", 0, 0, FAILED, why, file))
    return found


def shown_title(path: Path, known: str = "") -> str:
    """What to call a document: its known title, or its first heading, or the name of its file."""
    if known and not known.endswith(path.name):
        return " ".join(known.split())
    try:
        with open(path, encoding="utf-8", errors="replace") as text:
            first = next((line.strip() for line in text if line.strip()), "")
    except OSError:
        first = ""
    if path.suffix.lower() == ".md" and (heading := re.fullmatch(r"#\s+(.{2,200}?)\s*#*", first)):
        return heading[1]
    return path.stem


def _document(folder: str, file: str, path: Path, listed: dict | None, passages: int) -> Document:
    details = ingest._read_sidecar(path)
    came_from, state, note = (listed or {}).get("from", ""), READY if passages else WAITING, ""
    if listed:
        try:
            now = Path(came_from).stat()
            if f"{now.st_size}-{now.st_mtime_ns}" != listed.get("mark"):
                state, note = CHANGED, "The file changed since Proofcrow read it."
        except OSError:
            state, note = GONE, "The file isn't where it was."
    if state == READY and (pages := details.get("unread_pages")):
        state, note = DOUBTFUL, f"{_pages(pages)} couldn't be read."
    elif state == READY and (pages := details.get("doubtful")):
        state, note = DOUBTFUL, f"{_pages(pages)} {'was' if len(pages) == 1 else 'were'} hard to read. Check numbers from there."
    ending = Path(came_from or file).suffix.lower()[1:]
    sort = str(details.get("source_type") or "")
    kind = KINDS.get(sort) or KINDS.get(ending) or ("Web page" if details.get("url") else "Text")
    return Document(
        folder, file, shown_title(path, str(details.get("title") or "")), kind,
        datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat(timespec="seconds"), passages,
        int(details.get("pages") or details.get("slides") or 0), state, note, came_from or str(details.get("url") or ""),
    )


def _pages(pages: list[int]) -> str:
    shown = ", ".join(map(str, pages[:5])) + (" and more" if len(pages) > 5 else "")
    return f"Page {shown}" if len(pages) == 1 else f"Pages {shown}"


ORDERS = {
    "newest": (lambda one: one.added, True), "oldest": (lambda one: one.added, False), "name": (lambda one: one.title.casefold(), False),
    "largest": (lambda one: one.passages, True),
}


def page_of(name: str, find: str = "", state: str = "", order: str = "newest", skip: int = 0, limit: int = 50) -> dict:
    """A page of the documents, found, sorted and counted here, so that a collection may hold thousands."""
    every = documents(name)
    wanted = find.casefold().split()
    shown = [one for one in every if all(word in f"{one.title} {one.file} {one.place} {one.kind}".casefold() for word in wanted)
             and (not state or one.state == state or state == "trouble" and one.state in TROUBLED)]
    by, turned = ORDERS.get(order, ORDERS["newest"])
    shown.sort(key=lambda one: one.title.casefold())
    shown.sort(key=by, reverse=turned)
    return {"documents": [asdict(one) for one in shown[skip:skip + limit]], "count": len(shown), "all": len(every),
            "trouble": sum(one.state in TROUBLED for one in every), "can_update": any(places_of(name))}


def places_of(name: str) -> list[Path]:
    """The folders and files on this computer that a collection was made from, and that are there now."""
    found = [Path(each) for folder in store.folders_in(name) for each in adding._kept(settings.RAW_DIR / folder, adding.PLACES)]
    if not found:  # added before Proofcrow wrote them down
        lists = [adding._list_of(settings.RAW_DIR / folder) for folder in store.folders_in(name)]
        found = sorted({Path(each["from"]) for listed in lists for each in listed.values()})
    return [each for each in dict.fromkeys(found) if each.exists()]


# ── taking out, with a way back ────────────────────────────────────────────────

def _aside() -> Path:
    return settings.DATA_DIR / "removed"


def remove_document(name: str, folder: str, file: str) -> str:
    """Take one document out of a collection. Your own file stays where it is. Returns what brings it back."""
    if folder not in store.folders_in(name):
        raise ProofcrowError("This document isn't in the collection any more.", 404, "document_not_found")
    text, place = ingest.find_document(folder, file), settings.RAW_DIR / folder
    listed = adding._list_of(place)
    entry, others = listed.pop(file, None), [each for each, _ in _texts(folder) if each != file]
    if not others:
        raise ProofcrowError("This is the last document. Remove the collection instead.", 409, "last_document")
    key = secrets.token_urlsafe(9)
    kept = _aside() / key
    kept.mkdir(parents=True)
    beside = [each for each in text.parent.glob("*") if re.fullmatch(re.escape(text.stem) + r"\.(meta\.json|pages\.json|captions\.json|original\.\w+)", each.name)]
    (kept / "what.json").write_text(json.dumps({"collection": name, "folder": folder, "file": file, "entry": entry,
                                                "since": datetime.now(timezone.utc).isoformat()}, ensure_ascii=False), "utf-8")
    for each in (text, *beside):
        shutil.move(each, kept / each.name)
    adding._keep(place, adding.LIST, listed)
    if entry:
        adding._keep(place, adding.LEFT_OUT, sorted({*adding._kept(place, adding.LEFT_OUT), entry["from"]}))
    ingest.ingest_corpus(place, name)
    return key


def bring_back_document(key: str) -> str:
    """Undo that. Returns the collection."""
    kept = _aside() / key
    if not re.fullmatch(r"[\w-]{12}", key) or not (kept / "what.json").exists():
        raise ProofcrowError("This document can't be brought back any more. Add it again.", 404, "nothing_to_undo")
    what = json.loads((kept / "what.json").read_text("utf-8"))
    place = settings.RAW_DIR / what["folder"]
    there = (place / what["file"]).parent
    there.mkdir(parents=True, exist_ok=True)
    for each in kept.iterdir():
        if each.name != "what.json":
            shutil.move(each, there / each.name)
    if entry := what["entry"]:
        adding._keep(place, adding.LIST, adding._list_of(place) | {what["file"]: entry})
        adding._keep(place, adding.LEFT_OUT, [each for each in adding._kept(place, adding.LEFT_OUT) if each != entry["from"]])
    shutil.rmtree(kept)
    ingest.ingest_corpus(place, what["collection"])
    return what["collection"]


def remove(name: str) -> None:
    """Take a collection away. For a day it can come back."""
    store.set_aside(name)


def bring_back(name: str) -> None:
    if not store.bring_back(name):
        raise ProofcrowError("This collection can't be brought back any more.", 404, "nothing_to_undo")


def forget(name: str) -> None:
    """End the wait of a removed collection, because its name is wanted again."""
    if name in store.aside():
        store.bring_back(name)
        ingest.remove_collection(name)
        shutil.rmtree(settings.DATA_DIR / "dropped" / name, ignore_errors=True)
        with _names() as names:
            names.execute("DELETE FROM titles WHERE name = ?", (name,))


def tidy() -> None:
    """Forget for good what was removed a day ago."""
    before = datetime.now(timezone.utc) - UNDO
    for name, since in store.aside().items():
        if datetime.fromisoformat(since) < before:
            forget(name)
    for note in _aside().glob("*/what.json"):
        what = json.loads(note.read_text("utf-8"))
        if datetime.fromisoformat(what["since"]) < before:
            shutil.rmtree(note.parent)
