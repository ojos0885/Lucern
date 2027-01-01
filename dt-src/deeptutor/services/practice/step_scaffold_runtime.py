"""OATutor-style deterministic L0/L1/L2 step-scaffold runtime (Stage 1.1 Track 1A).

Zero-LLM deterministic execution over :class:`StepScaffoldProblemSpec` and
:class:`StepScaffoldSessionState`:
- Same-mother-problem 3-mode scheduling (L0 worked demo / L1 scaffolded drill /
  L2 unseen transfer + 3-state CBM).
- Dual-priority 0-Token grading: (1) ``step.checker`` overrides KC default checker;
  (2) ``answer_type == "choice"`` key-before-value lookup runs BEFORE numeric/ratio/SymPy
  parsers (``"0.5"`` != ``"1/2"``, ``"10 m/s"`` != ``"36 km/h"``, chemistry case-sensitive).
- 3-level on-demand hints (text nudge -> interactive sub-scaffold micro-blank -> worked step),
  locked during L2 / ``p5_l2_transfer``.
- Cognitive evidence logging (``append_cognitive_evidence``) + per-``step.kc_id``
  BKT-with-Forgetting + 1PL ``difficulty_b`` (``_bkt_step``).
- Hard red line: assisted attempts (including L0) NEVER trigger ``provisional_mastered``,
  NEVER increment ``verified_attempts``, and NEVER increase ``p_mastery``.

Layering contract (``.importlinter`` ``no-api-backimports``):
This module MUST NOT import ``deeptutor.api``. All returned payloads are plain dicts
conforming strictly to Stage 1.0 API DTO schemas.
"""

from __future__ import annotations

from collections.abc import Mapping
import copy
from dataclasses import dataclass
import hashlib
import html as html_lib
import json
from pathlib import Path
import random
import re
import threading
import time
from typing import Any, Literal
import uuid

from deeptutor.learning.atlas import offline_tutor_store
from deeptutor.learning.atlas._svg_sanitize import (
    sanitize_diagram_svg as _sanitize_diagram_svg_impl,
)
from deeptutor.learning.atlas.calculus_variants import exponential_remainder
from deeptutor.learning.atlas.choice_sanitizer import (
    _EXPLICIT_SPOILER_BLACKLIST_RE,
    normalize_spaced_inline_math,
    sanitize_student_choice_text,
)
from deeptutor.learning.atlas.diagnostic_templates import (
    render_diagnostic_item,
    render_worked_example_ladder,
)
from deeptutor.learning.atlas.kc_templates import KC_TEMPLATE_REGISTRY
from deeptutor.learning.atlas.loader import AtlasKcSpec, AtlasRegistry, get_atlas_registry
from deeptutor.learning.lesson_phase import (
    LessonPhaseMachine,
    discipline_from_subject,
)
from deeptutor.learning.models import (
    CbmConfidence,
    KnowledgePoint,
    LearnerMasteryOverride,
    LearningEvidence,
    LearningProgress,
    MasteryTier,
    ProblemStepSpec,
    QuizAttempt,
    StepAttemptRecord,
    StepHintLevel,
    StepScaffoldProblemSpec,
    StepScaffoldSessionState,
)
from deeptutor.learning.storage import LearningStore
from deeptutor.learning.whiteboard_compiler import normalize_chem_board_text
from deeptutor.services.practice.learner_model import (
    BKT_P_INIT,
    _bkt_step,
    compute_kc_mastery_states,
)
from deeptutor.services.practice.misconceptions import (
    get_misconception_meta,
    humanize_misconception_tag,
)
from deeptutor.services.practice.stem_verifiers import dispatch_stem_answer

_PSEUDO_CHOICE_CHECKERS = frozenset(
    {
        "choice.exact",
        "choice.exact_with_misconception",
        "check_closed_choice",
    }
)
_PSEUDO_EXACT_CHECKERS = frozenset(
    {
        "numeric.exact",
        "short.exact",
        "short.exact_with_misconception",
    }
)
_EEDI_ANNOTATION_START_RE = re.compile(
    r"\s*\[(?:Eedi|误区|干扰项?|错因|解析|TODO)\s*[:：]",
    re.IGNORECASE,
)
_CHOICE_PREFIX_RE = re.compile(r"^(?:选项|选|choice|answer|option)\s*[:：]?\s*", re.IGNORECASE)


def _annotate_scaled_visualizer_html(html: str) -> str:
    """Annotate rendered Kit v2 HTML with a non-intrusive proportional-scaling badge."""
    if not html:
        return html
    out = html
    if 'data-scaled-for-display="true"' not in out:
        if "<html " in out:
            out = out.replace("<html ", '<html data-scaled-for-display="true" ', 1)
        elif "<figure " in out:
            out = out.replace("<figure ", '<figure data-scaled-for-display="true" ', 1)
    badge = '<span class="lk-kpi" data-scaled="true">按比例示意</span>'
    if 'data-scaled="true"' not in out:
        if '<div class="lk-kpi-bar"' in out:
            idx = out.find('<div class="lk-kpi-bar"')
            gt = out.find(">", idx)
            if gt != -1:
                return out[: gt + 1] + badge + out[gt + 1 :]
        if "</section>" in out:
            return out.replace("</section>", f"</section>{badge}", 1)
        if "</body>" in out:
            return out.replace("</body>", f"{badge}</body>", 1)
        return f"{badge}{out}"
    return out


_W3C_SVG_XMLNS_RE = re.compile(
    r"""xmlns\s*=\s*(?:"http://www\.w3\.org/2000/svg"|'http://www\.w3\.org/2000/svg')""",
    re.IGNORECASE,
)


def _collect_matching_counterexample_presets(
    *,
    vis_tmpl: str = "",
    vis_scene_id: str = "",
    spec: StepScaffoldProblemSpec | None = None,
) -> dict[str, dict[str, Any]]:
    step_codes: set[str] = set()
    if spec is not None:
        for st in getattr(spec, "steps", ()) or ():
            dm = getattr(st, "distractor_misconceptions", None)
            if isinstance(dm, Mapping):
                for code in dm.values():
                    sc = str(code or "").strip()
                    if sc:
                        step_codes.add(sc)
    if not vis_tmpl and not vis_scene_id and not step_codes:
        return {}
    try:
        from deeptutor.learning.atlas.kit_v2.counterexamples import list_counterexample_presets

        matched: dict[str, dict[str, Any]] = {}
        for preset in list_counterexample_presets():
            code = str(preset.get("misconception_code") or "").strip()
            if not code:
                continue
            p_scene = str(preset.get("scene_id") or "").strip()
            p_tmpl = str(preset.get("template_id") or "").strip()
            if (
                (vis_scene_id and p_scene == vis_scene_id)
                or (vis_tmpl and p_tmpl == vis_tmpl)
                or (code in step_codes)
            ):
                item = dict(preset)
                item["mutates_mastery"] = False
                matched[code] = item
        return matched
    except Exception:  # noqa: BLE001
        return {}


def _embed_counterexample_presets_html(
    html_str: str,
    presets_by_code: Mapping[str, Any],
) -> str:
    if not html_str or not presets_by_code:
        return html_str
    try:
        raw_json = json.dumps(presets_by_code, ensure_ascii=False, separators=(",", ":"))
        raw_json = raw_json.replace("$", "")
        raw_json = re.sub(r"https?://", "", raw_json, flags=re.IGNORECASE)
        attr_val = html_lib.escape(raw_json, quote=True)
        attr = f' data-counterexample-presets="{attr_val}"'
        candidate = html_str
        if 'data-counterexample-presets="' not in candidate:
            if "<main " in candidate:
                candidate = candidate.replace("<main ", f"<main{attr} ", 1)
            elif "<main>" in candidate:
                candidate = candidate.replace("<main>", f"<main{attr}>", 1)
            elif "<html " in candidate:
                candidate = candidate.replace("<html ", f"<html{attr} ", 1)
            elif "<figure " in candidate:
                candidate = candidate.replace("<figure ", f"<figure{attr} ", 1)
            else:
                return html_str
        if len(candidate.encode("utf-8")) < 65_536 and _passes_step_html_guard(candidate):
            return candidate
    except Exception:  # noqa: BLE001
        return html_str
    return html_str


def _passes_step_html_guard(html: Any) -> bool:
    return (
        isinstance(html, str)
        and bool(html.strip())
        and "$" not in html
        and not re.search(r"https?://", _W3C_SVG_XMLNS_RE.sub("", html), re.IGNORECASE)
    )


def _clamp_geom_overrides(
    scene: Mapping[str, Any] | None,
    overrides: Mapping[str, Any] | None,
) -> tuple[dict[str, Any] | None, bool, set[str]]:
    """Clamp numeric overrides against ``scene['params']`` and report whether scaling occurred."""
    param_specs = scene.get("params") if isinstance(scene, Mapping) else None
    if not isinstance(param_specs, list):
        return (dict(overrides) if overrides else None), False, set()
    by_name: dict[str, Mapping[str, Any]] = {
        str(p.get("name")): p for p in param_specs if isinstance(p, Mapping) and p.get("name")
    }
    scene_param_names = set(by_name.keys())
    if not overrides:
        return None, False, scene_param_names
    clamped: dict[str, Any] = {}
    was_scaled = False
    for k, v in overrides.items():
        spec = by_name.get(str(k))
        if spec is None:
            clamped[str(k)] = v
            continue
        kind = spec.get("kind")
        if kind in {"float", "int"} and isinstance(v, (int, float)) and not isinstance(v, bool):
            val = float(v)
            lo = spec.get("min")
            hi = spec.get("max")
            if isinstance(lo, (int, float)) and not isinstance(lo, bool) and val < float(lo):
                val = float(lo)
                was_scaled = True
            if isinstance(hi, (int, float)) and not isinstance(hi, bool) and val > float(hi):
                val = float(hi)
                was_scaled = True
            clamped[str(k)] = int(round(val)) if kind == "int" else val
        else:
            clamped[str(k)] = v
    return clamped, was_scaled, scene_param_names


def _format_step_display_text(text: str | None, *, is_chem: bool) -> str:
    norm = normalize_spaced_inline_math(text)
    if is_chem and norm:
        return normalize_chem_board_text(norm)
    return norm


def _worked_scientific_number(value: str) -> str:
    """Format only a complete numeric response; algebraic e can mean Euler's number."""
    match = re.fullmatch(r"([+-]?(?:\d+(?:\.\d*)?|\.\d+))[eE]([+-]?\d{1,4})", value)
    if not match:
        return ""
    return rf"${match[1]}\times 10^{{{int(match[2])}}}$"


def _same_worked_text(text: str, answer: str) -> bool:
    """A terminal Chinese full stop alone does not make another explanation."""
    return bool(answer) and text.strip().removesuffix("。") == answer.strip().removesuffix("。")


def _format_step_options_display(
    options: list[str] | dict[str, str],
    *,
    is_chem: bool,
) -> list[str] | dict[str, str]:
    if not is_chem:
        return options
    if isinstance(options, dict):
        return {str(k): _format_step_display_text(str(v), is_chem=True) for k, v in options.items()}
    if isinstance(options, list):
        return [_format_step_display_text(str(v), is_chem=True) for v in options]
    return options


def _render_step_visualizer(
    kc: AtlasKcSpec | None,
    spec: StepScaffoldProblemSpec | None = None,
    *,
    kc_id: str | None = None,
) -> tuple[str, dict[str, Any]]:
    """Render ``lucern_geom_v1`` or Kit v2 visualizer HTML for a step-scaffold session."""
    binding = (kc.visualizer_binding or {}) if kc else {}
    vis_engine = str(binding.get("engine") or "").strip()
    opt_engine = str(binding.get("optional_upgrade_engine") or "").strip()
    vis_tmpl = str(binding.get("template_id") or "").strip()
    vis_scene_id = str(binding.get("scene_id") or "").strip()
    meta: dict[str, Any] = {"scaled_for_display": False, "scaled_notice_zh": ""}
    raw_overrides = getattr(spec, "lab_param_overrides", None) if spec is not None else None
    resolved_kc_id = (
        kc_id
        or (kc.atlas_kc_id if kc is not None else None)
        or (getattr(spec, "atlas_kc_id", None) if spec is not None else None)
    )
    matched_presets = _collect_matching_counterexample_presets(
        vis_tmpl=vis_tmpl,
        vis_scene_id=vis_scene_id,
        spec=spec,
    )

    if (vis_engine == "lucern_geom_v1" or opt_engine == "lucern_geom_v1") and vis_scene_id:
        try:
            from deeptutor.learning.atlas.html_templates import (
                has_geom_scene,
                render_geom_scene_by_id,
            )

            if has_geom_scene(vis_scene_id):
                binding_defaults = binding.get("default_params")
                merged_raw_overrides: dict[str, Any] = (
                    dict(binding_defaults) if isinstance(binding_defaults, Mapping) else {}
                )
                if isinstance(raw_overrides, Mapping):
                    merged_raw_overrides.update(dict(raw_overrides))
                elif hasattr(raw_overrides, "items"):
                    merged_raw_overrides.update(dict(raw_overrides))
                geom_overrides: dict[str, Any] | None = merged_raw_overrides or None
                geom_scaled = False
                skip_for_kit_override = False
                if geom_overrides:
                    scene = None
                    try:
                        from deeptutor.learning.atlas.kit_v2.scene_store import get_geom_scene

                        scene = get_geom_scene(vis_scene_id)
                    except Exception:  # noqa: BLE001
                        scene = None
                    if isinstance(scene, Mapping):
                        clamped_geom, geom_scaled, scene_param_names = _clamp_geom_overrides(
                            scene, geom_overrides
                        )
                        if vis_engine == "html_kit_v2" and vis_tmpl and scene_param_names:
                            try:
                                from deeptutor.learning.atlas.kit_v2.param_schemas import (
                                    PARAM_SCHEMAS,
                                )

                                kit_keys = set(PARAM_SCHEMAS.get(vis_tmpl, {}).keys())
                                override_keys = set(
                                    dict(raw_overrides).keys()
                                    if isinstance(raw_overrides, Mapping)
                                    else []
                                )
                                if not (override_keys & scene_param_names) and (
                                    override_keys & kit_keys
                                ):
                                    skip_for_kit_override = True
                            except Exception:  # noqa: BLE001
                                pass
                        geom_overrides = clamped_geom

                if not skip_for_kit_override:
                    geom_html = render_geom_scene_by_id(
                        vis_scene_id,
                        overrides=geom_overrides,
                        kc_id=resolved_kc_id,
                    )
                    if _passes_step_html_guard(geom_html):
                        if geom_scaled or 'data-scaled-for-display="true"' in geom_html:
                            geom_html = _annotate_scaled_visualizer_html(geom_html)
                            meta = {
                                "scaled_for_display": True,
                                "scaled_notice_zh": "按比例示意",
                            }
                        geom_html = _embed_counterexample_presets_html(geom_html, matched_presets)
                        return geom_html, meta
        except Exception:  # noqa: BLE001
            if vis_engine != "html_kit_v2":
                return "", {"scaled_for_display": False, "scaled_notice_zh": ""}

    if vis_engine != "html_kit_v2" or not vis_tmpl:
        return "", meta
    try:
        from deeptutor.learning.atlas.html_templates import (
            TEMPLATE_BUILDERS,
            render_visualizer_template,
        )
        from deeptutor.learning.atlas.kit_v2.param_schemas import (
            clamp_and_validate_params,
        )

        if vis_tmpl not in TEMPLATE_BUILDERS:
            return "", meta
        raw_default = binding.get("default_params")
        default_params = (
            raw_default
            if isinstance(raw_default, dict)
            else (dict(raw_default) if hasattr(raw_default, "items") else None)
        )
        problem_overrides = raw_overrides or None
        if vis_tmpl == "phys_circuit_ohm_v1" and default_params and not problem_overrides:
            from deeptutor.learning.atlas.kit_v2.subjects.h_phys_meters import legacy_circuit_lesson

            vis_tmpl, default_params = legacy_circuit_lesson(
                str(resolved_kc_id or ""), default_params
            )
        merged_params, was_scaled = clamp_and_validate_params(
            vis_tmpl,
            None,
            kc_params=default_params,
            problem_overrides=problem_overrides,
        )
        candidate_html = render_visualizer_template(
            vis_tmpl,
            merged_params,
            kc_id=resolved_kc_id,
        )
        if _passes_step_html_guard(candidate_html):
            if was_scaled:
                candidate_html = _annotate_scaled_visualizer_html(candidate_html)
                meta = {"scaled_for_display": True, "scaled_notice_zh": "按比例示意"}
            candidate_html = _embed_counterexample_presets_html(candidate_html, matched_presets)
            return candidate_html, meta
    except Exception:  # noqa: BLE001
        return "", {"scaled_for_display": False, "scaled_notice_zh": ""}
    return "", meta


class HintForbiddenInIndependentModeError(ValueError):
    """Raised when a learner requests a hint during L2 / P5 independent transfer."""


class StrictLockActiveError(PermissionError):
    """Raised when worked-example reveal is requested under strict_lock."""

    def __init__(
        self,
        message_zh: str = "严格锁定模式已开启，暂不支持直接查看完整示范。",
        *,
        requires_pin: bool = False,
    ) -> None:
        super().__init__(message_zh)
        self.error_code = "STRICT_LOCK_ACTIVE"
        self.message_zh = message_zh
        self.requires_pin = bool(requires_pin)


@dataclass(frozen=True)
class _StepGradeResult:
    is_correct: bool
    misconception_code: str
    grading_tier: str
    chosen_key: str = ""


def _strip_eedi_annotations(text: str) -> str:
    raw = str(text or "")
    if not raw:
        return ""
    out: list[str] = []
    pos = 0
    n = len(raw)
    while pos < n:
        match = _EEDI_ANNOTATION_START_RE.search(raw, pos)
        if match is None:
            out.append(raw[pos:])
            break
        out.append(raw[pos : match.start()])
        depth = 1
        idx = match.end()
        while idx < n and depth > 0:
            if raw[idx] == "[":
                depth += 1
            elif raw[idx] == "]":
                depth -= 1
            idx += 1
        if depth == 0:
            pos = idx
        else:
            out.append(raw[match.start() : match.end()])
            pos = match.end()
    return re.sub(r"[ \t]{2,}", " ", "".join(out)).strip()


def _clean_prose_text(text: str) -> str:
    return normalize_spaced_inline_math(_strip_eedi_annotations(text))


_CHOICE_MATH_PAREN_RE = re.compile(r"\(([^()\n]+)\)")
_CHOICE_MATH_INNER_RE = re.compile(r"[-+0-9A-Za-z\\^_{}|,.;:=<>*/·∞πθλμσ√α-ωΑ-ΩΔΣΦΠ°′\s]+")
_CHOICE_MATH_WORDS: frozenset[str] = frozenset(
    {
        "infty",
        "sin",
        "cos",
        "tan",
        "cot",
        "sec",
        "csc",
        "log",
        "ln",
        "exp",
        "det",
        "rank",
        "mod",
        "lim",
        "min",
        "max",
        "sup",
        "inf",
        "text",
        "mathrm",
        "mathbb",
    }
)


def _sanitize_choice_option_text(raw: str, lang: str = "zh") -> str:
    """Sanitize choice text while preserving valid half-width math parens (e.g. `(√2/4)`, `(ρ·N_A)`)."""
    text = str(raw or "")
    if not text or "(" not in text:
        return sanitize_student_choice_text(text, lang=lang)

    protected: list[tuple[str, str]] = []

    def _mask(match: re.Match[str]) -> str:
        inner = match.group(1)
        s = inner.strip()
        if not s:
            return match.group(0)
        if re.search(r"[\u4e00-\u9fff]", s):
            return match.group(0)
        if _EXPLICIT_SPOILER_BLACKLIST_RE.search(s):
            return match.group(0)
        if not _CHOICE_MATH_INNER_RE.fullmatch(s):
            return match.group(0)
        words = re.findall(r"[A-Za-z]{3,}", s)
        prose_words = [w for w in words if w.lower() not in _CHOICE_MATH_WORDS]
        if prose_words:
            return match.group(0)
        token = f"DTPAREN{len(protected)}TOKEN"
        protected.append((token, match.group(0)))
        return token

    masked = _CHOICE_MATH_PAREN_RE.sub(_mask, text)
    cleaned = sanitize_student_choice_text(masked, lang=lang)
    for token, original in protected:
        cleaned = cleaned.replace(token, original)
    return cleaned


