"""Collecting YouTube videos: lists, title matching and captions."""

import json
import random
import subprocess

import pytest

import yt_fetch_metadata
import yt_fetch_transcripts as transcripts

FACTS = [f"step {n} sets dial {n} to {n * 11} percent" for n in range(20)]


def stamp(seconds: float) -> str:
    minutes, rest = divmod(seconds, 60)
    return f"00:{int(minutes):02}:{rest:06.3f}"


def human_captions(facts) -> str:
    cues = [f"{stamp(i * 3)} --> {stamp(i * 3 + 3)}\n{fact}." for i, fact in enumerate(facts)]
    return "WEBVTT\nKind: captions\nLanguage: en\n\n" + "\n\n".join(cues) + "\n"


def rolling_captions(facts, pauses=()) -> str:
    """YouTube's automatic captions, in the layout yt-dlp saves.

    Two lines roll up the screen. Each spoken line appears word by word under
    the line before it, then once more alone in a 10 ms cue.
    """
    out = ["WEBVTT", "Kind: captions", "Language: en", ""]
    previous = " "
    for i, fact in enumerate(facts):
        start, end = i * 3.0, i * 3.0 + 2.99
        if i in pauses:  # the screen was cleared
            previous = " "
        first, *rest = fact.split()
        spoken = first + "".join(
            f"<{stamp(start + 0.2 * (n + 1))}><c> {word}</c>" for n, word in enumerate(rest)
        )
        place = " align:start position:0%"
        out += [f"{stamp(start)} --> {stamp(end)}{place}", previous, spoken, ""]
        out += [f"{stamp(end)} --> {stamp(end + 0.01)}{place}", fact, " ", ""]
        previous = fact
    return "\n".join(out) + "\n"


# ── captions ─────────────────────────────────────────────────────────────────

def test_human_captions_keep_every_fact():
    text = transcripts._parse_vtt(human_captions(FACTS))
    assert [f for f in FACTS if f not in text] == []


def test_an_empty_caption_file_gives_no_text():
    assert transcripts._parse_vtt("WEBVTT\n\n") == ""


def test_automatic_captions_keep_every_fact_once():
    text = transcripts._parse_vtt(rolling_captions(FACTS))
    flat = " ".join(text.split())
    assert [f for f in FACTS if flat.count(f) != 1] == []


def test_a_line_said_twice_is_kept_twice():
    text = transcripts._parse_vtt(rolling_captions(["turn it up", "now listen", "turn it up"]))
    assert " ".join(text.split()).count("turn it up") == 2


@pytest.mark.parametrize("said", [
    ["yes", "yes", "yes"],
    ["go", "stop", "go", "stop", "stop", "go"],
    ["louder", "[Music]", "louder"],
])
def test_repeated_words_in_automatic_captions_are_all_kept(said):
    text = transcripts._parse_vtt(rolling_captions(said))
    assert text.split() == [word for word in said if word != "[Music]"]


def test_any_mix_of_repeats_and_pauses_comes_back_exactly():
    choose = random.Random(1)
    for _ in range(300):
        said = choose.choices(["yes", "no", "turn it up", "it up", "yes yes"], k=choose.randint(1, 12))
        captions = rolling_captions(said, pauses=choose.sample(range(12), 3))
        for text in (captions, "\n".join(line.rstrip() for line in captions.split("\n"))):
            assert [line for _, line in transcripts._spoken_lines(text)] == said


def test_repeated_human_captions_are_all_kept():
    text = transcripts._parse_vtt(human_captions(["no", "no", "again", "again", "stop"]))
    assert text == "no. no. again. again. stop."


@pytest.mark.parametrize("change", [
    lambda text: "\n".join(line.rstrip() for line in text.split("\n")),  # trimmed by an editor
    lambda text: text.replace("\n", "\r\n"),
    lambda text: "\ufeff" + text,
    lambda text: text.replace("00:00:", "00:"),  # hours may be left out
    lambda text: text.replace(" align:start position:0%", ""),
    lambda text: transcripts.WORD_TIME.sub("", text),  # converted by another program
])
def test_other_ways_of_saving_the_same_captions(change):
    flat = " ".join(transcripts._parse_vtt(change(rolling_captions(FACTS))).split())
    assert [f for f in FACTS if flat.count(f) != 1] == []


def test_captions_written_by_hand_in_full():
    text = transcripts._parse_vtt("""WEBVTT - Compressor basics
Kind: captions

STYLE
::cue { color: lime }

NOTE
This comment is for translators
and has two lines

1
00:01.000 --> 00:04.000 line:90%
<v Ana>NOTE the ratio: 4:1 &amp; a <i>slow</i> attack.</v>
Threshold &lt; -20 dB, then press <Enter>.

intro-2
01:00:04.000 --> 01:00:06.000
[peak at 3 kHz]
2
(Music)
""")
    assert text == "Ana: NOTE the ratio: 4:1 & a slow attack. Threshold < -20 dB, then press <Enter>. [peak at 3 kHz] 2"


def test_long_captions_become_paragraphs_at_the_ends_of_lines():
    said = [f"word{n} and some more words to fill this line up" for n in range(60)]
    paragraphs = transcripts._parse_vtt(rolling_captions(said)).split("\n\n")
    assert " ".join(paragraphs) == " ".join(said)
    assert all(60 <= len(p.split()) <= 130 for p in paragraphs[:-1])


def test_every_line_knows_when_it_was_said():
    spoken = transcripts._spoken_lines(rolling_captions(FACTS))
    assert spoken == [(n * 3.0, fact) for n, fact in enumerate(FACTS)]


