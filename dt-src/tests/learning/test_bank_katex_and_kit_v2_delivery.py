"""Permanent blocking CI tests for bank KaTeX hygiene, Kit v2 delivery, diagram_svg XSS, and 50-seed regressions."""

from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any

import deeptutor.learning.atlas as _atlas_pkg
from deeptutor.api.contracts.responses.mastery import StepScaffoldSessionResponse
from deeptutor.learning.atlas import get_atlas_registry
from deeptutor.learning.atlas.html_templates import (
    KIT_V2_TEMPLATE_IDS,
    TEMPLATE_BUILDERS,
    render_visualizer_template,
)
from deeptutor.learning.models import ProblemStepSpec, StepHintLevel, StepScaffoldProblemSpec
from deeptutor.services.practice.step_scaffold_runtime import (
    StepScaffoldRuntime,
    _grade_step_answer,
    _normalize_raw_transfer_entry,
)

_BANKS_DIR = Path(_atlas_pkg.__file__).resolve().parent / "banks"

_CHEM_CROSS_SUBJECT_LEAK = "混淆反应条件或忽略粒子守恒约束"
_STRICT_FIGURE_REF_RE = re.compile(
    r"(?:如图(?:所示)?|见(?:下|右)图|如下?图(?:所示)?|在下图中|如下图所示|as\s+shown\s+in\s+the\s+figure)",
    re.IGNORECASE,
)
_SVG_XSS_RE = re.compile(
    r"<script\b|<foreignObject\b|\bon\w+\s*=|javascript:|https?://|"
    r"data:image/svg\+xml|&#(?:\d+|x[0-9a-fA-F]+);|<set\b[^>]*\battributeName\s*=\s*[\"']?on",
    re.IGNORECASE,
)
_W3C_XMLNS_ATTR_RE = re.compile(
    r"""(?<=\s)xmlns(?::xlink)?\s*=\s*(?:"https?://www\.w3\.org/(?:2000/svg|1999/xlink)"|'https?://www\.w3\.org/(?:2000/svg|1999/xlink)')""",
    re.IGNORECASE,
)
_CONTROL_CHAR_CORRUPTION_RE = re.compile(r"[\t\r\b\f\a\v]|\n(?:eq\b|abla\b|ewline\b)")
_CURRENCY_NON_MATH_OPS_RE = re.compile(r"[\\^_{}=<>|()\[\]±×÷·+\-*/:'%]")


def _looks_like_currency_prose(inner: str, *, is_tight: bool = False) -> bool:
    s = inner.strip()
    if not s or not s[0].isdigit():
        return False
    if _CURRENCY_NON_MATH_OPS_RE.search(s):
        return False
    if re.fullmatch(r"-?\d+(?:\.\d+)?(?:\s*,\s*-?\d+(?:\.\d+)?)+", s):
        return False
    if is_tight and not re.search(r"[\u4e00-\u9fff]", s):
        return False
    return bool(re.search(r"[\s\u4e00-\u9fff]", s))


def _find_spaced_inline_math(text: str) -> list[str]:
    """Independent black-box detector for spaced `$ ... $` inline math spans."""
    raw = str(text or "")
    if "$" not in raw:
        return []
    hits: list[str] = []
    i = 0
    n = len(raw)
    while i < n:
        if raw.startswith("```", i):
            end = raw.find("```", i + 3)
            i = (end + 3) if end != -1 else (i + 3)
            continue
        if raw[i] == "`":
            k = 1
            while i + k < n and raw[i + k] == "`":
                k += 1
            fence = "`" * k
            end = raw.find(fence, i + k)
            if end != -1 and "\n" not in raw[i + k : end]:
                i = end + k
                continue
            i += k
            continue
        if raw[i] == "\\" and i + 1 < n:
            i += 2
            continue
        if raw.startswith("$$", i):
            j = i + 2
            end_d = -1
            while j < n:
                if raw[j] == "\\" and j + 1 < n:
                    j += 2
                    continue
                if raw.startswith("$$", j):
                    end_d = j
                    break
                j += 1
            i = (end_d + 2) if end_d != -1 else (i + 2)
            continue
        if raw[i] == "$":
            j = i + 1
            closed = -1
            while j < n and raw[j] != "\n":
                if raw[j] == "\\" and j + 1 < n:
                    j += 2
                    continue
                if raw[j] == "`":
                    break
                if raw[j] == "$":
                    if j + 1 < n and raw[j + 1] == "$":
                        break
                    closed = j
                    break
                j += 1
            if closed == -1:
                i += 1
                continue
            inner = raw[i + 1 : closed]
            trimmed = inner.strip()
            next_ch = raw[closed + 1] if closed + 1 < n else ""
            if (
                not trimmed
                or (next_ch.isdigit() and not re.search(r"[\\^_]", trimmed))
                or _looks_like_currency_prose(inner, is_tight=(inner == trimmed))
            ):
                i += 1
                continue
            if inner != trimmed:
                hits.append(raw[i : closed + 1])
            i = closed + 1
            continue
        i += 1
    return hits

