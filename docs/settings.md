# Settings

Your own settings are in `settings.toml` in Raven's data folder, one to a line:

```toml
ANSWER_MODEL = "qwen3.5:9b"
TEMPERATURE = 0.5
```

Change them there or with `raven set NAME VALUE`, and restart Raven. `raven set` shows the ones you changed, `raven set NAME`
explains one, and `raven set NAME --default` takes yours back. A line that Raven can't use stops it with a message that says what
is wrong. Where a setting can also come from the environment, that wins, so you can try something for one run.

This page is made from `config/settings.py` by `python -m tools.settings_page`.

## The model that searches

**`EMBED_MODEL`**, usually `"embeddinggemma-2:270m"`. The embedder, which turns text into numbers that say what it means. Vectors of two embedders can't be compared, so after a change every folder has to be ingested again.

**`OLLAMA_BASE_URL`**, usually `"http://localhost:11434"`. Where Ollama runs. It serves the embedder, unless EMBED_SERVER_URL names another server.

**`EMBED_SERVER_URL`**, usually empty. Another server for the embedder than Ollama: any that speaks the OpenAI language, such as "http://localhost:8080/v1" for llama.cpp, vLLM, LM Studio or TabbyAPI.

**`EMBED_API_KEY`**, usually empty. The key of that server, if it wants one. In the environment: `RAVEN_EMBED_KEY`.

**`EMBED_QUESTION_FORMAT`**, usually empty. What the embedder wants around a question, such as "query: {text}". Empty means that Raven goes by the model's name, and it knows the usual ones.

**`EMBED_TEXT_FORMAT`**, usually empty. The same for a passage, such as "passage: {text}". After a change every folder has to be ingested again.

## The model that sorts what was found

**`RERANKER_MODEL`**, usually `"hindsight-ai/hs-rerank-1"`. The reranker, which reads the question together with each passage and puts the best first. Empty leaves it out.

**`RERANKER_MAX_LENGTH`**, usually `1024`. Tokens of a question and a passage together. A model that can read less gets less.

**`RERANKER_DEVICE`**, usually empty. The graphics card it runs on, such as "cuda:1", or "cpu" for the processor. Empty means the card with the most room.

**`RERANKER_SERVER_URL`**, usually empty. A server with a rerank address, such as "http://localhost:8080/v1" for llama.cpp. Empty means that Raven runs the reranker itself.

**`RERANKER_API_KEY`**, usually empty. The key of that server, if it wants one. In the environment: `RAVEN_RERANKER_KEY`.

## The model that writes the answers

**`ANSWER_SERVER_URL`**, usually `"http://localhost:11434/v1"`. The server of the model that writes: any that speaks the OpenAI language, or Claude. TabbyAPI is usually at "http://localhost:5000/v1", llama.cpp at "http://localhost:8080/v1", vLLM at "http://localhost:8000/v1", LM Studio at "http://localhost:1234/v1". On the internet there are "https://api.openai.com/v1", "https://openrouter.ai/api/v1", "https://generativelanguage.googleapis.com/v1beta/openai" and "https://api.anthropic.com". A service on the internet gets your questions and the passages that fit them.

**`ANSWER_API_KEY`**, usually empty. The key of that server, if it wants one. It is safer in the environment than in a file. In the environment: `RAVEN_ANSWER_KEY`.

**`ANSWER_MODEL`**, usually empty. The model's name on that server. Empty means the first one it lists, which is right for TabbyAPI, llama.cpp and vLLM, because they serve the one that is loaded.

**`ANSWER_OPTIONS`**, usually `{}`. Anything else the server takes, such as {"reasoning_effort": "low"}.

**`MAX_NEW_TOKENS`**, usually `4096`. The longest answer, in tokens. A chat app's own limit wins over this one.

**`TEMPERATURE`**, usually `0.2`. How freely the model chooses its words, from 0 to about 1. Low keeps it close to the documents. A chat app's own value wins over this one.

**`HISTORY_MAX_TOKENS`**, usually `4000`. Tokens of the earlier conversation that are sent with a question, the newest first.

**`MODEL_TIMEOUT`**, usually `300`. Seconds to wait for the model server to say something. Loading a large model takes a while.

**`SYSTEM_PROMPT`**, usually a text of its own, see config/settings.py. What the model is told before every question. A chat app's own system prompt is added after it.

## How answers look

**`LIST_SOURCES`**, usually `true`. Make the numbers in an answer links to the places they stand for, and list its sources under it.

