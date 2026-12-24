"""
app/context.py
Chooses what the model gets to read. Searching works best with small passages,
and answering with the text around them. So the passages that were found go in
first, and then what stands before and after them, as far as there is room.
"""

from dataclasses import dataclass

from app.splitting import count_tokens, join
from app.store import Passage

REACH = 2  # passages before and after one that was found


@dataclass
class Excerpt:
    """A stretch of one document, made of passages that follow each other."""
    text: str
    best: Passage  # the one that fits the question best
    passages: list[Passage]
    facts: bool = False  # it is a table of facts, and not the text itself


def excerpts(found: list[Passage], around: list[Passage], room: int) -> list[Excerpt]:
    """
    What to read, best first, in at most `room` tokens. `found` holds the
    passages that were found, best first, and `around` what is near them.
    """
    if not found:
        return []
    near = {_place(p): p for p in around} | {_place(p): p for p in found}
    chosen: dict[tuple, Passage] = {}

    def take(place: tuple) -> None:
        nonlocal room
        if place in near and place not in chosen:
            size = count_tokens(near[place].about_and_text)
            if size <= room or not chosen:  # never nothing at all
                chosen[place] = near[place]
                room -= size

    for passage in found:
        take(_place(passage))
    for step in range(1, REACH + 1):
        for passage in found:
            for number in (passage.number + step, passage.number - step):
                # Only onto what is there already, so that an excerpt has no holes
                nearer = number - 1 if number > passage.number else number + 1
                if (*_document(passage), nearer) in chosen:
                    take((*_document(passage), number))

    runs: list[list[Passage]] = []
    for place in sorted(chosen):
        if runs and (*_document(runs[-1][-1]), runs[-1][-1].number + 1) == place:
            runs[-1].append(chosen[place])
        else:
            runs.append([chosen[place]])
    order = {_place(p): rank for rank, p in enumerate(found)}
    made = [
        Excerpt(join([p.text for p in run]), min(run, key=lambda p: order.get(_place(p), len(order))), run)
        for run in runs
    ]
    return sorted(made, key=lambda excerpt: order[_place(excerpt.best)])


def _document(passage: Passage) -> tuple[str, str, str]:
    return passage.source, passage.file, passage.version


def _place(passage: Passage) -> tuple[str, str, str, int]:
    return (*_document(passage), passage.number)
