import asyncio
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import time
from types import SimpleNamespace
from uuid import uuid4
from zipfile import ZipFile

from fastapi import FastAPI, HTTPException
import httpx
import pytest

from deeptutor.services.backup import engine
from deeptutor.services.backup.maintenance import MaintenanceQuiesceMiddleware, create_snapshot


@pytest.mark.asyncio
async def test_quiesce_rejects_new_settings_writes_then_reopens_after_existing_writer(tmp_path):
    app = FastAPI()
    app.add_middleware(MaintenanceQuiesceMiddleware)
    writing = asyncio.Event()
    finish = asyncio.Event()
    changes = []

    @app.patch("/api/settings")
    async def change_settings():
        writing.set()
        await finish.wait()
        changes.append(1)
        return {}

    @app.get("/status")
    async def status():
        return {}

    class Jobs:
        async def close(self):
            changes.append("pause")

        async def start(self):
            changes.append("resume")

    (tmp_path / "data").mkdir()
    app.state.background_supervisor = Jobs()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://localhost"
    ) as client:
        writer = asyncio.create_task(client.patch("/api/settings"))
        await writing.wait()
        snapshot = asyncio.create_task(create_snapshot(app, tmp_path))
        await asyncio.sleep(0)
        assert (await client.get("/status")).status_code == 200
        denied = await client.patch("/api/settings")
        assert denied.status_code == 503 and denied.headers["retry-after"] == "2"
        finish.set()
        assert (await writer).status_code == 200
        result = await snapshot
        assert Path(result["stage_dir"]).is_dir()
        assert changes == [1, "pause", "resume"]
        assert (await client.patch("/api/settings")).status_code == 200


@pytest.mark.asyncio
async def test_secondary_account_lease_and_active_turn_cancel_without_partial_snapshot(tmp_path):
    app = FastAPI()
    runtime = tmp_path / "data/users/alice/user/.runtime"
    runtime.mkdir(parents=True)
    with closing(sqlite3.connect(runtime / "workspace-activity.sqlite3")) as session:
        session.execute("CREATE TABLE test(value)")
        session.execute("BEGIN IMMEDIATE")
        with pytest.raises(HTTPException) as busy:
            await create_snapshot(app, tmp_path)
        assert busy.value.status_code == 409
        assert not app.state.maintenance_pending
        assert not list((tmp_path / ".backup-stage").iterdir())
    app.state.application_container = SimpleNamespace(
        settings=SimpleNamespace(backend_workers=1),
        runtime_registry=SimpleNamespace(owner_turn_count=lambda: 1),
    )
    with pytest.raises(HTTPException, match="active_turns"):
        await create_snapshot(app, tmp_path)
    with pytest.raises(HTTPException) as invalid:
        await create_snapshot(app, tmp_path, max_hold_ms="15000")
    assert invalid.value.status_code == 422


@pytest.mark.asyncio
async def test_writers_can_resume_after_hold_deadline(tmp_path):
    app = FastAPI()
    (tmp_path / "data").mkdir()
    app.state.maintenance_writers = 1
    with pytest.raises(HTTPException) as busy:
        await create_snapshot(app, tmp_path, max_hold_ms=100)
    assert busy.value.status_code == 409
    assert not app.state.maintenance_pending
    assert not list((tmp_path / ".backup-stage").iterdir())


