"""Who may use Proofcrow, and which files it may read."""

import json
import os
import socket
import stat
import sys
import threading
import time
import urllib.error
import urllib.request

import pytest

LOCAL = "http://localhost:8765"


@pytest.fixture
def proofcrow_with(proofcrow, monkeypatch):
    """Proofcrow, restarted with other settings."""
    def restart(**settings):
        for name, value in settings.items():
            monkeypatch.setattr(proofcrow.settings, name, value)
        proofcrow.load()
        return proofcrow
    return restart


def client_for(proofcrow, address=LOCAL):
    from fastapi.testclient import TestClient

    return TestClient(proofcrow.api.app, base_url=address)


def key_of(proofcrow) -> str:
    return (proofcrow.data / "api_key").read_text()


# ── the key ──────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("address", [LOCAL, "http://127.0.0.1:8765", "http://[::1]:8765"])
def test_programs_on_this_computer_need_no_key(filled, address):
    with client_for(filled, address) as client:
        assert client.get("/v1/models").status_code == 200
        assert client.get("/v1/models", headers={"Authorization": "Bearer rag"}).status_code == 200


@pytest.mark.parametrize("method, path", [
    ("GET", "/v1/models"), ("GET", "/v1/collections"), ("GET", "/health?deep=true"), ("GET", "/docs"),
    ("GET", "/openapi.json"), ("POST", "/v1/chat/completions"), ("POST", "/v1/ingest"), ("GET", "/nowhere"),
])
def test_other_computers_need_the_key(filled, method, path):
    with client_for(filled, "http://192.168.1.20:8765") as client:
        for headers in ({}, {"Authorization": "Bearer rag"}, {"Authorization": "Bearer "}, {"Authorization": "Bearer ü"}):
            sent = {k: v.encode("latin-1") for k, v in headers.items()}
            response = client.request(method, path, headers=sent)
            assert response.status_code == 401
            assert "data/api_key" in response.json()["error"]["message"]
            assert key_of(filled) not in response.text


def test_the_key_opens_proofcrow_to_other_computers(filled):
    with client_for(filled, "http://192.168.1.20:8765") as client:
        client.get("/v1/models")
        response = client.get("/v1/models", headers={"Authorization": f"Bearer {key_of(filled)}"})
    assert "risuai_docs" in [model["id"] for model in response.json()["data"]]


def test_a_simple_health_check_needs_no_key(filled):
    with client_for(filled, "http://192.168.1.20:8765") as client:
        assert client.get("/health").json() == {"status": "ok", "service": "local-rag", "product": "proofcrow"}


def test_proofcrow_keeps_the_key_it_made(proofcrow):
    first = proofcrow.api.access.get_key()
    proofcrow.load()
    assert proofcrow.api.access.get_key() == first
    assert len(first) >= 43
    if sys.platform != "win32":
        assert stat.S_IMODE((proofcrow.data / "api_key").stat().st_mode) == 0o600


def test_a_key_of_your_own_is_always_asked_for(proofcrow_with):
    proofcrow = proofcrow_with(API_KEY="my own key")
    with client_for(proofcrow) as client:
        assert client.get("/v1/models").status_code == 401
        assert client.get("/v1/models", headers={"Authorization": "Bearer my own key"}).status_code == 200
    assert not (proofcrow.data / "api_key").exists()


def test_an_empty_key_file_lets_nobody_in(filled):
    (filled.data / "api_key").write_text("")
    with client_for(filled, "http://192.168.1.20:8765") as client:
        response = client.get("/v1/models", headers={"Authorization": "Bearer "})
    assert response.status_code == 500
    assert "Delete it" in response.json()["error"]["message"]


@pytest.mark.parametrize("headers", [
    {"X-Forwarded-For": "203.0.113.9"}, {"Forwarded": "for=203.0.113.9"}, {"Host": "proofcrow.example.com"}, {"Host": ""},
])
def test_a_forwarded_request_does_not_pass_for_a_local_one(filled, headers):
    with client_for(filled) as client:
        assert client.get("/v1/models", headers=headers).status_code == 401


def test_over_a_real_network_connection(filled):
    """The same rules on real sockets, by this computer's own network address."""
    import uvicorn

    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect(("192.0.2.1", 9))  # sends nothing, only picks an address
            address = probe.getsockname()[0]
        except OSError:
            address = "127.0.0.1"
    if address.startswith("127."):
        pytest.skip("this computer has no network address")

    server = uvicorn.Server(uvicorn.Config(filled.api.app, host="0.0.0.0", port=0, ws="none", log_level="error"))
    thread = threading.Thread(target=server.run)
    thread.start()
    try:
        while not server.started:
            time.sleep(0.02)
        port = server.servers[0].sockets[0].getsockname()[1]
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

        def ask(host, **headers):
            request = urllib.request.Request(f"http://{host}:{port}/v1/models", headers=headers)
            try:
                return opener.open(request, timeout=20).status
            except urllib.error.HTTPError as error:
                return error.code

        assert ask("127.0.0.1") == 200
        assert ask(address) == 401
        assert ask(address, Host="localhost") == 401
        assert ask(address, Authorization=f"Bearer {key_of(filled)}") == 200
    finally:
        server.should_exit = True
        thread.join(20)


