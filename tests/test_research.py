"""Research on the web: what a request means, which searches it leads to, what they cost, and what is kept."""

import importlib
import json
import sys

import pytest

from tests import websites
from tests.websites import page

FIRST = {
    "about": "Roland Fantom F8", "wants": "playing it on stage", "limits": [{"name": "firmware", "value": "3.0 or newer", "must": True}],
    "kinds": ["manual", "forum"], "sites": [], "without": [], "language": "en",
}
SURE = {"things": ["Roland Fantom 8 (2019)", "Roland Fantom 08 (2022)"], "meant": 1, "same_sources": False, "question": "", "about": "Roland Fantom 8", "other_names": ["Fantom-8"]}
UNSURE = {
    "things": ["Roland Fantom 8 (2019)", "Roland Fantom 08 (2022)"], "meant": 0, "same_sources": False,
    "question": "Which Fantom do you have?",
    "about": "Roland Fantom F8", "other_names": [],
}


class Planner:
    """The model that plans, with replies that a test can change."""

    def __init__(self) -> None:
        self.first, self.second = FIRST, SURE
        self.plans = [["Fantom 8 owner's manual", "Fantom 8 live setup scenes"], ["Fantom 8 scene remain"], []]
        self.requests: list[str] = []

    def __call__(self, body: dict) -> str:
        text = body["messages"][-1]["content"]
        self.requests.append(text)
        name = body["response_format"]["json_schema"]["name"]
        if name == "request":
            return json.dumps(self.first)
        if name == "which_one":
            return json.dumps(self.second)
        if name in ("ladder", "label", "claims", "questions"):
            return "{}"
        plan = self.plans.pop(0) if self.plans else []
        return json.dumps({"searches": [{"words": words, "why": "manual"} for words in plan]})


@pytest.fixture
def world(proofcrow, monkeypatch):
    """A search service, a few sites, and a model that plans."""
    web = websites.Web()
    web.proofcrow, web.settings, web.model = proofcrow, proofcrow.settings, Planner()
    proofcrow.model.answer = web.model
    for name in ("find", "search", "request", "web"):
        setattr(web, name, importlib.import_module(f"app.research.{name}"))
    websites.connect(web, monkeypatch, web.web)
    for name, value in {"RESEARCH_DELAY": 0, "SEARCH_SERVICE": "searxng", "SEARCH_SERVER_URL": f"http://127.0.0.1:{web.port}",
                        "RERANKER_MODEL": ""}.items():
        monkeypatch.setattr(proofcrow.settings, name, value)
    web.results = {
        "Roland Fantom F8": ["http://maker.example.com/fantom-8"],
        "Fantom 8 owner's manual": ["http://maker.example.com/manual", "http://shop.example.com/buy?utm_source=x"],
        "Fantom 8 live setup scenes": ["http://forum.example.com/live", "http://www.maker.example.com/manual/"],
        "Fantom 8 scene remain": ["http://blog.example.com/scenes", "http://closed.example.com/tips"],
    }

    def search(visit):
        found = web.results.get(visit.query["q"], [])
        return 200, {"Content-Type": "application/json"}, json.dumps({"results": [
            {"url": url, "title": f"Fantom 8 at {url}", "content": "SECRET SNIPPET of the service"} for url in found]})

    web.sites |= {
        "127.0.0.1": {"/search": search},
        "maker.example.com": {"/fantom-8": page("Fantom 8", body="<a href='http://deep.example.com/fantom'>Fantom 8 service notes</a>"
                                                               "<a href='http://deep.example.com/terms'>Terms</a>"),
                              "/manual": page("Fantom 8 manual")},
        "shop.example.com": {"/buy": page("Buy a Fantom 8")}, "forum.example.com": {"/live": page("Live setups")},
        "blog.example.com": {"/scenes": page("Scenes that remain")}, "closed.example.com": {"/tips": (403, {}, "no")},
        "deep.example.com": {"/fantom": page("Service notes"), "/terms": page("Terms of use")},
    }
    yield web
    web.stop()


# ── what is asked for ──────────────────────────────────────────────────────────

