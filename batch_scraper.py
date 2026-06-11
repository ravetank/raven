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
import re
import sys
import time
from pathlib import Path
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup
from markdownify import markdownify

sys.path.insert(0, str(Path(__file__).resolve().parent))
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


def _extract_text(soup: BeautifulSoup, url: str) -> str:
    """Extract main content from a page as clean markdown."""
    article = (
        soup.find("article")
        or soup.find("main")
        or soup.find("div", class_=re.compile(r"content|message|resource", re.I))
        or soup.body
    )
    if not article:
        return ""
    for tag in article.find_all(["nav", "header", "footer", "aside", "script", "style"]):
        tag.decompose()
    raw = markdownify(str(article), heading_style="ATX", bullets="-")
    return re.sub(r"\n{3,}", "\n\n", raw).strip()


def _find_discussion_link(soup: BeautifulSoup, base_url: str) -> str | None:
    """
    Look for the discussion thread link on an OBS forum resource page.
    The forum typically has a 'Discussion' tab linking to /forum/threads/...
    """
    parsed = urlparse(base_url)
    forum_root = f"{parsed.scheme}://{parsed.netloc}"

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


def _scrape_page(client: httpx.Client, url: str, label: str) -> tuple[str, str]:
    """
    Fetch a single URL and return (title, markdown_body).
    Returns ("", "") on failure.
    """
    try:
        resp = client.get(url, headers=HEADERS, timeout=REQUEST_TIMEOUT,
                          follow_redirects=True)
        resp.raise_for_status()
    except Exception as e:
        print(f"    ✗ {label}: {e}")
        return "", ""

    soup  = BeautifulSoup(resp.text, "html.parser")
    h1    = soup.find("h1")
    title = h1.get_text(strip=True) if h1 else label
    body  = _extract_text(soup, url)

    if not body.strip():
        print(f"    ✗ {label}: no content extracted")
        return "", ""

    word_count = len(body.split())
    print(f"    ✓ {label}: {word_count} words")
    return title, body


def _scrape_discussion_thread(
    client: httpx.Client,
    url: str,
    max_pages: int = MAX_DISCUSSION_PAGES,
) -> str:
    """
    Scrape a paginated forum discussion thread.
    Returns combined markdown of all pages.
    """
    pages_text = []
    current    = url
    page_num   = 1

    while current and page_num <= max_pages:
        try:
            resp = client.get(current, headers=HEADERS, timeout=REQUEST_TIMEOUT,
                              follow_redirects=True)
            resp.raise_for_status()
        except Exception as e:
            print(f"      ✗ Discussion page {page_num}: {e}")
            break

        soup = BeautifulSoup(resp.text, "html.parser")
        body = _extract_text(soup, current)
        if body.strip():
            pages_text.append(f"<!-- page {page_num} -->\n{body}")

        # find next page link
        next_link = None
        for a in soup.find_all("a", href=True):
            text = a.get_text(strip=True).lower()
            if text in ("next", "next page", "›", "»") or re.match(r"^page \d+$", text):
                candidate = urljoin(current, a["href"])
                if candidate != current and "/forum/threads/" in candidate:
                    next_link = candidate
                    break

        word_count = len(body.split())
        print(f"      ✓ Discussion page {page_num}: {word_count} words")

        if not next_link or next_link == current:
            break
        current = next_link
        page_num += 1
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

    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("//") or line.startswith("<!--"):
            continue

        # plugin name header
        if line.startswith("#"):
            name = line.lstrip("#").strip()
            if name:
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

