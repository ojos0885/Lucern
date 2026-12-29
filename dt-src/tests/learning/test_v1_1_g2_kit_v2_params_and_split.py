"""Lucern v1.1 Batch G2 regression gate: lazy kit_v2 split, 82 param schemas, DOM sensitivity,
3,368 KC default_params ratchet, u_prob 3 new labs math invariants, and runtime overrides.
"""

from __future__ import annotations

import ast
from collections import defaultdict
import json
import os
from pathlib import Path
import re
import shutil
import statistics
import subprocess
import sys
import time
from typing import Any

import pytest

from deeptutor.agents.visualize.utils import validate_and_audit_visualization
from deeptutor.learning.atlas.html_templates import (
    EXTRA_15_TEMPLATE_IDS,
    FIRST_64_TEMPLATE_IDS,
    G6_12_TEMPLATE_IDS,
    KIT_V2_TEMPLATE_IDS,
    TEMPLATE_BUILDERS,
    U_PROB_G2_TEMPLATE_IDS,
    render_visualizer_template,
)
from deeptutor.learning.atlas.kit_v2.param_schemas import (
    DECORATIVE_KEYS,
    PARAM_SCHEMAS,
    clamp_and_validate_params,
    validate_params_strict,
)
from deeptutor.learning.atlas.kit_v2.registry import WAVE_B_6_TEMPLATE_IDS
from deeptutor.learning.atlas.loader import AtlasRegistry, get_atlas_registry
from deeptutor.learning.atlas.validator import validate_v2_atlas
from deeptutor.learning.models import StepScaffoldProblemSpec
from deeptutor.services.practice.step_scaffold_runtime import _render_step_visualizer
from tests.learning.test_v1_1_g1_kit_and_diagram_fixes import (
    _assert_no_raw_exponents,
    _parse_html_for_node,
    _run_node_templates,
)

_DT_SRC = Path(__file__).resolve().parents[2]
_ATLAS_DIR = _DT_SRC / "deeptutor" / "learning" / "atlas"
_KIT_V2_DIR = _ATLAS_DIR / "kit_v2"
_SUBJECTS_CODE_DIR = _KIT_V2_DIR / "subjects"
_ATLAS_SUBJECTS_DATA_DIR = _ATLAS_DIR / "subjects"


def _run_fresh_python(code: str) -> str:
    env = dict(os.environ)
    existing_pp = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = f"{_DT_SRC}{os.pathsep}{existing_pp}" if existing_pp else str(_DT_SRC)
    proc = subprocess.run(
        [sys.executable, "-B", "-c", code],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=env,
        check=False,
    )
    assert proc.returncode == 0, f"Subprocess failed: {proc.stderr}\n{proc.stdout}"
    return proc.stdout.strip()


# ── 1. 79-Template Split Equivalence & Subject Module Line Cap ────────────────


def test_g2_82_catalog_order_and_79_split_equivalence() -> None:
    assert len(FIRST_64_TEMPLATE_IDS) == 64
    assert len(EXTRA_15_TEMPLATE_IDS) == 15
    assert len(U_PROB_G2_TEMPLATE_IDS) == 3
    assert len(G6_12_TEMPLATE_IDS) == 12
    assert len(WAVE_B_6_TEMPLATE_IDS) == 6
    assert len(KIT_V2_TEMPLATE_IDS) == 106
    assert len(set(KIT_V2_TEMPLATE_IDS)) == 106
    assert KIT_V2_TEMPLATE_IDS[:64] == FIRST_64_TEMPLATE_IDS
    assert KIT_V2_TEMPLATE_IDS[64:79] == EXTRA_15_TEMPLATE_IDS
    assert KIT_V2_TEMPLATE_IDS[79:82] == U_PROB_G2_TEMPLATE_IDS
    assert KIT_V2_TEMPLATE_IDS[82:94] == G6_12_TEMPLATE_IDS
    assert KIT_V2_TEMPLATE_IDS[94:100] == WAVE_B_6_TEMPLATE_IDS
    assert list(TEMPLATE_BUILDERS.keys()) == list(KIT_V2_TEMPLATE_IDS)

    for tid in KIT_V2_TEMPLATE_IDS[:79]:
        html_none = render_visualizer_template(tid)
        html_empty = render_visualizer_template(tid, {})
        schema_defaults = {k: spec.default for k, spec in PARAM_SCHEMAS[tid].items()}
        html_schema = render_visualizer_template(tid, schema_defaults)
        assert html_none == html_empty == html_schema, f"{tid} default vs schema-default mismatch"
        audit = validate_and_audit_visualization("html", html_none, attempt=1)
        assert audit.ok, f"{tid} audit failed: {audit.hard_errors}"


def test_kit_v2_subject_files_under_1100_lines() -> None:
    subject_files = sorted(p for p in _SUBJECTS_CODE_DIR.glob("*.py") if p.name != "__init__.py")
    assert len(subject_files) >= 14
    for py_file in subject_files:
        line_count = len(py_file.read_text(encoding="utf-8").splitlines())
        assert 50 <= line_count <= 1100, f"{py_file.name} has {line_count} lines (cap 1100)"


