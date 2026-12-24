"""
github_scraper.py
Scrapes GitHub issues, discussions, and release notes from a public repo
via the GitHub REST and GraphQL APIs. Outputs clean markdown files with
rich metadata for the ingest pipeline.

Usage:
    uv run python github_scraper.py --repo kwaroran/RisuAI
    uv run python github_scraper.py --repo kwaroran/RisuAI --what issues discussions releases
    uv run python github_scraper.py --repo kwaroran/RisuAI --what issues --max-issues 500
    uv run python github_scraper.py --repo kwaroran/RisuAI --dry-run
"""

import argparse
import os
import re
import sys
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))
from app import offline
from app.collecting import save_document
from config.settings import RAW_DIR

# ── constants ──────────────────────────────────────────────────────────────────
GITHUB_API       = "https://api.github.com"
GITHUB_GRAPHQL   = "https://api.github.com/graphql"
REQUEST_DELAY    = 0.5   # seconds between API calls — stay well under rate limits
DEFAULT_MAX      = 1000  # default max items per category


# ── helpers ────────────────────────────────────────────────────────────────────

def _slugify(text: str) -> str:
    text = re.sub(r"[^\w\-]", "_", str(text))
    return re.sub(r"_+", "_", text).strip("_")


def _get_headers(token: str | None) -> dict:
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def _author(entry: dict, field: str = "author") -> str:
    """Who wrote something. GitHub sends nothing for an account that was deleted."""
    return (entry.get(field) or {}).get("login") or "deleted account"


def _check(resp: httpx.Response) -> httpx.Response:
    """Stop with an explanation when GitHub refuses, rather than saving half a page."""
    if resp.status_code in (403, 429) and resp.headers.get("x-ratelimit-remaining") == "0":
        reset = time.strftime("%H:%M", time.localtime(int(resp.headers.get("x-ratelimit-reset", 0))))
        sys.exit(
            f"\n✗ GitHub's hourly limit is used up until {reset}. What was saved so far is kept. "
            "Set GITHUB_TOKEN for a higher limit, then run this again."
        )
    if resp.status_code == 401:
        sys.exit("\n✗ GitHub doesn't accept this GITHUB_TOKEN. Discussions need one, the rest works without.")
    resp.raise_for_status()
    return resp


def _ask(client: httpx.Client, headers: dict, query: str, **variables) -> dict:
    """Send a GraphQL question. GitHub answers those it can't handle with a list of errors."""
    resp = client.post(GITHUB_GRAPHQL, headers=headers, json={"query": query, "variables": variables})
    data = _check(resp).json()
    if data.get("errors"):
        problem = "; ".join(str(error.get("message", error)) for error in data["errors"])
        sys.exit(f"\n✗ GitHub couldn't send the discussions: {problem}. What was saved so far is kept, "
                 "and the list is not complete. Run this again to get the rest.")
    return data["data"]


def _pages(client: httpx.Client, headers: dict, url: str, **params):
    """Every item of a list that GitHub sends a hundred at a time."""
    page = 1
    while items := _check(client.get(url, headers=headers, params={"per_page": 100, "page": page, **params})).json():
        yield from items
        if len(items) < 100:
            return
        page += 1
        time.sleep(REQUEST_DELAY)


def _check_rate_limit(client: httpx.Client, headers: dict) -> None:
    resp = client.get(f"{GITHUB_API}/rate_limit", headers=headers)
    data = _check(resp).json()
    remaining = data["resources"]["core"]["remaining"]
    graphql_remaining = data["resources"]["graphql"]["remaining"]
    print(f"  Rate limit: REST {remaining} remaining, GraphQL {graphql_remaining} remaining")


# ── Issues ─────────────────────────────────────────────────────────────────────

