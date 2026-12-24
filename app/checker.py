"""
app/checker.py
Reads a finished answer again, sentence by sentence, beside what the model had
read, and says which sentences the documents don't clearly support.
"""

import math
from collections import Counter

from app.places import _telling
from app.store import Passage


def closest(sentence: str, passages: list[Passage], question: str = "") -> list[Passage]:
    """The passages, those that share the most telling words with the sentence first. Words of the question count a little."""
    words = [_telling(passage.about_and_text) for passage in passages]
    seen = Counter(word for found in words for word in found)
    said, asked = _telling(sentence), _telling(question)

    def worth(found: set[str]) -> float:
        return sum(math.log(1 + len(words) / seen[word]) * (2 if word[0].isdigit() else 1) * (1 if word in said else 0.3)
                   for word in found & (said | asked))

    order = sorted(range(len(passages)), key=lambda n: -worth(words[n]))
    return [passages[n] for n in order]
