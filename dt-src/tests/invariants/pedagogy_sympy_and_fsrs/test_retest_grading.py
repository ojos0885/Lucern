from __future__ import annotations

from pathlib import Path
import time

import pytest

from deeptutor.services.practice.closed_book import (
    _subjective_paraphrase_matches,
    register_hint_assisted_solve,
    submit_closed_book_retest,
)
from deeptutor.services.session import get_sqlite_session_store


@pytest.mark.parametrize(
    ("wrong_answer", "expected_answer"),
    [
        (
            "调焦环顺时针使焦面后移，逆时针使焦面前移。",
            "调焦环顺时针使焦面前移，逆时针使焦面后移。",
        ),
        ("阀门左转使水位下降，右转使水位上升。", "阀门左转使水位上升，右转使水位下降。"),
        ("磁针北极偏西，南极偏东。", "磁针北极偏东，南极偏西。"),
        (
            "turning clockwise moves focal plane backward, counterclockwise moves forward",
            "turning clockwise moves focal plane forward, counterclockwise moves backward",
        ),
    ],
)
def test_r18_01_rejects_causal_direction_swaps(wrong_answer: str, expected_answer: str):
    assert _subjective_paraphrase_matches(wrong_answer, expected_answer) is False


@pytest.mark.parametrize(
    ("valid_answer", "expected_answer"),
    [
        (
            "逆时针使焦面后移，调焦环顺时针使焦面前移。",
            "调焦环顺时针使焦面前移，逆时针使焦面后移。",
        ),
        ("右转使水位下降，阀门左转使水位上升。", "阀门左转使水位上升，右转使水位下降。"),
    ],
)
def test_r18_01_preserves_valid_reordered_clauses(valid_answer: str, expected_answer: str):
    assert _subjective_paraphrase_matches(valid_answer, expected_answer) is True


def test_r18_01_closed_book_retest_blocks_reversed_direction(tmp_path: Path):
    db = tmp_path / "r18_cb.sqlite3"
    reg = register_hint_assisted_solve(
        db,
        entry_id=101,
        kc_id="optics_focus",
        material_id="m1",
        question="调焦环顺时针和逆时针分别如何移动焦面？",
        expected_answer="调焦环顺时针使焦面前移，逆时针使焦面后移。",
        hints_used=1,
        retest_delay_hours=0.0,
    )
    res_bad = submit_closed_book_retest(
        db,
        retest_id=reg["retest_id"],
        user_answer="调焦环顺时针使焦面后移，逆时针使焦面前移。",
        hints_used=0,
        now_ts=time.time() + 10.0,
    )
    assert res_bad["is_correct"] is False
    assert res_bad["closed_book_passed"] is False
    assert res_bad["mastery_unlocked"] is False

    res_ok = submit_closed_book_retest(
        db,
        retest_id=reg["retest_id"],
        user_answer="逆时针使焦面后移，调焦环顺时针使焦面前移。",
        hints_used=0,
        now_ts=time.time() + 90000.0,
    )
    assert res_ok["is_correct"] is True
    assert res_ok["mastery_unlocked"] is True


def test_retest_subjective_grading():
    # Codex H01 exact counterexamples + OOD physics/law role swaps
    assert _subjective_paraphrase_matches("现金减少，存货增加", "现金增加，存货减少") is False
    assert (
        _subjective_paraphrase_matches(
            "借方不增加资产，贷方不增加负债", "借方增加资产，贷方增加负债"
        )
        is False
    )
    assert (
        _subjective_paraphrase_matches("债务人向债权人主张权利", "债权人向债务人主张权利") is False
    )
    assert _subjective_paraphrase_matches("压强增大导致温度升高", "温度升高导致压强增大") is False
    assert _subjective_paraphrase_matches("现金不增加，存货减少", "现金增加，存货减少") is False
    # R16-LOW-03 expanded STEM antonyms
    assert _subjective_paraphrase_matches("该几何级数绝对发散", "该几何级数绝对收敛") is False
    assert (
        _subjective_paraphrase_matches("该函数在区间内为上凹函数", "该函数在区间内为下凸函数")
        is False
    )
    # Valid paraphrases MUST STILL PASS
    assert (
        _subjective_paraphrase_matches(
            "期末存货应当按照成本与可变现净值较低者进行计量",
            "存货期末按成本与可变现净值孰低计量",
        )
        is True
    )
    assert (
        _subjective_paraphrase_matches(
            "现金增加，存货减少",
            "存货减少，现金增加",
        )
        is True
    )


