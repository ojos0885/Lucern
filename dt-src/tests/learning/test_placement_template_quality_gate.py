"""P0-3 tests: block ``generic`` placement exemption & 3-hop pass propagation."""

from __future__ import annotations

from dataclasses import dataclass
import math
from pathlib import Path
import pytest

from deeptutor.api.routers.mastery_path import (
    _build_placement_summary,
    _topic_payload_from_snapshot,
    _weak_prereq_count,
)
from deeptutor.capabilities.mastery.tools import _subject_context
from deeptutor.learning.atlas import (
    get_atlas_registry,
    render_diagnostic_item,
)
from deeptutor.learning.atlas.diagnostic_templates import get_template_quality
from deeptutor.learning.models import (
    KnowledgePoint,
    KnowledgeType,
    LearningModule,
    LearningProgress,
    MasteryTopic,
    PlacementTestOut,
    QuizAttempt,
    TopicMetadata,
)
from deeptutor.learning.objective_relations import validate_objective_relations
from deeptutor.learning.policy import (
    is_assessed_mastered,
    is_mastered,
    is_valid_placement_test_out,
    learning_stage,
    mastery_source,
    next_objective,
)
from deeptutor.learning.scheduler import FSRSScheduler
from deeptutor.learning.service import LearningService
from deeptutor.learning.stem_placement import (
    TEST_OUT_THRESHOLD,
    answer_placement_item,
    commit_placement_session,
    materialize_placement_progress,
    start_placement_session,
)
from deeptutor.learning.storage import LearningStore


@dataclass
class _MockSubject:
    subject_id: str
    name_zh: str
    name_en: str = ""


@dataclass
class _MockKC:
    atlas_kc_id: str
    subject_id: str
    module_id: str
    grade_band: str
    name_zh: str
    kp_type: str = "procedure"
    prerequisite_ids: tuple[str, ...] = ()
    placement_anchor: bool = False
    diagnostic_template_id: str = ""
    verifier_plugin: str = "math_school"
    template_quality: str | None = None


class _MixedQualityAtlasRegistry:
    """Synthetic registry mixing ``dedicated`` and ``generic`` KCs (with ``atlas_path``)."""

    def __init__(self, *, include_atlas_path: bool = True) -> None:
        if include_atlas_path:
            self.atlas_path = Path("synthetic_atlas.json")
        self.subjects = {
            "demo_math": _MockSubject("demo_math", "示例数学", "Demo Math"),
            "ext_base": _MockSubject("ext_base", "前置基础", "External Base"),
        }
        self.kcs: dict[str, _MockKC] = {
            "ext.base.k1": _MockKC(
                "ext.base.k1",
                "ext_base",
                "ext.m0",
                "junior_high",
                "基础有理数",
                placement_anchor=True,
                template_quality="generic",
            ),
            "demo.m1.gen_anc": _MockKC(
                "demo.m1.gen_anc",
                "demo_math",
                "demo.m1",
                "high_school",
                "泛型祖先点",
                prerequisite_ids=("ext.base.k1",),
                placement_anchor=True,
                template_quality="generic",
            ),
            "demo.m1.ded_anc": _MockKC(
                "demo.m1.ded_anc",
                "demo_math",
                "demo.m1",
                "high_school",
                "专属祖先点",
                prerequisite_ids=(),
                placement_anchor=True,
                template_quality="dedicated",
            ),
            "demo.m1.gen_child": _MockKC(
                "demo.m1.gen_child",
                "demo_math",
                "demo.m1",
                "high_school",
                "泛型子点",
                prerequisite_ids=("demo.m1.ded_anc",),
                placement_anchor=True,
                template_quality="generic",
            ),
            "demo.m1.ded_child": _MockKC(
                "demo.m1.ded_child",
                "demo_math",
                "demo.m1",
                "high_school",
                "专属子点",
                prerequisite_ids=("demo.m1.gen_anc", "demo.m1.ded_anc"),
                placement_anchor=True,
                template_quality="dedicated",
            ),
        }

    def get_subject(self, subject_id: str) -> _MockSubject:
        return self.subjects[subject_id]

    def get_kc(self, kc_id: str) -> _MockKC:
        return self.kcs[kc_id]

    def iter_subject_kcs(self, subject_id: str) -> list[_MockKC]:
        return [kc for kc in self.kcs.values() if kc.subject_id == subject_id]

    def get_external_prereqs(self, subject_id: str, max_hops: int = 2) -> list[_MockKC]:
        target = {kc.atlas_kc_id for kc in self.iter_subject_kcs(subject_id)}
        ext: list[_MockKC] = []
        seen: set[str] = set()
        for kid in list(target):
            for pid in self.kcs[kid].prerequisite_ids:
                if pid not in target and pid not in seen:
                    seen.add(pid)
                    ext.append(self.kcs[pid])
        return ext

    def render_diagnostic_item(self, template_id: str, seed: int = 0) -> dict[str, object]:
        kc_id = str(template_id).removeprefix("diag.")
        kc = self.kcs[kc_id]
        payload: dict[str, object] = {
            "atlas_kc_id": kc_id,
            "prompt_zh": f"Q {kc.name_zh}",
            "question_type": "choice",
            "options": {"A": "right", "B": "wrong"},
            "correct_answer": "A",
            "distractor_misconceptions": {"B": "sign_inversion"},
            "template_id": template_id,
        }
        if kc.template_quality is not None:
            payload["template_quality"] = kc.template_quality
        return payload


