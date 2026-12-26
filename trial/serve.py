"""Stands in for Raven in the trial of its window: a page, a stream, a PDF, and a place to report to."""

import json
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent


class Answers(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    stopped = 0

    def _say(self, body: bytes, kind: str) -> None:
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        if self.path == "/health":
            self._say(b'{"service": "local-rag"}', "application/json")
        elif self.path == "/app/":
            time.sleep(1)  # so that a white gap between two pages would show
            self._say((HERE / "page.html").read_bytes(), "text/html; charset=utf-8")
        elif self.path == "/paper.pdf":
            self._say((HERE / "paper.pdf").read_bytes(), "application/pdf")
        else:
            self._say(b"", "text/plain")

    def do_POST(self) -> None:
        given = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if self.path == "/report":
            (HERE / "report.json").write_text(json.dumps(json.loads(given) | {"stopped_at_server": Answers.stopped}, indent=1), "utf-8")
            return self._say(b"{}", "application/json")
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Transfer-Encoding", "chunked")
        self.end_headers()
        try:
            for word in "Words arrive one after another as the model writes them .".split():
                piece = f"{word} ".encode()
                self.wfile.write(b"%x\r\n%s\r\n" % (len(piece), piece))
                self.wfile.flush()
                time.sleep(.15)
            self.wfile.write(b"0\r\n\r\n")
        except OSError:
            Answers.stopped += 1

    def log_message(self, *_) -> None:
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1])), Answers).serve_forever()
