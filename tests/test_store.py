"""Searching what is stored, directly."""

import random

import numpy as np
import pytest

from tests.fakes import EMBED_SIZE, embed


def fill(raven, folder, collection, texts):
    store = raven.store
    store.replace_folder(folder, raven.settings.EMBED_MODEL, [], iter([
        (store.Passage(f"{folder}{n}", folder, f"{n}.md", "v1", 0, text), np.float32(embed(text)).tobytes())
        for n, text in enumerate(texts)
    ]))
    store.add_to_collection(collection, folder)


def open_(raven, name):
    return raven.store.Collection(name, raven.settings.EMBED_MODEL)


def test_all_searches_every_collection(raven):
    fill(raven, "synths", "gear", ["the filter cutoff knob"])
    fill(raven, "it's a boiler", "work", ["the filter needs cleaning"])
    assert {p.source for p in open_(raven, "all").by_words("filter", 5)} == {"synths", "it's a boiler"}
    assert {p.source for p in open_(raven, "all").by_meaning(embed("filter"), 5)} == {"synths", "it's a boiler"}
    assert {p.source for p in open_(raven, "work").by_words("filter", 5)} == {"it's a boiler"}
    assert {p.source for p in open_(raven, "work").by_meaning(embed("filter"), 5)} == {"it's a boiler"}


@pytest.mark.parametrize("words, text", [
    ("E99?", "Error E99 means the pump is blocked"), ("lz-611", "The Halden LZ-611 weighs 9 kg"),
    ("Kühlschrank", "Der Kühlschrank läuft nicht"), ("マニュアル", "日本語のマニュアルです"),
    ("напряжение", "Проверьте напряжение питания"), ("COMMAND_RATE", "command_rate 1T"), ("pump", "running the pumps"),
])
def test_words_are_found_in_any_script(raven, words, text):
    fill(raven, "notes", "notes", ["nothing of the kind", text])
    assert [p.text for p in open_(raven, "notes").by_words(words, 5)] == [text]


@pytest.mark.parametrize("words", ["", "?!", '"', "AND OR NOT", "a:b^2 ~* (", "it's"])
def test_odd_questions_do_no_harm(raven, words):
    fill(raven, "notes", "notes", ["some text"])
    assert open_(raven, "notes").by_words(words, 5) == []


@pytest.mark.parametrize("words", ['"oil filter"', '"filter"', '"oil" and "filter"', '"filter', "'filter'", "\u201coil filter\u201d"])
def test_words_in_quotation_marks_are_found_as_well(raven, words):
    raven.add("notes", {"a.md": "Change the oil filter every autumn."})
    assert len(open_(raven, "notes").by_words(words, 5)) == 1


def test_an_open_collection_does_not_change_while_a_question_is_answered(raven):
    fill(raven, "notes", "notes", ["the old text"])
    before = open_(raven, "notes")
    fill(raven, "notes", "notes", ["the new words"])
    raven.store.tidy()
    assert [p.text for p in before.by_words("text", 5)] == ["the old text"]
    assert [p.text for p in open_(raven, "notes").everything()] == ["the new words"]