def test_get_template_quality_excludes_shared_fallback_checkers() -> None:
    shared_fallbacks = [
        "check_sign_flip",
        "check_si_dimensions",
        "check_domain_guard",
        "check_fbd_balance",
        "check_atom_balance",
        "check_selfing_vs_random",
        "check_chain_rule",
        "check_matmul_dims",
        "check_cond_vs_joint",
        "check_charge_balance",
        "check_two_trait_prob",
        "check_taylor_cancel",
        "check_freshman_dream",
        "check_ph_mixing",
        "",
    ]
    for chk in shared_fallbacks:
        assert get_template_quality("any.kc", chk) == "generic", chk

    for chk in (
        "check_frac_addition",
        "check_trig_deriv",
        "check_stp_224_trap",
        "check_lethal_renorm",
        "check_det_scalar_pow",
        "check_normal_z_score",
    ):
        assert get_template_quality("any.kc", chk) == "dedicated", chk

    reg = get_atlas_registry()
    ded_kc = reg.get_kc("u_calc.u02.t03.s1")
    assert ded_kc.template_quality in {"dedicated", "dedicated_verified"}
    assert render_diagnostic_item("diag.u_calc.u02.t03.s1", seed=1).template_quality == "dedicated"
    gen_kc = next((k for k in reg.iter_all_kcs() if k.template_quality == "generic"), None)
    if gen_kc is not None:
        assert render_diagnostic_item(gen_kc.diagnostic_template_id, seed=1).template_quality == "generic"