def test_a_clear_request_is_looked_up_and_no_question_is_asked(world):
    run = world.find.Research.begin("how do I play my Roland Fantom F8 on stage?")
    assert run.state == "ready" and not run.subject.question
    assert run.subject.about == "Roland Fantom 8", "the name that the search found, not the one that was typed"
    assert run.subject.limits == FIRST["limits"] and run.subject.kinds == ["manual", "forum"]
    assert "at http://maker.example.com/fantom-8" in world.model.requests[1], "the model sees what the search found"


def test_an_unclear_name_leads_to_one_question_and_never_to_a_second(world):
    world.model.second = UNSURE
    run = world.find.Research.begin("Roland Fantom F8")
    assert (run.state, run.subject.question) == ("question", "Which Fantom do you have?")
    assert run.subject.choices == UNSURE["things"]
    run.answer("Roland Fantom 8 (2019)")
    assert run.state == "ready" and not run.subject.question, "the model would ask again, and Proofcrow doesn't"
    assert "THEY ANSWERED: Roland Fantom 8 (2019)" in world.model.requests[-1]


@pytest.mark.parametrize("second", [
    {**UNSURE, "things": ["Only one"]}, {**UNSURE, "question": ""}, {**UNSURE, "meant": "0"}, {**UNSURE, "same_sources": True}, {"hello": 1}, {},
])
def test_a_reply_that_makes_no_sense_never_leads_to_a_question(world, second):
    world.model.second = second
    assert world.find.Research.begin("Roland Fantom F8").state == "ready"


def test_a_model_that_is_of_no_use_still_leads_to_searches(world):
    world.proofcrow.model.answer = "I'm sorry, I can't do that."
    world.results["fantom stage"] = ["http://maker.example.com/fantom-8"]
    world.results["fantom stage manual pdf"] = ["http://maker.example.com/manual"]
    run = world.find.Research.begin("fantom stage")
    run.run()
    assert {each.url for each in run.sources} == {"http://maker.example.com/fantom-8", "http://maker.example.com/manual",
                                                  "http://deep.example.com/fantom"}


# ── finding ────────────────────────────────────────────────────────────────────

def test_a_whole_run(world):
    said = []
    run = world.find.Research.begin("how do I play my Roland Fantom F8 on stage?")
    run.run(said.append)
    titles = {each.title for each in run.sources}
    assert titles == {"Fantom 8", "Fantom 8 manual", "Buy a Fantom 8", "Live setups", "Scenes that remain", "Service notes"}
    assert run.state == "done" and len(run.sources) == 6, "every page is read once, under whatever address"
    assert [each.url for each in run.refused] == ["http://closed.example.com/tips"]
    manual = next(each for each in run.sources if each.title == "Fantom 8 manual")
    assert manual.found_by == ["Fantom 8 owner's manual", "Fantom 8 live setup scenes"]
    notes = next(each for each in run.sources if each.title == "Service notes")
    assert notes.found_by == ["a link on Fantom 8"], "pages lead to sources that no search found"
    assert not world.asked("deep.example.com").count("/terms")
    assert "FOUND SO FAR" in world.model.requests[-1] and "Live setups" in world.model.requests[-1]
    assert any("Scenes that remain" in line for line in said)
    assert "Service notes is told here" in run.text_of(notes)


def test_nothing_enters_a_collection_and_the_services_texts_are_thrown_away(world):
    run = world.find.Research.begin("Fantom")
    run.run()
    assert not list(world.settings.RAW_DIR.iterdir())
    kept = "".join(path.read_text("utf-8") for path in run.folder.rglob("*") if path.is_file())
    assert "Fantom 8 manual" in kept and "SECRET SNIPPET" not in kept and "Fantom 8 at http" not in kept


def test_sites_you_dont_want_are_neither_searched_nor_read(world, monkeypatch):
    monkeypatch.setattr(world.settings, "RESEARCH_WITHOUT", ["shop.example.com"])
    run = world.find.Research.begin("Fantom", without=["https://forum.example.com/"])
    run.run()
    assert not {"Buy a Fantom 8", "Live setups"} & {each.title for each in run.sources}
    assert not world.asked("shop.example.com") and not world.asked("forum.example.com")


