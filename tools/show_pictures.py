"""Writes pictures into a build's log, small, so that whoever reads the log can see them.

    python tools/show_pictures.py show FOLDER             in the build
    python tools/show_pictures.py read LOG FOLDER         takes them out of a log again
"""

import base64
import io
import re
import sys
from pathlib import Path

LINE = 4000


def show(folder: Path, wide: int = 1000) -> None:
    from PIL import Image

    for path in sorted(folder.rglob("*.png")):
        image = Image.open(path).convert("RGB")
        if image.width > wide:
            image = image.resize((wide, image.height * wide // image.width), Image.Resampling.LANCZOS)
        packed = io.BytesIO()
        image.save(packed, "WEBP", quality=60, method=6)
        text = base64.b64encode(packed.getvalue()).decode()
        name = path.relative_to(folder).with_suffix(".webp").as_posix().replace("/", "_").replace(" ", "-")
        for at in range(0, len(text), LINE):
            print(f"PICTURE {name} {text[at:at + LINE]}")


def read(log: Path, folder: Path) -> None:
    pieces: dict[str, list[str]] = {}
    for name, text in re.findall(r"PICTURE (\S+\.webp) ([A-Za-z0-9+/=]+)", log.read_text("utf-8", "replace")):
        pieces.setdefault(name, []).append(text)
    folder.mkdir(parents=True, exist_ok=True)
    for name, parts in pieces.items():
        (folder / Path(name).name).write_bytes(base64.b64decode("".join(parts)))
        print(folder / name)


if __name__ == "__main__":
    show(Path(sys.argv[2])) if sys.argv[1] == "show" else read(Path(sys.argv[2]), Path(sys.argv[3]))
