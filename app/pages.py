"""
app/pages.py
Proofcrow's own app: the pages at /app/, and what they ask for at /app/api/.

The pages are plain files that hold nothing private. Everything they show
comes from /app/api/, which goes by the same rules as the rest of the service:
this computer may, and another one needs the key.
"""

import json
import os
import re
import secrets
import sys
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit

import httpx
from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse, RedirectResponse, Response, StreamingResponse
from pydantic import Field

from app import access, adding, answering, asking, autostart, connecting, controls, conversations, embedder, jobs, library, model_server, outside, product, restarting, setting_up, store, unanswered
from app.answering import Answering
from app.errors import ProofcrowError
from config import own, settings

RUN = secrets.token_hex(4)  # another one after each start, so that the pages know the new Proofcrow from the old
router = APIRouter(include_in_schema=False)
WEB = Path(__file__).with_name("web")
KINDS = {".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml", ".woff2": "font/woff2", ".png": "image/png",
         ".ico": "image/x-icon", ".webmanifest": "application/manifest+json"}
# Nothing but Proofcrow's own files runs or is loaded, and no other site can put these pages in a frame.
# The one exception is a video that somebody presses Play on
RULES = ("default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; img-src 'self' blob: data:; connect-src 'self'; "
         "manifest-src 'self'; frame-src https://www.youtube-nocookie.com; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
SAFE = {"Content-Security-Policy": RULES, "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer"}
LARGEST_FILE = 4 * 1024**3
RESERVED = re.compile(r"(con|prn|aux|nul|com\d|lpt\d)(\..*)?", re.IGNORECASE)  # names that Windows gives to devices


# ── the pages ──────────────────────────────────────────────────────────────────

@router.get("/app")
def door() -> RedirectResponse:
    return RedirectResponse("/app/")


@router.get("/app/")
def front() -> HTMLResponse:
    page = (WEB / "index.html").read_text("utf-8").replace("{{name}}", product.NAME)
    return HTMLResponse(page, headers=SAFE | {"Cache-Control": "no-cache"})


@router.get("/app/manifest.webmanifest")
def manifest() -> PlainTextResponse:
    """So that a phone or browser can keep it as an app."""
    icons = [{"src": f"icons/icon-{size}.png", "sizes": f"{size}x{size}", "type": "image/png"} for size in (192, 512)]
    return PlainTextResponse(json.dumps({"name": product.NAME, "short_name": product.NAME, "start_url": "/app/", "display": "standalone",
                                         "background_color": "#170d1c", "theme_color": "#170d1c", "icons": icons}),
                             media_type=KINDS[".webmanifest"], headers=SAFE)


@router.get("/app/files/{name:path}")
def page_file(name: str) -> FileResponse:
    path = (WEB / name).resolve()
    if not path.is_relative_to(WEB) or path.suffix not in KINDS or not path.is_file():
        raise ProofcrowError("There is no such page.", 404, "not_found")
    return FileResponse(path, media_type=KINDS[path.suffix], headers=SAFE | {"Cache-Control": "no-cache"})


# ── what is there ──────────────────────────────────────────────────────────────

def _is_here(request: Request) -> bool:
    """Whether the person sits at this computer. Only then may a request name files on it."""
    passed_on = any(header in request.headers for header in access.PASSED_ON_BY)
    return bool(request.client) and access.is_this_computer(request.client.host) and not passed_on


@router.get("/app/api/state")
def state(request: Request) -> dict:
    from app import cli

    return {
        "name": product.NAME, "version": cli.version(), "run": RUN, "here": _is_here(request), "collections": library.collections(),
        "leaves": outside.what_leaves(), "stays": outside.stays(), "offline": settings.OFFLINE, "remembers": settings.REMEMBER_CONVERSATIONS,
        "ready": bool(settings.ANSWER_MODEL or "ANSWER_SERVER_URL" in own.read(settings.OWN_FILE)), "jobs": [job.as_dict() for job in jobs.everything()],
        "kinds": sorted(_readable_kinds()), "waiting": controls.waiting(), "went_back": bool(os.environ.get(restarting.WENT_BACK)),
    }


def _readable_kinds() -> set[str]:
    from app import ingest, reading

    return ingest.READABLE | reading.READABLE | reading.WRITTEN


# ── asking ─────────────────────────────────────────────────────────────────────

class Turn(asking.Request):
    question: str = Field(max_length=100_000)
    answer: str = Field(max_length=1_000_000)


class Question(asking.Request):
    question: str = Field(min_length=1, max_length=100_000)
    collection: str = store.EVERYTHING
    conversation: str = ""
    before: list[Turn] = Field(default_factory=list, max_length=200)
    again: int = Field(0, ge=0)  # the number of the question that this one takes the place of


@router.post("/app/api/ask")
async def ask(asked: Question) -> StreamingResponse:
    """Answer a question, and tell on the way what is being done, a line of JSON for each piece of news."""
    if not asked.question.strip():
        raise ProofcrowError("There is no question yet.", 400, "no_question")
    there = await run_in_threadpool(store.sizes)
    if not there:
        raise ProofcrowError("There are no documents yet. Add some first.", 404, "no_collections")
    if asked.collection != store.EVERYTHING and asked.collection not in there:
        raise ProofcrowError("This collection isn't there any more.", 404, "collection_not_found")
    history = [turn for each in asked.before if each.answer.strip()
               for turn in ({"role": "user", "content": each.question}, {"role": "assistant", "content": each.answer})]
    if asked.collection != store.EVERYTHING:
        await run_in_threadpool(library.note_use, asked.collection)
    work = await run_in_threadpool(Answering, asked.question.strip(), asked.collection, asked.conversation, history, asked.again)

    async def lines():
        news = work.news()
        try:
            while (piece := await run_in_threadpool(next, news, None)) is not None:
                yield json.dumps(piece, ensure_ascii=False) + "\n"
        finally:
            work.stop()  # also when the person left or pressed Stop, which ends this connection

    return StreamingResponse(lines(), media_type="application/x-ndjson", headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


class LeaveOut(asking.Request):
    answer: str = Field(max_length=1_000_000)
    citations: list[dict]
    check: dict
    start: int = Field(ge=0)
    end: int = Field(ge=0)
    conversation: str = ""
    number: int = 0


@router.post("/app/api/leave-out")
def leave_out(wanted: LeaveOut) -> dict:
    """Take a sentence out of an answer that goes further than its source."""
    left = answering.without(wanted.answer, wanted.citations, wanted.check, wanted.start, wanted.end)
    if wanted.conversation:
        conversations.change(wanted.conversation, wanted.number, left)
    return left


@router.get("/app/api/conversations")
def list_conversations(find: str = "", collection: str = "", limit: int = 30, skip: int = 0) -> dict:
    found, count = conversations.everything(find, collection, min(max(limit, 1), 200), max(skip, 0))
    return {"conversations": found, "count": count}


@router.get("/app/api/conversations/{key}")
def show_conversation(key: str) -> dict:
    return conversations.one(key)


class Named(asking.Request):
    title: str = Field(max_length=1000)


@router.patch("/app/api/conversations/{key}")
def rename_conversation(key: str, new: Named) -> dict:
    conversations.rename(key, new.title)
    return conversations.one(key)


@router.delete("/app/api/conversations/{key}")
def remove_conversation(key: str) -> dict:
    conversations.remove(key)
    return {"removed": key}


@router.post("/app/api/conversations/{key}/undo")
def bring_back_conversation(key: str) -> dict:
    conversations.bring_back(key)
    return conversations.one(key)


# ── the source beside an answer ────────────────────────────────────────────────

@router.get("/app/api/source")
def show_source(folder: str, file: str, quote: str = "", page: int = 0, second: float | None = None, start: int = -1, end: int = -1) -> dict:
    """What to show of a document, and where in it the words of a citation stand."""
    from app import viewer

    return viewer.look(folder, file, quote[:5000], page, second, start, end)


@router.get("/app/api/page")
def show_page(folder: str, file: str, page: int, width: int = 1400) -> Response:
    """A page of a PDF or scan as a picture."""
    from app import viewer

    return Response(viewer.picture(folder, file, page, width), media_type="image/webp", headers={"Cache-Control": "private, max-age=3600", "X-Content-Type-Options": "nosniff"})


# ── the library ────────────────────────────────────────────────────────────────

def _there(name: str) -> str:
    if name not in store.sizes():
        raise ProofcrowError("This collection isn't there any more.", 404, "collection_not_found")
    return name


def _not_busy(name: str) -> str:
    if jobs.is_changing(name):
        raise ProofcrowError(f"'{library.title_of(name)}' is being added to. Wait until that is done, or stop it.", 409, "collection_busy")
    return name


class Described(asking.Request):
    title: str | None = Field(None, max_length=1000)
    about: str | None = Field(None, max_length=2000)


@router.patch("/app/api/collections/{name}")
def describe_collection(name: str, new: Described) -> dict:
    library.describe(_there(name), new.title, new.about)
    return {"collections": library.collections()}


@router.delete("/app/api/collections/{name}")
def remove_collection(name: str) -> dict:
    library.remove(_not_busy(_there(name)))
    return {"collections": library.collections()}


@router.post("/app/api/collections/{name}/undo")
def bring_back_collection(name: str) -> dict:
    library.bring_back(name)
    return {"collections": library.collections()}


@router.get("/app/api/collections/{name}/documents")
def list_documents(name: str, find: str = "", state: str = "", order: str = "newest", skip: int = 0, limit: int = 50) -> dict:
    return library.page_of(_there(name), find, state, order, max(skip, 0), min(max(limit, 1), 200))


class Chosen(asking.Request):
    folder: str
    file: str


@router.post("/app/api/collections/{name}/documents/remove")
def remove_document(name: str, chosen: Chosen) -> dict:
    return {"undo": library.remove_document(_not_busy(_there(name)), chosen.folder, chosen.file)}


@router.post("/app/api/documents/undo/{key}")
def bring_back_document(key: str) -> dict:
    return {"collection": library.bring_back_document(key)}


# ── adding ─────────────────────────────────────────────────────────────────────

class Add(asking.Request):
    to: str = Field(min_length=1, max_length=200)  # what the collection is called
    path: str = ""                                 # a folder or file on this computer
    dropped: bool = False                          # or the files that were sent here a moment ago
    link: str = ""                                 # or an address on the web
    most: int = Field(200, ge=1, le=5000)          # pages of a website
    videos: list[dict] = Field(default_factory=list, max_length=2000)


def _drop_folder(title: str) -> Path:
    return settings.DATA_DIR / "dropped" / library.name_for(title)


@router.put("/app/api/drop")
async def drop(to: str, file: str, request: Request) -> dict:
    """Take in one file that was dropped or chosen. A browser doesn't tell where it lies, so Proofcrow keeps a copy."""
    parts = [part for part in PurePosixPath(file.replace("\\", "/")).parts if part not in ("/", ".")]
    if not parts or any(part == ".." or ":" in part or part.startswith(".") or RESERVED.fullmatch(part) or part != part.rstrip(". ") or "\0" in part for part in parts):
        raise ProofcrowError(f"Proofcrow can't take in a file with this name: {file}", 400, "bad_name")
    folder = await run_in_threadpool(_drop_folder, to)
    there = folder.joinpath(*parts)
    if there.suffix.lower() not in _readable_kinds():
        raise ProofcrowError(f"Proofcrow can't read files that end in {there.suffix or 'nothing'}.", 415, "unreadable_kind")
    there.parent.mkdir(parents=True, exist_ok=True)
    unfinished, size = there.with_name(f"{there.name}.part"), 0
    try:
        with open(unfinished, "wb") as out:
            async for some in request.stream():
                size += len(some)
                if size > LARGEST_FILE:
                    raise ProofcrowError("This file is larger than 4 GB.", 413, "too_large")
                await run_in_threadpool(out.write, some)
        unfinished.replace(there)
        await run_in_threadpool(adding.take_back, folder.name, there.resolve())
    finally:
        unfinished.unlink(missing_ok=True)
    return {"file": "/".join(parts), "size": size}


@router.post("/app/api/add")
def add(wanted: Add, request: Request) -> dict:
    """Put something in line to be read. The reply comes at once, and /app/api/jobs tells how far it is."""
    if wanted.link:
        kind, address = _kind_of(wanted.link)
        if kind == "videos" and not wanted.videos:
            wanted.videos = _videos_at(address)
        options = {"videos": [{key: each.get(key) for key in ("title", "id", "url", "upload_date", "channel")} for each in wanted.videos]} if kind == "videos" else {"most": wanted.most}
        return jobs.begin(kind, address, wanted.to, options).as_dict()
    if wanted.dropped:
        return jobs.begin("files", str(_drop_folder(wanted.to)), wanted.to).as_dict()
    if not _is_here(request):
        raise ProofcrowError("Files on that computer can only be added there. Here, choose files to send.", 403, "not_here")
    path = Path(wanted.path.strip().strip('"')).expanduser()
    if not wanted.path.strip() or not path.is_absolute() or not path.exists():
        raise ProofcrowError(f"There is nothing at {wanted.path.strip() or 'that place'}.", 404, "not_found")
    return jobs.begin("files", str(path), wanted.to).as_dict()


@router.post("/app/api/examples")
def add_examples() -> dict:
    """The invented manuals that come with Proofcrow, to try it with."""
    folder = next(each for each in (settings.BASE_DIR / "examples" / "synths", settings.BASE_DIR / "benchmark" / "documents" / "synths") if each.is_dir())
    return jobs.begin("files", str(folder), "Examples: invented synthesizers").as_dict()


@router.post("/app/api/collections/{name}/update")
def update(name: str) -> dict:
    """Look again at the folders that a collection was made from."""
    places = library.places_of(_there(name))
    if not places:
        raise ProofcrowError("This collection wasn't made from folders on this computer.", 409, "nothing_to_update")
    return {"jobs": [jobs.begin("files", str(place), library.title_of(name)).as_dict() for place in places]}


def _gaps_file(name: str) -> Path:
    return settings.DATA_DIR / "gaps" / f"{re.sub(r'[^A-Za-z0-9_-]', '_', _there(name))}.json"


@router.get("/app/api/collections/{name}/gaps")
def show_gaps(name: str) -> dict:
    """What was found missing the last time, and the questions without an answer."""
    place = _gaps_file(name)
    try:
        found = json.loads(place.read_text("utf-8")) if place.exists() else None
    except (OSError, ValueError):
        found = None
    return {"found": found, "unanswered": unanswered.questions(name)}


@router.post("/app/api/collections/{name}/gaps")
def look_for_gaps(name: str) -> dict:
    """Look now. The model takes a while."""
    from app.research import explore

    place = _gaps_file(name)
    found = explore.gaps(name).as_dict() | {"when": datetime.now(UTC).isoformat(timespec="seconds")}
    place.parent.mkdir(exist_ok=True)
    place.write_text(json.dumps(found, ensure_ascii=False), "utf-8")
    return show_gaps(name)


@router.delete("/app/api/collections/{name}/gaps/questions")
def forget_question(name: str, question: str) -> dict:
    unanswered.forget(_there(name), question)
    return {"unanswered": unanswered.questions(name)}


# ── facts, and how well the search does ────────────────────────────────────────

MOST_FACTS = 100


def _about_one(name: str, kind: str) -> dict | None:
    """The work of this kind on a collection that isn't over."""
    job = next((each for each in jobs.everything() if (each.kind, each.collection) == (kind, name) and each.state not in jobs.FINISHED), None)
    return job.as_dict() if job else None


def _shown_first(name: str) -> Path:
    return settings.DATA_DIR / "facts" / f"{re.sub(r'[^A-Za-z0-9_-]', '_', _there(name))}.json"


@router.get("/app/api/collections/{name}/facts")
def show_facts(name: str, find: str = "", what: str = "", skip: int = 0) -> dict:
    """What the documents state, by subject. `what` shows one subject, and `find` those that hold these words."""
    from app import facts

    folders, name_of = store.folders_in(_there(name)), embedder.get_embedder().name
    every = [fact for folder in folders for fact in store.facts_of(folder, name_of)]
    subjects: dict[str, dict] = {}
    for fact in every:
        one = subjects.setdefault(facts.key(fact.what), {"what": fact.what, "facts": 0, "about": set()})
        one["facts"] += 1
        one["about"].add(fact.key)
    try:
        first = json.loads(_shown_first(name).read_text("utf-8"))
    except (OSError, ValueError):
        first = []
    order = sorted(subjects, key=lambda each: (each not in first, -len(subjects[each]["about"]), -subjects[each]["facts"], each))
    words = [re.compile(rf"(?<!\w){re.escape(word)}" + (r"(?!\d)" if word[-1].isdigit() else "")) for word in find.casefold().split()]
    chosen = [fact for fact in every if (not what or facts.key(fact.what) == facts.key(what)) and all(word.search(f"{fact.as_text} {fact.quote}".casefold()) for word in words)] \
        if words or what else []
    chosen.sort(key=lambda fact: (fact.key, fact.version, fact.date, fact.value))
    server = facts.reader()
    progress = facts.status(folders)
    return {
        "count": len(every), "passages": sum(each.passages for each in progress), "read": sum(each.read for each in progress),
        "model": server.model, "to": urlsplit(server.url).hostname if outside.is_outside(server.url) else "", "used": settings.CONNECT_FACTS,
        "subjects": [{"key": each, "what": subjects[each]["what"], "facts": subjects[each]["facts"], "about": len(subjects[each]["about"]), "first": each in first} for each in order[:60]],
        "found": len(chosen), "facts": [_fact(fact) for fact in chosen[max(0, skip):max(0, skip) + MOST_FACTS]], "job": _about_one(name, "facts"),
    }


def _fact(fact: store.Fact) -> dict:
    title = library.shown_title(settings.RAW_DIR / fact.source / fact.file, "")
    return {"about": fact.about, "version": fact.version, "what": fact.what, "value": fact.value, "date": fact.date, "quote": fact.quote,
            "folder": fact.source, "file": fact.file, "title": title}


class First(asking.Request):
    key: str = Field(max_length=300)
    first: bool = True


@router.post("/app/api/collections/{name}/facts/first")
def show_first(name: str, wanted: First) -> dict:
    """Keep a subject at the top, or no longer."""
    place = _shown_first(name)
    try:
        first = json.loads(place.read_text("utf-8"))
    except (OSError, ValueError):
        first = []
    first = [each for each in first if each != wanted.key] + ([wanted.key] if wanted.first else [])
    place.parent.mkdir(parents=True, exist_ok=True)
    place.write_text(json.dumps(first, ensure_ascii=False), "utf-8")
    return show_facts(name)


@router.post("/app/api/collections/{name}/facts")
def collect_facts(name: str) -> dict:
    return jobs.begin("facts", _there(name), library.title_of(name)).as_dict()


@router.delete("/app/api/collections/{name}/facts")
def forget_facts(name: str) -> dict:
    from app import facts

    if _about_one(_there(name), "facts"):
        raise ProofcrowError("Facts are being collected here. Stop that first.", 409, "facts_running")
    for folder in store.folders_in(name):
        facts.forget(folder)
    return show_facts(name)


@router.get("/app/api/collections/{name}/quality")
def show_quality(name: str) -> dict:
    """How well the search finds things in a collection, from the last time that it was tried."""
    from app import ordering, tuning

    kept = ordering.tuned().get(_there(name))
    usual = ordering.Choice(settings.RERANKER_MODEL, ordering.USUAL)
    if seen := ordering.seen(name):
        seen["missed"] = [each | {"title": library.shown_title(settings.RAW_DIR / each["folder"] / each["file"], each["title"])} for each in seen.get("missed", [])]
    return {
        "seen": {key: value for key, value in seen.items() if key != "found"} if seen else None,
        "old": bool(seen) and (seen.get("embedder"), seen.get("reranker")) != (settings.EMBED_MODEL, settings.RERANKER_MODEL),
        "other": bool(seen and seen.get("found") and not seen.get("same")), "tuned": bool(kept) and ordering.choice_for(name) != usual,
        "fewest": tuning.FEWEST, "rerankers": [] if settings.RERANKER_SERVER_URL or not settings.RERANKER_MODEL else
        [{"name": each, "size": size} for each, size in tuning.TRY.items() if each != settings.RERANKER_MODEL], "job": _about_one(name, "tune"),
    }


class Try(asking.Request):
    questions: int = Field(120, ge=30, le=1000)
    rerankers: list[str] = Field(default_factory=list, max_length=10)
    new: bool = False


@router.post("/app/api/collections/{name}/quality")
def try_the_search(name: str, wanted: Try) -> dict:
    return jobs.begin("tune", _there(name), library.title_of(name), wanted.model_dump()).as_dict()


@router.put("/app/api/collections/{name}/quality")
def use_the_other_way(name: str, wanted: First) -> dict:
    """Use the best other way that was found, also when it wasn't clearly better, or go back to the usual one."""
    from app import ordering

    found = (ordering.seen(_there(name)) or {}).get("found")
    if wanted.first and not found:
        raise ProofcrowError("There is no other way to use yet. Try the search first.", 409, "not_tried")
    ordering.keep(name, found if wanted.first else None)
    return show_quality(name)


@router.get("/app/api/jobs")
def list_jobs() -> dict:
    return {"jobs": [job.as_dict() for job in jobs.everything()]}


@router.post("/app/api/jobs/{key}/{what}")
def change_job(key: str, what: str) -> dict:
    do = {"pause": jobs.pause, "go": jobs.carry_on, "stop": jobs.stop}.get(what)
    if not do:
        raise ProofcrowError("Proofcrow can pause work, go on with it, or stop it.", 404, "not_found")
    return do(key).as_dict()


class Link(asking.Request):
    link: str = Field(min_length=1, max_length=4000)


def _kind_of(link: str) -> tuple[str, str]:
    """What kind of place an address is, and the address as it should be written."""
    link = link.strip()
    address = link if "://" in link else f"https://{link}"
    try:
        url = httpx.URL(address)
    except (httpx.InvalidURL, ValueError):
        url = None
    if not url or url.scheme not in ("http", "https") or "." not in url.host:
        raise ProofcrowError("This isn't the address of a page. It looks like https://example.com/guide", 400, "bad_address")
    host, parts = url.host.removeprefix("www."), [part for part in url.path.split("/") if part]
    if host in ("youtube.com", "m.youtube.com", "youtu.be"):
        return "videos", address
    if host == "github.com" and len(parts) >= 2:
        return "github", f"https://github.com/{parts[0]}/{parts[1].removesuffix('.git')}"
    return "website", address


def _videos_at(address: str) -> list[dict]:
    import yt_fetch_metadata

    try:
        found = yt_fetch_metadata.fetch_metadata(address)
    except SystemExit as error:  # it is made to be a command of its own
        why = str(error) if not isinstance(error.code, int) else "YouTube gave no list of videos for this address"
        raise ProofcrowError(re.sub(r"^ERROR:\s*", "", why), 502, "videos_unreachable") from None
    return [each for each in found if each["id"]]


@router.post("/app/api/look")
def look(wanted: Link) -> dict:
    """Say what is at an address, before anything of it is collected."""
    from app import offline
    from app.research import robots

    offline.refuse("Collecting from the web")
    kind, address = _kind_of(wanted.link)
    if kind == "videos":
        videos = _videos_at(address)
        return {"kind": kind, "link": address, "title": videos[0]["channel"] if videos else "", "videos": videos}
    if kind == "github":
        return {"kind": kind, "link": address, "title": "/".join(address.split("/")[-2:])}

    import scraper
    from bs4 import BeautifulSoup

    sites = robots.Sites(False)
    with httpx.Client(headers=scraper.HEADERS, timeout=20, follow_redirects=True) as client:
        if reason := sites.refusal(client, address):
            raise ProofcrowError(f"This page can't be collected, because {reason}.", 403, "refused_by_site")
        try:
            reply = client.get(address)
            reply.raise_for_status()
        except httpx.HTTPStatusError as error:
            raise ProofcrowError(f"The site answered with an error ({error.response.status_code}).", 502, "site_error") from error
        except httpx.HTTPError as error:
            raise ProofcrowError("Nothing answers at this address.", 502, "site_unreachable") from error
    soup = BeautifulSoup(reply.text, "html.parser")
    links = scraper.discover_links(soup, str(reply.url), str(reply.url))
    page = scraper.extract_content(soup, address)
    return {"kind": kind, "link": str(reply.url), "title": page["title"], "words": len(page["body"].split()), "links": len(set(links) - {str(reply.url)})}


# ── getting ready ──────────────────────────────────────────────────────────────

@router.get("/app/api/setup")
def look_around() -> dict:
    """What an answer needs, and what of it is here."""
    running, (name, size) = setting_up.look_around(), setting_up.suggested()
    return {
        "servers": [{"name": each.name, "url": each.url, "models": each.models, "wants_key": each.wants_key, "outside": outside.is_outside(each.url)}
                    for each in running],
        "ollama": any(each.name == "Ollama" for each in running), "embedder": settings.EMBED_MODEL, "embedder_problem": embedder.check() or "",
        "suggested": {"name": name, "size": size, "card": setting_up.memory_of_card()}, "system": sys.platform,
        "now": {"url": settings.ANSWER_SERVER_URL, "model": settings.ANSWER_MODEL, "problem": model_server.check() or ""},
        "work": restarting.work(),
    }


class Ready(asking.Request):
    url: str = Field("", max_length=2000)
    model: str = Field("", max_length=500)
    key: str = Field("", max_length=2000)
    fetch: str = Field("", max_length=200)  # or the name of a model that Ollama is to fetch


@router.post("/app/api/setup")
def get_ready(wanted: Ready) -> dict:
    """Fetch what is missing, keep the choice in the settings, and start again with it. GET tells how far that is."""
    return {"work": restarting.get_ready(wanted.url, wanted.model, wanted.key, wanted.fetch)}


@router.post("/app/api/restart")
def restart() -> dict:
    restarting.restart()
    return {"restarting": True}


@router.post("/app/api/stop")
def stop(request: Request) -> dict:
    """End Proofcrow. The window asks for it when it closes and had started Proofcrow itself."""
    if not _is_here(request):
        raise ProofcrowError("Only the computer that it runs on can stop it.", 403, "not_here")
    restarting.stop()
    return {"stopping": True}


@router.post("/app/api/window-closed")
def window_closed(request: Request) -> dict:
    """The window had started Proofcrow, and closes. Then Proofcrow ends too, unless it is to go on."""
    if settings.KEEP_RUNNING and _is_here(request):
        return {"stopping": False}
    return stop(request)


# ── the settings ───────────────────────────────────────────────────────────────

class Changes(asking.Request):
    changes: dict[str, str | bool | None] = Field(default_factory=dict, max_length=200)


class Setup(asking.Request):
    name: str = Field("", max_length=200)
    text: str = Field("", max_length=200_000)


@router.get("/app/api/settings")
def show_settings(request: Request) -> dict:
    return controls.everything(_is_here(request))


@router.post("/app/api/settings")
def save_settings(new: Changes, request: Request) -> dict:
    """Keep new values, checked. They count from the next start on."""
    here = _is_here(request)
    done = controls.save(new.changes, here)
    return done | controls.everything(here)


@router.get("/app/api/settings/where")
def where(url: str) -> dict:
    """Whether an address is on the internet, so that the page can say what would leave."""
    return {"outside": outside.is_outside(url), "host": urlsplit(url).hostname or ""}


@router.post("/app/api/settings/undo")
def undo_settings(request: Request) -> dict:
    controls.undo()
    return controls.everything(_is_here(request))


@router.post("/app/api/settings/compare")
def compare_settings(setup: Setup, request: Request) -> dict:
    """What a setup, a file or the usual values would change."""
    return controls.compare(setup.name, setup.text, _is_here(request))


@router.post("/app/api/settings/setups")
def keep_setup(setup: Setup, request: Request) -> dict:
    controls.keep_setup(setup.name)
    return controls.everything(_is_here(request))


@router.delete("/app/api/settings/setups/{name}")
def drop_setup(name: str, request: Request) -> dict:
    controls.drop_setup(name)
    return controls.everything(_is_here(request))


@router.get("/app/api/settings/file")
def settings_file() -> PlainTextResponse:
    return PlainTextResponse(controls.as_file(), headers={"Content-Disposition": 'attachment; filename="proofcrow-settings.toml"', "Cache-Control": "no-store"})


@router.post("/app/api/settings/jobs/{job}/models")
def list_models(job: str, typed: Changes) -> dict:
    return controls.models(job, typed.changes)


@router.post("/app/api/settings/jobs/{job}/try")
def try_job(job: str, typed: Changes) -> dict:
    return controls.attempt(job, typed.changes)


class Autostart(asking.Request):
    on: bool


@router.post("/app/api/autostart")
def set_autostart(wanted: Autostart, request: Request) -> dict:
    if not _is_here(request):
        raise ProofcrowError("This can only be changed on the computer that Proofcrow runs on.", 403, "not_here")
    return {"said": autostart.switch(wanted.on, now=False), "on": autostart.is_on()}


# ── other programs and devices ─────────────────────────────────────────────────

def _only_here(request: Request) -> None:
    if not _is_here(request):
        raise ProofcrowError("This can only be done on the computer that Proofcrow runs on.", 403, "not_here")


@router.get("/app/api/connections")
def connections(request: Request) -> dict:
    from config import explained

    here, mine = _is_here(request), own.read(settings.OWN_FILE)
    titles = {each.name: each.title for each in explained.read()}
    return {
        "leaves": [each | {"because": titles.get(each["setting"], "")} for each in outside.leaving()], "stays": outside.stays(), "on_the_web": outside.on_the_web(),
        "offline": settings.OFFLINE, "offline_next": bool(mine.get("OFFLINE", False)),
        "port": settings.API_PORT, "by_hand": connecting.by_hand() if here else None, "assistants": connecting.found() if here else [],
        "open": connecting.is_open(), "open_next": not access.is_this_computer(os.environ.get("PROOFCROW_HOST") or mine.get("API_HOST", "127.0.0.1")),
        "host_set_outside": bool(os.environ.get("PROOFCROW_HOST")),
    }


class ForAssistant(asking.Request):
    connected: bool = True
    only: list[str] | None = Field(None, max_length=1000)


@router.post("/app/api/connections/assistants/{key}")
def connect_assistant(key: str, wanted: ForAssistant, request: Request) -> dict:
    """Connect an assistant or take Proofcrow out of it. This writes into that program's own file."""
    _only_here(request)
    said = connecting.connect(key) if wanted.connected else connecting.disconnect(key)
    return connections(request) | {"said": said}


@router.put("/app/api/connections/assistants/{key}")
def limit_assistant(key: str, wanted: ForAssistant, request: Request) -> dict:
    """Choose which collections an assistant sees. It counts at once."""
    _only_here(request)
    connecting.show_only(key, wanted.only)
    return connections(request)


@router.get("/app/api/connections/phones")
def phones(request: Request) -> dict:
    _only_here(request)
    return connecting.for_phones()


@router.post("/app/api/connections/phones/key")
def another_key(request: Request) -> dict:
    _only_here(request)
    access.new_key()
    return connecting.for_phones()


@router.post("/app/api/read-again")
def read_again() -> dict:
    """Read every collection again that the model in use can't search."""
    wanted = controls.stale()
    controls.reading_again()
    there = {(job.kind, job.collection) for job in jobs.everything() if job.state not in jobs.FINISHED}
    return {"jobs": [jobs.begin("again", each["name"], each["title"]).as_dict() for each in wanted if ("again", each["name"]) not in there]}


@router.get("/app/api/problems")
def problems() -> dict:
    """What is in the way of an answer right now."""
    return {"problems": [each for each in (embedder.check(), model_server.check()) if each]}

