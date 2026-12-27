"""Unified 3-Tier Vision Bridge for Text-Only Primary LLMs (R72-1.2).

Gives text-only primary models (e.g. ``deepseek-chat``, ``deepseek-reasoner``)
seamless access to PDF Area Snips, TARN Pocket handwritten scratchpads, and
lecture slide frames without ever triggering silent 400 errors or forging blank
placeholder cards:

- **Tier 0 (Zero-Cost Vector PDF Text)**: When a PDF snip carries
  ``material_id + locator + bbox`` and the PDF has a clean native text layer
  inside that bounding box (no formula garble), extract it directly with
  PdfBackend ``clip`` at 0 VLM cost.
- **Tier 1 (Automatic VLM Eye Bridge)**: When image understanding is needed and
  the primary chat model does not support ``image_url``, transparently route
  the image through the configured ``image_description_model`` (VLM) to
  transcribe stems/formulas/handwriting into clean ``$...$`` Markdown, then
  hand off the clean text to the primary reasoning model.
- **Tier 2 (Transparent Actionable Recovery)**: When no vector text is usable
  and neither the primary model nor ``image_description_model`` supports
  vision, return ``vision_required=True`` with a clear setup hint rather than
  silently swallowing 400 errors or emitting fake placeholder cards.
"""

from __future__ import annotations

import asyncio
import logging
import re
from typing import Any, Literal

logger = logging.getLogger(__name__)

VisionPurpose = Literal["question_harvest", "scratchpad_grading", "slide_check"]


def _is_garbled_formula_text(text: str) -> bool:
    """Detect broken PDF font/formula extraction where visual OCR is safer."""
    from deeptutor.reading.formula_repair import classify_page_visual_need

    return len((text or "").strip()) < 8 or classify_page_visual_need(text) != "clean"


def extract_pdf_bbox_text(
    material_id: str,
    locator: int,
    bbox: list[float] | tuple[float, ...] | None,
    *,
    reading_store: Any | None = None,
) -> tuple[str, bool]:
    """Tier 0: Extract native vector text from a PDF crop rectangle via PdfBackend.

    Accepts normalized ``bbox`` in either ``0..1000`` integer space (used by
    ``PdfAreaSnipOverlay``) or ``0..1`` float space. Returns ``(text, is_clean)``.
    """
    mid = (material_id or "").strip()
    if not mid or locator < 1 or not bbox or len(bbox) != 4:
        return "", False

    try:
        raw_vals = [float(v) for v in bbox]
    except (TypeError, ValueError):
        return "", False

    max_v = max(raw_vals)
    scale_div = 1000.0 if max_v > 1.5 else 1.0
    left, top, right, bottom = [max(0.0, min(1.0, v / scale_div)) for v in raw_vals]
    if right <= left + 0.01 or bottom <= top + 0.01:
        return "", False

    try:
        from deeptutor.reading.store import ReadingStore
        from deeptutor.services.pdf_backend import PdfRect, open_pdf

        store = reading_store or ReadingStore()
        manifest = store.manifest(mid)
        if manifest.render_mode != "pdf" or locator > manifest.unit_count:
            return "", False
        raw_pdf = store.render_path(mid)
        if raw_pdf is None or not raw_pdf.is_file():
            return "", False

        with open_pdf(raw_pdf) as doc:
            page = doc[locator - 1]
            # Slightly pad the clip box (1%) so edge characters are not clipped off
            pad = 0.01
            clip = PdfRect(
                max(0.0, left - pad),
                max(0.0, top - pad),
                min(1.0, right + pad),
                min(1.0, bottom + pad),
            )
            extracted = (page.extract_text(clip_norm=clip) or "").strip()
    except Exception as exc:  # noqa: BLE001
        logger.debug("Tier-0 PDF bbox vector extraction skipped for %s p.%s: %s", mid, locator, exc)
        return "", False

    if not extracted:
        return "", False
    # Normalize excessive line breaks while preserving paragraph/option structure
    from deeptutor.reading.formula_repair import repair_type1_math_text

    repaired, _ = repair_type1_math_text(extracted)
    normalized = re.sub(r"[ \t]+", " ", repaired)
    normalized = re.sub(r"\n{3,}", "\n\n", normalized).strip()
    is_clean = not _is_garbled_formula_text(normalized)
    return normalized, is_clean


