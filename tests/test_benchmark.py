"""The benchmark has to be right itself, or its scores mean nothing."""

import json
import re
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from benchmark import __main__ as command
from benchmark import materials, rerankers, review, run, scoring
from benchmark.question_set import (
    USES,
    Question,
    Quote,
    holds,
    missing_facts,
    problems,
    proves,
    read_all,
    same_file,
)

QUESTIONS = read_all()
WRITTEN = [folder.name for folder in materials.WRITTEN.iterdir()]


def question(id="q-1", kind="fact", collection="household", **parts) -> Question:
    parts = {
        "ask": "How much is the rent?", "answer": "1,215 a month.", "facts": ("1,215",),
        "proof": ((Quote("lease.md", "The rent is 1,215 a month"),),), **parts,
    }
    if kind == "none":
        parts |= {"facts": (), "proof": (), "near": (Quote("lease.md", "The rent is 1,215 a month"),)}
    return Question(id=id, kind=kind, collection=collection, **parts)


# ── the questions ──────────────────────────────────────────────────────────────

def test_there_are_enough_questions_of_enough_kinds():
    """What the definition of done asks for, apart from the owner's own collections."""
    assert len(QUESTIONS) >= 200
    assert sum(not q.answerable for q in QUESTIONS) >= 40
    assert len({q.collection for q in QUESTIONS}) >= 8
    assert {q.use for q in QUESTIONS} == set(USES.values())
    assert sum(q.kind == "several" for q in QUESTIONS) >= 40


@pytest.fixture(scope="module")
def prepared(tmp_path_factory) -> dict[str, dict[str, str]]:
    """The documents written for the benchmark, read by Proofcrow's own readers. These need no download."""
    folder = tmp_path_factory.mktemp("read")
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(materials, "READ", folder)
        for name in WRITTEN:
            assert materials.read_folder(materials.WRITTEN / name, name) > 5
    return materials.documents(folder)


def test_every_quote_is_in_the_documents_written_for_the_benchmark(prepared):
    assert problems([q for q in QUESTIONS if q.collection in WRITTEN], prepared) == []


def test_questions_about_downloaded_documents_are_in_order_apart_from_their_quotes():
    found = problems([q for q in QUESTIONS if q.collection not in WRITTEN], {})
    assert [problem for problem in found if "there is no document" not in problem] == []


def test_a_faulty_question_is_noticed():
    documents = {"household": {"lease.md": "The rent is 1,215 a month."}}
    good = question()
    assert problems([good], documents) == []
    faults = {
        "used twice": [good, good],
        "not in lease.md": [replace(good, proof=((Quote("lease.md", "The rent is 1,300 a month"),),))],
        "no document 'bill.md'": [replace(good, proof=((Quote("bill.md", "The rent is 1,215 a month"),),))],
        "leaves out ['deposit']": [replace(good, facts=("deposit",))],
        "only 'several'": [replace(good, kind="several")],
        "needs proof and facts": [replace(good, facts=())],
        "3 to 30 words": [replace(good, proof=((Quote("lease.md", "The rent"),),))],
        "has a near passage": [replace(good, kind="none")],
    }
    for words, questions in faults.items():
        assert any(words in problem for problem in problems(questions, documents)), words


# ── matching ───────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("passage", [
    "## Rent\n\nThe rent is 1,215 a month, paid by bank transfer.",
    "THE RENT IS\n1,215 a month",
    "The **rent** is [1,215](https://example.com/a_(b)?x=99 \"see 77\") a month",
    "The re-\nnt is 1,215 a month",
])
def test_a_quote_is_found_however_the_passage_is_set_out(passage):
    assert holds(passage, "The rent is 1,215 a month")


@pytest.mark.parametrize("passage", [
    "The rent is 1,140 a month",
    "The rent is 11,215 a month",
    "The rent is due every month",
    "",
])
def test_another_number_is_never_taken_for_the_right_one(passage):
    assert not holds(passage, "The rent is 1,215 a month")


def test_near_identical_products_are_told_apart():
    assert not holds("The Tern 3 can sound 16 notes at the same time", "The Tern 2 can sound 16 notes at the same time")
    assert not holds("- Notes at once: 160", "- Notes at once: 16")