_FIGURE_REF_6_KCS: tuple[str, ...] = (
    "j_chem.u09.t05.s3",
    "j_math.u03.t01.s2",
    "j_math.u03.t05.s2",
    "j_math.u10.t01.s1",
    "j_phys.u10.t12.s1",
    "h_phys.u09.t05.s1",
)

_SCREENSHOT_4_KCS: tuple[str, ...] = (
    "j_math.u06.t04.s2",
    "j_math.u06.t07.s1",
    "h_math.u07.t02.s2",
    "h_math.u07.t05.s2",
)


def _is_valid_safe_svg(raw_svg: str) -> bool:
    s = str(raw_svg or "").strip()
    if not s:
        return False
    if not re.match(r"^<svg\b[\s\S]*</svg>$", s, re.IGNORECASE):
        return False
    s_no_xmlns = _W3C_XMLNS_ATTR_RE.sub("", s)
    if _SVG_XSS_RE.search(s_no_xmlns):
        return False
    return True


def _iter_raw_display_strings(obj: Any, prefix: str = "") -> list[tuple[str, str]]:
    """Collect display text fields from a raw bank spec dict."""
    skip_keys = {
        "sub_kc_id",
        "atlas_kc_id",
        "problem_id",
        "subject_id",
        "template_quality",
        "variant_family",
        "angle",
        "symbolic_proof_mode",
        "step_id",
        "kc_id",
        "answer_type",
        "checker",
        "kind",
        "sub_answer_type",
        "sub_checker",
        "quantity_kind",
        "unit_suffix",
        "diagram_svg",
        "variant_pool",
        "constraint",
        "derived",
    }
    out: list[tuple[str, str]] = []
    if isinstance(obj, str):
        out.append((prefix, obj))
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            out.extend(_iter_raw_display_strings(item, f"{prefix}[{idx}]"))
    elif isinstance(obj, dict):
        for k, v in obj.items():
            k_str = str(k)
            if k_str in skip_keys:
                continue
            if k_str == "distractor_misconceptions" and isinstance(v, dict):
                for dk in v:
                    out.append((f"{prefix}.distractor_misconceptions.key", str(dk)))
                continue
            child_prefix = f"{prefix}.{k_str}" if prefix else k_str
            out.extend(_iter_raw_display_strings(v, child_prefix))
    return out


