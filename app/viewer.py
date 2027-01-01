"""
app/viewer.py
Shows a source as it is: the page of a PDF or scan with the words marked, the
moment of a video among its spoken lines, or the text around a passage.
"""

import ctypes
import functools
import io
import json
import re
import unicodedata
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path

from app import ingest, library, reading
from app.errors import ProofcrowError
from config import settings

WIDEST = 2400        # dots across a page
SURE = .6            # of the words of a quote have to stand together on a page before they are marked
PROOF = ("\uE002", "\uE003")  # signs that no text uses
AROUND = 12_000      # letters of a text before and behind the words that matter
AT_ONCE = 60_000     # and at most in one go
PICTURES = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}
WORD = re.compile(r"[^\W_]+")
PAGE_MARK = re.compile(r"^--- Page (\d+) ---$", re.M)
Box = tuple[float, float, float, float]  # left, top, right, bottom, as parts of the page


@dataclass
class _Word:
    text: str
    box: Box


def look(folder: str, file: str, quote: str = "", page: int = 0, second: float | None = None, start: int = -1, end: int = -1) -> dict:
    """What to show of a document, and where in it the quote stands."""
    path = ingest.find_document(folder, file)
    about = {"title": library.shown_title(path, str(ingest._read_sidecar(path).get("title") or "")), "folder": folder, "file": file}
    original = ingest.original_of(path)
    if original and original.suffix.lower() in {".pdf", *PICTURES}:
        return about | _pages(path, original, quote, page)
    if (captions := ingest._captions(path)).exists():
        try:
            return about | _moments(json.loads(captions.read_text("utf-8")), quote, second)
        except (ValueError, TypeError, KeyError):  # then its text has to do
            pass
    return about | _text(path.read_text("utf-8", errors="replace"), quote, start, end)


# ── pages ──────────────────────────────────────────────────────────────────────

def _pages(path: Path, original: Path, quote: str, page: int) -> dict:
    text = path.read_text("utf-8", errors="replace")
    marks = list(PAGE_MARK.finditer(text))
    said = {int(mark[1]): text[mark.end():(marks[n + 1].start() if n + 1 < len(marks) else len(text))].strip() for n, mark in enumerate(marks)}
    with _opened(original) as pages:
        count = len(pages)
        page = min(max(page or _page_with(said, quote), 1), count)
        width, height = pages.size(page)
        found = _marked(quote, pages.words(page)) or _blocks(path, page, quote)
        if not found and quote and page < count and (behind := _marked(quote, pages.words(page + 1))):
            page, found = page + 1, behind  # the passage began on the page before
            width, height = pages.size(page)
    notes, here = _notes(path), said.get(page, "")
    return {"kind": "pages", "page": page, "pages": count, "ratio": round(width / height, 4), "boxes": found, "text": _with_marks(here, find_words(here, quote) if quote else None),
            "scanned": page in (notes.get("scanned") or []) or original.suffix.lower() in PICTURES,
            "doubts": [each for each in notes.get("doubts") or [] if each.get("page") == page]}


def _page_with(said: dict[int, str], quote: str) -> int:
    """The page that says the most of a quote."""
    wanted = set(_words(quote))
    return max(said, key=lambda number: (len(wanted & set(_words(said[number]))), -number), default=1) if wanted else 1


@functools.lru_cache(maxsize=4)
def _noted(path: Path, changed: int) -> dict:
    try:
        return json.loads(path.read_text("utf-8"))
    except ValueError:
        return {}


def _notes(path: Path) -> dict:
    """Where everything stands on its page, as it was noted while the document was read."""
    beside = path.with_name(f"{path.stem}.pages.json")
    return _noted(beside, beside.stat().st_mtime_ns) if beside.exists() else {}


def _blocks(path: Path, page: int, quote: str) -> list[Box]:
    """The paragraphs that hold a quote, for pages whose single words nobody knows the place of, such as scans."""
    wanted, document = set(_words(quote)), _notes(path).get("document") or {}
    size = ((document.get("pages") or {}).get(str(page)) or {}).get("size") or {}
    if not wanted or not size:
        return []
    found = []
    for item in (*(document.get("texts") or ()), *(document.get("tables") or ())):
        text = item.get("text") or " ".join(cell.get("text", "") for cell in (item.get("data") or {}).get("table_cells") or ())
        shared = len(wanted & set(_words(text)))
        for place in item.get("prov") or ():
            if place.get("page_no") == page and shared:
                found.append((shared / len(wanted), shared / (len(set(_words(text))) or 1), _part_of(place["bbox"], size)))
    if not found or (best := max(found))[0] < .3:
        return []
    return [box for share, own, box in found if share == best[0] or own >= .8 and share >= .15]


