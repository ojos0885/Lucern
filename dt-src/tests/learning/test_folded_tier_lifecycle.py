"""Tests for #5A-#5F Folded-Tier Lifecycle across placement, policy, scheduler,
mastery/service backward-only detours, teaching, and capability tools."""

from __future__ import annotations

from dataclasses import dataclass, field
import time
from pathlib import Path

from deeptutor.capabilities.mastery.tools import _subject_context
from deeptutor.learning.mastery import _check_detour_eligibility
from deeptutor.learning.models import (
    DetourFrame,
    KnowledgePoint,
    KnowledgeType,
    LearnerProfile,
    LearningModule,
    LearningProgress,
    PendingQuestion,
    PlacementTestOut,
    RepetitionState,
    TeachingObservation,
)
from deeptutor.learning.policy import (
    is_kp_folded,
    map_summary,
    next_objective,
    rebuild_unfolded_review_queue,
    reviewable_tasks,
)
from deeptutor.learning.scheduler import FSRSScheduler
from deeptutor.learning.service import LearningService, push_detour_frame
from deeptutor.learning.stem_placement import (
    PlacementSession,
    _anchors_converged,
    commit_placement_session,
    materialize_placement_progress,
    select_next_kc,
)
from deeptutor.learning.storage import LearningStore
from deeptutor.learning.teaching import teaching_guidance


@dataclass
class _FakeKC:
    atlas_kc_id: str
    subject_id: str = "h_math"
    module_id: str = "m1"
    grade_band: str = "senior"
    name_zh: str = ""
    kp_type: str = "procedure"
    tier: str = "A"
    template_quality: str = "dedicated_verified"
    placement_anchor: bool = True
    diagnostic_template_id: str = ""
    prerequisite_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.name_zh:
            self.name_zh = self.atlas_kc_id
        if not self.diagnostic_template_id:
            self.diagnostic_template_id = f"diag.{self.atlas_kc_id}"


@dataclass
class _FakeMod:
    module_id: str
    name_zh: str
    order: int
    kc_ids: list[str]
    objective_zh: str = ""


@dataclass
class _FakeSubject:
    subject_id: str
    name_zh: str
    name_en: str = "High Math"
    modules: list[_FakeMod] = field(default_factory=list)


class _FakeRegistry:
    def __init__(self, kcs: list[_FakeKC], subject_id: str = "h_math") -> None:
        self._kcs = {kc.atlas_kc_id: kc for kc in kcs}
        self._subject_id = subject_id
        self._mods: dict[str, list[str]] = {}
        for kc in kcs:
            if kc.subject_id == subject_id:
                self._mods.setdefault(kc.module_id, []).append(kc.atlas_kc_id)

    def get_subject(self, subject_id: str) -> _FakeSubject:
        mods = [
            _FakeMod(module_id=mid, name_zh=mid, order=i, kc_ids=kids)
            for i, (mid, kids) in enumerate(self._mods.items(), start=1)
        ]
        return _FakeSubject(subject_id=subject_id, name_zh="高中数学", modules=mods)

    def iter_subject_kcs(self, subject_id: str) -> list[_FakeKC]:
        return [kc for kc in self._kcs.values() if kc.subject_id == subject_id]

    def get_external_prereqs(self, subject_id: str, max_hops: int = 2) -> list[_FakeKC]:
        return [kc for kc in self._kcs.values() if kc.subject_id != subject_id]

    def get_kc(self, kc_id: str) -> _FakeKC:
        return self._kcs[kc_id]


