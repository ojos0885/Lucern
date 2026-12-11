"""Round 67 P1.2 (Q10): Soft-Gated 5-Minute Chapter Boss Checkpoint & Top-3 ROI Weakness Radar.

Core guarantees:
1. **5-Minute Zero-Hint Interleaved Chapter Boss Checkpoint**:
   - Generates a 5-question zero-hint interleaved checkpoint across a Mastery module's KCs,
     always including ``>= 1`` unseen isomorphic transfer item (``is_unseen_transfer=True``).
   - Graded strictly via unified ``grade_recall`` + ``grade_key_point_checklist`` within a
     5-minute (``300s``) window.
   - Scoring ``>= 80%`` (``>= 4/5``) awards ``verified_chapter_mastery=True`` (the
     ``闭卷真掌握`` gold badge on ``ModuleOutline``).
   - **Soft-gated**: Missed items are automatically queued into ``imported_boss_*`` as
     immediate Phase-1 mistakes (``due_at = now``) WITHOUT re-locking downstream modules!
2. **Plain-Language Top-3 Highest-ROI Weaknesses**:
   - Ranks KCs by ``(1 - retrievability) * (1 + lapses + due_cards) * (1 - p_mastery * 0.5)``
     so learners see their highest-leverage 10-minute score gain targets immediately.
"""

from __future__ import annotations

import asyncio
from contextlib import closing
import hashlib
import json
import logging
from pathlib import Path
import re
import sqlite3
import time
from typing import Any
import uuid

from deeptutor.learning.pending import (
    call_with_supported_kwargs,
    derive_subject_id,
    is_chem_subject,
)
from deeptutor.reading.paper_guard import enforce_paper_fsrs_guard

from . import answers as _answers_mod
from .answers import check_answer
from .card_quality import audit_card_candidate, has_unbalanced_math_or_markdown
from .closed_loop_engine import llm_helpers as _closed_loop_llm_helpers
from .encoding_ladder import grade_key_point_checklist_async
from .grading import grade_recall
from .learner_model import compute_kc_mastery_states
from .stem_checkpoint_bank import generate_module_stem_items, is_stem_module

_ORIG_CLOSED_LOOP_CALL_LLM_JSON = getattr(_closed_loop_llm_helpers, "_call_llm_json", None)

logger = logging.getLogger(__name__)

BOSS_TIME_LIMIT_SEC = 300
BOSS_QUESTION_COUNT = 5
BOSS_PASS_PCT = 80.0
PRETEST_TIME_LIMIT_SEC = 180
PRETEST_QUESTION_COUNT = 3