def resolve_vision_client() -> tuple[Any | None, str]:
    """Return ``(vision_client, source_tag)`` if ANY vision-capable LLM is configured.

    Checks ``image_description_model`` (the dedicated VLM eye) first, then the
    active primary chat LLM (only if strictly vision-capable), and finally any
    enabled, credentialed vision-capable model in ``model_catalog``.
    Never raises on unconfigured environments.
    """
    try:
        from deeptutor.services.llm.adaptive_vision import resolve_adaptive_vision_client

        client, source_tag, _ = resolve_adaptive_vision_client()
        if client is not None:
            return client, source_tag
    except Exception as exc:  # noqa: BLE001
        logger.debug("Adaptive vision client resolution skipped (%s): %s", type(exc).__name__, exc)
    return None, "none"


def primary_llm_supports_vision() -> bool:
    """Return True if the active default chat LLM genuinely accepts ``image_url``."""
    try:
        from deeptutor.services.llm.adaptive_vision import primary_llm_supports_vision_strict

        return primary_llm_supports_vision_strict()
    except Exception:  # noqa: BLE001
        return False


def _prompt_for_purpose(purpose: VisionPurpose, *, context_hint: str, zh: bool) -> tuple[str, str]:
    hint_line = (
        f"\n上下文提示：{context_hint[:600]}"
        if (context_hint and zh)
        else (f"\nContext hint: {context_hint[:600]}" if context_hint else "")
    )
    if purpose == "scratchpad_grading":
        sys_p = (
            "你是高精度手写数学与理科草稿识图引擎。请逐行忠实转写图片中的手写演算过程，"
            "所有数学公式使用标准 `$...$` LaTeX，保留学生的原始每一步（哪怕写错了也不要替学生修改！）。只输出转写文本。"
            if zh
            else "You are a faithful handwritten math/STEM scratchpad OCR engine. Transcribe every step line-by-line using `$...$` LaTeX without fixing student mistakes. Output transcription only."
        )
        usr_p = (
            f"请逐行转写这张手写演算草稿图片中的所有步骤与公式。{hint_line}"
            if zh
            else f"Transcribe every line and formula in this handwritten scratchpad photo.{hint_line}"
        )
        return sys_p, usr_p

    if purpose == "slide_check":
        sys_p = (
            "你是课程板书与幻灯片识图引擎。请准确提取图片中的标题、关键定义、数学公式（用 `$...$` LaTeX）和图示关系，只输出简洁结构化纯文本。"
            if zh
            else "Extract the title, key definitions, `$...$` LaTeX formulas, and diagram relationships from this lecture slide concisely."
        )
        usr_p = (
            f"请提取这帧课程板书/幻灯片中的全部核心文字、公式与推导步骤。{hint_line}"
            if zh
            else f"Extract all core text, formulas, and derivation steps from this lecture slide.{hint_line}"
        )
        return sys_p, usr_p

    # Default: question_harvest
    sys_p = (
        "你是高精度试卷/教材错题识图引擎。请完整忠实转写图片中的题干、选项 A/B/C/D、公式（用 `$...$` LaTeX）以及图中印有的答案或解析。只输出清晰纯文本，不要编造图中不存在的内容。"
        if zh
        else "Transcribe the complete question stem, options A-D, `$...$` LaTeX formulas, and any printed answer/explanation faithfully from this image. Do not invent text."
    )
    usr_p = (
        f"请完整提取这张截图中的题目题干、选项与数学公式。{hint_line}"
        if zh
        else f"Faithfully transcribe all questions, choices, and math formulas from this screenshot.{hint_line}"
    )
    return sys_p, usr_p


