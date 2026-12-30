"""Draws the marks: in colour, in one colour, small, and on their icon tiles.

    python design/brand/marks.py FOLDER     writes every version as an SVG file

All shapes are made here from numbers, so nothing is traced or taken from another logo.
"""

import math
import sys
from pathlib import Path

BIRD = ("M122 24c33-3 62 9 80 34 24 6 42 21 49 43 1 5-1 7-6 6-15-3-29-1-42 5-5 60-55 102-143 124-7 2-10-5-4-9 "
        "40-29 60-58 64-91-33-2-58-25-58-57 0-31 26-52 60-55z")
MOUTH = "M180 90c14 8 34 11 55 7"
# The second version of the bird: a long, heavy beak with a small hook, a flat brow, a shaggy throat.
RAVEN = ("M146 158C128 200 78 230 18 243C12 244 10 239 14 236C58 208 80 180 84 146C52 146 32 122 32 91C32 57 58 32 92 32"
         "C110 32 126 36 140 45C182 44 228 56 252 88C254 92 251 95 247 93C241 91 235 91 228 93L170 109L186 131L163 125L172 152Z")
RAVEN_SMALL = ("M172 108C158 170 100 226 18 243C12 244 10 239 14 236C58 208 80 180 84 146C52 146 32 122 32 91C32 57 58 32 92 32"
               "C110 32 126 36 140 45C182 44 228 56 252 88C254 92 251 95 247 93C241 91 235 91 228 93Z")
GAPE = "M148 80L230 87L148 87Z"
EYE = "M113 62L137 67C135 74 130 78 124 77C117 76 113 70 113 62Z"
EYE_SMALL = "M102 56L146 60C146 78 134 88 121 87C108 86 100 74 102 56Z"
CONE = "M45 -60L73 -60L269 320L125 320z"


def bird(body="#b79bff", eye="#e4f222", ground="#170d1c", small=False, one=False) -> str:
    """A quotation mark that is a raven: the dot is its head, the tail is its body."""
    if one:
        eye_hole = "M179 70a13 13 0 1 0-26 0a13 13 0 1 0 26 0z"
        mouth_hole = "" if small else "M181.5 87.4c13 7.4 32.5 10.2 53 6.5a3 3 0 0 1 1.1 6c-22 4-43 .8-57.1-7.3a3 3 0 0 1 3-5.2z"
        return f'<path fill="{body}" fill-rule="evenodd" d="{BIRD}{eye_hole}{mouth_hole}"/>'
    mouth = "" if small else (f'<path d="{MOUTH}" stroke="{ground}" stroke-width="5.5" stroke-linecap="round" fill="none"/>')
    return f'<path fill="{body}" d="{BIRD}"/>{mouth}<circle cx="166" cy="70" r="{17 if small else 11}" fill="{eye}"/>'


def raven(body="#b79bff", eye="#e4f222", ground="#170d1c", small=False, one=False) -> str:
    """The same quotation mark, drawn sharper, so that nobody takes it for a pigeon."""
    shape, look = (RAVEN_SMALL, EYE_SMALL) if small else (RAVEN, EYE)
    gape = "" if small else GAPE
    if one:
        return f'<path fill="{body}" fill-rule="evenodd" d="{shape}{look}{gape}"/>'
    mouth = f'<path fill="{ground}" d="{gape}"/>' if gape else ""
    return f'<path fill="{body}" d="{shape}"/>{mouth}<path fill="{eye}" d="{look}"/>'