# ── 2. True Lazy Import Assertions in Fresh Subprocesses ──────────────────────


def test_true_lazy_import_atlas_and_kit_v2_subprocesses() -> None:
    # 1. import deeptutor.learning.atlas: 0 subjects, no visualize, no registry;
    #    in-pytest ceiling 900 ms allows pytest CPU contention (standalone <= 550 ms).
    probe_atlas = (
        "import json, sys, time; "
        "t0 = time.perf_counter(); "
        "import deeptutor.learning.atlas; "
        "ms = (time.perf_counter() - t0) * 1000.0; "
        "print(json.dumps({"
        "'ms': ms, "
        "'subjects': sorted(m for m in sys.modules if 'kit_v2.subjects.' in m), "
        "'visualize': 'deeptutor.agents.visualize' in sys.modules, "
        "'registry': 'deeptutor.learning.atlas.kit_v2.registry' in sys.modules"
        "}))"
    )
    samples = [json.loads(_run_fresh_python(probe_atlas)) for _ in range(3)]
    for s in samples:
        assert s["subjects"] == [], s
        assert s["visualize"] is False, s
        assert s["registry"] is False, s
    median_ms = statistics.median(s["ms"] for s in samples)
    assert median_ms <= 900.0, f"Median import atlas took {median_ms:.1f} ms (> 900 ms)"

    # 2. Importing KIT_V2_TEMPLATE_IDS & TEMPLATE_BUILDERS from html_templates loads 0 subject modules
    probe_facade = (
        "import json, sys; "
        "from deeptutor.learning.atlas.html_templates import KIT_V2_TEMPLATE_IDS, TEMPLATE_BUILDERS; "
        "print(json.dumps({"
        "'sympy': 'sympy' in sys.modules, "
        "'ids_len': len(KIT_V2_TEMPLATE_IDS), "
        "'builders_len': len(TEMPLATE_BUILDERS), "
        "'contains': 'math_geom_svg_v1' in TEMPLATE_BUILDERS, "
        "'subjects': sorted(m for m in sys.modules if 'kit_v2.subjects.' in m)"
        "}))"
    )
    res_facade = json.loads(_run_fresh_python(probe_facade))
    assert res_facade["ids_len"] == 106
    assert res_facade["builders_len"] == 106
    assert res_facade["contains"] is True
    assert res_facade["subjects"] == []
    assert res_facade["sympy"] is False

    # 3. Rendering a single j_math template loads ONLY j_math (0 other subject modules)
    probe_single = (
        "import json, sys; "
        "from deeptutor.learning.atlas.html_templates import render_visualizer_template; "
        "html = render_visualizer_template('math_geom_svg_v1'); "
        "print(json.dumps({"
        "'len': len(html), "
        "'subjects': sorted(m for m in sys.modules if 'kit_v2.subjects.' in m)"
        "}))"
    )
    res_single = json.loads(_run_fresh_python(probe_single))
    assert res_single["len"] > 500
    assert res_single["subjects"] == ["deeptutor.learning.atlas.kit_v2.subjects.j_math"]


# ── 3. PARAM_SCHEMAS Completeness, Pure-Stdlib AST & C-03 Strict Validation ───


def test_param_schemas_completeness_and_pure_stdlib_ast() -> None:
    assert len(PARAM_SCHEMAS) == 106
    assert set(PARAM_SCHEMAS.keys()) == set(KIT_V2_TEMPLATE_IDS)

    forbidden_prefixes = (
        "jsonschema",
        "sympy",
        "fastapi",
        "deeptutor.api",
        "deeptutor.agents",
        "deeptutor.config",
        "electron",
    )
    py_targets = [p for p in _KIT_V2_DIR.rglob("*.py") if "__pycache__" not in p.parts]
    assert len(py_targets) >= 18
    for py_file in py_targets:
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    # Only the explicit symbolic verifier may load SymPy.
                    if py_file == _KIT_V2_DIR / "geom_sympy_verifier.py" and alias.name == "sympy":
                        continue
                    assert not alias.name.startswith(forbidden_prefixes), (
                        f"{py_file.name} illegally imports {alias.name!r}"
                    )
            elif isinstance(node, ast.ImportFrom) and node.module:
                if (
                    py_file == _KIT_V2_DIR / "geom_sympy_verifier.py"
                    and node.module == "sympy.parsing.sympy_parser"
                ):
                    continue
                assert not node.module.startswith(forbidden_prefixes), (
                    f"{py_file.name} illegally imports from {node.module!r}"
                )


