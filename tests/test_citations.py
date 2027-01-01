"""Numbers in an answer that lead to the exact place in a document."""

import json
import re

import pytest

from app import places
from app.citations import MARK, Citer, without_links
from app.context import Excerpt
from app.store import Passage
from tests.conftest import stream_events, stream_text


def passage(text: str, file: str = "a.md", number: int = 0, **details) -> Passage:
    return Passage(f"{file}{number}", "notes", file, "v1", number, text, details={"title": "Manual", **details})


def read(*passages: Passage) -> list[Excerpt]:
    return [Excerpt(p.text, p, [p]) for p in passages]


FUSE = "The amplifier runs on 12 V. Replace the main fuse with a 6.3 A slow one. Keep it dry."
LAMP = "| Part | Colour |\n|---|---|\n| Power lamp | green |\n| Warning lamp | red |"


# ── which sentence ─────────────────────────────────────────────────────────────

@pytest.mark.parametrize("said, quote", [
    ("The main fuse is 6.3 A.", "Replace the main fuse with a 6.3 A slow one."),
    ("It needs 12 V", "The amplifier runs on 12 V."),
    ("The warning lamp is red.", "| Warning lamp | red |"),
    ("Bananas are yellow.", ""),
])
def test_the_sentence_behind_a_claim_is_found(said, quote):
    found = places.best_quote(said, [passage(FUSE), passage(LAMP, number=1)])
    assert found.text == quote
    assert found.passage.text[found.start:].startswith(quote)
    assert (found.fit > 0.4) is bool(quote)


# ── pages ──────────────────────────────────────────────────────────────────────

def test_a_citation_opens_the_page_it_is_on(proofcrow):
    filler = "Nothing to see on this line of the manual."
    text = f"--- Page 11 ---\n\n{filler}\n\n--- Page 12 ---\n\nThe main fuse is 6.3 A.\n\n--- Page 13 ---\n\n{filler}"
    proofcrow.write("notes", "amp.txt", text, {"title": "Amp", "pages": 20})
    (proofcrow.raw / "notes" / "amp.original.pdf").write_bytes(b"%PDF-1.7 the original")
    proofcrow.ingest.ingest_corpus(proofcrow.raw / "notes", "notes")
    proofcrow.model.answer = "It has a fuse of 6.3 A [1]."
    reply = proofcrow.ask("which fuse", model="notes").json()
    assert reply["citations"] == [{
        "number": 1, "sentence": "It has a fuse of 6.3 A", "quote": "The main fuse is 6.3 A.", "place": "page 12", "added": False,
        "url": "http://localhost:8765/documents/notes/amp.txt#page=12",
    }]
    said = reply["choices"][0]["message"]["content"]
    assert "6.3 A [\\[1\\]](http://localhost:8765/documents/notes/amp.txt#page=12)." in said
    assert said.endswith("**Sources**\n\n1. [Amp](http://localhost:8765/documents/notes/amp.txt#page=12), page 12")
    with proofcrow.client() as client:
        shown = client.get("/documents/notes/amp.txt")
    assert shown.content == b"%PDF-1.7 the original" and shown.headers["content-type"] == "application/pdf"
    assert shown.headers["content-disposition"].startswith("inline")


# ── videos ─────────────────────────────────────────────────────────────────────

def test_a_citation_opens_the_moment_it_was_said(proofcrow):
    lines = [(n * 4.0, f"now we turn part {n} of the {'red ' if n == 30 else ''}machine") for n in range(60)]
    lines[31] = (124.4, "and torque it to 85 newton metres")
    body = " ".join(line for _, line in lines)
    url = "https://www.youtube.com/watch?v=abc123&t=5s"
    proofcrow.write("notes", "video.md", f"# Engine\n\n<!-- source: {url} -->\n\n{body}", {"title": "Engine", "url": url})
    (proofcrow.raw / "notes" / "video.captions.json").write_text(json.dumps({"url": url, "lines": lines}))
    proofcrow.ingest.ingest_corpus(proofcrow.raw / "notes", "notes")
    proofcrow.model.answer = "Torque it to 85 newton metres [1]."
    found = proofcrow.ask("how much torque", model="notes").json()["citations"][0]
    assert found["url"] == "https://www.youtube.com/watch?v=abc123&t=124s" and found["place"] == "2:04"


