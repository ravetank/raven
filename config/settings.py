from pathlib import Path

# ── Paths ──────────────────────────────────────────────────────────────────────
BASE_DIR        = Path(__file__).resolve().parent.parent
DATA_DIR        = BASE_DIR / "data"
RAW_DIR         = DATA_DIR / "raw"
CHROMA_DIR      = DATA_DIR / "chroma"

# ── Ollama ─────────────────────────────────────────────────────────────────────
OLLAMA_BASE_URL     = "http://localhost:11434"
EMBED_MODEL         = "qwen3-embedding:0.6b"
EMBED_DIM           = 1024

# ── Reranker ───────────────────────────────────────────────────────────────────
RERANKER_MODEL      = "cross-encoder/ms-marco-MiniLM-L-6-v2"
RERANKER_VIA_OLLAMA = False
RERANKER_MAX_LENGTH = 512
RERANKER_DEVICE     = "cuda:1"

# ── TabbyAPI (generation) ──────────────────────────────────────────────────────
TABBY_BASE_URL = "http://172.23.64.1:5000/v1"
TABBY_API_KEY       = "TabbyAdminKey"           # TabbyAPI default key
GENERATION_MODEL    = "mistral-small"           # display name only, TabbyAPI serves whatever is loaded

# ── ChromaDB ───────────────────────────────────────────────────────────────────
CHROMA_HOST         = None              # None = local persistent mode
CHROMA_PORT         = None
DEFAULT_COLLECTION  = "risuai_docs"

# ── Retrieval ──────────────────────────────────────────────────────────────────
DENSE_TOP_K         = 20    # candidates from vector search
SPARSE_TOP_K        = 20    # candidates from BM25
RERANK_TOP_N        = 10    # final chunks after cross-encoder rerank
CHUNK_SIZE          = 1000  # tokens
CHUNK_OVERLAP       = 150   # tokens

# ── Cross-encoder re-ranker ────────────────────────────────────────────────────

# ── FastAPI service ────────────────────────────────────────────────────────────
API_HOST            = "0.0.0.0"
API_PORT            = 8765          # chosen to avoid conflicts with TabbyAPI/Ollama

# ── Generation parameters ──────────────────────────────────────────────────────
MAX_NEW_TOKENS      = 4096
TEMPERATURE         = 0.2           # low for factual RAG answers
HISTORY_MAX_TOKENS  = 4000          # earlier turns sent with a question, newest kept
MODEL_TIMEOUT       = 300           # seconds to wait for the model server to say something
SYSTEM_PROMPT       = """You are an expert technical assistant with deep knowledge \
of the ingested documentation corpus.

Answer questions based on the provided context excerpts. When answering:
- Be thorough and complete. Never truncate a response mid-sentence or mid-block.
- If producing code, modules, or structured output, output them in full.
- Cite the source section when relevant (e.g. "per the Architecture page...").
- If the context does not contain enough information to answer fully, say so \
explicitly and indicate what additional documentation would be needed.
- Do not hallucinate. If you do not know, say so."""