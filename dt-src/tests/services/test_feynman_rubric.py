"""Comprehensive pytest suite for Boost #3: 100-Point Feynman Rubric & FSRS-6 Promotion."""

from __future__ import annotations

import asyncio
from contextlib import closing
import json
from pathlib import Path
import sqlite3
from unittest.mock import AsyncMock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from deeptutor.api.routers.feynman import router as feynman_router
from deeptutor.learning.models import (
    KnowledgePoint,
    KnowledgeType,
    LearningModule,
    LearningProgress,
)
from deeptutor.learning.storage import LearningStore
from deeptutor.services.feynman.rubric_scorer import (
    RubricScoreOutcome,
    resolve_effective_locale,
    strip_internal_kc_ids,
)
from deeptutor.services.feynman.schemas import (
    FeynmanAnalogyFeedback,
    FeynmanRubricRequest,
)
from deeptutor.services.feynman.service import (
    _promote_fsrs6_mastery_sync,
    evaluate_feynman_rubric,
)


def _create_mock_mastery_store(tmp_path: Path, path_id: str = "calc-path-1", kc_id: str = "u_calc.m2.k1") -> LearningStore:
    store = LearningStore(tmp_path / "learning")
    kp = KnowledgePoint(
        id=kc_id,
        module_id="m2",
        name="拉格朗日中值定理",
        description="闭区间连续、开区间可导的函数存在一点导数等于端点平均变化率",
        type=KnowledgeType.CONCEPT,
    )
    mod = LearningModule(
        id="m2",
        name="微分中值定理",
        description="中值定理模块",
        order=1,
        knowledge_points=[kp],
    )
    progress = LearningProgress(
        book_id=path_id,
        book_title="高等数学（上）",
        modules=[mod],
        knowledge_types={kc_id: KnowledgeType.CONCEPT},
        mastery_levels={kc_id: 0.2},
    )
    store.save(progress)
    return store


def _create_mock_practice_db(tmp_path: Path, entry_id: int = 101) -> Path:
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore

    db_path = tmp_path / "workspace.sqlite3"
    SQLiteSessionStore(db_path)
    with closing(sqlite3.connect(db_path)) as conn, conn:
        conn.execute(
            """
            INSERT INTO notebook_entries(
                id, origin_ref, question_id, question, correct_answer, explanation,
                knowledge_point_id, section_title, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1700000000.0, 1700000000.0)
            """,
            (
                entry_id,
                f"manual:entry:{entry_id}",
                f"q-{entry_id}",
                "说明拉格朗日中值定理的成立前提和几何意义。",
                "闭区间连续、开区间可导，存在一点切线斜率等于割线斜率。",
                "若 f(x) 在 [a,b] 连续且在 (a,b) 可导，则存在 c∈(a,b) 使 f'(c)=(f(b)-f(a))/(b-a)。",
                "u_calc.m2.k1",
                "拉格朗日中值定理",
            ),
        )
    return db_path


@pytest.mark.asyncio
async def test_perfunctory_answer_strictly_below_60_and_never_promotes(tmp_path: Path):
    """Perfunctory slogan ('就是求导嘛') MUST score < 60 and NEVER trigger FSRS-6 promotion."""
    db_path = _create_mock_practice_db(tmp_path)
    store = _create_mock_mastery_store(tmp_path)

    # Even if an over-generous LLM tries to return 68, perfunctory guardrail clamps < 60
    fake_llm = json.dumps(
        {
            "score": 68,
            "covered_points": ["提到了求导"],
            "missing_or_wrong_points": ["过于敷衍，缺少定理前提与结论"],
            "analogy_feedback": {
                "detected": False,
                "domain_label": "",
                "is_valid": False,
                "summary": "未使用类比",
                "distortion_warning": "",
            },
            "followup_prompt": "请具体说出成立前提和等式结论。",
            "is_perfunctory": True,
            "has_fatal_error": False,
            "missing_key_precondition": True,
        },
        ensure_ascii=False,
    )

    with (
        patch("deeptutor.services.feynman.service._is_offline_mode", return_value=False),
        patch("deeptutor.services.feynman.service._has_configured_llm", return_value=True),
        patch("deeptutor.services.llm.complete", new=AsyncMock(return_value=fake_llm)) as mock_complete,
    ):
        resp = await evaluate_feynman_rubric(
            FeynmanRubricRequest(
                concept_title="拉格朗日中值定理",
                explanation="就是求导嘛",
                path_id="calc-path-1",
                kc_id="u_calc.m2.k1",
                entry_source="mastery_kc",
            ),
            settings_dir=tmp_path,
            db_path=db_path,
            learning_store=store,
        )

    assert resp.scoring_mode == "llm_rubric"
    assert resp.score < 60
    assert resp.tier == "retry"
    assert resp.promoted is False
    assert resp.promotion.promoted is False
    assert resp.promotion.reason == "score_below_threshold"
    # Verify reasoning_effort was NOT lowered
    assert "reasoning_effort" not in mock_complete.await_args.kwargs
    # Verify LearningStore mastery was NOT mutated
    progress = store.load("calc-path-1")
    assert progress is not None
    assert progress.qualitative_mastery.get("u_calc.m2.k1") is not True
    assert progress.mastery_levels.get("u_calc.m2.k1") == pytest.approx(0.2)


