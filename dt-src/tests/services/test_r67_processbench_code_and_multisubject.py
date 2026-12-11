"""Round 67 P1.1 (Q4/F3b, Q7, Q8): ProcessBench Step-K Verifier, Python Sandbox Grader & Multi-Subject Generalization."""

from __future__ import annotations

from pathlib import Path
import sys
import sqlite3

import pytest

from deeptutor.services.practice.closed_loop_engine import grade_subjective_submission
from deeptutor.services.practice import code_sandbox
from deeptutor.services.practice.code_sandbox import audit_python_ast, grade_python_code
from deeptutor.services.practice.encoding_ladder import (
    build_key_point_checklist,
    grade_key_point_checklist,
    start_encoding_ladder,
    submit_encoding_ladder_step,
)
from deeptutor.services.practice.grading import DETERMINISTIC_TIERS, grade_deterministic
from deeptutor.services.practice.learner_model import compute_kc_mastery_states
from deeptutor.services.practice.step_verifier import verify_derivation_steps
from deeptutor.services.practice.storage import PracticeStore
from deeptutor.services.session.sqlite_store import SQLiteSessionStore


@pytest.mark.asyncio
async def test_r67_p11_processbench_step_k_localization_without_spoiler():
    """Q4/F3b:
    - Marks steps 1..k-1 as 'valid', step k as 'error', and k+1..N as 'unverified'.
    - Socratic prompt targets step k WITHOUT leaking the final answer (6).
    """
    steps = "\n".join(
        [
            "Step 1: 2x + 5 = 17",
            "Step 2: 2x = 22",
            "Step 3: x = 11",
        ]
    )
    res = await verify_derivation_steps(
        steps,
        expected_answer="6",
        question="求解方程 2x + 5 = 17",
        language="zh",
        allow_llm=False,
    )
    assert res["verification_tier"] == "deterministic_sympy"
    assert res["all_valid"] is False
    assert res["earliest_error_step"] == 2
    assert [s["status"] for s in res["steps"]] == ["valid", "error", "unverified"]
    # Zero spoiler of final answer '6'!
    assert "6" not in res["socratic_followup"]
    assert "6" not in res["steps"][1]["hint"]

    # Substitution differential check: `u = x^2, du = x dx` catches missing factor 2 at Step 1!
    sub_steps = "\n".join(
        [
            "令 u = x^2, du = x dx",
            "= e^1 - e^0",
        ]
    )
    sub_res = await verify_derivation_steps(
        sub_steps,
        expected_answer="e - 1",
        question=r"\int_0^1 2x e^{x^2} dx",
        language="zh",
        allow_llm=False,
    )
    assert sub_res["earliest_error_step"] == 1
    assert sub_res["steps"][0]["status"] == "error"
    assert sub_res["steps"][1]["status"] == "unverified"


@pytest.fixture
def trusted_code_test_runner(monkeypatch):
    """Exercise the grader protocol with trusted arithmetic fixtures on any OS."""
    script = "\n".join(
        line for line in code_sandbox._RUNNER_SCRIPT.splitlines()
        if line != "import resource" and not line.startswith("    resource.setrlimit(")
    )
    monkeypatch.setattr(code_sandbox, "_RUNNER_SCRIPT", script)
    monkeypatch.setattr(code_sandbox, "_sandbox_argv", lambda directory: [
        sys.executable, "-I", "-S", str(directory / "_runner.py"), str(directory / "_payload.json"),
    ])


@pytest.mark.asyncio
async def test_processbench_rejects_extraneous_solution_in_equation_chain():
    result = await verify_derivation_steps(
        "2*x + 5 = 17\n(x - 6)*(x + 1) = 0\nx = 6",
        expected_answer="x = 6",
        question="求解：2*x + 5 = 17",
        allow_llm=False,
    )
    assert result["earliest_error_step"] == 2
    assert result["all_valid"] is False