def test_one_large_site_does_not_fill_the_list(world, monkeypatch):
    monkeypatch.setattr(world.settings, "RESEARCH_PAGES", 12)
    world.sites["large.example.com"] = {f"/{n}": page(f"Fantom {n}") for n in range(20)}
    world.results["Fantom 8 owner's manual"] = [f"http://large.example.com/{n}" for n in range(20)]
    run = world.find.Research.begin("Fantom")
    run.run()
    assert sum(each.url.startswith("http://large") for each in run.sources) == 3
    assert len(run.sources) <= 12


def test_without_a_search_service_it_follows_links_from_your_pages(world, monkeypatch):
    monkeypatch.setattr(world.settings, "SEARCH_SERVICE", "")
    with pytest.raises(world.find.ProofcrowError, match="no way to search"):
        world.find.Research.begin("Fantom")
    run = world.find.Research.begin("Fantom", starts=["maker.example.com/fantom-8"])
    run.starts = ["http://maker.example.com/fantom-8"]
    run.run()
    assert [each.title for each in run.sources] == ["Fantom 8", "Service notes"]
    assert not world.asked("127.0.0.1") and run.purse.spent == 0


def test_a_run_that_was_stopped_goes_on(world):
    run = world.find.Research.begin("Fantom")

    def stop(said):
        if said.startswith("Read:"):
            raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        run.run(stop)
    again = world.find.Research.load(world.find.folder_of(run.folder.name))
    assert again.state == "stopped" and 1 <= len(again.sources) < 6 and again.waiting
    again.run()
    assert again.state == "done" and len({each.url for each in again.sources}) == len(again.sources) == 6


def test_a_folder_is_looked_up_and_never_a_path(world):
    with pytest.raises(world.find.ProofcrowError):
        world.find.folder_of("../raw")


# ── what it costs: test 46 ─────────────────────────────────────────────────────

SERVICES = {
    "tavily": ("/search", lambda urls: {"results": [{"url": u, "title": u, "content": "x", "score": 0.5,
                                                     "published_date": "Tue, 11 Mar 2025 17:00:00 GMT"} for u in urls],
                                        "usage": {"credits": 1}}),
    "exa": ("/search", lambda urls: {"results": [{"url": u, "title": u, "publishedDate": "2025-03-11T00:00:00.000Z"} for u in urls],
                                     "costDollars": {"total": 0.006}}),
    "brave": ("/res/v1/web/search", lambda urls: {"web": {"results": [{"url": u, "title": u, "description": "x",
                                                                       "page_age": "2025-03-11T10:00:00"} for u in urls]}}),
    "searxng": ("/search", lambda urls: {"results": [{"url": u, "title": u, "content": "x", "publishedDate": "2025-03-11T00:00:00"}
                                                     for u in urls]}),
}
PAID = {"tavily": 0.008, "exa": 0.006, "brave": 0.005, "searxng": 0.0}


@pytest.fixture(params=SERVICES)
def service(request, world, monkeypatch):
    """Each of the services, answering on this computer."""
    path, reply = SERVICES[request.param]
    monkeypatch.setattr(world.settings, "SEARCH_SERVICE", request.param)
    monkeypatch.setattr(world.settings, "SEARCH_API_KEY", "" if request.param == "searxng" else "key-1")
    monkeypatch.setattr(sys.modules["app.research.search"], "search_address", lambda: f"http://127.0.0.1:{world.port}")
    world.seen = []

    def answer(visit):
        world.seen.append(visit)
        return world.status, {"Content-Type": "application/json"}, json.dumps(reply(["http://maker.example.com/manual", "ftp://no"]))

    world.status = 200
    world.sites["127.0.0.1"] = {path: answer}
    world.name = request.param
    return world


def test_each_service_finds_and_says_what_it_cost(service):
    purse = service.search.Purse(1.0)
    found = service.search.search("fantom " * 80, purse)
    assert [(each.url, each.date) for each in found] == [("http://maker.example.com/manual", "2025-03-11")]
    assert purse.spent == pytest.approx(PAID[service.name])
    headers = {name.lower(): value for name, value in service.seen[0].headers.items()}
    assert ("key-1" in str(headers)) == (service.name != "searxng")
    words = service.seen[0].json["query"] if service.seen[0].body else service.seen[0].query["q"]
    assert len(words.split()) <= 50