def _sanitize_diagram_svg(raw_svg: str) -> str:
    return _sanitize_diagram_svg_impl(raw_svg)


def _cognition_grading_tier(raw_tier: str, answer_type: str) -> str:
    lower = str(raw_tier or "").strip().lower()
    if "sympy" in lower or (
        answer_type in {"symbolic", "equation"} and lower.startswith("stem_math")
    ):
        return "sympy"
    return "deterministic"


def _compute_cbm_quadrant(confidence: CbmConfidence | None, is_correct: bool) -> str:
    if confidence is None:
        return ""
    if confidence == "certain" and not is_correct:
        return "hypercorrection_trap"
    if confidence == "guess" and is_correct:
        return "lucky_guess"
    return "calibrated_hit" if is_correct else "calibrated_miss"


def _is_chemistry_context(subject_id: str, verifier_plugin: str) -> bool:
    sid = str(subject_id or "").strip().lower()
    vp = str(verifier_plugin or "").strip().lower()
    return sid in {"j_chem", "h_chem"} or "chem" in vp


def _normalize_choice_options(
    options: list[str] | dict[str, str],
    expected_answer: str,
    distractor_misconceptions: dict[str, str],
) -> dict[str, str]:
    if isinstance(options, dict) and options:
        return {
            str(k).strip().upper(): _sanitize_choice_option_text(str(v).strip())
            for k, v in options.items()
            if str(k).strip()
        }
    if isinstance(options, list) and options:
        return {
            chr(65 + idx): _sanitize_choice_option_text(str(v).strip())
            for idx, v in enumerate(options)
        }
    synthesized: list[str] = []
    if expected_answer:
        clean_exp = _sanitize_choice_option_text(expected_answer)
        if clean_exp:
            synthesized.append(clean_exp)
    for d_key in distractor_misconceptions:
        clean_d = _sanitize_choice_option_text(d_key)
        if clean_d and clean_d not in synthesized:
            synthesized.append(clean_d)
    return {chr(65 + idx): text for idx, text in enumerate(synthesized)}


def _resolve_choice_selection(
    raw_answer: str,
    norm_opts: dict[str, str],
    *,
    is_chem: bool,
) -> tuple[str | None, str]:
    """Key-before-value choice selection preserving chemistry case and exact literal values."""
    raw_s = _sanitize_choice_option_text(str(raw_answer or "").strip())
    stripped_prefix = _CHOICE_PREFIX_RE.sub("", raw_s).strip()

    # Stage 1: Option key match FIRST (case-insensitive letter / key)
    for cand in (raw_s, stripped_prefix):
        key_cand = cand.strip().rstrip(".。").upper()
        if key_cand and key_cand in norm_opts:
            return key_cand, norm_opts[key_cand]

    # Stage 2: Exact case-sensitive option body match (or outer-$ stripped exact match)
    raw_no_dollar = raw_s.strip("$ ")
    for k, body in norm_opts.items():
        if raw_s == body or (raw_no_dollar and raw_no_dollar == body.strip("$ ")):
            return k, body

    # Stage 2B: For chemistry, accept serve-time normalized option body equivalence
    if is_chem:
        raw_chem_norm = normalize_chem_board_text(raw_s).strip("$ ")
        for k, body in norm_opts.items():
            body_chem_norm = normalize_chem_board_text(body).strip("$ ")
            if raw_chem_norm and raw_chem_norm == body_chem_norm:
                return k, body

    # Stage 3: Safe case-insensitive body match ONLY when non-chemistry & collision-free
    if not is_chem and norm_opts:
        folded_bodies = [b.strip("$ ").casefold() for b in norm_opts.values()]
        if len(folded_bodies) == len(set(folded_bodies)):
            target_cf = raw_no_dollar.casefold()
            for k, body in norm_opts.items():
                if target_cf and target_cf == body.strip("$ ").casefold():
                    return k, body

    return None, raw_s


_LATEX_MATRIX_ENV_RE = re.compile(
    r"\\begin\{(?P<env>(?:b|p|v|B|V|small)?matrix)\}(?P<body>[\s\S]*?)\\end\{(?P=env)\}",
    re.IGNORECASE,
)
_FORMULA_LABEL_LHS_RE = re.compile(
    r"^[\u4e00-\u9fffA-Za-zΑ-Ωα-ω0-9₀-₉_'′\s,.:：()\[\]|\\{}\^+*/<>≤≥≠\-]+$"
)
_VALUE_OPERATION_RE = re.compile(
    r"\\(?:times|cdot|div|pm|mp|sum|int|prod)(?![a-zA-Z])"
    r"|(?<![a-zA-Z])(?:[dt]?frac|sqrt|(?:arc)?(?:sin|cos|tan)h?|ln|lg|log|exp)(?![a-zA-Z])"
)


def _strip_outer_math_delims(raw: str) -> str:
    text = str(raw or "").strip()
    for prefix, suffix in (("$$", "$$"), ("$", "$"), ("\\(", "\\)"), ("\\[", "\\]")):
        if (
            text.startswith(prefix)
            and text.endswith(suffix)
            and len(text) >= len(prefix) + len(suffix)
        ):
            return text[len(prefix) : len(text) - len(suffix)].strip()
    return text


def _split_safe_formula_prefix(raw: str, *, value_prompt: str | None = None) -> tuple[str, str]:
    """Extract ``(lhs_label, rhs)`` when a formula blank serializes ``A = expr`` or ``P(B|A) = 1/3``."""
    text = _strip_outer_math_delims(raw)
    if text.count("=") != 1:
        return "", text
    if re.search(r"[<>!=]=|==", text):
        return "", text
    lhs_raw, rhs_raw = text.split("=", 1)
    lhs = lhs_raw.strip()
    rhs = rhs_raw.strip()
    if not lhs or not rhs or len(lhs) > 48:
        return "", text
    # Strip balanced (...) / {...} / [...] before checking for binary arithmetic operators on LHS
    # so `P(B|A)` or `f(x+1)` or `A^{-1}` stay valid labels, while `x + 1 = 3` is NOT stripped.
    closers = {"(": ")", "[": "]", "{": "}"}
    stack: list[str] = []
    top_chars: list[str] = []
    for ch in re.sub(r"\\(?:left|right)(?=\s*[()[\]])", "", lhs):
        if ch in closers:
            stack.append(closers[ch])
            continue
        if ch in ")]}":
            if not stack or stack.pop() != ch:
                return "", text
            continue
        if not stack:
            top_chars.append(ch)
    if stack or re.search(r"[,.:：_^\\]\s*$|[({\[,+*/^_\-]\s*[)}\]]", lhs):
        return "", text
    top_lhs = "".join(top_chars).strip()
    if value_prompt is not None:
        from .quick_check_grader import has_bound_sign

        if has_bound_sign(top_lhs + "="):
            return "", text
        # The embedded blank serializer includes the question's own left
        # operand. A student's arbitrary intermediate equation is different.
        prompt = re.sub(r"\s+|\$|\\[()[\]]", "", value_prompt).replace("＝", "=")
        target = re.escape(re.sub(r"\s+", "", lhs))
        blank = _EMBEDDED_BLANK_TOKEN_RE.search(prompt)
        if blank and re.search(rf"(?<![A-Za-z0-9._^+*/-]){target}=$", prompt[: blank.start()]):
            return lhs, rhs
        # The same operand may be explicitly requested without a blank.
        # Match the entire request, not a given or a shorter prefix of it.
        if re.search(
            rf"(?:^|[，。；？！,;?!])(?:请|先|再|然后)?(?:求出?|计算|算出|(?i:find|compute|evaluate|calculate|whatis))"
            rf"[:：]?{target}(?:的值|是多少)?[。！？?!.]?$",
            prompt,
        ):
            return lhs, rhs
        if (
            re.match(r"[\d.,:：]", top_lhs)
            or re.search(r"(?<!\d)\.", top_lhs)
            or re.fullmatch(r"[零〇一二两三四五六七八九十百千万亿]+", top_lhs)
            or _VALUE_OPERATION_RE.search(top_lhs)
            or ("^" in top_lhs and not re.fullmatch(r"[A-Z]\^(?:T|\{(?:-1|T)\})", lhs))
        ):
            return "", text
    if not top_lhs or re.search(r"[+\-*/<>≤≥≠]", top_lhs):
        return "", text
    if not _FORMULA_LABEL_LHS_RE.match(lhs):
        return "", text
    return lhs, rhs


def _parse_matrix_entries(raw: str) -> tuple[str, list[list[str]]] | None:
    """Parse LaTeX ``\\begin{bmatrix}...\\end{bmatrix}``, JSON ``[[...]]``, or MATLAB ``[a,b;c,d]`` matrices."""
    text = _strip_outer_math_delims(raw)
    if not text:
        return None
    lhs_label = ""
    m = _LATEX_MATRIX_ENV_RE.search(text)
    if m is not None:
        prefix = text[: m.start()].strip()
        suffix = text[m.end() :].strip()
        if suffix:
            return None
        if prefix:
            if prefix.endswith("="):
                lhs_label = prefix[:-1].strip()
            else:
                return None
        body = m.group("body").strip()
        if not body:
            return None
        row_chunks = [r.strip() for r in re.split(r"\\\\(?:\s*\[[^\]]*\])?", body) if r.strip()]
        if not row_chunks:
            return None
        rows: list[list[str]] = []
        col_count: int | None = None
        for r_chunk in row_chunks:
            cells = [c.strip() for c in r_chunk.split("&")]
            if col_count is None:
                col_count = len(cells)
            elif len(cells) != col_count:
                return None
            rows.append(cells)
        return (lhs_label, rows) if rows and col_count else None

    if "=" in text and not re.search(r"[<>!=]=|==", text):
        maybe_lhs, maybe_rhs = _split_safe_formula_prefix(text)
        if maybe_lhs:
            lhs_label = maybe_lhs
            text = maybe_rhs

    if text.startswith("[[") and text.endswith("]]"):
        inner = text[1:-1].strip()
        row_matches = re.findall(r"\[([^\[\]]+)\]", inner)
        if row_matches:
            rows = [[c.strip() for c in rm.split(",")] for rm in row_matches]
            widths = {len(r) for r in rows}
            if len(widths) == 1 and next(iter(widths)) > 0:
                return lhs_label, rows
    if text.startswith("[") and text.endswith("]") and ";" in text:
        inner = text[1:-1].strip()
        row_chunks = [r.strip() for r in inner.split(";") if r.strip()]
        if row_chunks:
            rows = [[c.strip() for c in re.split(r"[\s,]+", rc) if c.strip()] for rc in row_chunks]
            widths = {len(r) for r in rows}
            if len(widths) == 1 and next(iter(widths)) > 0:
                return lhs_label, rows
    return None


def _grade_latex_matrix_answer(
    expected_answer: str,
    user_answer: str,
    *,
    subject_id: str,
    language: str,
) -> bool | None:
    """Deterministic cell-by-cell symbolic equivalence check for matrix blank responses."""
    exp_parsed = _parse_matrix_entries(expected_answer)
    ans_parsed = _parse_matrix_entries(user_answer)
    if exp_parsed is None or ans_parsed is None:
        return None
    exp_lhs, exp_rows = exp_parsed
    ans_lhs, ans_rows = ans_parsed
    from .grading import _fold

    if exp_lhs and ans_lhs:
        if _fold(exp_lhs, preserve_case=True) != _fold(ans_lhs, preserve_case=True):
            return False
    if len(exp_rows) != len(ans_rows) or len(exp_rows[0]) != len(ans_rows[0]):
        return False

    for exp_row, ans_row in zip(exp_rows, ans_rows, strict=True):
        for exp_cell, ans_cell in zip(exp_row, ans_row, strict=True):
            if not ans_cell or ans_cell == "?":
                return False
            if _fold(exp_cell, preserve_case=True) == _fold(ans_cell, preserve_case=True):
                continue
            cell_res = dispatch_stem_answer(
                exp_cell,
                ans_cell,
                question="",
                subject_id=subject_id,
                language=language,
                answer_type="symbolic",
            )
            if cell_res is not None and cell_res.passed is not None:
                if not cell_res.passed:
                    return False
                continue
            from .answers import _parse_numeric_equivalent

            e_num = _parse_numeric_equivalent(exp_cell)
            a_num = _parse_numeric_equivalent(ans_cell)
            if e_num is not None and a_num is not None:
                if e_num != a_num:
                    return False
                continue
            return False
    return True


def _grade_step_answer(
    *,
    expected_answer: str,
    user_answer: str,
    answer_type: str,
    options: list[str] | dict[str, str],
    distractor_misconceptions: dict[str, str],
    step_checker: str,
    kc_default_checker: str,
    kc_default_plugin: str,
    subject_id: str,
    prompt_zh: str,
    language: str,
    quantity_kind: str = "default",
    enforce_target_unit: bool = False,
    unit_suffix: str | None = None,
) -> _StepGradeResult:
    """Dual-priority deterministic 0-token step answer grader."""
    # Priority 1: step.checker overrides KC default checker
    effective_checker = str(step_checker or kc_default_checker or "").strip()
    effective_plugin = str(kc_default_plugin or "").strip()
    is_chem = _is_chemistry_context(subject_id, effective_plugin)

    # Priority 2: answer_type == "choice" (or choice pseudo-checker) table lookup
    # executes strictly BEFORE any numeric/ratio/SymPy equivalence parser.
    if answer_type == "choice" or effective_checker in _PSEUDO_CHOICE_CHECKERS:
        norm_opts = _normalize_choice_options(options, expected_answer, distractor_misconceptions)
        exp_key, exp_body = _resolve_choice_selection(expected_answer, norm_opts, is_chem=is_chem)
        ans_key, ans_body = _resolve_choice_selection(user_answer, norm_opts, is_chem=is_chem)

        if exp_key is not None and ans_key is not None:
            is_correct = ans_key == exp_key
        else:
            clean_exp = exp_body.strip("$ ") if not is_chem else exp_body
            clean_ans = ans_body.strip("$ ") if not is_chem else ans_body
            is_correct = bool(clean_ans) and clean_ans == clean_exp

        if is_correct:
            return _StepGradeResult(
                is_correct=True,
                misconception_code="",
                grading_tier="deterministic",
                chosen_key=ans_key or "",
            )

        clean_raw = _sanitize_choice_option_text(str(user_answer or "").strip())
        lookup_candidates: list[str] = []
        for item in (ans_key, ans_body, clean_raw, clean_raw.strip("$ ")):
            if item and item not in lookup_candidates:
                lookup_candidates.append(item)

        clean_dmap = {
            _sanitize_choice_option_text(str(k).strip()): str(v).strip()
            for k, v in (distractor_misconceptions or {}).items()
            if str(k).strip() and str(v).strip()
        }
        matched_code = ""
        for cand in lookup_candidates:
            if cand in clean_dmap:
                matched_code = clean_dmap[cand]
                break
            if cand.upper() in clean_dmap:
                matched_code = clean_dmap[cand.upper()]
                break
            if not is_chem:
                for dk, dv in clean_dmap.items():
                    if dk.strip("$ ").casefold() == cand.strip("$ ").casefold():
                        matched_code = dv
                        break
            if matched_code:
                break

        return _StepGradeResult(
            is_correct=False,
            misconception_code=matched_code,
            grading_tier="stem_distractor" if matched_code else "deterministic",
            chosen_key=ans_key or "",
        )

    # Priority 3: Domain 0-token deterministic / SymPy verification
    forwarded_checker = "" if effective_checker in _PSEUDO_EXACT_CHECKERS else effective_checker
    clean_dmap = {
        _clean_prose_text(str(k).strip()): str(v).strip()
        for k, v in (distractor_misconceptions or {}).items()
        if str(k).strip() and str(v).strip()
    }
    from .grading import GradeResult, _fold, _prepare_math_pair

    # Priority 2.5: Embedded matrix blank serializer (`\begin{bmatrix}...\end{bmatrix}`) deterministic check
    if (not is_chem) or ("\\begin{" in str(expected_answer or "")):
        matrix_ok = _grade_latex_matrix_answer(
            expected_answer,
            user_answer,
            subject_id=subject_id,
            language=language,
        )
        if matrix_ok is not None:
            if matrix_ok:
                return _StepGradeResult(
                    is_correct=True,
                    misconception_code="",
                    grading_tier="sympy_matrix",
                )
            ans_clean_m = str(user_answer or "").strip()
            for dk, dv in clean_dmap.items():
                if ans_clean_m == dk or ans_clean_m.strip("$ ") == dk.strip("$ "):
                    return _StepGradeResult(
                        is_correct=False,
                        misconception_code=dv,
                        grading_tier="stem_distractor",
                    )
            return _StepGradeResult(
                is_correct=False,
                misconception_code="",
                grading_tier="sympy_matrix",
            )

        from .quick_check_grader import (
            assignment_label,
            bound_instead_of_value,
            checked_math_inputs,
            named_answer_pair,
        )

        def invalid_submission() -> _StepGradeResult:
            code = clean_dmap.get(_clean_prose_text(user_answer.strip()), "")
            return _StepGradeResult(False, code, "stem_distractor" if code else "exact")

        expected_answer = str(expected_answer or "").replace("＝", "=")
        user_answer = str(user_answer or "").replace("＝", "=")
        checked = checked_math_inputs(expected_answer, user_answer)
        if checked is None:
            return invalid_submission()
        expected_answer, user_answer = checked
        # Embedded formula-blank serializer may emit `A = 1/3` or `P(B|A) = 1/3`.
        # Unwrap matching safe LHS labels (e.g. `P(B|A) = 1/3` vs `P(B|A) = \frac{1}{3}`)
        # or a single safe LHS label when expected_answer is bare RHS (`1/3`).
        if "=" in user_answer and "=" in expected_answer:
            pair = named_answer_pair(expected_answer, user_answer)
            if pair is None:
                return invalid_submission()
            exp_rhs, ans_rhs = pair
            if exp_rhs != expected_answer:
                exp_lhs = _split_safe_formula_prefix(expected_answer)[0]
                expected_answer = exp_rhs
                user_answer = ans_rhs
                if clean_dmap:
                    extra_dmap: dict[str, str] = {}
                    for dk, dv in clean_dmap.items():
                        d_lhs, d_rhs = _split_safe_formula_prefix(dk)
                        if (
                            d_lhs
                            and d_rhs
                            and assignment_label(d_lhs) == assignment_label(exp_lhs)
                            and d_rhs not in clean_dmap
                        ):
                            extra_dmap[d_rhs] = dv
                    if extra_dmap:
                        clean_dmap.update(extra_dmap)
                if answer_type == "equation" and "=" not in exp_rhs and "=" not in ans_rhs:
                    answer_type = "symbolic"
        elif answer_type != "equation" and "=" in user_answer:
            lhs_label, rhs_val = _split_safe_formula_prefix(user_answer, value_prompt=prompt_zh)
            if lhs_label and rhs_val:
                user_answer = rhs_val
            elif user_answer.count("=") == 1 and not re.search(r"[<>!=]=", user_answer):
                # A few domain checkers compare only the RHS. Reject broken
                # names/equations here, but retain recognized derivative syntax.
                from .math_verifier import _split_math_lhs

                label, value = _split_math_lhs(user_answer)
                if not label or not value:
                    return invalid_submission()
                user_answer = value
        if bound_instead_of_value(expected_answer, user_answer):
            return invalid_submission()

    if not is_chem and answer_type in {"numeric", "symbolic", "equation"}:
        pair = _prepare_math_pair(expected_answer, user_answer, answer_type)
        if isinstance(pair, GradeResult):
            return _StepGradeResult(is_correct=False, misconception_code="", grading_tier=pair.tier)
        expected_answer, user_answer = pair
    res = dispatch_stem_answer(
        expected_answer,
        user_answer,
        question=prompt_zh,
        subject_id=subject_id,
        verifier_plugin=effective_plugin,
        checker=forwarded_checker,
        language=language,
        distractor_misconceptions=clean_dmap or None,
        answer_type=answer_type,
        quantity_kind=quantity_kind,
        enforce_target_unit=enforce_target_unit,
        unit_suffix=unit_suffix,
    )
    if res is not None and res.passed is not None:
        return _StepGradeResult(
            is_correct=bool(res.passed),
            misconception_code=str(res.misconception_code or "").strip(),
            grading_tier=str(res.tier or "deterministic"),
        )

    # Fallback deterministic equality if domain verifier returned None
    exp_clean = str(expected_answer or "").strip()
    ans_clean = str(user_answer or "").strip()
    if clean_dmap:
        for dk, dv in clean_dmap.items():
            if ans_clean == dk or ans_clean.strip("$ ") == dk.strip("$ "):
                return _StepGradeResult(
                    is_correct=False,
                    misconception_code=dv,
                    grading_tier="stem_distractor",
                )
    if answer_type == "numeric":
        ans_num_str = ans_clean
        exp_num_str = exp_clean
        if unit_suffix and not enforce_target_unit:
            if ans_num_str.endswith(unit_suffix):
                ans_num_str = ans_num_str[: -len(unit_suffix)].strip()
            if exp_num_str.endswith(unit_suffix):
                exp_num_str = exp_num_str[: -len(unit_suffix)].strip()
        from .answers import _parse_numeric_equivalent

        ans_num = _parse_numeric_equivalent(ans_num_str)
        exp_num = _parse_numeric_equivalent(exp_num_str)
        if ans_num is not None and exp_num is not None:
            return _StepGradeResult(
                is_correct=ans_num == exp_num, misconception_code="", grading_tier="deterministic"
            )

    if is_chem:
        ok = bool(ans_clean) and ans_clean == exp_clean
    else:
        ok = bool(ans_clean) and _fold(ans_clean, preserve_case=True) == _fold(
            exp_clean, preserve_case=True
        )
    return _StepGradeResult(is_correct=ok, misconception_code="", grading_tier="deterministic")


