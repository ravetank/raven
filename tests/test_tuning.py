"""Tuning: questions with known answers, and settings that only change when that helps."""

import importlib
import json
import random
import time

import pytest

FACTS = [f"The valve number {n} opens at {n + 20} degrees and closes at {n + 10} degrees, because its spring is of kind {n}. " for n in range(12)]


@pytest.fixture
def pumps(proofcrow):
    proofcrow.add("pumps", {f"{n}.md": f"# Pump {n}\n\n{fact * 3}" for n, fact in enumerate(FACTS)})
    proofcrow.tuning = importlib.reload(importlib.import_module("app.tuning"))
    proofcrow.here = proofcrow.store.Collection("pumps", proofcrow.settings.EMBED_MODEL)
    return proofcrow


def writes(proofcrow, **said):
    proofcrow.tuning.complete = lambda messages, options: type("Answer", (), {"text": json.dumps(
        {"sentence": 0, "question": "", "answer": ""} | {name: each(messages[0]["content"]) if callable(each) else each for name, each in said.items()})})


def number_in(text):
    return text.split("The valve number ")[1].split()[0]


def test_questions_come_with_the_passages_that_answer_them(pumps):
    writes(pumps, sentence=1, question=lambda text: f"when does valve {number_in(text)} open?", answer="at so many degrees")
    asked = list(pumps.tuning.questions_about(pumps.here, 8))
    assert len(asked) == 8 and len({each.passage for each in asked}) == 8
    case = pumps.tuning.case_for(asked[0], pumps.here)
    assert asked[0].passage in case.right and len(case.listed) == len(case.texts) == 12


@pytest.mark.parametrize("sentence, question, answer", [
    (9, "when does it open?", "at 20 degrees"),                      # there is no such sentence
    (0, "", ""),                                                     # nothing that people would look for
    ("first", "when does it open?", "at 20 degrees"),
    (1, "What does this text say?", "at 20 degrees"),                # nobody would type that
    (1, "why?", "its spring"),
    (1, "does it open at 20 degrees?", "20 degrees"),                # that tells the answer
    (1, "when does it open?", ""),
])
def test_bad_questions_are_left_out(pumps, sentence, question, answer):
    writes(pumps, sentence=sentence, question=question, answer=answer)
    assert list(pumps.tuning.questions_about(pumps.here, 5)) == []


def test_a_table_of_contents_is_never_asked_about(proofcrow):
    rows = "\n".join(f"|  | 3.{n} | Rectifier number {n} . . . . . . . . . . | . . . . . . . . 4{n} |" for n in range(1, 9))
    proofcrow.add("kit", {"manual.md": f"# Contents\n\n{rows}\n"})
    tuning = importlib.reload(importlib.import_module("app.tuning"))
    tuning.complete = lambda *_: pytest.fail("there is nothing to ask about")
    assert list(tuning.questions_about(proofcrow.store.Collection("kit", proofcrow.settings.EMBED_MODEL), 5)) == []
    assert not tuning.LEADERS.search("Wait ... then press START. It says 1.2.3.4 and 10 . 5")


def test_a_passage_of_a_small_collection_is_asked_about_in_several_ways(pumps):
    styles = []

    def question(text):
        styles.append(next(style for style in pumps.tuning.STYLES if style in text))
        return f"when does valve {number_in(text)} open, asked in way {pumps.tuning.STYLES.index(styles[-1])}?"

    writes(pumps, sentence=1, question=question, answer="at so many degrees")
    asked = list(pumps.tuning.questions_about(pumps.here, 30))
    assert len(asked) == 30 and len({each.passage for each in asked}) == 12 and len(set(styles)) == 4
    assert len({each.passage for each in asked[:12]}) == 12  # every passage once before any again


def good_questions(proofcrow):
    writes(proofcrow, sentence=1, question=lambda text: f"when does valve {number_in(text)} open?", answer="at so many degrees")


