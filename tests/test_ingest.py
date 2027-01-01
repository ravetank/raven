"""Turning files into passages."""

import pytest



def test_every_fact_is_stored(proofcrow):
    proofcrow.add("notes", {
        "a.md": "# One\n\nalpha fact\n\n## Two\n\nbravo fact",
        "b.txt": "charlie fact",
    })
    text = " ".join(proofcrow.texts("notes"))
    assert all(word in text for word in ("alpha", "bravo", "charlie"))


def test_a_long_section_is_split_and_nothing_is_lost(proofcrow):
    facts = [f"Fact number {n} says that part {n} weighs {n * 7} grams." for n in range(400)]
    proofcrow.add("notes", {"long.md": "# Long\n\n" + " ".join(facts)})
    documents = proofcrow.texts("notes")
    assert len(documents) > 1
    text = " ".join(documents)
    assert all(f"Fact number {n} " in text for n in range(400))


def test_details_in_the_title_file_are_kept_as_they_are(proofcrow):
    proofcrow.write("notes", "a.md", "# A\n\ntext", {"title": "T", "labels": ["bug", "ui"], "n": 3})
    proofcrow.ingest.ingest_corpus(proofcrow.raw / "notes", "notes")
    details = proofcrow.passages("notes")[0].details
    assert details["labels"] == ["bug", "ui"] and details["n"] == 3


def test_an_empty_folder_adds_nothing(proofcrow):
    (proofcrow.raw / "empty").mkdir()
    assert proofcrow.ingest.ingest_corpus(proofcrow.raw / "empty", "empty") == 0


def test_ingesting_twice_adds_nothing(proofcrow):
    files = {"a.md": "# A\n\nalpha", "b.md": "# B\n\nbravo"}
    first = proofcrow.add("notes", files)
    assert proofcrow.add("notes", files) == first == 2


def test_a_changed_file_replaces_only_its_own_passages(proofcrow):
    proofcrow.add("notes", {"a.md": "# A\n\nalpha one", "b.md": "# B\n\nbravo"})
    proofcrow.add("notes", {"a.md": "# A\n\nalpha two"})
    text = " ".join(proofcrow.texts("notes"))
    assert "alpha two" in text and "bravo" in text
    assert "alpha one" not in text


def test_a_deleted_file_leaves_the_collection(proofcrow):
    proofcrow.add("notes", {"a.md": "# A\n\nalpha", "b.md": "# B\n\nbravo"})
    (proofcrow.raw / "notes" / "a.md").unlink()
    proofcrow.ingest.ingest_corpus(proofcrow.raw / "notes", "notes")
    text = " ".join(proofcrow.texts("notes"))
    assert "bravo" in text and "alpha" not in text


def test_a_failed_rebuild_keeps_the_old_collection(proofcrow):
    proofcrow.add("notes", {"a.md": "# A\n\nalpha"})
    proofcrow.ollama.stop()
    with pytest.raises(Exception, match="(?i)ollama|connect"):
        proofcrow.add("notes", {"a.md": "# A\n\nbravo"}, reset=True)
    assert "alpha" in " ".join(proofcrow.texts("notes"))


def test_a_rebuild_shows_up_without_a_restart(proofcrow):
    """Rebuilt from the command line while the service keeps running."""
    proofcrow.add("risuai_docs", {"a.md": "# Limit\n\nThe limit was forty."})
    with proofcrow.client() as client:
        proofcrow.ask("what is the limit", client=client)
        proofcrow.add("risuai_docs", {"a.md": "# Limit\n\nThe limit is ninety."}, reset=True)
        response = proofcrow.ask("what is the limit", client=client)
    assert response.status_code == 200
    assert "ninety" in proofcrow.model.last_text


def test_files_proofcrow_cannot_read_are_named(proofcrow, capsys):
    proofcrow.write("notes", "a.md", "# A\n\nalpha")
    proofcrow.write("notes", "manual.pdf", "%PDF-1.4")
    proofcrow.write("notes", "page.html", "<p>hi</p>")
    proofcrow.ingest.ingest_corpus(proofcrow.raw / "notes", "notes")
    printed = capsys.readouterr().out
    assert "manual.pdf" in printed and "page.html" in printed


def test_subfolders_are_read(proofcrow):
    proofcrow.write("notes", "top.md", "# A\n\nalpha")
    proofcrow.write("notes", "chapter one/page.md", "# B\n\nbravo")
    proofcrow.ingest.ingest_corpus(proofcrow.raw / "notes", "notes")
    assert "bravo" in " ".join(proofcrow.texts("notes"))
