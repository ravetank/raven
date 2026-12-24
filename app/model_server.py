"""
app/model_server.py
Talks to the model server that writes the answers: TabbyAPI, llama.cpp, vLLM,
Ollama, LM Studio or any other that speaks the OpenAI language, on this
computer or on the internet. Claude at Anthropic goes through app/claude.py.

Every way the server can fail ends in a RavenError that names the problem.
An answer that was cut short is never passed off as a finished one.
"""

import json
import logging
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from urllib.parse import urlsplit

import httpx

from app import thinking
from app.errors import RavenError
from config.settings import (
    ANSWER_API_KEY,
    ANSWER_MODEL,
    ANSWER_OPTIONS,
    ANSWER_SERVER_URL,
    MAX_NEW_TOKENS,
    MODEL_TIMEOUT,
    TEMPERATURE,
)

log = logging.getLogger("raven")

CONNECT_TIMEOUT = 5  # seconds
URL = ANSWER_SERVER_URL.rstrip("/")
CLAUDE = urlsplit(ANSWER_SERVER_URL).hostname == "api.anthropic.com"  # speaks a language of its own
ALWAYS_SENT = {"model", "messages", "stream"}

# Options this server has turned down, so that they are only tried once
_left_out: set[str] = set()
_other_names: dict[str, str] = {}


@dataclass
class Heard:
    """What a server says about an answer, beside its words."""
    finish_reason: str | None = None
    usage: dict = field(default_factory=dict)


# ── what can go wrong ──────────────────────────────────────────────────────────

def not_answering() -> RavenError:
    return RavenError(
        f"The model server at {ANSWER_SERVER_URL} isn't answering. Start it, or correct "
        "ANSWER_SERVER_URL in config/settings.py.",
        status=503, code="model_server_down",
    )


def too_slow() -> RavenError:
    return RavenError(
        f"The model server took longer than {MODEL_TIMEOUT:g} seconds to answer. It may still be "
        "loading a model. Try again, or raise MODEL_TIMEOUT in config/settings.py.",
        status=504, code="model_server_slow",
    )


def cut_short(reason: str = "") -> RavenError:
    return RavenError(
        "The model server stopped before the answer was finished" + (f": {reason}" if reason else "."),
        status=502, code="answer_cut_short",
    )


def _no_words(finish_reason: str | None) -> RavenError:
    if finish_reason == "length":
        return RavenError(
            "The model reached its length limit before it wrote an answer. Raise the length limit in the "
            "chat app, or MAX_NEW_TOKENS in config/settings.py.",
            status=502, code="answer_empty",
        )
    return RavenError(
        "The model server replied without any words. Try again, or check the model on its server.",
        status=502, code="answer_empty",
    )


def _what_it_said(body: str) -> str:
    """Pull the readable part out of an error reply."""
    try:
        data = json.loads(body)
    except ValueError:
        return body.strip()[:300]
    if isinstance(data, list) and data:  # Google sends a list with one error in it
        data = data[0]
    for name in ("error", "detail", "message"):
        found = data.get(name) if isinstance(data, dict) else None
        if isinstance(found, dict):
            found = found.get("message")
        if found:
            return str(found)[:300]
    return body.strip()[:300]


def refused(status: int, body: str) -> RavenError:
    said = _what_it_said(body)
    if status in (401, 403):
        return RavenError(
            "The model server rejected Raven's key. Put the right one in the environment as RAVEN_ANSWER_KEY, "
            f"or in config/settings.py as ANSWER_API_KEY. It said: {said}",
            status=502, code="model_server_key",
        )
    if status == 404:
        return RavenError(
            f"The model server doesn't know the model '{ANSWER_MODEL}', or its address is wrong. Correct "
            f"ANSWER_MODEL or ANSWER_SERVER_URL in config/settings.py. It said: {said}",
            status=502, code="model_missing",
        )
    if status in (402, 429):
        return RavenError(
            f"The model server takes no more requests for now, because of a limit or an empty balance. It said: {said}",
            status=503, code="model_server_limit",
        )
    return RavenError(
        f"The model server reported an error ({status}): {said}", status=502, code="model_server_error",
    )


# ── asking ─────────────────────────────────────────────────────────────────────

def _headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {ANSWER_API_KEY}"} if ANSWER_API_KEY else {}


def _body(messages: list[dict], stream: bool, options: dict | None) -> dict:
    wanted = {
        "max_tokens": MAX_NEW_TOKENS, "temperature": TEMPERATURE, **ANSWER_OPTIONS, **(options or {}),
    }
    kept = {_other_names.get(name, name): value for name, value in wanted.items() if name not in _left_out}
    return {"model": ANSWER_MODEL, "messages": messages, **kept, "stream": stream}


def _learn(status: int, reply: str, body: dict) -> bool:
    """
    Some models turn down a request over one option: a temperature they don't
    have, or a length limit that goes by another name. Remember that, and say
    whether the request is worth sending again.
    """
    if status not in (400, 422):
        return False
    said = _what_it_said(reply)
    if "max_tokens" in body and "max_completion_tokens" in said:
        _other_names["max_tokens"] = "max_completion_tokens"
        return True
    for name in sorted(set(body) - ALWAYS_SENT, key=len, reverse=True):
        # A length limit that is too high is for the user to correct
        if "max" not in name and re.search(rf"\b{re.escape(name)}\b", said):
            log.warning("The model server doesn't take '%s', so Raven leaves it out. It said: %s", name, said)
            _left_out.add(name)
            return True
    return False


def _client() -> httpx.Client:
    return httpx.Client(timeout=httpx.Timeout(MODEL_TIMEOUT, connect=CONNECT_TIMEOUT), headers=_headers())


