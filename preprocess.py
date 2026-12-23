"""
preprocess.py
OCR pre-processor for image-heavy PDFs and PNG screenshots.
Extracts text from PDFs (including scanned/image pages) and PNG files,
outputs clean .txt files ready for the normal ingest pipeline.

Usage:
    uv run python preprocess.py --input /path/to/pdfs --out data/raw/corpus_name
    uv run python preprocess.py --input /path/to/pngs --out data/raw/corpus_name
    uv run python preprocess.py --input /path/to/mixed --out data/raw/corpus_name

The script is smart about PDFs:
- Pages with a text layer → extract text directly (fast, no OCR needed)
- Pages that are images or have sparse text → run surya OCR
- Mixed PDFs → handle each page appropriately
"""

import argparse
import functools
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from app.collecting import save_document

# ── constants ──────────────────────────────────────────────────────────────────
# Minimum characters on a PDF page to consider it "has a text layer"
# Below this threshold we treat the page as an image and OCR it
TEXT_LAYER_MIN_CHARS = 50
# DPI for rasterizing PDF pages before OCR
PDF_RENDER_DPI = 200


# ── helpers ────────────────────────────────────────────────────────────────────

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


def _get_surya_predictor():
    """Lazy-load surya OCR predictor (downloads models on first use ~500MB)."""
    print("  [ocr] Loading surya OCR model ...")
    from surya.recognition import RecognitionPredictor
    from surya.detection import DetectionPredictor
    det = DetectionPredictor()
    rec = RecognitionPredictor()
    print("  [ocr] Surya ready")
    return det, rec


def _ocr_image_bytes(image_bytes: bytes, det, rec) -> str:
    """Run surya OCR on raw image bytes, return text string."""
    from PIL import Image
    import io

    img = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    results = rec([img], det_predictor=det)

    lines = []
    for result in results:
        for line in result.text_lines:
            if line.text.strip():
                lines.append(line.text.strip())
    return "\n".join(lines)


def _ocr_pil_image(img, det, rec) -> str:
    """Run surya OCR on a PIL Image, return text string."""
    img = img.convert("RGB")
    results = rec([img], det_predictor=det)

    lines = []
    for result in results:
        for line in result.text_lines:
            if line.text.strip():
                lines.append(line.text.strip())
    return "\n".join(lines)


# ── PDF processing ─────────────────────────────────────────────────────────────

def process_pdf(pdf_path: Path, out_path: Path, get_ocr, dpi: int = PDF_RENDER_DPI) -> Path | None:
    """
    Extract text from a PDF, using OCR for image-only pages.
    Returns path to the output .txt file.
    """
    import fitz  # pymupdf

    print(f"  Processing PDF: {pdf_path.name}")
    doc = fitz.open(str(pdf_path))
    all_text = []
    ocr_pages = 0
    text_pages = 0

    for page_num, page in enumerate(doc):
        # try text layer first
        text = page.get_text("text").strip()

        if len(text) >= TEXT_LAYER_MIN_CHARS:
            # good text layer — use it directly
            all_text.append(f"--- Page {page_num + 1} ---\n{text}")
            text_pages += 1
        else:
            # image page or sparse text — rasterize and OCR
            mat = fitz.Matrix(dpi / 72, dpi / 72)
            pix = page.get_pixmap(matrix=mat)
            img_bytes = pix.tobytes("png")

            ocr_text = _ocr_image_bytes(img_bytes, *get_ocr())
            if ocr_text.strip():
                all_text.append(f"--- Page {page_num + 1} (OCR) ---\n{ocr_text}")
            ocr_pages += 1

    pages = len(doc)
    doc.close()

    if not all_text:
        print("    ✗ No text extracted")
        return None

    combined = "\n\n".join(all_text)
    save_document(out_path, combined, title=pdf_path.stem, source_type="pdf", original=pdf_path.name, pages=pages)
    print(f"    ✓ {text_pages} text pages + {ocr_pages} OCR pages → {out_path.name}")
    return out_path


# ── PNG processing ─────────────────────────────────────────────────────────────

def process_png(png_path: Path, out_path: Path, get_ocr) -> Path | None:
    """
    OCR a PNG image and save extracted text.
    Returns path to the output .txt file.
    """
    from PIL import Image

    print(f"  Processing PNG: {png_path.name}")
    img = Image.open(str(png_path))
    text = _ocr_pil_image(img, *get_ocr())

    if not text.strip():
        print("    ✗ No text extracted")
        return None

    save_document(out_path, text, title=png_path.stem, source_type="picture", original=png_path.name)
    word_count = len(text.split())
    print(f"    ✓ {word_count} words → {out_path.name}")
    return out_path


# ── main ───────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="OCR pre-processor for PDFs and PNGs")
    parser.add_argument(
        "--input", "-i",
        required=True,
        help="Input directory containing PDFs and/or PNGs",
    )
    parser.add_argument(
        "--out", "-o",
        required=True,
        help="Output directory for extracted text files (e.g. data/raw/corpus_name)",
    )
    parser.add_argument(
        "--pdf-only",
        action="store_true",
        help="Only process PDF files",
    )
    parser.add_argument(
        "--png-only",
        action="store_true",
        help="Only process PNG files",
    )
    parser.add_argument(
        "--dpi",
        type=int,
        default=PDF_RENDER_DPI,
        choices=range(72, 601),
        metavar="72-600",
        help=f"DPI for PDF page rasterization (default: {PDF_RENDER_DPI})",
    )
    args = parser.parse_args()

    input_dir = Path(args.input)
    out_dir   = Path(args.out)

    if not input_dir.exists():
        print(f"ERROR: Input directory not found: {input_dir}")
        sys.exit(1)

    out_dir.mkdir(parents=True, exist_ok=True)

    # collect files
    wanted = {".pdf"} if args.pdf_only else {".png"} if args.png_only else {".pdf", ".png"}
    files = sorted(file for file in input_dir.rglob("*") if file.suffix.lower() in wanted and file.is_file())

    if not files:
        print(f"No PDF or PNG files found in {input_dir}")
        sys.exit(1)

    print(f"Found {len(files)} files to process")
    print(f"Output → {out_dir}\n")

    # Loaded once for all files, and only when a page needs it
    get_ocr = functools.cache(_get_surya_predictor)

    processed = 0
    skipped   = 0
    failed    = []

    for f, name in _file_names(files, input_dir).items():
        out_path = out_dir / f"{name}.txt"
        try:
            if f.suffix.lower() == ".pdf":
                result = process_pdf(f, out_path, get_ocr, args.dpi)
            else:
                result = process_png(f, out_path, get_ocr)
        except Exception as error:  # one damaged file must not stop the rest
            print(f"    ✗ {f.name} can't be read: {error}")
            failed.append(f)
            continue

        if result:
            processed += 1
        else:
            skipped += 1

    print(f"\n{'─'*60}")
    print(f"Done. Processed: {processed}  Skipped (no text): {skipped}")
    if failed:
        print(f"Couldn't be read: {', '.join(str(f.relative_to(input_dir)) for f in failed)}")
    print("\nNext step:")
    print(f"  uv run python -m app.ingest --corpus {out_dir.name}")


if __name__ == "__main__":
    main()