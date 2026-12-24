"""
yt_fetch_transcripts.py
Matches a curated list of video titles against a metadata JSON,
downloads transcripts via yt-dlp, cleans the VTT format, and
outputs markdown files ready for the ingest pipeline.

Usage:
    uv run python yt_fetch_transcripts.py \\
        --metadata ableton.json \\
        --titles ableton_curated.txt \\
        --out data/raw/ableton_yt

    uv run python yt_fetch_transcripts.py \\
        --metadata ableton.json \\
        --titles ableton_curated.txt \\
        --out data/raw/ableton_yt \\
        --resume

Flags:
    --resume        Skip videos that already have output files
    --threshold     Fuzzy match threshold 0-100 (default: 90)
    --no-auto-subs  Only use manually uploaded captions, skip auto-generated
"""

import argparse
import difflib
import html
import json
import re
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from app import offline
from app.collecting import read_text, save_document
from config.settings import RAW_DIR
from yt_fetch_metadata import run_yt_dlp


# ── captions ───────────────────────────────────────────────────────────────────

STAMP = r"((?:\d+:)?\d{1,2}:\d{2}[.,]\d{3})"
TIMES = re.compile(rf"^[ \t]*{STAMP}[ \t]+-->[ \t]+{STAMP}", re.MULTILINE)
WORD_TIME = re.compile(r"<(?:\d+:)?\d{1,2}:\d{2}\.\d{3}>")
SPEAKER = re.compile(r"<v(?:\.[^\s>]*)?\s+([^>]+)>")
MARKUP = re.compile(r"</?(?:c|i|b|u|v|lang|ruby|rt)(?:[.\s][^>]*)?>|" + WORD_TIME.pattern)
NOT_SPEECH = re.compile(r"[\[(](?:music|applause|laughter)[\])]", re.IGNORECASE)


def _seconds(stamp: str) -> float:
    total = 0.0
    for part in stamp.replace(",", ".").split(":"):
        total = total * 60 + float(part)
    return total


def _clean(line: str) -> str:
    """One caption line without its markup. A named speaker is kept."""
    line = SPEAKER.sub(r"\1: ", line)
    return " ".join(html.unescape(MARKUP.sub("", line)).split())


def _read_cues(vtt_text: str) -> list[tuple[float, list[str]]]:
    """
    Every cue as its start time and its lines. An empty line at the top of the
    screen is kept as "", because it shows that nothing was carried over.

    A cue lasts until the next one begins. Ending it at a blank line would
    lose text, because YouTube's own files put a line with one space inside a
    cue, and editors that trim files turn that into a blank line.
    """
    cues: list[tuple[float, list[str]]] = []
    lines = vtt_text.lstrip("\ufeff").splitlines()
    comment = False
    for i, line in enumerate(lines):
        after_blank = i == 0 or not lines[i - 1]
        if times := TIMES.match(line):
            cues.append((_seconds(times[1]), []))
            comment = False
        elif after_blank and re.match(r"(NOTE|STYLE|REGION)(\s|$)", line):
            comment = True
        elif not line.strip():
            comment = False
            if cues and not cues[-1][1]:
                cues[-1][1].append("")
        elif not cues or comment:
            continue  # the header, or a comment
        elif after_blank and i + 1 < len(lines) and TIMES.match(lines[i + 1]):
            continue  # the name or number of the next cue
        elif text := _clean(line):
            cues[-1][1].append(text)
    return cues


def _repeated(before: list[str], now: list[str]) -> int:
    """How many lines at the start of a cue were already on the screen."""
    return next((n for n in range(min(len(before), len(now)), 0, -1) if before[-n:] == now[:n]), 0)


def _spoken_lines(vtt_text: str) -> list[tuple[float, str]]:
    """
    Every line of the captions once, with the second it appears at.

    Automatic captions roll up the screen: each cue shows the line before
    again above the new one, so only what is new counts. Captions that a
    person wrote don't roll, and there two equal lines are both real.
    """
    cues = _read_cues(vtt_text)
    pairs = list(zip(cues, cues[1:], strict=False))
    carried = sum(bool(_repeated(before[1], now[1])) for before, now in pairs)
    rolling = (
        bool(WORD_TIME.search(vtt_text))
        # YouTube repeats each finished line in a cue that lasts 10 ms
        or any(_seconds(end) - _seconds(start) < 0.02 for start, end in TIMES.findall(vtt_text))
        or (len(pairs) >= 4 and carried > len(pairs) / 2)
    )

    spoken: list[tuple[float, str]] = []
    on_screen: list[str] = []
    for start, lines in cues:
        new = lines[_repeated(on_screen, lines):] if rolling else lines
        spoken += [(start, line) for line in new if line and not NOT_SPEECH.fullmatch(line)]
        on_screen = [line for i, line in enumerate(lines) if any(lines[i:])] or on_screen
    return spoken


