# Documents

A collection is a set of documents that you search together, such as the manuals of your synthesizers. You can have as many as you like, search one of them, or all at once.

## Your own files

[The app](app.md) takes in files that you drop on it. In a terminal:

```
proofcrow add "C:\Manuals\Synths"
proofcrow add ~/notes --to journal
```

The first makes a collection named after the folder, and `--to` chooses the name. Proofcrow reads PDFs, pictures of pages (`.png`, `.jpg`, `.tif`, `.bmp`, `.webp`), Word (`.docx`), PowerPoint (`.pptx`), Excel (`.xlsx`), saved web pages (`.html`), Markdown (`.md`) and text (`.txt`), in subfolders too. It names every file that it can't read. Your own files stay as they are.

**After a change, add the same folder again.** Only what is new, changed or gone is worked on. A file that you deleted leaves the collection. If you stop it halfway, nothing has changed yet and Proofcrow keeps answering from what was there. The same command goes on where it stopped.

A Proofcrow that is running notices by itself, and doesn't need a restart.

### PDFs and scans

Text that is in a PDF is taken as it is. Headings stay headings, tables stay tables, and every page keeps its number, so a citation opens the right page.

A page that is only a picture is read twice: by a small reader that runs on any computer, and by PaddleOCR-VL where there is a graphics card. If the two disagree on a number, the page is named at the end, so that you can check it. For small print, set `SCAN_DPI` to 300.

The first time, the readers are downloaded: about 500 MB, and 2 GB more for PaddleOCR-VL. After that no internet is needed.

## Websites

```
proofcrow website --url https://docs.example.com/guide --out example_docs --dry-run
proofcrow website --url https://docs.example.com/guide --out example_docs
proofcrow ingest --corpus example_docs
```

Proofcrow follows the links below that address and leaves the rest of the site alone. `--dry-run` only lists what it would collect, and `--max-pages 200` sets an end. The last line makes what was collected searchable. Every collector ends by telling you that line.

Proofcrow waits between two pages, and does what the site's `robots.txt` says. Pages that it may not collect are listed. If the site is yours, or its owner lets you, add `--with-permission`.

## GitHub

```
proofcrow github --repo owner/project
proofcrow github --repo owner/project --what issues releases --max-issues 500
```

This collects issues, discussions and release notes, each with all its comments. Put a token in the environment as `GITHUB_TOKEN`: with one you get 5,000 requests an hour in place of 60, and GitHub only sends discussions with one. If GitHub stops answering, Proofcrow says that the rest is missing, and the same command gets it.

## Videos

The words that are spoken in a video become a document, and a citation opens the video at that moment. This needs [yt-dlp](https://github.com/yt-dlp/yt-dlp), which reads YouTube. Update it whenever YouTube stops working.

```
proofcrow video-list --channel "https://www.youtube.com/@SomeChannel/videos" --out channel.json
proofcrow video-list --channel "https://www.youtube.com/@SomeChannel/videos" --print-titles > titles.txt
proofcrow videos --metadata channel.json --titles titles.txt --out some_channel
proofcrow ingest --corpus some_channel
```

Between the second line and the third, take the titles that you don't want out of `titles.txt`. `--resume` goes on after an interruption, `--no-auto-subs` leaves out captions that YouTube made by itself, and `--threshold 85` is less strict about titles that changed a little.

## OBS plugins

```
proofcrow plugins --input plugins.txt --dry-run
proofcrow plugins --input plugins.txt
proofcrow ingest --corpus obs_plugins
```

`plugins.txt` holds the name of each plugin and its addresses:

```text
# Plugin name
https://obsproject.com/forum/resources/plugin-name.1234/
https://github.com/author/obs-plugin-name
```

Proofcrow finds the updates, reviews and history of each, and its discussion. At the end it lists what it couldn't read, and `--resume` tries that again. Discussions are read up to 30 pages, or all of them with `--max-discussion-pages 0`.

## Facts that connect your documents

```
proofcrow facts
proofcrow facts --status
```

Proofcrow can collect the facts in your documents beforehand, for questions that no single passage answers. [Questions and answers](answers.md#facts-from-many-documents) says what that brings and what it takes.

## What there is, and removing it

```
proofcrow collections
proofcrow remove some_channel
proofcrow remove manuals --missing
```

`proofcrow remove` says what will go, and asks first: the collection, and Proofcrow's own copy of its documents. Your own files stay as they are. What Proofcrow collected from the web would have to be collected again, so `--keep-documents` leaves the copy there, and `proofcrow ingest` brings the collection back.

When you delete a file from a folder and add the folder again, it goes from the collection too. A folder that you moved or renamed is recognised, as long as its files are the same. Documents from a drive that isn't connected stay, and `--missing` takes out every document whose file isn't there any more.

## How a document is taken in

Proofcrow cuts each document at its headings, and a long section between paragraphs or sentences, into passages of up to 400 tokens. Every passage gets the title of its document, the headings it is under and its page. The passages and their vectors are kept in [LanceDB](https://lancedb.com), and what belongs to which collection in SQLite, both as files in your data folder. All changes take effect in one step at the end.

With `PASSAGE_NOTES = true` in your [settings](settings.md), the model also writes a line about each passage, so that it is found by what it is about. That is one request for each passage and can take hours.
