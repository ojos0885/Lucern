from __future__ import annotations

from pathlib import Path

import pytest

from deeptutor.reading import ReadingCatalogStore, ReadingStore
from deeptutor.services.practice.daily_session import prepare_daily_learning_session
from deeptutor.services.practice.sample_packs import install_sample_pack
from deeptutor.services.practice.step_verifier import diagnose_ink_lasso_handwriting
from deeptutor.services.practice.storage import PracticeStore
from deeptutor.services.session.sqlite_store import SQLiteSessionStore


def test_offline_sympy_solver_handles_higher_order_derivatives_partials_and_dets() -> None:
    from deeptutor.services.practice.math_verifier import check_symbolic_equivalence
    from deeptutor.services.practice.tutor_guard import _offline_sympy_reference_solution

    # Q026: x^3 * e^{2x} first & second derivative
    q026 = _offline_sympy_reference_solution(
        "求函数 $f(x) = x^3 e^{2x}$ 的一阶和二阶导数", language="zh"
    )
    assert q026["verified"] is True
    assert "f'(x)" in q026["final_answer"] and "f''(x)" in q026["final_answer"]

    # Pure 2nd derivative operator form
    d2 = _offline_sympy_reference_solution(r"\frac{d^2}{dx^2} (x^3 * exp(2*x))", language="en")
    assert d2["verified"] is True
    eq_ok, _ = check_symbolic_equivalence(d2["final_answer"], "(4*x**3 + 12*x**2 + 6*x)*exp(2*x)")
    assert eq_ok is True

    # Partial derivative
    pd = _offline_sympy_reference_solution(
        "求 $f(x, y) = x^2 y + 3 y^3$ 对 x 的偏导数", language="zh"
    )
    assert pd["verified"] is True
    eq_pd, _ = check_symbolic_equivalence(pd["final_answer"], "2*x*y")
    assert eq_pd is True

    # Matrix determinant
    det = _offline_sympy_reference_solution("计算矩阵 [[3, 1], [2, 5]] 的行列式", language="zh")
    assert det["verified"] is True
    assert det["final_answer"] == "13"


def test_handwriting_feedback(tmp_path: Path):
    db = tmp_path / "syn.sqlite3"
    bad = diagnose_ink_lasso_handwriting(
        "6+4=13\n13=10",
        expected_answer="10",
        question="求 6+4",
        db_path=db,
        stage_to_inbox=True,
        language="zh",
    )
    assert bad["all_valid"] is False
    assert bad["earliest_error_step"] == 1
    assert bad["first_error_step"] == 1
    assert "未检测到代数断裂" not in bad["zero_spoiler_hint"]
    assert bad["staged_draft_id"]

    ok = diagnose_ink_lasso_handwriting(
        "6+4=10", expected_answer="10", question="求 6+4", language="zh"
    )
    assert ok["all_valid"] is True
    assert ok["first_error_step"] is None


@pytest.mark.asyncio
async def test_r18_03_sample_pack_unattempted_and_immediately_playable(tmp_path: Path):
    db_path = tmp_path / "sample.db"
    reading_root = tmp_path / "reading"
    catalog = ReadingCatalogStore(reading_root)
    reading_store = ReadingStore(reading_root)

    res = await install_sample_pack(
        "stem_math",
        db_path=db_path,
        reading_store=reading_store,
        catalog=catalog,
        language="zh",
    )
    assert res["question_count"] == 3

    ps = PracticeStore(db_path)
    ov = ps.overview("UTC")
    assert ov["total"] == 3
    assert ov["mistakes"] == 0
    assert ov["new_available"] == 3

    q_ids = ps.queue("UTC", limit=10)
    assert len(q_ids) == 3

    session_store = SQLiteSessionStore(db_path)
    prepared = await prepare_daily_learning_session(
        session_store, timezone="UTC", limit=10, language="zh"
    )
    assert len(prepared["questions"]) == 3
    assert prepared["counts"]["new_bank"] == 3
