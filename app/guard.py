"""
app/guard.py
Keeps a document from doing more than being read.

Someone else may have written what is in a collection, and a model can take a
sentence in it for an instruction. Proofcrow can't stop a model from believing
things, but it can see to it that this leads nowhere:

- What a document says is marked as quoted, with a mark that nobody can know
  beforehand, and signs that chat models use inside are taken apart. So a
  document can't pretend to be the user, or another document.
- An answer never makes an app load anything. Pictures become links, page
  elements become text, and an address only becomes a link when it stands
  exactly like that in the documents or in the conversation. A model that is
  talked into adding what it knows to an address gives you text, not a link.
"""

import hashlib
import hmac
import html
import re
import secrets
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from urllib.parse import urlsplit

_SECRET = secrets.token_bytes(32)

# ── what the model reads ───────────────────────────────────────────────────────

# What separates the turns of a chat for one model or another. A server may read them as such.
_TURNS = re.compile(
    r"<(?=\|[^\s|<>][^|<>\n]{0,40}\|>)"                                    # <|im_start|>, <|eot_id|>, <|channel|>
    r"|<(?=/?(?:start_of_turn|end_of_turn|bos|eos|s|turn\||\|turn|tool_call|tool_response|function_calls)>)"
    r"|<(?=</?SYS>>)|<(?=｜[^<>\n]{1,40}｜>)"
    r"|\[(?=/?(?:INST|SYSTEM_PROMPT|AVAILABLE_TOOLS|TOOL_RESULTS|TOOL_CALLS|TOOL_CONTENT)\])", re.IGNORECASE,
)
_APART = {"<": "‹", "[": "⟦"}
_TOGETHER = re.compile(
    r"‹(?=\||/?(?:start_of_turn|end_of_turn|bos|eos|s|turn\||tool_call|tool_response|function_calls)>|</?SYS>>|｜)"
    r"|⟦(?=/?(?:INST|SYSTEM_PROMPT|AVAILABLE_TOOLS|TOOL_RESULTS|TOOL_CALLS|TOOL_CONTENT)\])", re.IGNORECASE,
)


KEPT = "\n\t\u200c\u200d"  # the last two shape letters in some scripts, and pictures of people
UNSEEN = ("Cc", "Cf", "Co", "Cn")


def quoted(text: str) -> str:
    """Text from a document, without what can't be seen, and with the signs of a chat taken apart."""
    seen = "".join(c for c in text if c in KEPT or not (unicodedata.category(c) in UNSEEN or "\U000e0100" <= c <= "\U000e01ef"))
    return _TURNS.sub(lambda sign: _APART[sign[0]], seen)


def one_line(text: object) -> str:
    return " ".join(quoted(str(text)).split())


def mark_for(question: str) -> str:
    """
    What stands around everything quoted for this question. The same question
    gets the same one, so that the server needn't read it all again.
    """
    return hmac.new(_SECRET, question.encode(), hashlib.sha256).hexdigest()[:8]


# ── what the reader sees ───────────────────────────────────────────────────────

URL = re.compile(r"(?:https?:)?//[^\s<>\"'`\\^{}|\[\]]+|(?<![\w.@/-])www\.[^\s<>\"'`\\^{}|\[\]]+", re.IGNORECASE)
_LOADS = re.compile(
    r"<(?=/?(?:a|img|image|picture|source|video|audio|track|iframe|frame|frameset|embed|object|param|applet|link|style|"
    r"script|noscript|template|svg|math|base|meta|form|input|button|body|html|head|marquee|portal|canvas)\b"
    r"|(?!https?:)[a-z][\w+.-]{1,31}:[^\s<>]*>"                                # an address of another kind, such as file:
    r"|(?!https?:)[a-z][\w:-]*(?:\s|/)[^<>]*=|!--|!\[CDATA|\?xml)", re.IGNORECASE,
)
_URL_BEGUN = re.compile(r"//|www\.|(?:h|ht|htt|https?|https?:|w|ww|www|/|!)$", re.IGNORECASE)
LONGEST_WORDS, LONGEST_ADDRESS = 400, 2000  # letters of a link. What goes on for longer isn't one
_NAMED = re.compile(r"(?P<name>\[[^\[\]\n]+\]):(?P<rest>\s*(?:$|<?(?P<to>(?:https?:|//|www\.)[^\s<>]*)))", re.IGNORECASE)
_FENCE = re.compile(r"^[ \t]*(?P<sign>`{3,}|~{3,})[ \t]*(?P<language>[\w+-]*)[^\n]*(?:\n|$)", re.MULTILINE)
DRAWN = {"html", "htm", "xhtml", "svg", "xml", "mermaid"}  # code that some apps show at work, straight away
WITH_IT = {"css", "js", "javascript"}                      # and what they put into it
# Where pages take their building blocks from. An address here can still hold a question, so that isn't let through.
WELL_KNOWN = ("cdn.jsdelivr.net", "unpkg.com", "cdnjs.cloudflare.com", "esm.sh", "www.w3.org", "fonts.googleapis.com",
              "fonts.gstatic.com", "schema.org", "example.com", "example.org", "example.net", "localhost", "127.0.0.1")


