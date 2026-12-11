"""Accelerated deterministic 4-hour memory steady-state & event-loop soak benchmark.

Runs an isolated, zero-external-API in-process FastAPI + SQLite + router offload
workload inside a temporary DEEPTUTOR_HOME / DEEPTUTOR_DATA_DIR and monitors:
1. Steady-state RSS drift (< 10.0%)
2. Peak Python RSS (<= 380.0 MiB)
3. Concurrent 10ms asyncio event-loop heartbeat stalls > 50 ms (= 0)

Usage:
    python -B scripts/bench_4h_memory_soak.py --quick
    python -B scripts/bench_4h_memory_soak.py --hours 4
"""

from __future__ import annotations

import argparse
import asyncio
import ctypes
from ctypes import wintypes
import gc
import json
import logging
import os
from pathlib import Path
import shutil
import statistics
import sys
import tempfile
import time
from typing import Any

DT_SRC = Path(__file__).resolve().parents[1]

MAX_DRIFT_PCT = 10.0
MAX_RSS_MIB = 380.0
MAX_STALL_MS = 50.0


def _get_process_rss_mib() -> float:
    """Return current process resident set size (Working Set on Windows) in MiB."""
    try:
        import psutil

        return psutil.Process(os.getpid()).memory_info().rss / (1024.0 * 1024.0)
    except Exception:
        pass

    if os.name == "nt":
        class _PROCESS_MEMORY_COUNTERS(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD),
                ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        counters = _PROCESS_MEMORY_COUNTERS()
        counters.cb = ctypes.sizeof(counters)
        handle = ctypes.windll.kernel32.GetCurrentProcess()
        if ctypes.windll.psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb):
            return counters.WorkingSetSize / (1024.0 * 1024.0)

    statm = Path("/proc/self/statm")
    if statm.is_file():
        pages = int(statm.read_text(encoding="utf-8").split()[1])
        return (pages * os.sysconf("SC_PAGE_SIZE")) / (1024.0 * 1024.0)

    import resource

    usage = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    divisor = (1024.0 * 1024.0) if sys.platform == "darwin" else 1024.0
    return usage / divisor


