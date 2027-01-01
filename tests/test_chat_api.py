"""The OpenAI-compatible service that chat apps talk to."""

import json
import threading
import time

import pytest

from tests.conftest import finish_reasons, stream_events, stream_text

QUESTION = "how do I set a noise profile for noise reduction"


# ── a single question ────────────────────────────────────────────────────────

def test_a_whole_reply_follows_the_openai_shape(filled):
    reply = filled.ask("what activates a lorebook entry", list_sources=False).json()
    assert reply["object"] == "chat.completion"
    assert reply["choices"][0]["message"] == {
        "role": "assistant", "content": "The answer from the model.",
    }
    assert reply["choices"][0]["finish_reason"] == "stop"


def test_a_streamed_reply_arrives_whole(filled):
    response = filled.ask("what activates a lorebook entry", list_sources=False, stream=True)
    assert response.headers["content-type"].startswith("text/event-stream")
    assert stream_text(response) == "The answer from the model."
    assert finish_reasons(response) == ["stop"]
    assert response.text.rstrip().endswith("data: [DONE]")


def test_the_model_is_given_the_passages_and_the_question(filled):
    filled.ask("what activates a lorebook entry")
    assert "trigger key appears in the chat" in filled.model.last_text
    assert "what activates a lorebook entry" in filled.model.last_text


def test_a_request_without_a_question_is_refused(filled):
    with filled.client() as client:
        response = client.post("/v1/chat/completions", json={
            "model": "risuai_docs", "messages": [{"role": "system", "content": "hi"}],
        })
    assert response.status_code == 400


def test_health(filled):
    with filled.client() as client:
        assert client.get("/health").json()["status"] == "ok"


# ── collections ──────────────────────────────────────────────────────────────

def test_collections_are_offered_as_models(filled):
    with filled.client() as client:
        names = {m["id"] for m in client.get("/v1/models").json()["data"]}
        counts = {c["name"]: c["count"] for c in client.get("/v1/collections").json()["collections"]}
    assert {"risuai_docs", "audacity_manual"} <= names
    assert counts == {"risuai_docs": 2, "audacity_manual": 2}


def test_the_collection_field_picks_the_collection(filled):
    filled.ask(QUESTION, model="anything", collection="audacity_manual")
    assert "silent part" in filled.model.last_text


@pytest.mark.parametrize("stream", [False, True])
def test_the_picked_model_is_the_collection_searched(filled, stream):
    filled.ask(QUESTION, model="audacity_manual", stream=stream)
    assert "silent part" in filled.model.last_text
    assert "lorebook" not in filled.model.last_text.lower()


def test_an_unknown_collection_is_refused_by_name(filled):
    response = filled.ask(QUESTION, model="audacty_manual")
    assert response.status_code == 404
    assert "audacty_manual" in response.text
    assert "audacity_manual" in response.text  # says what does exist


@pytest.mark.parametrize("model", ["", "mistral-small"])
def test_no_pick_means_the_default_collection(filled, model):
    filled.ask("what activates a lorebook entry", model=model)
    assert "trigger key appears in the chat" in filled.model.last_text


def test_a_collection_added_while_running_can_be_picked(filled):
    with filled.client() as client:
        filled.add("obs_notes", {"scenes.md": "# Scenes\n\nA scene collection holds every scene."})
        response = filled.ask("what holds every scene", model="obs_notes", client=client)
    assert response.status_code == 200
    assert "A scene collection" in filled.model.last_text


def test_switching_collections_mid_session(filled):
    with filled.client() as client:
        for model, fact in (("audacity_manual", "silent part"), ("risuai_docs", "trigger key"),
                            ("audacity_manual", "silent part")):
            filled.ask("noise profile or lorebook trigger", model=model, client=client)
            assert fact in filled.model.last_text


# ── conversations and settings ───────────────────────────────────────────────

CONVERSATION = [
    {"role": "system", "content": "ANSWER IN FRENCH"},
    {"role": "user", "content": "how do lorebook entries activate"},
    {"role": "assistant", "content": "They activate on a trigger key."},
    {"role": "user", "content": "and how many can I have?"},
]


