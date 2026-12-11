"""Deterministic chat tool ``exam_weight_analyzer`` for past-exam weighting, action chains & CSV export."""

from __future__ import annotations

import asyncio
from pathlib import Path
import re
from typing import Any

from deeptutor.core.tool_protocol import (
    BaseTool,
    ToolDefinition,
    ToolParameter,
    ToolResult,
)
from deeptutor.knowledge.doc_roles import (
    REFERENCE_ROLES,
    resolve_kb_document_roles,
)
from deeptutor.services.exam_heatmap.exam_weight_analyzer import (
    analyze_kb_exam_weights,
    detect_study_mode,
    render_exam_ledger_csv,
)
from deeptutor.services.exam_heatmap.kc_mapper import tokenize_math_text
from deeptutor.tools.prompting import load_prompt_hints

_BOUNDARY_RE = re.compile(
    r"(?:前提|适用条件|适用范围|满足|当且仅当|假设|边界|要求|限制|注意|易错|条件|收敛|连续|可导|无环|非负|单调|正定"
    r"|precondition|condition|assuming|provided|valid\s+when|applicable|requires|constraint|if\s+and\s+only\s+if)",
    re.I,
)
_STEP_RE = re.compile(
    r"(?:步骤|方法|算法|公式|求解|计算|定义|定理|例\s*\d|例题|解法|流程|思路"
    r"|step\s*\d|algorithm|formula|method|theorem|definition|example|procedure)",
    re.I,
)
_DERIVATION_RE = re.compile(
    r"(?:证明|证\s*[:：]|推导|推论|引理|变式|推广|由.*可得|两边积分|数学归纳"
    r"|proof\b|derivation|corollary|lemma|variant|generalization)",
    re.I,
)
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[。！？；.!?;])\s+|\n+")
_CHAPTER_PREFIX_STRIP_RE = re.compile(
    r"(?:第\s*[一二三四五六七八九十百\d]+\s*[章节单元部分模块篇]"
    r"|\b(?:chapter|section|unit|module|part)\s+\d+(?:\.\d+)*\b"
    r"|[一二三四五六七八九十]+\s*[、.．]"
    r"|\b\d+(?:\.\d+)+\b"
    r"|(?:（|\()\s*(?:重点掌握|熟练掌握|掌握|熟悉|了解|理解)\s*(?:）|\)))",
    re.I,
)


def _build_reference_search_queries(target_title: str) -> list[str]:
    """Strip chapter/section numbers so textbook lookup never hits a wrong Chapter-N outline node."""
    parts = [p.strip() for p in re.split(r"\s*·\s*", str(target_title or "")) if p.strip()]
    cleaned_parts: list[str] = []
    for part in parts:
        cleaned = _CHAPTER_PREFIX_STRIP_RE.sub(" ", part)
        cleaned = re.sub(r"\s+", " ", cleaned).strip(" -—:：·、，,")
        if cleaned:
            cleaned_parts.append(cleaned)
    queries: list[str] = []
    if len(cleaned_parts) >= 2:
        # Prefer the specific sub-topic first (avoids chapter-name dilution), then combined topic.
        queries.append(cleaned_parts[-1])
        combined = " ".join(dict.fromkeys(cleaned_parts))
        if combined != cleaned_parts[-1]:
            queries.append(combined)
    elif cleaned_parts:
        queries.append(cleaned_parts[0])
    fallback = str(target_title or "").strip()
    if fallback and fallback not in queries:
        queries.append(fallback)
    return queries


def _match_weight_entry(
    target: str,
    weight_table: list[dict[str, Any]],
) -> dict[str, Any] | None:
    """Match an explicit short or full target title against deterministic weight_table rows."""
    cleaned = str(target or "").strip()
    if not cleaned or not weight_table:
        return None
    norm = cleaned.casefold()
    for row in weight_table:
        if str(row.get("anchor_title") or "").strip().casefold() == norm:
            return row
    # Substring match (e.g. "哈夫曼树" -> "第2章 树与二叉树 · 2.1 哈夫曼树与WPL")
    substring_hits = [
        row
        for row in weight_table
        if norm in str(row.get("anchor_title") or "").casefold()
        or str(row.get("anchor_title") or "").strip().casefold() in norm
    ]
    if substring_hits:
        return substring_hits[0]
    # Token containment fallback
    t_tokens = set(tokenize_math_text(cleaned))
    if not t_tokens:
        return None
    best_row: dict[str, Any] | None = None
    best_ratio = 0.0
    for row in weight_table:
        r_tokens = set(tokenize_math_text(str(row.get("anchor_title") or "")))
        if not r_tokens:
            continue
        overlap = len(t_tokens & r_tokens)
        ratio = overlap / max(1, min(len(t_tokens), len(r_tokens)))
        if ratio >= 0.5 and ratio > best_ratio:
            best_ratio = ratio
            best_row = row
    return best_row


