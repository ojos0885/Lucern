"""Permanent blocking CI tests for zero option spoiler leaks, spaced math, and bank/diagnostic integrity."""

from __future__ import annotations

import json
from pathlib import Path
import random
import re
from typing import Any

import deeptutor.learning.atlas as _atlas_pkg
from deeptutor.learning.atlas import get_atlas_registry, render_diagnostic_item
from deeptutor.learning.atlas.choice_sanitizer import (
    detect_option_spoiler_leak,
    normalize_spaced_inline_math,
    sanitize_student_choice_text,
)
from deeptutor.learning.atlas.kc_templates import KC_TEMPLATE_REGISTRY, render_checkpoint_mcq
from deeptutor.learning.models import ProblemStepSpec, StepHintLevel, StepScaffoldProblemSpec
from deeptutor.services.practice.step_scaffold_runtime import (
    _grade_step_answer,
    _normalize_raw_transfer_entry,
    _prepare_problem_spec,
)
from tests.learning.matrix_steps import check_matrix

_BANKS_DIR = Path(_atlas_pkg.__file__).resolve().parent / "banks"

# 18 collision-rewrite KCs (including 3 EN counterparts) required by SPEC §2.3.3
_COLLISION_REWRITE_18_KCS: tuple[str, ...] = (
    "h_bio.u10.t03.s2",
    "h_chem.u07.t04.s2",
    "h_chem.u07.t04.s3",
    "h_chem.u07.t05.s1",
    "h_chem.u07.t05.s3",
    "h_chem.u13.t05.s1",
    "h_chem.u13.t05.s2",
    "h_chem.u13.t05.s3",
    "h_chem.u13.t05.s4",
    "h_chem.u13.t09.s3",
    "h_math.u13.t06.s2",
    "h_math.u14.t06.s2",
    "h_phys.u02.t04.s2",
    "h_phys.u10.t10.s2",
    "j_phys.u07.t10.s2",
    "j_phys.u08.t07.s2",
    "u_linalg.u06.t04.s2",
    "u_prob.u05.t05.s2",
)

# KaTeX double subscript/superscript crash detector (exempts >=3 underscore blanks like `___` / `____`)
_DOUBLE_SUB_SUPER_RE = re.compile(r"(?<!_)__(?!_)|\^\^")

# Unreplaced `{expr}` / `{var}` placeholder detection (unwraps valid LaTeX commands/sub/superscripts iteratively)
_RAW_PLACEHOLDER_RE = re.compile(r"(?:\$\{[^{}]+\}|\{\{[^{}]*\}\}|\{[^{}]+\})")
_TWO_ARG_LATEX_CMDS: frozenset[str] = frozenset({
    "frac", "dfrac", "tfrac", "cfrac", "binom", "dbinom", "tbinom",
    "stackrel", "underset", "overset", "textcolor", "colorbox",
    "cancelto", "raisebox", "rule", "fcolorbox",
})
_ONE_ARG_LATEX_CMDS: frozenset[str] = frozenset({
    "text", "textsf", "textbf", "textit", "texttt", "textrm", "textnormal",
    "mathrm", "mathbf", "mathit", "mathbb", "mathcal", "mathfrak", "mathsf", "mathscr", "mathtt",
    "operatorname", "sqrt", "overline", "underline", "vec", "overrightarrow", "overleftarrow",
    "overleftrightarrow", "hat", "bar", "tilde", "dot", "ddot", "dddot",
    "widehat", "widetilde", "overbrace", "underbrace",
    "xrightarrow", "xleftarrow", "xlongequal", "xleftrightarrow",
    "color", "boxed", "cancel", "bcancel", "xcancel",
    "ce", "pu", "begin", "end", "pmod", "bmod", "pod", "boldsymbol", "bm",
    "substack", "phantom", "hphantom", "vphantom", "phase",
    "mathclap", "mathllap", "mathrlap", "acute", "grave", "breve", "check", "mathring",
})


def _find_balanced_delim(text: str, start: int, open_ch: str, close_ch: str) -> int:
    depth = 0
    i = start
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "\\" and i + 1 < n:
            i += 2
            continue
        if ch == open_ch:
            depth += 1
        elif ch == close_ch:
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1


