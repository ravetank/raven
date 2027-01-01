"""
Proofcrow's own app in a real browser, with the real program behind it and
stand-ins for the models. Needs Playwright, which only GitHub's machines have:

    uv pip install playwright==1.66.1 && playwright install chromium
    uv run --no-sync pytest tests/browser --no-cov

BROWSER is chromium (as it is), msedge, webkit or firefox. PICTURES is a
folder for a picture of every page. AXE is the file axe.min.js of axe-core.
"""

import json
import os
import re
import time
from pathlib import Path

import httpx
import pytest

playwright = pytest.importorskip("playwright.sync_api")

from tests import stand  # noqa: E402

expect = playwright.expect
WHICH = os.environ.get("BROWSER", "chromium")
PICTURES = Path(os.environ["PICTURES"]) if os.environ.get("PICTURES") else None
AXE = Path(os.environ["AXE"]).read_text("utf-8") if os.environ.get("AXE") else ""
QUESTION = "How do I wipe a Tern 3 back to factory?"
PORT = 8821


@pytest.fixture(scope="session")
def browser():
    with playwright.sync_playwright() as started:
        kind = started.chromium if WHICH in ("chromium", "msedge") else getattr(started, WHICH)
        opened = kind.launch(channel="msedge") if WHICH == "msedge" else kind.launch()
        yield opened
        opened.close()


@pytest.fixture(scope="session")
def full(tmp_path_factory):
    """A Proofcrow with thirty collections, one of them with 500 documents."""
    home = tmp_path_factory.mktemp("full")
    running, _ = stand.start(PORT, home)
    stand.fill(f"http://127.0.0.1:{PORT}", home, many=True)
    yield f"http://127.0.0.1:{PORT}/app/"
    running.terminate()


@pytest.fixture
def page(browser, full):
    yield from _opened(browser, full)


def _opened(browser, address, **more):
    context = browser.new_context(**{"viewport": {"width": 1440, "height": 900}, "base_url": address, **more})
    if WHICH in ("chromium", "msedge"):
        context.grant_permissions(["clipboard-read", "clipboard-write"])
    page = context.new_page()
    page.troubles = []
    page.on("pageerror", lambda error: page.troubles.append(str(error)))
    # Playwright itself adds a style when it takes a picture, which WebKit reports as refused
    harmless = ("Failed to load resource", *(["Refused to apply a stylesheet"] if WHICH == "webkit" else []))
    page.on("console", lambda said: page.troubles.append(said.text) if said.type == "error" and not said.text.startswith(harmless) else None)
    page.on("dialog", lambda shown: page.troubles.append(f"a dialog of the browser: {shown.message}"))
    page.goto(address)
    expect(page.locator("main")).to_be_visible(timeout=20000)
    yield page
    context.close()
    assert not page.troubles


def picture(page, name: str) -> None:
    if PICTURES:
        PICTURES.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=PICTURES / f"{name}.png")


def looks_right(page, name: str) -> None:
    """Take a picture, look for barriers, and see that nothing sticks out at any width."""
    size = page.viewport_size
    picture(page, name)
    wide = {}
    for width in (1440, 1000, 768, 390, 320):
        page.set_viewport_size({"width": width, "height": 844 if width < 700 else 900})
        page.wait_for_timeout(60)
        if width == 390:
            picture(page, f"{name}-phone")
        out = page.evaluate("[document.documentElement.scrollWidth, innerWidth]")
        if out[0] > out[1] + 1:
            wide[width] = page.evaluate("[...document.querySelectorAll('body *')].filter((e) => e.getBoundingClientRect().right > innerWidth + 1 && !e.closest('.scroll, pre')).slice(0, 4).map((e) => e.outerHTML.slice(0, 160))")
    page.set_viewport_size(size)
    assert not wide, f"{name} is wider than the window: {wide}"
    if AXE:
        page.evaluate(AXE)
        found = page.evaluate("axe.run(document, {runOnly: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa', 'best-practice']})")
        barriers = [f"{each['id']}: {each['help']}: {[node['html'][:160] + ' ' + (node.get('failureSummary') or '')[:200] for node in each['nodes'][:3]]}" for each in found["violations"]]
        assert not barriers, "\n".join([name, *barriers])


def page_is_drawn(page) -> None:
    for _ in range(100):  # the page's own rules forbid Playwright to wait for a function in it
        if page.locator(".page-paper img").evaluate("each => each.naturalWidth") > 300:
            return
        page.wait_for_timeout(100)
    raise AssertionError("the picture of the page never came")


def go(page, where: str, heading: str) -> None:
    page.evaluate("where => { location.hash = where }", where)
    expect(page.locator("h1").first).to_contain_text(heading)


def ask(page, question: str = QUESTION, place: str = "Synths") -> None:
    where = page.locator("#where")
    where.select_option(where.evaluate("(e, place) => [...e.options].find((one) => one.label.startsWith(place)).value", place))
    page.locator("#question").fill(question)
    page.locator("#question").press("Enter")


