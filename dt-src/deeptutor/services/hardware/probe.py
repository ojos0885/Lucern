"""Bounded, read-only device observation. No model imports, network or writes."""

from __future__ import annotations

from copy import deepcopy
import csv
from datetime import datetime, timezone
from importlib import metadata
import io
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import threading
import time
from typing import Any

from deeptutor.utils.subprocess_env import build_sanitized_env

GIB = 1024**3
MIB = 1024**2
CACHE_SECONDS = 60
REFRESH_MIN_SECONDS = 5
_cache: dict[str, tuple[float, dict[str, Any]]] = {}
_cache_lock = threading.Lock()

def _positive_int(value: Any, *, allow_zero: bool = False) -> int | None:
    try:
        parsed = int(value)
        return parsed if parsed >= (0 if allow_zero else 1) else None
    except (TypeError, ValueError, OverflowError):
        return None


def _text(value: Any) -> str | None:
    if value is None:
        return None
    return re.sub(r"[\x00-\x1f\x7f]", "", str(value)).strip()[:160] or None


def _run(argv: list[str], *, timeout: float) -> str:
    result = subprocess.run(
        argv,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=True,
        shell=False,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        env=build_sanitized_env(),
    )
    if len(result.stdout) > 128_000:
        raise ValueError("Probe output exceeds bound")
    return result.stdout


def parse_nvidia_output(output: str) -> list[dict[str, Any]]:
    """NVML framebuffer memory is kept per device; no aggregation or UMA guess."""
    devices = []
    for row in csv.reader(io.StringIO(output)):
        if len(row) != 5 or len(devices) >= 32:
            continue
        index, name, total, free, driver = (part.strip() for part in row)
        total_mib = _positive_int(total)
        free_mib = _positive_int(free, allow_zero=True)
        # These product families expose local framebuffer memory. Unknown/UMA
        # NVIDIA devices remain inventoried but cannot qualify a discrete tier.
        discrete = bool(
            re.search(r"\b(RTX|GTX|Quadro|Tesla|TITAN|[AHV]100|A[246]000|L[24]0?S?)\b", name, re.I)
        )
        devices.append(
            {
                "index": _positive_int(index, allow_zero=True),
                "name": _text(name),
                "vendor": "NVIDIA",
                "memory_kind": "dedicated" if discrete else "unknown",
                "total_bytes": total_mib * MIB if total_mib is not None else None,
                "available_bytes": (
                    free_mib * MIB
                    if total_mib is not None and free_mib is not None and free_mib <= total_mib
                    else None
                ),
                "shared_bytes": None,
                "driver_version": _text(driver) if driver not in ("N/A", "[N/A]") else None,
                "source": "nvidia-smi_framebuffer",
                "capacity_basis": "reported_dedicated_framebuffer"
                if discrete
                else "unclassified_framebuffer",
                "backend": "cuda" if discrete else "unknown",
            }
        )
    return devices


def _package_version(name: str) -> str | None:
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return None


def _windows_installed_memory() -> int | None:
    """SMBIOS installed capacity without a slow WMI startup or registry read."""
    try:
        import ctypes

        kib = ctypes.c_ulonglong()
        function = ctypes.WinDLL("kernel32", use_last_error=True).GetPhysicallyInstalledSystemMemory
        function.argtypes = [ctypes.POINTER(ctypes.c_ulonglong)]
        function.restype = ctypes.c_int
        return int(kib.value) * 1024 if function(ctypes.byref(kib)) and kib.value else None
    except (AttributeError, OSError):
        return None


def _windows_has_avx2() -> bool | None:
    """Check AVX2 support via kernel32.IsProcessorFeaturePresent(40) without spawning subprocesses."""
    if os.name != "nt":
        return None
    try:
        import ctypes
        from ctypes import wintypes as wt

        fn = ctypes.WinDLL("kernel32", use_last_error=True).IsProcessorFeaturePresent
        fn.argtypes = [wt.DWORD]
        fn.restype = wt.BOOL
        return bool(fn(40))
    except (AttributeError, OSError):
        return None


