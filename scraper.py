"""
scraper.py
Crawls a DeepWiki site and saves each page as clean markdown to data/raw/.

Usage:
    uv run python scraper.py                        # scrape RisuAI (default)
    uv run python scraper.py --url https://deepwiki.com/some/other/repo
    uv run python scraper.py --dry-run              # list discovered URLs only
"""

import argparse
import hashlib
import re
import time
from pathlib import Path
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

# ── project imports ────────────────────────────────────────────────────────────
import sys
sys.path.insert(0, str(Path(__file__).parent))
from app import offline
from app.collecting import page_anchors, page_text, page_title, save_document
from config.settings import RAW_DIR

# ── constants ──────────────────────────────────────────────────────────────────
DEFAULT_ROOT    = "https://deepwiki.com/kwaroran/RisuAI"
CRAWL_DELAY     = 1.2       # seconds between requests — be polite
REQUEST_TIMEOUT = 30
USER_AGENT      = "Mozilla/5.0 (compatible; local-rag-scraper/1.0)"

HEADERS = {
    "User-Agent": USER_AGENT,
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
        full = urljoin(base_url, href)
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

def crawl(root: str, out_dir: Path, dry_run: bool = False, max_pages: int = 0) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)

    visited:  set[str] = set()
    queue:    list[str] = [root]
    saved:    list[str] = []
    failed:   list[str] = []
    taken:    dict[str, str] = {}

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

            print(f"  Fetching: {url}")

            try:
                resp = client.get(url)
                resp.raise_for_status()
            except httpx.HTTPStatusError as e:
                print(f"    ✗ HTTP {e.response.status_code}")
                failed.append(url)
                time.sleep(CRAWL_DELAY)
                continue
            except Exception as e:
                print(f"    ✗ Error: {e}")
                failed.append(url)
                time.sleep(CRAWL_DELAY)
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
                time.sleep(CRAWL_DELAY)
                continue

            word_count = len(page["body"].split())
            print(f"    ✓ {page['title']!r} — {word_count} words")

            if not dry_run:
                path = save_page(page, out_dir, taken)
                saved.append(str(path))

            time.sleep(CRAWL_DELAY)

    print(f"\n{'─'*60}")
    print("Crawl complete.")
    print(f"  Pages visited : {len(visited)}")
    print(f"  Pages saved   : {len(saved)}")
    print(f"  Failed        : {len(failed)}")
    if failed:
        print("  Failed URLs:")
        for u in failed:
            print(f"    - {u}")


# ── entry point ────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    offline.needs_the_internet("The website collector")
    parser = argparse.ArgumentParser(description="DeepWiki scraper for local RAG ingestion")
    parser.add_argument(
        "--url",
        default=DEFAULT_ROOT,
        help=f"Root URL to crawl (default: {DEFAULT_ROOT})",
    )
    parser.add_argument(
        "--out",
        default=None,
        help="Output subdirectory under data/raw/ (default: derived from URL)",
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
    args = parser.parse_args()

    # derive output subdir from URL if not specified
    if args.out:
        out_dir = RAW_DIR / args.out
    else:
        parsed = urlparse(args.url)
        # e.g. /kwaroran/RisuAI -> kwaroran__RisuAI
        subdir = slugify(parsed.path)
        out_dir = RAW_DIR / subdir

    crawl(root=args.url, out_dir=out_dir, dry_run=args.dry_run, max_pages=args.max_pages)