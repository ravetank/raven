"""
Reading PDFs and scans. The models are stand-ins here. The real ones read
pages with known words in benchmark/pages.py, on GitHub.
"""

import json
import sys
from types import SimpleNamespace

import httpx
import pytest
from docling_core.types.doc import (
    BoundingBox, ContentLayer, CoordOrigin, DocItemLabel, DoclingDocument, ProvenanceItem, Size, TableCell, TableData,
)
from PIL import Image

from app import reading
from app.errors import ProofcrowError
from config import settings
from tests.pdfs import make_pdf


def at(page: int, top: float, height: float = 20, left: float = 70, width: float = 400) -> ProvenanceItem:
    box = BoundingBox(l=left, t=top, r=left + width, b=top + height, coord_origin=CoordOrigin.TOPLEFT)
    return ProvenanceItem(page_no=page, bbox=box, charspan=(0, 0))


def table(rows: list[list[str]]) -> TableData:
    return TableData(num_rows=len(rows), num_cols=len(rows[0]), table_cells=[
        TableCell(
            text=text, start_row_offset_idx=r, end_row_offset_idx=r + 1, start_col_offset_idx=c, end_col_offset_idx=c + 1,
            column_header=r == 0,
        ) for r, row in enumerate(rows) for c, text in enumerate(row)
    ])


@pytest.fixture
def document() -> DoclingDocument:
    """Two pages of a manual, as Docling hands them over."""
    made = DoclingDocument(name="manual")
    for number in (1, 2):
        made.add_page(page_no=number, size=Size(width=595, height=842))
        made.add_text(DocItemLabel.PAGE_HEADER, "Halden LZ-611", prov=at(number, 20), content_layer=ContentLayer.FURNITURE)
        made.add_text(DocItemLabel.PAGE_FOOTER, f"Page {number} of 2", prov=at(number, 810), content_layer=ContentLayer.FURNITURE)
    made.add_heading("Placing it", prov=at(1, 100))
    made.add_text(DocItemLabel.TEXT, "Keep 40 cm free. It may reach 48 ℃ & <hot> air_out.", prov=at(1, 130))
    made.add_heading("Technical data", prov=at(2, 100))
    made.add_table(table([["Property", "Value"], ["Power draw", "482 W"]]), prov=at(2, 130, 60))
    return made


def result_of(document: DoclingDocument, from_ocr: bool):
    """What Docling returns with a document: every page with the lines of text on it."""
    pages = []
    for number, page in document.pages.items():
        cells = []
        for item, _ in document.iterate_items(included_content_layers=set(ContentLayer)):
            for place in item.prov if hasattr(item, "prov") else ():
                if place.page_no == number:
                    box = place.bbox
                    rect = SimpleNamespace(to_bounding_box=lambda box=box: box)
                    cells.append(SimpleNamespace(rect=rect, from_ocr=from_ocr, text=reading._words_of(item)))
        pages.append(SimpleNamespace(page_no=number, size=page.size, cells=cells, parsed_page=object()))
    return SimpleNamespace(document=document, pages=pages)


class Reader:
    """A scan reader that answers from a list, and keeps what it was asked."""
    name = "stand-in"

    def __init__(self, *answers: str) -> None:
        self.answers, self.asked = list(answers), []

    def read(self, parts):
        self.asked += parts
        return [self.answers.pop(0) for _ in parts]


# ── the text that is written ───────────────────────────────────────────────────

def test_headings_tables_and_page_numbers_are_kept(document):
    text = reading.as_markdown(reading.Reading(document, 2))
    assert "--- Page 1 ---" in text and "--- Page 2 ---" in text
    assert "## Placing it" in text
    assert "| Power draw | 482 W |" in text
    assert text.index("Placing it") < text.index("--- Page 2 ---") < text.index("482 W")


def test_a_running_header_is_said_once_and_page_numbers_not_at_all(document):
    text = reading.as_markdown(reading.Reading(document, 2))
    assert text.count("Halden LZ-611") == 1
    assert "of 2" not in text


def test_signs_stay_as_they_are_written(document):
    assert "48 °C & <hot> air_out" in reading.as_markdown(reading.Reading(document, 2))


