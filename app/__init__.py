import sys

from app import offline

for _stream in (sys.stdout, sys.stderr):  # Windows writes to a file or another program in an encoding that has no ✓ and stops there
    if (getattr(_stream, "encoding", None) or "utf-8").lower().replace("-", "") != "utf8" and hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")

offline.begin()
