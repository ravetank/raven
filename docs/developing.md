# Working on Raven

```bash
uv sync --extra cpu                      # everything, tools included. See docs/install.md for other cards
uv run pytest                            # the tests. They need no graphics card and no models
uv run ruff check .                      # look for mistakes in the code
uv run python -m tools.scan_packages     # look for known vulnerabilities in the packages
uv run python -m tools.check_licences    # look for licences that wouldn't allow passing Raven on
uv run python -m tools.notices           # write NOTICES.md again after the lock file changed
uv run python -m tools.settings_page     # write docs/settings.md again after changing a setting
```

GitHub runs these for every push, on Linux and Windows. There the tests run in three parts side by side, and `uv run pytest --part 2/3` is the second of them. The tests use the real Raven, LanceDB, SQLite and FastAPI. The models are small stand-ins, in `tests/fakes.py`.

## Where things are

| | |
|---|---|
| `app/cli.py` | the command `raven` |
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
| `config/settings.py` | every setting, its usual value and its explanation |
| `benchmark/` | how well Raven finds and answers |

## Measuring

How well Raven finds and answers is measured apart from the tests, with 292 fixed questions over ten collections:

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
- **A licence for Raven itself** isn't chosen yet. [NOTICES.md](../NOTICES.md) names all its parts and their licences, and all of them allow a closed or an open Raven.

## The downloads

```bash
uv run python installer/package.py linux --uv /path/to/uv
```

This makes `dist/raven-VERSION-linux-x64.run`. For Windows it prepares the files, and [Inno Setup](https://jrsoftware.org/isinfo.php) makes the program from `installer/raven.iss`. The workflow "Installers" makes both, and does with them what people do: install, set up, ask, upgrade, go back and remove.
