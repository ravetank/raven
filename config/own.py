"""
config/own.py
Your own settings, in settings.toml in Proofcrow's data folder. A new version of
Proofcrow replaces config/settings.py and never touches that file.

A line there is the name of a setting and its value, such as
    ANSWER_MODEL = "qwen3"
"""

import json
import math
import os
import re
import socket
import sys
import tomllib
from pathlib import Path
from urllib.parse import urlsplit

NOT_YOURS = {"BASE_DIR", "DATA_DIR", "RAW_DIR", "OWN_FILE"}  # where Proofcrow is, which PROOFCROW_HOME decides
TRYING = "PROOFCROW_TRY"  # values for one program, as JSON
FIRST_NAME = "RAVEN_"  # what the variables began with before Proofcrow had its name
IN_ENVIRONMENT = re.compile(r'^([A-Z][A-Z_]*)\s*=\s*os\.environ\.get\("(\w+)"', re.M)

BEGINNING = """\
# Your own settings for Proofcrow. What each one does is told by: proofcrow set NAME
# Proofcrow reads this file when it starts. A line that you take out goes back to its default.
"""


class WrongSetting(Exception):
    """Something in settings.toml that Proofcrow can't use."""


LEAST_AND_MOST = {  # where a number outside would only lead to an error later on
    "API_PORT": (1, 65535), "CHECKER_LIMIT": (0, 1), "GUIDED_ROUNDS": (0, 10), "GUIDED_SEARCHES": (1, 10), "CHUNK_SIZE": (50, 8000), "SCAN_DPI": (72, 600), "TEMPERATURE": (0, 5),
    **dict.fromkeys(("DENSE_TOP_K", "SPARSE_TOP_K"), (1, 500)), "RERANK_TOP_N": (1, 100), "RERANKER_MAX_LENGTH": (64, 32768),
    "CONTEXT_MAX_TOKENS": (500, 2_000_000), "NOTES_READ_TOKENS": (100, 2_000_000), "RESEARCH_PAGES": (1, 1000),
    **dict.fromkeys(("MAX_NEW_TOKENS", "MODEL_TIMEOUT", "RESEARCH_TIMEOUT", "RESEARCH_SEARCHES"), (1, 1_000_000)),
    **dict.fromkeys(("FACTS_AT_ONCE", "NOTES_AT_ONCE", "RESEARCH_AT_ONCE"), (1, 64)),
}
ONE_OF = {  # what else would only be ignored
    "SCAN_READER": ("auto", "paddleocr-vl", "built-in"), "SEARCH_SERVICE": ("", "tavily", "exa", "brave", "searxng"),
}
WRITTEN_LIKE = {  # the form of a text, and what to say when it has another one
    **dict.fromkeys(("RERANKER_DEVICE", "CHECKER_DEVICE", "READING_DEVICE"), (r"(cuda(:\d+)?|cpu|mps)?", 'a card such as "cuda:0", "cpu", or empty')),
    **dict.fromkeys(("EMBED_QUESTION_FORMAT", "EMBED_TEXT_FORMAT"), (r"(?s)|.*\{text\}.*", 'empty, or has {text} in it, such as "query: {text}"')),
    "RESEARCH_LANGUAGES": (r"[A-Za-z]{2,3}(-\w+)*(\s*,\s*[A-Za-z]{2,3}(-\w+)*)*", 'languages by their short names, such as "en,de"'),
}
NEEDED = {"EMBED_MODEL", "OLLAMA_BASE_URL", "ANSWER_SERVER_URL", "SCAN_MODEL", "API_HOST"}  # nothing works with an empty one


def names(known: dict) -> set[str]:
    """The settings that can be changed."""
    return {name for name in known if re.fullmatch(r"[A-Z][A-Z_0-9]*", name)} - NOT_YOURS


