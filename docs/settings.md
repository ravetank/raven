# Settings

You can change every one of them in the app, under Settings, where each stands under the title it has here. There you can search them, try
a server before you use it, and go back to the usual value.

They are kept in `settings.toml` in Proofcrow's data folder, one to a line:

```toml
ANSWER_MODEL = "qwen3.5:9b"
TEMPERATURE = 0.5
```

Change them there or with `proofcrow set NAME VALUE`, and restart Proofcrow. `proofcrow set` shows the ones you changed, `proofcrow set NAME`
explains one, and `proofcrow set NAME --default` takes yours back. A line that Proofcrow can't use stops it with a message that says what
is wrong. Where a setting can also come from the environment, that wins, so you can try something for one run.

This page is made from `config/settings.py` by `python -m tools.settings_page`.

## The model that searches

**Model that searches**, `EMBED_MODEL`, usually `"embeddinggemma-2:270m"`. The embedder, which turns text into numbers that say what it means. Vectors of two embedders can't be compared, so after a change every folder has to be ingested again.

**Address of Ollama**, `OLLAMA_BASE_URL`, usually `"http://localhost:11434"`. Where Ollama runs. It serves the embedder, unless EMBED_SERVER_URL names another server.

**Another server for it**, `EMBED_SERVER_URL`, usually empty. Another server for the embedder than Ollama: any that speaks the OpenAI language, such as "http://localhost:8080/v1" for llama.cpp, vLLM, LM Studio or TabbyAPI.

**Key of that server**, `EMBED_API_KEY`, usually empty. The key of that server, if it wants one. In the environment: `PROOFCROW_EMBED_KEY`.

**Words around a question**, `EMBED_QUESTION_FORMAT`, usually empty. What the embedder wants around a question, such as "query: {text}". Empty means that Proofcrow goes by the model's name, and it knows the usual ones.

**Words around a passage**, `EMBED_TEXT_FORMAT`, usually empty. The same for a passage, such as "passage: {text}". After a change every folder has to be ingested again.

## The model that sorts what was found

**Model that sorts**, `RERANKER_MODEL`, usually `"hindsight-ai/hs-rerank-1"`. The reranker, which reads the question together with each passage and puts the best first. Empty leaves it out.

**Longest passage it reads**, `RERANKER_MAX_LENGTH`, usually `1024`. Tokens of a question and a passage together. A model that can read less gets less. Higher: it reads more of a long passage, takes longer and needs more memory. Lower: it is faster, but the end of a long passage isn’t read.

**Graphics card for sorting**, `RERANKER_DEVICE`, usually empty. The graphics card it runs on, such as "cuda:1", or "cpu" for the processor. Empty means the card with the most room.

**A server for sorting**, `RERANKER_SERVER_URL`, usually empty. A server with a rerank address, such as "http://localhost:8080/v1" for llama.cpp. Empty means that Proofcrow runs the reranker itself.

**Key of that server**, `RERANKER_API_KEY`, usually empty. The key of that server, if it wants one. In the environment: `PROOFCROW_RERANKER_KEY`.

## The model that writes the answers

**Server of the model that writes**, `ANSWER_SERVER_URL`, usually `"http://localhost:11434/v1"`. The server of the model that writes: any that speaks the OpenAI language, or Claude. TabbyAPI is usually at "http://localhost:5000/v1", llama.cpp at "http://localhost:8080/v1", vLLM at "http://localhost:8000/v1", LM Studio at "http://localhost:1234/v1". On the internet there are "https://api.openai.com/v1", "https://openrouter.ai/api/v1", "https://generativelanguage.googleapis.com/v1beta/openai" and "https://api.anthropic.com". A service on the internet gets your questions and the passages that fit them.

**Its key**, `ANSWER_API_KEY`, usually empty. The key of that server, if it wants one. It is safer in the environment than in a file. In the environment: `PROOFCROW_ANSWER_KEY`.

**Model that writes answers**, `ANSWER_MODEL`, usually empty. The model's name on that server. Empty means the first one it lists, which is right for TabbyAPI, llama.cpp and vLLM, because they serve the one that is loaded.

**More that this server takes**, `ANSWER_OPTIONS`, usually `{}`. Anything else the server takes, such as {"reasoning_effort": "low"}.

**Longest answer**, `MAX_NEW_TOKENS`, usually `4096`. The longest answer, in tokens. A chat app's own limit wins over this one. Higher: answers can be longer, and take longer. Lower: answers stay short. Too low, and they break off in the middle.