def test_generic_probe_never_propagates_or_crosses_threshold_and_skips_generic_ancestors(
    tmp_path: Path,
) -> None:
    reg = _MixedQualityAtlasRegistry(include_atlas_path=True)
    session, _ = start_placement_session("demo_math", registry=reg, store_dir=tmp_path)

    # 1. Passing a generic child KC must cap at TEST_OUT_THRESHOLD - 0.10 (0.75)
    #    and MUST NOT propagate pass evidence to its dedicated ancestor!
    session.current_item = reg.render_diagnostic_item("diag.demo.m1.gen_child", seed=1)
    answer_placement_item(session, user_answer="A", registry=reg, store_dir=tmp_path)
    assert session.posteriors["demo.m1.gen_child"] <= TEST_OUT_THRESHOLD - 0.10 + 1e-9
    assert session.posteriors["demo.m1.gen_child"] < TEST_OUT_THRESHOLD
    assert math.isclose(session.posteriors["demo.m1.ded_anc"], 0.50, abs_tol=1e-9)
    assert session.history[-1]["template_quality"] == "generic"

    # Even answering the same generic KC repeatedly must never reach 0.85
    session.current_item = reg.render_diagnostic_item("diag.demo.m1.gen_child", seed=2)
    answer_placement_item(session, user_answer="A", registry=reg, store_dir=tmp_path)
    assert session.posteriors["demo.m1.gen_child"] <= 0.75 + 1e-9
    assert math.isclose(session.posteriors["demo.m1.ded_anc"], 0.50, abs_tol=1e-9)

    # 2. Passing a dedicated child KC updates itself and its dedicated ancestor,
    #    while SKIPPING any generic ancestor in the 3-hop propagation.
    session2, _ = start_placement_session("demo_math", registry=reg, store_dir=tmp_path)
    session2.current_item = reg.render_diagnostic_item("diag.demo.m1.ded_child", seed=1)
    answer_placement_item(session2, user_answer="A", registry=reg, store_dir=tmp_path)
    assert session2.posteriors["demo.m1.ded_child"] > 0.80
    assert session2.posteriors["demo.m1.ded_anc"] > 0.70
    assert math.isclose(session2.posteriors["demo.m1.gen_anc"], 0.50, abs_tol=1e-9)
    assert math.isclose(session2.posteriors["ext.base.k1"], 0.50, abs_tol=1e-9)
    assert session2.history[-1]["template_quality"] == "dedicated"

    # 3. Fix 16-3: Failing a generic KC gently lowers ONLY its own advisory score
    #    (floored > WEAK_EXT_THRESHOLD=0.35), marks 待核验地基, and NEVER propagates downward 3 hops!
    session3, _ = start_placement_session("demo_math", registry=reg, store_dir=tmp_path)
    session3.current_item = reg.render_diagnostic_item("diag.demo.m1.gen_anc", seed=1)
    res_gen_fail = answer_placement_item(
        session3, user_answer="B", registry=reg, store_dir=tmp_path
    )
    assert 0.35 < session3.posteriors["demo.m1.gen_anc"] < 0.50
    assert math.isclose(session3.posteriors["demo.m1.ded_child"], 0.50, abs_tol=1e-9)
    assert math.isclose(session3.posteriors["ext.base.k1"], 0.50, abs_tol=1e-9)
    assert res_gen_fail["advisory_status"] == "待核验地基"
    assert "待核验地基" in res_gen_fail["message"]
    prog3 = materialize_placement_progress(session3, book_id="gen_fail_no_m0", registry=reg)
    assert not any(m.id.endswith(".m0") for m in prog3.modules)


def test_materialize_blocks_generic_test_outs_plc_attempts_and_sets_advisory_order(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "dt_data"))
    reg = _MixedQualityAtlasRegistry(include_atlas_path=True)
    session, _ = start_placement_session("demo_math", registry=reg, store_dir=tmp_path)

    # Force high posteriors on both generic and dedicated KCs to verify materialization gate
    session.posteriors["demo.m1.gen_anc"] = 0.94
    session.direct_results["demo.m1.gen_anc"] = True
    session.posteriors["demo.m1.gen_child"] = 0.91  # would be inferred_ancestor if allowed
    session.posteriors["demo.m1.ded_anc"] = 0.90
    session.direct_results["demo.m1.ded_anc"] = True
    session.posteriors["demo.m1.ded_child"] = 0.88  # dedicated inferred_ancestor
    session.posteriors["ext.base.k1"] = 0.20  # weak external prereq -> M0

    progress = materialize_placement_progress(session, book_id="mixed_gate", registry=reg)
    validate_objective_relations(progress.modules, [])

    # Generic KCs NEVER enter placement_test_outs (neither probed_direct nor inferred_ancestor)
    assert "demo.m1.gen_anc" not in progress.placement_test_outs
    assert "demo.m1.gen_child" not in progress.placement_test_outs
    assert "demo.m1.ded_anc" in progress.placement_test_outs
    assert progress.placement_test_outs["demo.m1.ded_anc"].template_quality == "dedicated"
    assert "demo.m1.ded_child" in progress.placement_test_outs
    assert progress.placement_test_outs["demo.m1.ded_child"].mode == "inferred_ancestor"

    # Generic KCs NEVER generate synthetic plc_ QuizAttempt, mastery_levels=0.5, or repetition_states
    plc_kps = {a.knowledge_point_id for a in progress.quiz_attempts}
    assert plc_kps == {"demo.m1.ded_anc"}
    assert "demo.m1.gen_anc" not in progress.mastery_levels
    assert "demo.m1.gen_child" not in progress.mastery_levels
    assert "demo.m1.gen_anc" not in progress.repetition_states
    assert "demo.m1.gen_child" not in progress.repetition_states

    # Advisory scores persisted for all probed/targeted KCs
    assert progress.placement_advisory_scores["demo.m1.gen_anc"] == 0.94
    assert progress.placement_advisory_scores["demo.m1.gen_child"] == 0.91
    assert progress.placement_advisory_scores["ext.base.k1"] == 0.20

    # Commit onto an existing progress with a polluted generic entry filters it out
    store = LearningStore(root=tmp_path / "learn")
    existing = LearningProgress(
        book_id="mixed_gate",
        name="Mixed Gate",
        placement_test_outs={
            "demo.m1.gen_anc": PlacementTestOut(
                mode="probed_direct", posterior=0.95, template_quality="generic"
            )
        },
    )
    store.save(existing)
    committed = commit_placement_session(
        session, book_id="mixed_gate", registry=reg, learning_store=store, store_dir=tmp_path
    )
    assert "demo.m1.gen_anc" not in committed.placement_test_outs
    assert set(committed.placement_test_outs) == {"demo.m1.ded_anc", "demo.m1.ded_child"}


