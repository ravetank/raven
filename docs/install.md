# Installing

## What you need

| | At least | Better |
|---|---|---|
| **Computer** | Windows 10 or 11, or Linux, with an Intel or AMD processor | |
| **Memory** | 8 GB | 16 GB |
| **Graphics card** | none | NVIDIA with 8 GB or more, GTX 10 series or later |
| **Disk** | 6 GB for Proofcrow and its models | 30 GB with a larger model |

Proofcrow uses NVIDIA cards. With a card by AMD or Intel its own parts run on the processor, and the models in Ollama can still use the card.

The models themselves run in a program of your choice. [Ollama](https://ollama.com/download) is the simplest, and `raven setup` does the rest with it. Proofcrow also finds TabbyAPI, LM Studio, llama.cpp and vLLM when they run on your computer.

## With the installer

| | |
|---|---|
| **Windows** | Run `proofcrow-VERSION-windows-x64.exe` |
| **Linux** | `sh proofcrow-VERSION-linux-x64.run` |

It picks what fits your graphics card, and fetches Python and Proofcrow's packages from their makers: about 1 GB without a card, 3 to 4 GB with one. It installs for your account and needs no administrator. On Windows it also fetches WebView2 from Microsoft when it is missing, which shows the app's pages. Open a new terminal afterwards, so that it knows the command `raven`.

**Proofcrow** is now among your programs, and its first page helps you choose the models. In a terminal, this does the same:

```
raven setup
```

It looks for programs that run models, asks before it downloads anything, and keeps your choices in your [settings](settings.md). In Ollama it gives the model that writes a second name, which begins with `raven-`. That one may read more at once and takes no space of its own. Without a larger graphics card it also turns off the thinking that some models do before they answer, because that takes minutes on a processor.

## Where things are

| | Windows | Linux |
|---|---|---|
| **Proofcrow** | `%LOCALAPPDATA%\Raven` | `~/.local/share/raven` |
| **Your documents, collections and settings** | the folder `data` there | the folder `data` there |

The command `raven`, these folders and the settings that begin with `RAVEN_` keep Proofcrow's first name, so that what you wrote down or connected goes on working.

To keep your data somewhere else, choose the place on a page of the Windows installer, or on Linux with `--data`:

```
sh proofcrow-VERSION-linux-x64.run --data /big/disk/raven
```

To copy or move everything that is yours, copy that folder while Proofcrow is stopped.

## Upgrading, going back, removing

**Upgrade** by running a newer installer. The new version is tried before it takes over, and the old one stays.

```
raven versions      the installed versions
raven rollback      go back to the one before
```

**Remove** Proofcrow under Settings, Apps on Windows, and with `raven uninstall` on Linux. Your data stays where it is until you delete its folder yourself.

## Starting it with your computer

```
raven autostart on
```

Proofcrow then starts when you sign in. `raven autostart off` ends that, `raven stop` stops the one that is running, and `raven status` says how it is.

## From this repository

You need Git and [uv](https://docs.astral.sh/uv/). Choose the line for your graphics card:

```
uv sync --extra cu132     NVIDIA RTX 20 series and later, with driver 580 or later
uv sync --extra cu126     older NVIDIA cards, such as the GTX 10 series
uv sync --extra cpu       no NVIDIA card
```

Then `uv run python -m app.cli` takes the place of `raven` everywhere in this handbook. Your data is in the folder `data` of the repository, or wherever `RAVEN_HOME` says.
