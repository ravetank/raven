"""
main.py
Entry point for the local RAG service.

Usage:
    uv run python main.py
"""

import logging
import sys
from pathlib import Path

import uvicorn

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config.settings import API_HOST, API_PORT

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    print(f"Starting Local RAG Service on {API_HOST}:{API_PORT}")
    uvicorn.run(
        "app.api:app",
        host=API_HOST,
        port=API_PORT,
        reload=False,
        log_level="info",
    )