def test_a_quote_cut_by_the_edge_of_a_passage_counts_when_most_of_it_is_there():
    quote = "The premium counts on 12,000 km a year and is paid in March by bank transfer"
    assert holds("before. The premium counts on 12,000 km a year and is paid in March by", quote)
    assert not holds("before. The premium counts on", quote)
    assert not holds("km a year and is paid in March by bank transfer. After", quote), "its number is missing"
    assert not holds("The premium counts on 12,000 km a year and is paid in March by nobody at all, it seems", quote)


def test_a_few_letters_read_wrongly_still_count():
    quote = "Turn the boiler off and wait half an hour before you open the blue lever"
    assert holds("1. Turn the boi1er off".replace("1er", "ler") + " and wait haIf an hour before you opcn the blue lever", quote)
    assert not holds("Turn the heater on and wait an hour before you close the red lever", quote)


@pytest.mark.parametrize(("stored", "wanted", "same"), [
    ("faq.html.md", "faq.html", True),
    ("usage/check.html.md", "usage/check.html", True),
    ("usage/check.html.md", "check.html", True),
    ("precheck.html.md", "check.html", False),
    ("eyes17.txt", "eyes17", True),
    ("emcee.md", "emcee.md", True),
])
def test_file_names(stored, wanted, same):
    assert same_file(stored, wanted) is same


def test_proof_counts_only_from_the_right_collection():
    q = question(kind="several", proof=(
        (Quote("lease.md", "The rent is 1,215 a month"), Quote("notes.md", "we pay 1,215 a month now")),
        (Quote("notes.md", "it was 1,140 a month before"),),
    ))
    text = "We pay 1,215 a month now. It was 1,140 a month before."
    assert proves("household", "notes.md", text, q) == {0, 1}
    assert proves("household", "lease.md", text, q) == set()
    assert proves("workshop", "notes.md", text, q) == set()


@pytest.mark.parametrize(("reply", "missing"), [
    ("The rent is **1,215** a month.", []),
    ("You pay 1215.00 euros.", []),
    ("You pay 11,215 euros.", ["1,215"]),
    ("You pay 1,215.50 euros.", ["1,215"]),
    ("I don't know.", ["1,215"]),
])
def test_facts_in_a_reply(reply, missing):
    assert missing_facts(reply, question()) == missing


def test_a_fact_can_be_said_in_two_ways():
    q = question(facts=("yes|allowed", "8"))
    assert missing_facts("Dogs are allowed, up to 8 kg", q) == []
    assert missing_facts("Dogs are allowed, up to 18 kg or 8.5", q) == ["8"]


# ── fetching ───────────────────────────────────────────────────────────────────

def debian_package(files: dict[str, bytes], packing: str = "zst") -> bytes:
    import io
    import lzma
    import tarfile

    import zstandard

    held = io.BytesIO()
    with tarfile.open(fileobj=held, mode="w") as tar:
        for name, content in files.items():
            entry = tarfile.TarInfo(name)
            entry.size = len(content)
            tar.addfile(entry, io.BytesIO(content))
        link = tarfile.TarInfo("./usr/share/doc/x/link.html")
        link.type, link.linkname = tarfile.SYMTYPE, "/etc/passwd"
        tar.addfile(link)
    body = zstandard.compress(held.getvalue()) if packing == "zst" else lzma.compress(held.getvalue())
    package = b"!<arch>\n"
    for name, content in (("debian-binary", b"2.0\n"), ("control.tar.zst", b"odd"), (f"data.tar.{packing}", body)):
        package += f"{name:<16}{0:<12}{0:<6}{0:<6}{100644:<8}{len(content):<10}`\n".encode() + content
        package += b"\n" * (len(content) % 2)
    return package


