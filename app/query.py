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
    HISTORY_MAX_TOKENS,
    MAX_NEW_TOKENS,
    RERANK_TOP_N,
    SYSTEM_PROMPT,
    TABBY_API_KEY,
    TABBY_BASE_URL,
    TEMPERATURE,
)
from app.retriever import HybridRetriever


NOTHING_FOUND = "No relevant documentation found for that query."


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


# ── Conversation ───────────────────────────────────────────────────────────────

def _estimate_tokens(text: str) -> int:
    """A deliberately high guess, so that a full prompt still fits."""
    return len(text) // 3 + 4


def _fit_history(history: list[dict], budget: int = HISTORY_MAX_TOKENS) -> list[dict]:
    """Keep the newest turns that fit the budget, oldest first."""
    kept: list[dict] = []
    for turn in reversed(history):
        budget -= _estimate_tokens(turn["content"])
        if budget < 0:
            break
        kept.insert(0, turn)
    return kept


def _build_messages(system: str, history: list[dict], user: str) -> list[dict]:
    """
    Put the system prompt, earlier turns and the question in one message list.

    Many chat templates, Mistral's included, only accept user and assistant
    turns that take strict turns and start with the user. So turns in a row
    from one side are joined, and an opening greeting from the assistant moves
    into the system prompt.
    """
    turns: list[dict] = []
    for turn in [*_fit_history(history), {"role": "user", "content": user}]:
        if not turns and turn["role"] == "assistant":
            system += f"\n\nYou opened the conversation with:\n{turn['content']}"
        elif turns and turns[-1]["role"] == turn["role"]:
            turns[-1] = {"role": turn["role"], "content": f"{turns[-1]['content']}\n\n{turn['content']}"}
        else:
            turns.append(dict(turn))
    return [{"role": "system", "content": system}, *turns]


def _earlier_questions(history: list[dict], count: int = 2, longest: int = 200) -> str:
    """
    The last few questions, which tell a search what a follow-up is about.
    Kept short, because the reranker reads them and the passage in 512 tokens.
    """
    asked = [turn["content"][:longest] for turn in history if turn["role"] == "user"]
    return "\n".join(asked[-count:])


# ── TabbyAPI call ──────────────────────────────────────────────────────────────

def _call_tabby(
    messages: list[dict],
    stream: bool = False,
    options: dict | None = None,
) -> str | None:
    """
    Call TabbyAPI's OpenAI-compatible /v1/chat/completions endpoint.
    Returns the full response text, or yields chunks if stream=True.
    `options` holds the settings the chat app sent, which win over Raven's.
    """
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {TABBY_API_KEY}",
    }
    payload = {
        "model": GENERATION_MODEL,
        "messages": messages,
        "max_tokens": MAX_NEW_TOKENS,
        "temperature": TEMPERATURE,
        **(options or {}),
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

    def _prepare(
        self,
        question: str,
        rerank: bool,
        top_n: int,
        history: list[dict] | None,
        system: str,
    ) -> tuple[list[NodeWithScore], list[dict]]:
        """Find the passages and build the messages for the model."""
        history = history or []
        nodes = self.retriever.retrieve(
            query=question,
            top_n_rerank=top_n,
            rerank=rerank,
            earlier=_earlier_questions(history),
        )
        if not nodes:
            return [], []

        full_system = f"{SYSTEM_PROMPT}\n\n{system}" if system else SYSTEM_PROMPT
        user_msg = _build_user_message(question, _format_context(nodes))
        return nodes, _build_messages(full_system, history, user_msg)

    def query(
        self,
        question: str,
        stream: bool = False,
        rerank: bool = True,
        top_n: int = RERANK_TOP_N,
        history: list[dict] | None = None,
        system: str = "",
        options: dict | None = None,
    ):
        """
        Run the full RAG pipeline:
        1. Retrieve relevant chunks (hybrid + rerank)
        2. Format context
        3. Generate answer via TabbyAPI
        Returns string (stream=False) or generator (stream=True).

        history: earlier turns, as {"role": "user" or "assistant", "content": text}
        system:  the chat app's own system prompt, added after Raven's
        options: the chat app's settings, such as temperature and max_tokens
        """
        nodes, messages = self._prepare(question, rerank, top_n, history, system)
        if not nodes:
            return iter([NOTHING_FOUND]) if stream else NOTHING_FOUND
        return _call_tabby(messages, stream=stream, options=options)

    def query_with_sources(
        self,
        question: str,
        rerank: bool = True,
        top_n: int = RERANK_TOP_N,
        history: list[dict] | None = None,
        system: str = "",
        options: dict | None = None,
    ) -> dict:
        """
        Like query() but returns both the answer and the source chunks.
        Always non-streaming. Used by the API layer.
        """
        nodes, messages = self._prepare(question, rerank, top_n, history, system)
        if not nodes:
            return {"answer": NOTHING_FOUND, "sources": []}

        answer = _call_tabby(messages, stream=False, options=options)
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