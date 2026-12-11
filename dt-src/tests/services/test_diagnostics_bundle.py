"""G21/G22 exercise the real bundle, its independent gate, and resource caps."""

import hashlib
import io
import json
import socket
import sqlite3
import zipfile

import pytest

from deeptutor.services.diagnostics import bundle
from deeptutor.services.diagnostics.local_doctor import run_local_doctor_self_heal_and_snapshot


def test_bundle_offline_readonly_with_telemetry_custom_names_and_log_tails(
    isolated_vault_paths, monkeypatch
):
    from deeptutor.runtime.home import get_runtime_data_root

    root = get_runtime_data_root()
    user = root / "user"
    settings = user / "settings"
    settings.mkdir(parents=True, exist_ok=True)
    (root / "knowledge_bases").mkdir()
    (root / "knowledge_bases/kb_config.json").write_text(
        json.dumps({"knowledge_bases": {"Individual notebook": {"status": "ready"}}}),
        encoding="utf-8",
    )
    (settings / "model_catalog.json").write_text(
        json.dumps(
            {
                "services": {
                    "llm": {
                        "profiles": [
                            {
                                "name": "Personal course label",
                                "api_key": "***REDACTED***",
                                "base_url": "https://account:secret@private-host.internal/secret-path",
                                "models": [{"model": "model-id"}],
                            }
                        ]
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    (settings / "integrations.json").write_text(
        json.dumps(
            {
                "turn_coordination": {
                    "backend": "redis",
                    "redis_url": "redis://:hidden@some-host.test/1",
                }
            }
        ),
        encoding="utf-8",
    )
    (user / "logs").mkdir()
    (user / "logs/deeptutor.jsonl").write_text(
        '{"level":"ERROR","message":"timeout Individual notebook /home/private/owner@example.org"}\n',
        encoding="utf-8",
    )
    with sqlite3.connect(user / "usage.sqlite3") as db:
        db.execute("CREATE TABLE beta_funnel_events (event_name TEXT)")
        db.executemany(
            "INSERT INTO beta_funnel_events VALUES (?)", [("app_first_launch",), ("private-label",)]
        )
    db.close()
    files = {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}
    calls = []

    def offline(*args, **kwargs):
        calls.append(1)
        raise AssertionError("diagnostics opened a socket")

    monkeypatch.setattr(socket.socket, "connect", offline)
    monkeypatch.setattr(socket, "create_connection", offline)
    b = bundle.DiagnosticsBundleBuilder(data_root=root)
    preview = b.preview(desktop_log_tail="WARN retry owner@example.org 192.168.8.9")
    preview_members = {m["name"]: m["content"] for m in preview["members"]}
    assert preview["redaction_gate"]["zero_leak_verified"]
    assert "kb_1" in preview_members["checks/readiness.json"]
    config = json.loads(preview_members["config/sanitized_snapshot.json"])
    assert config["models"]["llm"][0]["credential_configured"] is False
    assert config["models"]["llm"][0]["model_ids"] == ["model-id"]
    assert json.loads(preview_members["telemetry/beta_health.json"])["event_counts"] == {
        "app_first_launch": 1
    }
    assert "timeout" in preview_members["logs/backend_tail.jsonl"]
    assert "retry" in preview_members["logs/desktop_runtime_tail.log"]
    private_values = (
        "Individual notebook",
        "private-label",
        "Personal course label",
        "secret-path",
        "owner@example.org",
        "private-host.internal",
        "192.168.8.9",
        str(root),
    )
    assert not any(value in "".join(preview_members.values()) for value in private_values)
    name, data = b.export(include_beta_telemetry=False, include_logs=False)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        members = set(archive.namelist())
        assert name.startswith("lucern-diagnostics-")
        assert not any(n.startswith(("telemetry/", "logs/")) for n in members)
        manifest = json.loads(archive.read("manifest.json"))
        assert {m["name"] for m in manifest["members"]} == members - {"manifest.json"}
        for member in manifest["members"]:
            payload = archive.read(member["name"])
            assert len(payload) == member["size"]
            assert hashlib.sha256(payload).hexdigest() == member["sha256"]
    assert calls == []
    assert {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()} == files


@pytest.mark.parametrize(
    "residue",
    [
        "sk-proj-" + "a" * 24,
        "lucern-vault:v1:12345678:xxxx",
        "private-person@example.org",
        "/home/private-reader/paper",
        "redis://:secret@internal",
        "192.168.8.42",
        "S-1-5-21-123-12-34-1001",
        "AA:BC:CD:DE:EF:F0",
    ],
)
def test_independent_gate_cancels_archive_after_first_pass_fault(
    isolated_vault_paths, monkeypatch, residue
):
    from deeptutor.services.diagnostics import bundle_checks

    monkeypatch.setattr(bundle_checks, "environment_summary", lambda _: {"probe": residue})
    monkeypatch.setattr(bundle.DiagnosticsRedactionGate, "scrub", lambda self, member, value: value)
    opened = []
    monkeypatch.setattr(zipfile, "ZipFile", lambda *args, **kwargs: opened.append(True))
    with pytest.raises(bundle.DiagnosticsRedactionGateError) as fail:
        bundle.DiagnosticsBundleBuilder().export()
    assert fail.value.code == "diagnostics_redaction_gate_blocked"
    assert fail.value.member_name == "system/environment.json"
    assert residue not in str(fail.value)
    assert not opened


def test_readonly_sqlite_never_creates_or_mutates_state(tmp_path):
    db = tmp_path / "missing" / "chat.db"
    result = run_local_doctor_self_heal_and_snapshot(db, apply_safe_heal=False, rerank_health={})
    assert result["sqlite"]["quick_check"] == "not_present" and not db.parent.exists()
    db.parent.mkdir()
    with sqlite3.connect(db) as conn:
        conn.execute("CREATE TABLE local(value)")
    conn.close()
    before = db.read_bytes()
    result = run_local_doctor_self_heal_and_snapshot(db, apply_safe_heal=False, rerank_health={})
    assert result["sqlite"]["quick_check"] == "ok"
    assert db.read_bytes() == before and list(db.parent.iterdir()) == [db]


def test_provider_sees_only_fixed_member_and_builder_enforces_limits(
    isolated_vault_paths, monkeypatch
):
    from deeptutor.services.diagnostics import bundle_checks

    monkeypatch.setattr(bundle, "_PROVIDERS", {})
    monkeypatch.setattr(bundle_checks, "environment_summary", lambda _: {})
    monkeypatch.setattr(
        bundle_checks, "collect_checks", lambda *_: [("checks/local_doctor.json", {})]
    )
    bundle.register_diagnostics_provider(
        "resource_guard", lambda: {"state": "NORMAL", "bytes": 1024}
    )
    b = bundle.DiagnosticsBundleBuilder()
    members = b.preview()["members"]
    local = next(
        json.loads(m["content"]) for m in members if m["name"] == "checks/local_doctor.json"
    )
    assert local["providers"]["resource_guard"] == {"state": "normal", "bytes": 1024}
    with pytest.raises(ValueError):
        bundle.register_diagnostics_provider("../../settings", lambda: {})
    with pytest.raises(bundle.DiagnosticsLimitError):
        b.export(desktop_log_tail="x" * (bundle.MAX_TAIL + 1))
    monkeypatch.setattr(bundle, "MAX_ZIP", 5)
    with pytest.raises(bundle.DiagnosticsLimitError):
        b.export()
    monkeypatch.setattr(bundle, "MAX_RAW", 5)
    with pytest.raises(bundle.DiagnosticsLimitError):
        b.preview()
