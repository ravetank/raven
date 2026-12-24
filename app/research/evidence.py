"""
app/research/evidence.py
Finds what a set of documents speaks of and never explains: names that many of
them use while no title or heading is about them, links to pages that aren't
there, and parts missing from a series. It counts and compares, and asks no
model, so every finding can show where it comes from.
"""

import math
import re
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from urllib.parse import unquote, urlsplit

from app.collecting import joined
from app.research.page import same_page, tidy_address

MOST = 45          # findings that are handed on
MOST_WORDS = 20    # and single words beside them, which are a weaker sign
SAMPLES = 3        # places shown for each
LONGEST_NAME = 5   # words

SMALL = frozenset("""a about above across after again against all almost along already also although always am among an and another any
anyone anything are around as at away back be became because become been before behind being below between both but by came can cannot
could did do does doing don done down during each either else enough even ever every everyone everything few first for from get gets
getting give given go goes going got had has have having he her here him his how however i if in instead into is it its itself just keep
know last later least less let like little long look made make makes many may maybe me might mine more most much must my never new next
no nobody none nor not nothing now of off often old on once one only onto or other others our ours out over own per perhaps please put
quite rather really right said same say says see seen several she should since so some something sometimes soon still such take taken than
that the their them then there these they thing things think this those though through to together too took toward two under until up upon
us use used uses using usually very want was way we well were what when where whether which while who whom whose why will with within
without would yes yet you your yours three four five six seven eight nine ten der die das und oder nicht ein eine einer ist sind mit von
zu den dem des im auf für als auch wie bei nach aus wenn nur noch werden wird kann le la les un une des du de et ou est sont dans pour
par sur avec que qui ne pas plus ce cette ces il elle nous vous het een en van op te dat die niet met voor zijn aan om ook als bij door
naar uit dan maar er nog wel wordt worden page section chapter figure table note example please day days week weeks month months year years
january february march april may june july august september october november december monday tuesday wednesday thursday friday saturday
sunday today yesterday tomorrow time times hour hours minute minutes people person man woman mr mrs dear hello hi thanks thank ok""".split())
EVERYDAY = frozenset("""act able add age ago air anyway area arrive ask asked asks bad bag bar base be bed begin begins best better big bit
black blue board body book both bottom box boxes break bring brings build built burn buy call called calls car card care carry case cases
catch cause causes centre center change changed changes check cheap choose city clean clear close closed cold colour color come comes
common cost costs count country cover cross cut cuts dark date deal deep depends different difference difficult dirty done door double
draw drive drop dry early easier easy edge effect empty end ends entire evening exact example extra eye eyes face fact fall falls far fast
feel few fill filled final find finds fine finish fire first fit fits flat floor follow food foot force form found free fresh friend front
full game general glass gone good great green ground group grow grows guess half hand hands happen happens hard head hear heard heat heavy
help helps high hold holds hole home hot house idea important inside job keep keeps kept kind large late lay leave leaves left length
light line lines list live long lose lost lot loud low main matter matters mean means measure measured metal middle mind miss missing money
morning move moves name names near need needed needs new nice night noise normal note number numbers oil older open opened opens order
outside paid pair paper parts pass pay person photo pick piece pieces place places plain plan play point points possible press price
prices problem problems pull push put puts question questions quick quiet read ready real reason red remember rest result results right
room round rule rules run runs safe sale same sell sells send set sets seven shape share sharp short show shows side sides sign simple
single sit size slow slowly small soft sold sort sound space spend stand stands start started starts stay stays step stone stop store
straight strong stuff summer sun sure surface table talk tell tells test tests thick thin third thought tip top touch town tried true try
turn turned turns type types usual value version view wait walk wall want wanted wants warm wash watch water way ways wear weather weight
went wet wheel white whole wide wind window winter wish wood word words work worked works world worse worst worth write written wrong wrote
answer answers amount available bought child children class company create data default directory file files following function install
list method model models option options output path set support system user users value values command code line input information provide
provided provides require required requires include includes including multiple section specific supported using within process results
software""".split())
WORD = r"[^\W\d_][\w'’+#-]*|\d+[\w.+#-]*[^\W\d_][\w-]*"
LINK = re.compile(r"(?<!!)\[([^\]\n]{2,120})\]\(<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\)")
POINTER = re.compile(
    r"\b(?:see|refer to|described in|explained in|covered in|more (?:about|on)|details (?:in|on|about)|read)\s+"
    r"(?:the |our |my )?(?:(?:chapter|section|manual|guide|page|part|appendix|article|leaflet|document|sheet|video|episode|notes?)\s+"
    r"(?:on|about|of|for|called)\s+)(?:the |our |my )?[“\"']?([^\n.,;:!?()“”\"]{3,60})", re.I)
