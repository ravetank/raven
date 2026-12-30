"""
app/research/web.py
Reads pages on the web the way a guest should. Proofcrow gives its real name, does
what a site's robots file says, waits between two pages of a site, and never
tries to get round a refusal: a page that it may not read is listed with its
address, so that you can open it yourself.

It only goes to places on the internet. A page can't send it to a program on
this computer or to a router, whatever address it links to.
"""

import socket
import threading
import time
from collections import defaultdict
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit
from urllib.request import getproxies

import httpcore
import httpx

from app import offline
from app.collecting import joined
from app.outside import is_outside_host
from app.research import robots
from app.research.page import Page, asks_to_sign_in, from_html, site_of, tidy_address, wishes
from config import settings

NAME = "ProofcrowCollector"
AT_ONCE = 8          # sites. A single site is always read one page at a time
MOST_LEAPS = 5       # times a page may send Proofcrow on
LONGEST_PAGE = 15 * 1024 * 1024
LONGEST_PDF = 100 * 1024 * 1024
PATIENCE = 60        # seconds that Proofcrow waits when a site asks it to
FEW_WORDS = 20
PDF_PAGES = 12       # read to tell what a PDF is about
REFUSALS_IN_A_ROW = 3
PDFIUM = threading.Lock()  # it reads one document at a time
CHECKS = (
    "just a moment", "attention required", "access denied", "are you a robot", "are you human", "verify you are human",
    "checking your browser", "pardon our interruption", "one more step", "ddos-guard", "security check", "human verification",
    "please wait", "bot verification", "robot check",
)


@dataclass
class Refusal:
    """A page that wasn't read, and why. The code is a fixed name for programs."""
    url: str
    why: str
    code: str


class _Closed(Exception):
    """A place that isn't on the internet."""


@dataclass
class _Site:
    """What Proofcrow knows of one site during a run."""
    turn: threading.Lock = field(default_factory=threading.Lock)
    rules: robots.Rules | None = None
    next_visit: float = 0.0
    refusals: int = 0
    closed: Refusal | None = None  # Proofcrow asks this site nothing more


class _OnlyOutside(httpcore.SyncBackend):
    """Looks a name up once, and only connects if it leads to the internet."""

    def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
        last = None
        for *_, address in _addresses(host, port):
            try:
                return super().connect_tcp(address[0], port, timeout, local_address, socket_options)
            except httpcore.ConnectError as error:
                last = error
        raise last or httpcore.ConnectError(f"{host} has no address")


def _addresses(host: str, port: int) -> list[tuple]:
    try:
        found = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except offline.Blocked:
        raise
    except (OSError, UnicodeError) as error:
        raise httpcore.ConnectError(str(error)) from error
    if any(not is_outside_host(address[0]) for *_, address in found):
        raise _Closed(host)
    return found


def _transport() -> httpx.HTTPTransport | None:
    """None where everything goes through a proxy, which then does the looking up."""
    if any(name in getproxies() for name in ("http", "https", "all")):
        return None
    transport = httpx.HTTPTransport()
    transport._pool = httpcore.ConnectionPool(ssl_context=httpx.create_ssl_context(), network_backend=_OnlyOutside())
    return transport


