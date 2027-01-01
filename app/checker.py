"""
app/checker.py
Reads a finished answer again, sentence by sentence, beside what the model had
read, and names the sentences that the documents don't clearly support.

Two plain rules come first: a number, or a name such as MAX2839, that stands
nowhere in what was read. A small model then judges the meaning. It is trained
for that, runs inside Proofcrow and takes a fraction of the time of the answer.
"""

import logging
import math
import re
import threading
from collections import Counter
from dataclasses import dataclass, field

from app import cards, places
from app.citations import MARK, without_links
from app.context import Excerpt
from app.errors import ProofcrowError
from app.places import _telling
from app.store import Passage
from config import settings

log = logging.getLogger("proofcrow")

TOGETHER = 3    # passages that a sentence is compared with, those that share most with it
LONGEST = 2048  # tokens of the text and the sentence
MOST = 60       # sentences of one answer

ENGLISH_NUMBERS = {word: number for number, word in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen "
    "nineteen twenty".split())} | {word: 10 * number for number, word in enumerate("thirty forty fifty sixty seventy eighty ninety".split(), 3)}
NUMBER_WORDS = {word: number for language in (
    "null eins zwei drei vier fünf sechs sieben acht neun zehn elf zwölf",
    "zéro un deux trois quatre cinq six sept huit neuf dix onze douze",
    "cero uno dos tres cuatro cinco seis siete ocho nueve diez once doce",
    "zero uno due tre quattro cinque sei sette otto nove dieci undici dodici",
    "zero um dois três quatro cinco seis sete oito nove dez onze doze",
    "nul een twee drie vier vijf zes zeven acht negen tien elf twaalf",
) for number, word in enumerate(language.split())} | ENGLISH_NUMBERS
# Words that are numbers in one language and something else in another prove nothing in an answer
CLEAR_NUMBERS = {word: number for word, number in NUMBER_WORDS.items() if word not in ("once", "due", "elf", "sept", "dos", "sei", "doze")}
JOINED = re.compile(r"\b([2-9]0)[ -]([1-9])\b")                          # 30 5, once the words are numbers
HUNDREDS = re.compile(r"\b([1-9]) hundred(?:(?: and)? (\d{1,2}))?\b", re.I)
THOUSANDS = re.compile(r"(?<=\d)[,.'’\u00a0\u202f ](?=\d{3}(?!\d))")       # 1,215 and 1 215, and also 1.215
NUMBER = re.compile(r"(?<![\w.])\d+(?:[.,]\d+)?|(?<=[^\W\d])\d+(?:\.\d+)?|(?<=[.\w])\d+")
CODE = re.compile(r"--?[a-zA-Z][\w-]*(?:=\S+)?|[\w.-]*(?:[a-z][A-Z]|[A-Za-z]\d|\d[A-Za-z]|_|=)[\w.=/-]*")
SPOKEN = re.compile(r"\b([1-9]) ([1-9]\d)\b")
NAME = re.compile(r"(?<=[^.!?:\n“\"(*\s][ ])[A-Z][a-z]{2,}\b")
ENGLISH = frozenset("the and of is are to in it that with for you".split())
NOT_ABOUT = re.compile(  # it speaks of the documents and not of what they are about
    r"\b(?:documents?|documentation|sources?|excerpts?|passages?|texts?|context|information)\b.{0,80}"
    r"(?:\b(?:not|no|nothing|never|without|lacks?|missing)|n['’]t)\b|(?:\b(?:not|no|nothing)|n['’]t)\b.{0,60}"
    r"\b(?:in|from) (?:the|these|your|my) (?:documents?|documentation|sources?|excerpts?|passages?|texts?)\b", re.I)

_here: "Checker | None" = None
_loading = threading.Lock()


@dataclass
class Weak:
    """A sentence that the reader had better check."""
    sentence: str
    start: int     # its place in the answer, as it was sent
    end: int
    why: str
    number: int    # the source that comes closest
    quote: str     # and what it says there
    url: str

    def as_data(self) -> dict:
        return {name: getattr(self, name) for name in ("sentence", "start", "end", "why", "number", "quote", "url")}