QUOTED = re.compile(
    r"\b(?:see|refer to|(?:described|explained|covered|told) in|details (?:in|on|about)|read)\s+(?:also\s+)?(?:(?:the|our|my)\s+(?:\w+\s+)?)?"
    r"[“\"]([^“”\"\n]{3,60})[”\"]", re.I)
MEASURE = re.compile(r"[\d.,x×/+-]+\s?[^\W\d_]{0,4}(\s?[/²³]\w*)?")
SERIES = re.compile(r"\b(part|chapter|episode|lesson|volume|step|teil|deel|partie|kapitel|hoofdstuk|chapitre)\s+(\d{1,2})\b", re.I)


@dataclass
class Doc:
    """One document, as far as this needs it."""
    name: str           # how it is shown
    title: str
    text: str
    url: str = ""
    date: str = ""
    headings: list[str] = field(default_factory=list)


@dataclass
class Lead:
    """Something that the documents speak of and don't explain."""
    topic: str
    reason: str                      # in plain words, such as "7 documents name it, and none has a heading about it"
    where: list[tuple[str, str]]     # a document and the words in it
    weight: float = 0.0
    kind: str = "name"               # link, pointer, series, sibling or name


def leads(docs: list[Doc]) -> list[Lead]:
    """The strongest first."""
    covered = _Covered(docs)
    found = [*_links(docs, covered), *_pointers(docs, covered), *_series(docs), *_names(docs, covered), *_words(docs, covered)]
    best: dict[str, Lead] = {}
    for lead in sorted(found, key=lambda each: -each.weight):
        key = _key(lead.topic)
        twin = next((other for other in best if other == key or f" {key} " in f" {other} " or f" {other} " in f" {key} "), None)
        if twin is None:
            best[key] = lead
        elif best[twin].reason != lead.reason:
            best[twin].weight += lead.weight / 2
    ordered = sorted(best.values(), key=lambda each: -each.weight)
    strong = [lead for lead in ordered if lead.kind != "word"][:MOST]
    return [*strong, *[lead for lead in ordered if lead.kind == "word"][:MOST_WORDS]]


def _key(topic: str) -> str:
    return " ".join(_stem(word) for word in re.findall(r"\w+", topic.casefold()) if word not in SMALL)


def _stem(word: str) -> str:
    return word[:-1] if len(word) > 3 and word.endswith("s") and not word.endswith("ss") else word


class _Covered:
    """What the titles, file names and headings are about."""

    def __init__(self, docs: list[Doc]) -> None:
        self.titles = [set(_key(f"{doc.title} {re.sub(r'[-_.]', ' ', doc.name)}").split()) for doc in docs]
        self.headings = [set(_key(heading).split()) for doc in docs for heading in doc.headings]

    def by_title(self, topic: str) -> bool:
        """Whether a document of its own is about it, and not only a part of another one."""
        words = set(_key(topic).split())
        return not words or any(words <= there for there in self.titles)

    def sibling(self, topic: str) -> bool:
        """Whether something of the same name with another number has a document of its own: Tern 3, but not Tern 2."""
        words = _key(topic).split()
        numbers = {word for word in words if word[0].isdigit()}
        rest = set(words) - numbers
        return bool(numbers and rest) and any(rest <= there and any(word[0].isdigit() for word in there) for there in self.titles)

    def __contains__(self, topic: str) -> bool:
        words = set(_key(topic).split())
        return not words or any(words <= there for there in (*self.titles, *self.headings))


# ── links and pointers ─────────────────────────────────────────────────────────

def _links(docs: list[Doc], covered: _Covered) -> Iterable[Lead]:
    """Pages of the same site that several documents link to, and that aren't there."""
    docs = [doc for doc in docs if tidy_address(doc.url)]
    there = {same_page(doc.url) for doc in docs}
    sites = {urlsplit(doc.url).netloc for doc in docs}
    words: dict[str, Counter[str]] = defaultdict(Counter)
    where: dict[str, dict[str, str]] = defaultdict(dict)
    for doc in docs:
        for said, address in LINK.findall(doc.text):
            if address.startswith(("#", "mailto:")):
                continue
            full = joined(doc.url, address).partition("#")[0]
            if not tidy_address(full) or urlsplit(full).netloc not in sites or same_page(full) in there or re.search(r"\.(png|jpe?g|gif|svg|zip|gz|css|js)$", full, re.I):
                continue
            words[same_page(full)][" ".join(said.split()).strip("`*_ ")] += 1
            where[same_page(full)].setdefault(doc.name, said)
    for page, said in words.items():
        path = unquote(urlsplit(f"https://{page}").path)
        parts = [part for part in re.split(r"[/_.-]+", re.sub(r"\.\w{2,5}$|/index\.\w+$", "", path)) if part and part != "index"]
        topic = next((text for text, _ in said.most_common() if _key(text) and not re.fullmatch(r"(next|previous|prev|here|this|link|more|index|home)", text, re.I)),
                     "") or " ".join(parts[-2:])
        if parts and not set(_key(topic).split()) & {_stem(part.casefold()) for part in parts}:
            topic = f"{topic} ({' '.join(parts[-2:])})"
        if topic and _key(topic):
            count = len(where[page])
            yield Lead(topic, f"{_documents(count)} to a page about it that isn't here".replace("documents", "documents link", 1)
                       .replace("document ", "document links ", 1), _some(where[page]), 3 + 2 * math.log(count), "link")