@pytest.mark.parametrize("status, code", [(401, "search_key"), (429, "search_too_many"), (500, "search_failed")])
def test_a_service_that_refuses_is_named_and_costs_nothing(service, status, code):
    service.status = status
    purse = service.search.Purse(1.0)
    with pytest.raises(service.find.ProofcrowError) as error:
        service.search.search("fantom", purse)
    assert error.value.code == ("search_no_json" if (service.name, status) == ("searxng", 401) else code)
    assert purse.spent == 0


@pytest.mark.parametrize("service", ["tavily", "exa", "brave"], indirect=True)
def test_the_limit_is_never_passed(service, monkeypatch):
    service.model.plans = [[f"search {n}" for n in range(12)]]
    monkeypatch.setattr(service.settings, "RESEARCH_SEARCHES", 30)
    run = service.find.Research.begin("Fantom", limit=0.0301)
    run.run()
    assert 0.0301 - 0.008 < run.purse.spent <= 0.0301
    assert len(service.seen) * PAID[service.name] == pytest.approx(run.purse.spent)
    assert "limit of $0.03" in run.note and run.sources, "what was found before the limit is still read"
    with pytest.raises(service.find.ProofcrowError, match="too small"):
        service.find.Research.begin("Fantom", limit=0.001)


def test_searches_at_the_same_time_cannot_pass_the_limit_together(world):
    from concurrent.futures import ThreadPoolExecutor

    purse = world.search.Purse(0.05)

    def take(_):
        try:
            purse.take(0.008)
        except world.search.LimitReached:
            return 0
        return 1

    with ThreadPoolExecutor(16) as pool:
        assert sum(pool.map(take, range(200))) == 6


def test_the_likely_cost_is_told_first(world, monkeypatch):
    assert str(world.find.estimate()) == "This costs nothing."
    for name, value in {"SEARCH_SERVICE": "tavily", "SEARCH_API_KEY": "k", "RESEARCH_SERVER_URL": "https://api.example.com/v1",
                        "RESEARCH_SEARCHES": 9}.items():
        monkeypatch.setattr(world.settings, name, value)
    assert str(world.find.estimate()) == (
        "This costs about $0.08, and never more than your limit of $0.25. What the model on the internet costs isn't "
        "counted, because its price isn't in RESEARCH_MODEL_PRICE.")
    monkeypatch.setattr(world.settings, "RESEARCH_MODEL_PRICE", (3.0, 15.0))
    cost = world.find.estimate(0.10)
    assert cost.for_model > 0 and cost.total == 0.10 and not cost.model_not_counted


def test_a_paid_model_counts_towards_the_limit(world, monkeypatch):
    monkeypatch.setattr(world.settings, "RESEARCH_MODEL_PRICE", (1000.0, 1000.0))
    run = world.find.Research.begin("Fantom", limit=100)
    assert run.purse.spent == pytest.approx(2 * 18 * 0.001), "two requests of 18 tokens each"


def test_a_wrong_or_missing_service_is_explained(world, monkeypatch):
    monkeypatch.setattr(world.settings, "SEARCH_SERVICE", "bing")
    with pytest.raises(world.find.ProofcrowError, match="tavily, exa, brave, searxng"):
        world.search.service()
    monkeypatch.setattr(world.settings, "SEARCH_SERVICE", "brave")
    with pytest.raises(world.find.ProofcrowError, match="PROOFCROW_SEARCH_KEY"):
        world.search.service()


# ── the command ────────────────────────────────────────────────────────────────

