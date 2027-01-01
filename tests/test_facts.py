"""Facts from many documents, and the questions that only they can answer together."""

import json
import re
import sys
import threading
import time

import pytest

from app import facts
from app.store import Passage

NOTES = "# Studio notes\n\nPriya bought the Tern 2 in March 2024. The Tern 3 is on loan."
MANUAL_2 = "# Tern 2 manual\n\nThe Tern 2 has a warranty of 3 years. Its power supply gives 12 V."
MANUAL_3 = "# Tern 3 manual\n\nThe Tern 3 has a warranty of 5 years. Its power supply gives 20 V."


def fact(about="Tern 2", what="warranty", value="3 years", quote="The Tern 2 has a warranty of 3 years.", version="", date=""):
    return {"about": about, "version": version, "what": what, "value": value, "date": date, "quote": quote}


FOUND = {
    "Priya bought": [fact(what="bought by", value="Priya", quote="Priya bought the Tern 2 in March 2024", date="2024-03"),
                     fact("Tern 3", "state", "on loan", "The Tern 3 is on loan.")],
    "warranty of 3": [fact(), fact(what="power supply", value="12 V", quote="Its power supply gives 12 V.")],
    "warranty of 5": [fact("Tern 3", value="5 years", quote="The Tern 3 has a warranty of 5 years.")],
}


def lists_facts(body: dict) -> str:
    """A model that reads a passage and knows what is in it."""
    passage = body["messages"][-1]["content"].rpartition("PASSAGE:")[2]
    return json.dumps({"facts": next((made for words, made in FOUND.items() if words in passage), [])})


@pytest.fixture
def studio(proofcrow):
    proofcrow.model.answer = lists_facts
    proofcrow.add("studio", {"notes.md": NOTES, "tern-2.md": MANUAL_2, "tern-3.md": MANUAL_3})
    proofcrow.facts = sys.modules["app.facts"]
    return proofcrow


def held(proofcrow, folder="studio") -> set[str]:
    return {f.as_text for f in proofcrow.store.facts_of(folder, proofcrow.settings.EMBED_MODEL)}


# ── what counts as a fact ──────────────────────────────────────────────────────

def passage(text: str, **details) -> Passage:
    return Passage("p1", "studio", "a.md", "v1", 0, text, about="Tern 2 manual", details=details)


@pytest.mark.parametrize("item, kept", [
    (fact(), True),
    (fact(value="4 years"), False),                                     # a number that isn't there
    (fact(quote="The Tern 2 carries a warranty of 3 years"), True),      # copied with a mistake
    (fact(what="colour", value="blue", quote="It is blue."), False),    # made up
    (fact(about="the"), False), (fact(what=""), False),
    (fact(version="firmware 9"), False),
])
def test_only_what_the_passage_says_is_kept(item, kept):
    found = facts.checked(item, passage("The Tern 2 has a warranty of 3 years. It runs on 12 V."))
    assert bool(found) is kept
    if found:
        assert found.quote == "The Tern 2 has a warranty of 3 years."


@pytest.mark.parametrize("date, kept", [("2024-03", "2024-03"), ("2024", "2024"), ("March 2024", ""), ("2019", ""), ("2024-13", "")])
def test_a_date_has_to_be_in_the_text(date, kept):
    found = facts.checked(fact(date=date), passage("The Tern 2 has a warranty of 3 years, from March 2024."))
    assert found.date == kept


@pytest.mark.parametrize("said, count", [
    ('{"facts": [{"about": "a", "value": "1"}, {"about": "b", "value": "2"}]}', 2),
    ('Here you go:\n```json\n[{"about": "a", "value": "1"}]\n```', 1),
    ('{"facts": [{"about": "a", "value": "1"}, {"about": "b", "val', 1),  # cut off by the length limit
    ('{"facts": []}', 0), ("There are none.", 0), ('{"facts": "x", "about": 1}', 0), ('[1, {"about": ""}]', 0),
])
def test_facts_are_read_from_untidy_replies(said, count):
    assert len(facts.listed(said)) == count


