"""Inventory contracts for the ten full subjects and the two separate outlines."""

from collections import Counter

CORE = {
    "j_math",
    "j_phys",
    "j_chem",
    "h_math",
    "h_phys",
    "h_chem",
    "h_bio",
    "u_calc",
    "u_prob",
    "u_linalg",
}
OUTLINES = {"u_discrete", "j_bio"}


def check_units(unit_files):
    counts = Counter(f.parent.parent.name for f in unit_files)
    assert set(counts) == CORE | OUTLINES
    assert sum(counts[k] for k in CORE) == 121
    assert all(counts[k] == 4 for k in OUTLINES)


def check_kcs(kids):
    counts = Counter(kid.split(".")[0] for kid in kids)
    assert set(counts) == CORE | OUTLINES
    assert sum(counts[k] for k in CORE) == 3992
    assert all(counts[k] == 36 for k in OUTLINES)
