"""
tests/served.py
Proofcrow with a small collection about invented synthesizers, for trying it with
other programs. Every search and every fetch is written down.

    uv run python -m tests.served 8765 EMBED_MODEL=... EMBED_SERVER_URL=...
"""

import json
import shutil
import sys
import tempfile
from pathlib import Path

import uvicorn

from config import settings


def main(port: int, changes: list[str]) -> None:
    for change in changes:
        name, _, value = change.partition("=")
        setattr(settings, name, value if isinstance(getattr(settings, name), str) else json.loads(value))
    settings.DATA_DIR = Path(tempfile.mkdtemp())
    settings.RAW_DIR = settings.DATA_DIR / "raw"
    shutil.copytree(settings.BASE_DIR / "benchmark" / "documents" / "synths", settings.RAW_DIR / "synths")

    from app import api, assistants
    from app.ingest import ingest_corpus

    ingest_corpus(settings.RAW_DIR / "synths", "synths")
    plain = assistants.server

    def written_down(name, work):
        def call(*given):
            print("USED", name, json.dumps(given), flush=True)
            return work(*given)
        return call

    for work in ("search", "fetch", "collections"):  # for /mcp, and for the small program that asks over HTTP
        setattr(assistants, work, written_down(work, getattr(assistants, work)))
    assistants.server = lambda: plain(assistants.search, assistants.fetch, assistants.collections)
    uvicorn.run(api.app, host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    main(int(sys.argv[1]), sys.argv[2:])
