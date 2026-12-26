"""The shares that GitHub runs side by side hold every test file, and none twice."""

from pathlib import Path

import pytest

from tests import parts

FILES = [each.stem for each in Path(__file__).parent.glob("test_*.py")]


@pytest.mark.parametrize("of", [1, 2, 3, 5, 100])
def test_every_file_is_in_one_share(of):
    shares = parts.share(FILES, of)
    assert len(shares) == of
    assert sorted(name for share in shares for name in share) == sorted(FILES)
    assert parts.share(FILES[::-1], of) == shares, "every computer has to come to the same shares"


def test_the_shares_are_about_even():
    seconds = [sum(parts.SLOW.get(name, parts.QUICK) for name in share) for share in parts.share(FILES, 3)]
    assert max(seconds) < 1.1 * min(seconds)


@pytest.mark.parametrize("text", ["", "3", "0/3", "4/3", "a/b", "1/3/5"])
def test_other_words_are_refused(text):
    with pytest.raises(ValueError, match="--part takes"):
        parts.wanted(text)
