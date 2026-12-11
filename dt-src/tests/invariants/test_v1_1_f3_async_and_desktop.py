"""Batch F3 acceptance & invariant gates: async route offload, desktop shell, soak & 6 hotfixes."""

from __future__ import annotations

import ast
import asyncio
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import time
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

DT_SRC = Path(__file__).resolve().parents[2]
REPO_ROOT = DT_SRC.parent
WEB_DIR = DT_SRC / "web"
ROUTERS_DIR = DT_SRC / "deeptutor" / "api" / "routers"

# ---------------------------------------------------------------------------
# 1. AST Invariants (Routes, micro_checks, rubric_and_staging, concept_map)
# ---------------------------------------------------------------------------

TRACK_C_ROUTERS: tuple[str, ...] = (
    "settings_domains/preferences.py",
    "settings_domains/parsing.py",
    "settings_domains/catalog.py",
    "settings_domains/diagnostics.py",
    "settings_domains/network.py",
    "auth.py",
    "memory.py",
    "multi_user.py",
    "workspace.py",
    "sessions.py",
    "knowledge/indexing_and_sources.py",
    "knowledge/pipelines.py",
    "knowledge/files.py",
    "knowledge/connectors.py",
    "video_learning.py",
    "notebook.py",
    "skills.py",
    "courses.py",
    "clipper.py",
    "personas.py",
    "sync_engine.py",
    "lan_pairing.py",
    "system.py",
    "onboarding.py",
    "voice.py",
    "agent_config.py",
    "capabilities_settings.py",
    "local_packs.py",
    "quality.py",
    "reading_browser_sidecar_routes.py",
    "attachments.py",
    "backup.py",
    "creations.py",
    "lab.py",
    "outputs.py",
    "reading_extensions.py",
    "tools.py",
    "visualizers.py",
    "practice/ecosystem_routes.py",
    "practice/growth_routes.py",
)

# 7 SSE/StreamingResponse routes + diagnostics.export_diagnostics_bundle + video_learning.stream_video
PRESERVED_STREAMING_ROUTES: dict[str, set[str]] = {
    "memory.py": {"stream_run_events"},
    "reading_browser_sidecar_routes.py": {"ask_browser_sidecar_stream"},
    "settings_domains/diagnostics.py": {
        "export_diagnostics_bundle",
        "preview_service",
        "stream_service_test_events",
        "pull_local_model",
    },
    "knowledge/files.py": {"stream_task_logs"},
    "notebook.py": {"add_record_with_summary"},
    "video_learning.py": {"stream_video"},
}

# 53 routes directly awaited or asyncio.run-tested in tests / repo coroutines
PRESERVED_AWAITED_ROUTES: dict[str, set[str]] = {
    "auth.py": {"device_login", "register"},
    "knowledge/indexing_and_sources.py": {
        "cancel_indexing_run",
        "get_indexing_readiness",
        "reindex_knowledge_base",
    },
    "knowledge/pipelines.py": {
        "get_llamaindex_pipeline_config",
        "update_llamaindex_pipeline_config",
        "get_embedding_usage",
        "update_kb_config",
    },
    "knowledge/files.py": {"delete_kb_file", "serve_kb_visual_asset"},
    "multi_user.py": {"put_guardian_restrictions"},
    "onboarding.py": {"activate_hosted_trial"},
    "personas.py": {"list_personas", "get_persona"},
    "sessions.py": {"session_store_capabilities"},
    "settings_domains/catalog.py": {
        "apply_catalog",
        "apply_catalog_service",
        "apply_provider_edit",
        "apply_registry_edit",
        "get_llm_options",
        "resolve_model_capabilities",
        "update_catalog",
    },
    "settings_domains/diagnostics.py": {"start_service_test"},
    "settings_domains/network.py": {"update_network_settings"},
    "settings_domains/parsing.py": {
        "cancel_mineru_models_download",
        "get_mineru_settings",
        "mineru_models_download_status",
        "start_mineru_models_download",
        "update_document_parsing_settings",
        "update_mineru_settings",
    },
    "settings_domains/preferences.py": {
        "get_chat_attachment_settings",
        "get_chat_starter_settings",
        "get_display_settings",
        "get_page_customization",
        "get_settings",
        "get_themes",
        "get_ui_settings",
        "update_chat_attachment_settings",
        "update_chat_page_customization",
        "update_chat_starter_settings",
        "update_enabled_tools",
        "update_learning_page_customization",
        "update_personal_settings",
        "update_theme",
        "update_ui_settings",
        "update_voice_math_speak",
    },
    "sync_engine.py": {"create_pocket_capture", "delete_pocket_capture"},
    "system.py": {"get_system_status"},
    "tools.py": {"list_builtin_tools"},
    "workspace.py": {"create_workspace", "update_registered_workspace"},
}