def _strip_valid_latex_braces(text: str) -> str:
    """Iteratively unwrap valid LaTeX brace arguments while keeping bare `{var}` placeholders intact."""
    cur = text
    while "{" in cur or "}" in cur:
        out: list[str] = []
        i = 0
        n = len(cur)
        changed = False
        while i < n:
            matched_esc = False
            for esc in (r"\left\{", r"\left\}", r"\right\{", r"\right\}", r"\{", r"\}"):
                if cur.startswith(esc, i):
                    out.append(" ")
                    i += len(esc)
                    changed = True
                    matched_esc = True
                    break
            if matched_esc:
                continue

            if cur[i] == "\\" and i + 1 < n and cur[i + 1].isalpha():
                j = i + 1
                while j < n and cur[j].isalpha():
                    j += 1
                cmd = cur[i + 1 : j]
                k = j
                if k < n and cur[k] == "*":
                    k += 1
                if cmd in _TWO_ARG_LATEX_CMDS or cmd in _ONE_ARG_LATEX_CMDS:
                    while k < n and cur[k].isspace():
                        k += 1
                    while k < n and cur[k] == "[":
                        end_opt = _find_balanced_delim(cur, k, "[", "]")
                        if end_opt == -1:
                            break
                        k = end_opt + 1
                        while k < n and cur[k].isspace():
                            k += 1
                    if cmd in _TWO_ARG_LATEX_CMDS and k < n and cur[k] == "{":
                        end1 = _find_balanced_delim(cur, k, "{", "}")
                        if end1 != -1:
                            k2 = end1 + 1
                            while k2 < n and cur[k2].isspace():
                                k2 += 1
                            if k2 < n and cur[k2] == "{":
                                end2 = _find_balanced_delim(cur, k2, "{", "}")
                                if end2 != -1:
                                    out.append(" ")
                                    out.append(cur[k + 1 : end1])
                                    out.append(" ")
                                    out.append(cur[k2 + 1 : end2])
                                    out.append(" ")
                                    i = end2 + 1
                                    changed = True
                                    continue
                    if cmd in _ONE_ARG_LATEX_CMDS and k < n and cur[k] == "{":
                        end1 = _find_balanced_delim(cur, k, "{", "}")
                        if end1 != -1:
                            inner1 = cur[k + 1 : end1]
                            out.append(" ")
                            out.append(inner1)
                            out.append(" ")
                            next_i = end1 + 1
                            if cmd == "begin" and inner1.strip() in {"array", "tabular"}:
                                k2 = next_i
                                while k2 < n and cur[k2].isspace():
                                    k2 += 1
                                if k2 < n and cur[k2] == "{":
                                    end2 = _find_balanced_delim(cur, k2, "{", "}")
                                    if end2 != -1:
                                        out.append(cur[k2 + 1 : end2])
                                        out.append(" ")
                                        next_i = end2 + 1
                            i = next_i
                            changed = True
                            continue

            if cur[i] in "_^" and i + 1 < n and cur[i + 1] == "{":
                end1 = _find_balanced_delim(cur, i + 1, "{", "}")
                if end1 != -1:
                    out.append(" ")
                    out.append(cur[i + 2 : end1])
                    out.append(" ")
                    i = end1 + 1
                    changed = True
                    continue

            if cur.startswith("{}", i) and i + 2 < n and cur[i + 2] in "_^":
                i += 2
                changed = True
                continue

            out.append(cur[i])
            i += 1

        nxt = "".join(out)
        if not changed or nxt == cur:
            break
        cur = nxt
    return cur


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


def _extract_choice_texts_and_idx(
    options: list[str] | dict[str, str],
    expected_answer: str,
) -> tuple[list[str], int]:
    if isinstance(options, dict):
        keys = list(options.keys())
        texts = [str(options[k]) for k in keys]
        exp = str(expected_answer or "").strip()
        corr_idx = -1
        if exp in options:
            corr_idx = keys.index(exp)
        elif exp.upper() in options:
            corr_idx = keys.index(exp.upper())
        else:
            for idx, txt in enumerate(texts):
                if txt.strip() == exp:
                    corr_idx = idx
                    break
        return texts, corr_idx

    texts = [str(x) for x in options]
    exp = str(expected_answer or "").strip()
    corr_idx = -1
    if len(exp) == 1 and exp.upper().isalpha():
        pos = ord(exp.upper()) - 65
        if 0 <= pos < len(texts):
            corr_idx = pos
    if corr_idx == -1:
        for idx, txt in enumerate(texts):
            if txt.strip() == exp:
                corr_idx = idx
                break
    return texts, corr_idx


# ---------------------------------------------------------------------------
# 1. Unit Tests for `choice_sanitizer` & Scientific Whitelist Preservation
# ---------------------------------------------------------------------------


