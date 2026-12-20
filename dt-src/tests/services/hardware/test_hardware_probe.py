from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import threading
from types import SimpleNamespace

import pytest

from deeptutor.services.hardware import probe


def test_gpu_parser_preserves_unknown_zero_and_per_device_capacity():
    rows = probe.parse_nvidia_output(
        "0, NVIDIA GeForce RTX 4060 Laptop GPU, 8188, 0, 610.62\n1, NVIDIA RTX 6000, N/A, N/A, 610.62\n2, NVIDIA Grace unknown UMA, 24000, 20000, N/A\n"
    )
    assert rows[0]["available_bytes"] == 0
    assert rows[0]["total_bytes"] == 8188 * probe.MIB
    assert rows[1]["total_bytes"] is None
    assert rows[1]["available_bytes"] is None
    assert rows[2]["memory_kind"] == "unknown"
    assert rows[2]["driver_version"] is None
    assert probe.parse_nvidia_output("bad log\n") == []


def test_invalid_available_gpu_count_is_unknown():
    result = probe.parse_nvidia_output("0, RTX 4060, 8192, 9000, 610.62")
    assert result[0]["available_bytes"] is None


def test_subprocess_is_bounded_noninteractive_and_no_shell(monkeypatch):
    observed = {}

    def run(argv, **kwargs):
        observed.update(kwargs)
        return SimpleNamespace(stdout="[]")

    monkeypatch.setattr(probe.subprocess, "run", run)
    assert probe._run(["fixed-probe", "--read"], timeout=3) == "[]"
    assert observed["timeout"] == 3
    assert observed["shell"] is False
    assert observed["stdin"] == subprocess.DEVNULL
    assert observed["check"] is True


def test_cache_single_flight_and_returns_independent_values(monkeypatch, tmp_path):
    probe._cache.clear()
    entered = threading.Event()
    release = threading.Event()
    calls = []

    def observe(home):
        calls.append(home)
        entered.set()
        assert release.wait(2)
        return {"warnings": [], "memory": {"total_bytes": 16 * probe.GIB}}

    monkeypatch.setattr(probe, "observe_hardware", observe)
    with ThreadPoolExecutor(2) as executor:
        first = executor.submit(probe.get_hardware_report, tmp_path)
        assert entered.wait(2)
        second = executor.submit(probe.get_hardware_report, tmp_path)
        release.set()
        a, b = first.result(), second.result()
    assert len(calls) == 1
    assert a["cache"]["hit"] is False
    assert b["cache"]["hit"] is True
    a["memory"]["total_bytes"] = 0
    assert probe.get_hardware_report(tmp_path)["memory"]["total_bytes"] == 16 * probe.GIB
    probe._cache.clear()


def test_explicit_refresh_has_a_short_floor_and_normal_cache_expires(monkeypatch, tmp_path):
    probe._cache.clear()
    clock = [100.0]
    calls = []
    monkeypatch.setattr(probe.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(
        probe, "observe_hardware", lambda home: calls.append(home) or {"warnings": []}
    )
    probe.get_hardware_report(tmp_path)
    clock[0] += 2
    assert probe.get_hardware_report(tmp_path, refresh=True)["cache"]["hit"] is True
    clock[0] += 4
    assert probe.get_hardware_report(tmp_path, refresh=True)["cache"]["hit"] is False
    clock[0] += 59
    assert probe.get_hardware_report(tmp_path)["cache"]["hit"] is True
    clock[0] += 2
    assert probe.get_hardware_report(tmp_path)["cache"]["hit"] is False
    assert len(calls) == 3
    probe._cache.clear()


def test_missing_driver_and_cim_are_partial_without_faking_memory(monkeypatch, tmp_path):
    import psutil

    monkeypatch.setattr(probe.platform, "system", lambda: "Windows")
    monkeypatch.setattr(probe, "_windows_installed_memory", lambda: None)
    monkeypatch.setattr(probe, "_windows_dxgi_gpus", lambda: [])
    monkeypatch.setattr(probe.shutil, "which", lambda name: None)
    monkeypatch.setattr(psutil, "virtual_memory", lambda: (_ for _ in ()).throw(OSError("denied")))
    result = probe.observe_hardware(tmp_path)
    assert result["status"] == "partial"
    assert result["memory"]["installed_bytes"] is None
    assert result["memory"]["available_bytes"] is None
    assert result["memory"]["capacity_basis"] == "unknown"
    assert result["gpus"] == []
    assert result["privacy"]["network_used"] is False
    assert not any("denied" in str(v) for v in result.values())


def test_windows_probe_uses_no_inventory_shell(monkeypatch, tmp_path):
    executables = []
    monkeypatch.setattr(probe.platform, "system", lambda: "Windows")
    monkeypatch.setattr(probe, "_windows_installed_memory", lambda: 16 * probe.GIB)
    monkeypatch.setattr(probe, "_windows_dxgi_gpus", lambda: [])
    monkeypatch.setattr(probe.shutil, "which", lambda name: executables.append(name) or None)
    report = probe.observe_hardware(tmp_path)
    assert executables == ["nvidia-smi"]
    assert report["gpus"] == []
    assert report["memory"]["installed_bytes"] == 16 * probe.GIB


def test_subprocess_timeout_becomes_unknown_observation(monkeypatch, tmp_path):
    monkeypatch.setattr(probe.platform, "system", lambda: "Windows")
    monkeypatch.setattr(probe, "_windows_installed_memory", lambda: 16 * probe.GIB)
    monkeypatch.setattr(probe, "_windows_dxgi_gpus", lambda: [])
    monkeypatch.setattr(probe.shutil, "which", lambda name: name)

    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired("redacted", 1)

    monkeypatch.setattr(probe, "_run", timeout)
    result = probe.observe_hardware(tmp_path)
    assert result["memory"]["installed_bytes"] == 16 * probe.GIB
    assert result["gpus"] == []
    assert {w["code"] for w in result["warnings"]} >= {
        "gpu_probe_unavailable",
    }


@pytest.mark.parametrize(("flags", "expected"), [("sse avx2 bmi2", True), ("avx avx512", False)])
def test_linux_feature_probe_matches_whole_flags(monkeypatch, flags, expected):
    import sys

    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(Path, "read_text", lambda *args, **kwargs: f"flags : {flags}\n")
    assert probe._posix_has_avx2() is expected
