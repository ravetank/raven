"""
app/research/api.py
Research over HTTP, for Proofcrow's app and for any other program with access.

Long work goes on in the background. Ask for the research again to see how far
it is. The pages only enter a collection through /collect, which wants the
address of every one of them.
"""

import shutil
import threading
from collections import deque
from collections.abc import Callable
from dataclasses import asdict, dataclass, field

from fastapi import APIRouter
from pydantic import Field

from app import asking, offline, store
from app.errors import ProofcrowError
from app.research import explore, review, sort
from app.research.find import Research, estimate, every, folder_of
from app.research.search import service

router = APIRouter(prefix="/v1/research", tags=["research"])


class Begin(asking.Request):
    request: str
    starts: list[str] = []
    without: list[str] = []
    limit: float | None = Field(None, ge=0, allow_inf_nan=False)
    parent: str = ""  # the research that it grew out of, for a side topic


class Said(asking.Request):
    answer: str


class Stop(asking.Request):
    stop: str


class NewRule(asking.Request):
    value: str
    name: str = ""
    never: bool = False


class Page(asking.Request):
    url: str


class Collect(asking.Request):
    collection: str
    urls: list[str]


@dataclass
class _Desk:
    """A piece of research that is open, and what is being done with it."""
    run: Research
    work: threading.Thread | None = None
    doing: str = ""
    said: deque[str] = field(default_factory=lambda: deque(maxlen=200))
    error: str = ""

    @property
    def busy(self) -> bool:
        return self.work is not None and self.work.is_alive()


_open: dict[str, _Desk] = {}
_opening = threading.Lock()


def _desk(name: str) -> _Desk:
    with _opening:
        if name not in _open:
            _open[name] = _Desk(Research.load(folder_of(name)))
        return _open[name]


def _free(name: str) -> _Desk:
    """The same, when nothing is being done with it."""
    desk = _desk(name)
    if desk.busy:
        raise ProofcrowError(f"Proofcrow is busy with this research: {desk.doing}. Wait for it, or stop it.", 409, "research_busy")
    return desk


def _in_background(name: str, doing: str, work: Callable[[_Desk], object]) -> dict:
    offline.refuse("Research")
    desk = _free(name)

    def do() -> None:
        try:
            desk.run.allow()
            work(desk)
        except ProofcrowError as error:
            desk.error = error.message
        except Exception as error:  # nobody waits for a thread, so it has to be said here
            desk.error = f"Something went wrong inside Proofcrow: {error}"
            raise

    with _opening:
        if desk.busy:
            raise ProofcrowError("Proofcrow is busy with this research.", 409, "research_busy")
        desk.doing, desk.error = doing, ""
        desk.said.clear()
        desk.work = threading.Thread(target=do, daemon=True)
        desk.work.start()
    return _told(name)


def _told(name: str) -> dict:
    """Everything about a piece of research, for a screen."""
    desk = _desk(name)
    run = desk.run
    return {
        "id": name, "state": run.state, "note": run.note, "error": desk.error, "busy": desk.busy, "doing": desk.doing if desk.busy else "",
        "progress": list(desk.said), "started": run.started, "subject": run.subject.as_dict(),
        "spent": round(run.purse.spent, 4), "limit": run.purse.limit, "searches": run.searches,
        "stop": run.stop, "stops": sort.stops(run.subject, run.rules, run.around) if run.around else {},
        "rules": [{**asdict(rule), "key": rule.key} for rule in run.rules],
        "piles": {pile: [_source(source, placing) for source, placing in pages] for pile, pages in review.piles(run).items()},
        "removed": [_source(source) for source in run.sources if source.removed],
        "refused": [asdict(each) for each in run.refused],
        "topics": run.topics, "parent": run.parent,
        "findings": None if run.findings is None else [each.as_dict() for each in run.findings],
    }


def _source(source, placing: sort.Placing | None = None) -> dict:
    return {
        **{name: getattr(source, name) for name in ("url", "title", "site", "kind", "words", "published", "changed", "language",
                                                    "found_by", "collected")},
        "about": source.labels.about if source.labels else "", "sort": source.labels.kind if source.labels else "",
        "why": [{"reason": reason, "words": words} for reason, words in placing.why] if placing else [],
    }


@router.get("/cost")
def cost(limit: float | None = None) -> dict:
    """What a piece of research will probably cost. Show this before it begins."""
    likely = estimate(limit)
    chosen = service()
    return {"service": chosen.title if chosen else None, "searches": likely.searches, "dollars": round(likely.total, 4),
            "limit": likely.limit, "model_not_counted": likely.model_not_counted, "said": str(likely)}


