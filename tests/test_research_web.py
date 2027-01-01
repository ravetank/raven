"""How Proofcrow behaves as a guest on the web: test 45, and what a page may not make it do."""

import importlib
import socket

import httpcore
import pytest

from tests import websites
from tests.websites import page


@pytest.fixture
def web(proofcrow, monkeypatch):
    made = websites.Web()
    made.module = importlib.import_module("app.research.web")
    made.robots = importlib.import_module("app.research.robots")
    made.pages = importlib.import_module("app.research.page")
    made.settings = proofcrow.settings
    websites.connect(made, monkeypatch, made.module)
    monkeypatch.setattr(proofcrow.settings, "RESEARCH_DELAY", 0)
    yield made
    made.stop()


class Clock:
    """Time that only passes when someone waits."""

    def __init__(self) -> None:
        self.now, self.waits = 100.0, []

    def __call__(self) -> float:
        return self.now

    def wait(self, seconds: float) -> None:
        self.waits.append(round(seconds, 1))
        self.now += seconds


def reader(web, clock=None):
    clock = clock or Clock()
    return web.module.Reader(clock.wait, clock)


# ── the rules of a site ────────────────────────────────────────────────────────

ROBOTS = """
User-agent: *
Disallow: /private/
Allow: /private/open$
Disallow: /*.zip$
Disallow: /search?*q=
Disallow: /caf%C3%A9
Crawl-delay: 3   # a while

User-agent: Other
User-agent: Another
Disallow: /

Sitemap: https://site.example.com/sitemap.xml
"""


@pytest.mark.parametrize("path, allowed", [
    ("/", True), ("/private/", False), ("/private/open", True), ("/private/open/more", False), ("/a/b.zip", False),
    ("/a/b.zip?x=1", True), ("/search?q=x", False), ("/search?a=1&q=x", False), ("/search", True), ("/café/menu", False),
    ("/caf%c3%a9", False), ("/robots.txt", True), ("/PRIVATE/", True),
])
def test_a_robots_file_is_read_as_the_standard_says(web, path, allowed):
    rules = web.robots.read(ROBOTS, "ProofcrowCollector")
    assert rules.allow(f"https://site.example.com{path}") is allowed
    assert rules.delay == 3 and rules.for_models


def test_the_group_with_proofcrows_name_counts_alone_and_can_stand_twice(web):
    text = "User-agent: *\nDisallow: /\n\nUser-agent: proofcrowcollector\nDisallow: /a\n\nUser-agent: ProofcrowCollector\nDisallow: /b\n"
    rules = web.robots.read(text, "ProofcrowCollector")
    assert [rules.allow(f"https://x.example.com/{name}") for name in "abc"] == [False, False, True]
    assert not web.robots.read(text, "SomeoneElse").allow("https://x.example.com/c")


@pytest.mark.parametrize("line, allowed", [
    ("Content-Signal: search=yes, ai-train=no", True), ("Content-Signal: ai-train=no, search=yes, ai-input=no", False),
    ("Content-Usage: ai-input=n", False), ("Content-Usage: train-ai=n", True), ("Content-Signal: ai-input=yes, use=immediate", False),
    ("Content-Signal: search=yes,use=reference", True),
])
def test_a_site_can_say_that_no_model_may_read_it(web, line, allowed):
    assert web.robots.read(f"User-agent: *\n{line}\nAllow: /\n", "ProofcrowCollector").for_models is allowed


# ── ten ways to refuse, and more ───────────────────────────────────────────────

CHALLENGE = page("Just a moment...", "Checking your browser before you go on.")
REFUSALS = {
    "rules": ({"/robots.txt": (200, {"Content-Type": "text/plain"}, "User-agent: *\nDisallow: /")}, "rules"),
    "no-models": ({"/robots.txt": "User-agent: *\nContent-Signal: ai-input=no"}, "no-models"),
    "rules-broken": ({"/robots.txt": (503, {}, "")}, "rules-unread"),
    "sign-in": ({"/page": (401, {}, "sign in")}, "sign-in"),
    "sent-to-sign-in": ({"/page": (302, {"Location": "/login?next=/page"}, ""), "/login": page("Welcome")}, "sign-in"),
    "form": ({"/page": page("Members", "Please sign in to read this thread.", body="<input type='password'>")}, "sign-in"),
    "payment": ({"/page": (402, {}, "pay")}, "payment"),
    "forbidden": ({"/page": (403, {}, page("No"))}, "forbidden"),
    "too-many": ({"/page": (429, {}, "slow down")}, "too-many"),
    "legal": ({"/page": (451, {}, "")}, "legal"),
    "check": ({"/page": (403, {}, CHALLENGE)}, "check"),
    "check-as-page": ({"/page": CHALLENGE}, "check"),
    "check-in-header": ({"/page": (403, {"cf-mitigated": "challenge"}, "")}, "check"),
    "reserved": ({"/page": (200, {"tdm-reservation": "1"}, page("Paper"))}, "reserved"),
    "reserved-in-page": ({"/page": page("Paper", head="<meta name='tdm-reservation' content='1'>")}, "reserved"),
    "noai": ({"/page": page("Art", head="<meta name='robots' content='index, noai'>")}, "no-models"),
    "gone": ({"/page": (410, {}, "")}, "gone"),
    "browser-only": ({"/page": "<html><body><div id='root'></div></body></html>"}, "browser-only"),
    "file": ({"/page": (200, {"Content-Type": "application/zip"}, "PK")}, "no-page"),
    "circle": ({"/page": (302, {"Location": "/page"}, "")}, "goes-round"),
}


