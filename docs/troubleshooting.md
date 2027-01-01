# When something doesn't work

Begin with `proofcrow status`. It checks everything that an answer needs, and says what is wrong. What Proofcrow did last is in the file `proofcrow.log` in its data folder.

## The computer doesn't know the command proofcrow

Open a new terminal. The installer told your computer about the command, and terminals that were open before don't know it yet.

## Another program uses the port

Only one program can have a port, and Proofcrow's usual one is 8765. A Raven, which is what Proofcrow was called before, also uses that one. Give Proofcrow another port, and start it again:

```
proofcrow set API_PORT 8766
```

Chat apps then find it at `http://localhost:8766/v1`.

## The model server isn't answering

The program that runs your models isn't there. Start Ollama, TabbyAPI or whichever you use, and run `proofcrow setup` again if you changed programs. `proofcrow set ANSWER_SERVER_URL` shows where Proofcrow looks.

## The model reached its length limit before it wrote an answer

Some models think before they answer, and used up the length of the answer for that. Raise `MAX_NEW_TOKENS`, or turn thinking off:

```toml
ANSWER_OPTIONS = { reasoning_effort = "none" }
```

## More than this model may read at once

Give the model a longer context in its program. For Ollama, `proofcrow setup` does that. Otherwise lower `CONTEXT_MAX_TOKENS` and `HISTORY_MAX_TOKENS`.

## Answers take very long

- **The model doesn't fit in the memory of the graphics card,** so a part of it runs on the processor. `ollama ps` shows how much. Take a smaller model.
- **There is no graphics card.** Then lower `CONTEXT_MAX_TOKENS` to 4000, so that the model has less to read, and set `GUIDED_SEARCH = false`.
- **The first question after a start** also loads the models.

## These folders were read with another embedder

Vectors of two embedders can't be compared, so Proofcrow doesn't search a mix. Run `proofcrow ingest` to read every folder again, or set the old `EMBED_MODEL` back.

## An app says that Proofcrow needs its key

The app isn't on this computer, runs in a container, or uses a network address where `localhost` would do. Give it the key from the file `api_key` in Proofcrow's data folder.

## An app doesn't show my collections

Refresh its list of models. If it stays empty, open `http://localhost:8765/v1/models` in a browser. If that doesn't answer, Proofcrow isn't running: `proofcrow start`.

## Windows warns about the installer

Windows doesn't know programs that few people have downloaded. The warning says who made it, or that nobody signed it. If you got it from the place where Proofcrow is published, choose More info, and Run anyway.

## A scan was read wrongly

Set `SCAN_DPI` to 300 for small print, and add the folder again after changing the file. Pages whose numbers the two readers saw differently are named when they are read.

## YouTube videos can't be collected

Update yt-dlp. YouTube changes often, and only its newest version keeps up.

## Proofcrow names a line in settings.toml and doesn't start

The message says what the line should be. Correct it, or take it out to go back to the usual value.
