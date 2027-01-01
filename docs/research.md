# Research

Proofcrow finds sources on the web for what you want to know, sorts them, and lets you choose what goes into a collection.

```
proofcrow research "sourdough bread at 2,000 metres altitude, how to change hydration and proofing"
```

It says back what it understood. When a name could be several things, it asks one question. Then the model plans searches for each kind of source, reads what they find, sees what is still missing and searches again. Good sources that a page links to are read too.

```
proofcrow research --list                 everything you researched
proofcrow research --show NAME            what one of them found
proofcrow research --go-on NAME           go on with one that was stopped
```

## Who searches

Choose a search service with `SEARCH_SERVICE`, and put your key in the environment as `PROOFCROW_SEARCH_KEY`:

| Service | What you need | Usual price of 1,000 searches |
|---|---|---|
| `tavily` | a key | $8 |
| `exa` | a key | $7 |
| `brave` | a key | $5 |
| `searxng` | your own [SearXNG](https://docs.searxng.org), with `json` among the formats in its settings, at `SEARCH_SERVER_URL` | nothing |
| none | pages to begin with: `--start https://example.com` | nothing |

The words of your searches go to that service. Proofcrow tells you the likely cost first and never goes past `RESEARCH_LIMIT`, which is 25 cents unless you change it. If the model that plans is a paid one, put its price in `RESEARCH_MODEL_PRICE`, so that it counts too.

## How strict it is

Every page lands in one of three piles: it fits, it doesn't fit, or it doesn't say. The words on the page that decided it are shown with it. You choose how strict to be with `--stop`:

| | What fits |
|---|---|
| `exact` | exactly this thing, with every limit you named, and the page says so |
| `close` | exactly this thing, whatever it says about the limits |
| `related` | also its family, such as every board of the same kind |
| `wide` | also the subjects beside it |

```
proofcrow research --show NAME --stop related --never Haswell
```

Changing the stop only sorts again, so it is there at once and costs nothing. A rule such as `--never Haswell` holds at every stop.

## What the sources claim

```
proofcrow research --show NAME --claims
```

This compares what the pages say: agreed when at least two independent sources say it, and disputed when they contradict each other. Pages that copied each other count as one. Proofcrow doesn't say who is right.

The model compares two claims at a time. In a test with a small one it found 49 of 50 contradictions, and called 4 of 50 claims disputed that really agreed. So read both pages before you believe a dispute.

## You decide what goes in

```
proofcrow research --collect NAME --into fantom --pages 1 3 5-9
```

Nothing enters a collection without this. A page that you take off the list with `--remove` stays out of later research too.

## What you didn't know to ask for

```
proofcrow research --topics NAME
```

Proofcrow suggests subjects beside yours that would help you. It first counts what your pages speak of and never explain, then the model says why it matters to you. Each topic shows the pages behind it. One that only comes from what the model knows is marked as a hunch, and there are three of those at most.

## What is missing in a collection

```
proofcrow research --gaps fantom
```

The gap finder looks for links to pages that aren't there, chapters that the text points to, parts missing in a row, and names that many documents use and none is about. The model picks what matters from these. What it left out stands in a shorter list below, because small models leave out a lot. It also lists very short documents, documents older than three years, and questions that the collection had no answer to.

Those questions are kept on this computer only, and `REMEMBER_UNANSWERED = false` turns that off.

## Proofcrow is a polite guest

It gives its own name, `ProofcrowCollector`, does what a site's `robots.txt` says, waits between two pages of a site, and doesn't read sites that ask not to be read by AI models. It never tries to get round a refusal, a sign-in or a check for robots. Such pages are listed with their link, so that you can open them yourself. No page can lead it to a device on your own network.
