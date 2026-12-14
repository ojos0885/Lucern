"""Cross-branch integration closure tests for v1.2.1 (L3 + L1 + RA + L2).

Covers the verified cross-branch invariants closed during Stage 1 integration:
1. ZPD `assisted_pass` blocked from FIRe credit & `practiced_assisted` blocked from Domino compression.
2. L2 embedded matrix / formula-blank deterministic grading + FIRe `speed < 1` breaker + `exam_variants` payload.
3. Practice SQLite initialization creates FSRS Hard-remedy tables + 5 bounded FSRS endpoints.
4. L3 scanned-PDF prefetch respects `page_window`, `feynman_invite`, `data_saver_mode`, and recovers prior query on "请直接讲解。".
5. Vision capability check unified across `LLMClient` & `primary_llm_supports_vision_strict`.
6. Transient message eviction preserves `_after_turn_seed` prefix for KV cache.
7. Export privacy scrubber strips Windows/POSIX home paths & base64 blobs from Markdown/CSV/APKG.
"""

from __future__ import annotations

import io
import json
from pathlib import Path
import sqlite3
import time
from types import SimpleNamespace
from unittest.mock import patch
import zipfile

from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
import pytest

from deeptutor.agents.loop.pipeline import (
    _prefetch_scanned_redirect_pages,
    _resolve_followup_seed_query,
)
from deeptutor.api.routers.practice.closed_loop_routes import router as closed_loop_router
from deeptutor.core.context import UnifiedContext
from deeptutor.learning.models import (
    KnowledgePoint,
    KnowledgeType,
    LearningEvidence,
    LearningModule,
    LearningProgress,
    ProblemStepSpec,
    QuizAttempt,
    RepetitionState,
    StepHintLevel,
    StepScaffoldProblemSpec,
    StepScaffoldSessionState,
)
from deeptutor.learning.pacing import DailyBudgetAllocator, DueReviewCard
from deeptutor.learning.scheduler import SpacedRepetitionScheduler
from deeptutor.learning.service import LearningService
from deeptutor.learning.storage import LearningStore
from deeptutor.runtime.agentic.messages import extend_transient_model_messages
from deeptutor.services.llm.adaptive_vision import primary_llm_supports_vision_strict
from deeptutor.services.llm.client import LLMClient
from deeptutor.services.llm.config import LLMConfig
from deeptutor.services.practice.exporter import (
    build_apkg_bytes,
    build_csv_export,
    build_markdown_export,
)
from deeptutor.services.practice.step_scaffold_runtime import (
    StepScaffoldRuntime,
    _grade_step_answer,
)
from deeptutor.services.practice.storage import initialize_practice
from tests._pdf_fixtures import PdfFixture


def _build_two_node_progress(*, now: float, prereq_difficulty: float = 0.3) -> LearningProgress:
    kp_pre = KnowledgePoint(
        id="kp_pre",
        module_id="m1",
        name="Pre-Req Skill",
        type=KnowledgeType.PROCEDURE,
        prerequisite_ids=[],
    )
    kp_top = KnowledgePoint(
        id="kp_top",
        module_id="m1",
        name="Composite Skill",
        type=KnowledgeType.PROCEDURE,
        prerequisite_ids=["kp_pre"],
    )
    mod = LearningModule(
        id="m1",
        name="Module 1",
        order=1,
        objective="Master composite",
        knowledge_points=[kp_pre, kp_top],
    )
    rep_pre = RepetitionState(
        knowledge_point_id="kp_pre",
        stability=12.0,
        difficulty=prereq_difficulty,
        last_review_at=now - 3 * 86400.0,
        next_review_at=now + 2 * 86400.0,
        review_count=3,
        scheduled_after_failure=False,
    )
    return LearningProgress(
        path_id="path_v121",
        book_id="book_v121",
        topic_name="Linear Algebra",
        modules=[mod],
        mastery_levels={"kp_pre": 0.92, "kp_top": 0.85},
        delayed_recall_verified_kps=["kp_pre"],
        repetition_states={"kp_pre": rep_pre},
        quiz_attempts=[
            QuizAttempt(
                question_id="q_pre_1",
                knowledge_point_id="kp_pre",
                is_correct=True,
                timestamp=now - 6 * 86400.0,
            ),
            QuizAttempt(
                question_id="q_pre_2",
                knowledge_point_id="kp_pre",
                is_correct=True,
                timestamp=now - 3 * 86400.0,
            ),
        ],
    )


