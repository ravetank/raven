"""
config/settings.py
What Raven can be told, with the usual values. Don't change them here, because
a new version of Raven replaces this file. Your own values go in settings.toml
in the data folder, one to a line, such as ANSWER_MODEL = "qwen3".
"""

import os
from pathlib import Path

from config import own

# ── Paths ──────────────────────────────────────────────────────────────────────
BASE_DIR        = Path(__file__).resolve().parent.parent
# Your documents, collections and settings. An installed Raven keeps them outside its own folder
DATA_DIR        = Path(os.environ.get("RAVEN_HOME") or BASE_DIR / "data").resolve()
RAW_DIR         = DATA_DIR / "raw"

# ── Embedder: turns text into numbers that say what it means ───────────────────
# After another EMBED_MODEL or EMBED_TEXT_FORMAT, ingest every folder again.
EMBED_MODEL           = "embeddinggemma-2:270m"
OLLAMA_BASE_URL       = "http://localhost:11434"
# Any server that speaks the OpenAI language instead of Ollama, such as
# "http://localhost:8080/v1" for llama.cpp, vLLM, LM Studio or TabbyAPI.
EMBED_SERVER_URL      = ""
EMBED_API_KEY         = os.environ.get("RAVEN_EMBED_KEY", "")
# What the model wants around a question and a passage, such as "query: {text}".
# Empty means that Raven goes by the model's name, see app/embedder.py.
EMBED_QUESTION_FORMAT = ""
EMBED_TEXT_FORMAT     = ""

# ── Reranker: reads the question with each passage found, and sorts them ───────
RERANKER_MODEL      = "hindsight-ai/hs-rerank-1"   # empty leaves it out
RERANKER_MAX_LENGTH = 1024      # tokens of the question and the passage together. A model that reads less gets less
RERANKER_DEVICE     = ""        # empty means the graphics card with the most room, such as "cuda:1", and "cpu" the processor
# A server with a rerank address, such as "http://localhost:8080/v1" for llama.cpp.
# Empty means that Raven runs the reranker itself.
RERANKER_SERVER_URL = ""
RERANKER_API_KEY    = os.environ.get("RAVEN_RERANKER_KEY", "")

# ── Answer checker ─────────────────────────────────────────────────────────────
# Reads every answer again, and names the sentences that the documents don't clearly support
CHECK_ANSWERS       = True
CHECKER_MODEL       = "Horizon-Labs/hallucination-guard-base"  # empty only looks for numbers and names that stand nowhere
CHECKER_DEVICE      = ""        # empty means the graphics card with the most room, "cpu" the processor
CHECKER_LIMIT       = 0.07      # from 0 to 1. Higher marks more sentences, and more of them wrongly

# ── The model that writes the answers ──────────────────────────────────────────
# Any server that speaks the OpenAI language. For example:
#   TabbyAPI "http://localhost:5000/v1"      llama.cpp "http://localhost:8080/v1"
#   vLLM     "http://localhost:8000/v1"      Ollama    "http://localhost:11434/v1"
#   OpenAI   "https://api.openai.com/v1"     Gemini    "https://generativelanguage.googleapis.com/v1beta/openai"
#   Claude   "https://api.anthropic.com"     OpenRouter "https://openrouter.ai/api/v1"
# A service on the internet gets your questions and the passages that fit them.
ANSWER_SERVER_URL   = "http://localhost:11434/v1"
# Better kept in the environment as RAVEN_ANSWER_KEY
ANSWER_API_KEY      = os.environ.get("RAVEN_ANSWER_KEY", "")
# The model's name on that server. Empty means the first one it lists, which is right for
# TabbyAPI, llama.cpp and vLLM, because they serve the one that is loaded.
ANSWER_MODEL        = ""
ANSWER_OPTIONS      = {}                # anything else the server takes, such as {"reasoning_effort": "low"}

