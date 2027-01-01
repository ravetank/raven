"""Cutting documents into passages, saying what each is about, and choosing what the model reads."""

import json

import pytest

from app import splitting
from app.context import excerpts
from app.store import Passage


def pieces(text, longest=400, overlap=60):
    return list(splitting.split(text, longest, overlap))


# ── cutting ──────────────────────────────────────────────────────────────────

def test_every_passage_knows_its_headings():
    found = pieces("Intro\n\n# Tern 2\n\n## Reset\n\nHold SHIFT\n\n# Tern 3\n\nNew")
    assert [(p.headings, p.text) for p in found] == [
        ((), "Intro"), (("Tern 2", "Reset"), "# Tern 2\n\n## Reset\n\nHold SHIFT"), (("Tern 3",), "# Tern 3\n\nNew"),
    ]


def test_a_sign_in_a_piece_of_code_is_not_a_heading():
    found = pieces("# Setup\n\n```bash\n# not a heading\nrun\n```\n\n~~~\n# nor this\n~~~\n\n## Next\n\nend")
    assert [p.headings for p in found] == [("Setup",), ("Setup", "Next")]


def test_every_passage_of_a_pdf_knows_its_page():
    text = "--- Page 1 ---\n\n# One\n\nalpha\n\n--- Page 2 ---\n\n" + "bravo charlie. " * 300 + \
           "\n\n--- Page 3 ---\n\ndelta echo. " * 1 + "foxtrot golf. " * 300 + "\n\n# Two\n\nhotel"
    found = pieces(text, 100, 10)
    assert "Page" not in "".join(p.text for p in found)
    pages = [p.page for p in found]
    assert pages[0] == 1 and pages[-1] == 3 and pages == sorted(pages) and set(pages) == {1, 2, 3}
    assert next(p for p in found if "foxtrot" in p.text and "bravo" not in p.text).page == 3


@pytest.mark.parametrize("text", [
    "word " * 5000, "x" * 20000, "One sentence here. " * 900, "line\n" * 3000, "語" * 3000,
    "\n\n".join(f"Paragraph {n}. It says {n * 7}." for n in range(500)),
])
def test_long_texts_fit_and_nothing_is_lost(text):
    found = pieces(text, 200, 30)
    assert all(splitting.count_tokens(p.text) <= 200 for p in found)
    joined = splitting.join([p.text for p in found])
    if " " in text.strip() or "\n" in text:
        assert joined.split() == text.split() or set(joined.split()) == set(text.split())
    if text.startswith("Paragraph"):
        assert joined.split() == text.split()


# ── what a passage is found by ───────────────────────────────────────────────

def test_a_passage_is_found_by_its_title_and_headings(proofcrow):
    proofcrow.write("notes", "a.md", "# Factory reset\n\nHold SHIFT and MENU.", {"title": "Tern 2 manual"})
    proofcrow.write("notes", "b.md", "# Factory reset\n\nPress the red button.", {"title": "Tern 3 manual"})
    proofcrow.ingest.ingest_corpus(proofcrow.raw / "notes", "notes")
    assert "Tern 2 manual\nFactory reset\n\n" in proofcrow.ollama.embedded[0]
    collection = proofcrow.store.Collection("notes", proofcrow.settings.EMBED_MODEL)
    assert collection.by_words("tern 3", 1)[0].file == "b.md"
    proofcrow.retriever.HybridRetriever("notes").retrieve("tern 2 reset")
    assert any(seen.startswith("Tern 2 manual") for seen in proofcrow.reranker.seen[-1])


def with_notes(proofcrow, monkeypatch):
    for module in (proofcrow.settings, proofcrow.ingest):
        monkeypatch.setattr(module, "PASSAGE_NOTES", True)
    proofcrow.model.answer = "<think>hmm</think> About the  Tern 2."