def test_placement_session_folded_tier_persistence_and_ext_kc_exemption() -> None:
    """PlacementSession persists active_unfolded_tiers/folded_kc_ids, forces non-empty
    active_unfolded_tiers, excludes folded KCs from placement, and exempts ext_kcs unless explicitly folded."""
    kcs = [
        _FakeKC("j_math.ext_prereq", subject_id="j_math", tier="C", placement_anchor=True),
        _FakeKC("h_math.a1", subject_id="h_math", tier="A", placement_anchor=True, prerequisite_ids=("j_math.ext_prereq",)),
        _FakeKC("h_math.b1", subject_id="h_math", tier="B", placement_anchor=True, prerequisite_ids=("h_math.a1",)),
        _FakeKC("h_math.c1", subject_id="h_math", tier="C", placement_anchor=True),
    ]
    reg = _FakeRegistry(kcs, subject_id="h_math")
    sess = PlacementSession(
        session_id="plc_foldroundtrip",
        subject_id="h_math",
        target_kc_ids=["h_math.a1", "h_math.b1", "h_math.c1"],
        ext_kc_ids=["j_math.ext_prereq"],
        all_kc_ids=["h_math.a1", "h_math.b1", "h_math.c1", "j_math.ext_prereq"],
        prereqs={kc.atlas_kc_id: list(kc.prerequisite_ids) for kc in kcs},
        children={"j_math.ext_prereq": ["h_math.a1"], "h_math.a1": ["h_math.b1"], "h_math.b1": [], "h_math.c1": []},
        kc_meta={
            kc.atlas_kc_id: {
                "tier": kc.tier,
                "template_quality": "dedicated_verified",
                "placement_anchor": True,
                "diagnostic_template_id": kc.diagnostic_template_id,
                "is_external_prereq": kc.subject_id != "h_math",
            }
            for kc in kcs
        },
        posteriors={"h_math.a1": 0.90, "h_math.b1": 0.92, "h_math.c1": 0.50, "j_math.ext_prereq": 0.20},
        direct_results={"h_math.a1": True},
        active_unfolded_tiers=set(),  # coerced to non-empty {"A"}
        folded_kc_ids=set(),
    )
    assert sess.active_unfolded_tiers == {"A"}
    restored = PlacementSession.from_dict(sess.to_dict())
    assert restored.active_unfolded_tiers == {"A"}

    # select_next_kc selects ext_prereq (exempted despite tier="C") and skips folded h_math.b1/c1
    nxt = select_next_kc(restored)
    assert nxt == "j_math.ext_prereq"

    # Once a1 and ext_prereq converge, folded b1/c1 do not block _anchors_converged
    restored.posteriors["j_math.ext_prereq"] = 0.90
    assert _anchors_converged(restored) is True

    prog = materialize_placement_progress(restored, registry=reg)
    # b1/c1 are excluded from test_outs, quiz_attempts, mastery_levels, advisory_scores, outer_fringe, and M0 trigger
    assert "h_math.b1" not in prog.placement_test_outs
    assert "h_math.c1" not in prog.placement_test_outs
    assert "h_math.b1" not in prog.placement_advisory_scores
    assert "h_math.c1" not in prog.placement_advisory_scores
    assert "h_math.b1" not in prog.outer_fringe_ids
    # Folded tier B/C did NOT trigger M0 on h_math.c1, only a1 was mastered, and ext_prereq stays exempted from folding
    assert is_kp_folded(prog, "h_math.b1") is True
    assert is_kp_folded(prog, "j_math.ext_prereq") is False


