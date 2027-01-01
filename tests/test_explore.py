"""Side topics and the gap finder: tests 42 and 47."""

import importlib
import json

import pytest

from tests.test_research import world  # noqa: F401  (the fixture)
from tests.test_research_review import desk, sorted_run  # noqa: F401  (the fixtures)

KILN = "Fire it in the kiln at a thousand degrees and let the kiln cool for a day."


def doc(name, text, title="", url="", headings=()):
    from app.research.evidence import Doc

    return Doc(name, title or name, text, url, "", list(headings))


def found(*docs):
    from app.research.evidence import leads

    return {lead.topic: lead for lead in leads(list(docs))}


# ── what the documents speak of and don't explain ──────────────────────────────

def test_a_page_that_others_link_to_is_missing(proofcrow):
    link = "Read [Updating the firmware](https://radio.example.com/docs/updating) first."
    leads = found(doc("start", link, url="https://radio.example.com/docs/start"),
                  doc("antenna", f"Then this. {link}", url="https://radio.example.com/docs/antenna"),
                  doc("sleep", "[Antennas](https://radio.example.com/docs/antenna) [Elsewhere](https://other.example.com/x)"))
    assert leads["Updating the firmware"].kind == "link"
    assert [document for document, _ in leads["Updating the firmware"].where] == ["start", "antenna"]
    assert "Antennas" not in leads and "Elsewhere" not in leads


def test_links_that_lead_nowhere_do_no_harm(proofcrow):
    text = "Read [this](http://[::1) and [Updating the firmware](/docs/updating)."
    leads = found(doc("start", text, url="https://radio.example.com/docs/start"), doc("antenna", text, url="https://radio.example.com/docs/antenna"),
                  doc("odd", text, url="http://[::1"))
    assert "Updating the firmware" in leads


def test_a_document_that_the_text_points_to_is_missing(proofcrow):
    leads = found(doc("start", "How to fire a pot is told in “Kilns and firing”. See also “Clay”."), doc("clay", "Dig it.", title="Clay"))
    assert leads["Kilns and firing"].kind == "pointer" and "Clay" not in leads


def test_a_missing_number_in_a_row_is_missing(proofcrow):
    leads = found(*[doc(f"course-{n}", "Turn it.", title=f"Sailing course, part {n}") for n in (1, 3, 4)])
    assert [(topic, lead.kind) for topic, lead in leads.items()] == [("part 2 of Sailing course", "series")]


def test_a_sibling_that_is_only_named_is_missing(proofcrow):
    text = "The Tern 2 has no effects. A Tern 2 sounds thinner."
    leads = found(doc("tern-3", text, title="Tern 3 manual"), doc("shop", "We sell the Tern 2 second hand.", title="The shop"))
    assert leads["Tern 2"].kind in ("sibling", "series") and "Tern 3" not in leads


def test_a_word_that_many_use_and_no_heading_is_about_is_a_weak_sign(proofcrow):
    docs = [doc(f"page-{n}", f"{text} {KILN}", title=title) for n, (title, text) in enumerate(
        (("Bowls", "Centre the clay."), ("Plates", "Roll it flat."), ("Mugs", "Pull a handle."), ("Selling", "Bring forty.")))]
    assert found(*docs)["kiln"].kind == "word"
    assert "kiln" not in found(*docs, doc("kilns", KILN, title="Your first kiln"))
    assert not {"degrees", "about"} & set(found(*docs[:2]))


# ── the gap finder ─────────────────────────────────────────────────────────────

@pytest.fixture
def pottery(proofcrow):
    proofcrow.add("pottery", {
        "bowls.md": f"# Bowls\n\nCentre the clay with wet hands and open it with your thumbs. {KILN}",
        "plates.md": f"# Plates\n\nRoll the clay flat and press it over a mould until it is even. {KILN}",
        "mugs.md": f"# Mugs\n\nPull a handle from a carrot of clay and score both sides of it. {KILN}",
        "selling.md": f"# Selling\n\nBring forty pieces of three prices, because mugs sell best. {KILN}",
    })
    return proofcrow


def answers(proofcrow, *topics):
    """Let the model name these topics, resting on the leads with these words."""
    def reply(body):
        text = body["messages"][-1]["content"]
        proofcrow.model.asked = text
        lines = [line for line in text.splitlines() if line[:1].isdigit() and ". " in line]
        return json.dumps({"topics": [
            {"topic": topic, "why": "It is named and not explained.", "search": f"{topic} guide",
             "leads": [int(line.split(".")[0]) for line in lines if word and f". {word}:" in line]} for topic, word in topics]})
    proofcrow.model.answer = reply


