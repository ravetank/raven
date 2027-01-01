"""
app/ordering.py
Puts what a search found in order. Three judges have a say: how close a passage
is in meaning, how well its words match, and what the reranker makes of it. The
reranker knows most, and the first two catch what it misjudges.
"""

import json
import logging
import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from config.settings import DATA_DIR, EMBED_MODEL, MEANING_WEIGHT, RERANKER_MODEL, WORDS_WEIGHT

log = logging.getLogger("proofcrow")
TUNED = DATA_DIR / "tuned.json"  # what app/tuning.py found out for each collection, see Choice
WRITTEN = DATA_DIR / "tuning"    # the questions that it was found out with

Finds = Sequence[tuple[str, float]]  # passages with their scores, best first


@dataclass(frozen=True)
class Weights:
    """How much the first two judges count beside the reranker's one."""
    meaning: float
    words: float


USUAL = Weights(MEANING_WEIGHT, WORDS_WEIGHT)


@dataclass(frozen=True)
class Choice:
    """How the finds of a collection are put in order."""
    reranker: str
    weights: Weights


def tuned() -> dict[str, dict]:
    """Every collection that was tuned, with what came out of it."""
    try:
        kept = json.loads(TUNED.read_text("utf-8"))
        return kept if isinstance(kept, dict) else {}
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as error:
        log.warning("Proofcrow can't read %s, so every collection gets the usual order: %s", TUNED, error)
        return {}


def choice_for(collection: str) -> Choice:
    """
    What tuning chose for a collection, or else the settings. Whoever changes
    the embedder or the reranker in the settings wants the new one, so what was
    chosen before that doesn't count any more.
    """
    usual, kept = Choice(RERANKER_MODEL, USUAL), tuned().get(collection)
    if not isinstance(kept, dict) or (kept.get("embedder"), kept.get("usual_reranker")) != (EMBED_MODEL, RERANKER_MODEL):
        return usual
    try:
        return Choice(str(kept["reranker"]), Weights(float(kept["meaning"]), float(kept["words"])))
    except (KeyError, TypeError, ValueError):
        return usual


def keep(collection: str, found: dict | None) -> bool:
    """Remember what tuning found for a collection, or forget it. Says whether there was anything before."""
    everything = tuned()
    before = everything.pop(collection, None)
    if found is not None:
        everything[collection] = found
    if found is not None or before is not None:
        TUNED.parent.mkdir(parents=True, exist_ok=True)
        beside = TUNED.with_suffix(".new")
        beside.write_text(json.dumps(everything, indent=1), "utf-8")
        beside.replace(TUNED)
    return before is not None


def write(collection: str, result: dict) -> None:
    """Keep what the last tuning saw, for the app."""
    WRITTEN.mkdir(parents=True, exist_ok=True)
    (WRITTEN / f"{collection}.result.json").write_text(json.dumps(result, ensure_ascii=False), "utf-8")


def seen(collection: str) -> dict | None:
    try:
        told = json.loads((WRITTEN / f"{collection}.result.json").read_text("utf-8"))
        return told if isinstance(told, dict) else None
    except (OSError, ValueError):
        return None


def forget(collection: str) -> None:
    """Everything that tuning kept about a collection."""
    keep(collection, None)
    (WRITTEN / f"{collection}.result.json").unlink(missing_ok=True)
    (WRITTEN / f"{collection}.json").unlink(missing_ok=True)


def shortlist(searches: Iterable[Finds], room: int) -> list[str]:
    """
    The passages worth a closer look: those that stand high in any of the
    searches, and higher still when several have them (reciprocal rank fusion).
    """
    score: dict[str, float] = {}
    for finds in searches:
        for rank, (key, _) in enumerate(finds):
            score[key] = score.get(key, 0.0) + 1.0 / (61 + rank)
    return sorted(score, key=score.__getitem__, reverse=True)[:room]


def by_meaning(finds: Finds) -> dict[str, float]:
    """1 for the closest and 0 for the farthest find, since every embedder has a range of its own."""
    if not finds:
        return {}
    best, last = finds[0][1], finds[-1][1]
    return {key: (score - last) / (best - last) if best > last else 1.0 for key, score in finds}


def by_words(finds: Finds) -> dict[str, float]:
    """Each score as a part of the best one."""
    return {key: score / finds[0][1] if finds[0][1] > 0 else 0.0 for key, score in finds}


def fits(keys: Iterable[str], searches: Sequence[tuple[Finds, Finds]], reranked: dict[str, float] | None, weights: Weights) -> dict[str, float]:
    """
    How well each passage fits, from 0 to 1. `searches` holds the finds by
    meaning and by words for each form of the question, and the best form
    counts. Without a reranker the first two judges decide alone.
    """
    meaning, words = ([judge(finds[which]) for finds in searches] for which, judge in enumerate((by_meaning, by_words)))
    result = {}
    for key in keys:
        told = weights.meaning * (max(each.get(key, 0.0) for each in meaning) - 0.5) + weights.words * (max(each.get(key, 0.0) for each in words) - 0.5)
        result[key] = 1 / (1 + math.exp(-told - (_log_odds(reranked[key]) if reranked is not None else 0.0)))
    return result


def _log_odds(chance: float) -> float:
    chance = min(max(chance, 1e-6), 1 - 1e-6)
    return math.log(chance / (1 - chance))
