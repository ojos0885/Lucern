"""Tests for sync_cloud_assets CLI, _sanitize_diagram_svg W3C xmlns exemption, and offline_tutor_store 5 lazy readers."""

from __future__ import annotations

import ast
import gzip
import json
from pathlib import Path
import sys

import pytest

from deeptutor.learning.atlas import offline_tutor_store as store
from deeptutor.services.llm.model_tier import load_model_hub_capabilities
from deeptutor.services.practice.step_scaffold_runtime import _sanitize_diagram_svg

_REPO_ROOT = Path(__file__).resolve().parents[3]
_SCRIPTS_DIR = _REPO_ROOT / "dt-src" / "scripts"
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import sync_cloud_assets  # noqa: E402


def test_sync_cloud_assets_check_idempotent_and_cli_exit_codes(tmp_path: Path) -> None:
    # 1. Real repository --check passes twice with exit 0 (idempotent)
    assert sync_cloud_assets.main(["--repo-root", str(_REPO_ROOT), "--tier", "1,2", "--check"]) == 0
    assert sync_cloud_assets.main(["--repo-root", str(_REPO_ROOT), "--tier", "1,2", "--check"]) == 0

    # 2. Explicit missing --source-root returns exit code 2 even with --check
    missing_src = tmp_path / "nonexistent_gpu_runs"
    assert (
        sync_cloud_assets.main(
            ["--repo-root", str(_REPO_ROOT), "--source-root", str(missing_src), "--check"]
        )
        == 2
    )

    # 3. Tier 3 is refused (exit 6)
    assert sync_cloud_assets.main(["--repo-root", str(_REPO_ROOT), "--tier", "3"]) == 6

    # 4. KaTeX repair + strict Exit 5 gate & License Exit 4 gate on synthetic repo
    fake_repo = tmp_path / "repo"
    packs = fake_repo / "dt-src" / "deeptutor" / "learning" / "atlas" / "offline_packs"
    (packs / "source_slices").mkdir(parents=True)
    (packs / "variants").mkdir(parents=True)

    # Write corrupt gzip shard with spaced inline math and check Exit 5
    bad_shard = packs / "variants" / "h_math_part01.jsonl.gz"
    bad_row = {"sub_kc_id": "h_math.u01.t01.s1", "subject_id": "h_math", "stem": "Compute $ x + 1 $."}
    bad_shard.write_bytes(gzip.compress((json.dumps(bad_row) + "\n").encode("utf-8"), mtime=0))
    merkle, total_bytes, total_recs = sync_cloud_assets._directory_merkle_sha256(packs / "variants")
    manifest = {
        "schema_version": 1,
        "generated_at_utc": "2026-12-05T00:00:00Z",
        "repo_baseline_head": "06b974ef",
        "entries": [
            {
                "asset_id": "s2c_3b_variants",
                "tier": 2,
                "wave": "Stage 2C-3B",
                "target_relpath": "dt-src/deeptutor/learning/atlas/offline_packs/variants/",
                "forge_relpath": "x",
                "file_sha256": merkle,
                "envelope_sha256": None,
                "feature_schema_hash": None,
                "size_bytes": total_bytes,
                "record_count": total_recs,
                "license": "Apache-2.0",
                "attribution_isolated": False,
                "status": "hydrated",
            }
        ],
    }
    (packs / "asset_sync_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    assert sync_cloud_assets.main(["--repo-root", str(fake_repo), "--tier", "2", "--check"]) == 5

    # License firewall Exit 4 on GPL
    manifest["entries"][0]["license"] = "GPL-3.0"
    (packs / "asset_sync_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    assert sync_cloud_assets.main(["--repo-root", str(fake_repo), "--tier", "2", "--check"]) == 4


def test_katex_hydration_repair_fixes_control_chars_and_spaced_math() -> None:
    broken = "依据$a=0$且$b\neq 0$，将 $3\\text{` mol}$ 和 $ x + 1 $ 代入。"
    repaired = sync_cloud_assets.repair_katex_text(broken)
    assert r"\neq" in repaired
    assert "`" not in repaired
    assert "$x + 1$" in repaired
    assert sync_cloud_assets.find_spaced_inline_math(repaired) == []


def test_sanitize_diagram_svg_exempts_w3c_xmlns_and_blocks_xss() -> None:
    valid_svgs = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 180">'
        '<circle cx="160" cy="90" r="40" fill="none" stroke="currentColor"/></svg>',
        '<svg xmlns="https://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="0 0 100 100">'
        '<line x1="0" y1="0" x2="100" y2="100" stroke="#1e4e79"/></svg>',
        "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 60 60'><rect width='20' height='20'/></svg>",
    )
    for svg in valid_svgs:
        assert _sanitize_diagram_svg(svg) == svg

    malicious_svgs = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><script>alert(1)</script></svg>',
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><foreignObject><div>x</div></foreignObject></svg>',
        '<svg xmlns="http://www.w3.org/2000/svg" onload="alert(1)" viewBox="0 0 100 100"><circle r="5"/></svg>',
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><a href="javascript:alert(1)"><text>x</text></a></svg>',
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><a href="vbscript:msgbox(1)"><text>x</text></a></svg>',
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><use href="data:image/svg+xml;base64,PHN2Zz4="/></svg>',
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><image href="https://evil.example/a.png"/></svg>',
        '<svg xmlns="https://evil.example/2000/svg" viewBox="0 0 100 100"><circle r="5"/></svg>',
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><rect><set attributeName="xlink:href" to="x"/></rect></svg>',
    )
    for bad in malicious_svgs:
        assert _sanitize_diagram_svg(bad) == "", f"Malicious SVG was not rejected: {bad!r}"