def test_the_gap_finder_shows_what_a_gap_rests_on(pottery):
    answers(pottery, ("Firing in a kiln", "kiln"), ("Glazing", ""), ("Raku", ""), ("Slip casting", ""), ("Pit firing", ""))
    overview = pottery.client().post("/v1/collections/pottery/gaps").json()

    assert overview["documents"] == 4
    kiln, *hunches = overview["gaps"]
    assert kiln["topic"] == "Firing in a kiln" and not kiln["hunch"]
    assert "4 documents use the word" in kiln["evidence"][0]["reason"]
    assert "kiln" in kiln["evidence"][0]["where"][0]["words"]
    assert [each["topic"] for each in hunches] == ["Glazing", "Raku", "Slip casting"]
    assert all(each["hunch"] and not each["evidence"] for each in hunches)


def test_a_lead_about_something_else_makes_no_proof(pottery):
    answers(pottery, ("Glazing", "kiln"))
    [gap] = pottery.client().post("/v1/collections/pottery/gaps").json()["gaps"]
    assert gap["topic"] == "Glazing" and gap["hunch"]


@pytest.mark.parametrize("reply", ["not JSON", '{"topics": []}', '{"topics": [{"topic": "Kilns"}]}', '{"topics": "kilns"}'])
def test_without_a_useful_model_the_counts_still_tell(pottery, reply):
    pottery.model.answer = reply
    gaps = pottery.client().post("/v1/collections/pottery/gaps").json()["gaps"]
    assert "kiln" in [gap["topic"] for gap in gaps]
    assert all(gap["evidence"] and gap["why"] for gap in gaps)


def test_a_link_to_a_missing_page_counts_whatever_the_model_says(proofcrow):
    link = "Read [Updating the firmware](https://radio.example.com/docs/updating) first."
    for name in ("start", "antenna"):
        proofcrow.write("radio", f"{name}.md", f"# {name}\n\n{link}", {"url": f"https://radio.example.com/docs/{name}", "title": name})
    proofcrow.ingest.ingest_corpus(proofcrow.raw / "radio", "radio")
    answers(proofcrow, ("Aerials", ""))
    gaps = proofcrow.client().post("/v1/collections/radio/gaps").json()["gaps"]
    assert [(gap["topic"], gap["hunch"]) for gap in gaps] == [("Aerials", True), ("Updating the firmware", False)]


def test_thin_and_old_documents_are_named(proofcrow):
    long = "Oil the box in spring and look at every frame. " * 60
    for n in range(4):
        proofcrow.write("bees", f"long-{n}.md", f"# Long {n}\n\n{long}", {"title": f"Long {n}", "date": "2019-05-01" if n == 1 else ""})
    proofcrow.write("bees", "short.md", "# Queens\n\nLook for eggs.", {"title": "Queens"})
    proofcrow.ingest.ingest_corpus(proofcrow.raw / "bees", "bees")
    answers(proofcrow)
    overview = proofcrow.client().post("/v1/collections/bees/gaps").json()
    assert [each["document"] for each in overview["thin"]] == ["Queens"]
    assert [(each["document"], each["date"]) for each in overview["old"]] == [("Long 1", "2019-05-01")]


def test_a_collection_that_isnt_there_is_said_so(pottery):
    client = pottery.client()
    for method, path in (("post", "gaps"), ("get", "unanswered"), ("delete", "unanswered")):
        response = getattr(client, method)(f"/v1/collections/potery/{path}")
        assert response.status_code == 404 and "potery" in response.text


# ── questions without an answer ────────────────────────────────────────────────

def unanswered(proofcrow):
    return proofcrow.client().get("/v1/collections/pottery/unanswered").json()["questions"]


@pytest.mark.parametrize("stream", [False, True])
def test_a_question_without_an_answer_is_remembered_until_it_has_one(pottery, stream):
    def ask(question, answer):
        pottery.model.answer = answer
        response = pottery.ask(question, "pottery", stream=stream)
        assert response.status_code == 200 and response.text

    ask("How hot is a glaze firing?", "The documents don't say.")
    ask("How hot is a glaze firing?", "The documents don't say.")
    ask("How do I centre clay?", "With wet hands [1].")
    assert [(each["question"], each["times"]) for each in unanswered(pottery)] == [("How hot is a glaze firing?", 2)]

    answers(pottery)
    overview = pottery.client().post("/v1/collections/pottery/gaps").json()
    assert overview["unanswered"][0]["question"] == "How hot is a glaze firing?"
    assert "How hot is a glaze firing?" in pottery.model.asked

    ask("How hot is a glaze firing?", "A thousand degrees [1].")
    assert unanswered(pottery) == []


