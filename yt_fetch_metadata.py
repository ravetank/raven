"""
yt_fetch_metadata.py
Fetches all video metadata from a YouTube channel or playlist via yt-dlp.
Outputs a JSON file with title, video ID, URL, description, and upload date.

Usage:
    uv run python yt_fetch_metadata.py --channel "https://www.youtube.com/@Ableton/videos" --out ableton.json
    uv run python yt_fetch_metadata.py --channel "https://www.youtube.com/@Ableton/videos" --print-titles
    uv run python yt_fetch_metadata.py --channel "https://www.youtube.com/@Ableton/videos" --print-titles > ableton_all_titles.txt
"""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

from app import offline


def run_yt_dlp(options: list[str]) -> subprocess.CompletedProcess:
    try:
        # Its output is UTF-8 because of --encoding, whatever Windows would pick
        return subprocess.run(
            ["yt-dlp", "--encoding", "utf-8", *options],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
    except FileNotFoundError:
        sys.exit("ERROR: yt-dlp isn't installed, and Raven needs it for YouTube. How to get it: https://github.com/yt-dlp/yt-dlp/wiki/Installation")


def fetch_metadata(channel_url: str) -> list[dict]:
    """
    Run yt-dlp --flat-playlist -j to get all video metadata.
    Returns list of dicts with title, id, url, description, upload_date.
    """
    print(f"Fetching metadata from: {channel_url}", file=sys.stderr)
    print("This may take a minute for large channels...", file=sys.stderr)

    result = run_yt_dlp(["--flat-playlist", "-j", "--no-warnings", channel_url])

    if result.returncode != 0 and not result.stdout.strip():
        print(f"ERROR: yt-dlp failed: {result.stderr}", file=sys.stderr)
        sys.exit(1)

    videos = []
    for line in result.stdout.strip().splitlines():
        if not line.strip():
            continue
        try:
            data = json.loads(line)
            videos.append({
                "title":       data.get("title", ""),
                "id":          data.get("id", ""),
                "url":         f"https://www.youtube.com/watch?v={data.get('id', '')}",
                "description": (data.get("description") or "")[:500],
                "upload_date": data.get("upload_date", ""),
                "duration":    data.get("duration", 0),
                "channel":     data.get("channel") or data.get("uploader", ""),
            })
        except json.JSONDecodeError:
            continue

    print(f"Found {len(videos)} videos", file=sys.stderr)
    return videos


def main():
    parser = argparse.ArgumentParser(prog=os.environ.get("RAVEN_COMMAND"), description="List the videos of a YouTube channel or playlist, to choose from")
    parser.add_argument("--channel", required=True, help="YouTube channel or playlist URL")
    parser.add_argument("--out",     default=None,  help="Output JSON file path")
    parser.add_argument("--print-titles", action="store_true",
                        help="Print all titles to stdout (for piping to a file)")
    args = parser.parse_args()

    videos = fetch_metadata(args.channel)

    if args.print_titles:
        # Titles hold any character, which the Windows console encoding doesn't
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8")
        for v in videos:
            print(" ".join(v["title"].split()))
        if not args.out:
            return

    # default output filename from channel URL
    if args.out:
        out_path = Path(args.out)
    else:
        slug = args.channel.rstrip("/").split("/")[-1].lstrip("@")
        out_path = Path(f"{slug}_metadata.json")

    out_path.write_text(
        json.dumps(videos, indent=2, ensure_ascii=False),
        encoding="utf-8"
    )
    print(f"Saved {len(videos)} video records → {out_path}", file=sys.stderr)
    command = "raven videos"
    print(f"\nNext, keep the titles you want in a text file, one on each line, and run:\n"
          f"  {command} --metadata {out_path} --titles your_titles.txt --out NAME", file=sys.stderr)


if __name__ == "__main__":
    offline.needs_the_internet("The YouTube collector")
    main()