def _paragraphs(spoken: list[tuple[float, str]]) -> str:
    """
    Join lines into paragraphs, at the end of a sentence where there is one.
    Automatic captions often have no punctuation, so a long paragraph also
    ends at the end of a line.
    """
    paragraphs, words = [[]], 0
    for _, line in spoken:
        if words >= 120 or (words >= 60 and paragraphs[-1][-1].endswith((".", "!", "?"))):
            paragraphs.append([])
            words = 0
        paragraphs[-1].append(line)
        words += len(line.split())
    return "\n\n".join(" ".join(paragraph) for paragraph in paragraphs)


def _parse_vtt(vtt_text: str) -> str:
    """Turn a WebVTT caption file into plain text."""
    return _paragraphs(_spoken_lines(vtt_text))


# ── title matching ─────────────────────────────────────────────────────────────

def _normalize(title: str) -> str:
    """Normalize a title for fuzzy matching."""
    title = title.lower().strip()
    title = re.sub(r"[^\w\s]", " ", title)
    title = re.sub(r"\s+", " ", title)
    return title.strip()


def _match_titles(
    curated: list[str],
    metadata: list[dict],
    threshold: int = 90,
) -> tuple[list[dict], list[str]]:
    """
    Fuzzy match curated titles against metadata. Returns the videos, each one
    once, and the titles that match none. Videos that share a title all count.
    """
    by_title: dict[str, list[dict]] = {}
    for video in metadata:
        by_title.setdefault(_normalize(video["title"]), []).append(video)

    matched: dict[str, dict] = {}
    unmatched = []
    for title in curated:
        norm = _normalize(title)
        if not norm:
            continue
        close = [norm] if norm in by_title else \
            difflib.get_close_matches(norm, by_title, n=1, cutoff=threshold / 100)
        if close:
            matched.update({video["id"]: video for video in by_title[close[0]]})
        else:
            unmatched.append(title)

    return list(matched.values()), unmatched


# ── transcript download ────────────────────────────────────────────────────────

# What to ask yt-dlp for, best first. Captions in any kind of English that a
# person wrote come before automatic ones. "en-orig" is the track as spoken.
# YouTube refuses most requests for automatic translations.
WRITTEN = ["--write-subs", "--sub-langs", "en.*"]
AUTOMATIC = ["--write-auto-subs", "--sub-langs", "en-orig,en"]


def _download_transcript(video_id: str, automatic: bool = True) -> list[tuple[float, str]]:
    """
    Download the captions of a YouTube video via yt-dlp.
    Returns each line with its second, or nothing if there are no captions.
    Raises RuntimeError with yt-dlp's own words when it fails.
    """
    problem = ""
    for wanted in [WRITTEN, AUTOMATIC] if automatic else [WRITTEN]:
        with tempfile.TemporaryDirectory() as tmpdir:
            result = run_yt_dlp([
                "--skip-download", "--no-warnings", *wanted, "--sub-format", "vtt", "--convert-subs", "vtt",
                "-o", f"{tmpdir}/%(id)s.%(ext)s", f"https://www.youtube.com/watch?v={video_id}",
            ])
            files = sorted(Path(tmpdir).glob("*.vtt"), key=lambda file: ("orig" not in file.name, len(file.name)))
            for file in files:
                if spoken := _spoken_lines(file.read_text(encoding="utf-8", errors="replace")):
                    return spoken
            if result.returncode != 0:
                problem = ((result.stderr or "").strip().splitlines() or ["yt-dlp failed without saying why"])[-1]
    if problem:
        raise RuntimeError(problem)
    return []


# ── main ───────────────────────────────────────────────────────────────────────

def _slugify(text: str) -> str:
    text = re.sub(r"[^\w\-]", "_", str(text))
    return re.sub(r"_+", "_", text).strip("_").lower()[:80]


def save_video(video: dict, spoken: list[tuple[float, str]], out_file: Path) -> None:
    """Save what is said in a video, with when each line was said, so that an answer can link to the moment."""
    channel  = video.get("channel", "")
    date     = video.get("upload_date", "")
    date_fmt = f"{date[:4]}-{date[4:6]}-{date[6:]}" if len(date) == 8 else date

    md = f"""# {video['title']}

<!-- source: {video['url']} -->
<!-- source_type: youtube_transcript -->
<!-- channel: {channel} -->
<!-- upload_date: {date_fmt} -->
<!-- video_id: {video['id']} -->

{_paragraphs(spoken)}
"""
    times = {"url": video["url"], "lines": spoken}
    out_file.with_name(f"{out_file.stem}.captions.json").write_text(json.dumps(times, ensure_ascii=False), encoding="utf-8")
    save_document(
        out_file, md, title=video["title"], url=video["url"], source_type="youtube_transcript",
        channel=channel, date=date_fmt, video_id=video["id"],
    )


