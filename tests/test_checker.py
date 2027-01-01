"""The answer checker: test 37."""

import importlib
import json

import pytest

from tests.conftest import stream_events, stream_text

TERN = ("# Tern 2 manual\n\nThe Tern 2 can sound 16 notes at the same time. It needs 12 V DC and 1.50 A. The upgrade costs 1,215 euros. "
        "Hold SHIFT and MENU while you turn it on. The clock chip is the MAX2839.")


@pytest.fixture
def tern(proofcrow):
    proofcrow.add("synths", {"tern.md": TERN, "garden.md": "# Garden\n\nWater the beans in the morning."})
    proofcrow.monkeypatch = proofcrow._monkeypatch
    proofcrow.checker = importlib.import_module("app.checker")
    return proofcrow


def ask(proofcrow, answer, question="How many notes can it play?", **extra):
    proofcrow.model.answer = answer
    return proofcrow.ask(question, "synths", **extra)


def weak(proofcrow, answer, **extra):
    return [(each["sentence"], each["why"]) for each in ask(proofcrow, answer, **extra).json()["check"]["weak"]]


# ── the plain rules ────────────────────────────────────────────────────────────

@pytest.mark.parametrize("sentence", [
    "It can sound 16 notes at once.", "It can sound sixteen notes at once.", "The upgrade costs 1215 euros.",
    "It needs 1.5 A, which is 18 W at 12 V.", "The clock runs on a MAX 2839 chip.", "The documents don't say what 99 means.",
    "## Settings for 77 people", "Do you want to know about the other 55 models?", "Start with these 44 steps:", "```\nx = 4711\n```",
])
def test_what_stands_in_the_documents_is_not_marked(tern, sentence):
    assert weak(tern, f"{sentence} [1]" if sentence[-1] == "." else sentence) == []


@pytest.mark.parametrize("sentence, missing", [
    ("It can sound 32 notes at once.", "32"), ("It can sound thirty-two notes at once.", "32"), ("The upgrade costs 1,251 euros.", "1251"),
    ("The clock runs on a MAX2871 chip.", "2871"), ("Start it with --polyphony on.", "--polyphony"), ("Hold SHIFT and Record while you turn it on.", "Record"),
    ("It needs 12 V DC and 15 A.", "15"),
])
def test_a_number_or_name_that_stands_nowhere_is_marked(tern, sentence, missing):
    [(said, why)] = weak(tern, f"It is a synthesizer for the stage. {sentence} [1]")
    assert said == sentence and missing in why


def test_what_the_person_said_themselves_needs_no_document(tern):
    assert weak(tern, "For your 8 friends you need one Tern 2 [1].", question="What do my 8 friends need?") == []


def test_every_language_keeps_its_own_words(tern):
    tern.raw.joinpath("synths", "tern.md").write_text("# Tern 2\n\nDer Tern 2 spielt zwölf Noten zugleich. Er wiegt sieben Kilo.", "utf-8")
    tern.ingest.ingest_corpus(tern.raw / "synths", "synths")
    assert weak(tern, "Der Tern 2 spielt 12 Noten zugleich und wiegt 7 Kilo [1].") == []
    [(_, why)] = weak(tern, "Der Tern 2 spielt acht Noten zugleich [1].")
    assert "8" in why


# ── how it is told ─────────────────────────────────────────────────────────────

def test_a_weak_sentence_comes_with_its_place_and_the_closest_words(tern):
    answer = "It needs 12 V DC [1]. It can sound 32 notes at the same time [1]."
    reply = ask(tern, answer, list_sources=False).json()
    check, content = reply["check"], reply["choices"][0]["message"]["content"]
    assert check["checked"] == 2 and check["problem"] == ""
    [found] = check["weak"]
    assert content[found["start"]:found["end"]] == "It can sound 32 notes at the same time [1]."
    assert found["quote"] == "The Tern 2 can sound 16 notes at the same time." and found["number"] == 1 and "synths/tern" in found["url"]


@pytest.mark.parametrize("stream", [False, True])
def test_other_chat_apps_get_the_list_as_text_and_the_model_never_sees_it_again(tern, stream):
    reply = ask(tern, "It can sound 32 notes at once [1].", stream=stream)
    text = stream_text(reply) if stream else reply.json()["choices"][0]["message"]["content"]
    assert "**Better check this yourself**\n\n- “It can sound 32 notes at once.”: the number 32 stands nowhere" in text
    assert text.index("Better check") < text.index("**Sources**")
    if stream:
        assert stream_events(reply)[-1]["check"]["weak"][0]["sentence"] == "It can sound 32 notes at once."

    sources = importlib.import_module("app.sources")
    assert sources.without_list(text) == "It can sound 32 notes at once [1]."


def test_it_can_be_left_out(tern):
    reply = ask(tern, "It can sound 32 notes at once [1].", check=False).json()
    assert reply["check"] == {"checked": 0, "weak": [], "problem": ""} and "check this" not in reply["choices"][0]["message"]["content"]
    tern.monkeypatch.setattr(tern.settings, "CHECK_ANSWERS", False)
    tern.load()
    assert ask(tern, "It can sound 32 notes at once [1].").json()["check"]["checked"] == 0


# ── the model ──────────────────────────────────────────────────────────────────

class Doubter:
    """Supports a sentence unless it holds the word."""

    def __init__(self, word):
        self.word, self.asked = word, []

    def support(self, near, sentence):
        self.asked.append((sentence, [passage.text for passage in near]))
        return 0.01 if self.word in sentence else 0.9


