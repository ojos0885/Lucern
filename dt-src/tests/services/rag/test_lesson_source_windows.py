"""Do not lose complete OCR evidence between retrieval and lesson selection."""

from hashlib import sha256

import pytest

from deeptutor.learning.lesson_evidence import _merge_page_text, _retrieved_excerpt


def source(text):
    digest = sha256(text.encode()).hexdigest()
    return {
        "evidence_text": text,
        "evidence_text_truncated": False,
        "evidence_sha256": digest,
        "evidence_window": {"schema": "indexed-source-window-v1", "source_text_sha256": digest},
    }


def test_late_formula_survives_scanned_lesson_selection():
    text = "Explanation. " * 200 + "\n\n$$\\operatorname{Var}(X)=2n.$$"
    assert len(text) > 2000 and _retrieved_excerpt(source(text)) == text


@pytest.mark.parametrize("change", ["hash", "truncated", "oversize", "unknown_schema"])
def test_unverified_window_does_not_expand_legacy_preview(change):
    entry = source("x" * 2500)
    if change == "hash":
        entry["evidence_window"]["source_text_sha256"] = "0" * 64
    elif change == "truncated":
        entry["evidence_text_truncated"] = True
    elif change == "oversize":
        entry = source("x" * 6001)
    else:
        entry["evidence_window"]["schema"] = "unknown"
    assert len(_retrieved_excerpt(entry)) == 2000


def test_merge_keeps_complete_larger_window_and_deduplicates():
    prefix = "First definition."
    complete = prefix + "\n\nA complete derivation and conclusion."
    assert _merge_page_text(prefix, complete) == complete
    assert _merge_page_text(complete, prefix) == complete
    assert _merge_page_text(complete, complete) == complete


def test_over_budget_merge_does_not_cut_new_formula_in_half():
    first = "A" * 5000
    second = "B" * 3990 + "\n$$x+y=z$$"
    assert _merge_page_text(first, second) == first
    assert _merge_page_text("A short premise", second).endswith("$$x+y=z$$")