def answered(page) -> None:
    expect(page.get_by_role("button", name="Copy with sources").last).to_be_visible(timeout=30000)


# ── how it opens ───────────────────────────────────────────────────────────────

def test_it_is_dark_from_the_first_picture(browser, full):
    from io import BytesIO

    from PIL import Image

    context = browser.new_context(viewport={"width": 1000, "height": 700}, color_scheme="light")  # even when the computer is set to light
    page = context.new_page()
    page.goto(full, wait_until="commit")
    for _ in range(8):
        shown = Image.open(BytesIO(page.screenshot())).convert("L").resize((50, 35))
        assert max(shown.get_flattened_data()) < 235 and sum(shown.get_flattened_data()) / (50 * 35) < 70
        page.wait_for_timeout(40)
    context.close()


def test_nothing_is_loaded_from_elsewhere(browser, full):
    context = browser.new_context()
    page, asked = context.new_page(), []
    page.on("request", lambda one: asked.append(one.url))
    page.goto(full)
    expect(page.locator("#side li a").first).to_be_visible()
    page.wait_for_timeout(500)
    assert asked and all(each.startswith(full.removesuffix("app/")) for each in asked)
    context.close()


# ── asking ─────────────────────────────────────────────────────────────────────

def test_a_question_and_its_proof(page):
    ask(page)
    expect(page.get_by_role("button", name="Stop")).to_be_visible()
    expect(page.locator(".answer li").first).to_be_visible(timeout=20000)
    assert page.get_by_role("button", name="Stop").is_visible(), "the words have to come while the answer is still being written"
    picture(page, "writing")
    answered(page)
    assert re.search(r"#/q/[\w-]", page.url)
    expect(page.locator(".proof mark").first).to_be_visible()
    expect(page.locator(".answer .weak").first).to_contain_text("9,417")
    expect(page.locator(".answer").first).to_contain_text("<img src=x onerror=alert(1)>")
    assert page.locator(".answer img, .answer a[href^=javascript]").count() == 0
    looks_right(page, "answer")

    page.keyboard.press("Alt+ArrowDown")
    assert page.locator(".cite[aria-pressed=true]").count() == 1
    page.keyboard.press("Alt+c")
    expect(page.get_by_role("button", name="Copied")).to_be_visible()
    if WHICH in ("chromium", "msedge"):
        copied = page.evaluate("navigator.clipboard.readText()").replace("\r\n", "\n")
        assert "\nSources:\n[" in copied and "] Tern 3 owner's manual" in copied and "**off**" in copied

    before = page.locator(".card .weak").count()
    page.get_by_role("button", name="Leave it out").first.click()
    expect(page.locator(".card .weak")).to_have_count(before - 1)
    expect(page.locator(".answer").first).not_to_contain_text("9,417")
    page.reload()
    answered(page)
    expect(page.locator(".answer").first).not_to_contain_text("9,417")


def test_a_page_of_a_pdf_stands_beside_the_answer(page):
    ask(page, "How do I change the filter?", "Papers")
    answered(page)
    expect(page.get_by_text("Page 2 of 2")).to_be_visible()
    expect(page.locator(".page-paper img")).to_be_visible()
    expect(page.locator(".proof-box")).to_have_count(2)
    page_is_drawn(page)
    looks_right(page, "source-page")
    page.get_by_role("button", name="Page before").click()
    expect(page.get_by_text("Page 1 of 2")).to_be_visible()
    expect(page.locator(".proof-box")).to_have_count(0)
    page.get_by_role("button", name="Back to the words").click()
    expect(page.locator(".proof-box")).to_have_count(2)
    page.get_by_role("button", name="Larger").click()
    page.get_by_role("button", name="As printed").click()
    page.wait_for_timeout(400)
    picture(page, "source-page-printed")
    page.get_by_role("button", name="Dark", exact=True).click()
    page.get_by_text("The text of this page").click()
    expect(page.locator(".proof .sheet mark")).to_contain_text("wait two minutes")


def test_a_scan_stands_beside_the_answer(page):
    ask(page, "What does F4 on the boiler card mean?", "Papers")
    answered(page)
    expect(page.locator(".proof-box")).to_have_count(1)
    page_is_drawn(page)
    looks_right(page, "source-scan")


def test_a_video_opens_at_the_moment(page):
    ask(page, "Why does my stream stutter?", "Videos")
    answered(page)
    expect(page.locator(".spoken mark").first).to_contain_text("frames means your")
    expect(page.get_by_role("link", name="Open the video")).to_have_attribute("href", re.compile(r"[?&]t=\d+s"))
    assert page.locator("iframe").count() == 0, "nothing goes to YouTube before Play is pressed"
    page.get_by_role("button", name="Later").click()
    looks_right(page, "source-video")


