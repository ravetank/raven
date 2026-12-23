"""Updating and rebuilding collections, including when it goes wrong halfway."""

import random
import re
import subprocess
import sys
import time

import pytest

from tests.conftest import ROOT
from tests.test_ingest import stored


def texts(raven, collection):
    return sorted(stored(raven, collection)["documents"])


def names(raven):
    from app import store

    return sorted(c.name for c in store.open_database(fresh=True).list_collections())


def test_an_unchanged_source_is_not_embedded_again(raven):
    files = {f"{n}.md": f"# Note {n}\n\nfact {n}" for n in range(5)}
    raven.add("notes", files)
    raven.ollama.requests.clear()
    raven.add("notes", files)
    assert raven.ollama.embedded == []


def test_only_the_changed_file_is_embedded_again(raven):
    raven.add("notes", {f"{n}.md": f"# Note {n}\n\nfact {n}" for n in range(5)})
    raven.ollama.requests.clear()
    raven.add("notes", {"3.md": "# Note 3\n\nfact three"})
    assert len(raven.ollama.embedded) == 1


def test_a_new_title_updates_the_passages(raven):
    raven.add("notes", {"a.md": "# A\n\nalpha"})
    raven.write("notes", "a.md", "# A\n\nalpha", {"title": "Better title", "url": ""})
    raven.ingest.ingest_corpus(raven.raw / "notes", "notes")
    assert [m["title"] for m in stored(raven, "notes")["metadatas"]] == ["Better title"]


def test_a_changed_passage_size_does_every_file_again(raven, monkeypatch):
    raven.add("notes", {"a.md": "# A\n\n" + "alpha bravo charlie. " * 60})
    monkeypatch.setattr(raven.ingest, "CHUNK_SIZE", 200)
    monkeypatch.setattr(raven.ingest, "CHUNK_OVERLAP", 20)
    assert raven.ingest.ingest_corpus(raven.raw / "notes", "notes") > 1


def test_line_endings_make_no_difference(raven):
    """Windows programs may save the same document with other line endings."""
    note = raven.write("notes", "a.md", "")
    note.write_bytes(b"# A\n\nalpha\n\n## Bravo\n\ncharlie")
    raven.ingest.ingest_corpus(raven.raw / "notes", "notes")
    before = stored(raven, "notes")
    raven.ollama.requests.clear()
    note.write_bytes(b"# A\r\n\r\nalpha\r\n\r\n## Bravo\r\n\r\ncharlie")
    raven.ingest.ingest_corpus(raven.raw / "notes", "notes")
    assert raven.ollama.embedded == []

    raven.ingest.ingest_corpus(raven.raw / "notes", "notes", reset=True)
    after = stored(raven, "notes")
    assert sorted(after["documents"]) == sorted(before["documents"])
    assert "\r" not in str(after["metadatas"])


def test_an_emptied_folder_changes_nothing(raven):
    raven.add("notes", {"a.md": "# A\n\nalpha"})
    for file in (raven.raw / "notes").iterdir():
        file.unlink()
    raven.ingest.ingest_corpus(raven.raw / "notes", "notes", reset=True)
    assert "alpha" in texts(raven, "notes")[0]


@pytest.mark.parametrize("reset", [False, True])
def test_two_folders_can_share_a_collection(raven, reset):
    """The RisuAI wiki and its GitHub issues both go into risuai_docs."""
    raven.write("wiki", "a.md", "# A\n\nfrom the wiki")
    raven.write("issues", "a.md", "# A\n\nfrom the issues")
    for folder in ("wiki", "issues"):
        raven.ingest.ingest_corpus(raven.raw / folder, "shared", reset=reset)
    found = " ".join(texts(raven, "shared"))
    assert "from the wiki" in found and "from the issues" in found
    assert names(raven) == ["shared"]


def test_a_collection_from_an_older_raven_is_updated_without_copies(raven):
    """Older passages have random ids, and only a full path to tell them by."""
    from app import store
    from tests.fakes import embed

    raven.write("notes", "a.md", "# A\n\nalpha two")
    old = store.open_database().create_collection("notes", metadata={"hnsw:space": "cosine"})
    old.add(
        ids=["x1", "x2"],
        documents=["# A\n\nalpha one", "# O\n\nother folder"],
        embeddings=[embed("alpha one"), embed("other folder")],
        metadatas=[{"file_path": "/home/me/rag/data/raw/notes/a.md"},
                   {"file_path": "C:\\rag\\data\\raw\\elsewhere\\a.md"}],
    )
    raven.ingest.ingest_corpus(raven.raw / "notes", "notes")
    assert texts(raven, "notes") == ["# A\n\nalpha two", "# O\n\nother folder"]


