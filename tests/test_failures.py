"""What people see when a part Proofcrow depends on is missing, slow or wrong."""

import logging
import random
import sys
import threading
import time
from types import SimpleNamespace

import httpx
import pytest
import uvicorn

from tests.conftest import finish_reasons, stream_events, stream_text


def message(response) -> str:
    """The text a chat app would show, from where OpenAI's own clients read it."""
    return response.json()["error"]["message"]


@pytest.mark.parametrize("stream", [False, True])
def test_a_slow_model_server_is_named(filled, monkeypatch, stream):
    monkeypatch.setattr(sys.modules["app.model_server"], "MODEL_TIMEOUT", 0.3)
    filled.model.delay = 1.5
    response = filled.ask("lorebook", stream=stream)
    assert response.status_code == 504
    assert "longer than 0.3 seconds" in message(response)


@pytest.mark.parametrize("stream", [False, True])
def test_an_address_that_never_responds_is_not_called_slow(filled, monkeypatch, stream):
    """A firewall that drops the call, or an address that has changed."""

    def no_reply(request):
        raise httpx.ConnectTimeout("timed out", request=request)

    monkeypatch.setattr(
        sys.modules["app.model_server"], "_client",
        lambda server: httpx.Client(transport=httpx.MockTransport(no_reply)),
    )
    response = filled.ask("lorebook", stream=stream)
    assert response.status_code == 503
    assert "isn't answering" in message(response)


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("reason, advice", [("stop", "Try again"), ("length", "length limit")])
def test_an_answer_with_no_words_is_reported(filled, stream, reason, advice):
    filled.model.answer = ""
    filled.model.finish_reason = reason
    response = filled.ask("lorebook", stream=stream)
    assert response.status_code == 502
    assert advice in message(response)


def test_a_rejected_key_is_explained(filled):
    filled.model.mode = "key"
    assert "PROOFCROW_ANSWER_KEY" in message(filled.ask("lorebook"))


def test_a_reply_that_makes_no_sense_is_not_an_answer(filled):
    filled.model.mode = "nonsense"
    response = filled.ask("lorebook")
    assert response.status_code == 502
    assert "can't read" in message(response)


def test_a_missing_embedding_model_says_how_to_get_it(filled):
    filled.ollama.models = ()
    response = filled.ask("lorebook")
    assert response.status_code == 503
    assert "ollama pull embeddinggemma-2:270m" in message(response)


def test_an_answer_stopped_by_the_length_limit_says_so(filled):
    filled.model.finish_reason = "length"
    whole = filled.ask("lorebook").json()
    assert whole["choices"][0]["finish_reason"] == "length"
    assert whole["usage"] == {"prompt_tokens": 11, "completion_tokens": 7, "total_tokens": 18}
    assert finish_reasons(filled.ask("lorebook", stream=True)) == ["length"]


def test_the_error_inside_a_stream_keeps_the_reason(filled):
    filled.model.mode = "error-chunk"
    events = stream_events(filled.ask("lorebook", stream=True))
    assert "out of memory" in events[-1]["error"]["message"]


@pytest.mark.parametrize("body, wrong", [
    ({"model": "risuai_docs"}, "messages"),
    ({"model": "risuai_docs", "messages": [{"role": "user", "content": "x"}], "top_n": 0}, "top_n"),
])
def test_an_unreadable_request_names_the_field(filled, body, wrong):
    with filled.client() as client:
        response = client.post("/v1/chat/completions", json=body)
    assert response.status_code == 400
    assert wrong in message(response)


def test_a_surprise_inside_proofcrow_is_still_reported(filled, monkeypatch):
    from fastapi.testclient import TestClient

    def broken(*args, **kwargs):
        raise ZeroDivisionError

    monkeypatch.setattr(filled.api.QueryEngine, "query_with_sources", broken)
    response = filled.ask("lorebook", client=TestClient(filled.api.app, base_url="http://localhost:8765", raise_server_exceptions=False))
    assert response.status_code == 500
    assert "ZeroDivisionError" in message(response)


def test_a_changed_embedder_is_refused_with_the_way_out(filled, monkeypatch):
    """Its vectors can't be compared with the ones in the index."""
    monkeypatch.setattr(filled.settings, "EMBED_MODEL", "bge-m3")
    filled.ollama.models = ("bge-m3",)
    filled.load()
    with filled.client() as client:
        response = filled.ask("lorebook", client=client)
        assert response.status_code == 409
        assert "embeddinggemma-2:270m" in message(response) and "bge-m3" in message(response)
        assert "proofcrow ingest" in message(response)
        assert "read with the embedder" in str(client.get("/health", params={"deep": True}).json()["problems"])
    for folder in ("risuai_docs", "audacity_manual"):
        filled.ingest.ingest_corpus(filled.raw / folder, folder)
    assert filled.ask("lorebook").status_code == 200
    assert len(filled.store._tables()) == 1, "the vectors of the old embedder are still there"


def test_collections_from_an_older_proofcrow_are_named(proofcrow, caplog):
    import sqlite3

    (proofcrow.data / "chroma").mkdir()
    old = sqlite3.connect(proofcrow.data / "chroma" / "chroma.sqlite3")
    old.executescript("CREATE TABLE collections (name TEXT); INSERT INTO collections VALUES ('risuai_docs');")
    old.close()
    with caplog.at_level(logging.WARNING, logger="proofcrow"), proofcrow.client():
        pass
    assert "risuai_docs" in caplog.text and "again" in caplog.text


def test_an_empty_proofcrow_offers_no_models(proofcrow, caplog):
    with caplog.at_level(logging.WARNING, logger="proofcrow"), proofcrow.client() as client:
        assert client.get("/v1/models").json()["data"] == []
    assert "no collections yet" in caplog.text


