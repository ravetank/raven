"""Showing a source as it is: the page, the moment or the text, with the words marked."""

import json

import pytest


@pytest.fixture
def seen(proofcrow):
    from app import viewer

    folder = proofcrow.raw / "papers"
    folder.mkdir()
    proofcrow.look, proofcrow.viewer, proofcrow.folder = (lambda file, **more: viewer.look("papers", file, **more)), viewer, folder
    return proofcrow


def pdf(path, *pages, turned=0):
    canvas = pytest.importorskip("reportlab.pdfgen.canvas").Canvas(str(path), pagesize=(400, 600))
    for lines in pages:
        for n, line in enumerate(lines):
            canvas.drawString(50, 500 - n * 20, line)
        canvas.showPage()
    canvas.save()
    if turned:
        import pypdfium2

        file = pypdfium2.PdfDocument(path.read_bytes())
        for page in file:
            page.set_rotation(turned)
        file.save(path)


def read(folder, name, *pages):
    (folder / f"{name}.txt").write_text("\n\n".join(f"--- Page {n} ---\n\n{' '.join(page)}" for n, page in enumerate(pages, 1)), "utf-8")


PAGES = (["The first page speaks of the case."], ["Safety comes first.", "Turn the pump off, wait two", "minutes and open the blue valve.", "Close it again."])


def test_the_words_of_a_quote_are_marked_on_the_page(seen):
    pdf(seen.folder / "pump.original.pdf", *PAGES)
    read(seen.folder, "pump", *PAGES)
    shown = seen.look("pump.txt", quote="Turn the pump **off**, wait two minutes and open the blue valve.")
    assert (shown["kind"], shown["page"], shown["pages"]) == ("pages", 2, 2)
    assert len(shown["boxes"]) == 2, "one for each line"
    left, top, right, bottom = shown["boxes"][0]
    assert left == pytest.approx(50 / 400, abs=.01) and top < (600 - 480) / 600 < bottom and right > .4
    assert "\uE002Turn the pump off, wait two minutes and open the blue valve\uE003" in shown["text"]
    assert seen.look("pump.txt", quote="Words that stand nowhere here", page=1)["boxes"] == []
    assert seen.look("pump.txt", page=9)["page"] == 2, "a page that isn't there is the nearest that is"


def test_a_turned_page_is_marked_where_it_is_shown(seen):
    pdf(seen.folder / "turned.original.pdf", PAGES[1], turned=90)
    read(seen.folder, "turned", PAGES[1])
    shown = seen.look("turned.txt", quote="Safety comes first.")
    assert shown["ratio"] == 1.5
    left, top, right, bottom = shown["boxes"][0]
    assert bottom - top > right - left and left > .8, "the line runs downwards near the right side"


def test_a_page_is_drawn(seen):
    from io import BytesIO

    from PIL import Image

    pdf(seen.folder / "pump.original.pdf", *PAGES)
    read(seen.folder, "pump", *PAGES)
    drawn = Image.open(BytesIO(seen.viewer.picture("papers", "pump.txt", 2, 800)))
    assert drawn.size == (800, 1200) and min(drawn.convert("L").getdata()) < 80
    with seen.client() as client:
        assert client.get("/app/api/page", params={"folder": "papers", "file": "pump.txt", "page": 1}).headers["content-type"] == "image/webp"
        assert client.get("/app/api/page", params={"folder": "papers", "file": "pump.txt", "page": 3}).status_code == 404
        assert client.get("/app/api/page", params={"folder": "papers", "file": "../../secret.txt", "page": 1}).status_code == 404


def test_a_scan_is_marked_by_its_paragraphs(seen):
    from PIL import Image

    Image.new("RGB", (400, 600), "white").save(seen.folder / "scan.original.png")
    read(seen.folder, "scan", ["The boiler shows F4. That means too little water."])
    box = {"l": 40, "t": 560, "r": 360, "b": 520, "coord_origin": "BOTTOMLEFT"}
    other = {"l": 40, "t": 100, "r": 360, "b": 80, "coord_origin": "BOTTOMLEFT"}
    (seen.folder / "scan.pages.json").write_text(json.dumps({"scanned": [1], "doubts": [{"page": 1, "before": "F4", "after": "F1"}], "document": {
        "pages": {"1": {"size": {"width": 400, "height": 600}}},
        "texts": [{"text": "The boiler shows F4. That means too little water.", "prov": [{"page_no": 1, "bbox": box}]}, {"text": "Kept in the cellar.", "prov": [{"page_no": 1, "bbox": other}]}]}}), "utf-8")
    shown = seen.look("scan.txt", quote="That means too little water.")
    assert shown["scanned"] and shown["doubts"] and shown["boxes"] == [(.1, .0667, .9, .1333)]


def test_a_video_opens_at_the_words(seen):
    (seen.folder / "talk.md").write_text("# Talk\n\nlate frames mean your computer", "utf-8")
    lines = [[0, "hello and welcome"], [9, "late frames mean your computer"], [14, "can't keep up"], [60, "late frames mean your computer"], [66, "can't keep up"]]
    (seen.folder / "talk.captions.json").write_text(json.dumps({"url": "https://www.youtube.com/watch?v=abcdefghijk", "lines": lines}), "utf-8")
    shown = seen.look("talk.md", quote="Late frames mean your computer can't keep up", second=60)
    assert (shown["kind"], shown["first"], shown["last"], shown["video"]) == ("video", 3, 4, "abcdefghijk")
    assert seen.look("talk.md", quote="late frames mean your computer can't keep up")["first"] == 1
    assert seen.look("talk.md", second=15)["first"] == 2


def test_offline_no_player_is_offered(seen, monkeypatch):
    monkeypatch.setattr(seen.settings, "OFFLINE", True)
    (seen.folder / "talk.md").write_text("# Talk\n\nhello", "utf-8")
    (seen.folder / "talk.captions.json").write_text(json.dumps({"url": "https://youtu.be/abcdefghijk", "lines": [[0, "hello"]]}), "utf-8")
    assert seen.look("talk.md")["video"] == ""


def test_a_long_text_opens_around_the_words(seen):
    text = "\n\n".join(f"Paragraph {n} says something about subject {n}." for n in range(6000))
    (seen.folder / "long.md").write_text(f"# Long\n\n<!-- source: https://example.com -->\n\n{text}", "utf-8")
    shown = seen.look("long.md", quote="Paragraph 3000 says *something* about subject 3000.")
    assert shown["found"] and "\uE002Paragraph 3000 says something about subject 3000\uE003" in shown["text"]
    assert shown["text"].startswith("Paragraph ") and len(shown["text"]) < 30_000 < shown["all"]
    before = seen.look("long.md", start=max(0, shown["start"] - 5000), end=shown["start"])
    assert before["end"] == shown["start"] or before["end"] - shown["start"] < 200
    whole = seen.look("long.md")
    assert whole["start"] == 0 and "source:" not in whole["text"]


def test_documents_outside_are_never_shown(seen):
    with seen.client() as client:
        for file in ("../../settings.toml", "none.md", ".trouble.json"):
            assert client.get("/app/api/source", params={"folder": "papers", "file": file}).status_code == 404
