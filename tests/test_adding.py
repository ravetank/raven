"""Adding a folder of your own, and adding it again after a change."""

import importlib
import json
import os
import random
import re
import socket
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def mine(proofcrow, tmp_path, monkeypatch):
    """A folder with documents, and a stand-in for the page readers."""
    proofcrow.adding = importlib.reload(importlib.import_module("app.adding"))
    proofcrow.read = []

    def process_file(path, out):
        proofcrow.read.append(path.name)
        words = path.read_text("utf-8", "replace")
        if "damaged" in words:
            raise ValueError("it is damaged")
        if not words.strip():
            return None
        out.write_text(words, "utf-8")
        out.with_name(f"{out.stem}.pages.json").write_text("{}")
        out.with_name(f"{out.stem}.original{path.suffix}").write_text(words)
        return out

    monkeypatch.setattr(proofcrow.adding.preprocess, "process_file", process_file)
    monkeypatch.setattr(proofcrow.adding.reading, "get_ready", lambda: None)
    proofcrow.folder = tmp_path / "My Synths"
    (proofcrow.folder / "manuals").mkdir(parents=True)
    (proofcrow.folder / "notes.md").write_text("# Notes\n\nThe filter whistles above noon.", "utf-8")
    (proofcrow.folder / "manuals/fantom.pdf").write_text("Hold SHIFT and press SCENE to save.", "utf-8")
    return proofcrow


def texts(proofcrow, name="my_synths"):
    return sorted(p.text for p in proofcrow.passages(name))


def test_a_folder_becomes_a_collection(mine):
    done = mine.adding.add(mine.folder)
    assert (done.collection, done.new, done.passages) == ("my_synths", 2, 2)
    assert any("SCENE to save" in text for text in texts(mine)) and any("whistles" in text for text in texts(mine))
    assert sorted(p.name for p in mine.folder.rglob("*") if p.is_file()) == ["fantom.pdf", "notes.md"], "your folder stays as it is"


def test_only_what_changed_is_read_again(mine):
    mine.adding.add(mine.folder)
    (mine.folder / "notes.md").write_text("# Notes\n\nThe filter was replaced.", "utf-8")
    (mine.folder / "new.pdf").write_text("A new manual.", "utf-8")
    mine.read.clear()
    done = mine.adding.add(mine.folder)
    assert (done.new, done.unchanged) == (2, 1) and mine.read == ["new.pdf"]
    assert any("was replaced" in text for text in texts(mine)) and not any("whistles" in text for text in texts(mine))


def test_what_is_gone_from_your_folder_goes_from_the_collection(mine):
    mine.adding.add(mine.folder)
    (mine.folder / "manuals/fantom.pdf").unlink()
    done = mine.adding.add(mine.folder)
    assert done.gone == 1 and done.passages == 1
    assert not list((mine.raw / "my_synths/manuals").iterdir()), "its pages and its copy are gone too"


def test_two_folders_in_one_collection_keep_out_of_each_others_way(mine, tmp_path):
    other = tmp_path / "Other"
    other.mkdir()
    (other / "notes.md").write_text("# Other\n\nThe belt needs oil.", "utf-8")
    mine.adding.add(mine.folder, "gear")
    mine.adding.add(other, "gear")
    assert len(texts(mine, "gear")) == 3
    mine.adding.add(mine.folder, "gear")
    assert len(texts(mine, "gear")) == 3
    (other / "notes.md").unlink()
    (other / "more.md").write_text("# More\n\nThe pump is quiet.", "utf-8")
    assert mine.adding.add(other, "gear").gone == 1 and len(texts(mine, "gear")) == 3


def test_a_manual_and_its_picture_of_the_same_name_both_count(mine):
    (mine.folder / "manuals/fantom.png").write_text("A photo of the panel.", "utf-8")
    assert mine.adding.add(mine.folder).passages == 3