def _read_pptx_slides(path: Path) -> list[tuple[int, str]]:
    """Read per-slide text from a .pptx OOXML archive using only stdlib zipfile + xml."""
    import xml.etree.ElementTree as ET
    import zipfile

    slides: list[tuple[int, str]] = []
    try:
        with zipfile.ZipFile(path, "r") as zf:
            slide_names = [
                name
                for name in zf.namelist()
                if re.fullmatch(r"ppt/slides/slide\d+\.xml", name)
            ]
            slide_names.sort(
                key=lambda n: int(re.search(r"slide(\d+)\.xml$", n).group(1))  # type: ignore[union-attr]
            )
            for idx, name in enumerate(slide_names, start=1):
                try:
                    root = ET.fromstring(zf.read(name))
                except ET.ParseError:
                    continue
                texts = [
                    el.text.strip()
                    for el in root.iter()
                    if el.tag.endswith("}t") and el.text and el.text.strip()
                ]
                joined = " ".join(texts).strip()
                if joined:
                    slides.append((idx, joined))
    except Exception:
        return []
    return slides


def _split_sentences(text: str) -> list[str]:
    out: list[str] = []
    for part in _SENTENCE_SPLIT_RE.split(str(text or "")):
        cleaned = " ".join(part.split()).strip()
        if len(cleaned) >= 6:
            out.append(cleaned)
    return out


def _extract_trigger_keywords(target_title: str, sample_quotes: list[str]) -> list[str]:
    """Extract concise stem trigger keywords from matched exam questions and target title."""
    triggers: list[str] = []
    seen: set[str] = set()
    # Add meaningful segments from target title
    for seg in re.split(r"[\s·—\-/、，,：:()（）\[\]【】]+", target_title):
        tok = seg.strip()
        if len(tok) >= 2 and not tok.isdigit() and not re.fullmatch(r"第[一二三四五六七八九十\d]+[章节]", tok):
            key = tok.casefold()
            if key not in seen:
                seen.add(key)
                triggers.append(tok)
    # Extract recurring exam stem cues (verbs/noun phrases) from matched exam quotes
    cue_re = re.compile(
        r"(?:求[\u4e00-\u9fffA-Za-z0-9_]{2,12}|计算[\u4e00-\u9fffA-Za-z0-9_]{2,12}"
        r"|证明[\u4e00-\u9fffA-Za-z0-9_]{2,12}|判断[\u4e00-\u9fffA-Za-z0-9_]{2,12}"
        r"|构造[\u4e00-\u9fffA-Za-z0-9_]{2,12}|时间复杂度|空间复杂度|最短路径|遍历|平衡|哈希|排序"
        r"|[A-Za-z][A-Za-z0-9_+\-]{2,20})"
    )
    for quote in sample_quotes[:4]:
        for match in cue_re.findall(quote):
            tok = match.strip()
            key = tok.casefold()
            if len(tok) >= 2 and key not in seen:
                seen.add(key)
                triggers.append(tok)
            if len(triggers) >= 10:
                break
        if len(triggers) >= 10:
            break
    return triggers[:10]


