"""
benchmark/links.py
Follows a citation for every part of every answer in the benchmark, and looks
in the original whether it opens the right place: the page of a PDF, the
moment of a video, or the sentence on a page.

This takes the passage that proves an answer as found, so it says nothing
about the search. It needs no models and no internet.
"""

import json
import re
from collections.abc import Iterator
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from bs4 import BeautifulSoup, NavigableString, Tag

from app import places
from app.collecting import read_text
from app.store import Passage
from benchmark import materials
from benchmark.question_set import Question, holds, proves, same_file, squash

NEARBY = 10   # seconds that a link into a video may be off
WANTED = 98   # percent of the citations that have to open the right place
SCREEN = 800  # letters that the words of the proof may be away from the marked ones, so that both are in view
INLINE = {"a", "abbr", "b", "bdi", "cite", "code", "del", "dfn", "em", "font", "i", "ins", "kbd", "mark", "q", "s", "samp",
          "small", "span", "strong", "sub", "sup", "tt", "u", "var", "wbr"}


@dataclass
class Followed:
    question: str
    link: str
    wrong: str = ""  # what is wrong with it, or nothing


# ── a page as a browser searches it ────────────────────────────────────────────

class Page:
    """
    The lines of text on a page, in order, and where each anchor stands. A
    browser finds the words of a link only between two breaks, at whole words.
    """

    def __init__(self, soup: BeautifulSoup) -> None:
        self.blocks = [""]
        self.anchors: dict[str, int] = {}
        self._walk(soup)
        self.blocks = [" ".join(block.split()).casefold() for block in self.blocks]

    def _walk(self, tag: Tag, as_typed: bool = False) -> None:
        for part in tag.children:
            if isinstance(part, NavigableString):
                if type(part) is NavigableString:  # and not a comment
                    first, *lines = str(part).split("\n") if as_typed else [str(part)]
                    self.blocks[-1] += first
                    self.blocks += lines
            elif part.name in ("script", "style", "template", "noscript", "title"):
                continue
            elif part.name == "br":
                self.blocks.append("")
            else:
                apart = part.name not in INLINE
                if apart:
                    self.blocks.append("")
                for name in (part.get("id"), part.get("name") if part.name == "a" else None):
                    if name:
                        self.anchors.setdefault(name, len(self.blocks) - 1)
                self._walk(part, as_typed or part.name == "pre")
                if apart:
                    self.blocks.append("")

    def find(self, words: str, after: tuple[int, int] = (0, 0)) -> tuple[int, int] | None:
        """The block and the place in it where these words begin."""
        wanted = re.compile(rf"(?<!\w){re.escape(' '.join(words.split()).casefold())}(?!\w)" if words[-1:].isalnum()
                            else re.escape(" ".join(words.split()).casefold()))
        for number in range(after[0], len(self.blocks)):
            if match := wanted.search(self.blocks[number], after[1] if number == after[0] else 0):
                return number, match.start()
        return None

    def between(self, first: str, last: str = "") -> str:
        """What a browser marks for a link to these words, or nothing if it can't find them."""
        begin = self.find(first)
        if begin is None:
            return ""
        if not last:
            return self.blocks[begin[0]][begin[1]:begin[1] + len(" ".join(first.split()))]
        end = self.find(last, (begin[0], begin[1] + len(" ".join(first.split()))))
        if end is None:
            return ""
        until = end[1] + len(" ".join(last.split()))
        if end[0] == begin[0]:
            return self.blocks[end[0]][begin[1]:until]
        return "\n".join([self.blocks[begin[0]][begin[1]:], *self.blocks[begin[0] + 1:end[0]], self.blocks[end[0]][:until]])


# ── originals ──────────────────────────────────────────────────────────────────

def _original(collection: str, file: str) -> Path:
    """The original of a document that Proofcrow's readers made."""
    for folder in (materials.ORIGINALS / collection, materials.WRITTEN / collection):
        for path in (folder / file, folder / file.removesuffix(".md"), folder / Path(file).with_suffix(".pdf")):
            if path.is_file():
                return path
    raise materials.MaterialError(f"The original of {collection}/{file} is gone. Run `python -m benchmark prepare` again")


@cache
def _page(path: Path) -> Page:
    if path.suffix == ".html":
        return Page(BeautifulSoup(path.read_bytes(), "html.parser"))
    page = Page(BeautifulSoup("", "html.parser"))  # Proofcrow shows a text as it is
    page.blocks = [" ".join(line.split()).casefold() for line in read_text(path).splitlines()]
    return page


@cache
def _pdf_pages(path: Path) -> list[str]:
    import pypdfium2

    with pypdfium2.PdfDocument(path) as pdf:
        return [page.get_textpage().get_text_bounded() for page in pdf]


