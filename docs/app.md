# The app

Proofcrow has its own app: a window in which you ask, see what an answer rests on, look after your collections and add documents. Everything in it also works in a browser, on a phone too.

## Opening it

| | |
|---|---|
| **Windows** | **Proofcrow** in the start menu |
| **Linux** | **Proofcrow** among your programs |
| **Command line** | `proofcrow open`, or `proofcrow open --browser` for your browser |
| **Any browser** | `http://localhost:8765/app/` while Proofcrow runs |

The window starts Proofcrow when it isn't running, and ends it again when you close the window. A Proofcrow that ran before, because it [starts when you sign in](apps.md) or because you started it for a chat app, goes on.

It opens dark, and it loads nothing from the internet: its letters, pictures and program are Proofcrow's own files.

The first time, it helps you choose the model that writes the answers, and says for each choice what leaves your computer. `proofcrow setup` does the same in a terminal.

## Asking

Type a question and press Enter. While the answer is being made you see what was found, what Proofcrow looks for again, and the words as they come. **Stop**, or Escape, ends it, and what was written stays.

Each number behind a sentence opens the words it rests on beside the answer, marked in yellow. A dotted sentence goes further than its source: you can look at what the source says, or leave the sentence out. **Copy with sources** and **Save as a file** take the answer with you.

Your questions stay on your computer, and you can find them again, rename them and remove them. To keep none, set `REMEMBER_CONVERSATIONS = false`. Chat apps keep their own, so what you ask there isn't in this list.

### The source beside the answer

- **A PDF or a scan** shows its page as a picture, with the words marked on it. You can turn pages, make them larger, and see them dark or as they were printed. The text of the page stands below, for copying and for screen readers.
- **A video** shows what is said around the moment, with the words marked. Nothing goes to YouTube until you press Play.
- **Text and web pages** open at the words, with everything before and after them.

**Open the file** shows the document itself. If you removed a document since, its answer still shows what the model read of it.

## Adding documents

Drop files or folders anywhere on **Add documents**. Proofcrow keeps a copy of files that you drop, because a browser doesn't say where they lie. For a folder that goes on changing, paste its place instead: Proofcrow reads it there, and **Look for changes** in the library brings it up to date.

A link can be a page, a whole site, a GitHub project, or a video, playlist or channel on YouTube. Proofcrow looks at it first and tells you what is there.

You can ask about the first documents while the others are still being read. Reading goes on after a restart where it stopped, and it can be paused and stopped. A file that couldn't be read is named with the reason.

## The library

Collections and documents can be found, sorted and renamed. A collection keeps the plain name that chat apps know it by, whatever you call it here.

**Remove** can be undone until the next day. Your own files are never touched, and a file that you took out stays out when its folder is read again.

## Research

Say in your own words what you want to know more about. Proofcrow shows how it understood you, asks when it could mean two things, and says what the searches would cost. Then it reads the pages and shows which ones fit, with the words on the page that say so.

- **How strict** goes from pages that match everything you said to pages that only touch on it. Moving it sorts again what was read, so it costs nothing.
- **What always holds** lists what every page has to be about or must not be. Drop a rule, or add one.
- **More like this** looks for pages like one that you like. **Remove** keeps a page out of later research too.
- **You didn't ask, but** suggests side topics, each with the pages that led there. One that no page led to is called a hunch.
- **What the sources agree on** compares their claims. It shows who says what, and which claims contradict each other.
- **Collect** puts the pages that fit into a collection. Nothing gets in before that.

A page that refuses is listed, and Proofcrow doesn't try to get round it. Sorting and comparing are done by your model, so look at the words it shows before you rely on them. [Research on the web](research.md) says how it works, and does the same from the command line.

**What's missing**, in the library, looks at a collection the other way round: questions that had no answer, things that its documents name and never explain, and thin or old documents. Each leads to a search for sources.

## Facts, and how well the search does

**Facts**, in the library, has your model read every passage once and keep what it states, by subject, with the version, the date and the words. Look through them, find one, and keep the subjects that matter to you at the top. Proofcrow uses them for questions that no single passage answers. It is a request for each passage, so a large collection takes a while. You can go on asking and adding documents meanwhile, pause it, and close the page.

**Search quality** has your model write questions whose answers it knows, and counts how often the search puts the right passage first. It tries other ways of searching too, and takes one only when it is clearly better. Mostly none is, and the page then says so. It also shows the questions that the search had trouble with.

[Answers](answers.md) says how both work.

## Connections

- **What leaves this computer** lists every service on the internet that your settings name, and the setting that has it so. **Stay offline** closes all of it.
- **Chat apps** get an address to paste.
- **AI assistants**: Proofcrow finds Claude Desktop (on Windows) and LM Studio, and connects them with one press. It adds itself to their file of servers, keeps a copy of the file as it was, and changes nothing else in it. **Change** chooses which collections one may search, which counts at once. For every other assistant there is a line to copy.
- **Phones and other computers**: switch it on, and point the phone's camera at the code. It holds the address and the key, so the phone asks for nothing more.

## The settings

**Simple** shows what most people change. **Everything** shows every setting there is, in the order of [the handbook's list](settings.md), and says for each what it does and what a higher or lower number would do.

- **Find** looks through names, explanations and headings.
- A new value is checked at once, and one that can't work isn't kept. **Use now** starts Proofcrow again with what you changed, which takes a few seconds. If it can't start with it, it goes back to what worked and says so.
- **A model or service for each job**: writing, searching, sorting, checking, reading scans, collecting facts, planning research and searching the web can each have their own. Choose where it runs, let Proofcrow list the models there, and **Test it** before you save. Under it stands what would leave your computer.
- **Keys** are never shown again after you saved them, and never leave with a setup. When you change to another server, Proofcrow forgets the key of the one before, so that it can't end up in the wrong place.
- **Setups** keep what you changed under a name, or in a file for another computer. Before one is used, you see what would change.
- **Reset** beside a setting, **Take the last change back**, and **Reset all** lead back.
- **Colours** are dark unless you choose light, for this device alone.
- **Keep running when the window closes** and **Start when I sign in** are for chat apps, assistants and your phone.

From another device you can change everything but who can reach Proofcrow, and which folders it may read.

## The keyboard

| | |
|---|---|
| Ask a new question | Ctrl K |
| Library | Alt L |
| Add documents | Alt N |
| Research | Alt R |
| Settings | Ctrl , |
| Next source, source before | Alt ↓, Alt ↑ |
| Copy with sources | Alt C |
| Stop writing | Esc |
| All of these | Ctrl / |

Each of them needs Ctrl or Alt, or is Escape, so typing or speaking never sets one off. Everything can be reached with Tab, and a screen reader hears when an answer is ready.

## On a phone or another computer

Open Proofcrow to your network as described under [who can reach Proofcrow](privacy.md#who-can-reach-proofcrow), and go to `http://NAME-OF-YOUR-COMPUTER:8765/app/`. It asks once for the key, which is in the file `data/api_key` on the computer that Proofcrow runs on. Files from the phone can be added. Folders on the computer can only be named there.
