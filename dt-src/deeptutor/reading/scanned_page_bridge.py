"""On-demand 2-level Scanned-PDF Adaptive OCR / VLM Bridge with 1-probe stop-loss.

Level 1: Instant local OCR (RapidOCR or optional ``tesseract`` CLI), committed to
ReadingStore (``units/NNNN.txt``) and/or ``VisionOcrCache`` so pages are never OCR'd twice.
Level 2: Adaptive VLM transcription via ``vision_bridge.resolve_vision_client()``
using ``client.complete("", system_prompt=..., history=messages, max_retries=0)``
into KaTeX Markdown.
Level 3: 1-probe stop-loss guard — when neither local OCR nor a vision model is
usable, probe at most 1 page, record ``scanned_no_text_probed``, and return
``scanned_pdf_no_text_layer=True, no_further_page_reads=True`` so text-only agents
never spin 6+ turns on scanned documents.
"""

from __future__ import annotations

import asyncio
import base64
from contextlib import nullcontext
from dataclasses import dataclass, field
import logging
import os
from pathlib import Path
import re
import shutil
import subprocess
import time
from typing import Any

from .ocr_evidence import usable_ocr

logger = logging.getLogger(__name__)

_CJK_RE = re.compile(r"[\u4e00-\u9fff\u3400-\u4dbf]")


@dataclass(slots=True)
class ScannedBridgeResult:
    recovered_pages: dict[int, str] = field(default_factory=dict)
    engine: str = "none"
    scanned_pdf_no_text_layer: bool = False
    no_further_page_reads: bool = False
    stop_loss_triggered: bool = False
    message: str = ""
    page_failures: dict[int, str] = field(default_factory=dict)
    stop_loss_short_circuit: bool = False
    candidates: dict[int, str] = field(default_factory=dict)


def _is_usable_ocr_text(text: str) -> bool:
    raw_text = str(text or "")
    cleaned = re.sub(r"\s+", " ", raw_text).strip()
    if not cleaned:
        return False
    min_len = 12 if _CJK_RE.search(cleaned) else 24
    if len(cleaned) < min_len:
        return False
    try:
        from deeptutor.reading.formula_repair import (
            _SPACED_SINGLE_CJK_RE,
            classify_page_visual_need,
        )
        from deeptutor.reading.vision_ocr import is_garbled_vertical_cjk_ocr

        if is_garbled_vertical_cjk_ocr(raw_text):
            return False
        if len(_SPACED_SINGLE_CJK_RE.findall(cleaned)) >= 3:
            return False
        if classify_page_visual_need(raw_text) != "clean":
            return False
    except Exception:
        pass
    return True


def _run_tesseract_on_png(png_bytes: bytes, *, language: str = "en") -> str:
    """Run optional system ``tesseract`` CLI on PNG bytes (<5ms silent skip if absent)."""
    if not png_bytes:
        return ""
    exe = shutil.which("tesseract")
    if not exe:
        return ""

    tess_langs: list[str] = []
    if str(language or "").lower().startswith("zh"):
        tessdata = os.environ.get("TESSDATA_PREFIX", "")
        if tessdata and (Path(tessdata) / "chi_sim.traineddata").is_file():
            tess_langs = ["-l", "chi_sim+eng"]

    cmd = [exe, "stdin", "stdout", "--psm", "6", *tess_langs]
    try:
        proc = subprocess.run(
            cmd,
            input=png_bytes,
            capture_output=True,
            timeout=15.0,
            check=False,
        )
        if proc.returncode != 0 and tess_langs:
            proc = subprocess.run(
                [exe, "stdin", "stdout", "--psm", "6"],
                input=png_bytes,
                capture_output=True,
                timeout=15.0,
                check=False,
            )
        if proc.returncode == 0 and proc.stdout:
            return proc.stdout.decode("utf-8", errors="replace").strip()
    except Exception as exc:  # noqa: BLE001
        logger.debug("Tesseract OCR skipped (%s): %s", type(exc).__name__, exc)
    return ""