def _shuffle_choice_dict(
    options: dict[str, str],
    expected_answer: str,
    distractor_misconceptions: dict[str, str],
    rng: random.Random,
) -> tuple[dict[str, str], str, dict[str, str], dict[str, str]]:
    entries: list[tuple[str, str]] = []
    orig_body_to_clean: dict[str, str] = {}
    for k, v in options.items():
        k_str = str(k).strip()
        if not k_str:
            continue
        v_raw = str(v).strip()
        v_clean = _sanitize_choice_option_text(v_raw)
        entries.append((k_str, v_clean))
        if v_raw:
            orig_body_to_clean[v_raw] = v_clean

    if len(entries) < 2:
        cleaned_opts = {k: v for k, v in entries}
        exp_raw = str(expected_answer or "").strip()
        if exp_raw in cleaned_opts or exp_raw.upper() in cleaned_opts:
            clean_exp = exp_raw
        else:
            clean_exp = orig_body_to_clean.get(exp_raw, _sanitize_choice_option_text(exp_raw))
        cleaned_dm: dict[str, str] = {}
        for raw_k, code in (distractor_misconceptions or {}).items():
            k_raw = str(raw_k).strip()
            if not k_raw:
                continue
            if k_raw in cleaned_opts or k_raw.upper() in cleaned_opts:
                new_k = k_raw
            else:
                new_k = orig_body_to_clean.get(k_raw, _sanitize_choice_option_text(k_raw))
            if new_k:
                cleaned_dm[new_k] = str(code).strip()
        return cleaned_opts, clean_exp, cleaned_dm, {}

    target_keys = [chr(65 + idx) for idx in range(len(entries))]

    rng.shuffle(entries)
    choice_key_map = {
        new_k: orig_k for new_k, (orig_k, _) in zip(target_keys, entries, strict=True)
    }
    reverse_map = {orig_k: new_k for new_k, orig_k in choice_key_map.items()}
    reverse_upper = {orig_k.upper(): new_k for orig_k, new_k in reverse_map.items()}
    new_options = {new_k: text for new_k, (_, text) in zip(target_keys, entries, strict=True)}

    exp_raw = str(expected_answer or "").strip()
    if exp_raw in reverse_map:
        new_expected = reverse_map[exp_raw]
    elif exp_raw.upper() in reverse_upper:
        new_expected = reverse_upper[exp_raw.upper()]
    elif exp_raw in orig_body_to_clean:
        new_expected = orig_body_to_clean[exp_raw]
    else:
        new_expected = _sanitize_choice_option_text(exp_raw)

    new_distractors: dict[str, str] = {}
    for raw_k, code in (distractor_misconceptions or {}).items():
        k_raw = str(raw_k).strip()
        if not k_raw:
            continue
        if k_raw in reverse_map:
            new_distractors[reverse_map[k_raw]] = str(code).strip()
        elif k_raw.upper() in reverse_upper:
            new_distractors[reverse_upper[k_raw.upper()]] = str(code).strip()
        elif k_raw in orig_body_to_clean:
            new_distractors[orig_body_to_clean[k_raw]] = str(code).strip()
        else:
            clean_k = _sanitize_choice_option_text(k_raw)
            if clean_k:
                new_distractors[clean_k] = str(code).strip()

    return new_options, new_expected, new_distractors, choice_key_map


def _shuffle_choice_list(
    options: list[str],
    expected_answer: str,
    distractor_misconceptions: dict[str, str],
    rng: random.Random,
) -> tuple[list[str], str, dict[str, str], dict[str, str]]:
    items: list[str] = []
    orig_body_to_clean: dict[str, str] = {}
    for x in options:
        x_raw = str(x).strip()
        x_clean = _sanitize_choice_option_text(x_raw)
        items.append(x_clean)
        if x_raw:
            orig_body_to_clean[x_raw] = x_clean

    if len(items) < 2:
        exp_raw = str(expected_answer or "").strip()
        clean_exp = orig_body_to_clean.get(exp_raw, _sanitize_choice_option_text(exp_raw))
        cleaned_dm: dict[str, str] = {}
        for raw_k, code in (distractor_misconceptions or {}).items():
            k_raw = str(raw_k).strip()
            if not k_raw:
                continue
            new_k = orig_body_to_clean.get(k_raw, _sanitize_choice_option_text(k_raw))
            if new_k:
                cleaned_dm[new_k] = str(code).strip()
        return items, clean_exp, cleaned_dm, {}

    indexed = list(enumerate(items))
    rng.shuffle(indexed)
    new_items = [text for _, text in indexed]
    choice_key_map = {
        chr(65 + new_idx): chr(65 + orig_idx) for new_idx, (orig_idx, _) in enumerate(indexed)
    }
    reverse_upper = {orig_k: new_k for new_k, orig_k in choice_key_map.items()}

    exp_raw = str(expected_answer or "").strip()
    if exp_raw.upper() in reverse_upper:
        new_expected = reverse_upper[exp_raw.upper()]
    elif exp_raw in orig_body_to_clean:
        new_expected = orig_body_to_clean[exp_raw]
    else:
        new_expected = _sanitize_choice_option_text(exp_raw)

    new_distractors: dict[str, str] = {}
    for raw_k, code in (distractor_misconceptions or {}).items():
        k_raw = str(raw_k).strip()
        if not k_raw:
            continue
        if k_raw.upper() in reverse_upper:
            new_distractors[reverse_upper[k_raw.upper()]] = str(code).strip()
        elif k_raw in orig_body_to_clean:
            new_distractors[orig_body_to_clean[k_raw]] = str(code).strip()
        else:
            clean_k = _sanitize_choice_option_text(k_raw)
            if clean_k:
                new_distractors[clean_k] = str(code).strip()

    return new_items, new_expected, new_distractors, choice_key_map


_EMBEDDED_BLANK_TOKEN_RE = re.compile(r"\{\{\s*([\w-]+)\s*\}\}")


def _is_embedded_blank_options_step(step: ProblemStepSpec) -> bool:
    """Return True when ``step.options`` maps ``{{slotId}}`` blank keys rather than A/B/C/D choices."""
    if step.answer_type == "choice" or not isinstance(step.options, dict) or not step.options:
        return False
    slot_ids = set(_EMBEDDED_BLANK_TOKEN_RE.findall(step.prompt_zh or ""))
    slot_ids.update(_EMBEDDED_BLANK_TOKEN_RE.findall(step.prompt_en or ""))
    if not slot_ids:
        return False
    opt_keys = {str(k).strip() for k in step.options if str(k).strip()}
    return bool(slot_ids & opt_keys)


def _split_embedded_blank_choices(raw_val: str) -> list[str]:
    """Split pipe-delimited embedded blank options without breaking ``P(B|A)``, ``|x|``, or ``\\{x | x > 0\\}``."""
    text = str(raw_val or "").strip()
    if not text:
        return []
    n = len(text)
    depth = 0
    spaced_splits: list[int] = []
    plain_splits: list[int] = []
    i = 0
    while i < n:
        ch = text[i]
        if ch == "\\" and i + 1 < n:
            nxt = text[i + 1]
            if nxt == "{":
                depth += 1
            elif nxt == "}":
                depth = max(0, depth - 1)
            i += 2
            continue
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth = max(0, depth - 1)
        elif ch == "|" and depth == 0:
            plain_splits.append(i)
            if i > 0 and i + 1 < n and text[i - 1].isspace() and text[i + 1].isspace():
                spaced_splits.append(i)
        i += 1
    splits = spaced_splits if spaced_splits else plain_splits
    if not splits:
        return [text]
    parts: list[str] = []
    start = 0
    for idx in splits:
        seg = text[start:idx].strip()
        if seg:
            parts.append(seg)
        start = idx + 1
    tail = text[start:].strip()
    if tail:
        parts.append(tail)
    return parts


def _prepare_embedded_blank_options(
    options: dict[str, str],
    rng: random.Random,
) -> dict[str, str]:
    """Preserve ``{{slotId}}`` keys and deterministically shuffle pipe-delimited choices per slot."""
    prepared: dict[str, str] = {}
    for raw_k, raw_v in options.items():
        key = str(raw_k).strip()
        if not key:
            continue
        raw_val = str(raw_v or "").strip()
        if not raw_val:
            prepared[key] = ""
            continue
        choices = [_clean_prose_text(part) for part in _split_embedded_blank_choices(raw_val)]
        choices = [c for c in choices if c]
        if len(choices) >= 2:
            rng.shuffle(choices)
            prepared[key] = " | ".join(choices)
        elif choices:
            prepared[key] = choices[0]
        else:
            prepared[key] = ""
    return prepared


def _prepare_problem_spec(
    spec: StepScaffoldProblemSpec,
    *,
    seed: int | str,
) -> tuple[StepScaffoldProblemSpec, dict[str, dict[str, str]]]:
    """Strip Eedi engineering annotations, sanitize options, normalize math, and shuffle deterministically."""
    prepared = spec.model_copy(deep=True)
    prepared.stem_zh = _clean_prose_text(prepared.stem_zh)
    prepared.stem_en = _clean_prose_text(prepared.stem_en)
    prepared.final_answer = _clean_prose_text(prepared.final_answer)
    if prepared.final_options:
        cleaned_final_opts: list[dict[str, str]] = []
        for item in prepared.final_options:
            cleaned_final_opts.append(
                {
                    str(k): (
                        str(v).strip() if str(k) == "key" else _sanitize_choice_option_text(str(v))
                    )
                    for k, v in item.items()
                }
            )
        prepared.final_options = cleaned_final_opts

    step_choice_maps: dict[str, dict[str, str]] = {}
    new_steps: list[ProblemStepSpec] = []
    for step in prepared.steps:
        step_copy = step.model_copy(deep=True)
        step_copy.prompt_zh = _clean_prose_text(step_copy.prompt_zh)
        step_copy.prompt_en = _clean_prose_text(step_copy.prompt_en)
        step_copy.action_zh = _clean_prose_text(step_copy.action_zh)
        step_copy.why_zh = _clean_prose_text(step_copy.why_zh)

        rng = random.Random(f"{seed}:{step_copy.step_id}")
        if _is_embedded_blank_options_step(step_copy) and isinstance(step_copy.options, dict):
            step_copy.options = _prepare_embedded_blank_options(step_copy.options, rng)
            step_copy.expected_answer = _clean_prose_text(step_copy.expected_answer)
            step_copy.distractor_misconceptions = {
                _clean_prose_text(str(k).strip()): str(v).strip()
                for k, v in step_copy.distractor_misconceptions.items()
                if str(k).strip()
            }
        elif isinstance(step_copy.options, dict) and step_copy.options:
            new_opts, new_exp, new_dm, kmap = _shuffle_choice_dict(
                step_copy.options,
                step_copy.expected_answer,
                step_copy.distractor_misconceptions,
                rng,
            )
            step_copy.options = new_opts
            step_copy.expected_answer = new_exp
            step_copy.distractor_misconceptions = new_dm
            if kmap:
                step_choice_maps[step_copy.step_id] = kmap
        elif isinstance(step_copy.options, list) and step_copy.options:
            new_opts_l, new_exp, new_dm, kmap = _shuffle_choice_list(
                step_copy.options,
                step_copy.expected_answer,
                step_copy.distractor_misconceptions,
                rng,
            )
            step_copy.options = new_opts_l
            step_copy.expected_answer = new_exp
            step_copy.distractor_misconceptions = new_dm
            if kmap:
                step_choice_maps[step_copy.step_id] = kmap
        else:
            if step_copy.answer_type == "choice":
                step_copy.expected_answer = _sanitize_choice_option_text(step_copy.expected_answer)
                step_copy.distractor_misconceptions = {
                    _sanitize_choice_option_text(str(k).strip()): str(v).strip()
                    for k, v in step_copy.distractor_misconceptions.items()
                    if str(k).strip()
                }
            else:
                step_copy.expected_answer = _clean_prose_text(step_copy.expected_answer)
                step_copy.distractor_misconceptions = {
                    _clean_prose_text(str(k).strip()): str(v).strip()
                    for k, v in step_copy.distractor_misconceptions.items()
                    if str(k).strip()
                }

        new_hints: list[StepHintLevel] = []
        for hint in step_copy.hints:
            h_copy = hint.model_copy(deep=True)
            h_copy.prompt_zh = _clean_prose_text(h_copy.prompt_zh)
            h_copy.prompt_en = _clean_prose_text(h_copy.prompt_en)
            h_rng = random.Random(f"{seed}:{step_copy.step_id}:h{h_copy.level}")
            if isinstance(h_copy.sub_options, dict) and h_copy.sub_options:
                so, se, _, _ = _shuffle_choice_dict(
                    h_copy.sub_options, h_copy.sub_expected, {}, h_rng
                )
                h_copy.sub_options = so
                h_copy.sub_expected = se
            elif isinstance(h_copy.sub_options, list) and h_copy.sub_options:
                so_l, se, _, _ = _shuffle_choice_list(
                    h_copy.sub_options, h_copy.sub_expected, {}, h_rng
                )
                h_copy.sub_options = so_l
                h_copy.sub_expected = se
            elif h_copy.sub_answer_type == "choice":
                h_copy.sub_expected = _sanitize_choice_option_text(h_copy.sub_expected)
            else:
                h_copy.sub_expected = _clean_prose_text(h_copy.sub_expected)
            new_hints.append(h_copy)
        step_copy.hints = new_hints
        new_steps.append(step_copy)

    prepared.steps = new_steps
    return prepared, step_choice_maps


def _build_fallback_spec_from_kc_template(
    *,
    atlas_kc_id: str,
    kc: AtlasKcSpec | None,
    mode: Literal["L0", "L1", "L2"],
    seed: int | str,
) -> StepScaffoldProblemSpec | None:
    candidate_ids = [atlas_kc_id]
    if kc is not None:
        for legacy_id in kc.legacy_v1_kc_ids:
            if legacy_id not in candidate_ids:
                candidate_ids.append(legacy_id)

    spec_fn = None
    for cid in candidate_ids:
        spec_fn = KC_TEMPLATE_REGISTRY.get(cid)
        if spec_fn is not None:
            break
    if spec_fn is None:
        return None

    rng = random.Random(f"kc_tmpl:{atlas_kc_id}:{seed}")
    tmpl = spec_fn(rng, unseen=(mode == "L2"))
    subject_id = kc.subject_id if kc is not None else atlas_kc_id.split(".", 1)[0]
    checker = str((kc.verifier_binding or {}).get("checker") or "") if kc is not None else ""

    pool: list[tuple[str, str]] = [(tmpl.correct_zh.strip(), "")]
    for dz, _de, mcode in tmpl.distractors:
        pool.append((str(dz).strip(), str(mcode).strip()))
    letters = ("A", "B", "C", "D")
    options = {letters[idx]: txt for idx, (txt, _) in enumerate(pool[:4])}
    expected_letter = "A"
    d_map = {letters[idx]: mcode for idx, (_, mcode) in enumerate(pool[:4]) if idx > 0 and mcode}

    step1_action = tmpl.steps_zh[0] if tmpl.steps_zh else tmpl.explanation_zh
    step1_why = tmpl.steps_zh[1] if len(tmpl.steps_zh) > 1 else tmpl.explanation_zh
    misc_first = next(iter(d_map.values()), "")
    misc_meta = get_misconception_meta(misc_first) if misc_first else None
    hint1_text = (
        str((misc_meta or {}).get("bridge_zh") or "") or "先核对已知条件、核心概念与符号边界。"
    )
    steps: list[ProblemStepSpec] = [
        ProblemStepSpec(
            step_id=f"{atlas_kc_id}.s1",
            step_index=1,
            kc_id=atlas_kc_id,
            prompt_zh=f"请选择正确结论：{tmpl.stem_zh}",
            prompt_en=tmpl.stem_en,
            action_zh=step1_action,
            why_zh=step1_why,
            answer_type="choice",
            expected_answer=expected_letter,
            checker=checker or "choice.exact_with_misconception",
            options=options,
            distractor_misconceptions=d_map,
            hints=[
                StepHintLevel(level=1, kind="text_hint", prompt_zh=hint1_text),
                StepHintLevel(
                    level=2,
                    kind="sub_scaffold",
                    prompt_zh="在判断前，请先确认题目最关键的判定依据是否满足？",
                    sub_answer_type="choice",
                    sub_expected="是",
                    sub_options=["是", "否"],
                ),
                StepHintLevel(
                    level=3,
                    kind="worked_step",
                    prompt_zh=f"{step1_action} 正确选项为「{tmpl.correct_zh}」。",
                ),
            ],
        )
    ]

    return StepScaffoldProblemSpec(
        problem_id=f"tmpl.{atlas_kc_id}.{mode.lower()}.{hashlib.sha256(str(seed).encode()).hexdigest()[:8]}",
        atlas_kc_id=atlas_kc_id,
        subject_id=subject_id,
        template_quality=kc.template_quality if kc is not None else "dedicated",
        variant_family="unseen_transfer" if mode == "L2" else "pre",
        angle="unseen_transfer" if mode == "L2" else "standard",
        supports_unseen_transfer=True,
        difficulty_b=float((kc.difficulty_tier - 3) * 0.5) if kc is not None else 0.0,
        stem_zh=tmpl.stem_zh,
        stem_en=tmpl.stem_en,
        steps=steps,
        final_answer=tmpl.correct_zh,
        final_options=[{"key": k, "text": v} for k, v in options.items()],
        symbolic_proof_mode="plugin_proved",
    )