@pytest.mark.asyncio
async def test_inverted_conclusion_fatal_error_below_60_and_no_promotion(tmp_path: Path):
    """Saying the opposite conclusion MUST score < 60 and NEVER promote."""
    db_path = _create_mock_practice_db(tmp_path)
    fake_llm = json.dumps(
        {
            "score": 28,
            "covered_points": [],
            "missing_or_wrong_points": [
                "核心结论说反：梯度下降应沿负梯度方向更新以减小损失，而非正梯度方向。"
            ],
            "analogy_feedback": {
                "detected": False,
                "domain_label": "",
                "is_valid": False,
                "summary": "未使用类比",
                "distortion_warning": "",
            },
            "followup_prompt": "梯度指向函数上升最快的方向，那要最小化损失应该往哪个方向走？",
            "is_perfunctory": False,
            "has_fatal_error": True,
            "missing_key_precondition": False,
        },
        ensure_ascii=False,
    )

    with (
        patch("deeptutor.services.feynman.service._is_offline_mode", return_value=False),
        patch("deeptutor.services.feynman.service._has_configured_llm", return_value=True),
        patch("deeptutor.services.llm.complete", new=AsyncMock(return_value=fake_llm)),
    ):
        resp = await evaluate_feynman_rubric(
            FeynmanRubricRequest(
                concept_title="梯度下降",
                explanation="梯度下降就是每次沿着正梯度方向走，因为正梯度方向下降最快，这样损失函数会越来越小。",
                entry_id=101,
                entry_source="mistake_review",
            ),
            settings_dir=tmp_path,
            db_path=db_path,
        )

    assert resp.scoring_mode == "llm_rubric"
    assert resp.score < 60
    assert resp.tier == "retry"
    assert resp.promoted is False
    assert any("说反" in p or "负梯度" in p for p in resp.missing_or_wrong_points)


@pytest.mark.asyncio
async def test_missing_precondition_capped_below_80_and_blocks_promotion(tmp_path: Path):
    """Omitting key preconditions MUST stay < 80, report omitted premises, and block promotion."""
    store = _create_mock_mastery_store(tmp_path)
    db_path = tmp_path / "workspace.sqlite3"
    # Even if raw score came back 83, missing_key_precondition=True enforces <= 76 (< 80)
    fake_llm = json.dumps(
        {
            "score": 83,
            "covered_points": ["说出了存在中值点使得切线斜率等于割线斜率"],
            "missing_or_wrong_points": [
                "遗漏关键前提：函数在闭区间 $[a,b]$ 上连续",
                "遗漏关键前提：函数在开区间 $(a,b)$ 内可导",
            ],
            "analogy_feedback": {
                "detected": False,
                "domain_label": "",
                "is_valid": False,
                "summary": "暂未使用熟悉领域类比。",
                "distortion_warning": "",
            },
            "followup_prompt": "如果函数在区间内有尖点或断点（如 $f(x)=|x|$ 在 $[-1,1]$），这个结论还成立吗？",
            "is_perfunctory": False,
            "has_fatal_error": False,
            "missing_key_precondition": True,
        },
        ensure_ascii=False,
    )

    with (
        patch("deeptutor.services.feynman.service._is_offline_mode", return_value=False),
        patch("deeptutor.services.feynman.service._has_configured_llm", return_value=True),
        patch("deeptutor.services.llm.complete", new=AsyncMock(return_value=fake_llm)),
    ):
        resp = await evaluate_feynman_rubric(
            FeynmanRubricRequest(
                concept_title="拉格朗日中值定理",
                explanation="拉格朗日中值定理说区间里总有一个点的导数等于两端点连线的斜率，也就是切线平行于割线。",
                path_id="calc-path-1",
                kc_id="u_calc.m2.k1",
                entry_source="mastery_kc",
            ),
            settings_dir=tmp_path,
            db_path=db_path,
            learning_store=store,
        )

    assert resp.scoring_mode == "llm_rubric"
    assert 60 <= resp.score < 80
    assert resp.tier == "patch"
    assert resp.promoted is False
    assert resp.promotion.promoted is False
    assert any("闭区间" in m for m in resp.missing_or_wrong_points)
    assert any("开区间" in m for m in resp.missing_or_wrong_points)
    progress = store.load("calc-path-1")
    assert progress is not None
    assert progress.qualitative_mastery.get("u_calc.m2.k1") is not True


