"""
app/ingest.py
Ingests markdown documents from data/raw/ into ChromaDB via LlamaIndex.

Usage:
    uv run python -m app.ingest                          # ingest all raw subdirs
    uv run python -m app.ingest --corpus kwaroran_RisuAI # ingest one corpus
    uv run python -m app.ingest --collection my_name     # override collection name
    uv run python -m app.ingest --reset                  # drop + rebuild collection
"""

import argparse
import json
import sys
from pathlib import Path

import chromadb
import tiktoken
import tiktoken
from llama_index.core import (
    SimpleDirectoryReader,
    StorageContext,
    VectorStoreIndex,
)
from llama_index.core.node_parser import MarkdownNodeParser, SentenceSplitter
from llama_index.core.schema import TextNode
from llama_index.embeddings.ollama import OllamaEmbedding
from llama_index.vector_stores.chroma import ChromaVectorStore

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from config.settings import (
    CHROMA_DIR,
    CHUNK_OVERLAP,
    CHUNK_SIZE,
    DEFAULT_COLLECTION,
    EMBED_MODEL,
    OLLAMA_BASE_URL,
    RAW_DIR,
)


# ── embedding model ────────────────────────────────────────────────────────────

def get_embed_model() -> OllamaEmbedding:
    return OllamaEmbedding(
        model_name=EMBED_MODEL,
        base_url=OLLAMA_BASE_URL,
        ollama_additional_kwargs={"mirostat": 0},
    )


# ── chroma client ──────────────────────────────────────────────────────────────

def get_chroma_client() -> chromadb.PersistentClient:
    CHROMA_DIR.mkdir(parents=True, exist_ok=True)
    return chromadb.PersistentClient(path=str(CHROMA_DIR))


# ── node construction ──────────────────────────────────────────────────────────

def load_nodes_from_dir(corpus_dir: Path) -> list[TextNode]:
    """
    Load all .md files from a corpus directory, parse with markdown-aware
    splitter first, then fall back to sentence splitter for oversized chunks.
    Attaches source metadata from the .meta.json sidecar if present.
    """
    md_files = sorted(list(corpus_dir.glob("*.md")) + list(corpus_dir.glob("*.txt")))
    if not md_files:
        print(f"  No .md files found in {corpus_dir}")
        return []

    print(f"  Loading {len(md_files)} markdown files from {corpus_dir.name}")

    # load metadata sidecars into a lookup by stem
    meta_lookup: dict[str, dict] = {}
    for meta_file in corpus_dir.glob("*.meta.json"):
        try:
            data = json.loads(meta_file.read_text(encoding="utf-8"))
            meta_lookup[meta_file.stem.replace(".meta", "")] = data
        except Exception:
            pass

    # LlamaIndex document loader
    reader = SimpleDirectoryReader(
        input_files=[str(f) for f in md_files],
        encoding="utf-8",
    )
    documents = reader.load_data()

    def _sanitize_meta(meta: dict) -> dict:
        """
        ChromaDB only accepts str/int/float/None as metadata values.
        Convert lists to comma-separated strings, drop anything else.
        """
        clean = {}
        for k, v in meta.items():
            if isinstance(v, (str, int, float)) or v is None:
                clean[k] = v
            elif isinstance(v, list):
                clean[k] = ", ".join(str(i) for i in v) if v else ""
            elif isinstance(v, bool):
                clean[k] = str(v)
            else:
                clean[k] = str(v)
        return clean

    # attach sidecar metadata to each document
    for doc in documents:
        stem = Path(doc.metadata.get("file_name", "")).stem
        if stem in meta_lookup:
            doc.metadata.update(_sanitize_meta(meta_lookup[stem]))

    # ── two-pass chunking ──────────────────────────────────────────────────────
    # Pass 1: markdown-aware split on heading boundaries
    md_parser = MarkdownNodeParser()
    md_nodes = md_parser.get_nodes_from_documents(documents)

    # Use cl100k_base as a conservative token counter (nomic uses similar BPE)
    _enc = tiktoken.get_encoding("cl100k_base")

    def count_tokens(text: str) -> int:
        return len(_enc.encode(text))

    # Pass 2: sentence splitter to break down any nodes still over CHUNK_SIZE
    # Use exact token count — no fudge factor
    sentence_splitter = SentenceSplitter(
        chunk_size=CHUNK_SIZE,
        chunk_overlap=CHUNK_OVERLAP,
    )
    final_nodes = []
    for node in md_nodes:
        if count_tokens(node.text) > CHUNK_SIZE:
            from llama_index.core import Document as LIDocument
            tmp_doc = LIDocument(text=node.text, metadata=node.metadata)
            sub_nodes = sentence_splitter.get_nodes_from_documents(
                [tmp_doc]
            )
            for sub in sub_nodes:
                sub.metadata.update(node.metadata)
            final_nodes.extend(sub_nodes)
        else:
            final_nodes.append(node)

    print(f"  Produced {len(final_nodes)} chunks from {len(documents)} documents")
    return final_nodes


