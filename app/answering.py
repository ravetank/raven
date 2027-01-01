"""
app/answering.py
Answers a question for Proofcrow's own app, and tells on the way what is being
done: what was found, what is searched for again, the words as they come, and
the check at the end. Everything it tells is kept with the conversation.
"""

import logging
import queue
import re
import threading
import time
from collections.abc import Iterator
from dataclasses import asdict

from app import conversations, library
from app.citations import MARK
from app.errors import ProofcrowError
from app.query import NOTHING_FOUND, QueryEngine
from config import settings

log = logging.getLogger("proofcrow")
QUIET = 10  # seconds without news, after which the app hears that Proofcrow is still there
_END = object()


class _Stop(Exception):
    """The person has read enough."""


class Answering:
    """One question on its way to an answer. Loop over news() to follow it."""

    def __init__(self, question: str, collection: str, conversation: str = "", history: list[dict] | None = None,
                 again: int = 0) -> None:
        self.question, self.collection, self._history = question, collection, history or []
        self._news: queue.SimpleQueue = queue.SimpleQueue()
        self._stopped = threading.Event()
        self._said, self._details, self._began = "", {}, time.monotonic()
        self._kept = settings.REMEMBER_CONVERSATIONS
        self.conversation, self.number = conversation, 0
        if self._kept:
            if again and conversation:
                conversations.drop_turn(conversation, again)
            self.conversation, self.number = conversations.begin(question, collection, conversation)
        threading.Thread(target=self._work, name="answer", daemon=True).start()

    def stop(self) -> None:
        """Write no further. What is there stays."""
        self._stopped.set()

    def news(self) -> Iterator[dict]:
        """What happens, as it happens. An empty piece of news only says that Proofcrow is still there."""
        yield {"kind": "begun", "conversation": self.conversation, "number": self.number, "kept": self._kept}
        while True:
            try:
                piece = self._news.get(timeout=QUIET)
            except queue.Empty:
                piece = {}
            if piece is _END:
                return
            yield piece

    def _tell(self, kind: str, about: object = None) -> None:
        if self._stopped.is_set():
            raise _Stop
        if kind == "found":
            about = self._details["sources"] = _named(about)
        self._news.put({"kind": kind, "about": about})

    def _work(self) -> None:
        state, answer = conversations.FAILED, None
        try:
            self._tell("reading")
            answer = QueryEngine(self.collection).query(
                self.question, stream=True, history=self._history, tell=self._tell)
            self._tell("writing")
            for piece in answer:
                self._said += piece
                self._tell("words", piece)
            self._details["nothing"] = self._said.strip() == NOTHING_FOUND
            check = {}
            if settings.CHECK_ANSWERS and answer.finish_reason == "stop" and not self._details["nothing"]:
                self._tell("checking")
                check = answer.check().as_data()
            self._finish(answer, check)
            state = conversations.WHOLE
        except _Stop:
            state = conversations.STOPPED
            if answer:
                self._finish(answer, {})
        except ProofcrowError as error:
            log.warning("A question got no answer: %s", error.message)
            self._details["problem"] = {"message": error.message, "code": error.code}
        except Exception as error:
            log.exception("A question got no answer")
            self._details["problem"] = {"message": f"Something went wrong inside Proofcrow ({type(error).__name__}). The log has the details.",
                                        "code": "internal_error"}
        finally:
            if answer:
                answer.close()
            self._details["seconds"] = round(time.monotonic() - self._began, 1)
            if self._kept:
                try:
                    conversations.finish(self.conversation, self.number, self._said, state, self._details)
                except Exception:  # a full disk must not take the answer from the screen
                    log.exception("An answer couldn't be kept")
            self._news.put({"kind": "over", "about": {"state": state, "answer": self._said, **self._details}})
            self._news.put(_END)

    def _finish(self, answer, check: dict) -> None:
        self._details |= {
            "sources": _named(answer.sources), "citations": [each.as_data() for each in answer.citations],
            "steps": [asdict(step) for step in answer.steps], "check": check, "finish": answer.finish_reason,
        }


def _named(sources: list[dict]) -> list[dict]:
    """The sources, with a title for those that only have the name of their file."""
    return [each | {"title": library.shown_title(settings.RAW_DIR / each["folder"] / each["file"], each["title"])} if each.get("file") else each for each in sources]


def without(answer: str, citations: list[dict], check: dict, start: int, end: int) -> dict:
    """An answer without one of its sentences, and with what is said about the others moved along."""
    while end < len(answer) and answer[end] in " \t":
        end += 1
    first, last = answer.rfind("\n", 0, start) + 1, answer.find("\n", end)
    last = len(answer) if last < 0 else last
    if re.fullmatch(r"\s*(?:[-*+•]|\d+[.)])?\s*", answer[first:start] + answer[end:last]):  # nothing else stood on its line
        start, end = first, min(last + 1, len(answer))
    marks = [found.start() for found in MARK.finditer(re.sub(r"```.*?(?:```|\Z)|`[^`\n]*`", lambda code: " " * len(code[0]), answer, flags=re.S))]
    before, inside = sum(at < start for at in marks), sum(start <= at < end for at in marks)
    weak = [each | {"start": each["start"] - (end - start if each["start"] >= end else 0), "end": each["end"] - (end - start if each["start"] >= end else 0)}
            for each in check.get("weak", []) if each["end"] <= start or each["start"] >= end]
    return {
        "answer": answer[:start] + answer[end:],
        "citations": citations[:before] + citations[before + inside:],
        "check": check | {"weak": weak, "checked": max(check.get("checked", 1) - 1, 0)},
    }
