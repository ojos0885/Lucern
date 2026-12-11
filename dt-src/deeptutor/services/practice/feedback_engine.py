"""Objective, anti-gamification study feedback & FSRS-6 review telemetry (zero XP/combo/shield rewards)."""

from __future__ import annotations

import json
import re
import sqlite3
import time
from typing import Any
from uuid import uuid4

_CAUSAL_PATTERNS_ZH: tuple[tuple[str, str, str], ...] = (
    ("causal_chain", "因果链路清晰", r"(因为|由于).{2,40}(所以|因此|故|导致)"),
    ("condition_guard", "前提边界明确", r"(前提|条件|当且仅当|若|假设|满足|区间内|边界)"),
    ("contrast_check", "反例对比辨析", r"(但是|然而|区别在于|而不是|反例|注意不能)"),
)
_CAUSAL_PATTERNS_EN: tuple[tuple[str, str, str], ...] = (
    ("causal_chain", "Clear causal chain", r"\b(because|since|therefore|thus|implies|leads to)\b"),
    ("condition_guard", "Boundary checked", r"\b(if and only if|provided that|assuming|condition|domain|boundary)\b"),
    ("contrast_check", "Contrast verified", r"\b(whereas|however|instead of|counterexample|unlike)\b"),
)


def extract_causal_insight(text: str, *, language: str = "zh") -> dict[str, str] | None:
    """Detect whether a learner's explanation articulates causal or boundary reasoning."""
    clean = " ".join(str(text or "").split()).strip()
    if len(clean) < 10:
        return None
    zh = not str(language or "zh").lower().startswith("en")
    patterns = _CAUSAL_PATTERNS_ZH if zh else _CAUSAL_PATTERNS_EN
    for kind, label, pat in patterns:
        if re.search(pat, clean, re.I):
            return {"kind": kind, "label": label}
    return None


def build_partner_reaction(
    _partner_id: str | None,
    tone: str,
    *,
    streak: int = 0,
    shield_consumed: bool = False,
    language: str = "zh",
) -> dict[str, Any]:
    """Partner-free, anti-gamification neutral academic feedback payload (no streak/shield/XP copy)."""
    del streak, shield_consumed  # Intentionally unused: RL3 prohibits streak/shield gamification.
    zh = not str(language or "zh").lower().startswith("en")
    messages_zh = {
        "miss": "已记录到薄弱点，稍后通过 FSRS 间隔复习再攻克。",
        "bounty": "旧错题成功攻克，记忆稳定性已提升。",
        "insight": "抓住了关键前提与因果链路，已更新记忆稳定度。",
        "hint": "借助提示完成，已按规范计入独立闭卷巩固队列。",
        "hit": "回答准确，已更新下次复习间隔。",
    }
    messages_en = {
        "miss": "Logged for FSRS spaced review.",
        "bounty": "Past mistake mastered — stability increased.",
        "insight": "Clear premise and causal reasoning — stability updated.",
        "hint": "Completed with hint — scheduled for independent recall.",
        "hit": "Correct — next review interval updated.",
    }
    msg = (messages_zh if zh else messages_en).get(tone, messages_zh["hit"] if zh else messages_en["hit"])
    return {
        "partnerId": "lucern-tutor",
        "tone": tone,
        "message": msg,
        "streak": 0,
    }


