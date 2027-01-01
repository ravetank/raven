"""
app/api.py
FastAPI service exposing an OpenAI-compatible /v1/chat/completions endpoint
backed by the local RAG pipeline.

Every frontend (SillyTavern, RisuAI via Lua HTTP, Open WebUI) points at this
service as if it were a standard OpenAI-compatible model server.
"""

import json
import logging
import os
import sys
import time
import uuid
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from dataclasses import asdict
from pathlib import Path

from fastapi import FastAPI, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from pydantic import ConfigDict, Field
from starlette.exceptions import HTTPException
from starlette.routing import Route

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from config.settings import (
    ALLOWED_ORIGINS,
    ANSWER_MODEL,
    DEFAULT_COLLECTION,
    GUIDED_SEARCH,
    CHECK_ANSWERS,
    LIST_SOURCES,
    OFFLINE,
    RERANK_TOP_N,
)
from app import access, asking, assistants, connecting, conversations, embedder, jobs, library, model_server, outside, pages, sources, store, unanswered
from app.checker import Check
from app.errors import ProofcrowError
from app.query import QueryEngine
from app.research import api as research

log = logging.getLogger("proofcrow")


# Anything else, web pages above all, is shown as plain text, so that nothing in it can run
SHOWN_AS = {
    ".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
    ".webp": "image/webp", ".gif": "image/gif", ".bmp": "image/bmp", ".tif": "image/tiff", ".tiff": "image/tiff",
}

HOW_TO_START = (
    "Proofcrow has no collections yet. Give it a folder with your documents: proofcrow add FOLDER"
)


def _how_to_start() -> str:
    old = store.old_collections()
    if not old:
        return HOW_TO_START
    return (
        f"These collections are from an older Proofcrow, in a database that this one doesn't read: {', '.join(old)}. "
        "Ingest their folders again with: proofcrow ingest. Proofcrow leaves the old "
        "database in data/chroma alone, so you can delete it once everything is there."
    )


# ── App setup ──────────────────────────────────────────────────────────────────

def _warm_up() -> None:
    """
    Look at what an answer needs, and explain in the log what is missing.
    Proofcrow starts whatever happens here.
    """
    try:
        for problem in _problems():
            log.warning(problem)
        for leaving in outside.what_leaves():
            log.info("%s, on the internet.", leaving)
    except Exception:
        log.exception("Proofcrow started, but couldn't look at its collections")


def _worth_noting(entry: logging.LogRecord) -> bool:
    """The app asks every second how far the work is, which would bury everything else in the log."""
    asked = str(entry.args[2]) if isinstance(entry.args, tuple) and len(entry.args) > 2 else ""
    return not asked.startswith(("/app/api/jobs", "/app/api/setup", "/app/files/"))


logging.getLogger("uvicorn.access").addFilter(_worth_noting)


def _tidy_up() -> None:
    """Forget what was removed a day ago, and take up work that was waiting."""
    for work in (conversations.tidy, library.tidy, jobs.take_up):
        try:
            work()
        except Exception:  # none of it is a reason not to start
            log.exception("Tidying up didn't work")


def _problems() -> list[str]:
    """What is in the way of an answer, in words that say what to do about it."""
    problems = [embedder.check(), model_server.check()]
    if _collection_names():
        try:
            store.Collection(store.EVERYTHING, embedder.get_embedder().name)
        except ProofcrowError as error:
            problems.append(error.message)
    else:
        problems.append(_how_to_start())
    return [problem for problem in problems if problem]


@asynccontextmanager
async def _lifespan(app: FastAPI):
    await run_in_threadpool(_warm_up)
    await run_in_threadpool(_tidy_up)
    async with doorway.open():
        yield


app = FastAPI(
    lifespan=_lifespan,
    title="Local RAG Service",
    description="OpenAI-compatible RAG pipeline over local document collections",
    version="1.0.0",
)

app.include_router(research.router)
app.include_router(pages.router)
doorway = assistants.Doorway()
app.router.routes.append(Route("/mcp", doorway, include_in_schema=False))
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

@app.exception_handler(ProofcrowError)
async def _on_proofcrow_error(request: Request, error: ProofcrowError) -> JSONResponse:
    log.warning("%s %s: %s", request.method, request.url.path, error.message)
    return JSONResponse(error.as_dict(), status_code=error.status)


@app.exception_handler(HTTPException)
async def _on_http_error(request: Request, error: HTTPException) -> JSONResponse:
    said = str(error.detail)
    if said in ("Not Found", "Method Not Allowed"):
        said = f"Proofcrow has nothing at {request.method} {request.url.path}. The addresses that it has are listed at /docs."
    known = ProofcrowError(said, status=error.status_code, code="request_refused")
    return JSONResponse(known.as_dict(), status_code=error.status_code)


