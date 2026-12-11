"""Tests for M4 WP-16: Beta Telemetry v2, RL-6 Release-Gate Evaluator & RC Brand Hygiene."""

from __future__ import annotations

import json
from pathlib import Path
import re

from deeptutor.services.settings.beta_telemetry import (
    SCHEMA_VERSION,
    build_beta_health_export,
    evaluate_beta_cohort_gates,
    record_beta_event,
    sanitize_event_meta,
)

REPO_ROOT = Path(__file__).resolve().parents[3]


def test_m4_beta_telemetry_records_grounded_qa_ollama_and_cost_safely(tmp_path: Path) -> None:
    db = tmp_path / "m4_beta.sqlite3"
    t0 = 1_765_000_000.0
    record_beta_event("app_first_launch", occurred_at=t0, meta={"ui_language": "zh"}, db_path=db)
    record_beta_event(
        "ollama_local_verified",
        occurred_at=t0 + 25,
        status_code="ok",
        meta={"mode": "local_ollama", "provider": "ollama", "api_key": "sk-never"},
        db_path=db,
    )
    record_beta_event(
        "first_material_imported",
        occurred_at=t0 + 60,
        status_code="ok",
        meta={"surface": "reading", "filename": "secret_exam.pdf"},
        db_path=db,
    )
    for i in range(3):
        record_beta_event(
            "grounded_qa_turn",
            occurred_at=t0 + 90 + i * 30,
            status_code="ok",
            meta={
                "surface": "chat",
                "turn_llm_calls": 1,
                "ttft_ms": 1400 + i * 200,
                "estimated_cost_cny_cents": 8,
                "prompt": "NEVER STORE USER QUESTION",
            },
            db_path=db,
        )
    record_beta_event(
        "first_grounded_qa_completed",
        occurred_at=t0 + 180,
        status_code="ok",
        meta={"surface": "chat"},
        db_path=db,
    )
    record_beta_event(
        "formula_self_healed",
        occurred_at=t0 + 240,
        status_code="ok",
        meta={"surface": "reading"},
        db_path=db,
    )
    record_beta_event("day_active_heartbeat", occurred_at=t0 + 7 * 86400, db_path=db)
    record_beta_event("day_active_heartbeat", occurred_at=t0 + 14 * 86400, db_path=db)

    export = build_beta_health_export(
        db_path=db,
        ui_language="zh",
        app_version="1.0.0-rc1",
        active_provider="ollama",
        now_ts=t0 + 14 * 86400 + 600,
    )
    blob = json.dumps(export, ensure_ascii=False)
    assert "sk-never" not in blob
    assert "secret_exam.pdf" not in blob
    assert "NEVER STORE USER QUESTION" not in blob
    assert export["schema_version"] == SCHEMA_VERSION == "lucern.beta_health.v2"
    assert export["environment"]["active_provider"] == "ollama"
    assert export["funnel_milestones"]["d0_activated"] is True
    assert export["funnel_milestones"]["grounded_qa_turns"] == 3
    assert export["m4_quality_metrics"]["avg_turn_llm_calls"] == 1.0
    assert export["m4_quality_metrics"]["p50_ttft_ms"] == 1600
    assert export["m4_quality_metrics"]["formula_self_healed_pages"] == 1
    assert export["m4_quality_metrics"]["estimated_monthly_cost_cny"] is not None
    assert export["retention_summary"]["retained_d7"] is True
    assert export["retention_summary"]["retained_d14"] is True


def test_sanitize_clamps_m4_numeric_bounds() -> None:
    clean = sanitize_event_meta(
        {
            "provider": "ollama",
            "mode": "local_ollama",
            "turn_llm_calls": 999,
            "ttft_ms": -50,
            "estimated_cost_cny_cents": 250,
            "chat_body": "strip me",
        }
    )
    assert clean == {
        "provider": "ollama",
        "mode": "local_ollama",
        "turn_llm_calls": 20,
        "ttft_ms": 0,
        "estimated_cost_cny_cents": 250,
    }


