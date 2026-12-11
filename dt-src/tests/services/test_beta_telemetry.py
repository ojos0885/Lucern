"""Tests for R75 Phase 2 local beta funnel telemetry & redacted health export."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from deeptutor.api.routers import settings as settings_router
from deeptutor.api.routers.settings_domains import common as settings_common
from deeptutor.api.routers.settings_domains import diagnostics as settings_diagnostics
from deeptutor.services.settings.beta_telemetry import (
    SCHEMA_VERSION,
    build_beta_health_export,
    clear_beta_telemetry,
    record_beta_event,
    sanitize_event_meta,
)


def test_sanitize_event_meta_strips_pii_free_text_and_unknown_keys() -> None:
    dirty = {
        "mode": "BYOK",
        "provider": "siliconflow",
        "pack_id": "stem_math",
        "cards_reviewed": 12,
        "labs_enabled": False,
        "all_in_one_bound": True,
        "prompt": "Secret student essay about my personal life",
        "filename": "C:/Users/alice/secret_notes.pdf",
        "api_key": "sk-1234567890abcdef",
        "surface": "not_in_allowlist",
        "extra_random": "should disappear",
    }
    clean = sanitize_event_meta(dirty)
    assert clean == {
        "mode": "byok",
        "provider": "siliconflow",
        "pack_id": "stem_math",
        "cards_reviewed": 12,
        "labs_enabled": False,
        "all_in_one_bound": True,
    }


def test_funnel_milestones_and_retention_buckets_roundtrip(tmp_path: Path) -> None:
    db = tmp_path / "beta.sqlite3"
    t0 = 1_760_000_000.0
    record_beta_event("app_first_launch", occurred_at=t0, meta={"ui_language": "zh"}, db_path=db)
    record_beta_event(
        "onboarding_mode_selected",
        occurred_at=t0 + 18,
        status_code="byok",
        meta={"mode": "byok", "provider": "siliconflow"},
        db_path=db,
    )
    record_beta_event(
        "key_verified",
        occurred_at=t0 + 42,
        elapsed_ms=620,
        status_code="ok",
        meta={"provider": "siliconflow", "all_in_one_bound": True, "api_key": "sk-must-not-leak"},
        db_path=db,
    )
    record_beta_event(
        "first_review_completed",
        occurred_at=t0 + 115,
        meta={"cards_reviewed": 3, "study_style": "pure"},
        db_path=db,
    )
    # Simulate Day 1 and Day 7 active heartbeats
    record_beta_event("day_active_heartbeat", occurred_at=t0 + 1 * 86400 + 3600, db_path=db)
    record_beta_event("day_active_heartbeat", occurred_at=t0 + 7 * 86400 + 7200, db_path=db)

    report = build_beta_health_export(
        db_path=db,
        ui_language="zh",
        app_version="0.5.0-beta",
        active_provider="siliconflow",
        now_ts=t0 + 8 * 86400,
    )
    serialized = json.dumps(report, ensure_ascii=False)
    assert "sk-must-not-leak" not in serialized
    assert report["schema_version"] == SCHEMA_VERSION
    assert report["privacy_attestation"] == {
        "contains_chat_content": False,
        "contains_document_content": False,
        "contains_filenames": False,
        "contains_api_keys": False,
        "network_auto_upload": False,
    }
    assert report["environment"]["active_provider"] == "siliconflow"
    assert report["environment"]["install_age_days"] == 8
    assert report["funnel_milestones"]["key_verified"] is True
    assert report["funnel_milestones"]["seconds_to_key_verified"] == 42
    assert report["funnel_milestones"]["seconds_to_first_review"] == 115
    assert report["retention_summary"]["retained_d7"] is True
    assert report["retention_summary"]["retained_d14"] is False
    assert "D0" in report["retention_summary"]["day_buckets_hit"]
    assert "D1" in report["retention_summary"]["day_buckets_hit"]
    assert "D7" in report["retention_summary"]["day_buckets_hit"]

    removed = clear_beta_telemetry(db_path=db)
    assert removed == 6
    empty_report = build_beta_health_export(db_path=db, now_ts=t0 + 8 * 86400)
    assert empty_report["retention_summary"]["total_events"] == 0


def test_rejects_unknown_event_names(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="Unsupported beta telemetry event"):
        record_beta_event("upload_user_chat_log", db_path=tmp_path / "beta.sqlite3")


def test_settings_beta_telemetry_http_routes(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    db = tmp_path / "http_beta.sqlite3"
    monkeypatch.setattr(
        "deeptutor.services.settings.beta_telemetry.default_telemetry_db_path",
        lambda: db,
    )
    monkeypatch.setattr(settings_common, "load_ui_settings", lambda: {"language": "zh"})
    monkeypatch.setattr(
        settings_diagnostics, "_active_provider_binding_for_telemetry", lambda: "zhipu"
    )

    app = FastAPI()
    app.include_router(settings_router.router, prefix="/api/settings")

    with TestClient(app) as client:
        bad = client.post("/api/settings/beta-telemetry/event", json={"event_name": "evil_event"})
        assert bad.status_code == 422

        ok = client.post(
            "/api/settings/beta-telemetry/event",
            json={
                "event_name": "sample_pack_installed",
                "status_code": "sample",
                "meta": {
                    "pack_id": "humanities_reading",
                    "mode": "sample",
                    "chat_text": "NEVER STORED",
                },
            },
        )
        assert ok.status_code == 200
        assert ok.json()["event"]["meta"] == {"mode": "sample", "pack_id": "humanities_reading"}

        exported = client.get("/api/settings/beta-telemetry/export")
        assert exported.status_code == 200
        body = exported.json()
        assert "NEVER STORED" not in json.dumps(body)
        assert body["environment"]["active_provider"] == "zhipu"
        assert body["funnel_milestones"]["sample_pack_installed"] is True

        cleared = client.delete("/api/settings/beta-telemetry")
        assert cleared.status_code == 200
        assert cleared.json()["deleted"] == 1


def test_r80_operational_funnel_events_strictly_sanitized(tmp_path: Path) -> None:
    db = tmp_path / "r80_beta.sqlite3"
    ev1 = record_beta_event(
        "curated_pack_installed",
        status_code="ok",
        meta={"pack_id": "calculus_core", "surface": "practice", "filename": "secret.pdf"},
        db_path=db,
    )
    assert ev1["meta"] == {"pack_id": "calculus_core", "surface": "practice"}

    ev2 = record_beta_event(
        "webdav_sync_attempted",
        status_code="auth_error",
        meta={"sync_direction": "push", "surface": "settings", "password": "secret-app-password"},
        db_path=db,
    )
    assert ev2["meta"] == {"surface": "settings", "sync_direction": "push"}

    ev3 = record_beta_event(
        "lecture_blackboard_captured",
        status_code="ok",
        meta={"surface": "reading", "ocr_text": "NEVER LOGGED"},
        db_path=db,
    )
    assert ev3["meta"] == {"surface": "reading"}

    ev4 = record_beta_event("pdf_parse_fallback", status_code="unavailable", db_path=db)
    assert ev4["status_code"] == "unavailable"

    report = build_beta_health_export(db_path=db)
    serialized = json.dumps(report, ensure_ascii=False)
    assert "secret-app-password" not in serialized
    assert "NEVER LOGGED" not in serialized
    assert report["event_counts"]["webdav_sync_attempted"] == 1
    assert report["event_counts"]["curated_pack_installed"] == 1