def _part_of(box: dict, size: dict) -> Box:
    top, bottom = box["t"], box["b"]
    if box.get("coord_origin") != "TOPLEFT":
        top, bottom = size["height"] - top, size["height"] - bottom
    return _within(box["l"] / size["width"], top / size["height"], box["r"] / size["width"], bottom / size["height"])


def _within(*sides: float) -> Box:
    left, top, right, bottom = (round(min(max(side, 0), 1), 4) for side in sides)
    return min(left, right), min(top, bottom), max(left, right), max(top, bottom)


def _words(text: str) -> list[str]:
    return WORD.findall(unicodedata.normalize("NFKC", text).casefold())


def _marked(quote: str, words: list[_Word]) -> list[Box]:
    """One box for each line that a quote takes up."""
    wanted, there = _words(quote), [word.text for word in words]
    if not wanted or not there:
        return []
    together = [block for block in SequenceMatcher(None, there, wanted, autojunk=False).get_matching_blocks() if block.size]
    best = (0, 0, 0)
    for n, first in enumerate(together):  # the stretch that says the most of it, without taking half a page with it
        fits = [block for block in together[n:] if block.a + block.size - first.a <= len(wanted) * 1.5 + 4]
        best = max(best, (sum(block.size for block in fits), -first.a, fits[-1].a + fits[-1].size if fits else 0))
    if best[0] < max(1, len(wanted) * SURE):
        return []
    lines: list[Box] = []
    for word in words[-best[1]:best[2]]:
        left, top, right, bottom = word.box
        if lines and left >= lines[-1][0] and abs((top + bottom) / 2 - (lines[-1][1] + lines[-1][3]) / 2) < max(bottom - top, lines[-1][3] - lines[-1][1]) / 2:
            lines[-1] = (lines[-1][0], min(top, lines[-1][1]), max(right, lines[-1][2]), max(bottom, lines[-1][3]))
        else:
            lines.append(word.box)
    return lines