def _posix_has_avx2() -> bool | None:
    try:
        if sys.platform.startswith("linux"):
            cpuinfo = Path("/proc/cpuinfo").read_text(encoding="utf-8", errors="ignore")
            for line in cpuinfo.splitlines():
                if line.lower().startswith("flags"):
                    return "avx2" in line.lower().split()
        elif sys.platform == "darwin":
            arch = (platform.machine() or "").strip().lower()
            if arch in {"arm64", "aarch64"}:
                return False
            import ctypes

            libc = ctypes.CDLL("libc.dylib")
            sysctlbyname = libc.sysctlbyname
            sysctlbyname.argtypes = [
                ctypes.c_char_p,
                ctypes.c_void_p,
                ctypes.POINTER(ctypes.c_size_t),
                ctypes.c_void_p,
                ctypes.c_size_t,
            ]
            sysctlbyname.restype = ctypes.c_int
            val = ctypes.c_int(0)
            size = ctypes.c_size_t(ctypes.sizeof(val))
            if sysctlbyname(b"hw.optional.avx2_0", ctypes.byref(val), ctypes.byref(size), None, 0) == 0:
                return bool(val.value)
    except Exception:  # noqa: BLE001
        pass
    return None


def _windows_dxgi_gpus() -> list[dict[str, Any]]:
    """Fast (< 5ms) Windows DXGI adapter enumeration for NVIDIA, AMD, and Intel GPUs."""
    if os.name != "nt":
        return []
    try:
        import ctypes
        from ctypes import wintypes as wt

        class _GUID(ctypes.Structure):
            _fields_ = [
                ("Data1", wt.DWORD),
                ("Data2", wt.WORD),
                ("Data3", wt.WORD),
                ("Data4", ctypes.c_ubyte * 8),
            ]

        class _LUID(ctypes.Structure):
            _fields_ = [("LowPart", wt.LONG), ("HighPart", wt.LONG)]

        class _DXGI_ADAPTER_DESC1(ctypes.Structure):
            _fields_ = [
                ("Description", ctypes.c_wchar * 128),
                ("VendorId", wt.UINT),
                ("DeviceId", wt.UINT),
                ("SubSysId", wt.UINT),
                ("Revision", wt.UINT),
                ("DedicatedVideoMemory", ctypes.c_size_t),
                ("DedicatedSystemMemory", ctypes.c_size_t),
                ("SharedSystemMemory", ctypes.c_size_t),
                ("AdapterLuid", _LUID),
                ("Flags", wt.UINT),
            ]

        dxgi = ctypes.WinDLL("dxgi", use_last_error=True)
        create_factory = dxgi.CreateDXGIFactory1
        create_factory.argtypes = [ctypes.POINTER(_GUID), ctypes.POINTER(ctypes.c_void_p)]
        create_factory.restype = ctypes.c_int32

        iid_factory1 = _GUID(
            0x770AAE78,
            0xF26F,
            0x4DBA,
            (ctypes.c_ubyte * 8)(0xA8, 0x29, 0x25, 0x3C, 0x83, 0xD1, 0xB3, 0x87),
        )
        factory = ctypes.c_void_p()
        if create_factory(ctypes.byref(iid_factory1), ctypes.byref(factory)) != 0 or not factory:
            return []

        devices: list[dict[str, Any]] = []
        vtbl = ctypes.cast(
            ctypes.cast(factory, ctypes.POINTER(ctypes.c_void_p))[0],
            ctypes.POINTER(ctypes.c_void_p),
        )
        enum_adapters1 = ctypes.WINFUNCTYPE(
            ctypes.c_int32, ctypes.c_void_p, wt.UINT, ctypes.POINTER(ctypes.c_void_p)
        )(vtbl[12])
        release_factory = ctypes.WINFUNCTYPE(wt.ULONG, ctypes.c_void_p)(vtbl[2])

        vendor_map = {0x10DE: "NVIDIA", 0x1002: "AMD", 0x8086: "Intel"}
        try:
            for idx in range(32):
                adapter = ctypes.c_void_p()
                if enum_adapters1(factory, idx, ctypes.byref(adapter)) != 0 or not adapter:
                    break
                avtbl = ctypes.cast(
                    ctypes.cast(adapter, ctypes.POINTER(ctypes.c_void_p))[0],
                    ctypes.POINTER(ctypes.c_void_p),
                )
                get_desc1 = ctypes.WINFUNCTYPE(
                    ctypes.c_int32, ctypes.c_void_p, ctypes.POINTER(_DXGI_ADAPTER_DESC1)
                )(avtbl[10])
                release_adapter = ctypes.WINFUNCTYPE(wt.ULONG, ctypes.c_void_p)(avtbl[2])
                try:
                    desc = _DXGI_ADAPTER_DESC1()
                    if get_desc1(adapter, ctypes.byref(desc)) != 0:
                        continue
                    # Skip DXGI_ADAPTER_FLAG_SOFTWARE (e.g. Microsoft Basic Render Driver)
                    if desc.Flags & 2:
                        continue
                    vendor = vendor_map.get(int(desc.VendorId), f"0x{int(desc.VendorId):04X}")
                    ded_bytes = int(desc.DedicatedVideoMemory)
                    shared_bytes = int(desc.SharedSystemMemory)
                    discrete = ded_bytes >= 512 * MIB
                    devices.append(
                        {
                            "index": len(devices),
                            "name": _text(desc.Description),
                            "vendor": vendor,
                            "vendor_id": f"0x{int(desc.VendorId):04x}",
                            "memory_kind": "dedicated" if discrete else "shared",
                            "total_bytes": ded_bytes if ded_bytes > 0 else None,
                            "available_bytes": None,
                            "shared_bytes": shared_bytes if shared_bytes > 0 else None,
                            "driver_version": None,
                            "source": "windows_dxgi",
                            "capacity_basis": (
                                "reported_dedicated_framebuffer"
                                if discrete
                                else "shared_system_memory"
                            ),
                            "backend": (
                                "cuda"
                                if (vendor == "NVIDIA" and discrete)
                                else ("vulkan" if discrete else "vulkan")
                            ),
                        }
                    )
                finally:
                    release_adapter(adapter)
        finally:
            release_factory(factory)
        return devices
    except (AttributeError, OSError, ValueError):
        return []


