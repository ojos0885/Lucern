"""Round 65 P1.2: Pre-Ingestion & Post-Ingestion Card Quality Audit Loop.

Inspired by `maurock/decktor`:
1. Pre-ingestion gate (`audit_card_candidate`): scores drafted cards on atomicity,
   verifiable answer, absence of giveaway boilerplate distractors, and source grounding.
2. Post-ingestion telemetry audit (`list_flagged_bad_cards`): surfaces open appeals,
   high-lapse anomalies (>=70% lapse rate over >=3 reviews), repeated familiar skips,
   and structural card issues, with 1-click suspension (`set_card_suspended`).
"""

from __future__ import annotations

import json
from pathlib import Path
import re
import sqlite3
from typing import Any

from deeptutor.services.storage.sqlite_conn import open_sqlite

_UNVERIFIABLE_ANSWER_RE = re.compile(
    r"^(?:见解析|详见解析|参考答案|略|见上文|无固定答案|自由发挥|see\s+explanation|refer\s+to\s+explanation|answers?\s+vary|n/?a|none|tbd)[。.\s]*$",
    re.I,
)

_GIVEAWAY_DISTRACTOR_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"可无条件忽略该前提直接推广"),
    re.compile(r"仅需满足逆命题即可等价替代"),
    re.compile(r"该约束在边界退化点自动失效"),
    re.compile(r"前提条件在考场里默认都自动满足"),
    re.compile(r"只背诵最终结果.*无需关注"),
    re.compile(r"默认该结论在所有边界与退化情形下无条件成立"),
    re.compile(r"该步推导与板书前提无关"),
    re.compile(r"无需关注推导起点与限制条件"),
    re.compile(r"可直接无条件套用到任意定义域与边界"),
    re.compile(r"unconditionally\s+omit\s+the\s+stated\s+domain", re.I),
    re.compile(r"treat\s+the\s+converse\s+as\s+automatically\s+equivalent", re.I),
    re.compile(r"ignore\s+degenerate\s+boundary", re.I),
    re.compile(r"skip\s+intermediate\s+assumptions\s+and\s+memorize", re.I),
    re.compile(r"assume\s+premises\s+hold\s+automatically", re.I),
)

_SUBQUESTION_MARKER_RE = re.compile(r"(?:^|\s)(?:\([1-9]\)|（[1-9]）|[1-9][.)、]\s)")
_ABSOLUTE_CUE_RE = re.compile(
    r"(?:总是|绝对|一定|全部|从不|无条件|任何情况下都|必然|永远|所有人都|"
    r"\balways\b|\bnever\b|\ball of the above\b|\bunconditionally\b|\bexclusively\b)",
    re.I,
)


_ATOMIC_SPAN_RE = re.compile(
    r"(\$\$[\s\S]*?\$\$|(?<!\\)\$(?!\$)(?:\\.|[^$\\\n])+?\$|`[^`\n]{1,120}`|\*\*[^*\n]{1,120}\*\*)"
)


def tokenize_atomic_markdown_math_spans(text: str) -> list[tuple[str, str]]:
    """Round 69 P0.3 (F2): Parse text left-to-right into atomic `('math'|'code'|'bold'|'text', val)` spans
    so cloze extraction can NEVER slice across `$X$ ... $Y$` boundaries or cut `**bold**` in half."""
    src = text or ""
    spans: list[tuple[str, str]] = []
    pos = 0
    for m in _ATOMIC_SPAN_RE.finditer(src):
        start, end = m.span()
        if start > pos:
            spans.append(("text", src[pos:start]))
        tok = m.group(0)
        if tok.startswith("$"):
            spans.append(("math", tok))
        elif tok.startswith("`"):
            spans.append(("code", tok))
        elif tok.startswith("**"):
            spans.append(("bold", tok))
        else:
            spans.append(("text", tok))
        pos = end
    if pos < len(src):
        spans.append(("text", src[pos:]))
    return spans