@router.post("", status_code=201)
def begin(asked: Begin) -> dict:
    """Work out what is asked for. When `subject.question` isn't empty, answer it before you start."""
    run = Research.begin(asked.request, asked.starts, asked.without, asked.limit,
                         folder_of(asked.parent).name if asked.parent else "")
    with _opening:
        _open[run.folder.name] = _Desk(run)
    return _told(run.folder.name)


@router.get("")
def all_research() -> dict:
    found = []
    for folder in every():
        run = _desk(folder.name).run
        found.append({"id": folder.name, "about": run.subject.about, "request": run.subject.request, "state": run.state,
                      "started": run.started, "pages": sum(not source.removed for source in run.sources)})
    return {"research": found}


@router.get("/{name}")
def one(name: str) -> dict:
    return _told(name)


@router.delete("/{name}")
def forget(name: str) -> dict:
    """Throw a piece of research away, with the pages it read. What is in a collection stays there."""
    folder = _free(name).run.folder
    with _opening:
        _open.pop(name, None)
    shutil.rmtree(folder)
    return {"deleted": name}


@router.post("/{name}/answer")
def answer(name: str, said: Said) -> dict:
    offline.refuse("Research")
    desk = _free(name)
    if desk.run.state != "question":
        raise ProofcrowError("There is no open question.", 409, "no_question")
    desk.run.answer(said.answer)
    return _told(name)


@router.post("/{name}/start")
def start(name: str) -> dict:
    """Search, read and sort, or go on with that."""
    if _desk(name).run.state == "question":
        raise ProofcrowError(f"First answer this: {_desk(name).run.subject.question}", 409, "question_open")

    def work(desk: _Desk) -> None:
        desk.run.run(desk.said.append)
        if not desk.run.halted:
            review.look_closely(desk.run, desk.said.append)

    return _in_background(name, "searching and reading", work)


@router.post("/{name}/stop")
def stop(name: str) -> dict:
    """Stop after the pages that are being read. Start goes on from there."""
    desk = _desk(name)
    if desk.busy:
        desk.run.stop_now()
        desk.work.join(timeout=60)
    return _told(name)


@router.post("/{name}/strictness")
def strictness(name: str, wanted: Stop) -> dict:
    """Exact, close, related or wide. This only sorts again what was read, so it is there at once and costs nothing."""
    review.move(_desk(name).run, wanted.stop)
    return _told(name)


@router.post("/{name}/rules")
def add_rule(name: str, rule: NewRule) -> dict:
    """A rule that holds at every stop, such as never Haswell. The pages are held against it in the background."""
    review.add_rule(_free(name).run, rule.value, rule.name, rule.never)
    return _in_background(name, "holding the pages against the new rule", lambda desk: review.look_closely(desk.run, desk.said.append))


@router.delete("/{name}/rules")
def drop_rule(name: str, key: str) -> dict:
    review.drop_rule(_free(name).run, key)
    return _told(name)


@router.post("/{name}/remove")
def remove(name: str, page: Page) -> dict:
    """Take a page off the list. It stays out of later research too, until you bring it back."""
    review.remove(_desk(name).run, page.url)
    return _told(name)


@router.post("/{name}/bring-back")
def bring_back(name: str, page: Page) -> dict:
    review.bring_back(_desk(name).run, page.url)
    return _told(name)


@router.post("/{name}/more-like")
def more_like(name: str, page: Page) -> dict:
    source = review.find_source(_desk(name).run, page.url)

    def work(desk: _Desk) -> None:
        desk.run.more_like(source, desk.said.append)
        review.look_closely(desk.run, desk.said.append)

    return _in_background(name, f"looking for more pages like {source.title}", work)


@router.post("/{name}/claims")
def check_claims(name: str) -> dict:
    """See what the pages agree on and what they don't."""
    return _in_background(name, "comparing what the pages claim", lambda desk: review.check_claims(desk.run, desk.said.append))


@router.post("/{name}/topics")
def side_topics(name: str) -> dict:
    """Suggest what lies beside this research, each with its reason. To follow one, begin a new research with this one as parent."""
    def work(desk: _Desk) -> None:
        desk.run.topics = [topic.as_dict() for topic in explore.side_topics(desk.run)]
        desk.run.save()

    return _in_background(name, "looking for side topics", work)


@router.post("/{name}/collect")
def collect(name: str, wanted: Collect) -> dict:
    """Put the pages with these addresses into a collection. The reply comes when they can be asked about."""
    from app import library

    plain = library.name_for(wanted.collection)
    is_new = plain not in store.sizes()
    result = review.collect(_free(name).run, plain, wanted.urls)
    if is_new and result.saved and plain != wanted.collection.strip():
        library.describe(result.collection, title=wanted.collection)
    return {"collection": result.collection, "saved": result.saved, "missed": result.missed, "passages": result.passages}