def test_a_file_that_gets_a_namesake_later_is_not_there_twice(mine):
    (mine.folder / "manuals/panel.txt").write_text("The panel has eight knobs.", "utf-8")
    mine.adding.add(mine.folder)
    (mine.folder / "manuals/panel.png").write_text("A photo of the panel.", "utf-8")
    assert mine.adding.add(mine.folder).passages == 4 and len(texts(mine)) == 4
    done = mine.adding.add(mine.folder)
    assert (done.new, done.unchanged, done.passages) == (0, 4, 4)


def test_a_file_added_alone_does_not_replace_its_namesake(mine):
    (mine.folder / "fantom.txt").write_text("My own notes on the fantom.", "utf-8")
    (mine.folder / "fantom.pdf").write_text("The whole manual.", "utf-8")
    mine.adding.add(mine.folder / "fantom.pdf", "gear")
    mine.adding.add(mine.folder / "fantom.txt", "gear")
    assert len(texts(mine, "gear")) == 2
    assert mine.adding.add(mine.folder, "gear").passages == 4 and len(texts(mine, "gear")) == 4
    assert mine.adding.add(mine.folder / "fantom.pdf", "gear").unchanged == 1


def test_a_folder_that_moves_house_is_still_the_same(mine, tmp_path):
    mine.adding.add(mine.folder, "gear")
    mine.read.clear()
    (tmp_path / "new house").mkdir()
    moved = mine.folder.rename(tmp_path / "new house" / "Synths")
    done = mine.adding.add(moved, "gear")
    assert (done.new, done.unchanged, done.passages) == (0, 2, 2) and mine.read == []
    (moved / "notes.md").unlink()
    assert mine.adding.add(moved, "gear").passages == 1, "and it is known where it came from"


def test_documents_whose_files_are_gone_can_be_taken_out(mine, tmp_path):
    mine.adding.add(mine.folder, "gear")
    mine.folder.rename(tmp_path / "elsewhere")
    other = tmp_path / "Other"
    other.mkdir()
    (other / "belt.md").write_text("# Belt\n\nThe belt needs oil.", "utf-8")
    done = mine.adding.add(other, "gear")
    assert done.passages == 3 and len(done.lost) == 2 and "proofcrow remove gear --missing" in mine.adding.say_it(done)
    assert mine.adding.drop_missing("gear") == 2 and len(texts(mine, "gear")) == 1 and mine.adding.missing("gear") == {}


def test_three_of_a_name_from_three_folders_are_three(mine, tmp_path):
    for n in range(3):
        folder = tmp_path / str(n) / "Shared"
        folder.mkdir(parents=True)
        (folder / "read me.md").write_text(f"# Number {n}\n\nThis is read-me number {n}.", "utf-8")
        mine.adding.add(folder, "gear")
    assert len(texts(mine, "gear")) == 3


def test_a_file_that_is_moved_away_meanwhile_does_not_stop_the_rest(mine, monkeypatch):
    real = mine.adding._files

    def files(*given):
        found = real(*given)
        (mine.folder / "manuals/fantom.pdf").unlink()
        return found

    monkeypatch.setattr(mine.adding, "_files", files)
    done = mine.adding.add(mine.folder)
    assert done.passages == 1 and "fantom.pdf" in done.failed[0]


def test_damaged_empty_and_foreign_files_are_named(mine):
    (mine.folder / "bad.pdf").write_text("damaged", "utf-8")
    (mine.folder / "empty.pdf").write_text("", "utf-8")
    (mine.folder / "song.mp3").write_text("la", "utf-8")
    (mine.folder / ".hidden.md").write_text("secret", "utf-8")
    done = mine.adding.add(mine.folder)
    said = mine.adding.say_it(done)
    assert done.passages == 2 and "bad.pdf: it is damaged" in said and "empty.pdf: no text found" in said and "song.mp3" in said
    assert not any("secret" in text for text in texts(mine))


def test_a_file_that_breaks_later_keeps_its_old_text(mine):
    mine.adding.add(mine.folder)
    (mine.folder / "manuals/fantom.pdf").write_text("damaged", "utf-8")
    done = mine.adding.add(mine.folder)
    assert done.failed and done.gone == 0 and any("SCENE to save" in text for text in texts(mine))


