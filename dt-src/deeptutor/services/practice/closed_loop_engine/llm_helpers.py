"""Shared LLM JSON helpers, blind-solver verification, excerpt loaders & generative grading."""

from __future__ import annotations

from contextlib import closing
import hashlib
import json
import logging
import math
import re
import sqlite3
import time
from typing import Any
import uuid

from deeptutor.learning.pending import (
    _STEM_SUBJECT_IDS,
    derive_subject_id,
    is_chem_subject,
)
from deeptutor.services.file_io import atomic_write_json
from deeptutor.services.model_router.task_calls import TaskKind, task_call

from .pedagogy import (
    _OPTION_KEYS,
    RubricUnavailableError,
    logger,
)


def _shuffle_four_options(
    options_list: list[str],
    correct_index: int,
    seed_key: str,
) -> tuple[dict[str, str], str]:
    """Deterministically permute 4 option texts so correct_answer is evenly distributed across A/B/C/D."""
    padded = list(options_list[:4])
    while len(padded) < 4:
        padded.append(f"Option {len(padded) + 1}")
    correct_index = max(0, min(3, int(correct_index)))

    indices = [0, 1, 2, 3]
    digest = hashlib.sha256(seed_key.encode("utf-8")).digest()
    for i in range(3, 0, -1):
        j = digest[i] % (i + 1)
        indices[i], indices[j] = indices[j], indices[i]

    mapped: dict[str, str] = {}
    correct_letter = "A"
    for pos, src_idx in enumerate(indices):
        letter = _OPTION_KEYS[pos]
        mapped[letter] = padded[src_idx]
        if src_idx == correct_index:
            correct_letter = letter
    return mapped, correct_letter


def _extract_json_object(raw: str) -> dict[str, Any] | None:
    from deeptutor.utils.latex.json_escape import sanitize_latex_json_escapes

    text = (raw or "").strip()
    if not text:
        return None
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, flags=re.DOTALL)
    if fenced:
        text = fenced.group(1)
    else:
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end > start:
            text = text[start : end + 1]
    try:
        parsed = json.loads(sanitize_latex_json_escapes(text))
        return parsed if isinstance(parsed, dict) else None
    except ValueError:
        return None


_LOCAL_VISION_BINDINGS = frozenset(
    {"llama_cpp", "ollama", "lm_studio", "vllm", "lemonade", "ovms"}
)


def _is_loopback_or_local_vision_config(cfg: Any) -> bool:
    if cfg is None:
        return False
    binding = str(getattr(cfg, "binding", "") or "").strip().lower()
    provider_mode = str(getattr(cfg, "provider_mode", "") or "").strip().lower()
    if provider_mode == "local" or binding in _LOCAL_VISION_BINDINGS:
        return True
    url = str(getattr(cfg, "effective_url", None) or getattr(cfg, "base_url", None) or "").strip().lower()
    if not url:
        return False
    if any(host in url for host in ("127.0.0.1", "localhost", "::1")):
        return True
    try:
        from deeptutor.services.llm.utils import is_local_llm_server

        return bool(is_local_llm_server(url))
    except Exception:
        return False


def _classify_vision_tier_from_config(cfg: Any, *, engine_hint: str = "") -> tuple[str, bool]:
    if cfg is None:
        hint = str(engine_hint or "").strip().lower()
        if "llama" in hint:
            return "l1_local_llamacpp", True
        if hint in _LOCAL_VISION_BINDINGS or "ollama" in hint or "lm_studio" in hint:
            return "l2_local_ollama", True
        if hint and hint != "none":
            return "l3_cloud_byok", False
        return "l4_archived_text_fallback", False
    binding = str(getattr(cfg, "binding", "") or "").strip().lower()
    url = str(getattr(cfg, "effective_url", None) or getattr(cfg, "base_url", None) or "").strip().lower()
    is_local = _is_loopback_or_local_vision_config(cfg)
    if binding == "llama_cpp" or (is_local and ":8080" in url):
        return "l1_local_llamacpp", True
    if is_local:
        return "l2_local_ollama", True
    return "l3_cloud_byok", False