@app.exception_handler(RequestValidationError)
async def _on_bad_request(request: Request, error: RequestValidationError) -> JSONResponse:
    problems = "; ".join(
        f"{'.'.join(str(part) for part in issue['loc'] if part != 'body') or 'request'}: {issue['msg']}"
        for issue in error.errors()
    )
    if "json" not in request.headers.get("content-type", ""):
        problems = "It has to be sent with the header Content-Type: application/json"
    known = ProofcrowError(f"Proofcrow can't read this request. {problems}", status=400, code="bad_request")
    return JSONResponse(known.as_dict(), status_code=400)


@app.exception_handler(Exception)
async def _on_surprise(request: Request, error: Exception) -> JSONResponse:
    log.exception("Unexpected failure in %s %s", request.method, request.url.path, exc_info=error)
    known = ProofcrowError(f"Something went wrong inside Proofcrow ({type(error).__name__}). The log has the details.")
    return JSONResponse(known.as_dict(), status_code=500)


# ── Collections ────────────────────────────────────────────────────────────────

def _known(name: str) -> str:
    """The name of a collection that is there."""
    if name not in store.sizes():
        raise ProofcrowError(f"There is no collection named '{name}'.", status=404, code="collection_not_found")
    return name


def _collection_names() -> list[str]:
    """What can be searched: every collection, and all of them together."""
    names = list(store.sizes())
    return [*names, store.EVERYTHING] if names else []


def _pick_collection(request: "ChatCompletionRequest") -> str:
    """
    Decide which collection a request searches.

    Chat apps list the collections as models, so the picked model is the
    collection. Proofcrow's own `collection` field wins over it when both are
    sent. A request that names no model, or names the answer model, gets the
    default collection. Any other name is an error, so that a typo or a
    deleted collection never returns answers from the wrong documents.
    """
    if request.collection is not None:
        wanted = request.collection
    elif request.model in ("", ANSWER_MODEL):
        wanted = DEFAULT_COLLECTION or store.EVERYTHING
    else:
        wanted = request.model

    names = _collection_names()
    if not names:
        raise ProofcrowError(_how_to_start(), status=404, code="no_collections")
    if wanted not in names:
        raise ProofcrowError(
            f"There is no collection named '{wanted}'. Collections: {', '.join(names)}.",
            status=404, code="collection_not_found",
        )
    return wanted


# ── Pydantic models ────────────────────────────────────────────────────────────

class ChatMessage(asking.Request):
    role: str
    content: str | list[dict] | None = None

    def text(self) -> str:
        """The words in this message. Proofcrow can't see pictures, so it says one was there."""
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


class ChatCompletionRequest(asking.Request):
    model_config = ConfigDict(extra="allow")

    model: str = ANSWER_MODEL
    messages: list[ChatMessage]
    stream: bool = False
    stream_options: dict | None = None
    temperature: float | None = None
    max_tokens: int | None = None
    # RAG-specific extensions (optional, ignored by frontends that don't use them)
    collection: str | None = None  # overrides the collection picked as the model
    check: bool = CHECK_ANSWERS        # read the answer again and name the sentences that the documents don't clearly support
    list_sources: bool = LIST_SOURCES  # an app that shows `sources` and `citations` itself can turn the list and links off
    rerank: bool = True
    guided: bool = GUIDED_SEARCH  # let the model say what is missing and look for that, before it answers
    top_n: int = Field(default=RERANK_TOP_N, ge=1, le=100)

    @property
    def counts(self) -> bool:
        """Whether the app wants to know how many tokens a streamed answer took."""
        return self.stream and (self.stream_options or {}).get("include_usage") is True

    def options(self) -> dict:
        sent = self.model_dump(exclude_none=True)
        chosen = {name: sent[name] for name in PASSED_ON if name in sent}
        # OpenAI's newer name for the same limit
        if "max_completion_tokens" in sent:
            chosen.setdefault("max_tokens", sent["max_completion_tokens"])
        if self.counts:
            chosen["stream_options"] = {"include_usage": True}
        return chosen


