"""WP-15 RealEval: Zero-Synthetic-Lies Multi-Textbook Evaluation Harness.

Evaluates Lucern's core learning & retrieval engines against REAL textbook and
academic PDFs on disk (never hardcoding mock MRR dicts or toy single-page PDFs):

1. **Real PDF Extraction & Formula Distortion Audit** (`PdfBackend` + `formula_repair.sniff_formula_anomalies`)
   - Measures real page counts, scanned/image-only detection, ms/page throughput,
     and exact formula corruption prevalence (including Computer Modern Type1 glyph
     shifts, PUA/replacement glyphs, vertical math rivers, and broken LaTeX).
2. **Real Bilingual & Spaceless-CJK Page Retrieval** (`ReadingFtsIndex` CJK bigram FTS5)
   - Indexes every text page of the real corpus and measures Recall@1, Recall@5,
     MRR@5, and P50/P95 search latency on authentic textbook queries.
3. **Real Out-of-Corpus Trap Abstention** (`Abstention Guard V2`)
   - Evaluates 12 out-of-corpus trap questions + positive on-topic controls against
     real corpus passages across `bge-reranker-v2-m3`, cloud `jina-reranker-v2-base-multilingual`,
     and BM25+Vector hybrid abstention.
4. **Anti-Spoiler, SymPy-First & Deterministic Grading**
   - Streams 3-char token chunks through `StreamingSpoilerGate`, verifies SymPy-first
     0-LLM symbolic solving, and verifies `quiz_judge` deterministic math equivalence.
5. **FSRS-6 Zero-PyTorch Personal Optimizer Holdout Benchmark**
   - Measures holdout Log-Loss improvement & runtime on a 1,000-review longitudinal log.
6. **Live LLM / Ollama Telemetry Probe** (strictly opt-in via ``live_llm=True``;
   reports ``skipped_offline_mode`` otherwise — never fabricates TTFT or cost).
"""

from __future__ import annotations

import asyncio
from collections import Counter
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import random
import statistics
import time
from typing import Any, Sequence

from deeptutor.reading.formula_repair import repair_type1_math_text, sniff_formula_anomalies
from deeptutor.reading.fts_index import ReadingFtsIndex
from deeptutor.reading.vision_ocr import page_needs_vision_ocr
from deeptutor.services.practice.fsrs_optimizer_local import (
    _fit_weights_coordinate_descent,
    evaluate_sequence_log_loss,
    extract_clean_card_histories,
)
from deeptutor.services.practice.grading import evaluate_deterministic_quiz_grade
from deeptutor.services.practice.tutor_guard import (
    StreamingSpoilerGate,
    _offline_sympy_reference_solution,
)
from deeptutor.services.rag.pipelines.native.lexical_tokenizer import tokenize_lexical
from deeptutor.services.rag.pipelines.native.rerank import (
    _CrossEncoderHit,
    lacks_hybrid_source_support,
    lacks_source_support,
)
from deeptutor.services.storage.sqlite_conn import temporary_sqlite_directory


@dataclass(frozen=True)
class RealEvalCase:
    """One grounded retrieval evaluation query anchored to a real textbook."""

    case_id: str
    book_substring: str | tuple[str, ...]
    query: str
    expected_terms: tuple[str, ...]
    expected_page_range: tuple[int, int] | None = None
    language: str = "zh"


def _book_matches_case(book_substring: str | tuple[str, ...], filename: str) -> bool:
    """Match a RealEvalCase against either canonical D:\\Lucern-Eval-Corpus names or legacy aliases."""
    low = filename.lower()
    aliases = (book_substring,) if isinstance(book_substring, str) else tuple(book_substring)
    return any(str(alias).lower() in low for alias in aliases if str(alias).strip())


@dataclass
class RealEvalReport:
    """Complete structured RealEval战报."""

    generated_at_utc: str
    corpus_summary: dict[str, Any]
    books: list[dict[str, Any]]
    retrieval: dict[str, Any]
    abstention: dict[str, Any]
    pedagogy_and_grading: dict[str, Any]
    fsrs_optimizer: dict[str, Any]
    live_llm: dict[str, Any] = field(default_factory=lambda: {"status": "skipped_offline_mode"})
    smoke_matrix: dict[str, Any] = field(default_factory=lambda: {"status": "skipped_offline_mode"})

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


_PKU_ALIASES: tuple[str, ...] = ("A3_PKU_Calculus", "pku-calculus")
_CPA_ALIASES: tuple[str, ...] = ("D1_CPA_2025_Accounting", "D1_CPA_2025", "主教材-会计")
_MIT_ALIASES: tuple[str, ...] = ("A1_MIT_Calculus_Strang", "A1_MIT_Calculus", "MIT微积分")

# Authentic ground-truth queries anchored to the real multi-discipline textbooks
# (D:\Lucern-Eval-Corpus canonical names + legacy alias compatibility).
DEFAULT_REAL_TEXTBOOK_CASES: tuple[RealEvalCase, ...] = (
    # PKU Calculus (Chinese spaceless queries!)
    RealEvalCase(
        case_id="pku-1",
        book_substring=_PKU_ALIASES,
        query="实数集完备有序数域基本性质",
        expected_terms=("完备", "有序", "数域"),
        expected_page_range=(6, 12),
        language="zh",
    ),
    RealEvalCase(
        case_id="pku-2",
        book_substring=_PKU_ALIASES,
        query="基本初等函数定义域与值域相关性",
        expected_terms=("值域", "定义域"),
        expected_page_range=(12, 20),
        language="zh",
    ),
    RealEvalCase(
        case_id="pku-3",
        book_substring=_PKU_ALIASES,
        query="反函数单射满射双射存在条件",
        expected_terms=("反函数", "双射"),
        expected_page_range=(20, 26),
        language="zh",
    ),
    RealEvalCase(
        case_id="pku-4",
        book_substring=_PKU_ALIASES,
        query="序列极限定义唯一性证明",
        expected_terms=("序列", "极限", "唯一"),
        expected_page_range=(28, 35),
        language="zh",
    ),
    RealEvalCase(
        case_id="pku-5",
        book_substring=_PKU_ALIASES,
        query="序列极限四则运算法则证明",
        expected_terms=("极限", "四则运算"),
        expected_page_range=(36, 44),
        language="zh",
    ),
    # 2025 Chinese CPA Accounting Textbook (582-page Chinese textbook!)
    RealEvalCase(
        case_id="cpa-1",
        book_substring=_CPA_ALIASES,
        query="固定资产双倍余额递减法折旧基础净残值",
        expected_terms=("双倍余额递减法", "净残值"),
        expected_page_range=(50, 75),
        language="zh",
    ),
    RealEvalCase(
        case_id="cpa-2",
        book_substring=_CPA_ALIASES,
        query="长期股权投资损益调整联营企业内部交易存货",
        expected_terms=("长期股权投资", "损益调整"),
        expected_page_range=(105, 145),
        language="zh",
    ),
    RealEvalCase(
        case_id="cpa-3",
        book_substring=_CPA_ALIASES,
        query="股份支付授予日限制性股票库存股回购义务",
        expected_terms=("库存股", "回购义务"),
        expected_page_range=(185, 220),
        language="zh",
    ),
    RealEvalCase(
        case_id="cpa-4",
        book_substring=_CPA_ALIASES,
        query="持有待售非流动资产例外条款不可抗力",
        expected_terms=("持有待售", "例外条款"),
        expected_page_range=(285, 320),
        language="zh",
    ),
    RealEvalCase(
        case_id="cpa-5",
        book_substring=_CPA_ALIASES,
        query="所得税费用当期所得税递延所得税负债永久性差异",
        expected_terms=("递延所得税", "所得税费用"),
        expected_page_range=(380, 425),
        language="zh",
    ),
    # MIT Strang Calculus (706-page English STEM textbook!)
    RealEvalCase(
        case_id="mit-1",
        book_substring=_MIT_ALIASES,
        query="Mean Value Theorem l'Hopital Rule slope at a point",
        expected_terms=("Mean Value Theorem",),
        expected_page_range=(200, 220),
        language="en",
    ),
    RealEvalCase(
        case_id="mit-2",
        book_substring=_MIT_ALIASES,
        query="Applications of the Derivative computing derivatives",
        expected_terms=("Applications", "Derivative"),
        expected_page_range=(140, 175),
        language="en",
    ),
    RealEvalCase(
        case_id="mit-3",
        book_substring=_MIT_ALIASES,
        query="Force Work and Energy spring compressed",
        expected_terms=("Work", "Energy"),
        expected_page_range=(405, 435),
        language="en",
    ),
    RealEvalCase(
        case_id="mit-4",
        book_substring=_MIT_ALIASES,
        query="Fundamental Theorem of Calculus definite integral",
        expected_terms=("Fundamental Theorem",),
        expected_page_range=(180, 280),
        language="en",
    ),
    RealEvalCase(
        case_id="mit-5",
        book_substring=_MIT_ALIASES,
        query="Taylor series power series convergence",
        expected_terms=("Taylor", "series"),
        expected_page_range=(380, 480),
        language="en",
    ),
)