def test_the_command_asks_first_and_shows_what_it_found(world, monkeypatch, capsys):
    command = importlib.import_module("app.research.__main__")
    world.model.second = UNSURE
    replies = iter(["n", "y", "2"])
    monkeypatch.setattr("builtins.input", lambda question: next(replies))
    monkeypatch.setattr(sys, "argv", ["research", "Roland Fantom F8"])
    assert command.main() == 1 and not world.visits, "a no costs nothing"
    assert command.main() == 0
    shown = capsys.readouterr().out
    assert "This costs nothing." in shown and "2. Roland Fantom 08 (2022)" in shown and "Fantom 8 manual" in shown
    assert "pages that Proofcrow couldn't read" in shown and "http://closed.example.com/tips" in shown
    assert "THEY ANSWERED: Roland Fantom 08 (2022)" in "".join(world.model.requests)
    name = world.find.every()[0].name
    monkeypatch.setattr(sys, "argv", ["research", "--list"])
    command.main()
    monkeypatch.setattr(sys, "argv", ["research", "--show", name])
    command.main()
    assert capsys.readouterr().out.count(name) >= 2
    monkeypatch.setattr(sys, "argv", ["research", "--collect", name, "--into", "stage", "--pages", "1-2", "4"])
    assert command.main() == 0 and len(list(world.settings.RAW_DIR.rglob("*.md"))) == 3
    monkeypatch.setattr(sys, "argv", ["research", "--collect", name, "--into", "stage", "--pages", "99"])
    with pytest.raises(world.find.ProofcrowError, match="There is no page '99'"):
        command.main()


# ── the test requests ──────────────────────────────────────────────────────────

def test_there_are_forty_requests_and_ten_are_unclear(world):
    from benchmark import research

    every = research.read("requests")
    assert len({each["id"] for each in every}) == 40 and sum(each.get("unclear", False) for each in every) == 10
    assert len({each["subject"] for each in every}) >= 8


def test_a_request_counts_as_understood_when_every_part_was_taken(world):
    from benchmark import research

    wanted = {"about": ["M8120"], "limits": ["bleed", "XT|Deore"]}
    subject = world.request.Subject("x", "Shimano BR-M8120", "bleeding", [{"name": "group", "value": "xt", "must": False}])
    assert research.missing(wanted, subject) == []
    subject.about, subject.limits = "Shimano brakes", []
    assert research.missing(wanted, subject) == ["M8120", "XT|Deore"]


@pytest.mark.parametrize("wants, kept", [("replacing the battery, service documents", True), ("service documents", False)])
def test_what_a_model_leaves_out_of_a_request_is_put_back(world, wants, kept):
    world.model.first = {**FIRST, "about": "Korg M1", "wants": wants, "limits": []}
    world.model.second = {**world.model.second, "about": "Korg M1"}
    request = "How do I replace the battery in a Korg M1? I want service documents"
    subject, _ = world.find.understand(request, world.search.Purse(1))
    assert subject.wants == (wants if kept else request)


def test_what_a_corrected_name_loses_is_put_back_too(world):
    world.model.first = {**FIRST, "about": "row level security in PostgreSQL 17", "wants": "documentation", "limits": []}
    world.model.second = {**world.model.second, "about": "PostgreSQL 17"}
    request = "row level security in PostgreSQL 17, documentation"
    subject, _ = world.find.understand(request, world.search.Purse(1))
    assert (subject.about, subject.wants) == ("PostgreSQL 17", request)


@pytest.mark.parametrize("given, request_, things, alike", [
    ("Canon 5D", "Canon 5D settings for concerts",
     ["Canon EOS 5D (2005)", "Canon EOS 5D Mark II (2008)", "Concert photography settings"], ["Canon EOS 5D (2005)", "Canon EOS 5D Mark II (2008)"]),
    ("Bosch dishwasher SMS6", "Error E24 on a Bosch dishwasher SMS6, what does the manual say?",
     ["Bosch SMS6 free-standing dishwasher", "Bosch dishwasher error E24", "Bosch dishwasher user manual SMS6"], ["Bosch SMS6 free-standing dishwasher"]),
    ("Jaguar", "How do I look after a Jaguar?", ["Jaguar (car)", "Jaguar (wildlife)"], ["Jaguar (car)", "Jaguar (wildlife)"]),
    ("PostgreSQL 17", "row level security in PostgreSQL 17", ["PostgreSQL 17", "Row Level Security (RLS) in PostgreSQL"], []),
])
def test_only_things_of_one_name_are_worth_a_question(given, request_, things, alike):
    from app.research.request import _of_one_name

    assert _of_one_name(things, given, request_) == alike
