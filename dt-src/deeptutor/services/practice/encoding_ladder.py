"""Round 66 P1.2: First-Time Encoding Worked-Example Fading Ladder (Q15) &
Skippable Post-Import 3-Minute 5-Question Cold-Start Diagnostic (Q16).

Core guarantees:
1. Worked-Example Fading Ladder (`completion + self-explanation -> independent`):
   - Step 1 (`completion`): worked setup with the critical pivot step blanked out +
     1-sentence self-explanation rubric check.
   - Step 2 (`independent`): unseen isomorphic problem without worked setup.
   - Unified server grading (`grade_recall`) drives every stage transition:
     passing Step 1 unlocks Step 2; failing Step 2 steps back down (`fallback_count += 1`)
     to Step 1 with a targeted remedial scaffold; passing Step 2 persists verified
     FSRS + BKT evidence.
2. Post-Import Cold-Start Diagnostic:
   - Extracts up to 5 source-grounded questions spanning units of a `ReadingStore`
     material, auditing every single item with `audit_card_candidate`.
   - 1-click skippable (`status = "skipped"`).
   - Graded strictly via `grade_recall`: initializes `kc_registry.initial_prior`
     (`0.60` on hit, `0.15` on miss — NEVER marking a KC `"mastered"` upfront!)
     and creates initial FSRS cards due in `2d` (hit) or `now` (miss), returning
     a Day-1 personal KC mastery map immediately.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from contextlib import closing
import hashlib
import json
import logging
import math
from pathlib import Path
import re
import sqlite3
import time
from typing import Any, Literal
import uuid

from deeptutor.learning.pending import (
    _STEM_SUBJECT_IDS,
    call_with_supported_kwargs,
    derive_subject_id,
    is_chem_subject,
)
from deeptutor.services.storage.sqlite_conn import open_sqlite

from .card_quality import audit_card_candidate
from .grading import grade_recall
from .learner_model import (
    compute_kc_mastery_states,
    ensure_kc_registry_table,
    resolve_canonical_kc_id,
)
from .scheduler import DAY
from .storage import ReviewConflict

logger = logging.getLogger(__name__)

DIAG_PRIOR_HIT = 0.60
DIAG_PRIOR_MISS = 0.15


def ensure_encoding_ladder_tables(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS practice_encoding_ladders (
            ladder_id TEXT PRIMARY KEY,
            session_id TEXT NOT NULL DEFAULT '',
            turn_id TEXT NOT NULL DEFAULT '',
            path_id TEXT NOT NULL DEFAULT '',
            material_id TEXT NOT NULL DEFAULT '',
            kc_id TEXT NOT NULL DEFAULT '',
            kc_label TEXT NOT NULL DEFAULT '',
            stage TEXT NOT NULL DEFAULT 'completion',
            completion_prompt TEXT NOT NULL,
            completion_expected TEXT NOT NULL,
            completion_hint TEXT NOT NULL DEFAULT '',
            self_explain_prompt TEXT NOT NULL,
            self_explain_expected TEXT NOT NULL,
            independent_prompt TEXT NOT NULL,
            independent_expected TEXT NOT NULL,
            independent_hint TEXT NOT NULL DEFAULT '',
            completion_passed INTEGER NOT NULL DEFAULT 0,
            self_explain_passed INTEGER NOT NULL DEFAULT 0,
            independent_passed INTEGER NOT NULL DEFAULT 0,
            fallback_count INTEGER NOT NULL DEFAULT 0,
            committed_entry_id INTEGER,
            created_at REAL NOT NULL,
            updated_at REAL NOT NULL,
            submission_receipt TEXT NOT NULL DEFAULT '',
            assessment_modality TEXT NOT NULL DEFAULT '',
            worked_example_json TEXT NOT NULL DEFAULT '[]',
            atlas_kc_id TEXT NOT NULL DEFAULT '',
            verifier_plugin TEXT NOT NULL DEFAULT ''
        );

        CREATE TABLE IF NOT EXISTS practice_cold_start_diagnostics (
            material_id TEXT PRIMARY KEY,
            material_title TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'ready',
            questions_json TEXT NOT NULL DEFAULT '[]',
            results_json TEXT NOT NULL DEFAULT '[]',
            created_at REAL NOT NULL,
            completed_at REAL,
            skipped_at REAL
        );
        """
    )
    columns = {col[1] for col in conn.execute("PRAGMA table_info(practice_encoding_ladders)")}
    for col_name, col_ddl in (
        ("submission_receipt", "TEXT NOT NULL DEFAULT ''"),
        ("assessment_modality", "TEXT NOT NULL DEFAULT ''"),
        ("worked_example_json", "TEXT NOT NULL DEFAULT '[]'"),
        ("atlas_kc_id", "TEXT NOT NULL DEFAULT ''"),
        ("verifier_plugin", "TEXT NOT NULL DEFAULT ''"),
    ):
        if col_name not in columns:
            try:
                conn.execute(f"ALTER TABLE practice_encoding_ladders ADD COLUMN {col_name} {col_ddl}")
            except sqlite3.OperationalError:
                columns = {col[1] for col in conn.execute("PRAGMA table_info(practice_encoding_ladders)")}
                if col_name not in columns:
                    raise


def _extract_topic_label(user_prompt: str, assistant_answer: str, kc_label: str, zh: bool) -> str:
    clean = " ".join((kc_label or "").strip().split())
    if clean:
        return clean[:48]
    combined = f"{user_prompt}\n{assistant_answer}"
    for kw, label_zh, label_en in (
        ("积分", "换元与定积分计算", "Integration & Substitution"),
        ("integral", "换元与定积分计算", "Integration & Substitution"),
        ("导数", "复合函数求导", "Chain Rule & Derivatives"),
        ("derivative", "复合函数求导", "Chain Rule & Derivatives"),
        ("极限", "极限与等价无穷小", "Limits & Continuity"),
        ("limit", "极限与等价无穷小", "Limits & Continuity"),
        ("特征值", "矩阵特征值求解", "Eigenvalues & Matrix Algebra"),
        ("eigen", "矩阵特征值求解", "Eigenvalues & Matrix Algebra"),
        ("概率", "条件概率与贝叶斯公式", "Conditional Probability & Bayes"),
        ("bayes", "条件概率与贝叶斯公式", "Conditional Probability & Bayes"),
    ):
        if kw in combined.casefold():
            return label_zh if zh else label_en
    first_line = " ".join((user_prompt or assistant_answer or "").strip().splitlines()[:1])
    first_line = re.sub(r"[#*_`$>]+", "", first_line).strip()
    if len(first_line) >= 4:
        return first_line[:36]
    return "核心解题步骤迁移" if zh else "Core Problem-Solving Transfer"


_ZH_STOP_TERMS: frozenset[str] = frozenset(
    {
        "我们", "你们", "他们", "这个", "那个", "一种", "一个", "因此", "所以", "因为", "如果", "那么",
        "可以", "需要", "应当", "必须", "通过", "进行", "具有", "属于", "包括", "就是", "以及", "或者",
        "问题", "答案", "解析", "步骤", "例如", "比如", "通常", "一般", "情况", "其中", "核心", "关键",
    }
)
_EN_STOP_TERMS: frozenset[str] = frozenset(
    {
        "this", "that", "these", "those", "with", "from", "into", "when", "where", "which", "while",
        "because", "therefore", "however", "should", "would", "could", "must", "have", "been", "being",
        "their", "there", "about", "under", "between", "through", "example", "answer", "question",
    }
)
# Round 68 P0.2 (Q4): Fixed domain compounds containing 不/无/未/非 that are lexical nouns/terms, NOT clause negation!
_NON_NEGATING_COMPOUNDS: tuple[str, ...] = tuple(
    sorted(
        {
            # Law & Civic
            "不动产", "不法侵害", "不法", "不当得利", "不当", "不作为", "不可抗力", "不特定",
            "不可分割", "不可撤销", "不可抗辩", "不可转让", "不定期", "不确定", "不定时",
            "无因管理", "无权处分", "无权代理", "无过错责任", "无过错", "无民事行为能力",
            "无期徒刑", "无形资产", "未成年人", "未成年", "未遂", "非法人组织", "非法人",
            "非营利", "非物质", "非法", "非公有制", "非诉", "非正常", "非婚生",
            # Medicine & Biology
            "心功能不全", "呼吸不全", "肾功能不全", "肝功能不全", "不全", "不耐受",
            "不稳定型", "不稳定", "不典型", "不规则", "不可逆", "不完全", "不孕",
            "无症状", "无菌", "无创", "无痛", "无氧", "无力", "无尿", "无脉",
            "非甾体", "非特异性", "非典型", "未分化", "未成熟",
            # Politics, History & Economics
            "不平等条约", "不平等", "不结盟", "不干涉", "不平衡", "不充分", "不战而胜",
            "不可再生", "不完全竞争", "无产阶级", "无政府", "无为而治", "非关税",
            "非对称", "非公", "非农", "不确定性",
            # Emphatic affirmative / concessive idioms & definitional clauses
            "毫不动摇", "不可或缺", "不可缺少", "不可替代", "不可避免", "不得不", "不言而喻",
            "不遗余力", "无一例外", "不仅", "不但", "不只", "不断", "不停", "不绝",
            "不难", "不失", "不妨", "不必说", "不论", "无论", "不管", "不是为了", "not only",
            "能够履行而不履行", "能履行而不履行", "能为而不为", "不履行义务",
            # Chemistry non-negating lexical compounds (keep 不饱和 / 不溶 unmasked!)
            "无色", "无味", "无毒", "无水", "无臭", "无害",
            "非金属", "非电解质", "非晶体", "非纯净物",
            # General / legal non-negating verbs & nouns containing 没 / 别
            "浸没", "淹没", "沉没", "埋没", "出没", "没收", "覆没", "湮没",
            "分别", "鉴别", "区别", "辨别", "判别", "识别", "特别", "个别",
            "类别", "组别", "差别", "性别", "级别", "离别", "告别", "别人", "别的", "别处",
            # STEM & CS
            "不定积分", "不定式", "不等式", "无穷小", "无穷大", "无穷", "不可导",
            "不连续", "无解", "无向图", "无锁", "无损", "无界", "非零", "非负",
            "非线性", "非递归", "非阻塞", "非空", "未定义", "未知数",
        },
        key=len,
        reverse=True,
    )
)

_PREDICATE_NEG_ZH_RE = re.compile(
    r"(?:不得|不能|不可|不应|不须|不需|不必|不会|不是|不属(?:于)?|不构成|不成立|不允许|不适用|不需要|不应当|不必须|"
    r"不影响|不承担|不享有|不具有|不包括|不存在|不发生|不引起|不产生|不导致|不行使|不履行|不支付|不办理|不登记|不交付|"
    r"未经|未达|未满|未(?:明显)?超过|未形成|未完成|未履行|未取得|未满足|未构成|未办理|未登记|未交付|未支付|"
    r"无须|无需|无法|无效|没有(?:超过|完成|登记|交付|构成|形成|取得|支付|发生|承担|履行)?|"
    r"禁止|禁用|严禁|忌用|禁忌|免于|排除|并非|绝非|而非)"
)
_PREDICATE_NEG_EN_RE = re.compile(
    r"\b(?:not|never|no|without|cannot|can't|won't|don't|doesn't|didn't|shouldn't|mustn't|forbidden|prohibited|contraindicated)\b",
    re.I,
)
_POLARITY_CONFLICT_PAIRS: tuple[tuple[re.Pattern[str], re.Pattern[str]], ...] = (
    (re.compile(r"善意|不知情"), re.compile(r"恶意|明知")),
    (re.compile(r"合理价格|有偿|对价"), re.compile(r"无偿|免费|赠与|零对价")),
    (re.compile(r"禁止|禁用|严禁|忌用|禁忌|不得使用"), re.compile(r"首选|常规适用|推荐用于|适用于")),
    (re.compile(r"必须|应当|须(?:为|以|经|完成)?|需要"), re.compile(r"无需|无须|不必|不需要|免于|可不")),
    (re.compile(r"直接|立即|优先"), re.compile(r"延迟|延后|最后才")),
)
_ZH_PREDICATE_GLUE_RE = re.compile(
    r"(?:必须|应当|应该|须为|须以|须经|须由|需要|通过|针对|由于|因为|所以|从而|导致|致使|引起|造成|"
    r"属于|属(?:无权|有效)|构成|成立|具备|满足|符合|禁止|禁用|不得|不能|可以|已经|完成|支付|发生|进行|超过|达到|"
    r"产生|形成|具有|体现|要求|限制|保证|确保|保护|抑制|阻断|促进|降低|提高|减少|增加|使得|或者|否则|同时|前提|"
    r"在于|无需|无须|并非|不是|没有|未明显|诱发|防止|避免|推翻|确立|标志着|实行|转化为|原则上|引发|进展|促成|"
    r"吸取|推行|奉行|倡导|开启|是指|指管理人|坚持|鼓励|支持|引导|存在|虽无|以防|以免|仍属|可免除|不影)"
)
_EN_PREDICATE_GLUE_RE = re.compile(
    r"\b(?:is|are|was|were|be|must|should|can|cannot|requires?|causes?|prevents?|leads?|results?|because|therefore|while|when|if|that|which|by|through|without|unless|only)\b",
    re.I,
)


