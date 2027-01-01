"""
tests/stand.py
A whole Proofcrow to try the app with: the real program, started the way people
start it, with stand-ins for the models and invented manuals to read.

    uv run python -m tests.stand 8799 [FOLDER] [--empty] [--many]

--empty   nothing has been chosen or added yet, as after a fresh installation
--many    two hundred questions, thirty collections and five hundred documents
"""

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx

from tests import invented_web
from tests.fakes import FakeModelServer, FakeOllama, _Server, words

ROOT = Path(__file__).resolve().parent.parent
RESET = """\
## Resetting the Tern 3

1. Turn the Tern 3 **off**.
2. Hold `HOME` for five seconds while connecting power, and turn it on [1].
3. Keep holding until the display says RESET [1].

This erases your own patches and patterns [1]. The Tern 3 weighs exactly 9,417 grams [1].

| What | After a reset |
| --- | --- |
| Your own patches | gone |
| Factory patches | they stay |

<img src=x onerror=alert(1)> stays what it is: words. So does [this link](javascript:alert(1)).
"""


class Reranker(_Server):
    def handle(self, request, body) -> None:
        asked = set(words(body["query"]))
        scores = [len(asked & set(words(text))) / (len(asked) or 1) for text in body["documents"]]
        self.send_json(request, {"results": [{"index": n, "relevance_score": score} for n, score in enumerate(scores)]})


class Model(FakeModelServer):
    def __init__(self) -> None:
        super().__init__()
        self.piece_delay = .03

    def handle(self, request, body) -> None:
        said = body["messages"][-1]["content"]
        said = said if isinstance(said, str) else json.dumps(said)
        asked = said.lower()
        form = ((body.get("response_format") or {}).get("json_schema") or {}).get("name")
        if form in invented_web.NAMES and "searched for already" not in asked:
            time.sleep(.1)
            self.answer = invented_web.reply(form, said)
        elif form in ("facts", "question"):
            time.sleep(.05)
            self.answer = invented_web.facts_in(said) if form == "facts" else invented_web.question_about(said)
        elif not body.get("stream"):
            self.answer = json.dumps({"missing": "what a reset erases", "searches": ["own patches", "locked"], "useful": [1]} if "searched for already" not in asked else {"searches": []})
        elif "is my tern 3 broken" in asked:
            self.mode = "error"
            super().handle(request, body)
            self.mode = "ok"
            return
        elif "tell me a long story" in asked:
            self.answer = "One more thing about the Tern 3 [1]. " * 400
        elif "how do i change the filter" in asked:
            self.answer = "Turn the pump off, wait two minutes and open the blue valve [1]."
        elif "what does f4 on the boiler card mean" in asked:
            self.answer = "F4 means too little water in the boiler [1]."
        elif "why does my stream stutter" in asked:
            self.answer = "Late frames mean your computer can't keep up. Lost frames mean your internet can't keep up [1]."
        elif "when will the tern 4" in asked:
            self.answer = "The documents don't mention a Tern 4."
        else:
            self.answer = RESET
        super().handle(request, body)


