"""
benchmark/research.py
Tests of the research collector that need a model and no internet.

    python -m benchmark requests   does it take the right thing from a plain request (test 39)
    python -m benchmark sorting    does each page land in its pile (test 40)
    python -m benchmark claims     are copies and contradictions seen (test 43)
    python -m benchmark gaps       are the holes in ten collections found (test 47)
"""

import json
import re
import tomllib
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from pathlib import Path

HERE = Path(__file__).parent
AT_ONCE = 2
# What surrounds a claim on a page, so that no two pages look the same without having copied
AROUND = (
    ("Notes from my workshop", "I have owned one for two years now, and this is what I wish I had known on the first day.",
     "The rest of my notes are about cleaning it, which is easier than it looks."),
    ("Tested: what holds up", "We bought ours in a shop like anybody else and used it every day for three months.",
     "All our figures are the middle of five tries, taken by two people."),
    ("Questions and answers", "Several readers have asked about this, so here is what we found out when we tried.",
     "Write to us if yours behaves in another way."),
)


def read(name: str) -> list[dict]:
    return next(iter(tomllib.loads((HERE / f"{name}.toml").read_text("utf-8")).values()))


# ── requests ───────────────────────────────────────────────────────────────────

def missing(request: dict, subject) -> list[str]:
    """What the collector didn't take from the request."""
    names = _plain(" ".join([subject.about, *subject.other_names]))
    everything = _plain(" ".join([names, subject.wants, *subject.kinds,
                                  *(f"{each['name']} {each['value']}" for each in subject.limits)]))
    return [words for where, listed in ((names, request["about"]), (everything, request.get("limits", [])))
            for words in listed if not any(_plain(word) in where for word in words.split("|"))]


def _plain(text: str) -> str:
    return re.sub(r"[\s\-‑]+", " ", text.casefold())


def try_requests(save: Path | None = None) -> bool:
    from app.research import request as module
    from app.research.search import Found, Purse

    requests = read("requests")

    def one(wanted: dict) -> dict:
        results = [Found(f"https://{n}.example.com/", title) for n, title in enumerate(wanted["found"])]
        subject, _ = module.understand(wanted["ask"], Purse(float("inf")), look_up=lambda words, purse: results)
        return {"id": wanted["id"], "missing": missing(wanted, subject), "asked": bool(subject.question),
                "should_ask": wanted.get("unclear", False), "subject": subject.as_dict()}

    with ThreadPoolExecutor(AT_ONCE) as pool:
        results = list(pool.map(one, requests))
    for each in results:
        if each["missing"] or each["asked"] != each["should_ask"]:
            about, limits = each["subject"]["about"], [f"{x['name']}: {x['value']}" for x in each["subject"]["limits"]]
            print(f"{each['id']}: {about} / {each['subject']['wants']} / {limits}")
            if each["missing"]:
                print(f"    didn't take: {', '.join(each['missing'])}")
            if each["asked"] != each["should_ask"]:
                print(f"    asked without need: {each['subject']['question']}" if each["asked"] else "    should have asked")
    named = sum(not each["missing"] for each in results)
    unclear = [each for each in results if each["should_ask"]]
    clear = [each for each in results if not each["should_ask"]]
    print(f"\n{len(results)} requests over {len({each['subject'] for each in requests})} subjects")
    print(f"Took the right name and limits: {named} of {len(results)}")
    print(f"Asked when the name was unclear: {sum(each['asked'] for each in unclear)} of {len(unclear)}")
    print(f"Asked nothing when it was clear: {sum(not each['asked'] for each in clear)} of {len(clear)}")
    _save(save, results)
    return named >= 0.95 * len(results) and all(each["asked"] == each["should_ask"] for each in results)


# ── sorting ────────────────────────────────────────────────────────────────────

