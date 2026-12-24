"""Finding passages: blending, ranking, and staying true to what was ingested."""

import pytest

from tests.faults import fault


def search(raven, collection, question, **options):
    return raven.retriever.HybridRetriever(collection).retrieve(question, **options)


def test_the_best_match_comes_first(filled):
    hits = search(filled, "audacity_manual", "noise profile for noise reduction")
    assert "silent part" in hits[0].text


def test_works_without_the_reranker(filled):
    hits = search(filled, "audacity_manual", "export the project as MP3", rerank=False)
    assert "MP3" in hits[0].text
    assert filled.reranker.seen == []


def test_returns_no_more_than_asked(filled):
    assert len(search(filled, "audacity_manual", "audacity", top_n_rerank=1)) == 1


def test_passages_carry_their_title_and_link(filled):
    hit = search(filled, "risuai_docs", "lorebook trigger key")[0]
    assert hit.details["title"] == "lorebook title"
    assert hit.details["url"] == "https://example.test/risuai_docs/lorebook"


def test_rank_fusion_favours_passages_found_both_ways(raven):
    fused = raven.retriever._reciprocal_rank_fusion(["a", "b", "c"], ["c", "d"])
    assert fused[0][0] == "c"
    assert {name for name, _ in fused} == {"a", "b", "c", "d"}


def test_a_rebuild_of_the_same_size_serves_the_new_text(raven):
    raven.add("notes", {"a.md": "# Voltage\n\nThe old setting was 1.35 volts."})
    search(raven, "notes", "voltage setting")
    raven.add("notes", {"a.md": "# Voltage\n\nThe new setting is 1.40 volts."}, reset=True)
    texts = [hit.text for hit in search(raven, "notes", "voltage setting")]
    assert any("1.40" in text for text in texts)
    assert not any("1.35" in text for text in texts)


def test_no_blank_passages_after_a_rebuild(raven):
    raven.add("notes", {"a.md": "# Voltage\n\nThe old setting was 1.35 volts."})
    search(raven, "notes", "voltage setting")
    raven.add("notes", {"a.md": "# Voltage\n\nThe new setting is 1.40 volts."}, reset=True)
    assert all(hit.text.strip() for hit in search(raven, "notes", "voltage setting"))


@fault(11, "feat/passages-with-context")
def test_the_reranker_can_read_a_whole_passage(raven):
    assert raven.settings.CHUNK_SIZE <= raven.settings.RERANKER_MAX_LENGTH


@pytest.mark.parametrize("question", ["lorebook?", "(lorebook)", "lorebook, please"])
def test_punctuation_does_not_hide_a_keyword(raven, question):
    raven.add("notes", {
        "a.md": "# One\n\nThe lorebook holds entries",
        "b.md": "# Two\n\nThe regex script rewrites text",
        "c.md": "# Three\n\nThe theme sets colours",
    })
    found = raven.store.Collection("notes", raven.settings.EMBED_MODEL).by_words(question, 5)
    assert [passage.file for passage in found] == ["a.md"]


@fault(13, "feat/embedder-choice")
def test_questions_are_embedded_as_questions(filled):
    """Qwen3 embedders expect an instruction in front of a question, not a document."""
    filled.ollama.requests.clear()
    search(filled, "risuai_docs", "how do lorebooks work")
    assert filled.ollama.embedded[-1] != "how do lorebooks work"