@pytest.mark.parametrize("way", REFUSALS)
def test_a_refusal_is_final_and_listed_with_its_link(web, way):
    pages, code = REFUSALS[way]
    web.sites["site.example.com"] = pages
    with reader(web) as guest:
        refusal = guest.read("http://site.example.com/page")
    assert isinstance(refusal, web.module.Refusal), refusal
    assert (refusal.url, refusal.code) == ("http://site.example.com/page", code)
    assert refusal.why.endswith(".")
    if way != "circle":
        assert web.asked("site.example.com").count("/page") == (0 if code.startswith(("rules", "no-models")) and way != "noai" else 1)
    names = {headers["user-agent"] for _, _, headers in web.visits}
    assert len(names) == 1 and names.pop().startswith("ProofcrowCollector/1.0"), "one true name for every visit"


def test_a_site_that_refuses_is_left_alone(web):
    many = {f"/{n}": (403, {}, "no") for n in range(6)}
    web.sites |= {"often.example.com": many, "check.example.com": {"/0": CHALLENGE, "/1": page("One")}}
    with reader(web) as guest:
        results = [guest.read(f"http://often.example.com/{n}") for n in range(6)]
        assert {each.code for each in results} == {"forbidden"}
        assert web.asked("often.example.com") == ["/0", "/1", "/2"], "after three refusals it isn't asked again"
        assert [guest.read(f"http://check.example.com/{n}").code for n in range(2)] == ["check", "check"]
        assert web.asked("check.example.com") == ["/0"]


def test_waiting_times_are_kept(web):
    web.settings.RESEARCH_DELAY = 2.0
    turns = iter([(429, {"Retry-After": "20"}, "later"), page("Late")])
    web.sites |= {
        "slow.example.com": {"/robots.txt": "User-agent: *\nCrawl-delay: 7", "/a": page("A"), "/b": page("B")},
        "own.example.com": {"/a": page("A"), "/b": page("B")},
        "later.example.com": {"/a": lambda visit: next(turns)},
        "hours.example.com": {"/a": (503, {"Retry-After": "7200"}, "later")},
        "never.example.com": {"/robots.txt": "User-agent: *\nCrawl-delay: 600", "/a": page("A")},
    }
    waits = {}
    for site, paths in (("slow", "ab"), ("own", "ab"), ("later", "a"), ("hours", "a"), ("never", "a")):
        clock = Clock()
        with reader(web, clock) as guest:
            waits[site] = [guest.read(f"http://{site}.example.com/{path}") for path in paths], clock.waits
    assert waits["slow"][1] == [7.0] and waits["own"][1] == [2.0]
    assert waits["later"][1] == [20.0] and waits["later"][0][0].title == "Late", "the site said when to come back"
    assert waits["hours"][0][0].code == "too-many" and not waits["hours"][1]
    assert waits["never"][0][0].code == "too-slow" and not web.asked("never.example.com")


# ── what a page can't make Proofcrow do ────────────────────────────────────────────

@pytest.mark.parametrize("url", [
    "http://127.0.0.1:8765/health", "http://localhost/", "http://192.168.1.1/admin", "http://[::1]/", "http://router/",
    "http://169.254.169.254/latest/meta-data", "http://nas.local/", "http://10.0.0.1/", "http://2130706433/", "http://0x7f.1/",
])
def test_no_address_leads_into_the_home_network(web, url):
    web.sites["site.example.com"] = {"/page": (302, {"Location": url}, "")}
    with reader(web) as guest:
        assert guest.read(url).code in ("not-outside", "not-reached")
        assert guest.read("http://site.example.com/page").code in ("not-outside", "not-reached")
    assert {site for site, _, _ in web.visits} == {"site.example.com"}


def test_a_name_on_the_internet_that_leads_home_is_refused_when_connecting(proofcrow, monkeypatch):
    module = importlib.import_module("app.research.web")
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
        monkeypatch.delenv(name, raising=False)
    asked = []

    def look_up(host, port, *_, **__):
        asked.append(host)
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("192.168.1.1", port))]

    monkeypatch.setattr(module.socket, "getaddrinfo", look_up)
    monkeypatch.setattr(httpcore.SyncBackend, "connect_tcp", lambda *_, **__: pytest.fail("connected"))
    with module.Reader() as guest:
        assert guest.read("https://harmless.example.com/").code == "not-outside"
    assert asked == ["harmless.example.com"]


@pytest.mark.parametrize("url", ["ftp://x.example.com/a", "javascript:alert(1)", "file:///etc/passwd", "http://me:pw@x.example.com/", "",
                                 "http://", "http://x.example.com:99999/"])
def test_only_web_addresses_are_read(web, url):
    with reader(web) as guest:
        assert guest.read(url).code == "no-address"
    assert not web.visits