def test_validate_params_strict_c03_traps_and_aliases() -> None:
    # C-03 percent vs decimal traps and physical/math bounds
    assert validate_params_strict("prob_bayes_rect_v1", {"prior": 0.01})
    assert validate_params_strict("prob_bayes_rect_v1", {"tpr": 0.99})
    assert validate_params_strict("prob_bayes_rect_v1", {"fpr": 0.05})
    assert (
        validate_params_strict("prob_bayes_rect_v1", {"prior": 5.0, "tpr": 95.0, "fpr": 3.0}) == []
    )

    assert validate_params_strict("phys_hydro_buoyancy_v1", {"rho_obj": 2.5})
    assert validate_params_strict("phys_hydro_buoyancy_v1", {"rho_obj": 1.2}) == []

    assert validate_params_strict("hmath_normal_hist_v1", {"p_pct": 0.5})
    assert validate_params_strict("hmath_normal_hist_v1", {"p_pct": 68}) == []

    # Cross-field constraints
    assert validate_params_strict("linalg_four_subspaces_v1", {"m": 2, "n": 3, "r": 4})
    assert validate_params_strict("linalg_four_subspaces_v1", {"m": 3, "n": 3, "r": 2}) == []

    assert validate_params_strict("ucalc_deriv_tangent_mvt_v1", {"a": 1.0, "b": 0.5})
    assert validate_params_strict("ucalc_deriv_tangent_mvt_v1", {"a": 0.2, "b": 0.2})
    assert validate_params_strict("ucalc_deriv_tangent_mvt_v1", {"a": -1.0, "b": 1.5}) == []

    # Unknown keys, bool-for-number, NaN/Inf, '$' in string
    assert validate_params_strict("math_geom_svg_v1", {"unknown_key": 1})
    assert validate_params_strict("math_geom_svg_v1", {"angle": True})
    assert validate_params_strict("math_geom_svg_v1", {"k": False})
    assert validate_params_strict("math_geom_svg_v1", {"k": float("nan")})
    assert validate_params_strict("math_geom_svg_v1", {"k": float("inf")})
    assert validate_params_strict("chem_redox_stepper_v1", {"equation": "$x$"})

    # Decorative keys zeroed out in Wave B (equation & p1/p2 wired into DOM) + alias normalization
    assert DECORATIVE_KEYS == {}
    assert validate_params_strict("math_circle_tangent_v1", {"distance": 8.0}) == []
    clean, was_scaled = clamp_and_validate_params(
        "math_circle_tangent_v1",
        {"distance": 8.0},
        kc_params={"d": 6.0},
    )
    assert clean["d"] == 8.0
    assert "distance" not in clean
    assert was_scaled is False


# ── 4. Node V8 DOM Sensitivity Test Across All 82 Templates ───────────────────


def _pick_non_decorative_alt_params(tid: str) -> dict[str, Any]:
    if tid == "hmath_normal_hist_v1":
        return {"mu": 1.8}
    schema = PARAM_SCHEMAS[tid]
    dec = DECORATIVE_KEYS.get(tid, frozenset())
    alt: dict[str, Any] = {}
    for name, sp in schema.items():
        if name in dec:
            continue
        if sp.kind == "enum" and len(sp.choices) >= 2:
            alt[name] = next(c for c in sp.choices if c != sp.default)
        elif sp.kind == "bool":
            alt[name] = not bool(sp.default)
        elif sp.kind == "int":
            if sp.choices and len(sp.choices) >= 2:
                alt[name] = next(c for c in sp.choices if c != sp.default)
            else:
                lo, hi = int(sp.min_val), int(sp.max_val)  # type: ignore[arg-type]
                cand = hi if abs(hi - int(sp.default)) >= abs(int(sp.default) - lo) else lo
                if cand == int(sp.default):
                    cand = lo + 1 if lo + 1 <= hi else hi
                alt[name] = cand
        elif sp.kind == "float":
            lo, hi = float(sp.min_val), float(sp.max_val)  # type: ignore[arg-type]
            cand = round(
                hi if abs(hi - float(sp.default)) >= abs(float(sp.default) - lo) else lo, 3
            )
            if abs(cand - float(sp.default)) < 1e-6:
                cand = round((lo + hi) / 2.0, 3)
            alt[name] = cand
    if tid == "linalg_four_subspaces_v1":
        alt["m"] = 4
        alt["n"] = 4
        alt["r"] = 1
    elif tid == "ucalc_deriv_tangent_mvt_v1":
        alt["a"] = -1.4
        alt["b"] = 2.0
    return alt


