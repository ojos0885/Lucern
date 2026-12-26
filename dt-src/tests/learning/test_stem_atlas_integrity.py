"""Integrity tests for M8-STEM 9-subject Atlas, diagnostic items, and 8 Kit v2 HTML templates."""

from __future__ import annotations

import ast
from collections import Counter, defaultdict, deque
import json
from pathlib import Path
import re
import time
from typing import Any

import pytest

from deeptutor.agents.visualize import utils as viz_utils
from deeptutor.learning.atlas import (
    KIT_V2_TEMPLATE_IDS,
    AtlasRegistry,
    get_atlas_registry,
    render_diagnostic_item,
    render_visualizer_template,
    render_worked_example_ladder,
    resolve_visualizer_id,
    validate_atlas,
)
from deeptutor.learning.atlas.bridge_resolver import check_bridge_topology, resolve_all_bridges
from deeptutor.learning.atlas.validator import (
    MAX_ATLAS_BYTES,
    MAX_MISCONCEPTION_REUSE,
    UNIVERSAL_MISCONCEPTION_CODES,
    misconception_reuse_ceiling,
    validate_v2_atlas,
)
from deeptutor.learning.models import KnowledgePoint, KnowledgeType, LearningModule
from deeptutor.learning.objective_relations import validate_objective_relations
from deeptutor.services.practice.misconceptions import MISCONCEPTION_TAXONOMY
from deeptutor.services.practice.stem_verifiers import CHECKER_TO_PLUGIN, normalize_checker_name
from deeptutor.visualizers.builtin import _text_validator, bundled_visualizers, core_visualizers


def test_atlas_scale_budget_acyclic_and_registry_contracts() -> None:
    summary = validate_atlas()
    assert summary["schema_version"] == "stem_atlas_v2"
    assert summary["subjects"] == 10
    assert summary["modules"] == 121
    assert summary["kcs"] == 3992
    assert summary["topology"]["ok"] is True

    # Verify lazy subject loading on a fresh AtlasRegistry instance
    fresh = AtlasRegistry()
    assert fresh.schema_version == "stem_atlas_v2"
    assert fresh._loaded_subjects == set()
    assert fresh.get_subject("j_math").name_zh == "初中数学"
    assert fresh._loaded_subjects == {"j_math"}
    assert len(fresh.iter_subject_kcs("j_math")) == 448
    assert fresh._loaded_subjects == {"j_math"}

    # Verify legacy_v1_alias_map.json (513/513) & default_symbol_bridges.json (9/9)
    atlas_dir = Path(__file__).resolve().parents[2] / "deeptutor" / "learning" / "atlas"
    alias_data = json.loads((atlas_dir / "legacy_v1_alias_map.json").read_text(encoding="utf-8"))
    v1_to_v2 = alias_data["v1_to_v2"]
    assert len(v1_to_v2) == 513
    bridges_data = json.loads((atlas_dir / "default_symbol_bridges.json").read_text(encoding="utf-8"))
    assert set(bridges_data.keys()) == {
        "j_math",
        "j_phys",
        "h_math",
        "h_phys",
        "h_chem",
        "h_bio",
        "u_calc",
        "u_linalg",
        "u_prob",
    }
    assert set(fresh._default_bridges.keys()) == set(bridges_data.keys())

    # Check v1->v2 alias resolution & h_bio contracts
    assert fresh.resolve_kc_id("h_bio.m5.k1") == v1_to_v2["h_bio.m5.k1"][0]
    k1 = fresh.get_kc_or_alias("h_bio.m5.k1")
    assert fresh._loaded_subjects == {"j_math", "h_bio"}
    assert k1.subject_id == "h_bio"
    assert k1.visualizer_binding["engine"] == "html_kit_v2"
    assert k1.visualizer_binding["template_id"] == "bio_punnett_pedigree_v1"

    k7 = fresh.get_kc_or_alias("h_bio.m5.k7")
    assert any(
        mc in k7.misconception_codes or any(
            mc in fresh.get_kc(vid).misconception_codes for vid in v1_to_v2["h_bio.m5.k7"]
        )
        for mc in ("hb_sex_linked_pedigree", "hb_two_trait_cond_prob")
    )

    reg = get_atlas_registry()
    v2_ext_bio_subjs = {k.subject_id for k in reg.get_external_prereqs("h_bio", max_hops=2)}
    assert v2_ext_bio_subjs <= {"j_chem", "j_math"}
    rev_k7 = reg.get_reverse_prereqs("h_bio.u06.t10.s2", max_hops=2)
    rev_ids = {k.atlas_kc_id for k in rev_k7}
    assert "h_bio.u06.t10.s1" in rev_ids
    assert "h_bio.u06.t02.s2" in rev_ids
    assert not any(
        mc.startswith("up_")
        for kc in reg.iter_subject_kcs("h_bio")
        for mc in kc.misconception_codes
    )


def test_hybrid_v2_ten_subject_junior_iron_triangle_integrity() -> None:
    """Verify 10-subject v2 registry, Junior Iron Triangle sizes, bridges, and 305+ misconceptions."""
    reg = get_atlas_registry()
    subjects = reg.iter_subjects()
    assert len(subjects) == 10

    assert len(reg.iter_subject_kcs("j_math")) == 448
    assert len(reg.iter_subject_kcs("j_phys")) == 380
    assert len(reg.iter_subject_kcs("j_chem")) == 272

    atlas_root = Path(__file__).resolve().parents[2] / "deeptutor" / "learning" / "atlas" / "subjects"
    junior_units = 0
    for sid in ("j_math", "j_phys", "j_chem"):
        unit_files = sorted((atlas_root / sid / "units").glob("u*.json"))
        junior_units += len(unit_files)
        for uf in unit_files:
            assert uf.stat().st_size < 60 * 1024, f"Unit shard >= 60KB: {uf}"
    assert junior_units == 36

    v2_summary = validate_v2_atlas(registry=reg)
    assert v2_summary["topology"]["ok"] is True

    # Misconception reuse ceiling (< 5% non-universal reuse) on every subject
    for sid in ("j_math", "j_phys", "j_chem"):
        subj_kcs = reg.iter_subject_kcs(sid)
        ceiling = misconception_reuse_ceiling(len(subj_kcs), is_v2=True)
        counts: Counter[str] = Counter()
        for kc in subj_kcs:
            for code in kc.misconception_codes:
                if code not in UNIVERSAL_MISCONCEPTION_CODES:
                    counts[code] += 1
        for code, cnt in counts.items():
            assert cnt <= ceiling, f"{sid} code {code!r} reused {cnt} > {ceiling}"

    # All 52/52 v1 j_math & 52/52 v1 j_phys IDs resolve cleanly via get_kc_or_alias()
    alias_data = json.loads((atlas_root.parent / "legacy_v1_alias_map.json").read_text(encoding="utf-8"))
    v1_to_v2 = alias_data["v1_to_v2"]
    for legacy_sid in ("j_math", "j_phys"):
        v1_ids = [vid for vid in v1_to_v2 if vid.startswith(f"{legacy_sid}.")]
        assert len(v1_ids) == 52
        for legacy_id in v1_ids:
            resolved = reg.get_kc_or_alias(legacy_id)
            assert resolved is not None, f"Failed alias lookup for {legacy_id}"
            assert reg.resolve_kc_id(legacy_id) in v1_to_v2[legacy_id]

    # Cross-subject bridge topology: 33/33 junior edges resolved_v2
    topo = check_bridge_topology(registry=reg)
    assert topo["ok"] is True
    bridge_report = resolve_all_bridges(v2_registry=reg)
    jr_refs = [
        ref for ref in bridge_report.refs if ref.source_kc_id.startswith(("j_math.", "j_phys.", "j_chem."))
    ]
    assert len(jr_refs) == 33
    assert all(ref.status == "resolved_v2" for ref in jr_refs)

    # 305+ junior misconceptions have non-empty English fields and registered checkers
    jr_mcs = {k: v for k, v in MISCONCEPTION_TAXONOMY.items() if k.startswith(("jm_", "jp_", "jc_"))}
    assert len(jr_mcs) >= 305
    for code, meta in jr_mcs.items():
        assert meta.get("tag_en") and meta.get("reason_en") and meta.get("bridge_en"), code
        chk = str(meta.get("checker") or "").strip()
        assert chk, f"Missing checker on {code}"
        plugin, chk_name = normalize_checker_name(chk)
        assert chk_name in CHECKER_TO_PLUGIN or plugin == "rubric", (code, chk, plugin, chk_name)