async def transcribe_image_with_vision_bridge(
    image_data_url: str,
    *,
    purpose: VisionPurpose = "question_harvest",
    context_hint: str = "",
    language: str = "zh",
    timeout_sec: float = 60.0,
) -> dict[str, Any]:
    """Tier 1/2: Route an image through any available VLM eye, or report ``vision_required``."""
    zh = (language or "zh").lower().startswith("zh")
    if not (image_data_url or "").strip():
        return {"ok": False, "vision_required": False, "text": "", "engine": "none", "message": ""}

    client, source_tag = resolve_vision_client()
    if client is None:
        return {
            "ok": False,
            "vision_required": True,
            "text": "",
            "engine": "none",
            "message": (
                "当前主模型为纯文本模型（不支持直接看图），且尚未配置「视觉描述模型（VLM）」。"
                "请前往「设置 → 文档解析 → 图片描述模型」绑定任意支持视觉的模型（如 Qwen-VL / Gemini Flash / GPT-4o-mini），"
                "或直接手动补录题干。"
                if zh
                else "Your active chat model is text-only and no Vision (Image Description) model is configured. "
                "Bind a vision-capable model under Settings -> Document Parsing -> Image Description Model, or enter the stem manually."
            ),
        }

    sys_prompt, user_text = _prompt_for_purpose(purpose, context_hint=context_hint, zh=zh)
    messages = [
        {
            "role": "user",
            "content": [
                {"type": "text", "text": user_text},
                {"type": "image_url", "image_url": {"url": image_data_url}},
            ],
        }
    ]
    model_name = str(getattr(getattr(client, "config", None), "model", "") or source_tag)
    try:
        from deeptutor.reading.vision_ocr import get_vlm_page_semaphore

        async with get_vlm_page_semaphore():
            raw = await asyncio.wait_for(
                client.complete(
                    "",
                    system_prompt=sys_prompt,
                    history=messages,
                    temperature=0.1,
                    max_tokens=2000,
                    max_retries=0,
                    require_image=True,
                    allow_image_fallback=False,
                ),
                timeout=timeout_sec,
            )
        text = str(raw or "").strip()
        from deeptutor.reading.ocr_evidence import usable_ocr

        if usable_ocr(text, model_name, crop=True):
            return {
                "ok": True,
                "vision_required": False,
                "text": text,
                "engine": source_tag,
                "model": model_name,
                "message": "",
            }
    except Exception as exc:  # noqa: BLE001
        err_desc = f"{type(exc).__name__}: {exc}" if str(exc) else type(exc).__name__
        logger.warning("Vision bridge (%s, model=%s) failed: %s", source_tag, model_name, err_desc)

    return {
        "ok": False,
        "vision_required": True,
        "text": "",
        "engine": source_tag,
        "message": (
            "视觉模型识图未能返回有效文本，请重试或检查视觉模型配置，也可直接手动补录题干。"
            if zh
            else "Vision model could not extract readable text from this image; please retry, check your vision model, or enter the stem manually."
        ),
    }


async def describe_image_with_vlm(
    image_data_url: str,
    *,
    prompt: str = "",
    system_prompt: str = "",
    language: str = "zh",
    timeout_sec: float = 60.0,
) -> str:
    """Run a custom VLM prompt against an image data URL via the resolved vision client.

    Used by Tier-3 opt-in raster image occlusion label detection and multimodal helpers.
    Returns the raw text response (empty string if no vision client is configured or call fails).
    """
    if not (image_data_url or "").strip():
        return ""
    client, source_tag = resolve_vision_client()
    if client is None:
        return ""
    zh = (language or "zh").lower().startswith("zh")
    sys_p = system_prompt.strip() or (
        "你是高精度图文理解与标注提取引擎。请严格遵循用户的输出格式要求，仅基于图片可见内容作答。"
        if zh
        else "You are a high-precision visual inspection and label extraction engine. Follow the requested output format strictly using only visible content in the image."
    )
    usr_p = prompt.strip() or (
        "请准确描述这张图片中的关键文字、公式与结构标签。"
        if zh
        else "Accurately describe the key text, formulas, and structural labels in this image."
    )
    messages = [
        {
            "role": "user",
            "content": [
                {"type": "text", "text": usr_p},
                {"type": "image_url", "image_url": {"url": image_data_url}},
            ],
        }
    ]
    model_name = str(getattr(getattr(client, "config", None), "model", "") or source_tag)
    try:
        from deeptutor.reading.vision_ocr import get_vlm_page_semaphore

        async with get_vlm_page_semaphore():
            raw = await asyncio.wait_for(
                client.complete(
                    "",
                    system_prompt=sys_p,
                    history=messages,
                    temperature=0.1,
                    max_tokens=2000,
                    max_retries=0,
                    require_image=True,
                    allow_image_fallback=False,
                ),
                timeout=timeout_sec,
            )
        return str(raw or "").strip()
    except Exception as exc:  # noqa: BLE001
        err_desc = f"{type(exc).__name__}: {exc}" if str(exc) else type(exc).__name__
        logger.warning(
            "Vision bridge describe_image_with_vlm (%s, model=%s) failed: %s",
            source_tag,
            model_name,
            err_desc,
        )
        return ""