def test_offline_tutor_store_5_lazy_readers_and_param_substitution(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 0. Assert offline_tutor_store remains 100% pure stdlib
    src_text = Path(store.__file__).read_text(encoding="utf-8")
    tree = ast.parse(src_text)
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    assert imported <= {"__future__", "functools", "gzip", "json", "pathlib", "re", "typing"}

    # 1. Real hydrated source_slices & variants
    store.clear_caches()
    slices = store.get_source_slice_refs("j_math.u01.t01.s1")
    assert len(slices) >= 1
    assert all("fulltext" not in s and "chapter_text" not in s for s in slices)

    variants = store.get_variant_specs("h_math.u01.t01.s1")
    assert len(variants) >= 1

    # 2. Hydrated 2D-A1 diagrams_v2, 2D-A3 whiteboard_frames & Track 1 kaoyan_packs return real packs
    diag_real = store.get_diagram_v2("h_math.u02.t08.s1")
    assert diag_real is not None and "<svg" in diag_real["rendered_svg"].lower()
    wb_real = store.get_whiteboard_frames("h_math.u01.t01.s1")
    assert wb_real is not None and len(wb_real.get("frames") or []) >= 1
    ky_real = store.get_kaoyan_bilingual("u_calc.u01.t01.s1")
    assert len(ky_real) >= 1 and isinstance(ky_real[0], dict)

    # 3. Synthetic multi-part shards + diagrams_v2 {param_key} & sample_params_0 substitution
    packs_tmp = tmp_path / "offline_packs"
    for d in ("source_slices", "variants", "diagrams_v2", "whiteboard_frames", "kaoyan_packs"):
        (packs_tmp / d).mkdir(parents=True)

    (packs_tmp / "variants" / "h_math_part01.jsonl.gz").write_bytes(
        gzip.compress((json.dumps({"sub_kc_id": "h_math.u01.t01.s1", "v": 1}) + "\n").encode("utf-8"))
    )
    (packs_tmp / "variants" / "h_math_part02.jsonl.gz").write_bytes(
        gzip.compress((json.dumps({"sub_kc_id": "h_math.u01.t01.s2", "v": 2}) + "\n").encode("utf-8"))
    )
    (packs_tmp / "diagrams_v2" / "j_math.jsonl.gz").write_bytes(
        gzip.compress(
            (
                json.dumps(
                    {
                        "sub_kc_id": "j_math.u06.t04.s2",
                        "svg_template": '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><text x="10" y="20">{angle_a} deg</text></svg>',
                        "sample_params_0": {"angle_a": 60},
                    }
                )
                + "\n"
            ).encode("utf-8")
        )
    )
    (packs_tmp / "whiteboard_frames" / "u_calc.jsonl.gz").write_bytes(
        gzip.compress(
            (json.dumps({"sub_kc_id": "u_calc.u01.t01.s1", "frames": [{"id": "f1"}]}) + "\n").encode("utf-8")
        )
    )
    (packs_tmp / "kaoyan_packs" / "u_calc.jsonl.gz").write_bytes(
        gzip.compress((json.dumps({"sub_kc_id": "u_calc.u01.t01.s1", "bilingual": True}) + "\n").encode("utf-8"))
    )

    monkeypatch.setattr(store, "_PACKS_ROOT", packs_tmp)
    store.clear_caches()
    try:
        assert store.get_variant_specs("h_math.u01.t01.s2") == [{"sub_kc_id": "h_math.u01.t01.s2", "v": 2}]
        diag_fallback = store.get_diagram_v2("j_math.u06.t04.s2", require_visual_quality=False)
        assert diag_fallback is not None
        assert "60 deg" in diag_fallback["rendered_svg"]
        assert "{" not in diag_fallback["rendered_svg"]

        diag_override = store.get_diagram_v2("j_math.u06.t04.s2", params={"angle_a": 45}, require_visual_quality=False)
        assert diag_override is not None
        assert "45 deg" in diag_override["rendered_svg"]

        with pytest.raises(ValueError, match="Unresolved"):
            store.instantiate_diagram_v2_svg('<svg><text>{missing_param}</text></svg>')

        wb = store.get_whiteboard_frames("u_calc.u01.t01.s1")
        assert wb is not None and len(wb["frames"]) == 1
        ky = store.get_kaoyan_bilingual("u_calc.u01.t01.s1")
        assert len(ky) == 1 and ky[0]["bilingual"] is True
    finally:
        store.clear_caches()


def test_model_hub_capabilities_loads_verified_non_none() -> None:
    hub = load_model_hub_capabilities()
    assert hub is not None
    assert hub["schema_version"] == "lucern.model_hub_capabilities.v3"
    assert "lucern-tutor-4b-v1" in hub["models"]
    assert "lucern-tutor-8b-lora" in hub["models"]
    assert "lucern-tutor-14b-v1" in hub["models"]
    assert "lucern-vl-8b-v1" in hub["models"]
    assert hub["models"]["lucern-vl-8b-v2"]["status"] == "FAILED"
    assert hub["models"]["lucern-vl-8b-v2"]["release"] == "UNVERIFIED"