def converse(proofcrow, **extra):
    with proofcrow.client() as client:
        response = client.post("/v1/chat/completions", json={
            "model": "risuai_docs", "messages": CONVERSATION, **extra,
        })
    assert response.status_code == 200, response.text


def test_earlier_turns_reach_the_model(filled):
    converse(filled)
    assert "how do lorebook entries activate" in filled.model.last_text
    assert "They activate on a trigger key." in filled.model.last_text


def test_a_follow_up_is_searched_with_its_context(filled):
    filled.ollama.requests.clear()
    converse(filled)
    assert any("lorebook" in text for text in filled.ollama.embedded)


def test_the_apps_system_prompt_reaches_the_model(filled):
    converse(filled)
    assert "ANSWER IN FRENCH" in filled.model.last_text


def test_the_apps_temperature_and_length_are_used(filled):
    converse(filled, temperature=0.9, max_tokens=50)
    assert filled.model.last["temperature"] == 0.9
    assert filled.model.last["max_tokens"] == 50


def test_proofcrows_own_settings_apply_when_the_app_sends_none(filled):
    converse(filled)
    assert filled.model.last["temperature"] == filled.settings.TEMPERATURE
    assert filled.model.last["max_tokens"] == filled.settings.MAX_NEW_TOKENS


def test_a_message_in_several_parts_is_understood(filled):
    response = filled.ask([
        {"type": "text", "text": "what activates a lorebook entry"},
        {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}},
    ])
    assert response.status_code == 200, response.text
    assert "what activates a lorebook entry" in filled.model.last_text


def test_a_changed_subject_is_still_found(filled):
    with filled.client() as client:
        client.post("/v1/chat/completions", json={"model": "audacity_manual", "messages": [
            {"role": "user", "content": "how do I export the project as MP3"},
            {"role": "assistant", "content": "From the File menu."},
            {"role": "user", "content": "how do I get a noise profile"},
        ]})
    assert "silent part" in filled.model.last_text


def test_a_changed_subject_is_not_crowded_out(filled):
    """With the reranker on, and more passages on the old subject than fit."""
    filled.add("manual", {
        **{f"export{n}.md": f"# Exporting {n}\n\nExport the project as an MP3 file from the File menu, way {n}."
           for n in range(12)},
        "noise.md": "# Noise\n\nA noise profile comes from a silent part.",
    })
    turns = [
        {"role": "user", "content": "how do I export the project as an MP3 file from the File menu"},
        {"role": "assistant", "content": "Choose Export."},
        {"role": "user", "content": "which way to export the project as an MP3 file is best"},
        {"role": "assistant", "content": "The first."},
        {"role": "user", "content": "where does a noise profile come from"},
    ]
    with filled.client() as client:
        client.post("/v1/chat/completions", json={"model": "manual", "messages": turns, "top_n": 3})
    assert "silent part" in filled.model.last_text


def test_earlier_questions_leave_the_reranker_room_for_the_passage(filled):
    with filled.client() as client:
        client.post("/v1/chat/completions", json={"model": "risuai_docs", "messages": [
            {"role": "user", "content": "lorebook " * 400},
            {"role": "assistant", "content": "Yes."},
            {"role": "user", "content": "lorebook " * 400},
            {"role": "assistant", "content": "Yes."},
            {"role": "user", "content": "and how many"},
        ]})
    assert max(len(question) for question in filled.reranker.questions) < 500


def test_turns_alternate_as_strict_chat_templates_need(filled):
    with filled.client() as client:
        client.post("/v1/chat/completions", json={"model": "risuai_docs", "messages": [
            {"role": "assistant", "content": "Welcome, ask away."},
            {"role": "user", "content": "hello"},
            {"role": "user", "content": "are you there"},
            {"role": "assistant", "content": "Yes."},
            {"role": "user", "content": "what activates a lorebook entry"},
        ]})
    messages = filled.model.last["messages"]
    assert [m["role"] for m in messages] == ["system", "user", "assistant", "user"]
    assert "Welcome, ask away." in messages[0]["content"]
    assert messages[1]["content"] == "hello\n\nare you there"