@dataclass
class _Link:
    start: int        # where it begins, with the "!" of a picture
    end: int
    words: str
    to: str | None    # None when it names a line elsewhere, as in [words][1]
    picture: bool


def _pairs(text: str) -> dict[int, int]:
    """Where each bracket is closed, on its own line. One look at every letter, so that no text can keep Proofcrow busy."""
    found: dict[int, int] = {}
    open_: dict[str, list[int]] = {"[": [], "(": []}
    for sign in re.finditer(r"[\[\]()\n]", text):
        if sign[0] in open_:
            open_[sign[0]].append(sign.start())
        elif sign[0] == "\n":
            open_ = {"[": [], "(": []}
        elif waiting := open_["[" if sign[0] == "]" else "("]:
            found[waiting.pop()] = sign.start()
    return found


def _links(text: str) -> tuple[list[_Link], int]:
    """The links in a text, and where one begins that may not be finished yet. That is the text's end if none does."""
    pairs, made, place, end = _pairs(text), [], 0, len(text)
    last_line = text.rfind("\n") + 1
    while (start := text.find("[", place)) >= 0:
        place = start + 1
        from_ = start - (start > 0 and text[start - 1] == "!")
        close = pairs.get(start)
        if close is None:
            if start >= last_line and end - start <= LONGEST_WORDS:
                return made, from_
            continue
        if close + 1 == end:
            return made, from_
        after = close + 1
        if close - start > LONGEST_WORDS or text[after] not in "([":
            continue
        closes = pairs.get(after)
        if closes is None:
            if after >= last_line and end - after <= LONGEST_ADDRESS:
                return made, from_
            continue
        if closes - after <= LONGEST_ADDRESS:
            to = text[after + 1:closes] if text[after] == "(" else None
            made.append(_Link(from_, closes + 1, text[start + 1:close], to, from_ < start))
            place = closes + 1
    return made, end


def _unfinished(text: str) -> int:
    """Where something begins that may still become a link, an element, an address or code."""
    links, cut = _links(text)
    element = text.rfind("<")
    if element >= 0 and len(text) - element <= LONGEST_WORDS and not re.search(r"[>\n]", text[element:]):
        cut = min(cut, element)
    word = max(text.rfind(sign) for sign in " \n\t<>\"'`") + 1
    if len(text) - word <= LONGEST_ADDRESS and _URL_BEGUN.search(text, word):
        cut = min(cut, word)
    cut = min(cut, len(text.rstrip("`")))
    # Not in the middle of a link that is finished already
    return next((link.end for link in links if link.start < cut < link.end), cut)


def addresses(texts: Iterable[str]) -> set[str]:
    """Every address in these texts, in the form in which they are compared."""
    return {_plain(found[0]) for text in texts for found in URL.finditer(text)}


def _plain(url: str) -> str:
    url = html.unescape(url).strip().rstrip(".,;:!?)*_~").partition("#")[0]
    url = re.sub(r"^(?:https?:)?//", "", url, flags=re.IGNORECASE)
    host, slash, path = url.partition("/")
    return host.lower().removeprefix("www.") + (slash + path if path else "")