class Reader:
    """Reads pages for one run, and remembers what the sites said."""

    def __init__(self, wait: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.monotonic) -> None:
        contact = f"; {settings.RESEARCH_CONTACT}" if settings.RESEARCH_CONTACT else ""
        self._client = httpx.Client(
            transport=_transport(), timeout=httpx.Timeout(settings.RESEARCH_TIMEOUT), follow_redirects=False,
            headers={
                "User-Agent": f"{NAME}/1.0 (reads pages for one person's own collection{contact})",
                "Accept": "text/html,application/xhtml+xml,application/pdf;q=0.9,text/plain;q=0.8,text/markdown;q=0.8",
                "Accept-Language": f"{settings.RESEARCH_LANGUAGES},*;q=0.5",
            },
        )
        self._wait, self._clock = wait, clock
        self._sites: dict[str, _Site] = defaultdict(_Site)
        self._opening = threading.Lock()
        self._stopped = threading.Event()

    def __enter__(self) -> "Reader":
        return self

    def __exit__(self, *_) -> None:
        self.stop()
        self._client.close()

    def stop(self) -> None:
        self._stopped.set()

    def read_all(self, urls: Iterable[str]) -> Iterator[Page | Refusal]:
        """Read pages at the same time where they are on different sites, and give each as soon as it is there."""
        by_site: dict[str, list[str]] = defaultdict(list)
        for url in urls:
            by_site[_host(url)].append(url)
        with ThreadPoolExecutor(AT_ONCE) as pool:
            under_way = {pool.submit(self.read, urls[0]): urls[1:] for urls in by_site.values()}
            try:
                while under_way:
                    done = next(as_completed(under_way))
                    rest = under_way.pop(done)
                    if rest and not self._stopped.is_set():
                        under_way[pool.submit(self.read, rest[0])] = rest[1:]
                    yield done.result()
            finally:
                self.stop()
                for waiting in under_way:
                    waiting.cancel()
                self._stopped.clear()

    def read(self, url: str) -> Page | Refusal:
        """A page, or why it can't be read."""
        there = tidy_address(url)
        if not there:
            return Refusal(url, "This isn't the address of a web page.", "no-address")
        try:
            for _ in range(MOST_LEAPS + 1):
                result = self._visit(there)
                if isinstance(result, Page):
                    result.asked = url
                    return result
                if isinstance(result, Refusal):
                    return Refusal(url, result.why, result.code)
                if _sign_in(result) and not _sign_in(there):
                    return Refusal(url, "The page asks you to sign in.", "sign-in")
                there = result
            return Refusal(url, "The page keeps sending Proofcrow somewhere else.", "goes-round")
        except _Closed:
            return Refusal(url, "The address leads to a computer on your own network, and Proofcrow only collects from the "
                                "internet.", "not-outside")
        except httpx.TimeoutException:
            return Refusal(url, "The site didn't answer in time.", "too-slow")
        except (httpx.HTTPError, httpx.InvalidURL, httpcore.ConnectError) as error:
            if reason := offline.why(error):
                raise reason from error
            return Refusal(url, "The site couldn't be reached.", "not-reached")

    # ── one visit ─────────────────────────────────────────────────────────

    def _visit(self, url: str) -> Page | Refusal | str:
        """A page, a refusal, or the address that the site sends Proofcrow on to."""
        host = urlsplit(url).hostname or ""
        if not is_outside_host(host):
            raise _Closed(host)
        with self._opening:
            site = self._sites[_host(url)]
        with site.turn:
            if site.closed:
                return site.closed
            if site.rules is None:
                site.rules = self._rules(url)
            if refusal := _not_allowed(site.rules, url):
                return refusal
            if site.rules.delay > PATIENCE:
                return Refusal(url, f"The site wants {site.rules.delay:.0f} seconds between two pages, which takes too "
                                    "long.", "too-slow")
            result = self._ask(url, site)
            if isinstance(result, Refusal) and result.code in ("sign-in", "forbidden"):
                site.refusals += 1
                if site.refusals >= REFUSALS_IN_A_ROW:
                    site.closed = result
            elif isinstance(result, Refusal) and result.code in ("check", "too-many", "payment"):
                site.closed = result
            elif isinstance(result, Page):
                site.refusals = 0
            return result

    def _hold(self, site: _Site) -> None:
        """Wait until the site may be asked again."""
        if (left := site.next_visit - self._clock()) > 0:
            self._wait(left)

    def _rules(self, url: str) -> robots.Rules:
        parts = urlsplit(url)
        there = f"{parts.scheme}://{parts.netloc}/robots.txt"
        try:
            for _ in range(MOST_LEAPS + 1):
                if not is_outside_host(urlsplit(there).hostname or ""):
                    break
                with self._client.stream("GET", there) as reply:
                    if reply.has_redirect_location and (onward := tidy_address(joined(there, reply.headers["location"]))):
                        there = onward
                        continue
                    if reply.is_success:
                        data, _ = _bytes(reply, robots.LONGEST_FILE)
                        return robots.read(data.decode("utf-8", "replace"), NAME)
                    if reply.status_code == 429 or reply.status_code >= 500:
                        break
                    return robots.Rules()  # there is no file, so there are no rules
        except httpx.HTTPError as error:
            if reason := offline.why(error):
                raise reason from error
        return robots.Rules(reason="The site's rules for programs can't be read right now, so Proofcrow leaves it alone.")

    def _ask(self, url: str, site: _Site, again: bool = True) -> Page | Refusal | str:
        self._hold(site)
        if self._stopped.is_set():
            return Refusal(url, "Stopped before this page was read.", "stopped")
        try:
            with self._client.stream("GET", url) as reply:
                result = _judge(url, reply)
        finally:
            site.next_visit = self._clock() + max(settings.RESEARCH_DELAY, site.rules.delay if site.rules else 0)
        if isinstance(result, float):  # the site says when Proofcrow may come back
            if again and result <= PATIENCE:
                site.next_visit = max(site.next_visit, self._clock() + result)
                return self._ask(url, site, again=False)
            return Refusal(url, "The site has had too many visitors, and asks Proofcrow to come back later.", "too-many")
        return result


