"""
app/store.py
Opens the ChromaDB database. Everything in Raven that needs it comes here.
"""

import sys

import chromadb

from config.settings import CHROMA_DIR

WANTED_FILES = 8192


def _allow_more_open_files() -> None:
    """
    Raise the number of files this program may have open.

    Chroma 1.5.9 sizes its index cache from that number. With the small limit
    Windows starts with (512), and with some on Linux, a freshly filled
    collection now and then drops out of the cache before it is on disk. Every
    search in it then fails with "Nothing found on disk" until a restart. In
    500 tries that happened 10 times with the Windows limit and never with
    the raised one. https://github.com/chroma-core/chroma/issues/7946
    """
    if sys.platform == "win32":
        import ctypes

        # Chroma asks the first library for the limit. The second is the one
        # that opens the files. Each has its own highest allowed value.
        for library, highest in (("msvcrt", 2048), ("ucrtbase", WANTED_FILES)):
            runtime = ctypes.CDLL(library)
            if runtime._getmaxstdio() < highest:
                runtime._setmaxstdio(highest)
    else:
        import resource

        now, highest = resource.getrlimit(resource.RLIMIT_NOFILE)
        wanted = WANTED_FILES if highest == resource.RLIM_INFINITY else min(WANTED_FILES, highest)
        if now != resource.RLIM_INFINITY and now < wanted:
            resource.setrlimit(resource.RLIMIT_NOFILE, (wanted, highest))


_allow_more_open_files()


def open_database() -> chromadb.ClientAPI:
    CHROMA_DIR.mkdir(parents=True, exist_ok=True)
    return chromadb.PersistentClient(path=str(CHROMA_DIR))
