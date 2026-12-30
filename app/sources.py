"""
app/sources.py
Says where an answer comes from.

Every stretch of a document that the model read has a number, and the model
puts that number behind what it takes from there. Apps get the list as data,
and again as text at the end of the answer, because most chat apps only show
text.
"""

import re

from app import places
from app.checker import Check
from app.citations import Citation, without_links
from app.context import Excerpt
from app.store import Passage

CITED = "**Sources**"
READ = "**Sources read for this answer**"  # when the model named none
WEAK = "**Better check this yourself**"


def _name(passage: Passage) -> str:
    """A document's title, or its file name if nobody gave it one."""
    title = passage.details.get("title") or passage.file
    return " ".join(str(title).split())


def as_data(read: list[Excerpt]) -> list[dict]:
    """What the model read, in the order of the numbers it knows them by."""
    return [{
        "number": number,
        "title": _name(excerpt.best),
        "url": places.link(excerpt.best),
        "place": places.in_words(excerpt.best),
        "page": places.page_of(excerpt.best),
        "second": places.second_of(excerpt.best),
        "document_url": places.web_address(excerpt.best.details.get("url")),
        "folder": excerpt.best.source,
        "file": excerpt.best.file,
        "score": round(float(excerpt.best.score), 4),
        "excerpt": excerpt.best.text[:300].strip(),
        "passages": len(excerpt.passages),
        "cited": False,
    } for number, excerpt in enumerate(read, 1)]


def with_citations(sources: list[dict], citations: list[Citation]) -> list[dict]:
    """The same list, with the ones the answer cites marked, and each at the place cited first."""
    first = {citation.number: citation for citation in reversed(citations)}
    return [
        source | {"cited": True, "url": first[source["number"]].url, "place": first[source["number"]].place}
        if source["number"] in first else source for source in sources
    ]


def as_annotations(answer: str, citations: list[dict], sources: list[dict]) -> list[dict]:
    """
    The citations as OpenAI sends those of a web search, with the place of each
    mark in the answer. Open WebUI and others show them under the answer.
    """
    titles, found, after = {source["number"]: source["title"] for source in sources}, [], 0
    for citation in citations:
        number, url = citation["number"], citation["url"]
        places = [(at, at + len(mark)) for mark in (f"[\\[{number}\\]]({url})", f"[\\[{number}\\]](<{url}>)", f"[{number}]")
                  if (at := answer.find(mark, after)) >= 0]
        if not places:
            continue
        start, after = min(places)
        found.append({"type": "url_citation", "url_citation": {
            "start_index": start, "end_index": after, "url": url,
            "title": ", ".join(part for part in (titles.get(number, ""), citation["place"]) if part)}})
    return found


def as_text(sources: list[dict]) -> str:
    """The list as Markdown, to go at the end of an answer: what it cites, or else what was read for it."""
    if not sources:
        return ""
    cited = [source for source in sources if source["cited"]]
    lines = []
    for source in cited or sources:
        # A title can hold signs that would break the link, or make one of its own
        title, place = (re.sub(r"([\\\[\]<>`*])", r"\\\1", source[part]) for part in ("title", "place"))
        url = f"<{source['url']}>" if re.search(r"[()]", source["url"]) else source["url"]
        lines.append(f"{source['number']}. [{title}]({url})" + (f", {place}" if place else ""))
    return f"\n\n---\n{CITED if cited else READ}\n\n" + "\n".join(lines)


def weak_as_text(check: Check) -> str:
    """The sentences that the documents don't clearly support, for apps that only show text."""
    lines = []
    for each in check.weak:
        said, why = (re.sub(r"([\\\[\]<>`*_])", r"\\\1", " ".join(part.split())) for part in (each.sentence, each.why))
        lines.append(f"- “{said}”: {why}.")
    return f"\n\n---\n{WEAK}\n\n" + "\n".join(lines) if lines else ""


def without_list(text: str) -> str:
    """
    An earlier answer without the lists Proofcrow put under it, and with plain
    numbers for links. Sent back to the model, those would take up room and
    teach the model to make up its own.
    """
    for heading, line_of_it in ((CITED, r"\s*\d+\. "), (READ, r"\s*\d+\. "), (WEAK, r"\s*- “")):
        answer, found, rest = text.rpartition(heading)
        if found and all(not line.strip() or re.match(line_of_it, line) for line in rest.splitlines()):
            text = re.sub(r"\s*-{3}\s*$", "", answer).rstrip()
    return without_links(text)
