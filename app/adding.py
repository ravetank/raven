"""
app/adding.py
Puts your own files into a collection: Raven keeps a copy of their text in its
data folder and reads PDFs and pictures on the way. Your files stay as they are.

Add the same folder again after a change, and only what is new, changed or
gone is worked on.
"""

import json
import re
import shutil
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import preprocess
from app import embedder, ingest, reading, store
from app.collecting import write_whole
from app.errors import RavenError
from config import settings

LIST = ".added.json"  # where each document in a collection came from
MOST_NAMED = 20


@dataclass
class Added:
    """What came of adding a folder."""
    collection: str
    new: int = 0
    unchanged: int = 0
    gone: int = 0
    unread: list[str] = field(default_factory=list)  # files of a kind that Raven can't read
    failed: list[str] = field(default_factory=list)  # files that it should have been able to read
    lost: list[str] = field(default_factory=list)    # added earlier from places that aren't there now
    passages: int = 0


def name_for(path: Path) -> str:
    """A name for a collection, made from the name of a folder or file."""
    plain = path.stem if path.is_file() else path.name
    return re.sub(r"\W+", "_", plain.casefold()).strip("_") or "documents"


def add(path: Path, name: str = "", say: Callable[[str], None] = print) -> Added:
    """Bring a collection up to date with a folder, or with one file."""
    path = path.expanduser().resolve()
    if not path.exists():
        raise RavenError(f"There is nothing at {path}.", 404, "not_found")
    if path == settings.RAW_DIR.resolve() or settings.RAW_DIR.resolve() in path.parents or path in settings.RAW_DIR.resolve().parents:
        raise RavenError(f"{path} belongs to Raven itself. Give it a folder of your own.", 400, "own_folder")
    name = re.sub(r"\W+", "_", name.casefold()).strip("_") or name_for(path)
    if name == store.EVERYTHING:
        raise RavenError(f"'{name}' is the name for all collections together. Choose another one.", 400, "name_taken")

    root = path if path.is_dir() else path.parent
    done, there = Added(name), settings.RAW_DIR / name
    files = _files(path, root, done)
    before = _list_of(there)
    if not files and not any(_within(Path(each["from"]), path) for each in before.values()):
        raise RavenError(f"There is nothing in {path} that Raven can read. It reads PDFs, pictures of pages, .md and .txt.",
                         400, "nothing_to_read")
    if files and (problem := embedder.check()):
        raise RavenError(problem, 503, "embedder_unavailable")  # before hours of reading, and not after them
    there.mkdir(parents=True, exist_ok=True)
    marks = {file: mark for file in files if (mark := _mark(file, done, root))}
    files = list(marks)
    names = _names(marks, root, before)
    now = {place: each for place, each in before.items() if not _within(Path(each["from"]), path)}
    if any(file.suffix.lower() in reading.READABLE and before.get(names[file], {}).get("mark") != marks[file] for file in files):
        say("Getting the page readers ready. The first time, they are downloaded ...")
        reading.get_ready()

    for number, file in enumerate(files, 1):
        place, mark = names[file], marks[file]
        if before.get(place, {}).get("mark") == mark and (there / place).exists():
            now[place] = {"from": str(file), "mark": mark}
            done.unchanged += 1
            continue
        say(f"[{number}/{len(files)}] {file.relative_to(root)}")
        try:
            if not _take(file, there / place):
                done.failed.append(f"{file.relative_to(root)}: no text found")
                continue
        except Exception as error:  # one damaged file must not stop the rest
            done.failed.append(f"{file.relative_to(root)}: {error}")
            continue
        now[place] = {"from": str(file), "mark": mark}
        done.new += 1
        write_whole(there / LIST, json.dumps({**before, **now}, ensure_ascii=False, indent=1))  # so that a stop loses nothing

    for place in before.keys() - now.keys():
        if not Path(before[place]["from"]).exists():
            _forget(there / place)
            done.gone += 1
        else:
            now[place] = before[place]  # it is there, but couldn't be read this time
    write_whole(there / LIST, json.dumps(now, ensure_ascii=False, indent=1))
    done.passages = ingest.ingest_corpus(there, name)
    done.lost = list(missing(name).values())
    return done


def _files(path: Path, root: Path, done: Added) -> list[Path]:
    """What Raven can read there, apart from hidden files and links that lead out of the folder."""
    found = []
    for file in sorted(path.rglob("*")) if path.is_dir() else [path]:
        inside = file.relative_to(root)
        if any(part.startswith((".", "~$")) for part in inside.parts) or not file.is_file() or not _within(file.resolve(), root):
            continue
        if file.suffix.lower() in reading.READABLE | ingest.READABLE:
            found.append(file)
        else:
            done.unread.append(inside.as_posix())
    return found


