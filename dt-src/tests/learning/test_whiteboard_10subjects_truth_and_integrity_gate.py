"""P0-B hard-gate regression suite: 10-subject whiteboard mathematical truth,
LaTeX integrity, subtitle/TTS separation, CausalDependencyTree hierarchy, and KitLab HTML.
"""

from __future__ import annotations

import gzip
import json
from pathlib import Path
import re
from typing import Any, Iterator

from deeptutor.learning.whiteboard_compiler import (
    _RAW_LATEX_SPOKEN_RE,
    _build_narration,
    _enhance_whiteboard_kit_html,
    _passes_kit_html_guard,
    _sanitize_subtitle_display_text,
    compile_whiteboard_deck,
)

_PACKS_DIR = (
    Path(__file__).resolve().parents[2]
    / "deeptutor"
    / "learning"
    / "atlas"
    / "offline_packs"
    / "whiteboard_frames"
)

_EXPECTED_SHARDS = (
    "h_bio",
    "h_chem",
    "h_math",
    "h_phys",
    "j_chem",
    "j_math",
    "j_phys",
    "u_calc",
    "u_linalg",
    "u_prob",
)

# Detects raw TTS oral strings or unescaped broken LaTeX commands leaking into visible display text.
_DISPLAY_LEAK_RE = re.compile(
    r"(?:[A-Za-z0-9\)\]\}]|σ|μ|α|β|Δ|λ|ω|θ|ρ|η|π)\s*分之"
    r"|(?:[A-Za-z0-9\)\]\}]|σ|μ|α|β|Δ|λ|ω|θ|ρ|η|π)\s*下标"
    r"|(?<![A-Za-z\\])(?:bar[A-Z]\b|frac[A-Za-z0-9\u4e00-\u9fff]|lvert|rvert|mathbb|vec[a-zA-Z]\b|pleq|imes\b|ext\{|chi\s*的平方|sigma\s*的平方|f'\(\s*xi\s*\)|sinvarphi|drho|dvarphi|int_0|iint_)"
    r"|[A-Za-z0-9]\^[-+\d]|_[0-9A-Za-z]"
)

_BROKEN_SUBSCRIPT_TEX_RE = re.compile(
    r"\\text\{[^}]*(?:下标|等于|减去|加上|乘以|平均|平方和)[^}]*\}"
)


def _has_unclosed_dollar(text: str) -> bool:
    stripped = re.sub(r"\\\$", "", text)
    stripped = re.sub(r"\$\$[^$]*\$\$", "", stripped)
    return (stripped.count("$") % 2) != 0