@pytest.mark.parametrize("packing", ["zst", "xz"])
def test_only_the_wanted_files_leave_a_package(packing):
    import gzip

    data = debian_package({
        "./usr/share/doc/x/a.html": b"A", "./usr/share/doc/x/deep/b.html": b"B", "./usr/share/doc/x/search.html": b"no",
        "./usr/share/doc/x/c.pdf.gz": gzip.compress(b"C"), "./usr/share/doc/y/d.html": b"no",
        "./usr/share/doc/x/../../../../../etc/e.html": b"no",
    }, packing)
    package = {
        "title": "x", "urls": ["http://example.com/x_1_all.deb"], "under": "usr/share/doc/x",
        "take": ["*.html", "c.pdf.gz"], "skip": ["search.html"], "name": {"a.html": "first.html"},
    }
    assert dict(materials.wanted_files(package, data)) == {"first.html": b"A", "deep/b.html": b"B", "c.pdf": b"C"}


class Web:
    """Stands in for the internet, and counts how often it is asked."""

    def __init__(self, pages: dict[str, bytes]):
        self.pages, self.asked = pages, []

    def get(self, url: str, **_):
        import httpx

        self.asked.append(url)
        found = self.pages.get(url)
        return httpx.Response(200 if found is not None else 404, content=found or b"", request=httpx.Request("GET", url))


def test_a_download_is_checked_and_kept(tmp_path, monkeypatch):
    import hashlib

    web = Web({"http://a/x.deb": b"changed", "http://b/x.deb": b"right"})
    monkeypatch.setattr(materials, "DOWNLOADS", tmp_path)
    monkeypatch.setattr(materials.httpx, "get", web.get)
    package = {"title": "x", "urls": ["http://a/x.deb", "http://b/x.deb"], "sha256": hashlib.sha256(b"right").hexdigest()}
    assert materials.fetch(package) == b"right"
    assert materials.fetch(package) == b"right"
    assert web.asked == ["http://a/x.deb", "http://b/x.deb"], "the second time it comes from disk"
    next(tmp_path.iterdir()).write_bytes(b"damaged")
    assert materials.fetch(package) == b"right"


def test_a_package_that_changed_or_is_gone_is_never_used(tmp_path, monkeypatch):
    monkeypatch.setattr(materials, "DOWNLOADS", tmp_path)
    monkeypatch.setattr(materials.httpx, "get", Web({"http://a/x.deb": b"changed"}).get)
    with pytest.raises(materials.MaterialError, match="(?s)has changed.*404"):
        materials.fetch({"title": "x", "urls": ["http://a/x.deb", "http://b/x.deb"], "sha256": "0" * 64})


def test_every_download_names_its_licence_and_checksum():
    for package in materials.packages():
        assert package["licence"] and package["home"].startswith("https://")
        assert re.fullmatch("[0-9a-f]{64}", package["sha256"])
        assert package["collection"] in USES


# ── scores ─────────────────────────────────────────────────────────────────────

def made_run(places: dict[str, list], questions: list[Question], **more) -> dict:
    return {
        "rehearsal": [], "code": "c1", "settings": {"CHUNK_SIZE": 1000}, "answers": True, "model": "m",
        "results": {
            q.id: {"mark": q.mark, "picked": places[q.id], "together": places[q.id],
                   "verdict": "right" if q.answerable else "declined"}
            for q in questions
        }, **more,
    }


FEW = [question(f"q-{n}", ask=f"Question {n}?") for n in range(1, 11)] + [question("q-11", kind="none")]


def test_all_parts_of_the_proof_have_to_be_found():
    assert scoring.in_top([1, 10], 10)
    assert not scoring.in_top([1, 11], 10)
    assert not scoring.in_top([1, None], 10)
    assert not scoring.in_top([], 10), "a question without proof can't earn a point for search"


def test_scores():
    places = {q.id: [1] for q in FEW} | {"q-1": [None], "q-2": [4], "q-11": []}
    made = made_run(places, FEW)
    made["results"]["q-3"]["verdict"] = "declined"
    made["results"]["q-11"]["verdict"] = "wrong"
    got = {name: s["score"] for name, s in scoring.scores(made, FEW).items()}
    assert got["top 10, in the right collection"] == 90
    assert got["top 3, in everything at once"] == 80
    assert got["answers: right"] == 90
    assert got["answers: says so when the documents don't know"] == 0
    assert got["answers: says it doesn't know when it should"] == 10
    spread = scoring.scores(made, FEW)["top 10, in the right collection"]
    assert spread["low"] < 90 <= spread["high"]
    assert scoring.scores(made, FEW) == scoring.scores(made, FEW), "the same run always gives the same ranges"