def test_legacy_archive_verifies_and_restores_to_isolated_folder_only(tmp_path):
    home = tmp_path / "host"
    (home / "data").mkdir(parents=True)
    note = b"studied together"
    database = tmp_path / "old.db"
    with closing(sqlite3.connect(database)) as db:
        db.execute("CREATE TABLE entries(v)")
    entries = {"root/chat_history.db": database.read_bytes(), "canonical_memory/note.md": note}

    def make_zip(target, checksum):
        with ZipFile(target, "w") as archive:
            for name, content in entries.items():
                archive.writestr(name, content)
            archive.writestr(
                "manifest.json",
                json.dumps(
                    {
                        "format": "tarn-portable-v1",
                        "files": [
                            {"path": name, "bytes": len(content), "sha256": checksum(content)}
                            for name, content in entries.items()
                        ],
                    }
                ),
            )

    old = tmp_path / "original.zip"
    make_zip(old, lambda raw: hashlib.sha256(raw).hexdigest())
    restore = tmp_path / "drill"
    args = SimpleNamespace(zip=old, home=home, apply=False, into=restore, force=True)
    assert engine.cmd_verify(args) == 0
    assert engine.cmd_restore(args) == 0
    assert (restore / "data/memory/note.md").read_bytes() == note
    assert (restore / "data/user/chat_history.db").read_bytes() == database.read_bytes()
    with pytest.raises(engine.BackupValidationError, match="isolated"):
        engine.cmd_prepare_restore(
            SimpleNamespace(home=home, zip=old, stage=home / ("data.restore-stage-" + str(uuid4())))
        )
    assert list((home / "data").iterdir()) == []
    bad = tmp_path / "bad.zip"
    make_zip(bad, lambda _: "0" * 64)
    assert engine.cmd_verify(SimpleNamespace(zip=bad, home=home)) == 1


def test_full_compact_and_machine_bound_manifest(tmp_path, monkeypatch, capsys):
    from deeptutor.reading.fts_index import ReadingFtsIndex

    home = tmp_path / "home"
    root = home / "data"
    reading = root / "user/workspace/reading"
    reading.mkdir(parents=True)
    protected = root / "user/settings/model_catalog.json"
    protected.parent.mkdir()
    protected.write_text(json.dumps({"models": [{"api_key": "lucern-dpapi:v1:test-placeholder"}]}))
    (protected.parent / "skill_hub_auth.json").write_text("lucern-dpapi:v1:hidden")
    (protected.parent / "webdav_sync.json").write_text(
        json.dumps({"password": "enc:dpapi:v1:placeholder"})
    )
    required_fields = [
        "user/settings/model_catalog.json#models/0/api_key",
        "user/settings/skill_hub_auth.json",
        "user/settings/webdav_sync.json#password",
    ]
    cache = reading / "ai_artifact_cache.sqlite3"
    with closing(sqlite3.connect(cache)) as conn:
        conn.execute("CREATE TABLE artifacts (id INTEGER PRIMARY KEY)")
    service_cache = root / "system/web-source-sync.sqlite"
    service_cache.parent.mkdir()
    with closing(sqlite3.connect(service_cache)) as conn:
        conn.execute("CREATE TABLE sync_documents (id INTEGER PRIMARY KEY)")
    per_account = root / "users/learner/system/user-secrets/token.json"
    per_account.parent.mkdir(parents=True)
    per_account.write_text("{}")
    fts = ReadingFtsIndex(db_path=reading / "reading_fts.sqlite3")
    fts.upsert_annotation_entry(entry_id="ann:a", material_id="m", locator=1, text="canonical")
    assert "user/workspace/reading/doc_fts.sqlite3" not in engine.select_payload(root, "full")
    fts.upsert_annotation_entry(
        entry_id="ink:old",
        material_id="m",
        locator=1,
        text="independent",
        source_kind="handwritten_derivation",
    )
    canonical = "user/workspace/reading/doc_fts.sqlite3"
    legacy = "user/workspace/reading/reading_fts.sqlite3"
    assert fts.db_path == root / canonical
    assert canonical in engine.select_payload(root, "full")
    # An older installation can keep its independent handwriting in the legacy database.
    with closing(sqlite3.connect(root / legacy)) as db, db:
        db.execute(
            "CREATE VIRTUAL TABLE reading_annotations_fts USING fts5(entry_id, material_id, locator, source_kind, body)"
        )
        db.execute(
            "INSERT INTO reading_annotations_fts VALUES ('ink:legacy', 'm', 3, 'handwritten_derivation', 'work')"
        )
    assert legacy in engine.select_payload(root, "full")
    for profile in ("full", "compact-learning"):
        output = home / profile
        engine.cmd_export(
            SimpleNamespace(home=home, snapshot=None, profile=profile, no_secrets=True, out=output)
        )
        archive = next(output.glob("*.zip"))
        with ZipFile(archive) as z:
            assert {"data/" + canonical, "data/" + legacy} <= set(z.namelist())
            assert ("data/user/workspace/reading/ai_artifact_cache.sqlite3" in z.namelist()) == (
                profile == "full"
            )
            assert ("data/system/web-source-sync.sqlite" in z.namelist()) == (profile == "full")
            assert "data/users/learner/system/user-secrets/token.json" not in z.namelist()
            assert b"test-placeholder" not in z.read("data/user/settings/model_catalog.json")
            assert json.loads(z.read("manifest.json"))["dpapi_bound_fields"] == required_fields
    monkeypatch.setattr(engine, "machine_fingerprint", lambda: "different-host")
    capsys.readouterr()
    engine.cmd_prepare_restore(
        SimpleNamespace(home=home, zip=archive, stage=home / ("data.restore-stage-" + str(uuid4())))
    )
    assert json.loads(capsys.readouterr().out)["refill_fields"] == required_fields


