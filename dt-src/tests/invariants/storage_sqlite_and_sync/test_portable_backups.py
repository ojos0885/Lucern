from __future__ import annotations

from contextlib import closing
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import zipfile

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from deeptutor.api.routers import backup
from deeptutor.runtime import launcher
from deeptutor.services.settings.beta_telemetry import record_beta_event
from tests.backup_v2_fixture import export_snapshot, restore_snapshot

ROOT = Path(__file__).resolve().parents[3]


def test_packaged_http_export_verify_restore_without_source_tools(tmp_path, monkeypatch):
    home = tmp_path / "runtime home"
    data = home / "data"
    settings = data / "user/settings"
    settings.mkdir(parents=True)
    source = settings / "model_catalog.json"
    source.write_text(json.dumps({"model": "local", "api_key": "fixture-key"}))
    note = data / "user/workspace/notebook/ideas.md"
    note.parent.mkdir(parents=True)
    note.write_text("An isolated learning note.")

    telemetry_path = settings / "beta_funnel_telemetry.sqlite3"
    record_beta_event("first_card_created", db_path=telemetry_path)
    private_paths = [
        "system/auth/session_handoff.sqlite3",
        "system/auth/session_handoff.sqlite3-wal",
        "user/settings/network-gateway/runtime/controller.yaml",
        "users/learner/user/settings/network-gateway/runtime/routes.bin",
    ]
    for relative in private_paths:
        item = data / relative
        item.parent.mkdir(parents=True, exist_ok=True)
        item.write_bytes(b"transient runtime state")

    monkeypatch.setenv("DEEPTUTOR_HOME", str(home))
    # Packaged Python must find the installed core even without the source
    # checkout on PYTHONPATH. Keep the restore drill and staging isolated.
    monkeypatch.delenv("PYTHONPATH", raising=False)
    # Match the shipped Electron process: Python must not import from cwd or a user site.
    monkeypatch.setenv("PYTHONSAFEPATH", "1")
    monkeypatch.setenv("PYTHONNOUSERSITE", "1")
    for name in ("TEMP", "TMP", "TMPDIR"):
        monkeypatch.setenv(name, str(tmp_path))

    app = FastAPI()
    app.include_router(backup.router, prefix="/api/settings/backup")
    with TestClient(app) as client:
        exported = client.post("/api/settings/backup/export")
        assert exported.status_code == 200, exported.text
        summary = exported.json()
        assert summary["no_secrets"]
        archive = home / "backups" / summary["file"]
        with zipfile.ZipFile(archive) as zipped:
            members = set(zipped.namelist())
            assert all("data/" + rel not in members for rel in private_paths)
            assert (
                json.loads(zipped.read("data/user/settings/model_catalog.json"))["api_key"]
                == "***REDACTED***"
            )
            assert (
                summary["counts"]["databases"]["user/settings/beta_funnel_telemetry.sqlite3"][
                    "beta_funnel_events"
                ]
                == 1
            )

        verify = client.post("/api/settings/backup/verify", json={"file": archive.name})
        assert verify.status_code == 200 and verify.json()["ok"], verify.text
        result = client.post("/api/settings/backup/restore", json={"file": archive.name})
        assert result.status_code == 200 and result.json()["ok"], result.text
        restored = Path(result.json()["restored_to"])
        assert restored.is_relative_to(tmp_path) and not restored.is_relative_to(home)
        assert result.json()["verification"]["verified_files"] == summary["files"]
        assert (restored / note.relative_to(data)).read_bytes() == note.read_bytes()
        with closing(sqlite3.connect(restored / telemetry_path.relative_to(data))) as db:
            assert db.execute("SELECT event_name FROM beta_funnel_events").fetchall() == [
                ("first_card_created",)
            ]

    assert json.loads(source.read_text())["api_key"] == "fixture-key"
    assert not (home / "tools").exists()