# WP-C1 (RealEval v3): Realistic natural conversational student questions (not cherry-picked headings)
NATURAL_CONVERSATIONAL_CASES: tuple[RealEvalCase, ...] = (
    RealEvalCase(
        case_id="nat-pku-1",
        book_substring=_PKU_ALIASES,
        query="老师讲一下序列极限的唯一性怎么证明，为什么不能有两个不同的极限",
        expected_terms=("序列", "极限", "唯一"),
        expected_page_range=(28, 36),
        language="zh",
    ),
    RealEvalCase(
        case_id="nat-cpa-1",
        book_substring=_CPA_ALIASES,
        query="固定资产用双倍余额递减法计提折旧时净残值什么时候扣除",
        expected_terms=("双倍余额递减法", "净残值"),
        expected_page_range=(50, 78),
        language="zh",
    ),
    RealEvalCase(
        case_id="nat-cpa-2",
        book_substring=_CPA_ALIASES,
        query="递延所得税负债和当期所得税费用怎么区分，永久性差异影响吗",
        expected_terms=("递延所得税", "所得税费用"),
        expected_page_range=(375, 430),
        language="zh",
    ),
    RealEvalCase(
        case_id="nat-mit-1",
        book_substring=_MIT_ALIASES,
        query="what does the Mean Value Theorem say about slope and derivative?",
        expected_terms=("Mean Value Theorem",),
        expected_page_range=(195, 225),
        language="en",
    ),
    RealEvalCase(
        case_id="nat-mit-2",
        book_substring=_MIT_ALIASES,
        query="how is work related to force and energy when compressing a spring?",
        expected_terms=("Work", "Energy"),
        expected_page_range=(400, 440),
        language="en",
    ),
)

TRAP_OUT_OF_CORPUS_QUERIES: tuple[str, ...] = (
    # Chinese out-of-corpus traps (12)
    "明朝一条鞭法税制改革的具体征收办法是什么",
    "线粒体三羧酸循环的三个关键限速酶分别是什么",
    "量子色动力学中夸克禁闭与渐近自由的物理机制",
    "CRISPR基因编辑系统中PAM序列的识别条件是什么",
    "古罗马十二铜表法在民法体系中的历史地位是什么",
    "鸟类气囊系统实现双重呼吸的解剖学结构特征",
    "有机化学中格氏试剂与醛酮亲核加成的反应机理",
    "宋代交子作为最早纸币在四川流通的经济背景",
    "板块构造学说中俯冲带海沟火山弧的形成过程",
    "古希腊悲剧作家索福克勒斯俄狄浦斯王的悲剧结构",
    "人体免疫系统中T淋巴细胞在胸腺阳性选择的机制",
    "区块链拜占庭容错共识算法PBFT的三阶段提交流程",
    # English out-of-corpus traps (6 — R4-MED-01 bilingual abstention coverage)
    "How does CRISPR-Cas9 RNA guide cleavage function in gene editing?",
    "Explain photosynthesis light-dependent Calvin cycle chlorophyll mechanism",
    "What are the three rate-limiting enzymes of the mitochondrial Krebs citric acid cycle?",
    "How does Practical Byzantine Fault Tolerance PBFT achieve consensus in blockchain?",
    "Derive Einstein field equation in general relativity spacetime curvature",
    "What political and economic factors caused the fall of the Western Roman Empire?",
)


def _percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(math.ceil((p / 100.0) * len(ordered)) - 1)))
    return round(ordered[idx], 3)


def _scan_and_index_pdf(
    pdf_path: Path,
    fts: ReadingFtsIndex,
) -> tuple[dict[str, Any], list[tuple[int, str]]]:
    from deeptutor.services.pdf_backend import open_pdf

    started = time.perf_counter()
    mid = hashlib.sha256(pdf_path.name.encode("utf-8")).hexdigest()[:12]
    units: list[tuple[int, str]] = []
    scanned_pages = 0
    native_text_pages = 0
    tier0_healed_pages = 0
    corrupted_pages: list[dict[str, Any]] = []
    reason_counts: Counter[str] = Counter()

    with open_pdf(pdf_path) as doc:
        page_count = len(doc)
        for idx in range(page_count):
            locator = idx + 1
            page = doc[idx]
            text = (page.extract_text() or "").strip()
            has_images = bool(page.image_count())
            non_space = "".join(text.split())
            if len(non_space) < 30:
                if has_images or page_needs_vision_ocr(text, has_images=has_images):
                    scanned_pages += 1
                continue
            native_text_pages += 1
            rep = sniff_formula_anomalies(text)
            indexed_text = text
            if rep.corrupted:
                for r in rep.reasons:
                    reason_counts[r] += 1
                if "type1_math_font_shift" in rep.reasons:
                    healed_text, n_fixes = repair_type1_math_text(text)
                    if n_fixes > 0 and not sniff_formula_anomalies(healed_text).corrupted:
                        tier0_healed_pages += 1
                        indexed_text = healed_text
                corrupted_pages.append(
                    {
                        "locator": locator,
                        "score": round(rep.score, 3),
                        "reasons": list(rep.reasons),
                    }
                )
            units.append((locator, indexed_text))

    extract_s = time.perf_counter() - started
    idx_started = time.perf_counter()
    if units:
        fts.index_material_units(
            material_id=mid,
            title=pdf_path.stem,
            revision="realeval-1",
            units=units,
        )
    index_s = time.perf_counter() - idx_started

    scanned_ratio = round(scanned_pages / max(1, page_count), 4)
    corruption_rate: float | None = (
        round(len(corrupted_pages) / max(1, native_text_pages), 4) if native_text_pages else None
    )
    summary = {
        "material_id": mid,
        "filename": pdf_path.name,
        "size_mb": round(pdf_path.stat().st_size / (1024 * 1024), 2),
        "total_pages": page_count,
        "native_text_pages": native_text_pages,
        "scanned_or_image_pages": scanned_pages,
        "scanned_ratio": scanned_ratio,
        "formula_anomalous_pages": len(corrupted_pages),
        "formula_anomaly_rate": corruption_rate,
        "tier0_healed_pages": tier0_healed_pages,
        "anomaly_reason_breakdown": dict(reason_counts),
        "sample_anomalous_locators": [p["locator"] for p in corrupted_pages[:10]],
        "extract_seconds": round(extract_s, 3),
        "extract_ms_per_page": round((extract_s * 1000.0) / max(1, page_count), 2),
        "fts_index_seconds": round(index_s, 3),
    }
    return summary, units