def test_advisory_scores_drive_module_and_next_objective_priority_respecting_prereqs(
    tmp_path: Path,
) -> None:
    class _AdvisoryOrderRegistry(_MixedQualityAtlasRegistry):
        def __init__(self) -> None:
            super().__init__(include_atlas_path=True)
            self.kcs = {
                "demo.m1.strong": _MockKC(
                    "demo.m1.strong", "demo_math", "demo.m1", "high_school", "强项", template_quality="generic"
                ),
                "demo.m1.weak_dep": _MockKC(
                    "demo.m1.weak_dep",
                    "demo_math",
                    "demo.m1",
                    "high_school",
                    "依赖强项的弱项",
                    prerequisite_ids=("demo.m1.strong",),
                    template_quality="generic",
                ),
                "demo.m1.weak_ready": _MockKC(
                    "demo.m1.weak_ready",
                    "demo_math",
                    "demo.m1",
                    "high_school",
                    "可直接学的最弱项",
                    template_quality="generic",
                ),
            }

    reg = _AdvisoryOrderRegistry()
    session, _ = start_placement_session("demo_math", registry=reg, store_dir=tmp_path)
    session.posteriors["demo.m1.strong"] = 0.72
    session.posteriors["demo.m1.weak_dep"] = 0.15
    session.posteriors["demo.m1.weak_ready"] = 0.25

    progress = materialize_placement_progress(session, book_id="adv_order", registry=reg)
    assert progress.placement_test_outs == {}
    mod_ids = [kp.id for kp in progress.modules[0].knowledge_points]
    # weak_ready (0.25) has no prereqs so comes before strong (0.72),
    # while weak_dep (0.15) depends on strong so stays after strong!
    assert mod_ids == ["demo.m1.weak_ready", "demo.m1.strong", "demo.m1.weak_dep"]

    # next_objective picks weakest ready KC first, respecting prerequisite_ids
    kp_a = KnowledgePoint(id="a", name="A", type=KnowledgeType.PROCEDURE, module_id="M1")
    kp_b = KnowledgePoint(
        id="b", name="B", type=KnowledgeType.PROCEDURE, module_id="M1", prerequisite_ids=["a"]
    )
    kp_c = KnowledgePoint(id="c", name="C", type=KnowledgeType.PROCEDURE, module_id="M1")
    prog = LearningProgress(
        book_id="next_obj_order",
        modules=[LearningModule(id="M1", name="M1", order=1, knowledge_points=[kp_a, kp_b, kp_c])],
        placement_advisory_scores={"a": 0.70, "b": 0.10, "c": 0.25},
    )
    # b (0.10) is blocked by unmastered prereq a, so weakest ready is c (0.25)
    assert next_objective(prog).knowledge_point_id == "c"


