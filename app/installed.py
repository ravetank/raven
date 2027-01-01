"""
app/installed.py
Installs Proofcrow for one person, without an administrator, and takes care of its
versions. It uses nothing but Python itself, because it runs before Proofcrow's
packages are there:

    uv run --no-project --python 3.13 app/installed.py install

Everything is in one folder: every version in a folder of its own, one line
that says which one is used, and your data beside them, which no version,
upgrade, rollback or removal touches.
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
import tomllib
from pathlib import Path

PYTHON = "3.13"
KEEP = 2                 # versions, so that there is one to go back to
DONE = ".installed"      # the last file written, so a version without it was broken off
LEAVE_OUT = {"data", ".git", ".github", ".venv", "tests", "benchmark", "design", "tools", "__pycache__", ".pytest_cache", ".ruff_cache"}
WINDOWS = sys.platform == "win32"
# A card's generation, as CUDA counts it
TURING, BLACKWELL = 7.5, 10.0
DRIVER_FOR_13 = 580      # the oldest driver for CUDA 13
DRIVER_FOR_12 = 528 if WINDOWS else 525

TRY = "import app.api, torch, sentence_transformers"  # what a version has to manage before it is used


class Problem(Exception):
    """Something the person has to know, without a traceback."""


def place() -> Path:
    """Proofcrow's folder."""
    if there := os.environ.get("PROOFCROW_PLACE"):
        return Path(there).resolve()
    if WINDOWS:
        return Path(os.environ["LOCALAPPDATA"]) / "Proofcrow"
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "proofcrow"


def _python_in(version: Path) -> Path:
    return version / ".venv" / ("Scripts/python.exe" if WINDOWS else "bin/python")


def _write(path: Path, text: str, runs: bool = False) -> None:
    """All there or not there."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fresh = path.with_name(f"{path.name}.new")
    fresh.write_text(text, "utf-8", newline="")
    if runs:
        fresh.chmod(0o755)
    fresh.replace(path)


# ── versions ───────────────────────────────────────────────────────────────────

def _order(version: str) -> tuple:
    """1.10.0 comes after 1.9.2, and 1.0.0rc1 before 1.0.0."""
    numbers = [int(part) for part in re.findall(r"\d+", re.split(r"[a-z]", version)[0])]
    early = re.search(r"([a-z]+)(\d*)", version)
    return (*numbers, *[0] * (4 - len(numbers)), (0, early[1], int(early[2] or 0)) if early else (1, "", 0))


def versions(home: Path) -> list[str]:
    """Every version that is whole, oldest first."""
    return sorted((done.parent.name for done in (home / "versions").glob(f"*/{DONE}")), key=_order)


def current(home: Path) -> str:
    try:
        return (home / "current").read_text("utf-8").strip()
    except FileNotFoundError:
        return ""


def use(home: Path, version: str) -> None:
    """Switch to a version that is there. The launchers read this one line."""
    if version not in versions(home):
        raise Problem(f"Version {version} isn't here. There are: {', '.join(versions(home)) or 'none'}")
    _write(home / "current", version + "\n")
    _put_window(home, version)


def _window_in(folder: Path) -> Path:
    return folder / ("proofcrow-window.exe" if WINDOWS else "proofcrow-window")


def _put_window(home: Path, version: str) -> None:
    """The window of the version in use, where the menu entry finds it. One that is open now goes on until it is closed."""
    ours, there = _window_in(home / "versions" / version / "window"), _window_in(home / "bin")
    there.parent.mkdir(parents=True, exist_ok=True)
    old = there.with_name(f"{there.name}.old")
    try:
        old.unlink(missing_ok=True)
        if there.exists():
            there.replace(old)  # Windows lets a program that runs be renamed, and not be replaced
        if ours.exists():
            shutil.copy2(ours, there)
        old.unlink(missing_ok=True)
    except OSError:
        pass  # it is still open, and goes next time


# ── installing ─────────────────────────────────────────────────────────────────

def cards() -> list[tuple[str, float, int]]:
    """The NVIDIA cards: name, generation and driver."""
    tool = shutil.which("nvidia-smi")
    if not tool:
        return []
    try:
        said = subprocess.run([tool, "--query-gpu=name,compute_cap,driver_version", "--format=csv,noheader"],
                              capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return []
    found = []
    for line in said.stdout.splitlines() if said.returncode == 0 else []:
        name, _, rest = line.partition(",")
        numbers = re.fullmatch(r"\s*(\d+\.\d+)\s*,\s*(\d+)[\d.]*\s*", rest)
        if numbers:
            found.append((name.strip(), float(numbers[1]), int(numbers[2])))
    return found


def build_for(found: list[tuple[str, float, int]]) -> tuple[str, str]:
    """Which PyTorch these cards need, and what to say about it."""
    if not found:
        return "cpu", "There is no NVIDIA card here, so Proofcrow's own models run on the processor."
    names, driver = ", ".join(name for name, _, _ in found), found[0][2]
    oldest, newest = min(each[1] for each in found), max(each[1] for each in found)
    if newest >= BLACKWELL:
        old = [name for name, kind, _ in found if kind < TURING]
        if driver < DRIVER_FOR_13:
            return "cpu", f"{names} needs NVIDIA driver {DRIVER_FOR_13} or newer, and this is {driver}. Until you update it and install Proofcrow " \
                          "again, its own models run on the processor."
        return "cu132", f"Proofcrow uses {names}." + (f" It can't use {', '.join(old)} beside it, because no PyTorch covers both." if old else "")
    if oldest >= TURING and driver >= DRIVER_FOR_13:
        return "cu132", f"Proofcrow uses {names}."
    if driver >= DRIVER_FOR_12:
        return "cu126", f"Proofcrow uses {names}."
    return "cpu", f"The NVIDIA driver {driver} is too old for {names}. Until you update it and install Proofcrow again, its own models run on the processor."


def _environment(home: Path) -> dict[str, str]:
    """For uv: everything it fetches stays in Proofcrow's folder, so that removing Proofcrow removes it."""
    kept = {name: value for name, value in os.environ.items() if name not in ("VIRTUAL_ENV", "PYTHONPATH", "PYTHONHOME", "UV_PROJECT_ENVIRONMENT")}
    return kept | {
        "UV_PYTHON_INSTALL_DIR": str(home / "python"), "UV_CACHE_DIR": str(home / "cache"), "UV_PYTHON_PREFERENCE": "only-managed",
        "UV_NO_CONFIG": "1",
    }


