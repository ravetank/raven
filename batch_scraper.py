"""
batch_scraper.py
Batch scraper for OBS plugin forum resources.
Reads a simple text/markdown file of plugin names + base resource URLs,
auto-generates sub-pages (/updates /reviews /history), finds and follows
the discussion thread link, and saves everything into one flat corpus dir.

Input file format (one plugin per entry):
    # Plugin Name
    https://obsproject.com/forum/resources/plugin-name.1234/

    # Another Plugin
    https://obsproject.com/forum/resources/another.5678/

GitHub URLs on their own line are also handled (scrapes the rendered README).
Lines starting with # are plugin names. Lines starting with * or - are URLs.
Bare URLs are also accepted.

Usage:
    uv run python batch_scraper.py --input obs_plugins.txt --out data/raw/obs_plugins
    uv run python batch_scraper.py --input obs_plugins.txt --out data/raw/obs_plugins --dry-run
    uv run python batch_scraper.py --input obs_plugins.txt --out data/raw/obs_plugins --resume
"""

import argparse
import copy
import re
import sys
import time
from pathlib import Path
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

sys.path.insert(0, str(Path(__file__).resolve().parent))
from app.collecting import page_text, page_title, read_text, save_document
from config.settings import RAW_DIR

# ── constants ──────────────────────────────────────────────────────────────────
CRAWL_DELAY      = 1.5    # seconds between requests — be polite to OBS forum
REQUEST_TIMEOUT  = 30
MAX_DISCUSSION_PAGES = 30  # cap per discussion thread
USER_AGENT = (
    "Mozilla/5.0 (compatible; local-rag-batch-scraper/1.0)"
)
HEADERS = {
    "User-Agent": USER_AGENT,
    "Accept": "text/html,application/xhtml+xml",
    "Accept-Language": "en-US,en;q=0.9",
}

# OBS forum resource sub-pages to always fetch
RESOURCE_SUBPAGES = ["updates", "reviews", "history"]


# ── helpers ────────────────────────────────────────────────────────────────────

def _slugify(text: str) -> str:
    text = re.sub(r"[^\w\-]", "_", str(text))
    return re.sub(r"_+", "_", text).strip("_").lower()


def _find_discussion_link(soup: BeautifulSoup, base_url: str) -> str | None:
    """
    Look for the discussion thread link on an OBS forum resource page.
    The forum typically has a 'Discussion' tab linking to /forum/threads/...
    """
    for a in soup.find_all("a", href=True):
        href = a["href"]
        text = a.get_text(strip=True).lower()
        full = urljoin(base_url, href)
        if "/forum/threads/" in full and ("discussion" in text or "thread" in text):
            return full

    # fallback: any link to /forum/threads/ on the page
    for a in soup.find_all("a", href=True):
        full = urljoin(base_url, a["href"])
        if "/forum/threads/" in full:
            return full

    return None


def _fetch(client: httpx.Client, url: str, label: str) -> BeautifulSoup | None:
    try:
        resp = client.get(url, headers=HEADERS, timeout=REQUEST_TIMEOUT, follow_redirects=True)
        resp.raise_for_status()
    except httpx.HTTPError as e:
        print(f"    ✗ {label}: {e}")
        return None
    return BeautifulSoup(resp.text, "html.parser")


def _next_page(soup: BeautifulSoup, current: str) -> str | None:
    for a in soup.find_all("a", href=True):
        named_next = a.get_text(strip=True).lower() in ("next", "next page", "›", "»")
        if named_next or "next" in (a.get("rel") or []):
            candidate = urljoin(current, a["href"])
            if "/forum/threads/" in candidate:
                return candidate
    return None


def _scrape_discussion_thread(
    client: httpx.Client,
    url: str,
    max_pages: int = MAX_DISCUSSION_PAGES,
) -> str:
    """
    Scrape a paginated forum discussion thread.
    Returns combined markdown of all pages.
    """
    pages_text: list[str] = []
    seen: set[str] = set()
    current: str | None = url

    while current and current not in seen:
        if len(seen) >= max_pages:
            print(f"      ! Stopped after {max_pages} pages, but the discussion goes on")
            break
        seen.add(current)
        soup = _fetch(client, current, f"discussion page {len(seen)}")
        if soup is None:
            break
        following = _next_page(soup, current)  # before page_text removes the menus
        body = page_text(soup)
        if body:
            pages_text.append(f"<!-- page {len(seen)} -->\n{body}")
        print(f"      ✓ Discussion page {len(seen)}: {len(body.split())} words")
        current = following
        time.sleep(CRAWL_DELAY)

    return "\n\n---\n\n".join(pages_text)


# ── input file parser ──────────────────────────────────────────────────────────

def _parse_input_file(path: Path) -> list[dict]:
    """
    Parse the input file into a list of plugin dicts:
    [{"name": str, "urls": [str, ...]}]
    Handles # Plugin Name headers and * [url] or bare URL lines.
    """
    plugins  = []
    current  = None
    url_re   = re.compile(r"https?://\S+")

    for line in read_text(path).splitlines():
        line = line.strip()
        if not line or line.startswith("//") or line.startswith("<!--"):
            continue

        # plugin name header
        if line.startswith("#"):
            name = line.lstrip("#").strip()
            if name:
                # A plugin that is listed twice is still one plugin
                current = next((p for p in plugins if _slugify(p["name"]) == _slugify(name)), None)
                if current is None:
                    current = {"name": name, "urls": []}
                    plugins.append(current)
            continue

        # extract URLs from the line
        urls = url_re.findall(line)
        for url in urls:
            url = url.rstrip("])")  # strip markdown link trailing chars
            if current is None:
                current = {"name": "unnamed", "urls": []}
                plugins.append(current)
            current["urls"].append(url)

    # deduplicate URLs per plugin
    for p in plugins:
        seen = set()
        deduped = []
        for u in p["urls"]:
            if u not in seen:
                seen.add(u)
                deduped.append(u)
        p["urls"] = deduped

    return [p for p in plugins if p["urls"]]