def _read_conversation(messages: list[ChatMessage]) -> tuple[str, list[dict], str]:
    """Split a chat into the question, the turns before it and the app's system prompt."""
    system = "\n\n".join(m.text() for m in messages if m.role in ("system", "developer") and m.text().strip())
    asked = [i for i, m in enumerate(messages) if m.role == "user"]
    # Judge the last message as it was sent. Skipping a picture without words
    # would answer the question before it a second time.
    if not asked or not messages[asked[-1]].text().strip():
        raise ProofcrowError(
            "There is no question in this message. Proofcrow reads text only.", status=400, code="no_question",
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

class _Events:
    """An answer in pieces, the way OpenAI sends them: every piece carries the same id."""

    def __init__(self, model: str) -> None:
        self.same = {"id": f"chatcmpl-{uuid.uuid4().hex}", "object": "chat.completion.chunk", "created": int(time.time()), "model": model}
        self.begun = False

    def words(self, content: str, finish_reason: str | None = None, annotations: list[dict] | None = None, **extra) -> str:
        delta: dict = {"content": content} if content else {}
        if annotations:
            delta["annotations"] = annotations
        if not self.begun:
            delta, self.begun = {"role": "assistant", **delta}, True
        return self._event(choices=[{"index": 0, "delta": delta, "finish_reason": finish_reason}], **extra)

    def usage(self, tokens: dict) -> str:
        """What it took, for apps that ask for it. It comes last, and without words."""
        return self._event(choices=[], usage=_tokens(tokens))

    def _event(self, **more) -> str:
        return f"data: {json.dumps({**self.same, **more})}\n\n"


def _tokens(usage: dict) -> dict:
    return {name: usage.get(name) or 0 for name in ("prompt_tokens", "completion_tokens", "total_tokens")}


def _sse_done() -> str:
    return "data: [DONE]\n\n"


def _sse_error(error: ProofcrowError) -> str:
    return f"data: {json.dumps(error.as_dict())}\n\n"


_END = object()


async def _stream_response(answer, pieces, first: str, model: str, list_sources: bool, check: bool = False, count: bool = False) -> AsyncGenerator[str, None]:
    """
    Send an answer as OpenAI-style events. The model is read in a worker
    thread, one piece at a time, so other requests carry on meanwhile.

    A failure after the first words can't change the HTTP status any more, so
    it is sent as an error event, and the answer is never marked complete. When
    the reader leaves, the model is told to stop.
    """
    events, said = _Events(model), ""
    try:
        piece = first
        while piece is not _END:
            if piece:
                said += piece
                yield events.words(piece)
            piece = await run_in_threadpool(next, pieces, _END)
        checked = await run_in_threadpool(answer.check) if check and answer.finish_reason == "stop" else Check()
        if list_sources and answer.sources:
            yield events.words(sources.weak_as_text(checked) + sources.as_text(answer.sources))
        cited = [citation.as_data() for citation in answer.citations]
        yield events.words(
            "", finish_reason=answer.finish_reason, sources=answer.sources, citations=cited,
            annotations=sources.as_annotations(said, cited, answer.sources), steps=[asdict(step) for step in answer.steps],
            check=checked.as_data(),
        )
        if count:
            yield events.usage(answer.usage)
    except ProofcrowError as error:
        log.warning("An answer was cut short: %s", error.message)
        yield _sse_error(error)
    except Exception as error:
        log.exception("Unexpected failure while answering")
        yield _sse_error(ProofcrowError(f"Something went wrong inside Proofcrow ({type(error).__name__})."))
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


@app.get("/v1/models/{name}")
def show_model(name: str):
    """One of them."""
    if name not in (names := _collection_names()):
        raise ProofcrowError(f"There is no collection named '{name}'. Collections: {', '.join(names) or 'none yet'}.", status=404, code="collection_not_found")
    return {"id": name, "object": "model", "created": int(time.time()), "owned_by": "local-rag"}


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
        "linked": list_sources,
        "guided": request.guided and not _is_chore(question),
    }
    check = request.check and not _is_chore(question)

    if request.stream:
        answer = QueryEngine(collection).query(stream=True, **asked)
        # Wait for the first words before replying. If the model server is down,
        # the app then gets a real error instead of an empty answer.
        pieces = iter(answer)
        first = next(pieces, _END)
        return StreamingResponse(
            _stream_response(answer, pieces, first, request.model, list_sources, check, request.counts),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "X-Accel-Buffering": "no",
            },
        )

    result = QueryEngine(collection).query_with_sources(**asked, checked=check)
    annotations = sources.as_annotations(result["answer"], result["citations"], result["sources"])
    return {
        "id": f"chatcmpl-{uuid.uuid4().hex}",
        "object": "chat.completion",
        "created": int(time.time()),
        "model": request.model,
        "choices": [
            {
                "index": 0,
                "message": {
                    "role": "assistant",
                    "content": result["answer"] + (
                        sources.weak_as_text(result["check"]) + sources.as_text(result["sources"]) if list_sources else ""
                    ),
                    **({"annotations": annotations} if annotations else {}),
                },
                "finish_reason": result["finish_reason"],
            }
        ],
        "usage": _tokens(result["usage"]),
        "sources": result["sources"],
        "citations": result["citations"],
        "steps": result["steps"],
        "check": result["check"].as_data(),
    }


