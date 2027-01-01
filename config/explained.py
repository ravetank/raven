"""
config/explained.py
What every setting does, taken from the comment above it in config/settings.py,
so that the handbook, the command line and the app all say the same.
"""

import ast
import re
import textwrap
from dataclasses import dataclass
from pathlib import Path

from config import in_words, own

HERE = Path(__file__).with_name("settings.py")
HEADING = re.compile(r"# ── (.+?) ─+$")
VARIABLE = re.compile(r'os\.environ\.get\("(\w+)"')


@dataclass
class Setting:
    """One thing that Proofcrow can be told."""
    name: str
    section: str
    usual: object      # its value when nobody changed it
    text: str          # what it does
    variable: str = "" # the environment variable that sets it for one run

    @property
    def title(self) -> str:
        return in_words.TITLES[self.name]

    @property
    def is_secret(self) -> bool:
        return self.name.endswith("_KEY")


def read(path: Path = HERE) -> list[Setting]:
    """All of them, in the order of the file."""
    source = path.read_text("utf-8")
    lines, found, section, above = source.splitlines(), [], "", []
    ends = {node.lineno: node for node in ast.parse(source).body if isinstance(node, ast.Assign)}
    number = 0
    while number < len(lines):
        line = lines[number]
        number += 1
        if heading := HEADING.match(line):
            section, above = heading[1], []
        elif line.startswith("#"):
            above.append(line.lstrip("# ").rstrip())
        elif node := ends.get(number):
            name = node.targets[0].id
            if own.names({name: None}):
                variable = VARIABLE.search(ast.get_source_segment(source, node.value) or "")
                found.append(Setting(name, section, _usual(node.value), " ".join(above), variable[1] if variable else ""))
            number, above = node.end_lineno, []
        else:
            above = []
    return found


def _usual(value: ast.expr) -> object:
    try:
        return ast.literal_eval(value)
    except ValueError:  # it can come from the environment, and is off or empty otherwise
        given = [each.value for each in ast.walk(value) if isinstance(each, ast.Constant)]
        return False if isinstance(value, ast.Compare) else given[1] if len(given) > 1 else ""


def as_page(settings: list[Setting]) -> str:
    """The handbook's page about them."""
    parts, section = [TOP], ""
    for each in settings:
        if each.section != section:
            section = each.section
            parts.append(f"## {section}")
        usual = own.written(each.usual) if each.usual not in (None, "") else "empty" if each.usual == "" else "nothing"
        shown = "a text of its own, see config/settings.py" if len(usual) > 80 else f"`{usual}`" if usual not in ("empty", "nothing") else usual
        also = f" In the environment: `{each.variable}`." if each.variable else ""
        parts.append(f"**{each.title}**, `{each.name}`, usually {shown}. {each.text}{also}{_effect(each.name)}")
    return "\n\n".join(parts) + "\n"


def _effect(name: str) -> str:
    more, less = in_words.MORE_AND_LESS.get(name, ("", ""))
    return f" Higher: {more[:1].lower()}{more[1:]} Lower: {less[:1].lower()}{less[1:]}" if more else ""


TOP = textwrap.dedent("""\
    # Settings

    You can change every one of them in the app, under Settings, where each stands under the title it has here. There you can search them, try
    a server before you use it, and go back to the usual value.

    They are kept in `settings.toml` in Proofcrow's data folder, one to a line:

    ```toml
    ANSWER_MODEL = "qwen3.5:9b"
    TEMPERATURE = 0.5
    ```

    Change them there or with `proofcrow set NAME VALUE`, and restart Proofcrow. `proofcrow set` shows the ones you changed, `proofcrow set NAME`
    explains one, and `proofcrow set NAME --default` takes yours back. A line that Proofcrow can't use stops it with a message that says what
    is wrong. Where a setting can also come from the environment, that wins, so you can try something for one run.

    This page is made from `config/settings.py` by `python -m tools.settings_page`.""")