def test_merge_existing_placement_5a_backfill_and_stale_m0_strip(tmp_path: Path) -> None:
    """#5A: Re-placement backfills kp.tier on kept_modules, prunes folded advisory scores,
    and strips stale M0 when new_m0 is None."""
    kcs = [
        _FakeKC("j_math.old_m0", subject_id="j_math", tier="A"),
        _FakeKC("h_math.core", subject_id="h_math", tier="A"),
        _FakeKC("h_math.deep", subject_id="h_math", tier="B"),
    ]
    reg = _FakeRegistry(kcs, subject_id="h_math")
    store = LearningStore(root=tmp_path / "learning")
    existing = LearningProgress(
        book_id="existing_5a",
        name="Old Path",
        atlas_subject_id="h_math",
        modules=[
            LearningModule(
                id="h_math.m0",
                name="Stale M0",
                order=0,
                knowledge_points=[KnowledgePoint(id="j_math.old_m0", name="Old M0", type=KnowledgeType.CONCEPT, module_id="h_math.m0")],
            ),
            LearningModule(
                id="m1",
                name="M1",
                order=1,
                knowledge_points=[
                    KnowledgePoint(id="h_math.core", name="Core", type=KnowledgeType.PROCEDURE, module_id="m1", tier="A"),
                    # Intentionally stale tier="A" that should be backfilled to "B"
                    KnowledgePoint(id="h_math.deep", name="Deep", type=KnowledgeType.PROCEDURE, module_id="m1", tier="A"),
                ],
            ),
        ],
        current_module_id="h_math.m0",
        placement_advisory_scores={"h_math.core": 0.6, "h_math.deep": 0.9},
        detour_stack=[
            DetourFrame(detour_id="d1", parent_kp_id="h_math.core", target_atlas_kc_id="h_math.deep", target_name_zh="Deep")
        ],
    )
    store.save(existing)

    # New placement has strong ext prereq (>0.35), so new_m0 is None, and only Tier A unfolded
    sess = PlacementSession(
        session_id="plc_5a0000000001",
        subject_id="h_math",
        book_id="existing_5a",
        target_kc_ids=["h_math.core", "h_math.deep"],
        ext_kc_ids=["j_math.old_m0"],
        all_kc_ids=["h_math.core", "h_math.deep", "j_math.old_m0"],
        prereqs={"h_math.core": [], "h_math.deep": [], "j_math.old_m0": []},
        children={"h_math.core": [], "h_math.deep": [], "j_math.old_m0": []},
        kc_meta={
            "h_math.core": {"tier": "A", "template_quality": "dedicated_verified"},
            "h_math.deep": {"tier": "B", "template_quality": "dedicated_verified"},
            "j_math.old_m0": {"tier": "A", "template_quality": "dedicated_verified", "is_external_prereq": True},
        },
        posteriors={"h_math.core": 0.6, "h_math.deep": 0.9, "j_math.old_m0": 0.8},
        active_unfolded_tiers={"A"},
    )
    merged = commit_placement_session(
        sess,
        registry=reg,
        learning_store=store,
        store_dir=tmp_path / "plc_dir",
    )
    assert [m.id for m in merged.modules] == ["m1"]
    assert merged.current_module_id == "m1"
    deep_kp = next(kp for kp in merged.modules[0].knowledge_points if kp.id == "h_math.deep")
    assert deep_kp.tier == "B"
    assert "h_math.deep" not in merged.placement_advisory_scores
    assert merged.detour_stack == []


