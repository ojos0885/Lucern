"""Cognitive lenses (analogy, steelman, stakes, visual_sketch, paper_spine), risk backoff & deterministic audits."""

from __future__ import annotations

from collections.abc import Sequence
import re
from typing import Any, Literal

CognitiveLensId = Literal["analogy", "steelman", "stakes", "visual_sketch", "paper_spine"]
TrackKind = Literal["textbook", "paper"]

LENS_SYSTEM_PROMPTS: dict[str, dict[str, str]] = {
    "zh": {
        "analogy": (
            "【认知透镜：类比讲透 (analogy)】\n"
            "用学习者熟悉的日常或个人世界观场景（<=250字）直觉映射当前概念的核心机制。\n"
            "要求：\n"
            "1. 严禁省去精确前提；若涉及严格定理/公式/法条/定量条件，首句先忠实陈述原文精确约束。\n"
            "2. 末尾必须单独输出 `> [!WARN] 类比边界：` 提示块，具体点名原文 1–2 个数学/逻辑/条件术语说明类比在何处失效（严禁「仅供参考/类比都有局限」等空泛套话）。"
        ),
        "steelman": (
            "【认知透镜：双边最强论证 (steelman)】\n"
            "针对选段观点或方法权衡输出结构化三段：\n"
            "1. **正方最强论证**：给出最有力支撑理由并标注 `[p.N]` 原文页码锚点；\n"
            "2. **反方最强质疑**：给出最强反例、适用边界或审稿人质疑（标注 `[p.N]`；若属学科通识边界请标 `[补充]`；论文轨若有 OpenReview 意见请优先融入）；\n"
            "3. **决策分水岭**：1 句话点明在什么条件下该采纳或放弃该方法。"
        ),
        "stakes": (
            "【认知透镜：为什么重要 · 危机与代价 (stakes)】\n"
            "在 <=220 字内讲清两件事，并尽量保留 `[p.N]` 原文页码锚点：\n"
            "1. **诞生危机**：它当年是为了解决什么真实瓶颈、失灵或计算/理论危机而出现的；\n"
            "2. **误用代价**：如果忽略其前提条件或用错场景，会引发什么具体的工程、科研或实务后果。"
        ),
        "visual_sketch": (
            "【认知透镜：一键结构图解 (visual_sketch)】\n"
            "严禁调用外部生图工具。只输出 1 段简洁的 Mermaid 代码块（`flowchart TD` / `flowchart LR` / `sequenceDiagram`），"
            "严格控制总节点数 **<= 12 个**，节点标签用双引号包裹且不含 HTML 标签；并在图下方用 2 句话说明核心因果流向。"
        ),
        "paper_spine": (
            "【认知透镜：论文脊柱 (paper_spine)】\n"
            "用结构化 4 段拆解论文核心推进主干，每一段都必须附带 `[p.N]` 原文页码锚点（原文未报告处显式标注 `[未提及/缺口]`，严禁脑补或虚构）：\n"
            "1. **瓶颈**：前人方法或现有理论面临什么具体卡点或失效模式（必附 `[p.N]`）；\n"
            "2. **隐含假设**：前人工作或本文方案暗含了什么关键前提假设（必附 `[p.N]`）；\n"
            "3. **破局支点**：本文通过什么核心机制或洞见打破上述假设或瓶颈（必附 `[p.N]`）；\n"
            "4. **证据缺口**：哪些假设仍缺乏消融、对照或充分实证边界（必附 `[p.N]`；未报告处标 `[未提及/缺口]`）。"
        ),
    },
    "en": {
        "analogy": (
            "[Cognitive Lens: Analogy]\n"
            "Map the core mechanism to a familiar everyday or personal worldview scenario (<=180 words).\n"
            "Requirements:\n"
            "1. Never drop exact preconditions; if strict theorems, equations, statutes, or quantitative bounds apply, state the exact source condition first.\n"
            "2. End with a mandatory `> [!WARN]` boundary block citing 1–2 concrete mathematical, logical, or domain terms from the source where the analogy breaks down (no generic clichés)."
        ),
        "steelman": (
            "[Cognitive Lens: Steelman]\n"
            "Present a balanced 3-part synthesis for the selected claim or trade-off:\n"
            "1. **Strongest Case For**: best supporting argument anchored with `[p.N]` page citations;\n"
            "2. **Strongest Counter-Case / Objection**: strongest limitation, counterexample, or reviewer critique (`[p.N]` or `[Supplement]`; integrate OpenReview critiques when on the paper track);\n"
            "3. **Decision Watershed**: 1 sentence specifying when to adopt vs. avoid this approach."
        ),
        "stakes": (
            "[Cognitive Lens: Stakes & Origin Crisis]\n"
            "Explain concisely (<=160 words) with `[p.N]` page anchors:\n"
            "1. **Origin Crisis**: what concrete bottleneck, paradox, or failure mode motivated this idea;\n"
            "2. **Cost of Misuse**: what specific engineering, research, or practical failure occurs if its assumptions are violated."
        ),
        "visual_sketch": (
            "[Cognitive Lens: Visual Sketch]\n"
            "Do NOT call image-generation tools. Output ONE concise Mermaid block (`flowchart TD`, `flowchart LR`, or `sequenceDiagram`) "
            "with strictly **<= 12 nodes**, double-quoted node labels, and zero HTML tags, followed by a 2-sentence causal reading guide."
        ),
        "paper_spine": (
            "[Cognitive Lens: Paper Spine (paper_spine)]\n"
            "Decompose the paper's core intellectual spine into 4 structured sections; EVERY section MUST carry `[p.N]` page citations "
            "(mark `[Gap/Not reported]` where absent—never fabricate):\n"
            "1. **Bottleneck**: What concrete failure mode or bottleneck in prior work this paper targets (mandatory `[p.N]`);\n"
            "2. **Implicit Assumption**: What hidden premise prior work or this method relies on (mandatory `[p.N]`);\n"
            "3. **Breakthrough Pivot**: The key mechanism or insight that breaks that assumption or bottleneck (mandatory `[p.N]`);\n"
            "4. **Evidence Gap**: Which assumptions lack ablations, controls, or empirical/theoretical proof (mandatory `[p.N]`, or `[Gap/Not reported]`)."
        ),
    },
}