def feather(body="#a9bdd1", lit="#57e6c4", small=False, one=False) -> str:
    """A feather whose barbs are lines of text, with the one that matters lit."""
    rows, high, slit, wide, quill = (5, 36, 15, (92, 76), 20) if small else (9, 17, 9, (74, 60), 12)
    lit_row = 2 if small else 4
    top, bottom = (24, 184) if small else (20, 206)
    left = (.3, .62, .86, 1, .92, 1, .84, .66, .4)
    right = (.42, .72, .7, .95, 1, .8, .9, .62, .3)
    out = []
    for i in range(rows):
        t = i / (rows - 1)
        middle = top + t * (bottom - top) + 6
        h = high * (.5 if one and i != lit_row else 1)
        y = middle - h / 2
        cx = 206 - 128 * (bottom - 20) / 186 * t - 14 * math.sin(math.pi * t)
        place = t * (7 if small else 8)
        at, rest = int(place), place - int(place)
        west, east = (wide[n] * (side[at] * (1 - rest) + side[min(8, at + 1)] * rest) for n, side in enumerate((left, right)))
        slant = h * .62
        colour = lit if i == lit_row and not one else body
        for a, b in ((cx - west, cx - slit / 2), (cx + slit / 2, cx + east)):
            out.append(f'<path fill="{colour}" d="M{b + slant / 2:.1f} {y:.1f}H{a + slant / 2:.1f}L{a - slant / 2:.1f} '
                       f'{y + h:.1f}H{b - slant / 2:.1f}z"/>')
    stem = "M66 218L42 242" if small else "M70 220C60 232 50 242 40 250"
    return "".join(out) + f'<path d="{stem}" stroke="{body}" stroke-width="{quill}" stroke-linecap="round" fill="none"/>'


def beam(dim="#44516f", lit="#ffc05c", small=False, one=False, light=True) -> str:
    """A beam of light across a page: the words it falls on are the answer."""
    rows, high, long = (3, 34, (208, 176, 208)) if small else (4, 24, (208, 176, 208, 132))
    ys = [80 + i * 140 / (rows - 1) for i in range(rows)]

    def bars(h: float) -> str:
        return "".join(f'<rect x="24" y="{y - h / 2:.1f}" width="{w}" height="{h}" rx="{h * .2:.1f}"/>' for y, w in zip(ys, long, strict=False))

    glow = (f'<linearGradient id="IDg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{lit}" stop-opacity=".5"/>'
            f'<stop offset="1" stop-color="{lit}" stop-opacity=".06"/></linearGradient>') if light and not one else ""
    ray = f'<path d="{CONE}" fill="url(#IDg)"/>' if glow else ""
    return (f'<defs><clipPath id="ID"><path d="{CONE}"/></clipPath>{glow}</defs>{ray}'
            f'<g fill="{lit if one else dim}">{bars(high * (.34 if one else 1))}</g><g fill="{lit}" clip-path="url(#ID)">{bars(high)}</g>')


DRAW = {"bird": bird, "raven": raven, "feather": feather, "beam": beam}
TILE = {"bird": "#2b1840", "raven": "#2b1840", "feather": "#0f282b", "beam": "#14203c"}
used = [0]


def svg(name: str, size: float | str = 256, tile: bool = False, attrs: str = "", **how) -> str:
    """One mark as an SVG element, alone or on its icon tile. Every copy gets its own ids."""
    used[0] += 1
    if tile and name in ("bird", "raven"):
        how["ground"] = TILE[name]
    inside = DRAW[name](**how).replace("IDg", f"g{used[0]}").replace('"ID"', f'"m{used[0]}"').replace("#ID)", f"#m{used[0]})")
    if tile:
        scale = .84 if how.get("small") else .74
        nudge = {"bird": (-2, 4), "raven": (-4, -6), "feather": (6, 0), "beam": (0, 0)}[name]
        shift = [(256 - 256 * scale) / 2 + n for n in nudge]
        inside = (f'<clipPath id="t{used[0]}"><rect width="256" height="256" rx="56"/></clipPath><g clip-path="url(#t{used[0]})">'
                  f'<rect width="256" height="256" fill="{TILE[name]}"/><g transform="translate({shift[0]:.1f} {shift[1]:.1f}) '
                  f'scale({scale})">{inside}</g></g>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256" width="{size}" height="{size}" '
            f'aria-hidden="true" {attrs}>{inside}</svg>')


if __name__ == "__main__":
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    for name in DRAW:
        plain = {"bird": {"body": "#f5eef7"}, "raven": {"body": "#f5eef7"}, "feather": {"body": "#e9f3f1"}, "beam": {"lit": "#eef2fb"}}[name]
        for kind, how in {"": {}, "-small": {"small": True}, "-one-colour": {"one": True, **plain}, "-icon": {"tile": True},
                          "-icon-small": {"tile": True, "small": True}}.items():
            (out / f"{name}{kind}.svg").write_text(svg(name, **how) + "\n", encoding="utf-8")