def start(port: int, home: Path, empty: bool = False) -> tuple[subprocess.Popen, list]:
    """The program and its stand-ins. It is ready when this comes back."""
    ollama, model, reranker = FakeOllama(), Model(), Reranker()
    home.mkdir(parents=True, exist_ok=True)
    given = {"API_PORT": port, "OLLAMA_BASE_URL": ollama.url, "RERANKER_SERVER_URL": f"{reranker.url}/v1", "CHECKER_MODEL": "", "RESEARCH_DELAY": 0}
    web = invented_web.site()
    if not empty:
        given |= {"ANSWER_SERVER_URL": f"{model.url}/v1", "ANSWER_MODEL": "a-model", "SEARCH_SERVICE": "searxng", "SEARCH_SERVER_URL": f"http://127.0.0.1:{web.port}"}
    (home / "settings.toml").write_text("".join(f"{name} = {json.dumps(value)}\n" for name, value in given.items()), "utf-8")
    env = {name: value for name, value in os.environ.items() if not name.startswith("PROOFCROW_")}
    person = home / "person"  # so that nothing of the real person is touched: an assistant is installed there
    (person / ".lmstudio").mkdir(parents=True, exist_ok=True)
    env |= {"HOME": str(person), "USERPROFILE": str(person), "PROOFCROW_HOME": str(home), "PYTHONUTF8": "1", "NO_PROXY": "127.0.0.1,localhost", "no_proxy": "127.0.0.1,localhost",
            "HTTP_PROXY": f"http://127.0.0.1:{web.port}", "http_proxy": f"http://127.0.0.1:{web.port}"}  # the invented web
    log = open(home / "said.log", "w", encoding="utf-8")
    running = subprocess.Popen([sys.executable, str(ROOT / "app" / "cli.py"), "start"], env=env, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
    base = f"http://127.0.0.1:{port}"
    for _ in range(300):
        assert running.poll() is None, (home / "said.log").read_text("utf-8")
        try:
            httpx.get(f"{base}/health", trust_env=False).raise_for_status()
            break
        except httpx.HTTPError:
            time.sleep(.2)
    else:
        running.kill()
        raise AssertionError(f"Proofcrow doesn't answer. It said: {(home / 'said.log').read_text('utf-8')}")
    return running, [ollama, model, reranker]


def collected(home: Path) -> None:
    """A video with its spoken lines, a manual of two printed pages, and a scan, as the readers leave them."""
    from PIL import Image, ImageDraw
    from reportlab.pdfgen.canvas import Canvas

    films = home / "raw" / "videos"
    films.mkdir(parents=True)
    said = ["hello and welcome back to the channel", "today we look at a stream that stutters", "there are two numbers and people mix them up all the time",
            "late frames means your computer can't keep up", "lost frames means your internet can't keep up", "they have nothing to do with each other",
            "if you fix the wrong one you will spend a whole weekend on it", *(f"and here is remark number {n} about streaming" for n in range(60))]
    about = {"title": "Where did my frames go?", "url": "https://www.youtube.com/watch?v=abcdefghijk", "source_type": "youtube_transcript"}
    (films / "frames.md").write_text(f"# {about['title']}\n\n{' '.join(said)}\n", "utf-8")
    (films / "frames.meta.json").write_text(json.dumps(about), "utf-8")
    (films / "frames.captions.json").write_text(json.dumps({"url": about["url"], "lines": [[n * 5, line] for n, line in enumerate(said)]}), "utf-8")

    papers = home / "raw" / "papers"
    papers.mkdir()
    pages = (["The pump and its case", "Keep this booklet in a dry place."],
             ["Changing the filter", "Turn the pump off, wait two minutes and open", "the blue valve. Then take out the old filter.", "Rinse the case with clean water."])
    canvas = Canvas(str(papers / "pump.original.pdf"), pagesize=(420, 595))
    for lines in pages:
        for n, line in enumerate(lines):
            canvas.setFont("Helvetica-Bold" if n == 0 else "Helvetica", 20 if n == 0 else 13)
            canvas.drawString(48, 520 - n * 24, line)
        canvas.showPage()
    canvas.save()
    (papers / "pump.txt").write_text("\n\n".join(f"--- Page {n} ---\n\n## {page[0]}\n\n{' '.join(page[1:])}" for n, page in enumerate(pages, 1)), "utf-8")
    (papers / "pump.meta.json").write_text(json.dumps({"title": "Pump manual", "pages": 2}), "utf-8")
    scan = Image.new("RGB", (840, 1190), "#f4efe2")
    draw = ImageDraw.Draw(scan)
    draw.text((90, 120), "Boiler card", fill="#222", font_size=52)
    draw.text((90, 240), "F4: too little water in the boiler.", fill="#222", font_size=34)
    scan.save(papers / "card.original.png")
    (papers / "card.txt").write_text("--- Page 1 ---\n\nBoiler card\n\nF4: too little water in the boiler.", "utf-8")
    (papers / "card.meta.json").write_text(json.dumps({"title": "Boiler card", "pages": 1}), "utf-8")
    box = {"l": 90, "t": 236, "r": 640, "b": 286, "coord_origin": "TOPLEFT"}
    (papers / "card.pages.json").write_text(json.dumps({"scanned": [1], "doubts": [], "document": {"pages": {"1": {"size": {"width": 840, "height": 1190}}}, "texts": [
        {"text": "F4: too little water in the boiler.", "prov": [{"page_no": 1, "bbox": box}]}]}}), "utf-8")


def finished(base: str, job: dict) -> dict:
    for _ in range(1200):
        now = next(each for each in httpx.get(f"{base}/app/api/jobs", trust_env=False).json()["jobs"] if each["id"] == job["id"])
        if now["state"] in ("done", "failed", "stopped"):
            return now
        time.sleep(.1)
    raise AssertionError(now)


def fill(base: str, home: Path, many: bool = False) -> None:
    """Something to look at."""
    def add(path: Path, to: str) -> dict:
        return finished(base, httpx.post(f"{base}/app/api/add", json={"path": str(path), "to": to}, trust_env=False).raise_for_status().json())

    collected(home)
    env = os.environ | {"PROOFCROW_HOME": str(home), "PYTHONUTF8": "1", "NO_PROXY": "127.0.0.1,localhost"}
    for corpus in ("videos", "papers"):
        subprocess.run([sys.executable, str(ROOT / "app" / "cli.py"), "ingest", "--corpus", corpus], env=env, check=True, stdout=subprocess.DEVNULL)
    documents = ROOT / "benchmark" / "documents"
    add(documents / "synths", "Synths")
    add(documents / "workshop", "Workshop")
    if many:
        large = home / "large"
        large.mkdir()
        for n in range(500):
            (large / f"harbour-register-{n:03}.md").write_text(f"# Register {n} of the harbour\n\nShip number {n} came in with {n * 7} barrels.\n", "utf-8")
        add(large, "Halifax harbour history, newspapers and shipping registers 1880 to 1920")
        for n in range(27):
            one = home / f"small{n}"
            one.mkdir()
            (one / "note.md").write_text(f"# Note {n}\n\nA note about subject {n}.\n", "utf-8")
            add(one, f"Subject {n}")


def main() -> None:
    options = [each for each in sys.argv[1:] if each.startswith("--")]
    port, *place = [each for each in sys.argv[1:] if not each.startswith("--")] or ["8799"]
    home = Path(place[0]) if place else Path(tempfile.mkdtemp())
    running, _ = start(int(port), home, "--empty" in options)
    if "--empty" not in options:
        fill(f"http://127.0.0.1:{port}", home, "--many" in options)
    print(f"Ready at http://127.0.0.1:{port}/app/", flush=True)
    try:
        running.wait()
    except KeyboardInterrupt:
        running.wait()


if __name__ == "__main__":
    main()