def _build_fallback_spec_from_ladder(
    *,
    registry: AtlasRegistry,
    atlas_kc_id: str,
    kc: AtlasKcSpec,
    mode: Literal["L0", "L1", "L2"],
    seed: int | str,
) -> StepScaffoldProblemSpec:
    diag_id = kc.diagnostic_template_id or f"diag.{atlas_kc_id}"
    ladder_id = kc.ladder_template_id or f"ldr.{atlas_kc_id}"
    try:
        ladder = registry.render_worked_example_ladder(ladder_id, seed=seed)
    except Exception:
        ladder = render_worked_example_ladder(ladder_id, seed=seed)

    try:
        diag = registry.render_diagnostic_item(diag_id, seed=f"{seed}:l2" if mode == "L2" else seed)
    except Exception:
        diag = render_diagnostic_item(
            diag_id,
            seed=f"{seed}:l2" if mode == "L2" else seed,
            kc_meta={
                "subject_id": kc.subject_id,
                "name_zh": kc.name_zh,
                "verifier_binding": kc.verifier_binding,
                "misconception_codes": kc.misconception_codes,
            },
        )

    worked_steps: list[str] = list(ladder.get("worked_example_steps") or [])
    completion = dict(ladder.get("completion") or {})
    independent = dict(ladder.get("independent") or {})

    if mode == "L2":
        stem_zh = str(independent.get("prompt_zh") or diag.prompt_zh)
        stem_en = str(independent.get("prompt_en") or diag.prompt_en)
        options = dict(independent.get("options") or diag.options)
        expected_letter = str(independent.get("correct_letter") or diag.correct_answer)
        final_ans = str(
            independent.get("expected_answer") or options.get(expected_letter, expected_letter)
        )
    else:
        stem_zh = str(completion.get("prompt_zh") or diag.prompt_zh)
        stem_en = str(diag.prompt_en or "")
        options = dict(diag.options)
        expected_letter = str(diag.correct_answer)
        final_ans = str(
            completion.get("expected_answer") or options.get(expected_letter, expected_letter)
        )

    action_zh = worked_steps[0] if worked_steps else "识别题干已知量与核心条件。"
    why_zh = (
        worked_steps[1]
        if len(worked_steps) > 1
        else str(completion.get("missing_step_hint_zh") or "遵循守恒与边界规则。")
    )
    hint_nudge = str(completion.get("missing_step_hint_zh") or why_zh)

    step = ProblemStepSpec(
        step_id=f"{atlas_kc_id}.s1",
        step_index=1,
        kc_id=atlas_kc_id,
        prompt_zh=stem_zh,
        prompt_en=stem_en,
        action_zh=action_zh,
        why_zh=why_zh,
        answer_type="choice",
        expected_answer=expected_letter,
        checker=str(diag.checker or kc.verifier_binding.get("checker") or ""),
        options=options,
        distractor_misconceptions=dict(diag.distractor_misconceptions),
        hints=[
            StepHintLevel(level=1, kind="text_hint", prompt_zh=hint_nudge),
            StepHintLevel(
                level=2,
                kind="sub_scaffold",
                prompt_zh="本题优先核查哪一项核心依据？",
                sub_answer_type="choice",
                sub_expected="条件与边界",
                sub_options=["条件与边界", "凭直觉猜数"],
            ),
            StepHintLevel(
                level=3,
                kind="worked_step",
                prompt_zh="；".join(worked_steps)
                if worked_steps
                else f"{action_zh} 答案选 {expected_letter}。",
            ),
        ],
    )
    return StepScaffoldProblemSpec(
        problem_id=f"ldr.{atlas_kc_id}.{mode.lower()}.{hashlib.sha256(str(seed).encode()).hexdigest()[:8]}",
        atlas_kc_id=atlas_kc_id,
        subject_id=kc.subject_id,
        template_quality=kc.template_quality,
        variant_family="unseen_transfer" if mode == "L2" else "pre",
        angle="unseen_transfer" if mode == "L2" else "standard",
        supports_unseen_transfer=True,
        difficulty_b=float((kc.difficulty_tier - 3) * 0.5),
        stem_zh=stem_zh,
        stem_en=stem_en,
        steps=[step],
        final_answer=final_ans,
        final_options=[{"key": k, "text": v} for k, v in options.items()],
        symbolic_proof_mode="plugin_proved",
    )


def _normalize_raw_transfer_entry(
    raw: dict[str, Any],
    *,
    atlas_kc_id: str,
    subject_id: str,
) -> StepScaffoldProblemSpec | None:
    payload = dict(raw)
    payload.setdefault("atlas_kc_id", atlas_kc_id)
    payload.setdefault("subject_id", subject_id)
    payload.setdefault("problem_id", f"{atlas_kc_id}.transfer")
    payload.setdefault("final_answer", str(payload.get("expected_answer") or ""))
    raw_steps = payload.get("steps")
    if isinstance(raw_steps, list):
        norm_steps: list[dict[str, Any]] = []
        for idx, s in enumerate(raw_steps, start=1):
            if not isinstance(s, dict):
                continue
            sc = dict(s)
            sc.setdefault("step_index", idx)
            sc.setdefault("kc_id", atlas_kc_id)
            if isinstance(sc.get("hints"), list):
                nh: list[dict[str, Any]] = []
                for h in sc["hints"]:
                    if isinstance(h, dict):
                        hc = dict(h)
                        if "prompt_zh" not in hc and "text_zh" in hc:
                            hc["prompt_zh"] = hc["text_zh"]
                        nh.append(hc)
                sc["hints"] = nh
            norm_steps.append(sc)
        payload["steps"] = norm_steps
    try:
        return StepScaffoldProblemSpec.model_validate(payload)
    except Exception:
        return None


def _is_conceptual_root_misconception(code: str, kc: AtlasKcSpec | None) -> bool:
    clean = str(code or "").strip().lower()
    if clean:
        meta = get_misconception_meta(clean)
        if meta and str(meta.get("kp_type") or "").lower() == "concept":
            return True
        if any(
            kw in clean
            for kw in ("concept", "definition", "boundary", "domain", "principle", "hydrolysis")
        ):
            return True
    if kc is not None and kc.kp_type == "concept" and not clean:
        return True
    return False


def _materialize_variant_row_spec(
    atlas_kc_id: str,
    variant_row: dict[str, Any],
    *,
    seed: int | str,
    variant_index: int,
) -> StepScaffoldProblemSpec | None:
    """Materialize a hydrated ``offline_packs/variants`` spec row into ``StepScaffoldProblemSpec``."""
    raw_spec = variant_row.get("spec")
    if not isinstance(raw_spec, dict):
        return None
    if (
        str(variant_row.get("audit_status") or "").strip().lower() == "quarantined"
        or str(raw_spec.get("audit_status") or "").strip().lower() == "quarantined"
    ):
        return None
    payload = dict(raw_spec)
    kid = str(payload.get("sub_kc_id") or payload.get("atlas_kc_id") or atlas_kc_id).strip()
    subject_id = str(
        payload.get("subject_id")
        or variant_row.get("subject_id")
        or (kid.split(".", 1)[0] if "." in kid else "")
    ).strip()
    payload.setdefault("atlas_kc_id", kid)
    payload.setdefault("subject_id", subject_id)
    if not payload.get("problem_id"):
        payload["problem_id"] = f"{kid}.variant.{variant_index}"

    params: dict[str, Any] = {}
    raw_env: dict[str, Any] = {}
    variant_pool = payload.get("variant_pool")
    if variant_pool is not None:
        params, raw_env = AtlasRegistry._instantiate_variant_pool(kid, variant_pool, seed=seed)
        if raw_env or params:
            payload.setdefault("instantiated_params", dict(raw_env or params))

    if "stem_zh" not in payload and ("stem_zh_template" in payload or "stem_zh_template" in params):
        stem_tmpl = str(params.get("stem_zh_template") or payload.get("stem_zh_template") or "")
        payload["stem_zh"] = AtlasRegistry._format_bank_template_text(stem_tmpl, params, raw_env)
    elif params and isinstance(payload.get("stem_zh"), str):
        payload["stem_zh"] = AtlasRegistry._format_bank_template_text(
            payload["stem_zh"], params, raw_env
        )

    if params and isinstance(payload.get("stem_en"), str):
        payload["stem_en"] = AtlasRegistry._format_bank_template_text(
            payload["stem_en"], params, raw_env
        )

    if "final_answer" not in payload and (
        "final_answer_template" in payload or "final_answer_template" in params
    ):
        final_tmpl = str(
            params.get("final_answer_template") or payload.get("final_answer_template") or ""
        )
        payload["final_answer"] = AtlasRegistry._format_bank_template_text(
            final_tmpl, params, raw_env
        )
    elif params and isinstance(payload.get("final_answer"), str):
        payload["final_answer"] = AtlasRegistry._format_bank_template_text(
            payload["final_answer"], params, raw_env
        )

    if params:
        for list_field in ("final_options", "concept_rubric"):
            if isinstance(payload.get(list_field), list):
                payload[list_field] = AtlasRegistry._format_bank_nested(
                    payload[list_field], params, raw_env
                )

    raw_steps = payload.get("steps")
    if isinstance(raw_steps, list):
        norm_steps: list[dict[str, Any]] = []
        for s_idx, raw_step in enumerate(raw_steps, start=1):
            if not isinstance(raw_step, dict):
                continue
            step_copy = dict(raw_step)
            step_copy.setdefault("step_index", s_idx)
            step_copy.setdefault("kc_id", kid)
            raw_hints = step_copy.get("hints")
            if isinstance(raw_hints, list):
                norm_hints: list[dict[str, Any]] = []
                for h in raw_hints:
                    if not isinstance(h, dict):
                        continue
                    h_copy = dict(h)
                    if "prompt_zh" not in h_copy and "text_zh" in h_copy:
                        h_copy["prompt_zh"] = h_copy["text_zh"]
                    norm_hints.append(h_copy)
                step_copy["hints"] = norm_hints
            if params:
                step_copy = AtlasRegistry._format_bank_nested(step_copy, params, raw_env)
            norm_steps.append(step_copy)
        payload["steps"] = norm_steps

    try:
        return StepScaffoldProblemSpec.model_validate(payload)
    except Exception:
        return None


def _project_kaoyan_enrichment_summary(kc_id: str) -> dict[str, Any] | None:
    """Build a strict-schema-compatible Kaoyan enrichment summary when non-empty rows exist."""
    enr = offline_tutor_store.get_kaoyan_enrichment(kc_id)
    raw_traps = enr.get("traps") or []
    raw_step0 = enr.get("step0_trees") or []
    raw_cards = enr.get("multi_method_cards") or []
    if not (raw_traps or raw_step0 or raw_cards):
        return None

    traps: list[dict[str, Any]] = []
    for t in raw_traps:
        if not isinstance(t, dict):
            continue
        distractors = []
        for d in t.get("distractors") or ():
            if isinstance(d, dict):
                distractors.append(
                    {
                        "expr": str(d.get("expr") or ""),
                        "misconception_code": str(d.get("misconception_code") or ""),
                        "trap_diagnosis_zh": str(d.get("trap_diagnosis_zh") or ""),
                    }
                )
        traps.append(
            {
                "item_id": str(t.get("item_id") or ""),
                "sub_kc_id": str(t.get("sub_kc_id") or kc_id),
                "subject_id": str(t.get("subject_id") or ""),
                "unit_id": str(t.get("unit_id") or ""),
                "name_zh": str(t.get("name_zh") or ""),
                "kaoyan_tracks": [str(x) for x in (t.get("kaoyan_tracks") or ())],
                "stem_zh": str(t.get("stem_zh") or ""),
                "answer_expr": str(t.get("answer_expr") or ""),
                "distractors": distractors,
                "socratic_hint_zh": str(t.get("socratic_hint_zh") or ""),
                "solution_zh": str(t.get("solution_zh") or ""),
                "trap_takeaway_zh": str(t.get("trap_takeaway_zh") or ""),
            }
        )

    step0_trees: list[dict[str, Any]] = []
    for st in raw_step0:
        if not isinstance(st, dict):
            continue
        branches = []
        for b in st.get("decision_branches") or ():
            if isinstance(b, dict):
                branches.append(
                    {
                        "route_name_zh": str(b.get("route_name_zh") or ""),
                        "trigger_condition_zh": str(b.get("trigger_condition_zh") or ""),
                        "is_optimal": bool(b.get("is_optimal", False)),
                        "outcome_zh": str(b.get("outcome_zh") or ""),
                    }
                )
        step0_trees.append(
            {
                "item_id": str(st.get("item_id") or ""),
                "sub_kc_id": str(st.get("sub_kc_id") or kc_id),
                "subject_id": str(st.get("subject_id") or ""),
                "unit_id": str(st.get("unit_id") or ""),
                "name_zh": str(st.get("name_zh") or ""),
                "routing_family_id": str(st.get("routing_family_id") or ""),
                "kaoyan_tracks": [str(x) for x in (st.get("kaoyan_tracks") or ())],
                "stem_zh": str(st.get("stem_zh") or ""),
                "step0_visual_signal_zh": str(st.get("step0_visual_signal_zh") or ""),
                "decision_branches": branches,
                "chosen_route_zh": str(st.get("chosen_route_zh") or ""),
                "primary_misconception_code": str(st.get("primary_misconception_code") or ""),
                "solution_steps_zh": [str(x) for x in (st.get("solution_steps_zh") or ())],
                "final_answer_zh": str(st.get("final_answer_zh") or ""),
            }
        )

    multi_cards: list[dict[str, Any]] = []
    for c in raw_cards:
        if not isinstance(c, dict):
            continue
        multi_cards.append(
            {
                "card_id": str(c.get("card_id") or ""),
                "sub_kc_id": str(c.get("sub_kc_id") or kc_id),
                "subject_id": str(c.get("subject_id") or ""),
                "unit_id": str(c.get("unit_id") or ""),
                "name_zh": str(c.get("name_zh") or ""),
                "kaoyan_tracks": [str(x) for x in (c.get("kaoyan_tracks") or ())],
                "mini_example_stem_zh": str(c.get("mini_example_stem_zh") or ""),
                "standard_method_zh": str(c.get("standard_method_zh") or ""),
                "fast_shortcut_zh": str(c.get("fast_shortcut_zh") or ""),
                "counterexample_elimination_zh": str(c.get("counterexample_elimination_zh") or ""),
                "applicability_boundary_zh": str(c.get("applicability_boundary_zh") or ""),
            }
        )

    if not (traps or step0_trees or multi_cards):
        return None

    return {
        "kc_id": kc_id,
        "traps": traps,
        "step0_trees": step0_trees,
        "multi_method_cards": multi_cards,
        "trap_count": len(traps),
        "step0_count": len(step0_trees),
        "multi_method_count": len(multi_cards),
    }


class _ReplayedStep(dict):
    """A saved receipt needs no new progress revision or side effects."""


def _is_assisted(state: StepScaffoldSessionState, sub_answer: str | None) -> bool:
    """An independent round requires unaided first tries throughout."""
    return (
        state.mode == "L0"
        or state.explicit_worked_example_mode
        or state.worked_example_revealed
        or any(state.hint_levels_used.values())
        or sub_answer is not None
        or any(
            a.assisted or a.hint_level_used or a.sub_scaffold_answered or not a.is_correct
            for a in state.attempts
        )
    )