@pytest.mark.parametrize("url, link", [
    ("https://youtu.be/abc", "https://youtu.be/abc?t=75s"),
    ("https://media.example.com/talk.mp4", "https://media.example.com/talk.mp4#t=75"),
])
def test_other_video_links_open_the_moment_too(url, link):
    assert places.link(passage("x", url=url, times_at=[[0, 75.9]])) == link


def test_captions_that_do_not_fit_are_no_problem(proofcrow, capsys):
    proofcrow.write("notes", "video.md", "# A\n\nsomething else entirely was said here", {"title": "A"})
    (proofcrow.raw / "notes" / "video.captions.json").write_text(json.dumps({"lines": [[1, "not this one at all"]]}))
    proofcrow.write("notes", "broken.md", "# B\n\nthe lamp is red", {"title": "B"})
    (proofcrow.raw / "notes" / "broken.captions.json").write_text("[1, 2")
    assert proofcrow.ingest.ingest_corpus(proofcrow.raw / "notes", "notes") == 2
    assert "broken.captions.json can't be read" in capsys.readouterr().out


# ── web pages ──────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("text, end", [
    ("Replace the **main fuse**.", "#:~:text=Replace%20the%20main%20fuse."),
    ("- See the [fuse table](x.html) - it's short", "#:~:text=See%20the%20fuse%20table%20%2D%20it%27s%20short"),
    ("One two three four five six seven eight nine ten eleven twelve thirteen.",
     "#:~:text=One%20two%20three%20four%20five,nine%20ten%20eleven%20twelve%20thirteen."),
    ("| Warning lamp | red |", "#:~:text=Warning%20lamp,red"),
    ("", ""),
])
def test_a_citation_opens_the_sentence_on_a_page(text, end):
    assert places.link(passage(text, url="https://site.test/a"), 0, text) == f"https://site.test/a{end}"


def test_a_browser_that_cannot_find_the_sentence_goes_to_the_heading():
    held = passage("The fuse", url="https://site.test/a", anchor="fuses")
    assert places.link(held, 0, "The fuse") == "https://site.test/a#fuses:~:text=The%20fuse"
    assert places.link(held) == "https://site.test/a#fuses"


def test_headings_keep_their_anchors():
    from bs4 import BeautifulSoup

    from app.collecting import page_anchors

    page = """<main><h1>Amp</h1><h2 id="fuses">Fuses &amp; <code>lamps</code></h2><p>x</p>
      <h2><a id="x1"></a>Care</h2><section id="box"><h3>Box</h3><h3>Second in the box</h3></section></main>"""
    assert page_anchors(BeautifulSoup(page, "html.parser")) == {"Fuses & `lamps`": "fuses", "Care": "x1", "Box": "box"}


def test_the_anchor_reaches_the_link(proofcrow):
    proofcrow.write("notes", "a.md", "# Amp\n\n## Fuses\n\nThe main fuse is 6.3 A.",
                {"title": "Amp", "url": "https://site.test/a", "anchors": {"Fuses": "fuses"}})
    proofcrow.ingest.ingest_corpus(proofcrow.raw / "notes", "notes")
    proofcrow.model.answer = "It is 6.3 A [1]"
    reply = proofcrow.ask("which fuse", model="notes").json()
    assert reply["citations"][0]["url"].startswith("https://site.test/a#fuses:~:text=The%20main%20fuse")
    assert reply["citations"][0]["place"] == "Fuses" and "anchors" not in proofcrow.model.last_text


# ── numbers in the answer ──────────────────────────────────────────────────────

ANSWER = ("The fuse is 6.3 A [1]. The lamp is green【2】, or red [1, 2]. Nothing says so [7]. See [this](https://a.test) "
          "and `list[1]`.\n\n```\nx = a[1]\n```\n\nIt runs on 12 V [Source 1].")


@pytest.mark.parametrize("size", [1, 3, 7, 1000])
def test_citations_are_the_same_however_the_answer_arrives(size):
    citer = Citer(read(passage(FUSE), passage(LAMP, "b.md")), linked=False)
    shown = "".join(citer.add(ANSWER[at:at + size]) for at in range(0, len(ANSWER), size)) + citer.rest()
    assert shown == ("The fuse is 6.3 A [1]. The lamp is green[2], or red [1][2]. Nothing says so . "
                     "See [this](https://a.test) and `list[1]`.\n\n```\nx = a[1]\n```\n\nIt runs on 12 V [1].")
    assert [(c.number, c.quote) for c in citer.citations] == [
        (1, "Replace the main fuse with a 6.3 A slow one."), (2, "| Power lamp | green |"),
        (1, ""), (2, "| Warning lamp | red |"), (1, "The amplifier runs on 12 V."),
    ]


