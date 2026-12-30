"""Keep pending full-heap collections out of timed verifier calls."""

from __future__ import annotations

import gc

import pytest


def pytest_runtest_setup(item: pytest.Item) -> None:
    """Reclaim cycles between generated examples on large, long-lived test heaps."""
    if not item.path.name.startswith(
        ("test_calc300_", "test_univ_", "test_physics_", "test_stem_")
    ):
        return
    # The atlas and SymPy make a gen-2 collection on Windows slower than a
    # full 250 ms parser budget. Collect only when the generation is due.
    # Keep GC enabled, the real wall clock running and every rejection final.
    threshold = gc.get_threshold()[2]
    if gc.isenabled() and threshold and gc.get_count()[2] >= threshold:
        gc.collect(2)
