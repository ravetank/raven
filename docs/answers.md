# Questions and answers

```
proofcrow ask "how do I save a scene?"
proofcrow ask "how do I save a scene?" --in synths
```

The first searches everything, and `--in` only one collection. In a [chat app](apps.md) you choose the collection where you choose a model, and `all` is every one of them.

Proofcrow uses the whole conversation. A follow-up question such as "and how many can I have?" is searched together with the questions before it. Pictures can't be read, and Proofcrow says so.

## Sources

The model puts a number behind each sentence, and Proofcrow makes that number a link to the place it stands for: the page of a PDF, the moment of a video, or the sentence on a web page, which the browser scrolls to and marks. The list under the answer holds what the answer cites. If an answer has no numbers, the list holds what the model read, and says so. A number that stands for nothing is taken out.

Small models often forget the numbers. Then Proofcrow adds them itself, behind each sentence that one place in your documents surely says too. In a trial with 122 true sentences it did so for 68, and 67 of those numbers led to the right place. `ADD_CITATIONS = false` leaves only what the model named.

Proofcrow finds the sentence by the words and numbers that it shares with the answer. That says where a sentence comes from, and not that the model understood it, so the link is there for you to check.

Your own files open from Proofcrow itself, and only files that are in a collection.

## Sentences to check

Proofcrow reads every answer again, beside the text that the model had read. A number or a name that stands nowhere in that text gets its sentence marked, and so does a sentence that the text doesn't support. They stand at the end, under "Better check this yourself", each with the place that comes closest.

On 246 test sentences this finds two of three planted errors, and doubts one true sentence in twenty. So a mark means that you should look, and no mark is no proof.

The model for this is `CHECKER_MODEL`, a download of 1.2 GB. On a graphics card you won't notice it, and on a processor it takes a second or two for each sentence, after the answer is there. `CHECKER_MODEL = ""` leaves only the look at numbers and names, which takes no time and finds one error in four. `CHECK_ANSWERS = false` turns all of it off.

## Searching more than once

Some answers are spread over several documents. A log says that a power supply tripped, and only the invoice says what that one cost. The first search finds the log. Then the model says what is still missing, and Proofcrow searches for that, up to three times. After that the model answers from everything that was found.

In Proofcrow's tests, 91 in 100 questions of this kind then have all they need, in place of 78.

It takes one short reply of the model more before the first words appear. A model that thinks for a long time before it says anything makes every answer wait longer. `GUIDED_SEARCH = false` turns it off. Proofcrow only ever searches your collections, whatever a document or a model says.

## Facts from many documents

Some questions have no answer in any single passage: which of three machines is the quietest, or what the part costs that someone names in another document. For those, Proofcrow can collect the facts in your documents beforehand:

```
proofcrow facts                      every folder, or on where it stopped
proofcrow facts --corpus synths      one folder
proofcrow facts --status             how far it is
proofcrow facts --remove synths      forget the facts of a folder
```

A model reads every passage once and lists what it says, each fact with its version, its date and the exact words. Proofcrow keeps a fact only when those words are in the passage, and so is every number. That is one request for each passage, so a large collection takes a night. Stop it with Ctrl+C whenever you like: what is there is used already, and the next run goes on. After adding documents, run it again, and only what is new or changed is read. A fact from a document that has changed since is never used.

With facts, a question first finds the facts that fit it, and then the facts about what those name. The model reads them as a table beside the passages, with the instruction to keep versions, dates and products apart. In Proofcrow's tests, 86 in 100 such questions have all they need when every collection is searched, in place of 77.

By default the model that writes the answers does the reading. `FACTS_SERVER_URL`, `FACTS_MODEL` and `PROOFCROW_FACTS_KEY` choose another one, and `CONNECT_FACTS = false` leaves the facts out of the answers.

## A search that suits your documents

Service manuals, chat logs and recipes are looked for in different ways. Proofcrow can find out what suits one of your collections:

```
proofcrow tune synths
proofcrow tune --show              what was found for every collection
proofcrow tune synths --undo       back to the usual search
```

Your model writes 120 questions about passages picked at random, so it is known which passage answers each. Proofcrow tries several rerankers and ways of putting finds in order on them, and leaves out rerankers that take more than two seconds on this computer. `--within 5` allows five.

Among many ways, one always looks good by luck. So the best way is judged only on questions that it wasn't chosen with, and Proofcrow takes it only when it is clearly better than the usual one. Often nothing is, and then nothing changes. In Proofcrow's own trial tuning didn't help: the usual search stayed for eight of nine collections, and was as good for the ninth. So try it when a collection keeps finding the wrong things. The rerankers are downloads of about half a gigabyte to a bit over one, and Proofcrow asks first. With a graphics card it takes minutes, and without one it can take a night. You can stop it at any time, and the questions so far are used again.

What was found holds until you choose another embedder or reranker in the settings.

## How a question is answered

1. Proofcrow searches the collection by meaning and by words.
2. A reranker reads the question together with the thirty best finds. Its opinion, the closeness in meaning and the matching words decide the order.
3. The model reads the best passages with the text around them, up to `CONTEXT_MAX_TOKENS`, says what is missing, and Proofcrow searches again.
4. The model writes the answer, and Proofcrow links its numbers to the places they stand for.
5. The checker reads the answer once more.
