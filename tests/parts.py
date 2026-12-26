"""Shares the test files out, so that GitHub can run them side by side.

`pytest --part 2/3` runs the second of three shares. Together the shares hold every file once.
"""

from __future__ import annotations

# Seconds that the slow files took on GitHub's Windows computers. Any other counts as QUICK. A
# number that is out of date makes the shares uneven, and never loses a test.
SLOW = {"test_controls": 171, "test_research_review": 104, "test_reading": 96, "test_benchmark": 90, "test_adding": 61, "test_guard": 57, "test_installed": 56,
        "test_videos": 54, "test_assistants": 53, "test_chat_api": 50, "test_access": 46, "test_facts": 43, "test_reranker": 31, "test_ingest": 30}
QUICK = 12


def share(names: list[str], of: int) -> list[list[str]]:
    """The slowest file first, each to the share that has the least so far."""
    shares, seconds = [[] for _ in range(of)], [0] * of
    for name in sorted(set(names), key=lambda name: (-SLOW.get(name, QUICK), name)):
        least = seconds.index(min(seconds))
        shares[least].append(name)
        seconds[least] += SLOW.get(name, QUICK)
    return shares


def wanted(text: str) -> tuple[int, int]:
    """The share and the number of shares in words such as "2/3"."""
    which, _, of = text.partition("/")
    if not (which.isdigit() and of.isdigit() and 1 <= int(which) <= int(of)):
        raise ValueError(f"--part takes words such as 2/3, and not {text}")
    return int(which), int(of)