def test_questions_are_kept_and_used_again_while_they_hold(pumps):
    good_questions(pumps)
    said = []
    first = pumps.tuning.questions_for("pumps", pumps.here, 5, said.append)
    assert len(first) == 5 and len(json.loads((pumps.data / "tuning" / "pumps.json").read_text("utf-8"))) == 5
    pumps.tuning.complete = lambda *_: pytest.fail("they are there already")
    assert pumps.tuning.questions_for("pumps", pumps.here, 5, said.append) == first
    gone = int(number_in(first[0].words))
    pumps.write("pumps", f"{gone}.md", "# Another pump\n\nNothing about it is known, except that it is green and was never sold.")
    pumps.ingest.ingest_corpus(pumps.raw / "pumps", "pumps")
    good_questions(pumps)
    again = pumps.tuning.questions_for("pumps", pumps.store.Collection("pumps", pumps.settings.EMBED_MODEL), 6, said.append)
    assert len(again) == 6 and first[0] not in again and again[:4] == first[1:]


def test_a_collection_with_too_little_in_it_is_not_tuned(pumps):
    good_questions(pumps)
    with pytest.raises(pumps.tuning.ProofcrowError, match="only 12 good questions"):
        pumps.tuning.tune("pumps", 40, [], 2, lambda _: None)


# ── is it better, or was it luck? ──────────────────────────────────────────────

def choices(pumps, count):
    return [pumps.tuning.Choice("model", pumps.tuning.Weights(n, 0)) for n in range(count)]


def test_luck_among_many_ways_is_not_enough(pumps):
    """Forty ways that are all as good as the usual one, each lucky with other questions."""
    adopted = 0
    for seed in range(20):
        chance = random.Random(seed)
        ways = choices(pumps, 40)
        gains = {way: [float(chance.random() < 0.7) for _ in range(100)] for way in ways}
        verdict = pumps.tuning.compare(gains, ways[0], seed=seed)
        assert sum(gains[verdict.best]) >= sum(gains[ways[0]])
        adopted += verdict.is_better
    assert adopted <= 2


def test_a_real_gain_is_found(pumps):
    chance = random.Random(3)
    usual, better, worse = choices(pumps, 3)
    hard = [chance.random() for _ in range(120)]
    verdict = pumps.tuning.compare({usual: [float(h < 0.7) for h in hard], worse: [float(h < 0.5) for h in hard], better: [float(h < 0.85) for h in hard]}, usual)
    assert verdict.best == better and verdict.is_better and sum(verdict.honest) > sum(verdict.usual)


def test_between_equals_the_usual_way_stays(pumps):
    first, second = choices(pumps, 2)
    verdict = pumps.tuning.compare({first: [1.0, 0.5] * 30, second: [1.0, 0.5] * 30}, first)
    assert verdict.best == first and not verdict.is_better


def test_questions_about_one_passage_count_as_one(pumps):
    """Three passages with twenty questions each are no sixty reasons to trust a way."""
    usual, other = pumps.tuning.ways("")[:2]
    better = [1.0] * 40 + [0.0] * 20
    apart = pumps.tuning.compare({usual: [0.5] * 60, other: better}, usual)
    alike = pumps.tuning.compare({usual: [0.5] * 60, other: better}, usual, [f"passage {n // 20}" for n in range(60)])
    assert apart.is_better and not alike.is_better


# ── the whole thing ────────────────────────────────────────────────────────────

class Names:
    """A reranker that knows only one thing: whether the number in the question is in the passage."""

    def __init__(self, name, seconds=0.0):
        self.name, self.seconds, self.asked = name, seconds, 0

    def score(self, questions, passages):
        self.asked += 1
        time.sleep(self.seconds)
        return [[0.99 if f"number {number_in_question(q)} opens" in p else 0.01 for p in passages] for q in questions]


class Random(Names):
    def score(self, questions, passages):
        return [[random.Random(p + q).random() for p in passages] for q in questions]


