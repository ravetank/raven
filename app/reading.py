"""
app/reading.py
Reads PDFs and pictures of pages into text that keeps its headings, tables
and page numbers.

Docling finds the parts of each page and takes the text that is in the file.
Parts that are only a picture, as on a scanned page, are read from the
picture. That happens twice: first by a small reader that runs on any
computer, then by PaddleOCR-VL where there is a graphics card or a server for
it. The first reading catches the second when it makes something up, which
language models sometimes do, and numbers they disagree on are noted.
"""

import base64
import contextlib
import functools
import io
import re
import zipfile
from collections import Counter
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

import httpx

from app import cards, offline
from app.errors import ProofcrowError
from config import settings

if TYPE_CHECKING:
    from docling.datamodel.document import ConversionResult
    from docling_core.types.doc import DoclingDocument
    from PIL.Image import Image
    from pypdfium2 import PdfDocument

PICTURES = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}
READABLE = {".pdf", *PICTURES}
WRITTEN = {".docx", ".pptx", ".xlsx", ".html", ".htm"}  # these hold their text as text, so no model has to look at them

TEXT, TABLE, FORMULA = "OCR:", "Table Recognition:", "Formula Recognition:"  # what PaddleOCR-VL can be asked
NUMBER = re.compile(r"\d+(?:[.,:/]\d+)*")
LIST_MARK = re.compile(r"^(?:\(?(?:\d{1,3}|[a-zA-Z])[.)]|[-–•*·])\s+")  # in front of an item in a list
# All the words there are when a line only gives the page number
PAGE_WORDS = {"", "p", "of", "page", "page of", "pagina", "pagina van", "pagina di", "página", "página de",
              "page sur", "seite", "seite von"}
MARGIN = 4  # points left around a part when it is cut from its page
AT_ONCE = 8  # parts read together


@dataclass
class Doubt:
    """A part of a page that the two readers read differently."""
    page: int
    kept: str
    other: str


@dataclass
class Reading:
    """What was read from one file."""
    document: "DoclingDocument"
    pages: int
    scanned: list[int] = field(default_factory=list)  # pages with parts that were read from a picture
    failed: list[int] = field(default_factory=list)  # pages that couldn't be read at all
    doubts: list[Doubt] = field(default_factory=list)


class ScanReader(Protocol):
    """Reads parts cut from scanned pages. Every part comes with what to do and the most words it can hold."""
    name: str

    def read(self, parts: list[tuple["Image", str, int]]) -> list[str]: ...


# ── reading a file ─────────────────────────────────────────────────────────────

def read_file(path: Path) -> Reading:
    """Everything in a PDF or a picture. Raises ProofcrowError when the file can't be opened."""
    from docling.datamodel.base_models import ConversionStatus
    from docling.exceptions import ConversionError

    if path.suffix.lower() == ".pdf":
        with _one_at_a_time():
            _open_pdf(path).close()  # says what is wrong in plainer words than Docling
    try:
        result = _converter().convert(path)
    except ConversionError as error:
        raise ProofcrowError(f"{path.name} can't be opened: {error}", 422, "unreadable_file") from error
    if result.status not in (ConversionStatus.SUCCESS, ConversionStatus.PARTIAL_SUCCESS):
        raise ProofcrowError(f"{path.name} can't be read", 422, "unreadable_file")

    read = {page.page_no for page in result.pages if page.parsed_page is not None}
    reading = Reading(result.document, len(result.document.pages) or len(result.pages))
    reading.failed = sorted(set(range(1, reading.pages + 1)) - read)
    _add_what_was_left_out(result)
    scanned = list(_scanned_parts(result))
    reading.scanned = sorted({part.prov[0].page_no for part in scanned})
    reader = scan_reader()
    if scanned and reader:
        reading.doubts = _read_again(path, result.document, scanned, reader)
    return reading


