"""Targeted tests for M8-STEM adaptive placement, DetourStack, schema projection & C3 wiring."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
import math
from pathlib import Path
import sqlite3
import tempfile

from fastapi.testclient import TestClient

from deeptutor.api.routers.mastery_path import router as mastery_router
from deeptutor.capabilities.mastery.pipeline import MasteryLoopPipeline
from deeptutor.capabilities.mastery.tools import (
    MasteryGradeTool,
    MasteryQuizTool,
    MasteryStatusTool,
)
from deeptutor.core.context import UnifiedContext
from deeptutor.learning.models import (
    KnowledgePoint,
    KnowledgeType,
    LearningEvidence,
    LearningModule,
    LearningProgress,
    PendingQuestion,
)
from deeptutor.learning.objective_relations import validate_objective_relations
from deeptutor.learning.policy import (
    is_assessed_mastered,
    learning_stage,
    mastery_source,
    next_objective,
    resolve_active_objective,
)
from deeptutor.learning.service import LearningService, pop_detour_frame, push_detour_frame
from deeptutor.learning.stem_placement import (
    answer_placement_item,
    commit_placement_session,
    materialize_placement_progress,
    select_next_kc,
    should_stop_placement,
    start_placement_session,
)
from deeptutor.learning.storage import LearningStore
from deeptutor.services.cognition.pedagogy_policy import (
    ContextOverrideSignal,
    compile_interaction_policy,
)
from deeptutor.services.cognition.schema import (
    ensure_cognition_schema,
    project_stem_atlas_to_cognition,
)
from deeptutor.services.cognition.topic_mastery import (
    compute_query_lexical_delta,
    estimate_topic_mastery,
)
from deeptutor.services.diagnostics.sqlite_preflight import SUPPORTED_STORE_VERSIONS
from deeptutor.services.practice.encoding_ladder import (
    ensure_encoding_ladder_tables,
    start_encoding_ladder,
)
from deeptutor.services.settings.cognitive_profile import (
    EffectiveLearningProfile,
    UnifiedLearningProfile,
)


@dataclass
class _FakeSubject:
    subject_id: str
    name_zh: str
    name_en: str = ""


@dataclass
class _FakeKC:
    atlas_kc_id: str
    subject_id: str
    module_id: str
    grade_band: str
    name_zh: str
    kp_type: str = "concept"
    prerequisite_ids: tuple[str, ...] = ()
    placement_anchor: bool = False
    diagnostic_template_id: str = ""
    verifier_plugin: str = "sympy_equiv"


class _FakeAtlasRegistry:
    def __init__(self) -> None:
        self.subjects = {
            "calculus_1": _FakeSubject("calculus_1", "微积分 I", "Calculus I"),
            "hs_math": _FakeSubject("hs_math", "高中数学", "High School Math"),
        }
        self.kcs: dict[str, _FakeKC] = {
            # External prerequisites (hs_math)
            "hs.alg.factor": _FakeKC(
                "hs.alg.factor",
                "hs_math",
                "hs_alg",
                "high_school",
                "因式分解",
                kp_type="procedure",
                placement_anchor=True,
            ),
            "hs.func.domain": _FakeKC(
                "hs.func.domain",
                "hs_math",
                "hs_func",
                "high_school",
                "函数定义域",
                prerequisite_ids=("hs.alg.factor",),
                placement_anchor=True,
            ),
            "hs.trig.unit_circle": _FakeKC(
                "hs.trig.unit_circle",
                "hs_math",
                "hs_trig",
                "high_school",
                "单位圆与三角函数",
                placement_anchor=True,
            ),
            # Target subject KCs (calculus_1)
            "calc.lim.intuition": _FakeKC(
                "calc.lim.intuition",
                "calculus_1",
                "M1",
                "undergrad",
                "极限直觉",
                prerequisite_ids=("hs.func.domain", "hs.trig.unit_circle"),
                placement_anchor=True,
            ),
            "calc.lim.eval": _FakeKC(
                "calc.lim.eval",
                "calculus_1",
                "M1",
                "undergrad",
                "极限计算",
                kp_type="procedure",
                prerequisite_ids=("calc.lim.intuition", "hs.alg.factor"),
            ),
            "calc.lim.epsilon_delta": _FakeKC(
                "calc.lim.epsilon_delta",
                "calculus_1",
                "M1",
                "undergrad",
                "ε-δ严格定义",
                prerequisite_ids=("calc.lim.eval",),
            ),
            "calc.der.def": _FakeKC(
                "calc.der.def",
                "calculus_1",
                "M2",
                "undergrad",
                "导数定义",
                prerequisite_ids=("calc.lim.eval",),
                placement_anchor=True,
            ),
            "calc.der.chain": _FakeKC(
                "calc.der.chain",
                "calculus_1",
                "M2",
                "undergrad",
                "链式法则",
                kp_type="procedure",
                prerequisite_ids=("calc.der.def",),
            ),
            "calc.der.implicit": _FakeKC(
                "calc.der.implicit",
                "calculus_1",
                "M2",
                "undergrad",
                "隐函数求导",
                kp_type="procedure",
                prerequisite_ids=("calc.der.chain",),
            ),
            "calc.app.mvt": _FakeKC(
                "calc.app.mvt",
                "calculus_1",
                "M3",
                "undergrad",
                "中值定理",
                prerequisite_ids=("calc.der.def",),
            ),
            "calc.app.lhopital": _FakeKC(
                "calc.app.lhopital",
                "calculus_1",
                "M3",
                "undergrad",
                "洛必达法则",
                kp_type="procedure",
                prerequisite_ids=("calc.app.mvt", "calc.lim.eval"),
            ),
            "calc.int.antideriv": _FakeKC(
                "calc.int.antideriv",
                "calculus_1",
                "M4",
                "undergrad",
                "原函数与不定积分",
                kp_type="procedure",
                prerequisite_ids=("calc.der.chain",),
            ),
        }

    def get_subject(self, subject_id: str) -> _FakeSubject:
        if subject_id not in self.subjects:
            raise KeyError(subject_id)
        return self.subjects[subject_id]

    def get_kc(self, kc_id: str) -> _FakeKC:
        if kc_id not in self.kcs:
            raise KeyError(kc_id)
        return self.kcs[kc_id]

    def iter_subject_kcs(self, subject_id: str) -> list[_FakeKC]:
        return [kc for kc in self.kcs.values() if kc.subject_id == subject_id]

    def get_external_prereqs(self, subject_id: str, max_hops: int = 2) -> list[_FakeKC]:
        target = {kc.atlas_kc_id for kc in self.iter_subject_kcs(subject_id)}
        ext: list[_FakeKC] = []
        seen: set[str] = set()
        frontier = list(target)
        for _ in range(max_hops):
            nxt: list[str] = []
            for kid in frontier:
                for pid in self.kcs[kid].prerequisite_ids:
                    if pid not in target and pid not in seen:
                        seen.add(pid)
                        ext.append(self.kcs[pid])
                        nxt.append(pid)
            frontier = nxt
        return ext

    def render_diagnostic_item(self, template_id: str, seed: int = 0) -> dict[str, object]:
        kc_id = str(template_id).removeprefix("diag.")
        kc = self.kcs[kc_id]
        return {
            "atlas_kc_id": kc_id,
            "prompt_zh": f"Check {kc.name_zh} ({seed})",
            "question_type": "choice",
            "options": {"A": "42", "B": "0"},
            "correct_answer": "A",
            "distractor_misconceptions": {"B": "MISC_SIGN_ERROR"},
            "template_id": template_id,
        }

    def render_visualizer_template(self, *args, **kwargs):  # pragma: no cover
        return None

    def iter_edges(self):
        for kc in self.kcs.values():
            for pid in kc.prerequisite_ids:
                yield (pid, kc.atlas_kc_id)

    def get_reverse_prereqs(self, kc_id: str) -> list[str]:
        return [kc.atlas_kc_id for kc in self.kcs.values() if kc_id in kc.prerequisite_ids]


def test_placement_log_odds_propagation_and_early_stop_anchor_guard(tmp_path: Path) -> None:
    reg = _FakeAtlasRegistry()
    session, first_item = start_placement_session(
        "calculus_1",
        registry=reg,
        store_dir=tmp_path,
    )
    assert first_item is not None
    assert not session.completed

    # Verify exact Log-Odds ancestor decay spec check: 0.50 -> 0.818 (q) -> 0.727 (d=1) -> 0.654 (d=2)
    session_num, _ = start_placement_session("calculus_1", registry=reg, store_dir=tmp_path)
    session_num.current_item = reg.render_diagnostic_item("diag.calc.lim.epsilon_delta", seed=1)
    answer_placement_item(
        session_num,
        user_answer="A",
        registry=reg,
        store_dir=tmp_path,
    )
    assert math.isclose(session_num.posteriors["calc.lim.epsilon_delta"], 0.818, abs_tol=0.005)
    assert math.isclose(session_num.posteriors["calc.lim.eval"], 0.727, abs_tol=0.005)
    assert math.isclose(session_num.posteriors["calc.lim.intuition"], 0.654, abs_tol=0.005)

    # Early convergence at Q8-9 MUST require >= 2 tested external prereq anchors (Patch #15)
    session.asked_kc_ids = [
        "calc.lim.intuition",
        "calc.lim.eval",
        "calc.lim.epsilon_delta",
        "calc.der.def",
        "calc.der.chain",
        "calc.der.implicit",
        "calc.app.mvt",
        "calc.app.lhopital",
    ]
    for kid in session.all_kc_ids:
        session.posteriors[kid] = 0.90  # low entropy everywhere
    # Only 0 external prereqs asked so far -> must NOT early-stop at Q8
    assert not should_stop_placement(session)

    # With 1 external prereq asked -> still False
    session.asked_kc_ids[0] = "hs.func.domain"
    assert not should_stop_placement(session)

    # With 2 external prereqs asked -> may early-stop at Q8
    session.asked_kc_ids[1] = "hs.alg.factor"
    assert should_stop_placement(session)

    # And next_kc at >= 15 always stops
    session.asked_kc_ids = list(session.all_kc_ids)[:15]
    while len(session.asked_kc_ids) < 15:
        session.asked_kc_ids.append(f"extra_{len(session.asked_kc_ids)}")
    assert should_stop_placement(session)
    assert select_next_kc(session) is None or should_stop_placement(session)


def test_placement_m0_acyclicity_provenance_and_zero_base_fast_start(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "dt_data"))
    reg = _FakeAtlasRegistry()
    # 1. Placement with some weak external prereqs and tested-out early target KCs
    session, _ = start_placement_session("calculus_1", registry=reg, store_dir=tmp_path)
    session.posteriors["hs.alg.factor"] = 0.20
    session.posteriors["hs.func.domain"] = 0.25
    session.posteriors["hs.trig.unit_circle"] = 0.88  # strong -> excluded from M0
    session.posteriors["calc.lim.intuition"] = 0.89
    session.direct_results["calc.lim.intuition"] = True
    session.posteriors["calc.lim.eval"] = 0.86  # inferred ancestor -> placement provenance

    store = LearningStore(root=tmp_path / "learn")
    progress = commit_placement_session(
        session,
        book_id="calc_placed",
        registry=reg,
        learning_store=store,
        store_dir=tmp_path,
    )
    assert progress.placement_completed is True
    assert progress.atlas_subject_id == "calculus_1"
    assert progress.modules[0].id == "calculus_1.m0"
    assert progress.modules[0].order == 0
    m0_kcs = [kp.atlas_kc_id for kp in progress.modules[0].knowledge_points]
    assert "hs.alg.factor" in m0_kcs
    assert "hs.func.domain" in m0_kcs
    assert "hs.trig.unit_circle" not in m0_kcs
    assert len(m0_kcs) <= 6

    # Must be strictly acyclic (passes validate_objective_relations without raising)
    validate_objective_relations(progress.modules, [])

    # Provenance of tested-out target KCs MUST be "placement", never "system"
    kp_by_id = {kp.id: kp for mod in progress.modules for kp in mod.knowledge_points}
    assert mastery_source(progress, kp_by_id["calc.lim.intuition"]) == "placement"
    assert mastery_source(progress, kp_by_id["calc.lim.eval"]) == "placement"
    assert not is_assessed_mastered(progress, kp_by_id["calc.lim.intuition"])

    # 2. zero_base_fast_start=True one-click start
    fast_session, fast_item = start_placement_session(
        "calculus_1",
        registry=reg,
        zero_base_fast_start=True,
        store_dir=tmp_path,
    )
    assert fast_session.completed is True
    assert fast_item is None
    fast_prog = materialize_placement_progress(
        fast_session,
        book_id="calc_fast",
        registry=reg,
        zero_base_fast_start=True,
    )
    assert fast_prog.placement_completed is True
    assert fast_prog.placement_test_outs == {}
    assert fast_prog.modules[0].id == "calculus_1.m0"
    validate_objective_relations(fast_prog.modules, [])


def test_detour_stack_policy_pipeline_and_decay_guard(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "dt_data"))
    store = LearningStore(root=tmp_path / "learn")
    service = LearningService(store)
    kp1 = KnowledgePoint(
        id="kp_lim",
        name="极限计算",
        type=KnowledgeType.PROCEDURE,
        module_id="M1",
        atlas_kc_id="calc.lim.eval",
        atlas_prerequisite_ids=["hs.alg.factor"],
    )
    kp2 = KnowledgePoint(
        id="kp_der",
        name="导数定义",
        type=KnowledgeType.CONCEPT,
        module_id="M2",
    )
    progress = LearningProgress(
        book_id="detour_book",
        name="Calculus",
        modules=[
            LearningModule(id="M1", name="Limits", order=1, knowledge_points=[kp1]),
            LearningModule(id="M2", name="Derivatives", order=2, knowledge_points=[kp2]),
        ],
        mastery_levels={"kp_lim": 0.95},
        quiz_attempts=[],
    )
    # 1. review_decay_warnings >= 2 revokes assessed mastery
    progress.review_decay_warnings["kp_lim"] = 2
    assert not is_assessed_mastered(progress, kp1)
    progress.review_decay_warnings["kp_lim"] = 0
    assert is_assessed_mastered(progress, kp1)

    # 2. learning_stage ignores fire_implicit evidence
    progress.learning_evidence.append(
        LearningEvidence(
            knowledge_point_id="kp_der",
            assessment_type="quiz",
            result="correct",
            source="fire_implicit",
            hints_used=0,
        )
    )
    assert learning_stage(progress, "kp_der") == "not_yet_covered"

    # 3. Push DetourStack frames with depth<=2, dedup, and 24h cooldown
    t0 = 1_700_000_000.0
    f1 = push_detour_frame(
        progress,
        parent_kp_id="kp_der",
        target_atlas_kc_id="hs.alg.factor",
        target_name_zh="因式分解",
        trigger_misconception_code="FACTOR_ERR",
        now=t0,
    )
    assert f1 is not None and f1.depth == 1
    # Duplicate push rejected
    assert (
        push_detour_frame(
            progress,
            parent_kp_id="kp_der",
            target_atlas_kc_id="hs.alg.factor",
            now=t0 + 1,
        )
        is None
    )
    f2 = push_detour_frame(
        progress,
        parent_kp_id=f"detour:{f1.detour_id}:{f1.target_atlas_kc_id}",
        target_atlas_kc_id="hs.arith.gcd",
        target_name_zh="公因式提取",
        now=t0 + 2,
    )
    assert f2 is not None and f2.depth == 2
    # Depth > 2 rejected
    assert (
        push_detour_frame(
            progress,
            parent_kp_id="kp_der",
            target_atlas_kc_id="hs.arith.frac",
            now=t0 + 3,
        )
        is None
    )

    step = next_objective(progress)
    assert step.action == "detour_patch"
    assert step.detour_depth == 2
    assert step.knowledge_point_id == f"detour:{f2.detour_id}:hs.arith.gcd"
    virtual_kp, mod_id, _ = resolve_active_objective(progress, step.knowledge_point_id)
    assert virtual_kp is not None and virtual_kp.atlas_kc_id == "hs.arith.gcd"
    assert mod_id == f"detour_mod:{f2.detour_id}"

    # MasteryLoopPipeline.prepare_model_request MUST NOT raise LessonUnavailable on virtual detour ID
    monkeypatch.setattr("deeptutor.learning.storage.LearningStore", lambda: store)
    store.save(progress)
    pending_detour = PendingQuestion(
        question_id="q_detour_1",
        knowledge_point_id=step.knowledge_point_id,
        module_id="M2",
        prompt="Factor x^2 - 4",
        question_type="short",
        expected_answer="(x-2)(x+2)",
    )
    progress.pending_question = pending_detour
    store.save(progress)
    pipeline = MasteryLoopPipeline.__new__(MasteryLoopPipeline)
    pipeline.llm_config = None
    ctx = UnifiedContext(
        metadata={
            "mastery_path_id": "detour_book",
            "mastery_session_mode": "study",
        }
    )
    out_msgs = asyncio.run(pipeline.prepare_model_request(ctx, None, []))
    assert out_msgs == []

    # Pop top with cooldown -> 24h cooldown blocks immediate re-push
    popped = pop_detour_frame(progress, scope="top", defer_cooldown=True, now=t0 + 10)
    assert len(popped) == 1
    assert (
        push_detour_frame(
            progress,
            parent_kp_id="kp_der",
            target_atlas_kc_id="hs.arith.gcd",
            now=t0 + 100,
        )
        is None
    )
    # After 24h cooldown expires -> allowed again
    assert (
        push_detour_frame(
            progress,
            parent_kp_id="kp_der",
            target_atlas_kc_id="hs.arith.gcd",
            now=t0 + 10 + 86401.0,
        )
        is not None
    )
    service.store.save(progress)
    _, popped_list = service.pop_detour("detour_book", scope="all")
    assert len(popped_list) == 2
    assert len(service.store.load("detour_book").detour_stack) == 0


def test_cognition_projection_preflight_ladder_and_c3_policy(tmp_path: Path) -> None:
    assert SUPPORTED_STORE_VERSIONS["stem_atlas_cognition"] >= 1
    assert SUPPORTED_STORE_VERSIONS["practice_fire_fusion"] >= 1
    assert SUPPORTED_STORE_VERSIONS["encoding_ladder"] >= 2

    reg = _FakeAtlasRegistry()
    db_path = tmp_path / "cognition.db"
    with sqlite3.connect(db_path) as conn:
        conn.execute("PRAGMA foreign_keys = ON")
        ensure_cognition_schema(conn)
        k1, e1 = project_stem_atlas_to_cognition(conn, registry=reg)
        k2, e2 = project_stem_atlas_to_cognition(conn, registry=reg)
        assert k1 == len(reg.kcs)
        assert e1 > 0
        assert (k2, e2) == (k1, e1)
        row_cnt = conn.execute(
            "SELECT COUNT(*) FROM cognitive_kcs WHERE origin_kind='bootstrap'"
        ).fetchone()[0]
        assert row_cnt == len(reg.kcs)

        # Verify idx_cognitive_kcs_slug exists
        idx_names = {
            r[0]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='index' AND tbl_name='cognitive_kcs'"
            ).fetchall()
        }
        assert "idx_cognitive_kcs_slug" in idx_names

        # Seed a weak atlas prerequisite and verify topic_mastery clamps m_base <= 0.30
        conn.execute(
            """INSERT INTO learner_kc_state(
                kc_id, user_id, workspace_id, primary_material_id, bkt_p_known, bkt_p_init,
                verified_attempts, epistemic_tier, updated_at
            ) VALUES (?, 'local', 'default', 'other_mat', 0.18, 0.25, 1, 'learning', 1700000000.0)""",
            ("hs.alg.factor",),
        )
        conn.commit()

    # encoding_ladder migration on legacy table without new columns
    ladder_db = tmp_path / "ladder.db"
    with sqlite3.connect(ladder_db) as lconn:
        lconn.execute(
            """CREATE TABLE practice_encoding_ladders (
                ladder_id TEXT PRIMARY KEY,
                session_id TEXT NOT NULL DEFAULT '',
                turn_id TEXT NOT NULL DEFAULT '',
                path_id TEXT NOT NULL DEFAULT '',
                material_id TEXT NOT NULL DEFAULT '',
                kc_id TEXT NOT NULL DEFAULT '',
                kc_label TEXT NOT NULL DEFAULT '',
                stage TEXT NOT NULL DEFAULT 'completion',
                completion_prompt TEXT NOT NULL,
                completion_expected TEXT NOT NULL,
                completion_hint TEXT NOT NULL DEFAULT '',
                self_explain_prompt TEXT NOT NULL,
                self_explain_expected TEXT NOT NULL,
                independent_prompt TEXT NOT NULL,
                independent_expected TEXT NOT NULL,
                independent_hint TEXT NOT NULL DEFAULT '',
                completion_passed INTEGER NOT NULL DEFAULT 0,
                self_explain_passed INTEGER NOT NULL DEFAULT 0,
                independent_passed INTEGER NOT NULL DEFAULT 0,
                fallback_count INTEGER NOT NULL DEFAULT 0,
                committed_entry_id INTEGER,
                created_at REAL NOT NULL,
                updated_at REAL NOT NULL,
                submission_receipt TEXT NOT NULL DEFAULT '',
                assessment_modality TEXT NOT NULL DEFAULT ''
            )"""
        )
        ensure_encoding_ladder_tables(lconn)
        cols = {
            r[1] for r in lconn.execute("PRAGMA table_info(practice_encoding_ladders)").fetchall()
        }
        assert {"worked_example_json", "atlas_kc_id", "verifier_plugin"} <= cols

    lstate = asyncio.run(
        start_encoding_ladder(
            ladder_db,
            user_prompt="计算 y=sin(3x) 的导数",
            assistant_answer="链式法则：先外层再内层，得到 3cos(3x)。",
            kc_label="链式法则",
            atlas_kc_id="calc.der.chain",
            verifier_plugin="sympy_equiv",
        )
    )
    assert lstate["atlas_kc_id"] == "calc.der.chain"
    assert lstate["verifier_plugin"] == "sympy_equiv"

    # C3 Pedagogy Policy: foundational decoupled ONLY on mastery_path, paper stays suppressed
    pol_mastery = compile_interaction_policy(
        profile=UnifiedLearningProfile(cognitive_band="foundational"),
        context=ContextOverrideSignal(track="mastery_path", material_kind="general"),
    )
    assert pol_mastery.suppress_auto_fsrs_enqueue is False

    pol_general = compile_interaction_policy(
        profile=UnifiedLearningProfile(cognitive_band="foundational"),
        context=ContextOverrideSignal(track="general", material_kind="general"),
    )
    assert pol_general.suppress_auto_fsrs_enqueue is True

    pol_paper = compile_interaction_policy(
        profile=UnifiedLearningProfile(cognitive_band="research_pro"),
        context=ContextOverrideSignal(track="mastery_path", material_kind="paper"),
    )
    assert pol_paper.suppress_auto_fsrs_enqueue is True

    # TopicMastery guards: beginner query always negative, weak prereq clamps <= 0.30, unverified lexical capped <= 0.68
    assert compute_query_lexical_delta("零基础请问什么是\\int_0^1 \\nabla f dx 特征值？") < 0.0
    sig_weak = estimate_topic_mastery(
        db_path,
        material_id="mat_stem",
        user_text="What is limits \\lim_{x\\to 0} eigenvalue?",
        prior_knowledge_text="familiar",
        atlas_kc_id="calc.lim.eval",
        atlas_prereq_ids=("hs.alg.factor",),
    )
    assert "weak_atlas_prereq" in sig_weak.evidence_sources
    assert sig_weak.score <= 0.55

    sig_cap = estimate_topic_mastery(
        None,
        material_id="mat_stem",
        user_text="\\int_0^1 \\partial \\nabla eigenvalue singular value theorem iff",
        prior_knowledge_text="intermediate",
        effective_band="undergrad_exam",
    )
    assert sig_cap.score <= 0.68

    # WorkingBrief caps prereq closure at max_depth=2 and injects compact stem_micro_lesson
    kps = [
        KnowledgePoint(id="k0", name="K0", type=KnowledgeType.CONCEPT, module_id="M1"),
        KnowledgePoint(
            id="k1", name="K1", type=KnowledgeType.CONCEPT, module_id="M1", prerequisite_ids=["k0"]
        ),
        KnowledgePoint(
            id="k2", name="K2", type=KnowledgeType.CONCEPT, module_id="M1", prerequisite_ids=["k1"]
        ),
        KnowledgePoint(
            id="k3",
            name="K3",
            type=KnowledgeType.CONCEPT,
            module_id="M1",
            prerequisite_ids=["k2"],
            atlas_kc_id="calc.der.chain",
        ),
    ]
    prog_brief = LearningProgress(
        book_id="brief_b",
        modules=[LearningModule(id="M1", name="M1", order=1, knowledge_points=kps)],
        mastery_levels={"k0": 0.9, "k1": 0.9, "k2": 0.9},
        qualitative_mastery={"k0": True, "k1": True, "k2": True},
    )
    from deeptutor.learning.policy import map_summary

    raw_payload = {
        "next": next_objective(prog_brief).to_dict(),
        "map": map_summary(prog_brief),
        "learning_stages": {kp.id: "not_yet_covered" for kp in kps},
        "visual_requirements": {},
    }
    brief = MasteryStatusTool._working_brief(raw_payload, prog_brief)
    expanded_ids = {kp["id"] for m in brief["map"]["modules"] for kp in m["knowledge_points"]}
    assert "k3" in expanded_ids and "k2" in expanded_ids and "k1" in expanded_ids
    assert "k0" not in expanded_ids  # depth 3 omitted
    assert brief["stem_micro_lesson"]["active_atlas_kc_id"] == "calc.der.chain"


def test_mastery_router_detour_pop_endpoint(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "dt_data"))
    store = LearningStore(root=tmp_path / "learn")
    kp = KnowledgePoint(id="kp1", name="KP1", type=KnowledgeType.CONCEPT, module_id="M1")
    prog = LearningProgress(
        book_id="api_detour_book",
        modules=[LearningModule(id="M1", name="M1", order=1, knowledge_points=[kp])],
    )
    push_detour_frame(
        prog,
        parent_kp_id="kp1",
        target_atlas_kc_id="hs.alg.factor",
        target_name_zh="因式分解",
    )
    store.save(prog)
    monkeypatch.setattr("deeptutor.api.routers.mastery_path.LearningStore", lambda: store)

    from fastapi import FastAPI

    app = FastAPI()
    app.include_router(mastery_router, prefix="/api/mastery-paths")
    client = TestClient(app)
    resp = client.post(
        "/api/mastery-paths/progress/api_detour_book/detour/pop",
        json={"scope": "top"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["popped_count"] == 1
    assert body["remaining_depth"] == 0
    assert "hs.alg.factor" in body["deferred_atlas_ids"]
    assert body["next_kp_id"] == "kp1"
    assert body["next_kp_name"] == "KP1"


def test_rest_placement_dto_cognition_projection_merge_and_traversal_guard(
    tmp_path: Path, monkeypatch
) -> None:
    from types import SimpleNamespace

    from fastapi import FastAPI

    from deeptutor.learning.models import TopicMetadata, TopicSource, TopicSourceKind
    from deeptutor.learning.stem_placement import (
        _grade_placement_response,
        load_placement_session,
    )
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore

    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "dt_data"))
    store = LearningStore(root=tmp_path / "learn")
    session_store = SQLiteSessionStore(db_path=tmp_path / "app.db")
    monkeypatch.setattr("deeptutor.api.routers.mastery_path.LearningStore", lambda: store)
    monkeypatch.setattr("deeptutor.learning.storage.LearningStore", lambda: store)
    monkeypatch.setattr(
        "deeptutor.services.session.get_sqlite_session_store",
        lambda: session_store,
    )

    # 1. Short-answer placement grading uses dispatch_stem_answer with correct kwargs
    short_item = SimpleNamespace(
        question_type="short",
        prompt_zh="将 10 m/s 换算为 km/h",
        subject_id="j_phys",
        correct_answer="10 m/s",
        verifier_plugin="physics",
        checker="check_si_dimensions",
        distractor_misconceptions={},
    )
    passed_short, misc_short = _grade_placement_response(short_item, "36 km/h")
    assert passed_short is True and misc_short == ""

    # 2. Path traversal session_id rejected directly & over HTTP 400
    import pytest

    with pytest.raises(ValueError):
        load_placement_session("../escape", store_dir=tmp_path)

    app = FastAPI()
    app.include_router(mastery_router, prefix="/api/mastery-paths")
    client = TestClient(app)

    bad_ans = client.post(
        "/api/mastery-paths/stem-atlas/placement/answer",
        json={"session_token": "../../evil", "item_id": "x", "answer": "A"},
    )
    assert bad_ans.status_code == 400
    bad_commit = client.post(
        "/api/mastery-paths/stem-atlas/placement/commit",
        json={"session_token": "../evil", "path_id": "existing_stem_book"},
    )
    assert bad_commit.status_code == 400

    # 3. Full Track 2D DTO round-trip + Cognition SQLite projection (513 KCs, 754 edges)
    r_start = client.post(
        "/api/mastery-paths/stem-atlas/placement/start",
        json={
            "path_id": "dto_roundtrip_book",
            "subject_id": "j_math",
            "zero_base_fast_start": False,
            "language": "zh",
        },
    )
    assert r_start.status_code == 200
    start_body = r_start.json()
    token = start_body["session_token"]
    assert token.startswith("plc_")
    assert start_body["path_id"] == "dto_roundtrip_book"
    assert start_body["question_index"] == 1
    assert start_body["min_questions"] == 10
    assert start_body["max_questions"] == 15
    cur_item = start_body["current_item"]
    assert cur_item and cur_item["item_id"] and cur_item["kc_name"] and cur_item["prompt"]

    r_ans = client.post(
        "/api/mastery-paths/stem-atlas/placement/answer",
        json={
            "session_token": token,
            "item_id": cur_item["item_id"],
            "answer": "A",
            "skipped": False,
            "language": "zh",
        },
    )
    assert r_ans.status_code == 200
    ans_body = r_ans.json()
    assert ans_body["session_token"] == token
    assert ans_body["question_index"] == 2
    assert "last_feedback" in ans_body
    assert "can_commit" in ans_body

    r_commit = client.post(
        "/api/mastery-paths/stem-atlas/placement/commit",
        json={
            "session_token": token,
            "path_id": "dto_roundtrip_book",
            "subject_id": "j_math",
            "language": "zh",
        },
    )
    assert r_commit.status_code == 200
    commit_body = r_commit.json()
    assert commit_body["placement_completed"] is True
    assert commit_body["subject_id"] == "j_math"
    assert isinstance(commit_body["exempted_count"], int)
    assert isinstance(commit_body["m0_prereqs"], list)
    assert commit_body["starting_kp_id"]

    with sqlite3.connect(session_store.db_path) as conn:
        kc_cnt = conn.execute(
            "SELECT COUNT(*) FROM cognitive_kcs WHERE origin_kind='bootstrap'"
        ).fetchone()[0]
        edge_cnt = conn.execute("SELECT COUNT(*) FROM kc_graph_edges").fetchone()[0]
        assert kc_cnt >= 513
        assert edge_cnt >= 754

    # 4. Existing LearningProgress preservation + omitted subject_id + zero_base_fast_start without session_token
    existing_kp = KnowledgePoint(
        id="j_math.m1.k1",
        name="有理数",
        type=KnowledgeType.CONCEPT,
        module_id="j_math.m1",
    )
    existing_prog = LearningProgress(
        book_id="existing_stem_book",
        name="Existing STEM Path",
        atlas_subject_id="h_phys",
        modules=[LearningModule(id="j_math.m1", name="M1", order=1, knowledge_points=[existing_kp])],
        mastery_levels={"j_math.m1.k1": 0.92},
    )
    store.save(existing_prog)
    store.put_topic(
        TopicMetadata(path_id="existing_stem_book", goal="Keep me"),
        [
            TopicSource(
                id="src_keep",
                kind=TopicSourceKind.BOOK,
                source_id="mat_keep",
                label="Physics Book",
            )
        ],
    )

    r_zero = client.post(
        "/api/mastery-paths/stem-atlas/placement/commit",
        json={
            "path_id": "existing_stem_book",
            "zero_base_fast_start": True,
            "language": "zh",
        },
    )
    assert r_zero.status_code == 200
    zero_body = r_zero.json()
    assert zero_body["placement_completed"] is True
    assert zero_body["zero_base_fast_start"] is True
    assert zero_body["subject_id"] == "h_phys"
    merged = store.load("existing_stem_book")
    assert merged is not None
    assert merged.mastery_levels["j_math.m1.k1"] == 0.92
    topic_meta = store.get_topic("existing_stem_book")
    assert topic_meta is not None and len(topic_meta.sources) == 1
    assert topic_meta.sources[0].source_id == "mat_keep"


def test_detour_grade_resume_indirect_cycle_cognition_and_ladder_hydration(
    tmp_path: Path, monkeypatch
) -> None:
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore

    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "dt_data"))
    store = LearningStore(root=tmp_path / "learn")
    session_store = SQLiteSessionStore(db_path=tmp_path / "app.db")
    monkeypatch.setattr("deeptutor.learning.storage.LearningStore", lambda: store)
    monkeypatch.setattr(
        "deeptutor.services.session.sqlite_store.get_sqlite_session_store",
        lambda: session_store,
    )

    service = LearningService(store)
    kp1 = KnowledgePoint(
        id="kp1",
        name="牛顿第二定律",
        type=KnowledgeType.PROCEDURE,
        module_id="M1",
    )
    prog = LearningProgress(
        book_id="detour_e2e_book",
        name="Physics",
        modules=[LearningModule(id="M1", name="M1", order=1, knowledge_points=[kp1])],
    )
    f1 = push_detour_frame(
        prog,
        parent_kp_id="kp1",
        target_atlas_kc_id="j_math.m1.k1",
        target_name_zh="正负数与数轴",
    )
    assert f1 is not None
    # Indirect cycle kp1 -> detour:...:j_math.m1.k1 -> kp1 MUST be rejected
    assert (
        push_detour_frame(
            prog,
            parent_kp_id=f"detour:{f1.detour_id}:{f1.target_atlas_kc_id}",
            target_atlas_kc_id="kp1",
        )
        is None
    )
    store.save(prog)

    vid = f"detour:{f1.detour_id}:{f1.target_atlas_kc_id}"

    quiz_res = asyncio.run(
        MasteryQuizTool().execute(
            _mastery_path_id="detour_e2e_book",
            _mastery_session_mode="study",
            _session_id="sess_detour_1",
            _turn_id="turn_detour_1",
            knowledge_point_id=vid,
            question="数轴上原点左侧表示什么数？",
            question_type="short",
            expected_answer="负数",
        )
    )
    assert quiz_res.success is True, quiz_res.content
    qid = quiz_res.metadata["mastery_quiz"]["question_id"]

    # Resuming a pending detour question MUST succeed
    _, resumed, created = service.register_question(
        "detour_e2e_book",
        None,
        pending_action="resume",
        resume_question_id=qid,
    )
    assert created is False and resumed.interaction_id == qid

    # MasteryGradeTool MUST succeed on detour: virtual objective & write cognitive_evidence_log
    grade_res = asyncio.run(
        MasteryGradeTool().execute(
            _mastery_path_id="detour_e2e_book",
            _mastery_session_mode="study",
            _session_id="sess_detour_1",
            _turn_id="turn_detour_2",
            question_id=qid,
            answer="负数",
        )
    )
    assert grade_res.success is True, grade_res.content
    assert grade_res.metadata["mastery_grade"]["is_correct"] is True
    after_prog = store.load("detour_e2e_book")
    assert after_prog is not None and len(after_prog.detour_stack) == 0

    from deeptutor.learning.atlas.loader import get_atlas_registry

    resolved_targets = ["j_math.m1.k1", *get_atlas_registry().resolve_v2_kc_ids("j_math.m1.k1")]
    placeholders = ",".join("?" for _ in resolved_targets)
    with sqlite3.connect(session_store.db_path) as conn:
        ev_cnt = conn.execute(
            f"SELECT COUNT(*) FROM cognitive_evidence_log WHERE kc_id IN ({placeholders}) AND source_brain = 'mastery_path'",
            resolved_targets,
        ).fetchone()[0]
        assert ev_cnt >= 1

    # Encoding ladder auto-hydrates worked_example_steps from AtlasRegistry
    ladder_db = tmp_path / "auto_ladder.db"
    lstate = asyncio.run(
        start_encoding_ladder(
            ladder_db,
            user_prompt="正负数表示相反意义的量",
            assistant_answer="正数与负数以0为分界。",
            kc_label="正负数",
            atlas_kc_id="j_math.m1.k1",
        )
    )
    assert len(lstate["worked_example_steps"]) >= 3
