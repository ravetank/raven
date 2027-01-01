"""Proofcrow's own app: what its pages ask for, from the first question to a removed collection that comes back."""

import json
import time
from pathlib import Path

import pytest

REPLY = "Noise reduction needs a noise profile [1]."


def news(reply) -> list[dict]:
    assert reply.status_code == 200, reply.text
    return [json.loads(line) for line in reply.text.splitlines() if line != "{}"]


def ask(client, question="What does noise reduction need?", collection="audacity_manual", **more) -> list[dict]:
    return news(client.post("/app/api/ask", json={"question": question, "collection": collection, **more}))


def wait_for(client, job: dict, state: str = "done") -> dict:
    for _ in range(200):
        now = next(each for each in client.get("/app/api/jobs").json()["jobs"] if each["id"] == job["id"])
        if now["state"] == state:
            return now
        assert now["state"] not in ("done", "failed", "stopped"), now
        time.sleep(.05)
    raise AssertionError(now)


@pytest.fixture
def app(filled):
    filled.model.answer = REPLY
    with filled.client() as client:
        yield client


def test_an_answer_tells_what_it_does_and_is_kept(app, filled):
    told = ask(app)
    kinds = [each["kind"] for each in told]
    assert kinds[0] == "begun" and kinds[-1] == "over"
    assert "found" in kinds and "words" in kinds
    over = told[-1]["about"]
    assert over["state"] == "whole" and "noise profile" in over["answer"]
    assert over["citations"][0]["number"] == 1 and over["sources"][0]["file"]
    kept = app.get(f"/app/api/conversations/{told[0]['conversation']}").json()
    assert kept["turns"][0]["question"] == "What does noise reduction need?" and kept["turns"][0]["citations"]


# ── answers ────────────────────────────────────────────────────────────────────

def test_a_follow_up_goes_on_in_the_same_conversation(app, filled):
    first = ask(app)[0]
    second = ask(app, "And where from?", conversation=first["conversation"], before=[{"question": "What does noise reduction need?", "answer": REPLY}])
    assert second[0]["conversation"] == first["conversation"] and second[0]["number"] == 2
    assert "What does noise reduction need?" in filled.model.last_text
    again = ask(app, "And where from exactly?", conversation=first["conversation"], again=2)
    assert again[0]["number"] == 2
    kept = app.get(f"/app/api/conversations/{first['conversation']}").json()
    assert [turn["question"] for turn in kept["turns"]] == ["What does noise reduction need?", "And where from exactly?"]


def test_a_failure_is_told_and_kept(app, filled):
    filled.model.mode = "error"
    told = ask(app)
    over = told[-1]["about"]
    assert over["state"] == "failed" and over["problem"]["message"] and over["sources"], "what was found is there all the same"
    assert app.get(f"/app/api/conversations/{told[0]['conversation']}").json()["turns"][0]["state"] == "failed"


def test_nothing_is_kept_when_that_is_off(app, filled, monkeypatch):
    monkeypatch.setattr(filled.settings, "REMEMBER_CONVERSATIONS", False)
    told = ask(app)
    assert told[0]["kept"] is False and told[-1]["about"]["state"] == "whole"
    assert app.get("/app/api/conversations").json()["count"] == 0


def test_a_stop_keeps_what_was_written(filled):
    from app.answering import Answering

    filled.model.answer, filled.model.piece_delay = "A word and another. " * 200, .01
    work = Answering("What does noise reduction need?", "audacity_manual")
    for piece in work.news():
        if piece.get("kind") == "words":
            work.stop()
        if piece.get("kind") == "over":
            assert piece["about"]["state"] == "stopped" and 0 < len(piece["about"]["answer"]) < 2000


@pytest.mark.parametrize("question, collection, code", [("  ", "audacity_manual", 400), ("a", "gone", 404), ("", "audacity_manual", 400)])
def test_questions_that_cant_be_asked(app, question, collection, code):
    assert app.post("/app/api/ask", json={"question": question, "collection": collection}).status_code == code