def _seconds_of(collection: str, file: str, words: str) -> list[float]:
    """Every moment at which these words begin in the captions."""
    captions = materials.READ / collection / f"{Path(file).stem}.captions.json"
    said, starts = "", []
    for seconds, line in json.loads(captions.read_text("utf-8"))["lines"]:
        starts.append((len(said), seconds))
        said += squash(line)
    wanted = squash(words)
    return [next(s for place, s in reversed(starts) if place <= found.start())
            for found in re.finditer(re.escape(wanted), said)]


# ── following ──────────────────────────────────────────────────────────────────

def _fault(link: str, passage: Passage, proof: str) -> str:
    """What is wrong with where a link goes, or nothing if it opens the place of the proof."""
    original, place = _original(passage.source, passage.file), urlsplit(link)
    if original.suffix == ".pdf":
        number = int(parse_qs(place.fragment).get("page", ["0"])[0])
        there = [n for n, text in enumerate(_pdf_pages(original), 1) if holds(text, proof)]
        return "" if number in there else f"it opens page {number}, and the words are on {there or 'no page'}"
    if original.suffix == ".vtt":
        second = int(parse_qs(place.query).get("t", ["-1"])[0].rstrip("s"))
        said = _seconds_of(passage.source, passage.file, proof)
        close = any(-NEARBY <= second - at <= NEARBY for at in said)
        return "" if close else f"it opens second {second}, and the words are said at {said}"

    anchor, _, wanted = place.fragment.partition(":~:text=")
    page = _page(original)
    if anchor and unquote(anchor) not in page.anchors:
        return f"the page has no #{unquote(anchor)}"
    if not wanted:
        return "it doesn't go to a sentence"
    marked = page.between(*(unquote(part) for part in wanted.split(",")))
    if not marked:
        return "a browser can't find the words on the page"
    if len(marked) > 1500:
        return f"a browser would mark {len(marked)} letters"
    whole = squash("\n".join(page.blocks))
    here = [m.start() for m in re.finditer(re.escape(squash(marked)), whole)]
    there = [m.start() for m in re.finditer(re.escape(squash(proof)), whole)] or [
        whole.find(squash(line)) for line in proof.splitlines() if squash(line) in whole]
    if not there:
        return "the proof isn't on the page"
    off = min((max(0, t - h - len(squash(marked)), h - t - len(squash(proof))) for h in here for t in there), default=SCREEN)
    return "" if off < SCREEN else f"it marks words {off} letters away: {marked[:90]!r}"


def _passages(collection: str) -> dict[str, list[Passage]]:
    from app.ingest import find_files, split_file

    folder = materials.READ / collection
    files = {path.relative_to(folder).as_posix(): path for path in find_files(folder)}
    return {file: split_file(path, collection, file, "") for file, path in files.items()}


def follow(questions: list[Question]) -> Iterator[Followed]:
    """One citation for every part of the proof of every question."""
    split = {name: _passages(name) for name in dict.fromkeys(q.collection for q in questions)}
    for q in questions:
        for number, item in enumerate(q.proof):
            held = [
                (passages, at) for file, passages in split[q.collection].items()
                if any(same_file(file, quote.file) for quote in item)
                for at, passage in enumerate(passages) if number in proves(passage.source, file, passage.text, q)
            ]
            if not held:
                yield Followed(q.id, "", "no passage holds the proof")
                continue
            passages, at = held[0]
            around = passages[max(0, at - 1):at + 2]  # what the model reads at once
            # An answer can have several sentences, and each has its own citation
            said = [s for s in re.split(r"(?<=[.!?])\s+", q.answer) if s]
            quotes = [places.best_quote(sentence, around, question=q.ask) for sentence in said]
            links = [places.link(quote.passage, quote.start, quote.text) for quote in quotes]
            proofs = [quote.text for quote in item if same_file(passages[at].file, quote.file)]
            faults = [_fault(link, quote.passage, proof) for link, quote in zip(links, quotes, strict=True) for proof in proofs]
            good = "" in faults
            shown = links[faults.index("") // len(proofs)] if good else links[0]
            yield Followed(q.id, shown, "" if good else "; ".join(dict.fromkeys(faults)))


def every_sentence(collections: list[str]) -> Iterator[Followed]:
    """A link to every sentence of every page, to see whether browsers can find them."""
    for collection in collections:
        for file, passages in _passages(collection).items():
            original = _original(collection, file)
            if original.suffix in (".pdf", ".vtt"):
                continue
            for passage in passages:
                for start, text in places._parts(passage):
                    link = places.link(passage, start, text)
                    wanted = link.partition(":~:text=")[2]
                    found = wanted and _page(original).between(*(unquote(part) for part in wanted.split(",")))
                    yield Followed(f"{collection}/{file}", link, "" if found else f"can't be found: {text.strip()[:140]!r}")


