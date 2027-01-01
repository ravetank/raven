"""
app/autostart.py
Starts Proofcrow when you sign in, without a window. On Windows that is a line
among the programs that start with your account, and on Linux a service of
your account. Neither needs an administrator.
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

from app.errors import ProofcrowError
from config import settings

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
SERVICE = """\
[Unit]
Description=Proofcrow, answers from your own documents

[Service]
ExecStart={command} start
Restart=on-failure
RestartSec=5
{environment}
[Install]
WantedBy=default.target
"""


def _command() -> list[str]:
    """What starts this Proofcrow. An installed one has a command that stays the same in every version."""
    if place := os.environ.get("PROOFCROW_PLACE"):
        return [str(Path(place) / "bin" / ("proofcrow.cmd" if sys.platform == "win32" else "proofcrow"))]
    return [sys.executable, str(settings.BASE_DIR / "app" / "cli.py")]


def _unit() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "systemd" / "user" / "proofcrow.service"


def is_on() -> bool:
    """Whether it starts by itself."""
    if sys.platform != "win32":
        return _unit().exists()
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            return bool(winreg.QueryValueEx(key, "Proofcrow")[0])
    except FileNotFoundError:
        return False


def switch(on: bool, now: bool = True) -> str:
    """Turn it on or off, and say what came of it. Without `now`, the one that is running goes on as it is."""
    if sys.platform == "win32":
        import winreg

        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            if on:  # conhost --headless runs it without a window
                winreg.SetValueEx(key, "Proofcrow", 0, winreg.REG_SZ, "conhost.exe --headless " + subprocess.list2cmdline([*_command(), "start"]))
            else:
                try:
                    winreg.DeleteValue(key, "Proofcrow")
                except FileNotFoundError:
                    pass
        return "Proofcrow starts when you sign in to Windows." if on else "Proofcrow no longer starts by itself."

    unit, control = _unit(), shutil.which("systemctl")
    if not control:
        raise ProofcrowError("This system has no systemd, so start 'proofcrow start' with whatever starts your other programs.", 501, "no_systemd")
    if on:
        unit.parent.mkdir(parents=True, exist_ok=True)
        kept = {name: os.environ[name] for name in ("PROOFCROW_HOME",) if os.environ.get(name) and not os.environ.get("PROOFCROW_PLACE")}
        unit.write_text(SERVICE.format(command=" ".join(_quoted(part) for part in _command()),
                                       environment="".join(f'Environment={_quoted(f"{name}={value}")}\n' for name, value in kept.items())), "utf-8")
    elif not unit.exists():
        return "Proofcrow doesn't start by itself."
    steps = [["daemon-reload"], ["enable", *(["--now"] if now else []), unit.name]] if on else [["disable", *(["--now"] if now else []), unit.name]]
    for step in steps:
        done = subprocess.run([control, "--user", *step], capture_output=True, text=True, timeout=60)
        if done.returncode and on:
            raise ProofcrowError(f"systemd didn't take it: {done.stderr.strip()}", 500, "autostart_failed")
    if not on:
        unit.unlink(missing_ok=True)
        subprocess.run([control, "--user", "daemon-reload"], capture_output=True, timeout=60)
    return "Proofcrow runs now, and starts when you sign in. Its log: journalctl --user -u proofcrow" if on else "Proofcrow no longer starts by itself."


def _quoted(text: str) -> str:
    """For a systemd file, where % and quotes mean something."""
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%") + '"'