@dataclass
class Check:
    """What came of reading an answer again."""
    checked: int = 0                # sentences
    weak: list[Weak] = field(default_factory=list)
    problem: str = ""               # why it couldn't be done, or not wholly

    def as_data(self) -> dict:
        return {"checked": self.checked, "weak": [each.as_data() for each in self.weak], "problem": self.problem}


def check(answer: str, read: list[Excerpt], question: str = "") -> Check:
    """Read an answer again. Trouble with the model never costs the reader the answer."""
    done = Check()
    said = claims_in(answer)[:MOST]
    if not said or not read:
        return done
    passages = [passage for excerpt in read for passage in excerpt.passages]
    everything = "\n".join([question, *(passage.about_and_text for passage in passages), *(each.text for each in read if each.facts)])
    known = _Known(everything)
    model = None
    if settings.CHECKER_MODEL:
        try:
            model = get_checker()
        except ProofcrowError as error:
            log.warning("Answers are only checked for numbers and names. %s", error.message)
            done.problem = error.message
    for start, end, sentence in said:
        done.checked += 1
        why = known.lacks(sentence)
        near = closest(sentence, passages, question)
        if not why and model:
            try:
                if model.support(near, sentence) < settings.CHECKER_LIMIT:
                    why = "nothing that was read clearly says this"
            except Exception as error:  # such as a graphics card that another program has filled
                log.warning("The rest of this answer is only checked for numbers and names", exc_info=error)
                done.problem, model = f"The model that checks answers failed: {str(error)[:200]}", None
        if why:
            found = places.best_quote(sentence, near[:TOGETHER], question=question)
            number = next(n for n, excerpt in enumerate(read, 1) if found.passage in excerpt.passages)
            done.weak.append(Weak(sentence, start, end, why, number, found.text, places.link(found.passage, found.start, found.text)))
    return done


def claims_in(answer: str) -> list[tuple[int, int, str]]:
    """The sentences of an answer that claim something about the subject, with where each stands."""
    found = []
    for each in places.sentences(answer):
        lead = re.match(r"\s*(?:(?:\[\\?\[\d+\\?\]\]\([^)]*\)|" + MARK.pattern + r")\s*)+", each.text, re.I)
        begin = lead.end() if lead else 0  # numbers of the sentence before
        shown = each.text[begin:].rstrip()
        text = places._plain(MARK.sub("", without_links(shown)))
        if each.kind in ("code", "heading") or len(text.split()) < 3 or text.endswith(("?", ":")) or NOT_ABOUT.search(text):
            continue
        found.append((each.start + begin, each.start + begin + len(shown), re.sub(r"\s+(?=[.,;:!?])", "", " ".join(text.split()))))
    return found


# ── what stands nowhere ────────────────────────────────────────────────────────

class _Known:
    """The numbers and names of everything that was read."""

    def __init__(self, text: str) -> None:
        self.numbers = set(numbers_in(text, NUMBER_WORDS, spoken=True))
        self.text = re.sub(r"[\\`*]", "", text).casefold()
        self.squeezed = re.sub(r"[\s_-]+", "", self.text)
        self.english = _is_english(text)

    def lacks(self, sentence: str) -> str:
        """Which number or name of the sentence stands nowhere, in words. Empty when all are there."""
        said = numbers_in(sentence, CLEAR_NUMBERS)
        there = [float(number) for number in said if number in self.numbers]
        for number in said:
            if number not in self.numbers and number not in ("0", "1") and not _made_of(float(number), there):
                return f"the number {number} stands nowhere in what was read"
        names = CODE.findall(sentence)
        if self.english and _is_english(sentence):
            names += NAME.findall(sentence)
        for name in names:
            name = re.sub(r"['’]s$", "", name.strip(".,;:()"))
            if name.casefold() not in self.text and re.sub(r"[\s_-]+", "", name.casefold()) not in self.squeezed:
                return f"“{name}” stands nowhere in what was read"
        return ""


