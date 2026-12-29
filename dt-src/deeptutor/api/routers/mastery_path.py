"""Guided Learning API Router."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager, contextmanager, suppress
import html
import json
import os
from pathlib import Path
import re
import threading
import time
from typing import Annotated, Literal
import uuid

from fastapi import APIRouter, HTTPException, Query, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, ConfigDict, Field, StrictInt
from pydantic import ValidationError as PydanticValidationError

from deeptutor.api.contracts.responses import mastery as mastery_responses
from deeptutor.api.contracts.responses import session_director as sd_responses
from deeptutor.learning import policy as learning_policy
from deeptutor.learning import prompts as learning_prompts
from deeptutor.learning.models import (
    CbmConfidence,
    KaoyanTrack,
    KnowledgePoint,
    KnowledgeTier,
    KnowledgeType,
    LearningModule,
    LearningProgress,
    MasteryInteraction,
    MasteryTopic,
    PathKind,
    ReadingLearningRecords,
    ReviewStrategyTemplate,
    SourceSliceRef,
    StopLineSpec,
    TopicMetadata,
    TopicSource,
    TopicSourceKind,
    normalize_template_quality,
)
from deeptutor.learning.objective_relations import (
    ObjectiveRelationError,
    RelationRefs,
    normalize_refs,
)
from deeptutor.learning.service import LearningService
from deeptutor.learning.storage import LearningStore
from deeptutor.learning.topic_generation import MAX_MODULE_LIMIT
from deeptutor.services.settings.interface_settings import get_response_language
from deeptutor.utils.json_parser import parse_json_response

_DEFAULT_LEARNING_STORE_CLS = LearningStore

router = APIRouter()
ws_router = APIRouter()

#: Signals that change what a topic screen shows without advancing the path's
#: revision, so they are forwarded even when the durable event tail is empty.
#: A conversation joining or leaving the topic changes its session list; a
#: deleted topic changes everything.
_SCREEN_ONLY_SIGNALS = frozenset({"session.bound", "session.released", "topic.deleted"})


def get_learning_service() -> LearningService:
    # Create a fresh store + service per request to avoid object-level race conditions.
    store = LearningStore()
    return LearningService(store)


def _turn_application_service():
    from deeptutor.app.container import get_application_container

    return get_application_container().turns


def _validate_book_id(book_id: str) -> None:
    """Reject empty/path-traversal book ids and enforce multi-user learning-path ACL."""
    if not book_id or ".." in book_id or "/" in book_id or "\\" in book_id or ":" in book_id:
        raise HTTPException(status_code=400, detail="Invalid book_id")
    from deeptutor.multi_user.learning_access import assert_learning_path_access

    try:
        assert_learning_path_access(book_id)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc


def _assert_topic_sources_allowed(sources: list[TopicSource]) -> None:
    """Reject topic creation/drafting that binds unassigned or revoked reading materials
    or question-bank entries backed by revoked reading materials."""
    from deeptutor.multi_user.learning_access import (
        _question_bank_entry_material_id,
        assert_learning_material,
        assigned_reading_material_ids,
    )

    restricted = assigned_reading_material_ids() is not None
    for source in sources:
        raw_kind = getattr(source, "kind", "")
        kind_val = str(getattr(raw_kind, "value", raw_kind) or "").strip().lower()
        sid = str(getattr(source, "source_id", "") or "").strip()
        if not sid:
            continue
        if kind_val in {"book", "file", "reading"}:
            try:
                assert_learning_material(sid)
            except PermissionError as exc:
                raise HTTPException(status_code=403, detail=str(exc)) from exc
        elif kind_val == "question_bank" and restricted:
            try:
                eid = int(sid)
            except (TypeError, ValueError) as exc:
                raise HTTPException(
                    status_code=400, detail="Invalid question_bank source_id"
                ) from exc
            qb_mid = _question_bank_entry_material_id(eid)
            if qb_mid is None:
                raise HTTPException(
                    status_code=403,
                    detail="This question-bank entry is unavailable or not assigned to this learning account.",
                )
            if qb_mid:
                try:
                    assert_learning_material(qb_mid)
                except PermissionError as exc:
                    raise HTTPException(status_code=403, detail=str(exc)) from exc


def _parse_modules(body_modules: list[dict]) -> list[LearningModule]:
    """Parse raw module dicts into LearningModule objects (shared by init/replace)."""
    modules: list[LearningModule] = []
    for i, m in enumerate(body_modules):
        kps_data = m.get("knowledge_points", [])
        try:
            kps = [KnowledgePoint(**kp) for kp in kps_data]
        except PydanticValidationError as exc:
            raise HTTPException(
                status_code=422,
                detail=f"Invalid knowledge_point data in modules[{i}]: {exc.errors()}",
            ) from exc
        # Remove knowledge_points from m to avoid duplicate argument to LearningModule.
        m_clean = {k: v for k, v in m.items() if k != "knowledge_points"}
        try:
            modules.append(LearningModule(knowledge_points=kps, **m_clean))
        except PydanticValidationError as exc:
            raise HTTPException(
                status_code=422,
                detail=f"Invalid module data in modules[{i}]: {exc.errors()}",
            ) from exc
    return modules


def _validate_runnable_modules(modules: list[LearningModule], *, status_code: int = 400) -> None:
    if not modules:
        raise HTTPException(
            status_code=status_code, detail="At least one learning module is required"
        )
    for mod in modules:
        if not mod.knowledge_points:
            raise HTTPException(
                status_code=status_code,
                detail=f"Module {mod.id!r} must contain at least one knowledge point",
            )


async def _cancel_active_learning_turn(book_id: str) -> None:
    learning_store = LearningStore()
    turns = _turn_application_service()
    lease = await asyncio.to_thread(learning_store.get_path_lease, book_id)
    if lease is not None:
        if lease.session_id == "__path_api__":
            # Another administrative mutation owns the path. The caller's
            # acquisition attempt will return a deterministic HTTP 409.
            return
        if await turns.cancel_turn_and_wait(lease.turn_id):
            # ``cancel_turn`` can finalize a restart orphan without an
            # in-memory task, so its normal runtime ``finally`` cannot release
            # the mastery path lease.
            await asyncio.to_thread(
                learning_store.release_path_lease,
                book_id,
                turn_id=lease.turn_id,
            )
        else:
            raise HTTPException(
                status_code=409,
                detail="Active learning turn could not be stopped before changing this path",
            )
        return

    # Compatibility for turns started before explicit path leases existed.
    session_ids = await asyncio.to_thread(learning_store.list_session_ids, book_id)
    if book_id not in session_ids:
        session_ids.append(book_id)
    from deeptutor.services.session import get_session_store

    session_store = get_session_store()
    for session_id in session_ids:
        for turn in await session_store.list_active_turns(session_id):
            if str(turn.get("capability") or "") == "mastery_path":
                if not await turns.cancel_turn_and_wait(turn["id"]):
                    raise HTTPException(
                        status_code=409,
                        detail="Active learning turn could not be stopped before changing this path",
                    )


@asynccontextmanager
async def _exclusive_path_mutation(book_id: str):
    """Cancel the tutor, then exclude a newly racing tutor/API write."""
    from deeptutor.learning.storage import PathLeaseConflictError

    await _cancel_active_learning_turn(book_id)
    store = LearningStore()
    operation_id = f"api-{uuid.uuid4().hex}"
    try:
        await asyncio.to_thread(
            store.acquire_path_lease,
            book_id,
            "__path_api__",
            operation_id,
            bind_session=False,
        )
    except PathLeaseConflictError as exc:
        raise HTTPException(
            status_code=409,
            detail=(
                "Mastery path changed activity while the operation was starting; "
                f"active session: {exc.lease.session_id}"
            ),
        ) from exc
    try:
        yield
    finally:
        await asyncio.to_thread(
            store.release_path_lease,
            book_id,
            turn_id=operation_id,
        )


# ── Request models ───────────────────────────────────────────────────────────


class KnowledgePointInput(BaseModel):
    id: str | None = None
    client_ref: str = ""
    name: str = Field(..., min_length=1, max_length=200)
    type: KnowledgeType = KnowledgeType.CONCEPT
    module_id: str = ""
    prerequisite_ids: list[str] = Field(default_factory=list)
    prerequisite_refs: list[str] = Field(default_factory=list)
    topic_source_ids: list[str] = Field(default_factory=list)
    topic_source_refs: list[str] = Field(default_factory=list)


class ModuleInput(BaseModel):
    id: str | None = None
    name: str = Field(..., min_length=1, max_length=200)
    order: int | None = None
    objective: str = Field(default="", max_length=300)
    pass_threshold: float = 0.7
    knowledge_points: list[KnowledgePointInput] = Field(default_factory=list)
    stop_line: StopLineSpec | None = None
    source_slices: list[SourceSliceRef] = Field(default_factory=list)


class InitModulesRequest(BaseModel):
    modules: list[ModuleInput]


class RenamePathRequest(BaseModel):
    """An empty name is a valid request: it restores the derived display name."""

    name: str = ""


class ReviewSettingsRequest(BaseModel):
    """A per-path recall target; higher values schedule shorter intervals."""

    desired_retention: float = Field(..., ge=0.7, le=0.99, allow_inf_nan=False)


class ReviewStrategyRequest(BaseModel):
    """Create/edit a custom review strategy: per-round intervals per type."""

    name: str = Field(..., min_length=1, max_length=120)
    description: str = Field(default="", max_length=500)
    #: Optional recall target applied when the strategy is bound to a path.
    desired_retention: float | None = Field(default=None, ge=0.7, le=0.99, allow_inf_nan=False)
    intervals: dict[KnowledgeType, list[StrictInt]]


class DuplicateReviewStrategyRequest(BaseModel):
    name: str = Field(default="", max_length=120)


class PathReviewStrategyRequest(BaseModel):
    """Bind a path to a strategy; an empty template_id restores the default."""

    template_id: str = ""


class LearnerProfileUpdateRequest(BaseModel):
    """Update persisted learner profile fields from the Mastery Study UI."""

    prior_knowledge: str | None = Field(default=None, max_length=600)
    target_level: str | None = Field(default=None, max_length=600)
    time_budget: str | None = Field(default=None, max_length=600)
    preferences: str | None = Field(default=None, max_length=600)
    teaching_strategy: Literal["probe_first", "teach_first"] | None = None
    kaoyan_track: KaoyanTrack | None = None
    notes: str | None = Field(default=None, max_length=600)
    clear_fields: list[str] = Field(default_factory=list)


class ChapterImport(BaseModel):
    title: str
    knowledge_points: list[str] = []


class ImportFromBookRequest(BaseModel):
    chapters: list[ChapterImport]


class TopicSourceRequest(BaseModel):
    id: str = ""
    client_ref: str = ""
    kind: TopicSourceKind
    source_id: str = ""
    label: str = Field(..., min_length=1, max_length=200)
    excerpt: str = Field(default="", max_length=8_000)
    available: bool = True
    metadata: dict = Field(default_factory=dict)


class GenerateTopicDraftRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    goal: str = Field(..., min_length=1, max_length=2_000)
    sources: list[TopicSourceRequest] = Field(default_factory=list, max_length=16)
    #: Documents a previous draft left out. Sent when the learner asks for
    #: them to be covered, so the regeneration is told what was missed rather
    #: than being asked the same question and expected to answer differently.
    must_cover: list[str] = Field(default_factory=list, max_length=40)
    path_kind: PathKind = "curriculum"
    sprint_deliverable: str = Field(default="", max_length=240)


class ConfirmTopicRequest(GenerateTopicDraftRequest):
    # The learner states a goal and picks materials; naming is not one more
    # box to fill before they can start. An empty name is derived from the
    # goal below, and stays renameable afterwards.
    name: str = Field(default="", max_length=120)
    description: str = Field(default="", max_length=500)
    emoji: str = Field(default="🧭", max_length=16)
    # Optional: a mastery goal is created *before* it has an outline, and the
    # outline is then designed with the tutor in the goal's first session.
    # The region ceiling is the generator's, not a second opinion: a route
    # over a fourteen-document library legitimately has more than eight, and
    # this used to reject the very draft the server had just produced.
    modules: list[ModuleInput] = Field(default_factory=list, max_length=MAX_MODULE_LIMIT)


class EditTopicMapRequest(BaseModel):
    modules: list[ModuleInput] = Field(..., min_length=1, max_length=MAX_MODULE_LIMIT)


class LearnerOverrideRequest(BaseModel):
    mastered: bool
    note: str = Field(default="", max_length=500)


class ToggleStopLineCriterionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    criterion_id: str = Field(min_length=1, max_length=48)
    checked: bool


class VerifyStopLineRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    answer_text: str = Field(min_length=4, max_length=3_000)
    language: Literal["zh", "en"] = "zh"


def _topic_sources(items: list[TopicSourceRequest]) -> list[TopicSource]:
    return [
        TopicSource(
            id=item.id.strip() or f"source_{uuid.uuid4().hex}",
            kind=item.kind,
            source_id=item.source_id.strip()[:300],
            label=item.label.strip(),
            excerpt=item.excerpt.strip(),
            position=index,
            available=item.available,
            metadata=dict(item.metadata),
        )
        for index, item in enumerate(items)
    ]


def _topic_source_aliases(
    items: list[TopicSourceRequest], sources: list[TopicSource]
) -> dict[str, str]:
    aliases: dict[str, str] = {}
    for item, source in zip(items, sources, strict=True):
        alias = item.client_ref.strip()
        if alias:
            if alias in aliases and aliases[alias] != source.id:
                raise ObjectiveRelationError(f"Source reference {alias!r} is ambiguous")
            aliases[alias] = source.id
    return aliases


def _module_payloads(modules: list[ModuleInput]) -> list[dict]:
    return [module.model_dump(mode="json") for module in modules]


def _relation_refs(
    inputs: list[ModuleInput], modules: list[LearningModule]
) -> dict[str, RelationRefs]:
    refs: dict[str, RelationRefs] = {}
    for input_module, module in zip(inputs, modules, strict=True):
        for input_point, point in zip(
            input_module.knowledge_points, module.knowledge_points, strict=True
        ):
            refs[point.id] = RelationRefs(
                client_ref=input_point.client_ref.strip(),
                prerequisite_refs=normalize_refs(
                    [*input_point.prerequisite_refs, *input_point.prerequisite_ids],
                    label="prerequisite",
                ),
                topic_source_refs=normalize_refs(
                    [*input_point.topic_source_refs, *input_point.topic_source_ids],
                    label="topic source",
                ),
            )
    return refs


def _review_queue(progress, *, now: float | None = None) -> list[dict]:
    from deeptutor.learning.review_strategy import scheduler_for_progress
    from deeptutor.learning.scheduler import review_sort_key

    moment = time.time() if now is None else now
    scheduler = scheduler_for_progress(progress)
    names = {kp.id: kp.name for module in progress.modules for kp in module.knowledge_points}
    return [
        {
            "id": task.id,
            "knowledge_point_id": task.knowledge_point_id,
            "knowledge_point_name": names.get(task.knowledge_point_id, ""),
            "knowledge_type": task.knowledge_type.value,
            "due_at": task.due_at,
            "priority": task.priority,
            "due": task.due_at <= moment,
            "forgetting_risk": round(task.forgetting_risk, 3),
            "reason": task.reason,
            "evidence_source": task.evidence_source,
            "evidence_id": task.evidence_id,
            "stability": round(task.state.stability, 3),
            "retrievability": round(scheduler.retrievability(task.state, now=moment), 3),
            "desired_retention": task.state.desired_retention,
            "lapse_count": task.state.lapse_count,
            "recent_failure": bool(
                task.state.consecutive_wrong
                or any(
                    error.knowledge_point_id == task.knowledge_point_id
                    and error.status in ("active", "retrying")
                    for error in progress.error_records
                )
            ),
        }
        for task in sorted(
            learning_policy.reviewable_tasks(progress),
            key=lambda item: review_sort_key(item, now=moment),
        )
    ]


def _read_projection(progress, *, now: float | None = None):
    """Build a fresh queue for reads without persisting hydration or time drift."""
    from deeptutor.learning.review_strategy import scheduler_for_progress

    projected = progress.model_copy(deep=True)
    moment = time.time() if now is None else now
    projected.review_queue = scheduler_for_progress(projected).build_review_queue(
        projected, now=moment
    )
    return projected


def _next_step_payload(store: LearningStore, path_id: str, progress) -> dict:
    interaction = (
        store.get_active_interaction(path_id) if progress.pending_question is not None else None
    )
    return _next_step_from_interaction(progress, interaction)


def _next_step_from_interaction(
    progress: LearningProgress,
    interaction: MasteryInteraction | None,
) -> dict:
    return learning_policy.next_objective(
        progress,
        pending_session_id=interaction.session_id if interaction is not None else "",
    ).to_dict()


def _review_settings_payload(progress: LearningProgress) -> dict:
    binding = progress.review_strategy
    strategy = None
    if binding is not None:
        strategy = {
            "template_id": binding.template_id,
            "name": binding.name,
            "builtin": binding.builtin,
            "desired_retention": binding.desired_retention,
            "intervals": {
                knowledge_type.value: list(rounds)
                for knowledge_type, rounds in binding.intervals.items()
            },
        }
    return {
        "desired_retention": progress.desired_retention,
        "scope": "path",
        "strategy": strategy,
    }


def _load_live_kc_states(now: float) -> dict:
    """Round 67 P0.1: Read single-source canonical KC BKT-with-Forgetting + FSRS states."""
    try:
        from deeptutor.multi_user.learning_access import assigned_reading_material_ids
        from deeptutor.services.practice.learner_model import compute_kc_mastery_states
        from deeptutor.services.session import get_sqlite_session_store

        return compute_kc_mastery_states(
            get_sqlite_session_store().db_path,
            now=now,
            allowed_material_ids=assigned_reading_material_ids(),
        )
    except Exception:  # noqa: BLE001
        return {}


def _overlay_kc_states_on_summary(summary: dict, kc_states: dict, *, path_id: str = "") -> dict:
    """Round 67 P0.1 + P1.2 (Q1, Q2, Q10): Enrich Mastery Map with live BKT-with-Forgetting mastery,
    retention badges, and Chapter Boss Checkpoint gold badges without re-locking downstream lessons."""
    from deeptutor.services.practice.learner_model import objective_kc_index

    objective_kcs = objective_kc_index(kc_states)
    badges: dict = {}
    if path_id:
        try:
            from pathlib import Path

            from deeptutor.services.practice.chapter_checkpoint import list_module_checkpoint_badges
            from deeptutor.services.session import get_sqlite_session_store

            badges = list_module_checkpoint_badges(
                Path(get_sqlite_session_store().db_path), path_id
            )
        except Exception:  # noqa: BLE001
            badges = {}
    for module in summary.get("modules", []):
        mod_badge = badges.get(module.get("id"))
        if mod_badge:
            module["boss_checkpoint_passed"] = bool(mod_badge.get("passed"))
            module["boss_best_score_pct"] = mod_badge.get("best_score_pct")
            module["pretest_score_pct"] = mod_badge.get("pretest_score_pct")
            module["gain_delta_pct"] = mod_badge.get("gain_delta_pct")
        for kp in module.get("knowledge_points", []):
            if kp.get("decay_warning"):
                kp["retention_state"] = "decay_warning"
            if not kc_states:
                continue
            objective_id = kp.get("id")
            kc_ov = kc_states.get(objective_kcs.get((path_id, objective_id), objective_id))
            if not kc_ov:
                continue
            has_evidence = int(kc_ov.get("verified_attempts") or 0) > 0 or bool(
                kc_ov.get("pending_confirmation")
            )
            if not has_evidence:
                continue
            live_m = round(float(kc_ov.get("p_mastery") or 0.0), 4)
            kp["live_mastery"] = live_m
            if kc_ov.get("acquisition_score") is not None:
                kp["acquisition_score"] = kc_ov["acquisition_score"]
            if kp.get("mastery_source") == "learner":
                kp["retention_state"] = "familiar"
            elif kp.get("decay_warning"):
                kp["retention_state"] = "decay_warning"
            elif bool(kc_ov.get("pending_confirmation")):
                kp["retention_state"] = "pending_confirmation"
            elif bool(kc_ov.get("decaying")) or (kp.get("status") == "mastered" and live_m < 0.72):
                kp["retention_state"] = "decaying"
            elif live_m >= 0.85 or kp.get("status") == "mastered":
                kp["retention_state"] = "verified"
            else:
                kp["retention_state"] = "learning"
    return summary


def _current_workspace_identity() -> tuple[str, str]:
    from deeptutor.services.workspace.context import current_workspace_id

    ws_id = current_workspace_id()
    if not ws_id:
        return "", ""
    try:
        from deeptutor.services.workspace.service import get_content_workspace_service

        binding = get_content_workspace_service().binding_by_id(ws_id)
        return ws_id, binding.display_name
    except Exception:
        return ws_id, ""


def _subject_workspaces_to_scan() -> list[dict]:
    """Return active dedicated subject workspaces when aggregating root requests."""
    if LearningStore is not _DEFAULT_LEARNING_STORE_CLS:
        return []
    from deeptutor.services.workspace.context import current_workspace_id

    if current_workspace_id() != "":
        return []
    try:
        from deeptutor.services.workspace.service import get_content_workspace_service

        svc = get_content_workspace_service()
        if svc.is_single_workspace_mode():
            return []
        return [
            row
            for row in svc.list_workspaces()
            if row.get("subject_id") and not row.get("archived") and row.get("kind") == "workspace"
        ]
    except Exception:
        return []


def _grade_band_for_subject(subject_id: str | None) -> str | None:
    if not subject_id:
        return None
    try:
        from deeptutor.learning.atlas import get_atlas_registry

        subj = get_atlas_registry().get_subject(subject_id)
        if subj is not None and subj.grade_band:
            return str(subj.grade_band)
    except Exception:
        pass
    return None


def _dedicated_test_outs(progress: LearningProgress) -> dict[str, object]:
    raw = getattr(progress, "placement_test_outs", None) or {}
    return {
        k: v
        for k, v in raw.items()
        if normalize_template_quality(getattr(v, "template_quality", "dedicated"))
        == "dedicated_verified"
        and not learning_policy.is_kp_folded(progress, k)
    }


def _weak_prereq_count(progress: LearningProgress) -> int:
    m0_mod = next(
        (m for m in progress.modules if m.id == "M0" or m.id.endswith(".m0") or m.order == 0),
        None,
    )
    if m0_mod is None:
        return 0
    dedicated = _dedicated_test_outs(progress)
    return sum(
        1
        for kp in m0_mod.knowledge_points
        if float(progress.mastery_levels.get(kp.id, 0.0)) < 0.7
        and (kp.atlas_kc_id or kp.id) not in dedicated
        and kp.id not in dedicated
    )


def _topic_payload_from_snapshot(
    progress: LearningProgress,
    topic: MasteryTopic,
    session_count: int,
    active_interaction: MasteryInteraction | None,
    *,
    kc_states: dict | None = None,
    content_workspace_id: str = "",
    content_workspace_name: str = "",
) -> dict:
    path_id = progress.book_id
    moment = time.time()
    projected = _read_projection(progress, now=moment)
    live_kc = _load_live_kc_states(moment) if kc_states is None else kc_states
    summary = _overlay_kc_states_on_summary(
        learning_policy.map_summary(projected, now=moment),
        live_kc,
        path_id=path_id,
    )
    metadata_payload = topic.metadata.model_dump(mode="json")
    metadata_payload["path_kind"] = progress.path_kind
    metadata_payload["sprint_deliverable"] = progress.sprint_deliverable
    ws_id, ws_name = (
        (content_workspace_id, content_workspace_name)
        if content_workspace_id
        else _current_workspace_identity()
    )
    atlas_subject_id = str(progress.atlas_subject_id or "").strip() or None
    payload = {
        "path_id": path_id,
        "name": learning_policy.path_display_name(progress),
        "path_kind": progress.path_kind,
        "sprint_deliverable": progress.sprint_deliverable,
        "metadata": metadata_payload,
        "sources": [source.model_dump(mode="json") for source in topic.sources],
        "path_revision": progress.version,
        "next": learning_policy.next_objective(
            projected,
            now=moment,
            pending_session_id=active_interaction.session_id if active_interaction else "",
        ).to_dict(),
        "map": summary,
        "reviews": _review_queue(projected, now=moment),
        "review_settings": _review_settings_payload(progress),
        # Who this goal is for. Null until intake has happened, which is also
        # what the dashboard renders as "not asked yet".
        "learner_profile": (
            progress.learner_profile.model_dump(mode="json")
            if progress.learner_profile is not None and not progress.learner_profile.is_empty()
            else None
        ),
        "atlas_subject_id": atlas_subject_id,
        "grade_band": _grade_band_for_subject(atlas_subject_id),
        "placement_completed": bool(progress.placement_completed),
        "placement_exempted_count": len(_dedicated_test_outs(progress)),
        "weak_prereq_count": _weak_prereq_count(progress),
        "session_count": session_count,
        "updated_at": progress.updated_at,
    }
    if ws_id:
        payload["content_workspace_id"] = ws_id
        payload["content_workspace_name"] = ws_name
    return payload


def _topic_payload(store: LearningStore, path_id: str) -> dict:
    progress = store.load(path_id)
    if progress is None:
        raise HTTPException(status_code=404, detail="Mastery topic not found")
    topic = store.get_topic(path_id, progress=progress)
    if topic is None:  # pragma: no cover - a loaded path always synthesizes metadata
        raise HTTPException(status_code=404, detail="Mastery topic not found")
    active_interaction = (
        store.get_active_interaction(path_id) if progress.pending_question is not None else None
    )
    return _topic_payload_from_snapshot(
        progress,
        topic,
        len(store.list_session_ids(path_id)),
        active_interaction,
    )


# ── Endpoints ────────────────────────────────────────────────────────────────


def _dedup_rank_for_topic_item(item: dict) -> tuple[int, int, int, int, float]:
    counts = (item.get("map") or {}).get("counts") or {}
    mastered = int(counts.get("mastered") or 0)
    learning = int(counts.get("learning") or 0)
    total_kps = int(counts.get("total") or 0)
    has_progress = 1 if (mastered > 0 or learning > 0) else 0
    updated_at = float(item.get("updated_at") or 0.0)
    return (has_progress, mastered, learning, total_kps, updated_at)


def _deduplicate_topic_items(items: list[dict]) -> list[dict]:
    """Non-destructively deduplicate active topic cards sharing the same `atlas_subject_id`.

    Selects primary by `(completed_kps > 0, max total_kps, latest updated_at)`, never drops
    any path with `completed_kps > 0`, and folds zero-progress legacy duplicates in view.
    """
    grouped: dict[str, list[tuple[int, dict, tuple[int, int, int, int, float]]]] = {}
    for idx, item in enumerate(items):
        asubj = str(item.get("atlas_subject_id") or "").strip()
        if not asubj:
            continue
        grouped.setdefault(asubj, []).append((idx, item, _dedup_rank_for_topic_item(item)))

    folded_indices: set[int] = set()
    folded_counts_by_idx: dict[int, int] = {}
    for group in grouped.values():
        if len(group) <= 1:
            continue
        primary = max(group, key=lambda entry: entry[2])
        folded_n = 0
        for idx, _item, rank in group:
            if idx == primary[0]:
                continue
            if rank[0] == 0:
                folded_indices.add(idx)
                folded_n += 1
        if folded_n > 0:
            folded_counts_by_idx[primary[0]] = folded_n

    out: list[dict] = []
    for idx, item in enumerate(items):
        if idx in folded_indices:
            continue
        folded_n = folded_counts_by_idx.get(idx, 0)
        if folded_n > 0:
            item = {**item, "deduped_legacy_count": folded_n}
        out.append(item)
    return out


def _dedup_rank_for_progress(progress: LearningProgress) -> tuple[int, int, int, int, float]:
    counts = learning_policy.map_summary(progress)["counts"]
    mastered = int(counts.get("mastered") or 0)
    learning = int(counts.get("learning") or 0)
    total_kps = int(counts.get("total") or 0)
    has_progress = 1 if (mastered > 0 or learning > 0) else 0
    updated_at = float(getattr(progress, "updated_at", 0.0) or 0.0)
    return (has_progress, mastered, learning, total_kps, updated_at)


def _find_existing_atlas_path_across_workspaces(
    subject_id: str,
) -> tuple[LearningProgress, str, str] | None:
    """Scan current/default + all active content workspaces for an active path matching `subject_id`."""
    clean_subj = str(subject_id or "").strip()
    if not clean_subj:
        return None
    matches: list[tuple[LearningProgress, str, str, tuple[int, int, int, int, float]]] = []
    seen_book_ids: set[str] = set()

    def _scan(target_store: LearningStore, ws_id: str, ws_name: str) -> None:
        for existing_prog, *_ in target_store.list_topic_snapshots(status="active"):
            if str(getattr(existing_prog, "atlas_subject_id", "") or "").strip() != clean_subj:
                continue
            if existing_prog.book_id in seen_book_ids:
                continue
            seen_book_ids.add(existing_prog.book_id)
            matches.append((existing_prog, ws_id, ws_name, _dedup_rank_for_progress(existing_prog)))

    cur_ws_id, cur_ws_name = _current_workspace_identity()
    _scan(LearningStore(), cur_ws_id, cur_ws_name)

    if LearningStore is _DEFAULT_LEARNING_STORE_CLS:
        from deeptutor.services.workspace.context import workspace_context

        if cur_ws_id != "":
            with workspace_context(""):
                _scan(LearningStore(), "", "")
        try:
            from deeptutor.services.workspace.service import get_content_workspace_service

            svc = get_content_workspace_service()
            if not svc.is_single_workspace_mode():
                for ws_row in svc.list_workspaces():
                    if ws_row.get("archived") or ws_row.get("kind") != "workspace":
                        continue
                    sub_ws_id = str(ws_row.get("workspace_id") or "").strip()
                    if not sub_ws_id or sub_ws_id == cur_ws_id:
                        continue
                    sub_ws_name = str(ws_row.get("display_name") or "")
                    with workspace_context(sub_ws_id):
                        _scan(LearningStore(), sub_ws_id, sub_ws_name)
        except Exception:
            pass

    if not matches:
        return None
    best_prog, best_ws_id, best_ws_name, _ = max(matches, key=lambda m: m[3])
    return best_prog, best_ws_id, best_ws_name


def _find_book_workspace(book_id: str) -> tuple[str, str] | None:
    clean_id = (book_id or "").strip()
    if not clean_id:
        return None
    cur_ws_id, cur_ws_name = _current_workspace_identity()
    if LearningStore().exists(clean_id):
        return cur_ws_id, cur_ws_name
    if LearningStore is _DEFAULT_LEARNING_STORE_CLS:
        from deeptutor.services.workspace.context import workspace_context

        if cur_ws_id != "":
            with workspace_context(""):
                if LearningStore().exists(clean_id):
                    return "", ""
        try:
            from deeptutor.services.workspace.service import get_content_workspace_service

            svc = get_content_workspace_service()
            if not svc.is_single_workspace_mode():
                for ws_row in svc.list_workspaces():
                    if ws_row.get("archived") or ws_row.get("kind") != "workspace":
                        continue
                    sub_ws_id = str(ws_row.get("workspace_id") or "").strip()
                    if not sub_ws_id or sub_ws_id == cur_ws_id:
                        continue
                    with workspace_context(sub_ws_id):
                        if LearningStore().exists(clean_id):
                            return sub_ws_id, str(ws_row.get("display_name") or "")
        except Exception:
            pass
    return None


@router.get(
    "/topics",
    response_model=mastery_responses.ListTopicsResponse,
    response_model_exclude_unset=True,
)
async def list_topics():
    from deeptutor.multi_user.learning_access import (
        assigned_reading_material_ids,
        is_learning_path_allowed,
    )
    from deeptutor.services.workspace.context import workspace_context

    store = LearningStore()
    allowed_ids = assigned_reading_material_ids()
    subject_workspaces = _subject_workspaces_to_scan()

    def _build_all() -> list[dict]:
        kc_states = _load_live_kc_states(time.time())
        by_path_id: dict[str, dict] = {}
        ordered_ids: list[str] = []

        def _collect(target_store: LearningStore, *, ws_id: str = "", ws_name: str = "") -> None:
            snapshots = target_store.list_topic_snapshots(status="active")
            if allowed_ids is not None:
                snapshots = [
                    snapshot
                    for snapshot in snapshots
                    if is_learning_path_allowed(
                        snapshot[0].book_id, allowed_ids, lstore=target_store
                    )
                ]
            for snapshot in snapshots:
                item = _topic_payload_from_snapshot(
                    *snapshot,
                    kc_states=kc_states,
                    content_workspace_id=ws_id,
                    content_workspace_name=ws_name,
                )
                pid = item["path_id"]
                if pid not in by_path_id:
                    ordered_ids.append(pid)
                by_path_id[pid] = item

        ws_id, ws_name = _current_workspace_identity()
        _collect(store, ws_id=ws_id, ws_name=ws_name)
        for ws_row in subject_workspaces:
            sub_ws_id = str(ws_row["workspace_id"])
            sub_ws_name = str(ws_row.get("display_name") or "")
            with workspace_context(sub_ws_id):
                _collect(LearningStore(), ws_id=sub_ws_id, ws_name=sub_ws_name)
        return _deduplicate_topic_items([by_path_id[pid] for pid in ordered_ids])

    topics = await asyncio.to_thread(_build_all)
    return {"topics": topics}


@router.get(
    "/topics/index",
    response_model=mastery_responses.ListTopicIndexResponse,
    response_model_exclude_unset=True,
)
async def list_topic_index():
    """Just enough to *name* a topic: id, title, emoji.

    The sidebar groups study conversations under their topic, and it refreshes
    on every stream end. ``/topics`` answers with each path's whole knowledge
    map, review queue and source excerpts — kilobytes per topic, none of which
    a group header renders. This is the same walk with the payload cut to what
    a label needs.

    Declared above ``/topics/{path_id}``: that route matches any single
    segment, so a literal path below it would never be reached.
    """
    from deeptutor.multi_user.learning_access import (
        assigned_reading_material_ids,
        is_learning_path_allowed,
    )
    from deeptutor.services.workspace.context import workspace_context

    store = LearningStore()
    allowed_ids = assigned_reading_material_ids()
    subject_workspaces = _subject_workspaces_to_scan()

    def _build_index() -> list[dict]:
        by_path_id: dict[str, dict] = {}
        rank_by_path_id: dict[str, tuple[int, int, int, int, float]] = {}
        subj_by_path_id: dict[str, str] = {}
        ordered_ids: list[str] = []

        def _collect(target_store: LearningStore, *, ws_id: str = "", ws_name: str = "") -> None:
            for progress, topic, _session_count, _interaction in target_store.list_topic_snapshots(
                status="active"
            ):
                if allowed_ids is not None and not is_learning_path_allowed(
                    progress.book_id, allowed_ids, lstore=target_store
                ):
                    continue
                entry: dict = {
                    "path_id": progress.book_id,
                    "name": learning_policy.path_display_name(progress),
                    "emoji": topic.metadata.emoji,
                }
                if ws_id:
                    entry["content_workspace_id"] = ws_id
                    entry["content_workspace_name"] = ws_name
                pid = entry["path_id"]
                if pid not in by_path_id:
                    ordered_ids.append(pid)
                by_path_id[pid] = entry
                asubj = str(getattr(progress, "atlas_subject_id", "") or "").strip()
                if asubj:
                    subj_by_path_id[pid] = asubj
                    rank_by_path_id[pid] = _dedup_rank_for_progress(progress)

        ws_id, ws_name = _current_workspace_identity()
        _collect(store, ws_id=ws_id, ws_name=ws_name)
        for ws_row in subject_workspaces:
            sub_ws_id = str(ws_row["workspace_id"])
            sub_ws_name = str(ws_row.get("display_name") or "")
            with workspace_context(sub_ws_id):
                _collect(LearningStore(), ws_id=sub_ws_id, ws_name=sub_ws_name)

        grouped: dict[str, list[tuple[int, str, tuple[int, int, int, int, float]]]] = {}
        for idx, pid in enumerate(ordered_ids):
            asubj = subj_by_path_id.get(pid, "")
            if asubj:
                grouped.setdefault(asubj, []).append((idx, pid, rank_by_path_id[pid]))
        folded_pids: set[str] = set()
        for group in grouped.values():
            if len(group) <= 1:
                continue
            primary = max(group, key=lambda g: g[2])
            for _idx, pid, rank in group:
                if pid != primary[1] and rank[0] == 0:
                    folded_pids.add(pid)
        return [by_path_id[pid] for pid in ordered_ids if pid not in folded_pids]

    return {"topics": await asyncio.to_thread(_build_index)}


@router.get("/reading/records", response_model=ReadingLearningRecords)
async def list_reading_learning_records() -> ReadingLearningRecords:
    """Reading progress and extension activity for the current account."""
    from deeptutor.multi_user.learning_access import assigned_reading_material_ids

    store = LearningStore()
    allowed_ids = assigned_reading_material_ids()
    records = await asyncio.to_thread(store.list_reading_records)
    if allowed_ids is not None:
        return ReadingLearningRecords(
            progress=[p for p in records.progress if p.material_id in allowed_ids],
            activities=[a for a in records.activities if a.material_id in allowed_ids],
        )
    return records


@router.post(
    "/topics/draft",
    response_model=mastery_responses.GenerateTopicRouteResponse,
    response_model_exclude_unset=True,
)
async def generate_topic_route(body: GenerateTopicDraftRequest):
    from deeptutor.learning.topic_generation import TopicGenerationError, generate_topic_draft

    sources = _topic_sources(body.sources)
    _assert_topic_sources_allowed(sources)
    try:
        return await generate_topic_draft(
            name=body.name,
            goal=body.goal,
            sources=sources,
            language=get_response_language(),
            must_cover=body.must_cover,
            path_kind=body.path_kind,
            sprint_deliverable=body.sprint_deliverable,
        )
    except TopicGenerationError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


#: Longest provisional name derived from a goal. A goal is a paragraph; a name
#: has to fit on a card.
_PROVISIONAL_NAME_CHARS = 32


def _provisional_name(goal: str) -> str:
    """A card-sized name for a goal the learner did not name themselves.

    The goal's own opening clause, because that is the sentence they wrote and
    the one they will recognise in a list. Anything is better than the storage
    id, which is what an unnamed path displayed before goals could be created
    without an outline to borrow a module name from.
    """
    head = re.split(r"[\n。.!?！？;；]", str(goal or "").strip(), maxsplit=1)[0].strip()
    if not head:
        return ""
    if len(head) <= _PROVISIONAL_NAME_CHARS:
        return head
    return head[:_PROVISIONAL_NAME_CHARS].rstrip() + "…"


@router.post(
    "/topics",
    response_model=mastery_responses.CreateTopicResponse,
    response_model_exclude_unset=True,
)
async def create_topic(body: ConfirmTopicRequest):
    from deeptutor.learning.topic_generation import (
        TopicGenerationError,
        materialize_modules,
    )

    path_id = f"topic_{uuid.uuid4().hex}"
    modules = []
    if body.modules:
        try:
            modules = materialize_modules(
                path_id,
                _module_payloads(body.modules),
                strict=True,
                module_limit=MAX_MODULE_LIMIT,
                path_kind=body.path_kind,
                sprint_deliverable=body.sprint_deliverable.strip(),
                language=get_response_language(),
            )
        except TopicGenerationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    sources = _topic_sources(body.sources)
    _assert_topic_sources_allowed(sources)
    source_aliases = _topic_source_aliases(body.sources, sources)
    store = LearningStore()
    metadata = TopicMetadata(
        path_id=path_id,
        goal=body.goal.strip(),
        description=body.description.strip(),
        emoji=body.emoji.strip() or "🧭",
        map_seed=store._default_map_seed(path_id),
        path_kind=body.path_kind,
        sprint_deliverable=body.sprint_deliverable.strip(),
    )
    # A name is a different object from a goal: the goal is the sentence they
    # wrote, the name is the label they will recognise in a list months later.
    # The task model writes it; the truncated goal stands in when it cannot.
    resolved_name = body.name.strip()
    if not resolved_name:
        from deeptutor.learning.topic_naming import suggest_topic_name

        resolved_name = await suggest_topic_name(
            body.goal,
            source_labels=[source.label for source in sources],
        ) or _provisional_name(body.goal)
    service = LearningService(store)
    try:
        progress = await asyncio.to_thread(
            service.create_topic,
            path_id,
            name=resolved_name,
            modules=modules,
            metadata=metadata,
            sources=sources,
            relation_refs=_relation_refs(body.modules, modules),
            source_aliases=source_aliases,
        )
    except ObjectiveRelationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    payload = await asyncio.to_thread(_topic_payload, store, path_id)
    payload["path_revision"] = progress.version
    return payload


@router.get(
    "/topics/{path_id}",
    response_model=mastery_responses.GetTopicResponse,
    response_model_exclude_unset=True,
)
async def get_topic(path_id: str):
    _validate_book_id(path_id)
    return await asyncio.to_thread(_topic_payload, LearningStore(), path_id)


@router.get(
    "/topics/{path_id}/review-settings",
    response_model=mastery_responses.GetReviewSettingsResponse,
    response_model_exclude_unset=True,
)
async def get_review_settings(path_id: str):
    _validate_book_id(path_id)
    progress = await asyncio.to_thread(LearningStore().load, path_id)
    if progress is None:
        raise HTTPException(status_code=404, detail="Mastery topic not found")
    return _review_settings_payload(progress)


@router.put(
    "/topics/{path_id}/review-settings",
    response_model=mastery_responses.UpdateReviewSettingsResponse,
    response_model_exclude_unset=True,
)
async def update_review_settings(path_id: str, body: ReviewSettingsRequest):
    _validate_book_id(path_id)
    if not await asyncio.to_thread(LearningStore().exists, path_id):
        raise HTTPException(status_code=404, detail="Mastery topic not found")
    async with _exclusive_path_mutation(path_id):
        store = LearningStore()

        def update(tx):
            from deeptutor.learning.review_strategy import scheduler_for_progress

            if tx.progress.desired_retention == body.desired_retention and all(
                state.desired_retention == body.desired_retention
                for state in tx.progress.repetition_states.values()
            ):
                return
            scheduler_for_progress(tx.progress).set_desired_retention(
                tx.progress, body.desired_retention
            )
            tx.touch()
            tx.emit(
                "review.settings_changed",
                {"desired_retention": tx.progress.desired_retention},
            )

        try:
            await asyncio.to_thread(store.mutate, path_id, update)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Mastery topic not found") from exc
    return await asyncio.to_thread(_topic_payload, LearningStore(), path_id)


@router.put(
    "/topics/{path_id}/learner-profile",
    response_model=mastery_responses.UpdateLearnerProfileResponse,
    response_model_exclude_unset=True,
)
async def update_learner_profile(path_id: str, body: LearnerProfileUpdateRequest):
    """Persist learner profile intake / study preference updates from the UI."""
    _validate_book_id(path_id)
    store = LearningStore()
    progress = await asyncio.to_thread(store.load, path_id)
    if progress is None:
        raise HTTPException(status_code=404, detail="Mastery topic not found")

    fields: dict[str, str] = {}
    for key in (
        "prior_knowledge",
        "target_level",
        "time_budget",
        "preferences",
        "teaching_strategy",
        "notes",
    ):
        val = getattr(body, key)
        if isinstance(val, str) and val.strip():
            fields[key] = val.strip()

    clear_fields = [f.strip() for f in body.clear_fields if isinstance(f, str) and f.strip()]
    has_kaoyan = body.kaoyan_track is not None
    if not fields and not clear_fields and not has_kaoyan:
        return await asyncio.to_thread(_topic_payload, store, path_id)

    if fields or clear_fields:
        service = LearningService(store)
        try:
            await asyncio.to_thread(
                service.record_learner_profile,
                path_id,
                fields=fields,
                expected_revision=progress.version if clear_fields else None,
                learner_message=" ".join(clear_fields) if clear_fields else "",
                clear_fields=clear_fields or None,
                clear_request=clear_fields[0] if clear_fields else "",
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Mastery topic not found") from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    if has_kaoyan:
        from deeptutor.learning.pacing import update_pacing_preferences_for_path

        try:
            await asyncio.to_thread(
                update_pacing_preferences_for_path,
                path_id,
                {"kaoyan_track": body.kaoyan_track},
                learning_store=LearningStore(),
            )
        except (FileNotFoundError, KeyError) as exc:
            raise HTTPException(status_code=404, detail="Mastery topic not found") from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    return await asyncio.to_thread(_topic_payload, LearningStore(), path_id)


# ── Review strategy templates (#1908) ─────────────────────────────────────────


def _strategy_payload(template: ReviewStrategyTemplate) -> dict:
    return template.model_dump(mode="json")


def _resolve_review_strategy(
    store: LearningStore, template_id: str
) -> ReviewStrategyTemplate | None:
    """Find a strategy by id: preset templates in code, custom ones in the store."""
    from deeptutor.learning.review_strategy import resolve_builtin_template

    builtin = resolve_builtin_template(template_id)
    if builtin is not None:
        return builtin
    try:
        return store.get_review_strategy(template_id)
    except ValueError:
        # Ids that cannot be a stored template are simply unknown ones.
        return None


def _build_custom_template(
    body: ReviewStrategyRequest, *, template_id: str
) -> ReviewStrategyTemplate:
    try:
        return ReviewStrategyTemplate(
            template_id=template_id,
            name=body.name,
            description=body.description,
            desired_retention=body.desired_retention,
            intervals=body.intervals,
        )
    except PydanticValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc.errors())) from exc


@router.get(
    "/review-strategies",
    response_model=mastery_responses.ListReviewStrategiesResponse,
    response_model_exclude_unset=True,
)
async def list_review_strategies():
    """Every strategy the learner can bind: presets first, then their own."""
    from deeptutor.learning.review_strategy import BUILTIN_TEMPLATE_IDS, builtin_templates

    store = LearningStore()
    presets = builtin_templates()
    customs = await asyncio.to_thread(store.list_review_strategies)
    strategies = [presets[template_id] for template_id in BUILTIN_TEMPLATE_IDS]
    strategies.extend(customs)
    return {"strategies": [_strategy_payload(template) for template in strategies]}


@router.post("/review-strategies", status_code=201)
async def create_review_strategy(body: ReviewStrategyRequest):
    store = LearningStore()
    template = _build_custom_template(body, template_id=f"custom-{uuid.uuid4().hex[:12]}")
    try:
        saved = await asyncio.to_thread(store.save_review_strategy, template)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return _strategy_payload(saved)


@router.get(
    "/review-strategies/{template_id}",
    response_model=mastery_responses.GetReviewStrategyResponse,
    response_model_exclude_unset=True,
)
async def get_review_strategy(template_id: str):
    template = await asyncio.to_thread(_resolve_review_strategy, LearningStore(), template_id)
    if template is None:
        raise HTTPException(status_code=404, detail="Review strategy not found")
    return _strategy_payload(template)


@router.put(
    "/review-strategies/{template_id}",
    response_model=mastery_responses.UpdateReviewStrategyResponse,
    response_model_exclude_unset=True,
)
async def update_review_strategy(template_id: str, body: ReviewStrategyRequest):
    from deeptutor.learning.review_strategy import BUILTIN_TEMPLATE_IDS, LEGACY_PRESET_ALIASES

    if template_id in BUILTIN_TEMPLATE_IDS or template_id in LEGACY_PRESET_ALIASES:
        raise HTTPException(status_code=403, detail="Built-in preset strategies cannot be edited")
    store = LearningStore()

    def _load_existing() -> ReviewStrategyTemplate | None:
        try:
            return store.get_review_strategy(template_id)
        except ValueError:
            return None

    existing = await asyncio.to_thread(_load_existing)
    if existing is None:
        raise HTTPException(status_code=404, detail="Review strategy not found")
    replacement = _build_custom_template(body, template_id=template_id)
    replacement.created_at = existing.created_at
    try:
        saved = await asyncio.to_thread(store.save_review_strategy, replacement)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return _strategy_payload(saved)


@router.post("/review-strategies/{template_id}/duplicate", status_code=201)
async def duplicate_review_strategy(template_id: str, body: DuplicateReviewStrategyRequest):
    source = await asyncio.to_thread(_resolve_review_strategy, LearningStore(), template_id)
    if source is None:
        raise HTTPException(status_code=404, detail="Review strategy not found")
    copy = ReviewStrategyTemplate(
        template_id=f"custom-{uuid.uuid4().hex[:12]}",
        name=body.name.strip() or f"{source.name} (copy)",
        description=source.description,
        desired_retention=source.desired_retention,
        intervals=source.intervals,
    )
    saved = await asyncio.to_thread(LearningStore().save_review_strategy, copy)
    return _strategy_payload(saved)


@router.delete(
    "/review-strategies/{template_id}",
    response_model=mastery_responses.DeleteReviewStrategyResponse,
    response_model_exclude_unset=True,
)
async def delete_review_strategy(template_id: str):
    from deeptutor.learning.review_strategy import BUILTIN_TEMPLATE_IDS, LEGACY_PRESET_ALIASES

    if template_id in BUILTIN_TEMPLATE_IDS or template_id in LEGACY_PRESET_ALIASES:
        raise HTTPException(status_code=403, detail="Built-in preset strategies cannot be deleted")

    def _delete() -> bool:
        try:
            return LearningStore().delete_review_strategy(template_id)
        except ValueError:
            return False

    if not await asyncio.to_thread(_delete):
        raise HTTPException(status_code=404, detail="Review strategy not found")
    return {"deleted": True}


@router.put(
    "/topics/{path_id}/review-strategy",
    response_model=mastery_responses.UpdatePathReviewStrategyResponse,
    response_model_exclude_unset=True,
)
async def update_path_review_strategy(path_id: str, body: PathReviewStrategyRequest):
    """Bind which strategy a mastery path schedules with.

    The binding snapshots the template's intervals onto the path, so later
    edits to the template do not rewrite existing schedules. A strategy that
    carries a recall target applies it. Every bind or switch replays durable
    evidence under the new interval snapshot; unbinding keeps the learner's
    current target.
    """
    _validate_book_id(path_id)
    store = LearningStore()
    if not await asyncio.to_thread(store.exists, path_id):
        raise HTTPException(status_code=404, detail="Mastery topic not found")
    template: ReviewStrategyTemplate | None = None
    if body.template_id:
        template = await asyncio.to_thread(_resolve_review_strategy, store, body.template_id)
        if template is None:
            raise HTTPException(status_code=404, detail="Review strategy not found")
    async with _exclusive_path_mutation(path_id):
        store = LearningStore()

        def update(tx):
            from deeptutor.learning.review_strategy import scheduler_for_progress

            retention = template.desired_retention if template is not None else None
            current = tx.progress.review_strategy
            replacement = (
                template.as_binding(bound_at=current.bound_at if current is not None else None)
                if template is not None
                else None
            )
            if current == replacement and (
                retention is None or retention == tx.progress.desired_retention
            ):
                return
            if template is None:
                tx.progress.review_strategy = None
            else:
                tx.progress.review_strategy = replacement
                retention = template.desired_retention
            if retention is not None:
                tx.progress.desired_retention = retention
            scheduler_for_progress(tx.progress).rebuild_from_evidence(tx.progress)
            tx.touch()
            tx.emit(
                "review.strategy_changed",
                {
                    "template_id": template.template_id if template is not None else "",
                    "name": template.name if template is not None else "",
                },
            )

        try:
            await asyncio.to_thread(store.mutate, path_id, update)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Mastery topic not found") from exc
    return await asyncio.to_thread(_topic_payload, LearningStore(), path_id)


@router.put(
    "/topics/{path_id}/map",
    response_model=mastery_responses.EditTopicMapResponse,
    response_model_exclude_unset=True,
)
async def edit_topic_map(path_id: str, body: EditTopicMapRequest):
    _validate_book_id(path_id)
    from deeptutor.learning.topic_generation import (
        TopicGenerationError,
        materialize_modules,
    )

    async with _exclusive_path_mutation(path_id):
        store = LearningStore()
        progress = await asyncio.to_thread(store.load, path_id)
        if progress is None:
            raise HTTPException(status_code=404, detail="Mastery topic not found")
        existing_module_ids = {module.id for module in progress.modules}
        existing_objective_ids = {
            point.id for module in progress.modules for point in module.knowledge_points
        }
        try:
            modules = materialize_modules(
                path_id,
                _module_payloads(body.modules),
                strict=True,
                existing_module_ids=existing_module_ids,
                existing_objective_ids=existing_objective_ids,
                existing_objective_counts={
                    module.id: len(module.knowledge_points) for module in progress.modules
                },
                module_limit=MAX_MODULE_LIMIT,
                path_kind=progress.path_kind,
                sprint_deliverable=progress.sprint_deliverable,
                language=get_response_language(),
            )
        except TopicGenerationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        try:
            await asyncio.to_thread(
                LearningService(store).replace_modules_for_path,
                path_id,
                modules,
                event_type="topic.map_edited",
                relation_refs=_relation_refs(body.modules, modules),
            )
        except ObjectiveRelationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    return await asyncio.to_thread(_topic_payload, LearningStore(), path_id)


@router.post(
    "/topics/{path_id}/objectives/{kp_id}/override",
    response_model=mastery_responses.SetLearnerOverrideResponse,
    response_model_exclude_unset=True,
)
async def set_learner_override(
    path_id: str,
    kp_id: str,
    body: LearnerOverrideRequest,
):
    _validate_book_id(path_id)
    async with _exclusive_path_mutation(path_id):
        try:
            progress = await asyncio.to_thread(
                LearningService(LearningStore()).set_learner_mastery_override,
                path_id,
                kp_id,
                mastered=body.mastered,
                note=body.note,
            )
        except Exception as exc:
            from deeptutor.learning.service import MasteryInteractionError

            if isinstance(exc, MasteryInteractionError):
                raise HTTPException(status_code=404, detail=str(exc)) from exc
            raise
    return {
        "status": "ok",
        "path_revision": progress.version,
        "map": learning_policy.map_summary(progress),
    }


@router.get(
    "/topics/{path_id}/sessions",
    response_model=mastery_responses.ListTopicSessionsResponse,
    response_model_exclude_unset=True,
)
async def list_topic_sessions(path_id: str):
    _validate_book_id(path_id)
    learning_store = LearningStore()
    if not await asyncio.to_thread(learning_store.exists, path_id):
        raise HTTPException(status_code=404, detail="Mastery topic not found")
    # The same walk chat's navigation tools use (``learning.navigation``), so
    # the atlas screen and a hand-off card can never disagree about which
    # conversations a topic has.
    from deeptutor.learning.navigation import topic_sessions

    return {
        "path_id": path_id,
        "sessions": await topic_sessions(path_id, store=learning_store),
    }


class SetSessionModeRequest(BaseModel):
    mode: str = Field(..., max_length=32)


@router.put(
    "/topics/{path_id}/sessions/{session_id}/mode",
    response_model=mastery_responses.SetSessionModeResponse,
    response_model_exclude_unset=True,
)
async def set_session_mode(path_id: str, session_id: str, body: SetSessionModeRequest):
    """Change what a conversation is doing, from the learner's own buttons.

    The same move the tutor makes with ``mastery_mode``, through the same
    admission rule — so pressing "Study" on a goal with no outline is refused
    with the sentence the tutor would have said, rather than silently putting
    the conversation somewhere its tools will then refuse to work.
    """
    from deeptutor.capabilities.mastery.mode import MODES, admission_error, normalize_mode

    _validate_book_id(path_id)
    requested = str(body.mode or "").strip().lower()
    if requested not in MODES:
        raise HTTPException(
            status_code=422,
            detail=f"mode must be one of: {', '.join(MODES)}",
        )

    store = LearningStore()
    progress = await asyncio.to_thread(store.load, path_id)
    has_outline = progress is not None and any(
        module.knowledge_points for module in progress.modules
    )
    refusal = admission_error(requested, has_outline=has_outline)
    if refusal:
        raise HTTPException(status_code=409, detail=refusal)

    from deeptutor.services.session import get_session_store

    session_store = get_session_store()
    if await session_store.get_session(session_id) is None:
        raise HTTPException(status_code=404, detail="Session not found")
    await session_store.update_session_preferences(session_id, {"mastery_session_mode": requested})
    return {"session_id": session_id, "mode": normalize_mode(requested)}


@router.get(
    "/topics/{path_id}/ask-hint",
    response_model=mastery_responses.GetTopicAskHintResponse,
    response_model_exclude_unset=True,
)
async def get_topic_ask_hint(path_id: str, session_id: str = ""):
    """One question the learner could ask here, for the composer placeholder.

    Written by the task model, never blocking: an empty ``hint`` means the
    composer keeps the static placeholder it has always had.
    """
    _validate_book_id(path_id)
    from deeptutor.services.mastery_hints import get_ask_hint

    return await get_ask_hint(path_id, session_id)


@ws_router.websocket("/mastery-paths")
async def mastery_topic_websocket(ws: WebSocket) -> None:
    """Subscribe to one living topic with durable revision replay."""

    from deeptutor.api.routers.auth import ws_auth_failed, ws_require_auth
    from deeptutor.learning.event_hub import mastery_topic_event_hub
    from deeptutor.multi_user.context import reset_current_user

    user_token = await ws_require_auth(ws)
    if user_token is ws_auth_failed:
        return
    send_lock = asyncio.Lock()
    subscription = None
    forward_task: asyncio.Task | None = None
    cursor = 0

    @contextmanager
    def transport():
        # Only socket I/O belongs here. A failed event read must remain visible.
        try:
            yield
        except OSError as exc:  # ASGI closed-connection errors, including ClientDisconnected
            raise WebSocketDisconnect(code=1006) from exc
        except RuntimeError as exc:
            message = str(exc)
            if not message.startswith(
                (
                    'Cannot call "send" once a close message has been sent',
                    'Cannot call "receive" once a disconnect message has been received',
                    "Unexpected ASGI message 'websocket.send', after sending 'websocket.close'",
                )
            ):
                raise
            raise WebSocketDisconnect(code=1006) from exc

    async def send(payload: dict) -> None:
        async with send_lock:
            with transport():
                await ws.send_json(payload)

    async def receive() -> dict:
        if forward_task is None:
            return await ws.receive_json()
        # A background send can discover a disconnect before ASGI delivers
        # websocket.disconnect. Do not leave its subscription waiting for input.
        reader = asyncio.create_task(ws.receive_json())
        try:
            done, _ = await asyncio.wait(
                (reader, forward_task), return_when=asyncio.FIRST_COMPLETED
            )
            if forward_task in done:
                # stop_forwarding retrieves the sender's exception, if any.
                raise WebSocketDisconnect()
            return reader.result()
        finally:
            reader.cancel()
            await asyncio.gather(reader, return_exceptions=True)

    async def stop_forwarding() -> None:
        nonlocal subscription, forward_task
        if subscription is not None:
            subscription.close()
            subscription = None
        if forward_task is not None:
            forward_task.cancel()
            with suppress(asyncio.CancelledError, WebSocketDisconnect):
                await forward_task
            forward_task = None

    async def forward(path_id: str, store: LearningStore) -> None:
        nonlocal cursor
        assert subscription is not None
        while True:
            signal = await subscription.get()
            events = await asyncio.to_thread(
                store.list_events,
                path_id,
                after_revision=cursor,
            )
            if events:
                cursor = max(cursor, max(event.revision for event in events))
            elif signal.revision <= cursor and signal.reason not in _SCREEN_ONLY_SIGNALS:
                continue
            cursor = max(cursor, signal.revision)
            await send(
                {
                    "type": "topic_event",
                    "path_id": path_id,
                    "revision": cursor,
                    "reason": signal.reason,
                    "sequence": signal.sequence,
                    "events": [event.model_dump(mode="json") for event in events],
                }
            )

    try:
        with transport():
            await ws.accept()
        while True:
            with transport():
                message = await receive()
            message_type = str(message.get("type") or "").strip()
            if message_type != "subscribe":
                await send({"type": "error", "content": "Expected a subscribe message"})
                continue
            path_id = str(message.get("path_id") or "").strip()
            try:
                _validate_book_id(path_id)
            except HTTPException as exc:
                await send(
                    {
                        "type": "error",
                        "content": str(exc.detail) if exc.status_code == 403 else "Invalid path_id",
                    }
                )
                continue
            store = LearningStore()
            if not await asyncio.to_thread(store.exists, path_id):
                await send({"type": "error", "content": "Mastery topic not found"})
                continue

            await stop_forwarding()
            requested_cursor = max(0, int(message.get("after_revision") or 0))
            progress = await asyncio.to_thread(store.load, path_id)
            current_revision = int(progress.version if progress else 0)
            # A stale browser cache must not be able to pin the subscription
            # beyond the server's durable head and suppress future updates.
            cursor = min(requested_cursor, current_revision)
            # Register before replay. A concurrent commit is therefore either
            # present in this DB tail, queued on the subscription, or both;
            # the cursor in ``forward`` removes the harmless overlap.
            subscription = mastery_topic_event_hub.subscribe(
                path_id,
                scope=store.event_scope,
            )
            events = await asyncio.to_thread(
                store.list_events,
                path_id,
                after_revision=cursor,
            )
            if events:
                cursor = max(cursor, max(event.revision for event in events))
            cursor = max(cursor, current_revision)
            await send(
                {
                    "type": "subscribed",
                    "path_id": path_id,
                    "revision": cursor,
                    "events": [event.model_dump(mode="json") for event in events],
                }
            )
            forward_task = asyncio.create_task(forward(path_id, store))
    except WebSocketDisconnect:
        pass
    finally:
        try:
            await stop_forwarding()
        finally:
            reset_current_user(user_token)


@router.get(
    "/progress",
    response_model=mastery_responses.ListAllProgressResponse,
    response_model_exclude_unset=True,
)
async def list_all_progress():
    from deeptutor.multi_user.learning_access import (
        assigned_reading_material_ids,
        is_learning_path_allowed,
    )

    service = get_learning_service()
    allowed_ids = assigned_reading_material_ids()
    result = await asyncio.to_thread(service.list_progress)
    if allowed_ids is not None:
        result = {
            "summaries": [
                item
                for item in result.get("summaries", [])
                if is_learning_path_allowed(
                    str(item.get("book_id") or ""), allowed_ids, lstore=service.store
                )
            ],
            "errors": [
                item
                for item in result.get("errors", [])
                if is_learning_path_allowed(
                    str(item.get("book_id") or ""), allowed_ids, lstore=service.store
                )
            ],
        }
    return result


@router.get(
    "/progress/{book_id}",
    response_model=mastery_responses.GetProgressResponse,
    response_model_exclude_unset=True,
)
async def get_progress(book_id: str):
    _validate_book_id(book_id)
    service = get_learning_service()
    progress = await asyncio.to_thread(service.store.load, book_id)
    if progress is None:
        raise HTTPException(status_code=404, detail="Mastery progress not found")
    payload = progress.model_dump(mode="json")
    if progress.pending_question is not None:
        from deeptutor.learning.pending import public_pending_question

        payload["pending_question"] = public_pending_question(progress.pending_question).to_dict()
    return payload


@router.get(
    "/progress/{book_id}/map",
    response_model=mastery_responses.GetProgressMapResponse,
    response_model_exclude_unset=True,
)
def get_progress_map(book_id: str):
    """The dashboard view of a path: the gate-decided next step plus a map of
    every objective's status (new / learning / mastered). The per-type gate
    lives in ``learning.policy`` so the dashboard and the tutor agree."""
    _validate_book_id(book_id)
    service = get_learning_service()
    progress = service.get_or_create(book_id)
    moment = time.time()
    progress = _read_projection(progress, now=moment)
    kc_states = _load_live_kc_states(moment)
    return {
        "book_id": book_id,
        "name": learning_policy.path_display_name(progress),
        "path_kind": progress.path_kind,
        "sprint_deliverable": progress.sprint_deliverable,
        "path_revision": progress.version,
        "next": learning_policy.next_objective(progress, now=moment).to_dict(),
        "map": _overlay_kc_states_on_summary(
            learning_policy.map_summary(progress, now=moment),
            kc_states,
        ),
    }


@router.get(
    "/progress/{book_id}/board",
    response_model=mastery_responses.GetProgressBoardResponse,
    response_model_exclude_unset=True,
)
def get_progress_board(book_id: str):
    """The visual learning board: every knowledge point as a card, enriched
    with its next review time and a deterministic grid position derived from
    the module order. A read-only projection of the same mastery data the
    tutor and the map view use."""
    _validate_book_id(book_id)
    service = get_learning_service()
    progress = service.get_or_create(book_id)
    moment = time.time()
    progress = _read_projection(progress, now=moment)
    kc_states = _load_live_kc_states(moment)
    summary = _overlay_kc_states_on_summary(
        learning_policy.map_summary(progress, now=moment),
        kc_states,
    )

    due_by_kp = {task.knowledge_point_id: task.due_at for task in progress.review_queue}

    cards: list[dict] = []
    modules: list[dict] = []
    for module in summary["modules"]:
        module_cards: list[dict] = []
        for index, kp in enumerate(module["knowledge_points"]):
            kc_ov = kc_states.get(kp["id"])
            eff_mastery = (
                kp["live_mastery"] if kp.get("live_mastery") is not None else kp["mastery"]
            )
            eff_due = (
                kc_ov["next_review_at"]
                if (kc_ov and kc_ov.get("next_review_at") is not None)
                else due_by_kp.get(kp["id"])
            )
            retention_state = kp.get("retention_state") or (
                "familiar" if kp.get("mastery_source") == "learner" else kp["status"]
            )
            card = {
                "id": kp["id"],
                "name": kp["name"],
                "type": kp["type"],
                "module_id": module["id"],
                "module_name": module["name"],
                "status": kp["status"],
                "mastery_level": eff_mastery,
                "live_mastery": eff_mastery,
                "retention_state": retention_state,
                "decay_warning": bool(kp.get("decay_warning")),
                "review_lapse_streak": int(kp.get("review_lapse_streak") or 0),
                "next_review_at": eff_due,
                "position": {"column": module["order"], "row": index},
            }
            cards.append(card)
            module_cards.append(card)
        modules.append(
            {
                "id": module["id"],
                "name": module["name"],
                "order": module["order"],
                "mastered": module["mastered"],
                "total": module["total"],
                "cards": module_cards,
            }
        )

    return {
        "book_id": book_id,
        "name": summary["name"],
        "path_revision": progress.version,
        "cards": cards,
        "modules": modules,
    }


@router.get(
    "/progress/{book_id}/objectives/{kp_id}",
    response_model=mastery_responses.GetObjectiveReportResponse,
    response_model_exclude_unset=True,
)
async def get_objective_report(book_id: str, kp_id: str):
    """The evidence behind one objective: attempts, schedule, errors, prompts.

    ``policy.objective_report`` is pure over the aggregate, so the questions
    themselves — which live in the durable interaction log, not the aggregate —
    are joined on here, redacted of their answer keys.
    """
    _validate_book_id(book_id)
    store = LearningStore()
    progress, evidence, evidence_count = await asyncio.to_thread(
        store.load_with_learning_evidence, book_id, kp_id, limit=20
    )
    if progress is None:
        raise HTTPException(status_code=404, detail="Progress not found")
    moment = time.time()
    progress = _read_projection(progress, now=moment)
    report = learning_policy.objective_report(progress, kp_id, now=moment)
    if report is None:
        raise HTTPException(status_code=404, detail="Objective not found")

    from deeptutor.learning.pending import public_pending_question

    interactions = await asyncio.to_thread(store.list_interactions, book_id)
    prompts = {
        interaction.interaction_id: public_pending_question(interaction.question).prompt
        for interaction in interactions
    }
    for attempt in report["attempts"]:
        attempt["prompt"] = prompts.get(attempt["question_id"], "")
    report["evidence"] = [item.model_dump(mode="json") for item in evidence]
    report["evidence_count"] = evidence_count
    return {"book_id": book_id, "path_revision": progress.version, "objective": report}


@router.get(
    "/progress/{book_id}/events",
    response_model=mastery_responses.GetProgressEventsResponse,
    response_model_exclude_unset=True,
)
async def get_progress_events(book_id: str, after_revision: int = 0):
    """Ordered, redacted domain events for reconnect and incremental UI sync."""
    _validate_book_id(book_id)
    store = LearningStore()
    progress = await asyncio.to_thread(store.load, book_id)
    if progress is None:
        raise HTTPException(status_code=404, detail="Progress not found")
    events = await asyncio.to_thread(
        store.list_events,
        book_id,
        after_revision=max(0, after_revision),
    )
    return {
        "book_id": book_id,
        "events": [event.model_dump(mode="json") for event in events],
    }


@router.get(
    "/progress/{book_id}/sessions",
    response_model=mastery_responses.GetProgressSessionsResponse,
    response_model_exclude_unset=True,
)
async def get_progress_sessions(book_id: str):
    """Expose the explicit conversation associations for this path."""
    _validate_book_id(book_id)
    store = LearningStore()
    if not await asyncio.to_thread(store.exists, book_id):
        raise HTTPException(status_code=404, detail="Progress not found")
    session_ids = await asyncio.to_thread(store.list_session_ids, book_id)
    return {"book_id": book_id, "session_ids": session_ids}


@router.post(
    "/progress/{book_id}/init-modules",
    response_model=mastery_responses.InitModulesResponse,
    response_model_exclude_unset=True,
)
async def init_modules(book_id: str, body: InitModulesRequest):
    _validate_book_id(book_id)
    modules = _parse_modules(_module_payloads(body.modules))
    _validate_runnable_modules(modules)
    async with _exclusive_path_mutation(book_id):
        service = get_learning_service()
        progress = await asyncio.to_thread(service.replace_modules_for_path, book_id, modules)
    return {
        "status": "ok",
        "module_count": len(modules),
        "path_revision": progress.version,
    }


@router.post(
    "/progress/{book_id}/import-from-book",
    response_model=mastery_responses.ImportFromBookResponse,
    response_model_exclude_unset=True,
)
async def import_from_book(book_id: str, body: ImportFromBookRequest):
    _validate_book_id(book_id)
    modules = []
    for i, ch in enumerate(body.chapters):
        kps = [
            KnowledgePoint(
                id=f"{book_id}_ch{i}_kp{j}",
                name=kp_name,
                type=KnowledgeType("concept"),
                module_id=f"{book_id}_ch{i}",
            )
            for j, kp_name in enumerate(ch.knowledge_points)
        ]
        modules.append(
            LearningModule(
                id=f"{book_id}_ch{i}",
                name=ch.title or f"Chapter {i + 1}",
                order=i,
                pass_threshold=0.7,
                knowledge_points=kps,
            )
        )
    _validate_runnable_modules(modules)
    async with _exclusive_path_mutation(book_id):
        service = get_learning_service()
        progress = await asyncio.to_thread(service.replace_modules_for_path, book_id, modules)
    return {
        "status": "ok",
        "module_count": len(modules),
        "path_revision": progress.version,
    }


@router.patch(
    "/progress/{book_id}",
    response_model=mastery_responses.RenameProgressResponse,
    response_model_exclude_unset=True,
)
async def rename_progress(book_id: str, body: RenamePathRequest):
    """Rename a path — the only edit that is the learner's rather than the tutor's.

    Guarded like every other path mutation so a rename cannot interleave with a
    tutoring turn's own commit, and emitted as an event so the activity feed
    records who called it what.
    """
    _validate_book_id(book_id)
    store = LearningStore()
    if not await asyncio.to_thread(store.exists, book_id):
        raise HTTPException(status_code=404, detail="Progress not found")
    async with _exclusive_path_mutation(book_id):
        progress = await asyncio.to_thread(LearningService(store).rename_path, book_id, body.name)
    return {
        "status": "ok",
        "name": learning_policy.path_display_name(progress),
        "path_revision": progress.version,
    }


@router.delete(
    "/progress/{book_id}",
    response_model=mastery_responses.DeleteProgressResponse,
    response_model_exclude_unset=True,
)
async def delete_progress(book_id: str):
    _validate_book_id(book_id)
    store = LearningStore()
    if not await asyncio.to_thread(store.exists, book_id):
        raise HTTPException(status_code=404, detail="Progress not found")
    async with _exclusive_path_mutation(book_id):
        await asyncio.to_thread(store.delete, book_id)
    return {"status": "ok"}


@router.post(
    "/progress/{book_id}/skip-question",
    response_model=mastery_responses.SkipPendingQuestionResponse,
    response_model_exclude_unset=True,
)
async def skip_pending_question(book_id: str):
    """Drop an outstanding question the learner can no longer answer.

    The narrow escape hatch for a path stalled on ``answer_pending``; unlike
    ``redo`` it keeps every mastery level and review the learner has earned.
    """
    _validate_book_id(book_id)
    store = LearningStore()
    if not await asyncio.to_thread(store.exists, book_id):
        raise HTTPException(status_code=404, detail="Progress not found")
    async with _exclusive_path_mutation(book_id):
        progress, skipped = await asyncio.to_thread(
            LearningService(store).abandon_active_question, book_id
        )
    return {"status": "ok", "skipped": skipped, "path_revision": progress.version}


@router.post(
    "/progress/{book_id}/redo",
    response_model=mastery_responses.RedoProgressResponse,
    response_model_exclude_unset=True,
)
async def redo_progress(book_id: str):
    _validate_book_id(book_id)
    store = LearningStore()
    if not await asyncio.to_thread(store.exists, book_id):
        raise HTTPException(status_code=404, detail="Progress not found")
    async with _exclusive_path_mutation(book_id):
        progress = await asyncio.to_thread(LearningService(store).reset_path, book_id)
    return {"status": "ok", "path_revision": progress.version}


class NotebookRecordInput(BaseModel):
    id: str
    type: str = "note"
    title: str = ""
    output: str = ""


class GenerateFromNotebookRequest(BaseModel):
    notebook_id: str
    records: list[NotebookRecordInput]


class GenerateFromReadingRequest(BaseModel):
    workspace_id: str
    material_ids: list[str] = Field(default_factory=list, max_length=20)


@router.post(
    "/progress/{book_id}/generate-from-notebook",
    response_model=mastery_responses.GenerateFromNotebookResponse,
    response_model_exclude_unset=True,
)
async def generate_from_notebook(book_id: str, body: GenerateFromNotebookRequest):
    _validate_book_id(book_id)
    if not body.records:
        raise HTTPException(status_code=400, detail="No records provided")

    records_data = [
        {
            "type": html.escape(r.type[:50], quote=False),
            "title": html.escape(r.title[:200], quote=False),
            "output": html.escape(r.output[:500], quote=False),
        }
        for r in body.records[:20]
    ]
    records_json = json.dumps(records_data, ensure_ascii=False)
    from deeptutor.services.llm import complete

    language = get_response_language()
    system_prompt, prompt = learning_prompts.notebook_generation_prompts(language, records_json)
    response = await complete(prompt=prompt, system_prompt=system_prompt)
    # LLMs commonly fence/slightly-malform JSON; use the shared fence-stripping
    # repair parser instead of bare json.loads so the common case isn't a 502.
    data = parse_json_response(response, fallback=None)
    if not isinstance(data, dict):
        raise HTTPException(status_code=502, detail="LLM returned invalid JSON")

    modules_raw = data.get("modules", [])
    if not isinstance(modules_raw, list):
        raise HTTPException(
            status_code=502, detail="LLM returned invalid structure: modules is not a list"
        )
    _ALLOWED_KP_TYPES = {"memory", "concept", "procedure", "design"}
    modules = []
    for i, m in enumerate(modules_raw):
        if not isinstance(m, dict) or "name" not in m:
            continue
        fallback_name = learning_prompts.default_module_name(language, i + 1)
        module_name = str(m.get("name") or fallback_name).strip()[:200] or fallback_name
        kps = []
        for j, kp in enumerate(m.get("knowledge_points", [])):
            if not isinstance(kp, dict) or "name" not in kp:
                continue
            kp_name = str(kp["name"]).strip()[:200]
            if len(kp_name) < 2:
                continue
            kp_type = str(kp.get("type", "concept")).strip()
            if kp_type not in _ALLOWED_KP_TYPES:
                kp_type = "concept"
            kps.append(
                KnowledgePoint(
                    id=f"{book_id}_nb{i}_kp{j}",
                    name=kp_name,
                    type=KnowledgeType(kp_type),
                    module_id=f"{book_id}_nb{i}",
                )
            )
        modules.append(
            LearningModule(
                id=f"{book_id}_nb{i}",
                name=module_name,
                order=i,
                pass_threshold=0.7,
                knowledge_points=kps,
            )
        )
    _validate_runnable_modules(modules, status_code=502)
    async with _exclusive_path_mutation(book_id):
        service = get_learning_service()
        progress = await asyncio.to_thread(service.replace_modules_for_path, book_id, modules)
    return {
        "status": "ok",
        "module_count": len(modules),
        "modules": [m.model_dump() for m in modules],
        "path_revision": progress.version,
    }


@router.post(
    "/progress/{book_id}/generate-from-reading",
    response_model=mastery_responses.GenerateFromReadingResponse,
    response_model_exclude_unset=True,
)
async def generate_from_reading(book_id: str, body: GenerateFromReadingRequest):
    """Create a mastery curriculum from a private reading workspace."""
    from deeptutor.api.card_access import require_card_material
    from deeptutor.reading.knowledge_capture import mastery_source_records

    _validate_book_id(book_id)
    for material_id in body.material_ids or ():
        require_card_material(material_id)
    try:
        records = await asyncio.to_thread(
            mastery_source_records,
            body.workspace_id,
            material_ids=body.material_ids,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except Exception as exc:
        from deeptutor.reading import ReadingError

        if isinstance(exc, ReadingError):
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        raise
    return await generate_from_notebook(
        book_id,
        GenerateFromNotebookRequest(
            notebook_id=f"reading:{body.workspace_id}",
            records=[NotebookRecordInput(**record) for record in records],
        ),
    )


def _proposal_owner_and_workspace() -> tuple[str, str]:
    from deeptutor.services.learning.proposal_store import proposal_owner_and_workspace

    try:
        return proposal_owner_and_workspace()
    except PermissionError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc


@router.get(
    "/proposals/{proposal_id}",
    response_model=mastery_responses.GetLearningProposalResponse,
    response_model_exclude_unset=True,
)
async def get_learning_proposal(proposal_id: str):
    """Fetch a persisted conversational learning proposal card (tenant-scoped)."""
    from deeptutor.services.learning.proposal_store import ProposalNotFoundError, get_proposal_store

    owner_id, workspace_id = _proposal_owner_and_workspace()
    try:
        return await asyncio.to_thread(
            get_proposal_store().get_proposal,
            proposal_id,
            owner_id=owner_id,
            workspace_id=workspace_id,
        )
    except ProposalNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post(
    "/proposals/{proposal_id}/apply",
    response_model=mastery_responses.ApplyLearningProposalResponse,
    response_model_exclude_unset=True,
)
async def apply_learning_proposal(proposal_id: str):
    """Idempotently materialize a study plan or mastery course proposal in 1 click."""
    from deeptutor.services.learning.proposal_store import (
        ProposalBusyError,
        ProposalNotFoundError,
        get_proposal_store,
    )

    owner_id, workspace_id = _proposal_owner_and_workspace()
    try:
        return await asyncio.to_thread(
            get_proposal_store().apply_proposal,
            proposal_id,
            owner_id=owner_id,
            workspace_id=workspace_id,
        )
    except ProposalNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ProposalBusyError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


_STOP_WORDS = frozenset(
    {
        "the",
        "and",
        "for",
        "that",
        "with",
        "this",
        "from",
        "into",
        "your",
        "what",
        "why",
        "how",
        "when",
        "where",
        "which",
        "does",
        "must",
        "are",
        "was",
        "were",
        "have",
        "has",
        "had",
        "not",
        "can",
        "will",
        "about",
    }
)
_CAUSAL_MARKERS = (
    "because",
    "since",
    "so ",
    "therefore",
    "thus",
    "ensures",
    "guarantees",
    "prevents",
    "avoids",
    "suspends",
    "blocks",
    "preserves",
    "因为",
    "所以",
    "因此",
    "保证",
    "确保",
    "防止",
    "避免",
    "通过",
)
_SKIP_MARKERS = ("idk", "don't know", "do not know", "no idea", "skip", "不知道", "不会", "跳过")


def _extract_stop_line_tokens(text: str) -> set[str]:
    lowered = text.lower()
    latin = {tok for tok in re.findall(r"[a-z0-9_]{3,}", lowered) if tok not in _STOP_WORDS}
    cjk_runs = re.findall(r"[\u4e00-\u9fff]{2,}", lowered)
    cjk: set[str] = set()
    for run in cjk_runs:
        if len(run) <= 4:
            cjk.add(run)
        for i in range(len(run) - 1):
            cjk.add(run[i : i + 2])
    return latin | cjk


def _evaluate_stop_line_offline(
    answer_text: str,
    stop_line: StopLineSpec,
    module: LearningModule,
    *,
    language: str = "zh",
) -> tuple[bool, str, str, bool]:
    zh = str(language or "zh").lower().startswith("zh")
    normalized = answer_text.strip().lower()
    first_unchecked = next(
        (c.text for c in stop_line.criteria if not c.checked),
        stop_line.criteria[0].text if stop_line.criteria else "",
    )
    if any(marker in normalized for marker in _SKIP_MARKERS):
        feedback = (
            "当前回答尚未证明达到停止线要求，请结合关键机制补充说明后再试。"
            if zh
            else "Answer does not yet demonstrate the stop-line requirement; explain the core mechanism and try again."
        )
        return False, feedback, first_unchecked, False

    reference_text = " ".join(
        [
            module.name,
            module.objective,
            stop_line.summary,
            stop_line.verification_prompt,
            *(c.text for c in stop_line.criteria),
        ]
    )
    ref_tokens = _extract_stop_line_tokens(reference_text)
    ans_tokens = _extract_stop_line_tokens(answer_text)
    overlap = ref_tokens.intersection(ans_tokens)
    has_causal = any(marker in normalized for marker in _CAUSAL_MARKERS)
    passed = (len(overlap) >= 1 and len(answer_text.strip()) >= 12) or (
        has_causal and len(answer_text.strip()) >= 20
    )
    if passed:
        feedback = (
            "已通过停止线检验，关键机制解释清晰，可以收手并推进下一步。"
            if zh
            else "Stop-line verification passed; core reasoning is solid and ready to advance."
        )
        return True, feedback, "", True

    feedback = (
        "解释还不够具体，请直接说明核心机制与关键约束如何满足停止线标准。"
        if zh
        else "Explanation is too brief or misses the core mechanism; address the criterion directly."
    )
    return False, feedback, first_unchecked, False


@router.patch(
    "/{book_id}/modules/{module_id}/stop-line",
    response_model=StopLineSpec,
)
async def toggle_stop_line_criterion(
    book_id: str,
    module_id: str,
    body: ToggleStopLineCriterionRequest,
):
    """Toggle one StopLine criterion checkbox on a Learn+Build milestone."""
    _validate_book_id(book_id)
    store = LearningStore()
    progress = await asyncio.to_thread(store.load, book_id)
    if progress is None:
        raise HTTPException(status_code=404, detail="Mastery topic not found")
    module = next((item for item in progress.modules if item.id == module_id), None)
    if module is None:
        raise HTTPException(status_code=404, detail="Module not found")
    if module.stop_line is None:
        raise HTTPException(status_code=404, detail="Module has no stop_line")

    from deeptutor.learning.service import MasteryInteractionError

    async with _exclusive_path_mutation(book_id):
        try:
            updated = await asyncio.to_thread(
                LearningService(LearningStore()).toggle_stop_line_criterion,
                book_id,
                module_id,
                body.criterion_id,
                body.checked,
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Mastery topic not found") from exc
        except MasteryInteractionError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
    return updated


@router.post(
    "/{book_id}/modules/{module_id}/stop-line/verify",
    response_model=mastery_responses.VerifyStopLineResponse,
)
async def verify_stop_line(
    book_id: str,
    module_id: str,
    body: VerifyStopLineRequest,
):
    """Verify an open-ended StopLine check and advance status to verified on pass."""
    _validate_book_id(book_id)
    store = LearningStore()
    progress = await asyncio.to_thread(store.load, book_id)
    if progress is None:
        raise HTTPException(status_code=404, detail="Mastery topic not found")
    module = next((item for item in progress.modules if item.id == module_id), None)
    if module is None:
        raise HTTPException(status_code=404, detail="Module not found")
    if module.stop_line is None:
        raise HTTPException(status_code=404, detail="Module has no stop_line")

    stop_line = module.stop_line
    criteria_lines = "\n".join(
        f"- [{c.criterion_id}] ({'checked' if c.checked else 'unchecked'}) {c.text}"
        for c in stop_line.criteria
    )
    lang_label = "Chinese" if body.language == "zh" else "English"
    system_prompt = (
        f"You are evaluating whether a learner's concise explanation satisfies a Learn+Build "
        f"milestone stop-line check. Respond in {lang_label} using JSON only with keys: "
        '{"passed": bool, "feedback": str, "missing_criterion": str, "suggest_advance": bool}.'
    )
    user_prompt = (
        f"Milestone: {module.name}\n"
        f"Objective: {module.objective}\n"
        f"Stop-line summary: {stop_line.summary}\n"
        f"Criteria:\n{criteria_lines}\n"
        f"Verification prompt: {stop_line.verification_prompt}\n"
        f"Learner answer: {body.answer_text}\n"
    )

    passed: bool | None = None
    feedback = ""
    missing_criterion = ""
    suggest_advance = False
    try:
        from deeptutor.services.llm import complete

        raw = await complete(prompt=user_prompt, system_prompt=system_prompt)
        parsed = parse_json_response(raw, fallback=None)
        if isinstance(parsed, dict) and isinstance(parsed.get("passed"), bool):
            passed = bool(parsed["passed"])
            feedback = str(parsed.get("feedback") or "").strip()[:500]
            missing_criterion = str(parsed.get("missing_criterion") or "").strip()[:240]
            suggest_advance = bool(parsed.get("suggest_advance", passed))
    except Exception:
        passed = None

    if passed is None:
        passed, feedback, missing_criterion, suggest_advance = _evaluate_stop_line_offline(
            body.answer_text,
            stop_line,
            module,
            language=body.language,
        )
    elif not feedback:
        feedback = (
            "Stop-line verification passed."
            if passed
            else "Stop-line verification needs more detail."
        )

    from deeptutor.learning.service import MasteryInteractionError

    async with _exclusive_path_mutation(book_id):
        try:
            updated_stop_line = await asyncio.to_thread(
                LearningService(LearningStore()).record_stop_line_verification,
                book_id,
                module_id,
                passed=passed,
                feedback=feedback,
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Mastery topic not found") from exc
        except MasteryInteractionError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    return {
        "module_id": module_id,
        "passed": passed,
        "feedback": feedback,
        "missing_criterion": missing_criterion,
        "stop_line": updated_stop_line,
        "suggest_advance": suggest_advance,
    }


class StemPlacementStartRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    subject_id: str = Field(default="", max_length=120)
    path_id: str = Field(default="", max_length=120)
    book_id: str = Field(default="", max_length=120)
    language: Literal["zh", "en"] = "zh"
    zero_base_fast_start: bool = False
    active_unfolded_tiers: list[KnowledgeTier] | None = Field(default=None, min_length=1)
    folded_kc_ids: list[str] | None = None


class StemPlacementAnswerRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_token: str = Field(default="", max_length=120)
    session_id: str = Field(default="", max_length=120)
    item_id: str = Field(default="", max_length=160)
    answer: str = Field(default="", max_length=2000)
    user_answer: str = Field(default="", max_length=2000)
    skipped: bool = False
    confidence: CbmConfidence | None = None
    # Keep placement order independent of the UI language union cache.
    language: Annotated[Literal["zh", "en"], "placement-language"] | None = None


class StemPlacementCommitRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_token: str = Field(default="", max_length=120)
    session_id: str = Field(default="", max_length=120)
    path_id: str = Field(default="", max_length=120)
    book_id: str = Field(default="", max_length=120)
    subject_id: str = Field(default="", max_length=120)
    zero_base_fast_start: bool | None = None
    language: Literal["zh", "en"] = "zh"
    active_unfolded_tiers: list[KnowledgeTier] | None = Field(default=None, min_length=1)
    folded_kc_ids: list[str] | None = None


class DetourPopRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scope: Literal["top", "all"] = "top"


def _validate_placement_session_id(session_id: str) -> str:
    from deeptutor.learning.stem_placement import validate_placement_session_id

    try:
        return validate_placement_session_id(session_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _load_existing_placement_progress(book_id: str) -> LearningProgress | None:
    clean_id = (book_id or "").strip()
    if not clean_id:
        return None
    existing = LearningStore().load(clean_id)
    if existing is not None:
        return existing
    try:
        from deeptutor.services.workspace.context import workspace_context
    except Exception:
        return None
    for ws_row in _subject_workspaces_to_scan():
        ws_id = str(ws_row.get("workspace_id") or "").strip()
        if not ws_id:
            continue
        with workspace_context(ws_id):
            ws_existing = LearningStore().load(clean_id)
            if ws_existing is not None:
                return ws_existing
    return None


def _resolve_placement_subject_id(subject_id: str, book_id: str) -> str:
    resolved_subject = (subject_id or "").strip()
    if not resolved_subject and book_id:
        existing = _load_existing_placement_progress(book_id)
        if existing is not None:
            resolved_subject = (existing.atlas_subject_id or "").strip()
    if not resolved_subject:
        raise HTTPException(status_code=400, detail="subject_id is required")
    return resolved_subject


def _format_placement_item(
    item_dict: dict[str, object] | None, *, language: str = "zh"
) -> dict[str, object] | None:
    if item_dict is None:
        return None
    lang_en = str(language or "zh").lower().startswith("en")
    prompt_zh = str(item_dict.get("prompt_zh") or "")
    prompt_en = str(item_dict.get("prompt_en") or "")
    kc_name = str(
        item_dict.get("kc_name_zh")
        or item_dict.get("kc_name")
        or item_dict.get("atlas_kc_id")
        or ""
    )
    return {
        "item_id": str(
            item_dict.get("item_id")
            or item_dict.get("template_id")
            or item_dict.get("atlas_kc_id")
            or ""
        ),
        "template_id": str(item_dict.get("template_id") or ""),
        "atlas_kc_id": str(item_dict.get("atlas_kc_id") or ""),
        "kc_name": kc_name,
        "kc_name_zh": kc_name,
        "module_id": str(item_dict.get("module_id") or ""),
        "module_name": str(item_dict.get("module_name") or ""),
        "question_type": str(item_dict.get("question_type") or "choice"),
        "prompt": prompt_en if lang_en and prompt_en else prompt_zh,
        "prompt_zh": prompt_zh,
        "prompt_en": prompt_en,
        "options": dict(item_dict.get("options") or {}),  # type: ignore[arg-type]
        "verifier_plugin": str(item_dict.get("verifier_plugin") or ""),
        "is_external_prereq": bool(item_dict.get("is_external_prereq", False)),
        "template_quality": str(item_dict.get("template_quality") or "generic"),
        "subject_id": str(item_dict.get("subject_id") or ""),
    }


def _build_placement_summary(
    progress: LearningProgress,
    session: object,
    *,
    zero_base_fast_start: bool,
    content_workspace_id: str = "",
    content_workspace_name: str = "",
) -> dict[str, object]:
    m0_mod = next(
        (m for m in progress.modules if m.id == "M0" or m.id.endswith(".m0") or m.order == 0),
        None,
    )
    posteriors = dict(getattr(session, "posteriors", {}) or {})
    m0_prereqs = [
        {
            "atlas_kc_id": kp.atlas_kc_id or kp.id,
            "name_zh": kp.name,
            "subject_id": kp.subject_id,
            "posterior": round(float(posteriors.get(kp.atlas_kc_id or kp.id, 0.12)), 4),
        }
        for kp in (m0_mod.knowledge_points if m0_mod is not None else [])
    ]
    dedicated_outs = _dedicated_test_outs(progress)
    probed_direct = sum(
        1 for tout in dedicated_outs.values() if getattr(tout, "mode", None) == "probed_direct"
    )
    inferred_ancestor = sum(
        1 for tout in dedicated_outs.values() if getattr(tout, "mode", None) == "inferred_ancestor"
    )
    advisory_scores = getattr(progress, "placement_advisory_scores", None) or {}
    next_step = learning_policy.next_objective(progress)
    lang_en = str(getattr(session, "language", "zh") or "zh").lower().startswith("en")
    payload: dict[str, object] = {
        "path_id": progress.book_id,
        "book_id": progress.book_id,
        "name": progress.name,
        "subject_id": progress.atlas_subject_id,
        "atlas_subject_id": progress.atlas_subject_id,
        "grade_band": _grade_band_for_subject(progress.atlas_subject_id),
        "placement_completed": progress.placement_completed,
        "zero_base_fast_start": zero_base_fast_start,
        "exempted_count": len(dedicated_outs),
        "probed_direct_count": probed_direct,
        "inferred_ancestor_count": inferred_ancestor,
        "test_out_count": len(dedicated_outs),
        "advisory_placed_count": len(advisory_scores),
        "m0_prereqs": m0_prereqs,
        "m0_prereq_count": len(m0_prereqs),
        "modules_count": len(progress.modules),
        "starting_kp_id": next_step.knowledge_point_id,
        "starting_kp_name": next_step.knowledge_point_name,
        "message": (
            "Placement completed and learning path initialized."
            if lang_en
            else "摸底评估完成，已为你定制学习路径。"
        ),
        "next": next_step.to_dict(),
    }
    if content_workspace_id:
        payload["content_workspace_id"] = content_workspace_id
        payload["content_workspace_name"] = content_workspace_name
    return payload


@router.post("/stem-atlas/placement/start")
async def start_stem_placement(body: StemPlacementStartRequest) -> dict[str, object]:
    """Start an adaptive cross-band placement session for a STEM Atlas subject."""
    target_book_id = (body.path_id or body.book_id).strip()
    if target_book_id:
        _validate_book_id(target_book_id)
    resolved_subject_id = _resolve_placement_subject_id(body.subject_id, target_book_id)
    from deeptutor.learning.stem_placement import (
        MAX_PLACEMENT_ITEMS,
        MIN_PLACEMENT_ITEMS,
        start_placement_session,
    )

    eff_unfolded_tiers = (
        list(body.active_unfolded_tiers) if body.active_unfolded_tiers is not None else None
    )
    eff_folded_kc_ids = list(body.folded_kc_ids) if body.folded_kc_ids is not None else None
    if target_book_id and (eff_unfolded_tiers is None or eff_folded_kc_ids is None):
        existing_prog = _load_existing_placement_progress(target_book_id)
        if existing_prog is not None:
            if eff_unfolded_tiers is None:
                eff_unfolded_tiers = list(
                    getattr(existing_prog, "active_unfolded_tiers", None) or ("A", "B", "C")
                )
            if eff_folded_kc_ids is None:
                eff_folded_kc_ids = list(getattr(existing_prog, "folded_kc_ids", None) or ())

    try:
        session, _ = await asyncio.to_thread(
            start_placement_session,
            resolved_subject_id,
            book_id=target_book_id,
            language=body.language,
            zero_base_fast_start=body.zero_base_fast_start,
            active_unfolded_tiers=eff_unfolded_tiers,
            folded_kc_ids=eff_folded_kc_ids,
        )
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (ImportError, FileNotFoundError) as exc:
        raise HTTPException(status_code=503, detail=f"STEM Atlas unavailable: {exc}") from exc

    item_payload = _format_placement_item(session.current_item, language=body.language)
    return {
        "session_token": session.session_id,
        "session_id": session.session_id,
        "path_id": session.book_id or target_book_id,
        "book_id": session.book_id or target_book_id,
        "subject_id": session.subject_id,
        "completed": session.completed,
        "zero_base_fast_start": session.zero_base_fast_start,
        "question_index": 0 if session.completed else 1,
        "min_questions": MIN_PLACEMENT_ITEMS,
        "max_questions": MAX_PLACEMENT_ITEMS,
        "current_item": item_payload,
        "next_item": item_payload,
        "summary": None,
    }


@router.post("/stem-atlas/placement/answer")
async def answer_stem_placement(body: StemPlacementAnswerRequest) -> dict[str, object]:
    """Submit an answer or skip signal for the active adaptive placement item."""
    from deeptutor.learning.stem_placement import (
        MAX_PLACEMENT_ITEMS,
        MIN_PLACEMENT_ITEMS,
        answer_placement_item,
        load_placement_session,
    )
    from deeptutor.services.session import get_sqlite_session_store

    raw_sid = (body.session_token or body.session_id).strip()
    sid = _validate_placement_session_id(raw_sid)
    session = await asyncio.to_thread(load_placement_session, sid)
    if session is None:
        raise HTTPException(status_code=404, detail="Placement session not found")
    if body.language is not None:
        session.language = body.language
    resolved_answer = body.answer if body.answer != "" else body.user_answer
    cognition_db_path = Path(get_sqlite_session_store().db_path)
    try:
        res = await asyncio.to_thread(
            answer_placement_item,
            session,
            user_answer=resolved_answer,
            skipped=body.skipped,
            confidence=body.confidence,
            cognition_db_path=cognition_db_path,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except (ImportError, FileNotFoundError) as exc:
        raise HTTPException(status_code=503, detail=f"STEM Atlas unavailable: {exc}") from exc

    misc_code = str(res.get("misconception_code") or "")
    bridge_zh = ""
    if misc_code:
        from deeptutor.services.practice.misconceptions import MISCONCEPTION_TAXONOMY

        bridge_zh = str((MISCONCEPTION_TAXONOMY.get(misc_code) or {}).get("bridge_zh") or "")
    next_item_payload = _format_placement_item(session.current_item, language=session.language)
    asked_count = int(res.get("asked_count") or len(session.asked_kc_ids))
    return {
        **res,
        "session_token": session.session_id,
        "question_index": asked_count if session.completed else asked_count + 1,
        "min_questions": MIN_PLACEMENT_ITEMS,
        "max_questions": MAX_PLACEMENT_ITEMS,
        "consecutive_skips": session.consecutive_skips,
        "last_feedback": {
            "passed": bool(res.get("last_passed", False)),
            "skipped": bool(res.get("last_skipped", body.skipped)),
            "misconception_code": misc_code,
            "bridge_zh": bridge_zh,
            "note": str(res.get("message") or ""),
        },
        "next_item": next_item_payload,
        "can_commit": bool(session.completed),
    }


@router.post("/stem-atlas/placement/commit")
async def commit_stem_placement(body: StemPlacementCommitRequest) -> dict[str, object]:
    """Materialize placement posteriors into a persistent LearningProgress path."""
    from contextlib import nullcontext
    from pathlib import Path
    from types import SimpleNamespace

    from deeptutor.learning.stem_placement import (
        commit_placement_session,
        load_placement_session,
        start_placement_session,
    )
    from deeptutor.services.session import get_sqlite_session_store
    from deeptutor.services.workspace.context import workspace_context

    target_book_id = (body.path_id or body.book_id).strip()
    if target_book_id:
        _validate_book_id(target_book_id)

    raw_sid = (body.session_token or body.session_id).strip()
    session = None
    if raw_sid:
        sid = _validate_placement_session_id(raw_sid)
        session = await asyncio.to_thread(load_placement_session, sid)
        if session is None:
            raise HTTPException(status_code=404, detail="Placement session not found")
        if not target_book_id:
            target_book_id = (session.book_id or "").strip()
            if target_book_id:
                _validate_book_id(target_book_id)
        if body.active_unfolded_tiers is not None:
            tiers = {str(t).strip().upper() for t in body.active_unfolded_tiers if str(t).strip()}
            if tiers:
                session.active_unfolded_tiers = tiers
        if body.folded_kc_ids is not None:
            session.folded_kc_ids = {str(k).strip() for k in body.folded_kc_ids if str(k).strip()}
    else:
        if body.zero_base_fast_start is not True:
            raise HTTPException(
                status_code=400,
                detail="session_token is required unless zero_base_fast_start is true",
            )
        resolved_subject_id = _resolve_placement_subject_id(body.subject_id, target_book_id)
        # Cross-workspace idempotency: before creating a new path, scan ALL workspaces
        # (default "" + all content workspaces) for an existing active path with matching atlas_subject_id.
        if not target_book_id:
            matched = await asyncio.to_thread(
                _find_existing_atlas_path_across_workspaces, resolved_subject_id
            )
            if matched is not None:
                existing_prog, existing_ws_id, existing_ws_name = matched
                if (
                    body.active_unfolded_tiers is None
                    and body.folded_kc_ids is None
                    and getattr(existing_prog, "placement_completed", False)
                ):
                    stub_session = SimpleNamespace(
                        posteriors=dict(
                            getattr(existing_prog, "placement_advisory_scores", None) or {}
                        ),
                        language=body.language,
                        zero_base_fast_start=True,
                    )
                    ctx_existing = (
                        workspace_context(existing_ws_id) if existing_ws_id else nullcontext()
                    )
                    with ctx_existing:
                        return _build_placement_summary(
                            existing_prog,
                            stub_session,
                            zero_base_fast_start=True,
                            content_workspace_id=existing_ws_id,
                            content_workspace_name=existing_ws_name,
                        )
                target_book_id = existing_prog.book_id

        eff_unfolded_tiers = (
            list(body.active_unfolded_tiers) if body.active_unfolded_tiers is not None else None
        )
        eff_folded_kc_ids = list(body.folded_kc_ids) if body.folded_kc_ids is not None else None
        if target_book_id and (eff_unfolded_tiers is None or eff_folded_kc_ids is None):
            existing_prog = await asyncio.to_thread(
                _load_existing_placement_progress, target_book_id
            )
            if existing_prog is not None:
                if eff_unfolded_tiers is None:
                    eff_unfolded_tiers = list(
                        getattr(existing_prog, "active_unfolded_tiers", None) or ("A", "B", "C")
                    )
                if eff_folded_kc_ids is None:
                    eff_folded_kc_ids = list(getattr(existing_prog, "folded_kc_ids", None) or ())
        try:
            session, _ = await asyncio.to_thread(
                start_placement_session,
                resolved_subject_id,
                book_id=target_book_id,
                language=body.language,
                zero_base_fast_start=True,
                active_unfolded_tiers=eff_unfolded_tiers,
                folded_kc_ids=eff_folded_kc_ids,
            )
        except (KeyError, ValueError) as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except (ImportError, FileNotFoundError) as exc:
            raise HTTPException(status_code=503, detail=f"STEM Atlas unavailable: {exc}") from exc

    subject_id = str(getattr(session, "subject_id", "") or body.subject_id or "").strip()
    target_ws_id = ""
    target_ws_name = ""
    if not target_book_id and subject_id:
        matched = await asyncio.to_thread(_find_existing_atlas_path_across_workspaces, subject_id)
        if matched is not None:
            existing_prog, target_ws_id, target_ws_name = matched
            target_book_id = existing_prog.book_id
    elif target_book_id:
        found_ws = await asyncio.to_thread(_find_book_workspace, target_book_id)
        if found_ws is not None:
            target_ws_id, target_ws_name = found_ws

    legacy_subject_ws = os.environ.get("LUCERN_LEGACY_SUBJECT_WORKSPACES", "").strip() == "1"
    if (
        legacy_subject_ws
        and not target_book_id
        and LearningStore is _DEFAULT_LEARNING_STORE_CLS
        and subject_id
    ):
        subject_display = subject_id
        try:
            from deeptutor.learning.atlas import get_atlas_registry

            subj = get_atlas_registry().get_subject(subject_id)
            if subj is not None:
                subject_display = subj.name_zh or subj.name_en or subject_id
        except Exception:
            pass
        try:
            from deeptutor.services.workspace.service import get_content_workspace_service

            ws_row = await asyncio.to_thread(
                get_content_workspace_service().ensure_subject_workspace,
                subject_id,
                subject_display,
            )
            target_ws_id = str(ws_row["workspace_id"])
            target_ws_name = str(ws_row["display_name"])
        except Exception:
            target_ws_id, target_ws_name = _current_workspace_identity()
    elif not target_ws_id:
        target_ws_id, target_ws_name = _current_workspace_identity()

    ctx_mgr = workspace_context(target_ws_id) if target_ws_id else nullcontext()
    with ctx_mgr:
        cognition_db_path = Path(get_sqlite_session_store().db_path)
        learning_store = LearningStore()
        if not target_book_id and subject_id:
            for existing_prog, *_ in await asyncio.to_thread(
                learning_store.list_topic_snapshots, status="active"
            ):
                if str(existing_prog.atlas_subject_id or "").strip() == subject_id:
                    target_book_id = existing_prog.book_id
                    if not raw_sid:
                        if body.active_unfolded_tiers is None:
                            tiers = {
                                str(t).strip().upper()
                                for t in (
                                    getattr(existing_prog, "active_unfolded_tiers", None)
                                    or ("A", "B", "C")
                                )
                                if str(t).strip()
                            }
                            if tiers:
                                session.active_unfolded_tiers = tiers
                        if body.folded_kc_ids is None:
                            session.folded_kc_ids = {
                                str(k).strip()
                                for k in (getattr(existing_prog, "folded_kc_ids", None) or ())
                                if str(k).strip()
                            }
                    break

        async def _do_commit() -> LearningProgress:
            return await asyncio.to_thread(
                commit_placement_session,
                session,
                book_id=target_book_id or None,
                zero_base_fast_start=body.zero_base_fast_start,
                learning_store=learning_store,
                cognition_db_path=cognition_db_path,
            )

        try:
            if target_book_id:
                async with _exclusive_path_mutation(target_book_id):
                    progress = await _do_commit()
            else:
                progress = await _do_commit()
        except (KeyError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except (ImportError, FileNotFoundError) as exc:
            raise HTTPException(status_code=503, detail=f"STEM Atlas unavailable: {exc}") from exc

    effective_zero_base = bool(
        body.zero_base_fast_start
        if body.zero_base_fast_start is not None
        else session.zero_base_fast_start
    )
    return _build_placement_summary(
        progress,
        session,
        zero_base_fast_start=effective_zero_base,
        content_workspace_id=target_ws_id,
        content_workspace_name=target_ws_name,
    )


@router.post("/progress/{book_id}/detour/pop")
async def pop_progress_detour(book_id: str, body: DetourPopRequest) -> dict[str, object]:
    """Pop the top detour frame (or clear all detour frames) and return to parent objective."""
    _validate_book_id(book_id)
    async with _exclusive_path_mutation(book_id):
        try:
            progress, popped_frames = await asyncio.to_thread(
                LearningService(LearningStore()).pop_detour,
                book_id,
                scope=body.scope,
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Mastery topic not found") from exc

    next_step = learning_policy.next_objective(progress)
    return {
        "status": "ok",
        "book_id": progress.book_id,
        "popped_count": len(popped_frames),
        "remaining_depth": len(progress.detour_stack),
        "deferred_atlas_ids": sorted(progress.detour_deferred_atlas_ids.keys()),
        "path_revision": progress.version,
        "next": next_step.to_dict(),
        "next_kp_id": next_step.knowledge_point_id,
        "next_kp_name": next_step.knowledge_point_name,
    }


# ── Phase 1: Step-Scaffold Runtime, Weekly Pacing & v2 Subject Outline ───────

_STEP_SCAFFOLD_SESSION_INDEX_LOCK = threading.Lock()
_STEP_SCAFFOLD_SESSION_INDEX: dict[tuple[str, str], str] = {}


def _get_step_scaffold_runtime():
    from deeptutor.services.practice.step_scaffold_runtime import StepScaffoldRuntime
    from deeptutor.services.session import get_sqlite_session_store

    return StepScaffoldRuntime(
        learning_store=LearningStore(),
        cognition_db_path=Path(get_sqlite_session_store().db_path),
    )


def _index_step_scaffold_session(store: LearningStore, session_id: str, path_id: str) -> None:
    root_key = str(getattr(store, "_root", ""))
    with _STEP_SCAFFOLD_SESSION_INDEX_LOCK:
        _STEP_SCAFFOLD_SESSION_INDEX[(root_key, session_id)] = path_id


def _resolve_step_scaffold_path_id(session_id: str, store: LearningStore) -> str:
    clean_sid = str(session_id or "").strip()
    if not clean_sid:
        raise KeyError("Empty step scaffold session_id")
    root_key = str(getattr(store, "_root", ""))
    with _STEP_SCAFFOLD_SESSION_INDEX_LOCK:
        cached = _STEP_SCAFFOLD_SESSION_INDEX.get((root_key, clean_sid))
    if cached:
        prog = store.load(cached)
        if prog is not None and clean_sid in prog.step_scaffold_sessions:
            return cached

    for prog, *_ in store.list_topic_snapshots(status="active"):
        if clean_sid in prog.step_scaffold_sessions:
            _index_step_scaffold_session(store, clean_sid, prog.book_id)
            return prog.book_id

    for pid in store.list_all():
        prog = store.load(pid)
        if prog is not None and clean_sid in prog.step_scaffold_sessions:
            _index_step_scaffold_session(store, clean_sid, prog.book_id)
            return prog.book_id

    raise KeyError(f"Unknown step scaffold session: {clean_sid!r}")


@router.post(
    "/topics/{path_id}/step-scaffold/start",
    response_model=mastery_responses.StepScaffoldSessionResponse,
)
async def start_step_scaffold_endpoint(
    path_id: str,
    body: mastery_responses.StepScaffoldStartRequest,
) -> dict[str, object]:
    """Start an OATutor L0/L1/L2 step-scaffold session for an Atlas KC."""
    from deeptutor.services.practice.step_scaffold_runtime import start_step_scaffold_session

    _validate_book_id(path_id)
    store = LearningStore()
    if await asyncio.to_thread(store.load, path_id) is None:
        raise HTTPException(status_code=404, detail="Mastery topic not found")

    async with _exclusive_path_mutation(path_id):
        try:
            result = await asyncio.to_thread(
                start_step_scaffold_session,
                path_id=path_id,
                atlas_kc_id=body.atlas_kc_id,
                mode=body.mode,
                seed=body.seed,
                language=body.language,
                runtime=_get_step_scaffold_runtime(),
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    sid = str(result.get("session_id") or "")
    if sid:
        _index_step_scaffold_session(store, sid, path_id)
    return result


@router.get(
    "/step-scaffold/{session_id}",
    response_model=mastery_responses.StepScaffoldSessionResponse,
)
async def get_step_scaffold_endpoint(session_id: str) -> dict[str, object]:
    """Load the server-safe view of a persisted step-scaffold session."""
    from deeptutor.services.practice.step_scaffold_runtime import get_step_scaffold_session

    store = LearningStore()
    try:
        path_id = await asyncio.to_thread(_resolve_step_scaffold_path_id, session_id, store)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    _validate_book_id(path_id)
    try:
        return await asyncio.to_thread(
            get_step_scaffold_session,
            session_id,
            path_id=path_id,
            runtime=_get_step_scaffold_runtime(),
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post(
    "/step-scaffold/{session_id}/submit",
    response_model=sd_responses.StepSubmitWithInterventionResponse,
)
async def submit_step_scaffold_endpoint(
    session_id: str,
    body: mastery_responses.StepSubmitRequest,
) -> dict[str, object]:
    """Grade one step submission deterministically and log cognitive/CBM evidence."""
    from deeptutor.services.practice.step_scaffold_runtime import submit_step_scaffold_answer

    if body.session_id and body.session_id != session_id:
        raise HTTPException(status_code=422, detail="session_id does not match URL")
    store = LearningStore()
    try:
        path_id = await asyncio.to_thread(_resolve_step_scaffold_path_id, session_id, store)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    _validate_book_id(path_id)

    async with _exclusive_path_mutation(path_id):
        try:
            return await asyncio.to_thread(
                submit_step_scaffold_answer,
                session_id=session_id,
                step_id=body.step_id,
                answer=body.answer,
                confidence=body.confidence,
                sub_scaffold_answer=body.sub_scaffold_answer,
                language=body.language,
                path_id=path_id,
                runtime=_get_step_scaffold_runtime(),
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post(
    "/step-scaffold/{session_id}/hint",
    response_model=mastery_responses.StepHintResponse,
)
async def request_step_scaffold_hint_endpoint(
    session_id: str,
    body: mastery_responses.StepHintRequest,
) -> dict[str, object]:
    """Request progressive Hint 1/2/3 on a step (forbidden with HTTP 403 in L2 mode)."""
    from deeptutor.services.practice.step_scaffold_runtime import (
        HintForbiddenInIndependentModeError,
        request_step_scaffold_hint,
    )

    if body.session_id and body.session_id != session_id:
        raise HTTPException(status_code=422, detail="session_id does not match URL")
    store = LearningStore()
    try:
        path_id = await asyncio.to_thread(_resolve_step_scaffold_path_id, session_id, store)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    _validate_book_id(path_id)

    async with _exclusive_path_mutation(path_id):
        try:
            return await asyncio.to_thread(
                request_step_scaffold_hint,
                session_id=session_id,
                step_id=body.step_id,
                level=body.level,
                sub_answer=body.sub_answer,
                language=body.language,
                path_id=path_id,
                runtime=_get_step_scaffold_runtime(),
            )
        except HintForbiddenInIndependentModeError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post(
    "/step-scaffold/{session_id}/reveal-worked-example",
    response_model=mastery_responses.RevealWorkedExampleResponse,
    operation_id="reveal_step_scaffold_worked_example",
)
async def reveal_step_scaffold_worked_example_endpoint(
    session_id: str,
    body: mastery_responses.RevealWorkedExampleRequest | None = None,
) -> dict[str, object]:
    """Reveal a zero-shame worked example for an active step-scaffold session."""
    from deeptutor.services.practice.step_scaffold_runtime import (
        StrictLockActiveError,
        reveal_step_scaffold_worked_example,
    )

    req = body or mastery_responses.RevealWorkedExampleRequest()
    store = LearningStore()
    try:
        path_id = await asyncio.to_thread(_resolve_step_scaffold_path_id, session_id, store)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    _validate_book_id(path_id)

    async with _exclusive_path_mutation(path_id):
        try:
            return await asyncio.to_thread(
                reveal_step_scaffold_worked_example,
                session_id,
                reason=req.reason,
                language=req.language,
                path_id=path_id,
                runtime=_get_step_scaffold_runtime(),
            )
        except StrictLockActiveError as exc:
            detail = mastery_responses.StrictLockForbiddenDetail(
                error_code=exc.error_code,
                message_zh=exc.message_zh,
                requires_pin=exc.requires_pin,
            ).model_dump()
            raise HTTPException(status_code=403, detail=detail) from exc
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post(
    "/topics/{path_id}/learner-intake",
    response_model=mastery_responses.LearnerIntakeResponse,
    operation_id="submit_mastery_learner_intake",
)
async def submit_learner_intake_endpoint(
    path_id: str,
    body: mastery_responses.LearnerIntakeRequest,
) -> dict[str, object]:
    """Record 10s learner self-report intake without touching FSRS or verified mastery."""
    from deeptutor.services.practice.step_scaffold_runtime import (
        submit_learner_intake_for_path,
    )

    _validate_book_id(path_id)
    store = LearningStore()
    if await asyncio.to_thread(store.load, path_id) is None:
        raise HTTPException(status_code=404, detail="Mastery topic not found")

    async with _exclusive_path_mutation(path_id):
        try:
            return await asyncio.to_thread(
                submit_learner_intake_for_path,
                path_id=path_id,
                claimed_known_kc_ids=body.claimed_known_kc_ids,
                study_pace_mode=body.study_pace_mode,
                target_exam_date=body.target_exam_date,
                weekly_minutes_budget=body.weekly_minutes_budget,
                skipped=body.skipped,
                runtime=_get_step_scaffold_runtime(),
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get(
    "/topics/{path_id}/weekly-plan",
    response_model=mastery_responses.WeeklyPacingPlanResponse,
)
async def get_weekly_pacing_plan_endpoint(path_id: str) -> dict[str, object]:
    """Compute the 3-tier weekly pacing plan and anti-burnout schedule for a topic path."""
    from deeptutor.learning.pacing import get_weekly_pacing_plan_for_path
    from deeptutor.services.session import get_sqlite_session_store

    _validate_book_id(path_id)
    try:
        return await asyncio.to_thread(
            get_weekly_pacing_plan_for_path,
            path_id,
            learning_store=LearningStore(),
            practice_db_path=Path(get_sqlite_session_store().db_path),
        )
    except (FileNotFoundError, KeyError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.put(
    "/topics/{path_id}/pacing-preferences",
    response_model=mastery_responses.WeeklyPacingPlanResponse,
)
async def update_pacing_preferences_endpoint(
    path_id: str,
    body: mastery_responses.PacingPreferencesUpdateRequest,
) -> dict[str, object]:
    """Update pacing goals/budget/tiers on a topic path and return the recomputed weekly plan."""
    from deeptutor.learning.pacing import update_pacing_preferences_for_path
    from deeptutor.services.session import get_sqlite_session_store

    _validate_book_id(path_id)
    async with _exclusive_path_mutation(path_id):
        try:
            return await asyncio.to_thread(
                update_pacing_preferences_for_path,
                path_id,
                body,
                learning_store=LearningStore(),
                practice_db_path=Path(get_sqlite_session_store().db_path),
            )
        except (FileNotFoundError, KeyError) as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc


def _progress_attempt_kc_sets(
    progress: LearningProgress | None,
) -> tuple[frozenset[str], frozenset[str]]:
    if progress is None:
        return frozenset(), frozenset()
    quiz_kp_ids = frozenset(
        a.knowledge_point_id
        for a in (getattr(progress, "quiz_attempts", None) or ())
        if getattr(a, "knowledge_point_id", None)
    )
    scaffold_kc_ids = frozenset(
        s.atlas_kc_id
        for s in (getattr(progress, "step_scaffold_sessions", None) or {}).values()
        if getattr(s, "atlas_kc_id", None) and bool(getattr(s, "attempts", None))
    )
    return quiz_kp_ids, scaffold_kc_ids


def _progress_matches_subject(
    progress: LearningProgress,
    subject_id: str,
    kc_by_id: dict[str, object],
) -> bool:
    """Return True iff `progress` belongs to `subject_id` (preventing custom PDF paths from leaking live_kc)."""
    prog_subject = str(getattr(progress, "atlas_subject_id", "") or "").strip()
    if prog_subject:
        return prog_subject == subject_id
    return any(
        (kp.atlas_kc_id or kp.id) in kc_by_id
        for mod in (progress.modules or ())
        for kp in (mod.knowledge_points or ())
    )


def _resolve_outline_mastery_tier(
    kc_id: str,
    progress: LearningProgress | None,
    live_kc: dict,
    *,
    quiz_kp_ids: set[str] | frozenset[str] | None = None,
    scaffold_kc_ids: set[str] | frozenset[str] | None = None,
) -> str:
    if progress is None:
        return "unseen"
    if kc_id in getattr(progress, "delayed_recall_verified_kps", ()):
        return "verified_mastered"
    st = live_kc.get(kc_id) or live_kc.get(kc_id.casefold()) or {}
    ep_tier = str(st.get("epistemic_tier") or "")
    if ep_tier in {"mastered_fresh", "mastered_decaying"}:
        return "verified_mastered"
    if ep_tier == "provisional_mastered" or (
        int(st.get("verified_attempts") or 0) >= 2 and float(st.get("p_mastery") or 0.0) >= 0.85
    ):
        return "provisional_mastered"
    if kc_id in (getattr(progress, "placement_test_outs", None) or {}):
        return "placement_provisional"
    if float((getattr(progress, "mastery_levels", None) or {}).get(kc_id, 0.0)) >= 0.85:
        return "provisional_mastered"
    has_quiz = (
        kc_id in quiz_kp_ids
        if quiz_kp_ids is not None
        else any(a.knowledge_point_id == kc_id for a in getattr(progress, "quiz_attempts", ()))
    )
    has_scaffold = (
        kc_id in scaffold_kc_ids
        if scaffold_kc_ids is not None
        else any(
            s.atlas_kc_id == kc_id and bool(s.attempts)
            for s in (getattr(progress, "step_scaffold_sessions", None) or {}).values()
        )
    )
    if int(st.get("total_attempts") or 0) > 0 or has_quiz or has_scaffold:
        return "practiced_assisted"
    return "unseen"


@router.get(
    "/stem-atlas/subjects/{subject_id}/outline",
    response_model=mastery_responses.AtlasSubjectOutlineResponse,
)
async def get_stem_subject_outline_endpoint(
    subject_id: str,
    path_id: str = Query(default="", max_length=128),
    edition_id: str = Query(default="", max_length=64),
    include_units: bool = Query(default=True),
) -> dict[str, object]:
    """Return the full unit/topic/Sub-KC outline for a STEM Atlas subject (with optional path & textbook edition overlay)."""
    from deeptutor.learning.atlas.edition_views import list_editions
    from deeptutor.learning.atlas.loader import get_atlas_registry
    from deeptutor.learning.lesson_phase import discipline_from_subject

    clean_sid = _validate_edition_subject_slug(subject_id)
    clean_pid = (path_id or "").strip()
    if clean_pid:
        _validate_book_id(clean_pid)
    clean_eid = _validate_edition_query_token(edition_id) if (edition_id or "").strip() else ""

    def _build_outline() -> dict[str, object]:
        reg = get_atlas_registry()
        subj = reg.get_subject_or_none(clean_sid)
        if subj is None:
            raise KeyError(f"Unknown atlas subject_id: {clean_sid!r}")
        v2_plan = reg.get_v2_plan(clean_sid)
        kcs = reg.iter_subject_kcs(clean_sid)
        kc_by_id = {kc.atlas_kc_id: kc for kc in kcs}

        progress: LearningProgress | None = None
        live_kc: dict = {}
        ref_now = time.time()
        if clean_pid:
            loaded = LearningStore().load(clean_pid)
            if loaded is not None and _progress_matches_subject(loaded, subj.subject_id, kc_by_id):
                progress = loaded
                live_kc = _load_live_kc_states(ref_now)

        quiz_kp_ids, scaffold_kc_ids = _progress_attempt_kc_sets(progress)

        def _sub_kc_payload(kc) -> dict[str, object]:
            return {
                "sub_kc_id": kc.atlas_kc_id,
                "name_zh": kc.name_zh,
                "kp_type": kc.kp_type,
                "tier": kc.tier,
                "est_minutes": max(1, int(kc.est_minutes or 6)),
                "difficulty_tier": max(1, min(5, int(kc.difficulty_tier or 3))),
                "is_placement_anchor": bool(kc.is_placement_anchor or kc.placement_anchor),
                "template_quality": normalize_template_quality(kc.template_quality),
                "prerequisite_ids": list(kc.prerequisite_ids or ()),
                "soft_reference_ids": list(kc.soft_reference_ids or ()),
                "mastery_tier": _resolve_outline_mastery_tier(
                    kc.atlas_kc_id,
                    progress,
                    live_kc,
                    quiz_kp_ids=quiz_kp_ids,
                    scaffold_kc_ids=scaffold_kc_ids,
                ),
            }

        units_out: list[dict[str, object]] = []
        if include_units:
            if v2_plan is not None:
                for unit in v2_plan.units:
                    topics_out: list[dict[str, object]] = []
                    for topic in unit.topics:
                        sub_kcs = [
                            _sub_kc_payload(kc_by_id[kid])
                            for kid in topic.sub_kc_ids
                            if kid in kc_by_id
                        ]
                        topics_out.append(
                            {
                                "topic_id": topic.topic_id,
                                "unit_id": topic.unit_id or unit.unit_id,
                                "title_zh": topic.title_zh,
                                "textbook_section": topic.textbook_section,
                                "est_minutes": int(
                                    topic.est_minutes or sum(s["est_minutes"] for s in sub_kcs)
                                ),
                                "tier": topic.tier,
                                "sub_kcs": sub_kcs,
                            }
                        )
                    units_out.append(
                        {
                            "unit_id": unit.unit_id,
                            "module_id": unit.module_id or unit.unit_id,
                            "semester_id": unit.semester_id,
                            "semester_order": int(unit.semester_order or 1),
                            "order": int(unit.order or 1),
                            "name_zh": unit.name_zh,
                            "core_literacy_goals_zh": list(unit.core_literacy_goals_zh or ()),
                            "recommended_hours": float(unit.recommended_hours or 0.0),
                            "mandatory_experiments": list(unit.mandatory_experiments or ()),
                            "prereq_units": list(unit.prereq_units or ()),
                            "successor_units": list(unit.successor_units or ()),
                            "topics": topics_out,
                        }
                    )
            else:
                kcs_by_mod: dict[str, list] = {}
                for kc in kcs:
                    kcs_by_mod.setdefault(kc.module_id, []).append(kc)
                for mod in sorted(subj.modules, key=lambda m: int(m.order)):
                    mod_kcs = [
                        kc_by_id[kid] for kid in mod.kc_ids if kid in kc_by_id
                    ] or kcs_by_mod.get(mod.module_id, [])
                    sub_kcs = [_sub_kc_payload(kc) for kc in mod_kcs]
                    est_mins = sum(int(s["est_minutes"]) for s in sub_kcs)
                    units_out.append(
                        {
                            "unit_id": mod.module_id,
                            "module_id": mod.module_id,
                            "semester_id": "",
                            "semester_order": 1,
                            "order": int(mod.order or 1),
                            "name_zh": mod.name_zh,
                            "core_literacy_goals_zh": [mod.objective_zh]
                            if mod.objective_zh
                            else [],
                            "recommended_hours": round(est_mins / 60.0, 2),
                            "mandatory_experiments": [],
                            "prereq_units": [],
                            "successor_units": [],
                            "topics": [
                                {
                                    "topic_id": f"{mod.module_id}.t01",
                                    "unit_id": mod.module_id,
                                    "title_zh": mod.name_zh,
                                    "textbook_section": "",
                                    "est_minutes": est_mins,
                                    "tier": "A",
                                    "sub_kcs": sub_kcs,
                                }
                            ],
                        }
                    )

        editions: list[dict[str, object]] = []
        default_edition_id = ""
        if _SAFE_EDITION_SUBJECT_RE.fullmatch(subj.subject_id):
            editions = list_editions(subj.subject_id)
            if editions:
                default_edition_id = next(
                    (str(e["edition_id"]) for e in editions if e.get("is_default")),
                    str(editions[0]["edition_id"]),
                )

        active_edition: dict[str, object] | None = None
        if clean_eid and (editions or clean_eid.lower() != "default"):
            active_edition = _project_edition_outline_sync(
                subj.subject_id,
                clean_eid,
                kc_by_id=kc_by_id,
                progress=progress,
                live_kc=live_kc,
                ref_now=ref_now,
                quiz_kp_ids=quiz_kp_ids,
                scaffold_kc_ids=scaffold_kc_ids,
            )

        if include_units:
            total_units = len(units_out)
            total_topics = sum(len(u["topics"]) for u in units_out)
            total_sub_kcs = sum(len(t["sub_kcs"]) for u in units_out for t in u["topics"])
            total_hours = round(sum(float(u["recommended_hours"]) for u in units_out), 2)
        elif v2_plan is not None:
            total_units = len(v2_plan.units)
            total_topics = sum(len(u.topics) for u in v2_plan.units)
            total_sub_kcs = sum(
                sum(1 for kid in t.sub_kc_ids if kid in kc_by_id)
                for u in v2_plan.units
                for t in u.topics
            )
            total_hours = round(sum(float(u.recommended_hours or 0.0) for u in v2_plan.units), 2)
        else:
            total_units = len(subj.modules)
            total_topics = len(subj.modules)
            total_sub_kcs = len(kc_by_id)
            total_hours = round(sum(max(1, int(kc.est_minutes or 6)) for kc in kcs) / 60.0, 2)
        return {
            "subject_id": subj.subject_id,
            "name_zh": subj.name_zh,
            "name_en": subj.name_en,
            "grade_band": subj.grade_band,
            "discipline_family": (
                v2_plan.discipline_family
                if v2_plan is not None
                else discipline_from_subject(subj.subject_id)
            ),
            "schema_version": (v2_plan.schema_version if v2_plan is not None else "stem_atlas_v2"),
            "curriculum_spine_zh": (v2_plan.curriculum_spine_zh if v2_plan is not None else ""),
            "total_units": total_units,
            "total_topics": total_topics,
            "total_sub_kcs": total_sub_kcs,
            "total_hours": total_hours,
            "units": units_out,
            "default_edition_id": default_edition_id,
            "editions": editions,
            "active_edition": active_edition,
        }

    try:
        return await asyncio.to_thread(_build_outline)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


_SAFE_EDITION_SUBJECT_RE = re.compile(r"^[a-z0-9_]{1,64}$")


def _validate_edition_subject_slug(subject_id: str) -> str:
    clean_sid = (subject_id or "").strip()
    if not clean_sid or not _SAFE_EDITION_SUBJECT_RE.fullmatch(clean_sid):
        raise HTTPException(status_code=400, detail=f"Invalid subject_id: {subject_id!r}")
    return clean_sid


def _validate_edition_query_token(edition_id: str) -> str:
    clean_eid = (edition_id or "").strip()
    if (
        not clean_eid
        or len(clean_eid) > 64
        or ".." in clean_eid
        or "/" in clean_eid
        or "\\" in clean_eid
        or ":" in clean_eid
        or any(ord(ch) < 32 or ord(ch) == 127 or not ch.isprintable() for ch in clean_eid)
    ):
        raise HTTPException(status_code=400, detail=f"Invalid edition_id: {edition_id!r}")
    return clean_eid


def _project_edition_outline_sync(
    subject_id: str,
    edition_token: str,
    *,
    kc_by_id: dict[str, object],
    progress: LearningProgress | None,
    live_kc: dict,
    ref_now: float,
    quiz_kp_ids: set[str] | frozenset[str] | None = None,
    scaffold_kc_ids: set[str] | frozenset[str] | None = None,
) -> dict[str, object]:
    from deeptutor.learning.atlas.edition_views import (
        project_curriculum_outline,
        resolve_edition_id,
    )

    resolved_eid = (
        resolve_edition_id(subject_id, None)
        if edition_token.lower() == "default"
        else resolve_edition_id(subject_id, edition_token, strict=True)
    )

    if quiz_kp_ids is None or scaffold_kc_ids is None:
        quiz_kp_ids, scaffold_kc_ids = _progress_attempt_kc_sets(progress)

    completed_ids: set[str] = set()
    state_by_kc: dict[
        str, tuple[mastery_responses.RawMasteryState, mastery_responses.UiMasteryBucket, str]
    ] = {}
    state_summary = {"verified": 0, "learning": 0, "review_due": 0, "unseen": 0}
    for kid in kc_by_id:
        raw_s, ui_s, _ = _resolve_knowledge_map_raw_state(
            kid,
            progress,
            live_kc,
            now=ref_now,
            quiz_kp_ids=quiz_kp_ids,
            scaffold_kc_ids=scaffold_kc_ids,
        )
        m_tier = _resolve_outline_mastery_tier(
            kid,
            progress,
            live_kc,
            quiz_kp_ids=quiz_kp_ids,
            scaffold_kc_ids=scaffold_kc_ids,
        )
        state_by_kc[kid] = (raw_s, ui_s, m_tier)
        if raw_s == "verified":
            completed_ids.add(kid)

    projected = project_curriculum_outline(
        subject_id,
        resolved_eid,
        completed_sub_kc_ids=completed_ids,
    )

    first_decaying: str | None = None
    first_practicing: str | None = None
    first_unseen: str | None = None
    first_familiar: str | None = None

    for vol in projected.get("volumes") or []:
        for ch in vol.get("chapters") or []:
            for sec in ch.get("sections") or []:
                enriched: list[dict[str, object]] = []
                for kid in sec.get("sub_kc_ids") or []:
                    kc = kc_by_id.get(kid)
                    raw_s, ui_s, m_tier = state_by_kc.get(kid, ("unseen", "unseen", "unseen"))
                    state_summary[ui_s] += 1
                    if raw_s == "decaying" and first_decaying is None:
                        first_decaying = kid
                    elif raw_s == "practicing" and first_practicing is None:
                        first_practicing = kid
                    elif raw_s == "unseen" and first_unseen is None:
                        first_unseen = kid
                    elif raw_s == "familiar" and first_familiar is None:
                        first_familiar = kid
                    enriched.append(
                        {
                            "sub_kc_id": kid,
                            "name_zh": getattr(kc, "name_zh", kid) if kc is not None else kid,
                            "kp_type": (
                                getattr(kc, "kp_type", KnowledgeType.CONCEPT)
                                if kc is not None
                                else KnowledgeType.CONCEPT
                            ),
                            "tier": getattr(kc, "tier", "A") if kc is not None else "A",
                            "est_minutes": (
                                max(1, int(getattr(kc, "est_minutes", 6) or 6))
                                if kc is not None
                                else 6
                            ),
                            "mastery_tier": m_tier,
                            "raw_state": raw_s,
                            "ui_state": ui_s,
                        }
                    )
                sec["sub_kcs"] = enriched

    if progress is not None:
        projected["next_sub_kc_id"] = (
            first_decaying or first_practicing or first_unseen or first_familiar
        )
    projected["state_summary"] = state_summary
    return projected


@router.get(
    "/stem-atlas/editions",
    response_model=mastery_responses.AtlasAllEditionsResponse,
    operation_id="list_all_stem_editions",
)
async def list_all_stem_editions_endpoint() -> dict[str, object]:
    """List all clean-room multi-edition textbook views across all 10 STEM Atlas subjects."""
    from deeptutor.learning.atlas.edition_views import list_all_editions

    def _build() -> dict[str, object]:
        subjects = list_all_editions()
        total_editions = sum(len(items) for items in subjects.values())
        return {
            "total_subjects": len(subjects),
            "total_editions": total_editions,
            "subjects": subjects,
        }

    return await asyncio.to_thread(_build)


@router.get(
    "/stem-atlas/subjects/{subject_id}/editions",
    response_model=mastery_responses.AtlasSubjectEditionsResponse,
    operation_id="list_stem_subject_editions",
)
async def list_stem_subject_editions_endpoint(subject_id: str) -> dict[str, object]:
    """List available textbook edition views for a single STEM Atlas subject."""
    from deeptutor.learning.atlas.edition_views import list_editions
    from deeptutor.learning.atlas.loader import get_atlas_registry

    clean_sid = _validate_edition_subject_slug(subject_id)

    def _build() -> dict[str, object]:
        reg = get_atlas_registry()
        editions = list_editions(clean_sid)
        if not editions and reg.get_subject_or_none(clean_sid) is None:
            raise KeyError(f"Unknown atlas subject_id: {clean_sid!r}")
        default_id = (
            next(
                (str(e["edition_id"]) for e in editions if e.get("is_default")),
                str(editions[0]["edition_id"]),
            )
            if editions
            else ""
        )
        return {
            "subject_id": clean_sid,
            "default_edition_id": default_id,
            "total_editions": len(editions),
            "editions": editions,
        }

    try:
        return await asyncio.to_thread(_build)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get(
    "/stem-atlas/subjects/{subject_id}/editions/{edition_id}/outline",
    response_model=mastery_responses.AtlasEditionOutlineResponse,
    operation_id="get_stem_edition_outline",
)
async def get_stem_edition_outline_endpoint(
    subject_id: str,
    edition_id: str,
    path_id: str = Query(default="", max_length=128),
) -> dict[str, object]:
    """Project a STEM subject's canonical KCs into a specific textbook edition's volumes, chapters, and sections."""
    from deeptutor.learning.atlas.loader import get_atlas_registry

    clean_sid = _validate_edition_subject_slug(subject_id)
    clean_eid = _validate_edition_query_token(edition_id)
    clean_pid = (path_id or "").strip()
    if clean_pid:
        _validate_book_id(clean_pid)

    def _build() -> dict[str, object]:
        reg = get_atlas_registry()
        subj = reg.get_subject_or_none(clean_sid)
        if subj is None:
            raise KeyError(f"Unknown atlas subject_id: {clean_sid!r}")
        kcs = reg.iter_subject_kcs(clean_sid)
        kc_by_id = {kc.atlas_kc_id: kc for kc in kcs}

        progress: LearningProgress | None = None
        live_kc: dict = {}
        ref_now = time.time()
        if clean_pid:
            loaded = LearningStore().load(clean_pid)
            if loaded is not None and _progress_matches_subject(loaded, clean_sid, kc_by_id):
                progress = loaded
                live_kc = _load_live_kc_states(ref_now)

        return _project_edition_outline_sync(
            clean_sid,
            clean_eid,
            kc_by_id=kc_by_id,
            progress=progress,
            live_kc=live_kc,
            ref_now=ref_now,
        )

    try:
        return await asyncio.to_thread(_build)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


_SAFE_OFFLINE_KC_ID_RE = re.compile(r"^[a-z0-9_.-]+$")


@router.get(
    "/offline-pack/{kc_id}",
    response_model=mastery_responses.OfflineKcPackResponse,
    operation_id="get_mastery_offline_kc_pack",
    openapi_extra={"x-contract-surface": "browser"},
)
def get_offline_kc_pack(kc_id: str) -> dict[str, object]:
    """Return pre-baked 0-LLM, 0-DB Feynman card and offline step/misconception branches."""
    from deeptutor.learning.atlas import offline_tutor_store

    clean_kc = str(kc_id or "").strip()
    if not clean_kc or ".." in clean_kc or not _SAFE_OFFLINE_KC_ID_RE.fullmatch(clean_kc):
        raise HTTPException(status_code=400, detail="Invalid kc_id")

    feynman = offline_tutor_store.get_feynman_card(clean_kc)
    tree = offline_tutor_store.get_tutor_tree(clean_kc)
    if feynman is None and tree is None:
        raise HTTPException(status_code=404, detail=f"Offline pack not found for {clean_kc}")

    subject_id = str(
        (feynman or {}).get("subject_id")
        or (tree or {}).get("subject_id")
        or (clean_kc.split(".", 1)[0] if "." in clean_kc else "")
    )

    feynman_view: dict[str, object] | None = None
    if isinstance(feynman, dict):
        pitfalls = [
            {"code": str(item.get("code") or ""), "tip_zh": str(item.get("tip_zh") or "")}
            for item in (feynman.get("top3_pitfalls_zh") or ())
            if isinstance(item, dict)
        ]
        feynman_view = {
            "sub_kc_id": str(feynman.get("sub_kc_id") or clean_kc),
            "subject_id": str(feynman.get("subject_id") or subject_id),
            "unit_id": str(feynman.get("unit_id") or ""),
            "topic_id": str(feynman.get("topic_id") or ""),
            "tier": str(feynman.get("tier") or "A"),
            "name_zh": str(feynman.get("name_zh") or ""),
            "intuition_30s_zh": str(feynman.get("intuition_30s_zh") or ""),
            "why_invent_zh": str(feynman.get("why_invent_zh") or ""),
            "boundary_counterexample_zh": str(feynman.get("boundary_counterexample_zh") or ""),
            "top3_pitfalls_zh": pitfalls,
        }

    step_branches: dict[str, dict[str, str]] = {}
    misconception_branches: dict[str, dict[str, str]] = {}
    if isinstance(tree, dict):
        for br in tree.get("step_branches") or ():
            if not isinstance(br, dict):
                continue
            sid = str(br.get("step_id") or "").strip()
            if sid:
                step_branches[sid] = {
                    "step_id": sid,
                    "why_this_step_zh": str(br.get("why_this_step_zh") or ""),
                    "everyday_analogy_zh": str(br.get("everyday_analogy_zh") or ""),
                }
        for mb in tree.get("misconception_socratic_branches") or ():
            if not isinstance(mb, dict):
                continue
            code = str(mb.get("code") or "").strip()
            if code:
                misconception_branches[code] = {
                    "code": code,
                    "socratic_zh": str(mb.get("socratic_zh") or ""),
                }

    return {
        "kc_id": clean_kc,
        "subject_id": subject_id,
        "feynman_card": feynman_view,
        "step_branches": step_branches,
        "misconception_branches": misconception_branches,
        "has_prebaked_tree": tree is not None,
    }


_SAFE_KP_PARAM_RE = re.compile(r"^[A-Za-z0-9_.:-]+$")


@router.get(
    "/topics/{path_id}/whiteboard-frames/{kp_id}",
    response_model=mastery_responses.WhiteboardLessonDeckResponse,
    operation_id="get_whiteboard_lesson_deck",
    openapi_extra={"x-contract-surface": "browser"},
)
async def get_whiteboard_frames_endpoint(
    path_id: str,
    kp_id: str,
    ai_live: bool = Query(default=False),
    language: str = Query(default="zh"),
):
    """Compile and return the unified 3-source WhiteboardLessonDeck for ``kp_id``."""
    from deeptutor.learning.whiteboard_compiler import (
        compile_ai_whiteboard_deck,
        compile_whiteboard_deck,
        restore_whiteboard_progress,
    )
    from deeptutor.services.practice.quick_check_grader import remember_whiteboard_deck

    _validate_book_id(path_id)
    clean_kp = str(kp_id or "").strip()
    if not clean_kp or ".." in clean_kp or not _SAFE_KP_PARAM_RE.fullmatch(clean_kp):
        raise HTTPException(status_code=400, detail="Invalid kp_id")

    store = LearningStore()
    progress = await asyncio.to_thread(store.load, path_id)
    if progress is None:
        raise HTTPException(status_code=404, detail="Mastery topic not found")

    if ai_live:
        deck = await compile_ai_whiteboard_deck(
            clean_kp,
            path_id=path_id,
            progress=progress,
            language=language,
        )
    else:
        deck = await asyncio.to_thread(
            compile_whiteboard_deck,
            clean_kp,
            path_id=path_id,
            progress=progress,
        )
    if deck.path_id != path_id or deck.kp_id != clean_kp:
        raise HTTPException(status_code=409, detail="Reload the whiteboard lesson.")
    latest = await asyncio.to_thread(store.load, path_id)
    if latest is None:
        raise HTTPException(status_code=404, detail="Mastery topic not found")
    remember_whiteboard_deck(store, deck)
    return restore_whiteboard_progress(deck, latest)


@router.post(
    "/topics/{path_id}/quick-check/grade",
    response_model=mastery_responses.QuickCheckGradeResponse,
    operation_id="grade_whiteboard_quick_check",
    openapi_extra={"x-contract-surface": "browser"},
)
async def grade_whiteboard_quick_check_endpoint(
    path_id: str,
    body: mastery_responses.QuickCheckGradeRequest,
):
    """Grade an inline whiteboard Quick Check with zero FSRS or verified_mastered mutation."""
    from deeptutor.services.practice.quick_check_grader import (
        WhiteboardReloadRequired,
        grade_quick_check,
    )

    _validate_book_id(path_id)
    store = LearningStore()
    if await asyncio.to_thread(store.load, path_id) is None:
        raise HTTPException(status_code=404, detail="Mastery topic not found")

    async with _exclusive_path_mutation(path_id):
        try:
            res = await grade_quick_check(
                path_id=path_id,
                deck_id=body.deck_id,
                kp_id=body.kp_id,
                check_id=body.check_id,
                frame_id=body.frame_id,
                learner_answer=body.learner_answer,
                guidance_policy=body.guidance_policy,
                language=body.language,
                learning_store=store,
            )
        except WhiteboardReloadRequired as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return res.model_dump()


def _resolve_knowledge_map_raw_state(
    kc_id: str,
    progress: LearningProgress | None,
    live_kc: dict,
    *,
    now: float,
    quiz_kp_ids: set[str] | frozenset[str] | None = None,
    scaffold_kc_ids: set[str] | frozenset[str] | None = None,
) -> tuple[
    mastery_responses.RawMasteryState,
    mastery_responses.UiMasteryBucket,
    float,
]:
    """Resolve 5-state raw mastery and 4-bucket UI state without collapsing decaying or familiar."""
    if progress is None:
        return ("unseen", "unseen", 0.0)

    fam_prog = float((progress.familiar_progress or {}).get(kc_id, 0.0) or 0.0)
    fam_prog = max(0.0, min(1.0, fam_prog))
    st = live_kc.get(kc_id) or live_kc.get(kc_id.casefold()) or {}
    ep_tier = str(st.get("epistemic_tier") or "")
    rep = (progress.repetition_states or {}).get(kc_id)
    decay_warn = int((progress.review_decay_warnings or {}).get(kc_id, 0) or 0)

    # 1. Decaying / review due takes precedence over verified
    is_due_rep = bool(rep is not None and rep.review_count >= 1 and rep.next_review_at <= now)
    if ep_tier == "mastered_decaying" or bool(st.get("decaying")) or decay_warn >= 1 or is_due_rep:
        return ("decaying", "review_due", fam_prog)

    # 2. Honest verified mastery
    if (
        kc_id in (progress.delayed_recall_verified_kps or ())
        or ep_tier == "mastered_fresh"
        or (
            int(st.get("verified_attempts") or 0) >= 2 and float(st.get("p_mastery") or 0.0) >= 0.85
        )
        or float((progress.mastery_levels or {}).get(kc_id, 0.0) or 0.0) >= 0.85
    ):
        return ("verified", "verified", fam_prog)

    # 3. Active practice / scaffolded attempts
    has_scaffold_attempt = (
        kc_id in scaffold_kc_ids
        if scaffold_kc_ids is not None
        else any(
            s.atlas_kc_id == kc_id and bool(s.attempts)
            for s in (progress.step_scaffold_sessions or {}).values()
        )
    )
    has_quiz_attempt = (
        kc_id in quiz_kp_ids
        if quiz_kp_ids is not None
        else any(a.knowledge_point_id == kc_id for a in (progress.quiz_attempts or ()))
    )
    if (
        int(st.get("total_attempts") or 0) > 0
        or ep_tier in {"learning", "provisional_mastered"}
        or has_quiz_attempt
        or has_scaffold_attempt
        or bool((progress.worked_example_viewed or {}).get(kc_id))
    ):
        return ("practicing", "learning", fam_prog)

    # 4. Familiar (whiteboard / self-report / quick-check only; never counted in verified)
    if (
        fam_prog > 0.0
        or kc_id in (progress.learner_mastery_overrides or {})
        or kc_id in (progress.placement_test_outs or {})
        or bool((progress.quick_check_passed_ids or {}).get(kc_id))
    ):
        return (
            "familiar",
            "learning",
            max(
                fam_prog, 0.25 if kc_id in (progress.learner_mastery_overrides or {}) else fam_prog
            ),
        )

    return ("unseen", "unseen", 0.0)


def _load_fire_refreshed_kps(*, now: float) -> set[str]:
    try:
        from deeptutor.services.session import get_sqlite_session_store
        from deeptutor.services.storage.sqlite_conn import open_sqlite

        db_path = Path(get_sqlite_session_store().db_path)
        if not db_path.is_file():
            return set()
        cutoff = now - 14.0 * 86400.0
        with open_sqlite(db_path, timeout=3.0) as conn:
            has_tbl = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='practice_implicit_credit_events'"
            ).fetchone()
            if not has_tbl:
                return set()
            cols = {
                row[1]
                for row in conn.execute(
                    "PRAGMA table_info(practice_implicit_credit_events)"
                ).fetchall()
            }
            if "revoked_at" in cols:
                rows = conn.execute(
                    "SELECT DISTINCT prereq_kp_id FROM practice_implicit_credit_events "
                    "WHERE revoked_at IS NULL AND credited_at >= ?",
                    (cutoff,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT DISTINCT prereq_kp_id FROM practice_implicit_credit_events WHERE credited_at >= ?",
                    (cutoff,),
                ).fetchall()
            return {str(r[0]).strip() for r in rows if r and r[0]}
    except Exception:
        return set()


def _compute_sugiyama_layers(
    unit_specs: list[tuple[str, int, list[str]]],
) -> dict[str, tuple[int, int]]:
    """Compute (layer, column_hint) per unit_id via topological longest-path layering."""
    from collections import deque

    unit_ids = [uid for uid, _, _ in unit_specs]
    uid_set = set(unit_ids)
    order_map = {uid: ord_v for uid, ord_v, _ in unit_specs}
    indeg: dict[str, int] = {uid: 0 for uid in unit_ids}
    succs: dict[str, list[str]] = {uid: [] for uid in unit_ids}
    for uid, _, prereqs in unit_specs:
        for p in prereqs:
            if p in uid_set and p != uid and uid not in succs[p]:
                succs[p].append(uid)
                indeg[uid] += 1

    q = deque(sorted([uid for uid, deg in indeg.items() if deg == 0], key=lambda u: order_map[u]))
    layer_by_uid: dict[str, int] = {uid: 0 for uid in q}
    visited: set[str] = set()
    while q:
        cur = q.popleft()
        if cur in visited:
            continue
        visited.add(cur)
        cur_lv = layer_by_uid.get(cur, 0)
        for nxt in succs.get(cur, ()):
            layer_by_uid[nxt] = max(layer_by_uid.get(nxt, 0), cur_lv + 1)
            indeg[nxt] -= 1
            if indeg[nxt] <= 0:
                q.append(nxt)

    # Fallback for any remaining cycle nodes
    for idx, (uid, _, _) in enumerate(sorted(unit_specs, key=lambda x: x[1])):
        if uid not in layer_by_uid:
            layer_by_uid[uid] = idx

    by_layer: dict[int, list[str]] = {}
    for uid in sorted(unit_ids, key=lambda u: order_map[u]):
        lv = layer_by_uid[uid]
        by_layer.setdefault(lv, []).append(uid)
    out: dict[str, tuple[int, int]] = {}
    for lv, uids in by_layer.items():
        for col_idx, uid in enumerate(uids):
            out[uid] = (lv, col_idx)
    return out


def build_knowledge_map_for_path(
    path_id: str,
    *,
    learning_store: LearningStore | None = None,
    now: float | None = None,
) -> dict[str, object]:
    """Build Blueprint §5.1 KnowledgeMapResponse for both STEM Atlas v2 and custom PDF paths."""
    from deeptutor.learning.atlas import offline_tutor_store
    from deeptutor.learning.atlas.loader import get_atlas_registry

    store = learning_store or LearningStore()
    progress = store.load(path_id)
    if progress is None:
        raise FileNotFoundError(f"Mastery topic not found: {path_id!r}")

    ref_now = float(now) if now is not None else time.time()
    reg = get_atlas_registry()
    live_kc = _load_live_kc_states(ref_now)
    fire_kps = _load_fire_refreshed_kps(now=ref_now)

    subj_id = str(progress.atlas_subject_id or "").strip()
    is_atlas_v2 = bool(
        subj_id
        and subj_id != "general"
        and (reg.get_v2_plan(subj_id) is not None or reg.get_subject_or_none(subj_id) is not None)
    )

    state_summary = {"verified": 0, "learning": 0, "review_due": 0, "unseen": 0}
    units_out: list[dict[str, object]] = []
    star_edges: list[dict[str, str]] = []
    all_bridges: list[dict[str, str]] = []
    seen_bridge_ids: set[str] = set()

    first_decaying: dict[str, str] | None = None
    first_active: dict[str, str] | None = None
    first_unseen: dict[str, str] | None = None
    verified_count = 0
    total_kcs = 0

    if is_atlas_v2:
        subj = reg.get_subject_or_none(subj_id)
        v2_plan = reg.get_v2_plan(subj_id)
        kcs = reg.iter_subject_kcs(subj_id)
        kc_by_id = {kc.atlas_kc_id: kc for kc in kcs}

        if v2_plan is not None:
            unit_specs = [
                (u.unit_id, int(u.order or idx), list(u.prereq_units or ()))
                for idx, u in enumerate(v2_plan.units, start=1)
            ]
            layers = _compute_sugiyama_layers(unit_specs)
            for idx, unit in enumerate(v2_plan.units, start=1):
                layer_idx, col_hint = layers.get(unit.unit_id, (idx - 1, 0))
                for pu in unit.prereq_units or ():
                    if pu in layers:
                        star_edges.append(
                            {
                                "from_unit_id": pu,
                                "to_unit_id": unit.unit_id,
                                "edge_kind": "hard_prereq",
                            }
                        )
                unit_seg = {"verified": 0, "learning": 0, "review_due": 0, "unseen": 0}
                topics_out: list[dict[str, object]] = []
                unit_topic_ids = {t.topic_id for t in unit.topics}
                prev_topic_id: str | None = None
                for topic in unit.topics:
                    sub_kcs_out: list[dict[str, object]] = []
                    topic_all_verified = bool(topic.sub_kc_ids)
                    topic_has_focus = False
                    topic_has_decay = False
                    for kid in topic.sub_kc_ids:
                        kc = kc_by_id.get(kid)
                        if kc is None:
                            continue
                        raw_s, ui_s, fam_p = _resolve_knowledge_map_raw_state(
                            kid, progress, live_kc, now=ref_now
                        )
                        total_kcs += 1
                        if raw_s == "verified":
                            verified_count += 1
                        else:
                            topic_all_verified = False
                        if raw_s == "decaying":
                            topic_has_decay = True
                        if raw_s in {"practicing", "familiar"}:
                            topic_has_focus = True
                        state_summary[ui_s] += 1
                        unit_seg[ui_s] += 1

                        kc_bridges: list[dict[str, object]] = []
                        seen_kc_targets: set[tuple[str, str]] = set()
                        from deeptutor.learning.atlas.bridge_resolver import (
                            STAGE2_CROSS_SUBJECT_BRIDGE_SPECS,
                            get_cross_subject_skeleton,
                        )
                        from deeptutor.learning.atlas.pack_manager import _load_bundled_catalog

                        raw_bridges: list[tuple[str, str, str, str]] = [
                            (
                                br.target_subject,
                                br.target_kc_id or "",
                                br.relation,
                                br.concept_zh or "",
                            )
                            for br in (kc.cross_subject_bridges or ())
                        ]
                        for s2_br in STAGE2_CROSS_SUBJECT_BRIDGE_SPECS:
                            if s2_br.source_kc_id == kid:
                                for s2_tgt in s2_br.target_v2_ids:
                                    raw_bridges.append(
                                        (
                                            s2_br.target_subject,
                                            s2_tgt,
                                            s2_br.relation,
                                            s2_br.concept_zh,
                                        )
                                    )

                        for bi, (tgt_subj_id, tgt_kc_id, br_rel, br_concept_zh) in enumerate(
                            raw_bridges
                        ):
                            dedup_key = (tgt_subj_id, tgt_kc_id or tgt_subj_id)
                            if dedup_key in seen_kc_targets:
                                continue
                            seen_kc_targets.add(dedup_key)
                            b_id = f"{kid}->{tgt_kc_id or tgt_subj_id}:{bi}"
                            tgt_subj = reg.get_subject_or_none(tgt_subj_id)
                            tgt_kc = reg.get_kc_or_none(tgt_kc_id) if tgt_kc_id else None
                            tgt_installed = reg.is_subject_installed(tgt_subj_id)
                            sk_subj_name = tgt_subj_id
                            sk_kc_name = br_concept_zh or tgt_kc_id or tgt_subj_id
                            tgt_pack_size = 0
                            if tgt_subj is None or tgt_kc is None:
                                skel = get_cross_subject_skeleton()
                                sk_s = (skel.get("subjects") or {}).get(tgt_subj_id) or {}
                                sk_c = (skel.get("concepts") or {}).get(tgt_kc_id or "") or {}
                                sk_subj_name = str(sk_s.get("name_zh") or tgt_subj_id)
                                sk_kc_name = str(
                                    sk_c.get("name_zh") or br_concept_zh or tgt_kc_id or tgt_subj_id
                                )
                                if not tgt_installed:
                                    for p in _load_bundled_catalog().get("packs") or ():
                                        if (
                                            isinstance(p, dict)
                                            and p.get("subject_id") == tgt_subj_id
                                        ):
                                            tgt_pack_size = int(p.get("size_bytes") or 0)
                                            break
                            b_dict: dict[str, object] = {
                                "bridge_id": b_id,
                                "source_kc_id": kid,
                                "target_subject_id": tgt_subj_id,
                                "target_subject_name_zh": tgt_subj.name_zh
                                if tgt_subj
                                else sk_subj_name,
                                "target_kc_id": tgt_kc_id or tgt_subj_id,
                                "target_kc_name_zh": tgt_kc.name_zh if tgt_kc else sk_kc_name,
                                "relation_zh": br_concept_zh
                                or ("前置跨科桥" if br_rel == "hard_prereq" else "跨科拓展"),
                                "target_pack_installed": tgt_installed,
                                "target_pack_size_bytes": tgt_pack_size,
                            }
                            kc_bridges.append(b_dict)
                            if b_id not in seen_bridge_ids:
                                seen_bridge_ids.add(b_id)
                                all_bridges.append(b_dict)

                        wb_ready = (
                            offline_tutor_store.get_whiteboard_frames(kid) is not None
                            or offline_tutor_store.get_feynman_card(kid) is not None
                        )
                        sub_kcs_out.append(
                            {
                                "sub_kc_id": kid,
                                "name_zh": kc.name_zh,
                                "kp_type": kc.kp_type,
                                "tier": kc.tier,
                                "est_minutes": max(1, int(kc.est_minutes or 6)),
                                "raw_state": raw_s,
                                "ui_state": ui_s,
                                "familiar_progress": fam_p,
                                "prerequisite_ids": list(kc.prerequisite_ids or ()),
                                "priority_consolidate": raw_s == "decaying",
                                "fire_implicitly_refreshed": kid in fire_kps,
                                "whiteboard_ready": wb_ready,
                                "cross_subject_bridges": kc_bridges,
                            }
                        )
                        if raw_s == "decaying" and first_decaying is None:
                            first_decaying = {
                                "unit_id": unit.unit_id,
                                "topic_id": topic.topic_id,
                                "sub_kc_id": kid,
                                "reason_zh": "临近遗忘预警，建议优先巩固",
                            }
                        elif raw_s in {"practicing", "familiar"} and first_active is None:
                            first_active = {
                                "unit_id": unit.unit_id,
                                "topic_id": topic.topic_id,
                                "sub_kc_id": kid,
                                "reason_zh": "当前正在学习的课题节点",
                            }
                        elif raw_s == "unseen" and first_unseen is None:
                            first_unseen = {
                                "unit_id": unit.unit_id,
                                "topic_id": topic.topic_id,
                                "sub_kc_id": kid,
                                "reason_zh": "下一处待解锁新课节点",
                            }

                    prereq_tids = (
                        [prev_topic_id]
                        if (prev_topic_id and prev_topic_id in unit_topic_ids)
                        else []
                    )
                    t_badge: Literal[
                        "prereq_first", "current_focus", "next_unlock", "completed"
                    ] = (
                        "completed"
                        if topic_all_verified
                        else (
                            "prereq_first"
                            if topic_has_decay
                            else ("current_focus" if topic_has_focus else "next_unlock")
                        )
                    )
                    topics_out.append(
                        {
                            "topic_id": topic.topic_id,
                            "unit_id": unit.unit_id,
                            "title_zh": topic.title_zh,
                            "textbook_section": topic.textbook_section,
                            "est_minutes": int(
                                topic.est_minutes or sum(s["est_minutes"] for s in sub_kcs_out)
                            ),  # type: ignore[arg-type]
                            "prereq_topic_ids": prereq_tids,
                            "prereq_badge": t_badge,
                            "sub_kcs": sub_kcs_out,
                        }
                    )
                    prev_topic_id = topic.topic_id

                units_out.append(
                    {
                        "unit_id": unit.unit_id,
                        "order": int(unit.order or idx),
                        "layer": layer_idx,
                        "column_hint": col_hint,
                        "name_zh": unit.name_zh,
                        "core_literacy_goals_zh": list(unit.core_literacy_goals_zh or ()),
                        "mandatory_experiments": list(unit.mandatory_experiments or ()),
                        "prereq_units": list(unit.prereq_units or ()),
                        "successor_units": list(unit.successor_units or ()),
                        "segment_counts": unit_seg,
                        "topics": topics_out,
                    }
                )
        else:
            # v1 Atlas subject fallback
            mods = sorted(subj.modules, key=lambda m: int(m.order)) if subj else []
            for idx, mod in enumerate(mods, start=1):
                unit_seg = {"verified": 0, "learning": 0, "review_due": 0, "unseen": 0}
                sub_kcs_out = []
                for kid in mod.kc_ids:
                    kc = kc_by_id.get(kid)
                    if kc is None:
                        continue
                    raw_s, ui_s, fam_p = _resolve_knowledge_map_raw_state(
                        kid, progress, live_kc, now=ref_now
                    )
                    total_kcs += 1
                    if raw_s == "verified":
                        verified_count += 1
                    state_summary[ui_s] += 1
                    unit_seg[ui_s] += 1
                    sub_kcs_out.append(
                        {
                            "sub_kc_id": kid,
                            "name_zh": kc.name_zh,
                            "kp_type": kc.kp_type,
                            "tier": kc.tier,
                            "est_minutes": max(1, int(kc.est_minutes or 6)),
                            "raw_state": raw_s,
                            "ui_state": ui_s,
                            "familiar_progress": fam_p,
                            "prerequisite_ids": list(kc.prerequisite_ids or ()),
                            "priority_consolidate": raw_s == "decaying",
                            "fire_implicitly_refreshed": kid in fire_kps,
                            "whiteboard_ready": offline_tutor_store.get_feynman_card(kid)
                            is not None,
                            "cross_subject_bridges": [],
                        }
                    )
                    if raw_s == "unseen" and first_unseen is None:
                        first_unseen = {
                            "unit_id": mod.module_id,
                            "topic_id": f"{mod.module_id}.t01",
                            "sub_kc_id": kid,
                            "reason_zh": "下一处待解锁新课节点",
                        }
                if idx > 1:
                    star_edges.append(
                        {
                            "from_unit_id": mods[idx - 2].module_id,
                            "to_unit_id": mod.module_id,
                            "edge_kind": "hard_prereq",
                        }
                    )
                units_out.append(
                    {
                        "unit_id": mod.module_id,
                        "order": int(mod.order or idx),
                        "layer": idx - 1,
                        "column_hint": 0,
                        "name_zh": mod.name_zh,
                        "core_literacy_goals_zh": [mod.objective_zh] if mod.objective_zh else [],
                        "mandatory_experiments": [],
                        "prereq_units": [mods[idx - 2].module_id] if idx > 1 else [],
                        "successor_units": [mods[idx].module_id] if idx < len(mods) else [],
                        "segment_counts": unit_seg,
                        "topics": [
                            {
                                "topic_id": f"{mod.module_id}.t01",
                                "unit_id": mod.module_id,
                                "title_zh": mod.name_zh,
                                "textbook_section": "",
                                "est_minutes": sum(int(s["est_minutes"]) for s in sub_kcs_out),
                                "prereq_topic_ids": [],
                                "prereq_badge": "next_unlock",
                                "sub_kcs": sub_kcs_out,
                            }
                        ],
                    }
                )
        title_zh = progress.name or (subj.name_zh if subj else subj_id)
        source_kind: Literal["stem_atlas_v2", "custom_pdf_path"] = "stem_atlas_v2"
        out_subject_id = subj_id
    else:
        # Custom PDF path OR uninstalled atlas pack fallback: synthesize isomorphic 3-layer
        # units -> topics -> sub_kcs from LearningProgress.modules. Exclude cross-subject M0
        # bridge modules (order == 0 / *.m0) from the primary unit list so uninstalled subjects
        # like h_chem start cleanly at their own Unit 1 instead of M0 math prerequisites.
        all_mods = sorted(progress.modules, key=lambda m: int(m.order))
        non_m0_mods = [
            m
            for m in all_mods
            if not (
                str(m.id).strip().lower() == "m0"
                or str(m.id).strip().lower().endswith(".m0")
                or str(m.name or "").strip().upper().startswith("M0")
            )
        ]
        mods = non_m0_mods or all_mods
        for idx, mod in enumerate(mods, start=1):
            unit_seg = {"verified": 0, "learning": 0, "review_due": 0, "unseen": 0}
            sub_kcs_out = []
            topic_id = f"{mod.id}.t01"
            all_ver = bool(mod.knowledge_points)
            has_act = False
            has_dec = False
            for kp in mod.knowledge_points:
                kid = kp.atlas_kc_id or kp.id
                raw_s, ui_s, fam_p = _resolve_knowledge_map_raw_state(
                    kid, progress, live_kc, now=ref_now
                )
                total_kcs += 1
                if raw_s == "verified":
                    verified_count += 1
                else:
                    all_ver = False
                if raw_s == "decaying":
                    has_dec = True
                if raw_s in {"practicing", "familiar"}:
                    has_act = True
                state_summary[ui_s] += 1
                unit_seg[ui_s] += 1
                sub_kcs_out.append(
                    {
                        "sub_kc_id": kid,
                        "name_zh": kp.name,
                        "kp_type": kp.type,
                        "tier": getattr(kp, "tier", "A") or "A",
                        "est_minutes": max(5, int(getattr(kp, "est_minutes", 8) or 8)),
                        "raw_state": raw_s,
                        "ui_state": ui_s,
                        "familiar_progress": fam_p,
                        "prerequisite_ids": list(kp.prerequisite_ids or ()),
                        "priority_consolidate": raw_s == "decaying",
                        "fire_implicitly_refreshed": kid in fire_kps,
                        "whiteboard_ready": True,
                        "cross_subject_bridges": [],
                    }
                )
                if raw_s == "decaying" and first_decaying is None:
                    first_decaying = {
                        "unit_id": mod.id,
                        "topic_id": topic_id,
                        "sub_kc_id": kid,
                        "reason_zh": "临近遗忘预警，建议优先巩固",
                    }
                elif raw_s in {"practicing", "familiar"} and first_active is None:
                    first_active = {
                        "unit_id": mod.id,
                        "topic_id": topic_id,
                        "sub_kc_id": kid,
                        "reason_zh": "当前正在学习的章节要点",
                    }
                elif raw_s == "unseen" and first_unseen is None:
                    first_unseen = {
                        "unit_id": mod.id,
                        "topic_id": topic_id,
                        "sub_kc_id": kid,
                        "reason_zh": "下一处待学习的教材要点",
                    }
            if idx > 1:
                star_edges.append(
                    {
                        "from_unit_id": mods[idx - 2].id,
                        "to_unit_id": mod.id,
                        "edge_kind": "hard_prereq",
                    }
                )
            t_badge = (
                "completed"
                if all_ver
                else (
                    "prereq_first" if has_dec else ("current_focus" if has_act else "next_unlock")
                )
            )
            units_out.append(
                {
                    "unit_id": mod.id,
                    "order": int(mod.order or idx),
                    "layer": idx - 1,
                    "column_hint": 0,
                    "name_zh": mod.name or mod.id,
                    "core_literacy_goals_zh": [mod.objective]
                    if mod.objective
                    else [mod.name or mod.id],
                    "mandatory_experiments": [],
                    "prereq_units": [mods[idx - 2].id] if idx > 1 else [],
                    "successor_units": [mods[idx].id] if idx < len(mods) else [],
                    "segment_counts": unit_seg,
                    "topics": [
                        {
                            "topic_id": topic_id,
                            "unit_id": mod.id,
                            "title_zh": mod.name or mod.id,
                            "textbook_section": "",
                            "est_minutes": sum(int(s["est_minutes"]) for s in sub_kcs_out),
                            "prereq_topic_ids": [],
                            "prereq_badge": t_badge,
                            "sub_kcs": sub_kcs_out,
                        }
                    ],
                }
            )
        title_zh = progress.name or "自传教材学习路径"
        source_kind = "custom_pdf_path"
        out_subject_id = "general"

    overall_pct = int(round((verified_count / max(1, total_kcs)) * 100)) if total_kcs else 0
    current_focus = first_decaying or first_active or first_unseen
    return {
        "path_id": path_id,
        "source_kind": source_kind,
        "subject_id": out_subject_id,
        "title_zh": title_zh,
        "overall_mastery_pct": overall_pct,
        "state_summary": state_summary,
        "current_focus": current_focus,
        "units": units_out,
        "star_map_edges": star_edges,
        "cross_subject_bridges": all_bridges,
    }


@router.get(
    "/topics/{path_id}/knowledge-map",
    response_model=mastery_responses.KnowledgeMapResponse,
    operation_id="get_topic_knowledge_map",
    openapi_extra={"x-contract-surface": "browser"},
)
async def get_topic_knowledge_map_endpoint(path_id: str) -> dict[str, object]:
    """Return the unified dual-view prerequisite tree + Sugiyama star-map payload."""
    _validate_book_id(path_id)
    try:
        return await asyncio.to_thread(build_knowledge_map_for_path, path_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post(
    "/topics/{path_id}/pacing/recompute",
    response_model=mastery_responses.WeeklyPacingPlanResponse,
    operation_id="recompute_topic_pacing_plan",
    openapi_extra={"x-contract-surface": "browser"},
)
async def recompute_topic_pacing_endpoint(
    path_id: str,
    body: mastery_responses.PacingRecomputeRequest | None = None,
) -> dict[str, object]:
    """Recompute the 4-in-1 pacing plan via AntiBurnoutRescheduler without mutating FSRS."""
    from deeptutor.learning.pacing import recompute_pacing_plan_for_path
    from deeptutor.services.session import get_sqlite_session_store

    _validate_book_id(path_id)
    store = LearningStore()
    if await asyncio.to_thread(store.load, path_id) is None:
        raise HTTPException(status_code=404, detail="Mastery topic not found")
    req = body or mastery_responses.PacingRecomputeRequest()
    async with _exclusive_path_mutation(path_id):
        try:
            return await asyncio.to_thread(
                recompute_pacing_plan_for_path,
                path_id,
                study_goal=req.study_goal,
                target_exam_date=req.target_exam_date,
                weekly_minutes_budget=req.weekly_minutes_budget,
                days_inactive_override=req.days_inactive_override,
                learning_store=store,
                practice_db_path=Path(get_sqlite_session_store().db_path),
            )
        except (FileNotFoundError, KeyError) as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post(
    "/topics/{path_id}/daily-tasks/{task_id}/toggle",
    response_model=mastery_responses.DailyTaskToggleResponse,
    operation_id="toggle_topic_daily_task",
    openapi_extra={"x-contract-surface": "browser"},
)
async def toggle_topic_daily_task_endpoint(
    path_id: str,
    task_id: str,
    body: mastery_responses.DailyTaskToggleRequest | None = None,
) -> dict[str, object]:
    """Toggle a daily task check-in in LearningProgress.daily_plan_checkins (0 FSRS mutation)."""
    from deeptutor.learning.pacing import toggle_daily_task_checkin_for_path

    _validate_book_id(path_id)
    store = LearningStore()
    if await asyncio.to_thread(store.load, path_id) is None:
        raise HTTPException(status_code=404, detail="Mastery topic not found")
    req = body or mastery_responses.DailyTaskToggleRequest()
    async with _exclusive_path_mutation(path_id):
        try:
            return await asyncio.to_thread(
                toggle_daily_task_checkin_for_path,
                path_id,
                task_id,
                iso_date=req.iso_date,
                completed=req.completed,
                learning_store=store,
            )
        except (FileNotFoundError, KeyError) as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post(
    "/topics/{path_id}/pacing/inject-exam-roi",
    response_model=mastery_responses.WeeklyPacingPlanResponse,
    operation_id="inject_exam_roi_into_topic_pacing",
    openapi_extra={"x-contract-surface": "browser"},
)
async def inject_exam_roi_into_topic_pacing_endpoint(
    path_id: str,
    body: sd_responses.ExamRoiInjectRequest | None = None,
) -> dict[str, object]:
    """Re-weight & reorder a topic's weekly pacing plan using Exam Heatmap ROI (0 FSRS mutation)."""
    from deeptutor.learning.pacing import inject_exam_roi_into_pacing
    from deeptutor.services.session import get_sqlite_session_store

    _validate_book_id(path_id)
    store = LearningStore()
    if await asyncio.to_thread(store.load, path_id) is None:
        raise HTTPException(status_code=404, detail="Mastery topic not found")
    req = body or sd_responses.ExamRoiInjectRequest()
    async with _exclusive_path_mutation(path_id):
        try:
            return await asyncio.to_thread(
                inject_exam_roi_into_pacing,
                path_id,
                active_exam_set_ids=req.active_exam_set_ids,
                target_exam_date=req.target_exam_date,
                learning_store=store,
                practice_db_path=Path(get_sqlite_session_store().db_path),
            )
        except (FileNotFoundError, KeyError) as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
