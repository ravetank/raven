"""
app/guided.py
Searches the way a person does: read what was found, see what is still missing,
and look for that. One search finds the log that names a power supply. Only the
second one, for that name, finds the invoice with its price.

The model that writes the answers does the looking. Its request begins exactly
like the one for the answer, so a server that remembers what it read last, as
llama.cpp, vLLM and TabbyAPI do, has nothing to read twice when the first
search was enough. It can only search your collections, and nothing else.
"""

import itertools
import logging
from collections.abc import Callable
from dataclasses import dataclass, field

from app.context import Excerpt
from app.errors import ProofcrowError
from app.model_server import complete, objects_in
from app.store import Passage
from config.settings import GUIDED_ROUNDS, GUIDED_SEARCHES

log = logging.getLogger("proofcrow")

FROM_EACH = 4   # passages that one search may add
LONGEST = 200   # letters of a search
MOST_TITLES = 20

GUIDE = """Don't answer yet. First check whether the excerpts hold everything that the answer needs.

Take the question apart: every thing it asks for, and every fact you need on the way there. An excerpt often names \
something whose details stand in another document, such as a person, a part, a product, a version, an event or a date. \
Then search for that name, and not for the words of the question again.

Reply with JSON only:
- missing: what the answer needs and no excerpt says, in one sentence. Empty if nothing is missing.
- searches: up to {most} searches for it, each in a few words that the document itself would use, with the exact names \
from the excerpts. One search for each missing thing. Empty if nothing is missing.
- useful: the numbers of the excerpts that the answer needs. Empty if nothing is missing."""

FORM = {
    "type": "json_schema",
    "json_schema": {"name": "next_step", "strict": True, "schema": {
        "type": "object", "additionalProperties": False, "required": ["missing", "searches", "useful"],
        "properties": {
            "missing": {"type": "string"},
            "searches": {"type": "array", "items": {"type": "string"}},
            "useful": {"type": "array", "items": {"type": "integer"}},
        },
    }},
}


@dataclass
class Step:
    """One more look: what was missing, what Proofcrow searched for, and how many new passages that brought."""
    missing: str
    searches: list[str]
    found: int = 0


@dataclass
class _Wish:
    missing: str = ""
    searches: list[str] = field(default_factory=list)
    useful: list[int] = field(default_factory=list)


def search(
    passages: list[Passage],
    read: Callable[[list[Passage]], list[Excerpt]],
    messages: Callable[[list[Excerpt], str], list[dict]],
    find: Callable[[str], list[Passage]],
    titles: Callable[[set[tuple[str, str]]], list[str]],
    tell: Callable[[str, object], None] = lambda what, about: None,
) -> tuple[list[Excerpt], list[Step]]:
    """
    Look on until nothing is missing, nothing new turns up, or GUIDED_ROUNDS is
    reached. Returns what the model gets to read, and the steps taken.

    passages: what the first search found, best first
    read:     makes what the model reads out of passages
    messages: the request to the model, for what it reads and what it is told to do
    find:     searches for some words
    titles:   documents that may matter too, without the ones named
    tell:     hears of every step, and may stop the search by raising something
    """
    steps: list[Step] = []
    order, useful = list(passages), []
    excerpts = read(order)
    while len(steps) < GUIDED_ROUNDS:
        wish = _ask(messages(excerpts, _instruction(excerpts, steps, titles)))
        done = {words.casefold() for step in steps for words in step.searches}
        searches = [words for words in dict.fromkeys(wish.searches) if words.casefold() not in done][:GUIDED_SEARCHES]
        if not searches:
            break
        tell("searching", searches)
        seen = {passage.id for passage in order} | {p.id for excerpt in excerpts for p in excerpt.passages}
        new = _in_turns([[p for p in find(words) if p.id not in seen][:FROM_EACH] for words in searches])
        steps.append(Step(wish.missing, searches, len(new)))
        if not new:
            excerpts = read(order)  # stored facts may still have been found
            break
        useful += [p for n in wish.useful if 0 < n <= len(excerpts) and not excerpts[n - 1].facts
                   for p in excerpts[n - 1].passages if p.id in {q.id for q in order}]
        order = _once([*useful, *new, *order])
        excerpts = read(order)
    return excerpts, steps


def _instruction(excerpts: list[Excerpt], steps: list[Step], titles: Callable) -> str:
    parts = [GUIDE.format(most=GUIDED_SEARCHES)]
    if steps:
        parts.append("Searched for already: " + "; ".join(words for step in steps for words in step.searches))
    if others := titles({(p.source, p.file) for excerpt in excerpts for p in excerpt.passages})[:MOST_TITLES]:
        parts.append("Other documents that may matter:\n" + "\n".join(f"- {title}" for title in others))
    return "\n\n".join(parts)


def _ask(messages: list[dict]) -> _Wish:
    """What the model wants to look for. Nothing, when its reply is of no use: then it answers from what there is."""
    try:
        said = complete(messages, {"temperature": 0, "max_tokens": 1500, "response_format": FORM}).text
    except ProofcrowError as error:
        if error.code in ("answer_empty", "model_server_error"):
            log.warning("The model couldn't say what is missing, so Proofcrow answers from the first search. %s", error.message)
            return _Wish()
        raise
    item = next((each for each in objects_in(said) if "searches" in each), {})
    searches, useful = item.get("searches"), item.get("useful")
    return _Wish(
        str(item.get("missing") or "").strip()[:500],
        [" ".join(words.split())[:LONGEST] for words in searches if isinstance(words, str) and words.strip()]
        if isinstance(searches, list) else [],
        [number for number in useful if isinstance(number, int)] if isinstance(useful, list) else [],
    )


def _in_turns(lists: list[list[Passage]]) -> list[Passage]:
    """The best of every search first, then the second best of every one."""
    return _once([p for row in itertools.zip_longest(*lists) for p in row if p is not None])


def _once(passages: list[Passage]) -> list[Passage]:
    return list({passage.id: passage for passage in reversed(passages)}.values())[::-1]
