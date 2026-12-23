"""Shared fixtures: an isolated Raven with its own data folder for every test."""

from __future__ import annotations

import importlib
import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# The stand-in servers are on localhost, so never send those calls to a proxy.
for _name in ("NO_PROXY", "no_proxy"):
    os.environ[_name] = ",".join(filter(None, [os.environ.get(_name), "127.0.0.1", "localhost"]))

# Raven counts tokens with a file that tiktoken downloads on first use.
# LlamaIndex ships the same file, so the tests need no download.
import llama_index.core  # noqa: E402

os.environ.setdefault(
    "TIKTOKEN_CACHE_DIR",
    str(Path(llama_index.core.__file__).parent / "_static" / "tiktoken_cache"),
)

from chromadb.api.shared_system_client import SharedSystemClient  # noqa: E402

from tests.fakes import FakeCrossEncoder, FakeModelServer, FakeOllama  # noqa: E402


def close_databases() -> None:
    """
    Release every file Chroma holds open in this process.

    Chroma keeps about four files open per collection until the process ends.
    Windows allows a program 512 at a time, and past that Chroma reports
    "Nothing found on disk".
    """
    for system in list(SharedSystemClient._identifier_to_system.values()):
        system.stop()
    SharedSystemClient.clear_system_cache()


class Raven:
    """Raven's modules, loaded against a throwaway data folder."""

    def __init__(self, data: Path, ollama: FakeOllama, model: FakeModelServer, monkeypatch) -> None:
        self.data = data
        self.raw = data / "raw"
        self.ollama = ollama
        self.model = model
        self.reranker = FakeCrossEncoder()
        self._monkeypatch = monkeypatch
        self.load()

    def load(self) -> None:
        """Load Raven afresh, as a restart of the service would."""
        close_databases()
        for name in [n for n in sys.modules if n == "app" or n.startswith("app.")]:
            del sys.modules[name]
        self.settings = importlib.import_module("config.settings")
        self.ingest = importlib.import_module("app.ingest")
        self.retriever = importlib.import_module("app.retriever")
        self.query = importlib.import_module("app.query")
        self.api = importlib.import_module("app.api")
        self._monkeypatch.setattr(self.retriever, "_get_cross_encoder", lambda: self.reranker)

    # ── building collections ──────────────────────────────────────────────

    def write(self, corpus: str, name: str, text: str, meta: dict | None = None) -> Path:
        folder = self.raw / corpus
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        if meta is not None:
            (path.parent / f"{path.stem}.meta.json").write_text(
                json.dumps(meta), encoding="utf-8"
            )
        return path

    def add(self, collection: str, files: dict[str, str], reset: bool = False) -> int:
        """Write files into a source folder of the same name and ingest it."""
        for name, text in files.items():
            stem = Path(name).stem
            self.write(
                collection, name, text,
                {"title": f"{stem} title", "url": f"https://example.test/{collection}/{stem}"},
            )
        return self.ingest.ingest_corpus(self.raw / collection, collection, reset=reset)

    # ── asking questions ──────────────────────────────────────────────────

    def client(self):
        """A client against the running service, startup and shutdown included."""
        from fastapi.testclient import TestClient

        return TestClient(self.api.app)

    def ask(self, content, model: str = "risuai_docs", client=None, **extra):
        body = {"model": model, "messages": [{"role": "user", "content": content}], **extra}
        if client is not None:
            return client.post("/v1/chat/completions", json=body)
        with self.client() as opened:
            return opened.post("/v1/chat/completions", json=body)


def stream_events(response) -> list[dict]:
    """The JSON events in a streamed reply, without the closing [DONE]."""
    events = []
    for line in response.text.splitlines():
        if line.startswith("data: ") and line != "data: [DONE]":
            events.append(json.loads(line[6:]))
    return events


def stream_text(response) -> str:
    return "".join(
        choice.get("delta", {}).get("content") or ""
        for event in stream_events(response)
        for choice in event.get("choices", [])
    )


def finish_reasons(response) -> list[str]:
    return [
        choice["finish_reason"]
        for event in stream_events(response)
        for choice in event.get("choices", [])
        if choice.get("finish_reason")
    ]


@pytest.fixture
def raven(tmp_path, monkeypatch):
    settings = importlib.import_module("config.settings")
    data = tmp_path / "data"
    (data / "raw").mkdir(parents=True)
    ollama, model = FakeOllama(), FakeModelServer()
    monkeypatch.setattr(settings, "DATA_DIR", data)
    monkeypatch.setattr(settings, "RAW_DIR", data / "raw")
    monkeypatch.setattr(settings, "CHROMA_DIR", data / "chroma")
    monkeypatch.setattr(settings, "OLLAMA_BASE_URL", ollama.url)
    monkeypatch.setattr(settings, "TABBY_BASE_URL", model.url + "/v1")
    yield Raven(data, ollama, model, monkeypatch)
    close_databases()
    ollama.stop()
    model.stop()


@pytest.fixture
def filled(raven):
    """A Raven with the default collection and one other."""
    raven.add("risuai_docs", {
        "lorebook.md": "# Lorebook\n\nA lorebook entry activates when its trigger key appears in the chat.",
        "regex.md": "# Regex scripts\n\nA regex script rewrites the text of each message.",
    })
    raven.add("audacity_manual", {
        "noise.md": "# Noise reduction\n\nNoise reduction needs a noise profile taken from a silent part.",
        "export.md": "# Exporting\n\nExport the project as MP3 from the File menu.",
    })
    return raven
