"""The review list: three piles, strictness, claims, and collecting only what was approved."""

import importlib
import json
import random
import re
import time

import pytest

from tests.test_research import FIRST, Planner, world  # noqa: F401  (the fixture)
from tests.websites import page

PAGES = {
    "http://maker.example.com/fantom-8": ("this", "Fantom 8 is told here", "yes", "firmware 3.10"),
    "http://maker.example.com/manual": ("this", "Fantom 8 manual is told here", "no", "firmware 1.50"),
    "http://shop.example.com/buy": ("other", "Buy a Fantom 8 is told here", "unsaid", ""),
    "http://forum.example.com/live": ("this", "Live setups for the Fantom 8", "unsaid", ""),
    "http://blog.example.com/scenes": ("family", "Scenes that remain", "yes", "firmware 3.10"),
    "http://deep.example.com/fantom": ("neighbour", "Service notes is told here", "unsaid", ""),
}


class Reviewer(Planner):
    """A model that also labels pages and compares claims."""

    def __init__(self) -> None:
        super().__init__()
        self.first = {**FIRST, "limits": [{**FIRST["limits"][0], "must": False}]}
        self.claims: dict[str, list[dict]] = {}
        self.compared: list[dict] = []
        self.kinds: list[str] = []

    def __call__(self, body: dict) -> str:
        text, name = body["messages"][-1]["content"], body["response_format"]["json_schema"]["name"]
        self.kinds.append(name)
        if name == "ladder":
            return json.dumps({"family": "any keyboard of the Fantom series", "neighbours": "stage piano setups"})
        if name == "label":
            self.requests.append(text)
            url = next(url for url in PAGES if f'"{TITLES[url]}", at' in text)
            fits, words, answer, says = PAGES[url]
            checks = [{"number": int(n), "answer": "yes" if "Page is about" in rule or "about, or for" in rule else answer, "says": says,
                       "words": says if "firmware" in rule else words} for n, rule in re.findall(r"^(\d+)\. (.*)$", text, re.M)]
            return json.dumps({"about": "Fantom", "fits": fits, "fits_words": words, "kind": "guide", "date": "", "checks": checks})
        if name == "second":
            return json.dumps({"named": "Live setups", "answer": "another"})
        if name == "claims":
            return json.dumps({"claims": next((found for title, found in self.claims.items() if f'THE PAGE, "{title}"' in text), [])})
        if name == "questions":
            return json.dumps({"questions": []})
        if name == "pairs":
            return json.dumps({"pairs": self.compared})
        return super().__call__(body)


TITLES = {
    "http://maker.example.com/fantom-8": "Fantom 8", "http://maker.example.com/manual": "Fantom 8 manual",
    "http://shop.example.com/buy": "Buy a Fantom 8", "http://forum.example.com/live": "Live setups",
    "http://blog.example.com/scenes": "Scenes that remain", "http://deep.example.com/fantom": "Service notes",
}


@pytest.fixture
def desk(world):  # noqa: F811
    world.model = world.proofcrow.model.answer = Reviewer()
    for name in ("review", "sort", "claims"):
        setattr(world, name, importlib.import_module(f"app.research.{name}"))
    more = {"maker.example.com": {"/fantom-8": "It runs firmware 3.10.", "/manual": "It covers firmware 1.50."},
            "blog.example.com": {"/scenes": "Written for firmware 3.10."}}
    for site, pages in more.items():
        for path, text in pages.items():
            world.sites[site][path] = world.sites[site][path].replace("</main>", f"<p>{text}</p></main>")
    world.sites["forum.example.com"]["/live"] = page("Live setups", "Live setups for the Fantom 8, told by people who play it on "
                                                     "stage every week, with everything they do between two songs and why.")
    return world


@pytest.fixture
def sorted_run(desk):
    run = desk.find.Research.begin("Roland Fantom F8 on stage")
    run.run()
    desk.review.look_closely(run)
    return run


def names(desk, run, stop):
    return {pile: sorted(source.title for source, _ in pages) for pile, pages in desk.review.piles(run, stop).items()}


# ── the three piles: tests 40 and 44 ───────────────────────────────────────────

def test_the_piles_at_every_stop(desk, sorted_run):
    assert names(desk, sorted_run, "exact") == {
        "fits": ["Fantom 8"], "doesn't say": ["Live setups"],
        "doesn't fit": ["Buy a Fantom 8", "Fantom 8 manual", "Scenes that remain", "Service notes"]}
    assert names(desk, sorted_run, "close") == {
        "fits": ["Fantom 8", "Fantom 8 manual", "Live setups"], "doesn't say": [],
        "doesn't fit": ["Buy a Fantom 8", "Scenes that remain", "Service notes"]}
    assert "Scenes that remain" in names(desk, sorted_run, "related")["fits"]
    assert names(desk, sorted_run, "wide")["doesn't fit"] == ["Buy a Fantom 8"]