**`ADD_CITATIONS`**, usually `true`. Small models often forget to say where something stands. Then Raven adds the number itself, behind each sentence that one place in your documents surely says too. Turn it off to see only what the model named.

**`UNKNOWN_LINKS`**, usually `false`. Let answers link to addresses that stand neither in your documents nor in the conversation. That is off, so that a document that talks the model into something can't send anything away. Turn it on only for documents in which you trust every word. Pictures never load, either way.

**`CHECK_ANSWERS`**, usually `true`. Read every answer again, and name the sentences that the documents don't clearly support.

**`CHECKER_MODEL`**, usually `"Horizon-Labs/hallucination-guard-base"`. The model that does so. Empty only looks for numbers and names that stand nowhere, which takes no time.

**`CHECKER_DEVICE`**, usually empty. The graphics card it runs on, such as "cuda:1", or "cpu" for the processor. Empty means the card with the most room.

**`CHECKER_LIMIT`**, usually `0.07`. How easily a sentence is doubted, from 0 to 1. Higher marks more sentences, and more of them wrongly.

## Searching

**`DEFAULT_COLLECTION`**, usually empty. The collection for a question that names none. Empty means all of them together.

**`DENSE_TOP_K`**, usually `30`. Passages that the search by meaning brings.

**`SPARSE_TOP_K`**, usually `30`. Passages that the search by words brings. The reranker reads as many as the larger of the two.

**`RERANK_TOP_N`**, usually `10`. The best passages that go on to the model.

**`MEANING_WEIGHT`**, usually `3.2`. How much closeness in meaning counts beside the reranker. 0 leaves the order to the reranker. "raven tune COLLECTION" finds out what suits a collection of yours.

**`WORDS_WEIGHT`**, usually `1.6`. How much matching words count beside the reranker.

**`CONTEXT_MAX_TOKENS`**, usually `8000`. Tokens of documents that the model gets to read: the best passages first, then what stands around them. More takes longer, and the model has to be able to read that much.

**`GUIDED_SEARCH`**, usually `true`. Let the model say what is missing in what was found, and search for that before it answers. It takes one short request more, and helps where an answer is spread over several documents.

**`GUIDED_ROUNDS`**, usually `3`. How many times it may look again.

**`GUIDED_SEARCHES`**, usually `3`. How many searches it may ask for each time.

**`REMEMBER_UNANSWERED`**, usually `true`. Keep the questions that a collection had no answer to, on this computer only. The gap finder uses them to show what is missing.

**`REMEMBER_CONVERSATIONS`**, usually `true`. Keep the questions that you ask in Raven's own app, with their answers, on this computer only, so that you can go back to them.

## Reading documents

**`CHUNK_SIZE`**, usually `400`. Tokens in a passage. With its title and headings it has to fit RERANKER_MAX_LENGTH. After a change, ingest every folder again.

**`CHUNK_OVERLAP`**, usually `60`. Tokens that a passage has in common with the one before it.

**`PASSAGE_NOTES`**, usually `false`. Let the model describe every passage, so that it is also found by what it is about. That is one request for each passage, which can take hours.

**`NOTES_READ_TOKENS`**, usually `6000`. Tokens of the document that it reads for that.

**`NOTES_AT_ONCE`**, usually `4`. Such requests at the same time.

**`SCAN_READER`**, usually `"auto"`. Who reads scanned pages. "auto" takes PaddleOCR-VL where there is a graphics card or a server for it, and otherwise the small reader that runs anywhere. "paddleocr-vl" and "built-in" choose one of them.

**`SCAN_MODEL`**, usually `"PaddlePaddle/PaddleOCR-VL-1.8"`. The model that reads scans.

**`SCAN_MODEL_REVISION`**, usually `"7ce6ff8e4aac449e61f6086641912161b09216ae"`. The exact version of it, which was tested with Raven. For another model, name its version, or "main".

**`SCAN_DPI`**, usually `200`. How sharp a page is drawn before it is read, in dots per inch. Small print may need 300.

**`SCAN_SERVER_URL`**, usually empty. A server that runs the model for scans, such as "http://localhost:8080/v1" for llama.cpp or vLLM. Empty means that Raven runs it itself.

**`SCAN_API_KEY`**, usually empty. The key of that server, if it wants one. In the environment: `RAVEN_SCAN_KEY`.