def written_in(path: Path) -> tuple[str, str, int]:
    """The text of a Word, PowerPoint or Excel file or a saved web page, with its title and its slides or sheets."""
    if path.suffix.lower() in (".html", ".htm"):
        from bs4 import BeautifulSoup

        from app import collecting

        soup = BeautifulSoup(collecting.read_text(path), "html.parser")
        return collecting.page_title(soup, path.stem), collecting.page_text(soup), 0

    from docling.datamodel.base_models import InputFormat
    from docling.document_converter import DocumentConverter
    from docling.exceptions import ConversionError

    try:
        document = DocumentConverter(allowed_formats=[InputFormat.DOCX, InputFormat.PPTX, InputFormat.XLSX]).convert(path).document
    except (ConversionError, ValueError, KeyError, OSError, zipfile.BadZipFile) as error:
        with contextlib.suppress(OSError):
            if path.read_bytes()[:8] == bytes.fromhex("d0cf11e0a1b11ae1"):  # an old Office file, which is how a locked one looks too
                raise ProofcrowError(f"{path.name} is locked with a password, or in the format from before 2007. Save it again without either", 422, "locked_file") from error
        raise ProofcrowError(f"{path.name} can't be opened: {error}", 422, "unreadable_file") from error
    return path.stem, document.export_to_markdown(image_placeholder="", escape_underscores=False), len(document.pages)


def text_in(path: Path) -> str:
    """Only the text that is in a PDF, without its headings and tables. For where the models can't run."""
    with _one_at_a_time(), contextlib.closing(_open_pdf(path)) as pdf:
        texts = [page.get_textpage().get_text_bounded().replace("\r\n", "\n").strip() for page in pdf]
    return "\n\n".join(f"--- Page {number} ---\n\n{text}" for number, text in enumerate(texts, 1) if text)


def _one_at_a_time():
    """The library that opens PDFs falls over when two threads use it, and the app shows pages while others are read."""
    from docling.utils.locks import pypdfium2_lock

    return pypdfium2_lock


def _open_pdf(path: Path) -> "PdfDocument":
    import pypdfium2

    try:
        return pypdfium2.PdfDocument(path)
    except pypdfium2.PdfiumError as error:
        if "password" in str(error):
            raise ProofcrowError(
                f"{path.name} needs a password to open. Save a copy without the password, and read that", 422,
                "locked_file",
            ) from error
        raise ProofcrowError(f"{path.name} is damaged, or isn't a PDF ({error})", 422, "unreadable_file") from error


def get_ready() -> None:
    """Load everything that reading needs, so that a problem with it isn't blamed on a file."""
    try:
        _converter()
        scan_reader()
    except ProofcrowError:
        raise
    except Exception as error:  # a dozen kinds, from no internet to a full graphics card
        raise ProofcrowError(
            "The models that read pages can't be loaded. The first use downloads them, which needs "
            f"the internet and about 3 GB of disk space. ({type(error).__name__}: {error})", 503,
            "reading_models_missing",
        ) from error


@functools.cache
def _device() -> str:
    """The chosen graphics card, or else the one with the most room, or else the processor."""
    return cards.pick(settings.READING_DEVICE, "The page reader", "READING_DEVICE")


@functools.cache
def _converter():
    """Docling, set up once. The first use downloads about 500 MB of models."""
    from docling.datamodel.accelerator_options import AcceleratorOptions
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import (
        HeadingHierarchyOptions, PdfPipelineOptions, RapidOcrOptions, TableStructureOptions,
    )
    from docling.document_converter import DocumentConverter, ImageFormatOption, PdfFormatOption

    options = PdfPipelineOptions(
        accelerator_options=AcceleratorOptions(device=_device()),
        ocr_options=RapidOcrOptions(replace_broken_text_layer=True, scale=settings.SCAN_DPI / 72),
        table_structure_options=TableStructureOptions(do_cell_matching=True),
        heading_hierarchy_options=HeadingHierarchyOptions(enabled=True),
        generate_parsed_pages=True,  # says which text came from a picture
    )
    converter = DocumentConverter(
        allowed_formats=[InputFormat.PDF, InputFormat.IMAGE],
        format_options={
            InputFormat.PDF: PdfFormatOption(pipeline_options=options),
            InputFormat.IMAGE: ImageFormatOption(pipeline_options=options),
        },
    )
    converter.initialize_pipeline(InputFormat.PDF)
    return converter


# ── completeness ───────────────────────────────────────────────────────────────

