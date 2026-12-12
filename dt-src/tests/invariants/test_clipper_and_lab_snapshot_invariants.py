"""Browser clipper delivery/credential invariants and Lab snapshot replay safety."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import subprocess
import sys

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from deeptutor.api.routers import clipper
from deeptutor.services import clipper_tokens as tokens
from deeptutor.services.deterministic_sync import DeterministicSyncStore
from deeptutor.services.lab import snapshots as lab
from deeptutor.services.storage.sqlite_conn import open_sqlite
from deeptutor.services.storage.store_registry import SQLiteStoreRegistry


@pytest.fixture(autouse=True)
def sandbox(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    token_path = tmp_path / "auth" / "tokens.json"
    token_path.parent.mkdir(mode=0o700)
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("LUCERN_VAULT_PATH", str(tmp_path / "vault"))
    monkeypatch.setenv("DEEPTUTOR_CLIPPER_TOKEN_STORE", str(token_path))
    monkeypatch.delenv("DEEPTUTOR_READONLY_SCHEMA_MODE", raising=False)
    SQLiteStoreRegistry.reset_all(runtime_home=True)
    yield token_path
    SQLiteStoreRegistry.reset_all(runtime_home=True)


def test_operation_is_scoped_and_atomic(tmp_path, monkeypatch):
    store = DeterministicSyncStore(db_path=tmp_path / "test.db", blobs_dir=tmp_path / "blobs")
    monkeypatch.setattr(clipper, "DeterministicSyncStore", lambda: store)
    app = FastAPI()
    app.include_router(clipper.router, prefix="/api/clipper")
    client = TestClient(app)
    first = tokens.mint_clipper_token()["token"]
    second = tokens.mint_clipper_token()["token"]

    def post(op="action-1", title="First", token=first):
        body = {"url": "https://example.org/paper", "title": title}
        if op is not None:
            body["operation_id"] = op
        return client.post(
            "/api/clipper/ingest", headers={"Authorization": f"Bearer {token}"}, json=body
        )

    with ThreadPoolExecutor(max_workers=4) as pool:
        replies = list(pool.map(post, ["action-1"] * 4))
    assert all(r.status_code == 200 and r.json() == replies[0].json() for r in replies)
    assert replies[0].json()["ok"] and replies[0].json()["capture_id"]
    assert post(title="Changed").status_code == 409
    assert post("bad id").status_code == 422
    assert len(store.list_captures()[0]) == 1
    receipts = [replies[0], post("action-2"), post(token=second), post(None), post(None)]
    assert len({r.json()["capture_id"] for r in receipts}) == len(store.list_captures()[0]) == 5
    original = store.upsert_captures

    def fail_after_insert(*args, **kwargs):
        original(*args, **kwargs)
        raise RuntimeError("simulated interruption before receipt")

    with monkeypatch.context() as patch:
        patch.setattr(store, "upsert_captures", fail_after_insert)
        with pytest.raises(RuntimeError, match="simulated interruption"):
            post("interrupted")
    assert len(store.list_captures()[0]) == 5
    assert post("interrupted").json() == post("interrupted").json()
    assert len(store.list_captures()[0]) == 6


@pytest.mark.parametrize("raw", [
    b"", b"{", b"{}", b"[null]", b"[{}]", b'[{"token_id":"a","token_hash":"bad"}]',
    b'[{"token_id":"a","token_hash":"' + b"f" * 64 + b'","scope":"admin"}]',
    b'[{"token_id":"a","token_hash":"' + b"f" * 64 + b'","label":NaN}]',
])
def test_invalid_token_store_is_never_replaced(sandbox, raw):
    sandbox.write_bytes(raw)
    with pytest.raises(tokens.ClipperTokenStoreError):
        tokens.mint_clipper_token()
    with pytest.raises(tokens.ClipperTokenStoreError):
        tokens.revoke_clipper_token("a")
    assert sandbox.read_bytes() == raw


def test_legacy_row_and_read_failure(sandbox, monkeypatch):
    credential = "dt_clip_" + "x" * 32
    digest = hashlib.sha256(credential.encode()).hexdigest()
    sandbox.write_text(json.dumps([{"token_id": "old", "token_hash": digest}]), encoding="utf-8")
    assert tokens.verify_clipper_token(credential).token_id == "old"
    original = sandbox.read_bytes()
    read = Path.read_text

    def denied(path, *args, **kwargs):
        if path == sandbox:
            raise PermissionError("unreadable token store")
        return read(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", denied)
    with pytest.raises(PermissionError):
        tokens.mint_clipper_token()
    assert sandbox.read_bytes() == original


def test_cross_process_read_modify_write(sandbox):
    old = tokens.mint_clipper_token()
    program = """
from deeptutor.services import clipper_tokens as t
import sys, time
read = t._load_unlocked
def slow(path):
    rows = read(path)
    time.sleep(.05)
    return rows
t._load_unlocked = slow
print("ready", flush=True)
input()
if sys.argv[1] == "0":
    assert t.revoke_clipper_token(sys.argv[2])
