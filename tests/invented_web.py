"""An invented corner of the web about an invented synthesizer, a search service that knows it, and a model that sorts it."""

import json
import re

from tests.websites import Web, page

PAGES = {  # address: title, text, what it is about, its version, kind
    "http://halden.example.com/news": ("Tern system release notes", "The Tern 3 runs version 3.4 since May 2026. Each track of the sequencer has its own length now. "
                                       "The power supply has to give 45 watts at 20 volts.", "this", "3.4", "maker"),
    "http://patterns.example.org/lengths": ("Ten patterns with tracks of different lengths", "All of these were made on the Tern 3 with version 3.4. Since then each track has its "
                                            "own length, so patterns drift apart in a good way. Nobody here explains the pulse setting behind it.", "this", "3.4", "guide"),
    "http://forum.example.net/whistle": ("Shimmer whistle at 96 kHz, and what helps", "My Tern 3 on 3.4 whistles at 96 kHz. A supply of 45 W cured the restarts. "
                                         "Wavetables of your own are another story.", "this", "3.4", "forum"),
    "http://halden.example.com/manual": ("Tern 3 owner's manual", "First edition of 2023, for the Tern 3 with version 1.0. It holds 24 notes at once.", "this", "1.0", "manual"),
    "http://blog.example.org/pads": ("My favourite Tern 3 pads", "Soft pads for the Tern 3, played slowly and with a lot of reverb, for people who like it quiet.", "this", "", "guide"),
    "http://review.example.net/year": ("The Tern 3 after a year", "Tested on the Tern 3 with version 3.0. A supply that gives only 30 watts is enough, they say.", "this", "3.0", "review"),
    "http://forum.example.net/tern-2": ("Tern 2 tips and tricks", "This is for the Tern 2 only, which has another sequencer and no reverb of its own at all.", "family", "", "forum"),
    "http://blog.example.org/filters": ("Comb filters, explained by ear", "What a comb filter does to noise, told with sounds from many instruments and without any formulas.", "neighbour", "", "guide"),
}
SEARCHES = {"tern 3 version 3.4": [0, 1, 2, 3], "tern 3 tips": [4, 5, 6, 7]}


def site() -> Web:
    """The web itself. Give its port as a proxy, or as a SearXNG."""
    web = Web()
    for address, (title, text, *_) in PAGES.items():
        host, _, path = address.removeprefix("http://").partition("/")
        web.sites.setdefault(host, {})[f"/{path}"] = page(title, text)
    web.sites["closed.example.com"] = {"/tern": (403, {}, "no")}

    def search(visit):
        asked = visit.query["q"].lower()
        numbers = next((them for words, them in SEARCHES.items() if set(words.split()) <= set(asked.split())), [0])
        found = [list(PAGES)[n] for n in numbers] + (["http://closed.example.com/tern"] if len(numbers) > 1 else [])
        return 200, {"Content-Type": "application/json"}, json.dumps({"results": [
            {"url": url, "title": PAGES[url][0] if url in PAGES else "A thread that needs an account", "content": ""} for url in found]})

    web.sites["127.0.0.1"] = {"/search": search}
    return web


def _of(text: str) -> tuple:
    return next((each for each in PAGES.values() if f'"{each[0]}"' in text), ("", "", "other", "", "other"))


NAMES = {"request", "which_one", "ladder", "label", "second", "claims", "pairs", "topics", "searches"}  # what it is asked for


