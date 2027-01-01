"""
installer/package.py
Makes what people download: one file for Linux, and the folder that Inno Setup
turns into the installer for Windows.

    uv run --no-project installer/package.py linux    --uv /path/to/uv       dist/proofcrow-1.0.0-linux-x64.run
    uv run --no-project installer/package.py windows  --uv C:/path/to/uv.exe dist/windows, for proofcrow.iss

What goes in is what Git knows, so nothing private that lies in the folder can
end up in a download. Proofcrow's packages aren't in it: the installer fetches
exactly the locked ones from their makers.
"""

import argparse
import hashlib
import io
import shutil
import subprocess
import sys
import tarfile
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.installed import LEAVE_OUT

HEAD = """\
#!/bin/sh
# Installs Proofcrow {version} for your account. No administrator is needed.
#   sh {name}                     install or upgrade
#   sh {name} --data /big/proofcrow   keep your data there
set -e
case "$(uname -s) $(uname -m)" in "Linux x86_64") ;; *) echo "Proofcrow runs on Linux with an x86-64 processor." >&2; exit 1;; esac
if [ "$(id -u)" = 0 ] && [ -z "$PROOFCROW_PLACE" ]; then echo "Run this as yourself, not as root. Proofcrow is installed for one account." >&2; exit 1; fi
here=$(mktemp -d)
trap 'rm -rf "$here"' EXIT INT TERM
tail -n +{line} "$0" > "$here/proofcrow.tar.xz"
if [ "$(sha256sum "$here/proofcrow.tar.xz" | cut -d' ' -f1)" != {sum} ]; then echo "This file is damaged. Download it again." >&2; exit 1; fi
tar -xJf "$here/proofcrow.tar.xz" -C "$here"
PROOFCROW_PLACE=${{PROOFCROW_PLACE:-${{XDG_DATA_HOME:-$HOME/.local/share}}/proofcrow}}
export PROOFCROW_PLACE UV_PYTHON_INSTALL_DIR="$PROOFCROW_PLACE/python" UV_CACHE_DIR="$PROOFCROW_PLACE/cache"
"$here/proofcrow/uv" run --quiet --no-config --no-project --managed-python --python 3.13 "$here/proofcrow/app/installed.py" install --uv "$here/proofcrow/uv" "$@"
echo "
Next: proofcrow setup"
exit 0
"""


def version() -> str:
    return tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))["project"]["version"]


def contents() -> list[Path]:
    """The files that Git knows, without what only builds and tests Proofcrow."""
    listed = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split("\0")
    return [Path(name) for name in listed if name and Path(name).parts[0] not in LEAVE_OUT | {"installer", "window", ".gitignore"}]


def examples() -> list[Path]:
    """The invented manuals that people can try Proofcrow with. The benchmark asks about them too."""
    return sorted((ROOT / "benchmark" / "documents" / "synths").glob("*.md"))


def linux(uv: Path, out: Path, window: Path | None = None) -> Path:
    packed = io.BytesIO()

    def tidy(info: tarfile.TarInfo) -> tarfile.TarInfo:
        info.uid = info.gid = 0
        info.uname = info.gname = ""
        info.mtime = 0  # the same files always make the same download
        return info

    with tarfile.open(fileobj=packed, mode="w:xz") as made:
        for name in contents():
            made.add(ROOT / name, f"proofcrow/{name.as_posix()}", filter=tidy)
        for path in examples():
            made.add(path, f"proofcrow/examples/synths/{path.name}", filter=tidy)
        def program(info: tarfile.TarInfo) -> tarfile.TarInfo:
            info.mode = 0o755
            return tidy(info)

        made.add(uv, "proofcrow/uv", filter=program)
        if window:
            made.add(window, "proofcrow/window/proofcrow-window", filter=program)
            made.add(window.with_name("licences.txt"), "proofcrow/window/licences.txt", filter=tidy)
    name, data = f"proofcrow-{version()}-linux-x64.run", packed.getvalue()
    sizes = {"version": version(), "name": name, "sum": hashlib.sha256(data).hexdigest()}
    head = HEAD.format(line=HEAD.count("\n") + 1, **sizes)
    out.mkdir(parents=True, exist_ok=True)
    (out / name).write_bytes(head.encode() + data)
    (out / name).chmod(0o755)
    return out / name


def windows(uv: Path, out: Path, window: Path | None = None) -> Path:
    there = out / "windows"
    shutil.rmtree(there, ignore_errors=True)
    for name in contents():
        (there / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, there / name)
    (there / "examples" / "synths").mkdir(parents=True)
    for path in examples():
        shutil.copyfile(path, there / "examples" / "synths" / path.name)
    shutil.copyfile(uv, there / "uv.exe")
    if window:
        (there / "window").mkdir()
        shutil.copyfile(window, there / "window" / "proofcrow-window.exe")
        shutil.copyfile(window.with_name("licences.txt"), there / "window" / "licences.txt")
    shutil.copyfile(ROOT / "installer" / "install.cmd", there / "install.cmd")
    return there


def main() -> None:
    parser = argparse.ArgumentParser(description="Make Proofcrow's downloads")
    parser.add_argument("system", choices=["linux", "windows"])
    parser.add_argument("--uv", type=Path, required=True)
    parser.add_argument("--window", type=Path, help="the app's window, built from window/. Without it, the app opens in the browser")
    parser.add_argument("--out", type=Path, default=ROOT / "dist")
    given = parser.parse_args()
    made = {"linux": linux, "windows": windows}[given.system](given.uv.resolve(strict=True), given.out, given.window and given.window.resolve(strict=True))
    print(made)


if __name__ == "__main__":
    main()