def test_notes_say_what_a_passage_is_about(proofcrow, monkeypatch):
    with_notes(proofcrow, monkeypatch)
    proofcrow.write("notes", "a.md", "# One\n\nset it to 1.35 V\n\n# Two\n\nthe other", {"title": "Manual"})
    proofcrow.ingest.ingest_corpus(proofcrow.raw / "notes", "notes")
    found = proofcrow.passages("notes")
    assert {p.details["note"] for p in found} == {"About the Tern 2."}
    assert all("About the Tern 2." in text for text in proofcrow.ollama.embedded)
    assert "About" not in " ".join(proofcrow.texts("notes"))
    asked = json.dumps(proofcrow.model.requests[0]["body"])
    assert "1.35 V" in asked and "the other" in asked and "Manual" in asked, "the model has to see the document"

    proofcrow.model.requests.clear()
    proofcrow.write("notes", "b.md", "# New\n\nnew")
    proofcrow.ingest.ingest_corpus(proofcrow.raw / "notes", "notes")
    assert len(proofcrow.model.requests) == 1, "only the new passage needs a note"


def test_a_stopped_ingest_keeps_its_notes(proofcrow, monkeypatch):
    with_notes(proofcrow, monkeypatch)
    proofcrow.write("notes", "a.md", "\n\n".join(f"# Part {n}\n\ntext {n}" for n in range(12)))
    proofcrow.ollama.fail_after = 0
    with pytest.raises(proofcrow.ingest.ProofcrowError):
        proofcrow.ingest.ingest_corpus(proofcrow.raw / "notes", "notes")
    assert len(proofcrow.model.requests) == 12
    proofcrow.model.requests.clear()
    proofcrow.ollama.fail_after = None
    proofcrow.ingest.ingest_corpus(proofcrow.raw / "notes", "notes")
    assert proofcrow.model.requests == []
    assert all(p.details["note"] for p in proofcrow.passages("notes"))


def test_a_passage_without_a_note_is_still_stored(proofcrow, monkeypatch):
    with_notes(proofcrow, monkeypatch)
    proofcrow.model.answer = ""
    proofcrow.add("notes", {"a.md": "# One\n\nalpha"})
    assert proofcrow.texts("notes") == ["# One\n\nalpha"]


def test_a_long_document_is_read_in_stretches(proofcrow, monkeypatch):
    from app import notes

    monkeypatch.setattr(notes, "NOTES_READ_TOKENS", 100)
    document = [Passage(str(n), "s", "a.md", "v", n, f"word{n} " * 20, "Manual") for n in range(10)]
    asked = notes._requests(document)
    assert [p.number for p, _ in asked] == list(range(10))
    for passage, messages in asked:
        said = messages[0]["content"]
        assert passage.text in said.split("PASSAGE:")[0] and splitting.count_tokens(said) < 400


def test_an_endless_note_is_cut_at_a_sentence():
    from app.notes import LONGEST, _tidy

    assert _tidy("A short one.") == "A short one."
    assert _tidy("Sentence one. " * 60).endswith("one.") and len(_tidy("Sentence one. " * 60)) <= LONGEST
    assert len(_tidy("word " * 200)) <= LONGEST


# ── what the model reads ─────────────────────────────────────────────────────

def row(count, file="a.md", words=50):
    return [Passage(f"{file}{n}", "s", file, "v", n, f"{file}-{n} " + "word " * words) for n in range(count)]


def test_what_was_found_goes_first_and_then_what_is_around_it():
    a, b = row(10), row(10, "b.md")
    read = excerpts([b[5], a[2]], a + b, 10_000)
    assert [[p.number for p in e.passages] for e in read] == [[3, 4, 5, 6, 7], [0, 1, 2, 3, 4]]
    assert [e.best for e in read] == [b[5], a[2]]


def test_there_is_room_for_the_best_first():
    a = row(10)
    size = splitting.count_tokens(a[0].text)
    read = excerpts([a[8], a[1]], a, size * 3 + 5)
    assert sorted(p.number for e in read for p in e.passages) == [1, 8, 9]
    assert [p.number for p in excerpts([a[8], a[1]], a, 1)[0].passages] == [8], "never nothing at all"
    assert excerpts([], [], 100) == []


def test_neighbours_become_one_text_without_repeats(proofcrow):
    facts = [f"Fact number {n} says that part {n} weighs {n * 7} grams." for n in range(120)]
    proofcrow.add("notes", {"long.md": "# Long\n\n" + " ".join(facts)})
    assert len(proofcrow.texts("notes")) > 2
    proofcrow.ask("how much does part 30 weigh", model="notes")
    said = proofcrow.model.last_text
    assert said.count("[1] long title") == 1
    assert all(said.count(f"Fact number {n} ") <= 1 for n in range(120)) and "Fact number 30 " in said
