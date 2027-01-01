# Models

Proofcrow uses several small models beside the one that writes, and you can replace each of them.

| What it does | Setting | Usually |
|---|---|---|
| Searches by meaning (embedder) | `EMBED_MODEL` | `embeddinggemma-2:270m`, in Ollama |
| Sorts what was found (reranker) | `RERANKER_MODEL` | `hindsight-ai/hs-rerank-1`, inside Proofcrow |
| Writes the answers | `ANSWER_MODEL` | the one that you choose, on its server |
| Checks the answers | `CHECKER_MODEL` | `Horizon-Labs/hallucination-guard-base`, inside Proofcrow |
| Reads scanned pages | `SCAN_MODEL` | `PaddlePaddle/PaddleOCR-VL-1.8`, inside Proofcrow |
| Collects facts | `FACTS_MODEL` | the one that writes |
| Plans research | `RESEARCH_MODEL` | the one that writes |

[Settings](settings.md) explains each, with its server, key and options.

## The model that writes

This one matters most. Larger models answer better, and one that fits in the memory of your graphics card is many times faster. `proofcrow setup` suggests one for your card when you have none yet:

| Memory of the card | Model |
|---|---|
| 22 GB or more | `qwen3.8:27b` |
| 8 GB or more | `qwen3.5:9b` |
| 5 GB or more | `qwen3.5:4b` |
| less, or no card | `qwen3.5:2b` |

Any server that speaks the OpenAI language can run it, and so can Claude. Set `ANSWER_SERVER_URL` and `ANSWER_MODEL`, and restart Proofcrow:

| Server | `ANSWER_SERVER_URL` | `ANSWER_MODEL` |
|---|---|---|
| Ollama | `http://localhost:11434/v1` | a name from `ollama list` |
| TabbyAPI | `http://localhost:5000/v1` | empty, it uses the loaded model |
| LM Studio | `http://localhost:1234/v1` | a name from its model list |
| llama.cpp | `http://localhost:8080/v1` | empty, it uses the loaded model |
| vLLM | `http://localhost:8000/v1` | empty, or the name it was started with |
| OpenAI | `https://api.openai.com/v1` | a model of your account |
| Gemini | `https://generativelanguage.googleapis.com/v1beta/openai` | a model of your account |
| OpenRouter | `https://openrouter.ai/api/v1` | a name from its model list |
| Claude | `https://api.anthropic.com` | a model of your account |

Put your key in the environment as `PROOFCROW_ANSWER_KEY`, or in your settings. A service on the internet gets your questions and the passages that fit them. `proofcrow status` says so.

**How much it reads at once.** Proofcrow gives the model up to 8,000 tokens of documents and 4,000 of the conversation, so it should be able to read 16,000 or more at once. `proofcrow setup` sees to that in Ollama. In other programs, set the context length there. When a server says that it was too much, Proofcrow gives the model half as much and goes on.

When a model turns down an option, such as a temperature, Proofcrow asks again without it. Thinking that a model puts in front of its answer is left out.

## Another embedder or reranker

After a change of `EMBED_MODEL`, fetch the model and read every folder again, because the vectors of two embedders can't be compared:

```
ollama pull bge-m3
proofcrow set EMBED_MODEL bge-m3
proofcrow ingest
```

The old vectors keep working if you set the old model back before that.

A reranker from [Hugging Face](https://huggingface.co/models?pipeline_tag=text-ranking) needs nothing but its name. It is downloaded at the first question:

```
proofcrow set RERANKER_MODEL Horizon-Labs/multilingual-reranker-base
```

That one put the right passage first more often in Proofcrow's tests, and takes about eight times as long. [benchmark/README.md](../benchmark/README.md) compares the ones that were tried, and [`proofcrow tune`](answers.md#a-search-that-suits-your-documents) finds out which one suits a collection of yours.