def test_source_cli_still_works_from_an_unrelated_directory(tmp_path):
    home = tmp_path / "cli home"
    (home / "data/user/settings").mkdir(parents=True)
    (home / "data/user/settings/interface.json").write_text('{"language":"en"}')
    command = [sys.executable, "-I", str(ROOT / "tools/dt-backup.py")]
    env = {**os.environ, "DEEPTUTOR_HOME": str(home), "TMPDIR": str(tmp_path)}
    subprocess.run([*command, "export", "--no-secrets"], env=env, cwd=tmp_path, check=True)
    (archive,) = (home / "backups").glob("*.zip")
    subprocess.run([*command, "verify", str(archive)], env=env, cwd=tmp_path, check=True)


def test_upgrade_paths_share_bundled_python_and_shutdown_deadlines():
    desktop = (ROOT / "apps/desktop/src/main.mjs").read_text(encoding="utf-8")
    assert "await backupForUpgrade(active)" in desktop
    assert "await backupForUpgrade(next)" in desktop
    backup = desktop.split("function backupForUpgrade(installed) {", 1)[1].split("\n}", 1)[0]
    assert "const { pythonPath, sourcePath } = runtimeBundleConfig(installed)" in backup
    assert (
        "createSafeUpgradeBackup({ runtimeHome, userRoot, runtimeId, pythonPath, sourcePath })"
        in backup
    )
    config = desktop.split("function runtimeBundleConfig(installed) {", 1)[1].split("\n}", 1)[0]
    assert (
        "bundleConfig(installed.destination, runtimeHome, installed.manifest.runtimeId," in config
    )
    force_ms = int(
        re.search(r"waitForExit\(exited, previous\.connected \? (\d+) : 1\)", desktop)[1]
    )
    safety_ms = int(re.search(r"const safetyExit = setTimeout\([^\n]+?, (\d+)\)", desktop)[1])
    assert 36_000 < force_ms < safety_ms
    assert 8 == launcher.BACKEND_GRACEFUL_SHUTDOWN_SECONDS < launcher.SHUTDOWN_GRACE_SECONDS


def test_backup_preserves_memory_journal_and_study_target(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # ── R23-HIGH-04: Portable .zip backup/restore preserves canonical v2 data/memory, data/learning_journal & practice_study_target.json ──
    v2_src_data = tmp_path / "source" / "data"
    v2_src_user = v2_src_data / "user"
    (v2_src_user / "workspace").mkdir(parents=True, exist_ok=True)
    (v2_src_user / "workspace" / "practice_study_target.json").write_text(
        '{"active_goal_tier":"L2_solid80","exam_date":"2026-12-20"}', encoding="utf-8"
    )
    (v2_src_data / "memory").mkdir(parents=True, exist_ok=True)
    (v2_src_data / "memory" / "USER.md").write_text(
        "# Learner Profile\nLoves real analysis.", encoding="utf-8"
    )
    (v2_src_data / "learning_journal").mkdir(parents=True, exist_ok=True)
    (v2_src_data / "learning_journal" / "journal.json").write_text(
        '{"entries":[{"note":"Solved epsilon-delta"}]}', encoding="utf-8"
    )

    archive, z_manifest = export_snapshot(v2_src_data.parent)
    arc_paths = {f["path"] for f in z_manifest["files"]}
    assert "data/user/workspace/practice_study_target.json" in arc_paths
    assert "data/memory/USER.md" in arc_paths
    assert "data/learning_journal/journal.json" in arc_paths
    assert z_manifest["profile"] == "full"

    v2_dst_data = tmp_path / "target" / "data"
    v2_dst_user = v2_dst_data / "user"
    restore_snapshot(archive, v2_dst_data)
    assert (v2_dst_user / "workspace" / "practice_study_target.json").is_file()
    assert "Loves real analysis." in (v2_dst_data / "memory" / "USER.md").read_text(
        encoding="utf-8"
    )
    assert "epsilon-delta" in (v2_dst_data / "learning_journal" / "journal.json").read_text(
        encoding="utf-8"
    )