def resolve_active_vision_tier() -> tuple[str, bool]:
    """Return ``(vision_tier, is_local_vision)`` for the currently configured vision path."""
    try:
        from deeptutor.services.llm import client as llm_client_mod
        from deeptutor.services.llm import config as llm_config_mod
        from deeptutor.services.llm.vision_bridge import (
            primary_llm_supports_vision,
            resolve_vision_client,
        )

        if primary_llm_supports_vision():
            cfg = llm_config_mod.get_scoped_llm_config()
            if cfg is None:
                c = llm_client_mod.get_llm_client()
                cfg = getattr(c, "config", None) if c is not None else None
            if cfg is not None:
                return _classify_vision_tier_from_config(cfg)
            return "l3_cloud_byok", False
        v_client, source_tag = resolve_vision_client()
        if v_client is not None:
            return _classify_vision_tier_from_config(
                getattr(v_client, "config", None),
                engine_hint=source_tag,
            )
    except Exception:
        pass
    return "l4_archived_text_fallback", False


class PracticeModelError(Exception):
    def __init__(self, status: str):
        super().__init__(status)
        self.status = status


@task_call(TaskKind.PRACTICE_CLOSED_LOOP_HELPER)
async def _call_llm_json(
    system_prompt: str,
    user_prompt: str,
    timeout_sec: float = 14.0,
    image_data_url: str = "",
    temperature: float = 0.35,
    purpose: str = "slide_check",
    language: str = "zh",
    raise_on_vision_required: bool = False,
    report_failures: bool = False,
    max_output_tokens: int = 950,
) -> dict[str, Any] | None:
    import asyncio

    try:
        from deeptutor.services.llm import complete
        from deeptutor.services.llm.metrics import operation_usage_scope

        with operation_usage_scope(
            task_kind="practice_closed_loop",
            prompt_version="closed-loop-json-v1",
        ):
            if image_data_url:
                from deeptutor.services.llm import client as llm_client_mod
                from deeptutor.services.llm import config as llm_config_mod
                from deeptutor.services.llm.vision_bridge import (
                    primary_llm_supports_vision,
                    resolve_vision_client,
                    transcribe_image_with_vision_bridge,
                )

                if primary_llm_supports_vision():
                    cfg = None
                    try:
                        cfg = llm_config_mod.get_scoped_llm_config()
                        if cfg is None:
                            cli = llm_client_mod.get_llm_client()
                            cfg = getattr(cli, "config", None) if cli is not None else None
                    except Exception:
                        cfg = None
                    is_local_vision = _is_loopback_or_local_vision_config(cfg)
                    vision_timeout = min(timeout_sec, 60.0 if is_local_vision else 22.0)
                    messages = [
                        {
                            "role": "user",
                            "content": [
                                {"type": "text", "text": user_prompt},
                                {"type": "image_url", "image_url": {"url": image_data_url}},
                            ],
                        }
                    ]
                    raw = await asyncio.wait_for(
                        complete(
                            "",
                            system_prompt=system_prompt,
                            messages=messages,
                            temperature=temperature,
                            max_tokens=950,
                        ),
                        timeout=vision_timeout,
                    )
                else:
                    # R72-1.2 / R73 P0-3: Give text-only models (e.g. DeepSeek) VLM eyes via image_description_model
                    vision_purpose = (
                        purpose
                        if purpose in ("question_harvest", "scratchpad_grading", "slide_check")
                        else "slide_check"
                    )
                    is_local_vision = False
                    try:
                        v_client, _ = resolve_vision_client()
                        if v_client is not None:
                            is_local_vision = _is_loopback_or_local_vision_config(
                                getattr(v_client, "config", None)
                            )
                    except Exception:
                        is_local_vision = False
                    bridge_timeout = min(timeout_sec, 60.0 if is_local_vision else 22.0)
                    bridged = await transcribe_image_with_vision_bridge(
                        image_data_url,
                        purpose=vision_purpose,  # type: ignore[arg-type]
                        context_hint=user_prompt[:500],
                        language=language,
                        timeout_sec=bridge_timeout,
                    )
                    if not bridged.get("ok") or not bridged.get("text"):
                        if raise_on_vision_required and bridged.get("vision_required"):
                            zh = (language or "zh").lower().startswith("zh")
                            fallback_msg = (
                                "当前主模型为纯文本模型且尚未配置视觉模型（VLM），无法批改手写图片。请前往「设置 → 模型与视觉」绑定视觉模型，或移除图片后直接提交文字作答。"
                                if zh
                                else "Your active LLM is text-only and no Vision model (VLM) is configured to grade handwritten photos. Configure a vision model in Settings, or remove the image and submit text."
                            )
                            raise RubricUnavailableError(str(bridged.get("message") or fallback_msg))
                        return None
                    enriched_prompt = (
                        f"{user_prompt}\n\n"
                        f"[Visual Transcription via {bridged.get('engine', 'VLM')}]\n"
                        f"{bridged['text']}"
                    )
                    raw = await asyncio.wait_for(
                        complete(
                            enriched_prompt,
                            system_prompt=system_prompt,
                            temperature=temperature,
                            max_tokens=950,
                        ),
                        timeout=timeout_sec,
                    )
            else:
                raw = await asyncio.wait_for(
                    complete(
                        user_prompt,
                        system_prompt=system_prompt,
                        temperature=temperature,
                        max_tokens=max_output_tokens,
                    ),
                    timeout=timeout_sec,
                )
        result = _extract_json_object(str(raw or ""))
        if report_failures and not result:
            raise PracticeModelError("invalid_model_output")
        return result
    except PracticeModelError:
        raise
    except RubricUnavailableError:
        raise
    except Exception as exc:  # noqa: BLE001
        if report_failures:
            from deeptutor.services.llm.exceptions import LLMConfigError, LLMTimeoutError

            if isinstance(exc, (TimeoutError, LLMTimeoutError)):
                status = "model_timeout"
            elif isinstance(exc, LLMConfigError):
                status = "model_required"
            else:
                status = "provider_error"
            logger.info("Practice exercise model failure: %s (%s)", status, type(exc).__name__)
            raise PracticeModelError(status) from exc
        logger.debug("Closed-loop LLM JSON call fell back: %s", type(exc).__name__)
        return None