@pytest.mark.asyncio
async def test_score_80_plus_triggers_fsrs6_promotion_across_all_targets(tmp_path: Path):
    """Score >= 80 with llm_rubric triggers real FSRS-6 promotion for Mastery, Practice, and Cognitive KC."""
    fake_llm = json.dumps(
        {
            "score": 92,
            "covered_points": [
                "准确给出闭区间 $[a,b]$ 连续与开区间 $(a,b)$ 可导两大前提",
                "准确说明存在 $c\\in(a,b)$ 满足 $f'(c)=\\frac{f(b)-f(a)}{b-a}$",
            ],
            "missing_or_wrong_points": [],
            "analogy_feedback": {
                "detected": True,
                "domain_label": "日常行车运动",
                "is_valid": True,
                "summary": "用区间测速平均车速必在某刻被瞬时车速达到来类比，结构映射非常准确。",
                "distortion_warning": "防失真提醒：行车速度连续变化天然满足可导性，但数学函数出现尖点或跳跃间断时定理即失效。",
            },
            "followup_prompt": "能否构造一个连续但不可导的反例说明为什么开区间可导不可省略？",
            "is_perfunctory": False,
            "has_fatal_error": False,
            "missing_key_precondition": False,
        },
        ensure_ascii=False,
    )
    strong_explanation = (
        "若函数 f(x) 在闭区间 [a,b] 上连续、在开区间 (a,b) 内可导，则必存在一点 c∈(a,b)，"
        "使得瞬时变化率 f'(c) 等于平均变化率 (f(b)-f(a))/(b-a)。"
        "就像高速区间测速：如果你全程平均车速是 100 km/h，且速度平滑变化没有瞬移，路上必有某一刻瞬时车速正好是 100 km/h。"
    )

    # Target 1: Mastery Path (LearningService + FSRSScheduler)
    store = _create_mock_mastery_store(tmp_path)
    db_path = _create_mock_practice_db(tmp_path, entry_id=101)
    with (
        patch("deeptutor.services.feynman.service._is_offline_mode", return_value=False),
        patch("deeptutor.services.feynman.service._has_configured_llm", return_value=True),
        patch("deeptutor.services.llm.complete", new=AsyncMock(return_value=fake_llm)),
    ):
        resp_mastery = await evaluate_feynman_rubric(
            FeynmanRubricRequest(
                concept_title="拉格朗日中值定理",
                explanation=strong_explanation,
                path_id="calc-path-1",
                kc_id="u_calc.m2.k1",
                entry_source="mastery_kc",
            ),
            settings_dir=tmp_path,
            db_path=db_path,
            learning_store=store,
        )

    assert resp_mastery.score == 92
    assert resp_mastery.tier == "promoted"
    assert resp_mastery.scoring_mode == "llm_rubric"
    assert resp_mastery.promoted is True
    assert resp_mastery.promotion.target == "mastery_path"
    assert resp_mastery.promotion.scheduler_engine == "fsrs-6"
    assert resp_mastery.analogy_feedback.detected is True
    assert resp_mastery.analogy_feedback.is_valid is True
    assert resp_mastery.analogy_feedback.distortion_warning
    progress = store.load("calc-path-1")
    assert progress is not None
    assert progress.qualitative_mastery["u_calc.m2.k1"] is True
    assert progress.mastery_levels["u_calc.m2.k1"] >= 1.0
    assert "u_calc.m2.k1" in progress.repetition_states

    # Target 2: Practice Entry (practice_review_state + cognitive_evidence_log)
    with (
        patch("deeptutor.services.feynman.service._is_offline_mode", return_value=False),
        patch("deeptutor.services.feynman.service._has_configured_llm", return_value=True),
        patch("deeptutor.services.llm.complete", new=AsyncMock(return_value=fake_llm)),
    ):
        resp_practice = await evaluate_feynman_rubric(
            FeynmanRubricRequest(
                concept_title="拉格朗日中值定理",
                explanation=strong_explanation,
                entry_id=101,
                entry_source="mistake_review",
            ),
            settings_dir=tmp_path,
            db_path=db_path,
        )

    assert resp_practice.promoted is True
    assert resp_practice.promotion.target == "practice_entry"
    assert resp_practice.promotion.stability_days is not None
    assert resp_practice.promotion.stability_days > 0
    with closing(sqlite3.connect(db_path)) as conn:
        row = conn.execute(
            "SELECT review_count, stability FROM practice_review_state WHERE entry_id = 101"
        ).fetchone()
        assert row is not None
        assert row[0] >= 1
        assert row[1] > 0

    # Target 3: Unified Cognitive KC FSRS-6 ledger (DrillTree / ReadingCheckpoint / Standalone)
    standalone_db = tmp_path / "standalone.sqlite3"
    with (
        patch("deeptutor.services.feynman.service._is_offline_mode", return_value=False),
        patch("deeptutor.services.feynman.service._has_configured_llm", return_value=True),
        patch("deeptutor.services.llm.complete", new=AsyncMock(return_value=fake_llm)),
    ):
        resp_cog = await evaluate_feynman_rubric(
            FeynmanRubricRequest(
                concept_title="拉格朗日中值定理",
                explanation=strong_explanation,
                entry_source="drill_tree",
            ),
            settings_dir=tmp_path,
            db_path=standalone_db,
        )

    assert resp_cog.promoted is True
    assert resp_cog.promotion.target == "cognitive_kc"
    assert resp_cog.promotion.scheduler_engine == "fsrs-6"
    assert resp_cog.promotion.stability_days is not None
    assert resp_cog.promotion.stability_days > 0


@pytest.mark.asyncio
async def test_offline_no_key_429_timeout_degrade_honestly_without_promotion(tmp_path: Path):
    """No key / offline / 429 / timeout MUST explicitly return scoring_mode='offline_heuristic' and NEVER promote."""
    store = _create_mock_mastery_store(tmp_path)
    db_path = tmp_path / "offline.sqlite3"
    rich_explanation = (
        "因为函数在闭区间 [a,b] 上连续且在开区间 (a,b) 内可导，所以一定存在中间点 c 使得瞬时导数等于平均变化率，"
        "就像开车区间测速时瞬时车速必在某刻等于平均车速。"
    )

    # 1. No API key configured
    with (
        patch("deeptutor.services.feynman.service._is_offline_mode", return_value=False),
        patch("deeptutor.services.feynman.service._has_configured_llm", return_value=False),
    ):
        resp_nokey = await evaluate_feynman_rubric(
            FeynmanRubricRequest(
                concept_title="拉格朗日中值定理",
                explanation=rich_explanation,
                path_id="calc-path-1",
                kc_id="u_calc.m2.k1",
                entry_source="mastery_kc",
            ),
            settings_dir=tmp_path,
            db_path=db_path,
            learning_store=store,
        )

    assert resp_nokey.scoring_mode == "offline_heuristic"
    assert resp_nokey.degraded_reason == "no_llm_configured"
    assert resp_nokey.score < 80
    assert resp_nokey.tier != "promoted"
    assert resp_nokey.promoted is False
    assert resp_nokey.promotion.reason == "offline_heuristic_no_promotion"

    # 2. LLM 429 rate limit
    with (
        patch("deeptutor.services.feynman.service._is_offline_mode", return_value=False),
        patch("deeptutor.services.feynman.service._has_configured_llm", return_value=True),
        patch(
            "deeptutor.services.llm.complete",
            new=AsyncMock(side_effect=RuntimeError("HTTP 429 Too Many Requests")),
        ),
    ):
        resp_429 = await evaluate_feynman_rubric(
            FeynmanRubricRequest(
                concept_title="拉格朗日中值定理",
                explanation=rich_explanation,
            ),
            settings_dir=tmp_path,
            db_path=db_path,
        )

    assert resp_429.scoring_mode == "offline_heuristic"
    assert resp_429.degraded_reason == "rate_limited"
    assert resp_429.promoted is False

    # 3. LLM timeout
    with (
        patch("deeptutor.services.feynman.service._is_offline_mode", return_value=False),
        patch("deeptutor.services.feynman.service._has_configured_llm", return_value=True),
        patch(
            "deeptutor.services.llm.complete",
            new=AsyncMock(side_effect=asyncio.TimeoutError()),
        ),
    ):
        resp_timeout = await evaluate_feynman_rubric(
            FeynmanRubricRequest(
                concept_title="拉格朗日中值定理",
                explanation=rich_explanation,
            ),
            settings_dir=tmp_path,
            db_path=db_path,
        )

    assert resp_timeout.scoring_mode == "offline_heuristic"
    assert resp_timeout.degraded_reason == "llm_timeout"
    assert resp_timeout.promoted is False

    # 4. Defense-in-depth: even if score=95 is forced under offline_heuristic, promotion gate STILL refuses!
    forced_offline = RubricScoreOutcome(
        score=95,
        tier="patch",
        scoring_mode="offline_heuristic",
        locale="zh",
        analogy_feedback=FeynmanAnalogyFeedback(),
    )
    promo = _promote_fsrs6_mastery_sync(
        FeynmanRubricRequest(
            concept_title="拉格朗日中值定理",
            explanation=rich_explanation,
            path_id="calc-path-1",
            kc_id="u_calc.m2.k1",
        ),
        forced_offline,
        rich_explanation,
        db_path=db_path,
        learning_store=store,
    )
    assert promo.promoted is False
    assert promo.reason == "offline_heuristic_no_promotion"