def test_policy_service_router_and_tools_reject_injected_generic_placement(
    tmp_path: Path,
) -> None:
    kp_gen = KnowledgePoint(
        id="u_calc.m1.k1",
        name="数列的极限",
        type=KnowledgeType.PROCEDURE,
        module_id="u_calc.m1",
        atlas_kc_id="u_calc.m1.k1",
    )
    kp_ded = KnowledgePoint(
        id="u_calc.m3.k2",
        name="三角函数求导",
        type=KnowledgeType.PROCEDURE,
        module_id="u_calc.m1",
        atlas_kc_id="u_calc.m3.k2",
    )
    kp_m0_gen = KnowledgePoint(
        id="j_math.m1.k3",
        name="有理数加减",
        type=KnowledgeType.PROCEDURE,
        module_id="u_calc.m0",
        atlas_kc_id="j_math.m1.k3",
    )
    progress = LearningProgress(
        book_id="polluted_generic",
        name="大学高等数学",
        atlas_subject_id="u_calc",
        placement_completed=True,
        modules=[
            LearningModule(id="u_calc.m0", name="M0", order=0, knowledge_points=[kp_m0_gen]),
            LearningModule(id="u_calc.m1", name="M1", order=1, knowledge_points=[kp_gen, kp_ded]),
        ],
        knowledge_types={
            "u_calc.m1.k1": KnowledgeType.PROCEDURE,
            "u_calc.m3.k2": KnowledgeType.PROCEDURE,
            "j_math.m1.k3": KnowledgeType.PROCEDURE,
        },
        mastery_levels={"u_calc.m1.k1": 0.95, "u_calc.m3.k2": 0.5, "j_math.m1.k3": 0.5},
        placement_test_outs={
            "u_calc.m1.k1": PlacementTestOut(
                mode="probed_direct", posterior=0.92, template_quality="generic"
            ),
            "j_math.m1.k3": PlacementTestOut(
                mode="inferred_ancestor", posterior=0.88, template_quality="generic"
            ),
            "u_calc.m3.k2": PlacementTestOut(
                mode="probed_direct", posterior=0.91, template_quality="dedicated"
            ),
        },
        placement_advisory_scores={"u_calc.m1.k1": 0.75, "j_math.m1.k3": 0.25},
        quiz_attempts=[
            QuizAttempt(
                question_id="plc_fake_u_calc.m1.k1",
                knowledge_point_id="u_calc.m1.k1",
                module_id="u_calc.m1",
                is_correct=True,
                result="correct",
                independent=True,
            ),
            QuizAttempt(
                question_id="plc_real_u_calc.m3.k2",
                knowledge_point_id="u_calc.m3.k2",
                module_id="u_calc.m1",
                is_correct=True,
                result="correct",
                independent=True,
            ),
        ],
    )

    # Policy gates
    assert is_valid_placement_test_out(progress, kp_gen) is False
    assert is_valid_placement_test_out(progress, kp_ded) is True
    assert is_assessed_mastered(progress, kp_gen) is False
    assert mastery_source(progress, kp_gen) == ""
    assert is_mastered(progress, kp_gen) is False
    assert learning_stage(progress, kp_gen.id) == "not_yet_covered"
    assert mastery_source(progress, kp_ded) == "placement"
    assert is_mastered(progress, kp_ded) is True
    assert learning_stage(progress, kp_ded.id) == "independently_demonstrated"

    # LearningService defense-in-depth
    store = LearningStore(root=tmp_path / "learn")
    svc = LearningService(store)
    assert svc.calculate_mastery(progress, "u_calc.m1.k1") == 0.0
    assert svc.calculate_mastery(progress, "u_calc.m3.k2") == 0.5

    sched = FSRSScheduler(desired_retention=0.9)
    prog_recomp = progress.model_copy(deep=True)
    prog_recomp.quiz_attempts = []
    svc._recompute_objective_state(prog_recomp, "u_calc.m1.k1", sched)
    assert "u_calc.m1.k1" not in prog_recomp.repetition_states
    assert "u_calc.m1.k1" not in prog_recomp.placement_test_outs
    svc._recompute_objective_state(prog_recomp, "u_calc.m3.k2", sched)
    assert "u_calc.m3.k2" in prog_recomp.repetition_states

    # Router & tools counts exclude generic entries
    assert _weak_prereq_count(progress) == 1
    topic_payload = _topic_payload_from_snapshot(
        progress,
        MasteryTopic(metadata=TopicMetadata(path_id="polluted_generic", goal="Calc"), sources=[]),
        session_count=0,
        active_interaction=None,
    )
    assert topic_payload["placement_exempted_count"] == 1
    assert topic_payload["weak_prereq_count"] == 1

    # Downstream miss in LearningService._apply_grade cleans stale generic entries
    prog_miss = progress.model_copy(deep=True)
    passed_miss = svc._apply_grade(
        prog_miss,
        question_id="q_real_miss",
        knowledge_point_id="u_calc.m3.k2",
        module_id="u_calc.m1",
        user_answer="wrong",
        expected_answer="right",
        question_type="short",
    )
    assert passed_miss is False
    assert "u_calc.m1.k1" not in prog_miss.placement_test_outs
    assert "j_math.m1.k3" not in prog_miss.placement_test_outs
    assert "u_calc.m3.k2" in prog_miss.placement_test_outs

    summary = _build_placement_summary(
        progress,
        type("_S", (), {"posteriors": {"j_math.m1.k3": 0.25}, "language": "zh"})(),
        zero_base_fast_start=False,
    )
    assert summary["exempted_count"] == 1
    assert summary["test_out_count"] == 1
    assert summary["probed_direct_count"] == 1
    assert summary["inferred_ancestor_count"] == 0
    assert summary["advisory_placed_count"] == 2

    ctx = _subject_context(progress)
    assert ctx is not None
    assert ctx["placement_exempted_count"] == 1
    assert ctx["placement_exempted_kps"] == ["三角函数求导"]
    assert ctx["weak_prereq_count"] == 1
    assert ctx["weak_prereq_kps"] == ["有理数加减"]


