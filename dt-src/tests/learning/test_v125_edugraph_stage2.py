"""Tests for Lucern v1.2.5 EduGraph Stage 2 (100% Apache-2.0 clean-room).

Covers:
- Reinforced cross-subject bridges (`j_math` <-> `j_phys`/`j_chem` + `u_calc` <-> `h_phys`/`h_chem`)
  without mutating the canonical 177-edge `CROSS_SUBJECT_BRIDGE_SPECS` invariant.
- 0 cycles in hard & soft bridge topology; < 80 KB `cross_subject_skeleton.json`.
- Read-only agent tools (`search_concept`, `get_prereq_neighborhood`, `plan_remediation_path`)
  registered cleanly in built-in tool registry & prompt hints (en + zh), preferring mounted packs
  and degrading gracefully to skeleton with `download_hint` on 0-pack cold start (never 404).
- Dual-role grounding (`question_target_kc` / `learner_issue_kc` / `learner_issue_status`)
  in `LearningEvidence`, `AssessmentRecord`, `Verdict.receipt`, and
  `project_learner_mastery_from_evidence`, proving `abstained` NEVER deducts prerequisite mastery.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from deeptutor.learning.assessment import AssessmentRecord
from deeptutor.learning.atlas.bridge_resolver import (
    ALL_CROSS_SUBJECT_BRIDGE_SPECS,
    CROSS_SUBJECT_BRIDGE_SPECS,
    STAGE2_CROSS_SUBJECT_BRIDGE_SPECS,
    check_bridge_topology,
    get_cross_subject_skeleton,
    list_bridges_for_subject,
)
from deeptutor.learning.atlas.edugraph_query import (
    get_prereq_neighborhood,
    plan_remediation_path,
    search_concept,
)
from deeptutor.learning.atlas.loader import AtlasRegistry, get_atlas_registry
from deeptutor.learning.mastery import project_learner_mastery_from_evidence
from deeptutor.learning.models import LearningEvidence
from deeptutor.learning.semantic_assessment import Verdict
from deeptutor.tools.builtin import (
    BUILTIN_TOOL_NAMES,
    CONFIGURABLE_BUILTIN_TOOL_NAMES,
)
from deeptutor.tools.builtin_specs import BUILTIN_TOOL_SPEC_BY_NAME
from deeptutor.tools.edugraph_tools import (
    EDUGRAPH_TOOL_NAMES,
    GetPrereqNeighborhoodTool,
    PlanRemediationPathTool,
    SearchConceptTool,
)

_ATLAS_DIR = Path(__file__).resolve().parents[2] / "deeptutor" / "learning" / "atlas"


def test_stage2_bridges_expand_jmath_to_jphys_jchem_without_cycles_or_legacy_regression() -> None:
    """Canonical 177-edge list stays untouched; Stage 2 adds verified j_math <-> j_phys/j_chem bridges."""
    assert len(CROSS_SUBJECT_BRIDGE_SPECS) == 177
    assert len(STAGE2_CROSS_SUBJECT_BRIDGE_SPECS) >= 10
    assert len(ALL_CROSS_SUBJECT_BRIDGE_SPECS) == len(CROSS_SUBJECT_BRIDGE_SPECS) + len(
        STAGE2_CROSS_SUBJECT_BRIDGE_SPECS
    )

    stage2_pairs = {(b.source_subject, b.target_subject) for b in STAGE2_CROSS_SUBJECT_BRIDGE_SPECS}
    assert ("j_phys", "j_math") in stage2_pairs or ("j_math", "j_phys") in stage2_pairs
    assert ("j_chem", "j_math") in stage2_pairs or ("j_math", "j_chem") in stage2_pairs

    # Verify every single Stage 2 bridge resolves cleanly against real v2 atlas & has 0 cycles!
    reg = get_atlas_registry()
    topo = check_bridge_topology(ALL_CROSS_SUBJECT_BRIDGE_SPECS, registry=reg, include_soft=True)
    assert topo["ok"] is True, f"Topology violation detected: {topo}"
    for b in STAGE2_CROSS_SUBJECT_BRIDGE_SPECS:
        assert reg.get_kc_or_none(b.source_kc_id) is not None
        for tgt in b.target_v2_ids:
            assert reg.get_kc_or_none(tgt) is not None

    # Verify j_math bridges are discoverable via helper
    jmath_bridges = list_bridges_for_subject("j_math")
    assert len(jmath_bridges["applications"]) >= 8


def test_cross_subject_skeleton_under_80kb_and_apache2_cleanroom() -> None:
    skeleton_path = _ATLAS_DIR / "cross_subject_skeleton.json"
    assert skeleton_path.is_file()
    size_bytes = skeleton_path.stat().st_size
    assert size_bytes < 80 * 1024, f"Skeleton must stay < 80 KB, got {size_bytes} bytes"

    sk = get_cross_subject_skeleton()
    assert sk["schema_version"] == "lucern.cross_subject_skeleton.v1"
    assert len(sk["subjects"]) == 10
    assert len(sk["edges"]) == len(ALL_CROSS_SUBJECT_BRIDGE_SPECS)
    assert len(sk["concepts"]) >= 200
    # Strict Apache-2.0 clean-room check: no CC BY-SA 4.0 contamination anywhere
    raw_text = skeleton_path.read_text(encoding="utf-8")
    assert "CC BY-SA" not in raw_text
    assert "cc-by-sa" not in raw_text.lower()


def test_edugraph_queries_work_with_zero_installed_packs_and_never_404(tmp_path: Path) -> None:
    """Even with 0 built-in / 0 downloaded subject packs, all 3 EduGraph queries degrade
    cleanly to `cross_subject_skeleton.json` with actionable download hints."""
    empty_atlas = tmp_path / "empty_atlas"
    empty_atlas.mkdir(parents=True)
    # Copy only shared metadata & skeleton (0 subjects)
    for name in ("cross_subject_skeleton.json", "atlas_catalog.json"):
        (empty_atlas / name).write_bytes((_ATLAS_DIR / name).read_bytes())

    zero_reg = AtlasRegistry(v2_root=empty_atlas)
    assert zero_reg.iter_subjects() == []

    # 1. search_concept degrades to skeleton with download hints
    sr = search_concept("欧姆定律", registry=zero_reg)
    assert sr["total"] >= 1
    assert sr["results"][0]["source"] == "skeleton"
    assert sr["results"][0]["pack_installed"] is False
    assert len(sr["uninstalled_subjects"]) >= 1

    # 2. get_prereq_neighborhood (hops=1..3) degrades cleanly without raising
    sk = get_cross_subject_skeleton()
    sample_edge = next(e for e in sk["edges"] if e["target_subject"] == "j_math")
    sample_target_kc = sample_edge["target_kc_ids"][0]
    nb = get_prereq_neighborhood(sample_edge["source_kc_id"], hops=2, registry=zero_reg)
    assert nb["found"] is True
    assert nb["root"]["source"] == "skeleton"
    assert nb["root"]["pack_installed"] is False
    assert nb["root"]["download_hint"]["subject_id"] == sample_edge["source_subject"]
    assert any(n["kc_id"] == sample_target_kc for n in nb["prerequisites"])

    # Unknown KC ID returns structured found=False (never raises 404/KeyError)
    missing = get_prereq_neighborhood("nonexistent.u99.t99.s9", hops=1, registry=zero_reg)
    assert missing["found"] is False

    # 3. plan_remediation_path orders prerequisites before target and provides download hints
    rem = plan_remediation_path(
        sample_edge["source_kc_id"],
        learner_state={sample_target_kc: 0.25},
        max_hops=3,
        registry=zero_reg,
    )
    assert rem["found"] is True
    assert len(rem["steps"]) >= 1
    assert rem["steps"][-1]["kc_id"] == sample_edge["source_kc_id"]
    assert any(s["kc_id"] == sample_target_kc for s in rem["steps"])
    assert len(rem["uninstalled_subjects"]) >= 1


def test_edugraph_tools_registered_and_executable_async() -> None:
    """All 3 read-only EduGraph tools pass consistency checks, have en/zh hints, and execute."""
    for name in EDUGRAPH_TOOL_NAMES:
        assert name in BUILTIN_TOOL_NAMES
        assert name in CONFIGURABLE_BUILTIN_TOOL_NAMES
        instantiated = BUILTIN_TOOL_SPEC_BY_NAME[name].create()
        assert instantiated.name == name

    t_search = SearchConceptTool()
    t_neigh = GetPrereqNeighborhoodTool()
    t_plan = PlanRemediationPathTool()

    for tool in (t_search, t_neigh, t_plan):
        for lang in ("en", "zh"):
            hints = tool.get_prompt_hints(language=lang)
            assert hints.when_to_use or hints.guidelines

    async def _run() -> None:
        r1 = await t_search.execute(query="极限", subject_id="u_calc", limit=5)
        assert r1.success is True
        p1 = json.loads(r1.content)
        assert p1["total"] >= 1
        target_kc = p1["results"][0]["kc_id"]

        r2 = await t_neigh.execute(kc_id=target_kc, hops=2)
        assert r2.success is True
        p2 = json.loads(r2.content)
        assert p2["found"] is True

        r3 = await t_plan.execute(target_kc=target_kc, learner_state={target_kc: 0.3}, max_hops=2)
        assert r3.success is True
        p3 = json.loads(r3.content)
        assert p3["found"] is True
        assert p3["target_kc"] == target_kc

        # Empty query fails gracefully
        r_bad = await t_search.execute(query="")
        assert r_bad.success is False

    asyncio.run(_run())


def test_dual_role_grounding_and_explicit_abstention_never_deducts_prereqs() -> None:
    """EduGraph Stage 2 dual-role invariant:
    - `learner_issue_status='abstained'` MUST clear `learner_issue_kc` and NEVER deduct prereq score.
    - `learner_issue_status='grounded'` with explicit `learner_issue_kc` records bounded prereq signal.
    """
    # 1. LearningEvidence validator enforces invariant even if caller passes a bogus issue_kc with abstained
    ev_abstained = LearningEvidence(
        knowledge_point_id="u_calc.u02.t01.s1",
        result="incorrect",
        question_target_kc="u_calc.u02.t01.s1",
        learner_issue_kc="h_math.u05.t01.s1",
        learner_issue_status="abstained",
    )
    assert ev_abstained.learner_issue_status == "abstained"
    assert ev_abstained.learner_issue_kc is None

    # Passing grounded without an issue_kc automatically coerces to abstained
    ev_empty_grounded = LearningEvidence(
        knowledge_point_id="u_calc.u02.t01.s1",
        result="incorrect",
        learner_issue_kc="",
        learner_issue_status="grounded",
    )
    assert ev_empty_grounded.learner_issue_status == "abstained"
    assert ev_empty_grounded.learner_issue_kc is None

    # 2. AssessmentRecord carries dual-role fields cleanly
    rec = AssessmentRecord(
        question_id="q_dual_001",
        session_id="sess_dual_001",
        question="Compute d/dx sin(x^2)",
        knowledge_point_id="u_calc.u02.t01.s1",
        is_correct=False,
        question_target_kc="u_calc.u02.t01.s1",
        learner_issue_kc="h_math.u05.t01.s1",
        learner_issue_status="grounded",
    )
    assert rec.learner_issue_status == "grounded"
    assert rec.learner_issue_kc == "h_math.u05.t01.s1"

    # 3. Verdict.receipt() emits dual-role fields with explicit abstention default
    verdict_abstain = Verdict(
        result="incorrect",
        confidence=0.92,
        feedback="Check your chain rule step.",
    )
    verdict_abstain._question_target_kc = "u_calc.u02.t01.s1"
    verdict_abstain._learner_issue_kc = None
    verdict_abstain._learner_issue_status = "abstained"
    rcpt = verdict_abstain.receipt()
    assert rcpt["question_target_kc"] == "u_calc.u02.t01.s1"
    assert rcpt["learner_issue_status"] == "abstained"
    assert rcpt["learner_issue_kc"] is None

    # Grounded verdict receipt propagates grounded status & issue KC cleanly
    verdict_grounded = Verdict(
        result="incorrect",
        confidence=0.95,
        feedback="Missing inner derivative factor.",
    )
    verdict_grounded._question_target_kc = "u_calc.u02.t01.s1"
    verdict_grounded._learner_issue_kc = "h_math.u05.t01.s1"
    verdict_grounded._learner_issue_status = "grounded"
    rcpt_g = verdict_grounded.receipt()
    assert rcpt_g["learner_issue_status"] == "grounded"
    assert rcpt_g["learner_issue_kc"] == "h_math.u05.t01.s1"

    # 4. Projection proof: abstained incorrect event on target MUST NOT deduct prerequisite KC!
    prereq_kc = "h_math.u05.t01.s1"
    target_kc = "u_calc.u02.t01.s1"
    base_events = [
        LearningEvidence(
            knowledge_point_id=prereq_kc,
            result="correct",
            timestamp=100.0,
            question_target_kc=prereq_kc,
        ),
        LearningEvidence(
            knowledge_point_id=prereq_kc,
            result="correct",
            timestamp=200.0,
            question_target_kc=prereq_kc,
        ),
    ]
    baseline = project_learner_mastery_from_evidence(base_events)
    baseline_prereq_score = baseline[prereq_kc]["mastery_score"]

    # Add an incorrect event on target_kc with abstained root cause
    with_abstained = project_learner_mastery_from_evidence(
        [
            *base_events,
            LearningEvidence(
                knowledge_point_id=target_kc,
                result="incorrect",
                timestamp=300.0,
                question_target_kc=target_kc,
                learner_issue_kc=prereq_kc,  # validator clears this because status == abstained!
                learner_issue_status="abstained",
            ),
        ]
    )
    # Prereq mastery MUST be 100% untouched!
    assert with_abstained[prereq_kc]["mastery_score"] == baseline_prereq_score
    assert with_abstained[prereq_kc]["grounded_issue_hits"] == 0
    assert with_abstained[target_kc]["abstained_event_count"] == 1

    # Now add a genuinely grounded root cause on prereq_kc -> bounded deduction applies
    with_grounded = project_learner_mastery_from_evidence(
        [
            *base_events,
            LearningEvidence(
                knowledge_point_id=target_kc,
                result="incorrect",
                timestamp=300.0,
                question_target_kc=target_kc,
                learner_issue_kc=prereq_kc,
                learner_issue_status="grounded",
                misconception_code="chain_rule_inner_deriv",
            ),
        ]
    )
    assert with_grounded[prereq_kc]["grounded_issue_hits"] == 1
    assert with_grounded[prereq_kc]["mastery_score"] < baseline_prereq_score
    assert "chain_rule_inner_deriv" in with_grounded[prereq_kc]["misconception_codes"]

    # Same-KC grounded issue (learner_issue_kc == question_target_kc) MUST NOT double-deduct target_kc!
    same_kc_events = [
        LearningEvidence(
            knowledge_point_id=target_kc,
            result="correct",
            timestamp=100.0,
            question_target_kc=target_kc,
        ),
        LearningEvidence(
            knowledge_point_id=target_kc,
            result="incorrect",
            timestamp=200.0,
            question_target_kc=target_kc,
            learner_issue_kc=target_kc,
            learner_issue_status="grounded",
        ),
    ]
    abstained_same_events = [
        LearningEvidence(
            knowledge_point_id=target_kc,
            result="correct",
            timestamp=100.0,
            question_target_kc=target_kc,
        ),
        LearningEvidence(
            knowledge_point_id=target_kc,
            result="incorrect",
            timestamp=200.0,
            question_target_kc=target_kc,
            learner_issue_status="abstained",
        ),
    ]
    same_proj = project_learner_mastery_from_evidence(same_kc_events)
    abst_proj = project_learner_mastery_from_evidence(abstained_same_events)
    assert same_proj[target_kc]["grounded_issue_hits"] == 0
    assert same_proj[target_kc]["mastery_score"] == abst_proj[target_kc]["mastery_score"]


def test_stage2_bridges_surface_in_knowledge_map_with_uninstalled_download_hint(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Stage 2 bridges (e.g. j_phys -> j_math) appear in `build_knowledge_map_for_path`
    even when `j_math` is uninstalled, providing pack install metadata for the tree popover."""
    from deeptutor.api.routers import mastery_path
    from deeptutor.learning.models import KnowledgePoint, KnowledgeType, LearningModule, LearningProgress
    from deeptutor.learning.storage import LearningStore

    # Mount only j_phys in an isolated registry (j_math is NOT installed!)
    partial_atlas = tmp_path / "partial_atlas"
    partial_atlas.mkdir(parents=True)
    for fname in ("atlas_catalog.json", "cross_subject_skeleton.json"):
        (partial_atlas / fname).write_bytes((_ATLAS_DIR / fname).read_bytes())
    import shutil

    shutil.copytree(_ATLAS_DIR / "subjects" / "j_phys", partial_atlas / "subjects" / "j_phys")
    partial_reg = AtlasRegistry(v2_root=partial_atlas)
    assert partial_reg.is_subject_installed("j_phys")
    assert not partial_reg.is_subject_installed("j_math")

    monkeypatch.setattr("deeptutor.learning.atlas.loader.get_atlas_registry", lambda: partial_reg)

    store = LearningStore(root=tmp_path / "learning_store")
    progress = LearningProgress(
        book_id="j_phys_stage2_test",
        name="初中物理",
        atlas_subject_id="j_phys",
        modules=[
            LearningModule(
                id="j_phys.u05",
                name="质量与密度",
                order=1,
                knowledge_points=[
                    KnowledgePoint(
                        id="j_phys.u05.t04.s1",
                        atlas_kc_id="j_phys.u05.t04.s1",
                        name="密度图像",
                        type=KnowledgeType.CONCEPT,
                        module_id="j_phys.u05",
                    )
                ],
            )
        ],
    )
    store.save(progress)
    kmap = mastery_path.build_knowledge_map_for_path(
        "j_phys_stage2_test",
        learning_store=store,
    )
    jmath_bridges = [
        b
        for b in kmap.get("cross_subject_bridges") or []
        if b.get("source_kc_id") == "j_phys.u05.t04.s1" and b.get("target_subject_id") == "j_math"
    ]
    assert len(jmath_bridges) >= 1
    assert jmath_bridges[0]["target_pack_installed"] is False
    assert int(jmath_bridges[0]["target_pack_size_bytes"] or 0) > 0
