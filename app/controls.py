"""
app/controls.py
Every setting for the app: what it is called, what it does, what it is now, and
which values it takes. All of that comes from config/, so a new setting is in
the app as soon as it exists.
"""

import json
import logging
import os
import re
import socket
import subprocess
import sys
import time
import tomllib
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from app import access, autostart, offline, outside, product, store
from app.errors import RavenError
from config import explained, in_words, own, settings

log = logging.getLogger("raven")
BEFORE = "settings.before.toml"  # what the settings were, for one step back
SETUPS = "setups.json"           # settings that were kept under a name
READ_AGAIN = {"EMBED_MODEL", "EMBED_TEXT_FORMAT", "CHUNK_SIZE", "CHUNK_OVERLAP", "PASSAGE_NOTES"}  # they change what is kept of every document
TO_READ = "read-again"           # there while documents wait to be read again with new settings
ONLY_HERE = "Who can reach Raven"  # a device that has the key can't change who else gets in
LONGEST_TRIAL = 300  # seconds. A model may have to be loaded, or fetched the first time


# ── what there is ──────────────────────────────────────────────────────────────

def everything(here: bool = True) -> dict:
    """All settings with everything that the app shows of them, and the jobs that need a model."""
    mine, jobs = own.read(settings.OWN_FILE), {name: job for job, (_, _, parts) in in_words.JOBS.items() for name in parts.values()}
    return _named({
        "settings": [_one(each, mine, jobs.get(each.name, ""), here) for each in explained.read()],
        "simple": list(in_words.SIMPLE), "file": str(settings.OWN_FILE) if here else "", "can_undo": _before().exists(),
        "waiting": waiting(), "setups": [{"name": name, "own": True} for name in _setups()] + [{"name": name, "own": False} for name in READY_MADE],
        "jobs": [{"key": key, "title": title, "about": about, "parts": parts, "in_use": _in_use(key)} for key, (title, about, parts) in in_words.JOBS.items()],
        "autostart": autostart.is_on() if here else None, "stale": stale(),
    })


def _named(told: object, name: str = product.NAME) -> object:
    """The same with the product's own name, which stands in one place."""
    if isinstance(told, str):
        return told.replace(product.ENGINE, name)
    if isinstance(told, list):
        return [_named(each) for each in told]
    return {key: each if key in ("value", "usual", "now", "then", "name") else _named(each) for key, each in told.items()} if isinstance(told, dict) else told


def _one(each: explained.Setting, mine: dict, job: str, here: bool) -> dict:
    value = mine.get(each.name, each.usual)
    if isinstance(each.usual, tuple):  # a file knows only lists
        value = tuple(value)
    if by_run := bool(each.variable and os.environ.get(each.variable)):
        value = getattr(settings, each.name)
    more, less = in_words.MORE_AND_LESS.get(each.name, ("", ""))
    least, most = own.LEAST_AND_MOST.get(each.name, (None, None))
    fixed = f"It is set by {each.variable} for this run, which wins over what you choose here." if by_run and not each.is_secret else ""
    if not here and (each.section == ONLY_HERE or each.name == "ALLOWED_FOLDERS"):
        fixed = "This can only be changed on the computer that Raven runs on."
    told = {
        "name": each.name, "title": each.title, "section": each.section, "about": each.text, "more": more, "less": less, "job": job,
        "kind": _kind(each), "unit": in_words.UNITS.get(each.name, ""), "least": least, "most": most, "fixed": fixed,
        "changed": each.name in mine and _same(mine[each.name], each.usual) is False, "read_again": each.name in READ_AGAIN,
        "choices": [{"value": value, "title": title} for value, title in in_words.CHOICES.get(each.name, {}).items()],
    }
    if each.is_secret:  # it never goes back to the page
        return told | {"value": "", "usual": "", "kept": bool(value), "from_run": by_run}
    if told["choices"] and value not in in_words.CHOICES[each.name]:
        told["choices"].append({"value": value, "title": str(value)})
    if each.name == "DEFAULT_COLLECTION":
        from app import library

        told["choices"] = [{"value": "", "title": "All of them together"}, *({"value": one["name"], "title": one["title"]} for one in library.collections())]
    return told | {"value": as_shown(value), "usual": as_shown(each.usual)}