**Freedom of words**, `TEMPERATURE`, usually `0.2`. How freely the model chooses its words, from 0 to about 1. Low keeps it close to the documents. A chat app's own value wins over this one. Higher: the words vary more, and stray more easily from your documents. Lower: answers keep to the documents and are nearly the same each time.

**Earlier conversation sent along**, `HISTORY_MAX_TOKENS`, usually `4000`. Tokens of the earlier conversation that are sent with a question, the newest first. Higher: follow-up questions can refer to more of what was said, and the model reads longer. Lower: it answers sooner and forgets sooner. 0 sends nothing of it.

**Patience with the model**, `MODEL_TIMEOUT`, usually `300`. Seconds to wait for the model server to say something. Loading a large model takes a while. Higher: proofcrow waits longer for a slow or large model. Lower: you hear sooner that a model isn’t answering, but a slow one may be given up.

**Instructions for the model**, `SYSTEM_PROMPT`, usually a text of its own, see config/settings.py. What the model is told before every question. A chat app's own system prompt is added after it.

## How answers look

**Sources under answers in chat apps**, `LIST_SOURCES`, usually `true`. Make the numbers in an answer links to the places they stand for, and list its sources under it.

**Add the numbers that a model forgets**, `ADD_CITATIONS`, usually `true`. Small models often forget to say where something stands. Then Proofcrow adds the number itself, behind each sentence that one place in your documents surely says too. Turn it off to see only what the model named.

**Links that aren’t in your documents**, `UNKNOWN_LINKS`, usually `false`. Let answers link to addresses that stand neither in your documents nor in the conversation. That is off, so that a document that talks the model into something can't send anything away. Turn it on only for documents in which you trust every word. Pictures never load, either way.

**Check every answer**, `CHECK_ANSWERS`, usually `true`. Read every answer again, and name the sentences that the documents don't clearly support.

**Model that checks**, `CHECKER_MODEL`, usually `"Horizon-Labs/hallucination-guard-base"`. The model that does so. Empty only looks for numbers and names that stand nowhere, which takes no time.

**Graphics card for checking**, `CHECKER_DEVICE`, usually empty. The graphics card it runs on, such as "cuda:1", or "cpu" for the processor. Empty means the card with the most room.

**How easily a sentence is doubted**, `CHECKER_LIMIT`, usually `0.07`. How easily a sentence is doubted, from 0 to 1. Higher marks more sentences, and more of them wrongly. Higher: more sentences are marked, and more of them wrongly. Lower: fewer are marked, and more doubtful ones slip through.

## Searching

**Collection for chat apps that name none**, `DEFAULT_COLLECTION`, usually empty. The collection for a question that names none. Empty means all of them together.

**Found by meaning**, `DENSE_TOP_K`, usually `30`. Passages that the search by meaning brings. Higher: more different passages are considered, which takes longer. Lower: it is faster, and may miss the right one.

**Found by words**, `SPARSE_TOP_K`, usually `30`. Passages that the search by words brings. The reranker reads as many as the larger of the two. Higher: more passages with the same words are considered, which takes longer. Lower: it is faster, and may miss the right one.

**Passages sent with a question**, `RERANK_TOP_N`, usually `10`. The best passages that go on to the model. Higher: more detail reaches the model, and it answers later. Lower: it answers sooner, and may miss a detail.

**Weight of the meaning**, `MEANING_WEIGHT`, usually `3.2`. How much closeness in meaning counts beside the reranker. 0 leaves the order to the reranker. "proofcrow tune COLLECTION" finds out what suits a collection of yours. Higher: what means the same comes higher, whatever its words. Lower: the sorting model decides more by itself.

**Weight of the words**, `WORDS_WEIGHT`, usually `1.6`. How much matching words count beside the reranker. Higher: names, numbers and part codes that match exactly come higher. Lower: exact words count for less than the meaning.

**Room for documents**, `CONTEXT_MAX_TOKENS`, usually `8000`. Tokens of documents that the model gets to read: the best passages first, then what stands around them. More takes longer, and the model has to be able to read that much. Higher: the model sees more around each passage. It takes longer, and the model must have room for it. Lower: it answers sooner and sees less around each passage.

**Look again before answering**, `GUIDED_SEARCH`, usually `true`. Let the model say what is missing in what was found, and search for that before it answers. It takes one short request more, and helps where an answer is spread over several documents.

**How often it looks again**, `GUIDED_ROUNDS`, usually `3`. How many times it may look again. Higher: hard questions that need several documents get further. Lower: answers begin sooner.

**Searches each time**, `GUIDED_SEARCHES`, usually `3`. How many searches it may ask for each time. Higher: it looks in more directions each time. Lower: answers begin sooner.

