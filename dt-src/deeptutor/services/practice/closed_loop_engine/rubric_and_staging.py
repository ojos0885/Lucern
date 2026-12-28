"""Subjective rubric grading, turn mistake capture, exam cheatsheet, reading/video briefs & auto-staged cards."""

from __future__ import annotations

import asyncio
from collections import OrderedDict
from copy import deepcopy
import hashlib
import json
import logging

# Preserve the original patch points for the extracted submodule.
import math as math
from pathlib import Path
import re
import sqlite3
import threading
import time
from typing import Any
import uuid

from deeptutor.learning.pending import derive_subject_id as derive_subject_id
from deeptutor.learning.pending import is_chem_subject as is_chem_subject
from deeptutor.services.cognition.objectives import record_practice_observation
from deeptutor.services.storage.sqlite_conn import open_sqlite
from deeptutor.tarn_core._facade import install_facade_module as _install_facade_module

from . import subjective_grading as _subjective_grading
from .capture_and_remediation import (
    get_cognitive_habit_ledger,
)
from .diagnostics import (
    _build_extractive_cloze_from_text,
    load_page_symbol_definitions,
)
from .exam_review_content import (
    _GENERIC_CORE_FORMULAS,
    _GENERIC_REDLINES,
    _SUBJECT_CORE_FORMULAS,
    _SUBJECT_REDLINES,
)
from .llm_helpers import (
    _call_llm_json,
    _clean_snippet,
    _load_reading_excerpt_with_vision,
    _shuffle_four_options,
    _tokenize_keywords,
    _verify_mcq_with_blind_solver,
)
from .llm_helpers import (
    resolve_active_vision_tier as resolve_active_vision_tier,
)
from .pedagogy import (
    RubricUnavailableError as RubricUnavailableError,
)
from .pedagogy import (
    _add_column_if_missing as _add_column_if_missing,
)
from .pedagogy import (
    _build_antigaming_fast_path_feedback as _build_antigaming_fast_path_feedback,
)
from .pedagogy import (
    _evaluate_concept_rubric_antigaming as _evaluate_concept_rubric_antigaming,
)
from .pedagogy import (
    _extract_entry_rubric_points as _extract_entry_rubric_points,
)
from .pedagogy import (
    ensure_closed_loop_tables,
)
from .subjective_grading import (  # noqa: F401
    _issue_grade_token,
    _record_rubric_diagnosis,
    grade_subjective_submission,
)

logger = logging.getLogger(__name__)

_CHEATSHEET_CACHE_LOCK = threading.RLock()
_CHEATSHEET_CACHE: OrderedDict[tuple[Any, ...], tuple[float, dict[str, Any]]] = OrderedDict()
_CHEATSHEET_CACHE_TTL_SEC = 15.0
_CHEATSHEET_CACHE_MAXSIZE = 64


def invalidate_exam_cheatsheet_cache() -> None:
    """Clear the in-process exam cheatsheet TTL cache."""
    with _CHEATSHEET_CACHE_LOCK:
        _CHEATSHEET_CACHE.clear()


def _stat_sig(path: Path) -> tuple[int, int] | None:
    try:
        st = path.stat()
        return (st.st_mtime_ns, st.st_size)
    except OSError:
        return None


def _wal_stat_sig(db_path: Path) -> tuple[tuple[int, int] | None, tuple[int, int] | None]:
    return (_stat_sig(db_path), _stat_sig(db_path.with_name(db_path.name + "-wal")))


async def capture_turn_as_mistake(
    store: Any,
    *,
    user_prompt: str,
    assistant_answer: str,
    session_id: str = "",
    turn_id: str = "",
    material_id: str = "",
    material_title: str = "",
    locator: int = 0,
    language: str = "zh",
) -> dict[str, Any]:
    """One-click '📌 收入错题闭环池' directly from a Chat / Reading / Mastery Q&A turn."""
    from deeptutor.services.practice.storage import initialize_practice

    zh = language.lower().startswith("zh")
    u_text = (user_prompt or "").strip()
    a_text = (assistant_answer or "").strip()
    if len(u_text) < 2 and len(a_text) < 10:
        raise ValueError("Turn content is too short to capture as a mistake card")

    sys_p = (
        "你是错题本结构化提炼引擎。用户刚在对话中询问了一道不懂的题目或核心难题，请直接将本轮问答提炼为 **1 张可直接复习的错题卡**。\n"
        "要求：保留原题完整题干（公式用 $...$），提炼准确简洁的 `correct_answer`、3 句以内直击要害的 `explanation` 和 4～12 字 `blindspot_tag`。\n"
        "严格只输出 JSON："
        '{"question":"完整题干","question_type":"fill_in_blank","correct_answer":"精炼标准答案","explanation":"核心解析与防坑要点","blindspot_tag":"核心考点标签"}'
        if zh
        else "Distill this Q&A turn into ONE clean, review-ready mistake card for spaced repetition.\n"
        'Return ONLY JSON: {"question":"clean stem","question_type":"fill_in_blank","correct_answer":"concise target","explanation":"key rationale","blindspot_tag":"short tag"}'
    )
    usr_p = f"学生提问：{u_text[:1800]}\nAI 讲解：{a_text[:2800]}"
    llm_res = await _call_llm_json(sys_p, usr_p, timeout_sec=12.0)

    q_stem = str((llm_res or {}).get("question") or "").strip()
    correct_ans = str((llm_res or {}).get("correct_answer") or "").strip()
    explanation = str((llm_res or {}).get("explanation") or "").strip()
    tag = str((llm_res or {}).get("blindspot_tag") or "").strip()[:32]

    if not q_stem:
        from deeptutor.utils.latex.text_safe import truncate_math_safe

        q_stem = (
            truncate_math_safe(u_text, 600) if len(u_text) >= 6 else _clean_snippet(a_text, 240)
        )
    if not correct_ans:
        from deeptutor.utils.latex.text_safe import collapse_display_math

        # Collapse multiline `$$...$$` before grabbing the first paragraph so `$$` lines aren't dropped
        collapsed_a = collapse_display_math(a_text, allow_inline_demotion=True)
        first_para = [p.strip() for p in collapsed_a.splitlines() if len(p.strip()) >= 6]
        correct_ans = _clean_snippet(first_para[0] if first_para else collapsed_a, 140)
    if not explanation:
        explanation = _clean_snippet(a_text, 420)
    if not tag:
        tag = _clean_snippet(
            u_text or material_title or ("对话错题沉淀" if zh else "Chat Mistake"), 16
        )

    q_hash = hashlib.sha256(f"{session_id}:{turn_id}:{q_stem[:160]}".encode("utf-8")).hexdigest()[
        :20
    ]
    question_id = f"turncap:{q_hash}"
    origin_ref = session_id or material_id or "chat-capture"

    entry_payload = {
        "origin_type": "external_import",
        "origin_ref": origin_ref,
        "question_id": question_id,
        "question": q_stem,
        "question_type": "fill_in_blank",
        "options": {},
        "correct_answer": correct_ans,
        "explanation": explanation,
        "difficulty": "medium",
        "is_correct": False,
        "source": "deep_question",
        "material_id": material_id,
        "material_title": material_title or ("对话错题本" if zh else "Chat Mistake Capture"),
        "section_id": str(locator) if locator > 0 else "",
        "section_title": f"p.{locator}" if locator > 0 else "",
        "knowledge_point_id": tag,
        "attempt_count": 0,
    }
    from deeptutor.reading.paper_guard import enforce_paper_fsrs_guard

    entry_id = 0
    if enforce_paper_fsrs_guard(material_id, source="deep_question").allowed:
        await store.upsert_notebook_entries(None, [entry_payload])
        saved = await store.find_notebook_entry_by_origin(
            "external_import", origin_ref, question_id
        )
        entry_id = int(saved["id"]) if saved and saved.get("id") else 0

    now = time.time()
    db_path = Path(store.db_path)
    if entry_id > 0:
        with open_sqlite(db_path, timeout=10) as conn:
            initialize_practice(conn)
            ensure_closed_loop_tables(conn)
            conn.execute(
                "UPDATE notebook_entries SET resolved = 0, updated_at = ? WHERE id = ?",
                (now, entry_id),
            )
            conn.execute(
                """
                INSERT INTO practice_review_state(
                    entry_id, is_mistake, first_wrong_at, due_at, interval_days,
                    ease, streak, lapses, review_count, last_review_at, version
                ) VALUES (?, 1, ?, ?, 1.0, 2.5, 0, 0, 0, ?, 1)
                ON CONFLICT(entry_id) DO UPDATE SET
                    is_mistake = 1,
                    due_at = MIN(practice_review_state.due_at, excluded.due_at),
                    last_review_at = excluded.last_review_at
                """,
                (entry_id, now, now, now),
            )
            conn.commit()

    synced_kps = record_practice_observation(
        store.db_path,
        event_kind="micro_check",
        blindspot_tag=tag,
        material_id=material_id,
        question_text=q_stem,
        passed=False,
        source_id=question_id,
    )

    return {
        "entry_id": entry_id,
        "question_id": question_id,
        "blindspot_tag": tag,
        "question": q_stem,
        "practice_href": f"/learning/practice?question={entry_id}"
        if entry_id > 0
        else "/learning/practice",
        "synced_mastery_kps": synced_kps,
    }