# ── ingestion ──────────────────────────────────────────────────────────────────

def ingest_corpus(
    corpus_dir: Path,
    collection_name: str,
    reset: bool = False,
) -> int:
    """
    Ingest all markdown files in corpus_dir into a ChromaDB collection.
    Returns the number of nodes ingested.
    """
    print(f"\nIngesting corpus: {corpus_dir.name}")
    print(f"  → collection: {collection_name}")

    chroma_client = get_chroma_client()

    if reset:
        try:
            chroma_client.delete_collection(collection_name)
            print(f"  ✓ Dropped existing collection '{collection_name}'")
        except Exception:
            pass

    chroma_collection = chroma_client.get_or_create_collection(
        name=collection_name,
        metadata={"hnsw:space": "cosine"},
    )

    vector_store = ChromaVectorStore(chroma_collection=chroma_collection)
    storage_context = StorageContext.from_defaults(vector_store=vector_store)
    embed_model = get_embed_model()

    nodes = load_nodes_from_dir(corpus_dir)
    if not nodes:
        print("  ✗ No nodes to ingest — skipping")
        return 0

    print(f"  Embedding {len(nodes)} chunks via {EMBED_MODEL} ...")
    print(f"  (this may take a minute)")

    index = VectorStoreIndex(
        nodes,
        storage_context=storage_context,
        embed_model=embed_model,
        show_progress=True,
    )

    # verify count
    count = chroma_collection.count()
    print(f"  ✓ Collection '{collection_name}' now contains {count} vectors")
    return count


# ── entry point ────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="RAG ingestion pipeline")
    parser.add_argument(
        "--corpus",
        default=None,
        help="Name of subdirectory under data/raw/ to ingest (default: all)",
    )
    parser.add_argument(
        "--collection",
        default=None,
        help="ChromaDB collection name (default: derived from corpus dir name)",
    )
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Drop and rebuild the collection from scratch",
    )
    args = parser.parse_args()

    if args.corpus:
        corpus_dirs = [RAW_DIR / args.corpus]
    else:
        corpus_dirs = [d for d in RAW_DIR.iterdir() if d.is_dir()]

    if not corpus_dirs:
        print(f"No corpus directories found under {RAW_DIR}")
        sys.exit(1)

    total = 0
    for corpus_dir in corpus_dirs:
        if not corpus_dir.exists():
            print(f"✗ Corpus directory not found: {corpus_dir}")
            continue

        # derive collection name: use explicit arg only if single corpus
        if args.collection and len(corpus_dirs) == 1:
            collection_name = args.collection
        else:
            # normalise dir name to valid collection name
            collection_name = corpus_dir.name.lower().replace("-", "_")
            # map known corpus dirs to friendly names
            if "risuai" in collection_name or "kwaroran" in collection_name:
                collection_name = DEFAULT_COLLECTION

        total += ingest_corpus(corpus_dir, collection_name, reset=args.reset)

    print(f"\n{'─'*60}")
    print(f"Ingestion complete. Total vectors in store: {total}")


if __name__ == "__main__":
    main()