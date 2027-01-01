"""
app/connecting.py
Lets other programs know about Proofcrow: puts it among the servers of an
assistant that keeps those in a file, says what to type or paste for all the
others, remembers which collections each may see, and gives phones the address
and the key as a code for their camera.

What an assistant may see is a choice of what it is shown. It isn't a lock:
every program on this computer can ask Proofcrow for anything.
"""

import contextvars
import json
import os
import re
import socket
import subprocess
import sys
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app import access, autostart
from app.errors import ProofcrowError
from config import settings

NAME = "proofcrow"   # what the entry is called in an assistant's file
SELDOM = timedelta(minutes=1)
WHO: contextvars.ContextVar[str] = contextvars.ContextVar("who", default="")  # the assistant that is asking
_writing = threading.Lock()


@dataclass(frozen=True)
class Assistant:
    key: str
    title: str
    file: Callable[[], Path | None]  # where it keeps its servers, or None where that isn't known
    starts_a_program: bool           # rather than opening an address
    after: str                       # what the person has to do then


def _claude() -> Path | None:
    place = os.environ.get("APPDATA") if sys.platform == "win32" else ""  # its makers name no place on Linux
    return Path(place) / "Claude" / "claude_desktop_config.json" if place else None


ASSISTANTS = {each.key: each for each in (
    Assistant("claude-desktop", "Claude Desktop", _claude, True, "Quit Claude Desktop completely, and open it again."),
    Assistant("lm-studio", "LM Studio", lambda: Path.home() / ".lmstudio" / "mcp.json", False,
              "It stands under Program in LM Studio, where you switch it on."),
)}


def address() -> str:
    return f"http://127.0.0.1:{settings.API_PORT}"


def _entry(one: Assistant) -> dict:
    if one.starts_a_program:
        command, *rest = autostart._command()
        return {"command": command, "args": [*rest, "assistant", "--as", one.key]}
    return {"url": f"{address()}/mcp?as={one.key}"}


def by_hand() -> dict:
    """What to type or paste for every other assistant."""
    command, *rest = autostart._command()
    return {
        "address": f"{address()}/mcp",
        "program": json.dumps({"mcpServers": {NAME: {"command": command, "args": [*rest, "assistant"]}}}, indent=2, ensure_ascii=False),
        "commands": [
            {"title": "Claude Code", "line": f"claude mcp add --scope user --transport http {NAME} {address()}/mcp"},
            {"title": "Codex", "line": f"codex mcp add {NAME} -- {_line([command, *rest, 'assistant'])}"},
        ],
    }


def _line(words: list[str]) -> str:
    if sys.platform == "win32":
        return subprocess.list2cmdline(words)
    import shlex

    return shlex.join(words)


# ── the file of an assistant ───────────────────────────────────────────────────

def _read(file: Path, title: str) -> dict:
    try:
        text = file.read_text("utf-8-sig")
    except FileNotFoundError:
        return {}
    except (OSError, UnicodeError) as error:
        raise ProofcrowError(f"The settings of {title} can't be read, so nothing was changed: {file}", 409, "cant_read") from error
    try:
        said = json.loads(text) if text.strip() else {}
    except ValueError as error:
        raise ProofcrowError(f"The settings of {title} aren't valid JSON, so nothing was changed: {file}", 409, "cant_read") from error
    if not isinstance(said, dict) or not isinstance(said.get("mcpServers", {}), dict):
        raise ProofcrowError(f"The settings of {title} look different from what its makers describe, so nothing was changed: {file}", 409, "cant_read")
    return said


def _write(file: Path, said: dict) -> None:
    """Write the file anew, in one go, with the one before kept beside it."""
    if file.exists():
        file.with_name(f"{file.name}.before-proofcrow").write_bytes(file.read_bytes())
    fresh = file.with_name(f"{file.name}.new")
    fresh.write_text(json.dumps(said, indent=2, ensure_ascii=False) + "\n", "utf-8")
    fresh.replace(file)


def _is_ours(entry: object) -> bool:
    if not isinstance(entry, dict):
        return False
    return "assistant" in (entry.get("args") or []) or bool(re.search(r"/mcp(\?as=|$)", str(entry.get("url") or "")))


def _known(key: str) -> tuple[Assistant, Path]:
    one = ASSISTANTS.get(key)
    file = one and one.file()
    if not file or not file.parent.is_dir():
        raise ProofcrowError(f"{one.title if one else key} wasn't found on this computer.", 404, "assistant_not_found")
    return one, file