def test_zpd_assisted_pass_blocks_fire_credit_while_independent_pass_credits(tmp_path: Path) -> None:
    now = 1_750_000_000.0
    progress = _build_two_node_progress(now=now, prereq_difficulty=0.3)
    scheduler = SpacedRepetitionScheduler(desired_retention=0.90)
    svc = LearningService(store=LearningStore(tmp_path / "learning"))

    assisted_ev = LearningEvidence(
        evidence_id="ev_assisted",
        question_id="q_comp_1",
        knowledge_point_id="kp_top",
        timestamp=now,
        source="quiz",
        assessment_type="quiz",
        result="correct",
        quality=1.0,
        hints_used=1,
        learner_answer="42",
        visual_context={"assisted": True, "zpd_attempt_kind": "assisted_pass"},
    )
    progress.learning_evidence.append(assisted_ev)
    credited_assisted = svc._propagate_mastery_fire_credit(
        progress,
        source_kp_id="kp_top",
        source_question_id="q_comp_1",
        scheduler=scheduler,
        now=now,
        source_evidence=assisted_ev,
    )
    assert credited_assisted == []
    assert progress.repetition_states["kp_pre"].last_fire_credit_at is None

    independent_ev = LearningEvidence(
        evidence_id="ev_indep",
        question_id="q_comp_2",
        knowledge_point_id="kp_top",
        timestamp=now + 60.0,
        source="quiz",
        assessment_type="quiz",
        result="correct",
        quality=1.0,
        hints_used=0,
        learner_answer="x = 3",
        visual_context={"independent": True},
    )
    progress.learning_evidence.append(independent_ev)
    credited_indep = svc._propagate_mastery_fire_credit(
        progress,
        source_kp_id="kp_top",
        source_question_id="q_comp_2",
        scheduler=scheduler,
        now=now + 60.0,
        source_evidence=independent_ev,
    )
    assert "kp_pre" in credited_indep
    assert progress.repetition_states["kp_pre"].last_fire_credit_at == now + 60.0


def test_practiced_assisted_blocked_from_domino_suppression() -> None:
    now = 1_750_000_000.0
    prereq_map = {"c_top": ["p1", "p2"]}

    p1 = DueReviewCard(
        kc_id="p1",
        mastery_tier="verified_mastered",
        review_count=3,
        last_review_at=now - 5 * 86400.0,
        stability=10.0,
        difficulty=0.3,
        due_at=now - 3600.0,
    )
    p2 = DueReviewCard(
        kc_id="p2",
        mastery_tier="verified_mastered",
        review_count=3,
        last_review_at=now - 5 * 86400.0,
        stability=10.0,
        difficulty=0.3,
        due_at=now - 3600.0,
    )
    c_assisted = DueReviewCard(
        kc_id="c_top",
        mastery_tier="practiced_assisted",
        review_count=1,
        last_review_at=now - 4 * 86400.0,
        stability=8.0,
        difficulty=0.3,
        due_at=now - 3600.0,
    )

    res_assisted = DailyBudgetAllocator.compute_domino_compression(
        [p1, p2, c_assisted],
        prerequisite_map=prereq_map,
        now=now,
        max_items=3,
    )
    assert res_assisted["selected_domino_cards"] == []
    assert res_assisted["suppressed_kc_ids"] == set()

    # Even if c_top is verified_mastered, a practiced_assisted prerequisite cannot be suppressed.
    p1_assisted = p1.model_copy(update={"mastery_tier": "practiced_assisted"})
    c_verified = c_assisted.model_copy(update={"mastery_tier": "verified_mastered"})
    res_prereq_protected = DailyBudgetAllocator.compute_domino_compression(
        [p1_assisted, p2, c_verified],
        prerequisite_map=prereq_map,
        now=now,
        max_items=3,
    )
    assert "p1" not in res_prereq_protected["suppressed_kc_ids"]
    assert "p1" in res_prereq_protected["protected_high_risk_prereqs"]