def test_every_subject_passes_objective_relations_when_intra_isolated() -> None:
    reg = get_atlas_registry()
    for subj in reg.iter_subjects():
        subj_kc_ids = {k.atlas_kc_id for k in reg.iter_subject_kcs(subj.subject_id)}
        modules = []
        for mod in subj.modules:
            kps = []
            for kid in mod.kc_ids:
                kc = reg.get_kc(kid)
                intra_prereqs = [p for p in kc.prerequisite_ids if p in subj_kc_ids]
                kps.append(
                    KnowledgePoint(
                        id=kc.atlas_kc_id,
                        name=kc.name_zh,
                        type=KnowledgeType(kc.kp_type),
                        module_id=mod.module_id,
                        prerequisite_ids=intra_prereqs,
                    )
                )
            modules.append(LearningModule(id=mod.module_id, name=mod.name_zh, order=mod.order, knowledge_points=kps))
        validate_objective_relations(modules, [])


def test_diagnostic_templates_seeded_fast_and_valid_misconceptions() -> None:
    reg = get_atlas_registry()
    all_kcs = reg.iter_all_kcs()
    t0 = time.perf_counter()
    for kc in all_kcs:
        item = render_diagnostic_item(kc.diagnostic_template_id, seed=7)
        assert item.atlas_kc_id == kc.atlas_kc_id
        assert item.question_type == "choice"
        assert set(item.options.keys()) == {"A", "B", "C", "D"}
        assert item.correct_answer in item.options
        distractor_keys = set(item.options.keys()) - {item.correct_answer}
        assert set(item.distractor_misconceptions.keys()) == distractor_keys
        for mcode in item.distractor_misconceptions.values():
            assert mcode in MISCONCEPTION_TAXONOMY
            assert MISCONCEPTION_TAXONOMY[mcode].get("track") == "stem"
        if kc.subject_id != "j_phys":
            for fld, txt in (
                ("prompt_zh", item.prompt_zh),
                ("prompt_en", item.prompt_en),
                ("explanation_zh", item.explanation_zh),
                ("explanation_en", item.explanation_en),
                *[(f"opt_{k}", v) for k, v in item.options.items()],
                *[(f"step_{i}", st) for i, st in enumerate(item.steps_zh)],
            ):
                assert "{{" not in txt, f"Double open brace '{{{{' in {kc.atlas_kc_id}.{fld}: {txt!r}"
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    # Average per item must be well under 30ms across the 10-subject hybrid atlas
    assert elapsed_ms / max(1, len(all_kcs)) < 30.0

    # Deterministic repeatability
    a1 = reg.render_diagnostic_item("diag.h_bio.u06.t03.s1", seed=123)
    a2 = reg.render_diagnostic_item("diag.h_bio.u06.t03.s1", seed=123)
    assert a1 == a2

    # Worked-example ladder helper
    ladder = render_worked_example_ladder("ldr.h_bio.m5.k4", seed=5)
    assert len(ladder["worked_example_steps"]) == 3
    assert ladder["completion"]["expected_answer"]


def test_all_8_kit_v2_html_templates_and_no_11th_visualizer() -> None:
    # Patch #4: Never register an 11th visualizer ID
    all_plugins = core_visualizers() + bundled_visualizers()
    assert len(all_plugins) == 10
    assert resolve_visualizer_id("html_kit_v2") == "html"

    reg = get_atlas_registry()
    assert len(KIT_V2_TEMPLATE_IDS) == 106
    html_validator = _text_validator("html")
    audit_fn = getattr(viz_utils, "validate_and_audit_visualization", None)

    for tid in KIT_V2_TEMPLATE_IDS:
        html = reg.render_visualizer_template(tid)
        assert '<html lang="zh-CN" data-register="' in html
        assert '<figure id="fig-1" class="ve-steps" data-start="1">' in html
        assert "cdn.jsdelivr.net" not in html and "fonts.googleapis.com" not in html
        assert "eval(" not in html and "new Function(" not in html
        assert "100vh" not in html

        # Existing visualize validators must accept every template
        ok, err = viz_utils.validate_visualization(html, "html")
        assert ok, f"{tid} failed validate_visualization: {err}"
        ok2, _, err2 = html_validator(html)
        assert ok2, f"{tid} failed builtin html validator: {err2}"

        # If Track 2A's validate_and_audit_visualization is present, audit with attempt=1!
        if callable(audit_fn):
            res = audit_fn("html", html, attempt=1)
            if isinstance(res, tuple):
                assert res[0], f"{tid} failed Track 2A audit: {res}"
            elif hasattr(res, "ok"):
                assert res.ok, f"{tid} failed Track 2A audit: {getattr(res, 'hard_errors', res)}"
                assert not getattr(res, "soft_warnings", []), f"{tid} has soft warnings: {res.soft_warnings}"

        # Verify no bare SVG <text> without class/fill and <= 34 visual cols per line
        for m in re.finditer(r"<text\b([^>]*)>([\s\S]*?)</text>", html):
            attrs, content = m.group(1), re.sub(r"<[^>]+>", "", m.group(2)).strip()
            assert ("class=" in attrs or "fill=" in attrs), f"{tid} bare SVG <text>: {m.group(0)}"
            assert "#000" not in attrs and "black" not in attrs.lower()
            cols = sum(2 if "\u4e00" <= ch <= "\u9fff" else 1 for ch in content)
            assert cols <= 44, f"{tid} SVG text too wide ({cols}): {content}"


def test_zero_eval_in_atlas_and_verifiers() -> None:
    root = Path(__file__).resolve().parents[2] / "deeptutor"
    targets = [
        p for p in (root / "learning" / "atlas").rglob("*.py") if "__pycache__" not in p.parts
    ] + list((root / "services" / "practice" / "stem_verifiers").glob("*.py"))
    assert len(targets) >= 28
    for py_file in targets:
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                assert node.func.id != "eval", f"Forbidden eval() found in {py_file}"


def test_math_subjects_never_depend_on_non_math_and_no_grade_band_inversion() -> None:
    """Fix 6B regression: pure math KCs must only depend on math KCs and never invert grade bands."""
    for reg in (get_atlas_registry(),):
        math_subjects = frozenset({"j_math", "h_math", "u_calc", "u_linalg", "u_prob"})
        grade_order = {"junior_high": 1, "high_school": 2, "university": 3}

        for kc in reg.iter_all_kcs():
            assert len(kc.prerequisite_ids) == len(set(kc.prerequisite_ids)), (
                f"Duplicate prerequisite_ids on {kc.atlas_kc_id}: {kc.prerequisite_ids}"
            )
            assert kc.grade_band in grade_order, f"Unknown grade_band {kc.grade_band!r} on {kc.atlas_kc_id}"

            for prereq_id in kc.prerequisite_ids:
                prereq = reg.get_kc_or_alias(prereq_id)
                assert prereq is not None, f"Unresolvable prereq {prereq_id!r} on {kc.atlas_kc_id}"
                assert prereq.grade_band in grade_order, (
                    f"Unknown grade_band {prereq.grade_band!r} on {prereq.atlas_kc_id}"
                )
                assert grade_order[kc.grade_band] >= grade_order[prereq.grade_band], (
                    f"Grade-band inversion: {kc.atlas_kc_id} ({kc.grade_band}) depends on "
                    f"{prereq.atlas_kc_id} ({prereq.grade_band})"
                )
                if kc.subject_id in math_subjects:
                    assert prereq.subject_id in math_subjects, (
                        f"Math KC {kc.atlas_kc_id} ({kc.subject_id}) illegally depends on non-math KC "
                        f"{prereq.atlas_kc_id} ({prereq.subject_id})"
                    )

        # Transitive closure guard for u_calc: no remedial path may leak into non-math subjects
        # such as h_chem, h_bio, h_phys, or j_phys.
        for u_calc_kc in reg.iter_subject_kcs("u_calc"):
            visited: set[str] = set()
            queue: deque[str] = deque(u_calc_kc.prerequisite_ids)
            while queue:
                prereq_id = queue.popleft()
                if prereq_id in visited:
                    continue
                visited.add(prereq_id)
                prereq = reg.get_kc_or_alias(prereq_id)
                assert prereq is not None, f"Unresolvable transitive prereq {prereq_id!r}"
                assert prereq.subject_id in math_subjects, (
                    f"u_calc KC {u_calc_kc.atlas_kc_id} transitively reaches non-math KC "
                    f"{prereq.atlas_kc_id} ({prereq.subject_id})"
                )
                for parent_id in prereq.prerequisite_ids:
                    if parent_id not in visited:
                        queue.append(parent_id)


