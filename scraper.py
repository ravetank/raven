"""
scraper.py
Crawls a website, or the part of it below an address, and saves each page as
clean markdown to data/raw/.

Usage:
    uv run python scraper.py --url https://deepwiki.com/some/repo
    uv run python scraper.py --url https://deepwiki.com/some/repo --dry-run    # list the addresses only
"""

import argparse
import hashlib
import os
import re
import time
from pathlib import Path
from urllib.parse import urlparse

import httpx
from bs4 import BeautifulSoup

# ── project imports ────────────────────────────────────────────────────────────
import sys
sys.path.insert(0, str(Path(__file__).parent))
from app import offline
from app.research import robots
from app.collecting import folder_for, joined, next_step, page_anchors, page_text, page_title, save_document

# ── constants ──────────────────────────────────────────────────────────────────
CRAWL_DELAY     = 1.2       # seconds between requests — be polite
REQUEST_TIMEOUT = 30

HEADERS = {
    "User-Agent": robots.AGENT,
    "Accept": "text/html,application/xhtml+xml",
    "Accept-Language": "en-US,en;q=0.9",
}

# ── helpers ────────────────────────────────────────────────────────────────────

def slugify(text: str) -> str:
    """Convert a URL path or title to a safe filename stem."""
    text = text.strip("/").replace("/", "__")
    text = re.sub(r"[^\w\-]", "_", text)
    text = re.sub(r"_+", "_", text)
    return text.strip("_") or "index"


def extract_content(soup: BeautifulSoup, url: str) -> dict:
    """The title and text of a page."""
    title = page_title(soup, fallback=urlparse(url).path)
    return {"title": title, "url": url, "anchors": page_anchors(soup), "body": page_text(soup)}


def _inside(url: str, root: str) -> bool:
    """Whether a page belongs to the part of the site that starts at root."""
    page, start = urlparse(url), urlparse(root)
    folder = start.path
    if re.search(r"\.\w{2,5}$", folder):  # the root is a file, such as /docs/index.html
        folder = folder.rsplit("/", 1)[0]
    folder = folder.rstrip("/")
    return page.netloc == start.netloc and (page.path == start.path or f"{page.path}/".startswith(f"{folder}/"))


def discover_links(soup: BeautifulSoup, base_url: str, root: str) -> list[str]:
    """
    Find all internal links on the page that are under the same root.
    """
    found = []
    for a in soup.find_all("a", href=True):
        href = a["href"].split("#")[0].split("?")[0]  # strip fragments + params
        if not href:
            continue
        full = joined(base_url, href)
        if full.startswith(("http://", "https://")) and _inside(full, root) and full != base_url:
            found.append(full)

    return list(dict.fromkeys(found))


def save_page(page: dict, out_dir: Path, taken: dict[str, str]) -> Path:
    """
    Save page content as markdown + sidecar JSON metadata. `taken` remembers
    which address has which file name, so that /a/b and /a_b don't share one.
    """
    slug = slugify(urlparse(page["url"]).path)
    if taken.setdefault(slug.lower(), page["url"]) != page["url"]:
        slug = f"{slug}_{hashlib.sha256(page['url'].encode()).hexdigest()[:8]}"
    path = out_dir / f"{slug}.md"
    text = f"# {page['title']}\n\n<!-- source: {page['url']} -->\n\n{page['body']}"
    save_document(path, text, title=page["title"], url=page["url"], source_type="website",
                  anchors=page.get("anchors") or None)
    return path


# ── main crawl loop ────────────────────────────────────────────────────────────

