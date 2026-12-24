"""
app/outside.py
Knows which of the servers in the settings are on the internet, so that Raven
can say what leaves the building.
"""

import ipaddress
import re
import socket
from urllib.parse import urlsplit

from config import settings


def is_outside(url: str) -> bool:
    """Whether a server is somewhere on the internet, and not on this computer or its own network."""
    return is_outside_host(urlsplit(url).hostname or "")


def is_outside_host(host: str) -> bool:
    """The same for the name or address of a computer."""
    host = host.rstrip(".").lower().partition("%")[0]
    if re.fullmatch(r"\d+|0x[0-9a-f]*", host.rpartition(".")[2]):  # 0x7f.1 is a way to write 127.0.0.1
        try:
            host = socket.inet_ntoa(socket.inet_aton(host))
        except OSError:
            return False  # no such computer
    try:
        return ipaddress.ip_address(host).is_global
    except ValueError:
        # A name without a dot is a computer or a container on the same network
        return bool(host) and "." in host and not host.endswith((".local", ".localhost", ".internal", ".lan", ".home.arpa"))


def search_address() -> str:
    """Where searches of the web go. Empty without a search service."""
    if settings.SEARCH_SERVICE == "searxng":
        return settings.SEARCH_SERVER_URL.rstrip("/")
    return {"tavily": "https://api.tavily.com", "exa": "https://api.exa.ai", "brave": "https://api.search.brave.com"}.get(
        settings.SEARCH_SERVICE, "")


def what_leaves() -> list[str]:
    """What Raven sends to servers on the internet, in plain words."""
    return [f"{what} go to {urlsplit(url).hostname}" for url, what in (
        (settings.ANSWER_SERVER_URL, "Your questions and the passages that fit them"),
        (settings.EMBED_SERVER_URL or settings.OLLAMA_BASE_URL, "All your documents and questions"),
        (settings.RERANKER_SERVER_URL, "Your questions and the passages found for them"),
        (settings.FACTS_SERVER_URL, "All your documents, when their facts are collected,"),
        (settings.SCAN_SERVER_URL, "Pictures of scanned pages"),
        (settings.RESEARCH_SERVER_URL, "What you want researched, and the pages found for it,"),
        (search_address(), "The searches of your research"),
    ) if url and is_outside(url)]