FORGETFUL = ("Replace the main fuse with a 6.3 A one. The amplifier runs on 12 V. [1] Its colour is e.g. unknown.\n\n"
             "## The power lamp is green\n\n- The power lamp is green\n- The main fuse costs 3 dollars\n\nWhat does the amplifier run on? "
             "The amplifier, the documents say, runs on:\n\n```\nThe amplifier runs on 12 V.\n```\n\nThe amplifier runs on 12 V [1]. The amplifier runs on 12 V")


@pytest.mark.parametrize("size", [1, 2, 5, 9, 1000])
def test_a_sentence_that_the_model_gave_no_number_gets_one(size):
    """Only where one place surely says the same: not on a heading, a question, code or anything with another number."""
    citer = Citer(read(passage(FUSE), passage(LAMP, "b.md")), linked=False, question="How do I repair it?", fill=True)
    shown = "".join(citer.add(FORGETFUL[at:at + size]) for at in range(0, len(FORGETFUL), size)) + citer.rest()
    assert shown == ("Replace the main fuse with a 6.3 A one [1]. The amplifier runs on 12 V. [1] Its colour is e.g. unknown.\n\n"
                     "## The power lamp is green\n\n- The power lamp is green [2]\n- The main fuse costs 3 dollars\n\nWhat does the amplifier run on? "
                     "The amplifier, the documents say, runs on:\n\n```\nThe amplifier runs on 12 V.\n```\n\nThe amplifier runs on 12 V [1]. The amplifier runs on 12 V [1]")
    assert [(c.number, c.added) for c in citer.citations] == [(1, True), (1, False), (2, True), (1, False), (1, True)]
    assert citer.citations[0].quote == "Replace the main fuse with a 6.3 A slow one."


@pytest.mark.parametrize("said", [
    "The documents don't say what the main fuse is.", "Replace the main fuse with a 10 A one.", "I couldn't find the power lamp of the amplifier.",
])
def test_what_no_place_says_gets_no_number(said):
    citer = Citer(read(passage(FUSE), passage(LAMP, "b.md")), linked=False, question="What is the main fuse, and the power lamp of the amplifier?", fill=True)
    assert citer.add(said) + citer.rest() == said and not citer.citations


def test_links_go_back_to_plain_numbers_for_the_model():
    citer = Citer(read(passage(FUSE, url="https://site.test/a_(b)")), linked=True)
    shown = citer.add("The fuse is 6.3 A [1].") + citer.rest()
    assert "[\\[1\\]](<https://site.test/a_(b)#:~:text=" in shown
    assert without_links(shown) == "The fuse is 6.3 A [1]."
    assert not MARK.search("[1](https://a.test)")


@pytest.mark.parametrize("linked", [True, False])
def test_a_streamed_answer_cites_as_a_whole_one_does(filled, linked):
    filled.model.answer = "A keyword activates it [1]. It can also be always on [1]. This is made up [9]."
    whole = filled.ask("what activates a lorebook entry", list_sources=linked).json()
    streamed = filled.ask("what activates a lorebook entry", list_sources=linked, stream=True)
    assert stream_text(streamed) == whole["choices"][0]["message"]["content"]
    assert "[9]" not in stream_text(streamed)
    last = stream_events(streamed)[-1]
    assert last["citations"] == whole["citations"] and len(last["citations"]) == 2
    assert last["sources"] == whole["sources"] and [s["cited"] for s in last["sources"]].count(True) == 1
    assert bool(re.search(r"\[\\\[1\\\]\]\(", stream_text(streamed))) is linked

    message = whole["choices"][0]["message"]
    assert last["choices"][0]["delta"]["annotations"] == message["annotations"], "as OpenAI sends those of a web search"
    marks = [message["content"][each["url_citation"]["start_index"]:each["url_citation"]["end_index"]] for each in message["annotations"]]
    assert len(marks) == 2 and all((mark == "[1]") is not linked and mark.startswith("[") and mark[-1] in ")]" for mark in marks)
    assert [each["url_citation"]["url"] for each in message["annotations"]] == [each["url"] for each in whole["citations"]]
    assert all(each["type"] == "url_citation" and each["url_citation"]["title"] for each in message["annotations"])