def _scan_reference_files_fallback(
    kb_dir: Path,
    roles_map: dict[str, str],
    query: str,
    *,
    top_k: int = 4,
) -> list[dict[str, Any]]:
    """Fallback deterministic lexical scan strictly over ``textbook`` + ``slides`` files."""
    ref_files = sorted(rel for rel, role in roles_map.items() if role in REFERENCE_ROLES)
    if not ref_files:
        return []
    q_tokens = set(tokenize_math_text(query))
    if not q_tokens:
        return []

    raw_dir = kb_dir / "raw"
    scored: list[tuple[int, str, int, str, str]] = []
    for rel in ref_files:
        fpath = raw_dir / rel
        if not fpath.is_file():
            continue
        role = roles_map[rel]
        pages: list[tuple[int, str]] = []
        suffix = fpath.suffix.lower()
        if suffix == ".pdf":
            try:
                from deeptutor.services.pdf_backend import open_pdf

                with open_pdf(fpath) as doc:
                    for idx in range(len(doc)):
                        txt = str(doc[idx].extract_text() or "").strip()
                        if txt:
                            pages.append((idx + 1, txt))
            except Exception:
                continue
        elif suffix in {".md", ".markdown", ".txt", ".rst"}:
            try:
                text = fpath.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            sections = [s.strip() for s in re.split(r"\n(?=#{1,3}\s+)", text) if s.strip()]
            if not sections and text.strip():
                sections = [text.strip()]
            pages = [(i + 1, sec) for i, sec in enumerate(sections)]
        elif suffix == ".pptx":
            pages = _read_pptx_slides(fpath)
            if not pages:
                continue
        else:
            try:
                from deeptutor.utils.document_extractor import extract_text_from_path

                extracted = str(extract_text_from_path(fpath) or "").strip()
                if not extracted:
                    continue
                pages = [(1, extracted)]
            except Exception:
                continue

        for pno, ptext in pages:
            p_tokens = set(tokenize_math_text(ptext))
            overlap = len(q_tokens & p_tokens)
            if overlap > 0:
                scored.append((overlap, rel, pno, role, ptext))

    scored.sort(key=lambda item: (-item[0], item[1], item[2]))
    results: list[dict[str, Any]] = []
    for _score, rel, pno, role, ptext in scored[:top_k]:
        results.append(
            {
                "source": rel,
                "page": pno,
                "physical_page": pno,
                "doc_role": role,
                "evidence_text": ptext[:1800],
            }
        )
    return results


async def _retrieve_reference_passages(
    *,
    kb_base_dir: Path,
    kb_name: str,
    kb_dir: Path,
    roles_map: dict[str, str],
    query: str,
    top_k: int = 4,
) -> list[dict[str, Any]]:
    """Retrieve passages STRICTLY from the ``textbook`` + ``slides`` reference pool."""
    from deeptutor.services.rag.native_search import search_registered

    ref_files = {rel for rel, role in roles_map.items() if role in REFERENCE_ROLES}
    non_ref_basenames = {
        Path(rel).name for rel, role in roles_map.items() if role not in REFERENCE_ROLES
    }
    unambiguous_ref_basenames = {
        Path(rel).name for rel in ref_files if Path(rel).name not in non_ref_basenames
    }
    if not ref_files:
        return []

    passages: list[dict[str, Any]] = []
    search_queries = _build_reference_search_queries(query)
    for candidate_q in search_queries:
        try:
            res = await search_registered(
                kb_base_dir,
                kb_name,
                candidate_q,
                "native",
                {"doc_role": "textbook", "top_k": top_k},
            )
        except Exception:
            res = None

        if isinstance(res, dict) and res.get("sources"):
            for src in res["sources"]:
                if not isinstance(src, dict):
                    continue
                src_name = str(src.get("source") or src.get("document_key") or "").replace("\\", "/").strip("/")
                src_role = str(src.get("doc_role") or "").strip().lower()
                if src_role and src_role not in REFERENCE_ROLES:
                    continue
                if not src_role and src_name not in ref_files:
                    if "/" in src_name or Path(src_name).name not in unambiguous_ref_basenames:
                        continue
                resolved_role = src_role or roles_map.get(src_name) or "textbook"
                if resolved_role not in REFERENCE_ROLES:
                    continue
                passages.append(
                    {
                        "source": src_name,
                        "page": src.get("physical_page") or src.get("page") or src.get("locator") or 1,
                        "doc_role": resolved_role,
                        "evidence_text": str(src.get("evidence_text") or src.get("content") or "")[:1800],
                    }
                )
        if passages:
            break

    if not passages:
        fallback_q = search_queries[0] if search_queries else query
        passages = await asyncio.to_thread(
            _scan_reference_files_fallback,
            kb_dir,
            roles_map,
            fallback_q,
            top_k=top_k,
        )

    return [p for p in passages if p.get("doc_role") in REFERENCE_ROLES][:top_k]


