"""
app/cli.py
Everything Proofcrow does, as one command: proofcrow setup, proofcrow add, proofcrow ask.
From a clone of the repository it is: uv run python -m app.cli
"""

import argparse
import logging
import os
import signal
import socket
import subprocess
import sys
import textwrap
import time
import tomllib
from logging.handlers import RotatingFileHandler
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.product import NAME
from config import own, settings

PATIENCE = 120  # seconds for a start
ALSO = {  # commands with options of their own
    "research": ("app.research", "find sources on the web for what you want to know"),
    "website": ("scraper", "collect a website, or a part of it"),
    "github": ("github_scraper", "collect the issues, discussions and releases of a project"),
    "video-list": ("yt_fetch_metadata", "list the videos of a YouTube channel, to choose from"),
    "videos": ("yt_fetch_transcripts", "collect what is said in the videos you chose"),
    "plugins": ("batch_scraper", "collect the pages and discussions of OBS plugins"),
    "ingest": ("app.ingest", "make what was collected searchable"),
    "facts": ("app.facts", "collect facts, to connect them between documents"),
    "assistant": ("app.assistants", "pass an AI assistant's questions on to the Proofcrow that is running (MCP)"),
    "tune": ("app.tuning", "find the best search settings for a collection"),
}


def version() -> str:
    return tomllib.loads((settings.BASE_DIR / "pyproject.toml").read_text("utf-8"))["project"]["version"]


def _address() -> str:
    from app import access

    host = settings.API_HOST if access.is_this_computer(settings.API_HOST) else "127.0.0.1"
    return f"http://{f'[{host}]' if ':' in host else host}:{settings.API_PORT}"


def _answers() -> bool:
    """Whether any program listens where Proofcrow would."""
    from app import access

    host = settings.API_HOST if access.is_this_computer(settings.API_HOST) else "127.0.0.1"
    try:
        socket.create_connection((host, settings.API_PORT), timeout=2).close()
        return True
    except OSError:
        return False


def _health(deep: bool = False) -> dict | None:
    """What a running Proofcrow says about itself, or None when there is none."""
    import httpx

    try:
        reply = httpx.get(f"{_address()}/health", params={"deep": deep}, timeout=60 if deep else 5, trust_env=False)
        said = reply.json()
        return said if said.get("product") == "proofcrow" else None  # the version of July 2026, Raven, says only "local-rag"
    except (httpx.HTTPError, ValueError, AttributeError):
        return None


# ── the commands ───────────────────────────────────────────────────────────────

def setup(given: argparse.Namespace) -> int:
    from app.setting_up import set_up

    return 0 if set_up(given.yes) else 1


def start(given: argparse.Namespace) -> int:
    """Run Proofcrow until it is stopped, for its own app, chat apps and assistants."""
    from app import restarting

    if os.environ.get(restarting.SERVING) == "1":
        return _serve()
    if _health():
        print(f"{NAME} is running already, at {_address()}")
        return 0
    if _answers():
        print(f"Another program already uses port {settings.API_PORT}. Close that one, or give {NAME} another port, such as: "
              f"proofcrow set API_PORT {settings.API_PORT + 1}", file=sys.stderr)
        return 1
    return restarting.look_after()


def _serve() -> int:
    """Be the service that `start` looks after."""
    from app import access, restarting

    settings.DATA_DIR.mkdir(parents=True, exist_ok=True)
    kept = RotatingFileHandler(settings.DATA_DIR / "proofcrow.log", maxBytes=5_000_000, backupCount=1, encoding="utf-8")
    kept.setFormatter(logging.Formatter("%(asctime)s %(levelname)s: %(message)s"))
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s", handlers=[logging.StreamHandler(), kept])
    logging.getLogger("httpx").setLevel(logging.WARNING)
    print(f"{NAME} {version()} at {_address()}\n  The app:     {_address()}/app/\n  Chat apps:   {_address()}/v1\n  Assistants:  {_address()}/mcp\nCtrl+C stops it.")
    if not access.is_this_computer(settings.API_HOST):
        access.get_key()  # make it now, so that it can be copied into the apps
        print("Other computers can reach it, and need its key. " + ("It is the one you set." if access.API_KEY else f"It is in {access.KEY_FILE}"))
    # Proofcrow has no websockets
    return restarting.serve("app.api:app", host=settings.API_HOST, port=settings.API_PORT, ws="none", log_level="info", log_config=None)


