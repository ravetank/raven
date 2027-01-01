"""
main.py
Starts Proofcrow for chat apps and assistants: uv run python main.py
It is the same as "proofcrow start".
"""

import sys

from app.cli import main

if __name__ == "__main__":
    sys.exit(main(["start"]))