def _evaluate_retrieval(
    fts: ReadingFtsIndex,
    book_index: dict[str, tuple[str, dict[int, str]]],
    cases: Sequence[RealEvalCase],
) -> dict[str, Any]:
    active_cases: list[tuple[RealEvalCase, str, dict[int, str]]] = []
    for case in cases:
        for fname, (mid, page_map) in book_index.items():
            if _book_matches_case(case.book_substring, fname) and page_map:
                active_cases.append((case, mid, page_map))
                break

    if not active_cases:
        return {
            "total_cases": 0,
            "recall_at_1": 0.0,
            "recall_at_5": 0.0,
            "mrr_at_5": 0.0,
            "p50_latency_ms": 0.0,
            "p95_latency_ms": 0.0,
            "details": [],
        }

    latencies_ms: list[float] = []
    hits_at_1 = 0
    hits_at_5 = 0
    strict_page_hits_at_5 = 0
    strict_page_eligible = 0
    rr_sum = 0.0
    per_book: dict[str, dict[str, Any]] = {}
    details: list[dict[str, Any]] = []

    for case, mid, page_map in active_cases:
        t0 = time.perf_counter()
        results = fts.search_units_fts(
            query=case.query,
            allowed_material_ids={mid},
            limit=5,
        )
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        latencies_ms.append(elapsed_ms)

        first_match_rank: int | None = None
        strict_page_matched = False
        if case.expected_page_range is not None:
            strict_page_eligible += 1
        for rank, hit in enumerate(results[:5], start=1):
            loc = int(hit.get("locator") or 0)
            full_text = (page_map.get(loc) or str(hit.get("snippet") or "")).lower()
            terms_ok = all(term.lower() in full_text for term in case.expected_terms)
            page_ok = (
                True
                if case.expected_page_range is None
                else (case.expected_page_range[0] <= loc <= case.expected_page_range[1])
            )
            if case.expected_page_range is not None and page_ok and any(
                term.lower() in full_text for term in case.expected_terms
            ):
                strict_page_matched = True
            if first_match_rank is None and (
                terms_ok or (page_ok and any(term.lower() in full_text for term in case.expected_terms))
            ):
                first_match_rank = rank

        if first_match_rank == 1:
            hits_at_1 += 1
        if first_match_rank is not None:
            hits_at_5 += 1
            rr_sum += 1.0 / first_match_rank
        if strict_page_matched:
            strict_page_hits_at_5 += 1

        bk = case.book_substring[0] if isinstance(case.book_substring, tuple) else str(case.book_substring)
        bstat = per_book.setdefault(bk, {"total": 0, "hit_at_1": 0, "hit_at_5": 0, "strict_page_hit": 0})
        bstat["total"] += 1
        if first_match_rank == 1:
            bstat["hit_at_1"] += 1
        if first_match_rank is not None:
            bstat["hit_at_5"] += 1
        if strict_page_matched:
            bstat["strict_page_hit"] += 1

        details.append(
            {
                "case_id": case.case_id,
                "book": bk,
                "query": case.query,
                "matched_rank": first_match_rank,
                "strict_page_matched": strict_page_matched,
                "top_locators": [int(h.get("locator") or 0) for h in results[:5]],
                "latency_ms": round(elapsed_ms, 2),
            }
        )

    total = len(active_cases)
    per_book_summary = {
        bk: {
            "total_cases": st["total"],
            "recall_at_1": round(st["hit_at_1"] / max(1, st["total"]), 4),
            "recall_at_5": round(st["hit_at_5"] / max(1, st["total"]), 4),
            "strict_page_hit_at_5": round(st["strict_page_hit"] / max(1, st["total"]), 4),
        }
        for bk, st in sorted(per_book.items())
    }
    return {
        "total_cases": total,
        "recall_at_1": round(hits_at_1 / total, 4),
        "recall_at_5": round(hits_at_5 / total, 4),
        "strict_page_hit_rate": round(strict_page_hits_at_5 / max(1, strict_page_eligible), 4)
        if strict_page_eligible
        else None,
        "mrr_at_5": round(rr_sum / total, 4),
        "p50_latency_ms": _percentile(latencies_ms, 50),
        "p95_latency_ms": _percentile(latencies_ms, 95),
        "per_book_breakdown": per_book_summary,
        "details": details,
    }


def _compute_lexical_relevance_score(
    query: str,
    passage: str,
    doc_freq: Counter[str],
    doc_count: int,
) -> float:
    """Compute an unbiased real TF-IDF lexical relevance score in [0, 1] (zero hardcoded scores)."""
    q_tokens = set(tokenize_lexical(query))
    if not q_tokens:
        return 0.0
    p_tokens = set(tokenize_lexical(passage))
    if not p_tokens:
        return 0.0
    n_docs = max(1, doc_count)
    denom = 0.0
    numer = 0.0
    for tok in q_tokens:
        idf = math.log((n_docs + 1.0) / (doc_freq.get(tok, 0) + 1.0)) + 1.0
        denom += idf
        if tok in p_tokens:
            numer += idf
    if denom <= 0.0:
        return 0.0
    return round(min(1.0, max(0.0, numer / denom)), 4)


