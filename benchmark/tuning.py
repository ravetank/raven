"""
benchmark/tuning.py
What the search finds for every question before anything is put in order: the
places in the search by meaning and by words, and the reranker's score. Any
way of ordering can then be tried in a moment.

    uv run python -m benchmark.tuning gather gathered.json
"""

import argparse
import json
from pathlib import Path

from benchmark.question_set import proves, read_all

DEPTH = 50


def gather(part: str) -> list[dict]:
    from benchmark import run

    number, parts = map(int, part.split("/"))
    questions = [q for q in read_all() if q.answerable]
    run.set_up([])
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


def main() -> None:
    parser = argparse.ArgumentParser(description="Gather what tuning works on")
    parser.add_argument("what", choices=["gather"])
    parser.add_argument("save", type=Path)
    parser.add_argument("--part", default="1/1")
    args = parser.parse_args()
    args.save.write_text(json.dumps(gather(args.part)), encoding="utf-8")


if __name__ == "__main__":
    main()
