# How Raven's app looks

These are drawings for approval, not the app. Nothing here runs in Raven.

- `screens/`: the inside of each screen.
- `look.css`: colours, type and shared parts. Dark is the look. `.light` changes it.
- `screens.toml`: the order, sizes and titles.
- `build.py`: puts them together as pages for a design canvas: `python design/build.py FOLDER`.
- `contrast.py`: checks that every pair of colours can be read.

## Dark, always

Raven opens dark: on the first start, on a phone, in every window and explanation, whatever
Windows is set to. Light exists only as a choice in Settings, for people who want it.
Nothing lights up white while a page loads, and no explanation or selected row turns pale.

## The idea

Raven proves its answers, so proof is what stands out. One colour, a highlighter yellow, marks
the exact words behind an answer and is used for nothing else but the name, the number that
opens them and what plays them. In the dark, marked words glow yellow on a deep olive stroke with a yellow line
under them, so a long passage never becomes a bright block. Everything around it is quiet: near-black
aubergine, cards one step lighter, and one soft pink for buttons and links.

- **Type:** Atkinson Hyperlegible Next, drawn by the Braille Institute for people with low vision. It keeps 0 and O, and 1, l and I, apart, which matters for part numbers and versions. Its licence (SIL Open Font License) allows a sale.
- **The name** sits on a highlighter stroke. Any name fits there, because the final one isn't chosen yet.
- **Doubt has its own sign:** a dotted line under a sentence that goes further than its source. It never relies on colour alone.
- **Contrast:** text has at least 7 to 1 against what is behind it in the dark, and 5 to 1 in light. Edges, bars and focus rings have at least 3 to 1.

- **Explanations have two layers.** One plain line is always there. A question mark opens the rest by mouse, keyboard or touch: what it changes, when to raise it and when to lower it.
- **Settings have two sides.** Simple is for newcomers. Everything gives each job its own model, address and key, plus the numbers behind reading, searching and answering.
- **The line in the menu about what left the PC is a record, not a promise.** It counts what went out today, and links to the list.

## How Raven speaks

- It says what happened and what to do next. "TabbyAPI has stopped, so no answer could be written."
- It says "your documents don't say" and never guesses.
- It explains each setting by what it changes for the person, then gives the normal value.
- It uses numbers a person can picture: "37 of 40 questions", not a score with decimals.
- No jokes in errors, no exclamation marks, no "Oops".

The documents and websites on the screens are invented. Most come from the benchmark.
