"""Backup selection, enumeration, and compatibility on real files and SQLite images."""

from contextlib import closing
import json
import os
from pathlib import Path
import shutil
import sqlite3
from types import SimpleNamespace
import uuid
import zipfile

import pytest

from deeptutor.multi_user import family_profiles, paths
from deeptutor.services.backup import engine, upgrade_snapshot
from deeptutor.services.diagnostics import sqlite_preflight
from deeptutor.services.path_service import get_path_service
from deeptutor.services.workspace import data_migration
from deeptutor.services.workspace.models import WorkspaceError
from tests.services.workspace.test_data_scope import account as account

LEDGERS = ("focus_ledger", "calc_drill")
MEMBERS = ("fp_12345678", "fp_abcd1234")


def write(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def database(path, *, version=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("PRAGMA user_version=1")
        db.execute("CREATE TABLE notes(body TEXT)")
        db.executemany("INSERT INTO notes VALUES (?)", [("one",), ("two",)])
        if version is not None:
            db.execute("CREATE TABLE lucern_store_versions(feature TEXT, version INT, updated_at REAL)")
            db.executemany("INSERT INTO lucern_store_versions VALUES (?, ?, 0)", [
                ("calc_drill", 1), ("focus_ledger", version),
            ])
    return path


def export(home, profile="full"):
    args = SimpleNamespace(home=str(home), out=None, profile=profile, no_secrets=False)
    assert engine.cmd_export(args) == 0
    return next((home / "backups").glob("*.zip"))


def restore_args(home, archive, into=None):
    return SimpleNamespace(
        home=str(home), zip=str(archive), apply=into is None, force=True, into=str(into) if into else None,
        stage=str(home / f"data.restore-stage-{uuid.uuid4()}"),
    )


def upgrade(home):
    return upgrade_snapshot.create_core_state_v2_snapshot(
        runtime_home=home, user_root=home.parent, runtime_id="test", now_ms=1770000000000,
        min_free_bytes=1,
    )


def seed(home):
    root = home / "data"
    for name in LEDGERS:
        database(root / "user/learning_profile" / f"{name}.sqlite3")
    for pid in MEMBERS:
        database(root / "users" / pid / "user/chat_history.db")
    write(root / "system/family_profiles.json", {
        "schema_version": 1, "active_profile_id": MEMBERS[0],
        "profiles": [{"id": pid, "name": "same display name"} for pid in MEMBERS],
    })
    write(root / "system/active_profile_ui.json", {"profile_id": MEMBERS[0]})
    database(root / "system/auth/session_handoff.sqlite3")
    outside = home.parent / "custom-attachments"
    write(outside / "never-copy.json", {"data": "private"})
    write(root / "user/settings/system.json", {"chat_attachment_dir": str(outside)})


@pytest.mark.parametrize("profile", ["full", "compact-learning", "upgrade"])
def test_empty_root_recovers_original_family_ids_and_learning_rows(tmp_path, monkeypatch, capsys, profile):
    home = tmp_path / "source"
    seed(home)
    dest = tmp_path / "new"
    root = dest / "data"
    if profile == "upgrade":
        result = upgrade(home)
        source = Path(result["backup"])
        manifest = json.loads((source / "backup-manifest.json").read_bytes())
        assert result["manifestSha256"] == engine.sha256(source / "backup-manifest.json")
        assert result["snapshotId"] == source.name == manifest["snapshotId"]
        # Materialize only the declared core-state entries into an empty tree.
        # The companion Node test runs the production exchange on a real snapshot.
        for entry in manifest["entries"]:
            assert entry["scope"] == "main"
            target = root / entry["dataRelPath"]
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source / entry["relPath"], target)
            assert engine.sha256(target) == entry["sha256"]
        assert result["external_attachments"]["included"] is False
    else:
        archive = export(home, profile)
        manifest = engine.read_manifest(archive)
        capsys.readouterr()
        args = restore_args(home, archive, dest)
        assert engine.cmd_prepare_restore(args) == 0
        summary = json.loads(capsys.readouterr().out)
        assert summary["external_attachments"]["included"] is False
        assert summary["unclaimed_family_profiles"] == []
        assert summary["family_profiles_sha256"] == engine.sha256(Path(args.stage) / engine.FAMILY_REGISTRY)
        assert all(f"user/learning_profile/{n}.sqlite3" in summary["required_databases"] for n in LEDGERS)
        assert engine.cmd_restore(args) == 0
    assert manifest["external_attachments"]["included"] is False
    assert not list(root.rglob("never-copy.json"))
    assert not (root / "system/active_profile_ui.json").exists()
    assert not (root / "system/auth/session_handoff.sqlite3").exists()
    monkeypatch.setattr(paths, "SYSTEM_ROOT", root / "system")
    monkeypatch.setattr(paths, "USERS_ROOT", root / "users")
    from deeptutor.services import auth

    monkeypatch.setattr(auth, "AUTH_ENABLED", False)
    monkeypatch.setattr(paths, "migrate_legacy_multi_user_tree", lambda: None)
    assert family_profiles.list_family_profiles()["active_profile_id"] == "local-admin"
    for pid in MEMBERS:
        request = SimpleNamespace(
            client=SimpleNamespace(host="127.0.0.1"), cookies={family_profiles.LOCAL_PROFILE_COOKIE: pid}
        )
        restored_user = family_profiles.resolve_local_family_user(request)
        assert restored_user.id == pid and restored_user.is_local_family_profile
        assert restored_user.scope.root == root / "users" / pid
        assert (restored_user.scope.root / "user/chat_history.db").exists()
    for name in LEDGERS:
        with closing(sqlite3.connect(root / "user/learning_profile" / f"{name}.sqlite3")) as db:
            assert db.execute("SELECT count(*) FROM notes").fetchone() == (2,)


def test_old_archive_reports_unclaimed_members_without_guessing(tmp_path, capsys):
    home = tmp_path / "source"
    seed(home)
    (home / "data/system/family_profiles.json").unlink()
    archive = export(home)
    old = tmp_path / "legacy.zip"
    with zipfile.ZipFile(archive) as src, zipfile.ZipFile(old, "w") as dst:
        for name in src.namelist():
            content = src.read(name)
            if name == "manifest.json":
                metadata = json.loads(content)
                metadata.pop("unclaimed_family_profiles", None)
                content = json.dumps(metadata).encode()
            dst.writestr(name, content)
    capsys.readouterr()
    args = restore_args(home, old, tmp_path / "new")
    assert engine.cmd_prepare_restore(args) == 0
    assert json.loads(capsys.readouterr().out)["unclaimed_family_profiles"] == list(MEMBERS)
    assert not (Path(args.stage) / engine.FAMILY_REGISTRY).exists()
    assert engine.cmd_restore(args) == 0
    assert "unclaimed_family_profiles" in capsys.readouterr().out


@pytest.mark.parametrize("invalid", ["duplicate", "bad_id", "schema"])
def test_invalid_registry_is_not_published(tmp_path, invalid):
    home = tmp_path / "src"
    ids = [MEMBERS[0], MEMBERS[0]] if invalid == "duplicate" else ["../bad" if invalid == "bad_id" else MEMBERS[0]]
    write(home / "data" / engine.FAMILY_REGISTRY, {
        "schema_version": 9 if invalid == "schema" else 1, "profiles": [{"id": pid} for pid in ids],
    })
    with pytest.raises(engine.BackupValidationError):
        export(home)
    with pytest.raises(engine.BackupValidationError):
        upgrade(home)
    assert not list((home / "backups").glob("*.zip"))
    assert not list((tmp_path / "backups").glob("before-*"))


def fail_scan(monkeypatch, path, *, nth=1):
    real = os.scandir
    calls = []

    def scan(root):
        if not isinstance(root, int) and Path(root) == path:
            calls.append(root)
            if len(calls) == nth:
                raise PermissionError("injected unreadable subtree")
        return real(root)

    monkeypatch.setattr(os, "scandir", scan)
    return calls


@pytest.mark.parametrize("mode", ["export", "freeze", "upgrade", "apply"])
def test_single_failed_enumeration_never_publishes_or_clears(tmp_path, monkeypatch, mode):
    home = tmp_path / "src"
    root = home / "data"
    item = write(root / "user/workspace/child/notes.json", {"v": "keep"})
    if mode == "apply":
        other = tmp_path / "other"
        write(other / "data/user/workspace/new.json", {})
        args = restore_args(home, export(other))
        monkeypatch.setattr(engine, "services_running", lambda *_: [])
    # Apply first checks the target, then checks the rollback source. Fail
    # specifically on the copy pass, after both successful safety walks.
    calls = fail_scan(monkeypatch, item.parent, nth=4 if mode == "apply" else 1)
    if mode == "apply":
        assert engine.cmd_restore(args) == 1
        assert not list((home / "backups").glob("pre-restore-*"))
        assert not (root / "user/workspace/new.json").exists()
    else:
        with pytest.raises(PermissionError, match="injected"):
            if mode == "freeze":
                engine.freeze_snapshot(root, tmp_path / "image", "full", lambda: None)
            elif mode == "upgrade":
                upgrade(home)
            else:
                export(home)
    assert calls and json.loads(item.read_bytes()) == {"v": "keep"}
    assert not list((home / "backups").glob("*.zip*"))
    assert not list((tmp_path / "backups").glob("before-*"))


@pytest.mark.parametrize("method", ["export", "move"])
def test_workspace_single_scandir_failure_keeps_source(account, monkeypatch, method):
    dest = account.create_workspace("Destination")["workspace_id"]
    item = write(get_path_service().get_book_dir() / "book_a/inputs.json", {})
    # First scan reads dependencies. The second is the inventory in preview.
    calls = fail_scan(monkeypatch, item.parent, nth=2)
    with pytest.raises((WorkspaceError, PermissionError), match="injected"):
        if method == "export":
            data_migration.export_data("", ["book"])
        else:
            data_migration.migrate_data("", dest, ["book"])
    assert len(calls) >= 2
    assert item.exists() and not list(data_migration._journal_root().glob("*/export.zip"))


@pytest.mark.parametrize("version", [None, 1, 99])
def test_feature_version_gate_is_shared_even_when_user_version_matches(tmp_path, monkeypatch, capsys, version):
    home = tmp_path / "home"
    db = database(home / "data/user/learning_profile/focus_ledger.sqlite3", version=version)
    archive = export(home)
    assert engine.read_manifest(archive)["db_schema_versions"]["user/learning_profile/focus_ledger.sqlite3"] == 1
    args = restore_args(home, archive)
    original = write(home / "data/user/workspace/live.json", {"keep": True})
    monkeypatch.setattr(engine, "services_running", lambda *_: [])
    before = engine.sha256(db)
    probe = sqlite_preflight._probe_database(db, deep=False)
    assert engine.sha256(db) == before
    if version == 99:
        assert probe["newer_schema"]["feature"] == "focus_ledger"
        assert engine.cmd_verify(args) == 1
        assert "focus_ledger" in capsys.readouterr().out
        with pytest.raises(engine.BackupValidationError, match="focus_ledger"):
            engine.cmd_prepare_restore(args)
        assert not Path(args.stage).exists()
        assert engine.cmd_restore(args) == 1
        assert original.exists() and engine.sha256(db) == before
        assert not list((home / "backups").glob("pre-restore-*"))
        assert engine.cmd_restore(restore_args(home, archive, tmp_path / "inspect")) == 0
    else:
        assert probe["newer_schema"] is None
        assert engine.cmd_verify(args) == engine.cmd_prepare_restore(args) == 0
        assert engine.cmd_restore(args) == 0
        assert not original.exists()


def test_nested_registered_workspace_and_file_alias_are_captured_once(tmp_path):
    home = tmp_path / "w"
    root = home / "data"
    managed = root / "user/workspaces/a"
    db = database(managed / ".deeptutor/data/user/chat_history.db")
    registry = root / "user/.runtime/workspaces.sqlite3"
    registry.parent.mkdir(parents=True)
    with closing(sqlite3.connect(registry)) as conn, conn:
        conn.execute("CREATE TABLE workspaces(id TEXT, payload TEXT)")
        conn.execute("INSERT INTO workspaces VALUES ('a',?)", (json.dumps({"root": str(managed)}),))
    os.link(db, db.with_name("copy.db"))
    result = upgrade(home)
    manifest = json.loads((Path(result["backup"]) / "backup-manifest.json").read_bytes())
    assert not manifest["external_workspaces"]
    assert manifest["workspace_discovery"][0]["reason"] == "main"
    assert result["checkpoint"]["checked"] == 2
    entries = [e for e in manifest["entries"] if e["dataRelPath"].endswith(".db")]
    assert len(entries) == 1 and entries[0]["scope"] == "main"
    with pytest.raises(FileExistsError):
        upgrade(home)
    assert result["manifestSha256"] == engine.sha256(Path(result["backup"]) / "backup-manifest.json")


@pytest.mark.parametrize("ledger", LEDGERS)
def test_invalid_ledger_cannot_be_omitted_or_published_as_plain_bytes(tmp_path, ledger):
    home = tmp_path / "src"
    write(home / "data/user/learning_profile" / f"{ledger}.sqlite3", {"truncated": True})
    with pytest.raises(engine.BackupValidationError, match="ledger"):
        export(home)
    with pytest.raises(engine.BackupValidationError, match="ledger"):
        upgrade(home)
    assert not list((home / "backups").glob("*.zip"))
    assert not list((tmp_path / "backups").glob("before-*"))
