"""Updating and rebuilding collections, including when it goes wrong halfway."""

import random
import re
import subprocess
import sys
import time

import pytest

from tests.conftest import ROOT


def test_an_unchanged_source_is_not_embedded_again(proofcrow):
    files = {f"{n}.md": f"# Note {n}\n\nfact {n}" for n in range(5)}
    proofcrow.add("notes", files)
    proofcrow.ollama.requests.clear()
    proofcrow.add("notes", files)
    assert proofcrow.ollama.embedded == []


def test_only_the_changed_file_is_embedded_again(proofcrow):
    proofcrow.add("notes", {f"{n}.md": f"# Note {n}\n\nfact {n}" for n in range(5)})
    proofcrow.ollama.requests.clear()
    proofcrow.add("notes", {"3.md": "# Note 3\n\nfact three"})
    assert len(proofcrow.ollama.embedded) == 1


def test_a_new_title_updates_the_passages(proofcrow):
    proofcrow.add("notes", {"a.md": "# A\n\nalpha"})
    proofcrow.write("notes", "a.md", "# A\n\nalpha", {"title": "Better title", "url": ""})
    proofcrow.ingest.ingest_corpus(proofcrow.raw / "notes", "notes")
    assert [passage.details["title"] for passage in proofcrow.passages("notes")] == ["Better title"]


def test_a_changed_passage_size_does_every_file_again(proofcrow, monkeypatch):
    proofcrow.add("notes", {"a.md": "# A\n\n" + "alpha bravo charlie. " * 60})
    monkeypatch.setattr(proofcrow.ingest, "CHUNK_SIZE", 200)
    monkeypatch.setattr(proofcrow.ingest, "CHUNK_OVERLAP", 20)
    assert proofcrow.ingest.ingest_corpus(proofcrow.raw / "notes", "notes") > 1


def test_line_endings_make_no_difference(proofcrow):
    """Windows programs may save the same document with other line endings."""
    note = proofcrow.write("notes", "a.md", "")
    note.write_bytes(b"# A\n\nalpha\n\n## Bravo\n\ncharlie")
    proofcrow.ingest.ingest_corpus(proofcrow.raw / "notes", "notes")
    before = proofcrow.texts("notes")
    proofcrow.ollama.requests.clear()
    note.write_bytes(b"# A\r\n\r\nalpha\r\n\r\n## Bravo\r\n\r\ncharlie")
    proofcrow.ingest.ingest_corpus(proofcrow.raw / "notes", "notes")
    assert proofcrow.ollama.embedded == []

    proofcrow.ingest.ingest_corpus(proofcrow.raw / "notes", "notes", reset=True)
    assert proofcrow.texts("notes") == before
    assert "\r" not in "".join(before)


def test_an_emptied_folder_changes_nothing(proofcrow):
    proofcrow.add("notes", {"a.md": "# A\n\nalpha"})
    for file in (proofcrow.raw / "notes").iterdir():
        file.unlink()
    proofcrow.ingest.ingest_corpus(proofcrow.raw / "notes", "notes", reset=True)
    assert "alpha" in proofcrow.texts("notes")[0]


@pytest.mark.parametrize("reset", [False, True])
def test_two_folders_can_share_a_collection(proofcrow, reset):
    """The RisuAI wiki and its GitHub issues both go into risuai_docs."""
    proofcrow.write("wiki", "a.md", "# A\n\nfrom the wiki")
    proofcrow.write("issues", "a.md", "# A\n\nfrom the issues")
    for folder in ("wiki", "issues"):
        proofcrow.ingest.ingest_corpus(proofcrow.raw / folder, "shared", reset=reset)
    found = " ".join(proofcrow.texts("shared"))
    assert "from the wiki" in found and "from the issues" in found
    assert proofcrow.store.sizes() == {"shared": 2}


def test_a_folder_in_two_collections_is_stored_once(proofcrow):
    proofcrow.write("wiki", "a.md", "# A\n\nfrom the wiki")
    proofcrow.ingest.ingest_corpus(proofcrow.raw / "wiki", "one")
    proofcrow.ollama.requests.clear()
    proofcrow.ingest.ingest_corpus(proofcrow.raw / "wiki", "two")
    assert proofcrow.ollama.embedded == []
    assert proofcrow.texts("one") == proofcrow.texts("two") == proofcrow.texts("all")


