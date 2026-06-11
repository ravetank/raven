"""
app/query.py
Query engine: takes a user question, retrieves relevant chunks, and generates
a complete answer via TabbyAPI (OpenAI-compatible endpoint).
"""

import sys
from pathlib import Path

import httpx
from llama_index.core.schema import NodeWithScore

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from config.settings import (
    DEFAULT_COLLECTION,
    GENERATION_MODEL,
    MAX_NEW_TOKENS,
    OLLAMA_BASE_URL,
    RERANK_TOP_N,
    SYSTEM_PROMPT,
    TABBY_API_KEY,
    TABBY_BASE_URL,
    TEMPERATURE,
)
from app.retriever import HybridRetriever


# ── Context formatting ─────────────────────────────────────────────────────────

def _format_context(nodes: list[NodeWithScore]) -> str:
    """
    Format retrieved chunks into a clean context block for the prompt.
    Each chunk is labelled with its source title and URL.
    """
    parts = []
    for i, node in enumerate(nodes):
        title = node.node.metadata.get("title", "Unknown")
        url   = node.node.metadata.get("url", "")
        text  = node.node.text.strip()
        parts.append(
            f"[Source {i+1}: {title}]\n"
            f"{url}\n\n"
            f"{text}"
        )
    return "\n\n---\n\n".join(parts)


def _build_user_message(question: str, context: str) -> str:
    return (
        f"Using the following documentation excerpts, answer this question completely.\n\n"
        f"DOCUMENTATION:\n{context}\n\n"
        f"QUESTION: {question}"
    )


# ── TabbyAPI call ──────────────────────────────────────────────────────────────

def _call_tabby(
    system: str,
    user: str,
    stream: bool = False,
) -> str | None:
    """
    Call TabbyAPI's OpenAI-compatible /v1/chat/completions endpoint.
    Returns the full response text, or yields chunks if stream=True.
    """
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {TABBY_API_KEY}",
    }
    payload = {
        "model": GENERATION_MODEL,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user",   "content": user},
        ],
        "max_tokens": MAX_NEW_TOKENS,
        "temperature": TEMPERATURE,
        "stream": stream,
    }

    if not stream:
        with httpx.Client(timeout=300) as client:
            resp = client.post(
                f"{TABBY_BASE_URL}/chat/completions",
                headers=headers,
                json=payload,
            )
            resp.raise_for_status()
            data = resp.json()
            return data["choices"][0]["message"]["content"]
    else:
        # streaming — yields text deltas
        def _stream_gen():
            with httpx.Client(timeout=300) as client:
                with client.stream(
                    "POST",
                    f"{TABBY_BASE_URL}/chat/completions",
                    headers=headers,
                    json=payload,
                ) as resp:
                    resp.raise_for_status()
                    for line in resp.iter_lines():
                        line = line.strip()
                        if not line or line == "data: [DONE]":
                            continue
                        if line.startswith("data: "):
                            import json
                            try:
                                chunk = json.loads(line[6:])
                                delta = chunk["choices"][0]["delta"].get("content", "")
                                if delta:
                                    yield delta
                            except Exception:
                                continue
        return _stream_gen()


# ── Main query function ────────────────────────────────────────────────────────

class QueryEngine:
    """
    Full RAG query engine. Retrieves chunks then generates a complete answer.

    Usage:
        engine = QueryEngine()
        answer = engine.query("how does the lorebook system work?")

        # streaming
        for chunk in engine.query("...", stream=True):
            print(chunk, end="", flush=True)
    """

    def __init__(self, collection_name: str = DEFAULT_COLLECTION):
        self.retriever = HybridRetriever(collection_name=collection_name)
        self.collection_name = collection_name

    def query(
        self,
        question: str,
        stream: bool = False,
        rerank: bool = True,
        top_n: int = RERANK_TOP_N,
    ):
        """
        Run the full RAG pipeline:
        1. Retrieve relevant chunks (hybrid + rerank)
        2. Format context
        3. Generate answer via TabbyAPI
        Returns string (stream=False) or generator (stream=True).
        """
        # ── Retrieval ──────────────────────────────────────────────────────────
        nodes = self.retriever.retrieve(
            query=question,
            top_n_rerank=top_n,
            rerank=rerank,
        )

        if not nodes:
            msg = "No relevant documentation found for that query."
            return iter([msg]) if stream else msg

        # ── Prompt construction ────────────────────────────────────────────────
        context = _format_context(nodes)
        user_msg = _build_user_message(question, context)

        # ── Generation ────────────────────────────────────────────────────────
        return _call_tabby(
            system=SYSTEM_PROMPT,
            user=user_msg,
            stream=stream,
        )

    def query_with_sources(
        self,
        question: str,
        rerank: bool = True,
        top_n: int = RERANK_TOP_N,
    ) -> dict:
        """
        Like query() but returns both the answer and the source chunks.
        Always non-streaming. Used by the API layer.
        """
        nodes = self.retriever.retrieve(
            query=question,
            top_n_rerank=top_n,
            rerank=rerank,
        )

        if not nodes:
            return {
                "answer": "No relevant documentation found for that query.",
                "sources": [],
            }

        context = _format_context(nodes)
        user_msg = _build_user_message(question, context)
        answer = _call_tabby(system=SYSTEM_PROMPT, user=user_msg, stream=False)

        sources = [
            {
                "title": n.node.metadata.get("title", ""),
                "url":   n.node.metadata.get("url", ""),
                "score": round(n.score, 4),
                "excerpt": n.node.text[:300].strip(),
            }
            for n in nodes
        ]

        return {"answer": answer, "sources": sources}


# ── Quick CLI test ─────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import sys

    question = " ".join(sys.argv[1:]) or "how does the lorebook system work?"
    print(f"\nQuestion: {question}")
    print("─" * 60)

    engine = QueryEngine()
    print("\nGenerating answer (streaming):\n")
    for chunk in engine.query(question, stream=True):
        print(chunk, end="", flush=True)
    print("\n")