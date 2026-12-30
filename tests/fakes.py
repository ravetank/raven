"""Small local stand-ins for the services Proofcrow talks to.

Proofcrow's own code, LanceDB, SQLite and FastAPI are the real ones in these
tests. Only the three things that need a graphics card or a download are
replaced: Ollama (embeddings), TabbyAPI (answers) and the reranker model.
The first two are real HTTP servers on localhost, so a test sees exactly what
Proofcrow sends over the wire.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

EMBED_SIZE = 256


def words(text: str) -> list[str]:
    return re.findall(r"\w+", text.lower())


def embed(text: str) -> list[float]:
    """A repeatable embedding: texts that share words point the same way."""
    vector = [0.0] * EMBED_SIZE
    for word in words(text):
        digest = hashlib.sha256(word.encode()).digest()
        vector[int.from_bytes(digest[:4], "big") % EMBED_SIZE] += 1.0
    length = math.sqrt(sum(v * v for v in vector)) or 1.0
    return [v / length for v in vector]


class FakeCrossEncoder:
    """Scores a passage by the share of the question's words it holds."""

    def __init__(self) -> None:
        self.seen: list[list[str]] = []
        self.questions: list[str] = []

    def predict(self, pairs, activation_fn=None):
        import numpy as np

        self.seen.append([passage for _, passage in pairs])
        self.questions += [question for question, _ in pairs]
        return np.array(
            [10 * len(set(words(q)) & set(words(p))) / (len(set(words(q))) or 1) - 5 for q, p in pairs]
        )


class _Server:
    """An HTTP server on a free localhost port, recording every request body."""

    def __init__(self) -> None:
        self.requests: list[dict] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args) -> None:
                pass

            def do_GET(self) -> None:
                outer.answer_get(self)

            def do_POST(self) -> None:
                size = int(self.headers.get("Content-Length", 0))
                body = json.loads(self.rfile.read(size) or b"{}")
                outer.requests.append(
                    {"path": self.path, "body": body, "headers": dict(self.headers)}
                )
                outer.handle(self, body)

        self._http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._http.handle_error = lambda *args: None  # a reader hanging up is expected
        self._http.daemon_threads = True
        self.port = self._http.server_address[1]
        threading.Thread(target=self._http.serve_forever, args=(0.02,), daemon=True).start()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def stop(self) -> None:
        self._http.shutdown()
        self._http.server_close()

    def handle(self, request: BaseHTTPRequestHandler, body: dict) -> None:
        raise NotImplementedError

    def answer_get(self, request: BaseHTTPRequestHandler) -> None:
        self.send_json(request, {"object": "list", "data": [{"id": "a-model"}]})

    @staticmethod
    def send_json(request: BaseHTTPRequestHandler, data: dict, status: int = 200) -> None:
        payload = json.dumps(data).encode()
        request.send_response(status)
        request.send_header("Content-Type", "application/json")
        request.send_header("Content-Length", str(len(payload)))
        request.end_headers()
        request.wfile.write(payload)


class FakeOllama(_Server):
    models = ("embeddinggemma-2:270m",)
    fail_after: int | None = None  # texts embedded before it starts failing
    delay = 0.0

    def answer_get(self, request) -> None:
        self.send_json(request, {"models": [{"model": name} for name in self.models]})

    def handle(self, request, body) -> None:
        if body.get("model") not in self.models:
            self.send_json(request, {"error": f"model '{body.get('model')}' not found"}, status=404)
            return
        texts = body.get("input", body.get("prompt", ""))
        if isinstance(texts, str):
            texts = [texts]
        time.sleep(self.delay)
        if self.fail_after is not None and len(self.embedded) > self.fail_after:
            self.send_json(request, {"error": "out of memory"}, status=500)
            return
        self.send_json(
            request,
            {"model": body.get("model", ""), "embeddings": [embed(t) for t in texts]},
        )

    @property
    def embedded(self) -> list[str]:
        """Every text Proofcrow asked to have embedded, in order."""
        out: list[str] = []
        for item in self.requests:
            texts = item["body"].get("input", item["body"].get("prompt", ""))
            out.extend([texts] if isinstance(texts, str) else texts)
        return out


