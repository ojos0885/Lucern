from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import time
from typing import Any
import uuid

from deeptutor.learning.pending import derive_subject_id, is_chem_subject
from deeptutor.services.practice.grading import GradeResult, grade_deterministic
from deeptutor.services.practice.scheduler import DAY, validate_review_time
from deeptutor.services.practice.step_verifier import (
    classify_step_k_misconception,
    verify_derivation_steps,
)

CLOSED_BOOK_STABILITY_CAP_DAYS = 1.0


CLOSED_BOOK_MASTERY_CAP = 0.65


def _run_verify_derivation_steps_sync(
    steps_text: str,
    *,
    expected_answer: str = "",
    question: str = "",
    language: str = "zh",
    subject_id: str = "",
    verifier_plugin: str = "",
) -> dict[str, Any]:
    """Safely run async `verify_derivation_steps(..., allow_llm=False)` from sync/worker threads."""
    coro = verify_derivation_steps(
        steps_text,
        expected_answer=expected_answer,
        question=question,
        language=language,
        allow_llm=False,
        subject_id=subject_id,
        verifier_plugin=verifier_plugin,
    )
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coro).result(timeout=15)


def ensure_closed_book_tables(conn: sqlite3.Connection) -> None:
    """Create idempotent tables for SYN-34 (closed-book gate), SYN-11 (bi-temporal), SYN-22 (outcomes)."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS practice_closed_book_retests (
            retest_id TEXT PRIMARY KEY,
            entry_id INTEGER NOT NULL DEFAULT 0,
            kc_id TEXT NOT NULL DEFAULT '',
            material_id TEXT NOT NULL DEFAULT '',
            question TEXT NOT NULL,
            expected_answer TEXT NOT NULL,
            misconception_code TEXT NOT NULL DEFAULT '',
            hints_used INTEGER NOT NULL DEFAULT 1,
            triggered_at REAL NOT NULL,
            due_at REAL NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending',
            closed_book_passed_at REAL,
            stability_cap_days REAL NOT NULL DEFAULT 1.0,
            attempts INTEGER NOT NULL DEFAULT 0,
            last_error_code TEXT NOT NULL DEFAULT ''
        )
        """
    )
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_closed_book_status_due
        ON practice_closed_book_retests(status, due_at)
        """
    )
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_closed_book_kc
        ON practice_closed_book_retests(kc_id, status)
        """
    )


def register_hint_assisted_solve(
    db_path: Path,
    *,
    entry_id: int,
    kc_id: str,
    question: str,
    expected_answer: str,
    hints_used: int,
    misconception_code: str = "",
    material_id: str = "",
    solve_event_id: str | None = None,
    retest_delay_hours: float = 24.0,
    now_ts: float | None = None,
) -> dict[str, Any]:
    """WP-P2.2 / SYN-34: Any question solved with hints triggers mandatory 24h no-hint closed-book retest.

    Caps FSRS-6 stability at <= 1.0 day and marks mastery provisional until closed-book pass.
    """
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(db_path, timeout=8)) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        return register_in_transaction(
            conn,
            entry_id=entry_id,
            kc_id=kc_id,
            question=question,
            expected_answer=expected_answer,
            hints_used=hints_used,
            misconception_code=misconception_code,
            material_id=material_id,
            solve_event_id=solve_event_id,
            retest_delay_hours=retest_delay_hours,
            now_ts=now_ts,
        )


def register_in_transaction(
    conn: sqlite3.Connection,
    *,
    entry_id: int,
    kc_id: str,
    question: str,
    expected_answer: str,
    hints_used: int,
    misconception_code: str = "",
    material_id: str = "",
    solve_event_id: str | None = None,
    retest_delay_hours: float = 24.0,
    now_ts: float | None = None,
) -> dict[str, Any]:
    now = validate_review_time(now_ts if now_ts is not None else time.time())
    hints = max(0, int(hints_used))
    kc_id, material_id = kc_id.strip(), material_id.strip()
    question, expected_answer = question.strip(), expected_answer.strip()
    ensure_closed_book_tables(conn)
    if not conn.in_transaction:
        conn.execute("BEGIN IMMEDIATE")
    if hints <= 0:
        blocked = _mastery_blocked(conn, kc_id, material_id)
        return {
            "synergy_id": "SYN-34",
            "gate_triggered": False,
            "blocked": blocked,
            "mastery_cap_status": "provisional_hinted" if blocked else "unrestricted",
            "reason": "Solved independently with 0 hints.",
        }

    # The API access check precedes this transaction. A concurrent delete must
    # not resurrect a gate after the source row and its retests were retired.
    if entry_id > 0 and conn.execute(
        "SELECT 1 FROM sqlite_master WHERE name='notebook_entries'"
    ).fetchone() and not conn.execute(
        "SELECT 1 FROM notebook_entries WHERE id=?", (entry_id,),
    ).fetchone():
        raise LookupError("Question not found")

    delay = validate_review_time(retest_delay_hours)
    due_at = validate_review_time(now + max(24.0, delay) * 3600.0)
    event = (solve_event_id or "").strip()
    if event:
        identity = json.dumps([entry_id, kc_id, material_id, question, expected_answer, event])
        retest_id = "cb_" + hashlib.sha256(identity.encode()).hexdigest()[:40]
        prior = conn.execute(
            "SELECT retest_id,due_at,hints_used,status FROM practice_closed_book_retests WHERE retest_id=?",
            (retest_id,),
        ).fetchone()
    else:
        retest_id = f"cb_{uuid.uuid4().hex[:12]}"
        prior = conn.execute(
            """SELECT retest_id,due_at,hints_used,status FROM practice_closed_book_retests
               WHERE entry_id=? AND kc_id=? AND material_id=? AND question=? AND expected_answer=?
                 AND status IN ('pending','failed') ORDER BY triggered_at DESC LIMIT 1""",
            (entry_id, kc_id, material_id, question, expected_answer),
        ).fetchone()
    if prior:
        blocked = _mastery_blocked(conn, kc_id, material_id)
        return {
            "synergy_id": "SYN-34", "gate_triggered": prior[3] in ("pending", "failed"),
            "retest_id": prior[0], "entry_id": entry_id, "kc_id": kc_id,
            "due_at": prior[1], "hints_used": prior[2], "blocked": blocked,
            "mastery_cap_status": "provisional_hinted" if blocked else "unrestricted",
            "stability_cap_days": CLOSED_BOOK_STABILITY_CAP_DAYS if blocked else None,
            "mastery_ceiling": CLOSED_BOOK_MASTERY_CAP if blocked else None,
        }
    conn.execute(
        """
        INSERT INTO practice_closed_book_retests(
            retest_id, entry_id, kc_id, material_id, question, expected_answer,
            misconception_code, hints_used, triggered_at, due_at, status,
            closed_book_passed_at, stability_cap_days, attempts, last_error_code
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', NULL, ?, 0, '')
        """,
        (
            retest_id,
            int(entry_id),
            (kc_id or "").strip(),
            (material_id or "").strip(),
            question,
            expected_answer,
            (misconception_code or "").strip()[:80],
            hints,
            now,
            due_at,
            CLOSED_BOOK_STABILITY_CAP_DAYS,
        ),
    )
    _materialize_gate(conn, kc_id, material_id, True, now)
    # Hard-cap FSRS stability in practice_review_state when the practice schema exists
    has_prs = bool(
        conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='practice_review_state'"
        ).fetchone()
    )
    if int(entry_id) > 0 and has_prs:
        conn.execute(
            """
            UPDATE practice_review_state
            SET stability = MIN(COALESCE(stability, 1.0), ?),
                due_at = MIN(COALESCE(due_at, ?), ?), version = version + 1
            WHERE entry_id = ?
            """,
            (CLOSED_BOOK_STABILITY_CAP_DAYS, due_at, due_at, int(entry_id)),
        )

    return {
        "synergy_id": "SYN-34",
        "gate_triggered": True,
        "blocked": True,
        "retest_id": retest_id,
        "entry_id": int(entry_id),
        "kc_id": (kc_id or "").strip(),
        "hints_used": hints,
        "due_at": due_at,
        "stability_cap_days": CLOSED_BOOK_STABILITY_CAP_DAYS,
        "mastery_cap_status": "provisional_hinted",
        "mastery_ceiling": CLOSED_BOOK_MASTERY_CAP,
    }


