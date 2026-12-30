"""Puts the three brand directions together as pages for a design canvas of their own.

    python design/brand/boards.py FOLDER [NAME ...]

Names given after the folder are shown beside each sign, to see how it wears another name. They
stay out of this file on purpose, because the repository is public and none of them is claimed yet.

The app pages are the approved-for-looking screens from ../screens with other colours, type and
sign. The words on them are the same, so only the brand differs. The canvas shows the screens as they were
on December 26, 2026, before the design was corrected.
"""

import json
import re
import sys
import tomllib
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import build  # noqa: E402
import logo as done  # noqa: E402
from marks import svg  # noqa: E402

OTHERS = sys.argv[2:] or ["Another name"]
LOOKS = {
    "bird": {
        "title": "1. The bird is a quotation mark", "note": "Its head is the dot and its body is the tail. Proofcrow answers in your documents’ own words, and the bird is the sign for that. The yellow eye is the highlighter.",
        "font": "Bricolage Grotesque", "weight": 800, "space": "-.015em", "glow": "#e4f222", "onglow": "#21122a",
        "colours": {"main": "#c0a6ff", "side": "#0f0713"}},
    "feather": {
        "title": "2. A feather made of lines of text", "note": "Every barb is a line in a document, and one of them is lit: the line that proves the answer. It still fits if the name changes to another bird.",
        "font": "Newsreader", "weight": 600, "space": "-.02em", "glow": "#57e6c4", "onglow": "#06201a",
        "colours": {"bg": "#091012", "card": "#121e21", "ink": "#e9f3f1", "soft": "#a9bfbe", "line": "#2a3f42", "edge": "#718c8e",
                    "main": "#7fdcc6", "onmain": "#06201a", "mark": "#0d4a3f", "markink": "#b4ffed", "markline": "#57e6c4", "well": "#050a0b",
                    "warn": "#ffb27a", "tint": "#1a2e31", "pop": "#243d41", "side": "#050a0b", "sidehere": "#1a2e31"}},
    "beam": {
        "title": "3. A light on the exact words", "note": "A beam falls across a page, and the words it touches are the answer. No bird in it, so it works with any name.",
        "font": "Unbounded", "weight": 600, "wide": True, "space": "-.02em", "glow": "#ffc05c", "onglow": "#221500",
        "colours": {"bg": "#0a0f1c", "card": "#131b2e", "ink": "#eef2fb", "soft": "#aebad3", "line": "#2a3652", "edge": "#7383a8",
                    "main": "#a9c2ff", "onmain": "#0b1430", "mark": "#553807", "markink": "#ffe3ab", "markline": "#ffc05c", "well": "#060912",
                    "warn": "#ff9d8a", "tint": "#1c2742", "pop": "#2a3859", "side": "#060912", "sidehere": "#1c2742"}},
}
LOOKS["raven"] = LOOKS["bird"] | {
    "title": "1, second version: a sharper bird", "note": "The same idea as the row below, drawn again: a longer, heavier beak with a small hook at its tip, a flat brow, ragged throat feathers and a smaller, harder eye."}
FONTS = build.FONTS.replace("&amp;display=swap", "&amp;family=Bricolage+Grotesque:wght@800&amp;family=Newsreader:wght@600"
                            "&amp;family=Unbounded:wght@600&amp;display=swap")
EXTRA = """
.brand{display:inline-flex;align-items:center;gap:.3em;font:FW 1em/1 'FF',sans-serif;letter-spacing:FS;color:var(--ink)}.brand svg{width:1.32em;height:1.32em;flex:none}
.app h1{font-family:'FF',sans-serif;font-weight:FW;letter-spacing:FS}
.sheet{width:100%;min-height:100vh;padding:56px 64px;display:flex;flex-direction:column;gap:40px}
"""


def colour(look: dict, css: str) -> str:
    """The app's style sheet in the colours of one direction."""
    first, rest = css.split("\n", 1)
    for name, value in look["colours"].items():
        first, n = re.subn(rf"--{name}:[^;]+;", f"--{name}:{value};", first)
        assert n == 1, name
    rest = rest.split("\n", 1)[1]  # these pages are only dark
    rest = rest.replace("#e4f222", look["glow"]).replace("color:#21122a", f"color:{look['onglow']}")
    return first + "\n" + rest.replace("#f3e9f5", "var(--ink)").replace("#43264c", "var(--pop)")


def brand(key: str, size: int, name: str = "Proofcrow", **how) -> str:
    if key == "raven" and size < 40:
        how["small"] = True  # its throat feathers need room
    return f'<span class="brand" style="font-size: {size}px">{svg(key, **how)}<span>{name}</span></span>'


