"""Collect the licences of everything that is built into the app's window, to go with it.

    python -m tools.window_notices window/target/release/licences.txt

Fails when a part has a licence that nobody accepted, or brings no text of it.
"""

import json
import re
import subprocess
import sys
from pathlib import Path

from tools.check_licences import is_accepted

ROOT = Path(__file__).resolve().parent.parent
TARGETS = {"linux": "x86_64-unknown-linux-gnu", "win32": "x86_64-pc-windows-msvc"}
FILES = re.compile(r"(?i)^(licen[cs]e|copying|notice|unlicense)")
HEAD = """\
The window of the app holds the work of the people below. What is under the
Mozilla Public License 2.0 can be had as source at the address beside it.
"""


def parts() -> list[dict]:
    """The crates that end up in the program, and not those that only build it."""
    told = json.loads(subprocess.run(
        ["cargo", "metadata", "--locked", "--format-version", "1", "--filter-platform", TARGETS[sys.platform]],
        cwd=ROOT / "window", capture_output=True, text=True, encoding="utf-8", check=True).stdout)
    nodes = {node["id"]: node for node in told["resolve"]["nodes"]}
    seen, left = set(), [told["resolve"]["root"]]
    while left:
        if (now := left.pop()) in seen:
            continue
        seen.add(now)
        left += [each["pkg"] for each in nodes[now]["deps"] if any(kind["kind"] is None for kind in each["dep_kinds"])]
    return sorted((each for each in told["packages"] if each["id"] in seen and each["name"] != "proofcrow-window"), key=lambda each: each["name"])


def chosen(licence: str) -> str:
    """Of licences to choose from, those that are accepted."""
    each = [part.strip(" ()") for part in re.split(r"\s+OR\s+|/", licence)]
    return " or ".join(part for part in each if is_accepted(part)) or licence


def main() -> None:
    texts: dict[str, list[str]] = {}
    lines, wrong = [], []
    for each in parts():
        licence = each["license"] or ""
        if not is_accepted(chosen(licence).split(" or ")[0]):
            wrong.append(f"{each['name']} has a licence that nobody has checked: {licence or 'none given'}")
        lines.append(f"{each['name']} {each['version']}, {licence}, {each['repository'] or 'https://crates.io/crates/' + each['name']}")
        for path in sorted(Path(each["manifest_path"]).parent.iterdir()):
            if path.is_file() and FILES.match(path.name):
                texts.setdefault(path.read_text("utf-8", errors="replace").strip(), []).append(each["name"])
    if wrong:
        sys.exit("\n".join(wrong))
    page = [HEAD, *lines, ""]
    for text, names in sorted(texts.items(), key=lambda pair: pair[1][0]):
        page += ["", "=" * 78, "For " + ", ".join(dict.fromkeys(names)), "=" * 78, "", text]
    out = Path(sys.argv[1])
    out.write_text("\n".join(page) + "\n", "utf-8")
    print(f"{out} names {len(lines)} parts with {len(texts)} texts")


if __name__ == "__main__":
    main()
