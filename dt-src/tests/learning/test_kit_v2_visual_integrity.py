"""Permanent CI gate enforcing visual & interactive integrity across all 94 Kit v2 templates."""

from __future__ import annotations

import re

import pytest

from deeptutor.learning.atlas.html_templates import (
    KIT_V2_TEMPLATE_IDS,
    TEMPLATE_BUILDERS,
    _SHARED_CSS,
    render_visualizer_template,
)

EXPECTED_CSS_VARS: frozenset[str] = frozenset(
    {
        "--bg",
        "--surface",
        "--text",
        "--text-2",
        "--text-dim",
        "--border",
        "--border-bright",
        "--accent",
        "--accent-dim",
        "--on-accent",
        "--info",
        "--ok",
        "--warn",
        "--risk",
        "--pct",
        "--grid-dot",
        "--lk-font-body",
        "--lk-font-serif",
        "--lk-font-mono",
    }
)

_CSS_VAR_DECL_RE = re.compile(r"(--[a-zA-Z0-9_-]+)\s*:")
_CSS_VAR_REF_RE = re.compile(r"var\(\s*(--[a-zA-Z0-9_-]+)")
_SCRIPT_RE = re.compile(r"<script\b[^>]*>([\s\S]*?)</script>", re.IGNORECASE)
_SVG_MUTATION_RE = re.compile(
    r"\bsetAttribute\s*\(|\bcreateElementNS\s*\(|\.style\.transform\b"
)
_BRIDGE_SVG_INNER_RE = re.compile(r"\.innerHTML\s*=|\.classList\.(?:add|remove|toggle)\b")
_EXTERNAL_URL_RE = re.compile(r"https?://", re.IGNORECASE)
_EVAL_RE = re.compile(r"\beval\s*\(|\bnew\s+Function\b")


def _extract_css_block_vars(css: str, selector_pattern: str) -> set[str]:
    match = re.search(selector_pattern, css)
    assert match is not None, f"Missing CSS block matching {selector_pattern!r}"
    return set(_CSS_VAR_DECL_RE.findall(match.group(1)))


def test_shared_css_defines_light_and_dark_theme_tokens() -> None:
    assert len(KIT_V2_TEMPLATE_IDS) == 100
    assert set(KIT_V2_TEMPLATE_IDS) == set(TEMPLATE_BUILDERS)

    light_vars = _extract_css_block_vars(_SHARED_CSS, r":root\s*\{([^}]+)\}")
    dark_vars = _extract_css_block_vars(
        _SHARED_CSS, r':root\[data-theme="dark"\]\s*\{([^}]+)\}'
    )
    media_dark_vars = _extract_css_block_vars(
        _SHARED_CSS,
        r'@media\s*\(prefers-color-scheme:\s*dark\)\s*\{\s*:root:not\(\[data-theme="light"\]\)\s*\{([^}]+)\}',
    )

    missing_light = EXPECTED_CSS_VARS - light_vars
    missing_dark = EXPECTED_CSS_VARS - dark_vars
    missing_media_dark = EXPECTED_CSS_VARS - media_dark_vars
    assert not missing_light, f":root missing CSS vars: {sorted(missing_light)}"
    assert not missing_dark, f":root[data-theme='dark'] missing CSS vars: {sorted(missing_dark)}"
    assert not missing_media_dark, (
        f"@media dark fallback missing CSS vars: {sorted(missing_media_dark)}"
    )