def test_normalize_spaced_inline_math_boundaries_and_backtrack() -> None:
    # Basic spaced math tightening
    assert normalize_spaced_inline_math(r"$ \alpha $ 与 $ ABCD $") == r"$\alpha$ 与 $ABCD$"
    assert normalize_spaced_inline_math(r"$ \angle BAC = 60^\circ $") == r"$\angle BAC = 60^\circ$"
    assert normalize_spaced_inline_math(r"$f'(x) = $") == r"$f'(x) =$"
    assert normalize_spaced_inline_math(r"当 $ x = 0 $ 时，$ 0 $ 为极值") == r"当 $x = 0$ 时，$0$ 为极值"
    assert normalize_spaced_inline_math(r"特征值为 $ 2, 6, 12 $") == r"特征值为 $2, 6, 12$"

    # Reviewer-flagged edge expressions: 4n, 3:1, [20, 40], 40\%, \{1, 3\}, 3', （2）
    assert normalize_spaced_inline_math(r"染色体数为 $ 4n $") == r"染色体数为 $4n$"
    assert normalize_spaced_inline_math(r"性状分离比为 $ 3:1 $") == r"性状分离比为 $3:1$"
    assert normalize_spaced_inline_math(r"区间 $ [20, 40] $") == r"区间 $[20, 40]$"
    assert normalize_spaced_inline_math(r"占比为 $ 40\% $") == r"占比为 $40\%$"
    assert normalize_spaced_inline_math(r"集合 $ \{1, 3\} $") == r"集合 $\{1, 3\}$"
    assert normalize_spaced_inline_math(r"从 $ 3' $ 端到 $ 5' $ 端") == r"从 $3'$ 端到 $5'$ 端"
    assert normalize_spaced_inline_math(r"编号 $ （2） $") == r"编号 $（2）$"

    # Display math $$...$$ preserved verbatim
    display = r"$$ \int_0^1 x \, dx = \frac{1}{2} $$"
    assert normalize_spaced_inline_math(display) == display

    # Escaped dollars \$ preserved verbatim
    escaped = r"Price is \$ 50 and \$ 100 while $ x = 1 $"
    assert normalize_spaced_inline_math(escaped) == r"Price is \$ 50 and \$ 100 while $x = 1$"

    # Inline and fenced code spans preserved verbatim
    inline_code = r"Run `echo $a and $b` then check $ x = 2 $"
    assert normalize_spaced_inline_math(inline_code) == r"Run `echo $a and $b` then check $x = 2$"

    fenced_code = "```bash\necho $ x = 5 $\n```\nThen solve $ y = 3 $"
    assert normalize_spaced_inline_math(fenced_code) == "```bash\necho $ x = 5 $\n```\nThen solve $y = 3$"

    # Currency protection + odd-currency 1-character backtrack
    assert (
        normalize_spaced_inline_math("Price is $100 and solve $ x = 5 $")
        == "Price is $100 and solve $x = 5$"
    )
    assert normalize_spaced_inline_math("从 $800 到 $199 的优惠") == "从 $800 到 $199 的优惠"
    assert normalize_spaced_inline_math("原价 $ 100 现价 $ 80") == "原价 $ 100 现价 $ 80"
    assert (
        normalize_spaced_inline_math("Cost is $ 50 and find $ y = 2 $")
        == "Cost is $ 50 and find $y = 2$"
    )

    # Gate 2 Empirical Challenger regressions: tight physical units & CJK non-math backtrack
    assert normalize_spaced_inline_math("Tight $5 g$ and $ 5 g $") == "Tight $5 g$ and $5 g$"
    assert normalize_spaced_inline_math("Mass $5 kg$ is $ m = 5 $") == "Mass $5 kg$ is $m = 5$"
    assert normalize_spaced_inline_math("Mass $5 kg$ of $x$") == "Mass $5 kg$ of $x$"
    assert (
        normalize_spaced_inline_math("Cjk inside $ 这不是公式 $ vs $ x = 1 $")
        == "Cjk inside $ 这不是公式 $ vs $x = 1$"
    )


def test_sanitize_student_choice_text_strips_spoilers_and_preserves_whitelist() -> None:
    # 100% preservation of clean scientific parenthetical whitelist
    whitelist_cases = [
        "Ca(OH)2",
        "Al2(SO4)3",
        "Fe(OH)3",
        "NaCl(aq)",
        "CO2(g)",
        "H2O(l)",
        "Fe(s)",
        "I2(cr)",
        r"生成气体（$\text{O}_2$）",
        r"收集（$\text{CO}_2$）",
        "（生成 FeSO4 和 Cu）",
        "（生成 Fe2(SO4)3）",
        "f(x)",
        "P(A|B)",
        "E(X^2)",
        "(0, 1]",
        r"(-\infty, 0)",
        r"任意常数（$k \in \mathbb{R}$）",
        r"斜率 $m$（$k \neq 0$）",
        r"实数解（其中 $k \neq 0$，$k \in \mathbb{R}$）",
        r"（米 $\text{m}$）",
        r"（千克 $\text{kg}$）",
        "受力方向（向右）",
        "旋转方向（逆时针）",
        "SSS（三边对应相等）",
        "SAS（两边和它们的夹角对应相等）",
        "花蕾期（未开花前）",
        r"女性携带者（$X^BX^b$）",
        "红眼果蝇（红眼♂）",
        "白眼果蝇（白眼♀）",
        "大理石（或石灰石）",
    ]
    for clean in whitelist_cases:
        assert sanitize_student_choice_text(clean) == clean, f"Whitelist corrupted: {clean!r}"

    # Blacklisted spoilers, Eedi tags, apologies, and derivation parens must be stripped
    assert sanitize_student_choice_text("1 mol（HCl 限量）") == "1 mol"
    assert sanitize_student_choice_text("2 mol（按过量 Zn 计算）") == "2 mol"
    assert sanitize_student_choice_text("成倒立放大实像（投影仪原理）") == "成倒立放大实像"
    assert sanitize_student_choice_text("BaCl2 与 Na2SO4（生成白色 BaSO4↓ 沉淀）") == "BaCl2 与 Na2SO4"
    assert sanitize_student_choice_text("10 s (costs distance)", lang="en") == "10 s"
    assert sanitize_student_choice_text("CH3COOH（拆写为 H⁺ + OH⁻ = H₂O）") == "CH3COOH"
    assert sanitize_student_choice_text("4（错取负号）[Eedi: sign_flip]") == "4"
    assert sanitize_student_choice_text("x = 2 [误区: 未检验增根]") == "x = 2"
    assert sanitize_student_choice_text("5 (forgot to divide by 2)", lang="en") == "5"
    assert sanitize_student_choice_text("2 (Hadamard product)", lang="en") == "2"
    assert sanitize_student_choice_text("y = x（抱歉，此处为保持语句完整）") == "y = x"