class _Pictures:
    """The pages of a picture, or of several in one file."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def __enter__(self) -> "_Pictures":
        from PIL import Image

        self._file = Image.open(self._path)
        return self

    def __exit__(self, *_) -> None:
        self._file.close()

    def __len__(self) -> int:
        return getattr(self._file, "n_frames", 1)

    def size(self, number: int) -> tuple[float, float]:
        self._file.seek(number - 1)
        return self._file.size

    def words(self, number: int) -> list[_Word]:
        return []

    def draw(self, number: int, width: int):
        self._file.seek(number - 1)
        page = self._file.convert("RGB")
        return page.resize((width, max(1, round(page.height * width / page.width)))) if width < page.width else page


class _Pdf:
    """The pages of a PDF. The library behind it can only do one thing at a time, and the readers use it too."""

    def __init__(self, path: Path) -> None:
        self._path, self._lock = path, reading._one_at_a_time()

    def __enter__(self) -> "_Pdf":
        import pypdfium2

        self._lock.acquire()
        try:
            self._file = pypdfium2.PdfDocument(self._path)
        except BaseException:
            self._lock.release()
            raise
        return self

    def __exit__(self, *_) -> None:
        self._file.close()
        self._lock.release()

    def __len__(self) -> int:
        return len(self._file)

    def size(self, number: int) -> tuple[float, float]:
        page = self._file[number - 1]
        try:
            return page.get_size()
        finally:
            page.close()

    def words(self, number: int) -> list[_Word]:
        import pypdfium2.raw as pdfium

        page = self._file[number - 1]
        text = page.get_textpage()
        try:
            letters, found = text.get_text_range(), []
            if len(letters) != text.count_chars():  # signs that take two places would move everything behind them
                letters = "".join(chr(pdfium.FPDFText_GetUnicode(text, n)) for n in range(text.count_chars()))
            across, down, grid = ctypes.c_int(), ctypes.c_int(), 100_000

            def spot(x: float, y: float) -> tuple[float, float]:  # with the page turned and cut as it is shown
                pdfium.FPDF_PageToDevice(page, 0, 0, grid, grid, 0, x, y, across, down)
                return across.value / grid, down.value / grid

            for word in WORD.finditer(letters):
                boxes = [text.get_charbox(n) for n in range(*word.span())]
                corners = [spot(x, y) for left, bottom, right, top in boxes for x, y in ((left, bottom), (right, top))]
                for part in _words(word[0]):
                    found.append(_Word(part, _within(min(x for x, _ in corners), min(y for _, y in corners), max(x for x, _ in corners), max(y for _, y in corners))))
            return found
        finally:
            text.close()
            page.close()

    def draw(self, number: int, width: int):
        page = self._file[number - 1]
        try:
            return page.render(scale=width / page.get_width()).to_pil().convert("RGB")
        finally:
            page.close()


def _opened(original: Path):
    try:
        return _Pdf(original) if original.suffix.lower() == ".pdf" else _Pictures(original)
    except ImportError as error:
        raise ProofcrowError("The parts of Proofcrow that show pages aren't installed.", 501, "no_pages") from error


@functools.lru_cache(maxsize=32)
def _drawn(original: Path, changed: int, page: int, width: int) -> bytes:
    with _opened(original) as pages:
        if not 1 <= page <= len(pages):
            raise ProofcrowError(f"This document has no page {page}.", 404, "no_page")
        picture = pages.draw(page, width)
    packed = io.BytesIO()
    picture.save(packed, "WEBP", quality=88, method=2)
    return packed.getvalue()


def picture(folder: str, file: str, page: int, width: int) -> bytes:
    """A page as it looks."""
    original = ingest.original_of(ingest.find_document(folder, file))
    if not original or original.suffix.lower() not in {".pdf", *PICTURES}:
        raise ProofcrowError("This document has no pages to show.", 404, "no_pages")
    return _drawn(original, original.stat().st_mtime_ns, page, min(max(width, 200), WIDEST))


# ── videos ─────────────────────────────────────────────────────────────────────

def _moments(captions: dict, quote: str, second: float | None) -> dict:
    """The spoken lines, and which of them hold the quote."""
    lines = [(float(at), " ".join(str(text).split())) for at, text in captions["lines"]]
    every = [(word, n) for n, (_, text) in enumerate(lines) for word in _words(text)]
    wanted, first, last = _words(quote), -1, -1
    if wanted:
        near = next((n for n, (_, line) in enumerate(every) if second is not None and lines[line][0] >= second - 1), 0)
        for begin in (near, 0):  # the same words can be said twice
            found = [block for block in SequenceMatcher(None, [word for word, _ in every[begin:begin + 4000]], wanted, autojunk=False).get_matching_blocks() if block.size >= min(3, len(wanted))]
            if found:
                first, last = every[begin + found[0].a][1], every[begin + found[-1].a + found[-1].size - 1][1]
                if last - first <= len(wanted) / 3 + 3:
                    break
                last = first
    if first < 0 and second is not None:
        first = last = max((n for n, (at, _) in enumerate(lines) if at <= second), default=0)
    url = str(captions.get("url") or "")
    video = re.search(r"(?:v=|youtu\.be/|/shorts/|/live/|/embed/)([\w-]{11})(?:\W|$)", url)
    return {"kind": "video", "url": url, "video": video[1] if video and not settings.OFFLINE else "", "lines": lines, "first": first, "last": last,
            "length": lines[-1][0] if lines else 0}


# ── texts ──────────────────────────────────────────────────────────────────────

def find_words(text: str, quote: str) -> tuple[int, int] | None:
    """Where the words of a quote stand in a text, whatever lies between them."""
    wanted = WORD.findall(quote)
    if not wanted:
        return None
    for some in (wanted, wanted[:12], wanted[-12:]):  # all of it, or at least how it begins or ends
        if found := re.search(r"[\W_]{0,40}?".join(map(re.escape, some)), text, re.I):
            return found.span()
    return None


def _text(text: str, quote: str, start: int, end: int) -> dict:
    """A stretch of a text, from one paragraph's start to another's end."""
    text = re.sub("[\uE000-\uE003]", "", text)
    text = re.sub(r"\A(\s*#[^\n]*\n)?(\s*<!--.*?-->)+", lambda notes: notes[1] or "", text, flags=re.S)  # what a collector noted for itself
    found = find_words(text, quote) if quote else None
    if start < 0 or end < 0:
        middle = found or (0, 0)
        start, end = middle[0] - AROUND, middle[1] + AROUND
    start, end = max(0, start), min(len(text), max(end, start), max(0, start) + AT_ONCE)
    if start:
        start = max(text.rfind("\n\n", 0, start) + 2, 0) if "\n\n" in text[:start] else 0
    if end < len(text):
        behind = text.find("\n\n", end)
        end = behind if 0 <= behind < end + AROUND else end
    shown = found if found and start <= found[0] and found[1] <= end else None
    return {"kind": "text", "text": _with_marks(text, shown, start, end), "start": start, "end": end, "all": len(text), "found": bool(shown)}


def _with_marks(text: str, found: tuple[int, int] | None, start: int = 0, end: int | None = None) -> str:
    """The text with the two hidden signs around a quote that the pages know."""
    if not found:
        return text[start:end]
    return text[start:found[0]] + PROOF[0] + text[slice(*found)] + PROOF[1] + text[found[1]:end]
