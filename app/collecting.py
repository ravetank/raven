"""
app/collecting.py
What the collectors share: finding the real content of a web page, saving a
document with its details, and reading lists that people wrote or exported.
"""

import json
import re
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit

from bs4 import BeautifulSoup, Tag
from markdownify import markdownify

from config import settings

PERMALINK = re.compile(r"[\s¶§#🔗⚓\ue000-\uf8ff\ufe0f\u200b]*")  # among them signs from icon fonts
NOT_CONTENT = ["nav", "header", "footer", "aside", "script", "style"]


def find_content(soup: BeautifulSoup) -> list[Tag]:
    """
    The parts of a page that hold its text. A forum page has one <article> for
    every post, so all of them count, but not the ones inside another.
    """
    articles = [a for a in soup.find_all("article") if not a.find_parent("article")]
    if articles:
        return articles
    part = (
        soup.find("main")
        or soup.find("div", {"id": "content"})
        or soup.find("div", class_=re.compile(r"content|markdown|prose|message|resource", re.IGNORECASE))
        or soup.body
    )
    return [part] if part else []


def drop_permalinks(soup: BeautifulSoup) -> None:
    """
    Take out the little signs behind headings that link to the heading itself,
    and give a heading without an anchor the one that its sign links to.
    """
    for link in soup.find_all("a", href=re.compile("^#")):
        if PERMALINK.fullmatch(link.get_text()) and not link.find("img"):
            heading = link.find_parent(re.compile("^h[1-6]$"))
            if heading and not heading.get("id"):
                heading["id"] = link.get("id") or unquote(link["href"][1:])
            link.extract()


def page_title(soup: BeautifulSoup, fallback: str) -> str:
    """The heading of the content, or else of the page."""
    drop_permalinks(soup)
    for part in [*find_content(soup), soup]:
        if (heading := part.find("h1")) and heading.get_text(strip=True):
            return heading.get_text(" ", strip=True)
    title = soup.find("title")
    return (title.get_text(strip=True) if title else "") or fallback


def page_text(soup: BeautifulSoup) -> str:
    """The text of a page as Markdown, without menus and scripts. This empties the soup of those."""
    drop_permalinks(soup)
    parts = find_content(soup)
    for part in parts:
        for tag in part.find_all(NOT_CONTENT):
            tag.decompose()
    texts = [markdownify(str(part), heading_style="ATX", bullets="-").strip() for part in parts]
    return re.sub(r"\n{3,}", "\n\n", "\n\n---\n\n".join(text for text in texts if text))


def page_anchors(soup: BeautifulSoup) -> dict[str, str]:
    """The headings of a page that a link can go to, each with its anchor. Call this before page_text."""
    drop_permalinks(soup)
    anchors: dict[str, str] = {}
    for part in find_content(soup):
        for heading in part.find_all(re.compile("^h[1-6]$")):
            around = heading.find_parent(["section", "article", "div"], id=True)
            inside = heading.find(id=True) or heading.find("a", attrs={"name": True})
            first_there = around is not None and around.find(re.compile("^h[1-6]$")) is heading
            anchor = heading.get("id") or (inside and (inside.get("id") or inside.get("name"))) or (
                around["id"] if first_there else None)
            words = " ".join(markdownify(str(heading), heading_style="ATX").strip(" #\n").split())
            if anchor and words:
                anchors.setdefault(words, str(anchor))
    return anchors


def joined(page: str, link: object) -> str:
    """Where a link on a page leads. Empty when its writer got the address wrong."""
    try:
        there = urljoin(page, str(link))
        urlsplit(there)
        return there
    except ValueError:
        return ""


def folder_for(given: str | None, otherwise: str) -> Path:
    """
    Where a collector puts what it finds. A name, or data/raw/NAME, is a folder
    in Proofcrow's own data, wherever that is. Any other path is taken as it is.
    """
    path = Path(given or otherwise)
    if not path.is_absolute() and path.parts[:2] == ("data", "raw"):
        return settings.RAW_DIR.joinpath(*path.parts[2:])
    return settings.RAW_DIR / path if len(path.parts) == 1 and not (given or "").startswith(".") else path


def next_step(folder: Path) -> str:
    """What to do with a folder that was collected, if anything is in it."""
    there = folder.parent == settings.RAW_DIR and any(folder.rglob("*.md"))
    return f"\nNext, make it searchable: proofcrow ingest --corpus {folder.name}" if there else ""


def write_whole(path: Path, text: str) -> None:
    """Write a file so that it is either all there or not there, even if Proofcrow is stopped halfway."""
    unfinished = path.with_name(f"{path.name}.part")
    unfinished.write_text(text, encoding="utf-8")
    unfinished.replace(path)


def save_document(path: Path, text: str, **details) -> None:
    """
    Save a document and, beside it, the title and link that answers will cite.
    The details go first, so an interruption can't leave a document without them.
    """
    details = {name: value for name, value in details.items() if value is not None}
    write_whole(path.with_name(f"{path.stem}.meta.json"), json.dumps(details, indent=2, ensure_ascii=False))
    write_whole(path, text)


def read_text(path: Path) -> str:
    """
    Read a text file in whatever encoding it was saved. Windows PowerShell
    writes UTF-16 when output is sent to a file, and older editors use the
    Windows encoding.
    """
    data = path.read_bytes()
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")