def test_python_grading_requires_system_isolation(monkeypatch):
    monkeypatch.setattr(code_sandbox, "_sandbox_argv", lambda _: None)

    def unexpected_launch(*args, **kwargs):
        pytest.fail("The grader must not start a host Python process")

    monkeypatch.setattr(code_sandbox.subprocess, "run", unexpected_launch)
    reference = "def square(n): return n * n"
    grade = grade_deterministic(reference, reference, question="Implement square in Python")
    assert grade.correct is None
    assert grade.tier == "undetermined"


def test_r67_p11_python_sandbox_ast_security_timeout_counterexample_and_pass(trusted_code_test_runner):
    """Q7:
    - AST security blocks os/subprocess/open/__subclasses__ reflection escapes.
    - 2.0s timeout kills infinite loops cleanly.
    - Failing implementation returns exact failing input/expected/actual counterexample.
    - Correct implementation returns deterministic `code_unit_test` pass (`needs_confirmation=False`).
    """
    assert "code_unit_test" in DETERMINISTIC_TIERS

    # 1. AST policy blocks imports, dangerous builtins, and dunder reflection
    assert audit_python_ast("import os\ndef f(x): return os.getcwd()") is not None
    assert audit_python_ast("def f(x):\n    return open('/etc/passwd').read()") is not None
    assert audit_python_ast("def f(x):\n    return ().__class__.__bases__[0].__subclasses__()") is not None

    ref_code = (
        "def max_subarray_sum(nums):\n"
        "    if not nums:\n"
        "        return 0\n"
        "    best = cur = nums[0]\n"
        "    for x in nums[1:]:\n"
        "        cur = max(x, cur + x)\n"
        "        best = max(best, cur)\n"
        "    return best\n"
        "assert max_subarray_sum([-2, 1, -3, 4, -1, 2, 1, -5, 4]) == 6\n"
        "assert max_subarray_sum([-3, -1, -2]) == -1\n"
    )

    # 2. Buggy student implementation (initializes best = 0 so all-negative array fails!)
    buggy_code = (
        "def max_subarray_sum(nums):\n"
        "    best = 0\n"
        "    cur = 0\n"
        "    for x in nums:\n"
        "        cur = max(0, cur + x)\n"
        "        best = max(best, cur)\n"
        "    return best\n"
    )
    fail_res = grade_deterministic(ref_code, buggy_code, question="用 Python 实现函数 max_subarray_sum(nums)")
    assert fail_res.tier == "code_unit_test"
    assert fail_res.correct is False
    assert fail_res.deterministic is True
    ce = fail_res.details["counterexample"]
    assert ce is not None
    assert "-1" in str(ce["expected"])
    assert "0" in str(ce["actual"])

    reference_with_constant = "limit = 5\ndef floor_value(n): return max(limit, n)\nassert floor_value(2) == limit"
    wrong_constant = "limit = 2\ndef floor_value(n): return max(limit, n)"
    grade = grade_python_code(reference_with_constant, wrong_constant, question="Implement a Python function")
    assert grade is not None and grade.correct is False

    # 3. Infinite loop killed within timeout
    inf_code = "def max_subarray_sum(nums):\n    while True:\n        pass\n"
    timeout_res = grade_python_code(ref_code, inf_code, question="implement function", timeout_sec=0.6)
    assert timeout_res is not None
    assert timeout_res.correct is False
    assert timeout_res.details.get("timeout") is True

    # 4. Correct student implementation -> deterministic verified mastery (`needs_confirmation=False`)
    good_code = (
        "```python\n"
        "def max_subarray_sum(nums):\n"
        "    if not nums:\n"
        "        return 0\n"
        "    cur = ans = nums[0]\n"
        "    for v in nums[1:]:\n"
        "        cur = v if cur < 0 else cur + v\n"
        "        if cur > ans:\n"
        "            ans = cur\n"
        "    return ans\n"
        "```"
    )
    ok_res = grade_deterministic(ref_code, good_code, question="用 Python 实现函数 max_subarray_sum(nums)")
    assert ok_res.tier == "code_unit_test"
    assert ok_res.correct is True
    assert ok_res.deterministic is True
    assert ok_res.needs_confirmation is False


