"""The website, GitHub and OBS forum collectors, against made-up sites."""

import json

import httpx
import pytest
from bs4 import BeautifulSoup

import batch_scraper
import github_scraper
import scraper


REAL_CLIENT = httpx.Client


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    for module in (scraper, github_scraper, batch_scraper):
        monkeypatch.setattr(module.time, "sleep", lambda seconds: None)


def client_for(pages: dict[str, object], **options) -> httpx.Client:
    """A client whose pages come from a dictionary. Anything else is a 404."""

    def answer(request: httpx.Request) -> httpx.Response:
        page = pages.get(str(request.url).split("?")[0])
        if page is None:
            return httpx.Response(404)
        if isinstance(page, httpx.Response):
            return page
        if isinstance(page, str):
            return httpx.Response(200, html=page)
        number, size = int(request.url.params.get("page", 1)), int(request.url.params.get("per_page", 100))
        return httpx.Response(200, json=page[(number - 1) * size:number * size])

    return REAL_CLIENT(transport=httpx.MockTransport(answer), **options)


# ── websites ─────────────────────────────────────────────────────────────────

ROOT = "https://deepwiki.com/kwaroran/RisuAI"


def test_a_website_is_followed_and_saved(tmp_path, monkeypatch):
    pages = {
        ROOT: f'<main><h1>Overview</h1><p>alpha</p><a href="{ROOT}/lorebook">next</a></main>',
        f"{ROOT}/lorebook": "<main><h1>Lorebook</h1><nav>menu</nav><p>bravo</p></main>",
    }
    monkeypatch.setattr(scraper.httpx, "Client", lambda **kwargs: client_for(pages))
    scraper.crawl(ROOT, tmp_path)
    saved = {p.name: p.read_text(encoding="utf-8") for p in tmp_path.glob("*.md")}
    assert len(saved) == 2
    assert "bravo" in saved["kwaroran_RisuAI_lorebook.md"]
    assert "menu" not in saved["kwaroran_RisuAI_lorebook.md"]
    meta = json.loads((tmp_path / "kwaroran_RisuAI_lorebook.meta.json").read_text(encoding="utf-8"))
    assert meta["url"] == f"{ROOT}/lorebook"


def test_a_similarly_named_project_is_left_alone():
    page = BeautifulSoup(
        f'<a href="{ROOT}/lorebook">in</a><a href="{ROOT}-fork/lorebook">out</a>', "html.parser"
    )
    assert scraper.discover_links(page, ROOT, ROOT) == [f"{ROOT}/lorebook"]


def crawl(pages, tmp_path, monkeypatch, root=ROOT) -> dict[str, str]:
    monkeypatch.setattr(scraper.httpx, "Client", lambda **kwargs: client_for(pages, follow_redirects=True))
    scraper.crawl(root, tmp_path)
    return {p.name: p.read_text(encoding="utf-8") for p in tmp_path.glob("*.md")}


def test_a_site_that_starts_at_a_file_is_followed(tmp_path, monkeypatch):
    site = "https://site.test/docs/"
    saved = crawl({
        site + "index.html": '<main><h1>Start</h1><a href="setup.html">setup</a><a href="/shop/">shop</a></main>',
        site + "setup.html": "<main><h1>Setup</h1><p>bravo</p></main>",
        "https://site.test/shop/": "<main><p>buy now</p></main>",
    }, tmp_path, monkeypatch, root=site + "index.html")
    assert len(saved) == 2
    assert "buy now" not in "".join(saved.values())


def test_pages_with_similar_addresses_keep_their_own_files(tmp_path, monkeypatch):
    saved = crawl({
        ROOT: f'<main><a href="{ROOT}/a/b">1</a><a href="{ROOT}/a_b">2</a><a href="{ROOT}/A_b/">3</a></main>',
        f"{ROOT}/a/b": "<main><p>alpha</p></main>",
        f"{ROOT}/a_b": "<main><p>bravo</p></main>",
        f"{ROOT}/A_b/": "<main><p>charlie</p></main>",
    }, tmp_path, monkeypatch)
    assert len({name.lower() for name in saved}) == 4  # Windows ignores capitals
    assert all(word in "".join(saved.values()) for word in ("alpha", "bravo", "charlie"))


def test_downloads_and_pages_that_lead_elsewhere_are_not_saved(tmp_path, monkeypatch):
    saved = crawl({
        ROOT: f'<main><p>start</p><a href="{ROOT}/file">1</a><a href="{ROOT}/moved">2</a></main>',
        f"{ROOT}/file": httpx.Response(200, content=b"%PDF-1.4", headers={"content-type": "application/pdf"}),
        f"{ROOT}/moved": httpx.Response(302, headers={"location": "https://elsewhere.test/"}),
        "https://elsewhere.test/": "<main><p>other site</p></main>",
    }, tmp_path, monkeypatch)
    assert len(saved) == 1