**`READING_DEVICE`**, usually empty. The graphics card for reading pages, such as "cuda:1". Empty means the one with the most room. In the environment: `TORCH_DEVICE`.

**`ALLOWED_FOLDERS`**, usually `[]`. Folders outside Raven's own data that links in it may lead to.

## Connecting facts

**`CONNECT_FACTS`**, usually `true`. Use facts from several documents, each with its date and version, for questions that no single passage answers. They are there once they were collected with "raven facts".

**`FACTS_MAX_TOKENS`**, usually `1500`. How many of CONTEXT_MAX_TOKENS go to facts from documents that the model doesn't read anyway.

**`FACTS_AT_ONCE`**, usually `4`. Passages that are read for facts at the same time.

**`FACTS_SERVER_URL`**, usually empty. The server of the model that collects them. Empty means the one that writes the answers.

**`FACTS_API_KEY`**, usually empty. The key of that server, if it wants one. In the environment: `RAVEN_FACTS_KEY`.

**`FACTS_MODEL`**, usually empty. The model's name on that server.

**`FACTS_OPTIONS`**, usually `{}`. Anything else that server takes.

## Research on the web

**`SEARCH_SERVICE`**, usually empty. Who searches the web for "raven research": "tavily", "exa", "brave", "searxng", or "" for nobody. Without one, Raven only follows links from the pages you give it.

**`SEARCH_API_KEY`**, usually empty. Your key for that service. In the environment: `RAVEN_SEARCH_KEY`.

**`SEARCH_SERVER_URL`**, usually empty. Where your own SearXNG runs, such as "http://localhost:8888".

**`SEARCH_PRICE`**, usually nothing. Dollars for one search, if yours differs from the usual price of the service.

**`RESEARCH_LIMIT`**, usually `0.25`. Dollars that one piece of research may cost. Raven stops before it.

**`RESEARCH_SEARCHES`**, usually `12`. Searches for one piece of research, at most.

**`RESEARCH_PAGES`**, usually `60`. Pages read for one piece of research, at most.

**`RESEARCH_DELAY`**, usually `2.0`. Seconds between two pages of the same site, or more if the site asks for it.

**`RESEARCH_AT_ONCE`**, usually `4`. Pages that the model reads at the same time.

**`RESEARCH_TIMEOUT`**, usually `30`. Seconds that a site may take to answer.

**`RESEARCH_LANGUAGES`**, usually `"en"`. The languages of the pages you can read, such as "en,de".

**`RESEARCH_WITHOUT`**, usually `[]`. Sites that are never searched or read, such as ["example.com"].

**`RESEARCH_CONTACT`**, usually empty. An address or web page where sites can reach you, if you want to give one. Every site that Raven reads sees it.

**`RESEARCH_SERVER_URL`**, usually empty. The server of the model that plans the research and reads the pages. Empty means the one that writes the answers.

**`RESEARCH_API_KEY`**, usually empty. The key of that server, if it wants one. In the environment: `RAVEN_RESEARCH_KEY`.

**`RESEARCH_MODEL`**, usually empty. The model's name on that server.

**`RESEARCH_OPTIONS`**, usually `{}`. Anything else that server takes.

**`RESEARCH_MODEL_PRICE`**, usually `[0.0, 0.0]`. Dollars for a million tokens, read and written, so that a paid model counts towards RESEARCH_LIMIT too.

## Who can reach Raven

**`API_HOST`**, usually `"127.0.0.1"`. "127.0.0.1" lets only programs on this computer reach Raven. "0.0.0.0" opens it to your network, and Raven then asks for a key. In the environment: `RAVEN_HOST`.

**`API_PORT`**, usually `8765`. The port it answers on.

**`API_KEY`**, usually empty. A key of your own, which every program then has to send. Without one, Raven makes a key for the network and keeps it in the file api_key in its data folder. It is safer in the environment than in a file. In the environment: `RAVEN_API_KEY`.

**`PUBLIC_ADDRESS`**, usually empty. How other devices reach Raven, such as "http://192.168.1.20:8765". Links to your own documents begin with it. Empty means that they only open on this computer. In the environment: `RAVEN_PUBLIC_ADDRESS`.

**`ALLOWED_ORIGINS`**, usually `[]`. Websites that may use Raven from a browser, such as ["https://chat.example.com"]. Pages that this computer serves always may.

**`OFFLINE`**, usually `false`. Open no connection to the internet at all. Your own network still works, and the models have to be on this computer already. In the environment: `RAVEN_OFFLINE`.
