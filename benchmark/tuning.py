"""
benchmark/tuning.py
What the search finds for every question before anything is put in order: the
places in the search by meaning and by words, and the reranker's score. Any
way of ordering can then be tried in a moment.

    uv run python -m benchmark.tuning gather gathered.json
"""

import argparse
import json
import logging
import time
from pathlib import Path

from benchmark.question_set import proves, read_all

DEPTH = 50


def reranked(part: str, room: int) -> list[dict]:
    """What the reranker in the settings makes of the passages that the search would show it, in the right collection."""
    from benchmark import run

    number, parts = map(int, part.split("/"))
    questions = [q for q in read_all() if q.answerable]
    run.build(list(dict.fromkeys(q.collection for q in questions)))
    from app import ordering
    from app.embedder import get_embedder
    from app.reranker import get_reranker
    from app.store import Collection

    embedder, reranker, made = get_embedder(), get_reranker(), []
    for q in questions[number - 1::parts]:
        collection, vector = Collection(f"benchmark_{q.collection}", embedder.name), embedder.questions([q.ask])[0]
        both = collection.by_meaning(vector, room), collection.by_words(q.ask, room)
        found = {p.id: p for passages in both for p in passages}
        listed = [found[key] for key in ordering.shortlist([[(p.id, p.score) for p in passages] for passages in both], room)]
        began = time.perf_counter()
        scores = reranker.score([q.ask], [p.about_and_text for p in listed])[0]
        made.append({"id": q.id, "seconds": round(time.perf_counter() - began, 2),
                     "scores": [[p.source, p.file, p.number, round(float(score), 6)] for p, score in zip(listed, scores, strict=True)]})
        if len(made) % 20 == 0:
            print(len(made), "questions", flush=True)
    return made


def gather(part: str) -> list[dict]:
    from benchmark import run

    number, parts = map(int, part.split("/"))
    questions = [q for q in read_all() if q.answerable]
    run.build(list(dict.fromkeys(q.collection for q in questions)))
    from app.embedder import get_embedder
    from app.reranker import get_reranker
    from app.splitting import count_tokens
    from app.store import Collection

    embedder, reranker, made = get_embedder(), get_reranker(), []
    for q in questions[number - 1::parts]:
        vector, scores = embedder.questions([q.ask])[0], {}
        for where in (f"benchmark_{q.collection}", run.TOGETHER):
            collection = Collection(where, embedder.name)
            meaning, words = collection.by_meaning(vector, DEPTH), collection.by_words(q.ask, DEPTH)
            found = {p.id: p for p in [*meaning, *words]}
            place = {key: at for at, key in enumerate(found)}
            new = [p for p in found.values() if (p.source, p.file, p.number) not in scores]
            scores |= {(p.source, p.file, p.number): score for p, score in
                       zip(new, reranker.score([q.ask], [p.about_and_text for p in new])[0] if new else [], strict=True)}
            files = {file: at for at, file in enumerate(dict.fromkeys((p.source, p.file) for p in found.values()))}
            made.append({
                "id": q.id, "collection": q.collection, "kind": q.kind, "parts": len(q.proof), "where": "own" if where != run.TOGETHER else "everything",
                "meaning": [[place[p.id], round(p.score, 4)] for p in meaning], "words": [[place[p.id], round(p.score, 3)] for p in words],
                "rerank": [round(float(scores[p.source, p.file, p.number]), 5) for p in found.values()],
                "tokens": [count_tokens(p.about_and_text) for p in found.values()],
                "file": [files[p.source, p.file] for p in found.values()], "number": [p.number for p in found.values()],
                "proves": [sorted(proves(p.source, p.file, p.text, q)) for p in found.values()],
            })
    return made


def ask_about(part: str, count: int) -> list[dict]:
    """Questions that a model writes about the benchmark's collections, and what the search finds for them."""
    from benchmark import run

    number, parts = map(int, part.split("/"))
    names = sorted({q.collection for q in read_all()})[number - 1::parts]
    run.build(names)
    from dataclasses import asdict

    from app import tuning
    from app.embedder import get_embedder
    from app.store import Collection

    made = []
    for name in names:
        collection = Collection(f"benchmark_{name}", get_embedder().name)
        asked = tuning.questions_about(collection, count, print)
        made += [{"collection": name, **asdict(each), **asdict(tuning.case_for(each, collection))} for each in asked]
        print(name, len(asked), "questions, and the answer came up for", sum(bool(each["right"]) for each in made if each["collection"] == name), flush=True)
    return made


def main() -> None:
    parser = argparse.ArgumentParser(description="Gather what tuning works on")
    parser.add_argument("what", choices=["gather", "ask", "rerank"])
    parser.add_argument("save", type=Path)
    parser.add_argument("--part", default="1/1")
    parser.add_argument("--count", type=int, default=60, help="passages of each collection to ask about")
    parser.add_argument("--show", action="store_true", help="show the questions that are left out")
    parser.add_argument("--room", type=int, default=30, help="passages that the reranker gets")
    parser.add_argument("--set", action="append", default=[], metavar="NAME=VALUE")
    args = parser.parse_args()
    from benchmark import run

    run.set_up(args.set, run.WHERE_IT_RUNS)
    if args.show:
        logging.basicConfig(level=logging.INFO)
        logging.getLogger("raven").setLevel(logging.DEBUG)
    made = {"gather": lambda: gather(args.part), "ask": lambda: ask_about(args.part, args.count), "rerank": lambda: reranked(args.part, args.room)}[args.what]()
    args.save.write_text(json.dumps(made), encoding="utf-8")


if __name__ == "__main__":
    main()
