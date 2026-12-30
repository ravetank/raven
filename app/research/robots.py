"""
app/research/robots.py
What a site allows, read from its robots.txt by the rules of RFC 9309: the
group with Proofcrow's name counts, or else the one for everybody, and in it the
longest rule that fits. Two newer lines count as well. Content-Signal and
Content-Usage say what a page may be used for, and a site that wants no AI
model to read its pages isn't collected.
"""

import re
from dataclasses import dataclass, field
from urllib.parse import quote, unquote, urlsplit

import httpx

NAME = "ProofcrowCollector"
AGENT = f"{NAME}/1.0 (reads pages for one person's own collection)"
LONGEST_FILE = 500 * 1024  # bytes. The rules ask to read at least this much


@dataclass
class Rules:
    """What holds for Proofcrow on one site."""
    lines: list[tuple[bool, str]] = field(default_factory=list)  # whether it allows, and what
    delay: float = 0.0                # seconds that the site wants between two pages
    signals: dict[str, bool] = field(default_factory=dict)  # such as ai-input: False
    keep: bool = True                 # whether pages may be kept to look something up in them
    reason: str = ""                  # why nothing may be read at all, where that isn't said by a rule
    is_there: bool = True             # whether the site answers

    def allow(self, url: str) -> bool:
        if self.reason:
            return False
        parts = urlsplit(url)
        path = _same_spelling((parts.path or "/") + (f"?{parts.query}" if parts.query else ""))
        if path == "/robots.txt":
            return True
        best, allowed = -1, True
        for allows, pattern in self.lines:
            if _fits(pattern, path) and (len(pattern) > best or len(pattern) == best and allows):
                best, allowed = len(pattern), allows
        return allowed

    @property
    def for_models(self) -> bool:
        """Whether an AI model may read the pages to answer from them, as far as the site says."""
        return self.signals.get("ai-input", True) and self.keep


NOTHING_SAID = Rules()


def read(text: str, name: str) -> Rules:
    """The rules of a robots.txt for a program of this name."""
    groups: list[tuple[set[str], Rules]] = []
    naming = False
    for line in text.lstrip("\ufeff").splitlines():
        key, colon, value = line.partition("#")[0].partition(":")
        key, value = key.strip().lower(), value.strip()
        if not colon:
            continue
        if key == "user-agent":
            if not naming:
                groups.append((set(), Rules()))
            naming = True
            groups[-1][0].add(value.lower())
            continue
        if key not in ("allow", "disallow", "crawl-delay", "content-signal", "content-usage"):
            continue  # such as Sitemap, which belongs to no group
        naming = False
        if not groups:
            continue
        rules = groups[-1][1]
        if key in ("allow", "disallow"):
            if value:
                rules.lines.append((key == "allow", _same_spelling(value)))
        elif key == "crawl-delay":
            if re.fullmatch(r"\d+(\.\d+)?", value):
                rules.delay = max(rules.delay, float(value))
        else:
            _take_signals(rules, value)
    mine = [rules for names, rules in groups if name.lower() in names]
    return _together(mine or [rules for names, rules in groups if "*" in names])


def _take_signals(rules: Rules, value: str) -> None:
    """Such as: search=yes, ai-input=no. One that begins with a path only holds there, and Proofcrow keeps to it everywhere."""
    for signal, said in re.findall(r"([\w-]+)\s*=\s*([\w-]+)", value.lower()):
        if said in ("yes", "y", "no", "n"):
            rules.signals[signal] = rules.signals.get(signal, True) and said[0] == "y"
        elif signal == "use" and said == "immediate":
            rules.keep = False


def _together(groups: list[Rules]) -> Rules:
    """Several groups for the same name count as one."""
    both = Rules()
    for rules in groups:
        both.lines += rules.lines
        both.delay = max(both.delay, rules.delay)
        both.keep = both.keep and rules.keep
        for signal, yes in rules.signals.items():
            both.signals[signal] = both.signals.get(signal, True) and yes
    return both


def _same_spelling(path: str) -> str:
    """%7Euser and ~user are the same place, and so are /ü and /%C3%BC. A slash or star written as a code stays one."""
    parts = re.split(r"(%2[Ff]|%2[Aa]|%24|%3[Ff])", path)
    return "".join(part.upper() if n % 2 else quote(unquote(part), safe="/*$?&=+,;:@!'()~-._") for n, part in enumerate(parts))


def _fits(pattern: str, path: str) -> bool:
    """Whether a path begins as a rule says. A star stands for anything, and a dollar at the end for the end."""
    ends = pattern.endswith("$")
    first, *others = (pattern[:-1] if ends else pattern).split("*")
    if not path.startswith(first):
        return False
    place = len(first)
    for number, part in enumerate(others):
        if ends and number == len(others) - 1:
            return path.endswith(part) and len(path) - len(part) >= place
        found = path.find(part, place)
        if found < 0:
            return False
        place = found + len(part)
    return not ends or place == len(path)


class Sites:
    """The rules of every site that a collector comes to, each read once."""

    def __init__(self, with_permission: bool = False) -> None:
        self._rules: dict[str, Rules] = {}
        self._permitted = with_permission  # the owner of the site has agreed, so its rules for strangers don't count

    def of(self, client: httpx.Client, url: str) -> Rules:
        parts = urlsplit(url)
        site = f"{parts.scheme}://{parts.netloc}"
        if self._permitted:
            return NOTHING_SAID
        if site not in self._rules:
            self._rules[site] = _ask_for(client, f"{site}/robots.txt")
        return self._rules[site]

    def refusal(self, client: httpx.Client, url: str) -> str:
        """Why a page isn't to be collected, or nothing."""
        rules = self.of(client, url)
        if rules.reason:
            return rules.reason
        if not rules.allow(url):
            return "the site's rules for programs don't allow it"
        return "" if rules.for_models else "the site doesn't want AI models to read its pages"


def _ask_for(client: httpx.Client, address: str) -> Rules:
    try:
        reply = client.get(address, headers={"User-Agent": AGENT}, follow_redirects=True)
    except httpx.HTTPError:
        return Rules(reason="the site can't be reached", is_there=False)
    if reply.is_success:
        return read(reply.content[:LONGEST_FILE].decode("utf-8", "replace"), NAME)
    if reply.status_code == 429 or reply.status_code >= 500:
        return Rules(reason="the site's rules for programs couldn't be read")
    return Rules()  # there is no file, so there are no rules