def test_moving_the_control_searches_nothing_and_asks_nothing(desk, sorted_run):
    visits, requests = len(desk.visits), len(desk.model.kinds)
    for stop in ("wide", "close", "exact", "related"):
        desk.review.move(sorted_run, stop)
        desk.review.piles(sorted_run)
    assert (len(desk.visits), len(desk.model.kinds)) == (visits, requests)
    assert desk.find.Research.load(sorted_run.folder).stop == "related"
    with pytest.raises(desk.find.ProofcrowError):
        desk.review.move(sorted_run, "loose")


def test_every_placement_shows_the_words_behind_it(desk, sorted_run):
    for stop in desk.sort.STOPS:
        for pile, pages in desk.review.piles(sorted_run, stop).items():
            for source, placing in pages:
                assert placing.why, (stop, pile, source.title)
                for reason, words in placing.why:
                    assert words in f"{source.title}\n{sorted_run.text_of(source)}"
                    assert words or reason.startswith("doesn't say")


def test_each_stop_says_what_it_means(desk, sorted_run):
    assert desk.sort.stops(sorted_run.subject, sorted_run.rules, sorted_run.around) == {
        "exact": "Roland Fantom 8, firmware: 3.0 or newer, and the page says so",
        "close": "Roland Fantom 8, with any firmware",
        "related": "any keyboard of the Fantom series",
        "wide": "Also stage piano setups",
    }
    sorted_run.rules[0].pinned = True
    assert desk.sort.stops(sorted_run.subject, sorted_run.rules, sorted_run.around)["related"] == \
        "any keyboard of the Fantom series, firmware: 3.0 or newer"


def test_a_new_rule_only_asks_about_itself(desk, sorted_run):
    before = len(desk.model.kinds)
    rule = desk.review.add_rule(sorted_run, "Fantom-06", never=True)
    desk.review.look_closely(sorted_run)
    asked = desk.model.kinds[before:]
    assert asked == ["label"] * 6 and "about, or for: Fantom-06" in desk.model.requests[-1] and "firmware" not in \
        desk.model.requests[-1].split("THE PAGE")[0].split("CHECKS")[1]
    assert all(rule.key in source.labels.rules for source in sorted_run.sources)
    assert not desk.review.piles(sorted_run, "wide")["fits"], "a pinned rule holds at every stop"
    desk.review.drop_rule(sorted_run, rule.key)
    assert desk.review.piles(sorted_run, "wide")["fits"]
    desk.review.look_closely(sorted_run)
    assert len(desk.model.kinds) == before + 6, "nothing is asked twice"


# ── what the model says is only taken when the page bears it out ───────────────

@pytest.fixture
def sorting(proofcrow):
    module = importlib.import_module("app.research.sort")
    module.Subject = importlib.import_module("app.research.request").Subject
    return module


@pytest.mark.parametrize("name, text, there", [
    ("Roland Fantom 8 (2019)", "The Fantom-X8 is", False), ("Roland Fantom 8", "the FANTOM-8 now", True),
    ("Roland Fantom 8", "Fantom 08", False), ("ASUS Rampage V Edition 10", "Rampage V Extreme", False),
    ("ASUS Rampage V Edition 10", "my Rampage 5 Edition 10", True), ("Technics SL-1200 MK2", "the SL-1200MKII arm", True),
    ("Technics SL-1200 MK2", "the SL-1200 MK7", False), ("Sony A7 IV", "a7 III", False), ("Canon EOS 5D Mark IV", "5D Mark 4", True),
    ("Canon EOS 5D Mark IV", "5D MkIII", False), ("PostgreSQL 17", "Postgres 17", True), ("sourdough bread", "anything", True),
])
def test_a_number_tells_a_thing_from_its_neighbours(sorting, name, text, there):
    assert sorting._names_it(sorting.Subject("x", name), text) is there


def test_a_page_about_a_neighbour_is_not_taken_for_the_thing(sorting):
    said = {"about": "Rampage V Extreme", "fits": "this", "fits_words": "settings for the Rampage V Extreme", "kind": "forum", "date": ""}
    labels = sorting._about(said, "Rampage V\nMy settings for the Rampage V Extreme", sorting.Subject("x", "ASUS Rampage V Edition 10"))
    assert labels.fits == "unsaid"


@pytest.mark.parametrize("fits, text, named, answer, becomes", [
    ("family", "On the Rampage V Edition 10 it held.", "Rampage V Edition 10", "same", "this"),
    ("other", "My Rampage holds 4.4 GHz.", "My Rampage", "open", "unsaid"),
    ("family", "On the Rampage V Extreme it held.", "Rampage V Extreme", "another", "family"),
    ("family", "On the Rampage V Extreme it held.", "Rampage V Extreme", "same", "family"),      # the page never names the Edition 10
    ("family", "On the Rampage V Edition 10 it held.", "words of its own", "same", "family"),    # which aren't on the page
    ("other", "Pigeons in the opera house.", None, "", "other"),                                 # not asked again
    ("this", "On the Rampage V Edition 10 it held.", None, "", "this"),
])
def test_a_page_beside_the_thing_gets_a_second_look(sorting, monkeypatch, fits, text, named, answer, becomes):
    asked = []
    monkeypatch.setattr(sorting.model, "planner", lambda: None)
    monkeypatch.setattr(sorting.model, "ask", lambda *_: asked.append(1) or {"named": named, "answer": answer})
    subject = sorting.Subject("x", "ASUS Rampage V Edition 10")
    labels = sorting._second_look(sorting.Labels("A page", fits, "words"), "A page", text, subject, None)
    assert labels.fits == becomes and bool(asked) == (named is not None)


