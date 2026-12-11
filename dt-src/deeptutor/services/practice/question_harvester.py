"""Multimodal Smart Question Harvester (Round 60 — P0 Fuel Pipeline).

Breaks the XLSX/CSV-only import bottleneck by letting learners feed questions from:
1. Screenshots / Smartphone Photos of wrong problems (`image_base64`, `image/*`)
2. PDF / Markdown / Plain-Text Past Exam Papers & Problem Sheets (`file_base64`, `.pdf/.md/.txt`)
3. Raw Pasted Problem Text (`raw_text`)

Extracts structured stems (preserving inline LaTeX `$...$`), options A–D, verified
answers, and explanations into a reviewable preview batch before 1-click commit
into `notebook_entries` + `practice_review_state` + Mastery Blindspot sync.
"""

from __future__ import annotations

import asyncio
import base64
from contextlib import closing
import hashlib
import json
import logging
from pathlib import Path
import re
import sqlite3
import time
from typing import Any, Literal
import uuid

from deeptutor.services.cognition.objectives import record_practice_observation
from deeptutor.services.storage.sqlite_conn import open_sqlite

logger = logging.getLogger(__name__)

MAX_SMART_FILE_BYTES = 15 * 1024 * 1024
MAX_HARVEST_ITEMS = 30
PREVIEW_TTL_SECONDS = 24 * 60 * 60


