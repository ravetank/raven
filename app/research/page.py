"""
app/research/page.py
What a page says about itself: its title and text, when it was written, whose
site it is on, and where it links to.
"""

import json
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from bs4 import BeautifulSoup

from app.collecting import find_content, joined, page_anchors, page_text, page_title

# What advertisers and newsletters hang on an address. The page is the same without
TRACKING = re.compile(r"(utm_|mc_|ga_|pk_|vero_)\w+|gclid|fbclid|msclkid|dclid|igshid|yclid|ref_src|_hsenc|_hsmi|srsltid", re.I)
VIDEO = re.compile(r"(^|\.)(youtube\.com|youtu\.be|vimeo\.com|twitch\.tv|dailymotion\.com)$")
DATE = re.compile(r"\b((?:19|20)\d\d)-(\d\d)-(\d\d)")
PUBLISHED = ("article:published_time", "datepublished", "date", "dc.date", "dc.date.issued", "publish-date", "parsely-pub-date")
CHANGED = ("article:modified_time", "og:updated_time", "datemodified", "last-modified", "dcterms.modified")


@dataclass
class Page:
    """A page that was read."""
    url: str
    title: str
    text: str
    kind: str = "page"          # or "pdf" or "video"
    site: str = ""
    language: str = ""
    published: str = ""         # 2026-03-14
    changed: str = ""
    anchors: dict[str, str] = field(default_factory=dict)
    links: list[tuple[str, str]] = field(default_factory=list)  # address and words
    data: bytes = b""           # of a PDF
    asked: str = ""             # the address that led here, if it is another one

    @property
    def words(self) -> int:
        return len(self.text.split())


def tidy_address(url: str) -> str:
    """The same address in one spelling, so that a page isn't read twice. Empty if it isn't a web address."""
    try:
        parts = urlsplit(url.strip())
        host, port = (parts.hostname or "").rstrip(".").lower(), parts.port
    except ValueError:
        return ""
    if parts.scheme.lower() not in ("http", "https") or not host or parts.username or parts.password:
        return ""
    host = f"[{host}]" if ":" in host else host
    if port and port != {"http": 80, "https": 443}[parts.scheme.lower()]:
        host = f"{host}:{port}"
    pairs = parse_qsl(parts.query, keep_blank_values=True)
    kept = [(key, value) for key, value in pairs if not TRACKING.fullmatch(key)]
    query = parts.query if len(kept) == len(pairs) else urlencode(kept)
    return urlunsplit((parts.scheme.lower(), host, parts.path or "/", query, ""))


def same_page(url: str) -> str:
    """What two addresses of one page have in common: with or without www, https and a slash at the end."""
    parts = urlsplit(tidy_address(url))
    return f"{site_of(url)}{parts.path.rstrip('/')}{'?' + parts.query if parts.query else ''}"


def site_of(url: str) -> str:
    """The site of an address, without www. Empty when it is no address."""
    try:
        host = (urlsplit(url).hostname or "").lower()
    except ValueError:
        return ""
    return re.sub(r"^(www\d?|m|amp)\.(?=.+\.)", "", host)


def from_html(data: bytes, url: str, charset: str | None = None) -> Page:
    soup = BeautifulSoup(data, "html.parser", from_encoding=charset)
    about = _about(soup)
    published, changed = _dates(soup, about)
    links = list(_links(soup, url))
    title, anchors = page_title(soup, fallback=site_of(url)), page_anchors(soup)
    page = Page(
        url, title, page_text(soup), site=about.get("og:site_name") or site_of(url),
        language=str((soup.html or {}).get("lang") or "")[:2].lower(), published=published, changed=changed,
        anchors=anchors, links=links,
    )
    if VIDEO.search(site_of(url)) or about.get("og:type", "").startswith("video"):
        page.kind = "video"
        page.title = about.get("og:title") or title
        page.text = about.get("og:description") or about.get("description") or page.text
    return page


def asks_to_sign_in(data: bytes) -> bool:
    return bool(BeautifulSoup(data, "html.parser").find("input", {"type": "password"}))


def _about(soup: BeautifulSoup) -> dict[str, str]:
    """The details in the head of a page. The first of a name counts."""
    found: dict[str, str] = {}
    for tag in soup.find_all("meta"):
        name = tag.get("property") or tag.get("name") or tag.get("itemprop")
        if name and (value := " ".join(str(tag.get("content") or "").split())):
            found.setdefault(str(name).lower(), value)
    return found


def wishes(soup_or_data: bytes) -> dict[str, str]:
    """What a page asks of programs, in its own head."""
    about = _about(BeautifulSoup(soup_or_data, "html.parser"))
    return {name: about[name] for name in ("robots", "tdm-reservation") if name in about}


def as_date(said: object) -> str:
    """The day in a machine's date, or nothing if there is none, or none that can be."""
    if not (found := DATE.search(str(said))):
        return ""
    try:
        day = date(*map(int, found.groups()))
    except ValueError:
        return ""
    return day.isoformat() if day <= date.today() else ""


def _dates(soup: BeautifulSoup, about: dict[str, str]) -> tuple[str, str]:
    published = [about.get(name) for name in PUBLISHED]
    changed = [about.get(name) for name in CHANGED]
    for script in soup.find_all("script", {"type": "application/ld+json"}):
        try:
            for item in _objects(json.loads(script.get_text())):
                published.append(item.get("datePublished"))
                changed.append(item.get("dateModified"))
        except (ValueError, RecursionError):
            continue
    for part in find_content(soup)[:1]:  # a page without details in its head often dates its text
        published += [time.get("datetime") for time in part.find_all("time", datetime=True)[:1]]
    first = next((day for day in map(as_date, published) if day), "")
    last = next((day for day in map(as_date, changed) if day), "")
    return first, last if last != first else ""


def _objects(data: object) -> Iterator[dict]:
    if isinstance(data, dict):
        yield data
        yield from _objects(list(data.values()))
    elif isinstance(data, list):
        for item in data:
            if isinstance(item, (dict, list)):
                yield from _objects(item)


def _links(soup: BeautifulSoup, url: str) -> Iterator[tuple[str, str]]:
    seen = {same_page(url)}
    for part in find_content(soup):
        for link in part.find_all("a", href=True):
            if link.find_parent(["nav", "header", "footer", "aside"]):
                continue
            there = tidy_address(joined(url, link["href"]))
            words = " ".join(link.get_text(" ").split())[:200]
            if there and words and same_page(there) not in seen:
                seen.add(same_page(there))
                yield there, words