def _seed_isolated_home(home_dir: Path) -> None:
    """Seed deterministic config files under an isolated temp DEEPTUTOR_HOME."""
    import yaml

    os.environ["DEEPTUTOR_HOME"] = str(home_dir)
    os.environ["DEEPTUTOR_DATA_DIR"] = str(home_dir / "data")
    os.environ["DEEPTUTOR_DESKTOP_LAZY_ROUTERS"] = "0"
    os.environ["LUCERN_VAULT_PATH"] = str(home_dir / "vault" / "kek.json")
    os.environ["LUCERN_VAULT_KEY"] = "a" * 64
    os.environ["DEEPTUTOR_AUTH_ENABLED"] = "false"

    from deeptutor.services.config import ensure_runtime_settings_files
    from deeptutor.services.path_service import PathService, get_path_service
    from deeptutor.services.setup.init import (
        DEFAULT_AGENTS_SETTINGS,
        DEFAULT_INTERFACE_SETTINGS,
        DEFAULT_MAIN_SETTINGS,
    )

    PathService.reset_instance()
    paths = get_path_service()
    main_file = paths.get_runtime_config_file("main")
    main_file.parent.mkdir(parents=True, exist_ok=True)
    if not main_file.is_file():
        main_file.write_text(
            yaml.safe_dump(DEFAULT_MAIN_SETTINGS, sort_keys=False, allow_unicode=True),
            encoding="utf-8",
        )
    agents_file = paths.get_runtime_config_file("agents")
    if not agents_file.is_file():
        agents_file.write_text(
            yaml.safe_dump(DEFAULT_AGENTS_SETTINGS, sort_keys=False, allow_unicode=True),
            encoding="utf-8",
        )
    interface_file = paths.get_settings_file("interface")
    if not interface_file.is_file():
        interface_file.write_text(
            json.dumps(DEFAULT_INTERFACE_SETTINGS, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
    ensure_runtime_settings_files()


def _sqlite_soak_tick(db_path: Path, tick_idx: int) -> int:
    """Exercise pooled SQLite reads/writes off the event loop."""
    from deeptutor.services.storage.sqlite_conn import open_sqlite
    from deeptutor.services.storage.store_registry import read_database

    with open_sqlite(db_path) as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS soak_events (id INTEGER PRIMARY KEY, tick INTEGER, payload TEXT)"
        )
        conn.execute(
            "INSERT INTO soak_events (tick, payload) VALUES (?, ?)",
            (tick_idx, f"deterministic-payload-{tick_idx % 64}"),
        )
        # Keep table bounded like steady-state retention pruning
        if tick_idx % 20 == 0:
            conn.execute("DELETE FROM soak_events WHERE id <= (SELECT COALESCE(MAX(id), 0) - 200 FROM soak_events)")

    with read_database(db_path) as conn:
        row = conn.execute("SELECT COUNT(*) FROM soak_events").fetchone()
        return int(row[0]) if row else 0


async def _run_soak(*, quick: bool, hours: float) -> dict[str, Any]:
    if str(DT_SRC) not in sys.path:
        sys.path.insert(0, str(DT_SRC))

    # Suppress verbose INFO noise from ASGI/FastAPI during high-rate soak ticks
    logging.disable(logging.INFO)

    tmp_home = Path(tempfile.mkdtemp(prefix="lucern_soak_"))
    try:
        _seed_isolated_home(tmp_home)

        import httpx
        import deeptutor.api.main as main_mod
        from deeptutor.api.utils.task_log_stream import get_task_stream_manager
        from deeptutor.services.config import get_model_catalog_service

        soak_db = tmp_home / "data" / "soak_state.sqlite3"
        warmup_ticks = 40 if quick else max(60, int(round(hours * 30)))
        steady_ticks = 160 if quick else max(240, int(round(hours * 360)))
        sample_every = 10

        routes = (
            "/api/system/status",
            "/api/settings/ui",
            "/api/settings/themes",
            "/api/settings/sidebar",
            "/api/knowledge-bases",
            "/api/knowledge-bases/health",
            "/api/knowledge-bases/configs",
            "/api/knowledge-bases/supported-file-types",
            "/api/personas",
            "/api/notebooks",
            "/api/tools",
            "/api/sessions/capabilities",
        )

        stalls_ms: list[float] = []
        blocks_over_50ms = 0
        rss_samples_mib: list[float] = []
        stop_heartbeat = asyncio.Event()

        async def _heartbeat() -> None:
            nonlocal blocks_over_50ms
            prev = time.perf_counter()
            while not stop_heartbeat.is_set():
                await asyncio.sleep(0.01)
                now = time.perf_counter()
                stall_ms = max(0.0, (now - prev - 0.01) * 1000.0)
                stalls_ms.append(stall_ms)
                if stall_ms > MAX_STALL_MS:
                    blocks_over_50ms += 1
                prev = now

        t_start = time.perf_counter()
        stream_mgr = get_task_stream_manager()

        async with main_mod.lifespan(main_mod.app):
            transport = httpx.ASGITransport(app=main_mod.app)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://127.0.0.1:8001"
            ) as client:
                # Warm up each route once before starting the heartbeat and steady-state window
                for path in routes:
                    resp = await client.get(path)
                    if resp.status_code != 200:
                        raise RuntimeError(f"Soak route {path} returned {resp.status_code}: {resp.text}")

                gc.collect()
                hb_task = asyncio.create_task(_heartbeat())
                try:
                    total_ticks = warmup_ticks + steady_ticks
                    for tick in range(total_ticks):
                        route = routes[tick % len(routes)]

                        resps = await asyncio.gather(
                            client.get(route),
                            asyncio.to_thread(_sqlite_soak_tick, soak_db, tick),
                            asyncio.to_thread(get_model_catalog_service().load),
                        )
                        if resps[0].status_code != 200:
                            raise RuntimeError(
                                f"Route {route} returned {resps[0].status_code} during tick {tick}"
                            )

                        # Bounded task-stream buffer churn (tests eviction/pruning)
                        task_id = f"soak_task_{tick % 48}"
                        stream_mgr.ensure_task(task_id)
                        stream_mgr.emit(task_id, "process_log", {"tick": tick, "msg": "ok"})
                        if tick % 8 == 0:
                            stream_mgr.emit(task_id, "complete", {"tick": tick})

                        if tick >= warmup_ticks and (tick - warmup_ticks) % sample_every == 0:
                            rss_samples_mib.append(_get_process_rss_mib())
                            await asyncio.sleep(0)
                finally:
                    stop_heartbeat.set()
                    await hb_task

        # Final post-GC steady-state sample (outside heartbeat window so gen-2 GC does not skew loop stalls)
        gc.collect()
        rss_samples_mib.append(_get_process_rss_mib())
        elapsed_s = time.perf_counter() - t_start

        quarter = max(1, len(rss_samples_mib) // 4)
        baseline_rss_mib = statistics.mean(rss_samples_mib[:quarter])
        final_rss_mib = statistics.mean(rss_samples_mib[-quarter:])
        peak_rss_mib = max(rss_samples_mib)
        signed_drift_pct = (final_rss_mib - baseline_rss_mib) / max(baseline_rss_mib, 1.0) * 100.0
        drift_pct = max(0.0, signed_drift_pct)
        max_stall_observed = max(stalls_ms) if stalls_ms else 0.0

        passed = (
            drift_pct < MAX_DRIFT_PCT
            and peak_rss_mib <= MAX_RSS_MIB
            and blocks_over_50ms == 0
        )

        return {
            "mode": "quick" if quick else f"{hours:g}h_accelerated",
            "simulated_hours": round(float(hours), 2),
            "warmup_ticks": warmup_ticks,
            "steady_ticks": steady_ticks,
            "elapsed_seconds": round(elapsed_s, 3),
            "rss_samples_count": len(rss_samples_mib),
            "baseline_rss_mib": round(baseline_rss_mib, 2),
            "final_rss_mib": round(final_rss_mib, 2),
            "peak_rss_mib": round(peak_rss_mib, 2),
            "rss_mib": round(peak_rss_mib, 2),
            "steady_state_drift_pct": round(drift_pct, 3),
            "rss_drift_pct": round(drift_pct, 3),
            "signed_rss_change_pct": round(signed_drift_pct, 3),
            "heartbeat_samples": len(stalls_ms),
            "max_event_loop_stall_ms": round(max_stall_observed, 3),
            "event_loop_blocks_over_50ms": blocks_over_50ms,
            "blocks_over_50ms": blocks_over_50ms,
            "budget_max_drift_pct": MAX_DRIFT_PCT,
            "budget_max_rss_mib": MAX_RSS_MIB,
            "budget_max_blocks_over_50ms": 0,
            "passed": passed,
        }
    finally:
        logging.disable(logging.NOTSET)
        try:
            from deeptutor.services.storage import sqlite_conn

            for fn_name in ("checkpoint_and_close_sqlite_pool", "close_thread_local_connections"):
                fn = getattr(sqlite_conn, fn_name, None)
                if callable(fn):
                    fn()
                    break
        except Exception:
            pass
        shutil.rmtree(tmp_home, ignore_errors=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="DeepTutor accelerated 4h memory & event-loop soak benchmark")
    parser.add_argument("--quick", action="store_true", help="Run fast CI soak profile (~10-20s)")
    parser.add_argument("--hours", type=float, default=4.0, help="Simulated soak duration in hours (default: 4.0)")
    args = parser.parse_args()

    report = asyncio.run(_run_soak(quick=bool(args.quick), hours=float(args.hours)))
    print(json.dumps(report, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