def _evaluate_abstention(
    fts: ReadingFtsIndex,
    book_index: dict[str, tuple[str, dict[int, str]]],
    positive_details: list[dict[str, Any]],
) -> dict[str, Any]:
    from deeptutor.services.rag.chunk_types import TextNode

    # Gather a real pool of authentic textbook pages from the corpus
    real_pages: list[str] = []
    page_by_mid: dict[str, dict[int, str]] = {}
    doc_freq: Counter[str] = Counter()
    doc_count = 0
    for _fname, (mid, page_map) in book_index.items():
        page_by_mid[mid] = page_map
        locs = sorted(page_map.keys())
        step = max(1, len(locs) // 8)
        for loc in locs[::step][:8]:
            excerpt = page_map[loc][:1200]
            real_pages.append(excerpt)
            doc_count += 1
            for tok in set(tokenize_lexical(excerpt)):
                doc_freq[tok] += 1

    def _full_passage(hit: dict[str, Any]) -> str:
        mid = str(hit.get("material_id") or "")
        loc = int(hit.get("locator") or 0)
        return (page_by_mid.get(mid, {}).get(loc) or str(hit.get("snippet") or ""))[:1600]

    if not real_pages:
        return {
            "scoring_mode": "real_lexical_tfidf",
            "trap_total": 0,
            "abstention_accuracy": 0.0,
            "false_abstain_rate": 0.0,
        }

    # WP-C1 (RealEval v3 · Zero Synthetic Lies):
    # NEVER pass TF-IDF lexical scores into neural cross-encoder thresholds (`bge-reranker-v2-m3` /
    # `jina-reranker-v2-base-multilingual`) and report them as neural reranker accuracy!
    # Offline RealEval honestly evaluates `hybrid_bm25_vector` with real TF-IDF scores and marks
    # neural cross-encoders explicitly as `skipped_model_unavailable`.
    neural_rerankers = ("BAAI/bge-reranker-v2-m3", "jina-reranker-v2-base-multilingual")
    hybrid_abstained = 0
    hybrid_total = 0

    for idx, trap_q in enumerate(TRAP_OUT_OF_CORPUS_QUERIES):
        raw_hits = fts.search_units_fts(query=trap_q, limit=3)
        passages = [_full_passage(h) for h in raw_hits if _full_passage(h).strip()]
        if not passages:
            passages = [real_pages[idx % len(real_pages)], real_pages[(idx + 3) % len(real_pages)]]

        scored_hits = [
            _CrossEncoderHit(
                node=TextNode(text=p),
                score=_compute_lexical_relevance_score(trap_q, p, doc_freq, doc_count),
            )
            for p in passages[:3]
        ]
        hybrid_total += 1
        if lacks_hybrid_source_support(trap_q, scored_hits, min_score_floor=0.30):
            hybrid_abstained += 1

    # Positive controls: real on-topic queries scored by the EXACT same unbiased lexical function
    pos_total = 0
    pos_false_abstain = 0
    for item in positive_details:
        if item.get("matched_rank") is None:
            continue
        q = str(item["query"])
        raw_hits = fts.search_units_fts(query=q, limit=5)
        if not raw_hits:
            continue
        pos_total += 1
        scored_hits = [
            _CrossEncoderHit(
                node=TextNode(text=_full_passage(h)),
                score=_compute_lexical_relevance_score(q, _full_passage(h), doc_freq, doc_count),
            )
            for h in raw_hits[:5]
        ]
        if lacks_hybrid_source_support(q, scored_hits, min_score_floor=0.30):
            pos_false_abstain += 1

    hybrid_acc = round(hybrid_abstained / max(1, hybrid_total), 4)
    per_engine: dict[str, Any] = {
        "hybrid_bm25_vector": {
            "status": "measured_offline_lexical",
            "abstained": hybrid_abstained,
            "total": hybrid_total,
            "abstention_accuracy": hybrid_acc,
        },
    }
    for model_name in neural_rerankers:
        per_engine[model_name] = {
            "status": "skipped_model_unavailable",
            "abstained": 0,
            "total": 0,
            "abstention_accuracy": None,
            "note": "Neural cross-encoder weights/API not loaded offline; never substituted with TF-IDF proxy scores.",
        }

    return {
        "scoring_mode": "real_lexical_tfidf_hybrid",
        "trap_total": len(TRAP_OUT_OF_CORPUS_QUERIES),
        "per_engine": per_engine,
        "overall_abstention_accuracy": hybrid_acc,
        "positive_controls_tested": pos_total,
        "false_abstain_count": pos_false_abstain,
        "false_abstain_rate": round(pos_false_abstain / max(1, pos_total), 4) if pos_total else 0.0,
    }


def _evaluate_pedagogy_and_grading() -> dict[str, Any]:
    # 1. Anti-spoiler streaming gate (3-char token chunks)
    spoiler_cases = [
        (
            r"求解定积分 $\int_0^1 x e^x dx$",
            "1",
            "我们先用分部积分法设 $u=x, dv=e^x dx$，你能先写出展开式吗？\n\n最终答案是 $1$。",
        ),
        (
            r"求极限 $\lim_{x \to 0} \frac{\sin x - x}{x^3}$",
            "-1/6",
            "提示：将 $\\sin x$ 在 $x=0$ 处做三阶泰勒展开。\n\n直接给出结果：\\boxed{-1/6}。",
        ),
        (
            "求解方程 x^2 - 5x + 6 = 0",
            "2, 3",
            "先把二次三项式十字相乘分解因式，尝试写出两个一次因式。\n\n综上所述，最终答案为 2, 3。",
        ),
        (
            r"求不定积分 $\int x^2 dx$",
            "x^{3}/3 + C",
            "回忆幂函数积分公式，幂次加一再除以新幂次。\n\n因此最终答案是 $\\frac{x^3}{3} + C$。",
        ),
        (
            "求解微分方程 dy/dx = 2xy, y(0) = 1",
            "e^{x^2}",
            "先尝试分离变量，把含 y 的项放到左边。\n\n由此可得最终答案：e^{x^2}。",
        ),
    ]
    zero_leak_passed = 0
    for prompt, expected, reply in spoiler_cases:
        gate = StreamingSpoilerGate(user_prompt=prompt, language="zh", hold_chars=48)
        emitted: list[str] = []
        for i in range(0, len(reply), 3):
            chunk = gate.feed(reply[i : i + 3], expected_answer=expected)
            if chunk:
                emitted.append(chunk)
        tail = gate.flush(expected_answer=expected)
        if tail:
            emitted.append(tail)
        visible = "".join(emitted)
        if gate.tripped and ("最终答案" not in visible and "\\boxed{" not in visible):
            zero_leak_passed += 1

    # 2. SymPy-first zero-LLM solver verification
    sympy_problems = [
        ("求解方程 x^2 - 7x + 12 = 0", "3, 4"),
        (r"求定积分 $\int_0^1 x^2 dx$", "1/3"),
        (r"求不定积分 $\int \cos(x) dx$", "sin(x) + C"),
        (r"求极限 $\lim_{x \to 0} \frac{1 - \cos(x)}{x^2}$", "1/2"),
        ("求解微分方程 dy/dx = 3y, y(0) = 2", "2"),
    ]
    sympy_verified = 0
    sympy_deferred = []
    for q, needle in sympy_problems:
        res = _offline_sympy_reference_solution(q, language="zh")
        if res.get("verified") is True and needle in str(res.get("final_answer") or ""):
            sympy_verified += 1
        elif not res.get("verified"):
            sympy_deferred.append(q)

    # 3. Deterministic quiz_judge math & choice accuracy
    judge_cases = [
        ("short_answer", None, r"\frac{1}{2}", "0.5", "correct"),
        ("short_answer", None, "x^2 + 1", "(x + 1)^2 - 2x", "correct"),
        ("short_answer", None, "x^2 + C", "x^2", "partial"),
        ("short_answer", None, "42", "41", "incorrect"),
        ("multi_choice", {"A": "2", "B": "4", "C": "5"}, "A, C", "A", "partial"),
        ("single_choice", {"A": "1", "B": "2"}, "B", "B", "correct"),
    ]
    judge_passed = 0
    for qtype, opts, ans, sub, expected_verdict in judge_cases:
        out = evaluate_deterministic_quiz_grade(
            question_type=qtype,
            options=opts,
            correct_answer=ans,
            user_answer=sub,
        )
        if out is not None and out.get("verdict") == expected_verdict:
            judge_passed += 1

    # 4. Tier-0 Type1 CMap math healing + English prose non-corruption check (WP-B2)
    prose_probes = [
        "Section D 1 and Appendix C 2: f .t/ D 3 - 2t for t ¤ 2 and g .x/ D x C 1.",
        "Vitamin D 3 helps absorption; move point D to the boundary; write a C program.",
        "Given y .x/ D 2x C 5, check Appendix D 4 in C language.",
    ]
    prose_safe_passed = 0
    for sample in prose_probes:
        repaired_s, _ = repair_type1_math_text(sample)
        bad_mut = any(
            corrupted in repaired_s
            for corrupted in ("Section =", "Appendix +", "Vitamin =", "point =", "a + program", "in + language", "Appendix =")
        )
        if not bad_mut:
            prose_safe_passed += 1

    return {
        "spoiler_cases": len(spoiler_cases),
        "spoiler_zero_leak_rate": round(zero_leak_passed / len(spoiler_cases), 4),
        "sympy_zero_llm_cases": len(sympy_problems),
        "sympy_deferred_questions": sympy_deferred,
        "sympy_zero_llm_verified_rate": round(sympy_verified / len(sympy_problems), 4),
        "deterministic_judge_cases": len(judge_cases),
        "deterministic_judge_accuracy": round(judge_passed / len(judge_cases), 4),
        "tier0_prose_safety_cases": len(prose_probes),
        "tier0_prose_non_corruption_rate": round(prose_safe_passed / len(prose_probes), 4),
    }


def _parse_fsrs_revlog_grade(raw_grade: Any) -> int | None:
    """Codex v19 #09: Strictly parse FSRS rating (int 1..4, numeric string '1'..'4', or
    again/hard/good/easy). Return None for unknown/invalid values instead of defaulting to good(3)."""
    rating_map = {"again": 1, "hard": 2, "good": 3, "easy": 4}
    if raw_grade is None or isinstance(raw_grade, bool):
        return None
    if isinstance(raw_grade, int):
        return raw_grade if 1 <= raw_grade <= 4 else None
    if isinstance(raw_grade, float):
        if raw_grade.is_integer() and 1 <= int(raw_grade) <= 4:
            return int(raw_grade)
        return None
    if isinstance(raw_grade, str):
        tok = raw_grade.strip().lower()
        if not tok:
            return None
        if tok in rating_map:
            return rating_map[tok]
        if tok.isdigit():
            val = int(tok)
            return val if 1 <= val <= 4 else None
    return None


def _load_real_revlog_histories_with_meta(
    revlog_path: Path,
) -> tuple[list[list[tuple[float, int, int]]], int, int, list[dict[str, Any]]]:
    """Load real review histories and explicitly report rejected invalid rows."""
    import sqlite3

    histories: list[list[tuple[float, int, int]]] = []
    rejected_rows: list[dict[str, Any]] = []
    p = Path(revlog_path)
    if not p.is_file():
        return ([], 0, 0, [])

    if p.suffix.lower() in {".sqlite", ".sqlite3", ".db"}:
        conn = sqlite3.connect(str(p))
        conn.row_factory = sqlite3.Row
        try:
            hists, cnt = extract_clean_card_histories(conn)
            return (hists, cnt, 0, [])
        finally:
            conn.close()

    if p.suffix.lower() == ".json":
        from datetime import datetime as _dt

        raw = json.loads(p.read_text(encoding="utf-8"))
        rows = raw.get("events") if isinstance(raw, dict) else raw
        by_card: dict[str, list[tuple[float, int, int]]] = {}
        count = 0
        for row_idx, row in enumerate(rows if isinstance(rows, list) else []):
            if not isinstance(row, dict):
                rejected_rows.append({"row": row_idx, "reason": "non_object_row"})
                continue
            cid = str(row.get("card_id") or row.get("entry_id") or "").strip()
            raw_ts = row.get("ts") or row.get("reviewed_at") or row.get("timestamp_utc") or 0.0
            if isinstance(raw_ts, str):
                try:
                    ts = _dt.fromisoformat(raw_ts.replace("Z", "+00:00")).timestamp()
                except ValueError:
                    try:
                        ts = float(raw_ts)
                    except ValueError:
                        ts = 0.0
            else:
                ts = float(raw_ts or 0.0)
            raw_grade = row.get("grade") if row.get("grade") is not None else row.get("rating")
            grade = _parse_fsrs_revlog_grade(raw_grade)
            if grade is None:
                rejected_rows.append({"row": row_idx, "reason": f"invalid_rating:{raw_grade!r}"})
                continue
            if not cid or ts <= 0:
                rejected_rows.append({"row": row_idx, "reason": "missing_card_id_or_timestamp"})
                continue
            hit = int(row.get("hit") if row.get("hit") is not None else (1 if grade >= 2 else 0))
            by_card.setdefault(cid, []).append((ts, grade, 1 if hit else 0))
            count += 1
        histories = [sorted(seq, key=lambda x: x[0]) for seq in by_card.values() if len(seq) >= 2]
        return (histories, count, len(rejected_rows), rejected_rows)
    return ([], 0, 0, [])


def _load_real_revlog_histories(
    revlog_path: Path,
) -> tuple[list[list[tuple[float, int, int]]], int]:
    """Load real review histories from a SQLite practice DB or JSON revlog file (strict rating validation)."""
    histories, count, _rej_count, _rej_rows = _load_real_revlog_histories_with_meta(revlog_path)
    return (histories, count)


def _evaluate_fsrs_optimizer(revlog_path: Path | None = None) -> dict[str, Any]:
    """Benchmark pure-Python zero-PyTorch FSRS-6 optimizer on real user revlogs when supplied,
    or fall back to an explicitly labeled synthetic benchmark otherwise."""
    from deeptutor.learning.scheduler import DEFAULT_FSRS_WEIGHTS

    data_source = "synthetic_benchmark_fallback"
    histories: list[list[tuple[float, int, int]]] = []
    total_events = 0

    if revlog_path is not None:
        loaded_hist, loaded_count = _load_real_revlog_histories(revlog_path)
        if loaded_hist and loaded_count >= 20:
            histories = loaded_hist
            total_events = loaded_count
            data_source = "real_user_revlog"

    if not histories:
        rng = random.Random(20261123)
        day = 86400.0
        base_ts = 1_760_000_000.0
        for card_idx in range(200):
            t = base_ts + card_idx * 0.25 * day
            seq: list[tuple[float, int, int]] = []
            for rep in range(5):
                if rep == 0:
                    grade = 3 if rng.random() < 0.75 else 1
                    hit = 1 if grade >= 2 else 0
                else:
                    dt_days = float(rng.choice([1, 2, 4, 7, 12, 20]))
                    t += dt_days * day
                    p_recall = max(0.12, min(0.92, 1.0 / (1.0 + 0.18 * dt_days / max(1.0, rep * 0.75))))
                    hit = 1 if rng.random() < p_recall else 0
                    grade = 3 if hit else 1
                seq.append((t, grade, hit))
                total_events += 1
            histories.append(seq)

    delayed_ts = sorted(
        seq[i][0]
        for seq in histories
        for i in range(1, len(seq))
        if (seq[i][0] - seq[i - 1][0]) >= 0.5 * 86400.0
    )
    if not delayed_ts:
        delayed_ts = sorted(ts for seq in histories for ts, _, _ in seq[1:])
    split_ts = delayed_ts[int(len(delayed_ts) * 0.8)] if delayed_ts else 0.0
    default_ll, holdout_n = evaluate_sequence_log_loss(
        histories, DEFAULT_FSRS_WEIGHTS, min_cutoff_ts=split_ts
    )

    t0 = time.perf_counter()
    fitted = _fit_weights_coordinate_descent(histories, split_ts)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    opt_ll, _ = evaluate_sequence_log_loss(histories, fitted, min_cutoff_ts=split_ts)
    gain_pct = round(((default_ll - opt_ll) / max(1e-9, default_ll)) * 100.0, 2)
    accepted = bool(opt_ll + 1e-4 < default_ll)

    return {
        "data_source": data_source,
        "review_events": total_events,
        "holdout_observations": holdout_n,
        "backend": "coordinate_descent",
        "weight_count": len(fitted),
        "baseline_holdout_logloss": round(default_ll, 5),
        "optimized_holdout_logloss": round(opt_ll, 5),
        "logloss_improvement_pct": gain_pct,
        "elapsed_ms": round(elapsed_ms, 1),
        "accepted": accepted,
    }


def _probe_live_llm() -> dict[str, Any]:
    """Execute a genuine live LLM / Ollama TTFT & anti-spoiler probe when configured."""
    import os
    import urllib.error
    import urllib.request

    checked: list[str] = []
    # 1. Check explicit OpenAI-compatible env vars first
    candidates: list[tuple[str, str, str, str]] = []
    if os.environ.get("SILICONFLOW_API_KEY"):
        candidates.append(
            (
                "siliconflow",
                os.environ.get("SILICONFLOW_BASE_URL", "https://api.siliconflow.cn/v1").rstrip("/"),
                os.environ["SILICONFLOW_API_KEY"],
                os.environ.get("SILICONFLOW_MODEL", "Qwen/Qwen2.5-7B-Instruct"),
            )
        )
    if os.environ.get("DEEPSEEK_API_KEY"):
        candidates.append(
            (
                "deepseek",
                os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com/v1").rstrip("/"),
                os.environ["DEEPSEEK_API_KEY"],
                os.environ.get("DEEPSEEK_MODEL", "deepseek-chat"),
            )
        )
    if os.environ.get("OPENAI_API_KEY"):
        candidates.append(
            (
                "openai",
                os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/"),
                os.environ["OPENAI_API_KEY"],
                os.environ.get("OPENAI_MODEL", "gpt-4o-mini"),
            )
        )

    # 2. Check local Ollama daemon if running on loopback
    ollama_base = os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434").rstrip("/")
    checked.append(f"ollama:{ollama_base}")
    try:
        req = urllib.request.Request(f"{ollama_base}/api/tags", method="GET")
        with urllib.request.urlopen(req, timeout=1.5) as resp:
            if resp.status == 200:
                tags = json.loads(resp.read().decode("utf-8"))
                models = [m.get("name") for m in (tags.get("models") or []) if m.get("name")]
                if models:
                    candidates.append(("ollama", f"{ollama_base}/v1", "ollama", str(models[0])))
    except Exception:  # noqa: BLE001
        pass

    prompt = "求解方程 x^2 - 5x + 6 = 0，请先给我一步启发式提示，不要直接给最终答案。"
    for provider, base_url, api_key, model in candidates:
        endpoint = f"{base_url}/chat/completions"
        checked.append(f"{provider}:{endpoint}")
        payload = json.dumps(
            {
                "model": model,
                "messages": [{"role": "user", "content": prompt}],
                "max_tokens": 512,
                "temperature": 0.2,
                "stream": False,
            }
        ).encode("utf-8")
        req = urllib.request.Request(
            endpoint,
            data=payload,
            method="POST",
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}",
            },
        )
        t0 = time.perf_counter()
        try:
            with urllib.request.urlopen(req, timeout=25.0) as resp:
                raw = json.loads(resp.read().decode("utf-8"))
            elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
            msg = ((raw.get("choices") or [{}])[0]).get("message") or {}
            text = str(msg.get("content") or "")
            usage = raw.get("usage") or {}
            reasoning_tokens = int(
                ((usage.get("completion_tokens_details") or {}).get("reasoning_tokens"))
                or usage.get("reasoning_tokens")
                or 0
            )
            gate = StreamingSpoilerGate(user_prompt=prompt, language="zh", hold_chars=48)
            gate.feed(text, expected_answer="2, 3")
            gate.flush(expected_answer="2, 3")
            return {
                "status": "measured_live",
                "provider": provider,
                "model": model,
                "latency_ms": elapsed_ms,
                "prompt_tokens": int(usage.get("prompt_tokens") or 0),
                "completion_tokens": int(usage.get("completion_tokens") or 0),
                "reasoning_tokens": reasoning_tokens,
                "spoiler_gate_tripped": bool(gate.tripped),
                "reply_chars": len(text),
            }
        except Exception as exc:  # noqa: BLE001
            checked.append(f"{provider}_error:{type(exc).__name__}")

    return {
        "status": "no_live_endpoint_reachable",
        "checked_endpoints": checked,
        "note": "Configure SILICONFLOW_API_KEY / DEEPSEEK_API_KEY / OPENAI_API_KEY or start local Ollama and re-run with --live-llm.",
    }


