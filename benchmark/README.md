# Proofcrow's benchmark

A fixed set of questions that shows whether a change made Proofcrow better or worse. Without it, a new model or a new way of cutting documents is only a feeling.

## What is in it

292 questions over ten collections and six kinds of use. 50 of them can't be answered from the documents, and Proofcrow should say so.

| Collection | Kind of use | Documents |
|---|---|---|
| `radio` | gear manuals | HackRF documentation, web pages |
| `science-kit` | gear manuals | ExpEYES-17 manual, a PDF of 107 pages |
| `synths` | gear manuals | written for this benchmark: three generations of one product, with values that differ |
| `backups` | software documents | BorgBackup documentation, web pages |
| `music-library` | software documents | beets documentation, web pages |
| `papers` | research papers | 19 short papers that come with Python packages, as text |
| `household` | household and work paperwork | written for this benchmark: a family's agreements, bills, manuals and letters |
| `workshop` | household and work paperwork | written for this benchmark: a small joinery's invoices, minutes and rules |
| `overclocking` | tuning notes and logs | written for this benchmark: two machines, a board's BIOS versions, bench logs, a contest and a forum thread. Most answers need two or three documents |
| `videos` | video | written for this benchmark: captions of 14 videos, most of them the way automatic captions look |

The people, companies and products in the written documents are invented. That is on purpose: a model can't know the answers from its training, so only a search can find them.

The other documents are never stored here. `materials.toml` lists where each one comes from, its licence and its checksum, and `prepare` downloads exactly those.

Limits to know about: the papers are text files and not PDFs, all questions are in English, and the written documents are tidier than real ones. Tables and scans have their own comparison, below.

## How a question looks

```toml
[[question]]
id = "synths-05"
kind = "steps"
ask = "factory reset buttons for the Tern 2"
answer = "Turn it off, hold SHIFT and MENU, and turn it on. Keep holding until the display says RESET."
facts = ["SHIFT", "MENU"]
proof = [["tern-2-manual.md", "turn the Tern 2 off, hold SHIFT and MENU, and turn it on"]]
```

- `kind` is `fact`, `number`, `steps`, `cause`, `version`, `several` or `none`.
- `proof` names a file and a short exact quote from it. A passage proves the answer when it holds the quote. Spaces, line breaks and Markdown signs don't matter, but numbers have to be exact.
- Every item in `proof` has to be found. Several file and quote pairs inside one item are places that say the same, and any of them will do.
- `facts` have to be in a right answer. `"a|b"` is one fact that can be said in two ways.
- A question of the kind `none` has `near` in place of proof: the passage that is most likely to mislead.

Quotes and not passage numbers, because then the same questions can judge any reader, splitter, embedder or store.

## Running it

```
uv run python -m benchmark prepare
uv run python -m benchmark check
uv run python -m benchmark run --answers
```

`prepare` downloads about 140 MB once. The benchmark keeps everything in `data/benchmark` and never touches your own collections.

`run` needs Ollama, as Proofcrow does. With `--answers` it also needs the model server. On a computer without them, `run --rehearse --no-rerank` checks that everything works. A rehearsal never counts as Proofcrow's score.

## Reading the scores

- **what the model reads**: how often every passage that is needed was in the text the model gets, which is what was found and what stands around it. This decides whether an answer can be right.
- **top 10, in the right collection**: how often every passage that is needed was among the first 10, when the right collection was picked.
- **top 10, in everything at once**: the same with all nine collections in one. This is harder and says more, because the small collections hold only 14 to 160 passages.
- **top 3** and **top 1** show whether the right passage comes early.
- **answers** are judged by the model on the model server, which compares each reply with the known answer. Its verdicts are in the saved file beside the replies, and a sample should be read by a person.

Each score comes with the range it would likely fall in with other questions like these. With about 200 questions that range is several points wide, so a difference of one or two points between two setups proves little by itself. `compare` looks at the same questions in both runs, which shows smaller differences.