def test_two_runs_are_compared_over_the_questions_they_share():
    before = made_run({q.id: [1] for q in FEW}, FEW)
    after = made_run({q.id: [1] for q in FEW} | {"q-1": [None]}, FEW)
    after["results"]["q-2"]["mark"] = "another question"
    change = scoring.compare(before, after, FEW)[0]
    assert (change.before, round(change.after, 1), change.worse, change.better) == (100, 88.9, ["q-1"], [])


# ── the check that blocks a release ────────────────────────────────────────────

REVIEWED = {q.id: {"verdict": "right", "mark": q.mark} for q in FEW}


def objections(baseline, latest, *, code="c1", settings=None, reviewed=REVIEWED, reasons=None):
    return scoring.objections(baseline, latest, FEW, code, settings or {"CHUNK_SIZE": 1000}, reviewed, reasons or {})


def test_a_release_that_is_as_good_may_go_out():
    good = made_run({q.id: [1] for q in FEW}, FEW)
    assert objections(good, good) == []


def test_a_fall_needs_a_written_reason():
    good = made_run({q.id: [1] for q in FEW}, FEW)
    worse = made_run({q.id: [1] for q in FEW} | {"q-1": [None]}, FEW)
    found = objections(good, worse)
    assert any('"top 10, in the right collection" got worse by 10.0 points' in o and "q-1" in o for o in found)
    names = [o.split('"')[1] for o in found]
    assert objections(good, worse, reasons=dict.fromkeys(names, "too short")) == found
    assert objections(good, worse, reasons=dict.fromkeys(names, "Two questions moved, and here is why.")) == []


def test_wrongly_declining_more_often_is_a_fall_too():
    good = made_run({q.id: [1] for q in FEW}, FEW)
    shy = made_run({q.id: [1] for q in FEW}, FEW)
    shy["results"]["q-1"]["verdict"] = "declined"
    assert any("says it doesn't know when it should" in o for o in objections(good, shy))


def test_what_else_blocks_a_release():
    good = made_run({q.id: [1] for q in FEW}, FEW)
    assert "no score yet" in objections(good, None)[0]
    assert "no earlier score" in objections(None, good)[0]
    assert "only a rehearsal" in objections(good, {**good, "rehearsal": ["no reranker"]})[0]
    assert "has changed since it was scored" in objections(good, good, code="c2")[0]
    assert "other settings" in objections(good, good, settings={"CHUNK_SIZE": 500})[0]
    assert "answers were not scored" in objections(good, {**good, "answers": False})[0]
    unread = {**REVIEWED, "q-1": {"verdict": "unsure", "mark": FEW[0].mark}, "q-2": {"verdict": "right", "mark": "old"}}
    assert "2 questions have not been checked by a person: q-1, q-2" in objections(good, good, reviewed=unread)[0]
    old = made_run({q.id: [1] for q in FEW}, FEW)
    old["results"]["q-1"]["mark"] = "old"
    assert "1 questions are new or changed" in objections(good, old)[0]


def test_the_mark_of_the_code_changes_with_the_code(tmp_path, monkeypatch):
    (tmp_path / "app").mkdir()
    (tmp_path / "app/query.py").write_bytes(b"one\r\n")
    monkeypatch.setattr(run.settings, "BASE_DIR", tmp_path)
    first = run.mark_of_code()
    (tmp_path / "app/query.py").write_bytes(b"one\n")
    assert run.mark_of_code() == first, "Windows line endings aren't a change"
    (tmp_path / "app/query.py").write_bytes(b"two\n")
    assert run.mark_of_code() != first


def test_no_key_or_address_goes_into_a_score():
    names = run.scored_settings()
    assert "CHUNK_SIZE" in names and "EMBED_MODEL" in names
    assert not any(word in name for name in names for word in ("KEY", "URL", "DIR", "HOST"))


# ── checking by a person ───────────────────────────────────────────────────────

