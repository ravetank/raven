"""The command-line programs, run the way a person would."""

import importlib
import os
import runpy
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

import github_scraper
import scraper
from tests.conftest import ROOT
from tests.test_collectors import client_for


@pytest.fixture
def run(raven, monkeypatch):
    """Run a file or a module as `python file` or `python -m module` would."""

    def runner(what: str, *arguments: str):
        monkeypatch.setattr(sys, "argv", [what, *arguments])
        if what.endswith(".py"):
            return runpy.run_path(str(ROOT / what), run_name="__main__")
        monkeypatch.delitem(sys.modules, what, raising=False)
        return runpy.run_module(what, run_name="__main__")

    return runner


# ── ingesting ────────────────────────────────────────────────────────────────

def test_ingest_takes_every_folder(raven, run, capsys):
    raven.write("risuai_docs", "a.md", "# A\n\nalpha")
    raven.write("notes", "b.md", "# B\n\nbravo")
    run("app.ingest")
    assert "Passages in these collections: 2" in capsys.readouterr().out
    raven.load()
    assert len(raven.retriever.HybridRetriever("notes").retrieve("bravo")) == 1


def test_ingest_into_a_named_collection(raven, run):
    raven.write("notes", "b.md", "# B\n\nbravo")
    run("app.ingest", "--corpus", "notes", "--collection", "elsewhere")
    raven.load()
    assert len(raven.retriever.HybridRetriever("elsewhere").retrieve("bravo")) == 1


def test_ingest_with_nothing_to_read_says_so(run, capsys):
    with pytest.raises(SystemExit) as stopped:
        run("app.ingest")
    assert stopped.value.code == 1
    assert "No corpus directories found" in capsys.readouterr().out


def test_ingest_of_a_missing_folder_says_so(run):
    with pytest.raises(SystemExit) as stopped:
        run("app.ingest", "--corpus", "nowhere")
    assert "nowhere" in str(stopped.value.code)


# ── asking ───────────────────────────────────────────────────────────────────

def test_a_question_on_the_command_line(filled, run, capsys):
    run("app.query", "what", "activates", "a", "lorebook", "entry")
    printed = capsys.readouterr().out
    assert "Question: what activates a lorebook entry" in printed
    assert "The answer from the model." in printed
    assert "1. [lorebook title](https://example.test/risuai_docs/lorebook)" in printed


def test_a_question_without_a_model_server_says_so(filled, run):
    filled.model.mode = "error"
    with pytest.raises(SystemExit) as stopped:
        run("app.query", "anything")
    assert "model" in str(stopped.value.code)


# ── the service ──────────────────────────────────────────────────────────────