def fitting(name: str, value: object, known: dict) -> object:
    """The value in the form that the setting has, or a WrongSetting that says what it should be."""
    if name not in names(known):
        close = [other for other in sorted(names(known)) if set(name.upper().split("_")) & set(other.split("_"))]
        raise WrongSetting(f"there is no setting {name}" + (f". Did you mean {' or '.join(close[:3])}?" if close else ""))
    usual = known[name]
    if isinstance(usual, bool):
        if isinstance(value, bool):
            return value
        raise WrongSetting(f"{name} is true or false")
    if isinstance(usual, (int, float)) or usual is None:
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise WrongSetting(f"{name} is a number")
        if isinstance(usual, int) and value != int(value):
            raise WrongSetting(f"{name} is a whole number")
        if value < 0:
            raise WrongSetting(f"{name} can't be less than 0")
        least, most = LEAST_AND_MOST.get(name, (0, math.inf))
        if not least <= value <= most:
            raise WrongSetting(f"{name} is a number from {least} to {most}")
        return int(value) if isinstance(usual, int) else float(value)
    if isinstance(usual, str):
        if isinstance(value, str):
            if value and name.endswith(("_URL", "_ADDRESS")) and not _is_address(value):
                near = f"http://{value.strip()}"
                raise WrongSetting(f"{name} is an address that begins with http:// or https://" + (
                    f". Did you mean {near}?" if "://" not in value and _is_address(near) else ", such as http://localhost:11434/v1"))
            return value
        raise WrongSetting(f'{name} is text, in quotes, such as "{usual or "..."}"')
    if isinstance(usual, dict):
        if isinstance(value, dict):
            return value
        raise WrongSetting(f"{name} holds names with values, such as {{ top_p = 0.9 }}")
    if not isinstance(value, (list, tuple)):
        raise WrongSetting(f"{name} is a list, in square brackets")
    if isinstance(usual, tuple):  # of a fixed length, such as the two prices
        if len(value) != len(usual) or any(isinstance(each, bool) or not isinstance(each, (int, float)) for each in value):
            raise WrongSetting(f"{name} holds {len(usual)} numbers")
        return tuple(map(float, value))
    if any(not isinstance(each, str) for each in value):
        raise WrongSetting(f"{name} holds text, each in quotes")
    return value


def sensible(changes: dict, known: dict) -> dict:
    """
    The new values, checked further than `fitting` does. That one also reads the
    file at every start, where a value that is merely useless must not stop
    Proofcrow. Here somebody is about to save it, and can be told.
    """
    fine = {name: None if value is None else fitting(name, value, known) for name, value in changes.items()}
    for name, value in fine.items():
        if value is None:
            continue
        if name in ONE_OF and value not in ONE_OF[name]:
            raise WrongSetting(f"{name} is one of these: {', '.join(each or 'empty' for each in ONE_OF[name])}")
        if name in WRITTEN_LIKE and not re.fullmatch(WRITTEN_LIKE[name][0], value):
            raise WrongSetting(f"{name} is {WRITTEN_LIKE[name][1]}")
        if name in NEEDED and not value.strip():
            raise WrongSetting(f"{name} can't be empty")
        if name == "API_HOST":
            _can_listen(value)
        if name == "ALLOWED_FOLDERS" and (lost := [each for each in value if not Path(each).is_absolute() or not Path(each).is_dir()]):
            raise WrongSetting(f"{name} holds whole paths of folders that are there, and this one isn't: {lost[0]}")
        if name == "ALLOWED_ORIGINS" and (wrong := [each for each in value if not _is_address(each)]):
            raise WrongSetting(f"{name} holds addresses such as https://chat.example.com, and this isn't one: {wrong[0]}")

    def then(name: str) -> object:
        """The value that Proofcrow would work with after this."""
        return known[name] if name not in fine else fine[name] if fine[name] is not None else _usual_of(name)

    if {"CHUNK_SIZE", "CHUNK_OVERLAP"} & set(fine) and then("CHUNK_OVERLAP") > then("CHUNK_SIZE") / 2:
        raise WrongSetting(f"CHUNK_OVERLAP can be half of CHUNK_SIZE at most, which is {then('CHUNK_SIZE') // 2}")
    if {"FACTS_MAX_TOKENS", "CONTEXT_MAX_TOKENS"} & set(fine) and then("FACTS_MAX_TOKENS") > then("CONTEXT_MAX_TOKENS"):
        raise WrongSetting(f"FACTS_MAX_TOKENS can't be more than CONTEXT_MAX_TOKENS, which is {then('CONTEXT_MAX_TOKENS')}")
    if then("SEARCH_SERVICE") == "searxng" and fine.keys() & {"SEARCH_SERVICE", "SEARCH_SERVER_URL"} and not then("SEARCH_SERVER_URL"):
        raise WrongSetting("SEARCH_SERVER_URL can't be empty while SEARCH_SERVICE is searxng")
    return fine


def _usual_of(name: str) -> object:
    from config import explained

    return next(each.usual for each in explained.read() if each.name == name)