def test_a_batch_goes_round_the_collections_and_skips_what_is_checked():
    first = review.batch(QUESTIONS, {}, 20)
    assert len({q.id for q in first}) == 20
    assert len({q.collection for q in first}) == 10
    assert 3 <= sum(not q.answerable for q in first) <= 6
    checked = {q.id: {"verdict": "right", "mark": q.mark} for q in first}
    assert not {q.id for q in first} & {q.id for q in review.batch(QUESTIONS, checked, 20)}
    checked[first[0].id]["mark"] = "old"
    assert first[0] in review.batch(QUESTIONS, checked, len(QUESTIONS))


def test_the_page_shows_the_quote_in_its_place_and_nothing_can_run_from_it():
    q = question(ask="<script>alert(1)</script>")
    documents = {"household": {"lease.md": "First <b>words</b>. The *rent* is\n1,215 a month, paid early."}}
    page = review.page([q], documents)
    assert "<script>alert(1)" not in page and "&lt;b&gt;words" in page
    assert "<mark>The *rent* is\n1,215 a month</mark>, paid early." in page
    linked = {"household": {"lease.md": "## Rent[¶](#rent \"Link\")\n\nThe [rent](https://example.com/x) is **1,215** a month."}}
    assert "Rent\n\n<mark>The rent is 1,215 a month</mark>." in review.page([question()], linked)
    assert f'data-mark="{q.mark}"' in page
    assert not re.search(r"(src|href)=[\"']?http", page), "the page works without internet"


def test_verdicts_are_taken_in():
    a, b, c = FEW[:3]
    saved = json.dumps({"reviewer": "J <x>", "on": "2026-12-23T20:00:00Z", "verdicts": [
        {"id": a.id, "mark": a.mark, "verdict": "right", "note": ""},
        {"id": b.id, "mark": b.mark, "verdict": "wrong", "note": "it is\n 1,300"},
        {"id": c.id, "mark": "old", "verdict": "right", "note": ""},
    ]})
    reviewed, remarks = review.take_in(saved, FEW, {})
    assert reviewed[a.id] == {"verdict": "right", "mark": a.mark, "by": "J x", "on": "2026-12-23"}
    assert remarks == [f"{b.id}: wrong: it is 1,300", f"{c.id}: changed since the page was made, so it has to be checked again"]
    assert scoring.is_reviewed(a, reviewed) and not scoring.is_reviewed(b, reviewed) and c.id not in reviewed


# ── the whole thing, with Proofcrow's own search ───────────────────────────────────

@pytest.fixture
def bench(proofcrow, prepared, tmp_path, monkeypatch):
    """The benchmark over three small collections, with the usual stand-ins for the models."""
    read = tmp_path / "read"
    for name in ("household", "synths", "videos"):
        for file, text in prepared[name].items():
            (read / name / file).parent.mkdir(parents=True, exist_ok=True)
            (read / name / file).write_text(text, encoding="utf-8")
    monkeypatch.setattr(materials, "READ", read)
    monkeypatch.setattr(materials, "HOME", tmp_path)
    monkeypatch.setattr(proofcrow.ingest, "RAW_DIR", read)
    monkeypatch.setattr(run, "set_up", lambda changes, also=(): {})
    monkeypatch.setattr(command, "LATEST", tmp_path / "latest.json")
    monkeypatch.setattr(command, "OWN_QUESTIONS", tmp_path / "own")
    return proofcrow


def test_a_run_scores_proofcrows_own_search(bench, tmp_path, capsys):
    saved = tmp_path / "score.json"
    assert command.main(["run", "--only", "household", "synths", "videos", "--save", str(saved)]) == 0
    made = json.loads(saved.read_text("utf-8"))
    assert made["passages"]["everything"] == sum(n for name, n in made["passages"].items() if name != "everything")
    # Even the stand-in models find most of it, so a low score here is a fault in the benchmark
    assert made["scores"]["top 10, in the right collection"]["score"] > 60
    assert "answers: right" not in made["scores"]
    assert "Not found in the first 10" in capsys.readouterr().out


