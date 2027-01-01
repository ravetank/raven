"""
app/trying.py
Lets a model do a small piece of its work, so that the app can say whether a
choice works before it is kept. It runs as a program of its own, with the
values from the fields in the place of the settings: python -m app.trying JOB
"""

import contextlib
import json
import sys
import time

from app import model_server
from app.errors import ProofcrowError
from config import settings

READY = [{"role": "user", "content": "Reply with one short sentence that says you are ready."}]


def _writer(server: model_server.Server) -> str:
    said = model_server.complete(READY, {"max_tokens": min(1500, settings.MAX_NEW_TOKENS)}, server)
    return f"{server.model or 'The model'} answered: “{' '.join(said.text.split())[:160]}”"


def answer() -> str:
    return _writer(model_server.ANSWERS)


def facts() -> str:
    from app.facts import reader

    return _writer(reader())


def research() -> str:
    from app.research.model import planner

    return _writer(planner())


def embed() -> str:
    from app.embedder import Embedder

    near, far, question = (Embedder().passages(["The kettle boils water for tea."])[0], Embedder().passages(["The law was passed in spring."])[0],
                           Embedder().questions(["How do I make tea?"])[0])

    def alike(one: list[float], other: list[float]) -> float:
        length = lambda numbers: sum(each * each for each in numbers) ** .5 or 1  # noqa: E731
        return sum(a * b for a, b in zip(one, other, strict=True)) / length(one) / length(other)

    if alike(question, near) <= alike(question, far):
        return f"{settings.EMBED_MODEL} answers, but it put the wrong one of two sentences nearer to a question. Is it a model for searching?"
    return f"{settings.EMBED_MODEL} works, with {len(question)} numbers for each text."


def reranker() -> str:
    from app.reranker import get_reranker

    if not settings.RERANKER_MODEL:
        return "Nothing sorts what was found. The order comes from meaning and words alone."
    good, bad = get_reranker().score(["How do I make tea?"], ["The kettle boils water for tea.", "The law was passed in spring."])[0]
    return f"{settings.RERANKER_MODEL} works." if good > bad else f"{settings.RERANKER_MODEL} answers, but it put the wrong one of two sentences first."


def checker() -> str:
    from app.checker import get_checker

    if not settings.CHECKER_MODEL:
        return "Without a model, Proofcrow only looks for numbers and names that stand nowhere in your documents."
    right, wrong = (get_checker().score(["The Tern 3 weighs 4.2 kg."], sentence)[0] for sentence in ("The Tern 3 weighs 4.2 kg.", "The Tern 3 weighs 9 kg."))
    return f"{settings.CHECKER_MODEL} works." if right > wrong else f"{settings.CHECKER_MODEL} runs, but it took a wrong sentence for a right one."


def scan() -> str:
    from PIL import Image, ImageDraw

    from app.reading import scan_reader

    reader = scan_reader()
    if not reader:
        return "The small reader does it on this computer. It needs no server."
    page = Image.new("RGB", (640, 90), "white")
    ImageDraw.Draw(page).text((24, 22), "Water boils at 100 degrees", fill="black", font_size=38)
    said = reader.read([(page, "OCR:", 100)])[0]
    return f"{settings.SCAN_MODEL} read a test picture as “{' '.join(said.split())[:120]}”" + ("." if "100" in said else ", which isn’t what it says.")


def search() -> str:
    from app.research.search import Purse, price, search, service

    chosen = service()
    if not chosen:
        return "No service is chosen. Research then follows links from the pages that you name."
    found = search("how to brew tea", Purse(price(chosen)))
    cost = price(chosen)
    return f"{chosen.title} found {len(found)} pages for a test search" + (f", which cost about {cost:.3f} dollars." if cost else ".")


WORK = {"ANSWER": answer, "EMBED": embed, "RERANKER": reranker, "CHECKER": checker, "SCAN": scan, "FACTS": facts, "RESEARCH": research, "SEARCH": search}


def main() -> int:
    began = time.monotonic()
    with contextlib.redirect_stdout(sys.stderr):  # what a library prints is not the answer
        try:
            told = {"works": True, "said": WORK[sys.argv[1]]()}
        except ProofcrowError as error:
            told = {"works": False, "said": error.message}
    print(json.dumps(told | {"working": round(time.monotonic() - began, 1)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