def _iter_spec_display_texts(spec: StepScaffoldProblemSpec) -> list[tuple[str, str]]:
    texts: list[tuple[str, str]] = [
        ("stem_zh", str(spec.stem_zh or "")),
        ("stem_en", str(spec.stem_en or "")),
        ("final_answer", str(spec.final_answer or "")),
    ]
    for idx, opt in enumerate(spec.final_options or []):
        if isinstance(opt, dict):
            texts.append((f"final_options[{idx}].text", str(opt.get("text") or "")))
    for idx, cr in enumerate(spec.concept_rubric or []):
        if isinstance(cr, dict):
            for ck in ("point_zh", "text"):
                if cr.get(ck):
                    texts.append((f"concept_rubric[{idx}].{ck}", str(cr[ck])))
    for st in spec.steps:
        texts.extend(
            [
                (f"{st.step_id}.prompt_zh", str(st.prompt_zh or "")),
                (f"{st.step_id}.prompt_en", str(st.prompt_en or "")),
                (f"{st.step_id}.action_zh", str(st.action_zh or "")),
                (f"{st.step_id}.why_zh", str(st.why_zh or "")),
                (f"{st.step_id}.expected_answer", str(st.expected_answer or "")),
            ]
        )
        if isinstance(st.options, dict):
            for ok, ov in st.options.items():
                texts.append((f"{st.step_id}.options[{ok}]", str(ov)))
        elif isinstance(st.options, list):
            for oi, ov in enumerate(st.options):
                texts.append((f"{st.step_id}.options[{oi}]", str(ov)))
        for h in st.hints:
            texts.append((f"{st.step_id}.h{h.level}.prompt_zh", str(h.prompt_zh or "")))
            texts.append((f"{st.step_id}.h{h.level}.prompt_en", str(h.prompt_en or "")))
            if h.sub_expected:
                texts.append((f"{st.step_id}.h{h.level}.sub_expected", str(h.sub_expected)))
            if isinstance(h.sub_options, dict):
                for ok, ov in h.sub_options.items():
                    texts.append((f"{st.step_id}.h{h.level}.sub_options[{ok}]", str(ov)))
            elif isinstance(h.sub_options, list):
                for oi, ov in enumerate(h.sub_options):
                    texts.append((f"{st.step_id}.h{h.level}.sub_options[{oi}]", str(ov)))
    return texts


def _assert_spec_grades_cleanly(
    spec: StepScaffoldProblemSpec,
    *,
    kc_checker: str,
    kc_plugin: str,
    kid: str,
    mode: str,
    seed: int,
) -> None:
    validated = StepScaffoldProblemSpec.model_validate(spec.model_dump())
    for st in validated.steps:
        ok_res = _grade_step_answer(
            expected_answer=st.expected_answer,
            user_answer=st.expected_answer,
            answer_type=st.answer_type,
            options=st.options or {},
            distractor_misconceptions=st.distractor_misconceptions or {},
            step_checker=st.checker or "",
            kc_default_checker=kc_checker,
            kc_default_plugin=kc_plugin,
            subject_id=validated.subject_id,
            prompt_zh=st.prompt_zh,
            language="zh",
            quantity_kind=st.quantity_kind,
            enforce_target_unit=st.enforce_target_unit,
            unit_suffix=st.unit_suffix,
        )
        assert ok_res.is_correct, (
            f"Expected answer failed grading on {kid} ({mode} seed={seed}).{st.step_id}: "
            f"{st.expected_answer!r} -> {ok_res}"
        )

        # Negative self-check on distractors
        for dk in (st.distractor_misconceptions or {}):
            dk_str = str(dk).strip()
            if not dk_str or dk_str == st.expected_answer.strip():
                continue
            bad_res = _grade_step_answer(
                expected_answer=st.expected_answer,
                user_answer=dk_str,
                answer_type=st.answer_type,
                options=st.options or {},
                distractor_misconceptions=st.distractor_misconceptions or {},
                step_checker=st.checker or "",
                kc_default_checker=kc_checker,
                kc_default_plugin=kc_plugin,
                subject_id=validated.subject_id,
                prompt_zh=st.prompt_zh,
                language="zh",
                quantity_kind=st.quantity_kind,
                enforce_target_unit=st.enforce_target_unit,
                unit_suffix=st.unit_suffix,
            )
            assert not bad_res.is_correct, (
                f"Distractor unexpectedly passed on {kid} ({mode} seed={seed}).{st.step_id}: "
                f"{dk_str!r} vs expected {st.expected_answer!r}"
            )

        if st.answer_type == "choice" and isinstance(st.options, dict):
            exp_clean = st.expected_answer.strip()
            for opt_k, opt_v in st.options.items():
                if opt_k.strip().upper() == exp_clean.upper() or opt_v.strip() == exp_clean:
                    continue
                wrong_res = _grade_step_answer(
                    expected_answer=st.expected_answer,
                    user_answer=opt_k,
                    answer_type="choice",
                    options=st.options,
                    distractor_misconceptions=st.distractor_misconceptions or {},
                    step_checker=st.checker or "",
                    kc_default_checker=kc_checker,
                    kc_default_plugin=kc_plugin,
                    subject_id=validated.subject_id,
                    prompt_zh=st.prompt_zh,
                    language="zh",
                )
                assert not wrong_res.is_correct, (
                    f"Wrong choice key {opt_k!r} passed on {kid} ({mode} seed={seed}).{st.step_id}"
                )


