"""
app/access.py
Decides who may use Proofcrow.

Programs on this computer may, without a key. Everyone else needs the key:
other computers, containers, and anything that reaches Proofcrow through a
forwarded port. Web pages are only let in from this computer, or from the
sites in ALLOWED_ORIGINS, because any page open in the browser can send
requests to programs on the same computer.
"""

import hashlib
import hmac
import ipaddress
import logging
import os
import re
import secrets
from pathlib import Path
from urllib.parse import SplitResult, parse_qs, urlsplit

from fastapi.responses import JSONResponse

from app.errors import ProofcrowError
from config.settings import ALLOWED_ORIGINS, API_KEY, DATA_DIR, PUBLIC_ADDRESS

log = logging.getLogger("proofcrow")

KEY_FILE: Path = DATA_DIR / "api_key"

# Pages served by this computer, and desktop apps that are built as web pages.
LOCAL_ORIGINS = re.compile(
    r"(https?|tauri|app|capacitor)://(localhost|127\.0\.0\.1|\[::1\]|tauri\.localhost)(:\d+)?"
)
PASSED_ON_BY = ("forwarded", "x-forwarded-for", "x-forwarded-host", "x-real-ip", "via")


def is_this_computer(host: str | None) -> bool:
    """Whether a name or address, without a port, can only mean this computer."""
    if not host:
        return False
    host = host.strip("[]").lower()
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def get_key() -> str:
    """The key from the settings, or one that Proofcrow makes the first time and keeps."""
    if API_KEY:
        return API_KEY
    KEY_FILE.parent.mkdir(parents=True, exist_ok=True)
    try:
        # Only the owner may read the file, from the moment it exists.
        with open(os.open(KEY_FILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="ascii") as file:
            file.write(secrets.token_urlsafe(32))
    except FileExistsError:
        pass
    key = KEY_FILE.read_text(encoding="utf-8").strip()
    if not key:
        raise ProofcrowError(f"The key file {KEY_FILE} is empty. Delete it, and Proofcrow makes a new key.", 500, "no_key")
    return key


def new_key() -> str:
    """Another key. Every device needs it, and links to documents that were made before stop working."""
    if API_KEY:
        raise ProofcrowError("You chose this key yourself, in the settings or as PROOFCROW_API_KEY. Change it there.", 409, "own_key")
    KEY_FILE.unlink(missing_ok=True)
    return get_key()


def pass_for(path: str) -> str:
    """
    A pass for one document, to go in a link to it. A browser that follows a
    link can't send the key, and the link must not hold the key itself. Empty
    when links are only opened on this computer, which needs none.
    """
    if not API_KEY and (not PUBLIC_ADDRESS or is_this_computer(_place(PUBLIC_ADDRESS).hostname)):
        return ""
    return hmac.new(get_key().encode(), path.encode(), hashlib.sha256).hexdigest()[:32]


def _has_pass(scope) -> bool:
    if scope["method"] not in ("GET", "HEAD") or not scope["path"].startswith("/documents/"):
        return False
    shown = parse_qs(scope.get("query_string", b"").decode("latin-1")).get("pass", [""])[0]
    wanted = hmac.new(get_key().encode(), scope["path"].encode(), hashlib.sha256).hexdigest()[:32]
    return secrets.compare_digest(shown.encode(), wanted.encode())


def _needs_key(server: str | None, headers: dict[str, str]) -> bool:
    """
    Look at the address the request came in on, not the one it says it came
    from. The host name has to be local too. Otherwise a website could point
    its own name at this computer and pass for a local page.

    One case can't be told apart: a port forward or SSH tunnel that ends at
    127.0.0.1, used by someone who sends "localhost" as the host name. The
    same goes for a web server that passes requests on without saying so.
    Whoever sets one of those up has to set PROOFCROW_API_KEY, and the handbook says so.
    """
    name = _place(f"//{headers.get('host', '')}").hostname
    passed_on = any(header in headers for header in PASSED_ON_BY)
    return bool(API_KEY) or passed_on or not (is_this_computer(server) and is_this_computer(name))


def _place(address: str) -> SplitResult:
    """The parts of an address that a program sent, and none of one that can't be right."""
    try:
        return urlsplit(address)
    except ValueError:
        return urlsplit("")


def _refusal(scope) -> ProofcrowError | None:
    headers = {name.decode("latin-1").lower(): value.decode("latin-1") for name, value in scope["headers"]}
    origin = headers.get("origin")
    if origin and not (
        LOCAL_ORIGINS.fullmatch(origin) or origin in ALLOWED_ORIGINS or _place(origin).netloc == headers.get("host")
    ):
        log.warning("Refused a web page from %s. To let it in, add it to ALLOWED_ORIGINS in settings.toml", origin)
        return ProofcrowError("This website may not use Proofcrow.", 403, "origin_not_allowed")

    if scope["path"] == "/health" and not scope.get("query_string"):
        return None  # says only that Proofcrow is up
    if scope["method"] in ("GET", "HEAD") and scope["path"].startswith("/app") and not scope["path"].startswith("/app/api"):
        return None  # the pages hold nothing private. What they show, they ask for with the key
    if _needs_key((scope.get("server") or (None,))[0], headers) and not _has_pass(scope):
        key = get_key()  # made now if there is none, so that the message below points at a real file
        scheme, _, sent = headers.get("authorization", "").partition(" ")
        if scheme.lower() != "bearer" or not secrets.compare_digest(sent.strip().encode(), key.encode()):
            return ProofcrowError(
                "Proofcrow needs its key for this. Put it in the app as the API key. "
                "It is in the file data/api_key, unless you chose your own.", 401, "key_needed",
            )
    return None


class AccessCheck:
    """Turns away requests that may not use Proofcrow, before anything else sees them."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] in ("http", "websocket"):
            try:
                refused = _refusal(scope)
            except ProofcrowError as error:
                refused = error
            except ValueError:  # a host or origin that isn't an address at all
                refused = ProofcrowError("Proofcrow can't read this request's address.", 400, "bad_request")
            if refused and scope["type"] == "websocket":
                return await send({"type": "websocket.close", "code": 1008})
            if refused:
                extra = {"WWW-Authenticate": "Bearer"} if refused.status == 401 else None
                return await JSONResponse(refused.as_dict(), refused.status, extra)(scope, receive, send)
        return await self.app(scope, receive, send)
