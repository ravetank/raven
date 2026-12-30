"""Updating and rebuilding collections, including when it goes wrong halfway."""

import random
import re
import subprocess
import sys
import time

import pytest

from tests.conftest import ROOT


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
    assert [passage.details["title"] for passage in raven.passages("notes")] == ["Better title"]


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
    before = raven.texts("notes")
    raven.ollama.requests.clear()
    note.write_bytes(b"# A\r\n\r\nalpha\r\n\r\n## Bravo\r\n\r\ncharlie")
    raven.ingest.ingest_corpus(raven.raw / "notes", "notes")
    assert raven.ollama.embedded == []

    raven.ingest.ingest_corpus(raven.raw / "notes", "notes", reset=True)
    assert raven.texts("notes") == before
    assert "\r" not in "".join(before)


def test_an_emptied_folder_changes_nothing(raven):
    raven.add("notes", {"a.md": "# A\n\nalpha"})
    for file in (raven.raw / "notes").iterdir():
        file.unlink()
    raven.ingest.ingest_corpus(raven.raw / "notes", "notes", reset=True)
    assert "alpha" in raven.texts("notes")[0]


@pytest.mark.parametrize("reset", [False, True])
def test_two_folders_can_share_a_collection(raven, reset):
    """The RisuAI wiki and its GitHub issues both go into risuai_docs."""
    raven.write("wiki", "a.md", "# A\n\nfrom the wiki")
    raven.write("issues", "a.md", "# A\n\nfrom the issues")
    for folder in ("wiki", "issues"):
        raven.ingest.ingest_corpus(raven.raw / folder, "shared", reset=reset)
    found = " ".join(raven.texts("shared"))
    assert "from the wiki" in found and "from the issues" in found
    assert raven.store.sizes() == {"shared": 2}


def test_a_folder_in_two_collections_is_stored_once(raven):
    raven.write("wiki", "a.md", "# A\n\nfrom the wiki")
    raven.ingest.ingest_corpus(raven.raw / "wiki", "one")
    raven.ollama.requests.clear()
    raven.ingest.ingest_corpus(raven.raw / "wiki", "two")
    assert raven.ollama.embedded == []
    assert raven.texts("one") == raven.texts("two") == raven.texts("all")


# ── stopped halfway ──────────────────────────────────────────────────────────

FILES = {f"{n:03}.md": f"# Note {n}\n\nold fact {n}" for n in range(150)}
NEW_FILES = {name: text.replace("old", "new") for name, text in FILES.items()}


@pytest.mark.parametrize("reset", [False, True])
@pytest.mark.parametrize("fail_after", [0, 70, 130])
def test_a_failed_job_carries_on_where_it_stopped(raven, reset, fail_after):
    raven.add("notes", FILES)
    before = raven.texts("notes")
    raven.ollama.requests.clear()
    raven.ollama.fail_after = fail_after
    with pytest.raises(raven.ingest.RavenError, match="out of memory"):
        raven.add("notes", NEW_FILES, reset=reset)
    assert raven.texts("notes") == before

    raven.ollama.requests.clear()
    raven.ollama.fail_after = None
    raven.add("notes", NEW_FILES, reset=reset)
    assert raven.texts("notes") == sorted(NEW_FILES.values())
    assert len(raven.ollama.embedded) == 150 - fail_after // 64 * 64
    assert not (raven.data / "unfinished.db").exists()


def test_a_rebuild_does_not_use_what_a_stopped_update_left(raven):
    raven.ollama.fail_after = 70
    with pytest.raises(raven.ingest.RavenError):
        raven.add("notes", FILES)
    raven.ollama.requests.clear()
    raven.ollama.fail_after = None
    raven.add("notes", FILES, reset=True)
    assert len(raven.ollama.embedded) == 150


