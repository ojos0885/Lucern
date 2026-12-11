"""Tests for Wave 4 Batch P3 Track T1: Declarative Curriculum Packs, CLI & Open-Core Firewall."""

from __future__ import annotations

import gzip
import hashlib
import importlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Any

import pytest
from typer.testing import CliRunner

from deeptutor.learning.atlas import offline_tutor_store as store
from deeptutor.learning.atlas.bridge_resolver import check_bridge_topology, load_pack_bridges
from deeptutor.learning.atlas.diagnostic_templates import (
    DiagnosticItem,
    render_diagnostic_item,
)
from deeptutor.learning.atlas.loader import AtlasRegistry
from deeptutor.learning.atlas.pack_manifest import (
    PackPathError,
    discover_packs,
    load_pack_manifest,
    validate_manifest_license_consistency,
    validate_master_craft_pattern_file,
    validate_safe_relative_path,
    verify_pack_sha256sums,
)
from deeptutor.learning.atlas.quality_gate import run_quality_gate
from deeptutor.learning.atlas.validator import validate_pack
from deeptutor.services.practice.stem_verifiers import (
    _SUBJECT_STRICTNESS,
    _SUBJECT_TO_PLUGIN,
    check_domain_equivalence,
    dispatch_stem_answer,
    register_subject_verifier,
)
from deeptutor_cli.pack_cmd import run_pack_validate