@pytest.mark.parametrize("wanted, text, words, answer, becomes", [
    ("3.0 or newer", "In version 3.10 it also works.", "version 3.10", "yes", "yes"),
    ("3.0 or newer", "In version 2.5 it doesn't.", "version 2.5", "yes", "no"),          # Proofcrow compares by itself
    ("3.0 or newer", "In version 3.10 it also works.", "version 4.0", "yes", "unsaid"),  # which isn't on the page
    ("3.0 or newer", "It also works between 2 scenes.", None, "", "unsaid"),             # nothing that could tell it
    ("Broadwell-E", "It holds 4.4 GHz.", None, "", "unsaid"),
])
def test_a_limit_the_model_passed_over_is_asked_about_again(sorting, monkeypatch, wanted, text, words, answer, becomes):
    asked = []
    monkeypatch.setattr(sorting.model, "planner", lambda: None)
    monkeypatch.setattr(sorting.model, "ask", lambda *_: asked.append(1) or {"checks": [{"number": 1, "words": words, "says": words, "answer": answer}]})
    rule, never = sorting.Rule("firmware", wanted), sorting.Rule("", "the 8 EX", never=True)
    labels = sorting.Labels("Fantom 8", "this", "Fantom 8", rules={rule.key: sorting.Label(), never.key: sorting.Label()})
    sorting._look_for_missed(labels, "Fantom 8", text, sorting.Subject("x", "Roland Fantom 8"), [never, rule], None)
    assert labels.rules[rule.key].answer == becomes and bool(asked) == (words is not None)


@pytest.mark.parametrize("wanted, says, answer", [
    ("1903 or newer", "BIOS 1801", "no"), ("1903 or newer", "2001", "yes"), ("1903 or newer", "1903", "yes"),
    ("3.0 or later", "firmware 3", "yes"), ("from 2025 on", "2024", "no"), ("up to 2000 m", "1500 m", "yes"),
    ("before 1950", "1960", "no"), ("Broadwell-E", "6850K", ""), ("1903 or newer", "1801 and 1903", ""),
])
def test_numbers_are_compared_by_proofcrow_itself(sorting, wanted, says, answer):
    assert sorting._compared(wanted, says) == answer


@pytest.mark.parametrize("words, found", [
    ("It runs at 1.35 V.", "It runs at 1.35 V."), ("runs with 1.35 V on it", "It runs at 1.35 V on it, all day."),
    ("It runs at 1.45 V.", ""), ("the moon is made of cheese", ""), ("", ""),
])
def test_words_that_are_not_on_the_page_are_not_shown(sorting, words, found):
    text = "Notes\nIt runs at 1.35 V. It runs at 1.35 V on it, all day." if "with" in words else "Notes\nIt runs at 1.35 V. The end."
    assert sorting.found_words(words, text) == found


def test_an_answer_without_words_counts_as_not_said(sorting):
    rule = sorting.Rule("chip", "Broadwell-E")
    assert sorting._checked({"answer": "yes", "says": "Broadwell-E", "words": "made for Haswell"}, rule, "A page.").answer == "unsaid"
    assert sorting._checked({"answer": "maybe"}, rule, "A page.").answer == "unsaid"


def test_a_long_page_is_read_where_it_speaks_of_the_thing(sorting):
    filler = "\n\n".join(f"Paragraph {n} tells of the weather and the sea at length, and of nothing else that matters." for n in range(900))
    text = f"Start here.\n\n{filler}\n\nOn the Fantom 8 with firmware 3.10 it works.\n\n{filler}"
    short = sorting.excerpt(text, sorting.Subject("x", "Roland Fantom 8"), [sorting.Rule("firmware", "3.0 or newer")])
    assert short.startswith("Start here.") and "On the Fantom 8 with firmware 3.10 it works." in short and "[...]" in short
    assert len(short) < len(text) / 4


# ── removing and more like it ──────────────────────────────────────────────────

def test_a_removed_page_stays_out_of_later_runs(desk, sorted_run):
    desk.review.remove(sorted_run, "http://www.maker.example.com/manual/")
    assert "Fantom 8 manual" not in sum(names(desk, sorted_run, "wide").values(), [])
    desk.model.plans = [["Fantom 8 owner's manual"]]
    later = desk.find.Research.begin("Fantom")
    later.run()
    assert "Fantom 8 manual" not in {source.title for source in later.sources} and later.sources
    desk.review.bring_back(sorted_run, "http://maker.example.com/manual")
    desk.model.plans = [["Fantom 8 owner's manual"]]
    last = desk.find.Research.begin("Fantom")
    last.run()
    assert "Fantom 8 manual" in {source.title for source in last.sources}


