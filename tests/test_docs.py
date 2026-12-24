"""The README has to match the code."""

import ast
import re
from pathlib import Path

from config import settings

README = (Path(__file__).resolve().parent.parent / "README.md").read_text(encoding="utf-8")


def test_the_settings_in_the_readme_match_the_code():
    section = README.split("## Configuration Reference")[1].split("\n## ")[0]
    section = re.sub(r"```toml\n.*?```", "", section, flags=re.S)  # an example of your own values
    documented = re.findall(r"^([A-Z_]+)\s*=\s*(\"[^\"]*\"|[\d.]+|True|False)", section, re.MULTILINE)
    assert len(documented) > 10
    wrong = {
        name: (ast.literal_eval(value), getattr(settings, name))
        for name, value in documented
        if ast.literal_eval(value) != getattr(settings, name)
    }
    assert wrong == {}