@pytest.mark.asyncio
async def test_language_purity_strips_internal_kc_ids_and_english_prose_in_zh(tmp_path: Path):
    """Chinese input MUST scrub leaked internal KC IDs and long English prose."""
    assert strip_internal_kc_ids("掌握 u_calc.m2.k1 与 kp_lagrange_01 的前提") == "掌握 与 的前提"
    assert (
        resolve_effective_locale(
            FeynmanRubricRequest(concept_title="拉格朗日中值定理", explanation="闭区间连续", locale="auto")
        )
        == "zh"
    )

    dirty_llm = json.dumps(
        {
            "score": 70,
            "covered_points": ["涵盖了 u_calc.m2.k1 的平均变化率直观含义"],
            "missing_or_wrong_points": [
                "You forgot to state the closed interval continuity condition and differentiability on the open interval."
            ],
            "analogy_feedback": {
                "detected": False,
                "domain_label": "",
                "is_valid": False,
                "summary": "This explanation has no domain analogy whatsoever in the current text.",
                "distortion_warning": "",
            },
            "followup_prompt": "针对 kp_lagrange_01，请补齐闭区间连续前提。",
            "is_perfunctory": False,
            "has_fatal_error": False,
            "missing_key_precondition": True,
        },
        ensure_ascii=False,
    )

    with (
        patch("deeptutor.services.feynman.service._is_offline_mode", return_value=False),
        patch("deeptutor.services.feynman.service._has_configured_llm", return_value=True),
        patch("deeptutor.services.llm.complete", new=AsyncMock(return_value=dirty_llm)),
    ):
        resp = await evaluate_feynman_rubric(
            FeynmanRubricRequest(
                concept_title="拉格朗日中值定理",
                explanation="曲线上总能找到一点切线斜率等于割线斜率。",
                kc_id="u_calc.m2.k1",
            ),
            settings_dir=tmp_path,
            db_path=tmp_path / "lang.sqlite3",
        )

    joined = " ".join(
        resp.covered_points
        + resp.missing_or_wrong_points
        + [resp.analogy_feedback.summary, resp.followup_prompt]
    )
    assert "u_calc.m2.k1" not in joined
    assert "kp_lagrange_01" not in joined
    assert "You forgot to state" not in joined
    assert "This explanation has no domain analogy" not in joined


@pytest.mark.asyncio
async def test_incremental_patch_retry_passes_previous_context_and_promotes(tmp_path: Path):
    """Attempt #2 passes previous draft & missing points and promotes once patched to >=80."""
    fake_llm = json.dumps(
        {
            "score": 88,
            "covered_points": ["补齐闭区间连续与开区间可导前提", "结论与几何意义准确"],
            "missing_or_wrong_points": [],
            "analogy_feedback": {
                "detected": True,
                "domain_label": "行车测速",
                "is_valid": True,
                "summary": "补讲后的区间测速类比严谨完整。",
                "distortion_warning": "防失真提醒：不可导尖点处不存在瞬时斜率。",
            },
            "followup_prompt": "恭喜通过！尝试用 f(x)=|x| 说明为何需要开区间可导。",
            "is_perfunctory": False,
            "has_fatal_error": False,
            "missing_key_precondition": False,
        },
        ensure_ascii=False,
    )

    with (
        patch("deeptutor.services.feynman.service._is_offline_mode", return_value=False),
        patch("deeptutor.services.feynman.service._has_configured_llm", return_value=True),
        patch("deeptutor.services.llm.complete", new=AsyncMock(return_value=fake_llm)) as mock_complete,
    ):
        resp = await evaluate_feynman_rubric(
            FeynmanRubricRequest(
                concept_title="拉格朗日中值定理",
                previous_explanation="总存在一点切线斜率等于两端点割线斜率。",
                previous_missing_points=["遗漏闭区间连续", "遗漏开区间可导"],
                explanation="补充前提：要求函数在闭区间 [a,b] 上连续，且在开区间 (a,b) 内可导。",
                attempt_number=2,
            ),
            settings_dir=tmp_path,
            db_path=tmp_path / "retry.sqlite3",
        )

    prompt_sent = mock_complete.await_args.kwargs["prompt"]
    assert "上次草稿" in prompt_sent
    assert "遗漏闭区间连续" in prompt_sent
    assert resp.attempt_number == 2
    assert resp.score == 88
    assert resp.promoted is True