def test_codex_m01_and_l01_closed_book_strict_due_and_contradictory_steps(tmp_path: Path):
    db = tmp_path / "cb.sqlite3"
    t0 = 1_700_000_000.0
    reg = register_hint_assisted_solve(
        db,
        entry_id=101,
        kc_id="algebra_linear",
        question="Solve x + 2 = 5",
        expected_answer="3",
        hints_used=1,
        retest_delay_hours=24.0,
        now_ts=t0,
    )
    rid = reg["retest_id"]
    due_at = float(reg["due_at"])

    # Codex L01: -0.5s before due_at MUST be blocked!
    early = submit_closed_book_retest(db, retest_id=rid, user_answer="3", now_ts=due_at - 0.5)
    assert early["early_submission_blocked"] is True
    assert early["mastery_unlocked"] is False

    # Codex M01: Final answer "3" is right, but derivation step #2 (`x = 7`) contradicts step #1 -> MUST NOT unlock!
    bad_steps = submit_closed_book_retest(
        db,
        retest_id=rid,
        user_answer="3",
        derivation_steps="x + 2 = 5\nx = 7\nx = 3",
        now_ts=due_at,
    )
    assert bad_steps["final_answer_correct"] is True
    assert bad_steps["derivation_verified"] is False
    assert bad_steps["earliest_error_step"] == 2
    assert bad_steps["closed_book_passed"] is False
    assert bad_steps["mastery_unlocked"] is False
    assert bool(bad_steps["misconception_code"]) is True

    # Valid derivation at exact rescheduled due_at unlocks cleanly
    good_steps = submit_closed_book_retest(
        db,
        retest_id=rid,
        user_answer="3",
        derivation_steps="x + 2 = 5\nx = 5 - 2\nx = 3",
        now_ts=due_at + 86400.0,
    )
    assert good_steps["final_answer_correct"] is True
    assert good_steps["derivation_verified"] is True
    assert good_steps["closed_book_passed"] is True
    assert good_steps["mastery_unlocked"] is True


@pytest.mark.parametrize(
    ("wrong_answer", "expected_answer"),
    [
        ("悬浮颗粒截留沉淀池", "沉淀池截留悬浮颗粒"),
        ("凸轮逆时针旋转，拨盘顺时针旋转", "凸轮顺时针旋转，拨盘逆时针旋转"),
        ("现金减少存货增加", "现金增加，存货减少"),
        ("价格上升时供给减少，需求增加", "价格上升时供给增加，需求减少"),
        ("栈先进先出，队列后进先出", "栈后进先出，队列先进先出"),
        ("阳极发生还原反应，阴极发生氧化反应", "阳极发生氧化反应，阴极发生还原反应"),
        ("子公司控制母公司", "母公司控制子公司"),
        ("底物催化酶", "酶催化底物"),
        ("bytecode compiles source code to compiler", "compiler compiles source code to bytecode"),
        # Unseen OOD domains (anti-saturation check)
        ("光子激发激光器泵浦源", "激光器泵浦源激发光子"),
        ("甲组向西迁移，乙组向东迁移", "甲组向东迁移，乙组向西迁移"),
    ],
)
def test_v20_subjective_grading_rejects_ood_role_and_clause_swaps(
    wrong_answer: str, expected_answer: str
):
    assert _subjective_paraphrase_matches(wrong_answer, expected_answer) is False


@pytest.mark.parametrize(
    ("valid_answer", "expected_answer"),
    [
        ("悬浮颗粒被沉淀池截留", "沉淀池截留悬浮颗粒"),
        ("队列先进先出，栈后进先出", "栈后进先出，队列先进先出"),
        ("存货减少现金增加", "现金增加，存货减少"),
        ("存货减少，现金增加", "现金增加，存货减少"),
        ("期末存货应当按照成本与可变现净值较低者进行计量", "存货期末按成本与可变现净值孰低计量"),
    ],
)
def test_v20_subjective_grading_preserves_valid_paraphrases_and_passive_voice(
    valid_answer: str, expected_answer: str
):
    assert _subjective_paraphrase_matches(valid_answer, expected_answer) is True