def test_step_scaffold_matrix_and_formula_blank_deterministic_grading() -> None:
    # Matrix blank serializer output vs equivalent matrix with simplified fraction
    res_mat = _grade_step_answer(
        expected_answer=r"\begin{pmatrix}1 & 0 \\ 0 & 2\end{pmatrix}",
        user_answer=r"A = \begin{bmatrix}1 & 0 \\ 0 & 4/2\end{bmatrix}",
        answer_type="symbolic",
        options=[],
        distractor_misconceptions={},
        step_checker="",
        kc_default_checker="",
        kc_default_plugin="",
        subject_id="u_linalg",
        prompt_zh="填空矩阵",
        language="zh",
    )
    assert res_mat.is_correct is True
    assert res_mat.grading_tier == "sympy_matrix"

    # Unfilled blank '?' must fail
    res_incomplete = _grade_step_answer(
        expected_answer=r"\begin{bmatrix}1 & 0 \\ 0 & 2\end{bmatrix}",
        user_answer=r"\begin{bmatrix}1 & ? \\ 0 & 2\end{bmatrix}",
        answer_type="symbolic",
        options=[],
        distractor_misconceptions={},
        step_checker="",
        kc_default_checker="",
        kc_default_plugin="",
        subject_id="u_linalg",
        prompt_zh="填空矩阵",
        language="zh",
    )
    assert res_incomplete.is_correct is False
    assert res_incomplete.grading_tier == "sympy_matrix"

    # Formula-blank serializer label prefix `P(B|A) = 1/3` vs expected `1/3`
    res_formula = _grade_step_answer(
        expected_answer="1/3",
        user_answer="P(B|A) = 1/3",
        answer_type="symbolic",
        options=[],
        distractor_misconceptions={},
        step_checker="",
        kc_default_checker="",
        kc_default_plugin="",
        subject_id="u_prob",
        prompt_zh="求条件概率",
        language="zh",
    )
    assert res_formula.is_correct is True

    # Arithmetic LHS `x + 1 = 3` must NOT be falsely stripped to match bare `3`
    res_arith = _grade_step_answer(
        expected_answer="3",
        user_answer="x + 1 = 3",
        answer_type="symbolic",
        options=[],
        distractor_misconceptions={},
        step_checker="",
        kc_default_checker="",
        kc_default_plugin="",
        subject_id="h_math",
        prompt_zh="求值",
        language="zh",
    )
    assert res_arith.is_correct is False