def _kind(each: explained.Setting) -> str:
    if each.is_secret:
        return "secret"
    if each.name in in_words.CHOICES or each.name == "DEFAULT_COLLECTION":
        return "choice"
    if isinstance(each.usual, bool):
        return "switch"
    if isinstance(each.usual, (int, float)) or each.usual is None:
        return "number"
    if isinstance(each.usual, str):
        return "long" if len(each.usual) > 200 else "address" if each.name.endswith(("_URL", "_ADDRESS")) else "text"
    return "numbers" if isinstance(each.usual, tuple) else "lines"


def _same(one: object, other: object) -> bool:
    return own.written(one) == own.written(other) or (isinstance(one, (int, float)) and isinstance(other, (int, float)) and one == other)


def as_shown(value: object) -> object:
    """A value as it stands in a field."""
    if isinstance(value, dict):
        return "\n".join(f"{name if re.fullmatch(r'[A-Za-z0-9_-]+', str(name)) else json.dumps(str(name))} = {own.written(each)}" for name, each in value.items())
    if isinstance(value, list):
        return "\n".join(value)
    if isinstance(value, tuple):
        return ", ".join(f"{each:g}" for each in value)
    if isinstance(value, float):
        return f"{value:g}"
    return "" if value is None else value if isinstance(value, (bool, str)) else str(value)


def understood(name: str, said: object) -> object:
    """What was typed or chosen, as a value. None when a field was emptied that needs something: then the usual value counts."""
    each = _known(name)
    if not isinstance(said, str):
        return said
    text = said.strip()
    if isinstance(each.usual, str):
        if name in own.NEEDED and not text:
            return None
        return said if _kind(each) == "long" else text.rstrip("/") if name.endswith("_URL") else text
    if isinstance(each.usual, dict):
        try:
            return tomllib.loads(text)
        except tomllib.TOMLDecodeError as error:
            raise own.WrongSetting(f'{name} holds one line for each name, such as reasoning_effort = "low"') from error
    if isinstance(each.usual, list):
        return [line.strip() for line in said.splitlines() if line.strip()]
    if isinstance(each.usual, tuple):
        return tuple(float(_number(name, part)) for part in re.split(r"[;,\s]+", text) if part) or None
    return _number(name, text) if text else None


def _number(name: str, text: str) -> int | float | str:
    text = re.sub(r"(?<=\d)[ '\u00a0\u202f](?=\d{3}\b)", "", text)
    if re.fullmatch(r"[+-]?\d+", text):
        return int(text)
    try:
        return float(text.replace(",", ".") if text.count(",") == 1 and "." not in text else text)
    except ValueError:
        raise own.WrongSetting(f"{name} is a number") from None


def _known(name: str) -> explained.Setting:
    for each in explained.read():
        if each.name == name:
            return each
    raise RavenError("There is no such setting.", 404, "no_setting")


# ── changing ───────────────────────────────────────────────────────────────────

def save(changes: dict, here: bool = True) -> dict:
    """Keep new values. Nothing is kept when one of them can't be. None goes back to the usual value."""
    mine = own.read(settings.OWN_FILE)
    wanted: dict[str, object] = {}
    for name, said in changes.items():
        each = _known(name)
        if not here and (each.section == ONLY_HERE or name == "ALLOWED_FOLDERS"):
            raise RavenError("This can only be changed on the computer that Raven runs on.", 403, "not_here")
        try:
            wanted[name] = None if said is None else understood(name, said)
        except own.WrongSetting as error:
            raise _for_people(error, len(changes) == 1) from error
        if wanted[name] is not None and _same(wanted[name], each.usual):
            wanted[name] = None
    forgotten = _keys_without_a_place(wanted, mine)
    wanted.update(dict.fromkeys(forgotten))
    if (port := wanted.get("API_PORT")) and port != settings.API_PORT:
        _free(port)
    try:
        # What the values are checked against is what Raven will work with, not what it works with now
        text = settings.OWN_FILE.read_text("utf-8-sig") if settings.OWN_FILE.exists() else ""
        own.save(settings.OWN_FILE, wanted, _after({}, mine))
    except own.WrongSetting as error:
        raise _for_people(error, len(changes) == 1) from error
    _before().write_text(text, "utf-8")
    if set(wanted) & READ_AGAIN and store.sizes():
        _to_read().write_text("Documents wait to be read again, because of new settings.\n", "utf-8")
    return {"forgotten": [_known(name).title for name in forgotten]}