def install(source: Path, home: Path, uv: Path, build: str = "", data: Path | None = None) -> str:
    """Put the version in `source` beside the others, try it, and only then switch to it."""
    version = tomllib.loads((source / "pyproject.toml").read_text("utf-8"))["project"]["version"]
    there, before = home / "versions" / version, current(home)
    print(f"Installing Proofcrow {version} in {home}")
    if source.resolve() != there.resolve():
        if there.exists() and before != version:
            shutil.rmtree(there)  # one that was broken off, or is installed once more
        (there / DONE).unlink(missing_ok=True)
        shutil.copytree(source, there, ignore=lambda _, names: LEAVE_OUT & set(names), dirs_exist_ok=True)
    (home / "bin").mkdir(parents=True, exist_ok=True)
    own_uv = home / "bin" / uv.name
    if uv.resolve() != own_uv.resolve():
        shutil.copy2(uv, own_uv)

    choice, why = (build, f"PyTorch as you asked: {build}.") if build else build_for(cards())
    print(f"{why}\nFetching Python and Proofcrow's packages. That is {'about 1 GB' if choice == 'cpu' else '3 to 4 GB'} the first time ...", flush=True)
    done = subprocess.run([str(own_uv), "sync", "--locked", "--no-dev", "--extra", choice, "--python", PYTHON, "--project", str(there)],
                          env=_environment(home))
    if done.returncode:
        raise Problem(f"The packages couldn't be installed. {_unchanged(before, version)} Check the internet connection and the room on the disk, and try again.")

    if data:
        _write(home / "data_folder", f"{data.expanduser().resolve()}\n")
    data_folder(home).mkdir(parents=True, exist_ok=True)
    print("Trying it ...", flush=True)
    done = subprocess.run([str(_python_in(there)), "-c", TRY],
                          cwd=there, env=_for_proofcrow(home), capture_output=True, text=True, encoding="utf-8", errors="replace")
    if done.returncode:
        raise Problem(f"Proofcrow {version} doesn't run here. {_unchanged(before, version)}\n{done.stderr[-2000:]}")

    (there / DONE).write_text(json.dumps({"build": choice, "on": time.strftime("%Y-%m-%d")}), "utf-8")
    use(home, version)
    if before and before != version:
        _write(home / "previous", before + "\n")
    _launchers(home)
    for old in set(versions(home)) - {version, before or version, *versions(home)[-KEEP:]}:
        shutil.rmtree(home / "versions" / old, ignore_errors=True)
    print(f"\n✓ Proofcrow {version} is installed." + (f" 'proofcrow rollback' goes back to {before}." if before and before != version else ""))
    return version