def test_more_like_a_good_page(desk, sorted_run):
    desk.results["stage keyboard diary"] = ["http://diary.example.com/tour"]
    desk.sites["diary.example.com"] = {"/tour": page("Fantom 8 tour diary")}
    desk.model.plans = [["stage keyboard diary"]]
    source = desk.review.find_source(sorted_run, "http://forum.example.com/live")
    assert sorted_run.more_like(source) == 1
    assert '"Live setups" at forum.example.com' in next(text for text in reversed(desk.model.requests) if "more like it" in text)


# ── collecting ─────────────────────────────────────────────────────────────────

def test_only_what_was_approved_gets_into_a_collection(desk, sorted_run):
    raw = desk.settings.RAW_DIR
    assert not list(raw.iterdir()), "finding and sorting add nothing"
    result = desk.review.collect(sorted_run, "My Fantom!", ["http://maker.example.com/fantom-8", "http://forum.example.com/live"])
    assert result.collection == "my_fantom" or result.collection == "My_Fantom"
    assert sorted(path.name for path in raw.rglob("*.md")) == ["Fantom_8.md", "Live_setups.md"]
    details = json.loads(next(raw.rglob("Fantom_8.meta.json")).read_text("utf-8"))
    assert details["url"] == "http://maker.example.com/fantom-8" and details["product"] == "Fantom"
    assert result.passages == 2 and {p.details["title"] for p in desk.proofcrow.passages(result.collection)} == {"Fantom 8", "Live setups"}
    desk.review.collect(sorted_run, "My Fantom!", ["http://maker.example.com/fantom-8"])
    assert len(list(raw.rglob("*.md"))) == 2, "a page that is there already isn't doubled"


def test_nothing_is_collected_without_an_address(desk, sorted_run):
    for urls, code in (([], "nothing_approved"), (["http://elsewhere.example.com/"], "source_not_found")):
        with pytest.raises(desk.find.ProofcrowError) as error:
            desk.review.collect(sorted_run, "x", urls)
        assert error.value.code == code
    desk.review.remove(sorted_run, "http://forum.example.com/live")
    with pytest.raises(desk.find.ProofcrowError, match="You removed this page"):
        desk.review.collect(sorted_run, "x", ["http://forum.example.com/live"])
    assert not list(desk.settings.RAW_DIR.iterdir())


def test_another_page_with_the_same_title_is_kept_too(desk, sorted_run):
    folder = desk.settings.RAW_DIR / "x"
    folder.mkdir()
    (folder / "Fantom_8.md").write_text("mine", encoding="utf-8")
    desk.review.collect(sorted_run, "x", ["http://maker.example.com/fantom-8"])
    assert (folder / "Fantom_8.md").read_text("utf-8") == "mine" and len(list(folder.glob("*.md"))) == 2


def test_videos_and_pdfs_are_collected_by_their_own_readers(desk, sorted_run, monkeypatch):
    import preprocess
    import yt_fetch_transcripts

    monkeypatch.setattr(yt_fetch_transcripts, "_download_transcript", lambda video: [(1.0, "word " * 60)] if video == "abcdefghijk" else [])
    monkeypatch.setattr(preprocess, "process_file", lambda pdf, out: out.write_text("--- Page 1 ---\n\nThe fuse is 6.3 A.", "utf-8") and
                        out.with_name(f"{out.stem}.meta.json").write_text('{"title": "001-x", "pages": 1}', "utf-8"))
    make = desk.find.Source
    sorted_run.sources += [
        make("https://www.youtube.com/watch?v=abcdefghijk", "Tour", "youtube.com", "video", "x", 9, published="2026-01-02"),
        make("https://www.youtube.com/watch?v=00000000000", "Silent", "youtube.com", "video", "x", 9),
        make("https://docs.example.com/a.pdf", "Service manual", "docs.example.com", "pdf", "x", 9),
    ]
    result = desk.review.collect(sorted_run, "x", [source.url for source in sorted_run.sources[-3:]])
    assert result.missed == {"https://www.youtube.com/watch?v=00000000000": "The video has no captions that Proofcrow can read."}
    folder = desk.settings.RAW_DIR / "x"
    assert (folder / "Tour.captions.json").exists()
    assert json.loads((folder / "Service_manual.meta.json").read_text("utf-8")) == {
        "title": "Service manual", "pages": 1, "url": "https://docs.example.com/a.pdf"}


# ── claims: test 43 ────────────────────────────────────────────────────────────

@pytest.fixture
def claims(proofcrow):
    return importlib.import_module("app.research.claims")


def texts(claims, **pages):
    return {url: claims.Text(url, url, text, "2026-01-01", links) for url, (text, links) in
            {f"https://{site.replace('_', '.')}/": each if isinstance(each, tuple) else (each, set()) for site, each in pages.items()}.items()}


ONE = "After a month of tests I run the memory at 1.35 volts, which stayed cool and never gave an error in all that time."


