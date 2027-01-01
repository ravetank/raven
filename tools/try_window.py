"""Opens the installed app, looks at it, closes it, and sees that what it started ends with it.

    python tools/try_window.py FOLDER COMMAND THAT OPENS IT, OR ITS ENTRY IN THE START MENU
"""

import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ADDRESS = "http://127.0.0.1:8765/health"


def is_up() -> bool:
    try:
        return b'"proofcrow"' in urllib.request.build_opener(urllib.request.ProxyHandler({})).open(ADDRESS, timeout=3).read()
    except OSError:
        return False


def wait(for_what, seconds: int, words: str) -> None:
    until = time.monotonic() + seconds
    while not for_what():
        if time.monotonic() > until:
            raise SystemExit(f"✗ {words}")
        time.sleep(.5)
    print(f"✓ {words}")


def begin(command: list[str]) -> None:
    if command[0].endswith(".lnk"):
        os.startfile(command[0])  # what a click in the start menu does
    else:
        subprocess.Popen(command)


def picture(folder: Path, name: str) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    if sys.platform == "win32":
        from PIL import ImageGrab

        ImageGrab.grab().save(folder / f"{name}.png")
    else:
        subprocess.run(["import", "-window", "root", str(folder / f"{name}.png")], check=False)


def windows() -> bool:
    if sys.platform == "win32":
        said = subprocess.run(["tasklist", "/fi", "imagename eq proofcrow-window.exe", "/fo", "csv", "/nh"], capture_output=True, text=True).stdout
        return "proofcrow-window.exe" in said
    return subprocess.run(["pgrep", "-f", "proofcrow-window"], capture_output=True).returncode == 0


def main() -> None:
    folder, command = Path(sys.argv[1]), sys.argv[2:]
    assert not is_up(), "Proofcrow must not run yet"
    begin(command)
    time.sleep(1.5)
    picture(folder, "1-just-opened")
    wait(windows, 20, "the window is there")
    wait(is_up, 180, "it started Proofcrow")
    time.sleep(8)
    picture(folder, "2-ready")
    begin(command)  # once more
    time.sleep(3)
    wait(windows, 5, "a second start shows the same window")
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/im", "proofcrow-window.exe"], check=False)
    else:
        subprocess.run(["xdotool", "search", "--onlyvisible", "--class", "proofcrow-window", "windowclose"], check=False)
    wait(lambda: not windows(), 20, "it closes")
    wait(lambda: not is_up(), 30, "and Proofcrow with it, because the window had started it")


if __name__ == "__main__":
    main()
