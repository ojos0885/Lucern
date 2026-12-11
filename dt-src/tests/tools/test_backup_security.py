"""Backup trust-boundary regressions. All homes, ZIPs and restores are synthetic."""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import stat
import struct
import sys
import zipfile

import pytest

from deeptutor.services.backup import engine


@pytest.fixture
def backup(tmp_path, monkeypatch):
    path = Path(os.environ.get("DT_BACKUP_SCRIPT", engine.__file__))
    spec = importlib.util.spec_from_file_location("dt_backup_regression", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    temporary = tmp_path / "private-temp"
    temporary.mkdir()
    monkeypatch.setattr(module.tempfile, "tempdir", str(temporary))
    monkeypatch.setattr(module, "services_running", lambda home: [])
    return module


def write(path: Path, data=b"sample"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


@pytest.mark.parametrize("kind", ["newer_app","future_epoch","library","mastery"])
def test_future_data_refused_before_copying(backup,tmp_path,monkeypatch,kind):
    home=tmp_path/"install";staged=tmp_path/"staged"
    rel="user/workspace/library/library.db"
    path=staged/rel;path.parent.mkdir(parents=True)
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE mastery_schema_migrations(name TEXT)")
        if kind=="library":db.execute("PRAGMA user_version=99")
        if kind=="mastery":db.execute("INSERT INTO mastery_schema_migrations VALUES ('future_irreversible')")
    manifest={"app":{"deeptutor":"9.0.0" if kind=="newer_app" else "1.6.15"},"counts":{"databases":{rel:{}}}}
    if kind == "future_epoch":
        manifest["minimum_data_reader"] = backup.DATA_READER + 1
    monkeypatch.setattr(backup,"app_version",lambda h:"1.7.2")
    with pytest.raises(backup.BackupValidationError):backup._check_restore_compatibility(staged,manifest,home)
    assert not home.exists()


def test_live_restore_rejects_unlisted_future_database_before_snapshot(backup,tmp_path):
    library=tmp_path/"newer.db"
    with sqlite3.connect(library) as db:
        db.execute("CREATE TABLE files(id INTEGER PRIMARY KEY)")
        db.execute("PRAGMA user_version=42")
    archive=make_zip(tmp_path/"future.zip",[("data/user/workspace/library/library.db",library.read_bytes())])
    sentinel=write(tmp_path/"home/data/user/workspace/note.txt",b"original note")
    assert backup.cmd_restore(restore_args(tmp_path,archive,apply=True))==1
    assert sentinel.read_bytes()==b"original note"
    assert not list((tmp_path/"home/backups").glob("pre-restore-*"))


@pytest.mark.parametrize("kind", ["flat", "hnsw"])
def test_binary_faiss_index_export_keeps_bytes_and_redacts_settings(backup, tmp_path, kind):
    magic = b"IxFI" if kind == "flat" else b"IHNf"
    raw = struct.pack("<4sIq", magic, 4, 2) + b"\x00" * 61
    rel = "knowledge_bases/教材/version-2/default__vector_store.json"
    path = write(tmp_path / rel, raw)
    assert backup._redacted_payload(path, rel) is None
    assert path.read_bytes() == raw
    settings = write(tmp_path / "settings/config.json", b'{"api_key":"secret"}')
    assert b'secret' not in backup._redacted_payload(settings, "settings/config.json")
    with pytest.raises(backup.BackupValidationError):
        backup._redacted_payload(path, "settings/default__vector_store.json")


def test_malformed_binary_vector_index_and_unknown_json_fail_closed(backup, tmp_path):
    rel = "knowledge_bases/book/version-2/default__vector_store.json"
    path = write(tmp_path / rel, b"IxFIinvalid")
    with pytest.raises(backup.BackupValidationError, match="Cannot validate binary"):
        backup._redacted_payload(path, rel)
    # Invalid dimension (0 and > 65536) and truncated IxFI payload must fail closed.
    for bad in [
        struct.pack("<4sIq", b"IxFI", 0, 1) + b"\x00" * 64,
        struct.pack("<4sIq", b"IxFI", 70000, 1) + b"\x00" * 64,
        struct.pack("<4sIq", b"IxFI", 4, 10) + b"\x00" * 32,
    ]:
        path.write_bytes(bad)
        with pytest.raises(backup.BackupValidationError, match="Cannot validate binary"):
            backup._redacted_payload(path, rel)
    path.write_bytes(b"unknown\xff")
    with pytest.raises(backup.BackupValidationError, match="Cannot parse structured"):
        backup._redacted_payload(path, rel)


def make_zip(path, entries=None, *, manifest_change=None, added=(), omitted=(), modified=None):
    entries = entries if entries is not None else [("data/user/workspace/lesson.txt", b"lesson")]
    manifest = {
        "schema": 1, "tool": "dt-backup", "created_at": "2026-10-30",
        "app": {"data_root": "C:/old-home/data", "deeptutor": "test"},
        "counts": {}, "learning_counts": {}, "files": [
            {"path": name, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
            for name, data in entries
        ], "total_bytes": sum(len(data) for _, data in entries),
    }
    if manifest_change:
        manifest_change(manifest)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in entries:
            if name not in omitted:
                archive.writestr(name, (modified or {}).get(name, data))
        for name, data in added:
            archive.writestr(name, data)
        archive.writestr("manifest.json", json.dumps(manifest))
    return path


def restore_args(tmp_path, archive, *, apply=False, into=None):
    return argparse.Namespace(home=str(tmp_path / "home"), zip=str(archive),
                              apply=apply, into=str(into) if into else None, force=True)


@pytest.mark.parametrize("unsafe", [
    "../escape.txt", "data/../../escape.txt", "/escape.txt", "C:/escape.txt", "C:escape.txt",
    "\\\\server\\share\\escape.txt", "data\\..\\escape.txt", "data/./escape.txt",
    "data//escape.txt", "data/aux.txt", "data/name.", "data/name ", "data/stream:ads", "data/line\nbreak",
])
def test_unsafe_member_rejected_before_any_extraction(backup, tmp_path, unsafe):
    archive = make_zip(tmp_path / "unsafe.zip", added=[(unsafe, b"evil")])
    destination = tmp_path / "untouched"
    with pytest.raises(backup.BackupValidationError):
        backup.extract(archive, destination)
    assert not destination.exists()
    assert not (tmp_path / "escape.txt").exists()


@pytest.mark.parametrize("names", [
    ["data/user/a", "data/user/a"], ["data/user/a", "data/user/A"],
    ["data/user/a", "data/user/a/child"], ["data/user/a", "data/USER/a/child"],
    ["data/user/caf\u00e9", "data/user/cafe\u0301"],
])
def test_member_alias_or_file_directory_conflicts(backup, tmp_path, names):
    with pytest.warns(UserWarning) if names[0] == names[1] else __import__('contextlib').nullcontext():
        archive = make_zip(tmp_path / "collision.zip", [(name, b"x") for name in names])
    with pytest.raises(backup.BackupValidationError):
        backup.extract(archive, tmp_path / "destination")
    assert not (tmp_path / "destination").exists()


@pytest.mark.parametrize("attributes", [(stat.S_IFLNK | 0o777) << 16, (stat.S_IFIFO | 0o600) << 16, 0x400])
def test_links_reparse_and_special_zip_members(backup, tmp_path, attributes):
    entry = zipfile.ZipInfo("data/user/workspace/link")
    entry.create_system = 3
    entry.external_attr = attributes
    archive = make_zip(tmp_path / "link.zip", added=[(entry, b"../../outside")])
    with pytest.raises(backup.BackupValidationError):
        backup.extract(archive, tmp_path / "destination")
    assert not (tmp_path / "destination").exists()


@pytest.mark.parametrize("mutation", ["changed", "missing", "extra", "wrong-size", "wrong-total", "duplicate-manifest", "counts-traversal", "kb-traversal", "empty-root", "runtime-target"])
def test_integrity_failure_keeps_apply_target_untouched(backup, tmp_path, mutation, monkeypatch):
    options = {}
    if mutation == "changed":
        options["modified"] = {"data/user/workspace/lesson.txt": b"tamper"}
    elif mutation == "missing":
        options["omitted"] = ["data/user/workspace/lesson.txt"]
    elif mutation == "extra":
        options["added"] = [("data/user/workspace/extra.txt", b"extra")]
    elif mutation == "wrong-size":
        options["manifest_change"] = lambda m: m["files"][0].update(size=999)
    elif mutation == "wrong-total":
        options["manifest_change"] = lambda m: m.update(total_bytes=999)
    elif mutation == "duplicate-manifest":
        options["manifest_change"] = lambda m: m["files"].append(dict(m["files"][0]))
    elif mutation == "counts-traversal":
        options["manifest_change"] = lambda m: m["counts"].update(databases={"../outside.sqlite": {"sessions": 1}})
    elif mutation == "kb-traversal":
        options["manifest_change"] = lambda m: m["counts"].update(knowledge_bases={"../outside": 1})
    elif mutation == "empty-root":
        options["manifest_change"] = lambda m: m["app"].update(data_root="")
    elif mutation == "runtime-target":
        options["entries"] = [("data/user/runtime/next/server.js", b"evil")]
    archive = make_zip(tmp_path / "invalid.zip", **options)
    sentinel = write(tmp_path / "home/data/user/workspace/existing.txt", b"existing")
    monkeypatch.setattr(backup, "_extract_validated", lambda *a: pytest.fail("Invalid ZIP reached extraction"))
    assert backup.cmd_verify(argparse.Namespace(zip=str(archive))) == 1
    assert backup.cmd_restore(restore_args(tmp_path, archive, apply=True)) == 1
    assert sentinel.read_bytes() == b"existing"
    assert not (tmp_path / "home/backups").exists()


def test_extract_checks_all_destination_conflicts_before_first_write(backup, tmp_path):
    archive = make_zip(tmp_path / "valid.zip", [("data/user/first.txt", b"first"), ("data/user/last.txt", b"last")])
    sentinel = write(tmp_path / "destination/data/user/last.txt", b"existing")
    with pytest.raises(backup.BackupValidationError):
        backup.extract(archive, tmp_path / "destination")
    assert sentinel.read_bytes() == b"existing"
    assert not sentinel.with_name("first.txt").exists()


def test_reparse_ancestor_is_rejected_before_resolve(backup, tmp_path, monkeypatch):
    archive = make_zip(tmp_path / "valid.zip")
    junction = tmp_path / "junction"
    junction.mkdir()
    original = backup._is_linklike
    monkeypatch.setattr(backup, "_is_linklike", lambda p: p == junction or original(p))
    with pytest.raises(backup.BackupValidationError):
        backup.extract(archive, junction / "destination")
    assert list(junction.iterdir()) == []


def test_windows_reparse_attribute_detection(backup, tmp_path, monkeypatch):
    path = tmp_path / "junction"
    real = Path.lstat
    monkeypatch.setattr(Path, "lstat", lambda p: argparse.Namespace(st_mode=stat.S_IFDIR, st_file_attributes=0x400) if p == path else real(p))
    assert backup._is_linklike(path)


@pytest.mark.parametrize("target_kind", ["nonempty", "home", "data", "ancestor", "zip-inside"])
def test_dangerous_isolated_restore_target_refused(backup, tmp_path, target_kind):
    home = tmp_path / "home"
    home.mkdir()
    target = {"nonempty": tmp_path / "target", "home": home, "data": home / "data",
              "ancestor": tmp_path, "zip-inside": tmp_path / "archive-target"}[target_kind]
    archive = make_zip(tmp_path / "valid.zip")
    if target_kind == "nonempty":
        sentinel = write(target / "keep.txt", b"keep")
    if target_kind == "zip-inside":
        target.mkdir()
        archive = make_zip(target / "valid.zip")
    before = archive.read_bytes()
    assert backup.cmd_restore(restore_args(tmp_path, archive, into=target)) == 1
    assert archive.read_bytes() == before
    if target_kind == "nonempty":
        assert sentinel.read_bytes() == b"keep"


def test_clear_preserves_only_exact_subtrees_and_root_logs(backup, tmp_path):
    root = tmp_path / "data"
    keep = ["user/runtime/next/server.js", "parse_cache/doc", "user/logs/service.log", "electron-profile/prefs", "startup.log"]
    remove = ["user/workspace/obsolete.txt", "user/settings/obsolete.json", "user/workspace/old.log", "users/u1/stale.txt", "system/grants/old.json"]
    for relative in keep + remove:
        write(root / relative)
    backup.clear_preserving(root, backup.PRESERVE)
    assert all((root / relative).is_file() for relative in keep)
    assert all(not (root / relative).exists() for relative in remove)


def test_synthetic_apply_removes_stale_data_and_keeps_runtime(backup, tmp_path):
    archive = make_zip(tmp_path / "valid.zip")
    root = tmp_path / "home/data"
    stale = write(root / "user/workspace/stale.txt", b"old")
    runtime = write(root / "user/runtime/next/server.js", b"runtime")
    assert backup.cmd_restore(restore_args(tmp_path, archive, apply=True)) == 0
    assert not stale.exists()
    assert (root / "user/workspace/lesson.txt").read_bytes() == b"lesson"
    assert runtime.read_bytes() == b"runtime"
    snapshots = list((tmp_path / "home/backups").glob("pre-restore-*"))
    assert len(snapshots) == 1
    assert (snapshots[0] / "user/workspace/stale.txt").read_bytes() == b"old"
    assert not (snapshots[0] / "user/runtime").exists()


def test_apply_copy_failure_rolls_back_original_data(backup, tmp_path, monkeypatch):
    archive = make_zip(tmp_path / "valid.zip")
    root = tmp_path / "home/data"
    sentinel = write(root / "user/workspace/old.txt", b"old")
    original = backup._copy_data
    def fail_copy(source, destination, **kwargs):
        if source.parent.name.startswith("dt-verified-"):
            write(destination / "partial.txt", b"partial")
            raise OSError("injected copy failure")
        return original(source, destination, **kwargs)
    monkeypatch.setattr(backup, "_copy_data", fail_copy)
    assert backup.cmd_restore(restore_args(tmp_path, archive, apply=True)) == 1
    assert sentinel.read_bytes() == b"old"
    assert not (root / "partial.txt").exists()


def test_archive_change_during_second_pass_never_touches_live_data(backup, tmp_path, monkeypatch):
    archive = make_zip(tmp_path / "valid.zip")
    sentinel = write(tmp_path / "home/data/user/workspace/keep.txt", b"keep")
    original = backup._hash_member
    def changed(archive, info, output=None):
        digest = original(archive, info, output)
        return "0" * 64 if output else digest
    monkeypatch.setattr(backup, "_hash_member", changed)
    assert backup.cmd_restore(restore_args(tmp_path, archive, apply=True)) == 1
    assert sentinel.read_bytes() == b"keep"
    assert not (tmp_path / "home/backups").exists()


def test_export_grants_all_users_parser_credentials_and_sqlite_roundtrip(backup, tmp_path):
    home = tmp_path / "home"
    root = home / "data"
    credentials = {
        "engines": {"mineru": {"api_token": "parser-secret"}},
        "providers": [{"api_key": "provider-secret", "api_keys": ["list-secret-a", "list-secret-b"]}],
        "auth": {"password_hash": "password-secret", "refresh_token": "refresh-secret"},
        "public": "keep-this", "tokens_limit": 100,
    }
    paths = ["user/settings/document_parsing.json", "users/u1/user/settings/model_catalog.json",
             "users/u2/user/settings/document_parsing.json", "partners/p1/config.json"]
    for relative in paths:
        write(root / relative, json.dumps(credentials).encode())
    write(root / "users/u2/user/settings/provider.yaml", b"engines:\n  parser:\n    api_token: yaml-secret\npublic: keep-yaml\n")
    grants = {"kb_ids": ["math"], "documents": ["book-1"]}
    for user in ("u1", "u2"):
        write(root / f"system/grants/{user}.json", json.dumps(grants).encode())
    write(root / "user/workspace/lesson.txt", b"lesson")
    db = root / "users/u1/user/chat_history.db"
    db.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db) as con:
        con.execute("CREATE TABLE sessions(id INTEGER PRIMARY KEY, title TEXT)")
        con.execute("INSERT INTO sessions(title) VALUES ('lesson')")
    assert backup.cmd_export(argparse.Namespace(home=str(home), out=None, no_secrets=True)) == 0
    archive = next((home / "backups").glob("DeepTutor-backup-*.zip"))
    with zipfile.ZipFile(archive) as z:
        text = b"\n".join(z.read(name) for name in z.namelist() if name.endswith((".json", ".yaml")))
        for secret in [b"parser-secret", b"provider-secret", b"list-secret-a", b"list-secret-b", b"password-secret", b"refresh-secret", b"yaml-secret"]:
            assert secret not in text
        for user in ("u1", "u2"):
            assert json.loads(z.read(f"data/system/grants/{user}.json")) == grants
        for relative in paths:
            obj = json.loads(z.read("data/" + relative))
            assert obj["public"] == "keep-this" and obj["tokens_limit"] == 100
        manifest = json.loads(z.read("manifest.json"))
        assert manifest["counts"]["databases"]["users/u1/user/chat_history.db"] == {"sessions": 1}
    assert backup.cmd_verify(argparse.Namespace(zip=str(archive))) == 0
    target = tmp_path / "restored"
    assert backup.cmd_restore(restore_args(tmp_path, archive, into=target)) == 0
    assert json.loads((target / "data/system/grants/u1.json").read_text()) == grants
    with sqlite3.connect(target / "data/users/u1/user/chat_history.db") as con:
        assert con.execute("SELECT title FROM sessions").fetchall() == [("lesson",)]


def test_no_secrets_invalid_configuration_fails_closed(backup, tmp_path):
    home = tmp_path / "home"
    write(home / "data/users/u1/user/settings/model_catalog.json", b'{"api_key":"secret",')
    with pytest.raises(backup.BackupValidationError):
        backup.cmd_export(argparse.Namespace(home=str(home), out=None, no_secrets=True))
    assert list((home / "backups").iterdir()) == []


def test_export_hashes_and_counts_use_captured_snapshot(backup, tmp_path, monkeypatch):
    home = tmp_path / "home"
    source = write(home / "data/user/workspace/lesson.txt", b"original")
    original = backup.shutil.copyfile
    def racing_copy(src, destination, *args, **kwargs):
        result = original(src, destination, *args, **kwargs)
        if src == source:
            source.write_bytes(b"changed-after-capture")
        return result
    monkeypatch.setattr(backup.shutil, "copyfile", racing_copy)
    assert backup.cmd_export(argparse.Namespace(home=str(home), out=None, no_secrets=False)) == 0
    archive = next((home / "backups").glob("*.zip"))
    assert backup.cmd_verify(argparse.Namespace(zip=str(archive))) == 0
    with zipfile.ZipFile(archive) as z:
        assert z.read("data/user/workspace/lesson.txt") == b"original"


def test_existing_schema_one_archive_restores_to_empty_data_directory(backup, tmp_path):
    archive = make_zip(tmp_path / "legacy.zip")
    target = tmp_path / "drill/data"
    target.mkdir(parents=True)
    assert backup.cmd_restore(restore_args(tmp_path, archive, into=target)) == 0
    assert (target / "user/workspace/lesson.txt").read_bytes() == b"lesson"
    assert not (target / "data").exists()

@pytest.mark.parametrize("name", ["data/USER/RUNTIME/new.js", "data/Parse_Cache/secret", "data/ELECTRON-PROFILE/prefs", "data/User/Logs/new.log", "data/USER"])
def test_preserved_archive_paths_are_case_insensitive(backup, tmp_path, name):
    archive = make_zip(tmp_path / "case.zip", [(name, b"unsafe")])
    with pytest.raises(backup.BackupValidationError):
        backup.extract(archive, tmp_path / "destination")
    assert not (tmp_path / "destination").exists()


def test_real_identity_schema_and_configuration_backup_copies(backup, tmp_path):
    home = tmp_path / "home"
    root = home / "data"
    users = {"alice": {"id": "u_alice", "hash": "$2b$alice-secret", "role": "admin", "disabled": False}, "bob": "$2b$legacy-secret"}
    write(root / "system/auth/users.json", json.dumps(users).encode())
    write(root / "user/auth_users.json", json.dumps(users).encode())
    write(root / "system/auth/auth_secret", b"jwt-signing-secret")
    write(root / "user/auth_secret", b"legacy-signing-secret")
    write(root / "system/auth/auth_secret.bak", b"backed-up-signing-secret")
    write(root / "users/u_alice/user/settings/model_catalog.json.bak-20261026", b'{"api_key":"backup-copy-secret"}')
    write(root / "user/workspace/source.json", b'{"hash":"public-content-hash"}')
    assert backup.cmd_export(argparse.Namespace(home=str(home), out=None, no_secrets=True)) == 0
    archive = next((home / "backups").glob("*.zip"))
    with zipfile.ZipFile(archive) as z:
        names = z.namelist()
        assert not any("auth_secret" in name for name in names)
        for relative in ("system/auth/users.json", "user/auth_users.json"):
            records = json.loads(z.read("data/" + relative))
            assert records["alice"]["hash"] == backup.REDACTED
            assert records["alice"]["id"] == "u_alice"
            assert records["alice"]["role"] == "admin"
            assert records["bob"] == backup.REDACTED
        assert b"backup-copy-secret" not in z.read("data/users/u_alice/user/settings/model_catalog.json.bak-20261026")
        assert json.loads(z.read("data/user/workspace/source.json"))["hash"] == "public-content-hash"
    assert backup.cmd_verify(argparse.Namespace(zip=str(archive))) == 0


def test_restore_allowed_when_working_directory_is_installation_home(backup, tmp_path, monkeypatch):
    archive = make_zip(tmp_path / "valid.zip")
    home = tmp_path / "home"
    write(home / "data/user/workspace/old.txt")
    monkeypatch.chdir(home)
    assert backup.cmd_restore(restore_args(tmp_path, archive, apply=True)) == 0


def test_path_rewrite_respects_component_boundary_and_runs_once(backup, tmp_path):
    staged = tmp_path / "staged"
    config = write(staged / "settings.json", json.dumps({
        "real": "C:/old-home/data/book.pdf", "unrelated": "C:/old-homework/lesson.txt", "prefix": "C:/old-home/data-more/book.pdf"
    }).encode())
    # New home intentionally contains the old home to exercise double replacement.
    backup.rewrite_paths(staged, "C:/old-home/data", Path("C:/old-home/drill/data"))
    obj = json.loads(config.read_text())
    assert obj["real"] == "C:/old-home/drill/data/book.pdf"
    assert obj["unrelated"] == "C:/old-homework/lesson.txt"
    assert obj["prefix"] == "C:/old-home/drill/data-more/book.pdf"


def create_catalog(root: Path, records: list[dict], metadata=None):
    path = root / "user/.runtime/workspaces.sqlite3"
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    try:
        con.execute("CREATE TABLE workspaces(id TEXT PRIMARY KEY, payload TEXT NOT NULL)")
        con.execute("CREATE TABLE metadata(key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        con.executemany("INSERT INTO workspaces VALUES (?, ?)", [(r["workspace_id"], json.dumps(r)) for r in records])
        con.executemany("INSERT INTO metadata VALUES (?, ?)", [(key, json.dumps(value)) for key, value in (metadata or {}).items()])
        con.commit()
    finally:
        con.close()
    return path


def test_multiple_workspaces_catalog_and_persistent_state_roundtrip(backup, tmp_path):
    home = tmp_path / "home"
    root = home / "data"
    first = root / "user/workspaces/ws_first"
    empty = root / "user/workspaces/ws_empty"
    empty.mkdir(parents=True)
    write(first / "notes/chapter.md", b"workspace-specific learning notes")
    private_db = first / ".deeptutor/data/user/chat_history.db"
    private_db.parent.mkdir(parents=True)
    con = sqlite3.connect(private_db)
    con.execute("CREATE TABLE sessions(id TEXT PRIMARY KEY, title TEXT)")
    con.execute("INSERT INTO sessions VALUES ('s_first', 'workspace conversation')")
    con.commit()
    con.close()
    records = [
        {"workspace_id": "ws_first", "owner_id": "env-admin", "path": str(first), "previous_paths": [str(root / "user/workspace/old")], "display_name": "Learning", "archived": False},
        {"workspace_id": "ws_empty", "owner_id": "env-admin", "path": str(empty), "display_name": "Empty but registered", "archived": False},
    ]
    create_catalog(root, records, {"root": str(root / "user/workspaces")})
    persistent = ["user/partner_groups/g1/group.json", "user/archive/legacy-chat/metadata.json",
                  "user/.runtime/data-migrations/op1/operation.json",
                  "user/.runtime/session_workspaces/s1/output.json",
                  "user/.runtime/workspace_presentations/ws_first.json",
                  "user/.runtime/knowledge-move-aliases.json"]
    for relative in persistent:
        write(root / relative, b'{"title":"preserved"}')
    write(root / "user/.runtime/data-migrations/op1/operation.json", json.dumps({
        "recovery_path": str(root / "user/.runtime/data-migrations/op1/recovery"),
        "installed_paths": [str(first / "notes/chapter.md")],
    }).encode())
    write(root / "user/.runtime/data-migrations/op1/recovery/old.md", b"recoverable original")
    write(root / "quality-review/kb/2026-10-30.jsonl", json.dumps({"page": 2, "verdict": "ok", "source_path": str(first / "notes/chapter.md")}).encode())
    write(root / "user/.runtime/workspace-activity.sqlite3", b"ephemeral-lease")
    write(root / "user/.runtime/unknown-process-state.json", b'{"pid":123}')
    for relative in ["system/audit/unknown.log", "system/indexes/cache.json", "system/user-secrets/u1/key", "system/user-mcp/u1.json"]:
        write(root / relative, b"excluded-private-data")
    assert backup.cmd_export(argparse.Namespace(home=str(home), out=None, no_secrets=False)) == 0
    archive = next((home / "backups").glob("*.zip"))
    assert backup.cmd_verify(argparse.Namespace(zip=str(archive))) == 0
    restored = tmp_path / "isolated/data"
    assert backup.cmd_restore(restore_args(tmp_path, archive, into=restored)) == 0
    con = sqlite3.connect(restored / "user/.runtime/workspaces.sqlite3")
    try:
        rows = {r[0]: json.loads(r[1]) for r in con.execute("SELECT id,payload FROM workspaces")}
        metadata_root = json.loads(con.execute("SELECT value FROM metadata WHERE key='root'").fetchone()[0])
    finally:
        con.close()
    assert rows["ws_first"]["owner_id"] == "env-admin"
    assert rows["ws_empty"]["workspace_id"] == "ws_empty"
    assert Path(rows["ws_first"]["path"]) == restored / "user/workspaces/ws_first"
    assert Path(rows["ws_first"]["previous_paths"][0]) == restored / "user/workspace/old"
    assert (Path(rows["ws_first"]["path"]) / "notes/chapter.md").read_bytes() == b"workspace-specific learning notes"
    assert Path(rows["ws_empty"]["path"]).is_dir()
    assert Path(metadata_root) == restored / "user/workspaces"
    con = sqlite3.connect(Path(rows["ws_first"]["path"]) / ".deeptutor/data/user/chat_history.db")
    assert con.execute("SELECT title FROM sessions WHERE id='s_first'").fetchone()[0] == "workspace conversation"
    con.close()
    review = json.loads((restored / "quality-review/kb/2026-10-30.jsonl").read_text())
    assert Path(review["source_path"]) == restored / "user/workspaces/ws_first/notes/chapter.md"
    assert all((restored / relative).exists() for relative in persistent)
    operation = json.loads((restored / "user/.runtime/data-migrations/op1/operation.json").read_text())
    assert Path(operation["recovery_path"]) == restored / "user/.runtime/data-migrations/op1/recovery"
    assert Path(operation["installed_paths"][0]) == restored / "user/workspaces/ws_first/notes/chapter.md"
    assert (Path(operation["recovery_path"]) / "old.md").read_bytes() == b"recoverable original"
    assert not (restored / "user/.runtime/workspace-activity.sqlite3").exists()
    assert not (restored / "user/.runtime/unknown-process-state.json").exists()
    assert not (restored / "system/user-secrets").exists()
    with zipfile.ZipFile(archive) as z:
        names = z.namelist()
        assert not any(n.startswith(("data/system/audit/", "data/system/indexes/", "data/system/user-mcp/")) for n in names)
    con = sqlite3.connect(root / "user/.runtime/workspaces.sqlite3")
    assert json.loads(con.execute("SELECT payload FROM workspaces WHERE id='ws_first'").fetchone()[0])["path"] == str(first)
    con.close()


def test_root_chat_database_includes_committed_wal_rows(backup, tmp_path):
    home = tmp_path / "home"
    root = home / "data"
    root.mkdir(parents=True)
    source = root / "chat_history.db"
    con = sqlite3.connect(source)
    try:
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("PRAGMA wal_autocheckpoint=0")
        con.execute("CREATE TABLE sessions(id TEXT PRIMARY KEY, title TEXT)")
        con.commit()
        con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        con.execute("INSERT INTO sessions VALUES ('live', 'committed only in WAL')")
        con.commit()
        assert Path(str(source) + "-wal").stat().st_size > 0
        assert backup.cmd_export(argparse.Namespace(home=str(home), out=None, no_secrets=False)) == 0
        archive = next((home / "backups").glob("*.zip"))
        assert backup.cmd_restore(restore_args(tmp_path, archive, into=tmp_path / "drill")) == 0
        copied = sqlite3.connect(tmp_path / "drill/data/chat_history.db")
        try:
            assert copied.execute("PRAGMA quick_check").fetchone()[0] == "ok"
            assert copied.execute("SELECT title FROM sessions").fetchall() == [("committed only in WAL",)]
        finally:
            copied.close()
        with zipfile.ZipFile(archive) as z:
            manifest = json.loads(z.read("manifest.json"))
            assert manifest["counts"]["databases"]["chat_history.db"] == {"sessions": 1}
            assert not any(name in z.namelist() for name in ("data/chat_history.db-wal", "data/chat_history.db-shm", "data/chat_history.db-journal"))
        assert con.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    finally:
        con.close()


def test_new_branches_and_catalog_credentials_are_redacted(backup, tmp_path):
    home = tmp_path / "home"
    root = home / "data"
    workspace = root / "user/workspaces/ws_one"
    workspace.mkdir(parents=True)
    create_catalog(root, [{"workspace_id": "ws_one", "owner_id": "env-admin", "path": str(workspace), "api_token": "catalog-secret-value"}])
    for relative in ["user/workspaces/ws_one/settings/document_parsing.json",
                     "user/partner_groups/g1/settings/config.json", "user/archive/legacy-chat/settings/config.json"]:
        write(root / relative, b'{"engines":{"mineru":{"api_token":"new-branch-secret"}},"public":"keep"}')
    write(root / "quality-review/kb/2026-10-30.jsonl", b'{"page":1,"verdict":"ok","extra":{"api_key":"jsonl-secret"}}\n')
    assert backup.cmd_export(argparse.Namespace(home=str(home), out=None, no_secrets=True)) == 0
    archive = next((home / "backups").glob("*.zip"))
    assert backup.cmd_verify(argparse.Namespace(zip=str(archive))) == 0
    with zipfile.ZipFile(archive) as z:
        for name in z.namelist():
            data = z.read(name)
            assert b"new-branch-secret" not in data
            assert b"jsonl-secret" not in data
            assert b"catalog-secret-value" not in data
        row = json.loads(z.read("data/quality-review/kb/2026-10-30.jsonl"))
        assert row["extra"]["api_key"] == backup.REDACTED


@pytest.mark.parametrize("unsafe", ["external", "migration", "missing-root"])
def test_incomplete_or_migrating_workspace_catalog_fails_export(backup, tmp_path, unsafe):
    home = tmp_path / "home"
    root = home / "data"
    workspace = tmp_path / "external-workspace" if unsafe == "external" else root / "user/workspaces/ws_one"
    if unsafe != "missing-root":
        workspace.mkdir(parents=True)
    metadata = {"migration": {"host": "old-host", "pid": 987654, "id": "active"}} if unsafe == "migration" else {}
    create_catalog(root, [{"workspace_id": "ws_one", "owner_id": "env-admin", "path": str(workspace)}], metadata)
    with pytest.raises(backup.BackupValidationError):
        backup.cmd_export(argparse.Namespace(home=str(home), out=None, no_secrets=False))
    assert list((home / "backups").iterdir()) == []


def test_per_user_runtime_keeps_catalog_but_not_activity_leases(backup, tmp_path):
    home = tmp_path / "home"
    root = home / "data"
    account = root / "users/u_one"
    workspace = account / "user/workspaces/ws_one"
    workspace.mkdir(parents=True)
    create_catalog(account, [{"workspace_id": "ws_one", "owner_id": "u_one", "path": str(workspace)}])
    write(account / "user/.runtime/workspace-activity.sqlite3", b"active lease")
    write(account / "user/.runtime/task-board/tasks.json", b'{"tasks":["real learning task"]}')
    assert backup.cmd_export(argparse.Namespace(home=str(home), out=None, no_secrets=False)) == 0
    archive = next((home / "backups").glob("*.zip"))
    assert backup.cmd_restore(restore_args(tmp_path, archive, into=tmp_path / "drill")) == 0
    restored = tmp_path / "drill/data/users/u_one"
    assert (restored / "user/workspaces/ws_one").is_dir()
    assert (restored / "user/.runtime/task-board/tasks.json").exists()
    assert not (restored / "user/.runtime/workspace-activity.sqlite3").exists()


def test_restore_service_guard_reads_actual_data_ports_env(backup, tmp_path, monkeypatch):
    import socket
    write(tmp_path / "home/data/ports.env", b"BACKEND_PORT=8017\nFRONTEND_PORT=3791\nSPLASH_PORT=8099\n")
    ports = []
    class Socket:
        def __enter__(self): return self
        def __exit__(self, *args): return None
        def settimeout(self, timeout): pass
        def connect_ex(self, address):
            ports.append(address[1])
            return 0 if address[1] == 8017 else 1
    monkeypatch.setattr(socket, "socket", lambda *a, **kw: Socket())
    # The shared fixture disables network probing, so execute the exact function
    # from its source with a synthetic socket; no real port is probed.
    import ast
    script = os.environ.get("DT_BACKUP_SCRIPT", engine.__file__)
    module = ast.parse(Path(script).read_text(encoding="utf-8"))
    function = next(n for n in module.body if isinstance(n, ast.FunctionDef) and n.name == "services_running")
    namespace = {"Path": Path}
    exec(compile(ast.Module(body=[function], type_ignores=[]), "services_running", "exec"), namespace)
    assert namespace["services_running"](tmp_path / "home") == [8017]
    assert 3791 in ports and 8099 not in ports


@pytest.mark.parametrize("unsafe", ["migration", "external"])
def test_unsafe_catalog_restore_preserves_existing_data(backup, tmp_path, unsafe):
    record_path = "C:/old-home/data/user/workspaces/ws" if unsafe == "migration" else "C:/outside/ws"
    metadata = {"migration": {"host": "other-host", "pid": 1}} if unsafe == "migration" else {}
    catalog = create_catalog(tmp_path / "fixture", [{"workspace_id": "ws", "owner_id": "u1", "path": record_path}], metadata)
    archive = make_zip(tmp_path / "unsafe-catalog.zip", [("data/user/.runtime/workspaces.sqlite3", catalog.read_bytes())])
    sentinel = write(tmp_path / "home/data/user/workspace/keep.txt", b"keep original")
    assert backup.cmd_verify(argparse.Namespace(zip=str(archive))) == 1
    assert backup.cmd_restore(restore_args(tmp_path, archive, apply=True)) == 1
    assert sentinel.read_bytes() == b"keep original"
    assert not (tmp_path / "home/backups").exists()


def test_windows_catalog_paths_accept_case_variants(backup, tmp_path):
    home = tmp_path / "home"
    root = home / "data"
    workspace = root / "user/workspaces/ws_one"
    workspace.mkdir(parents=True)
    # Catalog values may differ in drive/directory spelling from the supplied
    # --home argument; they still identify the same Windows directory.
    if os.name == "nt":
        source_path = str(workspace).upper()
        metadata_root = str(workspace.parent).upper()
        create_catalog(root, [{"workspace_id": "ws_one", "owner_id": "u1", "path": source_path}], {"root": metadata_root})
        assert backup.cmd_export(argparse.Namespace(home=str(home), out=None, no_secrets=False)) == 0
        archive = next((home / "backups").glob("*.zip"))
        target = tmp_path / "drill/data"
        assert backup.cmd_restore(restore_args(tmp_path, archive, into=target)) == 0
        con = sqlite3.connect(target / "user/.runtime/workspaces.sqlite3")
        try:
            record = json.loads(con.execute("SELECT payload FROM workspaces").fetchone()[0])
        finally:
            con.close()
        assert Path(record["path"]) == target / "user/workspaces/ws_one"
        assert Path(record["path"]).is_dir()
    else:
        # The portable text rewriter also accepts Windows-origin archives.
        file = write(root / "user/workspace/paths.json", b'{"path":"c:/OLD-HOME/data/user/workspace/a.md","plain":"C:/OLD-HOMEWORK/a.md"}')
        backup.rewrite_paths(root, "C:/old-home/data", tmp_path / "new/data")
        values = json.loads(file.read_text())
        assert values["path"] == (tmp_path / "new/data/user/workspace/a.md").as_posix()
        assert values["plain"] == "C:/OLD-HOMEWORK/a.md"


def test_audit_history_roundtrip_and_structured_credentials_redacted(backup, tmp_path):
    home = tmp_path / "home"
    events = [
        {"actor_id": "admin", "action": "grant_update", "summary": {"resource_id": "book-1", "api_key": "audit-api-secret"}},
        {"user_id": "learner", "action": "read", "extra": {"headers": {"authorization": "Bearer audit-bearer-secret"}, "resource_id": "book-2"}},
    ]
    payload = ("\n".join(json.dumps(event) for event in events) + "\n").encode()
    original = write(home / "data/system/audit/usage.jsonl", payload)
    assert backup.cmd_export(argparse.Namespace(home=str(home), out=None, no_secrets=False)) == 0
    full = next((home / "backups").glob("*.zip"))
    assert backup.cmd_verify(argparse.Namespace(zip=str(full))) == 0
    assert backup.cmd_restore(restore_args(tmp_path, full, into=tmp_path / "audit-drill")) == 0
    assert (tmp_path / "audit-drill/data/system/audit/usage.jsonl").read_bytes() == payload
    assert backup.cmd_export(argparse.Namespace(home=str(home), out=None, no_secrets=True)) == 0
    redacted = next((home / "backups").glob("*-redacted.zip"))
    assert backup.cmd_verify(argparse.Namespace(zip=str(redacted))) == 0
    with zipfile.ZipFile(redacted) as z:
        encoded = z.read("data/system/audit/usage.jsonl")
        assert b"audit-api-secret" not in encoded and b"audit-bearer-secret" not in encoded
        cleaned = [json.loads(line) for line in encoded.splitlines()]
        assert cleaned[0]["actor_id"] == "admin"
        assert cleaned[0]["summary"]["resource_id"] == "book-1"
        assert cleaned[0]["summary"]["api_key"] == backup.REDACTED
        assert cleaned[1]["extra"]["headers"]["authorization"] == backup.REDACTED
    assert original.read_bytes() == payload


def test_no_secrets_backup_redacts_due_reminders_webhook_and_basic_auth_urls(backup, tmp_path):
    home = tmp_path / "home"
    reminders_payload = json.dumps(
        {
            "enabled": True,
            "channel": "bark",
            "webhook_url": "https://api.day.app/super-secret-bark-device-key/Lucern",
            "send_key": "SCT99999SECRETKEY",
            "language": "zh",
        }
    ).encode()
    proxy_payload = json.dumps(
        {
            "endpoint": "https://alice:super-secret-proxy-pw@proxy.example.com:7890/dav",
            "safe_url": "https://example.com/path/without-creds",
        }
    ).encode()
    write(home / "data/user/settings/due_reminders.json", reminders_payload)
    write(home / "data/user/settings/network.json", proxy_payload)

    assert backup.cmd_export(argparse.Namespace(home=str(home), out=None, no_secrets=True)) == 0
    redacted = next((home / "backups").glob("*-redacted.zip"))
    assert backup.cmd_verify(argparse.Namespace(zip=str(redacted))) == 0

    with zipfile.ZipFile(redacted) as z:
        rem_bytes = z.read("data/user/settings/due_reminders.json")
        assert b"super-secret-bark-device-key" not in rem_bytes
        assert b"SCT99999SECRETKEY" not in rem_bytes
        rem_doc = json.loads(rem_bytes)
        assert rem_doc["webhook_url"] == backup.REDACTED
        assert rem_doc["send_key"] == backup.REDACTED
        assert rem_doc["channel"] == "bark"

        net_bytes = z.read("data/user/settings/network.json")
        assert b"super-secret-proxy-pw" not in net_bytes
        net_doc = json.loads(net_bytes)
        assert net_doc["endpoint"] == f"https://{backup.REDACTED}@proxy.example.com:7890/dav"
        assert net_doc["safe_url"] == "https://example.com/path/without-creds"
