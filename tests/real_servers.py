"""
tests/real_servers.py
Tries Proofcrow with real model servers, from reading documents to the answers.
It isn't part of the ordinary tests, because it needs the servers and minutes.

    uv run python -m tests.real_servers ANSWER_SERVER_URL=http://localhost:8080/v1 \\
        ANSWER_MODEL=qwen3 'ANSWER_OPTIONS={"chat_template_kwargs": {"enable_thinking": false}}'
"""

import json
import shutil
import sys
import tempfile
import time
from pathlib import Path

from benchmark.question_set import missing_facts, read_all
from config import settings

ASKED = ("synths-01", "synths-02", "synths-03", "synths-05")
MAY_MISS = 1  # small models get a question wrong now and then, and very small ones half of them


def main(arguments: list[str]) -> int:
    may_miss = MAY_MISS
    for argument in arguments:
        name, _, value = argument.partition("=")
        if name == "MAY_MISS":
            may_miss = int(value)
            continue
        old = getattr(settings, name)
        setattr(settings, name, value if isinstance(old, str) else json.loads(value))
    documents = settings.BASE_DIR / "benchmark" / "documents" / "synths"
    settings.DATA_DIR = Path(tempfile.mkdtemp())
    settings.RAW_DIR = settings.DATA_DIR / "raw"
    shutil.copytree(documents, settings.RAW_DIR / "synths")

    from fastapi.testclient import TestClient

    from app import api
    from app.ingest import ingest_corpus

    problems, wrong = [], 0
    began = time.perf_counter()
    count = ingest_corpus(settings.RAW_DIR / "synths", "synths")
    print(f"{count} passages in {time.perf_counter() - began:.0f} s")
    with TestClient(api.app, client=("127.0.0.1", 50000), base_url="http://127.0.0.1") as client:
        health = client.get("/health?deep=true").json()
        print(health)
        problems += health["problems"]
        for number, question in enumerate(q for q in read_all() if q.id in ASKED):
            stream = bool(number % 2)
            body = {"model": "synths", "stream": stream, "list_sources": False,
                    "messages": [{"role": "user", "content": question.ask}]}
            began = time.perf_counter()
            reply = client.post("/v1/chat/completions", json=body)
            if stream:
                events = [json.loads(line[6:]) for line in reply.text.splitlines()
                          if line.startswith("data: {")]
                said = "".join(e["choices"][0]["delta"].get("content") or "" for e in events if e.get("choices"))
                problems += [str(e["error"]) for e in events if e.get("error")]
            elif reply.is_success:
                said = reply.json()["choices"][0]["message"]["content"]
                if not reply.json()["usage"].get("total_tokens"):
                    problems.append("no token counts")
            else:
                said = ""
                problems.append(reply.text)
            missing = missing_facts(said, question)
            wrong += bool(missing)
            print(f"\n{question.ask}  ({'streamed' if stream else 'whole'}, {time.perf_counter() - began:.0f} s)\n{said}")
            if "<think" in said or "</think" in said:
                problems.append("the model's thinking is in the answer")
    print(f"\n{len(ASKED) - wrong} of {len(ASKED)} right. Problems: {problems or 'none'}")
    return int(bool(problems) or wrong > may_miss)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