def test_a_long_conversation_keeps_the_newest_turns(filled):
    turns = []
    for n in range(200):
        turns += [{"role": "user", "content": f"question {n} " + "word " * 40},
                  {"role": "assistant", "content": f"answer {n} " + "word " * 40}]
    with filled.client() as client:
        client.post("/v1/chat/completions", json={
            "model": "risuai_docs", "messages": [*turns, {"role": "user", "content": "lorebook"}],
        })
    assert "answer 199 " in filled.model.last_text
    assert "question 0 " not in filled.model.last_text
    history = filled.model.last["messages"][1:-1]
    assert sum(len(m["content"]) for m in history) <= filled.settings.HISTORY_MAX_TOKENS * 3


def test_other_settings_are_passed_on_and_unknown_ones_are_not(filled):
    filled.ask("lorebook", top_p=0.8, stop=["END"], max_completion_tokens=64, chat_id="abc")
    assert filled.model.last["top_p"] == 0.8
    assert filled.model.last["stop"] == ["END"]
    assert filled.model.last["max_tokens"] == 64
    assert "chat_id" not in filled.model.last


def test_a_picture_alone_is_refused_in_plain_words(filled):
    response = filled.ask([{"type": "image_url", "image_url": {"url": "data:,"}}])
    assert response.status_code == 400
    assert "text only" in response.text


def test_a_picture_alone_does_not_repeat_the_last_question(filled):
    with filled.client() as client:
        response = client.post("/v1/chat/completions", json={"model": "risuai_docs", "messages": [
            {"role": "user", "content": "what activates a lorebook entry"},
            {"role": "assistant", "content": "A trigger key."},
            {"role": "user", "content": [{"type": "image_url", "image_url": {"url": "data:,"}}]},
        ]})
    assert response.status_code == 400
    assert "text only" in response.text
    assert filled.model.requests == []


# ── when something fails ─────────────────────────────────────────────────────

def test_proofcrow_starts_with_no_collections(proofcrow):
    with proofcrow.client() as client:
        assert client.get("/health").status_code == 200
        assert client.get("/v1/models").status_code == 200


def test_a_question_to_an_empty_proofcrow_says_what_to_do(proofcrow):
    response = proofcrow.ask("hello")
    assert "proofcrow add FOLDER" in response.text


@pytest.mark.parametrize("stream", [False, True])
def test_a_stopped_model_server_is_named(filled, stream):
    filled.model.stop()
    response = filled.ask("what activates a lorebook entry", stream=stream)
    assert response.status_code in (502, 503)
    assert "model server" in response.text.lower()


@pytest.mark.parametrize("stream", [False, True])
def test_an_error_from_the_model_server_is_passed_on(filled, stream):
    filled.model.mode = "error"
    response = filled.ask("what activates a lorebook entry", stream=stream)
    assert response.status_code == 502
    assert "model failed to load" in response.text


@pytest.mark.parametrize("mode", ["dies", "error-chunk"])
def test_an_answer_cut_short_is_not_marked_complete(filled, mode):
    filled.model.mode = mode
    response = filled.ask("what activates a lorebook entry", stream=True)
    assert stream_text(response).startswith("The answer")
    assert "stop" not in finish_reasons(response)
    assert any("error" in event for event in stream_events(response))


def test_a_stopped_embedder_is_named(filled):
    with filled.client() as client:
        filled.ollama.stop()
        response = filled.ask("what activates a lorebook entry", client=client)
    assert response.status_code in (502, 503)
    assert "ollama" in response.text.lower()


def test_a_slow_answer_does_not_freeze_proofcrow(filled):
    filled.model.delay = 2.0
    with filled.client() as client:
        slow = threading.Thread(target=filled.ask, args=("lorebook",), kwargs={"client": client})
        slow.start()
        time.sleep(0.5)
        began = time.monotonic()
        client.get("/health")
        waited = time.monotonic() - began
        slow.join()
    assert waited < 0.5


# ── sources ──────────────────────────────────────────────────────────────────

def test_a_whole_reply_lists_its_sources(filled):
    reply = filled.ask("what activates a lorebook entry").json()
    first = reply["sources"][0]
    assert first["title"] == "lorebook title"
    assert first["url"] == "https://example.test/risuai_docs/lorebook"


