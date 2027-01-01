"""Finding passages: blending, ranking, and staying true to what was ingested."""

import pytest

from app import ordering



def search(proofcrow, collection, question, **options):
    return proofcrow.retriever.HybridRetriever(collection).retrieve(question, **options)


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


def test_the_shortlist_favours_passages_found_both_ways():
    listed = ordering.shortlist([[("a", 0.9), ("b", 0.8), ("c", 0.7)], [("c", 12.0), ("d", 3.0)]], 10)
    assert listed[0] == "c" and set(listed) == {"a", "b", "c", "d"}
    assert ordering.shortlist([[("a", 0.9), ("b", 0.8)]], 1) == ["a"]


def test_all_three_judges_decide_the_order():
    searches = [([("a", 0.9), ("b", 0.5)], [("b", 10.0), ("c", 5.0)])]
    weights = ordering.Weights(2, 1)
    alone = ordering.fits("abc", searches, None, weights)
    assert alone["a"] > alone["b"] > alone["c"]
    close = ordering.fits("ab", searches, {"a": 0.5, "b": 0.55}, weights)
    assert close["a"] > close["b"], "where the reranker hesitates, the search decides"
    clear = ordering.fits("ab", searches, {"a": 0.05, "b": 0.95}, weights)
    assert clear["b"] > clear["a"], "where it is sure, it wins"
    assert all(0 < fit < 1 for fit in [*alone.values(), *close.values(), *clear.values()])


def test_the_better_form_of_a_question_counts():
    follow_up = [([("a", 0.9), ("b", 0.5)], []), ([("b", 0.8), ("a", 0.2)], [("b", 4.0)])]
    assert ordering.fits("ab", follow_up, None, ordering.Weights(2, 1))["b"] > ordering.fits("ab", follow_up[:1], None, ordering.Weights(2, 1))["b"]


@pytest.mark.parametrize("finds", [[], [("a", 0.0)], [("a", 1.0), ("b", 1.0)]])
def test_strange_finds_have_an_order_too(finds):
    assert all(0 < fit < 1 for fit in ordering.fits("ab", [(finds, finds)], None, ordering.Weights(2, 1)).values())


def test_a_rebuild_of_the_same_size_serves_the_new_text(proofcrow):
    proofcrow.add("notes", {"a.md": "# Voltage\n\nThe old setting was 1.35 volts."})
    search(proofcrow, "notes", "voltage setting")
    proofcrow.add("notes", {"a.md": "# Voltage\n\nThe new setting is 1.40 volts."}, reset=True)
    texts = [hit.text for hit in search(proofcrow, "notes", "voltage setting")]
    assert any("1.40" in text for text in texts)
    assert not any("1.35" in text for text in texts)


def test_no_blank_passages_after_a_rebuild(proofcrow):
    proofcrow.add("notes", {"a.md": "# Voltage\n\nThe old setting was 1.35 volts."})
    search(proofcrow, "notes", "voltage setting")
    proofcrow.add("notes", {"a.md": "# Voltage\n\nThe new setting is 1.40 volts."}, reset=True)
    assert all(hit.text.strip() for hit in search(proofcrow, "notes", "voltage setting"))


def test_the_reranker_can_read_a_whole_passage(proofcrow):
    assert proofcrow.settings.CHUNK_SIZE <= proofcrow.settings.RERANKER_MAX_LENGTH


@pytest.mark.parametrize("question", ["lorebook?", "(lorebook)", "lorebook, please"])
def test_punctuation_does_not_hide_a_keyword(proofcrow, question):
    proofcrow.add("notes", {
        "a.md": "# One\n\nThe lorebook holds entries",
        "b.md": "# Two\n\nThe regex script rewrites text",
        "c.md": "# Three\n\nThe theme sets colours",
    })
    found = proofcrow.store.Collection("notes", proofcrow.settings.EMBED_MODEL).by_words(question, 5)
    assert [passage.file for passage in found] == ["a.md"]


def test_questions_are_embedded_as_questions(filled):
    """EmbeddingGemma expects other words in front of a question than in front of a document."""
    filled.ollama.requests.clear()
    search(filled, "risuai_docs", "how do lorebooks work")
    asked = filled.ollama.embedded[-1]
    assert asked == "task: search result | query: how do lorebooks work"