def _can_listen(host: str) -> None:
    """An address that this computer doesn't have would keep Proofcrow from starting at all."""
    try:
        with socket.socket(socket.AF_INET6 if ":" in host else socket.AF_INET) as trial:
            trial.bind((host, 0))
    except OSError as error:
        raise WrongSetting(f"API_HOST is an address of this computer, such as 127.0.0.1 or 0.0.0.0, and {host} isn't") from error


def _is_address(text: str) -> bool:
    try:
        place = urlsplit(text)
        return place.scheme in ("http", "https") and bool(place.hostname) and place.port != 0 and not re.search(r"\s", text)
    except ValueError:  # brackets that don't close, or a port that isn't a number
        return False


def read(path: Path) -> dict:
    """What stands in the file. An empty one, or none, is fine."""
    try:
        return tomllib.loads(path.read_text("utf-8-sig"))
    except FileNotFoundError:
        return {}
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        raise WrongSetting(f"Proofcrow can't read {path}: {error}") from error


def apply(known: dict, path: Path) -> None:
    """Put your own values in the place of the usual ones. The environment still wins, because it holds for one run."""
    source = Path(known["__file__"]).read_text("utf-8")
    from_outside = {name for name, variable in IN_ENVIRONMENT.findall(source) if os.environ.get(variable)}
    for variable in ("PROOFCROW_HOME", *(variable for _, variable in IN_ENVIRONMENT.findall(source))):
        old = variable.replace("PROOFCROW_", FIRST_NAME, 1)
        if os.environ.get(old) and not os.environ.get(variable):  # somebody counts on it, so it isn't passed over in silence
            print(f"Proofcrow doesn't read {old} from the environment any more. Its name is {variable} now.", file=sys.stderr)
    wrong, unknown, fine = [], [], {}
    for name, value in read(path).items():
        try:
            fine[name] = fitting(name, value, known)
        except WrongSetting as error:
            (wrong if name in names(known) else unknown).append(str(error))
    if unknown:  # a slip, or a setting that only another version of Proofcrow has. Neither is a reason to stand still
        print(f"Proofcrow leaves these lines in {path} aside:\n" + "\n".join(f"  - {each}" for each in unknown), file=sys.stderr)
    if wrong and sys.argv[1:2] != ["set"]:  # "proofcrow set" has to run, because it can put them right
        raise WrongSetting(f"Proofcrow can't use these lines in {path}:\n" + "\n".join(f"  - {each}" for each in wrong)
                           + "\nCorrect them there, or with: proofcrow set NAME VALUE. Back to the usual value: proofcrow set NAME --default")
    known.update({name: value for name, value in fine.items() if name not in from_outside})
    if tried := os.environ.get(TRYING):  # the app tries values before it keeps them, in a program of its own
        known.update({name: fitting(name, value, known) for name, value in json.loads(tried).items()})


def written(value: object) -> str:
    """A value as TOML, on one line."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False).replace("\x7f", "\\u007f")
    if isinstance(value, dict):
        return "{ " + ", ".join(f"{json.dumps(str(key))} = {written(each)}" for key, each in value.items()) + " }" if value else "{}"
    if isinstance(value, (list, tuple)):
        return f"[{', '.join(map(written, value))}]"
    return repr(value)


def save(path: Path, changes: dict, known: dict) -> None:
    """
    Keep new values in the file. None takes a line out. Everything else in the
    file stays as it is, your comments too, and a value that doesn't fit
    changes nothing.
    """
    now = read(path)
    fine = sensible(changes, known)
    wanted = {name: value for name, value in {**now, **fine}.items() if value is not None}
    text = path.read_text("utf-8-sig") if path.exists() else BEGINNING
    lines = text.splitlines()
    for name, value in fine.items():
        at = next((n for n, line in enumerate(lines) if re.match(rf"\s*{name}\s*=", line)), None)
        new = [] if value is None else [f"{name} = {written(value)}"]
        if at is None:
            lines += new
        else:
            lines[at:at + 1] = new
    text = "\n".join(lines) + "\n"
    if _parsed(text) != _parsed("\n".join(f"{name} = {written(value)}" for name, value in wanted.items())):
        # A value over several lines, or a table. Then the file is written afresh
        text = BEGINNING + "".join(f"{name} = {written(value)}\n" for name, value in wanted.items())
    path.parent.mkdir(parents=True, exist_ok=True)
    fresh = path.with_suffix(".toml.new")
    fresh.write_text(text, "utf-8")
    fresh.replace(path)


def _parsed(text: str) -> dict | None:
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        return None
