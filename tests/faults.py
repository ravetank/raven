"""Marks a test for a fault that the December 2026 audit found.

The test describes the right behaviour, so it fails until the fault is fixed.
`strict` makes the suite fail if a marked test starts passing, so the branch
that fixes a fault has to remove its mark in the same change.
"""

import pytest


def fault(number: int, fixed_on: str):
    return pytest.mark.xfail(strict=True, reason=f"audit fault {number}, fixed on {fixed_on}")