# ── web pages ────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("origin", [
    "https://evil.example", "null", "http://localhost.evil.example", "http://127.0.0.1.evil.example:8765",
    "http://evil.example/localhost", "https://localhost@evil.example", "file://", "http://192.168.1.50", "http://[", "http://[x]",
])
def test_other_websites_are_turned_away(filled, origin):
    with client_for(filled) as client:
        ask = client.post("/v1/ingest", json={"corpus": "risuai_docs"}, headers={"Origin": origin})
        preflight = client.options("/v1/ingest", headers={
            "Origin": origin, "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "content-type",
        })
    assert ask.status_code == 403
    assert preflight.status_code == 400
    for response in (ask, preflight):
        assert "access-control-allow-origin" not in response.headers


def test_a_website_that_points_its_own_name_here_is_turned_away(filled):
    """Its page and Proofcrow then share an address, so the browser sees no difference."""
    with client_for(filled) as client:
        headers = {"Host": "evil.example:8765", "Origin": "http://evil.example:8765"}
        assert client.get("/v1/collections", headers=headers).status_code == 401


@pytest.mark.parametrize("origin", [
    "http://localhost:6001", "http://127.0.0.1:3000", "http://tauri.localhost", "tauri://localhost",
])
def test_apps_on_this_computer_work_in_a_browser(filled, origin):
    with client_for(filled) as client:
        preflight = client.options("/v1/chat/completions", headers={
            "Origin": origin, "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization,content-type",
        })
        response = client.get("/v1/models", headers={"Origin": origin})
    assert preflight.status_code == response.status_code == 200
    assert preflight.headers["access-control-allow-origin"] == origin
    assert response.headers["access-control-allow-origin"] == origin


def test_a_listed_website_is_let_in(proofcrow_with):
    proofcrow = proofcrow_with(ALLOWED_ORIGINS=["https://chat.example.com"])
    with client_for(proofcrow) as client:
        response = client.get("/v1/models", headers={"Origin": "https://chat.example.com"})
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "https://chat.example.com"


# ── files ────────────────────────────────────────────────────────────────────

def link(path, target, folder=False):
    try:
        os.symlink(target, path, target_is_directory=folder)
    except OSError:
        pytest.skip("this Windows account may not make links")


@pytest.mark.parametrize("name", ["..", ".", "", "/", "a/../../outside", "C:\\Windows", "a\0b", "RISUAI_DOCS/"])
def test_a_folder_name_is_never_used_as_a_path(filled, name):
    with client_for(filled) as client:
        response = client.post("/v1/ingest", json={"corpus": name})
    assert response.status_code in (400, 404)


def test_links_to_private_files_are_skipped(proofcrow, capsys):
    """A repository can hold a link to a file that only exists on the reader's computer."""
    private = proofcrow.data.parent / "private.txt"
    private.write_text("the hidden diary")
    (proofcrow.data.parent / "private.json").write_text(json.dumps({"title": "the hidden title"}))
    proofcrow.write("notes", "good.md", "# Good\n\npublic words")
    proofcrow.write("notes", "other.md", "# Other\n\nmore public words")
    link(proofcrow.raw / "notes" / "bad.md", private)
    link(proofcrow.raw / "notes" / "other.meta.json", proofcrow.data.parent / "private.json")
    proofcrow.ingest.ingest_corpus(proofcrow.raw / "notes", "notes")

    assert "hidden" not in str(proofcrow.passages("notes"))
    assert "bad.md was skipped" in capsys.readouterr().out


def test_a_linked_folder_has_to_be_allowed(proofcrow_with, proofcrow):
    elsewhere = proofcrow.data.parent / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "a.md").write_text("# A\n\nkept on another drive")
    proofcrow.raw.mkdir(parents=True, exist_ok=True)
    link(proofcrow.raw / "linked", elsewhere, folder=True)
    with client_for(proofcrow) as client:
        response = client.post("/v1/ingest", json={"corpus": "linked"})
    assert response.status_code == 403
    assert "ALLOWED_FOLDERS" in response.json()["error"]["message"]

    proofcrow = proofcrow_with(ALLOWED_FOLDERS=[str(elsewhere)])
    with client_for(proofcrow) as client:
        assert client.post("/v1/ingest", json={"corpus": "linked"}).json()["vectors"] == 1
