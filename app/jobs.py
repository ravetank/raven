"""
app/jobs.py
Does the work that takes a while, one piece after another, while you go on
asking: reading files and collecting from the web. Every piece can wait, be
paused and be stopped. What was waiting when Proofcrow stopped is taken up again
when it starts.
"""

import contextlib
import json
import logging
import os
import re
import secrets
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from app import adding, ingest, library, offline, store
from app.errors import ProofcrowError
from config import settings

log = logging.getLogger("proofcrow")

WAITING, RUNNING, PAUSED, DONE, STOPPED, FAILED = "waiting", "running", "paused", "done", "stopped", "failed"
FINISHED = (DONE, STOPPED, FAILED)
MOST_FILES = 200  # shown of one piece of work. Those with a problem always are
KEPT = 20         # finished pieces that can still be looked at


ABOUT_ONE = ("again", "facts", "tune")  # work on a collection that is there: reading it anew, collecting its facts, tuning its search
BESIDE = ("facts", "tune")              # these have a line of their own, because each can take a night


class Stopped(Exception):
    """The person wants no more of this."""


@dataclass
class Job:
    kind: str        # "files", "website", "github", "videos", or one of ABOUT_ONE
    what: str        # a path, an address or a collection
    collection: str  # its plain name
    title: str       # what is shown
    options: dict = field(default_factory=dict)
    id: str = field(default_factory=lambda: secrets.token_urlsafe(6))
    state: str = WAITING
    doing: str = ""
    done: int = 0
    of: int = 0
    files: dict[str, dict] = field(default_factory=dict)  # by path: state and note
    searchable: bool = False
    problem: str = ""
    result: dict = field(default_factory=dict)
    began: float = 0
    ended: float = 0
    _go: threading.Event = field(default_factory=threading.Event, repr=False)
    _stop: threading.Event = field(default_factory=threading.Event, repr=False)

    def __post_init__(self) -> None:
        self._go.set()

    def keep_on(self) -> None:
        """Wait while it is paused, and end when it was stopped."""
        while not self._go.wait(.5):
            if self._stop.is_set():
                break
        if self._stop.is_set():
            raise Stopped

    def as_dict(self) -> dict:
        troubled = [name for name, each in self.files.items() if each["state"] == "failed"]
        now = [name for name, each in self.files.items() if each["state"] == "reading"]
        others = [name for name in reversed(self.files) if name not in troubled and name not in now and self.files[name]["state"] != "waiting"]
        return {
            **{name: getattr(self, name) for name in ("id", "kind", "what", "collection", "title", "state", "doing", "done", "of", "searchable", "problem", "result")},
            "collection_title": library.title_of(self.collection), "seconds": round((self.ended or time.time()) - self.began) if self.began else 0,
            "files": [{"name": name, **self.files[name]} for name in [*now, *troubled, *others][:MOST_FILES]],
            "failed": len(troubled),
        }


_jobs: list[Job] = []
_changing = threading.Condition()
_workers: dict[bool, threading.Thread] = {}


def _place() -> Path:
    return settings.DATA_DIR / "waiting.json"


def _write_down() -> None:
    """What still has to be done, for after a stop of Proofcrow."""
    left = [{name: getattr(job, name) for name in ("kind", "what", "collection", "title", "options", "id")}
            for job in _jobs if job.state not in FINISHED]
    settings.DATA_DIR.mkdir(parents=True, exist_ok=True)
    adding.write_whole(_place(), json.dumps(left, ensure_ascii=False, indent=1))


def everything() -> list[Job]:
    return list(_jobs)


def one(key: str) -> Job:
    if not (job := next((each for each in _jobs if each.id == key), None)):
        raise ProofcrowError("This piece of work isn't there any more.", 404, "job_not_found")
    return job


def begin(kind: str, what: str, title: str, options: dict | None = None) -> Job:
    """Put something in line, for the collection that is called `title`."""
    name = what if kind in ABOUT_ONE else library.name_for(title)
    if kind != "files" and kind not in ABOUT_ONE:
        offline.refuse("Collecting from the web")
    if kind not in BESIDE:
        library.forget(name)  # a removed collection of this name can't come back once there is a new one
    if name not in store.sizes():
        library.describe(name, title=title)
    job = Job(kind, what, name, title if kind in ABOUT_ONE else Path(what).name or what if kind == "files" else re.sub(r"^https?://(www\.)?", "", what).rstrip("/"), options or {})
    with _changing:
        same = next((each for each in _jobs if (each.kind, each.what, each.collection) == (kind, what, name) and each.state not in FINISHED), None)
        if same:
            return same
        _jobs.append(job)
        for old in [each for each in _jobs if each.state in FINISHED][:-KEPT]:
            _jobs.remove(old)
        _write_down()
        _changing.notify_all()
    wake()
    return job


def wake() -> None:
    """See to it that somebody works, in both lines."""
    with _changing:
        for beside in (False, True):
            if beside not in _workers or not _workers[beside].is_alive():
                _workers[beside] = threading.Thread(target=_work, args=(beside,), name="jobs beside" if beside else "jobs", daemon=True)
                _workers[beside].start()
        _changing.notify_all()


