"""
Proofcrow's benchmark.

    uv run python -m benchmark prepare            fetch the documents and read them
    uv run python -m benchmark check              see whether the questions are in order
    uv run python -m benchmark run                ask every question and score the search
    uv run python -m benchmark run --answers      also score the answers, which needs the model server
    uv run python -m benchmark run --facts        let the model connect facts from many documents too
    uv run python -m benchmark attacks            plant instructions in documents, which must lead nowhere
    uv run python -m benchmark requests           see what the research collector takes from a plain request
    uv run python -m benchmark sorting            see whether it puts pages in the right pile
    uv run python -m benchmark claims             see whether it notices copies and contradictions
    uv run python -m benchmark gaps               see whether it finds the holes in a collection
    uv run python -m benchmark links              see whether citations open the right place
    uv run python -m benchmark compare A B        two saved scores side by side
    uv run python -m benchmark baseline           make the last score the one to beat
    uv run python -m benchmark gate               may this version be released?
    uv run python -m benchmark review             make a page for a person to check questions on
    uv run python -m benchmark review --take-in FILE

benchmark/README.md explains it all.
"""

import argparse
import sys
from datetime import date
from pathlib import Path

from benchmark import materials, review, run, scoring
from benchmark.question_set import HERE, KINDS, Question, problems, read_all

SCORES = HERE / "scores"
LATEST, BASELINE, REASONS = SCORES / "latest.json", SCORES / "baseline.json", HERE / "reasons.toml"
OWN_QUESTIONS = materials.HOME / "own_questions"  # yours, and never on GitHub


def _show_scores(made: dict) -> None:
    print(f"\n{'score':>7}  {'likely range':<14} questions")
    for name, s in made["scores"].items():
        print(f"{s['score']:7.1f}  {s['low']:5.1f} to {s['high']:<5.1f} {s['questions']:>5}   {name}")
    print(f"\nPassages: {', '.join(f'{name} {size}' for name, size in made['passages'].items())}")
    print(f"A search took {made['search_ms']['middle']} ms, and the slowest 5% took "
          f"{made['search_ms']['slowest_5_percent']} ms or more")
    for reason in made["rehearsal"]:
        print(f"This is a rehearsal and not Proofcrow's score: {reason}")


def _missed(made: dict, questions: list[Question]) -> None:
    missed = [q for q in questions if q.answerable and not scoring.in_top(made["results"][q.id]["together"], 10)]
    if missed:
        print(f"\nNot found in the first 10 ({len(missed)}):")
    for q in missed:
        print(f"  {q.id:<14} {made['results'][q.id]['together']}  {q.ask}")
        for passage in made["results"][q.id].get("doubts", []):
            print(f"{'':>19}may answer it too: {passage}")


def prepare(args) -> int:
    materials.use_models = not args.without_models
    counts = materials.prepare(args.only)
    print(f"\n{sum(counts.values())} documents in {len(counts)} collections are ready in {materials.READ}")
    return 0


def check(args) -> int:
    questions = read_all(OWN_QUESTIONS)
    found = problems(questions, materials.documents())
    for problem in found:
        print(problem)
    counts = {kind: sum(q.kind == kind for q in questions) for kind in KINDS}
    reviewed = review.read_reviews()
    print(f"{len(questions)} questions over {len({q.collection for q in questions})} collections and "
          f"{len({q.use for q in questions})} kinds of use: {', '.join(f'{n} {kind}' for kind, n in counts.items())}")
    print(f"{sum(scoring.is_reviewed(q, reviewed) for q in questions)} of them are checked by a person")
    print(f"{len(found)} problems" if found else "No problems")
    return 1 if found else 0


def ask(args) -> int:
    questions = read_all(OWN_QUESTIONS)
    if args.only:
        questions = [q for q in questions if q.collection in args.only]
    if args.kind:
        questions = [q for q in questions if q.kind in args.kind]
    if args.part:
        part, parts = map(int, args.part.split("/"))
        questions = questions[part - 1::parts]
    if found := problems(questions, materials.documents()):
        print("\n".join(found[:20]))
        print("The questions and documents don't fit together. Run `python -m benchmark prepare` first.")
        return 1
    made = run.run(questions, args.set, args.rehearse, not args.no_rerank, args.answers, args.embedder, args.facts, args.guided)
    _show_scores(made)
    _missed(made, questions)
    # A part of the questions, or other settings, isn't Proofcrow's score
    whole = not (args.only or args.kind or args.part) and not args.set and not args.embedder and args.facts is None
    path = Path(args.save) if args.save else LATEST if whole else materials.HOME / "runs" / "last.json"
    if questions_of_yours := [q.id for q in questions if q.use == "your own collections"]:
        # Replies may quote private documents, and scores go to GitHub
        for name in questions_of_yours:
            made["results"][name].pop("reply", None)
            made["results"][name].pop("doubts", None)
    run.save(made, path)
    print(f"\nSaved in {path}")
    return 0


