"""The reranker on a server, and no reranker at all."""

import pytest

from tests.fakes import _Server, words


class FakeRerankServer(_Server):
    """Scores a passage by the question's words in it, best first, as these servers do."""
    status, reply, bare_numbers = 200, None, False

    def handle(self, request, body) -> None:
        asked = set(words(body["query"]))
        results = [
            {"index": n, "relevance_score": len(asked & set(words(text))) / len(asked) * (9 if self.bare_numbers else 1)}
            for n, text in enumerate(body["documents"])
        ]
        results.sort(key=lambda item: -item["relevance_score"])
        self.send_json(request, self.reply or {"results": results}, self.status)


FILES = {"a.md": "# Fuse\n\nThe fuse of the amplifier is 6.3 A", "b.md": "# Lamp\n\nThe lamp of the amplifier is red"}


@pytest.fixture
def server(proofcrow, monkeypatch):
    server = FakeRerankServer()
    proofcrow.add("notes", FILES)
    monkeypatch.setattr(proofcrow.settings, "RERANKER_SERVER_URL", server.url + "/v1")
    monkeypatch.setattr(proofcrow.settings, "RERANKER_API_KEY", "secret")
    proofcrow.load()
    yield server
    server.stop()


@pytest.mark.parametrize("bare_numbers", [False, True])
def test_a_reranker_on_a_server_sorts_the_passages(proofcrow, server, bare_numbers):
    server.bare_numbers = bare_numbers
    found = proofcrow.retriever.HybridRetriever("notes").retrieve("which fuse", earlier="the amplifier lamp")
    assert "6.3 A" in found[0].text or "red" in found[0].text
    assert all(0 <= passage.score <= 1 for passage in found)
    assert found[0].score >= found[1].score
    assert [request["body"]["query"] for request in server.requests] == ["which fuse", "the amplifier lamp\nwhich fuse"]
    assert server.requests[0]["path"] == "/v1/rerank"
    assert server.requests[0]["headers"]["Authorization"] == "Bearer secret"
    assert proofcrow.reranker.seen == []


@pytest.mark.parametrize("status, reply", [
    (500, {"error": "no model"}), (200, {"hello": 1}), (200, {"results": [{"index": 0, "relevance_score": 1}]}),
])
def test_what_goes_wrong_there_is_explained(proofcrow, server, status, reply):
    server.status, server.reply = status, reply
    answer = proofcrow.ask("which fuse", model="notes")
    assert answer.status_code == 502 and "reranker" in answer.json()["error"]["message"].lower()


def test_a_server_that_is_off_is_named(proofcrow, server):
    server.stop()
    answer = proofcrow.ask("which fuse", model="notes")
    assert answer.status_code == 503 and "RERANKER_SERVER_URL" in answer.json()["error"]["message"]


def test_proofcrow_works_without_a_reranker(proofcrow, monkeypatch):
    proofcrow.add("notes", FILES)
    monkeypatch.setattr(proofcrow.settings, "RERANKER_MODEL", "")
    proofcrow.load()
    assert "6.3 A" in proofcrow.retriever.HybridRetriever("notes").retrieve("which fuse")[0].text
    assert proofcrow.reranker.seen == []


def test_the_reranker_itself_loads_in_full_precision_and_within_its_length(proofcrow, monkeypatch, tmp_path):
    """On a processor. A real one, only very small, and stored in half precision as many are."""
    pytest.importorskip("torch", reason="PyTorch isn't here. The workflow with the real servers runs this too")
    from transformers import BertConfig, BertForSequenceClassification, BertTokenizer

    from app import reranker

    (tmp_path / "vocab.txt").write_text("\n".join(["[PAD]", "[UNK]", "[CLS]", "[SEP]", "[MASK]", *"abcdefgh"]), "utf-8")
    shape = BertConfig(vocab_size=13, hidden_size=8, num_hidden_layers=1, num_attention_heads=1, intermediate_size=8,
                       max_position_embeddings=64, num_labels=1)
    BertForSequenceClassification(shape).half().save_pretrained(tmp_path / "model")
    BertTokenizer(str(tmp_path / "vocab.txt"), model_max_length=64).save_pretrained(tmp_path / "model")
    monkeypatch.setattr(reranker, "RERANKER_DEVICE", "cpu")
    model = proofcrow.load_reranker(str(tmp_path / "model"))
    assert str(next(model.model.parameters()).dtype) == "torch.float32"
    assert model.max_seq_length == 64 < reranker.RERANKER_MAX_LENGTH
    assert len(model.predict([("a b", "c " * 900)])) == 1