@pytest.mark.skipif(os.name != "nt", reason="Windows Job Object lifetime")
def test_closing_desktop_job_also_terminates_orphaned_grandchild(tmp_path):
    import psutil

    # The program creates a leaf, exits, and leaves the Job Object as the only owner.
    marker = tmp_path / "leaf.pid"
    leaf = "import time;time.sleep(30)"
    child = (
        "from pathlib import Path;import subprocess,sys;"
        "p=subprocess.Popen([sys.executable,'-c',sys.argv[2]]);"
        "Path(sys.argv[1]).write_text(str(p.pid))"
    )
    interpreter = sys._base_executable
    supervisor = subprocess.Popen(
        [
            interpreter,
            "-m",
            "deeptutor.runtime.owned_process",
            interpreter,
            "-c",
            child,
            str(marker),
            leaf,
        ],
        env={**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[2])},
        cwd=tmp_path,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    member = None
    try:
        end = time.monotonic() + 10
        while not marker.is_file() and time.monotonic() < end and supervisor.poll() is None:
            time.sleep(0.03)
        assert marker.is_file()
        member = psutil.Process(int(marker.read_text()))
        assert member.is_running() and supervisor.poll() is None
        supervisor.terminate()
        supervisor.wait(5)
        member.wait(5)
    finally:
        if supervisor.poll() is None:
            supervisor.kill()
            supervisor.wait(5)
        if member and member.is_running():
            member.kill()
            member.wait(5)


