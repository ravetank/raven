"""Reading PDFs and pictures. The text recognition model is a stand-in."""

import json
from types import SimpleNamespace

import pytest

import preprocess

fitz = pytest.importorskip("fitz")


class FakeRecognizer:
    """Returns one fixed line and remembers the size of each picture."""

    def __init__(self) -> None:
        self.sizes: list[tuple[int, int]] = []

    def __call__(self, images, det_predictor=None):
        self.sizes += [image.size for image in images]
        line = SimpleNamespace(text="text found in the picture")
        return [SimpleNamespace(text_lines=[line]) for _ in images]


@pytest.fixture
def run(tmp_path, monkeypatch):
    recognizer = FakeRecognizer()
    monkeypatch.setattr(preprocess, "_get_surya_predictor", lambda: (object(), recognizer))
    source, out = tmp_path / "in", tmp_path / "out"
    source.mkdir()

    def start(*options):
        monkeypatch.setattr("sys.argv", [
            "preprocess.py", "--input", str(source), "--out", str(out), *options,
        ])
        preprocess.main()

    return SimpleNamespace(source=source, out=out, recognizer=recognizer, start=start)


def make_pdf(path) -> None:
    """Page 1 has a text layer. Page 2 is blank, like a scan."""
    document = fitz.open()
    page = document.new_page()
    page.insert_text((72, 72), "The first page explains the noise profile in some detail.")
    document.new_page()
    document.save(str(path))
    document.close()


def test_text_pages_are_read_and_scanned_pages_recognized(run):
    make_pdf(run.source / "manual.pdf")
    run.start()
    text = (run.out / "manual.txt").read_text(encoding="utf-8")
    assert "explains the noise profile" in text
    assert "--- Page 2 (OCR) ---\ntext found in the picture" in text


def test_a_picture_is_recognized(run):
    from PIL import Image

    Image.new("RGB", (40, 20), "white").save(run.source / "panel.png")
    run.start()
    assert "text found" in (run.out / "panel.txt").read_text(encoding="utf-8")


def test_the_dpi_option_sets_the_page_size(run):
    make_pdf(run.source / "manual.pdf")
    run.start("--dpi", "144")
    width, _ = run.recognizer.sizes[0]
    assert width == pytest.approx(595 * 2, abs=2)


def test_a_pdf_has_a_title_file(run):
    make_pdf(run.source / "Noise manual.pdf")
    run.start()
    metas = [json.loads(p.read_text(encoding="utf-8")) for p in run.out.glob("*.meta.json")]
    assert [m["title"] for m in metas] == ["Noise manual"]


def test_files_with_the_same_name_are_all_kept(run):
    from PIL import Image

    for folder in ("one", "two"):
        (run.source / folder).mkdir()
        make_pdf(run.source / folder / "manual.pdf")
    Image.new("RGB", (40, 20), "white").save(run.source / "Panel.PNG")
    run.start()
    assert sorted(p.name for p in run.out.glob("*.txt")) == ["Panel.txt", "one_manual_pdf.txt", "two_manual_pdf.txt"]


def test_a_damaged_file_does_not_stop_the_others(run, capsys):
    (run.source / "broken.pdf").write_bytes(b"not a pdf")
    make_pdf(run.source / "manual.pdf")
    run.start()
    assert (run.out / "manual.txt").exists()
    assert "Couldn't be read: broken.pdf" in capsys.readouterr().out


def test_the_recognition_model_is_only_loaded_when_needed(run, monkeypatch):
    monkeypatch.setattr(preprocess, "_get_surya_predictor", lambda: pytest.fail("loaded for nothing"))
    document = fitz.open()
    document.new_page().insert_text((72, 72), "The first page explains the noise profile in some detail.")
    document.save(str(run.source / "manual.pdf"))
    document.close()
    run.start()
    assert (run.out / "manual.txt").exists()
