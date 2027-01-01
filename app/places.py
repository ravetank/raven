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
from app.splitting import ends_in_code
from app.store import Passage
from config import settings

WORD = re.compile(r"\w+(?:[.,:/'’]\w+)*")
LINK_ADDRESS = re.compile(r"""\]\([^()\s]*(?:\([^()\s]*\)[^()\s]*)*(?:\s+["'][^"']*["'])?\)""")
LINK = re.compile(r"\[((?:[^\[\]]|\[[^\[\]]*\])*)" + LINK_ADDRESS.pattern)
FENCE = re.compile(r"\s*(?:```|~~~)")
HEADING = re.compile(r"\s*#{1,6}\s")
ROW = re.compile(r"\s*\|")
NOTHING = re.compile(r"[\s|:=*_-]*$|\s*--- Page \d+ ---\s*$")           # empty, a line across, or the rule under a table's head
MARK = re.compile(r"(?:\s*(?:>|[-*+]\s|\d{1,3}[.)]\s|:\s))+\s*")      # a quote, an item of a list or a definition
QUOTED = re.compile(r"\s*(?:>\s*)*")
END = re.compile(r"""(?P<word>\S*?)[.!?…]+["'”’)\]*_`]*(?=\s)|[。！？]""")
SHORT = frozenset("e.g i.e cf vs etc no nr fig sec ch vol dr mr mrs ms prof st inc ltd approx ca resp al".split())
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
    kept: list[str] = []

    def keep(match: re.Match) -> str:
        kept.append(match[2] if match[1] else match[3])
        return f"\ue000{len(kept) - 1}\ue001"

    text = MARK.sub("", text, count=1) if MARK.match(text) else re.sub(r"^\s*#{1,6}\s+", "", text)
    text = re.sub(r"(`+)(.+?)\1|\\([\\`*_{}\[\]()#+\-.!|<>~=])", keep, text, flags=re.DOTALL)  # what isn't Markdown
    text = re.sub(r"\n\s*>+", "\n", text)
    text = re.sub(r"!\[[^\]]*" + LINK_ADDRESS.pattern, "", text)
    text = LINK_ADDRESS.sub("", LINK.sub(r"\1", text))
    text = re.sub(r"<(https?://[^\s>]+)>", r"\1", text)
    text = re.sub(r"\*\*|__|`|(?<!\w)[*_]|[*_](?!\w)", "", text)
    text = re.sub("\ue000(\\d+)\ue001", lambda match: kept[int(match[1])], text)
    return " ".join(text.split())


@dataclass
class Sentence:
    start: int  # its place in the text
    text: str
    kind: str   # "words", "row" of a table, "code" or "heading"


def sentences(text: str, code: bool = False) -> list[Sentence]:
    """
    The sentences, table rows, lines of code and headings of a text, as they
    stand there. `code` says that it begins in the middle of a block of code.
    """
    found: list[Sentence] = []
    paragraph: tuple[int, int] | None = None

    def finish() -> None:
        nonlocal paragraph
        if paragraph:
            found.extend(_split(text, *paragraph))
        paragraph = None

    place = 0
    for line in text.splitlines(keepends=True):
        begin, place = place, place + len(line)
        end = begin + len(line.rstrip())
        mark = (QUOTED if code else MARK).match(line)
        begin += mark.end() if mark else len(line) - len(line.lstrip())
        rest = text[begin:end]
        kind = "code" if code and not FENCE.match(rest) else "heading" if HEADING.match(rest) else "row" if ROW.match(rest) else ""
        if (mark and not code) or kind or not rest or FENCE.match(rest) or NOTHING.match(rest):
            finish()
        if FENCE.match(rest):
            code = not code
        elif not rest or (NOTHING.match(rest) and not code):
            continue
        elif kind:
            found.append(Sentence(begin, rest, kind))
        else:
            paragraph = (paragraph[0] if paragraph else begin, end)
    finish()
    return found


def _split(text: str, start: int, end: int) -> Iterator[Sentence]:
    """The sentences of one paragraph."""
    # A full stop in the address behind a link ends nothing
    seen = LINK_ADDRESS.sub(lambda match: "]" + "_" * (len(match[0]) - 1), text[start:end])
    begin = 0
    for match in END.finditer(seen):
        after = seen[match.end():].lstrip()[:1]
        word = (match["word"] or "").strip("(\"'“*_").lower()
        initial = len(word) == 1 and word.isalpha() and not re.search(r"\d\s*$", seen[:match.start()])  # but "12 V." can end
        if after.islower() or word in SHORT or initial:
            continue
        yield Sentence(start + begin, text[start + begin:start + match.end()], "words")
        begin = match.end() + len(seen[match.end():]) - len(seen[match.end():].lstrip())
    if begin < len(seen):
        yield Sentence(start + begin, text[start + begin:end], "words")


@dataclass
class Quote:
    passage: Passage
    start: int  # its place in the passage's text
    text: str   # as it stands there
    fit: float  # how much of the sentence it covers, from 0 to 1, whatever the question says
    news: float = 0.0  # the same for what the question didn't say yet. 0 when a number is another one