def has_unbalanced_math_or_markdown(text: str) -> bool:
    """Return True if `text` has unbalanced `$` / `$$` / `**` delimiters or places `____` inside `$...$`."""
    if not text:
        return False
    # Strip fenced & inline code blocks and escaped currency `\$`
    cleaned = re.sub(r"```[\s\S]*?```", "", text)
    cleaned = re.sub(r"`[^`\n]*`", "", cleaned)
    cleaned = cleaned.replace(r"\$", "")

    if cleaned.count("$$") % 2 != 0:
        return True
    if any("____" in m.group(0) for m in re.finditer(r"\$\$[\s\S]*?\$\$", cleaned)):
        return True
    no_display = re.sub(r"\$\$[\s\S]*?\$\$", "", cleaned)
    if no_display.count("$") % 2 != 0:
        return True
    # `____` inside an actual inline `$...$` span causes KaTeX parse errors and signals cross-math slicing.
    # Use `re.finditer` left-to-right so `____` in prose *between* two valid `$...$` spans is never false-flagged!
    if any("____" in m.group(0) for m in re.finditer(r"\$(?!\$)[^$\n]+\$", no_display)):
        return True
    # Remove valid math spans before checking Markdown `**` balance (since `*` can multiply in math)
    prose_only = re.sub(r"\$(?!\$)[^$\n]*\$", "", no_display)
    if prose_only.count("**") % 2 != 0:
        return True
    return False


def _safe_slice(text: str, limit: int, *, from_end: bool = False) -> str:
    """Slice text without cutting inside an inline `$...$` KaTeX span."""
    s = (text or "").strip()
    if len(s) <= limit:
        return s
    part = s[-limit:].lstrip() if from_end else s[:limit].rstrip()
    # Avoid leaving an unmatched `$` delimiter that breaks inline KaTeX rendering.
    if part.replace(r"\$", "").count("$") % 2 != 0:
        idx = part.find("$") if from_end else part.rfind("$")
        if idx >= 0:
            part = part[idx + 1 :].lstrip() if from_end else part[:idx].rstrip()
    return part


def _format_audit_question_preview(question: str, *, max_len: int = 240) -> str:
    """Build a distinctive preview for quality-audit rows.

    Multi-part reading-comprehension questions often prepend the exact same
    1,000+ character shared passage before the actual question stem at the end.
    A naive ``question[:200]`` prefix makes every row look identical; this helper
    surfaces the differentiating question prompt first while retaining a compact
    material-context cue.
    """
    raw = str(question or "").strip()
    if len(raw) <= max_len:
        return raw

    paragraphs = [re.sub(r"\s+", " ", p).strip() for p in re.split(r"\n\s*\n+", raw) if p.strip()]
    if len(paragraphs) < 2:
        paragraphs = [re.sub(r"\s+", " ", p).strip() for p in raw.splitlines() if p.strip()]

    if len(paragraphs) >= 2 and len(paragraphs[0]) >= 60:
        tail = paragraphs[-1]
        # If the final line is a short directive (e.g., "填入画横线部分最恰当的一项是："),
        # pull in the end of the preceding paragraph so sibling items remain distinct.
        if len(tail) < 28 and len(paragraphs) >= 3:
            prev_tail = _safe_slice(paragraphs[-2], 70, from_end=True)
            tail = f"…{prev_tail} {tail}"
        elif len(tail) < 28:
            prev_tail = _safe_slice(paragraphs[0], 60, from_end=True)
            tail = f"…{prev_tail} {tail}"
        head_cue = _safe_slice(paragraphs[0], 32)
        if len(paragraphs[0]) > 32:
            head_cue = f"{head_cue}…"
        suffix = f" 〔{head_cue}〕"
        budget = max(80, max_len - len(suffix))
        prompt_part = _safe_slice(tail, budget)
        if len(tail) > budget:
            prompt_part = f"{prompt_part}…"
        return f"{prompt_part}{suffix}"

    compact = re.sub(r"\s+", " ", raw)
    head = _safe_slice(compact, 70)
    tail = _safe_slice(compact, max(90, max_len - len(head) - 5), from_end=True)
    return f"{head} … {tail}"


def _compact_norm(text: str) -> str:
    return re.sub(r"[\s`~*_#\[\](){}<>.,;:!?，。；：！？、\"'“”‘’「」《》\-—–/\\]+", "", (text or "").casefold())


