"""Wave B Track E2 static gates: unique per-KC option sets and scene-KC / diagram hygiene."""

from __future__ import annotations

from collections import defaultdict
import gzip
import hashlib
import json
from pathlib import Path
import re
from typing import Any

from deeptutor.learning.atlas import get_atlas_registry
from deeptutor.learning.atlas.kit_v2.geom_html_host import render_geom_scene_html
from deeptutor.learning.atlas.kit_v2.geom_solver import normalize_analytic2d_scene_viewport
from deeptutor.learning.atlas.kit_v2.param_schemas import (
    DECORATIVE_KEYS,
    PARAM_SCHEMAS,
    validate_params_strict,
)
from deeptutor.learning.atlas.kit_v2.registry import (
    KIT_V2_TEMPLATE_IDS,
    has_geom_scene,
    render_visualizer_template,
)
from deeptutor.learning.atlas.kit_v2.scene_store import get_geom_scene
from deeptutor.learning.whiteboard_compiler import _resolve_kit_lab_block
from deeptutor.services.practice.step_scaffold_runtime import _prepare_problem_spec

_DT_SRC = Path(__file__).resolve().parents[2]
_ATLAS_ROOT = _DT_SRC / "deeptutor" / "learning" / "atlas"
_BANKS_ROOT = _ATLAS_ROOT / "banks"
_SUBJECTS_ROOT = _ATLAS_ROOT / "subjects"
_PACKS_ROOT = _ATLAS_ROOT / "offline_packs"
_KIT_V2_ROOT = _ATLAS_ROOT / "kit_v2"

_PARAM_BOILER_RE = re.compile(r"(?:取参数|基准参数)")
_SCENARIO_TAG_RE = re.compile(r"在「\{[^}]+\}」情境中|围绕核心考点")
_INTERNAL_ID_RE = re.compile(
    r"[（(]\s*(?:\*\*)?\s*(?:"
    r"科内并行起点(?:\s*#\d+)?"
    r"|[MI]\d+[a-z]?"
    r"|L[0-2]"
    r"|Tier\s*[A-C]"
    r"|(?:0|零)\s*依赖[^（）()]*"
    r"|无前置[^（）()]*"
    r"|必做(?:实验)?[^（）()]*"
    r"|(?:必修|选必|选择性必修)[一二三四五1-5][^（）()]*"
    r")\s*(?:\*\*)?\s*[）)]"
)
_INTERNAL_EXTRA_RE = re.compile(
    r"(?:【缺口[①-⑩\d]+】|\[补缺\]|【补缺】|\[整章补齐\]|\bpep_2012\b)"
)

_CROSS_SCENE_SPECS: tuple[tuple[str, str, str], ...] = (
    ("h_chem_sulfuric_shows_fecl3", "硫酸", "chem_redox_stepper_v1"),
    ("j_phys_melting_shows_4stroke", "熔|沸|比热容|物态|温度", "phys_measure_thermal_lab_v1"),
    ("j_phys_engine_bound_to_pulley", "冲程|汽油机|柴油机|热机|热值", "phys_j_energy_work_pulley_v1"),
    ("h_math_induction_shows_telescoping", "归纳法|递推|差比|分组求和", "h_math.u12.t08.telescoping_bars"),
    ("j_chem_salt_purify_on_water_electrolysis", "粗盐", "jchem_water_electrolysis_lab_v1"),
    ("h_chem_salt_purify_on_cl2_gas", "粗盐", "chem_gas_apparatus_chain_v1"),
    ("h_math_line_bound_to_conic", "直线|倾斜角|斜率|截距|平行|垂直|距离|对称", "hmath_conic_ecc_v1"),
)


def _normalize_opt_set(opts: Any) -> tuple[str, ...]:
    if isinstance(opts, dict):
        vals = [str(v).strip() for v in opts.values() if str(v).strip()]
    elif isinstance(opts, list):
        vals = [str(v).strip() for v in opts if str(v).strip()]
    else:
        return ()
    return tuple(sorted(vals))


def _read_jsonl_gz(path: Path) -> list[dict[str, Any]]:
    raw = gzip.decompress(path.read_bytes()).decode("utf-8")
    return [json.loads(line) for line in raw.splitlines() if line.strip()]