def take_up() -> None:
    """Go on with what was waiting when Proofcrow stopped."""
    try:
        left = json.loads(_place().read_text("utf-8"))
    except (FileNotFoundError, ValueError):
        return
    with _changing:
        known = {job.id for job in _jobs}
        _jobs.extend(Job(**each) for each in left if each["id"] not in known)
    if left:
        wake()


def pause(key: str) -> Job:
    job = one(key)
    if job.state in (RUNNING, WAITING):
        job._go.clear()
        job.state = PAUSED if job.state == RUNNING else job.state
    return job


def carry_on(key: str) -> Job:
    job = one(key)
    job._go.set()
    if job.state == PAUSED:
        job.state = RUNNING
    return job


def stop(key: str) -> Job:
    """What was read until now stays."""
    job = one(key)
    job._stop.set()
    job._go.set()
    with _changing:
        if job.state == WAITING:
            job.state, job.ended = STOPPED, time.time()
            _write_down()
    return job


def is_changing(collection: str) -> bool:
    return any(job.collection == collection and job.state in (RUNNING, PAUSED) for job in _jobs)


def _work(beside: bool = False) -> None:
    while True:
        with _changing:
            job = next((each for each in _jobs if each.state == WAITING and (each.kind in BESIDE) == beside), None)
            if not job:
                _changing.wait(60)
                continue
            job.state, job.began = RUNNING, time.time()
        try:
            job.keep_on()
            {"files": _files, "again": _again, "website": _website, "github": _github, "videos": _videos, "facts": _facts, "tune": _tune}[job.kind](job)
            job.state = DONE
        except Stopped:
            job.state = STOPPED
        except ProofcrowError as error:
            job.state, job.problem = FAILED, error.message
        except Exception as error:
            log.exception("A piece of work failed")
            job.state, job.problem = FAILED, f"Something went wrong inside Proofcrow ({type(error).__name__}: {error})."
        job.doing, job.ended = "", time.time()
        with _changing:
            _write_down()


# ── the kinds of work ──────────────────────────────────────────────────────────

def _files(job: Job) -> None:
    def tell(news: adding.News) -> None:
        job.keep_on()
        if news.state in ("searchable", "embedding"):
            job.searchable = job.searchable or news.state == "searchable"
            job.doing = f"Making it searchable, {news.done} of {news.of} passages" if news.state == "embedding" else ""
            return
        job.files.pop(news.file, None)  # so that the newest is last
        job.files[news.file] = {"state": news.state, "note": news.note}
        job.done, job.of = max(job.done, news.done), news.of
        job.doing = f"Reading {news.file}" if news.state == "reading" else job.doing

    def say(words: str) -> None:
        if "page readers" in words:
            job.doing = "Getting the page readers ready. The first time, they are downloaded, about 500 MB"

    job.doing = "Looking through the files"
    done = adding.add(Path(job.what), job.collection, say, tell)
    job.result = {"new": done.new, "unchanged": done.unchanged, "gone": done.gone, "passages": done.passages, "left_out": done.left_out,
                  "unread": len(done.unread), "unread_names": done.unread[:5], "lost": len(done.lost)}


def _again(job: Job) -> None:
    """Read what a collection holds anew, after a change of the settings that every passage depends on."""
    folders = store.folders_in(job.what)
    job.of = len(folders)
    for folder in folders:
        job.doing = "Reading it again"
        _then_searchable(job, ingest.source_folder(folder))
        job.done += 1


def _facts(job: Job) -> None:
    """Have the model collect the facts of a collection. What it has read counts, also when this is stopped."""
    from app import facts

    folders = store.folders_in(job.what)
    before = 0
    sizes = {each.folder: each.passages for each in facts.status(folders)}
    job.of = sum(sizes.values())

    def tell(done: int, _: int) -> None:
        job.done = before + done
        while not job._go.wait(.5):
            if job._stop.is_set():
                return

    for folder in folders:
        job.doing = "Reading for facts"
        made = facts.build(folder, job._stop, log.info, tell)
        before += sizes[folder]
        job.done = max(job.done, before) if made.read == made.passages else job.done
        job.result["facts"] = job.result.get("facts", 0) + made.facts
        if job._stop.is_set():
            raise Stopped


def _tune(job: Job) -> None:
    """Try other ways of searching a collection, and keep one only when it is clearly better."""
    from app import ordering, tuning

    def say(words: str) -> None:
        job.keep_on()
        job.doing = words.strip()
        if found := re.match(r"(\d+) of (\d+) questions", job.doing):
            job.done, job.of = int(found[1]), int(found[2])

    verdict, found = tuning.tune(job.what, max(tuning.FEWEST, int(job.options.get("questions") or 120)),
                                 [each for each in job.options.get("rerankers") or [] if each in tuning.TRY], 2.0, say,
                                 bool(job.options.get("new")), job.keep_on)
    job.keep_on()
    better = verdict.is_better and verdict.best != ordering.Choice(settings.RERANKER_MODEL, ordering.USUAL)
    ordering.keep(job.what, found if better else None)
    ordering.write(job.what, (ordering.seen(job.what) or {}) | {"found": found})
    job.result = {"better": better}