def _add_what_was_left_out(result: "ConversionResult") -> None:
    """
    Compare every line that is on a page with what was made of the page, and
    add the lines that got lost. Putting a table together drops text that fits
    no row or column, for example. Added lines go at the end of their page.
    """
    from docling_core.types.doc import ContentLayer, DocItemLabel, ProvenanceItem

    document = result.document
    said: dict[int, list[str]] = {}
    for item, _ in document.iterate_items(included_content_layers=set(ContentLayer), traverse_pictures=True):
        for number in {place.page_no for place in getattr(item, "prov", ())}:
            said.setdefault(number, []).append(f"{_words_of(item)} {getattr(item, 'orig', '')}")

    for page in result.pages:
        words = " ".join(said.get(page.page_no, ()))
        letters = re.sub(r"[\W_]", "", words).lower()  # joined, since a word can be split over two lines
        numbers = Counter(NUMBER.findall(words))
        for cell in page.cells:
            here = NUMBER.findall(cell.text)
            lost = [n for n in here if numbers[n] == 0] + [
                word for word in re.findall(r"[^\W\d_]{2,}", cell.text) if word.lower() not in letters
            ]
            for number in here:
                numbers[number] -= 1 if numbers[number] else 0
            if lost:
                document.add_text(DocItemLabel.TEXT, cell.text.strip(), prov=ProvenanceItem(
                    page_no=page.page_no, bbox=cell.rect.to_bounding_box(), charspan=(0, len(cell.text)),
                ))


# ── scanned parts ──────────────────────────────────────────────────────────────

def _scanned_parts(result: "ConversionResult") -> Iterator:
    """The parts whose text was read from a picture, apart from labels inside drawings and photos."""
    from docling_core.types.doc import CoordOrigin, TableItem, TextItem

    cells = {}
    for page in result.pages:
        height = page.size.height if page.size else 0
        cells[page.page_no] = [
            (cell.rect.to_bounding_box().to_top_left_origin(height), cell.from_ocr, len(cell.text))
            for cell in page.cells
        ]
    for item, _ in result.document.iterate_items(traverse_pictures=False):
        if not isinstance(item, (TextItem, TableItem)) or not item.prov:
            continue
        from_picture = in_file = 0
        for place in item.prov:
            page = result.document.pages[place.page_no]
            box = place.bbox
            if box.coord_origin != CoordOrigin.TOPLEFT:
                box = box.to_top_left_origin(page.size.height)
            for cell, was_picture, length in cells.get(place.page_no, ()):
                x, y = (cell.l + cell.r) / 2, (cell.t + cell.b) / 2
                if box.l <= x <= box.r and box.t <= y <= box.b:
                    if was_picture:
                        from_picture += length
                    else:
                        in_file += length
        if from_picture > in_file:
            yield item


def _read_again(path: Path, document: "DoclingDocument", items: list, reader: ScanReader) -> list[Doubt]:
    """Let the better reader read the scanned parts, and keep its reading wherever it holds up."""
    from docling_core.types.doc import DocItemLabel, TableItem

    doubts = []
    with _PagePictures(path) as pictures:
        for start in range(0, len(items), AT_ONCE):
            some = items[start:start + AT_ONCE]
            parts = []
            for item in some:
                before = _words_of(item)
                task = TABLE if isinstance(item, TableItem) else \
                    FORMULA if item.label == DocItemLabel.FORMULA else TEXT
                room = 64 + len(before) * (2 if task == TABLE else 1)
                parts.append((pictures.cut([(p.page_no, p.bbox) for p in item.prov], document), task, room))
            for item, (_, task, _), after in zip(some, parts, reader.read(parts), strict=True):
                doubt = _take(item, task, after.strip())
                if doubt:
                    doubts.append(doubt)
    return doubts


def _tidy(text: str) -> str:
    """Signs that look the same on paper, but not to a search."""
    return text.replace("℃", "°C").replace("℉", "°F")


def _words_of(item) -> str:
    from docling_core.types.doc import TableItem

    if isinstance(item, TableItem):
        return " ".join(cell.text for cell in item.data.table_cells)
    return getattr(item, "text", "")


def _take(item, task: str, after: str) -> Doubt | None:
    """Put a second reading in place of the first, unless it looks made up. Numbers that differ are a doubt."""
    before, page = _words_of(item), item.prov[0].page_no
    if task == TABLE:
        table = _table_from(after)
        words = " ".join(cell.text for cell in table.table_cells) if table else ""
        if not table or not _holds_up(before, words):
            return Doubt(page, before, words or after) if after else None
        item.data = table
    else:
        words = " ".join(after.split())
        if item.label == "list_item":
            # Docling keeps the mark of an item by itself, and writes it in front again
            before, words = LIST_MARK.sub("", before), LIST_MARK.sub("", words)
        if not _holds_up(before, words):
            return Doubt(page, before, words) if words else None
        item.text = words
    if _numbers(before) != _numbers(words):
        return Doubt(page, words, before)
    return None