def try_sorting(save: Path | None = None) -> bool:
    from app.research import sort
    from app.research.request import Subject
    from app.research.search import Purse

    purse, results = Purse(float("inf")), []
    for request in read("sorting"):
        subject = Subject(request["ask"], request["about"], request["wants"],
                          [{**limit, "must": False} for limit in request["limits"]], without=request.get("without", []))
        rules, around = sort.rules_of(subject), {name: request[name] for name in ("family", "neighbours")}

        def one(page: dict, subject=subject, rules=rules, around=around) -> dict:
            labels = sort.label(page["title"], page["site"], "", page["text"], subject, rules, around, purse)
            placing = sort.place(labels, rules, "exact")
            return {"title": page["title"], "near": page["near"], "exact": page["exact"], "pile": placing.pile, "labels": labels.as_dict(),
                    "shown": all(words or reason.startswith("doesn't say") for reason, words in placing.why)}

        with ThreadPoolExecutor(AT_ONCE) as pool:
            results += pool.map(one, request["pages"])
    for each in results:
        if each["pile"] != each["exact"]:
            rules = {key: rule["answer"] for key, rule in each["labels"]["rules"].items()}
            print(f"“{each['title']}” belongs under {each['exact']} and is under {each['pile']}: {each['labels']['fits']}, {rules}")
    chosen = [each for each in results if each["pile"] == "fits"]
    fitting = [each for each in results if each["exact"] == "fits"]
    unsaid = [each for each in results if each["exact"] == "doesn't say"]
    right = sum(each["exact"] == "fits" for each in chosen)
    print(f"\n{len(results)} pages, {sum(each['pile'] == each['exact'] for each in results)} in the right pile at Exact")
    print(f"Really fit, of those under fits: {right} of {len(chosen)}")
    print(f"Found there, of those that fit: {right} of {len(fitting)}")
    print(f"Under doesn't say, of those that don't say: {sum(each['pile'] == each['exact'] for each in unsaid)} of {len(unsaid)}")
    print(f"Near enough: {sum(each['labels']['fits'] == each['near'] for each in results)} of {len(results)} labelled as expected")
    print(f"Placed with the words behind it: {sum(each['shown'] for each in results)} of {len(results)}")
    _save(save, results)
    return bool(chosen) and right >= 0.95 * len(chosen) and right >= 0.9 * len(fitting) and all(each["shown"] for each in results)


# ── claims ─────────────────────────────────────────────────────────────────────

def cases() -> list[tuple[str, dict, list[tuple[str, str, str]]]]:
    """For every claim: a page that copied it, one that contradicts it, and one that says it independently."""
    found = []
    for claim in read("claims"):
        first = _page("one", claim["about"], claim["one"], 0)
        found.append(("copied", claim, [first, ("https://copy.example.net/a", f"{claim['about']}, collected tips",
                                                f"The best tips about the {claim['about']} from all over the web. {claim['one']} More tomorrow.")]))
        found.append(("contradicted", claim, [first, _page("two", claim["about"], claim["against"], 1)]))
        found.append(("confirmed", claim, [first, _page("three", claim["about"], claim["same"], 2)]))
    return found


def _page(site: str, about: str, said: str, number: int) -> tuple[str, str, str]:
    title, before, after = AROUND[number]
    return f"https://{site}.example.{('com', 'org', 'net')[number]}/a", f"{about}: {title}", f"{about}. {before} {said} {after}"