# ---------------------------------------------------------------------------
# 1. Full `banks/**/*.json` Sweep (3,991 Specs): Spaced Math, Chem Leaks, Figure-Refs
# ---------------------------------------------------------------------------


def test_all_3991_bank_specs_zero_spaced_math_chem_leaks_or_dangling_figures() -> None:
    reg = get_atlas_registry()
    unit_files = sorted(_BANKS_DIR.glob("*/u*.json"))
    assert unit_files, f"No unit bank JSON files found under {_BANKS_DIR}"

    spec_count = 0
    for uf in unit_files:
        payload = json.loads(uf.read_text(encoding="utf-8"))
        subject_id = str(payload.get("subject_id") or uf.parent.name)
        is_chem = subject_id in {"j_chem", "h_chem"}

        for raw in payload.get("specs") or []:
            kid = str(raw.get("sub_kc_id") or raw.get("atlas_kc_id") or "").strip()
            assert kid, f"Missing sub_kc_id in {uf}"
            spec_count += 1

            # Check raw JSON display fields (independent spaced math, control-char corruptions, cross-subject chem leak)
            for fld, txt in _iter_raw_display_strings(raw):
                assert not _CONTROL_CHAR_CORRUPTION_RE.search(txt), (
                    f"Control-char LaTeX corruption in raw {kid}.{fld}: {txt!r}"
                )
                spaced_hits = _find_spaced_inline_math(txt)
                assert not spaced_hits, (
                    f"Spaced inline math {spaced_hits} in raw {kid}.{fld}: {txt!r}"
                )
                if not is_chem:
                    assert _CHEM_CROSS_SUBJECT_LEAK not in txt, (
                        f"Cross-subject chemistry misconception leak in {kid}.{fld}: {txt!r}"
                    )

            # Check raw diagram_svg XSS hygiene and strict figure-ref completeness
            raw_svg = str(raw.get("diagram_svg") or "").strip()
            if raw_svg:
                assert _is_valid_safe_svg(raw_svg), f"Invalid/unsafe diagram_svg on {kid}"

            # Check instantiated specs (seeds 0..2) + unseen_transfer
            variants: list[tuple[str, StepScaffoldProblemSpec]] = []
            for seed in range(3):
                inst = reg.get_sub_kc_bank_spec(kid, seed=seed)
                assert inst is not None, f"Failed to instantiate {kid} seed={seed}"
                variants.append((f"seed={seed}", inst))
            if isinstance(raw.get("unseen_transfer"), dict):
                ut = _normalize_raw_transfer_entry(
                    raw["unseen_transfer"], atlas_kc_id=kid, subject_id=subject_id
                )
                assert ut is not None, f"Failed unseen_transfer validation for {kid}"
                variants.append(("unseen_transfer", ut))

            for label, sp_obj in variants:
                sp_svg = str(getattr(sp_obj, "diagram_svg", "") or "").strip()
                if sp_svg:
                    assert _is_valid_safe_svg(sp_svg), f"Invalid/unsafe diagram_svg on {kid} ({label})"

                fig_ref_hits: list[str] = []
                for fld, txt in _iter_spec_display_texts(sp_obj):
                    assert not _CONTROL_CHAR_CORRUPTION_RE.search(txt), (
                        f"Control-char LaTeX corruption in {kid} ({label}).{fld}: {txt!r}"
                    )
                    spaced_hits = _find_spaced_inline_math(txt)
                    assert not spaced_hits, (
                        f"Spaced inline math {spaced_hits} in {kid} ({label}).{fld}: {txt!r}"
                    )
                    if not is_chem:
                        assert _CHEM_CROSS_SUBJECT_LEAK not in txt, (
                            f"Cross-subject chemistry leak in {kid} ({label}).{fld}: {txt!r}"
                        )
                    if (fld == "stem_zh" or fld.endswith(".prompt_zh")) and _STRICT_FIGURE_REF_RE.search(txt):
                        fig_ref_hits.append(f"{fld}: {txt!r}")

                if fig_ref_hits:
                    assert _is_valid_safe_svg(sp_svg), (
                        f"Dangling figure reference without diagram_svg on {kid} ({label}): {fig_ref_hits}"
                    )

    assert spec_count >= 3991, f"Expected >= 3991 bank specs, scanned {spec_count}"


