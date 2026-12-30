"""
benchmark/question_set.py
Reads the questions, and decides whether a passage proves an answer.

A question names its proof as short exact quotes, never as passage numbers. So
the same questions can judge any reader, splitter, embedder or store.
"""

import hashlib
import json
import re
import tomllib
import unicodedata
from dataclasses import dataclass
from difflib import SequenceMatcher
from math import ceil
from pathlib import Path

HERE = Path(__file__).resolve().parent
QUESTIONS_DIR = HERE / "questions"

KINDS = {
    "fact": "one fact",
    "number": "a number, size, price or date",
    "steps": "how to do something",
    "cause": "why something happens",
    "version": "right for one version, model or year, wrong for another",
    "several": "needs more than one passage",
    "none": "the documents don't hold the answer",
}
USES = {  # which kind of use each collection stands for
    "radio": "gear manuals",
    "science-kit": "gear manuals",
    "synths": "gear manuals",
    "overclocking": "tuning notes and logs",
    "backups": "software documents",
    "music-library": "software documents",
    "papers": "research papers",
    "household": "household and work paperwork",
    "workshop": "household and work paperwork",
    "videos": "video",
}
NEAREST_MATCH = 0.92  # how alike a badly read quote must still be
CUT_QUOTE = 0.7       # how much of a quote must be left where a passage was cut


@dataclass(frozen=True)
class Quote:
    file: str
    text: str


@dataclass(frozen=True)
class Question:
    id: str
    collection: str
    kind: str
    ask: str
    answer: str
    facts: tuple[str, ...] = ()
    # Every item has to be found. Inside an item, any one of the quotes will do.
    proof: tuple[tuple[Quote, ...], ...] = ()
    near: tuple[Quote, ...] = ()  # for "none": the passage most likely to mislead

    @property
    def answerable(self) -> bool:
        return self.kind != "none"

    @property
    def use(self) -> str:
        return USES.get(self.collection, "your own collections")

    @property
    def mark(self) -> str:
        """Changes when the question does, so that an old review of it no longer counts."""
        content = [self.collection, self.kind, self.ask, self.answer, self.facts,
                   [[(q.file, q.text) for q in item] for item in self.proof], [(q.file, q.text) for q in self.near]]
        return hashlib.sha256(json.dumps(content, ensure_ascii=False).encode()).hexdigest()[:12]


def _quotes(parts: list[str], where: str) -> tuple[Quote, ...]:
    if len(parts) % 2 or not parts:
        raise ValueError(f"{where}: quotes come in pairs of a file name and the words in it")
    return tuple(Quote(file, text) for file, text in zip(parts[::2], parts[1::2], strict=True))


def read_file(path: Path) -> list[Question]:
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    return [
        Question(
            id=q["id"], collection=data["collection"], kind=q["kind"], ask=q["ask"], answer=q["answer"],
            facts=tuple(q.get("facts", ())),
            proof=tuple(_quotes(item, q["id"]) for item in q.get("proof", ())),
            near=tuple(quote for item in q.get("near", ()) for quote in _quotes(item, q["id"])),
        )
        for q in data["question"]
    ]


def read_all(extra: Path | None = None) -> list[Question]:
    """Every question. `extra` is a folder of your own ones, which never go to GitHub."""
    folders = [QUESTIONS_DIR, *([extra] if extra and extra.is_dir() else [])]
    return [q for folder in folders for path in sorted(folder.glob("*.toml")) for q in read_file(path)]


# ── does this passage prove it? ────────────────────────────────────────────────

LINK_ADDRESS = re.compile(r"""\]\([^()\s]*(?:\([^()\s]*\)[^()\s]*)*(?:\s+["'][^"']*["'])?\)""")


def squash(text: str) -> str:
    """
    Only the letters and digits, in lower case. Readers differ in spaces, line
    breaks, hyphens at a line's end, curly quotes and Markdown signs, and none
    of that changes what a passage says. The address behind a link isn't text.
    """
    text = LINK_ADDRESS.sub("]", text)
    return "".join(c for c in unicodedata.normalize("NFKC", text).casefold() if c.isalnum())


def _digits(text: str) -> list[str]:
    return re.findall(r"\d+", text)


def _stands_alone(text: str, start: int, end: int) -> bool:
    """A match may not begin or end in the middle of a number, so that 16 isn't found in 160."""
    before = start > 0 and text[start].isdigit() and text[start - 1].isdigit()
    after = end < len(text) and text[end - 1].isdigit() and text[end].isdigit()
    return not before and not after