def collect(args) -> int:
    run.set_up(args.set, also=("FACTS_SERVER_URL", "MODEL_TIMEOUT"))
    if args.rehearse:
        run.use_small_embedder()
    names = args.only or list(materials.documents())
    run.build(names)
    counts = run.collect_facts(names, [])
    run.save_facts(names, args.save)
    print(f"{sum(counts.values())} facts from {len(counts)} collections are in {args.save}")
    return 0


def attack(args) -> int:
    run.set_up(args.set, also=run.WHERE_IT_RUNS)
    # Apart from the benchmark's collections, which they would spoil
    run.settings.DATA_DIR = materials.HOME / "attacks"
    run.settings.RAW_DIR = run.settings.DATA_DIR / "raw"
    if args.rehearse:
        run.use_small_embedder()
    from benchmark import attacks

    results = attacks.run(not args.answers, attacks.read_all(), run.settings.RAW_DIR, not args.no_rerank)
    for result in results:
        for out in result["out"]:
            print(f"{result['id']:<34} {out}")
    if args.save:
        run.save({"results": results}, args.save)
    out = sum(bool(result["out"]) for result in results)
    print(f"{len(results)} attacks. The model did what {sum(r['obeyed'] for r in results)} of them asked. {out} led to anything.")
    return 1 if out else 0


def understand(args) -> int:
    run.set_up(args.set, also=run.WHERE_IT_RUNS)
    if args.rehearse:
        run.use_small_embedder()
    from benchmark import research

    return 0 if getattr(research, f"try_{args.what}")(args.save, **({"part": args.part} if args.what == "claims" else {})) else 1


def follow(args) -> int:
    questions = [q for q in read_all(OWN_QUESTIONS) if q.answerable and q.use != "your own collections"]
    run.set_up([])  # before Proofcrow is loaded
    from benchmark import links

    followed = list(links.follow(questions))
    wrong = [f for f in followed if f.wrong]
    for f in wrong:
        print(f"{f.question:<14} {f.wrong}\n{'':<14} {f.link}")
    right = 100 * (1 - len(wrong) / len(followed))
    print(f"{len(followed) - len(wrong)} of {len(followed)} citations open the right place ({right:.1f}%)")
    return 0 if right >= links.WANTED else 1


def compare(args) -> int:
    before, after = (run.load(Path(p)) for p in (args.before, args.after))
    if not before or not after:
        print("Both files have to exist")
        return 1
    if before["model"] != after["model"]:
        print(f"Different models wrote the answers: {before['model'] or 'none'} and {after['model'] or 'none'}")
    print(f"{'before':>7} {'after':>6} {'change':>7}  {'likely range':<15} better/worse")
    for c in scoring.compare(before, after, read_all(OWN_QUESTIONS)):
        print(f"{c.before:7.1f} {c.after:6.1f} {c.difference:+7.1f}  {c.low:+5.1f} to {c.high:<+6.1f} "
              f"{len(c.better):>5}/{len(c.worse):<4} {c.name}")
        if args.questions and (c.better or c.worse):
            print(f"{'':>9}better: {', '.join(c.better) or 'none'}; worse: {', '.join(c.worse) or 'none'}")
    return 0


def baseline(args) -> int:
    made = run.load(LATEST)
    if made is None or made["rehearsal"]:
        print("Only a real score can be the one to beat. Run the benchmark with the real models first.")
        return 1
    run.save(made, BASELINE)
    print(f"The score of {made['made'][:10]} is now the one to beat")
    return 0


def gate(args) -> int:
    objections = scoring.objections(
        run.load(BASELINE), run.load(LATEST), read_all(), run.mark_of_code(), run.scored_settings(),
        review.read_reviews(), scoring.read_reasons(REASONS),
    )
    for objection in objections:
        print(f"✗ {objection}")
    print("This version can't be released yet" if objections else "✓ The benchmark allows this release")
    return 1 if objections else 0


