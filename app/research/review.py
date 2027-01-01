"""
app/research/review.py
The list that the owner looks through: every page in one of three piles, how
strict to be, what to remove, more like a good one, how well the claims are
backed, and in the end the pages that go into a collection. Nothing gets there
in any other way.
"""

import hashlib
import json
import logging
import re
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path

from app.collecting import save_document
from app.errors import ProofcrowError
from app.research import claims, sort
from app.research.find import Research, Source, remember_removed
from app.research.page import same_page
from app.research.search import LimitReached
from app.research.sort import FITS, NOT, STOPS, UNSAID, Placing, Rule
from config import settings

log = logging.getLogger("proofcrow")

VIDEO_ID = re.compile(r"(?:v=|youtu\.be/|/shorts/|/live/|/embed/)([\w-]{11})(?![\w-])")


# ── sorting ────────────────────────────────────────────────────────────────────

def look_closely(run: Research, tell: Callable[[str], None] = lambda said: None) -> None:
    """Let the model read every page that has no labels yet, or that a new rule hasn't been held against."""
    try:
        if not run.around:
            run.around = sort.ladder(run.subject, run.purse)
        waiting = [(source, new) for source in run.sources if not source.removed
                   if (new := _new_rules(source, run.rules)) or source.labels is None]
        with ThreadPoolExecutor(settings.RESEARCH_AT_ONCE) as pool:
            under_way = {pool.submit(_label, run, source.title, source.site, source.changed or source.published, run.text_of(source),
                                     run.subject, new, run.around, run.purse, source.labels): source for source, new in waiting}
            for number, done in enumerate(as_completed(under_way), 1):
                source = under_way[done]
                try:
                    if not (labels := done.result()):
                        continue
                    source.labels = labels
                except LimitReached:
                    run.note = f"Proofcrow stopped at your limit of ${run.purse.limit:.2f}, so some pages aren't sorted."
                    continue
                tell(f"Sorted {number} of {len(waiting)}: {source.title}")
                run.save()
    except LimitReached:
        run.note = f"Proofcrow stopped at your limit of ${run.purse.limit:.2f}, so the pages aren't sorted."
    run.save()


def _label(run: Research, *details) -> sort.Labels | None:
    return None if run.halted else sort.label(*details)


def _new_rules(source: Source, rules: list[Rule]) -> list[Rule]:
    known = source.labels.rules if source.labels else {}
    return [rule for rule in rules if rule.key not in known]


def piles(run: Research, stop: str | None = None) -> dict[str, list[tuple[Source, Placing]]]:
    """The pages in their three piles. This only looks at the labels, and asks nobody anything."""
    sorted_out: dict[str, list[tuple[Source, Placing]]] = {FITS: [], UNSAID: [], NOT: []}
    for source in run.sources:
        if not source.removed:
            placing = sort.place(source.labels, run.rules, stop or run.stop)
            sorted_out[placing.pile].append((source, placing))
    return sorted_out


def move(run: Research, stop: str) -> None:
    """How strict to be from now on."""
    if stop not in STOPS:
        raise ProofcrowError(f"The stops are {', '.join(STOPS)}.", 400, "stop_unknown")
    run.stop = stop
    run.save()


def add_rule(run: Research, value: str, name: str = "", never: bool = False) -> Rule:
    """A rule that holds at every stop, such as "never Haswell". The pages that were read are held against it."""
    value, name = " ".join(value.split())[:120], " ".join(name.split())[:60]
    if not value:
        raise ProofcrowError("Say what the rule is.", 400, "rule_empty")
    rule = Rule(name or ("not wanted" if never else "has to fit"), value, never, pinned=True)
    known = {each.key: each for each in run.rules}
    if rule.key in known:
        known[rule.key].pinned = True
    elif len(run.rules) >= sort.MOST_RULES:
        raise ProofcrowError(f"There can be {sort.MOST_RULES} rules. Remove one first.", 400, "too_many_rules")
    else:
        run.rules.append(rule)
    run.save()
    return known.get(rule.key, rule)


def drop_rule(run: Research, key: str) -> None:
    run.rules = [rule for rule in run.rules if rule.key != key.casefold()]
    run.save()


# ── the owner's choice ─────────────────────────────────────────────────────────

def find_source(run: Research, url: str) -> Source:
    for source in run.sources:
        if same_page(source.url) == same_page(url):
            return source
    raise ProofcrowError("That page isn't in this research.", 404, "source_not_found")


def remove(run: Research, url: str) -> None:
    """Take a page off the list, here and in all later research."""
    source = find_source(run, url)
    source.removed = True
    remember_removed(source.url, True)
    run.save()


def bring_back(run: Research, url: str) -> None:
    source = find_source(run, url)
    source.removed = False
    remember_removed(source.url, False)
    run.save()


# ── claims ─────────────────────────────────────────────────────────────────────

