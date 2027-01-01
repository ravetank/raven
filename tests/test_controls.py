"""Every setting is in the app, in plain words. A value that can't work is never kept, and a key never comes back."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from fastapi.testclient import TestClient

from app import api, controls, restarting, store
from app.errors import ProofcrowError
from config import explained, in_words, own, settings


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "DATA_DIR", tmp_path)
    monkeypatch.setattr(settings, "OWN_FILE", tmp_path / "settings.toml")
    monkeypatch.setattr(store, "embedders", dict)
    monkeypatch.setattr(store, "sizes", dict)
    monkeypatch.setattr("app.library.collections", list)
    return TestClient(api.app, base_url="http://localhost", client=("127.0.0.1", 50000))


def mine():
    return own.read(settings.OWN_FILE)


# ── everything is there, in words ──────────────────────────────────────────────

def test_every_setting_has_its_words():
    """A new setting without a title, an explanation or a place on the screen stops here."""
    there = {each.name for each in explained.read()}
    assert there == set(in_words.TITLES) == own.names(vars(settings))
    numbers = {each.name for each in explained.read() if controls._kind(each) == "number"}
    assert numbers == set(in_words.MORE_AND_LESS), "every number says what more and less of it does"
    assert all(each.text and each.section for each in explained.read())
    assert set(in_words.SIMPLE) | {name for _, _, parts in in_words.JOBS.values() for name in parts.values()} | set(in_words.UNITS) | set(in_words.CHOICES) <= there
    assert {name for name in there if name.endswith("_KEY")} == {parts["key"] for _, _, parts in in_words.JOBS.values() if "key" in parts} | {"API_KEY"}
    assert len({(each.section, each.title) for each in explained.read()}) == len(there), "no two settings of a section share a title"


def test_the_app_gets_all_of_them(app):
    told = app.get("/app/api/settings").json()
    assert [each["name"] for each in told["settings"]] == [each.name for each in explained.read()]
    assert {each["kind"] for each in told["settings"]} == {"secret", "choice", "switch", "number", "long", "address", "text", "numbers", "lines"}
    assert [each["key"] for each in told["jobs"]] == list(in_words.JOBS) and told["waiting"] == 0
    for each in told["settings"]:
        assert not each["changed"]
        if each["choices"]:
            assert each["value"] in [one["value"] for one in each["choices"]], each["name"]


@pytest.mark.parametrize("each", explained.read(), ids=lambda each: each.name)
def test_what_a_field_shows_can_be_saved_as_it_is(app, each):
    shown = controls.as_shown(each.usual)
    again = controls.understood(each.name, shown)
    assert again is None and not each.usual or controls._same(again, each.usual)


# ── keeping ────────────────────────────────────────────────────────────────────

def test_values_are_kept_as_what_they_are(app):
    done = app.post("/app/api/settings", json={"changes": {
        "RERANK_TOP_N": "20", "TEMPERATURE": "0,5", "GUIDED_SEARCH": False, "RESEARCH_WITHOUT": "a.com\n\n b.org ", "ANSWER_OPTIONS": 'reasoning_effort = "low"\ntop_k = 40',
        "RESEARCH_MODEL_PRICE": "0.3, 1.2", "SEARCH_PRICE": "0.01", "ANSWER_SERVER_URL": " http://localhost:5000/v1/ ", "CONTEXT_MAX_TOKENS": "16 000", "SYSTEM_PROMPT": "Be brief.\n"}})
    assert done.status_code == 200, done.text
    assert mine() == {"RERANK_TOP_N": 20, "TEMPERATURE": 0.5, "GUIDED_SEARCH": False, "RESEARCH_WITHOUT": ["a.com", "b.org"], "ANSWER_OPTIONS": {"reasoning_effort": "low", "top_k": 40},
                      "RESEARCH_MODEL_PRICE": [0.3, 1.2], "SEARCH_PRICE": 0.01, "ANSWER_SERVER_URL": "http://localhost:5000/v1", "CONTEXT_MAX_TOKENS": 16000, "SYSTEM_PROMPT": "Be brief.\n"}
    told = done.json()
    assert told["waiting"] == 10 and told["can_undo"]
    assert next(each for each in told["settings"] if each["name"] == "ANSWER_OPTIONS")["value"] == 'reasoning_effort = "low"\ntop_k = 40'


def test_the_usual_value_and_an_empty_field_take_a_line_out(app):
    controls.save({"RERANK_TOP_N": "20", "EMBED_MODEL": "other", "GUIDED_SEARCH": False, "SEARCH_PRICE": "1"})
    controls.save({"RERANK_TOP_N": "10", "EMBED_MODEL": " ", "GUIDED_SEARCH": None, "SEARCH_PRICE": ""})
    assert mine() == {}


@pytest.mark.parametrize("name, said, told", [
    ("RERANK_TOP_N", "180", "This has to be a number from 1 to 100."), ("RERANK_TOP_N", "2.5", "This has to be a whole number."), ("RERANK_TOP_N", "many", "This has to be a number."),
    ("CHUNK_OVERLAP", "300", "This can be half of “Length of a passage” at most, which is 200."), ("ANSWER_SERVER_URL", "localhost:5000", "This has to be an address that begins with http"),
    ("READING_DEVICE", "gpu 1", "a card such as"), ("SEARCH_SERVICE", "google", "one of these"), ("ANSWER_OPTIONS", "low", "one line for each name"),
    ("RESEARCH_MODEL_PRICE", "3", "holds 2 numbers"), ("RESEARCH_LANGUAGES", "English", "short names"), ("ALLOWED_FOLDERS", "/not/there", "folders that are there"),
    ("EMBED_TEXT_FORMAT", "passage:", "{text}"), ("API_HOST", "203.0.113.7", "address of this computer"), ("FACTS_MAX_TOKENS", "9000", "“Room for documents”"),
    ("SEARCH_SERVICE", "searxng", "can't be empty while"), ("ALLOWED_ORIGINS", "chat.example.com", "isn't one"), ("PUBLIC_ADDRESS", "my pc", "begins with http"),
])
def test_a_value_that_cannot_work_is_not_kept(app, name, said, told):
    before = {"GUIDED_SEARCH": False}
    controls.save(before)
    assert app.post("/app/api/settings", json={"changes": {"TEMPERATURE": "0.1", name: said}}).status_code == 400
    reply = app.post("/app/api/settings", json={"changes": {name: said}})
    assert reply.status_code == 400 and told in reply.json()["error"]["message"], reply.text
    assert name not in reply.json()["error"]["message"] and mine() == before


def test_a_port_that_is_taken_is_not_kept(app):
    taken = ThreadingHTTPServer(("127.0.0.1", 0), BaseHTTPRequestHandler)
    try:
        with pytest.raises(ProofcrowError, match="already"):
            controls.save({"API_PORT": str(taken.server_address[1])})
    finally:
        taken.server_close()


def test_the_command_line_is_as_careful(app):
    with pytest.raises(own.WrongSetting, match="one of these"):
        own.save(settings.OWN_FILE, {"SCAN_READER": "best"}, vars(settings))


def test_undo_goes_one_step_back_and_forth(app):
    controls.save({"RERANK_TOP_N": "20"})
    controls.save({"RERANK_TOP_N": "30"})
    app.post("/app/api/settings/undo")
    assert mine() == {"RERANK_TOP_N": 20}
    app.post("/app/api/settings/undo")
    assert mine() == {"RERANK_TOP_N": 30}


def test_reading_again_is_asked_for_after_a_change_of_the_passages(app, monkeypatch):
    monkeypatch.setattr(store, "sizes", lambda: {"synths": 5})
    controls.save({"RERANK_TOP_N": "20"})
    assert controls.stale() == []
    controls.save({"CHUNK_SIZE": "600"})
    assert [(each["name"], each["lost"]) for each in controls.stale()] == [("synths", False)]
    monkeypatch.setattr(store, "embedders", lambda: {"synths": "another"})
    monkeypatch.setattr(store, "collections_with", lambda folder: [folder])
    assert controls.stale()[0]["lost"]


# ── keys ───────────────────────────────────────────────────────────────────────

def test_a_key_never_comes_back(app):
    controls.save({"ANSWER_API_KEY": "sk-very-secret", "SEARCH_API_KEY": "tv-secret"})
    controls.keep_setup("Mine")
    for path in ("settings", "settings/file", "state"):
        text = app.get(f"/app/api/{path}").text
        assert "very-secret" not in text and "tv-secret" not in text
    assert "-secret" not in (settings.DATA_DIR / controls.SETUPS).read_text() and "-secret" not in json.dumps(controls.compare("Mine"))
    one = next(each for each in app.get("/app/api/settings").json()["settings"] if each["name"] == "ANSWER_API_KEY")
    assert one["kept"] and one["value"] == ""


def test_a_key_does_not_follow_to_another_server(app):
    controls.save({"ANSWER_SERVER_URL": "https://one.example.com/v1", "ANSWER_API_KEY": "one"})
    controls.save({"ANSWER_SERVER_URL": "https://one.example.com/v2"})
    assert mine()["ANSWER_API_KEY"] == "one", "the same server"
    assert controls.save({"ANSWER_SERVER_URL": "https://two.example.com/v1"})["forgotten"] == ["Its key"]
    assert "ANSWER_API_KEY" not in mine()
    controls.save({"ANSWER_SERVER_URL": "https://three.example.com/v1", "ANSWER_API_KEY": "three"})
    assert mine()["ANSWER_API_KEY"] == "three"
    controls.save({"SEARCH_SERVICE": "tavily", "SEARCH_API_KEY": "t"})
    controls.save({"SEARCH_SERVICE": "exa"})
    assert "SEARCH_API_KEY" not in mine()


# ── from another device ────────────────────────────────────────────────────────

def test_another_device_cannot_open_the_door_wider(app, monkeypatch):
    monkeypatch.setattr("app.access._refusal", lambda scope: None)
    far = TestClient(api.app, base_url="http://localhost", client=("192.168.1.30", 50000))
    for name, said in (("API_HOST", "0.0.0.0"), ("API_KEY", "mine"), ("ALLOWED_FOLDERS", str(settings.DATA_DIR)), ("KEEP_RUNNING", True)):
        assert far.post("/app/api/settings", json={"changes": {name: said}}).status_code == 403
    assert far.post("/app/api/settings", json={"changes": {"RERANK_TOP_N": "20"}}).status_code == 200
    told = far.get("/app/api/settings").json()
    assert told["file"] == "" and told["autostart"] is None and next(each for each in told["settings"] if each["name"] == "API_PORT")["fixed"]


def test_what_the_environment_sets_is_said(app, monkeypatch):
    monkeypatch.setenv("PROOFCROW_HOST", "0.0.0.0")
    monkeypatch.setattr(settings, "API_HOST", "0.0.0.0")
    one = next(each for each in controls.everything()["settings"] if each["name"] == "API_HOST")
    assert "PROOFCROW_HOST" in one["fixed"] and one["value"] == "0.0.0.0"


# ── setups ─────────────────────────────────────────────────────────────────────

def test_a_setup_says_what_it_would_change_before_it_does(app):
    controls.save({"RERANK_TOP_N": "20", "API_KEY": "door"})
    controls.keep_setup("Mine")
    controls.save({"RERANK_TOP_N": "5", "TEMPERATURE": "1"})
    told = app.post("/app/api/settings/compare", json={"name": "Mine"}).json()
    assert [(each["name"], each["now"], each["then"]) for each in told["changes"]] == [("TEMPERATURE", "1", "0.2"), ("RERANK_TOP_N", "5", "20")] or \
        {(each["name"], each["now"], each["then"]) for each in told["changes"]} == {("TEMPERATURE", "1", "0.2"), ("RERANK_TOP_N", "5", "20")}
    controls.save({each["name"]: each["value"] for each in told["changes"]})
    assert mine() == {"RERANK_TOP_N": 20, "API_KEY": "door"}
    assert controls.compare("Mine")["changes"] == []
    controls.drop_setup("Mine")
    with pytest.raises(ProofcrowError):
        controls.compare("Mine")


@pytest.mark.parametrize("name", controls.READY_MADE)
def test_the_ready_made_setups_can_be_used(app, name):
    controls.save({"ANSWER_MODEL": "mine"})
    changes = {each["name"]: each["value"] for each in controls.compare(name)["changes"]}
    assert changes and "ANSWER_MODEL" not in changes
    controls.save(changes)
    assert controls.compare(name)["changes"] == [] and mine()["ANSWER_MODEL"] == "mine"


def test_a_file_goes_out_and_comes_back(app):
    controls.save({"RERANK_TOP_N": "20", "ANSWER_API_KEY": "sk-1", "API_PORT": "8901", "ANSWER_OPTIONS": "a = 1"})
    text = app.get("/app/api/settings/file").text
    assert "sk-1" not in text and "API_PORT" not in text
    controls.save({"RERANK_TOP_N": None, "ANSWER_OPTIONS": None})
    told = controls.compare(text=text + 'API_KEY = "x"\nNOT_THERE = 1\nTEMPERATURE = 9\n')
    assert {each["name"] for each in told["changes"]} == {"RERANK_TOP_N", "ANSWER_OPTIONS"} and len(told["left_out"]) == 3
    with pytest.raises(ProofcrowError, match="doesn’t hold"):
        controls.compare(text="hello there")


def test_going_back_to_everything_usual_keeps_keys_and_the_door(app):
    controls.save({"RERANK_TOP_N": "20", "ANSWER_API_KEY": "sk", "API_PORT": "8901"})
    assert [each["name"] for each in controls.compare()["changes"]] == ["RERANK_TOP_N"]


# ── trying a server ────────────────────────────────────────────────────────────

@pytest.fixture
def server():
    heard = []

    class Answers(BaseHTTPRequestHandler):
        def _send(self, data):
            body = json.dumps(data).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            heard.append(self.headers.get("Authorization"))
            if self.headers.get("Authorization") != "Bearer right":
                self.send_error(401)
                return
            self._send({"data": [{"id": "writer-b"}, {"id": "Writer-a"}]})

        def do_POST(self):
            heard.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            self._send({"choices": [{"message": {"content": "I am ready."}, "finish_reason": "stop"}]})

        def log_message(self, *_):
            pass

    running = ThreadingHTTPServer(("127.0.0.1", 0), Answers)
    threading.Thread(target=running.serve_forever, daemon=True).start()
    running.heard, running.url = heard, f"http://127.0.0.1:{running.server_address[1]}/v1"
    yield running
    running.shutdown()


def test_the_models_of_a_typed_address_are_listed(app, server):
    path = "/app/api/settings/jobs/ANSWER/models"
    told = app.post(path, json={"changes": {"ANSWER_SERVER_URL": server.url, "ANSWER_API_KEY": "right"}})
    assert told.json() == {"models": ["Writer-a", "writer-b"]}
    controls.save({"ANSWER_SERVER_URL": "https://elsewhere.example.com/v1", "ANSWER_API_KEY": "kept"})
    assert app.post(path, json={"changes": {"ANSWER_SERVER_URL": server.url}}).json()["error"]["message"] == "This server wants a key."
    assert server.heard[-1] is None, "the kept key stays with the server that it is for"
    assert app.post(path, json={"changes": {"ANSWER_SERVER_URL": "http://127.0.0.1:9"}}).status_code == 503


def test_a_choice_is_tried_before_it_is_kept(app, server):
    done = app.post("/app/api/settings/jobs/ANSWER/try", json={"changes": {"ANSWER_SERVER_URL": server.url, "ANSWER_MODEL": "writer-b", "ANSWER_API_KEY": "right"}})
    assert done.json()["works"] and "I am ready." in done.json()["said"], done.text
    assert server.heard[-1]["model"] == "writer-b" and mine() == {}
    done = app.post("/app/api/settings/jobs/FACTS/try", json={"changes": {"FACTS_SERVER_URL": "http://127.0.0.1:9/v1", "FACTS_MODEL": "x"}})
    assert not done.json()["works"] and "answer" in done.json()["said"]
    assert app.post("/app/api/settings/jobs/ANSWER/try", json={"changes": {"API_KEY": "x"}}).status_code == 400


# ── a setting that keeps Proofcrow from starting ───────────────────────────────────

def test_proofcrow_goes_back_to_settings_that_worked(app, monkeypatch, capsys):
    ends, began = [restarting.AGAIN, 1, 0], []

    class Service:
        def __init__(self, command, env, **_):
            began.append((restarting.WENT_BACK in env, mine()))

        def wait(self):
            if len(began) == 1:
                controls.save({"RERANK_TOP_N": "30"})
            return ends[len(began) - 1]

    controls.save({"RERANK_TOP_N": "20"})
    (settings.DATA_DIR / restarting.LAST_GOOD).write_bytes(settings.OWN_FILE.read_bytes())
    monkeypatch.setattr(restarting.subprocess, "Popen", Service)
    assert restarting.look_after() == 0
    assert began == [(False, {"RERANK_TOP_N": 20}), (False, {"RERANK_TOP_N": 30}), (True, {"RERANK_TOP_N": 20})]
    assert (settings.DATA_DIR / "settings.refused.toml").exists() and "goes on with the ones before" in capsys.readouterr().err