@pytest.mark.asyncio
async def test_r67_p11_subjective_submission_integrates_code_sandbox_and_step_verdicts(
    tmp_path: Path, monkeypatch, trusted_code_test_runner,
):
    """Q4/F3b + Q7: `grade_subjective_submission` surfaces `code_counterexample`, `code_unit_test` grade_token, and `step_verdicts`."""
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    store = SQLiteSessionStore(db_path=tmp_path / "p11_subj.db")
    await store.ensure_notebook_session("imported_p11", "P11 Coding & Steps")
    await store.upsert_notebook_entries(
        "imported_p11",
        [
            {
                "question_id": "py_pal",
                "question": "编写 Python 函数 is_palindrome(s) 判断字符串是否回文。",
                "question_type": "fill_blank",
                "options": {},
                "correct_answer": "def is_palindrome(s):\n    return s == s[::-1]\nassert is_palindrome('abba') == True\nassert is_palindrome('abc') == False",
                "explanation": "切片反转比对",
                "knowledge_point_id": "kc_py_palindrome",
            },
            {
                "question_id": "math_eq",
                "question": "求解线性方程 2x + 5 = 17",
                "question_type": "fill_blank",
                "options": {},
                "correct_answer": "6",
                "explanation": "移项得 2x = 12，两边除以 2 得 x = 6。",
                "knowledge_point_id": "kc_linear_eq",
            },
        ],
    )
    pstore = PracticeStore(store.db_path)
    with sqlite3.connect(store.db_path) as conn:
        conn.row_factory = sqlite3.Row
        rows = [dict(r) for r in conn.execute("SELECT * FROM notebook_entries ORDER BY id ASC").fetchall()]
    code_entry, math_entry = rows[0], rows[1]

    # 1. Passing Python code issues a `code_unit_test` token that PracticeStore commits as independent mastery!
    pass_grade = await grade_subjective_submission(
        store.db_path,
        entry=code_entry,
        user_answer="def is_palindrome(s):\n    return s == ''.join(reversed(s))",
        language="zh",
    )
    assert pass_grade["passed"] is True
    assert pass_grade["grading_mode"] == "code_unit_test"
    cur_ver = pstore.state(int(code_entry["id"]))["version"]
    pstore.review(
        int(code_entry["id"]),
        "req_code_pass_1",
        cur_ver,
        "good",
        "def is_palindrome(s):\n    return s == ''.join(reversed(s))",
        grade_token=pass_grade["grade_token"],
    )
    ev = pstore.evidence(int(code_entry["id"]))
    assert ev["state"] == "independent"

    # 2. Multi-step math derivation with Step 2 slip -> deterministic `step_verdicts` without LLM!
    step_grade = await grade_subjective_submission(
        store.db_path,
        entry=math_entry,
        user_answer="2x + 5 = 17\n2x = 22\nx = 11",
        language="zh",
    )
    assert step_grade["passed"] is False
    assert step_grade["earliest_error_step"] == 2
    assert [s["status"] for s in step_grade["step_verdicts"]] == ["valid", "error", "unverified"]
    assert "6" not in step_grade["feedback_summary"]