READING_PRESERVED_AWAITED: frozenset[str] = frozenset(
    {
        "create_workspace",
        "list_library_materials",
        "list_workspaces",
        "video_study_result",
    }
)

READING_CONVERTED_TO_SYNC: frozenset[str] = frozenset(
    {
        "cancel_local_ocr_job_endpoint",
        "duplicate_check",
        "lookup_video_study",
        "import_urls",
        "retry_import",
        "list_workspace_index",
        "get_workspace",
        "update_workspace",
        "reorder_workspace_materials",
        "activate_workspace_material",
        "remove_workspace_material",
        "link_reading_session",
        "unlink_reading_session",
        "supported_formats",
        "epub_pairings",
        "delete_material",
        "list_material_revisions",
        "get_revision_unit",
        "get_snapshot_asset",
        "list_material_media",
        "get_material_media",
        "list_bookmarks",
        "add_bookmark",
        "delete_bookmark",
        "save_annotation",
        "delete_annotation",
        "export",
    }
)


ROUTER_VAR_NAMES: frozenset[str] = frozenset(
    {
        "router",
        "ws_router",
        "public_router",
        "settings_router",
        "files_router",
        "billing",
        "routing",
        "symbol_glossary_router",
    }
)


def _is_route_decorator(dec: ast.expr) -> bool:
    if isinstance(dec, ast.Call):
        func = dec.func
        if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name):
            return func.value.id in ROUTER_VAR_NAMES and func.attr in {
                "get",
                "post",
                "put",
                "patch",
                "delete",
                "websocket",
                "api_route",
                "options",
                "head",
            }
    return False


def _uses_async_primitive(fn: ast.AsyncFunctionDef) -> bool:
    """Return True if fn uses await/async with/async for/asyncio loop/task APIs (excluding nested defs)."""
    stack: list[ast.AST] = list(fn.body)
    while stack:
        node = stack.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        if isinstance(node, (ast.Await, ast.AsyncWith, ast.AsyncFor)):
            return True
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            if node.func.attr in {"create_task", "get_running_loop", "get_event_loop"}:
                return True
        stack.extend(ast.iter_child_nodes(node))
    return False


def _top_level_route_defs(file_path: Path) -> dict[str, ast.FunctionDef | ast.AsyncFunctionDef]:
    tree = ast.parse(file_path.read_text(encoding="utf-8-sig"))
    out: dict[str, ast.FunctionDef | ast.AsyncFunctionDef] = {}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if any(_is_route_decorator(d) for d in node.decorator_list):
                out[node.name] = node
    return out


def test_ast_sse_and_preserved_routes_remain_async_def() -> None:
    for rel, expected_names in PRESERVED_STREAMING_ROUTES.items():
        routes = _top_level_route_defs(ROUTERS_DIR / rel)
        for name in expected_names:
            assert name in routes, f"Missing streaming route {rel}:{name}"
            assert isinstance(
                routes[name], ast.AsyncFunctionDef
            ), f"Streaming route {rel}:{name} must remain async def"

    for rel, expected_names in PRESERVED_AWAITED_ROUTES.items():
        routes = _top_level_route_defs(ROUTERS_DIR / rel)
        for name in expected_names:
            assert name in routes, f"Missing preserved route {rel}:{name}"
            assert isinstance(
                routes[name], ast.AsyncFunctionDef
            ), f"Directly-awaited route {rel}:{name} must remain async def"

    reading_routes = _top_level_route_defs(ROUTERS_DIR / "reading.py")
    for name in READING_PRESERVED_AWAITED:
        assert name in reading_routes, f"Missing reading.py preserved route {name}"
        assert isinstance(
            reading_routes[name], ast.AsyncFunctionDef
        ), f"reading.py:{name} must remain async def"


def test_ast_zero_await_non_sse_routes_offloaded_in_reading_and_track_c() -> None:
    reading_routes = _top_level_route_defs(ROUTERS_DIR / "reading.py")
    for name in READING_CONVERTED_TO_SYNC:
        assert name in reading_routes, f"Missing reading.py route {name}"
        assert isinstance(
            reading_routes[name], ast.FunctionDef
        ), f"reading.py:{name} should be converted to sync def"

    leftovers: list[str] = []
    for rel in (*TRACK_C_ROUTERS, "reading.py"):
        streaming_exempt = PRESERVED_STREAMING_ROUTES.get(rel, set())
        routes = _top_level_route_defs(ROUTERS_DIR / rel)
        for name, fn in routes.items():
            if not isinstance(fn, ast.AsyncFunctionDef):
                continue
            if name in streaming_exempt:
                continue
            if not _uses_async_primitive(fn):
                leftovers.append(f"{rel}:{name}")

    assert not leftovers, (
        "Found 0-await async def routes that neither await/async-ctx nor spawn tasks:\n"
        + "\n".join(leftovers)
    )