def _after(changes: dict, mine: dict) -> dict:
    """The settings as they will be after the next start."""
    known = vars(settings) | {each.name: each.usual for each in explained.read()}
    for name, value in (mine | changes).items():
        if value is not None and name in known:
            try:
                known[name] = own.fitting(name, value, known)
            except own.WrongSetting:
                continue
    return known


def _keys_without_a_place(wanted: dict, mine: dict) -> list[str]:
    """A key belongs to one server. When its address changes to another computer, the old key must not go there."""
    gone = []
    for _, _, parts in in_words.JOBS.values():
        key = parts.get("key")
        if not key or key in wanted or not mine.get(key):
            continue
        now = _after({}, mine)
        then = _after(wanted, {name: value for name, value in mine.items() if wanted.get(name, value) is not None})
        place = [parts[each] for each in ("url", "service") if each in parts]
        if any(name in wanted and _host(now[name]) != _host(then[name]) for name in place):
            gone.append(key)
    return gone


def _host(value: str) -> str:
    place = urlsplit(value)
    return f"{place.hostname}:{place.port}" if place.hostname else value


def _free(port: int) -> None:
    try:
        with socket.socket() as trial:
            trial.bind((settings.API_HOST, port))
    except (OSError, OverflowError) as error:
        raise RavenError(f"Another program uses port {port} already, or it isn’t allowed. Choose another number.", 400, "wrong_setting") from error


def _for_people(error: own.WrongSetting, alone: bool = True) -> RavenError:
    """The message with titles in the place of names. When only one was changed, it is plain which one is meant."""
    name, _, said = str(error).split(". Did you mean")[0].partition(" ")
    who = "This" if alone else f"“{in_words.TITLES.get(name, name)}”"
    said = f"{who} has to be {said[3:]}" if said.startswith("is ") else f"{who} {said}"
    said = re.sub(r"[A-Z][A-Z_]{4,}\b", lambda found: f"“{in_words.TITLES[found[0]]}”" if found[0] in in_words.TITLES else found[0], said)
    return RavenError(f"{said.rstrip('.')}.", 400, "wrong_setting")


def _before() -> Path:
    return settings.DATA_DIR / BEFORE


def undo() -> None:
    """Take the last change back. Doing it twice brings it again."""
    if not _before().exists():
        raise RavenError("There is nothing to take back.", 409, "nothing_to_undo")
    now = settings.OWN_FILE.read_text("utf-8-sig") if settings.OWN_FILE.exists() else ""
    before = _before().read_text("utf-8")
    settings.OWN_FILE.write_text(before, "utf-8")
    _before().write_text(now, "utf-8")


def waiting() -> int:
    """How many settings differ from those that this Raven began with."""
    then, given = _after({}, own.read(settings.OWN_FILE)), {each.name for each in explained.read() if each.variable and os.environ.get(each.variable)}
    return sum(not _same(then[each.name], getattr(settings, each.name)) for each in explained.read() if each.name not in given)


def stale() -> list[dict]:
    """The collections to read again: those of another searching model, which can't be asked before, and all of them after a change of the passages."""
    from app import library

    lost = {name for folder, embedder in store.embedders().items() if embedder != settings.EMBED_MODEL for name in store.collections_with(folder)}
    return [{"name": name, "title": library.title_of(name), "lost": name in lost} for name in sorted(set(store.sizes()) if _to_read().exists() else lost)]


def _to_read() -> Path:
    return settings.DATA_DIR / TO_READ


def reading_again() -> None:
    """All of them are in line now."""
    _to_read().unlink(missing_ok=True)


# ── whole setups ───────────────────────────────────────────────────────────────

READY_MADE = {  # answers that come sooner or that look further. The rest of the settings stays
    "Quick answers": {"GUIDED_SEARCH": False, "RERANK_TOP_N": 5, "CONTEXT_MAX_TOKENS": 4000, "DENSE_TOP_K": 15, "SPARSE_TOP_K": 15, "HISTORY_MAX_TOKENS": 2000},
    "Most careful": {"GUIDED_SEARCH": True, "GUIDED_ROUNDS": 5, "RERANK_TOP_N": 20, "CONTEXT_MAX_TOKENS": 16000, "DENSE_TOP_K": 60, "SPARSE_TOP_K": 60,
                     "CHECK_ANSWERS": True, "TEMPERATURE": 0.1},
}