def test_a_link_out_of_the_folder_is_not_followed(mine, tmp_path):
    (tmp_path / "private.md").write_text("# Private\n\nmy secret", "utf-8")
    try:
        (mine.folder / "link.md").symlink_to(tmp_path / "private.md")
    except OSError:
        pytest.skip("links need a right that this account doesn't have")
    mine.adding.add(mine.folder)
    assert not any("my secret" in text for text in texts(mine))


@pytest.mark.parametrize("what, said", [("nowhere", "nothing at"), ("raw", "belongs to Proofcrow"), ("empty", "nothing in"), ("all", "all collections")])
def test_what_cannot_be_added_says_why(mine, tmp_path, what, said):
    (tmp_path / "empty").mkdir()
    where = {"raw": mine.raw / "x", "all": mine.folder}.get(what, tmp_path / what)
    if what == "raw":
        where.mkdir()
    with pytest.raises(mine.adding.ProofcrowError, match=said):
        mine.adding.add(where, "all" if what == "all" else "")


def test_one_file_can_be_added_too(mine):
    done = mine.adding.add(mine.folder / "notes.md", "bits")
    assert done.passages == 1 and json.loads((mine.raw / "bits/.added.json").read_text()).keys() == {"notes.md"}


@pytest.mark.parametrize("seed", range(3))
def test_after_anything_you_do_the_collection_holds_what_your_folders_hold(mine, tmp_path, seed):
    """Files are written, changed, renamed, moved and deleted at random, and added as folders or one by one."""
    chance, count = random.Random(seed), 0
    folders = [tmp_path / "A", tmp_path / "B" / "A"]
    for folder in folders:
        folder.mkdir(parents=True)
    names = [f"{part}{stem}.{kind}" for part in ("", "deep/") for stem in ("one", "Two") for kind in ("md", "txt", "pdf", "png")]
    known: dict[Path, str] = {}  # what was in each file when it was last added
    moved: set[str | None] = set()
    for _ in range(14):
        for _ in range(chance.randint(1, 4)):
            there = [file for folder in folders for file in folder.rglob("*") if file.is_file()]
            what, file = chance.choice(["write", "write", "write", "rename", "delete"]), chance.choice(folders) / chance.choice(names)
            file.parent.mkdir(exist_ok=True)
            if what == "write" or not there:
                count += 1
                file.write_text(f"This is text number {count} of many. {'x' * count}", "utf-8")
            elif what == "rename":
                old = chance.choice(there)
                moved.add(known.get(old))  # it is one document from now on, wherever it is added
                old.replace(file)
            else:
                chance.choice(there).unlink()
        folder = chance.choice(folders)
        there = [file for file in folder.rglob("*") if file.is_file()]
        given = chance.choice(there) if there and chance.random() < 0.3 else folder
        if given == folder and not there and not any(folder in file.parents for file in known):
            continue
        mine.adding.add(given, "gear")
        known = {file: text for file, text in known.items() if not (file == given or given in file.parents)}
        known |= {file: file.read_text("utf-8") for file in ([given] if given != folder else there)}
        held = sorted(re.search(r"number (\d+) of", text)[1] for text in texts(mine, "gear"))
        wished = sorted(re.search(r"number (\d+) of", text)[1] for file, text in known.items() if file.exists() or folder not in file.parents)
        may_go = {re.search(r"number (\d+) of", text)[1] for text in moved if text}
        assert set(wished) <= set(held) | may_go, "nothing is lost"
        inside = [re.search(r"number (\d+) of", file.read_text("utf-8"))[1] for file in there] if given == folder else []
        assert all(0 < held.count(number) <= wished.count(number) for number in inside), "and nothing is there more often than it should be"


# ── the command ────────────────────────────────────────────────────────────────

@pytest.fixture
def cli(mine, monkeypatch):
    module = importlib.reload(importlib.import_module("app.cli"))
    monkeypatch.setattr(module, "_health", lambda deep=False: None)
    return module