def test_ast_micro_checks_zero_open_sqlite_inside_async_def() -> None:
    path = DT_SRC / "deeptutor" / "services" / "practice" / "closed_loop_engine" / "micro_checks.py"
    tree = ast.parse(path.read_text(encoding="utf-8-sig"))
    violations: list[str] = []
    for node in tree.body:
        if not isinstance(node, ast.AsyncFunctionDef):
            continue
        for sub in ast.walk(node):
            if isinstance(sub, ast.With):
                for item in sub.items:
                    ctx = item.context_expr
                    if isinstance(ctx, ast.Call) and isinstance(ctx.func, ast.Name):
                        if ctx.func.id == "open_sqlite":
                            violations.append(f"{node.name}:L{sub.lineno}")
    assert not violations, (
        "micro_checks.py must have 0 top-level `with open_sqlite(...)` inside async def:\n"
        + "\n".join(violations)
    )


def test_ast_generate_exam_cheatsheet_has_zero_reading_imports() -> None:
    path = DT_SRC / "deeptutor" / "services" / "practice" / "closed_loop_engine" / "rubric_and_staging.py"
    tree = ast.parse(path.read_text(encoding="utf-8-sig"))
    bad_imports: list[str] = []

    def _scan_imports(nodes: list[ast.AST]) -> None:
        for stmt in nodes:
            for node in ast.walk(stmt):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        if alias.name == "deeptutor.reading" or alias.name.startswith("deeptutor.reading."):
                            bad_imports.append(f"L{node.lineno}: import {alias.name}")
                elif isinstance(node, ast.ImportFrom):
                    mod = node.module or ""
                    if mod == "deeptutor.reading" or mod.startswith("deeptutor.reading."):
                        bad_imports.append(f"L{node.lineno}: from {mod} import ...")

    # Module top-level imports must not pull deeptutor.reading
    top_level_non_defs = [
        n for n in tree.body if not isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
    ]
    _scan_imports(top_level_non_defs)

    # generate_exam_cheatsheet (and all nested helpers inside it) must have 0 deeptutor.reading imports
    fn = next(
        (
            n
            for n in tree.body
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == "generate_exam_cheatsheet"
        ),
        None,
    )
    assert fn is not None, "Missing generate_exam_cheatsheet in rubric_and_staging.py"
    _scan_imports([fn])

    assert not bad_imports, (
        "generate_exam_cheatsheet / module top-level in rubric_and_staging.py must not import deeptutor.reading:\n"
        + "\n".join(bad_imports)
    )


# ---------------------------------------------------------------------------
# 2. Event-Loop Blocking Probe (< 50ms max stall during concurrent 10ms tick)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_event_loop_heartbeat_max_stall_under_50ms_during_micro_checks_and_hot_routes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from deeptutor.api.routers import system as system_router
    from deeptutor.services.practice.closed_loop_engine import micro_checks

    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "data"))
    db_path = tmp_path / "loop_probe.db"
    # Seed minimal closed-loop DB
    from deeptutor.services.practice.closed_loop_engine.pedagogy import ensure_closed_loop_tables
    from deeptutor.services.storage.sqlite_conn import open_sqlite

    with open_sqlite(db_path) as conn:
        ensure_closed_loop_tables(conn)

    # Patch async LLM calls so micro_check exercises DB offload without external APIs
    async def _fake_call_llm_json(*a: Any, **kw: Any) -> dict[str, Any]:
        return {
            "blindspot_tag": "test_tag",
            "question": "1+1=?",
            "choices": ["2", "1", "3", "4"],
            "correct_index": 0,
            "explanation": "1+1=2",
        }

    async def _fake_verify_mcq(
        _q: str, _choices: list[str], correct_idx: int, *a: Any, **kw: Any
    ) -> tuple[int, bool]:
        return correct_idx, True

    monkeypatch.setattr(micro_checks, "_call_llm_json", _fake_call_llm_json, raising=False)
    monkeypatch.setattr(micro_checks, "_verify_mcq_with_blind_solver", _fake_verify_mcq, raising=False)

    stalls_ms: list[float] = []
    stop_event = asyncio.Event()

    async def _heartbeat() -> None:
        prev = time.perf_counter()
        while not stop_event.is_set():
            await asyncio.sleep(0.01)
            now = time.perf_counter()
            stall = max(0.0, (now - prev - 0.01) * 1000.0)
            stalls_ms.append(stall)
            prev = now

    async def _workload() -> None:
        for idx in range(5):
            await micro_checks.generate_turn_micro_check(
                db_path,
                user_prompt=f"test prompt {idx}",
                assistant_answer="Answer is 2.",
                session_id="sess_probe",
                turn_id=f"turn_{idx}",
                mode="choice",
                language="zh",
            )
        # Also invoke offloaded async route concurrently
        await system_router.get_system_status()

    hb_task = asyncio.create_task(_heartbeat())
    try:
        await _workload()
    finally:
        stop_event.set()
        await hb_task

    assert stalls_ms, "Heartbeat collected no samples"
    max_stall = max(stalls_ms)
    assert max_stall < 50.0, f"Event-loop stall {max_stall:.2f}ms >= 50ms budget (samples={len(stalls_ms)})"


