"""
app/embedder.py
Turns text into vectors through Ollama, and says clearly when it can't.
"""

import httpx
import ollama
from llama_index.embeddings.ollama import OllamaEmbedding

from app.errors import RavenError
from config.settings import EMBED_MODEL, OLLAMA_BASE_URL


def _explain(error: Exception) -> RavenError:
    if isinstance(error, ollama.ResponseError):
        if error.status_code == 404:
            return RavenError(
                f"Ollama doesn't have the model '{EMBED_MODEL}'. Get it with: ollama pull {EMBED_MODEL}",
                status=503, code="embedder_missing",
            )
        return RavenError(
            f"Ollama reported an error ({error.status_code}): {error.error}",
            status=502, code="embedder_error",
        )
    return RavenError(
        f"Ollama isn't answering at {OLLAMA_BASE_URL}, so Raven can't search. Start Ollama, or correct "
        "OLLAMA_BASE_URL in config/settings.py.",
        status=503, code="embedder_down",
    )


class Embedder(OllamaEmbedding):
    """LlamaIndex's Ollama embedder, with failures a person can act on."""

    def get_general_text_embedding(self, texts: str) -> list[float]:
        try:
            return super().get_general_text_embedding(texts)
        except (ollama.ResponseError, httpx.HTTPError, ConnectionError) as error:
            raise _explain(error) from error

    def get_general_text_embeddings(self, texts: list[str]) -> list[list[float]]:
        try:
            return super().get_general_text_embeddings(texts)
        except (ollama.ResponseError, httpx.HTTPError, ConnectionError) as error:
            raise _explain(error) from error


def get_embedder() -> Embedder:
    return Embedder(model_name=EMBED_MODEL, base_url=OLLAMA_BASE_URL)


def check() -> str | None:
    """Return what is wrong with Ollama, or None when it is ready."""
    try:
        names = {model.model for model in ollama.Client(host=OLLAMA_BASE_URL, timeout=5).list().models}
    except (ollama.ResponseError, httpx.HTTPError, ConnectionError) as error:
        return _explain(error).message
    if EMBED_MODEL not in names and f"{EMBED_MODEL}:latest" not in names:
        return _explain(ollama.ResponseError("not found", 404)).message
    return None
