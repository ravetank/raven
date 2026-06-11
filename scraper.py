"""
scraper.py
Crawls a DeepWiki site and saves each page as clean markdown to data/raw/.

Usage:
    uv run python scraper.py                        # scrape RisuAI (default)
    uv run python scraper.py --url https://deepwiki.com/some/other/repo
    uv run python scraper.py --dry-run              # list discovered URLs only
"""

import argparse
import json
import re
import time
from pathlib import Path
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup
from markdownify import markdownify

# ── project imports ────────────────────────────────────────────────────────────
import sys
sys.path.insert(0, str(Path(__file__).parent))
from config.settings import RAW_DIR

# ── constants ──────────────────────────────────────────────────────────────────
DEFAULT_ROOT    = "https://deepwiki.com/kwaroran/RisuAI"
CRAWL_DELAY     = 1.2       # seconds between requests — be polite
REQUEST_TIMEOUT = 30
USER_AGENT      = (
    "Mozilla/5.0 (compatible; local-rag-scraper/1.0; "
    "+https://github.com/local-rag)"
)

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
    """
    Pull the main article content from a DeepWiki page.
    Returns a dict with title, markdown body, and metadata.
    """
    # DeepWiki renders content in <article> or a main content div
    article = (
        soup.find("article")
        or soup.find("main")
        or soup.find("div", {"id": "content"})
        or soup.find("div", class_=re.compile(r"content|markdown|prose", re.I))
        or soup.body
    )

    if not article:
        return {}

    # grab title — prefer <h1> inside article, fall back to <title>
    h1 = article.find("h1")
    if h1:
        title = h1.get_text(strip=True)
    else:
        title_tag = soup.find("title")
        title = title_tag.get_text(strip=True) if title_tag else urlparse(url).path

    # remove nav/header/footer/sidebar noise from the article clone
    for tag in article.find_all(["nav", "header", "footer", "aside", "script", "style"]):
        tag.decompose()

    # convert to markdown
    raw_md = markdownify(str(article), heading_style="ATX", bullets="-")

    # clean up excessive blank lines
    body = re.sub(r"\n{3,}", "\n\n", raw_md).strip()

    return {
        "title": title,
        "url": url,
        "body": body,
    }


def discover_links(soup: BeautifulSoup, base_url: str, root: str) -> list[str]:
    """
    Find all internal links on the page that are under the same root prefix.
    """
    found = []
    parsed_root = urlparse(root)
    root_prefix = f"{parsed_root.scheme}://{parsed_root.netloc}{parsed_root.path}"

    for a in soup.find_all("a", href=True):
        href = a["href"].split("#")[0].split("?")[0]  # strip fragments + params
        if not href:
            continue
        full = urljoin(base_url, href)
        if full.startswith(root_prefix) and full != base_url:
            found.append(full)

    return list(set(found))


def save_page(page: dict, out_dir: Path) -> Path:
    """Save page content as markdown + sidecar JSON metadata."""
    slug = slugify(urlparse(page["url"]).path)
    md_path   = out_dir / f"{slug}.md"
    meta_path = out_dir / f"{slug}.meta.json"

    md_content = f"# {page['title']}\n\n<!-- source: {page['url']} -->\n\n{page['body']}"
    md_path.write_text(md_content, encoding="utf-8")

    meta = {
        "title":  page["title"],
        "url":    page["url"],
        "slug":   slug,
        "file":   str(md_path),
    }
    meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")

    return md_path


# ── main crawl loop ────────────────────────────────────────────────────────────

def crawl(root: str, out_dir: Path, dry_run: bool = False, max_pages: int = 0) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)

    visited:  set[str] = set()
    queue:    list[str] = [root]
    saved:    list[str] = []
    failed:   list[str] = []

    print(f"Starting crawl: {root}")
    print(f"Output dir:     {out_dir}")
    if max_pages:
        print(f"Max pages:      {max_pages}")
    if dry_run:
        print("DRY RUN — no files will be written\n")

    with httpx.Client(headers=HEADERS, timeout=REQUEST_TIMEOUT, follow_redirects=True) as client:
        while queue:
            url = queue.pop(0)
            if url in visited:
                continue
            visited.add(url)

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

            soup = BeautifulSoup(resp.text, "html.parser")

            # discover new links before extracting content
            new_links = discover_links(soup, url, root)
            for link in new_links:
                if link not in visited and link not in queue:
                    queue.append(link)

            page = extract_content(soup, url)
            if not page or not page.get("body"):
                print(f"    ✗ No content extracted")
                failed.append(url)
                time.sleep(CRAWL_DELAY)
                continue

            word_count = len(page["body"].split())
            print(f"    ✓ {page['title']!r} — {word_count} words")

            if not dry_run:
                path = save_page(page, out_dir)
                saved.append(str(path))

            time.sleep(CRAWL_DELAY)

    print(f"\n{'─'*60}")
    print(f"Crawl complete.")
    print(f"  Pages visited : {len(visited)}")
    print(f"  Pages saved   : {len(saved)}")
    print(f"  Failed        : {len(failed)}")
    if failed:
        print("  Failed URLs:")
        for u in failed:
            print(f"    - {u}")


# ── entry point ────────────────────────────────────────────────────────────────

if __name__ == "__main__":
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