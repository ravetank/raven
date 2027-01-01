"""Your own settings live in a file that an update never touches, and a wrong value is named and never used."""

import os
import subprocess
import sys

import pytest

from config import own, settings
from tests.conftest import ROOT

KNOWN = vars(settings)


@pytest.fixture
def file(tmp_path):
    return tmp_path / "data" / "settings.toml"


def start(home, code="from config import settings as s; print(s.ANSWER_MODEL, s.TEMPERATURE, s.RAW_DIR, s.API_KEY)", **environment):
    return subprocess.run([sys.executable, "-X", "utf8", "-c", code], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=60,
                          env={**os.environ, "PROOFCROW_HOME": str(home), **environment})


def test_your_own_values_win(file):
    own.save(file, {"ANSWER_MODEL": "qwen3 “big”", "TEMPERATURE": 1, "API_KEY": "from the file"}, KNOWN)
    done = start(file.parent)
    assert done.stdout.split() == ["qwen3", "“big”", "1.0", str(file.parent.resolve() / "raw"), "from", "the", "file"], done.stderr


def test_a_variable_with_the_first_name_is_named_and_not_read(file):
    """Proofcrow was called Raven before, and somebody may still have its variables."""
    said = start(file.parent, RAVEN_API_KEY="old one")
    assert said.returncode == 0 and "old one" not in said.stdout + said.stderr
    assert "doesn't read RAVEN_API_KEY from the environment any more. Its name is PROOFCROW_API_KEY now." in said.stderr
    both = start(file.parent, RAVEN_API_KEY="old one", PROOFCROW_API_KEY="new one")
    assert "new one" in both.stdout and "RAVEN" not in both.stderr


def test_the_environment_wins_for_one_run(file):
    own.save(file, {"API_KEY": "from the file"}, KNOWN)
    assert start(file.parent, PROOFCROW_API_KEY="from outside").stdout.endswith("from outside\n")


@pytest.mark.parametrize("line, said", [
    ("TEMPERATURE = 'hot'", "TEMPERATURE is a number"), ("API_PORT = 80.5", "API_PORT is a whole number"),
    ("GUIDED_SEARCH = 1", "GUIDED_SEARCH is true or false"), ("API_PORT = true", "API_PORT is a number"),
    ("CHUNK_SIZE = -1", "can't be less than 0"), ("TEMPERATURE = nan", "TEMPERATURE is a number"),
    ("ANSWER_MODEL = 3", "ANSWER_MODEL is text"), ("RESEARCH_WITHOUT = 'a.com'", "is a list"),
    ("RESEARCH_WITHOUT = [1]", "holds text"), ("RESEARCH_MODEL_PRICE = [1]", "holds 2 numbers"),
    ("ANSWER_OPTIONS = 'fast'", "holds names with values"),
    ("API_PORT = 99999", "a number from 1 to 65535"), ("CHUNK_SIZE = 3", "a number from 50"),
    ("TEMPERATURE 0.5", "can't read"),
    ("ANSWER_SERVER_URL = 'localhost:5000/v1'", "Did you mean http://localhost:5000/v1?"), ("OLLAMA_BASE_URL = 'http://['", "begins with http://"),
    ("ANSWER_SERVER_URL = 'http://pc:port/v1'", "begins with http://"), ("PUBLIC_ADDRESS = 'my own pc'", "begins with http://"),
])
def test_a_wrong_line_is_named_and_proofcrow_does_not_start(file, line, said):
    file.parent.mkdir()
    file.write_text(f"EMBED_MODEL = 'fine'\n{line}\n", "utf-8")
    done = start(file.parent)
    assert done.returncode and said in done.stderr and "Traceback" not in done.stderr and "settings.toml" in done.stderr


@pytest.mark.parametrize("line, said", [
    ("TEMPRATURE = 0.5", "there is no setting TEMPRATURE"), ("ANSWER_MODLE = 'x'", "Did you mean ANSWER_"), ("DATA_DIR = '/tmp'", "there is no setting DATA_DIR"),
])
def test_an_unknown_line_is_named_and_left_aside(file, line, said):
    """After going back to an older Proofcrow there can be settings that it doesn't have yet."""
    file.parent.mkdir()
    file.write_text(f"ANSWER_MODEL = 'fine'\n{line}\n", "utf-8")
    done = start(file.parent)
    assert done.returncode == 0 and done.stdout.startswith("fine") and said in done.stderr