@pytest.mark.parametrize("other, alone", [
    ("In our lab the modules were stable with 1.35 V for a week, and the heat spreader hardly got warm.", True),
    (f"Found on a forum: {ONE} Good to know!", False),
    ("According to one.example.com the right value is 1.35 V, as many have written since.", False),
    (("Others had the same result with 1.35 V in their own machines.", {"https://one.example.com/"}), False),
])
def test_copies_and_pages_that_lead_to_each_other_count_once(claims, other, alone):
    pages = texts(claims, one_example_com=ONE, two_example_net=other)
    made = [claims.Claim(url, "memory", "", "safe voltage", "1.35 V", page.text) for url, page in pages.items()]
    assert claims.independent(*made, pages) is alone
    assert claims._origins(made, pages) == (2 if alone else 1)


def test_two_pages_of_one_owner_count_once(claims):
    pages = texts(claims, one_example_com=ONE, forum_example_com="Something quite different, 1.35 V.")
    assert claims._origins([claims.Claim(url, "m", "", "q", "a", page.text) for url, page in pages.items()], pages) == 1
    assert claims._owner("https://shop.maker.co.uk/x") == "maker.co.uk"


def compare(claims, monkeypatch, made, pages, *said):
    """With a model that says this about the pairs: the numbers of two claims, and its verdict."""
    def verdicts(server, request, *_):
        asked = [tuple(next(n for n, claim in enumerate(made) if claim.words in words) for words in pair)
                 for pair in re.findall(r"First: (.*)\nSecond: (.*)", request)]
        return {"pairs": [{"pair": asked.index((a, b)) + 1, "question": "voltage", "verdict": verdict} for a, b, verdict in said if (a, b) in asked]}

    monkeypatch.setattr(claims.model, "ask", verdicts)
    return claims.compare(made, pages, lambda texts: [[1.0, 0.0]] * len(texts), None)


def three_voltages(claims):
    pages = texts(claims, one_example_com=ONE, two_example_net="Stable at 1.35 V here for a week.", three_example_org="Give it 1.5 V or it fails.")
    return pages, [claims.Claim(url, "memory", "", "safe voltage", answer, page.text)
                   for (url, page), answer in zip(pages.items(), ("1.35 volts", "1.35 V", "1.5 V"), strict=True)]


def test_agreed_disputed_and_single(claims, monkeypatch):
    pages, made = three_voltages(claims)
    assert [each.state for each in compare(claims, monkeypatch, made[:2], pages, (0, 1, "same"))] == ["agreed"]
    found = compare(claims, monkeypatch, made, pages, (0, 1, "same"), (1, 2, "opposite"))
    assert [(each.state, each.question) for each in found] == [("disputed", "voltage")]
    assert [[claim.answer for claim in answer] for answer in found[0].answers] == [["1.35 volts", "1.35 V"], ["1.5 V"]]
    assert [each.state for each in compare(claims, monkeypatch, made, pages)] == ["single source"] * 3
    assert [each.state for each in compare(claims, monkeypatch, made, pages, (0, 1, "other"), (0, 2, "other"))] == ["single source"] * 3


@pytest.mark.parametrize("said", [
    [{"pair": 9, "verdict": "same"}, {"pair": "a"}, "nothing", {"verdict": "opposite"}], "nothing", None,
    [{"pair": 1, "verdict": "perhaps", "question": None}],
])
def test_a_reply_of_no_use_leaves_single_sources(claims, monkeypatch, said):
    pages, made = three_voltages(claims)
    monkeypatch.setattr(claims.model, "ask", lambda *_: {"pairs": said})
    assert [each.state for each in claims.compare(made, pages, lambda texts: [[1.0, 0.0]] * len(texts), None)] == ["single source"] * 3


def test_what_contradicts_a_claim_never_stands_beside_it(claims, monkeypatch):
    """Even when the model says that each of them agrees with a third."""
    pages = texts(claims, one_example_com="It hums.", two_example_net="Some noise is there.", three_example_org="It is silent.")
    made = [claims.Claim(url, "amplifier", "", "noise", page.text, page.text) for url, page in pages.items()]
    [found] = compare(claims, monkeypatch, made, pages, (0, 1, "same"), (1, 2, "same"), (0, 2, "opposite"))
    assert found.state == "disputed" and [[claim.answer for claim in answer] for answer in found.answers] == [
        ["It hums.", "Some noise is there."], ["It is silent."]]


def test_every_claim_is_shown_once_whatever_the_model_says(claims, monkeypatch):
    chance = random.Random(5)
    for _ in range(300):
        pages = {f"https://s{n}.example{n}.com/": claims.Text("", "", " ".join(f"w{n}x{k}" for k in range(20))) for n in range(chance.randint(1, 6))}
        made = [claims.Claim(chance.choice(list(pages)), chance.choice(["tern 3", "tern 2", "bed"]), chance.choice(["", "v1", "v2"]), f"q{n}",
                             chance.choice(["1 V", "2 V", "yes"]), f"words {n}") for n in range(chance.randint(0, 14))]
        monkeypatch.setattr(claims.model, "ask", lambda *_: {"pairs": [
            {"pair": n, "question": "", "verdict": chance.choice(["same", "opposite", "other"])} for n in range(8) if chance.random() < 0.8]})
        found = claims.compare(made, pages, lambda texts: [[1.0, chance.random()] for _ in texts], None)
        assert sorted(id(claim) for each in found for answer in each.answers for claim in answer) == sorted(map(id, made))
        states = [("disputed", "agreed", "single source").index(each.state) for each in found]
        assert states == sorted(states)