def _unchanged(before: str, version: str = "") -> str:
    if before == version:
        return "This version may not work until it is installed again."
    return f"Proofcrow {before} is still the one in use, and works as before." if before else "Nothing was changed."


def data_folder(home: Path) -> Path:
    """Your documents, collections and settings."""
    try:
        return Path((home / "data_folder").read_text("utf-8").strip())
    except FileNotFoundError:
        return home / "data"


def _for_proofcrow(home: Path) -> dict[str, str]:
    return _environment(home) | {"PROOFCROW_PLACE": str(home), "PROOFCROW_HOME": os.environ.get("PROOFCROW_HOME") or str(data_folder(home)), "PYTHONUTF8": "1"}


# ── starting it ────────────────────────────────────────────────────────────────

IN_WINDOWS = """\
@echo off\r
rem Starts the version of Proofcrow that is in use\r
setlocal\r
for %%I in ("%~dp0..") do set "PROOFCROW_PLACE=%%~fI"\r
set /p PROOFCROW_VERSION=<"%PROOFCROW_PLACE%\\current"\r
if not defined PROOFCROW_HOME if exist "%PROOFCROW_PLACE%\\data_folder" set /p PROOFCROW_HOME=<"%PROOFCROW_PLACE%\\data_folder"\r
if not defined PROOFCROW_HOME set "PROOFCROW_HOME=%PROOFCROW_PLACE%\\data"\r
set "PYTHONUTF8=1"\r
"%PROOFCROW_PLACE%\\versions\\%PROOFCROW_VERSION%\\.venv\\Scripts\\python.exe" "%PROOFCROW_PLACE%\\versions\\%PROOFCROW_VERSION%\\app\\cli.py" %*\r
exit /b %ERRORLEVEL%\r
"""

IN_LINUX = """\
#!/bin/sh
# Starts the version of Proofcrow that is in use
PROOFCROW_PLACE={place}
export PROOFCROW_PLACE
version=$(cat "$PROOFCROW_PLACE/current") || exit 1
if [ -z "$PROOFCROW_HOME" ]; then
    PROOFCROW_HOME=$(cat "$PROOFCROW_PLACE/data_folder" 2>/dev/null) || PROOFCROW_HOME=$PROOFCROW_PLACE/data
fi
export PROOFCROW_HOME PYTHONUTF8=1
exec "$PROOFCROW_PLACE/versions/$version/.venv/bin/python" "$PROOFCROW_PLACE/versions/$version/app/cli.py" "$@"
"""


MENU_ENTRY = """\
[Desktop Entry]
Type=Application
Name=Proofcrow
Comment=Ask your own documents
Exec="{place}/bin/proofcrow" open
Icon={place}/bin/proofcrow.png
Terminal=false
Categories=Office;Utility;
StartupWMClass=proofcrow-window
"""


def _menu_entry() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "applications" / "proofcrow.desktop"


def _commands_folder() -> Path:
    return Path.home() / ".local" / "bin"


def _launchers(home: Path) -> None:
    if WINDOWS:
        _write(home / "bin" / "proofcrow.cmd", IN_WINDOWS)
        return
    _write(home / "bin" / "proofcrow", IN_LINUX.format(place="'" + str(home).replace("'", "'\\''") + "'"), runs=True)
    link = _commands_folder() / "proofcrow"
    link.parent.mkdir(parents=True, exist_ok=True)
    if link.is_symlink() or not link.exists():
        link.unlink(missing_ok=True)
        link.symlink_to(home / "bin" / "proofcrow")
    else:
        print(f"! There is another 'proofcrow' at {link}, so it stays. Proofcrow's own is {home / 'bin' / 'proofcrow'}")
    if _window_in(home / "bin").exists():
        icon = home / "versions" / current(home) / "app" / "web" / "icons" / "icon-512.png"
        shutil.copy2(icon, home / "bin" / "proofcrow.png")
        _write(_menu_entry(), MENU_ENTRY.format(place=str(home).replace("\\", "\\\\")))
    if str(link.parent) not in os.environ.get("PATH", "").split(os.pathsep):
        print(f"! {link.parent} isn't in your PATH yet. Sign in again, or use {link}")