_SUBJ_ZH_STOP: frozenset[str] = frozenset(
    {
        "的",
        "了",
        "在",
        "是",
        "与",
        "和",
        "为",
        "将",
        "把",
        "被",
        "由",
        "从",
        "到",
        "于",
        "而",
        "并",
        "及",
        "中",
        "对",
        "用",
        "且",
        "则",
        "若",
        "或",
        "就",
        "都",
        "也",
        "要",
        "会",
        "可",
        "以",
        "按",
        "应",
        "当",
        "其",
        "该",
    }
)


_COMPOUND_NON_NEG_RE = re.compile(
    r"(?:无形资产|无形|非流动|非同一控制|非货币性|非专利|非正式|非公开|非金融|非经营|"
    r"不可抗力|不可分割|不可撤销|不确定|无风险|无穷|无限|无理数|无偏|无向图|无源|无损|"
    r"非负|非零|非线性|非对称|非齐次|非空|非奇异|免费|免税|未分配利润|未实现|未决诉讼|"
    r"\b(?:non-?linear|non-?zero|non-?negative|non-?empty|non-?singular|non-?stationary|"
    r"unbiased|uncertain(?:ty)?|unlimited|infinite|intangible|independent)\b)",
    re.IGNORECASE,
)


_CLAUSE_NEG_RE = re.compile(
    r"(?:并不|并非|不是|不能|不会|不可|不得|不应|不必|无需|不需要|不应当|不属于|不具有|"
    r"不构成|不确认|没有|没法|没能|未能|未予|绝不|禁止|免除|[不没非无未]|"
    r"\b(?:not|never|no|cannot|without|neither|nor|[a-z]+n['’]t)\b)",
    re.IGNORECASE,
)


_SUBJECTIVE_ANTONYM_PAIRS: tuple[tuple[str, str], ...] = (
    ("递增", "递减"),
    ("单调增", "单调减"),
    ("充分", "必要"),
    ("借方", "贷方"),
    ("增加", "减少"),
    ("增大", "减小"),
    ("扩大", "缩小"),
    ("上升", "下降"),
    ("升高", "降低"),
    ("提高", "降低"),
    ("增强", "减弱"),
    ("更强", "更弱"),
    ("变强", "变弱"),
    ("加快", "减慢"),
    ("收敛", "发散"),
    ("下凸", "上凹"),
    ("上凸", "下凹"),
    ("凸", "凹"),
    ("极大", "极小"),
    ("最大", "最小"),
    ("线性无关", "线性相关"),
    ("可逆", "不可逆"),
    ("正相关", "负相关"),
    ("连续", "不连续"),
    ("可导", "不可导"),
    ("买入", "卖出"),
    ("盈利", "亏损"),
    ("流入", "流出"),
    ("资产", "负债"),
    ("债权人", "债务人"),
    ("买方", "卖方"),
    ("原告", "被告"),
    ("甲方", "乙方"),
    ("顺时针", "逆时针"),
    ("前移", "后移"),
    ("向前", "向后"),
    ("上移", "下移"),
    ("向上", "向下"),
    ("左移", "右移"),
    ("向左", "向右"),
    ("内移", "外移"),
    ("向内", "向外"),
    ("向东", "向西"),
    ("向南", "向北"),
    ("先进先出", "后进先出"),
    ("氧化", "还原"),
    ("阳极", "阴极"),
    ("正极", "负极"),
    ("吸热", "放热"),
    ("串联", "并联"),
    ("酸性", "碱性"),
    ("高于", "低于"),
    ("大于", "小于"),
    ("clockwise", "counterclockwise"),
    ("anticlockwise", "clockwise"),
    ("forward", "backward"),
    ("upward", "downward"),
    ("leftward", "rightward"),
    ("inward", "outward"),
    ("approaching", "receding"),
    ("fifo", "lifo"),
    ("oxidation", "reduction"),
    ("anode", "cathode"),
    ("converge", "diverge"),
    ("convex", "concave"),
    ("increase", "decrease"),
    ("debit", "credit"),
    ("independent", "dependent"),
    ("invertible", "singular"),
    ("continuous", "discontinuous"),
    ("positive", "negative"),
    ("maximum", "minimum"),
    ("stronger", "weaker"),
    ("higher", "lower"),
    ("greater", "smaller"),
)