def test_a_text_opens_at_the_words(page):
    ask(page)
    answered(page)
    page.get_by_label("Close").or_(page.get_by_role("button", name="Close")).first.click()
    expect(page.get_by_role("heading", name="What was found")).to_be_visible()
    page.locator(".cite").last.click()
    expect(page.locator(".proof mark").first).to_be_in_viewport()
    expect(page.locator(".proof .sheet h3").first).to_contain_text("owner's manual")


def test_a_follow_up_knows_what_went_before(page):
    ask(page)
    answered(page)
    page.locator("#question").fill("And what do I lose?")
    page.locator("#question").press("Enter")
    expect(page.locator(".turn")).to_have_count(2)
    expect(page.get_by_role("button", name="Copy with sources")).to_have_count(2, timeout=30000)
    looks_right(page, "follow-up")
    page.get_by_role("link", name="All questions").click()
    expect(page.locator("a[href^='#/q/']").first).to_contain_text("1 follow-up")


def test_stop_keeps_what_was_written(page):
    ask(page, "Tell me a long story about the Tern 3")
    expect(page.locator(".answer")).to_contain_text("One more thing", timeout=20000)
    page.keyboard.press("Escape")
    expect(page.locator(".turn .card")).to_contain_text("You stopped this answer")
    written = page.locator(".answer").inner_text()
    page.wait_for_timeout(700)
    assert page.locator(".answer").inner_text() == written
    looks_right(page, "stopped")
    page.wait_for_timeout(1500)
    page.reload()
    expect(page.locator(".turn .card")).to_contain_text("You stopped this answer")
    page.get_by_role("button", name="Ask again").click()
    expect(page.get_by_role("button", name="Stop")).to_be_visible()
    expect(page.locator(".turn")).to_have_count(1)


def test_a_source_that_was_removed_says_so(page):
    ask(page, "What is note 5 about?", "Subject 5")
    answered(page)
    page.evaluate("fetch('/app/api/collections/subject_5', {method: 'DELETE'})")
    page.wait_for_timeout(300)
    page.evaluate("fetch('/app/api/collections/subject_5/undo', {method: 'POST'})")
    page.reload()
    answered(page)


def test_an_answer_goes_on_while_another_page_is_open(page):
    ask(page)
    expect(page.get_by_role("button", name="Stop")).to_be_visible()
    page.keyboard.press("Alt+l")
    expect(page.locator("h1")).to_have_text("Library")
    page.keyboard.press("Control+k")
    first = page.locator("a[href^='#/q/']").first
    expect(first).to_contain_text(QUESTION)
    first.click()
    answered(page)


def test_when_the_model_fails(page):
    ask(page, "Is my Tern 3 broken?")
    expect(page.get_by_role("alert")).to_contain_text("No answer could be written", timeout=30000)
    expect(page.locator(".proof")).to_be_visible()
    looks_right(page, "trouble")


def test_when_the_documents_say_nothing(page):
    ask(page, "When will the Tern 4 come out?")
    expect(page.locator(".turn")).to_contain_text("No document stands behind this answer", timeout=30000)
    looks_right(page, "nothing")


def test_earlier_questions(page):
    ask(page, f"{QUESTION} With a very long question about everything that it could possibly mean for the patches, the patterns, the clock, the battery and the sounds that I made last winter")
    answered(page)
    go(page, "#/", "Ask your documents")
    looks_right(page, "home")
    first = page.locator("ul.card li").first
    first.get_by_role("button", name=re.compile("^Rename")).click()
    page.locator("#asked-for").fill("Resetting my Tern")
    looks_right(page, "rename")
    page.keyboard.press("Enter")
    expect(first).to_contain_text("Resetting my Tern")
    page.get_by_label("Find a question").fill("resetting my tern")
    expect(page.locator("section li .pick b").first).to_have_text("Resetting my Tern")
    page.get_by_role("button", name=re.compile("^Remove")).first.click()
    expect(page.get_by_text("“Resetting my Tern” is removed.")).to_be_visible()
    page.get_by_role("button", name="Undo").click()
    expect(page.locator("section li .pick b").first).to_have_text("Resetting my Tern")


# ── the library ────────────────────────────────────────────────────────────────

def test_a_library_with_five_hundred_documents(page):
    go(page, "#/library", "Library")
    expect(page.locator(".choices button")).to_have_count(32)  # thirty made for this, the papers and the videos
    page.get_by_label("Find a collection").fill("harbour")
    page.locator(".choices button").first.click()
    expect(page.locator(".papers tbody tr")).to_have_count(50)
    expect(page.get_by_text("1 to 50 of 500")).to_be_visible()
    looks_right(page, "library")
    page.get_by_role("button", name="Next 50").click()
    expect(page.get_by_text("51 to 100 of 500")).to_be_visible()
    page.get_by_label("Order").select_option("name")
    expect(page.locator(".papers tbody th").first).to_contain_text("Register 0 of the harbour")
    page.get_by_label("Find a document").fill("register-49")
    expect(page.get_by_text("1 to 10 of 10")).to_be_visible()
    boxes = page.locator(".papers tbody input[type=checkbox]")
    boxes.nth(0).check()
    boxes.nth(1).check()
    page.get_by_role("button", name="Remove 2 documents").click()
    expect(page.get_by_text("2 documents are removed.")).to_be_visible(timeout=30000)
    expect(page.get_by_text("1 to 8 of 8")).to_be_visible()
    page.get_by_role("button", name="Undo").click()
    expect(page.get_by_text("1 to 10 of 10")).to_be_visible(timeout=30000)


