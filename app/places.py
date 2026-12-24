"""
app/places.py
Finds the exact place in a document that a sentence comes from, and makes a
link that opens it: the page of a PDF, the moment of a video, or the sentence
on a web page.
"""

import json
import math
import re
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import parse_qsl, quote, urlencode, urlsplit, urlunsplit

from app import access
from app.store import Passage
from config import settings

WORD = re.compile(r"\w+(?:[.,:/'’]\w+)*")
SENTENCE = re.compile(r"[^\n]*?(?:[.!?…](?=\s)|[。！？]|(?=\n)|$)")
# Words that say nothing about the subject. A word like it in another language stands in many places,
# and counts for little by that alone.
COMMON = frozenset("the and for are was were has have had with that this these those from not but you your can will its "
                   "their there then than when which what who how all any also into onto out over under about".split())
LONG = 40    # words. A sentence that is longer is searched in stretches
UNSURE = 0.15  # below this, a quote has too little to do with the sentence
VIDEO_HOSTS = ("youtube.com", "youtu.be", "youtube-nocookie.com")


# ── while documents are read ───────────────────────────────────────────────────

class Captions:
    """When each word of a video was said."""

    def __init__(self, path: Path) -> None:
        lines = json.loads(path.read_text(encoding="utf-8")).get("lines") or []
        said = [(word.lower(), float(seconds)) for seconds, line in lines for word in WORD.findall(line)]
        self._words = [word for word, _ in said]
        self._seconds = [seconds for _, seconds in said]
        self._from = 0

    def times(self, text: str) -> list[list[float]]:
        """
        For a passage, the places in its text where a new line of the captions
        begins, each with its second. Passages come in the order of the video.
        """
        words = [(match[0].lower(), match.start()) for match in WORD.finditer(text)]
        start = next((n for n in range(len(words)) if self._find(words, n) is not None), None)
        if start is None:
            return []
        at = self._find(words, start)
        self._from = at
        found: list[list[float]] = []
        for n, (word, place) in enumerate(words[start:]):
            if at + n >= len(self._words) or self._words[at + n] != word:
                break
            seconds = self._seconds[at + n]
            if not found or found[-1][1] != seconds:
                found.append([place, seconds])
        return found

    def _find(self, words: list[tuple[str, int]], start: int, sure: int = 6) -> int | None:
        """Where in the video a passage begins, by its first few words."""
        wanted = [word for word, _ in words[start:start + sure]]
        if len(wanted) < min(sure, len(words)):
            return None
        return next((n for n in range(self._from, len(self._words) - len(wanted) + 1)
                     if self._words[n:n + len(wanted)] == wanted), None)


# ── which sentence ─────────────────────────────────────────────────────────────

def _plain(text: str) -> str:
    """Markdown as it looks on a page."""
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", text)
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"^\s*(?:#{1,6}\s+|[-*+]\s+|\d{1,3}[.)]\s+|>\s?)+", "", text)
    text = re.sub(r"\\([\\`*_{}\[\]()#+\-.!|<>])", r"\1", text)
    return " ".join(re.sub(r"\*\*|__|`|(?<!\w)[*_]|[*_](?!\w)", "", text).split())


@dataclass
class Quote:
    passage: Passage
    start: int  # its place in the passage's text
    text: str   # as it stands there
    fit: float  # how much of the sentence it covers, from 0 to 1


def best_quote(sentence: str, passages: list[Passage], nearest: str = "") -> Quote:
    """
    The sentence or table row in these passages that a sentence of an answer
    goes back to: the one that shares the most telling words and numbers.
    Words in `nearest`, the part right in front of the citation, count double.
    """
    parts = [(passage, start, text) for passage in passages for start, text in _parts(passage)]
    words = [_telling(text) for _, _, text in parts]
    seen = Counter(word for found in words for word in found)
    asked = _telling(sentence)
    # A word that stands in few places says more, and so does a number
    close = _telling(nearest)
    worth = {
        word: math.log(1 + len(parts) / seen[word]) * (2 if word[0].isdigit() else 1) * (2 if word in close else 1)
        for word in asked if seen[word]
    }
    total = sum(worth.values()) + sum(1 for word in asked if not seen[word])
    best, most = 0, 0.0
    for number, found in enumerate(words):
        shared = sum(worth.get(word, 0) for word in found & asked)
        shared /= 1 + 0.02 * len(found)  # of two that say the same, the shorter one
        if shared > most:
            best, most = number, shared
    if not most or most / total < UNSURE:
        return Quote(passages[0], 0, "", 0.0)
    passage, start, text = parts[best]
    return Quote(passage, start + len(text) - len(text.lstrip()), text.strip(), min(1.0, most / total))