def _valid_step_report(data: Any, steps: list[str]) -> bool:
    """Require a grounded quote and the complete diagnostic payload before writing memory."""
    from ..step_verifier import has_usable_confidence, is_step_number

    if not isinstance(data, dict) or not is_step_number(data.get("broken_step_number"), len(steps)):
        return False
    if (
        data.get("all_valid", False) is not False
        or data.get("status", "error") != "error"
        or data.get("error_category") in ("unverified", "complete", "valid")
        or not has_usable_confidence(data)
    ):
        return False
    required = ("broken_step_text", "bug_tag", "diagnosis", "fix_guide")
    if not all(isinstance(data.get(key), str) and data[key].strip() for key in required):
        return False
    return data["broken_step_text"].strip() == steps[data["broken_step_number"] - 1]


async def _call_blind_solver_json(
    system_prompt: str,
    user_prompt: str,
    timeout_sec: float = 10.0,
) -> dict[str, Any] | None:
    """Independent temperature=0.0 blind solver pass (never receives proposed answer)."""
    import asyncio

    try:
        from deeptutor.services.llm import complete
        from deeptutor.services.llm.metrics import operation_usage_scope

        with operation_usage_scope(
            task_kind="practice_verification",
            prompt_version="blind-solver-v1",
        ):
            raw = await asyncio.wait_for(
                complete(
                    user_prompt,
                    system_prompt=system_prompt,
                    temperature=0.0,
                    max_tokens=360,
                ),
                timeout=timeout_sec,
            )
        return _extract_json_object(str(raw or ""))
    except Exception as exc:  # noqa: BLE001
        logger.debug("Blind solver verification skipped: %s", type(exc).__name__)
        return None


def _looks_quantitative_or_symbolic(question: str, choices: list[str]) -> bool:
    joined = f"{question} {' '.join(choices)}"
    if any(sym in joined for sym in ("$", "\\", "∫", "∑", "√", "≠", "≤", "≥", "^", "lim", "det", "rank", "P(")):
        return True
    return bool(re.search(r"\d+\s*[+\-*/=<>]\s*\d+", joined))