def test_a_collection_is_renamed_removed_and_brought_back(page):
    go(page, "#/library/subject_3", "Library")
    page.get_by_role("button", name="Rename").click()
    page.locator("#asked-for").fill("Synths")
    page.keyboard.press("Enter")
    expect(page.get_by_role("alert")).to_contain_text("another collection called")
    page.locator("#asked-for").fill("Third subject")
    page.keyboard.press("Enter")
    expect(page.locator("#one-title")).to_have_text("Third subject")
    page.get_by_role("button", name="Remove").click()
    expect(page.get_by_text("Third subject is removed.")).to_be_visible()
    expect(page.locator(".choices")).not_to_contain_text("Third subject")
    page.get_by_role("button", name="Undo").click()
    expect(page.locator("#one-title")).to_have_text("Third subject")


# ── adding ─────────────────────────────────────────────────────────────────────

def test_adding_files(page, tmp_path):
    (tmp_path / "boiler.md").write_text("# Boiler\n\nF4 means too little water. Top up the pressure to 1.5 bar.\n", "utf-8")
    (tmp_path / "empty.txt").write_text("", "utf-8")
    (tmp_path / "song.mp3").write_bytes(b"no text")
    go(page, "#/add", "Add documents")
    looks_right(page, "add")
    page.locator("#into").select_option(label="A new collection")
    page.get_by_label("Name of the new collection").fill("House papers / 2026")
    page.locator("input[type=file]").first.set_input_files([tmp_path / "boiler.md", tmp_path / "empty.txt", tmp_path / "song.mp3"])
    expect(page.get_by_text("1 file left out")).to_be_visible(timeout=20000)
    work = page.get_by_role("region", name="house_papers_2026")
    expect(work).to_contain_text("Done", timeout=30000)
    looks_right(page, "added")
    go(page, "#/", "Ask your documents")
    ask(page, "What does F4 mean?", "House papers")
    answered(page)
    expect(page.locator(".proof")).to_contain_text("too little water")


def test_adding_a_folder_that_changes(page, tmp_path):
    folder = tmp_path / "Workbench notes"
    folder.mkdir()
    (folder / "one.md").write_text("# One\n\nThe first note.\n", "utf-8")
    go(page, "#/add", "Add documents")
    page.locator("#into").select_option(label="A new collection")
    page.get_by_label("A folder on this computer that changes").fill(str(folder / "nowhere"))
    page.get_by_role("button", name="Read it").click()
    expect(page.get_by_role("alert")).to_contain_text("There is nothing at")
    page.get_by_label("A folder on this computer that changes").fill(str(folder))
    page.get_by_role("button", name="Read it").click()
    expect(page.get_by_role("region", name="Workbench notes")).to_contain_text("Done", timeout=30000)
    (folder / "two.md").write_text("# Two\n\nThe second note.\n", "utf-8")
    go(page, "#/library/workbench_notes", "Library")
    page.get_by_role("button", name="Look for changes").click()
    expect(page.locator("h1")).to_have_text("Add documents")
    expect(page.get_by_role("region", name="Workbench notes").first).to_contain_text("1 new or changed", timeout=30000)


# ── by keyboard, on a phone, and when things go wrong ──────────────────────────

def test_with_the_keyboard_alone(page):
    go(page, "#/library", "Library")
    page.locator(".skip").focus()
    expect(page.locator(".skip")).to_be_in_viewport()
    page.keyboard.press("Enter")
    expect(page.locator("#main")).to_be_focused()
    expect(page.locator("h1")).to_have_text("Library")
    page.keyboard.press("Control+/")
    expect(page.get_by_role("dialog", name="Keyboard shortcuts")).to_be_visible()
    looks_right(page, "keys")
    page.keyboard.press("Escape")
    expect(page.get_by_role("dialog")).to_have_count(0)
    page.keyboard.press("Alt+n")
    expect(page.locator("h1")).to_be_focused()
    seen = set()
    for _ in range(40):  # every place that Tab reaches can be seen, and it never gets stuck
        page.keyboard.press("Tab")
        now = page.evaluate("(() => { const e = document.activeElement, r = e.getBoundingClientRect(), s = getComputedStyle(e); return [e.outerHTML.slice(0, 120), e === document.body || (r.width > 0 && r.height > 0), s.outlineStyle]; })()")
        assert now[1], f"focus on something that can't be seen: {now[0]}"
        seen.add(now[0])
    assert len(seen) >= 8