def _has_verbatim_span_copy(question: str, source_excerpt: str) -> bool:
    qn = _compact_norm(question)
    sn = _compact_norm(source_excerpt)
    if len(qn) < 18 or len(sn) < 24:
        return False
    has_cjk = bool(re.search(r"[\u4e00-\u9fff]", qn))
    win = 18 if has_cjk else 36
    if len(qn) < win:
        return False
    for start in range(0, len(qn) - win + 1, 3):
        if qn[start : start + win] in sn:
            return True
    return False


def _resolve_mcq_correct_and_distractors(
    options: dict[str, str] | list[str] | None,
    correct_answer: str,
    *,
    subject_id: str = "",
) -> tuple[str, list[str]]:
    a_clean = (correct_answer or "").strip()
    is_chem = (subject_id or "").strip() in {"j_chem", "h_chem"}
    if isinstance(options, dict) and options:
        norm_map = {str(k).strip().upper(): str(v or "").strip() for k, v in options.items() if str(v or "").strip()}
        key = a_clean.upper()
        if key in norm_map:
            correct_val = norm_map[key]
            distractors = [v for k, v in norm_map.items() if k != key]
            return correct_val, distractors
        for k, v in norm_map.items():
            if v == a_clean:
                return v, [ov for ok, ov in norm_map.items() if ok != k]
        if not is_chem:
            fold_hits = [k for k, v in norm_map.items() if v.casefold() == a_clean.casefold()]
            if len(fold_hits) == 1:
                hk = fold_hits[0]
                return norm_map[hk], [ov for ok, ov in norm_map.items() if ok != hk]
    elif isinstance(options, list) and options:
        vals = [str(v or "").strip() for v in options if str(v or "").strip()]
        for idx, v in enumerate(vals):
            if v == a_clean:
                return v, [ov for oi, ov in enumerate(vals) if oi != idx]
        if not is_chem:
            fold_idxs = [idx for idx, v in enumerate(vals) if v.casefold() == a_clean.casefold()]
            if len(fold_idxs) == 1:
                hi = fold_idxs[0]
                return vals[hi], [ov for oi, ov in enumerate(vals) if oi != hi]
    return "", []


def _norm_tokens(text: str) -> set[str]:
    cleaned = re.sub(r"[\$`~*_#\[\](){}<>.,;:!?，。；：！？、\"'“”‘’]", " ", text or "")
    tokens: set[str] = set()
    for word in re.findall(r"[A-Za-z0-9_+-]{2,}|[\u4e00-\u9fff]{2,}", cleaned.casefold()):
        if len(word) <= 4:
            tokens.add(word)
        elif re.match(r"^[\u4e00-\u9fff]+$", word):
            # 2-char CJK bigrams for robust grounding overlap
            for i in range(len(word) - 1):
                tokens.add(word[i : i + 2])
        else:
            tokens.add(word)
    return tokens


def _has_duplicate_options_chem_safe(opt_values: list[str], *, subject_id: str = "") -> bool:
    """Detect duplicate MCQ options while exempting distinct case-sensitive chemical species (CO vs Co)."""
    if len(set(opt_values)) < len(opt_values):
        return True
    if (subject_id or "").strip() in {"j_chem", "h_chem"}:
        return False

    groups: dict[str, list[str]] = {}
    for val in opt_values:
        groups.setdefault(val.casefold(), []).append(val)
    collision_groups = [members for members in groups.values() if len(members) >= 2]
    if not collision_groups:
        return False

    try:
        from .stem_verifiers.chemistry import parse_species
    except Exception:  # noqa: BLE001
        return True

    for members in collision_groups:
        sigs: list[tuple[frozenset[tuple[str, int]], int]] = []
        for m in members:
            parsed = parse_species(m)
            if parsed is None:
                return True
            sigs.append((frozenset(parsed[2].items()), int(parsed[3])))
        if len(set(sigs)) < len(members):
            return True
    return False


def _derive_subject_from_kp(subject_id: str = "", knowledge_point_id: str = "") -> str:
    sid = (subject_id or "").strip()
    if sid:
        return sid
    kp = (knowledge_point_id or "").strip()
    if "." in kp:
        prefix = kp.split(".", 1)[0].strip()
        try:
            from .taxonomy import STEM_SUBJECT_IDS

            if prefix in STEM_SUBJECT_IDS:
                return prefix
        except Exception:  # noqa: BLE001
            pass
    return ""