def test_leaving_a_sentence_out():
    from app.answering import without

    text = "First [1]. Second goes too far [2]. Third [1].\n\n- Alone on its line [3].\n- Last [1].\n\n`x[2]`"
    citations = [{"number": n} for n in (1, 2, 1, 3, 1)]
    weak = [{"start": text.index("Second"), "end": text.index(" Third")}, {"start": text.index("Alone"), "end": text.index("\n- Last")}]
    left = without(text, citations, {"checked": 5, "weak": weak}, **weak[0])
    assert left["answer"].startswith("First [1]. Third [1].\n") and [each["number"] for each in left["citations"]] == [1, 1, 3, 1]
    other = left["check"]["weak"][0]
    assert left["answer"][other["start"]:other["end"]] == "Alone on its line [3]." and left["check"]["checked"] == 4
    left = without(left["answer"], left["citations"], left["check"], **other)
    assert left["answer"] == "First [1]. Third [1].\n\n- Last [1].\n\n`x[2]`" and [each["number"] for each in left["citations"]] == [1, 1, 1]


def test_earlier_questions_are_found_renamed_removed_and_brought_back(app):
    key = ask(app)[0]["conversation"]
    ask(app, "How do I export 100% of it?")
    assert app.get("/app/api/conversations", params={"find": "100%"}).json()["count"] == 1
    assert app.get("/app/api/conversations", params={"find": "profile"}).json()["count"] == 2, "answers are searched too"
    assert app.patch(f"/app/api/conversations/{key}", json={"title": "  Noise  "}).json()["title"] == "Noise"
    assert app.patch(f"/app/api/conversations/{key}", json={"title": " "}).status_code == 400
    app.delete(f"/app/api/conversations/{key}")
    assert app.get(f"/app/api/conversations/{key}").status_code == 404 and app.delete(f"/app/api/conversations/{key}").status_code == 404
    app.post(f"/app/api/conversations/{key}/undo")
    assert app.get(f"/app/api/conversations/{key}").json()["title"] == "Noise"


# ── the library ────────────────────────────────────────────────────────────────

def test_a_collection_gets_a_name_of_its_own(app):
    named = app.patch("/app/api/collections/audacity_manual", json={"title": "Audacity: the manual", "about": "For podcasts"}).json()["collections"]
    assert next(each for each in named if each["name"] == "audacity_manual")["title"] == "Audacity: the manual"
    assert app.patch("/app/api/collections/risuai_docs", json={"title": "audacity: The Manual"}).status_code == 409
    assert "audacity_manual" in [each["id"] for each in app.get("/v1/models").json()["data"]], "chat apps go on knowing it"


def test_a_document_is_taken_out_and_comes_back(app):
    list_them = lambda **how: app.get("/app/api/collections/audacity_manual/documents", params=how).json()  # noqa: E731
    assert [each["file"] for each in list_them(order="name")["documents"]] == ["export.md", "noise.md"]
    assert list_them(find="noise")["count"] == 1 and list_them(state="trouble")["count"] == 0
    key = app.post("/app/api/collections/audacity_manual/documents/remove", json={"folder": "audacity_manual", "file": "noise.md"}).json()["undo"]
    assert list_them()["all"] == 1
    assert app.post("/app/api/collections/audacity_manual/documents/remove", json={"folder": "audacity_manual", "file": "export.md"}).status_code == 409
    assert app.post(f"/app/api/documents/undo/{key}").json() == {"collection": "audacity_manual"}
    assert list_them()["all"] == 2 and app.post(f"/app/api/documents/undo/{key}").status_code == 404
    assert app.post("/app/api/documents/undo/..%2F..%2Fraw").status_code == 404


def test_a_removed_collection_comes_back(app):
    left = app.delete("/app/api/collections/audacity_manual").json()["collections"]
    assert [each["name"] for each in left] == ["risuai_docs"]
    assert "audacity_manual" not in [each["id"] for each in app.get("/v1/models").json()["data"]]
    assert len(app.post("/app/api/collections/audacity_manual/undo").json()["collections"]) == 2
    assert app.post("/app/api/collections/audacity_manual/undo").status_code == 404
    assert ask(app)[-1]["about"]["state"] == "whole"


def test_what_was_removed_is_forgotten_after_a_day(app, filled, monkeypatch):
    from datetime import timedelta

    from app import conversations, library

    key = ask(app)[0]["conversation"]
    app.delete(f"/app/api/conversations/{key}")
    app.delete("/app/api/collections/audacity_manual")
    library.tidy(), conversations.tidy()
    assert (filled.raw / "audacity_manual").exists(), "not on the same day"
    monkeypatch.setattr(library, "UNDO", timedelta(seconds=-1))
    monkeypatch.setattr(conversations, "UNDO", timedelta(seconds=-1))
    library.tidy(), conversations.tidy()
    assert not (filled.raw / "audacity_manual").exists() and app.post(f"/app/api/conversations/{key}/undo").status_code == 404