# ── what a site answers ────────────────────────────────────────────────────────

def _host(url: str) -> str:
    return urlsplit(tidy_address(url)).netloc


def _not_allowed(rules: robots.Rules, url: str) -> Refusal | None:
    if rules.reason:
        return Refusal(url, rules.reason, "rules-unread")
    if not rules.allow(url):
        return Refusal(url, "The site's rules for programs don't allow this page.", "rules")
    if not rules.for_models:
        return Refusal(url, "The site doesn't want its pages to be read by AI models.", "no-models")
    return None


def _judge(url: str, reply: httpx.Response) -> Page | Refusal | str | float:
    """What a reply comes to: a page, a refusal, another address, or seconds to wait."""
    status, kind = reply.status_code, reply.headers.get("content-type", "").partition(";")[0].strip().lower()
    if reply.has_redirect_location:
        return tidy_address(joined(url, reply.headers["location"])) or Refusal(
            url, "The page sends Proofcrow to something that isn't a web page.", "no-address")
    if "challenge" in reply.headers.get("cf-mitigated", ""):
        return _check(url)
    if status in (429, 503) and (seconds := _seconds(reply.headers.get("retry-after"))) is not None:
        return seconds
    if not reply.is_success:
        if status in (403, 503) and kind == "text/html" and _is_check(_bytes(reply, LONGEST_PAGE)[0], url):
            return _check(url)
        why, code = {
            401: ("The page asks you to sign in.", "sign-in"),
            402: ("The site wants to be paid for every page that a program reads.", "payment"),
            403: ("The site doesn't let Proofcrow read this page.", "forbidden"),
            404: ("The page is gone.", "gone"), 410: ("The page is gone.", "gone"),
            429: ("The site has had too many visitors, and asks Proofcrow to come back later.", "too-many"),
            451: ("The page may not be shown for legal reasons.", "legal"),
        }.get(status, (f"The site has a problem (HTTP {status}).", "site-problem"))
        return Refusal(url, why, code)
    if refusal := _reserved(url, reply.headers.get("tdm-reservation", ""), reply.headers.get("x-robots-tag", ""),
                            reply.headers.get("content-usage", "")):
        return refusal
    if kind == "application/pdf":
        data, whole = _bytes(reply, LONGEST_PDF)
        return _pdf(url, data) if whole else _too_large(url)
    if kind not in ("text/html", "application/xhtml+xml", "text/plain", "text/markdown", ""):
        return Refusal(url, f"This is a file that Proofcrow can't read ({kind}).", "no-page")
    data, whole = _bytes(reply, LONGEST_PAGE)
    if not whole:
        return _too_large(url)
    if kind.startswith("text/") and kind != "text/html":
        text = data.decode(reply.charset_encoding or "utf-8", "replace").strip()
        first = next((line.strip("# ").strip() for line in text.splitlines() if line.strip("# ")), "")
        return Page(url, first[:200] or site_of(url), text, site=site_of(url)) if text else _empty(url)
    asked = wishes(data)
    if refusal := _reserved(url, asked.get("tdm-reservation", ""), asked.get("robots", ""), ""):
        return refusal
    page = from_html(data, url, reply.charset_encoding)
    if page.kind == "video" and page.text.strip():
        return page
    if page.words < 150 and _is_check(data, url):
        return _check(url)
    if page.words < 100 and asks_to_sign_in(data):
        return Refusal(url, "The page asks you to sign in.", "sign-in")
    return page if page.words >= FEW_WORDS else _empty(url)