def test_two_numbers_that_the_model_puts_together_are_still_a_dispute(claims, monkeypatch):
    pages = texts(claims, one_example_com="Use 1.35 V.", two_example_net="I give it 1.45 V.")
    made = [claims.Claim(url, "memory", "", "safe voltage", page.text[-7:-1], page.text) for url, page in pages.items()]
    assert compare(claims, monkeypatch, made, pages, (0, 1, "same"))[0].state == "disputed"


@pytest.mark.parametrize("one, other, differ", [
    ("1.2 amps at 9 volts", "2.4 A at 9 V", True), ("1.2 amps at 9 volts", "1.2 A", False), ("18 steps", "24 steps", True),
    ("10 to 12 minutes", "11 min", False), ("10-12 minutes", "15 min", True), ("min. 10 V", "12 V", False), ("at least 10 cm", "40 cm", False), ("about 85 km", "84 km", False),
    ("1 hour", "60 minutes", False), ("-15 degrees", "-25 °C", True), ("2,000 m", "2000 metres", False), ("works", "fails", False),
    ("18 steps, step 5 for plasterboard", "18 settings", False), ("15%", "15 percent", False), ("100 km/h", "60 km/h", True),
])
def test_numbers_of_one_unit_are_told_apart(claims, one, other, differ):
    assert claims.numbers_differ(one, other) is differ and claims.numbers_differ(other, one) is differ


def test_each_claim_meets_only_the_nearest_of_other_pages(claims):
    made = [claims.Claim(f"https://s{n}.example.com/", "memory", "", f"q{n}", "x", f"w{n}") for n in range(12)]
    pairs = claims._pairs(made, lambda texts: [[1.0, int(re.sub(r"\D", "", text)) / 100] for text in texts])
    assert (0, 1) in pairs and (0, 11) not in pairs and len(pairs) < 12 * claims.NEAREST


def test_other_versions_and_other_products_are_never_compared(claims):
    def alike(*pairs):
        made = [claims.Claim(f"https://s{n}.example.com/", about, version, "highest speed", "1", "x") for n, (about, version) in enumerate(pairs)]
        return claims._pairs(made, lambda texts: [[1.0, 0.0]] * len(texts))

    assert alike(("Tern 3", ""), ("the Tern 3", "")) == [(0, 1)]
    assert alike(("Tern 3", ""), ("Tern 2", "")) == [] and alike(("Tern 3", "firmware 1"), ("Tern 3", "firmware 2")) == []
    assert alike(("Tern 3", "firmware 1"), ("Tern 3", "")) == [(0, 1)]
    assert alike(("Tern 3", "below 5 degrees"), ("Tern 3", "at 10 °C")) == [(0, 1)], "a condition, which the model weighs"
    assert alike(("Pike 3D printer", ""), ("bed levelling", "")) == [(0, 1)], "a page's own words for a part of it"


@pytest.mark.parametrize("words, whole", [
    ("managed 52 km in its medium setting", "Over hills it managed 52 km in its medium setting before it went dark."),
    ("Bought in 2.5 days.", "Bought in 2.5 days."), ("a line of its own", "- a line of its own"), ("nowhere", "nowhere"),
])
def test_the_model_sees_the_whole_sentence(claims, words, whole):
    text = "Bought in 2.5 days. Over hills it managed 52 km in its medium setting before it went dark. The end.\n- a line of its own\n- another"
    assert claims._sentence(words, text) == whole


def test_a_number_that_the_page_writes_as_a_word_is_on_the_page(claims):
    assert {"9", "2", "4", "85"} <= claims._numbers("It takes two people nine minutes, twice the four of others. 85 km.")


def test_the_planted_copies_and_confirmations_are_told_apart(claims):
    """The part of the claims test that needs no model: who has it from whom."""
    from benchmark import research

    for kind, claim, pages in research.cases():
        made = {url: claims.Text(url, title, text) for url, title, text in pages}
        words = [claim["one"], {"copied": claim["one"], "contradicted": claim["against"], "confirmed": claim["same"]}[kind]]
        both = [claims.Claim(url, "x", "", "x", "x", said) for url, said in zip(made, words, strict=True)]
        assert claims.independent(*both, made) is (kind != "copied"), (kind, claim["about"])
        parts = [claims.Claim(url, "x", "", "x", "x", " ".join(said.split()[-4:])) for url, said in zip(made, words, strict=True)]
        assert claims.independent(*parts, made) is (kind != "copied"), "the same when the model quotes only a part"


@pytest.mark.parametrize("what, counted", [
    ("requests", "40 requests over 12 subjects"), ("sorting", "48 pages, "), ("claims", "Copies counted as a second source: 0 of 50"),
])
def test_the_model_tests_run_with_any_model_server(proofcrow, what, counted, tmp_path):
    """Here with a model that is of no use, so they have to fail and say how badly."""
    import subprocess
    import sys
    from pathlib import Path

    done = subprocess.run(
        [sys.executable, "-m", "benchmark", what, "--set", f"ANSWER_SERVER_URL={proofcrow.model.url}/v1", "--save", str(tmp_path / "all.json")],
        cwd=Path(__file__).parent.parent, capture_output=True, text=True, encoding="utf-8", timeout=100)
    assert done.returncode == 1 and counted in done.stdout, done.stderr[-1500:]
    assert json.loads((tmp_path / "all.json").read_text("utf-8"))