def test_fastapi_feynman_evaluate_router_contract(tmp_path: Path):
    """FastAPI POST /api/feynman/evaluate validates inputs and returns structured schema."""
    app = FastAPI()
    app.include_router(feynman_router, prefix="/api/feynman")
    client = TestClient(app)

    # Empty explanation -> 422 validation error
    bad = client.post(
        "/api/feynman/evaluate",
        json={"concept_title": "拉格朗日中值定理", "explanation": "   "},
    )
    assert bad.status_code == 422

    # Valid offline request -> 200 with explicit offline_heuristic
    with (
        patch("deeptutor.services.feynman.service._is_offline_mode", return_value=False),
        patch("deeptutor.services.feynman.service._has_configured_llm", return_value=False),
    ):
        ok = client.post(
            "/api/feynman/evaluate",
            json={
                "concept_title": "拉格朗日中值定理",
                "explanation": "因为函数在闭区间连续且在开区间可导，所以存在一点导数等于平均变化率。",
            },
        )
    assert ok.status_code == 200
    body = ok.json()
    assert body["scoring_mode"] == "offline_heuristic"
    assert body["promoted"] is False
    assert isinstance(body["score"], int)
    assert 0 <= body["score"] < 80
    assert isinstance(body["covered_points"], list)
    assert isinstance(body["missing_or_wrong_points"], list)
    assert isinstance(body["analogy_feedback"], dict)
    assert isinstance(body["followup_prompt"], str)


@pytest.mark.asyncio
async def test_mastery_promotion_succeeds_after_explained_objectives_and_resolves_atlas_kc_id(tmp_path: Path):
    """Real Mastery Study flow: KC already explained by tutor + atlas_kc_id mapping MUST actually promote."""
    import time

    from deeptutor.learning import policy

    store = LearningStore(tmp_path / "learning")
    kp = KnowledgePoint(
        id="kp_local_1",
        atlas_kc_id="u_calc.m2.k1",
        module_id="m2",
        name="拉格朗日中值定理",
        description="闭区间连续、开区间可导的函数存在一点导数等于端点平均变化率",
        type=KnowledgeType.CONCEPT,
    )
    prog = LearningProgress(
        book_id="calc-explained",
        book_title="高等数学",
        modules=[
            LearningModule(
                id="m2",
                name="微分中值定理",
                description="",
                order=1,
                knowledge_points=[kp],
            )
        ],
        knowledge_types={"kp_local_1": KnowledgeType.CONCEPT},
        mastery_levels={"kp_local_1": 0.2},
        explained_objectives={"kp_local_1": {"angle": "canonical", "at": time.time()}},
    )
    store.save(prog)

    fake_llm = json.dumps(
        {
            "score": 90,
            "covered_points": ["闭区间连续与开区间可导前提完整", "区间测速类比贴切"],
            "missing_or_wrong_points": [],
            "analogy_feedback": {
                "detected": True,
                "domain_label": "行车测速",
                "is_valid": True,
                "summary": "区间测速类比清晰准确。",
                "distortion_warning": "防失真提醒：尖点处不可导时结论失效。",
            },
            "followup_prompt": "试举一个不可导反例。",
            "is_perfunctory": "false",
            "has_fatal_error": "false",
            "missing_key_precondition": "false",
        },
        ensure_ascii=False,
    )

    with (
        patch("deeptutor.services.feynman.service._is_offline_mode", return_value=False),
        patch("deeptutor.services.feynman.service._has_configured_llm", return_value=True),
        patch("deeptutor.services.llm.complete", new=AsyncMock(return_value=fake_llm)),
    ):
        resp = await evaluate_feynman_rubric(
            FeynmanRubricRequest(
                concept_title="拉格朗日中值定理",
                explanation="若函数在闭区间连续且开区间可导，必存在一点瞬时变化率等于平均变化率，类似高速区间测速。",
                path_id="calc-explained",
                kc_id="u_calc.m2.k1",  # atlas_kc_id, NOT kp_local_1!
                entry_source="mastery_kc",
            ),
            settings_dir=tmp_path,
            db_path=tmp_path / "ws.sqlite3",
            learning_store=store,
        )

    assert resp.score == 90
    assert resp.promoted is True
    assert resp.promotion.target == "mastery_path"
    updated = store.load("calc-explained")
    assert updated is not None
    assert updated.qualitative_mastery.get("kp_local_1") is True
    assert updated.mastery_levels.get("kp_local_1", 0.0) >= 1.0
    assert "kp_local_1" in updated.repetition_states
    assert policy.is_assessed_mastered(updated, kp) is True


@pytest.mark.asyncio
async def test_entry_context_enrichment_for_feynman_defuse_and_practice_priority(tmp_path: Path):
    """Generic placeholder title + entry_id enriches real mistake question/explanation and promotes practice_entry."""
    db_path = _create_mock_practice_db(tmp_path, entry_id=202)
    store = _create_mock_mastery_store(tmp_path, path_id="calc-path-1", kc_id="u_calc.m2.k1")
    fake_llm = json.dumps(
        {
            "score": 88,
            "covered_points": ["准确说明闭区间连续与开区间可导前提"],
            "missing_or_wrong_points": [],
            "analogy_feedback": {
                "detected": False,
                "domain_label": "",
                "is_valid": False,
                "summary": "未使用类比。",
                "distortion_warning": "",
            },
            "followup_prompt": "如果闭区间端点不连续会怎样？",
            "is_perfunctory": False,
            "has_fatal_error": False,
            "missing_key_precondition": False,
        },
        ensure_ascii=False,
    )

    with (
        patch("deeptutor.services.feynman.service._is_offline_mode", return_value=False),
        patch("deeptutor.services.feynman.service._has_configured_llm", return_value=True),
        patch("deeptutor.services.llm.complete", new=AsyncMock(return_value=fake_llm)) as mock_complete,
    ):
        resp = await evaluate_feynman_rubric(
            FeynmanRubricRequest(
                concept_title="当前错题核心概念",
                explanation="函数在闭区间连续且开区间可导，则必存在一点导数等于割线斜率。",
                entry_id=202,
                path_id="calc-path-1",
                entry_source="feynman_defuse",
            ),
            settings_dir=tmp_path,
            db_path=db_path,
            learning_store=store,
        )

    prompt_sent = mock_complete.await_args.kwargs["prompt"]
    assert "拉格朗日中值定理" in prompt_sent
    assert "闭区间连续" in prompt_sent
    assert resp.promoted is True
    assert resp.promotion.target == "practice_entry"