def _try_local_ocr_sync(png_bytes: bytes, *, language: str = "en") -> tuple[str, str]:
    """Level 1 local OCR: RapidOCR first, then optional tesseract CLI."""
    if not png_bytes:
        return "", ""

    status = "engine_unavailable"
    try:
        from deeptutor.reading.vision_ocr import _run_rapidocr_on_png, is_local_ocr_available

        if is_local_ocr_available():
            status = "blank"
            text = _run_rapidocr_on_png(png_bytes)
            if _is_usable_ocr_text(text):
                return text.strip(), "rapidocr"
    except ImportError:
        pass
    except Exception as exc:  # noqa: BLE001
        status = "temporary_failure"
        logger.debug("RapidOCR page extraction failed (%s): %s", type(exc).__name__, exc)

    tess_text = _run_tesseract_on_png(png_bytes, language=language)
    if _is_usable_ocr_text(tess_text):
        return tess_text.strip(), "tesseract"

    if status == "engine_unavailable" and shutil.which("tesseract"):
        status = "blank"
    return "", status


def _ocr_no_thinking_kwargs(client: Any) -> dict[str, Any]:
    """Suppress expensive chain-of-thought reasoning for mechanical page OCR."""
    cfg = getattr(client, "config", None)
    if cfg is None:
        return {}
    provider = (
        str(getattr(cfg, "provider_name", None) or getattr(cfg, "binding", None) or "")
        .strip()
        .lower()
    )
    model = str(getattr(cfg, "model", None) or "").strip()
    if not provider or not model:
        return {}
    if provider == "siliconflow" and model.casefold() == "deepseek-ai/deepseek-v4.1-flash":
        return {"extra_body": {"enable_thinking": False}}
    try:
        from deeptutor.services.llm.reasoning_params import thinking_off_effort_for
        from deeptutor.services.model_selection.reasoning import supported_reasoning_efforts

        supported = supported_reasoning_efforts(provider, model)
        if not supported:
            return {}
        for candidate in ("none", "minimal", "low", "medium"):
            if candidate in supported:
                effort = (
                    thinking_off_effort_for(provider, model) if candidate == "none" else candidate
                )
                return {"reasoning_effort": effort}
    except Exception:  # noqa: BLE001
        pass
    return {}


async def _emit_bridge_progress(event_sink: Any | None, message: str) -> None:
    if not callable(event_sink) or not message:
        return
    try:
        res = event_sink("tool_log", message)
        if asyncio.iscoroutine(res):
            await res
    except Exception:  # noqa: BLE001
        pass


def _encode_vlm_image_data_url(png_bytes: bytes, *, quality: int = 82) -> str:
    """Convert PNG page image to compact JPEG data URL for fast VLM transport."""
    if not png_bytes:
        return ""
    try:
        import io

        from PIL import Image

        with Image.open(io.BytesIO(png_bytes)) as img:
            rgb = img.convert("RGB")
            max_side = 1280
            if max(rgb.size) > max_side:
                ratio = max_side / float(max(rgb.size))
                rgb = rgb.resize(
                    (max(1, int(rgb.width * ratio)), max(1, int(rgb.height * ratio))),
                    Image.Resampling.LANCZOS,
                )
            buf = io.BytesIO()
            rgb.save(buf, format="JPEG", quality=quality, optimize=True)
            jpeg_bytes = buf.getvalue()
            if jpeg_bytes:
                return f"data:image/jpeg;base64,{base64.b64encode(jpeg_bytes).decode('ascii')}"
    except Exception:  # noqa: BLE001
        pass
    return f"data:image/png;base64,{base64.b64encode(png_bytes).decode('ascii')}"


