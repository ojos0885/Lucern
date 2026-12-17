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
    _WB_KIT_COMPACT_CSS,
    _WB_KIT_SUBSCRIPT_JS,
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
    assert len(tree.nodes) == 5
    assert {(e.from_id, e.to) for e in tree.edges} == {
        ("node1", "node2"),
        ("node1", "node3"),
        ("node2", "node4"),
        ("node3", "node4"),
        ("node4", "node5"),
    }
    levels_by_id = {n.id: n.level for n in tree.nodes}
    assert levels_by_id == {"node1": 0, "node2": 1, "node3": 1, "node4": 2, "node5": 3}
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

    # 9. Redox definitions & competition order (h_chem.u01.t09.s1) — zero inverted oxidant/reductant or priority
    redox_deck = compile_whiteboard_deck("h_chem.u01.t09.s1", path_id="p0b_gate")
    redox_blob = json.dumps(redox_deck.model_dump(), ensure_ascii=False)
    assert "还原剂得电子" not in redox_blob
    assert "氧化剂失电子" not in redox_blob
    assert "强氧化剂优先氧化弱还原剂" not in redox_blob
    assert "Fe2+被I2氧化成Fe3+" not in redox_blob

    # 10. Alkali metal melting point trend + Na2O2 1 mol e- across ALL sub-KCs of h_chem.u03.t07
    for sub_idx in (1, 2, 3):
        alk_deck = compile_whiteboard_deck(f"h_chem.u03.t07.s{sub_idx}", path_id="p0b_gate")
        alk_blob = json.dumps(alk_deck.model_dump(), ensure_ascii=False)
        assert "转移2mol" not in alk_blob
        assert "密度和熔点也逐渐增加" not in alk_blob.split("卤族")[0]

    # 11. sp3 bond angle 109°28' (never bogus 109.28°) & VSEPR VP formula (h_chem.u09.t08.s1)
    hyb_deck = compile_whiteboard_deck("h_chem.u09.t08.s1", path_id="p0b_gate")
    hyb_blob = json.dumps(hyb_deck.model_dump(), ensure_ascii=False)
    assert "109.28" not in hyb_blob
    assert r"VP = \frac{1}{2}(V + P)" not in hyb_blob

    # 12. Ethylene H2 addition stoichiometry: 1 mol C=C consumes 1 mol H2, NOT 2 (h_chem.u11.t09.s1)
    eth_deck = compile_whiteboard_deck("h_chem.u11.t09.s1", path_id="p0b_gate")
    eth_blob = json.dumps(eth_deck.model_dump(), ensure_ascii=False)
    assert "乙烯有1个双键，需要2个氢气" not in eth_blob
    assert "双键数乘以2加上三键数" not in eth_blob

    # 13. Inert gas equilibrium chart (h_chem.u06.t10.s1): constant-V increases total pressure, constant-P shifts to MORE gas moles
    inert_deck = compile_whiteboard_deck("h_chem.u06.t10.s1", path_id="p0b_gate")
    inert_blob = json.dumps(inert_deck.model_dump(), ensure_ascii=False)
    assert "平衡向气体体积减小方向移动" not in inert_blob

    # 14. 1D momentum conservation quick_check (h_phys.u08.t04.s1): 2*3 + 1*(-2) = 2*1 + 1*v2 => v2 = 2 (NOT 4!)
    mom1d = compile_whiteboard_deck("h_phys.u08.t04.s1", path_id="p0b_gate")
    mom1d_qcs = [fr.quick_check for fr in mom1d.frames if fr.quick_check]
    assert mom1d_qcs and mom1d_qcs[0].expected_answer_canonical == "2"

    # 15. Half-wave rectified sine RMS is Um/2, NEVER Um/sqrt(2) (h_phys.u11.t03.s1)
    rms_deck = compile_whiteboard_deck("h_phys.u11.t03.s1", path_id="p0b_gate")
    rms_blob = json.dumps(rms_deck.model_dump(), ensure_ascii=False)
    assert "正弦半波整流的有效值是峰值电压除以根号2" not in rms_blob
    assert r"\frac{U_m}{2}" in rms_blob

    # 16. Candle flame outer layer is hottest & dry cold beaker shows water mist (j_chem.u01.t03.s1)
    candle_deck = compile_whiteboard_deck("j_chem.u01.t03.s1", path_id="p0b_gate")
    candle_blob = json.dumps(candle_deck.model_dump(), ensure_ascii=False)
    assert "干冷烧杯变浑浊" not in candle_blob
    assert '"外层温度", "explanation_zh": "最冷' not in candle_blob

    # 17. CO is carbon monoxide, NEVER 二氧化碳（CO） (j_chem.u10.t08.s1)
    co_deck = compile_whiteboard_deck("j_chem.u10.t08.s1", path_id="p0b_gate")
    co_blob = json.dumps(co_deck.model_dump(), ensure_ascii=False)
    assert "二氧化碳（CO）" not in co_blob
    assert "二氧化碳(CO)" not in co_blob

    # 18. Water anomalous expansion peaks at 4°C, NOT 3°C (j_phys.u05.t08.s1)
    water_deck = compile_whiteboard_deck("j_phys.u05.t08.s1", path_id="p0b_gate")
    water_charts = [
        b.normalized_spec
        for fr in water_deck.frames
        for b in fr.blocks
        if b.kind == "micro_chart" and b.chart_type == "kpi_comparison_bar"
    ]
    assert water_charts
    bars_map = {bar.label: bar.value for bar in water_charts[0].bars}
    assert bars_map.get("4°C", 0) > bars_map.get("3°C", 99)

    # 19. Order statistics intuition sanitized across ALL sub-KCs of u_prob.u04.t06
    for sub_idx in (1, 2, 3):
        os_deck = compile_whiteboard_deck(f"u_prob.u04.t06.s{sub_idx}", path_id="p0b_gate")
        os_blob = json.dumps(os_deck.model_dump(), ensure_ascii=False)
        assert "分布函数的补集乘积" not in os_blob
        assert "最小值则是所有分布函数的直接乘积" not in os_blob

    # 20. Bivariate normal independence vs general uncorrelatedness (u_prob.u04.t08)
    for sub_idx in (1, 2, 3):
        bn_deck = compile_whiteboard_deck(f"u_prob.u04.t08.s{sub_idx}", path_id="p0b_gate")
        for fr in bn_deck.frames:
            for b in fr.blocks:
                if b.kind == "board_markdown" and "充要条件" in b.markdown:
                    assert "二维正态" in b.markdown

    # 21. Trig substitution process_steps (u_calc.u04.t04) must NEVER leak raw snake_case enum tokens
    trig_deck = compile_whiteboard_deck("u_calc.u04.t04.s1", path_id="p0b_gate")
    trig_blob = json.dumps(trig_deck.model_dump(), ensure_ascii=False)
    for bad_enum in ("tan_n", "sec_n", "sin_m_cos_n"):
        assert bad_enum not in trig_blob