# ── main plugin scraper ────────────────────────────────────────────────────────

def _labels(urls: list[str]) -> dict[str, str]:
    """
    A short name for each link, used in the file name. A second link of the
    same kind gets its own path in the name, so that no file replaces another.
    """
    labels: dict[str, str] = {}
    for url in urls:
        place = urlparse(url)
        if "obsproject.com/forum/resources/" in url:
            label = ""
        elif place.netloc.removeprefix("www.") == "github.com":
            label = "github"
        else:
            label = _slugify(place.netloc)
        if label in labels.values():
            label = "_".join(filter(None, (label, _slugify(f"{place.path}_{place.query}"))))
        while label in labels.values():
            label += "_2"
        labels[url] = label
    return labels


def scrape_plugin(
    client: httpx.Client,
    plugin: dict,
    out_dir: Path,
    dry_run: bool = False,
    resume: bool = False,
) -> int:
    """
    Scrape all content for one plugin. Returns number of files saved.
    Each file is saved as soon as it is read, so that --resume can carry on.
    """
    name  = plugin["name"]
    slug  = _slugify(name)
    saved = 0

    def file_for(label: str) -> Path:
        return out_dir / f"{slug}_{label}.md"

    def save(label: str, title: str, body: str, url: str) -> None:
        nonlocal saved
        text = f"# {title}\n\n<!-- plugin: {name} -->\n<!-- source: {url} -->\n<!-- section: {label} -->\n\n{body}"
        save_document(file_for(label), text, title=title, url=url, source_type="plugin", plugin=name, section=label)
        saved += 1

    def scrape(label: str, url: str) -> BeautifulSoup | None:
        """Save one page, and return it as it was."""
        time.sleep(CRAWL_DELAY)
        soup = _fetch(client, url, label)
        if soup is None:
            return None
        title = page_title(soup, fallback=f"{name}: {label}")
        body = page_text(copy.copy(soup))
        if body:
            print(f"    ✓ {label}: {len(body.split())} words")
            save(label, title, body, url)
        else:
            print(f"    ✗ {label}: no content extracted")
        return soup

    print(f"\n  [{name}]")
    urls = []
    for url in plugin["urls"]:
        if "youtube.com" in url or "youtu.be" in url:
            print(f"    ⊘ Skipping YouTube: {url}")
        else:
            urls.append(url)

    for url, kind in _labels(urls).items():
        forum = "obsproject.com/forum/resources/" in url
        base_url = url.rstrip("/") + "/"
        prefix = f"{kind}_" if forum and kind else ""
        pages = [(f"{prefix}main", base_url)] + [(f"{prefix}{sub}", base_url + sub) for sub in RESOURCE_SUBPAGES] \
            if forum else [(kind, url)]

        if dry_run:
            for label, page_url in pages:
                print(f"    → Would scrape [{label}]: {page_url}")
            saved += len(pages)
            continue

        main_page = None
        for label, page_url in pages:
            if resume and file_for(label).exists():
                print(f"    ↷ {label}: already scraped, skipping")
                continue
            soup = scrape(label, page_url)
            if label == f"{prefix}main":
                main_page = soup

        # ── discussion thread ──────────────────────────────────────────────────
        label = f"{prefix}discussion"
        if not forum or (resume and file_for(label).exists()):
            continue
        main_page = main_page or _fetch(client, base_url, f"{prefix}main")
        link = _find_discussion_link(main_page, base_url) if main_page else None
        if link:
            print(f"    Scraping discussion thread: {link}")
            text = _scrape_discussion_thread(client, link)
            if text:
                save(label, f"{name}: discussion", text, link)

    return saved


# ── entry point ────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="Batch OBS plugin scraper")
    parser.add_argument("--input",   required=True, help="Input file with plugin URLs")
    parser.add_argument("--out",     default=None,  help="Output dir (default: data/raw/obs_plugins)")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--resume",  action="store_true",
                        help="Skip plugins that already have output files")
    args = parser.parse_args()

    input_path = Path(args.input)
    if not input_path.exists():
        print(f"ERROR: Input file not found: {input_path}")
        sys.exit(1)

    out_dir = Path(args.out) if args.out else RAW_DIR / "obs_plugins"
    out_dir.mkdir(parents=True, exist_ok=True)

    plugins = _parse_input_file(input_path)
    print(f"Found {len(plugins)} plugins in {input_path.name}")
    print(f"Output: {out_dir}")
    if args.dry_run:
        print("DRY RUN — no files will be written\n")

    total = 0
    with httpx.Client(timeout=REQUEST_TIMEOUT, follow_redirects=True) as client:
        for i, plugin in enumerate(plugins, 1):
            print(f"\n[{i}/{len(plugins)}]", end="")
            total += scrape_plugin(
                client, plugin, out_dir,
                dry_run=args.dry_run,
                resume=args.resume,
            )

    print(f"\n{'─'*60}")
    print(f"Done. Total files saved: {total}")
    if not args.dry_run:
        print("\nNext step:")
        print(f"  uv run python -m app.ingest --corpus {out_dir.name}")


if __name__ == "__main__":
    main()