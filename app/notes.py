"""
app/notes.py
Lets the model on the model server write a line or two about every passage:
what it is about, and which product, version or person it belongs to. A passage
that only says "set it to 1.35 V" is then found by a question that names the
board. It is off unless PASSAGE_NOTES is on, because it takes one request per
passage: a night for a large collection.
"""

import re
from concurrent.futures import ThreadPoolExecutor

from app import store
from app.errors import ProofcrowError
from app.model_server import complete
from app.splitting import count_tokens
from app.store import Passage
from config.settings import NOTES_AT_ONCE, NOTES_READ_TOKENS

LONGEST = 400  # letters

ASK = """The passage below is from the document above. Write one or two short sentences that say what the passage \
is about within the document, so that a search for it succeeds. Name the product, version, person, date or place it \
belongs to if the document says so. Don't repeat the passage and don't add anything that the document doesn't say. \
Write in the language of the document, and reply with those sentences only.

PASSAGE:
"""


def write_notes(passages: list[Passage]) -> None:
    """
    Add a note to each passage of a folder. Notes are kept on disk while the
    work goes on, so a stopped ingest doesn't lose them.
    """
    asked = {passage.id: request for document in _by_document(passages) for passage, request in _requests(document)}
    # A passage's id changes with its text and the settings, and with nothing else
    done = store.kept([f"note {passage.id}" for passage in passages])
    left = [p for p in passages if f"note {p.id}" not in done]
    if len(left) < len(passages):
        print(f"  Going on where the last run stopped: {len(left)} passages left to describe")

    def write(passage: Passage) -> None:
        try:
            note = _tidy(complete(asked[passage.id], {"temperature": 0, "max_tokens": 200}).text)
        except ProofcrowError as error:
            if error.code != "answer_empty":  # the server is in trouble, and not only this passage
                raise
            note = ""
        store.keep({f"note {passage.id}": note.encode()})
        done[f"note {passage.id}"] = note.encode()

    with ThreadPoolExecutor(NOTES_AT_ONCE) as pool:
        for count, _ in enumerate(pool.map(write, left), 1):
            if count % 100 == 0 or count == len(left):
                print(f"  {count} of {len(left)} passages described")
    for passage in passages:
        if note := done[f"note {passage.id}"].decode():
            passage.details["note"] = note
            passage.about = "\n".join(filter(None, (passage.about, note)))


def _by_document(passages: list[Passage]) -> list[list[Passage]]:
    documents: dict[tuple[str, str], list[Passage]] = {}
    for passage in passages:
        documents.setdefault((passage.source, passage.file), []).append(passage)
    return list(documents.values())


def _requests(document: list[Passage]) -> list[tuple[Passage, list[dict]]]:
    """
    The question about every passage of a document. Passages near each other
    are asked about with the same stretch of the document in front, which the
    model server then only has to read once.
    """
    made = []
    stretch: list[Passage] = []
    room = NOTES_READ_TOKENS

    def finish() -> None:
        read = "\n\n".join(p.text for p in stretch)
        title = document[0].about.split("\n")[0]
        for passage in stretch:
            made.append((passage, [{"role": "user", "content":
                                    f"DOCUMENT: {title}\n\n{read}\n\n---\n\n{ASK}{passage.text}"}]))

    for passage in document:
        size = count_tokens(passage.text)
        if stretch and size > room:
            finish()
            stretch, room = [], NOTES_READ_TOKENS
        stretch.append(passage)
        room -= size
    finish()
    return made


def _tidy(reply: str) -> str:
    """The note without a model's thinking aloud, on one line, and not endless."""
    said = " ".join(re.sub(r"<think>.*?(</think>|$)", "", reply, flags=re.DOTALL).split())
    if len(said) <= LONGEST:
        return said
    end = max(said.rfind(mark, 0, LONGEST) for mark in ".!?")
    return said[:end + 1] if end > 0 else said[:LONGEST].rsplit(" ", 1)[0]
