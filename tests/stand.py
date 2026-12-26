"""
tests/stand.py
A whole Raven to try the app with: the real program, started the way people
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
        if not body.get("stream"):
            self.answer = json.dumps({"missing": "what a reset erases", "searches": ["own patches", "locked"], "useful": [1]} if "searched for already" not in asked else {"searches": []})
        elif "is my tern 3 broken" in asked:
            self.mode = "error"
            super().handle(request, body)
            self.mode = "ok"
            return
        elif "tell me a long story" in asked:
            self.answer = "One more thing about the Tern 3 [1]. " * 400
        elif "when will the tern 4" in asked:
            self.answer = "The documents don't mention a Tern 4."
        else:
            self.answer = RESET
        super().handle(request, body)


def start(port: int, home: Path, empty: bool = False) -> tuple[subprocess.Popen, list]:
    """The program and its stand-ins. It is ready when this comes back."""
    ollama, model, reranker = FakeOllama(), Model(), Reranker()
    home.mkdir(parents=True, exist_ok=True)
    given = {"API_PORT": port, "OLLAMA_BASE_URL": ollama.url, "RERANKER_SERVER_URL": f"{reranker.url}/v1", "CHECKER_MODEL": ""}
    if not empty:
        given |= {"ANSWER_SERVER_URL": f"{model.url}/v1", "ANSWER_MODEL": "a-model"}
    (home / "settings.toml").write_text("".join(f"{name} = {json.dumps(value)}\n" for name, value in given.items()), "utf-8")
    env = {name: value for name, value in os.environ.items() if not name.startswith("RAVEN_")}
    env |= {"RAVEN_HOME": str(home), "PYTHONUTF8": "1", "NO_PROXY": "127.0.0.1,localhost", "no_proxy": "127.0.0.1,localhost"}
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
        raise AssertionError(f"Raven doesn't answer. It said: {(home / 'said.log').read_text('utf-8')}")
    return running, [ollama, model, reranker]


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
    port, *place = [each for each in sys.argv[1:] if not each.startswith("--")]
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
