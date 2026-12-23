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
from app import access
from config.settings import API_HOST, API_PORT

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    print(f"Starting Local RAG Service on {API_HOST}:{API_PORT}")
    if not access.is_this_computer(API_HOST):
        access.get_key()  # make it now, so that it can be copied into the apps
        print("Other computers can reach Raven, and need its key. "
              + ("It is the one you set." if access.API_KEY else f"It is in {access.KEY_FILE}"))
    uvicorn.run(
        "app.api:app",
        host=API_HOST,
        port=API_PORT,
        reload=False,
        ws="none",  # Raven has no websockets
        log_level="info",
    )