async def _try_adaptive_vlm_page(
    png_bytes: bytes,
    *,
    language: str = "en",
    timeout_sec: float = 45.0,
) -> tuple[str, str]:
    """Level 2 adaptive VLM page transcription into KaTeX Markdown."""
    if not png_bytes:
        return "", "undecodable"
    try:
        from deeptutor.services.llm.vision_bridge import resolve_vision_client

        client, source_tag = resolve_vision_client()
    except Exception as exc:  # noqa: BLE001
        logger.debug("Adaptive VLM resolution failed (%s): %s", type(exc).__name__, exc)
        return "", "temporary_failure"

    if client is None:
        return "", "engine_unavailable"

    zh = str(language or "en").lower().startswith("zh")
    sys_p = (
        "你是高精度学术教材与论文 OCR 引擎。请忠实转写图片中的全部文字、标题、表格与数学公式。"
        "行内公式用 `$...$`，独立公式用 `$$...$$`，表格用标准 Markdown 表格。只输出干净的 Markdown 正文。"
        if zh
        else "You are a high-precision academic textbook OCR engine. Transcribe all headings, prose, tables, "
        "and mathematical formulas faithfully into clean Markdown using `$...$` for inline math and `$$...$$` "
        "for display math. Output ONLY the Markdown text."
    )
    usr_p = (
        "请精准识别并转写这一页扫描文档中的全部文字、公式与表格。"
        if zh
        else "Accurately transcribe all text, formulas, and tables on this scanned document page."
    )
    model_name = str(getattr(getattr(client, "config", None), "model", "") or source_tag)
    ocr_extra_kwargs = _ocr_no_thinking_kwargs(client)
    ocr_extra_kwargs.update(require_image=True, allow_image_fallback=False)

    sem_cm: Any = nullcontext()
    try:
        from deeptutor.reading.vision_ocr import get_vlm_page_semaphore

        sem_cm = get_vlm_page_semaphore()
    except ImportError:
        pass

    for attempt_idx, (jpeg_quality, max_tok) in enumerate(((76, 2000), (62, 1600))):
        data_url = await asyncio.to_thread(
            _encode_vlm_image_data_url, png_bytes, quality=jpeg_quality
        )
        messages = [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": usr_p},
                    {"type": "image_url", "image_url": {"url": data_url}},
                ],
            }
        ]
        try:
            async with sem_cm:
                if hasattr(client, "complete_messages"):
                    call_coro = client.complete_messages(
                        [{"role": "system", "content": sys_p}, *messages],
                        temperature=0.1,
                        max_tokens=max_tok,
                        max_retries=0,
                        **ocr_extra_kwargs,
                    )
                else:
                    call_coro = client.complete(
                        "",
                        system_prompt=sys_p,
                        history=messages,
                        temperature=0.1,
                        max_tokens=max_tok,
                        max_retries=0,
                        **ocr_extra_kwargs,
                    )
                raw = await asyncio.wait_for(
                    call_coro,
                    timeout=timeout_sec,
                )
            text = str(raw or "").strip()
            if usable_ocr(text, model_name):
                return text, model_name
            return "", "blank"
        except (TimeoutError, asyncio.TimeoutError) as exc:
            err_desc = f"{type(exc).__name__}: {exc}" if str(exc) else type(exc).__name__
            logger.warning(
                "Scanned-page VLM bridge (%s, model=%s, attempt=%d) failed: %s",
                source_tag,
                model_name,
                attempt_idx + 1,
                err_desc,
            )
            if attempt_idx == 0 and timeout_sec >= 12.0:
                continue
        except Exception as exc:  # noqa: BLE001
            err_desc = f"{type(exc).__name__}: {exc}" if str(exc) else type(exc).__name__
            logger.warning(
                "Scanned-page VLM bridge (%s, model=%s) failed: %s",
                source_tag,
                model_name,
                err_desc,
            )
            break
    return "", "temporary_failure"


def stop_loss_message(filename: str, *, language: str = "en") -> str:
    zh = str(language or "en").lower().startswith("zh")
    label = filename or "this PDF"
    if zh:
        return (
            f"《{label}》是纯扫描件 PDF（无内置文字层），且当前环境既未检测到可用的本地 OCR（RapidOCR / Tesseract），"
            "也未配置可用的视觉大模型（VLM）。已执行单页止损探测（scanned_pdf_no_text_layer=true），"
            "请勿继续循环读取其他页面。请直接告知用户：建议在「设置 → 文档解析 → 图片描述模型」配置支持视觉的模型，"
            "或在阅读器中触发后台 OCR 解析后再提问。"
        )
    return (
        f"'{label}' is a scanned/image-only PDF without an extractable text layer, and neither local OCR "
        "(RapidOCR / Tesseract) nor a vision-capable model (VLM) succeeded. Stop-loss triggered after 1 probe "
        "(scanned_pdf_no_text_layer=true, no_further_page_reads=true): do NOT call page-reading tools again on this "
        "file in this turn. Explain this clearly to the user and suggest configuring a vision model under "
        "Settings -> Document Parsing -> Image Description Model or running background OCR."
    )