def test_a_streamed_reply_lists_its_sources(filled):
    events = stream_events(filled.ask("what activates a lorebook entry", stream=True))
    sources = [s for event in events for s in event.get("sources", [])]
    assert "https://example.test/risuai_docs/lorebook" in [s["url"] for s in sources]


@pytest.mark.parametrize("stream", [False, True])
def test_any_chat_app_shows_the_sources(filled, stream):
    """Apps that know nothing of Proofcrow only show the text, so it holds the links."""
    response = filled.ask("what activates a lorebook entry", stream=stream)
    text = stream_text(response) if stream else response.json()["choices"][0]["message"]["content"]
    assert "https://example.test/risuai_docs/lorebook" in text


# ── who may call Proofcrow ───────────────────────────────────────────────────────

def test_proofcrow_listens_only_on_this_computer(proofcrow):
    assert proofcrow.settings.API_HOST in ("127.0.0.1", "localhost")


def test_another_website_cannot_read_from_proofcrow(filled):
    with filled.client() as client:
        response = client.get("/v1/collections", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in response.headers


@pytest.mark.parametrize("corpus", [
    "../outside",
    "{absolute}",
    "kwaroran_RisuAI/../../outside",  # names with "risuai" in them reach the default collection
])
def test_ingest_stays_inside_the_source_folder(filled, corpus):
    (filled.raw / "kwaroran_RisuAI").mkdir()
    outside = filled.data / "outside"
    outside.mkdir()
    (outside / "private.md").write_text("# Private\n\nthe hidden diary", encoding="utf-8")
    with filled.client() as client:
        response = client.post("/v1/ingest", json={"corpus": corpus.format(absolute=outside)})
        filled.ask("the hidden diary", client=client)
    assert "the hidden diary" not in filled.model.last_text.split("QUESTION")[0]
    assert 400 <= response.status_code < 500


# ── ingest through the service ───────────────────────────────────────────────

def test_ingest_through_the_service(filled):
    filled.write("obs-notes", "a.md", "# Scenes\n\nA scene holds sources.")
    with filled.client() as client:
        reply = client.post("/v1/ingest", json={"corpus": "obs-notes"}).json()
    assert reply == {"collection": "obs_notes", "vectors": 1, "status": "ok"}


def test_ingest_of_a_missing_folder_is_refused(filled):
    with filled.client() as client:
        assert client.post("/v1/ingest", json={"corpus": "nope"}).status_code == 404
        assert client.post("/v1/ingest", json={}).status_code == 400


# ── the small print of the OpenAI form ─────────────────────────────────────────

def test_the_pieces_of_a_stream_belong_together(filled):
    """Programs put pieces together by their id, take the role from the first one, and can ask what it all took."""
    reply = filled.client().post("/v1/chat/completions", json={
        "model": "risuai_docs", "messages": [{"role": "user", "content": "lorebook"}], "stream": True, "stream_options": {"include_usage": True},
    })
    pieces = [json.loads(line[6:]) for line in reply.text.splitlines() if line.startswith("data: {")]
    assert len({piece["id"] for piece in pieces}) == 1 and pieces[0]["choices"][0]["delta"]["role"] == "assistant"
    assert not any("role" in piece["choices"][0]["delta"] for piece in pieces[1:-1])
    assert pieces[-1]["choices"] == [] and pieces[-1]["usage"] == {"prompt_tokens": 11, "completion_tokens": 7, "total_tokens": 18}
    assert [request["body"].get("stream_options") for request in filled.model.requests if not request["body"]["stream"]].count(None) == len(filled.model.requests) - 1


def test_one_model_can_be_looked_up(filled):
    client = filled.client()
    assert client.get("/v1/models/risuai_docs").json()["id"] == "risuai_docs"
    assert "There is no collection named 'nothing'" in client.get("/v1/models/nothing").json()["error"]["message"]


def test_an_address_that_is_not_there_says_so(filled):
    client = filled.client()
    assert "nothing at POST /v1/embeddings" in client.post("/v1/embeddings", json={}).json()["error"]["message"]
    assert "nothing at GET /v1/search" in client.get("/v1/search").json()["error"]["message"]
