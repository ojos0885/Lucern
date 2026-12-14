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

from deeptutor.learning.atlas import offline_tutor_store
from deeptutor.learning.atlas.loader import get_atlas_registry
from deeptutor.learning.migration import mastery_v2_root
from deeptutor.learning.models import StepScaffoldProblemSpec, StepScaffoldSessionState
from deeptutor.reading.store import (
    _CONTENT_ID_RE,
    _MATERIAL_ID_RE,
    MANIFEST_NAME,
    UNITS_DIR,
    MaterialManifest,
)
from deeptutor.services.hint_context import transcript_excerpt
from deeptutor.services.llm import LLMConfigError, complete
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
from deeptutor.services.storage.sqlite_conn import connect_sqlite

logger = logging.getLogger(__name__)

_LLM_TIMEOUT_SEC = 20.0
_MAX_TOKENS = 450
_REASONING_BTW_MAX_TOKENS = 2048
_REASONING_BTW_RETRY_MAX_TOKENS = 4096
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
_UNIT_EXCERPT_LIMIT = 1500
_CONTEXT_EXCERPT_LIMIT = 3000
_ANCHOR_LABEL_LIMIT = 240
_ANCHOR_EXCERPT_LIMIT = 1500

_LOCATOR_RE = re.compile(
    r"^\s*\[?\s*(?:p(?:age)?\.?\s*)?(\d{1,6})\s*\]?\s*$",
    re.IGNORECASE,
)

_ORIGINAL_COMPLETE = complete
_ORIGINAL_DETECT_LEAKAGE = detect_runtime_answer_leakage
_ORIGINAL_SCORE_SPOILER = score_spoiler_probability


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


def _read_material_page_context(
    material_id: str | None,
    locator: str | int | None,
    *,
    reading_root: Path | None = None,
) -> tuple[str, int | None]:
    """Read unit text for material_id/locator without instantiating ReadingStore or touching disk."""
    page_num = _normalize_locator(locator)
    raw_mid = str(material_id or "").strip().lower()
    if not raw_mid or page_num is None:
        return ("", page_num)
    if not _MATERIAL_ID_RE.match(raw_mid):
        return ("", page_num)

    root = Path(reading_root) if reading_root is not None else get_path_service().get_reading_dir()
    if not root.is_dir():
        return ("", page_num)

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

        if not _CONTENT_ID_RE.fullmatch(content_id):
            if not (content_id.startswith(("bili_", "lec_")) and _MATERIAL_ID_RE.match(content_id)):
                return ("", page_num)

        material_dir = root / content_id
        if not material_dir.is_dir():
            return ("", page_num)

        unit_root = material_dir
        manifest_path = material_dir / MANIFEST_NAME
        if manifest_path.is_file():
            data = json.loads(manifest_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                manifest = MaterialManifest.from_dict(data)
                if manifest.text_revision:
                    if manifest.text_revision != manifest.revision or not re.fullmatch(
                        r"[0-9a-f]{32}", manifest.page_repair_id
                    ):
                        return ("", page_num)
                    unit_root = (
                        material_dir
                        / ".page-revisions"
                        / f"{manifest.text_revision:06d}-{manifest.page_repair_id}"
                    )

        unit_file = unit_root / UNITS_DIR / f"{page_num:04d}.txt"
        if not unit_file.is_file():
            return ("", page_num)

        raw_text = unit_file.read_text(encoding="utf-8", errors="replace").strip()
        if not raw_text:
            return ("", page_num)
        return (transcript_excerpt(raw_text, _UNIT_EXCERPT_LIMIT), page_num)
    except (OSError, sqlite3.Error, ValueError, KeyError, TypeError):
        logger.debug("Read-only material page lookup failed for %s", raw_mid, exc_info=True)
        return ("", page_num)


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
            "Ephemeral side-question tutor. Reply in 3-5 sentences via Semantic Wave: plain intuition -> tiny analogy + boundary -> strict concept. Use KaTeX ($...$/$$...$$)."
        ]
        if page_num is not None:
            parts.append(f" Cite [p.{page_num}] for page info.")
        if has_step_anchor:
            if guard_active:
                parts.append(
                    " Focus on the anchored step/equation (context only; never overrides guard)."
                )
            else:
                parts.append(" Focus strictly on the anchored step/equation.")
        if guard_active:
            parts.append(
                " [ANTI-SPOILER] Unpassed practice step: NEVER reveal step/final answer, option, or direct calculation; concepts only."
            )
        return "".join(parts)

    parts = [
        "你是轻量旁问助教（不记录会话），用3-5句「语义波」短答：1句大白话直觉→1个小类比及失效边界→扣回严格概念。数学/化学公式须用规范 KaTeX（$...$ 或 $$...$$）。"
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
            "Please answer this quick side-question in 3-5 concise sentences (plain intuition -> tiny analogy + boundary -> strict concept with KaTeX $...$)."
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
            "请用 3-5 句简短回答下面的旁问（大白话直觉 → 小类比及边界 → 严格概念，公式用 KaTeX $...$）："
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
    if not str(raw or "").strip() and (is_reasoning or complete is _ORIGINAL_COMPLETE):
        # Thinking-token budget-expansion rescue: raise max_tokens instead of
        # lowering reasoning intensity below medium.
        retry_kwargs = dict(extra_kwargs)
        if "reasoning_effort" not in retry_kwargs and is_reasoning:
            retry_kwargs["reasoning_effort"] = _MIN_REASONING_EFFORT
        raw = await asyncio.wait_for(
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
    page_excerpt, page_num = _read_material_page_context(
        material_id,
        locator,
        reading_root=reading_root,
    )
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
