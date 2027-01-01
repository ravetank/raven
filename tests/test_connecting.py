"""Connecting assistants, chat apps and phones."""

import json
import re
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

HERE = {"base_url": "http://localhost", "client": ("127.0.0.1", 50000)}


@pytest.fixture
def linked(proofcrow, tmp_path, monkeypatch):
    """Proofcrow, and a home folder with two assistants that are installed."""
    from app import api, connecting

    proofcrow.add("synths", {"tern.md": "# Tern 3\n\nThe Tern 3 holds 32 notes at once."})
    proofcrow.write("garden", "beans.md", "# Beans\n\nWater the beans in the morning.")
    proofcrow.ingest.ingest_corpus(proofcrow.raw / "garden", "garden")
    home = tmp_path / "home"
    (home / ".lmstudio").mkdir(parents=True)
    (home / "Claude").mkdir()
    monkeypatch.setattr(Path, "home", lambda: home)
    claude = connecting.ASSISTANTS["claude-desktop"]
    monkeypatch.setitem(connecting.ASSISTANTS, "claude-desktop",
                        connecting.Assistant(claude.key, claude.title, lambda: home / "Claude" / "claude_desktop_config.json", True, claude.after))
    proofcrow.home, proofcrow.connecting = home, connecting
    proofcrow.client = TestClient(api.app, **HERE)
    return proofcrow


def test_an_assistant_is_connected_and_taken_out_again(linked):
    file = linked.home / ".lmstudio" / "mcp.json"
    before = {"mcpServers": {"weather": {"url": "https://weather.example.com/mcp"}}, "theme": "dark", "größe": 3}
    file.write_text("\ufeff" + json.dumps(before, ensure_ascii=False), "utf-8")
    first = linked.client.get("/app/api/connections").json()["assistants"]
    assert [(each["title"], each["connected"]) for each in first] == [("Claude Desktop", False), ("LM Studio", False)]

    done = linked.client.post("/app/api/connections/assistants/lm-studio", json={"connected": True}).json()
    assert "LM Studio" in done["said"] and done["assistants"][1]["connected"]
    after = json.loads(file.read_text("utf-8"))
    assert after["mcpServers"]["proofcrow"] == {"url": "http://127.0.0.1:8765/mcp?as=lm-studio"}
    assert {**after, "mcpServers": {"weather": after["mcpServers"]["weather"]}} == before, "everything else stays"
    assert json.loads(file.with_name("mcp.json.before-proofcrow").read_text("utf-8-sig")) == before

    linked.client.post("/app/api/connections/assistants/lm-studio", json={"connected": False})
    assert json.loads(file.read_text("utf-8")) == before


def test_one_that_starts_a_program_gets_the_command(linked):
    linked.connecting.connect("claude-desktop")
    entry = json.loads((linked.home / "Claude" / "claude_desktop_config.json").read_text("utf-8"))["mcpServers"]["proofcrow"]
    assert entry["args"][-3:] == ["assistant", "--as", "claude-desktop"]
    assert Path(entry["command"]).exists()


@pytest.mark.parametrize("text", ["{ not json", "[1, 2]", '{"mcpServers": []}', '{"mcpServers": {"proofcrow": {"command": "bird-song"}}}'])
def test_a_file_that_cant_be_understood_is_left_alone(linked, text):
    file = linked.home / ".lmstudio" / "mcp.json"
    file.write_text(text, "utf-8")
    refused = linked.client.post("/app/api/connections/assistants/lm-studio", json={"connected": True})
    assert refused.status_code == 409 and str(file) in refused.json()["error"]["message"]
    assert file.read_text("utf-8") == text and list(file.parent.iterdir()) == [file]
    assert linked.client.get("/app/api/connections").status_code == 200


def test_an_assistant_that_isnt_there(linked):
    (linked.home / ".lmstudio").rmdir()
    assert [each["key"] for each in linked.connecting.found()] == ["claude-desktop"]
    assert linked.client.post("/app/api/connections/assistants/lm-studio", json={}).status_code == 404
    assert linked.client.post("/app/api/connections/assistants/../../x", json={}).status_code in (404, 405)


def test_an_assistant_sees_only_what_was_chosen(linked):
    ask = linked.client
    assert ask.put("/app/api/connections/assistants/lm-studio", json={"only": ["garden"]}).status_code == 200
    mine = {"by": "lm-studio"}
    assert [each["name"] for each in ask.get("/v1/collections", params=mine).json()["collections"]] == ["garden"]
    found = ask.post("/v1/search", params=mine, json={"query": "How many notes does the Tern 3 hold?"}).json()["results"]
    assert found and {each["folder"] for each in found} == {"garden"}
    assert ask.post("/v1/search", params=mine, json={"query": "notes", "collection": "synths"}).status_code == 404

    everything = ask.post("/v1/search", json={"query": "How many notes does the Tern 3 hold?"}).json()["results"]
    hidden = next(each["id"] for each in everything if each["folder"] == "synths")
    assert ask.post("/v1/fetch", json={"id": hidden}).status_code == 200
    assert ask.post("/v1/fetch", params=mine, json={"id": hidden}).status_code == 404
    assert ask.post("/v1/fetch", params=mine, json={"id": found[0]["id"]}).status_code == 200

    shown = next(each for each in ask.get("/app/api/connections").json()["assistants"] if each["key"] == "lm-studio")
    assert shown["only"] == ["garden"] and shown["last"]
    assert ask.put("/app/api/connections/assistants/lm-studio", json={"only": []}).status_code == 400
    assert ask.put("/app/api/connections/assistants/lm-studio", json={"only": ["nowhere"]}).status_code == 404
    ask.put("/app/api/connections/assistants/lm-studio", json={"only": None})
    assert len(ask.get("/v1/collections", params=mine).json()["collections"]) == 2


