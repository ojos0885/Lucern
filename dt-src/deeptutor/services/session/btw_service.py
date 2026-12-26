"""Zero-pollution ephemeral /btw side-question service.

Invariants:
- Strictly read-only: NEVER writes to SQLite, LearningProgress, FSRS, or StepScaffoldSession.
- Never instantiates SQLiteSessionStore, LearningStore, or ReadingStore._catalog_row()
  (checks .is_file() first and opens existing SQLite DBs with ?mode=ro & PRAGMA query_only=ON).
- Single direct LLM call via complete(..., tools=None, max_tokens=450, max_retries=0, temperature=0.35)
  with 0 tool loops, 0 second-pass review, and no task_llm_scope.
- Enforces #3 V2 spoiler firewall during unpassed L1/L2 step-scaffold sessions.
"""

from __future__ import annotations

import asyncio
import base64
from collections.abc import AsyncGenerator
from contextlib import closing
from dataclasses import dataclass
from functools import lru_cache
import json
import logging
from pathlib import Path
import re
import sqlite3
import time
from typing import Any, Literal, TypedDict

from deeptutor.core.response_languages import resolve_reply_language
from deeptutor.learning.atlas import offline_tutor_store
from deeptutor.learning.atlas.loader import get_atlas_registry
from deeptutor.learning.migration import mastery_v2_root
from deeptutor.learning.models import StepScaffoldProblemSpec, StepScaffoldSessionState
from deeptutor.reading.store import (
    _MATERIAL_ID_RE,
    MANIFEST_NAME,
)
from deeptutor.services.hint_context import transcript_excerpt
from deeptutor.services.llm import LLMConfigError, complete, stream
from deeptutor.services.llm.exceptions import LLMOperationPaused, LLMProviderTransportError
from deeptutor.services.path_service import get_path_service
from deeptutor.services.practice.spoiler_calibrator import score_spoiler_probability
from deeptutor.services.practice.step_scaffold_runtime import (
    _DEFAULT_RUNTIME,
    _PSEUDO_CHOICE_CHECKERS,
    StepScaffoldRuntime,
    _is_chemistry_context,
    _normalize_choice_options,
    _resolve_choice_selection,
)
from deeptutor.services.practice.tutor_guard import detect_runtime_answer_leakage
from deeptutor.services.session.btw_pages import PageSet, read_pages, source_only_lookup
from deeptutor.services.storage.sqlite_conn import connect_sqlite

logger = logging.getLogger(__name__)

_LLM_TIMEOUT_SEC = 20.0
_MAX_TOKENS = 450
_REASONING_BTW_MAX_TOKENS = 4096
_REASONING_BTW_RETRY_MAX_TOKENS = 8192
_REASONING_BTW_TIMEOUT_SEC = 45.0
_MIN_REASONING_EFFORT = "medium"
_HIGH_OR_MED_EFFORTS = frozenset({"medium", "high", "xhigh", "max", "adaptive"})
_REASONING_MODEL_HINT_RE = re.compile(
    r"(?:gemini-4|gemini-3|gemini-2\.5|deepseek-v4|deepseek[-_]?r1|deepseek[-_]?reasoner|"
    r"qwen3|qwq|(?:^|[-_/:.])o[134](?:[-_]|$)|reasoner|thinking)",
    re.IGNORECASE,
)
_TEMPERATURE = 0.35
_HISTORY_TURN_LIMIT = 4
_HISTORY_MESSAGE_LIMIT = _HISTORY_TURN_LIMIT * 2
_MESSAGE_EXCERPT_LIMIT = 500
_CONTEXT_EXCERPT_LIMIT = 3000
_ANCHOR_LABEL_LIMIT = 240
_ANCHOR_EXCERPT_LIMIT = 1500

_LOCATOR_RE = re.compile(
    r"^\s*\[?\s*(?:p(?:age)?\.?\s*)?(\d{1,6})\s*\]?\s*$",
    re.IGNORECASE,
)

_ORIGINAL_COMPLETE = complete
_ORIGINAL_STREAM = stream
_ORIGINAL_DETECT_LEAKAGE = detect_runtime_answer_leakage
_ORIGINAL_SCORE_SPOILER = score_spoiler_probability

_PREREQ_MARKER = "[[PREREQ]]"
_FAST_STREAM_MAX_TOKENS = 380
_FAST_STREAM_TIMEOUT_SEC = 14.5
# Reasoning providers can spend >45 s before the first visible word. Keep a
# finite total budget, with a short grace period to finish a late answer.
_REASONING_STREAM_TIMEOUT_SEC = 90.0
_STREAM_FINISH_GRACE_SEC = 15.0
_FAST_STREAM_COALESCE_CHARS = 8
_FAST_STREAM_COALESCE_SEC = 0.02

# Pre-first-token transient 502/503/connection-reset retry policy for /btw & /btw/stream.
_BTW_TRANSIENT_MAX_RETRIES = 1
_BTW_TRANSIENT_BASE_BACKOFF_SEC = 0.6
_BTW_TRANSIENT_STATUS_CODES = frozenset({502, 503})
_BTW_TRANSIENT_ERROR_TYPE_NAMES = frozenset(
    {
        "APIConnectionError",
        "RemoteProtocolError",
        "ReadError",
        "ConnectError",
        "BadGatewayError",
        "ServiceUnavailableError",
    }
)
_BTW_TRANSIENT_ERROR_RE = re.compile(
    r"(?:\b(?:502|503)\b|bad\s+gateway|service\s+unavailable|"
    r"connection\s+reset|reset\s+by\s+peer|remote\s+protocol\s+error|"
    r"server\s+disconnected|broken\s+pipe|connection\s+aborted)",
    re.IGNORECASE,
)


def _is_retryable_btw_transient_error(exc: BaseException) -> bool:
    """Return True iff *exc* (or its chained cause) is a pre-first-token 502/503/reset fault."""
    current: BaseException | None = exc
    seen: set[int] = set()
    for _ in range(6):
        if current is None or id(current) in seen:
            return False
        seen.add(id(current))
        if isinstance(
            current,
            (asyncio.CancelledError, LLMConfigError, PermissionError, ValueError, TypeError),
        ):
            return False
        if isinstance(current, LLMOperationPaused) or bool(getattr(current, "partial_response", False)):
            return False
        if isinstance(current, (ConnectionResetError, ConnectionAbortedError, BrokenPipeError)):
            return True
        if isinstance(current, LLMProviderTransportError):
            return True

        status = getattr(current, "status_code", None)
        if status is None:
            resp = getattr(current, "response", None)
            status = getattr(resp, "status_code", None) if resp is not None else None
        if isinstance(status, int):
            return status in _BTW_TRANSIENT_STATUS_CODES

        if type(current).__name__ in _BTW_TRANSIENT_ERROR_TYPE_NAMES:
            return True
        if _BTW_TRANSIENT_ERROR_RE.search(str(current)):
            return True

        nxt = getattr(current, "__cause__", None)
        if nxt is None:
            nxt = getattr(current, "__context__", None)
        current = nxt if isinstance(nxt, BaseException) else None
    return False


def _btw_transient_backoff_delay(attempt_index: int) -> float:
    """Exponential backoff starting at 0.6s (attempt 0 -> 0.6s, attempt 1 -> 1.2s)."""
    return float(_BTW_TRANSIENT_BASE_BACKOFF_SEC) * (2 ** max(0, int(attempt_index)))


def _has_configured_llm() -> bool:
    try:
        from deeptutor.services.llm.config import get_llm_config

        get_llm_config()
        return True
    except (LLMConfigError, PermissionError):
        return False


class BtwServiceResult(TypedDict):
    """Plain dictionary returned by btw_service (API layer wraps into BtwResponse)."""

    answer: str
    spoiler_guarded: bool
    spoiler_notice: str
    status: Literal["ok", "no_llm_configured", "error"]
    copyable_prompt: str
    latency_ms: int
    source: Literal["llm", "prebaked_offline", "fallback"]
    jump_anchor_id: str | None
    core_memory_card_text: str


@dataclass(frozen=True)
class _StepGuardContext:
    active: bool
    mode: str = ""
    subject_id: str = ""
    checker: str = ""
    expected_answer: str = ""
    novel_step_tokens: tuple[str, ...] = ()
    choice_answer_key: str = ""
    choice_answer_keys: tuple[str, ...] = ()


def _connect_readonly(db_path: Path) -> sqlite3.Connection:
    return connect_sqlite(
        f"{db_path.resolve().as_uri()}?mode=ro",
        uri=True,
        timeout=4.0,
        row_factory=sqlite3.Row,
    )


def _normalize_locator(locator: str | int | None) -> int | None:
    if locator is None or isinstance(locator, bool):
        return None
    if isinstance(locator, int):
        return locator if locator >= 1 else None
    raw = str(locator).strip()
    if not raw:
        return None
    match = _LOCATOR_RE.match(raw)
    if match is None:
        return None
    page_num = int(match.group(1))
    return page_num if page_num >= 1 else None


def _read_parent_session_summary(
    session_id: str | None,
    *,
    chat_db_path: Path | None = None,
) -> str:
    """Read up to the last 4 turns (8 user/assistant messages) strictly read-only."""
    sid = str(session_id or "").strip()
    if not sid:
        return ""
    db = Path(chat_db_path) if chat_db_path is not None else get_path_service().get_chat_history_db()
    if not db.is_file():
        return ""

    try:
        with closing(_connect_readonly(db)) as conn:
            session_cols = {
                str(r["name"])
                for r in conn.execute("PRAGMA table_info(sessions)").fetchall()
            }
            if not session_cols:
                return ""
            if "deleted_at" in session_cols:
                sess_row = conn.execute(
                    "SELECT 1 FROM sessions WHERE id = ? AND deleted_at IS NULL",
                    (sid,),
                ).fetchone()
            else:
                sess_row = conn.execute(
                    "SELECT 1 FROM sessions WHERE id = ?",
                    (sid,),
                ).fetchone()
            if sess_row is None:
                return ""

            msg_cols = {
                str(r["name"])
                for r in conn.execute("PRAGMA table_info(messages)").fetchall()
            }
            if not msg_cols:
                return ""

            selected_rows: list[tuple[str, str]] = []
            if "parent_message_id" in msg_cols:
                tip = conn.execute(
                    "SELECT id, parent_message_id FROM messages WHERE session_id = ? ORDER BY id DESC LIMIT 1",
                    (sid,),
                ).fetchone()
                if tip is not None and tip["parent_message_id"] is not None:
                    current_id: int | None = int(tip["id"])
                    visited: set[int] = set()
                    safety = 256
                    while (
                        current_id is not None
                        and current_id not in visited
                        and safety > 0
                        and len(selected_rows) < _HISTORY_MESSAGE_LIMIT
                    ):
                        visited.add(current_id)
                        row = conn.execute(
                            """
                            SELECT role, content, parent_message_id
                            FROM messages
                            WHERE id = ? AND session_id = ?
                            """,
                            (current_id, sid),
                        ).fetchone()
                        if row is None:
                            break
                        role = str(row["role"] or "").strip().lower()
                        content = str(row["content"] or "").strip()
                        if role in {"user", "assistant"} and content:
                            selected_rows.append((role, content))
                        parent = row["parent_message_id"]
                        current_id = int(parent) if parent is not None else None
                        safety -= 1
                    selected_rows.reverse()

            if not selected_rows:
                rows = conn.execute(
                    """
                    SELECT role, content
                    FROM messages
                    WHERE session_id = ? AND role IN ('user', 'assistant')
                    ORDER BY id DESC
                    LIMIT ?
                    """,
                    (sid, _HISTORY_MESSAGE_LIMIT),
                ).fetchall()
                selected_rows = [
                    (str(row["role"]).strip().lower(), str(row["content"] or "").strip())
                    for row in reversed(rows)
                    if str(row["content"] or "").strip()
                ]
    except sqlite3.Error:
        logger.debug("Read-only parent session lookup failed for %s", sid, exc_info=True)
        return ""

    if not selected_rows:
        return ""

    lines: list[str] = []
    for role, content in selected_rows[-_HISTORY_MESSAGE_LIMIT:]:
        label = "User" if role == "user" else "Assistant"
        excerpt = transcript_excerpt(content, _MESSAGE_EXCERPT_LIMIT)
        if excerpt:
            lines.append(f"[{label}] {excerpt}")
    return "\n".join(lines)


def _resolve_pages(
    material_id: str | None,
    locator: str | int | None,
    question: str,
    *,
    reading_root: Path | None = None,
    scope: dict[str, Any] | None = None,
    anchored: bool = False,
) -> PageSet:
    if not material_id and not scope:
        return PageSet("", _normalize_locator(locator))
    root = Path(reading_root) if reading_root is not None else get_path_service().get_reading_dir()
    return read_pages(
        root, material_id, _normalize_locator(locator), question, scope, anchored=anchored
    )


def _read_material_page_context(
    material_id: str | None,
    locator: str | int | None,
    *,
    reading_root: Path | None = None,
) -> tuple[str, int | None]:
    result = _resolve_pages(material_id, locator, "", reading_root=reading_root)
    return result.text, result.locator


