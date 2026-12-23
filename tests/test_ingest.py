"""Turning files into passages."""

import chromadb
import pytest

from tests.faults import fault


def stored(raven, collection):
    client = chromadb.PersistentClient(path=str(raven.settings.CHROMA_DIR))
    return client.get_collection(collection).get(include=["documents", "metadatas"])


def test_every_fact_is_stored(raven):
    raven.add("notes", {
        "a.md": "# One\n\nalpha fact\n\n## Two\n\nbravo fact",
        "b.txt": "charlie fact",
    })
    text = " ".join(stored(raven, "notes")["documents"])
    assert all(word in text for word in ("alpha", "bravo", "charlie"))


def test_a_long_section_is_split_and_nothing_is_lost(raven):
    facts = [f"Fact number {n} says that part {n} weighs {n * 7} grams." for n in range(400)]
    raven.add("notes", {"long.md": "# Long\n\n" + " ".join(facts)})
    documents = stored(raven, "notes")["documents"]
    assert len(documents) > 1
    text = " ".join(documents)
    assert all(f"Fact number {n} " in text for n in range(400))


def test_lists_in_the_title_file_are_kept_as_text(raven):
    raven.write("notes", "a.md", "# A\n\ntext", {"title": "T", "labels": ["bug", "ui"], "n": 3})
    raven.ingest.ingest_corpus(raven.raw / "notes", "notes")
    assert stored(raven, "notes")["metadatas"][0]["labels"] == "bug, ui"


def test_an_empty_folder_adds_nothing(raven):
    (raven.raw / "empty").mkdir()
    assert raven.ingest.ingest_corpus(raven.raw / "empty", "empty") == 0


@fault(10, "fix/index-rebuilds")
def test_ingesting_twice_adds_nothing(raven):
    files = {"a.md": "# A\n\nalpha", "b.md": "# B\n\nbravo"}
    first = raven.add("notes", files)
    assert raven.add("notes", files) == first == 2


@fault(10, "fix/index-rebuilds")
def test_a_changed_file_replaces_only_its_own_passages(raven):
    raven.add("notes", {"a.md": "# A\n\nalpha one", "b.md": "# B\n\nbravo"})
    raven.add("notes", {"a.md": "# A\n\nalpha two"})
    text = " ".join(stored(raven, "notes")["documents"])
    assert "alpha two" in text and "bravo" in text
    assert "alpha one" not in text


@fault(10, "fix/index-rebuilds")
def test_a_deleted_file_leaves_the_collection(raven):
    raven.add("notes", {"a.md": "# A\n\nalpha", "b.md": "# B\n\nbravo"})
    (raven.raw / "notes" / "a.md").unlink()
    raven.ingest.ingest_corpus(raven.raw / "notes", "notes")
    text = " ".join(stored(raven, "notes")["documents"])
    assert "bravo" in text and "alpha" not in text


@fault(2, "fix/index-rebuilds")
def test_a_failed_rebuild_keeps_the_old_collection(raven):
    raven.add("notes", {"a.md": "# A\n\nalpha"})
    raven.ollama.stop()
    with pytest.raises(Exception, match="(?i)ollama|connect"):
        raven.add("notes", {"a.md": "# A\n\nbravo"}, reset=True)
    assert "alpha" in " ".join(stored(raven, "notes")["documents"])


@fault(2, "fix/index-rebuilds")
def test_a_rebuild_shows_up_without_a_restart(raven):
    """Rebuilt from the command line while the service keeps running."""
    raven.add("risuai_docs", {"a.md": "# Limit\n\nThe limit was forty."})
    with raven.client() as client:
        raven.ask("what is the limit", client=client)
        raven.add("risuai_docs", {"a.md": "# Limit\n\nThe limit is ninety."}, reset=True)
        response = raven.ask("what is the limit", client=client)
    assert response.status_code == 200
    assert "ninety" in raven.model.last_text


@fault(19, "fix/collectors")
def test_files_raven_cannot_read_are_named(raven, capsys):
    raven.write("notes", "a.md", "# A\n\nalpha")
    raven.write("notes", "manual.pdf", "%PDF-1.4")
    raven.write("notes", "page.html", "<p>hi</p>")
    raven.ingest.ingest_corpus(raven.raw / "notes", "notes")
    printed = capsys.readouterr().out
    assert "manual.pdf" in printed and "page.html" in printed


@fault(19, "fix/collectors")
def test_subfolders_are_read(raven):
    raven.write("notes", "top.md", "# A\n\nalpha")
    raven.write("notes", "chapter one/page.md", "# B\n\nbravo")
    raven.ingest.ingest_corpus(raven.raw / "notes", "notes")
    assert "bravo" in " ".join(stored(raven, "notes")["documents"])