def test_step_scaffold_l2_fire_circuit_breaker_and_exam_variants_on_completion() -> None:
    now = 1_750_000_000.0
    runtime = StepScaffoldRuntime()

    # 1. High-difficulty prerequisite (D10 = 8.5 -> d_norm >= 0.65) MUST be blocked by FIRe speed<1 breaker
    progress_hard = _build_two_node_progress(now=now, prereq_difficulty=8.5)
    spec = StepScaffoldProblemSpec(
        problem_id="prob_v121_1",
        atlas_kc_id="kp_top",
        subject_id="u_linalg",
        stem_zh="求特征值",
        final_answer="2",
        steps=[
            ProblemStepSpec(
                step_id="s1",
                step_index=1,
                kc_id="kp_top",
                prompt_zh="求特征值",
                action_zh="令特征多项式为零",
                why_zh="特征值满足 det(A - λI) = 0",
                answer_type="numeric",
                expected_answer="2",
                hints=[
                    StepHintLevel(level=1, kind="text_hint", prompt_zh="写出特征方程"),
                    StepHintLevel(level=2, kind="sub_scaffold", prompt_zh="常数项是多少", sub_expected="2"),
                    StepHintLevel(level=3, kind="worked_step", prompt_zh="解得 λ=2"),
                ],
            )
        ],
    )
    state = StepScaffoldSessionState(
        session_id="sess_v121_hard",
        path_id="path_v121",
        atlas_kc_id="kp_top",
        subject_id="u_linalg",
        problem_id=spec.problem_id,
        mode="L2",
        phase="p5_l2_transfer",
        completed=True,
        independent_pass=True,
        completed_step_ids=["s1"],
    )
    credited_hard, _ = runtime._apply_l2_fire_credit(
        progress=progress_hard,
        state=state,
        spec=spec,
        target_kc_id="kp_top",
        now=now,
    )
    assert credited_hard == []

    # 2. Normal-difficulty mastered prerequisite gets FIRe credit AND full submit attaches exam_variants
    progress_ok = _build_two_node_progress(now=now, prereq_difficulty=0.3)
    state_live = StepScaffoldSessionState(
        session_id="sess_v121_live",
        path_id="path_v121",
        atlas_kc_id="kp_top",
        subject_id="u_linalg",
        problem_id=spec.problem_id,
        mode="L2",
        phase="p5_l2_transfer",
    )
    progress_ok.step_scaffold_sessions[state_live.session_id] = state_live
    runtime._sessions[state_live.session_id] = (state_live, spec, {"kc": None})
    submit_res = runtime.submit_step(
        session_id=state_live.session_id,
        step_id="s1",
        answer="2",
        confidence="certain",
        language="zh",
        progress=progress_ok,
        now=now,
    )
    assert submit_res["session_completed"] is True
    assert "kp_pre" in submit_res["fire_credited_kp_ids"]
    variants_deck = submit_res.get("exam_variants")
    assert isinstance(variants_deck, dict)
    assert len(variants_deck.get("variants") or []) == 3