def test_detect_option_spoiler_leak_flags_all_leak_classes() -> None:
    # Clean symmetric choices pass
    assert (
        detect_option_spoiler_leak(
            ["Ca(OH)2(aq)", "Al2(SO4)3(aq)", "f(x) 在 (0, 1] 递增", "NaCl(s)"],
            correct_idx=0,
        )
        == []
    )
    assert (
        detect_option_spoiler_leak(
            [
                r"$R^2 = 0.64$，表示 $64\%$ 变异可由线性模型解释",
                r"$R^2 = 0.36$，表示 $36\%$ 变异可由线性模型解释",
                r"$R^2 = 0.64$，证明存在必然因果关系",
                r"$R^2 = 1.56$，表示解释比例超过 $100\%$",
            ],
            correct_idx=0,
        )
        == []
    )

    # Spoiler parenthetical
    assert detect_option_spoiler_leak(["2", "4（错取负号）", "6", "8"], correct_idx=0)
    # Non-parenthetical plaintext misconception leak
    assert detect_option_spoiler_leak(["2", "4，忘定定义域", "6", "8"], correct_idx=0)
    assert detect_option_spoiler_leak(["2", "4, forgot to divide", "6", "8"], correct_idx=0, lang="en")
    # Asymmetric correct-only explanatory parenthetical
    assert detect_option_spoiler_leak(
        ["向右移动（此时平衡向正反应方向进行）", "向左移动", "不移动", "无法确定"],
        correct_idx=0,
    )
    # Duplicate / empty / star marker / placeholder fallback
    assert detect_option_spoiler_leak(["1", "1", "2", "3"], correct_idx=0)
    assert detect_option_spoiler_leak(["1", "", "2", "3"], correct_idx=0)
    assert detect_option_spoiler_leak(["1", "1 *", "2", "3"], correct_idx=0)
    assert detect_option_spoiler_leak(["1", "干扰选项 1", "2", "3"], correct_idx=0)


# ---------------------------------------------------------------------------
# 2. Full Diagnostic Sweep: 3,992 KCs × 20 Seeds (ZH + EN)
# ---------------------------------------------------------------------------


def test_all_3992_atlas_kcs_20_seeds_zero_diagnostic_leaks() -> None:
    reg = get_atlas_registry()
    all_kcs = reg.iter_all_kcs()
    assert len(all_kcs) == 3992, f"Expected 3992 Atlas KCs, got {len(all_kcs)}"

    for kc in all_kcs:
        for seed in range(20):
            item = render_diagnostic_item(kc.diagnostic_template_id, seed=seed)
            assert set(item.options.keys()) == {"A", "B", "C", "D"}, (kc.atlas_kc_id, seed, item.options)
            assert item.correct_answer in item.options, (kc.atlas_kc_id, seed)

            letters = ("A", "B", "C", "D")
            choices = [item.options[l] for l in letters]
            corr_idx = letters.index(item.correct_answer)
            leaks = detect_option_spoiler_leak(choices, corr_idx, lang="zh")
            assert not leaks, f"Diagnostic ZH leak on {kc.atlas_kc_id} seed={seed}: {leaks}"

            for fld, txt in (
                ("prompt_zh", item.prompt_zh),
                ("prompt_en", item.prompt_en),
                ("explanation_zh", item.explanation_zh),
                ("explanation_en", item.explanation_en),
                *[(f"opt_{l}", item.options[l]) for l in letters],
                *[(f"step_{i}", st) for i, st in enumerate(item.steps_zh)],
            ):
                assert "\t" not in txt, f"Raw tab escape in {kc.atlas_kc_id}.{fld} seed={seed}: {txt!r}"
                assert normalize_spaced_inline_math(txt) == txt, (
                    f"Spaced inline math in {kc.atlas_kc_id}.{fld} seed={seed}: {txt!r}"
                )
                assert not _DOUBLE_SUB_SUPER_RE.search(txt), (
                    f"Double sub/super in {kc.atlas_kc_id}.{fld} seed={seed}: {txt!r}"
                )

    # Also verify English options across all KC_TEMPLATE_REGISTRY templates × 20 seeds
    for kid in sorted(KC_TEMPLATE_REGISTRY):
        spec_fn = KC_TEMPLATE_REGISTRY[kid]
        for seed in range(20):
            rng = random.Random(f"en_diag:{kid}:{seed}")
            spec = spec_fn(rng)
            mcq = render_checkpoint_mcq(
                rng,
                kc_id=kid,
                kc_name=kid,
                spec=spec,
                unseen_transfer=False,
                zh=False,
            )
            letters = ("A", "B", "C", "D")
            choices = [mcq["options"][l] for l in letters]
            corr_idx = letters.index(mcq["expected_answer"])
            en_leaks = detect_option_spoiler_leak(choices, corr_idx, lang="en")
            assert not en_leaks, f"Diagnostic EN leak on {kid} seed={seed}: {en_leaks}"
            for txt in (mcq["question"], mcq["explanation"], *choices):
                assert "\t" not in txt, f"Raw tab escape in EN {kid} seed={seed}: {txt!r}"
                assert normalize_spaced_inline_math(txt) == txt, (
                    f"Spaced inline math in EN {kid} seed={seed}: {txt!r}"
                )
                assert not _DOUBLE_SUB_SUPER_RE.search(txt), (
                    f"Double sub/super in EN {kid} seed={seed}: {txt!r}"
                )