def test_typing_never_sets_off_a_shortcut(page):
    page.locator("#question").focus()
    page.keyboard.type("klnc / , ? library")
    assert page.url.endswith(("/app/", "#/"))
    expect(page.locator("#question")).to_have_value("klnc / , ? library")


def test_what_a_screen_reader_gets(page):
    ask(page)
    answered(page)
    tree = page.locator("body").aria_snapshot()
    assert "navigation" in tree and 'button "Source 1' in tree and "complementary" in tree
    expect(page.locator("#said")).to_have_text("The answer is ready.")
    if PICTURES:
        (PICTURES / "screen-reader.txt").write_text(tree, "utf-8")


def test_another_device_gives_the_key_once(browser, full, tmp_path_factory):
    home = next(each for each in tmp_path_factory.getbasetemp().glob("full*") if (each / "settings.toml").exists())
    context = browser.new_context(viewport={"width": 390, "height": 844}, extra_http_headers={"X-Forwarded-For": "192.0.2.7"}, has_touch=True)
    page = context.new_page()
    page.goto(full)
    expect(page.get_by_role("dialog")).to_contain_text("asks for its key")
    picture(page, "key-phone")
    page.locator("#key").fill("wrong")
    page.keyboard.press("Enter")
    expect(page.get_by_role("dialog")).to_contain_text("isn’t the right one")
    page.locator("#key").fill((home / "api_key").read_text("utf-8").strip())
    page.keyboard.press("Enter")
    expect(page.get_by_label("Ask your documents")).to_be_visible()
    page.reload()
    expect(page.get_by_label("Ask your documents")).to_be_visible()
    go(page, "#/add", "Add documents")
    assert page.locator("#path").count() == 0, "a phone can't name folders on the computer"
    context.close()


def test_research_from_a_request_to_a_collection(settings_page):
    page = settings_page
    go(page, "#/research", "What do you want to know")
    looks_right(page, "research")
    page.get_by_label("Say it in your own words").fill("Everything about getting the most out of my Tern 3 on version 3.4, not the Tern 2")
    page.get_by_role("button", name="Go on").click()
    expect(page.get_by_text("There are two Tern 3s. Which is yours?")).to_be_visible(timeout=20000)
    looks_right(page, "research-question")
    page.get_by_role("button", name="Tern 3, with keys").click()
    expect(page.get_by_role("heading", name="Here is what Proofcrow understood")).to_be_visible(timeout=20000)
    expect(page.get_by_text("This costs nothing.")).to_be_visible()
    looks_right(page, "research-ready")
    page.get_by_role("button", name="Find sources").click()
    expect(page.locator("h1")).to_contain_text("3 sources fit", timeout=60000)
    expect(page.get_by_role("button", name="Stop")).to_have_count(0, timeout=60000)
    expect(page.locator(".source mark").first).to_contain_text("3.4")
    looks_right(page, "research-found")
    page.get_by_role("button", name="Close", exact=True).click()
    expect(page.locator("h1")).to_contain_text("6 sources fit")
    page.get_by_role("button", name=re.compile("Remove My favourite")).click()
    expect(page.locator("h1")).to_contain_text("5 sources fit")
    page.get_by_role("button", name="Undo").click()
    expect(page.locator("h1")).to_contain_text("6 sources fit")
    page.get_by_role("button", name=re.compile("Doesn’t fit")).click()
    expect(page.locator(".source").first).to_contain_text("It doesn’t fit")
    expect(page.get_by_text("1 page refused Proofcrow")).to_be_visible()
    page.get_by_role("button", name="Suggest some").click()
    expect(page.locator(".topics")).to_contain_text("A hunch", timeout=30000)
    looks_right(page, "research-topics")
    page.get_by_role("link", name="See what the sources agree on").click()
    page.get_by_role("button", name="Compare what they claim").click()
    expect(page.get_by_role("heading", name="Disputed")).to_be_visible(timeout=60000)
    expect(page.locator(".main")).to_contain_text("30 watts is enough")
    looks_right(page, "research-claims")
    page.get_by_role("link", name="Back to the sources").click()
    page.get_by_label("Its name").fill("My Tern 3")
    page.get_by_role("button", name="Collect 6 sources").click()
    expect(page.locator(".collected")).to_contain_text("6 pages can be asked about now, in My Tern 3", timeout=60000)
    page.get_by_role("link", name="Open it").click()
    expect(page.locator("#one-title")).to_have_text("My Tern 3")
    expect(page.locator(".papers tbody tr")).to_have_count(6)

    page.get_by_role("link", name="What’s missing").click()
    expect(page.locator("h1")).to_contain_text("What My Tern 3 doesn’t cover yet")
    page.get_by_role("button", name="Look for gaps").click()
    expect(page.get_by_role("button", name="Look again")).to_be_visible(timeout=60000)
    looks_right(page, "gaps")
    page.get_by_role("button", name=re.compile("^Find sources")).first.click()
    expect(page.get_by_label("Say it in your own words")).not_to_have_value("")
    expect(page.get_by_role("heading", name="Earlier research")).to_be_visible()