def test_portable_vault_backup_tracks_refill_and_excludes_lock_key_and_webdav_archives(tmp_path, monkeypatch, capsys):
    home = tmp_path / "home"
    data = home / "data"
    monkeypatch.setenv("DEEPTUTOR_HOME", str(home))
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(data))
    local_vault = tmp_path / "private-vault" / "kek.json"
    monkeypatch.setenv("LUCERN_VAULT_PATH", str(local_vault))
    monkeypatch.setattr(engine, "machine_fingerprint", lambda: "one-test-host")
    kid = "0f1e2d3c"
    wrapped = "lucern-vault:v1:" + kid + ":QUJDREVGRw"

    def put(relative, contents):
        target = data / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(contents if isinstance(contents, bytes) else contents.encode("utf-8"))

    account = "users/alice/user/settings"
    settings = account + "/document_parsing.json"
    auth = "system/auth/auth_secret"
    skill = "user/settings/skill_hub_auth.json"
    kb = "knowledge_bases/kb_config.json"
    put(settings, json.dumps({
        "token": [wrapped, "enc:local:v1:old"],
        "ordinary": wrapped, "enabled": True, "endpoint": "redis://:synthetic@cache.invalid:6379",
        "proxy": "https://username-token@host.invalid/a", "notification": "https://api.day.app/private-fixture/Lucern",
        "leftover": engine.REDACTED,
    }))
    put(auth, wrapped)
    put(skill, wrapped)
    put(kb, json.dumps({"default_binding": {"remote": "enc:local:v2:opaque"}}))
    for excluded in (account + "/.document_parsing.lock", account + "/webdav_backups/pre-sync-fixture.json.gz",
                     account + "/kek.json", account + "/kek.json.bak", "user/settings/unexpected.kek.bak"):
        put(excluded, b"excluded-test-marker")

    def archive(shared):
        output = home / ("shared" if shared else "private")
        engine.cmd_export(SimpleNamespace(home=home, snapshot=None, profile="full", no_secrets=shared, out=output))
        return next(output.glob("*.zip"))

    def prepare(file, current_kid=None):
        stage = home / ("data.restore-stage-" + str(uuid4()))
        capsys.readouterr()
        engine.cmd_prepare_restore(SimpleNamespace(home=home, zip=file, stage=stage, vault_kid=current_kid))
        return json.loads(capsys.readouterr().out)["refill_fields"], stage

    private, shared = archive(False), archive(True)
    bound = sorted([auth, skill, kb + "#default_binding/remote", settings + "#ordinary",
                    settings + "#token/0", settings + "#token/1"])
    with ZipFile(private) as z:
        m = json.loads(z.read("manifest.json"))
        assert m["vault_bound_fields"] == bound
        assert m["source_vault_kids"] == [kid]
        assert m["dpapi_bound_fields"] == []
        assert m["redacted_fields"] == []
        assert settings in m["secrets_included"]
        assert next(f for f in m["files"] if f["path"] == "data/" + settings)["secret"]
        assert json.loads(z.read("data/" + settings))["ordinary"] == wrapped
    with ZipFile(shared) as z:
        m = json.loads(z.read("manifest.json"))
        assert m["vault_bound_fields"] == bound and m["source_vault_kids"] == [kid]
        assert "data/" + auth not in z.namelist()
        assert json.loads(z.read("data/" + skill)) == {}
        stored = json.loads(z.read("data/" + settings))
        assert stored["enabled"] is True
        assert stored["endpoint"] == "redis://" + engine.REDACTED + "@cache.invalid:6379"
        assert stored["proxy"] == "https://" + engine.REDACTED + "@host.invalid/a"
        assert stored["ordinary"] == stored["notification"] == engine.REDACTED
        assert stored["token"] == [engine.REDACTED] * 2
        assert settings + "#leftover" in m["redacted_fields"]
        shared_refill = sorted(set(m["redacted_fields"]) | set(bound))
    for fixture in (private, shared):
        with ZipFile(fixture) as z:
            assert all("excluded-test-marker" not in z.read(n).decode("utf-8", errors="ignore") for n in z.namelist())
    assert prepare(shared, kid)[0] == shared_refill
    legacy = home / "prior-schema-two.zip"
    with ZipFile(shared) as old_source, ZipFile(legacy, "w") as prior:
        for member in old_source.infolist():
            content = old_source.read(member)
            if member.filename == "manifest.json":
                old_manifest = json.loads(content)
                for field in ("vault_bound_fields", "source_vault_kids", "redacted_fields"):
                    old_manifest.pop(field)
                content = json.dumps(old_manifest).encode()
            prior.writestr(member, content)
    assert prepare(legacy, kid)[0] == sorted(set(old_manifest["redacted"]) | set(old_manifest["dpapi_bound_fields"]))
    required, stage = prepare(private, "11112222")
    assert required == bound
    assert json.loads((stage / settings).read_text(encoding="utf-8"))["enabled"] is True
    assert json.loads((stage / settings).read_text(encoding="utf-8"))["ordinary"] == wrapped
    assert prepare(private, kid)[0] == []
    assert prepare(private)[0] == bound and not local_vault.exists()
    local_vault.parent.mkdir()
    local_vault.write_text(json.dumps({"kid": kid}), encoding="utf-8")
    assert prepare(private)[0] == []
    monkeypatch.setattr(engine, "machine_fingerprint", lambda: "another-test-host")
    assert prepare(private, kid)[0] == bound


def test_old_backup_refill_metadata_is_compatible():
    old = {"options": {"no_secrets": True}, "dpapi_bound_fields": ["settings/file.json#token"],
           "redacted": ["settings/file.json"]}
    assert engine._refill_fields(old, None, None) == ["settings/file.json", "settings/file.json#token"]


