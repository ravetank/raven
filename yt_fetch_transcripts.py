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
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config.settings import RAW_DIR


# ── VTT cleaning ───────────────────────────────────────────────────────────────

def _parse_vtt(vtt_text: str) -> str:
    """
    Convert YouTube VTT captions to clean plain text.
    
    YouTube auto-captions are highly repetitive — each caption block
    contains a progressive update of the current sentence, so you get:
      "This is"
      "This is the"  
      "This is the first"
      "This is the first word"
    
    Strategy: extract all caption lines, deduplicate overlapping fragments
    using a sliding window, then join into clean paragraphs.
    """
    lines = vtt_text.splitlines()
    raw_captions = []

    i = 0
    while i < len(lines):
        line = lines[i].strip()
        # skip header, blank lines, NOTE blocks, timestamp-only lines
        if not line or line.startswith("WEBVTT") or line.startswith("NOTE") \
                or line.startswith("Kind:") or line.startswith("Language:"):
            i += 1
            continue

        # timestamp line: 00:00:01.234 --> 00:00:03.456
        if re.match(r"^\d{2}:\d{2}:\d{2}[\.,]\d{3}\s+-->\s+", line):
            i += 1
            text_lines = []
            while i < len(lines) and lines[i].strip():
                text = lines[i].strip()
                # strip inline VTT tags like <c>, </c>, <00:00:01.234>
                text = re.sub(r"<[^>]+>", "", text)
                text = text.strip()
                if text:
                    text_lines.append(text)
                i += 1
            if text_lines:
                raw_captions.append(" ".join(text_lines))
            continue

        i += 1

    if not raw_captions:
        return ""

    # deduplicate: YouTube sends the same text repeatedly as it builds up
    # keep a caption only if it adds new content beyond the previous one
    deduped = []
    prev = ""
    for caption in raw_captions:
        caption = caption.strip()
        if not caption:
            continue
        # if this caption starts with the end of the previous one, it's a continuation
        # if it's completely new, it's a new sentence
        if caption == prev:
            continue
        # check if prev ends with the beginning of caption (overlap)
        overlap = False
        if prev:
            # find the longest suffix of prev that is a prefix of caption
            for length in range(min(len(prev), len(caption), 60), 5, -1):
                if prev.endswith(caption[:length]):
                    overlap = True
                    break
        if overlap:
            # replace previous entry with the more complete version
            if deduped:
                deduped[-1] = caption
            else:
                deduped.append(caption)
        else:
            deduped.append(caption)
        prev = caption

    # join into paragraphs — insert paragraph break when there's a natural sentence end
    text = ""
    for i, line in enumerate(deduped):
        text += line
        # add paragraph break after sentence-ending punctuation followed by capital letter
        if i + 1 < len(deduped):
            next_line = deduped[i + 1]
            if line.endswith((".", "!", "?")) and next_line and next_line[0].isupper():
                text += "\n\n"
            else:
                text += " "

    # clean up whitespace
    text = re.sub(r" {2,}", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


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
) -> list[tuple[str, dict]]:
    """
    Fuzzy match curated titles against metadata.
    Returns list of (curated_title, video_dict) for matches above threshold.
    """
    matched   = []
    unmatched = []

    meta_normalized = {_normalize(v["title"]): v for v in metadata}
    meta_titles     = list(meta_normalized.keys())

    for title in curated:
        norm = _normalize(title)
        if not norm:
            continue

        # try exact match first
        if norm in meta_normalized:
            matched.append((title, meta_normalized[norm]))
            continue

        # fuzzy match
        close = difflib.get_close_matches(norm, meta_titles, n=1, cutoff=threshold / 100)
        if close:
            matched.append((title, meta_normalized[close[0]]))
        else:
            unmatched.append(title)

    return matched, unmatched


# ── transcript download ────────────────────────────────────────────────────────

def _download_transcript(video_id: str, prefer_manual: bool = True) -> str | None:
    """
    Download transcript for a YouTube video via yt-dlp.
    Returns cleaned plain text or None if no transcript available.
    Prefers manual captions over auto-generated.
    """
    url = f"https://www.youtube.com/watch?v={video_id}"

    with tempfile.TemporaryDirectory() as tmpdir:
        cmd = [
            "yt-dlp",
            "--skip-download",
            "--no-warnings",
            "--convert-subs", "vtt",
            "-o", f"{tmpdir}/%(id)s.%(ext)s",
        ]

        if prefer_manual:
            # try manual subs first, fall back to auto
            cmd += ["--write-subs", "--write-auto-subs", "--sub-langs", "en"]
        else:
            cmd += ["--write-auto-subs", "--sub-langs", "en"]

        cmd.append(url)

        result = subprocess.run(cmd, capture_output=True, text=True)

        # find the VTT file
        vtt_files = list(Path(tmpdir).glob("*.vtt"))
        if not vtt_files:
            return None

        # prefer manual captions (no 'auto' in filename)
        manual = [f for f in vtt_files if "auto" not in f.name.lower()]
        vtt_file = manual[0] if manual else vtt_files[0]

        vtt_text = vtt_file.read_text(encoding="utf-8", errors="replace")
        return _parse_vtt(vtt_text)


# ── main ───────────────────────────────────────────────────────────────────────

def _slugify(text: str) -> str:
    text = re.sub(r"[^\w\-]", "_", str(text))
    return re.sub(r"_+", "_", text).strip("_").lower()[:80]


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

    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    curated  = [l.strip() for l in titles_path.read_text(encoding="latin-1").splitlines()
                if l.strip() and not l.startswith("#")]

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
        for title, video in matched[:20]:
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

    for i, (title, video) in enumerate(matched, 1):
        slug     = _slugify(video["title"])
        out_file = out_dir / f"{slug}.md"

        if args.resume and out_file.exists():
            print(f"[{i}/{len(matched)}] ↷ {video['title'][:60]}")
            skipped += 1
            continue

        print(f"[{i}/{len(matched)}] {video['title'][:60]}", end=" ... ", flush=True)

        transcript = _download_transcript(
            video["id"],
            prefer_manual=not args.no_auto_subs,
        )

        if not transcript or len(transcript.split()) < 50:
            print("✗ no transcript")
            failed += 1
            continue

        word_count = len(transcript.split())
        print(f"✓ {word_count} words")

        # build markdown with metadata header
        channel    = video.get("channel", "")
        date       = video.get("upload_date", "")
        date_fmt   = f"{date[:4]}-{date[4:6]}-{date[6:]}" if len(date) == 8 else date

        md = f"""# {video['title']}

<!-- source: {video['url']} -->
<!-- source_type: youtube_transcript -->
<!-- channel: {channel} -->
<!-- upload_date: {date_fmt} -->
<!-- video_id: {video['id']} -->

{transcript}
"""
        out_file.write_text(md, encoding="utf-8")
        saved += 1

    print(f"\n{'─'*60}")
    print(f"Done. Saved: {saved}  Skipped: {skipped}  Failed (no transcript): {failed}")
    if saved > 0:
        corpus_name = out_dir.name
        print(f"\nNext step:")
        print(f"  uv run python -m app.ingest --corpus {corpus_name}")


if __name__ == "__main__":
    main()