_SUBJECT_ROLE_NOUNS: frozenset[str] = frozenset(
    {
        "借方",
        "贷方",
        "资产",
        "负债",
        "债权人",
        "债务人",
        "买方",
        "卖方",
        "原告",
        "被告",
        "甲方",
        "乙方",
        "阳极",
        "阴极",
        "正极",
        "负极",
        "debit",
        "credit",
        "anode",
        "cathode",
    }
)


_CLAUSE_SPLIT_RE = re.compile(
    r"[，,；;。\.!！\?？]+|\s*(?:但是|然而|并且|同时|而且|相反|反而|而|但|且)\s*|\b(?:whereas|while|but|however|conversely)\b",
    re.IGNORECASE,
)


_SYMMETRIC_LINK_ANCHORS: frozenset[str] = frozenset(
    {
        "和",
        "与",
        "及",
        "以及",
        "同",
        "跟",
        "或",
        "或者",
        "等于",
        "等价",
        "相同",
        "一致",
        "and",
        "or",
        "with",
        "plus",
        "equals",
        "equal",
        "same",
    }
)


_PASSIVE_VOICE_CUES: tuple[str, ...] = ("被", "由", "受", "遭", " by ")


_DIRECTIONAL_MARKERS: tuple[str, ...] = (
    "高于",
    "低于",
    "大于",
    "小于",
    "优于",
    "先于",
    "决定",
    "导致",
    "属于",
    "超过",
    "截留",
    "控制",
    "催化",
    "抑制",
    "吸收",
    "驱动",
    "依赖",
    "继承",
    "包含",
    "编译",
    "调用",
    "产生",
    "生成",
    "氧化",
    "还原",
    "向",
    "对",
    "给",
    "被",
    "把",
    "将",
    " causes ",
    " implies ",
    " exceeds ",
    " controls ",
    " catalyzes ",
    " compiles ",
    " translates ",
    " converts ",
    " absorbs ",
    " emits ",
    " traps ",
    " to ",
    " from ",
    " by ",
)


def _strip_polarity_words_for_subject(txt: str) -> str:
    """Strip negation and directional/predicate antonym words (preserving entity/subject nouns)
    so clause matching aligns cleanly on subject entities."""
    s = _COMPOUND_NON_NEG_RE.sub(" ", txt)
    s = _CLAUSE_NEG_RE.sub(" ", s)
    for a, b in _SUBJECTIVE_ANTONYM_PAIRS:
        if len(a) >= 2 and a.casefold() not in _SUBJECT_ROLE_NOUNS:
            s = re.sub(re.escape(a), " ", s, flags=re.IGNORECASE)
        if len(b) >= 2 and b.casefold() not in _SUBJECT_ROLE_NOUNS:
            s = re.sub(re.escape(b), " ", s, flags=re.IGNORECASE)
    return s


def _has_antonym_flip(u_text: str, e_text: str) -> bool:
    u_l = u_text.casefold()
    e_l = e_text.casefold()
    for pos_w, neg_w in _SUBJECTIVE_ANTONYM_PAIRS:
        p, n = pos_w.casefold(), neg_w.casefold()
        if (p in e_l and n not in e_l and n in u_l and p not in u_l) or (
            n in e_l and p not in e_l and p in u_l and n not in u_l
        ):
            return True
    return False


def _svo_side_tokens(txt: str) -> set[str]:
    """Tokenize one side of an asymmetric relation, preserving 1-char CJK nouns like '酶'."""
    toks: set[str] = set()
    for w in re.findall(r"[A-Za-z0-9]{2,}", txt.casefold()):
        if w not in {
            "the",
            "and",
            "for",
            "that",
            "this",
            "with",
            "from",
            "are",
            "was",
            "were",
            "have",
            "into",
            "onto",
        }:
            toks.add(w)
    zh_clean = "".join(ch for ch in txt if "\u4e00" <= ch <= "\u9fff" and ch not in _SUBJ_ZH_STOP)
    if len(zh_clean) >= 2:
        for i in range(len(zh_clean) - 1):
            toks.add(zh_clean[i : i + 2])
    elif len(zh_clean) == 1:
        toks.add(zh_clean)
    return toks


def _find_shared_interior_anchors(u_l: str, e_l: str) -> list[str]:
    """Domain-agnostic discovery of shared interior verb/relation anchors sitting between non-empty
    left and right spans in BOTH `e_l` and `u_l` (catches arbitrary SVO swaps without hardcoding verbs)."""
    anchors: list[str] = []
    seen: set[str] = set()
    # 1. Explicit directional markers first
    for m in _DIRECTIONAL_MARKERS:
        if m in e_l and m in u_l and m not in seen:
            seen.add(m)
            anchors.append(m)
    # 2. Shared interior English word anchors (len >= 3)
    for w in re.findall(r"\b[a-z]{3,}\b", e_l):
        if w in _SYMMETRIC_LINK_ANCHORS or w in {
            "the",
            "for",
            "that",
            "this",
            "from",
            "into",
            "when",
            "then",
        }:
            continue
        padded = f" {w} "
        if padded in f" {e_l} " and padded in f" {u_l} " and padded not in seen:
            seen.add(padded)
            anchors.append(padded)
    # 3. Shared interior CJK 2-4 char contiguous substrings (strictly interior in both e_l & u_l)
    e_zh = re.sub(r"[^\u4e00-\u9fff]+", " ", e_l).strip()
    for seg in e_zh.split():
        if len(seg) < 4:
            continue
        for length in (2, 3):
            for idx in range(1, len(seg) - length):
                cand = seg[idx : idx + length]
                if cand in seen or cand in _SYMMETRIC_LINK_ANCHORS:
                    continue
                if all(ch in _SUBJ_ZH_STOP for ch in cand):
                    continue
                e_pos = e_l.find(cand)
                u_pos = u_l.find(cand)
                if (
                    e_pos > 0
                    and u_pos > 0
                    and (e_pos + length) < len(e_l)
                    and (u_pos + length) < len(u_l)
                ):
                    seen.add(cand)
                    anchors.append(cand)
    return anchors


