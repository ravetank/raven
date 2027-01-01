"""Check that every installed package may be shipped with Proofcrow, sold or free.

    uv run python tools/check_licences.py          # fails on a licence that isn't on the list
    uv run python tools/check_licences.py --list   # also prints every package with its licence

A licence is accepted when it asks for no more than a notice, or, for MPL-2.0,
for sharing changes to the package's own files. A licence that would reach
Proofcrow's own code, such as the GPL or AGPL, fails the check.
"""

from __future__ import annotations

import argparse
import re
import sys
from importlib.metadata import distributions

# Every name that packages use for a licence that is fine, in small letters.
ACCEPTED = {
    "0bsd", "3-clause bsd", "academic free", "apache", "apache 2.0", "apache software", "apache, version 2.0",
    "apache-2.0", "apache-2.0 with llvm-exception", "apache2.0", "bsd", "bsd-2-clause", "bsd-3-clause", "bsl-1.0",
    "cc0-1.0", "cdla-permissive-2.0", "cnri-python", "isc", "mit", "mit-0", "mit-cmu", "mozilla public 2.0", "mpl-2.0", "osi approved", "psf-2.0",
    "python software foundation", "unicode-3.0", "zlib",
    # Not open source. The CUDA libraries may be shipped inside another program (CUDA EULA, attachment A).
    # cuDNN and NVSHMEM have terms of their own, to be read before an installer holds them.
    "licenseref-nvidia-proprietary",
    # The list of open source parts inside PDFium: BSD, MIT, Apache, FreeType, IJG, libtiff and ICU.
    "licenseref-pdfiumthirdparty", "dependency licenses",
}


def licence_of(package) -> str:
    if package.name.lower().startswith(("nvidia-", "cuda-toolkit")):  # each names it in another way
        return "LicenseRef-NVIDIA-Proprietary"
    notes = package.metadata
    named = [c.split(" :: ")[-1] for c in notes.get_all("Classifier") or [] if c.startswith("License ::")]
    return (
        notes.get("License-Expression") or "; ".join(named) or (notes.get("License") or "").split("\n")[0].strip()
        or "none given"
    )


def is_accepted(licence: str) -> bool:
    """
    Whether every part of a licence is fine. That includes the parts a package
    offers a choice between, so a package under "MIT OR GPL" is looked at by hand.
    """
    # "MIT License; Academic Free License (AFL)" and "MPL-2.0 AND (Apache-2.0 OR MIT)" are both in use.
    plain = re.sub(r"(?i) licen[cs]e\b| \([^() ]*( 2\.0)?\)(?=;|$)", "", licence)
    parts = [part.strip(" ()").lower() for part in re.split(r"\bAND\b|\bOR\b|[;,](?! [Vv]ersion)", plain)]
    return all(part in ACCEPTED for part in parts)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--list", action="store_true", help="print every package with its licence")
    args = parser.parse_args()

    found = {package.name: licence_of(package) for package in distributions() if package.name.lower() != "proofcrow"}
    if args.list:
        for name in sorted(found, key=str.lower):
            print(f"{name:40} {found[name]}")
    refused = {name: licence for name, licence in found.items() if not is_accepted(licence)}
    if refused:
        sys.exit("These packages have a licence that nobody has checked:\n" + "\n".join(
            f"  {name}: {licence}" for name, licence in sorted(refused.items())
        ))
    print(f"All {len(found)} packages may be shipped with Proofcrow.")


if __name__ == "__main__":
    main()