def number_in_question(question):
    return question.split("valve ")[1].split()[0]


@pytest.fixture
def forty(proofcrow, monkeypatch):
    """Enough passages, a usual reranker that is of no use, and a better one."""
    monkeypatch.setattr(proofcrow.settings, "RERANKER_MODEL", "poor")
    monkeypatch.setattr(proofcrow.settings, "MEANING_WEIGHT", 0.0)
    monkeypatch.setattr(proofcrow.settings, "WORDS_WEIGHT", 0.0)
    proofcrow.load()
    proofcrow.add("pumps", {f"{n}.md": f"# Pump {n}\n\n" + f"The valve number {n} opens at {n + 20} degrees and closes at {n + 10} degrees, because its spring is of kind {n}. " * 3 for n in range(45)})
    proofcrow.tuning = importlib.import_module("app.tuning")
    good_questions(proofcrow)
    known = {"poor": Random("poor"), "good": Names("good"), "slow": Names("slow", 0.02)}
    proofcrow.known = known
    for module in (proofcrow.tuning, proofcrow.retriever):
        monkeypatch.setattr(module, "get_reranker", lambda name="": known[name or "poor"])
    monkeypatch.setattr(proofcrow.tuning, "let_go", lambda name: None)
    return proofcrow


def command(proofcrow, monkeypatch, *words):
    monkeypatch.setattr("sys.argv", ["proofcrow tune", *words])
    return proofcrow.tuning.main()


def test_tuning_from_the_command_to_the_next_question(forty, monkeypatch, capsys):
    def found():
        passages = forty.retriever.HybridRetriever("pumps").retrieve("when does valve 7 open?")
        return passages[0].file

    assert command(forty, monkeypatch, "pumps", "--questions", "40", "--rerankers", "good", "--yes") == 0
    said = capsys.readouterr().out
    assert "'pumps' is tuned: good" in said and "100 of 100" in said
    assert found() == "7.md" and forty.known["good"].asked > 40

    assert command(forty, monkeypatch, "--show") == 0
    assert "pumps: good" in capsys.readouterr().out
    monkeypatch.setattr(importlib.import_module("app.ordering"), "RERANKER_MODEL", "another one")
    monkeypatch.setattr(forty.tuning, "RERANKER_MODEL", "another one")
    assert importlib.import_module("app.ordering").choice_for("pumps").reranker == "another one", "a new choice in the settings counts"
    command(forty, monkeypatch, "--show")
    assert "Not used now" in capsys.readouterr().out

    command(forty, monkeypatch, "pumps", "--undo")
    command(forty, monkeypatch, "pumps", "--undo")
    assert "usual search again\n'pumps' wasn't tuned" in capsys.readouterr().out
    command(forty, monkeypatch, "--show")
    assert "No collection is tuned" in capsys.readouterr().out


def test_a_reranker_that_is_too_slow_here_is_not_taken(forty, monkeypatch, capsys):
    assert command(forty, monkeypatch, "pumps", "--questions", "40", "--rerankers", "slow", "--within", "0.01", "--yes") == 0
    said = capsys.readouterr().out
    assert "too slow" in said and forty.known["slow"].asked == 4


def test_one_that_cannot_be_loaded_is_left_out(forty, monkeypatch, capsys):
    def load(name=""):
        if name == "missing":
            raise forty.tuning.ProofcrowError("It couldn't be downloaded.", 503, "reranker_unavailable")
        return forty.known[name or "poor"]

    monkeypatch.setattr(forty.tuning, "get_reranker", load)
    assert command(forty, monkeypatch, "pumps", "--questions", "40", "--rerankers", "missing", "--yes") == 0
    assert "missing is left out. It couldn't be downloaded." in capsys.readouterr().out