**Remember what had no answer**, `REMEMBER_UNANSWERED`, usually `true`. Keep the questions that a collection had no answer to, on this computer only. The gap finder uses them to show what is missing.

**Remember my questions**, `REMEMBER_CONVERSATIONS`, usually `true`. Keep the questions that you ask in Proofcrow's own app, with their answers, on this computer only, so that you can go back to them.

## Reading documents

**Length of a passage**, `CHUNK_SIZE`, usually `400`. Tokens in a passage. With its title and headings it has to fit RERANKER_MAX_LENGTH. After a change, ingest every folder again. Higher: passages hold more of what belongs together, and hit less exactly. Lower: they hit more exactly, and may lose what stood around them.

**Overlap of passages**, `CHUNK_OVERLAP`, usually `60`. Tokens that a passage has in common with the one before it. Higher: fewer sentences are torn from what they belong to, and there is more to search. Lower: there is less to search. Below about 20, things can be cut apart.

**Describe every passage**, `PASSAGE_NOTES`, usually `false`. Let the model describe every passage, so that it is also found by what it is about. That is one request for each passage, which can take hours.

**Read for each description**, `NOTES_READ_TOKENS`, usually `6000`. Tokens of the document that it reads for that. Higher: descriptions know more of the whole document, and take longer. Lower: it is faster, and long documents are described less well.

**Descriptions at the same time**, `NOTES_AT_ONCE`, usually `4`. Such requests at the same time. Higher: it is done sooner, if your model server can do that many at once. Lower: it leaves more of the graphics card for other work.

**Who reads scans**, `SCAN_READER`, usually `"auto"`. Who reads scanned pages. "auto" takes PaddleOCR-VL where there is a graphics card or a server for it, and otherwise the small reader that runs anywhere. "paddleocr-vl" and "built-in" choose one of them.

**Model that reads scans**, `SCAN_MODEL`, usually `"PaddlePaddle/PaddleOCR-VL-1.8"`. The model that reads scans.

**Its exact version**, `SCAN_MODEL_REVISION`, usually `"7ce6ff8e4aac449e61f6086641912161b09216ae"`. The exact version of it, which was tested with Proofcrow. For another model, name its version, or "main".

**Sharpness of a page**, `SCAN_DPI`, usually `200`. How sharp a page is drawn before it is read, in dots per inch. Small print may need 300. Higher: small print is read better, slower and with more memory. Lower: it is faster, and small print suffers.

**A server for scans**, `SCAN_SERVER_URL`, usually empty. A server that runs the model for scans, such as "http://localhost:8080/v1" for llama.cpp or vLLM. Empty means that Proofcrow runs it itself.

**Key of that server**, `SCAN_API_KEY`, usually empty. The key of that server, if it wants one. In the environment: `PROOFCROW_SCAN_KEY`.

**Graphics card for reading**, `READING_DEVICE`, usually empty. The graphics card for reading pages, such as "cuda:1". Empty means the one with the most room. In the environment: `TORCH_DEVICE`.

**More folders that links may lead to**, `ALLOWED_FOLDERS`, usually `[]`. Folders outside Proofcrow's own data that links in it may lead to.

## Connecting facts

**Use connected facts**, `CONNECT_FACTS`, usually `true`. Use facts from several documents, each with its date and version, for questions that no single passage answers. They are there once they were collected with "proofcrow facts".

**Room for facts**, `FACTS_MAX_TOKENS`, usually `1500`. How many of CONTEXT_MAX_TOKENS go to facts from documents that the model doesn't read anyway. Higher: more facts from other documents reach the model, and fewer passages fit. Lower: more room is left for passages.

**Passages read at the same time**, `FACTS_AT_ONCE`, usually `4`. Passages that are read for facts at the same time. Higher: it is done sooner, if your model server can do that many at once. Lower: it leaves more of the graphics card for other work.

**Server of the model that collects them**, `FACTS_SERVER_URL`, usually empty. The server of the model that collects them. Empty means the one that writes the answers.

**Its key**, `FACTS_API_KEY`, usually empty. The key of that server, if it wants one. In the environment: `PROOFCROW_FACTS_KEY`.

**Model that collects facts**, `FACTS_MODEL`, usually empty. The model's name on that server.

**More that this server takes**, `FACTS_OPTIONS`, usually `{}`. Anything else that server takes.

## Research on the web

**Search service for research**, `SEARCH_SERVICE`, usually empty. Who searches the web for "proofcrow research": "tavily", "exa", "brave", "searxng", or "" for nobody. Without one, Proofcrow only follows links from the pages you give it.