# ---------------------------------------------------------------------------
# 3. next.config.js Security + Immutable Static Headers Contract
# ---------------------------------------------------------------------------


def test_next_config_preserves_security_headers_and_adds_immutable_static_cache() -> None:
    script = (
        "const cfg = require('./next.config.js');"
        "Promise.resolve(cfg.headers()).then(r => console.log(JSON.stringify(r)));"
    )
    proc = subprocess.run(
        ["node", "-e", script],
        cwd=str(WEB_DIR),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=15,
        check=True,
    )
    rules = json.loads(proc.stdout.strip())
    by_source = {rule["source"]: {h["key"]: h["value"] for h in rule["headers"]} for rule in rules}

    assert "/:path*" in by_source, "Missing /:path* security header rule"
    sec = by_source["/:path*"]
    assert sec.get("X-Content-Type-Options") == "nosniff"
    assert sec.get("X-Frame-Options") == "SAMEORIGIN"
    assert sec.get("Referrer-Policy") == "strict-origin-when-cross-origin"
    assert sec.get("Content-Security-Policy") == "frame-ancestors 'self'; base-uri 'self'; object-src 'none'"

    assert "/_next/static/:path*" in by_source, "Missing /_next/static/:path* cache header rule"
    assert by_source["/_next/static/:path*"].get("Cache-Control") == "public, max-age=31536000, immutable"


# ---------------------------------------------------------------------------
# 4. 4-Hour Memory Soak Quick Benchmark Contract
# ---------------------------------------------------------------------------


def test_bench_4h_memory_soak_quick_passes_within_budgets() -> None:
    soak_script = DT_SRC / "scripts" / "bench_4h_memory_soak.py"
    assert soak_script.is_file(), f"Missing soak benchmark script: {soak_script}"
    proc = subprocess.run(
        [sys.executable, "-B", str(soak_script), "--quick"],
        cwd=str(DT_SRC),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
    )
    assert proc.returncode == 0, f"bench_4h_memory_soak.py --quick failed:\n{proc.stdout}\n{proc.stderr}"
    # Parse JSON payload from last JSON object in stdout
    text = proc.stdout.strip()
    start = text.rfind("{")
    assert start != -1, f"Expected JSON report from soak benchmark, got:\n{text}"
    report = json.loads(text[start:])

    drift = float(report.get("steady_state_drift_pct", report.get("rss_drift_pct", 999)))
    rss_mib = float(report.get("rss_mib", report.get("peak_rss_mib", 999)))
    blocks_gt_50 = int(report.get("event_loop_blocks_over_50ms", report.get("blocks_over_50ms", -1)))
    assert drift < 10.0, f"Steady-state RSS drift {drift}% >= 10%"
    assert rss_mib <= 380.0, f"Python RSS {rss_mib} MiB > 380 MiB"
    assert blocks_gt_50 == 0, f"Event-loop blocks > 50ms count {blocks_gt_50} != 0"


# ---------------------------------------------------------------------------
# 5. Hotfix 1 — Legacy parse_cache, force_recompute, Legacy Scan Readiness
# ---------------------------------------------------------------------------