def _record_stop_loss(state: dict[str, Any] | None, key: str) -> None:
    if not isinstance(state, dict) or not key:
        return
    probed = state.setdefault("scanned_no_text_probed", set())
    if isinstance(probed, set):
        if len(probed) >= 64:
            probed.clear()
        probed.add(key)


def _has_stop_loss(state: dict[str, Any] | None, key: str) -> bool:
    if not isinstance(state, dict) or not key:
        return False
    probed = state.get("scanned_no_text_probed")
    return isinstance(probed, set) and key in probed


async def _recognize_single_page(
    pdf_path: Path,
    locator: int,
    *,
    language: str = "en",
    timeout_sec: float = 45.0,
    allow_vlm: bool = True,
) -> tuple[str, str]:
    """Render 1 PDF page and run Level 1 (local OCR) -> Level 2 (adaptive VLM)."""
    try:
        from deeptutor.reading.vision_ocr import render_pdf_page_png
    except ImportError:
        return "", "undecodable"

    try:
        png_bytes = await asyncio.to_thread(render_pdf_page_png, pdf_path, locator, dpi=125)
    except Exception as exc:  # noqa: BLE001
        logger.debug("Render page %s failed (%s): %s", locator, type(exc).__name__, exc)
        return "", "undecodable"
    if not png_bytes:
        return "", "undecodable"

    text, eng = await asyncio.to_thread(_try_local_ocr_sync, png_bytes, language=language)
    if text:
        return text, eng

    if not allow_vlm:
        return "", "budget_exhausted" if eng == "engine_unavailable" else eng
    vlm_text, vlm_model = await _try_adaptive_vlm_page(
        png_bytes,
        language=language,
        timeout_sec=timeout_sec,
    )
    if vlm_text:
        return vlm_text, f"vlm:{vlm_model}"

    if vlm_model == "engine_unavailable":
        return "", eng or "temporary_failure"
    return "", vlm_model or "temporary_failure"


async def _probe_missing_page(
    path,
    locator,
    *,
    identity,
    revision,
    state,
    key,
    language,
    deadline,
    per_page_timeout,
    failures,
    event_sink,
    allow_vlm=True,
):
    """Called only AFTER cache lookup, including after a sibling stops probing."""
    page_key = (identity, revision, locator)
    prior = state.setdefault("scanned_page_failures", {}) if isinstance(state, dict) else {}
    if _has_stop_loss(state, key):
        failures[locator] = "engine_unavailable"
        return "", ""
    if page_key in prior:
        failures[locator] = prior[page_key]
        return "", ""
    remaining = deadline - time.monotonic()
    if remaining < 5.0 or per_page_timeout <= 0:
        failures[locator] = "budget_exhausted"
        return "", ""
    await _emit_bridge_progress(
        event_sink,
        f"正在识别扫描页第 {locator} 页…"
        if language.lower().startswith("zh")
        else f"Running OCR on scanned page {locator}…",
    )
    timeout = min(float(per_page_timeout), remaining)
    try:
        text, result = await asyncio.wait_for(
            _recognize_single_page(
                path,
                locator,
                language=language,
                timeout_sec=timeout,
                **({} if allow_vlm else {"allow_vlm": False}),
            ),
            timeout=timeout,
        )
    except TimeoutError:
        text, result = "", "budget_exhausted" if timeout == remaining else "temporary_failure"
    except Exception:
        text, result = "", "temporary_failure"
    if text:
        if usable_ocr(text, result):
            return text, result
        failures[locator] = "invalid_ocr"
        return "", ""
    reason = result or "temporary_failure"
    failures[locator] = reason
    if reason == "engine_unavailable":
        _record_stop_loss(state, key)
    elif reason != "budget_exhausted" and len(prior) < 128:
        prior[page_key] = reason
    return "", ""