def test_a_file_that_grows_when_unpacked_is_cut_off(web, monkeypatch):
    import gzip

    monkeypatch.setattr(web.module, "LONGEST_PAGE", 100_000)
    web.sites["bomb.example.com"] = {"/": (200, {"Content-Encoding": "gzip"}, gzip.compress(b"<p>a " * 1_000_000))}
    with reader(web) as guest:
        assert guest.read("http://bomb.example.com/").code == "too-large"


# ── what a page says ───────────────────────────────────────────────────────────

def test_a_page_brings_its_details(web):
    head = """<meta property="og:site_name" content="Synth Forum"><meta property="article:modified_time" content="2026-05-02T10:00:00Z">
    <script type="application/ld+json">{"@graph": [{"@type": "Article", "datePublished": "2025-11-30"}]}</script>"""
    body = """<h2 id="stage">On stage</h2><p>More.</p><a href="/next?utm_source=x&id=4#top">The next part</a>
    <a href="/page#stage">here</a><nav><a href="/imprint">Imprint</a></nav><a href="mailto:a@b.example.com">write</a>"""
    web.sites["www.synths.example.com"] = {"/old": (301, {"Location": "/page"}, ""), "/page": page("Fantom 8", head=head, body=body)}
    with reader(web) as guest:
        there = guest.read("http://www.synths.example.com/old")
    assert (there.url, there.asked) == ("http://www.synths.example.com/page", "http://www.synths.example.com/old")
    assert (there.title, there.site, there.language, there.published, there.changed) == (
        "Fantom 8", "Synth Forum", "en", "2025-11-30", "2026-05-02")
    assert there.anchors == {"On stage": "stage"}
    assert there.links == [("http://www.synths.example.com/next?id=4", "The next part")]


def test_videos_texts_and_pdfs(web, tmp_path):
    from tests.pdfs import make_pdf

    pdf_file = make_pdf(tmp_path / "a.pdf", [["The fuse is rated for 6.3 A."]]).read_bytes()
    video = page("Video", "x", head="<meta property='og:title' content='How to split'><meta property='og:description' content='A tour.'>")
    web.sites |= {
        "www.youtube.com": {"/watch?v=1": video}, "docs.example.com": {
            "/a.md": (200, {"Content-Type": "text/markdown"}, "# Notes\n\nSome notes."),
            "/a.pdf": (200, {"Content-Type": "application/pdf"}, pdf_file),
            "/broken.pdf": (200, {"Content-Type": "application/pdf"}, b"%PDF-1.7 nothing"),
        },
    }
    with reader(web) as guest:
        there = guest.read("http://www.youtube.com/watch?v=1")
        assert (there.kind, there.title, there.text) == ("video", "How to split", "A tour.")
        assert guest.read("http://docs.example.com/a.md").title == "Notes"
        pdf = guest.read("http://docs.example.com/a.pdf")
        assert pdf.kind == "pdf" and "6.3 A" in pdf.text and pdf.data.startswith(b"%PDF")
        assert guest.read("http://docs.example.com/broken.pdf").code == "no-page"


def test_sites_are_read_at_the_same_time_and_each_one_in_turn(web):
    web.sites |= {f"s{n}.example.com": {f"/{m}": page(f"{n} {m}") for m in range(3)} for n in range(4)}
    urls = [f"http://s{n}.example.com/{m}" for m in range(3) for n in range(4)]
    with reader(web) as guest:
        titles = {each.title for each in guest.read_all(urls)}
    assert len(titles) == 12
    assert web.asked("s2.example.com") == ["/0", "/1", "/2"]


@pytest.mark.parametrize("one, other", [
    ("https://www.a.example.com/x/", "http://a.example.com/x"), ("https://m.example.com/x?utm_medium=mail", "https://example.com/x"),
    ("HTTPS://Example.COM:443/x#part", "https://example.com/x"),
])
def test_two_spellings_of_one_page(web, one, other):
    assert web.pages.same_page(one) == web.pages.same_page(other)


@pytest.mark.parametrize("said, day", [("2026-02-30", ""), ("2099-01-01", ""), ("on 2026-03-14T09:00", "2026-03-14"), (None, ""), ("soon", "")])
def test_only_days_that_can_be_are_dates(web, said, day):
    assert web.pages.as_date(said) == day


BROKEN = ["http://[::1", "http://[x]/a", "http://a:port/", "//[", "http://", "\ud83d"]


@pytest.mark.parametrize("address", BROKEN)
def test_an_address_that_is_none_does_no_harm(address):
    """People, pages and models all get addresses wrong."""
    from app.collecting import joined
    from app.research.page import from_html, same_page, site_of, tidy_address

    assert not tidy_address(address) and isinstance(site_of(address), str) and isinstance(same_page(address), str)
    joined("https://docs.example.com/a", address)
    found = from_html(f"<main><p>Read <a href='{address}'>this</a> and <a href='/more'>more of it</a>.</p></main>".encode("utf-8", "replace"), "https://docs.example.com/a")
    assert ("https://docs.example.com/more", "more of it") in list(found.links)
