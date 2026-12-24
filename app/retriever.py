"""
app/retriever.py
Finds passages by meaning and by keyword, blends the two lists by rank, and
lets a reranker put the best first.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from config.settings import (
    DEFAULT_COLLECTION,
    DENSE_TOP_K,
    RERANKER_MODEL,
    RERANK_TOP_N,
    SPARSE_TOP_K,
)
from app import facts
from app.embedder import get_embedder
from app.reranker import get_reranker
from app.store import EVERYTHING, Collection, Passage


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
        if rerank and RERANKER_MODEL:
            texts = [found[passage_id].about_and_text for passage_id, _ in fused]
            # Score with and without the earlier questions and keep the better
            # one. A follow-up needs them, and a change of subject must not be
            # judged by them.
            scores = [max(each) for each in zip(*get_reranker().score(questions, texts), strict=True)]
            fused = sorted(zip([i for i, _ in fused], scores, strict=True), key=lambda pair: pair[1], reverse=True)

        for passage_id, score in fused[:top_n_rerank]:
            found[passage_id].score = score
        return [found[passage_id] for passage_id, _ in fused[:top_n_rerank]]

    def connect(self, query: str, earlier: str, known: set[str], room: int) -> list[facts.Sheet]:
        """Facts from other documents that help with a question, for where they have been collected."""
        collection = Collection(self.collection_name, self.embedder.name)
        if not collection.has_facts:
            return []
        question = f"{earlier}\n{query}" if earlier else query
        score = (lambda texts: get_reranker().score([question], texts)[0]) if RERANKER_MODEL else None
        return facts.connect(question, self.embedder.questions([question])[0], collection, score, known, room)

    def titles(self, query: str, leave_out: set[tuple[str, str]], reach: int = 60) -> list[str]:
        """The documents that come closest to a question, by title, without the ones given as (folder, file)."""
        collection = Collection(self.collection_name, self.embedder.name)
        near = [*collection.by_words(query, reach), *collection.by_meaning(self.embedder.questions([query])[0], reach)]
        places = {(p.source, p.file): str(p.details.get("title") or p.file) for p in near}
        return [title for place, title in places.items() if place not in leave_out]

    def around(self, passages: list[Passage], distance: int) -> list[Passage]:
        """These passages and their neighbours, for as far as they are still there."""
        return Collection(self.collection_name, self.embedder.name).around(passages, distance)


# ── Quick test ─────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    query = " ".join(sys.argv[1:]) or "how does the lorebook system work?"
    print(f"\nQuery: {query}\n{'─'*60}")
    for i, passage in enumerate(HybridRetriever(collection_name=DEFAULT_COLLECTION or EVERYTHING).retrieve(query), 1):
        print(f"\n[{i}] {passage.details.get('title') or passage.file} (score: {passage.score:.4f})")
        print(f"     {passage.details.get('url', '')}")
        print(f"     {passage.text[:200].strip()}...")