def test_no_duplicate_kc_option_sets() -> None:
    """Assert 0 duplicate option sets across distinct sub_kc_ids (3,992 specs, seeds 0..2)."""
    reg = get_atlas_registry()
    bank_files = sorted(_BANKS_ROOT.rglob("u*.json"))
    assert len(bank_files) == 121

    raw_eedi_groups: dict[tuple[str, ...], set[str]] = defaultdict(set)
    inst_eedi_groups: dict[tuple[tuple[str, ...], ...], set[str]] = defaultdict(set)
    inst_step_groups: dict[tuple[str, ...], set[str]] = defaultdict(set)
    ut_opt_groups: dict[tuple[str, ...], set[str]] = defaultdict(set)

    total_specs = 0
    for bf in bank_files:
        payload = json.loads(bf.read_text(encoding="utf-8"))
        for sp in payload.get("specs") or []:
            total_specs += 1
            kid = str(sp["sub_kc_id"])
            vp = sp.get("variant_pool")

            ec = sp.get("eedi_choices") or []
            raw_ec = tuple(
                sorted(
                    str(c.get("text_zh") or c.get("text") or "").strip()
                    for c in ec
                    if str(c.get("text_zh") or c.get("text") or "").strip()
                )
            )
            if raw_ec and not any("{" in c for c in raw_ec):
                raw_eedi_groups[raw_ec].add(kid)

            ut = sp.get("unseen_transfer")
            if isinstance(ut, dict) and isinstance(ut.get("final_options"), list):
                ut_set = tuple(
                    sorted(
                        str(o.get("text") or "").strip()
                        for o in ut["final_options"]
                        if str(o.get("text") or "").strip()
                    )
                )
                if ut_set:
                    ut_opt_groups[ut_set].add(kid)

            seed_ec_sig: list[tuple[str, ...]] = []
            for seed in (0, 1, 2):
                params, raw_env = ({}, {})
                if vp is not None:
                    params, raw_env = reg._instantiate_variant_pool(kid, vp, seed=seed)
                if ec:
                    formatted_ec = (
                        reg._format_bank_nested(ec, params, raw_env) if params else ec
                    )
                    ec_set = tuple(
                        sorted(
                            str(c.get("text_zh") or c.get("text") or "").strip()
                            for c in formatted_ec
                            if str(c.get("text_zh") or c.get("text") or "").strip()
                        )
                    )
                    if ec_set:
                        seed_ec_sig.append(ec_set)

                sp_inst = reg.get_sub_kc_bank_spec(kid, seed=seed)
                assert sp_inst is not None, f"Missing bank spec instantiation for {kid} seed={seed}"
                prep, _ = _prepare_problem_spec(sp_inst, seed=str(seed))
                for st in prep.steps:
                    sset = _normalize_opt_set(st.options)
                    if sset:
                        inst_step_groups[sset].add(kid)

            if seed_ec_sig:
                inst_eedi_groups[tuple(seed_ec_sig)].add(kid)

    assert total_specs == 3992

    dup_raw_eedi = {k: sorted(v) for k, v in raw_eedi_groups.items() if len(v) > 1}
    dup_inst_eedi = {k[0]: sorted(v) for k, v in inst_eedi_groups.items() if len(v) > 1}
    dup_inst_step = {k: sorted(v) for k, v in inst_step_groups.items() if len(v) > 1}
    dup_ut_opts = {k: sorted(v) for k, v in ut_opt_groups.items() if len(v) > 1}

    assert not dup_raw_eedi, f"Duplicate raw concrete eedi_choices: {list(dup_raw_eedi.items())[:5]}"
    assert not dup_inst_eedi, f"Duplicate instantiated eedi_choices: {list(dup_inst_eedi.items())[:5]}"
    assert not dup_inst_step, f"Duplicate instantiated step choices: {list(dup_inst_step.items())[:5]}"
    assert not dup_ut_opts, f"Duplicate unseen_transfer.final_options: {list(dup_ut_opts.items())[:5]}"