def test_a_large_collection_is_indexed_and_still_finds_the_right_ones(raven, monkeypatch):
    monkeypatch.setattr(raven.store, "INDEX_FROM", 3000)
    chance = random.Random(1)
    vocabulary = [f"word{n}" for n in range(300)]
    texts = [" ".join(chance.sample(vocabulary, 12)) for _ in range(3000)]
    fill(raven, "notes", "notes", texts)
    fill(raven, "few", "few", texts[:40])
    raven.store.tidy()
    table = raven.store._database().open_table(raven.store._tables()[0])
    assert "vector" in [column for index in table.list_indices() for column in index.columns]

    vectors = np.array([embed(text) for text in texts])
    for name, among in (("notes", 3000), ("few", 40)):
        right = found = 0
        for text in chance.sample(texts, 20):
            closeness = vectors[:among] @ np.array(embed(text[: len(text) // 2]))
            best = set(np.argsort(-closeness)[:10])
            limit = np.sort(closeness)[-10]
            hits = {int(p.file[:-3]) for p in open_(raven, name).by_meaning(embed(text[: len(text) // 2]), 10)}
            right += len(best)
            found += sum(closeness[hit] >= limit - 1e-6 for hit in hits)
        assert found / right > 0.95, name
    assert len(vectors[0]) == EMBED_SIZE


def test_vectors_of_another_size_are_refused(raven):
    fill(raven, "notes", "notes", ["one"])
    fill(raven, "other", "notes", ["two"])
    store = raven.store
    longer = (store.Passage("x", "notes", "x.md", "v1", 0, "three"), np.zeros(EMBED_SIZE * 2, np.float32).tobytes())
    with pytest.raises(raven.ingest.RavenError, match="another size"):
        store.replace_folder("notes", raven.settings.EMBED_MODEL, ["notes0"], iter([longer]))
    store.replace_folder("notes", raven.settings.EMBED_MODEL, [], iter([longer]))
    with pytest.raises(raven.ingest.RavenError, match="size of its vectors"):
        open_(raven, "notes")


# ── removing a collection ──────────────────────────────────────────────────────

@pytest.fixture
def two(raven):
    raven.add("gear", {"a.md": "# Mixer\n\nThe crossfader curve has three settings, and the sharpest is for scratching."})
    raven.add("work", {"b.md": "# Boiler\n\nThe filter needs cleaning every year, before the heating season begins."})
    raven.store.add_to_collection("everything_else", "work")
    return raven


def test_a_removed_collection_is_gone_with_its_documents(two):
    fact = two.store.Fact("p1", "gear", "a.md", "mixer", "Mixer", "", "curve settings", "three", "", "three settings")
    two.store.replace_facts("gear", two.settings.EMBED_MODEL, [], [(fact, np.float32(embed("mixer")).tobytes())])
    two.store.keep_read("gear", "mark", [])
    ordering = two.ingest.ordering
    ordering.keep("gear", {"reranker": "x"})
    ordering.WRITTEN.mkdir()
    (ordering.WRITTEN / "gear.json").write_text("[]")
    assert two.ingest.remove_collection("gear") == ["gear"]
    assert set(two.store.sizes()) == {"work", "everything_else"} and not (two.raw / "gear").exists() and (two.raw / "work").exists()
    assert {p.source for p in open_(two, "all").everything()} == {"work"}
    assert not two.store.read_for_facts("gear") and not ordering.tuned() and not list(ordering.WRITTEN.iterdir())
    assert two.client().delete("/v1/collections/gear").status_code == 404
    assert two.client().delete("/v1/collections/work").json() == {"collection": "work", "removed": []}
    with pytest.raises(Exception, match="no collection named 'gear'"):
        two.ingest.remove_collection("gear")


def test_a_folder_that_another_collection_has_too_stays(two):
    assert two.ingest.remove_collection("work") == []
    assert set(two.store.sizes()) == {"gear", "everything_else"} and (two.raw / "work" / "b.md").exists()
    assert open_(two, "everything_else").by_words("filter", 3)


def test_documents_can_be_kept_to_bring_a_collection_back(two):
    two.ingest.remove_collection("gear", documents=False)
    assert (two.raw / "gear" / "a.md").exists() and "gear" not in two.store.sizes()
    assert two.ingest.ingest_corpus(two.raw / "gear", "gear") == 1 and "gear" in two.store.sizes()


def test_removing_never_follows_a_link_out_of_ravens_folder(raven, tmp_path):
    mine = tmp_path / "mine"
    mine.mkdir()
    (mine / "a.md").write_text("# Mine\n\nThese are my own notes about the crossfader, and nobody else's.")
    try:
        (raven.raw / "linked").symlink_to(mine, target_is_directory=True)
    except OSError:
        pytest.skip("this computer doesn't let a program make links")
    raven.settings.ALLOWED_FOLDERS.append(str(mine))
    raven.load()
    raven.ingest.ingest_corpus(raven.raw / "linked", "linked")
    raven.ingest.remove_collection("linked")
    assert not (raven.raw / "linked").exists() and (mine / "a.md").exists()
    raven.settings.ALLOWED_FOLDERS.clear()


def test_a_folder_goes_back_to_the_collection_it_was_in(two):
    two.store.add_to_collection("renamed", "gear")
    assert two.ingest.collection_for("gear") == "gear", "in two, so its own name counts"
    two.ingest.remove_collection("gear", documents=False)
    two.ingest.ingest_corpus(two.raw / "gear", "renamed")
    assert two.ingest.collection_for("gear") == "renamed" and two.ingest.collection_for("New-Folder") == "new_folder"