def test_policy_scheduler_teaching_and_tools_filter_folded_kcs() -> None:
    """#5C-#5F: policy, scheduler, teaching_guidance, and _subject_context exclude folded KCs,
    reversed detour scan returns active top frame, folded prereqs do not block ready, and
    map_summary total reflects unfolded count only."""
    now = time.time()
    kp_folded = KnowledgePoint(id="kp_b", name="Folded B", type=KnowledgeType.PROCEDURE, module_id="m1", tier="B")
    kp_ready = KnowledgePoint(
        id="kp_a",
        name="Active A",
        type=KnowledgeType.PROCEDURE,
        module_id="m1",
        tier="A",
    )
    kp_next = KnowledgePoint(
        id="kp_c",
        name="Next Unmastered A",
        type=KnowledgeType.PROCEDURE,
        module_id="m1",
        tier="A",
        prerequisite_ids=["kp_b"],  # folded prereq must NOT block ready!
    )
    kp_m0 = KnowledgePoint(id="ext_k", name="Ext M0", type=KnowledgeType.CONCEPT, module_id="h_math.m0", tier="C")
    sched = FSRSScheduler()
    st_b = sched.get_initial_state(KnowledgeType.PROCEDURE, now=now - 5000)
    st_b.next_review_at = now - 100
    st_a = sched.get_initial_state(KnowledgeType.PROCEDURE, now=now - 5000)
    st_a.next_review_at = now - 50

    progress = LearningProgress(
        book_id="p_folded",
        name="Folded Test",
        atlas_subject_id="h_math",
        active_unfolded_tiers=["A"],
        modules=[
            LearningModule(id="h_math.m0", name="M0", order=0, knowledge_points=[kp_m0]),
            LearningModule(id="m1", name="M1", order=1, knowledge_points=[kp_folded, kp_ready, kp_next]),
        ],
        knowledge_types={
            "ext_k": KnowledgeType.CONCEPT,
            "kp_b": KnowledgeType.PROCEDURE,
            "kp_a": KnowledgeType.PROCEDURE,
            "kp_c": KnowledgeType.PROCEDURE,
        },
        repetition_states={"kp_b": st_b, "kp_a": st_a},
        pending_question=PendingQuestion(
            question_id="q_folded",
            knowledge_point_id="kp_b",
            module_id="m1",
            question_type="short",
            prompt="Folded?",
        ),
        detour_stack=[
            DetourFrame(detour_id="d_top_a", parent_kp_id="kp_a", target_atlas_kc_id="ext_k", target_name_zh="Ext M0"),
            DetourFrame(detour_id="d_folded", parent_kp_id="kp_a", target_atlas_kc_id="kp_b", target_name_zh="Folded B"),
        ],
        placement_test_outs={
            "kp_b": PlacementTestOut(mode="probed_direct", posterior=0.95, template_quality="dedicated_verified"),
            "kp_a": PlacementTestOut(mode="probed_direct", posterior=0.95, template_quality="dedicated_verified"),
        },
    )

    # Scheduler / reviewable_tasks / rebuild_unfolded_review_queue exclude kp_b
    rebuild_unfolded_review_queue(progress, sched)
    assert [t.knowledge_point_id for t in progress.review_queue] == ["kp_a"]
    assert [t.knowledge_point_id for t in reviewable_tasks(progress)] == ["kp_a"]
    assert [t.knowledge_point_id for t in sched.get_due_tasks(progress)] == ["kp_a"]

    # #5E: pending_question on folded kp_b is ignored, reversed detour_stack skips d_folded and picks d_top_a (ext_k is exempt)
    step_detour = next_objective(progress, now=now)
    assert step_detour.action == "detour_patch"
    assert step_detour.knowledge_point_id == "detour:d_top_a:ext_k"

    # Mark ext_k mastered; without detours/due reviews, folded prereq kp_b does not block kp_c from being chosen
    progress.detour_stack.clear()
    progress.repetition_states.clear()
    progress.review_queue.clear()
    progress.qualitative_mastery["ext_k"] = True
    step_ready = next_objective(progress, now=now)
    assert step_ready.knowledge_point_id == "kp_c"

    # #5F: map_summary counts.total and module total reflect unfolded count (ext_k + kp_a + kp_c = 3), excluding kp_b
    summary = map_summary(progress)
    assert summary["counts"]["total"] == 3
    assert summary["modules"][0]["total"] == 1
    assert summary["modules"][1]["total"] == 2
    all_summary_ids = [kp["id"] for m in summary["modules"] for kp in m["knowledge_points"]]
    assert all_summary_ids == ["ext_k", "kp_a", "kp_c"]

    # _subject_context: folded kp_b excluded even when in placement_test_outs; kp_a kept
    ctx = _subject_context(progress)
    assert ctx is not None
    assert "Folded B" not in ctx["placement_exempted_kps"]
    assert ctx["placement_exempted_count"] == 1

    # teaching_guidance suppresses folded KP observations and focus
    profile = LearnerProfile(
        teaching_observations={
            "obs_b": TeachingObservation(text="Struggled on B", knowledge_point_id="kp_b", updated_at=now),
            "obs_a": TeachingObservation(text="Solid on A", knowledge_point_id="kp_a", updated_at=now),
        }
    )
    guidance = teaching_guidance(
        profile,
        "kp_b",
        include_history=True,
        progress=progress,
        kp_tier="B",
        template_quality="dedicated",
    )
    assert guidance["teaching_focus"]["folded"] is True
    assert guidance["teaching_focus"]["knowledge_point_id"] == ""
    assert guidance["teaching_focus"]["template_quality"] == "dedicated_verified"
    assert "obs_b" not in guidance["teaching_observations"]
    assert "obs_a" in guidance["teaching_observations"]