def _has_directional_role_swap(u_text: str, e_text: str, tok_fn) -> bool:
    """Codex H01 + Codex v19 #01 + R17-HIGH-01: Reject reversed asymmetric subject/object roles
    across ANY transitive verb or directional relation (e.g. '沉淀池截留悬浮颗粒' vs '悬浮颗粒截留沉淀池',
    '母公司控制子公司' vs '子公司控制母公司', '酶催化底物' vs '底物催化酶', English SVO swaps)."""
    u_l = re.sub(r"[，,；;。\.!！\?？\s]+$", "", u_text.strip().casefold())
    e_l = re.sub(r"[，,；;。\.!！\?？\s]+$", "", e_text.strip().casefold())
    if not u_l or not e_l:
        return False
    # Allow legitimate active <-> passive voice paraphrases (e.g. '沉淀池截留悬浮颗粒' <-> '悬浮颗粒被沉淀池截留')
    passive_e = any(p in e_l for p in _PASSIVE_VOICE_CUES)
    passive_u = any(p in u_l for p in _PASSIVE_VOICE_CUES)
    if passive_e != passive_u:
        return False

    for marker in _find_shared_interior_anchors(u_l, e_l):
        e_pad = f" {e_l} " if marker.startswith(" ") else e_l
        u_pad = f" {u_l} " if marker.startswith(" ") else u_l
        if marker not in e_pad or marker not in u_pad:
            continue
        e_left, e_right = e_pad.split(marker, 1)
        u_left, u_right = u_pad.split(marker, 1)
        el_t, er_t = _svo_side_tokens(e_left), _svo_side_tokens(e_right)
        ul_t, ur_t = _svo_side_tokens(u_left), _svo_side_tokens(u_right)
        if not (el_t and er_t and ul_t and ur_t):
            continue
        if el_t == er_t:
            continue
        # Only flag if the anchor itself isn't part of a symmetric coordinate conjunction
        if marker.strip() in _SYMMETRIC_LINK_ANCHORS:
            continue
        el_only = el_t - ul_t
        ul_only = ul_t - el_t
        if el_only and ul_only and (el_only & ur_t) and (ul_only & er_t):
            return True
        straight = len(el_t & ul_t) + len(er_t & ur_t)
        swapped = len(el_t & ur_t) + len(er_t & ul_t)
        if swapped > straight and len(el_t & ur_t) >= 1 and len(er_t & ul_t) >= 1:
            return True
    return False


def _clause_discriminative_tokens(clauses: list[str], tok_fn) -> list[set[str]]:
    """Return tokens unique to each expected clause (domain-agnostic attribute/subject binding)."""
    per_clause = [tok_fn(c) for c in clauses]
    out: list[set[str]] = []
    for i, toks in enumerate(per_clause):
        others: set[str] = set()
        for j, ot in enumerate(per_clause):
            if j != i:
                others |= ot
        out.append(toks - others)
    return out


def _unpunctuated_clauses_interleave(u_text: str, disc_sets: list[set[str]]) -> bool:
    """R17-HIGH-01: Catch unpunctuated cross-clause swaps like '现金减少存货增加' vs '现金增加，存货减少'.

    In a valid unpunctuated rendering, each expected clause's unique tokens stay grouped in a
    contiguous non-interleaving character interval; swapping predicates between subjects makes
    clause A's span [minA, maxA] interleave with clause B's tokens (or swaps the closest polarity).
    """
    u_low = u_text.casefold()
    spans: list[tuple[int, int, list[int]]] = []
    for dset in disc_sets:
        positions = sorted(
            {u_low.find(tok) for tok in dset if len(tok) >= 2 and u_low.find(tok) >= 0}
        )
        if len(positions) >= 2:
            spans.append((positions[0], positions[-1], positions))
        else:
            spans.append((-1, -1, positions))
    for i in range(len(spans)):
        s_i, e_i, _pos_i = spans[i]
        if s_i < 0:
            continue
        for j in range(i + 1, len(spans)):
            s_j, e_j, pos_j = spans[j]
            if s_j < 0:
                continue
            # Check strict interleaving: a token from clause j falls strictly inside clause i's span
            # OR a token from clause i falls strictly inside clause j's span.
            if any(s_i < p < e_i for p in pos_j) or any(s_j < p < e_j for p in spans[i][2]):
                return True
    return False