def test_the_notes_can_rebuild_the_document(document):
    found = reading.Reading(document, 2, scanned=[2], doubts=[reading.Doubt(2, "482 W", "432 W")])
    notes = json.loads(json.dumps(reading.as_notes(found)))
    assert notes["scanned"] == [2] and notes["doubts"] == [{"page": 2, "kept": "482 W", "other": "432 W"}]
    again = DoclingDocument.model_validate(notes["document"])
    assert again.tables[0].prov[0].page_no == 2
    assert reading.as_markdown(reading.Reading(again, 2)) == reading.as_markdown(found)


# ── files that can't be opened ──────────────────────────────────────────────────

def test_a_locked_pdf_is_named_as_such(tmp_path):
    from reportlab.lib.pdfencrypt import StandardEncryption
    from reportlab.pdfgen.canvas import Canvas

    page = Canvas(str(tmp_path / "bios.pdf"), encrypt=StandardEncryption("secret", ownerPassword="other"))
    page.drawString(72, 700, "Fuse 6.3 A")
    page.save()
    for read in (reading.read_file, reading.text_in):
        with pytest.raises(ProofcrowError, match="bios.pdf needs a password") as caught:
            read(tmp_path / "bios.pdf")
        assert caught.value.code == "locked_file"


@pytest.mark.parametrize("content", [b"", b"%PDF-1.4 cut off", b"<html>Not found</html>"])
def test_a_damaged_pdf_is_named_as_such(tmp_path, content):
    (tmp_path / "bios.pdf").write_bytes(content)
    with pytest.raises(ProofcrowError, match="bios.pdf is damaged, or isn't a PDF"):
        reading.read_file(tmp_path / "bios.pdf")


# ── completeness ───────────────────────────────────────────────────────────────

def test_a_line_that_got_lost_is_added_to_its_page(document):
    result = result_of(document, from_ocr=False)
    box = at(2, 400).bbox
    for text in ("Fuse 6.3 A", "482 W", "See overleaf"):  # the second is said once, and stands here twice
        result.pages[1].cells.append(SimpleNamespace(
            rect=SimpleNamespace(to_bounding_box=lambda: box), from_ocr=False, text=text))
    reading._add_what_was_left_out(result)
    text = reading.as_markdown(reading.Reading(document, 2))
    end = text[text.index("| Power draw"):]
    assert "Fuse 6.3 A" in end and "See overleaf" in end and end.count("482 W") == 2


def test_nothing_is_added_when_all_is_there(document):
    before = reading.as_markdown(reading.Reading(document, 2))
    result = result_of(document, from_ocr=False)
    result.pages[0].cells[-1].text = "air_out. Keep 40 cm fr-"  # the start of a word that goes on in the next line
    reading._add_what_was_left_out(result)
    assert reading.as_markdown(reading.Reading(document, 2)) == before


# ── which parts are scans ──────────────────────────────────────────────────────

def test_text_that_is_in_the_file_is_not_read_again(document):
    assert list(reading._scanned_parts(result_of(document, from_ocr=False))) == []


def test_every_part_of_a_scan_is_read_again_but_not_the_margins(document):
    parts = list(reading._scanned_parts(result_of(document, from_ocr=True)))
    assert [part.prov[0].page_no for part in parts] == [1, 1, 2, 2]


# ── the second reading ─────────────────────────────────────────────────────────

def read_again(document, tmp_path, reader):
    path = make_pdf(tmp_path / "manual.pdf", [["one"], ["two"]])
    parts = list(reading._scanned_parts(result_of(document, from_ocr=True)))
    return reading._read_again(path, document, parts, reader)


def test_the_second_reading_takes_the_place_of_the_first(document, tmp_path):
    reader = Reader(
        "Placing it", "Keep 40 cm free. It may reach 48 °C & (hot) air_out.", "Technical data",
        "<fcel>Property<fcel>Value<nl><fcel>Power draw<fcel>482 W at most<nl>",
    )
    assert read_again(document, tmp_path, reader) == []
    text = reading.as_markdown(reading.Reading(document, 2))
    assert "(hot)" in text and "| Power draw | 482 W at most |" in text
    assert [task for _, task, _ in reader.asked] == [reading.TEXT] * 3 + [reading.TABLE]
    width, height = reader.asked[0][0].size  # 408 by 28 points, at 200 dots an inch
    assert width == pytest.approx(408 * 200 / 72, abs=3) and height == pytest.approx(28 * 200 / 72, abs=3)


