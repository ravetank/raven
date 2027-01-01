"""
benchmark/pages.py
Compares ways of reading PDFs and scans, on pages whose every word and number
is known because this file makes them. Nothing in them can have been seen by a
model before.

    uv run --with reportlab python -m benchmark.pages make FOLDER
    uv run python -m benchmark.pages read FOLDER --reader proofcrow
    uv run python -m benchmark.pages score FOLDER

Readers that Proofcrow doesn't come with run in an environment of their own, for
example `uv run --no-project --with pymupdf python -m benchmark.pages read ...`.
"""

import argparse
import difflib
import io
import json
import random
import re
import statistics
import sys
import time
import tomllib
from collections import Counter
from pathlib import Path

LOOKS = ("file", "scan", "poor-scan", "photo")  # text in the file, a good scan, a noisy one, and a phone photo


# ── making the pages ───────────────────────────────────────────────────────────

def _made_up(chance: random.Random) -> dict:
    """The words and numbers of one document: a manual with prose, lists and tables."""
    makers = ["Halden", "Brisk & Lowe", "Orrery", "Tamsin Vale", "Kestrel", "Nordlys"]
    things = ["pump", "mixer", "charger", "heater", "amplifier", "dryer", "compressor", "receiver"]
    parts = ["filter", "seal", "relay", "sensor", "belt", "valve", "fuse", "bearing", "hose", "knob", "switch", "probe"]
    maker, thing = chance.choice(makers), chance.choice(things)
    model = f"{chance.choice('ABDFGKLMRT')}{chance.choice('VXZKQ')}-{chance.randint(110, 980)}"

    def number(low: float, high: float, places: int = 0) -> str:
        value = chance.uniform(low, high)
        return f"{value:.{places}f}" if places else str(round(value))

    chapters = []
    for title in chance.sample(["Before you start", "Placing it", "Connecting power", "First run", "Cleaning", "Storage",
                                "Finding faults", "Winter use", "Moving it", "Noise and heat"], 5):
        part = chance.choice(parts)
        chapters.append((title, [
            f"Keep at least {number(5, 60)} cm free on every side of the {model}, and never cover the {part}.",
            f"The {part} may reach {number(41, 95)} °C, so wait {number(3, 45)} minutes before you touch it.",
            f"Replace the {part} after {number(200, 9000)} hours or {number(2, 9)} years, whichever comes first.",
            f"A reading above {number(1, 30, 2)} bar means that the {chance.choice(parts)} is blocked.",
        ], [f"Set the {chance.choice(parts)} to {number(1, 99, 1)}." for _ in range(3)]))
    facts = [["Property", "Value", "Unit", "Note"]] + [
        [name, number(low, high, places), unit, note] for name, low, high, places, unit, note in (
            ("Rated voltage", 100, 240, 0, "V", "single phase"), ("Power draw", 40, 2400, 0, "W", "at full load"),
            ("Standby draw", 0.1, 3, 2, "W", ""), ("Weight", 2, 60, 1, "kg", "without cable"),
            ("Flow", 1, 30, 1, "l/min", "at 20 °C"), ("Sound level", 28, 80, 0, "dB", "1 m away"),
            ("Cable length", 1, 10, 1, "m", ""), ("Working range", 5, 45, 0, "°C", "no frost"),
        )]
    prices = [["Part", "Number", "Fits", "Price", "In stock"]] + [
        [name, f"{chance.randint(10, 99)}-{chance.randint(1000, 9999)}-{chance.choice('ABCDEH')}",
         f"{model} from {chance.randint(2015, 2026)}", number(2, 900, 2), str(chance.randint(0, 480))]
        for name in chance.sample(parts, 10)]
    codes = [["Code", "Meaning", "What to do"]] + [
        [f"E{chance.randint(10, 99)}", f"The {chance.choice(parts)} gives no signal",
         f"Check connector {chance.choice('JPX')}{chance.randint(1, 40)}, then measure {number(1, 48, 1)} V"]
        for _ in range(7)]
    return {
        "title": f"{maker} {model} {thing}: owner's manual", "chapters": chapters,
        "tables": [("Technical data", facts, True), ("Spare parts", prices, False), ("Fault codes", codes, True)],
        "margin": f"{maker} {model}, issue {chance.randint(2, 9)}",
    }


