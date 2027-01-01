"""
app/claude.py
Gets answers from Claude at Anthropic, through their own library. Proofcrow uses it
when ANSWER_SERVER_URL is https://api.anthropic.com.
"""

from collections.abc import Iterator

import anthropic

from app import model_server
from app.model_server import Heard, Server
from app.errors import ProofcrowError
from config.settings import MAX_NEW_TOKENS, MODEL_TIMEOUT

ROOM = 16_000  # tokens, unless the chat app gives a limit. The model's thinking counts too
ENDED = {"max_tokens": "length", "model_context_window_exceeded": "length"}


def _client(server: Server, timeout: float = MODEL_TIMEOUT) -> anthropic.Anthropic:
    return anthropic.Anthropic(
        api_key=server.key or None, base_url=server.url.removesuffix("/v1"),
        timeout=anthropic.Timeout(timeout, connect=model_server.CONNECT_TIMEOUT),
    )


def _request(server: Server, messages: list[dict], options: dict) -> dict:
    system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
    made = {
        "model": server.model,
        "max_tokens": options.pop("max_tokens", None) or max(MAX_NEW_TOKENS, ROOM),
        "messages": [m for m in messages if m["role"] != "system"],
    }
    if system:
        made["system"] = system
    if stop := options.pop("stop", None):
        made["stop_sequences"] = [stop] if isinstance(stop, str) else stop
    return made | options


def pieces(server: Server, messages: list[dict], options: dict, heard: Heard) -> Iterator[str]:
    """The answer, piece by piece."""
    try:
        with _client(server) as client, client.messages.stream(**_request(server, messages, dict(options))) as stream:
            yield from stream.text_stream
            message = stream.get_final_message()
    except anthropic.APITimeoutError as error:
        raise model_server.too_slow() from error
    except anthropic.APIConnectionError as error:
        raise model_server.not_answering(server) from error
    except anthropic.APIStatusError as error:
        raise model_server.refused(server, error.status_code, str(error.body or error.message)) from error
    except anthropic.APIError as error:
        raise model_server.cut_short(str(error)[:300]) from error
    except anthropic.AnthropicError as error:  # no key at all
        raise model_server.refused(server, 401, str(error)) from error
    if message.stop_reason == "refusal":
        raise ProofcrowError(
            "Claude declined to answer this. Ask it another way, or choose another model.",
            status=502, code="answer_declined",
        )
    heard.finish_reason = ENDED.get(message.stop_reason or "", "stop")
    used = message.usage
    heard.usage = {
        "prompt_tokens": used.input_tokens, "completion_tokens": used.output_tokens,
        "total_tokens": used.input_tokens + used.output_tokens,
    }


def check(server: Server) -> str | None:
    """Return what is wrong, or None when the key and the model are fine."""
    try:
        with _client(server, model_server.CONNECT_TIMEOUT) as client:
            client.with_options(max_retries=0).models.retrieve(server.model)
    except anthropic.APIConnectionError:
        return model_server.not_answering(server).message
    except anthropic.APIStatusError as error:
        return model_server.refused(server, error.status_code, str(error.body or error.message)).message
    except anthropic.AnthropicError as error:
        return model_server.refused(server, 401, str(error)).message
    return None