def test_the_number_of_a_step_is_neither_doubled_nor_a_doubt():
    document = DoclingDocument(name="steps")
    steps = document.add_list_group()
    first = document.add_list_item("Set the fuse to 80.1.", enumerated=True, marker="1.", parent=steps, prov=at(1, 100))
    second = document.add_list_item("2. Turn it 5 times", enumerated=True, marker="2.", parent=steps, prov=at(1, 150))
    assert reading._take(first, reading.TEXT, "1. Set the fuse to 80.1.") is None
    assert reading._take(second, reading.TEXT, "2. Turn it 6 times").other == "Turn it 5 times"
    assert document.export_to_markdown() == "1. Set the fuse to 80.1.\n2. Turn it 6 times"


def test_numbers_that_differ_are_a_doubt(document, tmp_path):
    reader = Reader("Placing it", "Keep 46 cm free. It may reach 48 °C & <hot> air_out.", "Technical data",
                    "<fcel>Property<fcel>Value<nl><fcel>Power draw<fcel>432 W<nl>")
    doubts = read_again(document, tmp_path, reader)
    assert [doubt.page for doubt in doubts] == [1, 2]
    assert "46 cm" in doubts[0].kept and "40 cm" in doubts[0].other


@pytest.mark.parametrize("answer", ["", "Keep", "Keep 40 cm free. " * 40])
def test_a_gap_or_a_loop_is_not_taken(document, tmp_path, answer):
    read_again(document, tmp_path, Reader("Placing it", answer, "Technical data", "no table at all"))
    text = reading.as_markdown(reading.Reading(document, 2))
    assert text.count("Keep 40 cm free") == 1
    assert "| Power draw | 482 W |" in text


def test_a_cut_off_table_does_not_stop_the_reading(document, tmp_path):
    read_again(document, tmp_path, Reader("Placing it", "", "Technical data", "<fcel>Property<fcel>Value<nl><fcel>Power dr"))
    assert "Power dr" in reading.as_markdown(reading.Reading(document, 2))


def test_a_part_that_goes_on_in_the_next_column_is_put_together(document, tmp_path):
    path = make_pdf(tmp_path / "manual.pdf", [["one"], ["two"]])
    places = [at(1, 100, width=200), at(2, 100, width=100)]
    with reading._PagePictures(path) as pictures:
        whole = pictures.cut([(p.page_no, p.bbox) for p in places], document)
        one = pictures.cut([(1, places[0].bbox)], document)
    assert whole.width == one.width and whole.height == 2 * one.height


def test_a_picture_with_several_pages_is_cut_on_the_right_one(document, tmp_path):
    pages = [Image.new("RGB", (595, 842), colour) for colour in ("white", "red")]
    pages[0].save(tmp_path / "scan.tiff", save_all=True, append_images=pages[1:])
    with reading._PagePictures(tmp_path / "scan.tiff") as pictures:
        assert pictures.cut([(2, at(2, 100).bbox)], document).getpixel((5, 5)) == (255, 0, 0)


# ── who reads the scans ────────────────────────────────────────────────────────

@pytest.fixture
def choose(monkeypatch):
    def choice(**changes):
        for name, value in changes.items():
            monkeypatch.setattr(settings, name, value)
        reading.scan_reader.cache_clear()
        return reading.scan_reader()

    yield choice
    reading.scan_reader.cache_clear()


def test_the_small_reader_needs_nothing(choose):
    assert choose(SCAN_READER="built-in", SCAN_SERVER_URL="http://localhost:1/v1") is None