def _setups() -> dict[str, dict]:
    try:
        return json.loads((settings.DATA_DIR / SETUPS).read_text("utf-8"))
    except (OSError, ValueError):
        return {}


def _write_setups(them: dict) -> None:
    place = settings.DATA_DIR / SETUPS
    fresh = place.with_suffix(".new")
    fresh.write_text(json.dumps(them, ensure_ascii=False, indent=1), "utf-8")
    fresh.replace(place)


def _whole() -> dict:
    """What was changed, as a setup: without keys, and without who can reach this computer."""
    kinds = {each.name: each for each in explained.read()}
    return {name: value for name, value in own.read(settings.OWN_FILE).items()
            if name in kinds and not kinds[name].is_secret and kinds[name].section != ONLY_HERE and name != "ALLOWED_FOLDERS"}


def keep_setup(name: str) -> None:
    name = " ".join(name.split())[:80]
    if not name or name in READY_MADE:
        raise RavenError("Give it a name of its own.", 400, "no_name")
    _write_setups(_setups() | {name: _whole()})


def drop_setup(name: str) -> None:
    them = _setups()
    if name not in them:
        raise RavenError("There is no such setup.", 404, "no_setup")
    del them[name]
    _write_setups(them)


def as_file() -> str:
    top = "# Settings of Raven, without keys. Load it in the app under Settings, Everything.\n"
    return top + "".join(f"{name} = {own.written(value)}\n" for name, value in _whole().items())


def compare(name: str = "", text: str = "", here: bool = True) -> dict:
    """What a setup or a file would change, and what of it can't be used. Without either: what going back to the usual values would."""
    left_out: list[str] = []
    if name in READY_MADE:
        wanted = dict(READY_MADE[name])
    else:
        if name:
            if name not in (them := _setups()):
                raise RavenError("There is no such setup.", 404, "no_setup")
            given = them[name]
        elif text:
            try:
                given = tomllib.loads(text)
            except tomllib.TOMLDecodeError as error:
                raise RavenError("This file doesn’t hold settings of Raven.", 400, "not_settings") from error
        else:
            given = {}
        wanted = {}
        for key, value in given.items():
            try:
                each = _known(key)
                if each.is_secret or each.section == ONLY_HERE or key == "ALLOWED_FOLDERS":
                    raise RavenError("It isn’t taken from a file.", 400, "not_from_a_file")
                own.sensible({key: value}, _after(wanted, {}))
                wanted[key] = value
            except (RavenError, own.WrongSetting) as error:
                left_out.append(f"{in_words.TITLES.get(key, key)}: {error.message if isinstance(error, RavenError) else _for_people(error).message}")
        wanted = dict.fromkeys(_whole()) | wanted
    now, changes = _after({}, own.read(settings.OWN_FILE)), []
    for key, value in wanted.items():
        each = _known(key)
        then = each.usual if value is None else own.fitting(key, value, now)
        if not _same(then, now[key]):
            changes.append({"name": key, "title": each.title, "now": as_shown(now[key]), "then": as_shown(then), "value": None if value is None else as_shown(then),
                            "read_again": key in READ_AGAIN})
    return {"changes": changes, "left_out": left_out}


# ── a model for each job ───────────────────────────────────────────────────────

def _in_use(key: str) -> dict:
    """What does this job now, in words."""
    parts = in_words.JOBS[key][2]
    url = getattr(settings, parts["url"]) if "url" in parts else ""
    if key == "SEARCH":
        name = in_words.CHOICES["SEARCH_SERVICE"].get(settings.SEARCH_SERVICE, settings.SEARCH_SERVICE)
        return {"model": name, "place": "" if not settings.SEARCH_SERVICE else "on the internet" if outside.is_outside(outside.search_address()) else "on your network",
                "outside": bool(settings.SEARCH_SERVICE) and outside.is_outside(outside.search_address())}
    model = getattr(settings, parts["model"])
    if not url and "home" in parts:
        url = getattr(settings, parts["home"])
    if not url and key in ("FACTS", "RESEARCH"):
        return {"model": "The model that writes answers", "place": "", "outside": outside.is_outside(settings.ANSWER_SERVER_URL)}
    if not url:
        return {"model": model or "None", "place": "inside Raven" if model else "", "outside": False}
    host = urlsplit(url).hostname or ""
    place = "on the internet, at " + host if outside.is_outside(url) else "on this computer" if access.is_this_computer(host) else f"on your network, at {host}"
    return {"model": model or "The one that is loaded", "place": place, "outside": outside.is_outside(url)}


