"""Offline observations for the diagnostics bundle. No runtime stores are initialized."""

from __future__ import annotations

import os
from pathlib import Path
import platform
import re
import sqlite3
import time
from urllib.parse import urlsplit

from deeptutor.services.workspace.snapshot import _read, build_snapshot
from deeptutor.utils.secret_files import checked_private_path


def environment_summary(root):
    from deeptutor.runtime.memory_probe import capture
    from deeptutor.services.hardware import get_hardware_report
    from deeptutor.utils.secrets_vault import get_vault

    hardware = get_hardware_report(root)
    memory = capture()
    vault = get_vault()
    vs = vault.status()
    rss = {}
    for process in memory.processes:
        label = process.label
        if label not in {
            "web",
            "backend",
            "supervisor",
            "pocketbase",
            "sandbox",
            "electron",
            "extension",
        }:
            label = "other"
        rss[label] = rss.get(label, 0) + process.rss_bytes
    return {
        "os": platform.system(),
        "arch": platform.machine(),
        "runtime": "desktop" if vault.managed else "standalone",
        "vault": {
            "mode": vs["status"],
            "locked": vs["status"] != "unlocked",
            "slots_present": vs["slots"],
            "pending_refill_count": len(vs["issues"]),
        },
        "cpu_count": hardware["cpu"].get("logical_cores", os.cpu_count()),
        "ram_bytes": hardware["memory"].get("total_bytes"),
        "available_disk_bytes": hardware["disk"].get("available_bytes"),
        "rss_bytes_by_role": rss,
        "partial_memory_sample": memory.partial,
    }


def _origin(origin):
    try:
        parts = urlsplit(origin)
        if not parts.hostname or parts.scheme not in {"https", "http"}:
            return ""
        # Keep the protocol and port for custom/private endpoints without exporting a hostname.
        public = {
            "api.openai.com",
            "api.anthropic.com",
            "api.deepseek.com",
            "openrouter.ai",
            "api.siliconflow.cn",
            "api.groq.com",
            "generativelanguage.googleapis.com",
        }
        host = (
            parts.hostname
            if parts.hostname in public
            else ("loopback" if parts.hostname in {"localhost", "127.0.0.1", "::1"} else "<HOST>")
        )
        return f"{parts.scheme}://{host}" + (f":{parts.port}" if parts.port else "")
    except ValueError:
        return ""


def _sanitized_snapshot(settings):
    from deeptutor.services.config.model_catalog import SERVICE_NAMES
    from deeptutor.services.network_gateway_store import MODES

    src = build_snapshot(settings)
    profiles = {}
    for svc, value in src["models"].items():
        if svc not in SERVICE_NAMES:
            continue
        rows = []
        for profile in value["profiles"]:
            model_ids = []
            for model in profile["models"]:
                identifier = model.get("model")
                if isinstance(identifier, str) and re.fullmatch(
                    r"[a-zA-Z0-9_][a-zA-Z0-9_./:-]{0,127}", identifier
                ):
                    if ".." not in identifier and not identifier.lower().endswith(
                        (".pdf", ".md", ".docx", ".sqlite")
                    ):
                        model_ids.append(identifier)
            rows.append(
                {
                    "endpoint_origin": _origin(profile["endpoint_origin"]),
                    "credential_configured": profile["credential_configured"],
                    "model_ids": model_ids,
                }
            )
        profiles[svc] = rows
    gateway = _read(settings / "network-gateway/route.json")
    if not gateway:
        gateway = _read(settings / "network-gateway/gateway.json")
    route = gateway.get("mode")
    proxy = ""
    try:
        address = urlsplit(str(gateway.get("local_proxy_url") or ""))
        if address.hostname in {"localhost", "127.0.0.1", "::1"} and address.port:
            proxy = f"loopback:{address.port}"
    except ValueError:
        pass
    engines = {"text_only", "liteparse", "mineru", "docling", "tika", "markitdown"}
    search_profiles = {
        "balanced",
        "accurate",
        "fast",
        "precision",
        "recall",
        "hybrid",
        "default",
        "standard",
        "conservative",
        "high_recall",
        "evidence",
    }
    engine = src["document_parsing"].get("engine")
    retrieval = src["llamaindex"].get("retrieval_profile")
    return {
        "models": profiles,
        "system": {k: v for k, v in src["system"].items() if type(v) in (bool, int)},
        "document_parsing": {"engine": engine if engine in engines else "unconfigured"},
        "llamaindex": {
            "retrieval_profile": retrieval if retrieval in search_profiles else "unconfigured"
        },
        "network_gateway": {
            "mode": route if isinstance(route, str) and route in MODES else "inherit",
            "local_proxy": proxy,
        },
    }