def test_answers_are_judged(bench, tmp_path, monkeypatch):
    verdicts = iter(["RIGHT", "DECLINED.", "Hmm", *["WRONG"] * 500])
    asked = []

    def complete(messages, options=None):
        from types import SimpleNamespace
        judging = messages[0]["content"] == run.JUDGE
        asked.append(judging)
        return SimpleNamespace(text=next(verdicts) if judging else "A reply", finish_reason="stop", usage={})

    import sys
    monkeypatch.setattr(sys.modules["app.model_server"], "complete", complete)
    monkeypatch.setattr(sys.modules["app.query"], "complete", complete)
    monkeypatch.setattr(run, "loaded_model", lambda: "test")
    monkeypatch.setattr(run.settings, "GUIDED_SEARCH", False)
    questions = [q for q in QUESTIONS if q.collection == "videos"]
    made = run.run(questions, [], rehearse=False, rerank=True, answers=True)
    got = [made["results"][q.id]["verdict"] for q in questions]
    assert got[:4] == ["right", "declined", "unclear", "wrong"]
    assert len(asked) == 2 * len(questions)
    assert made["results"][questions[0].id]["reply"] == "A reply"


def test_a_guided_run_scores_what_is_read_in_the_end(bench, tmp_path, capsys):
    """The stand-in model always asks for the same two things. What it looked for is kept for later."""
    bench.model.answer = lambda body: json.dumps({"missing": "more", "searches": ["rent", "deposit"], "useful": []})
    saved = tmp_path / "score.json"
    asked = ["run", "--only", "household", "--kind", "several", "--guided", "--save", str(saved)]
    assert command.main(asked) == 0
    made = json.loads(saved.read_text("utf-8"))
    several = [q.id for q in QUESTIONS if q.collection == "household" and q.kind == "several"]
    assert made["guided"] and sorted(made["results"]) == sorted(several)
    assert all(result["looked_for"][0] == ["rent", "deposit"] for result in made["results"].values())
    assert "what the model reads, in the right collection: needs several passages" in made["scores"]
    halves = []
    for part in ("1/2", "2/2"):
        assert command.main([*asked, "--part", part]) == 0
        halves += json.loads(saved.read_text("utf-8"))["results"]
    assert sorted(halves) == sorted(several)


def test_agreeing_that_there_is_no_answer_is_declining(monkeypatch, proofcrow):
    import sys
    from types import SimpleNamespace
    monkeypatch.setattr(sys.modules["app.model_server"], "complete", lambda *a: SimpleNamespace(text="Right"))
    assert run.judge(question(kind="none"), "The papers don't say.") == "declined"
    assert run.judge(question(), "1,215") == "right"


def test_your_own_questions_never_leave_text_behind(bench, tmp_path, monkeypatch, capsys):
    own = tmp_path / "own"
    own.mkdir()
    (own / "mine.toml").write_text(
        'collection = "household"\n[[question]]\nid = "mine-1"\nkind = "fact"\nask = "rent?"\nanswer = "1,215"\n'
        'facts = ["1,215"]\nproof = [["lease-2025.md", "The rent is 1,215 a month"]]\n', encoding="utf-8")
    monkeypatch.setitem(USES, "household", "your own collections")
    real = run.run

    def with_replies(*args):
        made = real(*args)
        for result in made["results"].values():
            result |= {"reply": "private", "doubts": ["private"]}
        return made

    monkeypatch.setattr(run, "run", with_replies)
    assert command.main(["run", "--only", "household"]) == 0
    capsys.readouterr()
    saved = (materials.HOME / "runs/last.json").read_text("utf-8")
    assert "mine-1" in saved and "private" not in saved