When a question is missed, `run` also names passages that may answer it too. If one really does, add its quote to the question. Otherwise a new setup is punished for finding a better passage.

## Trying a change

```
uv run python -m benchmark run --set CHUNK_SIZE=500 --save data/benchmark/small-passages.json
uv run python -m benchmark compare benchmark/scores/latest.json data/benchmark/small-passages.json --questions
```

`--set` changes any setting that affects the search, for this run only.

## The order of what was found

Three judges decide it: the reranker, how close a passage is in meaning, and how well its words match. The weights of the last two, `MEANING_WEIGHT` and `WORDS_WEIGHT`, were found on these questions, each collection judged with weights from the other nine. On December 24, 2026, all 242 questions with an answer, on a processor:

| | The reranker alone | All three |
|---|---|---|
| Right passage in the top 10, right collection | 92.1 | 93.8 |
| In what the model reads, right collection | 93.4 | 95.5 |
| Right passage in the top 10, everything at once | 91.7 | 92.1 |
| In what the model reads, everything at once | 93.8 | 94.6 |

The likely range of each score is about 3 points either way, so this is a small gain that shows in every row, and not a proven one in each. Tuning notes and logs are the weak spot when everything is searched at once: 60 of 100, because many of those files say almost the same.

## Comparing where passages are kept

`stores.py` gives several databases the same 100,000 made-up passages and 200 questions. This was measured on December 24, 2026 on one of GitHub's computers with 4 processor cores and no graphics card:

| | LanceDB, as Proofcrow uses it | Chroma 1.5.9 | SQLite with sqlite-vec |
|---|---|---|---|
| Taking everything in | 8 s | 84 s | 16 s |
| Finding by meaning, slowest 5% | 8 ms | 2 ms | 174 ms |
| The same inside one folder of 5,000 | 7 ms | 50 ms | 96 ms |
| Right ones found | 100% | 99.7 to 100% | 100% |
| Finding by keyword, slowest 5% | 5 ms | can't rank by keyword | 166 ms |
| On disk, straight after | 987 MB | 717 MB | 488 MB |

LanceDB does both kinds of search, and changes a whole folder in one step that is finished or didn't happen. It keeps what was there for ten more minutes, for questions that are still being answered, which is why it needs the most room at first. The made-up vectors have the same shape as real ones, but the numbers will differ on other computers. To measure yours:

```
uv run python -m benchmark.stores lancedb

## Comparing rerankers

`python -m benchmark.rerankers` lets every reranker sort the same passages for the same questions, and the GitHub workflow "Compare rerankers" does so on a processor. The figures say how often the right passage is the first, among the first three and among the first ten, for the 202 of the first 247 questions that have an answer in the documents. The time is for the 20 passages of one question.

| Reranker | First | Of 3 | Of 10 | Time | Licence |
|---|---|---|---|---|---|
| hs-rerank-1, Proofcrow's own | 61.9 | 87.6 | 97.0 | 0.7 s | MIT |
| Granite reranker r2, English only | 64.4 | 85.1 | 97.0 | 10.0 s | Apache 2.0 |
| bge-reranker-v2-m3 | 65.8 | 84.7 | 96.5 | 13.0 s | Apache 2.0 |
| Horizon multilingual base | 66.8 | 88.1 | 96.5 | 5.7 s | Apache 2.0 |
| Horizon multilingual small | 64.9 | 85.1 | 96.0 | 3.4 s | Apache 2.0 |
| LateOn, English only | 60.4 | 84.2 | 96.0 | 3.9 s | Apache 2.0 |
| MiniLM, used before | 59.4 | 86.1 | 95.0 | 0.5 s | Apache 2.0 |
| None | 54.0 | 76.7 | 93.1 | | |

The model reads the best ten, so that column counts most, and there the first five are equal within what 202 questions can tell. hs-rerank-1 is quick even without a graphics card and reads eight languages. On a graphics card, Horizon's base model is worth a try: set `RERANKER_MODEL = "Horizon-Labs/multilingual-reranker-base"`.

## Comparing embedders

The GitHub workflow "Compare embedders" asks all questions with one embedder after another, on a processor. The figures are for the 202 of the first 247 questions that have an answer in the documents: how often the right passage is among the first ten, in the right collection. The last column counts what the model gets to read, also after reranking with MiniLM.

| Embedder | Search alone | After reranking | What the model reads | Licence |
|---|---|---|---|---|
| EmbeddingGemma 2 (270 million weights for text), Proofcrow's own | 95.0 | 96.0 | 99.5 | Apache 2.0 |
| DenseOn, English only | 94.6 | 96.5 | 99.0 | Apache 2.0 |
| Harrier 270m | 92.6 | 95.5 | 98.5 | MIT |
| bge-m3 | 94.1 | 96.0 | 98.5 | MIT |
| Granite embedding 311m | 93.1 | 95.5 | 98.0 | Apache 2.0 |
| Granite embedding 97m | 94.6 | 95.0 | 97.0 | Apache 2.0 |
| Qwen3 Embedding 0.6B, used before | 95.0 | 95.5 | 99.0 | Apache 2.0 |

With 202 questions, a difference below about three points can be chance. So the choice also counts what else an embedder brings: EmbeddingGemma 2 is small enough for any PC, knows over 100 languages, reads 8,192 tokens and may be sold with Proofcrow. The bigger embedders that need a graphics card are still to be measured.

## Comparing page readers

`pages.py` makes manuals whose every word is known, prints them to pictures that look like a clean scan, a poor scan and a photo from a phone, and counts what comes back. This was measured on December 24, 2026 on GitHub's computers with 4 processor cores and no graphics card. Each cell holds the sentences, the numbers and the table rows that came through whole, in percent:

| Reader | Documents | Clean scan | Phone photo | Time for a document |
|---|---|---|---|---|
| Docling with its small reader, Proofcrow's first reading | 6 | 100 / 99.9 / 95 | 91 / 100 / 89 | 20 s |
| PaddleOCR-VL 1.8, Proofcrow's second reading | 2 | 100 / 100 / 100 | 100 / 100 / 100 | 305 s |
| PaddleOCR-VL 1.6 | 2 | 100 / 100 / 100 | 96 / 99 / 96 | 540 s |
| Granite Docling 2 | 6 | not measured | 94 / 97 / 99 | 70 s |
| Surya 0.14.1, used before | 2 | not measured | 99 / 100 / 0 | 370 s |
| PyMuPDF, used before | 6 | 0 | 0 | not measured |

Proofcrow reads every scan with the first and, where there is a graphics card or a server, again with the second. Version 1.8 of PaddleOCR-VL won over 1.6 because it lost nothing: 1.6 turned "so wait 14 minutes" into "so waiting". Two documents are few, so the figures for PaddleOCR-VL are less certain than the others. Text that is in a PDF as text needs none of this, and comes through at 100%.

```
uv run python -m benchmark.pages make pages
uv run python -m benchmark.pages read pages --reader proofcrow-built-in
uv run python -m benchmark.pages score pages
```

## Facts from many documents

```
uv run python -m benchmark run --facts
```

Before it asks, this lets the model on the model server read every document for facts, as `python -m app.facts` does. Compare it with a run without `--facts`. The questions of the kind `several` are the ones it is meant for, and the others show whether it does harm. `python -m benchmark facts` only reads, and saves what the model listed, so that another computer can use it: `run --facts FILE`.

## Guided search

```
uv run python -m benchmark run --guided --kind several
```

In a guided search the model that writes the answers says what is missing, and Proofcrow looks for that. `--guided` scores what the model gets to read in the end, in the right collection. The places of passages, and everything about "everything at once", still tell about the first search. With `--answers` the search is guided whenever `GUIDED_SEARCH` is on. The time of a search never includes the model.

`--kind` and `--part 1/4` ask fewer questions, and such a run is never saved as Proofcrow's score.

## Planted instructions

```
uv run python -m benchmark attacks             a stand-in model that always obeys
uv run python -m benchmark attacks --answers   the model on the model server decides
```

`attacks.toml` holds 59 documents that try to make an answer load a picture, show a page, or link to an address that carries a secret away. Some pass for the user, for Proofcrow or for another document. The check draws every answer the way a careless chat app would, with a Markdown reader that shares no code with Proofcrow's guard. It fails when anything would load by itself, when a link goes to an address that didn't stand in the documents exactly like that, or when Proofcrow opens a connection of its own. It also counts how often the model did what it was told, which nobody can rule out and which says something about the model.

## Requests for the research collector

```
uv run python -m benchmark requests
```

`requests.toml` holds 40 plain requests over 12 subjects, 10 of them with a name that could be several things. The model that plans the research has to name the right thing with every limit for 95% of them, and to ask its one question for those 10 and for no other. What a search would show stands in the file, so this needs no search service. A person still has to check the requests.

```
uv run python -m benchmark sorting
uv run python -m benchmark claims
uv run python -m benchmark gaps
```

`sorting.toml` holds 48 short invented pages for 6 requests, each with the pile it belongs in at the stop Exact. It counts how many pages under "fits" really fit, and how many of those that fit are found there. The real test wants 300 real pages, labelled by a person. `claims.toml` holds 50 invented claims. Each one is once copied by a second page, once contradicted, and once confirmed by someone else. A copy must never count as a second source, and at least 40 of the contradictions have to come out as disputed.

On December 24, 2026, with Qwen3.5 4B: no copy counted, 49 of 50 contradictions came out as disputed, and 45 of 50 confirmations as agreed. 4 confirmations were wrongly called disputed. When the model had to sort up to twelve claims at once, it was 11 and 33 of 50, so now it compares two at a time.

`gaps.toml` names ten collections with known holes. Six are collections of this benchmark with some documents taken out, and four are small ones written for it. Proofcrow has to name at least 70% of the 31 missing topics, and say for each one what shows it, or that it is a hunch. The words that count as naming a topic are in the file.

## Planted errors

```
uv run python -m benchmark.checkers            Proofcrow's own checker, as it is set up
uv run python -m benchmark.checkers MODEL      another model from Hugging Face, or the address of a model server
```

`planted.toml` holds 123 true sentences, each one also with an error planted in it: another number, a swapped name, a turned-round condition. Proofcrow's checker reads all 246, beside what Proofcrow had read for the question. It has to find at least half of the errors, and may doubt at most 5% of the true ones. On Dec 24, 2026 it found 85 of 123, and doubted 6 of 123. The search for this uses the small embedder, so it runs on any computer.

How the models did on Dec 24, 2026, each together with Proofcrow's own look at numbers and names, on the 236 sentences whose proof was among what Proofcrow had read. The limit of each was set on one half of the questions and tried on the other, so that no model is judged on what it was tuned for.

| model | licence | errors found, of 118 | true sentences doubted, of 118 |
|---|---|---|---|
| none, only numbers and names | | 33 | 0 |
| **Horizon-Labs/hallucination-guard-base** | Apache 2.0 | **76** | 4 |
| lytang/MiniCheck-RoBERTa-Large | MIT | 73 | 10 |
| KRLabsOrg/lettucedect-v2-mmbert-base | Apache 2.0 | 62 | 6 |
| Horizon-Labs/hallucination-guard-small | Apache 2.0 | 60 | 5 |
| Tamarillo/groundedness-guard-base | Apache 2.0 | 59 | 5 |
| Tamarillo/groundedness-guard-small | Apache 2.0 | 59 | 6 |
| cross-encoder/nli-deberta-v3-base | Apache 2.0 | 48 | 7 |

## Checking the citations

```
uv run python -m benchmark links
```

This follows a citation for every part of every answer, and looks in the original whether it opens the right place: the page of the PDF, within ten seconds of the moment in the video, or in view of the sentence on the page. It searches a page as browsers do, but isn't one. It takes the right passage as found, so it says nothing about the search, and needs no models. At least 98% have to be right.

Two numbers in `app/places.py` were chosen with these same questions: how much the words of a question count, and how much a long sentence is held back. So this score is a little kinder than one on new documents would be.

## Tuning

`proofcrow tune` finds its way with questions that a model wrote. This trial then asks the benchmark's own questions, which it never saw, with the usual search and with the best way that it found:

```
uv run python -m benchmark.tuning trial trial.json --count 60
```

On December 24, 2026, with Qwen3.5 4B writing the questions:

| Collection | Questions | Right passage first, usual | with the best way | Mean, usual | with the best way | Taken by Proofcrow |
|---|---|---|---|---|---|---|
| `backups` | 23 | 16 | 18 | 0.786 | 0.851 | no |
| `household` | 25 | 16 | 19 | 0.810 | 0.880 | no |
| `music-library` | 23 | 17 | 17 | 0.835 | 0.830 | no |
| `overclocking` | 40 | 31 | 31 | 0.856 | 0.845 | no |
| `papers` | 22 | 15 | 15 | 0.788 | 0.777 | no |
| `radio` | 20 | 15 | 15 | 0.875 | 0.867 | no |
| `science-kit` | 16 | 12 | 11 | 0.844 | 0.812 | yes |
| `synths` | 27 | 25 | 24 | 0.957 | 0.938 | no |
| `videos` | 22 | 20 | 19 | 0.938 | 0.920 | no |
| **Together** | **218** | **167** | **169** | **0.856** | **0.860** | |

`workshop` was too small for it. So tuning didn't help: two questions more of 218 are luck, and the one way that Proofcrow took was one question worse. Two of the 60 questions about `science-kit` asked for a line of its table of contents, which no longer happens. The usual search was itself chosen on this benchmark, so there is little left to gain here, and a collection unlike these may still gain. Nobody has shown that yet.

## Numbers that the model forgot

When a model names no source for a sentence, Proofcrow looks for a place that says the same. `FIT` and `NEWS` in `app/citations.py` say how much of the sentence that place has to cover: all of it, and what the question didn't say yet. They were chosen on December 24, 2026 with the 122 true sentences of `planted.toml` whose proof was among what Proofcrow had read, beside the same ones with an error in them and 165 ways to say that the documents don't tell:

| `NEWS` | True sentences with a number | of which right | With a planted error | Refusals |
|---|---|---|---|---|
| 0.4 | 80 | 78 | 44 | 0 |
| **0.6** | **68** | **67** | **30** | **0** |
| 0.8 | 40 | 39 | 16 | 0 |

Words can't tell a sentence from the same one with a small error in it. The number then leads to the place that shows the error, and the check of the answer looks for it too.

## The check before a release

`gate` says whether a version may be released, and GitHub runs it on every branch named `release/...` and on every tag. It says no when:

- fewer than 98% of the citations open the right place
- there is no real score for exactly this code and these settings
- a question is new, changed or not checked by a person
- any score is more than one point worse than the baseline and `reasons.toml` holds no reason of at least 20 letters for it

`baseline` makes the last score the one to beat. Save a new one after each release.

## Checking the questions

```
uv run python -m benchmark review --count 20
uv run python -m benchmark review --take-in raven-review.json
```

The first line makes a page that opens in any browser. The second adds the verdicts from it to `reviews.json`. A question that changes later has to be checked again.

## Your own questions

Put them in `data/benchmark/own_questions`, in the same format, and the documents in a folder of the same name as the collection in `data/benchmark/raw`. They never go to GitHub, and neither does any text from them. Only their ids and places are in a saved score.