def _distill_action_chain(
    *,
    target_title: str,
    weight_entry: dict[str, Any] | None,
    passages: list[dict[str, Any]],
    preserve_derivations: bool,
) -> dict[str, Any]:
    """Build a structured exam action chain strictly grounded in reference-pool passages."""
    sample_quotes = list((weight_entry or {}).get("sample_quotes") or [])
    triggers = _extract_trigger_keywords(target_title, sample_quotes)

    boundary_preconditions: list[str] = []
    standard_steps: list[str] = []
    derivation_notes: list[str] = []
    citations: list[dict[str, Any]] = []

    for item in passages:
        src = str(item.get("source") or "")
        page = item.get("page") or 1
        role = str(item.get("doc_role") or "textbook")
        text = str(item.get("evidence_text") or "")
        sentences = _split_sentences(text)

        kept_excerpt_parts: list[str] = []
        for sent in sentences:
            is_boundary = bool(_BOUNDARY_RE.search(sent))
            is_derivation = bool(_DERIVATION_RE.search(sent))
            is_step = bool(_STEP_RE.search(sent))

            if is_boundary and len(boundary_preconditions) < 5:
                boundary_preconditions.append(f"{sent}（{src} p.{page}）")
            if is_derivation:
                if preserve_derivations:
                    if len(derivation_notes) < 5:
                        derivation_notes.append(f"{sent}（{src} p.{page}）")
                    kept_excerpt_parts.append(sent)
                # In standard mode, skip non-boundary pure derivation prose
                elif is_boundary:
                    kept_excerpt_parts.append(sent)
                continue
            if is_step and len(standard_steps) < 6:
                standard_steps.append(f"{sent}（{src} p.{page}）")
            kept_excerpt_parts.append(sent)

        if not standard_steps and kept_excerpt_parts:
            standard_steps.append(f"{kept_excerpt_parts[0][:220]}（{src} p.{page}）")

        citations.append(
            {
                "source": src,
                "page": page,
                "doc_role": role,
                "excerpt": " ".join(kept_excerpt_parts)[:500] if kept_excerpt_parts else text[:500],
            }
        )

    if not boundary_preconditions:
        boundary_preconditions.append(
            "【边界前提必核】作答前请对照原书确认定理/公式的适用前提、边界条件与特例（适用前提不可省略）。"
        )

    return {
        "target": target_title,
        "share_pct": (weight_entry or {}).get("share_pct"),
        "total_points": (weight_entry or {}).get("total_points"),
        "question_count": (weight_entry or {}).get("question_count"),
        "question_refs": list((weight_entry or {}).get("question_refs") or []),
        "trigger_keywords": triggers,
        "boundary_preconditions": boundary_preconditions,
        "boundary_preconditions_mandatory": True,
        "standard_steps": standard_steps,
        "preserve_derivations": preserve_derivations,
        "derivation_trimmed": not preserve_derivations,
        "derivation_notes": derivation_notes if preserve_derivations else [],
        "reference_citations": citations,
        "reference_pool_only": True,
    }