async def generate_exam_cheatsheet(
    db_path: Path,
    *,
    course_filter: str = "",
    language: str = "zh",
    path_id: str = "",
    allowed_material_ids: set[str] | None = None,
    pinned_notes: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    """Synthesize a personalized 1-page Pre-Exam Pitfall & Formula Cheat-Sheet from real user history."""
    from deeptutor.learning import policy as learning_policy
    from deeptutor.learning.storage import LearningStore
    from deeptutor.multi_user.learning_access import (
        assigned_reading_material_ids,
        is_learning_path_allowed,
        notebook_entry_acl_sql,
    )

    def _build_sync() -> dict[str, Any]:
        zh = language.lower().startswith("zh")
        clean_course = course_filter.strip()
        clean_pid = str(path_id or "").strip()
        eff_allowed = (
            set(allowed_material_ids)
            if allowed_material_ids is not None
            else assigned_reading_material_ids()
        )
        clean_pinned = [
            n
            for n in (pinned_notes or ())
            if isinstance(n, dict)
            and (str(n.get("title") or "").strip() or str(n.get("body") or "").strip())
        ]
        pinned_fp = hashlib.sha256(
            json.dumps(
                [
                    [
                        str(n.get("title") or ""),
                        str(n.get("body") or ""),
                        str(n.get("kp_id") or ""),
                        str(n.get("frame_id") or ""),
                    ]
                    for n in clean_pinned
                ],
                ensure_ascii=False,
            ).encode("utf-8")
        ).hexdigest()

        lstore = LearningStore()

        def _lstore_stat_sig() -> tuple[Any, ...]:
            l_db = getattr(lstore, "db_path", None)
            l_root = getattr(lstore, "_root", None)
            l_db_resolved = str(Path(l_db).resolve()) if l_db else ""
            l_db_sig = _wal_stat_sig(Path(l_db)) if l_db else (None, None)
            legacy_sig = (
                _stat_sig(Path(l_root) / f"{clean_pid}.json") if (l_root and clean_pid) else None
            )
            return (l_db_resolved, l_db_sig, legacy_sig)

        db_resolved = str(Path(db_path).resolve())
        base_key = (
            db_resolved,
            clean_pid,
            clean_course,
            language.lower(),
            frozenset(eff_allowed) if eff_allowed is not None else None,
            pinned_fp,
        )
        init_db_sig = _wal_stat_sig(Path(db_path))
        init_ls_sig = _lstore_stat_sig()
        cache_key = (*base_key, init_db_sig, init_ls_sig)
        now_mono = time.monotonic()
        with _CHEATSHEET_CACHE_LOCK:
            cached = _CHEATSHEET_CACHE.get(cache_key)
            if cached is not None and (now_mono - cached[0]) <= _CHEATSHEET_CACHE_TTL_SEC:
                _CHEATSHEET_CACHE.move_to_end(cache_key)
                return deepcopy(cached[1])

        ledger = get_cognitive_habit_ledger(
            db_path,
            language=language,
            allowed_material_ids=eff_allowed,
        )
        habits = ledger.get("cognitive_habits") or []

        acl_sql, acl_params = notebook_entry_acl_sql(eff_allowed, alias="n")

        registry = None
        try:
            from deeptutor.learning.atlas.loader import get_atlas_registry

            registry = get_atlas_registry()
        except Exception:  # noqa: BLE001
            registry = None

        resolved_subj_obj = None
        display_course = clean_course
        if clean_course and registry is not None:
            get_subj = getattr(registry, "get_subject_or_none", None)
            if callable(get_subj):
                resolved_subj_obj = get_subj(clean_course)
                if resolved_subj_obj is None and clean_course.lower() != clean_course:
                    resolved_subj_obj = get_subj(clean_course.lower())
            if resolved_subj_obj is not None:
                display_course = (
                    (resolved_subj_obj.name_zh if zh else resolved_subj_obj.name_en)
                    or resolved_subj_obj.name_zh
                    or resolved_subj_obj.name_en
                    or clean_course
                )

        def _looks_like_raw_kp_id(val: str) -> bool:
            s = val.strip()
            if not s:
                return False
            if s.lower().startswith("kc_") and len(s) >= 8:
                return True
            return bool(re.match(r"^[a-z]+_[a-z]+\.(?:u\d+|m\d+)", s, re.IGNORECASE))

        def _has_known_kc_prefix(cand: str) -> bool:
            if not cand or registry is None:
                return False
            if "." in cand:
                prefix = cand.split(".", 1)[0].strip()
                get_subj = getattr(registry, "get_subject_or_none", None)
                if prefix and callable(get_subj):
                    try:
                        if get_subj(prefix) is not None:
                            return True
                    except Exception:  # noqa: BLE001
                        pass
            v1_to_v2 = getattr(registry, "_v1_to_v2", None)
            if isinstance(v1_to_v2, dict) and cand in v1_to_v2:
                return True
            kcs_map = getattr(registry, "_kcs", None)
            if isinstance(kcs_map, dict) and cand in kcs_map:
                return True
            if cand.lower().startswith("kc_"):
                is_v2_fn = getattr(registry, "is_v2", None)
                if not callable(is_v2_fn) or not is_v2_fn():
                    return True
            return False

        def _resolve_kp_label(raw_kp: str, fallback: str = "") -> str:
            raw_s = str(raw_kp or "").strip()
            fb_s = str(fallback or "").strip()
            if registry is not None:
                for cand in (raw_s, fb_s):
                    if not cand or not _has_known_kc_prefix(cand):
                        continue
                    kc = None
                    get_kc = getattr(registry, "get_kc_or_none", None)
                    if callable(get_kc):
                        try:
                            kc = get_kc(cand)
                        except Exception:  # noqa: BLE001
                            kc = None
                    if kc is None:
                        try:
                            kc = registry.get_kc_or_alias(cand)
                        except Exception:  # noqa: BLE001
                            kc = None
                    if kc is not None and getattr(kc, "name_zh", ""):
                        return str(kc.name_zh).strip()
            if fb_s and not _looks_like_raw_kp_id(fb_s):
                return fb_s
            if raw_s and not _looks_like_raw_kp_id(raw_s):
                return raw_s
            return fb_s or raw_s

        stubborn_rows: list[dict[str, Any]] = []
        illusions: list[dict[str, Any]] = []
        if db_path.exists():
            try:
                with open_sqlite(db_path, timeout=10) as conn:
                    conn.row_factory = sqlite3.Row
                    ensure_closed_loop_tables(conn)
                    has_nb = bool(
                        conn.execute(
                            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='notebook_entries'"
                        ).fetchone()
                    )
                    has_rs = conn.execute(
                        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='practice_review_state'"
                    ).fetchone()
                    if has_rs and has_nb:
                        nb_cols = {
                            str(r[1])
                            for r in conn.execute("PRAGMA table_info(notebook_entries)").fetchall()
                        }
                        sql = f"""
                            SELECT n.id, n.question, n.correct_answer, n.explanation,
                                   n.material_title, n.section_title, n.knowledge_point_id,
                                   r.lapses, r.review_count
                            FROM notebook_entries n
                            JOIN practice_review_state r ON r.entry_id = n.id
                            WHERE r.is_mistake = 1
                              {acl_sql}
                        """  # nosec B608
                        params: list[Any] = [*acl_params]
                        if clean_course:
                            like_q = f"%{clean_course}%"
                            if "subject_id" in nb_cols:
                                sql += " AND (n.subject_id = ? OR n.material_title LIKE ? OR n.knowledge_point_id LIKE ?)"
                                params.extend([clean_course, like_q, like_q])
                            else:
                                sql += (
                                    " AND (n.material_title LIKE ? OR n.knowledge_point_id LIKE ?)"
                                )
                                params.extend([like_q, like_q])
                        sql += " ORDER BY r.lapses DESC, r.review_count DESC, n.updated_at DESC LIMIT 8"
                        for row in conn.execute(sql, params).fetchall():
                            stubborn_rows.append(dict(row))

                    if has_nb:
                        for row in conn.execute(
                            f"""
                            SELECT tc.diagnosis_tag, tc.diagnosis_detail, tc.question
                            FROM practice_transfer_challenges tc
                            LEFT JOIN notebook_entries n ON n.id = tc.entry_id
                            WHERE tc.verified = 1 AND tc.passed = 0
                              {acl_sql}
                            ORDER BY tc.created_at DESC LIMIT 5
                            """,  # nosec B608 - fixed scope SQL; values bound
                            acl_params,
                        ).fetchall():
                            illusions.append(dict(row))
                    elif eff_allowed is None:
                        for row in conn.execute(
                            """
                            SELECT diagnosis_tag, diagnosis_detail, question
                            FROM practice_transfer_challenges
                            WHERE verified = 1 AND passed = 0
                            ORDER BY created_at DESC LIMIT 5
                            """
                        ).fetchall():
                            illusions.append(dict(row))
                    if _wal_stat_sig(Path(db_path)) != init_db_sig:
                        conn.commit()
                        conn.execute("PRAGMA wal_checkpoint(PASSIVE)")
            except Exception as exc:  # noqa: BLE001
                logger.debug("Exam cheatsheet DB read skipped: %s", exc)

        weak_kps: list[str] = []
        weak_kp_items: list[dict[str, str]] = []
        loaded_progress_subject = ""
        try:

            def _collect_weak_from_progress(prog: Any, pid_val: str) -> None:
                nonlocal display_course, loaded_progress_subject
                if prog is None:
                    return
                prog_subj = str(getattr(prog, "atlas_subject_id", "") or "").strip()
                if (
                    clean_course
                    and prog_subj
                    and prog_subj.casefold() != clean_course.casefold()
                    and pid_val != clean_course
                ):
                    return
                if not loaded_progress_subject and prog_subj:
                    loaded_progress_subject = prog_subj
                if not display_course and getattr(prog, "name", ""):
                    display_course = str(prog.name).strip()
                summary = learning_policy.map_summary(prog)
                target_subj_cf = prog_subj.casefold()
                for mod in summary.get("modules") or []:
                    mod_id = str(mod.get("id") or "").strip()
                    if mod_id == "M0" or mod_id.endswith(".m0") or mod.get("order") == 0:
                        continue
                    for kp in mod.get("knowledge_points") or []:
                        if not kp.get("mastered") and str(kp.get("status") or "") != "mastered":
                            raw_kp_name = str(kp.get("name") or "").strip()
                            raw_kp_id = str(kp.get("atlas_kc_id") or kp.get("id") or "").strip()
                            kp_subj = str(kp.get("subject_id") or "").strip()
                            if target_subj_cf and kp_subj and kp_subj.casefold() != target_subj_cf:
                                continue
                            if (
                                target_subj_cf
                                and raw_kp_id
                                and _has_known_kc_prefix(raw_kp_id)
                                and raw_kp_id.split(".", 1)[0].strip().casefold() != target_subj_cf
                            ):
                                continue
                            kp_tier = str(kp.get("tier") or "A").strip() or "A"
                            kp_name = _resolve_kp_label(raw_kp_id, raw_kp_name)
                            if kp_name and kp_name not in weak_kps:
                                weak_kps.append(kp_name)
                                weak_kp_items.append(
                                    {
                                        "kp_id": raw_kp_id or kp_name,
                                        "title": kp_name,
                                        "tier": kp_tier,
                                    }
                                )
                        if len(weak_kps) >= 6:
                            return

            if clean_pid:
                if is_learning_path_allowed(clean_pid, eff_allowed, lstore=lstore):
                    prog = lstore.load(clean_pid)
                    if (
                        prog is not None
                        and clean_course
                        and display_course == clean_course
                        and getattr(prog, "name", "")
                    ):
                        display_course = str(prog.name).strip()
                    _collect_weak_from_progress(prog, clean_pid)
            else:
                if clean_course and display_course == clean_course and lstore.exists(clean_course):
                    pr_direct = lstore.load(clean_course)
                    if pr_direct is not None and getattr(pr_direct, "name", ""):
                        display_course = str(pr_direct.name).strip()
                for pid in lstore.list_all()[:12]:
                    if not is_learning_path_allowed(pid, eff_allowed, lstore=lstore):
                        continue
                    _collect_weak_from_progress(lstore.load(pid), pid)
                    if len(weak_kps) >= 6:
                        break
        except Exception as exc:  # noqa: BLE001
            logger.debug("rubric_and_staging:L841 fallback skipped: %s", exc)

        resolved_subject_id = (
            (resolved_subj_obj.subject_id if resolved_subj_obj is not None else "")
            or loaded_progress_subject
            or (clean_course.lower() if clean_course.lower() in _SUBJECT_REDLINES else "")
        ).strip()
        if not display_course and resolved_subject_id and registry is not None:
            atlas_lookup_sid = "h_bio" if resolved_subject_id == "j_bio" else resolved_subject_id
            subj_dirs = getattr(registry, "_subject_dirs", {})
            loaded_subjs = getattr(registry, "_subjects", {})
            if atlas_lookup_sid in subj_dirs or atlas_lookup_sid in loaded_subjs:
                try:
                    lazy_subj = registry.get_subject_or_none(atlas_lookup_sid)
                    if lazy_subj is not None:
                        display_course = (
                            (lazy_subj.name_zh if zh else lazy_subj.name_en)
                            or lazy_subj.name_zh
                            or lazy_subj.name_en
                            or display_course
                        )
                except Exception:  # noqa: BLE001
                    pass

        if display_course:
            title = (
                f"《{display_course}》考前 1 页防坑急救单"
                if zh
                else f"{display_course} — 1-Page Pre-Exam Pitfall Cheat-Sheet"
            )
        else:
            title = (
                "我的个人专属考前 1 页防坑与必背急救单"
                if zh
                else "Personalized 1-Page Pre-Exam Pitfall Cheat-Sheet"
            )

        # Build structured metrics (3 pills)
        attempts = int(ledger.get("total_transfer_tested") or 0)
        transfer_value = (
            f"{ledger.get('first_pass_transfer_rate', 0)}%"
            if attempts
            else ("尚未练习" if zh else "Not yet tried")
        )
        dr_rate = ledger.get("delayed_retention_rate")
        dr_samples = int(ledger.get("delayed_retention_samples", 0) or 0)
        if zh:
            dr_str = (
                f"{dr_rate}% (n={dr_samples})"
                if dr_rate is not None
                else f"样本不足 (n={dr_samples}/5)"
            )
            metrics_items = [
                {
                    "key": "first_pass_transfer_rate",
                    "label": "变式首次通关率",
                    "value": transfer_value,
                    "detail": f"n={attempts}",
                },
                {
                    "key": "verified_mastered_count",
                    "label": "独立验证掌握",
                    "value": f"{ledger.get('verified_mastered_count', 0)}",
                    "detail": "题",
                },
                {
                    "key": "delayed_retention_rate",
                    "label": "隔日延迟留存",
                    "value": f"{dr_rate}%" if dr_rate is not None else "样本不足",
                    "detail": f"n={dr_samples}" if dr_rate is not None else f"n={dr_samples}/5",
                },
            ]
        else:
            dr_str = (
                f"{dr_rate}% (n={dr_samples})"
                if dr_rate is not None
                else f"insufficient samples (n={dr_samples}/5)"
            )
            metrics_items = [
                {
                    "key": "first_pass_transfer_rate",
                    "label": "1st-Pass Transfer",
                    "value": transfer_value,
                    "detail": f"n={attempts}",
                },
                {
                    "key": "verified_mastered_count",
                    "label": "Verified Mastered",
                    "value": f"{ledger.get('verified_mastered_count', 0)}",
                    "detail": "items",
                },
                {
                    "key": "delayed_retention_rate",
                    "label": "Delayed Retention",
                    "value": f"{dr_rate}%" if dr_rate is not None else "Insufficient",
                    "detail": f"n={dr_samples}" if dr_rate is not None else f"n={dr_samples}/5",
                },
            ]

        # Build structured redlines (user cognitive habits OR 3 subject-specific redlines)
        redlines_items: list[dict[str, Any]] = []
        if habits:
            for hb in habits[:3]:
                redlines_items.append(
                    {
                        "title": str(hb.get("label") or "").strip(),
                        "prescription": str(hb.get("prescription") or "").strip(),
                        "count": int(hb.get("count") or 0),
                        "source": "habit",
                    }
                )
        else:
            preset_redlines = _SUBJECT_REDLINES.get(resolved_subject_id, _GENERIC_REDLINES)
            for item in preset_redlines[:3]:
                redlines_items.append(
                    {
                        "title": item["title_zh"] if zh else item["title_en"],
                        "prescription": item["rx_zh"] if zh else item["rx_en"],
                        "count": None,
                        "source": "subject_rule",
                    }
                )

        # Build structured Section 2: stubborn mistakes OR 4-6 core formulas via single-subject lazy Atlas load
        formula_mistake_items: list[dict[str, Any]] = []
        if stubborn_rows:
            for r in stubborn_rows[:6]:
                src = " ".join(
                    p
                    for p in (
                        str(r.get("material_title") or "").strip(),
                        str(r.get("section_title") or "").strip(),
                    )
                    if p
                )
                kp_label = _resolve_kp_label(
                    str(r.get("knowledge_point_id") or ""),
                    str(r.get("section_title") or ""),
                ) or ("高频薄弱点" if zh else "Weak Spot")
                q_snip = _clean_snippet(str(r.get("question") or ""), 90)
                a_snip = _clean_snippet(str(r.get("correct_answer") or ""), 90)
                e_snip = _clean_snippet(str(r.get("explanation") or ""), 120)
                formula_mistake_items.append(
                    {
                        "kind": "mistake",
                        "title": kp_label,
                        "source_label": src,
                        "formula_or_prompt": q_snip,
                        "key_conclusion": a_snip,
                        "pitfall_tip": e_snip,
                    }
                )
        else:
            core_unit_labels: list[str] = []
            if registry is not None and resolved_subject_id:
                atlas_lookup_sid = (
                    "h_bio" if resolved_subject_id == "j_bio" else resolved_subject_id
                )
                subj_dirs = getattr(registry, "_subject_dirs", {})
                loaded_subjs = getattr(registry, "_subjects", {})
                if atlas_lookup_sid in subj_dirs or atlas_lookup_sid in loaded_subjs:
                    try:
                        v2_plan = registry.get_v2_plan(atlas_lookup_sid)
                        if v2_plan is not None and getattr(v2_plan, "units", None):
                            for u in v2_plan.units:
                                u_name = str(getattr(u, "name_zh", "") or "").strip()
                                if u_name and not _looks_like_raw_kp_id(u_name):
                                    core_unit_labels.append(u_name)
                                if len(core_unit_labels) >= 6:
                                    break
                        else:
                            s_spec = registry.get_subject_or_none(atlas_lookup_sid)
                            if s_spec is not None:
                                for mod in s_spec.modules:
                                    m_name = str(getattr(mod, "name_zh", "") or "").strip()
                                    if m_name and not _looks_like_raw_kp_id(m_name):
                                        core_unit_labels.append(m_name)
                                    if len(core_unit_labels) >= 6:
                                        break
                    except Exception:  # noqa: BLE001
                        pass
            preset_formulas = _SUBJECT_CORE_FORMULAS.get(
                resolved_subject_id, _GENERIC_CORE_FORMULAS
            )
            for f_item in preset_formulas[:6]:
                # Never blindly zip unrelated weak_kps[idx] or module titles onto curated formula cards.
                unit_tag = str(f_item.get("unit_zh" if zh else "unit_en") or "").strip()
                formula_mistake_items.append(
                    {
                        "kind": "formula",
                        "title": f_item["title_zh"] if zh else f_item["title_en"],
                        "source_label": unit_tag,
                        "formula_or_prompt": f_item["formula_zh"] if zh else f_item["formula_en"],
                        "key_conclusion": f_item["conclusion_zh"]
                        if zh
                        else f_item["conclusion_en"],
                        "pitfall_tip": f_item["tip_zh"] if zh else f_item["tip_en"],
                    }
                )

        # Build structured transfer traps
        trap_items: list[dict[str, str]] = [
            {
                "tag": str(ill.get("diagnosis_tag") or ("变式陷阱" if zh else "Transfer Trap")),
                "detail": _clean_snippet(str(ill.get("diagnosis_detail") or ""), 110),
            }
            for ill in illusions[:4]
        ]

        # Build structured priority KPs
        priority_kp_items: list[dict[str, str]] = [
            {
                "kp_id": str(item.get("kp_id") or ""),
                "title": str(item.get("title") or ""),
                "tier": str(item.get("tier") or "A"),
            }
            for item in weak_kp_items[:6]
        ]

        lines: list[str] = [f"# {title}", ""]
        if zh:
            lines.append(
                f"> 变式首次通关率 **{transfer_value}** (n={attempts}) · "
                f"独立验证掌握 **{ledger.get('verified_mastered_count', 0)}** 题 · "
                f"隔日延迟留存 **{dr_str}**"
            )
            if clean_pinned:
                lines.append("")
                lines.append("## 零、我的课堂精选重点与核心公式")
                for idx, note in enumerate(clean_pinned[:12], 1):
                    n_title = str(note.get("title") or f"课堂重点 {idx}").strip()
                    n_body = _clean_snippet(str(note.get("body") or ""), 280)
                    kp_label = (
                        _resolve_kp_label(str(note.get("kp_id") or "")) if note.get("kp_id") else ""
                    )
                    kp_tag = f"（{kp_label}）" if kp_label else ""
                    lines.append(f"- **[{idx}] {n_title}**{kp_tag}：{n_body}")

            zh_sections: list[tuple[str, list[str]]] = []

            habit_lines: list[str] = []
            for idx, rl in enumerate(redlines_items, 1):
                if rl["source"] == "habit" and rl["count"] is not None:
                    habit_lines.append(
                        f"{idx}. **{rl['title']}（累计踩坑 {rl['count']} 次）** — 急救口诀：{rl['prescription']}"
                    )
                else:
                    habit_lines.append(f"{idx}. **{rl['title']}** — 急救口诀：{rl['prescription']}")
            redline_heading = (
                f"进考场前必须盯死的 {len(redlines_items)} 条个人思维病根红线"
                if habits
                else f"进考场前必须盯死的 {len(redlines_items)} 条学科防坑红线"
            )
            zh_sections.append((redline_heading, habit_lines))

            stubborn_lines: list[str] = []
            for idx, fm in enumerate(formula_mistake_items, 1):
                src_part = f"（{fm['source_label']}）" if fm["source_label"] else ""
                if fm["kind"] == "mistake":
                    stubborn_lines.append(
                        f"- **[{idx}] {fm['title']}**{src_part}：{fm['formula_or_prompt']}"
                    )
                    stubborn_lines.append(f"  - 必记结论：{fm['key_conclusion']}")
                    if fm["pitfall_tip"]:
                        stubborn_lines.append(f"  - 防坑提示：{fm['pitfall_tip']}")
                else:
                    stubborn_lines.append(
                        f"- **[{idx}] {fm['title']}**{src_part}：{fm['formula_or_prompt']}"
                    )
                    stubborn_lines.append(f"  - 核心要点：{fm['key_conclusion']}")
                    if fm["pitfall_tip"]:
                        stubborn_lines.append(f"  - 易错提醒：{fm['pitfall_tip']}")
            formula_heading = (
                f"高频顽固错题与核心必背公式速查（{len(formula_mistake_items)} 项）"
                if stubborn_rows
                else f"核心必背公式与易错点速查（{len(formula_mistake_items)} 项）"
            )
            zh_sections.append((formula_heading, stubborn_lines))

            if trap_items:
                ill_lines = [f"- **{tr['tag']}**：{tr['detail']}" for tr in trap_items]
                zh_sections.append(
                    (f"曾被抓包的「假学会」换皮陷阱警戒（{len(trap_items)} 项）", ill_lines)
                )

            if priority_kp_items:
                weak_lines = [f"- {kp['title']}" for kp in priority_kp_items]
                zh_sections.append(
                    (
                        f"考前最后 30 分钟优先扫雷的知识节点（{len(priority_kp_items)} 项）",
                        weak_lines,
                    )
                )

            zh_numerals = ("一", "二", "三", "四", "五")
            for s_idx, (heading, sec_lines) in enumerate(zh_sections):
                num_label = zh_numerals[s_idx] if s_idx < len(zh_numerals) else str(s_idx + 1)
                lines.append("")
                lines.append(f"## {num_label}、{heading}")
                lines.extend(sec_lines)
        else:
            lines.append(
                f"> 1st-Pass Transfer **{transfer_value}** (n={attempts}) · "
                f"Verified Mastered **{ledger.get('verified_mastered_count', 0)}** · "
                f"Delayed Retention **{dr_str}**"
            )
            if clean_pinned:
                lines.append("")
                lines.append("## 0. Pinned Classroom Keypoints & Core Formulas")
                for idx, note in enumerate(clean_pinned[:12], 1):
                    n_title = str(note.get("title") or f"Keypoint {idx}").strip()
                    n_body = _clean_snippet(str(note.get("body") or ""), 280)
                    kp_label = (
                        _resolve_kp_label(str(note.get("kp_id") or "")) if note.get("kp_id") else ""
                    )
                    kp_tag = f" ({kp_label})" if kp_label else ""
                    lines.append(f"- **[{idx}] {n_title}**{kp_tag}: {n_body}")

            en_sections: list[tuple[str, list[str]]] = []

            en_habit_lines: list[str] = []
            for idx, rl in enumerate(redlines_items, 1):
                if rl["source"] == "habit" and rl["count"] is not None:
                    en_habit_lines.append(
                        f"{idx}. **{rl['title']} (×{rl['count']})** — Rule: {rl['prescription']}"
                    )
                else:
                    en_habit_lines.append(f"{idx}. **{rl['title']}** — Rule: {rl['prescription']}")
            en_redline_heading = (
                f"Personal Cognitive Redlines ({len(redlines_items)} Checks)"
                if habits
                else f"Subject Pitfall Redlines ({len(redlines_items)} Checks)"
            )
            en_sections.append((en_redline_heading, en_habit_lines))

            en_stubborn_lines: list[str] = []
            for idx, fm in enumerate(formula_mistake_items, 1):
                src_part = f" ({fm['source_label']})" if fm["source_label"] else ""
                en_stubborn_lines.append(
                    f"- **[{idx}] {fm['title']}**{src_part}: {fm['formula_or_prompt']}"
                )
                en_stubborn_lines.append(f"  - Key takeaway: {fm['key_conclusion']}")
                if fm["pitfall_tip"]:
                    en_stubborn_lines.append(f"  - Watch out: {fm['pitfall_tip']}")
            en_formula_heading = (
                f"High-Risk Stubborn Mistakes & Key Formulas ({len(formula_mistake_items)})"
                if stubborn_rows
                else f"Core Formulas, Theorems & Pitfall Tips ({len(formula_mistake_items)})"
            )
            en_sections.append((en_formula_heading, en_stubborn_lines))

            if trap_items:
                en_ill_lines = [f"- **{tr['tag']}**: {tr['detail']}" for tr in trap_items]
                en_sections.append(
                    (f"Illusion-of-Competence Transfer Traps ({len(trap_items)})", en_ill_lines)
                )

            if priority_kp_items:
                en_weak_lines = [f"- {kp['title']}" for kp in priority_kp_items]
                en_sections.append(
                    (
                        f"Final 30-Minute Priority Objectives ({len(priority_kp_items)})",
                        en_weak_lines,
                    )
                )

            for s_idx, (heading, sec_lines) in enumerate(en_sections, 1):
                lines.append("")
                lines.append(f"## {s_idx}. {heading}")
                lines.extend(sec_lines)

        markdown = "\n".join(lines).strip()
        result = {
            "title": title,
            "markdown": markdown,
            "habits_count": len(habits),
            "stubborn_count": len(stubborn_rows),
            "illusions_count": len(illusions),
            "weak_kps_count": len(weak_kps),
            "pinned_notes_count": len(clean_pinned),
            "subject_id": resolved_subject_id or None,
            "metrics": metrics_items,
            "redlines": redlines_items,
            "formulas_and_mistakes": formula_mistake_items,
            "transfer_traps": trap_items,
            "priority_kps": priority_kp_items,
        }
        post_db_sig = _wal_stat_sig(Path(db_path))
        post_ls_sig = _lstore_stat_sig()
        post_key = (*base_key, post_db_sig, post_ls_sig)
        stored_at = time.monotonic()
        with _CHEATSHEET_CACHE_LOCK:
            _CHEATSHEET_CACHE[post_key] = (stored_at, deepcopy(result))
            _CHEATSHEET_CACHE.move_to_end(post_key)
            while len(_CHEATSHEET_CACHE) > _CHEATSHEET_CACHE_MAXSIZE:
                _CHEATSHEET_CACHE.popitem(last=False)
        return result

    return await asyncio.to_thread(_build_sync)


# ── 9. Round 63 P2: First-Pass Active Reading Synthesis & Embedded Mastery Gate ─


async def generate_reading_active_brief(
    db_path: Path,
    *,
    material_id: str,
    locator: int = 1,
    language: str = "zh",
) -> dict[str, Any]:
    """Orbit-inspired 3-minute active reading brief + embedded mastery gate for the open page.

    Combines:
    - Real textbook unit text + auto-attached PDF page PNG when formula garbling is detected.
    - 3-sentence conceptual backbone (`skeleton`), exam-critical formula + domain prerequisites,
      1 intuition-breaking `killer_counterexample`, and 1 embedded 4-choice checkpoint (`gate_question`).
    """
    zh = language.lower().startswith("zh")
    mid = (material_id or "").strip()
    target_loc = max(1, int(locator or 1))
    if not mid:
        raise ValueError("material_id is required")

    mat_title = ""
    unit_count = 0
    try:
        from deeptutor.reading.store import ReadingStore

        manifest = ReadingStore().manifest(mid)
        mat_title = str(getattr(manifest, "title", "") or "").strip()
        unit_count = manifest.unit_count
    except Exception as exc:  # noqa: BLE001
        logger.debug("rubric_and_staging:L971 fallback skipped: %s", exc)

    if unit_count and target_loc > unit_count:
        raise ValueError(
            "页码已失效，请重新打开资料。" if zh else "The page is no longer available."
        )
    excerpt, page_img_url, has_garble = _load_reading_excerpt_with_vision(
        mid, target_loc, max_chars=2400
    )
    # render_units wraps empty pages in a diagnostic label. Neither that label
    # nor the file name is evidence from which to manufacture a question.
    excerpt = re.sub(r"^--- \w+ \d+ ---\s*", "", excerpt.strip())
    if excerpt == "(empty)":
        excerpt = ""
    no_text = (
        "这一页没有可核对的文字。请查看原图，或先识别本页再试。"
        if zh
        else "No readable text on this page. Check the original image or recognize the page first."
    )
    if not excerpt and not page_img_url:
        raise ValueError(no_text)
    # Round 64 P2.1: ScholarPhi cross-page symbol definitions injected directly into active brief
    page_symbols = load_page_symbol_definitions(mid, target_loc, excerpt=excerpt, limit=6)
    symbols_prompt_block = ""
    if page_symbols:
        sym_lines = "\n".join(
            f"- {s['symbol']}: {s['definition']} (首次定义 p.{s['first_locator']})"
            for s in page_symbols
        )
        symbols_prompt_block = f"\n本页涉及的跨页符号定义（ScholarPhi 自动溯源）：\n{sym_lines}\n"

    sys_p = (
        "你是学科研读导师。只依据当前原页和有明确出处的符号定义。\n"
        "辨明图中的横纵轴、图例、单位和条件。看不清的数值明确留空。自编举例与原图分开标注。没有可用证据就返回空对象。\n"
        "要求：\n"
        "1. `skeleton`：提炼 3 句极简因果主干（每句 ≤ 42 字，串起定义→推导→结论）；\n"
        "2. `core_formula_and_boundary`：点出本页最核心的公式/定理及其成立前提边界（所有数学公式必须用 $...$ 包裹）；\n"
        "3. `killer_counterexample`：给出 1 个最容易打破直觉的反例或前提失效情形；\n"
        "4. `gate_question`：设计 1 道 30 秒通关核验四选题，直击上述前提/反例（绝不考死记原句）。\n"
        "严格只输出 JSON："
        '{"skeleton":["主干1","主干2","主干3"],"core_formula_and_boundary":"核心公式与前提",'
        '"killer_counterexample":"1个经典反例",'
        '"gate_question":{"blindspot_tag":"4到12字考点","question":"题干",'
        '"choices":["正确结论","误区1","误区2","误区3"],"correct_index":0,"explanation":"2句话解析"}}'
        if zh
        else "Use only this page and cited definitions. Name visible axes, units and conditions. Never infer unreadable numbers. Label invented examples. Return {} if unsupported.\n"
        "Synthesize this textbook page into a crisp 3-minute active-construction brief:\n"
        "1. `skeleton`: 3 concise causal backbone sentences;\n"
        "2. `core_formula_and_boundary`: the exam-critical formula/theorem and its domain boundary (wrap math in $...$);\n"
        "3. `killer_counterexample`: 1 concrete counterexample where naive intuition breaks;\n"
        "4. `gate_question`: 1 30-second 4-choice mastery gate testing that exact boundary/counterexample.\n"
        "Return ONLY JSON: "
        '{"skeleton":["...","...","..."],"core_formula_and_boundary":"...","killer_counterexample":"...",'
        '"gate_question":{"blindspot_tag":"...","question":"...","choices":["correct","d1","d2","d3"],"correct_index":0,"explanation":"..."}}'
    )
    usr_p = (
        f"教材名称：{mat_title or mid}（第 {target_loc} 页/节）\n"
        f"{symbols_prompt_block}"
        f"页面文本节选：\n{excerpt or '(仅有原图。没有可读图像时请返回空对象。)'}"
    )

    llm_data = await _call_llm_json(
        sys_p,
        usr_p,
        timeout_sec=16.0,
        image_data_url=page_img_url,
        temperature=0.25,
    )

    skeleton: list[str] = []
    core_formula = ""
    counterexample = ""
    gate_tag = ""
    gate_q = ""
    gate_choices: list[str] = []
    gate_idx = 0
    gate_expl = ""

    if isinstance(llm_data, dict):
        raw_sk = llm_data.get("skeleton")
        if isinstance(raw_sk, list):
            skeleton = [str(s).strip() for s in raw_sk if str(s).strip()][:3]
        core_formula = str(llm_data.get("core_formula_and_boundary") or "").strip()[:480]
        counterexample = str(llm_data.get("killer_counterexample") or "").strip()[:420]
        raw_gq = llm_data.get("gate_question")
        if isinstance(raw_gq, dict):
            gate_tag = str(raw_gq.get("blindspot_tag") or "").strip()[:32]
            gate_q = str(raw_gq.get("question") or "").strip()
            rc = raw_gq.get("choices")
            if isinstance(rc, list) and len(rc) >= 4:
                gate_choices = [str(c).strip() for c in rc[:4] if str(c).strip()]
            try:
                gate_idx = int(raw_gq.get("correct_index", 0))
            except (TypeError, ValueError):
                gate_idx = 0
            gate_expl = str(raw_gq.get("explanation") or "").strip()
            if gate_q and len(gate_choices) >= 4:
                gate_idx, _ = await _verify_mcq_with_blind_solver(
                    gate_q, gate_choices, gate_idx, language=language
                )

    is_offline_fallback = False
    extractive_cloze: dict[str, Any] | None = None
    # Round 64 P2.2: Honest offline extractive brief fallback (full comprehension — never censor
    # reading-guide explanations with `[待下方默写]` blanks or slice across LaTeX environments!)
    if (
        len(skeleton) < 2
        or not core_formula
        or not counterexample
        or not gate_q
        or len(gate_choices) < 4
    ):
        from deeptutor.utils.latex.text_safe import (
            has_broken_latex_env_or_braces,
            split_sentences_math_safe,
            stitch_formula_continuations,
        )

        from ..card_quality import has_unbalanced_math_or_markdown
        from .llm_helpers import _normalize_inline_math_text

        if not excerpt:
            raise ValueError(no_text)
        # Never present a partial model result as a literal excerpt.
        is_offline_fallback = True
        skeleton, core_formula, counterexample, gate_q, gate_choices, gate_tag = (
            [],
            "",
            "",
            "",
            [],
            "",
        )
        normalized_excerpt = stitch_formula_continuations(
            _normalize_inline_math_text(excerpt or "")
        )
        extractive_cloze = _build_extractive_cloze_from_text(normalized_excerpt, language=language)
        raw_lines = [
            ln.strip()
            for ln in split_sentences_math_safe(
                normalized_excerpt, min_len=8, split_pattern=r"[\n。！？!?]+"
            )
            if len(ln.strip()) >= 8
            and not re.match(r"^-{2,}\s*(?:Page|Section)\b", ln.strip(), re.I)
            and not has_unbalanced_math_or_markdown(ln.strip())
            and not has_broken_latex_env_or_braces(ln.strip())
        ]
        # Exclude raw display environments (`\begin{array}`, `\begin{matrix}`, etc.) from quoted prose topics
        prose_lines = [
            ln
            for ln in raw_lines
            if r"\begin{" not in ln
            and "$$" not in ln
            and len(re.sub(r"\$[^$]*\$", "", ln).strip()) >= 6
        ]
        clean_lines = prose_lines or [ln for ln in raw_lines if r"\begin{" not in ln]
        if not clean_lines and not extractive_cloze:
            raise ValueError(no_text)
        page_label = f"{mat_title or mid} p.{target_loc}"
        fallback_topic = (
            f"《{mat_title or mid}》第 {target_loc} 页核心结论"
            if zh
            else f"{mat_title or mid} (p.{target_loc})"
        )
        lead_topic = _clean_snippet(clean_lines[0], 140) if clean_lines else fallback_topic
        if not lead_topic or r"\begin{" in lead_topic or has_broken_latex_env_or_braces(lead_topic):
            lead_topic = fallback_topic
        second_pt = _clean_snippet(clean_lines[1], 140) if len(clean_lines) > 1 else lead_topic
        if not second_pt or r"\begin{" in second_pt or has_broken_latex_env_or_braces(second_pt):
            second_pt = lead_topic
        third_pt = _clean_snippet(clean_lines[2], 140) if len(clean_lines) > 2 else second_pt
        if not third_pt or r"\begin{" in third_pt or has_broken_latex_env_or_braces(third_pt):
            third_pt = second_pt
        # Pick the richest complete formula-bearing sentence (uncensored!) for the Core Formula card
        formula_anchor = ""
        if extractive_cloze and extractive_cloze.get("source_sentence"):
            cand_anchor = str(extractive_cloze["source_sentence"]).strip()
            if not has_broken_latex_env_or_braces(
                cand_anchor
            ) and not has_unbalanced_math_or_markdown(cand_anchor):
                formula_anchor = cand_anchor
        if not formula_anchor:
            formula_anchor = next(
                (ln for ln in raw_lines if "$" in ln and r"\begin{" not in ln and len(ln) <= 320),
                "",
            )

        if zh:
            if len(skeleton) < 2:
                skeleton = [
                    f"【原文句 1】{lead_topic}",
                    f"【原文句 2】{second_pt}",
                    f"【原文句 3】{third_pt}",
                ]
            if not core_formula:
                core_formula = (
                    f"原文核心锚点：{formula_anchor}（来源：{page_label}）"
                    if formula_anchor
                    else f"本页围绕「{lead_topic}」展开，请核对定义域与前提假设（来源：{page_label}）。"
                )
            if not counterexample:
                probe_subject = _clean_snippet(lead_topic, 64)
                if (
                    not probe_subject
                    or "$" in probe_subject
                    and has_broken_latex_env_or_braces(probe_subject)
                ):
                    probe_subject = fallback_topic
                counterexample = f"边界自查提示：若改写或删去「{probe_subject}」中的关键约束，原文命题是否仍然成立？"
            if not gate_q or len(gate_choices) < 4:
                gate_tag = (
                    gate_tag or _clean_snippet(mat_title or "本页原文挖空", 14) or "本页原文核心"
                )
                if extractive_cloze:
                    gate_q = extractive_cloze["prompt"]
                    gate_choices = []
                    gate_expl = f"原文对照：{extractive_cloze['source_sentence']}（{page_label}）"
                else:
                    gate_q = f"【第 {target_loc} 页离线原文填空】请用 1 句话复述本页「{lead_topic}」成立的关键前提或核心结论："
                    gate_choices = []
                    gate_expl = f"原文依据：{second_pt or lead_topic}（{page_label}）。"
                gate_idx = 0
        else:
            if len(skeleton) < 2:
                skeleton = [
                    f"Excerpt 1: {lead_topic}",
                    f"Excerpt 2: {second_pt}",
                    f"Excerpt 3: {third_pt}",
                ]
            if not core_formula:
                core_formula = (
                    f"Grounded anchor: {formula_anchor} ({page_label})"
                    if formula_anchor
                    else f"Verify all domain and prerequisite conditions of '{lead_topic}' ({page_label})."
                )
            if not counterexample:
                probe_subject = _clean_snippet(lead_topic, 72)
                if not probe_subject or has_broken_latex_env_or_braces(probe_subject):
                    probe_subject = fallback_topic
                counterexample = (
                    f"Boundary probe: What breaks if a constraint in '{probe_subject}' is relaxed?"
                )
            if not gate_q or len(gate_choices) < 4:
                gate_tag = gate_tag or _clean_snippet(mat_title or "Page Cloze", 20) or "Page Cloze"
                if extractive_cloze:
                    gate_q = extractive_cloze["prompt"]
                    gate_choices = []
                    gate_expl = (
                        f"Grounded sentence: {extractive_cloze['source_sentence']} ({page_label})"
                    )
                else:
                    gate_q = f"[Page {target_loc} Offline Recall] State the key premise or conclusion behind '{lead_topic}':"
                    gate_choices = []
                    gate_expl = f"Grounded source: {second_pt or lead_topic} ({page_label})."
                gate_idx = 0

    if len(gate_choices) >= 4:
        seed_key = f"rb:{mid}:{target_loc}:{gate_q[:60]}"
        options_map, correct_letter = _shuffle_four_options(gate_choices, gate_idx, seed_key)
        gate_mode = "choice"
        gate_expected = options_map.get(correct_letter, "")
        gate_hint = ""
    else:
        options_map = {}
        gate_mode = "cloze"
        gate_expected = (
            extractive_cloze["expected_answer"]
            if extractive_cloze
            else (
                second_pt
                if is_offline_fallback and second_pt
                else lead_topic
                if is_offline_fallback
                else ""
            )
        )
        correct_letter = gate_expected
        gate_hint = (
            extractive_cloze["hint"]
            if extractive_cloze
            else (
                "输入挖空处的关键词或核心表达式…"
                if zh
                else "Type the missing term or core expression…"
            )
        )

    rb_check_id = "mc_rb_" + uuid.uuid4().hex[:16]
    rb_tag = gate_tag or (mat_title[:16] if mat_title else "本页核心")
    rb_mc_mode = "generative" if gate_mode == "cloze" else "choice"
    rb_now = time.time()
    with open_sqlite(db_path, timeout=10) as conn:
        ensure_closed_loop_tables(conn)
        conn.execute(
            """
            INSERT INTO practice_micro_checks(
                check_id, blindspot_tag, question, options_json, correct_answer, explanation,
                session_id, turn_id, material_id, material_title, locator,
                question_mode, expected_answer, key_concepts_json, prompt_hint, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                rb_check_id,
                rb_tag,
                gate_q,
                json.dumps(options_map, ensure_ascii=False),
                correct_letter,
                gate_expl,
                "",
                f"reading_brief:{mid}:{target_loc}",
                mid,
                mat_title or mid,
                target_loc,
                rb_mc_mode,
                gate_expected,
                json.dumps([gate_expected] if gate_expected else [], ensure_ascii=False),
                gate_hint,
                rb_now,
            ),
        )
        conn.commit()

    return {
        "material_id": mid,
        "material_title": mat_title or mid,
        "locator": target_loc,
        "skeleton": skeleton[:3],
        "core_formula_and_boundary": core_formula,
        "killer_counterexample": counterexample,
        "gate_question": {
            "check_id": rb_check_id,
            "question_mode": gate_mode,
            "blindspot_tag": rb_tag,
            "question": gate_q,
            "options": options_map,
            "correct_answer": correct_letter,
            "expected_answer": gate_expected,
            "prompt_hint": gate_hint,
            "explanation": gate_expl,
        },
        "page_symbols": page_symbols,
        "is_offline_fallback": is_offline_fallback,
        "extractive_cloze": extractive_cloze,
        "has_formula_garble": has_garble,
        "vision_used": bool(page_img_url) and not is_offline_fallback,
    }


# ── 10. Round 64 P2.1: Video Slide Keyframe -> Active Micro-Check into FSRS ──


async def generate_video_slide_micro_check(
    db_path: Path,
    *,
    material_id: str,
    keyframe_id: str = "",
    timestamp: float = 0.0,
    time_label: str = "",
    caption: str = "",
    language: str = "zh",
) -> dict[str, Any]:
    """Turn a captured lecture slide / blackboard keyframe into a 30s active recall check.

    Loads the real saved slide JPEG (when present on disk) + surrounding transcript
    context, runs Vision LLM (or honest extractive cloze fallback), and persists into
    `practice_micro_checks` so missing it immediately enters the FSRS Mistake Loop.
    """
    import base64

    from deeptutor.multi_user.learning_access import assert_learning_material
    from deeptutor.reading.store import ReadingStore
    from deeptutor.reading.video_keyframes import (
        format_media_timestamp,
        list_video_keyframes,
        resolve_keyframe_image_path,
    )

    mid = (material_id or "").strip()
    if not mid:
        raise ValueError("material_id is required")
    assert_learning_material(mid)

    rstore = ReadingStore()
    mat_title = mid
    try:
        manifest = rstore.manifest(mid)
        mat_title = str(getattr(manifest, "title", "") or mid).strip()
    except Exception as exc:
        logger.debug("rubric_and_staging:L1260 fallback skipped: %s", exc)

    slide_item: dict[str, Any] | None = None
    try:
        kf_payload = list_video_keyframes(rstore, mid)
        for item in kf_payload.get("items") or []:
            if keyframe_id and str(item.get("id") or "") == keyframe_id:
                slide_item = item
                break
    except Exception:
        slide_item = None

    eff_ts = float(slide_item.get("timestamp", timestamp) if slide_item else timestamp)
    eff_label = (str(slide_item.get("time_label") or "").strip() if slide_item else "") or (
        time_label or format_media_timestamp(eff_ts)
    )
    eff_caption = (str(slide_item.get("caption") or "").strip() if slide_item else "") or (
        caption or ""
    ).strip()
    eff_locator = int(slide_item.get("locator") or 0) if slide_item else max(1, int(eff_ts))

    image_data_url = ""
    raw_fname = ""
    if slide_item:
        raw_fname = str(slide_item.get("filename") or "").strip()
        if not raw_fname and slide_item.get("image_url"):
            raw_fname = str(slide_item["image_url"]).rstrip("/").rsplit("/", 1)[-1]
    if raw_fname:
        try:
            img_path = resolve_keyframe_image_path(rstore, mid, raw_fname)
            if img_path.exists() and img_path.stat().st_size <= 4_000_000:
                raw_bytes = img_path.read_bytes()
                mime = "image/png" if img_path.suffix.lower() == ".png" else "image/jpeg"
                b64 = base64.b64encode(raw_bytes).decode("ascii")
                image_data_url = f"data:{mime};base64,{b64}"
        except Exception:
            image_data_url = ""

    zh = language.lower().startswith("zh")
    sys_p = (
        "你是擅长网课板书精炼的认知科学导师。学生刚在视频课程中定格了下面这帧板书/幻灯片。\n"
        "请直接围绕这帧板书中的核心公式、定理条件或推导转折，出 1 道 30 秒高区分度四选一微测题（绝不考死记硬背），"
        "并提炼 1 句板书核心结论 `slide_takeaway`。\n"
        "严格只输出 JSON："
        '{"slide_takeaway":"1句话板书核心结论","blindspot_tag":"4到12字考点标签",'
        '"question":"题干（含公式用$...$）","choices":["正确结论","误区1","误区2","误区3"],'
        '"correct_index":0,"explanation":"2句话解析"}'
        if zh
        else "You are an active-learning video tutor. Based on this lecture slide frame and caption, "
        "design ONE 30-second 4-choice conceptual micro-check plus a 1-sentence `slide_takeaway`.\n"
        'Return ONLY JSON: {"slide_takeaway":"...","blindspot_tag":"...","question":"...",'
        '"choices":["correct","d1","d2","d3"],"correct_index":0,"explanation":"..."}'
    )
    usr_p = (
        f"课程视频：{mat_title}（时间锚点：{eff_label}）\n"
        f"板书周边字幕/笔记：{eff_caption or '(以所附板书截图为准)'}"
    )

    llm_data = await _call_llm_json(
        sys_p,
        usr_p,
        timeout_sec=16.0,
        image_data_url=image_data_url,
        temperature=0.3,
        purpose="slide_check",
        language=language,
    )

    slide_takeaway = ""
    blindspot_tag = ""
    question_text = ""
    choices_list: list[str] = []
    correct_idx = 0
    explanation_text = ""
    solver_verified = False
    is_offline_fallback = False

    if isinstance(llm_data, dict):
        slide_takeaway = str(llm_data.get("slide_takeaway") or "").strip()[:240]
        blindspot_tag = str(llm_data.get("blindspot_tag") or "").strip()[:32]
        question_text = str(llm_data.get("question") or "").strip()
        raw_c = llm_data.get("choices")
        if isinstance(raw_c, list) and len(raw_c) >= 4:
            choices_list = [str(c).strip() for c in raw_c[:4] if str(c).strip()]
        try:
            correct_idx = int(llm_data.get("correct_index", 0))
        except (TypeError, ValueError):
            correct_idx = 0
        explanation_text = str(llm_data.get("explanation") or "").strip()
        if question_text and len(choices_list) >= 4:
            correct_idx, solver_verified = await _verify_mcq_with_blind_solver(
                question_text, choices_list, correct_idx, language=language
            )

    extractive_cloze: dict[str, Any] | None = None
    slide_mode: str = "choice"
    slide_expected = ""
    slide_key_concepts: list[str] = []
    slide_hint = ""
    if not question_text or len(choices_list) < 4:
        # Round 65 P1.2: Never synthesize throwaway distractors offline; emit honest cloze recall!
        is_offline_fallback = True
        slide_mode = "generative"
        choices_list = []
        extractive_cloze = _build_extractive_cloze_from_text(eff_caption, language=language)
        focus = _clean_snippet(eff_caption or mat_title, 44)
        if zh:
            slide_takeaway = slide_takeaway or f"板书节点 {eff_label}：{focus}"
            blindspot_tag = blindspot_tag or f"板书节点 {eff_label}"
            if extractive_cloze:
                question_text = f"【板书 {eff_label} 离线填空】{extractive_cloze['prompt']}"
                slide_expected = extractive_cloze["expected_answer"]
                slide_key_concepts = [slide_expected]
                slide_hint = extractive_cloze["hint"]
                explanation_text = (
                    f"对照视频 {eff_label} 处板书原句：{extractive_cloze['source_sentence']}"
                )
            else:
                question_text = (
                    f"【板书 {eff_label} 主动回忆】请写出「{focus}」成立的核心条件或关键变换："
                )
                slide_expected = focus
                slide_key_concepts = list(_tokenize_keywords(focus))[:4] or [focus]
                slide_hint = "填入板书核心公式/关键词…"
                explanation_text = f"建议定格复盘视频 {eff_label} 处的推导条件：{focus}。"
        else:
            slide_takeaway = slide_takeaway or f"Slide {eff_label}: {focus}"
            blindspot_tag = blindspot_tag or f"Slide {eff_label}"
            if extractive_cloze:
                question_text = f"[Slide {eff_label} Offline Cloze] {extractive_cloze['prompt']}"
                slide_expected = extractive_cloze["expected_answer"]
                slide_key_concepts = [slide_expected]
                slide_hint = extractive_cloze["hint"]
                explanation_text = (
                    f"Grounded slide sentence at {eff_label}: {extractive_cloze['source_sentence']}"
                )
            else:
                question_text = f"[Slide {eff_label} Active Recall] State the key condition or step behind '{focus}':"
                slide_expected = focus
                slide_key_concepts = list(_tokenize_keywords(focus))[:4] or [focus]
                slide_hint = "Type the missing formula or key premise…"
                explanation_text = f"Revisit lecture slide at {eff_label}: {focus}."

    check_id = "mc_slide_" + uuid.uuid4().hex[:16]
    if slide_mode == "choice" and len(choices_list) >= 4:
        options_map, correct_letter = _shuffle_four_options(choices_list, correct_idx, check_id)
    else:
        options_map = {}
        correct_letter = slide_expected
    now = time.time()
    with open_sqlite(db_path, timeout=10) as conn:
        ensure_closed_loop_tables(conn)
        conn.execute(
            """
            INSERT INTO practice_micro_checks(
                check_id, blindspot_tag, question, options_json, correct_answer, explanation,
                session_id, turn_id, material_id, material_title, locator,
                question_mode, expected_answer, key_concepts_json, prompt_hint, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                check_id,
                blindspot_tag,
                question_text,
                json.dumps(options_map, ensure_ascii=False),
                correct_letter,
                explanation_text,
                "",
                keyframe_id or f"slide:{eff_label}",
                mid,
                mat_title,
                max(0, eff_locator),
                slide_mode,
                slide_expected,
                json.dumps(slide_key_concepts, ensure_ascii=False),
                slide_hint,
                now,
            ),
        )
        conn.commit()

    return {
        "check_id": check_id,
        "question_mode": slide_mode,
        "blindspot_tag": blindspot_tag,
        "slide_takeaway": slide_takeaway or eff_caption[:120],
        "time_label": eff_label,
        "timestamp": eff_ts,
        "question": question_text,
        "options": options_map,
        "expected_answer": slide_expected,
        "prompt_hint": slide_hint,
        "material_id": mid,
        "material_title": mat_title,
        "locator": max(0, eff_locator),
        "vision_used": bool(image_data_url),
        "solver_verified": solver_verified,
        "is_offline_fallback": is_offline_fallback,
        "extractive_cloze": extractive_cloze,
    }


from .staging_ops import (  # noqa: E402, F401
    auto_draft_staged_cards_from_turn,
    batch_decide_staged_cards,
    decide_staged_card,
    list_staged_cards,
    undo_auto_enqueued_card,
)

_install_facade_module(__name__, (_subjective_grading,))