def test_synthetic_mock_without_atlas_path_and_legacy_placement_test_out_preserved(
    tmp_path: Path,
) -> None:
    # Legacy PlacementTestOut without template_quality defaults to "dedicated"
    legacy = PlacementTestOut(mode="probed_direct", posterior=0.9)
    assert legacy.template_quality == "dedicated"

    # Synthetic mock lacking atlas_path and template_quality preserves dedicated default
    reg = _MixedQualityAtlasRegistry(include_atlas_path=False)
    for kc in reg.kcs.values():
        kc.template_quality = None
    session, first_item = start_placement_session("demo_math", registry=reg, store_dir=tmp_path)
    assert first_item is not None
    assert first_item.template_quality == "dedicated"
    session.current_item = reg.render_diagnostic_item("diag.demo.m1.ded_child", seed=1)
    answer_placement_item(session, user_answer="A", registry=reg, store_dir=tmp_path)
    assert session.posteriors["demo.m1.ded_child"] > 0.80
    assert session.posteriors["demo.m1.ded_anc"] > 0.70


def test_real_atlas_generic_kc_placement_cannot_exempt_or_propagate(tmp_path: Path) -> None:
    reg = get_atlas_registry()
    gen_kc = next(
        (
            k
            for k in reg.iter_all_kcs()
            if k.template_quality == "generic" and str(getattr(k, "tier", "") or "A").upper() == "A"
        ),
        None,
    )
    if gen_kc is None:
        gen_kc = next((k for k in reg.iter_all_kcs() if k.template_quality == "generic"), None)
    if gen_kc is None:
        pytest.skip("All Atlas KCs are dedicated")
    gen_kc_id = gen_kc.atlas_kc_id
    gen_tier = str(getattr(gen_kc, "tier", "") or "A").upper()
    session, _ = start_placement_session(
        gen_kc.subject_id,
        active_unfolded_tiers={gen_tier},
        registry=reg,
        store_dir=tmp_path,
    )
    prereq_snapshot = {p: session.posteriors[p] for p in gen_kc.prerequisite_ids if p in session.posteriors}

    diag = reg.render_diagnostic_item(f"diag.{gen_kc_id}", seed=1)
    assert diag.template_quality == "generic"
    session.current_item = {
        "item_id": f"{gen_kc_id}:1",
        "template_id": diag.template_id,
        "atlas_kc_id": gen_kc_id,
        "question_type": diag.question_type,
        "prompt_zh": diag.prompt_zh,
        "options": diag.options,
        "correct_answer": diag.correct_answer,
        "distractor_misconceptions": diag.distractor_misconceptions,
        "template_quality": diag.template_quality,
    }
    answer_placement_item(session, user_answer=diag.correct_answer, registry=reg, store_dir=tmp_path)
    assert session.posteriors[gen_kc_id] <= TEST_OUT_THRESHOLD - 0.10 + 1e-9
    for pid, before_p in prereq_snapshot.items():
        assert math.isclose(session.posteriors[pid], before_p, abs_tol=1e-9)

    progress = materialize_placement_progress(session, book_id="real_atlas_gate", registry=reg)
    assert gen_kc_id not in progress.placement_test_outs
    assert not any(a.knowledge_point_id == gen_kc_id for a in progress.quiz_attempts)
    assert gen_kc_id in progress.placement_advisory_scores


