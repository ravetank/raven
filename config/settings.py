"""
config/settings.py
What Proofcrow can be told, with the usual values. Don't change them here, because
a new version of Proofcrow replaces this file. Your own values go in settings.toml
in the data folder, one to a line, such as ANSWER_MODEL = "qwen3".
"""

import os
from pathlib import Path

from config import own

# ── Paths ──────────────────────────────────────────────────────────────────────
BASE_DIR        = Path(__file__).resolve().parent.parent
# Your documents, collections and settings. An installed Proofcrow keeps them outside its own folder
DATA_DIR        = Path(os.environ.get("PROOFCROW_HOME") or BASE_DIR / "data").resolve()
RAW_DIR         = DATA_DIR / "raw"

# The lines above each setting are its explanation in the handbook, in "proofcrow set NAME" and in the app.

# ── The model that searches ────────────────────────────────────────────────────

# The embedder, which turns text into numbers that say what it means. Vectors of two embedders can't be compared,
# so after a change every folder has to be ingested again.
EMBED_MODEL           = "embeddinggemma-2:270m"
# Where Ollama runs. It serves the embedder, unless EMBED_SERVER_URL names another server.
OLLAMA_BASE_URL       = "http://localhost:11434"
# Another server for the embedder than Ollama: any that speaks the OpenAI language, such as "http://localhost:8080/v1"
# for llama.cpp, vLLM, LM Studio or TabbyAPI.
EMBED_SERVER_URL      = ""
# The key of that server, if it wants one.
EMBED_API_KEY         = os.environ.get("PROOFCROW_EMBED_KEY", "")
# What the embedder wants around a question, such as "query: {text}". Empty means that Proofcrow goes by the model's name,
# and it knows the usual ones.
EMBED_QUESTION_FORMAT = ""
# The same for a passage, such as "passage: {text}". After a change every folder has to be ingested again.
EMBED_TEXT_FORMAT     = ""

# ── The model that sorts what was found ────────────────────────────────────────

# The reranker, which reads the question together with each passage and puts the best first. Empty leaves it out.
RERANKER_MODEL      = "hindsight-ai/hs-rerank-1"
# Tokens of a question and a passage together. A model that can read less gets less.
RERANKER_MAX_LENGTH = 1024
# The graphics card it runs on, such as "cuda:1", or "cpu" for the processor. Empty means the card with the most room.
RERANKER_DEVICE     = ""
# A server with a rerank address, such as "http://localhost:8080/v1" for llama.cpp. Empty means that Proofcrow runs the
# reranker itself.
RERANKER_SERVER_URL = ""
# The key of that server, if it wants one.
RERANKER_API_KEY    = os.environ.get("PROOFCROW_RERANKER_KEY", "")

# ── The model that writes the answers ──────────────────────────────────────────

# The server of the model that writes: any that speaks the OpenAI language, or Claude. TabbyAPI is usually at
# "http://localhost:5000/v1", llama.cpp at "http://localhost:8080/v1", vLLM at "http://localhost:8000/v1", LM Studio at
# "http://localhost:1234/v1". On the internet there are "https://api.openai.com/v1", "https://openrouter.ai/api/v1",
# "https://generativelanguage.googleapis.com/v1beta/openai" and "https://api.anthropic.com". A service on the internet gets
# your questions and the passages that fit them.
ANSWER_SERVER_URL   = "http://localhost:11434/v1"
# The key of that server, if it wants one. It is safer in the environment than in a file.
ANSWER_API_KEY      = os.environ.get("PROOFCROW_ANSWER_KEY", "")
# The model's name on that server. Empty means the first one it lists, which is right for TabbyAPI, llama.cpp and vLLM,
# because they serve the one that is loaded.
ANSWER_MODEL        = ""
# Anything else the server takes, such as {"reasoning_effort": "low"}.
ANSWER_OPTIONS      = {}
# The longest answer, in tokens. A chat app's own limit wins over this one.
MAX_NEW_TOKENS      = 4096
# How freely the model chooses its words, from 0 to about 1. Low keeps it close to the documents. A chat app's own value
# wins over this one.
TEMPERATURE         = 0.2
# Tokens of the earlier conversation that are sent with a question, the newest first.
HISTORY_MAX_TOKENS  = 4000
# Seconds to wait for the model server to say something. Loading a large model takes a while.
MODEL_TIMEOUT       = 300
# What the model is told before every question. A chat app's own system prompt is added after it.
SYSTEM_PROMPT       = """You answer questions from someone's own collection of documents, \
of which you get the excerpts that fit.

When answering:
- Be thorough and complete. Never truncate a response mid-sentence or mid-block.
- If producing code, modules, or structured output, output them in full.
- If the context does not contain enough information to answer fully, say so \
explicitly and indicate what additional documentation would be needed.
- Do not hallucinate. If you do not know, say so."""