def _reserved(url: str, tdm: str, robots_tag: str, usage: str) -> Refusal | None:
    """What a page asks in its own head. The robots file speaks for the whole site."""
    if tdm.strip() == "1":
        return Refusal(url, "The site reserves its pages against being collected by programs.", "reserved")
    signals = robots.read(f"User-agent: *\nContent-Usage: {usage}", NAME)
    if "noai" in robots_tag.lower().replace(" ", "").split(",") or not signals.for_models:
        return Refusal(url, "The page doesn't want to be read by AI models.", "no-models")
    return None


def _check(url: str) -> Refusal:
    return Refusal(url, "The site wants proof that a person is there.", "check")


def _empty(url: str) -> Refusal:
    return Refusal(url, "The page shows its text only in a browser.", "browser-only")


def _too_large(url: str) -> Refusal:
    return Refusal(url, "The file is too large.", "too-large")


def _is_check(data: bytes, url: str) -> bool:
    title = from_html(data, url).title.lower()
    return any(words in title for words in CHECKS)


def _sign_in(url: str) -> bool:
    parts = [part for part in urlsplit(url).path.lower().replace(".", "/").split("/") if part]
    return bool({"login", "signin", "sign-in", "log-in", "sso", "authorize", "wp-login", "accounts"} & set(parts))


def _bytes(reply: httpx.Response, most: int) -> tuple[bytes, bool]:
    """The content, and whether that is all of it. What is unpacked counts, so a small file can't become a huge one."""
    data = bytearray()
    for piece in reply.iter_bytes():
        data += piece
        if len(data) > most:
            return bytes(data[:most]), False
    return bytes(data), True


def _seconds(said: str | None) -> float | None:
    """Retry-After, as seconds or as a moment."""
    if not said:
        return None
    if said.strip().isdigit():
        return float(said)
    try:
        moment = parsedate_to_datetime(said)
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return max(0.0, (moment - datetime.now(timezone.utc)).total_seconds())


def _pdf(url: str, data: bytes) -> Page | Refusal:
    import pypdfium2

    try:
        with PDFIUM, pypdfium2.PdfDocument(data) as document:
            texts = [document[number].get_textpage().get_text_bounded() for number in range(min(len(document), PDF_PAGES))]
            details = document.get_metadata_dict()
    except pypdfium2.PdfiumError:
        return Refusal(url, "The PDF is damaged or locked.", "no-page")
    text = "\n\n".join(texts).replace("\r\n", "\n").strip()
    named = " ".join(details.get("Title", "").split())
    first = next((line.strip() for line in text.splitlines() if len(line.split()) > 1), "")
    made = details.get("CreationDate", "")[2:10]
    published = f"{made[:4]}-{made[4:6]}-{made[6:]}" if made.isdigit() and len(made) == 8 else ""
    return Page(url, (named or first or urlsplit(url).path.rsplit("/", 1)[-1])[:200], text, kind="pdf", site=site_of(url),
                published=published, data=data)
