"""Tests for isolated SymPy verification sandbox & zero top-level import invariant."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

from deeptutor.reading.sheet_sympy_check import (
    check_deck_sympy,
    extract_equations_from_text,
    run_sympy_batch,
    validate_math_ast,
)


def test_zero_top_level_sympy_import_on_api_and_checker() -> None:
    dt_src_root = Path(__file__).resolve().parents[2]
    probe = (
        "import json, sys; "
        "import deeptutor.api.main; "
        "import deeptutor.reading.sheet_sympy_check; "
        "print(json.dumps({'has_sympy': 'sympy' in sys.modules}))"
    )
    proc = subprocess.run(
        [sys.executable, "-c", probe],
        cwd=str(dt_src_root),
        capture_output=True,
        text=True,
        check=True,
    )
    data = json.loads(proc.stdout.strip().splitlines()[-1])
    assert data["has_sympy"] is False, "sympy must NOT be imported in main server process"


def test_ast_whitelist_blocks_adversarial_injections_and_pow_towers(tmp_path: Path) -> None:
    evil_file = tmp_path / "pwned.txt"
    injections = [
        f"__import__('os').system('echo pwn > {evil_file}')",
        f"open('{evil_file.as_posix()}', 'w').write('x')",
        "().__class__.__mro__",
        "getattr(int, '__doc__')",
        "2**3**4",
        "2**999",
        "1 + " + "+".join(["1"] * 120),  # > 200 chars
    ]
    for bad_expr in injections:
        ok, reason = validate_math_ast(bad_expr)
        assert ok is False, f"AST whitelist unexpectedly accepted: {bad_expr}"
        assert reason

    statuses = run_sympy_batch([(bad, "1") for bad in injections])
    assert all(st == "rejected_unsafe" for st in statuses)
    assert not evil_file.exists(), "Sandbox MUST NOT execute injected code"


def test_sympy_verifies_valid_flags_wrong_and_skips_assignments() -> None:
    # Assignment-only lines should be skipped cleanly
    assert extract_equations_from_text("已知：t = 0.04 s") == []
    assert extract_equations_from_text("F = m * a") == []

    deck = {
        "pages": [
            {
                "pageId": "pg_sympy",
                "nodes": [
                    {
                        "id": "n_kinematics_ok",
                        "tier": "concept",
                        "title": "匀变速位移",
                        "microExample": {
                            "stem": "代入公式得：s = 2 * 5 + 0.5 * 2 * 5^2 = 35 m",
                            "solutionSteps": ["计算得 \\frac{1}{2}*4*3^2 = 18"],
                        },
                    },
                    {
                        "id": "n_doppler_ok",
                        "tier": "concept",
                        "title": "多普勒频移",
                        "microExample": {
                            "stem": "f = (5 + 0.2)/0.2 * 50 = 1300 Hz",
                            "solutionSteps": ["代数恒等式 (a+b)^2 = a^2 + 2*a*b + b^2"],
                        },
                    },
                    {
                        "id": "n_wrong_arith",
                        "tier": "concept",
                        "title": "算错示例1",
                        "microExample": {
                            "stem": "计算 2 * 20 = 16",
                            "solutionSteps": ["错误计算"],
                        },
                    },
                    {
                        "id": "n_wrong_chain",
                        "tier": "concept",
                        "title": "算错示例2",
                        "microExample": {
                            "stem": "f = (5+0.2)/0.2 * 50 = 999",
                            "solutionSteps": ["代值失误"],
                        },
                    },
                    {
                        "id": "n_no_eq",
                        "tier": "concept",
                        "title": "纯概念描述",
                        "microExample": {
                            "stem": "物体保持匀速直线运动时合力为零。",
                            "solutionSteps": ["t = 0.04 s"],
                        },
                    },
                    {
                        "id": "n_injection",
                        "tier": "concept",
                        "title": "恶意注入测试",
                        "microExample": {
                            "stem": "__import__('os').system('echo pwn') = 1",
                            "solutionSteps": ["恶意代码应被拦截"],
                        },
                    },
                ],
            }
        ],
        "verificationSummary": {
            "totalFormulas": 0,
            "katexPassed": 0,
            "katexAutoFixed": 0,
            "katexFailedIds": [],
            "verbatimAnchorCount": 0,
            "downgradedToSynthesisCount": 0,
            "sympyCheckedCount": 0,
            "sympyFlaggedIds": [],
        },
    }

    res = check_deck_sympy(deck)
    nodes_by_id = {n["id"]: n for n in deck["pages"][0]["nodes"]}

    assert nodes_by_id["n_kinematics_ok"]["microExample"]["sympyVerified"] == "verified"
    assert nodes_by_id["n_doppler_ok"]["microExample"]["sympyVerified"] == "verified"
    assert nodes_by_id["n_wrong_arith"]["microExample"]["sympyVerified"] == "flagged"
    assert nodes_by_id["n_wrong_chain"]["microExample"]["sympyVerified"] == "flagged"
    assert nodes_by_id["n_no_eq"]["microExample"]["sympyVerified"] == "not_applicable"
    assert nodes_by_id["n_injection"]["microExample"]["sympyVerified"] == "not_applicable"

    assert res["sympyCheckedCount"] == 4
    assert res["sympyFlaggedIds"] == ["n_wrong_arith", "n_wrong_chain"]
    assert deck["verificationSummary"]["sympyCheckedCount"] == 4
    assert deck["verificationSummary"]["sympyFlaggedIds"] == ["n_wrong_arith", "n_wrong_chain"]


def test_sympy_adversarial_edge_cases_and_batch_timing() -> None:
    import time

    adversarial_rejects = [
        "getattr(__builtins__, '__import__')('os')",
        "().__class__.__mro__[1].__subclasses__()",
        "9**9**9**9",
        "2**(2**(2**10))",
        r"\frac{1}{",
    ]
    for expr in adversarial_rejects:
        ok, _ = validate_math_ast(expr)
        assert ok is False, f"Expected AST rejection for {expr!r}"
    assert all(st == "rejected_unsafe" for st in run_sympy_batch([(e, "1") for e in adversarial_rejects]))

    deck = {
        "pages": [
            {
                "pageId": "pg_edge",
                "nodes": [
                    {
                        "id": "n_neg_exp",
                        "tier": "concept",
                        "title": "负指数",
                        "microExample": {"stem": "10**(-2) = 0.01", "solutionSteps": ["ok"]},
                    },
                    {
                        "id": "n_sqrt_pow",
                        "tier": "concept",
                        "title": "根式幂",
                        "microExample": {"stem": "x**(1/2) = sqrt(x)", "solutionSteps": ["ok"]},
                    },
                    {
                        "id": "n_chain_err",
                        "tier": "concept",
                        "title": "连等式错误",
                        "microExample": {"stem": "a = 1 + 2 = 3 = 4", "solutionSteps": ["err"]},
                    },
                    {
                        "id": "n_malformed",
                        "tier": "concept",
                        "title": "残缺LaTeX",
                        "microExample": {"stem": r"\frac{1}{ = 2", "solutionSteps": ["skip"]},
                    },
                    {
                        "id": "n_func_def",
                        "tier": "concept",
                        "title": "函数定义",
                        "microExample": {"stem": "f(x) = x^2", "solutionSteps": ["定义函数 g(t) = 2*t"]},
                    },
                    {
                        "id": "n_inline_units",
                        "tier": "concept",
                        "title": "行内物理单位",
                        "microExample": {"stem": "10 m + 5 m = 15 m", "solutionSteps": ["位移相加"]},
                    },
                    {
                        "id": "n_alg_expand",
                        "tier": "concept",
                        "title": "代数展开与三角恒等式",
                        "microExample": {
                            "stem": "x(x+1) = x^2 + x",
                            "solutionSteps": ["sin(x)^2 + cos(x)^2 = 1"],
                        },
                    },
                ],
            }
        ],
        "verificationSummary": {},
    }
    res = check_deck_sympy(deck)
    by_id = {n["id"]: n["microExample"]["sympyVerified"] for n in deck["pages"][0]["nodes"]}
    assert by_id["n_neg_exp"] == "verified"
    assert by_id["n_sqrt_pow"] == "verified"
    assert by_id["n_chain_err"] == "flagged"
    assert by_id["n_malformed"] == "not_applicable"
    assert by_id["n_func_def"] == "not_applicable", "Function notation f(x) = x^2 / g(t) = 2*t must be skipped"
    assert by_id["n_inline_units"] == "verified", "Inline units 10 m + 5 m = 15 m must verify cleanly"
    assert by_id["n_alg_expand"] == "verified"
    assert "n_chain_err" in res["sympyFlaggedIds"]

    # Batch of 30 equations must finish well under 4.0s
    batch_nodes = [
        {
            "id": f"bn_{i}",
            "tier": "concept",
            "title": f"Batch {i}",
            "microExample": {
                "stem": f"s = {i}*2 + 0.5*4*3^2 = {i*2 + 18}",
                "solutionSteps": [f"\\frac{{1}}{{2}}*{i+2}*4 = {(i+2)*2}"],
            },
        }
        for i in range(30)
    ]
    t0 = time.perf_counter()
    bres = check_deck_sympy({"pages": [{"pageId": "pb", "nodes": batch_nodes}], "verificationSummary": {}})
    elapsed = time.perf_counter() - t0
    assert bres["sympyCheckedCount"] == 30
    assert elapsed < 4.0, f"30-equation batch exceeded 4.0s limit: {elapsed:.2f}s"


def test_assignments_are_local_exact_and_approximate_comparisons_are_distinct():
    examples = [
        {"stem": "x=2, x+3=5"}, {"stem": "x+3=5"},
        {"stem": "v=v_0+a*t=2+3*4=14"}, {"stem": "2+2=4.07"},
        {"stem": r"2+2\approx 4.07"}, {"stem": r"10\,\mathrm{m}+5\,\mathrm{m}=15\,\mathrm{m}"},
        {"stem": "x=2", "solutionSteps": ["x+3=6"]},
        {"stem": r"v=10\,m/s+5\,m/s=15\,m/s"},
    ]
    deck = {"pages": [{"nodes": [{"id": str(i), "microExample": ex} for i, ex in enumerate(examples)]}]}
    check_deck_sympy(deck)
    assert [e["sympyVerified"] for e in examples] == [
        "verified", "skipped", "verified", "flagged", "verified", "verified", "flagged", "verified",
    ]


def test_batch_limits_timeout_and_recovery(monkeypatch):
    from deeptutor.reading import sheet_sympy_check as checker
    assert set(run_sympy_batch([("2+2", "4")] * 65)) == {"not_applicable"}
    assert set(run_sympy_batch([("1+" * 80 + "1", "81")] * 60)) == {"not_applicable"}
    with monkeypatch.context() as patch:
        patch.setattr(checker, "SUBPROCESS_TIMEOUT_SECONDS", 0.001)
        assert run_sympy_batch([("2+2", "4")]) == ["not_applicable"]
    assert run_sympy_batch([("2+2", "4")]) == ["verified"]
