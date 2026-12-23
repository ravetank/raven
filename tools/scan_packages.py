"""Check every locked package for known vulnerabilities.

    uv run python tools/scan_packages.py            # fails on anything new
    uv run python tools/scan_packages.py --refresh  # rewrite the ids of accepted packages

Issues with no safe update yet are listed, with a reason, in
tools/accepted_vulnerabilities.toml. Anything else fails the check. So does an
accepted entry that no longer applies, which keeps the list honest.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ACCEPTED = ROOT / "tools" / "accepted_vulnerabilities.toml"


def locked_requirements() -> str:
    listed = subprocess.run(
        ["uv", "export", "--frozen", "--all-groups", "--no-emit-project", "--no-hashes", "--no-annotate"],
        cwd=ROOT, check=True, capture_output=True, text=True, encoding="utf-8",
    ).stdout
    # Drop the platform conditions, so Windows and Linux are both covered from
    # either one, and the build tag on torch (2.6.0+cu124), which advisories
    # don't carry.
    pins = {}
    for line in listed.splitlines():
        found = re.match(r"([A-Za-z0-9._-]+)==([^\s;+]+)", line)
        if found:
            pins.setdefault(found[0], None)
    return "\n".join(pins) + "\n"


def scan(requirements: str) -> dict[str, dict]:
    """Return {package: {"version": ..., "ids": {...}}} for affected packages."""
    affected: dict[str, dict] = {}
    # A package can be locked twice, once per Python version. pip-audit reads
    # one version of each at a time.
    rounds: list[dict[str, str]] = []
    for pin in requirements.split():
        name = pin.split("==")[0]
        for batch in rounds:
            if name not in batch:
                batch[name] = pin
                break
        else:
            rounds.append({name: pin})
    checked = 0
    for batch in rounds:
        path = ROOT / ".scan-requirements.txt"
        path.write_text("\n".join(batch.values()) + "\n", encoding="utf-8")
        try:
            done = subprocess.run(
                [sys.executable, "-m", "pip_audit", "-r", str(path), "--no-deps", "--disable-pip",
                 "--format", "json", "--progress-spinner", "off"],
                cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
            )
        finally:
            path.unlink(missing_ok=True)
        if not done.stdout.strip():
            sys.exit(f"The scan itself failed:\n{done.stderr}")
        for package in json.loads(done.stdout)["dependencies"]:
            if "skip_reason" in package:
                sys.exit(f"{package['name']} could not be checked: {package['skip_reason']}")
            checked += 1
            for issue in package["vulns"]:
                names = [issue["id"], *issue["aliases"]]
                name = next((n for n in names if n.startswith("CVE-")), min(names))
                entry = affected.setdefault(package["name"], {"version": package["version"], "ids": set()})
                entry["ids"].add(name)
    print(f"Checked {checked} locked packages.")
    return affected


def load_accepted() -> list[dict]:
    return tomllib.loads(ACCEPTED.read_text(encoding="utf-8")).get("accepted", [])


def write_accepted(entries: list[dict], affected: dict[str, dict]) -> None:
    text = ACCEPTED.read_text(encoding="utf-8").split("[[accepted]]")[0].rstrip() + "\n"
    for entry in entries:
        ids = sorted(affected.get(entry["package"], {"ids": ()})["ids"])
        if not ids:
            continue
        listed = "".join(f'    "{name}",\n' for name in ids)
        text += (
            f'\n[[accepted]]\npackage = "{entry["package"]}"\nuntil = "{entry["until"]}"\n'
            f'reason = "{entry["reason"]}"\nids = [\n{listed}]\n'
        )
    ACCEPTED.write_text(text, encoding="utf-8", newline="\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--refresh", action="store_true", help="rewrite the ids of packages already accepted")
    options = parser.parse_args()

    accepted = load_accepted()
    affected = scan(locked_requirements())
    if options.refresh:
        write_accepted(accepted, affected)
        accepted = load_accepted()

    allowed = {entry["package"]: set(entry["ids"]) for entry in accepted}
    failed = False
    for name, found in sorted(affected.items()):
        new = found["ids"] - allowed.get(name, set())
        if new:
            failed = True
            print(f"NEW   {name} {found['version']}: {', '.join(sorted(new))}")
    for name, ids in sorted(allowed.items()):
        gone = ids - affected.get(name, {"ids": set()})["ids"]
        if gone:
            failed = True
            print(f"STALE {name}: {', '.join(sorted(gone))} no longer applies. Run with --refresh.")
    for entry in accepted:
        print(f"Accepted until {entry['until']}: {entry['package']}, {len(entry['ids'])} issues. {entry['reason']}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