def test_a_start_address_that_moved_is_followed(tmp_path, monkeypatch):
    saved = crawl({
        "https://old.test/docs": httpx.Response(301, headers={"location": "https://new.test/docs/"}),
        "https://new.test/docs/": '<main><p>alpha</p><a href="/docs/two">2</a></main>',
        "https://new.test/docs/two": "<main><p>bravo</p></main>",
    }, tmp_path, monkeypatch, root="https://old.test/docs")
    assert "alpha" in "".join(saved.values()) and "bravo" in "".join(saved.values())


# ── GitHub ───────────────────────────────────────────────────────────────────

API = "https://api.github.com/repos/owner/repo"


def issue_with_comment(user):
    return {
        f"{API}/issues": [
            {"number": 7, "title": "It breaks", "body": "alpha", "state": "closed",
             "labels": [{"name": "bug"}], "comments": 1, "html_url": "https://github.test/7"},
            {"number": 8, "title": "A pull request", "body": "x", "pull_request": {}},
        ],
        f"{API}/issues/7/comments": [{"user": user, "body": "bravo"}],
    }


def test_an_issue_is_saved_with_its_comments(tmp_path):
    pages = issue_with_comment({"login": "sam"})
    assert github_scraper.scrape_issues(client_for(pages), {}, "owner", "repo", tmp_path) == 1
    text = (tmp_path / "issue_7_It_breaks.md").read_text(encoding="utf-8")
    assert "alpha" in text and "**sam:** bravo" in text


def test_a_comment_from_a_deleted_account_is_kept(tmp_path):
    github_scraper.scrape_issues(client_for(issue_with_comment(None)), {}, "owner", "repo", tmp_path)
    assert "bravo" in (tmp_path / "issue_7_It_breaks.md").read_text(encoding="utf-8")


def test_every_comment_on_a_long_issue_is_kept(tmp_path):
    pages = issue_with_comment({"login": "sam"})
    pages[f"{API}/issues/7/comments"] = [{"user": {"login": "sam"}, "body": f"comment-{n}."} for n in range(230)]
    github_scraper.scrape_issues(client_for(pages), {}, "owner", "repo", tmp_path)
    text = (tmp_path / "issue_7_It_breaks.md").read_text(encoding="utf-8")
    assert [n for n in range(230) if f"comment-{n}." not in text] == []


def test_a_used_up_limit_is_explained(tmp_path):
    refused = httpx.Response(403, headers={"x-ratelimit-remaining": "0", "x-ratelimit-reset": "1766500000"})
    pages = issue_with_comment({"login": "sam"}) | {f"{API}/issues/7/comments": refused}
    with pytest.raises(SystemExit, match="hourly limit is used up until"):
        github_scraper.scrape_issues(client_for(pages), {}, "owner", "repo", tmp_path)
    assert list(tmp_path.glob("*.md")) == []  # and no issue is saved without its comments


def test_a_long_discussion_is_kept_whole(tmp_path):
    def comments(numbers, more):
        return {"pageInfo": {"hasNextPage": more, "endCursor": "next"}, "nodes": [
            {"body": f"comment-{n}.", "author": None, "upvoteCount": 0,
             "replies": {"totalCount": 1, "nodes": [{"body": f"reply-{n}.", "author": None}]}} for n in numbers
        ]}

    asked = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(json.loads(request.content))
        if "number" in asked[-1]["variables"]:
            repository = {"discussion": {"comments": comments(range(100, 130), more=False)}}
        else:
            repository = {"discussions": {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": [{
                "number": 3, "title": "How", "body": "alpha", "url": "https://github.test/3", "category": None,
                "upvoteCount": 1, "answer": {"body": "bravo", "author": None},
                "comments": comments(range(100), more=True),
            }]}}
        return httpx.Response(200, json={"data": {"repository": repository}})

    client = REAL_CLIENT(transport=httpx.MockTransport(answer))
    assert github_scraper.scrape_discussions(client, {}, "owner", "repo", tmp_path) == 1
    text = (tmp_path / "discussion_3_How.md").read_text(encoding="utf-8")
    assert "bravo" in text
    assert [n for n in range(130) if f"comment-{n}." not in text or f"reply-{n}." not in text] == []
    assert asked[1]["variables"]["cursor"] == "next"


def test_releases_are_saved(tmp_path):
    pages = {f"{API}/releases": [
        {"tag_name": "v1.2", "name": "Spring", "body": "alpha", "published_at": "2026-05-01T00:00:00Z"},
        {"tag_name": "v1.3", "body": "secret", "draft": True},
    ]}
    assert github_scraper.scrape_releases(client_for(pages), {}, "owner", "repo", tmp_path) == 1
    assert "alpha" in (tmp_path / "release_v1_2.md").read_text(encoding="utf-8")


