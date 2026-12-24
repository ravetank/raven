"""
app/retriever.py
Finds passages by meaning and by keyword, blends the two lists by rank, and
lets a reranker put the best first.
"""

import logging
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from config.settings import (
    DEFAULT_COLLECTION,
    DENSE_TOP_K,
    RERANKER_DEVICE,
    RERANKER_MAX_LENGTH,
    RERANKER_MODEL,
    RERANK_TOP_N,
    SPARSE_TOP_K,
)
from app.embedder import get_embedder
from app.errors import RavenError
from app.store import Collection, Passage

log = logging.getLogger("raven")


# ── Reranker ───────────────────────────────────────────────────────────────────

# CrossEncoder reranker — loaded once at module level on first use
_cross_encoder = None
# The reranker's tokenizer can't be used by two requests at once.
_cross_encoder_lock = threading.Lock()


def _pick_device(wanted: str) -> str:
    """Return the wanted device if this PC has it, and the processor if not."""
    import torch

    if wanted.startswith("cuda"):
        number = int(wanted.split(":")[1]) if ":" in wanted else 0
        found = torch.cuda.device_count() if torch.cuda.is_available() else 0
        if number >= found:
            log.warning(
                "The reranker is set to %s, but Raven sees %d graphics card(s). It runs on the processor, "
                "which is slower. Set RERANKER_DEVICE in config/settings.py.", wanted, found,
            )
            return "cpu"
    return wanted


def _get_cross_encoder():
    """Lazy-load the CrossEncoder so import is fast."""
    global _cross_encoder
    if _cross_encoder is None:
        from sentence_transformers import CrossEncoder
        log.info("Loading the reranker %s", RERANKER_MODEL)
        try:
            _cross_encoder = CrossEncoder(
                RERANKER_MODEL, max_length=RERANKER_MAX_LENGTH, device=_pick_device(RERANKER_DEVICE),
            )
        except Exception as error:  # which kind depends on what went wrong with the download
            raise RavenError(
                f"The reranker model '{RERANKER_MODEL}' couldn't be loaded. It is downloaded the first time, "
                f"which needs an internet connection. The error was: {str(error)[:200]}",
                status=503, code="reranker_unavailable",
            ) from error
    return _cross_encoder


def _rerank_cross_encoder(query: str, passages: list[str]) -> list[float]:
    """
    Score each passage against the query using a sentence-transformers
    CrossEncoder. Returns a list of float scores normalised to [0, 1].
    """
    import numpy as np
    pairs = [[query, p] for p in passages]
    with _cross_encoder_lock:
        raw_scores = _get_cross_encoder().predict(pairs)
    normed = (1.0 / (1.0 + np.exp(-raw_scores))).tolist()
    return normed



# ── Reciprocal Rank Fusion ─────────────────────────────────────────────────────

def _reciprocal_rank_fusion(*rankings: list[str], k: int = 60) -> list[tuple[str, float]]:
    """
    Merge any number of ranked lists via RRF. Returns list of (id, score)
    sorted descending by fused score.
    """
    scores: dict[str, float] = {}
    for ranking in rankings:
        for rank, doc_id in enumerate(ranking):
            scores[doc_id] = scores.get(doc_id, 0.0) + 1.0 / (k + rank + 1)
    return sorted(scores.items(), key=lambda x: x[1], reverse=True)


# ── Main Retriever ─────────────────────────────────────────────────────────────

class HybridRetriever:
    """
    Finds the passages in a collection that fit a question. The name "all"
    searches every collection.

    Usage:
        retriever = HybridRetriever(collection_name="risuai_docs")
        passages = retriever.retrieve("how does the lorebook system work?")
    """

    def __init__(self, collection_name: str):
        self.collection_name = collection_name
        self.embedder = get_embedder()

    def retrieve(
        self,
        query: str,
        top_k_dense: int = DENSE_TOP_K,
        top_k_sparse: int = SPARSE_TOP_K,
        top_n_rerank: int = RERANK_TOP_N,
        rerank: bool = True,
        earlier: str = "",
    ) -> list[Passage]:
        """
        The best passages, best first. `earlier` holds the questions asked
        just before this one, so that "and how many can I have?" finds
        something. The question is also searched on its own, so a change of
        subject still works.
        """
        collection = Collection(self.collection_name, self.embedder.name)
        full_query = f"{earlier}\n{query}" if earlier else query
        questions = [query, full_query] if earlier else [query]

        # ── 1. Search by meaning and by keyword ───────────────────────────────
        found: dict[str, Passage] = {}
        rankings: list[list[str]] = []
        for question, vector in zip(questions, self.embedder.questions(questions), strict=True):
            for passages in (collection.by_meaning(vector, top_k_dense), collection.by_words(question, top_k_sparse)):
                found.update({passage.id: passage for passage in passages})
                rankings.append([passage.id for passage in passages])

        # ── 2. Blend the lists, and keep more than are needed for the reranker ─
        fused = _reciprocal_rank_fusion(*rankings)[:max(top_k_dense, top_k_sparse)]
        if not fused:
            return []

        # ── 3. Rerank ─────────────────────────────────────────────────────────
        if rerank:
            texts = [found[passage_id].about_and_text for passage_id, _ in fused]
            scores = _rerank_cross_encoder(query, texts)
            if earlier:
                # Score with and without the earlier questions and keep the
                # better one. A follow-up needs them, and a change of subject
                # must not be judged by them.
                scores = [max(pair) for pair in zip(scores, _rerank_cross_encoder(full_query, texts), strict=True)]
            fused = sorted(zip([i for i, _ in fused], scores, strict=True), key=lambda pair: pair[1], reverse=True)

        for passage_id, score in fused[:top_n_rerank]:
            found[passage_id].score = score
        return [found[passage_id] for passage_id, _ in fused[:top_n_rerank]]

    def around(self, passages: list[Passage], distance: int) -> list[Passage]:
        """These passages and their neighbours, for as far as they are still there."""
        return Collection(self.collection_name, self.embedder.name).around(passages, distance)


# ── Quick test ─────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    query = " ".join(sys.argv[1:]) or "how does the lorebook system work?"
    print(f"\nQuery: {query}\n{'─'*60}")
    for i, passage in enumerate(HybridRetriever(collection_name=DEFAULT_COLLECTION).retrieve(query), 1):
        print(f"\n[{i}] {passage.details.get('title') or passage.file} (score: {passage.score:.4f})")
        print(f"     {passage.details.get('url', '')}")
        print(f"     {passage.text[:200].strip()}...")