def test_an_answer_without_citations_has_no_annotations(filled):
    filled.model.answer = "The documents don't say."
    assert "annotations" not in filled.ask("what activates a lorebook entry").json()["choices"][0]["message"]
    assert not any("annotations" in event["choices"][0]["delta"] for event in stream_events(filled.ask("what activates it", stream=True)))


# ── opening documents ──────────────────────────────────────────────────────────

@pytest.fixture
def library(proofcrow):
    proofcrow.add("notes", {"a b.md": "# A\n\n<script>alert(1)</script> the fuse"})
    proofcrow.write("notes", ".hidden.md", "secret")
    proofcrow.write("notes", "data.json", "{}")
    (proofcrow.raw.parent / "outside.md").write_text("secret")
    return proofcrow


def test_a_text_opens_as_plain_text(library):
    with library.client() as client:
        shown = client.get("/documents/notes/a%20b.md")
    assert shown.headers["content-type"] == "text/plain; charset=utf-8" and "<script>" in shown.text
    assert shown.headers["x-content-type-options"] == "nosniff"


@pytest.mark.parametrize("path", [
    "notes/.hidden.md", "notes/data.json", "notes/..%2F..%2Foutside.md", "..%2F..%2Fx/outside.md", "notes/a%20b.meta.json",
    "nowhere/a.md", "notes/%2Fetc%2Fhosts.txt", "notes/none.md",
])
def test_nothing_else_opens(library, path):
    with library.client() as client:
        reply = client.get(f"/documents/{path}")
    assert reply.status_code == 404 and "secret" not in reply.text


def test_a_link_for_another_device_carries_a_pass_for_one_document(library, monkeypatch):
    library.write("notes", "b.md", "# B\n\nthe lamp")
    monkeypatch.setattr(library.settings, "PUBLIC_ADDRESS", "http://192.168.1.20:8765")
    library.load()
    library.ingest.ingest_corpus(library.raw / "notes", "notes")
    from importlib import import_module
    link = import_module("app.places").link(library.retriever.HybridRetriever("notes").retrieve("fuse")[0])
    assert link.startswith("http://192.168.1.20:8765/documents/notes/a%20b.md?pass=")
    path = link.partition("8765")[2].partition("#")[0]
    outside = {"host": "192.168.1.20:8765"}
    with library.client() as client:
        assert client.get(path, headers=outside).status_code == 200
        assert client.get(path.replace("a%20b", "b"), headers=outside).status_code == 401
        assert client.get(path.partition("?")[0], headers=outside).status_code == 401
        assert client.get(f"/v1/collections?{path.partition('?')[2]}", headers=outside).status_code == 401
        assert client.get("/documents/notes/a%20b.md").status_code == 200, "this computer needs no pass"


def test_the_original_is_kept_beside_the_text(tmp_path):
    import preprocess

    (tmp_path / "in.PDF").write_bytes(b"one")
    preprocess._keep_original(tmp_path / "in.PDF", tmp_path / "in.txt")
    preprocess._keep_original(tmp_path / "in.PDF", tmp_path / "in.txt")
    kept = tmp_path / "in.original.pdf"
    assert kept.read_bytes() == b"one" and not list(tmp_path.glob("*.part"))
    (tmp_path / "in.PDF").unlink()
    assert kept.read_bytes() == b"one"


# ── sentences as they stand in a document ──────────────────────────────────────

@pytest.mark.parametrize("text, found", [
    ("It runs on 12 V. Mr. Hall, e.g. in v. 3.2, disagrees.", ["It runs on 12 V.", "Mr. Hall, e.g. in v. 3.2, disagrees."]),
    ("- One thing\n  goes on here\n- Another", ["One thing\n  goes on here", "Another"]),
    ("See [the page](https://a.test/x.html \"A. B. C.\") now. Then stop.",
     ["See [the page](https://a.test/x.html \"A. B. C.\") now.", "Then stop."]),
    ("Run it:\n\n```\n# not a heading\nborg list. Then\n```\nDone", ["Run it:", "# not a heading", "borg list. Then", "Done"]),
    ("Name\n:   What it means", ["Name", "What it means"]),
    ("| A | B |\n|---|---|\n| 1 | 2 |", ["| A | B |", "| 1 | 2 |"]),
    ("保险丝是六安培。灯是绿色的。", ["保险丝是六安培。", "灯是绿色的。"]),
])
def test_sentences(text, found):
    parts = places.sentences(text)
    assert [part.text for part in parts] == found
    assert all(text[part.start:].startswith(part.text) for part in parts)