@pytest.mark.asyncio
async def test_r67_p11_zero_hardcoded_2x_plus_5_and_humanities_checklist_pending_confirmation(
    tmp_path: Path, monkeypatch
):
    """Q8:
    - Non-math prompts (law, medicine, CS concepts, history) NEVER emit `2x + 5 = 17` or `3x + 4 = 19`.
    - Key-point checklist decomposes multi-clause answers into 2-4 items, blocks polarity inversions,
      and marks conceptual passes as `pending_confirmation` (`p_mastery < 0.85`).
    """
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))

    async def _no_llm(*_a, **_kw):
        return None

    monkeypatch.setattr("deeptutor.services.practice.encoding_ladder._call_llm_json_safe", _no_llm)
    store = SQLiteSessionStore(db_path=tmp_path / "p11_humanities.db")

    prompts = [
        (
            "刑法中正当防卫的成立要件有哪些？",
            "正当防卫必须针对正在进行的不法侵害；防卫行为必须针对不法侵害人本人实施，且明显不能超过必要限度造成重大损害。",
            "正当防卫要件",
        ),
        (
            "Explain ACID isolation vs atomicity in database transactions.",
            "Atomicity guarantees all-or-nothing execution via rollback logs. Isolation prevents concurrent transactions from observing uncommitted dirty writes.",
            "Database ACID",
        ),
        (
            "急性左心衰使用吗啡的药理机制与禁忌证是什么？",
            "吗啡通过扩张外周静脉减轻心脏前负荷并缓解焦虑；但伴随严重呼吸抑制或支气管哮喘患者严禁使用。",
            "急性左心衰用药",
        ),
    ]

    for u_p, a_p, label in prompts:
        ladder = await start_encoding_ladder(
            store.db_path,
            user_prompt=u_p,
            assistant_answer=a_p,
            kc_label=label,
            language="zh" if "要件" in label or "用药" in label else "en",
        )
        blob = f"{ladder['completion_prompt']} {ladder['independent_prompt']}"
        assert "2x + 5 = 17" not in blob
        assert "3x + 4 = 19" not in blob

    # Verify 2-4 item key-point checklist & polarity guard + pending_confirmation
    ref = "必须针对正在进行的不法侵害；防卫对象仅限不法侵害人本人；不能明显超过必要限度"
    pts = build_key_point_checklist(ref, zh=True)
    assert 2 <= len(pts) <= 4

    # Polarity inversion ("不是正在进行的不法侵害") fails!
    bad = grade_key_point_checklist(ref, "针对不是正在进行的不法侵害，防卫对象不限本人", zh=True)
    assert bad["passed"] is False

    good = grade_key_point_checklist(
        ref,
        "应当针对正在进行的不法侵害，且防卫对象仅限不法侵害人本人，同时不能明显超过必要限度。",
        zh=True,
    )
    assert good["passed"] is True
    assert good["grading_tier"] == "llm"
    assert good["pending_confirmation"] is True

    # Also verify completing a conceptual ladder with prose records `pending_confirmation` (`p_mastery < 0.85`)
    law_ladder = await start_encoding_ladder(
        store.db_path,
        user_prompt="善意取得的构成要件",
        assistant_answer="受让人受让该不动产或者动产时是「善意」的；以「合理的价格」转让并完成登记或交付。",
        kc_label="民法善意取得",
        language="zh",
    )
    with sqlite3.connect(store.db_path) as conn:
        conn.row_factory = sqlite3.Row
        lrow = dict(
            conn.execute(
                "SELECT * FROM practice_encoding_ladders WHERE ladder_id = ?",
                (law_ladder["ladder_id"],),
            ).fetchone()
        )
        # Force independent_expected to multi-clause prose so Step 2 exercises checklist prose grading
        conn.execute(
            "UPDATE practice_encoding_ladders SET independent_expected = ? WHERE ladder_id = ?",
            ("受让人受让时为善意；以合理价格转让；已完成法定登记或交付", law_ladder["ladder_id"]),
        )
        conn.commit()

    s1 = await submit_encoding_ladder_step(
        store,
        law_ladder["ladder_id"],
        step="completion",
        answer=lrow["completion_expected"],
        self_explanation="因为善意取得制度旨在保护交易安全，要求受让人在交易当时不知情且无重大过失。",
        language="zh",
    )
    assert s1["passed"] is True
    s2 = await submit_encoding_ladder_step(
        store,
        law_ladder["ladder_id"],
        step="independent",
        answer="受让人受让时处于善意状态，并且以合理价格转让，同时已完成法定登记或交付。",
        language="zh",
    )
    assert s2["passed"] is True
    assert s2["pending_confirmation"] is True
    kc_states = compute_kc_mastery_states(store.db_path)
    st = kc_states[law_ladder["kc_id"]]
    assert st["pending_confirmation"] is True
    assert st["p_mastery"] < 0.85
