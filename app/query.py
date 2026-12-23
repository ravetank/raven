"""
app/query.py
Query engine: takes a user question, retrieves relevant chunks, and generates
a complete answer via TabbyAPI (OpenAI-compatible endpoint).
"""

import sys
from pathlib import Path

from llama_index.core.schema import NodeWithScore

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from config.settings import (
    DEFAULT_COLLECTION,
    HISTORY_MAX_TOKENS,
    RERANK_TOP_N,
    SYSTEM_PROMPT,
)
from app.errors import RavenError
from app.model_server import AnswerStream, FixedAnswer, complete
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
        Returns the answer as text, or with stream=True something to loop over
        that yields it piece by piece. Failures raise a RavenError.

        history: earlier turns, as {"role": "user" or "assistant", "content": text}
        system:  the chat app's own system prompt, added after Raven's
        options: the chat app's settings, such as temperature and max_tokens
        """
        nodes, messages = self._prepare(question, rerank, top_n, history, system)
        if not nodes:
            return FixedAnswer(NOTHING_FOUND) if stream else NOTHING_FOUND
        return AnswerStream(messages, options) if stream else complete(messages, options).text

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
            return {"answer": NOTHING_FOUND, "sources": [], "finish_reason": "stop", "usage": {}}

        answer = complete(messages, options)
        sources = [
            {
                "title": n.node.metadata.get("title", ""),
                "url":   n.node.metadata.get("url", ""),
                "score": round(n.score, 4),
                "excerpt": n.node.text[:300].strip(),
            }
            for n in nodes
        ]

        return {
            "answer": answer.text,
            "sources": sources,
            "finish_reason": answer.finish_reason,
            "usage": answer.usage,
        }


# ── Quick CLI test ─────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import sys

    question = " ".join(sys.argv[1:]) or "how does the lorebook system work?"
    print(f"\nQuestion: {question}")
    print("─" * 60)

    try:
        engine = QueryEngine()
        print("\nGenerating answer (streaming):\n")
        for chunk in engine.query(question, stream=True):
            print(chunk, end="", flush=True)
    except RavenError as error:
        sys.exit(f"\n✗ {error.message}")
    print("\n")