def open_app(given: argparse.Namespace) -> int:
    """Show the app in its window, or in the browser where there is none."""
    import webbrowser

    beside = settings.BASE_DIR / "window"
    places = [beside / name for name in ("proofcrow-window.exe", "proofcrow-window")] + [beside / "target" / "release" / name for name in ("proofcrow-window.exe", "proofcrow-window")]
    if not given.browser and (window := next((each for each in places if each.exists()), None)):
        command = [str(window), "--address", _address(), "--", sys.executable, str(settings.BASE_DIR / "app" / "cli.py"), "start"]
        opened = subprocess.Popen(command, start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            if opened.wait(2) == 0:  # it was open already, and is in front now
                return 0
        except subprocess.TimeoutExpired:
            return 0
        print("The window can't be shown on this system, so here it is in your browser.")
    if not _health():
        hidden = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {"start_new_session": True}
        subprocess.Popen([sys.executable, str(settings.BASE_DIR / "app" / "cli.py"), "start"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **hidden)
        print(f"Starting {NAME} ...")
        for _ in range(PATIENCE):
            if _health():
                break
            time.sleep(1)
        else:
            print(f"{NAME} doesn't answer. The log says why: {settings.DATA_DIR / 'proofcrow.log'}", file=sys.stderr)
            return 1
    print(f"{_address()}/app/")
    webbrowser.open(f"{_address()}/app/")
    return 0


def stop(given: argparse.Namespace) -> int:
    if not (running := _health()):
        print(f"{NAME} isn't running")
        return 0
    os.kill(running["process"], signal.SIGTERM)  # nothing is lost, whatever it was doing
    print(f"{NAME} stopped")
    return 0


def add(given: argparse.Namespace) -> int:
    from app import adding

    done = adding.add(Path(given.path), given.to)
    print(adding.say_it(done))
    return 0 if done.passages else 1


def ask(given: argparse.Namespace) -> int:
    from app import store
    from app.query import QueryEngine
    from app.sources import as_text, weak_as_text

    wanted = given.collection or settings.DEFAULT_COLLECTION or store.EVERYTHING
    if not (names := store.sizes()):
        print("There are no collections yet. Make one with: proofcrow add FOLDER")
        return 1
    if wanted not in (*names, store.EVERYTHING):
        print(f"There is no collection '{wanted}'. There are: {', '.join(names)}")
        return 1
    answer = QueryEngine(wanted).query(given.question, stream=True)
    for piece in answer:
        print(piece, end="", flush=True)
    print(as_text(answer.sources))
    if settings.CHECK_ANSWERS and (weak := weak_as_text(answer.check())):
        print(weak)
    return 0


def collections(given: argparse.Namespace) -> int:
    from app import store

    for name, passages in store.sizes().items():
        print(f"{name}: {passages} passages")
    if not store.sizes():
        print("There are no collections yet. Make one with: proofcrow add FOLDER")
    return 0


def remove(given: argparse.Namespace) -> int:
    from app import ingest, setting_up, store

    if given.name not in (sizes := store.sizes()):
        print(f"There is no collection '{given.name}'. There are: {', '.join(sizes) or 'none'}")
        return 1
    if given.missing:
        from app import adding

        lost = adding.missing(given.name)
        if not lost:
            print(f"Every file of '{given.name}' is where it was.")
            return 0
        print(f"This takes {len(lost)} documents out of '{given.name}', because their files aren't there any more:")
        print("\n".join(f"  {place}" for place in list(lost.values())[:20]) + (f"\n  and {len(lost) - 20} more" if len(lost) > 20 else ""))
        if not given.yes and not setting_up.ask("Take them out?", usual=False):
            print("Nothing was removed.")
            return 1
        print(f"{adding.drop_missing(given.name)} documents are gone.")
        return 0
    copies = [] if given.keep_documents else [settings.RAW_DIR / folder for folder in ingest.only_in(given.name)]
    print(f"This takes '{given.name}' with its {sizes[given.name]} passages out of Proofcrow." + (
        "\nProofcrow's own copy of the documents goes too:\n" + "\n".join(f"  {place}" for place in copies)
        + "\nYour own files stay as they are. What Proofcrow collected from the web would have to be collected again." if copies else ""))
    if not given.yes and not setting_up.ask("Remove it?", usual=False):
        print("Nothing was removed." + ("" if sys.stdin and sys.stdin.isatty() else " Add --yes when nobody is there to answer."))
        return 1
    ingest.remove_collection(given.name, documents=not given.keep_documents)
    print(f"'{given.name}' is gone.")
    return 0


def status(given: argparse.Namespace) -> int:
    """What is wrong, if anything."""
    from app import api, outside

    running = _health()
    print(f"{NAME} {version()}, {'running at ' + _address() if running else 'not running'}\nData: {settings.DATA_DIR}")
    for leaving in outside.what_leaves():
        print(f"  → {leaving}, on the internet")
    problems = api._problems()
    print("\n".join(f"  ✗ {problem}" for problem in problems) or "  ✓ Everything that an answer needs is there")
    return 1 if problems else 0


def change(given: argparse.Namespace) -> int:
    """Show your settings, or change one."""
    known = vars(settings)
    if not given.name:
        mine = own.read(settings.OWN_FILE)
        print(f"Your own settings, in {settings.OWN_FILE}:" if mine else f"Everything is at its default. Your own settings would be in {settings.OWN_FILE}")
        for name, value in mine.items():
            print(f"  {name} = {'(hidden)' if name.endswith('_KEY') else own.written(value)}")
        return 0
    name = given.name.upper()
    if given.value is None and not given.default:
        if name not in own.names(known):
            own.fitting(name, None, known)  # says that there is none, and what comes close
        print(f"{name} = {'(hidden)' if name.endswith('_KEY') and known[name] else own.written(known[name]) if known[name] is not None else 'nothing'}")
        from config import explained

        one = next(each for each in explained.read() if each.name == name)
        usual = own.written(one.usual) if one.usual is not None else "nothing"
        print(textwrap.fill(one.text, 100) + (f"\nUsually {usual}" if len(usual) < 100 and known[name] != one.usual else ""))
        return 0
    value = None if given.default else _as_value(given.value, known.get(name))
    own.save(settings.OWN_FILE, {name: value}, known)
    print(f"{name} is {'back at its default' if value is None else 'set'}." + (" Restart Proofcrow for it: proofcrow stop, and proofcrow start" if _health() else ""))
    return 0


def _as_value(text: str, usual: object) -> object:
    """What was typed, as a value. Text needs no quotes, and True does as well as true."""
    if isinstance(usual, str):
        return text
    try:
        return tomllib.loads(f"value = {text.lower() if text in ('True', 'False') else text}")["value"]
    except tomllib.TOMLDecodeError:
        return text  # which own.fitting then turns down, with what it should be


def connect(given: argparse.Namespace) -> int:
    """Connect an assistant on this computer, or say how the others are connected."""
    from app import connecting

    there = connecting.found()
    if given.assistant:
        one = next((each for each in there if given.assistant.lower() in (each["key"], each["title"].lower())), None)
        if not one:
            names = ", ".join(each["title"] for each in there) or "none"
            print(f"There is no {given.assistant} that {NAME} knows how to connect. On this computer: {names}. For every other one: proofcrow connect", file=sys.stderr)
            return 1
        after = connecting.disconnect(one["key"]) if given.off else connecting.connect(one["key"])
        if not given.off and given.only:
            connecting.show_only(one["key"], given.only)
        print(f"{one['title']} is {'disconnected' if given.off else 'connected'}. {after}".rstrip())
        return 0
    print("On this computer:" if there else f"No assistant was found that {NAME} can connect by itself.")
    for each in there:
        print(f"  {each['title']}: " + ("connected" if each["connected"] else f'proofcrow connect "{each["title"]}"'))
    hand = connecting.by_hand()
    print("\nWith one command:\n" + "\n".join(f"  {each['title']}: {each['line']}" for each in hand["commands"]))
    print(f"\nAny other, by address:\n  {hand['address']}\n\nAny other, by program:\n{hand['program']}")
    return 0


def autostart(given: argparse.Namespace) -> int:
    from app import autostart

    print(autostart.switch(given.state == "on"))
    return 0


def main(arguments: list[str] | None = None) -> int:
    arguments = sys.argv[1:] if arguments is None else arguments
    if arguments and arguments[0] in ALSO:
        # In your folder, so that a path means what it says, and without taking a program there for a part of Proofcrow
        paths = os.pathsep.join(filter(None, [str(settings.BASE_DIR), os.environ.get("PYTHONPATH")]))
        return subprocess.run([sys.executable, "-P", "-m", ALSO[arguments[0]][0], *arguments[1:]],
                              env=os.environ | {"PYTHONPATH": paths, "PROOFCROW_COMMAND": f"proofcrow {arguments[0]}"}).returncode

    parser = argparse.ArgumentParser(prog="proofcrow", description="Ask questions of your own documents, answered on your own computer")
    parser.add_argument("--version", action="version", version=f"{NAME} {version()}")
    commands = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")

    def command(name: str, run, what: str) -> argparse.ArgumentParser:
        made = commands.add_parser(name, help=what, description=what[0].upper() + what[1:])
        made.set_defaults(run=run)
        return made

    command("setup", setup, "get ready: find or fetch the models").add_argument("--yes", action="store_true", help="fetch what is missing without asking")
    one = command("add", add, "add a folder or file to a collection, or bring it up to date")
    one.add_argument("path", help="a folder or a file. It stays as it is")
    one.add_argument("--to", default="", metavar="COLLECTION", help="the collection, otherwise named after the folder")
    one = command("ask", ask, "ask a question")
    one.add_argument("question")
    one.add_argument("--in", dest="collection", default="", metavar="COLLECTION", help="only this collection")
    command("start", start, "run Proofcrow for chat apps and assistants")
    command("open", open_app, "open the app").add_argument("--browser", action="store_true", help="in your browser, even when there is a window for it")
    command("stop", stop, "stop a Proofcrow that is running")
    command("status", status, "say whether everything is there, and what leaves this computer")
    command("collections", collections, "list what can be searched")
    one = command("remove", remove, "remove a collection")
    one.add_argument("name", metavar="COLLECTION")
    one.add_argument("--keep-documents", action="store_true", help="keep Proofcrow's copy of the documents, so that 'proofcrow ingest' can bring it back")
    one.add_argument("--missing", action="store_true", help="remove only the documents whose files you deleted or moved")
    one.add_argument("--yes", action="store_true", help="don't ask")
    one = command("set", change, "show your settings, or change one")
    one.add_argument("name", nargs="?", help="such as ANSWER_MODEL")
    one.add_argument("value", nargs="?")
    one.add_argument("--default", action="store_true", help="take your value out again")
    one = command("connect", connect, "connect an AI assistant on this computer, or say how")
    one.add_argument("assistant", nargs="?", default="", help='such as "LM Studio"')
    one.add_argument("--only", nargs="+", default=[], metavar="COLLECTION", help="it sees only these")
    one.add_argument("--off", action="store_true", help="disconnect it")
    command("autostart", autostart, "start Proofcrow when you sign in").add_argument("state", choices=["on", "off"])
    for name, (_, what) in ALSO.items():
        commands.add_parser(name, help=what, add_help=False)
    if (settings.BASE_DIR / "app" / "installed.py").exists():
        from app import installed

        installed.commands(command)

    given = parser.parse_args(arguments)
    from app.errors import ProofcrowError

    try:
        return given.run(given)
    except (ProofcrowError, own.WrongSetting) as error:
        print(f"✗ {getattr(error, 'message', error)}", file=sys.stderr)
        return 1
    except OSError as error:  # a full disk, a folder without permission, a drive that was pulled out
        logging.getLogger("proofcrow").debug("In full:", exc_info=error)
        print(f"✗ {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nStopped")
        return 130


if __name__ == "__main__":
    sys.exit(main())