def _format_weight_markdown(analysis: dict[str, Any]) -> str:
    gr = analysis["guardrails"]
    lines: list[str] = [
        f"## 确定性真题算权报告 · `{analysis['kb_name']}`",
        f"- **考纲锚点来源**：`{analysis['anchor_source']}`（{analysis['anchor_note']}）",
        f"- **真题样本统计**：解析 `past_exam` 池共 **{analysis['total_papers']} 套试卷**、"
        f"**{analysis['total_questions']} 道计分题**、总分池 **{analysis['total_points']:g} 分**，"
        f"占比校验总和 = **{analysis['share_pct_sum']:.1f}%**",
    ]
    if gr["small_sample_warning"]:
        lines.append(f"- **⚠️ 小样本过拟合警示**：{gr['small_sample_message']}")
    if gr["ocr_review_required"]:
        lines.append(f"- **⚠️ OCR 公式复核红线**：{gr['ocr_review_message']}")
    lines.append(f"- **推导边界策略（`{gr['study_mode']}`）**：{gr['derivation_guardrail_message']}")

    table = analysis.get("weight_table") or []
    if not table:
        lines.append(
            "\n未从 `past_exam` 池提取到可计分题目。请确认资料组内历年真题已标记为 `past_exam`（或非纯扫描空壳 PDF）。"
        )
        return "\n".join(lines)

    lines.extend(
        [
            "",
            "| 排名 | 考纲/章节锚点 | 累计分值 | 占比(%) | 题数 | 覆盖年份 | 真题题号溯源 |",
            "|---:|---|---:|---:|---:|---|---|",
        ]
    )
    for row in table:
        years_str = ", ".join(str(y) for y in row["years"]) if row["years"] else "未知"
        refs = "；".join(row["question_refs"][:6])
        if len(row["question_refs"]) > 6:
            refs += f" 等共{len(row['question_refs'])}题"
        ocr_mark = f" [含{row['ocr_question_count']}题待OCR复核]" if row["ocr_question_count"] else ""
        lines.append(
            f"| {row['rank']} | {row['anchor_title']}{ocr_mark} | {row['total_points']:g} "
            f"| {row['share_pct']:.1f}% | {row['question_count']} | {years_str} | {refs} |"
        )
    lines.append(
        f"| — | **合计校验** | **{analysis['total_points']:g}** | **{analysis['share_pct_sum']:.1f}%** "
        f"| **{analysis['total_questions']}** | — | 确定性最大余额归一化（恒等于 100.0%） |"
    )
    lines.append(
        "\n> 下一步可调用 `exam_weight_analyzer(action='build_action_chains')` 严格在教材/讲义池抽取高频靶点考场动作链，"
        "或调用 `exam_weight_analyzer(action='export_csv')` 导出完整逐题台账 CSV 复核。"
    )
    return "\n".join(lines)


def _format_action_chains_markdown(
    kb_name: str,
    chains: list[dict[str, Any]],
    guardrails: dict[str, Any],
) -> str:
    lines: list[str] = [
        f"## 双库对照 · 考场动作链证据包 · `{kb_name}`",
        "- **检索隔离约束**：严格仅从 `textbook` + `slides` 知识池抽取（0 切片来自考纲/真题池）。",
        f"- **推导红线策略（`{guardrails['study_mode']}`，`preserve_derivations={guardrails['preserve_derivations']}`）**："
        f"{guardrails['derivation_guardrail_message']}",
    ]
    if guardrails.get("small_sample_warning"):
        lines.append(f"- **⚠️ 小样本警示**：{guardrails['small_sample_message']}")
    if guardrails.get("ocr_review_required"):
        lines.append(f"- **⚠️ OCR 复核**：{guardrails['ocr_review_message']}")

    for idx, ch in enumerate(chains, start=1):
        share_txt = f"（占分 {ch['share_pct']:.1f}% · {ch['question_count']}题）" if ch.get("share_pct") is not None else ""
        lines.append(f"\n### {idx}. {ch['target']}{share_txt}")
        lines.append(f"- **题干触发关键词**：{', '.join(ch['trigger_keywords']) or '（以原题干术语为准）'}")
        lines.append("- **边界适用前提（严禁省略）**：")
        for b in ch["boundary_preconditions"]:
            lines.append(f"  - {b}")
        lines.append("- **标准求解动作步骤**：")
        if ch["standard_steps"]:
            for s in ch["standard_steps"]:
                lines.append(f"  - {s}")
        else:
            lines.append("  - 未在教材/讲义池检索到对应求解步骤，请核对教材是否已上传并标记为 `textbook`/`slides`。")
        if ch["preserve_derivations"]:
            lines.append("- **定理推导与压轴变式（考研/竞赛模式强制保留）**：")
            if ch["derivation_notes"]:
                for d in ch["derivation_notes"]:
                    lines.append(f"  - {d}")
            else:
                lines.append("  - 原书命中片段中未包含完整证明段落，建议结合页码精读原书推导并补全变式。")
        if ch["reference_citations"]:
            cites = "；".join(
                f"{c['source']} p.{c['page']} [{c['doc_role']}]" for c in ch["reference_citations"]
            )
            lines.append(f"- **原书页码引用**：{cites}")
    return "\n".join(lines)