# ── Reading PDFs and pictures ──────────────────────────────────────────────────
# Who reads scanned pages. "auto" uses PaddleOCR-VL where there is a graphics card or
# a server for it, and the small reader that runs anywhere otherwise. "paddleocr-vl"
# and "built-in" choose one.
SCAN_READER         = "auto"
SCAN_MODEL          = "PaddlePaddle/PaddleOCR-VL-1.8"
# The exact version that was tested. For another model, name its version here or "main".
SCAN_MODEL_REVISION = "7ce6ff8e4aac449e61f6086641912161b09216ae"
SCAN_DPI            = 200           # how sharp pages are drawn before reading. Small print may need 300
SCAN_SERVER_URL     = ""            # such as "http://localhost:8080/v1", to run it on llama.cpp or vLLM
SCAN_API_KEY        = os.environ.get("RAVEN_SCAN_KEY", "")
# The graphics card for all of this, such as "cuda:1". Empty means the one with the most room.
READING_DEVICE      = os.environ.get("TORCH_DEVICE", "")

# ── Collections ────────────────────────────────────────────────────────────────
# The collection for a question that names none. Empty means all of them together
DEFAULT_COLLECTION  = ""

# ── Retrieval ──────────────────────────────────────────────────────────────────
DENSE_TOP_K         = 30    # candidates from vector search
SPARSE_TOP_K        = 30    # candidates from BM25. The reranker reads as many as the larger of the two
RERANK_TOP_N        = 10    # final chunks after cross-encoder rerank
# How much closeness in meaning and matching words count beside the reranker. 0 leaves all to it.
# "raven tune COLLECTION" finds out what suits a collection of yours.
MEANING_WEIGHT      = 3.2
WORDS_WEIGHT        = 1.6
CHUNK_SIZE          = 400   # tokens in a passage. With its title and headings it has to fit RERANKER_MAX_LENGTH
CHUNK_OVERLAP       = 60    # tokens a passage has in common with the one before
# Lets the answering model describe every passage, so that it is found by what it is about.
# It takes one request per passage during an ingest, which can be hours.
PASSAGE_NOTES       = False
NOTES_READ_TOKENS   = 6000  # how much of the document it reads for that
NOTES_AT_ONCE       = 4     # requests at the same time
CONTEXT_MAX_TOKENS  = 8000  # what the model gets to read: the best passages first, then what stands around them

# ── Connecting facts ───────────────────────────────────────────────────────────
# Facts from different documents, each with its date and version, for questions that no
# single passage answers. They are collected with: uv run python -m app.facts
CONNECT_FACTS       = True   # use them where they have been collected
FACTS_MAX_TOKENS    = 1500   # of CONTEXT_MAX_TOKENS, for facts from documents the model doesn't read anyway
FACTS_AT_ONCE       = 4      # passages read at the same time
# The model that reads the documents. Empty means the one that writes the answers.
FACTS_SERVER_URL    = ""
FACTS_API_KEY       = os.environ.get("RAVEN_FACTS_KEY", "")
FACTS_MODEL         = ""
FACTS_OPTIONS       = {}

# ── Guided search ──────────────────────────────────────────────────────────────
# Before it answers, the model says what is missing in the passages that were found, and
# Raven searches for that. It takes one short request more, and helps where an answer
# is spread over several documents.
GUIDED_SEARCH       = True
GUIDED_ROUNDS       = 3      # times it may look again
GUIDED_SEARCHES     = 3      # searches each time