# ── How answers look ───────────────────────────────────────────────────────────

# Make the numbers in an answer links to the places they stand for, and list its sources under it.
LIST_SOURCES        = True
# Small models often forget to say where something stands. Then Proofcrow adds the number itself, behind each sentence that one
# place in your documents surely says too. Turn it off to see only what the model named.
ADD_CITATIONS       = True
# Let answers link to addresses that stand neither in your documents nor in the conversation. That is off, so that a
# document that talks the model into something can't send anything away. Turn it on only for documents in which you trust
# every word. Pictures never load, either way.
UNKNOWN_LINKS       = False
# Read every answer again, and name the sentences that the documents don't clearly support.
CHECK_ANSWERS       = True
# The model that does so. Empty only looks for numbers and names that stand nowhere, which takes no time.
CHECKER_MODEL       = "Horizon-Labs/hallucination-guard-base"
# The graphics card it runs on, such as "cuda:1", or "cpu" for the processor. Empty means the card with the most room.
CHECKER_DEVICE      = ""
# How easily a sentence is doubted, from 0 to 1. Higher marks more sentences, and more of them wrongly.
CHECKER_LIMIT       = 0.07

# ── Searching ──────────────────────────────────────────────────────────────────

# The collection for a question that names none. Empty means all of them together.
DEFAULT_COLLECTION  = ""
# Passages that the search by meaning brings.
DENSE_TOP_K         = 30
# Passages that the search by words brings. The reranker reads as many as the larger of the two.
SPARSE_TOP_K        = 30
# The best passages that go on to the model.
RERANK_TOP_N        = 10
# How much closeness in meaning counts beside the reranker. 0 leaves the order to the reranker. "proofcrow tune COLLECTION"
# finds out what suits a collection of yours.
MEANING_WEIGHT      = 3.2
# How much matching words count beside the reranker.
WORDS_WEIGHT        = 1.6
# Tokens of documents that the model gets to read: the best passages first, then what stands around them. More takes
# longer, and the model has to be able to read that much.
CONTEXT_MAX_TOKENS  = 8000
# Let the model say what is missing in what was found, and search for that before it answers. It takes one short request
# more, and helps where an answer is spread over several documents.
GUIDED_SEARCH       = True
# How many times it may look again.
GUIDED_ROUNDS       = 3
# How many searches it may ask for each time.
GUIDED_SEARCHES     = 3
# Keep the questions that a collection had no answer to, on this computer only. The gap finder uses them to show what is
# missing.
REMEMBER_UNANSWERED = True
# Keep the questions that you ask in Proofcrow's own app, with their answers, on this computer only, so that you can go back to
# them.
REMEMBER_CONVERSATIONS = True

# ── Reading documents ──────────────────────────────────────────────────────────

# Tokens in a passage. With its title and headings it has to fit RERANKER_MAX_LENGTH. After a change, ingest every folder
# again.
CHUNK_SIZE          = 400
# Tokens that a passage has in common with the one before it.
CHUNK_OVERLAP       = 60
# Let the model describe every passage, so that it is also found by what it is about. That is one request for each
# passage, which can take hours.
PASSAGE_NOTES       = False
# Tokens of the document that it reads for that.
NOTES_READ_TOKENS   = 6000
# Such requests at the same time.
NOTES_AT_ONCE       = 4
# Who reads scanned pages. "auto" takes PaddleOCR-VL where there is a graphics card or a server for it, and otherwise the
# small reader that runs anywhere. "paddleocr-vl" and "built-in" choose one of them.
SCAN_READER         = "auto"
# The model that reads scans.
SCAN_MODEL          = "PaddlePaddle/PaddleOCR-VL-1.8"
# The exact version of it, which was tested with Proofcrow. For another model, name its version, or "main".
SCAN_MODEL_REVISION = "7ce6ff8e4aac449e61f6086641912161b09216ae"
# How sharp a page is drawn before it is read, in dots per inch. Small print may need 300.
SCAN_DPI            = 200
# A server that runs the model for scans, such as "http://localhost:8080/v1" for llama.cpp or vLLM. Empty means that
# Proofcrow runs it itself.
SCAN_SERVER_URL     = ""
# The key of that server, if it wants one.
SCAN_API_KEY        = os.environ.get("PROOFCROW_SCAN_KEY", "")
# The graphics card for reading pages, such as "cuda:1". Empty means the one with the most room.
READING_DEVICE      = os.environ.get("TORCH_DEVICE", "")
# Folders outside Proofcrow's own data that links in it may lead to.
ALLOWED_FOLDERS     = []