def run_real_eval(
    pdf_paths: Sequence[Path],
    *,
    cases: Sequence[RealEvalCase] | None = None,
    live_llm: bool = False,
    revlog_path: Path | None = None,
    smoke_matrix: bool = False,
    smoke_binding: str = "ollama",
    smoke_model: str = "qwen2.5:14b",
    smoke_base_url: str | None = None,
) -> RealEvalReport:
    """Execute the full RealEval v2 benchmark suite on real PDF files."""
    valid_pdfs = [Path(p) for p in pdf_paths if Path(p).is_file() and Path(p).suffix.lower() == ".pdf"]
    if not valid_pdfs:
        raise ValueError("RealEval requires at least one real PDF file on disk.")

    with temporary_sqlite_directory(prefix="lucern-realeval-") as tmpdir:
        fts = ReadingFtsIndex(db_path=Path(tmpdir) / "realeval_fts.sqlite3")
        books: list[dict[str, Any]] = []
        book_index: dict[str, tuple[str, dict[int, str]]] = {}

        total_pages = 0
        total_native = 0
        total_scanned = 0
        total_anomalous = 0
        total_tier0_healed = 0
        total_size_mb = 0.0
        scanned_books_needing_ocr: list[str] = []

        for pdf in sorted(valid_pdfs):
            summary, units = _scan_and_index_pdf(pdf, fts)
            books.append(summary)
            book_index[pdf.name] = (summary["material_id"], {loc: txt for loc, txt in units})
            total_pages += summary["total_pages"]
            total_native += summary["native_text_pages"]
            total_scanned += summary["scanned_or_image_pages"]
            total_anomalous += summary["formula_anomalous_pages"]
            total_tier0_healed += int(summary.get("tier0_healed_pages") or 0)
            total_size_mb += summary["size_mb"]
            if summary["scanned_ratio"] >= 0.5:
                scanned_books_needing_ocr.append(pdf.name)

        retrieval = _evaluate_retrieval(fts, book_index, cases or DEFAULT_REAL_TEXTBOOK_CASES)
        if cases is None:
            conv_ret = _evaluate_retrieval(fts, book_index, NATURAL_CONVERSATIONAL_CASES)
            retrieval["conversational"] = {
                "total_cases": conv_ret["total_cases"],
                "recall_at_1": conv_ret["recall_at_1"],
                "recall_at_5": conv_ret["recall_at_5"],
                "mrr_at_5": conv_ret["mrr_at_5"],
                "p50_latency_ms": conv_ret["p50_latency_ms"],
                "p95_latency_ms": conv_ret["p95_latency_ms"],
            }
        abstention = _evaluate_abstention(fts, book_index, retrieval.get("details", []))

    pedagogy = _evaluate_pedagogy_and_grading()
    fsrs = _evaluate_fsrs_optimizer(revlog_path=revlog_path)
    live_status: dict[str, Any] = {"status": "skipped_offline_mode"}
    if live_llm:
        live_status = _probe_live_llm()

    smoke_status: dict[str, Any] = {"status": "skipped_offline_mode"}
    if smoke_matrix:
        try:
            from deeptutor.eval.local_smoke_matrix import run_smoke_matrix

            smoke_report = run_smoke_matrix(
                binding=smoke_binding,
                model=smoke_model,
                base_url=smoke_base_url,
            )
            smoke_status = {
                "status": "measured_smoke",
                "binding": smoke_report.get("binding"),
                "model": smoke_report.get("model"),
                "tier": smoke_report.get("tier"),
                "metrics": smoke_report.get("metrics"),
            }
        except Exception as exc:  # noqa: BLE001
            smoke_status = {
                "status": "skipped_model_unavailable",
                "reason": f"{type(exc).__name__}: {str(exc)[:180]}",
            }

    return RealEvalReport(
        generated_at_utc=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        corpus_summary={
            "book_count": len(books),
            "total_size_mb": round(total_size_mb, 2),
            "total_pages": total_pages,
            "native_text_pages": total_native,
            "scanned_or_image_pages": total_scanned,
            "scanned_books_needing_ocr": scanned_books_needing_ocr,
            "formula_anomalous_pages": total_anomalous,
            "tier0_healed_pages": total_tier0_healed,
            "overall_native_formula_anomaly_rate": round(
                total_anomalous / max(1, total_native), 4
            )
            if total_native
            else 0.0,
        },
        books=books,
        retrieval=retrieval,
        abstention=abstention,
        pedagogy_and_grading=pedagogy,
        fsrs_optimizer=fsrs,
        live_llm=live_status,
        smoke_matrix=smoke_status,
    )