def _parts(passage: Passage) -> Iterator[tuple[int, str]]:
    """The sentences and table rows of a passage, or the lines of a video, each with its place."""
    text = passage.text
    if marks := [place for place, _ in passage.details.get("times_at") or []]:
        # What is said seldom fits one line of the captions, so two and three together count too
        ends = [*marks[1:], len(text)]
        for number, start in enumerate(marks):
            for end in ends[number:number + 3]:
                yield start, text[start:end]
        return
    for match in SENTENCE.finditer(text):
        words = list(WORD.finditer(match[0]))
        if 0 < len(words) <= LONG:
            yield match.start(), match[0]
        for first in range(0, len(words) if len(words) > LONG else 0, LONG // 4):
            stretch = words[first:first + LONG // 2]
            yield match.start() + stretch[0].start(), match[0][stretch[0].start():stretch[-1].end()]


def _telling(text: str) -> set[str]:
    found = set()
    for word in WORD.findall(_plain(text).lower()):
        if word[0].isdigit():
            found.add(word.rstrip("0").rstrip(".") if "." in word else word)
        elif len(word) > 2 and word not in COMMON:
            found.add(re.sub(r"(?<=\w{3})(?:ing|ed|es|s)$", "", word))
    return found


# ── where it is ────────────────────────────────────────────────────────────────

def _reached(marks: list, start: int):
    """What the last mark at or before a place in the text says."""
    passed = [value for place, value in marks if place <= start]
    return passed[-1] if passed else marks[0][1] if marks else None


def page_of(passage: Passage, start: int = 0) -> int | None:
    return _reached(passage.details.get("pages_at") or [], start) or passage.details.get("page")


def second_of(passage: Passage, start: int = 0) -> int | None:
    seconds = _reached(passage.details.get("times_at") or [], start)
    return None if seconds is None else int(seconds)


def in_words(passage: Passage, start: int = 0) -> str:
    """The place in a few words, to go behind a title."""
    if (seconds := second_of(passage, start)) is not None:
        hours, rest = divmod(seconds, 3600)
        return f"{hours}:{rest // 60:02}:{rest % 60:02}" if hours else f"{rest // 60}:{rest % 60:02}"
    if (page := page_of(passage, start)) and (passage.details.get("pages") or 2) > 1:
        return f"page {page}"
    section = passage.details.get("section") or []
    title = str(passage.details.get("title") or "").strip().lower()
    return section[-1] if section and section[-1].strip().lower() != title else ""


# ── links ──────────────────────────────────────────────────────────────────────

def web_address(url: object) -> str:
    """
    A link, if it is one to a website. It comes from a collected page, so
    anything else, such as a script, isn't passed on.
    """
    url = str(url or "").strip()
    try:
        place = urlsplit(url)
        safe = place.scheme in ("http", "https") and bool(place.hostname) and not re.search(r"[\s<>\x00-\x1f]", url)
    except ValueError:
        safe = False
    return url if safe else ""


def link(passage: Passage, start: int = 0, text: str = "") -> str:
    """A link that opens the document at this place in the passage."""
    url, page = web_address(passage.details.get("url")), page_of(passage, start)
    seconds = second_of(passage, start)
    if url and seconds is not None:
        return _at_second(url, seconds)
    if url and page and urlsplit(url).path.lower().endswith(".pdf"):
        return f"{url.partition('#')[0]}#page={page}"
    if url:
        return _at_words(url, str(passage.details.get("anchor") or ""), text)
    path = f"/documents/{passage.source}/{passage.file}"
    allowed = access.pass_for(path)
    here = f"{_raven()}{quote(path)}" + (f"?pass={allowed}" if allowed else "")
    if passage.details.get("original"):
        return f"{here}#page={page}" if page else here
    return _at_words(here, "", text)


def _raven() -> str:
    return (settings.PUBLIC_ADDRESS or f"http://localhost:{settings.API_PORT}").rstrip("/")


def _at_second(url: str, seconds: int) -> str:
    place = urlsplit(url)
    host = (place.hostname or "").removeprefix("www.").removeprefix("m.")
    if host not in VIDEO_HOSTS:
        return urlunsplit(place._replace(fragment=f"t={seconds}"))  # what a browser's own player understands
    asked = [(name, value) for name, value in parse_qsl(place.query) if name not in ("t", "start")]
    return urlunsplit(place._replace(query=urlencode([*asked, ("t", f"{seconds}s")]), fragment=""))


def _at_words(url: str, anchor: str, text: str) -> str:
    """
    A link to a sentence on a page. Browsers scroll to it and mark it. One that
    can't find it goes to the heading, or to the top.
    """
    page, _, given = url.partition("#")
    anchor = quote(anchor, safe="") or given.partition(":~:")[0]
    cells = [cell for cell in (_plain(cell) for cell in text.strip().strip("|").split("|")) if cell]
    words = " ".join(cells).split()
    if not words:
        return f"{page}#{anchor}" if anchor else page
    if len(cells) > 1:  # a row of a table: from its first cell to its last
        first, last = cells[0].split()[:6], cells[-1].split()[-6:]
    elif len(words) > 12:
        first, last = words[:5], words[-5:]
    else:
        first, last = words, []
    wanted = ",".join(quote(" ".join(part), safe="").replace("-", "%2D") for part in (first, last) if part)
    return f"{page}#{anchor}:~:text={wanted}"
