"""Round 68 P0.1 (F1 · Q1+Q2): Unified KC Write Gate, Two-Tier Backfill & 1-Click Re-Tag tests."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

from deeptutor.services.practice.closed_loop_engine import get_closed_loop_stats
from deeptutor.services.practice.learner_model import (
    backfill_missing_kcs,
    compute_kc_mastery_states,
    list_canonical_kcs,
    refine_kcs_with_llm,
    resolve_canonical_kc_id,
    retag_entry_kc,
)
from deeptutor.services.practice.storage import PracticeStore
from deeptutor.services.session.sqlite_store import SQLiteSessionStore


def _make_gongkao_questions() -> list[dict]:
    """Representative flat JSON import mirroring the real user DB (empty section_title, empty tags)."""
    return [
        {
            "question_id": "gk_def_1",
            "question": "生态补偿是指通过对损害资源环境的行为进行收费或对保护行为进行补偿。根据上述定义，下列属于生态补偿的是：",
            "question_type": "single_choice",
            "options": {"A": "上游水库获得下游财政转移支付", "B": "商场促销"},
            "correct_answer": "A",
            "explanation": "定义判断要件匹配。",
            "difficulty": "medium",
            "user_answer": "",
            "tags": [],
        },
        {
            "question_id": "gk_logic_1",
            "question": "某研究认为喝咖啡可降低心血管病风险。以下哪项如果为真，最能削弱上述结论？",
            "question_type": "single_choice",
            "options": {"A": "样本量较小且未控制运动习惯", "B": "咖啡豆价格上涨"},
            "correct_answer": "A",
            "explanation": "另有他因削弱。",
            "difficulty": "medium",
            "user_answer": "",
            "tags": [],
        },
        {
            "question_id": "gk_analogy_1",
            "question": "医生：医院 相当于（ ）",
            "question_type": "single_choice",
            "options": {"A": "教师：学校", "B": "桌椅：教室"},
            "correct_answer": "A",
            "explanation": "职业与工作场所对应。",
            "difficulty": "easy",
            "user_answer": "",
            "tags": [],
        },
        {
            "question_id": "gk_verbal_1",
            "question": "这段文字意在说明数字化转型必须以真实业务场景为牵引，填入画横线处最恰当的一项是：",
            "question_type": "single_choice",
            "options": {"A": "循序渐进", "B": "空中楼阁"},
            "correct_answer": "A",
            "explanation": "主旨与成语辨析。",
            "difficulty": "medium",
            "user_answer": "",
            "tags": [],
        },
        {
            "question_id": "gk_data_1",
            "question": "2025年某省出口额同比增长12.5%，环比增长3.2%，占全国比重提升1.4个百分点，则基期量为：",
            "question_type": "single_choice",
            "options": {"A": "100", "B": "112.5"},
            "correct_answer": "A",
            "explanation": "同比增长率计算。",
            "difficulty": "medium",
            "user_answer": "",
            "tags": [],
        },
        {
            "question_id": "gk_law_1",
            "question": "根据民法典关于善意取得与正当防卫的规定，下列说法正确的是：",
            "question_type": "single_choice",
            "options": {"A": "受让人须支付合理价格", "B": "盗赃物可直接善意取得"},
            "correct_answer": "A",
            "explanation": "民法典第311条。",
            "difficulty": "medium",
            "user_answer": "",
            "tags": [],
        },
        {
            "question_id": "gk_econ_1",
            "question": "央行提高存款准备金率属于紧缩性货币政策，对通货膨胀与GDP的短期影响是：",
            "question_type": "single_choice",
            "options": {"A": "抑制通胀", "B": "刺激消费"},
            "correct_answer": "A",
            "explanation": "宏观货币政策传导。",
            "difficulty": "medium",
            "user_answer": "",
            "tags": [],
        },
    ]


@pytest.mark.asyncio
async def test_commit_import_assigns_distinct_rule_kcs_immediately(tmp_path: Path):
    """Flat JSON imports with empty section_title/tags must get 100% real KC coverage immediately."""
    db_path = tmp_path / "chat_history.db"
    SQLiteSessionStore(db_path)
    pstore = PracticeStore(db_path)

    qs = _make_gongkao_questions()
    token = pstore.stage_import("GongkaoNaoku.json", "mistakes", qs)
    res = pstore.commit_import(token, include_entry_ids=True)
    assert res["created"] == len(qs)

    reg = list_canonical_kcs(db_path)
    assert reg["coverage"]["total_entries"] == len(qs)
    assert reg["coverage"]["untagged_entries"] == 0
    assert reg["coverage"]["coverage_pct"] == 100.0
    labels = {k["label"] for k in reg["kcs"]}
    assert "定义判断" in labels
    assert "逻辑判断与削弱加强" in labels
    assert "类比推理" in labels
    assert "主旨概括与意图判断" in labels
    assert "增长率与基期现期计算" in labels
    assert "刑法正当防卫与犯罪构成" in labels
    assert "宏观经济与货币财政政策" in labels

    # Imported KCs immediately populate BKT mastery states & ROI visibility
    states = compute_kc_mastery_states(db_path)
    assert len(states) >= 7


def test_legacy_untagged_entries_backfill_and_preserve_structured_ids(tmp_path: Path):
    """Legacy empty-KC rows backfill cleanly while structured ASCII IDs like kp-1 are preserved."""
    db_path = tmp_path / "legacy.db"
    store = SQLiteSessionStore(db_path)

    # Simulate legacy flat imported rows written BEFORE Round 68 (knowledge_point_id = '')
    with closing(sqlite3.connect(db_path)) as conn, conn:
        for idx, q in enumerate(_make_gongkao_questions()):
            conn.execute(
                """INSERT INTO notebook_entries(
                    session_id, origin_type, origin_ref, turn_id, question_id,
                    question, question_type, options_json, correct_answer, explanation,
                    difficulty, user_answer, source, result, assessment_type,
                    material_title, knowledge_point_id, created_at, updated_at
                ) VALUES (NULL, 'external_import', 'practice-import', '', ?, ?, 'single_choice', '{}', 'A', ?, 'medium', '', 'import', 'ungraded', 'quiz', 'kaogong-shuati.json', '', ?, ?)""",
                (f"legacy_{idx}", q["question"], q["explanation"], 1000.0 + idx, 1000.0 + idx),
            )

    bf = backfill_missing_kcs(db_path)
    assert bf["updated"] == 7
    assert bf["coverage_pct"] == 100.0
    assert bf["distinct_kcs"] == 7

    # Structured IDs passed to upsert_notebook_entries must remain intact
    with closing(sqlite3.connect(db_path)) as conn, conn:
        conn.execute("INSERT INTO sessions(id, title, created_at, updated_at) VALUES ('s1', 'T', 1, 1)")
    store._upsert_notebook_entries_sync(
        "s1",
        [
            {
                "question_id": "q_struct",
                "question": "Structured KP check",
                "correct_answer": "42",
                "mastery_path_id": "path-1",
                "knowledge_point_id": "kp-1",
            }
        ],
    )
    with closing(sqlite3.connect(db_path)) as conn:
        row = conn.execute(
            "SELECT knowledge_point_id FROM notebook_entries WHERE question_id='q_struct'"
        ).fetchone()
        link = conn.execute(
            "SELECT kc_id FROM kc_objective_links WHERE path_id=? AND objective_id=?",
            ("path-1", "kp-1"),
        ).fetchone()
    assert row[0].startswith("kc_") and link[0] == row[0]


def test_conservative_synonym_auto_merge_and_contrast_pair_guard(tmp_path: Path):
    """High-overlap synonyms auto-merge into one KC; contrasting concept pairs NEVER merge."""
    db_path = tmp_path / "merge.db"
    SQLiteSessionStore(db_path)

    kc1, lbl1 = resolve_canonical_kc_id(db_path, raw_tag="换元积分上下限变换")
    kc2, lbl2 = resolve_canonical_kc_id(db_path, raw_tag="换元积分上下限变换法")
    assert kc1 == kc2, f"Expected synonym merge, got {kc1} ({lbl1}) vs {kc2} ({lbl2})"

    kc_mutex, _ = resolve_canonical_kc_id(db_path, raw_tag="互斥事件概率计算")
    kc_indep, _ = resolve_canonical_kc_id(db_path, raw_tag="独立事件概率计算")
    assert kc_mutex != kc_indep, "Contrasting concepts 互斥 vs 独立 must NEVER auto-merge!"

    kc_cond, _ = resolve_canonical_kc_id(db_path, raw_tag="条件概率公式应用")
    kc_total, _ = resolve_canonical_kc_id(db_path, raw_tag="全概率公式应用")
    assert kc_cond != kc_total, "Contrasting concepts 条件概率 vs 全概率 must NEVER auto-merge!"


def test_user_retag_records_alias_and_governs_future_imports(tmp_path: Path):
    """1-click user retag updates sibling entries & persists kc_aliases so future imports obey it."""
    db_path = tmp_path / "retag.db"
    store = SQLiteSessionStore(db_path)
    with closing(sqlite3.connect(db_path)) as conn, conn:
        conn.execute("INSERT INTO sessions(id, title, created_at, updated_at) VALUES ('s1', 'T', 1, 1)")

    store._upsert_notebook_entries_sync(
        "s1",
        [
            {
                "question_id": "q1",
                "question": "计算积分题 1",
                "correct_answer": "1",
                "knowledge_point_id": "凑微分临时标签",
            },
            {
                "question_id": "q2",
                "question": "计算积分题 2",
                "correct_answer": "2",
                "knowledge_point_id": "凑微分临时标签",
            },
        ],
    )
    with closing(sqlite3.connect(db_path)) as conn:
        e1 = conn.execute("SELECT id FROM notebook_entries WHERE question_id='q1'").fetchone()[0]

    res = retag_entry_kc(db_path, entry_id=e1, kc_label="第一类换元积分法", merge_old_alias=True)
    assert res["kc_label"] == "第一类换元积分法"
    assert res["alias_recorded"] is True
    assert res["merged_siblings"] >= 1

    # Future write carrying the old label automatically maps to the user's canonical KC!
    kc_future, lbl_future = resolve_canonical_kc_id(db_path, raw_tag="凑微分临时标签")
    assert kc_future == res["kc_id"]
    assert lbl_future == "第一类换元积分法"


@pytest.mark.asyncio
async def test_tier2_llm_kc_refinement_updates_rule_entries(tmp_path: Path):
    """Background Tier-2 LLM clustering refines coarse rule tags into fine-grained KCs."""
    db_path = tmp_path / "llm_refine.db"
    SQLiteSessionStore(db_path)
    pstore = PracticeStore(db_path)
    token = pstore.stage_import("GongkaoNaoku.json", "bank", _make_gongkao_questions()[:2])
    commit = pstore.commit_import(token, include_entry_ids=True)
    eid1, eid2 = commit["entry_ids"]

    fake_llm = {
        "assignments": [
            {"entry_id": eid1, "kc_label": "生态补偿定义辨析"},
            {"entry_id": eid2, "kc_label": "另有他因削弱论证"},
        ]
    }
    with patch(
        "deeptutor.services.practice.closed_loop_engine._call_llm_json",
        new=AsyncMock(return_value=fake_llm),
    ):
        out = await refine_kcs_with_llm(db_path, batch_size=10, language="zh")

    assert out["refined"] == 2
    reg = list_canonical_kcs(db_path)
    labels = {k["label"] for k in reg["kcs"]}
    assert "生态补偿定义辨析" in labels
    assert "另有他因削弱论证" in labels


def test_import_rolls_back_prior_questions_when_later_question_cannot_be_saved(tmp_path: Path):
    db_path = tmp_path / "rollback.db"
    SQLiteSessionStore(db_path)
    store = PracticeStore(db_path)
    questions = _make_gongkao_questions()[:2]
    token = store.stage_import("bank.json", "bank", questions)
    with store.connect() as conn:
        conn.execute("""
            CREATE TRIGGER reject_second_question BEFORE INSERT ON notebook_entries
            WHEN NEW.question_id = 'gk_logic_1'
            BEGIN SELECT RAISE(ABORT, 'unavailable'); END
        """)

    with pytest.raises(sqlite3.IntegrityError):
        store.commit_import(token)

    assert store.overview("UTC")["total"] == 0
    with store.connect() as conn:
        conn.execute("DROP TRIGGER reject_second_question")
    assert store.commit_import(token)["created"] == len(questions)


def test_retag_twice_keeps_original_alias_pointing_to_the_current_label(tmp_path: Path):
    db_path = tmp_path / "aliases.db"
    SQLiteSessionStore(db_path)
    store = PracticeStore(db_path)
    token = store.stage_import("bank.json", "bank", _make_gongkao_questions()[:1])
    entry_id = store.commit_import(token, include_entry_ids=True)["entry_ids"][0]

    retag_entry_kc(db_path, entry_id=entry_id, kc_label="生态概念分析", merge_old_alias=True)
    current = retag_entry_kc(
        db_path, entry_id=entry_id, kc_label="生态补偿边界", merge_old_alias=True
    )

    for alias in ("定义判断", "生态概念分析"):
        assert resolve_canonical_kc_id(db_path, raw_tag=alias) == (current["kc_id"], current["kc_label"])


@pytest.mark.asyncio
async def test_kc_refinement_does_not_overwrite_a_correction_made_while_waiting(tmp_path: Path):
    db_path = tmp_path / "refine-race.db"
    store = SQLiteSessionStore(db_path)
    practice = PracticeStore(db_path)
    token = practice.stage_import("bank.json", "bank", _make_gongkao_questions()[:1])
    entry_id = practice.commit_import(token, include_entry_ids=True)["entry_ids"][0]

    async def refine_after_correction(*args, **kwargs):
        retag_entry_kc(db_path, entry_id=entry_id, kc_label="生态补偿适用范围", merge_old_alias=False)
        return {"assignments": [{"entry_id": entry_id, "kc_label": "组织职能辨析"}]}

    with patch("deeptutor.services.practice.closed_loop_engine._call_llm_json", new=refine_after_correction):
        result = await refine_kcs_with_llm(db_path)

    assert result["refined"] == 0
    current_id, _ = resolve_canonical_kc_id(db_path, raw_tag="生态补偿适用范围")
    assert (await store.get_notebook_entry(entry_id))["knowledge_point_id"] == current_id


def test_closed_loop_stats_does_not_retag_legacy_questions(tmp_path: Path):
    db_path = tmp_path / "legacy-stats.db"
    SQLiteSessionStore(db_path)
    store = PracticeStore(db_path)
    token = store.stage_import("bank.json", "bank", _make_gongkao_questions()[:1])
    entry_id = store.commit_import(token, include_entry_ids=True)["entry_ids"][0]
    with store.connect() as conn:
        conn.execute("UPDATE notebook_entries SET knowledge_point_id = '' WHERE id = ?", (entry_id,))

    get_closed_loop_stats(db_path)

    with store.connect() as conn:
        current = conn.execute("SELECT knowledge_point_id FROM notebook_entries WHERE id = ?", (entry_id,)).fetchone()
    assert current[0] == ""
    assert backfill_missing_kcs(db_path)["updated"] == 1


@pytest.mark.asyncio
async def test_retagged_label_survives_later_notebook_save_without_a_tag(tmp_path: Path):
    db_path = tmp_path / "notebook-save.db"
    store = SQLiteSessionStore(db_path)
    await store.create_session(session_id="s1")
    item = {"question_id": "q1", "question": "计算定积分", "correct_answer": "1"}
    await store.upsert_notebook_entries("s1", [item])
    entry_id = (await store.find_notebook_entry("s1", "q1"))["id"]
    corrected = retag_entry_kc(db_path, entry_id=entry_id, kc_label="分部积分边界", merge_old_alias=False)

    await store.upsert_notebook_entries("s1", [{**item, "user_answer": "1", "is_correct": True}])

    current = await store.get_notebook_entry(entry_id)
    assert current["knowledge_point_id"] == corrected["kc_id"]
    assert current["is_correct"] is True


def test_future_import_of_a_single_word_tag_honors_user_alias(tmp_path: Path):
    db_path = tmp_path / "single-word-alias.db"
    SQLiteSessionStore(db_path)
    store = PracticeStore(db_path)
    question = {**_make_gongkao_questions()[0], "knowledge_point_id": "Definitions"}
    token = store.stage_import("bank.json", "bank", [question])
    entry_id = store.commit_import(token, include_entry_ids=True)["entry_ids"][0]
    corrected = retag_entry_kc(
        db_path,
        entry_id=entry_id,
        kc_label="Identifying essential definitions",
        merge_old_alias=True,
    )

    new_question = {**question, "question_id": "new_definition"}
    token = store.stage_import("new-bank.json", "bank", [new_question])
    new_id = store.commit_import(token, include_entry_ids=True)["entry_ids"][0]
    with store.connect() as conn:
        current = conn.execute("SELECT knowledge_point_id FROM notebook_entries WHERE id = ?", (new_id,)).fetchone()
    assert current[0] == corrected["kc_id"]
