"""
app/setting_up.py
Gets Proofcrow ready on a new computer: looks which model servers are running,
picks the model that writes the answers, fetches the one that searches, and
keeps the choices in your settings.
"""

import getpass
import json
import re
import shutil
import subprocess
import sys
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

import httpx

from app.model_server import NOT_A_WRITER
from config import own, settings

SERVERS = {  # programs that run models, and where they answer when nobody moved them
    "TabbyAPI": "http://localhost:5000/v1", "LM Studio": "http://localhost:1234/v1", "llama.cpp": "http://localhost:8080/v1",
    "vLLM": "http://localhost:8000/v1",
}
# What to suggest where there is no model yet: memory of the graphics card in GB, the model in Ollama, and its download in GB
SUGGESTED = ((22, "qwen3.8:27b", 18), (8, "qwen3.5:9b", 7), (5, "qwen3.5:4b", 3.5), (0, "qwen3.5:2b", 3))
ENOUGH_TO_THINK = 5  # GB of graphics memory. With less, a model that thinks first takes minutes for each answer
ROOM = 16384         # tokens that a model has to be able to read: the passages, the conversation and its own answer
GET_OLLAMA = {"win32": "winget install --id Ollama.Ollama --exact"}


@dataclass
class Running:
    """A model server that answers."""
    name: str
    url: str
    models: list[str] = field(default_factory=list)  # that write
    wants_key: bool = False


def ask(question: str, usual: bool = True) -> bool:
    """A question with yes or no. Without anyone at the keyboard, the answer is no."""
    if not sys.stdin or not sys.stdin.isatty():
        return False
    said = input(f"{question} [{'Y/n' if usual else 'y/N'}] ").strip().casefold()
    return usual if not said else said.startswith(("y", "j", "s", "o"))  # yes, ja, sí, oui


def _ollama() -> str:
    return settings.OLLAMA_BASE_URL.rstrip("/")


def look_around() -> list[Running]:
    """The model servers that run on this computer now, and the one in the settings."""
    places = SERVERS | {"Ollama": f"{_ollama()}/v1"}
    if settings.ANSWER_SERVER_URL.rstrip("/") not in places.values():
        places["The server in your settings"] = settings.ANSWER_SERVER_URL.rstrip("/")

    def look(place: tuple[str, str]) -> Running | None:
        name, url = place
        headers = {"Authorization": f"Bearer {settings.ANSWER_API_KEY}"} if settings.ANSWER_API_KEY and url == settings.ANSWER_SERVER_URL else {}
        try:
            reply = httpx.get(f"{url}/models", timeout=3, headers=headers, trust_env=False)
            if reply.status_code in (401, 403):
                return Running(name, url, wants_key=True)
            if reply.is_success:
                names = [str(each["id"]) for each in reply.json()["data"] or []]
                return Running(name, url, [each for each in names if not NOT_A_WRITER.search(each)])
        except (httpx.HTTPError, ValueError, LookupError, TypeError):
            pass
        return None

    with ThreadPoolExecutor(len(places)) as pool:  # Windows takes seconds to say that nobody answers
        return [each for each in pool.map(look, places.items()) if each]


