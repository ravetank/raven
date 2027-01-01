"""Answers from any model server, from Claude, and what leaves the network."""

import json
from importlib import import_module

import pytest

from app import thinking
from tests.conftest import stream_text
from tests.fakes import _Server

# What OpenAI's newer models say
TURNED_DOWN = {
    "temperature": "Unsupported value: 'temperature' does not support 0.2 with this model.",
    "max_tokens": "Unsupported parameter: 'max_tokens' is not supported with this model. "
                  "Use 'max_completion_tokens' instead.",
}


# ── servers that speak the OpenAI language ─────────────────────────────────────

@pytest.mark.parametrize("stream", [False, True])
def test_options_that_a_model_turns_down_are_left_out(filled, stream, caplog):
    filled.model.turns_down = TURNED_DOWN
    reply = filled.ask("lorebook", stream=stream, max_tokens=77, guided=False)
    assert filled.model.answer in (stream_text(reply) if stream else reply.json()["choices"][0]["message"]["content"])
    assert filled.model.last["max_completion_tokens"] == 77
    assert "temperature" not in filled.model.last
    assert "doesn't take 'temperature'" in caplog.text
    asked = len(filled.model.requests)
    filled.ask("lorebook", guided=False)
    assert len(filled.model.requests) == asked + 1, "what a server doesn't take is only tried once"


def test_another_error_is_passed_on_and_not_tried_again(filled):
    filled.model.turns_down = {"max_tokens": "max_tokens is too large: 9000. This model has 8192."}
    reply = filled.ask("lorebook", max_tokens=9000, guided=False)
    assert reply.status_code == 502 and "too large: 9000" in reply.json()["error"]["message"]
    assert len(filled.model.requests) == 1


@pytest.mark.parametrize("status, code, words", [
    (404, "model_missing", "ANSWER_MODEL"), (429, "model_server_limit", "limit"), (402, "model_server_limit", "balance"),
])
def test_what_a_service_refuses_is_explained(filled, status, code, words):
    filled.model.mode, filled.model.status = "error", status
    error = filled.ask("lorebook").json()["error"]
    assert error["code"] == code and words in error["message"]


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("guided", [False, True])
def test_a_model_that_reads_little_gets_less(proofcrow, stream, guided, caplog):
    proofcrow.add("long", {f"{n}.md": f"# Lorebook {n}\n\n" + f"The lorebook entry number {n} opens a door. " * 60 for n in range(12)})
    proofcrow.model.reads = 12000
    reply = proofcrow.ask("lorebook entry number 3", model="long", stream=stream, guided=guided)
    assert reply.status_code == 200 and "The answer from the model" in (stream_text(reply) if stream else reply.text)
    assert "can't read that much at once" in caplog.text
    asked = len(proofcrow.model.requests)
    proofcrow.ask("lorebook entry number 4", model="long", stream=stream, guided=False)
    assert len(proofcrow.model.requests) == asked + 1, "Proofcrow remembers how much it can read"


def test_a_model_that_reads_too_little_is_an_error_that_says_what_to_do(filled):
    filled.model.reads = 100
    error = filled.ask("lorebook").json()["error"]
    assert error["code"] == "context_too_small" and "proofcrow setup" in error["message"]


def test_options_from_the_settings_are_sent_and_the_chat_app_wins(filled, monkeypatch):
    monkeypatch.setattr(filled.settings, "ANSWER_OPTIONS", {"reasoning_effort": "low", "temperature": 0.7})
    filled.load()
    filled.ask("lorebook")
    assert (filled.model.last["reasoning_effort"], filled.model.last["temperature"]) == ("low", 0.7)
    filled.ask("lorebook", temperature=0.1)
    assert filled.model.last["temperature"] == 0.1


# ── thinking ───────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("said, answer", [
    ("The fuse is 6.3 A.", "The fuse is 6.3 A."),
    ("<think>Which fuse?\nThe big one.</think>\n\nThe fuse is 6.3 A.", "The fuse is 6.3 A."),
    ("\n<thinking>Hm.</thinking>It is red.", "It is red."),
    ("[THINK]Hm.[/THINK]It is red.", "It is red."),
    ("<think></think>Yes", "Yes"),
    ("<thinly cut> is a tag too", "<thinly cut> is a tag too"),
    ("<", "<"),
    ("a <think> in the middle</think> stays", "a <think> in the middle</think> stays"),
    ("<think>It never ends", ""),
])
def test_only_the_answer_is_left(said, answer):
    for size in (1, 2, 5, 1000):
        remover = thinking.Remover()
        shown = "".join(remover.add(said[at:at + size]) for at in range(0, len(said), size)) + remover.rest()
        assert shown == answer
    if "middle" not in said:
        assert thinking.without(said) == answer


def test_no_sign_is_lost_or_cut_in_two(filled):
    """Some servers send an emoji in halves, and signs that httpx takes for the end of a line."""
    filled.model.mode, filled.model.answer = "halves", "A pump \U0001f600\u2028and\x85a fan \U0001f527."
    assert stream_text(filled.ask("lorebook", stream=True, list_sources=False)) == filled.model.answer


@pytest.mark.parametrize("stream", [False, True])
def test_half_a_character_is_left_out(filled, stream):
    filled.model.answer = "A pump \ud83d and a \ude00 fan \ud83d"
    reply = filled.ask("lorebook", stream=stream, list_sources=False)
    said = stream_text(reply) if stream else reply.json()["choices"][0]["message"]["content"]
    assert said.split() == ["A", "pump", "and", "a", "fan"]


def test_thinking_whose_start_the_server_kept_is_left_out():
    assert thinking.without("Which fuse? The big one.</think>\nThe fuse is 6.3 A.") == "The fuse is 6.3 A."