def main():
    parser = argparse.ArgumentParser(description="Download transcripts for curated YouTube videos")
    parser.add_argument("--metadata",  required=True, help="Metadata JSON from yt_fetch_metadata.py")
    parser.add_argument("--titles",    required=True, help="Curated titles file (one title per line)")
    parser.add_argument("--out",       default=None,  help="Output directory (default: data/raw/yt_<channel>)")
    parser.add_argument("--resume",    action="store_true", help="Skip videos already downloaded")
    parser.add_argument("--threshold", type=int, default=90, help="Fuzzy match threshold 0-100 (default: 90)")
    parser.add_argument("--no-auto-subs", action="store_true", help="Skip auto-generated captions")
    parser.add_argument("--dry-run",   action="store_true", help="Show matches without downloading")
    args = parser.parse_args()

    # load inputs
    metadata_path = Path(args.metadata)
    titles_path   = Path(args.titles)

    if not metadata_path.exists():
        print(f"ERROR: metadata file not found: {metadata_path}")
        sys.exit(1)
    if not titles_path.exists():
        print(f"ERROR: titles file not found: {titles_path}")
        sys.exit(1)

    metadata = json.loads(read_text(metadata_path))
    curated  = [line.strip() for line in read_text(titles_path).splitlines()
                if line.strip() and not line.startswith("# ")]

    print(f"Curated titles:  {len(curated)}")
    print(f"Channel videos:  {len(metadata)}")
    print(f"Match threshold: {args.threshold}%")

    # match titles
    matched, unmatched = _match_titles(curated, metadata, threshold=args.threshold)
    print(f"\nMatched:   {len(matched)}")
    print(f"Unmatched: {len(unmatched)}")

    if unmatched:
        print("\nUnmatched titles (not found in channel metadata):")
        for t in unmatched[:20]:
            print(f"  ✗ {t}")
        if len(unmatched) > 20:
            print(f"  ... and {len(unmatched) - 20} more")

    if args.dry_run:
        print("\nMatched videos:")
        for video in matched[:20]:
            print(f"  ✓ {video['title']} [{video['id']}]")
        if len(matched) > 20:
            print(f"  ... and {len(matched) - 20} more")
        return

    # output directory
    if args.out:
        out_dir = Path(args.out)
    else:
        channel = metadata[0].get("channel", "youtube") if metadata else "youtube"
        out_dir = RAW_DIR / f"yt_{_slugify(channel)}"

    out_dir.mkdir(parents=True, exist_ok=True)
    print(f"\nOutput: {out_dir}")
    print(f"Downloading {len(matched)} transcripts...\n")

    saved   = 0
    skipped = 0
    failed  = 0

    names = [_slugify(video["title"]) for video in matched]
    for i, (video, slug) in enumerate(zip(matched, names, strict=True), 1):
        if not slug or names.count(slug) > 1:  # no usable title, or two videos that share one
            slug = f"{slug}_{video['id']}".strip("_")
        out_file = out_dir / f"{slug}.md"

        if args.resume and out_file.exists():
            print(f"[{i}/{len(matched)}] ↷ {video['title'][:60]}")
            skipped += 1
            continue

        print(f"[{i}/{len(matched)}] {video['title'][:60]}", end=" ... ", flush=True)

        try:
            spoken = _download_transcript(video["id"], automatic=not args.no_auto_subs)
        except RuntimeError as error:
            print(f"✗ {error}")
            failed += 1
            continue
        transcript = _paragraphs(spoken)
        word_count = len(transcript.split())
        if word_count < 50:
            print(f"✗ only {word_count} words, skipped" if word_count else "✗ no English captions")
            failed += 1
            continue

        print(f"✓ {word_count} words")

        save_video(video, spoken, out_file)
        saved += 1

    print(f"\n{'─'*60}")
    print(f"Done. Saved: {saved}  Skipped: {skipped}  Without a transcript: {failed}")
    if saved > 0:
        corpus_name = out_dir.name
        print("\nNext step:")
        print(f"  uv run python -m app.ingest --corpus {corpus_name}")


if __name__ == "__main__":
    offline.needs_the_internet("The caption collector")
    main()