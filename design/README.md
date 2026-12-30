# How Proofcrow's app looks

These are drawings for approval, not the app. Nothing here runs in Proofcrow.

- `screens/`: the inside of each screen.
- `look.css`: colours, type and shared parts. Dark is the look. `.light` changes it.
- `screens.toml`: the order, sizes and titles.
- `build.py`: puts them together as pages for a design canvas: `python design/build.py FOLDER`.
- `contrast.py`: checks that every pair of colours can be read.

## Dark, always

Proofcrow opens dark: on the first start, on a phone, in every window and explanation, whatever
Windows is set to. Light exists only as a choice in Settings, for people who want it.
Nothing lights up white while a page loads, and no explanation or selected row turns pale.

## The idea

Proofcrow proves its answers, so proof is what stands out. One colour, a highlighter yellow, marks
the exact words behind an answer and the number that opens them. The bird's eye in the logo has the
same yellow, and nothing else does. In the dark, marked words glow yellow on a deep olive stroke with a yellow line
under them, so a long passage never becomes a bright block. Everything around it is quiet: near-black
aubergine, cards one step lighter, and one violet, the bird's own, for buttons, links and what is open.

- **Type:** Atkinson Hyperlegible Next, drawn by the Braille Institute for people with low vision. It keeps 0 and O, and 1, l and I, apart, which matters for part numbers and versions. Its licence (SIL Open Font License) allows a sale.
- **The name** stands beside the bird from `brand/`, in the letters that [the brand page](brand/BRAND.md) gives it.
- **Doubt has its own sign:** a dotted line under a sentence that goes further than its source. It never relies on colour alone.
- **Contrast:** text has at least 7 to 1 against what is behind it in the dark, and 5 to 1 in light. Edges, bars and focus rings have at least 3 to 1.

- **Explanations have two layers.** One plain line is always there. A question mark opens the rest by mouse, keyboard or touch: what it changes, when to raise it and when to lower it.
- **Settings have two sides.** Simple is for newcomers. Everything gives each job its own model, address and key, plus the numbers behind reading, searching and answering.
- **The line in the menu says what can leave the PC with these settings,** taken from the settings themselves. It never promises more than they do.

## What was corrected before building, on December 26, 2026

- **A home.** Asking, earlier questions (find, rename, remove, undo) and collections on one page.
- **While an answer is written:** what is being done, how long it has taken, what was found so far, and Stop.
- **A whole answer can be kept:** copy with its sources, save as a file, or ask again.
- **The library holds hundreds of documents and dozens of collections:** find, sort, filter, pages, long names, new, rename, remove with undo, and an empty state.
- **You choose where documents go,** also from the web research.
- **Keys** are typed into a masked field and never shown again.
- **Every setting** has its real usual value and limits, taken from the engine, with a search and Reset all.
- **What leaves the PC** is said for each choice at the first start, and is true for each.
- **Tuning** shows what really happened: 169 against 167 of 218 is no clear gain, so the defaults stay.
- **One accent.** Violet for everything you press, yellow only for proof.
- **Keyboard shortcuts,** and a list of them. Each needs Ctrl or Alt, so speech input never sets one off.
- **Taken out, because the engine doesn't do it:** a log of what was sent each day, and update checks.

## How Proofcrow speaks

- It says what happened and what to do next. "TabbyAPI has stopped, so no answer could be written."
- It says "your documents don't say" and never guesses.
- It explains each setting by what it changes for the person, then gives the normal value.
- It uses numbers a person can picture: "37 of 40 questions", not a score with decimals.
- No jokes in errors, no exclamation marks, no "Oops".

The documents and websites on the screens are invented. Most come from the benchmark.