def test_hotfix1_legacy_manifest_match_and_tamper_rejection(tmp_path: Path) -> None:
    from deeptutor.services.parsing import cache as parse_cache

    src_file = tmp_path / "sample.pdf"
    src_file.write_bytes(b"%PDF-1.4\nhello world\n")
    digest = parse_cache.source_digest_from_path(src_file)
    source_hash = digest[:16]

    def _make_entry(root: Path, sig: str, manifest: dict[str, Any]) -> Path:
        d = parse_cache.signature_dir(root, source_hash, sig)
        auto = d / "auto"
        auto.mkdir(parents=True, exist_ok=True)
        (auto / "sample.md").write_text("# Sample\nContent", encoding="utf-8")
        (auto / "sample_content_list.json").write_text(
            json.dumps([{"type": "text", "page_idx": 0, "text": "Content"}]),
            encoding="utf-8",
        )
        parse_cache.write_manifest(d, manifest)
        return d

    # 1) Tampered source_digest = '0'*64 must be REJECTED even when source_hash matches
    tampered_root = tmp_path / "root_tampered"
    _make_entry(
        tampered_root,
        "sig_tamper",
        {
            "engine": "mineru",
            "signature": "sig_tamper",
            "source_hash": source_hash,
            "source_digest": "0" * 64,
            "source_name": "sample.pdf",
        },
    )
    assert parse_cache.lookup_best_ready(digest, cache_roots=(tampered_root,)) is None

    # 2) Legacy MinerU manifest without source_digest but valid source_hash -> HIT
    legacy_root = tmp_path / "root_legacy"
    legacy_dir = _make_entry(
        legacy_root,
        "sig_legacy",
        {
            "engine": "mineru",
            "signature": "sig_legacy",
            "source_hash": source_hash,
            "source_name": "sample.pdf",
        },
    )
    assert parse_cache.lookup_best_ready(digest, cache_roots=(legacy_root,)) == legacy_dir

    # 3) Legacy manifest missing BOTH source_digest and source_hash -> REJECTED
    empty_hash_root = tmp_path / "root_empty_hash"
    _make_entry(
        empty_hash_root,
        "sig_empty",
        {"engine": "mineru", "signature": "sig_empty", "source_name": "sample.pdf"},
    )
    assert parse_cache.lookup_best_ready(digest, cache_roots=(empty_hash_root,)) is None


def test_hotfix1_force_recompute_ratio_and_legacy_scan_readiness(tmp_path: Path) -> None:
    from deeptutor.knowledge.manager import KnowledgeBaseManager
    from deeptutor.reading.extract import Extraction
    from deeptutor.services.doc_hub.catalog import DocumentHub
    from deeptutor.services.doc_hub.ingest import _ensure_source_meta_ratio

    hub = DocumentHub(tmp_path / "user")
    kb_dir = tmp_path / "knowledge_bases" / "kb_scan"
    kb_dir.mkdir(parents=True, exist_ok=True)
    src_pdf = tmp_path / "scan.pdf"
    src_pdf.write_bytes(b"%PDF-1.4\n%scan-placeholder\n")

    # Register scan-pending empty-text document via real DocumentHub API
    doc_id = hub.register(
        src_pdf,
        extraction=Extraction(
            units=("", "", ""),
            unit="page",
            extractor="pdfbackend+scan_pending",
            scan_empty_pages=(1, 2, 3),
        ),
    )
    hub.attach(doc_id, "kb", "kb_scan")
    with hub.connect() as conn:
        # Simulate legacy ir_source_meta lacking searchable_text_ratio
        conn.execute(
            "UPDATE ir_source_meta SET metadata_json=? WHERE doc_id=?",
            (
                json.dumps(
                    {
                        "extractor": "pdfbackend+scan_pending",
                        "scan_empty_pages": [1, 2, 3],
                        "unit_count": 3,
                    }
                ),
                doc_id,
            ),
        )

    # Legacy scan_pending metadata without searchable_text_ratio must NOT report full_text_ready:
    # - with outline -> smart_toc_ready
    readiness_with_outline = KnowledgeBaseManager._subject_and_readiness_fields(
        {},
        kb_dir,
        "kb_scan",
        status="ready",
        has_ready_provider=True,
    )
    assert readiness_with_outline.get("readiness_state") == "smart_toc_ready"
    assert (readiness_with_outline.get("searchable_text_ratio") or 0.0) < 0.05

    # - without outline -> scan_unindexed
    with hub.connect() as conn:
        conn.execute("DELETE FROM ir_outline WHERE doc_id=?", (doc_id,))
    readiness = KnowledgeBaseManager._subject_and_readiness_fields(
        {},
        kb_dir,
        "kb_scan",
        status="ready",
        has_ready_provider=True,
    )
    assert readiness.get("readiness_state") == "scan_unindexed"
    assert (readiness.get("searchable_text_ratio") or 0.0) < 0.05

    # Now simulate stale searchable_text_ratio=0.0 in DB followed by rich transcript upgrade + force_recompute=True
    with hub.connect() as conn:
        conn.execute(
            "UPDATE ir_source_meta SET metadata_json=? WHERE doc_id=?",
            (json.dumps({"searchable_text_ratio": 0.0, "scan_ocr_required": True}), doc_id),
        )
    rich = Extraction(
        units=(
            "Chapter 1 Probability spaces and axioms of Kolmogorov " * 10,
            "Chapter 2 Conditional probability and Bayes theorem " * 10,
            "Chapter 3 Random variables and expectations " * 10,
        ),
        unit="page",
        extractor="mineru",
    )
    hub.update_transcript(doc_id, rich)
    _ensure_source_meta_ratio(hub, doc_id, cache_engine="mineru", force_recompute=True)

    with hub.connect(read_only=True) as conn:
        updated_meta = json.loads(
            conn.execute("SELECT metadata_json FROM ir_source_meta WHERE doc_id=?", (doc_id,)).fetchone()[0]
        )
    assert float(updated_meta["searchable_text_ratio"]) >= 0.05
    assert updated_meta["scan_ocr_required"] is False