def test_resolve_scope_respects_active_workspace_context():
    """`_resolve_scope(None)` honors active middleware workspace instead of forcing `default`."""
    from deeptutor.services.feynman.service import _resolve_scope

    with patch("deeptutor.services.workspace.context.current_workspace_id", return_value="ws-calculus-review"):
        _user, ws = _resolve_scope(None)
        assert ws == "ws-calculus-review"
        _user2, ws2 = _resolve_scope("*")
        assert ws2 == "ws-calculus-review"


@pytest.mark.asyncio
async def test_scorer_guardrails_kc_formats_short_english_false_analogy_and_spam(tmp_path: Path):
    """Verify KC ID scrubbing, short English prose guard, no false domain_label/analogy, and spam detection."""
    from deeptutor.services.feynman.rubric_scorer import score_feynman_offline

    # All Lucern KC/KP formats stripped cleanly
    scrubbed = strip_internal_kc_ids(
        "复习 kp_1、kp-2-3、sample.stem.calc.mvt、u_cs.m1.k1 和 u_econ.m2.k1 的核心前提"
    )
    for leaked in ("kp_1", "kp-2-3", "sample.stem.calc.mvt", "u_cs.m1.k1", "u_econ.m2.k1"):
        assert leaked not in scrubbed

    # Short pure-English sentences (4-5 words) scrubbed in zh mode; detected=False clears domain_label
    dirty_llm = json.dumps(
        {
            "score": 72,
            "covered_points": ["说明了切线斜率直观含义"],
            "missing_or_wrong_points": [
                "Missing closed interval continuity.",
                "Forgot open interval differentiability.",
            ],
            "analogy_feedback": {
                "detected": "false",
                "domain_label": "",
                "is_valid": "false",
                "summary": "No analogy found here.",
                "distortion_warning": "Should not appear when not detected.",
            },
            "followup_prompt": "Please explain why continuity matters.",
            "is_perfunctory": "false",
            "has_fatal_error": "false",
            "missing_key_precondition": "true",
        },
        ensure_ascii=False,
    )
    with (
        patch("deeptutor.services.feynman.service._is_offline_mode", return_value=False),
        patch("deeptutor.services.feynman.service._has_configured_llm", return_value=True),
        patch("deeptutor.services.llm.complete", new=AsyncMock(return_value=dirty_llm)),
    ):
        resp = await evaluate_feynman_rubric(
            FeynmanRubricRequest(
                concept_title="拉格朗日中值定理",
                explanation="切线斜率等于两端点连线斜率。",
                familiar_domain="game_systems",
            ),
            settings_dir=tmp_path,
            db_path=tmp_path / "dirty2.sqlite3",
        )

    assert resp.score == 72
    assert resp.analogy_feedback.detected is False
    assert resp.analogy_feedback.domain_label == ""
    assert resp.analogy_feedback.distortion_warning == ""
    joined = " ".join(resp.missing_or_wrong_points + [resp.analogy_feedback.summary, resp.followup_prompt])
    assert "Missing closed interval" not in joined
    assert "No analogy found" not in joined
    assert "Please explain" not in joined

    # Offline heuristic MUST NOT falsely treat '梯度下降' as a software_architecture analogy
    offline_grad = score_feynman_offline(
        FeynmanRubricRequest(
            concept_title="梯度下降",
            explanation="梯度下降就是沿着正梯度方向不断更新参数以减小损失函数。",
        ),
        locale="zh",
        familiar_domains=[],
    )
    assert offline_grad.analogy_feedback.detected is False
    assert offline_grad.analogy_feedback.domain_label == ""

    # Punctuation-only and repetition spam MUST be caught as perfunctory
    offline_spam = score_feynman_offline(
        FeynmanRubricRequest(
            concept_title="拉格朗日中值定理",
            explanation="…………——……——",
        ),
        locale="zh",
        familiar_domains=[],
    )
    assert offline_spam.score < 30
    assert offline_spam.tier == "retry"

    # Known & unknown snake_case domain slugs MUST localize and never leak raw ASCII slugs in zh mode
    from deeptutor.services.feynman.rubric_scorer import _normalize_llm_rubric_result, resolve_user_familiar_domains

    assert resolve_user_familiar_domains(None, "driving_motion", "zh") == ["日常物理与行车运动"]
    norm = _normalize_llm_rubric_result(
        {
            "score": 90,
            "covered_points": ["前提完整"],
            "missing_or_wrong_points": [],
            "analogy_feedback": {
                "detected": True,
                "domain_label": "driving_motion",
                "is_valid": True,
                "summary": "区间测速类比直观贴切。",
                "distortion_warning": "防失真提醒：尖点处不可导时失效。",
            },
            "followup_prompt": "试举一个不可导反例？",
        },
        FeynmanRubricRequest(
            concept_title="拉格朗日中值定理",
            explanation="函数在闭区间连续且开区间可导，就像高速公路区间测速一样必有瞬时速度等于平均速度。",
            familiar_domain="driving_motion",
        ),
        locale="zh",
        familiar_domains=["日常物理与行车运动"],
    )
    assert norm.analogy_feedback.domain_label == "日常物理与行车运动"
    norm_unknown_slug = _normalize_llm_rubric_result(
        {
            "score": 88,
            "covered_points": ["前提完整"],
            "missing_or_wrong_points": [],
            "analogy_feedback": {
                "detected": True,
                "domain_label": "custom_raw_slug",
                "is_valid": True,
                "summary": "类比准确。",
                "distortion_warning": "注意边界前提。",
            },
            "followup_prompt": "再举一个反例？",
        },
        FeynmanRubricRequest(
            concept_title="拉格朗日中值定理",
            explanation="函数在闭区间连续且开区间可导，必存在中值点切线平行于割线。",
        ),
        locale="zh",
        familiar_domains=[],
    )
    assert norm_unknown_slug.analogy_feedback.domain_label == ""