# ---------------------------------------------------------------------------
# 2. 64 / 64 Kit v2 Offline HTML Check (0 raw $, 0 http(s)://)
# ---------------------------------------------------------------------------


def test_all_64_kit_v2_templates_render_clean_offline_html() -> None:
    assert len(KIT_V2_TEMPLATE_IDS) == 100
    assert len(TEMPLATE_BUILDERS) == 100
    assert set(TEMPLATE_BUILDERS.keys()) == set(KIT_V2_TEMPLATE_IDS)

    for tid, builder in TEMPLATE_BUILDERS.items():
        html_direct = builder({})
        html_via_api = render_visualizer_template(tid)
        for label, html in (("direct", html_direct), ("render_api", html_via_api)):
            assert isinstance(html, str) and html.strip(), f"{tid} ({label}) rendered empty HTML"
            assert "<html" in html.lower() and "</html>" in html.lower(), f"{tid} ({label}) missing html doc"
            assert "$" not in html, f"{tid} ({label}) contains raw '$' character"
            assert not re.search(r"https?://", html, re.IGNORECASE), (
                f"{tid} ({label}) contains external http(s):// link"
            )


# ---------------------------------------------------------------------------
# 3. StepScaffoldRuntime Delivery & XSS Rejection Checks
# ---------------------------------------------------------------------------


def test_step_scaffold_runtime_delivers_kit_v2_and_safe_diagram_svg() -> None:
    reg = get_atlas_registry()
    rt = StepScaffoldRuntime(registry=reg)

    representative_kcs = (
        *_SCREENSHOT_4_KCS,
        "h_bio.u03.t01.s1",
        "u_calc.u01.t02.s1",
        *_FIGURE_REF_6_KCS,
    )
    for kid in representative_kcs:
        resp = rt.start_session(atlas_kc_id=kid, mode="L1", seed=0)
        validated = StepScaffoldSessionResponse.model_validate(resp)
        assert validated.visualizer_engine == "html_kit_v2", (kid, validated.visualizer_engine)
        assert validated.visualizer_template_id in TEMPLATE_BUILDERS, (kid, validated.visualizer_template_id)
        assert validated.visualizer_html.strip(), f"Empty visualizer_html for {kid}"
        assert "$" not in validated.visualizer_html, f"Raw '$' in visualizer_html for {kid}"
        vis_no_xmlns = _W3C_XMLNS_ATTR_RE.sub("", validated.visualizer_html)
        assert not re.search(r"https?://", vis_no_xmlns, re.IGNORECASE), (
            f"External URL in visualizer_html for {kid}"
        )
        if kid in _SCREENSHOT_4_KCS:
            assert validated.diagram_svg == "", (
                f"Expected suppressed diagram_svg when visualizer_html is present (G7-Seal T4) for {kid}"
            )
            assert "<svg" in validated.visualizer_html, (
                f"Expected SVG content in visualizer_html for {kid}"
            )
        has_runtime_fig_ref = bool(_STRICT_FIGURE_REF_RE.search(validated.stem_zh)) or any(
            _STRICT_FIGURE_REF_RE.search(st.prompt_zh) for st in validated.steps
        )
        if has_runtime_fig_ref:
            assert _is_valid_safe_svg(validated.diagram_svg) or "<svg" in validated.visualizer_html, (
                f"Expected valid diagram_svg or SVG visualizer_html in runtime response for figure-ref KC {kid}"
            )
        if validated.diagram_svg:
            assert _is_valid_safe_svg(validated.diagram_svg), f"Unsafe diagram_svg delivered for {kid}"

        rt._sessions.pop(validated.session_id, None)