@pytest.mark.parametrize("stream", [False, True])
def test_thinking_never_reaches_the_chat_app(filled, stream):
    filled.model.answer = "<think>I should look at the lorebook first.</think> It is a book."
    reply = filled.ask("lorebook", stream=stream, list_sources=False)
    said = stream_text(reply) if stream else reply.json()["choices"][0]["message"]["content"]
    assert said.strip() == "It is a book."


def test_nothing_but_thinking_is_an_error(filled):
    filled.model.answer, filled.model.finish_reason = "<think>Well, let me see", "length"
    assert "length limit" in filled.ask("lorebook").json()["error"]["message"]


# ── Claude ─────────────────────────────────────────────────────────────────────

class FakeClaude(_Server):
    """Anthropic's service, as its documentation describes it."""
    status, stop_reason, dies = 200, "end_turn", False

    def handle(self, request, body) -> None:
        if self.status != 200:
            error = {"type": "some_error", "message": "that didn't work"}
            self.send_json(request, {"type": "error", "error": error}, self.status)
            return
        events = [
            {"type": "message_start", "message": {
                "id": "msg_1", "type": "message", "role": "assistant", "model": body["model"], "content": [],
                "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 11, "output_tokens": 1}}},
            {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
            *({"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": text}}
              for text in ("The fuse ", "is 6.3 A.")),
            {"type": "content_block_stop", "index": 0},
            {"type": "message_delta", "delta": {"stop_reason": self.stop_reason, "stop_sequence": None},
             "usage": {"output_tokens": 7}},
            {"type": "message_stop"},
        ]
        if self.dies:
            events[4:] = [{"type": "error", "error": {"type": "overloaded_error", "message": "Overloaded"}}]
        request.close_connection = True
        request.send_response(200)
        request.send_header("Content-Type", "text/event-stream")
        request.end_headers()
        request.wfile.write("".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events).encode())


@pytest.fixture
def claude(filled, monkeypatch):
    server = FakeClaude()
    monkeypatch.setattr(filled.settings, "ANSWER_SERVER_URL", server.url)
    monkeypatch.setattr(filled.settings, "ANSWER_API_KEY", "secret")
    monkeypatch.setattr(filled.settings, "ANSWER_MODEL", "some-claude")
    monkeypatch.setattr(filled.settings, "ANSWER_OPTIONS", {"output_config": {"effort": "low"}})
    filled.load()
    monkeypatch.setattr(import_module("app.model_server").ANSWERS, "is_claude", True)
    monkeypatch.setattr("anthropic._base_client.INITIAL_RETRY_DELAY", 0.01)
    yield server
    server.stop()


def test_claude_is_known_by_its_address(filled, monkeypatch):
    assert import_module("app.model_server").ANSWERS.is_claude is False
    monkeypatch.setattr(filled.settings, "ANSWER_SERVER_URL", "https://api.anthropic.com/v1/")
    filled.load()
    assert import_module("app.model_server").ANSWERS.is_claude is True


@pytest.mark.parametrize("stream", [False, True])
def test_claude_writes_an_answer(filled, claude, stream):
    reply = filled.ask("lorebook", stream=stream, temperature=0.9, max_tokens=500, stop="END", list_sources=False)
    said = stream_text(reply) if stream else reply.json()["choices"][0]["message"]["content"]
    assert said == "The fuse is 6.3 A."
    if not stream:
        assert reply.json()["usage"] == {"prompt_tokens": 11, "completion_tokens": 7, "total_tokens": 18}
    sent = claude.requests[-1]["body"]
    assert (sent["model"], sent["max_tokens"], sent["stop_sequences"]) == ("some-claude", 500, ["END"])
    assert sent["output_config"] == {"effort": "low"} and "temperature" not in sent
    assert "own collection of documents" in sent["system"]
    assert [turn["role"] for turn in sent["messages"]] == ["user"]


@pytest.mark.parametrize("change, code", [
    ({"status": 401}, "model_server_key"), ({"status": 404}, "model_missing"), ({"status": 529}, "model_server_error"),
    ({"stop_reason": "refusal"}, "answer_declined"), ({"dies": True}, "model_server_error"),
])
def test_what_goes_wrong_with_claude_is_named(filled, claude, change, code):
    for name, value in change.items():
        setattr(claude, name, value)
    error = filled.ask("lorebook").json()["error"]
    assert error["code"] == code, error


def test_claude_that_cannot_be_reached_is_named(filled, claude):
    claude.stop()
    assert filled.ask("lorebook").json()["error"]["code"] == "model_server_down"
    assert "isn't answering" in " ".join(filled.api.health(deep=True)["problems"])


# ── what leaves the network ────────────────────────────────────────────────────

@pytest.mark.parametrize("url, outside", [
    ("http://localhost:5000/v1", False), ("http://172.23.64.1:5000/v1", False), ("http://192.168.2.100", False),
    ("http://[::1]:80", False), ("http://ollama:11434", False), ("http://pc.local", False), ("", False),
    ("https://api.openai.com/v1", True), ("https://api.anthropic.com", True), ("http://8.8.8.8/v1", True),
])
def test_servers_on_the_internet_are_known(url, outside):
    from app.outside import is_outside

    assert is_outside(url) is outside


def test_proofcrow_says_what_leaves_the_network(filled, monkeypatch):
    assert filled.api.health(deep=True)["leaves_this_network"] == []
    monkeypatch.setattr(filled.settings, "RERANKER_SERVER_URL", "https://rerank.example.com/v1")
    assert filled.api.health(deep=True)["leaves_this_network"] == [
        "Your questions and the passages found for them go to rerank.example.com"]