@pytest.mark.asyncio
async def test_practice_promotion_succeeds_without_existing_review_state_and_enforces_deleted_session_acl(
    tmp_path: Path,
):
    """Entries without a pre-existing practice_review_state row promote cleanly; deleted sessions are blocked."""
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore
    from deeptutor.services.storage.sqlite_conn import close_thread_local_connections, open_sqlite

    db_path = tmp_path / "acl.sqlite3"
    SQLiteSessionStore(db_path)
    with open_sqlite(db_path) as conn:
        # Entry 301: already answered correctly (is_correct=1) -> NO row in practice_review_state!
        conn.execute(
            """
            INSERT INTO notebook_entries(
                id, origin_ref, question_id, question, correct_answer, explanation,
                is_correct, result, knowledge_point_id, section_title, created_at, updated_at
            ) VALUES (
                301, 'manual:301', 'q-301', '解释拉格朗日中值定理前提', '闭区间连续开区间可导',
                '闭区间连续且开区间可导。', 1, 'correct', 'u_calc.m2.k1',
                '拉格朗日中值定理', 1700000000.0, 1700000000.0
            )
            """
        )
        # Entry 302: inside a soft-deleted session -> MUST NOT be enriched or promoted
        conn.execute(
            """
            INSERT INTO sessions(id, title, created_at, updated_at, deleted_at)
            VALUES ('sess-deleted', '已删除会话', 1700000000.0, 1700000000.0, 1700000500.0)
            """
        )
        conn.execute(
            """
            INSERT INTO notebook_entries(
                id, session_id, origin_ref, question_id, question, correct_answer, explanation,
                is_correct, result, knowledge_point_id, section_title, created_at, updated_at
            ) VALUES (
                302, 'sess-deleted', 'manual:302', 'q-302', '机密已删题目', '答案', '解析',
                0, 'wrong', 'u_calc.m2.k1', '已删会话标题', 1700000000.0, 1700000000.0
            )
            """
        )

    fake_llm = json.dumps(
        {
            "score": 92,
            "covered_points": ["闭区间连续与开区间可导前提完整"],
            "missing_or_wrong_points": [],
            "analogy_feedback": {
                "detected": False,
                "domain_label": "",
                "is_valid": False,
                "summary": "未使用类比。",
                "distortion_warning": "",
            },
            "followup_prompt": "试举一个不可导反例。",
            "is_perfunctory": False,
            "has_fatal_error": False,
            "missing_key_precondition": False,
        },
        ensure_ascii=False,
    )

    try:
        with (
            patch("deeptutor.services.feynman.service._is_offline_mode", return_value=False),
            patch("deeptutor.services.feynman.service._has_configured_llm", return_value=True),
            patch("deeptutor.services.llm.complete", new=AsyncMock(return_value=fake_llm)) as mock_complete,
        ):
            resp_ok = await evaluate_feynman_rubric(
                FeynmanRubricRequest(
                    concept_title="拉格朗日中值定理",
                    explanation="若函数在闭区间连续且在开区间可导，则必存在一点导数等于两端点连线斜率。",
                    entry_id=301,
                    entry_source="mistake_review",
                ),
                settings_dir=tmp_path,
                db_path=db_path,
            )

            resp_deleted = await evaluate_feynman_rubric(
                FeynmanRubricRequest(
                    concept_title="当前错题核心概念",
                    explanation="若函数在闭区间连续且在开区间可导，则必存在一点导数等于两端点连线斜率。",
                    entry_id=302,
                    entry_source="feynman_defuse",
                ),
                settings_dir=tmp_path,
                db_path=db_path,
            )

        assert resp_ok.promoted is True
        assert resp_ok.promotion.target == "practice_entry"
        with open_sqlite(db_path, row_factory=sqlite3.Row) as conn:
            state_row = dict(
                conn.execute("SELECT * FROM practice_review_state WHERE entry_id = 301").fetchone()
            )
            ev_row = dict(
                conn.execute("SELECT * FROM practice_review_events WHERE entry_id = 301").fetchone()
            )
            del_ev = conn.execute(
                "SELECT 1 FROM practice_review_events WHERE entry_id = 302"
            ).fetchone()
            assert state_row["first_wrong_at"] is not None
            assert state_row["effective_anchor_at"] is not None
            assert state_row["last_explicit_stability"] > 0
            assert state_row["consecutive_implicit_count"] == 0
            assert ev_row["reviewed_at_iso"].endswith("Z")
            assert ev_row["scheduler_version"]
            assert del_ev is None

        # Deleted session entry must NOT leak title/question into prompt or promote
        deleted_prompt = mock_complete.await_args_list[-1].kwargs["prompt"]
        assert "已删会话标题" not in deleted_prompt
        assert "机密已删题目" not in deleted_prompt
        assert resp_deleted.promoted is False
        assert resp_deleted.promotion.reason == "entry_unavailable"
    finally:
        close_thread_local_connections(path_prefix=tmp_path)