def audit_card_candidate(
    *,
    question: str,
    correct_answer: str,
    options: dict[str, str] | list[str] | None = None,
    source_excerpt: str = "",
    unseen_transfer: bool = False,
    subject_id: str = "",
    knowledge_point_id: str = "",
) -> dict[str, Any]:
    """Score a candidate flashcard/question with SAQUET item-writing flaw hard blocks (Round 68 P0.2)."""
    eff_subject = _derive_subject_from_kp(subject_id, knowledge_point_id)
    q_text = (question or "").strip()
    a_text = (correct_answer or "").strip()
    src_text = (source_excerpt or "").strip()
    issues: list[str] = []
    score = 100

    if len(q_text) < 6:
        issues.append("empty_question")
        score -= 60

    if not a_text or _UNVERIFIABLE_ANSWER_RE.match(a_text):
        issues.append("empty_or_unverifiable_answer")
        score -= 50

    if has_unbalanced_math_or_markdown(q_text) or has_unbalanced_math_or_markdown(a_text):
        issues.append("unbalanced_math_or_markdown")
        score -= 65

    sub_markers = _SUBQUESTION_MARKER_RE.findall(q_text)
    if len(q_text) > 360 or len(sub_markers) >= 3:
        issues.append("too_long_non_atomic")
        score -= 25

    opt_values: list[str] = []
    if isinstance(options, dict):
        opt_values = [str(v or "").strip() for v in options.values() if str(v or "").strip()]
    elif isinstance(options, list):
        opt_values = [str(v or "").strip() for v in options if str(v or "").strip()]

    is_option_key = bool(re.fullmatch(r"[A-Da-d](?:,[A-Da-d])*", a_text))
    q_norm = _compact_norm(q_text)

    # SAQUET Flaw 1: Answer leaked verbatim in stem (blocks copy-paste / answer-in-stem templates!)
    if a_text and not is_option_key:
        a_norm = _compact_norm(a_text)
        has_cjk_ans = bool(re.search(r"[\u4e00-\u9fff]", a_norm))
        min_leak_len = 3 if has_cjk_ans else 5
        if len(a_norm) >= min_leak_len and a_norm in q_norm:
            issues.append("answer_leaked_in_stem")
            score -= 55

    if opt_values:
        from .answers import check_answer

        entries = options.items() if isinstance(options, dict) else (
            (chr(65 + idx), value) for idx, value in enumerate(options)
        )
        option_map = {str(key).strip().upper(): str(val).strip() for key, val in entries if str(val or "").strip()}
        if len(option_map) < 2 or len(option_map) != len(opt_values) or check_answer(
            {
                "question": q_text,
                "question_type": "multi_choice",
                "options": option_map,
                "correct_answer": a_text,
                "subject_id": eff_subject,
                "knowledge_point_id": knowledge_point_id,
            },
            a_text,
        ) is None:
            issues.append("invalid_choice_answer")
            score -= 50
        for opt in opt_values:
            if any(pat.search(opt) for pat in _GIVEAWAY_DISTRACTOR_PATTERNS):
                issues.append("giveaway_distractor")
                score -= 35
                break
        if _has_duplicate_options_chem_safe(opt_values, subject_id=eff_subject):
            issues.append("duplicate_options")
            score -= 25

        correct_opt, distractors = _resolve_mcq_correct_and_distractors(
            options,
            a_text,
            subject_id=eff_subject,
        )
        if correct_opt and distractors:
            c_norm = _compact_norm(correct_opt)
            min_opt_leak = 6 if re.search(r"[\u4e00-\u9fff]", c_norm) else 12
            if len(c_norm) >= min_opt_leak and c_norm in q_norm and "answer_leaked_in_stem" not in issues:
                issues.append("answer_leaked_in_stem")
                score -= 55

            # SAQUET Flaw 2: Length cue bias (correct option >= 2.2x mean distractor length)
            mean_d_len = sum(len(d) for d in distractors) / max(1, len(distractors))
            if len(correct_opt) >= 12 and mean_d_len > 0 and len(correct_opt) >= 2.2 * mean_d_len:
                issues.append("length_cue_bias")
                score -= 35

            # SAQUET Flaw 3: Absolute-term giveaway distractors (>=2 distractors use absolutes, correct does not)
            if len(distractors) >= 2:
                abs_d_count = sum(1 for d in distractors if _ABSOLUTE_CUE_RE.search(d))
                if abs_d_count >= 2 and not _ABSOLUTE_CUE_RE.search(correct_opt):
                    issues.append("absolute_term_distractor")
                    score -= 35

    # SAQUET Flaw 4: Verbatim copy cloze on unseen transfer items
    if unseen_transfer and src_text and _has_verbatim_span_copy(q_text, src_text):
        issues.append("verbatim_copy_cloze")
        score -= 40

    if len(src_text) >= 30 and len(a_text) >= 4 and not is_option_key:
        ans_toks = _norm_tokens(a_text)
        ref_toks = _norm_tokens(src_text) | _norm_tokens(q_text)
        if ans_toks and not (ans_toks & ref_toks):
            issues.append("weak_source_grounding")
            score -= 20

    score = max(0, min(100, score))
    hard_blocks = {
        "empty_question",
        "empty_or_unverifiable_answer",
        "unbalanced_math_or_markdown",
        "invalid_choice_answer",
        "duplicate_options",
        "giveaway_distractor",
        "answer_leaked_in_stem",
        "length_cue_bias",
        "absolute_term_distractor",
        "verbatim_copy_cloze",
    }
    passed = score >= 60 and not (hard_blocks & set(issues))
    return {
        "passed": passed,
        "score": score,
        "issues": issues,
    }


