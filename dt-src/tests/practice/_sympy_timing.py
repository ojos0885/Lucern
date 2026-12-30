"""Schedule pending collections between timed SymPy checks, including large sweeps."""

from __future__ import annotations

import gc

import pytest


def collect_pending_cycles() -> None:
    # A full collection of the atlas and SymPy object graphs can take longer
    # than a 250 ms parser deadline on Windows. Never disable GC, interrupt a
    # running check, change the clock, or retry a rejected answer.
    threshold = gc.get_threshold()[2]
    if gc.isenabled() and threshold and gc.get_count()[2] >= threshold:
        gc.collect(2)


def pytest_runtest_setup(item: pytest.Item) -> None:
    if item.path.name.startswith(
        (
            "test_calc300_",
            "test_univ_",
            "test_physics_",
            "test_stem_",
            "test_school_",
            "test_chemistry_",
        )
    ):
        collect_pending_cycles()