def test_a_server_is_asked_for_each_part(choose):
    reader = choose(SCAN_SERVER_URL="http://localhost:8080/v1/", SCAN_API_KEY="secret", SCAN_MODEL="paddle")
    seen = []

    def answer(request):
        seen.append(request)
        return httpx.Response(200, json={"choices": [{"message": {"content": "read it"}}]})

    reader.client = httpx.Client(transport=httpx.MockTransport(answer), headers=reader.client.headers)
    parts = [(Image.new("RGB", (30, 20)), reading.TEXT, 70), (Image.new("RGB", (30, 20)), reading.TABLE, 90)]
    assert reader.read(parts) == ["read it", "read it"]
    seen.sort(key=lambda request: json.loads(request.content)["max_tokens"])  # they are sent at the same time
    body = json.loads(seen[1].content)
    assert str(seen[1].url) == "http://localhost:8080/v1/chat/completions"
    assert seen[1].headers["authorization"] == "Bearer secret"
    assert body["max_tokens"] == 90 and body["messages"][0]["content"][1]["text"] == reading.TABLE
    assert body["messages"][0]["content"][0]["image_url"]["url"].startswith("data:image/png;base64,")


@pytest.mark.parametrize("answer", [httpx.Response(500), httpx.Response(200, json={"hello": "there"})])
def test_a_server_that_fails_is_named(choose, answer):
    reader = choose(SCAN_SERVER_URL="http://localhost:8080/v1")
    reader.client = httpx.Client(transport=httpx.MockTransport(lambda request: answer))
    with pytest.raises(ProofcrowError, match="localhost:8080"):
        reader.read([(Image.new("RGB", (30, 20)), reading.TEXT, 70)])


def test_missing_models_are_not_blamed_on_a_file(monkeypatch):
    def offline():
        raise OSError("couldn't connect")

    monkeypatch.setattr(reading, "_converter", offline)
    with pytest.raises(ProofcrowError, match="first use downloads them"):
        reading.get_ready()


# ── Docling itself, without its models ─────────────────────────────────────────

@pytest.fixture
def plain_docling(monkeypatch):
    """Docling's own way through a PDF that needs no model."""
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import NativePdfPipelineOptions
    from docling.document_converter import DocumentConverter, PdfFormatOption
    from docling.pipeline.native_pdf_pipeline import NativePdfPipeline

    converter = DocumentConverter(allowed_formats=[InputFormat.PDF], format_options={
        InputFormat.PDF: PdfFormatOption(pipeline_cls=NativePdfPipeline, pipeline_options=NativePdfPipelineOptions()),
    })
    monkeypatch.setattr(reading, "_converter", lambda: converter)
    monkeypatch.setattr(reading, "scan_reader", lambda: None)


def test_a_pdf_comes_out_with_its_text_and_pages(plain_docling, tmp_path):
    path = make_pdf(tmp_path / "manual.pdf", [["The noise profile takes 0.5 seconds."], [], ["Export it as MP3."]])
    found = reading.read_file(path)
    text = reading.as_markdown(found)
    assert found.pages == 3 and found.scanned == [] and found.failed == []
    assert "0.5 seconds" in text and "--- Page 3 ---\n\nExport it as MP3." in text
    assert "Page 2" not in text


def test_a_damaged_picture_is_named(plain_docling, tmp_path):
    (tmp_path / "broken.png").write_bytes(b"not a picture")
    with pytest.raises(ProofcrowError, match="broken.png can't be opened"):
        reading.read_file(tmp_path / "broken.png")


def test_plain_text_of_a_pdf_needs_no_models(tmp_path):
    path = make_pdf(tmp_path / "manual.pdf", [["First page."], [], ["Third page."]])
    assert reading.text_in(path) == "--- Page 1 ---\n\nFirst page.\n\n--- Page 3 ---\n\nThird page."


# ── the graphics card ──────────────────────────────────────────────────────────

@pytest.mark.parametrize(("wanted", "free", "expected"), [
    ("", [], "cpu"), ("", [2, 20], "cuda:1"), ("", [7, 1], "cuda:0"), ("cuda:0", [2, 20], "cuda:0"),
])
def test_the_card_with_the_most_room_is_used(monkeypatch, wanted, free, expected):
    cuda = SimpleNamespace(
        is_available=lambda: bool(free), device_count=lambda: len(free), mem_get_info=lambda card: (free[card], 24),
    )
    monkeypatch.setitem(sys.modules, "torch", SimpleNamespace(cuda=cuda))
    monkeypatch.setattr(settings, "READING_DEVICE", wanted)
    assert reading._device.__wrapped__() == expected