def test_a_piece_from_the_middle_of_a_code_block_stays_code():
    from app.splitting import split

    text = "Run this:\n\n```\n" + "\n".join(f"step --number {n} *all*" for n in range(60)) + "\n```\n\nThat is it."
    pieces = list(split(text, 100, 10))
    assert [piece.in_code for piece in pieces] == [False] + [True] * (len(pieces) - 1)
    held = passage(pieces[2].text, url="https://site.test/a", in_code=True)
    quote = places.best_quote("step number 22", [held])
    assert places.link(held, quote.start, quote.text).endswith("#:~:text=step%20%2D%2Dnumber%2022%20%2Aall%2A")


def test_a_long_sentence_is_quoted_in_part():
    text = " ".join(f"word{n}" for n in range(100)) + " with the fuse of 6.3 A at the end."
    quote = places.best_quote("The fuse is 6.3 A", [passage(text)])
    assert "6.3 A" in quote.text and len(quote.text.split()) <= places.LONG // 2


def test_the_question_helps_where_the_answer_is_short():
    lines = "Pin one is the shield. Pin two is hot. Pin one to pin one beeps."
    assert places.best_quote("Pin one.", [passage(lines)], question="Which pin is the shield?").text == "Pin one is the shield."
    lost = places.best_quote("Altogether 72.", [passage(lines)], question="Which pin is hot?")
    assert (lost.text, lost.fit) == ("Pin two is hot.", 0)


# ── the benchmark's own check ──────────────────────────────────────────────────

def test_a_page_is_searched_as_a_browser_does():
    from bs4 import BeautifulSoup

    from benchmark.links import Page

    page = Page(BeautifulSoup("""<title>Fuse</title><h2 id="f">Fuses</h2><p>The <b>main</b> fuse<br>is 6.3 A.</p>
      <!-- hidden --><script>var hidden</script><pre>one two\nthree</pre><p>The end</p>""", "html.parser"))
    assert page.between("the main fuse") and page.between("The main", "6.3 A.") == "the main fuse\nis 6.3 a."
    for nowhere in ("fuse is", "ain fuse", "hidden", "two three"):
        assert page.between(nowhere) == ""
    assert not page.between("The end", "The main"), "the end has to come after the beginning"
    assert page.blocks[page.anchors["f"]] == "fuses"


def test_citations_open_the_right_place_in_the_benchmarks_own_documents(proofcrow, tmp_path, monkeypatch):
    from benchmark import links, materials
    from benchmark.question_set import read_all

    monkeypatch.setattr(materials, "READ", tmp_path)
    monkeypatch.setattr(proofcrow.settings, "RAW_DIR", tmp_path)
    proofcrow.load()
    own = [folder.name for folder in materials.WRITTEN.iterdir()]
    for name in own:
        materials.read_folder(materials.WRITTEN / name, name)
    followed = list(links.follow([q for q in read_all() if q.answerable and q.collection in own]))
    wrong = [(f.question, f.wrong) for f in followed if f.wrong]
    assert len(followed) > 100 and len(wrong) <= 1, wrong


@pytest.mark.parametrize("link, wrong", [
    ("https://a.test/x#:~:text=It%20runs%20on%2012%20V.", ""),
    ("https://a.test/x#:~:text=Not%20there", "a browser can't find"),
    ("https://a.test/x#gone:~:text=It%20runs", "the page has no #gone"),
    ("https://a.test/x", "it doesn't go to a sentence"),
    ("https://a.test/x#:~:text=far%20away", "letters away"),
])
def test_a_wrong_link_is_noticed(tmp_path, monkeypatch, link, wrong):
    from benchmark import links, materials

    (tmp_path / "notes").mkdir()
    (tmp_path / "notes" / "x.md").write_text(f"far away\n\n{'other words ' * 200}\n\nIt runs on 12 V.")
    monkeypatch.setattr(materials, "ORIGINALS", tmp_path)
    fault = links._fault(link, passage("", "x.md"), "It runs on 12 V")
    assert wrong in fault and bool(fault) is bool(wrong)
