"""The connection for AI assistants: test 34."""

import asyncio
import importlib
import json
import socket
import subprocess
import sys
import threading
import time

import pytest

PAGES = 9


@pytest.fixture
def library(proofcrow):
    proofcrow.add("synths", {"tern.md": "# Tern 2\n\n" + "\n\n".join(
        f"## Chapter {n}\n\n" + f"Chapter {n} of the manual explains part {n} of the Tern 2 at length. " * 25 for n in range(1, PAGES))})
    proofcrow.write("garden", "beans.md", "# Beans\n\nWater the beans in the morning.", {"title": "Beans", "url": "https://garden.example.com/beans", "date": "2025-05-01"})
    proofcrow.ingest.ingest_corpus(proofcrow.raw / "garden", "garden")
    proofcrow.assistants = importlib.import_module("app.assistants")
    return proofcrow


@pytest.fixture
def address(library):
    """Proofcrow as it really runs, on a free port of this computer."""
    import uvicorn

    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(library.api.app, host="127.0.0.1", port=port, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.02)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(10)


def calls(target, *wanted):
    """What an assistant gets that opens one connection and uses these tools."""
    from mcp import Client

    async def work():
        async with Client(target) as client:
            tools = (await client.list_tools()).tools
            return tools, [await client.call_tool(name, given) for name, given in wanted]
    return asyncio.run(work())


# ── what an assistant gets ─────────────────────────────────────────────────────

def test_an_assistant_can_look_around_search_and_read_on(library, address):
    tools, (names, found) = calls(f"{address}/mcp", ("list_collections", {}), ("search", {"query": "water the beans"}))
    assert {tool.name for tool in tools} == {"search", "fetch", "list_collections"}
    assert all(tool.annotations.read_only_hint and tool.output_schema and tool.description for tool in tools)
    assert {each["name"] for each in names.structured_content["collections"]} == {"synths", "garden"}
    beans = next(each for each in found.structured_content["results"] if each["title"] == "Beans")
    assert beans["url"].startswith("https://garden.example.com/beans") and beans["date"] == "2025-05-01" and beans["folder"] == "garden"
    assert "Water the beans" in beans["text"]
    assert "Water the beans" in json.loads(found.content[0].text)["results"][0]["text"] or len(found.content) > 1, "for assistants that only read text"


def test_a_document_can_be_read_to_both_ends(library):
    find, fetch = library.assistants.search, library.assistants.fetch
    middle = next(each for each in find("Chapter 4 of the manual", "synths", 25).results if "Chapter 4 " in each.text)
    shown = fetch(middle.id, 0)
    assert "Chapter 4 " in shown.text and shown.before and shown.after
    parts, before, after = [shown.text], shown.before, shown.after
    while before:
        step = fetch(before, 0)
        parts, before = [step.text, *parts], step.before
    while after:
        step = fetch(after, 0)
        parts, after = [*parts, step.text], step.after
    whole = "\n".join(parts)
    assert [whole.index(f"Chapter {n} of") for n in range(1, PAGES)] == sorted(whole.index(f"Chapter {n} of") for n in range(1, PAGES))
    assert len(fetch(middle.id, 10).text) > len(shown.text)


@pytest.mark.parametrize("name, given, message", [
    ("search", {"query": "beans", "collection": "sinths"}, "There is no collection named 'sinths'"),
    ("search", {"query": "  "}, "Say what to search for"), ("fetch", {"id": "nothing"}, "Search again"),
    ("search", {"query": "beans", "limit": 999}, ""),
])
def test_a_mistake_is_told_in_words_that_help(library, address, name, given, message):
    _, [reply] = calls(f"{address}/mcp", (name, given))
    assert reply.is_error and message in reply.content[0].text


def test_the_same_search_without_an_assistant(library):
    client = library.client()
    found = client.post("/v1/search", json={"query": "water the beans", "collection": "garden"}).json()["results"]
    assert found[0]["title"] == "Beans"
    assert client.post("/v1/fetch", json={"id": found[0]["id"]}).json()["metadata"]["folder"] == "garden"
    assert client.post("/v1/search", json={"query": "x", "collection": "nowhere"}).status_code == 404