def check_claims(run: Research, tell: Callable[[str], None] = lambda said: None) -> list[claims.Finding]:
    """Compare what the pages under "fits" and "doesn't say" claim. This asks the model once for each page, and more."""
    from app.embedder import get_embedder

    sorted_out = piles(run)
    chosen = [source for source, _ in (*sorted_out[FITS], *sorted_out[UNSAID])]
    pages = {source.url: claims.Text(source.url, source.title, run.text_of(source), source.changed or source.published,
                                     set(source.links)) for source in chosen}
    found: list[claims.Claim] = []
    try:
        with ThreadPoolExecutor(settings.RESEARCH_AT_ONCE) as pool:
            under_way = [pool.submit(claims.claims_of, page, run.subject, run.rules, run.purse) for page in pages.values()]
            for number, done in enumerate(as_completed(under_way), 1):
                found += done.result()
                tell(f"Read {number} of {len(pages)} pages for their claims")
        order = {url: number for number, url in enumerate(pages)}
        found.sort(key=lambda claim: order[claim.source])
        run.findings = claims.compare(found, pages, get_embedder().passages, run.purse, settings.RESEARCH_AT_ONCE)
    except LimitReached:
        run.note = f"Proofcrow stopped at your limit of ${run.purse.limit:.2f}, so the claims aren't compared."
    run.save()
    return run.findings or []


# ── collecting ─────────────────────────────────────────────────────────────────

@dataclass
class Collected:
    collection: str
    folder: Path
    saved: list[str]
    missed: dict[str, str]  # address and reason
    passages: int = 0


def collect(run: Research, name: str, urls: Iterable[str], tell: Callable[[str], None] = lambda said: None) -> Collected:
    """
    Put the pages that the owner approved into a collection. Only these: the
    addresses have to be given one by one, and there is no way to mean "all".
    """
    slug = re.sub(r"[^\w-]+", "_", name.strip()).strip("_-")[:60]
    if not slug:
        raise ProofcrowError("Give the collection a name.", 400, "collection_unnamed")
    approved = [find_source(run, url) for url in dict.fromkeys(urls)]
    if not approved:
        raise ProofcrowError("Choose at least one page.", 400, "nothing_approved")
    if off := [source.title for source in approved if source.removed]:
        raise ProofcrowError(f"You removed this page: {off[0]}. Bring it back first.", 409, "source_removed")
    from app import adding, ingest

    folder, collection = settings.RAW_DIR / slug, ingest.collection_for(slug)
    if adding.is_from_here(folder):  # what isn't in your own folder would be taken for removed when you add to it again
        folder = settings.RAW_DIR / f"{slug}__from_the_web"
    folder.mkdir(parents=True, exist_ok=True)
    result = Collected(collection, folder, [], {})
    for source in approved:
        try:
            _save(run, source, folder)
        except (ProofcrowError, RuntimeError, OSError) as error:
            result.missed[source.url] = str(getattr(error, "message", error))
            tell(f"Not saved: {source.title} ({result.missed[source.url]})")
            continue
        result.saved.append(source.url)
        tell(f"Saved: {source.title}")
    if result.saved:
        result.passages = ingest.ingest_corpus(folder, result.collection)
        for source in approved:
            if source.url in result.saved:
                source.collected = result.collection
    elif not any(folder.iterdir()):
        folder.rmdir()
    run.save()
    return result


def _save(run: Research, source: Source, folder: Path) -> None:
    path = _place(folder, source)
    known = source.labels
    details = {
        "title": source.title, "url": source.url, "date": source.changed or source.published or (known.date if known else "") or None,
        "product": known.about if known and known.fits in ("this", "family") and known.about else None,
    }
    if source.kind == "video":
        _save_video(source, path, details)
    elif source.kind == "pdf":
        _save_pdf(run.folder / "pages" / f"{source.file}.pdf", path, details)
    else:
        text = run.text_of(source).removeprefix(f"# {source.title}\n").lstrip()  # so that the title isn't there twice
        save_document(path, f"# {source.title}\n\n<!-- source: {source.url} -->\n\n{text}", **details,
                      source_type="website", anchors=source.anchors or None)


def _place(folder: Path, source: Source) -> Path:
    """The file for a page. A page that is there already is written over, and another one with that name isn't."""
    slug = re.sub(r"[^\w]+", "_", source.title).strip("_")[:80] or "page"
    path = folder / f"{slug}.md"
    details = path.with_name(f"{slug}.meta.json")
    if path.exists() and not (details.exists() and same_page(json.loads(details.read_text("utf-8")).get("url") or "") ==
                              same_page(source.url)):
        path = folder / f"{slug}_{hashlib.sha256(same_page(source.url).encode()).hexdigest()[:8]}.md"
    return path


def _save_pdf(pdf: Path, path: Path, details: dict) -> None:
    import preprocess

    if not preprocess.process_file(pdf, path):
        raise ProofcrowError("There is no text in this PDF.", 422, "pdf_without_text")
    there = path.with_name(f"{path.stem}.meta.json")
    known = json.loads(there.read_text("utf-8"))
    save_document(path, path.read_text("utf-8"), **{**known, **{name: value for name, value in details.items() if value}})


def _save_video(source: Source, path: Path, details: dict) -> None:
    import yt_fetch_transcripts

    if not (found := VIDEO_ID.search(source.url)):
        raise ProofcrowError("Proofcrow can only get what is said in videos from YouTube.", 422, "video_elsewhere")
    video = {"id": found[1], "title": source.title, "url": f"https://www.youtube.com/watch?v={found[1]}",
             "upload_date": (details["date"] or "").replace("-", "")}
    spoken = yt_fetch_transcripts._download_transcript(found[1])
    if len(" ".join(line for _, line in spoken).split()) < 50:
        raise ProofcrowError("The video has no captions that Proofcrow can read.", 422, "video_without_captions")
    yt_fetch_transcripts.save_video(video, spoken, path)