def _iter_strings(obj: Any, path: str = "") -> Iterator[tuple[str, str]]:
    if isinstance(obj, str):
        yield path, obj
    elif isinstance(obj, dict):
        for k, v in obj.items():
            yield from _iter_strings(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            yield from _iter_strings(item, f"{path}[{idx}]")


def test_all_10_subjects_pack_structural_latex_and_subtitle_integrity() -> None:
    shards = sorted(_PACKS_DIR.glob("*.jsonl.gz"))
    shard_names = tuple(p.name[: -len(".jsonl.gz")] for p in shards)
    assert shard_names == _EXPECTED_SHARDS

    total_topics = 0
    total_frames = 0
    unclosed_errors: list[str] = []
    bad_frame_indices: list[str] = []
    na_heroes: list[str] = []
    display_leaks: list[str] = []
    broken_tex: list[str] = []

    for shard in shards:
        with gzip.open(shard, "rt", encoding="utf-8") as fh:
            for line in fh:
                if not line.strip():
                    continue
                row = json.loads(line)
                total_topics += 1
                tid = str(row.get("topic_id") or "")
                frames = row.get("frames") or []
                indices = [fr.get("frame_index") for fr in frames]
                if indices != list(range(1, len(frames) + 1)):
                    bad_frame_indices.append(f"{tid}:{indices}")

                anatomy = row.get("formula_anatomy_card")
                if isinstance(anatomy, dict):
                    if str(anatomy.get("hero_formula_latex") or "").strip() == "N/A":
                        na_heroes.append(tid)

                for path, val in _iter_strings(row, tid):
                    if _has_unclosed_dollar(val):
                        unclosed_errors.append(f"{path}={val[:80]!r}")
                    if "$ext{" in val or "extkJ" in val:
                        broken_tex.append(f"{path}={val[:80]!r}")

                for fr in frames:
                    total_frames += 1
                    fi = fr.get("frame_index")
                    sub = str(fr.get("narration_subtitle_zh") or "")
                    spk = str(fr.get("spoken_narration_zh") or "")
                    disp = sub if sub else spk
                    outside_math = re.sub(r"\$[^$]*\$", " ", disp)
                    hit = _DISPLAY_LEAK_RE.search(outside_math)
                    if hit:
                        display_leaks.append(f"{tid}:F{fi}:{hit.group(0)!r}:{disp[:100]!r}")
                    for math_span in re.findall(r"\$[^$]+\$", disp):
                        if _BROKEN_SUBSCRIPT_TEX_RE.search(math_span):
                            broken_tex.append(f"{tid}:F{fi}:{math_span!r}")

    assert total_topics == 1212
    assert total_frames == 4894
    assert bad_frame_indices == [], f"Non-sequential frame_index: {bad_frame_indices[:10]}"
    assert na_heroes == [], f"Placeholder N/A hero formula: {na_heroes[:10]}"
    assert unclosed_errors == [], f"Unclosed $ delimiters: {unclosed_errors[:10]}"
    assert broken_tex == [], f"Broken LaTeX escapes/subscripts: {broken_tex[:10]}"
    assert display_leaks == [], f"TTS/code leaks in display narration: {display_leaks[:10]}"


def test_lagrange_mvt_and_audited_stem_facts_zero_regressions() -> None:
    # 1. Lagrange Mean Value Theorem (u_calc.u03.t03.s1) — exact P0-B reproducer
    deck = compile_whiteboard_deck("u_calc.u03.t03.s1", path_id="p0b_gate")
    assert deck.source_mode == "offline_s2d_a3"
    assert len(deck.frames) == 4

    all_board_md: list[str] = []
    tree_specs = []
    for fr in deck.frames:
        assert not _RAW_LATEX_SPOKEN_RE.search(fr.narration.spoken_narration_zh)
        assert fr.narration.subtitle_zh
        assert "b - a分之" not in fr.narration.subtitle_zh
        assert "f'(xi)" not in fr.narration.subtitle_zh
        for cue in fr.narration.captions:
            assert "b - a分之" not in cue.text
            assert "f'(xi)" not in cue.text
            assert not _has_unclosed_dollar(cue.text)

        for blk in fr.blocks:
            if blk.kind == "board_markdown":
                all_board_md.append(blk.markdown)
                assert not _has_unclosed_dollar(blk.markdown)
                if "端点函数值" in blk.markdown and "相等" in blk.markdown:
                    assert any(
                        neg in blk.markdown for neg in ("不要求", "不需要", "切勿", "误把")
                    ), f"Lagrange MVT wrongly requires endpoint equality: {blk.markdown}"
            elif blk.kind == "micro_chart" and blk.chart_type == "causal_dependency_tree":
                tree_specs.append(blk.normalized_spec)

    joined_md = "\n".join(all_board_md)
    assert "不要求" in joined_md or "切勿" in joined_md
    assert len(tree_specs) == 1
    tree = tree_specs[0]
    assert len(tree.nodes) == 3
    assert {(e.from_id, e.to) for e in tree.edges} == {("node1", "node2"), ("node1", "node3")}
    levels_by_id = {n.id: n.level for n in tree.nodes}
    assert levels_by_id == {"node1": 0, "node2": 1, "node3": 1}
    labels = [n.label_zh for n in tree.nodes]
    assert any(r"f'(\xi)" in lbl for lbl in labels)
    assert any("f(b) - f(a)" in lbl for lbl in labels)
    assert any("b - a" in lbl for lbl in labels)

    # 2. Na2O2 electron transfer (1 mol Na2O2 transfers 1 mol e-, NOT 2)
    na2o2 = compile_whiteboard_deck("h_chem.u02.t02.s1", path_id="p0b_gate")
    na2o2_md = "\n".join(
        b.markdown for f in na2o2.frames for b in f.blocks if b.kind == "board_markdown"
    )
    assert "不是1，而是2" not in na2o2_md
    assert "转移2个电子" not in na2o2_md
    assert "1" in na2o2_md

    # 3. Order statistics max/min (u_prob.u04.t06.s1) — must not invert max/min formulas
    ord_deck = compile_whiteboard_deck("u_prob.u04.t06.s1", path_id="p0b_gate")
    ord_md = "\n".join(
        b.markdown for f in ord_deck.frames for b in f.blocks if b.kind == "board_markdown"
    )
    assert "最大值是补集乘积" not in ord_md
    assert "最小值是直接乘积" not in ord_md

    # 4. E(X^4) = 3 for standard normal (u_prob.u05.t10.s1) — zero wrong '15' variant
    mom_deck = compile_whiteboard_deck("u_prob.u05.t10.s1", path_id="p0b_gate")
    for fr in mom_deck.frames:
        if fr.quick_check and "四阶" in fr.quick_check.question_zh:
            assert fr.quick_check.expected_answer_canonical == "3"
            assert "15" not in fr.quick_check.accepted_variants
            assert fr.quick_check.sympy_expr != "3*2*1"

    # 5. Lab safety: solid heating test tube mouth must tilt downward (j_chem.u01.t04.s1)
    tube_deck = compile_whiteboard_deck("j_chem.u01.t04.s1", path_id="p0b_gate")
    tube_md = "\n".join(
        b.markdown for f in tube_deck.frames for b in f.blocks if b.kind == "board_markdown"
    )
    assert "向上倾斜" not in tube_md
    assert "向下倾斜" in tube_md

    # 6. Matrix similarity always implies equivalence (u_linalg.u09.t02.s1)
    sim_deck = compile_whiteboard_deck("u_linalg.u09.t02.s1", path_id="p0b_gate")
    sim_md = "\n".join(
        b.markdown for f in sim_deck.frames for b in f.blocks if b.kind == "board_markdown"
    )
    assert "但不一定等价" not in sim_md

    # 7. Closed-interval continuity theorems do NOT require open-interval differentiability
    cont_deck = compile_whiteboard_deck("u_calc.u01.t13.s1", path_id="p0b_gate")
    cont_md = "\n".join(
        b.markdown for f in cont_deck.frames for b in f.blocks if b.kind == "board_markdown"
    )
    assert "不要求开区间可导" in cont_md

    # 8. Cross-topic mis-injected pitfalls blocked on sulfuric acid & carboxylic acids
    h2so4_deck = compile_whiteboard_deck("h_chem.u04.t02.s1", path_id="p0b_gate")
    h2so4_md = "\n".join(
        b.markdown for f in h2so4_deck.frames for b in f.blocks if b.kind == "board_markdown"
    )
    assert "浓硝酸还原产物" not in h2so4_md

    cooh_deck = compile_whiteboard_deck("h_chem.u12.t02.s1", path_id="p0b_gate")
    cooh_md = "\n".join(
        b.markdown for f in cooh_deck.frames for b in f.blocks if b.kind == "board_markdown"
    )
    assert "甲醛银镜反应" not in cooh_md


def test_all_parent_based_causal_trees_have_edges_and_hierarchy() -> None:
    parent_tree_kcs = (
        "u_calc.u03.t03.s1",
        "h_chem.u11.t07.s1",
        "h_phys.u02.t10.s1",
        "j_phys.u08.t10.s1",
        "j_phys.u11.t07.s1",
        "u_prob.u01.t07.s1",
    )
    for kc_id in parent_tree_kcs:
        deck = compile_whiteboard_deck(kc_id, path_id="p0b_gate")
        trees = [
            b.normalized_spec
            for fr in deck.frames
            for b in fr.blocks
            if b.kind == "micro_chart" and b.chart_type == "causal_dependency_tree"
        ]
        assert trees, f"{kc_id} expected a causal_dependency_tree micro_chart"
        spec = trees[0]
        assert len(spec.edges) >= 2, f"{kc_id} causal tree missing parent->child edges"
        assert max(n.level for n in spec.nodes) >= 1, f"{kc_id} causal tree stayed flat"


def test_subtitle_vs_tts_separation_and_defensive_sanitization() -> None:
    narration = _build_narration(
        "拉格朗日中值定理说切线斜率等于平均变化率，不要读出公式符号。",
        raw_subtitle=r"拉格朗日中值定理：存在 $\xi\in(a,b)$ 使 $f'(\xi)=\frac{f(b)-f(a)}{b-a}$；且 $n!$ 不拆断！",
        frame_id="f1",
        block_id="f1_board",
    )
    assert not _RAW_LATEX_SPOKEN_RE.search(narration.spoken_narration_zh)
    assert r"\frac{f(b)-f(a)}{b-a}" in narration.subtitle_zh
    assert len(narration.captions) == 2
    assert all(not _has_unclosed_dollar(c.text) for c in narration.captions)
    assert "$n!$" in narration.captions[1].text

    # Defensive sanitization on legacy raw TTS strings preserves normal Chinese fractions
    cleaned = _sanitize_subtitle_display_text(
        "导数 f'(xi) 等于 b - a分之f(b) - f(a)，热量 Q下标吸 占总热量的二分之一，样本均值 barX。"
    )
    assert "b - a分之" not in cleaned
    assert "f'(xi)" not in cleaned
    assert "Q下标吸" not in cleaned
    assert "barX" not in cleaned
    assert "二分之一" in cleaned
    assert r"\frac{f(b) - f(a)}{b - a}" in cleaned
    assert r"f'(\xi)" in cleaned
    assert not _has_unclosed_dollar(cleaned)


def test_pinned_kit_lab_html_enhancement_subscripts_and_size_guard() -> None:
    deck = compile_whiteboard_deck("u_calc.u03.t03.s1", path_id="p0b_gate")
    assert deck.pinned_lab is not None
    html = deck.pinned_lab.html
    assert "<!--wb-p0b-kit-v1-->" in html
    assert "padding-bottom:20px" in html
    assert "max-height:330px" in html
    assert "createElement('sub')" in html
    assert "$" not in html
    assert _passes_kit_html_guard(html)
    assert len(html.encode("utf-8")) < 65_536

    # Idempotency & size ceiling guard
    assert _enhance_whiteboard_kit_html(html) == html
    near_limit = "<html><head></head><body>" + ("a" * 64_900) + "</body></html>"
    assert _enhance_whiteboard_kit_html(near_limit) == near_limit