def memory_of_card() -> int:
    """GB of the largest NVIDIA card, or 0."""
    tool = shutil.which("nvidia-smi")
    if not tool:
        return 0
    try:
        said = subprocess.run([tool, "--query-gpu=memory.total", "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=20)
        return max((round(int(line) / 1024) for line in said.stdout.split() if line.isdigit()), default=0)
    except (OSError, subprocess.TimeoutExpired):
        return 0


def suggested() -> tuple[str, float]:
    """A model for this computer, and the GB to download."""
    room = memory_of_card()
    return next((name, size) for least, name, size in SUGGESTED if room >= least)


def pull(name: str, say: Callable[[str], None] = print) -> bool:
    """Have Ollama fetch a model, with its progress."""
    last = ""
    try:
        with httpx.stream("POST", f"{_ollama()}/api/pull", json={"model": name}, timeout=httpx.Timeout(600, connect=5), trust_env=False) as reply:
            for line in reply.iter_lines():
                news = json.loads(line or "{}")
                if news.get("error"):
                    say(f"  ✗ Ollama couldn't fetch {name}: {news['error']}")
                    return False
                part = f"{100 * news.get('completed', 0) // news['total']}%" if news.get("total") else news.get("status", "")
                if part != last and (not part.endswith("%") or int(part[:-1]) % 10 == 0):
                    say(f"  {name}: {part}")
                last = part
                if news.get("status") == "success":
                    return True
    except (httpx.HTTPError, ValueError) as error:
        say(f"  ✗ Ollama couldn't fetch {name}: {error}")
    return False


def with_room(name: str, say: Callable[[str], None] = print) -> str:
    """
    The name of a model in Ollama that can read enough at once. On most
    computers Ollama lets a model read 4,096 tokens, and a chat app can't ask
    for more. A second name for the same model can, and takes no space.
    """
    if not name:
        return name
    ours = name if name.startswith("proofcrow-") else f"proofcrow-{name.rpartition('/')[2]}"
    try:
        shown = httpx.post(f"{_ollama()}/api/show", json={"model": name}, timeout=30, trust_env=False)
        has = re.search(r"^num_ctx\s+(\d+)", str(shown.json().get("parameters") or ""), re.M) if shown.is_success else None
        if has and int(has[1]) >= ROOM:
            return name
        made = httpx.post(f"{_ollama()}/api/create", timeout=120, trust_env=False,
                          json={"model": ours, "from": name, "parameters": {"num_ctx": ROOM}, "stream": False})
        if made.is_success:
            return ours
        problem = made.text[:200]
    except (httpx.HTTPError, ValueError) as error:
        problem = str(error)
    say(f"  ✗ {name} may read too little at once for long answers, and Proofcrow couldn't change that: {problem}\n"
        f"    In Ollama's own settings, set the context length to {ROOM:,} or more.")
    return name


def set_up(yes: bool = False, say: Callable[[str], None] = print) -> bool:
    """
    Go through everything that an answer needs. With `yes`, nothing is asked
    and what is missing is fetched. Returns whether Proofcrow is ready.
    """
    agreed = (lambda question: say(f"{question} Yes.") or True) if yes else ask
    say("Looking for programs that run models on this computer ...")
    running = look_around()
    for each in running:
        say(f"  ✓ {each.name} at {each.url}" + (", which wants its key" if each.wants_key else f": {', '.join(each.models[:5]) or 'no model that writes yet'}"))
    ollama = next((each for each in running if each.name == "Ollama"), None)
    changes: dict[str, object] = {}

    # ── the model that searches ───────────────────────────────────────────────
    if not settings.EMBED_SERVER_URL:
        if not ollama:
            say("\nProofcrow needs Ollama for the small model that searches your documents. It is free, and runs on this computer.\n"
                f"Get it from https://ollama.com/download{', or with: ' + GET_OLLAMA[sys.platform] if sys.platform in GET_OLLAMA else ''}\n"
                "Then run 'proofcrow setup' again. To use another server for this, set EMBED_SERVER_URL and EMBED_MODEL.")
            return False
        from app import embedder

        if embedder.check():
            if not agreed(f"\nFetch {settings.EMBED_MODEL}, the model that searches (about 0.5 GB)?") or not pull(settings.EMBED_MODEL, say):
                return False

    # ── the model that writes the answers ─────────────────────────────────────
    chosen = _choose(running, agreed, say, changes)
    if not chosen:
        return False
    url, model = chosen
    if ollama and url == ollama.url:
        model = with_room(model, say)
    changes |= {"ANSWER_SERVER_URL": url, "ANSWER_MODEL": model}
    if ollama and url == ollama.url and "ANSWER_OPTIONS" not in own.read(settings.OWN_FILE) and memory_of_card() < ENOUGH_TO_THINK:
        changes["ANSWER_OPTIONS"] = {"reasoning_effort": "none"}
        say("\nWithout a larger graphics card, a model that thinks before it answers takes minutes, so thinking is off.\n"
            f"To have it on, write ANSWER_OPTIONS = {{}} in {settings.OWN_FILE}")
    own.save(settings.OWN_FILE, changes, vars(settings))
    say(f"\n✓ {model or 'The model that is loaded'} at {url} writes the answers. Your settings are in {settings.OWN_FILE}")
    say("\nReady. Now add documents, and ask something:\n  proofcrow add FOLDER\n  proofcrow ask \"your question\"\n  proofcrow start      for chat apps and assistants")
    return True


def _choose(running: list[Running], agreed: Callable[[str], bool], say: Callable[[str], None], changes: dict) -> tuple[str, str] | None:
    """The server and the model that write. What stands in the settings already comes first, if it answers."""
    order = sorted(running, key=lambda each: (each.url != settings.ANSWER_SERVER_URL, each.name == "Ollama"))
    for each in order:
        if each.wants_key:
            if not sys.stdin or not sys.stdin.isatty():
                say(f"  {each.name} wants its key. Set ANSWER_API_KEY for it: proofcrow set ANSWER_API_KEY KEY")
                continue
            key = getpass.getpass(f"\nThe key of {each.name} (nothing shows while you type, Enter skips it): ").strip()
            if not key:
                continue
            reply = httpx.get(f"{each.url}/models", timeout=5, headers={"Authorization": f"Bearer {key}"}, trust_env=False)
            if not reply.is_success:
                say(f"  ✗ {each.name} doesn't take that key")
                continue
            changes["ANSWER_API_KEY"] = key
            each.models = [str(one["id"]) for one in reply.json().get("data") or [] if not NOT_A_WRITER.search(str(one["id"]))]
        if each.name == "Ollama" and each.models:
            known = settings.ANSWER_MODEL if settings.ANSWER_MODEL in each.models else ""
            return each.url, known or max(each.models, key=lambda name: (_size(name), name.startswith("proofcrow-")))
        if each.models:
            return each.url, ""  # the others serve the one that is loaded, whatever it is called
    if not any(each.name == "Ollama" for each in running):
        say("\nNo model that writes answers is loaded. Load one in the program you use, and run 'proofcrow setup' again.")
        return None
    name, size = suggested()
    if agreed(f"\nThere is no model yet that writes answers. {name} fits this computer. Fetch it (about {size} GB)?") and pull(name, say):
        return f"{_ollama()}/v1", name
    say(f"Fetch one with 'ollama pull {name}', and run 'proofcrow setup' again.")
    return None


def _size(name: str) -> float:
    """How many billion numbers a model has, by its name. Larger ones answer better."""
    found = re.search(r"(\d+(?:\.\d+)?)b\b", name.casefold())
    return float(found[1]) if found else 0.0