def test_all_82_templates_node_v8_dom_sensitivity_including_hmath_mu() -> None:
    if shutil.which("node") is None:
        pytest.skip("node executable not available for V8 DOM sensitivity test")

    cases: list[dict[str, Any]] = []
    for tid in KIT_V2_TEMPLATE_IDS:
        alt = _pick_non_decorative_alt_params(tid)
        for tag, params in (("base", {}), ("alt", alt)):
            html = render_visualizer_template(tid, params)
            dom, tpl_scripts, _ = _parse_html_for_node(html)
            cases.append(
                {
                    "id": f"{tid}::{tag}",
                    "dom": dom,
                    "scripts": tpl_scripts,
                    "exerciseAll": False,
                }
            )

    results = _run_node_templates(cases)
    by_id = {r["id"]: r for r in results}
    bad_tok = re.compile(r"\b(?:NaN|Infinity|undefined)\b")

    for tid in KIT_V2_TEMPLATE_IDS:
        r0 = by_id[f"{tid}::base"]
        r1 = by_id[f"{tid}::alt"]
        assert r0["ok"], f"{tid} base JS error: {r0.get('error')}"
        assert r1["ok"], f"{tid} alt JS error: {r1.get('error')}"
        st0 = r0["states"][0]
        st1 = r1["states"][0]

        for label, st in (("base", st0), ("alt", st1)):
            for kpi in st["kpis"]:
                assert not bad_tok.search(kpi["text"]), f"{tid} ({label}) KPI NaN/Inf: {kpi}"
            for txt in st["texts"]:
                assert not bad_tok.search(txt["text"]), f"{tid} ({label}) text NaN/Inf: {txt}"
            for geom in st["allSvgGeom"]:
                for ak, av in geom["attrs"].items():
                    if ak in (
                        "x",
                        "y",
                        "x1",
                        "y1",
                        "x2",
                        "y2",
                        "cx",
                        "cy",
                        "r",
                        "rx",
                        "ry",
                        "width",
                        "height",
                        "d",
                        "points",
                    ):
                        assert "NaN" not in av and "Infinity" not in av, (
                            f"{tid} ({label}) {geom['tag']}#{geom['id']} {ak}={av!r}"
                        )

        assert (st0["allSvgGeom"], st0["texts"]) != (st1["allSvgGeom"], st1["texts"]), (
            f"{tid} failed SVG/DOM sensitivity mutation"
        )


# ── 5. 3,368 KC default_params Ratchet & Shard Size Cap ───────────────────────


def _effective_dp_key(tid: str, dp: dict[str, Any]) -> tuple[tuple[str, Any], ...]:
    dec = DECORATIVE_KEYS.get(tid, frozenset())
    return tuple(sorted((k, v) for k, v in dp.items() if k not in dec))


def test_3368_kc_default_params_ratchet_and_validate_v2_atlas() -> None:
    bound_kcs = 0
    nonempty_dp = 0
    default_intentional_cnt = 0
    topic_groups: dict[tuple[str, str, str], list[tuple[str, tuple[tuple[str, Any], ...]]]] = (
        defaultdict(list)
    )

    for uf in sorted(_ATLAS_SUBJECTS_DATA_DIR.glob("*/units/u*.json")):
        assert uf.stat().st_size < 60 * 1024, (
            f"Unit shard exceeds 60 KiB: {uf} ({uf.stat().st_size} B)"
        )
        data = json.loads(uf.read_text(encoding="utf-8"))
        unit_id = str(data.get("unit_id") or "")
        for kc in data.get("sub_kcs", []):
            vb = kc.get("visualizer_binding") or {}
            if vb.get("engine") != "html_kit_v2":
                continue
            bound_kcs += 1
            tid = str(vb.get("template_id") or "")
            assert tid in PARAM_SCHEMAS, (kc.get("sub_kc_id"), tid)
            dp = vb.get("default_params")
            assert isinstance(dp, dict) and len(dp) > 0, (
                f"Empty default_params on {kc.get('sub_kc_id')}"
            )
            nonempty_dp += 1
            if vb.get("param_profile") == "default_intentional":
                default_intentional_cnt += 1
            dec = DECORATIVE_KEYS.get(tid, frozenset())
            assert any(k not in dec for k in dp), (
                f"Decorative-only default_params on {kc.get('sub_kc_id')}: {dp}"
            )
            topic_id = str(kc.get("topic_id") or "")
            topic_groups[(unit_id, topic_id, tid)].append(
                (str(kc.get("sub_kc_id") or ""), _effective_dp_key(tid, dp))
            )

    assert bound_kcs >= 3519
    assert nonempty_dp == bound_kcs
    assert (default_intentional_cnt / bound_kcs) * 100.0 < 5.0

    # 0 adjacent same-topic duplicate (template_id, non_decorative_default_params)
    adjacent_dups: list[tuple[str, str, str]] = []
    for (unit_id, topic_id, tid), entries in topic_groups.items():
        if len(entries) <= 1:
            continue
        entries_sorted = sorted(entries, key=lambda x: x[0])
        for idx in range(len(entries_sorted) - 1):
            if entries_sorted[idx][1] == entries_sorted[idx + 1][1]:
                adjacent_dups.append((entries_sorted[idx][0], entries_sorted[idx + 1][0], tid))
    assert adjacent_dups == [], (
        f"Adjacent same-topic duplicate default_params: {adjacent_dups[:10]}"
    )

    report = validate_v2_atlas()
    assert report["kcs"] == 3992
    assert report["subjects"] == 10
    assert report["modules"] == 121


