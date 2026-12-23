"""The website, GitHub and OBS forum collectors, against made-up sites."""

import json

import httpx
import pytest
from bs4 import BeautifulSoup

import batch_scraper
import github_scraper
import scraper
from tests.faults import fault


REAL_CLIENT = httpx.Client


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    for module in (scraper, github_scraper, batch_scraper):
        monkeypatch.setattr(module.time, "sleep", lambda seconds: None)


def client_for(pages: dict[str, object]) -> httpx.Client:
    """A client whose pages come from a dictionary. Anything else is a 404."""

    def answer(request: httpx.Request) -> httpx.Response:
        page = pages.get(str(request.url).split("?")[0])
        if page is None:
            return httpx.Response(404)
        if isinstance(page, str):
            return httpx.Response(200, html=page)
        number = int(request.url.params.get("page", 1))
        return httpx.Response(200, json=page if number == 1 else [])

    return REAL_CLIENT(transport=httpx.MockTransport(answer))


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


@fault(20, "fix/collectors")
def test_a_similarly_named_project_is_left_alone():
    page = BeautifulSoup(
        f'<a href="{ROOT}/lorebook">in</a><a href="{ROOT}-fork/lorebook">out</a>', "html.parser"
    )
    assert scraper.discover_links(page, ROOT, ROOT) == [f"{ROOT}/lorebook"]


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


@fault(15, "fix/collectors")
def test_a_comment_from_a_deleted_account_is_kept(tmp_path):
    github_scraper.scrape_issues(client_for(issue_with_comment(None)), {}, "owner", "repo", tmp_path)
    assert "bravo" in (tmp_path / "issue_7_It_breaks.md").read_text(encoding="utf-8")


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


@fault(16, "fix/collectors")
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


@fault(9, "fix/collectors")
def test_a_plugin_page_has_a_title_file(tmp_path):
    pages = {"https://site.test/one": "<main><h1>One</h1><p>alpha</p></main>"}
    batch_scraper.scrape_plugin(client_for(pages), {"name": "Move", "urls": list(pages)}, tmp_path)
    metas = [json.loads(p.read_text(encoding="utf-8")) for p in tmp_path.glob("*.meta.json")]
    assert [m["url"] for m in metas] == ["https://site.test/one"]