def page(key: str, title: str, w: int, h: int, body: str, logic: str = "") -> str:
    look = LOOKS[key]
    css = colour(look, (HERE.parent / "look.css").read_text(encoding="utf-8").strip())
    css += EXTRA.replace("FF", look["font"]).replace("FW", str(look["weight"])).replace("FS", look["space"])
    ground = re.search(r"--bg:([^;]+)", css)[1]
    logic = logic or "  values() {\n    return {};\n  }"
    props = json.dumps({"$preview": {"width": w, "height": h}})
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>{title}</title>
<script src="./support.js"></script>
</head>
<body>
<x-dc>
<helmet>
<link rel="stylesheet" href="{FONTS}">
<style>
body{{margin:0;background:{ground}}}
{css}
</style>
</helmet>
<div class="app">
{body.strip()}
</div>
</x-dc>
<script type="text/x-dc" data-dc-script data-props='{props}'>
class Component extends DCLogic {{
{logic}
  renderVals() {{
    return {{ yes: true, ...this.values() }};
  }}
}}
</script>
</body>
</html>
"""


def screen(key: str, name: str) -> tuple[str, str]:
    """One of the app's screens, with this direction's sign in place of the plain word."""
    about = next(s for row in tomllib.loads((HERE.parent / "screens.toml").read_text(encoding="utf-8"))["rows"]
                 for s in row["screens"] if s["name"] == name)
    body = (HERE.parent / "screens" / f"{name}.html").read_text(encoding="utf-8")
    logic = ""
    if found := re.search(r"<script>(.*?)</script>", body, re.S):
        logic, body = found[1].strip("\n"), body[:found.start()]
    if about.get("menu"):
        body = build.menu(about["menu"], build.NOTHING) + body
        body, n = re.subn(r'<span class="brand".*?</svg><span>Proofcrow</span></span>', f'<div style="padding: 0 0 4px 8px">{brand(key, 26)}</div>', body)
    else:
        body, n = re.subn(r"<brand \d+>", f'<div style="margin-bottom: 14px">{brand(key, 46)}</div>', body)
    assert n == 1
    body = body.replace("#d9c6de", "var(--soft)")
    if LOOKS[key].get("wide"):
        body = body.replace("clamp(34px, 5vw, 52px)", "clamp(28px, 3.6vw, 42px)").replace("max-width: 15em", "max-width: 19em").replace("<h1>", '<h1 style="font-size: 25px; line-height: 1.25">')
    return re.sub(r'href="\w+\.dc\.html"', 'href="#"', body), logic


def logo(key: str) -> str:
    return f'<div class="sheet" style="align-items: center; justify-content: center">{brand(key, 168)}</div>'


def icons(key: str) -> str:
    sizes = "".join(f'<div class="stack" style="align-items: center; gap: 14px">{svg(key, s, tile=True, small=s <= (48 if key == "raven" else 32))}<span class="soft small">{s}</span></div>'
                    for s in (256, 96, 48, 32, 24, 16))
    other = '<span style="width: 24px; height: 24px; border-radius: 6px; background: #3a3a42"></span>'
    bar = (f'<div class="row" style="justify-content: center; gap: 22px; height: 56px; background: #17171b; border-radius: 10px">'
           f'{other * 3}{svg(key, 24, tile=True, small=True)}{other * 2}</div>')
    window = (f'<div style="border-radius: 10px; overflow: hidden; background: var(--card)"><div class="row" style="gap: 10px; padding: 10px 14px; background: #17171b; '
              f'color: #e8e8ee; font-size: 13px">{svg(key, 16, tile=True, small=True)}<span>Proofcrow</span></div><div style="height: 76px"></div></div>')
    return (f'<div class="sheet" style="justify-content: center"><div class="row" style="gap: 44px; align-items: flex-end">{sizes}</div>'
            f'<div style="display: grid; grid-template-columns: 1fr 1fr; gap: 40px"><div class="stack"><h3>In the taskbar</h3>{bar}</div>'
            f'<div class="stack"><h3>In a window’s title bar</h3>{window}</div></div></div>')


def plain(key: str) -> str:
    how = {"bird": {"body": "currentColor"}, "raven": {"body": "currentColor"}, "feather": {"body": "currentColor"}, "beam": {"lit": "currentColor"}}[key]
    others = "".join(f'<div>{brand(key, 46, n)}</div>' for n in OTHERS)
    return (f'<div class="sheet" style="justify-content: center; gap: 64px"><div style="display: grid; grid-template-columns: 1fr 1fr; gap: 40px"><div class="stack" style="gap: 20px"><h3>In one colour</h3>'
            f'<div>{brand(key, 96, one=True, **how)}</div></div><div class="stack" style="gap: 20px"><h3>Small, in one colour</h3>'
            f'<div class="row" style="gap: 36px; color: var(--soft)">{svg(key, 64, one=True, small=True, **how)}{svg(key, 32, one=True, small=True, **how)}{svg(key, 20, one=True, small=True, **how)}</div></div></div>'
            f'<div class="stack" style="gap: 28px"><h3>If the name changes</h3><div class="row" style="gap: 36px 56px">{others}</div></div></div>')


ANSWER = "turn the Tern 3 off, hold HOME for five seconds while connecting power, and turn it on. Keep holding until the display says RESET."
PAGE = ["The Tern 3 starts in about nine seconds. To change what it", "shows first, open the SYSTEM page and pick a start screen.",
        "To put everything back to the way it left the factory, <LIT>turn</LIT>", "<LIT>the Tern 3 off, hold HOME for five seconds while connecting</LIT>",
        "<LIT>power, and turn it on. Keep holding until the display says</LIT>", "<LIT>RESET.</LIT> This erases your own patches and patterns. There is",
        "no way to undo it. The Tern 3 has no memory battery. Sounds", "are kept without power. A capacitor keeps the clock running"]


def hero(key: str) -> str:
    source = '<p class="soft">Tern 3 owner’s manual, section “Factory reset”</p>'
    if key in ("bird", "raven"):
        return (f'<div style="position: relative; padding: 56px 0 0 72px"><div style="position: absolute; left: -36px; top: -34px">{svg(key, 190)}</div>'
                f'<div class="card stack" style="padding: 96px 40px 36px; gap: 20px"><p style="font-size: 23px; line-height: 1.5"><mark>{ANSWER[0].upper() + ANSWER[1:]}</mark></p>{source}</div></div>')
    if key == "feather":
        return (f'<div>{svg(key, 470, attrs=chr(34).join(("style=", "display: block; margin: -30px 0 0 auto", "")))}'
                f'<div class="card stack" style="position: relative; margin-top: -70px; max-width: 400px; gap: 12px; box-shadow: 0 0 0 1.5px var(--line)"><p style="font-size: 18px"><mark>{ANSWER[0].upper() + ANSWER[1:]}</mark></p>{source}</div></div>')
    lines = "".join(f'<text x="8" y="{70 + i * 58}">{t}</text>' for i, t in enumerate(PAGE)).replace("<LIT>", '<tspan fill="#ffe3ab">').replace("</LIT>", "</tspan>")
    return (f'<svg viewBox="0 0 620 520" width="100%" role="img" aria-label="A page of a manual with a beam of light on the words that answer the question">'
            f'<defs><linearGradient id="page-glow" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#ffc05c" stop-opacity=".34"/>'
            f'<stop offset="1" stop-color="#ffc05c" stop-opacity="0"/></linearGradient></defs><path d="M70 0L150 0L620 420L0 420z" fill="url(#page-glow)"/>'
            f'<g font-family="Atkinson Hyperlegible Next" font-size="21" fill="#8f9dc4">{lines}</g></svg>')


def site(key: str) -> str:
    facts = [("It shows the words", "Every answer opens the page, section or video moment it came from."),
             ("It says when it doesn’t know", "If your documents don’t say, Proofcrow tells you so and never guesses."),
             ("It stays on your PC", "Your documents stay there. If you pick a paid service, only the passages it needs go out.")]
    cards = "".join(f'<div class="stack" style="gap: 8px"><h2>{a}</h2><p class="soft">{b}</p></div>' for a, b in facts)
    return f"""<div class="sheet" style="gap: 56px; padding: 32px clamp(20px, 5vw, 72px) 64px">