class StepScaffoldRuntime:
    """Deterministic OATutor-style step-scaffold engine for L0/L1/L2 sessions."""

    def __init__(
        self,
        *,
        registry: AtlasRegistry | None = None,
        learning_store: LearningStore | None = None,
        cognition_db_path: Path | None = None,
        user_id: str | None = None,
        workspace_id: str | None = None,
    ) -> None:
        self._registry = registry
        self._learning_store = learning_store
        self._cognition_db_path = Path(cognition_db_path) if cognition_db_path else None
        self._user_id = user_id
        self._workspace_id = workspace_id
        self._sessions: dict[
            str, tuple[StepScaffoldSessionState, StepScaffoldProblemSpec, dict[str, Any]]
        ] = {}
        self._kc_bkt_state: dict[str, dict[str, Any]] = {}
        self._session_lock = threading.RLock()

    @property
    def registry(self) -> AtlasRegistry:
        if self._registry is None:
            self._registry = get_atlas_registry()
        return self._registry

    def _get_kc_safe(self, atlas_kc_id: str) -> AtlasKcSpec | None:
        kc = self.registry.get_kc_or_none(atlas_kc_id)
        if kc is not None:
            return kc
        try:
            return self.registry.get_kc_or_alias(atlas_kc_id)
        except KeyError:
            return None

    def _resolve_problem_spec(
        self,
        atlas_kc_id: str,
        *,
        mode: Literal["L0", "L1", "L2"],
        seed: int | str,
        explicit_spec: StepScaffoldProblemSpec | None = None,
    ) -> tuple[StepScaffoldProblemSpec, dict[str, dict[str, str]]]:
        if explicit_spec is not None:
            return _prepare_problem_spec(explicit_spec, seed=f"{seed}:l2" if mode == "L2" else seed)

        kc = self._get_kc_safe(atlas_kc_id)
        effective_seed: int | str = f"{seed}:l2" if mode == "L2" else seed

        try:
            seed_int = int(seed)
        except (TypeError, ValueError):
            seed_int = 0

        spec = self.registry.get_sub_kc_bank_spec(atlas_kc_id, seed=effective_seed)
        if mode != "L2" and seed_int >= 1:
            base_spec = self.registry.get_sub_kc_bank_spec(atlas_kc_id, seed=0)
            base_stem = base_spec.stem_zh.strip() if base_spec is not None else ""
            candidate_ids = [atlas_kc_id]
            if kc is not None and kc.atlas_kc_id not in candidate_ids:
                candidate_ids.append(kc.atlas_kc_id)
            variant_rows: list[dict[str, Any]] = []
            for cid in candidate_ids:
                variant_rows = offline_tutor_store.get_variant_specs(cid)
                if variant_rows:
                    break
            if variant_rows:
                start_idx = (seed_int - 1) % len(variant_rows)
                for offset in range(len(variant_rows)):
                    v_idx = (start_idx + offset) % len(variant_rows)
                    v_spec = _materialize_variant_row_spec(
                        atlas_kc_id,
                        variant_rows[v_idx],
                        seed=effective_seed,
                        variant_index=v_idx,
                    )
                    if v_spec is not None and (
                        not base_stem or v_spec.stem_zh.strip() != base_stem
                    ):
                        spec = v_spec
                        break
        if mode == "L2" and spec is not None:
            l0_spec = self.registry.get_sub_kc_bank_spec(atlas_kc_id, seed=seed)
            if l0_spec is not None and spec.stem_zh.strip() == l0_spec.stem_zh.strip():
                subject_id = spec.subject_id or (
                    kc.subject_id if kc else atlas_kc_id.split(".", 1)[0]
                )
                unit_id = (
                    kc.unit_id or kc.module_id
                    if kc
                    else (atlas_kc_id.split(".")[1] if "." in atlas_kc_id else "")
                )
                unit_bank = self.registry.load_unit_bank(subject_id, unit_id) if unit_id else {}
                raw_entry = unit_bank.get(atlas_kc_id) if isinstance(unit_bank, dict) else None
                if (
                    isinstance(raw_entry, dict)
                    and str(raw_entry.get("audit_status") or "").strip().lower() != "quarantined"
                    and isinstance(raw_entry.get("unseen_transfer"), dict)
                    and str(raw_entry["unseen_transfer"].get("audit_status") or "").strip().lower()
                    != "quarantined"
                ):
                    transfer_spec = _normalize_raw_transfer_entry(
                        raw_entry["unseen_transfer"],
                        atlas_kc_id=atlas_kc_id,
                        subject_id=subject_id,
                    )
                    if (
                        transfer_spec is not None
                        and transfer_spec.stem_zh.strip() != l0_spec.stem_zh.strip()
                    ):
                        spec = transfer_spec
                if spec.stem_zh.strip() == l0_spec.stem_zh.strip():
                    for idx in range(1, 6):
                        alt = self.registry.get_sub_kc_bank_spec(
                            atlas_kc_id, seed=f"{seed}:l2:alt{idx}"
                        )
                        if alt is not None and alt.stem_zh.strip() != l0_spec.stem_zh.strip():
                            spec = alt
                            break

        if spec is None or (
            mode == "L2"
            and (l0_bank := self.registry.get_sub_kc_bank_spec(atlas_kc_id, seed=seed)) is not None
            and spec.stem_zh.strip() == l0_bank.stem_zh.strip()
        ):
            tmpl_spec = _build_fallback_spec_from_kc_template(
                atlas_kc_id=atlas_kc_id,
                kc=kc,
                mode=mode,
                seed=effective_seed,
            )
            if tmpl_spec is not None:
                spec = tmpl_spec
            elif spec is None and kc is not None:
                spec = _build_fallback_spec_from_ladder(
                    registry=self.registry,
                    atlas_kc_id=atlas_kc_id,
                    kc=kc,
                    mode=mode,
                    seed=seed,
                )

        if spec is None:
            raise KeyError(f"Unable to resolve StepScaffoldProblemSpec for {atlas_kc_id!r}")

        return _prepare_problem_spec(spec, seed=effective_seed)

    def _canonical_kc_id(self, kc_id: str) -> str:
        kc_obj = self._get_kc_safe(kc_id)
        return kc_obj.atlas_kc_id if kc_obj is not None else kc_id

    @staticmethod
    def _matching_lesson_phase_keys(
        progress: LearningProgress,
        atlas_kc_id: str,
        canonical_kc_id: str,
    ) -> list[str]:
        candidates: list[str] = []
        for k in (atlas_kc_id, canonical_kc_id):
            if k and k in progress.lesson_phase_states and k not in candidates:
                candidates.append(k)
        for mod in progress.modules:
            for kp in mod.knowledge_points:
                if kp.atlas_kc_id in {atlas_kc_id, canonical_kc_id} or kp.id in {
                    atlas_kc_id,
                    canonical_kc_id,
                }:
                    if kp.id in progress.lesson_phase_states and kp.id not in candidates:
                        candidates.append(kp.id)
        return candidates

    def _run_with_progress_tx(
        self,
        path_id: str,
        progress: LearningProgress | None,
        fn: Any,
    ) -> dict[str, Any]:
        if progress is not None or self._learning_store is None or not path_id:
            with self._session_lock:
                return fn(progress)
        tx_ctx = self._learning_store.transaction(path_id, create=False)
        try:
            tx = tx_ctx.__enter__()
        except KeyError:
            tx = None
        if tx is None:
            with self._session_lock:
                return fn(None)
        try:
            result = fn(tx.progress)
            if not isinstance(result, _ReplayedStep):
                tx.touch()
        except BaseException as exc:
            tx_ctx.__exit__(type(exc), exc, exc.__traceback__)
            raise
        tx_ctx.__exit__(None, None, None)
        return result

    def _get_or_init_kc_bkt(
        self,
        kc_id: str,
        *,
        progress: LearningProgress | None = None,
    ) -> dict[str, Any]:
        kc_obj = self._get_kc_safe(kc_id)
        canonical_id = kc_obj.atlas_kc_id if kc_obj is not None else kc_id
        entry = self._kc_bkt_state.get(canonical_id) or self._kc_bkt_state.get(kc_id)
        if entry is not None:
            return entry

        p_known = BKT_P_INIT
        verified = 0
        assisted = 0
        last_ts: float | None = None
        stability_days = 1.0
        tier: MasteryTier = "unseen"
        db_had_row = False

        if self._cognition_db_path is not None and self._cognition_db_path.is_file():
            try:
                states = compute_kc_mastery_states(self._cognition_db_path)
                st = (
                    states.get(canonical_id)
                    or states.get(canonical_id.casefold())
                    or states.get(kc_id)
                    or states.get(kc_id.casefold())
                )
                if st:
                    db_had_row = True
                    p_known = float(st.get("p_mastery", BKT_P_INIT))
                    verified = int(st.get("verified_attempts", 0))
                    assisted = int(st.get("assisted_attempts", 0))
                    stability_days = float(st.get("stability_days", 1.0))
                    tier = str(st.get("mastery_tier") or "unseen")  # type: ignore[assignment]
            except Exception:
                pass

        if progress is not None:
            match_ids = {kc_id, canonical_id}
            if kc_obj is not None:
                match_ids.update(kc_obj.legacy_v1_kc_ids)
            for mid in match_ids:
                if mid in progress.mastery_levels:
                    p_known = max(p_known, float(progress.mastery_levels[mid]))
            if not db_had_row:
                for att in progress.quiz_attempts:
                    if att.knowledge_point_id in match_ids:
                        if att.independent and att.is_correct:
                            verified += 1
                        elif not att.independent:
                            assisted += 1
                        att_ts = float(att.timestamp)
                        last_ts = att_ts if last_ts is None else max(last_ts, att_ts)
            if tier == "unseen":
                if any(mid in progress.delayed_recall_verified_kps for mid in match_ids):
                    tier = "verified_mastered"
                elif verified >= 2 and p_known >= 0.85:
                    tier = "provisional_mastered"
                elif any(mid in progress.placement_test_outs for mid in match_ids):
                    tier = "placement_provisional"
                elif verified > 0 or assisted > 0:
                    tier = "practiced_assisted"

        entry = {
            "p_known": p_known,
            "verified_attempts": verified,
            "assisted_attempts": assisted,
            "last_ts": last_ts,
            "stability_days": stability_days,
            "mastery_tier": tier,
        }
        self._kc_bkt_state[canonical_id] = entry
        if kc_id != canonical_id:
            self._kc_bkt_state[kc_id] = entry
        return entry

    def _log_cognitive_evidence(
        self,
        *,
        state: StepScaffoldSessionState,
        spec: StepScaffoldProblemSpec,
        step: ProblemStepSpec,
        attempt_number: int,
        is_correct: bool,
        grading_tier: str,
        hint_level_used: int,
        assisted: bool,
        misconception_code: str,
        confidence: CbmConfidence | None,
        observed_at: float,
    ) -> None:
        if self._cognition_db_path is None:
            return
        try:
            from deeptutor.services.cognition.identity import (
                follow_kc,
                resolve_or_mint_kc,
                scope_keys,
            )
            from deeptutor.services.cognition.schema import (
                ensure_cognition_schema,
                project_stem_atlas_to_cognition,
            )
            from deeptutor.services.cognition.store import append_cognitive_evidence
            from deeptutor.services.storage.sqlite_conn import open_sqlite
        except Exception:
            return

        raw_step_kc_id = step.kc_id or spec.atlas_kc_id
        step_kc_id = self._canonical_kc_id(raw_step_kc_id)
        canonical_obj_id = self._canonical_kc_id(spec.atlas_kc_id)
        try:
            user, workspace = scope_keys(self._user_id, self._workspace_id)
        except Exception:
            user, workspace = "local", "default"

        try:
            with open_sqlite(self._cognition_db_path, timeout=5.0) as conn:
                ensure_cognition_schema(conn)
                resolved_kc = follow_kc(conn, user, workspace, step_kc_id) or follow_kc(
                    conn, user, workspace, step_kc_id.casefold()
                )
                if not resolved_kc:
                    project_stem_atlas_to_cognition(
                        conn,
                        user_id=user,
                        workspace_id=workspace,
                        registry=self.registry,
                        now=observed_at,
                        kc_ids=None if workspace == "default" else [step_kc_id],
                    )
                    resolved_kc = follow_kc(conn, user, workspace, step_kc_id) or follow_kc(
                        conn, user, workspace, step_kc_id.casefold()
                    )
                if not resolved_kc:
                    resolved_kc = resolve_or_mint_kc(
                        conn,
                        workspace_id=workspace,
                        user_id=user,
                        label=step_kc_id,
                        domain_tag=f"stem_atlas:{spec.subject_id}",
                        path_id=state.path_id,
                        objective_id=canonical_obj_id,
                    )

                raw_eid = f"step:{state.session_id}:{step.step_id}:{attempt_number}"
                if len(raw_eid) > 128:
                    digest = hashlib.sha256(raw_eid.encode("utf-8")).hexdigest()[:16]
                    raw_eid = f"step:{state.session_id}:{digest}:{attempt_number}"

                answer_revealed = int(
                    state.mode == "L0" or state.worked_example_revealed or hint_level_used >= 3
                )
                evidence_weight = 0.0 if assisted else 1.0

                append_cognitive_evidence(
                    conn,
                    user_id=user,
                    workspace_id=workspace,
                    event={
                        "event_id": raw_eid,
                        "kc_id": resolved_kc,
                        "source_brain": "mastery_path",
                        "source_ref_id": f"{spec.problem_id}:{step.step_id}",
                        "path_id": state.path_id,
                        "objective_id": canonical_obj_id,
                        "event_kind": "transfer_challenge"
                        if state.mode == "L2"
                        else "quiz_attempt",
                        "is_correct": 1 if is_correct else 0,
                        "score": 1.0 if (is_correct and evidence_weight > 0) else 0.0,
                        "grading_tier": _cognition_grading_tier(grading_tier, step.answer_type),
                        "hint_level": hint_level_used,
                        "answer_revealed": answer_revealed,
                        "is_generative": 1 if step.answer_type != "choice" else 0,
                        "is_closed_book": int(state.mode == "L2" and not assisted),
                        "is_transfer": 1 if state.mode == "L2" else 0,
                        "confidence": confidence or "",
                        "misconception_code": misconception_code,
                        "evidence_weight": evidence_weight,
                        "observed_at": observed_at,
                    },
                )
                conn.commit()
        except Exception:
            # Cognition DB write must never crash interactive step grading
            return

    def _persist_session_to_progress(
        self,
        state: StepScaffoldSessionState,
        *,
        progress: LearningProgress | None = None,
    ) -> None:
        if progress is not None:
            progress.step_scaffold_sessions[state.session_id] = state.model_copy(deep=True)
            return
        if self._learning_store is not None and state.path_id:
            try:
                loaded = self._learning_store.load(state.path_id)
                if loaded is not None:
                    loaded.step_scaffold_sessions[state.session_id] = state.model_copy(deep=True)
                    self._learning_store.save(loaded)
            except Exception:
                return

    def _load_session_entry(
        self,
        session_id: str,
        *,
        path_id: str = "",
        progress: LearningProgress | None = None,
    ) -> tuple[StepScaffoldSessionState, StepScaffoldProblemSpec, dict[str, Any]]:
        cached = self._sessions.get(session_id)
        loaded_progress = progress
        if loaded_progress is None and self._learning_store is not None and path_id:
            loaded_progress = self._learning_store.load(path_id)
        if loaded_progress is None and cached and (not path_id or cached[0].path_id == path_id):
            return cached
        if loaded_progress is not None and session_id in loaded_progress.step_scaffold_sessions:
            # Only the immutable exercise can be cached. Another writer may have
            # completed a step, requested help or revealed the example.
            state = loaded_progress.step_scaffold_sessions[session_id].model_copy(deep=True)
            if path_id and state.path_id != path_id:
                raise KeyError("Step session belongs to another path")
            if (
                cached
                and cached[0].path_id == state.path_id
                and cached[0].problem_id == state.problem_id
            ):
                self._sessions[session_id] = (state, cached[1], cached[2])
                return self._sessions[session_id]
            spec, choice_maps = self._resolve_problem_spec(
                state.atlas_kc_id,
                mode=state.mode,
                seed=state.seed,
            )
            kc = self._get_kc_safe(state.atlas_kc_id)
            meta = {
                "kc": kc,
                "choice_maps": choice_maps,
                "explicit_spec": None,
            }
            self._sessions[session_id] = (state, spec, meta)
            return self._sessions[session_id]

        raise KeyError(f"Unknown step scaffold session: {session_id!r}")

    def _build_session_response(
        self,
        state: StepScaffoldSessionState,
        spec: StepScaffoldProblemSpec,
        kc: AtlasKcSpec | None,
        *,
        progress: LearningProgress | None = None,
    ) -> dict[str, Any]:
        is_chem = _is_chemistry_context(state.subject_id, "")
        completed_set = set(state.completed_step_ids)
        steps_view: list[dict[str, Any]] = []
        for step in spec.steps:
            is_step_done = step.step_id in completed_set
            used_hint = int(state.hint_levels_used.get(step.step_id, 0))
            if state.mode == "L0":
                action_zh = step.action_zh
                why_zh = step.why_zh
                worked_answer: str | None = step.expected_answer
                max_hints = 3
            elif state.mode == "L1":
                action_zh = step.action_zh if is_step_done else ""
                why_zh = step.why_zh if is_step_done else ""
                worked_answer = None
                max_hints = 3
            else:
                action_zh = step.action_zh if is_step_done else ""
                why_zh = step.why_zh if is_step_done else ""
                worked_answer = None
                max_hints = 0

            steps_view.append(
                {
                    "step_id": step.step_id,
                    "step_index": step.step_index,
                    "kc_id": step.kc_id,
                    "prompt_zh": _format_step_display_text(step.prompt_zh, is_chem=is_chem),
                    "prompt_en": normalize_spaced_inline_math(step.prompt_en),
                    "answer_type": step.answer_type,
                    "options": _format_step_options_display(step.options, is_chem=is_chem),
                    "quantity_kind": step.quantity_kind,
                    "enforce_target_unit": step.enforce_target_unit,
                    "unit_suffix": step.unit_suffix,
                    "completed": is_step_done,
                    "hint_level_used": used_hint,
                    "max_hints": max_hints,
                    "action_zh": _format_step_display_text(action_zh, is_chem=is_chem)
                    if action_zh
                    else "",
                    "why_zh": _format_step_display_text(why_zh, is_chem=is_chem) if why_zh else "",
                    "worked_answer": (
                        _format_step_display_text(worked_answer, is_chem=is_chem)
                        if worked_answer is not None
                        else None
                    ),
                }
            )

        rubric_views: list[dict[str, Any]] = []
        for idx, item in enumerate(spec.concept_rubric, start=1):
            point_zh = str(item.get("point_zh") or item.get("text") or "").strip()
            if point_zh:
                rubric_views.append(
                    {
                        "id": str(item.get("id") or f"r{idx}"),
                        "point_zh": _format_step_display_text(point_zh, is_chem=is_chem),
                        "required": bool(item.get("required", True)),
                    }
                )

        bkt_entry = self._get_or_init_kc_bkt(state.atlas_kc_id, progress=progress)
        unit_id = (
            kc.unit_id or kc.module_id
            if kc
            else (state.atlas_kc_id.split(".")[1] if "." in state.atlas_kc_id else "")
        )
        vis_engine = str((kc.visualizer_binding or {}).get("engine") or "") if kc else ""
        vis_tmpl = str((kc.visualizer_binding or {}).get("template_id") or "") if kc else ""
        visualizer_html, _vis_meta = _render_step_visualizer(
            kc,
            spec,
            kc_id=state.atlas_kc_id,
        )

        if bool(visualizer_html and visualizer_html.strip()):
            safe_diagram_svg = ""
        else:
            safe_diagram_svg = ""
            diag_rec = offline_tutor_store.get_diagram_v2(
                state.atlas_kc_id, require_visual_quality=True
            )
            if diag_rec:
                safe_diagram_svg = _sanitize_diagram_svg(str(diag_rec.get("rendered_svg") or ""))
            if not safe_diagram_svg:
                candidate_svg = _sanitize_diagram_svg(getattr(spec, "diagram_svg", ""))
                if (
                    candidate_svg
                    and offline_tutor_store.validate_diagram_v2_visual_quality(candidate_svg)[0]
                ):
                    safe_diagram_svg = candidate_svg
        raw_kc_name = kc.name_zh if kc else state.atlas_kc_id
        remix_available, recommended_remix_seed = self._compute_remix_info(
            state.atlas_kc_id, state.seed, kc=kc
        )
        kaoyan_enrichment = None
        if state.mode != "L2" or state.completed:
            if terms := exponential_remainder(spec):
                kaoyan_enrichment = terms.enrichment(spec)
            else:
                kaoyan_enrichment = _project_kaoyan_enrichment_summary(state.atlas_kc_id)
                if (
                    kaoyan_enrichment is None
                    and kc is not None
                    and kc.atlas_kc_id != state.atlas_kc_id
                ):
                    kaoyan_enrichment = _project_kaoyan_enrichment_summary(kc.atlas_kc_id)

        return {
            "session_id": state.session_id,
            "path_id": state.path_id,
            "problem_id": state.problem_id,
            "atlas_kc_id": state.atlas_kc_id,
            "subject_id": state.subject_id,
            "unit_id": unit_id,
            "kc_name_zh": _format_step_display_text(raw_kc_name, is_chem=is_chem),
            "mode": state.mode,
            "phase": state.phase,
            "discipline_family": discipline_from_subject(state.subject_id),
            "mastery_tier": bkt_entry["mastery_tier"],
            "stem_zh": _format_step_display_text(spec.stem_zh, is_chem=is_chem),
            "stem_en": normalize_spaced_inline_math(spec.stem_en),
            "angle": spec.angle,
            "unseen": state.unseen,
            "explicit_worked_example_mode": state.explicit_worked_example_mode,
            "can_use_hints": state.mode != "L2",
            "cbm_required": state.mode == "L2",
            "current_step_index": state.current_step_index,
            "total_steps": state.total_steps,
            "completed_step_ids": list(state.completed_step_ids),
            "hint_levels_used": dict(state.hint_levels_used),
            "steps": steps_view,
            "concept_rubric": rubric_views,
            "completed": state.completed,
            "independent_pass": state.independent_pass,
            "visualizer_engine": vis_engine,
            "visualizer_template_id": vis_tmpl,
            "visualizer_html": visualizer_html,
            "diagram_svg": safe_diagram_svg,
            "remix_available": remix_available,
            "recommended_remix_seed": recommended_remix_seed,
            "kaoyan_enrichment": kaoyan_enrichment,
        }

    def _compute_remix_info(
        self,
        atlas_kc_id: str,
        current_seed: int | str,
        *,
        kc: AtlasKcSpec | None = None,
    ) -> tuple[bool, int | None]:
        kc_obj = kc or self._get_kc_safe(atlas_kc_id)
        candidate_ids = [atlas_kc_id]
        if kc_obj is not None:
            if kc_obj.atlas_kc_id not in candidate_ids:
                candidate_ids.append(kc_obj.atlas_kc_id)
            for lid in kc_obj.legacy_v1_kc_ids:
                if lid not in candidate_ids:
                    candidate_ids.append(lid)

        has_variants = any(cid in KC_TEMPLATE_REGISTRY for cid in candidate_ids)
        if not has_variants:
            has_variants = any(
                bool(offline_tutor_store.get_variant_specs(cid)) for cid in candidate_ids
            )
        if not has_variants:
            subject_id = (
                kc_obj.subject_id
                if kc_obj is not None
                else (atlas_kc_id.split(".", 1)[0] if "." in atlas_kc_id else "")
            )
            unit_id = (
                (kc_obj.unit_id or kc_obj.module_id)
                if kc_obj is not None
                else (atlas_kc_id.split(".")[1] if atlas_kc_id.count(".") >= 2 else "")
            )
            if subject_id and unit_id:
                unit_bank = self.registry.load_unit_bank(subject_id, unit_id) or {}
                entry = unit_bank.get(atlas_kc_id) or (
                    unit_bank.get(kc_obj.atlas_kc_id) if kc_obj is not None else None
                )
                if isinstance(entry, list):
                    active_items = [
                        item
                        for item in entry
                        if isinstance(item, dict)
                        and str(item.get("audit_status") or "").strip().lower() != "quarantined"
                    ]
                    has_variants = len(active_items) > 1 or any(
                        item.get("variant_pool") is not None for item in active_items
                    )
                elif (
                    isinstance(entry, dict)
                    and str(entry.get("audit_status") or "").strip().lower() != "quarantined"
                ):
                    if entry.get("variant_pool") is not None:
                        has_variants = True
                    elif isinstance(entry.get("variants"), list):
                        active_vars = [
                            item
                            for item in entry["variants"]
                            if isinstance(item, dict)
                            and str(item.get("audit_status") or "").strip().lower() != "quarantined"
                        ]
                        has_variants = len(active_vars) > 1 or any(
                            item.get("variant_pool") is not None for item in active_vars
                        )
                    elif isinstance(entry.get("specs"), list):
                        active_specs = [
                            item
                            for item in entry["specs"]
                            if isinstance(item, dict)
                            and str(item.get("audit_status") or "").strip().lower() != "quarantined"
                        ]
                        has_variants = len(active_specs) > 1 or any(
                            item.get("variant_pool") is not None for item in active_specs
                        )
        if not has_variants:
            return False, None
        try:
            base_seed = int(current_seed)
        except (TypeError, ValueError):
            base_seed = 0
        return True, (base_seed + 1) % 50

    def start_session(
        self,
        *,
        path_id: str = "",
        atlas_kc_id: str,
        mode: Literal["L0", "L1", "L2"] = "L1",
        seed: int | str = 0,
        language: str = "zh",
        session_id: str | None = None,
        progress: LearningProgress | None = None,
        problem_spec: StepScaffoldProblemSpec | None = None,
    ) -> dict[str, Any]:
        return self._run_with_progress_tx(
            path_id,
            progress,
            lambda eff_progress: self._start_session_impl(
                path_id=path_id,
                atlas_kc_id=atlas_kc_id,
                mode=mode,
                seed=seed,
                language=language,
                session_id=session_id,
                progress=eff_progress,
                problem_spec=problem_spec,
            ),
        )

    def _start_session_impl(
        self,
        *,
        path_id: str = "",
        atlas_kc_id: str,
        mode: Literal["L0", "L1", "L2"] = "L1",
        seed: int | str = 0,
        language: str = "zh",
        session_id: str | None = None,
        progress: LearningProgress | None = None,
        problem_spec: StepScaffoldProblemSpec | None = None,
    ) -> dict[str, Any]:
        _ = language
        kc = self._get_kc_safe(atlas_kc_id)
        spec, choice_maps = self._resolve_problem_spec(
            atlas_kc_id,
            mode=mode,
            seed=seed,
            explicit_spec=problem_spec,
        )
        phase: Literal[
            "p1_hook",
            "p2_build",
            "p3_l0_demo",
            "p4_l1_scaffold",
            "p5_l2_transfer",
        ] = (
            "p3_l0_demo"
            if mode == "L0"
            else ("p5_l2_transfer" if mode == "L2" else "p4_l1_scaffold")
        )
        sid = session_id or f"step_{uuid.uuid4().hex[:12]}"
        if sid in self._sessions or (
            progress is not None and sid in progress.step_scaffold_sessions
        ):
            raise ValueError("Start a new session to repeat this exercise.")
        now_ts = time.time()
        state = StepScaffoldSessionState(
            session_id=sid,
            path_id=path_id,
            problem_id=spec.problem_id,
            atlas_kc_id=atlas_kc_id,
            subject_id=spec.subject_id,
            mode=mode,
            phase=phase,
            current_step_index=0,
            total_steps=len(spec.steps),
            hint_levels_used={},
            completed_step_ids=[],
            attempts=[],
            explicit_worked_example_mode=(mode == "L0"),
            unseen=(mode == "L2"),
            completed=False,
            independent_pass=False,
            seed=seed,
            created_at=now_ts,
            updated_at=now_ts,
        )
        self._sessions[sid] = (
            state,
            spec,
            {
                "kc": kc,
                "choice_maps": choice_maps,
                "explicit_spec": problem_spec,
            },
        )
        self._persist_session_to_progress(state, progress=progress)
        return self._build_session_response(state, spec, kc, progress=progress)

    def get_session_view(
        self,
        session_id: str,
        *,
        path_id: str = "",
        progress: LearningProgress | None = None,
    ) -> dict[str, Any]:
        state, spec, meta = self._load_session_entry(session_id, path_id=path_id, progress=progress)
        return self._build_session_response(state, spec, meta.get("kc"), progress=progress)

    def get_active_ps2_anchor(
        self,
        *,
        session_id: str = "",
        path_id: str = "",
        atlas_kc_id: str = "",
        progress: LearningProgress | None = None,
    ) -> dict[str, Any] | None:
        """Return active PS2 step spec, cursor, and latest hit misconception for Block 4."""
        target_sid = session_id
        if not target_sid and progress is not None and progress.step_scaffold_sessions:
            for sid, sess in reversed(list(progress.step_scaffold_sessions.items())):
                if not atlas_kc_id or sess.atlas_kc_id == atlas_kc_id:
                    target_sid = sid
                    break
        if not target_sid:
            return None
        try:
            state, spec, _ = self._load_session_entry(
                target_sid, path_id=path_id, progress=progress
            )
        except KeyError:
            return None
        if not spec.steps:
            return None
        cursor = min(max(0, state.current_step_index), len(spec.steps) - 1)
        hit_code = ""
        for att in reversed(state.attempts):
            if not att.is_correct and att.misconception_code:
                hit_code = att.misconception_code
                break
        return {
            "session_state": state,
            "spec": spec,
            "step": spec.steps[cursor],
            "step_cursor": cursor,
            "hit_misconception_code": hit_code,
        }

    def request_hint(
        self,
        *,
        session_id: str,
        step_id: str,
        level: Literal[1, 2, 3] | None = None,
        sub_answer: str | None = None,
        language: str = "zh",
        path_id: str = "",
        progress: LearningProgress | None = None,
    ) -> dict[str, Any]:
        effective_path_id = path_id or (
            self._sessions[session_id][0].path_id if session_id in self._sessions else ""
        )
        return self._run_with_progress_tx(
            effective_path_id,
            progress,
            lambda eff_progress: self._request_hint_impl(
                session_id=session_id,
                step_id=step_id,
                level=level,
                sub_answer=sub_answer,
                language=language,
                path_id=effective_path_id,
                progress=eff_progress,
            ),
        )

    def _request_hint_impl(
        self,
        *,
        session_id: str,
        step_id: str,
        level: Literal[1, 2, 3] | None = None,
        sub_answer: str | None = None,
        language: str = "zh",
        path_id: str = "",
        progress: LearningProgress | None = None,
    ) -> dict[str, Any]:
        state, spec, meta = self._load_session_entry(session_id, path_id=path_id, progress=progress)
        if state.mode == "L2" or state.phase == "p5_l2_transfer":
            raise HintForbiddenInIndependentModeError(
                "Hints are disabled during L2 independent transfer (p5_l2_transfer)."
            )

        step = next((s for s in spec.steps if s.step_id == step_id), None)
        if step is None:
            raise KeyError(f"Unknown step_id {step_id!r} in session {session_id!r}")

        prev_level = int(state.hint_levels_used.get(step.step_id, 0))
        resolved_level: Literal[1, 2, 3] = (
            level if level in (1, 2, 3) else min(3, prev_level + 1)  # type: ignore[assignment]
        )
        new_max_level = max(prev_level, resolved_level)
        state.hint_levels_used[step.step_id] = new_max_level
        state.updated_at = time.time()

        if progress is not None:
            canonical_kc_id = self._canonical_kc_id(state.atlas_kc_id)
            for lp_key in self._matching_lesson_phase_keys(
                progress, state.atlas_kc_id, canonical_kc_id
            ):
                lp = progress.lesson_phase_states[lp_key]
                lp.hint_level_per_step[step.step_id] = new_max_level

        hint = next((h for h in step.hints if h.level == resolved_level), None)
        if hint is None:
            if resolved_level == 3:
                hint = StepHintLevel(
                    level=3,
                    kind="worked_step",
                    prompt_zh=step.action_zh,
                    prompt_en="",
                )
            elif resolved_level == 2:
                hint = StepHintLevel(
                    level=2,
                    kind="sub_scaffold",
                    prompt_zh="请先核对这一步的关键前提条件是否成立？",
                    sub_answer_type="choice",
                    sub_expected="是",
                    sub_options=["是", "否"],
                )
            else:
                hint = StepHintLevel(
                    level=1,
                    kind="text_hint",
                    prompt_zh=step.why_zh or "仔细审题并核对当前步骤前提。",
                )

        sub_checked: bool | None = None
        sub_correct: bool | None = None
        if resolved_level == 2 and sub_answer is not None and hint.sub_expected:
            kc: AtlasKcSpec | None = meta.get("kc")
            kc_checker = str((kc.verifier_binding or {}).get("checker") or "") if kc else ""
            kc_plugin = str((kc.verifier_binding or {}).get("plugin") or "") if kc else ""
            sub_grade = _grade_step_answer(
                expected_answer=hint.sub_expected,
                user_answer=sub_answer,
                answer_type=hint.sub_answer_type or "short",
                options=hint.sub_options,
                distractor_misconceptions={},
                step_checker=hint.sub_checker,
                kc_default_checker=kc_checker,
                kc_default_plugin=kc_plugin,
                subject_id=spec.subject_id,
                prompt_zh=hint.prompt_zh,
                language=language,
                quantity_kind=hint.quantity_kind,
                enforce_target_unit=hint.enforce_target_unit,
                unit_suffix=hint.unit_suffix,
            )
            sub_checked = True
            sub_correct = sub_grade.is_correct

        worked_step: str | None = None
        why_zh = ""
        if resolved_level == 3 and hint.kind == "worked_step":
            worked_step = hint.prompt_zh or step.action_zh
            why_zh = step.why_zh

        self._persist_session_to_progress(state, progress=progress)
        is_chem_hint = _is_chemistry_context(state.subject_id, "")
        return {
            "session_id": state.session_id,
            "step_id": step.step_id,
            "step_index": step.step_index,
            "level": resolved_level,
            "kind": hint.kind,
            "prompt_zh": _format_step_display_text(hint.prompt_zh, is_chem=is_chem_hint),
            "prompt_en": hint.prompt_en,
            "sub_answer_type": hint.sub_answer_type,
            "sub_options": _format_step_options_display(hint.sub_options, is_chem=is_chem_hint),
            "quantity_kind": hint.quantity_kind,
            "enforce_target_unit": hint.enforce_target_unit,
            "unit_suffix": hint.unit_suffix,
            "sub_answer_checked": sub_checked,
            "sub_answer_correct": sub_correct,
            "worked_step": _format_step_display_text(worked_step, is_chem=is_chem_hint)
            if worked_step is not None
            else None,
            "why_zh": _format_step_display_text(why_zh, is_chem=is_chem_hint) if why_zh else "",
            "hint_level_used": new_max_level,
            "mastery_blocked": True,
        }

    def submit_step(
        self,
        *,
        session_id: str,
        step_id: str,
        answer: str,
        confidence: CbmConfidence | None = None,
        sub_scaffold_answer: str | None = None,
        language: str = "zh",
        path_id: str = "",
        progress: LearningProgress | None = None,
        now: float | None = None,
        include_counterexample_preset: bool = False,
    ) -> dict[str, Any]:
        effective_path_id = path_id or (
            self._sessions[session_id][0].path_id if session_id in self._sessions else ""
        )
        return self._run_with_progress_tx(
            effective_path_id,
            progress,
            lambda eff_progress: self._submit_step_impl(
                session_id=session_id,
                step_id=step_id,
                answer=answer,
                confidence=confidence,
                sub_scaffold_answer=sub_scaffold_answer,
                language=language,
                path_id=effective_path_id,
                progress=eff_progress,
                now=now,
                include_counterexample_preset=include_counterexample_preset,
            ),
        )

    def _submit_step_impl(
        self,
        *,
        session_id: str,
        step_id: str,
        answer: str,
        confidence: CbmConfidence | None = None,
        sub_scaffold_answer: str | None = None,
        language: str = "zh",
        path_id: str = "",
        progress: LearningProgress | None = None,
        now: float | None = None,
        include_counterexample_preset: bool = False,
    ) -> dict[str, Any]:
        # Replaying a receipt never depends on regenerating the original bank/seed.
        saved = progress.step_scaffold_sessions.get(session_id) if progress is not None else None
        if (
            saved is not None
            and saved.path_id == path_id
            and step_id in saved.completed_step_results
        ):
            return _ReplayedStep(copy.deepcopy(saved.completed_step_results[step_id]))

        state, spec, meta = self._load_session_entry(session_id, path_id=path_id, progress=progress)
        if step_id in state.completed_step_ids:
            receipt = state.completed_step_results.get(step_id)
            if receipt is not None:
                return _ReplayedStep(copy.deepcopy(receipt))
            # Legacy snapshots lack full receipts. Acknowledge their saved success
            # without regrading or attributing new mastery or credit.
            previous = next(
                (a for a in state.attempts if a.step_id == step_id and a.is_correct), None
            )
            if previous is None:
                raise ValueError("Completed step has no saved result. Start a new session.")
            return _ReplayedStep(
                session_id=session_id,
                step_id=step_id,
                step_index=previous.step_index,
                is_correct=True,
                next_step_index=state.current_step_index,
                session_completed=state.completed,
                independent_pass=state.independent_pass,
                assisted=_is_assisted(state, None),
                hint_level_used=previous.hint_level_used,
                grading_tier=previous.grading_tier,
                confidence=previous.confidence,
                mastery_updated=False,
                verified_attempts_incremented=False,
                phase=state.phase,
                fire_credited_labels=[],
                fire_credited_kp_ids=[],
            )

        step = next((s for s in spec.steps if s.step_id == step_id), None)
        if step is None:
            raise KeyError(f"Unknown step_id {step_id!r} in session {session_id!r}")
        done = set(state.completed_step_ids)
        pending = next((s for s in spec.steps if s.step_id not in done), None)
        if state.completed or pending is not step:
            raise ValueError("Submit the first unfinished step before continuing.")
        if state.mode == "L2" and confidence is None:
            raise ValueError("CBM confidence ('certain'|'unsure'|'guess') is required in L2 mode.")
        assisted = _is_assisted(state, sub_scaffold_answer)

        kc: AtlasKcSpec | None = meta.get("kc")
        kc_checker = str((kc.verifier_binding or {}).get("checker") or "") if kc else ""
        kc_plugin = str((kc.verifier_binding or {}).get("plugin") or "") if kc else ""

        sub_scaffold_correct: bool | None = None
        if sub_scaffold_answer is not None:
            hint2 = next((h for h in step.hints if h.level == 2), None)
            if hint2 is not None and hint2.sub_expected:
                sub_res = _grade_step_answer(
                    expected_answer=hint2.sub_expected,
                    user_answer=sub_scaffold_answer,
                    answer_type=hint2.sub_answer_type or "short",
                    options=hint2.sub_options,
                    distractor_misconceptions={},
                    step_checker=hint2.sub_checker,
                    kc_default_checker=kc_checker,
                    kc_default_plugin=kc_plugin,
                    subject_id=spec.subject_id,
                    prompt_zh=hint2.prompt_zh,
                    language=language,
                    quantity_kind=hint2.quantity_kind,
                    enforce_target_unit=hint2.enforce_target_unit,
                    unit_suffix=hint2.unit_suffix,
                )
                sub_scaffold_correct = sub_res.is_correct

        grade = _grade_step_answer(
            expected_answer=step.expected_answer,
            user_answer=answer,
            answer_type=step.answer_type,
            options=step.options,
            distractor_misconceptions=step.distractor_misconceptions,
            step_checker=step.checker,
            kc_default_checker=kc_checker,
            kc_default_plugin=kc_plugin,
            subject_id=spec.subject_id,
            prompt_zh=step.prompt_zh,
            language=language,
            quantity_kind=step.quantity_kind,
            enforce_target_unit=step.enforce_target_unit,
            unit_suffix=step.unit_suffix,
        )

        hint_level_used = int(state.hint_levels_used.get(step.step_id, 0))
        ts = float(now) if now is not None else time.time()
        prior_step_attempts = sum(1 for a in state.attempts if a.step_id == step.step_id)
        attempt_number = prior_step_attempts + 1

        record = StepAttemptRecord(
            step_id=step.step_id,
            step_index=step.step_index,
            kc_id=step.kc_id or spec.atlas_kc_id,
            attempt_number=attempt_number,
            user_answer=answer,
            is_correct=grade.is_correct,
            hint_level_used=hint_level_used,
            sub_scaffold_answered=(sub_scaffold_answer is not None),
            assisted=assisted,
            misconception_code=grade.misconception_code,
            grading_tier=grade.grading_tier,
            confidence=confidence,
            timestamp=ts,
        )
        state.attempts.append(record)
        state.updated_at = ts

        if grade.is_correct:
            done.add(step_id)
        state.completed_step_ids = [s.step_id for s in spec.steps if s.step_id in done]
        state.current_step_index = next(
            (i for i, s in enumerate(spec.steps) if s.step_id not in done), len(spec.steps)
        )
        state.completed = state.current_step_index == len(spec.steps)
        state.independent_pass = state.completed and state.mode == "L2" and not assisted

        # The same assistance decision controls BKT, persisted evidence and FIRe.
        target_kc_id = step.kc_id or spec.atlas_kc_id
        canonical_target_kc_id = self._canonical_kc_id(target_kc_id)
        bkt = self._get_or_init_kc_bkt(target_kc_id, progress=progress)
        p_before = float(bkt["p_known"])
        elapsed_days = (
            max(0.0, (ts - float(bkt["last_ts"])) / 86400.0) if bkt["last_ts"] is not None else 0.0
        )
        stability_days = float(bkt.get("stability_days") or 1.0)
        is_gen = step.answer_type != "choice"

        verified_incremented = False
        mastery_updated = False
        if assisted:
            if not grade.is_correct and state.mode != "L0":
                p_down = _bkt_step(
                    p_before,
                    correct=False,
                    elapsed_days=elapsed_days,
                    stability_days=stability_days,
                    is_generative=is_gen,
                    difficulty_b=spec.difficulty_b,
                )
                bkt["p_known"] = min(p_before, p_down)
            if state.mode != "L0":
                bkt["assisted_attempts"] = int(bkt["assisted_attempts"]) + 1
                if bkt["mastery_tier"] in {"unseen", "placement_provisional"}:
                    bkt["mastery_tier"] = "practiced_assisted"
        else:
            p_after = _bkt_step(
                p_before,
                correct=grade.is_correct,
                elapsed_days=elapsed_days,
                stability_days=stability_days,
                is_generative=is_gen,
                difficulty_b=spec.difficulty_b,
            )
            bkt["p_known"] = p_after
            mastery_updated = True
            if grade.is_correct:
                bkt["verified_attempts"] = int(bkt["verified_attempts"]) + 1
                verified_incremented = True
            if (
                state.mode == "L2"
                and grade.is_correct
                and bkt["verified_attempts"] >= 2
                and p_after >= 0.85
            ):
                bkt["mastery_tier"] = "provisional_mastered"
            elif bkt["verified_attempts"] > 0 or bkt["assisted_attempts"] > 0:
                if bkt["mastery_tier"] not in {"provisional_mastered", "verified_mastered"}:
                    bkt["mastery_tier"] = "practiced_assisted"
            if progress is not None:
                progress.mastery_levels[target_kc_id] = p_after
                if canonical_target_kc_id != target_kc_id:
                    progress.mastery_levels[canonical_target_kc_id] = p_after

        bkt["last_ts"] = ts

        if progress is not None and state.mode != "L0":
            progress.quiz_attempts.append(
                QuizAttempt(
                    question_id=f"{spec.problem_id}:{step.step_id}",
                    knowledge_point_id=target_kc_id,
                    user_answer=answer,
                    is_correct=grade.is_correct,
                    independent=not assisted,
                    confidence=confidence,
                    timestamp=ts,
                )
            )
            if not assisted:
                progress.learning_evidence.append(
                    LearningEvidence(
                        evidence_id=f"step:{state.session_id}:{step.step_id}:{attempt_number}",
                        question_id=f"{spec.problem_id}:{step.step_id}",
                        knowledge_point_id=target_kc_id,
                        result="correct" if grade.is_correct else "incorrect",
                        hints_used=hint_level_used,
                        cbm_confidence=confidence,
                        learner_answer=answer,
                        session_id=state.session_id,
                        timestamp=ts,
                    )
                )

        # Write cognitive_evidence_log when cognition DB is configured
        self._log_cognitive_evidence(
            state=state,
            spec=spec,
            step=step,
            attempt_number=attempt_number,
            is_correct=grade.is_correct,
            grading_tier=grade.grading_tier,
            hint_level_used=hint_level_used,
            assisted=assisted,
            misconception_code=grade.misconception_code,
            confidence=confidence,
            observed_at=ts,
        )

        # L2 targeted rollback calculation
        rollback_target_phase: Literal["", "p2_build", "p4_l1_scaffold"] = ""
        rollback_step_index: int | None = None
        if not grade.is_correct and state.mode == "L2":
            is_root = _is_conceptual_root_misconception(grade.misconception_code, kc)
            if is_root:
                rollback_target_phase = "p2_build"
                rollback_step_index = None
            else:
                rollback_target_phase = "p4_l1_scaffold"
                rollback_step_index = step.step_index
            if progress is not None:
                canonical_session_kc_id = self._canonical_kc_id(state.atlas_kc_id)
                for lp_key in self._matching_lesson_phase_keys(
                    progress, state.atlas_kc_id, canonical_session_kc_id
                ):
                    progress.lesson_phase_states[lp_key] = LessonPhaseMachine.rollback_from_l2(
                        progress.lesson_phase_states[lp_key],
                        misconception_code=grade.misconception_code,
                        target_step_index=rollback_step_index,
                        is_conceptual_root=is_root,
                    )

        misc_meta = (
            get_misconception_meta(grade.misconception_code) if grade.misconception_code else None
        )
        misc_tag_zh = (
            humanize_misconception_tag(grade.misconception_code, language="zh")
            if grade.misconception_code
            else ""
        )
        bridge_zh = str((misc_meta or {}).get("bridge_zh") or "").strip()
        bridge_en = str((misc_meta or {}).get("bridge_en") or "").strip()
        if not grade.is_correct and step.step_index == 1 and (terms := exponential_remainder(spec)):
            a = terms.a
            if grade.misconception_code == "chain_rule_missing_inner":
                bridge_zh = (
                    rf"你已经把 $-{a}x$ 求导成了 $-{a}$。再看 $e^{{{a}x}}$："
                    rf"令 $u={a}x$，链式法则给出 $(e^u)'=e^u u'$。这里 $u'$ 是多少？"
                )
                bridge_en = (
                    rf"You differentiated $-{a}x$ correctly. For $e^{{{a}x}}$, set $u={a}x$. "
                    rf"The chain rule gives $(e^u)'=e^u u'$. What is $u'$?"
                )
            elif not grade.misconception_code:
                bridge_zh = (
                    rf"这一步只求分子的导数。分别写出 $e^{{{a}x}}$、$-1$、$-{a}x$ 的导数，再相加。"
                )
                bridge_en = rf"Only differentiate the numerator. Check $e^{{{a}x}}$, $-1$ and $-{a}x$ separately."

        if grade.is_correct:
            feedback_zh = "这一步验证通过，请继续。" if not state.completed else "全部步骤已完成！"
            feedback_en = (
                "Step verified. Keep going." if not state.completed else "All steps completed!"
            )
        else:
            feedback_zh = bridge_zh or "这一步还有小偏差，请检查条件、符号或单位后再试一次。"
            feedback_en = (
                bridge_en or "Not quite right—recheck conditions, signs, or units and try again."
            )

        fire_credited_kp_ids: list[str] = []
        fire_credited_labels: list[str] = []
        if state.independent_pass and progress is not None:
            fire_credited_kp_ids, fire_credited_labels = self._apply_l2_fire_credit(
                progress=progress,
                state=state,
                spec=spec,
                target_kc_id=target_kc_id,
                now=ts,
            )

        intervention_prompt: dict[str, Any] | None = None
        if not grade.is_correct:
            consecutive_misses = 0
            for att in reversed(state.attempts):
                att_kc = att.kc_id or spec.atlas_kc_id
                if att_kc != target_kc_id:
                    break
                if att.is_correct:
                    break
                consecutive_misses += 1
            if consecutive_misses >= 2:
                intervention_prompt = self._build_two_miss_intervention(
                    consecutive_misses=consecutive_misses,
                    target_kc_id=target_kc_id,
                    subject_id=spec.subject_id,
                    kc=kc,
                )

        result_payload: dict[str, Any] = {
            "session_id": state.session_id,
            "step_id": step.step_id,
            "step_index": step.step_index,
            "is_correct": grade.is_correct,
            "sub_scaffold_correct": sub_scaffold_correct,
            "hint_level_used": hint_level_used,
            "misconception_code": grade.misconception_code,
            "misconception_tag_zh": misc_tag_zh,
            "bridge_zh": bridge_zh,
            "bridge_en": bridge_en,
            "feedback_zh": feedback_zh,
            "feedback_en": feedback_en,
            "grading_tier": grade.grading_tier,
            "next_step_index": state.current_step_index,
            "session_completed": state.completed,
            "independent_pass": state.independent_pass,
            "mastery_updated": mastery_updated,
            "mastery_tier": bkt["mastery_tier"],
            "verified_attempts_incremented": verified_incremented,
            "assisted": assisted,
            "phase": state.phase,
            "rollback_target_phase": rollback_target_phase,
            "rollback_step_index": rollback_step_index,
            "confidence": confidence,
            "cbm_quadrant": _compute_cbm_quadrant(confidence, grade.is_correct),
            "fire_credited_labels": fire_credited_labels,
            "fire_credited_kp_ids": fire_credited_kp_ids,
        }
        if intervention_prompt is not None:
            result_payload["intervention_prompt"] = intervention_prompt
        if state.completed:
            try:
                from deeptutor.learning.exam_variants import generate_exam_variants

                is_en_lang = str(language or "zh").strip().lower().startswith("en")
                variant_topic = (
                    (
                        str(getattr(kc, "name_en", "") or "").strip()
                        if is_en_lang and kc is not None
                        else ""
                    )
                    or (str(getattr(kc, "name_zh", "") or "").strip() if kc is not None else "")
                    or (str(spec.stem_en or "").strip() if is_en_lang else "")
                    or str(spec.stem_zh or "").strip()
                    or target_kc_id
                )
                variant_deck = generate_exam_variants(
                    topic=variant_topic,
                    subject_id=spec.subject_id,
                    kc_id=target_kc_id,
                    problem_stem=spec.stem_en if (is_en_lang and spec.stem_en) else spec.stem_zh,
                    language=language,
                )
                result_payload["exam_variants"] = variant_deck.model_dump(mode="python")
            except Exception:  # noqa: BLE001
                pass
        if include_counterexample_preset and not grade.is_correct and grade.misconception_code:
            try:
                from deeptutor.learning.atlas.kit_v2.counterexamples import (
                    get_counterexample_preset,
                )

                preset = get_counterexample_preset(grade.misconception_code)
                if preset is not None:
                    preset["mutates_mastery"] = False
                    result_payload["counterexample_preset"] = preset
            except Exception:  # noqa: BLE001
                pass
        if grade.is_correct:
            state.completed_step_results[step_id] = copy.deepcopy(result_payload)
        self._persist_session_to_progress(state, progress=progress)
        return result_payload

    def _build_two_miss_intervention(
        self,
        *,
        consecutive_misses: int,
        target_kc_id: str,
        subject_id: str,
        kc: AtlasKcSpec | None,
    ) -> dict[str, Any]:
        """Build 2-miss dual-choice intervention without ever auto-calling reveal_worked_example."""
        strict_lock = False
        try:
            from deeptutor.services.settings.interface_settings import get_guidance_policy

            policy = get_guidance_policy()
            strict_lock = bool(policy.get("strict_lock_enabled"))
        except Exception:
            strict_lock = False

        detour_kc_id: str | None = None
        detour_m0_pack_id: str | None = None

        kc_obj = kc or self._get_kc_safe(target_kc_id)
        if kc_obj is not None:
            for pid in kc_obj.prerequisite_ids or ():
                if self.registry.get_kc_or_none(str(pid)) is not None:
                    detour_kc_id = str(pid)
                    break

        try:
            from deeptutor.learning.stem_placement import load_m0_micro_pack

            pack = load_m0_micro_pack(subject_id)
            if isinstance(pack, dict):
                items = [
                    it
                    for it in (pack.get("items") or ())
                    if isinstance(it, dict) and str(it.get("m0_pack_id") or "").strip()
                ]
                matched_pack: dict[str, Any] | None = None
                for it in items:
                    consumers = [
                        str(c).strip()
                        for c in (it.get("consumer_u_calc_kc_ids") or ())
                        if str(c).strip()
                    ]
                    if target_kc_id in consumers:
                        matched_pack = it
                        break
                if matched_pack is not None:
                    detour_m0_pack_id = str(matched_pack["m0_pack_id"]).strip()
                    if detour_kc_id is None:
                        anchor = str(matched_pack.get("anchor_atlas_kc_id") or "").strip()
                        if anchor and self.registry.get_kc_or_none(anchor) is not None:
                            detour_kc_id = anchor
                    if detour_kc_id is None:
                        for rel_kc in matched_pack.get("related_atlas_kc_ids") or ():
                            cand = str(rel_kc or "").strip()
                            if cand and self.registry.get_kc_or_none(cand) is not None:
                                detour_kc_id = cand
                                break
        except Exception:
            pass

        if detour_kc_id is not None and self.registry.get_kc_or_none(detour_kc_id) is None:
            detour_kc_id = None

        detour_available = bool(detour_kc_id or detour_m0_pack_id)
        return {
            "consecutive_misses": int(consecutive_misses),
            "kc_id": target_kc_id,
            "worked_demo_locked": strict_lock,
            "requires_pin": strict_lock,
            "mutates_verified_mastered": False,
            "detour_available": detour_available,
            "detour_kc_id": detour_kc_id,
            "detour_m0_pack_id": detour_m0_pack_id,
            "options": [
                {
                    "id": "worked_demo",
                    "enabled": not strict_lock,
                    "requires_pin": strict_lock,
                    "kc_id": None,
                    "m0_pack_id": None,
                },
                {
                    "id": "detour_1hop",
                    "enabled": detour_available,
                    "requires_pin": False,
                    "kc_id": detour_kc_id,
                    "m0_pack_id": detour_m0_pack_id,
                },
            ],
        }

    def _apply_l2_fire_credit(
        self,
        *,
        progress: LearningProgress,
        state: StepScaffoldSessionState,
        spec: StepScaffoldProblemSpec,
        target_kc_id: str,
        now: float,
    ) -> tuple[list[str], list[str]]:
        """Propagate 2-hop FIRe implicit credit on independent hint-free L2 completion."""
        if progress.path_kind == "project_sprint" or not state.independent_pass:
            return [], []
        if any(int(lvl or 0) > 0 for lvl in (state.hint_levels_used or {}).values()):
            return [], []
        if getattr(state, "worked_example_revealed", False):
            return [], []
        from deeptutor.learning.policy import is_mastered
        from deeptutor.learning.review_strategy import scheduler_for_progress
        from deeptutor.learning.scheduler import SpacedRepetitionScheduler
        from deeptutor.learning.service import should_block_fire_implicit_credit

        kp_by_id: dict[str, KnowledgePoint] = {}
        kp_by_atlas: dict[str, KnowledgePoint] = {}
        for mod in progress.modules:
            for kp in mod.knowledge_points:
                kp_by_id[kp.id] = kp
                if kp.atlas_kc_id:
                    kp_by_atlas[kp.atlas_kc_id] = kp

        source_kp = (
            kp_by_id.get(state.atlas_kc_id)
            or kp_by_atlas.get(state.atlas_kc_id)
            or kp_by_id.get(target_kc_id)
            or kp_by_atlas.get(target_kc_id)
        )
        if source_kp is None:
            return [], []

        def _direct_prereqs(node: KnowledgePoint) -> list[KnowledgePoint]:
            seen_ids: set[str] = set()
            out: list[KnowledgePoint] = []
            cand_ids = list(node.prerequisite_ids or ()) + list(node.atlas_prerequisite_ids or ())
            atlas_node = self._get_kc_safe(node.atlas_kc_id or node.id)
            if atlas_node is not None:
                cand_ids.extend(atlas_node.prerequisite_ids or ())
            for pid in cand_ids:
                tgt = kp_by_id.get(pid) or kp_by_atlas.get(pid)
                if tgt is not None and tgt.id != node.id and tgt.id not in seen_ids:
                    seen_ids.add(tgt.id)
                    out.append(tgt)
            return out

        weights_by_kp: dict[str, tuple[float, int]] = {}
        for p1 in _direct_prereqs(source_kp):
            w_prev, h_prev = weights_by_kp.get(p1.id, (0.0, 99))
            weights_by_kp[p1.id] = (w_prev + 0.40, min(h_prev, 1))
            for p2 in _direct_prereqs(p1):
                if p2.id == source_kp.id or p2.id == p1.id:
                    continue
                w2_prev, h2_prev = weights_by_kp.get(p2.id, (0.0, 99))
                weights_by_kp[p2.id] = (w2_prev + 0.15, min(h2_prev, 2))

        if not weights_by_kp:
            return [], []

        try:
            scheduler = scheduler_for_progress(progress)
        except Exception:
            scheduler = SpacedRepetitionScheduler(desired_retention=progress.desired_retention)

        credited_kp_ids: list[str] = []
        credited_labels: list[str] = []
        applied_events: list[
            tuple[KnowledgePoint, LearningEvidence, float, float, float, int, int]
        ] = []

        for kp_id, (raw_w, min_hop) in weights_by_kp.items():
            w_eff = round(min(0.60, raw_w), 6)
            if w_eff <= 0.0:
                continue
            kp_u = kp_by_id.get(kp_id)
            if kp_u is None:
                continue
            mastered_flag = (
                is_mastered(progress, kp_u)
                or kp_u.id in progress.delayed_recall_verified_kps
                or (
                    bool(kp_u.atlas_kc_id)
                    and kp_u.atlas_kc_id in progress.delayed_recall_verified_kps
                )
            )
            if not mastered_flag:
                continue
            if int(progress.review_decay_warnings.get(kp_id, 0) or 0) >= 2:
                continue
            rep_state = progress.repetition_states.get(kp_id) or (
                progress.repetition_states.get(kp_u.atlas_kc_id) if kp_u.atlas_kc_id else None
            )
            if rep_state is None or rep_state.scheduled_after_failure:
                continue
            if rep_state.review_count < 1 and rep_state.last_review_at is None:
                continue
            fire_blocked, _, _ = should_block_fire_implicit_credit(
                rep_state, progress, kp_id, scheduler, now=now
            )
            if fire_blocked:
                continue

            prev_ts = rep_state.last_fire_credit_at
            prev_due = float(rep_state.next_review_at)
            prev_s = float(rep_state.stability)
            prev_imp = int(rep_state.consecutive_implicit_count or 0)
            fire_ev = LearningEvidence(
                evidence_id=f"fire_{state.session_id}_{kp_id}",
                question_id=spec.problem_id,
                knowledge_point_id=kp_id,
                timestamp=now,
                source="fire_implicit",
                assessment_type="review",
                result="correct",
                quality=1.0,
                fire_source_question_id=spec.problem_id,
                fire_source_kp_id=source_kp.id,
                fire_gamma=w_eff,
                fire_hop=min_hop,
                session_id=state.session_id,
            )
            scheduler.apply_fire_credit(rep_state, kp_u.type, fire_ev, now=now)
            if rep_state.last_fire_credit_at == now and rep_state.last_fire_credit_at != prev_ts:
                progress.learning_evidence.append(fire_ev)
                credited_kp_ids.append(kp_id)
                label = str(kp_u.name or kp_u.atlas_kc_id or kp_id).strip()
                if label and label not in credited_labels:
                    credited_labels.append(label)
                applied_events.append(
                    (
                        kp_u,
                        fire_ev,
                        prev_due,
                        float(rep_state.next_review_at),
                        prev_s,
                        prev_imp,
                        int(rep_state.consecutive_implicit_count or 0),
                    )
                )

        if (
            applied_events
            and self._cognition_db_path is not None
            and self._cognition_db_path.is_file()
        ):
            self._persist_fire_sqlite_events(
                progress=progress,
                state=state,
                source_kp=source_kp,
                applied_events=applied_events,
                now=now,
            )

        return credited_kp_ids, credited_labels

    def _persist_fire_sqlite_events(
        self,
        *,
        progress: LearningProgress,
        state: StepScaffoldSessionState,
        source_kp: KnowledgePoint,
        applied_events: list[
            tuple[KnowledgePoint, LearningEvidence, float, float, float, int, int]
        ],
        now: float,
    ) -> None:
        if self._cognition_db_path is None:
            return
        try:
            from deeptutor.services.cognition.identity import (
                follow_kc,
                resolve_or_mint_kc,
                scope_keys,
            )
            from deeptutor.services.cognition.practice import scoped_event_id
            from deeptutor.services.cognition.schema import ensure_cognition_schema
            from deeptutor.services.cognition.store import append_cognitive_evidence
            from deeptutor.services.storage.sqlite_conn import open_sqlite
        except Exception:
            return

        try:
            user, workspace = scope_keys(self._user_id, self._workspace_id)
        except Exception:
            user, workspace = "local", "default"

        try:
            with open_sqlite(self._cognition_db_path, timeout=5.0) as conn:
                conn.execute("PRAGMA foreign_keys = ON")
                ensure_cognition_schema(conn)

                has_nb = (
                    conn.execute(
                        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='notebook_entries'"
                    ).fetchone()
                    is not None
                )
                has_fire_tbl = (
                    conn.execute(
                        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='practice_implicit_credit_events'"
                    ).fetchone()
                    is not None
                )

                def _find_notebook_entry_id(kp_obj: KnowledgePoint) -> int | None:
                    if not has_nb:
                        return None
                    cand = [
                        str(x).strip().casefold()
                        for x in (kp_obj.id, kp_obj.atlas_kc_id)
                        if str(x or "").strip()
                    ]
                    if not cand:
                        return None
                    placeholders = ",".join("?" for _ in cand)
                    row = conn.execute(
                        f"SELECT id FROM notebook_entries WHERE LOWER(TRIM(knowledge_point_id)) IN ({placeholders}) ORDER BY id DESC LIMIT 1",  # nosec B608
                        cand,
                    ).fetchone()
                    return int(row[0]) if row is not None else None

                src_entry_id = _find_notebook_entry_id(source_kp)
                for kp_u, fire_ev, prev_due, new_due, prev_s, prev_imp, new_imp in applied_events:
                    raw_tgt_kc = kp_u.atlas_kc_id or kp_u.id
                    resolved_kc = follow_kc(conn, user, workspace, raw_tgt_kc) or follow_kc(
                        conn, user, workspace, raw_tgt_kc.casefold()
                    )
                    if not resolved_kc:
                        resolved_kc = resolve_or_mint_kc(
                            conn,
                            workspace_id=workspace,
                            user_id=user,
                            label=raw_tgt_kc,
                            domain_tag=f"stem_atlas:{state.subject_id}",
                            path_id=state.path_id,
                            objective_id=kp_u.id,
                        )
                    append_cognitive_evidence(
                        conn,
                        user_id=user,
                        workspace_id=workspace,
                        event={
                            "event_id": scoped_event_id(
                                user, workspace, "fire_step", (state.session_id, kp_u.id)
                            ),
                            "kc_id": resolved_kc,
                            "source_brain": "fire_implicit",
                            "source_ref_id": fire_ev.evidence_id,
                            "path_id": state.path_id,
                            "objective_id": kp_u.id,
                            "event_kind": "fire_credit",
                            "evidence_weight": fire_ev.fire_gamma,
                            "observed_at": float(now),
                        },
                    )
                    if has_fire_tbl and src_entry_id is not None:
                        tgt_entry_id = _find_notebook_entry_id(kp_u)
                        if tgt_entry_id is not None and tgt_entry_id != src_entry_id:
                            rep_state = progress.repetition_states.get(kp_u.id)
                            new_s = float(rep_state.stability) if rep_state is not None else prev_s
                            eff_anchor = (
                                rep_state.effective_anchor_at if rep_state is not None else None
                            )
                            conn.execute(
                                """
                                INSERT INTO practice_implicit_credit_events(
                                    source_entry_id, target_entry_id, prereq_kp_id, gamma,
                                    prev_due_at, new_due_at, credited_at, source_request_id,
                                    hop_depth, new_effective_anchor_at,
                                    prev_stability, new_stability, prev_implicit_count, new_implicit_count
                                ) SELECT ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
                                WHERE NOT EXISTS (
                                    SELECT 1 FROM practice_implicit_credit_events
                                    WHERE source_request_id=? AND target_entry_id=?
                                )
                                """,
                                (
                                    src_entry_id,
                                    tgt_entry_id,
                                    kp_u.atlas_kc_id or kp_u.id,
                                    fire_ev.fire_gamma,
                                    prev_due,
                                    new_due,
                                    float(now),
                                    fire_ev.evidence_id,
                                    fire_ev.fire_hop,
                                    eff_anchor,
                                    prev_s,
                                    new_s,
                                    prev_imp,
                                    new_imp,
                                    fire_ev.evidence_id,
                                    tgt_entry_id,
                                ),
                            )
                conn.commit()
        except Exception:
            return

    def reveal_worked_example(
        self,
        session_id: str,
        *,
        reason: Literal["stuck", "compare_method", "quick_review"] = "stuck",
        language: str = "zh",
        path_id: str = "",
        progress: LearningProgress | None = None,
        now: float | None = None,
    ) -> dict[str, Any]:
        """Reveal zero-shame worked example without mutating FSRS or verified_mastered."""
        from deeptutor.services.settings.interface_settings import get_guidance_policy

        policy = get_guidance_policy()
        if bool(policy.get("strict_lock_enabled")):
            raise StrictLockActiveError(
                requires_pin=bool(policy.get("strict_lock_has_pin")),
            )

        effective_path_id = path_id or (
            self._sessions[session_id][0].path_id if session_id in self._sessions else ""
        )
        return self._run_with_progress_tx(
            effective_path_id,
            progress,
            lambda eff_progress: self._reveal_worked_example_impl(
                session_id=session_id,
                reason=reason,
                language=language,
                path_id=effective_path_id,
                progress=eff_progress,
                now=now,
            ),
        )

    def _reveal_worked_example_impl(
        self,
        *,
        session_id: str,
        reason: str,
        language: str,
        path_id: str,
        progress: LearningProgress | None,
        now: float | None,
    ) -> dict[str, Any]:
        _ = language
        state, spec, meta = self._load_session_entry(session_id, path_id=path_id, progress=progress)
        ts = float(now) if now is not None else time.time()
        if not state.completed:
            state.independent_pass = False
        state.worked_example_revealed = True
        state.updated_at = ts

        kp_key = state.atlas_kc_id or spec.problem_id
        view_count = 1
        if progress is not None:
            prev_entry = progress.worked_example_viewed.get(kp_key)
            prev_count = int(prev_entry.get("count", 0)) if isinstance(prev_entry, dict) else 0
            view_count = prev_count + 1
            progress.worked_example_viewed[kp_key] = {
                "count": view_count,
                "last_viewed_at": ts,
                "last_problem_id": spec.problem_id,
                "last_session_id": state.session_id,
                "reason": reason,
            }
        self._persist_session_to_progress(state, progress=progress)

        is_chem_worked = _is_chemistry_context(state.subject_id, "")
        worked_steps: list[dict[str, Any]] = []
        final_text = str(spec.final_answer or "").strip()
        final_answer_md = _format_step_display_text(final_text, is_chem=is_chem_worked)
        for index, s in enumerate(spec.steps):
            raw_answer = str(s.expected_answer or "").strip()
            answer_text = raw_answer
            step_ans = raw_answer
            if (
                s.answer_type == "choice"
                and isinstance(s.options, dict)
                and raw_answer in s.options
            ):
                answer_text = str(s.options[raw_answer]).strip()
                step_ans = f"{raw_answer}. {answer_text}"
            formatted_ans = (
                _worked_scientific_number(raw_answer) if s.answer_type == "numeric" else ""
            )
            if step_ans and not formatted_ans:
                if "$" in step_ans or "\\(" in step_ans or "\\[" in step_ans:
                    formatted_ans = _format_step_display_text(step_ans, is_chem=is_chem_worked)
                elif (
                    s.answer_type != "choice"
                    and not re.search(r"[\u4e00-\u9fff]", step_ans)
                    and step_ans.lower() not in {"true", "false", "yes", "no"}
                    and (
                        re.fullmatch(
                            r"[-+]?\d+(?:\.\d+)?(?:\s*/\s*\d+(?:\.\d+)?)?(?:\s*%|e[-+]?\d+)?",
                            step_ans,
                            re.IGNORECASE,
                        )
                        or (
                            len(step_ans) <= 48
                            and re.fullmatch(
                                r"[A-Za-z0-9\\^_{}()\[\].,+\-*/=<>≤≥≠±×÷·πθλμσ∞%\s]+",
                                step_ans,
                            )
                            and len(
                                [
                                    w
                                    for w in re.findall(r"[A-Za-z]{3,}", step_ans)
                                    if w.lower()
                                    not in {
                                        "sin",
                                        "cos",
                                        "tan",
                                        "cot",
                                        "sec",
                                        "csc",
                                        "log",
                                        "ln",
                                        "exp",
                                        "det",
                                        "rank",
                                        "mod",
                                        "lim",
                                        "min",
                                        "max",
                                        "sup",
                                        "inf",
                                        "var",
                                        "cov",
                                        "std",
                                        "sqrt",
                                        "frac",
                                        "pi",
                                    }
                                ]
                            )
                            <= 1
                            and (
                                bool(re.search(r"[0-9\\^_{}=<>≤≥≠±×÷·+\-*/]", step_ans))
                                or len(step_ans) <= 6
                            )
                        )
                    )
                ):
                    formatted_ans = _format_step_display_text(
                        f"${step_ans}$", is_chem=is_chem_worked
                    )
                else:
                    formatted_ans = _format_step_display_text(step_ans, is_chem=is_chem_worked)
            action_txt = _format_step_display_text(s.action_zh, is_chem=is_chem_worked)
            # A choice may already be the entire action. Retain the shuffled
            # letter with its answer and show any independent reasoning above it.
            if s.answer_type == "choice" and _same_worked_text(action_txt, answer_text):
                action_txt = ""
            if index == len(spec.steps) - 1 and formatted_ans and final_text:
                if (
                    _same_worked_text(final_text, answer_text)
                    or _same_worked_text(final_text, step_ans)
                    or (
                        s.answer_type == "choice"
                        and s.unit_suffix
                        and answer_text == f"{final_text} {s.unit_suffix}"
                    )
                ):
                    final_answer_md = formatted_ans
                    formatted_ans = ""
                elif (
                    s.answer_type == "numeric"
                    and s.unit_suffix
                    and final_text == f"{raw_answer} {s.unit_suffix}"
                ):
                    final_answer_md = f"{formatted_ans} {s.unit_suffix}"
                    formatted_ans = ""
            derivation_parts = [
                part
                for part in (
                    action_txt,
                    f"参考结果：{formatted_ans}" if formatted_ans else "",
                )
                if part
            ]
            title_zh = (
                _format_step_display_text(s.prompt_zh, is_chem=is_chem_worked)
                or f"第 {s.step_index} 步"
            )
            worked_steps.append(
                {
                    "step_index": s.step_index,
                    "title_zh": title_zh[:160],
                    "derivation_markdown": "\n\n".join(derivation_parts) or title_zh,
                    "formula_latex": None,
                    "pitfall_note_zh": _format_step_display_text(s.why_zh, is_chem=is_chem_worked)
                    or None,
                }
            )

        if not final_answer_md and worked_steps:
            final_answer_md = worked_steps[-1]["derivation_markdown"]
        remix_available, recommended_remix_seed = self._compute_remix_info(
            state.atlas_kc_id, state.seed, kc=meta.get("kc")
        )
        return {
            "session_id": state.session_id,
            "kp_id": state.atlas_kc_id,
            "problem_id": spec.problem_id,
            "worked_example_steps": worked_steps,
            "final_answer_markdown": final_answer_md,
            "worked_example_view_count": view_count,
            "independent_pass": False,
            "mutates_verified_mastered": False,
            "mutates_fsrs": False,
            "remix_available": remix_available,
            "recommended_remix_seed": recommended_remix_seed,
        }

    def submit_learner_intake(
        self,
        *,
        path_id: str,
        claimed_known_kc_ids: list[str] | tuple[str, ...] = (),
        study_pace_mode: Literal["exam_sprint", "systematic"] = "systematic",
        target_exam_date: str | None = None,
        weekly_minutes_budget: int = 180,
        skipped: bool = False,
        progress: LearningProgress | None = None,
    ) -> dict[str, Any]:
        """Record 10s learner self-report overrides without polluting FSRS or verified_mastered."""
        _ = target_exam_date, weekly_minutes_budget
        return self._run_with_progress_tx(
            path_id,
            progress,
            lambda eff_progress: self._submit_learner_intake_impl(
                path_id=path_id,
                claimed_known_kc_ids=claimed_known_kc_ids,
                study_pace_mode=study_pace_mode,
                skipped=skipped,
                progress=eff_progress,
            ),
        )

    def _submit_learner_intake_impl(
        self,
        *,
        path_id: str,
        claimed_known_kc_ids: list[str] | tuple[str, ...],
        study_pace_mode: Literal["exam_sprint", "systematic"],
        skipped: bool,
        progress: LearningProgress | None,
    ) -> dict[str, Any]:
        if progress is None:
            raise KeyError(f"Mastery topic not found: {path_id!r}")
        from deeptutor.learning.policy import is_assessed_mastered, next_objective

        kp_by_id: dict[str, KnowledgePoint] = {}
        kp_by_atlas: dict[str, KnowledgePoint] = {}
        first_kp: KnowledgePoint | None = None
        for mod in progress.modules:
            for kp in mod.knowledge_points:
                if first_kp is None:
                    first_kp = kp
                kp_by_id[kp.id] = kp
                if kp.atlas_kc_id:
                    kp_by_atlas[kp.atlas_kc_id] = kp

        applied_count = 0
        if not skipped:
            for raw_id in claimed_known_kc_ids:
                cid = str(raw_id or "").strip()
                if not cid:
                    continue
                kp = kp_by_id.get(cid) or kp_by_atlas.get(cid)
                if kp is None:
                    continue
                already_verified = (
                    is_assessed_mastered(progress, kp)
                    or kp.id in progress.delayed_recall_verified_kps
                    or (
                        bool(kp.atlas_kc_id)
                        and kp.atlas_kc_id in progress.delayed_recall_verified_kps
                    )
                )
                if already_verified:
                    continue
                progress.learner_mastery_overrides[kp.id] = LearnerMasteryOverride(
                    knowledge_point_id=kp.id,
                    note=f"intake:{study_pace_mode}",
                )
                applied_count += 1

        nxt = next_objective(progress)
        rec_id = str(nxt.knowledge_point_id or (first_kp.id if first_kp else "") or "")
        rec_title = str(nxt.knowledge_point_name or (first_kp.name if first_kp else "") or "")
        rec_href = f"/learning/mastery/{path_id}" + (f"?kp={rec_id}" if rec_id else "")
        next_kst = not bool(progress.placement_completed) and bool(progress.atlas_subject_id)
        return {
            "path_id": path_id,
            "applied_override_count": applied_count,
            "mastery_source": "learner_self_report",
            "mutates_verified_mastered": False,
            "mutates_fsrs": False,
            "recommended_first_kp_id": rec_id,
            "recommended_first_kp_title": rec_title,
            "recommended_entry_href": rec_href,
            "next_kst_placement_available": next_kst,
        }


