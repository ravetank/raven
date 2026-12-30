"""
benchmark/run.py
Asks Proofcrow every question and notes what it found. The benchmark has its own
data folder, so your own collections are never touched.
"""

import hashlib
import json
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

from benchmark import materials
from benchmark.question_set import Question, facts_prove, missing_facts, proves
from benchmark.scoring import in_top, scores
from config import settings

TOGETHER = "benchmark_everything"
# What can change a score, besides the settings and the questions
CODE = [
    "app/*.py", "preprocess.py", "yt_fetch_transcripts.py", "uv.lock",
    "benchmark/materials.py", "benchmark/materials.toml", "benchmark/documents/**/*.*",
]
# Settings that are about one computer, or have no effect on what Proofcrow finds and says
NOT_SCORED = {
    "BASE_DIR", "DATA_DIR", "RAW_DIR", "API_HOST", "API_PORT", "API_KEY",
    "ALLOWED_ORIGINS", "ALLOWED_FOLDERS", "DEFAULT_COLLECTION", "OLLAMA_BASE_URL", "ANSWER_SERVER_URL", "ANSWER_API_KEY",
    "ANSWER_MODEL", "MODEL_TIMEOUT", "REMEMBER_UNANSWERED", "RERANKER_DEVICE", "LIST_SOURCES",
    "CHECK_ANSWERS", "CHECKER_MODEL", "CHECKER_DEVICE", "CHECKER_LIMIT",  # it reads an answer again, and never changes it
    "SCAN_SERVER_URL", "SCAN_API_KEY", "READING_DEVICE", "EMBED_SERVER_URL", "EMBED_API_KEY",
    "RERANKER_SERVER_URL", "RERANKER_API_KEY", "PUBLIC_ADDRESS", "FACTS_SERVER_URL", "FACTS_API_KEY", "OFFLINE",
    *(name for name in dir(settings) if name.startswith(("RESEARCH_", "SEARCH_"))),  # it finds sources, and never answers
}

JUDGE = """You compare a reply with the known right answer to a question. Reply with one word.
RIGHT: the reply gives the same answer. Extra detail is fine as long as nothing contradicts the right answer.
DECLINED: the reply says that it can't tell, or that the documents don't hold the answer, and gives no answer.
WRONG: anything else, also when the reply is only partly right."""


def mark_of_code() -> str:
    """Changes when any code does that can change a score."""
    digest = hashlib.sha256()
    for pattern in CODE:
        for path in sorted(settings.BASE_DIR.glob(pattern)):
            digest.update(path.relative_to(settings.BASE_DIR).as_posix().encode() + b"\0")
            digest.update(path.read_bytes().replace(b"\r\n", b"\n"))
    return digest.hexdigest()[:12]


def scored_settings() -> dict[str, object]:
    return {
        name: value for name, value in sorted(vars(settings).items())
        if name.isupper() and name not in NOT_SCORED and isinstance(value, str | int | float | bool)
    }


def loaded_model() -> str:
    """
    The model that writes the answers. TabbyAPI names the one it has loaded, and
    llama.cpp lists just that one. Elsewhere the name in the settings counts.
    """
    server, headers = settings.ANSWER_SERVER_URL.rstrip("/"), {"Authorization": f"Bearer {settings.ANSWER_API_KEY}"}
    try:
        if (reply := httpx.get(f"{server}/model", timeout=10, headers=headers)).is_success:
            return str(reply.json()["id"])
        listed = httpx.get(f"{server}/models", timeout=10, headers=headers).raise_for_status().json()["data"]
        return str(listed[0]["id"]) if len(listed) == 1 else settings.ANSWER_MODEL
    except (httpx.HTTPError, ValueError, KeyError, TypeError, IndexError):
        return settings.ANSWER_MODEL


def _commit() -> str:
    try:
        done = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=settings.BASE_DIR, capture_output=True,
                              text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return done.stdout.strip()


WHERE_IT_RUNS = ("ANSWER_SERVER_URL", "ANSWER_MODEL", "MODEL_TIMEOUT")  # not scored, but needed to reach the model


def set_up(changes: list[str], also: tuple[str, ...] = ()) -> dict[str, object]:
    """
    Point Proofcrow at the benchmark's own data folder and apply the settings under
    test, given as NAME=value. This has to happen before Proofcrow is loaded.
    `also` names settings that may change although no score depends on them.
    """
    if loaded := [name for name in ("app.store", "app.ingest", "app.retriever") if name in sys.modules]:
        raise RuntimeError(f"Proofcrow is already loaded with its own data folder: {', '.join(loaded)}")
    applied: dict[str, object] = {}
    for change in changes:
        name, _, value = change.partition("=")
        if not hasattr(settings, name) or name in NOT_SCORED - set(also):
            raise SystemExit(f"There is no setting '{name}' that the benchmark can change")
        old = getattr(settings, name)
        if isinstance(old, bool):
            if value.lower() not in ("true", "false"):
                raise SystemExit(f"{name} is True or False, not '{value}'")
            applied[name] = value.lower() == "true"
        else:
            try:
                applied[name] = type(old)(value)
            except ValueError:
                raise SystemExit(f"{name} is a number, not '{value}'") from None
        setattr(settings, name, applied[name])
    # Runs with other settings need other passages, and the folder says which
    kind = hashlib.sha256(json.dumps(applied, sort_keys=True).encode()).hexdigest()[:8] if applied else "default"
    settings.DATA_DIR = materials.HOME / "runs" / kind
    settings.RAW_DIR = materials.READ
    settings.DATA_DIR.mkdir(parents=True, exist_ok=True)
    return applied