# ── Research on the web ────────────────────────────────────────────────────────
# Finds sources for what you want to know: uv run python -m app.research "your question"
# The search service: "tavily", "exa", "brave", "searxng", or "" for none. Without one, Raven
# only follows links from the pages you give it.
SEARCH_SERVICE      = ""
SEARCH_API_KEY      = os.environ.get("RAVEN_SEARCH_KEY", "")
SEARCH_SERVER_URL   = ""      # where your own SearXNG runs, such as "http://localhost:8888"
SEARCH_PRICE        = None    # dollars for one search, if yours differs from the usual price
RESEARCH_LIMIT      = 0.25    # dollars that one piece of research may cost. Raven stops before it
RESEARCH_SEARCHES   = 12      # searches at most
RESEARCH_PAGES      = 60      # pages read at most
RESEARCH_DELAY      = 2.0     # seconds between two pages of the same site, or more if the site asks for it
RESEARCH_AT_ONCE    = 4       # pages that the model reads at the same time
RESEARCH_TIMEOUT    = 30      # seconds that a site may take
RESEARCH_LANGUAGES  = "en"    # of the pages you can read, such as "en,de"
RESEARCH_WITHOUT    = []      # sites that are never searched or read, such as ["example.com"]
RESEARCH_CONTACT    = ""      # an address or web page where sites can reach you, if you want to give one
# The model that plans it. Empty means the one that writes the answers.
RESEARCH_SERVER_URL = ""
RESEARCH_API_KEY    = os.environ.get("RAVEN_RESEARCH_KEY", "")
RESEARCH_MODEL      = ""
RESEARCH_OPTIONS    = {}
# What a million tokens cost, read and written, so that a paid model counts towards RESEARCH_LIMIT
RESEARCH_MODEL_PRICE = (0.0, 0.0)

# ── FastAPI service ────────────────────────────────────────────────────────────
# Only programs on this computer can reach Raven. "0.0.0.0" opens it to the network,
# and Raven then asks for a key. RAVEN_HOST sets this without changing the file.
API_HOST            = os.environ.get("RAVEN_HOST", "127.0.0.1")
API_PORT            = 8765          # chosen to avoid conflicts with TabbyAPI/Ollama
# Your own key, which is then always asked for. Without one, Raven makes a key for the
# network and keeps it in data/api_key. Set RAVEN_API_KEY rather than writing it down.
API_KEY             = os.environ.get("RAVEN_API_KEY", "")
# How other devices reach Raven, such as "http://192.168.1.20:8765". Links to your own
# documents start with it. Empty means that they are only opened on this computer.
PUBLIC_ADDRESS      = os.environ.get("RAVEN_PUBLIC_ADDRESS", "")
# Websites that may use Raven from a browser, such as "https://chat.example.com".
# Pages served by this computer always may.
ALLOWED_ORIGINS     = []
# Folders outside data/raw that links inside it may lead to.
ALLOWED_FOLDERS     = []

# Questions that a collection had no answer to are kept on this computer, to show what is missing in it
REMEMBER_UNANSWERED = True

# ── Offline mode ───────────────────────────────────────────────────────────────
# Raven then opens no connection to the internet at all. Your own network still works. The models have to be
# on this computer already. RAVEN_OFFLINE=1 turns it on for one run.
OFFLINE             = os.environ.get("RAVEN_OFFLINE", "").lower() in ("1", "true", "yes", "on")

# ── Generation parameters ──────────────────────────────────────────────────────
MAX_NEW_TOKENS      = 4096
TEMPERATURE         = 0.2           # low for factual RAG answers
HISTORY_MAX_TOKENS  = 4000          # earlier turns sent with a question, newest kept
LIST_SOURCES        = True          # end an answer with a list of its sources, and link its numbers to them
# An answer only links to addresses that stand in your documents or in the conversation, and it never loads a
# picture. So a document that talks the model into something can't send anything away. True lets the model
# link to addresses of its own too, for a collection in which you trust every word.
UNKNOWN_LINKS       = False
MODEL_TIMEOUT       = 300           # seconds to wait for the model server to say something
SYSTEM_PROMPT       = """You are an expert technical assistant with deep knowledge \
of the ingested documentation corpus.

Answer questions based on the provided context excerpts. When answering:
- Be thorough and complete. Never truncate a response mid-sentence or mid-block.
- If producing code, modules, or structured output, output them in full.
- If the context does not contain enough information to answer fully, say so \
explicitly and indicate what additional documentation would be needed.
- Do not hallucinate. If you do not know, say so."""

OWN_FILE            = DATA_DIR / "settings.toml"
try:
    own.apply(globals(), OWN_FILE)
except own.WrongSetting as wrong:
    raise SystemExit(str(wrong)) from None
