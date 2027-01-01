"""
app/conversations.py
Keeps the questions asked in Proofcrow's own app, with their answers and sources,
on this computer only. REMEMBER_CONVERSATIONS in settings.toml turns it off.
Chat apps keep their own.
"""

import json
import secrets
from datetime import datetime, timedelta, timezone

from app import store
from app.errors import ProofcrowError

UNDO = timedelta(days=1)  # a removed conversation can come back for this long
TITLE = 200               # letters
WRITING, WHOLE, STOPPED, FAILED = "writing", "whole", "stopped", "failed"


def _notes():
    return store._sqlite("conversations.db", """
        CREATE TABLE IF NOT EXISTS conversations (
            id TEXT PRIMARY KEY, title TEXT NOT NULL, collection TEXT NOT NULL, begun TEXT NOT NULL,
            changed TEXT NOT NULL, removed TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS turns (
            conversation TEXT NOT NULL REFERENCES conversations (id), number INTEGER NOT NULL, question TEXT NOT NULL,
            answer TEXT NOT NULL, state TEXT NOT NULL, details TEXT NOT NULL, asked TEXT NOT NULL,
            PRIMARY KEY (conversation, number)
        );
    """)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def _unknown() -> ProofcrowError:
    return ProofcrowError("This conversation isn't there any more.", 404, "conversation_not_found")


def begin(question: str, collection: str, conversation: str = "") -> tuple[str, int]:
    """Note a question, in a conversation of its own or as the next one of another. Returns where."""
    now = _now()
    with _notes() as notes:
        if not conversation:
            conversation = secrets.token_urlsafe(9)
            title = " ".join(question.split())
            notes.execute("INSERT INTO conversations VALUES (?, ?, ?, ?, ?, '')",
                          (conversation, title if len(title) <= TITLE else title[:TITLE - 1].rstrip() + "…", collection, now, now))
        elif not notes.execute("UPDATE conversations SET changed = ?, collection = ? WHERE id = ? AND removed = ''",
                               (now, collection, conversation)).rowcount:
            raise _unknown()
        number, = notes.execute("SELECT COALESCE(MAX(number), 0) + 1 FROM turns WHERE conversation = ?", (conversation,)).fetchone()
        notes.execute("INSERT INTO turns VALUES (?, ?, ?, '', ?, '{}', ?)", (conversation, number, question, WRITING, now))
    return conversation, number


def finish(conversation: str, number: int, answer: str, state: str, details: dict) -> None:
    """Note what came of it: a whole answer, one that was stopped, or a failure."""
    with _notes() as notes:
        notes.execute("UPDATE turns SET answer = ?, state = ?, details = ? WHERE conversation = ? AND number = ?",
                      (answer, state, json.dumps(details, ensure_ascii=False), conversation, number))


def change(conversation: str, number: int, new: dict) -> None:
    """Note an answer that the person changed."""
    with _notes() as notes:
        row = notes.execute("SELECT details FROM turns WHERE conversation = ? AND number = ?", (conversation, number)).fetchone()
        if not row:
            raise _unknown()
        details = json.loads(row[0]) | {name: value for name, value in new.items() if name != "answer"}
        notes.execute("UPDATE turns SET answer = ?, details = ? WHERE conversation = ? AND number = ?",
                      (new["answer"], json.dumps(details, ensure_ascii=False), conversation, number))


def drop_turn(conversation: str, number: int) -> None:
    """Take the last question out, to ask it again."""
    with _notes() as notes:
        notes.execute("DELETE FROM turns WHERE conversation = ? AND number >= ?", (conversation, number))


def everything(find: str = "", collection: str = "", limit: int = 50, skip: int = 0) -> tuple[list[dict], int]:
    """The conversations, newest first, and how many there are. `find` looks in titles, questions and answers."""
    where, given = ["removed = ''"], []
    for word in find.split()[:10]:
        like = "%" + word.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        where.append("(title LIKE ? ESCAPE '\\' OR id IN (SELECT conversation FROM turns WHERE question LIKE ? ESCAPE '\\' OR answer LIKE ? ESCAPE '\\'))")
        given += [like] * 3
    if collection:
        where.append("collection = ?")
        given.append(collection)
    chosen = " AND ".join(where)
    with _notes() as notes:
        rows = notes.execute(
            f"SELECT id, title, collection, changed, (SELECT COUNT(*) FROM turns WHERE conversation = id), "
            f"(SELECT state FROM turns WHERE conversation = id ORDER BY number DESC LIMIT 1) "
            f"FROM conversations WHERE {chosen} ORDER BY changed DESC LIMIT ? OFFSET ?", (*given, limit, skip)).fetchall()
        count, = notes.execute(f"SELECT COUNT(*) FROM conversations WHERE {chosen}", given).fetchone()
    names = ("id", "title", "collection", "changed", "turns", "state")
    return [dict(zip(names, row, strict=True)) for row in rows], count


def one(conversation: str) -> dict:
    with _notes() as notes:
        row = notes.execute("SELECT title, collection, begun, changed FROM conversations WHERE id = ? AND removed = ''", (conversation,)).fetchone()
        if not row:
            raise _unknown()
        turns = notes.execute("SELECT number, question, answer, state, details, asked FROM turns WHERE conversation = ? ORDER BY number",
                              (conversation,)).fetchall()
    return {"id": conversation, "title": row[0], "collection": row[1], "begun": row[2], "changed": row[3], "turns": [
        {"number": number, "question": question, "answer": answer, "state": state, "asked": asked, **json.loads(details)}
        for number, question, answer, state, details, asked in turns]}


def rename(conversation: str, title: str) -> None:
    title = " ".join(title.split())[:TITLE]
    if not title:
        raise ProofcrowError("A conversation needs a name.", 400, "no_name")
    with _notes() as notes:
        if not notes.execute("UPDATE conversations SET title = ? WHERE id = ? AND removed = ''", (title, conversation)).rowcount:
            raise _unknown()


def remove(conversation: str) -> None:
    """Take a conversation away. For a day it can come back."""
    with _notes() as notes:
        if not notes.execute("UPDATE conversations SET removed = ? WHERE id = ? AND removed = ''", (_now(), conversation)).rowcount:
            raise _unknown()


def bring_back(conversation: str) -> None:
    with _notes() as notes:
        if not notes.execute("UPDATE conversations SET removed = '' WHERE id = ?", (conversation,)).rowcount:
            raise _unknown()


def forget_all() -> None:
    """Every conversation, at once and for good."""
    with _notes() as notes:
        notes.execute("DELETE FROM turns")
        notes.execute("DELETE FROM conversations")


def tidy() -> None:
    """Forget what was removed a day ago, and note answers that a stop of Proofcrow cut short."""
    before = (datetime.now(timezone.utc) - UNDO).isoformat(timespec="milliseconds")
    with _notes() as notes:
        notes.execute("DELETE FROM turns WHERE conversation IN (SELECT id FROM conversations WHERE removed <> '' AND removed < ?)", (before,))
        notes.execute("DELETE FROM conversations WHERE removed <> '' AND removed < ?", (before,))
        notes.execute("UPDATE turns SET state = ? WHERE state = ?", (STOPPED, WRITING))