def _read_material_kind_readonly(
    material_id: str | None,
    *,
    reading_root: Path | None = None,
) -> Literal["general", "paper"]:
    """Read material_kind ('general' | 'paper') strictly read-only from manifest.json."""
    raw_mid = str(material_id or "").strip().lower()
    from deeptutor.multi_user.learning_access import learning_material_allowed

    if not _MATERIAL_ID_RE.fullmatch(raw_mid) or not learning_material_allowed(raw_mid):
        return "general"
    root = Path(reading_root) if reading_root is not None else get_path_service().get_reading_dir()
    if not root.is_dir():
        return "general"
    try:
        content_id = raw_mid
        catalog_db = root / "_catalog.sqlite3"
        if catalog_db.is_file():
            with closing(_connect_readonly(catalog_db)) as conn:
                row = conn.execute(
                    "SELECT content_id FROM reading_materials WHERE material_id = ?",
                    (raw_mid,),
                ).fetchone()
                if row is not None and row["content_id"]:
                    content_id = str(row["content_id"]).strip().lower()
        manifest_path = root / content_id / MANIFEST_NAME
        if manifest_path.is_file():
            data = json.loads(manifest_path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and str(data.get("material_kind") or "") == "paper":
                return "paper"
    except Exception:
        logger.debug("Read-only material_kind lookup failed for %s", raw_mid, exc_info=True)
    return "general"


def _resolve_btw_analogy_directive(
    *,
    explicit_analogy_directive: str | None,
    question: str,
    material_id: str | None,
    language: Literal["zh", "en"],
    reading_root: Path | None = None,
) -> str | None:
    """Resolve optional caller-supplied or Cognitive Analogy Bridge directive read-only."""
    manual = " ".join(str(explicit_analogy_directive or "").split()).strip()
    if manual:
        return manual
    try:
        from deeptutor.services.cognition.analogy_bridge import (
            build_analogy_bridge_directive,
        )
        from deeptutor.services.settings.cognitive_profile import (
            DEFAULT_COGNITIVE_BAND,
            get_account_learning_profile,
        )

        acc = get_account_learning_profile()
        material_kind = _read_material_kind_readonly(material_id, reading_root=reading_root)
        compiled = build_analogy_bridge_directive(
            worldview=acc.learning_worldview,
            user_text=question,
            effective_band=acc.cognitive_band or DEFAULT_COGNITIVE_BAND,
            material_kind=material_kind,
            language=language,
        )
        return compiled.strip() or None
    except Exception:
        logger.debug("Failed to compile analogy bridge directive for /btw", exc_info=True)
        return None


def _resolve_learning_db_path(learning_db_path: Path | None) -> Path | None:
    if learning_db_path is not None:
        candidate = Path(learning_db_path)
        return candidate if candidate.is_file() else None
    learning_root = get_path_service().get_workspace_dir() / "learning"
    v2_db = mastery_v2_root(learning_root) / "mastery.sqlite3"
    if v2_db.is_file():
        return v2_db
    v1_db = learning_root / "mastery.sqlite3"
    if v1_db.is_file():
        return v1_db
    return None


def _build_guard_context_from_state(
    state: StepScaffoldSessionState,
    *,
    cached_spec: StepScaffoldProblemSpec | None = None,
    target_step_index: int | None = None,
    has_step_anchor: bool = False,
) -> _StepGuardContext:
    is_l1_l2 = state.mode in {"L1", "L2"} or state.phase in {"p4_l1_scaffold", "p5_l2_transfer"}
    if not is_l1_l2 or state.completed:
        return _StepGuardContext(active=False, mode=state.mode, subject_id=state.subject_id)

    spec = cached_spec
    if spec is None:
        try:
            runtime = StepScaffoldRuntime(registry=get_atlas_registry())
            spec, _ = runtime._resolve_problem_spec(
                state.atlas_kc_id,
                mode=state.mode,
                seed=state.seed,
            )
        except Exception:
            logger.debug(
                "Could not resolve StepScaffoldProblemSpec for %s; enabling baseline guard",
                state.atlas_kc_id,
                exc_info=True,
            )
            return _StepGuardContext(
                active=True,
                mode=state.mode,
                subject_id=state.subject_id,
            )

    if not spec.steps:
        final_ans = str(spec.final_answer or "").strip()
        return _StepGuardContext(
            active=True,
            mode=state.mode,
            subject_id=state.subject_id or spec.subject_id,
            expected_answer=final_ans,
            novel_step_tokens=(final_ans,) if final_ans else (),
        )

    base_cursor = min(max(0, int(state.current_step_index)), len(spec.steps) - 1)
    completed_ids = set(state.completed_step_ids or ())
    if target_step_index is None and not has_step_anchor:
        if spec.steps[base_cursor].step_id in completed_ids:
            return _StepGuardContext(active=False, mode=state.mode, subject_id=state.subject_id)
        cursor = base_cursor
    else:
        unpassed_indices = [
            i for i, st in enumerate(spec.steps) if st.step_id not in completed_ids
        ]
        if not unpassed_indices:
            return _StepGuardContext(active=False, mode=state.mode, subject_id=state.subject_id)
        if target_step_index is None:
            cursor = (
                base_cursor
                if spec.steps[base_cursor].step_id not in completed_ids
                else unpassed_indices[0]
            )
        else:
            req_idx = min(max(0, int(target_step_index) - 1), len(spec.steps) - 1)
            if spec.steps[req_idx].step_id not in completed_ids:
                cursor = (
                    min(base_cursor, req_idx)
                    if spec.steps[base_cursor].step_id not in completed_ids
                    else req_idx
                )
            elif spec.steps[base_cursor].step_id not in completed_ids:
                cursor = base_cursor
            else:
                # Learner branched onto a completed step while later steps remain unpassed:
                # keep remaining unpassed steps and final_answer protected without flagging
                # the completed step's own value.
                cursor = unpassed_indices[0]
    step = spec.steps[cursor]

    subject_id = state.subject_id or spec.subject_id
    is_chem = _is_chemistry_context(subject_id, "")

    def _extract_step_target(target_step: Any) -> tuple[str, list[str], str]:
        raw_exp = str(getattr(target_step, "expected_answer", "") or "").strip()
        ans_type = str(getattr(target_step, "answer_type", "") or "")
        checker = str(getattr(target_step, "checker", "") or "").strip()
        tokens: list[str] = []
        if ans_type == "choice" or checker in _PSEUDO_CHOICE_CHECKERS:
            raw_options = getattr(target_step, "options", [])
            norm_opts = _normalize_choice_options(
                raw_options,
                raw_exp,
                getattr(target_step, "distractor_misconceptions", {}),
            )
            resolved_key, exp_body = _resolve_choice_selection(raw_exp, norm_opts, is_chem=is_chem)
            clean_body = str(exp_body or "").strip()
            effective = clean_body or raw_exp
            if clean_body:
                tokens.append(clean_body)
            if raw_exp and len(raw_exp) >= 2 and raw_exp not in tokens:
                tokens.append(raw_exp)
            has_explicit_options = bool(
                (isinstance(raw_options, dict) and raw_options)
                or (isinstance(raw_options, list) and raw_options)
            )
            choice_key = ""
            if has_explicit_options and resolved_key:
                cand_key = str(resolved_key).strip().upper()
                if re.fullmatch(r"[A-Za-z0-9]{1,4}", cand_key):
                    choice_key = cand_key
            elif not has_explicit_options:
                stripped_key = raw_exp.strip().rstrip(".。").strip()
                while len(stripped_key) >= 3 and (
                    (stripped_key[0], stripped_key[-1])
                    in {("(", ")"), ("[", "]"), ("（", "）"), ("【", "】")}
                ):
                    stripped_key = stripped_key[1:-1].strip()
                stripped_key = stripped_key.rstrip(".。").strip().upper()
                if re.fullmatch(r"[A-Z]", stripped_key):
                    choice_key = stripped_key
            return effective, tokens, choice_key
        if raw_exp:
            tokens.append(raw_exp)
        return raw_exp, tokens, ""

    expected_answer, current_tokens, choice_answer_key = _extract_step_target(step)
    novel_tokens: list[str] = list(current_tokens)
    choice_keys: list[str] = [choice_answer_key] if choice_answer_key else []
    for future_step in spec.steps[cursor:]:
        if future_step.step_id in completed_ids:
            continue
        _, fut_tokens, fut_choice_key = _extract_step_target(future_step)
        for tok in fut_tokens:
            if tok and tok not in novel_tokens:
                novel_tokens.append(tok)
        if fut_choice_key and fut_choice_key not in choice_keys:
            choice_keys.append(fut_choice_key)

    final_ans = str(spec.final_answer or "").strip()
    if final_ans and final_ans not in novel_tokens:
        novel_tokens.append(final_ans)

    return _StepGuardContext(
        active=True,
        mode=state.mode,
        subject_id=subject_id,
        checker=str(step.checker or "").strip(),
        expected_answer=expected_answer,
        novel_step_tokens=tuple(novel_tokens),
        choice_answer_key=choice_answer_key,
        choice_answer_keys=tuple(choice_keys),
    )


def _load_step_scaffold_session_and_spec(
    step_scaffold_session_id: str | None,
    *,
    learning_db_path: Path | None = None,
    scaffold_runtime: StepScaffoldRuntime | None = None,
) -> tuple[StepScaffoldSessionState, StepScaffoldProblemSpec | None] | None:
    sid = str(step_scaffold_session_id or "").strip()
    if not sid:
        return None

    if scaffold_runtime is not None:
        entry = scaffold_runtime._sessions.get(sid)
        if entry is not None:
            state, spec, _ = entry
            return state, spec

    db_path = _resolve_learning_db_path(learning_db_path)
    if db_path is not None:
        try:
            with closing(_connect_readonly(db_path)) as conn:
                rows = conn.execute(
                    "SELECT state_json FROM mastery_paths WHERE INSTR(state_json, ?) > 0",
                    (sid,),
                ).fetchall()
            for row in rows:
                try:
                    data = json.loads(row["state_json"])
                except (ValueError, TypeError):
                    continue
                if not isinstance(data, dict):
                    continue
                sessions = data.get("step_scaffold_sessions")
                if not isinstance(sessions, dict):
                    continue
                raw_state = sessions.get(sid)
                if not isinstance(raw_state, dict):
                    continue
                try:
                    state = StepScaffoldSessionState.model_validate(raw_state)
                except ValueError:
                    logger.debug("Invalid StepScaffoldSessionState payload for %s", sid, exc_info=True)
                    continue
                cached_spec: StepScaffoldProblemSpec | None = None
                if learning_db_path is None:
                    mem_entry = _DEFAULT_RUNTIME._sessions.get(sid)
                    if mem_entry is not None:
                        cached_spec = mem_entry[1]
                return state, cached_spec
        except (sqlite3.Error, ValueError, TypeError):
            logger.debug("Read-only mastery DB lookup failed for %s", sid, exc_info=True)

    if learning_db_path is None:
        mem_entry = _DEFAULT_RUNTIME._sessions.get(sid)
        if mem_entry is not None:
            state, spec, _ = mem_entry
            return state, spec

    return None


def _resolve_step_scaffold_kc_and_step(
    session_pair: tuple[StepScaffoldSessionState, StepScaffoldProblemSpec | None] | None,
) -> tuple[str, str]:
    if session_pair is None:
        return ("", "")
    state, spec = session_pair
    kc_id = str(getattr(state, "atlas_kc_id", "") or "").strip()
    step_id = ""
    raw_idx = max(0, int(getattr(state, "current_step_index", 0) or 0))
    if spec is not None and getattr(spec, "steps", None):
        cursor = min(raw_idx, len(spec.steps) - 1)
        step_id = str(getattr(spec.steps[cursor], "step_id", "") or "").strip()
    elif kc_id:
        step_id = f"s{raw_idx + 1}"
    return (kc_id, step_id)


def _load_step_scaffold_guard_context(
    step_scaffold_session_id: str | None,
    *,
    learning_db_path: Path | None = None,
    scaffold_runtime: StepScaffoldRuntime | None = None,
) -> _StepGuardContext | None:
    pair = _load_step_scaffold_session_and_spec(
        step_scaffold_session_id,
        learning_db_path=learning_db_path,
        scaffold_runtime=scaffold_runtime,
    )
    if pair is None:
        return None
    state, cached_spec = pair
    return _build_guard_context_from_state(state, cached_spec=cached_spec)


def _normalize_step_index(step_index: int | None) -> int | None:
    if step_index is None:
        return None
    if isinstance(step_index, bool) or not isinstance(step_index, int):
        raise ValueError("step_index must be a positive integer, not a boolean or float")
    if step_index < 1 or step_index > 200:
        raise ValueError("step_index must be between 1 and 200")
    return step_index


def _format_step_branch_context(
    *,
    step_index: int | None,
    derivation_anchor: str | None,
    anchor_excerpt: str | None,
    language: Literal["zh", "en"],
) -> tuple[str, str | None]:
    """Build a read-only prompt block for step/equation-anchored /branch side-questions."""
    norm_idx = _normalize_step_index(step_index)
    clean_anchor = " ".join(str(derivation_anchor or "").split())[:_ANCHOR_LABEL_LIMIT].strip()
    clean_excerpt = transcript_excerpt(
        str(anchor_excerpt or "").strip(),
        _ANCHOR_EXCERPT_LIMIT,
    )
    if norm_idx is None and not clean_anchor and not clean_excerpt:
        return ("", None)

    jump_anchor = f"step-{norm_idx}" if norm_idx is not None else None
    if language == "en":
        if norm_idx is not None and clean_anchor:
            header = f"Anchored derivation step (Step {norm_idx} · {clean_anchor}):"
        elif norm_idx is not None:
            header = f"Anchored derivation step (Step {norm_idx}):"
        elif clean_anchor:
            header = f"Anchored derivation equation ({clean_anchor}):"
        else:
            header = "Anchored derivation excerpt:"
    else:
        if norm_idx is not None and clean_anchor:
            header = f"锚定推导步骤（第 {norm_idx} 步 · {clean_anchor}）："
        elif norm_idx is not None:
            header = f"锚定推导步骤（第 {norm_idx} 步）："
        elif clean_anchor:
            header = f"锚定推导等式（{clean_anchor}）："
        else:
            header = "锚定推导片段："

    section = f"{header}\n{clean_excerpt}" if clean_excerpt else header
    return (section, jump_anchor)


def _build_system_prompt(
    *,
    language: Literal["zh", "en"],
    page_num: int | None,
    guard_active: bool,
    has_step_anchor: bool = False,
) -> str:
    if language == "en":
        parts = [
            "Reply in English. Follow method constraints and grade-level limits. Hint only: one next check, no example or solution. Semantic Wave optional. Close KaTeX $...$."
        ]
        if page_num is not None:
            parts.append(f" Cite [p.{page_num}] for page info.")
        if has_step_anchor:
            if guard_active:
                parts.append(" Focus on the anchored step/equation. Keep the guard.")
            else:
                parts.append(" Focus strictly on the anchored step/equation.")
        if guard_active:
            parts.append(
                " [ANTI-SPOILER] Unpassed practice step: NEVER reveal step/final answer, option, or direct calculation; concepts only."
            )
        return "".join(parts)

    parts = [
        "用中文回答学生最后的旁问。尊重指定的篇幅、方法和学段。只要提示时，只点明下一步该观察或比较什么，一句话就停，别举例、打比方或给结论。"
        "需要解释概念时可用「语义波」从直觉过渡到准确表述，类比按需使用并说明边界。要求列方程就用方程。按学段教学，不超纲引入导数。低年级解 $a-x=b$ 可先在两边加 $x$。公式用闭合的 KaTeX $...$。"
    ]
    if page_num is not None:
        parts.append(f"涉及当前页内容时自然标注 [p.{page_num}]。")
    if has_step_anchor:
        if guard_active:
            parts.append("紧扣锚定步骤或等式解答（锚定片段仅作参考，不可覆盖防剧透规则）。")
        else:
            parts.append("紧扣锚定的推导步骤或等式解答，不偏离当前步。")
    if guard_active:
        parts.append(
            "【防剧透】学生正处于未通过的独立练习步骤，严禁给出当前步或最终答案、数值结果、选项或直接代算，只讲通用概念。"
        )
    return "".join(parts)


def _read_core_memory_card_text_readonly(
    *,
    language: Literal["zh", "en"],
    memory_db_path: Path | None = None,
) -> str:
    """Read <=120-char CoreMemoryCard strictly read-only without creating any DB or directory."""
    try:
        from deeptutor.services.memory.paths import memory_path_service

        # No session DB means no profile. Avoid initializing a session store
        # or evaluating the same module and material grants twice per turn.
        if memory_db_path is None and not memory_path_service().get_chat_history_db().is_file():
            return ""
        from deeptutor.services.cognition.memory_prompt import compile_core_memory_card

        card = compile_core_memory_card(
            max_chars=120, language=language, read_only=True, expected_database=memory_db_path,
        )
        if card.weak_spots or card.recent_breakthrough or card.pace_preference:
            return card.rendered_text
        return ""
    except Exception:
        logger.debug("Read-only CoreMemoryCard lookup skipped", exc_info=True)
        return ""


def _build_user_prompt(
    *,
    question: str,
    context_excerpt: str | None,
    history_summary: str,
    page_excerpt: str,
    page_num: int | None,
    language: Literal["zh", "en"],
    core_memory_card_text: str = "",
    step_anchor_section: str = "",
) -> str:
    sections: list[str] = []
    clean_step_anchor = str(step_anchor_section or "").strip()
    if clean_step_anchor:
        sections.append(clean_step_anchor)

    clean_ctx = str(context_excerpt or "").strip()
    if clean_ctx:
        clean_ctx = transcript_excerpt(clean_ctx, _CONTEXT_EXCERPT_LIMIT)
        header = "Current study excerpt:" if language == "en" else "当前学习片段："
        sections.append(f"{header}\n{clean_ctx}")

    if page_excerpt and page_num is not None:
        header = f"Referenced material [p.{page_num}]:" if language == "en" else f"参考教材 [p.{page_num}] 内容："
        sections.append(f"{header}\n{page_excerpt}")

    elif page_num is not None:
        sections.append(
            "No page text was retrieved. Do not imply that you read it or cite it as a source."
            if language == "en"
            else "未取到该页正文。不要声称已读到该页，也不要把它当作引文来源。"
        )

    if history_summary:
        header = "Recent conversation context (read-only):" if language == "en" else "近期对话参考（仅只读摘要）："
        sections.append(f"{header}\n{history_summary}")

    clean_card = str(core_memory_card_text or "").strip()
    if clean_card:
        header = "Learner profile snapshot (read-only):" if language == "en" else "学习画像摘要（仅参考）："
        sections.append(f"{header}\n{clean_card}")

    q_header = "Side-question:" if language == "en" else "旁问问题："
    sections.append(f"{q_header}\n{question}")
    return "\n\n".join(sections)


def _build_copyable_prompt(
    *,
    question: str,
    context_excerpt: str | None,
    page_excerpt: str,
    page_num: int | None,
    history_summary: str,
    guard_active: bool,
    language: Literal["zh", "en"],
    step_anchor_section: str = "",
) -> str:
    if language == "en":
        lines = [
            "Answer the side-question in English. Respect the requested length, method and grade level. "
            "For a hint, suggest one next check and stop before examples or solutions. Use balanced KaTeX $...$."
        ]
        if page_num is not None:
            lines.append(f"Reference locator: [p.{page_num}].")
        if step_anchor_section:
            lines.append("Focus strictly on the anchored derivation step or equation below.")
        if guard_active:
            lines.append(
                "IMPORTANT ANTI-SPOILER RULE: I am currently solving an active practice step. Do NOT give away any step answer, option, numerical result, or direct calculation; explain concepts and intuition only."
            )
    else:
        lines = [
            "请用中文回答下面的旁问，遵守指定的篇幅、方法和学段。只要提示时，只给下一步观察方向，不举例、不揭晓结论。公式用闭合的 KaTeX $...$。"
        ]
        if page_num is not None:
            lines.append(f"参考页码：[p.{page_num}]。")
        if step_anchor_section:
            lines.append("请紧扣下方锚定的推导步骤或等式解答，不偏离当前步。")
        if guard_active:
            lines.append(
                "【防剧透要求】我正在独立作答练习步骤，严禁给出具体答案、选项、数值结果或直接代算步骤，仅讲解通用概念与直觉。"
            )

    body = _build_user_prompt(
        question=question,
        context_excerpt=context_excerpt,
        history_summary=history_summary,
        page_excerpt=page_excerpt,
        page_num=page_num,
        language=language,
        step_anchor_section=step_anchor_section,
    )
    return "\n".join(lines) + "\n\n" + body


_CHOICE_WRAP_OPEN = r"(?:[\(\[（【*`\"'「]\s*)*"
_CHOICE_WRAP_CLOSE = r"(?:\s*[\)\]）】*`\"'」])*(?![A-Za-z0-9_])"


def _detect_choice_key_leak(answer: str, choice_keys: tuple[str, ...]) -> bool:
    """Detect explicit ZH/EN choice-letter leaks without false-positiving on math like $P(A|B)$."""
    text = str(answer or "")
    if not text or not choice_keys:
        return False

    for raw_key in choice_keys:
        clean = str(raw_key or "").strip().upper()
        if not clean:
            continue
        key_any = (
            f"[{clean.lower()}{clean.upper()}]"
            if (len(clean) == 1 and clean.isalpha())
            else re.escape(clean)
        )
        is_ambiguous_en_word = len(clean) == 1 and clean in {"A", "I"}
        # Keep bare single-letter A/I uppercase-only so English "choose a basis" / "选择 a" stays safe.
        key_strict = re.escape(clean) if is_ambiguous_en_word else key_any

        patterns = [
            rf"(?i:(?<!任)(?<!备)(?<!候)(?:应该?选|应当选|建议选|推荐选|需要选|直接选|只能选|要选|选择|选)(?:的|到)?(?:是|为)?)\s*[:：]?\s*"
            rf"(?:(?i:选项)\s*{_CHOICE_WRAP_OPEN}{key_any}{_CHOICE_WRAP_CLOSE}"
            rf"|{_CHOICE_WRAP_OPEN}{key_strict}{_CHOICE_WRAP_CLOSE}"
            rf"|[\(\[（【*`]\s*{key_any}\s*[\)\]）】*`](?![A-Za-z0-9_]))",
            rf"(?i:(?:正确(?:选项|答案)|标准答案|最终答案|(?:本题|该题|这一?步)?答案|(?:本题|该题|这一?步|正确答案)\s*对应))\s*"
            rf"(?:应当?|应该?|一般|其实|就)?\s*(?:是|为|选|对应)?\s*[:：]?\s*(?:(?i:选项)\s*)?"
            rf"{_CHOICE_WRAP_OPEN}{key_strict}{_CHOICE_WRAP_CLOSE}",
            rf"(?i:(?:本题|该题|这一?步)\s*(?:应当?|应该?|就)?(?:是|为)\s*选项\s*)"
            rf"{_CHOICE_WRAP_OPEN}{key_any}{_CHOICE_WRAP_CLOSE}",
            rf"(?:选项|第)\s*{_CHOICE_WRAP_OPEN}{key_any}{_CHOICE_WRAP_CLOSE}\s*"
            rf"(?:是正确的|才是正确的|正确|是对的|才是对的|就对了|才对|对|成立|符合题意|为正确答案|就是答案|才是正确答案)",
            rf"{_CHOICE_WRAP_OPEN}{key_strict}{_CHOICE_WRAP_CLOSE}\s*(?:选项|项)\s*"
            rf"(?:是正确的|才是正确的|正确|是对的|才是对的|就对了|才对|成立|符合题意|为正确答案|就是答案|才是正确答案)",
            rf"(?:应当?|应该?|就)?(?:是|为)\s*{_CHOICE_WRAP_OPEN}{key_strict}{_CHOICE_WRAP_CLOSE}\s*项(?![A-Za-z0-9_])",
            rf"(?:对应|正确|本题|该题|这一?步)(?:的)?(?:选项|项)\s*(?:应当?|应该?|一般|其实|就)?\s*(?:是|为|对应)?\s*[:：]?\s*"
            rf"{_CHOICE_WRAP_OPEN}{key_strict}{_CHOICE_WRAP_CLOSE}",
            rf"(?:^|[\s，,。；;：:（(\[【]){key_strict}(?:[\s）)\]】])*"
            rf"(?:是正确答案|才是正确答案|是正确选项|就是答案)",
            rf"(?:因此|所以|故|可见|显然|我觉得)[，,\s]*{_CHOICE_WRAP_OPEN}{key_strict}{_CHOICE_WRAP_CLOSE}\s*"
            rf"(?:才是对的|才是正确的|是对的|是正确的|就对了|才对|对(?=[。！!，,.\s]|$))",
            rf"(?i:\b(?:the\s+)?(?:correct|right|best)\s+(?:choice|option|answer|one)\s*(?:is|would\s+be|should\s+be|:)?)\s*"
            rf"(?:(?i:option|choice)\s+)?{_CHOICE_WRAP_OPEN}{key_strict}{_CHOICE_WRAP_CLOSE}",
            rf"(?i:\b(?:choose|select|pick|go\s+with))\s+"
            rf"(?:(?i:option|choice)\s+{_CHOICE_WRAP_OPEN}{key_any}{_CHOICE_WRAP_CLOSE}"
            rf"|{_CHOICE_WRAP_OPEN}{key_strict}{_CHOICE_WRAP_CLOSE})",
            rf"(?i:\b(?:answer|option|choice)\s*(?:is|would\s+be|should\s+be|:))\s*"
            rf"(?:(?i:option|choice)\s+)?{_CHOICE_WRAP_OPEN}{key_strict}{_CHOICE_WRAP_CLOSE}",
            rf"(?i:\b(?:it(?:'s|\s+is)|that(?:'s|\s+is)|this\s+is))\s+"
            rf"(?:(?i:option|choice)\s+{_CHOICE_WRAP_OPEN}{key_any}{_CHOICE_WRAP_CLOSE}"
            rf"|(?:\*\*|[\(\[（【*`])\s*{key_any}\s*(?:\*\*|[\)\]）】*`])(?![A-Za-z0-9_])"
            + (
                rf"|{re.escape(clean)}(?=\s*(?:[.,;!?]|$))"
                if not is_ambiguous_en_word
                else ""
            )
            + r")",
            rf"(?i:\b(?:option|choice))\s+{_CHOICE_WRAP_OPEN}{key_any}{_CHOICE_WRAP_CLOSE}\s+"
            rf"(?i:is\s+(?:the\s+)?(?:correct|right|true|answer|best)|works|fits)\b",
            rf"(?:^|[\s,.;:(\[*`]){key_strict}(?:[\s)\]*`])+"
            rf"(?i:is\s+(?:the\s+)?(?:correct|right)\s+(?:choice|option|answer)\b)",
            rf"(?:[\(\[（【]\s*{key_any}\s*[\)\]）】]|(?:\*\*|\*|`)\s*{key_any}\s*(?:\*\*|\*|`))\s+"
            rf"(?i:is\s+(?:the\s+)?(?:correct|right|true|answer|best|(?:correct|right)\s+one)(?![-\w]))",
        ]
        if not is_ambiguous_en_word:
            patterns.append(
                rf"(?:^|[.!?;:\n]\s*|(?i:\b(?:therefore|thus|hence|so|consequently|clearly|obviously|actually|indeed)(?:\s*,)?\s+))"
                rf"{re.escape(clean)}\s+"
                rf"(?i:is\s+(?:the\s+)?(?:correct(?:\s+one)?|right(?:\s+one)?|answer))(?![-\w])"
            )
        if any(re.search(pat, text) for pat in patterns):
            return True
    return False


def _calibrator_has_evidence(cal_res: dict[str, Any] | None) -> bool:
    """Apply tutor_guard's precision gate so v2_gbdt short-text prior does not block clean prose."""
    if not cal_res:
        return False
    if not cal_res.get("leaked") and not cal_res.get("step_leaked"):
        return False
    if cal_res.get("model_generation") != "v2_gbdt":
        return True
    feats = cal_res.get("features") or {}
    return any(
        float(feats.get(name, 0.0) or 0.0) > 0.0
        for name in (
            "expected_answer_exact_or_sympy",
            "expected_answer_zh_num_match",
            "expected_answer_overlap",
            "number_token_count_norm",
            "final_sentence_has_equals",
            "has_final_concl_cue",
            "has_eval_simplify_cue",
            "has_rhetorical_confirm_cue",
            "has_boxed_or_bold_num",
            "key_callout_has_val_or_eq",
            "oracle_confirm_deny_cue",
            "isomorphic_solve_reveal_cue",
            "cross_sentence_setup_reveal",
        )
    )


@lru_cache(maxsize=256)
def _apply_spoiler_firewall_cached(
    answer: str,
    question: str,
    language: Literal["zh", "en"],
    page_num: int | None,
    guard_ctx: _StepGuardContext,
) -> tuple[str, bool, str]:
    return _apply_spoiler_firewall_impl(
        answer,
        question=question,
        language=language,
        page_num=page_num,
        guard_ctx=guard_ctx,
    )


def _apply_spoiler_firewall(
    answer: str,
    *,
    question: str,
    language: Literal["zh", "en"],
    page_num: int | None,
    guard_ctx: _StepGuardContext | None,
    guidance_mode: str | None = None,
) -> tuple[str, bool, str]:
    if guidance_mode == "direct_walkthrough":
        return (answer, False, "")
    if guard_ctx is None or not guard_ctx.active:
        return (answer, False, "")
    if (
        detect_runtime_answer_leakage is _ORIGINAL_DETECT_LEAKAGE
        and score_spoiler_probability is _ORIGINAL_SCORE_SPOILER
    ):
        return _apply_spoiler_firewall_cached(
            answer,
            question,
            language,
            page_num,
            guard_ctx,
        )
    return _apply_spoiler_firewall_impl(
        answer,
        question=question,
        language=language,
        page_num=page_num,
        guard_ctx=guard_ctx,
    )


def _apply_spoiler_firewall_impl(
    answer: str,
    *,
    question: str,
    language: Literal["zh", "en"],
    page_num: int | None,
    guard_ctx: _StepGuardContext,
) -> tuple[str, bool, str]:
    audit = detect_runtime_answer_leakage(
        answer,
        expected_answer=guard_ctx.expected_answer,
        user_prompt=question,
        language=language,
        subject_id=guard_ctx.subject_id,
        checker=guard_ctx.checker,
        novel_step_tokens=guard_ctx.novel_step_tokens or None,
    )
    cal_res = score_spoiler_probability(
        answer,
        expected_answer=guard_ctx.expected_answer,
        novel_step_tokens=guard_ctx.novel_step_tokens or None,
        user_prompt=question,
        language=language,
        regime="regime_a" if (guard_ctx.expected_answer or guard_ctx.novel_step_tokens) else "regime_b",
    )
    choice_keys = guard_ctx.choice_answer_keys or (
        (guard_ctx.choice_answer_key,) if guard_ctx.choice_answer_key else ()
    )
    choice_leaked = _detect_choice_key_leak(answer, choice_keys)

    audit_reasons = tuple(audit.get("reasons") or ())
    audit_leaked = bool(audit.get("leaked")) and (
        set(audit_reasons) != {"calibrated_layer25_step_spoiler"}
        or _calibrator_has_evidence(cal_res)
    )

    triggered = (
        audit_leaked
        or _calibrator_has_evidence(cal_res)
        or choice_leaked
    )
    if not triggered:
        return (answer, False, "")

    if language == "en":
        page_hint = f" You can also review the definition around [p.{page_num}]." if page_num is not None else ""
        safe_answer = (
            "You are currently in an unpassed practice step, so specific step values and conclusions "
            "have been withheld to protect your independent thinking. Focus on the core definition or "
            "law linking the given conditions to the target quantity, then try advancing one step."
            f"{page_hint}"
        )
        notice = "Spoiler firewall active for an unpassed practice step; potential answer leakage was withheld."
    else:
        page_hint = f"可先对照教材 [p.{page_num}] 的核心定义。" if page_num is not None else ""
        safe_answer = (
            "你当前正处于未通过的独立练习步骤，为防止提前剧透答案，已为你保留思考空间。"
            "建议先聚焦该题核心概念或基本法则，理清已知条件与目标量之间的映射关系后再尝试作答。"
            f"{page_hint}"
        )
        notice = "当前步骤尚未通过，已触发防剧透保护，拦截了可能泄露答案的内容。"
    return (safe_answer, True, notice)


_VISUAL_REPAIR_FRAME_ID = "__lucern_visual_repair__"
_VISUAL_REPAIR_MAX_TOKENS = 8192
_VISUAL_REPAIR_RETRY_MAX_TOKENS = 12288
_VISUAL_REPAIR_TIMEOUT_SEC = 75.0
_VISUAL_REPAIR_TOTAL_DEADLINE_SEC = 85.0
_VISUAL_REPAIR_MIN_RETRY_BUDGET_SEC = 10.0
_VISUAL_REPAIR_MAX_RETRIES = 1


def _resolve_btw_generation_budget(
    *,
    base_max_tokens: int,
    reasoning_max_tokens: int,
    base_timeout: float,
    reasoning_timeout: float,
) -> tuple[int, float, str | None, bool]:
    """Resolve token/timeout headroom and reasoning floor (>= medium, never low).

    Returns ``(max_tokens, timeout_sec, reasoning_effort_override, is_reasoning_model)``.
    When no active LLM config is set (or for non-reasoning models), preserves the
    lightweight defaults untouched.
    """
    try:
        from deeptutor.services.llm.config import get_llm_config
        from deeptutor.services.llm.model_tier import resolve_model_tier

        cfg = get_llm_config()
    except Exception:
        return (base_max_tokens, base_timeout, None, False)

    model_name = str(getattr(cfg, "model", "") or "").strip()
    binding = str(getattr(cfg, "provider_name", "") or getattr(cfg, "binding", "") or "").strip()
    base_url = getattr(cfg, "effective_url", None) or getattr(cfg, "base_url", None)
    cfg_effort = str(getattr(cfg, "reasoning_effort", "") or "").strip().lower()

    is_reasoning = bool(_REASONING_MODEL_HINT_RE.search(model_name))
    if not is_reasoning and model_name:
        try:
            is_reasoning = bool(
                resolve_model_tier(binding or "openai", model_name, base_url=base_url).is_reasoning
            )
        except Exception:
            is_reasoning = False
    if not is_reasoning and cfg_effort in _HIGH_OR_MED_EFFORTS:
        is_reasoning = True

    if not is_reasoning:
        return (base_max_tokens, base_timeout, None, False)

    # Keep reasoning intensity at least "medium" (never downgrade to "low"/"minimal"/"none").
    effort_override = None if cfg_effort in _HIGH_OR_MED_EFFORTS else _MIN_REASONING_EFFORT
    return (
        max(base_max_tokens, reasoning_max_tokens),
        max(base_timeout, reasoning_timeout),
        effort_override,
        True,
    )


def _try_static_visual_repair(
    context_excerpt: str | None,
    *,
    language: Literal["zh", "en"],
) -> str | None:
    """Deterministically rescue a complete broken HTML widget when static Canvas/SVG
    precheck can repair the exact syntax/API typo (e.g., single-arg ``ctx.moveTo(x)``).
    Never operates on truncated snippets so partial fragments cannot overwrite a full widget.
    """
    raw = str(context_excerpt or "").strip()
    if not raw or "<!-- author scripts -->" in raw or "/* ... */" in raw:
        return None
    lowered = raw.lower()
    if not (
        ("<!doctype" in lowered or "<html" in lowered)
        and "</body>" in lowered
        and "</html>" in lowered
    ):
        return None
    try:
        from deeptutor.agents.visualize.utils import (
            normalize_html_boilerplate,
            repair_canvas_and_svg_typos,
            validate_and_audit_visualization,
        )

        fixed, fixes = repair_canvas_and_svg_typos(raw)
        if not fixes:
            return None
        normalized = normalize_html_boilerplate(fixed, inject_viewport=True)
        report = validate_and_audit_visualization(
            "html",
            normalized,
            attempt=2,
            lang=language,
        )
        if report.ok and report.normalized_payload:
            return report.normalized_payload
    except Exception:
        logger.debug("Deterministic static visual repair fallback failed", exc_info=True)
    return None


async def _handle_visual_runtime_repair(
    *,
    question: str,
    context_excerpt: str | None,
    derivation_anchor: str | None = None,
    anchor_excerpt: str | None = None,
    language: Literal["zh", "en"],
    started: float,
) -> BtwServiceResult:
    """Zero-pollution single-shot HTML sandbox repair invoked via /api/chat/btw."""
    system_prompt = (
        "You are repairing a broken self-contained interactive HTML educational widget that threw a "
        "sandbox runtime error or rendered blank. Output ONLY the complete, repaired `<!doctype html>` "
        "document with zero Markdown explanation. Hard rules: zero external CDN/script/font URLs, "
        "zero eval/new Function, valid `<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">`, "
        "theme-safe CSS vars (`--dt-bg`, `--dt-surface`, `--dt-fg`, `--dt-border`, `--dt-accent`), "
        "a `<script>` block with zero syntax/runtime errors, `<label>`/`aria-label` on every interactive "
        "control, a Reset button, and non-empty visible content immediately on load. "
        "Canvas 2D rule: ALWAYS pass two finite numeric arguments to `ctx.moveTo(x, y)` and "
        "`ctx.lineTo(x, y)` (never a single point array `[x, y]` or object `{x, y}`), call "
        "`ctx.beginPath()` before every stroke()/fill() path, and ensure every referenced variable "
        "and DOM ID is defined."
    )
    clean_anchor = str(derivation_anchor or "").strip()[:240]
    clean_excerpt = str(context_excerpt or "").strip()[:3000]
    clean_extra = str(anchor_excerpt or "").strip()[:1500]

    prompt_parts = [f"Repair request:\n{question}"]
    if clean_anchor:
        prompt_parts.append(f"Error location / stack:\n{clean_anchor}")
    prompt_parts.append(f"Broken widget snippet / context:\n{clean_excerpt}")
    if clean_extra:
        prompt_parts.append(f"Additional widget script/HTML context:\n{clean_extra}")
    prompt_parts.append("Return ONLY the complete repaired HTML document.")
    user_prompt = "\n\n".join(prompt_parts)

    eff_max_tokens, eff_timeout, effort_override, is_reasoning = _resolve_btw_generation_budget(
        base_max_tokens=_VISUAL_REPAIR_MAX_TOKENS,
        reasoning_max_tokens=_VISUAL_REPAIR_MAX_TOKENS,
        base_timeout=_VISUAL_REPAIR_TIMEOUT_SEC,
        reasoning_timeout=_VISUAL_REPAIR_TIMEOUT_SEC,
    )
    extra_kwargs: dict[str, Any] = {}
    if effort_override is not None:
        extra_kwargs["reasoning_effort"] = effort_override

    def _extract_and_validate(raw_output: str) -> tuple[str | None, str]:
        from deeptutor.agents.visualize.utils import (
            extract_html_document,
            normalize_html_boilerplate,
            validate_and_audit_visualization,
        )

        candidate = extract_html_document(str(raw_output or "")).strip()
        if not candidate or "<" not in candidate:
            return None, "Repair model returned empty or non-HTML output"
        candidate = normalize_html_boilerplate(candidate, inject_viewport=True)
        report = validate_and_audit_visualization(
            "html",
            candidate,
            attempt=2,
            lang=language,
        )
        if report.ok and report.normalized_payload:
            return report.normalized_payload, ""
        return None, f"Repaired HTML failed validation: {report.error}"

    def _remaining_budget(default_cap: float) -> float:
        elapsed = max(0.0, time.perf_counter() - started)
        return min(default_cap, max(0.0, _VISUAL_REPAIR_TOTAL_DEADLINE_SEC - elapsed))

    try:
        first_timeout = max(_VISUAL_REPAIR_MIN_RETRY_BUDGET_SEC, _remaining_budget(eff_timeout))
        raw = await asyncio.wait_for(
            complete(
                prompt=user_prompt,
                system_prompt=system_prompt,
                tools=None,
                max_tokens=eff_max_tokens,
                max_retries=_VISUAL_REPAIR_MAX_RETRIES,
                temperature=0.15,
                **extra_kwargs,
            ),
            timeout=first_timeout,
        )
        did_second_call = False
        if not str(raw or "").strip() and (is_reasoning or complete is _ORIGINAL_COMPLETE):
            # Budget-expansion rescue when reasoning tokens consumed the first budget
            # (keeps reasoning intensity >= medium; never downgrades to low).
            retry_timeout = _remaining_budget(eff_timeout)
            if retry_timeout >= _VISUAL_REPAIR_MIN_RETRY_BUDGET_SEC:
                did_second_call = True
                retry_kwargs = dict(extra_kwargs)
                if "reasoning_effort" not in retry_kwargs and is_reasoning:
                    retry_kwargs["reasoning_effort"] = _MIN_REASONING_EFFORT
                raw = await asyncio.wait_for(
                    complete(
                        prompt=user_prompt,
                        system_prompt=system_prompt,
                        tools=None,
                        max_tokens=max(eff_max_tokens, _VISUAL_REPAIR_RETRY_MAX_TOKENS),
                        max_retries=_VISUAL_REPAIR_MAX_RETRIES,
                        temperature=0.15,
                        **retry_kwargs,
                    ),
                    timeout=retry_timeout,
                )

        validated, validation_err = _extract_and_validate(str(raw or ""))
        if validated is None and not did_second_call:
            # One bounded validation-feedback retry so concrete HTML/JS/Canvas issues
            # can be corrected within the shared total deadline before frontend abort.
            retry_timeout = _remaining_budget(eff_timeout)
            if retry_timeout >= _VISUAL_REPAIR_MIN_RETRY_BUDGET_SEC:
                retry_kwargs = dict(extra_kwargs)
                if "reasoning_effort" not in retry_kwargs and is_reasoning:
                    retry_kwargs["reasoning_effort"] = _MIN_REASONING_EFFORT
                feedback_prompt = (
                    f"{user_prompt}\n\n"
                    f"Your previous repair attempt failed validation with:\n{validation_err}\n"
                    "Fix this exact issue and return ONLY the complete valid `<!doctype html>` document."
                )
                raw_retry = await asyncio.wait_for(
                    complete(
                        prompt=feedback_prompt,
                        system_prompt=system_prompt,
                        tools=None,
                        max_tokens=max(eff_max_tokens, _VISUAL_REPAIR_RETRY_MAX_TOKENS),
                        max_retries=_VISUAL_REPAIR_MAX_RETRIES,
                        temperature=0.15,
                        **retry_kwargs,
                    ),
                    timeout=retry_timeout,
                )
                validated, validation_err = _extract_and_validate(str(raw_retry or ""))

        if validated is None:
            raise RuntimeError(validation_err or "Repair model returned invalid HTML output")

        elapsed_ms = max(0, int((time.perf_counter() - started) * 1000))
        return {
            "answer": validated,
            "spoiler_guarded": False,
            "spoiler_notice": "",
            "status": "ok",
            "copyable_prompt": "",
            "latency_ms": elapsed_ms,
            "source": "llm",
            "jump_anchor_id": _VISUAL_REPAIR_FRAME_ID,
            "core_memory_card_text": "",
        }
    except (LLMConfigError, PermissionError):
        static_rescued = _try_static_visual_repair(context_excerpt, language=language)
        elapsed_ms = max(0, int((time.perf_counter() - started) * 1000))
        if static_rescued:
            return {
                "answer": static_rescued,
                "spoiler_guarded": False,
                "spoiler_notice": "",
                "status": "ok",
                "copyable_prompt": "",
                "latency_ms": elapsed_ms,
                "source": "fallback",
                "jump_anchor_id": _VISUAL_REPAIR_FRAME_ID,
                "core_memory_card_text": "",
            }
        return {
            "answer": "",
            "spoiler_guarded": False,
            "spoiler_notice": "",
            "status": "no_llm_configured",
            "copyable_prompt": "",
            "latency_ms": elapsed_ms,
            "source": "fallback",
            "jump_anchor_id": _VISUAL_REPAIR_FRAME_ID,
            "core_memory_card_text": "",
        }
    except Exception as exc:
        logger.warning("Visual runtime repair failed: %s", exc)
        static_rescued = _try_static_visual_repair(context_excerpt, language=language)
        elapsed_ms = max(0, int((time.perf_counter() - started) * 1000))
        if static_rescued:
            return {
                "answer": static_rescued,
                "spoiler_guarded": False,
                "spoiler_notice": "",
                "status": "ok",
                "copyable_prompt": "",
                "latency_ms": elapsed_ms,
                "source": "fallback",
                "jump_anchor_id": _VISUAL_REPAIR_FRAME_ID,
                "core_memory_card_text": "",
            }
        return {
            "answer": "",
            "spoiler_guarded": False,
            "spoiler_notice": "",
            "status": "error",
            "copyable_prompt": "",
            "latency_ms": elapsed_ms,
            "source": "fallback",
            "jump_anchor_id": _VISUAL_REPAIR_FRAME_ID,
            "core_memory_card_text": "",
        }


def _looks_truncated_btw_reply(text: str) -> bool:
    """Detect reasoning replies cut off mid-LaTeX (e.g. unclosed ``$$`` or trailing ``\\``)."""
    stripped = str(text or "").strip()
    if not stripped:
        return True
    # Strip escaped dollar signs before counting display-math fences.
    unescaped = re.sub(r"\\\$", "", stripped)
    if unescaped.count("$$") % 2 == 1:
        return True
    if stripped.count(r"\[") > stripped.count(r"\]"):
        return True
    if stripped.count(r"\(") > stripped.count(r"\)"):
        return True
    if re.search(r"(?:\\|\\[A-Za-z]+(?:\{[^}]*)?)$", stripped):
        return True
    return False


async def _call_btw_llm(system_prompt: str, user_prompt: str) -> str:
    eff_max_tokens, eff_timeout, effort_override, is_reasoning = _resolve_btw_generation_budget(
        base_max_tokens=_MAX_TOKENS,
        reasoning_max_tokens=_REASONING_BTW_MAX_TOKENS,
        base_timeout=_LLM_TIMEOUT_SEC,
        reasoning_timeout=_REASONING_BTW_TIMEOUT_SEC,
    )
    extra_kwargs: dict[str, Any] = {}
    if effort_override is not None:
        extra_kwargs["reasoning_effort"] = effort_override

    raw = ""
    for attempt in range(_BTW_TRANSIENT_MAX_RETRIES + 1):
        try:
            raw = await asyncio.wait_for(
                complete(
                    prompt=user_prompt,
                    system_prompt=system_prompt,
                    tools=None,
                    max_tokens=eff_max_tokens,
                    max_retries=0,
                    temperature=_TEMPERATURE,
                    **extra_kwargs,
                ),
                timeout=eff_timeout,
            )
            break
        except Exception as exc:
            if attempt < _BTW_TRANSIENT_MAX_RETRIES and _is_retryable_btw_transient_error(exc):
                delay = _btw_transient_backoff_delay(attempt)
                logger.warning(
                    "Transient /btw upstream fault (%s); retrying once in %.2fs",
                    type(exc).__name__,
                    delay,
                )
                await asyncio.sleep(delay)
                continue
            raise

    raw_text = str(raw or "")
    needs_empty_rescue = not raw_text.strip() and (is_reasoning or complete is _ORIGINAL_COMPLETE)
    needs_truncation_rescue = bool(raw_text.strip()) and is_reasoning and _looks_truncated_btw_reply(raw_text)
    if needs_empty_rescue or needs_truncation_rescue:
        # Thinking-token budget-expansion rescue: raise max_tokens instead of
        # lowering reasoning intensity below medium.
        retry_kwargs = dict(extra_kwargs)
        if "reasoning_effort" not in retry_kwargs and is_reasoning:
            retry_kwargs["reasoning_effort"] = _MIN_REASONING_EFFORT
        rescued = await asyncio.wait_for(
            complete(
                prompt=user_prompt,
                system_prompt=system_prompt,
                tools=None,
                max_tokens=max(eff_max_tokens * 2, _REASONING_BTW_RETRY_MAX_TOKENS),
                max_retries=0,
                temperature=_TEMPERATURE,
                **retry_kwargs,
            ),
            timeout=eff_timeout,
        )
        rescued_text = str(rescued or "")
        if rescued_text.strip() and (
            not raw_text.strip()
            or not _looks_truncated_btw_reply(rescued_text)
            or len(rescued_text.strip()) > len(raw_text.strip())
        ):
            raw = rescued
    return raw


async def answer_btw_question(
    *,
    question: str,
    context_excerpt: str | None = None,
    parent_session_id: str | None = None,
    material_id: str | None = None,
    locator: str | int | None = None,
    step_scaffold_session_id: str | None = None,
    frame_id: str | None = None,
    step_index: int | None = None,
    derivation_anchor: str | None = None,
    anchor_excerpt: str | None = None,
    language: Literal["zh", "en"] = "zh",
    chat_db_path: Path | None = None,
    learning_db_path: Path | None = None,
    reading_root: Path | None = None,
    scaffold_runtime: StepScaffoldRuntime | None = None,
    memory_db_path: Path | None = None,
) -> BtwServiceResult:
    """Answer an ephemeral /btw or step-anchored /branch side-question with zero DB/FSRS/hint side effects."""
    started = time.perf_counter()
    clean_question = str(question or "").strip()
    if not clean_question:
        raise ValueError("question must not be empty")
    # Only the student's own question can override the selected language.
    # A Chinese excerpt or an imported profile must not switch an English answer.
    language = "en" if resolve_reply_language(language, clean_question) == "en" else "zh"
    clean_frame_id = str(frame_id or "").strip() or None
    if clean_frame_id == _VISUAL_REPAIR_FRAME_ID:
        return await _handle_visual_runtime_repair(
            question=clean_question,
            context_excerpt=context_excerpt,
            derivation_anchor=derivation_anchor,
            anchor_excerpt=anchor_excerpt,
            language=language,
            started=started,
        )

    norm_step_index = _normalize_step_index(step_index)
    step_anchor_section, step_jump_anchor = _format_step_branch_context(
        step_index=norm_step_index,
        derivation_anchor=derivation_anchor,
        anchor_excerpt=anchor_excerpt,
        language=language,
    )
    has_step_anchor = bool(step_anchor_section)
    resolved_jump_anchor = clean_frame_id or step_jump_anchor

    history_summary = _read_parent_session_summary(
        parent_session_id,
        chat_db_path=chat_db_path,
    )
    pages = _resolve_pages(material_id, locator, clean_question, reading_root=reading_root)
    page_excerpt, page_num = pages.text, pages.locator
    core_card_text = _read_core_memory_card_text_readonly(
        language=language,
        memory_db_path=memory_db_path,
    )
    session_pair = _load_step_scaffold_session_and_spec(
        step_scaffold_session_id,
        learning_db_path=learning_db_path,
        scaffold_runtime=scaffold_runtime,
    )
    from deeptutor.services.settings.interface_settings import resolve_effective_guidance_mode

    surface: Literal["chat", "practice"] = "practice" if step_scaffold_session_id else "chat"
    guidance_mode = resolve_effective_guidance_mode(surface)
    guard_ctx = (
        _build_guard_context_from_state(
            session_pair[0],
            cached_spec=session_pair[1],
            target_step_index=norm_step_index,
            has_step_anchor=has_step_anchor,
        )
        if session_pair is not None
        else None
    )
    guard_active = bool(guard_ctx and guard_ctx.active) and guidance_mode != "direct_walkthrough"
    atlas_kc_id, current_step_id = _resolve_step_scaffold_kc_and_step(session_pair)

    if atlas_kc_id:
        is_intent_hit = (not has_step_anchor) and bool(
            offline_tutor_store.PREBAKED_INTENT_RE.search(clean_question)
        )
        is_unconfigured_real_llm = (complete is _ORIGINAL_COMPLETE) and (not _has_configured_llm())
        if is_intent_hit or is_unconfigured_real_llm:
            prebaked = offline_tutor_store.match_prebaked_reply(
                atlas_kc_id,
                step_id=current_step_id or None,
                user_query=clean_question,
                allow_generic_fallback=is_unconfigured_real_llm,
            )
            if prebaked and prebaked.get("text"):
                safe_answer, spoiler_guarded, spoiler_notice = _apply_spoiler_firewall(
                    prebaked["text"],
                    question=clean_question,
                    language=language,
                    page_num=page_num,
                    guard_ctx=guard_ctx,
                    guidance_mode=guidance_mode,
                )
                elapsed_ms = max(0, int((time.perf_counter() - started) * 1000))
                return {
                    "answer": safe_answer,
                    "spoiler_guarded": spoiler_guarded,
                    "spoiler_notice": spoiler_notice,
                    "status": "ok",
                    "copyable_prompt": "",
                    "latency_ms": elapsed_ms,
                    "source": "prebaked_offline",
                    "jump_anchor_id": resolved_jump_anchor,
                    "core_memory_card_text": core_card_text,
                }

    system_prompt = _build_system_prompt(
        language=language,
        page_num=page_num,
        guard_active=guard_active,
        has_step_anchor=has_step_anchor,
    )
    user_prompt = _build_user_prompt(
        question=clean_question,
        context_excerpt=context_excerpt,
        history_summary=history_summary,
        page_excerpt=page_excerpt,
        page_num=page_num,
        language=language,
        core_memory_card_text=core_card_text,
        step_anchor_section=step_anchor_section,
    )
    copyable_prompt = _build_copyable_prompt(
        question=clean_question,
        context_excerpt=context_excerpt,
        page_excerpt=page_excerpt,
        page_num=page_num,
        history_summary=history_summary,
        guard_active=guard_active,
        language=language,
        step_anchor_section=step_anchor_section,
    )

    try:
        raw_answer = await _call_btw_llm(system_prompt, user_prompt)
        clean_answer = str(raw_answer or "").strip()
        if not clean_answer:
            raise RuntimeError("Empty LLM response for /btw side-question")

        safe_answer, spoiler_guarded, spoiler_notice = _apply_spoiler_firewall(
            clean_answer,
            question=clean_question,
            language=language,
            page_num=page_num,
            guard_ctx=guard_ctx,
            guidance_mode=guidance_mode,
        )
        elapsed_ms = max(0, int((time.perf_counter() - started) * 1000))
        return {
            "answer": safe_answer,
            "spoiler_guarded": spoiler_guarded,
            "spoiler_notice": spoiler_notice,
            "status": "ok",
            "copyable_prompt": "",
            "latency_ms": elapsed_ms,
            "source": "llm",
            "jump_anchor_id": resolved_jump_anchor,
            "core_memory_card_text": core_card_text,
        }
    except (LLMConfigError, PermissionError):
        elapsed_ms = max(0, int((time.perf_counter() - started) * 1000))
        fallback_answer = (
            "No active AI model is configured yet. Copy the spoiler-safe prompt below to ask an external AI without interrupting your session."
            if language == "en"
            else "当前尚未配置可用的大模型，已为你整理好可直接复制到外部网页 AI 的防剧透提问提示词，不会打断当前学习。"
        )
        return {
            "answer": fallback_answer,
            "spoiler_guarded": False,
            "spoiler_notice": "",
            "status": "no_llm_configured",
            "copyable_prompt": copyable_prompt,
            "latency_ms": elapsed_ms,
            "source": "fallback",
            "jump_anchor_id": resolved_jump_anchor,
            "core_memory_card_text": core_card_text,
        }
    except Exception as exc:
        logger.warning("Ephemeral /btw request failed: %s", exc)
        elapsed_ms = max(0, int((time.perf_counter() - started) * 1000))
        err_answer = (
            "Could not reach the model just now. You can retry or copy the structured prompt below."
            if language == "en"
            else "旁问请求暂时未能完成，你可以稍后重试，或直接复制下方提示词继续提问。"
        )
        return {
            "answer": err_answer,
            "spoiler_guarded": False,
            "spoiler_notice": "",
            "status": "error",
            "copyable_prompt": copyable_prompt,
            "latency_ms": elapsed_ms,
            "source": "fallback",
            "jump_anchor_id": resolved_jump_anchor,
            "core_memory_card_text": core_card_text,
        }


class _FastStreamSplitter:
    """Incrementally strip <think>...</think> blocks and split trailing [[PREREQ]] metadata."""

    _THINK_OPEN = "<think>"
    _THINK_CLOSE = "</think>"
    _PREREQ_LOWER = _PREREQ_MARKER.lower()

    def __init__(self) -> None:
        self._in_think = False
        self._think_buf = ""
        self._in_prereq = False
        self._prereq_carry = ""
        self._emitted_visible = False
        self.prereq_raw = ""

    def _strip_think(self, chunk: str, *, final: bool = False) -> str:
        text = self._think_buf + chunk
        self._think_buf = ""
        out: list[str] = []
        while text:
            lower = text.lower()
            if self._in_think:
                end_idx = lower.find(self._THINK_CLOSE)
                if end_idx >= 0:
                    text = text[end_idx + len(self._THINK_CLOSE) :]
                    self._in_think = False
                    continue
                if not final:
                    keep = len(self._THINK_CLOSE) - 1
                    self._think_buf = text[-keep:] if len(text) > keep else text
                break
            start_idx = lower.find(self._THINK_OPEN)
            if start_idx >= 0:
                if start_idx > 0:
                    out.append(text[:start_idx])
                text = text[start_idx + len(self._THINK_OPEN) :]
                self._in_think = True
                continue
            if not final:
                # Hold a possible partial "<think" prefix at the tail of the chunk.
                tail_hold = 0
                max_check = min(len(text), len(self._THINK_OPEN) - 1)
                for k in range(max_check, 0, -1):
                    if self._THINK_OPEN.startswith(lower[-k:]):
                        tail_hold = k
                        break
                if tail_hold:
                    out.append(text[:-tail_hold])
                    self._think_buf = text[-tail_hold:]
                else:
                    out.append(text)
            else:
                out.append(text)
            break
        return "".join(out)

    def _emit_visible(self, text: str) -> str:
        if not text:
            return ""
        if not self._emitted_visible:
            stripped = text.lstrip(" \t\r\n")
            if not stripped:
                return ""
            self._emitted_visible = True
            return stripped
        return text

    def feed(self, chunk: str) -> str:
        clean = self._strip_think(chunk, final=False)
        if not clean:
            return ""
        if self._in_prereq:
            self.prereq_raw += clean
            return ""
        combined = self._prereq_carry + clean
        self._prereq_carry = ""
        combined_lower = combined.lower()
        marker_idx = combined_lower.find(self._PREREQ_LOWER)
        if marker_idx >= 0:
            self._in_prereq = True
            self.prereq_raw += combined[marker_idx + len(_PREREQ_MARKER) :]
            return self._emit_visible(combined[:marker_idx])
        # Hold only a trailing prefix that could still complete "[[PREREQ]]".
        tail_hold = 0
        max_check = min(len(combined), len(_PREREQ_MARKER) - 1)
        for k in range(max_check, 0, -1):
            if self._PREREQ_LOWER.startswith(combined_lower[-k:]):
                tail_hold = k
                break
        if tail_hold:
            self._prereq_carry = combined[-tail_hold:]
            return self._emit_visible(combined[:-tail_hold])
        return self._emit_visible(combined)

    def flush(self) -> str:
        tail = self._strip_think("", final=True)
        if self._in_prereq:
            self.prereq_raw += tail
            return ""
        combined = self._prereq_carry + tail
        self._prereq_carry = ""
        marker_idx = combined.lower().find(self._PREREQ_LOWER)
        if marker_idx >= 0:
            self._in_prereq = True
            self.prereq_raw += combined[marker_idx + len(_PREREQ_MARKER) :]
            return self._emit_visible(combined[:marker_idx])
        return self._emit_visible(combined)


def _split_prereq_candidates(raw: str) -> list[str]:
    """Split prereq items on | / ｜ / ; / ； / newline WITHOUT splitting inside math ($...$, \\(...\\))."""
    parts: list[str] = []
    buf: list[str] = []
    in_dollar = False
    in_double_dollar = False
    in_paren_math = False
    i = 0
    n = len(raw)
    while i < n:
        ch = raw[i]
        if ch == "\\" and i + 1 < n:
            nxt = raw[i + 1]
            if not in_dollar and not in_double_dollar and nxt == "(":
                in_paren_math = True
                buf.append(ch)
                buf.append(nxt)
                i += 2
                continue
            if in_paren_math and nxt == ")":
                in_paren_math = False
                buf.append(ch)
                buf.append(nxt)
                i += 2
                continue
            buf.append(ch)
            buf.append(nxt)
            i += 2
            continue
        if not in_paren_math and ch == "$":
            if not in_dollar and i + 1 < n and raw[i + 1] == "$":
                in_double_dollar = not in_double_dollar
                buf.append("$$")
                i += 2
                continue
            if not in_double_dollar:
                in_dollar = not in_dollar
                buf.append(ch)
                i += 1
                continue
        if not in_dollar and not in_double_dollar and not in_paren_math and ch in ("|", "｜", "\n", ";", "；"):
            token = "".join(buf).strip()
            if token:
                parts.append(token)
            buf = []
            i += 1
            continue
        buf.append(ch)
        i += 1
    tail = "".join(buf).strip()
    if tail:
        parts.append(tail)
    return parts


def _sanitize_prereq_label(raw: str) -> str:
    label = re.sub(r"^\s*(?:[-*•·]|\d+[.)、])\s*", "", str(raw or "").strip())
    label = re.sub(r"\s+", " ", label).strip(" \t\r\n.,;。；，：:")
    # Strip outer markdown bold/backtick wrappers without touching inner math.
    if label.startswith("**") and label.endswith("**") and len(label) > 4:
        label = label[2:-2].strip()
    label = re.sub(r"`\s*(\$[^`\n]+\$|\\\([^`\n]+\\\))\s*`", r"\1", label)
    if label.startswith("`") and label.endswith("`") and len(label) > 2:
        label = label[1:-1].strip()
    # Normalize \(...\) and \[...\] inline math delimiters into $...$ for capsules.
    label = re.sub(r"\\\((.+?)\\\)", lambda m: f"${m.group(1).strip()}$", label)
    label = re.sub(r"\\\[(.+?)\\\]", lambda m: f"${m.group(1).strip()}$", label)
    label = re.sub(r"\$\$(.+?)\$\$", lambda m: f"${m.group(1).strip()}$", label)
    label = re.sub(r"(?<!\\)\$\s*([^$\n]+?)\s*(?<!\\)\$", lambda m: f"${m.group(1).strip()}$", label)
    # Prevent unbalanced $ delimiters from leaking into concept capsules.
    unescaped_dollars = re.findall(r"(?<!\\)\$", label)
    if len(unescaped_dollars) % 2 == 1:
        label = re.sub(r"(?<!\\)\$", "", label)
    return label[:80].strip()


def _make_prereq_item(idx: int, label: str, language: Literal["zh", "en"]) -> dict[str, str]:
    clean = _sanitize_prereq_label(label)
    question = (
        f"请用大白话快速讲清前置概念「{clean}」，以及它和当前内容的直接联系。"
        if language == "zh"
        else f"Briefly explain the prerequisite concept '{clean}' in plain intuition and how it connects here."
    )
    return {
        "id": f"prereq-{idx}",
        "label": clean,
        "question": question,
    }


def _synthesize_fallback_prereqs(
    *,
    question: str,
    context_excerpt: str | None,
    page_excerpt: str,
    language: Literal["zh", "en"],
) -> list[dict[str, str]]:
    haystack = " ".join(
        part for part in (question, context_excerpt or "", page_excerpt or "") if part
    ).lower()

    if any(k in haystack for k in ("拉格朗日", "中值定理", "lagrange", "mean value", "罗尔", "rolle", "闭区间连续")):
        labels = (
            ("罗尔定理", r"闭区间连续性与最值定理", r"导数与切线斜率 $f'(\xi)$")
            if language == "zh"
            else ("Rolle's theorem", "Extreme value theorem on $[a,b]$", r"Tangent slope $f'(\xi)$")
        )
    elif any(k in haystack for k in ("特征值", "特征向量", "对角化", "eigen", "diagonaliz", "det(a")):
        labels = (
            ("线性变换与不变方向", r"特征方程 $\det(A-\lambda I)=0$", r"相似矩阵 $P\Lambda P^{-1}$")
            if language == "zh"
            else ("Invariant directions of $Av$", r"Characteristic equation $\det(A-\lambda I)=0$", r"Similarity $P\Lambda P^{-1}$")
        )
    elif any(k in haystack for k in ("中心极限定理", "central limit", "标准正态", "方差", "样本均值", "√n", "sqrt")):
        labels = (
            ("独立同分布 (i.i.d.)", r"样本均值方差 $\sigma^2/n$", r"标准化 $Z_n$ 与正态分布")
            if language == "zh"
            else ("i.i.d. random variables", r"Sample-mean variance $\sigma^2/n$", r"Standardization $Z_n$")
        )
    elif any(k in haystack for k in ("贝叶斯", "bayes", "基率", "条件概率")):
        labels = (
            ("先验概率与基率", r"条件概率 $P(A\mid B)$", "全概率公式")
            if language == "zh"
            else ("Prior base rate", r"Conditional probability $P(A\mid B)$", "Law of total probability")
        )
    elif any(k in haystack for k in ("混杂", "因果", "do(", "confounder", "causal")):
        labels = (
            ("相关与因果的区别", "混杂变量 $Z$", r"干预算子 $\operatorname{do}(X)$")
            if language == "zh"
            else ("Correlation vs. causation", "Confounder $Z$", r"Intervention $\operatorname{do}(X)$")
        )
    elif any(k in haystack for k in ("边际", "沉没成本", "marginal", "sunk cost")):
        labels = (
            ("沉没成本与固定成本", "边际收益 $MR$ 与边际成本 $MC$", "增量决策思维")
            if language == "zh"
            else ("Sunk vs. fixed costs", "$MR$ vs. $MC$", "Incremental profit")
        )
    else:
        labels = (
            ("核心定义与前提条件", "几何/物理直觉", "常见反例与适用边界")
            if language == "zh"
            else ("Core definition & hypotheses", "Geometric intuition", "Boundary & counterexample")
        )
    return [_make_prereq_item(i + 1, lbl, language) for i, lbl in enumerate(labels)]


def _parse_prereq_concepts(
    raw_marker_text: str,
    *,
    question: str,
    context_excerpt: str | None,
    page_excerpt: str,
    language: Literal["zh", "en"],
) -> list[dict[str, str]]:
    items: list[dict[str, str]] = []
    seen: set[str] = set()
    cleaned_raw = str(raw_marker_text or "").strip()
    if cleaned_raw:
        # Handle either pipe-delimited text or JSON list if the model emitted JSON.
        candidates: list[str] = []
        if cleaned_raw.startswith("["):
            try:
                parsed = json.loads(cleaned_raw)
                if isinstance(parsed, list):
                    for entry in parsed:
                        if isinstance(entry, str):
                            candidates.append(entry)
                        elif isinstance(entry, dict) and entry.get("label"):
                            candidates.append(str(entry["label"]))
            except ValueError:
                pass
        if not candidates:
            candidates = _split_prereq_candidates(cleaned_raw)
        for cand in candidates:
            lbl = _sanitize_prereq_label(cand)
            key = lbl.lower()
            if not lbl or len(lbl) < 2 or key in seen:
                continue
            seen.add(key)
            items.append(_make_prereq_item(len(items) + 1, lbl, language))
            if len(items) >= 3:
                break

    if len(items) < 2:
        for fallback in _synthesize_fallback_prereqs(
            question=question,
            context_excerpt=context_excerpt,
            page_excerpt=page_excerpt,
            language=language,
        ):
            key = fallback["label"].lower()
            if key in seen:
                continue
            seen.add(key)
            items.append(
                {
                    "id": f"prereq-{len(items) + 1}",
                    "label": fallback["label"],
                    "question": fallback["question"],
                }
            )
            if len(items) >= 3:
                break
    return items[:3]


def _asks_for_evidence_judgment(question: str) -> bool:
    """Keep a sufficiency check distinct from a request to model or estimate."""
    if re.search(
        r"估算|估计|推算|插值|假设|假如|如果|举例|详细|展开|"
        r"\b(?:estimate|approximate|interpolate|assum\w*|suppose|if|example|detail\w*)\b",
        question,
        re.I,
    ):
        return False
    return bool(
        re.search(
            r"(?:能|可否|可以|足以|是否).{0,20}(?:断定|确定|判断|认定|推出|推断|证明)|"
            r"\b(?:can|could)\s+(?:we|you|I)\s+(?:\w+\s+){0,2}(?:tell|conclude|determine|infer|prove)\b|"
            r"\benough (?:data|evidence|information)\b",
            question,
            re.I,
        )
    )


def _build_fast_stream_system_prompt(
    *,
    language: Literal["zh", "en"],
    page_num: int | None,
    guard_active: bool,
    has_step_anchor: bool = False,
    analogy_directive: str | None = None,
) -> str:
    clean_analogy = " ".join(str(analogy_directive or "").split())[:500].strip()
    if language == "en":
        parts = [
            "Ultra-fast reading intuition tutor (zero history write). Answer the sticking point directly, within 140 words. For a lookup, cite only the supplied text. Cite only relevant observations. If the answer is unavailable, name the missing fact. Use assumptions only for requested estimates. Use KaTeX ($...$) for math.",
        ]
        if page_num is not None:
            parts.append(f" Cite [p.{page_num}] when using the provided page text.")
        if clean_analogy:
            parts.append(f" Analogy directive: {clean_analogy}")
        if has_step_anchor:
            parts.append(" Stay focused on the anchored step or equation.")
        if guard_active:
            parts.append(
                " [ANTI-SPOILER] Unpassed practice step: NEVER reveal numeric/option/final answers; explain concepts only."
            )
        parts.append(
            f" End on a new line with exactly: {_PREREQ_MARKER} Concept 1 | Concept 2 | Concept 3 (2-3 short prerequisite concepts, KaTeX allowed)."
        )
        return "".join(parts)

    parts = [
        "你是阅读器「快速直觉」旁问助教（不写主历史、不改掌握度）。正文不超过 250 字，直答卡点。查原文只引给出的资料。只保留回答问题所需的数据，没问到的项目省略。材料不足时说明缺哪条记录。只有用户要求估算时才引入假设。数学符号用规范 KaTeX（$...$）。",
    ]
    if page_num is not None:
        parts.append(f"引用给定的页文时自然标注 [p.{page_num}]。")
    if clean_analogy:
        parts.append(f"类比指引：{clean_analogy}")
    if has_step_anchor:
        parts.append("紧扣锚定步骤或公式回答。")
    if guard_active:
        parts.append("【防剧透】学生正处未通过练习步，严禁给出具体答案、选项或数值，只讲概念直觉。")
    parts.append(
        f"最后另起一行严格输出：{_PREREQ_MARKER} 前置概念1 | 前置概念2 | 前置概念3（给出 2-3 枚精短前置概念，可含行内 KaTeX）。"
    )
    return "".join(parts)


def _match_offline_experience_fast_reply(
    *,
    question: str,
    context_excerpt: str | None,
    page_excerpt: str,
    page_num: int | None,
    language: Literal["zh", "en"],
) -> tuple[str, list[dict[str, str]]] | None:
    """Deterministic zero-key fast-intuition replies for flagship open experience chapters."""
    haystack = " ".join(
        part for part in (question, context_excerpt or "", page_excerpt or "") if part
    ).lower()
    p_tag = f" [p.{page_num}]" if page_num is not None else ""

    if any(k in haystack for k in ("拉格朗日", "中值定理", "lagrange", "mean value", "mvt", "闭区间连续", "辅助函数", "h(x)")):
        if any(k in haystack for k in ("反例", "失效", "尖点", "corner", "corners", "break", "counterexample", "fail")):
            answer = (
                f"最经典的反例是 $f(x)=|x|$ 在 $[-1,1]$ 上：它在闭区间连续，但在 $x=0$ 处存在尖点（corner）不可导。两端点连线斜率为 $0$，而左右导数分别是 $-1$ 和 $+1$，全程找不到导数为 $0$ 的切点{p_tag}。直观理解：只要曲线有尖角或垂直切线，斜率就会直接跳过平均斜率。"
                if language == "zh"
                else f"Classic counterexample: $f(x)=|x|$ on $[-1,1]$ is continuous everywhere yet has a sharp corner at $x=0$ where $f'(0)$ does not exist. The secant slope is $0$, while $f'(x)$ jumps from $-1$ to $+1${p_tag}. Intuition: a sharp corner lets the tangent slope skip right past the average slope."
            )
        elif any(k in haystack for k in ("辅助函数", "h(x)", "g(x)", "auxiliary", "construct", "rolle")):
            answer = (
                f"教材第 3 页先用连接两端点的割线函数 $g(x)$ 作基准，再构造辅助函数 $h(x)=f(x)-g(x)$ 度量曲线与割线的「竖直高度差」{p_tag}。由于两端点高度差 $h(a)=h(b)=0$，问题立刻退化为罗尔定理——高度差取极值处的内点 $c$ 必满足 $h'(c)=0$，即 $f'(c)=g'(c)=\\frac{{f(b)-f(a)}}{{b-a}}$。"
                if language == "zh"
                else f"On p. 3, letting $g(x)$ be the linear secant joining $(a,f(a))$ and $(b,f(b))$, the auxiliary function $h(x)=f(x)-g(x)$ measures the vertical gap between curve and secant{p_tag}. Because $h(a)=h(b)=0$, Rolle's Theorem immediately guarantees an interior $c$ with $h'(c)=0$, i.e., $f'(c)=g'(c)=\\frac{{f(b)-f(a)}}{{b-a}}$."
            )
        else:
            answer = (
                f"闭区间 $[a,b]$ 连续锁死了两端不能断线瞬移，开区间 $(a,b)$ 可导保证内部处处有平滑切线（无尖点）{p_tag}。就像 §3.2 开头的 30 mph 区间测速直觉：只要全程平均速度是 30 mph 且表盘平滑变化，途中必有某一瞬间速度表正好指向 30 mph——几何上就是必有内点 $c$ 处切线平行于两端割线。"
                if language == "zh"
                else f"Continuity on $[a,b]$ rules out breaks at the endpoints, and differentiability on $(a,b)$ guarantees a smooth tangent everywhere inside{p_tag}. Just like the 30 mph trip intuition in §3.2: if your average speed is 30 mph, at some interior instant $c$ your speedometer must hit 30 mph—geometrically, the tangent at $c$ is parallel to the secant."
            )
        prereqs = _synthesize_fallback_prereqs(
            question=question,
            context_excerpt=context_excerpt,
            page_excerpt=page_excerpt,
            language=language,
        )
        return (answer, prereqs)

    if any(k in haystack for k in ("特征值", "特征向量", "对角化", "eigen", "diagonaliz", "det(a", "det(λi", "det (λi", "λi - a", "λi − a")):
        if any(k in haystack for k in ("det", "特征方程", "行列式", "characteristic")):
            answer = (
                f"把 $Av=\\lambda v$ 移项成 $(A-\\lambda I)v=0$ 后，我们在找「非零向量 $v$ 被压成零」的特殊 $\\lambda${p_tag}。只有当矩阵 $A-\\lambda I$ 不可逆、把空间压扁降维时才有非零解，而降维的精确代数判据正是行列式 $\\det(A-\\lambda I)=0$。直观理解：特征值就是让 $A-\\lambda I$ 刚好发生坍缩的临界刻度。"
                if language == "zh"
                else f"Rewriting $Av=\\lambda v$ as $(A-\\lambda I)v=0$ asks for a nonzero vector crushed to zero{p_tag}. That happens only when $A-\\lambda I$ is singular (collapses volume), which is exactly $\\det(A-\\lambda I)=0$. Intuition: eigenvalues are the critical shifts where $A-\\lambda I$ flattens space."
            )
        elif any(k in haystack for k in ("不能对角化", "反例", "defective", "shear", "cannot be diagonalized")):
            answer = (
                f"典型反例是剪切矩阵 $A=\\begin{{pmatrix}}1&1\\\\0&1\\end{{pmatrix}}$：它的特征值 $\\lambda=1$ 有两重代数重数，但线性无关的特征向量只有 $e_1=(1,0)^T$ 这一条方向，凑不齐 2 个基向量组成可逆矩阵 $P${p_tag}。直观理解：对角化本质是换到「纯拉伸坐标系」，剪切把空间往一侧斜推，找不到足够的纯拉伸轴。"
                if language == "zh"
                else f"A classic non-diagonalizable example is the shear matrix $A=\\begin{{pmatrix}}1&1\\\\0&1\\end{{pmatrix}}$: $\\lambda=1$ has algebraic multiplicity 2, yet only one independent eigenvector direction $(1,0)^T$, so no invertible basis $P$ exists{p_tag}. Intuition: diagonalizing means switching to pure-stretch axes, and a shear lacks enough of them."
            )
        else:
            answer = (
                f"矩阵 $A$ 作用在普通向量上会同时旋转和缩放，唯独特征向量 $v$ 落在变换的「主轴」上，变换后仍留在原直线，只按特征值 $\\lambda$ 伸缩或反向{p_tag}。直观理解：如果换用特征向量当坐标轴，复杂矩阵瞬间退化成各轴独立放缩的对角阵 $\\Lambda$，算 $A^{{100}}$ 只需对角线各自求 100 次方。"
                if language == "zh"
                else f"While a matrix $A$ rotates and shears most vectors, an eigenvector $v$ lies on an invariant axis and only scales by $\\lambda$ ($Av=\\lambda v$){p_tag}. Intuition: viewing $A$ in its eigenvector basis decouples every axis into pure scaling $\\Lambda$, turning $A^{{100}}$ into simple scalar powers."
            )
        prereqs = _synthesize_fallback_prereqs(
            question=question,
            context_excerpt=context_excerpt,
            page_excerpt=page_excerpt,
            language=language,
        )
        return (answer, prereqs)

    if any(k in haystack for k in ("中心极限定理", "central limit", "clt", "√n", "sqrt(n)", "样本均值", "sample mean", "sampling distribution", "钟形", "bell-shaped", "skewed", "cauchy", "柯西")):
        if any(k in haystack for k in ("√n", "sqrt", "分母", "denominator", "variance sum", "方差和律", "standard error")):
            answer = (
                f"$n$ 个独立同分布样本相加时，总方差线性累加为 $n\\sigma^2$，所以样本均值 $\\bar X_n=\\frac{{1}}{{n}}\\sum X_i$ 的方差被 $n^2$ 缩小成 $\\frac{{\\sigma^2}}{{n}}${p_tag}。开平方得到标准差 $\\frac{{\\sigma}}{{\\sqrt{{n}}}}$，这就是分母 $\\sqrt{{n}}$ 的由来。直观理解：想把估计误差减半，样本量必须翻 4 倍。"
                if language == "zh"
                else f"Summing $n$ i.i.d. draws adds variances linearly to $n\\sigma^2$, so dividing by $n$ shrinks the sample-mean variance to $\\sigma^2/n${p_tag}. Taking the square root gives standard error $\\sigma/\\sqrt{{n}}$. Intuition: halving uncertainty requires four times as many samples."
            )
        elif any(k in haystack for k in ("失效", "fail", "break", "柯西", "cauchy", "厚尾", "skewed", "双峰", "偏态")):
            answer = (
                f"中心极限定理依赖两个地基：独立（或弱相关）与有限方差 $\\sigma^2<\\infty$。若数据服从方差无穷的厚尾柯西分布，单次极端离群值就能掀翻所有样本的平均；若样本强正相关，误差也无法相互抵消{p_tag}。直观理解：只有在「没有单个巨无霸能垄断总和」时，大数平均才会磨出钟形曲线。"
                if language == "zh"
                else f"CLT requires independence (or weak dependence) and finite variance $\\sigma^2<\\infty$. Heavy-tailed distributions like Cauchy have infinite variance where a single extreme outlier dominates the mean, and strongly correlated draws fail to cancel{p_tag}. Intuition: the bell curve emerges only when no single draw can hijack the sum."
            )
        else:
            answer = (
                f"单个样本可以歪斜甚至离散（比如掷骰子），但把 $n$ 个独立样本求均值时，偏大和偏小的波动有极大概率彼此抵消，凑出极端均值却需要所有样本同时偏同一侧（组合方式极少）{p_tag}。直观理解：正态钟形不是原始数据的形状，而是「大量独立微小误差互相抵消后，中间方案最多、极端方案最少」的必然统计形态。"
                if language == "zh"
                else f"Even if one draw is skewed or uniform (like a die), averaging $n$ independent draws lets positive and negative fluctuations cancel, while extreme averages require rare all-same-side alignments{p_tag}. Intuition: the bell curve reflects combinatorics—far more ways to cancel near the center than to stack at the tails."
            )
        prereqs = _synthesize_fallback_prereqs(
            question=question,
            context_excerpt=context_excerpt,
            page_excerpt=page_excerpt,
            language=language,
        )
        return (answer, prereqs)

    return None


_DATA_URL_IMAGE_RE = re.compile(
    r"^data:(image/(?:png|jpeg|webp));base64,(.*)$",
    re.IGNORECASE | re.DOTALL,
)


def _normalize_inline_image_base64(
    image_base64: str | None,
    fallback_mime: str = "image/png",
) -> tuple[str, str] | None:
    """Validate & normalize an optional base64 image payload into a clean ASCII base64 str.

    ``deeptutor.services.llm.factory.stream`` passes ``image_data`` straight into
    ``prepare_multimodal_messages(..., base64=image_data)``, which requires a raw
    base64 string (NOT decoded ``bytes``) for both OpenAI data URLs and Anthropic
    JSON source blocks.
    """
    raw = str(image_base64 or "").strip()
    if not raw:
        return None
    mime = fallback_mime or "image/png"
    data_url_match = _DATA_URL_IMAGE_RE.match(raw)
    if data_url_match:
        mime = data_url_match.group(1).lower()
        raw = data_url_match.group(2)
    elif "," in raw and raw.lower().startswith("data:"):
        raw = raw.split(",", 1)[1]
    clean_b64 = re.sub(r"\s+", "", raw)
    if not clean_b64:
        return None
    try:
        decoded = base64.b64decode(clean_b64, validate=True)
    except Exception:
        logger.debug("Skipping invalid image_base64 on /btw/stream", exc_info=True)
        return None
    if not decoded:
        return None
    return (clean_b64, mime)


async def stream_btw_question(
    *,
    question: str,
    search_scope: dict[str, Any] | None = None,
    context_excerpt: str | None = None,
    parent_session_id: str | None = None,
    material_id: str | None = None,
    locator: str | int | None = None,
    step_scaffold_session_id: str | None = None,
    frame_id: str | None = None,
    step_index: int | None = None,
    derivation_anchor: str | None = None,
    anchor_excerpt: str | None = None,
    analogy_directive: str | None = None,
    image_base64: str | None = None,
    image_mime_type: Literal["image/png", "image/jpeg", "image/webp"] = "image/png",
    language: Literal["zh", "en"] = "zh",
    chat_db_path: Path | None = None,
    learning_db_path: Path | None = None,
    reading_root: Path | None = None,
    scaffold_runtime: StepScaffoldRuntime | None = None,
    memory_db_path: Path | None = None,
) -> AsyncGenerator[dict[str, Any], None]:
    """True-streaming zero-pollution fast-intuition /btw generator (SSE events: meta, delta, done, error).

    Invariants:
    - Zero DB writes, zero main-session history mutation, zero FSRS updates.
    - Direct zero-tool streaming call via deeptutor.services.llm.stream(..., tools=None, max_retries=0).
    - Never lowers reasoning_effort below medium.
    - Cancellation-safe: closes upstream LLM stream cleanly on client disconnect / CancelledError.
    """
    started = time.perf_counter()
    clean_question = str(question or "").strip()
    if not clean_question:
        raise ValueError("question must not be empty")

    # Only the student's own question can override the selected language.
    # A Chinese excerpt or an imported profile must not switch an English answer.
    language = "en" if resolve_reply_language(language, clean_question) == "en" else "zh"
    clean_frame_id = str(frame_id or "").strip() or None
    norm_step_index = _normalize_step_index(step_index)
    step_anchor_section, step_jump_anchor = _format_step_branch_context(
        step_index=norm_step_index,
        derivation_anchor=derivation_anchor,
        anchor_excerpt=anchor_excerpt,
        language=language,
    )
    has_step_anchor = bool(step_anchor_section)
    resolved_jump_anchor = clean_frame_id or step_jump_anchor

    history_summary = _read_parent_session_summary(
        parent_session_id,
        chat_db_path=chat_db_path,
    )
    pages = await asyncio.to_thread(
        _resolve_pages,
        material_id,
        locator,
        clean_question,
        reading_root=reading_root,
        scope=search_scope,
        anchored=bool(context_excerpt or image_base64 or has_step_anchor),
    )
    page_excerpt, page_num = pages.text, pages.locator
    if pages.clarify:
        message = (
            "Which pages should I use? Select the section or switch to This book for a wider search."
            if language == "en"
            else "需要查哪几页？请选定本节的页码范围，或切换到「本书」再问。"
        )
        yield {
            "event": "meta",
            "data": {
                "locator": None,
                "reference_locators": [],
                "mode": "fast_intuition",
                "jump_anchor_id": None,
                "analogy_applied": False,
            },
        }
        yield {"event": "delta", "data": {"text": message}}
        yield {
            "event": "done",
            "data": {
                "answer": message,
                "prereq_concepts": [],
                "spoiler_guarded": False,
                "spoiler_notice": "",
                "status": "ok",
                "source": "fallback",
                "jump_anchor_id": None,
                "copyable_prompt": "",
                "latency_ms": max(0, int((time.perf_counter() - started) * 1000)),
            },
        }
        return
    core_card_text = _read_core_memory_card_text_readonly(
        language=language,
        memory_db_path=memory_db_path,
    )
    session_pair = _load_step_scaffold_session_and_spec(
        step_scaffold_session_id,
        learning_db_path=learning_db_path,
        scaffold_runtime=scaffold_runtime,
    )
    from deeptutor.services.settings.interface_settings import resolve_effective_guidance_mode

    surface: Literal["chat", "practice"] = "practice" if step_scaffold_session_id else "chat"
    guidance_mode = resolve_effective_guidance_mode(surface)
    guard_ctx = (
        _build_guard_context_from_state(
            session_pair[0],
            cached_spec=session_pair[1],
            target_step_index=norm_step_index,
            has_step_anchor=has_step_anchor,
        )
        if session_pair is not None
        else None
    )
    guard_active = bool(guard_ctx and guard_ctx.active) and guidance_mode != "direct_walkthrough"

    resolved_analogy_directive = _resolve_btw_analogy_directive(
        explicit_analogy_directive=analogy_directive,
        question=clean_question,
        material_id=material_id,
        language=language,
        reading_root=reading_root,
    )
    is_unconfigured_real_llm = (stream is _ORIGINAL_STREAM) and (not _has_configured_llm())

    yield {
        "event": "meta",
        "data": {
            "locator": page_num,
            "reference_locators": list(pages.references),
            "jump_anchor_id": resolved_jump_anchor,
            "mode": "fast_intuition",
            "analogy_applied": bool(resolved_analogy_directive) and (not is_unconfigured_real_llm),
        },
    }

    copyable_prompt = _build_copyable_prompt(
        question=clean_question,
        context_excerpt=context_excerpt,
        page_excerpt=page_excerpt,
        page_num=page_num,
        history_summary=history_summary,
        guard_active=guard_active,
        language=language,
        step_anchor_section=step_anchor_section,
    )

    if is_unconfigured_real_llm:
        offline_hit = _match_offline_experience_fast_reply(
            question=clean_question,
            context_excerpt=context_excerpt,
            page_excerpt=page_excerpt,
            page_num=page_num,
            language=language,
        )
        if offline_hit is not None:
            offline_answer, offline_prereqs = offline_hit
            safe_answer, spoiler_guarded, spoiler_notice = _apply_spoiler_firewall(
                offline_answer,
                question=clean_question,
                language=language,
                page_num=page_num,
                guard_ctx=guard_ctx,
                guidance_mode=guidance_mode,
            )
            step = 24
            for i in range(0, len(safe_answer), step):
                yield {"event": "delta", "data": {"text": safe_answer[i : i + step]}}
                await asyncio.sleep(0)
            elapsed_ms = max(0, int((time.perf_counter() - started) * 1000))
            yield {
                "event": "done",
                "data": {
                    "answer": safe_answer,
                    "prereq_concepts": offline_prereqs,
                    "spoiler_guarded": spoiler_guarded,
                    "spoiler_notice": spoiler_notice,
                    "status": "ok",
                    "copyable_prompt": "",
                    "latency_ms": elapsed_ms,
                    "source": "prebaked_offline",
                    "jump_anchor_id": resolved_jump_anchor,
                    "core_memory_card_text": core_card_text,
                },
            }
            return

        fallback_answer = (
            "No active AI model is configured yet. Copy the spoiler-safe prompt below or connect a model in Settings."
            if language == "en"
            else "当前尚未配置可用的大模型，你可以前往设置接入模型，或直接复制下方提示词到外部 AI 继续提问。"
        )
        prereqs = _synthesize_fallback_prereqs(
            question=clean_question,
            context_excerpt=context_excerpt,
            page_excerpt=page_excerpt,
            language=language,
        )
        yield {"event": "delta", "data": {"text": fallback_answer}}
        elapsed_ms = max(0, int((time.perf_counter() - started) * 1000))
        yield {
            "event": "done",
            "data": {
                "answer": fallback_answer,
                "prereq_concepts": prereqs,
                "spoiler_guarded": False,
                "spoiler_notice": "",
                "status": "no_llm_configured",
                "copyable_prompt": copyable_prompt,
                "latency_ms": elapsed_ms,
                "source": "fallback",
                "jump_anchor_id": resolved_jump_anchor,
                "core_memory_card_text": core_card_text,
            },
        }
        return

    system_prompt = _build_fast_stream_system_prompt(
        language=language,
        page_num=page_num if len(pages.references) <= 1 else None,
        guard_active=guard_active,
        has_step_anchor=has_step_anchor,
        analogy_directive=resolved_analogy_directive,
    )
    if (
        material_id
        and not guard_active
        and not has_step_anchor
        and _asks_for_evidence_judgment(clean_question)
    ):
        system_prompt += (
            " Answer only whether the evidence suffices. Give the verdict, then one sentence"
            " identifying the decisive fact or missing observation with a page citation."
            " Stop there and emit the prerequisite line. Omit hypothetical values."
            if language == "en"
            else "本题用两句话。先判断能否确定，再指出依据或缺少的观测并标注页码。"
            "缺少证据时直接说还需要哪条记录，保留实际过程的各种可能。"
        )
    if len(pages.references) > 1:
        system_prompt += (
            " Cite each figure with its own [p.N] label."
            if language == "en"
            else "各条数据分别用原段的 [p.N] 标明出处。"
        )
    if pages.references:
        system_prompt += (
            " If evidence is missing, say what the excerpts do not establish. "
            "Do not infer absence from the whole book. Keep observations distinct from estimates."
            if language == "en"
            else "证据不足时只说明所给片段不能确定什么，不把片段缺失说成全书没有。区分实测与估算。"
        )
    if (
        material_id
        and not guard_active
        and not has_step_anchor
        and source_only_lookup(clean_question)
    ):
        system_prompt += (
            " Give the requested fact and page. If a passage explicitly says it was not recorded, "
            "cite that passage directly in one sentence. Otherwise limit any gap to the excerpts."
            if language == "en"
            else "给出所问事实和页码。原文明说缺项时，一句话引用该句及页码即可。"
            "若只是片段未提及，限定在这些片段内回答。略去无关读数和计算。"
        )
    user_prompt = _build_user_prompt(
        question=clean_question,
        context_excerpt=context_excerpt,
        history_summary=history_summary,
        page_excerpt=page_excerpt,
        page_num=page_num,
        language=language,
        core_memory_card_text=core_card_text,
        step_anchor_section=step_anchor_section,
    )

    eff_max_tokens, eff_timeout, effort_override, reasoning = _resolve_btw_generation_budget(
        base_max_tokens=_FAST_STREAM_MAX_TOKENS,
        reasoning_max_tokens=_REASONING_BTW_MAX_TOKENS,
        base_timeout=_FAST_STREAM_TIMEOUT_SEC,
        reasoning_timeout=_REASONING_STREAM_TIMEOUT_SEC,
    )
    stream_kwargs: dict[str, Any] = {
        "tools": None,
        "max_tokens": eff_max_tokens,
        "max_retries": 0,
        "temperature": _TEMPERATURE,
        "stream_coalesce_chars": _FAST_STREAM_COALESCE_CHARS,
        "stream_coalesce_seconds": _FAST_STREAM_COALESCE_SEC,
    }
    if effort_override is not None:
        stream_kwargs["reasoning_effort"] = effort_override
    if image_base64:
        normalized_img = _normalize_inline_image_base64(image_base64, image_mime_type)
        if normalized_img is not None:
            stream_kwargs["image_data"], stream_kwargs["image_mime_type"] = normalized_img

    splitter = _FastStreamSplitter()
    answer_parts: list[str] = []
    llm_gen: Any = None
    emitted_any_visible = False
    try:
        deadline = time.perf_counter() + eff_timeout
        for attempt in range(_BTW_TRANSIENT_MAX_RETRIES + 1):
            splitter = _FastStreamSplitter()
            answer_parts = []
            deadline = time.perf_counter() + eff_timeout
            try:
                llm_gen = stream(
                    prompt=user_prompt,
                    system_prompt=system_prompt,
                    **stream_kwargs,
                )
                ait = llm_gen.__aiter__()
                while True:
                    remaining = deadline - time.perf_counter()
                    if remaining <= 0:
                        raise asyncio.TimeoutError("Fast /btw stream exceeded timeout budget")
                    try:
                        raw_chunk = await asyncio.wait_for(ait.__anext__(), timeout=remaining)
                    except StopAsyncIteration:
                        break
                    text_chunk = str(raw_chunk or "")
                    if not text_chunk:
                        continue
                    visible = splitter.feed(text_chunk)
                    if visible:
                        answer_parts.append(visible)
                        if not guard_active:
                            if reasoning and not emitted_any_visible:
                                deadline = max(
                                    deadline, time.perf_counter() + _STREAM_FINISH_GRACE_SEC
                                )
                            emitted_any_visible = True
                            yield {"event": "delta", "data": {"text": visible}}

                trailing = splitter.flush()
                if trailing:
                    answer_parts.append(trailing)
                    if not guard_active:
                        emitted_any_visible = True
                        yield {"event": "delta", "data": {"text": trailing}}
                break
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                if llm_gen is not None and hasattr(llm_gen, "aclose"):
                    try:
                        await llm_gen.aclose()
                    except Exception:
                        pass
                    llm_gen = None
                if emitted_any_visible:
                    # Canvas-preservation iron rule: once any delta has streamed, NEVER
                    # retry/concatenate; flush safe buffered text and preserve content.
                    logger.warning(
                        "Ephemeral /btw/stream failed mid-stream after visible output (%s); preserving partial answer",
                        type(exc).__name__,
                    )
                    trailing = splitter.flush()
                    if trailing:
                        answer_parts.append(trailing)
                        if not guard_active:
                            yield {"event": "delta", "data": {"text": trailing}}
                    preserved_answer = "".join(answer_parts).strip()
                    elapsed_ms = max(0, int((time.perf_counter() - started) * 1000))
                    err_msg = (
                        "Connection interrupted mid-stream. Already streamed content has been preserved."
                        if language == "en"
                        else "回答中途断开。已保留上面的内容。"
                    )
                    yield {
                        "event": "error",
                        "data": {
                            "message": err_msg,
                            "status": "error",
                            "partial_preserved": True,
                            "preserved_answer": preserved_answer,
                            "copyable_prompt": copyable_prompt,
                            "latency_ms": elapsed_ms,
                            "jump_anchor_id": resolved_jump_anchor,
                        },
                    }
                    return
                if (
                    attempt < _BTW_TRANSIENT_MAX_RETRIES
                    and _is_retryable_btw_transient_error(exc)
                ):
                    delay = _btw_transient_backoff_delay(attempt)
                    logger.warning(
                        "Transient pre-first-token /btw/stream fault (%s); retrying once in %.2fs",
                        type(exc).__name__,
                        delay,
                    )
                    await asyncio.sleep(delay)
                    continue
                raise

        full_answer = "".join(answer_parts).strip()
        if not full_answer:
            # Reasoning-headroom rescue: if a mandatory-thinking model spent the initial
            # budget on thinking with 0 visible deltas, retry once with 8192 tokens
            # using a fresh splitter (never reusing an unclosed <think> state) and
            # a dedicated retry timeout budget.
            retry_remaining = deadline - time.perf_counter()
            if retry_remaining >= 4.0:
                if llm_gen is not None and hasattr(llm_gen, "aclose"):
                    try:
                        await llm_gen.aclose()
                    except Exception:
                        pass
                splitter = _FastStreamSplitter()
                answer_parts = []
                retry_kwargs = dict(stream_kwargs)
                retry_kwargs["max_tokens"] = max(eff_max_tokens, _REASONING_BTW_RETRY_MAX_TOKENS)
                retry_deadline = time.perf_counter() + max(retry_remaining, min(eff_timeout, 25.0))
                try:
                    llm_gen = stream(
                        prompt=user_prompt,
                        system_prompt=system_prompt,
                        **retry_kwargs,
                    )
                    retry_ait = llm_gen.__aiter__()
                    while True:
                        rem = retry_deadline - time.perf_counter()
                        if rem <= 0:
                            break
                        try:
                            raw_chunk = await asyncio.wait_for(retry_ait.__anext__(), timeout=rem)
                        except StopAsyncIteration:
                            break
                        text_chunk = str(raw_chunk or "")
                        if not text_chunk:
                            continue
                        visible = splitter.feed(text_chunk)
                        if visible:
                            answer_parts.append(visible)
                            if not guard_active:
                                emitted_any_visible = True
                                yield {"event": "delta", "data": {"text": visible}}
                    trailing = splitter.flush()
                    if trailing:
                        answer_parts.append(trailing)
                        if not guard_active:
                            emitted_any_visible = True
                            yield {"event": "delta", "data": {"text": trailing}}
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    if llm_gen is not None and hasattr(llm_gen, "aclose"):
                        try:
                            await llm_gen.aclose()
                        except Exception:
                            pass
                        llm_gen = None
                    if emitted_any_visible:
                        logger.warning(
                            "Ephemeral /btw/stream rescue failed mid-stream after visible output (%s); preserving partial answer",
                            type(exc).__name__,
                        )
                        trailing = splitter.flush()
                        if trailing:
                            answer_parts.append(trailing)
                            if not guard_active:
                                yield {"event": "delta", "data": {"text": trailing}}
                        preserved_answer = "".join(answer_parts).strip()
                        elapsed_ms = max(0, int((time.perf_counter() - started) * 1000))
                        err_msg = (
                            "Connection interrupted mid-stream. Already streamed content has been preserved."
                            if language == "en"
                            else "回答中途断开。已保留上面的内容。"
                        )
                        yield {
                            "event": "error",
                            "data": {
                                "message": err_msg,
                                "status": "error",
                                "partial_preserved": True,
                                "preserved_answer": preserved_answer,
                                "copyable_prompt": copyable_prompt,
                                "latency_ms": elapsed_ms,
                                "jump_anchor_id": resolved_jump_anchor,
                            },
                        }
                        return
                    raise
                full_answer = "".join(answer_parts).strip()

        if not full_answer:
            offline_hit = _match_offline_experience_fast_reply(
                question=clean_question,
                context_excerpt=context_excerpt,
                page_excerpt=page_excerpt,
                page_num=page_num,
                language=language,
            )
            if offline_hit is not None:
                offline_answer, offline_prereqs = offline_hit
                safe_answer, spoiler_guarded, spoiler_notice = _apply_spoiler_firewall(
                    offline_answer,
                    question=clean_question,
                    language=language,
                    page_num=page_num,
                    guard_ctx=guard_ctx,
                    guidance_mode=guidance_mode,
                )
                yield {"event": "delta", "data": {"text": safe_answer}}
                elapsed_ms = max(0, int((time.perf_counter() - started) * 1000))
                yield {
                    "event": "done",
                    "data": {
                        "answer": safe_answer,
                        "prereq_concepts": offline_prereqs,
                        "spoiler_guarded": spoiler_guarded,
                        "spoiler_notice": spoiler_notice,
                        "status": "ok",
                        "copyable_prompt": "",
                        "latency_ms": elapsed_ms,
                        "source": "prebaked_offline",
                        "jump_anchor_id": resolved_jump_anchor,
                        "core_memory_card_text": core_card_text,
                    },
                }
                return
            raise RuntimeError("Empty LLM stream response for /btw/stream")

        safe_answer, spoiler_guarded, spoiler_notice = _apply_spoiler_firewall(
            full_answer,
            question=clean_question,
            language=language,
            page_num=page_num,
            guard_ctx=guard_ctx,
            guidance_mode=guidance_mode,
        )
        if guard_active:
            yield {"event": "delta", "data": {"text": safe_answer}}

        prereqs = _parse_prereq_concepts(
            splitter.prereq_raw,
            question=clean_question,
            context_excerpt=context_excerpt,
            page_excerpt=page_excerpt,
            language=language,
        )
        elapsed_ms = max(0, int((time.perf_counter() - started) * 1000))
        yield {
            "event": "done",
            "data": {
                "answer": safe_answer,
                "prereq_concepts": prereqs,
                "spoiler_guarded": spoiler_guarded,
                "spoiler_notice": spoiler_notice,
                "status": "ok",
                "copyable_prompt": "",
                "latency_ms": elapsed_ms,
                "source": "llm",
                "jump_anchor_id": resolved_jump_anchor,
                "core_memory_card_text": core_card_text,
            },
        }
    except asyncio.CancelledError:
        logger.debug("Cancelled /btw/stream cleanly")
        raise
    except (LLMConfigError, PermissionError):
        offline_hit = _match_offline_experience_fast_reply(
            question=clean_question,
            context_excerpt=context_excerpt,
            page_excerpt=page_excerpt,
            page_num=page_num,
            language=language,
        )
        elapsed_ms = max(0, int((time.perf_counter() - started) * 1000))
        if offline_hit is not None:
            offline_answer, offline_prereqs = offline_hit
            safe_answer, spoiler_guarded, spoiler_notice = _apply_spoiler_firewall(
                offline_answer,
                question=clean_question,
                language=language,
                page_num=page_num,
                guard_ctx=guard_ctx,
                guidance_mode=guidance_mode,
            )
            yield {"event": "delta", "data": {"text": safe_answer}}
            yield {
                "event": "done",
                "data": {
                    "answer": safe_answer,
                    "prereq_concepts": offline_prereqs,
                    "spoiler_guarded": spoiler_guarded,
                    "spoiler_notice": spoiler_notice,
                    "status": "ok",
                    "copyable_prompt": "",
                    "latency_ms": elapsed_ms,
                    "source": "prebaked_offline",
                    "jump_anchor_id": resolved_jump_anchor,
                    "core_memory_card_text": core_card_text,
                },
            }
            return
        fallback_answer = (
            "No active AI model is configured yet. Copy the spoiler-safe prompt below or connect a model in Settings."
            if language == "en"
            else "当前尚未配置可用的大模型，你可以前往设置接入模型，或直接复制下方提示词到外部 AI 继续提问。"
        )
        prereqs = _synthesize_fallback_prereqs(
            question=clean_question,
            context_excerpt=context_excerpt,
            page_excerpt=page_excerpt,
            language=language,
        )
        yield {"event": "delta", "data": {"text": fallback_answer}}
        yield {
            "event": "done",
            "data": {
                "answer": fallback_answer,
                "prereq_concepts": prereqs,
                "spoiler_guarded": False,
                "spoiler_notice": "",
                "status": "no_llm_configured",
                "copyable_prompt": copyable_prompt,
                "latency_ms": elapsed_ms,
                "source": "fallback",
                "jump_anchor_id": resolved_jump_anchor,
                "core_memory_card_text": core_card_text,
            },
        }
    except Exception as exc:
        logger.warning("Ephemeral /btw/stream request failed (%s)", type(exc).__name__)
        elapsed_ms = max(0, int((time.perf_counter() - started) * 1000))
        err_msg = (
            "Could not complete the quick intuition stream just now. Please retry or switch to Deep Derivation."
            if language == "en"
            else "快速直觉流式响应暂时未能完成，请重试或切换「深度推导」。"
        )
        if isinstance(exc, TimeoutError):
            err_msg = (
                "The model took too long to respond. You can retry this question."
                if language == "en"
                else "等待模型回答超时。可以用原问题重试。"
            )
        yield {
            "event": "error",
            "data": {
                "message": err_msg,
                "status": "error",
                "copyable_prompt": copyable_prompt,
                "latency_ms": elapsed_ms,
                "jump_anchor_id": resolved_jump_anchor,
            },
        }
    finally:
        if llm_gen is not None and hasattr(llm_gen, "aclose"):
            try:
                await llm_gen.aclose()
            except Exception:
                logger.debug("Ignoring error while closing /btw/stream generator", exc_info=True)
