"""
app/research/search.py
The services that search the web, each with your own key, and a purse that
never pays more than the limit you set.

Proofcrow keeps the addresses that a search brings and the pages it reads itself.
The texts that a service sends along are only used to choose what to read, and
are thrown away after that.
"""

import threading
from collections.abc import Callable
from dataclasses import dataclass

import httpx

from app import offline
from app.errors import ProofcrowError
from app.outside import search_address
from app.research.page import as_date, site_of, tidy_address
from config import settings

TIMEOUT = 30
MOST_WORDS = 50       # one service takes 75 words, and long searches find less
MOST_LETTERS = 380


@dataclass
class Found:
    """One result of a search."""
    url: str
    title: str = ""
    text: str = ""  # from the service, so it isn't kept
    date: str = ""


@dataclass(frozen=True)
class Service:
    name: str
    title: str
    price: float  # dollars for a search, at the most, if you pay as you go
    results: int
    ask: Callable[[httpx.Client, str, int], tuple[list[Found], float | None]]
    needs_key: bool = True


# ── the services ───────────────────────────────────────────────────────────────

def _tavily(client: httpx.Client, words: str, count: int) -> tuple[list[Found], float | None]:
    reply = _sent(client.post(f"{search_address()}/search", headers={"Authorization": f"Bearer {settings.SEARCH_API_KEY}"}, json={
        "query": words, "max_results": count, "search_depth": "basic", "include_published_date": True, "include_usage": True,
        **({"exclude_domains": settings.RESEARCH_WITHOUT} if settings.RESEARCH_WITHOUT else {}),
    }))
    credits = (reply.get("usage") or {}).get("credits")
    return (
        [Found(each["url"], each.get("title") or "", each.get("content") or "", _day(each.get("published_date")))
         for each in reply["results"]],
        credits * SERVICES["tavily"].price if isinstance(credits, (int, float)) else None,
    )


def _exa(client: httpx.Client, words: str, count: int) -> tuple[list[Found], float | None]:
    reply = _sent(client.post(f"{search_address()}/search", headers={"x-api-key": settings.SEARCH_API_KEY}, json={
        "query": words, "numResults": count, "type": "auto",
        **({"excludeDomains": settings.RESEARCH_WITHOUT} if settings.RESEARCH_WITHOUT else {}),
    }))
    paid = (reply.get("costDollars") or {}).get("total")
    return (
        [Found(each["url"], each.get("title") or "", "", _day(each.get("publishedDate"))) for each in reply["results"]],
        float(paid) if isinstance(paid, (int, float)) else None,
    )


def _brave(client: httpx.Client, words: str, count: int) -> tuple[list[Found], float | None]:
    language = settings.RESEARCH_LANGUAGES.partition(",")[0].strip()[:2].lower() or "en"
    reply = _sent(client.get(f"{search_address()}/res/v1/web/search", params={
        "q": words, "count": count, "search_lang": language, "country": "ALL", "text_decorations": "false",
        "result_filter": "web,discussions",
    }, headers={"X-Subscription-Token": settings.SEARCH_API_KEY, "Accept": "application/json"}))
    results = [*((reply.get("web") or {}).get("results") or []), *((reply.get("discussions") or {}).get("results") or [])]
    return [Found(each["url"], each.get("title") or "", each.get("description") or "", _day(each.get("page_age")))
            for each in results], None


def _searxng(client: httpx.Client, words: str, count: int) -> tuple[list[Found], float | None]:
    language = settings.RESEARCH_LANGUAGES.partition(",")[0].strip() or "all"
    reply = _sent(client.get(f"{search_address()}/search", params={"q": words, "format": "json", "language": language}))
    if not reply["results"] and (silent := reply.get("unresponsive_engines")):
        names = ", ".join(str(each[0]) if isinstance(each, list) else str(each) for each in silent)
        raise ProofcrowError(f"Your SearXNG found nothing, because these engines turned it away: {names}. Try again later, or "
                         "switch on others in its settings.", 502, "search_engines_refuse")
    return [Found(each["url"], each.get("title") or "", each.get("content") or "", _day(each.get("publishedDate")))
            for each in reply["results"][:count]], None


SERVICES = {
    "tavily": Service("tavily", "Tavily", 0.008, 20, _tavily),
    "exa": Service("exa", "Exa", 0.007, 10, _exa),
    "brave": Service("brave", "Brave Search", 0.005, 20, _brave),
    "searxng": Service("searxng", "SearXNG", 0.0, 20, _searxng, needs_key=False),
}


def _day(said: object) -> str:
    if not said:
        return ""
    if day := as_date(said):
        return day
    from email.utils import parsedate_to_datetime

    try:
        return parsedate_to_datetime(str(said)).date().isoformat()
    except ValueError:
        return ""


