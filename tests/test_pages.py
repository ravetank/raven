"""The comparison of page readers has to be right itself: a perfect reading scores 100, and a poor one less."""

import json

import pytest

from benchmark import pages


@pytest.fixture(scope="module")
def folder(tmp_path_factory):
    made = tmp_path_factory.mktemp("pages")
    pages.make(made, 1)
    return made


def perfect(content: dict) -> str:
    lines = [f"# {content['title']}", content["margin"]]
    for title, prose, steps in content["chapters"]:
        lines += [f"## {title}", " ".join(prose), *(f"{n}. {step}" for n, step in enumerate(steps, 1))]
    for title, rows, _ in content["tables"]:
        lines += [f"## {title}", *("| " + " | ".join(row) + " |" for row in rows)]
    return "\n".join(lines)


def test_a_document_is_made_in_every_look(folder):
    assert {path.name for path in folder.glob("*.pdf")} == {f"manual-1.{look}.pdf" for look in pages.LOOKS}


def test_the_same_documents_are_made_every_time(folder, tmp_path):
    pages.make(tmp_path, 1)
    assert (tmp_path / "manual-1.json").read_text("utf-8") == (folder / "manual-1.json").read_text("utf-8")


def test_a_perfect_reading_scores_everything(folder):
    content = json.loads((folder / "manual-1.json").read_text("utf-8"))
    score = pages.score(content, perfect(content))
    assert score.pop("made-up numbers") == 0
    assert set(score.values()) == {100}


def test_faults_cost_points(folder):
    content = json.loads((folder / "manual-1.json").read_text("utf-8"))
    row = content["tables"][1][1][1]
    text = perfect(content).replace(row[3], "77777.7").replace("| Weight |", "Weight\n")
    score = pages.score(content, text)
    assert score["made-up numbers"] == 1
    assert score["numbers"] < 100
    assert score["table rows"] == pytest.approx(100 * (25 - 2) / 25)


def test_the_whole_comparison_runs(folder, capsys):
    pages.read_all(folder, "pdfium", "plain", list(pages.LOOKS), "", "", 1)
    table = pages.show_scores(folder)
    assert table["plain, file"]["sentences"] == 100
    assert table["plain, scan"]["words"] == 0  # there is no text in a scan
    assert "made-up numbers" in capsys.readouterr().out


def test_too_little_coming_through_is_named():
    table = {"proofcrow, scan": {"numbers": 97.0, "made-up numbers": 2}, "proofcrow, file": {"numbers": 100}}
    floors = {"scan": {"numbers": 99, "made-up numbers": 0.5}, "file": {"numbers": 100}}
    failures = pages.below(table, floors)
    assert len(failures) == 2 and "numbers 97.0" in failures[0] and "made-up numbers 2" in failures[1]
    assert not pages.below(table, {"file": {"numbers": 100}})
