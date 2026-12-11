"""ADR-AUDIO-2.0 Phase 0 invariants: 16 bilingual STEM MathSpeak fixes + hard negatives."""

from __future__ import annotations

import json
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from deeptutor.services.voice.base import strip_markdown_for_speech
from deeptutor.utils.latex.speech import (
    normalize_mathspeak_language,
    verbalize_latex_for_speech,
)

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_01_zh_big_operator_integral_sum_prod_and_lim() -> None:
    out_int = verbalize_latex_for_speech(r"计算 $\int_0^1 x^2\,dx$ 的值", language="zh")
    assert "从 0 到 1 的 积分" in out_int
    assert "下标 0 的 1 次方" not in out_int

    out_sum = verbalize_latex_for_speech(r"求 $\sum_{k=1}^{n} k$ 的和", language="zh")
    assert "从" in out_sum and "到" in out_sum and "求和" in out_sum

    out_lim = verbalize_latex_for_speech(r"求 $\lim_{x \to 0} \frac{\sin x}{x}$", language="zh")
    assert "极限" in out_lim and "当" in out_lim


def test_02_zh_superscript_transpose_inverse_conjugate_derivative() -> None:
    out_t = verbalize_latex_for_speech(r"矩阵 $A^T$ 的转置", language="zh")
    assert "A 的转置" in out_t and "T 次方" not in out_t

    out_inv = verbalize_latex_for_speech(r"可逆矩阵 $A^{-1}$ 满足", language="zh")
    assert "A 的逆" in out_inv and "减 1 次方" not in out_inv

    out_conj = verbalize_latex_for_speech(r"共轭转置 $A^*$", language="zh")
    assert "共轭转置" in out_conj


def test_03_zh_accents_vec_hat_bar_tilde() -> None:
    out_vec = verbalize_latex_for_speech(r"设 $\vec{v}$ 为非零向量", language="zh")
    assert "向量 v" in out_vec and "上限 趋于" not in out_vec

    out_hat = verbalize_latex_for_speech(r"估计量 $\hat{x}$ 的方差", language="zh")
    assert "x 尖帽" in out_hat and "上限 ^" not in out_hat

    out_bar = verbalize_latex_for_speech(r"样本均值 $\bar{x}$", language="zh")
    assert "x 均值" in out_bar


def test_04_zh_partial_and_ordinary_derivatives() -> None:
    out_p1 = verbalize_latex_for_speech(r"计算 $\frac{\partial f}{\partial x}$", language="zh")
    assert "f 对 x 的偏导数" in out_p1

    out_p2 = verbalize_latex_for_speech(r"波动方程 $\frac{\partial^2 u}{\partial x^2}$", language="zh")
    assert "u 对 x 的二阶偏导数" in out_p2

    out_ode = verbalize_latex_for_speech(r"微分 $\frac{dy}{dx}$", language="zh")
    assert "y 对 x 的导数" in out_ode


def test_05_zh_atomic_sqrt_and_clean_function_call() -> None:
    out_sqrt = verbalize_latex_for_speech(r"长度是 $\sqrt{2}$", language="zh")
    assert "根号 2" in out_sqrt and "根号结束" not in out_sqrt

    out_fn = verbalize_latex_for_speech(r"考虑函数 $f(x)$ 在区间内连续", language="zh")
    assert "左括号" not in out_fn and "右括号" not in out_fn


def test_06_zh_unicode_prose_never_leaks_english() -> None:
    out = verbalize_latex_for_speech("对任意条件：∀ x ∈ ℝ, x ≥ 0 且 ∅ ⊂ ℝ", language="zh")
    assert "对任意" in out and "属于" in out and "实数集" in out and "空集" in out
    assert "for all" not in out.lower() and "in " not in out.lower()


def test_07_zh_loose_tex_commands_never_leak_english() -> None:
    out = verbalize_latex_for_speech(r"请计算 \vec{v} 与 \alpha 的夹角", language="zh")
    assert "向量 v" in out and "阿尔法" in out
    assert "vector" not in out.lower() and "alpha" not in out.lower()


def test_08_en_thin_space_dx_never_becomes_comma() -> None:
    out = verbalize_latex_for_speech(r"Evaluate $\int_0^1 f(t)\,dt + g(t)\;dt$.", language="en")
    assert ",dt" not in out
    assert ";dt" not in out
    assert "f(t) dt" in out


