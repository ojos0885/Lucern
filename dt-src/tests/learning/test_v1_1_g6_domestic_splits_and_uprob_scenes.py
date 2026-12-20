"""Wave 5 G6 tests: domestic template splits (<=45), 12 new T1 bindings, coverage closures,
S1 Frame-1 fix, and u_prob analytic2d offline scenes."""

from __future__ import annotations

import gzip
import json
from collections import Counter
from pathlib import Path
from typing import Any

from deeptutor.learning.atlas.html_templates import G6_12_TEMPLATE_IDS, KIT_V2_TEMPLATE_IDS
from deeptutor.learning.atlas.kit_v2.geom_html_host import render_geom_scene_html
from deeptutor.learning.atlas.kit_v2.geom_schema import validate_geom_scene
from deeptutor.learning.atlas.kit_v2.geom_solver import solve_scene, verify_scene_invariants
from deeptutor.learning.atlas.kit_v2.label_placer import LabelItem, place_labels
from deeptutor.learning.atlas.kit_v2.param_schemas import DECORATIVE_KEYS, validate_params_strict
from deeptutor.learning.atlas.kit_v2.svg_compiler import compile_scene_to_svg
from deeptutor.learning.atlas.validator import validate_v2_atlas

DT_SRC = Path(__file__).resolve().parents[2]
ATLAS_ROOT = DT_SRC / "deeptutor" / "learning" / "atlas"
SUBJECTS_DIR = ATLAS_ROOT / "subjects"
SCENES_V1_DIR = ATLAS_ROOT / "offline_packs" / "scenes_v1"

TARGET_SPLIT_TEMPLATES = (
    "chem_organic_func_isomer_v1",
    "phys_fbd_incline_v1",
    "chem_redox_stepper_v1",
    "phys_wave_optics_shift_v1",
    "phys_measure_thermal_lab_v1",
    "phys_optics_wave_bench_v1",
    "phys_circuit_ohm_v1",
    "jchem_separation_inference_flow_v1",
    "jchem_combustion_carbon_cycle_v1",
    "prob_dist_family_explorer_v1",
    "prob_ci_ht_duality_power_v1",
    "jchem_atom_ion_valence_v1",
)

SIBLING_PAIR_KCS = (
    ("j_math.u04.t06.s1", "j_math.u04.t06.s2"),
    ("u_linalg.u06.t01.s2", "u_linalg.u06.t01.s3"),
    ("h_chem.u05.t02.s1", "h_chem.u05.t02.s2"),
    ("u_calc.u02.t01.s2", "u_calc.u02.t01.s3"),
    ("u_prob.u02.t05.s1", "u_prob.u02.t05.s2"),
    ("h_math.u13.t04.s2", "h_math.u13.t04.s3"),
    ("h_phys.u01.t04.s1", "h_phys.u01.t04.s2"),
    ("h_bio.u06.t01.s2", "h_bio.u06.t01.s3"),
    ("h_phys.u06.t07.s1", "h_phys.u06.t07.s2"),
    ("j_phys.u01.t01.s3", "j_phys.u01.t01.s4"),
    ("u_calc.u12.t08.s1", "u_calc.u12.t08.s2"),
)


def _iter_all_units() -> list[tuple[str, Path, dict[str, Any]]]:
    rows: list[tuple[str, Path, dict[str, Any]]] = []
    for subj_dir in sorted(SUBJECTS_DIR.iterdir()):
        units_dir = subj_dir / "units"
        if not units_dir.is_dir():
            continue
        for upath in sorted(units_dir.glob("u*.json")):
            data = json.loads(upath.read_text(encoding="utf-8"))
            rows.append((subj_dir.name, upath, data))
    return rows


def _load_scenes_gz(path: Path) -> list[dict[str, Any]]:
    raw = gzip.decompress(path.read_bytes()).decode("utf-8")
    return [json.loads(line) for line in raw.splitlines() if line.strip()]


def _collect_bound_kcs(units: list[tuple[str, Path, dict[str, Any]]]) -> list[tuple[str, str, str, dict[str, Any], dict[str, Any]]]:
    kcs: list[tuple[str, str, str, dict[str, Any], dict[str, Any]]] = []
    for subj, _upath, data in units:
        unit_id = str(data.get("unit_id") or "")
        for kc in data.get("sub_kcs") or []:
            topic_id = str(kc.get("topic_id") or "")
            kcs.append((subj, unit_id, topic_id, kc, kc.get("visualizer_binding") or {}))
    return kcs