def test_step_scaffold_runtime_rejects_xss_in_diagram_svg_and_preserves_safe_svg(
    monkeypatch: Any,
) -> None:
    import deeptutor.services.practice.step_scaffold_runtime as _ssr
    reg = get_atlas_registry()
    rt = StepScaffoldRuntime(registry=reg)

    def _make_spec(svg_payload: str) -> StepScaffoldProblemSpec:
        return StepScaffoldProblemSpec(
            problem_id="svg_xss_test",
            atlas_kc_id="j_math.u06.t04.s2",
            subject_id="j_math",
            stem_zh=r"已知 $\triangle ABC \cong \triangle DEF$，求对应角。",
            final_answer=r"$\angle F$",
            diagram_svg=svg_payload,
            steps=[
                ProblemStepSpec(
                    step_id="s1",
                    step_index=1,
                    kc_id="j_math.u06.t04.s2",
                    prompt_zh=r"写出 $\angle C$ 的对应角：",
                    action_zh="按字母对应顺序确定。",
                    why_zh="全等三角形对应顶点顺序一致。",
                    answer_type="choice",
                    expected_answer="A",
                    options={"A": r"$\angle F$", "B": r"$\angle D$"},
                    distractor_misconceptions={"B": "jm_cong_vertex_order_err"},
                    hints=[StepHintLevel(level=1, kind="text_hint", prompt_zh="对齐顶点顺序。")],
                )
            ],
        )

    malicious_svgs = (
        '<svg viewBox="0 0 100 100"><script>alert(1)</script></svg>',
        '<svg viewBox="0 0 100 100" onload="alert(1)"><circle cx="50" cy="50" r="10"/></svg>',
        '<svg viewBox="0 0 100 100"><foreignObject><div>xss</div></foreignObject></svg>',
        '<svg viewBox="0 0 100 100"><a href="javascript:alert(1)"><text x="10" y="10">x</text></a></svg>',
        '<svg viewBox="0 0 100 100"><image href="https://evil.example/a.png"/></svg>',
        '<svg viewBox="0 0 100 100"><a xlink:href="&#106;avascript:alert(1)"><text x="10" y="10">x</text></a></svg>',
        '<svg viewBox="0 0 100 100"><use href="data:image/svg+xml;base64,PHN2Zz4=" /></svg>',
        '<svg viewBox="0 0 100 100"><rect width="10" height="10"><set attributeName="onmouseover" to="alert(1)" /></rect></svg>',
        "<div>not an svg</div>",
    )
    for bad_svg in malicious_svgs:
        resp = rt.start_session(
            atlas_kc_id="j_math.u06.t04.s2",
            mode="L1",
            seed=0,
            problem_spec=_make_spec(bad_svg),
        )
        resp_svg = str(resp.get("diagram_svg") or "")
        resp_low = resp_svg.lower()
        for bad_tok in (
            "<script",
            "onload",
            "foreignobject",
            "javascript:",
            "evil.example",
            "&#106;",
            "data:image/svg+xml",
            "<set",
            "<div>",
        ):
            assert bad_tok not in resp_low, f"XSS payload {bad_tok!r} leaked for {bad_svg!r}"
        if resp_svg:
            assert _is_valid_safe_svg(resp_svg), f"Fallback diagram_svg invalid for {bad_svg!r}"
        rt._sessions.pop(resp["session_id"], None)

    safe_svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 360 220" role="img" aria-label="triangle">'
        '<rect x="20" y="20" width="80" height="40"/>'
        '<circle cx="180" cy="110" r="30"/>'
        '<line x1="20" y1="180" x2="320" y2="180"/>'
        '<polygon points="40,180 180,40 320,180" fill="none" stroke="currentColor" stroke-width="2"/>'
        '<text x="180" y="150" dy="1ex">ABC</text>'
        "</svg>"
    )
    safe_resp = rt.start_session(
        atlas_kc_id="j_math.u06.t04.s2",
        mode="L1",
        seed=0,
        problem_spec=_make_spec(safe_svg),
    )
    assert safe_resp["visualizer_html"].strip()
    assert safe_resp["diagram_svg"] == ""
    rt._sessions.pop(safe_resp["session_id"], None)

    # When visualizer_html is empty (G7-Seal T4 fallback), XSS is rejected and safe diagram_svg is preserved.
    monkeypatch.setattr(_ssr, "_render_step_visualizer", lambda *a, **kw: ("", {}))
    monkeypatch.setattr(_ssr.offline_tutor_store, "get_diagram_v2", lambda *a, **kw: None)

    for bad_svg in malicious_svgs:
        fb_bad = rt.start_session(
            atlas_kc_id="j_math.u06.t04.s2",
            mode="L1",
            seed=0,
            problem_spec=_make_spec(bad_svg),
        )
        fb_bad_svg = str(fb_bad.get("diagram_svg") or "").lower()
        assert "<script" not in fb_bad_svg and "onload" not in fb_bad_svg and "javascript:" not in fb_bad_svg
        if fb_bad_svg:
            assert _is_valid_safe_svg(str(fb_bad.get("diagram_svg") or ""))
        rt._sessions.pop(fb_bad["session_id"], None)

    fb_safe_resp = rt.start_session(
        atlas_kc_id="j_math.u06.t04.s2",
        mode="L1",
        seed=0,
        problem_spec=_make_spec(safe_svg),
    )
    assert fb_safe_resp["diagram_svg"] == safe_svg
    rt._sessions.pop(fb_safe_resp["session_id"], None)