def _holds_up(before: str, after: str) -> bool:
    """
    Whether a second reading can be of the same part. One that is far longer
    or shorter is a loop, an invention or a gap.
    """
    was, now = len(re.sub(r"\W", "", before)), len(re.sub(r"\W", "", after))
    return now > 0 and (was < 8 or 0.5 <= now / was <= 2)


def _numbers(text: str) -> list[str]:
    return sorted(NUMBER.findall(text))


def _table_from(answer: str):
    """The table in PaddleOCR-VL's own notation, or None when there is none."""
    from docling_core.types.doc.utils import parse_otsl_table_content

    if "<nl>" not in answer and "<fcel>" not in answer:
        return None
    if not answer.endswith("<nl>"):
        answer += "<nl>"
    try:
        table = parse_otsl_table_content(answer)
    except (IndexError, ValueError):
        return None
    return table if table.table_cells else None


class _PagePictures:
    """Cuts parts out of the pages of a file, and keeps one page at a time in memory."""

    def __init__(self, path: Path) -> None:
        self.path, self.number, self.page = path, 0, None
        self.pdf = None

    def __enter__(self) -> "_PagePictures":
        if self.path.suffix.lower() == ".pdf":
            with _one_at_a_time():
                self.pdf = _open_pdf(self.path)
        return self

    def __exit__(self, *_) -> None:
        if self.pdf:
            with _one_at_a_time():
                self.pdf.close()

    def _open(self, number: int) -> "Image":
        if number != self.number:
            if self.pdf:
                with _one_at_a_time():
                    self.page = self.pdf[number - 1].render(scale=settings.SCAN_DPI / 72).to_pil().convert("RGB")
            else:
                from PIL import Image

                with Image.open(self.path) as picture:
                    picture.seek(number - 1)
                    self.page = picture.convert("RGB")
            self.number = number
        return self.page

    def cut(self, places: list, document: "DoclingDocument") -> "Image":
        """A part of a page. One that goes on elsewhere is put together, one piece under the other."""
        from PIL import Image

        pieces = []
        for number, box in places:
            page, size = self._open(number), document.pages[number].size
            box = box.to_top_left_origin(size.height)
            across, down = page.width / size.width, page.height / size.height
            pieces.append(page.crop((
                max(0, int((box.l - MARGIN) * across)), max(0, int((box.t - MARGIN) * down)),
                min(page.width, int((box.r + MARGIN) * across) + 1), min(page.height, int((box.b + MARGIN) * down) + 1),
            )))
        if len(pieces) == 1:
            return pieces[0]
        whole = Image.new("RGB", (max(p.width for p in pieces), sum(p.height for p in pieces)), "white")
        top = 0
        for piece in pieces:
            whole.paste(piece, (0, top))
            top += piece.height
        return whole


# ── PaddleOCR-VL ───────────────────────────────────────────────────────────────

@functools.cache
def scan_reader() -> ScanReader | None:
    """The better reader for scans, where this computer can run it. None leaves scans to the small one."""
    if settings.SCAN_READER == "built-in":
        return None
    if settings.SCAN_SERVER_URL:
        return PaddleOnServer()
    if settings.SCAN_READER == "paddleocr-vl":
        return PaddleHere()
    import torch

    return PaddleHere() if torch.cuda.is_available() else None


class PaddleHere:
    """PaddleOCR-VL on this computer. The first use downloads about 2 GB."""

    def __init__(self) -> None:
        import torch
        from transformers import AutoModelForImageTextToText, AutoProcessor

        self.name = settings.SCAN_MODEL
        self.device = _device()
        kind = torch.float32
        if self.device.startswith("cuda"):
            kind = torch.bfloat16 if torch.cuda.is_bf16_supported(including_emulation=False) else torch.float16
        source = {"revision": settings.SCAN_MODEL_REVISION}
        self.model = AutoModelForImageTextToText.from_pretrained(self.name, dtype=kind, **source).to(self.device).eval()
        self.processor = AutoProcessor.from_pretrained(self.name, padding_side="left", **source)

    def read(self, parts: list[tuple["Image", str, int]]) -> list[str]:
        import torch

        if self.device == "cpu" and len(parts) > 1:
            return [self.read([part])[0] for part in parts]
        messages = [
            [{"role": "user", "content": [{"type": "image", "image": image}, {"type": "text", "text": task}]}]
            for image, task, _ in parts
        ]
        inputs = self.processor.apply_chat_template(
            messages, add_generation_prompt=True, tokenize=True, return_dict=True, return_tensors="pt",
            processor_kwargs={"padding": True},
        ).to(self.device)
        with torch.inference_mode():
            made = self.model.generate(**inputs, max_new_tokens=max(room for _, _, room in parts), do_sample=False)
        ends = {self.processor.tokenizer.eos_token, self.processor.tokenizer.pad_token} - {None}
        texts = self.processor.batch_decode(made[:, inputs["input_ids"].shape[1]:], skip_special_tokens=False)
        return [_until(text, ends) for text in texts]


