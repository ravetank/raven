"""
app/thinking.py
Takes a model's thinking out of its answer. Most servers keep the two apart,
but some send both as one text, with the thinking first and between tags.
"""

import re

OPENINGS = ("<think>", "<thinking>", "[THINK]")
CLOSINGS = {"<think>": "</think>", "<thinking>": "</thinking>", "[THINK]": "[/THINK]"}


def without(text: str) -> str:
    """The answer alone."""
    remover = Remover()
    text = remover.add(text) + remover.rest()
    # Some chat templates open the thinking themselves, so only its end is in the text
    return re.sub(r"^.*?(</think>|</thinking>|\[/THINK\])\s*", "", text, flags=re.S)


class Remover:
    """The same for an answer that arrives in pieces."""

    def __init__(self) -> None:
        self._held = ""
        self._closing = ""  # what ends the thinking, while it is going on
        self._answering = False

    def add(self, piece: str) -> str:
        """Take in a piece, and give back what of the answer can be shown now."""
        if self._answering:
            return piece
        self._held += piece
        if not self._closing:
            begun = self._held.lstrip()
            opening = next((o for o in OPENINGS if begun.startswith(o)), "")
            if not opening:
                if any(o.startswith(begun) for o in OPENINGS):
                    return ""  # it may still become the start of a tag
                return self._answer(self._held)
            self._closing = CLOSINGS[opening]
        _, closed, after = self._held.partition(self._closing)
        if not closed or not after.strip():
            return ""
        return self._answer(after.lstrip())

    def rest(self) -> str:
        """What is left when nothing more comes. Thinking that never ended isn't an answer."""
        return "" if self._closing or self._answering else self._answer(self._held)

    def _answer(self, text: str) -> str:
        self._answering, self._held = True, ""
        return text