def _make_cohort_export(
    *,
    activated: bool,
    install_age_days: int,
    retained_d7: bool,
    retained_d14: bool,
    monthly_cost_cny: float | None,
    schema_version: str = SCHEMA_VERSION,
) -> dict:
    return {
        "schema_version": schema_version,
        "environment": {"install_age_days": install_age_days},
        "funnel_milestones": {
            "d0_activated": activated,
            "first_material_imported": activated,
            "first_grounded_qa_completed": activated,
        },
        "m4_quality_metrics": {
            "avg_turn_llm_calls": 1.2,
            "p50_ttft_ms": 1800,
            "estimated_monthly_cost_cny": monthly_cost_cny,
        },
        "retention_summary": {
            "retained_d7": retained_d7,
            "retained_d14": retained_d14,
        },
    }


def test_evaluate_beta_cohort_gates_locks_wp17_until_real_50_user_cohort_clears_all_gates() -> None:
    # 1. Under 50 real users -> strictly locked (insufficient_cohort)
    small = [
        _make_cohort_export(
            activated=True, install_age_days=14, retained_d7=True, retained_d14=True, monthly_cost_cny=9.0
        )
        for _ in range(12)
    ]
    res_small = evaluate_beta_cohort_gates(small, nps_score=55.0)
    assert res_small["status"] == "insufficient_cohort"
    assert res_small["wp17_unlocked"] is False
    assert res_small["gates"]["cohort_size"]["passed"] is False

    # 2. 60 real users clearing ALL 5 gates (including mixed v1/v2 exports) -> WP-17 unlocked!
    passing_cohort = [
        _make_cohort_export(
            activated=(i < 45),  # 75% >= 65%
            install_age_days=14,
            retained_d7=(i < 24),  # 40% >= 25%
            retained_d14=(i < 15),  # 25% >= 18%
            monthly_cost_cny=11.5,  # <= 15.0
            schema_version="tarn.beta_health.v1" if i % 5 == 0 else SCHEMA_VERSION,
        )
        for i in range(60)
    ]
    res_pass = evaluate_beta_cohort_gates(passing_cohort, nps_score=46.0)
    assert res_pass["status"] == "go_wp17_unlocked"
    assert res_pass["wp17_unlocked"] is True
    assert all(g["passed"] for g in res_pass["gates"].values())

    # 3. 60 users failing monthly cost (> ¥15) OR missing NPS -> strictly locked (no_go_gate_failed)
    expensive = [
        _make_cohort_export(
            activated=True, install_age_days=14, retained_d7=True, retained_d14=True, monthly_cost_cny=22.4
        )
        for _ in range(60)
    ]
    res_cost_fail = evaluate_beta_cohort_gates(expensive, nps_score=50.0)
    assert res_cost_fail["status"] == "no_go_gate_failed"
    assert res_cost_fail["wp17_unlocked"] is False
    assert res_cost_fail["gates"]["avg_monthly_cost_cny"]["passed"] is False

    res_no_nps = evaluate_beta_cohort_gates(passing_cohort, nps_score=None)
    assert res_no_nps["wp17_unlocked"] is False
    assert res_no_nps["gates"]["nps_score"]["status"] == "pending_nps_survey"


def test_rc_brand_hygiene_zero_legacy_tarn_or_fangtang_in_user_facing_locales() -> None:
    """Verify en/zh display values contain zero unbranded legacy Tarn/方塘 strings."""
    protocol_allow = (
        "<!-- tarn",
        "lucern-review-reminders.ics",
        "#tarn-pair",
        "<vault>/TARN/Papers/",
        "tarn-study-pack/v1",
    )
    forbidden = re.compile(r"(?i)\btarn\b|方塘")
    for lang in ("en", "zh"):
        locale_path = REPO_ROOT / "dt-src" / "web" / "locales" / lang / "app.json"
        data = json.loads(locale_path.read_text(encoding="utf-8"))
        offenders = []
        for key, value in data.items():
            if not isinstance(value, str):
                continue
            if any(marker in value for marker in protocol_allow):
                continue
            if forbidden.search(value):
                offenders.append((key, value))
        assert offenders == [], f"Legacy Tarn/方塘 display values remain in {lang}/app.json: {offenders}"