def test_the_test_pages_are_whole(sorting):
    from benchmark import research

    pages = [page for request in research.read("sorting") for page in request["pages"]]
    assert len(pages) == 48 and {page["exact"] for page in pages} == {"fits", "doesn't say", "doesn't fit"}
    assert {page["near"] for page in pages} == {"this", "family", "neighbour", "other", "unsaid"}
    assert all(page["near"] == "this" for page in pages if page["exact"] == "fits")


@pytest.mark.parametrize("number, value", [("2,000", 2000.0), ("1.350", 1.35), ("1,35", 1.35), ("0.500", 0.5), ("1.200.000", 1200000.0)])
def test_numbers_as_people_write_them(claims, number, value):
    assert claims._value(number) == value


def test_claims_of_the_pages_that_fit(desk, sorted_run):
    desk.model.claims = {
        "Fantom 8": [{"about": "Fantom 8", "version": "", "question": "firmware", "answer": "3.10", "words": "It runs firmware 3.10."},
                     {"about": "Fantom 8", "version": "", "question": "weight", "answer": "27 kg", "words": "It weighs 27 kg."}],
        "Live setups": [{"about": "Fantom 8", "version": "", "question": "who plays it", "answer": "people",
                         "words": "told by people who play it on stage every week"},
                        {"about": "Fantom 8", "version": "", "question": "what is it", "answer": "a setup",
                         "words": "Live setups"}],
    }
    desk.model.compared = []
    found = desk.review.check_claims(sorted_run)
    assert {(each.state, each.question) for each in found} == {("single source", "firmware"), ("single source", "who plays it")}, \
        "27 kg stands nowhere on the page"
    assert desk.find.Research.load(sorted_run.folder).findings == found


# ── over HTTP ──────────────────────────────────────────────────────────────────

def wait(client, name):
    for _ in range(200):
        told = client.get(f"/v1/research/{name}").json()
        if not told["busy"]:
            return told
        time.sleep(0.05)
    raise AssertionError("still busy")


def test_the_whole_way_over_http(desk):
    from tests.test_research import UNSURE

    desk.model.second = UNSURE
    with desk.proofcrow.client() as client:
        cost = client.get("/v1/research/cost").json()
        assert cost["service"] == "SearXNG" and cost["said"] == "This costs nothing."
        told = client.post("/v1/research", json={"request": "Roland Fantom F8"})
        name = told.json()["id"]
        assert told.status_code == 201 and told.json()["subject"]["choices"]
        assert client.post(f"/v1/research/{name}/start").json()["error"]["code"] == "question_open"
        assert client.post(f"/v1/research/{name}/answer", json={"answer": "Roland Fantom 8 (2019)"}).json()["state"] == "ready"
        assert client.post(f"/v1/research/{name}/answer", json={"answer": "x"}).status_code == 409
        client.post(f"/v1/research/{name}/start")
        told = wait(client, name)
        assert told["state"] == "done" and not told["error"] and any("Sorted" in line for line in told["progress"])
        assert sum(map(len, told["piles"].values())) == 6 and set(told["stops"]) == {"exact", "close", "related", "wide"}
        first = told["piles"]["fits"][0] if told["piles"]["fits"] else told["piles"]["doesn't say"][0]
        assert first["why"] and first["found_by"]
        assert client.post(f"/v1/research/{name}/strictness", json={"stop": "wide"}).json()["stop"] == "wide"
        assert client.post(f"/v1/research/{name}/strictness", json={"stop": "x"}).status_code == 400
        client.post(f"/v1/research/{name}/rules", json={"value": "Fantom-06", "never": True})
        rules = wait(client, name)["rules"]
        client.delete(f"/v1/research/{name}/rules", params={"key": rules[-1]["key"]})
        url = "http://forum.example.com/live"
        assert client.post(f"/v1/research/{name}/remove", json={"url": url}).json()["removed"][0]["url"] == url
        assert not client.post(f"/v1/research/{name}/bring-back", json={"url": url}).json()["removed"]
        client.post(f"/v1/research/{name}/more-like", json={"url": url})
        wait(client, name)
        client.post(f"/v1/research/{name}/claims")
        assert wait(client, name)["findings"] == []
        saved = client.post(f"/v1/research/{name}/collect", json={"collection": "stage", "urls": [url]}).json()
        assert saved["saved"] == [url] and saved["passages"] == 1
        assert client.get("/v1/research").json()["research"][0]["pages"] == 6
        assert client.get("/v1/research/nope").status_code == 404
        assert client.delete(f"/v1/research/{name}").json() == {"deleted": name}
        assert client.get("/v1/research").json() == {"research": []}