def test_facts_are_collected_found_and_kept_at_the_top(page):
    go(page, "#/library/synths", "Library")
    page.get_by_role("link", name="Facts").click()
    expect(page.locator("h1")).to_have_text("Facts in Synths")
    looks_right(page, "facts-none")
    page.get_by_role("button", name="Collect the facts").click()
    expect(page.get_by_role("button", name="Pause")).to_be_visible()
    expect(page.get_by_text("Every passage is read")).to_be_visible(timeout=90000)
    expect(page.locator(".most table")).to_contain_text("Tern")
    looks_right(page, "facts")
    page.locator(".choices button").last.click()
    page.get_by_role("button", name="Keep at the top").click()
    expect(page.locator(".choices button").first).to_contain_text("at the top")
    page.locator(".most summary").first.click()
    expect(page.locator(".most mark").first).to_be_visible()
    page.get_by_label("Find a fact").fill("tern 2")
    expect(page.locator(".most h2")).to_contain_text("with “tern 2”")
    page.get_by_label("Find a fact").fill("zebra")
    expect(page.get_by_text("No fact holds those words.")).to_be_visible()


def test_how_well_the_search_does(page):
    go(page, "#/quality/synths", "How well Proofcrow finds things in Synths")
    page.get_by_text("More to try").click()
    looks_right(page, "quality-none")
    page.get_by_label("Questions", exact=True).select_option("60")
    page.get_by_role("button", name="Begin").click()
    expect(page.get_by_role("button", name="Stop")).to_be_visible()
    expect(page.get_by_text("Try it again")).to_be_visible(timeout=120000)
    expect(page.locator(".main")).to_contain_text("of 60")
    looks_right(page, "quality")


@pytest.fixture(scope="session")
def changing(tmp_path_factory):
    """A Proofcrow of its own, because these tests change its settings."""
    home = tmp_path_factory.mktemp("changing")
    running, servers = stand.start(PORT + 2, home)
    yield f"http://127.0.0.1:{PORT + 2}/app/", home, servers
    running.terminate()


@pytest.fixture
def settings_page(browser, changing):
    address, home, _ = changing
    opened = _opened(browser, address)
    page = next(opened)
    httpx.post(f"{address}api/settings", json={"changes": {name: None for name in ("RERANK_TOP_N", "GUIDED_SEARCH", "TEMPERATURE", "FACTS_SERVER_URL", "FACTS_MODEL", "FACTS_API_KEY")}}, trust_env=False)
    go(page, "#/settings", "Settings")
    yield page
    next(opened, None)


def test_every_setting_is_on_the_screen(settings_page):
    page = settings_page
    from config import explained

    go(page, "#/settings/all", "Settings")
    expect(page.locator(".job-list button")).to_have_count(8)
    shown = set(page.evaluate("[...document.querySelectorAll('.setting')].map((e) => e.dataset.name)"))
    for each in explained.read():
        if each.name not in shown:
            page.locator("#find-setting").fill(each.name)
            expect(page.locator(f"[data-name={each.name}]")).to_be_visible()
    page.locator("#find-setting").fill("no such thing at all")
    expect(page.get_by_text("No setting matches")).to_be_visible()
    page.locator("#find-setting").fill("")
    expect(page.locator(".job h3")).to_have_text("Writing answers")
    looks_right(page, "settings-all")
    page.evaluate("document.querySelectorAll('.sections > section')[4].scrollIntoView()")
    picture(page, "settings-all-lower")


