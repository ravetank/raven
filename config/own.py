"""
config/own.py
Your own settings, in settings.toml in Raven's data folder. A new version of
Raven replaces config/settings.py and never touches that file.

A line there is the name of a setting and its value, such as
    ANSWER_MODEL = "qwen3"
"""

import json
import math
import os
import re
import sys
import tomllib
from pathlib import Path
from urllib.parse import urlsplit

NOT_YOURS = {"BASE_DIR", "DATA_DIR", "RAW_DIR", "OWN_FILE"}  # where Raven is, which RAVEN_HOME decides
IN_ENVIRONMENT = re.compile(r'^([A-Z][A-Z_]*)\s*=\s*os\.environ\.get\("(\w+)"', re.M)

BEGINNING = """\
# Your own settings for Raven. What each one does is told by: raven set NAME
# Raven reads this file when it starts. A line that you take out goes back to its default.
"""


class WrongSetting(Exception):
    """Something in settings.toml that Raven can't use."""


LEAST_AND_MOST = {  # where a number outside would only lead to an error later on
    "API_PORT": (1, 65535), "CHECKER_LIMIT": (0, 1), "CHUNK_SIZE": (50, 8000), "SCAN_DPI": (72, 600), "TEMPERATURE": (0, 5),
    **dict.fromkeys(("DENSE_TOP_K", "SPARSE_TOP_K"), (1, 500)), "RERANK_TOP_N": (1, 100), "RERANKER_MAX_LENGTH": (64, 32768),
    "CONTEXT_MAX_TOKENS": (500, 2_000_000), "NOTES_READ_TOKENS": (100, 2_000_000), "RESEARCH_PAGES": (1, 1000),
    **dict.fromkeys(("MAX_NEW_TOKENS", "MODEL_TIMEOUT", "RESEARCH_TIMEOUT", "RESEARCH_SEARCHES"), (1, 1_000_000)),
    **dict.fromkeys(("FACTS_AT_ONCE", "NOTES_AT_ONCE", "RESEARCH_AT_ONCE"), (1, 64)),
}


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
        raise WrongSetting(f"Raven can't read {path}: {error}") from error


def apply(known: dict, path: Path) -> None:
    """Put your own values in the place of the usual ones. The environment still wins, because it holds for one run."""
    source = Path(known["__file__"]).read_text("utf-8")
    from_outside = {name for name, variable in IN_ENVIRONMENT.findall(source) if os.environ.get(variable)}
    wrong, unknown, fine = [], [], {}
    for name, value in read(path).items():
        try:
            fine[name] = fitting(name, value, known)
        except WrongSetting as error:
            (wrong if name in names(known) else unknown).append(str(error))
    if unknown:  # a slip, or a setting that only another version of Raven has. Neither is a reason to stand still
        print(f"Raven leaves these lines in {path} aside:\n" + "\n".join(f"  - {each}" for each in unknown), file=sys.stderr)
    if wrong and sys.argv[1:2] != ["set"]:  # "raven set" has to run, because it can put them right
        raise WrongSetting(f"Raven can't use these lines in {path}:\n" + "\n".join(f"  - {each}" for each in wrong)
                           + "\nCorrect them there, or with: raven set NAME VALUE. Back to the usual value: raven set NAME --default")
    known.update({name: value for name, value in fine.items() if name not in from_outside})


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
    fine = {name: None if value is None else fitting(name, value, known) for name, value in changes.items()}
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