def _sent(reply: httpx.Response) -> dict:
    if reply.is_error:
        raise _refused(reply)
    data = reply.json()
    if not isinstance(data, dict):
        raise ValueError("not an object")
    return data


def _refused(reply: httpx.Response) -> ProofcrowError:
    title, status = service().title, reply.status_code
    if status in (401, 403) and settings.SEARCH_SERVICE == "searxng":
        return ProofcrowError("Your SearXNG doesn't give its results to programs. Add json to the formats under search in its "
                          "settings.yml, and start it again.", 502, "search_no_json")
    if status in (401, 403):
        return ProofcrowError(f"{title} refused the key. Put the right one in the environment as PROOFCROW_SEARCH_KEY.", 502,
                          "search_key")
    if status in (402, 432, 433):
        return ProofcrowError(f"Your account at {title} has nothing left. Top it up there, or wait for the next month.", 502,
                          "search_used_up")
    if status == 429:
        return ProofcrowError(f"{title} is getting too many searches from you. Try again in a while.", 502, "search_too_many")
    return ProofcrowError(f"{title} couldn't search (HTTP {status}): {' '.join(reply.text.split())[:200]}", 502, "search_failed")


# ── searching ──────────────────────────────────────────────────────────────────

def service() -> Service | None:
    """The one in the settings, or None for no service at all."""
    if not settings.SEARCH_SERVICE:
        return None
    if settings.SEARCH_SERVICE not in SERVICES:
        raise ProofcrowError(f"Proofcrow knows no search service called '{settings.SEARCH_SERVICE}'. Set SEARCH_SERVICE in "
                         f"settings.toml to one of these: {', '.join(SERVICES)}, or \"\" for none.", 500, "search_unknown")
    chosen = SERVICES[settings.SEARCH_SERVICE]
    if chosen.needs_key and not settings.SEARCH_API_KEY:
        raise ProofcrowError(f"{chosen.title} needs your key. Put it in the environment as PROOFCROW_SEARCH_KEY.", 500, "search_key")
    if chosen.name == "searxng" and not settings.SEARCH_SERVER_URL:
        raise ProofcrowError("Say where your SearXNG runs: SEARCH_SERVER_URL in settings.toml.", 500, "search_unknown")
    return chosen


def price(chosen: Service | None = None) -> float:
    """Dollars for one search."""
    chosen = chosen or service()
    if not chosen:
        return 0.0
    return chosen.price if settings.SEARCH_PRICE is None else float(settings.SEARCH_PRICE)


class LimitReached(Exception):
    """The next step would cost more than the owner allows."""


class Purse:
    """What a piece of research has cost, and the limit that it can't pass."""

    def __init__(self, limit: float, spent: float = 0.0) -> None:
        self.limit, self.spent = limit, spent
        self._lock = threading.Lock()

    def take(self, most: float) -> None:
        """Set money aside before it is spent, so that searches at the same time can't pass the limit together."""
        with self._lock:
            if self.spent + most > self.limit + 1e-9:
                raise LimitReached
            self.spent += most

    def settle(self, taken: float, paid: float) -> None:
        with self._lock:
            self.spent += paid - taken

    def left(self) -> float:
        return max(0.0, self.limit - self.spent)


def search(words: str, purse: Purse) -> list[Found]:
    """What the service finds, best first. Costs at most what the purse has left."""
    chosen = service()
    if not chosen:
        return []
    words = " ".join(words.split()[:MOST_WORDS])[:MOST_LETTERS]
    most = price(chosen)
    purse.take(most)
    paid = 0.0
    try:
        with httpx.Client(timeout=TIMEOUT) as client:
            found, paid_there = chosen.ask(client, words, chosen.results)
        paid = most if paid_there is None else paid_there
    except (httpx.HTTPError, httpx.InvalidURL) as error:
        paid = 0.0 if isinstance(error, httpx.ConnectError) else most  # it may have counted
        raise offline.why(error) or ProofcrowError(
            f"{chosen.title} isn't answering, so Proofcrow can't search. Try again in a while.", 503, "search_down") from error
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        paid = most
        raise ProofcrowError(f"{chosen.title} sent a reply that Proofcrow can't read.", 502, "search_failed") from error
    finally:
        purse.settle(most, paid)
    return [each for each in found if tidy_address(each.url) and not left_out(each.url)]


def left_out(url: str, more: tuple[str, ...] = ()) -> bool:
    """Whether the owner doesn't want anything from this site."""
    site = site_of(url)
    return any(site == name or site.endswith(f".{name}")
               for name in (each.lower().removeprefix("www.") for each in (*settings.RESEARCH_WITHOUT, *more)))