def best_quote(sentence: str, passages: list[Passage], nearest: str = "", question: str = "") -> Quote:
    """
    The sentence or table row in these passages that a sentence of an answer
    goes back to: the one that shares the most telling words and numbers.
    Words in `nearest`, the part right in front of the citation, count double.
    Words of the question count a little, because "Pin one [1]" leaves out what
    it is about.
    """
    parts = [(passage, start, text) for passage in passages for start, text in _parts(passage)]
    words = [_telling(text) for _, _, text in parts]
    seen = Counter(word for found in words for word in found)
    said, close = _telling(sentence), _telling(nearest)
    asked = said | _telling(question)

    def worth_of(word: str) -> float:
        # A word that stands in few places says more, and so does a number
        rare = math.log(1 + len(parts) / seen[word]) * (2 if word[0].isdigit() else 1)
        return rare * (2 if word in close else 1 if word in said else 0.3)

    worth = {word: worth_of(word) for word in asked if seen[word]}
    total = sum(worth.get(word, 1) for word in said)
    best, most = 0, 0.0
    for number, found in enumerate(words):
        shared = sum(worth.get(word, 0) for word in found & asked)
        shared /= 1 + 0.04 * len(found)  # of two that say the same, the shorter one
        if shared > most:
            best, most = number, shared
    fit = sum(worth[word] for word in words[best] & said) / total if most and total else 0.0
    # What the question is about opens closer to the answer than the top of the page
    if not most or (fit < UNSURE and not question):
        return Quote(passages[0], 0, "", 0.0)
    passage, start, text = parts[best]
    return Quote(passage, start + len(text) - len(text.lstrip()), text.strip(), fit, _news(said - _telling(question), words, best, seen))


def _news(told: set[str], words: list[set[str]], best: int, seen: Counter) -> float:
    if any(word[0].isdigit() and word not in words[best] for word in told):
        return 0.0
    worth = {word: math.log(1 + len(words) / (seen[word] or 1)) * (2 if word[0].isdigit() else 1) for word in told}
    return sum(worth[word] for word in told & words[best]) / sum(worth.values()) if told else 0.0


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
    every = sentences(text, bool(passage.details.get("in_code")))
    # A heading often repeats the question. What answers it stands below
    for sentence in [s for s in every if s.kind != "heading"] or every:
        if not _plain(sentence.text):
            continue  # only a picture
        if sentence.kind == "code" or len(sentence.text.split()) <= LONG:
            yield sentence.start, sentence.text
        elif sentence.kind == "row":
            for cell in re.finditer(r"(?:\\.|[^|\\])+", sentence.text):
                yield from _stretches(sentence.start + cell.start(), cell[0])
        else:
            yield from _stretches(sentence.start, sentence.text)


def _stretches(start: int, text: str) -> Iterator[tuple[int, str]]:
    """A long sentence in overlapping pieces, none of which begins or ends inside the address of a link."""
    words = list(re.finditer(r"\S+", LINK_ADDRESS.sub(lambda match: "]" + "_" * (len(match[0]) - 1), text)))
    for first in range(0, max(1, len(words) - LONG // 4), LONG // 4) if words else ():
        stretch = words[first:first + LONG // 2]
        yield start + stretch[0].start(), text[stretch[0].start():stretch[-1].end()]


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
        in_code = ends_in_code(passage.text[:start]) != bool(passage.details.get("in_code"))
        return _at_words(url, str(passage.details.get("anchor") or ""), _on_page(text, in_code))
    path = f"/documents/{passage.source}/{passage.file}"
    allowed = access.pass_for(path)
    here = f"{_proofcrow()}{quote(path)}" + (f"?pass={allowed}" if allowed else "")
    if passage.details.get("original"):
        return f"{here}#page={page}" if page else here
    return _at_words(here, "", [line.split() for line in text.splitlines() if line.strip()])  # it opens as it is


def _proofcrow() -> str:
    return (settings.PUBLIC_ADDRESS or f"http://localhost:{settings.API_PORT}").rstrip("/")


def _at_second(url: str, seconds: int) -> str:
    place = urlsplit(url)
    host = (place.hostname or "").removeprefix("www.").removeprefix("m.")
    if host not in VIDEO_HOSTS:
        return urlunsplit(place._replace(fragment=f"t={seconds}"))  # what a browser's own player understands
    asked = [(name, value) for name, value in parse_qsl(place.query) if name not in ("t", "start")]
    return urlunsplit(place._replace(query=urlencode([*asked, ("t", f"{seconds}s")]), fragment=""))


def _on_page(text: str, code: bool) -> list[list[str]]:
    """The words of a quote as a web page shows them. A browser can't find words with a line's end in between."""
    if code:
        lines = text.splitlines()
    elif ROW.match(text):
        lines = [_plain(cell) for cell in re.split(r"(?<!\\)\|", text)]
    else:
        lines = [_plain(line) for line in re.split(r"(?:  |\\)\n", text)]
    return [line.split() for line in lines if line.strip()]


def _at_words(url: str, anchor: str, lines: list[list[str]]) -> str:
    """
    A link to a sentence on a page. Browsers scroll to it and mark it. One that
    can't find it goes to the heading, or to the top.
    """
    page, _, given = url.partition("#")
    anchor = quote(anchor, safe="") or given.partition(":~:")[0]
    if not lines:
        return f"{page}#{anchor}" if anchor else page
    if len(lines) > 2 and len(lines[-1]) < 3 and len(lines[-2]) > 2 and "|" not in lines[0]:
        lines = lines[:-1]  # one or two words at the end could stand anywhere
    first, last = lines[0], lines[-1] if len(lines) > 1 else []
    if not last and len(first) > 12:
        first, last = first[:5], first[-5:]
    wanted = ",".join(quote(" ".join(part), safe="").replace("-", "%2D") for part in (first[:12], last[-5:]) if part)
    return f"{page}#{anchor}:~:text={wanted}"