@pytest.mark.parametrize("one, other, same", [
    ("the Tern 3", "Tern 3", True), ("Halden Tern 3", "Tern 3", True), ("Tern 2", "Tern 3", False),
    ("Tern", "Tern 3", False), ("BIOS 1.0", "BIOS 10", False), ("Zürich", "ZÜRICH", True), ("", "Tern", False),
])
def test_names_that_can_be_one_thing(one, other, same):
    assert facts.same_name(facts.key(one), facts.key(other)) is same


# ── collecting them ────────────────────────────────────────────────────────────

def test_facts_are_collected_with_their_dates(studio):
    made = studio.facts.build("studio")
    assert (made.passages, made.read, made.facts) == (3, 3, 5)
    assert held(studio) == {
        "Tern 2, 2024-03: bought by: Priya", "Tern 3: state: on loan", "Tern 2: warranty: 3 years",
        "Tern 2: power supply: 12 V", "Tern 3: warranty: 5 years",
    }
    asked = studio.model.requests[0]["body"]
    assert asked["response_format"]["type"] == "json_schema" and asked["temperature"] == 0


def test_only_what_changed_is_read_again(studio):
    studio.facts.build("studio")
    studio.model.requests.clear()
    studio.ollama.requests.clear()
    studio.facts.build("studio")
    assert not studio.model.requests and not studio.ollama.requests
    studio.write("studio", "tern-3.md", MANUAL_3.replace("5", "3").replace("Tern 3", "Tern 4"))
    (studio.raw / "studio" / "notes.md").unlink()
    studio.ingest.ingest_corpus(studio.raw / "studio", "studio")
    studio.facts.build("studio")
    assert len(studio.model.requests) == 1
    assert held(studio) == {"Tern 2: warranty: 3 years", "Tern 2: power supply: 12 V"}


def test_a_stopped_run_goes_on_where_it_was(studio, monkeypatch):
    monkeypatch.setattr(studio.facts, "FACTS_AT_ONCE", 1)
    stop = threading.Event()

    def one_and_stop(body):
        stop.set()
        return lists_facts(body)

    studio.model.answer = one_and_stop
    first = studio.facts.build("studio", stop)
    assert first.read == 1 and first.facts == len(held(studio)) > 0, "what is there can be used already"
    assert "1 of 3 passages read" in str(studio.facts.status()[0])
    studio.model.answer = lists_facts
    assert studio.facts.build("studio").read == 3 and len(studio.model.requests) == 3


def test_a_server_that_fails_loses_nothing(studio, monkeypatch):
    monkeypatch.setattr(studio.facts, "FACTS_AT_ONCE", 1)
    count = iter(range(100))

    def fails_later(body):
        if next(count) == 1:
            studio.model.mode = "error"
        return lists_facts(body)

    studio.model.answer = fails_later
    with pytest.raises(Exception, match="reported an error"):
        studio.facts.build("studio")
    assert studio.facts.status()[0].read == 2 and held(studio)
    studio.model.mode, studio.model.answer = "ok", lists_facts
    assert studio.facts.build("studio").read == 3 and studio.facts.status()[0].facts == 5


def test_facts_can_be_forgotten(studio, monkeypatch, capsys):
    studio.facts.build("studio")
    monkeypatch.setattr(sys, "argv", ["facts", "--remove", "studio"])
    studio.facts.main()
    assert not held(studio) and not studio.store.read_for_facts("studio")
    assert len(studio.passages("studio")) == 3
    monkeypatch.setattr(sys, "argv", ["facts", "--status"])
    studio.facts.main()
    assert "studio: 0 facts, 0 of 3 passages read" in capsys.readouterr().out


def test_another_model_can_read_the_documents(studio, monkeypatch):
    monkeypatch.setattr(studio.facts, "FACTS_MODEL", "small-and-fast")
    studio.facts.build("studio")
    assert {r["body"]["model"] for r in studio.model.requests} == {"small-and-fast"}


def test_a_folder_that_is_not_ingested_is_named(studio):
    with pytest.raises(Exception, match="has no passages yet"):
        studio.facts.build("nowhere")


# ── using them ─────────────────────────────────────────────────────────────────

