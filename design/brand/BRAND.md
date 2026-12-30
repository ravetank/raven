# Proofcrow's brand on one page

**The idea:** the logo is a quotation mark that is a crow. The dot is its head, the tail its body.
Proofcrow answers in your documents' own words, and the bird is the sign for that. Its yellow eye
is the highlighter that marks the words behind an answer: the proof in the name.

**Raven or crow?** The drawing began as a raven, the largest bird of the crow family, and has its
heavy beak and throat feathers. In words it is always "the crow" or "the bird", so that the name and
the picture say the same.

## The name

- One word with one capital: Proofcrow. Not ProofCrow, Proof Crow or PROOFCROW, also at the start of a sentence or in a heading.
- It takes no article: "Proofcrow answers", not "the Proofcrow".
- The command is `raven`, Proofcrow's first name, and so are its folders and the settings that begin with `RAVEN_`. They are written as code and never as the product's name.

## Colours

| Colour | Value | For |
| --- | --- | --- |
| Night | `#170d1c` | The ground of every screen, page and picture |
| Plum | `#2b1840` | The tile behind the bird on an icon |
| Crow violet | `#b79bff` | The bird |
| Light violet | `#c0a6ff` | The same violet, one step lighter so that it can be read: buttons, links, the open menu line, focus rings |
| Highlighter | `#e4f222` | The bird's eye, and the words that prove an answer. Nothing else |
| Paper | `#f5eef7` | Words |
| Dusk | `#c8b5cd` | Quieter words |

Everything is dark. Highlighter is never a button, a heading or a decoration, because it would stop
meaning "this is the proof".

## Type

- **Bricolage Grotesque ExtraBold** for the name and the largest headings, set a little tight (-1.5 percent, because closer ones touch around the f).
- **Atkinson Hyperlegible Next** for everything people read or press. It keeps 0 and O, and 1, l and I, apart.
- **Atkinson Hyperlegible Mono** for commands, addresses and settings' names.

All three are under the SIL Open Font License, which allows a sale.

## Room and size

- **Clear space:** a quarter of the bird's height, free on every side.
- **Smallest size:** 16 pixels on a screen, 6 mm in print for the bird. With the name: 24 pixels high, 8 mm.
- **Up to 48 pixels** use the small drawing (`bird-small.svg`, `icon-small.svg`). It has no feathers or beak line, and a larger eye.

## Don't

- turn the bird to face left, tilt it, stretch it or outline it
- change the eye to another colour, or drop it from the violet bird
- give it a smile, a glow, a shadow or a gradient
- set the violet bird on a light or busy ground: use the black or white one there
- put it in a round badge. The tile has rounded corners and the bird sits a little left of its middle on purpose, because the beak is lighter than the head
- write the name in another typeface beside the bird

## Files, all in `logo/`

| File | For |
| --- | --- |
| `icon.ico` | The Windows app, installer and shortcuts: 15 sizes from 16 to 256 |
| `favicon.ico`, `icon-small.svg` | The browser tab |
| `icon-180.png`, `icon-192.png`, `icon-512.png` | Phones and tablets |
| `icon-1024.png`, `icon.svg` | Linux, and anything larger |
| `bird.svg`, `bird-small.svg`, `bird-1024.png` | The bird without a tile, on dark |
| `bird-white.svg`, `bird-black.svg` | One colour, with holes for eye and beak |
| `logo.svg`, `logo-white.svg`, `logo-black.svg`, `logo-1600.png` | The bird with the name |
| `banner.svg` | The same on its own dark ground, for a page that may be white. The handbook uses it as `docs/logo.svg` |

Make them again with `python design/brand/logo.py design/brand/logo`.

## What was checked, and what wasn't

- Drawn at every icon size and looked at on dark, on white, in one colour and on its tile.
- **Lookalikes:** the idea of a bird in a quotation mark has been drawn before, as a stock picture and in at least two sketches. I couldn't open those, so I haven't compared the shapes. About 30 crow and raven logos that I could see don't look like this one. No product was found that uses one.
- **Not done:** a search of trademark registers by picture, and a reverse picture search. Both belong before a sale, ideally with a trademark professional.