def test_facts_from_several_documents_come_along(library, monkeypatch):
    retriever = importlib.import_module("app.retriever")
    sheet = type("Sheet", (), {"as_text": "| Tern 2 | notes | 16 |"})()
    monkeypatch.setattr(retriever.HybridRetriever, "connect", lambda self, *given: [sheet])
    assert "Tern 2 | notes" in library.assistants.search("notes", "synths").facts
    monkeypatch.setattr(library.settings, "CONNECT_FACTS", False)
    assert library.assistants.search("notes", "synths").facts == ""


# ── who gets in ────────────────────────────────────────────────────────────────

def test_the_door_is_closed_to_strangers(library):
    hello = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    with library.client() as client:
        assert client.post("/mcp", json=hello, headers={"Host": "evil.example.com"}).status_code == 401
        assert client.post("/mcp", json=hello, headers={"Origin": "https://evil.example.com"}).status_code == 403


def test_it_opens_again_after_a_restart_and_says_when_it_isnt_open(library):
    assert library.client().post("/mcp", json={}).status_code == 503
    for _ in range(2):
        with library.client() as client:
            assert client.post("/mcp", json={}).status_code != 503


# ── assistants that start a program ────────────────────────────────────────────

def test_a_program_passes_everything_on(library, address, monkeypatch):
    monkeypatch.setenv("PROOFCROW_ADDRESS", address)
    from mcp import StdioServerParameters

    _, (names, found, wrong) = calls(
        StdioServerParameters(command=sys.executable, args=["-m", "app.assistants"], env={"PROOFCROW_ADDRESS": address}, cwd=str(library.settings.BASE_DIR)),
        ("list_collections", {}), ("search", {"query": "water the beans", "collection": "garden"}), ("search", {"query": "x", "collection": "nowhere"}))
    assert {each["name"] for each in names.structured_content["collections"]} == {"synths", "garden"}
    assert found.structured_content["results"][0]["title"] == "Beans"
    assert wrong.is_error and "no collection named 'nowhere'" in wrong.content[0].text


def test_an_assistant_with_a_name_sees_what_was_chosen_for_it(library, address):
    """By address and by program."""
    from mcp import StdioServerParameters

    from app import connecting

    connecting.show_only("lm-studio", ["garden"])
    connecting.show_only("claude-desktop", ["synths"])
    program = StdioServerParameters(command=sys.executable, args=["-m", "app.assistants", "--as", "claude-desktop"], env={"PROOFCROW_ADDRESS": address}, cwd=str(library.settings.BASE_DIR))
    for target, sees in ((f"{address}/mcp?as=lm-studio", "garden"), (program, "synths")):
        _, (names, found, wrong) = calls(target, ("list_collections", {}), ("search", {"query": "water the beans"}),
                                         ("search", {"query": "x", "collection": "synths" if sees == "garden" else "garden"}))
        assert [each["name"] for each in names.structured_content["collections"]] == [sees]
        assert {each["folder"] for each in found.structured_content["results"]} == {sees}
        assert wrong.is_error
    _, (names,) = calls(f"{address}/mcp", ("list_collections", {}))
    assert len(names.structured_content["collections"]) == 2, "one without a name still sees everything"
    assert all(each.get("last") for each in connecting._notes().values())


def test_the_program_says_when_proofcrow_isnt_running(library, monkeypatch):
    monkeypatch.setenv("PROOFCROW_ADDRESS", "http://127.0.0.1:9")
    with pytest.raises(library.assistants.ProofcrowError, match="isn't running"):
        library.assistants._ask("/v1/collections")


def test_the_program_starts_without_loading_the_search(library):
    """An assistant starts it every time, so it has to be quick."""
    heavy = "import sys, app.assistants; print([m for m in ('torch', 'transformers', 'lancedb', 'docling') if m in sys.modules])"
    said = subprocess.run([sys.executable, "-c", heavy], capture_output=True, text=True, cwd=library.settings.BASE_DIR, timeout=60)
    assert said.stdout.strip() == "[]", said.stderr
    assert library.assistants.EVERYTHING == library.store.EVERYTHING