@pytest.mark.parametrize("step", ["replace_folder", "forget_unfinished", "add_to_collection", "tidy"])
@pytest.mark.parametrize("after", [False, True])
def test_stopping_between_the_last_steps_loses_nothing(raven, monkeypatch, step, after):
    """Proofcrow is stopped just before or just after each step that comes after the embedding."""
    raven.add("notes", {"a.md": "# A\n\nold", "b.md": "# B\n\nsame"})
    real = getattr(raven.store, step)

    def stopping(*args):
        if after:
            real(*args)
        raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        patch.setattr(raven.store, step, stopping)
        with pytest.raises(KeyboardInterrupt):
            raven.add("notes", {"a.md": "# A\n\nnew"})

    raven.load()
    old, new = ["# A\n\nold", "# B\n\nsame"], ["# A\n\nnew", "# B\n\nsame"]
    assert raven.texts("notes") == (old if step == "replace_folder" and not after else new)
    raven.ollama.requests.clear()
    raven.add("notes", {})
    assert raven.ollama.embedded == []
    assert raven.texts("notes") == new
    assert raven.store.sizes() == {"notes": 2}


def test_trouble_with_tidying_up_does_not_spoil_an_ingest(raven, monkeypatch, capsys):
    def busy():
        raise PermissionError("the file is in use")

    monkeypatch.setattr(raven.store, "tidy", busy)
    assert raven.add("notes", {"a.md": "# A\n\nalpha"}) == 1
    assert "file is in use" in capsys.readouterr().out
    assert raven.texts("notes") == ["# A\n\nalpha"]


def test_stopping_the_very_first_ingest_before_it_is_listed(raven, monkeypatch):
    """The passages are there, and the library doesn't know it yet."""
    with monkeypatch.context() as patch:
        patch.setattr(raven.store, "datetime", None)  # is needed right after the commit
        with pytest.raises(AttributeError):
            raven.ingest.store.replace_folder("notes", raven.settings.EMBED_MODEL, [], iter([
                (raven.store.Passage("1", "notes", "a.md", "v", 0, "half a job"), bytes(1024)),
            ]))
    assert raven.store.sizes() == {}
    raven.add("notes", {"a.md": "# A\n\nalpha"})
    assert raven.texts("notes") == ["# A\n\nalpha"]


# ── from another program ─────────────────────────────────────────────────────

def command_line_ingest(raven, corpus, *options) -> subprocess.Popen:
    """The real command, in its own process, pointed at the test's data."""
    code = (
        "import runpy, sys\n"
        "from pathlib import Path\n"
        "from config import settings\n"
        f"settings.DATA_DIR = Path({str(raven.data)!r})\n"
        "settings.RAW_DIR = settings.DATA_DIR / 'raw'\n"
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
    raven.ollama.delay = 0.5  # so three rounds take longer than the longest wait
    job = command_line_ingest(raven, "notes", "--reset")
    while not raven.ollama.requests and job.poll() is None:
        time.sleep(0.02)
    time.sleep(seconds)
    job.kill()
    job.wait()
    raven.ollama.delay = 0
    hits = raven.retriever.HybridRetriever("notes").retrieve("old fact 7")
    assert "old fact" in hits[0].text

    done = command_line_ingest(raven, "notes", "--reset")
    output = done.communicate(timeout=120)[0].decode()
    assert done.returncode == 0, output
    raven.load()
    assert len(raven.texts("notes")) == 150
    assert all("new fact" in text for text in raven.texts("notes"))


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

    now = 0  # the edition that is stored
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
        found = {int(n): int(edition) for text in raven.texts("notes")
                 for n, edition in re.findall(r"item(\d+) edition (\d+)", text)}
        assert len(found) == len(raven.texts("notes")) == 90, f"kill {number}: something is missing or there twice"
        assert set(found.values()) in ({now}, {number}), f"kill {number}: half a job shows: {set(found.values())}"
        now = found[0]
        hits = raven.retriever.HybridRetriever("notes").retrieve("item7")
        assert "item7 " in hits[0].text

    assert finished <= 15, "most jobs finished before they could be killed, so this proved little"
    assert command_line_ingest(raven, "notes").wait(timeout=120) == 0
    raven.load()
    assert sorted(raven.texts("notes")) == sorted(version(20).values())