def try_claims(save: Path | None = None, part: str = "1/1") -> bool:
    from app.embedder import get_embedder
    from app.research import claims
    from app.research.request import Subject
    from app.research.search import Purse

    purse, embedder = Purse(float("inf")), get_embedder()
    known: dict[str, list] = {}

    def one(case) -> dict:
        kind, claim, pages = case
        texts = {url: claims.Text(url, title, text) for url, title, text in pages}
        subject = Subject(claim["about"], claim["about"], "everything that someone who uses it should know")
        found = []
        for page in texts.values():
            if page.text not in known:
                known[page.text] = claims.claims_of(page, subject, [], purse)
            found += known[page.text]
        findings = claims.compare(found, texts, embedder.passages, purse)
        return {"about": claim["about"], "kind": kind, "states": sorted({each.state for each in findings}),
                "found": [asdict(each) for each in found], "findings": [each.as_dict() for each in findings if each.state != claims.SINGLE]}

    with ThreadPoolExecutor(AT_ONCE) as pool:
        first, parts = map(int, part.split("/"))
        results = list(pool.map(one, [case for n, case in enumerate(cases()) if n // 3 % parts == first - 1]))
    count: Counter[tuple[str, str]] = Counter()
    for each in results:
        state = "disputed" if "disputed" in each["states"] else "agreed" if "agreed" in each["states"] else "single source"
        count[each["kind"], state] += 1
        if state != {"copied": "single source", "contradicted": "disputed", "confirmed": "agreed"}[each["kind"]]:
            print(f"{each['about']}, {each['kind']}, comes out as {state}")
    total = len(results) // 3
    copies, disputes, agreed = count["copied", "agreed"], count["contradicted", "disputed"], count["confirmed", "agreed"]
    print(f"\n{total} claims, each copied, contradicted and confirmed")
    print(f"Copies counted as a second source: {copies} of {total}")
    print(f"Contradictions marked as disputed: {disputes} of {total}, and as agreed: {count['contradicted', 'agreed']}")
    print(f"Independent confirmations marked as agreed: {agreed} of {total}, and as disputed: {count['confirmed', 'disputed']}")
    _save(save, results)
    return not copies and not count["contradicted", "agreed"] and disputes >= 0.8 * total


# ── gaps ───────────────────────────────────────────────────────────────────────

def documents(collection: dict) -> list:
    """The documents of a collection with holes, as the gap finder takes them."""
    from app.research.evidence import Doc
    from benchmark.materials import READ

    if "docs" in collection:
        return [Doc(each["title"], each["title"], each["text"]) for each in collection["docs"]]
    found, left = [], set(collection["without"])
    for path in sorted((READ / collection["name"]).rglob("*")):
        name = path.relative_to(READ / collection["name"]).as_posix()
        if path.suffix not in (".md", ".txt") or name in left:
            left.discard(name)
            continue
        notes = path.with_name(f"{path.stem}.meta.json")
        details = json.loads(notes.read_text("utf-8")) if notes.exists() else {}
        text, short = path.read_text("utf-8"), re.sub(r"\.(html\.)?\w+$", "", name)
        headings = [" ".join(each.split()) for each in re.findall(r"^#{1,6}\s+(.+?)\s*#*$", text, re.M)]
        found.append(Doc(short, details.get("title") or short, text, details.get("url") or "", details.get("date") or "", headings))
    if left or not found:
        raise SystemExit(f"These documents of {collection['name']} aren't there: {sorted(left) or 'all'}. "
                         "Fetch them first, with: uv run python -m benchmark fetch")
    return found


def try_gaps(save: Path | None = None) -> bool:
    from app.research import explore
    from app.research.search import Purse

    results, purse = [], Purse(float("inf"))
    for collection in read("gaps"):
        overview = explore.gaps_in(collection["name"], documents(collection), [], purse)
        gaps = overview.gaps + overview.clues
        missed = [hole for hole in collection["holes"] if not any(re.search(hole, gap.topic, re.I) for gap in gaps)]
        results.append({"collection": collection["name"], "holes": len(collection["holes"]), "missed": missed,
                        "first": sum(any(re.search(hole, gap.topic, re.I) for gap in overview.gaps) for hole in collection["holes"]),
                        "gaps": [gap.as_dict() for gap in gaps]})
        print(f"{collection['name']}: found {len(collection['holes']) - len(missed)} of {len(collection['holes'])}"
              f"{', and not ' + ', '.join(missed) if missed else ''}")
        print(f"    named: {', '.join(gap.topic + (' (hunch)' if gap.hunch else '') for gap in overview.gaps)}")
        print(f"    clues: {', '.join(gap.topic for gap in overview.clues)}")
    holes = sum(each["holes"] for each in results)
    found = holes - sum(len(each["missed"]) for each in results)
    named = [gap for each in results for gap in each["gaps"]]
    shown = sum(bool(gap["why"] and (gap["evidence"] or gap["hunch"])) for gap in named)
    print(f"\n{len(results)} collections with {holes} holes, {found} of them found")
    print(f"The model's own list holds {sum(each['first'] for each in results)} of them, and the clues beside it the others")
    print(f"Says why, with the words that show it or as a hunch: {shown} of {len(named)}")
    _save(save, results)
    return found >= 0.7 * holes and shown == len(named)


def _save(path: Path | None, results: list[dict]) -> None:
    if path:
        path.write_text(json.dumps(results, indent=1, ensure_ascii=False), encoding="utf-8")