def _pointers(docs: list[Doc], covered: _Covered) -> Iterable[Lead]:
    """"See the chapter on X", where there is no chapter on X."""
    where: dict[str, dict[str, str]] = defaultdict(dict)
    names: dict[str, str] = {}
    for doc in docs:
        pointers = [(match, re.split(r"\b(?:for|if|when|before|which|that|and|to|in|at)\b", match[1])[0]) for match in POINTER.finditer(doc.text)]
        for match, topic in [*[(match, match[1]) for match in QUOTED.finditer(doc.text)], *pointers]:
            topic = " ".join(topic.split()).strip(" .,;:")
            if _key(topic) and topic not in covered:
                names.setdefault(_key(topic), topic)
                where[_key(topic)].setdefault(doc.name, _around(doc.text, match.start(), match.end()))
    for key, places in where.items():
        yield Lead(names[key], f"{_documents(len(places))} {'point' if len(places) > 1 else 'points'} to it, and it isn't here", _some(places),
                   3 + 2 * math.log(len(places)), "pointer")


def _series(docs: list[Doc]) -> Iterable[Lead]:
    """Part 1 and part 3, without a part 2."""
    numbers: dict[tuple[str, str], dict[int, str]] = defaultdict(dict)
    for doc in docs:
        if found := SERIES.search(doc.title):
            rest = _key(SERIES.sub("", doc.title))
            common = " ".join(rest.split()[:2])
            numbers[common, found[1].casefold()][int(found[2])] = doc.title
    for (_, kind), there in numbers.items():
        for number in range(1, max(there)):
            if number not in there and len(there) > 1:
                yield Lead(f"{kind} {number} of {SERIES.sub('', next(iter(there.values()))).strip(' :,-–')}",
                           f"the other parts are here, up to {max(there)}", [(title, title) for title in list(there.values())[:SAMPLES]], 4, "series")


# ── names ──────────────────────────────────────────────────────────────────────

def _names(docs: list[Doc], covered: _Covered) -> Iterable[Lead]:
    """Names and terms that several documents use while no heading is about them."""
    count: Counter[str] = Counter()
    spelled: dict[str, Counter[str]] = defaultdict(Counter)
    where: dict[str, dict[str, str]] = defaultdict(dict)
    marked: Counter[str] = Counter()
    for doc in docs:
        text = LINK.sub(r"\1", re.sub(r"```.*?```|https?://\S+|<!--.*?-->", " ", doc.text, flags=re.S))
        for name, start, end, is_marked in _terms(text):
            key = _key(name)
            if not key or len(key) < 3 or key.isdigit() or MEASURE.fullmatch(name):
                continue
            count[key] += 1
            spelled[key][name] += 1
            marked[key] += is_marked
            if doc.name not in where[key] and len(where[key]) < 200:
                where[key][doc.name] = _around(text, start, end)
    many = min(2, len(docs))
    total = len(docs)
    for key, times in count.items():
        documents = len(where[key])
        if times < 2 or documents < many and times < 4:
            continue
        name = spelled[key].most_common(1)[0][0]
        if covered.by_title(name) or name in covered and not (name[0].isupper() and any(c.isalpha() for c in name[1:])):
            continue
        reason, factor = "no heading is about it", 1.0
        if covered.sibling(name):
            reason, factor = "others of its name have a document of their own, but it has none", 2.0
        elif name in covered:
            reason, factor = "it only has a part in another document", 0.8
        share = documents / total
        common = 1.0 if share <= 0.6 or total < 6 else 0.5  # what everyone names is often only the subject itself
        weight = factor * common * math.log(1 + documents) * math.log(1 + times) * (1.6 if marked[key] else 1) * (1.25 if " " in key else 1)
        yield Lead(name, f"{_documents(documents)} {'name' if documents > 1 else 'names'} it, {times} times in all, and {reason}",
                   _some(where[key]), weight, "sibling" if factor > 1 else "name")


