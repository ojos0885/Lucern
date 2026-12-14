"""Regression tests for Knowledge Sheet Extractor boundary & control-char recovery bugs."""

from __future__ import annotations

import pytest

from deeptutor.reading.knowledge_sheet_extractor import (
    apply_gate1_katex,
    level1_clean_json_text,
    parse_branch_response_level3,
    recover_ascii_control_chars,
)


@pytest.mark.parametrize(
    ("corrupted_latex", "expected_tex"),
    [
        ("\x09heta_1 = 30^\\circ", r"\theta_1"),
        ("\x0crac12 m v^2", r"\frac12"),
        ("\x08eta_0 + 1", r"\beta_0"),
        ("\x0dho_0 g h", r"\rho_0"),
    ],
)
def test_ctrl_recovery_preserves_subscript_and_digit_tex_commands(
    corrupted_latex: str,
    expected_tex: str,
) -> None:
    """Valid KaTeX commands followed by '_' or digits (e.g. \\theta_1, \\frac12) must recover from raw ASCII control bytes."""
    raw = (
        '{"nodes": [{"id": "n1", "tier": "concept", "title": "TeX Control Recovery", '
        f'"formulas": [{{"id": "f1", "latex": "{corrupted_latex}", "isCoreLaw": true}}]}}], '
        '"edges": []}'
    )
    recovered = recover_ascii_control_chars(raw)
    assert expected_tex.replace("\\", "\\\\") in recovered, (
        f"recover_ascii_control_chars failed on {corrupted_latex!r}: got {recovered!r}"
    )

    cleaned = level1_clean_json_text(raw)
    nodes, _ = parse_branch_response_level3(cleaned)
    assert len(nodes) == 1, f"Level 3 dropped node due to unrecovered control char in {cleaned!r}"
    assert expected_tex in nodes[0]["formulas"][0]["latex"]

    deck = {"pages": [{"pageId": "pg_1", "nodes": nodes, "edges": []}]}
    report = apply_gate1_katex(deck, use_node_katex=False)
    assert report["katexFailedIds"] == []
