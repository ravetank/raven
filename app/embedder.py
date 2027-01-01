"""
app/embedder.py
Turns text into vectors, through Ollama or any server that speaks the OpenAI
language, and says clearly when it can't.

Most embedders were trained with a few fixed words in front of a question, and
some also in front of a passage. Leaving them out costs accuracy, and no server
adds them by itself. Proofcrow knows them for the usual models. For any other one
they can be set in settings.toml.
"""

import httpx

from app import offline
from app.errors import ProofcrowError
from config.settings import (
    EMBED_API_KEY, EMBED_MODEL, EMBED_QUESTION_FORMAT, EMBED_SERVER_URL, EMBED_TEXT_FORMAT, OLLAMA_BASE_URL,
)

TIMEOUT = httpx.Timeout(300, connect=5)  # loading a model the first time can take minutes

_ASK = "Instruct: Given a web search query, retrieve relevant passages that answer the query\nQuery:"
_REPRESENT = "Represent this sentence for searching relevant passages: "
# What stands in a model's name, and what it wants around a question and around a
# passage. From the models' own pages. The first one that fits counts.
FORMATS = [
    ("qwen3-embedding", _ASK + "{text}", "{text}"),
    ("harrier", _ASK + " {text}", "{text}"),
    ("embeddinggemma", "task: search result | query: {text}", "title: none | text: {text}"),
    ("nomic-embed", "search_query: {text}", "search_document: {text}"),
    ("arctic-embed2", "query: {text}", "{text}"),
    ("arctic-embed-l-v2", "query: {text}", "{text}"),
    ("arctic-embed-m-v2", "query: {text}", "{text}"),
    ("arctic-embed", _REPRESENT + "{text}", "{text}"),
    ("mxbai-embed-large", _REPRESENT + "{text}", "{text}"),
    ("bge-m3", "{text}", "{text}"),
    ("bge-", _REPRESENT + "{text}", "{text}"),
    ("denseon", "query: {text}", "document: {text}"),
    ("e5-", "query: {text}", "passage: {text}"),
]


def formats_for(model: str) -> tuple[str, str]:
    """What goes around a question and around a passage for this model."""
    name = model.lower().replace("_", "-")
    question, text = next(((q, t) for part, q, t in FORMATS if part in name), ("{text}", "{text}"))
    return EMBED_QUESTION_FORMAT or question, EMBED_TEXT_FORMAT or text


class Embedder:
    """The embedding model on its server."""

    def __init__(self, name: str = EMBED_MODEL) -> None:
        self.name = name
        self.question_format, self.text_format = formats_for(name)

    def questions(self, texts: list[str]) -> list[list[float]]:
        """A vector for every question."""
        return self._embed([self.question_format.replace("{text}", text) for text in texts])

    def passages(self, texts: list[str]) -> list[list[float]]:
        """A vector for every passage."""
        return self._embed([self.text_format.replace("{text}", text) for text in texts])

    def _embed(self, texts: list[str]) -> list[list[float]]:
        url = f"{EMBED_SERVER_URL.rstrip('/')}/embeddings" if EMBED_SERVER_URL else f"{OLLAMA_BASE_URL}/api/embed"
        try:
            reply = httpx.post(url, timeout=TIMEOUT, headers=_key(), json={"model": self.name, "input": texts})
            if reply.is_error:
                raise _explain(self.name, reply)
            data = reply.json()
            if EMBED_SERVER_URL:
                vectors = [item["embedding"] for item in sorted(data["data"], key=lambda item: item["index"])]
            else:
                vectors = data["embeddings"]
        except (httpx.HTTPError, httpx.InvalidURL) as error:
            raise offline.why(error) or _not_answering() from error
        except (ValueError, KeyError, TypeError) as error:
            raise ProofcrowError(f"{_server()} gave an answer that isn't a list of vectors.", 502, "embedder_error") \
                from error
        if len(vectors) != len(texts):
            raise ProofcrowError(f"{_server()} gave {len(vectors)} vectors for {len(texts)} texts.", 502, "embedder_error")
        return vectors


def _server() -> str:
    return "The embedding server" if EMBED_SERVER_URL else "Ollama"


def _key() -> dict[str, str]:
    return {"Authorization": f"Bearer {EMBED_API_KEY}"} if EMBED_SERVER_URL and EMBED_API_KEY else {}


def _not_answering() -> ProofcrowError:
    if EMBED_SERVER_URL:
        way_out = f"The embedding server isn't answering at {EMBED_SERVER_URL}, so Proofcrow can't search. Start it, or " \
                  "correct EMBED_SERVER_URL in settings.toml."
    else:
        way_out = f"Ollama isn't answering at {OLLAMA_BASE_URL}, so Proofcrow can't search. Start Ollama, or correct " \
                  "OLLAMA_BASE_URL in settings.toml."
    return ProofcrowError(way_out, status=503, code="embedder_down")


def _missing(name: str) -> ProofcrowError:
    way_out = "Load it there, or correct EMBED_MODEL in settings.toml." if EMBED_SERVER_URL else \
        f"Get it with: ollama pull {name}"
    return ProofcrowError(f"{_server()} doesn't have the model '{name}'. {way_out}", status=503, code="embedder_missing")


def _explain(name: str, reply: httpx.Response) -> ProofcrowError:
    if reply.status_code == 404:
        return _missing(name)
    if reply.status_code in (401, 403):
        return ProofcrowError(
            f"{_server()} refused Proofcrow's key. Put the right one in the environment as PROOFCROW_EMBED_KEY.",
            status=502, code="embedder_key",
        )
    try:
        reason = reply.json()["error"]
        reason = reason["message"] if isinstance(reason, dict) else reason
    except (ValueError, KeyError, TypeError):
        reason = reply.text[:200]
    return ProofcrowError(f"{_server()} reported an error ({reply.status_code}): {reason}", status=502,
                      code="embedder_error")


def get_embedder() -> Embedder:
    return Embedder()


def check() -> str | None:
    """Return what is wrong with the embedder, or None when it is ready."""
    try:
        if EMBED_SERVER_URL:
            # These servers name their models in their own ways, so ask for a vector instead
            Embedder().questions(["ready?"])
            return None
        reply = httpx.get(f"{OLLAMA_BASE_URL}/api/tags", timeout=5)
        names = {model["model"] for model in reply.raise_for_status().json()["models"]}
    except ProofcrowError as error:
        return error.message
    except (httpx.HTTPError, httpx.InvalidURL, ValueError, KeyError, TypeError):
        return _not_answering().message
    if EMBED_MODEL not in names and f"{EMBED_MODEL}:latest" not in names:
        return _missing(EMBED_MODEL).message
    return None