HIGH_RISK_DOMAIN_PATTERNS: tuple[re.Pattern[str], ...] = (
    # Medical / clinical / pharmacology
    re.compile(
        r"\b(?:dosage|dose|mg/kg|contraindicat\w*|prescription|clinical\s+diagnos\w*|"
        r"adverse\s+reaction|toxicity|lethal\s+dose|insulin|chemotherapy|antibiotic\s+regimen)\b",
        re.IGNORECASE,
    ),
    re.compile(r"(?:剂量|给药|禁忌症?|临床诊断|处方药?|不良反应|毒性|致死量|化疗|胰岛素)"),
    # Legal / statutory / compliance / liability
    re.compile(
        r"\b(?:statute|statutory|legal\s+liability|fiduciary|malpractice|indemnit\w*|"
        r"breach\s+of\s+contract|felony|misdemeanor|regulatory\s+compliance)\b",
        re.IGNORECASE,
    ),
    re.compile(r"(?:法条|法律责任|刑法|民法典|违约责任|行政处罚|合规审查|信托责任|侵权责任|诉讼时效)"),
    # Financial / tax / leveraged trading
    re.compile(
        r"\b(?:tax\s+(?:deduction|evasion|filing)|margin\s+call|leverage\s+ratio|"
        r"insolvency|securities\s+fraud|capital\s+adequacy)\b",
        re.IGNORECASE,
    ),
    re.compile(r"(?:税务筹划|偷税|逃税|强平线|杠杆率|破产清算|证券欺诈|资本充足率|合规披露)"),
    # Safety-critical / biohazard / exploit / structural
    re.compile(
        r"\b(?:biohazard|radiation\s+exposure|zero-day\s+exploit|privilege\s+escalation|"
        r"remote\s+code\s+execution|structural\s+load\s+limit|explosive)\b",
        re.IGNORECASE,
    ),
    re.compile(r"(?:生物危害|辐射剂量|漏洞利用|提权|远程代码执行|承重极限|爆破作业|剧毒物质)"),
    # Strict formal proof / quantitative experimental threshold
    re.compile(
        r"(?:严格证明|充分必要条件|定量实验阈值|p\s*<\s*0\.0[015]|置信区间\s*9[59]%)",
        re.IGNORECASE,
    ),
)

