"""Write NOTICES.md: everything that Proofcrow is made of, whose it is, and under which licence.

    uv run python -m tools.notices           # after the lock file changed. Asks PyPI about packages that are new
    uv run python -m tools.notices --check   # says whether NOTICES.md fits the lock file, without the internet

It covers the packages of every computer that Proofcrow runs on, so also those for
graphics cards and for Windows, which aren't installed where this runs.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

import httpx

from tools.check_licences import is_accepted

ROOT = Path(__file__).resolve().parent.parent
PAGE = ROOT / "NOTICES.md"
BUILDS = ("cpu", "cu126", "cu132")
NVIDIA = "LicenseRef-NVIDIA-Proprietary"

# What a package says of itself on PyPI, where that isn't the name of a licence. Each was read in the package.
READ_BY_HAND: dict[str, str] = {}

MODELS = [  # name, what for, licence, where it is
    ("embeddinggemma-2:270m", "searches by meaning", "Apache-2.0", "https://ollama.com/library/embeddinggemma-2"),
    ("hindsight-ai/hs-rerank-1", "puts what was found in order", "MIT", "https://huggingface.co/hindsight-ai/hs-rerank-1"),
    ("Horizon-Labs/multilingual-reranker-small", "the same, when tuning finds it better", "Apache-2.0", "https://huggingface.co/Horizon-Labs/multilingual-reranker-small"),
    ("Horizon-Labs/multilingual-reranker-base", "the same, when tuning finds it better", "Apache-2.0", "https://huggingface.co/Horizon-Labs/multilingual-reranker-base"),
    ("Horizon-Labs/hallucination-guard-base", "checks answers", "Apache-2.0", "https://huggingface.co/Horizon-Labs/hallucination-guard-base"),
    ("docling-project/docling-layout-heron", "finds the parts of a page", "Apache-2.0", "https://huggingface.co/docling-project/docling-layout-heron"),
    ("docling-project/docling-models", "reads tables", "CDLA-Permissive-2.0 AND Apache-2.0", "https://huggingface.co/docling-project/docling-models"),
    ("PP-OCRv6, inside rapidocr", "reads scans", "Apache-2.0", "https://github.com/RapidAI/RapidOCR"),
    ("PaddlePaddle/PaddleOCR-VL-1.8", "reads difficult scans, with a graphics card", "Apache-2.0", "https://huggingface.co/PaddlePaddle/PaddleOCR-VL-1.8"),
    ("qwen3.8:27b", "answers, when setup finds no other model", "Apache-2.0", "https://huggingface.co/Qwen/Qwen3.8-27B"),
    ("qwen3.5:9b", "answers, when setup finds no other model", "Apache-2.0", "https://huggingface.co/Qwen/Qwen3.5-9B"),
    ("qwen3.5:4b", "answers, when setup finds no other model", "Apache-2.0", "https://huggingface.co/Qwen/Qwen3.5-4B"),
    ("qwen3.5:2b", "answers, when setup finds no other model", "Apache-2.0", "https://huggingface.co/Qwen/Qwen3.5-2B"),
]

HEAD = """\
# What Proofcrow is made of

Proofcrow stands on the work of the people below. This page is written by `tools/notices.py` from the locked list of packages, and a test sees to it that nothing is missing.

## In the download itself

**uv** {uv}, by Astral Software Inc., which fetches everything else. It may be used under the MIT licence or the Apache licence 2.0, and Proofcrow uses it under the first:

```
{mit}
```

The app's pages use three typefaces, whose licence, the SIL Open Font License 1.1, lies beside them in `app/web/fonts`: [Atkinson Hyperlegible Next](https://github.com/googlefonts/atkinson-hyperlegible-next) and [Atkinson Hyperlegible Mono](https://github.com/googlefonts/atkinson-hyperlegible-next-mono) by the Braille Institute, and [Bricolage Grotesque](https://github.com/ateliertriay/bricolage) by Mathieu Triay.

The app's window is made with [Tauri](https://tauri.app). Everything built into it is named with its licence in the file `window/licences.txt` of the installed version.