def _typed(job: str, changes: dict) -> dict:
    """The settings of a job with what stands in the fields now, checked but not kept."""
    parts = in_words.JOBS.get(job, ("", "", {}))[2]
    if not parts:
        raise RavenError("There is no such job.", 404, "no_job")
    if strange := set(changes) - set(parts.values()):
        raise RavenError(f"{', '.join(strange)} doesn’t belong to this job.", 400, "wrong_setting")
    mine = own.read(settings.OWN_FILE)
    try:
        wanted = {}
        for name, said in changes.items():
            wanted[name] = _known(name).usual if said is None or (value := understood(name, said)) is None else value
        own.sensible(wanted, _after({}, mine))
    except own.WrongSetting as error:
        raise _for_people(error, False) from error
    wanted.update({key: "" for key in _keys_without_a_place(wanted, mine)})
    return wanted


def models(job: str, changes: dict) -> dict:
    """What the server of a job lists. Empty when it lists nothing."""
    parts, wanted = in_words.JOBS.get(job, ("", "", {}))[2], _typed(job, changes)
    now = _after(wanted, own.read(settings.OWN_FILE))
    url = str(now[parts["url"]] if "url" in parts else "")
    if not url and "home" in parts:
        url = f"{str(now[parts['home']]).rstrip('/')}/v1"
    if not url:
        return {"models": []}
    if urlsplit(url).hostname == "api.anthropic.com":  # which is given with and without the end
        url = f"{url.rstrip('/').removesuffix('/v1')}/v1"
    key = now[parts["key"]] or (getattr(settings, parts["key"]) if parts["url"] not in wanted and parts["key"] not in wanted else "")
    headers = {"x-api-key": key, "anthropic-version": "2023-06-01"} if urlsplit(url).hostname == "api.anthropic.com" else {"Authorization": f"Bearer {key}"} if key else {}
    try:
        reply = httpx.get(f"{url.rstrip('/')}/models", timeout=8, headers=headers)
    except (httpx.HTTPError, httpx.InvalidURL) as error:
        why = offline.why(error)
        raise RavenError(why.message if why else f"Nothing answers at {url}. Is the program running there?", 503, "no_server") from error
    if reply.status_code in (401, 403):
        raise RavenError("This server wants another key." if key else "This server wants a key.", 502, "wrong_key")
    try:
        return {"models": sorted({str(each["id"]) for each in reply.json()["data"]}, key=str.casefold)[:2000]} if reply.is_success else {"models": []}
    except (ValueError, LookupError, TypeError):
        return {"models": []}


def attempt(job: str, changes: dict) -> dict:
    """Let a model do a small piece of its work with what stands in the fields, in a program of its own, and say how it went."""
    wanted, began = _typed(job, changes), time.monotonic()
    hidden = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}
    env = os.environ | {"PYTHONPATH": str(settings.BASE_DIR), "PYTHONIOENCODING": "utf-8", own.TRYING: json.dumps(wanted)}
    try:
        done = subprocess.run([sys.executable, "-P", "-m", "app.trying", job], env=env, cwd=settings.BASE_DIR, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=LONGEST_TRIAL, **hidden)
    except subprocess.TimeoutExpired as error:
        raise RavenError(f"It didn’t answer within {LONGEST_TRIAL // 60} minutes.", 504, "too_slow") from error
    try:
        said = json.loads(done.stdout.strip().splitlines()[-1])
    except (IndexError, ValueError) as error:
        log.error("Trying %s ended with %s: %s", job, done.returncode, done.stderr[-2000:])
        raise RavenError(f"The trial broke off. The last words were: {(done.stderr.strip().splitlines() or ['none'])[-1][:300]}", 500, "trial_failed") from error
    return said | {"seconds": round(time.monotonic() - began, 1)}