async def audit_and_rewrite_question_with_llm(
    item: dict[str, Any],
    *,
    source_excerpt: str = "",
    unseen_transfer: bool = False,
    language: str = "zh",
    subject_id: str = "",
    knowledge_point_id: str = "",
) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    """Round 68 P0.2 (Q5): Audit an LLM-generated item; on SAQUET flaw, auto-rewrite ONCE with defect codes."""
    from .closed_loop_engine import _call_llm_json

    eff_kp = str(knowledge_point_id or item.get("knowledge_point_id") or item.get("kc_id") or "").strip()
    eff_subj = _derive_subject_from_kp(str(subject_id or item.get("subject_id") or ""), eff_kp)
    q = str(item.get("question") or "").strip()
    a = str(item.get("expected_answer") or item.get("correct_answer") or "").strip()
    opts = item.get("options") if isinstance(item.get("options"), (dict, list)) else None
    audit = audit_card_candidate(
        question=q,
        correct_answer=a,
        options=opts,
        source_excerpt=source_excerpt,
        unseen_transfer=unseen_transfer,
        subject_id=eff_subj,
        knowledge_point_id=eff_kp,
    )
    if audit["passed"]:
        return (item, {**audit, "rewritten": False})

    is_zh = str(language or "zh").lower().startswith("zh")
    sys_prompt = (
        "你是教育测量学命题质检专家（SAQUET 命题缺陷修复）。"
        "原题未通过质检，请根据具体缺陷代码重写为高质量、无线索泄露的题目："
        "- answer_leaked_in_stem: 题干严禁出现标准答案原文；"
        "- length_cue_bias: 选项长度必须均衡，正确项不得明显长于干扰项；"
        "- absolute_term_distractor: 禁止用“总是/绝对/一定/从不/无条件”等极端词凑干扰项，改用真实易错概念；"
        "- invalid_choice_answer / duplicate_options: 选项须互异，标准答案必须对应真实存在的选项；"
        "- verbatim_copy_cloze: 必须改写为全新案例情境迁移题，禁止照抄原文句子。"
        '仅输出 JSON: {"question":"...","options":{"A":"...","B":"...","C":"...","D":"..."},"expected_answer":"...","explanation":"..."}'
        if is_zh
        else (
            "You are an educational psychometrics specialist (SAQUET item-writing flaw repair). "
            "Rewrite the rejected item to eliminate every listed flaw code: "
            "no answer verbatim in stem, balanced option lengths, plausible misconception distractors (no absolutes), "
            "distinct options with a valid answer key, and a fresh transfer scenario (no verbatim excerpt copying). "
            'Output ONLY JSON: {"question":"...","options":{"A":"...","B":"...","C":"...","D":"..."},"expected_answer":"...","explanation":"..."}'
        )
    )
    user_prompt = json.dumps(
        {
            "flaw_codes": audit["issues"],
            "original_item": {
                "question": q,
                "options": opts or {},
                "expected_answer": a,
                "explanation": str(item.get("explanation") or ""),
            },
            "source_excerpt": (source_excerpt or "")[:400],
            "unseen_transfer": unseen_transfer,
        },
        ensure_ascii=False,
    )
    rewritten_raw = await _call_llm_json(
        sys_prompt,
        user_prompt,
        timeout_sec=12.0,
    )
    if not isinstance(rewritten_raw, dict):
        return (None, {**audit, "rewritten": False, "retry_failed": True})

    new_item = {
        **item,
        "question": str(rewritten_raw.get("question") or "").strip(),
        "expected_answer": str(rewritten_raw.get("expected_answer") or rewritten_raw.get("correct_answer") or "").strip(),
        "explanation": str(rewritten_raw.get("explanation") or item.get("explanation") or "").strip(),
    }
    if isinstance(rewritten_raw.get("options"), dict) and rewritten_raw["options"]:
        new_item["options"] = {str(k).strip(): str(v).strip() for k, v in rewritten_raw["options"].items() if str(v).strip()}
    if "correct_answer" in item:
        new_item["correct_answer"] = new_item["expected_answer"]

    audit2 = audit_card_candidate(
        question=new_item["question"],
        correct_answer=new_item["expected_answer"],
        options=new_item.get("options"),
        source_excerpt=source_excerpt,
        unseen_transfer=unseen_transfer,
        subject_id=eff_subj,
        knowledge_point_id=eff_kp,
    )
    if audit2["passed"]:
        return (new_item, {**audit2, "rewritten": True, "repaired_from": audit["issues"]})
    return (None, {**audit2, "rewritten": True, "retry_failed": True})


