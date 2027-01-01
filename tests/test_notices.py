"""Everything that Proofcrow is made of is named, with a licence that allows passing Proofcrow on."""

import shutil

import pytest

from app import setting_up, tuning
from config import settings
from tools import notices

PAGE = notices.PAGE.read_text("utf-8")


@pytest.mark.skipif(not shutil.which("uv"), reason="uv says what is locked")
def test_the_page_names_every_locked_package_for_every_computer():
    packages = notices.shipped()
    assert len(packages) > 100 and "torch" in packages and any(name.startswith("nvidia-") for name in packages)
    assert notices.faults(PAGE, packages) == []


def test_what_is_wrong_with_the_page_is_said():
    page = "| [one](https://o.ne) | 1.0 | MIT |\n| [two](https://t.wo) | 1.0 | GPL-3.0 |\n| [three](https://t.hree) | 1.0 | MIT |\n"
    assert notices.faults(page, {"one": "1.0", "two": "1.0", "three": "2.0", "four": "1.0"}) == [
        "three 2.0 is missing", "four 1.0 is missing", "two has a licence that nobody has checked: GPL-3.0"]
    assert notices.faults(page, {"one": "1.0", "three": "1.0"}) == [
        "two isn't in Proofcrow any more", "two has a licence that nobody has checked: GPL-3.0"]


def test_the_page_names_every_model_that_proofcrow_fetches():
    models = {settings.EMBED_MODEL, settings.RERANKER_MODEL, settings.CHECKER_MODEL, settings.SCAN_MODEL, *tuning.TRY,
              *(name for _, name, _ in setting_up.SUGGESTED)}
    named = {name for name, *_ in notices.MODELS}
    assert models <= named and all(f"| [{name}](" in PAGE for name in named)
    assert all(notices.is_accepted(licence) for _, _, licence, _ in notices.MODELS)


def test_the_download_holds_the_licence_of_what_is_in_it():
    from installer.package import contents

    assert notices.PAGE.name in {str(name) for name in contents()} or not (notices.ROOT / ".git").exists()
    assert "Permission is hereby granted, free of charge" in PAGE and "Astral Software Inc." in PAGE
