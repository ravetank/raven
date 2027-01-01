"""
app/model_server.py
Talks to the model server that writes the answers: TabbyAPI, llama.cpp, vLLM,
Ollama, LM Studio or any other that speaks the OpenAI language, on this
computer or on the internet. Claude at Anthropic goes through app/claude.py.

Every way the server can fail ends in a ProofcrowError that names the problem.
An answer that was cut short is never passed off as a finished one.
"""

import json
import logging
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from urllib.parse import urlsplit

import httpx

from app import offline, thinking
from app.asking import whole
from app.errors import ProofcrowError
from config.settings import (
    ANSWER_API_KEY,
    ANSWER_MODEL,
    ANSWER_OPTIONS,
    ANSWER_SERVER_URL,
    MAX_NEW_TOKENS,
    MODEL_TIMEOUT,
    TEMPERATURE,
)

log = logging.getLogger("proofcrow")

CONNECT_TIMEOUT = 5  # seconds
ALWAYS_SENT = {"model", "messages", "stream"}
NOT_A_WRITER = re.compile(r"embed|rerank|bge-|minilm|whisper|tts", re.I)


@dataclass
class Server:
    """One model on one server."""
    url: str
    key: str
    model: str
    options: dict
    name: str  # what its settings begin with, such as ANSWER for ANSWER_SERVER_URL
    # Options it has turned down, so that they are only tried once
    left_out: set[str] = field(default_factory=set)
    other_names: dict[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.url = self.url.rstrip("/")
        self.is_claude = urlsplit(self.url).hostname == "api.anthropic.com"  # speaks a language of its own


ANSWERS = Server(ANSWER_SERVER_URL, ANSWER_API_KEY, ANSWER_MODEL, ANSWER_OPTIONS, "ANSWER")


@dataclass
class Heard:
    """What a server says about an answer, beside its words."""
    finish_reason: str | None = None
    usage: dict = field(default_factory=dict)


# How servers say that a prompt doesn't fit
TOO_LONG = re.compile(r"context (?:length|size|window)|prompt is (?:too long|longer)|too many tokens|maximum.{0,40}tokens", re.I)


# ── what can go wrong ──────────────────────────────────────────────────────────

def not_answering(server: Server) -> ProofcrowError:
    return ProofcrowError(
        f"The model server at {server.url} isn't answering. Start it, or correct "
        f"{server.name}_SERVER_URL in settings.toml.",
        status=503, code="model_server_down",
    )


def too_slow() -> ProofcrowError:
    return ProofcrowError(
        f"The model server took longer than {MODEL_TIMEOUT:g} seconds to answer. It may still be "
        "loading a model. Try again, or raise MODEL_TIMEOUT in settings.toml.",
        status=504, code="model_server_slow",
    )


def cut_short(reason: str = "") -> ProofcrowError:
    return ProofcrowError(
        "The model server stopped before the answer was finished" + (f": {reason}" if reason else "."),
        status=502, code="answer_cut_short",
    )


def _no_words(finish_reason: str | None) -> ProofcrowError:
    if finish_reason == "length":
        return ProofcrowError(
            "The model reached its length limit before it wrote an answer. Raise the length limit in the "
            "chat app, or MAX_NEW_TOKENS in settings.toml.",
            status=502, code="answer_empty",
        )
    return ProofcrowError(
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


def refused(server: Server, status: int, body: str) -> ProofcrowError:
    said = _what_it_said(body)
    if status in (401, 403):
        return ProofcrowError(
            f"The model server rejected Proofcrow's key. Put the right one in the environment as PROOFCROW_{server.name}_KEY, "
            f"or in settings.toml as {server.name}_API_KEY. It said: {said}",
            status=502, code="model_server_key",
        )
    if status == 404:
        return ProofcrowError(
            f"The model server doesn't know the model '{server.model}', or its address is wrong. Correct "
            f"{server.name}_MODEL or {server.name}_SERVER_URL in settings.toml. It said: {said}",
            status=502, code="model_missing",
        )
    if status in (402, 429):
        return ProofcrowError(
            f"The model server takes no more requests for now, because of a limit or an empty balance. It said: {said}",
            status=503, code="model_server_limit",
        )
    if status in (400, 413) and TOO_LONG.search(said):
        return ProofcrowError(
            "The passages, the conversation and the question are more than this model may read at once. Give it more room on its "
            "server, which 'proofcrow setup' does for Ollama, or lower CONTEXT_MAX_TOKENS and HISTORY_MAX_TOKENS in settings.toml. "
            f"It said: {said}", status=502, code="context_too_small",
        )
    return ProofcrowError(
        f"The model server reported an error ({status}): {said}", status=502, code="model_server_error",
    )


# ── asking ─────────────────────────────────────────────────────────────────────

def _headers(server: Server) -> dict[str, str]:
    return {"Authorization": f"Bearer {server.key}"} if server.key else {}


def _body(server: Server, messages: list[dict], stream: bool, options: dict | None) -> dict:
    wanted = {
        "max_tokens": MAX_NEW_TOKENS, "temperature": TEMPERATURE, **server.options, **(options or {}),
    }
    if not stream:
        wanted.pop("stream_options", None)
    kept = {server.other_names.get(name, name): value for name, value in wanted.items() if name not in server.left_out}
    return {"model": server.model, "messages": messages, **kept, "stream": stream}


def _learn(server: Server, status: int, reply: str, body: dict) -> bool:
    """
    Some models turn down a request over one option: a temperature they don't
    have, or a length limit that goes by another name. Remember that, and say
    whether the request is worth sending again.
    """
    if status not in (400, 422):
        return False
    said = _what_it_said(reply)
    if "max_tokens" in body and "max_completion_tokens" in said:
        server.other_names["max_tokens"] = "max_completion_tokens"
        return True
    for name in sorted(set(body) - ALWAYS_SENT, key=len, reverse=True):
        # A length limit that is too high is for the user to correct
        if "max" not in name and re.search(rf"\b{re.escape(name)}\b", said):
            log.warning("The model server doesn't take '%s', so Proofcrow leaves it out. It said: %s", name, said)
            server.left_out.add(name)
            return True
    return False


def _client(server: Server) -> httpx.Client:
    wait = httpx.Timeout(MODEL_TIMEOUT, connect=CONNECT_TIMEOUT)
    if not server.model:
        with httpx.Client(timeout=wait, headers=_headers(server)) as client:
            server.model = first_model(server, client)
    return httpx.Client(timeout=wait, headers=_headers(server))


def first_model(server: Server, client: httpx.Client) -> str:
    """The first model that a server lists and that can write, for when none is named. Empty when it doesn't list them."""
    reply = client.get(f"{server.url}/models")
    try:
        listed = [str(each["id"]) for each in reply.json()["data"]] if reply.is_success else None
    except (ValueError, LookupError, TypeError):
        listed = None
    if listed is None:
        return ""  # asking it a question will show what is wrong
    able = [name for name in listed if not NOT_A_WRITER.search(name)]
    if not able:
        raise ProofcrowError(
            f"The model server at {server.url} has no model that writes answers yet. Load one there, such as with "
            "'ollama pull qwen3.5:4b' for Ollama.", status=503, code="model_missing",
        )
    log.info("%s_MODEL is empty, so Proofcrow uses the first one the server lists: %s", server.name, able[0])
    return able[0]


def check(server: Server = ANSWERS) -> str | None:
    """Return what is wrong with the model server, or None when it answers."""
    if server.is_claude:
        from app import claude

        return claude.check(server)
    try:
        with httpx.Client(timeout=CONNECT_TIMEOUT, headers=_headers(server)) as client:
            reply = client.get(f"{server.url}/models")
    except (httpx.HTTPError, httpx.InvalidURL) as error:
        return (offline.why(error) or not_answering(server)).message
    return None if reply.is_success else refused(server, reply.status_code, reply.text).message


class Answer:
    """An answer, whole. `usage` holds the token counts the server reported."""

    def __init__(self, text: str, finish_reason: str = "stop", usage: dict | None = None):
        self.text = text
        self.finish_reason = finish_reason
        self.usage = usage or {}


def complete(messages: list[dict], options: dict | None = None, server: Server = ANSWERS) -> Answer:
    """Ask for a whole answer."""
    if server.is_claude:
        stream = AnswerStream(messages, options, server)
        text = "".join(stream)
        return Answer(text, stream.finish_reason or "stop", stream.usage)
    try:
        with _client(server) as client:
            while True:
                body = _body(server, messages, False, options)
                reply = client.post(f"{server.url}/chat/completions", json=body)
                if reply.is_success or not _learn(server, reply.status_code, reply.text, body):
                    break
    except (httpx.ConnectError, httpx.ConnectTimeout, httpx.InvalidURL, httpx.UnsupportedProtocol) as error:
        raise offline.why(error) or not_answering(server) from error
    except httpx.TimeoutException as error:
        raise too_slow() from error
    except httpx.HTTPError as error:
        raise cut_short() from error
    if not reply.is_success:
        raise refused(server, reply.status_code, reply.text)
    try:
        data = reply.json()
        choice = data["choices"][0]
        answer = Answer(
            thinking.without(whole(choice["message"]["content"] or "")), choice.get("finish_reason") or "stop", data.get("usage"),
        )
    except (ValueError, LookupError, TypeError) as error:
        raise ProofcrowError(
            f"The model server sent a reply Proofcrow can't read: {_what_it_said(reply.text)}",
            status=502, code="model_server_error",
        ) from error
    if not answer.text.strip():
        raise _no_words(answer.finish_reason)
    return answer


def objects_in(said: str) -> list[dict]:
    """The JSON objects in a reply, also when there are words around them or the end is missing."""
    found, place, decoder = [], 0, json.JSONDecoder()
    while (place := said.find("{", place)) >= 0:
        try:
            item, place = decoder.raw_decode(said, place)
            found.append(whole(item))  # "\\ud83d" is half a character, which nothing can store
        except ValueError:
            place += 1
    return found


class AnswerStream:
    """
    An answer that arrives piece by piece. Loop over it to get the text.

    `finish_reason` is filled in at the end. A failure raises a ProofcrowError,
    even halfway through. Call close() to stop the model early.
    """

    def __init__(self, messages: list[dict], options: dict | None = None, server: Server = ANSWERS):
        self._heard, self._server = Heard(), server
        self._pieces, self._first = self._read(messages, options), ""

    def begin(self) -> None:
        """Wait for the first words. Until they are there, a failure can still be put right."""
        self._first = next(self._pieces, "")

    @property
    def finish_reason(self) -> str | None:
        return self._heard.finish_reason

    @property
    def usage(self) -> dict:
        return self._heard.usage

    def __iter__(self) -> Iterator[str]:
        if self._first:
            yield self._first
        yield from self._pieces

    def close(self) -> None:
        self._pieces.close()

    def _read(self, messages: list[dict], options: dict | None) -> Iterator[str]:
        if self._server.is_claude:
            from app import claude

            wanted = {**self._server.options, **_without_tuning(options)}
            arriving = claude.pieces(self._server, messages, wanted, self._heard)
        else:
            arriving = _pieces(self._server, messages, options, self._heard)
        said_something, thoughts, half = False, thinking.Remover(), ""
        try:
            for piece in arriving:
                piece, half = _with_half(half + piece)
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


def _with_half(text: str) -> tuple[str, str]:
    """
    A text without half a character, and the half at its end, which belongs to
    what comes next. Some servers cut an emoji in two between two pieces.
    """
    end = len(text) - 1 if text and "\ud800" <= text[-1] <= "\udbff" else len(text)
    return whole(text[:end]), text[end:]


def _lines(reply: httpx.Response) -> Iterator[str]:
    """The lines of a stream. httpx also ends one at a U+2028 or U+0085, which can stand in the middle of an answer."""
    rest = ""
    for text in reply.iter_text():
        *done, rest = (rest + text).split("\n")
        yield from done
    yield rest


def _without_tuning(options: dict | None) -> dict:
    """The chat app's options that Claude's own service has too. It took out the ones that tune chance."""
    return {name: value for name, value in (options or {}).items() if name in ("max_tokens", "stop")}


def _pieces(server: Server, messages: list[dict], options: dict | None, heard: Heard) -> Iterator[str]:
    """The pieces of an answer from a server that speaks the OpenAI language."""
    try:
        with _client(server) as client:
            again = True
            while again:
                again = False
                body = _body(server, messages, True, options)
                with client.stream("POST", f"{server.url}/chat/completions", json=body) as reply:
                    if not reply.is_success:
                        said = reply.read().decode("utf-8", "replace")
                        if not _learn(server, reply.status_code, said, body):
                            raise refused(server, reply.status_code, said)
                        again = True
                        continue
                    for line in _lines(reply):
                        if not line.startswith("data:"):
                            continue
                        data = line[5:].strip()
                        if data == "[DONE]":
                            break
                        if piece := _piece(data, heard):
                            yield piece
    except (httpx.ConnectError, httpx.ConnectTimeout, httpx.InvalidURL, httpx.UnsupportedProtocol) as error:
        raise offline.why(error) or not_answering(server) from error
    except httpx.TimeoutException as error:
        raise too_slow() from error
    except httpx.HTTPError as error:
        raise cut_short() from error


def _piece(data: str, heard: Heard) -> str:
    try:
        event = json.loads(data)
    except ValueError as error:
        raise cut_short("it sent something Proofcrow can't read") from error
    if not isinstance(event, dict):
        return ""
    if event.get("error"):
        raise cut_short(_what_it_said(data))
    heard.usage = event.get("usage") or heard.usage
    for choice in event.get("choices") or []:
        heard.finish_reason = choice.get("finish_reason") or heard.finish_reason
        said = (choice.get("delta") or {}).get("content")
        return said if isinstance(said, str) else ""
    return ""