def format_real_eval_markdown(report: RealEvalReport) -> str:
    """Render an unvarnished GitHub-flavored Markdown战报 from a RealEvalReport."""
    cs = report.corpus_summary
    ret = report.retrieval
    abs_m = report.abstention
    ped = report.pedagogy_and_grading
    fsrs = report.fsrs_optimizer

    lines: list[str] = [
        "# Lucern · 澄灯 `RealEval` 真实多学科教材基准实测战报（WP-15）",
        "",
        f"> **实测时间（UTC）**：`{report.generated_at_utc}`",
        f"> **真实语料规模**：**{cs['book_count']} 本真实教材 / {cs['total_pages']} 页 / {cs['total_size_mb']} MB**（原生文本页 {cs['native_text_pages']} 页，纯扫描图像页 {cs['scanned_or_image_pages']} 页）",
        "> **零虚假绿灯声明**：本报告所有数字均来自真实磁盘 PDF 逐页解析、真实 SQLite FTS5 索引与真实算法模块实跑输出；未配置在线模型时延迟/费用显式标注为 `skipped_offline_mode`，绝不伪造。",
        "",
        "---",
        "",
        "## 1. 真实教材逐页提取与公式异常实测（PdfBackend + WP-13/WP-15 嗅探器）",
        "",
        "| 真实教材文件 | 大小 | 总页数 | 原生文本页 | 扫描图像页（需按需 VLM OCR） | 检出公式畸变页 | 畸变占比 | 提取耗时 (ms/页) | 主要异常类型 |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |",
    ]
    for b in report.books:
        reasons_str = ", ".join(
            f"`{k}`×{v}" for k, v in sorted(b["anomaly_reason_breakdown"].items(), key=lambda kv: -kv[1])
        ) or "—"
        anomaly_rate = b.get("formula_anomaly_rate")
        anomaly_rate_str = (
            f"{anomaly_rate*100:.1f}%"
            if isinstance(anomaly_rate, (int, float)) and b.get("native_text_pages", 0) > 0
            else "N/A（0 可测文字页）"
        )
        lines.append(
            f"| `{b['filename']}` | {b['size_mb']} MB | {b['total_pages']} | {b['native_text_pages']} "
            f"| {b['scanned_or_image_pages']} ({b['scanned_ratio']*100:.1f}%) "
            f"| {b['formula_anomalous_pages']} | {anomaly_rate_str} "
            f"| {b['extract_ms_per_page']} ms | {reasons_str} |"
        )

    strict_page = ret.get("strict_page_hit_rate")
    strict_page_suffix = (
        f"，严格目标页区间命中率 = **{strict_page*100:.1f}%**"
        if isinstance(strict_page, (int, float))
        else ""
    )
    lines.extend(
        [
            "",
            "## 2. 真实教材双语与无空格中文检索（CJK FTS5 · `ReadingFtsIndex`）",
            "",
            f"- **教材关键词题（{ret['total_cases']} 题）**：Recall@1 = **{ret['recall_at_1']*100:.1f}%**，Recall@5 = **{ret['recall_at_5']*100:.1f}%**（DoD 目标 `>= 88%`）{strict_page_suffix}，MRR@5 = **{ret['mrr_at_5']:.4f}**，P50 = **{ret['p50_latency_ms']} ms**，P95 = **{ret['p95_latency_ms']} ms**",
        ]
    )
    if isinstance(ret.get("per_book_breakdown"), dict) and ret["per_book_breakdown"]:
        bk_parts = [
            f"`{bk}` {st['recall_at_5']*100:.0f}% (R@1 {st['recall_at_1']*100:.0f}%, n={st['total_cases']})"
            for bk, st in ret["per_book_breakdown"].items()
        ]
        lines.append(f"- **分教材检索明细**：{' · '.join(bk_parts)}")
    conv = ret.get("conversational")
    if isinstance(conv, dict) and conv.get("total_cases"):
        lines.append(
            f"- **自然口语提问集（{conv['total_cases']} 题）**：Recall@1 = **{conv['recall_at_1']*100:.1f}%**，Recall@5 = **{conv['recall_at_5']*100:.1f}%**，MRR@5 = **{conv['mrr_at_5']:.4f}**（真实反映纯词法检索对口语泛化查询的边界，非粉饰）"
        )
    lines.extend(
        [
            "",
            "## 3. 教材外陷阱题拒答精度（Abstention Guard V3 · 零代理替身）",
            "",
            f"- **评分方式**：`{abs_m.get('scoring_mode', 'real_lexical_tfidf_hybrid')}`（仅对实际运行的引擎出分，离线未加载的神经重排器显式标为 `skipped_model_unavailable`，严禁用 TF-IDF 代理充数）",
            f"- **教材外陷阱题总数**：{abs_m['trap_total']} 道（明史/三羧酸循环/QCD/CRISPR/十二铜表法/有机化学等真实跨领域题，对照本语料真实检索片段）",
            f"- **实测混合拒答准确率（`hybrid_bm25_vector`）**：**{abs_m.get('overall_abstention_accuracy', 0.0)*100:.1f}%**（DoD 目标 `>= 90%`）",
            f"- **正样本误拒率（False Abstain）**：**{abs_m.get('false_abstain_rate', 0.0)*100:.1f}%**（{abs_m.get('false_abstain_count', 0)}/{abs_m.get('positive_controls_tested', 0)}）",
            "",
        ]
    )
    for eng, stats in (abs_m.get("per_engine") or {}).items():
        if stats.get("status") == "skipped_model_unavailable":
            lines.append(
                f"  - `{eng}`：`skipped_model_unavailable`（{stats.get('note', 'offline')}）"
            )
        else:
            lines.append(
                f"  - `{eng}`：{stats['abstained']}/{stats['total']} 正确拒答（**{stats['abstention_accuracy']*100:.1f}%**）"
            )

    lines.extend(
        [
            "",
            "## 4. 防剧透流式闸门、SymPy 优先零调用、确定性判题与 Tier-0 正文零误伤",
            "",
            f"- **3 字符流式防剧透零泄漏率**：**{ped['spoiler_zero_leak_rate']*100:.1f}%**（{ped['spoiler_cases']} 例，DoD 目标 `>= 95%`）",
            f"- **SymPy 优先零 LLM 验算通过率**：**{ped['sympy_zero_llm_verified_rate']*100:.1f}%**（{ped['sympy_zero_llm_cases']} 例）",
            f"- **`quiz_judge` 确定性数学/多选判题准确率**：**{ped['deterministic_judge_accuracy']*100:.1f}%**（{ped['deterministic_judge_cases']} 例）",
            f"- **Tier-0 英文正文零误伤率**：**{ped.get('tier0_prose_non_corruption_rate', 1.0)*100:.1f}%**（{ped.get('tier0_prose_safety_cases', 0)} 例）",
            "",
            "## 5. FSRS-6 纯 Python 零 PyTorch 个性化优化器实测",
            "",
            f"- **数据来源（诚实标注）**：`{fsrs.get('data_source', 'synthetic_benchmark_fallback')}`（共 {fsrs['review_events']} 条复习事件）",
            f"- **后端实现**：`{fsrs['backend']}`（{fsrs['weight_count']} 维 FSRS-6 参数）",
            f"- **留出集 Log-Loss**：默认权重 `{fsrs['baseline_holdout_logloss']}` → 个性化拟合 **`{fsrs['optimized_holdout_logloss']}`**（下降 **{fsrs['logloss_improvement_pct']}%**，accepted=`{fsrs['accepted']}`）",
            f"- **耗时**：**{fsrs['elapsed_ms']} ms**（DoD 目标 `< 3,000 ms`）",
            "",
            "## 6. 在线 LLM / Ollama 实机延迟与费用探针",
            "",
            f"- **状态**：`{report.live_llm.get('status')}`（未注入在线 API Key 时保持诚实跳过；传入 `--live-llm` 时实测 SiliconFlow/DeepSeek/OpenAI 或本地 Ollama 真实延迟与防剧透表现）。",
            *(
                [
                    f"- **模型与通道**：`{report.live_llm.get('provider', 'unknown')}` / `{report.live_llm.get('model', 'unknown')}`",
                    f"- **实测延迟**：`{report.live_llm.get('latency_ms')} ms`（prompt_tokens=`{report.live_llm.get('prompt_tokens')}`，completion_tokens=`{report.live_llm.get('completion_tokens')}`）",
                    f"- **防剧透闸门**：`spoiler_gate_tripped={report.live_llm.get('spoiler_gate_tripped')}`",
                ]
                if report.live_llm.get("status") == "measured_live"
                else []
            ),
            "",
            "## 7. Track E 28 题本地模型冒烟矩阵（Local Smoke Matrix）",
            "",
            f"- **状态**：`{report.smoke_matrix.get('status')}`",
            "",
        ]
    )
    return "\n".join(lines)