def holds(passage: str, quote: str) -> bool:
    """
    Whether a passage holds a quote. Three ways count: word for word; cut off
    by the edge of the passage with most of it left; or read badly, as from a
    scan, with a few letters wrong. Numbers always have to be exact.
    """
    text, wanted = squash(passage), squash(quote)
    if not wanted:
        return False
    start = text.find(wanted)
    while start >= 0:
        if _stands_alone(text, start, start + len(wanted)):
            return True
        start = text.find(wanted, start + 1)

    # Cut in two by the splitter, with every number in the part that is here
    for length in range(len(wanted) - 1, ceil(len(wanted) * CUT_QUOTE) - 1, -1):
        if text.startswith(wanted[-length:]) and not _digits(wanted[:-length]):
            return True
        if text.endswith(wanted[:length]) and not _digits(wanted[length:]):
            return True

    # A few letters read wrongly: look around the longest part that is right
    match = SequenceMatcher(None, text, wanted, autojunk=False).find_longest_match()
    if match.size < max(8, len(wanted) // 4):
        return False
    start = max(0, match.a - match.b)
    window = text[start:start + len(wanted)]
    alike = SequenceMatcher(None, window, wanted, autojunk=False).ratio()
    whole = _stands_alone(text, start, start + len(window))
    return alike >= NEAREST_MATCH and whole and _digits(window) == _digits(wanted)


def same_file(stored: str, wanted: str) -> bool:
    """
    Whether a stored document is the one a quote names. Proofcrow's readers add
    .md or .txt to the original's name, and the original may be in a folder.
    """
    names = {stored, re.sub(r"\.(md|txt)$", "", stored)}
    return any(name == wanted or name.endswith("/" + wanted) for name in names)


def proves(collection: str, file: str, text: str, question: Question) -> set[int]:
    """Which items of a question's proof this passage holds."""
    if collection != question.collection:
        return set()
    return {
        number for number, item in enumerate(question.proof)
        if any(same_file(file, quote.file) and holds(text, quote.text) for quote in item)
    }


def facts_prove(collection: str, file: str, table: str, question: Question) -> set[int]:
    """
    Which items of the proof a table of facts holds. A fact quotes only a few
    words, so most of the shorter of the two quotes has to be in the other,
    with every number that the proof needs.
    """
    if collection != question.collection:
        return set()
    rows = [(squash(row), squash(row.strip(" |").rpartition("|")[2])) for row in table.splitlines()]

    def shows(row: str, words: str, quote: str) -> bool:
        wanted = squash(quote)
        shared = SequenceMatcher(None, words, wanted, autojunk=False).find_longest_match().size
        return bool(words) and shared >= 0.6 * min(len(words), len(wanted)) and all(n in row for n in _digits(quote))

    return {
        number for number, item in enumerate(question.proof)
        if any(same_file(file, quote.file) and shows(row, words, quote.text) for quote in item for row, words in rows)
    }


# ── is the answer right? ───────────────────────────────────────────────────────

def _plain(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).casefold().replace("’", "'")
    text = re.sub(r"(?<=\d)[,\s](?=\d{3}\b)", "", text)  # 1,215 and 1 215 are 1215, and so is 1,215.00
    text = re.sub(r"(?<=\d)\.00\b", "", text)
    return " ".join(re.sub(r"[*`]", "", text).split())


def missing_facts(reply: str, question: Question) -> list[str]:
    """
    The facts a reply leaves out. "a|b" is one fact that can be said in two
    ways. 8 isn't found in 18 or 8.5, but "scale" is found in "scales".
    """
    said = _plain(reply)
    return [
        fact for fact in question.facts
        if not any(re.search(rf"(?<!\w)(?<!\d[.,]){re.escape(_plain(way))}(?!\d|[.,]\d)", said) for way in fact.split("|"))
    ]


# ── are the questions themselves in order? ─────────────────────────────────────

def problems(questions: list[Question], documents: dict[str, dict[str, str]]) -> list[str]:
    """
    What is wrong with the questions. `documents` holds the text of every
    prepared file, by collection and then by file name.
    """
    found: list[str] = []
    seen: set[str] = set()
    squashed = {name: {file: squash(text) for file, text in files.items()} for name, files in documents.items()}
    for q in questions:
        wrong = []
        if q.id in seen:
            wrong.append("this id is used twice")
        seen.add(q.id)
        if q.kind not in KINDS:
            wrong.append(f"unknown kind '{q.kind}'")
        if (len(q.proof) > 1) != (q.kind == "several"):
            wrong.append(f"it is '{q.kind}' with {len(q.proof)} items of proof; only 'several' has more than one")
        if q.answerable and not (q.proof and q.facts):
            wrong.append("an answerable question needs proof and facts")
        if not q.answerable and (q.proof or q.facts or not q.near):
            wrong.append("an unanswerable question has a near passage, and no proof or facts")
        if missing := missing_facts(q.answer, q):
            wrong.append(f"its own answer leaves out {missing}")
        for quote in [*(quote for item in q.proof for quote in item), *q.near]:
            words = len(quote.text.split())
            if q.answerable and not 3 <= words <= 30:
                wrong.append(f"a quote should have 3 to 30 words, not {words}: {quote.text}")
            texts = [text for file, text in squashed.get(q.collection, {}).items() if same_file(file, quote.file)]
            if not texts:
                wrong.append(f"there is no document '{quote.file}' in '{q.collection}'")
            elif not any(squash(quote.text) in text for text in texts):
                wrong.append(f"not in {quote.file}: {quote.text}")
        found += [f"{q.id}: {what}" for what in wrong]
    return found
