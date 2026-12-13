"""Pytest L1 Regression Gate for Lucern v1.1 Wave 5 Batch G7 Track T3."""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys

_REPO_ROOT = Path(__file__).resolve().parents[3]
_DT_SRC = _REPO_ROOT / "dt-src"
_AUDIT_SCRIPT = _DT_SRC / "scripts" / "audit_geom_scenes_l1.py"


def test_v1_1_g7_l1_site_wide_gate_strict_json() -> None:
    env = dict(os.environ)
    existing_pp = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = str(_DT_SRC) if not existing_pp else f"{_DT_SRC}{os.pathsep}{existing_pp}"
    env["PYTHONIOENCODING"] = "utf-8"

    proc = subprocess.run(
        [sys.executable, "-B", str(_AUDIT_SCRIPT), "--strict", "--json"],
        cwd=str(_REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"L1 gate failed (rc={proc.returncode}):\n{proc.stdout}\n{proc.stderr}"

    report = json.loads(proc.stdout)
    assert report["ok"] is True, f"L1 gate reported errors: {report.get('errors')}"
    assert report["strict"] is True

    # 1. scenes_v1
    assert report["scenes_v1_count"] >= 311
    assert report["scenes_v1_failures"] == 0

    # 2. 35 motherboards
    assert report["motherboard_count"] == 35
    assert report["motherboard_failures"] == 0

    # 3. diagrams_v2 & domestic zero double-gap
    assert report["diagrams_v2_count"] >= 1137
    assert report["diagrams_v2_quarantined"] == 0
    assert report["diagrams_v2_forge_fallbacks"] == 0
    assert report["diagrams_v2_semantic_mismatches"] == 0
    assert report["domestic_kc_count"] == 3992
    assert report["domestic_double_gaps"] == 0

    # 4. uncalibrated international_bilingual packs retired (0 SVGs, 0 failures)
    assert report["intl_svg_count"] == 0
    assert report["intl_svg_failures"] == 0
    assert report["intl_cjk_hits"] == 0
    assert report["intl_semantic_mismatches"] == 0

    # Fast execution (< 5s target; generous 10s CI ceiling in pytest)
    assert report["elapsed_sec"] < 10.0, f"L1 gate too slow: {report['elapsed_sec']}s"