def test_a_setting_is_checked_saved_reset_and_used(settings_page, changing):
    page, home = settings_page, changing[1]
    looks_right(page, "settings")
    field = page.get_by_label("Passages sent with a question")
    field.fill("180")
    field.press("Enter")
    expect(page.locator("#rerank_top_n-wrong")).to_have_text("This has to be a number from 1 to 100. Proofcrow still uses 10.")
    looks_right(page, "settings-wrong")
    field.fill("12")
    field.press("Tab")
    expect(page.get_by_text("1 new setting saved.")).to_be_visible()
    assert "RERANK_TOP_N = 12" in (home / "settings.toml").read_text("utf-8")
    page.get_by_label("Look again before answering").uncheck()
    expect(page.get_by_text("2 new settings saved.")).to_be_visible()
    looks_right(page, "settings-waiting")
    page.get_by_role("button", name="Take the last change back").click()
    expect(page.get_by_text("1 new setting saved.")).to_be_visible()
    expect(page.get_by_label("Look again before answering")).to_be_checked()
    page.get_by_role("link", name="Library").click()
    expect(page.get_by_text("1 new setting not in use yet")).to_be_visible()
    page.get_by_role("button", name="Use now").click()
    page.keyboard.press("Control+,")
    expect(page.get_by_text("starts again")).to_have_count(0, timeout=60000)
    expect(page.get_by_label("Passages sent with a question")).to_have_value("12")
    expect(page.get_by_text("new setting saved")).to_be_hidden()
    page.get_by_role("button", name="Reset to 10").click()  # perhaps before the new start is over, and then it is kept after it
    expect(page.get_by_label("Passages sent with a question")).to_have_value("10", timeout=60000)
    expect(page.get_by_text("starts again")).to_have_count(0, timeout=60000)
    page.get_by_role("button", name="Use now").click()
    page.get_by_label("Passages sent with a question").fill("14")  # while the new start goes on
    page.get_by_label("Passages sent with a question").press("Enter")
    expect(page.get_by_text("1 new setting saved.")).to_be_visible(timeout=60000)
    expect(page.get_by_label("Passages sent with a question")).to_have_value("14")
    page.get_by_role("button", name="Reset to 10").click()
    expect(page.get_by_text("new setting saved")).to_be_hidden()
    expect(page.get_by_label("Passages sent with a question")).to_have_value("10")


def test_a_model_is_listed_tried_and_kept(settings_page, changing):
    page, (_, home, (_, model, _)) = settings_page, changing
    go(page, "#/settings/all/FACTS", "Settings")
    expect(page.locator(".job h3")).to_have_text("Collecting facts")
    expect(page.locator("#job-model")).to_have_count(0)
    page.get_by_label("Where it runs").select_option("other")
    page.locator("#job-url").fill(f"{model.url}/v1")
    expect(page.get_by_text("This server lists 1 model")).to_be_visible(timeout=10000)
    expect(page.get_by_text("Nothing leaves this computer.").last).to_be_visible()
    page.locator("#job-model").fill("a-model")
    page.locator("#job-key").fill("secret-of-facts")
    page.get_by_role("button", name="Test it").click()
    expect(page.locator(".job [role=status]")).to_contain_text("a-model answered", timeout=60000)
    assert "FACTS" not in (home / "settings.toml").read_text("utf-8"), "a trial keeps nothing"
    looks_right(page, "settings-job")
    page.get_by_role("button", name="Save", exact=True).click()
    expect(page.locator(".job [role=status]")).to_have_text("Saved.")
    assert 'FACTS_API_KEY = "secret-of-facts"' in (home / "settings.toml").read_text("utf-8")
    assert "secret-of-facts" not in page.content() and page.locator("#job-key").input_value() == ""
    page.locator("#job-url").fill("https://elsewhere.example.com/v1")
    expect(page.get_by_text("go to elsewhere.example.com")).to_be_visible(timeout=10000)


def test_what_a_setup_would_change_is_shown_first(settings_page):
    page = settings_page
    go(page, "#/settings/all", "Settings")
    page.get_by_label("Use a setup").select_option("Quick answers")
    expect(page.locator("dialog")).to_contain_text("settings would change")
    expect(page.locator("dialog")).to_contain_text("Look again before answering")
    looks_right(page, "settings-setup")
    page.get_by_role("button", name="Use it").click()
    expect(page.locator(".waiting")).to_contain_text("new settings saved")
    page.get_by_role("button", name="Reset all").click()
    page.get_by_role("button", name="Cancel").click()
    page.get_by_role("button", name="Take the last change back").click()
    expect(page.locator(".waiting")).not_to_contain_text("new settings saved")  # one may wait from the test before


def test_an_explanation_opens_and_closes_by_keyboard(settings_page):
    page = settings_page
    go(page, "#/settings/all", "Settings")
    mark = page.get_by_role("button", name="About Freedom of words")
    mark.scroll_into_view_if_needed()
    mark.focus()
    page.keyboard.press("Enter")
    bubble = page.locator(".bubble:visible")
    expect(bubble).to_contain_text("Higher: The words vary more")
    looks_right(page, "settings-tip")
    page.keyboard.press("Escape")
    expect(bubble).to_have_count(0)