# ── stopped halfway ──────────────────────────────────────────────────────────

FILES = {f"{n:03}.md": f"# Note {n}\n\nold fact {n}" for n in range(150)}
NEW_FILES = {name: text.replace("old", "new") for name, text in FILES.items()}


@pytest.mark.parametrize("reset", [False, True])
@pytest.mark.parametrize("fail_after", [0, 70, 130])
def test_a_failed_job_carries_on_where_it_stopped(raven, reset, fail_after):
    raven.add("notes", FILES)
    raven.ollama.requests.clear()
    raven.ollama.fail_after = fail_after
    with pytest.raises(raven.ingest.RavenError, match="out of memory"):
        raven.add("notes", NEW_FILES, reset=reset)
    assert names(raven) == (["notes", "notes.building"] if reset else ["notes"])
    assert len(texts(raven, "notes")) == 150
    if reset:
        assert all("old fact" in text for text in texts(raven, "notes"))

    raven.ollama.requests.clear()
    raven.ollama.fail_after = None
    raven.add("notes", NEW_FILES, reset=reset)
    assert len(texts(raven, "notes")) == 150
    assert all("new fact" in text for text in texts(raven, "notes"))
    assert len(raven.ollama.embedded) == 150 - fail_after // 64 * 64
    assert names(raven) == ["notes"]


@pytest.mark.parametrize("stop_at", range(5))
def test_stopping_during_the_swap_loses_nothing(raven, monkeypatch, stop_at):
    """Raven is stopped before each of the steps that put a rebuild in place."""
    from chromadb.api.client import Client
    from chromadb.api.models.Collection import Collection

    raven.add("notes", {"a.md": "# A\n\nold"})
    steps = iter(range(100))

    def stopping(real):
        def step(*args, **kwargs):
            if next(steps) == stop_at:
                raise KeyboardInterrupt
            return real(*args, **kwargs)
        return step

    with monkeypatch.context() as patch:
        patch.setattr(Collection, "modify", stopping(Collection.modify))
        patch.setattr(Client, "delete_collection", stopping(Client.delete_collection))
        with pytest.raises(KeyboardInterrupt):
            raven.add("notes", {"a.md": "# A\n\nnew"}, reset=True)

    raven.load()
    with raven.client() as client:  # starting Raven puts things right
        listed = client.get("/v1/collections").json()["collections"]
    assert listed == [{"name": "notes", "count": 1}]
    assert ("new" if stop_at >= 3 else "old") in texts(raven, "notes")[0]
    raven.add("notes", {"a.md": "# A\n\nnew"}, reset=True)
    assert names(raven) == ["notes"]


def test_stopping_just_before_the_end_is_noticed_next_time(filled, monkeypatch):
    """Everything is stored, but Raven was stopped before it could say so."""
    from app import store

    with filled.client() as client:
        filled.ask("what activates a lorebook entry", client=client)
        filled.write("risuai_docs", "lorebook.md", "# Lorebook\n\nA lorebook entry now activates by voice.")
        with monkeypatch.context() as patch:
            patch.setattr(store, "mark_changed", lambda collection: (_ for _ in ()).throw(KeyboardInterrupt))
            with pytest.raises(KeyboardInterrupt):
                filled.ingest.ingest_corpus(filled.raw / "risuai_docs", "risuai_docs")
        filled.ingest.ingest_corpus(filled.raw / "risuai_docs", "risuai_docs")
        filled.ask("what activates a lorebook entry", client=client)
    assert "by voice" in filled.model.last_text
    assert "trigger key appears" not in filled.model.last_text


def test_an_ingest_without_changes_reloads_nothing(filled):
    from app import store

    def mark():
        return store.revision(store.open_database(fresh=True).get_collection("risuai_docs"))

    before = mark()
    filled.ingest.ingest_corpus(filled.raw / "risuai_docs", "risuai_docs")
    assert mark() == before


# ── from another program ─────────────────────────────────────────────────────