def scrape_issues(
    client: httpx.Client,
    headers: dict,
    owner: str,
    repo: str,
    out_dir: Path,
    max_items: int = DEFAULT_MAX,
    dry_run: bool = False,
) -> int:
    """
    Fetch all issues (open + closed) with their comments.
    Filters out pull requests (GitHub's API returns PRs as issues).
    Saves high-value issues: those with comments, solutions, or workarounds.
    """
    print("\n── Issues ──────────────────────────────────────────")
    saved = 0
    page  = 1

    while saved < max_items:
        resp = client.get(
            f"{GITHUB_API}/repos/{owner}/{repo}/issues",
            headers=headers,
            params={
                "state": "all",
                "per_page": 100,
                "page": page,
                "sort": "updated",
                "direction": "desc",
            },
        )
        issues = _check(resp).json()

        if not issues:
            break

        for issue in issues:
            if saved >= max_items:
                break

            # skip pull requests
            if "pull_request" in issue:
                continue

            number   = issue["number"]
            title    = issue.get("title", "")
            body     = issue.get("body") or ""
            state    = issue.get("state", "")
            labels   = [label["name"] for label in issue.get("labels", [])]
            comments = issue.get("comments", 0)
            url      = issue.get("html_url", "")

            # skip issues with no content and no comments — pure noise
            if not body.strip() and comments == 0:
                continue

            print(f"  #{number} [{state}] {title[:60]} ({comments} comments)")

            if dry_run:
                saved += 1
                continue

            # fetch comments if any
            comment_texts = []
            if comments > 0:
                time.sleep(REQUEST_DELAY)
                for c in _pages(client, headers, f"{GITHUB_API}/repos/{owner}/{repo}/issues/{number}/comments"):
                    cbody = c.get("body") or ""
                    if cbody.strip():
                        comment_texts.append(f"**{_author(c, 'user')}:** {cbody.strip()}")

            # build markdown document
            label_str = ", ".join(labels) if labels else "none"
            md = f"""# Issue #{number}: {title}

<!-- source: {url} -->
<!-- source_type: issue -->
<!-- issue_number: {number} -->
<!-- state: {state} -->
<!-- labels: {label_str} -->

## Description

{body.strip()}
"""
            if comment_texts:
                md += "\n## Comments\n\n" + "\n\n---\n\n".join(comment_texts)

            slug     = f"issue_{number}_{_slugify(title[:50])}"
            md_path  = out_dir / f"{slug}.md"

            save_document(
                md_path, md,
                title=f"Issue #{number}: {title}",
                url=url,
                source_type="issue",
                issue_number=number,
                state=state,
                labels=labels,
            )

            saved += 1
            time.sleep(REQUEST_DELAY)

        page += 1
        time.sleep(REQUEST_DELAY)

    print(f"  Saved {saved} issues")
    return saved


# ── Discussions ────────────────────────────────────────────────────────────────

COMMENT_FIELDS = """
fragment comments on DiscussionCommentConnection {
  pageInfo { hasNextPage endCursor }
  nodes {
    id
    body
    author { login }
    upvoteCount
    replies(first: 100) { ...replies }
  }
}
fragment replies on DiscussionCommentConnection {
  pageInfo { hasNextPage endCursor }
  nodes { body author { login } }
}
"""

DISCUSSIONS_QUERY = """
query($owner: String!, $repo: String!, $cursor: String) {
  repository(owner: $owner, name: $repo) {
    discussions(first: 25, after: $cursor, orderBy: {field: UPDATED_AT, direction: DESC}) {
      pageInfo { hasNextPage endCursor }
      nodes {
        number
        title
        body
        url
        category { name }
        upvoteCount
        answer { body author { login } }
        comments(first: 100) { ...comments }
      }
    }
  }
}
""" + COMMENT_FIELDS

# The rest of the comments, for a discussion with more than a hundred
MORE_COMMENTS_QUERY = """
query($owner: String!, $repo: String!, $number: Int!, $cursor: String) {
  repository(owner: $owner, name: $repo) {
    discussion(number: $number) { comments(first: 100, after: $cursor) { ...comments } }
  }
}
""" + COMMENT_FIELDS

# The rest of the replies, for a comment with more than a hundred
MORE_REPLIES_QUERY = """
query($comment: ID!, $cursor: String) {
  node(id: $comment) {
    ... on DiscussionComment {
      replies(first: 100, after: $cursor) { pageInfo { hasNextPage endCursor } nodes { body author { login } } }
    }
  }
}
"""


def _rest(found: dict, more) -> list[dict]:
    """Everything in a list that GitHub sends in parts. `more` gets the part after a cursor."""
    items = list(found.get("nodes") or [])
    while (found.get("pageInfo") or {}).get("hasNextPage"):
        time.sleep(REQUEST_DELAY)
        found = more(found["pageInfo"]["endCursor"])
        items += found["nodes"]
    return items