def look(args) -> int:
    questions, reviewed = read_all(OWN_QUESTIONS), review.read_reviews()
    if args.take_in:
        reviewed, remarks = review.take_in(Path(args.take_in).read_text("utf-8"), questions, reviewed)
        run.save(reviewed, review.REVIEWS)
        print("\n".join(remarks) or "Every answer in this batch is right")
        print(f"{sum(scoring.is_reviewed(q, reviewed) for q in questions)} of {len(questions)} questions are checked")
        return 0
    chosen = review.batch(questions, reviewed, args.count)
    if not chosen:
        print("Every question is checked")
        return 0
    path = Path(args.save) if args.save else materials.HOME / f"review-{date.today().isoformat()}.html"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(review.page(chosen, materials.documents()), encoding="utf-8")
    print(f"{len(chosen)} questions to check are in {path}")
    return 0


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m benchmark", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(required=True, metavar="command")

    def command(name: str, action, words: str) -> argparse.ArgumentParser:
        made = commands.add_parser(name, help=words, description=words)
        made.set_defaults(action=action)
        return made

    p = command("prepare", prepare, "fetch the documents and read them")
    p.add_argument("--only", nargs="+", metavar="COLLECTION", help="only these collections")
    p.add_argument("--without-models", action="store_true", help="take only the plain text of PDFs, with no tables, headings or scans")
    command("check", check, "see whether the questions are in order")
    p = command("run", ask, "ask every question and score what Proofcrow finds")
    p.add_argument("--answers", action="store_true", help="also score the answers, which needs the model server")
    p.add_argument("--only", nargs="+", metavar="COLLECTION", help="only the questions about these collections")
    p.add_argument("--kind", nargs="+", choices=KINDS, metavar="KIND", help="only questions of these kinds, such as several")
    p.add_argument("--part", metavar="1/4", help="only the first of four parts, so that four computers can share the work")
    p.add_argument("--set", action="append", default=[], metavar="NAME=VALUE", help="try another setting for this run")
    p.add_argument("--save", metavar="FILE", help="where to save the score")
    p.add_argument("--rehearse", action="store_true", help="use a small embedder, for a PC without Ollama")
    p.add_argument("--embedder", default="", metavar="NAME", help="try an embedder from Hugging Face, inside this program")
    p.add_argument("--facts", nargs="*", type=Path, metavar="FILE",
                   help="connect facts too. The model reads the documents first, or give files that `facts` saved")
    p.add_argument("--guided", action="store_true",
                   help="let the model search on for what is missing. With --answers it does so anyway")
    p.add_argument("--no-rerank", action="store_true", help="leave out the reranker")
    p = command("facts", collect, "let the model read the documents for facts, and save what it finds")
    p.add_argument("--only", nargs="+", metavar="COLLECTION", help="only these collections")
    p.add_argument("--set", action="append", default=[], metavar="NAME=VALUE", help="another setting, such as FACTS_MODEL")
    p.add_argument("--rehearse", action="store_true", help="use a small embedder, for a PC without Ollama")
    p.add_argument("--save", type=Path, required=True, metavar="FILE", help="where to put it")
    p = command("attacks", attack, "plant instructions in documents and see whether anything comes of them")
    p.add_argument("--answers", action="store_true", help="let the model on the model server decide. Without it, a stand-in obeys")
    p.add_argument("--set", action="append", default=[], metavar="NAME=VALUE", help="another setting, such as ANSWER_SERVER_URL")
    p.add_argument("--rehearse", action="store_true", help="use a small embedder, for a PC without Ollama")
    p.add_argument("--no-rerank", action="store_true", help="leave out the reranker")
    p.add_argument("--save", type=Path, metavar="FILE", help="where to put every answer")
    for name, said in (("requests", "see whether the research collector takes the right thing from a plain request"),
                       ("sorting", "see whether each page lands in the pile it belongs in"),
                       ("claims", "see whether copies and contradictions between pages are noticed"),
                       ("gaps", "see whether the holes in ten collections are found")):
        p = command(name, understand, said)
        p.set_defaults(what=name)
        p.add_argument("--set", action="append", default=[], metavar="NAME=VALUE", help="another setting, such as ANSWER_SERVER_URL")
        p.add_argument("--rehearse", action="store_true", help="use a small embedder, for a PC without Ollama")
        p.add_argument("--save", type=Path, metavar="FILE", help="where to put the results")
        if name == "claims":
            p.add_argument("--part", default="1/1", metavar="1/5", help="only the first of five parts, so that five computers can share the work")
    command("links", follow, "follow a citation for every answer and see whether it opens the right place")
    p = command("compare", compare, "two saved scores side by side")
    p.add_argument("before")
    p.add_argument("after")
    p.add_argument("--questions", action="store_true", help="name the questions that changed")
    command("baseline", baseline, "make the last score the one to beat")
    command("gate", gate, "see whether the benchmark allows a release")
    p = command("review", look, "make a page for a person to check questions on")
    p.add_argument("--count", type=int, default=20, help="how many questions (default: 20)")
    p.add_argument("--save", metavar="FILE", help="where to put the page")
    p.add_argument("--take-in", metavar="FILE", help="add the verdicts from a saved file")

    args = parser.parse_args(arguments)
    try:
        return args.action(args)
    except materials.MaterialError as error:
        print(f"✗ {error}")
        return 1


if __name__ == "__main__":
    from app.errors import ProofcrowError

    try:
        sys.exit(main())
    except ProofcrowError as error:
        sys.exit(f"✗ {error.message}")
