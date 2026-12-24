"""
app/embedder.py
Turns text into vectors through Ollama, and says clearly when it can't.
"""

import httpx

from app.errors import RavenError
from config.settings import EMBED_MODEL, OLLAMA_BASE_URL

TIMEOUT = httpx.Timeout(300, connect=5)  # loading a model the first time can take minutes


class Embedder:
    """The embedding model in Ollama."""

    def __init__(self, name: str = EMBED_MODEL) -> None:
        self.name = name

    def embed(self, texts: list[str]) -> list[list[float]]:
        """A vector for every text."""
        try:
            reply = httpx.post(f"{OLLAMA_BASE_URL}/api/embed", timeout=TIMEOUT,
                               json={"model": self.name, "input": texts})
            if reply.is_error:
                raise _explain(self.name, reply)
            vectors = reply.json()["embeddings"]
        except (httpx.HTTPError, httpx.InvalidURL) as error:
            raise _not_answering() from error
        except (ValueError, KeyError, TypeError) as error:
            raise RavenError("Ollama gave an answer that isn't a list of vectors.", 502, "embedder_error") from error
        if len(vectors) != len(texts):
            raise RavenError(f"Ollama gave {len(vectors)} vectors for {len(texts)} texts.", 502, "embedder_error")
        return vectors


def _not_answering() -> RavenError:
    return RavenError(
        f"Ollama isn't answering at {OLLAMA_BASE_URL}, so Raven can't search. Start Ollama, or correct "
        "OLLAMA_BASE_URL in config/settings.py.",
        status=503, code="embedder_down",
    )


def _missing(name: str) -> RavenError:
    return RavenError(
        f"Ollama doesn't have the model '{name}'. Get it with: ollama pull {name}",
        status=503, code="embedder_missing",
    )


def _explain(name: str, reply: httpx.Response) -> RavenError:
    if reply.status_code == 404:
        return _missing(name)
    try:
        reason = reply.json()["error"]
    except (ValueError, KeyError, TypeError):
        reason = reply.text[:200]
    return RavenError(f"Ollama reported an error ({reply.status_code}): {reason}", status=502, code="embedder_error")


def get_embedder() -> Embedder:
    return Embedder()


def check() -> str | None:
    """Return what is wrong with Ollama, or None when it is ready."""
    try:
        reply = httpx.get(f"{OLLAMA_BASE_URL}/api/tags", timeout=5)
        names = {model["model"] for model in reply.raise_for_status().json()["models"]}
    except (httpx.HTTPError, httpx.InvalidURL, ValueError, KeyError, TypeError):
        return _not_answering().message
    if EMBED_MODEL not in names and f"{EMBED_MODEL}:latest" not in names:
        return _missing(EMBED_MODEL).message
    return None