# ── 6. u_prob 3 New Labs Mathematical Invariants ──────────────────────────────


def test_u_prob_g2_3_labs_mathematical_invariants() -> None:
    if shutil.which("node") is None:
        pytest.skip("node executable not available for u_prob_g2 math invariant checks")

    raw_cases = [
        (
            "pev_bal",
            "prob_expectation_variance_balance_v1",
            {"mode": "discrete_balance", "mu": 1.2, "sigma": 1.5, "skew": 0.4},
        ),
        (
            "pmm_unif_biased",
            "prob_mle_mom_estimator_v1",
            {
                "mode": "mom_vs_mle",
                "dist": "uniform",
                "theta_true": 3.5,
                "n_sample": 25,
                "bias": "biased",
            },
        ),
        (
            "pmm_unif_unbiased",
            "prob_mle_mom_estimator_v1",
            {
                "mode": "mom_vs_mle",
                "dist": "uniform",
                "theta_true": 3.5,
                "n_sample": 25,
                "bias": "unbiased",
            },
        ),
        (
            "pmm_norm_unbiased",
            "prob_mle_mom_estimator_v1",
            {
                "mode": "consistency",
                "dist": "normal",
                "theta_true": 2.0,
                "n_sample": 20,
                "bias": "unbiased",
            },
        ),
        (
            "pmm_norm_biased",
            "prob_mle_mom_estimator_v1",
            {
                "mode": "consistency",
                "dist": "normal",
                "theta_true": 2.0,
                "n_sample": 20,
                "bias": "biased",
            },
        ),
        (
            "par_ols",
            "prob_anova_regression_ols_v1",
            {"mode": "r2_decomp", "preset": "linear_clean", "noise": 0.6},
        ),
        (
            "par_anova",
            "prob_anova_regression_ols_v1",
            {
                "mode": "anova_1way",
                "preset": "linear_clean",
                "group_gap": 1.5,
                "noise": 0.5,
                "alpha_pct": 5,
            },
        ),
    ]
    payload = []
    for cid, tid, p in raw_cases:
        html = render_visualizer_template(tid, p)
        dom, scripts, _ = _parse_html_for_node(html)
        payload.append({"id": cid, "dom": dom, "scripts": scripts, "exerciseAll": False})
    by_id = {r["id"]: r for r in _run_node_templates(payload)}

    # 1) Torque balance Σ(x_i - μ)p_i = 0: fulcrum x matches pxX(ex) and E(X) == foot μ
    st_bal = by_id["pev_bal"]["states"][0]
    ex_m = re.search(r"E\(X\)\s*=\s*([-+]?\d+\.\d+)", st_bal["kpis"][0]["text"])
    foot_m = re.search(r"支点\s*μ=([-+]?\d+\.\d+)", " ".join(t["text"] for t in st_bal["texts"]))
    assert ex_m and foot_m and ex_m.group(1) == foot_m.group(1)

    # 2) U(0, theta): MLE max(X_i) vs MoM 2*Xbar, and debiased ((n+1)/n)*max(X_i) > max(X_i)
    st_u_b = by_id["pmm_unif_biased"]["states"][0]
    st_u_u = by_id["pmm_unif_unbiased"]["states"][0]
    mle_m = re.search(r"θ̂ \(MLE\)\s*=\s*([-+]?\d+\.\d+)", st_u_b["kpis"][0]["text"])
    mom_m = re.search(r"θ̂ \(MoM\)\s*=\s*([-+]?\d+\.\d+)", st_u_b["kpis"][1]["text"])
    deb_m = re.search(r"纠偏\s*\(n\+1\)/n·max=([-+]?\d+\.\d+)", st_u_u["kpis"][3]["text"])
    assert mle_m and mom_m and deb_m
    mle_v = float(mle_m.group(1))
    mom_v = float(mom_m.group(1))
    deb_v = float(deb_m.group(1))
    assert mle_v != mom_v
    assert 0 < mle_v <= 3.5
    mean_label = re.search(r"X̄ = (\d+\.\d+)", st_u_b["byIdText"]["pmm-sub"])
    assert mean_label
    assert mom_v == pytest.approx(2 * float(mean_label.group(1)), abs=2e-5)
    assert abs(deb_v - (26.0 / 25.0) * mle_v) < 0.03

    # 3) n-1 Bessel correction: S^2 (unbiased) > S_n^2 (biased) by factor n/(n-1)
    st_nu = by_id["pmm_norm_unbiased"]["states"][0]
    st_nb = by_id["pmm_norm_biased"]["states"][0]
    s2u_m = re.search(r"S²=([-+]?\d+\.\d+)\s*\(n-1\)", st_nu["kpis"][3]["text"])
    s2b_m = re.search(r"Sn²=([-+]?\d+\.\d+)\s*\(n\)", st_nb["kpis"][3]["text"])
    assert s2u_m and s2b_m
    s2u, s2b = float(s2u_m.group(1)), float(s2b_m.group(1))
    assert s2u > s2b
    assert abs((s2u / s2b) - (20.0 / 19.0)) < 0.04

    # 4) OLS: SST = SSR + SSE & sum(e_i) = 0
    st_ols = by_id["par_ols"]["states"][0]
    ss_m = re.search(
        r"SST=([-+]?\d+\.\d+)\s*\|\s*SSR=([-+]?\d+\.\d+)\s*\|\s*SSE=([-+]?\d+\.\d+)",
        st_ols["kpis"][1]["text"],
    )
    se_m = re.search(r"Σe_i\s*=\s*([-+]?\d+\.\d+)", st_ols["kpis"][2]["text"])
    assert ss_m and se_m
    sst, ssr, sse = float(ss_m.group(1)), float(ss_m.group(2)), float(ss_m.group(3))
    assert abs(sst - (ssr + sse)) <= 0.2
    assert abs(float(se_m.group(1))) <= 0.002

    # 5) ANOVA: F = MSB / MSW
    st_an = by_id["par_anova"]["states"][0]
    all_txt = " ".join(t["text"] for t in st_an["texts"])
    ms_m = re.search(r"MSB=([-+]?\d+\.\d+)\s*\|\s*MSW=([-+]?\d+\.\d+)", all_txt)
    f_m = re.search(r"ANOVA F\s*=\s*([-+]?\d+\.\d+)", st_an["kpis"][3]["text"])
    assert ms_m and f_m
    msb, msw, f_val = float(ms_m.group(1)), float(ms_m.group(2)), float(f_m.group(1))
    assert msb > 0 and msw > 0
    # MSB/MSW are formatted to 2 decimal places in SVG text, so allow rounding delta
    assert abs(f_val - (msb / msw)) / max(1.0, f_val) < 0.15