def test_from_a_folder_to_a_cited_answer(cli, mine, capsys):
    mine.model.answer = "Hold SHIFT and press SCENE [1]."
    assert cli.main(["add", str(mine.folder)]) == 0
    assert cli.main(["ask", "how do I save a scene?", "--in", "my_synths"]) == 0
    said = capsys.readouterr().out
    assert "'my_synths' now holds 2 passages" in said and "Hold SHIFT and press SCENE [" in said and "fantom" in said
    assert cli.main(["collections"]) == 0 and "my_synths: 2 passages" in capsys.readouterr().out


def test_asking_too_early_or_in_the_wrong_place(cli, mine, capsys):
    assert cli.main(["ask", "anything?"]) == 1 and "proofcrow add FOLDER" in capsys.readouterr().out
    mine.adding.add(mine.folder)
    assert cli.main(["ask", "anything?", "--in", "nowhere"]) == 1 and "There are: my_synths" in capsys.readouterr().out


def test_settings_from_the_command_line(cli, mine, capsys):
    assert cli.main(["set", "temperature", "0.7"]) == 0 and cli.main(["set", "GUIDED_SEARCH", "False"]) == 0
    assert cli.main(["set", "RESEARCH_WITHOUT", "['a.com']"]) == 0 and cli.main(["set", "ANSWER_API_KEY", "s3cret"]) == 0
    capsys.readouterr()
    assert cli.main(["set"]) == 0
    said = capsys.readouterr().out
    assert "TEMPERATURE = 0.7" in said and "GUIDED_SEARCH = false" in said and '["a.com"]' in said and "s3cret" not in said
    assert cli.main(["set", "TEMPERATURE", "warm"]) == 1 and "is a number" in capsys.readouterr().err
    assert cli.main(["set", "TEMPRATURE"]) == 1 and "there is no setting" in capsys.readouterr().err
    assert cli.main(["set", "TEMPERATURE", "--default"]) == 0
    assert "TEMPERATURE" not in mine.settings.OWN_FILE.read_text("utf-8")
    capsys.readouterr()
    assert cli.main(["set", "SEARCH_PRICE"]) == 0 and "nothing" in capsys.readouterr().out


def test_removing_a_collection_asks_first(cli, mine, monkeypatch, capsys):
    cli.main(["add", str(mine.folder), "--to", "manuals"])
    assert cli.main(["remove", "manuals"]) == 1 and "Nothing was removed" in capsys.readouterr().out, "nobody is there to say yes"
    asked = importlib.import_module("app.setting_up")
    monkeypatch.setattr(asked, "ask", lambda question, usual: usual is False)
    before = sorted(path.name for path in mine.folder.rglob("*"))
    assert cli.main(["remove", "manuals"]) == 0
    said = capsys.readouterr().out
    assert "Proofcrow's own copy" in said and "'manuals' is gone" in said and sorted(path.name for path in mine.folder.rglob("*")) == before
    assert cli.main(["remove", "manuals"]) == 1 and "There is no collection" in capsys.readouterr().out


def test_a_taken_port_is_named_before_anything_starts(cli, monkeypatch, capsys):
    with socket.create_server(("127.0.0.1", 0)) as other:
        port = other.getsockname()[1]
        monkeypatch.setattr(cli.settings, "API_PORT", port)
        assert cli.main(["start"]) == 1
    assert f"proofcrow set API_PORT {port + 1}" in capsys.readouterr().err


def test_removing_only_what_is_missing(cli, mine, capsys):
    cli.main(["add", str(mine.folder), "--to", "manuals"])
    assert cli.main(["remove", "manuals", "--missing"]) == 0 and "is where it was" in capsys.readouterr().out
    (mine.folder / "notes.md").unlink()
    assert cli.main(["remove", "manuals", "--missing"]) == 1 and "notes.md" in capsys.readouterr().out
    assert cli.main(["remove", "manuals", "--missing", "--yes"]) == 0 and "1 documents are gone" in capsys.readouterr().out