@pytest.fixture
def small_reader(studio, monkeypatch):
    """Proofcrow where the model reads so little that one document is all it gets."""
    studio.facts.build("studio")
    monkeypatch.setattr(studio.query, "RERANK_TOP_N", 1)
    engine = studio.query.QueryEngine("studio")
    retrieve = engine.retriever.retrieve
    monkeypatch.setattr(engine.retriever, "retrieve", lambda *a, **k: retrieve(*a, **k)[:1])
    return studio, engine


def test_one_document_leads_to_the_next(small_reader):
    proofcrow, engine = small_reader

    def says_where(body):
        number = re.search(r"\[(\d)\] tern-2 title", body["messages"][-1]["content"])[1]
        return f"3 years [{number}]."

    proofcrow.model.answer = says_where
    reply = engine.query_with_sources("What is the warranty of the synth that Priya bought?")
    prompt = proofcrow.model.last["messages"][-1]["content"]
    assert "| Tern 2 |  | warranty | 3 years |  | The Tern 2 has a warranty of 3 years. |" in prompt
    assert "Facts from this document" in prompt and "never combine a value of one with that of another" in prompt
    cited = reply["citations"][0]
    assert cited["quote"] == "The Tern 2 has a warranty of 3 years." and "tern-2" in cited["url"]


def test_facts_can_be_left_out(small_reader, monkeypatch):
    proofcrow, engine = small_reader
    monkeypatch.setattr(proofcrow.query, "CONNECT_FACTS", False)
    engine.query("What is the warranty of the synth that Priya bought?")
    assert "Facts from this document" not in proofcrow.model.last_text


def test_a_fact_from_a_document_that_changed_is_not_used(small_reader):
    proofcrow, engine = small_reader
    proofcrow.write("studio", "tern-2.md", "# Tern 2 manual\n\nThis page is empty now.", {"title": "tern-2 title"})
    proofcrow.ingest.ingest_corpus(proofcrow.raw / "studio", "studio")
    engine.query("What is the warranty of the synth that Priya bought?")
    assert "3 years" not in proofcrow.model.last_text


def test_a_question_in_quotation_marks_finds_facts_as_well(small_reader):
    proofcrow, engine = small_reader
    engine.query('"What is the warranty of the synth that Priya bought?"')
    assert "Facts from this document" in proofcrow.model.last_text


def test_without_facts_nothing_changes(filled):
    filled.model.answer = "Yes [1]."
    assert filled.ask("lorebook").status_code == 200
    assert "Facts from" not in filled.model.last_text


def test_facts_of_other_collections_stay_there(studio):
    studio.facts.build("studio")
    studio.add("kitchen", {"oven.md": "# Oven\n\nThe oven has a warranty of one year."})
    engine = studio.query.QueryEngine("kitchen")
    engine.query("What is the warranty of the Tern 2?")
    assert "3 years" not in studio.model.last_text


def test_the_reader_is_told_what_is_known_about_the_document(studio):
    studio.write("studio", "dated.md", "# Prices\n\nIt costs 40.", {"title": "Prices", "date": "2026-01-02", "version": "3"})
    studio.ingest.ingest_corpus(studio.raw / "studio", "studio")
    studio.facts.build("studio")
    asked = next(r["body"]["messages"][0]["content"] for r in studio.model.requests if "It costs 40" in str(r["body"]))
    assert re.search(r"DOCUMENT: Prices\nDate: 2026-01-02\nVersion: 3\nSection: Prices", asked)


def test_a_guided_search_looks_up_facts_for_what_is_missing(small_reader, monkeypatch):
    proofcrow, engine = small_reader
    looked, connect = [], engine.retriever.connect

    def follow(question, *others):
        looked.append(question)
        return connect(question, *others)

    monkeypatch.setattr(engine.retriever, "connect", follow)
    proofcrow.model.answer = json.dumps({"missing": "the voltage", "searches": ["Tern 3 power supply"], "useful": []})
    engine.query("What is on loan?")
    assert looked[0] == "What is on loan?" and looked[-1] == "What is on loan?\nTern 3 power supply"


# ── in the app ─────────────────────────────────────────────────────────────────

