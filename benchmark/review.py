"""
benchmark/review.py
Lets a person check the questions. It makes one page that opens in any browser
without internet, and reads the verdicts that the page saves.
"""

import html
import json
import re
from pathlib import Path

from benchmark.question_set import HERE, KINDS, LINK_ADDRESS, Question, Quote, same_file, squash
from benchmark.scoring import is_reviewed

REVIEWS = HERE / "reviews.json"
AROUND = 260  # letters shown before and after a quote


def read_reviews(path: Path = REVIEWS) -> dict[str, dict]:
    return json.loads(path.read_text("utf-8")) if path.exists() else {}


def batch(questions: list[Question], reviewed: dict[str, dict], count: int) -> list[Question]:
    """
    The next questions to check. They go round the collections, so that a small
    batch already shows every kind of question.
    """
    waiting: dict[str, list[Question]] = {}
    for q in questions:
        if not is_reviewed(q, reviewed):
            waiting.setdefault(q.collection, []).append(q)
    # Of each collection, one of every kind first. In every other collection a
    # question that can't be answered comes second, so those are seen early too.
    for place, (collection, group) in enumerate(waiting.items()):
        seen: dict[str, int] = {}
        order = []
        for q in group:
            seen[q.kind] = seen.get(q.kind, 0) + 1
            order.append((seen[q.kind], q))
        ordered = [q for _, q in sorted(order, key=lambda pair: pair[0])]
        if place % 2 and (none := next((q for q in ordered if not q.answerable), None)):
            ordered.remove(none)
            ordered.insert(1, none)
        waiting[collection] = ordered
    picked = []
    while len(picked) < count and any(waiting.values()):
        for group in waiting.values():
            if group and len(picked) < count:
                picked.append(group.pop(0))
    return picked


def _readable(text: str) -> str:
    """A document's text without the addresses behind its links and other signs that aren't words."""
    text = LINK_ADDRESS.sub("]", text)
    text = re.sub(r"\[(?:¶|)\]", "", text)
    return re.sub(r"\[([^\[\]\n]{1,200})\](?!\()", r"\1", text).replace("**", "")


def excerpt(text: str, quote: str) -> tuple[str, str, str]:
    """The words before a quote, the quote as the document has it, and the words after it."""
    text = _readable(text)
    plain, places = "", []  # the letters alone, and where each one is in the text
    for i, letter in enumerate(text):
        part = squash(letter)
        plain += part
        places += [i] * len(part)
    wanted = squash(_readable(quote))
    start = plain.find(wanted)
    if start < 0:
        return "", quote, ""
    first, last = places[start], places[start + len(wanted) - 1] + 1
    before, after = text[max(0, first - AROUND):first], text[last:last + AROUND]
    if first > AROUND:
        before = "… " + before.partition(" ")[2]
    if last + AROUND < len(text):
        after = after.rpartition(" ")[0] + " …"
    return before, text[first:last], after


def _shown(q: Question, quote: Quote, documents: dict[str, dict[str, str]]) -> str:
    text = next(
        (t for file, t in documents.get(q.collection, {}).items()
         if same_file(file, quote.file) and squash(quote.text) in squash(t)), "",
    )
    before, middle, after = (html.escape(part) for part in excerpt(text, quote.text))
    return (f'<figure><figcaption>{html.escape(quote.file)}</figcaption>'
            f'<blockquote>{before}<mark>{middle}</mark>{after}</blockquote></figure>')


def _card(number: int, q: Question, documents: dict[str, dict[str, str]]) -> str:
    if q.answerable:
        passages = "".join(
            (f"<h3>Part {i} of {len(q.proof)}</h3>" if len(q.proof) > 1 else "") + _shown(q, item[0], documents)
            for i, item in enumerate(q.proof, 1)
        )
        more = sum(len(item) - 1 for item in q.proof)
        if more:
            passages += f"<p class=more>{more} more {'places say' if more > 1 else 'place says'} the same.</p>"
        check = "Do the marked words, with the text around them, prove this answer?"
    else:
        passages = "<h3>The closest thing the documents say</h3>" + _shown(q, q.near[0], documents)
        check = "Is it right that this doesn't answer the question?"
    buttons = "".join(
        f'<label><input type=radio name="{q.id}" value="{value}"><span>{words}</span></label>'
        for value, words in (("right", "Right"), ("wrong", "Wrong"), ("unsure", "Not sure"))
    )
    return f"""<article id="{q.id}" data-mark="{q.mark}">
<p class=where>{number} &middot; {html.escape(q.collection)} &middot; {KINDS[q.kind]}</p>
<h2 tabindex="-1">{html.escape(q.ask)}</h2>
<p class=answer><b>The right answer</b>{html.escape(q.answer)}</p>
{passages}
<fieldset><legend>{check}</legend>{buttons}</fieldset>
<label class=note>Anything to add? You can leave this empty.<textarea rows=2></textarea></label>
</article>"""


def page(questions: list[Question], documents: dict[str, dict[str, str]]) -> str:
    """The whole page, with nothing loaded from elsewhere."""
    template = (HERE / "review.html").read_text("utf-8")
    cards = "\n".join(_card(number, q, documents) for number, q in enumerate(questions, 1))
    return template.replace("<!-- cards -->", cards).replace("{{count}}", str(len(questions)))


def take_in(saved: str, questions: list[Question], reviewed: dict[str, dict]) -> tuple[dict[str, dict], list[str]]:
    """
    Add the verdicts from a saved page to the reviews. Returns all reviews, and
    a line for every question that isn't right or has changed since.
    """
    data = json.loads(saved)
    by_id = {q.id: q for q in questions}
    reviewer = re.sub(r"[^\w .-]", "", str(data.get("reviewer", ""))).strip() or "unnamed"
    reviewed, remarks = dict(reviewed), []
    for verdict in data["verdicts"]:
        q = by_id.get(verdict["id"])
        if q is None or verdict["mark"] != q.mark:
            remarks.append(f"{verdict['id']}: changed since the page was made, so it has to be checked again")
            continue
        note = " ".join(str(verdict.get("note", "")).split())
        reviewed[q.id] = {"verdict": verdict["verdict"], "mark": q.mark, "by": reviewer, "on": str(data["on"])[:10]}
        if note:
            reviewed[q.id]["note"] = note
        if verdict["verdict"] != "right" or note:
            remarks.append(f"{q.id}: {verdict['verdict']}" + (f": {note}" if note else ""))
    return dict(sorted(reviewed.items())), remarks
