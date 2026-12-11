"""Full-PDF TOC spine extraction & one-stop closed-loop course bootstrap."""

from __future__ import annotations

import hashlib
import logging
from pathlib import Path
import re
import time
from typing import Any
import uuid

from deeptutor.services.storage.sqlite_conn import open_sqlite

from .capture_and_remediation import (
    _TOC_BOILERPLATE_RE,
    _TOC_DOTTED_LINE_RE,
)
from .llm_helpers import (
    _call_llm_json,
    _shuffle_four_options,
)

logger = logging.getLogger(__name__)

def _extract_pdf_toc_spine(
    pdf_bytes: bytes,
    *,
    max_modules: int = 12,
    max_kps: int = 36,
) -> dict[str, Any] | None:
    """Round 72 Batch 4 (D5 · PageIndex-inspired): Zero-token full-PDF TOC / chapter spine extractor.

    Pass 1 reads native PDF bookmarks/outlines
    across the entire 300+ page book; Pass 2 scans pages `1..16` for dotted TOC lines as fallback.
    Returns structured chapters + section KPs with exact `[page_start, page_end]` bounds.
    """
    from deeptutor.services.pdf_backend import open_pdf_bytes

    raw_toc: list[tuple[int, str, int]] = []
    total_pages = 0
    toc_source = ""
    front_text_lines: list[str] = []

    try:
        with open_pdf_bytes(pdf_bytes) as doc:
            total_pages = len(doc)
            for item in doc.toc():
                level = max(1, item.level)
                title = " ".join(item.title.split())
                page_number = max(1, min(total_pages or 1, item.page))
                if title:
                    raw_toc.append((level, title, page_number))
            if raw_toc:
                toc_source = "pdf_bookmarks"
            else:
                for idx in range(min(total_pages, 16)):
                    txt = doc[idx].extract_text()
                    front_text_lines.extend(txt.splitlines())
    except Exception as exc:  # noqa: BLE001
        logger.debug("course_bootstrap:L72 fallback skipped: %s", exc)

    if not raw_toc and front_text_lines:
        for ln in front_text_lines:
            m = _TOC_DOTTED_LINE_RE.match(ln.strip())
            if not m:
                continue
            title = " ".join(m.group("title").split()).strip()
            page_n = int(m.group("page"))
            if total_pages > 0 and page_n > total_pages:
                continue
            is_sub = bool(re.match(r"^\d+\.\d+", title))
            raw_toc.append((2 if is_sub else 1, title, max(1, page_n)))
        if raw_toc:
            toc_source = "toc_text_scan"

    if not raw_toc:
        return None

    # Filter out boilerplate front/back matter if substantive chapters remain
    filtered = [row for row in raw_toc if not _TOC_BOILERPLATE_RE.match(row[1])]
    if len(filtered) >= 2:
        raw_toc = filtered

    min_level = min(row[0] for row in raw_toc)
    chapters_raw: list[dict[str, Any]] = []
    for lvl, title, page_n in raw_toc:
        if lvl <= min_level or not chapters_raw:
            chapters_raw.append(
                {
                    "name": title[:80],
                    "page_start": page_n,
                    "page_end": total_pages or page_n,
                    "sections": [],
                }
            )
        elif lvl == min_level + 1:
            chapters_raw[-1]["sections"].append(
                {
                    "name": title[:80],
                    "page_start": page_n,
                    "page_end": total_pages or page_n,
                }
            )

    if len(chapters_raw) < 2:
        return None

    # Fill exact page_end boundaries across the full book
    for i, chap in enumerate(chapters_raw):
        next_start = chapters_raw[i + 1]["page_start"] if i + 1 < len(chapters_raw) else (total_pages + 1)
        chap["page_end"] = max(chap["page_start"], min(total_pages or chap["page_start"], next_start - 1))
        secs = chap["sections"]
        for j, sec in enumerate(secs):
            sec_next = secs[j + 1]["page_start"] if j + 1 < len(secs) else (chap["page_end"] + 1)
            sec["page_end"] = max(sec["page_start"], min(chap["page_end"], sec_next - 1))

    # Bound cleanly to `max_modules` (up to 12 chapters) and `max_kps` (up to 36 KPs) evenly
    selected_chaps = chapters_raw[:max_modules]
    per_chap_kp_cap = max(2, max_kps // max(1, len(selected_chaps)))
    modules_out: list[dict[str, Any]] = []
    kp_total = 0

    for chap in selected_chaps:
        remaining = max(0, max_kps - kp_total)
        if remaining == 0:
            break
        kps_list: list[dict[str, Any]] = []
        secs = chap["sections"]
        if secs:
            take = min(per_chap_kp_cap, remaining)
            for sec in secs[:take]:
                kps_list.append(
                    {
                        "name": sec["name"],
                        "page_start": sec["page_start"],
                        "page_end": sec["page_end"],
                    }
                )
        else:
            kps_list.append(
                {
                    "name": chap["name"],
                    "page_start": chap["page_start"],
                    "page_end": chap["page_end"],
                }
            )
        kp_total += len(kps_list)
        modules_out.append(
            {
                "name": chap["name"],
                "page_start": chap["page_start"],
                "page_end": chap["page_end"],
                "kps": kps_list,
            }
        )

    return {
        "total_pages": total_pages or max(m["page_end"] for m in modules_out),
        "toc_source": toc_source,
        "modules": modules_out,
    }


async def bootstrap_course_closed_loop(
    store: Any,
    *,
    course_title: str,
    raw_text: str = "",
    file_base64: str = "",
    filename: str = "",
    mime_type: str = "",
    language: str = "zh",
) -> dict[str, Any]:
    """30-Second One-Stop Course Cold-Start Bootstrapper.

    Turns ONE syllabus / handout / exam upload or course title into:
    1. A DAG-wired Mastery Path (`LearningProgress` + `MasteryTopic` with real `TopicSource` excerpt)
    2. 3 seeded diagnostic/practice questions in `notebook_entries` + `practice_review_state`
    3. Direct launch links for Topological Placement & Daily Targeted Practice!
    """
    import base64 as _b64

    from deeptutor.learning.models import (
        KnowledgePoint,
        KnowledgeType,
        LearningModule,
        LearningProgress,
        TopicMetadata,
        TopicSource,
    )
    from deeptutor.learning.storage import LearningStore
    from deeptutor.services.practice.question_harvester import (
        _extract_pdf_text,
        commit_harvested_questions,
        harvest_questions_preview,
    )

    zh = language.lower().startswith("zh")
    clean_title = (course_title or "").strip()[:120]
    if not clean_title:
        raise ValueError("Course title must not be empty")

    excerpt_text = (raw_text or "").strip()
    raw_bytes: bytes = b""
    is_pdf_upload = False
    toc_spine: dict[str, Any] | None = None
    if file_base64:
        b64_clean = file_base64.split(",", 1)[-1].strip()
        raw_bytes = _b64.b64decode(b64_clean, validate=False)
        lower_name = (filename or "").lower()
        if (mime_type or "").lower() == "application/pdf" or lower_name.endswith(".pdf"):
            is_pdf_upload = True
            toc_spine = _extract_pdf_toc_spine(raw_bytes, max_modules=12, max_kps=36)
            pdf_txt = _extract_pdf_text(raw_bytes, max_pages=12)
            excerpt_text = f"{excerpt_text}\n\n{pdf_txt}".strip() if excerpt_text else pdf_txt
        elif not (mime_type or "").lower().startswith("image/"):
            txt = raw_bytes.decode("utf-8", errors="replace").strip()
            excerpt_text = f"{excerpt_text}\n\n{txt}".strip() if excerpt_text else txt

    # Physically ingest uploaded PDF or substantial course notes into ReadingStore so
    # Immersive Reading, Mastery TopicSource, and Practice's Inline Source Drawer share ONE material_id!
    ingested_material_id = ""
    ingested_material_kind = ""
    rstore_ref: Any = None
    try:
        import tempfile

        from deeptutor.reading.store import ReadingStore

        rstore = ReadingStore()
        rstore_ref = rstore
        if is_pdf_upload and raw_bytes:
            with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tf:
                tf.write(raw_bytes)
                tmp_path = Path(tf.name)
            try:
                manifest = rstore.ingest(tmp_path, filename=filename.strip() or f"{clean_title}.pdf")
                ingested_material_id = str(getattr(manifest, "material_id", "") or "")
                ingested_material_kind = str(getattr(manifest, "material_kind", "") or "")
            finally:
                tmp_path.unlink(missing_ok=True)
        elif len(excerpt_text) >= 40:
            # Chunk pasted syllabus/notes into readable sections (up to 1200 chars per unit)
            chunks: list[str] = []
            buf: list[str] = []
            buf_len = 0
            for ln in excerpt_text.splitlines():
                buf.append(ln)
                buf_len += len(ln) + 1
                if buf_len >= 1000:
                    chunks.append("\n".join(buf).strip())
                    buf = []
                    buf_len = 0
            if buf:
                tail = "\n".join(buf).strip()
                if tail:
                    chunks.append(tail)
            if chunks:
                mat_slug = hashlib.sha256(
                    f"{clean_title}:{excerpt_text[:2000]}".encode("utf-8")
                ).hexdigest()[:16]
                manifest = rstore.ingest_units(
                    mat_slug,
                    filename=filename.strip() or f"{clean_title}.md",
                    units=chunks,
                    unit="section",
                    title=clean_title,
                    mime="text/markdown",
                    content_format="web_markdown",
                )
                ingested_material_id = str(getattr(manifest, "material_id", "") or mat_slug)
                ingested_material_kind = str(getattr(manifest, "material_kind", "") or "")
    except Exception as exc:  # noqa: BLE001
        logger.debug("Bootstrap ReadingStore ingestion skipped: %s", exc)

    # R73 P1-1: Detect scanned (image-only) PDF uploads with neither bookmark TOC nor extractable text.
    # Run Tier-1 Vision TOC extraction on the first 5 pages; if unavailable, explicitly refuse instead of
    # hallucinating a fake syllabus/exam from the filename alone.
    if is_pdf_upload and raw_bytes and not (toc_spine and toc_spine.get("modules")) and len(excerpt_text) < 80:
        vision_toc_chunks: list[str] = []
        try:
            from deeptutor.services.llm.vision_bridge import transcribe_image_with_vision_bridge
            from deeptutor.services.pdf_backend import open_pdf_bytes

            with open_pdf_bytes(raw_bytes) as doc:
                scan_limit = min(5, len(doc))
                for idx in range(scan_limit):
                    png_b64 = _b64.b64encode(doc[idx].render_png(dpi=130)).decode("ascii")
                    prompt_v = (
                        f"这是扫描版教材/讲义的第 {idx + 1} 页。请只提取可见的目录标题、章节名或核心考点列表（保留原术语，不编造未出现内容）；若为封面或空白请返回空字符串。"
                        if zh
                        else f"Page {idx + 1} of a scanned textbook/handout. Extract only visible table-of-contents headings or core topic titles verbatim; return empty string if cover/blank."
                    )
                    res_v = await transcribe_image_with_vision_bridge(
                        f"data:image/png;base64,{png_b64}",
                        purpose="slide_check",
                        context_hint=prompt_v,
                        language=language,
                    )
                    if res_v.get("ok") and str(res_v.get("text") or "").strip():
                        vision_toc_chunks.append(f"[p.{idx + 1}]\n{str(res_v['text']).strip()}")
        except Exception as exc:  # noqa: BLE001
            logger.debug("Scanned PDF vision TOC check skipped: %s", exc)

        if vision_toc_chunks:
            excerpt_text = "\n\n".join(vision_toc_chunks)
        else:
            return {
                "ok": False,
                "status": "needs_vision_ocr",
                "vision_required": True,
                "course_title": clean_title,
                "material_id": ingested_material_id,
                "path_id": "",
                "seeded_questions": 0,
                "message": (
                    "检测到这份 PDF 是纯图片扫描版（无文字层且无内置书签目录），当前尚未启用视觉识别模型，为避免按文件名编造虚假考纲，已停止自动建课。请前往「设置 → 模型与视觉」启用视觉模型，或先打开精读页手动框选目录页。"
                    if zh
                    else "This PDF is a scanned image-only file with no text layer or bookmarks, and no vision model is configured. Refusing to fabricate a syllabus from the filename. Configure a vision model in Settings → Models & Vision or open the file in Reading."
                ),
            }

    llm_plan: dict[str, Any] | None = None
    if toc_spine and toc_spine.get("modules"):
        # Round 72 Batch 4 (D5): Zero-token full-book PDF TOC spine takes precedence over 12-page LLM truncation!
        raw_mods = toc_spine["modules"]
    else:
        sys_p = (
            "你是课程知识拓扑架构师。请根据课程名称与提供的讲义/考纲/真题材料，快速构建 2 个核心模块（每个模块 3 个由浅入深、带前置依赖的知识节点），并附 3 道高区分度入门诊断单选题。\n"
            "严格只输出 JSON："
            '{"modules":[{"name":"模块名","kps":["基础概念节点","核心方法节点","综合应用锚点节点"]},'
            '{"name":"模块2","kps":["基础节点","进阶节点","综合锚点"]}],'
            '"starter_questions":[{"question":"题干（公式用$...$）","options":{"A":"...","B":"...","C":"...","D":"..."},"correct_answer":"A","explanation":"解析","tag":"对应节点名"}]}'
            if zh
            else "Design a 2-module Mastery DAG (3 progressive objectives per module) and 3 starter 4-choice diagnostic questions.\n"
            'Return ONLY JSON: {"modules":[{"name":"Module 1","kps":["Base","Core","Capstone"]}],'
            '"starter_questions":[{"question":"stem","options":{"A":"...","B":"...","C":"...","D":"..."},"correct_answer":"A","explanation":"rationale","tag":"kp"}]}'
        )
        usr_p = f"课程名称：{clean_title}\n参考讲义/考纲/题目材料：\n{excerpt_text[:4500] or '(未附讲义，按该学科标准核心考纲生成)'}"
        llm_plan = await _call_llm_json(sys_p, usr_p, timeout_sec=18.0)
        raw_mods = (llm_plan or {}).get("modules")
    if not isinstance(raw_mods, list) or len(raw_mods) == 0:
        # Deterministic high-leverage DAG structure extracted from headings/keywords or course title
        heading_lines = [
            re.sub(r"^[#*\d.、\s第章节]+", "", ln).strip()[:36]
            for ln in excerpt_text.splitlines()
            if 4 <= len(ln.strip()) <= 42 and not ln.strip().startswith(("A.", "B.", "C.", "D."))
        ]
        uniq_headings: list[str] = []
        for h in heading_lines:
            if h and h not in uniq_headings:
                uniq_headings.append(h)
        if len(uniq_headings) >= 6:
            raw_mods = [
                {"name": f"{clean_title} · 核心基础篇", "kps": uniq_headings[:3]},
                {"name": f"{clean_title} · 综合进阶篇", "kps": uniq_headings[3:6]},
            ]
        elif zh:
            raw_mods = [
                {
                    "name": f"{clean_title} · 核心定义与判据",
                    "kps": [
                        f"{clean_title}基本定义与前置条件",
                        f"{clean_title}核心定理等价变形",
                        f"{clean_title}边界反例与充要判据综合",
                    ],
                },
                {
                    "name": f"{clean_title} · 高频题型与迁移应用",
                    "kps": [
                        f"{clean_title}标准计算流程与符号规范",
                        f"{clean_title}多步推导防坑与特值核验",
                        f"{clean_title}跨章节综合压轴建模",
                    ],
                },
            ]
        else:
            raw_mods = [
                {
                    "name": f"{clean_title} · Core Definitions & Premises",
                    "kps": [
                        f"{clean_title} Foundational Definitions",
                        f"{clean_title} Equivalent Transformations",
                        f"{clean_title} Boundary Conditions & Counterexamples",
                    ],
                },
                {
                    "name": f"{clean_title} · Problem Solving & Transfer",
                    "kps": [
                        f"{clean_title} Standard Procedures",
                        f"{clean_title} Multi-Step Derivation Verification",
                        f"{clean_title} Integrated Capstone Synthesis",
                    ],
                },
            ]

    path_id = f"course_{uuid.uuid4().hex[:10]}"
    built_modules: list[LearningModule] = []
    chapter_sources: list[TopicSource] = []
    chapter_spine_summary: list[dict[str, Any]] = []
    total_kps = 0
    prev_capstone_id = ""
    has_toc_spine = bool(toc_spine and toc_spine.get("modules"))
    mod_limit = 12 if has_toc_spine else 3
    kp_limit_per_mod = 8 if has_toc_spine else 4

    for m_idx, mod_dict in enumerate(raw_mods[:mod_limit], 1):
        mod_id = f"mod_{m_idx}"
        mod_name = str(mod_dict.get("name") or f"Module {m_idx}").strip()[:80]
        p_start = int(mod_dict.get("page_start") or 0)
        p_end = int(mod_dict.get("page_end") or 0)
        raw_kp_entries = mod_dict.get("kps") or []
        kp_objs: list[dict[str, Any]] = []
        for entry_x in raw_kp_entries[:kp_limit_per_mod]:
            if isinstance(entry_x, dict):
                nm = str(entry_x.get("name") or "").strip()[:80]
                if nm:
                    kp_objs.append(
                        {
                            "name": nm,
                            "page_start": int(entry_x.get("page_start") or p_start or 0),
                            "page_end": int(entry_x.get("page_end") or p_end or 0),
                        }
                    )
            else:
                nm = str(entry_x).strip()[:80]
                if nm:
                    kp_objs.append({"name": nm, "page_start": p_start, "page_end": p_end})
        if not kp_objs:
            kp_objs = [
                {"name": f"{mod_name} KP 1", "page_start": p_start, "page_end": p_end},
                {"name": f"{mod_name} KP 2", "page_start": p_start, "page_end": p_end},
            ]

        chapter_src_id = ""
        if has_toc_spine and p_start > 0:
            chapter_src_id = f"src_ch_{m_idx}"
            page_span = f"p.{p_start}-{p_end}" if p_end >= p_start else f"p.{p_start}"
            chapter_sources.append(
                TopicSource(
                    id=chapter_src_id,
                    kind="book" if ingested_material_id else "file",
                    source_id=ingested_material_id or filename.strip() or path_id,
                    label=f"{mod_name} ({page_span})",
                    excerpt=f"[{page_span}] {mod_name}: " + ", ".join(k["name"] for k in kp_objs),
                )
            )
            chapter_spine_summary.append(
                {
                    "module_id": mod_id,
                    "name": mod_name,
                    "page_start": p_start,
                    "page_end": p_end,
                    "kp_count": len(kp_objs),
                    "reading_href": (
                        f"/learning/reading/{ingested_material_id}?unit={p_start}"
                        if ingested_material_id
                        else ""
                    ),
                }
            )

        mod_kps: list[KnowledgePoint] = []
        prev_kp_id = prev_capstone_id
        for k_idx, k_item in enumerate(kp_objs, 1):
            kid = f"{path_id}.objective.{m_idx}.{k_idx}"
            k_type = (
                KnowledgeType.MEMORY
                if k_idx == 1
                else (KnowledgeType.CONCEPT if k_idx == 2 else KnowledgeType.PROCEDURE)
            )
            prereqs = [prev_kp_id] if prev_kp_id else []
            kp_display = k_item["name"]
            if has_toc_spine and k_item["page_start"] > 0 and f"p.{k_item['page_start']}" not in kp_display:
                kp_display = f"{kp_display} (p.{k_item['page_start']})"[:80]
            mod_kps.append(
                KnowledgePoint(
                    id=kid,
                    name=kp_display,
                    type=k_type,
                    module_id=mod_id,
                    prerequisite_ids=prereqs,
                    topic_source_ids=[chapter_src_id] if chapter_src_id else [],
                )
            )
            prev_kp_id = kid
            total_kps += 1
        prev_capstone_id = prev_kp_id
        built_modules.append(
            LearningModule(
                id=mod_id,
                name=mod_name,
                order=m_idx,
                objective=(
                    f"教材第 {p_start}–{p_end} 页核心知识掌握与迁移"
                    if (zh and p_start > 0 and p_end >= p_start)
                    else (
                        f"Pages {p_start}-{p_end} core mastery"
                        if (p_start > 0 and p_end >= p_start)
                        else ""
                    )
                ),
                knowledge_points=mod_kps,
            )
        )

    lstore = LearningStore()
    lstore.save(
        LearningProgress(
            book_id=path_id,
            name=clean_title,
            modules=built_modules,
        )
    )
    base_sources = (
        [
            TopicSource(
                id="src_bootstrap_1",
                kind="book" if ingested_material_id else "file",
                source_id=ingested_material_id or filename.strip() or path_id,
                label=filename.strip() or f"{clean_title}讲义考纲",
                excerpt=excerpt_text[:2400],
            )
        ]
        if (excerpt_text or ingested_material_id)
        else []
    )
    sources = base_sources + chapter_sources
    from deeptutor.services.cognition.objectives import register_path_objectives

    register_path_objectives(path_id, built_modules, db_path=store.db_path)
    lstore.put_topic(
        TopicMetadata(
            path_id=path_id,
            title=clean_title,
            goal=f"打通《{clean_title}》核心拓扑链路与高频易错题同构迁移" if zh else f"Master {clean_title} via topological diagnostics and transfer",
        ),
        sources,
    )

    # Seed starter practice questions: first try harvesting real questions from uploaded material!
    from deeptutor.reading.paper_guard import enforce_paper_fsrs_guard

    fsrs_guard = enforce_paper_fsrs_guard(
        ingested_material_id,
        material_kind=ingested_material_kind or None,
        reading_store=rstore_ref,
        source="course_bootstrap",
    )
    seeded_count = 0
    db_path = Path(store.db_path)
    if fsrs_guard.allowed and (excerpt_text or file_base64):
        try:
            hv_prev = await harvest_questions_preview(
                db_path,
                target="mistakes",
                raw_text=excerpt_text,
                file_base64=file_base64,
                filename=filename or clean_title,
                mime_type=mime_type,
                language=language,
            )
            if hv_prev.get("token") and hv_prev.get("items"):
                hv_commit = await commit_harvested_questions(store, token=hv_prev["token"])
                seeded_count = int(hv_commit.get("imported_count") or 0)
                if ingested_material_id and hv_commit.get("entry_ids"):
                    with open_sqlite(db_path, timeout=10) as conn:
                        for eid in hv_commit["entry_ids"]:
                            conn.execute(
                                "UPDATE notebook_entries SET material_id = ?, material_title = ? WHERE id = ?",
                                (ingested_material_id, clean_title, int(eid)),
                            )
                        conn.commit()
        except Exception:  # noqa: BLE001
            seeded_count = 0

    if fsrs_guard.allowed and seeded_count == 0:
        from deeptutor.services.practice.storage import initialize_practice

        starter_raw = (llm_plan or {}).get("starter_questions")
        starter_payloads: list[dict[str, Any]] = []
        all_kps = [kp for m in built_modules for kp in m.knowledge_points]

        if isinstance(starter_raw, list) and starter_raw:
            for idx, sq in enumerate(starter_raw[:3], 1):
                if not isinstance(sq, dict) or not sq.get("question"):
                    continue
                opts = sq.get("options") if isinstance(sq.get("options"), dict) else {}
                starter_payloads.append(
                    {
                        "origin_type": "external_import",
                        "origin_ref": path_id,
                        "question_id": f"boot:{path_id}:{idx}",
                        "question": str(sq["question"]).strip(),
                        "question_type": "choice" if opts else "short_answer",
                        "options": opts,
                        "correct_answer": str(sq.get("correct_answer") or "A").strip(),
                        "explanation": str(sq.get("explanation") or ""),
                        "difficulty": "medium",
                        "is_correct": False,
                        "source": "deep_question",
                        "material_id": ingested_material_id,
                        "material_title": clean_title,
                        "section_id": "1" if ingested_material_id else "",
                        "section_title": "p.1" if ingested_material_id else "",
                        "knowledge_point_id": str(sq.get("tag") or clean_title)[:60],
                        "attempt_count": 0,
                    }
                )
        if not starter_payloads:
            for idx, kp in enumerate(all_kps[:3], 1):
                opts_map, right_letter = _shuffle_four_options(
                    [
                        f"先严格核验「{kp.name}」的定义域与前置适用条件，再执行等价变形",
                        f"忽略边界与退化情形，直接死记套用「{kp.name}」的表面结论公式",
                        f"把「{kp.name}」的充分条件直接当作充要条件反向推导",
                        "跳过中间符号核验，直接凭直觉心算最终结果",
                    ]
                    if zh
                    else [
                        f"Verify domain and prerequisite constraints of '{kp.name}' before transforming",
                        f"Apply '{kp.name}' blindly across degenerate boundaries",
                        f"Assume the converse of '{kp.name}' holds unconditionally",
                        "Skip intermediate invariant checks and guess from surface form",
                    ],
                    0,
                    f"{path_id}:{idx}",
                )
                starter_payloads.append(
                    {
                        "origin_type": "external_import",
                        "origin_ref": path_id,
                        "question_id": f"boot:{path_id}:{idx}",
                        "question": (
                            f"【开课靶向摸底 · {clean_title}】在运用「{kp.name}」解决综合问题时，下列哪项做法最符合严谨判据？"
                            if zh
                            else f"[{clean_title} Diagnostic] Which approach is rigorous when applying '{kp.name}'?"
                        ),
                        "question_type": "choice",
                        "options": opts_map,
                        "correct_answer": right_letter,
                        "explanation": f"围绕「{kp.name}」建立前提核验习惯，完成后可立即测试同构变式。",
                        "difficulty": "medium",
                        "is_correct": False,
                        "source": "deep_question",
                        "material_id": ingested_material_id,
                        "material_title": clean_title,
                        "section_id": "1" if ingested_material_id else "",
                        "section_title": "p.1" if ingested_material_id else "",
                        "knowledge_point_id": kp.name[:60],
                        "attempt_count": 0,
                    }
                )

        await store.upsert_notebook_entries(None, starter_payloads)
        now = time.time()
        entry_ids: list[int] = []
        for sp in starter_payloads:
            saved = await store.find_notebook_entry_by_origin("external_import", path_id, sp["question_id"])
            if saved and saved.get("id"):
                entry_ids.append(int(saved["id"]))
        if entry_ids:
            with open_sqlite(db_path, timeout=10) as conn:
                initialize_practice(conn)
                for eid in entry_ids:
                    conn.execute(
                        "UPDATE notebook_entries SET resolved = 0, updated_at = ? WHERE id = ?",
                        (now, eid),
                    )
                    conn.execute(
                        """
                        INSERT INTO practice_review_state(
                            entry_id, is_mistake, first_wrong_at, due_at, interval_days,
                            ease, streak, lapses, review_count, last_review_at, version
                        ) VALUES (?, 1, ?, ?, 1.0, 2.5, 0, 0, 0, ?, 1)
                        ON CONFLICT(entry_id) DO NOTHING
                        """,
                        (eid, now, now, now),
                    )
                conn.commit()
            seeded_count = len(entry_ids)

    return {
        "path_id": path_id,
        "course_title": clean_title,
        "material_id": ingested_material_id,
        "reading_href": f"/learning/reading/{ingested_material_id}" if ingested_material_id else "",
        "modules_count": len(built_modules),
        "objectives_count": total_kps,
        "seeded_questions_count": seeded_count,
        "mastery_href": f"/learning/mastery/{path_id}",
        "practice_href": "/learning/practice",
        **(
            {
                "fsrs_suppressed": True,
                "fsrs_suppressed_reason": fsrs_guard.suppressed_reason,
            }
            if not fsrs_guard.allowed
            else {}
        ),
        **(
            {
                "total_pages": int(toc_spine["total_pages"]),
                "toc_source": str(toc_spine["toc_source"]),
                "chapter_spine": chapter_spine_summary,
            }
            if toc_spine
            else {}
        ),
    }


# ── 8. Round 62: Full-Type Symbolic/Rubric/Handwritten Grader, 1-Click Turn Capture & Exam Cheat-Sheet ─


