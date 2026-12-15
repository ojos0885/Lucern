"""Regression gate ensuring desktop FastAPI startup stays lean for 8 GB laptops.

Heavy scientific and PDF libraries (sympy, numpy, scipy, matplotlib, pypdfium2,
fitz, torch, cv2, PIL, lxml) MUST remain lazily imported on demand rather than
pulled in eagerly during FastAPI application import.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys

_FORBIDDEN_AT_STARTUP: tuple[str, ...] = (
    "sympy",
    "numpy",
    "scipy",
    "matplotlib",
    "pypdfium2",
    "fitz",
    "torch",
    "cv2",
    "PIL",
    "lxml",
)


def test_desktop_fastapi_startup_does_not_eagerly_import_heavy_libs(
    tmp_path: Path,
) -> None:
    dt_src = Path(__file__).resolve().parents[2]
    home = tmp_path / "home"
    home.mkdir(parents=True, exist_ok=True)

    env = {
        **os.environ,
        "DEEPTUTOR_HOME": str(home),
        "DEEPTUTOR_DESKTOP_LAZY_ROUTERS": "1",
        "PYTHONNOUSERSITE": "1",
        "PYTHONUTF8": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONPATH": str(dt_src),
    }

    init_proc = subprocess.run(
        [sys.executable, "-m", "deeptutor.api.desktop_server", "--initialize"],
        cwd=str(dt_src),
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert init_proc.returncode == 0, f"desktop_server --initialize failed: {init_proc.stderr}"

    probe_code = (
        "import json, sys; "
        "import deeptutor.api.main; "
        f"forbidden = {_FORBIDDEN_AT_STARTUP!r}; "
        "loaded = [m for m in forbidden if m in sys.modules]; "
        "print(json.dumps({'loaded': loaded}))"
    )
    probe_proc = subprocess.run(
        [sys.executable, "-c", probe_code],
        cwd=str(dt_src),
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert probe_proc.returncode == 0, f"FastAPI import probe failed: {probe_proc.stderr}"
    lines = [line.strip() for line in probe_proc.stdout.splitlines() if line.strip()]
    payload = json.loads(lines[-1])
    assert payload["loaded"] == [], (
        f"Heavy libraries were eagerly imported during FastAPI startup: {payload['loaded']}. "
        "Keep them lazily imported inside handlers/workers to protect 8 GB laptop cold-start memory."
    )
