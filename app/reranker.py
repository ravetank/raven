"""
app/reranker.py
Reads a question together with each passage that was found, and says how well
they fit. That is slower than searching and much more exact, so it only sees
the best finds. It runs inside Proofcrow or on a server with a rerank address, such
as llama.cpp, vLLM or Infinity.
"""

import gc
import logging
import math
import sys
import threading

import httpx

from app import cards, offline
from app.errors import ProofcrowError
from config.settings import (
    RERANKER_API_KEY, RERANKER_DEVICE, RERANKER_MAX_LENGTH, RERANKER_MODEL, RERANKER_SERVER_URL,
)

log = logging.getLogger("proofcrow")
TIMEOUT = httpx.Timeout(120, connect=5)

_here: dict[str, "RerankerHere"] = {}  # by name, since a collection can have been tuned to one of its own
_loading = threading.Lock()


class RerankerHere:
    """A reranker from Hugging Face, inside this program."""

    def __init__(self, name: str = RERANKER_MODEL) -> None:
        log.info("Loading the reranker %s", name)
        self.model = load(name)
        self._one_at_a_time = threading.Lock()  # its tokenizer can't be used by two requests at once

    def score(self, questions: list[str], passages: list[str]) -> list[list[float]]:
        """For every question, how well each passage fits it, from 0 to 1."""
        with self._one_at_a_time:
            raw = self.model.predict([(q, p) for q in questions for p in passages], activation_fn=_as_it_is)
        return _by_question([_chance(float(score)) for score in raw], len(questions))


class RerankerOnServer:
    """A reranker on a server of the user's choice."""

    def score(self, questions: list[str], passages: list[str]) -> list[list[float]]:
        """For every question, how well each passage fits it, from 0 to 1."""
        raw = [score for question in questions for score in self._ask(question, passages)]
        if any(score < 0 or score > 1 for score in raw):
            # Some servers give the model's bare numbers, others chances from 0 to 1
            raw = [_chance(score) for score in raw]
        return _by_question(raw, len(questions))

    def _ask(self, question: str, passages: list[str]) -> list[float]:
        try:
            reply = httpx.post(
                f"{RERANKER_SERVER_URL.rstrip('/')}/rerank", timeout=TIMEOUT,
                headers={"Authorization": f"Bearer {RERANKER_API_KEY}"} if RERANKER_API_KEY else {},
                json={"model": RERANKER_MODEL, "query": question, "documents": passages, "top_n": len(passages)},
            )
        except (httpx.HTTPError, httpx.InvalidURL) as error:
            raise offline.why(error) or ProofcrowError(
                f"The reranker's server isn't answering at {RERANKER_SERVER_URL}. Start it, or correct "
                "RERANKER_SERVER_URL in settings.toml. Without an address there, Proofcrow runs the reranker itself.",
                status=503, code="reranker_unavailable",
            ) from error
        if reply.is_error:
            raise ProofcrowError(
                f"The reranker's server reported an error ({reply.status_code}): {reply.text[:200]}",
                status=502, code="reranker_error",
            )
        try:
            scores = {item["index"]: float(item["relevance_score"]) for item in reply.json()["results"]}
            return [scores[number] for number in range(len(passages))]
        except (ValueError, KeyError, TypeError) as error:
            raise ProofcrowError(
                "The reranker's server gave an answer that isn't a score for every passage.",
                status=502, code="reranker_error",
            ) from error


def load(name: str):
    """The model itself, on the graphics card that the settings name."""
    from sentence_transformers import CrossEncoder

    cards.hush()
    device = cards.pick(RERANKER_DEVICE, "The reranker", "RERANKER_DEVICE")
    try:
        # Many are stored in half precision, which a processor calculates slowly
        kind = "float32" if device == "cpu" else "auto"
        model = CrossEncoder(name, device=device, model_kwargs={"dtype": kind})
        model.max_seq_length = min(RERANKER_MAX_LENGTH, model.max_seq_length or RERANKER_MAX_LENGTH)
        return model
    except Exception as error:  # which kind depends on what went wrong with the download
        raise ProofcrowError(
            f"The reranker model '{name}' couldn't be loaded. It is downloaded the first time, "
            f"which needs an internet connection. The error was: {str(error)[:200]}",
            status=503, code="reranker_unavailable",
        ) from error


def _as_it_is(scores):
    """Some models turn their scores into chances by themselves and some don't, so Proofcrow does it for all."""
    return scores


def _chance(score: float) -> float:
    return 1 / (1 + math.exp(-max(-60.0, min(60.0, score))))


def _by_question(scores: list[float], questions: int) -> list[list[float]]:
    each = len(scores) // questions
    return [scores[number * each:(number + 1) * each] for number in range(questions)]


def get_reranker(name: str = "") -> RerankerHere | RerankerOnServer:
    """The one from the settings, or another one by its name. Each is loaded once."""
    if RERANKER_SERVER_URL:
        return RerankerOnServer()
    name = name or RERANKER_MODEL
    with _loading:
        if name not in _here:
            _here[name] = RerankerHere(name)
        return _here[name]


def let_go(name: str) -> None:
    """Give the memory of one back."""
    with _loading:
        _here.pop(name, None)
    gc.collect()
    if (torch := sys.modules.get("torch")) and torch.cuda.is_available():
        torch.cuda.empty_cache()
