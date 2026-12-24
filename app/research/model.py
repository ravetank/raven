"""
app/research/model.py
The model that plans a piece of research: its own, or the one that writes the
answers. What a paid one costs counts towards the limit.
"""

import logging

from app.errors import RavenError
from app.model_server import ANSWERS, Server, complete, objects_in
from app.research.search import Purse
from app.splitting import count_tokens
from config import settings

log = logging.getLogger("raven")

ROOM = 3000  # tokens for a reply


def planner() -> Server:
    if not settings.RESEARCH_SERVER_URL and not settings.RESEARCH_MODEL:
        return ANSWERS
    return Server(
        settings.RESEARCH_SERVER_URL or ANSWERS.url,
        settings.RESEARCH_API_KEY or ("" if settings.RESEARCH_SERVER_URL else ANSWERS.key),
        settings.RESEARCH_MODEL or ANSWERS.model, settings.RESEARCH_OPTIONS, "RESEARCH",
    )


def cost(read: int, written: int) -> float:
    """Dollars for so many tokens. Nothing for a model of your own."""
    for_reading, for_writing = settings.RESEARCH_MODEL_PRICE
    return (read * for_reading + written * for_writing) / 1_000_000


def form(name: str, **parts: dict) -> dict:
    """The JSON that a reply has to be."""
    return {"type": "json_schema", "json_schema": {"name": name, "strict": True, "schema": shape(**parts)}}


def shape(**parts: dict) -> dict:
    return {"type": "object", "additionalProperties": False, "required": list(parts), "properties": parts}


def listing(items: dict) -> dict:
    return {"type": "array", "items": items}


WORDS = {"type": "string"}


def ask(server: Server, request: str, wanted: dict, purse: Purse) -> dict:
    """What the model replies, as an object with the first name of the form in it. Empty when it is of no use."""
    most = cost(int(count_tokens(request) * 1.2) + 200, ROOM)
    purse.take(most)
    paid = most
    try:
        answer = complete([{"role": "user", "content": request}],
                          {"temperature": 0, "max_tokens": ROOM, "response_format": wanted}, server)
        if answer.usage:
            paid = cost(answer.usage.get("prompt_tokens") or 0, answer.usage.get("completion_tokens") or 0)
    except RavenError as error:
        if error.code not in ("answer_empty", "model_server_error"):
            raise
        log.warning("The model that plans the research gave no reply that Raven can use. %s", error.message)
        return {}
    finally:
        purse.settle(most, paid)
    schema = wanted["json_schema"]["schema"]
    return next((fitted(each, schema) for each in objects_in(answer.text) if schema["required"][0] in each), {})


def fitted(said: object, wanted: dict) -> object:
    """
    A reply in the shape that was asked for. Not every server holds a model to
    it, and what comes instead of a list or of words would stop the research.
    """
    kind = wanted.get("type")
    if kind == "object" and isinstance(said, dict):
        return {name: fitted(said[name], part) for name, part in wanted["properties"].items() if name in said}
    if kind == "array":
        return [fitted(each, wanted["items"]) for each in said if each is not None] if isinstance(said, list) else []
    if kind == "integer" and isinstance(said, str):
        return int(said) if said.strip().isdecimal() else 0
    return "" if said is None or isinstance(said, (list, dict)) else said


def text(said: object, longest: int = 200) -> str:
    """Words from a reply, on one line and not too many."""
    return " ".join(str(said).split())[:longest] if isinstance(said, (str, int, float)) else ""


def texts(said: object, most: int, longest: int = 200) -> list[str]:
    if not isinstance(said, list):
        return []
    return list(dict.fromkeys(each for each in (text(item, longest) for item in said) if each))[:most]