# ── adding ─────────────────────────────────────────────────────────────────────

@pytest.fixture
def here(app, monkeypatch):
    """The test client sits at this computer."""
    monkeypatch.setattr("app.pages._is_here", lambda request: True)
    return app


def test_files_are_added_searched_and_taken_back(here):
    def drop(to, file, body=b"# Boiler\n\nF4 means too little water."):
        return here.put("/app/api/drop", params={"to": to, "file": file}, content=body)

    assert drop("House papers", "heating/boiler.md").json() == {"file": "heating/boiler.md", "size": 36}
    drop("House papers", "heating/old.md", b"# Old\n\nThe old one.")
    job = wait_for(here, here.post("/app/api/add", json={"to": "House papers", "dropped": True}).json())
    assert job["result"]["new"] == 2 and job["collection"] == "house_papers" and job["searchable"]
    assert ask(here, "What does F4 mean?", "house_papers")[-1]["about"]["sources"][0]["title"] == "Boiler"
    listed = here.get("/app/api/collections/house_papers/documents").json()["documents"]
    old = next(each for each in listed if each["title"] == "Old")
    here.post("/app/api/collections/house_papers/documents/remove", json={"folder": old["folder"], "file": old["file"]})
    job = wait_for(here, here.post("/app/api/add", json={"to": "House papers", "dropped": True}).json())
    assert job["result"]["left_out"] == 1, "what you removed stays out"
    drop("House papers", "heating/old.md", b"# Old\n\nThe old one, again.")
    job = wait_for(here, here.post("/app/api/add", json={"to": "House papers", "dropped": True}).json())
    assert job["result"]["left_out"] == 0 and job["result"]["new"] == 1, "until you add it anew"


@pytest.mark.parametrize("file, code", [
    ("../../settings.toml", 400), ("/etc/a.md", None), ("..\\..\\a.md", 400), ("C:\\a.md", 400), ("a/.hidden/b.md", 400), ("con.md", 400),
    ("aux/b.md", 400), ("a.md:stream.md", 400), ("name .md./x.md", 400), ("", 400), ("song.mp3", 415), ("none", 415),
])
def test_dropped_files_stay_in_their_folder(here, filled, file, code):
    reply = here.put("/app/api/drop", params={"to": "Safe", "file": file}, content=b"x")
    assert reply.status_code == (code or 200)
    inside = [path for path in filled.data.rglob("*.md") if "dropped" in path.parts]
    assert all(path.is_relative_to(filled.data / "dropped" / "safe") for path in inside) and len(inside) == (code is None)


def test_a_folder_is_added_and_looked_at_again(here, tmp_path):
    folder = tmp_path / "Notes"
    folder.mkdir()
    (folder / "one.md").write_text("# One\n\nThe first.", "utf-8")
    wait_for(here, here.post("/app/api/add", json={"to": "Notes", "path": f'"{folder}"'}).json())
    (folder / "two.md").write_text("# Two\n\nThe second.", "utf-8")
    listed = here.get("/app/api/collections/notes/documents").json()
    assert listed["can_update"] and listed["all"] == 1
    again = here.post("/app/api/collections/notes/update").json()["jobs"]
    assert wait_for(here, again[0])["result"]["new"] == 1
    (folder / "one.md").unlink()
    assert next(each for each in here.get("/app/api/collections/notes/documents").json()["documents"] if each["title"] == "One")["state"] == "gone"
    assert here.post("/app/api/collections/audacity_manual/update").status_code == 409
    assert here.post("/app/api/add", json={"to": "Notes", "path": "relative"}).status_code == 404


def test_only_this_computer_names_its_files(app, tmp_path):
    reply = app.post("/app/api/add", json={"to": "Notes", "path": str(tmp_path)})
    assert reply.status_code == 403 and reply.json()["error"]["code"] == "not_here"