# ---------------------------------------------------------------------------
# 3. Specific Source-Bug & 18 Collision-Rewrite Regressions
# ---------------------------------------------------------------------------


def test_specific_source_bug_regressions_and_18_collision_rewrites() -> None:
    # 1. u_linalg.u02.t03.s2 clean stem (no `及乘法维度条件` dual-ask mismatch)
    for seed in range(20):
        item = render_diagnostic_item("diag.u_linalg.u02.t03.s2", seed=seed)
        assert "及乘法维度条件" not in item.prompt_zh, (seed, item.prompt_zh)

    # 2. j_chem.u05.t03.s3 & j_chem.u09.t03.s2 clean \text (no `<TAB>ext` corruption)
    for kid in ("j_chem.u05.t03.s3", "j_chem.u09.t03.s2"):
        spec_fn = KC_TEMPLATE_REGISTRY[kid]
        for seed in range(20):
            item = render_diagnostic_item(f"diag.{kid}", seed=seed)
            for txt in (item.prompt_zh, item.prompt_en, item.explanation_zh, *item.options.values(), *item.steps_zh):
                assert "\t" not in txt, (kid, seed, txt)
            spec = spec_fn(random.Random(seed))
            raw = spec.stem_zh + spec.correct_zh + spec.explanation_zh
            # Current chemistry generators use mhchem for formulae.
            assert "\t" not in raw and not re.search(r"(?<!\\)\bext\{", raw)
            assert re.search(r"\$\\ce\{\s*[A-Z][^{}]*\}\$", raw), (kid, seed, raw)

    # 3. h_math.u13.t05.s2 no plaintext misconception leak
    for seed in range(20):
        item = render_diagnostic_item("diag.h_math.u13.t05.s2", seed=seed)
        choices = [item.options[l] for l in ("A", "B", "C", "D")]
        assert not detect_option_spoiler_leak(choices, "ABCD".index(item.correct_answer), lang="zh")
        for opt in choices:
            assert "不可误用" not in opt and "忘" not in opt and "错" not in opt, (seed, opt)

    # 4. u_prob.u11.t07.s2 clean non-parenthetical statements
    for seed in range(20):
        item = render_diagnostic_item("diag.u_prob.u11.t07.s2", seed=seed)
        choices = [item.options[l] for l in ("A", "B", "C", "D")]
        assert not detect_option_spoiler_leak(choices, "ABCD".index(item.correct_answer), lang="zh")
        for opt in choices:
            assert "（" not in opt and "(" not in opt, (seed, opt)

    # 5. All 18 collision-rewrite KCs across 50 seeds (ZH & EN)
    for kid in _COLLISION_REWRITE_18_KCS:
        for seed in range(50):
            item = render_diagnostic_item(f"diag.{kid}", seed=seed)
            choices = [item.options[l] for l in ("A", "B", "C", "D")]
            corr_idx = "ABCD".index(item.correct_answer)
            leaks = detect_option_spoiler_leak(choices, corr_idx, lang="zh")
            assert not leaks, f"Collision/leak in {kid} seed={seed}: {leaks}"

            if kid in KC_TEMPLATE_REGISTRY:
                for unseen_flag in (False, True):
                    rng = random.Random(f"col18:{kid}:{seed}:{unseen_flag}")
                    spec = KC_TEMPLATE_REGISTRY[kid](rng, unseen=unseen_flag)
                    mcq_zh = render_checkpoint_mcq(
                        rng, kc_id=kid, kc_name=kid, spec=spec, unseen_transfer=unseen_flag, zh=True
                    )
                    zh_opts = [mcq_zh["options"][l] for l in ("A", "B", "C", "D")]
                    assert not detect_option_spoiler_leak(
                        zh_opts, "ABCD".index(mcq_zh["expected_answer"]), lang="zh"
                    ), (kid, seed, unseen_flag, zh_opts)

                    mcq_en = render_checkpoint_mcq(
                        rng, kc_id=kid, kc_name=kid, spec=spec, unseen_transfer=unseen_flag, zh=False
                    )
                    en_opts = [mcq_en["options"][l] for l in ("A", "B", "C", "D")]
                    assert not detect_option_spoiler_leak(
                        en_opts, "ABCD".index(mcq_en["expected_answer"]), lang="en"
                    ), (kid, seed, unseen_flag, en_opts)


