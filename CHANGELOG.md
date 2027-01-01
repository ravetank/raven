# What changed

## 1.0.0, not released yet

Everything since the version of July 2026.

**Raven is called Proofcrow now.** The command is `proofcrow`, its folders are named Proofcrow, and the variables that it reads begin with `PROOFCROW_`. It leaves a Raven on the same computer alone: it reads, changes and deletes nothing of it, and both can run when each has [a port of its own](docs/troubleshooting.md#another-program-uses-the-port).

### Asking

- Each sentence of an answer carries a number that opens the exact place in the document. Proofcrow adds the number when a small model forgets it, and chat apps get the citations in the form they know from OpenAI.
- Every answer is read again beside the documents. Sentences that these don't clearly support stand under "Better check this yourself".
- Guided search: when the first search isn't enough, the model says what is missing and Proofcrow looks for that.
- Facts from many documents can be collected beforehand, for questions that no single passage answers.
- The whole conversation counts, and so do the app's own settings. `all` searches every collection.
- What goes wrong is said in plain words, where there used to be an empty reply.

### The app

- Proofcrow has a window of its own, which opens dark and works in any browser too. Ask in it, watch what is found while the answer is being written, stop it, and go back to earlier questions.
- The words that prove a sentence stand beside the answer: on the page of the PDF or scan, among the spoken lines of the video, or in the text. A sentence that goes too far can be left out, and an answer can be copied or saved with its sources.
- A library for many collections and thousands of documents, with find, sort, rename, and a way back from every removal.
- Drop files or folders, paste a link, or name a folder that changes. You can ask about the first documents while the others are being read.
- Research from a request in plain words: the pages that fit and why, how strict to be, what the sources agree on and where they contradict each other, and what a collection is missing.
- The facts in a collection, by subject and with their sources, and a page that says how well the search finds things in it and whether another way does better.
- Connections: what leaves your computer and why, the address for chat apps, AI assistants connected with one press and limited to the collections you choose, and a code that sets up a phone.
- Every setting is in the app, explained, searchable and checked. Each job can have its own model or service, which you can try before you save it. Whole setups can be kept, compared and passed on, without keys.
- The first start finds or fetches a model, and says what each choice would send where.

### Your documents

- Word, PowerPoint, Excel and saved web pages are read, with their headings and tables.
- `proofcrow add FOLDER` takes in a folder, and `proofcrow remove` a collection. Only what changed is read again, and a collection can be asked while it is updated.
- Docling reads PDFs, and PaddleOCR-VL reads scans and photos, in place of PyMuPDF and Surya. Their licences allow selling Proofcrow.
- LanceDB and SQLite hold the collections, in place of ChromaDB and LlamaIndex.
- Every passage knows its document, its headings and its page.
- Collectors for websites, videos, forums, GitHub and plugin pages keep everything they find, keep to each site's rules, and say what they couldn't get.

### New

- `proofcrow research` finds sources on the web for a request in plain words, sorts them by how strictly they fit, compares what they claim, and suggests what you didn't ask for. Nothing enters a collection without you.
- `proofcrow research --gaps COLLECTION` finds what is missing in a collection.
- `proofcrow tune` tries the search on questions about your own documents, and keeps what is clearly better.
- Assistants such as Claude, ChatGPT and LM Studio can search your collections (MCP).
- An installer for Windows and one for Linux, with upgrade, way back and removal. No administrator is needed.
- Any model server can write the answers, embed and rerank, and `proofcrow setup` finds what a computer has.
- A benchmark of its own, and a handbook in `docs`.

### Safe by default

- Proofcrow is only reachable from its own computer, unless you open it, and then it asks for a key.
- Instructions that somebody hides in a document lead to nothing, and no answer loads anything from the internet.
- With `OFFLINE = true`, nothing connects to the internet at all.

### Coming from the version of July 2026

1. Copy the folder `data` somewhere safe. Proofcrow never looks for it by itself: point `PROOFCROW_HOME` at a copy, or install with that copy as the folder for your data.
2. Your settings go into `data/settings.toml`, which no update touches, and no longer into `config/settings.py`. These have a new name or place:

   | Before | Now |
   |---|---|
   | `TABBY_BASE_URL` | `ANSWER_SERVER_URL` |
   | `TABBY_API_KEY` | `PROOFCROW_ANSWER_KEY` in the environment |
   | `GENERATION_MODEL` | `ANSWER_MODEL` |
   | `RERANKER_VIA_OLLAMA` | `RERANKER_SERVER_URL` |
   | `EMBED_DIM`, `CHROMA_DIR`, `CHROMA_HOST`, `CHROMA_PORT` | not needed any more |

3. Fetch the new search model with `ollama pull embeddinggemma-2:270m`, and add every folder once more. Passages are shorter now, 400 tokens in place of 1,000.
4. Collect PDFs, videos, forum threads and GitHub pages again. The old collectors and readers lost some of their text.
5. Proofcrow listens on `127.0.0.1`. For an app in a container or on another computer, see [who can reach Proofcrow](docs/privacy.md#who-can-reach-proofcrow).
6. When everything is there, `data/chroma` and `data/bm25_cache` can go.