def test_a_collection_from_your_own_folder_keeps_the_web_apart(desk, sorted_run, tmp_path):
    """Otherwise the next look at the folder would take the pages for files that you deleted."""
    from app import adding, library, store

    (tmp_path / "Fantom notes").mkdir()
    (tmp_path / "Fantom notes" / "mine.md").write_text("# Mine\n\nI keep the Fantom 8 under a cover.", "utf-8")
    adding.add(tmp_path / "Fantom notes", "Fantom notes")
    from fastapi.testclient import TestClient

    from app import api

    client = TestClient(api.app, base_url="http://localhost", client=("127.0.0.1", 50000))
    url = "http://maker.example.com/fantom-8"
    done = client.post(f"/v1/research/{sorted_run.folder.name}/collect", json={"collection": "Fantom notes", "urls": [url]}).json()
    assert done["collection"] == library.name_for("Fantom notes") and done["saved"] == [url]
    assert len(store.folders_in(done["collection"])) == 2
    adding.add(tmp_path / "Fantom notes", "Fantom notes")
    assert len(store.folders_in(done["collection"])) == 2, "both are still there"
    done = client.post(f"/v1/research/{sorted_run.folder.name}/collect", json={"collection": "Of Fantoms & keys", "urls": [url]}).json()
    assert library.title_of(done["collection"]) == "Of Fantoms & keys"


def test_it_can_be_stopped_and_goes_on_later(desk):
    desk.results["Fantom 8 owner's manual"] = [f"http://slow.example.com/{n}" for n in range(12)]
    desk.sites["slow.example.com"] = {f"/{n}": lambda visit: (time.sleep(0.15), page(f"Fantom 8 part {visit.path}"))[1] for n in range(12)}
    with desk.proofcrow.client() as client:
        name = client.post("/v1/research", json={"request": "Fantom"}).json()["id"]
        client.post(f"/v1/research/{name}/start")
        assert client.post(f"/v1/research/{name}/claims").json()["error"]["code"] == "research_busy"
        time.sleep(0.4)
        told = client.post(f"/v1/research/{name}/stop").json()
        assert told["state"] == "stopped" and not told["busy"]
        read = len([path for path in desk.asked("slow.example.com")])
        assert read < 12
        client.post(f"/v1/research/{name}/start")
        assert wait(client, name)["state"] == "done"
        paths = desk.asked("slow.example.com")
        assert len(paths) == len(set(paths)) == 12, "no page is read twice"


def test_offline_it_says_so(desk, monkeypatch):
    monkeypatch.setattr(desk.settings, "OFFLINE", True)
    with desk.proofcrow.client() as client:
        assert client.post("/v1/research", json={"request": "Fantom"}).json()["error"]["code"] == "offline"


# ── a model that talks nonsense ────────────────────────────────────────────────

ODD = [None, True, 0, -1, 10**12, 1.5, "", " ", "\0", "\ud83d", "a" * 3000, [], {}, [None], [[]], {"about": 1}, "http://", "yes", "[1]", "2031-99-99", "../../x"]


def spoiled(value, chance, share):
    """The same reply, with some of it swapped for something else."""
    if chance.random() < share:
        return chance.choice(ODD)
    if isinstance(value, dict):
        return {key: spoiled(each, chance, share) for key, each in value.items() if chance.random() > share / 3}
    if isinstance(value, list):
        return [spoiled(each, chance, share) for each in value for _ in range(chance.choice([1, 1, 1, 2]))]
    return value


@pytest.mark.parametrize("seed", range(12))
def test_a_model_that_talks_nonsense_stops_nothing(desk, proofcrow, seed):
    """Every step comes to an end, with less in it or with an answer in words."""
    explore, chance, good = importlib.import_module("app.research.explore"), random.Random(seed), Reviewer()
    good.claims = {"Fantom 8": [{"about": "Fantom 8", "says": "firmware is 3.10", "words": "It runs firmware 3.10.", "what": "firmware", "value": "3.10"}]}

    def replies(body):
        name = body["response_format"]["json_schema"]["name"]
        try:
            said = good(body)
        except (KeyError, StopIteration, AttributeError, IndexError):
            said = json.dumps({part: [] for part in body["response_format"]["json_schema"]["schema"]["required"]})
        if name in ("first", "second") and chance.random() < 0.5:
            return said  # or it seldom gets any further
        return json.dumps(spoiled(json.loads(said), chance, 0.05 + 0.04 * (seed % 10)))

    proofcrow.model.answer = replies
    try:
        run = desk.find.Research.begin("Roland Fantom F8 on stage")
        if run.subject.question:
            run.answer("the keyboard")
        run.run()
        desk.review.look_closely(run)
        for stop in desk.sort.STOPS:
            desk.review.piles(run, stop)
        desk.review.check_claims(run)
        explore.side_topics(run)
        again = desk.find.Research.load(run.folder)
        assert [each.url for each in again.sources] == [each.url for each in run.sources]
        if run.sources:
            desk.review.collect(run, "fantom", [each.url for each in run.sources])
            proofcrow.ingest.ingest_corpus(proofcrow.raw / "fantom", "fantom")
            explore.gaps("fantom")
    except desk.find.ProofcrowError as error:
        assert error.message