def check() -> str | None:
    """Return what is wrong with the model server, or None when it answers."""
    if CLAUDE:
        from app import claude

        return claude.check()
    try:
        with httpx.Client(timeout=CONNECT_TIMEOUT, headers=_headers()) as client:
            reply = client.get(f"{URL}/models")
    except (httpx.HTTPError, httpx.InvalidURL):
        return not_answering().message
    return None if reply.is_success else refused(reply.status_code, reply.text).message


class Answer:
    """An answer, whole. `usage` holds the token counts the server reported."""

    def __init__(self, text: str, finish_reason: str = "stop", usage: dict | None = None):
        self.text = text
        self.finish_reason = finish_reason
        self.usage = usage or {}


def complete(messages: list[dict], options: dict | None = None) -> Answer:
    """Ask for a whole answer."""
    if CLAUDE:
        stream = AnswerStream(messages, options)
        text = "".join(stream)
        return Answer(text, stream.finish_reason or "stop", stream.usage)
    try:
        with _client() as client:
            while True:
                body = _body(messages, False, options)
                reply = client.post(f"{URL}/chat/completions", json=body)
                if reply.is_success or not _learn(reply.status_code, reply.text, body):
                    break
    except (httpx.ConnectError, httpx.ConnectTimeout, httpx.InvalidURL, httpx.UnsupportedProtocol) as error:
        raise not_answering() from error
    except httpx.TimeoutException as error:
        raise too_slow() from error
    except httpx.HTTPError as error:
        raise cut_short() from error
    if not reply.is_success:
        raise refused(reply.status_code, reply.text)
    try:
        data = reply.json()
        choice = data["choices"][0]
        answer = Answer(
            thinking.without(choice["message"]["content"] or ""), choice.get("finish_reason") or "stop", data.get("usage"),
        )
    except (ValueError, LookupError, TypeError) as error:
        raise RavenError(
            f"The model server sent a reply Raven can't read: {_what_it_said(reply.text)}",
            status=502, code="model_server_error",
        ) from error
    if not answer.text.strip():
        raise _no_words(answer.finish_reason)
    return answer


class AnswerStream:
    """
    An answer that arrives piece by piece. Loop over it to get the text.

    `finish_reason` is filled in at the end. A failure raises a RavenError,
    even halfway through. Call close() to stop the model early.
    """

    def __init__(self, messages: list[dict], options: dict | None = None, sources: list[dict] | None = None):
        self._heard = Heard()
        self.sources = sources or []
        self._pieces = self._read(messages, options)

    @property
    def finish_reason(self) -> str | None:
        return self._heard.finish_reason

    @property
    def usage(self) -> dict:
        return self._heard.usage

    def __iter__(self) -> Iterator[str]:
        return self._pieces

    def close(self) -> None:
        self._pieces.close()

    def _read(self, messages: list[dict], options: dict | None) -> Iterator[str]:
        if CLAUDE:
            from app import claude

            arriving = claude.pieces(messages, {**ANSWER_OPTIONS, **_without_tuning(options)}, self._heard)
        else:
            arriving = _pieces(messages, options, self._heard)
        said_something, thoughts = False, thinking.Remover()
        try:
            for piece in arriving:
                if piece := thoughts.add(piece):
                    said_something = said_something or bool(piece.strip())
                    yield piece
            if piece := thoughts.rest():
                said_something = said_something or bool(piece.strip())
                yield piece
        finally:
            arriving.close()
        if self.finish_reason is None:
            raise cut_short()
        if not said_something:
            raise _no_words(self.finish_reason)


def _without_tuning(options: dict | None) -> dict:
    """The chat app's options that Claude's own service has too. It took out the ones that tune chance."""
    return {name: value for name, value in (options or {}).items() if name in ("max_tokens", "stop")}


def _pieces(messages: list[dict], options: dict | None, heard: Heard) -> Iterator[str]:
    """The pieces of an answer from a server that speaks the OpenAI language."""
    try:
        with _client() as client:
            again = True
            while again:
                again = False
                body = _body(messages, True, options)
                with client.stream("POST", f"{URL}/chat/completions", json=body) as reply:
                    if not reply.is_success:
                        said = reply.read().decode("utf-8", "replace")
                        if not _learn(reply.status_code, said, body):
                            raise refused(reply.status_code, said)
                        again = True
                        continue
                    for line in reply.iter_lines():
                        if not line.startswith("data:"):
                            continue
                        data = line[5:].strip()
                        if data == "[DONE]":
                            break
                        if piece := _piece(data, heard):
                            yield piece
    except (httpx.ConnectError, httpx.ConnectTimeout, httpx.InvalidURL, httpx.UnsupportedProtocol) as error:
        raise not_answering() from error
    except httpx.TimeoutException as error:
        raise too_slow() from error
    except httpx.HTTPError as error:
        raise cut_short() from error


def _piece(data: str, heard: Heard) -> str:
    try:
        event = json.loads(data)
    except ValueError as error:
        raise cut_short("it sent something Raven can't read") from error
    if event.get("error"):
        raise cut_short(_what_it_said(data))
    heard.usage = event.get("usage") or heard.usage
    for choice in event.get("choices") or []:
        heard.finish_reason = choice.get("finish_reason") or heard.finish_reason
        return (choice.get("delta") or {}).get("content") or ""
    return ""


class FixedAnswer:
    """Something Raven says itself, in the same form as a streamed answer."""

    finish_reason = "stop"

    def __init__(self, text: str):
        self.text = text
        self.sources: list[dict] = []

    def __iter__(self) -> Iterator[str]:
        return iter([self.text])

    def close(self) -> None:
        pass