@pytest.mark.parametrize("template_id", list(KIT_V2_TEMPLATE_IDS))
def test_kit_v2_template_visual_and_interactive_integrity(template_id: str) -> None:
    html = render_visualizer_template(template_id)

    light_vars = _extract_css_block_vars(_SHARED_CSS, r":root\s*\{([^}]+)\}")
    dark_vars = _extract_css_block_vars(
        _SHARED_CSS, r':root\[data-theme="dark"\]\s*\{([^}]+)\}'
    )

    # 1. Zero undefined CSS var(--*) anywhere in rendered HTML (style, SVG, body, script)
    referenced_vars = set(_CSS_VAR_REF_RE.findall(html))
    undefined_light = referenced_vars - light_vars
    undefined_dark = referenced_vars - dark_vars
    assert not undefined_light, (
        f"{template_id} references undefined CSS vars in :root: {sorted(undefined_light)}"
    )
    assert not undefined_dark, (
        f"{template_id} references undefined CSS vars in dark theme: {sorted(undefined_dark)}"
    )

    # 2. Genuine SVG presence and real SVG DOM mutation in template-owned <script>
    assert "<svg" in html, f"{template_id} missing <svg> element"
    scripts = _SCRIPT_RE.findall(html)
    template_scripts = [s for s in scripts if "lucern-kit-height" not in s]
    assert template_scripts, f"{template_id} missing interactive template <script>"
    combined_script = "\n".join(template_scripts)
    has_svg_mutation = bool(
        _SVG_MUTATION_RE.search(combined_script)
        or (
            _BRIDGE_SVG_INNER_RE.search(combined_script)
            and re.search(r"<svg|createElementNS|getElementById", combined_script)
        )
    )
    assert has_svg_mutation, (
        f"{template_id} <script> lacks genuine SVG DOM mutation (dead-control regression)"
    )

    # 3. Auto-height + theme postMessage hooks and collapsed notes
    assert "lucern-kit-height" in html, f"{template_id} missing lucern-kit-height bridge"
    assert "lucern-theme" in html, f"{template_id} missing lucern-theme bridge"
    assert 'postMessage' in html, f"{template_id} missing postMessage call"
    assert f'data-kit-id="{template_id}"' in html, f"{template_id} missing data-kit-id"
    assert '<details class="ve-notes">' in html, f"{template_id} missing collapsed <details class='ve-notes'>"
    assert '<details class="ve-notes" open' not in html, (
        f"{template_id} <details class='ve-notes'> must be collapsed by default"
    )

    # 4. Offline, security, craft-gate, and KaTeX-free SVG/HTML hygiene
    assert "<select" not in html, f"{template_id} contains forbidden native <select>"
    assert (
        "max-height:250px" not in html and "max-height: 250px" not in html
    ), f"{template_id} contains forbidden max-height:250px"
    assert "<defs" in html, f"{template_id} missing <defs> visual depth layer"
    assert not re.search(r'filter="url\(#[^"]+-halo\)"', html), (
        f"{template_id} references undefined -halo SVG filter (use -glow)"
    )
    for inp in re.findall(r"<input\b[^>]*>", html):
        assert "aria-label=" in inp, f"{template_id} <input> missing aria-label: {inp}"
    assert not _EXTERNAL_URL_RE.search(html), f"{template_id} contains external http(s) URL"
    assert not _EVAL_RE.search(html), f"{template_id} contains eval/new Function"
    assert "$" not in html, f"{template_id} contains raw '$'"
    assert "\\text{" not in html, f"{template_id} contains raw '\\text{{'"


def test_kit_v2_sanitizes_nan_inf_string_params() -> None:
    bad_params = {
        "p1": float("nan"),
        "p2": float("inf"),
        "equation": float("nan"),
        "mode": float("nan"),
    }
    bad_re = re.compile(r"\b(?:nan|inf|infinity)\b", re.IGNORECASE)
    for tid in KIT_V2_TEMPLATE_IDS:
        html = render_visualizer_template(tid, bad_params)
        assert not bad_re.search(html), f"{tid} leaked standalone nan/inf into rendered HTML"
    punnett = render_visualizer_template("bio_punnett_pedigree_v1", bad_params)
    assert "Aa × Aa" in punnett
    redox = render_visualizer_template("chem_redox_stepper_v1", bad_params)
    assert "2FeCl3 + Cu = 2FeCl2 + CuCl2" in redox