def _until(text: str, ends: set[str]) -> str:
    return text[:min([place for end in ends if (place := text.find(end)) >= 0], default=len(text))]


class PaddleOnServer:
    """PaddleOCR-VL on a llama.cpp or vLLM server, or on any other that speaks the OpenAI language."""

    def __init__(self) -> None:
        self.name = settings.SCAN_MODEL
        key = {"Authorization": f"Bearer {settings.SCAN_API_KEY}"} if settings.SCAN_API_KEY else {}
        self.client = httpx.Client(headers=key, timeout=settings.MODEL_TIMEOUT)

    def read(self, parts: list[tuple["Image", str, int]]) -> list[str]:
        with ThreadPoolExecutor(AT_ONCE) as pool:  # a server reads several at once, or lines them up itself
            return list(pool.map(lambda part: self._read(*part), parts))

    def _read(self, image: "Image", task: str, room: int) -> str:
        data = io.BytesIO()
        image.save(data, "PNG")
        picture = f"data:image/png;base64,{base64.b64encode(data.getvalue()).decode()}"
        try:
            reply = self.client.post(f"{settings.SCAN_SERVER_URL.rstrip('/')}/chat/completions", json={
                "model": self.name, "temperature": 0, "max_tokens": room,
                "messages": [{"role": "user", "content": [
                    {"type": "image_url", "image_url": {"url": picture}}, {"type": "text", "text": task},
                ]}],
            })
            reply.raise_for_status()
            return reply.json()["choices"][0]["message"]["content"] or ""
        except (httpx.HTTPError, ValueError, KeyError, IndexError) as error:
            raise offline.why(error) or ProofcrowError(
                f"The server that reads scans, {settings.SCAN_SERVER_URL}, didn't answer: {error}", 502,
                "scan_server_failed",
            ) from error


# ── writing it down ────────────────────────────────────────────────────────────

def as_markdown(reading: Reading) -> str:
    """The text of every page under its number, as Markdown."""
    from docling_core.types.doc import ContentLayer, DocItemLabel

    document = reading.document
    margins: dict[int, list[str]] = {}
    seen = set()
    for item, _ in document.iterate_items(included_content_layers={ContentLayer.FURNITURE}):
        text = " ".join(getattr(item, "text", "").split())
        same = re.sub(r"\d+", "#", text)
        words = " ".join(re.findall(r"[^\W\d_]+", text)).lower()
        if item.label in (DocItemLabel.PAGE_HEADER, DocItemLabel.PAGE_FOOTER) \
                and words not in PAGE_WORDS and same not in seen:
            seen.add(same)  # said once, not on every page
            margins.setdefault(item.prov[0].page_no if item.prov else 1, []).append(text)

    pages = []
    for number in sorted(document.pages) or [1]:
        text = document.export_to_markdown(
            page_no=number if document.pages else None, image_placeholder="", traverse_pictures=True,
            escape_html=False, escape_underscores=False, compact_tables=True,
        )
        text = "\n\n".join(part for part in (*margins.get(number, ()), text.strip()) if part)
        text = _tidy(re.sub(r"\n{3,}", "\n\n", text))
        if text:
            pages.append(f"--- Page {number} ---\n\n{text}")
    return "\n\n".join(pages)


def as_notes(reading: Reading) -> dict:
    """
    Where everything stands on its page, and what is worth a second look. Kept
    beside the text, so that nothing has to be read again to show a source.
    """
    return {
        "pages": reading.pages, "scanned": reading.scanned, "failed": reading.failed,
        "doubts": [vars(doubt) for doubt in reading.doubts],
        "document": reading.document.export_to_dict(exclude_none=True),
    }
