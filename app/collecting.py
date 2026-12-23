"""
app/collecting.py
What the collectors share: finding the real content of a web page, saving a
document with its details, and reading lists that people wrote or exported.
"""

import json
import re
from pathlib import Path

from bs4 import BeautifulSoup, Tag
from markdownify import markdownify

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


def page_title(soup: BeautifulSoup, fallback: str) -> str:
    """The heading of the content, or else of the page."""
    for part in [*find_content(soup), soup]:
        if (heading := part.find("h1")) and heading.get_text(strip=True):
            return heading.get_text(" ", strip=True)
    title = soup.find("title")
    return (title.get_text(strip=True) if title else "") or fallback


def page_text(soup: BeautifulSoup) -> str:
    """The text of a page as Markdown, without menus and scripts. This empties the soup of those."""
    parts = find_content(soup)
    for part in parts:
        for tag in part.find_all(NOT_CONTENT):
            tag.decompose()
    texts = [markdownify(str(part), heading_style="ATX", bullets="-").strip() for part in parts]
    return re.sub(r"\n{3,}", "\n\n", "\n\n---\n\n".join(text for text in texts if text))


def save_document(path: Path, text: str, **details) -> None:
    """
    Save a document and, beside it, the title and link that answers will cite.
    The details go first, so an interruption can't leave a document without them.
    """
    details = {name: value for name, value in details.items() if value is not None}
    path.with_name(f"{path.stem}.meta.json").write_text(
        json.dumps(details, indent=2, ensure_ascii=False), encoding="utf-8",
    )
    path.write_text(text, encoding="utf-8")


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