# ---------------------------------------------------------------------------
# 4. Full `banks/**/*.json` Sweep (3,991 Specs) + Runtime Re-Keying Guard
# ---------------------------------------------------------------------------


def test_all_3991_bank_specs_zero_option_spoilers_crashes_or_placeholders() -> None:
    reg = get_atlas_registry()
    unit_files = sorted(_BANKS_DIR.glob("*/u*.json"))
    assert unit_files, f"No unit bank JSON files found under {_BANKS_DIR}"

    spec_count = 0
    for uf in unit_files:
        payload = json.loads(uf.read_text(encoding="utf-8"))
        subject_id = str(payload.get("subject_id") or uf.parent.name)
        raw_specs = payload.get("specs") or []
        for raw in raw_specs:
            kid = str(raw.get("sub_kc_id") or raw.get("atlas_kc_id") or "").strip()
            assert kid, f"Missing sub_kc_id in {uf}"
            spec_count += 1

            candidates: list[tuple[str, StepScaffoldProblemSpec]] = []
            for seed in range(3):
                inst = reg.get_sub_kc_bank_spec(kid, seed=seed)
                assert inst is not None, f"Failed to instantiate {kid} seed={seed}"
                candidates.append((f"seed={seed}", inst))

            if isinstance(raw.get("unseen_transfer"), dict):
                ut_spec = _normalize_raw_transfer_entry(
                    raw["unseen_transfer"],
                    atlas_kc_id=kid,
                    subject_id=subject_id,
                )
                assert ut_spec is not None, f"Failed to validate unseen_transfer for {kid}"
                candidates.append(("unseen_transfer", ut_spec))

            for label, sp_obj in candidates:
                for fld, txt in _iter_spec_display_texts(sp_obj):
                    assert "\t" not in txt, f"Raw tab escape in {kid} ({label}).{fld}: {txt!r}"
                    assert not _DOUBLE_SUB_SUPER_RE.search(txt), (
                        f"Double sub/super in {kid} ({label}).{fld}: {txt!r}"
                    )
                    if fld == "s_matrix_blank.prompt_zh":
                        check_matrix(
                            next(step for step in sp_obj.steps if step.step_id == "s_matrix_blank")
                        )
                        txt = re.sub(r"\{\{[\w-]+\}\}", "0", txt)
                    stripped = _strip_valid_latex_braces(txt)
                    leftover = _RAW_PLACEHOLDER_RE.findall(stripped)
                    assert not leftover, (
                        f"Unreplaced placeholder(s) {leftover} in {kid} ({label}).{fld}: {txt!r}"
                    )

                for st in sp_obj.steps:
                    if st.answer_type == "choice" and st.options:
                        opt_texts, corr_idx = _extract_choice_texts_and_idx(st.options, st.expected_answer)
                        leaks = detect_option_spoiler_leak(opt_texts, corr_idx, lang="zh")
                        assert not leaks, (
                            f"Bank choice spoiler/duplicate leak in {kid} ({label}).{st.step_id}: {leaks}"
                        )
                    for h in st.hints:
                        if h.sub_answer_type == "choice" and h.sub_options:
                            sub_texts, sub_idx = _extract_choice_texts_and_idx(h.sub_options, h.sub_expected)
                            sub_leaks = detect_option_spoiler_leak(sub_texts, sub_idx, lang="zh")
                            assert not sub_leaks, (
                                f"Bank hint sub_options leak in {kid} ({label}).{st.step_id}.h{h.level}: {sub_leaks}"
                            )

    assert spec_count >= 3991, f"Expected >= 3991 bank specs, scanned {spec_count}"


