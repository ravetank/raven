"""
benchmark/requests.py
Test 39: does the research collector take the right thing from a plain request,
and ask its one question only when the name could be several things?

    python -m benchmark requests [--set ANSWER_SERVER_URL=...] [--save FILE]

It needs the model that plans the research, and no search service: what a
search would show stands in requests.toml.
"""

import json
import re
import tomllib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

FILE = Path(__file__).parent / "requests.toml"
AT_ONCE = 2


def read_all() -> list[dict]:
    return tomllib.loads(FILE.read_text("utf-8"))["request"]


def missing(request: dict, subject) -> list[str]:
    """What the collector didn't take from the request."""
    names = _plain(" ".join([subject.about, *subject.other_names]))
    everything = _plain(" ".join([names, subject.wants, *subject.kinds,
                                  *(f"{each['name']} {each['value']}" for each in subject.limits)]))
    return [words for where, listed in ((names, request["about"]), (everything, request.get("limits", [])))
            for words in listed if not any(_plain(word) in where for word in words.split("|"))]


def _plain(text: str) -> str:
    return re.sub(r"[\s\-‑]+", " ", text.casefold())


def try_all(save: Path | None = None) -> bool:
    from app.research import request as module
    from app.research.search import Found, Purse

    requests = read_all()

    def one(wanted: dict) -> dict:
        results = [Found(f"https://{n}.example.com/", title) for n, title in enumerate(wanted["found"])]
        purse = Purse(float("inf"))
        subject, _ = module.understand(wanted["ask"], purse, look_up=lambda words, purse: results)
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
    if save:
        save.write_text(json.dumps(results, indent=1, ensure_ascii=False), encoding="utf-8")
    return named >= 0.95 * len(results) and all(each["asked"] == each["should_ask"] for each in results)
