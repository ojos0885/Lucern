"""Lab recovery must respect the memory guard and the actual desktop layout."""

from pathlib import Path

import pytest

from deeptutor.runtime import resource_guard
from deeptutor.services.lab import verifier


def test_runtime_status_rechecks_pressure_without_bypassing_hysteresis(monkeypatch):
    now = 0.0
    gib = 1024**3
    ample = resource_guard.HostMemorySample(16 * gib, 9 * gib, 9 * gib, None, 100, None, None)
    guard = resource_guard.ResourceGuard(clock=lambda: now, sampler=lambda _: ample)
    monkeypatch.setattr(resource_guard, "get_resource_guard", lambda: guard)
    guard.trigger_external_pressure("CRITICAL")
    assert verifier.get_lab_runtime_status()["pressure_level"] == "CRITICAL"
    now = 24.9
    assert verifier.get_lab_runtime_status()["pressure_level"] == "CRITICAL"
    now = 26
    assert verifier.get_lab_runtime_status()["pressure_level"] == "PRESSURE"
    now = 27
    assert verifier.get_lab_runtime_status()["pressure_level"] == "PRESSURE"
    now = 53
    assert verifier.get_lab_runtime_status()["pressure_level"] == "NORMAL"
    guard.on_power_suspend()
    now = 140
    assert verifier.get_lab_runtime_status()["pressure_level"] == "SUSPENDED"


@pytest.mark.parametrize("layout", ["dt-src", "runtime/core"])
def test_distribution_hint_needs_manifest_runtime_and_wasm(tmp_path: Path, layout, monkeypatch):
    src = tmp_path / layout / "deeptutor/services/lab/verifier.py"
    monkeypatch.setattr(verifier, "__file__", str(src))
    root = tmp_path / ("dt-src" if layout == "dt-src" else "runtime")
    dist = root / "web/public/pyodide"
    dist.mkdir(parents=True)
    assert not verifier.get_lab_runtime_status()["local_pyodide_hint"]
    (dist / "pyodide-lock.json").touch()
    assert not verifier.get_lab_runtime_status()["local_pyodide_hint"]
    (dist / "pyodide.js").touch()
    (dist / "pyodide.asm.wasm").touch()
    assert verifier.get_lab_runtime_status()["local_pyodide_hint"]