def test_the_collectors_run_in_your_own_folder(cli, monkeypatch, tmp_path):
    (tmp_path / "app").mkdir()
    (tmp_path / "app" / "__init__.py").write_text("raise RuntimeError('not a part of Proofcrow')")
    (tmp_path / "plugins.txt").write_text("# nothing yet")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PROOFCROW_HOME", str(tmp_path / "home"))
    ran = []
    real = cli.subprocess.run
    monkeypatch.setattr(cli.subprocess, "run", lambda *a, **k: ran.append(real(*a, **k, capture_output=True, text=True)) or ran[-1])
    assert cli.main(["plugins", "--input", "plugins.txt", "--dry-run"]) == 0, ran[-1].stderr
    assert "Found 0 plugins in plugins.txt" in ran[-1].stdout and str(tmp_path / "home") in ran[-1].stdout


@pytest.mark.parametrize("words", [["-m", "batch_scraper", "--input", "plugins.txt", "--dry-run"], ["-m", "app.cli", "status"], ["-m", "benchmark", "--help"]])
def test_every_command_can_say_all_it_says_into_a_file(words, tmp_path):
    """Windows gives a file or another program an encoding that lacks ✓ and ─, which used to stop the command."""
    (tmp_path / "plugins.txt").write_text("# nothing yet")
    env = os.environ | {"PYTHONIOENCODING": "cp1252", "PYTHONPATH": str(ROOT), "PROOFCROW_HOME": str(tmp_path / "home")}
    env.pop("PYTHONUTF8", None)
    ran = subprocess.run([sys.executable, "-P", *words], capture_output=True, cwd=tmp_path, env=env)
    assert b"UnicodeEncodeError" not in ran.stderr, ran.stderr.decode("utf-8")
    ran.stdout.decode("utf-8")
    assert ran.returncode in (0, 1) and ran.stdout


def test_status_names_what_is_missing(cli, mine, capsys):
    assert cli.main(["status"]) == 1
    assert "proofcrow add FOLDER" in capsys.readouterr().out


def test_a_full_disk_is_an_answer_and_not_a_traceback(cli, mine, monkeypatch, capsys):
    def full(*_):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(mine.adding, "write_whole", full)
    assert cli.main(["add", str(mine.folder)]) == 1 and "No space left on device" in capsys.readouterr().err


def test_a_wrong_folder_is_an_answer_and_not_a_traceback(cli, capsys):
    assert cli.main(["add", "/nowhere/at/all"]) == 1 and "nothing at" in capsys.readouterr().err


# ── setting up ─────────────────────────────────────────────────────────────────

@pytest.fixture
def new_pc(proofcrow, monkeypatch):
    module = importlib.reload(importlib.import_module("app.setting_up"))
    proofcrow.setup, proofcrow.said, proofcrow.pulled = module, [], []
    proofcrow.running = []
    monkeypatch.setattr(module, "look_around", lambda: proofcrow.running)
    monkeypatch.setattr(module, "pull", lambda name, say: proofcrow.pulled.append(name) or True)
    monkeypatch.setattr(module, "memory_of_card", lambda: 24)
    proofcrow.with_room = module.with_room
    monkeypatch.setattr(module, "with_room", lambda name, say: name)
    proofcrow.go = lambda **k: module.set_up(say=proofcrow.said.append, **k)
    return proofcrow


def own(proofcrow):
    return importlib.import_module("config.own").read(proofcrow.settings.OWN_FILE)


def test_setup_with_a_loaded_model_uses_it(new_pc):
    new_pc.running = [new_pc.setup.Running("Ollama", "http://o/v1", ["qwen3.5:4b"]), new_pc.setup.Running("TabbyAPI", "http://t/v1", ["big"])]
    assert new_pc.go() and own(new_pc) == {"ANSWER_SERVER_URL": "http://t/v1", "ANSWER_MODEL": ""}


def test_setup_with_ollama_takes_the_largest_or_fetches_one(new_pc):
    ollama = new_pc.setup.Running("Ollama", "http://o/v1", ["qwen3.5:4b", "qwen3.8:27b", "qwen3.5:9b"])
    new_pc.running = [ollama]
    assert new_pc.go() and own(new_pc)["ANSWER_MODEL"] == "qwen3.8:27b"
    ollama.models = []
    assert not new_pc.go(), "nobody said yes"
    assert new_pc.go(yes=True) and new_pc.pulled == ["qwen3.8:27b"]