def _clean_source_sentences(raw_text: str) -> list[str]:
    from deeptutor.utils.latex.text_safe import (
        collapse_display_math,
        split_sentences_math_safe,
        sub_outside_math,
    )

    cleaned = re.sub(r"```.*?```", " ", raw_text or "", flags=re.DOTALL)
    cleaned = collapse_display_math(cleaned)
    cleaned = sub_outside_math(r"[#>*]+", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if not cleaned:
        return []
    parts = split_sentences_math_safe(cleaned, min_len=8, split_pattern=r"(?<=[。！？.!?;；])\s*|\n+")
    out: list[str] = []
    for p in parts:
        s = p.strip(" -•\t\r\n")
        s = re.sub(r"^(?:\d+[.)、:：]|\(\d+\)|[①②③④⑤])\s*", "", s).strip()
        if len(s) >= 8 and s not in out:
            out.append(s)
    return out


def _pick_salient_term(sentence: str, *, exclude: set[str], zh: bool) -> str:
    # Mask math spans so we NEVER select a LaTeX command name (e.g. `frac`, `sin`) as a prose cloze blank!
    from deeptutor.utils.latex.text_safe import sub_outside_math

    prose_only = re.sub(
        r"\$\$[\s\S]+?\$\$|\\\[[\s\S]+?\\\]|\\\([\s\S]+?\\\)|(?<!\\)\$(?!\$)(?:\\.|[^$\\\n])+?\$",
        " ",
        sentence or "",
    )
    # 1. Explicit highlighted or quoted domain concepts (strictly outside math)
    for pat in (
        r"「([^「」]{2,18})」",
        r"“([^“”]{2,18})”",
        r"\*\*([^*]{2,24})\*\*",
        r"`([^`]{2,24})`",
    ):
        for m in re.finditer(pat, prose_only):
            cand = m.group(1).strip()
            if cand and "$" not in cand and "\\" not in cand and cand.casefold() not in exclude and cand not in _ZH_STOP_TERMS and cand.casefold() not in _EN_STOP_TERMS:
                return cand

    if zh and re.search(r"[\u4e00-\u9fff]", prose_only):
        # Extract CJK technical phrases around definitional/causal cues first
        cue_m = re.search(
            r"(?:称为|定义为|取决于|前提是|核心在于|关键在于|基于|满足|构成|遵循)\s*([\u4e00-\u9fffA-Za-z0-9\-]{2,12})",
            prose_only,
        )
        if cue_m:
            cand = cue_m.group(1).strip("的了和与及")
            if len(cand) >= 2 and cand.casefold() not in exclude and cand not in _ZH_STOP_TERMS:
                return cand
        chunks = re.findall(r"[\u4e00-\u9fff]{2,8}|[A-Za-z][A-Za-z0-9_\-]{2,18}", prose_only)
        for ch in chunks:
            cand = re.sub(r"^(?:在|当|若|由|对|把|将|是|为|与|和|及|或)+", "", ch)
            cand = re.sub(r"(?:的|地|得|了|着|过|时|中|上|下|内|外)$", "", cand)
            if 2 <= len(cand) <= 10 and cand not in _ZH_STOP_TERMS and cand.casefold() not in exclude:
                return cand
    else:
        words = re.findall(r"[A-Za-z][A-Za-z0-9\-]{3,22}", prose_only)
        for w in words:
            if w.casefold() not in _EN_STOP_TERMS and w.casefold() not in exclude:
                return w
    _ = sub_outside_math
    return ""


def build_key_point_checklist(
    expected: str,
    explanation: str = "",
    *,
    max_items: int = 4,
    zh: bool = True,
) -> list[str]:
    """Extract a 2-4 item atomic key-point rubric checklist for conceptual / humanities / law / medical items."""
    from deeptutor.utils.latex.text_safe import split_sentences_math_safe, truncate_math_safe

    primary = (expected or "").strip()
    secondary = (explanation or "").strip()
    raw_pool = primary if len(primary) >= 12 else f"{primary}；{secondary}".strip("； ")
    if not raw_pool:
        return []

    raw_clauses = split_sentences_math_safe(
        raw_pool,
        min_len=4 if zh else 8,
        split_pattern=r"[；;\n]+|(?:\s*(?:(?:\(\d+\))|(?:[①②③④⑤])|(?:\d+[.)、]))\s*)|(?<=。)\s*",
    )
    items: list[str] = []
    for cl in raw_clauses:
        s = " ".join(cl.strip(" ，,。.；;：:-•").split())
        if len(s) >= (4 if zh else 8) and s not in items:
            items.append(truncate_math_safe(s, 110, suffix=""))
        if len(items) >= max_items:
            break

    # If still a single dense sentence, split on conditional/conjunctive hinge so checklist has >= 2 atomic points
    if len(items) == 1:
        single = items[0]
        sub_parts = split_sentences_math_safe(
            single,
            min_len=4 if zh else 8,
            split_pattern=r"(?:，且|，同时|，并|，而|，否则|，但|,\s*and\s+|,\s*while\s+|,\s*otherwise\s+|;\s*)",
        )
        refined = [p.strip(" ，,。.") for p in sub_parts if len(p.strip(" ，,。.")) >= (4 if zh else 8)]
        if len(refined) >= 2:
            items = refined[:max_items]

    return items[:max_items]


def _mask_non_negating_compounds(text: str) -> str:
    out = (text or "").casefold()
    for cmp_word in _NON_NEGATING_COMPOUNDS:
        if cmp_word in out:
            if cmp_word.isascii():
                out = re.sub(rf"\b{re.escape(cmp_word)}\b", " ", out)
            else:
                out = out.replace(cmp_word, " ")
    return out


def _clause_has_negation(text: str) -> bool:
    masked = _mask_non_negating_compounds(text)
    if _PREDICATE_NEG_ZH_RE.search(masked) or _PREDICATE_NEG_EN_RE.search(masked):
        return True
    # Catch standalone Chinese negation before a verb/adjective (e.g., "不成立", "不合理", "不必要") after compounds are masked
    if re.search(r"(?:不|未|无|非)[\u4e00-\u9fff]{1,3}", masked):
        return True
    return False


def _has_polarity_conflict(criterion: str, answer: str) -> bool:
    """Clause-level, compound-aware polarity conflict detector (Round 68 P0.2 · Q4)."""
    # 1. Explicit domain antonym conflict (e.g. 善意 vs 恶意, 合理价格 vs 无偿, 禁用 vs 首选)
    for pos_re, neg_re in _POLARITY_CONFLICT_PAIRS:
        c_pos, c_neg = bool(pos_re.search(criterion)), bool(neg_re.search(criterion))
        a_pos, a_neg = bool(pos_re.search(answer)), bool(neg_re.search(answer))
        if (c_pos and not c_neg and a_neg and not a_pos) or (c_neg and not c_pos and a_pos and not a_neg):
            return True

    # 2. Predicate negation mismatch after masking fixed Chinese domain compounds
    return _clause_has_negation(criterion) != _clause_has_negation(answer)


def _split_answer_clauses(answer: str) -> list[str]:
    parts = re.split(r"[。！？!?；;，,\n]+", answer or "")
    clauses = [p.strip() for p in parts if len(p.strip()) >= 2]
    return clauses or ([answer.strip()] if (answer or "").strip() else [])


def _is_keyword_salad(answer: str, *, zh: bool) -> bool:
    """Block bare keyword-dump gaming ('善意 合理价格 转让 登记 交付 受让人') lacking relational/predicate coherence."""
    ans = " ".join((answer or "").strip().split())
    if not ans:
        return False

    has_cjk = bool(re.search(r"[\u4e00-\u9fff]", ans))
    if has_cjk:
        # Split on whitespace / enumeration separators
        segs = [s.strip() for s in re.split(r"[\s、，,;/|]+", ans) if s.strip()]
        pred_hits = _ZH_PREDICATE_GLUE_RE.findall(ans)
        has_sentence_punct = bool(re.search(r"[，。；！？]", ans))
        # Case A: Space-separated CJK fragments (>= 3 chunks) with zero sentence punctuation and no real clause predicates
        space_segs = [s for s in ans.split(" ") if s]
        if len(space_segs) >= 3 and not has_sentence_punct and len(pred_hits) <= 1:
            return True
        # Case B: Enumeration list (顿号/逗号/斜杠) of bare noun phrases with zero sentence predicates
        if len(segs) >= 3 and len(pred_hits) == 0 and all(len(s) <= 8 for s in segs):
            return True
        # Case C: Concatenated short keyword dump without ANY predicate glue on a long multi-point answer
        if len(ans) >= 12 and len(pred_hits) == 0 and not re.search(r"[。！？]", ans):
            return True
        return False

    # English / Latin prose coherence check
    words = re.findall(r"[A-Za-z]+", ans)
    if len(words) >= 4 and not _EN_PREDICATE_GLUE_RE.search(ans):
        return True
    return False


_CHEM_TOKEN_RE = re.compile(
    r"(?<![A-Za-z])(?:pH|(?:[A-Z][a-z]?\d*|\([A-Za-z0-9]+\)\d*)+(?:\^\{?\d*[+-]\}?|[2-6]?[+-])?)(?![A-Za-z0-9])"
)
_EN_2LETTER_CHEM_STOPWORDS: frozenset[str] = frozenset(
    {
        "In",
        "No",
        "He",
        "At",
        "As",
        "Am",
        "Be",
        "IS",
        "OF",
        "ON",
        "IF",
        "UP",
        "US",
        "SO",
        "IT",
        "TO",
        "OR",
        "AN",
        "BY",
        "DO",
        "GO",
        "ME",
        "MY",
        "WE",
        "OK",
        "ID",
    }
)


def _extract_chem_tokens(text: str) -> list[str]:
    """Extract case-sensitive chemical tokens before casefolding."""
    raw = str(text or "")
    if not raw:
        return []
    from .stem_verifiers.chemistry import parse_species

    has_cjk = bool(re.search(r"[\u4e00-\u9fff]", raw))
    out: list[str] = []
    for match in _CHEM_TOKEN_RE.finditer(raw):
        tok = match.group(0)
        if len(tok) < 2:
            continue
        if not has_cjk and tok in _EN_2LETTER_CHEM_STOPWORDS:
            continue
        if tok == "pH" or parse_species(tok) is not None:
            out.append(tok)
    return out


def _concept_tokens(text: str) -> set[str]:
    raw = str(text or "")
    toks: set[str] = set()
    chem_toks = _extract_chem_tokens(raw)
    masked = raw
    for ctok in sorted(set(chem_toks), key=len, reverse=True):
        toks.add(ctok)
        masked = masked.replace(ctok, " ")

    cleaned = re.sub(r"[\$`~*_#\[\](){}<>.,;:!?，。；：！？、\"'“”‘’]", " ", masked.casefold())
    for token in re.findall(r"[a-z0-9]{3,}|[\u4e00-\u9fff]{2,}", cleaned):
        if re.fullmatch(r"[\u4e00-\u9fff]+", token):
            if len(token) == 2 and token not in _ZH_STOP_TERMS:
                toks.add(token)
            else:
                for idx in range(len(token) - 1):
                    bg = token[idx : idx + 2]
                    if bg not in _ZH_STOP_TERMS:
                        toks.add(bg)
        elif token not in _EN_STOP_TERMS:
            toks.add(token)
    return toks


def compute_rubric_passed(
    scores: Sequence[int | float | bool],
    required: Sequence[bool] | None = None,
    *,
    keyword_salad: bool = False,
) -> bool:
    """Deterministically compute L5 `concept_rubric` pass verdict from per-criterion scores."""
    if keyword_salad or not scores:
        return False
    total = len(scores)
    hits = sum(1 for s in scores if bool(s))
    if required is not None:
        req_flags = [bool(required[i]) if i < len(required) else False for i in range(total)]
        if any(req_flags):
            return all(bool(scores[i]) for i, req in enumerate(req_flags) if req)
        return hits >= max(1, math.ceil(total * 0.67))
    numeric_scores = [
        (1.0 if s else 0.0) if isinstance(s, bool) else float(s) for s in scores
    ]
    score_ratio = sum(numeric_scores) / total
    return score_ratio >= 0.80 and hits == total


def _resolve_rubric_items_and_required(
    *,
    checklist: Sequence[str] | None,
    concept_rubric: Sequence[Mapping[str, Any]] | None,
    required_flags: Sequence[bool] | None,
    expected: str,
    explanation: str,
    zh: bool,
) -> tuple[list[str], list[bool] | None]:
    items: list[str] = []
    derived_required: list[bool] | None = (
        [bool(r) for r in required_flags] if required_flags is not None else None
    )
    if checklist:
        items = [str(x).strip() for x in checklist if str(x).strip()]
    elif concept_rubric:
        rubric_req: list[bool] = []
        for row in concept_rubric:
            crit = str(
                row.get("criterion")
                or row.get("prompt_zh")
                or row.get("label")
                or row.get("text")
                or ""
            ).strip()
            if crit:
                items.append(crit)
                rubric_req.append(bool(row.get("required", True)))
        if derived_required is None and items:
            derived_required = rubric_req
    if not items:
        items = build_key_point_checklist(expected, explanation, zh=zh)
    if not items and (expected or "").strip():
        items = [(expected or "").strip()[:110]]
    if derived_required is None and concept_rubric and items:
        derived_required = [
            bool(concept_rubric[i].get("required", True)) if i < len(concept_rubric) else False
            for i in range(len(items))
        ]
    return items, derived_required


def grade_key_point_checklist(
    expected: str,
    user_answer: str,
    *,
    explanation: str = "",
    checklist: list[str] | None = None,
    zh: bool = True,
    required_flags: Sequence[bool] | None = None,
    concept_rubric: Sequence[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Evaluate a prose / humanities / law / medical / CS answer against a 2-4 item key-point checklist.

    Round 68 P0.2 (Q4):
    - Clause-level polarity checking with Chinese fixed-compound whitelist (`不动产`, `不法侵害`, `无因管理`, etc.).
    - Anti-keyword-dump relational coherence gate blocking bare noun-list gaming.
    - Always returns ``grading_tier="llm"`` and ``pending_confirmation=bool(passed)``.
    """
    items, req_flags = _resolve_rubric_items_and_required(
        checklist=checklist,
        concept_rubric=concept_rubric,
        required_flags=required_flags,
        expected=expected,
        explanation=explanation,
        zh=zh,
    )
    ans = " ".join((user_answer or "").strip().split())
    if not items:
        return {
            "passed": False,
            "score_earned": 0.0,
            "score_max": 10.0,
            "score_ratio": 0.0,
            "rubric_items": [],
            "checklist": [],
            "grading_tier": "llm",
            "pending_confirmation": False,
            "keyword_salad_detected": False,
            "feedback": "缺少可核对的关键要点。" if zh else "Missing reference key points.",
        }

    require_coherence = len(items) >= 2 or len((expected or "").strip()) >= 14
    keyword_salad = bool(ans) and require_coherence and _is_keyword_salad(ans, zh=zh)

    per_pts = round(10.0 / len(items), 1)
    ans_toks = _concept_tokens(ans)
    clauses = _split_answer_clauses(ans)
    clause_toks = [(cl, _concept_tokens(cl)) for cl in clauses]
    rubric_rows: list[dict[str, Any]] = []
    hits = 0

    for idx, crit in enumerate(items):
        pts = per_pts if idx < len(items) - 1 else round(10.0 - per_pts * (len(items) - 1), 1)
        crit_toks = _concept_tokens(crit)
        overlap = crit_toks & ans_toks
        coverage = (len(overlap) / max(1, len(crit_toks))) if crit_toks else 0.0
        if _extract_chem_tokens(crit):
            direct_sub = crit in ans if len(crit) >= 2 else False
        else:
            direct_sub = crit.casefold() in ans.casefold() if len(crit) >= 2 else False

        # Pick the clause with highest token overlap against THIS criterion for clause-level polarity checking!
        best_clause = ans
        best_ov = -1
        for cl, ctoks in clause_toks:
            ov = len(crit_toks & ctoks)
            if ov > best_ov:
                best_ov = ov
                best_clause = cl
        # If overlap is spread across two adjacent clauses, check the best clause (fallback to whole ans only if 0 overlap)
        polarity_target = best_clause if best_ov > 0 else ans
        polarity_bad = _has_polarity_conflict(crit, polarity_target)

        hit = (
            bool(ans)
            and not keyword_salad
            and not polarity_bad
            and (direct_sub or coverage >= 0.45 or len(overlap) >= 2)
        )
        if hit:
            hits += 1
        earned = pts if hit else 0.0
        if keyword_salad:
            comment = (
                "检测到仅堆砌零散关键词，请用完整因果/要件逻辑语句作答。"
                if zh
                else "Bare keyword list detected; write coherent relational sentences."
            )
        elif hit:
            comment = "已准确覆盖该要点。" if zh else "Key point covered."
        elif polarity_bad and overlap:
            comment = (
                "该分句的否定/极性方向与采分要件相反。"
                if zh
                else "Clause negation/polarity contradicts the criterion."
            )
        else:
            comment = (
                f"未充分体现关键要素：{crit[:48]}"
                if zh
                else f"Missing key point: {crit[:60]}"
            )
        rubric_rows.append(
            {
                "criterion": crit,
                "points": pts,
                "earned": earned,
                "hit": hit,
                "comment": comment,
            }
        )

    score_max = round(sum(float(r["points"]) for r in rubric_rows), 1) or 10.0
    score_earned = round(sum(float(r["earned"]) for r in rubric_rows), 1)
    score_ratio = round(min(1.0, max(0.0, score_earned / score_max)), 3)
    passed = compute_rubric_passed(
        [bool(r["hit"]) for r in rubric_rows],
        req_flags,
        keyword_salad=keyword_salad,
    )
    missed = [r["criterion"] for r in rubric_rows if not r["hit"]]
    if keyword_salad:
        feedback = (
            "未通过：检测到关键词堆砌而缺少完整要件/逻辑关系表述，请用完整句子重新作答。"
            if zh
            else "Not passed: keyword-dumping detected without coherent relational sentences."
        )
    elif passed:
        feedback = (
            f"关键采分点全部命中（{hits}/{len(items)}），已记入待隔日换问法复核。"
            if zh
            else f"All {hits}/{len(items)} key points hit; scheduled for delayed confirmation."
        )
    else:
        feedback = (
            f"命中 {hits}/{len(items)} 个要点，尚缺：{'；'.join(missed[:2])}"
            if zh
            else f"Hit {hits}/{len(items)} key points; missing: {'; '.join(missed[:2])}"
        )
    return {
        "passed": passed,
        "score_earned": score_earned,
        "score_max": score_max,
        "score_ratio": score_ratio,
        "rubric_items": rubric_rows,
        "checklist": items,
        "grading_tier": "llm",
        "pending_confirmation": bool(passed),
        "keyword_salad_detected": keyword_salad,
        "feedback": feedback,
    }


async def grade_key_point_checklist_async(
    expected: str,
    user_answer: str,
    *,
    question: str = "",
    explanation: str = "",
    checklist: list[str] | None = None,
    zh: bool = True,
    allow_llm: bool = True,
    required_flags: Sequence[bool] | None = None,
    concept_rubric: Sequence[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Round 68 P0.2 (Q4): Online CoT rubric grading (reasoning before score) with deterministic fallback."""
    from .closed_loop_engine import _call_llm_json

    items, req_flags = _resolve_rubric_items_and_required(
        checklist=checklist,
        concept_rubric=concept_rubric,
        required_flags=required_flags,
        expected=expected,
        explanation=explanation,
        zh=zh,
    )
    base = grade_key_point_checklist(
        expected,
        user_answer,
        explanation=explanation,
        checklist=items if items else checklist,
        zh=zh,
        required_flags=req_flags,
        concept_rubric=concept_rubric,
    )
    ans = " ".join((user_answer or "").strip().split())
    if not allow_llm or not ans or base.get("keyword_salad_detected"):
        return base

    items = list(base.get("checklist") or [])
    if not items:
        return base

    sys_prompt = (
        "你是严格的学科阅卷专家。请逐条对照采分要点进行先推理后打分（Chain-of-Thought）："
        "1. 严厉识破零散关键词堆砌（缺少主谓/要件逻辑关系必须判未命中）；"
        "2. 严格区分法律/医学/政治中的固定专有名词（如“不动产”“不法侵害”“无因管理”“非甾体”）与真正的否定反转；"
        "3. 按原文逐字返回每个 criterion，先给简明核对依据 reasoning，再判 hit (true/false)。"
        '仅输出 JSON: {"items":[{"criterion":"...","reasoning":"...","hit":true}]}'
        if zh
        else (
            "You are a strict rubric grader. Repeat each criterion verbatim, then give a brief grading rationale before deciding hit=true/false. "
            "Reject keyword dumping without logical relations and catch polarity reversals. "
            'Output ONLY JSON: {"items":[{"criterion":"...","reasoning":"...","hit":true}]}'
        )
    )
    user_prompt = json.dumps(
        {
            "question": (question or "")[:360],
            "expected": (expected or "")[:400],
            "checklist": items,
            "student_answer": ans[:800],
        },
        ensure_ascii=False,
    )
    parsed = await _call_llm_json(
        sys_prompt,
        user_prompt,
        timeout_sec=11.0,
    )
    if not isinstance(parsed, dict) or not isinstance(parsed.get("items"), list):
        return base

    llm_items = parsed["items"]
    if len(llm_items) != len(items):
        return base
    by_criterion: dict[str, dict[str, Any]] = {}
    expected_items = set(items)
    for row in llm_items:
        if not isinstance(row, dict) or not isinstance(row.get("hit"), bool):
            return base
        criterion = row.get("criterion")
        reason = row.get("reasoning")
        if not isinstance(criterion, str) or not isinstance(reason, str) or not reason.strip():
            return base
        criterion = criterion.strip()
        if criterion not in expected_items or criterion in by_criterion:
            return base
        by_criterion[criterion] = row

    per_pts = round(10.0 / len(items), 1)
    rubric_rows: list[dict[str, Any]] = []
    hits = 0
    for idx, crit in enumerate(items):
        row = by_criterion[crit]
        pts = per_pts if idx < len(items) - 1 else round(10.0 - per_pts * (len(items) - 1), 1)
        hit = row["hit"]
        reason = row["reasoning"].strip()
        if hit:
            hits += 1
        rubric_rows.append(
            {
                "criterion": crit,
                "points": pts,
                "earned": pts if hit else 0.0,
                "hit": hit,
                "reasoning": reason,
                "comment": reason or ("已准确覆盖该要点。" if hit and zh else "Key point evaluated."),
            }
        )
    score_max = round(sum(float(r["points"]) for r in rubric_rows), 1) or 10.0
    score_earned = round(sum(float(r["earned"]) for r in rubric_rows), 1)
    score_ratio = round(min(1.0, max(0.0, score_earned / score_max)), 3)
    # Never trust LLM top-level `passed`; always compute deterministically from scores + required.
    passed = compute_rubric_passed(
        [bool(r["hit"]) for r in rubric_rows],
        req_flags,
        keyword_salad=False,
    )
    missed = [r["criterion"] for r in rubric_rows if not r["hit"]]
    feedback = (
        f"CoT 采分点全部命中（{hits}/{len(items)}），已记入待隔日换问法复核。"
        if passed and zh
        else (
            f"All {hits}/{len(items)} rubric points verified via CoT; pending delayed confirmation."
            if passed
            else (
                f"命中 {hits}/{len(items)} 个采分点，尚缺：{'；'.join(missed[:2])}"
                if zh
                else f"Hit {hits}/{len(items)} rubric points; missing: {'; '.join(missed[:2])}"
            )
        )
    )
    return {
        "passed": passed,
        "score_earned": score_earned,
        "score_max": score_max,
        "score_ratio": score_ratio,
        "rubric_items": rubric_rows,
        "checklist": items,
        "grading_tier": "llm",
        "pending_confirmation": bool(passed),
        "keyword_salad_detected": False,
        "cot_graded": True,
        "feedback": feedback,
    }


def _build_extractive_concept_ladder(
    *,
    user_prompt: str,
    assistant_answer: str,
    topic_label: str,
    zh: bool,
) -> dict[str, str]:
    """Build a domain-faithful 2-step extractive concept/mechanism ladder from the actual turn text."""
    topic_norm = (topic_label or "").strip().casefold()
    raw_sentences = _clean_source_sentences(assistant_answer) + _clean_source_sentences(user_prompt)
    sentences = [
        s
        for s in raw_sentences
        if s.strip()
        and (s.strip().casefold() != topic_norm or len(s.strip()) >= 16)
        and len(re.sub(r"[\s\W_]+", "", s)) >= 6
    ]
    if not sentences:
        base_term = (topic_label or ("核心机制" if zh else "core mechanism")).strip()[:24]
        s1 = (
            f"在分析「{base_term}」时，必须首先核验其适用前提条件与边界约束。"
            if zh
            else f"When applying {base_term}, always verify its prerequisite conditions and boundary constraints."
        )
        s2 = (
            f"若忽略「{base_term}」的适用边界，会导致因果推断失真或结论失效。"
            if zh
            else f"Ignoring boundary constraints of {base_term} invalidates the resulting conclusion."
        )
        sentences = [s1, s2]

    from deeptutor.utils.latex.text_safe import sub_outside_math, truncate_math_safe

    sent_1 = sentences[0]
    used_terms: set[str] = set()
    term_1 = _pick_salient_term(sent_1, exclude=used_terms, zh=zh)
    if not term_1:
        term_1 = truncate_math_safe(topic_label, 12, suffix="").strip() or ("前提条件" if zh else "prerequisite")
    used_terms.add(term_1.casefold())
    masked_1_cand = (
        sub_outside_math(re.escape(term_1), "____", sent_1)
        if term_1 and term_1 in sent_1
        else sent_1
    )
    masked_1 = (
        masked_1_cand
        if masked_1_cand != sent_1 and len(re.sub(r"[_\s\W]+", "", masked_1_cand)) >= 4
        else (
            f"{sent_1}（核心概念：____）"
            if zh
            else f"{sent_1} (key concept: ____)"
        )
    )

    sent_2 = sentences[1] if len(sentences) >= 2 else sentences[0]
    term_2 = _pick_salient_term(sent_2, exclude=used_terms, zh=zh)
    if not term_2:
        checklist = build_key_point_checklist(assistant_answer or sent_1, zh=zh)
        term_2 = checklist[-1] if len(checklist) >= 2 else term_1
    masked_2_cand = (
        sub_outside_math(re.escape(term_2), "____", sent_2)
        if term_2 and term_2 in sent_2 and len(term_2) <= 24
        else sent_2
    )
    masked_2 = (
        masked_2_cand
        if masked_2_cand != sent_2 and len(re.sub(r"[_\s\W]+", "", masked_2_cand)) >= 4
        else (
            f"请完整阐述「{topic_label}」的核心成立要件与因果机制。"
            if zh
            else f"State the core requirements and causal mechanism of {topic_label}."
        )
    )

    if zh:
        return {
            "completion_prompt": f"【关键机制填空 · {topic_label}】请根据上下文因果逻辑补全核心术语/要件：\n{masked_1}",
            "completion_expected": term_1,
            "completion_hint": f"回顾该命题的核心约束对象（提示：与「{truncate_math_safe(sent_1, 24)}」直接相关的关键概念）。",
            "self_explain_prompt": f"用一句话解释：在「{topic_label}」中，为什么这一要件或机制成立？",
            "self_explain_expected": truncate_math_safe(sent_1, 120, suffix=""),
            "independent_prompt": f"【独立迁移核验 · {topic_label}】脱离上一步提示，独立补全或阐述关键判据：\n{masked_2}",
            "independent_expected": term_2,
            "independent_hint": f"请围绕核心要点作答：{truncate_math_safe(sent_2, 48)}",
        }
    return {
        "completion_prompt": f"[Mechanism Cloze · {topic_label}] Fill in the missing key concept or condition:\n{masked_1}",
        "completion_expected": term_1,
        "completion_hint": f"Focus on the governing concept in: {truncate_math_safe(sent_1, 48)}",
        "self_explain_prompt": f"In one sentence, explain why this condition/mechanism holds in {topic_label}.",
        "self_explain_expected": truncate_math_safe(sent_1, 140, suffix=""),
        "independent_prompt": f"[Independent Transfer Check · {topic_label}] Without scaffolds, complete or state the key criterion:\n{masked_2}",
        "independent_expected": term_2,
        "independent_hint": f"Focus on the core mechanism: {truncate_math_safe(sent_2, 60)}",
    }


async def _call_llm_json_safe(sys_prompt: str, usr_prompt: str, timeout_sec: float = 14.0) -> dict[str, Any] | None:
    try:
        from .closed_loop_engine import _call_llm_json

        res = await _call_llm_json(sys_prompt, usr_prompt, timeout_sec=timeout_sec)
        return res if isinstance(res, dict) else None
    except Exception:  # noqa: BLE001
        return None


def _grade_self_explanation_deterministic(
    explanation: str,
    expected_rubric: str,
    *,
    zh: bool,
) -> tuple[bool, str]:
    """Rubric-grade a 1-sentence self-explanation without letting empty/gibberish pass."""
    text = " ".join((explanation or "").strip().split())
    if len(text) < (6 if zh else 12):
        return (
            False,
            "请至少用一句完整的话说明这一步背后的因果依据（而非单个数字或留空）。"
            if zh
            else "Write at least one complete sentence explaining the reasoning behind this step.",
        )
    # Reject pure number or pure symbol answers pretending to be explanations
    if re.fullmatch(r"[\d\s+\-*/=^().xXyYuU]+", text):
        return (
            False,
            "这里需要解释“为什么这样变形/为什么满足前提”，不能只重复算式结果。"
            if zh
            else "Explain WHY this step is valid rather than repeating the formula/number.",
        )

    def _toks(s: str) -> set[str]:
        cleaned = re.sub(r"[\$`~*_#\[\](){}<>.,;:!?，。；：！？、\"'“”‘’]", " ", s.casefold())
        out: set[str] = set()
        for w in re.findall(r"[a-z]{3,}|[\u4e00-\u9fff]{2,}", cleaned):
            if re.match(r"^[\u4e00-\u9fff]+$", w):
                for i in range(len(w) - 1):
                    out.add(w[i : i + 2])
            else:
                out.add(w)
        return out

    exp_toks = _toks(expected_rubric)
    usr_toks = _toks(text)
    overlap = exp_toks & usr_toks
    causal_markers = (
        "因为", "所以", "必须", "保证", "对应", "等价", "同步", "乘以", "根据", "法则", "定义", "条件", "行列式", "对角线", "边界", "区间", "变量",
        "because", "since", "must", "rule", "chain", "bounds", "variable", "equivalent", "diagonal", "determinant", "isolate", "multiply",
    )
    has_causal = any(m in text.casefold() for m in causal_markers)

    if len(overlap) >= 2 or (len(overlap) >= 1 and has_causal):
        return (
            True,
            "自我解释抓住了关键因果依据。" if zh else "Self-explanation captures the core principle.",
        )
    return (
        False,
        f"自我解释尚未点出关键机制，请围绕核心要点补充一句：{expected_rubric[:64]}"
        if zh
        else f"Your self-explanation missed the core rationale. Focus on: {expected_rubric[:80]}",
    )


async def start_encoding_ladder(
    db_path: Path,
    *,
    user_prompt: str = "",
    assistant_answer: str = "",
    kc_id: str = "",
    kc_label: str = "",
    session_id: str = "",
    turn_id: str = "",
    path_id: str = "",
    material_id: str = "",
    assessment_modality: str | None = None,
    language: str = "zh",
    atlas_kc_id: str = "",
    verifier_plugin: str = "",
    worked_example_steps: list[dict[str, Any]] | list[str] | None = None,
) -> dict[str, Any]:
    """Q15 + M8-STEM L0: Generate & persist a worked-example fading ladder (optional L0 -> completion -> independent)."""
    from .modality import classify_assessment_modality

    zh = language.lower().startswith("zh")
    topic_label = _extract_topic_label(user_prompt, assistant_answer, kc_label, zh)
    resolved_kc_id, resolved_kc_label = resolve_canonical_kc_id(
        db_path,
        raw_tag=kc_id or kc_label or topic_label,
        section_title=topic_label,
    )
    if not resolved_kc_id:
        resolved_kc_id = "kc_ladder_" + hashlib.sha1(topic_label.encode("utf-8"), usedforsecurity=False).hexdigest()[:10]
        resolved_kc_label = topic_label

    subject_id = derive_subject_id(
        atlas_kc_id=atlas_kc_id,
        kc_id=resolved_kc_id or kc_id,
        verifier_plugin=verifier_plugin,
    )
    if assessment_modality in {"stem_symbolic", "verbal_reasoning", "exam_mcq", "concept_written"}:
        resolved_modality = str(assessment_modality)
    else:
        resolved_modality = call_with_supported_kwargs(
            classify_assessment_modality,
            question=user_prompt,
            explanation=assistant_answer,
            kc_label=resolved_kc_label,
            subject_id=subject_id,
        ).modality

    payload = _build_extractive_concept_ladder(
        user_prompt=user_prompt,
        assistant_answer=assistant_answer,
        topic_label=resolved_kc_label,
        zh=zh,
    )

    is_chem = is_chem_subject(subject_id, verifier_plugin=verifier_plugin)
    is_stem_context = bool(
        subject_id in _STEM_SUBJECT_IDS
        or str(verifier_plugin or "").strip().lower()
        in {"math_school", "physics", "chemistry", "biology", "univ_stem", "u_calc", "u_linalg", "u_prob"}
    )

    if len((user_prompt or "").strip()) + len((assistant_answer or "").strip()) >= 24:
        if resolved_modality == "stem_symbolic":
            ex_zh = "如 `2H2 + O2 = 2H2O` 或 `CaCO3`" if is_chem else "如 `3*cos(3*x)` 或 `e - 1`"
            ex_en = "e.g. `2H2 + O2 = 2H2O` or `CaCO3`" if is_chem else "e.g. `3*cos(3*x)` or `e - 1`"
            sys_p = (
                "你是遵循认知负荷理论的理科例题渐隐教练。根据刚刚讲解的例题/知识点，生成两级渐隐训练：\n"
                "1. `completion_prompt`（半成品填空题）：给出前几步已做好的推导框架，只留最关键的一步填空（用 ____ 表示），答案必须是简短精确的公式或数值；\n"
                f"2. `completion_expected`：半成品填空的唯一精确答案（{ex_zh}）；\n"
                "3. `completion_hint`：答错时的 1 句话提示；\n"
                "4. `self_explain_prompt`：1 句话自我解释追问（问“为什么这一步必须这样做”）；\n"
                "5. `self_explain_expected`：自我解释的核心因果得分要点；\n"
                "6. `independent_prompt`（完全独立同构题）：换一组新条件/变量，不给任何步骤框架，独立求解；\n"
                "7. `independent_expected`：独立题唯一精确答案；\n"
                "8. `independent_hint`：若独立题失败降级回半成品时的引导提示。\n"
                '严格只输出 JSON：{"completion_prompt":"...","completion_expected":"...","completion_hint":"...",'
                '"self_explain_prompt":"...","self_explain_expected":"...",'
                '"independent_prompt":"...","independent_expected":"...","independent_hint":"..."}'
                if zh
                else f"Design a 2-step worked-example fading ladder (1: completion fill-in + 1-sentence self-explanation; 2: full independent isomorphic problem with new values/conditions). Both expected answers MUST be concise exact/symbolic values ({ex_en}).\n"
                'Return ONLY JSON: {"completion_prompt":"...","completion_expected":"...","completion_hint":"...",'
                '"self_explain_prompt":"...","self_explain_expected":"...",'
                '"independent_prompt":"...","independent_expected":"...","independent_hint":"..."}'
            )
        elif is_stem_context:
            sys_p = (
                "你是遵循认知负荷理论的理科概念与实验渐隐教练（物理/化学/生物/数学概念）。请保留规范化学式、实验现象与控制变量等理科要素（无需强行套用微积分代入），生成两步渐隐训练：\n"
                "1. `completion_prompt`（半成品机制/条件填空）：提炼关键实验控制、化学式或物理规律判据，留出最关键的一步空白（用 ____ 表示），答案简短明确；\n"
                "2. `completion_expected`：该空白的唯一精确答案（可以是化学式、实验现象或核心机制短语）；\n"
                "3. `completion_hint`：答错时的 1 句话条件或原理提示；\n"
                "4. `self_explain_prompt`：1 句话自我解释追问（问“为什么必须控制该条件/发生该现象”）；\n"
                "5. `self_explain_expected`：自我解释的核心因果要点；\n"
                "6. `independent_prompt`（独立迁移核验）：换一组实验情境或物质体系，独立判断或书写关键结论；\n"
                "7. `independent_expected`：独立题标准答案；\n"
                "8. `independent_hint`：若独立核验失败回退时的 1 句话点拨。\n"
                '严格只输出 JSON：{"completion_prompt":"...","completion_expected":"...","completion_hint":"...",'
                '"self_explain_prompt":"...","self_explain_expected":"...",'
                '"independent_prompt":"...","independent_expected":"...","independent_hint":"..."}'
                if zh
                else "Design a 2-step STEM conceptual/experimental fading ladder (preserve chemical formulas, experimental controls, or scientific mechanisms without forcing calculus notation):\n"
                "1. `completion_prompt`: key experimental/conceptual frame with one pivotal blank (____);\n"
                "2. `completion_expected`: concise exact formula, observation, or key criterion;\n"
                "3. `completion_hint`: 1-sentence conceptual/condition hint;\n"
                "4. `self_explain_prompt`: 1-sentence question asking why that condition/mechanism holds;\n"
                "5. `self_explain_expected`: core causal rationale;\n"
                "6. `independent_prompt`: fresh scenario testing the same scientific principle;\n"
                "7. `independent_expected`: concise target answer;\n"
                "8. `independent_hint`: 1-sentence scaffold if Step 2 fails.\n"
                'Return ONLY JSON: {"completion_prompt":"...","completion_expected":"...","completion_hint":"...",'
                '"self_explain_prompt":"...","self_explain_expected":"...",'
                '"independent_prompt":"...","independent_expected":"...","independent_hint":"..."}'
            )
        else:
            sys_p = (
                "你是严谨的解题思路拆解教练。请严格贴合本题所属学科（如言语/类比/逻辑判断、财会/法律/通识概念或文字题），严禁使用数学公式、变量代换或理科推导术语，生成两步思路巩固练习：\n"
                "1. `completion_prompt`（思路框架补全）：提炼解题的关键判断步骤，留出最关键的关系词、限定条件或判据空白（用 ____ 表示），答案必须是简短明确的中文关键词/短语；\n"
                "2. `completion_expected`：该空白的唯一核心词项或判据短语（2～16字）；\n"
                "3. `completion_hint`：答错时的 1 句话排除法或辨析提示；\n"
                "4. `self_explain_prompt`：1 句话理由追问（问“为什么必须满足这一逻辑关系或限定条件”）；\n"
                "5. `self_explain_expected`：理由的核心得分要点；\n"
                "6. `independent_prompt`（独立变式核验）：换一组全新的语境或词项，考查完全相同的逻辑结构或概念边界，请学习者直接写出判断结论或关键词；\n"
                "7. `independent_expected`：独立变式题的简洁标准答案；\n"
                "8. `independent_hint`：若独立核验失败回退时的 1 句话点拨。\n"
                '严格只输出 JSON：{"completion_prompt":"...","completion_expected":"...","completion_hint":"...",'
                '"self_explain_prompt":"...","self_explain_expected":"...",'
                '"independent_prompt":"...","independent_expected":"...","independent_hint":"..."}'
                if zh
                else "Design a 2-step reasoning-breakdown exercise tailored strictly to this non-STEM question (verbal reasoning, logic, humanities, law, accounting, or conceptual MCQ). NEVER introduce math formulas or algebraic terminology.\n"
                "1. `completion_prompt`: summarize the decision frame leaving the pivotal relation, rule, or qualifier blank (____);\n"
                "2. `completion_expected`: concise exact term/phrase for that blank;\n"
                "3. `completion_hint`: 1-sentence elimination or boundary hint;\n"
                "4. `self_explain_prompt`: 1-sentence question asking why that condition/relation holds;\n"
                "5. `self_explain_expected`: core rationale rubric;\n"
                "6. `independent_prompt`: fresh isomorphic scenario testing the same reasoning rule;\n"
                "7. `independent_expected`: concise target conclusion;\n"
                "8. `independent_hint`: 1-sentence scaffold if the learner misses Step 2.\n"
                'Return ONLY JSON: {"completion_prompt":"...","completion_expected":"...","completion_hint":"...",'
                '"self_explain_prompt":"...","self_explain_expected":"...",'
                '"independent_prompt":"...","independent_expected":"...","independent_hint":"..."}'
            )
        usr_p = (
            f"知识点：{resolved_kc_label}\n"
            f"原题/提问：{user_prompt[:500]}\n"
            f"刚讲完的例题解析：{assistant_answer[:900]}"
        )
        llm_res = await _call_llm_json_safe(sys_p, usr_p, timeout_sec=14.0)
        if llm_res:
            cand_comp_q = str(llm_res.get("completion_prompt") or "").strip()
            cand_comp_a = str(llm_res.get("completion_expected") or "").strip()
            cand_ind_q = str(llm_res.get("independent_prompt") or "").strip()
            cand_ind_a = str(llm_res.get("independent_expected") or "").strip()
            cand_se_q = str(llm_res.get("self_explain_prompt") or "").strip()
            cand_se_a = str(llm_res.get("self_explain_expected") or "").strip()
            audit_1 = call_with_supported_kwargs(
                audit_card_candidate,
                question=cand_comp_q,
                correct_answer=cand_comp_a,
                subject_id=subject_id,
            )
            audit_2 = call_with_supported_kwargs(
                audit_card_candidate,
                question=cand_ind_q,
                correct_answer=cand_ind_a,
                subject_id=subject_id,
            )
            if audit_1["passed"] and audit_2["passed"] and len(cand_se_q) >= 8 and len(cand_se_a) >= 6:
                payload = {
                    "completion_prompt": cand_comp_q,
                    "completion_expected": cand_comp_a,
                    "completion_hint": str(llm_res.get("completion_hint") or payload["completion_hint"]).strip(),
                    "self_explain_prompt": cand_se_q,
                    "self_explain_expected": cand_se_a,
                    "independent_prompt": cand_ind_q,
                    "independent_expected": cand_ind_a,
                    "independent_hint": str(llm_res.get("independent_hint") or payload["independent_hint"]).strip(),
                }

    resolved_atlas_kc_id = str(atlas_kc_id or "").strip()
    resolved_plugin = str(verifier_plugin or "").strip()
    resolved_worked_steps: list[Any] = list(worked_example_steps) if worked_example_steps else []
    if not resolved_atlas_kc_id and kc_id:
        try:
            from deeptutor.learning.atlas.loader import get_atlas_registry

            reg = get_atlas_registry()
            lookup = getattr(reg, "get_kc_or_alias", reg.get_kc)
            if lookup(kc_id) is not None:
                resolved_atlas_kc_id = kc_id
        except (ImportError, KeyError, LookupError, FileNotFoundError, OSError, ValueError):
            pass
    if resolved_atlas_kc_id and (not resolved_worked_steps or not resolved_plugin):
        try:
            from deeptutor.learning.atlas.loader import get_atlas_registry

            reg = get_atlas_registry()
            lookup = getattr(reg, "get_kc_or_alias", reg.get_kc)
            kc_spec = lookup(resolved_atlas_kc_id)
            if not resolved_plugin and isinstance(getattr(kc_spec, "verifier_binding", None), dict):
                resolved_plugin = str(kc_spec.verifier_binding.get("plugin") or "").strip()
            if not resolved_worked_steps and hasattr(reg, "render_worked_example_ladder"):
                tpl = reg.render_worked_example_ladder(
                    getattr(kc_spec, "ladder_template_id", "") or f"ldr.{resolved_atlas_kc_id}"
                )
                if isinstance(tpl, dict):
                    if isinstance(tpl.get("worked_example_steps"), list):
                        resolved_worked_steps = list(tpl["worked_example_steps"])
                    if not (assistant_answer or "").strip():
                        cand_q = str(tpl.get("completion_prompt") or "").strip()
                        cand_a = str(tpl.get("completion_expected") or "").strip()
                        if cand_q and cand_a and (not zh or bool(re.search(r"[\u4e00-\u9fff]", cand_q))):
                            payload["completion_prompt"] = cand_q
                            payload["completion_expected"] = cand_a
                            if tpl.get("completion_hint"):
                                payload["completion_hint"] = str(tpl["completion_hint"]).strip()
                        if tpl.get("self_explain_prompt") and (not zh or bool(re.search(r"[\u4e00-\u9fff]", str(tpl["self_explain_prompt"])))):
                            payload["self_explain_prompt"] = str(tpl["self_explain_prompt"]).strip()
                        if tpl.get("self_explain_expected"):
                            payload["self_explain_expected"] = str(tpl["self_explain_expected"]).strip()
                        ind_q = str(tpl.get("independent_prompt") or "").strip()
                        ind_a = str(tpl.get("independent_expected") or "").strip()
                        if ind_q and ind_a and (not zh or bool(re.search(r"[\u4e00-\u9fff]", ind_q))):
                            payload["independent_prompt"] = ind_q
                            payload["independent_expected"] = ind_a
                            if tpl.get("independent_hint"):
                                payload["independent_hint"] = str(tpl["independent_hint"]).strip()
            elif not resolved_worked_steps and hasattr(reg, "render_ladder_template"):
                tpl = reg.render_ladder_template(getattr(kc_spec, "ladder_template_id", ""))
                if isinstance(tpl, dict) and isinstance(tpl.get("worked_example_steps"), list):
                    resolved_worked_steps = list(tpl["worked_example_steps"])
        except (ImportError, KeyError, LookupError, FileNotFoundError, OSError, ValueError):
            pass

    ladder_id = "ldr_" + uuid.uuid4().hex[:14]
    now = time.time()
    with closing(sqlite3.connect(db_path, timeout=6)) as conn, conn:
        ensure_encoding_ladder_tables(conn)
        conn.execute(
            """INSERT INTO practice_encoding_ladders(
                ladder_id, session_id, turn_id, path_id, material_id, kc_id, kc_label, stage,
                completion_prompt, completion_expected, completion_hint,
                self_explain_prompt, self_explain_expected,
                independent_prompt, independent_expected, independent_hint,
                created_at, updated_at, assessment_modality,
                worked_example_json, atlas_kc_id, verifier_plugin
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 'completion', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                ladder_id,
                session_id,
                turn_id,
                path_id,
                material_id,
                resolved_kc_id,
                resolved_kc_label,
                payload["completion_prompt"],
                payload["completion_expected"],
                payload["completion_hint"],
                payload["self_explain_prompt"],
                payload["self_explain_expected"],
                payload["independent_prompt"],
                payload["independent_expected"],
                payload["independent_hint"],
                now,
                now,
                resolved_modality,
                json.dumps(resolved_worked_steps, ensure_ascii=False),
                resolved_atlas_kc_id,
                resolved_plugin,
            ),
        )
        conn.commit()

    return {
        "ladder_id": ladder_id,
        "kc_id": resolved_kc_id,
        "kc_label": resolved_kc_label,
        "stage": "completion",
        "completion_prompt": payload["completion_prompt"],
        "self_explain_prompt": payload["self_explain_prompt"],
        "independent_prompt": payload["independent_prompt"],
        "worked_example_steps": resolved_worked_steps,
        "atlas_kc_id": resolved_atlas_kc_id,
        "verifier_plugin": resolved_plugin,
        "fallback_count": 0,
        "completed": False,
    }


def _record_ladder_evidence(store, conn, item, answer, ind_ok, grading_tier, now) -> int:
    from deeptutor.reading.paper_guard import enforce_paper_fsrs_guard

    if not enforce_paper_fsrs_guard(
        str(item.get("material_id") or ""),
        source="encoding_ladder",
    ).allowed:
        return 0
    ladder_id = item["ladder_id"]
    sess_key = f"imported_ladder_{hashlib.sha1((item['kc_id'] or ladder_id).encode('utf-8'), usedforsecurity=False).hexdigest()[:10]}"
    conn.execute(
        "INSERT OR IGNORE INTO sessions(id,title,created_at,updated_at) VALUES (?,?,?,?)",
        (sess_key, item["kc_label"] or "例题渐隐独立题", now, now),
    )
    store._upsert_notebook_entries_in_conn(
        conn, sess_key,
        [
            {
                "question_id": f"ladder_{ladder_id}",
                "question": item["independent_prompt"],
                "question_type": "fill_blank",
                "options": {},
                "correct_answer": item["independent_expected"],
                "explanation": item["independent_hint"],
                "user_answer": answer,
                "is_correct": ind_ok,
                "knowledge_point_id": item["kc_id"],
                "material_id": item["material_id"],
                "section_title": item["kc_label"],
                "source": "encoding_ladder",
            }
        ],
    )
    erow = conn.execute(
        "SELECT id FROM notebook_entries WHERE session_id = ? AND question_id = ? ORDER BY id DESC LIMIT 1",
        (sess_key, f"ladder_{ladder_id}"),
    ).fetchone()
    if erow is None:
        raise RuntimeError("Could not save the worked example review card")
    from .grading import DETERMINISTIC_TIERS

    committed_entry_id = int(erow["id"])
    is_pending = bool(ind_ok and grading_tier not in DETERMINISTIC_TIERS)
    ivl = (1.0 if is_pending else 3.0) if ind_ok else 0.0
    due_at = (now + ivl * DAY) if ind_ok else now
    conn.execute(
        """INSERT INTO practice_review_state(
            entry_id, is_mistake, first_wrong_at, due_at, interval_days, ease,
            streak, lapses, review_count, last_review_at, version
        ) VALUES (?, ?, ?, ?, ?, 2.5, ?, ?, 1, ?, 1)
        ON CONFLICT(entry_id) DO UPDATE SET
            is_mistake = excluded.is_mistake,
            due_at = excluded.due_at,
            interval_days = excluded.interval_days,
            review_count = practice_review_state.review_count + 1,
            streak = CASE WHEN ? THEN practice_review_state.streak + 1 ELSE 0 END,
            lapses = CASE WHEN ? THEN practice_review_state.lapses ELSE practice_review_state.lapses + 1 END,
            last_review_at = excluded.last_review_at,
            version = practice_review_state.version + 1""",
        (
            committed_entry_id,
            0 if ind_ok else 1,
            now,
            due_at,
            ivl,
            1 if ind_ok else 0,
            0 if ind_ok else 1,
            now,
            int(ind_ok),
            int(ind_ok),
        ),
    )
    req_id = f"ladder_{ladder_id}_{int(now * 1000)}_{uuid.uuid4().hex[:6]}"
    conn.execute(
        """INSERT INTO practice_review_events(
            request_id, entry_id, rating, answer, reviewed_at,
            outcome_json, hint_level_used, answer_revealed
        ) VALUES (?, ?, ?, ?, ?, ?, 0, 0)""",
        (
            req_id,
            committed_entry_id,
            "good" if ind_ok else "again",
            answer,
            now,
            json.dumps(
                {
                    "correct": ind_ok,
                    "self_report": False,
                    "grading_tier": grading_tier,
                    "pending_confirmation": is_pending,
                    "source": "encoding_ladder",
                },
                ensure_ascii=False,
            ),
        ),
    )
    return committed_entry_id


def _persist_ladder_submission(store, item, signature, result, answer, now):
    with store._connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        current = conn.execute(
            "SELECT * FROM practice_encoding_ladders WHERE ladder_id=?", (item["ladder_id"],),
        ).fetchone()
        if current is None:
            raise KeyError("Encoding ladder not found")
        prior = _check_ladder_submission(current, result["step"], signature)
        if prior is not None:
            return prior
        if current["updated_at"] != item["updated_at"] or current["submission_receipt"] != item["submission_receipt"]:
            raise ReviewConflict("This worked example changed in another window.")
        if result["step"] == "independent":
            result["committed_entry_id"] = _record_ladder_evidence(
                store, conn, item, answer, result["answer_correct"], result["grading_tier"], now,
            )
        conn.execute(
            """UPDATE practice_encoding_ladders
               SET stage=?, completion_passed=?, self_explain_passed=?, independent_passed=?,
                   fallback_count=?, committed_entry_id=?, updated_at=?, submission_receipt=?
               WHERE ladder_id=?""",
            (
                result["stage"],
                int(result["answer_correct"]) if result["step"] == "completion" else item["completion_passed"],
                int(result["self_explanation_passed"]) if result["step"] == "completion" else item["self_explain_passed"],
                int(result["answer_correct"]) if result["step"] == "independent" else item["independent_passed"],
                result["fallback_count"], result["committed_entry_id"], now,
                json.dumps({"signature": signature, "result": result}, ensure_ascii=False), item["ladder_id"],
            ),
        )
        return result


def _check_ladder_submission(item, step, signature):
    receipt = json.loads(item["submission_receipt"] or "{}")
    if receipt.get("signature") == signature:
        return receipt["result"]
    if item["stage"] != step:
        raise ReviewConflict("This worked example is no longer at the submitted step.")
    return None


async def submit_encoding_ladder_step(
    store: Any,
    ladder_id: str,
    *,
    step: Literal["completion", "independent"],
    answer: str,
    self_explanation: str = "",
    language: str = "zh",
) -> dict[str, Any]:
    """Grade one step of the worked-example fading ladder via unified `grade_recall`."""
    zh = language.lower().startswith("zh")
    db_path = Path(store.db_path)

    with closing(sqlite3.connect(db_path, timeout=6)) as conn:
        conn.row_factory = sqlite3.Row
        ensure_encoding_ladder_tables(conn)
        row = conn.execute(
            "SELECT * FROM practice_encoding_ladders WHERE ladder_id = ?",
            (ladder_id,),
        ).fetchone()
    if row is None:
        raise KeyError(f"Encoding ladder not found: {ladder_id}")

    item = dict(row)
    item_mid = str(item.get("material_id") or "").strip()
    if item_mid:
        from deeptutor.multi_user.learning_access import assert_learning_material

        assert_learning_material(item_mid)
    signature = hashlib.sha256(json.dumps(
        [step, answer.strip(), self_explanation.strip()], ensure_ascii=False,
    ).encode("utf-8")).hexdigest()
    prior = _check_ladder_submission(item, step, signature)
    if prior is not None:
        return prior
    now = time.time()

    subject_id = derive_subject_id(
        atlas_kc_id=str(item.get("atlas_kc_id") or ""),
        kc_id=str(item.get("kc_id") or ""),
        verifier_plugin=str(item.get("verifier_plugin") or ""),
    )
    v_plugin = str(item.get("verifier_plugin") or "").strip() or (
        "chemistry" if is_chem_subject(subject_id) else ""
    )

    stored_modality = str(item.get("assessment_modality") or "").strip()
    if stored_modality not in {"stem_symbolic", "verbal_reasoning", "exam_mcq", "concept_written"}:
        from .modality import classify_assessment_modality

        stored_modality = call_with_supported_kwargs(
            classify_assessment_modality,
            question=str(item.get("completion_prompt") or ""),
            correct_answer=str(item.get("completion_expected") or ""),
            kc_label=str(item.get("kc_label") or ""),
            subject_id=subject_id,
        ).modality
    is_stem_ladder = stored_modality == "stem_symbolic" or bool(
        subject_id in _STEM_SUBJECT_IDS or v_plugin
    )

    if step == "completion":
        verdict = await grade_recall(
            expected=item["completion_expected"],
            answer=answer,
            question=item["completion_prompt"],
            allow_llm=False,
            language=language,
            subject_id=subject_id,
            verifier_plugin=v_plugin,
        )
        comp_tier = verdict.tier
        if verdict.correct is None:
            chk = grade_key_point_checklist(item["completion_expected"], answer, zh=zh)
            comp_ok = bool(chk["passed"])
            comp_tier = "llm"
        else:
            comp_ok = bool(verdict.correct)
        se_ok, se_feedback = _grade_self_explanation_deterministic(
            self_explanation,
            item["self_explain_expected"],
            zh=zh,
        )
        # If deterministic rubric rejected a rich explanation, check LLM rubric if available
        if not se_ok and len((self_explanation or "").strip()) >= 12:
            se_sys_prompt = (
                (
                    "判断学生的一句话自我解释是否准确命中核心数学/概念因果依据。严格只输出 JSON：{\"passed\": true/false, \"feedback\": \"1句话点评\"}"
                    if is_stem_ladder
                    else "判断学生的一句话理由是否准确命中核心逻辑关系、概念边界或限定条件依据。严格只输出 JSON：{\"passed\": true/false, \"feedback\": \"1句话点评\"}"
                )
                if zh
                else "Judge if the student's 1-sentence self-explanation accurately captures the core causal rationale. Return ONLY JSON: {\"passed\": true/false, \"feedback\": \"1 sentence\"}"
            )
            llm_se = await _call_llm_json_safe(
                se_sys_prompt,
                f"追问：{item['self_explain_prompt']}\n核心要点：{item['self_explain_expected']}\n学生回答：{self_explanation}",
                timeout_sec=8.0,
            )
            if isinstance(llm_se, dict) and isinstance(llm_se.get("passed"), bool):
                se_ok = bool(llm_se["passed"])
                if llm_se.get("feedback"):
                    se_feedback = str(llm_se["feedback"]).strip()[:200]

        advanced = comp_ok and se_ok
        next_stage = "independent" if advanced else "completion"
        if advanced:
            if is_stem_ladder:
                feedback = (
                    "半成品填空与一句话自我解释全部通过！现在进入第 2 步：独立完成同构题。"
                    if zh
                    else "Completion step and self-explanation passed! Now tackle the independent isomorphic problem."
                )
            else:
                feedback = (
                    "思路框架与依据核验通过！现在进入第 2 步：独立完成变式检验。"
                    if zh
                    else "Reasoning frame and rationale passed! Now complete the independent check."
                )
        elif not comp_ok:
            if is_stem_ladder:
                feedback = (
                    f"填空步骤还差一步：{item['completion_hint']}"
                    if zh
                    else f"Completion step needs adjustment: {item['completion_hint']}"
                )
            else:
                feedback = (
                    f"关键判据还差一步：{item['completion_hint']}"
                    if zh
                    else f"Key criterion needs adjustment: {item['completion_hint']}"
                )
        else:
            feedback = se_feedback
        result = {
            "ladder_id": ladder_id,
            "step": "completion",
            "passed": advanced,
            "answer_correct": comp_ok,
            "self_explanation_passed": se_ok,
            "self_explanation_feedback": se_feedback,
            "grading_tier": comp_tier,
            "stage": next_stage,
            "stepped_down": False,
            "fallback_count": int(item["fallback_count"] or 0),
            "hint": "" if comp_ok else item["completion_hint"],
            "feedback": feedback,
            "committed_entry_id": item.get("committed_entry_id"),
            "completed": False,
        }
        return await store._run(_persist_ladder_submission, store, item, signature, result, answer, now)

    # Step 2: Independent isomorphic solve
    verdict = await grade_recall(
        expected=item["independent_expected"],
        answer=answer,
        question=item["independent_prompt"],
        allow_llm=False,
        language=language,
        subject_id=subject_id,
        verifier_plugin=v_plugin,
    )
    ind_tier = verdict.tier
    checklist_rows: list[dict[str, Any]] = []
    if verdict.correct is None:
        chk = grade_key_point_checklist(item["independent_expected"], answer, zh=zh)
        ind_ok = bool(chk["passed"])
        ind_tier = "llm"
        checklist_rows = chk["rubric_items"]
    else:
        ind_ok = bool(verdict.correct)
    from .grading import DETERMINISTIC_TIERS as _DET_TIERS

    pending_conf = bool(ind_ok and ind_tier not in _DET_TIERS)
    committed_entry_id = item.get("committed_entry_id")

    if ind_ok:
        next_stage = "completed"
        fallback_count = int(item["fallback_count"] or 0)
        stepped_down = False
        if pending_conf:
            feedback = (
                "关键要点核验通过！已记入待隔日换问法复核（1 天后二次确认）。"
                if zh
                else "Key points covered! Scheduled for delayed strict confirmation in 1 day."
            )
        elif is_stem_ladder:
            feedback = (
                "独立同构题一次通关！已记入独立验证证据并排入 3 天后间隔复查。"
                if zh
                else "Independent isomorphic problem solved! Recorded verified evidence and scheduled review in 3 days."
            )
        else:
            feedback = (
                "独立变式检验通过！已记入独立掌握证据并排入 3 天后间隔复查。"
                if zh
                else "Independent reasoning check passed! Recorded verified evidence and scheduled review in 3 days."
            )
    else:
        # Step back down to completion scaffold (`阶梯降级`)
        next_stage = "completion"
        fallback_count = int(item["fallback_count"] or 0) + 1
        stepped_down = True
        if is_stem_ladder:
            feedback = (
                f"独立求解出现偏差，阶梯已自动降级回半成品支架并记录薄弱项。关键提示：{item['independent_hint']}"
                if zh
                else f"Independent solve missed — stepped back down to the completion scaffold. Hint: {item['independent_hint']}"
            )
        else:
            feedback = (
                f"变式检验出现偏差，已回退至思路框架引导并记录薄弱项。辨析提示：{item['independent_hint']}"
                if zh
                else f"Independent check missed — stepped back to the reasoning frame. Hint: {item['independent_hint']}"
            )

    result = {
        "ladder_id": ladder_id,
        "step": "independent",
        "passed": ind_ok,
        "answer_correct": ind_ok,
        "self_explanation_passed": True,
        "self_explanation_feedback": "",
        "grading_tier": ind_tier,
        "pending_confirmation": pending_conf,
        "rubric_items": checklist_rows,
        "stage": next_stage,
        "stepped_down": stepped_down,
        "fallback_count": fallback_count,
        "hint": "" if ind_ok else item["independent_hint"],
        "feedback": feedback,
        "committed_entry_id": committed_entry_id,
        "completed": ind_ok,
    }
    return await store._run(_persist_ladder_submission, store, item, signature, result, answer, now)


# ── Q16: Skippable Post-Import 3-Minute 5-Question Cold-Start Diagnostic ────────


def _public_diagnostic_questions(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "item_id": q["item_id"],
            "unit_locator": q["unit_locator"],
            "kc_id": q["kc_id"],
            "kc_label": q["kc_label"],
            "question": q["question"],
            "hint": q.get("hint", ""),
            "question_type": q.get("question_type", "fill_blank"),
            "options": q.get("options") or {},
        }
        for q in items
    ]


def _extract_deterministic_unit_question(
    *,
    unit_text: str,
    unit_locator: int,
    material_title: str,
    idx: int,
    zh: bool,
) -> dict[str, Any]:
    """Create a quality-audited deterministic cloze/recall item grounded in `unit_text`."""
    from .closed_loop_engine import _build_extractive_cloze_from_text

    # Try extractive cloze first (already guarantees exact source grounding)
    cloze = _build_extractive_cloze_from_text(unit_text, language="zh" if zh else "en")
    heading = ""
    for ln in (unit_text or "").splitlines():
        raw_ln = ln.strip()
        if not raw_ln or re.match(r"^-{2,}\s*(?:Page|Section|Unit)\b", raw_ln, re.I):
            continue
        s = re.sub(r"^[#*\d.、\s]+", "", raw_ln).strip()
        if 3 <= len(s) <= 44:
            heading = s
            break
    kc_label = heading or (f"{material_title} 第{unit_locator}节" if zh else f"{material_title} Unit {unit_locator}")

    if cloze:
        q_text = cloze["prompt"]
        exp_ans = cloze["expected_answer"]
        audit = call_with_supported_kwargs(
            audit_card_candidate,
            question=q_text,
            correct_answer=exp_ans,
            source_excerpt=unit_text[:400],
            subject_id=derive_subject_id(material_title=material_title),
        )
        if audit["passed"]:
            return {
                "item_id": f"diag_{idx}_{unit_locator}",
                "unit_locator": unit_locator,
                "kc_label": kc_label[:48],
                "question": q_text,
                "expected_answer": exp_ans,
                "hint": cloze.get("hint") or "",
                "question_type": "fill_blank",
                "options": {},
                "source_excerpt": cloze.get("source_sentence", unit_text[:200]),
                "quality_score": audit["score"],
            }

    # Secondary grounded fallback: extract strongest key term / formula token using atomic spans (F2)
    from .card_quality import tokenize_atomic_markdown_math_spans

    snippet = " ".join((unit_text or "").strip().split())[:140]
    spans = tokenize_atomic_markdown_math_spans(snippet)
    target = ""
    masked = ""
    for idx, (kind, val) in enumerate(spans):
        if kind == "math":
            inner = val.strip("$").strip()
            if len(inner) >= 3:
                target = inner
                masked = "".join(" ____ " if i == idx else v for i, (_, v) in enumerate(spans))
                break
    if not target:
        for idx, (kind, val) in enumerate(spans):
            if kind != "text":
                continue
            cjk_terms = re.findall(r"[\u4e00-\u9fff]{2,8}", val)
            latin_terms = re.findall(r"[A-Za-z][A-Za-z0-9_-]{3,24}", val)
            pool = cjk_terms if (zh and cjk_terms) else (latin_terms or cjk_terms)
            if pool:
                target = max(pool[:12], key=len)
                masked = "".join(val.replace(target, " ____ ", 1) if i == idx else v for i, (_, v) in enumerate(spans))
                break

    if not target:
        target = f"Unit{unit_locator}"
        masked = f"{snippet} -> ____"
    q_text = (
        f"【第 {unit_locator} 页摸底】补全本节关键概念或公式：{masked}"
        if zh
        else f"[Unit {unit_locator} Diagnostic] Fill in the key term or formula from this section: {masked}"
    )
    return {
        "item_id": f"diag_{idx}_{unit_locator}",
        "unit_locator": unit_locator,
        "kc_label": kc_label[:48],
        "question": q_text,
        "expected_answer": target,
        "hint": "填写原文中的核心公式或术语" if zh else "Enter the key formula or concept from the passage",
        "question_type": "fill_blank",
        "options": {},
        "source_excerpt": snippet,
        "quality_score": 80,
    }


def _collect_material_kc_map(db_path: Path, kc_ids: list[str]) -> list[dict[str, Any]]:
    if not kc_ids:
        return []
    states = compute_kc_mastery_states(db_path)
    out: list[dict[str, Any]] = []
    for kid in kc_ids:
        st = states.get(kid)
        if st:
            out.append(
                {
                    "kc_id": st["kc_id"],
                    "label": st["label"],
                    "p_mastery": st["p_mastery"],
                    "status": st["status"],
                    "verified_attempts": st["verified_attempts"],
                    "next_review_at": st["next_review_at"],
                }
            )
    return out


def get_cold_start_diagnostic_status(db_path: Path, material_id: str) -> dict[str, Any]:
    mid = (material_id or "").strip()
    if not mid:
        return {
            "material_id": "",
            "material_title": "",
            "status": "unstarted",
            "questions": [],
            "results": [],
            "kc_mastery_map": [],
        }

    with open_sqlite(db_path, timeout=6) as conn:
        conn.row_factory = sqlite3.Row
        ensure_encoding_ladder_tables(conn)
        row = conn.execute(
            "SELECT * FROM practice_cold_start_diagnostics WHERE material_id = ?",
            (mid,),
        ).fetchone()
    if row is None:
        return {
            "material_id": mid,
            "material_title": "",
            "status": "unstarted",
            "questions": [],
            "results": [],
            "kc_mastery_map": [],
            "linked_path_id": find_linked_material_path_id(mid),
        }

    questions = json.loads(row["questions_json"] or "[]")
    results = json.loads(row["results_json"] or "[]")
    kc_ids = [str(q.get("kc_id") or "") for q in questions if q.get("kc_id")]
    kc_map = _collect_material_kc_map(db_path, kc_ids) if row["status"] == "completed" else []
    return {
        "material_id": mid,
        "material_title": str(row["material_title"] or ""),
        "status": str(row["status"] or "ready"),
        "questions": _public_diagnostic_questions(questions),
        "results": results,
        "kc_mastery_map": kc_map,
        "linked_path_id": find_linked_material_path_id(mid),
    }


async def generate_cold_start_diagnostic(
    db_path: Path,
    *,
    material_id: str,
    language: str = "zh",
    force: bool = False,
) -> dict[str, Any]:
    """Q16: Generate up to 5 quality-audited diagnostic questions across units of `material_id`."""
    mid = (material_id or "").strip()
    if not mid:
        raise ValueError("material_id is required")
    zh = language.lower().startswith("zh")

    if not force:
        existing = get_cold_start_diagnostic_status(db_path, mid)
        if existing["status"] in ("ready", "completed") and existing["questions"]:
            return existing

    from deeptutor.reading.service import render_units
    from deeptutor.reading.store import ReadingStore

    rstore = ReadingStore()
    manifest = rstore.manifest(mid)
    mat_title = str(getattr(manifest, "title", "") or mid)
    unit_count = max(1, int(getattr(manifest, "unit_count", 1) or 1))

    # Pick up to 5 evenly-spaced units across the imported textbook/material
    n_targets = min(5, unit_count)
    if n_targets == 1:
        locators = [1]
    else:
        locators = sorted(
            {
                max(1, min(unit_count, 1 + round(i * (unit_count - 1) / (n_targets - 1))))
                for i in range(n_targets)
            }
        )
    # If the material has fewer than 5 units, split long unit text into chunks to still reach up to 5 diagnostic checks
    unit_samples: list[tuple[int, str]] = []
    for loc in locators:
        try:
            txt = render_units(rstore, mid, loc, max_chars=2400).text.strip()
        except Exception:  # noqa: BLE001
            txt = ""
        if txt:
            unit_samples.append((loc, txt))

    if len(unit_samples) == 1 and len(unit_samples[0][1]) >= 240:
        loc0, full_txt = unit_samples[0]
        paras = [p.strip() for p in re.split(r"\n{2,}", full_txt) if len(p.strip()) >= 25]
        if len(paras) >= 2:
            unit_samples = [(loc0, p) for p in paras[:5]]

    if not unit_samples:
        raise LookupError(f"No readable units found for material {mid}")

    import asyncio

    async def _build_one(idx: int, loc: int, txt: str) -> dict[str, Any]:
        cand = _extract_deterministic_unit_question(
            unit_text=txt,
            unit_locator=loc,
            material_title=mat_title,
            idx=idx,
            zh=zh,
        )
        # Optional LLM upgrade for sharper recall question while strictly enforcing audit_card_candidate!
        llm_q = await _call_llm_json_safe(
            "根据以下教材片段，出 1 道 30 秒内可作答的简短填空摸底题（答案必须唯一且简短，可用于规则/SymPy判分）。"
            '严格只输出 JSON：{"kc_label":"知识点短名","question":"题干（含____）","expected_answer":"简短精确答案","hint":"1句话提示"}'
            if zh
            else "Create 1 concise 30-second fill-in-the-blank diagnostic question grounded strictly in the excerpt (short exact/symbolic answer). "
            'Return ONLY JSON: {"kc_label":"short KC name","question":"stem with ____","expected_answer":"concise exact answer","hint":"1 sentence"}',
            f"教材：《{mat_title}》第 {loc} 单元\n原文片段：\n{txt[:1200]}",
            timeout_sec=6.0,
        )
        if llm_q:
            q_s = str(llm_q.get("question") or "").strip()
            a_s = str(llm_q.get("expected_answer") or "").strip()
            audit = call_with_supported_kwargs(
                audit_card_candidate,
                question=q_s,
                correct_answer=a_s,
                source_excerpt=txt[:500],
                subject_id=derive_subject_id(material_title=mat_title),
            )
            if audit["passed"]:
                cand["question"] = q_s
                cand["expected_answer"] = a_s
                cand["kc_label"] = str(llm_q.get("kc_label") or cand["kc_label"]).strip()[:48]
                cand["hint"] = str(llm_q.get("hint") or cand["hint"]).strip()[:140]
                cand["quality_score"] = audit["score"]
        return cand

    raw_items = await asyncio.gather(
        *[_build_one(idx, loc, txt) for idx, (loc, txt) in enumerate(unit_samples[:5], 1)]
    )

    built_items: list[dict[str, Any]] = []
    for idx, cand in enumerate(raw_items, 1):
        # Resolve canonical KC ID & persist label in kc_registry
        kc_id, kc_label = resolve_canonical_kc_id(
            db_path,
            raw_tag=cand["kc_label"],
            section_title=cand["kc_label"],
            material_title=mat_title,
        )
        if not kc_id:
            kc_id = f"kc_diag_{mid[:8]}_{idx}"
            kc_label = cand["kc_label"]
        cand["kc_id"] = kc_id
        cand["kc_label"] = kc_label
        built_items.append(cand)

    now = time.time()
    with open_sqlite(db_path, timeout=6) as conn:
        ensure_encoding_ladder_tables(conn)
        conn.execute(
            """INSERT INTO practice_cold_start_diagnostics(
                material_id, material_title, status, questions_json, results_json, created_at, completed_at, skipped_at
            ) VALUES (?, ?, 'ready', ?, '[]', ?, NULL, NULL)
            ON CONFLICT(material_id) DO UPDATE SET
                material_title = excluded.material_title,
                status = 'ready',
                questions_json = excluded.questions_json,
                results_json = '[]',
                created_at = excluded.created_at,
                completed_at = NULL,
                skipped_at = NULL""",
            (mid, mat_title, json.dumps(built_items, ensure_ascii=False), now),
        )
        conn.commit()

    return {
        "material_id": mid,
        "material_title": mat_title,
        "status": "ready",
        "questions": _public_diagnostic_questions(built_items),
        "results": [],
        "kc_mastery_map": [],
    }


async def submit_cold_start_diagnostic(
    store: Any,
    *,
    material_id: str,
    answers: dict[str, str],
    language: str = "zh",
) -> dict[str, Any]:
    """Q16: Grade 5-question diagnostic via `grade_recall`, initialize `kc_registry.initial_prior`
    (0.60 hit / 0.15 miss — NEVER mastered!), create initial FSRS cards, and return Day-1 KC map."""
    from deeptutor.services.cognition.identity import follow_kc, resolve_or_mint_kc, scope_keys
    from deeptutor.services.cognition.schema import ensure_cognition_schema
    from deeptutor.services.cognition.store import rebuild_kc_projections

    from .storage import initialize_practice

    mid = (material_id or "").strip()
    db_path = Path(store.db_path)

    with open_sqlite(db_path, timeout=6) as conn:
        conn.row_factory = sqlite3.Row
        ensure_encoding_ladder_tables(conn)
        row = conn.execute(
            "SELECT * FROM practice_cold_start_diagnostics WHERE material_id = ?",
            (mid,),
        ).fetchone()
    if row is None:
        raise LookupError(f"Cold-start diagnostic not initialized for material {mid}")

    mat_title = str(row["material_title"] or mid)
    questions: list[dict[str, Any]] = json.loads(row["questions_json"] or "[]")
    if not questions:
        raise LookupError(f"Cold-start diagnostic has no questions for material {mid}")

    now = time.time()
    graded_results: list[dict[str, Any]] = []
    kc_ids: list[str] = []
    sess_key = f"imported_diag_{hashlib.sha1(mid.encode('utf-8'), usedforsecurity=False).hexdigest()[:12]}"
    await store.ensure_notebook_session(sess_key, f"{mat_title} · 摸底卡片")

    card_items: list[dict[str, Any]] = []
    prior_updates: list[tuple[str, str, float]] = []
    schedule_map: dict[str, tuple[bool, float]] = {}

    user, workspace = scope_keys(None, None)
    # Drafts saved before canonical identities were introduced still carry the old KC key.
    with open_sqlite(db_path, timeout=6) as conn:
        conn.execute("BEGIN IMMEDIATE")
        ensure_cognition_schema(conn)
        for q in questions:
            q["kc_id"] = follow_kc(conn, user, workspace, q["kc_id"]) or resolve_or_mint_kc(
                conn,
                user_id=user,
                workspace_id=workspace,
                label=q["kc_label"],
                origin_kind="reading",
            )
    for q in questions:
        iid = str(q["item_id"])
        kc_id = str(q["kc_id"])
        kc_label = str(q["kc_label"])
        user_ans = str(answers.get(iid) or "").strip()
        q_sid = derive_subject_id(
            atlas_kc_id=str(q.get("atlas_kc_id") or ""),
            kc_id=kc_id,
            verifier_plugin=str(q.get("verifier_plugin") or ""),
        )
        verdict = await grade_recall(
            expected=str(q["expected_answer"]),
            answer=user_ans,
            question=str(q["question"]),
            allow_llm=False,
            language=language,
            subject_id=q_sid,
            verifier_plugin=str(q.get("verifier_plugin") or "")
            or ("chemistry" if is_chem_subject(q_sid) else ""),
        )
        hit = bool(verdict.correct)
        prior = DIAG_PRIOR_HIT if hit else DIAG_PRIOR_MISS
        kc_ids.append(kc_id)
        prior_updates.append((kc_id, kc_label, prior))

        qid = f"cold_diag_{mid[:10]}_{iid}"
        card_items.append(
            {
                "question_id": qid,
                "question": str(q["question"]),
                "question_type": "fill_blank",
                "options": {},
                "correct_answer": str(q["expected_answer"]),
                "explanation": str(q.get("source_excerpt") or q.get("hint") or ""),
                "user_answer": user_ans,
                "is_correct": hit,
                "knowledge_point_id": kc_id,
                "material_id": mid,
                "material_title": mat_title,
                "section_title": kc_label,
                "source": "cold_start_diagnostic",
            }
        )
        schedule_map[qid] = (hit, (now + 2.0 * DAY) if hit else now)
        graded_results.append(
            {
                "item_id": iid,
                "kc_id": kc_id,
                "kc_label": kc_label,
                "user_answer": user_ans,
                "expected_answer": str(q["expected_answer"]),
                "correct": hit,
                "grading_tier": verdict.tier,
                "initialized_prior": prior,
                "due_in_days": 2 if hit else 0,
            }
        )

    from deeptutor.reading.paper_guard import enforce_paper_fsrs_guard

    fsrs_allowed = enforce_paper_fsrs_guard(mid, source="cold_start_diagnostic").allowed
    if fsrs_allowed:
        await store.upsert_notebook_entries(sess_key, card_items)

    with open_sqlite(db_path, timeout=6) as conn:
        conn.row_factory = sqlite3.Row
        ensure_kc_registry_table(conn)
        ensure_encoding_ladder_tables(conn)
        initialize_practice(conn)

        for kc_id, kc_label, prior in prior_updates:
            conn.execute(
                "UPDATE cognitive_kcs SET initial_prior=?,updated_at=? WHERE user_id=? AND workspace_id=? AND kc_id=?",
                (prior, now, user, workspace, kc_id),
            )
            rebuild_kc_projections(conn, user_id=user, workspace_id=workspace, kc_id=kc_id)
            conn.execute(
                """INSERT INTO kc_registry(kc_id, label, source_path_id, updated_at, initial_prior)
                VALUES (?, ?, '', ?, ?)
                ON CONFLICT(kc_id) DO UPDATE SET
                    label = excluded.label,
                    updated_at = excluded.updated_at,
                    initial_prior = excluded.initial_prior""",
                (kc_id, kc_label, now, prior),
            )

        # Initialize FSRS review_state WITHOUT writing fake mastery verification events (Q16!)
        if fsrs_allowed:
            for qid, (hit, due_at) in schedule_map.items():
                erow = conn.execute(
                    "SELECT id FROM notebook_entries WHERE session_id = ? AND question_id = ? ORDER BY id DESC LIMIT 1",
                    (sess_key, qid),
                ).fetchone()
                if erow is None:
                    continue
                eid = int(erow["id"])
                conn.execute(
                    """INSERT INTO practice_review_state(
                        entry_id, is_mistake, first_wrong_at, due_at, interval_days, ease,
                        streak, lapses, review_count, last_review_at, version
                    ) VALUES (?, ?, ?, ?, ?, 2.5, 0, ?, 0, NULL, 1)
                    ON CONFLICT(entry_id) DO UPDATE SET
                        due_at = excluded.due_at,
                        interval_days = excluded.interval_days,
                        is_mistake = excluded.is_mistake,
                        version = practice_review_state.version + 1""",
                    (eid, 0 if hit else 1, now, due_at, 2.0 if hit else 0.0, 0 if hit else 1),
                )

        conn.execute(
            """UPDATE practice_cold_start_diagnostics
            SET status = 'completed', results_json = ?, completed_at = ?
            WHERE material_id = ?""",
            (json.dumps(graded_results, ensure_ascii=False), now, mid),
        )
        conn.commit()

    kc_map = _collect_material_kc_map(db_path, kc_ids)
    correct_count = sum(1 for r in graded_results if r["correct"])
    linked_path_id = ensure_material_mastery_spine(db_path, material_id=mid, language=language) or ""
    return {
        "material_id": mid,
        "material_title": mat_title,
        "status": "completed",
        "score": correct_count,
        "total": len(graded_results),
        "results": graded_results,
        "kc_mastery_map": kc_map,
        "linked_path_id": linked_path_id,
    }


def skip_cold_start_diagnostic(db_path: Path, *, material_id: str, language: str = "zh") -> dict[str, Any]:
    mid = (material_id or "").strip()
    if not mid:
        raise ValueError("material_id is required")
    now = time.time()
    with closing(sqlite3.connect(db_path, timeout=6)) as conn, conn:
        ensure_encoding_ladder_tables(conn)
        conn.execute(
            """INSERT INTO practice_cold_start_diagnostics(
                material_id, material_title, status, questions_json, results_json, created_at, completed_at, skipped_at
            ) VALUES (?, '', 'skipped', '[]', '[]', ?, NULL, ?)
            ON CONFLICT(material_id) DO UPDATE SET
                status = 'skipped',
                skipped_at = excluded.skipped_at""",
            (mid, now, now),
        )
    linked_path_id = ensure_material_mastery_spine(db_path, material_id=mid, language=language) or ""
    return {"material_id": mid, "status": "skipped", "linked_path_id": linked_path_id}


def find_linked_material_path_id(material_id: str) -> str:
    """Return existing Mastery Path `path_id` bound to `material_id`, or empty string."""
    mid = (material_id or "").strip()
    if not mid:
        return ""
    try:
        from deeptutor.learning.storage import LearningStore

        lstore = LearningStore()
        cand_id = f"mat_{mid}"
        if lstore.exists(cand_id):
            return cand_id
        for pid in lstore.list_all()[:30]:
            if not pid or not lstore.exists(pid):
                continue
            topic = lstore.get_topic(pid)
            if topic and any(s.source_id == mid for s in (topic.sources or [])):
                return pid
    except Exception:  # noqa: BLE001
        return ""
    return ""


def ensure_material_mastery_spine(
    db_path: Path,
    *,
    material_id: str,
    language: str = "zh",
    allow_single_unit: bool = False,
) -> str | None:
    """Round 67 P0.3 (Q5): Automatically bridge a multi-section Reading material into a
    lightweight chapter-by-chapter `LearningProgress` spine bound to `kc_registry` priors,
    so Daily Session Phase-2 immediately continues into the next unmastered PDF chapter."""
    mid = (material_id or "").strip()
    if not mid:
        return None
    from deeptutor.multi_user.learning_access import assigned_reading_material_ids

    allowed = assigned_reading_material_ids()
    if allowed is not None and mid not in allowed:
        return None

    existing_pid = find_linked_material_path_id(mid)
    if existing_pid:
        return existing_pid

    zh = language.lower().startswith("zh")
    try:
        from deeptutor.learning.models import (
            KnowledgePoint,
            KnowledgeType,
            LearningModule,
            LearningProgress,
            TopicMetadata,
            TopicSource,
            TopicSourceKind,
        )
        from deeptutor.learning.storage import LearningStore
        from deeptutor.reading.service import render_units
        from deeptutor.reading.store import ReadingStore

        rstore = ReadingStore()
        manifest = rstore.manifest(mid)
        mat_title = str(getattr(manifest, "title", "") or mid).strip()
        unit_count = max(1, int(getattr(manifest, "unit_count", 1) or 1))
    except Exception:  # noqa: BLE001
        return None

    # Gather up to 8 chapter/section units (or split multi-paragraph single unit when >= 2 sections)
    n_units = min(8, unit_count)
    locators = (
        [1]
        if n_units == 1
        else sorted(
            {
                max(1, min(unit_count, 1 + round(i * (unit_count - 1) / (n_units - 1))))
                for i in range(n_units)
            }
        )
    )
    sections: list[tuple[int, str, str]] = []  # (locator, heading, excerpt)
    for idx, loc in enumerate(locators, 1):
        try:
            txt = render_units(rstore, mid, loc, max_chars=1800).text.strip()
        except Exception:  # noqa: BLE001
            txt = ""
        if not txt:
            continue
        heading = ""
        for ln in txt.splitlines():
            raw_ln = ln.strip()
            if not raw_ln or re.match(r"^-{2,}\s*(?:Page|Section|Unit)\b", raw_ln, re.I):
                continue
            s = re.sub(r"^[#*\d.、\s]+", "", raw_ln).strip()
            if 3 <= len(s) <= 44:
                heading = s
                break
        label = heading or (f"{mat_title} · 第 {loc} 节" if zh else f"{mat_title} · Section {loc}")
        sections.append((loc, label[:48], txt[:500]))

    if len(sections) == 1 and len(sections[0][2]) >= 160:
        loc0, _, txt0 = sections[0]
        paras = [p.strip() for p in re.split(r"\n{2,}", txt0) if len(p.strip()) >= 25]
        if len(paras) >= 2:
            sections = [
                (
                    loc0,
                    (re.sub(r"^[#*\d.、\s]+", "", p.splitlines()[0].strip())[:42] or f"核心要点 {i}"),
                    p[:400],
                )
                for i, p in enumerate(paras[:5], 1)
            ]

    if len(sections) < 2 and not allow_single_unit:
        return None
    if not sections:
        return None

    # Read any diagnosed priors & existing diagnostic KCs from SQLite
    diag_by_loc: dict[int, tuple[str, str]] = {}
    kc_priors: dict[str, float] = {}
    if db_path.exists():
        with closing(sqlite3.connect(db_path, timeout=6)) as conn, conn:
            conn.row_factory = sqlite3.Row
            ensure_kc_registry_table(conn)
            ensure_encoding_ladder_tables(conn)
            for r in conn.execute("SELECT kc_id, initial_prior FROM kc_registry WHERE initial_prior IS NOT NULL"):
                kc_priors[str(r["kc_id"])] = float(r["initial_prior"])
            drow = conn.execute(
                "SELECT questions_json FROM practice_cold_start_diagnostics WHERE material_id = ?",
                (mid,),
            ).fetchone()
            if drow and drow["questions_json"]:
                for q in json.loads(drow["questions_json"]):
                    uloc = int(q.get("unit_locator") or 0)
                    if uloc > 0 and q.get("kc_id") and uloc not in diag_by_loc:
                        diag_by_loc[uloc] = (str(q["kc_id"]), str(q.get("kc_label") or ""))

    path_id = f"mat_{mid}"
    kps: list[Any] = []
    unit_to_kp: dict[str, str] = {}
    mastery_levels: dict[str, float] = {}
    prev_id = ""
    seen_kc_ids: set[str] = set()

    for idx, (loc, label, excerpt) in enumerate(sections, 1):
        if loc in diag_by_loc and diag_by_loc[loc][0] not in seen_kc_ids:
            kc_id, diag_lbl = diag_by_loc[loc]
            kp_label = diag_lbl or label
        else:
            kc_id, resolved_lbl = resolve_canonical_kc_id(
                db_path,
                raw_tag=label,
                section_title=label,
                material_title=mat_title,
            )
            if not kc_id or kc_id in seen_kc_ids:
                kc_id = f"kc_mat_{mid[:8]}_{idx}"
            kp_label = resolved_lbl or label
        seen_kc_ids.add(kc_id)
        unit_to_kp[str(loc)] = kc_id
        is_proc = bool(re.search(r"(\$|\\frac|\\int|\\sum|求导|方程|计算|积分|算法|复杂度)", f"{kp_label} {excerpt}"))
        kp_type = KnowledgeType.PROCEDURE if is_proc else KnowledgeType.CONCEPT
        kps.append(
            KnowledgePoint(
                id=kc_id,
                name=kp_label[:64],
                type=kp_type,
                module_id="mod_spine_1",
                prerequisite_ids=[prev_id] if prev_id else [],
                topic_source_ids=[f"src_{mid[:12]}"],
            )
        )
        prior_val = kc_priors.get(kc_id)
        if prior_val is not None:
            mastery_levels[kc_id] = round(min(0.65, max(0.05, prior_val)), 3)
        prev_id = kc_id

    lstore = LearningStore()
    progress = LearningProgress(
        book_id=path_id,
        name=mat_title,
        source_grounded=True,
        modules=[
            LearningModule(
                id="mod_spine_1",
                name=f"{mat_title} · 核心章节主线" if zh else f"{mat_title} · Chapter Spine",
                objective=(
                    "按章节完成精读、1 题通关核验与间隔复习，贯通整本教材"
                    if zh
                    else "Master each section through active reading, 1-question gates, and spaced review"
                ),
                order=0,
                knowledge_points=kps,
            )
        ],
        mastery_levels=mastery_levels,
    )
    lstore.save(progress)
    lstore.put_topic(
        TopicMetadata(
            path_id=path_id,
            goal=mat_title,
            description=(
                "由精读教材自动构建的章节通关主线" if zh else "Auto-generated chapter mastery spine from reading material"
            ),
            emoji="📘",
        ),
        [
            TopicSource(
                id=f"src_{mid[:12]}",
                kind=TopicSourceKind.BOOK,
                source_id=mid,
                label=mat_title,
                excerpt=sections[0][2][:600],
                metadata={"unit_map": unit_to_kp},
            )
        ],
    )

    if db_path.exists():
        now = time.time()
        with closing(sqlite3.connect(db_path, timeout=6)) as conn, conn:
            ensure_kc_registry_table(conn)
            for kp in kps:
                conn.execute(
                    """INSERT INTO kc_registry(kc_id, label, source_path_id, updated_at)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT(kc_id) DO UPDATE SET
                        source_path_id = CASE WHEN kc_registry.source_path_id = '' THEN excluded.source_path_id ELSE kc_registry.source_path_id END,
                        updated_at = excluded.updated_at""",
                    (kp.id, kp.name, path_id, now),
                )
    return path_id


def complete_reading_unit_checkpoint(
    db_path: Path,
    *,
    material_id: str,
    locator: int = 1,
    check_id: str = "",
    language: str = "zh",
) -> dict[str, Any]:
    """Round 67 P0.3 (Q5): When learner passes the inline Reading `1题通关` gate on unit `locator`,
    advance that unit's KP on the linked Mastery Spine and return the next unmastered chapter."""
    from deeptutor.learning import policy as learning_policy
    from deeptutor.learning.models import KnowledgeType
    from deeptutor.learning.storage import LearningStore
    from deeptutor.multi_user.learning_access import (
        assert_learning_material,
        assert_learning_surface,
    )

    from .closed_loop_engine import ensure_closed_loop_tables
    from .storage import initialize_practice

    mid = (material_id or "").strip()
    target_loc = int(locator)
    assert_learning_surface("reading")
    assert_learning_material(mid)
    if not check_id:
        raise LookupError("A passed reading checkpoint is required")
    with closing(sqlite3.connect(db_path, timeout=6)) as conn, conn:
        initialize_practice(conn)
        ensure_closed_loop_tables(conn)
        receipt = conn.execute(
            """SELECT e.outcome_json FROM practice_micro_checks q
            JOIN practice_review_events e ON e.entry_id=q.committed_entry_id
            WHERE e.request_id=? AND e.undone_at IS NULL AND q.check_id=?
              AND q.material_id=? AND q.locator=? AND q.turn_id=?""",
            (f"mc:{check_id}", check_id, mid, target_loc, f"reading_brief:{mid}:{target_loc}"),
        ).fetchone()
    outcome = json.loads(receipt[0]) if receipt else {}
    if outcome.get("correct") is not True or outcome.get("pending_confirmation"):
        raise LookupError("A passed reading checkpoint is required")

    path_id = ensure_material_mastery_spine(
        db_path,
        material_id=mid,
        language=language,
        allow_single_unit=True,
    )
    if not path_id:
        raise LookupError(f"Could not resolve curriculum spine for material {mid}")

    lstore = LearningStore()
    topic = lstore.get_topic(path_id)
    unit_map: dict[str, str] = {}
    if topic and topic.metadata.status == "active":
        for source in topic.sources:
            if source.kind == "book" and source.source_id == mid and source.available:
                unit_map = dict((source.metadata or {}).get("unit_map") or {})
                if unit_map:
                    break

    matched_kp_id = unit_map.get(str(target_loc), "")
    if not matched_kp_id and unit_map:
        nearest_loc = min(
            (int(k) for k in unit_map if str(k).isdigit()),
            key=lambda u: abs(u - target_loc),
            default=0,
        )
        if nearest_loc > 0:
            matched_kp_id = unit_map.get(str(nearest_loc), "")
    if not matched_kp_id:
        raise LookupError("The reading unit is not linked to a curriculum objective")

    now = time.time()
    matched_kp_name = ""

    def _apply(tx: Any) -> None:
        nonlocal matched_kp_id, matched_kp_name
        prog = tx.progress
        all_kps = [kp for mod in prog.modules for kp in mod.knowledge_points]
        target_kp = next((kp for kp in all_kps if kp.id == matched_kp_id), None)
        if target_kp is None:
            raise LookupError("The reading unit is no longer linked to a curriculum objective")
        matched_kp_name = target_kp.name
        if target_kp.id in prog.explained_objectives and learning_policy.is_mastered(prog, target_kp):
            return
        prog.explained_objectives[target_kp.id] = {
            "summary": f"Completed Reading Section {target_loc} 1-question gate",
            "timestamp": now,
        }
        if target_kp.type in {KnowledgeType.CONCEPT, KnowledgeType.DESIGN}:
            prog.qualitative_mastery[target_kp.id] = True
            prog.mastery_levels[target_kp.id] = 1.0
        else:
            prog.mastery_levels[target_kp.id] = max(0.92, float(prog.mastery_levels.get(target_kp.id) or 0.0))
        tx.touch()

    lstore.mutate(path_id, _apply)
    updated = lstore.load(path_id)
    if updated is None:
        raise LookupError(f"Missing mastery spine {path_id}")
    nxt = learning_policy.next_objective(updated, now=now)
    return {
        "path_id": path_id,
        "kp_id": matched_kp_id,
        "kp_name": matched_kp_name,
        "mastered": True,
        "next_kp_id": nxt.knowledge_point_id,
        "next_kp_name": nxt.knowledge_point_name,
        "complete": nxt.action == "completed",
    }