def test_the_service_starts_and_answers(filled):
    code = (
        "import runpy\n"
        "from pathlib import Path\n"
        "from config import settings\n"
        f"settings.DATA_DIR = Path({str(filled.data)!r})\n"
        "settings.RAW_DIR = settings.DATA_DIR / 'raw'\n"
        f"settings.OLLAMA_BASE_URL = {filled.ollama.url!r}\n"
        f"settings.ANSWER_SERVER_URL = {filled.model.url + '/v1'!r}\n"
        "settings.API_PORT = 18765\n"
        "settings.CHECKER_MODEL = ''\n"
        "runpy.run_path('main.py', run_name='__main__')\n"
    )
    service = subprocess.Popen(
        [sys.executable, "-X", "utf8", "-c", code], cwd=ROOT, env=os.environ | {"RAVEN_SERVING": "1"},
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    try:
        with httpx.Client(base_url="http://127.0.0.1:18765", timeout=30, trust_env=False) as client:
            for _ in range(600):
                assert service.poll() is None, "the service stopped by itself"
                try:
                    client.get("/health")
                    break
                except httpx.ConnectError:
                    time.sleep(0.1)
            assert "risuai_docs" in [m["id"] for m in client.get("/v1/models").json()["data"]]
            reply = client.post("/v1/chat/completions", json={
                "model": "risuai_docs", "rerank": False, "messages": [{"role": "user", "content": "what activates a lorebook entry"}],
            }).json()
        assert reply["sources"][0]["title"] == "lorebook title"
    finally:
        service.kill()
        service.wait()


# ── collecting ───────────────────────────────────────────────────────────────

def test_collecting_a_website(raven, run, monkeypatch, capsys):
    site = "https://deepwiki.com/kwaroran/RisuAI"
    pages = {site: "<main><h1>Overview</h1><p>alpha</p></main>"}
    client = client_for(pages, follow_redirects=True)
    monkeypatch.setattr(scraper.httpx, "Client", lambda **kwargs: client)
    run("scraper.py", "--url", site)
    assert [p.name for p in raven.raw.glob("*/*.md")] == ["kwaroran_RisuAI.md"]
    assert "raven ingest --corpus kwaroran_RisuAI" in capsys.readouterr().out


@pytest.mark.parametrize("given, folder", [
    ("manuals", "raw/manuals"), ("data/raw/manuals", "raw/manuals"), (None, "raw/usual"), ("./manuals", "manuals"), ("some/where", "some/where"),
])
def test_where_a_collector_puts_things(raven, given, folder):
    place = importlib.import_module("app.collecting").folder_for(given, "usual")
    assert place == (raven.data / folder if folder.startswith("raw/") else Path(folder))


@pytest.mark.parametrize("options", [[], ["--dry-run"]])
def test_collecting_github_without_a_token(raven, run, monkeypatch, capsys, options):
    api = "https://api.github.com"
    issue = {"number": 1, "title": "It broke", "body": "alpha", "html_url": "https://github.com/a/b/issues/1",
             "state": "open", "user": {"login": "someone"}, "labels": [], "comments": 0,
             "created_at": "2026-01-01T00:00:00Z", "updated_at": "2026-01-01T00:00:00Z"}
    client = client_for({
        f"{api}/rate_limit": httpx.Response(200, json={
            "resources": {name: {"remaining": 60, "limit": 60, "reset": 0} for name in ("core", "graphql")},
        }),
        f"{api}/repos/a/b/issues": [issue],
        f"{api}/repos/a/b/releases": [],
    }, follow_redirects=True)
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.setattr(github_scraper.httpx, "Client", lambda **kwargs: client)
    run("github_scraper.py", "--repo", "a/b", *options)
    printed = capsys.readouterr().out
    assert "Discussions were skipped" in printed
    assert len(list(raven.raw.rglob("*.md"))) == (0 if options else 1)


def test_a_repository_without_an_owner_is_refused(run, capsys):
    with pytest.raises(SystemExit):
        run("github_scraper.py", "--repo", "RisuAI")
    assert "owner/repo" in capsys.readouterr().err


# ── first steps that go wrong ──────────────────────────────────────────────────

@pytest.mark.parametrize("words, said", [
    (["website", "--url", "notaurl"], "has to be the address of a page"),
    (["website", "--url", "http://127.0.0.1:1/", "--out", "x"], "the site can't be reached"),
    (["github", "--repo", "nonsense"], "raven github: error"),
    (["facts"], "raven add FOLDER"),
    (["research", "a synthesizer"], "raven set SEARCH_SERVICE"),
    (["research", "--list"], "Nothing is researched yet"),
    (["tune", "nothing", "--yes"], "There is no collection 'nothing'"),
    (["assistant", "--help"], "isn't for typing"),
])
def test_whoever_begins_in_the_wrong_place_hears_what_to_do(tmp_path, words, said):
    done = subprocess.run([sys.executable, "-X", "utf8", "-m", "app.cli", *words], cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
                          timeout=100, stdin=subprocess.DEVNULL, env=os.environ | {"RAVEN_HOME": str(tmp_path)})
    everything = done.stdout + done.stderr
    assert said in everything and "Traceback" not in everything and "make it searchable" not in everything