def _words(docs: list[Doc], covered: _Covered) -> Iterable[Lead]:
    """Single words that are no everyday ones, and that many documents use."""
    where: dict[str, dict[str, str]] = defaultdict(dict)
    count: Counter[str] = Counter()
    spelled: dict[str, Counter[str]] = defaultdict(Counter)
    for doc in docs:
        text = LINK.sub(r"\1", re.sub(r"```.*?```|`[^`\n]*`|https?://\S+|<!--.*?-->", " ", doc.text, flags=re.S))
        for match in re.finditer(r"(?<![\w-])[^\W\d_]{4,}(?![\w-])", text):
            word, key = match[0].casefold(), _root(match[0])
            if word in SMALL or word in EVERYDAY or key in EVERYDAY:
                continue
            count[key] += 1
            spelled[key][word] += 1
            if doc.name not in where[key]:
                where[key][doc.name] = _around(text, match.start(), match.end())
    titled = {_root(word) for title in covered.titles for word in title}
    for key, times in count.items():
        documents, name = len(where[key]), spelled[key].most_common(1)[0][0]
        if documents < max(3, len(docs) // 8) or name in covered or key in titled:
            continue
        yield Lead(name, f"{_documents(documents)} use the word, {times} times in all, and no heading is about it",
                   _some(where[key]), math.log(1 + documents) * math.log(1 + times), "word")


def _root(word: str) -> str:
    """Glaze, glazes and glazing as one."""
    word = word.casefold()
    for end in ("ing", "ed", "es", "s", "e"):
        if word.endswith(end) and len(word) - len(end) >= 4:
            return word[:-len(end)]
    return word


def _terms(text: str) -> Iterable[tuple[str, int, int, bool]]:
    """Names with capitals or digits, words in code or bold, and pairs of words that stand together."""
    for match in re.finditer(r"`([^`\n]{2,40})`|\*\*([^*\n]{3,60})\*\*|[“\"]([^”\"\n]{3,40})[”\"]", text):
        words = re.findall(WORD, match[1] or match[2] or match[3])
        if 0 < len(words) <= LONGEST_NAME:
            yield (match[1] or match[2] or match[3]).strip(" .,:;"), match.start(), match.end(), True
    for sentence in re.finditer(r"[^\n.!?|]+(?:[.!?](?=\S)[^\n.!?|]*)*", text):
        words = [(m[0], sentence.start() + m.start(), sentence.start() + m.end())
                 for m in re.finditer(r"[\w'’+#-]+(?:\.\d+)*", sentence[0])]
        run: list[tuple[str, int, int]] = []
        for word, start, end in [*words, ("", 0, 0)]:
            named = bool(word) and (word[0].isupper() or any(c.isdigit() for c in word)) and word.casefold() not in SMALL
            joined = bool(run) and named and text[run[-1][2]:start].strip(" ") == ""
            if named and (joined or not run):
                run.append((word, start, end))
                continue
            if run and not (len(run) == 1 and run[0][1] == words[0][1] and run[0][0].isalpha()) and any(w.isalpha() or "-" in w or w[0].isalpha() for w, _, _ in run):
                yield " ".join(w for w, _, _ in run[:LONGEST_NAME]), run[0][1], run[-1][2], False
            run = [(word, start, end)] if named else []
        low = [word.casefold() for word, _, _ in words]
        for n in range(len(words) - 1):
            if all(len(w) > 2 and w not in SMALL and w.isalpha() for w in low[n:n + 2]) and text[words[n][2]:words[n + 1][1]] == " " \
                    and not (words[n][0][0].isupper() and words[n + 1][0][0].isupper()):
                yield " ".join(low[n:n + 2]), words[n][1], words[n + 1][2], False


def _around(text: str, start: int, end: int, reach: int = 70) -> str:
    """The words with a little of what stands around them, on one line."""
    first, last = max(0, start - reach), min(len(text), end + reach)
    before, after = text[first:start].rpartition("\n")[2], text[end:last].partition("\n")[0]
    if first and " " in before and len(before) >= reach:
        before = before.partition(" ")[2]
    if last < len(text) and " " in after and len(after) >= reach:
        after = after.rpartition(" ")[0]
    return " ".join(f"{before}{text[start:end]}{after}".split())


def _some(places: dict[str, str]) -> list[tuple[str, str]]:
    return list(places.items())[:SAMPLES]


def _documents(count: int) -> str:
    return "1 document" if count == 1 else f"{count} documents"