def test_unanswered_questions_can_be_forgotten_or_never_kept(pottery, monkeypatch):
    pottery.model.answer = "The documents don't say."
    for question in ("What is raku?", "What is slip?", "### Task: make a title", "long " * 200):
        pottery.ask(question, "pottery")
    assert {each["question"] for each in unanswered(pottery)} == {"What is raku?", "What is slip?"}
    client = pottery.client()
    left = client.delete("/v1/collections/pottery/unanswered", params={"question": "What is raku?"}).json()["questions"]
    assert [each["question"] for each in left] == ["What is slip?"]
    assert client.delete("/v1/collections/pottery/unanswered").json() == {"questions": []}

    monkeypatch.setattr(pottery.settings, "REMEMBER_UNANSWERED", False)
    pottery.ask("What is raku?", "pottery")
    assert unanswered(pottery) == []


def test_only_the_newest_questions_are_kept(proofcrow, monkeypatch):
    notes = importlib.import_module("app.unanswered")
    monkeypatch.setattr(notes, "MOST", 3)
    for n in range(5):
        notes.note("pottery", f"Question {n}?", answered=False)
    notes.note("bees", "Another?", answered=False)
    assert {each["question"] for each in notes.questions("pottery")} == {"Question 2?", "Question 3?", "Question 4?"}
    assert len(notes.questions("bees")) == 1


# ── side topics ────────────────────────────────────────────────────────────────

def suggest(desk, *topics):  # noqa: F811
    before = desk.model

    def reply(body):
        if body["response_format"]["json_schema"]["name"] != "topics":
            return before(body)
        desk.asked = body["messages"][-1]["content"]
        return json.dumps({"topics": list(topics)})
    desk.proofcrow.model.answer = reply


def test_side_topics_show_their_reasons_or_are_hunches(desk, sorted_run):  # noqa: F811
    explore = importlib.import_module("app.research.explore")
    suggest(desk, {"topic": "Live setups with two keyboards", "why": "You play on stage.", "leads": [], "search": "two keyboards live"},
            {"topic": "", "why": "No name.", "leads": [], "search": ""})
    [topic] = explore.side_topics(sorted_run)
    assert topic.hunch and topic.why == "You play on stage." and topic.search == "two keyboards live"
    assert "Buy a Fantom 8" not in desk.asked  # a page that doesn't fit teaches nothing


def test_side_topics_need_pages(desk):  # noqa: F811
    explore = importlib.import_module("app.research.explore")
    with pytest.raises(desk.find.ProofcrowError, match="no pages yet"):
        explore.side_topics(desk.find.Research.begin("Roland Fantom F8 on stage"))


def test_side_topics_are_kept_with_the_research(desk, sorted_run):  # noqa: F811
    suggest(desk, {"topic": "Pedals", "why": "They free your hands.", "leads": [], "search": "sustain pedal"})
    client = desk.proofcrow.client()
    name = sorted_run.folder.name
    assert client.post(f"/v1/research/{name}/topics").status_code == 200
    for _ in range(200):
        shown = client.get(f"/v1/research/{name}").json()
        if shown["topics"]:
            break
        importlib.import_module("time").sleep(0.02)
    assert shown["topics"][0]["topic"] == "Pedals"
    child = client.post("/v1/research", json={"request": "sustain pedal", "parent": name})
    assert child.status_code == 201 and child.json()["parent"] == name


def run_command(monkeypatch, *words):
    command = importlib.import_module("app.research.__main__")
    monkeypatch.setattr("sys.argv", ["research", *words])
    assert command.main() == 0


def test_the_command_tells_both(desk, sorted_run, pottery, monkeypatch, capsys):  # noqa: F811
    suggest(desk, {"topic": "Pedals", "why": "They free your hands.", "leads": [], "search": "sustain pedal"})
    run_command(monkeypatch, "--topics", sorted_run.folder.name)
    assert "Pedals" in capsys.readouterr().out
    answers(pottery, ("Firing in a kiln", "kiln"))
    run_command(monkeypatch, "--gaps", "pottery")
    said = capsys.readouterr().out
    assert "4 documents" in said and "Firing in a kiln" in said and "use the word" in said


# ── the holes that Proofcrow is tried on ───────────────────────────────────────────

def test_ten_collections_have_known_holes():
    from benchmark import research

    collections = research.read("gaps")
    assert len(collections) == 10 and all(len(each["holes"]) >= 2 for each in collections)
    assert all("without" in each or len(each["docs"]) >= 5 for each in collections)


def test_the_holes_are_counted(proofcrow, monkeypatch, capsys):
    from benchmark import research

    monkeypatch.setattr(research, "read", lambda name: [{"name": "pottery", "holes": ["kiln", "raku"], "docs": [
        {"title": title, "text": KILN} for title in ("Bowls", "Plates", "Mugs", "Selling")]}])
    proofcrow.model.answer = '{"topics": []}'
    assert research.try_gaps() is False
    assert "1 of them found" in capsys.readouterr().out