def test_09_en_and_zh_matrix_and_cases_environments() -> None:
    en_mat = verbalize_latex_for_speech(
        r"Let $A = \begin{pmatrix} 1 & 2 \\ 3 & 4 \end{pmatrix}$.", language="en"
    )
    assert "pmatrix" not in en_mat.lower()
    assert "matrix" in en_mat.lower() and "row 1" in en_mat.lower() and "row 2" in en_mat.lower()

    en_cases = verbalize_latex_for_speech(
        r"Define $f(x) = \begin{cases} x & x \ge 0 \\ -x & x < 0 \end{cases}$.", language="en"
    )
    assert "cases" not in en_cases.lower()
    assert "piecewise" in en_cases.lower()

    zh_cases = verbalize_latex_for_speech(
        r"定义 $f(x) = \begin{cases} x & x \ge 0 \\ -x & x < 0 \end{cases}$", language="zh"
    )
    assert "cases" not in zh_cases.lower()
    assert "分段函数" in zh_cases


def test_10_double_integral_norm_and_inner_product() -> None:
    out_en = verbalize_latex_for_speech(
        r"Compute $\iint_D f\,dA$, $\|x\|_2$, and $\langle u, v \rangle$.", language="en"
    )
    assert "double integral" in out_en.lower()
    assert "2-norm of x" in out_en.lower()
    assert "inner product of u and v" in out_en.lower()

    out_zh = verbalize_latex_for_speech(r"计算 $\|x\|_2$ 和 $\langle u, v \rangle$", language="zh")
    assert "范数" in out_zh and "内积" in out_zh


def test_11_and_12_block_table_strip_preserves_abs_value_and_strips_citations_urls() -> None:
    md = (
        "三角不等式 |x + y| <= |x| + |y| 总是成立 [S1][1, 2]。\n"
        "详情见 https://example.com/lecture/1 。\n\n"
        "| ColA | ColB |\n"
        "| --- | --- |\n"
        "| 10 | 20 |\n\n"
        "结论保持清晰。"
    )
    out = strip_markdown_for_speech(md, language="zh")
    assert "|x + y|" in out
    assert "[S1]" not in out
    assert "[1, 2]" not in out
    assert "https://" not in out
    assert "ColA" not in out and "ColB" not in out
    assert "结论保持清晰" in out


def test_13_bcp47_normalization_and_mixed_chinese_detection() -> None:
    assert normalize_mathspeak_language("zh-CN") == "zh"
    assert normalize_mathspeak_language("Chinese") == "zh"
    assert normalize_mathspeak_language("en-US") == "en"
    assert normalize_mathspeak_language("English") == "en"
    assert normalize_mathspeak_language(None) == "auto"
    with pytest.raises(ValueError):
        normalize_mathspeak_language("klingon-XX")

    # Mixed Chinese with long English theorem name (>=2 consecutive CJK + >=8% ratio)
    mixed = r"Cauchy-Schwarz Inequality 定理指出 $\alpha + \beta = \gamma$"
    out = verbalize_latex_for_speech(mixed, language="auto")
    assert "阿尔法" in out and "贝塔" in out


def test_14_zh_mathml_parse_error_falls_back_to_chinese_never_english(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from deeptutor.utils.latex import mathml

    def broken_mathml(_src: str) -> str:
        raise ET.ParseError("malformed xml")

    monkeypatch.setattr(mathml, "to_mathml", broken_mathml)
    out = verbalize_latex_for_speech(r"公式 $\frac{1}{2} + \alpha^2$", language="zh")
    assert "分之" in out and "阿尔法" in out
    assert "over" not in out.lower() and "alpha" not in out.lower()


def test_15_chinese_sentence_boundary_truncation() -> None:
    text = "第一句非常清晰的中文讲解。第二句补充一个很长的数学推导例子用来触发截断边界测试。"
    out = strip_markdown_for_speech(text, max_chars=24, language="zh")
    assert len(out) <= 24
    assert out.endswith("。")


def test_hard_negatives_currency_windows_path_and_code_blocks() -> None:
    sample = (
        "Price is $5 and saved at C:\\Users\\alpha\\notes.md.\n\n"
        "```python\nx = r'\\frac{1}{2}'\n```\n"
        "Done."
    )
    out = strip_markdown_for_speech(sample, language="en")
    assert "$5" in out
    assert r"C:\Users\alpha\notes.md" in out
    assert "1 over 2" not in out


def test_16_backend_and_frontend_mathspeak_lexicon_strict_parity() -> None:
    backend = json.loads(
        (REPO_ROOT / "deeptutor" / "utils" / "latex" / "mathspeak_lexicon.json").read_text(
            encoding="utf-8"
        )
    )
    frontend = json.loads(
        (REPO_ROOT / "web" / "lib" / "mathspeak-lexicon.json").read_text(encoding="utf-8")
    )
    assert backend == frontend