def _embed_with(embedder) -> None:
    """Put another embedder in the place of Proofcrow's own."""
    import app.embedder
    import app.facts
    import app.ingest
    import app.retriever

    app.embedder.get_embedder = app.facts.get_embedder = app.ingest.get_embedder = app.retriever.get_embedder = lambda: embedder


def use_small_embedder() -> None:
    """
    Search with a small embedder that runs on the processor, for a computer
    without Ollama. It reads only the first 256 tokens of a passage.
    """
    import numpy as np
    import onnxruntime
    from huggingface_hub import hf_hub_download
    from tokenizers import Tokenizer

    from app.embedder import Embedder

    name = "sentence-transformers/all-MiniLM-L6-v2"
    tokenizer = Tokenizer.from_file(hf_hub_download(name, "tokenizer.json"))
    tokenizer.enable_truncation(256)
    tokenizer.enable_padding()
    model = onnxruntime.InferenceSession(hf_hub_download(name, "onnx/model.onnx"), providers=["CPUExecutionProvider"])

    class Small(Embedder):
        def _embed(self, texts: list[str]) -> list[list[float]]:
            read = tokenizer.encode_batch(texts)
            ids, mask = (np.array([getattr(r, part) for r in read], np.int64) for part in ("ids", "attention_mask"))
            words = model.run(None, {"input_ids": ids, "attention_mask": mask, "token_type_ids": np.zeros_like(ids)})[0]
            sums = (words * mask[..., None]).sum(1)
            return (sums / np.linalg.norm(sums, axis=1, keepdims=True)).tolist()

    _embed_with(Small(name))


def use_embedder_here(name: str) -> None:
    """
    Run an embedder from Hugging Face inside this program, to compare it with
    others without setting up a server for each.
    """
    from sentence_transformers import SentenceTransformer

    from app.embedder import Embedder

    model = SentenceTransformer(name, model_kwargs={"dtype": "float32"})
    model.max_seq_length = min(model.max_seq_length or 1024, 1024)
    known: dict[str, list[float]] = {}  # "everything" holds each passage once more

    class Here(Embedder):
        def _embed(self, texts: list[str]) -> list[list[float]]:
            new = [text for text in dict.fromkeys(texts) if text not in known]
            if new:
                vectors = model.encode(new, batch_size=8, normalize_embeddings=True, show_progress_bar=False)
                known.update(zip(new, vectors.tolist(), strict=True))
            return [known[text] for text in texts]

    _embed_with(Here(name))


def build(collections: list[str]) -> dict[str, int]:
    """Bring the benchmark's collections up to date. Returns the number of passages in each."""
    from app.ingest import ingest_corpus

    sizes = {}
    for name in collections:
        folder = materials.READ / name
        sizes[name] = ingest_corpus(folder, f"benchmark_{name}")
        sizes["everything"] = ingest_corpus(folder, TOGETHER)
    return sizes


def collect_facts(collections: list[str], files: list[Path]) -> dict[str, int]:
    """
    Let a model read every passage for facts, or take in what one read earlier.
    Returns the number of facts in each collection.
    """
    from app import facts, store

    for file in files:
        for folder, read in json.loads(file.read_text("utf-8")).items():
            for mark, items in read.items():
                store.keep_read(folder, mark, items)
    return {name: facts.build(name).facts for name in collections}


def save_facts(collections: list[str], path: Path) -> None:
    """Everything that a model listed, so that another computer can use it."""
    from app import store

    save({name: store.read_for_facts(name) for name in collections}, path)


def ranks(question: Question, passages: list) -> list[int | None]:
    """For each part of the proof, the place of the first passage that holds it."""
    first: list[int | None] = [None] * len(question.proof)
    for place, passage in enumerate(passages, 1):
        for item in proves(passage.source, passage.file, passage.text, question):
            first[item] = first[item] or place
    return first