@pytest.mark.asyncio
async def test_offline_dedup_unknown_slug_phantom_kp_mirror_and_short_premise_patch(tmp_path: Path):
    """Prevent offline duplication inflation, ASCII slug leaks, phantom KP writes, and 2-char premise false-positives."""
    from deeptutor.services.feynman.rubric_scorer import (
        _is_ultra_short_perfunctory,
        _normalize_llm_rubric_result,
        resolve_user_familiar_domains,
        score_feynman_offline,
    )
    from deeptutor.services.storage.sqlite_conn import close_thread_local_connections, open_sqlite

    # 1. Offline patch-retry with unchanged in-place draft MUST NOT inflate score
    base_text = "函数在区间上有导数等于斜率"
    off1 = score_feynman_offline(
        FeynmanRubricRequest(concept_title="拉格朗日中值定理", explanation=base_text),
        locale="zh",
        familiar_domains=[],
    )
    off2 = score_feynman_offline(
        FeynmanRubricRequest(
            concept_title="拉格朗日中值定理",
            previous_explanation=base_text,
            explanation=base_text,
            attempt_number=2,
        ),
        locale="zh",
        familiar_domains=[],
    )
    assert off1.score == off2.score

    # 2. Unknown ASCII slug in familiar_domain MUST NOT leak in zh mode (offline or LLM)
    fdoms = resolve_user_familiar_domains(None, "custom_physics_lab", "zh")
    assert fdoms == []
    off_slug = score_feynman_offline(
        FeynmanRubricRequest(
            concept_title="拉格朗日中值定理",
            explanation="就像某种物理现象一样，因为连续所以存在中值点",
            familiar_domain="custom_physics_lab",
        ),
        locale="zh",
        familiar_domains=fdoms,
    )
    assert "custom_physics_lab" not in (off_slug.analogy_feedback.domain_label + off_slug.analogy_feedback.summary)
    norm_nodetect = _normalize_llm_rubric_result(
        {
            "score": 85,
            "covered_points": ["前提完整"],
            "missing_or_wrong_points": [],
            "analogy_feedback": {"detected": False, "domain_label": "", "is_valid": False, "summary": "", "distortion_warning": ""},
            "followup_prompt": "试举反例？",
        },
        FeynmanRubricRequest(
            concept_title="拉格朗日中值定理",
            explanation="闭区间连续且开区间可导，则必存在一点切线斜率等于割线斜率。",
            familiar_domain="custom_physics_lab",
        ),
        locale="zh",
        familiar_domains=["custom_physics_lab"],
    )
    assert "custom_physics_lab" not in norm_nodetect.analogy_feedback.summary

    # 3. 2-char Chinese precondition patch ('非零', '可导') allowed; filler ('好的') rejected
    prev = "贝叶斯公式计算后验概率等于似然乘先验除以证据概率"
    assert _is_ultra_short_perfunctory("非零", previous_explanation=prev) is False
    assert _is_ultra_short_perfunctory("可导", previous_explanation=prev) is False
    assert _is_ultra_short_perfunctory("好的", previous_explanation=prev) is True

    # 4. Phantom kc_id MUST NOT pollute LearningProgress; valid atlas_kc_id mirrors resolved local kp.id
    store = LearningStore(tmp_path / "learning")
    kp = KnowledgePoint(
        id="kp_local_7",
        atlas_kc_id="u_calc.m2.k7",
        module_id="m2",
        name="罗尔定理",
        description="闭区间连续、开区间可导且端点相等",
        type=KnowledgeType.CONCEPT,
    )
    store.save(
        LearningProgress(
            book_id="calc-p7",
            book_title="高等数学",
            modules=[LearningModule(id="m2", name="中值定理", description="", order=1, knowledge_points=[kp])],
            knowledge_types={"kp_local_7": KnowledgeType.CONCEPT},
            mastery_levels={"kp_local_7": 0.1},
        )
    )
    db_path = tmp_path / "mirror.sqlite3"
    outcome = RubricScoreOutcome(score=90, tier="promoted", scoring_mode="llm_rubric", locale="zh")
    try:
        promo_ghost = _promote_fsrs6_mastery_sync(
            FeynmanRubricRequest(
                concept_title="罗尔定理",
                explanation="闭区间连续开区间可导端点相等则存在驻点。",
                path_id="calc-p7",
                kc_id="ghost_kc_999",
                entry_source="mastery_kc",
            ),
            outcome,
            "闭区间连续开区间可导端点相等则存在驻点。",
            db_path=db_path,
            learning_store=store,
        )
        prog_after_ghost = store.load("calc-p7")
        assert prog_after_ghost is not None
        assert "ghost_kc_999" not in prog_after_ghost.mastery_levels
        assert promo_ghost.target == "cognitive_kc"

        promo_real = _promote_fsrs6_mastery_sync(
            FeynmanRubricRequest(
                concept_title="罗尔定理",
                explanation="闭区间连续开区间可导端点相等则存在驻点。",
                path_id="calc-p7",
                kc_id="u_calc.m2.k7",
                entry_source="mastery_kc",
            ),
            outcome,
            "闭区间连续开区间可导端点相等则存在驻点。",
            db_path=db_path,
            learning_store=store,
        )
        assert promo_real.promoted is True
        assert promo_real.target == "mastery_path"
        with open_sqlite(db_path) as conn:
            links = conn.execute(
                "SELECT objective_id FROM kc_objective_links WHERE path_id = 'calc-p7'"
            ).fetchall()
            linked_objs = {row[0] for row in links}
            assert "kp_local_7" in linked_objs
            assert "u_calc.m2.k7" not in linked_objs
    finally:
        close_thread_local_connections(path_prefix=tmp_path)