def test_two_of_three_collections_are_searched_together(linked):
    linked.add("kitchen", {"bread.md": "# Bread\n\nThe Tern 3 has no place in the kitchen."})
    linked.connecting.show_only("lm-studio", ["garden", "kitchen"])
    found = linked.client.post("/v1/search", params={"by": "lm-studio"}, json={"query": "Tern 3 beans"}).json()["results"]
    assert {each["folder"] for each in found} == {"garden", "kitchen"}


def test_only_the_person_at_this_computer(linked, monkeypatch):
    from app import access, api

    away = TestClient(api.app, base_url="http://192.168.1.20:8765", client=("192.168.1.30", 50000), headers={"Authorization": f"Bearer {access.get_key()}"})
    seen = away.get("/app/api/connections").json()
    assert seen["assistants"] == [] and seen["by_hand"] is None
    assert away.get("/app/api/connections/phones").status_code == 403
    assert away.post("/app/api/connections/phones/key").status_code == 403
    assert away.post("/app/api/connections/assistants/lm-studio", json={}).status_code == 403
    assert away.put("/app/api/connections/assistants/lm-studio", json={"only": None}).status_code == 403


def test_the_code_for_a_phone_holds_the_address_and_the_key(linked, monkeypatch):
    from app import access
    from config import settings

    shut = linked.client.get("/app/api/connections/phones").json()
    assert not shut["open"] and shut["code"] == []
    monkeypatch.setattr(settings, "API_HOST", "0.0.0.0")
    monkeypatch.setattr(linked.connecting, "on_the_network", lambda: "192.168.1.20")
    told = linked.client.get("/app/api/connections/phones").json()
    assert told["address"] == "http://192.168.1.20:8765/app/" and told["key"] == access.get_key()
    assert told["code"] == linked.connecting.code_for(f"http://192.168.1.20:8765/app/#/key/{told['key']}")
    assert len(told["code"]) == len(told["code"][0]) and set("".join(told["code"])) == {"0", "1"}
    assert re.fullmatch(r"[\w-]{20,200}", told["key"]), "what the page takes from the address"

    fresh = linked.client.post("/app/api/connections/phones/key").json()
    assert fresh["key"] != told["key"] and fresh["key"] == access.get_key()


def test_a_key_of_your_own_isnt_replaced(linked, monkeypatch):
    from app import access
    from app.errors import ProofcrowError

    monkeypatch.setattr(access, "API_KEY", "my own words")
    with pytest.raises(ProofcrowError, match="chose this key yourself"):
        access.new_key()


def test_what_leaves_says_why(linked, monkeypatch):
    from config import settings

    assert linked.client.get("/app/api/connections").json()["leaves"] == []
    monkeypatch.setattr(settings, "SEARCH_SERVICE", "tavily")
    leaving, = linked.client.get("/app/api/connections").json()["leaves"]
    assert leaving == {"what": "The searches of your research", "to": "api.tavily.com", "setting": "SEARCH_SERVICE", "because": "Search service for research"}


def test_what_stays_and_what_the_web_sees(linked, monkeypatch):
    from config import settings

    def told():
        return linked.client.get("/app/api/connections").json()

    for name, url, stays in [("ANSWER_SERVER_URL", "http://127.0.0.1:1/v1", "on this computer"), ("ANSWER_SERVER_URL", "http://192.168.1.20:8080/v1", "in your own network"),
                             ("ANSWER_SERVER_URL", "http://localhost:1/v1", "on this computer"), ("SCAN_SERVER_URL", "http://scanner:8000/v1", "in your own network")]:
        monkeypatch.setattr(settings, name, url)
        assert told()["stays"] == stays and linked.client.get("/app/api/state").json()["stays"] == stays
    assert "the sites that are read see a visit" in told()["on_the_web"] and "SearXNG" not in told()["on_the_web"]
    monkeypatch.setattr(settings, "SEARCH_SERVICE", "searxng")
    assert "search engines get the search words" in told()["on_the_web"]
    monkeypatch.setattr(settings, "OFFLINE", True)
    assert told()["on_the_web"] == ""


def test_the_command(linked, capsys):
    from app import cli

    assert cli.main(["connect"]) == 0
    said = capsys.readouterr().out
    assert 'proofcrow connect "LM Studio"' in said and "http://127.0.0.1:8765/mcp" in said and "claude mcp add" in said
    assert cli.main(["connect", "lm studio", "--only", "garden"]) == 0
    assert "LM Studio is connected" in capsys.readouterr().out
    assert linked.connecting.found()[1]["only"] == ["garden"]
    assert cli.main(["connect", "LM Studio", "--off"]) == 0
    assert not linked.connecting.found()[1]["connected"]
    assert cli.main(["connect", "Nobody"]) == 1


@pytest.mark.skipif(sys.platform == "win32", reason="its makers say where the file is on Windows")
def test_claude_desktop_is_connected_by_hand_on_linux():
    from app import connecting

    assert connecting._claude() is None
