"""
Finds sources on the web for what you want to know.

    uv run python -m app.research "the best settings for a Roland Fantom 8 on stage"
    uv run python -m app.research "sourdough at high altitude" --start https://example.com/bread
    uv run python -m app.research --list            all research so far
    uv run python -m app.research --show NAME       what one of them found
    uv run python -m app.research --go-on NAME      go on with one that was stopped
    uv run python -m app.research --show NAME --stop related      be less strict
    uv run python -m app.research --show NAME --never Haswell     add a rule that always holds
    uv run python -m app.research --show NAME --claims            see what the pages agree on
    uv run python -m app.research --topics NAME     what lies beside it that you didn't ask for
    uv run python -m app.research --gaps fantom     what is missing in a collection
    uv run python -m app.research --collect NAME --into fantom --pages 1 3 5-9

It asks one question if a name could mean several things, says what it will
cost, and waits for your yes. What it finds is only a list. Pages get into a
collection when you name them with --collect, and in no other way.
"""

import argparse
import os
import sys

from app import offline
from app.errors import ProofcrowError
from app.research import claims, explore, review
from app.research.find import Research, Source, estimate, every, folder_of
from app.research.request import KINDS
from app.research.search import service
from app.research.sort import STOPS, stops


def main() -> int:
    parser = argparse.ArgumentParser(prog=os.environ.get("PROOFCROW_COMMAND"), description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("request", nargs="?", help="what you want to know about, in your own words")
    parser.add_argument("--start", action="append", default=[], metavar="ADDRESS", help="a page or site to begin with")
    parser.add_argument("--without", action="append", default=[], metavar="SITE", help="a site you don't want")
    parser.add_argument("--limit", type=float, help="dollars that it may cost, instead of RESEARCH_LIMIT")
    parser.add_argument("--yes", action="store_true", help="begin without asking, also when a name is unclear")
    parser.add_argument("--list", action="store_true", help="all research so far")
    parser.add_argument("--show", metavar="NAME", help="what one of them found")
    parser.add_argument("--go-on", metavar="NAME", help="go on with one that was stopped")
    parser.add_argument("--stop", choices=STOPS, help="how strict to be")
    parser.add_argument("--never", action="append", default=[], metavar="WHAT", help="a rule: pages about this never fit")
    parser.add_argument("--only", action="append", default=[], metavar="WHAT", help="a rule: pages always have to fit this")
    parser.add_argument("--claims", action="store_true", help="compare what the pages claim")
    parser.add_argument("--remove", nargs="+", default=[], metavar="NUMBER", help="pages to take off the list, also in later research")
    parser.add_argument("--topics", metavar="NAME", help="suggest side topics for a piece of research")
    parser.add_argument("--gaps", metavar="COLLECTION", help="say what is missing in a collection")
    parser.add_argument("--collect", metavar="NAME", help="put pages of this research into a collection")
    parser.add_argument("--into", metavar="COLLECTION", help="the collection for --collect")
    parser.add_argument("--pages", nargs="+", default=[], metavar="NUMBER", help="the pages for --collect, such as 1 3 5-9")
    given = parser.parse_args()
    if given.list:
        for folder in every():
            run = Research.load(folder)
            print(f"{folder.name}: {run.subject.about}, {len(run.sources)} pages, {run.state}")
        if not every():
            print('Nothing is researched yet. Begin with: proofcrow research "what you want to know"')
        return 0
    if given.collect:
        if not given.into or not given.pages:
            parser.error("say where to, and which pages: --into COLLECTION --pages 1 3 5-9")
        run = Research.load(folder_of(given.collect))
        result = review.collect(run, given.into, [each.url for each in _numbered(run, given.pages)], print)
        print(f"\n{len(result.saved)} pages are in the collection {result.collection}, which has {result.passages} passages now.")
        return 0 if result.saved else 1
    if given.topics:
        run = Research.load(folder_of(given.topics))
        found = explore.side_topics(run)
        run.topics = [topic.as_dict() for topic in found]
        run.save()
        _suggest(found)
        return 0
    if given.gaps:
        overview = explore.gaps(given.gaps)
        print(f"{overview.collection} has {overview.documents} documents. This seems to be missing:\n")
        _suggest(overview.gaps)
        for said, listed in (("Also named, without a document of its own", [f"{each.topic}: {each.why}" for each in overview.clues]),
                             ("Only touched", [f"{each['document']} ({each['words']} words)" for each in overview.thin]),
                             ("Old", [f"{each['document']} ({each['date']})" for each in overview.old]),
                             ("Asked without an answer", [each["question"] for each in overview.unanswered[:20]])):
            if listed:
                print(f"{said}:\n" + "\n".join(f"- {each}" for each in listed) + "\n")
        return 0
    if given.show:
        run = Research.load(folder_of(given.show))
        for page in _numbered(run, given.remove):
            review.remove(run, page.url)
        judge(run, given)
        show(run)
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
        elif not given.start:
            raise ProofcrowError("Proofcrow has no search service yet. Choose one with: proofcrow set SEARCH_SERVICE tavily (or exa, brave, searxng). "
                             "Without one, give it pages to begin with: --start https://example.com", 400, "no_search_service")
        else:
            print("No search service is set, so Proofcrow only follows links from the pages you gave.")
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
        print(f"\nStopped. Go on with: proofcrow research --go-on {run.folder.name}")
        return 130
    judge(run, given)
    show(run)
    return 0


def judge(run: Research, given: argparse.Namespace) -> None:
    """Sort the pages as the owner wants it."""
    for value in given.never:
        review.add_rule(run, value, never=True)
    for value in given.only:
        review.add_rule(run, value)
    if given.stop:
        review.move(run, given.stop)
    review.look_closely(run, lambda said: print(f"  {said}", flush=True))
    if given.claims:
        review.check_claims(run, lambda said: print(f"  {said}", flush=True))


def _suggest(topics: list[explore.Topic]) -> None:
    for topic in topics:
        print(f"- {topic.topic}{' (a hunch: nothing in the documents shows it)' if topic.hunch else ''}\n  {topic.why}")
        for each in topic.evidence:
            print(f"  {each['reason']}: " + "; ".join(f"“{place['words']}” ({place['document']})" for place in each["where"][:2]))
        print(f"  Search: {topic.search}\n")


def _numbered(run: Research, wanted: list[str]) -> list[Source]:
    """Pages by the numbers that the list shows."""
    chosen = []
    for each in wanted:
        first, _, last = each.partition("-")
        if not first.isdigit() or last and not last.isdigit() or not 0 < int(first) <= int(last or first) <= len(run.sources):
            raise ProofcrowError(f"There is no page '{each}'. The numbers go from 1 to {len(run.sources)}.", 400, "no_such_page")
        chosen += run.sources[int(first) - 1:int(last or first)]
    return chosen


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
    if run.around:
        print(f"How strict: {run.stop} ({stops(run.subject, run.rules, run.around)[run.stop]})")
    numbers = {id(source): number for number, source in enumerate(run.sources, 1)}
    for pile, pages in review.piles(run).items():
        print(f"\n{pile.capitalize()}: {len(pages)}\n")
        for source, placing in pages:
            when = source.changed or source.published or "no date"
            print(f"{numbers[id(source)]:>3}. {source.title}\n     {source.url}\n     {source.words} words, {when}, found by "
                  f"{'; '.join(source.found_by[:3])}")
            for reason, words in placing.why:
                print(f"     {reason}{f': “{words}”' if words else ''}")
    for finding in run.findings or []:
        if finding.state != claims.SINGLE:
            print(f"\n{finding.state.capitalize()}: {finding.question}")
            for answer in finding.answers:
                print(f"  {answer[0].answer}: {', '.join(f'{each.source} ({each.date or chr(63)})' for each in answer)}")
    if run.refused:
        print(f"\n{len(run.refused)} pages that Proofcrow couldn't read. You can open them yourself:\n")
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
    except ProofcrowError as error:
        sys.exit(f"✗ {error.message}")
