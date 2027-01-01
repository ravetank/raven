"""Guided search: the model says what is missing, and Proofcrow looks for that."""

import json

import pytest

from tests.conftest import stream_events, stream_text

FILES = {
    "log.md": "# Log\n\nThe bench went dark on 22 February. The power supply had tripped, the Torrent 1000.",
    "invoice.md": "# Invoice\n\nTorrent 1000, bought at Halvard Components for 219 euros.",
    "seller.md": "# Sellers\n\nHalvard Components is closed on Mondays.",
    **{f"other-{n}.md": f"# Note {n}\n\nThe bench, the power and what went dark in {n}." for n in range(12)},
}
QUESTION = "What did the part cost that made the bench go dark?"


def wants(*rounds):
    """A model that asks for these things one after another, and then answers."""
    left = list(rounds)

    def reply(body) -> str:
        if "Don't answer yet" not in body["messages"][-1]["content"]:
            return "It cost 219 euros [1]."
        return left.pop(0) if left else json.dumps({"missing": "", "searches": [], "useful": []})

    return reply


def wish(missing: str, *searches: str, useful=()) -> str:
    return json.dumps({"missing": missing, "searches": list(searches), "useful": list(useful)})


@pytest.fixture
def bench(proofcrow, monkeypatch):
    monkeypatch.setattr(proofcrow.settings, "RERANK_TOP_N", 3)
    monkeypatch.setattr(proofcrow.settings, "CONTEXT_MAX_TOKENS", 400)
    proofcrow.add("bench", FILES)
    proofcrow.load()
    return proofcrow


def requests_to(proofcrow) -> list[str]:
    return [item["body"]["messages"][-1]["content"] for item in proofcrow.model.requests]


@pytest.mark.parametrize("stream", [False, True])
def test_what_is_missing_is_looked_for_before_the_answer(bench, stream):
    bench.model.answer = wants(wish("the price of the Torrent 1000", "Torrent 1000 invoice", useful=[1]))
    reply = bench.ask(QUESTION, model="bench", stream=stream, list_sources=False)
    if stream:
        last = stream_events(reply)[-1]
        assert stream_text(reply) == "It cost 219 euros [1]."
    else:
        last = reply.json()
    assert last["steps"][0]["searches"] == ["Torrent 1000 invoice"]
    assert last["steps"][0]["missing"] == "the price of the Torrent 1000" and last["steps"][0]["found"] >= 1
    first, second, final = requests_to(bench)
    assert "219 euros" not in first and "219 euros" in second and "219 euros" in final
    assert "Searched for already: Torrent 1000 invoice" in second
    assert "tripped" in final, "what the model found useful stays"


def test_the_first_request_begins_like_the_answers_request(bench):
    """So a server that remembers what it read last has nothing to read twice."""
    bench.model.answer = wants()
    reply = bench.ask(QUESTION, model="bench").json()
    first, final = requests_to(bench)
    same = first.index("Don't answer yet")
    assert first[:same] == final[:same] and QUESTION in final[:same]
    assert reply["steps"] == []
    form = bench.model.requests[0]["body"]
    assert form["response_format"]["json_schema"]["name"] == "next_step" and form["temperature"] == 0


def test_it_names_other_documents_that_may_matter(bench):
    bench.model.answer = wants()
    bench.ask(QUESTION, model="bench")
    read, others = requests_to(bench)[0].split("Other documents that may matter:")
    names = [line.removeprefix("- ") for line in others.strip().splitlines()]
    assert "invoice title" in names and len(names) == len(FILES) - 3
    assert not [name for name in names if f"] {name}" in read], "what it reads already isn't named again"


def test_it_stops_when_nothing_new_turns_up_and_after_the_last_round(bench, monkeypatch):
    bench.model.answer = wants(wish("more", "Torrent 1000 invoice"), wish("more", "Torrent 1000 INVOICE"))
    assert len(bench.ask(QUESTION, model="bench").json()["steps"]) == 1, "the same search isn't made twice"
    bench.model.requests.clear()
    monkeypatch.setattr(bench.settings, "GUIDED_ROUNDS", 2)
    bench.load()
    bench.model.answer = wants(*(wish("more", words) for words in ("Torrent 1000", "Halvard Components", "note 7", "note 9")))
    assert len(bench.ask(QUESTION, model="bench").json()["steps"]) == 2
    assert len(bench.model.requests) == 3


@pytest.mark.parametrize("said", [
    "I would look for the invoice.", '{"missing": "x"', '{"searches": "invoice"}', '{"searches": [3, "", null]}',
    '{"missing": null, "searches": [], "useful": "all"}',
])
def test_a_reply_that_makes_no_sense_leaves_the_first_search(bench, said):
    bench.model.answer = wants(said)
    reply = bench.ask(QUESTION, model="bench").json()
    assert reply["choices"][0]["message"]["content"].startswith("It cost 219 euros") and reply["steps"] == []


def test_words_around_the_reply_and_wrong_numbers_do_no_harm(bench):
    bench.model.answer = wants("Sure!\n```json\n" + wish("the price", "Torrent  1000\ninvoice", useful=[99, 0, -1]) + "\n```")
    assert bench.ask(QUESTION, model="bench").json()["steps"][0]["searches"] == ["Torrent 1000 invoice"]


def test_it_can_be_turned_off_for_a_question_or_altogether(bench, monkeypatch):
    bench.ask(QUESTION, model="bench", guided=False)
    assert len(bench.model.requests) == 1
    bench.ask("### Task: name this chat", model="bench")
    assert len(bench.model.requests) == 2, "a chat title needs no second look"
    monkeypatch.setattr(bench.settings, "GUIDED_SEARCH", False)
    bench.load()
    bench.ask(QUESTION, model="bench")
    assert len(bench.model.requests) == 3
    bench.ask(QUESTION, model="bench", guided=True)
    assert len(bench.model.requests) == 5


def test_a_model_that_only_thinks_still_gets_to_answer(bench):
    """Its reply to the first request is empty, which mustn't end the question."""
    bench.model.answer = lambda body: "<think>Hm.</think>" if "Don't answer yet" in body["messages"][-1]["content"] else "Yes."
    assert bench.ask(QUESTION, model="bench").json()["choices"][0]["message"]["content"].startswith("Yes.")


def test_a_model_server_that_is_down_is_named(bench):
    bench.model.stop()
    reply = bench.ask(QUESTION, model="bench")
    assert reply.status_code == 503 and reply.json()["error"]["code"] == "model_server_down"
