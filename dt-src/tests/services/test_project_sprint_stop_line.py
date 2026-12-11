"""Tests for M2-03 Learn+Build Project Sprint, StopLine, and SourceSliceRef."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from deeptutor.api.routers import mastery_path as mastery_path_router
from deeptutor.capabilities.mastery.tools import MasteryBuildTool, MasteryStatusTool
from deeptutor.learning.models import (
    KnowledgePoint,
    KnowledgeType,
    LearningModule,
    LearningProgress,
    SourceSliceRef,
    StopLineCriterion,
    StopLineSpec,
    TopicMetadata,
)
from deeptutor.learning.policy import map_summary
from deeptutor.learning.prompts import topic_generation_prompts
from deeptutor.learning.scheduler import SpacedRepetitionScheduler
from deeptutor.learning.service import LearningService, MasteryInteractionError
from deeptutor.learning.storage import LearningStore
from deeptutor.learning.topic_generation import generate_topic_draft, materialize_modules


def test_legacy_learning_models_backward_compatibility() -> None:
    """Legacy JSON payloads without M2-03 fields deserialize cleanly with defaults."""
    progress = LearningProgress.model_validate(
        {
            "book_id": "legacy_path",
            "name": "Legacy Algebra",
            "modules": [
                {
                    "id": "m1",
                    "name": "Equations",
                    "order": 0,
                    "knowledge_points": [
                        {
                            "id": "kp1",
                            "name": "Linear solve",
                            "type": "procedure",
                            "module_id": "m1",
                        }
                    ],
                }
            ],
        }
    )
    meta = TopicMetadata.model_validate({"path_id": "legacy_path", "goal": "Learn algebra"})
    assert progress.path_kind == "curriculum"
    assert progress.sprint_deliverable == ""
    assert progress.modules[0].stop_line is None
    assert progress.modules[0].source_slices == []
    assert meta.path_kind == "curriculum"
    assert meta.sprint_deliverable == ""


def test_service_toggle_and_verify_stop_line_transitions(tmp_path: Path) -> None:
    """LearningService updates stop_line status across criteria toggles and verification."""
    store = LearningStore(root=tmp_path)
    service = LearningService(store)
    progress = LearningProgress(
        book_id="sprint_01",
        name="Async Worker Sprint",
        path_kind="project_sprint",
        sprint_deliverable="Bounded asyncio worker CLI",
        modules=[
            LearningModule(
                id="m_open",
                name="Backpressure Core",
                order=0,
                knowledge_points=[
                    KnowledgePoint(
                        id="kp1",
                        name="Bounded queue",
                        type=KnowledgeType.PROCEDURE,
                        module_id="m_open",
                    )
                ],
                stop_line=StopLineSpec(
                    summary="Queue bounds memory and blocks producer when full",
                    criteria=[
                        StopLineCriterion(
                            criterion_id="c1",
                            text="Producer awaits when maxsize reached",
                            checked=False,
                        ),
                        StopLineCriterion(
                            criterion_id="c2",
                            text="Worker drains cleanly on shutdown",
                            checked=False,
                        ),
                    ],
                    anti_rabbit_hole_note="Skip distributed brokers.",
                    verification_prompt="Explain how maxsize prevents unbounded memory growth.",
                    verification_mode="open_check",
                ),
            ),
            LearningModule(
                id="m_self",
                name="CLI Smoke",
                order=1,
                knowledge_points=[
                    KnowledgePoint(
                        id="kp2",
                        name="CLI entrypoint",
                        type=KnowledgeType.PROCEDURE,
                        module_id="m_self",
                    )
                ],
                stop_line=StopLineSpec(
                    summary="Run CLI help and smoke run",
                    criteria=[
                        StopLineCriterion(
                            criterion_id="s1",
                            text="CLI exits with code 0",
                            checked=False,
                        )
                    ],
                    verification_mode="self_check_only",
                ),
            ),
        ],
    )
    service.save(progress)

    # Partial check stays in_progress
    after_c1 = service.toggle_stop_line_criterion("sprint_01", "m_open", "c1", True)
    assert after_c1.status == "in_progress"
    assert after_c1.criteria[0].checked is True

    # All checked on open_check -> self_checked
    after_c2 = service.toggle_stop_line_criterion("sprint_01", "m_open", "c2", True)
    assert after_c2.status == "self_checked"
    assert after_c2.verified_at is None

    # Verification pass -> verified
    verified = service.record_stop_line_verification(
        "sprint_01", "m_open", passed=True, feedback="Solid"
    )
    assert verified.status == "verified"
    assert verified.verified_at is not None

    # Unchecking reverts verified back to in_progress
    unchecked = service.toggle_stop_line_criterion("sprint_01", "m_open", "c1", False)
    assert unchecked.status == "in_progress"
    assert unchecked.verified_at is None

    # self_check_only auto-verifies when all criteria are checked
    self_checked = service.toggle_stop_line_criterion("sprint_01", "m_self", "s1", True)
    assert self_checked.status == "verified"
    assert self_checked.verified_at is not None

    with pytest.raises(MasteryInteractionError):
        service.toggle_stop_line_criterion("sprint_01", "missing_mod", "c1", True)
    with pytest.raises(MasteryInteractionError):
        service.toggle_stop_line_criterion("sprint_01", "m_open", "missing_crit", True)


def test_project_sprint_does_not_auto_enqueue_fsrs_review_queue(tmp_path: Path) -> None:
    """project_sprint skips automatic FSRS / review_queue scheduling by default."""
    store = LearningStore(root=tmp_path)
    service = LearningService(store)
    scheduler = SpacedRepetitionScheduler()
    kp = KnowledgePoint(
        id="kp_proc",
        name="Run benchmark script",
        type=KnowledgeType.PROCEDURE,
        module_id="m1",
    )
    kp_concept = KnowledgePoint(
        id="kp_conc",
        name="Explain backpressure",
        type=KnowledgeType.CONCEPT,
        module_id="m1",
    )
    progress = LearningProgress(
        book_id="sprint_no_fsrs",
        name="Sprint No FSRS",
        path_kind="project_sprint",
        sprint_deliverable="Benchmark CLI",
        modules=[
            LearningModule(
                id="m1",
                name="Milestone 1",
                order=0,
                knowledge_points=[kp, kp_concept],
            )
        ],
        knowledge_types={
            "kp_proc": KnowledgeType.PROCEDURE,
            "kp_conc": KnowledgeType.CONCEPT,
        },
    )
    service.save(progress)

    service.grade_and_record(
        progress,
        question_id="q1",
        knowledge_point_id="kp_proc",
        module_id="m1",
        user_answer="python bench.py",
        expected_answer="python bench.py",
        scheduler=scheduler,
    )
    service.record_qualitative(
        progress,
        "kp_conc",
        passed=True,
        evidence="Backpressure slows producers when queue capacity is saturated.",
        scheduler=scheduler,
    )
    reloaded = store.load("sprint_no_fsrs")
    assert reloaded is not None
    assert reloaded.repetition_states == {}
    assert reloaded.review_queue == []


def test_map_summary_and_topic_generation_project_sprint_fallback() -> None:
    """materialize_modules supplies deterministic StopLineSpec and map_summary exposes it."""
    sys_prompt, user_prompt = topic_generation_prompts(
        "en",
        name="BPE Sprint",
        goal="Build a tokenizer",
        sources_json="[]",
        module_limit=8,
        path_kind="project_sprint",
        sprint_deliverable="Pure-Python BPE tokenizer",
    )
    assert "3-5" in sys_prompt or "5" in sys_prompt
    assert "Pure-Python BPE tokenizer" in user_prompt
    assert "stop_line" in user_prompt

    modules = materialize_modules(
        "sprint_gen",
        [
            {
                "name": "Pair Merger",
                "objective": "Merge frequent adjacent byte pairs deterministically",
                "knowledge_points": [{"name": "Frequency counting", "type": "procedure"}],
                "source_slices": [
                    {
                        "material_id": "mat_1",
                        "label": "BPE Section",
                        "locator_from": 2,
                        "locator_to": 4,
                    }
                ],
            }
        ],
        path_kind="project_sprint",
        sprint_deliverable="Pure-Python BPE tokenizer",
        language="en",
    )
    assert len(modules) == 1
    assert modules[0].stop_line is not None
    assert 1 <= len(modules[0].stop_line.criteria) <= 3
    assert modules[0].stop_line.status == "in_progress"
    assert modules[0].source_slices == [
        SourceSliceRef(
            material_id="mat_1",
            label="BPE Section",
            locator_from=2,
            locator_to=4,
        )
    ]

    progress = LearningProgress(
        book_id="sprint_gen",
        name="BPE Sprint",
        path_kind="project_sprint",
        sprint_deliverable="Pure-Python BPE tokenizer",
        modules=modules,
    )
    summary = map_summary(progress)
    assert summary["path_kind"] == "project_sprint"
    assert summary["sprint_deliverable"] == "Pure-Python BPE tokenizer"
    assert summary["modules"][0]["stop_line"]["summary"] == modules[0].stop_line.summary
    assert len(summary["modules"][0]["source_slices"]) == 1


@pytest.mark.asyncio
async def test_generate_topic_draft_propagates_project_sprint(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """generate_topic_draft passes project_sprint context and returns stop_line modules."""

    async def _fake_complete(*, prompt: str, system_prompt: str, **_kwargs: Any) -> str:
        assert "PROJECT SPRINT" in prompt
        return json.dumps(
            {
                "description": "Ship a working BPE tokenizer in 3 milestones.",
                "modules": [
                    {
                        "name": "Milestone 1: Byte Vocab",
                        "objective": "Encode UTF-8 text into byte tokens",
                        "knowledge_points": [
                            {"name": "UTF-8 byte encoding", "type": "procedure"}
                        ],
                        "stop_line": {
                            "summary": "Round-trip ASCII and UTF-8 bytes without loss",
                            "criteria": [
                                {
                                    "criterion_id": "c1",
                                    "text": "UTF-8 byte encode/decode test passes",
                                    "checked": False,
                                }
                            ],
                            "anti_rabbit_hole_note": "Skip regex pre-tokenization.",
                            "verification_prompt": "Why start from 256 byte tokens?",
                            "verification_mode": "open_check",
                        },
                    }
                ],
            }
        )

    monkeypatch.setattr("deeptutor.learning.topic_generation.complete", _fake_complete)
    draft = await generate_topic_draft(
        name="BPE Tokenizer",
        goal="Build a pure-Python BPE tokenizer",
        sources=[],
        language="en",
        path_kind="project_sprint",
        sprint_deliverable="Pure-Python BPE tokenizer",
    )
    assert draft["path_kind"] == "project_sprint"
    assert draft["sprint_deliverable"] == "Pure-Python BPE tokenizer"
    assert draft["module_limit"] <= 5
    assert draft["modules"][0]["stop_line"]["criteria"][0]["criterion_id"] == "c1"


@pytest.mark.asyncio
async def test_mastery_build_and_status_tools_surface_project_sprint(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """MasteryBuildTool & MasteryStatusTool preserve and expose path_kind and stop_line."""
    store = LearningStore(root=tmp_path)
    service = LearningService(store)
    service.create_topic(
        "sprint_tool",
        name="Tool Sprint",
        modules=[],
        metadata=TopicMetadata(
            path_id="sprint_tool",
            goal="Ship a mini HTTP router",
            path_kind="project_sprint",
            sprint_deliverable="Mini HTTP router",
        ),
        sources=[],
    )
    monkeypatch.setattr("deeptutor.capabilities.mastery.tools._new_service", lambda: service)

    build_res = await MasteryBuildTool().execute(
        _mastery_path_id="sprint_tool",
        _mastery_session_mode="outline",
        path_kind="project_sprint",
        sprint_deliverable="Mini HTTP router",
        modules=[
            {
                "name": "Route Table",
                "objective": "Match static and param paths",
                "knowledge_points": [{"name": "Radix path split", "type": "procedure"}],
                "source_slices": [
                    {
                        "material_id": "http_notes",
                        "label": "Routing table",
                        "locator_from": 1,
                        "locator_to": 3,
                    }
                ],
            }
        ],
    )
    assert build_res.success is True, build_res.content
    build_payload = json.loads(build_res.content)
    assert build_payload["path_kind"] == "project_sprint"
    assert build_payload["sprint_deliverable"] == "Mini HTTP router"
    assert build_payload["map"]["modules"][0]["stop_line"] is not None

    status_res = await MasteryStatusTool().execute(
        _mastery_path_id="sprint_tool",
        _mastery_session_mode="study",
        _working_brief=True,
    )
    assert status_res.success is True, status_res.content
    brief = json.loads(status_res.content)
    assert brief["path_kind"] == "project_sprint"
    assert brief["sprint_deliverable"] == "Mini HTTP router"
    assert brief["current_stop_line"] is not None
    assert brief["map"]["modules"][0]["stop_line"] is not None
    assert len(brief["map"]["modules"][0]["source_slices"]) == 1


def test_stop_line_http_routes_and_offline_verify_fallback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """HTTP PATCH /stop-line and POST /stop-line/verify work with deterministic offline fallback."""
    store = LearningStore(root=tmp_path)
    service = LearningService(store)
    service.create_topic(
        "sprint_http_01",
        name="HTTP Sprint",
        modules=[
            LearningModule(
                id="m1",
                name="Queue Core",
                order=0,
                objective="Bound producer memory with asyncio.Queue",
                knowledge_points=[
                    KnowledgePoint(
                        id="kp1",
                        name="Bounded queue",
                        type=KnowledgeType.PROCEDURE,
                        module_id="m1",
                    )
                ],
                stop_line=StopLineSpec(
                    summary="Queue blocks producer when maxsize is full",
                    criteria=[
                        StopLineCriterion(
                            criterion_id="crit_1",
                            text="Queue blocks producer at maxsize",
                            checked=False,
                        )
                    ],
                    anti_rabbit_hole_note="Skip distributed brokers.",
                    verification_prompt="Explain how maxsize bounds memory.",
                    verification_mode="open_check",
                ),
            )
        ],
        metadata=TopicMetadata(
            path_id="sprint_http_01",
            goal="Build bounded queue",
            path_kind="project_sprint",
            sprint_deliverable="Bounded queue CLI",
        ),
        sources=[],
    )

    monkeypatch.setattr(mastery_path_router, "LearningStore", lambda: LearningStore(root=tmp_path))
    monkeypatch.setattr(
        "deeptutor.multi_user.learning_access.assert_learning_path_access",
        lambda _book_id: None,
    )

    async def _noop_cancel(_book_id: str) -> None:
        return None

    monkeypatch.setattr(mastery_path_router, "_cancel_active_learning_turn", _noop_cancel)

    app = FastAPI()
    app.include_router(mastery_path_router.router, prefix="/api/mastery-paths")
    client = TestClient(app)

    # Toggle criterion -> self_checked
    toggle = client.patch(
        "/api/mastery-paths/sprint_http_01/modules/m1/stop-line",
        json={"criterion_id": "crit_1", "checked": True},
    )
    assert toggle.status_code == 200, toggle.text
    assert toggle.json()["status"] == "self_checked"
    assert toggle.json()["criteria"][0]["checked"] is True

    # Simulate offline / LLM error to exercise deterministic fallback
    async def _offline_complete(**_kwargs: Any) -> str:
        raise RuntimeError("No LLM configured")

    monkeypatch.setattr("deeptutor.services.llm.complete", _offline_complete)

    # Clueless answer fails verification
    fail_resp = client.post(
        "/api/mastery-paths/sprint_http_01/modules/m1/stop-line/verify",
        json={"answer_text": "I don't know, skip this.", "language": "en"},
    )
    assert fail_resp.status_code == 200, fail_resp.text
    fail_body = fail_resp.json()
    assert fail_body["passed"] is False
    assert fail_body["suggest_advance"] is False
    assert fail_body["stop_line"]["status"] == "self_checked"

    # Substantive answer with domain terms passes verification
    pass_resp = client.post(
        "/api/mastery-paths/sprint_http_01/modules/m1/stop-line/verify",
        json={
            "answer_text": "Setting maxsize bounds memory because put() blocks the producer once the queue is full.",
            "language": "en",
        },
    )
    assert pass_resp.status_code == 200, pass_resp.text
    pass_body = pass_resp.json()
    assert pass_body["passed"] is True
    assert pass_body["suggest_advance"] is True
    assert pass_body["stop_line"]["status"] == "verified"
    assert pass_body["stop_line"]["verified_at"] is not None

    # Unknown module returns 404
    missing = client.patch(
        "/api/mastery-paths/sprint_http_01/modules/unknown/stop-line",
        json={"criterion_id": "crit_1", "checked": False},
    )
    assert missing.status_code == 404