def ensure_harvester_tables(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS practice_smart_import_batches (
            token TEXT PRIMARY KEY,
            target TEXT NOT NULL DEFAULT 'mistakes',
            source_label TEXT NOT NULL DEFAULT '',
            items_json TEXT NOT NULL,
            committed INTEGER NOT NULL DEFAULT 0,
            created_at REAL NOT NULL
        );
        """
    )

    conn.execute(
        "DELETE FROM practice_smart_import_batches WHERE created_at <= ?",
        (time.time() - PREVIEW_TTL_SECONDS,),
    )


def _extract_json_payload(raw: str) -> dict[str, Any] | list[Any] | None:
    text = (raw or "").strip()
    if not text:
        return None
    fenced = re.search(r"```(?:json)?\s*([\[{].*?[\]}])\s*```", text, flags=re.DOTALL)
    if fenced:
        text = fenced.group(1)
    else:
        first_brace = min((idx for idx in (text.find("{"), text.find("[")) if idx != -1), default=-1)
        last_obj = max(text.rfind("}"), text.rfind("]"))
        if first_brace != -1 and last_obj > first_brace:
            text = text[first_brace : last_obj + 1]
    from deeptutor.utils.latex.json_escape import sanitize_latex_json_escapes

    try:
        return json.loads(sanitize_latex_json_escapes(text))
    except ValueError:
        return None


def _extract_pdf_text_range(
    pdf_bytes: bytes,
    *,
    page_start: int = 1,
    page_end: int | None = None,
    window_size: int = 20,
) -> tuple[str, dict[str, Any]]:
    """Extract PDF text across `[page_start, page_end]` with `[p.N]` markers and exact page-window telemetry.

    Round 72 Batch 4 (D5): Eliminates silent 18-page truncation by returning `total_pages`,
    `scanned_page_start`, `scanned_page_end`, `has_more_pages`, and `next_page_start`.
    """
    safe_window = max(1, min(30, int(window_size or 20)))
    req_start = max(1, int(page_start or 1))
    chunks: list[str] = []

    def _meta(total: int, start_p: int, end_p: int) -> dict[str, Any]:
        has_more = end_p < total
        return {
            "total_pages": total,
            "scanned_page_start": start_p,
            "scanned_page_end": end_p,
            "has_more_pages": has_more,
            "next_page_start": (end_p + 1) if has_more else None,
        }

    try:
        from deeptutor.services.pdf_backend import open_pdf_bytes

        with open_pdf_bytes(pdf_bytes) as doc:
            total = len(doc)
            if total > 0:
                start_p = min(req_start, total)
                raw_end = int(page_end) if page_end is not None else (start_p + safe_window - 1)
                end_p = min(total, max(start_p, min(raw_end, start_p + 30 - 1)))
                for idx in range(start_p - 1, end_p):
                    txt = (doc[idx].extract_text() or "").strip()
                    if txt:
                        chunks.append(f"[p.{idx + 1}]\n{txt}")
                if chunks:
                    return "\n\n".join(chunks), _meta(total, start_p, end_p)
                return "", _meta(total, start_p, end_p)
    except Exception as exc:  # noqa: BLE001
        logger.debug("PDF range extraction failed: %s", exc)
    return "", _meta(0, 0, 0)


def _extract_pdf_text(pdf_bytes: bytes, max_pages: int = 20) -> str:
    """Backward-compatible wrapper returning extracted text for pages `1..max_pages`."""
    text, _ = _extract_pdf_text_range(
        pdf_bytes,
        page_start=1,
        page_end=max(1, int(max_pages or 20)),
        window_size=max(1, int(max_pages or 20)),
    )
    return text


def _parse_deterministic_questions_from_text(
    raw_text: str,
    *,
    default_tag: str = "智能识题导入",
) -> list[dict[str, Any]]:
    """Rule-based exam/worksheet splitter so structured papers parse instantaneously even offline."""
    cleaned = (raw_text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not cleaned:
        return []

    # A numbered English stem can start with "A". Accept only complete key
    # lines, optionally preceded by an answer-key heading.
    answer_pair = re.compile(r"(\d{1,2})\s*[.、:：)）\]]\s*([A-D])\b", re.I)
    key_heading = re.compile(r"^\s*(?:参考答案|标准答案|答案汇总|答案|answer\s+key|answers)\s*[:：]?\s*", re.I)
    global_answers: dict[int, str] = {}
    stem_lines: list[str] = []
    for line in cleaned.splitlines():
        candidate = key_heading.sub("", line)
        if answer_pair.search(candidate) and not answer_pair.sub("", candidate).strip(" \t,，;；、"):
            global_answers.update((int(n), ans.upper()) for n, ans in answer_pair.findall(candidate))
        elif not (line.strip() and key_heading.fullmatch(line)):
            stem_lines.append(line)
    cleaned = "\n".join(stem_lines)

    # Split numbered blocks: `1.`, `1、`, `(1)`, `第1题`, `Q1:`
    split_pattern = re.compile(
        r"(?m)^(?=\s*(?:第\s*\d+\s*题|Q\d+\s*[:.)]|\d{1,2}\s*[.、)）]))"
    )
    blocks = [b.strip() for b in split_pattern.split(cleaned) if b.strip()]
    if not blocks:
        blocks = [cleaned]

    # A colon or brackets mark free-form answers. Without punctuation, require a
    # complete answer line so prose such as "Answer the following question" survives.
    answer_line = re.compile(
        r"(?:【(?:标准|参考|正确)?答案】[ \t]*[:：]?|(?:标准|参考|正确)?答案[ \t]*[:：]"
        r"|^[ \t]*Answer[ \t]*[:：])[ \t]*([^\n]+)"
        r"|^[ \t]*(?:(?:标准|参考|正确)?答案|Answer)[ \t]+([A-D]|[+-]?\d+(?:\.\d+)?)[ \t]*$",
        re.IGNORECASE | re.MULTILINE,
    )
    items: list[dict[str, Any]] = []
    current_page = 0

    for idx, block in enumerate(blocks[:MAX_HARVEST_ITEMS], 1):
        page_match = re.search(r"\[p\.(\d+)\]", block)
        if page_match:
            current_page = int(page_match.group(1))
        block_wo_page = re.sub(r"\[p\.\d+\]\s*", "", block).strip()
        if len(block_wo_page) < 5:
            continue

        num_match = re.match(
            r"^(?:第\s*(\d+)\s*题|Q(\d+)\s*[:.)]|(\d{1,2})\s*[.、)）])\s*",
            block_wo_page,
        )
        q_num = idx
        if num_match:
            q_num = int(next(g for g in num_match.groups() if g is not None))
            body = block_wo_page[num_match.end() :].strip()
        else:
            body = block_wo_page

        # Extract inline answer & explanation if present
        ans_match = answer_line.search(body)
        exp_match = re.search(
            r"(?:【?(?:详解|解析|解答|分析)】?|Explanation)\s*[:：]?\s*(.+)$",
            body,
            flags=re.IGNORECASE | re.DOTALL,
        )

        explanation = exp_match.group(1).strip() if exp_match else ""
        if exp_match:
            body = body[: exp_match.start()].strip()

        explicit_ans = (ans_match.group(1) or ans_match.group(2)).strip() if ans_match else ""
        if ans_match:
            body = answer_line.sub("", body, count=1).strip()

        # Extract options A/B/C/D
        opt_matches = list(
            re.finditer(
                r"(?:^|\n|\s{2,})([A-D])\s*[.、)）:：]\s*(.+?)(?=(?:\n|\s{2,})[A-D]\s*[.、)）:：]|\Z)",
                body,
                flags=re.DOTALL,
            )
        )
        options: dict[str, str] = {}
        stem = body
        if len(opt_matches) >= 2:
            stem = body[: opt_matches[0].start()].strip()
            for om in opt_matches:
                letter = om.group(1).upper()
                options[letter] = re.sub(r"\s+", " ", om.group(2)).strip()

        if not stem:
            continue

        if options:
            q_type = "single_choice"
            letter_hit = re.search(r"[A-D]", explicit_ans.upper())
            correct = (
                letter_hit.group(0)
                if letter_hit and letter_hit.group(0) in options
                else global_answers.get(q_num, "")
            )
        else:
            q_type = "fill_blank" if len(explicit_ans) <= 40 and explicit_ans else "short_answer"
            correct = explicit_ans

        items.append(
            {
                "item_id": f"hv_{idx}",
                "question": stem,
                "question_type": q_type,
                "options": options,
                "correct_answer": correct,
                "explanation": explanation,
                "has_printed_answer": bool(correct),
                "tags": [default_tag] + ([f"p.{current_page}"] if current_page > 0 else []),
                "page_locator": current_page,
                "verified_by_solver": False,
            }
        )

    return items


async def _extract_via_llm(
    *,
    text_content: str = "",
    image_data_url: str = "",
    language: str = "zh",
) -> list[dict[str, Any]]:
    zh = language.lower().startswith("zh")
    sys_prompt = (
        "你是高精度的理工科与备考识题引擎。请从输入的题目文本或图片中完整提取每一道题目（数学公式务必转为标准行内 `$...$` LaTeX）。"
        "若原图/原文未印参考答案，请严谨独立推导算出正确答案与解析，并将 `has_printed_answer` 填为 false（仅当原图/原文明确印有标准答案时填 true）。\n"
        "严格只输出 JSON 对象："
        '{"items":[{"question":"完整题干（公式用$...$）","question_type":"single_choice或fill_blank或short_answer",'
        '"options":{"A":"...","B":"...","C":"...","D":"..."},"correct_answer":"单选填A/B/C/D，填空简答填标准答案",'
        '"explanation":"清晰分步解析","tags":["知识点标签"],"has_printed_answer":false}]}'
        if zh
        else "Extract all study/exam questions accurately (format math in `$...$` LaTeX). Set `has_printed_answer` to true ONLY if an explicit answer key is printed in the source.\n"
        "Return ONLY JSON: "
        '{"items":[{"question":"stem","question_type":"single_choice|fill_blank|short_answer",'
        '"options":{"A":"..."},"correct_answer":"key or answer","explanation":"steps","tags":["topic"],"has_printed_answer":false}]}'
    )

    try:
        from deeptutor.services.llm import complete
        from deeptutor.services.llm.metrics import operation_usage_scope

        with operation_usage_scope(task_kind="practice_import", prompt_version="smart-import-v1"):
            if image_data_url:
                messages = [
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "text",
                                "text": (
                                    f"请识别这张错题/试卷图片中的全部题目与公式。附加说明：{text_content[:800]}"
                                    if zh
                                    else f"Extract all questions and math formulas from this image. Context: {text_content[:800]}"
                                ),
                            },
                            {"type": "image_url", "image_url": {"url": image_data_url}},
                        ],
                    }
                ]
                raw = await asyncio.wait_for(
                    complete(
                        "",
                        system_prompt=sys_prompt,
                        messages=messages,
                        temperature=0.15,
                        max_tokens=2200,
                    ),
                    timeout=22.0,
                )
            else:
                raw = await asyncio.wait_for(
                    complete(
                        f"待拆解题目内容：\n{text_content[:14000]}",
                        system_prompt=sys_prompt,
                        temperature=0.15,
                        max_tokens=2200,
                    ),
                    timeout=20.0,
                )

        parsed = _extract_json_payload(str(raw or ""))
        raw_items = (
            parsed.get("items")
            if isinstance(parsed, dict)
            else (parsed if isinstance(parsed, list) else None)
        )
        if not isinstance(raw_items, list):
            return []

        normalized: list[dict[str, Any]] = []
        for idx, row in enumerate(raw_items[:MAX_HARVEST_ITEMS], 1):
            if not isinstance(row, dict):
                continue
            q_stem = str(row.get("question") or "").strip()
            if not q_stem:
                continue
            opts_raw = row.get("options")
            opts: dict[str, str] = {}
            if isinstance(opts_raw, dict):
                opts = {
                    str(k).strip().upper(): str(v).strip()
                    for k, v in opts_raw.items()
                    if str(v).strip()
                }
            q_type = str(row.get("question_type") or ("single_choice" if opts else "fill_blank")).strip()
            if q_type not in {"single_choice", "fill_blank", "short_answer"}:
                q_type = "single_choice" if len(opts) >= 2 else "short_answer"
            c_ans = str(row.get("correct_answer") or "").strip()
            if q_type == "single_choice" and opts:
                hit = re.search(r"[A-D]", c_ans.upper())
                c_ans = hit.group(0) if (hit and hit.group(0) in opts) else ""
            elif not c_ans:
                c_ans = ""
            raw_tags = row.get("tags")
            tags = (
                [str(t).strip()[:40] for t in raw_tags if str(t).strip()][:5]
                if isinstance(raw_tags, list)
                else ["智能识题"]
            )
            has_printed = row.get("has_printed_answer") is True and bool(c_ans)
            normalized.append(
                {
                    "item_id": f"hv_{idx}",
                    "question": q_stem,
                    "question_type": q_type,
                    "options": opts,
                    "correct_answer": c_ans,
                    "explanation": str(row.get("explanation") or "").strip(),
                    "tags": tags or ["智能识题"],
                    "page_locator": 0,
                    # Extraction is a single authoring call, not an independent
                    # verification pass. Model self-reports cannot certify it.
                    "verified_by_solver": False,
                    "has_printed_answer": has_printed,
                }
            )
        return normalized
    except Exception as exc:  # noqa: BLE001
        logger.debug("Smart harvester LLM extraction fell back: %s", type(exc).__name__)
        return []


async def _verify_harvested_items(
    items: list[dict[str, Any]],
    *,
    language: str = "zh",
) -> list[dict[str, Any]]:
    """Run deterministic Python numerical check + 2nd-stage blind verification on unkeyed items."""
    from deeptutor.services.practice.closed_loop_engine import _verify_mcq_with_blind_solver
    from deeptutor.services.practice.math_verifier import verify_question_answer_deterministically

    concurrency = asyncio.Semaphore(4)
    zh = language.lower().startswith("zh")

    async def verify(item: dict[str, Any]) -> None:
        q_stem = str(item.get("question") or "")
        opts = item.get("options") if isinstance(item.get("options"), dict) else {}
        cur_ans = str(item.get("correct_answer") or "")
        if item.get("has_printed_answer") and cur_ans:
            item["verification_note"] = "原卷所附答案" if zh else "Answer printed in the source"
            return

        det_ans, det_ok, det_note = verify_question_answer_deterministically(
            q_stem, options=opts, proposed_answer=cur_ans
        )
        if det_ok:
            item.update(correct_answer=det_ans, verified_by_solver=True, verification_note=det_note)
            return

        if len(opts) == 4:
            keys = list(opts)
            async with concurrency:
                solved, ok = await _verify_mcq_with_blind_solver(
                    q_stem, [str(opts[k]) for k in keys],
                    keys.index(cur_ans) if cur_ans in keys else 0,
                    language=language, deterministic_checked=True,
                )
            if ok and 0 <= solved < len(keys):
                item.update(correct_answer=keys[solved], verified_by_solver=True,
                            verification_note="独立盲算已核对" if zh else "Independently verified")
                return
        item.update(verified_by_solver=False, verification_note=(
            "原卷未附标准答案，建议结合教材核对" if zh else "No printed key. Check against the source."
        ))

    await asyncio.gather(*(verify(item) for item in items))
    return items


async def harvest_questions_preview(
    db_path: Path,
    *,
    target: Literal["mistakes", "bank"] = "mistakes",
    raw_text: str = "",
    file_base64: str = "",
    filename: str = "",
    mime_type: str = "",
    language: str = "zh",
    page_start: int | None = None,
    page_end: int | None = None,
    material_id: str = "",
    locator: int = 0,
    bbox: list[int] | None = None,
    strict_vision: bool = False,
) -> dict[str, Any]:
    from deeptutor.services.llm.vision_bridge import (
        extract_pdf_bbox_text,
        primary_llm_supports_vision,
        transcribe_image_with_vision_bridge,
    )

    zh = language.lower().startswith("zh")
    source_label = filename.strip() or ("粘贴题目文本" if zh else "Pasted Questions")
    extracted_text = (raw_text or "").strip()
    image_data_url = ""
    pdf_page_meta: dict[str, Any] = {}
    vision_mode = "text"
    vision_required = False
    vision_message = ""

    # Tier 0 (R72-1.2): Zero-cost PDF vector text extraction from PDF snip bbox
    if material_id and locator > 0 and bbox and len(bbox) == 4:
        bbox_text, is_clean = extract_pdf_bbox_text(material_id, locator, bbox)
        if bbox_text and is_clean:
            extracted_text = (
                f"{bbox_text}\n\n{extracted_text}".strip() if extracted_text else bbox_text
            )
            vision_mode = "pdf_vector_text"

    if file_base64:
        # Strip optional `data:...;base64,` prefix
        b64_clean = file_base64.split(",", 1)[-1].strip()
        raw_bytes = base64.b64decode(b64_clean, validate=False)
        if len(raw_bytes) > MAX_SMART_FILE_BYTES:
            raise ValueError("File exceeds 15 MB limit")

        lower_name = filename.lower()
        data_mime = re.match(r"data:([^;,]+);base64,", file_base64, flags=re.I)
        lower_mime = (mime_type or (data_mime.group(1) if data_mime else "")).lower()
        if not lower_mime:
            if raw_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
                lower_mime = "image/png"
            elif raw_bytes.startswith(b"\xff\xd8\xff"):
                lower_mime = "image/jpeg"
            elif raw_bytes.startswith(b"%PDF-"):
                lower_mime = "application/pdf"
        if lower_mime.startswith("image/") or lower_name.endswith((".png", ".jpg", ".jpeg", ".webp", ".gif")):
            resolved_mime = lower_mime if lower_mime.startswith("image/") else "image/png"
            image_data_url = f"data:{resolved_mime};base64,{b64_clean}"
            source_label = filename.strip() or ("错题截图识别" if zh else "Screenshot OCR")
        elif lower_mime == "application/pdf" or lower_name.endswith(".pdf"):
            pdf_text, pdf_page_meta = _extract_pdf_text_range(
                raw_bytes,
                page_start=page_start or 1,
                page_end=page_end,
                window_size=20,
            )
            source_label = filename.strip() or "PDF 试卷拆题"
            if pdf_text.strip():
                extracted_text = f"{extracted_text}\n\n{pdf_text}".strip() if extracted_text else pdf_text
            else:
                # R73 P1-2: Scanned exam PDF (image-only) -> render 5-page PDF batches and run VLM OCR
                scanned_chunks: list[str] = []
                scan_start = max(1, int(page_start or 1))
                total_p = int(pdf_page_meta.get("total_pages") or 0)
                try:
                    from deeptutor.services.pdf_backend import open_pdf_bytes

                    with open_pdf_bytes(raw_bytes) as doc:
                        total_p = len(doc)
                        if total_p > 0:
                            scan_start = min(scan_start, total_p)
                            req_end = int(page_end) if page_end is not None else (scan_start + 4)
                            scan_end = min(total_p, max(scan_start, min(req_end, scan_start + 4)))
                            pdf_page_meta = {
                                "total_pages": total_p,
                                "scanned_page_start": scan_start,
                                "scanned_page_end": scan_end,
                                "has_more_pages": scan_end < total_p,
                                "next_page_start": (scan_end + 1) if scan_end < total_p else None,
                            }
                            for p_idx in range(scan_start - 1, scan_end):
                                page_b64 = base64.b64encode(doc[p_idx].render_png(dpi=150)).decode("ascii")
                                page_url = f"data:image/png;base64,{page_b64}"
                                bridged = await transcribe_image_with_vision_bridge(
                                    page_url,
                                    purpose="question_harvest",
                                    context_hint=f"{source_label} p.{p_idx + 1}",
                                    language=language,
                                )
                                if bridged.get("ok") and str(bridged.get("text") or "").strip():
                                    scanned_chunks.append(f"[p.{p_idx + 1}]\n{str(bridged['text']).strip()}")
                                else:
                                    vision_required = True
                                    vision_message = str(bridged.get("message") or "")
                                    vision_mode = "vision_required"
                                    if scanned_chunks:
                                        pdf_page_meta.update(
                                            scanned_page_end=p_idx, has_more_pages=True,
                                            next_page_start=p_idx + 1,
                                        )
                                    break
                except Exception as exc:  # noqa: BLE001
                    logger.debug("Scanned PDF batch VLM harvest skipped: %s", exc)

                if scanned_chunks:
                    joined = "\n\n".join(scanned_chunks)
                    extracted_text = f"{extracted_text}\n\n{joined}".strip() if extracted_text else joined
                    vision_mode = "scanned_pdf_vlm"
                else:
                    return {
                        "token": "",
                        "target": target,
                        "source_label": source_label,
                        "total": 0,
                        "items": [],
                        "vision_mode": "vision_required",
                        "vision_required": True,
                        "vision_message": vision_message
                        or (
                            "检测到该 PDF 为纯图片扫描卷，当前未配置视觉识别模型。请前往「设置 → 模型与视觉」启用视觉模型后再试。"
                            if zh
                            else "This PDF is a scanned image-only exam paper and no vision model is configured. Enable a vision model under Settings -> Models & Vision."
                        ),
                        **pdf_page_meta,
                    }
        else:
            file_txt = raw_bytes.decode("utf-8", errors="replace").strip()
            extracted_text = f"{extracted_text}\n\n{file_txt}".strip() if extracted_text else file_txt

    if not extracted_text and not image_data_url:
        raise ValueError("Provide an image screenshot, PDF/text file, or pasted problem text")

    # Tier 1 (R72-1.2): If Tier 0 already yielded clean PDF vector text, feed pure text
    # directly to the primary LLM (0 VLM cost, works natively on DeepSeek). Otherwise,
    # when image understanding is needed and primary LLM lacks vision, route through VLM bridge.
    llm_image_url = ""
    if vision_mode == "pdf_vector_text":
        llm_image_url = ""
    elif image_data_url:
        if primary_llm_supports_vision():
            llm_image_url = image_data_url
            vision_mode = "primary_vision"
        else:
            bridged = await transcribe_image_with_vision_bridge(
                image_data_url,
                purpose="question_harvest",
                context_hint=extracted_text or source_label,
                language=language,
            )
            if bridged.get("ok") and bridged.get("text"):
                vlm_text = str(bridged["text"]).strip()
                extracted_text = (
                    f"{vlm_text}\n\n{extracted_text}".strip() if extracted_text else vlm_text
                )
                vision_mode = "vlm_bridge"
            else:
                vision_required = bool(bridged.get("vision_required", True))
                vision_message = str(bridged.get("message") or "")
                vision_mode = "vision_required"

    # 1. Try LLM multimodal / semantic extraction first (skip if vision is required and no text exists)
    items: list[dict[str, Any]] = []
    if llm_image_url or (extracted_text and vision_mode != "vision_required"):
        items = await _extract_via_llm(
            text_content=extracted_text,
            image_data_url=llm_image_url,
            language=language,
        )

    # 2. Deterministic rule-based fallback for PDFs / pasted text / bridged VLM text
    if not items and extracted_text and not llm_image_url and vision_mode != "vision_required":
        items = _parse_deterministic_questions_from_text(
            extracted_text,
            default_tag="试卷智能拆题" if zh else "Smart Import",
        )

    # Stamp material/page coordinates onto harvested items when provided from PDF Area Snip
    if items and (material_id or locator > 0):
        for it in items:
            if material_id and not it.get("material_id"):
                it["material_id"] = material_id
            if locator > 0 and not int(it.get("page_locator") or 0):
                it["page_locator"] = locator
            if bbox and len(bbox) == 4 and not it.get("bbox"):
                it["bbox"] = bbox

    if not items and image_data_url:
        return {
            "token": "",
            "target": target,
            "source_label": source_label,
            "total": 0,
            "items": [],
            "vision_mode": "vision_required",
            "vision_required": True,
            "vision_message": vision_message or (
                "未能从图片提取题目。请检查视觉模型，或移除图片并手动输入题干。"
                if zh else "Could not extract questions from this image. Check the vision model or remove the image and enter the question text."
            ),
        }

    if not items:
        raise ValueError("No usable questions could be extracted from the input")

    items = await _verify_harvested_items(items, language=language)

    token = "sh_" + uuid.uuid4().hex[:20]
    with closing(sqlite3.connect(db_path, timeout=10)) as conn, conn:
        ensure_harvester_tables(conn)
        conn.execute(
            """
            INSERT INTO practice_smart_import_batches(token, target, source_label, items_json, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (token, target, source_label, json.dumps(items, ensure_ascii=False), time.time()),
        )
        conn.commit()

    return {
        "token": token,
        "target": target,
        "source_label": source_label,
        "total": len(items),
        "items": items,
        **pdf_page_meta,
        "vision_mode": vision_mode,
        "vision_required": vision_required,
        "vision_message": vision_message,
    }


async def commit_harvested_questions(
    store: Any,
    *,
    token: str,
    selected_ids: list[str] | None = None,
    overrides: list[dict[str, Any]] | None = None,
    target_override: str | None = None,
    explicit_opt_in: bool = False,
) -> dict[str, Any]:
    from deeptutor.reading.paper_guard import enforce_paper_fsrs_guard
    from deeptutor.services.practice.storage import initialize_practice

    db_path = Path(store.db_path)
    with closing(sqlite3.connect(db_path, timeout=10)) as conn, conn:
        conn.row_factory = sqlite3.Row
        ensure_harvester_tables(conn)
        row = conn.execute(
            "SELECT * FROM practice_smart_import_batches WHERE token = ?",
            (token,),
        ).fetchone()
        if row is None:
            raise LookupError("Smart import batch not found")
        batch = dict(row)

    target = (
        target_override
        if target_override in {"mistakes", "bank"}
        else str(batch["target"] or "mistakes")
    )
    source_label = str(batch["source_label"] or "smart-import")
    stored_items: list[dict[str, Any]] = json.loads(batch["items_json"])

    override_map = {
        str(ov.get("item_id")): ov for ov in (overrides or []) if isinstance(ov, dict) and ov.get("item_id")
    }
    keep_set = set(selected_ids) if selected_ids is not None else {it["item_id"] for it in stored_items}

    to_save: list[dict[str, Any]] = []
    from deeptutor.multi_user.learning_access import assert_learning_material

    for item in stored_items:
        iid = str(item["item_id"])
        if iid not in keep_set:
            continue
        merged = {**item, **override_map.get(iid, {})}
        for mid_cand in (
            str(item.get("material_id") or "").strip(),
            str(merged.get("material_id") or "").strip(),
        ):
            if mid_cand:
                assert_learning_material(mid_cand)
        q_text = str(merged.get("question") or "").strip()
        if not q_text:
            continue
        opts = merged.get("options") if isinstance(merged.get("options"), dict) else {}
        q_type = str(merged.get("question_type") or ("choice" if opts else "short_answer"))
        c_ans = str(merged.get("correct_answer") or "").strip()
        tags = merged.get("tags") if isinstance(merged.get("tags"), list) else []
        primary_tag = str(tags[0]) if tags else source_label
        locator = int(merged.get("page_locator") or 0)
        mat_id = str(merged.get("material_id") or "").strip()
        mat_title = str(merged.get("material_title") or source_label).strip()[:120]
        bbox = merged.get("bbox")
        bbox_suffix = ""
        if isinstance(bbox, list) and len(bbox) == 4:
            try:
                coords = ",".join(str(int(round(float(v)))) for v in bbox)
                bbox_suffix = f" [bbox:{coords}]"
            except (TypeError, ValueError):
                bbox_suffix = ""

        qid_hash = hashlib.sha256(f"{q_text}|{c_ans}".encode("utf-8")).hexdigest()[:24]
        question_id = f"smart:{qid_hash}"

        to_save.append(
            {
                "origin_type": "external_import",
                "origin_ref": source_label[:120],
                "question_id": question_id,
                "question": q_text,
                "question_type": "choice" if opts else q_type,
                "options": opts,
                "correct_answer": c_ans,
                "explanation": str(merged.get("explanation") or ""),
                "difficulty": "medium",
                "is_correct": False,
                "result": "incorrect" if target == "mistakes" else "ungraded",
                "source": "immersive_reading" if mat_id else "deep_question",
                "material_id": mat_id,
                "material_title": mat_title,
                "section_id": str(locator) if locator > 0 else "",
                "section_title": (f"p.{locator}{bbox_suffix}" if locator > 0 else ""),
                "knowledge_point_id": primary_tag[:64],
                "attempt_count": 1,
            }
        )

    if not to_save:
        raise ValueError("Select at least one question to import")

    filtered_to_save = [
        p
        for p in to_save
        if enforce_paper_fsrs_guard(
            str(p.get("material_id") or ""),
            explicit_opt_in=explicit_opt_in,
            source="question_harvester",
        ).allowed
    ]
    suppressed_paper_count = len(to_save) - len(filtered_to_save)
    to_save = filtered_to_save
    if not to_save:
        with open_sqlite(db_path, timeout=10) as conn:
            ensure_harvester_tables(conn)
            conn.execute(
                "UPDATE practice_smart_import_batches SET committed = 1 WHERE token = ?",
                (token,),
            )
            conn.commit()
        return {
            "imported_count": 0,
            "entry_ids": [],
            "target": target,
            "synced_mastery_kps": [],
            "suppressed_paper_count": suppressed_paper_count,
        }

    await store.upsert_notebook_entries(None, to_save)

    now = time.time()
    is_mistake_flag = 1 if target == "mistakes" else 0
    due_at = now if is_mistake_flag else (now + 86400.0)
    entry_ids: list[int] = []
    synced_kps: list[str] = []

    for payload in to_save:
        saved = await store.find_notebook_entry_by_origin(
            "external_import",
            payload["origin_ref"],
            payload["question_id"],
        )
        if saved and saved.get("id"):
            eid = int(saved["id"])
            entry_ids.append(eid)
            if is_mistake_flag:
                synced = record_practice_observation(
                    store.db_path,
                    event_kind="micro_check",
                    blindspot_tag=str(payload.get("knowledge_point_id") or ""),
                    question_text=str(payload.get("question") or ""),
                    passed=False,
                    source_id=payload["question_id"],
                )
                for kp_name in synced:
                    if kp_name not in synced_kps:
                        synced_kps.append(kp_name)

    if entry_ids:
        with closing(sqlite3.connect(db_path, timeout=10)) as conn, conn:
            initialize_practice(conn)
            ensure_harvester_tables(conn)
            for eid in entry_ids:
                if is_mistake_flag:
                    conn.execute(
                        "UPDATE notebook_entries SET resolved = 0, is_correct = 0, result = 'incorrect', updated_at = ? WHERE id = ?",
                        (now, eid),
                    )
                    conn.execute(
                        """
                        INSERT INTO practice_review_state(
                            entry_id, is_mistake, first_wrong_at, due_at, interval_days,
                            ease, stability, difficulty, card_state, streak, lapses, review_count, last_review_at, version
                        ) VALUES (?, 1, ?, ?, 1.0, 2.5, NULL, NULL, 'new', 0, 1, 0, NULL, 1)
                        ON CONFLICT(entry_id) DO UPDATE SET
                            is_mistake = 1,
                            due_at = MIN(practice_review_state.due_at, excluded.due_at)
                        """,
                        (eid, now, due_at),
                    )
                else:
                    # Round 72 Batch 1 (D4): Harvested question-bank items stay in the Anki V3 New Pool
                    # (`r.entry_id IS NULL, result='ungraded'`) instead of faking `review_count=1`.
                    conn.execute(
                        "UPDATE notebook_entries SET resolved = 0, is_correct = 0, result = 'ungraded', updated_at = ? WHERE id = ?",
                        (now, eid),
                    )
            conn.execute(
                "UPDATE practice_smart_import_batches SET committed = 1 WHERE token = ?",
                (token,),
            )
            conn.commit()

    return {
        "imported_count": len(entry_ids),
        "entry_ids": entry_ids,
        "target": target,
        "synced_mastery_kps": synced_kps,
    }


def _annotation_dedup_id(material_id: str, locator: int, quote: str) -> str:
    norm = re.sub(r"\s+", " ", (quote or "").strip())
    digest = hashlib.sha256(f"{material_id}:{int(locator or 0)}:{norm}".encode("utf-8")).hexdigest()[:16]
    return f"ann_{digest}"


def _reading_surrounding_context(material_id: str, locator: int, quote: str, radius: int = 200) -> str:
    if not material_id or locator <= 0:
        return ""
    try:
        from deeptutor.reading.store import ReadingStore

        store = ReadingStore()
        unit_text = str(store.read_unit_text(material_id, locator) or "")
        if not unit_text:
            return ""
        needle = (quote or "").strip()[:48]
        pos = unit_text.find(needle) if needle else -1
        if pos >= 0:
            lo = max(0, pos - radius)
            hi = min(len(unit_text), pos + len(quote) + radius)
            return unit_text[lo:hi].strip()
        return unit_text[: radius * 2].strip()
    except Exception:
        return ""


async def preview_annotations_batch_cards(
    db_path: Path,
    *,
    material_id: str,
    material_title: str = "",
    annotations: list[dict[str, Any]],
    language: str = "zh",
) -> dict[str, Any]:
    """R73 P1-2: Batch-preview reading highlights into FSRS recall cards (±200-char context, <=8/batch, deterministic dedup)."""
    zh = language.lower().startswith("zh")
    eligible: list[dict[str, Any]] = []
    skipped_citations = 0
    skipped_short = 0
    seen_ids: set[str] = set()

    for raw in annotations or []:
        if not isinstance(raw, dict):
            continue
        kind = str(raw.get("kind") or "highlight").lower()
        if kind == "citation":
            skipped_citations += 1
            continue
        quote = str(raw.get("quote") or "").strip()
        note = str(raw.get("note") or "").strip()
        if len(quote) < 8 and len(note) < 8:
            skipped_short += 1
            continue
        locator = max(0, int(raw.get("locator") or 0))
        dedup_id = _annotation_dedup_id(material_id, locator, quote or note)
        if dedup_id in seen_ids:
            continue
        seen_ids.add(dedup_id)
        eligible.append(
            {
                "item_id": dedup_id,
                "annotation_id": str(raw.get("annotation_id") or dedup_id),
                "locator": locator,
                "quote": quote[:1200],
                "note": note[:600],
                "context": _reading_surrounding_context(material_id, locator, quote, radius=200),
            }
        )

    if not eligible:
        return {
            "token": "",
            "material_id": material_id,
            "material_title": material_title,
            "items": [],
            "skipped_citations": skipped_citations,
            "skipped_short": skipped_short,
        }

    # Check which deterministic ann_<sha256> cards already exist in notebook_entries
    existing_ids: set[str] = set()
    try:
        with closing(sqlite3.connect(db_path, timeout=10)) as conn, conn:
            placeholders = ",".join("?" for _ in eligible)
            rows = conn.execute(
                f"SELECT question_id FROM notebook_entries WHERE question_id IN ({placeholders})",
                [it["item_id"] for it in eligible],
            ).fetchall()
            existing_ids = {str(r[0]) for r in rows if r and r[0]}
    except sqlite3.Error:
        existing_ids = set()

    # Synthesize in <=8-item LLM batches with deterministic offline fallback
    from deeptutor.services.practice.closed_loop_engine import _call_llm_json

    synthesized: list[dict[str, Any]] = []

    batch_size = 8
    for start in range(0, len(eligible), batch_size):
        chunk = eligible[start : start + batch_size]
        llm_items: dict[str, dict[str, Any]] = {}
        try:
            sys_p = (
                "你是主动回忆闪卡设计师。将学习者在教材中划出的高亮片段与上下文转化为精准、无歧义的主动回忆问答题（保留原文 LaTeX `$...$`）。"
                '严格只输出 JSON：{"cards":[{"item_id":"原item_id","question":"提问","correct_answer":"精炼答案","explanation":"简短要点","tag":"核心知识点标签"}]}'
                if zh
                else "Turn reading highlights + surrounding context into crisp active-recall flashcards (preserve LaTeX `$...$`). "
                'Return ONLY JSON: {"cards":[{"item_id":"...","question":"...","correct_answer":"...","explanation":"...","tag":"..."}]}'
            )
            payload_lines = [
                {
                    "item_id": it["item_id"],
                    "locator": it["locator"],
                    "quote": it["quote"],
                    "note": it["note"],
                    "context": it["context"][:450],
                }
                for it in chunk
            ]
            parsed = await _call_llm_json(
                sys_p,
                f"Material: {material_title or material_id}\nHighlights:\n{json.dumps(payload_lines, ensure_ascii=False)}",
                timeout_sec=18.0,
            )
            for row in (parsed or {}).get("cards") or []:
                if isinstance(row, dict) and row.get("item_id"):
                    llm_items[str(row["item_id"])] = row
        except Exception:
            llm_items = {}

        for it in chunk:
            gen = llm_items.get(it["item_id"]) or {}
            default_q = (
                f"结合《{material_title or '当前资料'}》第 {it['locator']} 页，请用自己的话复述并解释以下核心要点：\n> {it['quote'][:160]}"
                if zh
                else f"From {material_title or 'this material'} (p.{it['locator']}), recall and explain:\n> {it['quote'][:160]}"
            )
            default_a = it["note"] or it["quote"]
            synthesized.append(
                {
                    "item_id": it["item_id"],
                    "question": str(gen.get("question") or default_q).strip(),
                    "question_type": "short_answer",
                    "options": {},
                    "correct_answer": str(gen.get("correct_answer") or default_a).strip(),
                    "explanation": str(gen.get("explanation") or it["note"] or it["context"][:260]).strip(),
                    "tags": [str(gen.get("tag") or material_title or ("精读高亮" if zh else "Highlight")).strip()[:48]],
                    "material_id": material_id,
                    "page_locator": it["locator"],
                    "already_imported": it["item_id"] in existing_ids,
                }
            )

    token = "annb_" + uuid.uuid4().hex[:18]
    with closing(sqlite3.connect(db_path, timeout=10)) as conn, conn:
        ensure_harvester_tables(conn)
        conn.execute(
            """
            INSERT INTO practice_smart_import_batches(token, target, source_label, items_json, committed, created_at)
            VALUES (?, 'bank', ?, ?, 0, ?)
            """,
            (
                token,
                material_title or material_id,
                json.dumps(synthesized, ensure_ascii=False),
                time.time(),
            ),
        )
        conn.commit()

    return {
        "token": token,
        "material_id": material_id,
        "material_title": material_title,
        "items": synthesized,
        "skipped_citations": skipped_citations,
        "skipped_short": skipped_short,
    }


async def commit_annotations_batch_cards(
    store: Any,
    db_path: Path,
    *,
    token: str,
    selected_ids: list[str] | None = None,
    overrides: list[dict[str, Any]] | None = None,
    explicit_opt_in: bool = False,
) -> dict[str, Any]:
    """Commit previewed highlight flashcards idempotently using deterministic `ann_<sha256>` IDs."""
    with closing(sqlite3.connect(db_path, timeout=10)) as conn, conn:
        ensure_harvester_tables(conn)
        row = conn.execute(
            "SELECT source_label, items_json FROM practice_smart_import_batches WHERE token = ?",
            (token,),
        ).fetchone()
    if row is None:
        raise ValueError("Annotation batch token not found or expired")

    source_label = str(row[0] or "")
    raw_items = json.loads(row[1]) if row[1] else []
    selected_set = set(selected_ids) if selected_ids is not None else None
    ov_map = {
        str(ov.get("item_id")): ov
        for ov in (overrides or [])
        if isinstance(ov, dict) and ov.get("item_id")
    }

    chosen = [
        it
        for it in raw_items
        if selected_set is None or str(it.get("item_id")) in selected_set
    ]
    if not chosen:
        return {"imported_count": 0, "skipped_duplicates": 0, "entry_ids": []}

    from deeptutor.multi_user.learning_access import assert_learning_material

    for it in chosen:
        ov = ov_map.get(str(it.get("item_id")), {})
        for mid_cand in (
            str(it.get("material_id") or "").strip(),
            str(ov.get("material_id") or "").strip(),
        ):
            if mid_cand:
                assert_learning_material(mid_cand)

    existing_ids: set[str] = set()
    with closing(sqlite3.connect(db_path, timeout=10)) as conn, conn:
        placeholders = ",".join("?" for _ in chosen)
        found = conn.execute(
            f"SELECT question_id FROM notebook_entries WHERE question_id IN ({placeholders})",
            [str(it["item_id"]) for it in chosen],
        ).fetchall()
        existing_ids = {str(r[0]) for r in found if r and r[0]}

    to_save: list[dict[str, Any]] = []
    skipped_duplicates = 0
    for it in chosen:
        qid = str(it["item_id"])
        if qid in existing_ids:
            skipped_duplicates += 1
            continue
        ov = ov_map.get(qid) or {}
        tags = it.get("tags") or []
        primary_tag = str(tags[0] if tags else source_label or "精读高亮")
        to_save.append(
            {
                "question_id": qid,
                "origin_type": "document_analysis",
                "origin_ref": str(it.get("material_id") or source_label),
                "question": str(ov.get("question") or it.get("question") or "").strip(),
                "question_type": "short_answer",
                "options": {},
                "correct_answer": str(ov.get("correct_answer") or it.get("correct_answer") or "").strip(),
                "explanation": str(ov.get("explanation") or it.get("explanation") or "").strip(),
                "knowledge_point_id": primary_tag,
                "citation": source_label,
                "material_id": str(it.get("material_id") or ""),
                "material_title": source_label,
                "page_locator": int(it.get("page_locator") or 0),
                "result": "ungraded",
                "resolved": False,
                "is_correct": False,
            }
        )

    from deeptutor.reading.paper_guard import enforce_paper_fsrs_guard

    filtered_to_save = [
        p
        for p in to_save
        if enforce_paper_fsrs_guard(
            str(p.get("material_id") or ""),
            explicit_opt_in=explicit_opt_in,
            source="question_harvester_annotations",
        ).allowed
    ]
    suppressed_paper_count = len(to_save) - len(filtered_to_save)
    to_save = filtered_to_save

    entry_ids: list[int] = []
    if to_save:
        await store.upsert_notebook_entries(None, to_save)
        for payload in to_save:
            saved = await store.find_notebook_entry_by_origin(
                "document_analysis",
                payload["origin_ref"],
                payload["question_id"],
            )
            if saved and saved.get("id"):
                entry_ids.append(int(saved["id"]))

    with closing(sqlite3.connect(db_path, timeout=10)) as conn, conn:
        ensure_harvester_tables(conn)
        conn.execute(
            "UPDATE practice_smart_import_batches SET committed = 1 WHERE token = ?",
            (token,),
        )
        conn.commit()

    return {
        "imported_count": len(entry_ids),
        "skipped_duplicates": skipped_duplicates,
        "suppressed_paper_count": suppressed_paper_count,
        "entry_ids": entry_ids,
    }
