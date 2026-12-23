"""
app/model_server.py
Talks to the model server that writes the answers. TabbyAPI today, through
its OpenAI-compatible /v1/chat/completions endpoint.

Every way the server can fail ends in a RavenError that names the problem.
An answer that was cut short is never passed off as a finished one.
"""

import json
from collections.abc import Iterator

import httpx

from app.errors import RavenError
from config.settings import (
    GENERATION_MODEL,
    MAX_NEW_TOKENS,
    MODEL_TIMEOUT,
    TABBY_API_KEY,
    TABBY_BASE_URL,
    TEMPERATURE,
)

CONNECT_TIMEOUT = 5  # seconds. The server is on this computer or its network.


def _not_answering() -> RavenError:
    return RavenError(
        f"The model server at {TABBY_BASE_URL} isn't answering. Start TabbyAPI, or correct "
        "TABBY_BASE_URL in config/settings.py.",
        status=503, code="model_server_down",
    )


def _too_slow() -> RavenError:
    return RavenError(
        f"The model server took longer than {MODEL_TIMEOUT:g} seconds to answer. It may still be "
        "loading a model. Try again, or raise MODEL_TIMEOUT in config/settings.py.",
        status=504, code="model_server_slow",
    )


def _cut_short(reason: str = "") -> RavenError:
    return RavenError(
        "The model server stopped before the answer was finished" + (f": {reason}" if reason else "."),
        status=502, code="answer_cut_short",
    )


def _no_words(finish_reason: str) -> RavenError:
    if finish_reason == "length":
        return RavenError(
            "The model reached its length limit before it wrote an answer. Raise the length limit in the "
            "chat app, or MAX_NEW_TOKENS in config/settings.py.",
            status=502, code="answer_empty",
        )
    return RavenError(
        "The model server replied without any words. Try again, or check the model in TabbyAPI.",
        status=502, code="answer_empty",
    )


def _what_it_said(body: str) -> str:
    """Pull the readable part out of an error reply."""
    try:
        data = json.loads(body)
    except ValueError:
        return body.strip()[:300]
    for name in ("error", "detail", "message"):
        found = data.get(name) if isinstance(data, dict) else None
        if isinstance(found, dict):
            found = found.get("message")
        if found:
            return str(found)[:300]
    return body.strip()[:300]


def _refused(status: int, body: str) -> RavenError:
    if status in (401, 403):
        return RavenError(
            "The model server rejected Raven's key. Set TABBY_API_KEY in config/settings.py to the key "
            "TabbyAPI uses.",
            status=502, code="model_server_key",
        )
    return RavenError(
        f"The model server reported an error ({status}): {_what_it_said(body)}",
        status=502, code="model_server_error",
    )


def _request(messages: list[dict], stream: bool, options: dict | None) -> dict:
    return {
        "headers": {"Authorization": f"Bearer {TABBY_API_KEY}"},
        "json": {
            "model": GENERATION_MODEL,
            "messages": messages,
            "max_tokens": MAX_NEW_TOKENS,
            "temperature": TEMPERATURE,
            **(options or {}),
            "stream": stream,
        },
    }


def _client() -> httpx.Client:
    return httpx.Client(timeout=httpx.Timeout(MODEL_TIMEOUT, connect=CONNECT_TIMEOUT))


def check() -> str | None:
    """Return what is wrong with the model server, or None when it answers."""
    try:
        with httpx.Client(timeout=CONNECT_TIMEOUT) as client:
            reply = client.get(f"{TABBY_BASE_URL}/models", headers={"Authorization": f"Bearer {TABBY_API_KEY}"})
    except httpx.HTTPError:
        return _not_answering().message
    return None if reply.is_success else _refused(reply.status_code, reply.text).message


class Answer:
    """An answer, whole. `usage` holds the token counts the server reported."""

    def __init__(self, text: str, finish_reason: str = "stop", usage: dict | None = None):
        self.text = text
        self.finish_reason = finish_reason
        self.usage = usage or {}


def complete(messages: list[dict], options: dict | None = None) -> Answer:
    """Ask for a whole answer."""
    try:
        with _client() as client:
            reply = client.post(f"{TABBY_BASE_URL}/chat/completions", **_request(messages, False, options))
    except (httpx.ConnectError, httpx.ConnectTimeout) as error:
        raise _not_answering() from error
    except httpx.TimeoutException as error:
        raise _too_slow() from error
    except httpx.HTTPError as error:
        raise _cut_short() from error
    if not reply.is_success:
        raise _refused(reply.status_code, reply.text)
    try:
        data = reply.json()
        choice = data["choices"][0]
        answer = Answer(choice["message"]["content"] or "", choice.get("finish_reason") or "stop", data.get("usage"))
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
        self.finish_reason: str | None = None
        self.sources = sources or []
        self._pieces = self._read(messages, options)

    def __iter__(self) -> Iterator[str]:
        return self._pieces

    def close(self) -> None:
        self._pieces.close()

    def _read(self, messages: list[dict], options: dict | None) -> Iterator[str]:
        said_something = False
        try:
            with _client() as client, client.stream(
                "POST", f"{TABBY_BASE_URL}/chat/completions", **_request(messages, True, options),
            ) as reply:
                if not reply.is_success:
                    raise _refused(reply.status_code, reply.read().decode("utf-8", "replace"))
                for line in reply.iter_lines():
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    piece = self._piece(data)
                    if piece:
                        said_something = said_something or bool(piece.strip())
                        yield piece
        except (httpx.ConnectError, httpx.ConnectTimeout) as error:
            raise _not_answering() from error
        except httpx.TimeoutException as error:
            raise _too_slow() from error
        except httpx.HTTPError as error:
            raise _cut_short() from error
        if self.finish_reason is None:
            raise _cut_short()
        if not said_something:
            raise _no_words(self.finish_reason)

    def _piece(self, data: str) -> str:
        try:
            event = json.loads(data)
        except ValueError as error:
            raise _cut_short("it sent something Raven can't read") from error
        if event.get("error"):
            raise _cut_short(_what_it_said(data))
        for choice in event.get("choices") or []:
            self.finish_reason = choice.get("finish_reason") or self.finish_reason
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