class FakeModelServer(_Server):
    """An OpenAI-style model server whose behaviour a test can choose.

    mode: "ok", "error" (HTTP 500), "key" (HTTP 401), "nonsense" (a reply in
    the wrong shape), "dies" (stops halfway through a stream), or "error-chunk"
    (reports an error inside the stream, as TabbyAPI does).
    """

    def __init__(self) -> None:
        super().__init__()
        self.mode = "ok"
        self.answer = "The answer from the model."  # or a function that makes one from the request
        self.delay = 0.0
        self.piece_delay = 0.0
        self.finish_reason = "stop"
        self.turns_down: dict[str, str] = {}  # options it answers with an error, and what it says
        self.status = 500  # of its errors
        self.reads: int | None = None  # characters it can read at once
        self.abandoned = threading.Event()  # set when the reader hangs up early

    @property
    def last(self) -> dict:
        return self.requests[-1]["body"]

    @property
    def last_text(self) -> str:
        """Everything the model was given to read, as one string."""
        return json.dumps(self.last["messages"], ensure_ascii=False)

    def handle(self, request, body) -> None:
        if self.delay:
            time.sleep(self.delay)
        if self.mode == "error":
            self.send_json(request, {"detail": "model failed to load"}, status=self.status)
            return
        if refused := next((name for name in self.turns_down if name in body), None):
            self.send_json(request, {"error": {"message": self.turns_down[refused]}}, status=400)
            return
        if self.reads and len(json.dumps(body["messages"])) > self.reads:
            self.send_json(request, {"error": {"message": "the request exceeds the available context size (4096 tokens), try increasing it"}}, 400)
            return
        if self.mode == "key":
            self.send_json(request, {"detail": "Invalid API key"}, status=401)
            return
        if self.mode == "nonsense":
            self.send_json(request, {"hello": "there"})
            return
        answer = self.answer(body) if callable(self.answer) else self.answer
        if not body.get("stream"):
            self.send_json(
                request,
                {
                    "choices": [
                        {
                            "index": 0,
                            "message": {"role": "assistant", "content": answer},
                            "finish_reason": self.finish_reason,
                        }
                    ],
                    "usage": {"prompt_tokens": 11, "completion_tokens": 7, "total_tokens": 18},
                },
            )
            return

        request.send_response(200)
        request.send_header("Content-Type", "text/event-stream")
        request.send_header("Transfer-Encoding", "chunked")
        request.end_headers()

        def send(text: str) -> None:
            time.sleep(self.piece_delay)
            data = text.encode()
            try:
                request.wfile.write(f"{len(data):x}\r\n".encode() + data + b"\r\n")
                request.wfile.flush()
            except OSError:
                self.abandoned.set()
                raise

        pieces = re.findall(r"\S+\s*", answer)
        if self.mode == "halves":  # one unit of UTF-16 at a time, and signs as they are, as some servers do
            units = answer.encode("utf-16-le", "surrogatepass")
            pieces = [units[n:n + 2].decode("utf-16-le", "surrogatepass") for n in range(0, len(units), 2)]
        for i, piece in enumerate(pieces):
            if i == 2 and self.mode == "dies":
                request.close_connection = True
                request.connection.close()
                return
            if i == 2 and self.mode == "error-chunk":
                send('data: {"error": {"message": "out of memory"}}\n\n')
                break
            said = {"choices": [{"index": 0, "delta": {"content": piece}}]}
            send("data: " + json.dumps(said, ensure_ascii=self.mode != "halves" or "\ud800" <= piece <= "\udfff") + "\n\n")
        else:
            last = {"index": 0, "delta": {}, "finish_reason": self.finish_reason}
            send("data: " + json.dumps({"choices": [last]}) + "\n\n")
            if (body.get("stream_options") or {}).get("include_usage"):
                send("data: " + json.dumps({"choices": [], "usage": {"prompt_tokens": 11, "completion_tokens": 7, "total_tokens": 18}}) + "\n\n")
        send("data: [DONE]\n\n")
        request.wfile.write(b"0\r\n\r\n")
