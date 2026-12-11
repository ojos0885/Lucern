"""Deterministic past-exam weight aggregation, traceable ledger, CSV export & 3-redline guardrails.

Processes ONLY ``past_exam`` pool documents using ``PdfExamSegmenter``, anchors
questions against any ``SyllabusAnchorTree`` (custom syllabus / textbook TOC /
built-in atlas), normalizes shares to strictly ``100.0%`` via the Largest
Remainder Method, and computes deterministic honesty guardrails shared between
the chat tool and the Exam Heatmap UI.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
import csv
import io
import math
from pathlib import Path
import re
from typing import Any, Literal

from .kc_mapper import LlmKcDisambigOutput
from .models import INFERRED_DEFAULT_POINTS, OpenQuestionBuffer, QuestionType, SegmentedQuestion
from .pdf_segmenter import (
    PdfExamSegmenter,
    _extract_explicit_points,
    _extract_question_no,
    _flush_buffer,
    _infer_question_type,
    _parse_section_header,
    _resolve_points,
)
from .syllabus_anchor import (
    SyllabusAnchorTree,
    build_anchor_bm25_index,
    build_syllabus_anchor_tree,
    map_question_to_anchor,
)

StudyMode = Literal["standard", "kaoyan_competition"]

_YEAR_RE = re.compile(r"(?<!\d)((?:199|20[0-4])\d)(?!\d)")
_KAOYAN_COMPETITION_RE = re.compile(
    r"(?:考研|硕士研究生|数学一|数学二|数学三|数一|数二|数三|压轴|竞赛|数学竞赛|奥赛|拔高推导"
    r"|\bkaoyan\b|\bcompetition\b|\bolympiad\b|\bputnam\b|\bM[123]\b)",
    re.I,
)

CSV_COLUMNS: tuple[str, ...] = (
    "年份",
    "试卷",
    "题号",
    "题型",
    "分值",
    "分值来源",
    "对应考纲条目",
    "置信度",
    "需OCR复核",
    "页码",
    "原文摘录",
)


def normalize_share_pct_100(weights: Sequence[float]) -> list[float]:
    """Normalize non-negative weights to percentages with 1 decimal summing to strictly ``100.0``.

    Uses the Largest Remainder (Hamilton) method over 1,000 integer tenth-percent
    units so floating-point rounding can never drift away from ``100.0``.
    """
    clean = [max(0.0, float(w or 0.0)) for w in weights]
    total = sum(clean)
    if not clean or total <= 0.0:
        return [0.0 for _ in clean]

    exact_tenths = [(w / total) * 1000.0 for w in clean]
    floors = [math.floor(val) for val in exact_tenths]
    remainder_units = 1000 - sum(floors)
    order = sorted(
        range(len(clean)),
        key=lambda i: (-(exact_tenths[i] - floors[i]), -clean[i], i),
    )
    units = list(floors)
    for idx in order[: max(0, remainder_units)]:
        units[idx] += 1
    return [round(u / 10.0, 1) for u in units]


def detect_study_mode(
    *,
    study_mode: str | None = None,
    kaoyan_track: str | None = None,
    context_text: str | None = None,
) -> StudyMode:
    """Resolve whether the Kaoyan/Competition derivation-preservation redline applies."""
    raw_mode = str(study_mode or "").strip().lower()
    if raw_mode == "kaoyan_competition":
        return "kaoyan_competition"
    if raw_mode == "standard":
        return "standard"
    track = str(kaoyan_track or "").strip().upper()
    if track in {"M1", "M2", "M3", "MATH1", "MATH2", "MATH3"}:
        return "kaoyan_competition"
    if context_text and _KAOYAN_COMPETITION_RE.search(context_text):
        return "kaoyan_competition"
    return "standard"


def compute_exam_guardrails(
    *,
    paper_count: int,
    distinct_years: Sequence[int] = (),
    ocr_question_count: int = 0,
    ocr_needed_pages: int = 0,
    study_mode: str | None = None,
    kaoyan_track: str | None = None,
    context_text: str | None = None,
) -> dict[str, Any]:
    """Deterministic computation of the 3 honest boundary guardrails."""
    clean_papers = max(0, int(paper_count))
    clean_years = sorted({int(y) for y in distinct_years if isinstance(y, int) and 1980 <= y <= 2100})
    year_count = len(clean_years)
    small_sample_warning = clean_papers < 3 or year_count < 3
    if small_sample_warning:
        if clean_papers == 0:
            small_sample_message = (
                "当前资料组尚未检测到历年真题/模拟卷（0 套），无法做考频算权；"
                "建议上传近 3–5 年真题或改锚定教师 PPT/讲义与考纲。"
            )
        elif clean_papers < 3:
            small_sample_message = (
                f"仅检测到 {clean_papers} 套真题（覆盖 {year_count} 个年份），极易发生小样本过拟合，"
                "建议补齐近 3–5 年真题或改锚定教师 PPT/讲义后再锁定复习权重。"
            )
        else:
            small_sample_message = (
                f"虽有 {clean_papers} 套试卷，但仅覆盖 {year_count} 个不同年份（< 3 年），"
                "仍存在小样本/同一年份偏置风险，建议补齐近 3–5 年跨年真题或参考教师 PPT/讲义。"
            )
    else:
        small_sample_message = ""

    clean_ocr_q = max(0, int(ocr_question_count))
    clean_ocr_pages = max(0, int(ocr_needed_pages))
    ocr_review_required = clean_ocr_q > 0 or clean_ocr_pages > 0
    if ocr_review_required:
        ocr_review_message = (
            f"检测到 {clean_ocr_pages} 个扫描/低文本页（涉及 {clean_ocr_q} 条题账/页记录需 OCR 复核）："
            "积分、矩阵、电路图与手写公式请务必人工对照原卷核对。"
        )
    else:
        ocr_review_message = ""

    resolved_mode = detect_study_mode(
        study_mode=study_mode,
        kaoyan_track=kaoyan_track,
        context_text=context_text,
    )
    preserve_derivations = resolved_mode == "kaoyan_competition"
    if preserve_derivations:
        derivation_guardrail_message = (
            "考研压轴/竞赛模式已启用推导红线（preserve_derivations=True）："
            "禁止动作链删减定理推导过程与低频综合变式。"
        )
    else:
        derivation_guardrail_message = (
            "标准期末/考证模式：动作链聚焦高频解题动作，但所有公式/定理的适用边界前提严禁省略。"
        )

    return {
        "paper_count": clean_papers,
        "distinct_years": clean_years,
        "year_count": year_count,
        "small_sample_warning": small_sample_warning,
        "small_sample_message": small_sample_message,
        "ocr_review_required": ocr_review_required,
        "ocr_question_count": clean_ocr_q,
        "ocr_needed_pages": clean_ocr_pages,
        "ocr_review_message": ocr_review_message,
        "study_mode": resolved_mode,
        "preserve_derivations": preserve_derivations,
        "derivation_guardrail_message": derivation_guardrail_message,
    }


def _extract_exam_year(filename: str, opening_text: str = "") -> int | None:
    m = _YEAR_RE.search(filename or "")
    if m:
        return int(m.group(1))
    m2 = _YEAR_RE.search((opening_text or "")[:800])
    if m2:
        return int(m2.group(1))
    return None


def _segment_text_exam(text: str) -> list[SegmentedQuestion]:
    """Run the same deterministic section/question/points state machine on Markdown/TXT papers."""
    questions: list[SegmentedQuestion] = []
    buf: OpenQuestionBuffer | None = None
    section_type: QuestionType | None = None
    section_points: float | None = None

    for raw_line in (text or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        sec_t, sec_p = _parse_section_header(line)
        if sec_t is not None or sec_p is not None:
            done = _flush_buffer(buf)
            if done is not None:
                questions.append(done)
            buf = None
            if sec_t is not None:
                section_type = sec_t
                section_points = sec_p
            elif sec_p is not None:
                section_points = sec_p
            continue

        q_no = _extract_question_no(line)
        if q_no is not None:
            done = _flush_buffer(buf)
            if done is not None:
                questions.append(done)
            q_type = _infer_question_type(line, section_type)
            pts, pts_src = _resolve_points(
                text=line,
                q_type=q_type,
                section_points=section_points,
            )
            buf = OpenQuestionBuffer(
                question_no=q_no,
                question_type=q_type,
                start_page=1,
                bbox_norm=None,
                points=pts,
                points_source=pts_src,
                continuation_pages=[],
                text_parts=[line],
            )
        elif buf is not None:
            buf.append_text(1, line)
            if buf.points_source != "explicit":
                exp = _extract_explicit_points(line)
                if exp is not None:
                    buf.points = exp
                    buf.points_source = "explicit"
            if buf.question_type == "unknown":
                inferred = _infer_question_type("\n".join(buf.text_parts), section_type)
                if inferred != "unknown":
                    buf.question_type = inferred
                    if buf.points_source == "inferred_default":
                        buf.points = float(INFERRED_DEFAULT_POINTS.get(inferred, 5.0))

    tail = _flush_buffer(buf)
    if tail is not None:
        questions.append(tail)
    return questions


def _parse_past_exam_file(
    path: Path,
    rel_path: str,
    *,
    use_offline_ocr_if_available: bool = False,
) -> dict[str, Any]:
    """Parse one past-exam file into segmented questions + OCR diagnostics."""
    suffix = path.suffix.lower()
    opening_text = ""
    ocr_pages: dict[int, str] = {}
    reused_ocr_pages: set[int] = set()
    questions: list[SegmentedQuestion] = []

    if suffix == ".pdf":
        from deeptutor.services.pdf_backend import open_pdf

        try:
            with open_pdf(path) as doc:
                if len(doc) > 0:
                    opening_text = str(doc[0].extract_text() or "")[:1000]
        except Exception:
            opening_text = ""

        segmenter = PdfExamSegmenter(
            reading_store=None,
            use_offline_ocr_if_available=use_offline_ocr_if_available,
        )
        try:
            outcomes, questions = segmenter.segment_pdf_file(path)
        except Exception:
            outcomes, questions = [], []
            ocr_pages[1] = "pdf_read_error"
        for outcome in outcomes:
            if outcome.page_status == "needs_ocr":
                ocr_pages[outcome.page_1based] = str(outcome.ocr_reason or "needs_ocr")
            elif outcome.reused_ocr_cache:
                reused_ocr_pages.add(outcome.page_1based)
    elif suffix in {".md", ".markdown", ".txt", ".rst"}:
        try:
            content = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            content = ""
        opening_text = content[:1000]
        questions = _segment_text_exam(content)
    else:
        try:
            from deeptutor.utils.document_extractor import extract_text_from_path

            content = str(extract_text_from_path(path) or "")
        except Exception:
            content = ""
        opening_text = content[:1000]
        questions = _segment_text_exam(content)

    exam_year = _extract_exam_year(rel_path, opening_text)
    return {
        "paper": rel_path,
        "exam_year": exam_year,
        "questions": questions,
        "ocr_pages": ocr_pages,
        "reused_ocr_pages": reused_ocr_pages,
    }


def analyze_kb_exam_weights(
    kb_dir: Path,
    *,
    kb_name: str | None = None,
    roles_by_file: Mapping[str, str] | None = None,
    subject_id: str | None = None,
    study_mode: str | None = None,
    kaoyan_track: str | None = None,
    context_text: str | None = None,
    allow_llm_disambig: bool = False,
    allow_llm_syllabus_fallback: bool = False,
    llm_disambig_caller: Callable[[str, list[dict[str, Any]]], LlmKcDisambigOutput | dict[str, Any] | None] | None = None,
    use_offline_ocr_if_available: bool = False,
) -> dict[str, Any]:
    """Run deterministic past-exam segmentation, syllabus anchoring, and 100.0% weight rollup."""
    from deeptutor.knowledge.doc_roles import resolve_kb_document_roles, summarize_kb_pools

    kb_path = Path(kb_dir)
    resolved_kb_name = kb_name or kb_path.name
    if roles_by_file is None:
        roles_map, _ = resolve_kb_document_roles(kb_path, persist_auto=False, sync_hub=False)
    else:
        roles_map = dict(roles_by_file)

    pool_summary = summarize_kb_pools(roles_map)
    past_exam_files = sorted(rel for rel, role in roles_map.items() if role == "past_exam")

    tree: SyllabusAnchorTree = build_syllabus_anchor_tree(
        kb_path,
        roles_by_file=roles_map,
        subject_id=subject_id,
        allow_llm_fallback=allow_llm_syllabus_fallback,
    )
    anchor_by_id = {item.anchor_id: item for item in tree.items}
    bm25_index = build_anchor_bm25_index(tree)

    ledger: list[dict[str, Any]] = []
    distinct_years: list[int] = []
    ocr_needed_pages_total = 0
    ocr_question_count = 0

    raw_dir = kb_path / "raw"
    parsed_papers: list[str] = []
    for rel in past_exam_files:
        fpath = raw_dir / rel
        if not fpath.is_file():
            continue
        parsed_papers.append(rel)
        parsed = _parse_past_exam_file(
            fpath,
            rel,
            use_offline_ocr_if_available=use_offline_ocr_if_available,
        )
        exam_year = parsed["exam_year"]
        if exam_year is not None:
            distinct_years.append(exam_year)
        ocr_pages: dict[int, str] = parsed["ocr_pages"]
        reused_ocr_pages: set[int] = parsed["reused_ocr_pages"]
        ocr_needed_pages_total += len(ocr_pages)

        pages_with_questions: set[int] = set()
        for q in parsed["questions"]:
            pages_touched = {q.page_1based, *q.continuation_pages}
            pages_with_questions.update(pages_touched)
            needs_ocr_review = bool(
                (pages_touched & set(ocr_pages.keys()))
                or (pages_touched & reused_ocr_pages)
            )
            ocr_reason = next(
                (ocr_pages[p] for p in sorted(pages_touched) if p in ocr_pages),
                "reused_ocr_cache" if (pages_touched & reused_ocr_pages) else "",
            )
            if needs_ocr_review:
                ocr_question_count += 1

            mapped = map_question_to_anchor(
                q.text,
                bm25_index,
                allow_llm_disambig=allow_llm_disambig,
                llm_caller=llm_disambig_caller,
            )
            anchor_id = mapped["anchor_id"] or "__unmapped__"
            anchor_obj = anchor_by_id.get(anchor_id)
            anchor_title = (
                anchor_obj.title
                if anchor_obj is not None
                else (mapped["anchor_title"] or "未归类条目 / Unmapped")
            )
            chapter = anchor_obj.chapter if anchor_obj is not None else "未归类 / Unmapped"
            ledger.append(
                {
                    "exam_year": exam_year,
                    "paper": rel,
                    "question_no": q.question_no,
                    "question_type": q.question_type,
                    "points": round(float(q.points), 2),
                    "points_source": q.points_source,
                    "anchor_id": anchor_id,
                    "anchor_title": anchor_title,
                    "chapter": chapter,
                    "confidence": float(mapped["mapping_confidence"]),
                    "confidence_tier": mapped["confidence_tier"],
                    "mapping_source": mapped["mapping_source"],
                    "ocr_review_required": needs_ocr_review,
                    "ocr_reason": ocr_reason,
                    "page_1based": q.page_1based,
                    "continuation_pages": list(q.continuation_pages),
                    "quote_snippet": q.quote_snippet,
                }
            )

        # Record explicit OCR-review audit rows only for scanned pages that yielded no segmented questions
        for pno, reason in sorted(ocr_pages.items()):
            if pno in pages_with_questions:
                continue
            ocr_question_count += 1
            ledger.append(
                {
                    "exam_year": exam_year,
                    "paper": rel,
                    "question_no": f"p.{pno}(扫描待OCR)",
                    "question_type": "unknown",
                    "points": 0.0,
                    "points_source": "ocr_pending",
                    "anchor_id": "__ocr_pending__",
                    "anchor_title": "待OCR复核（扫描页）",
                    "chapter": "待OCR复核",
                    "confidence": 0.0,
                    "confidence_tier": "low",
                    "mapping_source": "deterministic_bm25",
                    "ocr_review_required": True,
                    "ocr_reason": reason,
                    "page_1based": pno,
                    "continuation_pages": [],
                    "quote_snippet": f"检测到扫描页或缺失字体映射（{reason}），积分/矩阵/电路图公式请人工复核。",
                }
            )

    # Deterministic rollup across scored ledger rows
    scored_rows = [row for row in ledger if float(row["points"]) > 0.0]
    buckets: dict[str, dict[str, Any]] = {}
    for row in scored_rows:
        aid = str(row["anchor_id"])
        bucket = buckets.setdefault(
            aid,
            {
                "anchor_id": aid,
                "anchor_title": row["anchor_title"],
                "chapter": row["chapter"],
                "total_points": 0.0,
                "question_count": 0,
                "years": set(),
                "question_refs": [],
                "ocr_question_count": 0,
                "sample_quotes": [],
            },
        )
        bucket["total_points"] += float(row["points"])
        bucket["question_count"] += 1
        if row["exam_year"] is not None:
            bucket["years"].add(int(row["exam_year"]))
        year_prefix = f"{row['exam_year']}" if row["exam_year"] is not None else Path(row["paper"]).stem
        bucket["question_refs"].append(
            f"{year_prefix}·第{row['question_no']}题({row['points']:g}分,p.{row['page_1based']})"
        )
        if row["ocr_review_required"]:
            bucket["ocr_question_count"] += 1
        if len(bucket["sample_quotes"]) < 3 and row["quote_snippet"]:
            bucket["sample_quotes"].append(row["quote_snippet"])

    ordered_buckets = sorted(
        buckets.values(),
        key=lambda b: (-b["total_points"], -b["question_count"], b["anchor_id"]),
    )
    shares = normalize_share_pct_100([b["total_points"] for b in ordered_buckets])
    total_points = round(sum(b["total_points"] for b in ordered_buckets), 2)

    weight_table: list[dict[str, Any]] = []
    for rank, (b, share) in enumerate(zip(ordered_buckets, shares, strict=True), start=1):
        weight_table.append(
            {
                "rank": rank,
                "anchor_id": b["anchor_id"],
                "anchor_title": b["anchor_title"],
                "chapter": b["chapter"],
                "total_points": round(b["total_points"], 2),
                "share_pct": share,
                "question_count": b["question_count"],
                "years": sorted(b["years"]),
                "question_refs": b["question_refs"],
                "ocr_question_count": b["ocr_question_count"],
                "sample_quotes": b["sample_quotes"],
            }
        )

    share_pct_sum = round(sum(item["share_pct"] for item in weight_table), 1) if weight_table else 0.0

    # Combine caller context, KB name, past-exam & syllabus filenames, and KB metadata so neutral KB names never mask Kaoyan signals.
    kb_meta_track = kaoyan_track
    kb_meta_hints: list[str] = []
    meta_file = kb_path / "metadata.json"
    if meta_file.is_file():
        try:
            import json as _json

            kb_meta = _json.loads(meta_file.read_text(encoding="utf-8"))
            if isinstance(kb_meta, dict):
                if not kb_meta_track and kb_meta.get("kaoyan_track"):
                    kb_meta_track = str(kb_meta["kaoyan_track"]).strip()
                if kb_meta.get("subject_id"):
                    kb_meta_hints.append(str(kb_meta["subject_id"]))
        except (OSError, ValueError):
            pass

    combined_context = " ".join(
        part
        for part in (
            context_text or "",
            resolved_kb_name,
            *parsed_papers,
            *tree.source_files,
            *kb_meta_hints,
        )
        if part
    )
    guardrails = compute_exam_guardrails(
        paper_count=len(parsed_papers),
        distinct_years=distinct_years,
        ocr_question_count=ocr_question_count,
        ocr_needed_pages=ocr_needed_pages_total,
        study_mode=study_mode,
        kaoyan_track=kb_meta_track,
        context_text=combined_context,
    )

    return {
        "kb_name": resolved_kb_name,
        "pool_summary": pool_summary,
        "anchor_source": tree.anchor_source,
        "anchor_files": list(tree.source_files),
        "anchor_item_count": len(tree.items),
        "anchor_note": tree.note,
        "past_exam_files": parsed_papers,
        "total_papers": len(parsed_papers),
        "total_questions": len(scored_rows),
        "total_points": total_points,
        "share_pct_sum": share_pct_sum,
        "weight_table": weight_table,
        "ledger": ledger,
        "guardrails": guardrails,
    }


def render_exam_ledger_csv(
    ledger: Sequence[Mapping[str, Any]],
    *,
    total_points: float | None = None,
    share_pct_sum: float | None = None,
    guardrails: Mapping[str, Any] | None = None,
) -> bytes:
    """Render a UTF-8 BOM CSV ledger suitable for direct opening in Excel and lossless parsing."""
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\r\n")
    writer.writerow(CSV_COLUMNS)

    scored_count = 0
    computed_points = 0.0
    ocr_rows = 0
    for row in ledger:
        pts = float(row.get("points") or 0.0)
        if pts > 0.0:
            scored_count += 1
            computed_points += pts
        ocr_flag = bool(row.get("ocr_review_required"))
        if ocr_flag:
            ocr_rows += 1
        year_val = row.get("exam_year")
        conf = float(row.get("confidence", row.get("mapping_confidence", 0.0)) or 0.0)
        writer.writerow(
            [
                "" if year_val is None else str(year_val),
                str(row.get("paper") or row.get("filename") or ""),
                str(row.get("question_no") or ""),
                str(row.get("question_type") or "unknown"),
                f"{pts:g}",
                str(row.get("points_source") or ""),
                str(row.get("anchor_title") or row.get("mapped_kc_id") or "未归类"),
                f"{conf:.4f}",
                "是" if ocr_flag else "否",
                str(row.get("page_1based") or ""),
                " ".join(str(row.get("quote_snippet") or "").split())[:200],
            ]
        )

    final_points = round(computed_points if total_points is None else float(total_points), 2)
    final_share_sum = (
        (100.0 if final_points > 0.0 else 0.0)
        if share_pct_sum is None
        else round(float(share_pct_sum), 1)
    )
    gr = guardrails or {}
    notes: list[str] = [f"占比总和={final_share_sum:.1f}%"]
    if gr.get("small_sample_warning"):
        p_cnt = int(gr.get("paper_count") or 0)
        raw_y_cnt = gr.get("year_count")
        if raw_y_cnt is None:
            raw_years = gr.get("distinct_years")
            y_cnt = len(raw_years) if isinstance(raw_years, (list, tuple, set)) else 0
        else:
            y_cnt = int(raw_y_cnt)
        notes.append(f"小样本警示({p_cnt}套/{y_cnt}年)")
    if gr.get("ocr_review_required"):
        notes.append(f"OCR需复核({gr.get('ocr_question_count', ocr_rows)}条)")
    if gr.get("preserve_derivations"):
        notes.append("考研/竞赛推导红线=开启")

    writer.writerow(
        [
            "校验汇总",
            f"共{gr.get('paper_count', '')}套卷" if gr.get("paper_count") is not None else "汇总",
            f"计分题{scored_count}道",
            f"总行数{len(ledger)}",
            f"{final_points:g}",
            "deterministic_sum",
            f"占比校验={final_share_sum:.1f}%",
            "1.0000",
            f"OCR复核={ocr_rows}",
            "",
            " | ".join(notes),
        ]
    )
    return ("\ufeff" + buf.getvalue()).encode("utf-8")


def render_exam_set_csv(
    set_summary: Mapping[str, Any],
    evidence_rows: Sequence[Mapping[str, Any]],
    ocr_pages: Sequence[Mapping[str, Any]] = (),
    *,
    members: Sequence[Mapping[str, Any]] = (),
    kc_name_map: Mapping[str, str] | None = None,
    guardrails: Mapping[str, Any] | None = None,
) -> bytes:
    """Render an ``ExamHeatmapStore`` paper set into the standard UTF-8 BOM CSV ledger."""
    ocr_page_keys = {
        (str(p.get("material_id") or ""), int(p.get("page_1based") or 0)): str(
            p.get("reason") or "needs_ocr"
        )
        for p in ocr_pages
    }
    member_year_by_id: dict[str, int] = {}
    member_years: set[int] = set()
    for mem in members:
        mid = str(mem.get("material_id") or "")
        yr = mem.get("exam_year")
        if isinstance(yr, int) and not isinstance(yr, bool):
            member_years.add(yr)
            if mid:
                member_year_by_id[mid] = yr

    names = kc_name_map or {}
    ledger: list[dict[str, Any]] = []
    evidence_covered_pages: set[tuple[str, int]] = set()
    for ev in evidence_rows:
        kid = str(ev.get("mapped_kc_id") or "").strip()
        anchor_title = names.get(kid, kid) if kid else "未归类"
        doc_id = str(ev.get("source_doc_id") or "")
        pno = int(ev.get("page_1based") or 1)
        cont = [int(p) for p in (ev.get("continuation_pages") or [])]
        for touched_p in (pno, *cont):
            evidence_covered_pages.add((doc_id, touched_p))
        ocr_hit = any((doc_id, p) in ocr_page_keys for p in (pno, *cont))
        ev_year = ev.get("exam_year")
        if isinstance(ev_year, int) and not isinstance(ev_year, bool):
            member_years.add(ev_year)
        ledger.append(
            {
                "exam_year": ev_year,
                "paper": ev.get("filename") or doc_id,
                "question_no": ev.get("question_no") or "",
                "question_type": ev.get("question_type") or "unknown",
                "points": float(ev.get("points") or 0.0),
                "points_source": ev.get("points_source") or "",
                "anchor_title": anchor_title,
                "confidence": float(ev.get("mapping_confidence") or 0.0),
                "ocr_review_required": ocr_hit,
                "page_1based": pno,
                "quote_snippet": ev.get("quote_snippet") or "",
            }
        )
    # Include unparsed OCR-needed pages (skip pages already covered by evidence rows to avoid double-counting)
    for page_info in ocr_pages:
        mid = str(page_info.get("material_id") or "")
        pno = int(page_info.get("page_1based") or 1)
        if (mid, pno) in evidence_covered_pages:
            continue
        ledger.append(
            {
                "exam_year": member_year_by_id.get(mid),
                "paper": page_info.get("filename") or mid,
                "question_no": f"p.{pno}(扫描待OCR)",
                "question_type": "unknown",
                "points": 0.0,
                "points_source": "ocr_pending",
                "anchor_title": "待OCR复核（扫描页）",
                "confidence": 0.0,
                "ocr_review_required": True,
                "page_1based": pno,
                "quote_snippet": f"扫描/低文本页（{page_info.get('reason', 'needs_ocr')}），请人工核对公式。",
            }
        )

    effective_guardrails = guardrails or compute_exam_guardrails(
        paper_count=int(set_summary.get("member_count") or 0),
        distinct_years=sorted(member_years),
        ocr_question_count=sum(1 for r in ledger if r["ocr_review_required"]),
        ocr_needed_pages=len(ocr_pages),
        kaoyan_track=set_summary.get("kaoyan_track"),
    )
    return render_exam_ledger_csv(ledger, guardrails=effective_guardrails)


__all__ = [
    "CSV_COLUMNS",
    "StudyMode",
    "analyze_kb_exam_weights",
    "compute_exam_guardrails",
    "detect_study_mode",
    "normalize_share_pct_100",
    "render_exam_ledger_csv",
    "render_exam_set_csv",
]
