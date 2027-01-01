# Working on Proofcrow

```bash
uv sync --extra cpu                      # everything, tools included. See docs/install.md for other cards
uv run pytest                            # the tests. They need no graphics card and no models
uv run ruff check .                      # look for mistakes in the code
uv run python -m tools.scan_packages     # look for known vulnerabilities in the packages
uv run python -m tools.check_licences    # look for licences that wouldn't allow passing Proofcrow on
uv run python -m tools.notices           # write NOTICES.md again after the lock file changed
uv run python -m tools.settings_page     # write docs/settings.md again after changing a setting
```

GitHub runs these for every push, on Linux and Windows. There the tests run in three parts side by side, and `uv run pytest --part 2/3` is the second of them. The tests use the real Proofcrow, LanceDB, SQLite and FastAPI. The models are small stand-ins, in `tests/fakes.py`.

## Where things are

| | |
|---|---|
| `app/cli.py` | the command `proofcrow` |
| `app/api.py` | the service, in the OpenAI form |
| `app/assistants.py` | the connection for assistants, by MCP |
| `app/adding.py`, `app/ingest.py` | from documents to passages |
| `app/reading.py`, `preprocess.py` | PDFs, scans and pictures |
| `app/splitting.py`, `app/embedder.py`, `app/store.py` | passages, their vectors, and where they are kept |
| `app/retriever.py`, `app/ordering.py`, `app/reranker.py` | searching, and the order of what was found |
| `app/guided.py`, `app/facts.py` | searching again, and facts from many documents |
| `app/query.py`, `app/model_server.py`, `app/claude.py` | the question to the model, and its server |
| `app/citations.py`, `app/places.py`, `app/checker.py`, `app/guard.py` | what happens to an answer on its way out |
| `app/research/` | finding, sorting and comparing sources on the web |
| `app/installed.py`, `installer/` | installed versions, and the downloads |
| `scraper.py`, `github_scraper.py`, `batch_scraper.py`, `yt_*.py` | the collectors |
| `app/pages.py`, `app/web/` | Proofcrow's own app: what it asks for, and its pages. They are plain files, with nothing to build |
| `app/answering.py`, `app/conversations.py`, `app/library.py`, `app/jobs.py`, `app/viewer.py`, `app/controls.py` | what stands behind those pages: answers, earlier questions, collections, work in line, sources, settings |
| `app/product.py` | the product's name, in one place |
| `window/` | the window around the app, in Rust with Tauri |
| `config/settings.py`, `config/in_words.py` | every setting, its usual value and its explanation, and its title and effects for the app |
| `benchmark/` | how well Proofcrow finds and answers |

## The app

`uv run python -m tests.stand` starts the whole of Proofcrow with stand-ins for the models, with documents in it, and says where its pages are. With `--empty` behind it, it is a first start, and with `--many` it has thirty collections.

GitHub uses the app in Edge, Firefox and WebKit for every change to it (`tests/browser/`), looks for barriers with axe, and keeps a picture of every page. `python tools/show_pictures.py read LOG FOLDER` takes them out of the log. The window is built and opened on both systems with the installers.

A new setting needs its line in `config/settings.py` and its title in `config/in_words.py`, and is in the app then. A test stops when one is missing.

## Measuring

How well Proofcrow finds and answers is measured apart from the tests, with 292 fixed questions over ten collections:

```bash
uv run python -m benchmark prepare         # fetch the documents, about 140 MB, once
uv run python -m benchmark run --answers   # ask everything and score it
uv run python -m benchmark compare A B     # two saved scores side by side
```

[benchmark/README.md](../benchmark/README.md) explains it. A branch named `release/...` can't pass GitHub's checks when a score got worse by more than one point and no reason is written down.

## What is known, and still open

Faults that were found are fixed with a test that failed before. This is what is left:

- **Real computers.** Everything was tried on GitHub's Linux and Windows Server computers, without a graphics card. Windows 10 and 11, and NVIDIA cards, still have to be.
- **Model servers.** Ollama and llama.cpp were tried for real. TabbyAPI and the paid services were tried with stand-ins that speak as their documentation says.
- **Chat apps.** A real Open WebUI 0.14.3 is asked on GitHub, and its saved chat holds the answer, the links and the sources. Nobody has looked at how it draws them. SillyTavern and RisuAI haven't been tried.
- **The scores.** Nobody but a model has checked the benchmark's questions yet.
- **Many files that say almost the same,** such as logs of tuning runs, are hard to tell apart when everything is searched at once. Asking inside their own collection helps.
- **The Windows installer isn't signed,** so Windows warns about it.
- **A licence for Proofcrow itself** isn't chosen yet. [NOTICES.md](../NOTICES.md) names all its parts and their licences, and all of them allow a closed or an open Proofcrow.

## The downloads

```bash
uv run python installer/package.py linux --uv /path/to/uv
```

This makes `dist/proofcrow-VERSION-linux-x64.run`. For Windows it prepares the files, and [Inno Setup](https://jrsoftware.org/isinfo.php) makes the program from `installer/proofcrow.iss`. The workflow "Installers" makes both, and does with them what people do: install, set up, ask, upgrade, go back and remove.