def observe_hardware(runtime_home: Path) -> dict[str, Any]:
    warnings: list[dict[str, str]] = []
    system = platform.system()
    cpu: dict[str, Any] = {
        "name": _text(platform.processor()),
        "architecture": _text(platform.machine()),
        "logical_cores": os.cpu_count(),
        "physical_cores": None,
        "avx2": _windows_has_avx2() if system == "Windows" else _posix_has_avx2(),
    }
    memory: dict[str, Any] = {
        "installed_bytes": None,
        "total_bytes": None,
        "available_bytes": None,
        "capacity_basis": "unknown",
        "source": "unknown",
    }
    power: dict[str, Any] = {"on_battery": None, "percent": None, "source": "unknown"}
    try:
        import psutil

        vm = psutil.virtual_memory()
        memory.update(total_bytes=int(vm.total), available_bytes=int(vm.available), source="psutil")
        cpu["physical_cores"] = psutil.cpu_count(logical=False)
        battery = psutil.sensors_battery()
        if battery is not None:
            power = {
                "on_battery": not battery.power_plugged,
                "percent": battery.percent,
                "source": "psutil",
            }
        else:
            power["source"] = "battery_not_reported"
    except Exception:  # noqa: BLE001 - platform-specific psutil permission errors
        warnings.append({"code": "memory_probe_unavailable"})

    if system == "Windows":
        memory["installed_bytes"] = _windows_installed_memory()
    memory["capacity_basis"] = (
        "installed_physical"
        if memory["installed_bytes"]
        else "os_reported_total"
        if memory["total_bytes"] is not None
        else "unknown"
    )

    gpus: list[dict[str, Any]] = []
    nvidia_gpus: list[dict[str, Any]] = []
    nvidia = shutil.which("nvidia-smi")
    nvidia_failed = False
    if nvidia:
        try:
            nvidia_gpus = parse_nvidia_output(
                _run(
                    [
                        nvidia,
                        "--query-gpu=index,name,memory.total,memory.free,driver_version",
                        "--format=csv,noheader,nounits",
                    ],
                    timeout=1.5,
                )
            )
            if not nvidia_gpus:
                nvidia_failed = True
        except (OSError, ValueError, subprocess.SubprocessError):
            nvidia_failed = True

    if system == "Windows":
        dxgi_gpus = _windows_dxgi_gpus()
        if nvidia_gpus:
            gpus = list(nvidia_gpus)
            for dg in dxgi_gpus:
                if dg.get("vendor") != "NVIDIA":
                    gpus.append({**dg, "index": len(gpus)})
        else:
            gpus = dxgi_gpus
        if nvidia_failed:
            warnings.append({"code": "gpu_probe_unavailable"})
        elif not gpus:
            warnings.append({"code": "gpu_telemetry_unavailable"})
    elif system == "Darwin":
        gpus = list(nvidia_gpus)
        arch = (platform.machine() or "").strip().lower()
        if not gpus and arch in {"arm64", "aarch64"}:
            uma_total = memory["installed_bytes"] or memory["total_bytes"]
            gpus = [
                {
                    "index": 0,
                    "name": _text(cpu.get("name") or "Apple Silicon Unified GPU"),
                    "vendor": "Apple",
                    "memory_kind": "unified",
                    "total_bytes": uma_total,
                    "available_bytes": memory.get("available_bytes"),
                    "shared_bytes": uma_total,
                    "driver_version": None,
                    "source": "macos_uma",
                    "capacity_basis": "apple_unified_memory",
                    "backend": "mps",
                }
            ]
        elif nvidia_failed:
            warnings.append({"code": "gpu_probe_unavailable"})
        elif not gpus:
            warnings.append({"code": "gpu_telemetry_unavailable"})
    else:
        gpus = list(nvidia_gpus)
        if nvidia_failed:
            warnings.append({"code": "gpu_probe_unavailable"})
        elif not nvidia:
            warnings.append({"code": "gpu_telemetry_unavailable"})

    if any(gpu["memory_kind"] == "unknown" for gpu in gpus) or not gpus:
        warnings.append({"code": "shared_or_unified_memory_unknown"})

    torch_version = _package_version("torch")
    # Importing torch or starting an inference process here would consume RAM
    # and contend with OCR. Package presence and driver presence are not proof
    # of a compatible runtime, so CUDA/MPS/ROCm remain explicitly unverified.
    backends = [
        {"id": "cpu", "status": "runtime_unverified", "package_version": torch_version},
        {
            "id": "cuda",
            "status": "driver_detected_runtime_unverified"
            if any(g["backend"] == "cuda" for g in gpus)
            else "unknown",
            "package_version": torch_version,
        },
    ]
    if system == "Darwin":
        backends.append({"id": "mps", "status": "unverified", "package_version": torch_version})
    disk = {"total_bytes": None, "available_bytes": None, "source": "runtime_home_volume"}
    try:
        existing = runtime_home.resolve()
        while not existing.exists() and existing.parent != existing:
            existing = existing.parent
        usage = shutil.disk_usage(existing)
        disk.update(total_bytes=usage.total, available_bytes=usage.free)
    except (OSError, ValueError):
        warnings.append({"code": "disk_probe_unavailable"})
    return {
        "schema_version": 1,
        "observed_at": datetime.now(timezone.utc).isoformat(),
        "status": "partial" if warnings else "ok",
        "warnings": warnings,
        "system": {"os": system, "architecture": _text(platform.machine())},
        "cpu": cpu,
        "memory": memory,
        "gpus": gpus,
        "backends": backends,
        "disk": disk,
        "power": power,
        "privacy": {
            "local_only": True,
            "documents_read": False,
            "network_used": False,
            "configuration_changed": False,
        },
    }


def get_hardware_report(runtime_home: Path, *, refresh: bool = False) -> dict[str, Any]:
    """Short cache with single-flight refresh; caller runs this on a worker thread."""
    key = str(runtime_home.resolve())
    with _cache_lock:
        now = time.monotonic()
        cached = _cache.get(key)
        max_age = REFRESH_MIN_SECONDS if refresh else CACHE_SECONDS
        if cached and now - cached[0] < max_age:
            result = deepcopy(cached[1])
            result["cache"] = {
                "hit": True,
                "age_seconds": round(max(0, now - cached[0]), 2),
                "ttl_seconds": CACHE_SECONDS,
            }
            return result
        report = observe_hardware(runtime_home)
        # Only the last fixed runtime-home probe is retained, not user content.
        _cache.clear()
        _cache[key] = (time.monotonic(), deepcopy(report))
        report["cache"] = {"hit": False, "age_seconds": 0, "ttl_seconds": CACHE_SECONDS}
        return report