# ── going back, and removing it ────────────────────────────────────────────────

def rollback(home: Path, version: str = "") -> str:
    """Use an earlier version again: the one before this one, or the one that is named."""
    now = current(home)
    others = [each for each in versions(home) if each != now]
    try:
        last = (home / "previous").read_text("utf-8").strip()
    except FileNotFoundError:
        last = ""
    chosen = version or (last if last in others else others[-1] if others else "")
    if not chosen:
        raise Problem(f"Proofcrow {now} is the only version here, so there is nothing to go back to.")
    use(home, chosen)
    _write(home / "previous", now + "\n")
    return chosen


def remove(home: Path, data_too: bool = False) -> Path | None:
    """Remove Proofcrow. Your data stays, and where it is comes back, unless you ask for that to go too."""
    kept = data_folder(home)
    if not versions(home) and not (home / "current").exists():
        raise Problem(f"There is no Proofcrow in {home}")
    if not WINDOWS:
        link = _commands_folder() / "proofcrow"
        if link.is_symlink() and home in link.readlink().parents:
            link.unlink()
        _menu_entry().unlink(missing_ok=True)
    for name in ("current", "previous", "versions", "python", "cache", "bin"):
        there = home / name
        shutil.rmtree(there, ignore_errors=True) if there.is_dir() else there.unlink(missing_ok=True)
    if data_too:
        shutil.rmtree(kept, ignore_errors=True)
        (home / "data_folder").unlink(missing_ok=True)
        if home.exists() and not any(home.iterdir()):
            home.rmdir()
        return None
    return kept


# ── commands ───────────────────────────────────────────────────────────────────

def commands(command) -> None:
    """What the installed proofcrow can do beside everything else."""
    home = os.environ.get("PROOFCROW_PLACE")
    if not home:
        return
    home = Path(home)

    def show(_: argparse.Namespace) -> int:
        for each in versions(home):
            print(f"{'→' if each == current(home) else ' '} {each}")
        return 0

    def back(given: argparse.Namespace) -> int:
        return _say(lambda: f"Proofcrow {rollback(home, given.to)} is in use now. If Proofcrow is running, restart it: proofcrow stop, and proofcrow start")

    def gone(given: argparse.Namespace) -> int:
        from app import autostart

        folder = data_folder(home)
        if given.data_too:
            print(f"This also deletes your collections, documents in Proofcrow and settings in {folder}, for good.")
            if input("Type 'delete' to go on: ").strip() != "delete":
                print("Nothing was removed.")
                return 1
        autostart.switch(False)
        return _say(lambda: f"Proofcrow is removed. Your data is still in {kept}" if (kept := remove(home, given.data_too)) else "Proofcrow and its data are removed.")

    command("versions", show, "list the versions that are installed")
    command("rollback", back, "go back to the version before").add_argument("--to", default="", metavar="VERSION")
    if not WINDOWS:  # there it is under Settings, Apps
        command("uninstall", gone, "remove Proofcrow, and keep your data").add_argument("--data-too", action="store_true", help="delete your data as well")


def _say(do) -> int:
    try:
        print(do())
        return 0
    except Problem as problem:
        print(f"✗ {problem}", file=sys.stderr)
        return 1


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Install Proofcrow, or take care of its versions")
    parser.add_argument("what", choices=["install", "rollback", "remove"])
    parser.add_argument("--uv", type=Path, help="the uv program that came with Proofcrow")
    parser.add_argument("--build", default="", choices=["", "cpu", "cu126", "cu132"], help="PyTorch for these cards, instead of what fits")
    parser.add_argument("--data", type=Path, help="a folder for your data, such as one on a larger disk")
    given = parser.parse_args()
    home = place()
    try:
        if given.what == "install":
            uv = given.uv or Path(shutil.which("uv") or "")
            if not uv.is_file():
                raise Problem("The uv program that installs Proofcrow's packages isn't here.")
            install(Path(__file__).resolve().parent.parent, home, uv, given.build, given.data)
        elif given.what == "rollback":
            print(f"Proofcrow {rollback(home)} is in use now")
        else:
            remove(home)
    except Problem as problem:
        print(f"\n✗ {problem}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
