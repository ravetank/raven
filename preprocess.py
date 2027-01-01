"""
preprocess.py
Turns PDFs and pictures of pages into text that the ingest pipeline reads,
with their headings, tables and page numbers.

Usage:
    uv run python preprocess.py --input /path/to/pdfs --out data/raw/corpus_name
    uv run python preprocess.py --input /path/to/pictures --out data/raw/corpus_name
    uv run python preprocess.py --input /path/to/mixed --out data/raw/corpus_name

Text that is in a PDF is taken as it is. Pages that are only a picture are read
from the picture. app/reading.py does the reading, and the settings that start
with SCAN_ in settings.toml choose who reads the scans.
"""

import argparse
import json
import os
import re
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from app import reading
from app.collecting import folder_for, next_step, save_document, write_whole
from app.errors import ProofcrowError
from config import settings


def _slugify(name: str) -> str:
    name = re.sub(r"[^\w\-]", "_", name)
    return re.sub(r"_+", "_", name).strip("_")


def _file_names(files: list[Path], root: Path) -> dict[Path, str]:
    """
    The name of each file's text, without its ending. Files that would share a
    name, such as one manual.pdf in two folders, get their folder and type in it.
    """
    short = {file: _slugify(file.stem) for file in files}
    often = [name.lower() for name in short.values()]
    return {
        file: name if often.count(name.lower()) == 1 else _slugify(str(file.relative_to(root)))
        for file, name in short.items()
    }


def _listed(pages: list[int]) -> str:
    """Page numbers as people write them: 1 to 4, 7."""
    runs: list[list[int]] = []
    for page in sorted(set(pages)):
        if runs and page == runs[-1][-1] + 1:
            runs[-1].append(page)
        else:
            runs.append([page])
    return ", ".join(f"{run[0]} to {run[-1]}" if len(run) > 2 else ", ".join(map(str, run)) for run in runs)


def process_file(path: Path, out_path: Path) -> Path | None:
    """
    Read one PDF or picture. Saves the text, and beside it where everything
    stands on its page. Returns the path of the text, or None without any.
    """
    print(f"  Reading {path.name}")
    found = reading.read_file(path)
    if found.failed:
        print(f"    ! Page {_listed(found.failed)} can't be read, so what is on it is missing")
    text = reading.as_markdown(found)
    if not text.strip():
        print("    ✗ No text found")
        return None

    write_whole(out_path.with_name(f"{out_path.stem}.pages.json"), json.dumps(reading.as_notes(found), ensure_ascii=False))
    _keep_original(path, out_path)
    is_pdf = path.suffix.lower() == ".pdf"
    save_document(
        out_path, text, title=path.stem, source_type="pdf" if is_pdf else "picture", original=path.name,
        pages=found.pages if is_pdf or found.pages > 1 else None,
        doubtful=sorted({doubt.page for doubt in found.doubts}) or None, unread_pages=found.failed or None,
    )
    scanned = f", {len(found.scanned)} with text read from a picture" if found.scanned else ""
    print(f"    ✓ {found.pages} page{'s' if found.pages != 1 else ''}{scanned} → {out_path.name}")
    if found.doubts:
        print(f"    ! Page {_listed([doubt.page for doubt in found.doubts])}: a scan was hard to read, "
              "so check any number you rely on")
    return out_path


def process_written(path: Path, out_path: Path) -> Path | None:
    """Take the text out of a Word, PowerPoint or Excel file, or a saved web page. Returns its path, or None without any."""
    print(f"  Reading {path.name}")
    title, text, pages = reading.written_in(path)
    if not text.strip():
        return None
    save_document(out_path, text, title=title, source_type=path.suffix.lower()[1:], slides=pages or None)
    return out_path


def _keep_original(path: Path, out_path: Path) -> None:
    """
    Keep the PDF or picture beside its text, so that an answer can open the
    page. On the same disk that takes no room, because both names are one file.
    """
    kept = out_path.with_name(f"{out_path.stem}.original{path.suffix.lower()}")
    if kept.exists() and kept.samefile(path):
        return
    unfinished = kept.with_name(f"{kept.name}.part")
    unfinished.unlink(missing_ok=True)
    try:
        os.link(path, unfinished)
    except OSError:  # another disk, or one that can't do this
        shutil.copy2(path, unfinished)
    unfinished.replace(kept)


def main():
    parser = argparse.ArgumentParser(description="Turn PDFs and pictures of pages into text")
    parser.add_argument("--input", "-i", required=True, help="Folder with PDFs and pictures")
    parser.add_argument("--out", "-o", required=True, help="Name of the folder in Proofcrow's data for the text, or the path of another one")
    parser.add_argument("--pdf-only", action="store_true", help="Only read PDF files")
    parser.add_argument("--png-only", action="store_true", help="Only read pictures, of any type")
    parser.add_argument(
        "--dpi", type=int, default=settings.SCAN_DPI, choices=range(72, 601), metavar="72-600",
        help=f"How sharp scanned pages are drawn before reading (default: {settings.SCAN_DPI})",
    )
    args = parser.parse_args()
    settings.SCAN_DPI = args.dpi

    input_dir = Path(args.input)
    out_dir   = folder_for(args.out, "")

    if not input_dir.exists():
        print(f"ERROR: Input directory not found: {input_dir}")
        sys.exit(1)

    wanted = {".pdf"} if args.pdf_only else reading.PICTURES if args.png_only else reading.READABLE
    files = sorted(file for file in input_dir.rglob("*") if file.suffix.lower() in wanted and file.is_file())
    if not files:
        print(f"No PDFs or pictures found in {input_dir}")
        sys.exit(1)

    out_dir.mkdir(parents=True, exist_ok=True)
    print(f"Found {len(files)} files to read")
    print(f"Output → {out_dir}\n")
    print("Loading the models that read pages. The first time, they are downloaded ...")
    try:
        reading.get_ready()
    except ProofcrowError as error:
        print(f"ERROR: {error}")
        sys.exit(1)
    reader = reading.scan_reader()
    print(f"Scans are read by {reader.name if reader else 'the small reader that runs anywhere'}\n")

    processed = 0
    skipped   = 0
    failed    = []

    for file, name in _file_names(files, input_dir).items():
        try:
            result = process_file(file, out_dir / f"{name}.txt")
        except Exception as error:  # one damaged file must not stop the rest
            print(f"    ✗ {file.name} can't be read. {error}")
            failed.append(file)
            continue
        if result:
            processed += 1
        else:
            skipped += 1

    print(f"\n{'─'*60}")
    print(f"Done. Read: {processed}  Without text: {skipped}")
    if failed:
        print(f"Couldn't be read: {', '.join(str(f.relative_to(input_dir)) for f in failed)}")
    print(next_step(out_dir))


if __name__ == "__main__":
    main()