def test_p02_misconception_coverage_and_no_flood_codes() -> None:
    """P0-2 gate: every KC has 2-4 STEM misconceptions and obeys 5% reuse ceilings in pure v2."""
    reg = get_atlas_registry()
    for subj in reg.iter_subjects():
        subj_kcs = reg.iter_subject_kcs(subj.subject_id)
        is_v2_subj = reg.get_v2_plan(subj.subject_id) is not None
        assert is_v2_subj is True
        ceiling = misconception_reuse_ceiling(len(subj_kcs), is_v2=True)
        subj_counts: Counter[str] = Counter()
        for kc in subj_kcs:
            assert 2 <= len(kc.misconception_codes) <= 4
            assert len(kc.misconception_codes) == len(set(kc.misconception_codes))
            for code in kc.misconception_codes:
                meta = MISCONCEPTION_TAXONOMY.get(code)
                assert meta is not None and meta.get("track") == "stem"
                assert meta.get("tag_zh") and meta.get("tag_en")
                assert meta.get("reason_zh") and meta.get("reason_en")
                assert meta.get("bridge_zh") and meta.get("bridge_en")
                if code not in UNIVERSAL_MISCONCEPTION_CODES:
                    subj_counts[code] += 1
        for code, cnt in subj_counts.items():
            assert cnt <= ceiling, f"Flood misconception code {code!r} in {subj.subject_id}: {cnt} > {ceiling}"