async def _verify_mcq_with_blind_solver(
    question: str,
    choices_list: list[str],
    proposed_idx: int,
    language: str = "zh",
    *,
    deterministic_checked: bool = False,
    verify_all_topics: bool = False,
) -> tuple[int, bool]:
    """Two-stage independent blind verification to prevent LLM math/logic hallucinations.

    Receives ONLY `{question, choices[0..3]}` without `proposed_idx`. If the
    temperature=0.0 solver independently solves the stem and selects a confident
    index `0..3`, its answer overrides any single-pass authoring mistake.
    """
    safe_idx = max(0, min(3, int(proposed_idx)))
    if len(choices_list) < 4 or (
        not verify_all_topics and not _looks_quantitative_or_symbolic(question, choices_list)
    ):
        return safe_idx, False

    # Stage 0: Fast deterministic Python numerical/calculus check (< 2ms, zero hallucination!)
    if not deterministic_checked:
        from deeptutor.services.practice.math_verifier import verify_question_answer_deterministically

        indexed_opts = {str(i): choices_list[i] for i in range(4)}
        det_key, det_ok, _ = verify_question_answer_deterministically(
            question,
            options=indexed_opts,
            proposed_answer=str(safe_idx),
        )
        if det_ok and det_key in indexed_opts:
            return int(det_key), True

    zh = language.lower().startswith("zh")
    sys_p = (
        "你是独立的零温度（temperature=0）验题求解器。请在不看任何预设答案的情况下，独立严谨推导下面这道四选一题，"
        "选出唯一正确的选项下标（0、1、2 或 3）。若题目条件自洽且答案唯一，`confident` 填 true。\n"
        '严格只输出 JSON：{"solved_index":0,"confident":true,"check_note":"1句话关键验算结果"}'
        if zh
        else "You are an independent temperature=0 blind verification solver. Solve the 4-choice question from scratch without any prior answer key and identify the single valid option index (0..3).\n"
        'Return ONLY JSON: {"solved_index":0,"confident":true,"check_note":"brief check"}'
    )
    numbered_opts = "\n".join(f"[{i}] {opt}" for i, opt in enumerate(choices_list[:4]))
    usr_p = f"题干：{question}\n候选选项：\n{numbered_opts}"

    res = await _call_blind_solver_json(sys_p, usr_p)
    if res and res.get("confident") is True:
        try:
            solved_idx = int(res.get("solved_index", -1))
            if 0 <= solved_idx < 4:
                return solved_idx, True
        except (TypeError, ValueError):
            pass
    return safe_idx, False


def _load_reading_excerpt(material_id: str, locator: int = 0, max_chars: int = 1600) -> str:
    """Load real uploaded textbook unit text when `material_id` exists in ReadingStore."""
    mid = (material_id or "").strip()
    if not mid:
        return ""
    try:
        from deeptutor.multi_user.learning_access import assert_learning_material
        from deeptutor.reading.service import render_units
        from deeptutor.reading.store import ReadingStore

        assert_learning_material(mid)
        rstore = ReadingStore()
        manifest = rstore.manifest(mid)
        if manifest.unit_count <= 0:
            return ""
        target_loc = max(1, min(manifest.unit_count, int(locator or 1)))
        rendered = render_units(rstore, mid, target_loc, max_chars=max_chars)
        return rendered.text.strip()[:max_chars]
    except Exception:  # noqa: BLE001
        return ""


def _load_reading_excerpt_with_vision(
    material_id: str,
    locator: int = 0,
    max_chars: int = 1600,
) -> tuple[str, str, bool]:
    """Load textbook unit text AND auto-attach rendered PDF page PNG if formula garbling is detected."""
    from deeptutor.services.practice.math_verifier import (
        detect_pdf_formula_corruption,
        load_pdf_page_data_url,
    )

    excerpt = _load_reading_excerpt(material_id, locator, max_chars=max_chars)
    mid = (material_id or "").strip()
    if not mid or locator <= 0:
        return excerpt, "", False

    garbled = detect_pdf_formula_corruption(excerpt)
    if garbled:
        img_url = load_pdf_page_data_url(mid, locator)
        return excerpt, img_url, True
    return excerpt, "", False


def _load_topic_source_excerpts(lstore: Any, path_id: str, max_chars: int = 2600) -> tuple[str, int]:
    """Extract real uploaded textbook/material excerpts bound to a Mastery Topic."""
    from deeptutor.multi_user.learning_access import assigned_reading_material_ids

    try:
        topic = lstore.get_topic(path_id)
    except Exception:  # noqa: BLE001
        topic = None
    if topic is None or not getattr(topic, "sources", None):
        return "", 0

    allowed_ids = assigned_reading_material_ids()
    snippets: list[str] = []
    for src in topic.sources[:5]:
        raw_kind = getattr(src, "kind", "")
        kind = str(getattr(raw_kind, "value", raw_kind) or "").strip().lower()
        sid = str(getattr(src, "source_id", "") or "").strip()
        if (
            allowed_ids is not None
            and kind in {"book", "file", "reading"}
            and sid
            and sid not in allowed_ids
        ):
            continue
        label = str(getattr(src, "label", "") or getattr(src, "id", "") or "Source").strip()
        excerpt = str(getattr(src, "excerpt", "") or "").strip()
        if not excerpt and kind in {"book", "file", "reading"}:
            excerpt = _load_reading_excerpt(sid, 1, max_chars=900)
        if excerpt:
            snippets.append(f"【教材原文锚点 · {label}】\n{excerpt[:850]}")
    if not snippets:
        return "", 0
    return "\n\n".join(snippets)[:max_chars], len(snippets)