def _beta(path):
    from deeptutor.services.settings.beta_telemetry import ALLOWED_BETA_EVENTS, SCHEMA_VERSION
    from deeptutor.services.storage.store_registry import read_database

    summary = {"schema_version": SCHEMA_VERSION, "event_counts": {}, "state": "not_present"}
    if not path.is_file():
        return summary
    if path.with_name(path.name + "-wal").exists():
        summary["state"] = "deferred_active_wal"
        return summary
    try:
        with read_database(path, offline=True) as conn:
            deadline = time.monotonic() + 1
            conn.set_progress_handler(lambda: int(time.monotonic() >= deadline), 2000)
            events = sorted(ALLOWED_BETA_EVENTS)
            placeholders = ",".join("?" for _ in events)
            for name, count in conn.execute(
                f"SELECT event_name, COUNT(*) FROM beta_funnel_events WHERE event_name IN ({placeholders}) GROUP BY event_name",
                events,
            ):
                summary["event_counts"][name] = int(count)
        summary["state"] = "read"
    except sqlite3.Error:
        summary["state"] = "unavailable"
    return summary


def collect_checks(root: Path, include_beta):
    from deeptutor.services.config.readiness import (
        catalog_service_rows,
        coordination_rows,
        knowledge_base_rows,
        readiness_snapshot,
    )
    from deeptutor.services.diagnostics.local_doctor import run_local_doctor_self_heal_and_snapshot
    from deeptutor.services.doctor import offline_runtime_report, offline_setup_report

    root = checked_private_path(root)
    settings = root / "user/settings"
    chat_db = checked_private_path(root / "user/chat_history.db")
    catalog = _read(settings / "model_catalog.json")
    rows = catalog_service_rows(catalog)
    kbs = _read(root / "knowledge_bases/kb_config.json").get("knowledge_bases", {})
    if not isinstance(kbs, dict):
        kbs = {}
    entries = [
        {
            "label": f"kb_{i}",
            "status": item.get("status"),
            "needs_reindex": item.get("needs_reindex") is True,
        }
        for i, item in enumerate(kbs.values(), 1)
        if isinstance(item, dict)
    ]
    rows += knowledge_base_rows(entries)
    coordination = _read(settings / "integrations.json").get("turn_coordination", {})
    if not isinstance(coordination, dict):
        coordination = {}
    backend = "redis" if coordination.get("backend") == "redis" else "memory"
    workers = _read(settings / "system.json").get("backend_workers", 1)
    runtime_rows, notices = coordination_rows(
        backend=backend,
        backend_workers=workers if type(workers) is int else 1,
        redis_configured=bool(coordination.get("redis_url")),
        redis_reachable=None,
    )
    rows.extend(runtime_rows)
    yield "checks/readiness.json", readiness_snapshot(rows, extra_notices=notices)
    yield (
        "checks/doctor_setup.json",
        offline_setup_report(rows, root).to_dict(),
    )
    yield (
        "checks/doctor_runtime.json",
        offline_runtime_report(chat_db, backend).to_dict(),
    )
    yield (
        "checks/local_doctor.json",
        run_local_doctor_self_heal_and_snapshot(
            chat_db, apply_safe_heal=False, rerank_health={"state": "not_probed"}
        ),
    )
    yield "config/sanitized_snapshot.json", _sanitized_snapshot(settings)
    if include_beta:
        yield "telemetry/beta_health.json", _beta(checked_private_path(root / "user/usage.sqlite3"))
