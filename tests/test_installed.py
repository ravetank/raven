"""Installing, upgrading, going back and removing, with a stand-in for uv. The real thing runs on GitHub."""

import json
import os
import shutil
import subprocess
import sys

import pytest

from app import installed
from tests.conftest import ROOT

WINDOWS = sys.platform == "win32"
# It makes a Python for the project that finds the packages which are here already
UV = f"""\
import os, sys, venv
from pathlib import Path
if os.environ.get("UV_FAILS"):
    sys.exit(1)
given = dict(zip(sys.argv, sys.argv[1:]))
project = Path(given["--project"])
venv.create(project / ".venv", symlinks=os.name != "nt")
[packages] = [path for path in (project / ".venv").rglob("site-packages") if path.is_dir()]
(packages / "here.pth").write_text({chr(10).join(path for path in sys.path if path.endswith("-packages"))!r}, "utf-8")
(project / "extra").write_text(given["--extra"])
"""


@pytest.fixture
def pc(tmp_path, monkeypatch):
    """A home folder, a program called uv, and something to install."""
    monkeypatch.setenv("HOME", str(tmp_path / "me"))
    monkeypatch.setenv("RAVEN_PLACE", str(tmp_path / "it's raven"))
    monkeypatch.delenv("RAVEN_HOME")
    monkeypatch.setattr(installed, "cards", lambda: [])
    monkeypatch.setattr(installed, "TRY", "import app.api")
    (tmp_path / "uv.py").write_text(UV, "utf-8")
    uv = tmp_path / ("uv.cmd" if WINDOWS else "uv")
    line = f'"{sys.executable}" "{tmp_path / "uv.py"}"'
    uv.write_text(f"@{line} %*\n" if WINDOWS else f'#!/bin/sh\nexec {line} "$@"\n')
    uv.chmod(0o755)

    def package(version, breaks=False):
        folder = tmp_path / f"package-{version}"
        if folder.exists():
            return folder
        for part in ("app", "config"):
            shutil.copytree(ROOT / part, folder / part, ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copy(ROOT / "preprocess.py", folder)
        (folder / "tests").mkdir()
        (folder / "pyproject.toml").write_text(f'[project]\nname = "rag"\nversion = "{version}"\n')
        if breaks:
            (folder / "app" / "api.py").write_text("raise RuntimeError('broken on purpose')")
        return folder

    return type("PC", (), {"uv": uv, "package": staticmethod(package), "home": installed.place(), "path": tmp_path,
                           "install": lambda self, *a, **k: installed.install(package(*a), installed.place(), uv, **k)})()


def raven(pc, *arguments, **environment):
    kept = {name: value for name, value in os.environ.items() if name not in ("RAVEN_PLACE", "RAVEN_HOME")}
    command = pc.home / "bin/raven.cmd" if WINDOWS else pc.path / "me/.local/bin/raven"
    return subprocess.run([str(command), *arguments], capture_output=True, text=True, encoding="utf-8", timeout=60, env=kept | environment)


def test_install_upgrade_go_back_and_remove(pc):
    pc.install("1.0.0")
    assert raven(pc, "--version").stdout == "Proofcrow 1.0.0\n"
    assert not (pc.home / "versions/1.0.0/tests").exists() and (pc.home / "bin" / pc.uv.name).exists()
    assert raven(pc, "set", "ANSWER_MODEL", "my model").returncode == 0
    (pc.home / "data/raw/mine").mkdir(parents=True)
    (pc.home / "data/raw/mine/a.md").write_text("mine")

    pc.install("1.1.0")
    pc.install("1.10.0")
    assert raven(pc, "--version").stdout == "Proofcrow 1.10.0\n"
    assert raven(pc, "versions").stdout.split() == ["1.1.0", "→", "1.10.0"], "two are kept"
    assert raven(pc, "set", "ANSWER_MODEL").stdout.startswith('ANSWER_MODEL = "my model"\n')

    assert "1.1.0 is in use" in raven(pc, "rollback").stdout
    assert raven(pc, "--version").stdout == "Proofcrow 1.1.0\n"
    assert "1.10.0 is in use" in raven(pc, "rollback").stdout, "and forward again"

    if WINDOWS:  # there it is under Settings, Apps, which calls this
        installed.remove(pc.home)
    else:
        done = raven(pc, "uninstall", PATH="/usr/bin:/bin")
        assert "still in" in done.stdout, done.stderr
    assert sorted(each.name for each in pc.home.iterdir()) == ["data"] and not (pc.path / "me/.local/bin/raven").is_symlink()
    assert (pc.home / "data/raw/mine/a.md").read_text() == "mine"
    pc.install("1.10.0")
    assert raven(pc, "set", "ANSWER_MODEL").stdout.startswith('ANSWER_MODEL = "my model"\n'), "and it is all back"


@pytest.mark.parametrize("how", ["packages", "program"])
def test_an_upgrade_that_fails_leaves_the_old_one_in_use(pc, monkeypatch, how):
    pc.install("1.0.0")
    if how == "packages":
        monkeypatch.setenv("UV_FAILS", "yes")
    with pytest.raises(installed.Problem, match="1.0.0 is still the one in use"):
        pc.install("1.1.0", how == "program")
    assert raven(pc, "--version").stdout == "Proofcrow 1.0.0\n" and installed.versions(pc.home) == ["1.0.0"]
    assert "only version" in raven(pc, "rollback").stderr
    monkeypatch.delenv("UV_FAILS", raising=False)
    shutil.rmtree(pc.path / "package-1.1.0")
    pc.install("1.1.0")
    assert raven(pc, "--version").stdout == "Proofcrow 1.1.0\n"


def test_data_can_be_on_another_disk(pc):
    pc.install("1.0.0", data=pc.path / "big disk")
    assert raven(pc, "set", "TEMPERATURE", "0.5").returncode == 0
    assert (pc.path / "big disk/settings.toml").exists() and not (pc.home / "data").exists()
    installed.remove(pc.home)
    assert (pc.path / "big disk/settings.toml").exists()


@pytest.mark.skipif(WINDOWS, reason="nothing goes into a folder of commands there")
def test_another_program_called_raven_is_left_alone(pc, capsys):
    other = pc.path / "me/.local/bin/raven"
    other.parent.mkdir(parents=True)
    other.write_text("not ours")
    pc.install("1.0.0")
    assert other.read_text() == "not ours" and "There is another 'raven'" in capsys.readouterr().out


@pytest.mark.parametrize("found, build, says", [
    ([], "cpu", "no NVIDIA card"),
    ([("GTX 1070", 6.1, 581), ("RTX 3090", 8.6, 581)], "cu126", "GTX 1070, RTX 3090"),
    ([("RTX 3090", 8.6, 581)], "cu132", "RTX 3090"), ([("RTX 3090", 8.6, 560)], "cu126", "RTX 3090"),
    ([("RTX 5090", 12.0, 595)], "cu132", "RTX 5090"), ([("RTX 5090", 12.0, 572)], "cpu", "driver 580"),
    ([("GTX 1070", 6.1, 595), ("RTX 5090", 12.0, 595)], "cu132", "can't use GTX 1070"),
    ([("GTX 1070", 6.1, 470)], "cpu", "too old"),
])
def test_pytorch_fits_the_cards(found, build, says):
    choice, why = installed.build_for(found)
    assert choice == build and says in why


def test_the_cards_are_read(monkeypatch):
    said = "NVIDIA GeForce GTX 1070, 6.1, 581.42\nNVIDIA GeForce RTX 3090, 8.6, 581.42\n"
    monkeypatch.setattr(installed.shutil, "which", lambda name: "/usr/bin/nvidia-smi")
    monkeypatch.setattr(installed.subprocess, "run", lambda *_, **__: subprocess.CompletedProcess([], 0, said))
    assert installed.cards() == [("NVIDIA GeForce GTX 1070", 6.1, 581), ("NVIDIA GeForce RTX 3090", 8.6, 581)]


def test_versions_are_in_the_right_order():
    given = ["1.10.0", "1.9.2", "1.0.0", "1.0.0rc1", "1.0.0a2", "0.1.0"]
    assert sorted(given, key=installed._order) == ["0.1.0", "1.0.0a2", "1.0.0rc1", "1.0.0", "1.9.2", "1.10.0"]


def test_the_version_that_is_installed_says_how(pc):
    pc.install("1.0.0")
    assert json.loads((pc.home / "versions/1.0.0" / installed.DONE).read_text())["build"] == "cpu"
