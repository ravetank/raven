"""
app/api.py
FastAPI service exposing an OpenAI-compatible /v1/chat/completions endpoint
backed by the local RAG pipeline.

Every frontend (SillyTavern, RisuAI via Lua HTTP, Open WebUI) points at this
service as if it were a standard OpenAI-compatible model server.
"""

import json
import logging
import sys
import threading
import time
import uuid
from collections import defaultdict
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path

from chromadb.errors import NotFoundError
from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from config.settings import (
    ALLOWED_ORIGINS,
    DEFAULT_COLLECTION,
    GENERATION_MODEL,
    LIST_SOURCES,
    RERANK_TOP_N,
)
from app import access, embedder, model_server, sources, store
from app.errors import RavenError
from app.query import QueryEngine

log = logging.getLogger("raven")


HOW_TO_START = (
    "Raven has no collections yet. Put .md or .txt files in a folder under data/raw, "
    "then ingest it with: uv run python -m app.ingest --corpus <folder>"
)


# ── App setup ──────────────────────────────────────────────────────────────────

def _warm_up() -> None:
    """
    Load the default collection, so the first question doesn't wait for it.
    Raven starts whatever happens here, and a problem is explained in the log.
    """
    try:
        store.finish_replacing(store.open_database())
        names = _collection_names()
        if not names:
            log.warning(HOW_TO_START)
        elif DEFAULT_COLLECTION in names:
            log.info("Loading the collection '%s'", DEFAULT_COLLECTION)
            _get_engine(DEFAULT_COLLECTION)
        for problem in filter(None, (embedder.check(), model_server.check())):
            log.warning(problem)
    except RavenError as error:
        log.warning(error.message)
    except Exception:
        log.exception("Raven started, but couldn't load the collection '%s'", DEFAULT_COLLECTION)


@asynccontextmanager
async def _lifespan(app: FastAPI):
    await run_in_threadpool(_warm_up)
    yield


app = FastAPI(
    lifespan=_lifespan,
    title="Local RAG Service",
    description="OpenAI-compatible RAG pipeline over local document collections",
    version="1.0.0",
)

app.add_middleware(access.AccessCheck)
# Added last, so it runs first. It tells a browser which pages may read the replies.
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_origin_regex=access.LOCAL_ORIGINS.pattern,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Failures ───────────────────────────────────────────────────────────────────
# Every failure is answered in the shape OpenAI uses, which chat apps show.

@app.exception_handler(RavenError)
async def _on_raven_error(request: Request, error: RavenError) -> JSONResponse:
    log.warning("%s %s: %s", request.method, request.url.path, error.message)
    return JSONResponse(error.as_dict(), status_code=error.status)


@app.exception_handler(HTTPException)
async def _on_http_error(request: Request, error: HTTPException) -> JSONResponse:
    known = RavenError(str(error.detail), status=error.status_code, code="request_refused")
    return JSONResponse(known.as_dict(), status_code=error.status_code)


@app.exception_handler(RequestValidationError)
async def _on_bad_request(request: Request, error: RequestValidationError) -> JSONResponse:
    problems = "; ".join(
        f"{'.'.join(str(part) for part in issue['loc'] if part != 'body') or 'request'}: {issue['msg']}"
        for issue in error.errors()
    )
    known = RavenError(f"Raven can't read this request. {problems}", status=400, code="bad_request")
    return JSONResponse(known.as_dict(), status_code=400)


@app.exception_handler(Exception)
async def _on_surprise(request: Request, error: Exception) -> JSONResponse:
    log.exception("Unexpected failure in %s %s", request.method, request.url.path, exc_info=error)
    known = RavenError(f"Something went wrong inside Raven ({type(error).__name__}). The log has the details.")
    return JSONResponse(known.as_dict(), status_code=500)


# ── Engine registry ────────────────────────────────────────────────────────────
# Engines are initialised once per collection and kept warm.
# Key: collection_name, Value: QueryEngine instance
_engines: dict[str, QueryEngine] = {}
# One lock per collection, so two first questions don't both load it.
_engine_locks: defaultdict[str, threading.Lock] = defaultdict(threading.Lock)


def _get_engine(collection: str = DEFAULT_COLLECTION) -> QueryEngine:
    """
    Return the engine for a collection, loading it the first time and again
    whenever its contents have changed, whichever program changed them.
    """
    with _engine_locks[collection]:
        now = store.revision(store.open_database().get_collection(collection))
        if collection not in _engines or _engines[collection].retriever.revision != now:
            _engines[collection] = QueryEngine(collection_name=collection)
        return _engines[collection]


def _ask(collection: str, stream: bool, asked: dict):
    """Put a question to a collection, once more if it is replaced meanwhile."""
    for last_try in (False, True):
        engine = _get_engine(collection)
        try:
            return engine.query(stream=True, **asked) if stream else engine.query_with_sources(**asked)
        except NotFoundError:
            if last_try:
                raise