_CLICHE_WARN_RE = re.compile(
    r"(?:this\s+is\s+just\s+a\s+simplified\s+analogy|simplified\s+analogy|"
    r"has\s+(?:its\s+)?limitations|for\s+intuition\s+only|not\s+(?:an?\s+)?exact|"
    r"merely\s+an\s+analogy|every\s+analogy\s+breaks\s+down|"
    r"仅供参考|仅作类比|类比都有局限|存在局限|不能完全等同|简化理解)",
    re.IGNORECASE,
)

_WARN_BLOCK_RE = re.compile(
    r"(?im)^>\s*\[!WARN\][^\n]*(?:\n>[ \t]*[^\n]*)*"
)

_EN_STOPWORDS = frozenset(
    {
        "about",
        "across",
        "after",
        "against",
        "also",
        "although",
        "analogy",
        "around",
        "because",
        "before",
        "between",
        "both",
        "breaks",
        "could",
        "does",
        "down",
        "each",
        "every",
        "from",
        "have",
        "into",
        "just",
        "like",
        "limitations",
        "more",
        "most",
        "only",
        "other",
        "over",
        "should",
        "simplified",
        "some",
        "such",
        "than",
        "that",
        "their",
        "them",
        "then",
        "there",
        "these",
        "they",
        "this",
        "those",
        "through",
        "under",
        "unlike",
        "used",
        "using",
        "very",
        "warn",
        "were",
        "what",
        "when",
        "where",
        "which",
        "while",
        "will",
        "with",
        "would",
    }
)

_ZH_STOPWORDS = frozenset(
    {
        "如果",
        "但是",
        "因为",
        "所以",
        "可以",
        "这个",
        "那个",
        "以及",
        "或者",
        "而且",
        "通过",
        "进行",
        "需要",
        "应该",
        "没有",
        "不是",
        "就是",
        "一种",
        "一个",
        "类比",
        "边界",
        "注意",
        "局限",
        "仅供参考",
    }
)


def detect_high_risk_domain(text: str, selection_excerpt: str = "") -> bool:
    """Return True when the query or excerpt touches high-risk/high-precision domains."""
    combined = f"{text or ''}\n{selection_excerpt or ''}".strip()
    if not combined:
        return False
    return any(pattern.search(combined) for pattern in HIGH_RISK_DOMAIN_PATTERNS)