def test_without_a_card_the_model_answers_without_thinking_first(new_pc, monkeypatch):
    new_pc.running = [new_pc.setup.Running("Ollama", "http://o/v1", ["qwen3.5:2b"])]
    assert new_pc.go() and "ANSWER_OPTIONS" not in own(new_pc), "a card of 24 GB can think"
    monkeypatch.setattr(new_pc.setup, "memory_of_card", lambda: 0)
    assert new_pc.go() and own(new_pc)["ANSWER_OPTIONS"] == {"reasoning_effort": "none"} and "thinking is off" in "".join(new_pc.said)
    new_pc.settings.OWN_FILE.write_text("ANSWER_OPTIONS = {}\n")
    assert new_pc.go() and own(new_pc)["ANSWER_OPTIONS"] == {}, "your own choice stays"


@pytest.mark.parametrize("name, parameters, status, becomes", [
    ("qwen3.5:4b", "", 200, "proofcrow-qwen3.5:4b"),
    ("hf.co/someone/model:Q4", "stop  <end>\nnum_ctx     4096", 200, "proofcrow-model:Q4"),
    ("proofcrow-qwen3.5:4b", "num_ctx     16384", 200, "proofcrow-qwen3.5:4b"),
    ("mine", "num_ctx     32768", 200, "mine"),     # your own choice of more stays
    ("qwen3.5:4b", "", 500, "qwen3.5:4b"),
])
def test_a_model_in_ollama_gets_room_to_read(new_pc, monkeypatch, name, parameters, status, becomes):
    sent = []

    def post(url, json, **_):
        sent.append((url.rpartition("/")[2], json))
        made = status if url.endswith("create") else 200
        return SimpleNamespace(is_success=made == 200, text="no room on the disk", json=lambda: {"parameters": parameters})

    monkeypatch.setattr(new_pc.setup.httpx, "post", post)
    assert new_pc.with_room(name, new_pc.said.append) == becomes
    if becomes != name:
        assert sent[-1] == ("create", {"model": becomes, "from": name, "parameters": {"num_ctx": 16384}, "stream": False})
    assert bool(new_pc.said) == (status == 500)


def test_setup_without_ollama_says_where_to_get_it(new_pc):
    assert not new_pc.go() and "https://ollama.com/download" in "".join(new_pc.said) and not new_pc.settings.OWN_FILE.exists()


def test_setup_fetches_the_model_that_searches(new_pc):
    new_pc.ollama.models = ("other",)
    new_pc.running = [new_pc.setup.Running("Ollama", "http://o/v1", ["qwen3.5:4b"])]
    assert new_pc.go(yes=True) and new_pc.pulled == [new_pc.settings.EMBED_MODEL]


@pytest.mark.parametrize("memory, name", [(24, "qwen3.8:27b"), (12, "qwen3.5:9b"), (6, "qwen3.5:4b"), (0, "qwen3.5:2b")])
def test_the_suggested_model_fits_the_card(new_pc, monkeypatch, memory, name):
    monkeypatch.setattr(new_pc.setup, "memory_of_card", lambda: memory)
    assert new_pc.setup.suggested()[0] == name


def test_looking_around_finds_what_answers(proofcrow, monkeypatch):
    module = importlib.reload(importlib.import_module("app.setting_up"))
    replies = {"http://localhost:5000/v1/models": (401, {}), "http://localhost:1234/v1/models": (200, {"data": [{"id": "bge-m3"}, {"id": "gemma"}]}),
               "http://localhost:8080/v1/models": (200, ["what?"])}

    def get(url, **_):
        if url not in replies:
            raise module.httpx.ConnectError("nobody")
        status, said = replies[url]
        return SimpleNamespace(status_code=status, is_success=status == 200, json=lambda: said)

    monkeypatch.setattr(module.httpx, "get", get)
    assert [(each.name, each.models, each.wants_key) for each in module.look_around()] == [("TabbyAPI", [], True), ("LM Studio", ["gemma"], False)]