def test_detour_eligibility_backward_only_and_folded_blocks(tmp_path: Path) -> None:
    """Boundary 5 & 6: _check_detour_eligibility rejects folded targets and forward targets,
    and push_detour_frame enforces backward-only with bridge_zh fallback."""
    kp_prereq = KnowledgePoint(id="h_math.m1.k1", name="Pre", type=KnowledgeType.PROCEDURE, module_id="m1", tier="A")
    kp_cur = KnowledgePoint(
        id="h_math.m1.k2",
        name="Cur",
        type=KnowledgeType.PROCEDURE,
        module_id="m1",
        tier="A",
        prerequisite_ids=["h_math.m1.k1"],
    )
    kp_fwd = KnowledgePoint(
        id="h_math.m2.k3",
        name="Fwd",
        type=KnowledgeType.PROCEDURE,
        module_id="m2",
        tier="A",
        prerequisite_ids=["h_math.m1.k2"],
    )
    kp_folded = KnowledgePoint(id="h_math.m1.kf", name="Fold", type=KnowledgeType.PROCEDURE, module_id="m1", tier="B")
    progress = LearningProgress(
        book_id="detour_bounds",
        name="Bounds",
        atlas_subject_id="h_math",
        active_unfolded_tiers=["A"],
        modules=[
            LearningModule(id="m1", name="M1", order=1, knowledge_points=[kp_prereq, kp_cur, kp_folded]),
            LearningModule(id="m2", name="M2", order=2, knowledge_points=[kp_fwd]),
        ],
    )
    assert _check_detour_eligibility(progress, "h_math.m1.k1", parent_kp_id="h_math.m1.k2") == (True, "")
    assert _check_detour_eligibility(progress, "h_math.m1.kf", parent_kp_id="h_math.m1.k2") == (
        False,
        "folded_tier_blocked",
    )
    assert _check_detour_eligibility(progress, "h_math.m2.k3", parent_kp_id="h_math.m1.k2") == (
        False,
        "forward_target_blocked",
    )

    store = LearningStore(root=tmp_path / "learning")
    LearningService(store).save(progress)
    assert push_detour_frame(progress, parent_kp_id="h_math.m1.k2", target_atlas_kc_id="h_math.m2.k3") is None
    assert push_detour_frame(progress, parent_kp_id="h_math.m1.k2", target_atlas_kc_id="h_math.m1.kf") is None
    frame = push_detour_frame(
        progress,
        parent_kp_id="h_math.m1.k2",
        target_atlas_kc_id="h_math.m1.k1",
    )
    assert frame is not None
    assert frame.target_atlas_kc_id == "h_math.m1.k1"
    assert frame.target_name_zh