def build_cognitive_lens_prompt_block(
    lens: str,
    *,
    language: str = "zh",
    track: str = "textbook",
    selection_excerpt: str = "",
    openreview_summary: str = "",
    citation_stance_summary: str = "",
    high_risk: bool | None = None,
) -> tuple[str, bool]:
    """Compile a bounded Zone-C prompt block for a cognitive lens and return ``(block, is_high_risk)``."""
    if lens not in ("analogy", "steelman", "stakes", "visual_sketch", "paper_spine"):
        raise ValueError(f"Unsupported cognitive lens: {lens!r}")

    zh = str(language or "zh").lower().startswith("zh")
    lang_key = "zh" if zh else "en"
    is_high_risk = (
        bool(high_risk)
        if high_risk is not None
        else detect_high_risk_domain("", selection_excerpt)
    )

    parts: list[str] = []
    if is_high_risk:
        parts.append(
            "【高风险/高精度领域退避】选段涉及医疗、法律、金融、高危工程或严格定量/证明约束："
            "首句必须先忠实陈述原文精确条件与约束，再展开透镜分析，严禁淡化风险或省略前提。"
            if zh
            else "[High-Risk / High-Precision Domain Backoff] This excerpt involves medical, legal, financial, "
            "safety-critical, or strict formal constraints: state the exact original conditions verbatim FIRST "
            "before applying the lens; never soften risk or omit preconditions."
        )

    parts.append(LENS_SYSTEM_PROMPTS[lang_key][lens])

    if track == "paper":
        parts.append(
            "【论文轨要求】尽量附 `[p.N]` 页码锚点，聚焦方法假设与实验证据，勿虚构未出现的指标。"
            if zh
            else "[Paper Track] Anchor claims with `[p.N]` page citations; focus on method assumptions and empirical evidence."
        )
        clean_openreview = str(openreview_summary or "").strip()[:600]
        if clean_openreview and lens in ("steelman", "paper_spine"):
            safe_openreview = clean_openreview.replace("<", "\\u003c").replace(">", "\\u003e")
            parts.append(f'<openreview_summary untrusted_data="true">{safe_openreview}</openreview_summary>')
        clean_stance = str(citation_stance_summary or "").strip()[:600]
        if clean_stance and lens == "steelman":
            safe_stance = clean_stance.replace("<", "\\u003c").replace(">", "\\u003e")
            parts.append(
                f'<citation_stance_evidence untrusted_data="true">{safe_stance}</citation_stance_evidence>'
            )

    clean_excerpt = str(selection_excerpt or "").strip()[:800]
    if clean_excerpt:
        safe_excerpt = clean_excerpt.replace("<", "\\u003c").replace(">", "\\u003e")
        parts.append(f'<lens_selection untrusted_data="true">{safe_excerpt}</lens_selection>')

    return "\n\n".join(parts), is_high_risk


def _extract_source_terms(source_excerpt: str) -> list[str]:
    terms: list[str] = []
    seen: set[str] = set()
    for word in re.findall(r"[A-Za-z][A-Za-z0-9_-]{2,}", source_excerpt or ""):
        low = word.casefold()
        if low in _EN_STOPWORDS or low in seen:
            continue
        seen.add(low)
        terms.append(word)
    for seg in re.findall(r"[\u4e00-\u9fff]{2,}", source_excerpt or ""):
        if seg in _ZH_STOPWORDS:
            continue
        if len(seg) <= 4:
            if seg not in seen:
                seen.add(seg)
                terms.append(seg)
        else:
            for i in range(0, len(seg) - 1):
                bg = seg[i : i + 2]
                if bg not in _ZH_STOPWORDS and bg not in seen:
                    seen.add(bg)
                    terms.append(bg)
    return terms[:32]