def _all_comments(client: httpx.Client, headers: dict, owner: str, repo: str, disc: dict) -> list[dict]:
    """Every comment of a discussion, each with every reply."""
    def more_comments(cursor: str) -> dict:
        data = _ask(client, headers, MORE_COMMENTS_QUERY, owner=owner, repo=repo, number=disc["number"], cursor=cursor)
        return data["repository"]["discussion"]["comments"]

    comments = _rest(disc.get("comments") or {}, more_comments)
    for comment in comments:
        def more_replies(cursor: str, comment: str = comment.get("id", "")) -> dict:
            return _ask(client, headers, MORE_REPLIES_QUERY, comment=comment, cursor=cursor)["node"]["replies"]

        comment["replies"] = {"nodes": _rest(comment.get("replies") or {}, more_replies)}
    return comments


def scrape_discussions(
    client: httpx.Client,
    headers: dict,
    owner: str,
    repo: str,
    out_dir: Path,
    max_items: int = DEFAULT_MAX,
    dry_run: bool = False,
) -> int:
    """
    Fetch GitHub Discussions via GraphQL API.
    Prioritises answered discussions and those with high upvotes.
    """
    print("\n── Discussions ─────────────────────────────────────")

    graphql_headers = {**headers, "Content-Type": "application/json"}
    saved  = 0
    cursor = None

    while saved < max_items:
        data = _ask(client, graphql_headers, DISCUSSIONS_QUERY, owner=owner, repo=repo, cursor=cursor)
        disc_data = data["repository"]["discussions"]
        nodes     = disc_data["nodes"]
        page_info = disc_data["pageInfo"]

        if not nodes:
            break

        for disc in nodes:
            if saved >= max_items:
                break

            number   = disc["number"]
            title    = disc.get("title", "")
            body     = disc.get("body") or ""
            url      = disc.get("url", "")
            category = (disc.get("category") or {}).get("name", "")
            upvotes  = disc.get("upvoteCount", 0)
            answer   = disc.get("answer")

            print(f"  #{number} [{category}] {title[:60]} (👍 {upvotes})")

            if dry_run:
                saved += 1
                continue

            md = f"""# Discussion #{number}: {title}

<!-- source: {url} -->
<!-- source_type: discussion -->
<!-- discussion_number: {number} -->
<!-- category: {category} -->
<!-- upvotes: {upvotes} -->

## Question

{body.strip()}
"""
            if answer:
                md += f"\n## ✅ Accepted Answer (by {_author(answer)})\n\n{(answer.get('body') or '').strip()}\n"

            comments = _all_comments(client, graphql_headers, owner, repo, disc)
            if comments:
                md += "\n## Discussion\n\n"
                for c in comments:
                    cauthor  = _author(c)
                    cbody    = c.get("body") or ""
                    cupvotes = c.get("upvoteCount", 0)
                    if cbody.strip():
                        md += f"**{cauthor}** (👍 {cupvotes}):\n{cbody.strip()}\n\n"

                    for reply in c["replies"]["nodes"]:
                        rauthor = _author(reply)
                        rbody   = reply.get("body") or ""
                        if rbody.strip():
                            md += f"↳ **{rauthor}:** {rbody.strip()}\n\n"

            slug      = f"discussion_{number}_{_slugify(title[:50])}"
            md_path   = out_dir / f"{slug}.md"

            save_document(
                md_path, md,
                title=f"Discussion #{number}: {title}",
                url=url,
                source_type="discussion",
                discussion_number=number,
                category=category,
                upvotes=upvotes,
                has_answer=answer is not None,
            )

            saved += 1

        if not page_info["hasNextPage"]:
            break
        cursor = page_info["endCursor"]
        time.sleep(REQUEST_DELAY)

    print(f"  Saved {saved} discussions")
    return saved


# ── Release Notes ──────────────────────────────────────────────────────────────

