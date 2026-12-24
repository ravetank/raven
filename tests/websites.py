"""A small internet for the tests: every site is a real server on this computer, behind its own name."""

from __future__ import annotations

import json
import threading
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

import httpcore

Reply = tuple[int, dict[str, str], bytes]


def page(title: str, text: str = "", head: str = "", body: str = "") -> str:
    text = text or f"{title} is told here in enough words for a page that somebody would want to read, and to keep " \
                   "for later, because it says what there is to say about it."
    return f"<html lang='en'><head><title>{title}</title>{head}</head><body><main><h1>{title}</h1><p>{text}</p>{body}</main></body></html>"


class Web:
    """Sites by name, each with its pages: text, or a status, headers and text, or a function of the visit."""

    def __init__(self) -> None:
        self.sites: dict[str, dict[str, object]] = {}
        self.visits: list[tuple[str, str, dict]] = []  # site, path with its query, headers
        self.lock = threading.Lock()
        web = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                web.answer(self, b"")

            def do_POST(self) -> None:
                web.answer(self, self.rfile.read(int(self.headers.get("content-length", 0))))

            def log_message(self, *_) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()

    @property
    def port(self) -> int:
        return self.server.server_port

    def stop(self) -> None:
        self.server.shutdown()
        self.server.server_close()

    def asked(self, site: str) -> list[str]:
        """What was asked of a site, in order, without its rules."""
        return [path for name, path, _ in self.visits if name == site and path != "/robots.txt"]

    def answer(self, request: BaseHTTPRequestHandler, body: bytes) -> None:
        site = request.headers["host"].partition(":")[0]
        with self.lock:
            self.visits.append((site, request.path, {name.lower(): value for name, value in request.headers.items()}))
        pages = self.sites.get(site, {})
        there = pages.get(request.path, pages.get(urlsplit(request.path).path))
        if callable(there):
            there = there(Visit(request.path, body, dict(request.headers)))
        if there is None:
            there = (404, {}, "nothing here")
        status, headers, text = there if isinstance(there, tuple) else (200, {}, there)
        data = text if isinstance(text, bytes) else text.encode()
        request.send_response(status)
        for name, value in {"Content-Type": "text/html; charset=utf-8", **headers}.items():
            request.send_header(name, value)
        request.send_header("Content-Length", str(len(data)))
        request.end_headers()
        request.wfile.write(data)


class Visit:
    def __init__(self, path: str, body: bytes, headers: dict) -> None:
        self.path, self.body, self.headers = path, body, {name.lower(): value for name, value in headers.items()}

    @property
    def query(self) -> dict[str, str]:
        return {name: values[0] for name, values in parse_qs(urlsplit(self.path).query).items()}

    @property
    def json(self) -> dict:
        return json.loads(self.body)


def connect(web: Web, monkeypatch, reader) -> None:
    """Every name on the internet leads to these sites, and nothing leaves this computer."""
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
        monkeypatch.delenv(name, raising=False)

    class ToTheTest(httpcore.SyncBackend):
        def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
            return super().connect_tcp("127.0.0.1", web.port, timeout, local_address, socket_options)

    monkeypatch.setattr(reader, "_OnlyOutside", ToTheTest)


def refusing(why: Callable[[], Reply] | Reply) -> dict[str, object]:
    return {"/page": why, "/other": page("Other")}