def test_initialize_practice_tables_and_fsrs_operation_routes(tmp_path: Path) -> None:
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore

    db_path = tmp_path / "chat_history.db"
    store = SQLiteSessionStore(db_path=db_path)
    conn = sqlite3.connect(db_path)
    try:
        initialize_practice(conn)
        tables = {
            r[0]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        assert "practice_fsrs_remedy_batches" in tables
        assert "practice_fsrs_remedy_items" in tables
    finally:
        conn.close()
    _ = store

    app = FastAPI()
    app.include_router(closed_loop_router, prefix="/api/question-notebook/practice")
    client = TestClient(app)

    fake_store = SimpleNamespace(db_path=str(db_path))
    with (
        patch(
            "deeptutor.api.routers.practice.closed_loop_routes.get_sqlite_session_store",
            return_value=fake_store,
        ),
        patch(
            "deeptutor.multi_user.learning_access.assigned_reading_material_ids",
            return_value=None,
        ),
        patch(
            "deeptutor.services.practice.scheduler._study_target_path",
            return_value=tmp_path / "study_target.json",
        ),
    ):
        r_prof = client.get("/api/question-notebook/practice/fsrs-profile")
        assert r_prof.status_code == 200
        body = r_prof.json()
        assert isinstance(body.get("easy_days"), dict)
        assert isinstance(body.get("hard_misuse_drift"), dict)

        r_easy = client.post(
            "/api/question-notebook/practice/fsrs-profile/easy-days",
            json={"weekday_weights": [1.0, 1.0, 1.0, 1.0, 1.0, 0.5, 0.5], "apply_now": True, "dry_run": True},
        )
        assert r_easy.status_code == 200
        assert r_easy.json()["ok"] is True
        assert r_easy.json()["easy_days"]["active"] is True

        r_break = client.post(
            "/api/question-notebook/practice/fsrs-profile/schedule-break",
            json={"break_days": 3, "spread_days": 5, "dry_run": True},
        )
        assert r_break.status_code == 200
        assert r_break.json()["ok"] is True

        r_disp = client.post(
            "/api/question-notebook/practice/fsrs-profile/disperse-siblings",
            json={"dry_run": True},
        )
        assert r_disp.status_code == 200
        assert r_disp.json()["ok"] is True

        now = time.time()
        r_rem = client.post(
            "/api/question-notebook/practice/fsrs-profile/hard-remedy",
            json={"start_ts": now - 86400, "end_ts": now, "dry_run": True},
        )
        assert r_rem.status_code == 200
        assert r_rem.json()["ok"] is True

        r_undo = client.post(
            "/api/question-notebook/practice/fsrs-profile/hard-remedy/undo",
            json={},
        )
        assert r_undo.status_code == 200


@pytest.mark.asyncio
async def test_l3_scanned_prefetch_page_window_feynman_and_followup_recovery(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    kb_dir = tmp_path / "scan_kb"
    raw = kb_dir / "raw"
    raw.mkdir(parents=True, exist_ok=True)
    pdf_path = raw / "book.pdf"
    pdf = PdfFixture()
    for pno in range(1, 6):
        img_path = tmp_path / f"p{pno}.png"
        im = Image.new("RGB", (400, 600), (245, 245, 240))
        ImageDraw.Draw(im).text((30, 30), f"Page {pno}", fill=(20, 20, 20))
        im.save(img_path)
        page = pdf.add_page()
        page.image((0, 0, 595, 842), filename=str(img_path))
    pdf.save(pdf_path)
    pdf.close()

    monkeypatch.setattr(
        "deeptutor.multi_user.knowledge_access.resolve_for_rag",
        lambda name: SimpleNamespace(base_dir=tmp_path, name=name),
    )
    monkeypatch.setattr(
        "deeptutor.reading.vision_ocr.lookup_cached_page_ocr",
        lambda *_a, **_kw: None,
    )

    pipeline = SimpleNamespace(
        language="zh",
        binding="siliconflow",
        model="deepseek-ai/DeepSeek-V4.1-Flash",
        llm_config=SimpleNamespace(metadata={"capabilities": {"vision": True}}),
    )
    redirect = {
        "toc_status": "matched",
        "next_tool_call": {
            "tool": "kb_files",
            "action": "read_pages",
            "kb_name": "scan_kb",
            "source_path": "book.pdf",
            "start_page": 4,
            "end_page": 5,
            "include_page_images": True,
        },
    }

    # 1. Out-of-scope page_window=(1, 2) strictly blocks prefetching pages 4..5
    ctx_scoped = UnifiedContext(user_message="解释条件概率", session_id="s1")
    out_of_scope = await _prefetch_scanned_redirect_pages(
        pipeline,
        kb_name="scan_kb",
        query="解释条件概率",
        redirect=redirect,
        scope_args={"scope": "section", "page_from": 1, "page_to": 2},
        context=ctx_scoped,
    )
    assert out_of_scope is None

    # 2. feynman_invite warm-up turn must NEVER attach raw scanned page images
    ctx_feynman = UnifiedContext(
        user_message="怎么理解条件概率",
        session_id="s2",
        metadata={"pedagogy_stage": "feynman_invite"},
    )
    res_feynman = await _prefetch_scanned_redirect_pages(
        pipeline,
        kb_name="scan_kb",
        query="怎么理解条件概率",
        redirect=redirect,
        scope_args={},
        context=ctx_feynman,
    )
    assert res_feynman is None
    assert not ctx_feynman.extension("kb_lookup").get("transient_model_messages")

    # 3. data_saver_mode skips raw image auto-prefetch
    ctx_saver = UnifiedContext(
        user_message="怎么理解条件概率",
        session_id="s3",
        metadata={"data_saver_mode": True},
    )
    res_saver = await _prefetch_scanned_redirect_pages(
        pipeline,
        kb_name="scan_kb",
        query="怎么理解条件概率",
        redirect=redirect,
        scope_args={},
        context=ctx_saver,
    )
    assert res_saver is None

    # 4. Follow-up "请直接讲解。" recovers the prior substantive topic query from history
    ctx_followup = UnifiedContext(
        user_message="请直接讲解。",
        session_id="s4",
        conversation_history=[
            {"role": "user", "content": "怎么理解条件概率"},
            {"role": "assistant", "content": "先说说你的直觉？"},
        ],
    )
    assert _resolve_followup_seed_query("请直接讲解。", ctx_followup) == "怎么理解条件概率"


def test_vision_capability_unified_and_transient_prefix_preserved() -> None:
    from deeptutor.agents.loop.pipeline import _pipeline_supports_vision

    cfg = LLMConfig(
        binding="siliconflow",
        model="deepseek-ai/DeepSeek-V4.1-Flash",
        api_key="test-key",
    )
    client = LLMClient(cfg)
    assert client.supports_multimodal_images() is True

    pipe_flash = SimpleNamespace(
        binding="siliconflow",
        model="deepseek-ai/DeepSeek-V4.1-Flash",
        llm_config=cfg,
    )
    assert _pipeline_supports_vision(pipe_flash) is True

    with (
        patch("deeptutor.services.llm.config.get_scoped_llm_config", return_value=None),
        patch("deeptutor.services.llm.client.get_llm_client", return_value=client),
    ):
        assert primary_llm_supports_vision_strict() is True

    # Text-only DeepSeek-V3 must be rejected identically on both pipeline & vision bridge
    pipe_v3 = SimpleNamespace(
        binding="siliconflow",
        model="Pro/deepseek-ai/DeepSeek-V3",
        llm_config=LLMConfig(binding="siliconflow", model="Pro/deepseek-ai/DeepSeek-V3", api_key="k"),
    )
    assert _pipeline_supports_vision(pipe_v3) is False

    # Transient eviction prefers dropping older non-seed tool images before `_after_turn_seed`
    seed_msg = {
        "role": "user",
        "content": [
            {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,S1"}},
            {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,S2"}},
        ],
        "_after_turn_seed": True,
    }
    tool_old = {
        "role": "user",
        "content": [
            {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,T1"}},
            {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,T2"}},
        ],
        "_after_tool_call_id": "tc1",
    }
    tool_new = {
        "role": "user",
        "content": [
            {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,T3"}},
            {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,T4"}},
        ],
        "_after_tool_call_id": "tc2",
    }
    transient = [seed_msg, tool_old]
    extend_transient_model_messages(transient, [tool_new], max_images=4)
    assert seed_msg in transient
    assert tool_new in transient
    assert tool_old not in transient


def test_export_privacy_path_scrub_and_markdown_csv_base64_strip() -> None:
    tiny_b64 = "data:image/png;base64," + ("A" * 40)
    rows = [
        {
            "id": 1,
            "sync_key": "sk_priv_1",
            "question": f"见图 ![题图]({tiny_b64}) 来自 C:\\Users\\alice\\Desktop\\secret_exam.pdf",
            "options": {"A": "来自 /Users/bob/docs/ans.txt"},
            "correct_answer": "A",
            "explanation": f"参考 C:\\Users\\alice\\AppData\\Local\\Lucern\\notes.md {tiny_b64}",
            "kc_tag": "u_prob.c1",
            "citation": "C:\\Users\\alice\\Desktop\\secret_exam.pdf · p.12",
            "lapses": 0,
        }
    ]

    md = build_markdown_export(rows)
    assert "C:\\Users\\alice" not in md
    assert "/Users/bob" not in md
    assert "data:image/png;base64," not in md
    assert "secret_exam.pdf" in md
    assert "[题图]" in md

    csv_out = build_csv_export(rows)
    assert "C:\\Users\\alice" not in csv_out
    assert "/Users/bob" not in csv_out
    assert "data:image/png;base64," not in csv_out
    assert "secret_exam.pdf" in csv_out

    apkg_bytes = build_apkg_bytes(rows)
    with zipfile.ZipFile(io.BytesIO(apkg_bytes), "r") as zf:
        anki_bytes = zf.read("collection.anki2")
    assert b"C:\\Users\\alice" not in anki_bytes
    assert b"/Users/bob" not in anki_bytes
    assert b"secret_exam.pdf" in anki_bytes
