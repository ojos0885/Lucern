"""Round 67 P0.3: Single Daily Spine & PDF-to-Curriculum Continuity tests (Q5 & Q6)."""

from __future__ import annotations

import pytest
from pathlib import Path

from deeptutor.reading.store import ReadingStore
from deeptutor.services.practice import closed_loop_engine as cle
from deeptutor.services.practice.daily_session import (
    find_next_phase2_lesson,
    prepare_daily_learning_session,
)
from deeptutor.services.practice.encoding_ladder import (
    complete_reading_unit_checkpoint,
    generate_cold_start_diagnostic,
    skip_cold_start_diagnostic,
    submit_cold_start_diagnostic,
)
from deeptutor.services.session.sqlite_store import SQLiteSessionStore


@pytest.mark.asyncio
async def test_pdf_cold_start_links_curriculum_spine_and_feeds_phase2_and_unit_checkpoint(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Q5 & Q6:
    1) Completing or skipping Cold-Start Diagnostic on a multi-section Reading material
       automatically creates a linked `LearningProgress` spine (`mat_<material_id>`).
    2) `prepare_daily_learning_session` and `find_next_phase2_lesson` immediately return
       Section 1 of that PDF as `phase2_new_lesson`, and `get_closed_loop_stats` routes
       to `/learning/practice?autostart=daily` when due items exist!
    3) Passing the inline `complete_reading_unit_checkpoint` on Section 1 advances
       Section 1 on the linked Mastery Spine so `find_next_phase2_lesson` advances to Section 2!
    """
    from deeptutor.learning import storage as learning_storage
    from deeptutor.reading import store as reading_store_mod

    path_store = learning_storage.LearningStore(root=tmp_path / "mastery")
    monkeypatch.setattr(learning_storage, "LearningStore", lambda: path_store)
    rstore = ReadingStore(root=tmp_path / "reading")
    monkeypatch.setattr(reading_store_mod, "ReadingStore", lambda: rstore)

    async def _no_llm(*_a, **_kw):
        return None

    monkeypatch.setattr(
        "deeptutor.services.practice.encoding_ladder._call_llm_json_safe",
        _no_llm,
    )
    monkeypatch.setattr(cle, "_call_llm_json", _no_llm)

    mat_id = "b2c3d4e5f6a12345"
    rstore.ingest_units(
        mat_id,
        filename="linear_algebra.md",
        units=[
            "## 第一章 矩阵乘法与线性变换\n矩阵乘积 $AB$ 对应线性变换的复合，一般不满足交换律 $AB \\neq BA$。",
            "## 第二章 行列式与可逆判据\n方阵 $A$ 可逆当且仅当行列式满足 $\\det(A) \\neq 0$。",
            "## 第三章 特征值与特征向量\n非零向量 $v$ 满足 $Av = \\lambda v$ 时，$\\lambda$ 称为矩阵 $A$ 的特征值。",
        ],
        unit="section",
        title="线性代数精讲讲义",
        mime="text/markdown",
        content_format="web_markdown",
    )

    store = SQLiteSessionStore(db_path=tmp_path / "p03_spine.db")
    gen = await generate_cold_start_diagnostic(store.db_path, material_id=mat_id, language="zh")
    assert len(gen["questions"]) == 3

    # Submit diagnostic with 1 miss so we ALSO have due Phase-1 review cards!
    sub = await submit_cold_start_diagnostic(
        store,
        material_id=mat_id,
        answers={},
        language="zh",
    )
    assert sub["linked_path_id"] == f"mat_{mat_id}"

    # Phase-2 lesson immediately points to Chapter 1 of the linked PDF spine!
    p2_before = find_next_phase2_lesson()
    assert p2_before is not None
    assert p2_before["path_id"] == f"mat_{mat_id}"
    assert "第一章" in p2_before["kp_name"] or "矩阵乘法" in p2_before["kp_name"]

    # Cockpit stats route directly into `/learning/practice?autostart=daily`
    stats = cle.get_closed_loop_stats(store.db_path)
    assert stats["due_mistakes_count"] >= 1
    assert stats["recommended_href"] == "/learning/practice?autostart=daily"

    # Daily session honors `limit=2` AND carries Phase-2 continuation into the PDF spine
    daily = await prepare_daily_learning_session(store, timezone="UTC", limit=2, language="zh")
    assert len(daily["questions"]) == 2
    assert daily["phase2_new_lesson"] is not None
    assert daily["phase2_new_lesson"]["path_id"] == f"mat_{mat_id}"

    # Only an independently passed check for this unit may advance the spine.
    with pytest.raises(LookupError):
        complete_reading_unit_checkpoint(store.db_path, material_id=mat_id, locator=1, language="zh")
    brief = await cle.generate_reading_active_brief(store.db_path, material_id=mat_id, locator=1)
    gate = brief["gate_question"]
    with pytest.raises(LookupError):
        complete_reading_unit_checkpoint(store.db_path, material_id=mat_id, locator=1, check_id=gate["check_id"])
    committed = await cle.commit_turn_micro_check(
        store, check_id=gate["check_id"], user_answer=gate["expected_answer"] or gate["correct_answer"],
    )
    assert committed["is_correct"] is True and not committed["pending_confirmation"]
    with pytest.raises(LookupError):
        complete_reading_unit_checkpoint(store.db_path, material_id=mat_id, locator=2, check_id=gate["check_id"])
    with monkeypatch.context() as limited:
        limited.setattr(
            "deeptutor.multi_user.learning_access.current_learning_policy",
            lambda: {"allowed_surfaces": ["reading"], "reading": {"material_ids": []}},
        )
        with pytest.raises(PermissionError):
            complete_reading_unit_checkpoint(store.db_path, material_id=mat_id, locator=1, check_id=gate["check_id"])
    assert find_next_phase2_lesson() == p2_before
    cp = complete_reading_unit_checkpoint(
        store.db_path, material_id=mat_id, locator=1, check_id=gate["check_id"], language="zh",
    )
    assert cp["path_id"] == f"mat_{mat_id}"
    assert cp["mastered"] is True
    assert "第二章" in cp["next_kp_name"] or "行列式" in cp["next_kp_name"]

    p2_after = find_next_phase2_lesson()
    assert p2_after is not None
    assert p2_after["kp_id"] == cp["next_kp_id"]
    saved_progress = path_store.load(cp["path_id"])
    assert saved_progress is not None
    assert complete_reading_unit_checkpoint(
        store.db_path, material_id=mat_id, locator=1, check_id=gate["check_id"],
    ) == cp
    assert path_store.load(cp["path_id"]).version == saved_progress.version

    # Verify skipping diagnostic on a second multi-section material ALSO links a spine!
    mat2 = "c3d4e5f6a1b23456"
    rstore.ingest_units(
        mat2,
        filename="prob_notes.md",
        units=[
            "## 第一讲 条件概率\n条件概率定义为 $P(A|B) = P(AB)/P(B)$，要求 $P(B) > 0$。",
            "## 第二讲 全概率与贝叶斯公式\n贝叶斯公式利用先验概率与似然度求后验概率分布。",
        ],
        unit="section",
        title="概率论速通讲义",
        mime="text/markdown",
        content_format="web_markdown",
    )
    skipped = skip_cold_start_diagnostic(store.db_path, material_id=mat2, language="zh")
    assert skipped["status"] == "skipped"
    assert skipped["linked_path_id"] == f"mat_{mat2}"