def _collection_names() -> list[str]:
    return store.collection_names(store.open_database())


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
    if not names:
        raise RavenError(HOW_TO_START, status=404, code="no_collections")
    if wanted not in names:
        raise RavenError(
            f"There is no collection named '{wanted}'. Collections: {', '.join(names)}.",
            status=404, code="collection_not_found",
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
    list_sources: bool = LIST_SOURCES  # an app that shows `sources` itself can turn the text off
    rerank: bool = True
    top_n: int = Field(default=RERANK_TOP_N, ge=1, le=100)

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
        raise RavenError(
            "There is no question in this message. Raven reads text only.", status=400, code="no_question",
        )
    history = [
        {"role": m.role, "content": sources.without_list(m.text()) if m.role == "assistant" else m.text()}
        for m in messages[:asked[-1]] if m.role in ("user", "assistant") and m.text().strip()
    ]
    return messages[asked[-1]].text(), history, system


def _is_chore(question: str) -> bool:
    """
    Whether this is Open WebUI asking for a chat title, tags or follow-ups. It
    sends those to the same model and reads the reply as data, so a list of
    sources under it would get in the way.
    """
    return question.lstrip().startswith("### Task:")


# ── SSE helpers ────────────────────────────────────────────────────────────────

def _sse_chunk(content: str, model: str, finish_reason: str | None = None, **extra) -> str:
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
        **extra,
    }
    return f"data: {json.dumps(chunk)}\n\n"


def _sse_done() -> str:
    return "data: [DONE]\n\n"


def _sse_error(error: RavenError) -> str:
    return f"data: {json.dumps(error.as_dict())}\n\n"


_END = object()


async def _stream_response(answer, pieces, first: str, model: str, list_sources: bool) -> AsyncGenerator[str, None]:
    """
    Send an answer as OpenAI-style events. The model is read in a worker
    thread, one piece at a time, so other requests carry on meanwhile.

    A failure after the first words can't change the HTTP status any more, so
    it is sent as an error event, and the answer is never marked complete. When
    the reader leaves, the model is told to stop.
    """
    try:
        piece = first
        while piece is not _END:
            if piece:
                yield _sse_chunk(piece, model)
            piece = await run_in_threadpool(next, pieces, _END)
        if list_sources and answer.sources:
            yield _sse_chunk(sources.as_text(answer.sources), model)
        yield _sse_chunk("", model, finish_reason=answer.finish_reason, sources=answer.sources)
    except RavenError as error:
        log.warning("An answer was cut short: %s", error.message)
        yield _sse_error(error)
    except Exception as error:
        log.exception("Unexpected failure while answering")
        yield _sse_error(RavenError(f"Something went wrong inside Raven ({type(error).__name__})."))
    finally:
        answer.close()
    yield _sse_done()


# ── Routes ─────────────────────────────────────────────────────────────────────
# Routes that search, read files or wait for a model are plain functions.
# FastAPI runs those in worker threads, so one slow job doesn't hold up the rest.

@app.get("/v1/models")
def list_models():
    """Return available RAG collections as model list."""
    return {
        "object": "list",
        "data": [
            {"id": name, "object": "model", "created": int(time.time()), "owned_by": "local-rag"}
            for name in _collection_names()
        ],
    }


@app.post("/v1/chat/completions")
def chat_completions(request: ChatCompletionRequest):
    """
    OpenAI-compatible chat completions endpoint.
    The last user message is the question. The turns before it, the app's
    system prompt and its settings go to the model along with the passages.
    """
    question, history, system = _read_conversation(request.messages)
    collection = _pick_collection(request)
    list_sources = request.list_sources and not _is_chore(question)
    asked = {
        "question": question,
        "history": history,
        "system": system,
        "options": request.options(),
        "rerank": request.rerank,
        "top_n": request.top_n,
    }

    if request.stream:
        answer = _ask(collection, True, asked)
        # Wait for the first words before replying. If the model server is down,
        # the app then gets a real error instead of an empty answer.
        pieces = iter(answer)
        first = next(pieces, _END)
        return StreamingResponse(
            _stream_response(answer, pieces, first, request.model, list_sources),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "X-Accel-Buffering": "no",
            },
        )

    result = _ask(collection, False, asked)
    usage = result["usage"]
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
                    "content": result["answer"] + (sources.as_text(result["sources"]) if list_sources else ""),
                },
                "finish_reason": result["finish_reason"],
            }
        ],
        "usage": {
            name: usage.get(name) or 0
            for name in ("prompt_tokens", "completion_tokens", "total_tokens")
        },
        "sources": result["sources"],
    }


@app.get("/v1/collections")
def list_collections():
    """List all available ChromaDB collections with vector counts."""
    database = store.open_database()
    return {"collections": [
        {"name": name, "count": database.get_collection(name).count()} for name in store.collection_names(database)
    ]}


class IngestRequest(BaseModel):
    corpus: str = Field(min_length=1)
    reset: bool = False


@app.post("/v1/ingest")
def ingest_corpus(request: IngestRequest):
    """
    Trigger ingestion of a corpus directory.
    Body: {"corpus": "kwaroran_RisuAI", "reset": false}
    The reply comes when the ingest is done. Questions are answered meanwhile.
    """
    from app import ingest

    corpus_dir = ingest.source_folder(request.corpus)
    collection_name = ingest.collection_for(request.corpus)
    count = ingest.ingest_corpus(corpus_dir, collection_name, reset=request.reset)
    return {"collection": collection_name, "vectors": count, "status": "ok"}


@app.get("/health")
def health(deep: bool = False):
    """
    Say that Raven is up. With ?deep=true, also check everything an answer
    needs and list what is wrong.
    """
    if not deep:
        return {"status": "ok", "service": "local-rag"}
    problems = [problem for problem in (
        embedder.check(),
        model_server.check(),
        None if _collection_names() else HOW_TO_START,
    ) if problem]
    return {"status": "degraded" if problems else "ok", "service": "local-rag", "problems": problems}
