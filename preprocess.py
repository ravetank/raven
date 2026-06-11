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
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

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
    from surya.recognition import batch_recognition
    from surya.detection import batch_detection

    img = Image.open(io.BytesIO(image_bytes)).convert("RGB")

    # detect text regions
    det_results = batch_detection([img], det)
    # recognise text
    rec_results = batch_recognition([img], [["en"]], rec, det_results)

    lines = []
    for result in rec_results:
        for line in result.text_lines:
            if line.text.strip():
                lines.append(line.text.strip())
    return "\n".join(lines)


def _ocr_pil_image(img, det, rec) -> str:
    """Run surya OCR on a PIL Image, return text string."""
    from surya.recognition import batch_recognition
    from surya.detection import batch_detection

    img = img.convert("RGB")
    det_results = batch_detection([img], det)
    rec_results = batch_recognition([img], [["en"]], rec, det_results)

    lines = []
    for result in rec_results:
        for line in result.text_lines:
            if line.text.strip():
                lines.append(line.text.strip())
    return "\n".join(lines)


# ── PDF processing ─────────────────────────────────────────────────────────────

def process_pdf(pdf_path: Path, out_dir: Path, det, rec) -> Path | None:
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
            mat = fitz.Matrix(PDF_RENDER_DPI / 72, PDF_RENDER_DPI / 72)
            pix = page.get_pixmap(matrix=mat)
            img_bytes = pix.tobytes("png")

            ocr_text = _ocr_image_bytes(img_bytes, det, rec)
            if ocr_text.strip():
                all_text.append(f"--- Page {page_num + 1} (OCR) ---\n{ocr_text}")
            ocr_pages += 1

    doc.close()

    if not all_text:
        print(f"    ✗ No text extracted")
        return None

    combined = "\n\n".join(all_text)
    out_path = out_dir / f"{_slugify(pdf_path.stem)}.txt"
    out_path.write_text(combined, encoding="utf-8")
    print(f"    ✓ {text_pages} text pages + {ocr_pages} OCR pages → {out_path.name}")
    return out_path


# ── PNG processing ─────────────────────────────────────────────────────────────

def process_png(png_path: Path, out_dir: Path, det, rec) -> Path | None:
    """
    OCR a PNG image and save extracted text.
    Returns path to the output .txt file.
    """
    from PIL import Image

    print(f"  Processing PNG: {png_path.name}")
    img = Image.open(str(png_path))
    text = _ocr_pil_image(img, det, rec)

    if not text.strip():
        print(f"    ✗ No text extracted")
        return None

    out_path = out_dir / f"{_slugify(png_path.stem)}.txt"
    out_path.write_text(text, encoding="utf-8")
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
    files = []
    if not args.png_only:
        files += sorted(input_dir.rglob("*.pdf"))
        files += sorted(input_dir.rglob("*.PDF"))
    if not args.pdf_only:
        files += sorted(input_dir.rglob("*.png"))
        files += sorted(input_dir.rglob("*.PNG"))

    if not files:
        print(f"No PDF or PNG files found in {input_dir}")
        sys.exit(1)

    print(f"Found {len(files)} files to process")
    print(f"Output → {out_dir}\n")

    # load surya once for all files
    det, rec = _get_surya_predictor()

    processed = 0
    skipped   = 0

    for f in files:
        suffix = f.suffix.lower()
        if suffix == ".pdf":
            result = process_pdf(f, out_dir, det, rec)
        elif suffix == ".png":
            result = process_png(f, out_dir, det, rec)
        else:
            continue

        if result:
            processed += 1
        else:
            skipped += 1

    print(f"\n{'─'*60}")
    print(f"Done. Processed: {processed}  Skipped (no text): {skipped}")
    print(f"\nNext step:")
    print(f"  uv run python -m app.ingest --corpus {out_dir.name}")


if __name__ == "__main__":
    main()