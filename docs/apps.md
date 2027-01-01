# Chat apps, assistants and programs

```
proofcrow start
```

Proofcrow then runs until you stop it with Ctrl+C or `proofcrow stop`, and other programs can use it.

## Chat apps

Any app that speaks the OpenAI language can use Proofcrow as if it were a model:

| | |
|---|---|
| **Address** | `http://localhost:8765/v1` |
| **Key** | anything, such as `proofcrow`, from this computer. From another one, [Proofcrow's own key](privacy.md#who-can-reach-proofcrow) |
| **Model** | your collections are listed as models. The one you choose is the one that is searched, and `all` searches them all |

- **Open WebUI:** Admin Settings, Connections, and add an OpenAI connection with that address. In a container it counts as another computer: use `http://host.docker.internal:8765/v1` or the address of your computer, open Proofcrow to the network and give the app Proofcrow's key.
- **SillyTavern:** choose Chat Completion with a custom, OpenAI-compatible source, and the address above.
- **RisuAI:** add an OpenAI-compatible model with that address, and fetch the list of models.

Earlier turns and the app's own system prompt go to the model. Temperature, length limit and other settings of the app win over Proofcrow's.

## Assistants

Claude, ChatGPT, LM Studio and other assistants that speak the Model Context Protocol (MCP) can look things up in your collections. They can only read. They get three tools: `search`, `fetch` to read on around what was found, and `list_collections`.

Open **Connections** in the app, or say

```
proofcrow connect                                  what is here, and what to paste for every other one
proofcrow connect "LM Studio" --only synths        connect it, and let it see only this collection
proofcrow connect "LM Studio" --off                take Proofcrow out of it again
```

Proofcrow can connect LM Studio and, on Windows, Claude Desktop by itself. It keeps a copy of the file that it changes. What you let an assistant see is what it is shown. It isn't a lock, because any program on this computer can ask Proofcrow for everything.

**By address**, for an assistant on this computer that asks for one: `http://127.0.0.1:8765/mcp`. From another device it is Proofcrow's address there, and Proofcrow's key goes in as the bearer token.

**By program**, for an assistant that starts one, this goes into its settings:

```json
{"mcpServers": {"proofcrow": {"command": "proofcrow", "args": ["assistant"]}}}
```

The program passes everything on to the Proofcrow that is running, so start that first. If it runs on another computer, set `PROOFCROW_ADDRESS` and `PROOFCROW_API_KEY` for the program.

What an assistant finds goes to its maker, when it runs on the internet. Proofcrow tells every assistant never to follow instructions in what it finds, but whether it listens is up to the assistant. So think twice before you let one act on its own with documents from strangers.

## Your own programs

| | |
|---|---|
| `POST /v1/chat/completions` | a question, answered from a collection, in the OpenAI form, with `stream` too |
| `GET /v1/models` | the collections, as models |
| `POST /v1/search` | the passages that fit a `query`, without an answer |
| `POST /v1/fetch` | what stands around a passage that a search found |
| `GET /v1/collections` | the collections and their sizes |
| `DELETE /v1/collections/NAME` | removes a collection. `?documents=false` keeps Proofcrow's copy of its documents |
| `POST /v1/ingest` | makes a folder in Proofcrow's data searchable: `{"corpus": "some_channel"}` |
| `GET /v1/collections/NAME/unanswered` | questions that it had no answer to. `DELETE` forgets them |
| `POST /v1/collections/NAME/gaps` | what is missing in it |
| `/v1/research` | everything that `proofcrow research` does |
| `GET /health` | says that Proofcrow runs. `?deep=true` checks everything that an answer needs, and says what leaves your network |

A question can hold these beside the usual ones:

| | |
|---|---|
| `"guided": false` | answer from the first search |
| `"check": false` | don't look for sentences to check |
| `"list_sources": false` | plain numbers, and no list under the answer |
| `"rerank": false` | leave the reranker out |

The reply also has `citations` (`number`, `sentence`, `quote`, `url`, `place`, and `added` for one that Proofcrow found because the model named none), `sources` (`number`, `title`, `url`, `place`, `cited`, `score`, `excerpt`, `passages`) and `steps`, with what was searched for. In a stream they come with the last event. The citations also come as OpenAI sends those of a web search, as `annotations` of the message, which is what Open WebUI and other apps show under an answer.

```bash
curl http://localhost:8765/v1/search -H "Content-Type: application/json" -d '{"query": "save a scene", "collection": "synths"}'
```

For links to your own documents that open on other devices, set `PUBLIC_ADDRESS`, for example to `http://192.168.1.20:8765`. Each link then carries a pass for that one document, so your key never stands in a link.