# ── yt-dlp calls ─────────────────────────────────────────────────────────────

class FakeYtDlp:
    """Writes the caption files that yt-dlp would, for the options it is given."""

    def __init__(self, human: str | None, automatic: str | None) -> None:
        self.human, self.automatic = human, automatic
        self.commands: list[list[str]] = []

    def __call__(self, command, **kwargs):
        self.commands.append(command)
        folder = command[command.index("-o") + 1].rsplit("/", 1)[0]
        # yt-dlp gives both kinds the same name and prefers the human one
        captions = self.human if "--write-subs" in command else None
        if captions is None and "--write-auto-subs" in command:
            captions = self.automatic
        if captions is not None:
            with open(f"{folder}/abc.en.vtt", "w", encoding="utf-8") as f:
                f.write(captions)
        return subprocess.CompletedProcess(command, 0, "", "")


@pytest.fixture
def collect(tmp_path, monkeypatch):
    """Run the caption collector on one video and return its output folder."""

    def run(yt_dlp, title="Compressor basics", wanted=None, options=(), ids=("abc",), encoding="utf-8"):
        monkeypatch.setattr(yt_fetch_metadata.subprocess, "run", yt_dlp)
        (tmp_path / "list.json").write_text(json.dumps([{
            "title": title, "id": id, "url": f"https://www.youtube.com/watch?v={id}",
            "channel": "Studio", "upload_date": "20260102",
        } for id in ids], ensure_ascii=False), encoding="utf-8")
        (tmp_path / "titles.txt").write_text((wanted or title) + "\n", encoding=encoding)
        out = tmp_path / "out"
        monkeypatch.setattr("sys.argv", [
            "yt_fetch_transcripts.py", "--metadata", str(tmp_path / "list.json"),
            "--titles", str(tmp_path / "titles.txt"), "--out", str(out), *options,
        ])
        transcripts.main()
        return out

    return run


def test_a_video_is_saved_with_its_details(collect):
    out = collect(FakeYtDlp(human_captions(FACTS), None))
    text = (out / "compressor_basics.md").read_text(encoding="utf-8")
    assert "https://www.youtube.com/watch?v=abc" in text
    assert "2026-01-02" in text
    assert FACTS[-1] in text


def test_the_moments_are_saved_too(collect):
    out = collect(FakeYtDlp(None, rolling_captions(FACTS)))
    saved = json.loads((out / "compressor_basics.captions.json").read_text(encoding="utf-8"))
    assert saved["lines"][7] == [21.0, FACTS[7]]


def test_a_video_has_a_title_file(collect):
    out = collect(FakeYtDlp(human_captions(FACTS), None))
    meta = json.loads((out / "compressor_basics.meta.json").read_text(encoding="utf-8"))
    assert meta["title"] == "Compressor basics"
    assert meta["url"] == "https://www.youtube.com/watch?v=abc"


def test_no_auto_subs_skips_automatic_captions(collect):
    yt_dlp = FakeYtDlp(None, rolling_captions(FACTS))
    out = collect(yt_dlp, options=["--no-auto-subs"])
    assert "--write-auto-subs" not in yt_dlp.commands[0]
    assert list(out.glob("*.md")) == []


def test_a_title_with_accents_is_matched(collect):
    title = "Beyoncé à la française: crème de la mix"
    out = collect(FakeYtDlp(human_captions(FACTS), None), title=title)
    assert len(list(out.glob("*.md"))) == 1


def test_the_documented_list_command_writes_its_file(tmp_path, monkeypatch, capsys):
    video = json.dumps({"title": "Compressor basics", "id": "abc"})
    monkeypatch.setattr(
        yt_fetch_metadata.subprocess, "run",
        lambda command, **kwargs: subprocess.CompletedProcess(command, 0, video, ""),
    )
    out = tmp_path / "list.json"
    monkeypatch.setattr("sys.argv", [
        "yt_fetch_metadata.py", "--channel", "https://www.youtube.com/@studio/videos",
        "--out", str(out), "--print-titles",
    ])
    yt_fetch_metadata.main()
    assert "Compressor basics" in capsys.readouterr().out
    assert json.loads(out.read_text(encoding="utf-8"))[0]["id"] == "abc"


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "utf-16", "cp1252"])
def test_the_title_list_may_be_saved_in_any_usual_way(collect, encoding):
    """PowerShell 5 saves "> titles.txt" as UTF-16."""
    out = collect(FakeYtDlp(human_captions(FACTS), None), title="#1 Crème de la mix", encoding=encoding)
    assert len(list(out.glob("*.md"))) == 1


def test_videos_with_the_same_title_or_none_are_all_kept(collect):
    assert len(list(collect(FakeYtDlp(human_captions(FACTS), None), ids=("a1", "b2")).glob("*.md"))) == 2


def test_written_captions_win_over_automatic_ones(collect):
    out = collect(FakeYtDlp(human_captions(FACTS), rolling_captions(["wrong words"] * 40)))
    assert "wrong words" not in next(out.glob("*.md")).read_text(encoding="utf-8")


def test_a_failing_yt_dlp_is_quoted(collect, capsys):
    def refused(command, **kwargs):
        return subprocess.CompletedProcess(command, 1, "", "WARNING: x\nERROR: [youtube] abc: Sign in to confirm")

    collect(refused)
    assert "✗ ERROR: [youtube] abc: Sign in to confirm" in capsys.readouterr().out


def test_a_missing_yt_dlp_is_explained(collect):
    def missing(command, **kwargs):
        raise FileNotFoundError(command[0])

    with pytest.raises(SystemExit, match="uv tool install yt-dlp"):
        collect(missing)