def test_tuning_asks_first_and_knows_the_collections(forty, monkeypatch, capsys):
    asked = []
    monkeypatch.setattr("builtins.input", lambda words: asked.append(words) or "n")
    assert command(forty, monkeypatch, "pumps") == 1 and asked
    said = capsys.readouterr().out
    assert "120 questions about 'pumps'" in said and "downloads those that aren't here yet" in said
    assert command(forty, monkeypatch, "nothing", "--yes") == 1
    assert "There is no collection 'nothing'" in capsys.readouterr().err


def test_a_damaged_file_costs_nothing_but_the_tuning(pumps, caplog):
    ordering = importlib.import_module("app.ordering")
    ordering.TUNED.write_text("{oh", "utf-8")
    assert ordering.choice_for("pumps") == pumps.tuning.Choice(pumps.settings.RERANKER_MODEL, ordering.USUAL) and "can't read" in caplog.text
    ordering.TUNED.write_text(json.dumps({"pumps": {"embedder": pumps.settings.EMBED_MODEL, "usual_reranker": pumps.settings.RERANKER_MODEL, "reranker": "x"}}), "utf-8")
    assert ordering.choice_for("pumps").weights == ordering.USUAL


# ── in the app ─────────────────────────────────────────────────────────────────

@pytest.fixture
def screen(forty):
    from fastapi.testclient import TestClient

    client = TestClient(forty.api.app, base_url="http://localhost", client=("127.0.0.1", 50000))

    def finished(job):
        for _ in range(1200):
            found = next(each for each in client.get("/app/api/jobs").json()["jobs"] if each["id"] == job["id"])
            if found["state"] in ("done", "stopped", "failed"):
                return found
            time.sleep(0.05)
        raise AssertionError(found)

    client.finished = finished
    return client


AT = "/app/api/collections/pumps/quality"


def test_the_app_tries_the_search_and_takes_what_is_better(forty, screen, monkeypatch):
    monkeypatch.setitem(forty.tuning.TRY, "good", 0.1)
    first = screen.get(AT).json()
    assert first["seen"] is None and not first["tuned"] and "good" in [each["name"] for each in first["rerankers"]]
    done = screen.finished(screen.post(AT, json={"questions": 40, "rerankers": ["good", "one that nobody offered"]}).json())
    assert done["state"] == "done" and done["result"] == {"better": True}, done
    told = screen.get(AT).json()
    assert told["tuned"] and told["seen"]["better"] and told["seen"]["other"] > told["seen"]["usual"] and told["seen"]["questions"] == 40
    assert not told["old"] and "found" not in told["seen"]
    assert not screen.put(AT, json={"key": "", "first": False}).json()["tuned"]
    assert screen.put(AT, json={"key": "", "first": True}).json()["tuned"]


def test_the_app_shows_what_the_search_had_trouble_with(forty, screen, monkeypatch):
    monkeypatch.setattr(forty.tuning, "MEANING", (0.0,))  # no other way is any better
    monkeypatch.setattr(forty.tuning, "WORDS", (0.0,))
    screen.finished(screen.post(AT, json={"questions": 40}).json())
    told = screen.get(AT).json()
    assert not told["seen"]["better"] and told["seen"]["missed"], "the usual reranker is of no use here"
    one = told["seen"]["missed"][0]
    assert one["question"] and one["title"] and one["words"] in (forty.raw / one["folder"] / one["file"]).read_text("utf-8")


def test_trying_the_search_can_be_stopped(forty, screen, monkeypatch):
    def slow(asked, collection, usual=forty.tuning.case_for):
        time.sleep(0.05)
        return usual(asked, collection)

    monkeypatch.setattr(forty.tuning, "case_for", slow)
    job = screen.post(AT, json={"questions": 40}).json()
    while not screen.get(AT).json()["job"]["doing"].startswith("Searching"):
        time.sleep(0.02)
    screen.post(f"/app/api/jobs/{job['id']}/stop")
    assert screen.finished(job)["state"] == "stopped"
    assert screen.get(AT).json()["seen"] is None
    assert screen.put(AT, json={"key": "", "first": True}).status_code == 409