def _write_csv_export(
    *,
    kb_dir: Path,
    kb_name: str,
    csv_bytes: bytes,
    kwargs: dict[str, Any],
) -> dict[str, Any]:
    """Write UTF-8 BOM CSV to workspace outputs (and publish when workspace binding exists)."""
    safe_kb = re.sub(r"[^A-Za-z0-9\u4e00-\u9fff._-]+", "_", kb_name).strip("_") or "kb"
    filename = f"{safe_kb}_exam_weights.csv"

    # Preferred: publish into the active content workspace under outputs/exam_weights/
    try:
        from deeptutor.services.workspace import get_content_workspace_service

        ws_service = get_content_workspace_service()
        explicit_ws = kwargs.get("_content_workspace_id") or kwargs.get("workspace_id")
        binding = (
            ws_service.binding_by_id(str(explicit_ws))
            if explicit_ws
            else ws_service.current_binding()
        )
        if binding is not None:
            rel_path = f"outputs/exam_weights/{filename}"
            target = (Path(binding.root) / rel_path).resolve()
            target.relative_to(Path(binding.root).resolve())
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(csv_bytes)
            published = ws_service.publish(
                binding,
                [
                    {
                        "path": rel_path,
                        "title": f"{kb_name} 真题算权台账 CSV",
                        "caption": "UTF-8 BOM 逐题可溯源算权台账（可直接用 Excel 打开复核）",
                    }
                ],
            )
            published_rows = [item.to_dict() for item in published]
            first = published_rows[0] if published_rows else {}
            return {
                "file_path": str(target),
                "relative_path": rel_path,
                "filename": filename,
                "download_url": first.get("url") or "",
                "workspace_items": published_rows,
                "published": True,
            }
    except Exception:
        pass

    # Fallback: write under <kb_dir>/exports/
    export_dir = kb_dir / "exports"
    export_dir.mkdir(parents=True, exist_ok=True)
    target = export_dir / filename
    target.write_bytes(csv_bytes)
    return {
        "file_path": str(target),
        "relative_path": f"exports/{filename}",
        "filename": filename,
        "download_url": "",
        "workspace_items": [],
        "published": False,
    }