def test_step_scaffold_choice_sanitization_rekeys_expected_and_misconceptions() -> None:
    """When choice text is sanitized at runtime, expected_answer & distractor_misconceptions stay synchronized."""
    raw_spec = StepScaffoldProblemSpec(
        problem_id="rekey_guard_test",
        atlas_kc_id="j_phys.u05.t01.s1",
        subject_id="j_phys",
        stem_zh="凸透镜成像规律中，当物距满足 $ f < u < 2f $ 时，成像性质为：",
        final_answer="倒立、放大的实像",
        steps=[
            ProblemStepSpec(
                step_id="s1",
                step_index=1,
                kc_id="j_phys.u05.t01.s1",
                prompt_zh="请选择成像性质：",
                action_zh="根据 $f < u < 2f$ 判定。",
                why_zh="满足投影仪成像条件。",
                answer_type="choice",
                expected_answer="倒立、放大的实像（投影仪原理）",
                options=[
                    "倒立、放大的实像（投影仪原理）",
                    "正立、放大的虚像（错按物距小于焦距）",
                    "倒立、缩小的实像",
                    "倒立、等大的实像",
                ],
                distractor_misconceptions={
                    "正立、放大的虚像（错按物距小于焦距）": "jp_lens_virtual_real_mix",
                    "倒立、缩小的实像": "jp_lens_magnified_reduced_mix",
                },
                hints=[StepHintLevel(level=1, kind="text_hint", prompt_zh="比较物距与一倍、二倍焦距。")],
            )
        ],
    )

    prepared, _ = _prepare_problem_spec(raw_spec, seed=0)
    st = prepared.steps[0]
    assert "（投影仪原理）" not in st.expected_answer
    assert all("（投影仪原理）" not in opt and "（错按物距小于焦距）" not in opt for opt in st.options)

    ok_res = _grade_step_answer(
        expected_answer=st.expected_answer,
        user_answer=st.expected_answer,
        answer_type="choice",
        options=st.options,
        distractor_misconceptions=st.distractor_misconceptions,
        step_checker="",
        kc_default_checker="",
        kc_default_plugin="physics",
        subject_id="j_phys",
        prompt_zh=st.prompt_zh,
        language="zh",
    )
    assert ok_res.is_correct is True

    bad_res = _grade_step_answer(
        expected_answer=st.expected_answer,
        user_answer="正立、放大的虚像",
        answer_type="choice",
        options=st.options,
        distractor_misconceptions=st.distractor_misconceptions,
        step_checker="",
        kc_default_checker="",
        kc_default_plugin="physics",
        subject_id="j_phys",
        prompt_zh=st.prompt_zh,
        language="zh",
    )
    assert bad_res.is_correct is False
    assert bad_res.misconception_code == "jp_lens_virtual_real_mix"


# ---------------------------------------------------------------------------
# 5. Persisted `plc_*.json` Resume Sanitization & Live Re-Render Regressions
# ---------------------------------------------------------------------------


def test_load_placement_session_zero_history_live_rerenders_leaked_item(tmp_path: Path) -> None:
    """Zero-history persisted plc_*.json with leaked options/stem live re-renders cleanly."""
    from types import SimpleNamespace

    from deeptutor.learning.stem_placement import (
        PlacementSession,
        _grade_placement_response,
        load_placement_session,
    )

    session_id = "plc_deadbeef0001"
    session = PlacementSession(
        session_id=session_id,
        subject_id="u_linalg",
        language="zh",
        target_kc_ids=["u_linalg.u02.t03.s2"],
        all_kc_ids=["u_linalg.u02.t03.s2"],
        kc_meta={
            "u_linalg.u02.t03.s2": {
                "subject_id": "u_linalg",
                "module_id": "u_linalg.u02",
                "module_name": "矩阵运算",
                "name_zh": "矩阵乘法元素计算",
                "diagnostic_template_id": "diag.u_linalg.u02.t03.s2",
                "template_quality": "dedicated",
            }
        },
        posteriors={"u_linalg.u02.t03.s2": 0.5},
        drill_weights={"u_linalg.u02.t03.s2": 1.0},
        history=[],
        current_item={
            "item_id": "u_linalg.u02.t03.s2:1",
            "template_id": "diag.u_linalg.u02.t03.s2",
            "atlas_kc_id": "u_linalg.u02.t03.s2",
            "subject_id": "u_linalg",
            "question_type": "choice",
            "prompt_zh": "求矩阵乘积 $ C = AB $ 的第 $ 1 $ 行第 $ 1 $ 列元素及乘法维度条件：",
            "prompt_en": "Find entry (1,1) of $ C = AB $:",
            "options": {
                "A": "11（由 $A$ 第 $1$ 行点乘 $B$ 第 $1$ 列：$1\\cdot 3 + 2\\cdot 4$）",
                "B": "-4",
                "C": "7",
                "D": "3",
            },
            "correct_answer": "A",
            "distractor_misconceptions": {
                "B": "ul_matmul_commute_assume",
                "C": "ul_matmul_dim_mismatch",
                "D": "ul_matmul_hadamard_entrywise",
            },
            "verifier_plugin": "u_linalg",
            "checker": "check_matmul_dims",
        },
    )
    (tmp_path / f"{session_id}.json").write_text(
        json.dumps(session.to_dict(), ensure_ascii=False),
        encoding="utf-8",
    )

    loaded = load_placement_session(session_id, store_dir=tmp_path)
    assert loaded is not None
    item = loaded.current_item
    assert isinstance(item, dict)
    assert isinstance(item["options"], dict) and len(item["options"]) == 4

    # Clean live re-rendered stem (no stale dual-question marker, no spaced math)
    assert "及乘法维度条件" not in item["prompt_zh"]
    assert normalize_spaced_inline_math(item["prompt_zh"]) == item["prompt_zh"]
    assert normalize_spaced_inline_math(item["prompt_en"]) == item["prompt_en"]

    # Zero option spoiler leaks & valid correct_answer consistent with options
    choices, corr_idx = _extract_choice_texts_and_idx(item["options"], item["correct_answer"])
    assert corr_idx >= 0, f"correct_answer {item['correct_answer']!r} not in {item['options']!r}"
    assert detect_option_spoiler_leak(choices, corr_idx, lang="zh") == []
    assert all("（由 $A$" not in opt for opt in choices)

    # Grades cleanly for both correct and distractor answers
    item_ns = SimpleNamespace(**item)
    passed_ok, misc_ok = _grade_placement_response(item_ns, item["correct_answer"])
    assert passed_ok is True and misc_ok == ""

    wrong_key = next(k for k in item["options"] if k != item["correct_answer"] and item["options"][k] != item["correct_answer"])
    passed_bad, misc_bad = _grade_placement_response(item_ns, wrong_key)
    assert passed_bad is False
    assert misc_bad != ""


