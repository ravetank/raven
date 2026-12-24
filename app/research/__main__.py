"""
Finds sources on the web for what you want to know.

    uv run python -m app.research "the best settings for a Roland Fantom 8 on stage"
    uv run python -m app.research "sourdough at high altitude" --start https://example.com/bread
    uv run python -m app.research --list            all research so far
    uv run python -m app.research --show NAME       what one of them found
    uv run python -m app.research --go-on NAME      go on with one that was stopped

It asks one question if a name could mean several things, says what it will
cost, and waits for your yes. What it finds is only a list: nothing is added to
a collection.
"""

import argparse
import sys

from app import offline
from app.errors import RavenError
from app.research.find import Research, estimate, every, folder_of
from app.research.request import KINDS
from app.research.search import service


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("request", nargs="?", help="what you want to know about, in your own words")
    parser.add_argument("--start", action="append", default=[], metavar="ADDRESS", help="a page or site to begin with")
    parser.add_argument("--without", action="append", default=[], metavar="SITE", help="a site you don't want")
    parser.add_argument("--limit", type=float, help="dollars that it may cost, instead of RESEARCH_LIMIT")
    parser.add_argument("--yes", action="store_true", help="begin without asking, also when a name is unclear")
    parser.add_argument("--list", action="store_true", help="all research so far")
    parser.add_argument("--show", metavar="NAME", help="what one of them found")
    parser.add_argument("--go-on", metavar="NAME", help="go on with one that was stopped")
    given = parser.parse_args()
    if given.list:
        for folder in every():
            run = Research.load(folder)
            print(f"{folder.name}: {run.subject.about}, {len(run.sources)} pages, {run.state}")
        return 0
    if given.show:
        show(Research.load(folder_of(given.show)))
        return 0
    if not given.request and not given.go_on:
        parser.error("say what you want to know about")
    offline.needs_the_internet("Research")

    if given.go_on:
        run = Research.load(folder_of(given.go_on))
    else:
        cost = estimate(given.limit)
        if service():
            print(f"{cost.searches} searches at most with {service().title}. {cost}")
        else:
            print("No search service is set, so Raven only follows links from the pages you gave.")
        if not given.yes and not _agreed("Begin?"):
            return 1
        run = Research.begin(given.request, given.start, given.without, given.limit)
    if run.subject.question:
        print(f"\n{run.subject.question}")
        for number, choice in enumerate(run.subject.choices, 1):
            print(f"  {number}. {choice}")
        said = "" if given.yes else input("Your answer, or its number: ").strip()
        if said.isdigit() and 0 < int(said) <= len(run.subject.choices):
            said = run.subject.choices[int(said) - 1]
        run.answer(said or run.subject.choices[0])
    print(f"\n{understood(run)}\n")
    try:
        run.run(lambda said: print(f"  {said}", flush=True))
    except KeyboardInterrupt:
        print(f"\nStopped. Go on with: uv run python -m app.research --go-on {run.folder.name}")
        return 130
    show(run)
    return 0


def understood(run: Research) -> str:
    subject = run.subject
    lines = [f"Looking for: {subject.about}"]
    if subject.wants:
        lines.append(f"About: {subject.wants}")
    lines += [f"{each['name'].capitalize()}: {each['value']}" for each in subject.limits]
    lines.append(f"In: {', '.join(KINDS[kind] for kind in subject.kinds)}")
    return "\n".join(lines)


def show(run: Research) -> None:
    print(f"\n{understood(run)}\n\n{len(run.sources)} pages read, in {run.folder}:\n")
    for source in run.sources:
        when = source.changed or source.published or "no date"
        print(f"- {source.title}\n  {source.url}\n  {source.kind}, {source.words} words, {when}, found by {'; '.join(source.found_by[:3])}")
    if run.refused:
        print(f"\n{len(run.refused)} pages that Raven couldn't read. You can open them yourself:\n")
        for each in run.refused:
            print(f"- {each.url}\n  {each.why}")
    print(f"\nSpent: ${run.purse.spent:.3f} of ${run.purse.limit:.2f}.{' ' + run.note if run.note else ''}")


def _agreed(question: str) -> bool:
    try:
        return input(f"{question} [y/N] ").strip().lower() in ("y", "yes")
    except EOFError:
        print("\nThere is nobody here to say yes. Use --yes to begin without asking.")
        return False


if __name__ == "__main__":
    try:
        sys.exit(main())
    except RavenError as error:
        sys.exit(f"✗ {error.message}")
