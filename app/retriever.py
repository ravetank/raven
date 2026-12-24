"""
app/retriever.py
Finds passages by meaning and by keyword, has a reranker read the best of both,
and puts them in order.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from config.settings import (
    DEFAULT_COLLECTION,
    DENSE_TOP_K,
    RERANK_TOP_N,
    SPARSE_TOP_K,
)
from app import facts, ordering
from app.embedder import get_embedder
from app.reranker import get_reranker
from app.store import EVERYTHING, Collection, Passage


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
        searches: list[tuple[ordering.Finds, ordering.Finds]] = []
        for question, vector in zip(questions, self.embedder.questions(questions), strict=True):
            both = collection.by_meaning(vector, top_k_dense), collection.by_words(question, top_k_sparse)
            found |= {passage.id: passage for passages in both for passage in passages}
            searches.append(tuple([(passage.id, passage.score) for passage in passages] for passages in both))

        # ── 2. Have the reranker read the best of them ────────────────────────
        listed = ordering.shortlist([finds for each in searches for finds in each], max(top_k_dense, top_k_sparse))
        reranked, choice = None, ordering.choice_for(self.collection_name)
        if rerank and choice.reranker and listed:
            # Score with and without the earlier questions and keep the better
            # one. A follow-up needs them, and a change of subject must not be
            # judged by them.
            scores = get_reranker(choice.reranker).score(questions, [found[key].about_and_text for key in listed])
            reranked = {key: max(each) for key, each in zip(listed, zip(*scores, strict=True), strict=True)}

        # ── 3. Put them in order ──────────────────────────────────────────────
        fits = ordering.fits(listed, searches, reranked, choice.weights)
        best = sorted(listed, key=fits.__getitem__, reverse=True)[:top_n_rerank]
        for key in best:
            found[key].score = fits[key]
        return [found[key] for key in best]

    def connect(self, query: str, earlier: str, known: set[str], room: int) -> list[facts.Sheet]:
        """Facts from other documents that help with a question, for where they have been collected."""
        collection = Collection(self.collection_name, self.embedder.name)
        if not collection.has_facts:
            return []
        question = f"{earlier}\n{query}" if earlier else query
        reranker = ordering.choice_for(self.collection_name).reranker
        score = (lambda texts: get_reranker(reranker).score([question], texts)[0]) if reranker else None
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
