"""Requests that no sensible program sends. Proofcrow says what is wrong with them, and never falls over."""

import json
import random

import pytest
from fastapi.testclient import TestClient

ODD = [None, True, 0, -1, 1e308, 10**30, "", " ", "a" * 5000, "\0", "\ud83d", "😀", "../..", "all", "notes", "a/b", "%00", [], {}, [None], {"a": 1},
       "NaN", "'; DROP TABLE", "\u202e", 3.5, ["x"] * 50, {"type": "text"}, "user", "system", "assistant"]
PLAIN = {"boolean": [True, False], "integer": [0, 1, 5, -3, 10**9], "number": [0, 0.5, 1, -1, 1e9],
         "string": ["notes", "all", "which fuse?", "user", "exact", "x" * 300, "é"]}


@pytest.fixture
def service(proofcrow):
    proofcrow.add("notes", {"fuse.md": "# Fuse\n\nThe fuse is 6.3 A."})
    return TestClient(proofcrow.api.app, base_url="http://localhost:8765", raise_server_exceptions=False)


def something(shape: dict, known: dict, chance: random.Random, deep: bool = False):
    """A value of the right shape, mostly."""
    if "$ref" in shape:
        shape = known[shape["$ref"].split("/")[-1]]
    if chance.random() < (0.25 if deep else 0.03):
        return chance.choice(ODD)
    if "anyOf" in shape:
        return something(chance.choice(shape["anyOf"]), known, chance, deep)
    kind = shape.get("type")
    if kind == "object":
        needed = shape.get("required", [])
        return {name: something(each, known, chance, True) for name, each in shape.get("properties", {}).items() if name in needed or chance.random() < 0.6}
    if kind == "array":
        return [something(shape.get("items", {}), known, chance, True) for _ in range(chance.randint(0, 3))]
    return chance.choice(PLAIN.get(kind, ODD))


def test_every_address_survives_nonsense(service, proofcrow):
    said = service.get("/openapi.json").json()
    known, chance, bad = said["components"]["schemas"], random.Random(11), []
    for path, ways in said["paths"].items():
        for way, what in ways.items():
            for _ in range(25):
                address = path
                for each in what.get("parameters", []):
                    if each["in"] == "path":
                        address = address.replace(f"{{{each['name']}}}", chance.choice(["notes", "x", "a b", "..", "%2e%2e", "1", "é", "a%2Fb"]))
                query = {each["name"]: chance.choice(["1", "true", "x", "", "-5"]) for each in what.get("parameters", []) if each["in"] == "query" and chance.random() < 0.6}
                body = json.dumps(something(what["requestBody"]["content"]["application/json"]["schema"], known, chance)) if "requestBody" in what else None
                reply = service.request(way.upper(), address, params=query, content=body, headers={"Content-Type": "application/json"})
                if reply.status_code >= 500:
                    bad.append((way, address, body, reply.text[:200]))
            if "notes" not in proofcrow.store.sizes():
                proofcrow.add("notes", {"fuse.md": "# Fuse\n\nThe fuse is 6.3 A."})
    assert bad == []


def test_half_an_emoji_costs_no_answer(service, proofcrow):
    """Apps cut long texts at a number of letters, and an emoji is two of them."""
    proofcrow.model.answer = "The fuse is 6.3 A [1]."
    service.headers["Content-Type"] = "application/json"
    reply = service.post("/v1/chat/completions", content=json.dumps({"model": "notes", "messages": [{"role": "user", "content": "which fuse? \ud83d"}]}))
    assert reply.status_code == 200, reply.text
    assert "6.3 A" in reply.json()["choices"][0]["message"]["content"]
    assert service.post("/v1/search", content=json.dumps({"query": "fuse \ud83d"})).json()["results"]
    assert proofcrow.api.assistants.search("fuse \ud83d").results
    assert service.post("/v1/search", content=json.dumps({"query": "fuse", "collection": "\ud83d"})).status_code == 404


def test_a_request_without_its_kind_says_what_is_missing(service):
    assert "Content-Type: application/json" in service.post("/v1/search", content=b'{"query": "fuse"}').json()["error"]["message"]


def test_half_an_emoji_in_a_title_does_not_stop_the_reading(proofcrow):
    proofcrow.write("notes", "a.md", "The fuse is 6.3 A.", {"title": "Fuses \ud83d", "url": "https://example.test/a"})
    assert proofcrow.ingest.ingest_corpus(proofcrow.raw / "notes", "notes") == 1
    assert proofcrow.passages("notes")[0].details["title"] == "Fuses "