@app.get("/v1/collections")
def list_collections(by: str = Query("", max_length=60)):
    """List the collections with the number of passages in each. `by` is an assistant that may see only some."""
    connecting.WHO.set(by)
    return {"collections": [{"name": each.name, "count": each.passages} for each in assistants.collections().collections]}


class SearchRequest(asking.Request):
    query: str = Field(min_length=1, max_length=4000)
    collection: str = store.EVERYTHING
    limit: int = Field(8, ge=1, le=assistants.MOST)


@app.post("/v1/search")
def search(request: SearchRequest, by: str = Query("", max_length=60)) -> assistants.Results:
    """The passages that fit a question best, without an answer. AI assistants get the same at /mcp."""
    connecting.WHO.set(by)
    return assistants.search(request.query, request.collection, request.limit)


class FetchRequest(asking.Request):
    id: str = Field(min_length=1, max_length=200)
    around: int = Field(3, ge=0, le=assistants.FARTHEST)


@app.post("/v1/fetch")
def fetch(request: FetchRequest, by: str = Query("", max_length=60)) -> assistants.Document:
    """What stands around a passage that a search found."""
    connecting.WHO.set(by)
    return assistants.fetch(request.id, request.around)


class IngestRequest(asking.Request):
    corpus: str = Field(min_length=1)
    reset: bool = False


@app.get("/documents/{folder}/{file:path}")
def open_document(folder: str, file: str):
    """
    Show a document that was ingested: the PDF or picture it was read from, or
    else its text. Citations link here, and "#page=12" opens a PDF at that page.
    """
    from app import ingest

    path = ingest.find_document(folder, file)
    shown = ingest.original_of(path) or path
    kind = SHOWN_AS.get(shown.suffix.lower(), "text/plain; charset=utf-8")
    return FileResponse(
        shown, media_type=kind, content_disposition_type="inline", filename=f"{path.stem}{shown.suffix}",
        headers={"X-Content-Type-Options": "nosniff", "X-Frame-Options": "SAMEORIGIN"},
    )


@app.delete("/v1/collections/{name}")
def remove_collection(name: str, documents: bool = True):
    """Remove a collection, and with it Proofcrow's own copy of its documents unless ?documents=false. Your own files stay."""
    from app import ingest

    return {"collection": name, "removed": ingest.remove_collection(name, documents)}


@app.post("/v1/collections/{name}/gaps")
def find_gaps(name: str):
    """What a collection speaks of and doesn't explain, and the questions it had no answer to. The model takes a while."""
    from app.research import explore

    return explore.gaps(_known(name)).as_dict()


@app.get("/v1/collections/{name}/unanswered")
def list_unanswered(name: str):
    """The questions that a collection had no answer to. They never leave this computer."""
    return {"questions": unanswered.questions(_known(name))}


@app.delete("/v1/collections/{name}/unanswered")
def forget_unanswered(name: str, question: str = ""):
    """Forget one of them, or all."""
    unanswered.forget(_known(name), question)
    return {"questions": unanswered.questions(name)}


@app.post("/v1/ingest")
def ingest_corpus(request: IngestRequest):
    """
    Trigger ingestion of a corpus directory.
    Body: {"corpus": "my_manuals", "reset": false}
    The reply comes when the ingest is done. Questions are answered meanwhile.
    """
    from app import ingest

    corpus_dir = ingest.source_folder(request.corpus)
    collection_name = ingest.collection_for(request.corpus)
    count = ingest.ingest_corpus(corpus_dir, collection_name, reset=request.reset)
    return {"collection": collection_name, "vectors": count, "status": "ok"}


@app.get("/health")
def health(request: Request = None, deep: bool = False):
    """
    Say that Proofcrow is up. With ?deep=true, also check everything an answer
    needs, list what is wrong, and say what goes to servers on the internet.
    """
    if not deep:
        up = {"status": "ok", "service": "local-rag", "product": "proofcrow"}
        # So that "proofcrow stop" on this computer knows which one to stop
        return up | {"process": os.getpid()} if access.is_this_computer(request.client.host if request and request.client else None) else up
    problems = _problems()
    return {
        "status": "degraded" if problems else "ok", "service": "local-rag", "product": "proofcrow", "problems": problems,
        "leaves_this_network": outside.what_leaves(), "offline": OFFLINE,
    }