def command_line_ingest(raven, corpus, *options) -> subprocess.Popen:
    """The real command, in its own process, pointed at the test's data."""
    code = (
        "import runpy, sys\n"
        "from pathlib import Path\n"
        "from config import settings\n"
        f"settings.DATA_DIR = Path({str(raven.data)!r})\n"
        "settings.RAW_DIR = settings.DATA_DIR / 'raw'\n"
        "settings.CHROMA_DIR = settings.DATA_DIR / 'chroma'\n"
        f"settings.OLLAMA_BASE_URL = {raven.ollama.url!r}\n"
        f"sys.argv = ['ingest', '--corpus', {corpus!r}, *{list(options)!r}]\n"
        "runpy.run_module('app.ingest', run_name='__main__')\n"
    )
    return subprocess.Popen(
        [sys.executable, "-X", "utf8", "-c", code], cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
    )


@pytest.mark.parametrize("options", [(), ("--reset",)])
def test_a_running_raven_notices_a_command_line_ingest(filled, options):
    with filled.client() as client:
        filled.ask("what activates a lorebook entry", client=client)
        filled.write("risuai_docs", "lorebook.md", "# Lorebook\n\nA lorebook entry now activates by voice.")
        job = command_line_ingest(filled, "risuai_docs", *options)
        output = job.communicate(timeout=120)[0].decode()
        assert job.returncode == 0, output
        response = filled.ask("what activates a lorebook entry", client=client)
    assert response.status_code == 200
    assert "by voice" in filled.model.last_text
    assert "trigger key appears" not in filled.model.last_text


@pytest.mark.parametrize("seconds", [0.2, 0.9])
def test_killing_a_rebuild_leaves_the_old_collection_answering(raven, seconds):
    raven.add("notes", FILES)
    for name, text in NEW_FILES.items():
        raven.write("notes", name, text)
    raven.ollama.requests.clear()
    raven.ollama.delay = 0.1
    job = command_line_ingest(raven, "notes", "--reset")
    while not raven.ollama.requests and job.poll() is None:
        time.sleep(0.02)
    time.sleep(seconds)
    job.kill()
    job.wait()
    raven.ollama.delay = 0
    hits = raven.retriever.HybridRetriever("notes").retrieve("old fact 7")
    assert "old fact" in hits[0].node.text

    done = command_line_ingest(raven, "notes", "--reset")
    output = done.communicate(timeout=120)[0].decode()
    assert done.returncode == 0, output
    raven.load()
    assert len(texts(raven, "notes")) == 150
    assert all("new fact" in text for text in texts(raven, "notes"))


def test_twenty_kills_at_random_points_lose_nothing(raven):
    """
    Definition of done, test 8. Every kill is followed by another change to
    the documents, so each job also has to recover from the one before it.
    """
    chance = random.Random(8)
    names = [f"doc{n}.md" for n in range(90)]

    def version(number: int) -> dict[str, str]:
        return {name: f"# Doc\n\nitem{n} edition {number}" for n, name in enumerate(names)}

    raven.add("notes", version(0))
    raven.ollama.delay = 0.05
    started = time.monotonic()
    command_line_ingest(raven, "notes", "--reset").communicate(timeout=120)
    whole_job = time.monotonic() - started

    now = {name: {0} for name in names}  # the editions each document is stored in
    finished = 0
    for number in range(1, 21):
        reset = number % 2 == 0
        for name, text in version(number).items():
            raven.write("notes", name, text)
        raven.ollama.requests.clear()
        job = command_line_ingest(raven, "notes", *["--reset"] * reset)
        # Loading the program takes a while and touches nothing, so start the clock at its first question
        while not raven.ollama.requests and job.poll() is None:
            time.sleep(0.01)
        time.sleep(chance.uniform(0, whole_job / 3))
        finished += job.poll() is not None
        job.kill()
        job.communicate()

        raven.load()
        before, now = now, {name: set() for name in names}
        for text in texts(raven, "notes"):
            item, edition = re.search(r"item(\d+) edition (\d+)", text).groups()
            now[f"doc{item}.md"].add(int(edition))
        # An update writes a document's new text before it removes the old, so
        # a kill in between leaves both until the next ingest. Never neither.
        for name in names:
            assert now[name] and now[name] <= before[name] | {number}, f"kill {number}: {name} has {now[name]}"
        if reset:  # a rebuild takes over in one go
            assert now == before or now == dict.fromkeys(names, {number}), f"kill {number}: half a rebuild shows"
        hits = raven.retriever.HybridRetriever("notes").retrieve("item7")
        assert "item7 " in hits[0].node.text

    assert finished <= 15, "most jobs finished before they could be killed, so this proved little"
    assert command_line_ingest(raven, "notes").wait(timeout=120) == 0
    raven.load()
    assert sorted(texts(raven, "notes")) == sorted(version(20).values())