def _subjective_paraphrase_matches(user_answer: str, expected_answer: str) -> bool:
    """R13-MED-01 + R14-MED-01 + Codex H01 + Codex v19 #01 + R17-HIGH-01: Deterministic bilingual
    semantic check with domain-agnostic per-clause entity binding, unpunctuated interleaving guard,
    polarity/antonym verification, and interior-anchor SVO role-order guard."""
    u = (user_answer or "").strip()
    e = (expected_answer or "").strip()
    if len(u) < 4 or len(e) < 4:
        return False

    def _tokens(txt: str) -> set[str]:
        toks: set[str] = set()
        for w in re.findall(r"[A-Za-z0-9]{2,}", txt.casefold()):
            if w not in {
                "the",
                "and",
                "for",
                "that",
                "this",
                "with",
                "from",
                "are",
                "was",
                "were",
                "have",
            }:
                toks.add(w)
        zh_clean = "".join(
            ch for ch in txt if "\u4e00" <= ch <= "\u9fff" and ch not in _SUBJ_ZH_STOP
        )
        if len(zh_clean) >= 2:
            for i in range(len(zh_clean) - 1):
                toks.add(zh_clean[i : i + 2])
        elif len(zh_clean) == 1:
            toks.add(zh_clean)
        return toks

    def _neg_count(txt: str) -> int:
        # Strip fixed domain compound nouns ("无形资产", "不确定", "non-linear") before counting clause negations
        cleaned = _COMPOUND_NON_NEG_RE.sub(" ", txt)
        return len(_CLAUSE_NEG_RE.findall(cleaned))

    # 1. Whole-sentence polarity parity & antonym flip guards; only apply whole-sentence
    #    directional SVO swap when single-clause (for multi-clause answers, check per matched
    #    clause pair below so legitimate clause reordering like "逆时针…, 顺时针…" is preserved!).
    e_clauses = [c.strip() for c in _CLAUSE_SPLIT_RE.split(e) if len(c.strip()) >= 3]
    u_clauses = [c.strip() for c in _CLAUSE_SPLIT_RE.split(u) if len(c.strip()) >= 3]
    if (_neg_count(u) % 2) != (_neg_count(e) % 2):
        return False
    if _has_antonym_flip(u, e):
        return False
    if len(e_clauses) < 2 or len(u_clauses) < 2:
        if _has_directional_role_swap(u, e, _tokens):
            return False

    # 2. Codex H01 + Codex v19 #01 + R17-HIGH-01 + Codex R18 #01: Per-clause alignment for multi-clause
    #    statements (blocks punctuated AND unpunctuated cross-clause swaps across ANY domain, including
    #    single-character physical direction flips like '前移'/'后移', while preserving valid clause reordering).
    if len(e_clauses) >= 2:
        disc_sets = _clause_discriminative_tokens(e_clauses, _tokens)
        # Single-char CJK discriminative sets catch unseen single-hanzi directional contrasts ('前'/'后','东'/'西')
        e_zh_char_sets = [
            {ch for ch in c if "\u4e00" <= ch <= "\u9fff" and ch not in _SUBJ_ZH_STOP}
            for c in e_clauses
        ]
        disc_zh_chars: list[set[str]] = []
        for i, cs in enumerate(e_zh_char_sets):
            other_cs: set[str] = set()
            for j, ocs in enumerate(e_zh_char_sets):
                if j != i:
                    other_cs |= ocs
            disc_zh_chars.append(cs - other_cs)

        if len(u_clauses) < 2:
            # Unpunctuated answer against multi-clause reference: NEVER bypass clause verification!
            if _neg_count(u) != _neg_count(e):
                return False
            if _unpunctuated_clauses_interleave(u, disc_sets):
                return False
            # Also check if opposite-polarity antonyms exist across e_clauses — if so, verify each
            # subject stays closer to its own clause's antonym than the opposing clause's antonym.
            u_low = u.casefold()
            for i, ec in enumerate(e_clauses):
                d_i = disc_sets[i]
                if not d_i:
                    continue
                for a, b in _SUBJECTIVE_ANTONYM_PAIRS:
                    al, bl = a.casefold(), b.casefold()
                    ec_l = ec.casefold()
                    if al in ec_l and bl not in ec_l and bl in u_low and al in u_low:
                        subj_toks = _tokens(_strip_polarity_words_for_subject(ec)) & d_i
                        if subj_toks:
                            s_pos = min(
                                (u_low.find(t) for t in subj_toks if u_low.find(t) >= 0), default=-1
                            )
                            if s_pos >= 0:
                                dist_own = abs(u_low.find(al) - s_pos)
                                dist_opp = abs(u_low.find(bl) - s_pos)
                                if dist_opp < dist_own:
                                    return False
                    elif bl in ec_l and al not in ec_l and al in u_low and bl in u_low:
                        subj_toks = _tokens(_strip_polarity_words_for_subject(ec)) & d_i
                        if subj_toks:
                            s_pos = min(
                                (u_low.find(t) for t in subj_toks if u_low.find(t) >= 0), default=-1
                            )
                            if s_pos >= 0:
                                dist_own = abs(u_low.find(bl) - s_pos)
                                dist_opp = abs(u_low.find(al) - s_pos)
                                if dist_opp < dist_own:
                                    return False
        else:
            used_u: set[int] = set()
            for ec_idx, ec in enumerate(e_clauses):
                ec_subj = _tokens(_strip_polarity_words_for_subject(ec)) or _tokens(ec)
                ec_full = _tokens(ec)
                best_idx = -1
                best_score = (-1, -1, -1)
                for idx, uc in enumerate(u_clauses):
                    if idx in used_u:
                        continue
                    uc_subj = _tokens(_strip_polarity_words_for_subject(uc)) or _tokens(uc)
                    uc_full = _tokens(uc)
                    ov_subj = len(ec_subj & uc_subj)
                    ov_full = len(ec_full & uc_full)
                    if ov_subj == 0 and ov_full == 0:
                        continue
                    no_ant = 0 if _has_antonym_flip(uc, ec) else 1
                    score = (no_ant, ov_full, ov_subj)
                    if score > best_score:
                        best_score = score
                        best_idx = idx
                if best_idx == -1:
                    return False
                used_u.add(best_idx)
                matched_uc = u_clauses[best_idx]
                if (_neg_count(matched_uc) % 2) != (_neg_count(ec) % 2):
                    return False
                if _has_antonym_flip(matched_uc, ec):
                    return False
                if _has_directional_role_swap(matched_uc, ec, _tokens):
                    return False
                # Domain-agnostic cross-clause contamination guard (both bigram/word tokens AND single CJK chars):
                # if matched_uc steals discriminative tokens/chars belonging strictly to a DIFFERENT expected
                # clause while missing ec's own discriminative tokens/chars, the learner swapped clauses!
                own_disc = disc_sets[ec_idx]
                other_disc: set[str] = set()
                for j, ds in enumerate(disc_sets):
                    if j != ec_idx:
                        other_disc |= ds
                uc_toks = _tokens(matched_uc)
                stolen = uc_toks & other_disc
                missing_own = own_disc - uc_toks
                if stolen and missing_own:
                    return False
                own_ch = disc_zh_chars[ec_idx]
                other_ch: set[str] = set()
                for j, dcs in enumerate(disc_zh_chars):
                    if j != ec_idx:
                        other_ch |= dcs
                uc_zh_chars = {
                    ch
                    for ch in matched_uc
                    if "\u4e00" <= ch <= "\u9fff" and ch not in _SUBJ_ZH_STOP
                }
                if (uc_zh_chars & other_ch) and (own_ch - uc_zh_chars):
                    return False

    e_toks = _tokens(e)
    u_toks = _tokens(u)
    if not e_toks or not u_toks:
        return False
    overlap = len(e_toks & u_toks)
    recall = overlap / len(e_toks)
    precision = overlap / len(u_toks)
    if len(e_toks) <= 3:
        return recall >= 0.66 and precision >= 0.35
    if recall >= 0.48 and precision >= 0.30 and overlap >= 3:
        return True
    # Also allow reordered/concise Chinese paraphrases when non-stopword hanzi coverage is high
    e_zh = {ch for ch in e if "\u4e00" <= ch <= "\u9fff" and ch not in _SUBJ_ZH_STOP}
    u_zh = {ch for ch in u if "\u4e00" <= ch <= "\u9fff" and ch not in _SUBJ_ZH_STOP}
    if len(e_zh) >= 4 and u_zh:
        zh_recall = len(e_zh & u_zh) / len(e_zh)
        zh_prec = len(e_zh & u_zh) / len(u_zh)
        if zh_recall >= 0.65 and zh_prec >= 0.55 and recall >= 0.35 and overlap >= 3:
            return True
    return False