def test_load_placement_session_nonempty_history_resanitizes_in_place(tmp_path: Path) -> None:
    """Non-empty history skips live re-render and sanitizes options, correct_answer, and dmap in place."""
    from types import SimpleNamespace

    from deeptutor.learning.stem_placement import (
        PlacementSession,
        _grade_placement_response,
        load_placement_session,
    )

    leaked_correct_body = "11（由 $A$ 第 $1$ 行点乘 $B$ 第 $1$ 列：$1\\cdot 3 + 2\\cdot 4$）"
    leaked_distractor_body = "3（错按 Hadamard 逐元素相乘）"

    for idx, (corr_val, expected_clean_corr) in enumerate(
        (
            (leaked_correct_body, "11"),
            ("A", "A"),
        ),
        start=1,
    ):
        session_id = f"plc_deadbeef001{idx}"
        session = PlacementSession(
            session_id=session_id,
            subject_id="u_linalg",
            language="zh",
            target_kc_ids=["u_linalg.u01.t01.s1", "u_linalg.u02.t03.s2"],
            all_kc_ids=["u_linalg.u01.t01.s1", "u_linalg.u02.t03.s2"],
            asked_kc_ids=["u_linalg.u01.t01.s1"],
            direct_results={"u_linalg.u01.t01.s1": True},
            history=[{"atlas_kc_id": "u_linalg.u01.t01.s1", "passed": True}],
            current_item={
                "item_id": "u_linalg.u02.t03.s2:1",
                "template_id": "diag.u_linalg.u02.t03.s2",
                "atlas_kc_id": "u_linalg.u02.t03.s2",
                "subject_id": "u_linalg",
                "question_type": "choice",
                "prompt_zh": "已知矩阵乘积 $ C = AB $，求第 $ 1 $ 行第 $ 1 $ 列元素：",
                "prompt_en": "Find entry $(1,1)$ of $ C = AB $:",
                "options": {
                    "A": leaked_correct_body,
                    "B": "-4",
                    "C": "7",
                    "D": leaked_distractor_body,
                },
                "correct_answer": corr_val,
                "distractor_misconceptions": {
                    "B": "ul_matmul_commute_assume",
                    leaked_distractor_body: "ul_matmul_hadamard_entrywise",
                },
                "verifier_plugin": "u_linalg",
                "checker": "check_matmul_dims",
            },
        )
        (tmp_path / f"{session_id}.json").write_text(
            json.dumps(session.to_dict(), ensure_ascii=False),
            encoding="utf-8",
        )

        loaded = load_placement_session(session_id, store_dir=tmp_path)
        assert loaded is not None
        item = loaded.current_item
        assert isinstance(item, dict)

        # Must NOT have triggered live re-render (sentinel stem preserved with math spacing normalized)
        assert item["prompt_zh"] == "已知矩阵乘积 $C = AB$，求第 $1$ 行第 $1$ 列元素："
        assert item["prompt_en"] == "Find entry $(1,1)$ of $C = AB$:"

        # Options, correct_answer, and distractor_misconceptions keys stripped consistently
        assert item["options"] == {"A": "11", "B": "-4", "C": "7", "D": "3"}
        assert item["correct_answer"] == expected_clean_corr
        assert item["distractor_misconceptions"] == {
            "B": "ul_matmul_commute_assume",
            "3": "ul_matmul_hadamard_entrywise",
        }

        choices, corr_idx = _extract_choice_texts_and_idx(item["options"], item["correct_answer"])
        assert corr_idx == 0
        assert detect_option_spoiler_leak(choices, corr_idx, lang="zh") == []

        # Grading succeeds cleanly by both label and sanitized option body
        item_ns = SimpleNamespace(**item)
        assert _grade_placement_response(item_ns, "A") == (True, "")
        assert _grade_placement_response(item_ns, "11") == (True, "")
        assert _grade_placement_response(item_ns, "B") == (False, "ul_matmul_commute_assume")
        assert _grade_placement_response(item_ns, "D") == (False, "ul_matmul_hadamard_entrywise")
        assert _grade_placement_response(item_ns, "3") == (False, "ul_matmul_hadamard_entrywise")