def crawl(root: str, out_dir: Path, dry_run: bool = False, max_pages: int = 0, with_permission: bool = False) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)

    visited:  set[str] = set()
    queue:    list[str] = [root]
    saved:    list[str] = []
    failed:   list[str] = []
    refused:  list[str] = []
    taken:    dict[str, str] = {}
    sites = robots.Sites(with_permission)

    print(f"Starting crawl: {root}")
    print(f"Output dir:     {out_dir}")
    if max_pages:
        print(f"Max pages:      {max_pages}")
    if dry_run:
        print("DRY RUN — no files will be written\n")

    with httpx.Client(headers=HEADERS, timeout=REQUEST_TIMEOUT, follow_redirects=True) as client:
        while queue:
            url = queue.pop(0)
            if url.rstrip("/") in visited:
                continue
            visited.add(url.rstrip("/"))

            if max_pages and len(visited) > max_pages:
                print(f"  Reached max-pages limit ({max_pages}), stopping.")
                break

            if reason := sites.refusal(client, url):
                print(f"  ↷ Left out, because {reason}: {url}")
                (refused if sites.of(client, url).is_there else failed).append(url)
                continue
            pause = max(CRAWL_DELAY, sites.of(client, url).delay)
            print(f"  Fetching: {url}")

            try:
                resp = client.get(url)
                resp.raise_for_status()
            except httpx.HTTPStatusError as e:
                print(f"    ✗ HTTP {e.response.status_code}")
                failed.append(url)
                time.sleep(pause)
                continue
            except Exception as e:
                print(f"    ✗ Error: {e}")
                failed.append(url)
                time.sleep(pause)
                continue

            landed = str(resp.url)
            if len(visited) == 1 and landed != url:
                root = landed  # the start address itself moved
            elif not _inside(landed, root):
                print(f"    ↷ Leads elsewhere, skipped: {landed}")
                continue
            if "html" not in resp.headers.get("content-type", "html"):
                print(f"    ↷ Not a web page, skipped: {resp.headers['content-type']}")
                continue

            soup = BeautifulSoup(resp.text, "html.parser")

            # discover new links before extracting content
            new_links = discover_links(soup, landed, root)
            for link in new_links:
                if link.rstrip("/") not in visited and link not in queue:
                    queue.append(link)

            page = extract_content(soup, url)
            if not page["body"]:
                print("    ✗ No content extracted")
                failed.append(url)
                time.sleep(pause)
                continue

            word_count = len(page["body"].split())
            print(f"    ✓ {page['title']!r} — {word_count} words")

            if not dry_run:
                path = save_page(page, out_dir, taken)
                saved.append(str(path))

            time.sleep(pause)

    print(f"\n{'─'*60}")
    print("Crawl complete.")
    print(f"  Pages visited : {len(visited)}")
    print(f"  Pages saved   : {len(saved)}")
    print(f"  Failed        : {len(failed)}")
    if refused:
        print(f"  Left out      : {len(refused)}, by the site's own rules. If its owner lets you collect it, add --with-permission")
    if failed:
        print("  Failed URLs:")
        for u in failed:
            print(f"    - {u}")


# ── entry point ────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    offline.needs_the_internet("The website collector")
    parser = argparse.ArgumentParser(prog=os.environ.get("PROOFCROW_COMMAND"), description="Collect a website, or the part of it below an address")
    parser.add_argument(
        "--url",
        required=True,
        help="Where to start. Only pages below this address are collected",
    )
    parser.add_argument(
        "--out",
        default=None,
        help="Name of the folder in Proofcrow's data (default: derived from the address)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Discover and list URLs without saving anything",
    )
    parser.add_argument(
        "--max-pages",
        type=int,
        default=0,
        help="Maximum number of pages to crawl (0 = unlimited)",
    )
    parser.add_argument(
        "--with-permission",
        action="store_true",
        help="The site is yours, or its owner lets you collect it, so leave its rules for programs aside",
    )
    args = parser.parse_args()

    args.url = args.url if "://" in args.url else f"https://{args.url}"
    try:
        place = urlparse(args.url)
    except ValueError:
        place = urlparse("")
    if place.scheme not in ("http", "https") or not place.hostname or "." not in place.hostname and place.hostname != "localhost":
        parser.error(f"--url has to be the address of a page, such as https://docs.example.com/guide, and not {args.url.removeprefix('https://')}")
    # e.g. /some/repo -> some__repo, and a whole site gets its own name
    out_dir = folder_for(args.out, slugify(place.path) if place.path.strip("/") else slugify(place.netloc))
    crawl(root=args.url, out_dir=out_dir, dry_run=args.dry_run, max_pages=args.max_pages, with_permission=args.with_permission)
    if not args.dry_run:
        print(next_step(out_dir))