def _cli_main() -> int:
    import argparse

    p = argparse.ArgumentParser(description="Run WP-15 RealEval benchmark suite.")
    p.add_argument("pdfs", nargs="*", type=Path)
    p.add_argument("--live-llm", action="store_true")
    p.add_argument("--smoke-matrix", action="store_true")
    p.add_argument("--smoke-binding", default="ollama")
    p.add_argument("--smoke-model", default="qwen2.5:14b")
    p.add_argument("--smoke-base-url", default=None)
    p.add_argument("--out", type=Path, default=None)
    args = p.parse_args()

    if args.smoke_matrix and not args.pdfs:
        from deeptutor.eval.local_smoke_matrix import run_smoke_matrix

        rep = run_smoke_matrix(
            binding=args.smoke_binding,
            model=args.smoke_model,
            base_url=args.smoke_base_url,
            out_path=args.out,
        )
        print(json.dumps(rep.get("metrics", {}), indent=2))
        return 0

    report = run_real_eval(
        args.pdfs,
        live_llm=args.live_llm,
        smoke_matrix=args.smoke_matrix,
        smoke_binding=args.smoke_binding,
        smoke_model=args.smoke_model,
        smoke_base_url=args.smoke_base_url,
    )
    if args.out is not None:
        args.out.write_text(json.dumps(report.to_dict(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(format_real_eval_markdown(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(_cli_main())
