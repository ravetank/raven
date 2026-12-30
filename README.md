# Proofcrow

<img src="docs/logo.svg" alt="Proofcrow, with a bird that is a quotation mark" width="420">

Proofcrow answers questions from your own documents, on your own computer. Every answer links to the page, the paragraph or the moment in a video that it comes from, so you can check it with one click.

- **Yours stays yours.** The search, the reading and the answers run on your computer. Nothing leaves it unless you connect a service on the internet, and then Proofcrow says what goes there. [Offline mode](docs/privacy.md#offline-mode) closes the internet off altogether.
- **It reads what you have:** folders of PDFs, scans, photos of pages, Word, PowerPoint, Excel, web pages, Markdown and text, and what it collects for you from websites, GitHub projects and YouTube channels.
- **It looks twice.** When an answer is spread over several documents, the model says what is still missing and Proofcrow searches for that.
- **It doubts itself.** Sentences that your documents don't clearly support are named under the answer.
- **It finds sources for you.** Say what you want to know about, and Proofcrow searches the web, sorts what it finds by how well it fits, compares what the sources claim, and shows you what is missing. You decide what goes in.
- **It works with what you use:** any model in Ollama, TabbyAPI, LM Studio, llama.cpp or vLLM, or a service such as OpenAI or Claude, and chat apps and assistants that speak the OpenAI language or MCP.

## Start

Get the download for your computer and run it. It installs for your account and needs no administrator.

| | |
|---|---|
| **Windows 10 and 11** | Run `proofcrow-VERSION-windows-x64.exe` |
| **Linux** | `sh proofcrow-VERSION-linux-x64.run` |

Then open **Proofcrow** from your programs. It helps you choose a model, takes in your documents, and answers. [The app](docs/app.md) says what it can do.

Everything also works in a terminal. The command there is `raven`, which was Proofcrow's first name:

```
raven setup                          find or fetch the models that Proofcrow needs
raven add "C:\Manuals\Synths"        your documents
raven ask "how do I save a scene?"   an answer with its sources
raven open                           the app
raven start                          run it for chat apps and assistants
```

`raven setup` tells you how to get [Ollama](https://ollama.com/download), which is free, if you don't run models yet. Any computer will do, and a graphics card with 8 GB or more makes the answers better and much faster. [Installing](docs/install.md) has the details, and how to upgrade, go back and remove Proofcrow.

## The handbook

| | |
|---|---|
| [Installing](docs/install.md) | What you need, upgrading, going back, removing, and running it from this repository |
| [The app](docs/app.md) | Asking, sources, the library and adding documents in Proofcrow's own window |
| [Documents](docs/documents.md) | Folders, scans, websites, GitHub, videos, and keeping collections up to date |
| [Questions and answers](docs/answers.md) | Sources, sentences to check, searching twice, facts from many documents |
| [Research](docs/research.md) | Finding sources on the web, and what is missing in a collection |
| [Chat apps, assistants and programs](docs/apps.md) | Open WebUI, SillyTavern, RisuAI, MCP, and the addresses for your own programs |
| [Models](docs/models.md) | Which model does what, and how to choose others |
| [Privacy and safety](docs/privacy.md) | Who can reach Proofcrow, what leaves your computer, and documents that mean harm |
| [Settings](docs/settings.md) | Every one of them, explained |
| [When something doesn't work](docs/troubleshooting.md) | |
| [Working on Proofcrow](docs/developing.md) | How it is built, its tests, and how its answers are measured |

## How good is it?

Proofcrow is measured with 292 fixed questions over ten collections, and a change that makes the answers worse can't be released without a reason. [benchmark/README.md](benchmark/README.md) has the figures and how to measure your own setup.

## What changed

[CHANGELOG.md](CHANGELOG.md) says what is new, and what to do when you come from an older version.

## What it is made of

[NOTICES.md](NOTICES.md) names every package and model that Proofcrow uses, with its makers and its licence.
