"""
app/offline.py
Offline mode: Proofcrow opens no connection to the internet, whatever the settings,
a library or a document would have it do.

Turn it on with OFFLINE in settings.toml, or for one run with
PROOFCROW_OFFLINE=1. Servers on this computer and its own network still work. The
models have to be there already, so use Proofcrow once before you turn it on.
Models that a library loads by itself are told to stay offline, and anything
that tries to connect all the same is stopped before it asks for an address.
"""

import os
import sys

from app.errors import ProofcrowError
from app.outside import is_outside_host
from config import settings

# Proofcrow's libraries have no business reporting on you, offline or not
for name in ("HF_HUB_DISABLE_TELEMETRY", "DO_NOT_TRACK"):
    os.environ.setdefault(name, "1")

WATCHED = {"socket.getaddrinfo": 0, "socket.gethostbyname": 0, "socket.connect": 1, "socket.sendto": 1, "socket.sendmsg": 1}


class Blocked(OSError):
    """A connection that offline mode didn't let through."""
    by_proofcrow = True


def _watch(event: str, values: tuple) -> None:
    if not settings.OFFLINE or event not in WATCHED:
        return
    where = values[WATCHED[event]]
    host = where[0] if isinstance(where, tuple) and where else where
    if isinstance(host, bytes):
        host = host.decode("ascii", "replace")
    if isinstance(host, str) and not host.startswith(("/", "\0")) and host and is_outside_host(host):
        raise Blocked(f"Proofcrow is offline, so it doesn't connect to {host}.")


def begin() -> None:
    """Called once, before anything that could connect is loaded."""
    if not settings.OFFLINE:
        return
    for name in ("HF_HUB_OFFLINE", "TRANSFORMERS_OFFLINE", "HF_DATASETS_OFFLINE"):
        os.environ[name] = "1"
    # A proxy on this computer would carry everything out, and look like a server at home
    for name in [name for name in os.environ if name.lower().endswith("_proxy")]:
        del os.environ[name]
    os.environ["NO_PROXY"] = "*"  # so that the one from Windows' own settings isn't used either
    if not hasattr(sys, "proofcrow_watches"):  # a watch can't be taken away again, so one is enough
        sys.proofcrow_watches = True
        sys.addaudithook(_watch)


def why(error: BaseException | None) -> ProofcrowError | None:
    """What to tell the user when offline mode is behind an error. None when something else is."""
    while error:
        if getattr(error, "by_proofcrow", False):
            return ProofcrowError(
                f"{error} Use a server on your own network, or turn offline mode off: OFFLINE in settings.toml, "
                "and PROOFCROW_OFFLINE in the environment.", status=503, code="offline",
            )
        error = error.__cause__ or error.__context__
    return None


def refuse(what: str) -> None:
    """The same for a request to the service."""
    if settings.OFFLINE:
        raise ProofcrowError(f"{what} needs the internet, and Proofcrow is offline. Turn offline mode off first: OFFLINE in "
                         "settings.toml, and PROOFCROW_OFFLINE in the environment.", status=503, code="offline")


def needs_the_internet(what: str) -> None:
    """Ends a program that has nothing to do offline, with the reason."""
    if settings.OFFLINE:
        sys.exit(f"✗ {what} fetches from the internet, and Proofcrow is offline. Turn offline mode off first: "
                 "OFFLINE in settings.toml, and PROOFCROW_OFFLINE in the environment.")
