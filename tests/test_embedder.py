"""Which words go around a text, and which servers can turn it into vectors."""

import json

import pytest

from tests.fakes import _Server, embed


class FakeOpenAI(_Server):
    """An embedding server that speaks the OpenAI language, and sends its vectors in any order."""
    status, reply = 200, None

    def handle(self, request, body) -> None:
        made = [{"index": n, "embedding": embed(text)} for n, text in enumerate(body["input"])]
        self.send_json(request, self.reply or {"data": made[::-1]}, self.status)


@pytest.fixture
def server(proofcrow, monkeypatch):
    server = FakeOpenAI()
    monkeypatch.setattr(proofcrow.settings, "EMBED_SERVER_URL", server.url + "/v1/")
    monkeypatch.setattr(proofcrow.settings, "EMBED_API_KEY", "secret")
    monkeypatch.setattr(proofcrow.settings, "EMBED_MODEL", "embeddinggemma-2")
    proofcrow.load()
    yield server
    server.stop()


def test_another_server_and_model_work_from_start_to_end(proofcrow, server):
    proofcrow.add("notes", {"a.md": "# Fuse\n\nThe fuse is 6.3 A", "b.md": "# Lamp\n\nThe lamp is red"})
    assert "6.3 A" in proofcrow.retriever.HybridRetriever("notes").retrieve("which fuse")[0].text
    asked = [text for request in server.requests for text in request["body"]["input"]]
    assert asked[0].startswith("title: none | text: a title")
    assert asked[-1] == "task: search result | query: which fuse"
    assert {request["path"] for request in server.requests} == {"/v1/embeddings"}
    assert server.requests[0]["headers"]["Authorization"] == "Bearer secret"
    assert proofcrow.ollama.requests == []
    assert proofcrow.api.embedder.check() is None


@pytest.mark.parametrize("status, reply, words", [
    (404, {"error": {"message": "no such model"}}, "doesn't have the model"),
    (401, {"error": "no"}, "PROOFCROW_EMBED_KEY"),
    (500, {"error": {"message": "input is too large"}}, "input is too large"),
    (200, {"hello": "there"}, "isn't a list of vectors"),
    (200, {"data": []}, "0 vectors for 1 texts"),
])
def test_what_goes_wrong_there_is_explained(proofcrow, server, status, reply, words):
    server.status, server.reply = status, reply
    assert words in proofcrow.api.embedder.check()


def test_a_server_that_is_off_is_named(proofcrow, server):
    server.stop()
    assert "EMBED_SERVER_URL" in proofcrow.api.embedder.check()


@pytest.mark.parametrize("name, question, text", [
    ("qwen3-embedding:0.6b", "Query:X", "X"), ("Qwen/Qwen3-Embedding-4B", "Query:X", "X"),
    ("microsoft/harrier-oss-v1-0.6b", "Query: X", "X"),
    ("nomic-embed-text:latest", "search_query: X", "search_document: X"),
    ("intfloat/multilingual-e5-small", "query: X", "passage: X"), ("bge-m3", "X", "X"),
    ("lightonai/DenseOn", "query: X", "document: X"),
    ("BAAI/bge-small-en-v1.5", "Represent this sentence for searching relevant passages: X", "X"),
    ("snowflake-arctic-embed2", "query: X", "X"), ("somebody/their-own", "X", "X"),
])
def test_known_models_get_the_words_they_were_trained_with(name, question, text):
    from app.embedder import formats_for

    ask, tell = formats_for(name)
    assert ask.replace("{text}", "X").endswith(question) and tell.replace("{text}", "X") == text


def test_the_words_can_be_set_by_hand(proofcrow, monkeypatch):
    proofcrow.add("notes", {"a.md": "# A\n\nalpha"})
    monkeypatch.setattr(proofcrow.settings, "EMBED_QUESTION_FORMAT", "ask: {text}")
    monkeypatch.setattr(proofcrow.settings, "EMBED_TEXT_FORMAT", "tell: {text}")
    proofcrow.load()
    proofcrow.ollama.requests.clear()
    proofcrow.add("notes", {"a.md": "# A\n\nalpha"})
    assert json.dumps(proofcrow.ollama.embedded).count("tell: ") == 1, "another format makes other vectors"
    proofcrow.retriever.HybridRetriever("notes").retrieve("{text} in braces")
    assert proofcrow.ollama.embedded[-1] == "ask: {text} in braces"