def test_g6_u_prob_scenes_valid_invariants_svg_and_html_budget() -> None:
    u_prob_gz = SCENES_V1_DIR / "u_prob.jsonl.gz"
    assert u_prob_gz.is_file(), "Missing scenes_v1/u_prob.jsonl.gz"
    scenes = _load_scenes_gz(u_prob_gz)
    assert 24 <= len(scenes) <= 32, f"Expected 24..32 u_prob scenes, got {len(scenes)}"

    units_covered = set()
    scene_ids = set()
    for sc in scenes:
        sid = str(sc.get("scene_id") or "")
        assert sid and sid not in scene_ids, f"Duplicate or empty scene_id: {sid!r}"
        scene_ids.add(sid)
        assert sc.get("engine") == "analytic2d", f"{sid}: engine must be analytic2d"
        uid = ".".join(sid.split(".")[:2])
        assert uid in {"u_prob.u01", "u_prob.u02", "u_prob.u03", "u_prob.u04"}, f"{sid}: unexpected unit prefix {uid!r}"
        units_covered.add(uid)

        errs = validate_geom_scene(sc)
        assert errs == [], f"{sid}: validate_geom_scene errors: {errs}"

        rep = verify_scene_invariants(sc)
        assert rep.ok, f"{sid}: verify_scene_invariants failed: {rep}"
        assert rep.max_residual < 1e-9, f"{sid}: max_residual {rep.max_residual} >= 1e-9"
        assert rep.out_of_bounds == 0, f"{sid}: out_of_bounds={rep.out_of_bounds}"
        assert rep.nan_count == 0, f"{sid}: nan_count={rep.nan_count}"

        raw_json = json.dumps(sc, ensure_ascii=False)
        assert "$" not in raw_json, f"{sid}: forbidden '$' in scene JSON"
        assert "^" not in raw_json, f"{sid}: forbidden '^' in scene JSON"

        for theme in ("light", "dark"):
            svg = compile_scene_to_svg(sc, theme=theme)
            assert "$" not in svg, f"{sid} ({theme}): '$' in SVG"
            assert "^" not in svg, f"{sid} ({theme}): '^' in SVG"
            assert "var(--" not in svg, f"{sid} ({theme}): 'var(--' in SVG"
            assert "feTurbulence" not in svg, f"{sid} ({theme}): 'feTurbulence' in SVG"

        solved = solve_scene(sc)
        vp = sc["viewport"]
        vw = float(vp["width"])
        vh = float(vp["height"])
        items = []
        for n in sc.get("nodes", []):
            if n.get("label") and not n.get("hidden"):
                sn = solved.nodes.get(str(n["id"]))
                if sn is not None and sn.state == "ok" and sn.kind == "point":
                    px, py = solved.transform.to_pixel(sn.x, sn.y)
                    items.append(
                        LabelItem(
                            id=str(n["id"]),
                            text=str(n["label"]),
                            anchor_x=float(px),
                            anchor_y=float(py),
                        )
                    )
        if items:
            placement = place_labels(items, view_width=vw, view_height=vh)
            assert placement.residual_collisions == 0, (
                f"{sid}: label residual_collisions={placement.residual_collisions}"
            )

        html_doc = render_geom_scene_html(sc, kc_id=sid, lang="zh")
        assert len(html_doc.encode("utf-8")) < 65536, f"{sid}: HTML size >= 65536 B"
        assert "$" not in html_doc, f"{sid}: '$' in rendered HTML"

    assert units_covered == {"u_prob.u01", "u_prob.u02", "u_prob.u03", "u_prob.u04"}


def test_g6_oversized_splits_zero_orphans_and_valid_default_params() -> None:
    units = _iter_all_units()
    core = json.loads((SUBJECTS_DIR.parent / "stem_atlas_index.json").read_text(encoding="utf-8"))[
        "subjects"
    ]
    assert len(core) == 10
    assert sum(s in core for s, _, _ in units) == 121
    assert Counter(s for s, _, _ in units if s not in core) == {"j_bio": 4, "u_discrete": 4}
    for subj, upath, _data in units:
        size = upath.stat().st_size
        assert size < 61440, f"{subj}/{upath.name} exceeds 61,440 B: {size}"

    kcs = _collect_bound_kcs(units)
    assert sum(row[0] in core for row in kcs) == 3992
    assert len(kcs) == 4064

    tpl_counts: Counter[str] = Counter()
    kit_v2_total = 0
    geom_total = 0
    last_non_deco: dict[tuple[str, str, str], dict[str, Any]] = {}

    for subj, unit_id, topic_id, kc, vb in kcs:
        kind = vb.get("engine")
        if kind == "html_kit_v2":
            kit_v2_total += 1
            tid = str(vb.get("template_id") or "")
            assert tid in KIT_V2_TEMPLATE_IDS, f"{kc.get('sub_kc_id')}: unknown template_id {tid!r}"
            tpl_counts[tid] += 1
            dp = vb.get("default_params")
            assert isinstance(dp, dict) and dp, f"{kc.get('sub_kc_id')}: empty default_params"
            errs = validate_params_strict(tid, dp)
            assert errs == [], f"{kc.get('sub_kc_id')} ({tid}): validate_params_strict errors: {errs}"

            deco = DECORATIVE_KEYS.get(tid, set())
            non_deco = {k: v for k, v in dp.items() if k not in deco}
            assert non_deco, f"{kc.get('sub_kc_id')} ({tid}): decorative-only default_params"
            key = (unit_id, topic_id, tid)
            if key in last_non_deco:
                assert last_non_deco[key] != non_deco, (
                    f"{kc.get('sub_kc_id')} ({tid}): adjacent duplicate non-decorative params in {unit_id}.{topic_id}"
                )
            last_non_deco[key] = non_deco
        elif kind == "lucern_geom_v1":
            geom_total += 1

    assert kit_v2_total >= 3519 + 72, f"Expected html_kit_v2 >= 3519, got {kit_v2_total}"
    assert kit_v2_total + geom_total >= 3859 + 72, (
        f"Expected total interactive >= 3859, got {kit_v2_total + geom_total}"
    )

    for tid in TARGET_SPLIT_TEMPLATES:
        assert tpl_counts[tid] <= 45, f"Template {tid} still oversized: {tpl_counts[tid]} > 45"
    for tid in G6_12_TEMPLATE_IDS:
        assert 1 <= tpl_counts[tid] <= 45, f"G6 template {tid} count out of [1,45]: {tpl_counts[tid]}"

    orphans = [tid for tid in KIT_V2_TEMPLATE_IDS if tpl_counts[tid] == 0]
    assert orphans == [], f"Orphan html_kit_v2 templates found: {orphans}"