def list_flagged_bad_cards(
    db_path: Path,
    *,
    limit: int = 15,
    include_suspended: bool = True,
    allowed_material_ids: set[str] | None = None,
) -> dict[str, Any]:
    """Post-ingestion quality audit surfacing anomalies, appeals, and weak cards."""
    from .storage import initialize_practice

    if not db_path.exists():
        return {
            "items": [],
            "flagged_count": 0,
            "suspended_count": 0,
            "total_audited": 0,
        }

    flagged: list[dict[str, Any]] = []
    suspended_count = 0
    total_audited = 0

    with open_sqlite(db_path, timeout=8) as conn:
        conn.row_factory = sqlite3.Row
        initialize_practice(conn)

        from deeptutor.multi_user.learning_access import notebook_entry_acl_sql
        from .learner_model import exclude_paper_fsrs_entry_sql

        acl_sql, acl_params = notebook_entry_acl_sql(allowed_material_ids, alias="n")
        paper_guard = exclude_paper_fsrs_entry_sql(conn, alias="n")

        rows = conn.execute(
            f"""
            SELECT n.id, n.question, n.correct_answer, n.options_json,
                   n.knowledge_point_id, n.section_title, n.material_title,
                   COALESCE(n.material_id, '') AS material_id,
                   COALESCE(r.review_count, 0) AS review_count,
                   COALESCE(r.lapses, 0) AS lapses,
                   COALESCE(r.suspended, 0) AS suspended
            FROM notebook_entries n
            LEFT JOIN sessions s ON s.id = n.session_id
            LEFT JOIN practice_review_state r ON r.entry_id = n.id
            WHERE (n.session_id IS NULL OR s.deleted_at IS NULL)
              AND {paper_guard}
              {acl_sql}
            ORDER BY n.id DESC
            LIMIT 400
            """,  # nosec B608 - placeholders only; values bound
            acl_params,
        ).fetchall()
        total_audited = len(rows)

        appeal_counts: dict[int, int] = {}
        for arow in conn.execute(
            "SELECT entry_id, COUNT(*) AS cnt FROM practice_appeals WHERE status='open' GROUP BY entry_id"
        ).fetchall():
            appeal_counts[int(arow["entry_id"])] = int(arow["cnt"])

        skip_counts: dict[int, int] = {}
        for erow in conn.execute(
            """
            SELECT entry_id, outcome_json
            FROM practice_review_events
            WHERE undone_at IS NULL
            """
        ).fetchall():
            try:
                out = json.loads(erow["outcome_json"] or "{}")
            except (TypeError, ValueError):
                continue
            if out.get("self_report"):
                eid = int(erow["entry_id"])
                skip_counts[eid] = skip_counts.get(eid, 0) + 1

        for row in rows:
            eid = int(row["id"])
            is_suspended = bool(row["suspended"])
            if is_suspended:
                suspended_count += 1
            if is_suspended and not include_suspended:
                continue

            try:
                opts = json.loads(row["options_json"] or "{}")
            except (TypeError, ValueError):
                opts = {}

            kp_raw = str(row["knowledge_point_id"] or "").strip()
            subj_derived = _derive_subject_from_kp("", kp_raw)
            cand = audit_card_candidate(
                question=str(row["question"] or ""),
                correct_answer=str(row["correct_answer"] or ""),
                options=opts if isinstance(opts, (dict, list)) else None,
                subject_id=subj_derived,
                knowledge_point_id=kp_raw,
            )
            issues = list(cand["issues"])
            review_count = int(row["review_count"] or 0)
            lapses = int(row["lapses"] or 0)
            lapse_rate = (lapses / review_count) if review_count > 0 else 0.0
            open_appeals = appeal_counts.get(eid, 0)
            familiar_skips = skip_counts.get(eid, 0)

            if open_appeals >= 1:
                issues.append("open_appeal")
            if review_count >= 3 and lapse_rate >= 0.70:
                issues.append("high_lapse_rate")
            if familiar_skips >= 2:
                issues.append("repeated_familiar_skip")

            if not issues and not is_suspended:
                continue

            high_triggers = {
                "open_appeal",
                "high_lapse_rate",
                "giveaway_distractor",
                "empty_or_unverifiable_answer",
                "empty_question",
            }
            severity = "high" if (high_triggers & set(issues)) else "medium"
            flagged.append(
                {
                    "entry_id": eid,
                    "question": _format_audit_question_preview(str(row["question"] or ""), max_len=240),
                    "correct_answer": str(row["correct_answer"] or "").strip()[:120],
                    "knowledge_point_id": str(row["knowledge_point_id"] or row["section_title"] or "").strip(),
                    "review_count": review_count,
                    "lapses": lapses,
                    "lapse_rate_pct": round(lapse_rate * 100.0, 1),
                    "open_appeals": open_appeals,
                    "familiar_skips": familiar_skips,
                    "suspended": is_suspended,
                    "quality_score": int(cand["score"]),
                    "issues": list(dict.fromkeys(issues)),
                    "severity": severity,
                }
            )

    flagged.sort(
        key=lambda item: (
            1 if item["suspended"] else 0,
            0 if item["severity"] == "high" else 1,
            -item["open_appeals"],
            -item["lapse_rate_pct"],
            item["quality_score"],
        )
    )
    cap = max(1, min(50, int(limit)))
    return {
        "items": flagged[:cap],
        "flagged_count": len(flagged),
        "suspended_count": suspended_count,
        "total_audited": total_audited,
    }


def set_card_suspended(
    db_path: Path,
    entry_id: int,
    *,
    suspended: bool = True,
) -> dict[str, Any]:
    """Suspend or unsuspend a card from the active FSRS review queue."""
    import time

    from .storage import initialize_practice

    now = time.time()
    flag = 1 if suspended else 0
    with open_sqlite(db_path, timeout=8) as conn:
        conn.row_factory = sqlite3.Row
        initialize_practice(conn)
        exists = conn.execute(
            "SELECT id FROM notebook_entries WHERE id = ?", (int(entry_id),)
        ).fetchone()
        if exists is None:
            raise KeyError("Question not found")
        conn.execute(
            """
            INSERT INTO practice_review_state(
                entry_id, is_mistake, first_wrong_at, due_at, interval_days,
                ease, streak, lapses, review_count, last_review_at, version, suspended
            ) VALUES (?, 0, ?, ?, 1.0, 2.5, 0, 0, 0, NULL, 1, ?)
            ON CONFLICT(entry_id) DO UPDATE SET
                suspended = excluded.suspended,
                version = practice_review_state.version + 1
            """,
            (int(entry_id), now, now + 86400.0, flag),
        )
        conn.commit()
    return {"entry_id": int(entry_id), "suspended": bool(suspended)}