def _run(job: Job, module: str, *options: str, hear: Callable[[str], None]) -> None:
    """Run one of the collectors as a program of its own, which can be stopped at any moment."""
    env = os.environ | {"PYTHONPATH": str(settings.BASE_DIR), "PYTHONUNBUFFERED": "1", "PYTHONIOENCODING": "utf-8"}
    hidden = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}
    said: list[str] = []
    with subprocess.Popen([sys.executable, "-P", "-m", module, *options], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                          encoding="utf-8", errors="replace", env=env, cwd=settings.BASE_DIR, **hidden) as running:
        try:
            for line in running.stdout:
                job.keep_on()
                if line := line.strip():
                    said.append(line)
                    hear(line)
        except BaseException:
            running.kill()
            raise
    if running.returncode:
        raise ProofcrowError(re.sub(r"^ERROR:\s*", "", said[-1]) if said else "The collector stopped without a word.", 502, "collector_failed")


def _folder(job: Job) -> Path:
    """Where the pages of a collection go. Those of another site go to a folder of their own in the same collection."""
    slug = re.sub(r"\W+", "_", re.sub(r"^https?://(www\.)?", "", job.what).casefold()).strip("_")[:60]
    return settings.RAW_DIR / f"{job.collection}__{slug}"


def _then_searchable(job: Job, folder: Path) -> None:
    def tell(done: int, of: int) -> None:
        job.keep_on()
        job.doing = f"Making it searchable, {done} of {of} passages"

    job.result["passages"] = ingest.ingest_corpus(folder, job.collection, tell=tell)
    job.searchable = True


def _website(job: Job) -> None:
    def hear(line: str) -> None:
        if found := re.match(r"Fetching: (.+)", line):
            job.doing = f"Reading {found[1]}"
            job.files[found[1]] = {"state": "reading", "note": ""}
        elif job.files and (line.startswith("✓") or line.startswith(("✗", "↷ Leads", "↷ Not"))):
            last = next(reversed(job.files))
            job.files[last] = {"state": "read" if line.startswith("✓") else "failed", "note": line[1:].strip() if line[0] != "✓" else ""}
            job.done += line.startswith("✓")
        elif found := re.match(r"↷ Left out, because (.+): (\S+)$", line):
            job.files[found[2]] = {"state": "failed", "note": f"Left out, because {found[1]}"}

    folder, most = _folder(job), int(job.options.get("most") or 200)
    _run(job, "scraper", "--url", job.what, "--out", folder.name, "--max-pages", str(most), hear=hear)
    if not job.done:
        raise ProofcrowError("Not one page could be read there." + (f" {next(iter(job.files.values()))['note']}." if job.files else ""), 422, "nothing_collected")
    job.result = {"new": job.done}
    _then_searchable(job, folder)


def _github(job: Job) -> None:
    def hear(line: str) -> None:
        job.doing = line[:200]

    folder = _folder(job)
    _run(job, "github_scraper", "--repo", "/".join(job.what.rstrip("/").split("/")[-2:]), "--out", folder.name, hear=hear)
    job.done = sum(1 for _ in folder.rglob("*.md"))
    if not job.done:
        raise ProofcrowError("This project has no issues, discussions or releases that Proofcrow could read.", 422, "nothing_collected")
    job.result = {"new": job.done}
    _then_searchable(job, folder)


def _videos(job: Job) -> None:
    import yt_fetch_transcripts as spoken

    folder, videos = _folder(job), job.options.get("videos") or []
    folder.mkdir(parents=True, exist_ok=True)
    job.of = len(videos)
    for number, video in enumerate(videos, 1):
        job.keep_on()
        job.doing, name = f"Reading {video['title']}", video["title"]
        job.files[name] = {"state": "reading", "note": ""}
        file = folder / f"{spoken._slugify(video['title'])}_{video['id']}.md"
        if not file.exists():
            try:
                lines = spoken._download_transcript(video["id"])
                if lines:
                    spoken.save_video(video, lines, file)
            except (RuntimeError, SystemExit) as error:
                job.files[name] = {"state": "failed", "note": re.sub(r"^ERROR:\s*", "", str(error))}
                job.done = number
                continue
        there = file.exists()
        job.files[name] = {"state": "read" if there else "failed", "note": "" if there else "It has no captions, so there is nothing to read."}
        job.done = number
        with contextlib.suppress(Stopped):
            job.keep_on()
        time.sleep(1)  # one after another, at a person's pace
    if not any(each["state"] == "read" for each in job.files.values()):
        raise ProofcrowError(next(iter(job.files.values()))["note"] if job.files else "No videos were chosen.", 422, "nothing_collected")
    job.result = {"new": sum(each["state"] == "read" for each in job.files.values())}
    _then_searchable(job, folder)