def _bridge_result(recovered, engine, failures, stopped_before, filename, language):
    unavailable = "engine_unavailable" in failures.values()
    return ScannedBridgeResult(
        recovered_pages=recovered,
        engine=engine,
        page_failures=failures,
        scanned_pdf_no_text_layer=bool(failures) and not recovered,
        no_further_page_reads=unavailable,
        stop_loss_triggered=unavailable,
        stop_loss_short_circuit=unavailable and stopped_before,
        message=stop_loss_message(filename, language=language)
        if unavailable
        else (
            (
                "本次未能识别指定页，可查看其他页面。"
                if language.lower().startswith("zh")
                else "No text recovered on the requested page. Other pages may still be readable."
            )
            if failures and not recovered
            else ""
        ),
    )


async def bridge_scanned_reading_pages(
    store: Any,
    material_id: str,
    locators: list[int],
    *,
    language: str = "en",
    binding_state: dict[str, Any] | None = None,
    max_pages: int = 4,
    per_page_timeout_sec: float = 45.0,
    max_total_seconds: float = 65.0,
    event_sink: Any | None = None,
    allow_vlm: bool = True,
) -> ScannedBridgeResult:
    """On-demand OCR/VLM bridge for empty/scanned pages in ``ReadingStore``."""
    try:
        manifest = await asyncio.to_thread(store.manifest, material_id)
        raw_pdf = store.render_path(material_id)
    except Exception:
        return ScannedBridgeResult()

    filename = getattr(manifest, "filename", "") or material_id
    state_key = f"reading:{material_id}:{manifest.revision}"
    stopped_before = _has_stop_loss(binding_state, state_key)
    failures: dict[int, str] = {}

    if raw_pdf is None or not raw_pdf.is_file() or raw_pdf.suffix.lower() != ".pdf":
        return ScannedBridgeResult()

    from .page_snapshots import capture_ocr_base
    from .vision_ocr import _cache_for_store, _commit_page_markdown

    targets = dict.fromkeys(int(loc) for loc in locators if 1 <= int(loc) <= manifest.unit_count)
    candidates: dict[int, str] = {}

    recovered: dict[int, str] = {}
    engine_used = "none"

    try:
        cache = await asyncio.to_thread(_cache_for_store, store)
    except Exception:
        cache = None
    deadline = time.monotonic() + max(0.0, float(max_total_seconds))
    remaining = max(0, max_pages)
    for loc in targets:
        base = await asyncio.to_thread(capture_ocr_base, store, material_id, loc)
        if not base.candidate:
            continue
        if not remaining:
            failures[loc] = "budget_exhausted"
            continue
        remaining -= 1
        source_hash = base.source_hash or material_id
        # Check SQLite VisionOcrCache before running OCR/VLM
        cached_md = ""
        if cache is not None:
            try:
                hit = await asyncio.to_thread(
                    cache.get,
                    content_id=material_id,
                    page_no=loc,
                    bbox_key="full",
                    page_hash=source_hash,
                )
                if hit and usable_ocr(hit["ocr_markdown"], hit["model_used"]):
                    cached_md = str(hit["ocr_markdown"]).strip()
                    eng = str(hit.get("model_used") or "vision_ocr_cache")
            except Exception:
                cached_md = ""

        text = cached_md
        if not text:
            text, eng = await _probe_missing_page(
                raw_pdf,
                loc,
                identity=material_id,
                revision=base.revision,
                state=binding_state,
                key=f"reading:{material_id}:{base.revision}",
                language=language,
                deadline=deadline,
                per_page_timeout=per_page_timeout_sec,
                failures=failures,
                event_sink=event_sink,
                allow_vlm=allow_vlm,
            )
        if not text:
            continue

        try:
            commit = await asyncio.to_thread(_commit_page_markdown, store, material_id, base, text)
        except Exception:
            logger.debug("Commit OCR p.%s failed", loc, exc_info=True)
            commit = {"applied": False, "reason": "commit_failed"}
        if not commit["applied"]:
            failures[loc] = commit["reason"]
            candidates[loc] = text
            continue
        engine_used = eng
        recovered[loc] = text
        if cache is not None and not cached_md:
            try:
                await asyncio.to_thread(
                    cache.put,
                    content_id=material_id,
                    page_no=loc,
                    bbox_key="full",
                    page_hash=source_hash,
                    ocr_markdown=text,
                    model_used=eng,
                )
            except Exception:
                pass

    result = _bridge_result(recovered, engine_used, failures, stopped_before, filename, language)
    result.candidates = candidates
    return result


