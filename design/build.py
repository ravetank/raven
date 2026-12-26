"""Turns the screens in this folder into the pages of the design canvas.

    python design/build.py FOLDER

Each file in screens/ is the inside of one screen. This adds the look, the menu and the
page around it, so that all of them change together.
"""

import json
import re
import sys
import tomllib
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "brand"))
import logo  # noqa: E402

NAME = "Raven"  # the only place that decides what the product is called on the screens
FONTS = ("https://fonts.googleapis.com/css2?family=Atkinson+Hyperlegible+Next:wght@400;700;800"
         "&amp;family=Atkinson+Hyperlegible+Mono&amp;family=Bricolage+Grotesque:wght@800&amp;display=swap")
NOTHING = "With your settings, nothing leaves this PC."
PAID = "Questions and passages go to api.example.com."
MENU = {
    "Home": ("Ask", '<path d="M4 5h16v11H11l-5 4v-4H4z"/>'),
    "Library": ("Library", '<path d="M5 4h4v16H5zM11 4h4v16h-4zM17 5l3-1 2 15-3 1z"/>'),
    "Research": ("Research", '<circle cx="11" cy="11" r="6"/><path d="M16 16l5 5M11 8v6M8 11h6"/>'),
    "Facts": ("Facts", '<path d="M4 5h16v14H4zM4 10h16M10 5v14"/>'),
    "Quality": ("Test and tune", '<path d="M4 19V9M10 19V5M16 19v-7M21 19H3"/>'),
    "Connect": ("Connections", '<path d="M9 3v5M15 3v5M6 8h12v3a6 6 0 0 1-12 0zM12 17v4"/>'),
    "Settings": ("Settings", '<path d="M4 7h9M17 7h3M4 17h3M11 17h9"/><circle cx="15" cy="7" r="2"/>'
                             '<circle cx="9" cy="17" r="2"/>'),
}


def brand(size: int = 24) -> str:
    """The bird and the name."""
    small = size * 1.32 <= 48
    bird = logo.picture(logo.bird(small, ground=None if small else "var(--bg)")).strip()
    return f'<span class="brand" style="font-size: {size}px">{bird}<span>{NAME}</span></span>'


def menu(current: str, sent: str) -> str:
    """The menu at the side, with the open part marked, and what can leave the PC with these settings."""
    log = '<a href="Connect.dc.html" style="padding: 0; text-decoration: underline">Change that</a>'
    lines = []
    for name, (label, icon) in MENU.items():
        here = ' aria-current="page"' if name == current else ""
        lines.append(f'<li><a href="{name}.dc.html"{here}><svg width="20" height="20" viewBox="0 0 24 24" fill="none" '
                     f'stroke="currentColor" stroke-width="2" stroke-linejoin="round" stroke-linecap="round" '
                     f'aria-hidden="true">{icon}</svg>{label}</a></li>')
    return (f'<nav class="side" aria-label="{NAME}">{brand()}\n<ul>\n{chr(10).join(lines)}\n</ul>\n'
            f'<div class="small" style="margin-top: auto; padding: 0 12px; color: #c8b5cd"><a href="Keys.dc.html" style="padding: 0">Keyboard shortcuts</a><p>{sent}</p>'
            f'{"" if sent == NOTHING else log}</div></nav>')


def page(name: str, about: dict) -> str:
    """One whole page of the canvas."""
    body = (HERE / "screens" / f"{name}.html").read_text(encoding="utf-8")
    logic = ""
    if found := re.search(r"<script>(.*?)</script>", body, re.S):
        logic, body = found[1].strip("\n"), body[:found.start()]
    props = {"light": {"editor": "boolean", "default": False},
             "$preview": {"width": about["w"], "height": about["h"]}}
    body = re.sub(r"<brand (\d+)>", lambda size: brand(int(size[1])), body)
    side = menu(about["menu"], about.get("sent", NOTHING)) if about.get("menu") else ""
    logic = logic or "  values() {\n    return {};\n  }"
    whole = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>{about["title"]}</title>
<script src="./support.js"></script>
</head>
<body>
<x-dc>
<helmet>
<link rel="stylesheet" href="{FONTS}">
<style>
body{{margin:0;background:#170d1c}}
{(HERE / "look.css").read_text(encoding="utf-8").strip()}
</style>
</helmet>
<div class="{{{{ look }}}}">
{side}
{body.strip()}
</div>
</x-dc>
<script type="text/x-dc" data-dc-script data-props='{json.dumps(props)}'>
class Component extends DCLogic {{
{logic}
  renderVals() {{
    return {{ yes: true, look: this.props.light ? 'app light' : 'app', ...this.values() }};
  }}
}}
</script>
</body>
</html>
"""
    return whole.replace("Raven", NAME)


def main(out: Path) -> None:
    screens = tomllib.loads((HERE / "screens.toml").read_text(encoding="utf-8"))
    canvas = {"v": 3, "createdOnFiles": {"v": 1, "at": screens["made"]}, "title": screens["title"],
              "launch": {"view": "canvas"}, "pages": [], "boards": {}, "order": [],
              "notes": screens.get("notes", {}), "designSystems": []}
    out.mkdir(parents=True, exist_ok=True)
    y = 0
    for r, row in enumerate(screens["rows"]):
        x = 0
        for about in row["screens"]:
            file = f'{about["name"]}.dc.html'
            canvas["boards"][file] = {"x": x, "y": y, "w": about["w"], "h": about["h"], "title": about["title"],
                                      "is_interactive": True}
            if not about.get("fixed"):
                canvas["boards"][file]["expand"] = "fill"
            canvas["order"].append(file)
            (out / file).write_text(page(about["name"], about), encoding="utf-8")
            x += about["w"] + 80
        canvas["notes"][f"row{r}"] = {"x": 0, "y": y - 240, "text": row["title"], "kind": "title1", "maxW": x - 80}
        y += max(about["h"] for about in row["screens"]) + 420
    (out / "canvas.json").write_text(json.dumps(canvas, indent=1, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
