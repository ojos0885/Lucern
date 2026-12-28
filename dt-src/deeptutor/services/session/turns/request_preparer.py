"""Generated behavior slice of the unified turn runtime."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from typing import TYPE_CHECKING, Any
import uuid

from deeptutor.core.stream import StreamEvent, StreamEventType
from deeptutor.core.turn_request import TurnRequest
from deeptutor.runtime.capability_routing import route_explicit_quiz_request
from deeptutor.services.session.admission import finish_admission_write
from deeptutor.services.session.protocol import (
    SUBMISSION_ASSISTANT_FIELD,
    SUBMISSION_PREVIOUS_TURN_FIELD,
    SUBMISSION_REPLAY_FIELD,
    SUBMISSION_USER_FIELD,
)
from deeptutor.services.session.thread_attribution import (
    BACKFILL_ATTEMPTED_KEY,
    parent_message_role,
)
from deeptutor.services.session.workspace_preferences import (
    WORKSPACE_MODE_MASTERY,
    WORKSPACE_MODE_READING,
)
from deeptutor.services.workspace.activity import workspace_writer

from .._turn_runtime_shared import (
    _apply_course_defaults,
    _coerce_bool,
    _course_conventions_block,
    _extract_side_chat_context,
    _llm_selection_dict,
    _mastery_loop_managed,
    _mastery_path_id,
    _note_generation,
    _partner_group_references,
    _reading_material_id,
    _reading_material_revision,
    _reading_references,
    _reading_viewport,
    _reading_workspace_id,
    _resolve_side_chat_context,
    _timed_media_id,
    _TurnExecution,
    _workspace_mode,
)

if TYPE_CHECKING:
    from deeptutor.runtime.coordination import RuntimeCoordinator
    from deeptutor.runtime.coordination.types import TurnLease
    from deeptutor.services.session.protocol import SessionStoreProtocol

logger = logging.getLogger(__name__)


def _positive_non_bool_int(value: Any) -> int:
    if isinstance(value, bool):
        return 0
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return 0
    return parsed if parsed > 0 else 0


def _normalize_reading_viewport(value: Any) -> dict[str, Any]:
    """Normalize ``reading_viewport`` while accepting legacy ``page`` and rejecting ``bool``."""
    if not isinstance(value, dict):
        return {}
    locator = _positive_non_bool_int(value.get("locator")) or _positive_non_bool_int(
        value.get("page")
    )
    sanitized = {k: v for k, v in value.items() if k not in {"locator", "page"}}
    if locator > 0:
        sanitized["locator"] = locator
    return _reading_viewport(sanitized)


def _restore_breakdown_evidence(payload: dict, snapshot: dict) -> None:
    """Replay a reader action against the original passage even after scrolling."""
    config = snapshot.get("config")
    if not isinstance(config, dict) or config.get("auto_reading_action") is not True:
        return
    kind = config.get("reading_breakdown")
    if kind not in ("unit", "selection"):
        return
    material_id = _reading_material_id(snapshot.get("readingMaterialId"))
    if (
        not material_id
        or _reading_material_id(payload.get("reading_material_id")) != material_id
        or payload.get("reading_material_revision") != snapshot.get("readingMaterialRevision")
        or payload.get("reading_workspace_id") != snapshot.get("readingWorkspaceId", "")
    ):
        # Do not apply a stored selection to a newly chosen document.
        payload["attachments"] = []
        if isinstance(payload.get("config"), dict):
            payload["config"] = {
                k: v
                for k, v in payload["config"].items()
                if k not in {"reading_breakdown", "auto_reading_action"}
            }
        return
    payload["config"] = {
        **(payload.get("config") or {}),
        "auto_reading_action": True,
        "reading_breakdown": kind,
    }
    view = _normalize_reading_viewport(snapshot.get("readingViewport"))
    selection = snapshot.get("readingSelection")
    if isinstance(selection, dict):
        view = _normalize_reading_viewport(
            {
                "locator": selection.get("locator") or view.get("locator"),
                "selection": selection.get("quote"),
            }
        )
    if view:
        payload["reading_viewport"] = view


# Request snapshots use the browser's display keys. Only these saved turn
# inputs are restored by Resend; runtime bookkeeping and message identity are
# always assembled from the persisted message and current session instead.
# Title generation is bounded at 20 seconds. Allow its remaining work and
# final flush/release to finish, within the client's 30-second ACK deadline.
_TERMINAL_CLEANUP_WAIT_SECONDS = 22.0
_TERMINAL_CLEANUP_POLL_SECONDS = 0.05

_REPLAY_SNAPSHOT_FIELDS: dict[str, str] = {
    "capability": "capability",
    "tools": "enabledTools",
    "knowledge_bases": "knowledgeBases",
    "language": "language",
    "reply_language_override": "replyLanguageOverride",
    "config": "config",
    "notebook_references": "notebookReferences",
    "history_references": "historyReferences",
    "partner_group_references": "partnerGroupReferences",
    "question_notebook_references": "questionNotebookReferences",
    "book_references": "bookReferences",
    "reading_references": "readingReferences",
    "memory_references": "memoryReferences",
    "skills": "skills",
    "mcp": "mcp",
    "persona": "persona",
    "create_target": "createTarget",
    "llm_selection": "llmSelection",
    "workspace_mode": "workspaceMode",
    "workspace_id": "workspaceId",
    "course_id": "courseId",
    "note_document_id": "noteDocumentId",
    "note_generation": "noteGeneration",
    "mastery_path_id": "masteryPathId",
    "mastery_session_mode": "masterySessionMode",
    "mastery_answer": "masteryAnswer",
    "mastery_skip": "masterySkip",
    "reading_material_id": "readingMaterialId",
    "reading_material_revision": "readingMaterialRevision",
    "reading_workspace_id": "readingWorkspaceId",
    "data_saver_mode": "dataSaverMode",
    "timed_media_id": "timedMediaId",
    "consult_partner_id": "consultPartnerId",
    "partner_discussion_group_id": "partnerDiscussionGroupId",
    "answer_by": "answerBy",
    "auto_route": "autoRoute",
    "pedagogy_turn": "pedagogyTurn",
    "guidance_policy": "guidancePolicy",
}


def _tutor_thread_preferences(context: dict[str, Any]) -> dict[str, Any]:
    preferences: dict[str, Any] = {}
    if context.get("selected_text"):
        preferences.update(
            {
                "tutor_scope": "selection",
                "tutor_selected_text": str(context["selected_text"])[:2000],
            }
        )
    else:
        preferences["tutor_scope"] = "conversation"
    # Which message this thread is filed under, restated by the client on every
    # turn. The key's presence is authoritative, like ``create_target``: a
    # value moves the thread, an explicit null clears it, and omitting the key
    # (what older clients do) leaves the stored anchor untouched.
    if "quoted_message_id" in context:
        quoted_message_id = context.get("quoted_message_id")
        if quoted_message_id is None:
            preferences["tutor_source_message_id"] = ""
            # A deliberate detach must survive the legacy-thread backfill.
            preferences[BACKFILL_ATTEMPTED_KEY] = True
        else:
            preferences["tutor_source_message_id"] = quoted_message_id
    elif context.get("selected_text"):
        # ``source_message_id`` is the branch tip the transcript is read up to;
        # for a legacy selection thread it is also the selected message.
        source_message_id = context.get("source_message_id")
        if source_message_id is not None:
            preferences["tutor_source_message_id"] = source_message_id
    return preferences


class TurnRequestPreparer:
    if TYPE_CHECKING:
        store: SessionStoreProtocol
        coordinator: RuntimeCoordinator | None
        owner_id: str
        _coordination_scope: str
        _lock: asyncio.Lock
        _executions: dict[str, _TurnExecution]

        async def _ensure_accepting_turns(self) -> None: ...

        def _turns_blocked_for_update_locked(self) -> bool: ...

        async def _validate_mastery_session_topic(
            self,
            *,
            session_id: str,
            requested_path_id: str,
            remembered_path_id: str,
        ) -> None: ...

        async def _commit_mastery_card_answer(
            self,
            *,
            path_id: str,
            session_id: str,
            turn_id: str,
            question_id: str,
            answer: str,
            answers: dict[str, str] | None = None,
        ) -> None: ...

        async def _acquire_mastery_path_lease(
            self,
            *,
            path_id: str,
            session_id: str,
            turn_id: str,
            owns_path: bool,
        ) -> None: ...

        async def _publish_live_event(
            self,
            execution: _TurnExecution,
            event: StreamEvent,
        ) -> dict[str, Any]: ...

        async def _run_turn(self, execution: _TurnExecution) -> None: ...

        async def _coordinate_execution(self, execution: _TurnExecution) -> None: ...

    async def _acquire_turn_after_terminal_cleanup(
        self, turn_id: str, session_id: str
    ) -> TurnLease | None:
        """Accept an immediate follow-up while the previous DONE finishes cleanup.

        The old owner retains its lease through title events and the final
        durable flush. Only wait for that exact, already-terminal owner; this
        is not a queue for active turns or competing follow-up requests.
        """
        coordinator = self.coordinator
        assert coordinator is not None
        scoped_session_id = f"{self._coordination_scope}:{session_id}"
        lease = await coordinator.acquire_turn(turn_id, scoped_session_id, self.owner_id)
        if lease is not None:
            return lease
        lookup = getattr(coordinator, "get_session_lease", None)
        if not callable(lookup):
            return None  # Older/custom coordinators retain their conflict behavior.

        def identity(item: TurnLease) -> tuple[str, str, str, int]:
            # Renewal changes expiry, not ownership.
            return (item.turn_id, item.session_id, item.owner_id, item.fencing_token)

        try:
            async with asyncio.timeout(_TERMINAL_CLEANUP_WAIT_SECONDS):
                previous = await lookup(scoped_session_id)
                if previous is not None:
                    turn = await self.store.get_turn(previous.turn_id)
                    if (
                        previous.session_id != scoped_session_id
                        or turn is None
                        or turn.get("session_id") != session_id
                        or turn.get("status") not in {"completed", "failed", "cancelled"}
                        or turn.get("owner_id") != previous.owner_id
                        or turn.get("fencing_token") != previous.fencing_token
                    ):
                        return None
                    while True:
                        current = await lookup(scoped_session_id)
                        if current is None:
                            break
                        if identity(current) != identity(previous):
                            return None
                        await asyncio.sleep(_TERMINAL_CLEANUP_POLL_SECONDS)
        except TimeoutError:
            raise RuntimeError(
                "Previous turn cleanup has not finished. Please retry shortly."
            ) from None
        # The deadline only bounds read-only cleanup observation. Do not cancel
        # a new CAS at that deadline after Redis may already have acquired it.
        # If another follow-up wins this acquisition, retain the normal conflict.
        return await coordinator.acquire_turn(turn_id, scoped_session_id, self.owner_id)

    @workspace_writer
    async def start_turn(
        self,
        payload: dict[str, Any],
        *,
        replace_assistant_message_id: int | str | None = None,
        persist_llm_selection_only: bool = False,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        await self._ensure_accepting_turns()
        from deeptutor.services.workspace.context import get_workspace_scope

        active_scope = get_workspace_scope()
        if active_scope is not None and active_scope.archived:
            raise RuntimeError("Restore this workspace before starting a conversation.")
        # ``TurnRuntimeManager`` remains a one-version compatibility facade;
        # transport adapters normally strip their envelope before reaching it.
        raw_request = {key: value for key, value in payload.items() if key != "type"}
        raw_vp = raw_request.get("reading_viewport")
        if isinstance(raw_vp, dict) and "page" in raw_vp:
            vp_copy = dict(raw_vp)
            legacy_page = vp_copy.pop("page", None)
            if vp_copy.get("locator") is None:
                parsed_page = _positive_non_bool_int(legacy_page)
                if parsed_page > 0:
                    vp_copy["locator"] = parsed_page
            raw_request["reading_viewport"] = vp_copy
        payload = TurnRequest.model_validate(raw_request).to_payload()
        persona_explicit = "persona" in payload
        if not payload.get("language"):
            from deeptutor.services.settings.interface_settings import (
                get_response_language,
            )

            payload = {**payload, "language": get_response_language(default="en")}
        raw_config = dict(payload.get("config", {}) or {})
        # Navigation scopes the automatic label only. It is neither evidence
        # of mastery nor an instruction to advance the learning plan.
        mastery_view_kc_id = str(raw_config.pop("mastery_view_kc_id", "") or "").strip()
        linked_task_ids = raw_config.pop("linked_task_ids", None)
        resource_reuse = raw_config.pop("_resource_reuse", None)
        persistent_kbs = raw_config.pop("_persistent_knowledge_bases", None)
        # L1: the reader's "I removed the inherited book" signal is a per-turn UI
        # fact, not a capability option. Popped here for the same reason as the
        # keys above — the public chat config contract is extra="forbid", so
        # leaving it in would reject the whole turn (start_turn_rejected:
        # "Invalid chat config: reading_kb_dismissed: Extra inputs are not
        # permitted"). Carried privately instead.
        reading_kb_inherit_dismissed = _coerce_bool(
            raw_config.pop("reading_kb_dismissed", None), False
        )
        # L2: same contract problem, same fix — the learner's "stop attaching the
        # workspace default textbook" is UI state, carried privately.
        default_kb_dismissed = _coerce_bool(raw_config.pop("default_kb_dismissed", None), False)
        # Reading 1-click actions ("Ask AI", "Explain", "Translate", "Quiz this page")
        # mark the turn with `auto_reading_action` so the UI hides the synthetic
        # prompt bubble. Strip before strict capability validation (`extra="forbid"`).
        auto_reading_action = _coerce_bool(raw_config.pop("auto_reading_action", None), False)
        # One-shot reader scope is independent of translated button copy.
        breakdown = raw_config.pop("reading_breakdown", None)
        if not auto_reading_action or breakdown not in ("selection", "unit"):
            breakdown = None
        raw_guidance_policy = raw_config.pop("guidance_policy", None)
        if not payload.get("guidance_policy") and raw_guidance_policy in (
            "direct_walkthrough",
            "guided_flexible",
            "strict_lock",
        ):
            payload = {**payload, "guidance_policy": raw_guidance_policy}
        # M10-Fast Tier 2 opt-in strict answer review: stripped from public capability
        # config before `extra="forbid"` validation and forwarded to TurnExecutor.
        strict_answer_review = _coerce_bool(
            payload.get("strict_answer_review"), False
        ) or _coerce_bool(raw_config.pop("strict_answer_review", None), False)
        raw_config_data_saver = raw_config.pop("data_saver_mode", None)
        data_saver_mode = (
            _coerce_bool(payload.get("data_saver_mode"), False)
            if payload.get("data_saver_mode") is not None
            else _coerce_bool(raw_config_data_saver, False)
        )
        per_turn_auto_route = payload.get("auto_route")
        if per_turn_auto_route is None:
            from deeptutor.services.config.runtime_settings import load_system_settings

            routing_enabled = _coerce_bool(
                load_system_settings().get("capability_routing_enabled"), False
            )
        else:
            routing_enabled = _coerce_bool(per_turn_auto_route, False)
        if (
            payload.get("session_id")
            and await self.store.get_session(payload["session_id"]) is None
        ):
            raise RuntimeError("Conversation not found in this workspace.")
        session = await self.store.ensure_session(payload.get("session_id"))
        preferences = session.get("preferences") or {}
        # A conversation-level choice wins over the account default that the
        # browser sends on every turn. Only the selector's explicit field may
        # change or clear this durable override (#1511).
        if "reply_language_override" in payload:
            reply_language_override = payload["reply_language_override"]
        else:
            reply_language_override = preferences.get("reply_language_override")
        from deeptutor.core.response_languages import resolve_reply_language

        account_language = str(payload.get("language") or "en")
        payload["language"] = resolve_reply_language(
            account_language,
            str(payload.get("content") or ""),
            fixed=reply_language_override,
        )
        payload["_reply_language_fixed"] = bool(reply_language_override)

        # Freeze the content binding at admission, before scheduling the turn.
        # Existing conversations are moved through the organization endpoint;
        # a stale tab must never move one by sending its cached preference.
        from deeptutor.core.identities import is_partner_user_id
        from deeptutor.multi_user.context import get_current_user
        from deeptutor.services.workspace import get_content_workspace_service
        from deeptutor.services.workspace.context import get_workspace_scope

        scope = get_workspace_scope()
        if scope is not None:
            requested = str(payload.get("workspace_id") or "")
            if "workspace_id" in payload and requested != scope.workspace_id:
                raise RuntimeError("The request workspace does not match its connection.")
            stored = str(preferences.get("workspace_id") or "")
            if "workspace_id" in preferences and stored != scope.workspace_id:
                raise RuntimeError("The conversation belongs to another workspace.")
            payload["workspace_id"] = scope.workspace_id

        content_workspace_id = str(preferences.get("workspace_id") or "").strip()
        if "workspace_id" in payload:
            requested_workspace_id = str(payload.get("workspace_id") or "").strip()
            if "workspace_id" in preferences and requested_workspace_id != content_workspace_id:
                raise RuntimeError("The conversation workspace changed. Reload the conversation.")
            content_workspace_id = requested_workspace_id
        content_workspace_enabled = (
            "workspace_id" in preferences
            or "workspace_id" in payload
            or (not is_partner_user_id(get_current_user().id))
        )
        if content_workspace_enabled:
            workspace_service = get_content_workspace_service()
            if content_workspace_id == workspace_service.general_binding().workspace_id:
                content_workspace_id = ""
            binding = (
                workspace_service.validate_chat_binding(
                    content_workspace_id,
                    existing=content_workspace_id == preferences.get("workspace_id"),
                )
                if content_workspace_id
                else workspace_service.session_binding(session["id"])
            )
            payload["_content_workspace_id"] = binding.workspace_id
            payload["_workspace_instructions"] = workspace_service.workspace_instructions(
                binding.workspace_id
            )

        legacy_watching = (
            payload.get("workspace_mode") == "immersive_watching"
            or payload.get("capability") == "immersive_watching"
            or payload.get("session_kind") == "immersive_watching"
            or preferences.get("workspace_mode") == "immersive_watching"
            or preferences.get("capability") == "immersive_watching"
            or preferences.get("session_kind") == "immersive_watching"
        )
        if legacy_watching:
            timed_media_id = _timed_media_id(
                payload.get("timed_media_id") or preferences.get("timed_media_id")
            )
            if not timed_media_id:
                raise RuntimeError("The legacy Watching video is unavailable.")
            try:
                from deeptutor.video_learning.reading_migration import WatchingToReadingMigration

                migrated = await WatchingToReadingMigration().migrate(
                    timed_media_id,
                    session_id=str(session.get("id") or ""),
                    session_title=str(session.get("title") or "Imported video conversation"),
                )
            except Exception as exc:
                raise RuntimeError(
                    "The legacy Watching video could not be opened in Reading."
                ) from exc
            preferences = {
                **preferences,
                "capability": "chat",
                "workspace_mode": WORKSPACE_MODE_READING,
                "session_kind": "immersive_reading",
                "reading_workspace_id": migrated.reading_workspace_id,
                "reading_material_id": migrated.reading_material_id,
                "timed_media_id": timed_media_id,
            }
            legacy_viewport = (
                payload.get("timed_media_viewport") or preferences.get("timed_media_viewport") or {}
            )
            preferences.pop("timed_media_viewport", None)
            session["preferences"] = preferences
            await self.store.update_session_preferences(str(session.get("id")), preferences)
            payload = {
                **payload,
                "capability": "chat",
                "workspace_mode": WORKSPACE_MODE_READING,
                "reading_workspace_id": migrated.reading_workspace_id,
                "reading_material_id": migrated.reading_material_id,
                "timed_media_id": timed_media_id,
            }
            # TimedMedia remains a legacy cache pointer on the session, but
            # execution is wholly Reading-owned from here onward.
            if (
                isinstance(legacy_viewport, dict)
                and legacy_viewport.get("time_seconds") is not None
            ):
                payload["reading_viewport"] = {"time_seconds": legacy_viewport["time_seconds"]}
            payload.pop("timed_media_id", None)
            payload.pop("timed_media_viewport", None)

        course_id_explicit = "course_id" in payload
        requested_course_id = str(
            (payload.get("course_id") if course_id_explicit else preferences.get("course_id")) or ""
        ).strip()
        bound_course = None
        if requested_course_id:
            from deeptutor.services.courses import (
                CourseNotFoundError,
                get_course_service,
            )

            try:
                bound_course = await asyncio.to_thread(
                    get_course_service().get,
                    requested_course_id,
                )
            except CourseNotFoundError:
                requested_course_id = ""
        if bound_course is not None:
            payload = _apply_course_defaults(
                payload,
                bound_course,
                preferences=preferences,
            )

        requested_capability = str(payload.get("capability") or "chat")
        # Resolved before routing, and from the *requested* action: the
        # workspace is what decides whether this turn may be re-routed at all,
        # so it cannot be derived from the routing outcome.
        workspace_mode_explicit = "workspace_mode" in payload
        workspace_mode = _workspace_mode(
            payload.get("workspace_mode")
            if workspace_mode_explicit
            else preferences.get("workspace_mode"),
            capability=requested_capability,
        )
        capability_route = route_explicit_quiz_request(
            payload.get("content"),
            requested_capability,
            enabled=routing_enabled,
            workspace_mode=workspace_mode,
        )
        capability = (
            capability_route.capability if capability_route is not None else requested_capability
        )
        try:
            from deeptutor.multi_user.learning_access import apply_learning_policy

            payload = apply_learning_policy({**payload, "capability": capability})
        except PermissionError as exc:
            raise RuntimeError(str(exc)) from exc

        payload.pop("timed_media_id", None)
        payload.pop("timed_media_viewport", None)
        try:
            from deeptutor.runtime.request_contracts import validate_capability_config

            # A routed capability owns a different schema. Chat-only options
            # must not be smuggled into the generator; the user request itself
            # carries the desired topic/count.
            validated_public_config = validate_capability_config(
                capability,
                {} if capability_route is not None else raw_config,
            )
        except ValueError as exc:
            raise RuntimeError(str(exc)) from exc
        payload = {
            **payload,
            "capability": capability,
            "workspace_mode": workspace_mode,
            "course_id": requested_course_id,
            # Rendered here, where the course is already loaded and validated,
            # and carried on the payload so the run phase needs no second read.
            # Session preferences are assembled key by key below, so this rides
            # along without being persisted.
            "course_conventions": (
                _course_conventions_block(bound_course, str(payload.get("language") or "en"))
                if bound_course is not None
                else ""
            ),
            "requested_capability": requested_capability,
            "capability_route": (
                capability_route.as_metadata() if capability_route is not None else None
            ),
            "config": validated_public_config,
            "_reading_kb_inherit_dismissed": reading_kb_inherit_dismissed,
            "_default_kb_dismissed": default_kb_dismissed,
            "_auto_reading_action": auto_reading_action,
            "_reading_breakdown": breakdown,
            "strict_answer_review": strict_answer_review,
            "data_saver_mode": data_saver_mode,
        }
        reading_workspace_id = _reading_workspace_id(payload.get("reading_workspace_id"))
        reading_material_id = _reading_material_id(payload.get("reading_material_id"))
        reading_material_revision = _reading_material_revision(
            payload.get("reading_material_revision")
        )
        reading_catalog = None
        if workspace_mode == WORKSPACE_MODE_READING and reading_workspace_id:
            from deeptutor.reading import ReadingCatalogStore

            reading_catalog = ReadingCatalogStore()
            reading_workspace = reading_catalog.get_workspace(reading_workspace_id)
            if reading_workspace is None:
                raise RuntimeError("The reading workspace is unavailable.")
            reading_material_id = reading_material_id or str(
                reading_workspace.active_material_id or ""
            )
            if reading_material_id and reading_material_id not in {
                tab.material.material_id for tab in reading_workspace.tabs
            }:
                raise RuntimeError("The active material is not part of this reading workspace.")
        elif (
            workspace_mode == WORKSPACE_MODE_READING
            and not reading_material_id
            and not payload.get("reading_workspace_id")
        ):
            # Recover open reading material if a reading turn payload omitted
            # reading_material_id during an upload/open race. Prefer the live
            # reading workspace's active tab over stale session preferences so
            # mid-session tab switches or closed tabs are never overridden.
            fallback_mid = ""
            pref_ws_id = _reading_workspace_id(preferences.get("reading_workspace_id"))
            workspace_checked = False
            if pref_ws_id:
                from deeptutor.reading import ReadingCatalogStore

                live_ws = ReadingCatalogStore().get_workspace(pref_ws_id)
                if live_ws is not None:
                    workspace_checked = True
                    fallback_mid = _reading_material_id(live_ws.active_material_id)
            if not fallback_mid and not workspace_checked:
                from deeptutor.reading import kb_link as reading_kb_link

                fallback_mid = _reading_material_id(
                    await asyncio.to_thread(
                        reading_kb_link.reading_material_for_session, str(session["id"])
                    )
                )
            if not fallback_mid and not workspace_checked:
                fallback_mid = _reading_material_id(preferences.get("reading_material_id"))
            if fallback_mid:
                reading_material_id = fallback_mid
                payload = {**payload, "reading_material_id": reading_material_id}
        # The workspace and saved session can still contain a material whose
        # learner assignment has since been revoked. Authorize the resolved
        # material, including a default chosen from the workspace, before
        # attaching the session or admitting a replayed turn.
        if reading_material_id:
            from deeptutor.multi_user.learning_access import assert_learning_material

            try:
                assert_learning_material(reading_material_id)
            except PermissionError as exc:
                raise RuntimeError(str(exc)) from exc
        if reading_catalog is not None:
            reading_catalog.attach_session(
                reading_workspace_id,
                session["id"],
                title=str(session.get("title") or "New reading conversation"),
                active_material_id=reading_material_id or None,
            )
            payload = {
                **payload,
                "reading_workspace_id": reading_workspace_id,
                "reading_material_id": reading_material_id,
                "reading_material_revision": reading_material_revision,
            }
        # P0-5: Preserve reading viewport page focus across "skip_direct" / direct-explain
        # follow-up turns when the follow-up payload omits reading_viewport.
        if isinstance(payload.get("reading_viewport"), dict):
            normalized_vp = _normalize_reading_viewport(payload.get("reading_viewport"))
            if normalized_vp:
                payload = {**payload, "reading_viewport": normalized_vp}
            else:
                payload = {k: v for k, v in payload.items() if k != "reading_viewport"}
        if (
            workspace_mode == WORKSPACE_MODE_READING
            and reading_material_id
            and not payload.get("reading_viewport")
            and preferences.get("reading_material_id") == reading_material_id
            and isinstance(preferences.get("last_reading_viewport"), dict)
            and preferences["last_reading_viewport"]
        ):
            ped_turn = payload.get("pedagogy_turn")
            is_skip_direct = isinstance(ped_turn, dict) and (
                ped_turn.get("feynman_action") == "skip_direct"
            )
            if not is_skip_direct:
                from deeptutor.services.session.turns.executor import (
                    _ANCHORED_DIRECT_EXPLAIN_PREFIX_RE,
                    _DIRECT_EXPLAIN_FOLLOWUP_RE,
                )

                raw_follow = str(payload.get("content") or "").strip()
                is_skip_direct = bool(
                    raw_follow
                    and (
                        (len(raw_follow) <= 40 and _DIRECT_EXPLAIN_FOLLOWUP_RE.match(raw_follow))
                        or _ANCHORED_DIRECT_EXPLAIN_PREFIX_RE.match(raw_follow)
                    )
                )
            if is_skip_direct:
                restored_vp = _normalize_reading_viewport(preferences["last_reading_viewport"])
                if restored_vp:
                    payload = {
                        **payload,
                        "reading_viewport": restored_vp,
                    }
        # A mastery path has a longer lifetime than any one conversation.
        # Persist the explicit association on the session, and restore it on
        # later turns whose frontend payload omits the field.
        mastery_path_explicit = "mastery_path_id" in payload
        configured_mastery_path_id = _mastery_path_id(
            payload.get("mastery_path_id")
            if mastery_path_explicit
            else preferences.get("mastery_path_id")
        )
        mastery_binding = None
        if workspace_mode == WORKSPACE_MODE_MASTERY:
            from deeptutor.learning.identity import resolve_mastery_path_binding

            mastery_binding = resolve_mastery_path_binding(
                configured_path_id=configured_mastery_path_id,
                book_references=payload.get("book_references", []),
                session_id=session["id"],
            )
            mastery_path_id = mastery_binding.path_id
            await self._validate_mastery_session_topic(
                session_id=session["id"],
                requested_path_id=mastery_path_id,
                remembered_path_id=_mastery_path_id(preferences.get("mastery_path_id")),
            )
        else:
            mastery_path_id = configured_mastery_path_id
        mastery_lease_managed = bool(
            mastery_binding is not None and _mastery_loop_managed(workspace_mode, capability)
        )
        # What this conversation is for — designing the outline, learning, or
        # reviewing. Durable session state like the path id, but *mutable*:
        # the tutor may change it mid-turn with ``mastery_mode`` and the
        # learner may change it from the header, so the value a turn starts
        # with is only where it starts.

        # ``or``, not "is the key present": the client writes this key on every
        # turn and leaves it null whenever it does not happen to hold the mode
        # in memory (a reload, a session loaded from the server before its
        # preference came back). Reading a null as "the client said none" threw
        # away the mode the conversation was actually in — so the tutor was
        # told it was studying while the learner watched the outline mode
        # highlighted above the transcript, and never switched because it
        # believed it already had.
        raw_mastery_mode = payload.get("mastery_session_mode") or preferences.get(
            "mastery_session_mode"
        )
        # ``enforced_mode`` rather than ``normalize_mode``: a conversation that
        # never recorded a mode must stay unrecorded all the way down to the
        # tools, which read the absence as "enforce nothing".
        mastery_session_mode = None
        if raw_mastery_mode:
            from deeptutor.modules.catalog import require_module

            require_module("mastery")
            from deeptutor.capabilities.mastery.mode import enforced_mode

            mastery_session_mode = enforced_mode(raw_mastery_mode)
        payload = {
            **payload,
            "mastery_path_id": mastery_path_id,
            "mastery_path_lease_managed": mastery_lease_managed,
            "mastery_session_mode": mastery_session_mode,
        }
        # Persona is a session-level preference (mirrors llm_selection): an
        # explicit ``persona`` key in the payload — including an empty string,
        # which means "Default" / no persona — wins and is persisted below.
        # A course default is filled above only when that key was absent; with
        # neither, the session's stored preference survives reloads.
        persona_pref = str(
            (payload.get("persona") if "persona" in payload else preferences.get("persona")) or ""
        ).strip()
        payload = {**payload, "persona": persona_pref}
        # Which skills and MCP servers this conversation narrowed itself to,
        # resolved the same way as persona and the KB scope: an explicit key in
        # the payload wins and is persisted below (an explicit empty list means
        # "back to everything the workspace allows"), an absent key keeps what
        # the conversation already chose so a reload does not widen its reach.
        skills_explicit = "skills" in payload
        mcp_explicit = "mcp" in payload
        selected_skills = list(
            (payload.get("skills") if skills_explicit else preferences.get("skills")) or []
        )
        selected_mcp = list((payload.get("mcp") if mcp_explicit else preferences.get("mcp")) or [])
        payload = {**payload, "skills": selected_skills, "mcp": selected_mcp}
        raw_llm_selection = payload.get("llm_selection")
        if raw_llm_selection is None:
            raw_llm_selection = preferences.get("llm_selection")
        try:
            llm_selection = _llm_selection_dict(raw_llm_selection)
        except ValueError as exc:
            raise RuntimeError(str(exc)) from exc
        if llm_selection:
            try:
                from deeptutor.multi_user.model_access import apply_allowed_llm_selection

                llm_selection = apply_allowed_llm_selection(llm_selection) or {}
            except PermissionError as exc:
                raise RuntimeError(str(exc)) from exc
        else:
            # Non-admin users MUST end up with a concrete llm_selection so we
            # never silently fall through to the global LLM client (which is
            # configured from admin runtime settings). Admin keeps the existing behavior
            # (None llm_selection → default config from admin scope).
            from deeptutor.multi_user.context import get_current_user
            from deeptutor.multi_user.model_access import (
                has_capability_access,
                redacted_model_access,
            )

            current_user = get_current_user()
            if not current_user.is_admin:
                # Single gate, shared with the frontend lock and any HTTP
                # surface: no usable LLM grant → a clear terminal error here
                # instead of a silent fall-through to the global client.
                if not has_capability_access("llm"):
                    raise RuntimeError(
                        "No LLM model is assigned to your account. Please contact an administrator."
                    )
                # Pin the first granted-and-available model as the selection.
                assigned_llms = [
                    item
                    for item in redacted_model_access(current_user.id).get("llm", [])
                    if item.get("available")
                ]
                llm_selection = {
                    "profile_id": assigned_llms[0].get("profile_id"),
                    "model_id": assigned_llms[0].get("model_id"),
                }
        if llm_selection:
            from deeptutor.multi_user.personal_models import merge_personal_llm_profiles
            from deeptutor.services.config import get_model_catalog_service
            from deeptutor.services.model_selection import (
                LLMSelection,
                apply_llm_selection_to_catalog,
            )

            try:
                # Personal (owner-bound) profiles live in the user's own
                # catalog, so validating against the shared one alone would
                # reject a Codex model the user signed in for themselves —
                # the same merge the resolution path performs (#781).
                apply_llm_selection_to_catalog(
                    merge_personal_llm_profiles(get_model_catalog_service().load()),
                    LLMSelection.from_payload(llm_selection),
                )
            except ValueError as exc:
                raise RuntimeError(str(exc)) from exc
        # If the caller didn't pin a per-turn tool list (e.g. non-web
        # channels or the new web UI which sources tools from
        # /settings/tools), back-fill from the user's saved toggleable-tool
        # preference so the chat pipeline sees the same set the user picked
        # in Settings. Callers that explicitly pass ``tools`` (including
        # an empty list) keep their value untouched.
        if payload.get("tools") is None:
            try:
                from deeptutor.services.settings.interface_settings import (
                    get_enabled_optional_tools,
                )

                payload = {**payload, "tools": list(get_enabled_optional_tools())}
            except Exception:
                payload = {**payload, "tools": []}
        # Admin-imposed per-user tool whitelist (grant v2). Sits after the
        # back-fill so explicit caller lists and settings defaults pass the
        # same gate; this is the single enforcement point for every
        # capability's turn.
        from deeptutor.multi_user.tool_access import allowed_optional_tools

        allowed_tools = allowed_optional_tools()
        if allowed_tools is not None:
            payload = {
                **payload,
                "tools": [t for t in (payload.get("tools") or []) if t in allowed_tools],
            }
        if capability_route is not None and capability_route.auto_routed:
            from deeptutor.runtime.registry.capability_registry import (
                get_capability_registry,
            )

            routed_capability = get_capability_registry().get(capability_route.capability)
            if routed_capability is not None:
                allowed_by_manifest = set(routed_capability.manifest.tools_used)
                payload = {
                    **payload,
                    "tools": [
                        tool for tool in (payload.get("tools") or []) if tool in allowed_by_manifest
                    ],
                }
        payload = {**payload, "llm_selection": llm_selection}
        # Task board module was removed in Stage 1; linked_task_ids is accepted as a no-op for wire compatibility.
        _ = linked_task_ids
        preference_update: dict[str, Any] = {
            # Auto-routing is a one-turn execution choice; keep the durable
            # preference on what the caller explicitly selected.
            "capability": requested_capability,
            "tools": list(payload.get("tools") or []),
            "knowledge_bases": list(payload.get("knowledge_bases") or []),
            "language": account_language,
            # Who this conversation is handed to; "" when DeepTutor answers.
            # The client restates it every turn, so the last one is current.
            "answer_by": str(payload.get("answer_by") or ""),
        }
        if payload.get("capability_once"):
            # One turn in another mode; the conversation keeps its own.
            preference_update.pop("capability")
        if "reply_language_override" in payload:
            preference_update["reply_language_override"] = reply_language_override
        if content_workspace_enabled and "workspace_id" not in preferences:
            preference_update["workspace_id"] = content_workspace_id or None
        # Missing legacy chat fields should not manufacture an empty stored
        # preference. Explicit empties still clear a workspace, while a
        # non-empty legacy capability is persisted as part of migration.
        if workspace_mode_explicit or workspace_mode:
            preference_update["workspace_mode"] = workspace_mode
        if course_id_explicit:
            preference_update["course_id"] = requested_course_id

        if payload.get("note_document_id"):
            preference_update["note_document_id"] = payload["note_document_id"]

        raw_selection_context = payload.get("selection_tutor_context")
        if isinstance(raw_selection_context, dict):
            selection_tutor_context = _extract_side_chat_context(
                {"selection_tutor_context": dict(raw_selection_context)}
            )
            if selection_tutor_context is None:
                raise RuntimeError(
                    "A Little Tutor thread needs selected text or the conversation it is about"
                )
            try:
                if selection_tutor_context.get("selected_text"):
                    resolved_selection_context = await _resolve_side_chat_context(
                        self.store,
                        selection_tutor_context,
                    )
                else:
                    parent_id = str(selection_tutor_context.get("parent_session_id") or "").strip()
                    if not parent_id:
                        raise ValueError("Could not read the conversation this side chat is about")
                    get_session = getattr(self.store, "get_session", None)
                    if callable(get_session):
                        try:
                            parent_row = await get_session(parent_id)
                        except Exception:
                            raise ValueError(
                                "Could not read the conversation this side chat is about"
                            ) from None
                        if parent_row is None:
                            raise ValueError(
                                "Could not read the conversation this side chat is about"
                            )
                    else:
                        try:
                            await self.store.get_messages_for_context(parent_id, None)
                        except Exception:
                            raise ValueError(
                                "Could not read the conversation this side chat is about"
                            ) from None
                    resolved_selection_context = dict(selection_tutor_context)
            except ValueError as exc:
                raise RuntimeError(str(exc)) from exc
            # The executor resolves again when the turn runs; a side chat's
            # transcript is that resolution's output, not part of the request.
            selection_tutor_context = {
                key: value
                for key, value in resolved_selection_context.items()
                if key != "conversation_messages"
            }
            payload["selection_tutor_context"] = selection_tutor_context
            parent_session_id = str(selection_tutor_context.get("parent_session_id") or "").strip()
            if parent_session_id == session["id"]:
                raise RuntimeError("A selection tutor session cannot parent itself")
            if parent_session_id:
                quoted_message_id = selection_tutor_context.get("quoted_message_id")
                if quoted_message_id is not None:
                    source_role = await parent_message_role(
                        self.store, parent_session_id, quoted_message_id
                    )
                    if source_role is None:
                        # A deleted or foreign message must not become an
                        # invisible anchor; treat it as an explicit detach.
                        logger.warning(
                            "side chat quoted message %s is not in parent %s",
                            quoted_message_id,
                            parent_session_id,
                        )
                        selection_tutor_context["quoted_message_id"] = None
                        selection_tutor_context.pop("source_message_role", None)
                    else:
                        selection_tutor_context["source_message_role"] = source_role
                elif (
                    "quoted_message_id" not in selection_tutor_context
                    and selection_tutor_context.get("selected_text")
                ):
                    # Legacy selection clients persisted the branch tip as an
                    # anchor; keep it only when it is really a parent message.
                    legacy_source = selection_tutor_context.get("source_message_id")
                    if (
                        legacy_source is not None
                        and await parent_message_role(self.store, parent_session_id, legacy_source)
                        is None
                    ):
                        selection_tutor_context.pop("source_message_id", None)
                from deeptutor.services.session.organization import (
                    validate_parent_assignment,
                )

                try:
                    parent_session = await validate_parent_assignment(
                        self.store,
                        session_id=session["id"],
                        parent_session_id=parent_session_id,
                    )
                except (LookupError, ValueError) as exc:
                    raise RuntimeError(str(exc)) from exc
                parent_preferences = parent_session.get("preferences") or {}
                if "workspace_id" in parent_preferences:
                    inherited_id = str(parent_preferences.get("workspace_id") or "")
                    preference_update["workspace_id"] = inherited_id or None
                    workspace_service = get_content_workspace_service()
                    inherited_binding = (
                        workspace_service.validate_chat_binding(inherited_id, existing=True)
                        if inherited_id
                        else workspace_service.session_binding(parent_session_id)
                    )
                    payload["_content_workspace_id"] = inherited_binding.workspace_id
                    payload["_workspace_instructions"] = workspace_service.workspace_instructions(
                        inherited_binding.workspace_id
                    )
                preference_update.update(
                    {
                        "parent_session_id": parent_session_id,
                        "session_kind": "selection_tutor",
                        "course_id": str(parent_preferences.get("course_id") or ""),
                        "side_chat_group_id": str(payload.get("partner_discussion_group_id") or ""),
                        **_tutor_thread_preferences(selection_tutor_context),
                    }
                )
        if llm_selection:
            preference_update["llm_selection"] = llm_selection
        if persona_explicit:
            # Persist explicit set AND explicit clear ("" = back to Default).
            preference_update["persona"] = persona_pref
        if "create_target" in payload:
            # Same explicit-set-and-explicit-clear shape as persona: the web
            # client sends create_target on every turn, so its presence alone
            # (including an empty/null clear) is what makes it durable.
            preference_update["create_target"] = payload.get("create_target") or ""
        if skills_explicit:
            preference_update["skills"] = selected_skills
        if mcp_explicit:
            preference_update["mcp"] = selected_mcp
        from .resource_reuse import apply_resource_reuse

        apply_resource_reuse(preference_update, resource_reuse, persistent_kbs)
        if mastery_path_explicit or mastery_binding is not None:
            # Mastery turns persist their fully resolved path so a later turn
            # cannot silently fall back to a different aggregate.
            preference_update["mastery_path_id"] = mastery_path_id
            # …and what the conversation is for, which is decided when it is
            # opened and must survive every later turn that does not restate it.
            if mastery_session_mode:
                preference_update["mastery_session_mode"] = mastery_session_mode
        if workspace_mode == WORKSPACE_MODE_READING and (
            reading_workspace_id or reading_material_id
        ):
            preference_update.update(
                {
                    "session_kind": "immersive_reading",
                    **(
                        {"reading_workspace_id": reading_workspace_id}
                        if reading_workspace_id
                        else {}
                    ),
                    "reading_material_id": reading_material_id,
                }
            )
            vp_for_pref = payload.get("reading_viewport")
            if isinstance(vp_for_pref, dict) and (
                vp_for_pref.get("locator") is not None or vp_for_pref.get("page") is not None
            ):
                preference_update["last_reading_viewport"] = dict(vp_for_pref)
        elif (
            workspace_mode_explicit
            and not workspace_mode
            and preferences.get("session_kind") == "immersive_reading"
        ):
            preference_update.update(
                {
                    "session_kind": "chat",
                    "reading_workspace_id": "",
                    "reading_material_id": "",
                }
            )
        # L1 runs *after* ``preference_update`` on purpose: the book inherited
        # from the reading context belongs to this turn, not to the
        # conversation's stored selection. Persisting it would turn the
        # inheritance into a manual mount the learner never made — and would
        # then fight the dismissal flag.
        payload = await self._inherit_reading_knowledge_base(
            payload, session=session, preferences=preferences
        )
        # L2 sits below L1: a reader conversation never gets the workspace
        # default substituted for the book it has open (the reading link check
        # lives inside the method).
        payload = await self._apply_default_knowledge_base(
            payload, session=session, preferences=preferences
        )
        lease = None
        turn_id = f"turn_{int(time.time() * 1000)}_{uuid.uuid4().hex[:10]}"
        if self.coordinator is not None:
            lease = await self._acquire_turn_after_terminal_cleanup(turn_id, session["id"])
            if lease is None:
                raise RuntimeError("Session already has an active or recovering turn")
        execution: _TurnExecution | None = None
        starting_id: str | None = None
        starting_path = ""
        try:
            # Admission may have waited for terminal cleanup. Recheck update
            # shutdown fencing before committing the new turn.
            await self._ensure_accepting_turns()
            if not payload.get("preserve_session_preferences"):
                await self.store.update_session_preferences(session["id"], preference_update)
            elif persist_llm_selection_only and preference_update.get("llm_selection"):
                # A recovered turn keeps the failed turn's context, but the model
                # it ran with is the one the user selected now. Persist just
                # that, so the choice survives a reload, and leave the failed
                # turn's other preferences where they are (#2105).
                await self.store.update_session_preferences(
                    session["id"],
                    {"llm_selection": preference_update["llm_selection"]},
                )
            video_task = (payload.get("config") or {}).get("video_study_task")
            submission_kwargs = {}
            if (
                payload.get("client_submission_id")
                and (payload.get("persist_user_message", True) or payload.get("regenerate"))
                and callable(getattr(self.store, "reserve_submission", None))
            ):
                submission_kwargs["submission_id"] = payload["client_submission_id"]
                if video_task in ("points", "article"):
                    # Re-delivery after Stop is an observation, not a second paid attempt.
                    submission_kwargs["retry_terminal"] = False
            # Know the candidate id even if cancellation lands after COMMIT
            # but before begin_turn can return its row. Never own a replay.
            starting_id = lease.turn_id if lease is not None else turn_id
            turn = await self.store.begin_turn(
                session["id"],
                capability=capability,
                turn_id=starting_id,
                owner_id=lease.owner_id if lease is not None else "",
                fencing_token=lease.fencing_token if lease is not None else 0,
                **submission_kwargs,
            )
            if turn.pop(SUBMISSION_REPLAY_FIELD, False):
                starting_id = None
                if lease is not None and self.coordinator is not None:
                    await self.coordinator.release_turn(lease)
                return session, turn
            user_message_id = turn.pop(SUBMISSION_USER_FIELD, None)
            prior_assistant_id = turn.pop(SUBMISSION_ASSISTANT_FIELD, None)
            prior_turn_id = turn.pop(SUBMISSION_PREVIOUS_TURN_FIELD, None)
            if user_message_id is not None:
                payload = {
                    **payload,
                    "persist_user_message": False,
                    "regenerate": True,
                    "regenerated_from_message_id": user_message_id,
                    "superseded_turn_id": prior_turn_id,
                }
                if replace_assistant_message_id is None:
                    replace_assistant_message_id = prior_assistant_id
            execution = _TurnExecution(
                turn_id=turn["id"],
                session_id=session["id"],
                capability=capability,
                payload=dict(payload),
                lease=lease,
            )
            # Publish an ownership marker before trying to recover another path
            # lease. Two start_turn calls can otherwise interleave after the first
            # turn row is created but before its task is registered, causing the
            # second caller to misclassify that healthy turn as a restart orphan.
            async with self._lock:
                update_blocked = self._turns_blocked_for_update_locked()
                if not update_blocked:
                    self._executions[turn["id"]] = execution
            if update_blocked:
                raise RuntimeError(
                    "DeepTutor is preparing an update; try again after it reconnects"
                )
            if mastery_binding is not None and mastery_lease_managed:
                starting_path = mastery_binding.path_id
                await self._acquire_mastery_path_lease(
                    path_id=mastery_binding.path_id,
                    session_id=session["id"],
                    turn_id=turn["id"],
                    owns_path=mastery_binding.owned_by_session,
                )
                card_answer = payload.get("mastery_answer") or {}
                if isinstance(card_answer, dict) and card_answer.get("question_id"):
                    # Commit before the loop starts so the tutor's first
                    # mastery_status already reports this answer.
                    await self._commit_mastery_card_answer(
                        path_id=mastery_binding.path_id,
                        session_id=session["id"],
                        turn_id=turn["id"],
                        question_id=str(card_answer.get("question_id") or ""),
                        answer=str(card_answer.get("text") or ""),
                        **(
                            {"answers": card_answer["answers"]}
                            if card_answer.get("answers") is not None
                            else {}
                        ),
                    )
                persisted_turn = await self.store.get_turn(turn["id"])
                if persisted_turn is None or persisted_turn.get("status") != "running":
                    # An administrative reset/delete can cancel the placeholder
                    # while lease acquisition is in flight. Never launch a task
                    # after that cancellation has already become durable.
                    raise RuntimeError("Mastery turn was cancelled while starting")
            from deeptutor.services.llm.turn_performance import capture_turn_budget

            await asyncio.to_thread(capture_turn_budget, session["id"], turn["id"])
            session_metadata: dict[str, Any] = {
                "session_id": session["id"],
                "turn_id": turn["id"],
                # Private journal marker. Regenerations have no user row and a
                # shutdown may predate it. Strip this at the subscription boundary.
                "_reply_language": payload["language"],
            }
            if video_task in ("points", "article"):
                # This admission event is durable before the execution task starts. An
                # immediate cancellation can precede persistence of the user message.
                session_metadata["video_study_source"] = {
                    "readingMaterialId": payload.get("reading_material_id"),
                    "readingMaterialRevision": payload.get("reading_material_revision"),
                    "readingWorkspaceId": payload.get("reading_workspace_id"),
                    "config": {"video_study_task": video_task},
                }
            regenerated_from = payload.get("regenerated_from_message_id")
            if regenerated_from is not None:
                session_metadata["regenerated_from_message_id"] = regenerated_from
            superseded_turn_id = payload.get("superseded_turn_id")
            if superseded_turn_id:
                session_metadata["superseded_turn_id"] = str(superseded_turn_id)
            if payload.get("regenerate"):
                session_metadata["regenerate"] = True
            if capability_route is not None:
                session_metadata["capability_route"] = capability_route.as_metadata()
            initial_mastery_title = ""
            previous_title = str(session.get("title") or "").strip()
            untitled = previous_title in ("", "New conversation")
            followup = payload.get("followup_question_context")
            if not mastery_view_kc_id and isinstance(followup, dict):
                if followup.get("question_type") == "step_scaffold":
                    mastery_view_kc_id = str(followup.get("atlas_kc_id") or "").strip()
            if mastery_path_id and (untitled or mastery_view_kc_id):

                def _derive_mastery_session_title() -> str:
                    from deeptutor.learning import policy as learning_policy
                    from deeptutor.learning.storage import LearningStore

                    progress = LearningStore().load(mastery_path_id)
                    if progress is None:
                        return ""
                    topic_name = learning_policy.path_display_name(progress).strip()
                    point, _, _ = learning_policy.find_knowledge_point(progress, mastery_view_kc_id)
                    if point is not None:
                        obj_name = point.name.strip()
                    elif untitled:
                        nxt = learning_policy.next_objective(progress)
                        obj_name = str(nxt.knowledge_point_name or nxt.module_name or "").strip()
                    else:
                        return ""
                    return " · ".join(filter(None, (topic_name, obj_name)))[:80]

                # Naming cannot reject an otherwise admitted turn. Only the course
                # supplies display text, never the caller's question or title.
                with contextlib.suppress(Exception):
                    candidate = await asyncio.to_thread(_derive_mastery_session_title)
                    if candidate and candidate != previous_title:
                        if untitled:
                            renamed = await self.store.update_session_title(
                                session["id"], candidate, only_if_untitled=True
                            )
                        else:
                            renamed = await self.store.refresh_mastery_title(
                                session["id"], previous_title, candidate
                            )
                        if renamed:
                            initial_mastery_title = candidate
                            session["title"] = candidate
                            session_metadata["title"] = candidate
            await self._publish_live_event(
                execution,
                StreamEvent(
                    type=StreamEventType.SESSION,
                    source="turn_runtime",
                    metadata=session_metadata,
                ),
            )
            if initial_mastery_title:
                await self._publish_live_event(
                    execution,
                    StreamEvent(
                        type=StreamEventType.SESSION_META,
                        source="turn_runtime",
                        stage="title",
                        metadata={
                            "session_id": session["id"],
                            "title": initial_mastery_title,
                        },
                    ),
                )
            # Regenerate must remove the old answer before the new task reads
            # conversation history. Do it only after the new turn has passed
            # admission (including workspace, capability, and model access),
            # while no execution task has been scheduled yet. A rejected replay
            # must leave the original assistant row and its id intact.
            if replace_assistant_message_id is not None:
                if not await self.store.delete_message(replace_assistant_message_id):
                    raise RuntimeError("Unable to replace the previous assistant message")
            async with self._lock:
                from deeptutor.services.workspace.activity import acquire_activity

                activity = acquire_activity()
                runner = self._run_turn(execution)
                try:
                    execution.task = asyncio.create_task(runner)
                except BaseException:
                    runner.close()
                    activity.close()
                    raise
                execution.task.add_done_callback(lambda _done: activity.close())
                if execution.lease is not None and self.coordinator is not None:
                    monitor = self._coordinate_execution(execution)
                    try:
                        execution.coordination_task = asyncio.create_task(monitor)
                    except BaseException:
                        monitor.close()
                        raise
        except BaseException as exc:
            # No await separates task creation and the handoff. Once scheduled,
            # _run_turn alone owns the row, subscribers and both leases.
            if execution is None or execution.task is None:
                await finish_admission_write(
                    self._abort_turn_start(starting_id, execution, lease, starting_path, exc)
                )
            raise
        return session, turn

    async def _abort_turn_start(
        self,
        turn_id: str | None,
        execution: _TurnExecution | None,
        lease: TurnLease | None,
        path_id: str,
        exc: BaseException,
    ) -> None:
        cancelled = isinstance(exc, asyncio.CancelledError)
        from deeptutor.services.llm.turn_errors import failure_text

        language = (execution.payload if execution else {}).get("language") or "en"
        try:
            if turn_id is not None:
                try:
                    await self.store.transition_turn(
                        turn_id,
                        "cancelled" if cancelled else "failed",
                        expected_status="running",
                        fencing_token=lease.fencing_token if lease is not None else 0,
                        error=""
                        if cancelled
                        else failure_text(language, {"error_code": "rejected"}),
                        failure_code="" if cancelled else "rejected",
                    )
                except Exception:
                    logger.exception("Could not terminate starting turn %s", turn_id)
            if execution is not None:
                if execution.flush_task is not None:
                    execution.flush_task.cancel()
                    with contextlib.suppress(asyncio.CancelledError, Exception):
                        await execution.flush_task
                async with self._lock:
                    if self._executions.get(execution.turn_id) is execution:
                        self._executions.pop(execution.turn_id)
                        for subscriber in execution.subscribers:
                            with contextlib.suppress(asyncio.QueueFull):
                                subscriber.queue.put_nowait(None)
            if path_id and turn_id:
                try:
                    from deeptutor.learning.storage import LearningStore

                    await asyncio.to_thread(
                        LearningStore().release_path_lease, path_id, turn_id=turn_id
                    )
                except Exception:
                    logger.exception("Could not release path lease for turn %s", turn_id)
        finally:
            if lease is not None and self.coordinator is not None:
                try:
                    await self.coordinator.release_turn(lease)
                except Exception:
                    logger.exception("Could not release admission lease for turn %s", turn_id)

    async def _inherit_reading_knowledge_base(
        self,
        payload: dict[str, Any],
        *,
        session: dict[str, Any],
        preferences: dict[str, Any],
    ) -> dict[str, Any]:
        """L1: carry the book the learner is reading into the turn.

        A conversation opened from the reader knows its material, and the
        material knows the knowledge base it was indexed into (the KB records
        the sha256 of every ingested file). When the turn mounts nothing, that
        book is attached here — read off the reading catalog, never inferred by
        the model, so the same question asked from the reader and from a bare
        new chat can no longer disagree.

        Deliberately narrow:

        * a mounted knowledge base always wins (``knowledge_bases`` empty only);
        * selection tutoring is skipped — its passage is its own ground truth;
        * a learner who dismisses the inherited book stays dismissed: the flag is
          persisted on the session, so no later turn re-attaches it.
        """
        if payload.get("knowledge_bases"):
            return payload
        if payload.get("selection_tutor_context"):
            return payload

        dismissed_now = _coerce_bool(payload.get("_reading_kb_inherit_dismissed"), False)
        if not dismissed_now:
            config = payload.get("config") if isinstance(payload.get("config"), dict) else {}
            dismissed_now = _coerce_bool(config.get("reading_kb_dismissed"), False)
        dismissed_before = _coerce_bool(preferences.get("reading_kb_inherit_dismissed"), False)
        if dismissed_before:
            return payload
        if dismissed_now:
            # Remember the decision, not just this turn: the composer sends the
            # flag once, and every later turn has to stay ungrounded.
            with contextlib.suppress(Exception):
                await self.store.update_session_preferences(
                    session["id"], {"reading_kb_inherit_dismissed": True}
                )
            return payload

        material_id = self._reading_material_for_turn(payload, preferences)
        if not material_id:
            from deeptutor.reading import kb_link as reading_kb_link

            material_id = await asyncio.to_thread(
                reading_kb_link.reading_material_for_session, str(session["id"])
            )
        if not material_id:
            return payload

        from deeptutor.reading import kb_link as reading_kb_link

        knowledge_base = await asyncio.to_thread(
            reading_kb_link.knowledge_base_for_material, material_id
        )
        if not knowledge_base:
            return payload
        return {
            **payload,
            "knowledge_bases": [knowledge_base],
            # Provenance for the prompt/UI: the turn is grounded by the book the
            # learner has open, not by a manual mount.
            "_inherited_knowledge_base": {
                "name": knowledge_base,
                "source": "reading_material",
                "material_id": material_id,
            },
        }

    async def _apply_default_knowledge_base(
        self,
        payload: dict[str, Any],
        *,
        session: dict[str, Any],
        preferences: dict[str, Any],
    ) -> dict[str, Any]:
        """L2: attach the workspace's default textbook when nothing else grounds.

        Priority is L1 (the book open in the reader) > L2 (workspace default) >
        L0 (the no-textbook guard). A reading conversation therefore never gets
        the default substituted for its own material: if the catalog says this
        conversation belongs to a reader, this method steps aside even when L1
        could not name a knowledge base.

        Everything is fail-closed: an unset, deleted, renamed or unindexed
        default resolves to ``None`` and the turn quietly falls back to L0.
        """
        if payload.get("knowledge_bases"):
            return payload
        if payload.get("selection_tutor_context"):
            return payload

        dismissed_now = _coerce_bool(payload.get("_default_kb_dismissed"), False)
        if not dismissed_now:
            config = payload.get("config") if isinstance(payload.get("config"), dict) else {}
            dismissed_now = _coerce_bool(config.get("default_kb_dismissed"), False)
        if _coerce_bool(preferences.get("default_kb_dismissed"), False):
            return payload
        if dismissed_now:
            # Same rule as L1: the decision outlives the turn.
            with contextlib.suppress(Exception):
                await self.store.update_session_preferences(
                    session["id"], {"default_kb_dismissed": True}
                )
            return payload

        material_id = self._reading_material_for_turn(payload, preferences)
        if not material_id:
            from deeptutor.reading import kb_link as reading_kb_link

            material_id = await asyncio.to_thread(
                reading_kb_link.reading_material_for_session, str(session["id"])
            )
        if material_id:
            return payload

        from deeptutor.knowledge.default_textbook import resolve_default_textbook_grounding

        grounding = await asyncio.to_thread(resolve_default_textbook_grounding)
        if not grounding:
            return payload
        knowledge_base = grounding.get("knowledge_base")
        default_material_id = grounding.get("material_id")
        updated = dict(payload)
        if knowledge_base:
            updated["knowledge_bases"] = [knowledge_base]
            updated["_inherited_knowledge_base"] = {
                "name": knowledge_base,
                "source": "workspace_default",
                **({"material_id": default_material_id} if default_material_id else {}),
            }
        if default_material_id and not updated.get("reading_material_id"):
            updated["reading_material_id"] = default_material_id
            updated["_inherited_reading_material"] = {
                "material_id": default_material_id,
                "source": "workspace_default",
            }
        return updated

    @staticmethod
    def _reading_material_for_turn(payload: dict[str, Any], preferences: dict[str, Any]) -> str:
        """The material this very turn names, before any catalog lookup."""
        explicit = str(payload.get("reading_material_id") or "").strip()
        if explicit:
            return explicit
        for reference in payload.get("reading_references") or []:
            if isinstance(reference, dict):
                material = str(reference.get("material_id") or "").strip()
                if material:
                    return material
        return str(preferences.get("reading_material_id") or "").strip()

    async def regenerate_last_turn(
        self,
        session_id: str,
        overrides: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """Re-run the prior user message in ``session_id``.

        Deletes the trailing assistant message (if any), then dispatches a new
        turn with ``persist_user_message=False`` and ``regenerate=True`` so
        the runtime knows not to duplicate the user row or refresh long-term
        memory a second time. The original user message stays in place.

        ``overrides.replay_snapshot`` opts into restoring the saved per-turn
        request for a persisted failed-turn Resend. Without it, Regenerate
        retains its session-preference behavior. Explicit overrides win over
        saved fields, including empty lists and strings.
        """
        session_id = str(session_id or "").strip()
        if not session_id:
            raise RuntimeError("nothing_to_regenerate")

        session = await self.store.get_session(session_id)
        if session is None:
            raise RuntimeError("nothing_to_regenerate")

        active = await self.store.get_active_turn(session_id)
        if active is not None:
            raise RuntimeError("regenerate_busy")

        last_user = await self.store.get_last_message(session_id, role="user")
        if last_user is None:
            raise RuntimeError("nothing_to_regenerate")

        last_message = await self.store.get_last_message(session_id)
        previous_turn_id: str | None = None
        if last_message is not None and last_message.get("role") == "assistant":
            for event in last_message.get("events") or []:
                turn_id = str((event or {}).get("turn_id") or "")
                if turn_id:
                    previous_turn_id = turn_id
                    break

        preferences = session.get("preferences") or {}
        overrides = dict(overrides or {})
        replay_snapshot = overrides.pop("replay_snapshot", False) is True
        snapshot = {}
        metadata = last_user.get("metadata") or {}
        if isinstance(metadata, dict):
            candidate = metadata.get("request_snapshot") or metadata.get("requestSnapshot")
            if isinstance(candidate, dict):
                snapshot = candidate

        capability = str(
            overrides.get("capability")
            or last_user.get("capability")
            or preferences.get("capability")
            or "chat"
        )
        tools = list(
            overrides.get("tools")
            if overrides.get("tools") is not None
            else preferences.get("tools") or []
        )
        knowledge_bases = list(
            overrides.get("knowledge_bases")
            if overrides.get("knowledge_bases") is not None
            else preferences.get("knowledge_bases") or []
        )
        skills = list(
            overrides.get("skills")
            if overrides.get("skills") is not None
            else preferences.get("skills") or []
        )
        mcp = list(
            overrides.get("mcp")
            if overrides.get("mcp") is not None
            else preferences.get("mcp") or []
        )
        language = str(overrides.get("language") or preferences.get("language") or "en")

        config: dict[str, Any] = dict(overrides.get("config") or {})
        strict_override = overrides.get("strict_answer_review")
        if strict_override is not None:
            if _coerce_bool(strict_override, False):
                config["strict_answer_review"] = True
        elif snapshot.get("strictAnswerReview") is True:
            config.setdefault("strict_answer_review", True)
        data_saver_override = overrides.get("data_saver_mode")
        if data_saver_override is not None:
            config["data_saver_mode"] = _coerce_bool(data_saver_override, False)
        elif snapshot.get("dataSaverMode") is True:
            config.setdefault("data_saver_mode", True)
        consultation_fields = {}
        snapshot_config = snapshot.get("config") or {}
        for field, snapshot_key in (
            ("consult_partner_id", "consultPartnerId"),
            ("partner_discussion_group_id", "partnerDiscussionGroupId"),
            ("answer_by", "answerBy"),
        ):
            consultation_fields[field] = (
                overrides[field]
                if field in overrides
                else config.get(field, snapshot.get(snapshot_key, snapshot_config.get(field)))
            )

        llm_selection = (
            overrides.get("llm_selection")
            if overrides.get("llm_selection") is not None
            else snapshot.get("llmSelection") or preferences.get("llm_selection")
        )
        mastery_path_id = _mastery_path_id(
            overrides.get("mastery_path_id")
            if "mastery_path_id" in overrides
            else snapshot.get("masteryPathId") or preferences.get("mastery_path_id")
        )
        workspace_mode = _workspace_mode(
            overrides.get("workspace_mode")
            if "workspace_mode" in overrides
            else snapshot.get("workspaceMode") or preferences.get("workspace_mode"),
            capability=capability,
        )

        payload: dict[str, Any] = {
            "session_id": session_id,
            "capability": capability,
            # A turn asked in another mode once (a reading "Quiz me") is
            # regenerated in it once, too — not adopted as the chat's mode.
            "capability_once": "capability" not in overrides
            and snapshot.get("capabilityOnce") is True,
            "workspace_mode": workspace_mode,
            "content": str(last_user.get("content", "") or ""),
            "tools": tools,
            "knowledge_bases": knowledge_bases,
            "skills": skills,
            "mcp": mcp,
            "language": language,
            "attachments": [
                {
                    key: att.get(key)
                    for key in ("type", "url", "base64", "filename", "mime_type", "id")
                    if isinstance(att, dict) and key in att
                }
                for att in (last_user.get("attachments") or [])
                if isinstance(att, dict)
            ],
            # The persisted message-row attachments carry upload-time extras
            # (``id``, ``extracted_text``, ``extracted_chars``) that the wire
            # contract ``OutgoingAttachment`` forbids; project to the allowed
            # fields so start_turn's TurnRequest validation passes on retry
            # (#1484 — otherwise the WS closed with no terminal event and the
            # UI hung on "Thinking..." forever).
            "notebook_references": list(
                overrides.get("notebook_references")
                if overrides.get("notebook_references") is not None
                else preferences.get("notebook_references") or []
            ),
            "history_references": list(
                overrides.get("history_references")
                if overrides.get("history_references") is not None
                else preferences.get("history_references") or []
            ),
            "partner_group_references": _partner_group_references(
                overrides.get("partner_group_references")
                if overrides.get("partner_group_references") is not None
                else snapshot.get("partnerGroupReferences")
                or preferences.get("partner_group_references")
                or []
            ),
            "book_references": list(
                overrides.get("book_references")
                if overrides.get("book_references") is not None
                else snapshot.get("bookReferences") or []
            ),
            "reading_references": _reading_references(
                overrides.get("reading_references")
                if "reading_references" in overrides
                else snapshot.get("readingReferences")
            ),
            "mastery_path_id": mastery_path_id,
            # A regenerate must run as the same kind of conversation the turn
            # originally ran as, or it would be handed a different tool surface
            # than the answer it is replacing.
            "mastery_session_mode": (
                overrides.get("mastery_session_mode")
                if "mastery_session_mode" in overrides
                else preferences.get("mastery_session_mode")
            ),
            # The create-mode chip is a durable session preference like
            # persona, but — unlike persona — ordinary chat turns always send
            # it explicitly, so an un-set key here would read as "leave it to
            # start_turn's own fallback" and silently drop it. Restore it
            # explicitly so a plain Regenerate keeps authoring the same draft.
            "create_target": (
                overrides.get("create_target")
                if "create_target" in overrides
                else snapshot.get("createTarget") or preferences.get("create_target")
            )
            or None,
            # Recovered from the original turn's snapshot so the regenerate runs
            # against the same document. An explicit override wins (the reader
            # may have moved on). Only an explicit exercise action is bound
            # to a saved selection. Ordinary reading keeps the current view.
            "note_document_id": (
                overrides.get("note_document_id")
                if "note_document_id" in overrides
                else snapshot.get("noteDocumentId") or preferences.get("note_document_id")
            )
            or None,
            "note_generation": _note_generation(
                overrides.get("note_generation")
                if "note_generation" in overrides
                else snapshot.get("noteGeneration")
            ),
            "reading_material_id": _reading_material_id(
                overrides.get("reading_material_id")
                if "reading_material_id" in overrides
                else snapshot.get("readingMaterialId")
            ),
            "reading_material_revision": _reading_material_revision(
                overrides.get("reading_material_revision")
                if "reading_material_revision" in overrides
                else snapshot.get("readingMaterialRevision")
            ),
            "reading_workspace_id": _reading_workspace_id(
                overrides.get("reading_workspace_id")
                if "reading_workspace_id" in overrides
                else snapshot.get("readingWorkspaceId") or preferences.get("reading_workspace_id")
            ),
            "timed_media_id": _timed_media_id(
                overrides.get("timed_media_id")
                if "timed_media_id" in overrides
                else snapshot.get("timedMediaId")
            ),
            "config": config,
            **consultation_fields,
            "persist_user_message": False,
            "regenerate": True,
            "regenerated_from_message_id": last_user["id"],
        }
        if previous_turn_id:
            payload["superseded_turn_id"] = previous_turn_id
        # Regeneration may change the model, but keeps the learner's explicit
        # guidance choice. The current parent lock still wins at admission.
        guidance = overrides.get("guidance_policy", snapshot.get("guidancePolicy"))
        if guidance in ("strict_lock", "guided_flexible", "direct_walkthrough"):
            payload["guidance_policy"] = guidance
        if "reply_language_override" in overrides:
            payload["reply_language_override"] = overrides["reply_language_override"]
        if llm_selection:
            payload["llm_selection"] = llm_selection

        if replay_snapshot:
            payload["preserve_session_preferences"] = True
            # The ordinary Regenerate path intentionally uses current session
            # preferences for many fields. Resend instead repeats the failed
            # message's saved request. Keys absent from an older snapshot keep
            # the legacy fallback, while explicit overrides always take
            # precedence, even when they clear a field.
            for field, snapshot_key in _REPLAY_SNAPSHOT_FIELDS.items():
                if field in overrides:
                    payload[field] = overrides[field]
                elif snapshot_key in snapshot:
                    payload[field] = snapshot[snapshot_key]
            if (
                "reply_language_override" in overrides
                and overrides["reply_language_override"] is None
            ):
                # The saved language already includes a former fixed choice.
                # Explicitly clearing it restores the current default.
                payload["language"] = language
            if data_saver_override is not None:
                resolved_ds = _coerce_bool(data_saver_override, False)
                payload["data_saver_mode"] = resolved_ds
                if isinstance(payload.get("config"), dict):
                    payload["config"] = {**payload["config"], "data_saver_mode": resolved_ds}

        _restore_breakdown_evidence(payload, snapshot)
        # Validate the complete replay request before removing the answer it
        # supersedes. A malformed stored snapshot or override must leave the
        # visible conversation intact so the learner can retry safely.
        TurnRequest.model_validate(payload)
        replace_assistant_message_id = (
            last_message["id"]
            if last_message is not None and last_message.get("role") == "assistant"
            else None
        )
        # A Resend runs with the model the user has selected now, so that one
        # choice is written back to the conversation. The failed turn's other
        # preferences are not (#2105).
        if replace_assistant_message_id is None:
            return await self.start_turn(payload, persist_llm_selection_only=replay_snapshot)
        return await self.start_turn(
            payload,
            replace_assistant_message_id=replace_assistant_message_id,
            persist_llm_selection_only=replay_snapshot,
        )