def until(client, job, *states):
    for _ in range(400):
        found = next(each for each in client.get("/app/api/jobs").json()["jobs"] if each["id"] == job["id"])
        if found["state"] in states:
            return found
        time.sleep(0.05)
    raise AssertionError(found)


def counting(body: dict) -> str:
    found = re.search(r"The (Tern \d) holds (\d+) notes at once", body["messages"][-1]["content"].rpartition("PASSAGE:")[2])
    return json.dumps({"facts": [fact(found[1], "notes at once", found[2], found[0])] if found else []})


@pytest.fixture
def terns(proofcrow):
    from fastapi.testclient import TestClient

    proofcrow.model.answer = counting
    proofcrow.add("synths", {f"tern-{n}.md": f"# Tern {n} manual\n\nThe Tern {n} holds {n * 8} notes at once." for n in range(1, 9)})
    proofcrow.client = TestClient(proofcrow.api.app, base_url="http://localhost", client=("127.0.0.1", 50000))
    proofcrow.facts = sys.modules["app.facts"]
    return proofcrow


def test_the_app_collects_shows_and_forgets(terns):
    at, ask = "/app/api/collections/synths/facts", terns.client
    before = ask.get(at).json()
    assert (before["count"], before["read"], before["passages"], before["job"]) == (0, 0, 8, None)
    done = until(ask, ask.post(at).json(), "done", "failed")
    assert done["state"] == "done" and done["done"] == done["of"] == 8 and done["result"]["facts"] == 8, done

    told = ask.get(at, params={"what": "notes at once"}).json()
    assert [(each["about"], each["value"], each["title"]) for each in told["facts"]] == [(f"Tern {n}", str(n * 8), f"Tern {n} manual") for n in range(1, 9)]
    assert told["subjects"][0] == {"key": "notes at once", "what": "notes at once", "facts": 8, "about": 8, "first": False} and told["read"] == 8
    assert [each["about"] for each in ask.get(at, params={"find": "tern 2 NOTES"}).json()["facts"]] == ["Tern 2"]
    assert ask.post(f"{at}/first", json={"key": "notes at once"}).json()["subjects"][0]["first"]
    assert not ask.post(f"{at}/first", json={"key": "notes at once", "first": False}).json()["subjects"][0]["first"]

    gone = ask.delete(at).json()
    assert gone["count"] == gone["read"] == 0
    assert ask.get("/app/api/collections/nowhere/facts").status_code == 404


def test_collecting_is_paused_and_stopped_and_what_was_read_counts(terns, monkeypatch):
    at, ask, go = "/app/api/collections/synths/facts", terns.client, threading.Semaphore(0)

    def slowly(body):
        go.acquire(timeout=20)
        return counting(body)

    terns.model.answer = slowly
    monkeypatch.setattr(terns.facts, "FACTS_AT_ONCE", 1)
    job = ask.post(at).json()
    until(ask, job, "running")
    assert ask.delete(at).status_code == 409, "not while it is at work"
    go.release(2)
    for _ in range(200):
        if ask.get(at).json()["job"]["done"] >= 2:
            break
        time.sleep(0.05)
    assert ask.post(f"/app/api/jobs/{job['id']}/pause").json()["state"] == "paused"
    assert ask.post(f"/app/api/jobs/{job['id']}/go").json()["state"] == "running"
    ask.post(f"/app/api/jobs/{job['id']}/stop")
    go.release(20)
    assert until(ask, job, "stopped", "done", "failed")["state"] == "stopped"
    told = ask.get(at).json()
    assert 2 <= told["count"] == told["read"] < 8


def test_reading_files_doesnt_wait_for_a_night_of_facts(terns, tmp_path):
    ask, go = terns.client, threading.Event()
    terns.model.answer = lambda body: go.wait(20) and counting(body) or counting(body)
    long = ask.post("/app/api/collections/synths/facts").json()
    until(ask, long, "running")
    (tmp_path / "beans.md").write_text("# Beans\n\nWater them in the morning.", "utf-8")
    short = ask.post("/app/api/add", json={"to": "Garden", "path": str(tmp_path / "beans.md")}).json()
    assert until(ask, short, "done", "failed")["state"] == "done"
    assert until(ask, long, "running")
    go.set()
    until(ask, long, "done")