def test_learning_stage_filters_stray_plc_attempts_on_generic_kc() -> None:
    """Defense-in-depth: stray plc_ attempts on generic KCs never yield independently_demonstrated."""
    kp_gen = KnowledgePoint(
        id="kp_alias_gen",
        atlas_kc_id="u_linalg.m1.k1",
        name="线性方程组",
        type=KnowledgeType.PROCEDURE,
        module_id="u_linalg.m1",
    )
    kp_no_tout = KnowledgePoint(
        id="kp_no_tout",
        atlas_kc_id="u_prob.m1.k1",
        name="随机事件",
        type=KnowledgeType.PROCEDURE,
        module_id="u_prob.m1",
    )
    kp_ded = KnowledgePoint(
        id="kp_alias_ded",
        atlas_kc_id="u_calc.m3.k2",
        name="三角函数求导",
        type=KnowledgeType.PROCEDURE,
        module_id="u_calc.m3",
    )
    progress = LearningProgress(
        book_id="stage_plc_gate",
        modules=[
            LearningModule(
                id="m1",
                name="M1",
                order=1,
                knowledge_points=[kp_gen, kp_no_tout, kp_ded],
            )
        ],
        placement_test_outs={
            "u_linalg.m1.k1": PlacementTestOut(
                mode="probed_direct", posterior=0.92, template_quality="generic"
            ),
            "u_calc.m3.k2": PlacementTestOut(
                mode="probed_direct", posterior=0.92, template_quality="dedicated"
            ),
        },
        quiz_attempts=[
            QuizAttempt(
                question_id="plc_stray_gen",
                knowledge_point_id="kp_alias_gen",
                module_id="m1",
                is_correct=True,
                result="correct",
                independent=True,
            ),
            QuizAttempt(
                question_id="plc_stray_no_tout",
                knowledge_point_id="kp_no_tout",
                module_id="m1",
                is_correct=True,
                result="correct",
                independent=True,
            ),
            QuizAttempt(
                question_id="plc_valid_ded",
                knowledge_point_id="kp_alias_ded",
                module_id="m1",
                is_correct=True,
                result="correct",
                independent=True,
            ),
        ],
    )

    assert learning_stage(progress, "kp_alias_gen") == "not_yet_covered"
    assert learning_stage(progress, "kp_no_tout") == "not_yet_covered"
    assert learning_stage(progress, "kp_alias_ded") == "independently_demonstrated"

    # Adding a real non-plc failed attempt moves generic KC to practiced_not_demonstrated (not independently_demonstrated)
    progress.quiz_attempts.append(
        QuizAttempt(
            question_id="q_real_fail",
            knowledge_point_id="kp_alias_gen",
            module_id="m1",
            is_correct=False,
            result="incorrect",
            independent=True,
        )
    )
    assert learning_stage(progress, "kp_alias_gen") == "practiced_not_demonstrated"


