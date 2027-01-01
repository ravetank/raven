"""The command that turns PDFs and pictures into text. app/reading.py is a stand-in here."""

import json
from types import SimpleNamespace

import pytest
from docling_core.types.doc import DocItemLabel, DoclingDocument

import preprocess
from app import reading
from app.errors import ProofcrowError
from config import settings


@pytest.fixture
def run(tmp_path, monkeypatch):
    source, out = tmp_path / "in", tmp_path / "out"
    source.mkdir()
    state = SimpleNamespace(source=source, out=out, doubts=[], scanned=[], failed=[], pages=3, words="text found on the page")

    def read_file(path):
        if path.read_bytes() == b"damaged":
            raise ProofcrowError(f"{path.name} can't be opened")
        document = DoclingDocument(name=path.stem)
        if state.words:
            document.add_text(DocItemLabel.TEXT, state.words)
        return reading.Reading(document, state.pages, state.scanned, state.failed, state.doubts)

    def start(*options):
        monkeypatch.setattr("sys.argv", ["preprocess.py", "--input", str(source), "--out", str(out), *options])
        preprocess.main()

    def add(*names, content=b"some file"):
        for name in names:
            (source / name).parent.mkdir(parents=True, exist_ok=True)
            (source / name).write_bytes(content)

    monkeypatch.setattr(preprocess.reading, "read_file", read_file)
    monkeypatch.setattr(preprocess.reading, "get_ready", lambda: None)
    monkeypatch.setattr(preprocess.reading, "scan_reader", lambda: None)
    monkeypatch.setattr(settings, "SCAN_DPI", 200)
    state.start, state.add = start, add
    return state


def texts(run) -> list[str]:
    return sorted(path.name for path in run.out.glob("*.txt"))


def test_a_pdf_gets_its_text_title_and_page_notes(run):
    run.add("Noise manual.pdf")
    run.start()
    assert "text found on the page" in (run.out / "Noise_manual.txt").read_text(encoding="utf-8")
    meta = json.loads((run.out / "Noise_manual.meta.json").read_text(encoding="utf-8"))
    assert meta == {"title": "Noise manual", "source_type": "pdf", "original": "Noise manual.pdf", "pages": 3}
    assert json.loads((run.out / "Noise_manual.pages.json").read_text(encoding="utf-8"))["pages"] == 3


def test_every_kind_of_picture_is_read(run):
    run.add("a.png", "b.JPG", "c.tiff", "d.webp", "notes.docx")
    run.start()
    assert texts(run) == ["a.txt", "b.txt", "c.txt", "d.txt"]


def test_one_kind_can_be_chosen(run):
    run.add("a.png", "b.pdf")
    run.start("--pdf-only")
    assert texts(run) == ["b.txt"]
    run.start("--png-only")
    assert texts(run) == ["a.txt", "b.txt"]


def test_files_with_the_same_name_are_all_kept(run):
    run.add("one/manual.pdf", "two/manual.pdf", "Panel.PNG")
    run.start()
    assert texts(run) == ["Panel.txt", "one_manual_pdf.txt", "two_manual_pdf.txt"]


def test_a_damaged_file_does_not_stop_the_others(run, capsys):
    run.add("broken.pdf", content=b"damaged")
    run.add("manual.pdf")
    run.start()
    assert texts(run) == ["manual.txt"]
    assert "Couldn't be read: broken.pdf" in capsys.readouterr().out


def test_a_file_without_text_leaves_nothing_behind(run, capsys):
    run.words = ""
    run.add("blank.pdf")
    run.start()
    assert list(run.out.iterdir()) == []
    assert "Without text: 1" in capsys.readouterr().out


def test_doubtful_and_missing_pages_are_named(run, capsys):
    run.add("manual.pdf")
    run.scanned, run.failed = [1, 2, 3], [7]
    run.doubts = [reading.Doubt(page, "46", "40") for page in (1, 2, 3, 3, 5)]
    run.start()
    said = capsys.readouterr().out
    assert "3 with text read from a picture" in said
    assert "Page 7 can't be read" in said
    assert "Page 1 to 3, 5: a scan was hard to read" in said


def test_the_dpi_option_is_used(run):
    run.add("manual.pdf")
    run.start("--dpi", "300")
    assert settings.SCAN_DPI == 300


def test_missing_models_stop_the_command_with_a_reason(run, monkeypatch, capsys):
    def missing():
        raise ProofcrowError("The models can't be loaded.")

    monkeypatch.setattr(preprocess.reading, "get_ready", missing)
    run.add("manual.pdf")
    with pytest.raises(SystemExit) as stopped:
        run.start()
    assert stopped.value.code == 1
    assert "ERROR: The models can't be loaded." in capsys.readouterr().out
    assert texts(run) == []


def test_an_empty_folder_is_an_error(run, capsys):
    with pytest.raises(SystemExit):
        run.start()
    assert "No PDFs or pictures found" in capsys.readouterr().out