def audit_analogy_boundary(
    text: str,
    *,
    source_excerpt: str = "",
    source_terms: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Deterministic zero-LLM audit verifying an analogy contains a grounded ``> [!WARN]`` block."""
    raw = str(text or "")
    matches = list(_WARN_BLOCK_RE.finditer(raw))
    if not matches:
        return {
            "passed": False,
            "reason": "missing_warn_block",
            "warn_block": "",
            "matched_terms": [],
        }

    warn_block = "\n".join(m.group(0) for m in matches)
    warn_body = re.sub(r"(?im)^>\s*(?:\[!WARN\]\s*)?", "", warn_block).strip()
    warn_body_clean = re.sub(r"^(?:类比边界|analogy\s+boundary)\s*[:：]?\s*", "", warn_body, flags=re.I).strip()
    if len(warn_body_clean) < 8:
        return {
            "passed": False,
            "reason": "empty_warn_block",
            "warn_block": warn_block,
            "matched_terms": [],
        }

    candidate_terms: list[str] = []
    if source_terms is not None:
        candidate_terms.extend(str(t).strip() for t in source_terms if str(t).strip())
    if source_excerpt:
        for term in _extract_source_terms(source_excerpt):
            if term not in candidate_terms:
                candidate_terms.append(term)

    warn_fold = warn_body_clean.casefold()
    matched_terms: list[str] = []
    for term in candidate_terms:
        t_fold = term.casefold()
        if t_fold in warn_fold:
            matched_terms.append(term)

    stripped_cliche = _CLICHE_WARN_RE.sub("", warn_body_clean)
    stripped_cliche = re.sub(r"[\s.,;:!?，。；：！？\-—()\[\]]+", "", stripped_cliche)
    is_cliche_only = bool(_CLICHE_WARN_RE.search(warn_body_clean)) and len(stripped_cliche) < 12

    if candidate_terms and not matched_terms:
        return {
            "passed": False,
            "reason": (
                "cliche_warn_without_source_grounding"
                if _CLICHE_WARN_RE.search(warn_body_clean)
                else "warn_missing_source_grounding"
            ),
            "warn_block": warn_block,
            "matched_terms": [],
        }

    if is_cliche_only:
        return {
            "passed": False,
            "reason": "cliche_warn_without_source_grounding",
            "warn_block": warn_block,
            "matched_terms": matched_terms,
        }

    return {
        "passed": True,
        "reason": "ok",
        "warn_block": warn_block,
        "matched_terms": matched_terms,
    }


_MERMAID_FENCE_RE = re.compile(r"```mermaid\s*\n(.*?)```", re.DOTALL | re.IGNORECASE)
_MERMAID_HEADER_RE = re.compile(r"^\s*(?:flowchart|graph|sequenceDiagram)\b", re.IGNORECASE)
_MERMAID_EDGE_RE = re.compile(
    r"(?:<-->|<--|-->|-\.->|-\.-|==>|===|---|--x|--o|~~>|-->>|->>|->)"
)
_MERMAID_SKIP_LINE_RE = re.compile(
    r"^\s*(?:%%|flowchart\b|graph\b|sequenceDiagram\b|subgraph\b|end\b|direction\b|"
    r"style\b|classDef\b|class\b|linkStyle\b|click\b|title\b|accTitle\b|accDescr\b|"
    r"note\b|loop\b|alt\b|else\b|opt\b|par\b|and\b|critical\b|rect\b|activate\b|deactivate\b)",
    re.IGNORECASE,
)
_NODE_ID_PATTERN = r"[A-Za-z_][A-Za-z0-9_]*(?:-[A-Za-z0-9_]+)*"
_NODE_ID_RE = re.compile(rf"^({_NODE_ID_PATTERN})")


def _extract_node_id(segment: str) -> str | None:
    cleaned = segment.strip()
    if not cleaned:
        return None
    # Strip trailing :::class annotations when bare
    cleaned = cleaned.split(":::", 1)[0].strip()
    m = _NODE_ID_RE.match(cleaned)
    if not m:
        return None
    ident = m.group(1)
    if ident.lower() in {"end", "subgraph", "flowchart", "graph", "sequencediagram", "direction"}:
        return None
    return ident


def validate_visual_sketch_mermaid(mermaid_text: str) -> dict[str, Any]:
    """Validate L1 Mermaid visual_sketch strictly has ``1 <= node_count <= 12`` nodes."""
    raw = str(mermaid_text or "").strip()
    fence = _MERMAID_FENCE_RE.search(raw)
    body = fence.group(1).strip() if fence else raw

    lines = [ln.strip() for ln in body.splitlines() if ln.strip()]
    is_sequence = any(re.match(r"^\s*sequenceDiagram\b", ln, re.IGNORECASE) for ln in lines)
    has_header = any(_MERMAID_HEADER_RE.match(ln) for ln in lines)
    has_edges = any(_MERMAID_EDGE_RE.search(ln) for ln in lines)

    if not (has_header or has_edges):
        return {
            "valid": False,
            "node_count": 0,
            "max_nodes": 12,
            "nodes": [],
        }

    nodes: set[str] = set()
    for raw_line in lines:
        # Strip inline %% comments
        line = raw_line.split("%%", 1)[0].strip()
        if not line:
            continue
        for stmt in line.split(";"):
            stmt = stmt.strip()
            if not stmt or _MERMAID_SKIP_LINE_RE.match(stmt):
                continue
            if is_sequence:
                part_m = re.match(rf"^(?:participant|actor)\s+({_NODE_ID_PATTERN})", stmt, re.I)
                if part_m:
                    nodes.add(part_m.group(1))
                    continue
                seq_m = re.match(
                    rf"^({_NODE_ID_PATTERN})\s*(?:-->>|->>|-->|->|--x|-x)\s*[+-]?({_NODE_ID_PATTERN})",
                    stmt,
                )
                if seq_m:
                    nodes.add(seq_m.group(1))
                    nodes.add(seq_m.group(2))
                continue

            # Remove quoted text inside brackets/labels so edge operators inside strings don't split
            # Also normalize `-- label -->` / `-->|label|` edge annotations
            normalized = re.sub(r'"[^"]*"', '""', stmt)
            normalized = re.sub(r"\|[^|]*\|", " ", normalized)
            normalized = re.sub(r"\s+--\s+[^-\n]+?\s+(-->|<-->)", r" \1 ", normalized)
            normalized = re.sub(r"\s+-\.\s+[^.\n]+?\s+(\.->)", r" \1 ", normalized)

            if _MERMAID_EDGE_RE.search(normalized):
                segments = _MERMAID_EDGE_RE.split(normalized)
                for seg in segments:
                    nid = _extract_node_id(seg)
                    if nid:
                        nodes.add(nid)
            elif re.match(r"^[A-Za-z_][A-Za-z0-9_-]*\s*[\[\(\{]", normalized):
                nid = _extract_node_id(normalized)
                if nid:
                    nodes.add(nid)

    sorted_nodes = sorted(nodes)
    node_count = len(sorted_nodes)
    return {
        "valid": 1 <= node_count <= 12,
        "node_count": node_count,
        "max_nodes": 12,
        "nodes": sorted_nodes,
    }


_PAGE_CITATION_RE = re.compile(r"\[p\.?\s*\d+(?:\s*[-–,]\s*(?:p\.?\s*)?\d+)*\]", re.IGNORECASE)
_PAPER_SPINE_SECTIONS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("bottleneck", re.compile(r"(?:瓶颈|bottleneck)", re.IGNORECASE)),
    ("implicit_assumption", re.compile(r"(?:隐含假设|implicit\s+assumption)", re.IGNORECASE)),
    ("breakthrough_pivot", re.compile(r"(?:破局支点|breakthrough\s+pivot)", re.IGNORECASE)),
    ("evidence_gap", re.compile(r"(?:证据缺口|evidence\s+gap)", re.IGNORECASE)),
)


def audit_paper_spine_response(text: str) -> dict[str, Any]:
    """Deterministic zero-LLM audit verifying 4-stage paper_spine structure and ``[p.N]`` citations."""
    raw = str(text or "").strip()
    citations = _PAGE_CITATION_RE.findall(raw)
    missing_sections = [name for name, pattern in _PAPER_SPINE_SECTIONS if not pattern.search(raw)]

    if missing_sections:
        return {
            "passed": False,
            "reason": "missing_spine_sections",
            "citations": citations,
            "missing_sections": missing_sections,
        }
    if not citations:
        return {
            "passed": False,
            "reason": "missing_page_citations",
            "citations": [],
            "missing_sections": [],
        }
    return {
        "passed": True,
        "reason": "ok",
        "citations": citations,
        "missing_sections": [],
    }


__all__ = [
    "CognitiveLensId",
    "HIGH_RISK_DOMAIN_PATTERNS",
    "LENS_SYSTEM_PROMPTS",
    "TrackKind",
    "audit_analogy_boundary",
    "audit_paper_spine_response",
    "build_cognitive_lens_prompt_block",
    "detect_high_risk_domain",
    "validate_visual_sketch_mermaid",
]
