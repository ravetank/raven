"""
app/citations.py
Follows the numbers that the model puts behind its sentences back to the place
each one stands for.
"""

import re
from dataclasses import dataclass

from app import places
from app.context import Excerpt
from app.guard import Guard

# [2], [1, 3], [Source 2] and 【2】, but not a link such as [2](...)
MARK = re.compile(r"\[(?:sources?:?\s*)?(\d{1,3}(?:\s*[,;&]\s*\d{1,3})*)\](?!\()|【(\d{1,3})[^】]{0,20}】", re.IGNORECASE)
UNFINISHED = re.compile(r"(?:\[[^\[\]\n]{0,40}\]?|【[^】\n]{0,24})$")  # may still become one, or a link
LINKED = re.compile(r"\[\\?\[(\d{1,3})\\?\]\]\((?:<[^>\s]*>|[^)\s]*)\)")
ENDS = re.compile(r"[.!?…:]['\")\]*_]*\s+(?=\S)|\n+")


@dataclass
class Citation:
    number: int    # of the excerpt
    sentence: str  # what the answer says
    quote: str     # what the document says
    url: str       # opens the document there
    place: str     # "page 12", "1:23" or a heading
    fit: float     # how much of the sentence the quote covers, by its words

    def as_data(self) -> dict:
        return {"number": self.number, "sentence": self.sentence, "quote": self.quote, "url": self.url,
                "place": self.place}


class Citer:
    """
    Reads an answer as it arrives. Turns numbers into links when wanted, and
    takes out numbers that stand for nothing.
    """

    def __init__(self, read: list[Excerpt], linked: bool, question: str = "", guard: Guard | None = None) -> None:
        self._guard = guard
        self.citations: list[Citation] = []
        self.read, self._linked, self._question = read, linked, question
        self._held = ""     # what can't be shown yet, because a mark may have begun
        self._said = ""     # the answer so far, without marks
        self._cited_to = 0  # where in it the last mark stood
        self._nearest = ""  # what stood between that and the mark before

    def add(self, piece: str) -> str:
        """Take in a piece, and give back what of the answer can be shown now."""
        return self._add(self._guard.add(piece) if self._guard else piece)

    def _add(self, piece: str) -> str:
        self._held += piece
        begun = UNFINISHED.search(self._held)
        # A finished mark waits for one more letter, which shows whether it is a link
        ready, self._held = (self._held[:begun.start()], self._held[begun.start():]) if begun else (self._held, "")
        return self._replace(ready)

    def rest(self) -> str:
        """What is left when nothing more comes."""
        shown = self._add(self._guard.rest()) if self._guard else ""
        ready, self._held = self._held, ""
        return shown + self._replace(ready)

    def _replace(self, text: str) -> str:
        shown, done = [], 0
        for mark in MARK.finditer(text):
            before = text[done:mark.start()]
            self._said += before
            shown.append(before)
            done = mark.end()
            if self._in_code():  # there [2] is an index
                shown.append(mark[0])
                self._said += mark[0]
                continue
            numbers = [int(number) for number in re.findall(r"\d+", mark[1] or mark[2])]
            shown.append("".join(self._cite(n) for n in numbers if 1 <= n <= len(self.read)))
        self._said += text[done:]
        return "".join([*shown, text[done:]])

    def _in_code(self) -> bool:
        if self._said.count("```") % 2:
            return True
        return self._said.rpartition("\n")[2].replace("```", "").count("`") % 2 == 1

    def _cite(self, number: int) -> str:
        sentence = _last_sentence(self._said)
        # "Green [1] or red [2]" makes two claims in one sentence
        if new := self._said[self._cited_to:].strip():
            self._nearest = _last_sentence(new)
        self._cited_to = len(self._said)
        found = places.best_quote(sentence, self.read[number - 1].passages, self._nearest, self._question)
        url = places.link(found.passage, found.start, found.text)
        place = places.in_words(found.passage, found.start)
        self.citations.append(Citation(number, sentence, found.text, url, place, round(found.fit, 3)))
        address = f"<{url}>" if re.search(r"[()]", url) else url
        return f"[\\[{number}\\]]({address})" if self._linked else f"[{number}]"


def _last_sentence(text: str) -> str:
    text = text.rstrip()
    ends = [match.end() for match in ENDS.finditer(text)]
    return text[ends[-1]:].strip() if ends else text.strip()


def without_links(text: str) -> str:
    """An earlier answer with plain numbers, as the model wrote it."""
    return LINKED.sub(r"[\1]", text)