def reply(name: str, text: str) -> str:
    """What a model says that plans research, sorts pages and compares claims."""
    if name == "request":
        return json.dumps({"about": "Halden Tern 3", "wants": "getting the most out of it", "limits": [{"name": "version", "value": "3.4", "must": False}],
                           "kinds": ["maker", "forum", "guide"], "sites": [], "without": ["Tern 2"], "language": "en"})
    if name == "which_one":
        answered = "THEY ANSWERED" in text
        return json.dumps({"things": ["Tern 3, with keys", "Tern 3 Desk, without keys"], "meant": 1 if answered else 0, "same_sources": False,
                           "question": "" if answered else "There are two Tern 3s. Which is yours?", "about": "Halden Tern 3", "other_names": []})
    if name == "ladder":
        return json.dumps({"family": "Any Halden synthesizer that shares the feature", "neighbours": "filters and syncing in general"})
    if name == "label":
        title, words, fits, version, kind = _of(text)
        shown = re.split(r"(?<=\.) ", words)[0]
        checks = [{"number": int(n), "answer": ("yes" if version == "3.4" else "no" if version else "unsaid") if "version" in rule else "yes" if "Tern 2" in words else "no",
                   "says": version if "version" in rule else "Tern 2", "words": shown if version or "Tern 2" in words else ""} for n, rule in re.findall(r"^(\d+)\. (.*)$", text, re.M)]
        return json.dumps({"about": "Tern 2" if fits == "family" else "comb filters" if fits == "neighbour" else "Tern 3", "fits": fits, "fits_words": shown, "kind": kind, "date": "",
                           "checks": checks})
    if name == "second":
        return json.dumps({"named": "Tern 3", "answer": "same"})
    if name == "claims":
        words, version = _of(text)[1], _of(text)[3]
        sentences = [each.rstrip(".") for each in re.split(r"(?<=\.) ", words)]
        found = next((each for each in sentences if re.search(r"\d+ (?:watts|W)\b", each)), "")
        watts = re.findall(r"(\d+) (?:watts|W)", found)
        if found:
            claim = {"version": "", "question": "How many watts does the supply need?", "answer": watts[0] + " W", "words": found}
        else:
            claim = {"version": version, "question": "What does the page say?", "answer": sentences[0], "words": sentences[0]}
        return json.dumps({"claims": [{"about": "Tern 3"} | claim]})
    if name == "pairs":
        pairs = []
        for n, part in re.findall(r"(?s)Pair (\d+)\n(.*?)(?=\n\nPair |\n\nFor each)", text):
            first, second = ((re.findall(r"(\d+) (?:watts|W)\b", half) or [""])[0] for half in part.split("\nSecond: "))
            verdict = "other" if not first or not second else "same" if first == second else "opposite"
            pairs.append({"pair": int(n), "question": "How many watts does the supply need?" if first and second else "", "first": first, "second": second, "verdict": verdict})
        return json.dumps({"pairs": pairs})
    if name == "topics":
        lead = re.search(r"^1\. (.+?): ", text, re.M)
        named = lead[1] if lead else "The pulse setting"
        return json.dumps({"topics": [
            {"topic": named, "why": f"Your pages speak of {named} and never explain it.", "leads": [1], "search": f"Tern 3 {named}"},
            {"topic": "Making your own wavetables", "why": "It gives your sounds something that nobody else has.", "leads": [], "search": "Tern 3 own wavetables"}]})
    if name == "searches":
        return json.dumps({"searches": [{"words": "Tern 3 version 3.4", "why": "what the newest version brings"}, {"words": "Tern 3 tips", "why": "what its owners found out"}]})
    return "{}"


def facts_in(text: str) -> str:
    """What a model lists that collects facts: whatever a passage says a product holds, weighs or costs."""
    passage = text.split("PASSAGE:")[-1]
    found = []
    for quote, about, does, value in re.findall(r"((The Tern \d|Tern \d|Dunlin \d)[^.\n]{0,60}? (holds|weighs|costs|has|needs) ([^.\n]{3,60}))", passage):
        if any(each.isdigit() for each in value):
            found.append({"about": about.removeprefix("The "), "version": "", "what": {"holds": "notes at once", "weighs": "weight", "costs": "price"}.get(does, does),
                          "value": value, "date": "", "quote": quote})
    return json.dumps({"facts": found[:20]})


def question_about(text: str) -> str:
    """What a model asks about a passage whose answer it knows: its longest sentence without the last words."""
    lines = re.findall(r"^\[(\d+)\] (.+)$", text, re.M)
    number, line = max(lines, key=lambda each: len(each[1]))
    words = line.rstrip(".").split()
    return json.dumps({"sentence": int(number), "question": " ".join(["what about", *words[:-2][:12]]), "answer": " ".join(words[-2:])})
