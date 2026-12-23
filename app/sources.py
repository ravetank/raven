"""
app/sources.py
Says where an answer comes from.

The passages of one document count as one source, with one number. The model
sees the same numbers beside the passages, so when it writes "Source 2", that
is number 2 in the list. Apps get the list as data, and again as text at the
end of the answer, because most chat apps only show text.
"""

import re
from urllib.parse import urlsplit

from llama_index.core.schema import NodeWithScore

HEADING = "**Sources read for this answer**"


def _name(meta: dict) -> str:
    """A document's title, or its file name if nobody gave it one."""
    title = meta.get("title") or meta.get("raven_file") or meta.get("file_name") or "Untitled document"
    return " ".join(str(title).split())


def _web_address(meta: dict) -> str:
    """
    The document's link, if it is one to a website. It comes from a collected
    page, so anything else, such as a script, isn't passed on.
    """
    url = str(meta.get("url") or "").strip()
    try:
        place = urlsplit(url)
        safe = place.scheme in ("http", "https") and bool(place.hostname) and not re.search(r"[\s<>\x00-\x1f]", url)
    except ValueError:
        safe = False
    return url if safe else ""


def number_sources(nodes: list[NodeWithScore]) -> tuple[list[int], list[dict]]:
    """The number of each passage's document, and the documents, best first."""
    numbers: list[int] = []
    sources: list[dict] = []
    known: dict[tuple, int] = {}
    for found in nodes:
        meta = found.node.metadata
        url, name = _web_address(meta), _name(meta)
        document = (url,) if url else (name, meta.get("raven_source"), meta.get("raven_file") or meta.get("file_path"))
        if document not in known:
            known[document] = len(sources) + 1
            sources.append({
                "number": known[document],
                "title": name,
                "url": url,
                "score": round(float(found.score or 0), 4),
                "excerpt": found.node.text[:300].strip(),
                "passages": 0,
            })
        numbers.append(known[document])
        sources[known[document] - 1]["passages"] += 1
    return numbers, sources


def as_text(sources: list[dict]) -> str:
    """The list as Markdown, to go at the end of an answer."""
    if not sources:
        return ""
    lines = []
    for source in sources:
        # A title can hold signs that would break the link, or make one of its own
        title = re.sub(r"([\\\[\]<>`*])", r"\\\1", source["title"])
        url = f"<{source['url']}>" if re.search(r"[()]", source["url"]) else source["url"]
        lines.append(f"{source['number']}. " + (f"[{title}]({url})" if url else title))
    return f"\n\n---\n{HEADING}\n\n" + "\n".join(lines)


def without_list(text: str) -> str:
    """
    An earlier answer without the list Raven put under it. Sent back to the
    model, it would take up room and teach the model to make up such lists.
    """
    answer, heading, rest = text.rpartition(HEADING)
    if not heading or any(line.strip() and not re.match(r"\s*\d+\. ", line) for line in rest.splitlines()):
        return text
    return re.sub(r"\s*-{3}\s*$", "", answer).rstrip()
