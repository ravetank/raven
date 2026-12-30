"""Checks that every pair of colours the app uses can be read, in dark and in light.

    python design/contrast.py

Words need 7 to 1 in dark, which is how Proofcrow opens, and 5 to 1 in light. Edges of boxes
and buttons, bars and focus rings need 3 to 1.
"""

import re
import sys
from pathlib import Path

GROUNDS = ("bg", "card", "well", "tint")
WORDS = [(word, ground) for word in ("ink", "soft", "main", "warn") for ground in GROUNDS] + [
    ("onmain", "main"), ("markink", "mark"), ("onpop", "pop"), ("onsidehere", "sidehere")]
EDGES = [(edge, ground) for edge in ("edge", "main", "warn") for ground in GROUNDS] + [("main", "line"), ("edge", "pop")]


def brightness(colour: str) -> float:
    digits = colour.lstrip("#")
    digits = "".join(c * 2 for c in digits) if len(digits) == 3 else digits
    parts = [int(digits[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    red, green, blue = (p / 12.92 if p <= 0.04045 else ((p + 0.055) / 1.055) ** 2.4 for p in parts)
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast(one: str, other: str) -> float:
    high, low = sorted((brightness(one), brightness(other)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def looks() -> dict[str, dict[str, str]]:
    css = (Path(__file__).resolve().parent / "look.css").read_text(encoding="utf-8")
    found = [dict(re.findall(r"--(\w+):(#\w+)", re.search(start + r"\{([^}]*)\}", css, re.M)[1]))
             for start in (r"^\.app", r"^\.app\.light")]
    return {"dark": found[0], "light": {**found[0], **found[1]}}


def main() -> int:
    bad = 0
    for look, colours in looks().items():
        for kind, pairs, least in (("words", WORDS, 7 if look == "dark" else 5), ("edges", EDGES, 3)):
            measured = {pair: contrast(colours[pair[0]], colours[pair[1]]) for pair in pairs}
            lowest = min(measured, key=measured.get)
            print(f"{look}, {kind}: lowest {measured[lowest]:.1f} to 1, {' on '.join(lowest)}")
            for pair, value in measured.items():
                if value < least:
                    bad += 1
                    print(f"  too low: {' on '.join(pair)}, {value:.2f} to 1, needs {least}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