# ── 7. Runtime kc_id/lang & StepScaffoldProblemSpec lab_param_overrides ───────


def test_runtime_kc_id_lang_and_step_scaffold_lab_param_overrides_scaling() -> None:
    reg = get_atlas_registry()
    assert isinstance(reg, AtlasRegistry)

    # 1. AtlasRegistry.render_visualizer_template(..., kc_id=..., lang="zh"/"en")
    html_zh = reg.render_visualizer_template(
        "math_geom_svg_v1",
        kc_id="j_math.u08.t09.s1",
        lang="zh",
    )
    html_en = reg.render_visualizer_template(
        "math_geom_svg_v1",
        kc_id="j_math.u08.t09.s1",
        lang="en",
    )
    assert '<html lang="zh-CN"' in html_zh
    assert '<html lang="en"' in html_en

    # Differentiated KC default_params on same template produce distinct HTML
    same_tpl_kcs = [
        kc.atlas_kc_id
        for kc in reg.iter_all_kcs()
        if (kc.visualizer_binding or {}).get("engine") == "html_kit_v2"
        and (kc.visualizer_binding or {}).get("template_id") == "math_geom_svg_v1"
    ]
    assert len(same_tpl_kcs) >= 2
    rendered_variants = {
        reg.render_visualizer_template("math_geom_svg_v1", kc_id=kid) for kid in same_tpl_kcs[:6]
    }
    assert len(rendered_variants) >= 2

    # 2. step_scaffold_runtime._render_step_visualizer clamps out-of-range problem_overrides
    kc = reg.get_kc("j_math.u08.t09.s1")
    spec_scaled = StepScaffoldProblemSpec(
        problem_id="g2_scale_test_1",
        atlas_kc_id=kc.atlas_kc_id,
        subject_id=kc.subject_id,
        stem_zh="已知直角三角形角度 89 度，比例 9.5",
        steps=[],
        final_answer="1",
        lab_param_overrides={"angle": 89, "k": 9.5},
    )
    html_scaled, meta_scaled = _render_step_visualizer(kc, spec_scaled, kc_id=kc.atlas_kc_id)
    assert meta_scaled["scaled_for_display"] is True
    assert meta_scaled["scaled_notice_zh"] == "按比例示意"
    assert 'data-scaled-for-display="true"' in html_scaled
    assert "按比例示意" in html_scaled
    assert "$" not in html_scaled

    # In-range overrides do not trigger scaled banner
    spec_ok = StepScaffoldProblemSpec(
        problem_id="g2_scale_test_2",
        atlas_kc_id=kc.atlas_kc_id,
        subject_id=kc.subject_id,
        stem_zh="标准参数",
        steps=[],
        final_answer="1",
        lab_param_overrides={"angle": 45, "k": 1.5},
    )
    html_ok, meta_ok = _render_step_visualizer(kc, spec_ok, kc_id=kc.atlas_kc_id)
    assert meta_ok["scaled_for_display"] is False
    assert 'data-scaled-for-display="true"' not in html_ok


# ── 8. Red-Team Challenger Regressions ────────────────────────────────────────