# ── Module-Level Service Functions for Stage 1.2 FastAPI Routers ──────────

_DEFAULT_RUNTIME = StepScaffoldRuntime()


def _resolve_runtime(
    runtime: StepScaffoldRuntime | None = None,
    *,
    learning_store: LearningStore | None = None,
    cognition_db_path: Path | None = None,
    registry: AtlasRegistry | None = None,
) -> StepScaffoldRuntime:
    if runtime is not None:
        return runtime
    if learning_store is None and cognition_db_path is None and registry is None:
        return _DEFAULT_RUNTIME
    return StepScaffoldRuntime(
        registry=registry,
        learning_store=learning_store or LearningStore(),
        cognition_db_path=cognition_db_path,
    )


def start_step_scaffold_session(
    *,
    path_id: str = "",
    atlas_kc_id: str,
    mode: Literal["L0", "L1", "L2"] = "L1",
    seed: int | str = 0,
    language: str = "zh",
    session_id: str | None = None,
    progress: LearningProgress | None = None,
    problem_spec: StepScaffoldProblemSpec | None = None,
    runtime: StepScaffoldRuntime | None = None,
    learning_store: LearningStore | None = None,
    cognition_db_path: Path | None = None,
    registry: AtlasRegistry | None = None,
) -> dict[str, Any]:
    rt = _resolve_runtime(
        runtime,
        learning_store=learning_store,
        cognition_db_path=cognition_db_path,
        registry=registry,
    )
    return rt.start_session(
        path_id=path_id,
        atlas_kc_id=atlas_kc_id,
        mode=mode,
        seed=seed,
        language=language,
        session_id=session_id,
        progress=progress,
        problem_spec=problem_spec,
    )