# ---------------------------------------------------------------------------
# 6. Hotfix 2 Backend — ModelCatalogService & secrets_vault Caching & Guards
# ---------------------------------------------------------------------------


def test_hotfix2_model_catalog_cache_hit_and_invalidation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from deeptutor.services.config.model_catalog import ModelCatalogService

    cat_path = tmp_path / "model_catalog.json"
    svc = ModelCatalogService(path=cat_path)
    first = svc.load()

    read_calls = 0
    orig_read = svc._read_existing_catalog

    def _spy_read() -> dict[str, Any] | None:
        nonlocal read_calls
        read_calls += 1
        return orig_read()

    monkeypatch.setattr(svc, "_read_existing_catalog", _spy_read)

    second = svc.load()
    third = svc.load()
    assert read_calls == 0, f"Expected cache hit with 0 disk reads, got {read_calls}"
    # Returned dict must be a deepcopy so caller mutation cannot poison cache
    second["services"]["llm"]["active_profile_id"] = "mutated-by-caller"
    assert third["services"]["llm"].get("active_profile_id") != "mutated-by-caller"

    # Mutate via save() -> must invalidate cache and reflect new content
    updated = dict(first)
    updated["marker"] = "after-save"
    svc.save(updated)
    reloaded = svc.load()
    assert reloaded.get("marker") == "after-save"


def test_hotfix2_secrets_vault_envelope_cache_eviction_and_tamper_guards(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from deeptutor.utils import secret_files, secrets_vault as vault

    home = tmp_path / "workspace"
    kek_path = tmp_path / "private" / "kek.json"
    monkeypatch.setenv("DEEPTUTOR_HOME", str(home))
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(home / "data"))
    monkeypatch.setenv("LUCERN_VAULT_PATH", str(kek_path))

    svc = vault.SecretsVault(kek_path)
    svc.add_passphrase_slot("f3-vault-test-phrase")

    # Warm cache with one read
    rev_before = svc.status()["kid"]
    _ = vault._read_envelope(kek_path)

    check_calls = 0
    orig_checked = vault.checked_private_path

    def _spy_checked(p: Path) -> Path:
        nonlocal check_calls
        check_calls += 1
        return orig_checked(p)

    monkeypatch.setattr(vault, "checked_private_path", _spy_checked)
    env_hit = vault._read_envelope(kek_path)
    assert env_hit is not None
    assert check_calls == 0, f"Expected cached _read_envelope to skip checked_private_path, got {check_calls}"

    # Verify deepcopy isolation on cached envelope
    env_hit["kid"] = "caller-tamper"
    assert vault._read_envelope(kek_path)["kid"] == rev_before

    # Lock / slot change / _publish must evict cache
    svc.add_passphrase_slot("f3-vault-test-phrase-2")
    assert vault._read_envelope(kek_path) is not None

    # Tampered envelope JSON on disk (with updated mtime/size) must fail validation
    kek_path.write_text("{corrupt-json", encoding="utf-8")
    with pytest.raises(vault.VaultIntegrityError):
        vault._read_envelope(kek_path)

    # Restore valid envelope, then test hardlink / junction rejection
    svc_reset = vault.SecretsVault(tmp_path / "private2" / "kek.json")
    svc_reset.add_passphrase_slot("phrase-2")
    hardlink = tmp_path / "private2" / "kek_hardlink.json"
    os.link(tmp_path / "private2" / "kek.json", hardlink)
    with pytest.raises(vault.SecretUnavailable):
        vault._read_envelope(hardlink)


# ---------------------------------------------------------------------------
# 7. Hotfix 3 — pacing.py Subject Isolation & kc_name_lookup Resolution
# ---------------------------------------------------------------------------


