"""
app/store.py
Opens the ChromaDB database, and keeps track of what is in it. Everything in
Raven that needs the database comes here.

A rebuild is made beside the collection it replaces, as "<name>.building", and
takes its place in one step at the end. Until then questions are answered from
the old one, and a rebuild that fails changes nothing.
"""

import sys
import uuid

import chromadb
from chromadb.api.shared_system_client import SharedSystemClient

from config.settings import CHROMA_DIR

WANTED_FILES = 8192
BUILDING = ".building"
REPLACED = ".replaced"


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


def open_database(fresh: bool = False) -> chromadb.ClientAPI:
    """
    Open the database. An open one is shared, and that copy doesn't notice
    what other programs write, such as an ingest from the command line. Pass
    fresh=True to read the files again.
    """
    CHROMA_DIR.mkdir(parents=True, exist_ok=True)
    if fresh:
        SharedSystemClient.clear_system_cache()
    return chromadb.PersistentClient(path=str(CHROMA_DIR))


def collection_names(database: chromadb.ClientAPI) -> list[str]:
    """The collections people can search, without rebuilds in progress."""
    return sorted(
        collection.name for collection in database.list_collections()
        if not collection.name.endswith((BUILDING, REPLACED))
    )


def revision(collection: chromadb.Collection) -> str:
    """A mark that changes whenever the contents do."""
    marked = (collection.metadata or {}).get("raven_revision")
    # Collections made before this mark existed only have their id and size.
    return marked or f"{collection.id}:{collection.count()}"


def _modify_notes(collection: chromadb.Collection, **notes) -> None:
    # Chroma refuses its own hnsw settings here, and keeps them without being told.
    kept = {k: v for k, v in (collection.metadata or {}).items() if not k.startswith("hnsw:")}
    collection.modify(metadata={**kept, **notes})


def mark_updating(collection: chromadb.Collection) -> None:
    """Note that an update has begun, in case it is stopped before the end."""
    _modify_notes(collection, raven_updating=True)


def was_interrupted(collection: chromadb.Collection) -> bool:
    return bool((collection.metadata or {}).get("raven_updating"))


def mark_changed(collection: chromadb.Collection) -> None:
    """Note that the contents are complete and new."""
    _modify_notes(collection, raven_revision=uuid.uuid4().hex, raven_updating=False)


def replace(database: chromadb.ClientAPI, name: str) -> None:
    """Put the finished rebuild of a collection in its place."""
    mark_changed(database.get_collection(name + BUILDING))
    if name in collection_names(database):
        database.get_collection(name).modify(name=name + REPLACED)
    finish_replacing(database)


def finish_replacing(database: chromadb.ClientAPI) -> None:
    """
    Do the rest of replace(). Raven also runs this when it starts and before an
    ingest, in case it was stopped halfway through.
    """
    names = {collection.name for collection in database.list_collections()}
    for name in {n.removesuffix(REPLACED).removesuffix(BUILDING) for n in names}:
        building, replaced = name + BUILDING, name + REPLACED
        if name not in names:
            # Only replace() marks a rebuild, so a marked one is complete.
            if building in names and (database.get_collection(building).metadata or {}).get("raven_revision"):
                database.get_collection(building).modify(name=name)
            elif replaced in names:
                database.get_collection(replaced).modify(name=name)
                continue
            else:
                continue
        if replaced in names:
            database.delete_collection(replaced)
