"""Offline mode: nothing connects to the internet, and Proofcrow says why."""

import os
import re
import shutil
import socket
import subprocess
import sys
from pathlib import Path

import pytest

from app import outside
from config import settings

ROOT = Path(__file__).resolve().parent.parent
COLLECTORS = ["scraper.py", "github_scraper.py", "batch_scraper.py", "yt_fetch_metadata.py", "yt_fetch_transcripts.py"]


@pytest.fixture
def offline(proofcrow, monkeypatch):
    monkeypatch.setattr(settings, "OFFLINE", True)
    for name in ("HF_HUB_OFFLINE", "TRANSFORMERS_OFFLINE", "HF_DATASETS_OFFLINE"):
        monkeypatch.setenv(name, "")
    for name in ("HTTPS_PROXY", "https_proxy", "ALL_PROXY", "NO_PROXY"):
        monkeypatch.setenv(name, "http://127.0.0.1:9")
    proofcrow.load()
    return proofcrow


@pytest.mark.parametrize("host, outside_", [
    ("localhost", False), ("127.0.0.1", False), ("192.168.1.20", False), ("masamune", False), ("nas.local", False),
    ("fe80::1%eth0", False), ("::1", False), ("api.example.com", True), ("API.EXAMPLE.COM.", True), ("8.8.8.8", True),
    ("2606:4700:4700::1111", True), ("", False), ("0x7f.1", False), ("2130706433", False), ("0x08080808", True),
])
def test_what_counts_as_the_internet(host, outside_):
    assert outside.is_outside_host(host) is outside_


def test_offline_everything_on_this_computer_still_works(offline):
    offline.add("notes", {"fuse.md": "# Fuse\n\nThe fuse is 6.3 A."})
    offline.model.answer = "It is 6.3 A [1]."
    with offline.client() as client:
        assert offline.ask("which fuse", model="notes", client=client).json()["citations"]
        assert client.get("/health", params={"deep": True}).json()["offline"] is True
    assert [name for name in os.environ if name.lower().endswith("_proxy")] == ["NO_PROXY"]
    assert os.environ["HF_HUB_OFFLINE"] == os.environ["TRANSFORMERS_OFFLINE"] == "1"


def test_nothing_connects_to_the_internet_and_the_reason_is_given(offline, monkeypatch):
    for connect in (lambda: socket.getaddrinfo("api.example.com", 443), lambda: socket.create_connection(("8.8.8.8", 53), 1),
                    lambda: socket.socket(socket.AF_INET, socket.SOCK_DGRAM).sendto(b"x", ("8.8.8.8", 53))):
        with pytest.raises(OSError, match="Proofcrow is offline"):
            connect()
    offline.add("notes", {"fuse.md": "# Fuse\n\nThe fuse is 6.3 A."})
    monkeypatch.setattr(settings, "ANSWER_SERVER_URL", "https://api.example.com/v1")
    offline.load()
    error = offline.ask("which fuse", model="notes").json()["error"]
    assert error["code"] == "offline" and "api.example.com" in error["message"] and "OFFLINE in settings.toml" in error["message"]
    monkeypatch.setattr(settings, "EMBED_SERVER_URL", "https://embed.example.com/v1")
    offline.load()
    assert "embed.example.com" in offline.ask("which fuse", model="notes").json()["error"]["message"]


def test_online_nothing_is_in_the_way(proofcrow):
    assert proofcrow.settings.OFFLINE is False
    with proofcrow.client() as client:
        assert client.get("/health", params={"deep": True}).json()["offline"] is False


@pytest.mark.parametrize("program", COLLECTORS)
def test_the_collectors_say_that_they_need_the_internet(program):
    done = subprocess.run([sys.executable, program, "--help"], cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
                          env=os.environ | {"PROOFCROW_OFFLINE": "1", "PYTHONIOENCODING": "utf-8"}, timeout=60)
    assert done.returncode == 1 and "Proofcrow is offline" in done.stderr


SESSION = """
import sys
sys.path.insert(0, {root!r})
from tests import conftest
from tests.fakes import FakeModelServer, FakeOllama
from config import settings
from pathlib import Path
data = Path({data!r})
(data / "raw").mkdir(parents=True)
class Keep:
    def setattr(self, where, name, value): setattr(where, name, value)
keep, ollama, model = Keep(), FakeOllama(), FakeModelServer()
settings.CHECKER_MODEL = ""
settings.DATA_DIR, settings.RAW_DIR, settings.OLLAMA_BASE_URL, settings.ANSWER_SERVER_URL = data, data / "raw", ollama.url, model.url + "/v1"
proofcrow = conftest.Proofcrow(data, ollama, model, keep)
proofcrow.add("notes", {{"fuse.md": "# Fuse\\n\\nThe fuse is 6.3 A, see https://maker.example.com/fuse."}})
model.answer = "It is 6.3 A [1]. ![x](https://evil.example.com/a)"
for stream in (False, True):
    assert proofcrow.ask("which fuse", model="notes", stream=stream).status_code == 200
import socket
for _ in range(2):
    try: socket.create_connection(("example.com", 80), 1)
    except OSError as error: print(error)
print("asked")
"""


@pytest.mark.skipif(not sys.platform.startswith("linux") or not shutil.which("strace"), reason="strace shows this on Linux")
def test_a_whole_session_asks_the_system_for_no_outside_connection(tmp_path):
    """Seen from outside the program, so parts that aren't written in Python count too."""
    trace = tmp_path / "trace"
    code = SESSION.format(root=str(ROOT), data=str(tmp_path / "data"))
    done = subprocess.run(
        ["strace", "-f", "-qq", "-e", "trace=connect,sendto,sendmsg,sendmmsg", "-o", str(trace), sys.executable, "-c", code],
        cwd=ROOT, capture_output=True, text=True, env=os.environ | {"PROOFCROW_OFFLINE": "1"}, timeout=170,
    )
    if "ptrace" in done.stderr and "asked" not in done.stdout:
        pytest.skip("this computer doesn't let one program watch another")
    assert "asked" in done.stdout, done.stderr[-2000:]
    assert "doesn't connect to example.com" in done.stdout
    asked = trace.read_text("utf-8", "replace")
    assert "127.0.0.1" in asked, "the servers on this computer were used"
    places = set(re.findall(r'inet_addr\("([^"]+)"\)', asked)) | set(re.findall(r'inet_pton\(AF_INET6, "([^"]+)"', asked))
    assert places <= {"127.0.0.1", "::1"}
