"""Run the shared heap check before timed math examples in this test directory."""

from tests.practice._sympy_timing import pytest_runtest_setup

__all__ = ["pytest_runtest_setup"]
