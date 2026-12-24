"""
app/query.py
Query engine: takes a user question, retrieves relevant chunks, and generates
a complete answer via TabbyAPI (OpenAI-compatible endpoint).
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from config.settings import (
    CONTEXT_MAX_TOKENS,
    DEFAULT_COLLECTION,
    HISTORY_MAX_TOKENS,
    RERANK_TOP_N,
    SYSTEM_PROMPT,
)
from app.context import REACH, Excerpt, excerpts
from app.errors import RavenError
from app.model_server import AnswerStream, FixedAnswer, complete
from app.retriever import HybridRetriever
from app.sources import as_text, number_sources
from app.store import Passage


NOTHING_FOUND = "No relevant documentation found for that query."


# ── Context formatting ─────────────────────────────────────────────────────────

def _format_context(read: list[Excerpt], numbers: list[int], sources: list[dict]) -> str:
    """
    What was found, as text for the prompt. Each excerpt starts with the number,
    title and link of its document, and the headings it is under.
    """
    parts = []
    for excerpt, number in zip(read, numbers, strict=True):
        source = sources[number - 1]
        section = " > ".join(excerpt.passages[0].details.get("section") or [])
        lines = [f"[Source {number}: {source['title']}]", source["url"], section and f"Section: {section}"]
        parts.append("\n".join(filter(None, lines)) + f"\n\n{excerpt.text}")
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

    def read(self, passages: list[Passage]) -> list[Excerpt]:
        """What the model gets to read of what was found: the passages, and the text around them."""
        return excerpts(passages, self.retriever.around(passages, REACH), CONTEXT_MAX_TOKENS)

    def _prepare(
        self,
        question: str,
        rerank: bool,
        top_n: int,
        history: list[dict] | None,
        system: str,
    ) -> tuple[list[dict], list[dict]]:
        """Find the passages. Returns their sources and the messages for the model."""
        history = history or []
        passages = self.retriever.retrieve(
            query=question,
            top_n_rerank=top_n,
            rerank=rerank,
            earlier=_earlier_questions(history),
        )
        if not passages:
            return [], []

        full_system = f"{SYSTEM_PROMPT}\n\n{system}" if system else SYSTEM_PROMPT
        read = self.read(passages)
        numbers, sources = number_sources(read)
        user_msg = _build_user_message(question, _format_context(read, numbers, sources))
        return sources, _build_messages(full_system, history, user_msg)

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
        that yields it piece by piece and has the sources as `.sources`.
        Failures raise a RavenError.

        history: earlier turns, as {"role": "user" or "assistant", "content": text}
        system:  the chat app's own system prompt, added after Raven's
        options: the chat app's settings, such as temperature and max_tokens
        """
        sources, messages = self._prepare(question, rerank, top_n, history, system)
        if not messages:
            return FixedAnswer(NOTHING_FOUND) if stream else NOTHING_FOUND
        return AnswerStream(messages, options, sources) if stream else complete(messages, options).text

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
        Like query() but returns both the answer and its sources.
        Always non-streaming. Used by the API layer.
        """
        sources, messages = self._prepare(question, rerank, top_n, history, system)
        if not messages:
            return {"answer": NOTHING_FOUND, "sources": [], "finish_reason": "stop", "usage": {}}

        answer = complete(messages, options)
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
        answer = engine.query(question, stream=True)
        for chunk in answer:
            print(chunk, end="", flush=True)
        print(as_text(answer.sources))
    except RavenError as error:
        sys.exit(f"\n✗ {error.message}")
    print("\n")