def test_a_wrong_line_can_be_put_right_with_the_command(file):
    file.parent.mkdir()
    file.write_text("TEMPERATURE = 'hot'\nAPI_PORT = 0\n", "utf-8")

    def proofcrow(*words):
        return subprocess.run([sys.executable, "-m", "app.cli", *words], capture_output=True, text=True, cwd=ROOT, timeout=60, env=os.environ | {"PROOFCROW_HOME": str(file.parent)})

    assert "proofcrow set NAME --default" in proofcrow("collections").stderr
    assert proofcrow("set", "TEMPERATURE", "0.4").returncode == 0 and proofcrow("set", "API_PORT", "--default").returncode == 0
    assert own.read(file) == {"TEMPERATURE": 0.4} and proofcrow("collections").returncode == 0


def test_a_change_keeps_everything_else_in_the_file(file):
    file.parent.mkdir()
    file.write_text("# mine\nTEMPERATURE = 0.5  # calm\nANSWER_MODEL = 'a'\n", "utf-8")
    own.save(file, {"ANSWER_MODEL": "b", "GUIDED_SEARCH": False}, KNOWN)
    assert file.read_text("utf-8") == '# mine\nTEMPERATURE = 0.5  # calm\nANSWER_MODEL = "b"\nGUIDED_SEARCH = false\n'
    own.save(file, {"TEMPERATURE": None, "GUIDED_ROUNDS": None}, KNOWN)
    assert own.read(file) == {"ANSWER_MODEL": "b", "GUIDED_SEARCH": False}


def test_a_bad_value_changes_nothing(file):
    own.save(file, {"TEMPERATURE": 0.5}, KNOWN)
    before = file.read_bytes()
    with pytest.raises(own.WrongSetting, match="CHUNK_SIZE"):
        own.save(file, {"TEMPERATURE": 0.7, "CHUNK_SIZE": "big"}, KNOWN)
    assert file.read_bytes() == before


@pytest.mark.parametrize("text", ["RESEARCH_WITHOUT = [\n  'a.com',\n  'b.com',\n]\n", "[ANSWER_OPTIONS]\ntop_p = 0.9\n"])
def test_values_over_several_lines_can_be_changed_too(file, text):
    file.parent.mkdir()
    file.write_text(text, "utf-8")
    own.save(file, {"RESEARCH_WITHOUT": ["c.com"], "ANSWER_MODEL": "x"}, KNOWN)
    now = own.read(file)
    assert now["RESEARCH_WITHOUT"] == ["c.com"] and now["ANSWER_MODEL"] == "x"
    assert ("ANSWER_OPTIONS" in now) == ("ANSWER_OPTIONS" in text)


def test_every_setting_can_be_written_and_read_back(file):
    values = {name: KNOWN[name] for name in own.names(KNOWN) if KNOWN[name] is not None}
    assert len(values) > 70
    own.save(file, values, KNOWN)
    assert {name: own.fitting(name, value, KNOWN) for name, value in own.read(file).items()} == values


def test_a_question_without_a_collection_searches_all_of_them(filled, monkeypatch):
    monkeypatch.setattr(filled.settings, "DEFAULT_COLLECTION", "")
    filled.load()
    said = filled.ask("what is a lorebook trigger key and a silent part", "")
    assert said.status_code == 200
    assert {each["url"].split("/")[3] for each in said.json()["sources"]} >= {"risuai_docs", "audacity_manual"}


def test_without_a_name_the_first_model_that_writes_is_used(filled, monkeypatch):
    monkeypatch.setattr(filled.settings, "ANSWER_MODEL", "")
    filled.load()
    server = sys.modules["app.model_server"]
    client = type("Client", (), {"get": lambda self, url: type("Reply", (), {
        "is_success": True, "json": lambda self: {"data": [{"id": "embeddinggemma-2:270m"}, {"id": "qwen3.5:4b"}]}})()})()
    assert server.first_model(server.ANSWERS, client) == "qwen3.5:4b"
    client.get = lambda url: type("Reply", (), {"is_success": True, "json": lambda self: {"data": [{"id": "bge-m3"}]}})()
    with pytest.raises(server.ProofcrowError, match="no model that writes"):
        server.first_model(server.ANSWERS, client)
    client.get = lambda url: type("Reply", (), {"is_success": False})()
    assert server.first_model(server.ANSWERS, client) == ""