def numbers_in(text: str, words: dict[str, int], spoken: bool = False) -> list[str]:
    """
    The numbers of a text, however they are written: 1,215 as 1215, 1.50 as 1.5
    and thirty-two as 32. In `spoken` words, "three fifty" may be 350 too.
    """
    text = re.sub(r"[^\W\d_]+", lambda match: str(words.get(match[0].casefold(), match[0])), text)
    text = HUNDREDS.sub(lambda match: str(100 * int(match[1]) + int(match[2] or 0)), JOINED.sub(lambda m: str(int(m[1]) + int(m[2])), text))
    text = THOUSANDS.sub("", text) + " " + text  # 1.215 may be either
    found = [number.replace(",", ".") for number in NUMBER.findall(text)]
    if spoken:
        found += [str(100 * int(hundreds) + int(rest)) for hundreds, rest in SPOKEN.findall(text)]
    return list(dict.fromkeys((number.rstrip("0").rstrip(".") if "." in number else number).lstrip("0") or "0" for number in found))


def _made_of(number: float, others: list[float]) -> bool:
    """Whether two numbers beside it add up to this one, or it is their difference, product or quotient."""
    return any(math.isclose(number, made, rel_tol=0.006) for n, a in enumerate(others) for m, b in enumerate(others) if n != m
               for made in (a + b, a - b, a * b, a / b if b else math.inf))


def _is_english(text: str) -> bool:
    words = re.findall(r"[^\W\d_]+", text.lower()[:20_000])
    return bool(words) and sum(word in ENGLISH for word in words) >= 0.08 * len(words)


# ── what it means ──────────────────────────────────────────────────────────────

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


class Checker:
    """A model that reads a text and a sentence, and says how likely the one supports the other."""

    def __init__(self, name: str = "", device: str = "") -> None:
        name = name or settings.CHECKER_MODEL
        log.info("Loading the checker %s", name)
        try:
            import torch
            from transformers import AutoConfig, AutoModelForSequenceClassification, AutoModelForTokenClassification, AutoTokenizer

            cards.hush()
            self.device = device or cards.pick(settings.CHECKER_DEVICE, "The checker", "CHECKER_DEVICE")
            config = AutoConfig.from_pretrained(name)
            self.marks_words = any("TokenClassification" in kind for kind in config.architectures or [])
            kind = AutoModelForTokenClassification if self.marks_words else AutoModelForSequenceClassification
            self.model = kind.from_pretrained(name, dtype=torch.float32).to(self.device).eval()
            self.tokenizer = AutoTokenizer.from_pretrained(name)
        except ProofcrowError:
            raise
        except Exception as error:  # which kind depends on what went wrong with the download
            raise ProofcrowError(
                f"The model '{name}' that checks answers couldn't be loaded. It is downloaded the first time, "
                f"which needs an internet connection. The error was: {str(error)[:200]}",
                status=503, code="checker_unavailable",
            ) from error
        most = getattr(config, "max_position_embeddings", None) or 512
        self.length = min(LONGEST, 512 if most < 520 else most)  # RoBERTa counts two that aren't there
        labels = {number: str(label).casefold() for number, label in config.id2label.items()}
        good = [n for n, label in labels.items() if label in ("supported", "entailment", "consistent", "label_1", "1")]
        self.good = 0 if self.marks_words else good[0] if good else 1
        self._one_at_a_time = threading.Lock()

    def score(self, texts: list[str], sentence: str) -> list[float]:
        """For each text, from 0 to 1. A model that marks words is as sure as it is of its least sure word."""
        import torch

        scores = []
        for text in texts:
            with self._one_at_a_time, torch.no_grad():
                read = self.tokenizer(text, sentence, truncation="only_first", max_length=self.length, return_tensors="pt")
                chances = self.model(**read.to(self.device)).logits[0].float().softmax(-1).cpu()
            if self.marks_words:
                scores.append(float(chances[[n for n, part in enumerate(read.sequence_ids(0)) if part == 1], self.good].min()))
            else:
                scores.append(float(chances[self.good]))
        return scores

    def support(self, near: list[Passage], sentence: str) -> float:
        """How well what was read supports a sentence. The passages that share most with it are read as one text."""
        return self.score(["\n\n".join(passage.about_and_text for passage in near[:TOGETHER])], sentence)[0]


def get_checker() -> Checker:
    """The model, loaded once."""
    global _here
    with _loading:
        if _here is None:
            _here = Checker()
        return _here