def get_step_scaffold_session(
    session_id: str,
    *,
    path_id: str = "",
    progress: LearningProgress | None = None,
    runtime: StepScaffoldRuntime | None = None,
    learning_store: LearningStore | None = None,
    cognition_db_path: Path | None = None,
    registry: AtlasRegistry | None = None,
) -> dict[str, Any]:
    rt = _resolve_runtime(
        runtime,
        learning_store=learning_store,
        cognition_db_path=cognition_db_path,
        registry=registry,
    )
    return rt.get_session_view(session_id, path_id=path_id, progress=progress)


def submit_step_scaffold_answer(
    *,
    session_id: str,
    step_id: str,
    answer: str,
    confidence: CbmConfidence | None = None,
    sub_scaffold_answer: str | None = None,
    language: str = "zh",
    path_id: str = "",
    progress: LearningProgress | None = None,
    now: float | None = None,
    include_counterexample_preset: bool = False,
    runtime: StepScaffoldRuntime | None = None,
    learning_store: LearningStore | None = None,
    cognition_db_path: Path | None = None,
    registry: AtlasRegistry | None = None,
) -> dict[str, Any]:
    rt = _resolve_runtime(
        runtime,
        learning_store=learning_store,
        cognition_db_path=cognition_db_path,
        registry=registry,
    )
    return rt.submit_step(
        session_id=session_id,
        step_id=step_id,
        answer=answer,
        confidence=confidence,
        sub_scaffold_answer=sub_scaffold_answer,
        language=language,
        path_id=path_id,
        progress=progress,
        now=now,
        include_counterexample_preset=include_counterexample_preset,
    )