# ── health ───────────────────────────────────────────────────────────────────

def test_a_deep_health_check_when_all_is_well(filled):
    with filled.client() as client:
        assert client.get("/health", params={"deep": True}).json()["status"] == "ok"


def test_a_deep_health_check_lists_every_problem(proofcrow):
    proofcrow.ollama.stop()
    proofcrow.model.stop()
    with proofcrow.client() as client:
        report = client.get("/health", params={"deep": True}).json()
    assert report["status"] == "degraded"
    listed = " ".join(report["problems"])
    assert "Ollama" in listed and "model server" in listed and "no collections yet" in listed


# ── several people at once ───────────────────────────────────────────────────

def test_proofcrow_answers_while_an_ingest_runs(filled, monkeypatch):
    ingest = sys.modules["app.ingest"]
    started, finish = threading.Event(), threading.Event()

    def slow_ingest(*args):
        started.set()
        finish.wait(10)
        return 1

    monkeypatch.setattr(ingest, "_ingest", slow_ingest)
    (filled.raw / "notes").mkdir()
    with filled.client() as client:
        job = threading.Thread(target=client.post, args=("/v1/ingest",), kwargs={"json": {"corpus": "notes"}})
        job.start()
        assert started.wait(5)
        try:
            assert filled.ask("lorebook", client=client).status_code == 200
            second = client.post("/v1/ingest", json={"corpus": "notes"})
            assert second.status_code == 409
            assert "still running" in message(second)
        finally:
            finish.set()
            job.join()


def test_many_ask_while_documents_come_change_and_go(proofcrow):
    """Whoever asks gets an answer, or hears that the collection isn't there. Tried for 40 seconds too."""
    for name in ("notes", "kitchen"):
        proofcrow.add(name, {f"{n}.md": f"# Pump {n}\n\nPump {n} opens at {n + 20} degrees." for n in range(6)})
    proofcrow.model.answer = "At 25 degrees [1]."
    until, bad, answered = time.monotonic() + 3, [], []

    def keep(reply, missing=(200,)):
        answered.append(reply.status_code)
        if reply.status_code not in missing or '"error"' in reply.text and reply.status_code == 200:
            bad.append((reply.request.url.path, reply.status_code, reply.text[:300]))

    with proofcrow.client() as client:
        def ask(number):
            chance = random.Random(number)
            while time.monotonic() < until:
                name = chance.choice(["notes", "kitchen", "all", "lamps"])
                fine = (200, 404) if name == "lamps" else (200,)
                keep(proofcrow.ask(f"pump {chance.randrange(6)}?", model=name, client=client, stream=chance.random() < 0.5), fine)
                keep(client.post("/v1/search", json={"query": "degrees", "collection": name}), fine)

        def change():
            for n in range(1000):
                if time.monotonic() > until:
                    return
                proofcrow.write("notes", f"{n % 8}.md", f"# Pump\n\nThe pump now opens at {n} degrees.")
                keep(client.post("/v1/ingest", json={"corpus": "notes"}))
                proofcrow.write("lamps", "lamp.md", f"# Lamp\n\nThe lamp is at {n} degrees.")
                keep(client.post("/v1/ingest", json={"corpus": "lamps"}))
                keep(client.delete("/v1/collections/lamps"))
                keep(client.post("/v1/ingest", json={"corpus": "kitchen", "reset": True}))

        jobs = [threading.Thread(target=ask, args=(n,)) for n in range(6)] + [threading.Thread(target=change)]
        for job in jobs:
            job.start()
        for job in jobs:
            job.join()
    assert not bad and len(answered) > 10


def test_closing_the_chat_stops_the_model(filled):
    """Pressing Stop has to free the graphics card, so this uses a real server."""
    filled.model.answer = "word " * 400
    filled.model.piece_delay = 0.02
    server = uvicorn.Server(uvicorn.Config(filled.api.app, port=0, log_level="error"))
    running = threading.Thread(target=server.run)
    running.start()
    try:
        while not server.started:
            time.sleep(0.02)
        port = server.servers[0].sockets[0].getsockname()[1]
        body = {"model": "risuai_docs", "stream": True, "messages": [{"role": "user", "content": "lorebook"}]}
        with httpx.stream("POST", f"http://127.0.0.1:{port}/v1/chat/completions", json=body) as reply:
            next(reply.iter_lines())
        assert filled.model.abandoned.wait(5)
    finally:
        server.should_exit = True
        running.join()


# ── the reranker ─────────────────────────────────────────────────────────────

@pytest.mark.parametrize("cards, wanted, used", [
    (2, "cuda:1", "cuda:1"),
    (1, "cuda:1", "cuda:0"),
    (1, "cuda", "cuda:0"),
    (3, "cuda:7", "cuda:2"),
    (3, "", "cuda:2"),
    (0, "cuda:0", "cpu"),
    (0, "cpu", "cpu"),
    (2, "cpu", "cpu"),
])
def test_a_missing_graphics_card_moves_the_reranker_to_the_next_best(proofcrow, monkeypatch, cards, wanted, used):
    """The card with the most free memory, and the processor when there is no card."""
    cuda = SimpleNamespace(
        is_available=lambda: cards > 0, device_count=lambda: cards, mem_get_info=lambda card: (card * 1000 + 1, 9999),
    )
    monkeypatch.setitem(sys.modules, "torch", SimpleNamespace(cuda=cuda))
    assert sys.modules["app.reranker"].cards.pick(wanted, "The reranker", "RERANKER_DEVICE") == used


def test_nothing_is_lost_from_a_long_stream(filled):
    filled.model.answer = " ".join(f"word{n}" for n in range(500))
    assert stream_text(filled.ask("lorebook", stream=True, list_sources=False)) == filled.model.answer