def test_the_model_judges_what_the_rules_let_through(tern):
    doubter = Doubter("PLAY")
    tern.monkeypatch.setattr(tern.settings, "CHECKER_MODEL", "some/model")
    tern.monkeypatch.setattr(tern.checker, "get_checker", lambda: doubter)
    [(said, why)] = weak(tern, "Hold SHIFT and MENU [1]. Hold SHIFT and PLAY, not MENU [1]. It has 99 keys [1].")[:1]
    assert said == "Hold SHIFT and PLAY, not MENU." and "clearly says" in why
    assert [sentence for sentence, _ in doubter.asked] == ["Hold SHIFT and MENU.", "Hold SHIFT and PLAY, not MENU."]
    assert "Hold SHIFT" in doubter.asked[0][1][0], "the passage that shares most with it comes first"


def test_without_its_model_the_answer_still_comes(tern):
    def fails():
        raise tern.checker.ProofcrowError("The model isn't there.", 503, "checker_unavailable")
    tern.monkeypatch.setattr(tern.settings, "CHECKER_MODEL", "some/model")
    tern.monkeypatch.setattr(tern.checker, "get_checker", fails)
    check = ask(tern, "It can sound 32 notes at once [1].").json()["check"]
    assert check["problem"] == "The model isn't there." and len(check["weak"]) == 1


def test_a_model_that_fails_halfway_costs_nobody_the_answer(tern, monkeypatch):
    def full(near, sentence):
        raise RuntimeError("CUDA out of memory")

    monkeypatch.setattr(tern.checker, "get_checker", lambda: type("Full", (), {"support": staticmethod(full)}))
    monkeypatch.setattr(tern.settings, "CHECKER_MODEL", "a-model")
    check = ask(tern, "Hold SHIFT and MENU [1]. It can sound 32 notes at once [1].").json()["check"]
    assert "CUDA out of memory" in check["problem"] and len(check["weak"]) == 1


@pytest.mark.parametrize("kind", ["pairs", "words"])
def test_both_kinds_of_model_are_read_rightly(tern, tmp_path, kind, capfd):
    """A tiny model with made-up weights, so only the reading is tested and not the judgement."""
    torch = pytest.importorskip("torch", reason="PyTorch isn't here. The workflow with the real servers runs this too")
    from tokenizers import Tokenizer, models, pre_tokenizers, processors
    from transformers import BertConfig, BertForSequenceClassification, BertForTokenClassification, PreTrainedTokenizerFast

    words = ["[PAD]", "[UNK]", "[CLS]", "[SEP]", "good", "bad"]
    tokenizer = Tokenizer(models.WordLevel({word: n for n, word in enumerate(words)}, unk_token="[UNK]"))
    tokenizer.pre_tokenizer = pre_tokenizers.Whitespace()
    tokenizer.post_processor = processors.TemplateProcessing(
        single="[CLS] $A [SEP]", pair="[CLS] $A [SEP] $B:1 [SEP]:1", special_tokens=[("[CLS]", 2), ("[SEP]", 3)])
    PreTrainedTokenizerFast(tokenizer_object=tokenizer, unk_token="[UNK]", pad_token="[PAD]", cls_token="[CLS]", sep_token="[SEP]").save_pretrained(tmp_path)
    labels = {0: "supported", 1: "hallucinated"} if kind == "words" else {0: "UNSUPPORTED", 1: "SUPPORTED"}
    config = BertConfig(vocab_size=6, hidden_size=8, num_hidden_layers=1, num_attention_heads=1, intermediate_size=8,
                        id2label=labels, label2id={label: n for n, label in labels.items()})
    model = (BertForTokenClassification if kind == "words" else BertForSequenceClassification)(config).eval()
    model.save_pretrained(tmp_path)

    capfd.readouterr()
    checker = tern.checker.Checker(str(tmp_path), "cpu")
    assert "Loading" not in capfd.readouterr().err, "it would stand in the middle of the answer"
    [score] = checker.score(["good good bad"], "good bad")
    read = checker.tokenizer("good good bad", "good bad", return_tensors="pt")
    with torch.no_grad():
        chances = model(**read).logits[0].softmax(-1)
    assert checker.marks_words == (kind == "words")
    assert score == pytest.approx(float(chances[5:7, 0].min() if kind == "words" else chances[1]), abs=1e-5)


def test_a_sentence_is_compared_with_the_closest_passages_together(tern):
    checker = object.__new__(tern.checker.Checker)
    asked = []
    checker.score = lambda texts, sentence: asked.extend(texts) or [0.8]
    passages = [type("Passage", (), {"about_and_text": text})() for text in ("one", "two", "three", "four")]
    assert checker.support(passages, "x") == 0.8 and asked == ["one\n\ntwo\n\nthree"]


# ── the trial ──────────────────────────────────────────────────────────────────

def test_every_planted_error_belongs_to_a_question():
    from benchmark.checkers import planted
    from benchmark.question_set import read_all

    known = {q.id for q in read_all() if q.answerable}
    pairs = planted()
    assert len(pairs) >= 100 and {pair[0] for pair in pairs} <= known and len({pair[0] for pair in pairs}) == len(pairs)
    assert {pair[1] for pair in pairs} == {"number", "name", "not", "swap", "added"} and all(pair[2] != pair[3] for pair in pairs)
    assert json.dumps(pairs)