def _compact_ocr_latex(tex: str) -> str:
    from deeptutor.utils.latex.text_safe import compact_ocr_latex

    return compact_ocr_latex(tex)


def _normalize_inline_math_text(text: str) -> str:
    """Collapse multiline `$$...$$` safely (preserving display-only envs) and compact OCR LaTeX."""
    from deeptutor.utils.latex.text_safe import collapse_display_math

    return collapse_display_math(text or "", allow_inline_demotion=True)


def _balance_math_delimiters(text: str) -> str:
    """Drop any dangling unclosed `$` or `$$` tail so truncated snippets never break KaTeX."""
    from deeptutor.utils.latex.text_safe import balance_math_delimiters

    return balance_math_delimiters(text or "")


def _clean_snippet(text: str, limit: int = 90) -> str:
    from deeptutor.utils.latex.text_safe import (
        collapse_display_math,
        sub_outside_math,
        truncate_math_safe,
    )

    cleaned = re.sub(r"```.*?```", " ", text or "", flags=re.DOTALL)
    cleaned = collapse_display_math(cleaned, allow_inline_demotion=True)
    # Strip Markdown syntax strictly OUTSIDE math spans so `>`, `*`, `[`, `]` in formulas stay intact!
    cleaned = sub_outside_math(r"[#>*`\[\]]+", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return truncate_math_safe(cleaned, limit)


def _tokenize_keywords(text: str) -> set[str]:
    lowered = (text or "").casefold()
    cjk_runs = re.findall(r"[\u4e00-\u9fff]{2,}", lowered)
    cjk_grams: set[str] = set()
    for run in cjk_runs:
        if len(run) <= 4:
            cjk_grams.add(run)
        else:
            for idx in range(len(run) - 1):
                cjk_grams.add(run[idx : idx + 2])
    latin = {tok for tok in re.findall(r"[a-z0-9_]{3,}", lowered)}
    return cjk_grams | latin


def _grade_generative_deterministic_detail(
    *,
    expected_answer: str,
    user_answer: str,
    question: str = "",
    subject_id: str = "",
    verifier_plugin: str = "",
    checker: str = "",
    language: str = "zh",
) -> tuple[bool, bool, str]:
    """Return ``(passed, deterministic_short_circuit, note)`` for generative recall."""
    from deeptutor.services.practice import answers as answers_mod
    from deeptutor.services.practice.grading import GradeResult, grade_deterministic

    actual = (user_answer or "").strip()
    expected = (expected_answer or "").strip()
    if not actual:
        return False, True, "未检测到有效作答内容。"

    sid = derive_subject_id(subject_id=subject_id, verifier_plugin=verifier_plugin)
    is_chem = is_chem_subject(sid, verifier_plugin=verifier_plugin)
    v_plugin = str(verifier_plugin or "").strip() or ("chemistry" if is_chem else "")
    is_stem = is_chem or bool(sid in _STEM_SUBJECT_IDS or v_plugin or checker)

    if expected:
        # A bare numeric recall target has no equation to preserve. Allow
        # "x = 12" as an answer to "12" only for an untyped numeric recall,
        # never for a domain checker, an equation or an arbitrary expression.
        scalar = r"[+\-]?(?:\d+(?:\.\d*)?|\.\d+)"
        labeled_scalar = (
            not is_stem
            and not question
            and re.fullmatch(scalar, expected)
            and re.fullmatch(r"[a-zA-Z]\s*=\s*" + scalar, actual)
        )
        entry_dict = {
            "question_type": "fill_in_blank",
            "answer_type": "numeric" if labeled_scalar else "",
            "options": {},
            "question": question,
            "correct_answer": expected,
            "subject_id": sid,
            "verifier_plugin": v_plugin,
            "checker": checker,
        }
        detailed_fn = getattr(answers_mod, "check_answer_detailed", None)
        det: GradeResult | None = None
        if callable(detailed_fn):
            det = detailed_fn(entry_dict, actual)
        else:
            det = grade_deterministic(
                expected,
                actual,
                question=question,
                language=language,
                allow_sympy=(not is_chem),
                subject_id=sid,
                verifier_plugin=v_plugin,
                checker=checker,
            )
            if (
                is_chem
                and det.tier == "exact"
                and det.correct is True
                and expected != actual
            ):
                det = GradeResult(False, "stem_chemistry", "chem_case_mismatch")
            if is_chem and (det.correct is None or det.feedback == "chem_case_mismatch"):
                from deeptutor.services.practice.stem_verifiers import dispatch_stem_answer

                stem_res = dispatch_stem_answer(
                    expected,
                    actual,
                    question=question,
                    subject_id=sid,
                    verifier_plugin="chemistry",
                    checker=checker,
                    language=language,
                )
                if stem_res is not None and stem_res.passed is not None:
                    det = GradeResult(
                        stem_res.passed,
                        "sympy",
                        stem_res.misconception_code or stem_res.tier,
                        details={
                            **stem_res.details,
                            "stem_tier": stem_res.tier,
                            "misconception_code": stem_res.misconception_code,
                            "zero_spoiler_hint": stem_res.zero_spoiler_hint,
                            "bridge_zh": stem_res.bridge_zh,
                        },
                    )
        if det is not None:
            det_details = det.details if isinstance(det.details, dict) else {}
            if det.correct is True:
                return True, True, f"数值/表达式与标准结果（{expected}）精确等价！"
            if det.correct is False:
                det_tier = str(det.tier or "")
                short_circuit = (
                    is_stem
                    or det_tier in {"numeric", "sympy", "math_verify"}
                    or det_tier.startswith("stem_")
                )
                hint = str(
                    det_details.get("zero_spoiler_hint")
                    or det_details.get("bridge_zh")
                    or ""
                ).strip()
                if not hint:
                    if is_chem:
                        hint = "答案尚未正确，请检查化学式、配平或反应条件。"
                    else:
                        hint = (
                            f"暂未确认作答正确，请核对参考答案：{expected or '前提条件与关键等量关系'}。"
                        )
                return False, short_circuit, hint

    return (
        False,
        False,
        f"暂未确认作答正确，请核对参考答案：{expected or '前提条件与关键等量关系'}。",
    )


def _grade_generative_sync(
    *,
    expected_answer: str,
    key_concepts: list[str],
    user_answer: str,
    question: str = "",
    subject_id: str = "",
    verifier_plugin: str = "",
    checker: str = "",
    language: str = "zh",
) -> tuple[bool, str]:
    """Accept exact/numeric/STEM equivalence; shared keywords cannot establish correctness."""
    _ = key_concepts
    passed, _decided, note = _grade_generative_deterministic_detail(
        expected_answer=expected_answer,
        user_answer=user_answer,
        question=question,
        subject_id=subject_id,
        verifier_plugin=verifier_plugin,
        checker=checker,
        language=language,
    )
    return passed, note


async def _grade_generative_async(
    *,
    question: str,
    expected_answer: str,
    key_concepts: list[str],
    user_answer: str,
    language: str = "zh",
    subject_id: str = "",
    verifier_plugin: str = "",
    checker: str = "",
) -> tuple[bool, str]:
    sync_passed, sync_decided, sync_note = _grade_generative_deterministic_detail(
        expected_answer=expected_answer,
        user_answer=user_answer,
        question=question,
        subject_id=subject_id,
        verifier_plugin=verifier_plugin,
        checker=checker,
        language=language,
    )
    if sync_passed:
        return True, sync_note
    if sync_decided:
        return False, sync_note

    zh = language.lower().startswith("zh")
    if len((user_answer or "").strip()) >= 2:
        sys_p = (
            "你是严谨的学科阅卷导师。判断学生的填空/一句话费曼回答在数学等价性或核心因果机制上是否正确。"
            '严格只输出 JSON：{"passed":true或false,"feedback":"1句话精准点评（指出对在哪或漏了哪个关键条件）"}'
            if zh
            else "Grade whether the learner's short generative/Feynman response is mathematically or causally accurate. "
            'Return ONLY JSON: {"passed":true/false,"feedback":"1 concise sentence"}'
        )
        usr_p = (
            f"题目：{question}\n参考标准答案：{expected_answer}\n"
            f"关键得分要素：{', '.join(key_concepts)}\n学生作答：{user_answer}"
        )
        llm_res = await _call_llm_json(sys_p, usr_p, timeout_sec=10.0)
        if llm_res and isinstance(llm_res.get("passed"), bool):
            fb = str(llm_res.get("feedback") or "").strip() or sync_note
            return bool(llm_res["passed"]), fb

    return False, sync_note


# ── P0: Unified Learner Blindspot Radar & Mastery <-> Practice Sync ─────────
