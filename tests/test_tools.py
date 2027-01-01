"""The checks that guard a release."""

import pytest

from tools.check_licences import is_accepted


@pytest.mark.parametrize("licence", [
    "MIT", "MIT License; Academic Free License (AFL)", "MPL-2.0 AND (Apache-2.0 OR MIT)",
    "Mozilla Public License 2.0 (MPL 2.0)", "(Apache-2.0 OR BSD-3-Clause) AND LicenseRef-PdfiumThirdParty",
    "Apache-2.0 AND Apache-2.0 WITH LLVM-exception", "ISC License (ISCL)",
    "BSD-3-Clause, Apache-2.0, dependency licenses", "Apache License, Version 2.0",
])
def test_licences_that_only_ask_for_a_notice_pass(licence):
    assert is_accepted(licence)


@pytest.mark.parametrize("licence", [
    "GNU Affero General Public License v3", "GPL-3.0-or-later", "MIT AND GPL-2.0-only", "MIT, GPL-2.0-only",
    "GNU General Public License v3 (GPLv3)", "none given", "",
])
def test_licences_that_reach_proofcrow_itself_or_are_unknown_are_stopped(licence):
    assert not is_accepted(licence)