class ExamWeightAnalyzerTool(BaseTool):
    """Deterministic past-exam weight calculator, dual-pool action-chain builder & CSV exporter."""

    def get_prompt_hints(self, language: str = "en"):
        return load_prompt_hints(self.name, language=language)

    def get_definition(self) -> ToolDefinition:
        definition = ToolDefinition(
            name="exam_weight_analyzer",
            description=(
                "Deterministic past-exam weight & frequency analyzer for an attached knowledge base. "
                "NEVER estimate chapter score shares or exam frequencies from rag snippets or memory — "
                "always call this tool first. Supports three actions: "
                "'analyze_weights' (parse past_exam pool against custom syllabus / textbook TOC / atlas "
                "with exact 100.0% Largest-Remainder shares and 3 honesty guardrails), "
                "'build_action_chains' (extract trigger -> boundary preconditions -> standard steps "
                "STRICTLY from the textbook/slides reference pool), and "
                "'export_csv' (export a UTF-8 BOM question-by-question verification CSV)."
            ),
            parameters=[
                ToolParameter(
                    name="kb_name",
                    type="string",
                    description="Attached knowledge base name to analyze.",
                ),
                ToolParameter(
                    name="action",
                    type="string",
                    required=False,
                    default="analyze_weights",
                    enum=["analyze_weights", "build_action_chains", "export_csv"],
                    description=(
                        "Deterministic operation: 'analyze_weights' (default), "
                        "'build_action_chains', or 'export_csv'."
                    ),
                ),
                ToolParameter(
                    name="targets",
                    type="array",
                    items={"type": "string"},
                    required=False,
                    description=(
                        "For action='build_action_chains': optional high-frequency topic titles. "
                        "Omit to auto-select Top-N targets from deterministic analyze_weights."
                    ),
                ),
                ToolParameter(
                    name="top_n",
                    type="integer",
                    required=False,
                    default=5,
                    minimum=1,
                    maximum=10,
                    description="For action='build_action_chains': number of Top targets to build (default 5).",
                ),
                ToolParameter(
                    name="study_mode",
                    type="string",
                    required=False,
                    default="auto",
                    enum=["auto", "standard", "kaoyan_competition"],
                    description=(
                        "Exam study mode: 'kaoyan_competition' forces preserve_derivations=True "
                        "and forbids trimming proofs/low-frequency variants; 'standard' keeps boundary "
                        "preconditions mandatory; 'auto' infers from kaoyan_track/context."
                    ),
                ),
                ToolParameter(
                    name="kaoyan_track",
                    type="string",
                    required=False,
                    nullable=True,
                    enum=["M1", "M2", "M3"],
                    description="Optional Kaoyan math track (M1/M2/M3); automatically activates derivation protection.",
                ),
                ToolParameter(
                    name="subject_id",
                    type="string",
                    required=False,
                    nullable=True,
                    description="Optional atlas subject fallback hint when neither custom syllabus nor textbook TOC exists.",
                ),
                ToolParameter(
                    name="query_hint",
                    type="string",
                    required=False,
                    nullable=True,
                    description="Optional user intent context used to detect Kaoyan/competition derivation redline.",
                ),
            ],
        )
        schema = definition.to_openai_schema()["function"]["parameters"]
        schema["properties"]["kaoyan_track"]["type"] = ["string", "null"]
        schema["properties"]["kaoyan_track"]["enum"].append(None)
        definition.raw_parameters = schema
        return definition

    async def execute(self, **kwargs: Any) -> ToolResult:
        from deeptutor.multi_user.knowledge_access import resolve_for_rag
        from deeptutor.services.rag.kb_paths import resolve_kb_dir

        kb_name = str(kwargs.get("kb_name") or "").strip()
        if not kb_name:
            raise ValueError("exam_weight_analyzer requires an explicit kb_name.")
        action = str(kwargs.get("action") or "analyze_weights").strip().lower()
        if action not in {"analyze_weights", "build_action_chains", "export_csv"}:
            raise ValueError(
                f"Unsupported exam_weight_analyzer action {action!r}. "
                "Use 'analyze_weights', 'build_action_chains', or 'export_csv'."
            )

        resource = await asyncio.to_thread(resolve_for_rag, kb_name)
        if resource is None:
            return ToolResult(
                content=f"Knowledge base '{kb_name}' is not accessible.",
                success=False,
                metadata={"error_type": "kb_not_accessible", "kb_name": kb_name},
            )
        kb_base_dir = Path(resource.base_dir)
        kb_dir = resolve_kb_dir(kb_base_dir, resource.name)

        study_mode = str(kwargs.get("study_mode") or "auto").strip().lower()
        kaoyan_track = kwargs.get("kaoyan_track")
        subject_id = kwargs.get("subject_id")
        query_hint = str(kwargs.get("query_hint") or "").strip()

        if action == "analyze_weights":
            analysis = await asyncio.to_thread(
                analyze_kb_exam_weights,
                kb_dir,
                kb_name=resource.name,
                subject_id=str(subject_id).strip() if subject_id else None,
                study_mode=study_mode,
                kaoyan_track=str(kaoyan_track).strip() if kaoyan_track else None,
                context_text=query_hint or resource.name,
                allow_llm_disambig=False,
            )
            return ToolResult(
                content=_format_weight_markdown(analysis),
                metadata={"action": "analyze_weights", **analysis},
            )

        if action == "export_csv":
            analysis = await asyncio.to_thread(
                analyze_kb_exam_weights,
                kb_dir,
                kb_name=resource.name,
                subject_id=str(subject_id).strip() if subject_id else None,
                study_mode=study_mode,
                kaoyan_track=str(kaoyan_track).strip() if kaoyan_track else None,
                context_text=query_hint or resource.name,
                allow_llm_disambig=False,
            )
            csv_bytes = await asyncio.to_thread(
                render_exam_ledger_csv,
                analysis["ledger"],
                total_points=analysis["total_points"],
                share_pct_sum=analysis["share_pct_sum"],
                guardrails=analysis["guardrails"],
            )
            export_info = await asyncio.to_thread(
                _write_csv_export,
                kb_dir=kb_dir,
                kb_name=resource.name,
                csv_bytes=csv_bytes,
                kwargs=kwargs,
            )
            lines = [
                f"已导出真题算权可溯源 CSV（UTF-8 BOM，Excel 打开无乱码）：`{export_info['relative_path']}`",
                f"- 共导出 **{len(analysis['ledger'])}** 条明细记录（含 **{analysis['total_questions']}** 道计分题，总分 **{analysis['total_points']:g}** 分，占比校验总和 **{analysis['share_pct_sum']:.1f}%**）。",
            ]
            if export_info.get("download_url"):
                lines.append(f"- 下载地址：`{export_info['download_url']}`")
            gr = analysis["guardrails"]
            if gr.get("small_sample_warning"):
                lines.append(f"- ⚠️ {gr['small_sample_message']}")
            if gr.get("ocr_review_required"):
                lines.append(f"- ⚠️ {gr['ocr_review_message']}")
            sources = [
                {"type": "workspace_item", **row}
                for row in (export_info.get("workspace_items") or [])
            ]
            return ToolResult(
                content="\n".join(lines),
                sources=sources,
                metadata={
                    "action": "export_csv",
                    "kb_name": resource.name,
                    "row_count": len(analysis["ledger"]),
                    "total_questions": analysis["total_questions"],
                    "total_points": analysis["total_points"],
                    "share_pct_sum": analysis["share_pct_sum"],
                    "guardrails": gr,
                    **export_info,
                },
            )

        # action == "build_action_chains"
        roles_map, _ = await asyncio.to_thread(
            resolve_kb_document_roles, kb_dir, persist_auto=False, sync_hub=False
        )
        raw_targets = kwargs.get("targets")
        top_n = max(1, min(10, int(kwargs.get("top_n") or 5)))

        analysis = await asyncio.to_thread(
            analyze_kb_exam_weights,
            kb_dir,
            kb_name=resource.name,
            roles_by_file=roles_map,
            subject_id=str(subject_id).strip() if subject_id else None,
            study_mode=study_mode,
            kaoyan_track=str(kaoyan_track).strip() if kaoyan_track else None,
            context_text=query_hint or resource.name,
            allow_llm_disambig=False,
        )
        weight_table = list(analysis.get("weight_table") or [])

        if isinstance(raw_targets, list) and any(str(t).strip() for t in raw_targets):
            explicit_list = [str(t).strip() for t in raw_targets if str(t).strip()]
            explicit_cap = min(10, max(top_n, len(explicit_list)))
            target_titles = explicit_list[:explicit_cap]
        else:
            target_titles = [row["anchor_title"] for row in weight_table[:top_n]]

        guardrails = dict(analysis["guardrails"])
        # Preserve Kaoyan/competition mode detected from past_exam/syllabus files or KB metadata,
        # and also honor additional signals in explicit target_titles.
        if study_mode != "standard" and not guardrails.get("preserve_derivations"):
            extra_mode = detect_study_mode(
                study_mode=study_mode,
                kaoyan_track=str(kaoyan_track).strip() if kaoyan_track else None,
                context_text=" ".join(
                    [
                        query_hint,
                        resource.name,
                        *(analysis.get("past_exam_files") or []),
                        *(analysis.get("anchor_files") or []),
                        *target_titles,
                    ]
                ),
            )
            if extra_mode == "kaoyan_competition":
                guardrails["study_mode"] = "kaoyan_competition"
                guardrails["preserve_derivations"] = True
                guardrails["derivation_guardrail_message"] = (
                    "考研压轴/竞赛模式已启用推导红线（preserve_derivations=True）："
                    "禁止动作链删减定理推导过程与低频综合变式。"
                )

        if not target_titles:
            return ToolResult(
                content=(
                    f"未能自动确定 `{resource.name}` 的高频靶点（资料组内无已解析真题）。"
                    "请传入 `targets=[\"考点1\", \"考点2\"]` 显式指定要切教材的章节/知识点。"
                ),
                success=False,
                metadata={
                    "action": "build_action_chains",
                    "kb_name": resource.name,
                    "guardrails": guardrails,
                    "action_chains": [],
                },
            )

        chains: list[dict[str, Any]] = []
        for title in target_titles:
            matched_weight = _match_weight_entry(title, weight_table)
            passages = await _retrieve_reference_passages(
                kb_base_dir=kb_base_dir,
                kb_name=resource.name,
                kb_dir=kb_dir,
                roles_map=roles_map,
                query=title,
                top_k=4,
            )
            chains.append(
                _distill_action_chain(
                    target_title=title,
                    weight_entry=matched_weight,
                    passages=passages,
                    preserve_derivations=bool(guardrails["preserve_derivations"]),
                )
            )

        return ToolResult(
            content=_format_action_chains_markdown(resource.name, chains, guardrails),
            metadata={
                "action": "build_action_chains",
                "kb_name": resource.name,
                "reference_pool_only": True,
                "preserve_derivations": bool(guardrails["preserve_derivations"]),
                "guardrails": guardrails,
                "action_chains": chains,
            },
        )


__all__ = ["ExamWeightAnalyzerTool"]