# ── Connecting facts ───────────────────────────────────────────────────────────

# Use facts from several documents, each with its date and version, for questions that no single passage answers. They
# are there once they were collected with "proofcrow facts".
CONNECT_FACTS       = True
# How many of CONTEXT_MAX_TOKENS go to facts from documents that the model doesn't read anyway.
FACTS_MAX_TOKENS    = 1500
# Passages that are read for facts at the same time.
FACTS_AT_ONCE       = 4
# The server of the model that collects them. Empty means the one that writes the answers.
FACTS_SERVER_URL    = ""
# The key of that server, if it wants one.
FACTS_API_KEY       = os.environ.get("PROOFCROW_FACTS_KEY", "")
# The model's name on that server.
FACTS_MODEL         = ""
# Anything else that server takes.
FACTS_OPTIONS       = {}

# ── Research on the web ────────────────────────────────────────────────────────

# Who searches the web for "proofcrow research": "tavily", "exa", "brave", "searxng", or "" for nobody. Without one, Proofcrow only
# follows links from the pages you give it.
SEARCH_SERVICE      = ""
# Your key for that service.
SEARCH_API_KEY      = os.environ.get("PROOFCROW_SEARCH_KEY", "")
# Where your own SearXNG runs, such as "http://localhost:8888".
SEARCH_SERVER_URL   = ""
# Dollars for one search, if yours differs from the usual price of the service.
SEARCH_PRICE        = None
# Dollars that one piece of research may cost. Proofcrow stops before it.
RESEARCH_LIMIT      = 0.25
# Searches for one piece of research, at most.
RESEARCH_SEARCHES   = 12
# Pages read for one piece of research, at most.
RESEARCH_PAGES      = 60
# Seconds between two pages of the same site, or more if the site asks for it.
RESEARCH_DELAY      = 2.0
# Pages that the model reads at the same time.
RESEARCH_AT_ONCE    = 4
# Seconds that a site may take to answer.
RESEARCH_TIMEOUT    = 30
# The languages of the pages you can read, such as "en,de".
RESEARCH_LANGUAGES  = "en"
# Sites that are never searched or read, such as ["example.com"].
RESEARCH_WITHOUT    = []
# An address or web page where sites can reach you, if you want to give one. Every site that Proofcrow reads sees it.
RESEARCH_CONTACT    = ""
# The server of the model that plans the research and reads the pages. Empty means the one that writes the answers.
RESEARCH_SERVER_URL = ""
# The key of that server, if it wants one.
RESEARCH_API_KEY    = os.environ.get("PROOFCROW_RESEARCH_KEY", "")
# The model's name on that server.
RESEARCH_MODEL      = ""
# Anything else that server takes.
RESEARCH_OPTIONS    = {}
# Dollars for a million tokens, read and written, so that a paid model counts towards RESEARCH_LIMIT too.
RESEARCH_MODEL_PRICE = (0.0, 0.0)

# ── Who can reach Proofcrow ────────────────────────────────────────────────────────

# Only this computer with "127.0.0.1", or your whole network with "0.0.0.0". Then Proofcrow asks other devices for a key, which
# is in the file api_key in its data folder.
API_HOST            = os.environ.get("PROOFCROW_HOST", "127.0.0.1")
# The port it answers on.
API_PORT            = 8765
# A key of your own, which every program then has to send. Without one, Proofcrow makes a key for the network and keeps it in
# the file api_key in its data folder. It is safer in the environment than in a file.
API_KEY             = os.environ.get("PROOFCROW_API_KEY", "")
# How other devices reach Proofcrow, such as "http://192.168.1.20:8765". Links to your own documents begin with it. Empty means
# that they only open on this computer.
PUBLIC_ADDRESS      = os.environ.get("PROOFCROW_PUBLIC_ADDRESS", "")
# Websites that may use Proofcrow from a browser, such as ["https://chat.example.com"]. Pages that this computer serves always
# may.
ALLOWED_ORIGINS     = []
# Open no connection to the internet at all. Your own network still works, and the models have to be on this computer
# already.
OFFLINE             = os.environ.get("PROOFCROW_OFFLINE", "").lower() in ("1", "true", "yes", "on")
# Go on when its own window closes, so that chat apps, assistants and your other devices still reach it. Off, it stops with
# the window if the window started it.
KEEP_RUNNING        = False

OWN_FILE            = DATA_DIR / "settings.toml"
try:
    own.apply(globals(), OWN_FILE)
except own.WrongSetting as wrong:
    raise SystemExit(str(wrong)) from None