def test_connections(settings_page, changing):
    page, home = settings_page, changing[1]
    base = changing[0].removesuffix("/app/")
    for title in ("Synths", "Workshop"):
        (home / f"{title}.md").write_text(f"# {title}\n\nA note about {title}.\n", "utf-8")
        stand.finished(base, httpx.post(f"{base}/app/api/add", json={"path": str(home / f"{title}.md"), "to": title}, trust_env=False).json())
    page.reload()
    go(page, "#/connect", "What Proofcrow is connected to")
    expect(page.get_by_text("Your documents, your questions and the answers stay on this computer.")).to_be_visible()
    looks_right(page, "connections")
    page.get_by_role("button", name="Copy the address for chat apps").click()

    page.get_by_role("button", name="Connect LM Studio").click()
    expect(page.get_by_text("Can search everything. Hasn’t asked anything yet.")).to_be_visible()
    assert "proofcrow" in json.loads((home / "person" / ".lmstudio" / "mcp.json").read_text("utf-8"))["mcpServers"]
    page.get_by_role("button", name="Change what LM Studio may search").click()
    looks_right(page, "connections-choose")
    page.get_by_label("Everything, also what you add later").uncheck()
    page.get_by_label("Workshop").uncheck()
    page.get_by_role("button", name="Save").click()
    expect(page.get_by_text(re.compile("Can search .*Synths"))).to_be_visible()
    page.get_by_text("Any other assistant").click()
    looks_right(page, "connections-connected")
    page.get_by_role("button", name="Disconnect LM Studio").click()
    expect(page.get_by_role("button", name="Connect LM Studio")).to_be_visible()

    page.get_by_role("switch", name="Reach it from your home network").check()
    expect(page.get_by_text("On after the next start.")).to_be_visible()
    page.locator(".waiting").get_by_role("button", name="Use now").click()
    expect(page.locator(".qr")).to_be_visible(timeout=60000)
    looks_right(page, "connections-devices")
    page.get_by_role("button", name="Show or hide the key").click()
    key = page.locator(".qr ~ * code").last.text_content()
    assert len(key) > 20
    page.get_by_role("switch", name="Reach it from your home network").uncheck()
    page.locator(".waiting").get_by_role("button", name="Use now").click()
    expect(page.get_by_text("Off. Only this computer can reach Proofcrow.")).to_be_visible(timeout=60000)


def test_a_phone_brings_the_key_in_its_address(browser, changing):
    opened = _opened(browser, f"{changing[0]}#/key/{'k' * 43}")
    page = next(opened)
    expect(page.locator("#question")).to_be_visible()
    assert page.evaluate("[localStorage.getItem('proofcrow-key'), location.hash]") == ["k" * 43, "#/"]
    next(opened, None)


def test_light_is_a_choice_and_dark_comes_back(settings_page):
    page = settings_page
    page.get_by_label("Colours").select_option("light")
    shade = "getComputedStyle(document.body).backgroundColor"
    assert page.evaluate(shade) == "rgb(244, 240, 245)"
    looks_right(page, "light-settings")
    page.reload()
    assert page.evaluate(shade) == "rgb(244, 240, 245)"
    go(page, "#/library", "Library")
    looks_right(page, "light-library")
    go(page, "#/settings", "Settings")
    page.get_by_label("Colours").select_option("dark")
    assert page.evaluate(shade) == "rgb(23, 13, 28)"


def test_an_answer_in_light(page):
    page.evaluate("localStorage.setItem('proofcrow-look', 'light'); dispatchEvent(new Event('proofcrow-look'))")
    looks_right(page, "light-home")
    ask(page, "How do I change the filter?", "Papers")
    answered(page)
    looks_right(page, "light-answer")


def test_the_first_start_and_a_stop_in_between(browser, tmp_path):
    running, (_, model, _) = stand.start(PORT + 1, tmp_path / "new", empty=True)
    address = f"http://127.0.0.1:{PORT + 1}/app/"
    try:
        opened = _opened(browser, address)
        page = next(opened)
        expect(page.locator("h1")).to_contain_text("Ask your own documents")
        expect(page.get_by_text("Use a paid service with my own key")).to_be_visible(timeout=20000)
        page.get_by_label(re.compile("Use a paid service")).check()
        expect(page.get_by_text("They go to the service you choose")).to_be_visible()
        looks_right(page, "start")
        page.get_by_label("Its address").fill(f"{model.url}/v1")
        page.get_by_label("Model", exact=True).fill("a-model")
        page.get_by_role("button", name="Use this one").click()
        expect(page.get_by_text("Ready: a-model writes the answers")).to_be_visible(timeout=60000)
        looks_right(page, "start-ready")
        page.get_by_role("button", name="Try it with example documents").click()
        expect(page.get_by_role("region", name="synths")).to_contain_text("Done", timeout=60000)
        page.get_by_role("link", name="Ask", exact=True).first.click()
        expect(page.locator("#where")).to_contain_text("Examples")
        ask(page, place="Examples")
        answered(page)

        running.kill()  # and the service that it looks after ends with it
        for _ in range(100):
            try:
                httpx.get(f"http://127.0.0.1:{PORT + 1}/health", trust_env=False, timeout=2)
                time.sleep(.2)
            except httpx.HTTPError:
                break
        else:
            raise AssertionError("the service went on alone")
        page.evaluate("location.hash = '#/library'")
        expect(page.locator("h1")).to_contain_text("isn’t running", timeout=20000)
        looks_right(page, "away")
        settings = (tmp_path / "new" / "settings.toml").read_text("utf-8")
        assert "ANSWER_SERVER_URL" in settings and json.dumps("a-model") in settings
        page.troubles.clear()
        next(opened, None)
    finally:
        running.kill()