def scrape_releases(
    client: httpx.Client,
    headers: dict,
    owner: str,
    repo: str,
    out_dir: Path,
    max_items: int = 100,
    dry_run: bool = False,
) -> int:
    """Fetch all release notes / changelogs."""
    print("\n── Releases ────────────────────────────────────────")
    saved = 0
    page  = 1

    while saved < max_items:
        resp = client.get(
            f"{GITHUB_API}/repos/{owner}/{repo}/releases",
            headers=headers,
            params={"per_page": 100, "page": page},
        )
        releases = _check(resp).json()

        if not releases:
            break

        for release in releases:
            tag     = release.get("tag_name", "")
            name    = release.get("name") or tag
            body    = release.get("body") or ""
            url     = release.get("html_url", "")
            draft   = release.get("draft", False)
            prerel  = release.get("prerelease", False)
            date    = (release.get("published_at") or "")[:10]

            if draft:
                continue
            if not body.strip():
                continue

            print(f"  {tag} — {name[:60]} ({date})")

            if dry_run:
                saved += 1
                continue

            md = f"""# Release {tag}: {name}

<!-- source: {url} -->
<!-- source_type: release -->
<!-- tag: {tag} -->
<!-- date: {date} -->
<!-- prerelease: {prerel} -->

{body.strip()}
"""
            slug      = f"release_{_slugify(tag)}"
            md_path   = out_dir / f"{slug}.md"

            save_document(
                md_path, md,
                title=f"Release {tag}: {name}",
                url=url,
                source_type="release",
                tag=tag,
                date=date,
                prerelease=prerel,
            )

            saved += 1

        page += 1
        time.sleep(REQUEST_DELAY)

    print(f"  Saved {saved} releases")
    return saved


# ── main ───────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="GitHub issues/discussions/releases scraper")
    parser.add_argument("--repo",        required=True, help="owner/repo e.g. kwaroran/RisuAI")
    parser.add_argument("--out",         default=None,  help="Output subdir under data/raw/")
    parser.add_argument("--what",        nargs="+",     default=["issues", "discussions", "releases"],
                        choices=["issues", "discussions", "releases"],
                        help="Which content types to scrape")
    parser.add_argument("--max-issues",  type=int, default=DEFAULT_MAX)
    parser.add_argument("--max-discussions", type=int, default=DEFAULT_MAX)
    parser.add_argument("--max-releases",    type=int, default=100)
    parser.add_argument("--dry-run",     action="store_true")
    args = parser.parse_args()

    if not re.fullmatch(r"[\w.-]+/[\w.-]+", args.repo):
        parser.error("--repo has to look like owner/repo, for example kwaroran/RisuAI")
    owner, repo = args.repo.split("/")
    token = os.environ.get("GITHUB_TOKEN")

    if not token:
        print("WARNING: GITHUB_TOKEN not set — rate limited to 60 req/hour")

    out_subdir = args.out or f"{_slugify(owner)}_{_slugify(repo)}_github"
    out_dir    = RAW_DIR / out_subdir
    out_dir.mkdir(parents=True, exist_ok=True)

    print(f"Repo:       {owner}/{repo}")
    print(f"Output:     {out_dir}")
    print(f"Scraping:   {', '.join(args.what)}")
    if args.dry_run:
        print("DRY RUN — no files will be written\n")

    headers = _get_headers(token)
    limits  = {"issues": args.max_issues, "discussions": args.max_discussions, "releases": args.max_releases}
    counts: dict[str, int] = {}

    with httpx.Client(timeout=30, follow_redirects=True) as client:
        _check_rate_limit(client, headers)

        if "issues" in args.what:
            counts["issues"] = scrape_issues(client, headers, owner, repo, out_dir, limits["issues"], args.dry_run)

        if "discussions" in args.what and not token:
            print("\n  ! Discussions were skipped, because GitHub only sends them with a GITHUB_TOKEN")
        elif "discussions" in args.what:
            counts["discussions"] = scrape_discussions(client, headers, owner, repo, out_dir, limits["discussions"], args.dry_run)

        if "releases" in args.what:
            counts["releases"] = scrape_releases(client, headers, owner, repo, out_dir, limits["releases"], args.dry_run)

    print(f"\n{'─'*60}")
    print(f"Done. Total saved: {sum(counts.values())}")
    for kind, count in counts.items():
        if count >= limits[kind]:
            print(f"! Stopped at {count} {kind}, so there may be more. --max-{kind} raises the limit.")
    if not args.dry_run:
        print("\nNext step:")
        print(f"  uv run python -m app.ingest --corpus {out_subdir}")


if __name__ == "__main__":
    offline.needs_the_internet("The GitHub collector")
    try:
        main()
    except httpx.HTTPError as error:
        sys.exit(f"\n✗ GitHub stopped answering: {error or type(error).__name__}\n"
                 "What was saved so far is kept, but the rest is missing. Run this again to get it.")
