"""AST boundary gate enforcing SQLite connect_sqlite() convergence (ADR-A2 §3.3)."""

from __future__ import annotations

import ast
from pathlib import Path

DT_SRC_ROOT = Path(__file__).resolve().parents[2]
PACKAGE_ROOT = DT_SRC_ROOT / "deeptutor"

# Core high-frequency write stores + doctor converged in ADR-A2 Wave 1: strictly 0 bare calls.
CONVERGED_CORE_MODULES: frozenset[str] = frozenset(
    {
        "deeptutor/services/session/sqlite_store/connection.py",
        "deeptutor/reading/catalog_store.py",
        "deeptutor/learning/storage.py",
        "deeptutor/reading/bilingual_translate.py",
        "deeptutor/reading/vision_ocr.py",
        "deeptutor/services/storage/store_registry.py",
        "deeptutor/services/workspace/catalog.py",
        "deeptutor/services/deterministic_sync.py",
        "deeptutor/services/practice/storage.py",
        "deeptutor/services/doc_hub/catalog.py",
        "deeptutor/services/llm/usage_ledger.py",
        "deeptutor/services/diagnostics/local_doctor.py",
    }
)

# Low-level SQLite infrastructure / offline recovery tools legitimately calling sqlite3.connect directly.
INFRA_EXEMPT_MODULES: frozenset[str] = frozenset(
    {
        "deeptutor/services/storage/sqlite_conn.py",
        "deeptutor/services/diagnostics/sqlite_preflight.py",
        "deeptutor/services/diagnostics/cloud_sync_detector.py",
        "deeptutor/services/backup/upgrade_snapshot.py",
        "deeptutor/services/backup/engine.py",
    }
)

# Strict file-level ratchet for remaining legacy modules: ZERO new bare sqlite3.connect() permitted anywhere.
LEGACY_BARE_CONNECT_RATCHET: dict[str, int] = {
    "deeptutor/api/routers/practice/core_routes.py": 1,
    "deeptutor/api/routers/study_retests.py": 1,
    "deeptutor/eval/budget.py": 3,
    "deeptutor/eval/dimensions/pedagogy.py": 1,
    "deeptutor/eval/real_eval.py": 1,
    "deeptutor/knowledge/marginnote_import.py": 1,
    "deeptutor/learning/assessment.py": 1,
    "deeptutor/learning/migration.py": 2,
    "deeptutor/multi_user/session_handoff.py": 1,
    "deeptutor/reading/bilinks.py": 3,
    "deeptutor/reading/media_worker.py": 1,
    "deeptutor/reading/refresh.py": 1,
    "deeptutor/reading/store.py": 1,
    "deeptutor/services/cognition/migration.py": 1,
    "deeptutor/services/learning/proposal_store.py": 1,
    "deeptutor/services/llm/turn_performance.py": 2,
    "deeptutor/services/memory/snapshot/adapters.py": 3,
    "deeptutor/services/model_router/runtime.py": 1,
    "deeptutor/services/onboarding/trial_quota.py": 1,
    "deeptutor/services/practice/card_inbox.py": 3,
    "deeptutor/services/practice/chapter_checkpoint.py": 5,
    "deeptutor/services/practice/closed_book.py": 3,
    "deeptutor/services/practice/closed_loop_engine/diagnostics.py": 1,
    "deeptutor/services/practice/closed_loop_engine/micro_checks.py": 2,
    "deeptutor/services/practice/closed_loop_engine/pedagogy.py": 1,
    "deeptutor/services/practice/closed_loop_engine/rubric_and_staging.py": 7,
    "deeptutor/services/practice/ecosystem_sync.py": 3,
    "deeptutor/services/practice/encoding_ladder.py": 6,
    "deeptutor/services/practice/exam_triage.py": 1,
    "deeptutor/services/practice/exporter.py": 1,
    "deeptutor/services/practice/importing.py": 1,
    "deeptutor/services/practice/learner_model.py": 9,
    "deeptutor/services/practice/question_harvester.py": 8,
    "deeptutor/services/practice/reminders.py": 3,
    "deeptutor/services/practice/tutor_guard.py": 5,
    "deeptutor/services/rag/doc_fts.py": 2,
    "deeptutor/services/rag/fts_schema.py": 2,
    "deeptutor/services/rag/preflight.py": 1,
    "deeptutor/services/settings/beta_telemetry.py": 2,
    "deeptutor/services/settings/billing_report.py": 1,
    "deeptutor/services/settings/provider_funds_usage.py": 1,
    "deeptutor/services/web_source/repository.py": 1,
    "deeptutor/services/workspace/data_migration.py": 11,
    "deeptutor/services/workspace/dependencies.py": 4,
    "deeptutor/services/workspace/session_move.py": 1,
    "deeptutor/services/workspace/session_transfer.py": 1,
    "deeptutor/tarn_core/cognition.py": 1,
}


def _count_bare_sqlite_connects(file_path: Path) -> int:
    tree = ast.parse(file_path.read_text(encoding="utf-8-sig"))
    count = 0
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "connect"
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "sqlite3"
        ):
            count += 1
    return count


def test_core_sqlite_modules_have_zero_bare_connect_calls() -> None:
    violations: list[str] = []
    for rel in sorted(CONVERGED_CORE_MODULES):
        path = DT_SRC_ROOT / rel
        assert path.is_file(), f"Missing core module: {rel}"
        count = _count_bare_sqlite_connects(path)
        if count > 0:
            violations.append(f"{rel}: {count} bare sqlite3.connect() call(s)")
    assert not violations, "Core SQLite stores must use connect_sqlite():\n" + "\n".join(violations)


def test_no_new_bare_sqlite_connect_calls_across_production_code() -> None:
    violations: list[str] = []
    for path in sorted(PACKAGE_ROOT.rglob("*.py")):
        rel = path.relative_to(DT_SRC_ROOT).as_posix()
        if rel in INFRA_EXEMPT_MODULES:
            continue
        count = _count_bare_sqlite_connects(path)
        if count == 0:
            continue
        allowed = LEGACY_BARE_CONNECT_RATCHET.get(rel, 0)
        if count > allowed:
            violations.append(
                f"{rel}: found {count} bare sqlite3.connect() calls (ratchet cap={allowed}); use connect_sqlite() instead"
            )
    assert not violations, "SQLite connection AST ratchet tripped:\n" + "\n".join(violations)