def ensure_chapter_checkpoint_tables(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS practice_chapter_checkpoints (
            checkpoint_id TEXT PRIMARY KEY,
            path_id TEXT NOT NULL,
            module_id TEXT NOT NULL,
            module_name TEXT NOT NULL DEFAULT '',
            questions_json TEXT NOT NULL DEFAULT '[]',
            results_json TEXT NOT NULL DEFAULT '[]',
            time_limit_sec INTEGER NOT NULL DEFAULT 300,
            started_at REAL NOT NULL,
            submitted_at REAL,
            elapsed_sec INTEGER NOT NULL DEFAULT 0,
            score_earned INTEGER NOT NULL DEFAULT 0,
            score_total INTEGER NOT NULL DEFAULT 5,
            score_pct REAL NOT NULL DEFAULT 0.0,
            passed INTEGER NOT NULL DEFAULT 0,
            queued_entry_ids_json TEXT NOT NULL DEFAULT '[]',
            verifiable INTEGER NOT NULL DEFAULT 1,
            unverifiable_reason TEXT NOT NULL DEFAULT '',
            fsrs_suppressed_reason TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX IF NOT EXISTS idx_chapter_checkpoints_path_mod
            ON practice_chapter_checkpoints(path_id, module_id, passed);
        """
    )
    cols = {row[1] for row in conn.execute("PRAGMA table_info(practice_chapter_checkpoints)").fetchall()}
    if "verifiable" not in cols:
        try:
            conn.execute("ALTER TABLE practice_chapter_checkpoints ADD COLUMN verifiable INTEGER NOT NULL DEFAULT 1")
        except sqlite3.OperationalError:
            pass
    if "unverifiable_reason" not in cols:
        try:
            conn.execute("ALTER TABLE practice_chapter_checkpoints ADD COLUMN unverifiable_reason TEXT NOT NULL DEFAULT ''")
        except sqlite3.OperationalError:
            pass
    if "mode" not in cols:
        try:
            conn.execute("ALTER TABLE practice_chapter_checkpoints ADD COLUMN mode TEXT NOT NULL DEFAULT 'boss'")
        except sqlite3.OperationalError:
            pass
    if "fsrs_suppressed_reason" not in cols:
        try:
            conn.execute("ALTER TABLE practice_chapter_checkpoints ADD COLUMN fsrs_suppressed_reason TEXT NOT NULL DEFAULT ''")
        except sqlite3.OperationalError:
            pass


def _read_module_checkpoint_badges(
    conn: sqlite3.Connection, path_id: str, module_id: str | None = None,
) -> dict[str, dict[str, Any]]:
    rows = conn.execute(
        """SELECT module_id, mode, started_at, submitted_at, score_pct, passed,
                  verifiable, elapsed_sec, time_limit_sec
           FROM practice_chapter_checkpoints
           WHERE path_id = ? AND submitted_at IS NOT NULL AND (? IS NULL OR module_id = ?)
           ORDER BY submitted_at, checkpoint_id""",
        (path_id, module_id, module_id),
    )
    out: dict[str, dict[str, Any]] = {}
    baseline_submitted: dict[str, float] = {}
    for row in rows:
        mid = row["module_id"]
        if not mid:
            continue
        slot = out.setdefault(mid, {
            "passed": False,
            "best_score_pct": None,
            "attempts": 0,
            "pretest_score_pct": None,
            "gain_delta_pct": None,
        })
        is_pretest = row["mode"] == "pretest"
        if not is_pretest:
            slot["attempts"] += 1
        if not row["verifiable"] or row["elapsed_sec"] > row["time_limit_sec"] + 15:
            continue
        score = round(float(row["score_pct"]), 1)
        if is_pretest:
            if mid not in baseline_submitted:
                slot["pretest_score_pct"] = score
                baseline_submitted[mid] = row["submitted_at"]
            continue

        slot["passed"] |= bool(row["passed"])
        best = slot["best_score_pct"]
        slot["best_score_pct"] = score if best is None else max(best, score)
        if mid in baseline_submitted and row["started_at"] >= baseline_submitted[mid]:
            gain = round(score - slot["pretest_score_pct"], 1)
            best_gain = slot["gain_delta_pct"]
            slot["gain_delta_pct"] = gain if best_gain is None else max(best_gain, gain)
    return out


def list_module_checkpoint_badges(db_path: Path, path_id: str) -> dict[str, dict[str, Any]]:
    """Return module badge and chronologically paired learning gain."""
    pid = (path_id or "").strip()
    if not pid or not db_path.exists():
        return {}
    try:
        with closing(sqlite3.connect(db_path, timeout=6)) as conn:
            conn.row_factory = sqlite3.Row
            ensure_chapter_checkpoint_tables(conn)
            return _read_module_checkpoint_badges(conn, pid)
    except Exception as exc:  # noqa: BLE001
        logger.debug("list_module_checkpoint_badges skipped: %s", exc)
        return {}


def _synthesize_kp_question(
    kp_id: str,
    kp_name: str,
    *,
    variant_seed: int,
    unseen_transfer: bool,
    zh: bool,
) -> dict[str, Any] | None:
    """Build a deterministic, quality-audited checkpoint item (including unseen transfer variants)."""
    low = kp_name.casefold()
    prefix_zh = "【未见变式迁移】" if unseen_transfer else "【闭卷交错核验】"
    prefix_en = "[Unseen Transfer] " if unseen_transfer else "[Closed-Book Check] "

    if any(k in low for k in ("导数", "求导", "链式法则", "derivative", "chain rule")):
        coeff = 4 + (variant_seed % 5)
        return {
            "kc_id": kp_id,
            "kc_name": kp_name,
            "question": (
                f"{prefix_zh}求复合函数 $f(x) = \\sin({coeff}x)$ 的一阶导数 $f'(x)$。"
                if zh
                else f"{prefix_en}Find the first derivative $f'(x)$ of $f(x) = \\sin({coeff}x)$."
            ),
            "expected_answer": f"{coeff}*cos({coeff}*x)",
            "explanation": f"根据链式法则，外层导数 cos({coeff}x) 乘以内层导数 {coeff}。" if zh else f"Chain rule yields {coeff}*cos({coeff}*x).",
            "question_type": "fill_blank",
            "options": {},
            "is_unseen_transfer": unseen_transfer,
        }

    if any(k in low for k in ("积分", "换元", "integral")):
        power = 2 + (variant_seed % 3)
        return {
            "kc_id": kp_id,
            "kc_name": kp_name,
            "question": (
                f"{prefix_zh}计算定积分 $\\int_0^1 {power}x^{{{power - 1}}}\\,e^{{x^{power}}}\\,dx$ 的精确值。"
                if zh
                else f"{prefix_en}Evaluate $\\int_0^1 {power}x^{{{power - 1}}}\\,e^{{x^{power}}}\\,dx$ exactly."
            ),
            "expected_answer": "e - 1",
            "explanation": f"令 u = x^{power}，上下限仍为 [0,1]，积分得 e - 1。" if zh else "Substitute u = x^p over [0,1] to get e - 1.",
            "question_type": "fill_blank",
            "options": {},
            "is_unseen_transfer": unseen_transfer,
        }

    if any(k in low for k in ("特征值", "行列式", "eigenvalue", "determinant")):
        a_val = 3 + variant_seed
        b_val = 6 + variant_seed
        if "特征值" in low or "eigenvalue" in low:
            return {
                "kc_id": kp_id,
                "kc_name": kp_name,
                "question": (
                    f"{prefix_zh}设上三角矩阵 $M = \\begin{{pmatrix}} {a_val} & -2 \\\\ 0 & {b_val} \\end{{pmatrix}}$，求 $M$ 的所有特征值之和（迹）。"
                    if zh
                    else f"{prefix_en}Find the sum of eigenvalues (trace) of $M = \\begin{{pmatrix}} {a_val} & -2 \\\\ 0 & {b_val} \\end{{pmatrix}}$."
                ),
                "expected_answer": str(a_val + b_val),
                "explanation": f"上三角矩阵特征值为主对角线元素 {a_val} 与 {b_val}，和为 {a_val + b_val}。" if zh else f"Sum diagonal eigenvalues {a_val} + {b_val}.",
                "question_type": "fill_blank",
                "options": {},
                "is_unseen_transfer": unseen_transfer,
            }
        return {
            "kc_id": kp_id,
            "kc_name": kp_name,
            "question": (
                f"{prefix_zh}求对角/上三角矩阵 $A = \\begin{{pmatrix}} {a_val} & 1 \\\\ 0 & {b_val} \\end{{pmatrix}}$ 的行列式 $\\det(A)$。"
                if zh
                else f"{prefix_en}Compute $\\det(A)$ for $A = \\begin{{pmatrix}} {a_val} & 1 \\\\ 0 & {b_val} \\end{{pmatrix}}$."
            ),
            "expected_answer": str(a_val * b_val),
            "explanation": f"上三角矩阵行列式等于主对角线元素乘积 {a_val}*{b_val}={a_val * b_val}。" if zh else f"Product of diagonal entries is {a_val * b_val}.",
            "question_type": "fill_blank",
            "options": {},
            "is_unseen_transfer": unseen_transfer,
        }

    if "极限" in low or re.search(r"\blimits?\b", low):
        k_val = 2 + (variant_seed % 5)
        return {
            "kc_id": kp_id,
            "kc_name": kp_name,
            "question": (
                f"{prefix_zh}计算极限 $\\lim_{{x \\to 0}} \\frac{{\\sin({k_val}x)}}{{x}}$ 的值。"
                if zh
                else f"{prefix_en}Evaluate $\\lim_{{x \\to 0}} \\frac{{\\sin({k_val}x)}}{{x}}$."
            ),
            "expected_answer": str(k_val),
            "explanation": f"利用等价无穷小 sin({k_val}x) ~ {k_val}x，极限为 {k_val}。" if zh else f"By sin(kx)/x -> k, the limit is {k_val}.",
            "question_type": "fill_blank",
            "options": {},
            "is_unseen_transfer": unseen_transfer,
        }

    return None


def _public_checkpoint_questions(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "item_id": str(q["item_id"]),
            "kc_id": str(q["kc_id"]),
            "kc_name": str(q["kc_name"]),
            "question": str(q["question"]),
            "question_type": str(q.get("question_type") or "fill_blank"),
            "options": q.get("options") or {},
            "is_unseen_transfer": bool(q.get("is_unseen_transfer")),
        }
        for q in items
    ]


def _collect_module_candidate_items(
    db_path: Path,
    *,
    pid: str,
    target_mod: Any,
    kps: list[Any],
    zh: bool,
    allowed_material_ids: set[str] | None = None,
    subject_id: str = "",
    seed_base: int | None = None,
    prog: Any = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Collect SAQUET-audited existing DB cards and deterministic STEM synthetic items."""
    kp_ids = [kp.id for kp in kps]
    existing_cards: list[dict[str, Any]] = []
    if db_path.exists():
        with closing(sqlite3.connect(db_path, timeout=6)) as conn:
            conn.row_factory = sqlite3.Row
            has_nb = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='notebook_entries'"
            ).fetchone()
            if has_nb and kp_ids:
                from deeptutor.services.cognition.identity import normalize_label, scope_keys
                from deeptutor.services.cognition.schema import ensure_cognition_schema

                ensure_cognition_schema(conn)
                user, workspace = scope_keys(None, None)
                tags = {kp.id: kp for kp in kps}
                for kp in kps:
                    rows = conn.execute(
                        """SELECT kc_id FROM kc_objective_links
                           WHERE user_id=? AND workspace_id=? AND path_id=? AND objective_id=?
                           UNION SELECT kc_id FROM kc_aliases
                           WHERE user_id=? AND workspace_id=? AND alias_norm=?
                           AND alias_kind IN ('label','legacy_kp_id')""",
                        (user, workspace, pid, kp.id, user, workspace, normalize_label(kp.id)),
                    )
                    for (canonical,) in rows:
                        tags.setdefault(canonical, kp)
                placeholders = ",".join("?" for _ in tags)
                from deeptutor.multi_user.learning_access import (
                    learning_path_material_ids,
                    notebook_entry_acl_sql,
                )

                acl_sql, acl_params = notebook_entry_acl_sql(allowed_material_ids, alias="n")
                bound_mids = learning_path_material_ids(pid)
                resolved_mat = (
                    sorted(bound_mids)[0]
                    if bound_mids
                    else (
                        ""
                        if pid.startswith("topic_")
                        else (pid[4:] if pid.startswith("mat_") else pid)
                    )
                )
                if resolved_mat:
                    scope_sql = "(n.mastery_path_id = ? OR (COALESCE(n.mastery_path_id, '') = '' AND n.material_id IN (?, ?)))"
                    scope_params: list[Any] = [pid, pid, resolved_mat]
                else:
                    scope_sql = "n.mastery_path_id = ?"
                    scope_params = [pid]
                rows = conn.execute(
                    f"""SELECT n.question, n.question_type, n.options_json, n.correct_answer,
                               n.explanation, n.knowledge_point_id
                        FROM notebook_entries n
                        LEFT JOIN sessions s ON s.id = n.session_id
                        WHERE n.knowledge_point_id IN ({placeholders})
                          AND {scope_sql}
                          AND (n.session_id IS NULL OR s.deleted_at IS NULL)
                          AND TRIM(COALESCE(n.correct_answer, '')) != ''
                          {acl_sql}
                        ORDER BY n.id DESC LIMIT 12""",  # nosec B608 - fixed scope SQL; values bound
                    [*tags, *scope_params, *acl_params],
                ).fetchall()
                for r in rows:
                    opts = {}
                    try:
                        opts = json.loads(r["options_json"] or "{}")
                    except Exception:  # noqa: BLE001
                        opts = {}
                    cand = {
                        "kc_id": tags[r["knowledge_point_id"]].id,
                        "kc_name": tags[r["knowledge_point_id"]].name,
                        "subject_id": subject_id or derive_subject_id(knowledge_point_id=str(r["knowledge_point_id"] or "")),
                        "question": str(r["question"] or "").strip(),
                        "expected_answer": str(r["correct_answer"] or "").strip(),
                        "explanation": str(r["explanation"] or "").strip(),
                        "question_type": str(r["question_type"] or "fill_blank"),
                        "options": opts if isinstance(opts, dict) else {},
                        "is_unseen_transfer": False,
                    }
                    if call_with_supported_kwargs(
                        audit_card_candidate,
                        question=cand["question"],
                        correct_answer=cand["expected_answer"],
                        options=cand["options"],
                        subject_id=cand["subject_id"],
                    )["passed"]:
                        existing_cards.append(cand)

    questions: list[dict[str, Any]] = []
    seen_q_texts: set[str] = set()
    for card in existing_cards:
        if len(questions) >= BOSS_QUESTION_COUNT - 1:
            break
        if card["question"] in seen_q_texts:
            continue
        seen_q_texts.add(card["question"])
        questions.append(card)

    effective_seed = int(seed_base) if seed_base is not None else (time.time_ns() & 0x7FFFFFFF)
    bank_items = generate_module_stem_items(
        prog=prog,
        target_mod=target_mod,
        kps=kps,
        count=BOSS_QUESTION_COUNT,
        zh=zh,
        seed_base=effective_seed,
        subject_id=subject_id,
        require_unseen_transfer=True,
        existing_questions=questions,
    )
    for item in bank_items:
        if len(questions) >= BOSS_QUESTION_COUNT:
            break
        q_text = str(item.get("question") or "").strip()
        if not q_text or q_text in seen_q_texts:
            continue
        seen_q_texts.add(q_text)
        questions.append(item)

    if len(questions) < BOSS_QUESTION_COUNT:
        legacy_seed = effective_seed % 97
        for idx_cursor in range(len(kps) * BOSS_QUESTION_COUNT):
            if len(questions) == BOSS_QUESTION_COUNT:
                break
            kp = kps[idx_cursor % len(kps)]
            has_unseen = any(q.get("is_unseen_transfer") for q in questions)
            make_unseen = (not has_unseen and len(questions) == BOSS_QUESTION_COUNT - 1) or (idx_cursor >= len(kps))
            synth = _synthesize_kp_question(
                kp.id,
                kp.name,
                variant_seed=legacy_seed + idx_cursor + 1,
                unseen_transfer=make_unseen,
                zh=zh,
            )
            if synth is None or synth["question"] in seen_q_texts:
                continue
            synth_sid = derive_subject_id(subject_id=subject_id, kc_id=kp.id)
            if not call_with_supported_kwargs(
                audit_card_candidate,
                question=synth["question"],
                correct_answer=synth["expected_answer"],
                options=synth.get("options"),
                subject_id=synth_sid,
            )["passed"]:
                continue
            if synth_sid and not synth.get("subject_id"):
                synth["subject_id"] = synth_sid
            seen_q_texts.add(synth["question"])
            questions.append(synth)
    return existing_cards, questions


_BOILERPLATE_MARKERS: tuple[str, ...] = (
    "离线自测练习",
    "暂不可验证",
    "构成要件",
    "不看讲义",
    "governing criteria, boundary conditions, and one counterexample",
)


def _contains_checkpoint_boilerplate(text: str) -> bool:
    low = (text or "").casefold()
    return any(marker.casefold() in low for marker in _BOILERPLATE_MARKERS)


async def _call_checkpoint_llm_json(
    sys_prompt: str,
    user_prompt: str,
    *,
    timeout_sec: float = 28.0,
) -> dict[str, Any] | None:
    """Call LLM JSON for checkpoints using `parse_json_response()` while honoring test mocks on `_call_llm_json`."""
    from . import closed_loop_engine

    patched_fn = getattr(closed_loop_engine, "_call_llm_json", None)
    if (
        patched_fn is not None
        and patched_fn is not _ORIG_CLOSED_LOOP_CALL_LLM_JSON
    ):
        res = await patched_fn(sys_prompt, user_prompt, timeout_sec=timeout_sec)
        if isinstance(res, dict):
            return res
        if isinstance(res, str):
            from deeptutor.utils.json_parser import parse_json_response

            parsed = parse_json_response(res, fallback=None)
            return parsed if isinstance(parsed, dict) else None
        return None

    try:
        from deeptutor.services.llm import complete
        from deeptutor.services.llm.metrics import operation_usage_scope
        from deeptutor.utils.json_parser import parse_json_response

        with operation_usage_scope(
            task_kind="practice_closed_loop",
            prompt_version="checkpoint-mcq-v2",
        ):
            raw = await asyncio.wait_for(
                complete(
                    user_prompt,
                    system_prompt=sys_prompt,
                    temperature=0.35,
                    max_tokens=2200,
                ),
                timeout=timeout_sec,
            )
        parsed = parse_json_response(str(raw or ""), fallback=None)
        return parsed if isinstance(parsed, dict) else None
    except Exception as exc:  # noqa: BLE001
        logger.debug("Checkpoint LLM JSON call fell back: %s", type(exc).__name__)
        return None


def _resolve_checkpoint_kc(
    raw: dict[str, Any],
    kps: list[Any],
    *,
    has_zero_index: bool,
) -> Any | None:
    by_exact: dict[str, Any] = {}
    by_lower: dict[str, Any] = {}
    by_name: dict[str, Any] = {}
    for kp in kps:
        kid = str(getattr(kp, "id", "") or "").strip()
        akid = str(getattr(kp, "atlas_kc_id", "") or "").strip()
        kname = str(getattr(kp, "name", "") or "").strip()
        if kid:
            by_exact[kid] = kp
            by_lower[kid.casefold()] = kp
        if akid:
            by_exact[akid] = kp
            by_lower[akid.casefold()] = kp
        if kname:
            by_name[kname.casefold()] = kp

    raw_kid = str(raw.get("kc_id") or "").strip()
    raw_kname = str(raw.get("kc_name") or "").strip()

    if raw_kid in by_exact:
        return by_exact[raw_kid]
    if raw_kid.casefold() in by_lower:
        return by_lower[raw_kid.casefold()]
    if raw_kid.isdigit():
        num = int(raw_kid)
        idx = num if (has_zero_index or num == 0) else (num - 1)
        if 0 <= idx < len(kps):
            return kps[idx]
    if raw_kid and raw_kid.casefold() in by_name:
        return by_name[raw_kid.casefold()]
    if raw_kname and raw_kname.casefold() in by_name:
        return by_name[raw_kname.casefold()]
    return None


def _normalize_checkpoint_options(raw_opts: Any) -> dict[str, str]:
    letters = ("A", "B", "C", "D")
    out: dict[str, str] = {}
    if isinstance(raw_opts, dict):
        for k, v in raw_opts.items():
            clean_k = re.sub(r"^[\s(（]+|[\s.):：、)）]+$", "", str(k or "").strip()).upper()
            clean_v = str(v or "").strip()
            if clean_k in letters and clean_v:
                out[clean_k] = clean_v
    elif isinstance(raw_opts, list) and len(raw_opts) == 4:
        for letter, item in zip(letters, raw_opts, strict=True):
            txt = str(item or "").strip()
            txt = re.sub(r"^(?:[（(]\s*[A-Da-d]\s*[)）]\s*|[A-Da-d]\s*[.):：、]\s*)", "", txt).strip()
            if txt:
                out[letter] = txt
    return out


def _normalize_checkpoint_answer(
    raw_ans: Any,
    opts: dict[str, str],
) -> str:
    ans = str(raw_ans if raw_ans is not None else "").strip()
    if not ans or set(opts) != {"A", "B", "C", "D"}:
        return ""
    up = ans.upper()
    if up in opts:
        return up
    m = re.match(r"^(?:[（(]\s*([A-Da-d])\s*[)）]|([A-Da-d])(?:\s*[.):：、]|$))", ans)
    if m:
        key = (m.group(1) or m.group(2)).upper()
        if key in opts:
            return key
    stripped_ans = re.sub(
        r"^(?:[（(]\s*[A-Da-d]\s*[)）]\s*|[A-Da-d]\s*[.):：、]\s*)",
        "",
        ans,
    ).strip().casefold()
    for k, v in opts.items():
        v_norm = v.strip().casefold()
        if v_norm == ans.casefold() or (stripped_ans and v_norm == stripped_ans):
            return k
    if ans in {"0", "1", "2", "3"}:
        return ("A", "B", "C", "D")[int(ans)]
    return ""


async def _generate_unseen_non_stem_items_llm(
    *,
    module_name: str,
    module_objective: str,
    kps: list[Any],
    needed: int,
    zh: bool,
    is_stem: bool = False,
    subject_id: str = "",
) -> list[dict[str, Any]]:
    """Generate genuine unseen scenario/computation MCQs via LLM + 0-token deterministic quality gate."""
    if needed <= 0 or not kps:
        return []
    kp_briefs = [
        {"kc_id": kp.id, "kc_name": kp.name}
        for kp in kps[: min(6, len(kps))]
    ]
    if is_stem:
        sys_prompt = (
            "你是资深理工科命题专家。请针对下列知识点命制全新的计算或应用型四选一单选题："
            "1) 必须包含具体数值、几何条件或科学情境，所有公式规范使用 KaTeX `$...$` 包裹；"
            "2) 四个选项长度均衡，三个干扰项须对应真实常见计算错误或概念误区，严禁使用“总是/绝对/一定/从不”等绝对化词，严禁在题干泄露答案；"
            "3) 给出清晰分步推导 `explanation`；严禁生成“请阐述构成要件与反例”“适用前提”“不看讲义”等空洞模板。"
            '仅输出 JSON: {"items":[{"kc_id":"...","kc_name":"...","question":"...","options":{"A":"...","B":"...","C":"...","D":"..."},"expected_answer":"A","explanation":"..."}]}'
            if zh
            else (
                "You are a STEM assessment specialist. Write novel quantitative or applied 4-choice MCQs for the listed KCs: "
                "1) Include concrete numerical/scientific scenarios with valid KaTeX `$...$` math; "
                "2) Keep all 4 options balanced in length with misconception-based distractors (no absolutes like always/never, never leak answer in stem); "
                "3) Provide step-by-step derivations in `explanation`. Never output generic essay/template prompts. "
                'Output ONLY JSON: {"items":[{"kc_id":"...","kc_name":"...","question":"...","options":{"A":"...","B":"...","C":"...","D":"..."},"expected_answer":"A","explanation":"..."}]}'
            )
        )
    else:
        sys_prompt = (
            "你是高水平学科命题专家（法学/医学/历史/政治/经管/人文概念）。请为下列知识点命制全新具体案例或概念辨析四选一单选题："
            "1) 必须构造具体情境或实证辨析，严禁使用“请阐述……适用前提、构成要件及反例”“不看讲义”等空洞元提示；"
            "2) 严禁在题干泄露正确答案，严禁使用“总是/绝对/一定/从不”等送分干扰项，四个选项长度均衡且基于真实常见误区；"
            "3) 涉及数学或统计符号请使用 KaTeX `$...$`，并给出简洁精准解析 `explanation`。"
            '仅输出 JSON: {"items":[{"kc_id":"...","kc_name":"...","question":"...","options":{"A":"...","B":"...","C":"...","D":"..."},"expected_answer":"A","explanation":"..."}]}'
            if zh
            else (
                "You are an educational assessment specialist. Write novel concrete case-study or conceptual discrimination 4-choice MCQs for the listed KCs. "
                "Never leak the answer in the stem, keep all 4 options similar in length, avoid absolute-word giveaway distractors, "
                "and strictly avoid empty meta-prompts asking to recite criteria or counterexamples. "
                'Output ONLY JSON: {"items":[{"kc_id":"...","kc_name":"...","question":"...","options":{"A":"...","B":"...","C":"...","D":"..."},"expected_answer":"A","explanation":"..."}]}'
            )
        )
    user_prompt = json.dumps(
        {
            "module_name": module_name,
            "module_objective": module_objective,
            "count": needed,
            "knowledge_points": kp_briefs,
        },
        ensure_ascii=False,
    )
    parsed = await _call_checkpoint_llm_json(
        sys_prompt,
        user_prompt,
        timeout_sec=28.0,
    )
    if not isinstance(parsed, dict) or not isinstance(parsed.get("items"), list):
        return []

    raw_items = [it for it in parsed["items"] if isinstance(it, dict)]
    has_zero_index = any(str(it.get("kc_id") or "").strip() == "0" for it in raw_items)

    accepted: list[dict[str, Any]] = []
    for raw in raw_items:
        if len(accepted) >= needed:
            break
        kp_match = _resolve_checkpoint_kc(raw, kps, has_zero_index=has_zero_index)
        if kp_match is None:
            continue

        q_text = str(raw.get("question") or "").strip()
        exp_text = str(raw.get("explanation") or "").strip()
        if not q_text or _contains_checkpoint_boilerplate(q_text) or _contains_checkpoint_boilerplate(exp_text):
            continue

        opts = _normalize_checkpoint_options(raw.get("options"))
        if set(opts) != {"A", "B", "C", "D"}:
            continue
        raw_expected = next(
            (
                raw[k]
                for k in ("expected_answer", "correct_answer", "answer")
                if raw.get(k) is not None and str(raw.get(k)).strip() != ""
            ),
            None,
        )
        answer_key = _normalize_checkpoint_answer(
            raw_expected,
            opts,
        )
        if not answer_key:
            continue

        if (
            has_unbalanced_math_or_markdown(q_text)
            or has_unbalanced_math_or_markdown(exp_text)
            or any(has_unbalanced_math_or_markdown(val) for val in opts.values())
        ):
            continue

        item_sid = derive_subject_id(
            subject_id=subject_id,
            kc_id=str(kp_match.id),
            atlas_kc_id=str(getattr(kp_match, "atlas_kc_id", "") or ""),
        )
        audit = call_with_supported_kwargs(
            audit_card_candidate,
            question=q_text,
            correct_answer=answer_key,
            options=opts,
            unseen_transfer=True,
            subject_id=item_sid,
        )
        if not audit.get("passed"):
            continue

        accepted.append(
            {
                "kc_id": str(kp_match.id),
                "kc_name": str(kp_match.name),
                "subject_id": item_sid,
                "question": q_text,
                "expected_answer": answer_key,
                "explanation": exp_text,
                "question_type": "single_choice",
                "options": opts,
                "is_unseen_transfer": True,
            }
        )
    return accepted


def _build_honest_unverifiable_practice_items(
    *,
    kps: list[Any],
    module_name: str,
    existing_questions: list[dict[str, Any]],
    zh: bool,
) -> list[dict[str, Any]]:
    """Build non-leaking self-retrieval practice prompts when offline non-STEM cannot verify mastery.

    Crucial R68 Q3 guarantee:
    - Open self-check prompts have no reference answer or automatic grade.
    - Session is persisted with `verifiable = 0` so it NEVER awards a gold mastery badge!
    """
    out = list(existing_questions)
    seen = {q["question"] for q in out}
    for idx, kp in enumerate(kps):
        if len(out) >= min(BOSS_QUESTION_COUNT, max(len(kps), 1)):
            break
        q_text = (
            f"【离线自测练习 · 暂不可验证】结合本节「{module_name}」所学，请不看讲义完整阐述第 {idx + 1} 个核心考点（{kp.name}）的适用前提、构成要件及一个易混淆反例。"
            if zh
            else f"[Offline Practice · Unverified] From memory for '{module_name}', explain the governing criteria, boundary conditions, and one counterexample for topic #{idx + 1} ({kp.name})."
        )
        if q_text in seen:
            continue
        seen.add(q_text)
        out.append(
            {
                "kc_id": kp.id,
                "kc_name": kp.name,
                "question": q_text,
                "expected_answer": "",
                "explanation": (
                    "这一题用于自查。请对照教材核对适用前提、要件及反例。"
                    if zh
                    else "Use the textbook to check the prerequisites, criteria, and counterexample in your answer."
                ),
                "question_type": "short_answer",
                "options": {},
                "is_unseen_transfer": False,
            }
        )
    return out


def _persist_checkpoint_session(
    db_path: Path,
    *,
    pid: str,
    mid: str,
    module_name: str,
    questions: list[dict[str, Any]],
    verifiable: bool,
    unverifiable_reason: str,
    mode: str = "boss",
) -> dict[str, Any]:
    clean_mode = "pretest" if mode == "pretest" else "boss"
    time_limit = PRETEST_TIME_LIMIT_SEC if clean_mode == "pretest" else BOSS_TIME_LIMIT_SEC
    for i, q in enumerate(questions, start=1):
        q["item_id"] = f"{clean_mode}_q{i}" if clean_mode == "pretest" else f"boss_q{i}"

    checkpoint_id = "chk_" + uuid.uuid4().hex[:14]
    now = time.time()
    with closing(sqlite3.connect(db_path, timeout=6)) as conn, conn:
        ensure_chapter_checkpoint_tables(conn)
        conn.execute(
            """INSERT INTO practice_chapter_checkpoints(
                checkpoint_id, path_id, module_id, module_name, questions_json,
                time_limit_sec, started_at, score_total, verifiable, unverifiable_reason, mode
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                checkpoint_id,
                pid,
                mid,
                module_name,
                json.dumps(questions, ensure_ascii=False),
                time_limit,
                now,
                len(questions),
                1 if verifiable else 0,
                unverifiable_reason,
                clean_mode,
            ),
        )

    return {
        "checkpoint_id": checkpoint_id,
        "path_id": pid,
        "module_id": mid,
        "module_name": module_name,
        "mode": clean_mode,
        "time_limit_sec": time_limit,
        "hints_enabled": False,
        "pass_threshold_pct": BOSS_PASS_PCT,
        "verifiable": verifiable,
        "unverifiable_reason": unverifiable_reason,
        "unseen_transfer_count": sum(1 for q in questions if q.get("is_unseen_transfer")),
        "questions": _public_checkpoint_questions(questions),
    }


def _assert_checkpoint_path_access(
    path_id: str,
    *,
    allowed_material_ids: set[str] | frozenset[str] | None = None,
) -> None:
    """R6-BLOCKER-03 + R7-MAJOR-01: Enforce multi-user reading-material ACL on checkpoint path_id,
    preserving legitimately allowed `mat_<mid>` material spines and bound TopicSources."""
    from deeptutor.multi_user.learning_access import assert_learning_path_access

    assert_learning_path_access(path_id, allowed_material_ids=allowed_material_ids)


def start_chapter_checkpoint(
    db_path: Path,
    *,
    path_id: str,
    module_id: str,
    mode: str = "boss",
    language: str = "zh",
    allow_unverifiable_practice: bool = False,
    allowed_material_ids: set[str] | None = None,
    seed: int | None = None,
) -> dict[str, Any]:
    """Start a 5-minute Boss Checkpoint or optional 3-question Pre-Test Baseline (sync deterministic entry)."""
    from deeptutor.learning.storage import LearningStore

    clean_mode = "pretest" if mode == "pretest" else "boss"
    target_count = PRETEST_QUESTION_COUNT if clean_mode == "pretest" else BOSS_QUESTION_COUNT
    zh = (language or "zh").lower().startswith("zh")
    pid = (path_id or "").strip()
    mid = (module_id or "").strip()
    if not pid or not mid:
        raise ValueError("path_id and module_id are required")
    _assert_checkpoint_path_access(pid, allowed_material_ids=allowed_material_ids)

    lstore = LearningStore()
    prog = lstore.load(pid)
    if prog is None:
        raise LookupError(f"Mastery path not found: {pid}")

    target_mod = next((m for m in (prog.modules or []) if m.id == mid), None)
    if target_mod is None:
        raise LookupError(f"Module {mid} not found in path {pid}")

    kps = list(target_mod.knowledge_points or [])
    if not kps:
        raise ValueError(f"Module {mid} has no knowledge points")

    subject_id = str(getattr(prog, "atlas_subject_id", "") or "").strip()
    _, questions = _collect_module_candidate_items(
        db_path,
        pid=pid,
        target_mod=target_mod,
        kps=kps,
        zh=zh,
        allowed_material_ids=allowed_material_ids,
        subject_id=subject_id,
        seed_base=seed,
        prog=prog,
    )
    if clean_mode == "pretest":
        questions = questions[:target_count]
    verifiable = len(questions) >= target_count and (
        clean_mode == "pretest" or any(q.get("is_unseen_transfer") for q in questions)
    )
    unverifiable_reason = ""
    if not verifiable:
        if not allow_unverifiable_practice:
            raise ValueError(
                "本章还没有足够的有效题目来进行闭卷测验。"
                if zh
                else "This chapter does not have enough valid checkpoint questions yet."
            )
        unverifiable_reason = "offline_non_stem"
        questions = _build_honest_unverifiable_practice_items(
            kps=kps,
            module_name=target_mod.name,
            existing_questions=questions,
            zh=zh,
        )[:target_count]

    return _persist_checkpoint_session(
        db_path,
        pid=pid,
        mid=mid,
        module_name=target_mod.name,
        questions=questions,
        verifiable=verifiable,
        unverifiable_reason=unverifiable_reason,
        mode=clean_mode,
    )


async def start_chapter_checkpoint_async(
    db_path: Path,
    *,
    path_id: str,
    module_id: str,
    mode: str = "boss",
    language: str = "zh",
    allow_llm: bool = True,
    allow_unverifiable_practice: bool = True,
    allowed_material_ids: set[str] | None = None,
    seed: int | None = None,
) -> dict[str, Any]:
    """Round 68 P0.2 + P1: Async Boss Checkpoint & Optional 3-Question Pre-Test Baseline builder."""
    from deeptutor.learning.storage import LearningStore

    clean_mode = "pretest" if mode == "pretest" else "boss"
    target_count = PRETEST_QUESTION_COUNT if clean_mode == "pretest" else BOSS_QUESTION_COUNT
    zh = (language or "zh").lower().startswith("zh")
    pid = (path_id or "").strip()
    mid = (module_id or "").strip()
    if not pid or not mid:
        raise ValueError("path_id and module_id are required")
    _assert_checkpoint_path_access(pid, allowed_material_ids=allowed_material_ids)

    lstore = LearningStore()
    prog = lstore.load(pid)
    if prog is None:
        raise LookupError(f"Mastery path not found: {pid}")

    target_mod = next((m for m in (prog.modules or []) if m.id == mid), None)
    if target_mod is None:
        raise LookupError(f"Module {mid} not found in path {pid}")

    kps = list(target_mod.knowledge_points or [])
    if not kps:
        raise ValueError(f"Module {mid} has no knowledge points")

    subject_id = str(getattr(prog, "atlas_subject_id", "") or "").strip()
    _, questions = _collect_module_candidate_items(
        db_path,
        pid=pid,
        target_mod=target_mod,
        kps=kps,
        zh=zh,
        allowed_material_ids=allowed_material_ids,
        subject_id=subject_id,
        seed_base=seed,
        prog=prog,
    )
    if clean_mode == "pretest":
        questions = questions[:target_count]

    needs_more = len(questions) < target_count or (
        clean_mode == "boss" and not any(q.get("is_unseen_transfer") for q in questions)
    )
    if allow_llm and needs_more:
        needed = max(1, target_count - len(questions))
        llm_items = await _generate_unseen_non_stem_items_llm(
            module_name=target_mod.name,
            module_objective=getattr(target_mod, "objective", "") or "",
            kps=kps,
            needed=needed,
            zh=zh,
            is_stem=is_stem_module(prog=prog, target_mod=target_mod, kps=kps, subject_id=subject_id),
            subject_id=subject_id,
        )
        seen_q = {q["question"] for q in questions}
        for item in llm_items:
            if len(questions) >= target_count:
                break
            if item["question"] not in seen_q:
                seen_q.add(item["question"])
                questions.append(item)

    verifiable = len(questions) >= target_count and (
        clean_mode == "pretest" or any(q.get("is_unseen_transfer") for q in questions)
    )
    unverifiable_reason = ""
    if not verifiable:
        if not allow_unverifiable_practice:
            raise ValueError(
                "本章还没有足够的有效题目来进行闭卷测验。"
                if zh
                else "This chapter does not have enough valid checkpoint questions yet."
            )
        unverifiable_reason = "offline_non_stem"
        questions = _build_honest_unverifiable_practice_items(
            kps=kps,
            module_name=target_mod.name,
            existing_questions=questions,
            zh=zh,
        )[:target_count]

    return _persist_checkpoint_session(
        db_path,
        pid=pid,
        mid=mid,
        module_name=target_mod.name,
        questions=questions,
        verifiable=verifiable,
        unverifiable_reason=unverifiable_reason,
        mode=clean_mode,
    )


async def submit_chapter_checkpoint(
    store: Any,
    checkpoint_id: str,
    *,
    answers: dict[str, str],
    confidences: dict[str, str] | None = None,
    elapsed_sec: int = 0,
    language: str = "zh",
) -> dict[str, Any]:
    """Grade a 5-minute Boss Checkpoint; >=80% awards badge, misses enter Phase-1 without locking next module."""
    zh = (language or "zh").lower().startswith("zh")
    cid = (checkpoint_id or "").strip()
    db_path = Path(store.db_path)

    with closing(sqlite3.connect(db_path, timeout=6)) as conn:
        conn.row_factory = sqlite3.Row
        ensure_chapter_checkpoint_tables(conn)
        row = conn.execute(
            "SELECT * FROM practice_chapter_checkpoints WHERE checkpoint_id = ?",
            (cid,),
        ).fetchone()
        if row is None:
            raise LookupError(f"Chapter checkpoint not found: {cid}")
        _assert_checkpoint_path_access(str(row["path_id"] or ""))
        if row["submitted_at"] is not None:
            return _checkpoint_receipt(conn, row, zh=zh)

    questions: list[dict[str, Any]] = json.loads(row["questions_json"] or "[]")
    if not questions:
        raise ValueError("Checkpoint contains no questions")

    now = time.time()
    wall_elapsed = max(0, int(round(now - float(row["started_at"] or now))))
    eff_elapsed = max(int(elapsed_sec or 0), min(wall_elapsed, BOSS_TIME_LIMIT_SEC + 120))
    limit_sec = int(row["time_limit_sec"] or BOSS_TIME_LIMIT_SEC)
    timed_out = eff_elapsed > (limit_sec + 15)

    graded_items: list[dict[str, Any]] = []
    miss_cards: list[dict[str, Any]] = []
    cbm_items: list[dict[str, Any]] = []
    hits = 0
    is_verifiable = bool(row["verifiable"])

    path_subject_id = ""
    try:
        from deeptutor.learning.storage import LearningStore

        prog = LearningStore().load(str(row["path_id"] or ""))
        if prog is not None:
            path_subject_id = str(getattr(prog, "atlas_subject_id", "") or "").strip()
    except Exception:  # noqa: BLE001
        path_subject_id = ""

    detailed_check_fn = getattr(_answers_mod, "check_answer_detailed", None)

    for q in questions:
        iid = str(q["item_id"])
        user_ans = str((answers or {}).get(iid) or "").strip()
        exp_ans = str(q["expected_answer"] or "").strip()
        opts = q.get("options") or {}
        stem = str(q["question"])
        explanation = str(q.get("explanation") or "")
        q_kc_id = str(q.get("kc_id") or "")
        q_sid = derive_subject_id(
            subject_id=str(q.get("subject_id") or path_subject_id),
            knowledge_point_id=q_kc_id,
            atlas_kc_id=str(q.get("atlas_kc_id") or ""),
            kc_id=q_kc_id,
            verifier_plugin=str(q.get("verifier_plugin") or ""),
        )
        q_vplugin = str(q.get("verifier_plugin") or "").strip() or (
            "chemistry" if is_chem_subject(q_sid) else ""
        )

        # Earlier offline attempts persisted an instruction in expected_answer.
        # Such prompts never had a reference answer that could be graded.
        open_practice = not is_verifiable and (
            not exp_ans or stem.startswith(("【离线自测练习 · 暂不可验证】", "[Offline Practice · Unverified]"))
        )
        if open_practice:
            ok, tier = None, "undetermined"
            exp_ans = ""
            explanation = (
                "这一题用于自查。请对照教材核对适用前提、要件及反例。" if zh
                else "Use the textbook to check the prerequisites, criteria, and counterexample in your answer."
            )
        elif opts:
            entry_payload = {
                "question_type": q.get("question_type") or "single_choice",
                "options": opts,
                "correct_answer": exp_ans,
                "knowledge_point_id": q_kc_id,
                "subject_id": q_sid,
                "question": stem,
            }
            if callable(detailed_check_fn):
                det_opt = detailed_check_fn(entry_payload, user_ans)
                ok = det_opt.correct if det_opt is not None else None
            else:
                ok = check_answer(entry_payload, user_ans)
            tier = "option_match" if ok is not None else "undetermined"
        else:
            verdict = await grade_recall(
                expected=exp_ans,
                answer=user_ans,
                question=stem,
                allow_llm=False,
                strict=True,
                language=language,
                subject_id=q_sid,
                verifier_plugin=q_vplugin,
            )
            if verdict.correct is None and user_ans:
                chk = await grade_key_point_checklist_async(
                    exp_ans,
                    user_ans,
                    question=stem,
                    explanation=explanation,
                    zh=zh,
                    allow_llm=is_verifiable,
                )
                ok = bool(chk["passed"])
                tier = "llm"
            else:
                ok = bool(verdict.correct)
                tier = verdict.tier

        if ok is True:
            hits += 1
        elif ok is False:
            from deeptutor.multi_user.learning_access import learning_path_material_ids

            row_pid = str(row["path_id"] or "")
            bound_mids = learning_path_material_ids(row_pid)
            resolved_mat_id = (
                sorted(bound_mids)[0]
                if bound_mids
                else (
                    ""
                    if row_pid.startswith("topic_")
                    else (row_pid[4:] if row_pid.startswith("mat_") else row_pid)
                )
            )
            miss_cards.append(
                {
                    "question_id": f"boss_miss_{cid}_{iid}",
                    "question": stem,
                    "question_type": str(q.get("question_type") or "fill_blank"),
                    "options": opts,
                    "correct_answer": exp_ans,
                    "explanation": explanation,
                    "user_answer": user_ans,
                    "is_correct": False,
                    "knowledge_point_id": str(q["kc_id"]),
                    "mastery_path_id": row_pid,
                    "material_id": resolved_mat_id,
                    "material_title": str(row["module_name"]),
                    "section_title": str(q["kc_name"]),
                    "source": "mastery_path",
                }
            )

        graded_items.append(
            {
                "item_id": iid,
                "kc_id": str(q["kc_id"]),
                "kc_name": str(q["kc_name"]),
                "is_unseen_transfer": bool(q.get("is_unseen_transfer")),
                "user_answer": user_ans,
                "expected_answer": exp_ans,
                "correct": ok,
                "grading_tier": tier,
                "explanation": explanation,
            }
        )
        raw_conf = str((confidences or {}).get(iid) or "").strip().lower()
        if ok in (True, False) and raw_conf in {"certain", "unsure", "guess"} and str(q.get("kc_id") or "").strip():
            cbm_items.append(
                {
                    "item_id": iid,
                    "kc_id": str(q["kc_id"]),
                    "subject_id": q_sid,
                    "is_correct": bool(ok),
                    "grading_tier": tier,
                    "is_unseen_transfer": bool(q.get("is_unseen_transfer")),
                    "is_choice": bool(opts),
                    "confidence": raw_conf,
                }
            )

    total = sum(item["correct"] is not None for item in graded_items)
    score_pct = round((hits / max(1, total)) * 100.0, 1)
    is_verifiable = is_verifiable and total == len(questions)
    row_mode = str(row["mode"] or "boss") if "mode" in row.keys() else "boss"
    # Round 68 P0.2 (Q3) + P1 (Q8): Unverifiable offline non-STEM & pretests NEVER award gold mastery badges!
    passed = (row_mode != "pretest") and is_verifiable and (not timed_out) and (score_pct >= BOSS_PASS_PCT)
    if row_mode == "pretest":
        # Optional pre-test only captures baseline without cluttering Phase-1 mistake queue upfront
        miss_cards = []

    return await store._run(
        _save_checkpoint_result, store, cid, graded_items, miss_cards, now, eff_elapsed, hits, passed, is_verifiable, zh, cbm_items,
    )


def _save_checkpoint_result(store, cid, graded_items, miss_cards, now, eff_elapsed, hits, passed, is_verifiable, zh, cbm_items=None):
    from .storage import initialize_practice

    with store._connect() as conn:
        ensure_chapter_checkpoint_tables(conn)
        initialize_practice(conn)
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT * FROM practice_chapter_checkpoints WHERE checkpoint_id = ?", (cid,),
        ).fetchone()
        if row is None:
            raise LookupError(f"Chapter checkpoint not found: {cid}")
        _assert_checkpoint_path_access(str(row["path_id"] or ""))
        if row["submitted_at"] is not None:
            return _checkpoint_receipt(conn, row, zh=zh)

        queued_ids: list[int] = []
        suppressed_reasons: list[str] = []
        allowed_miss_cards: list[dict[str, Any]] = []
        for mc in miss_cards:
            guard = enforce_paper_fsrs_guard(
                str(mc.get("material_id") or ""),
                source="chapter_checkpoint",
            )
            if guard.allowed:
                allowed_miss_cards.append(mc)
            elif guard.suppressed_reason and guard.suppressed_reason not in suppressed_reasons:
                suppressed_reasons.append(guard.suppressed_reason)
        suppressed_reason_str = ";".join(suppressed_reasons)

        if allowed_miss_cards:
            key = f"{row['path_id']}:{row['module_id']}"
            sess_key = f"imported_boss_{hashlib.sha1(key.encode('utf-8'), usedforsecurity=False).hexdigest()[:10]}"
            title = f"{row['module_name']} · 章节闭卷补漏"[:100]
            conn.execute(
                "INSERT OR IGNORE INTO sessions(id, title, created_at, updated_at) VALUES (?, ?, ?, ?)",
                (sess_key, title, now, now),
            )
            store._upsert_notebook_entries_in_conn(conn, sess_key, allowed_miss_cards)
            for mc in allowed_miss_cards:
                erow = conn.execute(
                    "SELECT id FROM notebook_entries WHERE session_id = ? AND question_id = ? ORDER BY id DESC LIMIT 1",
                    (sess_key, mc["question_id"]),
                ).fetchone()
                if erow is None:
                    raise RuntimeError("Could not save a checkpoint review card")
                eid = int(erow[0])
                queued_ids.append(eid)
                conn.execute(
                    """INSERT INTO practice_review_state(
                        entry_id, is_mistake, first_wrong_at, due_at, interval_days, ease,
                        streak, lapses, review_count, last_review_at, version
                    ) VALUES (?, 1, ?, ?, 0.0, 2.5, 0, 1, 1, ?, 1)
                    ON CONFLICT(entry_id) DO UPDATE SET
                        is_mistake = 1,
                        due_at = excluded.due_at,
                        interval_days = 0.0,
                        lapses = practice_review_state.lapses + 1,
                        version = practice_review_state.version + 1""",
                    (eid, now, now, now),
                )

        total = sum(item["correct"] is not None for item in graded_items)
        score_pct = round(hits / max(1, total) * 100.0, 1)
        conn.execute(
            """UPDATE practice_chapter_checkpoints
               SET results_json = ?, submitted_at = ?, elapsed_sec = ?,
                   score_earned = ?, score_total = ?, score_pct = ?,
                   passed = ?, verifiable = ?, queued_entry_ids_json = ?,
                   fsrs_suppressed_reason = ?
               WHERE checkpoint_id = ?""",
            (
                json.dumps(graded_items, ensure_ascii=False),
                now,
                eff_elapsed,
                hits,
                total,
                score_pct,
                int(passed),
                int(is_verifiable),
                json.dumps(queued_ids),
                suppressed_reason_str,
                cid,
            ),
        )
        if cbm_items:
            try:
                from deeptutor.services.cognition.identity import (
                    follow_kc,
                    resolve_or_mint_kc,
                    scope_keys,
                )
                from deeptutor.services.cognition.schema import ensure_cognition_schema
                from deeptutor.services.cognition.store import append_cognitive_evidence

                eff_user, eff_workspace = scope_keys(None, None)
                ensure_cognition_schema(conn)
                row_path_id = str(row["path_id"] or "")
                for item in cbm_items:
                    raw_kid = str(item["kc_id"]).strip()
                    if not raw_kid:
                        continue
                    resolved_kc = follow_kc(conn, eff_user, eff_workspace, raw_kid) or follow_kc(
                        conn, eff_user, eff_workspace, raw_kid.casefold()
                    )
                    if not resolved_kc:
                        resolved_kc = resolve_or_mint_kc(
                            conn,
                            workspace_id=eff_workspace,
                            user_id=eff_user,
                            label=raw_kid,
                            domain_tag=(
                                f"stem_atlas:{item['subject_id']}"
                                if item.get("subject_id")
                                else "chapter_checkpoint"
                            ),
                            path_id=row_path_id,
                            objective_id=raw_kid,
                        )
                    raw_eid = f"boss:{cid}:{item['item_id']}"
                    if len(raw_eid) > 128:
                        digest = hashlib.sha256(raw_eid.encode("utf-8")).hexdigest()[:16]
                        raw_eid = f"boss:{cid}:{digest}"
                    g_tier = "llm_unconfirmed" if item.get("grading_tier") == "llm" else "deterministic"
                    append_cognitive_evidence(
                        conn,
                        user_id=eff_user,
                        workspace_id=eff_workspace,
                        event={
                            "event_id": raw_eid,
                            "kc_id": resolved_kc,
                            "source_brain": "mastery_path",
                            "source_ref_id": cid,
                            "path_id": row_path_id,
                            "objective_id": raw_kid,
                            "event_kind": (
                                "transfer_challenge"
                                if item.get("is_unseen_transfer")
                                else "quiz_attempt"
                            ),
                            "is_correct": 1 if item["is_correct"] else 0,
                            "score": 1.0 if item["is_correct"] else 0.0,
                            "grading_tier": g_tier,
                            "hint_level": 0,
                            "answer_revealed": 0,
                            "is_generative": 0 if item.get("is_choice") else 1,
                            "is_closed_book": 1,
                            "is_transfer": 1 if item.get("is_unseen_transfer") else 0,
                            "confidence": item["confidence"],
                            "evidence_weight": 1.0,
                            "observed_at": now,
                        },
                    )
            except Exception:
                pass
        saved = conn.execute(
            "SELECT * FROM practice_chapter_checkpoints WHERE checkpoint_id = ?", (cid,),
        ).fetchone()
        return _checkpoint_receipt(conn, saved, zh=zh)


def _checkpoint_receipt(conn: sqlite3.Connection, row: sqlite3.Row, *, zh: bool) -> dict[str, Any]:
    row_mode = str(row["mode"] or "boss") if "mode" in row.keys() else "boss"
    verifiable = bool(row["verifiable"]) if "verifiable" in row.keys() else True
    unverifiable_reason = str(row["unverifiable_reason"] or "") if "unverifiable_reason" in row.keys() else ""
    passed = (row_mode != "pretest") and bool(row["passed"]) and verifiable
    eff_elapsed = int(row["elapsed_sec"])
    timed_out = eff_elapsed > (int(row["time_limit_sec"] or BOSS_TIME_LIMIT_SEC) + 15)
    hits = int(row["score_earned"])
    total = int(row["score_total"])
    score_pct = float(row["score_pct"])
    graded_items = json.loads(row["results_json"])
    queued_ids = json.loads(row["queued_entry_ids_json"])

    if row_mode == "pretest" and (timed_out or not verifiable):
        summary_msg = (
            "本次学前练习未计入基线。请在时限内完成可核对的测验。" if zh
            else "This practice attempt did not establish a baseline. Complete a gradable pre-test within the time limit."
        )
    elif row_mode == "pretest":
        summary_msg = (
            f"学前基线已记录：{hits}/{total}（{score_pct:.0f}%）。学完本章并通过「5 分钟闭卷通关测」后，将自动展示「学前 → 学后」真实提升幅度！"
            if zh
            else f"Pre-test baseline recorded: {hits}/{total} ({score_pct:.0f}%). Complete the post-module Boss Checkpoint to view your verified learning gain!"
        )
    elif not verifiable:
        summary_msg = (
            f"本次练习已保存。开放题请对照教材自查，{len(queued_ids)} 道可核对的错题已加入今日复习。"
            if zh
            else f"Practice saved. Use your textbook to check open responses. {len(queued_ids)} graded mistakes were added to today's review."
        )
    elif passed:
        summary_msg = (
            f"恭喜通关！5 分钟零提示闭卷得分 {hits}/{total}（{score_pct:.0f}%），已点亮「闭卷真掌握」金章！"
            if zh
            else f"Passed! Scored {hits}/{total} ({score_pct:.0f}%) closed-book; Chapter Verified Mastery badge unlocked!"
        )
    else:
        summary_msg = (
            f"本次闭卷得分 {hits}/{total}（{score_pct:.0f}%）"
            + ("（已超时）" if timed_out else "")
            + f"：未锁死下一章，已将 {len(queued_ids)} 道薄弱题直排今日复习阶段 1。"
            if zh
            else f"Scored {hits}/{total} ({score_pct:.0f}%): next module stays unlocked, and {len(queued_ids)} missed item(s) were queued into Today's Phase-1 review."
        )

    stats = _read_module_checkpoint_badges(conn, row["path_id"], row["module_id"])[row["module_id"]]
    return {
        "checkpoint_id": str(row["checkpoint_id"]),
        "path_id": str(row["path_id"]),
        "module_id": str(row["module_id"]),
        "module_name": str(row["module_name"]),
        "mode": row_mode,
        "verifiable": verifiable,
        "unverifiable_reason": unverifiable_reason,
        "fsrs_suppressed_reason": (
            str(row["fsrs_suppressed_reason"] or "") if "fsrs_suppressed_reason" in row.keys() else ""
        ),
        "passed": passed,
        "verified_chapter_mastery": passed,
        "next_module_locked": False,
        "timed_out": timed_out,
        "elapsed_sec": eff_elapsed,
        "score_earned": hits,
        "score_total": total,
        "score_pct": score_pct,
        "pretest_score_pct": stats["pretest_score_pct"],
        "best_score_pct": stats["best_score_pct"],
        "gain_delta_pct": stats["gain_delta_pct"],
        "queued_phase1_count": len(queued_ids),
        "queued_entry_ids": queued_ids,
        "results": graded_items,
        "feedback_summary": summary_msg,
    }


def compute_top_roi_weaknesses(
    db_path: Path,
    *,
    limit: int = 3,
    now: float | None = None,
    allowed_material_ids: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Compute Top-K highest-ROI KCs in plain student language (`(1 - R) * (1 + lapses + due)`)."""
    moment = float(now if now is not None else time.time())
    if not db_path.exists():
        return []

    kc_states = compute_kc_mastery_states(
        db_path,
        now=moment,
        allowed_material_ids=allowed_material_ids,
    )
    if not kc_states:
        return []

    from deeptutor.multi_user.learning_access import notebook_entry_acl_sql


    lapses_by_kc: dict[str, int] = {}
    try:
        from deeptutor.services.storage.sqlite_conn import connect_sqlite

        with closing(connect_sqlite(db_path, timeout=6.0)) as conn:
            has_rs = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='practice_review_state'"
            ).fetchone()
            from deeptutor.multi_user.learning_access import assigned_reading_material_ids

            allowed = (
                allowed_material_ids
                if allowed_material_ids is not None
                else assigned_reading_material_ids()
            )
            acl_sql, acl_params = notebook_entry_acl_sql(allowed, alias="n")
            if has_rs:
                for r in conn.execute(
                    # Only the notebook grant predicate varies. Material and entry IDs are bound parameters.
                    f"""SELECT n.knowledge_point_id, COALESCE(SUM(r.lapses), 0), COALESCE(SUM(r.is_mistake), 0)
                       FROM notebook_entries n
                       JOIN practice_review_state r ON r.entry_id = n.id
                       LEFT JOIN sessions s ON s.id=n.session_id
                       WHERE (n.session_id IS NULL OR s.deleted_at IS NULL) AND COALESCE(r.suspended,0)=0
                         {acl_sql}
                         AND TRIM(COALESCE(n.knowledge_point_id, '')) != ''
                       GROUP BY n.knowledge_point_id""",  # nosec B608
                    acl_params,
                ).fetchall():
                    lapses_by_kc[str(r[0])] = int(r[1] or 0)
    except Exception as exc:  # noqa: BLE001
        logger.debug("chapter_checkpoint:L1029 fallback skipped: %s", exc)

    ranked: list[dict[str, Any]] = []
    for kc_id, st in kc_states.items():
        p_m = float(st.get("p_mastery") or 0.0)
        avg_r = float(st.get("avg_retrievability") if st.get("avg_retrievability") is not None else p_m)
        due_n = int(st.get("due_count") or 0)
        lapses = lapses_by_kc.get(kc_id, 0)
        pending = bool(st.get("pending_confirmation"))
        decaying = bool(st.get("decaying"))

        # Skip KCs that are already solidly mastered & fresh with zero due cards
        if p_m >= 0.85 and avg_r >= 0.85 and due_n == 0 and not pending and not decaying:
            continue

        forget_gap = max(0.08, 1.0 - min(0.98, avg_r))
        mastery_gap = max(0.15, 1.0 - p_m * 0.7)
        roi = round(forget_gap * (1.0 + lapses + 0.6 * due_n) * mastery_gap * 10.0, 2)
        label = str(st.get("label") or kc_id).strip()
        if not label:
            continue

        ranked.append(
            {
                "kc_id": kc_id,
                "kc_label": label,
                "mastery_pct": round(p_m * 100),
                "retrievability_pct": round(avg_r * 100),
                "due_cards": due_n,
                "lapses": lapses,
                "roi_score": roi,
                "status": str(st.get("status") or "weak"),
                "action_href": "/learning/practice?autostart=daily&limit=5",
            }
        )

    ranked.sort(key=lambda item: (item["roi_score"], item["due_cards"], -item["mastery_pct"]), reverse=True)
    return ranked[: max(1, limit)]
