"""
benchmark/scoring.py
Turns what a run found into scores, compares two runs, and decides whether a
release may go out.
"""

import random
import tomllib
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path

from benchmark.question_set import USES, Question

SEARCHES = {"picked": "in the right collection", "together": "in everything at once"}
DEPTHS = (10, 3, 1)
LARGEST_FALL = 1.0  # points a score may fall before a release needs a written reason
RESAMPLES = 2000


# ── what each question earned ──────────────────────────────────────────────────

def in_top(ranks: list[int | None], depth: int) -> bool:
    """Whether every part of the proof was among the first `depth` passages."""
    return bool(ranks) and all(rank is not None and rank <= depth for rank in ranks)


def in_reading(result: dict, search: str) -> bool:
    """
    Whether every part of the proof is in what the model gets to read. Before
    Proofcrow read around the passages it found, that was the first 10.
    """
    return all(result["read"][search]) if "read" in result else in_top(result[search], DEPTHS[0])


def _points(run: dict, questions: Iterable[Question], earned: Callable[[Question, dict], bool]) -> list[float]:
    return [100.0 * earned(q, run["results"][q.id]) for q in questions if q.id in run["results"]]


def _mean(points: list[float]) -> float:
    return sum(points) / len(points)


def measures(questions: list[Question]) -> dict[str, tuple[list[Question], Callable[[Question, dict], bool], bool]]:
    """
    Every score: its name, the questions it is over, what earns a point, and
    whether more is better. Scores that need a model's answers have names that
    begin with "answers".
    """
    can = [q for q in questions if q.answerable]
    cannot = [q for q in questions if not q.answerable]
    found: dict = {}
    for search, words in SEARCHES.items():
        found[f"what the model reads, {words}"] = (can, lambda q, r, search=search: in_reading(r, search), True)
        for depth in DEPTHS:
            found[f"top {depth}, {words}"] = (
                can, lambda q, r, search=search, depth=depth: in_top(r[search], depth), True)
    top = DEPTHS[0]
    for use in dict.fromkeys([*USES.values(), *(q.use for q in can)]):
        found[f"top {top}, {SEARCHES['together']}: {use}"] = (
            [q for q in can if q.use == use], lambda q, r: in_top(r["together"], top), True)
    several = [q for q in can if q.kind == "several"]
    found[f"top {top}, {SEARCHES['together']}: needs several passages"] = (
        several, lambda q, r: in_top(r["together"], top), True)
    found["what the model reads, in the right collection: needs several passages"] = (
        several, lambda q, r: in_reading(r, "picked"), True)
    found["answers: right"] = (can, lambda q, r: r["verdict"] == "right", True)
    found["answers: says so when the documents don't know"] = (cannot, lambda q, r: r["verdict"] == "declined", True)
    found["answers: says it doesn't know when it should"] = (can, lambda q, r: r["verdict"] == "declined", False)
    return {name: measure for name, measure in found.items() if measure[0]}


def scores(run: dict, questions: list[Question]) -> dict[str, dict]:
    """Each score with the range it would fall in if the questions had been others like them."""
    made = {}
    for name, (over, earned, more_is_better) in measures(questions).items():
        if name.startswith("answers") and not run["answers"]:
            continue
        points = _points(run, over, earned)
        if not points:
            continue
        dice = random.Random(name)
        samples = sorted(_mean(dice.choices(points, k=len(points))) for _ in range(RESAMPLES))
        made[name] = {
            "score": round(_mean(points), 1),
            "low": round(samples[int(RESAMPLES * 0.025)], 1),
            "high": round(samples[int(RESAMPLES * 0.975)], 1),
            "questions": len(points),
            "more_is_better": more_is_better,
        }
    return made


# ── two runs side by side ──────────────────────────────────────────────────────

@dataclass
class Change:
    name: str
    before: float
    after: float
    better: list[str] = field(default_factory=list)  # questions that now earn what they didn't
    worse: list[str] = field(default_factory=list)
    low: float = 0.0   # the range of the difference, from the same questions in both runs
    high: float = 0.0

    @property
    def difference(self) -> float:
        return round(self.after - self.before, 1)