def _reset_path_service_for_tmp(monkeypatch: pytest.MonkeyPatch, tmp_dir: Path) -> None:
    data_root = tmp_dir / "data"
    data_root.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(data_root))
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_dir))
    from deeptutor.multi_user import paths as mu_paths
    from deeptutor.services import session as sess_mod
    from deeptutor.services.path_service import PathService

    monkeypatch.setattr(mu_paths, "PROJECT_ROOT", tmp_dir, raising=False)
    monkeypatch.setattr(mu_paths, "ADMIN_WORKSPACE_ROOT", data_root, raising=False)
    monkeypatch.setattr(mu_paths, "USERS_ROOT", data_root / "users", raising=False)
    monkeypatch.setattr(mu_paths, "SYSTEM_ROOT", data_root / "system", raising=False)
    monkeypatch.setattr(mu_paths, "_path_services", {}, raising=False)
    monkeypatch.setattr(
        PathService, "_instance", PathService(workspace_root=data_root), raising=False
    )
    monkeypatch.setattr(sess_mod, "_sqlite_store", None, raising=False)


def test_r14_med01_closed_book_adversarial_negation_parity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R14-MED-01: Compound nouns ('无形资产'), '没有/没法', and English contractions ('doesn't') MUST block opposite polarity."""
    _reset_path_service_for_tmp(monkeypatch, tmp_path)
    db_path = Path(get_sqlite_session_store().db_path)
    now = 1_710_000_000.0

    # 1. CPA compound noun containing '无' + clause negation '不需要'
    g1 = register_hint_assisted_solve(
        db_path,
        entry_id=0,  # Standalone question with no notebook row.
        kc_id="kc_intangible",
        question="使用寿命有限的无形资产如何进行会计处理？",
        expected_answer="使用寿命有限的无形资产应当在使用寿命内系统合理摊销",
        hints_used=1,
        now_ts=now,
    )
    r_bad1 = submit_closed_book_retest(
        db_path,
        retest_id=g1["retest_id"],
        user_answer="使用寿命有限的无形资产不需要在使用寿命内系统合理摊销",
        hints_used=0,
        now_ts=g1["due_at"] + 60,
    )
    assert r_bad1["closed_book_passed"] is False
    assert r_bad1["mastery_unlocked"] is False

    # 2. Chinese '没有' negation
    g2 = register_hint_assisted_solve(
        db_path,
        entry_id=0,  # Standalone question with no notebook row.
        kc_id="kc_meiyou",
        question="什么是债务履行导致的债的消灭？",
        expected_answer="债务人按照约定履行全部义务使债权目的实现",
        hints_used=1,
        now_ts=now,
    )
    r_bad2 = submit_closed_book_retest(
        db_path,
        retest_id=g2["retest_id"],
        user_answer="债务人没有按照约定履行全部义务使债权目的实现",
        hints_used=0,
        now_ts=g2["due_at"] + 60,
    )
    assert r_bad2["closed_book_passed"] is False
    assert r_bad2["mastery_unlocked"] is False

    # 3. English contraction "doesn't" negation
    g3 = register_hint_assisted_solve(
        db_path,
        entry_id=0,  # Standalone question with no notebook row.
        kc_id="kc_en_contraction",
        question="What does uniform convergence require?",
        expected_answer="Uniform convergence requires bounded supremum error across the domain",
        hints_used=1,
        now_ts=now,
    )
    r_bad3 = submit_closed_book_retest(
        db_path,
        retest_id=g3["retest_id"],
        user_answer="Uniform convergence doesn't require bounded supremum error across the domain",
        hints_used=0,
        now_ts=g3["due_at"] + 60,
    )
    assert r_bad3["closed_book_passed"] is False
    assert r_bad3["mastery_unlocked"] is False

    # 4. Authentic CPA paraphrase with compound noun MUST STILL PASS
    g4 = register_hint_assisted_solve(
        db_path,
        entry_id=0,  # Standalone question with no notebook row.
        kc_id="kc_intangible_ok",
        question="使用寿命有限的无形资产如何处理？",
        expected_answer="使用寿命有限的无形资产应当在使用寿命内系统合理摊销",
        hints_used=1,
        now_ts=now,
    )
    r_ok = submit_closed_book_retest(
        db_path,
        retest_id=g4["retest_id"],
        user_answer="有限寿命的无形资产应在使用寿命内按系统合理方法摊销",
        hints_used=0,
        now_ts=g4["due_at"] + 60,
    )
    assert r_ok["closed_book_passed"] is True
    assert r_ok["mastery_unlocked"] is True