else:
    for n in range(3):
        t.mint_clipper_token(sys.argv[1] + "-" + str(n))
"""
    processes = [
        subprocess.Popen(
            [sys.executable, "-B", "-c", program, str(i), old["token_id"]],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
        )
        for i in range(4)
    ]
    try:
        for proc in processes:
            assert proc.stdout.readline().strip() == "ready"
        for proc in processes:
            proc.stdin.write("\n")
            proc.stdin.flush()
        for proc in processes:
            assert proc.wait(timeout=30) == 0
    finally:
        for proc in processes:
            if proc.poll() is None:
                proc.kill()
            proc.communicate()
    assert tokens.verify_clipper_token(old["token"]) is None
    assert len(tokens.list_clipper_tokens()) == 9
    assert len(json.loads(sandbox.read_bytes())) == 10


VIEW = '{"view":{"x_min":-2,"x_max":2,"y_min":-1,"y_max":1}}'


def create(state=VIEW, mode="math", **kwargs):
    return lab.create_lab_snapshot(
        mode=mode, title="Lab", origin={}, state_json=state, summary_metrics=[], **kwargs
    )


def test_protected_quota_499_500_501():
    db = lab._db_path()
    lab._ensure_store(db, write=True)
    ids = [f"lab_{i:026d}" for i in range(499)]
    with open_sqlite(db) as conn:
        conn.execute("CREATE TABLE synergy_outline_bilinks(target_kind, target_raw, target_norm)")
        conn.executemany(
            """INSERT INTO lab_snapshots
               (snapshot_id, mode, title, origin_json, state_json, fingerprint_sha256, created_at)
               VALUES (?, 'math', 'test', '{}', ?, 'test', ?)""",
            [(sid, VIEW, i) for i, sid in enumerate(ids)],
        )
        conn.executemany(
            "INSERT INTO synergy_outline_bilinks VALUES ('lab_snapshot', ?, '')",
            [("lab:" + sid,) for sid in ids],
        )
    assert lab.list_lab_snapshots()["total"] == 499
    last = create()
    assert lab.get_lab_snapshot(last["snapshot_id"])["state_json"] == VIEW
    assert lab.list_lab_snapshots()["total"] == 500
    with open_sqlite(db) as conn:
        conn.execute(
            "INSERT INTO synergy_outline_bilinks VALUES ('lab_snapshot', '', ?)",
            (last["snapshot_id"].lower(),),
        )
    with pytest.raises(lab.LabSnapshotError) as error:
        create()
    assert error.value.status_code == 409
    with open_sqlite(db) as conn:
        actual = {r[0] for r in conn.execute("SELECT snapshot_id FROM lab_snapshots")}
    assert actual == set(ids) | {last["snapshot_id"]}


def test_unknown_references_force_rollback():
    previous = create(max_items=1)
    sibling = lab._db_path().parent / "cognition.sqlite3"
    sibling.write_bytes(b"not a database" * 20)
    with pytest.raises(lab.LabSnapshotError) as error:
        create(max_items=1)
    assert error.value.status_code == 409
    assert [r["snapshot_id"] for r in lab.list_lab_snapshots()["items"]] == [previous["snapshot_id"]]


@pytest.mark.parametrize("mode,state", [
    ("math", "{"), ("math", "[]"), ("math", "null"), ("math", "{}"),
    ("math", '{"view":{}}'), ("math", '{"step":true}'),
    ("math", VIEW[:-1] + ',"params":[{}]}'),
    ("math", VIEW[:-1] + ',"matrix":{"entries":[[]]}}'),
    ("math", VIEW[:-1] + ',"tangent":{"secant_h":"bad"}}'),
    ("reactive", '{"controls":[],"cells":[{}]}'),
    ("reactive", '{"cells":[]}'), ("pyodide", '{"code":42}'),
    *[("pyodide", '{"code":"x","n":' + n + '}') for n in ("NaN", "Infinity", "-Infinity", "1e999")],
    ("pyodide", '{"code":"x","n":' + '[' * 32 + '1' + ']' * 32 + '}'),
])
def test_invalid_state_rejected(mode, state):
    with pytest.raises(lab.LabSnapshotError) as error:
        create(state, mode)
    assert error.value.status_code == 400
    assert lab.list_lab_snapshots()["total"] == 0


def test_raw_utf8_limit_and_v1_shapes():
    with pytest.raises(lab.LabSnapshotError) as error:
        create(" " * lab.MAX_STATE_JSON_BYTES + VIEW)
    assert error.value.status_code == 413
    for mode, raw in (
        ("math", VIEW), ("math", '{"step":0}'), ("pyodide", '{"code":""}'),
        ("reactive", '{"controls":[],"cells":[{"id":"a","outputVar":"x","expr":"2"}]}'),
    ):
        record = create(raw, mode)
        assert lab.get_lab_snapshot(record["snapshot_id"])["state_json"] == raw