def test_work_can_be_paused_stopped_and_taken_up_again(here, filled, tmp_path, monkeypatch):
    from app import jobs

    folder = tmp_path / "Large"
    folder.mkdir()
    for n in range(40):
        (folder / f"{n:02}.md").write_text(f"# Note {n}\n\nText {n}.", "utf-8")
    slow = jobs.adding._take
    monkeypatch.setattr(jobs.adding, "_take", lambda file, place: time.sleep(.03) or slow(file, place))
    job = here.post("/app/api/add", json={"to": "Large", "path": str(folder)}).json()
    second = here.post("/app/api/add", json={"to": "Later", "path": str(folder)}).json()
    assert second["state"] == "waiting" and json.loads((filled.data / "waiting.json").read_text("utf-8"))[1]["title"] == "Large"
    assert here.post(f"/app/api/jobs/{second['id']}/stop").json()["state"] == "stopped"
    while here.get("/app/api/jobs").json()["jobs"][0]["done"] < 2:
        time.sleep(.02)
    assert here.post(f"/app/api/jobs/{job['id']}/pause").json()["state"] == "paused"
    time.sleep(.2)
    done = here.get("/app/api/jobs").json()["jobs"][0]["done"]
    time.sleep(.3)
    assert here.get("/app/api/jobs").json()["jobs"][0]["done"] == done < 40
    here.post(f"/app/api/jobs/{job['id']}/go")
    assert wait_for(here, job)["result"]["new"] == 40
    assert here.post(f"/app/api/jobs/{job['id']}/dance").status_code == 404 and here.post("/app/api/jobs/none/stop").status_code == 404

    (filled.data / "waiting.json").write_text(json.dumps([{"kind": "files", "what": str(folder), "collection": "taken_up", "title": "Large", "options": {}, "id": "abc"}]), "utf-8")
    jobs.take_up()
    assert wait_for(here, {"id": "abc"})["result"]["new"] == 40, "after a restart it goes on"


def test_nothing_changes_what_is_being_added_to(here, tmp_path, monkeypatch):
    from app import jobs

    monkeypatch.setattr(jobs, "is_changing", lambda name: name == "audacity_manual")
    assert here.delete("/app/api/collections/audacity_manual").status_code == 409


def test_what_an_address_is():
    from app.errors import ProofcrowError
    from app.pages import _kind_of

    assert _kind_of("github.com/ravetank/raven.git") == ("github", "https://github.com/ravetank/raven")
    assert _kind_of("https://www.youtube.com/@somebody")[0] == "videos" and _kind_of("https://example.com/a")[0] == "website"
    for wrong in ("ftp://example.com", "nothing", "http://", "file:///etc/passwd"):
        with pytest.raises(ProofcrowError):
            _kind_of(wrong)


def test_the_examples_can_be_added(here):
    assert wait_for(here, here.post("/app/api/examples").json())["result"]["new"] == 9


# ── the pages themselves ───────────────────────────────────────────────────────

def test_the_pages_are_there_without_a_key_and_hold_nothing_private(app, monkeypatch):
    from app import product

    far = {"X-Forwarded-For": "192.0.2.1"}
    front = app.get("/app/", headers=far)
    assert front.status_code == 200 and product.NAME in front.text and "{{" not in front.text
    assert "script-src 'self'" in front.headers["content-security-policy"] and "unsafe" not in front.headers["content-security-policy"]
    assert app.get("/app", headers=far).url.path == "/app/"
    for name, kind in (("look.css", "text/css"), ("js/app.js", "text/javascript"), ("fonts/atkinson-next.woff2", "font/woff2")):
        assert app.get(f"/app/files/{name}", headers=far).headers["content-type"].startswith(kind)
    assert app.get("/app/manifest.webmanifest", headers=far).json()["name"] == product.NAME
    for away in ("../pages.py", "js/../../pages.py", "%2e%2e/pages.py", "fonts/atkinson-licence.txt", "js"):
        assert app.get(f"/app/files/{away}", headers=far).status_code in (401, 404)
    for private in ("state", "jobs", "conversations", "setup", "problems"):
        assert app.get(f"/app/api/{private}", headers=far).status_code == 401


def test_the_name_stands_in_one_place():
    """The pages, the window and the menu take it from app/product.py."""
    from app import product

    root = Path(__file__).resolve().parent.parent
    for path in [*root.glob("app/web/**/*.js"), root / "app/web/index.html", root / "app/web/look.css"]:
        assert product.NAME not in path.read_text("utf-8"), f"{path.name} names the product"
    assert json.loads((root / "window/tauri.conf.json").read_text("utf-8"))["productName"] == product.NAME


