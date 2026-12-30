"""
app/outside.py
Knows which of the servers in the settings are on the internet, so that Proofcrow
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


def leaving() -> list[dict]:
    """What Proofcrow sends to servers on the internet: what, to whom, and the setting that has it so."""
    return [{"what": what, "to": urlsplit(url).hostname, "setting": setting} for url, what, setting in (
        (settings.ANSWER_SERVER_URL, "Your questions and the passages that fit them", "ANSWER_SERVER_URL"),
        (settings.EMBED_SERVER_URL or settings.OLLAMA_BASE_URL, "All your documents and questions", "EMBED_SERVER_URL" if settings.EMBED_SERVER_URL else "OLLAMA_BASE_URL"),
        (settings.RERANKER_SERVER_URL, "Your questions and the passages found for them", "RERANKER_SERVER_URL"),
        (settings.FACTS_SERVER_URL, "All your documents, when their facts are collected,", "FACTS_SERVER_URL"),
        (settings.SCAN_SERVER_URL, "Pictures of scanned pages", "SCAN_SERVER_URL"),
        (settings.RESEARCH_SERVER_URL, "What you want researched, and the pages found for it,", "RESEARCH_SERVER_URL"),
        (search_address(), "The searches of your research", "SEARCH_SERVICE"),
    ) if url and is_outside(url)]


def stays() -> str:
    """Where everything stays that isn't sent to a service on the internet."""
    servers = (settings.ANSWER_SERVER_URL, settings.EMBED_SERVER_URL or settings.OLLAMA_BASE_URL, settings.RERANKER_SERVER_URL,
               settings.FACTS_SERVER_URL, settings.SCAN_SERVER_URL, settings.RESEARCH_SERVER_URL)
    near = {(urlsplit(url).hostname or "").rstrip(".") for url in servers if url}
    here = all(name == "localhost" or name.endswith(".localhost") or name == "::1" or name.startswith("127.") for name in near)
    return "on this computer" if here else "in your own network"


def on_the_web() -> str:
    """What the internet sees when web pages are read, which no setting for a service names."""
    if settings.OFFLINE:
        return ""
    searches = "search engines get the search words through your SearXNG, and " if settings.SEARCH_SERVICE == "searxng" else ""
    return f"When you research something or add a web page, {searches}the sites that are read see a visit from your address, as with a browser."


def what_leaves() -> list[str]:
    """The same in sentences."""
    return [f"{each['what']} go to {each['to']}" for each in leaving()]