def test_scene_kc_binding_and_diagram_hygiene() -> None:
    """Assert 0 invalid/duplicate/mismatched bindings, empty shells, stitched minis, or internal IDs."""
    assert len(KIT_V2_TEMPLATE_IDS) == 106
    assert DECORATIVE_KEYS == {}

    bank_files = sorted(_BANKS_ROOT.rglob("u*.json"))
    unit_files = sorted(_SUBJECTS_ROOT.glob("*/units/*.json"))
    plan_files = sorted(_SUBJECTS_ROOT.glob("*/curriculum_plan.json"))
    assert len(bank_files) == 121
    from tests.learning.atlas_scope import check_kcs, check_units

    check_units(unit_files)
    assert {p.parent.name for p in plan_files} == {u.parent.parent.name for u in unit_files}

    param_boiler_hits: list[str] = []
    scenario_tag_hits: list[str] = []
    internal_id_hits: list[str] = []

    for bf in bank_files:
        payload = json.loads(bf.read_text(encoding="utf-8"))
        for sp in payload.get("specs") or []:
            kid = str(sp["sub_kc_id"])
            stem_tmpl = str(sp.get("stem_zh_template") or sp.get("stem_zh") or "")
            if _PARAM_BOILER_RE.search(stem_tmpl):
                param_boiler_hits.append(f"{kid}: {stem_tmpl[:60]}")
            if _SCENARIO_TAG_RE.search(stem_tmpl):
                scenario_tag_hits.append(f"{kid}: {stem_tmpl[:60]}")
            raw_json = json.dumps(sp, ensure_ascii=False)
            hits = _INTERNAL_ID_RE.findall(raw_json) + _INTERNAL_EXTRA_RE.findall(raw_json)
            if hits:
                internal_id_hits.append(f"{bf.name}:{kid}:{hits[:3]}")

    for pf in plan_files:
        txt = pf.read_text(encoding="utf-8")
        hits = _INTERNAL_ID_RE.findall(txt) + _INTERNAL_EXTRA_RE.findall(txt)
        if hits:
            internal_id_hits.append(f"{pf.parent.name}/curriculum_plan.json:{hits[:3]}")

    unknown_bindings: list[str] = []
    invalid_params: list[str] = []
    cross_scene_mismatches: list[str] = []
    crystal_cavalier_leaks: list[str] = []
    kit_binding_groups: dict[tuple[str, str], list[str]] = defaultdict(list)
    geom_binding_groups: dict[tuple[str, str], list[str]] = defaultdict(list)
    geom_scene_kcs: dict[str, list[str]] = defaultdict(list)
    all_ids: set[str] = set()

    for uf in unit_files:
        ud = json.loads(uf.read_text(encoding="utf-8"))
        for kc in ud.get("sub_kcs") or []:
            kid = str(kc["sub_kc_id"])
            assert kid not in all_ids
            all_ids.add(kid)
            name_zh = str(kc.get("name_zh") or "")
            raw_kc = json.dumps(kc, ensure_ascii=False)
            hits = _INTERNAL_ID_RE.findall(raw_kc) + _INTERNAL_EXTRA_RE.findall(raw_kc)
            if hits:
                internal_id_hits.append(f"{uf.parent.parent.name}/{uf.name}:{kid}:{hits[:3]}")

            vb = kc.get("visualizer_binding") or {}
            eng = str(vb.get("engine") or "").strip()
            opt_eng = str(vb.get("optional_upgrade_engine") or "").strip()
            tid = str(vb.get("template_id") or "").strip()
            sid = str(vb.get("scene_id") or "").strip()
            dp = vb.get("default_params")
            dp_dict = dp if isinstance(dp, dict) else {}
            canon_dp = json.dumps(dp_dict, sort_keys=True, ensure_ascii=False)

            if eng == "html_kit_v2":
                if tid not in KIT_V2_TEMPLATE_IDS:
                    unknown_bindings.append(f"{kid}: unknown template {tid!r}")
                else:
                    errs = validate_params_strict(tid, dp_dict)
                    if errs:
                        invalid_params.append(f"{kid} ({tid}): {errs}")
                kit_binding_groups[(tid, canon_dp)].append(kid)

            if eng == "lucern_geom_v1" or opt_eng == "lucern_geom_v1":
                if not sid or not has_geom_scene(sid):
                    unknown_bindings.append(f"{kid}: unknown scene {sid!r}")
                else:
                    geom_binding_groups[(sid, canon_dp)].append(kid)
                    geom_scene_kcs[sid].append(kid)
                    sc_obj = get_geom_scene(sid)
                    if (
                        isinstance(sc_obj, dict)
                        and sc_obj.get("engine") == "spatial3d"
                        and kc.get("subject_id") in ("h_chem", "j_chem")
                    ):
                        geom_html = render_geom_scene_html(sc_obj, overrides=dp_dict or None, kc_id=kid)
                        if 'data-view-presets="1"' in geom_html or "斜二测" in geom_html:
                            crystal_cavalier_leaks.append(f"{kid} ({sid})")

            for rule_name, name_pat, bad_target in _CROSS_SCENE_SPECS:
                if (tid == bad_target or sid == bad_target) and re.search(name_pat, name_zh):
                    if rule_name == "h_math_line_bound_to_conic" and not kid.startswith("h_math.u10"):
                        continue
                    if rule_name == "j_phys_melting_shows_4stroke":
                        rendered_kit = render_visualizer_template(tid, dp_dict)
                        if "stroke" not in dp_dict and "四冲程" not in rendered_kit:
                            continue
                    cross_scene_mismatches.append(f"{kid} ({rule_name}): {tid or sid}")

    check_kcs(all_ids)

    diagrams_v2_svg_hashes: dict[str, set[str]] = defaultdict(set)
    for gf in sorted((_PACKS_ROOT / "feynman").glob("*.jsonl.gz")):
        for row in _read_jsonl_gz(gf):
            txt = json.dumps(row, ensure_ascii=False)
            hits = _INTERNAL_ID_RE.findall(txt) + _INTERNAL_EXTRA_RE.findall(txt)
            if hits:
                internal_id_hits.append(f"feynman/{gf.name}:{hits[:3]}")

    for gf in sorted((_PACKS_ROOT / "diagrams_v2").glob("*.jsonl.gz")):
        for row in _read_jsonl_gz(gf):
            kid = str(row.get("sub_kc_id") or row.get("atlas_kc_id") or row.get("target_id") or "")
            txt = json.dumps(row, ensure_ascii=False)
            hits = _INTERNAL_ID_RE.findall(txt) + _INTERNAL_EXTRA_RE.findall(txt)
            if hits:
                internal_id_hits.append(f"diagrams_v2/{gf.name}:{kid}:{hits[:3]}")
            svg = str(row.get("diagram_svg") or row.get("svg") or "")
            if svg and kid:
                h = hashlib.sha256(svg.encode("utf-8")).hexdigest()[:16]
                diagrams_v2_svg_hashes[h].add(kid)

    # Use the rendered DOM, not a substring search of the first script.
    # Check every actual input (including anonymous segment buttons) and
    # require initially empty paths to acquire geometry during interaction.
    from tests.learning.test_v1_1_g1_kit_and_diagram_fixes import (
        _parse_html_for_node,
        _run_node_templates,
    )

    empty_shells: list[str] = []
    stitched_minis: list[str] = []
    cases = []
    paths_by_id: dict[str, list[str]] = {}
    for tid in KIT_V2_TEMPLATE_IDS:
        html = render_visualizer_template(tid, {})
        dom, scripts, _ = _parse_html_for_node(html)
        assert scripts, f"{tid}: missing script"
        cases.append({"id": tid, "dom": dom, "scripts": scripts, "exerciseAll": True})
        paths_by_id[tid] = re.findall(
            r'<path\b(?=[^>]*\bd="")[^>]*\bid="([^"]+)"', html.split("<script")[0]
        )

        if tid == "phys_measure_thermal_lab_v1":
            mode_spec = PARAM_SCHEMAS.get(tid, {}).get("mode")
            if (
                "stroke" in PARAM_SCHEMAS.get(tid, {})
                or "四冲程" in html
                or (mode_spec and "four_stroke" in getattr(mode_spec, "choices", ()))
            ):
                stitched_minis.append(tid)
        elif tid == "math_cong_transform_v1":
            mode_spec = PARAM_SCHEMAS.get(tid, {}).get("mode")
            if mode_spec and "solid_net_view" in getattr(mode_spec, "choices", ()):
                stitched_minis.append(tid)

    results = _run_node_templates(cases)
    assert {r["id"] for r in results} == set(KIT_V2_TEMPLATE_IDS)
    for run in results:
        tid = run["id"]
        assert run["ok"], (tid, run.get("error"))
        unwired = []
        for ctrl in run["controls"]:
            events = {"click"} if ctrl["tag"] == "button" else {"input", "change"}
            if not events.intersection(ctrl["handlers"]):
                unwired.append(ctrl["id"] or ctrl["tag"])
        unpainted = [
            pid
            for pid in paths_by_id[tid]
            if not any(
                state["elements"].get(pid, {}).get("attrs", {}).get("d", "").strip()
                for state in run["states"]
            )
        ]
        if unwired or unpainted:
            empty_shells.append(f"{tid}: unwired={unwired} paths={unpainted}")

    # Check analytic2d aspect ratio normalization on all scenes_v1
    unequal_analytic_scenes: list[str] = []
    for gf in sorted((_PACKS_ROOT / "scenes_v1").glob("*.jsonl.gz")):
        for sc in _read_jsonl_gz(gf):
            if sc.get("engine") == "analytic2d":
                norm_sc = normalize_analytic2d_scene_viewport(sc)
                vp = norm_sc.get("viewport") or {}
                w = float(vp.get("width", 640))
                h = float(vp.get("height", 400))
                pad = float(vp.get("padding_px", 28))
                b = vp.get("bounds") or [-6, 6, -4, 4]
                sx = (w - 2 * pad) / max(1e-9, float(b[1]) - float(b[0]))
                sy = (h - 2 * pad) / max(1e-9, float(b[3]) - float(b[2]))
                if abs(sx - sy) / max(sx, sy) > 0.01:
                    unequal_analytic_scenes.append(f"{sc.get('scene_id')}: sx={sx:.2f}, sy={sy:.2f}")

    # Verify whiteboard_compiler propagates default_params for lucern_geom_v1 KCs sharing a scene_id
    shared_scene_pair = next(
        (kcs for kcs in geom_scene_kcs.values() if len(kcs) >= 2),
        None,
    )
    assert shared_scene_pair is not None
    blk_a = _resolve_kit_lab_block(shared_scene_pair[0], "blk_a", "A")
    blk_b = _resolve_kit_lab_block(shared_scene_pair[1], "blk_b", "B")
    assert blk_a is not None and blk_b is not None
    assert blk_a.html != blk_b.html, (
        f"whiteboard_compiler failed to propagate distinct default_params for {shared_scene_pair[:2]}"
    )

    dup_kit = [f"{k[0]}:{k[1]}->{v}" for k, v in kit_binding_groups.items() if len(v) > 1]
    dup_geom = [f"{k[0]}:{k[1]}->{v}" for k, v in geom_binding_groups.items() if len(v) > 1]
    dup_diag = [f"{h}->{sorted(kcs)}" for h, kcs in diagrams_v2_svg_hashes.items() if len(kcs) > 1]

    assert not param_boiler_hits, f"Parameter boilerplate stems: {param_boiler_hits[:5]}"
    assert not scenario_tag_hits, f"Scenario-tag-only stems: {scenario_tag_hits[:5]}"
    assert not internal_id_hits, f"Internal ID leaks: {internal_id_hits[:10]}"
    assert not unknown_bindings, f"Unknown visualizer bindings: {unknown_bindings[:5]}"
    assert not invalid_params, f"Invalid default_params: {invalid_params[:5]}"
    assert not cross_scene_mismatches, f"Cross-scene semantic mismatches: {cross_scene_mismatches[:5]}"
    assert not crystal_cavalier_leaks, f"Chemistry spatial3d cavalier leaks: {crystal_cavalier_leaks[:5]}"
    assert not dup_kit, f"Duplicate (template_id, default_params) in html_kit_v2: {dup_kit[:5]}"
    assert not dup_geom, f"Duplicate (scene_id, default_params) in lucern_geom_v1: {dup_geom[:5]}"
    assert not dup_diag, f"Shared diagrams_v2 SVG hashes: {dup_diag[:5]}"
    assert not empty_shells, f"Empty-shell kit_v2 templates: {empty_shells}"
    assert not stitched_minis, f"Stitched mini-component kit_v2 templates: {stitched_minis}"
    assert not unequal_analytic_scenes, f"Unequal analytic2d aspect: {unequal_analytic_scenes[:5]}"
