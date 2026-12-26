"""Raven's own app: what its pages ask for, from the first question to a removed collection that comes back."""

import json
import time
from pathlib import Path

import pytest

REPLY = "Noise reduction needs a noise profile [1]."


def news(reply) -> list[dict]:
    assert reply.status_code == 200, reply.text
    return [json.loads(line) for line in reply.text.splitlines() if line != "{}"]


def ask(client, question="What does noise reduction need?", collection="audacity_manual", **more) -> list[dict]:
    return news(client.post("/app/api/ask", json={"question": question, "collection": collection, **more}))


def wait_for(client, job: dict, state: str = "done") -> dict:
    for _ in range(200):
        now = next(each for each in client.get("/app/api/jobs").json()["jobs"] if each["id"] == job["id"])
        if now["state"] == state:
            return now
        assert now["state"] not in ("done", "failed", "stopped"), now
        time.sleep(.05)
    raise AssertionError(now)


@pytest.fixture
def app(filled):
    filled.model.answer = REPLY
    with filled.client() as client:
        yield client


def test_an_answer_tells_what_it_does_and_is_kept(app, filled):
    told = ask(app)
    kinds = [each["kind"] for each in told]
    assert kinds[0] == "begun" and kinds[-1] == "over"
    assert "found" in kinds and "words" in kinds
    over = told[-1]["about"]
    assert over["state"] == "whole" and "noise profile" in over["answer"]
    assert over["citations"][0]["number"] == 1 and over["sources"][0]["file"]
    kept = app.get(f"/app/api/conversations/{told[0]['conversation']}").json()
    assert kept["turns"][0]["question"] == "What does noise reduction need?" and kept["turns"][0]["citations"]