def test_the_commands_say_what_stands_in_the_way(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(command, "LATEST", tmp_path / "latest.json")
    monkeypatch.setattr(command, "BASELINE", tmp_path / "baseline.json")
    assert command.main(["gate"]) == 1
    assert "can't be released yet" in capsys.readouterr().out
    assert command.main(["baseline"]) == 1
    (tmp_path / "latest.json").write_text(json.dumps({"made": "2026-12-23T00:00:00", "rehearsal": []}))
    assert command.main(["baseline"]) == 0
    assert (tmp_path / "baseline.json").exists()


def test_a_setting_under_test_has_to_exist_and_fit(monkeypatch):
    import sys
    for name in ("app.store", "app.ingest", "app.retriever"):
        monkeypatch.delitem(sys.modules, name, raising=False)
    for wrong in ("NO_SUCH=1", "ANSWER_API_KEY=x", "CHUNK_SIZE=many", "PASSAGE_NOTES=1"):
        with pytest.raises(SystemExit):
            run.set_up([wrong])


def test_a_run_has_its_own_data_folder(monkeypatch, tmp_path):
    import sys
    for name in ("app.store", "app.ingest", "app.retriever"):
        monkeypatch.delitem(sys.modules, name, raising=False)
    for name in ("DATA_DIR", "RAW_DIR", "CHUNK_SIZE"):
        monkeypatch.setattr(run.settings, name, getattr(run.settings, name))
    monkeypatch.setattr(materials, "HOME", tmp_path)
    assert run.set_up(["CHUNK_SIZE=500"]) == {"CHUNK_SIZE": 500}
    assert run.settings.CHUNK_SIZE == 500
    assert Path(run.settings.DATA_DIR).is_relative_to(tmp_path / "runs")
    monkeypatch.setitem(sys.modules, "app.store", object())
    with pytest.raises(RuntimeError, match="already loaded"):
        run.set_up([])


def test_the_storage_comparison_measures_proofcrows_own(proofcrow, monkeypatch):
    from benchmark import stores

    monkeypatch.setattr(stores, "QUESTIONS", 20)
    result = stores.measure("lancedb", stores.Passages(400), proofcrow.data)
    assert result["meaning, right ones found, %"] == result["meaning in one folder, right ones found, %"] == 100
    assert result["words, ms"] > 0 and result["disk, MB"] > 0


# ── the reranker comparison ───────────────────────────────────────────────────

FOUND = [
    {"id": "one", "ask": "the fuse", "parts": 1, "texts": ["a lamp", "the fuse"], "proves": [[], [0]]},
    {"id": "two", "ask": "red lamp", "parts": 2, "texts": ["red lamp", "no", "the other half"], "proves": [[0], [], [1]]},
]


def test_a_place_counts_once_for_every_part_of_the_proof():
    assert rerankers.places(FOUND[1], [2, 1, 0]) == [3, 1]
    assert rerankers.places(FOUND[1], [0, 1]) == [1, None]


def test_rerankers_are_compared_on_the_same_passages(monkeypatch, tmp_path, capsys):
    class Stand:
        def __init__(self, name, length):
            self.name = name

        def score(self, question, texts):
            return [float(len(set(question.split()) & set(text.split()))) for text in texts]

    monkeypatch.setattr(rerankers, "CrossEncoder", Stand)
    monkeypatch.setattr(rerankers, "LateInteraction", Stand)
    monkeypatch.setattr(rerankers, "candidates", lambda: list(FOUND))
    rerankers.main(["stand-in", "some/LateOn", "--save", str(tmp_path / "scores.json")])
    lines = {tuple(line.split()[:2]): line.split() for line in capsys.readouterr().out.splitlines() if line}
    assert lines["no", "reranker"][-4:] == ["0.0", "100.0", "100.0", "2"]
    assert lines["stand-in", "30"][-4:] == ["50.0", "100.0", "100.0", "2"]
    assert json.loads((tmp_path / "scores.json").read_text())["some/LateOn"]["scores"]["one"] == [0, 2]


def test_a_comparison_stops_when_the_time_is_up(monkeypatch):
    monkeypatch.setattr(rerankers, "CrossEncoder", lambda name, length: SimpleNamespace(score=lambda q, t: [0.0] * len(t)))
    clock = iter(range(0, 10_000, 40))
    monkeypatch.setattr(rerankers.time, "perf_counter", lambda: next(clock))
    assert len(rerankers.measure("stand-in", FOUND * 5, 512, 1)["scores"]) == 1


def test_another_embedder_takes_every_place(proofcrow):
    import importlib

    from benchmark import run

    other = object()
    run._embed_with(other)
    for name in ("embedder", "facts", "ingest", "retriever"):
        assert importlib.import_module(f"app.{name}").get_embedder() is other
