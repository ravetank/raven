"""The list of sources that comes with an answer."""

import pytest

from tests.conftest import stream_events, stream_text


def body(filled, question="what activates a lorebook entry", stream=False, **extra) -> str:
    response = filled.ask(question, stream=stream, **extra)
    return stream_text(response) if stream else response.json()["choices"][0]["message"]["content"]


@pytest.fixture
def odd(proofcrow):
    """Documents with awkward titles and links."""
    proofcrow.add("notes", {f"{n}.md": f"# Note {n}\n\nthe answer is {n}" for n in range(4)})
    for n, meta in enumerate([
        {"title": "A [B](https://evil.example) \\ `c`\n<img>", "url": "https://site.test/a_(b)"},
        {"title": "Script", "url": "javascript:alert(1)"},
        {"title": "", "url": ""},
        {"title": "Broken", "url": "https://site.test/x> [y](https://evil.example)"},
    ]):
        proofcrow.write("notes", f"{n}.md", f"# Note {n}\n\nthe answer is {n}", meta)
    proofcrow.ingest.ingest_corpus(proofcrow.raw / "notes", "notes")
    return proofcrow


def test_passages_that_follow_each_other_are_one_source_with_one_number(proofcrow):
    proofcrow.add("notes", {
        "long.md": "\n\n".join(f"# Part {n}\n\nthe dial goes to {n}" for n in range(5)),
        "other.md": "# Other\n\nthe dial is red",
    })
    reply = proofcrow.ask("where does the dial go", model="notes").json()
    assert sorted((s["title"], s["passages"]) for s in reply["sources"]) == [("long title", 5), ("other title", 1)]
    assert [s["number"] for s in reply["sources"]] == [1, 2]
    for source in reply["sources"]:  # the model sees the same numbers
        assert proofcrow.model.last_text.count(f"[{source['number']}] {source['title']}") == 1
    assert "the dial goes to 0\\n\\n# Part 1" in proofcrow.model.last_text  # passages that follow each other are one text


def test_awkward_titles_and_links_are_harmless(odd):
    text = odd.ask("the answer", model="notes").json()["choices"][0]["message"]["content"]
    assert r"[A \[B\](https://evil.example) \\ \`c\` \<img\>](<https://site.test/a_(b)>)" in text
    assert "javascript:" not in text
    assert "evil.example)" not in text.replace(r"\[B\](https://evil.example)", "")
    for title in ("Script", "Broken", "2.md"):  # no link to a website, so Proofcrow's own copy opens
        assert f". [{title}](http://localhost:8765/documents/notes/" in text


@pytest.mark.parametrize("stream", [False, True])
def test_the_list_can_be_turned_off(filled, stream):
    assert "Sources read" in body(filled, stream=stream)
    response = filled.ask("what activates a lorebook entry", stream=stream, list_sources=False)
    assert "Sources read" not in (stream_text(response) if stream else response.text)
    found = stream_events(response)[-1]["sources"] if stream else response.json()["sources"]
    assert found[0]["title"] == "lorebook title"


def test_the_list_comes_after_the_answer_and_before_the_end(filled):
    events = stream_events(filled.ask("what activates a lorebook entry", stream=True))
    assert events[-1]["choices"][0]["finish_reason"] == "stop"
    assert "Sources read" in events[-2]["choices"][0]["delta"]["content"]
    assert "Sources read" not in "".join(e["choices"][0]["delta"].get("content", "") for e in events[:-2])


@pytest.mark.parametrize("change", [str, str.strip, lambda text: text.replace("\n\n", "\n"), lambda text: text + "\n"])
def test_earlier_lists_are_not_sent_back_to_the_model(filled, change):
    first = body(filled)
    with filled.client() as client:
        client.post("/v1/chat/completions", json={"model": "risuai_docs", "messages": [
            {"role": "user", "content": "what activates a lorebook entry"},
            {"role": "assistant", "content": change(first)},
            {"role": "user", "content": "and how do I turn it off"},
        ]})
    earlier = next(m for m in filled.model.last["messages"] if m["role"] == "assistant")["content"]
    assert "Sources read" not in earlier and "example.test" not in earlier and not earlier.endswith("---")
    assert first.startswith(earlier)


def test_words_after_the_list_are_kept(proofcrow):
    from app.sources import READ, as_text, without_list

    listed = as_text([{"number": 1, "title": "A", "url": "https://a.test/", "place": "", "cited": False}])
    assert without_list(f"Answer.{listed}") == "Answer."
    edited = f"Answer.{listed}\nAnd a line the person added."
    assert without_list(edited) == edited
    assert without_list("Answer.") == "Answer."
    assert READ in listed


@pytest.mark.parametrize("stream", [False, True])
def test_open_webui_chores_get_no_list(filled, stream):
    assert "Sources read" not in body(filled, "### Task:\nGenerate a title about the lorebook", stream)


def test_an_answer_cut_off_by_a_failure_gets_no_list(filled):
    filled.model.mode = "dies"
    assert "Sources read" not in filled.ask("what activates a lorebook entry", stream=True).text