def _draw(content: dict, path: Path, columns: int) -> None:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import BaseDocTemplate, Frame, PageTemplate, Paragraph, Spacer, Table, TableStyle

    look = getSampleStyleSheet()
    wide, high = A4
    edge, gap = 48, 18
    width = (wide - 2 * edge - gap * (columns - 1)) / columns

    def margins(canvas, _document) -> None:
        canvas.setFont("Helvetica", 8)
        canvas.drawString(edge, high - 30, content["margin"])
        canvas.drawRightString(wide - edge, 24, f"Page {canvas.getPageNumber()}")

    frames = [Frame(edge + n * (width + gap), 44, width, high - 92, 0, 0, 0, 0) for n in range(columns)]
    document = BaseDocTemplate(str(path), pagesize=A4, title=content["title"], invariant=1)
    document.addPageTemplates(PageTemplate(frames=frames, onPage=margins))
    flow = [Paragraph(content["title"].replace("&", "&amp;"), look["Title"])]
    for title, sentences, steps in content["chapters"]:
        flow += [Paragraph(title, look["Heading2"]), Paragraph(" ".join(sentences), look["BodyText"])]
        flow += [Paragraph(f"{n}. {step}", look["BodyText"]) for n, step in enumerate(steps, 1)]
    for title, rows, ruled in content["tables"]:
        cells = [[Paragraph(cell, look["BodyText"]) for cell in row] for row in rows]
        style = [("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, 0), 0.7, colors.black)]
        if ruled:
            style.append(("GRID", (0, 0), (-1, -1), 0.4, colors.grey))
        flow += [Paragraph(title, look["Heading2"]), Table(cells, style=TableStyle(style), repeatRows=1), Spacer(1, 8)]
    document.build(flow)


def _photo(picture, chance: random.Random):
    """A page held in front of a phone: seen at an angle, a little curved, with a shadow across it."""
    import numpy as np
    from PIL import Image

    wide, high = picture.size
    lean = [chance.uniform(0.01, 0.035) for _ in range(8)]
    corners = [(-lean[0] * wide, -lean[1] * high), (-lean[2] * wide, (1 + lean[3]) * high),
               ((1 + lean[4]) * wide, (1 + lean[5]) * high), ((1 + lean[6]) * wide, -lean[7] * high)]
    picture = picture.transform((wide, high), Image.Transform.QUAD, [n for corner in corners for n in corner],
                                Image.Resampling.BICUBIC, fillcolor=90)
    grey = np.asarray(picture, dtype=np.float32)
    down, across = np.mgrid[0:high, 0:wide]
    bend = (4 * np.sin(across / wide * np.pi * chance.uniform(0.8, 1.4))).astype(int)
    grey = grey[(down + bend).clip(0, high - 1), across]
    edge = (across / wide + down / high * chance.uniform(-0.6, 0.6) - chance.uniform(0.3, 0.6)) * 9
    return Image.fromarray((grey * (0.52 + 0.4 / (1 + np.exp(edge)))).clip(0, 255).astype("uint8"))


def _scan(pdf: Path, path: Path, look: str, chance: random.Random) -> None:
    """Print the pages and scan them again, so to speak: pictures of the pages, with no text behind them."""
    import numpy as np
    import pypdfium2
    from PIL import Image, ImageFilter

    dots, blur, noise, quality = {"scan": (200, 0, 0, 0), "poor-scan": (130, 0.6, 9, 45), "photo": (110, 0.7, 6, 35)}[look]
    pictures = []
    document = pypdfium2.PdfDocument(pdf)
    for page in document:
        picture = page.render(scale=dots / 72).to_pil().convert("L")
        if look == "photo":
            picture = _photo(picture, chance)
        elif look == "poor-scan":
            picture = picture.rotate(chance.uniform(-1.2, 1.2), Image.Resampling.BICUBIC, fillcolor=255)
        if noise:
            grey = np.asarray(picture.filter(ImageFilter.GaussianBlur(blur)), dtype=np.float32) * 0.82 + 24
            grey += np.random.default_rng(chance.randrange(10**6)).normal(0, noise, grey.shape)
            data = io.BytesIO()
            Image.fromarray(grey.clip(0, 255).astype("uint8")).save(data, "JPEG", quality=quality)
            picture = Image.open(data)
        pictures.append(picture.convert("RGB"))
    document.close()
    pictures[0].save(path, save_all=True, append_images=pictures[1:], resolution=dots)


def make(folder: Path, count: int) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for number in range(1, count + 1):
        chance = random.Random(f"raven pages {number}")
        content = _made_up(chance)
        name = f"manual-{number}"
        _draw(content, folder / f"{name}.file.pdf", columns=2 if number % 3 == 0 else 1)
        for look in LOOKS[1:]:
            _scan(folder / f"{name}.file.pdf", folder / f"{name}.{look}.pdf", look, chance)
        (folder / f"{name}.json").write_text(json.dumps(content, ensure_ascii=False, indent=1), encoding="utf-8")


# ── readers ────────────────────────────────────────────────────────────────────

def _proofcrow(scan_reader: str, model: str = "", server: str = ""):
    from app import reading
    from config import settings

    settings.SCAN_READER, settings.SCAN_SERVER_URL = scan_reader, server
    settings.SCAN_MODEL = model or settings.SCAN_MODEL

    def read(path: Path) -> tuple[str, dict]:
        found = reading.read_file(path)
        return reading.as_markdown(found), {
            "scanned": found.scanned, "doubts": [vars(doubt) for doubt in found.doubts],
        }
    return read


def _pymupdf(_model: str, _server: str):
    import fitz

    return lambda path: ("\n\n".join(page.get_text("text") for page in fitz.open(path)), {})


def _pdfium(_model: str, _server: str):
    import pypdfium2

    return lambda path: ("\n\n".join(p.get_textpage().get_text_bounded() for p in pypdfium2.PdfDocument(path)), {})


def _surya(_model: str, _server: str):
    """What Proofcrow used before, as preprocess.py called it."""
    import pypdfium2
    from surya.detection import DetectionPredictor
    from surya.recognition import RecognitionPredictor

    finder, reader = DetectionPredictor(), RecognitionPredictor()

    def read(path: Path) -> tuple[str, dict]:
        pages = [page.render(scale=200 / 72).to_pil().convert("RGB") for page in pypdfium2.PdfDocument(path)]
        return "\n\n".join(
            "\n".join(line.text for line in page.text_lines) for page in reader(pages, det_predictor=finder)
        ), {}
    return read


def _granite(model: str, _server: str):
    """Granite Docling 2, which reads a whole page in one go."""
    import pypdfium2
    import torch
    from docling_core.types.doc import DoclingDocument  # noqa: F401  (its page format is needed below)
    from transformers import AutoModelForImageTextToText, AutoProcessor

    name = model or "ibm-granite/granite-docling-v2-500m"
    processor, reader = AutoProcessor.from_pretrained(name), AutoModelForImageTextToText.from_pretrained(name).eval()

    def read(path: Path) -> tuple[str, dict]:
        texts = []
        for page in pypdfium2.PdfDocument(path):
            image = page.render(scale=144 / 72).to_pil().convert("RGB")
            asked = [{"role": "user", "content": [
                {"type": "image", "image": image}, {"type": "text", "text": "<doclang>"}]}]
            inputs = processor.apply_chat_template(
                asked, add_generation_prompt=True, tokenize=True, return_dict=True, return_tensors="pt")
            with torch.inference_mode():
                made = reader.generate(**inputs, max_new_tokens=6000, do_sample=False)
            text = processor.decode(made[0, inputs["input_ids"].shape[1]:], skip_special_tokens=False)
            text = re.sub(r"<nl/?>", "\n", text)
            text = re.sub(r"<(?:fcel|ched|rhed|ecel|lcel|ucel|xcel|srow)/?>", " | ", text)
            texts.append(re.sub(r"<[^>]*>", " ", text))
        return "\n\n".join(texts), {}
    return read


READERS = {
    "proofcrow": lambda model, server: _proofcrow("paddleocr-vl", model, server),
    "proofcrow-built-in": lambda model, server: _proofcrow("built-in"),
    "pymupdf": _pymupdf, "pdfium": _pdfium, "surya": _surya, "granite": _granite,
}


def read_all(folder: Path, reader: str, label: str, looks: list[str], model: str, server: str, only: int) -> None:
    out = folder / "read" / label
    out.mkdir(parents=True, exist_ok=True)
    read = READERS[reader](model, server)
    for path in sorted(folder.glob("manual-*.pdf")):
        name, look, _ = path.name.split(".")
        if look not in looks or int(name.rsplit("-", 1)[1]) > only:
            continue
        started = time.monotonic()
        text, notes = read(path)
        notes["seconds"] = round(time.monotonic() - started, 1)
        (out / f"{name}.{look}.md").write_text(text, encoding="utf-8")
        (out / f"{name}.{look}.json").write_text(json.dumps(notes, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"  {label} {name} {look}: {notes['seconds']} s, {len(text)} characters", flush=True)


# ── scoring ────────────────────────────────────────────────────────────────────

NUMBER = re.compile(r"\d+(?:[.,]\d+)*")


def _plain(text: str) -> str:
    text = text.replace("’", "'").replace("º", "°").replace("℃", "°C")
    return " ".join(re.sub(r"[|*#\\`]|\$|-{3,}", " ", text).split())


def _packed(text: str) -> str:
    """Without spaces and marks, which readers place in different ways."""
    return re.sub(r"[^\w.,°%/&-]", "", _plain(text)).lower()


def score(content: dict, text: str) -> dict[str, float]:
    """How much of a page came through, from 0 to 100, and how many numbers were made up."""
    sentences = [s for _, prose, steps in content["chapters"] for s in (*prose, *steps)]
    headings = [title for title, *_ in content["chapters"]] + [title for title, *_ in content["tables"]]
    rows = [row for _, table, _ in content["tables"] for row in table[1:]]
    everything = _packed(text)
    lines = [_packed(line) for line in text.splitlines()]

    exact = sum(_packed(sentence) in everything for sentence in sentences)
    kept = 0
    for row in rows:  # every cell of the row, in order, on one line
        cells = [_packed(cell) for cell in row if cell]
        kept += any(re.search(".*?".join(map(re.escape, cells)), line) for line in lines)
    marked = {_packed(line) for line in text.splitlines() if line.startswith("#")}

    truth = " ".join([content["title"], content["margin"], *headings, *sentences, *(" ".join(r) for r in rows)])
    real, found = NUMBER.findall(_plain(truth)), NUMBER.findall(_plain(re.sub(r"^--- Page \d+ ---$", "", text, flags=re.M)))
    small = {str(n) for n in range(0, 12)}  # page and step numbers
    right = sum((Counter(real) & Counter(found)).values())
    made_up = [n for n in found if n not in set(real) | small]
    words = difflib.SequenceMatcher(None, sorted(_plain(truth).split()), sorted(_plain(text).split()), autojunk=False)
    return {
        "sentences": 100 * exact / len(sentences), "numbers": 100 * right / len(real),
        "table rows": 100 * kept / len(rows), "headings": 100 * sum(_packed(h) in marked for h in headings) / len(headings),
        "words": 100 * sum(b.size for b in words.get_matching_blocks()) / len(_plain(truth).split()),
        "made-up numbers": len(made_up),
    }


def show_scores(folder: Path) -> dict:
    table = {}
    for out in sorted((folder / "read").iterdir()):
        for look in LOOKS:
            scores = []
            for path in sorted(out.glob(f"*.{look}.md")):
                content = json.loads((folder / f"{path.name.split('.')[0]}.json").read_text("utf-8"))
                notes = json.loads(path.with_suffix(".json").read_text("utf-8"))
                scores.append(score(content, path.read_text("utf-8")) | {"seconds": notes["seconds"]})
            if scores:
                table[f"{out.name}, {look}"] = {k: round(statistics.mean(s[k] for s in scores), 1) for k in scores[0]}
                table[f"{out.name}, {look}"]["documents"] = len(scores)
    names = list(next(iter(table.values())))
    print(f"{'':38}" + "".join(f"{name:>17}" for name in names))
    for label, row in table.items():
        print(f"{label:38}" + "".join(f"{row[name]:>17}" for name in names))
    return table


def below(table: dict, floors: dict) -> list[str]:
    """What is worse than it may be. The file gives the floors for each look, and the most numbers made up."""
    failures = []
    for label, row in table.items():
        for name, floor in floors.get(label.rsplit(", ", 1)[1], {}).items():
            if (row[name] > floor) if name == "made-up numbers" else (row[name] < floor):
                failures.append(f"  {label}: {name} {row[name]}, and it may not go past {floor}")
    return failures


def read_one_line() -> bool:
    """
    Read one line with PaddleOCR-VL inside Proofcrow. That is all a computer without
    a graphics card does in reasonable time, and it shows that the model loads.
    """
    from app import reading  # first, because it tells the libraries whether Proofcrow is offline
    from config import settings

    from PIL import Image, ImageDraw, ImageFont

    text = "Replace the hose after 7004 hours."
    picture = Image.new("RGB", (620, 60), "white")
    ImageDraw.Draw(picture).text((12, 12), text, "black", ImageFont.load_default(30))
    reader = reading.PaddleHere()
    if not settings.OFFLINE:
        from huggingface_hub import HfApi

        print(f"{reader.name}, version {settings.SCAN_MODEL_REVISION}. The newest is {HfApi().model_info(reader.name).sha}")
    read = reader.read([(picture, reading.TEXT, 40)])[0].strip()
    print(f"drawn: {text}\nread:  {read}")
    return read == text


def main() -> None:
    parser = argparse.ArgumentParser(description="Compare ways of reading PDFs and scans")
    commands = parser.add_subparsers(dest="command", required=True)
    command = commands.add_parser("make")
    command.add_argument("folder", type=Path)
    command.add_argument("--count", type=int, default=6)
    command = commands.add_parser("read")
    command.add_argument("folder", type=Path)
    command.add_argument("--reader", choices=READERS, required=True)
    command.add_argument("--label", default="")
    command.add_argument("--model", default="")
    command.add_argument("--server", default="")
    command.add_argument("--looks", nargs="+", choices=LOOKS, default=LOOKS)
    command.add_argument("--only", type=int, default=1000, help="the first so many documents")
    command = commands.add_parser("score")
    command.add_argument("folder", type=Path)
    command.add_argument("--floors", type=Path, help="a file with the lowest scores that are good enough")
    commands.add_parser("one-line")
    args = parser.parse_args()
    if args.command == "one-line":
        sys.exit(not read_one_line())
    elif args.command == "make":
        make(args.folder, args.count)
    elif args.command == "read":
        read_all(args.folder, args.reader, args.label or args.reader, args.looks, args.model, args.server, args.only)
    else:
        table = show_scores(args.folder)
        if args.floors and (failures := below(table, tomllib.loads(args.floors.read_text("utf-8")))):
            sys.exit("\n".join(["", "Too little came through:", *failures]))


if __name__ == "__main__":
    main()
