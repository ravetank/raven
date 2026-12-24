"""Tuning: questions with known answers, and settings that only change when that helps."""

import importlib
import json

import pytest

FACTS = [f"The valve number {n} opens at {n + 20} degrees and closes at {n + 10} degrees, because its spring is of kind {n}. " for n in range(12)]


@pytest.fixture
def pumps(raven):
    raven.add("pumps", {f"{n}.md": f"# Pump {n}\n\n{fact * 3}" for n, fact in enumerate(FACTS)})
    raven.tuning = importlib.reload(importlib.import_module("app.tuning"))
    raven.here = raven.store.Collection("pumps", raven.settings.EMBED_MODEL)
    return raven


def writes(raven, **said):
    raven.tuning.complete = lambda messages, options: type("Answer", (), {"text": json.dumps(
        {"words": "", "question": "", "answer": ""} | {name: each(messages[0]["content"]) if callable(each) else each for name, each in said.items()})})


def number_in(text):
    return text.split("The valve number ")[1].split()[0]


def test_questions_come_with_the_passages_that_answer_them(pumps):
    writes(pumps, words=lambda text: f"The valve number {number_in(text)} opens at", question=lambda text: f"when does valve {number_in(text)} open?", answer="x")
    asked = pumps.tuning.questions_about(pumps.here, 8)
    assert len(asked) == 8 and len({each.passage for each in asked}) == 8
    case = pumps.tuning.case_for(asked[0], pumps.here)
    assert case.right and len(case.rerank) == len({number for number, _ in [*case.meaning, *case.words]}) == 12


@pytest.mark.parametrize("words, question", [
    ("opens at 99 degrees exactly", "when does it open?"),           # the passage doesn't say so
    ("opens at", "when does it open?"),                              # too little to be sure
    ("because its spring is of kind", "What does this text say?"),   # nobody would type that
    ("because its spring is of kind", "why?"),
    ("because its spring is of kind", "is it because its spring is of kind 3?"),
])
def test_bad_questions_are_left_out(pumps, words, question):
    writes(pumps, words=words, question=question)
    assert pumps.tuning.questions_about(pumps.here, 5) == []
