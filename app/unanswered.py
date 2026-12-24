"""
app/unanswered.py
Remembers the questions that a collection couldn't answer, on this computer
only. They are the best sign of what is missing in it. A question counts as
unanswered when nothing was found, or when the answer cites no document.
REMEMBER_UNANSWERED in config/settings.py turns this off.
"""

import logging
import sqlite3
from datetime import date

from app import store
from config import settings

log = logging.getLogger("raven")

LONGEST = 500  # letters. A longer one is a text to work on, and not a question
MOST = 200     # for each collection, the newest


def _notes():
    return store._sqlite("unanswered.db", """
        CREATE TABLE IF NOT EXISTS asked (
            collection TEXT NOT NULL, question TEXT NOT NULL, last TEXT NOT NULL, times INTEGER NOT NULL,
            PRIMARY KEY (collection, question)
        );
    """)


def note(collection: str, question: str, answered: bool) -> None:
    """Remember a question without an answer, or forget it once it has one. A failure here never spoils an answer."""
    question = " ".join(question.split())
    if not settings.REMEMBER_UNANSWERED or not question or len(question) > LONGEST or question.startswith("### Task"):
        return  # chat apps ask for titles and tags in this way
    try:
        with _notes() as opened:
            if answered:
                opened.execute("DELETE FROM asked WHERE collection = ? AND question = ?", (collection, question))
                return
            opened.execute("INSERT INTO asked VALUES (?, ?, ?, 1) ON CONFLICT DO UPDATE SET last = excluded.last, times = times + 1",
                           (collection, question, date.today().isoformat()))
            opened.execute("DELETE FROM asked WHERE collection = ? AND question NOT IN (SELECT question FROM asked WHERE collection = ? "
                           "ORDER BY last DESC, rowid DESC LIMIT ?)", (collection, collection, MOST))
    except (sqlite3.Error, OSError):
        log.exception("An unanswered question couldn't be written down")


def questions(collection: str) -> list[dict]:
    """The newest first, with how often each was asked."""
    with _notes() as opened:
        rows = opened.execute("SELECT question, last, times FROM asked WHERE collection = ? ORDER BY last DESC, times DESC",
                              (collection,)).fetchall()
    return [{"question": question, "last": last, "times": times} for question, last, times in rows]


def forget(collection: str, question: str = "") -> None:
    """One question, or all of a collection."""
    with _notes() as opened:
        opened.execute("DELETE FROM asked WHERE collection = ? AND (? = '' OR question = ?)", (collection, question, question))