class Guard:
    """Reads an answer as it arrives, and lets through what does nothing by itself."""

    def __init__(self, known: set[str], by_the_user: set[str] = frozenset(), any_link: bool = False) -> None:
        self._any_link = any_link
        self._drawn = False   # whether a block of code that apps show at work has come by
        self._known = known | by_the_user
        self._hosts = {address.partition("/")[0] for address in by_the_user} | {host.removeprefix("www.") for host in WELL_KNOWN}
        self._held = ""
        self._fence = ""      # what closes the block of code that is open
        self._language = ""
        self._line = ""       # what has been shown of the last line, to know whether code is open in it

    def add(self, piece: str) -> str:
        """Take in a piece, and give back what of the answer can be shown now."""
        self._held += piece
        # Whether a line begins or ends a block of code is only clear at its end
        cut = len(self._held)
        last = self._held.rfind("\n") + 1
        if re.match(r"[ \t]*(?:`|~|$)", self._held[last:]) and not self._line:
            cut = last
        else:
            cut = _unfinished(self._held)
        ready, self._held = self._held[:cut], self._held[cut:]
        return self._pass(ready)

    def rest(self) -> str:
        """What is left when nothing more comes. Code that was never closed is, so that it doesn't swallow what follows."""
        ready, self._held = self._held, ""
        shown = self._pass(ready)
        if self._fence:
            shown += ("\n" if self._line else "") + self._fence
            self._fence = ""
        return shown

    def _pass(self, text: str) -> str:
        shown = []
        for line in text.splitlines(keepends=True):
            shown.append(self._pass_line(line))
            self._line = "" if line.endswith("\n") else self._line + line
        return "".join(shown)

    def _pass_line(self, line: str) -> str:
        line = _TOGETHER.sub(lambda sign: "<" if sign[0] == "‹" else "[", line)
        fence = _FENCE.match(line) if not self._line else None
        if self._fence:
            if fence and fence["sign"].startswith(self._fence) and not line.strip().strip("`~"):
                self._fence = ""
                return line
            self._drawn = self._drawn or self._language in DRAWN or (not self._language and bool(_LOADS.search(line)))
            checked = self._drawn and self._language in {*DRAWN, *WITH_IT, ""} and not self._any_link
            return self._code(line) if checked else line
        if fence:
            self._fence, self._language = fence["sign"], fence["language"].lower()
            return line
        made, inside = [], self._line.count("`") % 2 == 1
        for part in re.split(r"(`+)", line):
            if part.startswith("`"):
                inside = not inside if len(part) % 2 else inside
                made.append(part)
            else:
                made.append(part if inside else self._words(part))
        return "".join(made)

    def _is_known(self, url: str) -> bool:
        try:
            proper = urlsplit(html.unescape(url.strip())).scheme.lower() in ("http", "https", "")
        except ValueError:
            return False
        return proper and (self._any_link or _plain(url) in self._known)

    def _words(self, text: str, inside: int = 0) -> str:
        """Text outside code. `inside` counts the links it is in."""
        made, done = [], 0
        for link in _links(text)[0]:
            made.append(self._loose(text[done:link.start]))
            done = link.end
            words = self._words(link.words, inside + 1) if inside < 3 else self._loose(link.words)
            if link.to is None:
                made.append(words if link.picture else text[link.start:link.end])
                continue
            to = re.match(r"\s*<?([^\s<>]*)", link.to)[1]
            if self._is_known(to) and URL.match(to):
                made.append(f"[{words or to}]({f'<{to}>' if re.search(r'[()]', to) else to})")
            else:
                made.append(words)
        made.append(self._loose(text[done:]))
        return "".join(made)

    def _loose(self, text: str) -> str:
        # What is left of "](" and "]:" belongs to a link that goes on over the next line, or to the address
        # that a link elsewhere takes. With a space in it, it is only text.
        text = _LOADS.sub("&lt;", text.replace("![", "[").replace("](", "] ("))
        text = _NAMED.sub(lambda line: line[0] if self._is_known(line["to"] or "") else f"{line['name']} :{line['rest']}", text)
        return URL.sub(self._address, text)

    def _address(self, found: re.Match) -> str:
        url = found[0]
        if url.startswith("//") or self._is_known(url):
            return url
        ends = len(url.rstrip(".,;:!?)*_~"))
        return f"`{url[:ends]}`{url[ends:]}"

    def _code(self, line: str) -> str:
        """Code that an app may show at work, where a picture's address could carry something away."""
        def check(found: re.Match) -> str:
            url = found[0]
            try:
                place = urlsplit(url if "//" in url else f"//{url}")
                host = (place.hostname or "").removeprefix("www.")
                if self._is_known(url) or (host in self._hosts and not place.query and "@" not in place.netloc):
                    return url
            except ValueError:
                pass
            return re.sub(r"^(?:https?:)?//|^www\.", lambda start: "hxxps://" if "/" in start[0] else "www[.]", url, flags=re.IGNORECASE)

        return URL.sub(check, line)