# ── stopped halfway ──────────────────────────────────────────────────────────

FILES = {f"{n:03}.md": f"# Note {n}\n\nold fact {n}" for n in range(150)}
NEW_FILES = {name: text.replace("old", "new") for name, text in FILES.items()}


@pytest.mark.parametrize("reset", [False, True])
@pytest.mark.parametrize("fail_after", [0, 70, 130])
def test_a_failed_job_carries_on_where_it_stopped(proofcrow, reset, fail_after):
    proofcrow.add("notes", FILES)
    before = proofcrow.texts("notes")
    proofcrow.ollama.requests.clear()
    proofcrow.ollama.fail_after = fail_after
    with pytest.raises(proofcrow.ingest.ProofcrowError, match="out of memory"):
        proofcrow.add("notes", NEW_FILES, reset=reset)
    assert proofcrow.texts("notes") == before

    proofcrow.ollama.requests.clear()
    proofcrow.ollama.fail_after = None
    proofcrow.add("notes", NEW_FILES, reset=reset)
    assert proofcrow.texts("notes") == sorted(NEW_FILES.values())
    assert len(proofcrow.ollama.embedded) == 150 - fail_after // 64 * 64
    assert not (proofcrow.data / "unfinished.db").exists()


def test_a_rebuild_does_not_use_what_a_stopped_update_left(proofcrow):
    proofcrow.ollama.fail_after = 70
    with pytest.raises(proofcrow.ingest.ProofcrowError):
        proofcrow.add("notes", FILES)
    proofcrow.ollama.requests.clear()
    proofcrow.ollama.fail_after = None
    proofcrow.add("notes", FILES, reset=True)
    assert len(proofcrow.ollama.embedded) == 150


@pytest.mark.parametrize("step", ["replace_folder", "forget_unfinished", "add_to_collection", "tidy"])
@pytest.mark.parametrize("after", [False, True])
def test_stopping_between_the_last_steps_loses_nothing(proofcrow, monkeypatch, step, after):
    """Proofcrow is stopped just before or just after each step that comes after the embedding."""
    proofcrow.add("notes", {"a.md": "# A\n\nold", "b.md": "# B\n\nsame"})
    real = getattr(proofcrow.store, step)

    def stopping(*args):
        if after:
            real(*args)
        raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        patch.setattr(proofcrow.store, step, stopping)
        with pytest.raises(KeyboardInterrupt):
            proofcrow.add("notes", {"a.md": "# A\n\nnew"})

    proofcrow.load()
    old, new = ["# A\n\nold", "# B\n\nsame"], ["# A\n\nnew", "# B\n\nsame"]
    assert proofcrow.texts("notes") == (old if step == "replace_folder" and not after else new)
    proofcrow.ollama.requests.clear()
    proofcrow.add("notes", {})
    assert proofcrow.ollama.embedded == []
    assert proofcrow.texts("notes") == new
    assert proofcrow.store.sizes() == {"notes": 2}


def test_trouble_with_tidying_up_does_not_spoil_an_ingest(proofcrow, monkeypatch, capsys):
    def busy():
        raise PermissionError("the file is in use")

    monkeypatch.setattr(proofcrow.store, "tidy", busy)
    assert proofcrow.add("notes", {"a.md": "# A\n\nalpha"}) == 1
    assert "file is in use" in capsys.readouterr().out
    assert proofcrow.texts("notes") == ["# A\n\nalpha"]


def test_stopping_the_very_first_ingest_before_it_is_listed(proofcrow, monkeypatch):
    """The passages are there, and the library doesn't know it yet."""
    with monkeypatch.context() as patch:
        patch.setattr(proofcrow.store, "datetime", None)  # is needed right after the commit
        with pytest.raises(AttributeError):
            proofcrow.ingest.store.replace_folder("notes", proofcrow.settings.EMBED_MODEL, [], iter([
                (proofcrow.store.Passage("1", "notes", "a.md", "v", 0, "half a job"), bytes(1024)),
            ]))
    assert proofcrow.store.sizes() == {}
    proofcrow.add("notes", {"a.md": "# A\n\nalpha"})
    assert proofcrow.texts("notes") == ["# A\n\nalpha"]


