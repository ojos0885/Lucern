"""Import-quality spot checks (task T10).

A knowledge base can index a 700-page PDF "successfully" and still hand the
tutor a page whose formulas lost their operators, whose tables collapsed into
one row, or whose figures lost their captions. The index reports success
because parsing did not crash — not because the text matches the page.

This package turns that gap into a reviewable workflow: sample pages, show the
original page next to the parsed text, let a reviewer mark one of four defect
types, and keep every verdict in an append-only JSONL log so the problem rate
is a number instead of an impression.
"""

from .review import (
    ISSUE_TYPES,
    QualityReviewError,
    VERDICTS,
    append_record,
    page_catalog,
    page_detail,
    read_records,
    reparse_plan,
    review_root,
    sample_pages,
    summarize,
)

__all__ = [
    "ISSUE_TYPES",
    "VERDICTS",
    "QualityReviewError",
    "append_record",
    "page_catalog",
    "page_detail",
    "read_records",
    "reparse_plan",
    "review_root",
    "sample_pages",
    "summarize",
]