# ---------------------------------------------------------------------------
# 4. 50-Seed Regression Tests on Targeted Screenshot, Corrupted & Figure-Ref KCs
# ---------------------------------------------------------------------------


def test_50_seed_regressions_screenshot_corrupted_and_figure_ref_items() -> None:
    reg = get_atlas_registry()
    rt = StepScaffoldRuntime(registry=reg)

    targeted_kcs = (
        *_SCREENSHOT_4_KCS,
        "j_math.u06.t01.s1",
        "j_math.u06.t01.s2",
        "u_prob.u10.t06.s1",
        "j_chem.u09.t06.s1",
        "h_math.u02.t05.s2",
        "u_prob.u06.t07.s1",
        "h_bio.u05.t07.s3",
        *_FIGURE_REF_6_KCS,
    )

    for kid in targeted_kcs:
        kc = reg.get_kc(kid)
        kc_checker = str((kc.verifier_binding or {}).get("checker") or "")
        kc_plugin = str((kc.verifier_binding or {}).get("plugin") or "")

        for seed in range(50):
            for mode in ("L0", "L2"):
                spec, _ = rt._resolve_problem_spec(kid, mode=mode, seed=seed)
                _assert_spec_grades_cleanly(
                    spec,
                    kc_checker=kc_checker,
                    kc_plugin=kc_plugin,
                    kid=kid,
                    mode=mode,
                    seed=seed,
                )

                all_texts = [txt for _, txt in _iter_spec_display_texts(spec)]
                joined = "\n".join(all_texts)

                # Item-specific invariants across all 50 seeds
                if kid == "j_math.u06.t04.s2":
                    assert _is_valid_safe_svg(spec.diagram_svg), (kid, mode, seed)
                    # Congruence correspondence: ∠C ↔ ∠F (never ∠D as corresponding angle to ∠C)
                    assert "∠F" in joined or r"\angle F" in joined, (kid, mode, seed, joined)
                    for st in spec.steps:
                        if re.search(r"∠C|\\angle\s*C", st.prompt_zh):
                            exp_txt = str(st.expected_answer or "")
                            if isinstance(st.options, dict) and exp_txt in st.options:
                                exp_txt = st.options[exp_txt]
                            if "∠" in exp_txt or r"\angle" in exp_txt:
                                assert "∠D" not in exp_txt and r"\angle D" not in exp_txt, (
                                    f"Wrong correspondence ∠D in {kid} ({mode} seed={seed}): {exp_txt!r}"
                                )
                    # Valid triangle angle sum when two numeric degree angles appear in stem
                    angles = [int(m) for m in re.findall(r"(\d+)\s*(?:\^\{\\circ\}|\^\\circ|°)", spec.stem_zh)]
                    if len(angles) >= 2:
                        assert angles[0] + angles[1] < 180, (kid, mode, seed, spec.stem_zh)

                elif kid == "j_math.u06.t07.s1":
                    assert _is_valid_safe_svg(spec.diagram_svg), (kid, mode, seed)
                    assert "{sc}" not in joined and "在「" not in spec.stem_zh, (kid, mode, seed, spec.stem_zh)
                    assert not re.search(r"\b(?:AE|AF|AG|AH)\b", joined), (kid, mode, seed, joined)

                elif kid == "h_math.u07.t02.s2":
                    if spec.diagram_svg:
                        assert _is_valid_safe_svg(spec.diagram_svg), (kid, mode, seed)
                    if mode == "L2" or seed == 0:
                        assert "圆锥" not in joined and "母线长" not in joined, (kid, mode, seed, joined)
                        assert not re.search(r"\br\s*,\s*h\s*,\s*l\b", joined), (kid, mode, seed, joined)

                elif kid == "h_math.u07.t05.s2":
                    if spec.diagram_svg:
                        assert _is_valid_safe_svg(spec.diagram_svg), (kid, mode, seed)
                    # Unified letters on base bank / transfer specs: never mix undefined PQ against AB/CD
                    if (mode == "L2" or seed == 0) and "PQ" in joined:
                        assert not (re.search(r"\bAB\b", joined) and re.search(r"\bCD\b", joined)), (
                            kid,
                            mode,
                            seed,
                            joined,
                        )

                elif kid == "j_math.u06.t01.s1":
                    for st in spec.steps:
                        if re.search(r"3\s*[,，]\s*4\s*[,，]\s*7", st.prompt_zh):
                            assert "能构成" not in st.expected_answer or "不能构成" in st.expected_answer, (
                                kid,
                                mode,
                                seed,
                                st.prompt_zh,
                                st.expected_answer,
                            )

                elif kid == "j_math.u06.t01.s2":
                    assert "{opt_ok}" not in joined, (kid, mode, seed, spec.stem_zh)

                elif kid == "u_prob.u10.t06.s1":
                    assert "__" not in joined, (kid, mode, seed, joined)

                elif kid == "j_chem.u09.t06.s1":
                    assert r"\text{-NaOH}" not in joined, (kid, mode, seed, joined)

                elif kid == "h_math.u02.t05.s2":
                    assert "停顿" not in joined, (kid, mode, seed, joined)

                elif kid == "u_prob.u06.t07.s1":
                    assert "/改" not in joined, (kid, mode, seed, joined)

                elif kid == "h_bio.u05.t07.s3":
                    assert _CHEM_CROSS_SUBJECT_LEAK not in joined, (kid, mode, seed, joined)
                    assert "{w2}" not in joined, (kid, mode, seed, joined)

                elif kid in _FIGURE_REF_6_KCS:
                    has_fig_ref = bool(_STRICT_FIGURE_REF_RE.search(spec.stem_zh)) or any(
                        _STRICT_FIGURE_REF_RE.search(st.prompt_zh) for st in spec.steps
                    )
                    if has_fig_ref:
                        assert _is_valid_safe_svg(spec.diagram_svg), (
                            f"Strict figure-ref KC {kid} ({mode} seed={seed}) missing valid diagram_svg"
                        )
                    elif spec.diagram_svg:
                        assert _is_valid_safe_svg(spec.diagram_svg), (kid, mode, seed)