# ── from another program ─────────────────────────────────────────────────────

def command_line_ingest(proofcrow, corpus, *options) -> subprocess.Popen:
    """The real command, in its own process, pointed at the test's data."""
    code = (
        "import runpy, sys\n"
        "from pathlib import Path\n"
        "from config import settings\n"
        f"settings.DATA_DIR = Path({str(proofcrow.data)!r})\n"
        "settings.RAW_DIR = settings.DATA_DIR / 'raw'\n"
        f"settings.OLLAMA_BASE_URL = {proofcrow.ollama.url!r}\n"
        f"sys.argv = ['ingest', '--corpus', {corpus!r}, *{list(options)!r}]\n"
        "runpy.run_module('app.ingest', run_name='__main__')\n"
    )
    return subprocess.Popen(
        [sys.executable, "-X", "utf8", "-c", code], cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
    )


@pytest.mark.parametrize("options", [(), ("--reset",)])
def test_a_running_proofcrow_notices_a_command_line_ingest(filled, options):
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
def test_killing_a_rebuild_leaves_the_old_collection_answering(proofcrow, seconds):
    proofcrow.add("notes", FILES)
    for name, text in NEW_FILES.items():
        proofcrow.write("notes", name, text)
    proofcrow.ollama.requests.clear()
    proofcrow.ollama.delay = 0.5  # so three rounds take longer than the longest wait
    job = command_line_ingest(proofcrow, "notes", "--reset")
    while not proofcrow.ollama.requests and job.poll() is None:
        time.sleep(0.02)
    time.sleep(seconds)
    job.kill()
    job.wait()
    proofcrow.ollama.delay = 0
    hits = proofcrow.retriever.HybridRetriever("notes").retrieve("old fact 7")
    assert "old fact" in hits[0].text

    done = command_line_ingest(proofcrow, "notes", "--reset")
    output = done.communicate(timeout=120)[0].decode()
    assert done.returncode == 0, output
    proofcrow.load()
    assert len(proofcrow.texts("notes")) == 150
    assert all("new fact" in text for text in proofcrow.texts("notes"))


def test_twenty_kills_at_random_points_lose_nothing(proofcrow):
    """
    Definition of done, test 8. Every kill is followed by another change to
    the documents, so each job also has to recover from the one before it.
    """
    chance = random.Random(8)
    names = [f"doc{n}.md" for n in range(90)]

    def version(number: int) -> dict[str, str]:
        return {name: f"# Doc\n\nitem{n} edition {number}" for n, name in enumerate(names)}

    proofcrow.add("notes", version(0))
    proofcrow.ollama.delay = 0.05
    started = time.monotonic()
    command_line_ingest(proofcrow, "notes", "--reset").communicate(timeout=120)
    whole_job = time.monotonic() - started

    now = 0  # the edition that is stored
    finished = 0
    for number in range(1, 21):
        reset = number % 2 == 0
        for name, text in version(number).items():
            proofcrow.write("notes", name, text)
        proofcrow.ollama.requests.clear()
        job = command_line_ingest(proofcrow, "notes", *["--reset"] * reset)
        # Loading the program takes a while and touches nothing, so start the clock at its first question
        while not proofcrow.ollama.requests and job.poll() is None:
            time.sleep(0.01)
        time.sleep(chance.uniform(0, whole_job / 3))
        finished += job.poll() is not None
        job.kill()
        job.communicate()

        proofcrow.load()
        found = {int(n): int(edition) for text in proofcrow.texts("notes")
                 for n, edition in re.findall(r"item(\d+) edition (\d+)", text)}
        assert len(found) == len(proofcrow.texts("notes")) == 90, f"kill {number}: something is missing or there twice"
        assert set(found.values()) in ({now}, {number}), f"kill {number}: half a job shows: {set(found.values())}"
        now = found[0]
        hits = proofcrow.retriever.HybridRetriever("notes").retrieve("item7")
        assert "item7 " in hits[0].text

    assert finished <= 15, "most jobs finished before they could be killed, so this proved little"
    assert command_line_ingest(proofcrow, "notes").wait(timeout=120) == 0
    proofcrow.load()
    assert sorted(proofcrow.texts("notes")) == sorted(version(20).values())