**Your key for it**, `SEARCH_API_KEY`, usually empty. Your key for that service. In the environment: `PROOFCROW_SEARCH_KEY`.

**Address of your SearXNG**, `SEARCH_SERVER_URL`, usually empty. Where your own SearXNG runs, such as "http://localhost:8888".

**Price of a search**, `SEARCH_PRICE`, usually nothing. Dollars for one search, if yours differs from the usual price of the service. Higher: proofcrow stops after fewer searches. Lower: proofcrow allows more searches for the same money.

**Most that one piece may cost**, `RESEARCH_LIMIT`, usually `0.25`. Dollars that one piece of research may cost. Proofcrow stops before it. Higher: research goes on for longer and can cost more. Lower: it stops sooner. 0 allows only what costs nothing.

**Searches, at most**, `RESEARCH_SEARCHES`, usually `12`. Searches for one piece of research, at most. Higher: it finds more, and costs more. Lower: it costs less and may miss good pages.

**Pages, at most**, `RESEARCH_PAGES`, usually `60`. Pages read for one piece of research, at most. Higher: more pages are read and judged, which takes longer. Lower: it is done sooner, with fewer pages to choose from.

**Pause between pages of a site**, `RESEARCH_DELAY`, usually `2.0`. Seconds between two pages of the same site, or more if the site asks for it. Higher: it is kinder to the site and takes longer. Lower: it is faster, and sites may start to refuse.

**Pages read at the same time**, `RESEARCH_AT_ONCE`, usually `4`. Pages that the model reads at the same time. Higher: it is done sooner, if your model server can do that many at once. Lower: it leaves more of the graphics card for other work.

**Patience with a site**, `RESEARCH_TIMEOUT`, usually `30`. Seconds that a site may take to answer. Higher: slow sites get their chance. Lower: slow sites are left out sooner.

**Languages you read**, `RESEARCH_LANGUAGES`, usually `"en"`. The languages of the pages you can read, such as "en,de".

**Sites to leave out**, `RESEARCH_WITHOUT`, usually `[]`. Sites that are never searched or read, such as ["example.com"].

**Your contact for sites**, `RESEARCH_CONTACT`, usually empty. An address or web page where sites can reach you, if you want to give one. Every site that Proofcrow reads sees it.

**Server of the model that plans**, `RESEARCH_SERVER_URL`, usually empty. The server of the model that plans the research and reads the pages. Empty means the one that writes the answers.

**Its key**, `RESEARCH_API_KEY`, usually empty. The key of that server, if it wants one. In the environment: `PROOFCROW_RESEARCH_KEY`.

**Model that plans research**, `RESEARCH_MODEL`, usually empty. The model's name on that server.

**More that this server takes**, `RESEARCH_OPTIONS`, usually `{}`. Anything else that server takes.

**Price of that model**, `RESEARCH_MODEL_PRICE`, usually `[0.0, 0.0]`. Dollars for a million tokens, read and written, so that a paid model counts towards RESEARCH_LIMIT too.

## Who can reach Proofcrow

**Who can reach Proofcrow**, `API_HOST`, usually `"127.0.0.1"`. Only this computer with "127.0.0.1", or your whole network with "0.0.0.0". Then Proofcrow asks other devices for a key, which is in the file api_key in its data folder. In the environment: `PROOFCROW_HOST`.

**Port**, `API_PORT`, usually `8765`. The port it answers on. Higher: any free number does. Lower: numbers under 1024 often need an administrator.

**Your own key for other devices**, `API_KEY`, usually empty. A key of your own, which every program then has to send. Without one, Proofcrow makes a key for the network and keeps it in the file api_key in its data folder. It is safer in the environment than in a file. In the environment: `PROOFCROW_API_KEY`.

**Address from other devices**, `PUBLIC_ADDRESS`, usually empty. How other devices reach Proofcrow, such as "http://192.168.1.20:8765". Links to your own documents begin with it. Empty means that they only open on this computer. In the environment: `PROOFCROW_PUBLIC_ADDRESS`.

**Websites that may use Proofcrow**, `ALLOWED_ORIGINS`, usually `[]`. Websites that may use Proofcrow from a browser, such as ["https://chat.example.com"]. Pages that this computer serves always may.

**Stay offline**, `OFFLINE`, usually `false`. Open no connection to the internet at all. Your own network still works, and the models have to be on this computer already. In the environment: `PROOFCROW_OFFLINE`.

**Keep running when the window closes**, `KEEP_RUNNING`, usually `false`. Go on when its own window closes, so that chat apps, assistants and your other devices still reach it. Off, it stops with the window if the window started it.