def test_detour_eligibility_cross_subject_same_band_guard() -> None:
    """Finding 3: unrelated same-band cross-subject detours are blocked with forward_target_blocked,
    while explicit cross-subject prerequisite ancestors remain allowed."""
    kp_math = KnowledgePoint(
        id="h_math.m1.k1",
        name="Math M1 K1",
        type=KnowledgeType.CONCEPT,
        module_id="h_math.m1",
        atlas_kc_id="h_math.m1.k1",
        tier="A",
    )
    kp_bio = KnowledgePoint(
        id="h_bio.m1.k3",
        name="Bio M1 K3",
        type=KnowledgeType.CONCEPT,
        module_id="h_bio.m1",
        atlas_kc_id="h_bio.m1.k3",
        tier="A",
    )
    kp_bio_v2 = KnowledgePoint(
        id="h_bio.u01.t06.s2",
        name="Bio U01 T06 S2",
        type=KnowledgeType.CONCEPT,
        module_id="h_bio.u01",
        atlas_kc_id="h_bio.u01.t06.s2",
        tier="A",
    )
    kp_chem = KnowledgePoint(
        id="h_chem.u07.t01.s2",
        name="Chem U07 T01 S2",
        type=KnowledgeType.PROCEDURE,
        module_id="h_chem.u07",
        atlas_kc_id="h_chem.u07.t01.s2",
        tier="A",
    )
    kp_phys = KnowledgePoint(
        id="h_phys.u01.t01.s2",
        name="Phys U01 T01 S2",
        type=KnowledgeType.CONCEPT,
        module_id="h_phys.u01",
        atlas_kc_id="h_phys.u01.t01.s2",
        tier="A",
    )
    prog_math = LearningProgress(
        book_id="cross_subj_math",
        name="Math",
        atlas_subject_id="h_math",
        active_unfolded_tiers=["A"],
        modules=[LearningModule(id="h_math.m1", name="M1", order=1, knowledge_points=[kp_math])],
    )
    assert _check_detour_eligibility(
        prog_math, "h_bio.m1.k1", parent_kp_id="h_math.m1.k1"
    ) == (False, "forward_target_blocked")

    prog_bio = LearningProgress(
        book_id="cross_subj_bio",
        name="Bio",
        atlas_subject_id="h_bio",
        active_unfolded_tiers=["A"],
        modules=[
            LearningModule(id="h_bio.m1", name="M1", order=1, knowledge_points=[kp_bio]),
            LearningModule(id="h_bio.u01", name="U01", order=2, knowledge_points=[kp_bio_v2]),
        ],
    )
    # HB-03 (h_bio.u01.t06.s2 -> h_chem.u02.t06.s1, legacy h_bio.m1.k3 -> h_chem.m1.k1) was
    # downgraded from hard_prereq to soft_reference in h_bio v2, so it is blocked as a detour.
    assert _check_detour_eligibility(
        prog_bio, "h_chem.m1.k1", parent_kp_id="h_bio.m1.k3"
    ) == (False, "forward_target_blocked")
    assert _check_detour_eligibility(
        prog_bio, "h_chem.u02.t06.s1", parent_kp_id="h_bio.u01.t06.s2"
    ) == (False, "forward_target_blocked")

    prog_chem = LearningProgress(
        book_id="cross_subj_chem",
        name="Chem",
        atlas_subject_id="h_chem",
        active_unfolded_tiers=["A"],
        modules=[LearningModule(id="h_chem.u07", name="U07", order=7, knowledge_points=[kp_chem])],
    )
    # HC-16: h_math.u03.t01.s2 is an explicit same-band (high_school) hard_prereq of h_chem.u07.t01.s2,
    # whereas unrelated same-band h_math nodes remain blocked.
    assert _check_detour_eligibility(
        prog_chem, "h_math.u03.t01.s2", parent_kp_id="h_chem.u07.t01.s2"
    ) == (True, "")
    assert _check_detour_eligibility(
        prog_chem, "h_math.u05.t02.s2", parent_kp_id="h_chem.u07.t01.s2"
    ) == (False, "forward_target_blocked")

    prog_phys = LearningProgress(
        book_id="cross_subj_phys",
        name="Phys",
        atlas_subject_id="h_phys",
        active_unfolded_tiers=["A"],
        modules=[LearningModule(id="h_phys.u01", name="U01", order=1, knowledge_points=[kp_phys])],
    )
    # j_phys.u01.t03.s2 is an explicit cross-subject prerequisite of h_phys.u01.t01.s2
    assert _check_detour_eligibility(
        prog_phys, "j_phys.u01.t03.s2", parent_kp_id="h_phys.u01.t01.s2"
    ) == (True, "")


