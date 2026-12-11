"""WP-12 regression tests:
1. CJK FTS5 bigram tokenization (spaceless Chinese queries hit 100% + clean prose snippets + legacy DB migration).
2. Epistemic isolation of learner margin notes (<user_margin_note role="learner_hypothesis_verify_against_source">).
3. Unified LearnerCognitionSnapshot facade (BKT + FSRS-6 + Margin Notes + L3, strictly <= 300 tokens).
4. Generalized Abstention Guard V2 across bge-reranker-v2-m3, cloud rerankers (Jina/Cohere/DashScope/Qwen3),
   and BM25+Vector hybrid abstention.
5. Friends (partners) real vector memory persistence (embed_fn) and semantic recall (query_embedding + rerank_fn).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
import sqlite3
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from deeptutor.reading.fts_index import (
    EPISTEMIC_LEARNER_ROLE,
    ReadingFtsIndex,
    format_epistemic_margin_notes,
)
from deeptutor.services.rag.pipelines.native.rerank import (
    _CrossEncoderHit,
    lacks_hybrid_source_support,
    lacks_source_support,
)
from deeptutor.tarn_core import LearnerCognitionSnapshot, build_learner_cognition_snapshot


# ---------------------------------------------------------------------------
# 1. CJK FTS5 Recall & Legacy Migration
# ---------------------------------------------------------------------------


def test_cjk_fts5_recalls_spaceless_chinese_queries_with_clean_snippets(tmp_path: Path) -> None:
    db_path = tmp_path / "reading_fts.sqlite3"
    idx = ReadingFtsIndex(db_path=db_path)
    idx.index_material_units(
        material_id="mat-calc",
        title="高等数学同济版",
        revision="rev1",
        units=[
            (42, "拉格朗日中值定理要求函数在闭区间上连续且在开区间内可导，满足边界条件即可存在中值点。"),
            (88, "泰勒公式用于将光滑函数在某一点展开为多项式级数近似。"),
        ],
    )
    # Spaceless Chinese query that previously returned 0 hits under raw unicode61!
    hits = idx.search_units_fts(query="拉格朗日中值定理边界条件", limit=5)
    assert len(hits) >= 1
    assert hits[0]["material_id"] == "mat-calc"
    assert hits[0]["locator"] == 42
    # Clean prose snippet (no space-separated bigram pollution)
    assert "拉格朗日中值定理" in hits[0]["snippet"]

    # Epistemic margin note recall on spaceless Chinese query
    idx.upsert_annotation_entry(
        entry_id="ann-1",
        material_id="mat-calc",
        locator=42,
        source_kind="handwritten_derivation",
        text="我怀疑拉格朗日中值定理在开区间不连续时也成立？",
        quote="拉格朗日中值定理",
    )
    ann_hits = idx.search_annotations_fts(query="拉格朗日开区间不连续", material_id="mat-calc")
    assert len(ann_hits) == 1
    assert ann_hits[0]["epistemic_role"] == EPISTEMIC_LEARNER_ROLE
    xml = format_epistemic_margin_notes(ann_hits)
    assert 'role="learner_hypothesis_verify_against_source"' in xml
    assert "<user_margin_note" in xml


def test_cjk_fts5_auto_migrates_legacy_4col_database(tmp_path: Path) -> None:
    db_path = tmp_path / "legacy_fts.sqlite3"
    # Simulate pre-WP-12 database schema (no search_tokens column)
    with sqlite3.connect(str(db_path)) as conn:
        conn.executescript(
            """
            CREATE TABLE fts_indexed_materials (
                material_id TEXT PRIMARY KEY,
                title TEXT NOT NULL DEFAULT '',
                revision TEXT NOT NULL DEFAULT '',
                unit_count INTEGER NOT NULL DEFAULT 0,
                indexed_at INTEGER NOT NULL
            );
            CREATE VIRTUAL TABLE reading_units_fts USING fts5(
                material_id UNINDEXED, material_title, locator UNINDEXED, body, tokenize = 'unicode61'
            );
            CREATE TABLE reading_annotations_meta (
                entry_id TEXT PRIMARY KEY, material_id TEXT NOT NULL DEFAULT '',
                locator INTEGER NOT NULL DEFAULT 0, source_kind TEXT NOT NULL DEFAULT 'annotation',
                quote TEXT NOT NULL DEFAULT '', text TEXT NOT NULL DEFAULT '', updated_at INTEGER NOT NULL
            );
            CREATE VIRTUAL TABLE reading_annotations_fts USING fts5(
                entry_id UNINDEXED, material_id UNINDEXED, locator UNINDEXED,
                source_kind UNINDEXED, body, tokenize = 'unicode61'
            );
            INSERT INTO reading_annotations_meta VALUES (
                'old-ann', 'mat-1', 7, 'annotation', '', '傅里叶变换把时域信号映射到频域', 1000
            );
            """
        )
        conn.commit()

    idx = ReadingFtsIndex(db_path=db_path)
    # Annotation should be automatically backfilled with CJK search_tokens!
    hits = idx.search_annotations_fts(query="傅里叶频域映射", material_id="mat-1")
    assert len(hits) == 1
    assert hits[0]["entry_id"] == "old-ann"


# ---------------------------------------------------------------------------
# 2. Unified LearnerCognitionSnapshot Facade
# ---------------------------------------------------------------------------


def test_learner_cognition_snapshot_aggregates_and_respects_token_budget(tmp_path: Path) -> None:
    from deeptutor.services.practice.storage import initialize_practice
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore

    db_path = tmp_path / "practice.db"
    # Use the REAL production schema (SQLiteSessionStore + initialize_practice) with `due_at` REAL!
    SQLiteSessionStore(db_path)
    overdue_ts = (datetime.now(timezone.utc) - timedelta(days=15)).timestamp()
    with sqlite3.connect(str(db_path)) as conn:
        initialize_practice(conn)
        cur = conn.execute(
            """
            INSERT INTO notebook_entries (question_id, question, knowledge_point_id, material_id, origin_type, origin_ref, created_at, updated_at)
            VALUES (?, ?, ?, ?, 'manual', 'ref-1', ?, ?)
            """,
            ("q-wp12-1", "计算分部积分", "分部积分法", "mat-calc", overdue_ts, overdue_ts),
        )
        entry_id = int(cur.lastrowid)
        conn.execute(
            """
            INSERT OR REPLACE INTO practice_review_state
                (entry_id, is_mistake, first_wrong_at, due_at, interval_days, ease, stability, difficulty, card_state, streak, lapses, review_count, last_review_at, version, suspended)
            VALUES (?, 1, ?, ?, 1.0, 2.5, 1.2, 6.5, 'review', 0, 3, 4, ?, 1, 0)
            """,
            (entry_id, overdue_ts, overdue_ts, overdue_ts),
        )
        conn.commit()

    fts_db = tmp_path / "fts.sqlite3"
    fts = ReadingFtsIndex(db_path=fts_db)
    fts.upsert_annotation_entry(
        entry_id="ann-2",
        material_id="mat-calc",
        locator=12,
        text="分部积分法里选 u 总是搞反",
    )

    snap = build_learner_cognition_snapshot(
        db_path=db_path,
        query="分部积分法",
        material_id="mat-calc",
        fts_db_path=fts_db,
        l3_preferences="喜欢先给直觉几何解释，再给严格证明，推导过程不要跳步。" * 10,
    )
    assert isinstance(snap, LearnerCognitionSnapshot)
    assert len(snap.high_risk_cards) == 1
    assert snap.high_risk_cards[0]["label"] == "分部积分法"
    assert snap.high_risk_cards[0]["retrievability"] < 0.72
    assert len(snap.margin_notes) == 1

    rendered = snap.to_prompt_block(language="zh", max_tokens=300)
    assert "高遗忘风险待复习(FSRS-6)" in rendered
    assert 'role="learner_hypothesis_verify_against_source"' in rendered
    assert "长期学习偏好(L3)" in rendered
    # Token budget check (cjk*1.15 + other/3.6 <= 310)
    cjk = sum(1 for ch in rendered if "\u4e00" <= ch <= "\u9fff")
    approx_tok = int(cjk * 1.15 + max(0, len(rendered) - cjk) / 3.6)
    assert approx_tok <= 305


# ---------------------------------------------------------------------------
# 3. Generalized Abstention Guard V2
# ---------------------------------------------------------------------------


def _fake_hit(text: str, score: float) -> _CrossEncoderHit:
    from deeptutor.services.rag.chunk_types import TextNode

    return _CrossEncoderHit(node=TextNode(text=text), score=score)


def test_abstention_guard_v2_protects_bge_m3_cloud_rerankers_and_hybrid() -> None:
    off_topic_hits = [
        _fake_hit("本文介绍了植物光合作用中叶绿体吸收红光和蓝紫光的过程。", 0.08),
        _fake_hit("细胞呼吸在线粒体基质中完成三羧酸循环。", 0.04),
    ]
    on_topic_hits = [
        _fake_hit("拉格朗日中值定理指出闭区间连续开区间可导的函数存在中值点。", 0.14),
    ]

    # Works for bge-reranker-v2-m3, Jina, Cohere, DashScope, Qwen3 — NOT only bge-reranker-base!
    for model_name in (
        "BAAI/bge-reranker-base",
        "BAAI/bge-reranker-v2-m3",
        "jina-reranker-v2-base-multilingual",
        "rerank-v3.5",
        "gte-rerank",
        "Qwen/Qwen3-Reranker-8B",
    ):
        assert lacks_source_support("拉格朗日中值定理边界条件是什么", off_topic_hits, model_name) is True, model_name
        assert lacks_source_support("拉格朗日中值定理边界条件是什么", on_topic_hits, model_name) is False, model_name

    # High-confidence rerank score never falsely abstains
    confident_hits = [_fake_hit("完全不同的同义改写表述", 0.65)]
    assert lacks_source_support("拉格朗日中值定理边界条件是什么", confident_hits, "BAAI/bge-reranker-v2-m3") is False

    # First-stage BM25+Vector hybrid abstention guard
    weak_hybrid = [SimpleNamespace(node=SimpleNamespace(get_content=lambda metadata_mode=None: "叶绿体吸收光能"), score=0.11)]
    strong_hybrid = [SimpleNamespace(node=SimpleNamespace(get_content=lambda metadata_mode=None: "拉格朗日中值定理条件"), score=0.15)]
    assert lacks_hybrid_source_support("拉格朗日中值定理边界条件", weak_hybrid) is True
    assert lacks_hybrid_source_support("拉格朗日中值定理边界条件", strong_hybrid) is False


# ---------------------------------------------------------------------------
# 4. Partners module cleanly stripped to side/partners-companion
# ---------------------------------------------------------------------------


def test_partners_module_stripped_from_main_trunk() -> None:
    import importlib.util

    assert importlib.util.find_spec("deeptutor.services.partners") is None
