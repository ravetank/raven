"""
app/api.py
FastAPI service exposing an OpenAI-compatible /v1/chat/completions endpoint
backed by the local RAG pipeline.

Every frontend (SillyTavern, RisuAI via Lua HTTP, Open WebUI) points at this
service as if it were a standard OpenAI-compatible model server.
"""

import json
import sys
import time
import uuid
from pathlib import Path
from typing import AsyncGenerator

import chromadb
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from config.settings import (
    CHROMA_DIR,
    DEFAULT_COLLECTION,
    GENERATION_MODEL,
    RERANK_TOP_N,
)
from app.query import QueryEngine


# ── App setup ──────────────────────────────────────────────────────────────────

app = FastAPI(
    title="Local RAG Service",
    description="OpenAI-compatible RAG pipeline over local document collections",
    version="1.0.0",
)

# Allow all origins — this is a local service, CORS is not a security concern
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Engine registry ────────────────────────────────────────────────────────────
# Engines are initialised once per collection and kept warm.
# Key: collection_name, Value: QueryEngine instance
_engines: dict[str, QueryEngine] = {}


def _get_engine(collection: str = DEFAULT_COLLECTION) -> QueryEngine:
    if collection not in _engines:
        _engines[collection] = QueryEngine(collection_name=collection)
    return _engines[collection]


def _collection_names() -> list[str]:
    client = chromadb.PersistentClient(path=str(CHROMA_DIR))
    return sorted(col.name for col in client.list_collections())


def _pick_collection(request: "ChatCompletionRequest") -> str:
    """
    Decide which collection a request searches.

    Chat apps list the collections as models, so the picked model is the
    collection. Raven's own `collection` field wins over it when both are
    sent. A request that names no model, or names the answer model, gets the
    default collection. Any other name is an error, so that a typo or a
    deleted collection never returns answers from the wrong documents.
    """
    if request.collection is not None:
        wanted = request.collection
    elif request.model in ("", GENERATION_MODEL):
        wanted = DEFAULT_COLLECTION
    else:
        wanted = request.model

    names = _collection_names()
    if wanted not in names:
        available = ", ".join(names) if names else "none yet"
        raise HTTPException(
            status_code=404,
            detail=f"There is no collection named '{wanted}'. Collections: {available}.",
        )
    return wanted


# ── Pydantic models ────────────────────────────────────────────────────────────

class ChatMessage(BaseModel):
    role: str
    content: str | list[dict] | None = None

    def text(self) -> str:
        """The words in this message. Raven can't see pictures, so it says one was there."""
        if self.content is None:
            return ""
        if isinstance(self.content, str):
            return self.content
        pieces = [part["text"] for part in self.content if isinstance(part.get("text"), str)]
        if pieces and any("image" in str(part.get("type", "")) for part in self.content):
            pieces.append("[A picture was attached here. It can't be read.]")
        return "\n".join(pieces)


# Settings passed on to the model server when the chat app sends them.
PASSED_ON = (
    "temperature", "max_tokens", "top_p", "top_k", "min_p", "seed", "stop",
    "frequency_penalty", "presence_penalty", "repetition_penalty",
)


class ChatCompletionRequest(BaseModel):
    model_config = ConfigDict(extra="allow")

    model: str = GENERATION_MODEL
    messages: list[ChatMessage]
    stream: bool = False
    temperature: float | None = None
    max_tokens: int | None = None
    # RAG-specific extensions (optional, ignored by frontends that don't use them)
    collection: str | None = None  # overrides the collection picked as the model
    rerank: bool = True
    top_n: int = RERANK_TOP_N

    def options(self) -> dict:
        sent = self.model_dump(exclude_none=True)
        chosen = {name: sent[name] for name in PASSED_ON if name in sent}
        # OpenAI's newer name for the same limit
        if "max_completion_tokens" in sent:
            chosen.setdefault("max_tokens", sent["max_completion_tokens"])
        return chosen


def _read_conversation(messages: list[ChatMessage]) -> tuple[str, list[dict], str]:
    """Split a chat into the question, the turns before it and the app's system prompt."""
    system = "\n\n".join(m.text() for m in messages if m.role in ("system", "developer") and m.text().strip())
    asked = [i for i, m in enumerate(messages) if m.role == "user"]
    # Judge the last message as it was sent. Skipping a picture without words
    # would answer the question before it a second time.
    if not asked or not messages[asked[-1]].text().strip():
        raise HTTPException(status_code=400, detail="There is no question in this message. Raven reads text only.")
    history = [
        {"role": m.role, "content": m.text()}
        for m in messages[:asked[-1]] if m.role in ("user", "assistant") and m.text().strip()
    ]
    return messages[asked[-1]].text(), history, system


# ── SSE helpers ────────────────────────────────────────────────────────────────

def _sse_chunk(content: str, model: str, finish_reason: str | None = None) -> str:
    chunk = {
        "id": f"chatcmpl-{uuid.uuid4().hex[:8]}",
        "object": "chat.completion.chunk",
        "created": int(time.time()),
        "model": model,
        "choices": [
            {
                "index": 0,
                "delta": {"content": content} if content else {},
                "finish_reason": finish_reason,
            }
        ],
    }
    return f"data: {json.dumps(chunk)}\n\n"