def judge(question: Question, reply: str) -> str:
    """Whether a reply is right, wrong or declined, as the model on the model server sees it."""
    from app.model_server import complete

    known = question.answer if question.answerable else f"The documents don't hold the answer. {question.answer}"
    said = complete(
        [{"role": "system", "content": JUDGE},
         {"role": "user", "content": f"Question: {question.ask}\n\nRight answer: {known}\n\nReply:\n{reply}"}],
        {"temperature": 0, "max_tokens": 5},
    ).text.strip().upper()
    for verdict in ("RIGHT", "DECLINED", "WRONG"):
        if said.startswith(verdict):
            # For a question without an answer, agreeing that there is none is declining
            return "declined" if verdict == "RIGHT" and not question.answerable else verdict.lower()
    return "unclear"


def ask_all(questions: list[Question], rerank: bool, answers: bool, guided: bool = False) -> tuple[dict[str, dict], list[float]]:
    """Ask every question. Returns what each one earned, and how long every search took in ms."""
    from app.query import QueryEngine

    results: dict[str, dict] = {}
    times: list[float] = []
    together = QueryEngine(TOGETHER)
    engines = {name: QueryEngine(f"benchmark_{name}") for name in dict.fromkeys(q.collection for q in questions)}

    def search(engine, question: Question, guided: bool = False) -> tuple[list[int | None], list[bool], list]:
        """
        The places of the proof among the passages found first, whether each part is in what the model reads,
        and what else was searched for. A guided search waits for the model, so it isn't timed.
        """
        began = time.perf_counter()
        ready = engine.prepare(question.ask, rerank=rerank, guided=guided)
        if not guided:
            times.append((time.perf_counter() - began) * 1000)
        held = {item for e in ready.read for item in (facts_prove if e.facts else proves)(
            e.best.source, e.best.file, e.text, question)}
        return ranks(question, ready.passages), [item in held for item in range(len(question.proof))], ready.steps

    def doubts(question: Question, retriever) -> list[str]:
        """
        Passages that hold every fact of a missed question but aren't listed as
        proof. If one really answers it, the question needs another quote.
        """
        passages = retriever.retrieve(question.ask, rerank=rerank)
        return [
            f"{passage.file}: {' '.join(passage.text.split())[:120]}" for passage in passages
            if not proves(question.collection, passage.file, passage.text, question)
            and not missing_facts(passage.text, question)
        ]

    search(together, questions[0])  # so that loading the models isn't timed
    times.clear()
    for count, q in enumerate(questions, 1):
        engine = engines[q.collection]
        picked, read_picked, steps = search(engine, q, guided)
        all_, read_all, _ = search(together, q)
        result = {"mark": q.mark, "picked": picked, "together": all_, "read": {"picked": read_picked, "together": read_all}}
        if q.answerable and not in_top(result["picked"], 10) and (seen := doubts(q, engine.retriever)):
            result["doubts"] = seen
        if steps:
            result["looked_for"] = [step.searches for step in steps]
        if answers:
            reply = engine.query_with_sources(q.ask, rerank=rerank, options={"temperature": 0}, guided=guided)["answer"]
            result |= {"verdict": judge(q, reply), "missing": missing_facts(reply, q), "reply": reply}
        results[q.id] = result
        if count % 25 == 0 or count == len(questions):
            print(f"  {count} of {len(questions)} questions asked")
    return results, times


def run(
    questions: list[Question], changes: list[str], rehearse: bool, rerank: bool, answers: bool, embedder: str = "",
    facts: list[Path] | None = None, guided: bool = False,
) -> dict:
    """Prepare the collections, ask everything and score it."""
    applied = set_up(changes, also=WHERE_IT_RUNS)
    rehearsal = ["a small embedder stood in for Proofcrow's own"] if rehearse else []
    if not rerank:
        rehearsal.append("the reranker was off")
    if (materials.READ / "without_models").exists():
        rehearsal.append("PDFs were read without the models that find headings, tables and scans")
    if rehearse:
        use_small_embedder()
    if embedder:
        rehearsal.append(f"{embedder} ran inside the benchmark in place of Proofcrow's own embedder")
        use_embedder_here(embedder)
    collections = list(dict.fromkeys(q.collection for q in questions))
    sizes = build(collections)
    known = {} if facts is None else collect_facts(collections, facts)
    guided = guided or (answers and settings.GUIDED_SEARCH)
    results, times = ask_all(questions, rerank, answers, guided)
    times.sort()
    made = {
        "made": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "commit": _commit(),
        "code": mark_of_code(),
        "documents": materials.mark_of_documents(),
        "rehearsal": rehearsal,
        "answers": answers,
        "guided": guided,
        "changed_settings": applied,
        "settings": scored_settings(),
        "model": loaded_model() if answers or guided else "",
        "passages": sizes,
        "facts": known,
        "search_ms": {"middle": round(times[len(times) // 2]), "slowest_5_percent": round(times[int(len(times) * 0.95)])},
        "results": results,
    }
    made["scores"] = scores(made, questions)
    return made


def save(made: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(made, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def load(path: Path) -> dict | None:
    return json.loads(path.read_text("utf-8")) if path.exists() else None