def test_hotfix3_pacing_due_cards_subject_isolation_and_kc_name_lookup(tmp_path: Path) -> None:
    from deeptutor.learning.models import (
        AtlasTopicV2,
        AtlasUnitV2,
        CurriculumPlanV2,
        KnowledgePoint,
        KnowledgeType,
        LearnerProfile,
        LearningModule,
        LearningProgress,
        WeeklyTelemetry,
    )
    from deeptutor.learning.pacing import (
        STUDY_GOAL_WEIGHTS,
        KstFrontierState,
        WeeklyPacingPlanner,
        collect_due_cards_from_progress,
    )
    from deeptutor.services.practice.closed_loop_engine.pedagogy import ensure_closed_loop_tables
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore
    from deeptutor.services.storage.sqlite_conn import open_sqlite

    # All 4 STUDY_GOAL_WEIGHTS intact
    assert set(STUDY_GOAL_WEIGHTS) == {"sync_class", "self_study", "remediate_gaps", "exam_sprint"}

    db_path = tmp_path / "pacing_isolation.db"
    SQLiteSessionStore(db_path=db_path)
    now = time.time()
    with open_sqlite(db_path) as conn:
        ensure_closed_loop_tables(conn)
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS cognitive_kcs (
                kc_id TEXT PRIMARY KEY,
                display_name TEXT
            )
            """
        )
        conn.execute(
            "INSERT OR REPLACE INTO cognitive_kcs (kc_id, display_name) VALUES (?, ?)",
            ("j_math.u01.t01.s1", "正负数与数轴认知"),
        )
        conn.execute(
            """
            INSERT OR IGNORE INTO sessions (id, title, created_at, updated_at)
            VALUES ('s1', 'Test Session', ?, ?)
            """,
            (now, now),
        )
        # Seed notebook entries:
        # 1) matching j_math card with mastery_path_id=''
        # 2) cross-subject u_calc card with mastery_path_id='' -> MUST NOT LEAK
        # 3) cross-subject h_math card with mastery_path_id='' & subject_id='h_math' -> MUST NOT LEAK
        for eid, kp_id, subj in (
            (101, "j_math.u01.t01.s1", "j_math"),
            (102, "u_calc.u01.t01.s1", ""),
            (103, "h_math.u01.t01.s1", "h_math"),
        ):
            conn.execute(
                """
                INSERT INTO notebook_entries (
                    id, session_id, origin_ref, question_id, question, question_type, options_json,
                    correct_answer, is_correct, knowledge_point_id, subject_id, mastery_path_id,
                    suppress_fsrs, created_at, updated_at
                ) VALUES (?, 's1', ?, ?, 'q', 'choice', '{}', 'A', 0, ?, ?, '', 0, ?, ?)
                """,
                (eid, f"ref_{eid}", f"q_{eid}", kp_id, subj, now, now),
            )
            conn.execute(
                """
                INSERT OR REPLACE INTO practice_review_state (entry_id, first_wrong_at, due_at, suspended, review_count)
                VALUES (?, ?, ?, 0, 1)
                """,
                (eid, now - 7200, now - 3600),
            )

    progress = LearningProgress(
        book_id="path_jmath_f3",
        name="初中数学",
        atlas_subject_id="j_math",
        modules=[
            LearningModule(
                id="j_math.u01",
                name="有理数",
                order=1,
                knowledge_points=[
                    KnowledgePoint(
                        id="j_math.u01.t01.s1",
                        name="正负数与数轴",
                        type=KnowledgeType.CONCEPT,
                        module_id="j_math.u01",
                        atlas_kc_id="j_math.u01.t01.s1",
                    )
                ],
            )
        ],
    )

    cards = collect_due_cards_from_progress(progress, practice_db_path=db_path, now=now)
    card_kcs = {c.kc_id for c in cards}
    assert "j_math.u01.t01.s1" in card_kcs
    assert "u_calc.u01.t01.s1" not in card_kcs, "Cross-subject u_calc due card leaked into j_math!"
    assert "h_math.u01.t01.s1" not in card_kcs, "Cross-subject h_math due card leaked into j_math!"

    # Also test kc_name_lookup never leaks raw kc_<hex> IDs into title_zh
    plan_v2 = CurriculumPlanV2(
        subject_id="j_math",
        discipline_family="math",
        grade_band="junior_high",
        units=[
            AtlasUnitV2(
                unit_id="j_math.u01",
                module_id="u01",
                order=1,
                name_zh="有理数",
                kc_tiers={"A": ["kc_9f8e7d6c5b4a"], "B": [], "C": []},
                recommended_hours=2.0,
                topics=[
                    AtlasTopicV2(
                        topic_id="j_math.u01.t01",
                        unit_id="j_math.u01",
                        title_zh="数轴与绝对值",
                        est_minutes=15,
                        sub_kc_ids=["j_math.u01.t01.s1"],
                    )
                ],
            )
        ],
    )
    weekly = WeeklyPacingPlanner().build_weekly_plan(
        plan_v2,
        LearnerProfile(study_goal="self_study", weekly_minutes_budget=180, study_days_per_week=5),
        KstFrontierState(m0_foundation_gaps=["kc_9f8e7d6c5b4a"]),
        cards,
        WeeklyTelemetry(),
        practice_db_path=db_path,
    )
    all_titles = [t.title_zh for d in weekly.days for t in d.tasks]
    assert all_titles
    for title in all_titles:
        assert not title.startswith("kc_"), f"Raw internal KC ID leaked into title_zh: {title}"


# ---------------------------------------------------------------------------
# 8. Hotfix 6 — j_math Exam Cheatsheet (Zero Calculus, Counts, KaTeX, Fields)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_hotfix6_j_math_exam_cheatsheet_zero_calculus_and_structured_fields(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from deeptutor.learning.atlas.loader import get_atlas_registry
    from deeptutor.learning.models import (
        KnowledgePoint,
        KnowledgeType,
        LearningModule,
        LearningProgress,
    )
    from deeptutor.learning.storage import LearningStore
    from deeptutor.services.path_service import PathService
    from deeptutor.services.practice.closed_loop_engine import rubric_and_staging

    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "data"))
    PathService.reset_instance()

    lstore = LearningStore()
    lstore.save(
        LearningProgress(
            book_id="path_jmath_cheat",
            name="初中数学",
            atlas_subject_id="j_math",
            modules=[
                LearningModule(
                    id="j_math.u01",
                    name="有理数与整式",
                    order=1,
                    knowledge_points=[
                        KnowledgePoint(
                            id="j_math.u01.t01.s1",
                            name="绝对值与相反数",
                            type=KnowledgeType.CONCEPT,
                            module_id="j_math.u01",
                            atlas_kc_id="j_math.u01.t01.s1",
                        )
                    ],
                )
            ],
        )
    )

    reg = get_atlas_registry()
    ensure_all_calls = 0
    orig_ensure_all = reg._ensure_all_subjects_loaded

    def _spy_ensure_all() -> None:
        nonlocal ensure_all_calls
        ensure_all_calls += 1
        return orig_ensure_all()

    monkeypatch.setattr(reg, "_ensure_all_subjects_loaded", _spy_ensure_all)

    db_path = tmp_path / "data" / "user" / "chat_history.db"
    sheet = await rubric_and_staging.generate_exam_cheatsheet(
        db_path,
        path_id="path_jmath_cheat",
        course_filter="j_math",
        language="zh",
    )

    assert ensure_all_calls == 0, "Exam cheatsheet must never load all 10 Atlas subjects"
    md = sheet["markdown"]
    for forbidden in ("求导", "积分", "换元", "洛必达", "泰勒", "微积分", "derivative", "integral"):
        assert forbidden not in md, f"j_math cheatsheet leaked calculus term '{forbidden}':\n{md}"

    # No backtick-wrapped KaTeX formulas
    assert "`$" not in md and "$`" not in md, f"KaTeX formula wrapped in backticks:\n{md}"

    # Structured fields present & matching counts
    assert sheet.get("subject_id") == "j_math"
    assert isinstance(sheet.get("metrics"), list) and len(sheet["metrics"]) == 3
    assert isinstance(sheet.get("redlines"), list) and len(sheet["redlines"]) == 3
    assert isinstance(sheet.get("formulas_and_mistakes"), list) and len(sheet["formulas_and_mistakes"]) >= 4
    assert isinstance(sheet.get("priority_kps"), list)

    # Section 1 heading count (if numeric, e.g. "3 条") matches actual redline items
    import re
    sec1_match = re.search(r"##\s*一、[^\n]*?(\d+)\s*条", md)
    if sec1_match:
        declared_cnt = int(sec1_match.group(1))
        assert declared_cnt == len(sheet["redlines"])

    # Also verify j_bio aliases cleanly with zero calculus leakage
    sheet_bio = await rubric_and_staging.generate_exam_cheatsheet(
        db_path,
        course_filter="j_bio",
        language="zh",
    )
    assert len(sheet_bio.get("redlines") or []) == 3
    for forbidden in ("求导", "积分", "换元", "洛必达", "泰勒", "微积分"):
        assert forbidden not in sheet_bio["markdown"]