def list_due_closed_book_retests(
    db_path: Path,
    *,
    now_ts: float | None = None,
    include_upcoming: bool = False,
) -> list[dict[str, Any]]:
    """List pending closed-book retests due now (strictly read-only — zero DDL on cold DB, never leaks expected_answer)."""
    if not db_path.exists():
        return []
    now = validate_review_time(now_ts if now_ts is not None else time.time())
    safe_cols = (
        "retest_id, entry_id, kc_id, material_id, question, hints_used, "
        "misconception_code, triggered_at, due_at, status, stability_cap_days, "
        "attempts, last_error_code, closed_book_passed_at"
    )
    ro_uri = f"{db_path.resolve().as_uri()}?mode=ro"
    with closing(sqlite3.connect(ro_uri, uri=True, timeout=6)) as conn:
        conn.row_factory = sqlite3.Row
        has_tbl = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='practice_closed_book_retests'"
        ).fetchone()
        if not has_tbl:
            return []
        has_entries = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE name='notebook_entries'"
        ).fetchone()
        bound = ("(entry_id=0 OR EXISTS (SELECT 1 FROM notebook_entries n WHERE n.id=entry_id))"
                 if has_entries else "entry_id=0")
        if include_upcoming:
            rows = conn.execute(
                f"""SELECT {safe_cols} FROM practice_closed_book_retests
                   WHERE {bound} AND status IN ('pending', 'failed')
                   ORDER BY due_at ASC"""  # nosec B608 - fixed constant column list
            ).fetchall()
        else:
            rows = conn.execute(
                f"""SELECT {safe_cols} FROM practice_closed_book_retests
                   WHERE {bound} AND status IN ('pending', 'failed') AND due_at <= ?
                   ORDER BY due_at ASC""",  # nosec B608 - fixed constant column list
                (now,),
            ).fetchall()
    return [dict(r) for r in rows]