def test_all_1212_compiled_decks_zero_mangled_math_zero_tts_leaks_and_sympy_qc() -> None:
    """Full-corpus compiled-deck invariant gate across all 1,212 offline topics."""
    import sympy as sp

    mangled_md: list[str] = []
    spoken_leaks: list[str] = []
    subtitle_leaks: list[str] = []
    qc_mismatches: list[str] = []

    sub_bad_re = re.compile(
        r"(?:0cdot无穷大|\[[AE]mid\s|\b[A-Z]\s+(?:cup|cap)\s+[A-Z]\b|\boverline[A-Z]\b"
        r"|\bnabla\s+[A-Za-z]|f'\(\s*xi\s*\)|[A-Za-z0-9\)\]]\s*分之"
        r"|(?<![A-Za-z0-9_\\])[A-Za-z\u0391-\u03C9\u0394]{1,3}_(?:\{[^}]+\}|[A-Za-z0-9\u4e00-\u9fff]{1,3})"
        r"|(?<![A-Za-z0-9\\])[A-Za-z0-9\)]\^(?:\{[^}]+\}|[-+]?[0-9A-Za-z]))"
    )
    spoken_bad_re = re.compile(r"(?:\$\$?|\\[A-Za-z]+|\{|\}|v_\{\s*\}|\bn\s*=\s*i\s*/\s*r\b|0cdot无穷大|\[[AE]mid\s)")

    compiled_count = 0
    for shard in sorted(_PACKS_DIR.glob("*.jsonl.gz")):
        with gzip.open(shard, "rt", encoding="utf-8") as fh:
            for line in fh:
                if not line.strip():
                    continue
                row = json.loads(line)
                tid = str(row.get("topic_id") or "")
                deck = compile_whiteboard_deck(f"{tid}.s1", path_id="full_gate")
                compiled_count += 1
                for fr in deck.frames:
                    fid = fr.frame_id
                    if spoken_bad_re.search(fr.narration.spoken_narration_zh):
                        spoken_leaks.append(f"{tid}:{fid}:{fr.narration.spoken_narration_zh[:90]!r}")

                    for sub_txt in [fr.narration.subtitle_zh] + [c.text for c in fr.narration.captions]:
                        if _has_unclosed_dollar(sub_txt):
                            subtitle_leaks.append(f"{tid}:{fid}:unclosed$:{sub_txt[:90]!r}")
                        outside = re.sub(r"\$\$[\s\S]*?\$\$|\$[^$\n]+\$", " ", sub_txt)
                        hit = sub_bad_re.search(outside)
                        if hit:
                            subtitle_leaks.append(f"{tid}:{fid}:{hit.group(0)!r}:{sub_txt[:90]!r}")

                    for blk in fr.blocks:
                        if blk.kind != "board_markdown":
                            continue
                        md = blk.markdown
                        if _has_unclosed_dollar(md):
                            mangled_md.append(f"{tid}:{fid}:unclosed$:{md[:90]!r}")
                        for m in re.finditer(r"(?<!\$)\$(?!\$)([^$\n]+)(?<!\$)\$(?!\$)", md):
                            span = m.group(1)
                            b_open = len(re.findall(r"(?<!\\)\{", span))
                            b_close = len(re.findall(r"(?<!\\)\}", span))
                            if b_open != b_close or span.count(r"\{") != span.count(r"\}"):
                                mangled_md.append(f"{tid}:{fid}:brace:{m.group(0)!r}")
                            if re.match(r"^\s*\)", span) or re.search(r"\(\s*$", span):
                                mangled_md.append(f"{tid}:{fid}:paren:{m.group(0)!r}")

                    if fr.quick_check and fr.quick_check.sympy_expr:
                        ans = fr.quick_check.expected_answer_canonical.strip()
                        if re.fullmatch(r"[-+]?\d+(?:\.\d+)?", ans):
                            try:
                                val = sp.sympify(fr.quick_check.sympy_expr)
                                if val.is_number:
                                    diff = abs(float(val.evalf()) - float(ans))
                                    if diff > 0.05:
                                        qc_mismatches.append(f"{tid}:{fid}:sympy={float(val.evalf())}!=ans={ans}")
                            except Exception:
                                pass

    assert compiled_count == 1212
    assert mangled_md == [], f"Mangled inline math in compiled board_md: {mangled_md[:10]}"
    assert spoken_leaks == [], f"Raw LaTeX/corrupted tokens in spoken TTS: {spoken_leaks[:10]}"
    assert subtitle_leaks == [], f"TTS/bare-script leaks in compiled subtitles: {subtitle_leaks[:10]}"
    assert qc_mismatches == [], f"Quick-check SymPy vs canonical answer mismatches: {qc_mismatches[:10]}"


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
    assert "padding:8px 10px 14px" in html
    assert "max-height:285px" in html
    assert "wb-sub-run" in html
    assert ".wb-sub-run sup" in html
    assert "isRunNode" in html
    assert "createElement('sub')" in html
    assert "$" not in html
    assert _passes_kit_html_guard(html)
    assert len(html.encode("utf-8")) < 65_536

    # All 4 production flex-container text-node + <sub> KitLab templates + ANOVA Greek-sub template stay enhanced & guard-compliant
    for kc_id in (
        "h_chem.u01.t02.s1",
        "h_phys.u06.t01.s1",
        "j_phys.u07.t01.s1",
        "h_phys.u07.t04.s1",
        "u_prob.u07.t11.s1",
        "h_math.u06.t01.s1",
    ):
        tpl_deck = compile_whiteboard_deck(kc_id, path_id="p0b_gate")
        assert tpl_deck.pinned_lab is not None
        tpl_html = tpl_deck.pinned_lab.html
        assert "<!--wb-p0b-kit-v1-->" in tpl_html
        assert ".wb-sub-run sup" in tpl_html
        assert "isRunNode" in tpl_html
        assert "[A-Za-z0-9\\u0391-\\u03C9]{1,3}" in tpl_html
        assert _passes_kit_html_guard(tpl_html)
        assert len(tpl_html.encode("utf-8")) < 65_536

    # Byte-for-byte parity between backend whiteboard_compiler.py and frontend kitLabHtml.ts
    kit_ts_path = (
        Path(__file__).resolve().parents[2]
        / "web"
        / "features"
        / "whiteboard"
        / "lib"
        / "kitLabHtml.ts"
    )
    kit_ts_src = kit_ts_path.read_text(encoding="utf-8")

    def _extract_ts_joined(var_name: str) -> str:
        match = re.search(rf"const {var_name} = \[(.*?)\]\.join\(\"\"\);", kit_ts_src, re.S)
        assert match is not None, f"Missing {var_name} in kitLabHtml.ts"
        items = re.findall(r'"((?:\\.|[^"\\])*)"', match.group(1))
        return "".join(json.loads(f'"{item}"') for item in items)

    assert _extract_ts_joined("WB_KIT_COMPACT_CSS") == _WB_KIT_COMPACT_CSS
    assert _extract_ts_joined("WB_KIT_SUBSCRIPT_JS") == _WB_KIT_SUBSCRIPT_JS

    # Idempotency & size ceiling guard
    assert _enhance_whiteboard_kit_html(html) == html
    near_limit = "<html><head></head><body>" + ("a" * 64_900) + "</body></html>"
    assert _enhance_whiteboard_kit_html(near_limit) == near_limit