The Windows installer is made with [Inno Setup](https://jrsoftware.org) by Jordan Russell and Martijn Laan, and holds its setup program.

## Fetched by the installer, from their makers

Proofcrow doesn't pass these on. The installer fetches the locked versions, with Python from [python-build-standalone](https://github.com/astral-sh/python-build-standalone), and each one brings its own licence text into the `.venv` folder of the installed version. Which ones you have depends on your system and your graphics card.

| Package | Version | Licence |
|---|---|---|
"""

NVIDIA_NOTE = """
The packages by NVIDIA aren't open source. They are for graphics cards only, and come under the licence that each one brings, such as the [CUDA EULA](https://docs.nvidia.com/cuda/eula/index.html).
"""

MODELS_HEAD = """
## Models

Fetched on the first use, from Hugging Face or by Ollama. A model of your own choice has terms of its own.

| Model | What for | Licence |
|---|---|---|
"""


def shipped() -> dict[str, str]:
    """Every package that somebody's Proofcrow has, with its version."""
    found: dict[str, set[str]] = {}
    for build in BUILDS:
        listed = subprocess.run(
            ["uv", "export", "--frozen", "--quiet", "--no-dev", "--extra", build, "--no-hashes", "--no-annotate", "--no-header", "--no-emit-project"],
            cwd=ROOT, capture_output=True, text=True, check=True).stdout
        for name, version in re.findall(r"^([\w.-]+)==([^\s;]+)", listed, re.M):
            found.setdefault(name, set()).add(version.split("+")[0])  # the builds of PyTorch differ in what follows the +
    return {name: ", ".join(sorted(found[name])) for name in sorted(found)}


def written(page: str) -> dict[str, tuple[str, str, str]]:
    """What the page says of each package: its version, licence and address."""
    return {name: (version, licence, address) for name, address, version, licence in
            re.findall(r"^\| \[([\w.-]+)\]\((\S+)\) \| ([^|]+) \| ([^|]+) \|$", page.partition("## Models")[0], re.M)}


def _ask(name: str, version: str) -> tuple[str, str]:
    """The licence and the address, as the package gives them on PyPI."""
    reply = httpx.get(f"https://pypi.org/pypi/{name}/{version.split(', ')[-1]}/json", timeout=30)
    if reply.status_code == 404:  # a version that only PyTorch's own index has
        reply = httpx.get(f"https://pypi.org/pypi/{name}/json", timeout=30)
    about = reply.raise_for_status().json()["info"]
    named = [each.split(" :: ")[-1] for each in about["classifiers"] or [] if each.startswith("License ::")]
    licence = NVIDIA if name.startswith(("nvidia-", "cuda-")) else READ_BY_HAND.get(name) or about.get("license_expression") \
        or "; ".join(named) or (about.get("license") or "").strip().split("\n")[0]
    places = {key.lower(): value for key, value in (about.get("project_urls") or {}).items()}
    address = next((places[key] for key in ("source", "source code", "repository", "github", "homepage", "home") if key in places), "")
    return licence, address or about.get("home_page") or f"https://pypi.org/project/{name}/"


def faults(page: str, packages: dict[str, str]) -> list[str]:
    """What is wrong with the page: packages that it lacks or needn't name, and licences that nobody accepted."""
    there = written(page)
    return [f"{name} {version} is missing" for name, version in packages.items() if there.get(name, ("",))[0] != version] \
        + [f"{name} isn't in Proofcrow any more" for name in there if name not in packages] \
        + [f"{name} has a licence that nobody has checked: {licence}" for name, (_, licence, _) in there.items() if not is_accepted(licence)]


def make(packages: dict[str, str], known: dict[str, tuple[str, str, str]]) -> str:
    rows = []
    for name, version in packages.items():
        licence, address = known[name][1:] if name in known and known[name][0] == version else _ask(name, version)
        rows.append(f"| [{name}]({address}) | {version} | {licence.replace('|', '/')} |\n")
    models = [f"| [{name}]({address}) | {what} | {licence} |\n" for name, what, licence, address in MODELS]
    uv = re.search(r'"uv==([\d.]+)"|UV_VERSION: "([\d.]+)"', (ROOT / ".github/workflows/installers.yml").read_text("utf-8"))
    head = HEAD.format(uv=uv[1] or uv[2], mit=(ROOT / "installer" / "uv-licence.txt").read_text("utf-8").strip())
    return head + "".join(rows) + NVIDIA_NOTE + MODELS_HEAD + "".join(models)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--check", action="store_true", help="only say whether the page fits")
    given = parser.parse_args()
    packages, page = shipped(), PAGE.read_text("utf-8") if PAGE.exists() else ""
    if not given.check:
        page = make(packages, written(page))
        PAGE.write_text(page, "utf-8", newline="\n")
    if wrong := faults(page, packages):
        sys.exit("NOTICES.md doesn't fit:\n" + "\n".join(f"  {each}" for each in wrong) + ("\nWrite it again: uv run python -m tools.notices" if given.check else ""))
    print(f"NOTICES.md names all {len(packages)} packages, and every licence is accepted.")


if __name__ == "__main__":
    main()
