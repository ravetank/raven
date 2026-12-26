"""Shares the test files out, so that GitHub can run them side by side.

`pytest --part 2/3` runs the second of three shares. Together the shares hold every file once.
"""

from __future__ import annotations

# Seconds that the slow files took on GitHub's Windows computers. Any other counts as QUICK. A
# number that is out of date makes the shares uneven, and never loses a test.
SLOW = {"test_controls": 189, "test_research_review": 97, "test_rebuilds": 96, "test_chat_api": 78, "test_benchmark": 68, "test_app": 61, "test_model_servers": 57,
        "test_viewer": 54, "test_checker": 47, "test_adding": 46, "test_access": 45, "test_failures": 43, "test_guided": 31, "test_research": 31,
        "test_research_web": 30, "test_installed": 30, "test_guard": 28, "test_explore": 26, "test_tuning": 25, "test_commands": 23, "test_citations": 22,
        "test_connecting": 22, "test_facts": 21, "test_assistants": 20, "test_sources": 19}
QUICK = 5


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
