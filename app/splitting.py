"""
app/splitting.py
Cuts a document into passages: at its headings first, and by length where a
section is still too long.
"""

import re
from collections.abc import Iterator
from dataclasses import dataclass, field

HEADING = re.compile(r"(#{1,6})[ \t]+(\S.*?)[ \t#]*$")
FENCE = re.compile(r" {0,3}(`{3,}|~{3,})")
# Where a text may be cut, the best places first. Each keeps what it cuts after.
CUTS = [re.compile(cut) for cut in (
    r"(?<=\n)(?=\s*\n)|(?<=\n\n)",       # between paragraphs
    r"(?<=\n)",                          # between lines
    r"(?<=[.!?…])(?=\s)|(?<=[。！？])",   # between sentences
    r"(?<=\s)",                          # between words
)]


LONGEST_SHARED = 5000  # letters
PAGE = re.compile(r"--- Page (\d+) ---$")  # how preprocess.py marks where a page of a PDF begins


@dataclass
class Section:
    headings: tuple[str, ...]  # the heading it is under, after the ones above that
    text: str                  # its heading and what is under it
    pages: list[tuple[int, int]] = field(default_factory=list)  # (place in the text, the page that begins there)


@dataclass
class Piece:
    text: str
    headings: tuple[str, ...]
    page: int | None  # the page it begins on
    pages_at: list[tuple[int, int]] = field(default_factory=list)  # places in the text where another page begins
    in_code: bool = False  # it begins in the middle of a block of code


def count_tokens(text: str) -> int:
    """
    About how many tokens a model makes of a text. Counting exactly needs the
    model's own word list. This guess is on the high side for most texts.
    """
    count = 0
    for run in re.findall(r"[a-zA-Z]+|[0-9]+|[^\sa-zA-Z0-9]", text):
        count += 1 if len(run) < 3 else -(-len(run) // (3 if run[0].isdigit() else 6))
    return count


def split(text: str, longest: int, overlap: int) -> Iterator[Piece]:
    """A document in pieces of at most `longest` tokens, each with its headings and page."""
    for section in sections(text):
        for start, piece in cut(section.text, longest, overlap):
            pages = [page for place, page in section.pages if place <= start]
            inside = [(place - start, page) for place, page in section.pages if start < place < start + len(piece)]
            yield Piece(piece, section.headings, pages[-1] if pages else None,
                        [(0, pages[-1]), *inside] if pages and inside else inside, ends_in_code(section.text[:start]))


def ends_in_code(text: str) -> bool:
    """Whether a block of code is still open at the end of a text."""
    return len(re.findall(r"^\s*(?:[-*+:>]\s+)*(?:```|~~~)", text, re.MULTILINE)) % 2 == 1


def sections(text: str) -> Iterator[Section]:
    """
    Every heading with what is under it. A heading that is followed by another
    one straight away stays with that one, so no passage is only a heading.
    """
    above: list[tuple[int, str]] = []
    lines: list[str] = []
    pages: list[tuple[int, int]] = []
    length = 0
    fence = ""
    has_body = False

    def finished() -> Section:
        whole = "".join(lines)
        front = len(whole) - len(whole.lstrip())
        return Section(tuple(title for _, title in above), whole.strip(),
                       [(max(0, place - front), page) for place, page in pages])

    for line in text.splitlines(keepends=True):
        if page := PAGE.match(line.strip()):
            pages.append((length, int(page[1])))
            continue
        mark = FENCE.match(line)
        if mark and not fence:
            fence = mark[1]
        elif mark and mark[1].startswith(fence) and not line.strip(" \t\r\n`~"):
            fence = ""
        heading = None if fence or mark else HEADING.match(line.rstrip("\r\n"))
        if heading:
            if has_body:
                yield finished()
                lines, pages, length, has_body = [], [(0, page) for _, page in pages[-1:]], 0, False
            level = len(heading[1])
            above = [(depth, title) for depth, title in above if depth < level] + [(level, heading[2])]
        elif line.strip():
            has_body = True
        lines.append(line)
        length += len(line)
    if "".join(lines).strip():
        yield finished()


def cut(text: str, longest: int, overlap: int) -> list[tuple[int, str]]:
    """
    A text in pieces of at most `longest` tokens, each with its place in the
    text. A piece starts with the end of the one before, up to `overlap`
    tokens, so that a sentence keeps what came just before it.
    """
    if count_tokens(text) <= longest:
        return [(0, text)]
    bits = [(bit, count_tokens(bit)) for bit in _bits(text, longest)]
    pieces: list[tuple[int, str]] = []
    start = total = place = 0

    def add(end: int) -> None:
        piece = "".join(bit for bit, _ in bits[start:end])
        if piece.strip():
            pieces.append((place + len(piece) - len(piece.lstrip()), piece.strip()))

    for end, (_, size) in enumerate(bits):
        if total + size > longest:
            add(end)
            while start < end and (total > overlap or total + size > longest):
                total -= bits[start][1]
                place += len(bits[start][0])
                start += 1
        total += size
    add(len(bits))
    return pieces


def join(texts: list[str]) -> str:
    """Pieces that follow each other as one text again, without what they have in common."""
    whole = texts[0]
    for text in texts[1:]:
        shared = next((n for n in range(min(len(whole), len(text), LONGEST_SHARED), 0, -1) if whole.endswith(text[:n])), 0)
        # One letter in common is chance. Pieces only share whole sentences or words.
        whole += text[shared:] if shared > 8 else "\n\n" + text
    return whole


def _bits(text: str, longest: int, level: int = 0) -> Iterator[str]:
    """The text in the largest bits that fit, which together are the whole text."""
    if count_tokens(text) <= longest:
        yield text
    elif level < len(CUTS):
        for bit in CUTS[level].split(text):
            if bit:
                yield from _bits(bit, longest, level + 1)
    else:  # one endless word
        for start in range(0, len(text), longest):
            yield text[start:start + longest]