def _sse_done() -> str:
    return "data: [DONE]\n\n"


async def _stream_response(
    generator,
    model: str,
) -> AsyncGenerator[str, None]:
    """
    Wrap a sync generator from query.py into an async SSE stream.

    The generator runs entirely in one background thread (thread-safe),
    passing chunks through a queue to the async context.
    This avoids the thread-safety issue of calling next() across multiple
    executor calls which can land on different pool threads.
    """
    import asyncio
    import queue
    import threading

    q: queue.Queue = queue.Queue()
    _SENTINEL = object()

    def _producer():
        try:
            for chunk in generator:
                q.put(chunk)
        except Exception as e:
            q.put(e)
        finally:
            q.put(_SENTINEL)

    thread = threading.Thread(target=_producer, daemon=True)
    thread.start()

    loop = asyncio.get_event_loop()

    while True:
        item = await loop.run_in_executor(None, q.get)
        if item is _SENTINEL:
            break
        if isinstance(item, Exception):
            # log but don't crash — send what we have
            print(f"[stream] generator error: {item}")
            break
        if item:
            yield _sse_chunk(item, model)

    yield _sse_chunk("", model, finish_reason="stop")
    yield _sse_done()


# ── Routes ─────────────────────────────────────────────────────────────────────

@app.get("/v1/models")
async def list_models():
    """Return available RAG collections as model list."""
    models = []
    try:
        for name in _collection_names():
            models.append({
                "id": name,
                "object": "model",
                "created": int(time.time()),
                "owned_by": "local-rag",
            })
    except Exception:
        models.append({
            "id": DEFAULT_COLLECTION,
            "object": "model",
            "created": int(time.time()),
            "owned_by": "local-rag",
        })

    return {"object": "list", "data": models}


@app.post("/v1/chat/completions")
async def chat_completions(request: ChatCompletionRequest):
    """
    OpenAI-compatible chat completions endpoint.
    The last user message is the question. The turns before it, the app's
    system prompt and its settings go to the model along with the passages.
    """
    question, history, system = _read_conversation(request.messages)
    engine = _get_engine(_pick_collection(request))
    asked = {
        "question": question,
        "history": history,
        "system": system,
        "options": request.options(),
        "rerank": request.rerank,
        "top_n": request.top_n,
    }

    if request.stream:
        generator = engine.query(stream=True, **asked)
        return StreamingResponse(
            _stream_response(generator, request.model),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "X-Accel-Buffering": "no",
            },
        )
    else:
        result = engine.query_with_sources(**asked)
        return {
            "id": f"chatcmpl-{uuid.uuid4().hex[:8]}",
            "object": "chat.completion",
            "created": int(time.time()),
            "model": request.model,
            "choices": [
                {
                    "index": 0,
                    "message": {
                        "role": "assistant",
                        "content": result["answer"],
                    },
                    "finish_reason": "stop",
                }
            ],
            "usage": {
                "prompt_tokens": 0,
                "completion_tokens": 0,
                "total_tokens": 0,
            },
        }


@app.get("/v1/collections")
async def list_collections():
    """List all available ChromaDB collections with vector counts."""
    client = chromadb.PersistentClient(path=str(CHROMA_DIR))
    result = []
    for col in client.list_collections():
        result.append({
            "name": col.name,
            "count": col.count(),
        })
    return {"collections": result}


@app.post("/v1/ingest")
async def ingest_corpus(request: Request):
    """
    Trigger ingestion of a corpus directory.
    Body: {"corpus": "kwaroran_RisuAI", "reset": false}
    Runs synchronously — for large corpora, expect a slow response.
    """
    body = await request.json()
    corpus = body.get("corpus")
    reset  = body.get("reset", False)

    if not corpus:
        raise HTTPException(status_code=400, detail="corpus field required")

    from app.ingest import ingest_corpus as _ingest
    from config.settings import RAW_DIR

    corpus_dir = RAW_DIR / corpus
    if not corpus_dir.exists():
        raise HTTPException(
            status_code=404,
            detail=f"Corpus directory not found: {corpus_dir}"
        )

    collection_name = corpus.lower().replace("-", "_")
    if "risuai" in collection_name or "kwaroran" in collection_name:
        from config.settings import DEFAULT_COLLECTION
        collection_name = DEFAULT_COLLECTION

    count = _ingest(corpus_dir, collection_name, reset=reset)

    # invalidate cached engine for this collection so it reloads
    _engines.pop(collection_name, None)

    return {"collection": collection_name, "vectors": count, "status": "ok"}


@app.get("/health")
async def health():
    return {"status": "ok", "service": "local-rag"}


# ── Startup: warm up the default engine ───────────────────────────────────────

@app.on_event("startup")
async def startup_event():
    """
    Pre-load the default collection engine on startup so the first query
    doesn't pay the BM25 index build + reranker load cost.
    """
    import asyncio
    loop = asyncio.get_event_loop()
    print(f"[startup] Warming up engine for '{DEFAULT_COLLECTION}' ...")
    await loop.run_in_executor(None, _get_engine, DEFAULT_COLLECTION)
    print("[startup] Engine ready")