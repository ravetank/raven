"""What the README and the handbook say has to be true: every command, link, setting and address in them."""

import argparse
import re
import runpy
import shlex
import sys
from pathlib import Path
from urllib.parse import unquote

import pytest

from app import cli
from config import explained, settings

ROOT = Path(__file__).resolve().parent.parent
PAGES = [ROOT / "README.md", ROOT / "CHANGELOG.md", ROOT / "benchmark" / "README.md", *sorted((ROOT / "docs").glob("*.md"))]
TEXT = {page: page.read_text(encoding="utf-8") for page in PAGES}


def _commands() -> list[tuple[str, str]]:
    """Every command in a block of code, and in the middle of a sentence, with the page it is on."""
    found = []
    for page, text in TEXT.items():
        lines = [line for block in re.findall(r"^```(?:\w*)\n(.*?)^```", text, re.S | re.M) for line in block.splitlines()]
        lines += re.findall(r"`((?:proofcrow|uv run) [^`\n]+)`", re.sub(r"^```.*?^```", "", text, flags=re.S | re.M))
        for line in lines:
            line = re.split(r"\s+#\s|\s{2,}|\s*>\s", line.strip())[0]  # what the command does, said beside it
            if re.match(r"(uv run )?(proofcrow|python)\s", line) and (page.name, line) not in found:
                found.append((page.name, line))
    return found


class Understood(Exception):
    pass


@pytest.mark.parametrize("page, line", _commands())
def test_every_command_is_one_that_proofcrow_knows(page, line, monkeypatch, capsys):
    """Up to the moment that it would begin. An option that isn't there, or lacks its value, ends the test here."""
    real = argparse.ArgumentParser.parse_args

    def parse(self, *given, **more):
        real(self, *given, **more)
        raise Understood

    monkeypatch.setattr(argparse.ArgumentParser, "parse_args", parse)
    words = shlex.split(line.replace("\\", "/"))
    words = words[2:] if words[0] == "uv" else words
    if words[:3] == ["python", "-m", "app.cli"]:
        words = ["proofcrow", *(words[3:] or ["status"])]
    if words[0] == "proofcrow" and len(words) == 2:  # where a sentence names it, it needn't be whole
        words.append("--help")
    monkeypatch.setenv("PROOFCROW_PLACE", str(ROOT))  # as if installed, because that brings a few more
    monkeypatch.setattr("app.installed.WINDOWS", False)  # and one more on Linux
    if words[0] == "proofcrow" and words[1] not in cli.ALSO:
        with pytest.raises((Understood, SystemExit)) as ended:
            cli.main(words[1:])
        assert ended.type is Understood or ended.value.code == 0
        return
    if words[0] == "proofcrow":
        module, options = cli.ALSO[words[1]][0], [word for word in words[2:] if word != "--help"]
    elif words[1] == "-m":
        module, options = words[2], words[3:]
    else:
        module, options = words[1].removesuffix(".py").replace("/", "."), words[2:]
    source = ROOT.joinpath(*module.split("."))
    assert source.with_suffix(".py").exists() or (source / "__main__.py").exists(), f"there is no {module}"
    if "ArgumentParser(" not in (source.with_suffix(".py") if source.with_suffix(".py").exists() else source / "__main__.py").read_text("utf-8"):
        assert not options, f"{module} takes no options"
        return
    monkeypatch.setattr(sys, "argv", [module, *options])
    with pytest.raises(Understood):
        runpy.run_module(module, run_name="__main__", alter_sys=True)


def _anchors(text: str) -> set[str]:
    """The names that GitHub gives to headings."""
    text = re.sub(r"^```.*?^```", "", text, flags=re.S | re.M)
    names = (re.sub(r"[^\w\- ]", "", re.sub(r"\[([^]]*)]\([^)]*\)", r"\1", title).lower()).replace(" ", "-")
             for title in re.findall(r"^#+ +(.+?) *$", text, re.M))
    return set(names)


@pytest.mark.parametrize("page", PAGES, ids=lambda page: page.relative_to(ROOT).as_posix())
def test_every_link_leads_somewhere(page):
    for link in re.findall(r"(?<!!)\[[^\]]+\]\(([^)\s]+)\)", re.sub(r"^```.*?^```", "", TEXT[page], flags=re.S | re.M)):
        if link.startswith(("http://", "https://", "mailto:")):
            continue
        where, _, anchor = unquote(link).partition("#")
        target = (page.parent / where).resolve() if where else page
        assert target.exists(), f"{link} leads nowhere"
        if anchor:
            assert anchor in _anchors(target.read_text(encoding="utf-8")), f"{link}: there is no such heading"


def test_every_setting_is_explained_and_the_page_of_settings_is_new():
    known = explained.read()
    named = {name for name in vars(settings) if re.fullmatch(r"[A-Z][A-Z0-9_]+", name)}
    explained_ones = {each.name for each in known}
    assert explained_ones <= named
    assert all(len(each.text) > 15 for each in known)
    assert TEXT[ROOT / "docs" / "settings.md"] == explained.as_page(known), "run: uv run python -m tools.settings_page"


def test_the_pages_name_only_settings_that_exist():
    allowed = {"DELETE", "GET", "POST", "HOME", "PATH", "NAME", "VALUE", "MODEL", "COLLECTION", "VERSION", "ADDRESS"}
    keys = {"PROOFCROW_API_KEY", "PROOFCROW_ANSWER_KEY", "PROOFCROW_FACTS_KEY", "PROOFCROW_SEARCH_KEY", "PROOFCROW_RESEARCH_KEY", "PROOFCROW_ADDRESS",
            "PROOFCROW_RERANKER_KEY", "PROOFCROW_EMBED_KEY", "PROOFCROW_DATA", "PROOFCROW_HOST"}
    source = "\n".join(path.read_text("utf-8") for path in [*ROOT.glob("*.py"), *(ROOT / "app").rglob("*.py"), *(ROOT / "config").glob("*.py"), *(ROOT / "installer").glob("*")]
                       if path.suffix in (".py", ".sh", ".iss"))
    for page, text in TEXT.items():
        if page.name == "CHANGELOG.md":  # the names before, in the first column
            text = re.sub(r"^ +\| [^|]+\|", "", text, flags=re.M)
        for name in set(re.findall(r"`([A-Z][A-Z0-9]*(?:_[A-Z0-9]+)*)(?: = [^`]*)?`", text)) - allowed:
            assert hasattr(settings, name) or name in source, f"{page.name} names {name}, which isn't a setting"
            assert name not in keys or name in source, f"{page.name} names the key {name}, which nothing reads"


def test_the_addresses_in_the_handbook_are_there():
    from app.api import app

    there = {(method, re.sub(r"\{\w+(:\w+)?}", "NAME", path)) for path, ways in app.openapi()["paths"].items() for method in (way.upper() for way in ways)}
    named = re.findall(r"`(GET|POST|DELETE) (/[^`?]*)`", TEXT[ROOT / "docs" / "apps.md"])
    assert len(named) > 6 and [each for each in named if each not in there] == []