def get_counterexample_for_step_result(result: Mapping[str, Any] | None) -> dict[str, Any] | None:
    """Resolve the matching read-only counterexample preset for a wrong step result (0 mastery mutation)."""
    if not isinstance(result, Mapping) or result.get("is_correct"):
        return None
    embedded = result.get("counterexample_preset")
    if isinstance(embedded, Mapping):
        preset = copy.deepcopy(dict(embedded))
        preset["mutates_mastery"] = False
        return preset
    code = str(result.get("misconception_code") or "").strip()
    if not code:
        return None
    try:
        from deeptutor.learning.atlas.kit_v2.counterexamples import get_counterexample_preset

        return get_counterexample_preset(code)
    except Exception:  # noqa: BLE001
        return None


def request_step_scaffold_hint(
    *,
    session_id: str,
    step_id: str,
    level: Literal[1, 2, 3] | None = None,
    sub_answer: str | None = None,
    language: str = "zh",
    path_id: str = "",
    progress: LearningProgress | None = None,
    runtime: StepScaffoldRuntime | None = None,
    learning_store: LearningStore | None = None,
    cognition_db_path: Path | None = None,
    registry: AtlasRegistry | None = None,
) -> dict[str, Any]:
    rt = _resolve_runtime(
        runtime,
        learning_store=learning_store,
        cognition_db_path=cognition_db_path,
        registry=registry,
    )
    return rt.request_hint(
        session_id=session_id,
        step_id=step_id,
        level=level,
        sub_answer=sub_answer,
        language=language,
        path_id=path_id,
        progress=progress,
    )


def reveal_step_scaffold_worked_example(
    session_id: str,
    *,
    reason: Literal["stuck", "compare_method", "quick_review"] = "stuck",
    language: str = "zh",
    path_id: str = "",
    progress: LearningProgress | None = None,
    now: float | None = None,
    runtime: StepScaffoldRuntime | None = None,
    learning_store: LearningStore | None = None,
    cognition_db_path: Path | None = None,
    registry: AtlasRegistry | None = None,
) -> dict[str, Any]:
    rt = _resolve_runtime(
        runtime,
        learning_store=learning_store,
        cognition_db_path=cognition_db_path,
        registry=registry,
    )
    return rt.reveal_worked_example(
        session_id,
        reason=reason,
        language=language,
        path_id=path_id,
        progress=progress,
        now=now,
    )


def submit_learner_intake_for_path(
    *,
    path_id: str,
    claimed_known_kc_ids: list[str] | tuple[str, ...] = (),
    study_pace_mode: Literal["exam_sprint", "systematic"] = "systematic",
    target_exam_date: str | None = None,
    weekly_minutes_budget: int = 180,
    skipped: bool = False,
    progress: LearningProgress | None = None,
    runtime: StepScaffoldRuntime | None = None,
    learning_store: LearningStore | None = None,
    cognition_db_path: Path | None = None,
    registry: AtlasRegistry | None = None,
) -> dict[str, Any]:
    rt = _resolve_runtime(
        runtime,
        learning_store=learning_store,
        cognition_db_path=cognition_db_path,
        registry=registry,
    )
    return rt.submit_learner_intake(
        path_id=path_id,
        claimed_known_kc_ids=claimed_known_kc_ids,
        study_pace_mode=study_pace_mode,
        target_exam_date=target_exam_date,
        weekly_minutes_budget=weekly_minutes_budget,
        skipped=skipped,
        progress=progress,
    )


__all__ = [
    "HintForbiddenInIndependentModeError",
    "StepScaffoldRuntime",
    "StrictLockActiveError",
    "get_counterexample_for_step_result",
    "get_step_scaffold_session",
    "request_step_scaffold_hint",
    "reveal_step_scaffold_worked_example",
    "start_step_scaffold_session",
    "submit_learner_intake_for_path",
    "submit_step_scaffold_answer",
]