def submit_closed_book_retest(
    db_path: Path,
    *,
    retest_id: str,
    user_answer: str,
    hints_used: int = 0,
    derivation_steps: str = "",
    language: str = "zh",
    now_ts: float | None = None,
) -> dict[str, Any]:
    """WP-P2.2 / SYN-34: Grade a 24h closed-book retest; enforces due_at window (H01) & hints_used == 0."""
    now = validate_review_time(now_ts if now_ts is not None else time.time())
    zh = (language or "zh").lower().startswith("zh")
    if not db_path.exists():
        raise LookupError(f"Closed-book retest not found: {retest_id}")

    with closing(sqlite3.connect(db_path, timeout=8)) as conn, conn:
        conn.row_factory = sqlite3.Row
        ensure_closed_book_tables(conn)
        conn.execute("BEGIN IMMEDIATE")
        has_prs = bool(
            conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='practice_review_state'"
            ).fetchone()
        )
        row = conn.execute(
            "SELECT * FROM practice_closed_book_retests WHERE retest_id = ?",
            (retest_id,),
        ).fetchone()
        if row is None or row["status"] == "cancelled":
            raise LookupError(f"Closed-book retest not found: {retest_id}")

        due_at = float(row["due_at"] or 0.0)
        entry_id = int(row["entry_id"] or 0)
        kc_id = str(row["kc_id"] or "")
        material_id = str(row["material_id"] or "")
        if row["status"] == "passed":
            blocked = _mastery_blocked(conn, kc_id, material_id)
            return {
                "synergy_id": "SYN-34", "is_correct": True, "hints_used": 0,
                "blocked": blocked,
                "retest_id": retest_id,
                "entry_id": entry_id,
                "kc_id": kc_id,
                "closed_book_passed": True,
                "mastery_unlocked": not blocked,
                "already_passed": True,
                "attempts": int(row["attempts"]),
                "reason": "Already passed.",
            }
        # Codex H01 + L01 HARD GATE: Strictly enforce due_at boundary (no +1.0s grace that lets -0.5s pass!)
        if due_at > 0.0 and now < due_at:
            remaining_seconds = round(max(0.0, due_at - now), 2)
            remaining_hours = round(max(0.0, (due_at - now) / 3600.0), 4)
            return {
                "synergy_id": "SYN-34",
                "retest_id": retest_id,
                "entry_id": entry_id,
                "kc_id": kc_id,
                "is_correct": False,
                "final_answer_correct": False,
                "derivation_verified": False,
                "earliest_error_step": None,
                "hints_used": int(hints_used or 0),
                "closed_book_passed": False,
                "mastery_unlocked": False,
                "early_submission_blocked": True,
                "blocked": True,
                "due_at": due_at,
                "remaining_seconds": remaining_seconds,
                "remaining_hours": remaining_hours,
                "step_audit": None,
                "detected_misconception": str(row["misconception_code"] or ""),
                "reason": (
                    f"闭卷验收尚未到期（还需等待约 {remaining_hours:.1f} 小时），提前提交仅作练习草稿，暂不解锁掌握度。"
                    if zh
                    else f"Closed-book verification is not due yet (~{remaining_hours:.1f}h remaining); early submission cannot unlock mastery."
                ),
            }

        question = str(row["question"])
        expected = str(row["expected_answer"])
        attempts = int(row["attempts"] or 0) + 1
        subject_id = derive_subject_id(knowledge_point_id=kc_id, kc_id=kc_id)
        is_chem = is_chem_subject(subject_id)
        v_plugin = "chemistry" if is_chem else ""

        # Deterministic STEM / exact / bilingual subjective paraphrase grading (R13-MED-01 + Codex H01)
        det = grade_deterministic(
            expected,
            user_answer,
            question=question,
            language=language,
            allow_sympy=(not is_chem),
            subject_id=subject_id,
            verifier_plugin=v_plugin,
        )
        if (
            is_chem
            and det.tier == "exact"
            and det.correct is True
            and expected.strip() != (user_answer or "").strip()
        ):
            det = GradeResult(False, "exact", "chem_case_mismatch")
        if is_chem and det.correct is None:
            from deeptutor.services.practice.stem_verifiers import dispatch_stem_answer

            stem_res = dispatch_stem_answer(
                expected,
                user_answer,
                question=question,
                subject_id=subject_id,
                verifier_plugin="chemistry",
                language=language,
            )
            if stem_res is not None and stem_res.passed is not None:
                det = GradeResult(stem_res.passed, "sympy", stem_res.misconception_code or stem_res.tier)

        if det.correct is True:
            is_correct = True
        elif det.correct is False:
            is_correct = False
        else:
            raw_u = re.sub(r"\s+", "", (user_answer or "").strip())
            raw_e = re.sub(r"\s+", "", expected.strip())
            norm_u = raw_u if is_chem else raw_u.casefold()
            norm_e = raw_e if is_chem else raw_e.casefold()
            is_correct = bool(norm_u and norm_u == norm_e) or _subjective_paraphrase_matches(
                user_answer, expected
            )

        step_audit: dict[str, Any] | None = None
        detected_misconception = str(row["misconception_code"] or "")
        earliest_error_step: int | None = None
        derivation_failed = False
        derivation_verified = False
        if derivation_steps.strip():
            step_audit = _run_verify_derivation_steps_sync(
                derivation_steps,
                expected_answer=expected,
                question=question,
                language=language,
                subject_id=subject_id,
                verifier_plugin=v_plugin,
            )
            # Codex M01: Use canonical `earliest_error_step` / `earliest_error_text` / `error_category`
            # returned by `verify_derivation_steps`, and block mastery unlock when derivation is contradictory!
            raw_err_step = step_audit.get("earliest_error_step") or step_audit.get(
                "first_error_step"
            )
            if raw_err_step is not None:
                try:
                    earliest_error_step = int(raw_err_step)
                except (TypeError, ValueError):
                    earliest_error_step = None
            step_all_valid = step_audit.get("all_valid")
            if earliest_error_step or step_all_valid is False:
                derivation_failed = True
                err_text = str(
                    step_audit.get("earliest_error_text")
                    or step_audit.get("first_error_text")
                    or ""
                )
                err_cat = str(
                    step_audit.get("error_category")
                    or step_audit.get("first_error_category")
                    or "algebra"
                )
                audit_mc = step_audit.get("detected_misconception")
                audit_mc_code = (
                    str(audit_mc.get("code") or "") if isinstance(audit_mc, dict) else ""
                )
                mc = classify_step_k_misconception(
                    question,
                    err_text,
                    err_cat,
                    language=language,
                )
                detected_misconception = (
                    audit_mc_code
                    or str(mc.get("code") or "")
                    or err_cat
                    or "derivation_step_contradiction"
                )
            elif step_all_valid is True:
                derivation_verified = True

        # HARD GATE: hints_used MUST be 0, final answer MUST be correct, AND submitted derivation MUST NOT fail!
        used_hint_again = int(hints_used or 0) > 0
        passed = bool(is_correct and not used_hint_again and not derivation_failed)

        if passed:
            conn.execute(
                """
                UPDATE practice_closed_book_retests
                SET status = 'passed',
                    closed_book_passed_at = ?,
                    attempts = ?,
                    last_error_code = ''
                WHERE retest_id = ?
                """,
                (now, attempts, retest_id),
            )
            other = conn.execute(
                "SELECT MIN(due_at) FROM practice_closed_book_retests "
                "WHERE entry_id=? AND status IN ('pending','failed')", (entry_id,),
            ).fetchone()[0]
            if entry_id > 0 and has_prs and other is None:
                conn.execute(
                    """
                    UPDATE practice_review_state
                    SET stability = MAX(COALESCE(stability, 1.0), 2.5),
                        due_at = ?, version = version + 1
                    WHERE entry_id = ?
                    """,
                    (validate_review_time(now + 2.5 * DAY), entry_id),
                )
            verdict_reason = (
                "Passed 24h closed-book verification with 0 hints; mastery ceiling lifted."
            )
        else:
            next_due = validate_review_time(now + DAY)
            err_code = (
                "hint_dependency_persisted"
                if used_hint_again
                else (detected_misconception or "wrong_closed_book")
            )
            conn.execute(
                """
                UPDATE practice_closed_book_retests
                SET status = 'failed',
                    due_at = ?,
                    attempts = ?,
                    last_error_code = ?
                WHERE retest_id = ?
                """,
                (next_due, attempts, err_code, retest_id),
            )
            if entry_id > 0 and has_prs:
                conn.execute(
                    """
                    UPDATE practice_review_state
                    SET stability = MIN(COALESCE(stability, 1.0), ?),
                        due_at = ?, version = version + 1
                    WHERE entry_id = ?
                    """,
                    (CLOSED_BOOK_STABILITY_CAP_DAYS, next_due, entry_id),
                )
            verdict_reason = (
                "Hint used during closed-book retest — mastery remains blocked and rescheduled +24h."
                if used_hint_again
                else (
                    (
                        f"终值虽匹配，但第 {earliest_error_step} 步推导存在矛盾，请从该步重做后再解锁掌握度。"
                        if zh
                        else f"Final answer matched, but derivation step #{earliest_error_step} is contradictory — redo from that step before unlocking mastery."
                    )
                    if derivation_failed and earliest_error_step
                    else (
                        "推导步骤未通过校验，暂不解锁掌握度。"
                        if (derivation_failed and zh)
                        else (
                            "Derivation steps failed verification — mastery remains blocked."
                            if derivation_failed
                            else "Closed-book answer incorrect — stability stays capped at 1.0d and rescheduled +24h."
                        )
                    )
                )
            )

        blocked = refresh_materialized_gate(conn, kc_id, material_id, now)
        if passed and blocked:
            verdict_reason = (
                "本题已通过，同一知识点还有待完成的闭卷复测。" if zh
                else "This question passed. Other closed-book retests are still pending."
            )

    return {
        "synergy_id": "SYN-34",
        "retest_id": retest_id,
        "entry_id": entry_id,
        "kc_id": kc_id,
        "is_correct": bool(is_correct and not derivation_failed),
        "final_answer_correct": is_correct,
        "derivation_verified": derivation_verified,
        "earliest_error_step": earliest_error_step,
        "hints_used": int(hints_used or 0),
        "closed_book_passed": passed,
        "mastery_unlocked": passed and not blocked,
        "blocked": blocked,
        "attempts": attempts,
        "misconception_code": detected_misconception,
        "detected_misconception": detected_misconception,
        "step_audit": step_audit,
        "reason": verdict_reason,
    }