def initialize_feedback_tables(conn: sqlite3.Connection) -> None:
    existing_indexes = {
        row[0]
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='index' AND name IN ('idx_feedback_replay', 'idx_feedback_entry')"
        ).fetchall()
    }
    if {"idx_feedback_replay", "idx_feedback_entry"}.issubset(existing_indexes):
        return
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS practice_feedback_events (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL,
            workspace_id TEXT NOT NULL DEFAULT '',
            entry_id INTEGER NOT NULL,
            request_id TEXT NOT NULL,
            rating TEXT NOT NULL,
            correct INTEGER,
            was_mistake INTEGER NOT NULL DEFAULT 0,
            hint_level_used INTEGER NOT NULL DEFAULT 0,
            answer_revealed INTEGER NOT NULL DEFAULT 0,
            tone TEXT NOT NULL,
            momentum_delta INTEGER NOT NULL DEFAULT 0,
            voided_at REAL,
            created_at REAL NOT NULL,
            meta_json TEXT NOT NULL DEFAULT '{}'
        )
        """
    )
    conn.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_feedback_idempotent "
        "ON practice_feedback_events(owner_id, workspace_id, request_id)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_feedback_replay "
        "ON practice_feedback_events(owner_id, workspace_id, voided_at, created_at, id)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_feedback_entry "
        "ON practice_feedback_events(entry_id)"
    )


# Codex v19 #14 (RL3 HARD RED-ZONE): All XP tiers, streak combos, streak shields, and partner
# bond scores are permanently disabled on the main learning path. Only objective review counts,
# accuracy, lapse counts, and resolved mistake counts are computed and returned.
LEVEL_TIERS: tuple[dict[str, Any], ...] = ()
PARTNER_BOND_TIERS: tuple[dict[str, Any], ...] = ()


def build_progression_summary(
    momentum_total: int = 0,
    *,
    combo_count: int = 0,
    redeemed_bounties: int = 0,
    partner_interactions: int = 0,
) -> dict[str, Any]:
    """Deprecated gamification hook kept as a zero-XP factual stub for schema compatibility."""
    del momentum_total, combo_count, partner_interactions
    return {
        "level": 1,
        "title": "客观学习记录",
        "titleEn": "Objective Study Log",
        "badge": "neutral",
        "currentXp": 0,
        "levelMinXp": 0,
        "nextLevelXp": 0,
        "progressRatio": 0.0,
        "xpToNext": 0,
        "isMaxLevel": True,
        "bondLevel": 0,
        "bondTitle": "",
        "bondTitleEn": "",
        "bondInteractions": 0,
        "comboCount": 0,
        "redeemedBounties": max(0, int(redeemed_bounties)),
        "tiers": [],
        "nextReward": None,
    }


def _replay_rows(rows: list[sqlite3.Row | dict[str, Any]]) -> dict[str, Any]:
    """Deterministically replay non-voided review events for objective factual metrics only.

    RL3 compliance: NEVER awards XP, streak combos, or streak shields on any review sequence.
    """
    review_count = 0
    correct_count = 0
    lapse_count = 0
    resolved_mistakes = 0

    for row in rows:
        if row["voided_at"] is not None:
            continue
        rating = str(row["rating"])
        if rating in {"partner_pact", "partner_trial", "warmup_complete", "milestone_bonus", "reading_section"}:
            continue
        correct_raw = row["correct"]
        correct = None if correct_raw is None else bool(correct_raw)
        was_mistake = bool(row["was_mistake"])

        review_count += 1
        if rating == "again" or correct is False:
            lapse_count += 1
        elif rating == "hard":
            if correct is True:
                correct_count += 1
        else:
            correct_count += 1
            if was_mistake:
                resolved_mistakes += 1

    accuracy_rate = round(correct_count / review_count, 4) if review_count > 0 else 0.0
    return {
        "review_count": review_count,
        "correct_count": correct_count,
        "lapse_count": lapse_count,
        "accuracy_rate": accuracy_rate,
        "combo_count": 0,
        "shield_available": False,
        "shield_consumed": False,
        "momentum_total": 0,
        "redeemed_bounties": resolved_mistakes,
        "partner_interactions": 0,
    }


def _legacy_feedback_owner(owner_id: str) -> str:
    if owner_id != "local":
        return owner_id
    from deeptutor.multi_user.context import current_account_id
    from deeptutor.multi_user.models import LOCAL_ADMIN_ID
    from deeptutor.services.auth import AUTH_ENABLED

    if AUTH_ENABLED or current_account_id() != "local":
        return owner_id
    return LOCAL_ADMIN_ID


def _adopt_single_user_feedback(conn: sqlite3.Connection, owner_id: str, workspace_id: str) -> None:
    legacy = _legacy_feedback_owner(owner_id)
    if legacy == owner_id:
        return
    # Feedback accounts changed on the desktop when review and notebook scope converged.
    # A canonical event with the same request ID remains authoritative on replay.
    conn.execute(
        "UPDATE OR IGNORE practice_feedback_events SET owner_id=? WHERE owner_id=? AND workspace_id=?",
        (owner_id, legacy, workspace_id),
    )


def get_momentum_state(
    conn: sqlite3.Connection,
    *,
    owner_id: str = "local",
    workspace_id: str = "",
) -> dict[str, Any]:
    """Return objective FSRS-6 study telemetry with zero XP, zero combo streaks, and zero shields."""
    owner = owner_id or "local"
    rows = conn.execute(
        """SELECT e.* FROM practice_feedback_events e
           WHERE e.owner_id IN (?,?) AND e.workspace_id=? AND e.voided_at IS NULL
           AND (e.owner_id=? OR NOT EXISTS (
             SELECT 1 FROM practice_feedback_events canonical WHERE canonical.owner_id=?
             AND canonical.workspace_id=e.workspace_id AND canonical.request_id=e.request_id))
           ORDER BY e.rowid ASC""",
        (owner, _legacy_feedback_owner(owner), workspace_id or "", owner, owner),
    ).fetchall()
    state = _replay_rows(rows)
    return {
        "reviewCount": state["review_count"],
        "correctCount": state["correct_count"],
        "lapseCount": state["lapse_count"],
        "accuracyRate": state["accuracy_rate"],
        "resolvedMistakes": state["redeemed_bounties"],
        "gamificationDisabled": True,
        # Zeroed compatibility fields (strictly immutable 0 / False — RL3 zero XP & zero shields)
        "comboCount": 0,
        "shieldAvailable": False,
        "momentumTotal": 0,
        "redeemedBounties": state["redeemed_bounties"],
    }


def record_attempt_feedback(
    conn: sqlite3.Connection,
    *,
    owner_id: str = "local",
    workspace_id: str = "",
    entry_id: int,
    request_id: str,
    rating: str,
    correct: bool | None,
    was_mistake: bool,
    hint_level_used: int = 0,
    answer_revealed: bool = False,
    answer: str = "",
    partner_id: str = "linyu",
    language: str = "zh",
    now: float | None = None,
) -> dict[str, Any]:
    """Record a single idempotent objective review telemetry event (ZERO XP / ZERO shields)."""
    oid = owner_id or "local"
    wid = workspace_id or ""
    _adopt_single_user_feedback(conn, oid, wid)
    now = time.time() if now is None else now

    existing = conn.execute(
        """SELECT * FROM practice_feedback_events
           WHERE owner_id=? AND workspace_id=? AND request_id=?""",
        (oid, wid, request_id),
    ).fetchone()
    if existing:
        rows = conn.execute(
            """SELECT * FROM practice_feedback_events
               WHERE owner_id=? AND workspace_id=? AND voided_at IS NULL
               ORDER BY rowid ASC""",
            (oid, wid),
        ).fetchall()
        state = _replay_rows(rows)
        meta = json.loads(existing["meta_json"] or "{}")
        return {
            "eventId": existing["id"],
            "tone": existing["tone"],
            "momentumDelta": 0,
            "comboCount": 0,
            "shieldAvailable": False,
            "shieldConsumed": False,
            "bountyRedeemed": bool(meta.get("bountyRedeemed")),
            "reviewCount": state["review_count"],
            "correctCount": state["correct_count"],
            "lapseCount": state["lapse_count"],
            "accuracyRate": state["accuracy_rate"],
            "insight": meta.get("insight"),
            "partnerReaction": meta.get("partnerReaction"),
        }

    prior_rows = conn.execute(
        """SELECT * FROM practice_feedback_events
           WHERE owner_id=? AND workspace_id=? AND voided_at IS NULL
           ORDER BY rowid ASC""",
        (oid, wid),
    ).fetchall()

    is_miss = rating == "again" or correct is False
    bounty_redeemed = bool(not is_miss and was_mistake and rating in {"good", "easy"})
    insight: dict[str, str] | None = None

    if is_miss:
        tone = "miss"
    elif bounty_redeemed:
        tone = "bounty"
    elif hint_level_used == 0 and not answer_revealed:
        causal = extract_causal_insight(answer, language=language)
        if causal is not None:
            tone = "insight"
            insight = causal
        else:
            tone = "hit"
    elif hint_level_used > 0 or answer_revealed:
        tone = "hint"
    else:
        tone = "hit"

    # RL3 HARD INVARIANT: delta is ALWAYS 0 (zero XP awarded on review).
    delta = 0
    new_row = {
        "voided_at": None,
        "rating": rating,
        "correct": None if correct is None else int(correct),
        "was_mistake": int(was_mistake),
        "momentum_delta": 0,
    }
    after_state = _replay_rows([*prior_rows, new_row])
    reaction = build_partner_reaction(
        partner_id,
        tone,
        streak=0,
        shield_consumed=False,
        language=language,
    )
    event_id = "fb_" + uuid4().hex[:16]
    meta = {
        "shieldConsumed": False,
        "bountyRedeemed": bounty_redeemed,
        "insight": insight,
        "partnerReaction": reaction,
    }

    conn.execute(
        """INSERT INTO practice_feedback_events
           (id, owner_id, workspace_id, entry_id, request_id, rating, correct, was_mistake,
            hint_level_used, answer_revealed, tone, momentum_delta, voided_at, created_at, meta_json)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, NULL, ?, ?)""",
        (
            event_id,
            oid,
            wid,
            entry_id,
            request_id,
            rating,
            None if correct is None else int(correct),
            int(was_mistake),
            int(hint_level_used),
            int(answer_revealed),
            tone,
            now,
            json.dumps(meta, ensure_ascii=False),
        ),
    )

    return {
        "eventId": event_id,
        "tone": tone,
        "momentumDelta": delta,
        "comboCount": 0,
        "shieldAvailable": False,
        "shieldConsumed": False,
        "bountyRedeemed": bounty_redeemed,
        "reviewCount": after_state["review_count"],
        "correctCount": after_state["correct_count"],
        "lapseCount": after_state["lapse_count"],
        "accuracyRate": after_state["accuracy_rate"],
        "insight": insight,
        "partnerReaction": reaction,
    }


def void_attempt_feedback(
    conn: sqlite3.Connection,
    *,
    owner_id: str = "local",
    workspace_id: str = "",
    request_id: str,
    now: float | None = None,
) -> dict[str, Any]:
    """Void a reverted attempt inside the undo transaction and recompute objective counts."""
    oid = owner_id or "local"
    wid = workspace_id or ""
    _adopt_single_user_feedback(conn, oid, wid)
    now = time.time() if now is None else now
    conn.execute(
        """UPDATE practice_feedback_events SET voided_at=?
           WHERE owner_id=? AND workspace_id=? AND request_id=? AND voided_at IS NULL""",
        (now, oid, wid, request_id),
    )
    return get_momentum_state(conn, owner_id=oid, workspace_id=wid)


def record_learning_xp_event(
    conn: sqlite3.Connection,
    *,
    owner_id: str = "local",
    workspace_id: str = "",
    request_id: str,
    kind: str,
    correct: bool | None = None,
    xp_override: int | None = None,
    label: str = "",
    partner_id: str = "",
    now: float | None = None,
) -> dict[str, Any]:
    """No-op zero-XP compatibility stub (RL3: gamified XP awards permanently removed)."""
    del request_id, kind, correct, xp_override, label, partner_id, now
    oid = owner_id or "local"
    wid = workspace_id or ""
    momentum = get_momentum_state(conn, owner_id=oid, workspace_id=wid)
    return {
        "eventId": f"log-{uuid4().hex[:12]}",
        "xpDelta": 0,
        "leveledUp": False,
        "previousLevel": 1,
        "newLevel": 1,
        "newlyUnlockedReward": None,
        "momentum": momentum,
    }


def build_step_audit(entry: dict[str, Any]) -> dict[str, Any]:
    """Build a deterministic P0 '请审这一步 / 红绿章审案官' verification card from a question."""
    from deeptutor.utils.latex.text_safe import (
        collapse_display_math,
        split_sentences_math_safe,
        sub_outside_math,
        truncate_math_safe,
    )

    explanation = collapse_display_math(str(entry.get("explanation") or "").strip())
    question = collapse_display_math(str(entry.get("question") or "").strip())
    raw_lines = [
        sub_outside_math(r"^[\s\-*>\t]+|[\s\-*>\t]+$", "", line).strip()
        for line in split_sentences_math_safe(explanation, min_len=8, split_pattern=r"[\n。！？!?]+")
        if len(line.strip()) >= 8
    ]
    if not raw_lines:
        raw_lines = [
            "确认题干中所有已知量与约束范围是否全部代入",
            "检验最终结论在极端情况或边界取值下是否仍成立",
        ]
    steps = raw_lines[:3]
    pivot = steps[-1]
    correct_answer = str(entry.get("correct_answer") or "").strip()
    rationale_body = (
        truncate_math_safe(explanation, 180)
        if explanation
        else correct_answer
    ) or "该步紧扣题干条件并可直接推出结论。"
    return {
        "entry_id": int(entry.get("id") or 0),
        "title": "红绿章审案官 · 请你审这一步",
        "prompt": truncate_math_safe(question, 140),
        "steps": steps,
        "claim": f"关键落脚点：{pivot}",
        "expected_verdict": "green",
        "rationale": f"核对依据：{rationale_body}",
    }


def build_triad_lock(entry: dict[str, Any]) -> dict[str, Any]:
    """Build Stage 2 P1 '三联锁定' anti-guessing concept discrimination challenge."""
    explanation = str(entry.get("explanation") or "").strip()
    correct_answer = str(entry.get("correct_answer") or "").strip() or "结论成立"
    topic = str(entry.get("section_title") or entry.get("material_title") or "核心概念").strip()
    options = entry.get("options")
    if isinstance(options, str):
        try:
            options = json.loads(options)
        except json.JSONDecodeError:
            options = {}
    if not isinstance(options, dict):
        options = {}

    distractor = ""
    for k, v in options.items():
        if str(k).strip().upper() != correct_answer.strip().upper():
            distractor = str(v).strip()
            break

    from deeptutor.utils.latex.text_safe import collapse_display_math, truncate_math_safe

    explanation = collapse_display_math(explanation)
    distractor_snip = truncate_math_safe(collapse_display_math(distractor), 48) if distractor else ""
    items = [
        {
            "id": "pos",
            "tag": "正例命中",
            "statement": f"按题目给定条件直接推演，「{topic}」对应的核心判定与答案 {correct_answer} 一致。",
            "expected": True,
        },
        {
            "id": "counter",
            "tag": "反例排雷",
            "statement": (
                f"即使题干假设不成立，也能套用干扰结论「{distractor_snip}」。"
                if distractor_snip
                else f"只要记住最终结论字母/数字，无需检查「{topic}」的适用前提。"
            ),
            "expected": False,
        },
        {
            "id": "boundary",
            "tag": "边界条件",
            "statement": (
                truncate_math_safe(explanation, 96)
                if explanation
                else f"检验「{topic}」边界取值与定义域是防止失分的关键。"
            ),
            "expected": True,
        },
    ]
    return {
        "entry_id": int(entry.get("id") or 0),
        "title": f"三联锁定 · {topic}",
        "items": items,
    }


def evaluate_feynman_defuse(
    entry: dict[str, Any],
    explanation: str,
    *,
    language: str = "zh",
) -> dict[str, Any]:
    """Evaluate a learner's plain-language Feynman self-explanation for causal clarity."""
    clean = " ".join(str(explanation or "").split()).strip()
    zh = not str(language or "en").lower().startswith("en")
    insight = extract_causal_insight(clean, language=language)
    has_premise = any(
        tok in clean.lower()
        for tok in ("因为", "由于", "前提", "条件", "假设", "范围", "定义", "because", "if", "when", "since", "assume", "condition")
    )
    has_substance = len(clean) >= 18
    defused = bool(has_substance and (insight is not None or has_premise))

    if defused:
        feedback = (
            "讲透了：你把「前提条件」和「因果转折」用自己的话交代清楚了，费曼自检通过。"
            if zh
            else "Clear and rigorous: you stated both the premise and the causal chain in your own words."
        )
    else:
        feedback = (
            "还差一步：请用至少一句话点明「前提条件为什么成立 / 不成立」以及因果联系（例如用上“因为…所以…”）。"
            if zh
            else "Almost there: include why the premise holds or fails and the causal link (e.g., using 'because' or 'if ... then ...')."
        )
    return {
        "entry_id": int(entry.get("id") or 0),
        "defused": defused,
        "feedback": feedback,
        "insight": insight,
        "partnerReaction": None,
    }