def scrape_plugin(
    client: httpx.Client,
    plugin: dict,
    out_dir: Path,
    dry_run: bool = False,
    resume: bool = False,
) -> int:
    """
    Scrape all content for one plugin. Returns number of files saved.
    """
    name  = plugin["name"]
    urls  = plugin["urls"]
    slug  = _slugify(name)
    saved = 0

    print(f"\n  [{name}]")

    # separate URL types
    resource_urls = []
    github_urls   = []
    other_urls    = []

    for url in urls:
        if "obsproject.com/forum/resources/" in url:
            resource_urls.append(url)
        elif "github.com/" in url:
            github_urls.append(url)
        elif "youtube.com" in url or "youtu.be" in url:
            print(f"    ⊘ Skipping YouTube: {url}")
        else:
            other_urls.append(url)

    all_content = []

    # ── OBS forum resource pages ───────────────────────────────────────────────
    for base_url in resource_urls:
        base_url = base_url.rstrip("/") + "/"

        # auto-generate sub-pages
        to_scrape = [("main", base_url)]
        for sub in RESOURCE_SUBPAGES:
            to_scrape.append((sub, base_url + sub))

        discussion_found = None

        for label, url in to_scrape:
            if resume and (out_dir / f"{slug}_{label}.md").exists():
                print(f"    ↷ {label}: already scraped, skipping")
                continue

            if dry_run:
                print(f"    → Would scrape [{label}]: {url}")
                saved += 1
                continue

            time.sleep(CRAWL_DELAY)
            title, body = _scrape_page(client, url, label)

            if not body:
                continue

            # try to find discussion link from the main resource page
            if label == "main" and not discussion_found:
                try:
                    resp = client.get(base_url, headers=HEADERS, timeout=REQUEST_TIMEOUT,
                                      follow_redirects=True)
                    disc_link = _find_discussion_link(
                        BeautifulSoup(resp.text, "html.parser"), base_url
                    )
                    if disc_link:
                        discussion_found = disc_link
                        print(f"    → Found discussion: {disc_link}")
                except Exception:
                    pass

            all_content.append({
                "label": label,
                "title": title,
                "body":  body,
                "url":   url,
            })
            saved += 1

        # ── discussion thread ──────────────────────────────────────────────────
        if discussion_found and not dry_run:
            disc_file = out_dir / f"{slug}_discussion.md"
            if resume and disc_file.exists():
                print(f"    ↷ discussion: already scraped, skipping")
            else:
                print(f"    Scraping discussion thread ...")
                disc_text = _scrape_discussion_thread(client, discussion_found)
                if disc_text.strip():
                    all_content.append({
                        "label": "discussion",
                        "title": f"{name} — Discussion",
                        "body":  disc_text,
                        "url":   discussion_found,
                    })
                    saved += 1

    # ── GitHub README ──────────────────────────────────────────────────────────
    for gh_url in github_urls:
        if dry_run:
            print(f"    → Would scrape [github]: {gh_url}")
            saved += 1
            continue
        if resume and (out_dir / f"{slug}_github.md").exists():
            print(f"    ↷ github: already scraped, skipping")
            continue
        time.sleep(CRAWL_DELAY)
        title, body = _scrape_page(client, gh_url, "github")
        if body:
            all_content.append({"label": "github", "title": title, "body": body, "url": gh_url})
            saved += 1

    # ── other URLs ─────────────────────────────────────────────────────────────
    for url in other_urls:
        label = _slugify(urlparse(url).netloc)
        if dry_run:
            print(f"    → Would scrape [{label}]: {url}")
            saved += 1
            continue
        time.sleep(CRAWL_DELAY)
        title, body = _scrape_page(client, url, label)
        if body:
            all_content.append({"label": label, "title": title, "body": body, "url": url})
            saved += 1

    # ── write files ────────────────────────────────────────────────────────────
    if not dry_run:
        for item in all_content:
            label    = item["label"]
            filename = out_dir / f"{slug}_{label}.md"
            content  = (
                f"# {item['title']}\n\n"
                f"<!-- plugin: {name} -->\n"
                f"<!-- source: {item['url']} -->\n"
                f"<!-- section: {label} -->\n\n"
                f"{item['body']}"
            )
            filename.write_text(content, encoding="utf-8")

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
        print(f"\nNext step:")
        print(f"  uv run python -m app.ingest --corpus obs_plugins")


if __name__ == "__main__":
    main()