async def bridge_scanned_kb_pages(
    pdf_path: Path,
    source_digest: str,
    cache_root: Path | None,
    page_numbers: list[int],
    *,
    language: str = "en",
    state_key: str = "",
    stop_loss_state: dict[str, Any] | None = None,
    max_pages: int = 4,
    is_pdf: bool = False,
    per_page_timeout_sec: float = 45.0,
    max_total_seconds: float = 65.0,
    event_sink: Any | None = None,
    revision: int | None = None,
    allow_vlm: bool = True,
) -> ScannedBridgeResult:
    """On-demand OCR/VLM bridge for empty/scanned KB PDF pages."""
    filename = pdf_path.name if pdf_path else "document.pdf"
    key = state_key or f"kb:{source_digest or filename}"
    stopped_before = _has_stop_loss(stop_loss_state, key)
    failures: dict[int, str] = {}

    if not pdf_path or not pdf_path.is_file() or (not is_pdf and pdf_path.suffix.lower() != ".pdf"):
        return ScannedBridgeResult()

    targets = list(dict.fromkeys(int(p) for p in page_numbers if int(p) >= 1))[: max(0, max_pages)]
    if not targets:
        return ScannedBridgeResult()

    try:
        from deeptutor.reading.vision_ocr import VisionOcrCache, lookup_cached_page_ocr
    except ImportError:
        lookup_cached_page_ocr = None  # type: ignore[assignment]
        VisionOcrCache = None  # type: ignore[assignment,misc]

    cache = None
    if cache_root is not None and VisionOcrCache is not None:
        try:
            cache = await asyncio.to_thread(
                lambda: VisionOcrCache(Path(cache_root) / "ai_artifact_cache.sqlite3")
            )
        except Exception:
            cache = None

    recovered: dict[int, str] = {}
    engine_used = "none"
    deadline = time.monotonic() + max(0.0, float(max_total_seconds))

    for pno in targets:
        if lookup_cached_page_ocr is not None and cache_root is not None and source_digest:
            try:
                hit = await asyncio.to_thread(
                    lookup_cached_page_ocr, cache_root, source_digest, pno
                )
                if hit and hit.get("ocr_markdown"):
                    recovered[pno] = str(hit["ocr_markdown"]).strip()
                    engine_used = str(hit.get("model_used") or "vision_ocr_cache")
                    continue
            except Exception:
                pass

        text, eng = await _probe_missing_page(
            pdf_path,
            pno,
            identity=source_digest or key,
            revision=revision,
            state=stop_loss_state,
            key=key,
            language=language,
            deadline=deadline,
            per_page_timeout=per_page_timeout_sec,
            failures=failures,
            event_sink=event_sink,
            allow_vlm=allow_vlm,
        )
        if not text:
            continue

        engine_used = eng
        recovered[pno] = text
        if cache is not None and source_digest:
            try:
                await asyncio.to_thread(
                    cache.put,
                    content_id=source_digest,
                    page_no=pno,
                    bbox_key="full",
                    page_hash=source_digest,
                    ocr_markdown=text,
                    model_used=eng,
                )
            except Exception:
                pass

    return _bridge_result(recovered, engine_used, failures, stopped_before, filename, language)


__all__ = [
    "ScannedBridgeResult",
    "bridge_scanned_kb_pages",
    "bridge_scanned_reading_pages",
    "stop_loss_message",
]