def compare(before: dict, after: dict, questions: list[Question]) -> list[Change]:
    """How each score changed, over the questions that both runs asked in the same words."""
    same = [
        q for q in questions
        if q.id in before["results"] and q.id in after["results"]
        and before["results"][q.id]["mark"] == after["results"][q.id]["mark"] == q.mark
    ]
    changes = []
    for name, (over, earned, more_is_better) in measures(same).items():
        if name.startswith("answers") and not (before["answers"] and after["answers"]):
            continue
        old, new = (_points(run, over, earned) for run in (before, after))
        gains = [b - a for a, b in zip(old, new, strict=True)]
        dice = random.Random(name)
        samples = sorted(_mean(dice.choices(gains, k=len(gains))) for _ in range(RESAMPLES))
        up = [q.id for q, gain in zip(over, gains, strict=True) if gain > 0]
        down = [q.id for q, gain in zip(over, gains, strict=True) if gain < 0]
        changes.append(Change(
            name, _mean(old), _mean(new), *((up, down) if more_is_better else (down, up)),
            low=round(samples[int(RESAMPLES * 0.025)], 1), high=round(samples[int(RESAMPLES * 0.975)], 1),
        ))
    return changes


# ── may this release go out? ───────────────────────────────────────────────────

def read_reasons(path: Path) -> dict[str, str]:
    """The written reasons for scores that were allowed to fall, by score name."""
    if not path.exists():
        return {}
    return {r["score"]: r["reason"].strip() for r in tomllib.loads(path.read_text("utf-8")).get("fall", [])}


def objections(
    baseline: dict | None, latest: dict | None, questions: list[Question], code: str, settings: dict[str, object],
    reviewed: dict[str, dict], reasons: dict[str, str],
) -> list[str]:
    """Everything that stands in the way of a release. An empty list means that it may go out."""
    if latest is None:
        return ["There is no score yet. Run the benchmark on a computer with the real models."]
    found = []
    if latest["rehearsal"]:
        found.append(f"The score is only a rehearsal: {'; '.join(latest['rehearsal'])}.")
    if latest["code"] != code:
        found.append("Proofcrow has changed since it was scored. Run the benchmark again.")
    if other := sorted(k for k in {*settings, *latest["settings"]} if settings.get(k) != latest["settings"].get(k)):
        found.append(f"Proofcrow was scored with other settings than it has now: {', '.join(other)}.")
    if not latest["answers"]:
        found.append("The answers were not scored, only the search. Run the benchmark with --answers.")
    asked = latest["results"]
    if stale := [q.id for q in questions if asked.get(q.id, {}).get("mark") != q.mark]:
        found.append(f"{len(stale)} questions are new or changed since Proofcrow was scored: {_some(stale)}.")
    if unread := [q.id for q in questions if not is_reviewed(q, reviewed)]:
        found.append(f"{len(unread)} questions have not been checked by a person: {_some(unread)}.")

    if baseline is None:
        found.append("There is no earlier score to compare with. Save one with: python -m benchmark baseline")
        return found
    for change in compare(baseline, latest, questions):
        worse_by = change.after - change.before
        if measures(questions)[change.name][2]:
            worse_by = -worse_by
        if worse_by > LARGEST_FALL and len(reasons.get(change.name, "")) < 20:
            found.append(
                f"\"{change.name}\" got worse by {worse_by:.1f} points, from {change.before:.1f} to "
                f"{change.after:.1f}, and no reason is written down. Worse: {_some(change.worse)}."
            )
    return found


def is_reviewed(question: Question, reviewed: dict[str, dict]) -> bool:
    """A person said that this question, as it now stands, is right."""
    review = reviewed.get(question.id, {})
    return review.get("verdict") == "right" and review.get("mark") == question.mark


def _some(names: list[str], most: int = 8) -> str:
    return ", ".join(names[:most]) + (f" and {len(names) - most} more" if len(names) > most else "")