def _gate_blocked(conn, kc_id: str, material_id: str) -> bool:
    return conn.execute(
        "SELECT 1 FROM practice_closed_book_retests WHERE kc_id=? AND material_id=? "
        "AND status IN ('pending', 'failed') LIMIT 1",
        (kc_id, material_id),
    ).fetchone() is not None


def _mastery_blocked(conn, kc_id: str, material_id: str) -> bool:
    """The KC projection spans materials. Unlabelled questions share no global KC."""
    if not kc_id:
        return _gate_blocked(conn, kc_id, material_id)
    return conn.execute(
        "SELECT 1 FROM practice_closed_book_retests WHERE kc_id=? "
        "AND status IN ('pending', 'failed') LIMIT 1", (kc_id,),
    ).fetchone() is not None


def refresh_materialized_gate(conn, kc_id: str, material_id: str, now: float) -> bool:
    blocked = _mastery_blocked(conn, kc_id, material_id)
    if blocked and not _gate_blocked(conn, kc_id, material_id):
        # Another material is still pending. Retire only this scope's cap, without
        # emitting a global pass or attributing a new failure to that other material.
        _retire_gate_markers(conn, kc_id, material_id, now)
    else:
        _materialize_gate(conn, kc_id, material_id, blocked, now)
    return blocked


def cancel_entry_retests(conn: sqlite3.Connection, entry_id: int, now: float) -> None:
    """Cancel in the caller's delete transaction. Cancellation is not a passing grade."""
    if entry_id <= 0 or not conn.execute(
        "SELECT 1 FROM sqlite_master WHERE name='practice_closed_book_retests'"
    ).fetchone():
        return
    affected = conn.execute(
        """UPDATE practice_closed_book_retests SET status='cancelled', last_error_code='source_deleted'
           WHERE entry_id=? AND status IN ('pending','failed') RETURNING kc_id,material_id""",
        (entry_id,),
    ).fetchall()
    if not affected or not conn.execute(
        "SELECT 1 FROM sqlite_master WHERE name='cognitive_evidence_log'"
    ).fetchone():
        return
    for kc, mid in {(r[0], r[1]) for r in affected}:
        if kc and not _gate_blocked(conn, kc, mid):
            _retire_gate_markers(conn, kc, mid, now)


def _retire_gate_markers(conn, kc: str, mid: str, now: float) -> None:
    from deeptutor.services.cognition.identity import scope_keys
    from deeptutor.services.cognition.practice import scoped_event_id
    from deeptutor.services.cognition.store import append_cognitive_evidence

    user, workspace = scope_keys(None, None)
    markers = conn.execute(
        """SELECT event_id,kc_id FROM cognitive_evidence_log
           WHERE user_id=? AND workspace_id=? AND source_brain='closed_book'
           AND source_ref_id=? AND material_id=? AND event_kind='closed_book_retest'
           AND hint_level>0 AND voided_at IS NULL""",
        (user, workspace, kc, mid),
    ).fetchall()
    for event_id, canonical in markers:
        append_cognitive_evidence(
            conn, user_id=user, workspace_id=workspace,
            event={
                "event_id": scoped_event_id(user, workspace, "retest-retire", (event_id,)),
                "kc_id": canonical, "material_id": mid, "reverses": event_id,
                "source_brain": "closed_book", "event_kind": "undo_reversal", "observed_at": now,
            },
        )


def _materialize_gate(conn, kc_id: str, material_id: str, blocked: bool, now: float) -> None:
    if not kc_id:
        return
    from deeptutor.services.cognition.identity import resolve_or_mint_kc, scope_keys
    from deeptutor.services.cognition.practice import scoped_event_id
    from deeptutor.services.cognition.store import append_cognitive_evidence

    user, workspace = scope_keys(None, None)
    canonical = resolve_or_mint_kc(conn, user_id=user, workspace_id=workspace, label=kc_id)
    append_cognitive_evidence(
        conn,
        user_id=user,
        workspace_id=workspace,
        event={
            "event_id": scoped_event_id(
                user, workspace, "retest-gate", (kc_id, material_id, now, blocked)
            ),
            "kc_id": canonical,
            "source_brain": "closed_book",
            "source_ref_id": kc_id,
            "material_id": material_id,
            "event_kind": "closed_book_retest",
            "is_correct": 1,
            "hint_level": int(blocked),
            "is_closed_book": int(not blocked),
            "observed_at": now,
        },
    )