def _names(marks: dict[Path, str], root: Path, before: dict) -> dict[Path, str]:
    """
    Where each file's text goes. A file keeps the place it has. A new text file
    is kept under its own name, and a PDF or picture gets its text there. New
    ones that would share a place get more of their name in it.
    """
    def wanted(file: Path, longer: bool = False) -> str:
        inside = file.relative_to(root)
        if file.suffix.lower() in ingest.READABLE:
            return inside.with_name(f"{root.name}_{inside.name}").as_posix() if longer else inside.as_posix()
        name = f"{inside.stem}_{inside.suffix[1:].lower()}" if longer else inside.stem
        return inside.with_name(f"{name}.txt").as_posix()

    has = {each["from"]: place for place, each in before.items()}
    names = {file: has[str(file)] for file in marks if str(file) in has}
    taken = {place.casefold() for place in before}
    new = [file for file in marks if file not in names]
    often = Counter(wanted(file).casefold() for file in new)
    for file in new:
        place = wanted(file)
        if _has_moved(before.get(place), marks[file]):
            names[file] = place
            continue
        if place.casefold() in taken or often[place.casefold()] > 1:
            place = longer = wanted(file, longer=True)
            number = 1
            while place.casefold() in taken:
                number += 1
                place = Path(longer).with_name(f"{Path(longer).stem}_{number}{Path(longer).suffix}").as_posix()
        names[file] = place
        taken.add(place.casefold())
    return names


def _has_moved(known: dict | None, mark: str) -> bool:
    """Whether a document that was added from elsewhere is this file now, because the folder was moved or renamed."""
    return bool(known) and known["mark"] == mark and not Path(known["from"]).exists()


def missing(name: str) -> dict[str, str]:
    """The documents of a collection whose file isn't there any more, with where it was."""
    return {place: each["from"] for place, each in _list_of(settings.RAW_DIR / name).items() if not Path(each["from"]).exists()}


def drop_missing(name: str) -> int:
    """Take those out of the collection. Returns how many there were."""
    there, lost = settings.RAW_DIR / name, missing(name)
    for place in lost:
        _forget(there / place)
    write_whole(there / LIST, json.dumps({place: each for place, each in _list_of(there).items() if place not in lost}, ensure_ascii=False, indent=1))
    ingest.ingest_corpus(there, name)
    return len(lost)


def _take(file: Path, place: Path) -> bool:
    """Put the text of one file in the collection's folder. False when it holds none."""
    place.parent.mkdir(parents=True, exist_ok=True)
    if file.suffix.lower() in reading.READABLE:
        return preprocess.process_file(file, place) is not None
    fresh = place.with_name(f"{place.name}.part")
    shutil.copyfile(file, fresh)
    fresh.replace(place)
    return True


def _forget(place: Path) -> None:
    """Remove a document and what Raven kept beside it."""
    place.unlink(missing_ok=True)
    for beside in place.parent.glob("*"):
        if re.fullmatch(re.escape(place.stem) + r"\.(meta\.json|pages\.json|original\.\w+)", beside.name):
            beside.unlink()


def _list_of(folder: Path) -> dict[str, dict]:
    try:
        return json.loads((folder / LIST).read_text("utf-8"))
    except (FileNotFoundError, ValueError):
        return {}


def _mark(file: Path, done: Added, root: Path) -> str:
    """Changes when the file does. Nothing when it can't be opened, or was taken away a moment ago."""
    try:
        known = file.stat()
        return f"{known.st_size}-{known.st_mtime_ns}"
    except OSError as error:
        done.failed.append(f"{file.relative_to(root)}: {error.strerror}")
        return ""


def _within(file: Path, folder: Path) -> bool:
    return file == folder or folder in file.parents


def say_it(done: Added) -> str:
    """What came of it, in a few lines."""
    lines = [f"\n'{done.collection}' now holds {done.passages} passages. {done.new} files are new or changed, "
             f"{done.unchanged} are as before" + (f", and {done.gone} are gone" if done.gone else "") + "."]
    if done.failed:
        lines.append("These couldn't be read:\n" + "\n".join(f"  - {each}" for each in done.failed[:MOST_NAMED]))
    if done.unread:
        lines.append(f"Raven can't read {len(done.unread)} other files, such as {', '.join(done.unread[:3])}. "
                     "It reads PDFs, pictures of pages, .md and .txt.")
    if done.lost:
        lines.append(f"{len(done.lost)} documents from earlier aren't where they were, such as {done.lost[0]}. They stay in the collection, "
                     f"in case that drive isn't connected. To take them out: raven remove {done.collection} --missing")
    return "\n".join(lines)