def test_cognition_store_weights_cross_db_fitted_at_priority_and_reset(
    tmp_path: Path, monkeypatch
) -> None:
    """Finding 1: store._weights(conn) prioritizes newest fitted_at across active workspace DBs,
    respects newer cross-DB resets, and preserves local/in-memory fallbacks."""
    import json
    import sqlite3

    from deeptutor.learning.scheduler import DEFAULT_FSRS_WEIGHTS, normalize_fsrs_weights
    from deeptutor.services.cognition.store import _weights
    from deeptutor.services.practice import fsrs_optimizer_local as fsrs_opt

    db_local = tmp_path / "ws_local.db"
    db_remote = tmp_path / "ws_remote.db"
    w_local = [0.25, *DEFAULT_FSRS_WEIGHTS[1:]]
    w_remote = [0.85, *DEFAULT_FSRS_WEIGHTS[1:]]

    for dbp, w, fitted_at in ((db_local, w_local, 1000.0), (db_remote, w_remote, 2000.0)):
        with sqlite3.connect(dbp) as conn:
            fsrs_opt.ensure_personalized_fsrs_table(conn)
            conn.execute(
                """INSERT INTO practice_personalized_fsrs(
                    singleton_id, active, weights_json, valid_reviews_at_fit, fitted_at, reset_at
                ) VALUES (1, 1, ?, 450, ?, NULL)""",
                (json.dumps(w), fitted_at),
            )
            conn.commit()

    monkeypatch.setattr(
        fsrs_opt,
        "_discover_active_workspace_dbs",
        lambda: [("ws_local", db_local), ("ws_remote", db_remote)],
    )

    # 1. Newer remote weights (fitted_at=2000) override stale local weights (fitted_at=1000)
    with sqlite3.connect(db_local) as conn_local:
        assert _weights(conn_local) == normalize_fsrs_weights(w_remote)

    # 2. Newer remote reset (reset_at=3000) overrides stale local weights -> DEFAULT_FSRS_WEIGHTS
    fsrs_opt.reset_personalized_fsrs_weights(db_remote, now=3000.0)
    with sqlite3.connect(db_local) as conn_local:
        assert _weights(conn_local) == DEFAULT_FSRS_WEIGHTS

    # 3. Local weights newer than remote reset (fitted_at=4000 > 3000) -> local wins
    with sqlite3.connect(db_local) as conn_local:
        conn_local.execute(
            "UPDATE practice_personalized_fsrs SET active=1, fitted_at=4000.0, reset_at=NULL WHERE singleton_id=1"
        )
        conn_local.commit()
        assert _weights(conn_local) == normalize_fsrs_weights(w_local)

    # 3b. Equal fitted_at (both 4000.0) -> local non-empty weights win
    with sqlite3.connect(db_remote) as conn_remote:
        conn_remote.execute(
            "UPDATE practice_personalized_fsrs SET active=1, weights_json=?, fitted_at=4000.0, reset_at=NULL WHERE singleton_id=1",
            (json.dumps(w_remote),),
        )
        conn_remote.commit()
    with sqlite3.connect(db_local) as conn_local:
        assert _weights(conn_local) == normalize_fsrs_weights(w_local)

    # 4. In-memory DB picks up newer cross-DB weights when active DB has them, and defaults when none do
    with sqlite3.connect(db_remote) as conn_remote:
        conn_remote.execute(
            "UPDATE practice_personalized_fsrs SET active=1, weights_json=?, fitted_at=5000.0, reset_at=NULL WHERE singleton_id=1",
            (json.dumps(w_remote),),
        )
        conn_remote.commit()
    with sqlite3.connect(":memory:") as mem_conn:
        assert _weights(mem_conn) == normalize_fsrs_weights(w_remote)

    monkeypatch.setattr(fsrs_opt, "_discover_active_workspace_dbs", lambda: [])
    with sqlite3.connect(":memory:") as mem_conn:
        assert _weights(mem_conn) == DEFAULT_FSRS_WEIGHTS