# ── OBS forum plugins ────────────────────────────────────────────────────────

FORUM = "https://obsproject.com/forum"


def test_the_plugin_list_is_read(tmp_path):
    listing = tmp_path / "plugins.txt"
    listing.write_text(
        f"# Move\n{FORUM}/resources/move.913/\n* [{FORUM}/resources/move.913/]\n\n# Empty\n",
        encoding="utf-8",
    )
    assert batch_scraper._parse_input_file(listing) == [
        {"name": "Move", "urls": [f"{FORUM}/resources/move.913/"]}
    ]


def test_a_plugin_page_and_its_discussion_are_saved(tmp_path):
    base = f"{FORUM}/resources/move.913/"
    pages = {
        base: f'<main><h1>Move</h1><p>alpha</p><a href="{FORUM}/threads/move.1/">Discussion</a></main>',
        base + "updates": "<main><h1>Updates</h1><p>bravo</p></main>",
        f"{FORUM}/threads/move.1/": "<main><p>charlie</p></main>",
    }
    saved = batch_scraper.scrape_plugin(client_for(pages), {"name": "Move", "urls": [base]}, tmp_path)
    names = {p.name for p in tmp_path.glob("*.md")}
    assert names == {"move_main.md", "move_updates.md", "move_discussion.md"}
    assert saved == 3


POSTS = """<main>{}</main><a href="{}">Next</a>"""


def post(text):
    return f'<article class="message"><header>today</header><article class="body"><p>{text}</p></article></article>'


def test_every_post_on_every_page_of_a_discussion_is_kept(tmp_path):
    thread = f"{FORUM}/threads/move.1/"
    pages = {
        thread: POSTS.format(post("one") + post("two") + post("three"), thread + "page-2"),
        thread + "page-2": POSTS.format(post("four") + post("five"), thread),  # leads back to the start
    }
    text = batch_scraper._scrape_discussion_thread(client_for(pages), thread)
    assert [text.count(word) for word in ("one", "two", "three", "four", "five", "today")] == [1, 1, 1, 1, 1, 0]


def test_resume_fetches_only_what_is_missing(tmp_path):
    base = f"{FORUM}/resources/move.913/"
    pages = {
        base: f'<main><p>alpha</p><a href="{FORUM}/threads/move.1/">Discussion</a></main>',
        f"{FORUM}/threads/move.1/": "<main><p>charlie</p></main>",
    }
    plugin = {"name": "Move", "urls": [base]}
    batch_scraper.scrape_plugin(client_for(pages), plugin, tmp_path)
    (tmp_path / "move_discussion.md").unlink()
    assert batch_scraper.scrape_plugin(client_for(pages), plugin, tmp_path, resume=True) == 1
    assert "charlie" in (tmp_path / "move_discussion.md").read_text(encoding="utf-8")


def test_two_plugins_pages_and_a_plugin_listed_twice(tmp_path):
    listing = tmp_path / "plugins.txt"
    one, two = f"{FORUM}/resources/move.913/", f"{FORUM}/resources/move-pro.914/"
    listing.write_bytes(f"# Move\n{one}\n# move!\n{two}\n".encode("utf-16"))
    [plugin] = batch_scraper._parse_input_file(listing)
    pages = {one: "<main><p>alpha</p></main>", two: "<main><p>bravo</p></main>"}
    out = tmp_path / "out"
    out.mkdir()
    assert batch_scraper.scrape_plugin(client_for(pages), plugin, out) == 2
    assert len(list(out.glob("*.md"))) == 2


def test_two_links_on_one_site_are_both_saved(tmp_path):
    pages = {
        "https://site.test/one": "<main><h1>One</h1><p>alpha</p></main>",
        "https://site.test/two": "<main><h1>Two</h1><p>bravo</p></main>",
    }
    saved = batch_scraper.scrape_plugin(
        client_for(pages), {"name": "Move", "urls": list(pages)}, tmp_path
    )
    text = "".join(p.read_text(encoding="utf-8") for p in tmp_path.glob("*.md"))
    assert "alpha" in text and "bravo" in text
    assert saved == len(list(tmp_path.glob("*.md"))) == 2


def test_a_plugin_page_has_a_title_file(tmp_path):
    pages = {"https://site.test/one": "<main><h1>One</h1><p>alpha</p></main>"}
    batch_scraper.scrape_plugin(client_for(pages), {"name": "Move", "urls": list(pages)}, tmp_path)
    metas = [json.loads(p.read_text(encoding="utf-8")) for p in tmp_path.glob("*.meta.json")]
    assert [m["url"] for m in metas] == ["https://site.test/one"]