<header class="row between">{brand(key, 32)}<nav class="row" style="gap: 28px"><a href="#" style="color: var(--ink)">How it works</a><a href="#" style="color: var(--ink)">Handbook</a><a class="btn" href="#">Download</a></nav></header>
<div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(min(440px, 100%), 1fr)); gap: 56px; align-items: center">
<div class="stack" style="gap: 24px"><h1 style="font-size: {50 if key == 'beam' else 64}px; line-height: 1.05">Ask your own documents, and see the words that prove the answer</h1>
<p style="font-size: 20px; max-width: 30em">Manuals, papers, notes, scans and videos, searched on your own computer.</p>
<div class="row"><a class="btn go" href="#" style="font-size: 18px; padding: 13px 24px">Download for Windows</a><a class="btn" href="#" style="font-size: 18px; padding: 13px 24px">Linux</a></div>
<p class="soft small">Windows 10 and 11, and Ubuntu 24.04</p></div>
<div>{hero(key)}</div></div>
<div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 40px">{cards}</div></div>"""


def finished() -> list[tuple[str, str, int, int, str]]:
    """The chosen logo as it will be used, drawn by logo.py."""
    def sized(svg_text: str, wide: int, high: int | None = None) -> str:
        return svg_text.replace("<svg ", f'<svg width="{wide}" height="{high or wide}" style="flex: none" ', 1)

    words = done.logo("Proofcrow")
    left, top, wide, high = map(float, re.search(r'viewBox="([^"]+)"', words)[1].split())
    def named(svg_text: str, tall: int) -> str:
        return sized(svg_text, round(tall * wide / high), tall)

    sizes = "".join(f'<div class="stack" style="align-items: center; gap: 14px">{sized(done.icon(s), s)}<span class="soft small">{s}</span></div>'
                    for s in (256, 128, 64, 48, 32, 24, 20, 16))
    grounds = "".join(f'<div style="background: {ground}; border-radius: 14px; padding: 44px; display: flex; justify-content: center; align-items: center">{named(done.logo("Proofcrow", *how), 90)}</div>'
                      for ground, how in (("#0f0713", ()), ("#2b1840", ()), ("#ffffff", ("#000000", None, "#000000")), ("#8c2f39", ("#ffffff", None, "#ffffff"))))
    paint = "".join(f'<div class="stack" style="gap: 8px"><div style="height: 120px; border-radius: 14px; background: {value}; box-shadow: inset 0 0 0 1.5px var(--line)"></div><b>{name}</b><span class="soft">{value}</span><span class="soft small">{use}</span></div>'
                    for name, value, use in (("Night", done.NIGHT, "The ground"), ("Plum", done.TILE, "The icon’s tile"), ("Crow violet", done.VIOLET, "The bird, buttons and links"),
                                             ("Highlighter", done.YELLOW, "The eye, and the words that prove an answer. Nothing else"), ("Paper", done.PAPER, "Words")))
    return [("Logo", "The finished logo", 1200, 640, f'<div class="sheet" style="align-items: center; justify-content: center">{named(words, 260)}</div>'),
            ("Icon", "The icon at every size", 1200, 640, f'<div class="sheet" style="justify-content: center"><div class="row" style="gap: 40px; align-items: flex-end">{sizes}</div></div>'),
            ("Grounds", "On dark, in black and in white", 1200, 640, f'<div class="sheet" style="justify-content: center"><div style="display: grid; grid-template-columns: 1fr 1fr; gap: 28px">{grounds}</div></div>'),
            ("Colours", "Colours", 1440, 640, f'<div class="sheet" style="justify-content: center"><div style="display: grid; grid-template-columns: repeat(5, 1fr); gap: 28px">{paint}</div></div>')]