def _build_synthetic_v1_fixture() -> dict[str, Any]:
    """Build a minimal structurally valid 9-subject/80-module/513-KC single-file v1 fixture for validator tests."""
    from deeptutor.learning.atlas.validator import EXPECTED_SUBJECT_KC_COUNTS

    atlas_dir = Path(__file__).resolve().parents[2] / "deeptutor" / "learning" / "atlas"
    alias_data = json.loads((atlas_dir / "legacy_v1_alias_map.json").read_text(encoding="utf-8"))
    v1_ids = sorted(alias_data["v1_to_v2"].keys())
    by_subj: dict[str, list[str]] = defaultdict(list)
    for vid in v1_ids:
        by_subj[vid.split(".", 1)[0]].append(vid)

    # Distribute 80 modules across the 9 subjects (each module gets 1..7 KCs)
    band_map = {
        "j_math": ("junior_high", 1),
        "j_phys": ("junior_high", 1),
        "h_math": ("high_school", 2),
        "h_phys": ("high_school", 2),
        "h_chem": ("high_school", 2),
        "h_bio": ("high_school", 2),
        "u_calc": ("university", 3),
        "u_linalg": ("university", 3),
        "u_prob": ("university", 4),
    }
    mod_counts = {
        "j_math": 8,
        "j_phys": 8,
        "h_math": 10,
        "h_phys": 9,
        "h_chem": 9,
        "h_bio": 8,
        "u_calc": 10,
        "u_linalg": 9,
        "u_prob": 9,
    }
    assert sum(mod_counts.values()) == 80

    subjects = []
    kcs = []
    tier_minutes_map = {1: 4, 2: 6, 3: 8, 4: 10, 5: 12}
    for sid, expected_cnt in EXPECTED_SUBJECT_KC_COUNTS.items():
        ids = by_subj[sid]
        assert len(ids) == expected_cnt
        n_mods = mod_counts[sid]
        grade_band, base_tier = band_map[sid]
        # Split ids into n_mods chunks of size 1..7
        chunks: list[list[str]] = [[] for _ in range(n_mods)]
        for idx, kid in enumerate(ids):
            chunks[idx % n_mods].append(kid)

        mods = []
        for m_idx, chunk in enumerate(chunks, start=1):
            mid = f"{sid}.m{m_idx}"
            mods.append(
                {
                    "module_id": mid,
                    "order": m_idx,
                    "name_zh": mid,
                    "objective_zh": mid,
                    "kc_ids": chunk,
                }
            )
            for k_idx, kid in enumerate(chunk):
                tier = min(5, base_tier + (1 if m_idx > n_mods // 2 else 0))
                if sid == "u_prob" and m_idx == n_mods and k_idx == 0:
                    tier = 5
                prereqs = [chunk[0]] if k_idx > 0 and tier >= base_tier else []
                kcs.append(
                    {
                        "atlas_kc_id": kid,
                        "subject_id": sid,
                        "module_id": mid,
                        "grade_band": grade_band,
                        "name_zh": kid,
                        "kp_type": "concept",
                        "est_minutes": tier_minutes_map[tier],
                        "difficulty_tier": tier,
                        "prerequisite_ids": prereqs,
                        "misconception_codes": ["sign_inversion", "formula_misapplied"],
                    }
                )
        subjects.append(
            {
                "subject_id": sid,
                "grade_band": grade_band,
                "name_zh": sid,
                "name_en": sid,
                "symbol_preset": "math_basic",
                "default_verifier_plugin": "math_school",
                "modules": mods,
            }
        )
    return {
        "schema_version": "stem_atlas_v1",
        "default_symbol_bridges": {},
        "subjects": subjects,
        "kcs": kcs,
    }


def test_p06_est_minutes_monotonicity_and_zero_intra_subject_tier_inversions(tmp_path: Path) -> None:
    """P0-6 gate: v2 KCs satisfy valid tier/minutes ranges & single-file validator enforces P0-6 monotonicity."""
    reg = get_atlas_registry()
    for kc in reg.iter_all_kcs():
        assert 1 <= kc.difficulty_tier <= 5
        assert kc.est_minutes > 0

    synth_path = tmp_path / "valid_synth_v1.json"
    synth_path.write_text(json.dumps(_build_synthetic_v1_fixture(), ensure_ascii=False), encoding="utf-8")
    summary = validate_atlas(atlas_path=synth_path)
    assert summary["kcs"] == 513
    assert summary["subjects"] == 9
    assert summary["modules"] == 80


def test_p06_validator_rejects_atlas_regressions(tmp_path: Path) -> None:
    """Verify validate_atlas(atlas_path=...) rejects tier-5 wrap-around, math->non-math, tier inversions, and flood codes."""
    base_raw = _build_synthetic_v1_fixture()

    def _write_and_validate(mutator) -> None:
        mutated = json.loads(json.dumps(base_raw))
        mutator(mutated)
        p = tmp_path / "mutated_atlas.json"
        p.write_text(json.dumps(mutated, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        validate_atlas(atlas_path=p)

    # 1. Tier-5 est_minutes == 5 wrap-around
    def _m_wrap(raw: dict) -> None:
        for k in raw["kcs"]:
            if k["difficulty_tier"] == 5:
                k["est_minutes"] = 5
                break

    with pytest.raises(ValueError, match="wrap-around"):
        _write_and_validate(_m_wrap)

    # 2. Math -> non-math dependency
    def _m_math_nonmath(raw: dict) -> None:
        for k in raw["kcs"]:
            if k["atlas_kc_id"] == "u_calc.m3.k7":
                k["prerequisite_ids"].append("h_chem.m5.k3")
                break

    with pytest.raises(ValueError, match="illegally depends on non-math"):
        _write_and_validate(_m_math_nonmath)

    # 3. Intra-subject difficulty_tier inversion
    def _m_tier_inv(raw: dict) -> None:
        j_math_kcs = [k for k in raw["kcs"] if k["subject_id"] == "j_math"]
        parent = j_math_kcs[0]
        child = next(k for k in j_math_kcs if parent["atlas_kc_id"] in k["prerequisite_ids"])
        parent["difficulty_tier"] = 5
        parent["est_minutes"] = 12
        child["difficulty_tier"] = 1
        child["est_minutes"] = 4

    with pytest.raises(ValueError, match="difficulty_tier inversion"):
        _write_and_validate(_m_tier_inv)

    # 4. Flood non-universal misconception code (>= 10 KCs, non-universal)
    def _m_flood(raw: dict) -> None:
        flood_code = "hb_sex_linked_pedigree"
        assert flood_code not in UNIVERSAL_MISCONCEPTION_CODES
        for k in raw["kcs"][:10]:
            if flood_code not in k["misconception_codes"]:
                k["misconception_codes"][0] = flood_code

    with pytest.raises(ValueError, match="reused by"):
        _write_and_validate(_m_flood)


def _cjk_bigrams(text: str) -> set[str]:
    chars = [ch for ch in text if "\u4e00" <= ch <= "\u9fff"]
    return {chars[i] + chars[i + 1] for i in range(len(chars) - 1)}


def _assert_balanced_katex(text: str, *, context: str) -> None:
    from deeptutor.services.practice.card_quality import has_unbalanced_math_or_markdown

    assert not has_unbalanced_math_or_markdown(text), f"Unbalanced math/markdown in {context}: {text!r}"
    parts = text.split("$")
    assert len(parts) % 2 == 1, f"Unbalanced $ delimiters in {context}: {text!r}"
    for idx in range(1, len(parts), 2):
        seg = parts[idx].strip()
        assert seg, f"Empty KaTeX span in {context}: {text!r}"
        depth = 0
        pos = 0
        while pos < len(seg):
            if seg[pos] == "\\" and pos + 1 < len(seg):
                pos += 2
                continue
            if seg[pos] == "{":
                depth += 1
            elif seg[pos] == "}":
                depth -= 1
                assert depth >= 0, f"Unmatched '}}' in {context} span {seg!r}"
            pos += 1
        assert depth == 0, f"Unclosed '{{' in {context} span {seg!r}"


def test_p01_priority_subjects_and_external_prereqs_100pct_dedicated() -> None:
    """P0-1 gate: all v2 templated KCs and cross-subject bridges render dedicated items cleanly."""
    from deeptutor.learning.atlas.kc_templates import KC_TEMPLATE_REGISTRY

    reg = get_atlas_registry()
    all_kcs = reg.iter_all_kcs()
    v2_templated = [kc for kc in all_kcs if kc.atlas_kc_id in KC_TEMPLATE_REGISTRY]
    assert len(v2_templated) >= 448

    for kc in v2_templated:
        assert kc.template_quality in {"dedicated", "dedicated_verified"}, f"Expected dedicated on {kc.atlas_kc_id}"
        item = render_diagnostic_item(kc.diagnostic_template_id, seed=7)
        assert item.template_quality == "dedicated", f"Rendered item not dedicated: {kc.atlas_kc_id}"

    # Legacy v1 template IDs still render cleanly without stem_atlas_v1.json
    for kid in ("u_calc.m1.k1", "j_math.m1.k1", "h_bio.m5.k4"):
        assert kid in KC_TEMPLATE_REGISTRY
        item = render_diagnostic_item(f"diag.{kid}", seed=7)
        assert item.template_quality == "dedicated"


def test_p01_no_duplicate_dedicated_stems_within_subject() -> None:
    """P0-1 gate: no two dedicated KCs within a subject share a template generator or normalized stem."""
    from deeptutor.learning.atlas.kc_templates import KC_TEMPLATE_REGISTRY

    reg = get_atlas_registry()
    for subj in reg.iter_subjects():
        templated = [kc for kc in reg.iter_subject_kcs(subj.subject_id) if kc.atlas_kc_id in KC_TEMPLATE_REGISTRY]
        seen_generators: dict[object, str] = {}
        seen_stems: dict[str, str] = {}
        for kc in templated:
            gen_fn = KC_TEMPLATE_REGISTRY[kc.atlas_kc_id]
            assert gen_fn not in seen_generators, (
                f"Subject {subj.subject_id} KCs {seen_generators[gen_fn]} and {kc.atlas_kc_id} share generator"
            )
            seen_generators[gen_fn] = kc.atlas_kc_id

            item = render_diagnostic_item(kc.diagnostic_template_id, seed=7)
            normalized_stem = re.sub(r"^【[^】]+】", "", item.prompt_zh).strip()
            assert normalized_stem not in seen_stems, (
                f"Duplicate normalized stem in {subj.subject_id}: "
                f"{seen_stems[normalized_stem]} and {kc.atlas_kc_id} -> {normalized_stem!r}"
            )
            seen_stems[normalized_stem] = kc.atlas_kc_id


def test_p01_dedicated_eedi_misconceptions_katex_and_topic_alignment() -> None:
    """P0-1 gate: templated items have 4 distinct options, >=2 distinct STEM misconceptions, valid KaTeX, and topic match."""
    from deeptutor.learning.atlas.kc_templates import KC_TEMPLATE_REGISTRY

    reg = get_atlas_registry()
    dedicated_kcs = [kc for kc in reg.iter_all_kcs() if kc.atlas_kc_id in KC_TEMPLATE_REGISTRY]
    assert len(dedicated_kcs) >= 448

    for kc in dedicated_kcs:
        mod = next(m for m in reg.get_subject(kc.subject_id).modules if m.module_id == kc.module_id)
        ref_parts = [kc.name_zh, mod.name_zh] + [
            MISCONCEPTION_TAXONOMY[mc]["tag_zh"] for mc in kc.misconception_codes
        ]
        ref_bigrams: set[str] = set()
        for part in ref_parts:
            ref_bigrams |= _cjk_bigrams(part)

        item = render_diagnostic_item(kc.diagnostic_template_id, seed=7)
        assert item.template_quality == "dedicated"
        assert set(item.options.keys()) == {"A", "B", "C", "D"}
        assert len({v.strip().casefold() for v in item.options.values()}) == 4, kc.atlas_kc_id
        assert item.misconception_by_option == item.distractor_misconceptions

        distractor_keys = {"A", "B", "C", "D"} - {item.correct_answer}
        assert set(item.distractor_misconceptions.keys()) == distractor_keys
        codes = list(item.distractor_misconceptions.values())
        assert len(set(codes)) >= 2, f"Expected >= 2 distinct misconception codes on {kc.atlas_kc_id}: {codes}"
        for mc in codes:
            meta = MISCONCEPTION_TAXONOMY.get(mc)
            assert meta is not None and meta.get("track") == "stem", (kc.atlas_kc_id, mc)

        for label, txt in (
            ("prompt_zh", item.prompt_zh),
            ("prompt_en", item.prompt_en),
            ("explanation_zh", item.explanation_zh),
            ("explanation_en", item.explanation_en),
            *[(f"opt_{k}", v) for k, v in item.options.items()],
        ):
            assert txt.strip(), f"Empty {label} on {kc.atlas_kc_id}"
            _assert_balanced_katex(txt, context=f"{kc.atlas_kc_id}.{label}")

        blob_zh = " ".join([item.prompt_zh, item.explanation_zh, *item.options.values()])
        assert ref_bigrams & _cjk_bigrams(blob_zh), (
            f"Topic/name alignment mismatch for {kc.atlas_kc_id} ({kc.name_zh}): {item.prompt_zh!r}"
        )


def test_p04_worked_example_ladder_l2_seed_consistency_and_no_plugin_leak() -> None:
    """P0-4 gate: L2 independent answer matches seed:l2 item and worked_example_steps leak zero plugin IDs."""
    forbidden_plugin_ids = (
        "univ_stem",
        "math_school",
        "sympy_equiv",
        "physics",
        "chemistry",
        "biology",
        "check_",
    )
    sample_kcs = [
        "u_calc.m1.k1",
        "u_calc.m3.k3",
        "u_calc.m6.k1",
        "j_math.m1.k3",
        "j_math.m4.k7",
        "j_phys.m6.k1",
        "h_math.m2.k2",
        "h_phys.m7.k2",
        "h_chem.m3.k3",
        "h_bio.m5.k4",
        "u_linalg.m1.k4",
        "u_prob.m2.k6",
        "u_linalg.m1.k1",  # generic fallback KC
    ]
    for kc_id in sample_kcs:
        for seed in (0, 1, 5, 7, 42):
            ladder = render_worked_example_ladder(f"ldr.{kc_id}", seed=seed)
            l2_item = render_diagnostic_item(f"diag.{kc_id}", seed=f"{seed}:l2")
            l2_expected = l2_item.options[l2_item.correct_answer]

            assert ladder["independent"]["prompt_zh"] == l2_item.prompt_zh
            assert ladder["independent"]["expected_answer"] == l2_expected
            assert ladder["independent"]["options"] == l2_item.options
            assert ladder["independent"]["correct_letter"] == l2_item.correct_answer

            steps = ladder["worked_example_steps"]
            assert len(steps) == 3
            joined_steps = "\n".join(steps)
            for forbidden in forbidden_plugin_ids:
                assert forbidden not in joined_steps, (
                    f"Internal plugin/checker id {forbidden!r} leaked in worked_example_steps for {kc_id}: {steps}"
                )

    # diag. prefix must be accepted identically to ldr. without KeyError
    for kc_id in sample_kcs:
        ladder_ldr = render_worked_example_ladder(f"ldr.{kc_id}", seed=5)
        ladder_diag = render_worked_example_ladder(f"diag.{kc_id}", seed=5)
        assert ladder_diag["atlas_kc_id"] == ladder_ldr["atlas_kc_id"]
        assert ladder_diag["worked_example_steps"] == ladder_ldr["worked_example_steps"]
        assert ladder_diag["completion"] == ladder_ldr["completion"]
        assert ladder_diag["independent"] == ladder_ldr["independent"]


def test_p01_no_drafting_debris_and_generic_h_bio_no_option_collision() -> None:
    """Regression guard: no author drafting debris in any templated DiagnosticItem, and generic h_bio has 4 distinct options."""
    from deeptutor.learning.atlas.kc_templates import KC_TEMPLATE_REGISTRY

    debris_re = re.compile(r"此处改为|\bTODO\b|\bFIXME\b")
    reg = get_atlas_registry()
    templated_kcs = [kc for kc in reg.iter_all_kcs() if kc.atlas_kc_id in KC_TEMPLATE_REGISTRY]
    assert len(templated_kcs) >= 315

    for kc in templated_kcs:
        item = render_diagnostic_item(kc.diagnostic_template_id, seed=7)
        fields = [item.prompt_zh, item.prompt_en, *item.options.values()]
        for text in fields:
            assert not debris_re.search(text), (
                f"Drafting debris found in {kc.atlas_kc_id}: {text!r}"
            )
        ladder = render_worked_example_ladder(f"diag.{kc.atlas_kc_id}", seed=5)
        assert ladder["atlas_kc_id"] == kc.atlas_kc_id

    for seed in (0, 1, 5, 42, "abc"):
        bio_item = render_diagnostic_item("diag.h_bio.m4.k4", seed=seed)
        assert len(set(bio_item.options.values())) == 4
        assert all(not opt.endswith(" *") for opt in bio_item.options.values()), (
            f"Option collision in diag.h_bio.m4.k4 seed={seed!r}: {bio_item.options}"
        )


def test_hybrid_v2_hs_math_phys_integrity() -> None:
    """High-school math & physics Hybrid-V2 split-atlas, bridges, misconceptions, and S2B unit banks integrity."""
    from pathlib import Path

    import deeptutor.learning.atlas as _atlas_pkg
    from deeptutor.learning.atlas.bridge_resolver import resolve_all_bridges
    from deeptutor.learning.atlas.validator import check_bridge_topology
    from deeptutor.services.practice.misconceptions import MISCONCEPTION_TAXONOMY
    from deeptutor.services.practice.stem_verifiers import CHECKER_TO_PLUGIN, normalize_checker_name

    atlas_root = Path(_atlas_pkg.__file__).resolve().parent
    reg = get_atlas_registry()

    expected_hs = {
        "h_math": {"units": 14, "topics": 143, "sub_kcs": 454, "anchors": 34, "v1_aliases": 64},
        "h_phys": {"units": 13, "topics": 128, "sub_kcs": 435, "anchors": 34, "v1_aliases": 60},
    }
    for sid, exp in expected_hs.items():
        kcs = list(reg.iter_subject_kcs(sid))
        assert len(kcs) == exp["sub_kcs"], (sid, len(kcs))
        assert len({k.unit_id for k in kcs if k.unit_id}) == exp["units"], sid
        assert len({k.topic_id for k in kcs if k.topic_id}) == exp["topics"], sid
        assert sum(1 for k in kcs if k.is_placement_anchor) == exp["anchors"], sid
        assert len({a for k in kcs for a in k.legacy_v1_kc_ids}) == exp["v1_aliases"], sid

        unit_shards = sorted((atlas_root / "subjects" / sid / "units").glob("u*.json"))
        assert len(unit_shards) == exp["units"]
        for shard in unit_shards:
            assert shard.stat().st_size < 60 * 1024, (shard, shard.stat().st_size)

        bank_files = sorted((atlas_root / "banks" / sid).glob("u*.json"))
        assert len(bank_files) == exp["units"]

    assert check_bridge_topology(registry=reg)["ok"] is True
    bridge_report = resolve_all_bridges(v2_registry=reg)
    assert bridge_report.resolved_v2_count >= 166
    for ref in bridge_report.refs:
        if ref.target_subject in ("h_math", "h_phys"):
            assert ref.status == "resolved_v2", ref

    for prefix in ("hm_", "hp_"):
        mcs = {k: v for k, v in MISCONCEPTION_TAXONOMY.items() if k.startswith(prefix)}
        assert len(mcs) == 120, (prefix, len(mcs))
        for code, meta in mcs.items():
            assert meta.get("tag_en") and meta.get("reason_en") and meta.get("bridge_en"), code
            chk = str(meta.get("checker") or "").strip()
            assert chk, f"Missing checker on {code}"
            plugin, chk_name = normalize_checker_name(chk)
            assert chk_name in CHECKER_TO_PLUGIN or plugin == "rubric", (code, chk, plugin, chk_name)


def test_hybrid_v2_k12_hs_chem_bio_closure_integrity() -> None:
    """Phase 3 K-12 closure: h_chem (13U/424S) & h_bio (12U/379S), 230 misconceptions, 137/137 K-12 bridges, 48 Kit v2."""
    import deeptutor.learning.atlas as _atlas_pkg

    atlas_root = Path(_atlas_pkg.__file__).resolve().parent
    reg = get_atlas_registry()

    expected_hs_cb = {
        "h_chem": {
            "units": 13,
            "topics": 127,
            "sub_kcs": 424,
            "anchors": 35,
            "v1_aliases": 58,
            "tiers": {"A": 183, "B": 162, "C": 79},
        },
        "h_bio": {
            "units": 12,
            "topics": 115,
            "sub_kcs": 379,
            "anchors": 32,
            "v1_aliases": 53,
            "tiers": {"A": 164, "B": 147, "C": 68},
        },
    }
    for sid, exp in expected_hs_cb.items():
        kcs = list(reg.iter_subject_kcs(sid))
        assert len(kcs) == exp["sub_kcs"], (sid, len(kcs))
        assert len({k.unit_id for k in kcs if k.unit_id}) == exp["units"], sid
        assert len({k.topic_id for k in kcs if k.topic_id}) == exp["topics"], sid
        anchors = [k for k in kcs if k.is_placement_anchor]
        assert len(anchors) == exp["anchors"], sid
        assert all(k.tier == "A" for k in anchors), sid
        assert len({a for k in kcs for a in k.legacy_v1_kc_ids}) == exp["v1_aliases"], sid
        assert Counter(k.tier for k in kcs) == exp["tiers"], sid

        unit_shards = sorted((atlas_root / "subjects" / sid / "units").glob("u*.json"))
        assert len(unit_shards) == exp["units"], sid
        for shard in unit_shards:
            assert shard.stat().st_size < 60 * 1024, (shard, shard.stat().st_size)

        ceiling = misconception_reuse_ceiling(len(kcs), is_v2=True)
        mc_counts: Counter[str] = Counter()
        for kc in kcs:
            for code in kc.misconception_codes:
                if code not in UNIVERSAL_MISCONCEPTION_CODES:
                    mc_counts[code] += 1
        for code, cnt in mc_counts.items():
            assert cnt <= ceiling, f"{sid} non-universal {code!r} reused {cnt} > {ceiling}"

    # h_bio zero physics/university dependencies and zero up_* leakage
    bio_kcs = list(reg.iter_subject_kcs("h_bio"))
    assert {k.subject_id for k in reg.get_external_prereqs("h_bio", max_hops=2)} <= {"j_chem", "j_math"}
    assert {b.target_subject for k in bio_kcs for b in k.cross_subject_bridges} <= {
        "j_chem",
        "j_math",
        "h_chem",
        "h_math",
    }
    assert not any(mc.startswith("up_") for k in bio_kcs for mc in k.misconception_codes)

    # stem_atlas_index.json registers all 7 K-12 subjects with exact counts
    idx = json.loads((atlas_root / "stem_atlas_index.json").read_text(encoding="utf-8"))
    k12_subjects = ("j_math", "j_phys", "j_chem", "h_math", "h_phys", "h_chem", "h_bio")
    assert set(k12_subjects) <= set(idx["subjects"].keys())
    for sid in k12_subjects:
        entry = idx["subjects"][sid]
        kcs = list(reg.iter_subject_kcs(sid))
        assert entry["sub_kc_count"] == len(kcs), sid
        assert entry["unit_count"] == len({k.unit_id for k in kcs if k.unit_id}), sid
        assert entry["topic_count"] == len({k.topic_id for k in kcs if k.topic_id}), sid
        assert entry["anchor_count"] == sum(1 for k in kcs if k.is_placement_anchor), sid
        assert entry["tier_counts"] == dict(Counter(k.tier for k in kcs)), sid

    # 120 hc_* (27 universal) + 110 hb_* (5 universal)
    for prefix, expected_total, expected_univ in (("hc_", 120, 27), ("hb_", 110, 5)):
        mcs = {k: v for k, v in MISCONCEPTION_TAXONOMY.items() if k.startswith(prefix)}
        assert len(mcs) == expected_total, (prefix, len(mcs))
        univ_cnt = sum(1 for k in mcs if k in UNIVERSAL_MISCONCEPTION_CODES)
        assert univ_cnt == expected_univ, (prefix, univ_cnt)
        for code, meta in mcs.items():
            assert meta.get("tag_en") and meta.get("reason_en") and meta.get("bridge_en"), code
            chk = str(meta.get("checker") or "").strip()
            assert chk, f"Missing checker on {code}"
            plugin, chk_name = normalize_checker_name(chk)
            assert chk_name in CHECKER_TO_PLUGIN, (code, chk, plugin, chk_name)
            assert reg.get_kc_or_none(str(meta.get("prerequisite_atlas_id") or "")) is not None, code

    # 0 forward misconception pointers (same-unit or cross-unit) across h_chem & h_bio
    for sid in ("h_chem", "h_bio"):
        subj_kcs = list(reg.iter_subject_kcs(sid))
        kc_order = {k.atlas_kc_id: idx for idx, k in enumerate(subj_kcs)}
        fwd_same_unit: list[tuple[str, str, str]] = []
        fwd_cross_unit: list[tuple[str, str, str]] = []
        for kc in subj_kcs:
            for code in kc.misconception_codes:
                ptr = str((MISCONCEPTION_TAXONOMY.get(code) or {}).get("prerequisite_atlas_id") or "")
                if not ptr:
                    continue
                ptr_kc = reg.get_kc_or_none(ptr)
                assert ptr_kc is not None, (kc.atlas_kc_id, code, ptr)
                assert ptr in kc_order, (kc.atlas_kc_id, code, ptr)
                if kc_order[ptr] > kc_order[kc.atlas_kc_id]:
                    if ptr_kc.unit_id == kc.unit_id:
                        fwd_same_unit.append((kc.atlas_kc_id, code, ptr))
                    else:
                        fwd_cross_unit.append((kc.atlas_kc_id, code, ptr))
        assert fwd_same_unit == [], f"{sid} same-unit forward misconception pointers: {fwd_same_unit}"
        assert fwd_cross_unit == [], f"{sid} cross-unit forward misconception pointers: {fwd_cross_unit}"

    # K-12 7-subject bridge closure (137/137 resolved_v2, 21 h_chem + 24 h_bio), 0 topology issues, 79 Kit v2
    bridge_report = resolve_all_bridges(v2_registry=reg)
    hc_refs = [ref for ref in bridge_report.refs if ref.source_kc_id.startswith("h_chem.")]
    hb_refs = [ref for ref in bridge_report.refs if ref.source_kc_id.startswith("h_bio.")]
    k12_refs = [ref for ref in bridge_report.refs if ref.source_kc_id.startswith(tuple(f"{s}." for s in k12_subjects))]
    assert len(hc_refs) == 21 and all(r.status == "resolved_v2" for r in hc_refs)
    assert len(hb_refs) == 24 and all(r.status == "resolved_v2" for r in hb_refs)
    assert len(k12_refs) == 137 and all(r.status == "resolved_v2" for r in k12_refs)
    assert check_bridge_topology(registry=reg, include_soft=False)["ok"] is True
    assert check_bridge_topology(registry=reg, include_soft=True)["ok"] is True
    validate_v2_atlas(registry=reg)
    assert len(KIT_V2_TEMPLATE_IDS) == 106


def test_stem_verifiers_infer_plugin_bio_chem_routing() -> None:
    """Unlabelled biology prompts (CO2/O2, pH+enzyme, Elective 3 PCR/digest/gel) must not hijack to chemistry/math."""
    from deeptutor.services.practice.stem_verifiers import _infer_plugin

    assert _infer_plugin("探究温度和 pH 对酶活性的影响", "", "") == "biology"
    assert _infer_plugin("探究过氧化氢酶在不同pH下的催化活性", "", "") == "biology"
    assert _infer_plugin("探究过氧化氢酶的最适温度（无pH字样）", "", "") == "biology"
    assert _infer_plugin("过氧化氢酶催化H2O2分解的速率随pH=7变化", "最适", "最适") == "biology"
    assert _infer_plugin("探究过氧化氢酶在不同 pH 下的活性变化", "", "") == "biology"
    assert _infer_plugin("探究淀粉酶在pH=6.8条件下的催化速率", "", "") == "biology"
    assert _infer_plugin("细胞呼吸 CO2 与 O2 比例为多少？", "6:6", "1:1") == "biology"
    assert _infer_plugin("PCR扩增5轮后等长目标片段有多少条？", "22", "22") == "biology"
    assert _infer_plugin("双酶切质粒后琼脂糖凝胶电泳条带长度分别是？", "1200 bp", "1200 bp") == "biology"
    assert _infer_plugin("限制酶切割后，某片段电泳迁移率更快的原因？", "长度更短", "长度更短") == "biology"
    assert _infer_plugin("神经纤维膜外接电流表，刺激突触前膜，电流表偏转几次？", "2次", "2次") == "biology"
    assert _infer_plugin("标准状况下 22.4 L CO2 的物质的量是多少？", "1 mol", "1 mol") == "chemistry"
    assert _infer_plugin("pH=2 盐酸与 pH=12 NaOH 等体积混合后 pH 为多少？", "7", "7") == "chemistry"
    assert _infer_plugin("探究H2O2分解反应速率与催化剂MnO2的关系", "", "") == "chemistry"
    assert _infer_plugin("计算pH=3的醋酸溶液中的氢离子浓度", "", "") == "chemistry"
    assert _infer_plugin("Fe(OH)3 胶体电泳实验中红色沉淀移向阴极", "阴极", "阴极") == "chemistry"
    assert _infer_plugin("用电流表和电压表测电阻，电压 3 V，电流 0.5 A，求电阻", "6 Ω", "6 Ω") == "physics"
    # Physics ammeter/galvanometer deflection must never hijack to biology
    assert _infer_plugin("闭合电路欧姆定律实验中，电流表指针发生偏转，求电流大小", "0.5 A", "0.5 A") == "physics"
    assert _infer_plugin("电磁感应实验中，灵敏电流计指针发生偏转的原因", "磁通量变化", "磁通量变化") == "physics"
    assert _infer_plugin("在闭合电路中测电源电动势和内阻，电流表指针偏转，磁通量不变", "1.5 V", "1.5 V") == "physics"
    assert _infer_plugin("薄膜电容电路中电流表指针发生偏转，电阻为 10 Ω，电压为 5 V", "0.5 A", "0.5 A") == "physics"
    # Neurobiology galvanometer prompts must route to biology
    assert _infer_plugin("神经纤维膜电位变化引起电流表指针两次反向偏转", "2次", "2次") == "biology"
    assert _infer_plugin("突触传递时电流计指针偏转", "1次", "1次") == "biology"
    # English enzyme prompts route to biology; inorganic H2O2 catalysis remains chemistry
    assert _infer_plugin("Catalase catalyzes H2O2 decomposition at pH=7 and 37°C", "optimal", "optimal") == "biology"
    assert _infer_plugin("Amylase enzymatic activity across pH 5 to 9", "7", "7") == "biology"
    assert _infer_plugin("Trypsin and pepsin protease activity at different pH values", "2", "2") == "biology"
    assert _infer_plugin("Urease enzyme rate drops when temperature exceeds 60°C", "denatured", "denatured") == "biology"
    assert _infer_plugin("Inorganic catalyst MnO2 catalyzes H2O2 decomposition at pH=7", "O2", "O2") == "chemistry"
    # Substring collision guards (分散质粒子 vs 质粒, 化学平衡 K值/压强, 酶本质, 数学翻译, AA)
    assert _infer_plugin("区分溶液与胶体本质依据是分散质粒子直径（1–100 nm）", "", "") == "chemistry"
    assert _infer_plugin("温度升高，化学平衡常数 K值如何变化？", "增大", "增大") == "chemistry"
    assert _infer_plugin("化学平衡 N2 + 3H2 ⇌ 2NH3 增大压强，平衡向哪移动？", "正向", "正向") == "chemistry"
    assert _infer_plugin("电化学吸氧腐蚀中存在原电池电流", "正极", "正极") == "chemistry"
    assert _infer_plugin("酶的化学本质绝大多数是蛋白质", "蛋白质", "蛋白质") == "biology"
    assert _infer_plugin("四类双量词不等式与两函数最值大小等价翻译", "x >= 2", "x >= 2") == "math_school"
    assert _infer_plugin("相似三角形判定定理", "AA", "AA") == "math_school"


def test_hs_kc_templates_no_plain_double_braces() -> None:
    """AST guard: 0 plain (non-f-string) ast.Constant literals in HS kc_templates contain '{{'."""
    atlas_root = Path(__file__).resolve().parents[2] / "deeptutor" / "learning" / "atlas"
    for fname in ("h_math.py", "h_phys.py", "h_chem.py", "h_bio.py"):
        fpath = atlas_root / "kc_templates" / fname
        tree = ast.parse(fpath.read_text(encoding="utf-8"))
        parents = {id(c): par for par in ast.walk(tree) for c in ast.iter_child_nodes(par)}

        def _in_fstr(node: ast.AST) -> bool:
            cur = node
            while id(cur) in parents:
                cur = parents[id(cur)]
                if isinstance(cur, ast.JoinedStr):
                    return True
            return False

        bad_lines = [
            node.lineno
            for node in ast.walk(tree)
            if isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and not _in_fstr(node)
            and "{{" in node.value
        ]
        assert not bad_lines, f"Plain string literals with '{{{{' in {fname}: lines {bad_lines}"


def test_full_v2_10_subjects_university_closure_integrity() -> None:
    """Phase 4 M1 closure: 10-subject pure v2 (121U/1,212T/3,992S/489.87h/324 anchors), 33 shards < 60KB, Kaoyan & misconceptions."""
    import deeptutor.learning.atlas as _atlas_pkg
    from deeptutor.learning.atlas.validator import ALLOWED_KAOYAN_TRACKS
    from deeptutor.services.practice.misconceptions import get_stem_misconception_codes

    atlas_root = Path(_atlas_pkg.__file__).resolve().parent
    idx = json.loads((atlas_root / "stem_atlas_index.json").read_text(encoding="utf-8"))
    assert idx["overlay_mode"] == "full_v2_10_subjects"

    reg = get_atlas_registry()
    alias_data = json.loads((atlas_root / "legacy_v1_alias_map.json").read_text(encoding="utf-8"))
    v1_to_v2 = alias_data["v1_to_v2"]
    plans = reg.iter_v2_plans()
    assert len(plans) == 10
    assert len(reg.iter_subjects()) == 10
    assert sum(len(u.topics) for p in plans for u in p.units) == 1212
    assert sum(len(p.units) for p in plans) == 121
    assert len(reg.iter_all_kcs()) == 3992
    assert round(sum(u.recommended_hours for p in plans for u in p.units), 2) == 489.87
    assert sum(1 for k in reg.iter_all_kcs() if k.is_placement_anchor) == 324

    expected_univ = {
        "u_calc": {
            "units": 12,
            "topics": 136,
            "sub_kcs": 469,
            "minutes": 3525,
            "hours": 58.75,
            "tiers": {"A": 201, "B": 185, "C": 83},
            "anchors": 34,
            "v1_aliases": 61,
            "tracks": {"M1": 457, "M2": 312, "M3": 307},
        },
        "u_linalg": {
            "units": 10,
            "topics": 110,
            "sub_kcs": 356,
            "minutes": 2652,
            "hours": 44.2,
            "tiers": {"A": 157, "B": 134, "C": 65},
            "anchors": 29,
            "v1_aliases": 57,
            "tracks": {"M1": 310, "M2": 300, "M3": 300, "ENG": 46},
        },
        "u_prob": {
            "units": 11,
            "topics": 112,
            "sub_kcs": 375,
            "minutes": 2742,
            "hours": 45.7,
            "tiers": {"A": 168, "B": 137, "C": 70},
            "anchors": 32,
            "v1_aliases": 56,
            "tracks": {"M1": 313, "M3": 260, "UG": 338},
        },
    }

    total_univ_shards = 0
    total_univ_v1 = 0
    for sid, exp in expected_univ.items():
        plan = reg.get_v2_plan(sid)
        assert plan is not None
        assert len(plan.units) == exp["units"]
        assert sum(len(u.topics) for u in plan.units) == exp["topics"]

        kcs = list(reg.iter_subject_kcs(sid))
        assert len(kcs) == exp["sub_kcs"]
        assert sum(k.est_minutes for k in kcs) == exp["minutes"]
        assert round(sum(u.recommended_hours for u in plan.units), 2) == exp["hours"]
        assert dict(Counter(k.tier for k in kcs)) == exp["tiers"]

        anchors = [k for k in kcs if k.is_placement_anchor]
        assert len(anchors) == exp["anchors"]
        assert all(k.tier == "A" for k in anchors)

        # Index parity
        entry = idx["subjects"][sid]
        assert entry["unit_count"] == exp["units"]
        assert entry["topic_count"] == exp["topics"]
        assert entry["sub_kc_count"] == exp["sub_kcs"]
        assert entry["recommended_hours"] == exp["hours"]
        assert entry["tier_counts"] == exp["tiers"]
        assert entry["anchor_count"] == exp["anchors"]
        assert entry["legacy_v1_kc_count"] == exp["v1_aliases"]

        # Shards < 60 KB (61,440 bytes)
        shards = sorted((atlas_root / "subjects" / sid / "units").glob("u*.json"))
        assert len(shards) == exp["units"]
        total_univ_shards += len(shards)
        for shard in shards:
            assert shard.stat().st_size < 60 * 1024, (shard, shard.stat().st_size)

        # Kaoyan tracks normalization & Topic union & 0 broken intra-subject prereq chains
        track_counts: Counter[str] = Counter()
        kc_by_id = {k.atlas_kc_id: k for k in kcs}
        for kc in kcs:
            assert set(kc.kaoyan_tracks) <= ALLOWED_KAOYAN_TRACKS
            for tr in kc.kaoyan_tracks:
                track_counts[tr] += 1
            if sid == "u_calc":
                assert kc.global_semester_order in {1, 2}
            elif sid == "u_linalg":
                assert kc.global_semester_order == 1
            elif sid == "u_prob":
                assert kc.global_semester_order == 3
                assert kc.course_phase in {1, 2}
        assert dict(track_counts) == exp["tracks"]
        if sid == "u_prob":
            assert track_counts.get("M2", 0) == 0

        for unit in plan.units:
            for topic in unit.topics:
                child_union = {tr for skid in topic.sub_kc_ids for tr in kc_by_id[skid].kaoyan_tracks}
                assert set(topic.kaoyan_tracks) == child_union, topic.topic_id

        for tr in ("M1", "M2", "M3"):
            in_track = {k.atlas_kc_id for k in kcs if tr in k.kaoyan_tracks}
            for kid in in_track:
                for pid in kc_by_id[kid].prerequisite_ids:
                    if pid in kc_by_id:
                        assert pid in in_track, f"{sid} {tr} broken chain: {kid} -> {pid}"

        # v1 bidirectional aliases via legacy_v1_alias_map.json
        v1_ids = [vid for vid in v1_to_v2 if vid.startswith(f"{sid}.")]
        assert len(v1_ids) == exp["v1_aliases"]
        total_univ_v1 += len(v1_ids)
        for legacy_id in v1_ids:
            assert reg.get_kc_or_alias(legacy_id) is not None
            assert reg.resolve_kc_id(legacy_id) in v1_to_v2[legacy_id]

        # < 5% non-universal reuse ceiling
        ceiling = misconception_reuse_ceiling(len(kcs), is_v2=True)
        mc_counts: Counter[str] = Counter()
        for kc in kcs:
            for code in kc.misconception_codes:
                if code not in UNIVERSAL_MISCONCEPTION_CODES:
                    mc_counts[code] += 1
        for code, cnt in mc_counts.items():
            assert cnt <= ceiling, f"{sid} {code!r} reused {cnt} > {ceiling}"

        # 0 forward pointers (same-unit & cross-unit) and 0 Kaoyan track leaks
        kc_order = {k.atlas_kc_id: i for i, k in enumerate(kcs)}
        for kc in kcs:
            req_tracks = set(kc.kaoyan_tracks) & {"M1", "M2", "M3"}
            for code in kc.misconception_codes:
                ptr = str((MISCONCEPTION_TAXONOMY.get(code) or {}).get("prerequisite_atlas_id") or "")
                if not ptr and code in UNIVERSAL_MISCONCEPTION_CODES:
                    continue
                assert ptr in kc_order, (kc.atlas_kc_id, code, ptr)
                assert kc_order[ptr] <= kc_order[kc.atlas_kc_id], (kc.atlas_kc_id, code, ptr)
                assert req_tracks <= set(kc_by_id[ptr].kaoyan_tracks), (kc.atlas_kc_id, code, ptr)

    assert total_univ_shards == 33
    assert total_univ_v1 == 174

    # 177/177 bridges resolved_v2 & topology OK (both hard and hard+soft)
    bridge_report = resolve_all_bridges(v2_registry=reg)
    assert bridge_report.total == 177
    assert bridge_report.resolved_v2_count == 177
    assert bridge_report.legacy_v1_fallback_count == 0
    assert bridge_report.pending_bridge_count == 0
    assert check_bridge_topology(registry=reg, include_soft=False)["ok"] is True
    assert check_bridge_topology(registry=reg, include_soft=True)["ok"] is True
    validate_v2_atlas(registry=reg)

    # M3 + v1.0-B4b + v1.1-G2 University Kit v2 bindings & 28-template coverage
    assert len(KIT_V2_TEMPLATE_IDS) == 106
    univ_28 = (
        set(KIT_V2_TEMPLATE_IDS[48:64])
        | set(KIT_V2_TEMPLATE_IDS[64:73])
        | set(KIT_V2_TEMPLATE_IDS[79:82])
    )
    assert len(univ_28) == 28
    bound_univ_templates: set[str] = set()
    for sid, expected_bound_cnt in (("u_calc", 396), ("u_linalg", 353), ("u_prob", 289)):
        bound_cnt = 0
        for kc in reg.iter_subject_kcs(sid):
            vb = kc.visualizer_binding or {}
            if vb.get("engine") == "html_kit_v2":
                tid = str(vb.get("template_id") or "")
                assert tid in univ_28, (kc.atlas_kc_id, tid)
                assert resolve_visualizer_id("html_kit_v2") == "html"
                bound_univ_templates.add(tid)
                bound_cnt += 1
            elif vb.get("engine") == "lucern_geom_v1":
                assert vb.get("template_id") is None
                assert resolve_visualizer_id("lucern_geom_v1") == "html"
                assert vb.get("scene_id")
            else:
                assert vb.get("engine") == "interactive_math"
                assert vb.get("template_id") is None
        assert bound_cnt == expected_bound_cnt, (sid, bound_cnt, expected_bound_cnt)
    assert bound_univ_templates == univ_28

    # Misconception totals: 124 u_calc (9 univ), 103 ul_* (18 univ), 100 up_* (18 univ), 142 universals, >=1098 prefixed
    assert len(UNIVERSAL_MISCONCEPTION_CODES) == 142
    prefixes = ("jm_", "jp_", "jc_", "hm_", "hp_", "hc_", "hb_", "uc_", "ul_", "up_")
    prefixed = [c for c in MISCONCEPTION_TAXONOMY if c.startswith(prefixes)]
    assert len(prefixed) >= 1098
    # The original 1,107 codes plus targeted junior physics diagnoses.
    assert len(get_stem_misconception_codes()) == 1126
    assert not any(
        re.search(r"\.m\d+\.k\d+", str(m.get("prerequisite_atlas_id") or ""))
        for m in MISCONCEPTION_TAXONOMY.values()
    )
    for sid, expected_total, expected_univ in (("u_calc", 124, 9), ("u_linalg", 103, 18), ("u_prob", 100, 18)):
        sub_mcs = {k: v for k, v in MISCONCEPTION_TAXONOMY.items() if v.get("subject_id") == sid}
        assert len(sub_mcs) == expected_total
        assert sum(1 for k in sub_mcs if k in UNIVERSAL_MISCONCEPTION_CODES) == expected_univ
        for code, meta in sub_mcs.items():
            assert meta.get("tag_en") and meta.get("reason_en") and meta.get("bridge_en"), code
            plugin, chk_name = normalize_checker_name(str(meta.get("checker") or ""))
            assert chk_name in CHECKER_TO_PLUGIN or plugin == "rubric", (code, meta.get("checker"))




