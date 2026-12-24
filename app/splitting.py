"""
app/splitting.py
Cuts a document into passages: at its headings first, and by length where a
section is still too long.
"""

import re
from collections.abc import Iterator
from dataclasses import dataclass

HEADING = re.compile(r"(#{1,6})[ \t]+(\S.*?)[ \t#]*$")
FENCE = re.compile(r" {0,3}(`{3,}|~{3,})")
# Where a text may be cut, the best places first. Each keeps what it cuts after.
CUTS = [re.compile(cut) for cut in (
    r"(?<=\n)(?=\s*\n)|(?<=\n\n)",       # between paragraphs
    r"(?<=\n)",                          # between lines
    r"(?<=[.!?…])(?=\s)|(?<=[。！？])",   # between sentences
    r"(?<=\s)",                          # between words
)]


@dataclass
class Section:
    headings: tuple[str, ...]  # the heading it is under, after the ones above that
    text: str                  # its heading and what is under it


def count_tokens(text: str) -> int:
    """
    About how many tokens a model makes of a text. Counting exactly needs the
    model's own word list. This guess is on the high side for most texts.
    """
    count = 0
    for run in re.findall(r"[a-zA-Z]+|[0-9]+|[^\sa-zA-Z0-9]", text):
        count += 1 if len(run) < 3 else -(-len(run) // (3 if run[0].isdigit() else 6))
    return count


def sections(text: str) -> Iterator[Section]:
    """
    Every heading with what is under it. A heading that is followed by another
    one straight away stays with that one, so no passage is only a heading.
    """
    above: list[tuple[int, str]] = []
    lines: list[str] = []
    fence = ""
    has_body = False

    for line in text.splitlines(keepends=True):
        mark = FENCE.match(line)
        if mark and not fence:
            fence = mark[1]
        elif mark and mark[1].startswith(fence) and not line.strip(" \t\r\n`~"):
            fence = ""
        heading = None if fence or mark else HEADING.match(line.rstrip("\r\n"))
        if heading:
            if has_body:
                yield Section(tuple(title for _, title in above), "".join(lines).strip())
                lines, has_body = [], False
            level = len(heading[1])
            above = [(depth, title) for depth, title in above if depth < level] + [(level, heading[2])]
        elif line.strip():
            has_body = True
        lines.append(line)
    if "".join(lines).strip():
        yield Section(tuple(title for _, title in above), "".join(lines).strip())


def cut(text: str, longest: int, overlap: int) -> list[str]:
    """
    A text in pieces of at most `longest` tokens. Each starts with the end of
    the one before, up to `overlap` tokens, so that a sentence keeps what came
    just before it.
    """
    if count_tokens(text) <= longest:
        return [text]
    bits = [(bit, count_tokens(bit)) for bit in _bits(text, longest)]
    pieces: list[str] = []
    start = total = 0
    for end, (_, size) in enumerate(bits):
        if total + size > longest:
            pieces.append("".join(bit for bit, _ in bits[start:end]))
            while start < end and (total > overlap or total + size > longest):
                total -= bits[start][1]
                start += 1
        total += size
    pieces.append("".join(bit for bit, _ in bits[start:]))
    return [piece.strip() for piece in pieces if piece.strip()]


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