def test_the_first_name_is_only_where_it_is_meant():
    """It was called Raven. Only its repository still is, and what tells people about the old one or looks out for it."""
    root = Path(__file__).resolve().parent.parent
    meant = ("github.com/ravetank/raven", "Raven is called Proofcrow now", "a Raven on the same computer", "A Raven, which is what Proofcrow was called before",
             'FIRST_NAME = "RAVEN_"', "the version of July 2026, Raven", "version of July 2026, called Raven", "fn knows_proofcrow_from_the_raven_of_july")
    places = [*root.glob("*.py"), *root.glob("*.toml"), *root.glob("app/**/*.py"), *root.glob("app/web/**/*.js"), root / "app/web/index.html", *root.glob("config/*.py"),
              *root.glob("docs/*.md"), root / "README.md", root / "CHANGELOG.md", *root.glob("installer/*"), *root.glob("tools/*.py"), *root.glob("window/*.*"), root / "window/src/main.rs"]
    assert len(places) > 80
    for path in places:
        for line in path.read_text("utf-8").splitlines() if path.is_file() else ():
            assert "raven" not in line.lower() or any(each in line for each in meant), f"{path.relative_to(root)}: {line.strip()}"


def test_every_file_of_the_pages_is_there():
    import re

    web = Path(__file__).resolve().parent.parent / "app" / "web"
    for path in [*web.glob("js/*.js"), web / "index.html", web / "look.css"]:
        text = path.read_text("utf-8")
        for name in re.findall(r"/app/files/([\w./-]+)", text):
            assert (web / name).exists(), name
        for name in re.findall(r"(?:from|import)\(? ?'(\./[\w.-]+)'", text):
            assert (path.parent / name).exists(), name
        for name in re.findall(r"url\((fonts/[\w.-]+)\)", text):
            assert (web / name).exists(), name


# ── getting ready, and starting again ──────────────────────────────────────────

def test_getting_ready_keeps_the_choice(app, filled, monkeypatch):
    seen = app.get("/app/api/setup").json()
    assert seen["servers"] and seen["suggested"]["name"] and seen["work"] == {}
    app.post("/app/api/setup", json={"url": f"{filled.model.url}/v1", "model": "another", "key": "a-key"})
    for _ in range(100):
        if (work := app.get("/app/api/setup").json()["work"])["state"] != "running":
            break
        time.sleep(.05)
    assert work["state"] == "done", work
    said = (filled.data / "settings.toml").read_text("utf-8")
    assert 'ANSWER_MODEL = "another"' in said and "a-key" in said
    app.post("/app/api/setup", json={})
    time.sleep(.3)
    assert app.get("/app/api/setup").json()["work"]["problem"] == "Choose the model that writes the answers."
    assert app.post("/app/api/restart").json()["error"]["code"] == "cannot_restart", "nobody would start it again here"


def test_it_is_started_again_only_when_it_asks(monkeypatch):
    from app import restarting

    ends, started = [restarting.AGAIN, restarting.AGAIN, 0], []

    class Program:
        def __init__(self, call, env, **more):
            started.append(env[restarting.SERVING])

        def wait(self):
            return ends.pop(0)

    monkeypatch.setattr(restarting.subprocess, "Popen", Program)
    assert restarting.look_after() == 0 and started == ["1", "1", "1"]
    ends[:] = [3]
    assert restarting.look_after() == 3


def test_gaps_are_kept_until_the_next_look(proofcrow, monkeypatch):
    from fastapi.testclient import TestClient

    from app import api, unanswered
    from app.research import explore

    proofcrow.add("synths", {"manual.md": "# Manual\n\nThe Tern 3 has a comb filter."})
    client = TestClient(api.app, base_url="http://localhost", client=("127.0.0.1", 50000))
    unanswered.note("synths", "What does E07 mean?", False)
    first = client.get("/app/api/collections/synths/gaps").json()
    assert first["found"] is None and [each["question"] for each in first["unanswered"]] == ["What does E07 mean?"]
    monkeypatch.setattr(explore, "gaps", lambda name: explore.Overview(name, 1, [explore.Topic("Comb filter", "It is named.", "comb filter")], [], [], []))
    assert client.post("/app/api/collections/synths/gaps").json()["found"]["gaps"][0]["topic"] == "Comb filter"
    assert client.get("/app/api/collections/synths/gaps").json()["found"]["when"]
    assert client.delete("/app/api/collections/synths/gaps/questions", params={"question": "What does E07 mean?"}).json() == {"unanswered": []}
    assert client.get("/app/api/collections/nowhere/gaps").status_code == 404