def test_g6_coverage_closures_and_u_prob_sibling_pairs_preserved() -> None:
    units = _iter_all_units()
    kcs = _collect_bound_kcs(units)

    by_id: dict[str, dict[str, Any]] = {}
    by_subj_unit: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for subj, unit_id, _topic_id, kc, vb in kcs:
        by_id[str(kc.get("sub_kc_id") or "")] = vb
        by_subj_unit.setdefault((subj, unit_id), []).append(vb)

    def _count_interactive(subj_filter: str, unit_filter: str | None = None) -> tuple[int, int, int]:
        total = 0
        interactive = 0
        kit_v2 = 0
        for (subj, uid), vbs in by_subj_unit.items():
            if subj != subj_filter:
                continue
            if unit_filter is not None and uid != unit_filter:
                continue
            for vb in vbs:
                total += 1
                if vb.get("engine") in {"html_kit_v2", "lucern_geom_v1"}:
                    interactive += 1
                if vb.get("engine") == "html_kit_v2":
                    kit_v2 += 1
        return interactive, total, kit_v2

    h_bio_inter, h_bio_total, _ = _count_interactive("h_bio")
    assert h_bio_total == 379
    assert h_bio_inter >= 325, f"h_bio interactive={h_bio_inter}/379 < 325"
    assert _count_interactive("h_bio", "h_bio.u02")[:2] == (32, 32)
    assert _count_interactive("h_bio", "h_bio.u10")[:2] == (37, 37)

    j_chem_inter, j_chem_total, _ = _count_interactive("j_chem")
    assert j_chem_total == 272
    assert j_chem_inter == 272, f"j_chem interactive={j_chem_inter}/272"

    u_prob_inter, u_prob_total, u_prob_kit = _count_interactive("u_prob")
    assert u_prob_total == 375
    assert u_prob_inter == 375, f"u_prob interactive={u_prob_inter}/375"
    assert u_prob_kit >= 289, f"u_prob html_kit_v2 dropped below 289: {u_prob_kit}"

    for k1, k2 in SIBLING_PAIR_KCS:
        assert by_id[k1].get("engine") == "html_kit_v2", f"{k1} must stay html_kit_v2"
        assert by_id[k2].get("engine") == "html_kit_v2", f"{k2} must stay html_kit_v2"


def test_g6_s1_frame1_fix_and_generator_verify_all() -> None:
    j_math_gz = SCENES_V1_DIR / "j_math.jsonl.gz"
    scenes = {sc["scene_id"]: sc for sc in _load_scenes_gz(j_math_gz)}
    s1 = scenes["j_math.u08.t09.s1.zhaoshuang"]
    aux0 = s1["auxiliary_steps"][0]
    assert aux0["node_ids"] == ["P1", "P2", "P3", "T1", "T2", "T3"]

    # Every u_prob lucern_geom_v1 binding in u_prob.u01..u04 must reference an existing u_prob scene
    u_prob_scenes = {sc["scene_id"] for sc in _load_scenes_gz(SCENES_V1_DIR / "u_prob.jsonl.gz")}
    units = _iter_all_units()
    for subj, _uid, _tid, kc, vb in _collect_bound_kcs(units):
        if subj == "u_prob" and vb.get("engine") == "lucern_geom_v1":
            sid = str(vb.get("scene_id") or "")
            assert sid in u_prob_scenes, f"{kc.get('sub_kc_id')}: missing scene_id {sid!r}"

    atlas_report = validate_v2_atlas()
    assert atlas_report["kcs"] == 3992
    assert atlas_report["subjects"] == 10
    assert atlas_report["modules"] == 121
    assert not atlas_report.get("errors"), f"validate_v2_atlas errors: {atlas_report.get('errors')}"

    from scripts.generate_g6_domestic_rebind_and_uprob_scenes import verify_all

    assert verify_all() == 0