def test_fix16_3_anchors_converged_early_stop_and_balanced_module_selection(
    tmp_path: Path,
) -> None:
    """Fix 16-3: generic anchors converge once directly answered, and select_next_kc balances modules."""
    from deeptutor.learning.stem_placement import (
        EARLY_STOP_MIN_ITEMS,
        MAX_PLACEMENT_ITEMS,
        _anchors_converged,
        select_next_kc,
        should_stop_placement,
    )

    class _MultiModuleRegistry(_MixedQualityAtlasRegistry):
        def __init__(self) -> None:
            super().__init__(include_atlas_path=True)
            self.kcs = {
                "ext.base.k1": _MockKC(
                    "ext.base.k1", "ext_base", "ext.m0", "junior_high", "外前置1",
                    placement_anchor=True, template_quality="dedicated",
                ),
                "ext.base.k2": _MockKC(
                    "ext.base.k2", "ext_base", "ext.m0", "junior_high", "外前置2",
                    placement_anchor=True, template_quality="dedicated",
                ),
                **{
                    f"demo.m1.k{i}": _MockKC(
                        f"demo.m1.k{i}", "demo_math", "demo.m1", "high_school", f"M1-{i}",
                        prerequisite_ids=("ext.base.k1", "ext.base.k2") if i == 1 else (),
                        placement_anchor=True, template_quality="dedicated",
                    )
                    for i in range(1, 5)
                },
                "demo.m2.gen1": _MockKC(
                    "demo.m2.gen1", "demo_math", "demo.m2", "high_school", "M2-泛型1",
                    placement_anchor=True, template_quality="generic",
                ),
                "demo.m3.ded1": _MockKC(
                    "demo.m3.ded1", "demo_math", "demo.m3", "high_school", "M3-专属1",
                    placement_anchor=True, template_quality="dedicated",
                ),
            }

        def render_diagnostic_item(self, tpl_id: str, seed: int = 1) -> dict:
            item = super().render_diagnostic_item(tpl_id, seed=seed)
            kid = tpl_id.removeprefix("diag.")
            item["template_quality"] = self.kcs[kid].template_quality or "generic"
            return item

    reg = _MultiModuleRegistry()
    session, _ = start_placement_session("demo_math", registry=reg, store_dir=tmp_path)

    # 1. Early stop: 8 asked, >= 2 ext anchors tested, all dedicated converged (>=0.85),
    #    and generic anchor was directly answered (capped <= 0.75) -> must converge and stop < 15!
    session.asked_kc_ids = [
        "ext.base.k1", "ext.base.k2",
        "demo.m1.k1", "demo.m1.k2", "demo.m1.k3", "demo.m1.k4",
        "demo.m2.gen1", "demo.m3.ded1",
    ]
    for kid in session.asked_kc_ids:
        if session.kc_meta[kid]["template_quality"] == "dedicated":
            session.posteriors[kid] = 0.90
        else:
            session.posteriors[kid] = 0.75
        session.direct_results[kid] = True
    assert len(session.asked_kc_ids) == EARLY_STOP_MIN_ITEMS
    assert len(session.asked_kc_ids) < MAX_PLACEMENT_ITEMS
    assert _anchors_converged(session) is True
    assert should_stop_placement(session) is True

    # 2. Balanced module selection: 2 consecutive demo.m1 items forces switching to unprobed module!
    session2, _ = start_placement_session("demo_math", registry=reg, store_dir=tmp_path)
    session2.asked_kc_ids = ["demo.m1.k1", "demo.m1.k2"]
    nxt = select_next_kc(session2)
    assert nxt is not None
    assert session2.kc_meta[nxt]["module_id"] != "demo.m1"
    # Dedicated unprobed module (demo.m3 or ext.m0) is preferred over generic (demo.m2)
    assert session2.kc_meta[nxt]["template_quality"] == "dedicated"

