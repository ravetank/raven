"""
app/restarting.py
Raven reads its settings when it starts, so a new setting needs a new start.
"raven start" runs the service as a program of its own beside itself, and
starts it again when it ends with a sign that says so. For the person that is
a few seconds in which nothing answers.
"""

import logging
import os
import subprocess
import sys
import threading

from app import embedder, setting_up
from app.errors import RavenError
from config import own, settings

log = logging.getLogger("raven")

AGAIN = 75  # what the service ends with when it wants to be started again
SERVING = "RAVEN_SERVING"  # set for the service itself
LOOKED_AFTER = "RAVEN_LOOKED_AFTER"  # and when a program waits for it that starts it again

_server = None  # the running uvicorn server
_again = threading.Event()
_work: dict = {}
_working = threading.Lock()


def look_after() -> int:
    """Run the service, again and again for as long as it asks for that."""
    env = os.environ | {SERVING: "1", LOOKED_AFTER: str(os.getpid())}
    while True:
        # The service ends when this program does, even when it is killed: it sees this pipe close, or on Windows the program end
        running = subprocess.Popen([sys.executable, str(settings.BASE_DIR / "app" / "cli.py"), "start"], env=env,
                                   stdin=subprocess.DEVNULL if sys.platform == "win32" else subprocess.PIPE)
        while True:
            try:
                code = running.wait()
                break
            except KeyboardInterrupt:  # the service heard it too, and is closing
                continue
        if code != AGAIN:
            return 0 if code in (0, -15, 15, -2, 3221225786) else code  # stopped by "raven stop" or Ctrl+C


def serve(app: str, **options) -> int:
    """Be the service."""
    global _server
    import uvicorn

    _server = uvicorn.Server(uvicorn.Config(app, timeout_graceful_shutdown=5, **options)  # an answer that is being written doesn't hold it up for longer
                             )
    if os.environ.get(LOOKED_AFTER):
        threading.Thread(target=_end_with_the_other, name="looked after", daemon=True).start()
    _server.run()
    return AGAIN if _again.is_set() else 0


def _end_with_the_other() -> None:
    if sys.platform == "win32":
        # Not the pipe: while a thread reads from it, Windows holds up every other look at it, and with it the loading of numpy
        import ctypes

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.restype = ctypes.c_void_p
        kernel.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        synchronize, forever = 0x00100000, 0xFFFFFFFF
        if other := kernel.OpenProcess(synchronize, False, int(os.environ[LOOKED_AFTER])):
            kernel.WaitForSingleObject(other, forever)
    else:
        while os.read(0, 1024):
            pass
    _server.should_exit = True


def stop() -> None:
    if not _server:
        raise RavenError("Raven can't be stopped from here. Stop the program that runs it.", 501, "cannot_stop")
    _server.should_exit = True


def restart() -> None:
    if not _server or not os.environ.get(LOOKED_AFTER):
        raise RavenError("Raven can't start itself again here. Stop it and start it by hand.", 501, "cannot_restart")
    _again.set()
    _server.should_exit = True


# ── the choices of the first start ─────────────────────────────────────────────

def work() -> dict:
    """How far getting ready is. Empty when nothing is being done."""
    return dict(_work)


def get_ready(url: str, model: str, key: str, fetch: str) -> dict:
    """Fetch the models that are missing, write the choice into the settings, and start again."""
    if not _working.acquire(blocking=False):
        return work()
    _work.clear()
    _work.update(state="running", doing="Getting ready", part=0)

    def say(words: str) -> None:
        log.info(words.strip())
        name, _, part = words.strip().rpartition(": ")
        if part.endswith("%") and part[:-1].isdigit():
            _work.update(doing=f"Fetching {name}", part=int(part[:-1]))
        elif "✗" in words:
            _work["problem"] = words.replace("✗", "").strip()

    def do() -> None:
        try:
            _fetch_and_keep(url, model, key, fetch, say)
            _work.update(state="done", doing="", part=100)
        except RavenError as error:
            _work.update(state="failed", doing="", problem=error.message)
        except Exception as error:
            log.exception("Getting ready failed")
            _work.update(state="failed", doing="", problem=f"Something went wrong inside Raven ({type(error).__name__}: {error}).")
        finally:
            _working.release()

    threading.Thread(target=do, name="getting ready", daemon=True).start()
    return work()


def _fetch_and_keep(url: str, model: str, key: str, fetch: str, say) -> None:
    ollama = f"{setting_up._ollama()}/v1"
    if not settings.EMBED_SERVER_URL and embedder.check():
        _work.update(doing=f"Fetching {settings.EMBED_MODEL}, which searches", part=0)
        if not setting_up.pull(settings.EMBED_MODEL, say):
            raise RavenError(_work.get("problem") or "Ollama isn't running, and Raven needs it for the small model that searches.", 503, "embedder_down")
    if fetch:
        _work.update(doing=f"Fetching {fetch}, which writes the answers", part=0)
        if not setting_up.pull(fetch, say):
            raise RavenError(_work.get("problem") or f"Ollama couldn't fetch {fetch}.", 502, "fetch_failed")
        url, model = ollama, fetch
    if not url:
        raise RavenError("Choose the model that writes the answers.", 400, "nothing_chosen")
    if url.rstrip("/") == ollama.rstrip("/"):
        model = setting_up.with_room(model, say)
    changes: dict[str, object] = {"ANSWER_SERVER_URL": url, "ANSWER_MODEL": model}
    if key:
        changes["ANSWER_API_KEY"] = key
    if url.rstrip("/") == ollama.rstrip("/") and "ANSWER_OPTIONS" not in own.read(settings.OWN_FILE) and setting_up.memory_of_card() < setting_up.ENOUGH_TO_THINK:
        changes["ANSWER_OPTIONS"] = {"reasoning_effort": "none"}  # thinking takes minutes without a larger card
    try:
        own.save(settings.OWN_FILE, changes, vars(settings))
    except own.WrongSetting as error:
        raise RavenError(f"{str(error)[:1].upper()}{str(error)[1:]}.", 400, "wrong_setting") from error