def test_unsafe_str_params_rejected_and_sanitized_end_to_end() -> None:
    errs_http = validate_params_strict(
        "chem_redox_stepper_v1",
        {"bridge": "salt", "equation": "http://evil.com"},
    )
    assert errs_http
    errs_eq = validate_params_strict(
        "chem_redox_stepper_v1",
        {"bridge": "single", "equation": "http://evil.com"},
    )
    assert errs_eq and any("equation" in e for e in errs_eq), errs_eq

    errs_https = validate_params_strict(
        "bio_punnett_pedigree_v1",
        {"mode": "mono", "p1": "https://evil.com/x.js"},
    )
    assert errs_https and any("p1" in e for e in errs_https), errs_https

    errs_caret = validate_params_strict("chem_redox_stepper_v1", {"equation": "x^2"})
    assert errs_caret and any("equation" in e for e in errs_caret), errs_caret

    # clamp_and_validate_params & render_visualizer_template must fall back safely
    for tid, bad in (
        ("chem_redox_stepper_v1", {"bridge": "single", "equation": "http://evil.com"}),
        ("chem_redox_stepper_v1", {"equation": "x^2"}),
        ("bio_punnett_pedigree_v1", {"mode": "mono", "p1": "https://evil.com/x.js"}),
    ):
        clean, _ = clamp_and_validate_params(tid, bad)
        assert "http" not in str(clean).lower()
        assert "^" not in str(clean)
        html = render_visualizer_template(tid, bad)
        assert "http://" not in html.lower() and "https://" not in html.lower()
        _assert_no_raw_exponents(html)


def test_same_layer_conflicting_primary_and_alias_keys() -> None:
    errs = validate_params_strict("math_circle_tangent_v1", {"d": 6.0, "distance": 9.0})
    assert errs and any("conflicting" in e or "distance" in e for e in errs), errs

    # Insertion-order independent: primary key 'd' always wins over alias 'distance'
    clean_a, scaled_a = clamp_and_validate_params(
        "math_circle_tangent_v1", {"d": 6.0, "distance": 9.0}
    )
    clean_b, scaled_b = clamp_and_validate_params(
        "math_circle_tangent_v1", {"distance": 9.0, "d": 6.0}
    )
    assert clean_a["d"] == 6.0 and "distance" not in clean_a and scaled_a is False
    assert clean_b["d"] == 6.0 and "distance" not in clean_b and scaled_b is False


def test_sibling_sub_kcs_node_v8_dom_uniqueness() -> None:
    if shutil.which("node") is None:
        pytest.skip("node executable not available for sibling V8 DOM uniqueness test")

    reg = get_atlas_registry()
    sibling_pairs = (
        ("j_math.u04.t06.s1", "j_math.u04.t06.s2"),
        ("u_linalg.u06.t01.s2", "u_linalg.u06.t01.s3"),
        ("h_chem.u05.t01.s1", "h_chem.u05.t01.s2"),
        ("u_calc.u02.t01.s2", "u_calc.u02.t01.s3"),
        ("u_prob.u02.t05.s1", "u_prob.u02.t05.s2"),
        ("h_math.u13.t04.s2", "h_math.u13.t04.s3"),
        ("h_phys.u01.t04.s1", "h_phys.u01.t04.s2"),
        ("h_bio.u06.t01.s2", "h_bio.u06.t01.s3"),
        ("h_phys.u06.t07.s1", "h_phys.u06.t07.s2"),
        ("j_phys.u01.t01.s3", "j_phys.u01.t01.s4"),
        ("u_calc.u12.t08.s1", "u_calc.u12.t08.s2"),
    )

    cases: list[dict[str, Any]] = []
    for kc_a, kc_b in sibling_pairs:
        for kid in (kc_a, kc_b):
            kc = reg.get_kc(kid)
            vb = kc.visualizer_binding or {}
            assert vb.get("engine") == "html_kit_v2", kid
            tid = str(vb.get("template_id") or "")
            html = render_visualizer_template(tid, kc_id=kid)
            dom, tpl_scripts, _ = _parse_html_for_node(html)
            cases.append({"id": kid, "dom": dom, "scripts": tpl_scripts, "exerciseAll": False})

    results = _run_node_templates(cases)
    by_id = {r["id"]: r for r in results}
    for kc_a, kc_b in sibling_pairs:
        ra, rb = by_id[kc_a], by_id[kc_b]
        assert ra["ok"], f"{kc_a} JS failure: {ra.get('error')}"
        assert rb["ok"], f"{kc_b} JS failure: {rb.get('error')}"
        sa, sb = ra["states"][0], rb["states"][0]
        assert (sa["allSvgGeom"], sa["kpis"], sa["texts"]) != (
            sb["allSvgGeom"],
            sb["kpis"],
            sb["texts"],
        ), f"Sibling pair {(kc_a, kc_b)} produced identical Node V8 DOM!"