def main(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    boards, order, notes, y = {}, [], {}, 0
    for key, look in LOOKS.items():
        if key == "raven":
            y = -(960 + 420)  # above the first version, so that nothing already there moves
        ask, first = screen(key, "Ask"), screen(key, "Main")
        kinds = [("Logo", "Logo", 1200, 640, (logo(key), "")), ("Icon", "As a Windows icon", 1200, 640, (icons(key), "")),
                 ("Plain", "In one colour, and with other names", 1200, 640, (plain(key), "")), ("App", "In the app", 1440, 920, ask),
                 ("First", "First start", 1280, 960, first), ("Site", "On a download page", 1440, 960, (site(key), ""))]
        x = 0
        for kind, title, w, h, (body, logic) in kinds:
            file = "Main.dc.html" if not order else f"{key.capitalize()}{kind}.dc.html"
            (out / file).write_text(page(key, title, w, h, body, logic), encoding="utf-8")
            boards[file] = {"x": x, "y": y, "w": w, "h": h, "title": title, "expand": "fill"}
            if logic:
                boards[file]["is_interactive"] = True
            order.append(file)
            x += w + 80
        notes[key] = {"x": 0, "y": y - 240, "text": look["title"], "kind": "title1", "maxW": 4000}
        notes[f"{key}-why"] = {"x": -480, "y": y, "w": 400, "text": look["note"]}
        y += 960 + 420
    x, y = 0, -2 * (960 + 420)
    for kind, title, w, h, body in finished():
        file = f"Final{kind}.dc.html"
        (out / file).write_text(page("raven", title, w, h, body), encoding="utf-8")
        boards[file] = {"x": x, "y": y, "w": w, "h": h, "title": title, "expand": "fill"}
        order.append(file)
        x += w + 80
    notes["final"] = {"x": 0, "y": y - 240, "text": "The finished logo", "kind": "title1", "maxW": 4000}
    notes["final-why"] = {"x": -480, "y": y, "w": 400, "text": "The bird, finished: the throat feathers are two curved feathers now, the beak is shorter, and the bird sits by its weight on the tile. The name beside it is Proofcrow. The drawing began as a raven, the largest of the crow family, and in words it is the crow."}
    canvas = {"v": 3, "createdOnFiles": {"v": 1, "at": "2026-12-26T15:40:00Z"}, "title": "Proofcrow logo directions",
              "launch": {"view": "canvas"}, "pages": [], "boards": boards, "order": order, "notes": notes, "designSystems": []}
    (out / "canvas.json").write_text(json.dumps(canvas, indent=1, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
