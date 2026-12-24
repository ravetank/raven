"""
app/retriever.py
Hybrid retriever: dense (ChromaDB) + sparse (BM25) → reciprocal rank fusion
→ Qwen3 reranker via Ollama chat API.
"""

import logging
import pickle
import sys
import threading
from pathlib import Path

from llama_index.core.schema import NodeWithScore, TextNode
from rank_bm25 import BM25Okapi

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from config.settings import (
    DATA_DIR,
    DENSE_TOP_K,
    RERANKER_DEVICE,
    RERANKER_MAX_LENGTH,
    RERANKER_MODEL,
    RERANK_TOP_N,
    SPARSE_TOP_K,
)
from app.embedder import get_embedder
from app.errors import RavenError
from app.store import open_database, revision

log = logging.getLogger("raven")

BM25_CACHE_DIR = DATA_DIR / "bm25_cache"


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
    Retrieves relevant chunks from a ChromaDB collection using hybrid
    BM25 + dense search with RRF fusion and optional Qwen3 reranking.

    Usage:
        retriever = HybridRetriever(collection_name="risuai_docs")
        nodes = retriever.retrieve("how does the lorebook system work?")
    """

    def __init__(self, collection_name: str):
        self.collection_name = collection_name

        # ── ChromaDB ──────────────────────────────────────────────────────────
        # Read the files afresh, since another program may have written them.
        self.collection = open_database(fresh=True).get_collection(collection_name)
        self.revision = revision(self.collection)
        if self.collection.count() == 0:
            raise RavenError(
                f"The collection '{collection_name}' is empty. Add documents to it with: "
                f"uv run python -m app.ingest --corpus <folder under data/raw> --collection {collection_name}",
                status=404, code="collection_empty",
            )

        # ── Embedding model ───────────────────────────────────────────────────
        self.embed_model = get_embedder()

        # ── BM25 index — built from all documents in the collection ───────────
        # Cached on disk, so a restart doesn't rebuild it. The cache names the
        # revision it was made from and is only used for that one.
        cache = BM25_CACHE_DIR / f"{collection_name}.pkl"
        index = self._read_cache(cache)
        if index is None:
            log.info("Building the keyword index for '%s'", collection_name)
            everything = self.collection.get(include=["documents", "metadatas"])
            index = {
                "revision": self.revision,
                "ids": everything["ids"],
                "texts": everything["documents"],
                "metas": everything["metadatas"],
                "bm25": BM25Okapi([text.lower().split() for text in everything["documents"]]),
            }
            self._write_cache(cache, index)
        self._all_ids: list[str] = index["ids"]
        self.bm25: BM25Okapi = index["bm25"]
        self._passages: dict[str, tuple[str, dict]] = {
            passage_id: (text, meta or {})
            for passage_id, text, meta in zip(index["ids"], index["texts"], index["metas"], strict=True)
        }

    def _read_cache(self, cache: Path) -> dict | None:
        try:
            with open(cache, "rb") as f:
                index = pickle.load(f)
        except FileNotFoundError:
            return None
        except Exception as error:
            log.warning("The saved keyword index can't be read and is rebuilt: %s", error)
            return None
        if index.get("revision") != self.revision:
            return None
        log.info("Loaded the keyword index for '%s' from the cache", self.collection_name)
        return index

    def _write_cache(self, cache: Path, index: dict) -> None:
        """Write beside the old cache, then swap, so it is never half written."""
        cache.parent.mkdir(parents=True, exist_ok=True)
        unfinished = cache.with_suffix(f".{threading.get_ident()}.tmp")
        try:
            with open(unfinished, "wb") as f:
                pickle.dump(index, f, protocol=pickle.HIGHEST_PROTOCOL)
            unfinished.replace(cache)
        except Exception as error:  # which kind depends on what went wrong with the download
            log.warning("The keyword index couldn't be saved, so the next start rebuilds it: %s", error)
            unfinished.unlink(missing_ok=True)

    def _search_both_ways(
        self, query: str, top_k_dense: int, top_k_sparse: int, found: dict[str, tuple[str, dict]],
    ) -> tuple[list[str], list[str]]:
        """
        Return the ids found by meaning and by keyword, best first. The text of
        everything found goes into `found`.
        """
        # ── Dense retrieval ───────────────────────────────────────────────────
        query_embedding = self.embed_model.get_text_embedding(query)
        dense_results = self.collection.query(
            query_embeddings=[query_embedding],
            n_results=top_k_dense,
            include=["documents", "metadatas", "distances"],
        )
        dense_ids: list[str] = dense_results["ids"][0]
        found.update({
            passage_id: (text, meta or {})
            for passage_id, text, meta in zip(
                dense_ids, dense_results["documents"][0], dense_results["metadatas"][0], strict=True)
        })

        # ── BM25 sparse retrieval ─────────────────────────────────────────────
        import numpy as np
        bm25_scores = self.bm25.get_scores(query.lower().split())
        top_sparse_indices = np.argsort(bm25_scores)[::-1][:top_k_sparse]
        sparse_ids: list[str] = [self._all_ids[i] for i in top_sparse_indices]
        found.update({passage_id: self._passages[passage_id] for passage_id in sparse_ids})
        return dense_ids, sparse_ids

    def retrieve(
        self,
        query: str,
        top_k_dense: int = DENSE_TOP_K,
        top_k_sparse: int = SPARSE_TOP_K,
        top_n_rerank: int = RERANK_TOP_N,
        rerank: bool = True,
        earlier: str = "",
    ) -> list[NodeWithScore]:
        """
        Full hybrid retrieval pipeline. `earlier` holds the questions asked
        just before this one, so that "and how many can I have?" finds
        something. The question is also searched on its own, so a change of
        subject still works.

        1. Dense search via ChromaDB
        2. Sparse BM25 search
        3. Reciprocal rank fusion
        4. Qwen3 reranker scoring
        Returns list of NodeWithScore, sorted by relevance descending.
        """

        # ── 1 and 2. Search by meaning and by keyword ─────────────────────────
        found: dict[str, tuple[str, dict]] = {}
        rankings = [*self._search_both_ways(query, top_k_dense, top_k_sparse, found)]
        full_query = query
        if earlier:
            full_query = f"{earlier}\n{query}"
            rankings += self._search_both_ways(full_query, top_k_dense, top_k_sparse, found)

        # ── 3. Reciprocal rank fusion ─────────────────────────────────────────
        fused = _reciprocal_rank_fusion(*rankings)
        # take top candidates for reranking (more than final top_n to give
        # reranker enough to work with)
        candidates = fused[: max(top_k_dense, top_k_sparse)]

        # ── 4. Reranking ──────────────────────────────────────────────────────
        candidate_ids = [cid for cid, _ in candidates]
        candidate_texts = [found[cid][0] for cid in candidate_ids]

        if rerank:
            rerank_scores = _rerank_cross_encoder(query, candidate_texts)
            if earlier:
                # Score with and without the earlier questions and keep the
                # better one. A follow-up needs them, and a change of subject
                # must not be judged by them.
                with_earlier = _rerank_cross_encoder(full_query, candidate_texts)
                rerank_scores = [max(pair) for pair in zip(rerank_scores, with_earlier, strict=True)]
            scored = list(zip(candidate_ids, rerank_scores, strict=True))
            scored.sort(key=lambda x: x[1], reverse=True)
            final = scored[:top_n_rerank]
        else:
            # fall back to RRF scores
            final = [(cid, score) for cid, score in candidates[:top_n_rerank]]

        # ── 5. Build NodeWithScore results ────────────────────────────────────
        results: list[NodeWithScore] = []
        for doc_id, score in final:
            text, meta = found[doc_id]
            node = TextNode(text=text, metadata=meta, id_=doc_id)
            results.append(NodeWithScore(node=node, score=score))

        return results


# ── Quick test ─────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import sys
    query = " ".join(sys.argv[1:]) or "how does the lorebook system work?"
    print(f"\nQuery: {query}\n{'─'*60}")

    retriever = HybridRetriever(collection_name="risuai_docs")
    results = retriever.retrieve(query)

    for i, node in enumerate(results):
        title = node.node.metadata.get("title", "unknown")
        url   = node.node.metadata.get("url", "")
        print(f"\n[{i+1}] {title} (score: {node.score:.4f})")
        print(f"     {url}")
        print(f"     {node.node.text[:200].strip()}...")