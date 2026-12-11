"""Tests for STEM placement Defect M, generic multi-hop ban, KST outer fringe,
tightened inferred_ancestor, F1 atomic cognition sync, and F3 teach_first default."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
import sqlite3
import sys
import time
import types
from pathlib import Path
from typing import Any

from deeptutor.learning.policy import next_objective
from deeptutor.learning.stem_placement import (
    PlacementSession,
    _anchors_converged,
    _apply_observation_to_posteriors,
    _grade_placement_response,
    commit_placement_session,
    compute_outer_fringe,
    materialize_placement_progress,
    should_stop_placement,
)
from deeptutor.learning.storage import LearningStore


@dataclass
class _FakeKC:
    atlas_kc_id: str
    subject_id: str = "j_chem"
    module_id: str = "m1"
    grade_band: str = "g9"
    name_zh: str = ""
    kp_type: str = "concept"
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
    name_en: str = "Chemistry"
    modules: list[_FakeMod] = field(default_factory=list)


class _FakeRegistry:
    def __init__(self, kcs: list[_FakeKC], subject_id: str = "j_chem") -> None:
        self._kcs = {kc.atlas_kc_id: kc for kc in kcs}
        self._subject_id = subject_id
        self._modules: dict[str, list[str]] = {}
        for kc in kcs:
            if kc.subject_id == subject_id:
                self._modules.setdefault(kc.module_id, []).append(kc.atlas_kc_id)

    def get_subject(self, subject_id: str) -> _FakeSubject:
        mods = [
            _FakeMod(module_id=mid, name_zh=mid, order=idx, kc_ids=kids)
            for idx, (mid, kids) in enumerate(self._modules.items(), start=1)
        ]
        return _FakeSubject(subject_id=subject_id, name_zh=subject_id, modules=mods)

    def iter_subject_kcs(self, subject_id: str) -> list[_FakeKC]:
        return [kc for kc in self._kcs.values() if kc.subject_id == subject_id]

    def get_external_prereqs(self, subject_id: str, max_hops: int = 2) -> list[_FakeKC]:
        return [kc for kc in self._kcs.values() if kc.subject_id != subject_id]

    def get_kc(self, kc_id: str) -> _FakeKC:
        return self._kcs[kc_id]


def test_defect_m_grading_mcq_priority_chem_case_and_decimal(monkeypatch: Any) -> None:
    """Defect M: MCQ matches key before option value, chemistry preserves formula case,
    subject_id/checker triggers dispatch, and numeric tolerance uses Decimal."""
    # 1. Key-before-value MCQ: option B's body equals "A", user enters "A" -> chooses label A (wrong, correct is B)
    mcq_tricky = {
        "question_type": "choice",
        "options": {"A": "WrongBody", "B": "A"},
        "correct_answer": "B",
        "distractor_misconceptions": {"A": "confused_key_body"},
    }

    class _View:
        def __init__(self, d: dict[str, Any]) -> None:
            for k, v in d.items():
                setattr(self, k, v)

    passed, misc = _grade_placement_response(_View(mcq_tricky), "A")
    assert passed is False
    assert misc == "confused_key_body"

    # 2. Chemistry preserves case: "CO" (carbon monoxide) != "Co" (cobalt)
    chem_short_wrong = {
        "question_type": "short",
        "subject_id": "j_chem",
        "correct_answer": "CO",
        "verifier_plugin": "",
        "checker": "",
    }
    monkeypatch.setitem(
        sys.modules,
        "deeptutor.services.practice.stem_verifiers",
        types.SimpleNamespace(dispatch_stem_answer=lambda *args, **kwargs: None),
    )
    assert _grade_placement_response(_View(chem_short_wrong), "Co") == (False, "")
    assert _grade_placement_response(_View(chem_short_wrong), "CO") == (True, "")

    # 3. subject_id / checker passed to dispatch_stem_answer even when verifier_plugin is empty
    captured: dict[str, Any] = {}

    class _DispRes:
        passed = True
        misconception_code = ""

    def _fake_dispatch(expected: str, answer: str, **kwargs: Any) -> _DispRes:
        captured["expected"] = expected
        captured["answer"] = answer
        captured.update(kwargs)
        return _DispRes()

    monkeypatch.setitem(
        sys.modules,
        "deeptutor.services.practice.stem_verifiers",
        types.SimpleNamespace(dispatch_stem_answer=_fake_dispatch),
    )
    short_with_checker = {
        "question_type": "short",
        "subject_id": "h_math",
        "verifier_plugin": "",
        "checker": "sympy_equiv",
        "correct_answer": "x^2",
        "prompt_zh": "求导",
    }
    assert _grade_placement_response(_View(short_with_checker), "x**2") == (True, "")
    assert captured["subject_id"] == "h_math"
    assert captured["checker"] == "sympy_equiv"

    # 4. Deterministic Decimal numeric fallback
    monkeypatch.setitem(
        sys.modules,
        "deeptutor.services.practice.stem_verifiers",
        types.SimpleNamespace(dispatch_stem_answer=lambda *args, **kwargs: None),
    )
    num_item = {
        "question_type": "short",
        "subject_id": "j_math",
        "correct_answer": "0.3",
    }
    assert _grade_placement_response(_View(num_item), str(Decimal("0.1") + Decimal("0.2"))) == (True, "")


def test_generic_multihop_ban_and_anchors_converged_no_deadlock() -> None:
    """Generic templates never propagate pass/fail/skip multi-hop, and unasked generic
    anchors never deadlock early-stop once dedicated anchors converge."""
    prereqs = {"child": ["mid"], "mid": ["root"], "root": []}
    children = {"root": ["mid"], "mid": ["child"], "child": []}
    base_post = {"root": 0.50, "mid": 0.50, "child": 0.50}

    # Skip on generic must NOT lower descendants
    after_skip = _apply_observation_to_posteriors(
        base_post,
        kc_id="root",
        passed=False,
        skipped=True,
        question_type="choice",
        prereqs=prereqs,
        children=children,
        direct_results={"root": False},
        skipped_kcs={"root"},
        template_quality="generic",
    )
    assert after_skip["mid"] == 0.50
    assert after_skip["child"] == 0.50

    # Early-stop deadlock fix: dedicated anchors converged, generic anchors unasked at 0.50
    session = PlacementSession(
        session_id="plc_deadlock1234",
        subject_id="j_math",
        target_kc_ids=["ded1", "ded2", "gen1", "gen2"],
        ext_kc_ids=["ext1", "ext2"],
        all_kc_ids=["ded1", "ded2", "gen1", "gen2", "ext1", "ext2"],
        kc_meta={
            "ded1": {"placement_anchor": True, "template_quality": "dedicated_verified"},
            "ded2": {"placement_anchor": True, "template_quality": "dedicated_verified"},
            "gen1": {"placement_anchor": True, "template_quality": "generic"},
            "gen2": {"placement_anchor": True, "template_quality": "generic"},
            "ext1": {"placement_anchor": True, "template_quality": "dedicated_verified", "is_external_prereq": True},
            "ext2": {"placement_anchor": True, "template_quality": "dedicated_verified", "is_external_prereq": True},
        },
        posteriors={"ded1": 0.91, "ded2": 0.90, "gen1": 0.50, "gen2": 0.50, "ext1": 0.92, "ext2": 0.92},
        asked_kc_ids=["ded1", "ded2", "ext1", "ext2", "k5", "k6", "k7", "k8"],
        direct_results={"ded1": True, "ded2": True, "ext1": True, "ext2": True},
    )
    assert _anchors_converged(session) is True
    assert should_stop_placement(session) is True


def test_outer_fringe_and_tightened_inferred_ancestor() -> None:
    """ALEKS KST compute_outer_fringe + inferred_ancestor requires >=0.90, <=2 hops,
    spot_check_due_at == now + 2*86400, and populates confidence_tier + outer_fringe_snapshot."""
    fringe = compute_outer_fringe(
        ["k1", "k2", "k3", "k_folded"],
        {"k1": [], "k2": ["k1"], "k3": ["k2"], "k_folded": []},
        mastered_or_exempted_ids={"k1"},
        folded_kc_ids={"k_folded"},
    )
    assert fringe == ["k2"]

    # Chain: k0 -> k1 -> k2 -> k3 (k0 is 3 hops from k3; k1 is 2 hops; k2 is 1 hop)
    kcs = [
        _FakeKC("j_math.k0"),
        _FakeKC("j_math.k1", prerequisite_ids=("j_math.k0",)),
        _FakeKC("j_math.k2", prerequisite_ids=("j_math.k1",)),
        _FakeKC("j_math.k3", prerequisite_ids=("j_math.k2",)),
        _FakeKC("j_math.k4", prerequisite_ids=("j_math.k3",)),
    ]
    for kc in kcs:
        kc.subject_id = "j_math"
    reg = _FakeRegistry(kcs, subject_id="j_math")
    now = 1_700_000_000.0
    session = PlacementSession(
        session_id="plc_tight999999",
        subject_id="j_math",
        target_kc_ids=[kc.atlas_kc_id for kc in kcs],
        all_kc_ids=[kc.atlas_kc_id for kc in kcs],
        prereqs={kc.atlas_kc_id: list(kc.prerequisite_ids) for kc in kcs},
        children={
            "j_math.k0": ["j_math.k1"],
            "j_math.k1": ["j_math.k2"],
            "j_math.k2": ["j_math.k3"],
            "j_math.k3": ["j_math.k4"],
            "j_math.k4": [],
        },
        kc_meta={kc.atlas_kc_id: {"template_quality": "dedicated_verified", "tier": "A"} for kc in kcs},
        # k2=0.91 (>=0.90, 1 hop), k1=0.88 (<0.90, 2 hops -> blocked), k0=0.95 (3 hops -> blocked)
        posteriors={
            "j_math.k0": 0.95,
            "j_math.k1": 0.88,
            "j_math.k2": 0.91,
            "j_math.k3": 0.92,
            "j_math.k4": 0.50,
        },
        direct_results={"j_math.k3": True},
        asked_kc_ids=["j_math.k3"],
        history=[{"atlas_kc_id": "j_math.k3", "passed": True, "skipped": False, "observed_at": now}],
    )
    prog = materialize_placement_progress(session, registry=reg, now=now)
    assert set(prog.placement_test_outs) == {"j_math.k2", "j_math.k3"}
    anc_out = prog.placement_test_outs["j_math.k2"]
    assert anc_out.mode == "inferred_ancestor"
    assert anc_out.spot_check_due_at == now + 2 * 86400.0
    assert anc_out.confidence_tier in {"high", "medium", "low"}
    # k0 (3 hops) and k1 (<0.90) are unmastered: k0 has no prereqs -> outer_fringe = ["j_math.k0", "j_math.k4"]
    assert prog.outer_fringe_ids == ["j_math.k0", "j_math.k4"]
    assert anc_out.outer_fringe_snapshot == ["j_math.k0", "j_math.k4"]


def test_f1_atomic_cognition_sync_and_f3_teach_first_default(tmp_path: Path) -> None:
    """F1: commit_placement_session atomically writes PlacementItemAttempt events & updates
    learner_kc_state idempotently. F3: zero-base/unverified placement defaults to teach_first."""
    kcs = [
        _FakeKC("j_math.k1", subject_id="j_math", template_quality="generic"),
        _FakeKC("j_math.k2", subject_id="j_math", template_quality="dedicated_verified", prerequisite_ids=("j_math.k1",)),
    ]
    reg = _FakeRegistry(kcs, subject_id="j_math")
    now = time.time()
    session = PlacementSession(
        session_id="plc_f1f3abcdef",
        subject_id="j_math",
        book_id="book_f1_f3",
        target_kc_ids=["j_math.k1", "j_math.k2"],
        all_kc_ids=["j_math.k1", "j_math.k2"],
        prereqs={"j_math.k1": [], "j_math.k2": ["j_math.k1"]},
        children={"j_math.k1": ["j_math.k2"], "j_math.k2": []},
        kc_meta={
            "j_math.k1": {"template_quality": "generic", "question_type": "choice", "tier": "A"},
            "j_math.k2": {"template_quality": "dedicated_verified", "question_type": "short", "tier": "A"},
        },
        posteriors={"j_math.k1": 0.40, "j_math.k2": 0.20},
        direct_results={"j_math.k1": False, "j_math.k2": False},
        asked_kc_ids=["j_math.k1", "j_math.k2"],
        history=[
            {
                "atlas_kc_id": "j_math.k1",
                "passed": False,
                "skipped": False,
                "misconception_code": "",
                "template_quality": "generic",
                "question_type": "choice",
                "posterior_after": 0.40,
                "observed_at": now,
            },
            {
                "atlas_kc_id": "j_math.k2",
                "passed": False,
                "skipped": False,
                "misconception_code": "sign_error",
                "template_quality": "dedicated_verified",
                "question_type": "short",
                "posterior_after": 0.20,
                "observed_at": now + 1,
            },
        ],
    )
    store = LearningStore(root=tmp_path / "learning")
    cog_db = tmp_path / "cognition.sqlite"
    store_dir = tmp_path / "plc_sessions"

    prog = commit_placement_session(
        session,
        registry=reg,
        learning_store=store,
        cognition_db_path=cog_db,
        store_dir=store_dir,
    )
    # F3: zero test-outs and zero verified direct passes -> teach_first default
    assert prog.learner_profile is not None
    assert prog.learner_profile.teaching_strategy == "teach_first"
    step = next_objective(prog)
    assert step.action == "teach"

    # F1: cognition DB contains both placement events and updated learner_kc_state
    with sqlite3.connect(cog_db) as conn:
        ev_rows = conn.execute(
            "SELECT event_id, kc_id, grading_tier, is_correct FROM cognitive_evidence_log ORDER BY observed_at"
        ).fetchall()
        assert len(ev_rows) == 2
        assert ev_rows[0][1:] == ("j_math.k1", "llm_unconfirmed", 0)
        assert ev_rows[1][1:] == ("j_math.k2", "deterministic", 0)
        st_rows = conn.execute(
            "SELECT kc_id, total_attempts, verified_attempts FROM learner_kc_state WHERE kc_id IN ('j_math.k1', 'j_math.k2') ORDER BY kc_id"
        ).fetchall()
        assert st_rows == [("j_math.k1", 1, 0), ("j_math.k2", 1, 1)]

    # Re-committing same session is strictly idempotent (no duplicate events)
    commit_placement_session(
        session,
        registry=reg,
        learning_store=store,
        cognition_db_path=cog_db,
        store_dir=store_dir,
    )
    with sqlite3.connect(cog_db) as conn:
        cnt = conn.execute("SELECT COUNT(*) FROM cognitive_evidence_log").fetchone()[0]
        assert cnt == 2