def connect(key: str) -> str:
    """Put Proofcrow among the servers of an assistant. Returns what the person has to do then."""
    one, file = _known(key)
    said = _read(file, one.title)
    there = said.setdefault("mcpServers", {})
    if NAME in there and not _is_ours(there[NAME]):
        raise ProofcrowError(f"{one.title} has another server named {NAME}. Rename that one first: {file}", 409, "name_taken")
    there[NAME] = _entry(one)
    _write(file, said)
    return one.after


def disconnect(key: str) -> str:
    """Take Proofcrow out again, and nothing else."""
    one, file = _known(key)
    said = _read(file, one.title)
    if _is_ours(said.get("mcpServers", {}).get(NAME)):
        del said["mcpServers"][NAME]
        _write(file, said)
    _change(key, only=None, last="")
    return one.after if one.starts_a_program else ""


def found() -> list[dict]:
    """The assistants on this computer that Proofcrow knows how to connect."""
    notes, shown = _notes(), []
    for one in ASSISTANTS.values():
        file = one.file()
        if not file or not file.parent.is_dir():
            continue
        try:
            entry, trouble = _read(file, one.title).get("mcpServers", {}).get(NAME), ""
        except ProofcrowError as error:
            entry, trouble = None, error.message
        about = notes.get(one.key, {})
        shown.append({"key": one.key, "title": one.title, "connected": _is_ours(entry), "moved": _is_ours(entry) and entry != _entry(one),
                      "only": about.get("only"), "last": about.get("last", ""), "file": str(file), "trouble": trouble})
    return shown


# ── what each may see ──────────────────────────────────────────────────────────

def _place() -> Path:
    return settings.DATA_DIR / "assistants.json"


def _notes() -> dict[str, dict]:
    try:
        said = json.loads(_place().read_text("utf-8"))
        return said if isinstance(said, dict) else {}
    except (OSError, ValueError):
        return {}


def _change(key: str, **new) -> None:
    with _writing:
        notes = _notes()
        notes[key] = {name: value for name, value in (notes.get(key, {}) | new).items() if value not in (None, "")}
        _place().parent.mkdir(parents=True, exist_ok=True)
        fresh = _place().with_suffix(".new")
        fresh.write_text(json.dumps({name: about for name, about in notes.items() if about}, indent=1, ensure_ascii=False), "utf-8")
        fresh.replace(_place())


def show_only(key: str, collections: list[str] | None) -> None:
    """Which collections an assistant sees. None means all of them, also those that are made later."""
    from app import store

    if key not in ASSISTANTS:
        raise ProofcrowError(f"{key} wasn't found on this computer.", 404, "assistant_not_found")
    if collections is not None:
        there = store.sizes()
        if unknown := [name for name in collections if name not in there]:
            raise ProofcrowError(f"There is no collection named '{unknown[0]}'.", 404, "collection_not_found")
        if not collections:
            raise ProofcrowError("Choose at least one collection, or disconnect the assistant.", 400, "nothing_chosen")
    _change(key, only=collections)


def may_see() -> list[str] | None:
    """The collections that the assistant that is asking may see. None means all."""
    key = WHO.get()
    return _notes().get(key, {}).get("only") if key else None


def note(key: str) -> None:
    """An assistant asked something, now."""
    if key not in ASSISTANTS:
        return
    now, last = datetime.now(timezone.utc), _notes().get(key, {}).get("last", "")
    try:
        if last and now - datetime.fromisoformat(last) < SELDOM:
            return
    except ValueError:
        pass
    try:
        _change(key, last=now.isoformat(timespec="seconds"))
    except OSError:  # a full disk is no reason not to answer
        pass


# ── phones and other computers ─────────────────────────────────────────────────

def is_open() -> bool:
    """Whether other devices can reach the Proofcrow that is running."""
    return not access.is_this_computer(settings.API_HOST)


def on_the_network() -> str:
    """This computer's address in its own network. Nothing is sent to find it."""
    if settings.API_HOST not in ("0.0.0.0", "::") and is_open():
        return settings.API_HOST
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as asked:
        try:
            asked.connect(("192.0.2.1", 9))  # an address that belongs to nobody. It only makes the system choose a way out
            return asked.getsockname()[0]
        except OSError:
            return ""


def code_for(text: str) -> list[str]:
    """A QR code, as rows of 0 and 1."""
    import segno

    return ["".join("1" if dark else "0" for dark in row) for row in segno.make(text, error="m", micro=False).matrix]


def for_phones() -> dict:
    """What a phone needs, with the key in it. Only for the person at this computer."""
    host = on_the_network()
    shown = f"[{host}]" if ":" in host else host
    there = f"http://{shown}:{settings.API_PORT}/app/" if host else ""
    key = access.get_key()
    return {"open": is_open(), "address": there, "key": key, "own_key": bool(access.API_KEY),
            "code": code_for(f"{there}#/key/{key}") if there and is_open() else []}