def test_distribution_presets_show_only_defined_quantities():
    from math import erfc, sqrt

    from tests.learning.test_v1_1_g1_kit_and_diagram_fixes import _exec_single_template

    result = _exec_single_template(
        "prob_expectation_variance_balance_v1",
        {"mu": 0.0, "sigma": 1.0, "mode": "discrete_balance", "preset": "symmetric"},
        custom_actions=[
            {"type": "setSeg", "segId": "pev-preset", "value": "cauchy_diverge"},
            {"type": "snapshot", "tag": "cauchy"},
            {"type": "setSlider", "id": "pev-sigma", "value": 20},
            {"type": "snapshot", "tag": "cauchy_scaled"},
            {"type": "setSeg", "segId": "pev-preset", "value": "symmetric"},
            {"type": "setSeg", "segId": "pev-mode", "value": "chebyshev"},
            {"type": "setSlider", "id": "pev-k", "value": 20},
            {"type": "snapshot", "tag": "normal"},
            {"type": "setSeg", "segId": "pev-mode", "value": "covariance"},
            {"type": "setSeg", "segId": "pev-preset", "value": "quadratic_uncorr"},
            {"type": "snapshot", "tag": "quadratic"},
            {"type": "click", "id": "pev-reset"},
            {"type": "snapshot", "tag": "restored"},
        ],
    )
    states = {s["tag"]: s for s in result["states"]}
    for label, radius in (("cauchy", 6), ("cauchy_scaled", 12)):
        text = states[label]["byIdText"]
        assert "不存在" in text["pev-k1"] and "不存在" in text["pev-k2"]
        assert "方差界不适用" in text["pev-k3"] and "无定义" in text["pev-k4"]
        assert text["pev-kv"] == "—"
        assert text["pev-foot"] == f"x ∈ [{-radius:.2f}, {radius:.2f}]"
        assert states[label]["elements"]["pev-g-bal"]["display"] == "none"
        assert states[label]["elements"]["pev-cauchy"]["display"] == "inline"

    # The plotted interval is ±6 scale units. Doubling the scale changes the
    # horizontal labels but leaves the standardized Cauchy curve invariant.
    paths = [
        states[k]["elements"]["pev-cauchy-p"]["attrs"]["d"] for k in ("cauchy", "cauchy_scaled")
    ]
    assert paths[0] == paths[1]
    samples = re.findall(r"L(\d+\.\d+) (\d+\.\d+)", paths[0])
    assert len(samples) > 100
    for x, y in samples:
        z = (float(x) - 230) / 30
        assert float(y) == pytest.approx(290 - 200 / (1 + z * z), abs=0.001)

    normal = states["normal"]
    assert normal["elements"]["pev-cauchy"]["display"] == "none"
    assert normal["elements"]["pev-g-cheb"]["display"] == "inline"
    tail = erfc(2 / sqrt(2))
    assert normal["byIdText"]["pev-k3"] == f"P(|X−μ|≥kσ) ≈ {tail:.5f} ≤ {1 / 4:.5f}"

    # The u05 lesson uses a symmetric five-point distribution. Both displayed
    # coordinates are standardized, with the second a function of the first.
    quad = states["quadratic"]
    assert quad["elements"]["pev-g-cov"]["display"] == "inline"
    assert "Cov = 0.0000" in quad["byIdText"]["pev-k4"]
    assert "Var(X+Y) = 8.0000" in quad["byIdText"]["pev-k4"]
    assert "Var(X−Y) = 8.0000" in quad["byIdText"]["pev-difference"]
    points = [
        el["attrs"] for el in quad["allSvgGeom"] if el["parentId"] == "pev-pts" and not el["hidden"]
    ]
    assert len(points) == 5
    weights = [float(el["data-p"]) for el in points]
    assert weights == pytest.approx([0.1, 0.2, 0.4, 0.2, 0.1])
    assert [float(el["r"]) ** 2 / 256 for el in points] == pytest.approx(weights)
    xs = [float(el["cx"]) - 222 for el in points]
    ys = [174 - float(el["cy"]) for el in points]
    assert max(map(abs, xs + ys)) == pytest.approx(94)
    assert xs == sorted(xs) and len(set(xs)) == 5

    def mean(values):
        return sum(p * v for p, v in zip(weights, values, strict=True))

    scale = sqrt(mean([x * x for x in xs]))
    u, v = [x / scale for x in xs], [y / scale for y in ys]
    assert mean(u) == pytest.approx(0) and mean(v) == pytest.approx(0)
    assert mean([y * y for y in v]) == pytest.approx(1)
    assert mean([x * y for x, y in zip(u, v, strict=True)]) == pytest.approx(0)
    sd = sqrt(mean([(x * x - 1) ** 2 for x in u]))
    assert v == pytest.approx([(x * x - 1) / sd for x in u])
    restored = states["restored"]
    assert restored["kpis"] == states["initial"]["kpis"]
    assert restored["allSvgGeom"] == states["initial"]["allSvgGeom"]