@pytest.mark.skipif(os.name != "nt", reason="Windows Job Object lifetime")
def test_wrapper_closes_job_when_supervisor_dies_without_touching_stdin(tmp_path):
    import psutil

    interpreter = sys._base_executable
    marker = tmp_path / "owned.pid"
    child = (
        "import os,sys,pathlib,time;"
        "assert sys.stdin.readline().strip()=='fixture';"
        "pathlib.Path(sys.argv[1]).write_text(str(os.getpid()));time.sleep(30)"
    )
    # A real intermediate supervisor exits abruptly, leaving its wrapper alive.
    supervisor = subprocess.Popen(
        [interpreter, "-c",
         "import os,subprocess,sys,time;"
         "os.environ['LUCERN_SUPERVISOR_PID']=str(os.getpid());"
         "p=subprocess.Popen(sys.argv[1:],stdin=subprocess.PIPE);"
         "p.stdin.write(b'fixture\\n');p.stdin.close();print(p.pid,flush=True);time.sleep(30)",
         interpreter, "-S", "-m", "deeptutor.runtime.owned_process",
         interpreter, "-c", child, str(marker)],
        stdout=subprocess.PIPE, text=True,
        env={**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[2])},
        cwd=tmp_path, creationflags=subprocess.CREATE_NO_WINDOW,
    )
    leaf = wrapper = None
    try:
        wrapper = psutil.Process(int(supervisor.stdout.readline()))
        end = time.monotonic() + 10
        while not marker.exists() and time.monotonic() < end and wrapper.is_running():
            time.sleep(0.05)
        leaf = psutil.Process(int(marker.read_text()))
        supervisor.kill()
        supervisor.wait(5)
        wrapper.wait(5)
        leaf.wait(5)
    finally:
        if supervisor.poll() is None:
            supervisor.kill()
            supervisor.wait(5)
        for process in (wrapper, leaf):
            if process and process.is_running():
                process.kill()


@pytest.mark.skipif(os.name != "nt", reason="Windows account binding")
@pytest.mark.parametrize("profile", ["full", "compact-learning"])
def test_private_restore_requires_same_account_unlocked_vault_and_untampered_manifest(tmp_path, profile):
    root = tmp_path / "data"
    registry = root / "system/auth/users.json"
    registry.parent.mkdir(parents=True)
    registry.write_text('{"user":"synthetic"}')
    store = root / "system/user-secrets"
    store.mkdir()
    (store / "token").write_text("excluded-fixture")
    (root / "user/settings").mkdir(parents=True)
    (root / "user/settings/kek.json").write_text("never-export")
    kid = "1234abcd"
    engine.cmd_export(SimpleNamespace(home=tmp_path, profile=profile, no_secrets=True, vault_kid=kid, out=None))
    with ZipFile(next((tmp_path / "backups").glob("*.zip"))) as z:
        manifest = json.loads(z.read("manifest.json"))
        assert all("kek.json" not in name and "user-secrets" not in name for name in z.namelist())
        assert "excluded-fixture" not in str(manifest)
    impact = engine._private_impact(root, manifest, kid)
    assert impact["local_stores"] == ["user-secrets"] and impact["can_preserve"]
    assert not engine._private_impact(root, manifest, None)["can_preserve"]
    assert not engine._private_impact(root, manifest, "abcdef12")["can_preserve"]
    assert not engine._private_impact(root, {**manifest, "profile": "tampered"}, kid)["can_preserve"]
    assert not engine._private_impact(root, {}, kid)["can_preserve"]
    registry.write_text('{"user":"different"}')
    assert not engine._private_impact(root, manifest, kid)["can_preserve"]


@pytest.mark.asyncio
async def test_desktop_ready_proves_instance_for_one_loopback_challenge(monkeypatch):
    import hmac
    from unittest.mock import AsyncMock

    from deeptutor.api.main import health_ready

    monkeypatch.setenv("DEEPTUTOR_DESKTOP_INSTANCE", "fixture-instance")
    nonce = str(uuid4())
    state = SimpleNamespace(ready=True, application_container=SimpleNamespace(
        coordinator=SimpleNamespace(health=AsyncMock(return_value=True))))
    request = SimpleNamespace(app=SimpleNamespace(state=state), client=SimpleNamespace(host="127.0.0.1"),
                              headers={"x-lucern-health-challenge": nonce})
    result = await health_ready(request)
    expected = hmac.digest(b"fixture-instance", b"lucern-health-v1:" + nonce.encode(), "sha256").hex()
    assert result.headers["x-lucern-health-proof"] == expected
    request.client.host = "192.0.2.1"
    assert await health_ready(request) == {"status": "ready"}
