from scripts.check_ruff_delta import ChangedLines, formatted_edits, new_diagnostics
from scripts.check_security_delta import new_findings


def finding(name, row, code="F401"):
    return {
        "filename": name,
        "code": code,
        "message": "finding",
        "location": {"row": row, "column": 1},
        "end_location": {"row": row, "column": 4},
    }


def test_moved_copied_and_undefined_name_findings_cannot_spend_deleted_debt():
    before = {"a.py": ["start", "unused", "end"]}
    after = {"a.py": ["inserted", "start", "unused", "unused", "end"], "moved.py": ["unused"]}
    original = [finding("a.py", 2), finding("retired.py", 1), finding("a.py", 1, "F821")]
    current = [
        finding("a.py", 3),
        finding("a.py", 4),
        finding("moved.py", 1),
        finding("a.py", 2, "F821"),
    ]
    result = list(
        new_diagnostics(
            original, current, lambda file: ChangedLines(before.get(file, []), after[file])
        )
    )
    assert result == current[1:]


def test_formatter_reports_new_ranges_and_leaves_untouched_debt_in_context():
    before = ["old=1", "middle = 2", "old = 9"]
    after = ["old=1", "middle = 2", "new=3"]
    formatted = ["old = 1", "middle = 2", "new = 3"]
    assert list(ChangedLines(before, after).formatting_edits(after, formatted)) == [3]
    assert list(ChangedLines([], after).formatting_edits(after, formatted)) == [1, 3]


def test_new_file_or_removed_final_newline_is_checked():
    current, formatted = b"x = 1", b"x = 1\n"
    for before in (None, formatted):
        mapping = ChangedLines((before or b"").splitlines(), current.splitlines())
        assert list(formatted_edits(before, current, formatted, mapping)) == [1]
    legacy = ChangedLines([current], [current])
    assert list(formatted_edits(current, current, formatted, legacy)) == []


def test_old_bandit_finding_cannot_cover_a_new_call_in_the_same_file():
    original = {
        "filename": "query.py",
        "test_id": "B608",
        "issue_severity": "MEDIUM",
        "issue_confidence": "MEDIUM",
        "issue_text": "review query",
        "col_offset": 8,
        "end_col_offset": 24,
        "line_range": [1],
        "line_number": 1,
    }
    high = {**original, "test_id": "high-rule", "issue_severity": "HIGH"}
    new = {**original, "line_range": [2], "line_number": 2}
    lines = ChangedLines(["original"], ["original", "new query"])
    assert list(new_findings([original, high], [original, new, high], lambda _name: lines)) == [
        new,
        high,
    ]
