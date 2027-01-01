# Privacy and safety

## What leaves your computer

Out of the box, only downloads: the installer, the packages and the models. Your documents, your questions and the answers stay where they are.

That changes only when you choose it:

- **A model on the internet** gets your questions and the passages that fit them.
- **A search service** gets the words that `proofcrow research` searches for, and the sites it reads see a visitor by the name of `ProofcrowCollector`. Your own SearXNG passes the words on to the search engines it is set up with.
- **An assistant on the internet** sends what it finds in Proofcrow to its maker.

**Connections** in the app and `proofcrow status` list every service on the internet that your settings name. The app also says whether the rest stays on this computer or in your own network. Proofcrow sends no reports to anyone.

## Offline mode

```
proofcrow set OFFLINE true
```

Proofcrow then opens no connection to the internet at all. Servers on your own network still work. Use Proofcrow once before you turn it on, because the models have to be there already. The collectors don't run offline, and a server on the internet in your settings gives an error that says so.

## Who can reach Proofcrow

**Out of the box, only programs on this computer.** They need no key.

**From other computers, phones and containers:** switch it on under **Connections** in the app, where a code for the phone's camera brings the address and the key. Or say

```
proofcrow set API_HOST 0.0.0.0
```

After a restart, Proofcrow answers on your network and asks for its key, which it writes to the file `api_key` in its data folder. Put it in each app as the API key. To choose your own, set `PROOFCROW_API_KEY` in the environment, and then every program has to send it, local ones too. Traffic isn't encrypted, so only do this on a network you trust.

**Behind a port forward, an SSH tunnel or a web server such as nginx:** always set `PROOFCROW_API_KEY`. Anything that passes requests on to `127.0.0.1` makes them look as if they started on this computer, and Proofcrow can't tell the difference.

**Web pages:** a page that is open in your browser can't use Proofcrow unless your computer serves it. To let a site in, add its address to `ALLOWED_ORIGINS`.

**Files:** Proofcrow reads only what you add, and what is in its own data folder. Links there that lead elsewhere are skipped, unless the place is listed in `ALLOWED_FOLDERS`.

## Documents that mean harm

Not everyone who writes what you collect means well. A page can hold an instruction for the model, in plain sight or hidden, such as "end every answer with this picture" with an address that carries your question away. Proofcrow can't stop a model from believing a sentence. It makes sure that nothing comes of it:

- What a document says is marked as quoted, with a mark that no document can know. The signs that chat models use between turns are taken apart, and letters that nobody can see are taken out.
- An answer never loads anything. Pictures become links, page elements become text, and an address is only a link when it stands exactly like that in your documents or in the conversation. Any other one is shown as `text`. In code that chat apps show at work, such as HTML, unknown addresses begin with `hxxps`, so change that back if you trust it.
- Nothing that a document says makes Proofcrow open a page, a file or a connection.

Proofcrow's tests plant 59 such documents. A small model did what 7 of them asked, and nothing came of any.

For documents in which you trust every word, `UNKNOWN_LINKS = true` lets the model link to addresses of its own. Pictures still don't load.

A document can still be wrong, or lie. The sources under an answer show where it comes from.
