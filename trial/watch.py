"""Opens the window, takes pictures from its first moment on, presses keys, and says what came of it."""

import json
import subprocess
import sys
import time
from pathlib import Path

import psutil
from PIL import Image, ImageGrab

HERE, WINDOWS = Path(__file__).resolve().parent, sys.platform == "win32"
program, port = Path(sys.argv[1]).resolve(), "18765"
shots = HERE / "shots"
shots.mkdir(exist_ok=True)


def brightest(image: Image.Image) -> float:
    """How much of the picture is nearly white."""
    small = image.convert("L").resize((200, 125))
    return sum(small.histogram()[235:]) / (200 * 125)


def press(*keys: str) -> None:
    for key in keys:
        if WINDOWS:
            sent = {"Tab": "{TAB}", "alt+Down": "%{DOWN}", "ctrl+k": "^k", "ctrl+slash": "^/", "Escape": "{ESC}"}[key]
            subprocess.run(["powershell", "-NoProfile", "-Command", f"(New-Object -ComObject WScript.Shell).SendKeys('{sent}')"], check=True)
        else:
            subprocess.run(["xdotool", "key", key], check=True)
        time.sleep(.4)


before = ImageGrab.grab()
# The server starts late on purpose. That is what the window's own first page is for
began = time.perf_counter()
window = subprocess.Popen([program, "--address", f"http://127.0.0.1:{port}", "--", sys.executable, str(HERE / "serve.py"), port])
kept = []
while time.perf_counter() - began < 40 and not ((HERE / "report.json").exists() and time.perf_counter() - began > 12):
    kept.append((time.perf_counter() - began, ImageGrab.grab()))
    if len(kept) > 300:
        time.sleep(.1)
if not WINDOWS:
    subprocess.run("xdotool search --name Raven windowactivate --sync || xdotool search --name Raven windowfocus", shell=True, check=False)
press("Tab", "Tab", "ctrl+k", "alt+Down", "ctrl+slash", "Escape")
time.sleep(1)
report = json.loads((HERE / "report.json").read_text("utf-8")) if (HERE / "report.json").exists() else {"nothing": "The page never reported"}
base = brightest(before)
drawn = [(at, image) for at, image in kept if image.tobytes() != before.tobytes()]
report["pictures"] = len(kept)
report["window_after"] = round(drawn[0][0], 2) if drawn else None
report["white_before"] = round(base, 4)
report["most_white"] = round(max(brightest(image) for _, image in kept), 4)
everyone = [psutil.Process(window.pid), *psutil.Process(window.pid).children(recursive=True)]
report["memory_mb"] = {f"{each.name()} {each.pid}": round(each.memory_info().rss / 1e6) for each in everyone if each.is_running()}
report["program_mb"] = round(program.stat().st_size / 1e6, 1)
for at, image in (drawn[:3] + drawn[len(drawn) // 3:len(drawn) // 3 + 1] + drawn[-1:]):
    image.save(shots / f"{at:05.2f}.png")
ImageGrab.grab().save(shots / "end.png")
(HERE / "result.json").write_text(json.dumps(report, indent=1), "utf-8")
print(json.dumps(report, indent=1))
window.terminate()
