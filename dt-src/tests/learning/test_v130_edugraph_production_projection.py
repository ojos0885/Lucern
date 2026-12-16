"""Production integration tests for v1.3.0 EduGraph dual-role mastery projection."""

from __future__ import annotations

import asyncio
import json

from deeptutor.learning.models import LearningProgress
from deeptutor.learning.service import LearningService
from deeptutor.tools.edugraph_tools import PlanRemediationPathTool


def _make_progress() -> LearningProgress:
    return LearningProgress(
        book_id="book_edugraph_v130",
        book_name="Calculus & Linear Algebra",
        mastery_levels={
            "h_math.u01.t01.s1": 0.90,
            "u_calc.u01.t01.s1": 0.80,
        },
        knowledge_types={
            "h_math.u01.t01.s1": "concept",
            "u_calc.u01.t01.s1": "procedure",
        },
    )


def test_abstained_open_scene_evidence_strictly_never_deducts_prerequisite() -> None:
    svc = LearningService()
    progress = _make_progress()

    ev, projected = svc.record_open_scene_evidence(
        progress,
        question_target_kc="u_calc.u01.t01.s1",
        result="incorrect",
        source="chat",
        learner_issue_kc="h_math.u01.t01.s1",  # Even if caller passes a prereq KC...
        learner_issue_status="abstained",      # ...abstention MUST clear it & keep prereq untouched!
        evidence_id="ev_abstain_1",
    )

    assert ev.learner_issue_status == "abstained"
    assert ev.learner_issue_kc is None
    assert progress.mastery_levels["h_math.u01.t01.s1"] == 0.90
    assert projected["u_calc.u01.t01.s1"]["abstained_event_count"] == 1
    assert "h_math.u01.t01.s1" not in projected


def test_grounded_open_scene_evidence_applies_bounded_prereq_remediation_signal() -> None:
    svc = LearningService()
    progress = _make_progress()

    ev, projected = svc.record_open_scene_evidence(
        progress,
        question_target_kc="u_calc.u01.t01.s1",
        result="incorrect",
        source="reading",
        learner_issue_kc="h_math.u01.t01.s1",
        learner_issue_status="grounded",
        misconception_code="sign_flip_chain_rule",
        evidence_id="ev_grounded_1",
    )

    assert ev.learner_issue_status == "grounded"
    assert ev.learner_issue_kc == "h_math.u01.t01.s1"
    assert projected["h_math.u01.t01.s1"]["grounded_issue_hits"] == 1
    assert "sign_flip_chain_rule" in projected["h_math.u01.t01.s1"]["misconception_codes"]
    # Prerequisite mastery receives bounded 0.75 damping (0.90 -> 0.675), never zeroed out
    assert progress.mastery_levels["h_math.u01.t01.s1"] == 0.675

    # Idempotent replay with same evidence_id does NOT double-deduct!
    svc.record_open_scene_evidence(
        progress,
        question_target_kc="u_calc.u01.t01.s1",
        result="incorrect",
        source="reading",
        learner_issue_kc="h_math.u01.t01.s1",
        learner_issue_status="grounded",
        evidence_id="ev_grounded_1",
    )
    assert progress.mastery_levels["h_math.u01.t01.s1"] == 0.675

    # build_edugraph_learner_state exposes projected weak_kc_ids cleanly for remediation planner
    state = svc.build_edugraph_learner_state(progress)
    assert state["grounded_issue_hits"]["h_math.u01.t01.s1"] == 1
    assert "h_math.u01.t01.s1" in state["weak_kc_ids"]


def test_plan_remediation_path_tool_projects_live_evidence_events() -> None:
    tool = PlanRemediationPathTool()

    async def _run() -> dict:
        res = await tool.execute(
            target_kc="u_calc.u02.t01.s1",
            learner_state={
                "evidence_events": [
                    {
                        "evidence_id": "e1",
                        "question_target_kc": "u_calc.u02.t01.s1",
                        "result": "incorrect",
                        "learner_issue_status": "grounded",
                        "learner_issue_kc": "u_calc.u01.t01.s1",
                        "timestamp": 100.0,
                    },
                    {
                        "evidence_id": "e2",
                        "question_target_kc": "u_calc.u02.t01.s1",
                        "result": "incorrect",
                        "learner_issue_status": "abstained",
                        "learner_issue_kc": "h_math.u01.t01.s1",
                        "timestamp": 101.0,
                    },
                ]
            },
            max_hops=2,
        )
        assert res.success is True
        return json.loads(res.content)

    payload = asyncio.run(_run())
    assert payload["found"] is True
    assert payload["target_kc"] == "u_calc.u02.t01.s1"