_DT_SRC = Path(__file__).resolve().parents[2]
_ATLAS_DIR = _DT_SRC / "deeptutor" / "learning" / "atlas"
_PACKS_DIR = _ATLAS_DIR / "packs"
_CRAFT_DIR = _ATLAS_DIR / "master_craft_patterns"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _build_minimal_valid_open_core_pack(
    root: Path,
    *,
    pack_id: str = "custom-open-pack",
    license_spdx: str = "Apache-2.0",
    with_cyclic_bridges: bool = False,
    with_xss: bool = False,
    with_bad_qg_craft: bool = False,
) -> Path:
    pack_dir = root / pack_id
    pack_dir.mkdir(parents=True, exist_ok=True)
    data_dir = pack_dir / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    craft_dir = pack_dir / "craft"
    craft_dir.mkdir(parents=True, exist_ok=True)

    shard_rel = "data/custom_calc.jsonl.gz"
    shard_path = pack_dir / shard_rel
    rows = [
        {
            "kc_id": "custom_calc.u01.k01",
            "course_id": "custom_calc",
            "course_en": "Custom Calculus",
            "course_zh": "自定义微积分",
            "unit_id": "custom_calc.u01",
            "unit_en": "Limits",
            "unit_zh": "极限",
            "kc_en": "Basic Limit",
            "kc_zh": "基础极限",
            "license": license_spdx,
            "diagram_svg": (
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><script>alert(1)</script></svg>'
                if with_xss
                else '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><circle cx="50" cy="50" r="20"/></svg>'
            ),
        },
        {
            "kc_id": "custom_calc.u01.k01",
            "unit_id": "custom_calc.u01",
            "frames": [{"id": "f1", "title": "Companion inherited frame"}],
        },
    ]
    shard_path.write_bytes(
        gzip.compress("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows).encode("utf-8"), mtime=0)
    )

    craft_rel = "craft/sample_craft.json"
    craft_path = pack_dir / craft_rel
    craft_payload = {
        "schema_version": "lucern.master_craft_pattern.v1",
        "pattern_id": "custom_calc.craft.01",
        "subject_id": "custom_calc",
        "grade_band": "university",
        "strictness_profile": "university",
        "license": license_spdx,
        "title_zh": "示例工艺",
        "title_en": "Sample Craft",
        "target_kc_ids": ["custom_calc.u01.k01"],
        "misconception_traps": [{"code": "uc_one_sided_lim_sign", "trigger": "sign"}],
        "socratic_ladder": [
            {
                "step": 1,
                "prompt_zh": "先看左右极限" + (" secret_ans_12345" if with_bad_qg_craft else ""),
                "spoil_answer": bool(with_bad_qg_craft),
            },
            {"step": 2, "prompt_zh": "分别代入计算"},
            {"step": 3, "prompt_zh": "比较是否相等"},
        ],
        "verifier_contract": {
            "plugin": "u_calc",
            "checker": "check_limit_exact",
            "sample_expected": "secret_ans_12345",
        },
        "visual_kit_v2_binding": {
            "engine": "html_kit_v2",
            "template_id": "ucalc_deriv_tangent_mvt_v1",
            "default_params": {"mode": "deriv", "x0": 0.5, "h": 0.8},
        },
        "anti_spoiler_rules": ["Step 1 no answer"],
    }
    craft_path.write_text(json.dumps(craft_payload, ensure_ascii=False, indent=2), encoding="utf-8")

    bridges_rel = "bridges.json"
    bridges_path = pack_dir / bridges_rel
    bridge_edges = [
        {
            "source_kc_id": "custom_calc.u01.k01",
            "target_subject": "custom_alg",
            "target_kc_id": "custom_alg.u01.k01",
            "relation": "hard_prereq",
        }
    ]
    if with_cyclic_bridges:
        bridge_edges.append(
            {
                "source_kc_id": "custom_alg.u01.k01",
                "target_subject": "custom_calc",
                "target_kc_id": "custom_calc.u01.k01",
                "relation": "hard_prereq",
            }
        )
    bridges_path.write_text(json.dumps({"edges": bridge_edges}, indent=2), encoding="utf-8")

    prov_rel = "LICENSE_PROVENANCE.json"
    prov_path = pack_dir / prov_rel
    prov_doc = {
        "schema_version": "lucern.license_provenance.v1",
        "pack_id": pack_id,
        "license": license_spdx,
        "cleanroom_declaration": [{"id": f"c{i}", "statement": f"clean {i}", "attested": True} for i in range(1, 7)],
        "items": [
            {"path": shard_rel, "license": license_spdx, "upstream_source": "cleanroom"},
            {"path": craft_rel, "license": license_spdx, "upstream_source": "cleanroom"},
        ],
    }
    prov_path.write_text(json.dumps(prov_doc, ensure_ascii=False, indent=2), encoding="utf-8")

    sums_rel = "SHA256SUMS.json"
    sums_doc = {
        "schema_version": "lucern.sha256sums.v1",
        "pack_id": pack_id,
        "algorithm": "sha256",
        "files": {
            prov_rel: _sha256(prov_path),
            shard_rel: _sha256(shard_path),
            craft_rel: _sha256(craft_path),
            bridges_rel: _sha256(bridges_path),
        },
    }
    (pack_dir / sums_rel).write_text(json.dumps(sums_doc, indent=2), encoding="utf-8")

    manifest_doc = {
        "schema_version": "lucern.curriculum_pack.v1",
        "pack_id": pack_id,
        "pack_version": "1.0.0",
        "title": "Custom Open Pack",
        "distribution_tier": "open_core",
        "license_spdx": license_spdx,
        "license_provenance_path": prov_rel,
        "sha256sums_path": sums_rel,
        "subjects_root": ".",
        "banks_root": ".",
        "subjects": [
            {
                "subject_id": "custom_calc",
                "title_en": "Custom Calculus",
                "grade_band": "university",
                "offline_pack_path": shard_rel,
                "license": license_spdx,
            }
        ],
        "bridges": {"edges_path": bridges_rel, "edge_count": len(bridge_edges)},
        "craft_patterns": [craft_rel],
    }
    (pack_dir / "pack.manifest.json").write_text(json.dumps(manifest_doc, ensure_ascii=False, indent=2), encoding="utf-8")
    return pack_dir


# ---------------------------------------------------------------------------
# Positive Tests
# ---------------------------------------------------------------------------


def test_builtin_cn_and_intl_packs_and_craft_patterns_valid() -> None:
    cn_dir = _PACKS_DIR / "cn-stem-10-v2"
    intl_dir = _PACKS_DIR / "intl-open-core-v1"

    cn_manifest = load_pack_manifest(cn_dir)
    assert cn_manifest.pack_id == "cn-stem-10-v2"
    assert cn_manifest.distribution_tier == "dual_license"
    assert len(cn_manifest.subjects) == 10
    assert sum(s.module_count or 0 for s in cn_manifest.subjects) == 121
    assert sum(s.kc_count or 0 for s in cn_manifest.subjects) == 3992
    assert cn_manifest.bridges.edge_count == 177

    intl_manifest = load_pack_manifest(intl_dir)
    assert intl_manifest.pack_id == "intl-open-core-v1"
    assert intl_manifest.distribution_tier == "open_core"
    assert intl_manifest.license_spdx == "Apache-2.0"
    assert [s.subject_id for s in intl_manifest.subjects] == [
        "intl_ap_calc_bc",
        "intl_ap_phys_c",
        "intl_mit_linalg",
        "intl_mit_prob",
    ]
    assert validate_manifest_license_consistency(intl_dir, intl_manifest) == []
    sha_res = verify_pack_sha256sums(intl_dir, intl_manifest)
    assert sha_res["ok"] is True
    assert sha_res["checked"] == 8

    for sample_rel in (
        "u_calc/u_calc_craft_sample_01.json",
        "j_math/j_math_craft_sample_01.json",
    ):
        pat = validate_master_craft_pattern_file(_CRAFT_DIR / sample_rel)
        assert pat.license == "Apache-2.0"
        assert len(pat.socratic_ladder) >= 3

    discovered = {d["pack_id"]: d for d in discover_packs(_PACKS_DIR)}
    assert {"cn-stem-10-v2", "intl-open-core-v1"} <= set(discovered)
    assert discovered["cn-stem-10-v2"]["valid"] is True
    assert discovered["intl-open-core-v1"]["valid"] is True

    # Full validate_pack on intl-open-core-v1
    res = validate_pack(intl_dir, fast=True)
    assert res["pack_id"] == "intl-open-core-v1"
    assert res["checksums"]["ok"] is True
    assert res["topology"]["ok"] is True


def test_atlas_mount_pack_gzip_banks_bridges_and_default_compatibility(tmp_path: Path) -> None:
    # Default AtlasRegistry() remains 100% lazy and bit-compatible for CN-10
    default_reg = AtlasRegistry()
    assert default_reg._loaded_subjects == set()
    assert len(default_reg.iter_subjects()) == 10
    assert len(default_reg.iter_all_kcs()) == 3992

    # Build custom pack with .json.gz bank & custom bridge topology (non-CN10 subjects)
    cpack = tmp_path / "custom_gz_pack"
    (cpack / "subjects" / "astro_101" / "units").mkdir(parents=True)
    (cpack / "banks" / "astro_101").mkdir(parents=True)
    (cpack / "subjects" / "astro_101" / "curriculum_plan.json").write_text(
        json.dumps(
            {
                "schema_version": "curriculum_plan_v1",
                "subject_id": "astro_101",
                "discipline_family": "physics",
                "grade_band": "university",
                "units": [
                    {
                        "unit_id": "astro_101.u01",
                        "module_id": "astro_101.m1",
                        "order": 1,
                        "name_zh": "天体轨道力学",
                        "topics": [
                            {
                                "topic_id": "astro_101.u01.t01",
                                "unit_id": "astro_101.u01",
                                "title_zh": "开普勒第三定律",
                                "sub_kc_ids": ["astro_101.u01.t01.s1"],
                            }
                        ],
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (cpack / "subjects" / "astro_101" / "units" / "u01.json").write_text(
        json.dumps(
            [
                {
                    "sub_kc_id": "astro_101.u01.t01.s1",
                    "subject_id": "astro_101",
                    "unit_id": "astro_101.u01",
                    "topic_id": "astro_101.u01.t01",
                    "name_zh": "开普勒周期与半长轴关系",
                    "kp_type": "concept",
                    "tier": "A",
                    "est_minutes": 6,
                    "difficulty_tier": 3,
                    "misconception_codes": ["formula_misapplied"],
                    "verifier_binding": {"plugin": "physics", "checker": "check_symbolic_formula"},
                }
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (cpack / "banks" / "astro_101" / "u01.json.gz").write_bytes(
        gzip.compress(
            json.dumps(
                {
                    "schema_version": "bank_v1",
                    "subject_id": "astro_101",
                    "unit_id": "astro_101.u01",
                    "specs": [
                        {
                            "sub_kc_id": "astro_101.u01.t01.s1",
                            "stem_zh": "行星半长轴变为 4 AU，公转周期约为多少年？",
                            "stem_en": "If semi-major axis is 4 AU, what is the orbital period in years?",
                            "final_answer": "8 yr",
                            "final_options": [
                                {"text": "8 yr", "is_correct": True},
                                {"text": "4 yr", "is_correct": False, "misconception_code": "formula_misapplied"},
                                {"text": "16 yr", "is_correct": False, "misconception_code": "coefficient_dropped"},
                                {"text": "2 yr", "is_correct": False, "misconception_code": "sign_inversion"},
                            ],
                        }
                    ],
                },
                ensure_ascii=False,
            ).encode("utf-8"),
            mtime=0,
        )
    )
    (cpack / "bridges.json").write_text(
        json.dumps(
            {
                "edges": [
                    {
                        "source_kc_id": "astro_101.u01.t01.s1",
                        "target_subject": "astro_math",
                        "target_kc_id": "astro_math.u01.t01.s1",
                        "relation": "hard_prereq",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    (cpack / "pack.manifest.json").write_text(
        json.dumps(
            {
                "schema_version": "lucern.curriculum_pack.v1",
                "pack_id": "astro-custom-v1",
                "pack_version": "0.1.0",
                "title": "Astro Pack",
                "distribution_tier": "custom_pack",
                "license_spdx": "Apache-2.0",
                "subjects_root": "subjects",
                "banks_root": "banks",
                "subjects": [
                    {
                        "subject_id": "astro_101",
                        "grade_band": "university",
                        "curriculum_plan_path": "subjects/astro_101/curriculum_plan.json",
                        "bank_dir": "banks/astro_101",
                    }
                ],
                "bridges": {"edges_path": "bridges.json", "edge_count": 1},
            }
        ),
        encoding="utf-8",
    )

    reg = AtlasRegistry.from_pack(cpack, eager=True, allow_default_cn_pack=False)
    assert [s.subject_id for s in reg.iter_subjects()] == ["astro_101"]
    bank = reg.load_unit_bank("astro_101", "astro_101.u01")
    assert "astro_101.u01.t01.s1" in bank

    # Declarative bank fallback in diagnostic_templates (NOT blind _gen_j_math!)
    diag = reg.render_diagnostic_item("diag.astro_101.u01.t01.s1", seed=1)
    assert isinstance(diag, DiagnosticItem)
    assert "4 AU" in diag.prompt_zh
    assert diag.options[diag.correct_answer] == "8 yr"

    # load_pack_bridges without assuming CANONICAL_TEN_SUBJECTS
    refs = load_pack_bridges(cpack)
    assert len(refs) == 1
    assert refs[0].target_subject == "astro_math"
    topo = check_bridge_topology(list(refs), registry=reg, subject_universe=["astro_101", "astro_math"])
    assert topo["ok"] is True
    assert set(topo["subject_order"]) == {"astro_101", "astro_math"}


def test_offline_tutor_store_register_pack_root(tmp_path: Path) -> None:
    custom_root = tmp_path / "custom_offline"
    (custom_root / "feynman").mkdir(parents=True)
    (custom_root / "feynman" / "custom_sub.json").write_text(
        json.dumps({"sub_kc_id": "custom_sub.u01.t01.s1", "intuition_30s_zh": "自定义费曼卡片直觉"}),
        encoding="utf-8",
    )
    try:
        registered = store.register_pack_root(custom_root, prepend=True)
        assert registered in store.list_registered_pack_roots()
        card = store.get_feynman_card("custom_sub.u01.t01.s1")
        assert card is not None
        assert card["intuition_30s_zh"] == "自定义费曼卡片直觉"
    finally:
        store.clear_registered_pack_roots()
        assert store.list_registered_pack_roots() == []


def test_stem_verifiers_register_subject_and_strictness_profile() -> None:
    # Physics: 10.005 m vs 10 m (0.05% error) passes under junior/senior/None, fails under university (1e-4)
    res_none = dispatch_stem_answer("10 m", "10.005 m", subject_id="h_phys")
    assert res_none is not None and res_none.passed is True
    res_univ = dispatch_stem_answer("10 m", "10.005 m", subject_id="h_phys", strictness_profile="university")
    assert res_univ is not None and res_univ.passed is False
    # University strictness also rejects omitted unit
    res_nounit = dispatch_stem_answer("10 m", "10", subject_id="h_phys", strictness_profile="university")
    assert res_nounit is not None and res_nounit.passed is False

    # Chemistry: 1.01 vs 1.00 (1% error) passes under senior/None (1.5%), fails under university (0.5%)
    c_default = dispatch_stem_answer("1.00", "1.01", subject_id="h_chem", checker="check_molarity_solution")
    assert c_default is not None and c_default.passed is True
    c_univ = dispatch_stem_answer(
        "1.00", "1.01", subject_id="h_chem", checker="check_molarity_solution", strictness_profile="university"
    )
    assert c_univ is not None and c_univ.passed is False

    # Math school: 3.142 vs pi (0.013% error) passes under junior rounding tolerance, fails under university
    m_junior = dispatch_stem_answer("pi", "3.142", subject_id="j_math", strictness_profile="junior")
    assert m_junior is not None and m_junior.passed is True
    m_univ = dispatch_stem_answer("pi", "3.142", subject_id="j_math", strictness_profile="university")
    assert m_univ is not None and m_univ.passed is False

    # Custom subject registration with cleanup
    sid = "custom_p3_phys"
    try:
        register_subject_verifier(sid, "physics", strictness_profile="university", override=True)
        assert check_domain_equivalence("10 m", "10.005 m", subject_id=sid) is False
        assert check_domain_equivalence("10 m", "10.0005 m", subject_id=sid) is True
    finally:
        _SUBJECT_TO_PLUGIN.pop(sid, None)
        _SUBJECT_STRICTNESS.pop(sid, None)


def test_quality_gate_custom_audit_fn_without_agents_import() -> None:
    calls: list[str] = []

    def _custom_audit(vid: str, payload: str, *, attempt: int = 1):
        calls.append(vid)
        from deeptutor.learning.atlas._svg_sanitize import audit_html_or_svg_fallback

        return audit_html_or_svg_fallback(vid, payload, attempt=attempt)

    rep = run_quality_gate(
        html_templates=("math_numline_abs_v1",),
        stages=("QG-5",),
        audit_fn=_custom_audit,
    )
    assert rep.passed is True
    assert calls == ["html"]


def test_cli_lazy_import_list_validate_and_json_out(tmp_path: Path) -> None:
    # Cold subprocess proves importing deeptutor_cli.main does NOT import pack_cmd, fastapi, or deeptutor.api
    probe = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import sys, deeptutor_cli.main; "
                "assert 'deeptutor_cli.pack_cmd' not in sys.modules; "
                "assert 'fastapi' not in sys.modules; "
                "assert 'deeptutor.api' not in sys.modules"
            ),
        ],
        cwd=str(_DT_SRC),
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert probe.returncode == 0, probe.stdout + "\n" + probe.stderr

    main_mod = importlib.import_module("deeptutor_cli.main")

    runner = CliRunner()
    res_list = runner.invoke(main_mod.app, ["pack", "list", "--json"])
    assert res_list.exit_code == 0, res_list.output
    list_payload = json.loads(res_list.output)
    ids = {p["pack_id"] for p in list_payload["packs"]}
    assert {"cn-stem-10-v2", "intl-open-core-v1"} <= ids

    report_out = tmp_path / "intl_report.json"
    res_val = runner.invoke(
        main_mod.app,
        [
            "pack",
            "validate",
            str(_PACKS_DIR / "intl-open-core-v1"),
            "--fast",
            "--json-out",
            str(report_out),
        ],
    )
    assert res_val.exit_code == 0, res_val.output
    assert report_out.is_file()
    rep = json.loads(report_out.read_text(encoding="utf-8"))
    assert rep["ok"] is True
    assert rep["exit_code"] == 0
    val_probe = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import sys, deeptutor_cli.main; "
                "from typer.testing import CliRunner; "
                f"res = CliRunner().invoke(deeptutor_cli.main.app, ['pack', 'validate', {str(_PACKS_DIR / 'intl-open-core-v1')!r}, '--fast']); "
                "assert res.exit_code == 0, res.output; "
                "assert 'fastapi' not in sys.modules; "
                "assert 'deeptutor.api' not in sys.modules"
            ),
        ],
        cwd=str(_DT_SRC),
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert val_probe.returncode == 0, val_probe.stdout + "\n" + val_probe.stderr

    res_craft = runner.invoke(
        main_mod.app,
        [
            "pack",
            "validate",
            "--craft-only",
            str(_CRAFT_DIR / "u_calc" / "u_calc_craft_sample_01.json"),
        ],
    )
    assert res_craft.exit_code == 0, res_craft.output


def test_check_licenses_open_core_profile_cli() -> None:
    proc = subprocess.run(
        [
            sys.executable,
            str(_DT_SRC / "scripts" / "check_licenses.py"),
            "--target",
            "windows-x64",
            "--distribution-profile",
            "open-core",
        ],
        cwd=str(_DT_SRC.parent),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )
    assert proc.returncode == 0, proc.stdout + "\n" + proc.stderr
    assert "errors=0" in proc.stdout


# ---------------------------------------------------------------------------
# Adversarial Negative Tests (Fail-Closed Exit 2 & Exit 3)
# ---------------------------------------------------------------------------


def test_adversarial_path_traversal_absolute_symlink_and_py_exit_2(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from deeptutor_cli.main import app

    runner = CliRunner()

    # 1. Path traversal '..'
    p1 = _build_minimal_valid_open_core_pack(tmp_path / "t1")
    m1 = json.loads((p1 / "pack.manifest.json").read_text(encoding="utf-8"))
    m1["craft_patterns"] = ["../outside.json"]
    (p1 / "pack.manifest.json").write_text(json.dumps(m1), encoding="utf-8")
    r1 = runner.invoke(app, ["pack", "validate", str(p1)])
    assert r1.exit_code == 2

    # 2. Absolute path
    p2 = _build_minimal_valid_open_core_pack(tmp_path / "t2")
    m2 = json.loads((p2 / "pack.manifest.json").read_text(encoding="utf-8"))
    m2["subjects"][0]["offline_pack_path"] = str((tmp_path / "abs.jsonl.gz").resolve())
    (p2 / "pack.manifest.json").write_text(json.dumps(m2), encoding="utf-8")
    r2 = runner.invoke(app, ["pack", "validate", str(p2)])
    assert r2.exit_code == 2

    # 3. Executable .py file inside pack
    p3 = _build_minimal_valid_open_core_pack(tmp_path / "t3")
    (p3 / "evil.py").write_text("print('pwn')\n", encoding="utf-8")
    m3 = json.loads((p3 / "pack.manifest.json").read_text(encoding="utf-8"))
    m3["craft_patterns"].append("evil.py")
    (p3 / "pack.manifest.json").write_text(json.dumps(m3), encoding="utf-8")
    r3 = runner.invoke(app, ["pack", "validate", str(p3)])
    assert r3.exit_code == 2

    # 4. Symlink target inside pack (real symlink if OS permits, else deterministic symlink check)
    p4 = _build_minimal_valid_open_core_pack(tmp_path / "t4")
    outside_target = tmp_path / "outside_secret.json"
    outside_target.write_text("{}", encoding="utf-8")
    link_path = p4 / "craft" / "linked.json"
    try:
        link_path.symlink_to(outside_target)
        with pytest.raises(PackPathError, match="Symlink"):
            validate_safe_relative_path("craft/linked.json", pack_dir=p4)
    except OSError:
        real_is_symlink = Path.is_symlink

        def _fake_is_symlink(self: Path) -> bool:
            if self.name == "sample_craft.json":
                return True
            return real_is_symlink(self)

        monkeypatch.setattr(Path, "is_symlink", _fake_is_symlink)
        with pytest.raises(PackPathError, match="Symlink"):
            validate_safe_relative_path("craft/sample_craft.json", pack_dir=p4)
        code, _ = run_pack_validate(p4)
        assert code == 2
        return
    m4 = json.loads((p4 / "pack.manifest.json").read_text(encoding="utf-8"))
    m4["craft_patterns"].append("craft/linked.json")
    (p4 / "pack.manifest.json").write_text(json.dumps(m4), encoding="utf-8")
    r4 = runner.invoke(app, ["pack", "validate", str(p4)])
    assert r4.exit_code == 2


def test_adversarial_sha256_license_xss_and_oem_leak_exit_2(tmp_path: Path) -> None:
    from deeptutor_cli.main import app

    runner = CliRunner()

    # 1. Tampered SHA-256
    p_sha = _build_minimal_valid_open_core_pack(tmp_path / "sha")
    sums = json.loads((p_sha / "SHA256SUMS.json").read_text(encoding="utf-8"))
    sums["files"]["LICENSE_PROVENANCE.json"] = "0" * 64
    (p_sha / "SHA256SUMS.json").write_text(json.dumps(sums), encoding="utf-8")
    assert runner.invoke(app, ["pack", "validate", str(p_sha)]).exit_code == 2

    # 2. Mismatched license in shard row (GPL-3.0 inside Apache-2.0 pack)
    p_lic = _build_minimal_valid_open_core_pack(tmp_path / "lic")
    shard = p_lic / "data" / "custom_calc.jsonl.gz"
    bad_rows = [
        {"kc_id": "custom_calc.u01.k01", "license": "Apache-2.0"},
        {"kc_id": "custom_calc.u01.k02", "license": "GPL-3.0"},
    ]
    shard.write_bytes(gzip.compress("".join(json.dumps(r) + "\n" for r in bad_rows).encode("utf-8"), mtime=0))
    sums_l = json.loads((p_lic / "SHA256SUMS.json").read_text(encoding="utf-8"))
    sums_l["files"]["data/custom_calc.jsonl.gz"] = _sha256(shard)
    (p_lic / "SHA256SUMS.json").write_text(json.dumps(sums_l), encoding="utf-8")
    assert runner.invoke(app, ["pack", "validate", str(p_lic)]).exit_code == 2

    # 3. 5-item cleanroom_declaration (must be 6!)
    p_clean = _build_minimal_valid_open_core_pack(tmp_path / "clean5")
    prov = json.loads((p_clean / "LICENSE_PROVENANCE.json").read_text(encoding="utf-8"))
    prov["cleanroom_declaration"] = prov["cleanroom_declaration"][:5]
    (p_clean / "LICENSE_PROVENANCE.json").write_text(json.dumps(prov), encoding="utf-8")
    sums_c = json.loads((p_clean / "SHA256SUMS.json").read_text(encoding="utf-8"))
    sums_c["files"]["LICENSE_PROVENANCE.json"] = _sha256(p_clean / "LICENSE_PROVENANCE.json")
    (p_clean / "SHA256SUMS.json").write_text(json.dumps(sums_c), encoding="utf-8")
    assert runner.invoke(app, ["pack", "validate", str(p_clean)]).exit_code == 2

    # 4. XSS payload in SVG inside shard
    p_xss = _build_minimal_valid_open_core_pack(tmp_path / "xss", with_xss=True)
    assert runner.invoke(app, ["pack", "validate", str(p_xss)]).exit_code == 2

    # 5. CN OEM leak inside open_core manifest
    p_leak = _build_minimal_valid_open_core_pack(tmp_path / "leak")
    m_leak = json.loads((p_leak / "pack.manifest.json").read_text(encoding="utf-8"))
    m_leak["description"] = "Derived from cn-stem-10-v2 banks/j_math"
    (p_leak / "pack.manifest.json").write_text(json.dumps(m_leak), encoding="utf-8")
    assert runner.invoke(app, ["pack", "validate", str(p_leak)]).exit_code == 2


def test_adversarial_cyclic_dag_and_craft_qg_fail_exit_3(tmp_path: Path) -> None:
    from deeptutor_cli.main import app

    runner = CliRunner()

    # 1. Cyclic bridge DAG -> exit 3
    p_cyc = _build_minimal_valid_open_core_pack(tmp_path / "cyc", with_cyclic_bridges=True)
    res_cyc = runner.invoke(app, ["pack", "validate", str(p_cyc), "--fast"])
    assert res_cyc.exit_code == 3, res_cyc.output

    # 2. Craft pattern step-1 answer spoiler -> exit 3
    p_craft = _build_minimal_valid_open_core_pack(tmp_path / "bad_craft", with_bad_qg_craft=True)
    res_craft = runner.invoke(
        app,
        ["pack", "validate", "--craft-only", str(p_craft / "craft" / "sample_craft.json")],
    )
    assert res_craft.exit_code == 3, res_craft.output

    # 3. Real failing QG seed (unbalanced KaTeX / forbidden internal leak in declarative bank) -> exit 3
    p_qg = tmp_path / "real_bad_qg_pack"
    (p_qg / "subjects" / "bad_sub" / "units").mkdir(parents=True)
    (p_qg / "banks" / "bad_sub").mkdir(parents=True)
    (p_qg / "subjects" / "bad_sub" / "curriculum_plan.json").write_text(
        json.dumps(
            {
                "schema_version": "curriculum_plan_v1",
                "subject_id": "bad_sub",
                "discipline_family": "math",
                "grade_band": "junior_high",
                "units": [
                    {
                        "unit_id": "bad_sub.u01",
                        "module_id": "bad_sub.m1",
                        "order": 1,
                        "name_zh": "测试单元",
                        "topics": [
                            {
                                "topic_id": "bad_sub.u01.t01",
                                "unit_id": "bad_sub.u01",
                                "title_zh": "测试主题",
                                "sub_kc_ids": ["bad_sub.u01.t01.s1"],
                            }
                        ],
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (p_qg / "subjects" / "bad_sub" / "units" / "u01.json").write_text(
        json.dumps(
            [
                {
                    "sub_kc_id": "bad_sub.u01.t01.s1",
                    "subject_id": "bad_sub",
                    "unit_id": "bad_sub.u01",
                    "topic_id": "bad_sub.u01.t01",
                    "name_zh": "坏题目示例",
                    "kp_type": "concept",
                    "tier": "A",
                    "est_minutes": 5,
                    "difficulty_tier": 2,
                    "misconception_codes": ["formula_misapplied"],
                    "verifier_binding": {"plugin": "math_school", "checker": "check_linear_solve"},
                }
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (p_qg / "banks" / "bad_sub" / "u01.json").write_text(
        json.dumps(
            {
                "schema_version": "bank_v1",
                "subject_id": "bad_sub",
                "unit_id": "bad_sub.u01",
                "specs": [
                    {
                        "sub_kc_id": "bad_sub.u01.t01.s1",
                        "stem_zh": "Unbalanced $x + 1 and TODO leak",
                        "final_answer": "1",
                        "final_options": [
                            {"text": "1", "is_correct": True},
                            {"text": "2", "is_correct": False, "misconception_code": "formula_misapplied"},
                            {"text": "3", "is_correct": False, "misconception_code": "sign_inversion"},
                            {"text": "4", "is_correct": False, "misconception_code": "coefficient_dropped"},
                        ],
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (p_qg / "pack.manifest.json").write_text(
        json.dumps(
            {
                "schema_version": "lucern.curriculum_pack.v1",
                "pack_id": "real-bad-qg-v1",
                "pack_version": "0.1.0",
                "title": "Bad QG Pack",
                "distribution_tier": "custom_pack",
                "license_spdx": "Apache-2.0",
                "subjects_root": "subjects",
                "banks_root": "banks",
                "subjects": [
                    {
                        "subject_id": "bad_sub",
                        "grade_band": "junior_high",
                        "curriculum_plan_path": "subjects/bad_sub/curriculum_plan.json",
                        "bank_dir": "banks/bad_sub",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    res_qg = runner.invoke(app, ["pack", "validate", str(p_qg), "--seeds", "2"])
    assert res_qg.exit_code == 3, res_qg.output
