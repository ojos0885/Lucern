"""Faults and races at the local profile, LAN device and handoff boundaries."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from threading import Barrier, Event
from types import SimpleNamespace
from unittest.mock import Mock

from fastapi import Depends, FastAPI, Response, WebSocket
from fastapi.testclient import TestClient
import pytest
from starlette.websockets import WebSocketDisconnect

from deeptutor.api.routers import auth, multi_user
from deeptutor.api.routers import lan_pairing as pairing_api
from deeptutor.multi_user import device_credentials, family_profiles as family, identity, paths
from deeptutor.multi_user import session_handoff as handoff
from deeptutor.multi_user.context import get_current_user, reset_current_user
from deeptutor.services import auth as credentials
from deeptutor.services import lan_pairing as lan


@pytest.fixture
def devices(tmp_path, monkeypatch):
    path = tmp_path / "lan" / "devices.json"
    monkeypatch.setenv("DEEPTUTOR_LAN_PAIRING_STORE", str(path))
    monkeypatch.setattr(lan, "discover_lan_ipv4_addresses", lambda: [])
    lan.reset_pairing_runtime_state()
    yield path
    lan.reset_pairing_runtime_state()


def claim(session):
    return lan.claim_pairing_session(pairing_code=session["pairing_code"], pin=session["pin"])


@pytest.mark.parametrize("delay", ["lock", "read"])
def test_pairing_checks_deadline_after_wait_and_before_commit(devices, monkeypatch, delay):
    clock = datetime(2026, 1, 1, tzinfo=timezone.utc)
    monkeypatch.setattr(lan, "_utc_now", lambda: clock)
    session = lan.create_pairing_session(ttl_seconds=60)
    clock += timedelta(seconds=59)
    entered, release = Event(), Event()

    def wait():
        entered.set()
        assert release.wait(5)

    if delay == "lock":
        class WaitingLock:
            def __enter__(self):
                wait()

            def __exit__(self, *args):
                pass

        monkeypatch.setattr(lan, "_STORE_LOCK", WaitingLock())
    else:
        monkeypatch.setattr(lan, "_load_devices_unlocked", lambda: wait() or [])
    with ThreadPoolExecutor(1) as pool:
        pending = pool.submit(claim, session)
        assert entered.wait(5)
        clock += timedelta(seconds=1)
        release.set()
        assert pending.result() is None
    assert not devices.exists()
    assert session["session_id"] not in lan._SESSIONS
    assert not lan._CLAIM_IP_FAILURES


def test_unpublished_proxy_failure_does_not_evict_or_leak(devices, monkeypatch):
    for _ in range(lan.MAX_ACTIVE_SESSIONS):
        lan.create_pairing_session()
    before = set(lan._SESSIONS)
    monkeypatch.setattr(pairing_api, "load_system_settings", lambda: {})
    monkeypatch.setattr(pairing_api, "ensure_family_proxy_server_started", Mock(side_effect=TimeoutError))
    with pytest.raises(TimeoutError):
        pairing_api.create_session(pairing_api.CreatePairingSessionRequest(scope="family_proxy"), Response())
    assert set(lan._SESSIONS) == before


@pytest.mark.parametrize("published", [False, True])
def test_pairing_retries_only_uncommitted_device(devices, monkeypatch, published):
    session = lan.create_pairing_session()
    save = lan._save_devices_unlocked

    def fail(records):
        if published:
            save(records)
        raise OSError("fault at atomic replace")

    with monkeypatch.context() as patch:
        patch.setattr(lan, "_save_devices_unlocked", fail)
        with pytest.raises(OSError):
            claim(session)
    assert session["session_id"] in lan._SESSIONS
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(claim, [session, session]))
    assert sum(bool(result) for result in results) == int(not published)
    assert len(lan.list_lan_devices()) == 1
    assert session["session_id"] not in lan._SESSIONS


def fail_read(monkeypatch, path, error=PermissionError):
    read = Path.read_text

    def guarded(self, *args, **kwargs):
        if self == path:
            raise error("injected read fault")
        return read(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", guarded)


@pytest.mark.parametrize("fault", ["denied", "dangling", "truncated", "root", "item", "duplicate", "policy"])
def test_device_list_never_heals_by_dropping_records(devices, monkeypatch, fault):
    existing = claim(lan.create_pairing_session(scope="family_proxy"))
    valid = devices.read_bytes()
    original = json.loads(valid)[0]
    session = lan.create_pairing_session()
    with monkeypatch.context() as patch:
        if fault in ("denied", "dangling"):
            fail_read(patch, devices, PermissionError if fault == "denied" else FileNotFoundError)
        else:
            devices.write_bytes({
                "truncated": valid[:-1],
                "root": b"{}",
                "item": json.dumps([original, 1]).encode(),
                "duplicate": json.dumps([original, original]).encode(),
                "policy": json.dumps([{**original, "expires_at": None}]).encode(),
            }[fault])
        before = devices.read_bytes()
        with pytest.raises(OSError):
            claim(session)
        with pytest.raises(OSError):
            lan.revoke_lan_device(existing["device_id"])
        assert before == devices.read_bytes()
    devices.write_bytes(valid)
    assert claim(session)
    assert lan.verify_lan_token(existing["token"]) is not None


@pytest.fixture
def local(mu_isolated_root, monkeypatch):
    monkeypatch.setattr(credentials, "AUTH_ENABLED", False)
    monkeypatch.setattr(auth, "AUTH_ENABLED", False)
    monkeypatch.setattr(auth, "_verify_family_guardian_pin", lambda *_: None)
    app = FastAPI()
    app.include_router(auth.router, prefix="/auth")

    @app.get("/who")
    async def who(_=Depends(auth.require_auth)):
        return get_current_user().id

    @app.websocket("/ws")
    async def socket(ws: WebSocket):
        token = await auth.ws_require_auth(ws)
        if token is auth.ws_auth_failed:
            return
        try:
            await ws.accept()
            await ws.send_text(get_current_user().id)
            await ws.receive()
        finally:
            reset_current_user(token)

    return app


@pytest.mark.parametrize("fault", ["denied", "bad_json", "invalid", "missing", "duplicate", "wrong_type"])
def test_registry_preserves_original_and_verified_copy(local, monkeypatch, fault):
    child = family.create_family_profile("child")
    path, copy = family._registry_file(), family._last_good_file()
    verified = copy.read_bytes()
    assert json.loads(verified)["profiles"][-1]["id"] == child["id"]
    if fault == "denied":
        fail_read(monkeypatch, path)
    elif fault == "missing":
        path.unlink()
    elif fault == "bad_json":
        path.write_bytes(verified[:-1])
    else:
        raw = json.loads(verified)
        if fault == "invalid":
            raw["profiles"] = []
        elif fault == "duplicate":
            raw["profiles"].append(child)
        else:
            raw["profiles"][-1]["name"] = 4
        path.write_text(json.dumps(raw), encoding="utf-8")
    before = path.read_bytes() if path.exists() else None
    with TestClient(local) as client:
        assert client.get("/auth/status").status_code == 503
        assert client.get("/who").status_code == 503
        assert client.post("/auth/family-profiles", json={"action": "create", "name": "new"}).status_code == 503
    with pytest.raises(family.FamilyRegistryError):
        family.delete_family_profile(child["id"])
    assert (path.read_bytes() if path.exists() else None) == before
    assert copy.read_bytes() == verified


def test_orphan_directory_blocks_initialization(local):
    (paths.USERS_ROOT / "fp_12345678").mkdir(parents=True)
    with pytest.raises(family.FamilyRegistryError):
        family.create_family_profile("new")
    assert not family._registry_file().exists()


def test_another_profile_removes_member_closes_live_socket_and_requires_reselection(local):
    a, b = (family.create_family_profile(name)["id"] for name in ("A", "B"))
    family.set_active_family_profile_id(a)
    with TestClient(local) as first, TestClient(local) as second:
        assert first.get("/who").json() == "local-admin"
        first.cookies.set(family.LOCAL_PROFILE_COOKIE, a)
        second.cookies.set(family.LOCAL_PROFILE_COOKIE, b)
        with first.websocket_connect("/ws") as socket:
            assert socket.receive_text() == a
            deleted = second.post("/auth/family-profiles", json={"action": "delete", "profile_id": a})
            assert deleted.json()["active_profile_id"] == b
            assert socket.receive()["code"] == 4401
        assert first.get("/who").status_code == 409
        with pytest.raises(WebSocketDisconnect) as rejected:
            with first.websocket_connect("/ws"):
                pytest.fail("Retired cookie entered a different profile")
        assert rejected.value.code == 4401
        status = first.get("/auth/status").json()
        assert status["authenticated"] is False and status["user_id"] is None
        assert [p["id"] for p in status["family_profiles"]] == ["local-admin", b]
        assert first.post("/auth/family-profiles", json={"action": "create", "name": "stale"}).status_code == 409
        assert second.get("/who").json() == b
        assert json.loads(family._active_ui_pointer_file().read_bytes())["profile_id"] == "local-admin"
        with pytest.raises(family.FamilyProfileRevoked):
            family.write_active_profile_ui_pointer(profile_id=a)
        assert family.list_family_profiles()["revoked_profiles"][a] == 1
        assert first.post("/auth/family-profiles", json={"action": "switch", "profile_id": b}).is_success
        assert first.get("/who").json() == b


def test_retired_ids_are_not_reallocated_even_without_a_workspace(local, monkeypatch):
    candidates = iter(["a" * 12, "a" * 12, "b" * 12])
    monkeypatch.setattr(family, "secrets", SimpleNamespace(token_hex=lambda _: next(candidates)))
    monkeypatch.setattr(family, "ensure_user_workspace", lambda _: None)
    pid = family.create_family_profile("A")["id"]
    assert family.delete_family_profile(pid)
    assert family.create_family_profile("A")["id"] != pid
    with TestClient(local) as client:
        client.cookies.set(family.LOCAL_PROFILE_COOKIE, pid)
        assert client.get("/who").status_code == 409


HANDOFF = "/auth/session-handoff"
PUBLIC = {"x-deeptutor-frontend-host": "app.example"}


@pytest.fixture
def login(mu_isolated_root, monkeypatch):
    identity.save_user("root", "test-hash", role="admin")
    account = identity.save_user("kid", "test-hash", preset="learner")
    monkeypatch.setattr(auth, "AUTH_ENABLED", True)
    monkeypatch.setattr(credentials, "AUTH_ENABLED", True)
    monkeypatch.setattr(credentials, "AUTH_SECRET", "handoff-test-" * 4)
    monkeypatch.setattr(auth, "PRIVATE_LOGIN_HOSTS", frozenset({"private.example"}))
    monkeypatch.setattr(handoff, "load_or_create_auth_secret", lambda: "test-secret")
    store = handoff.SessionHandoffStore(mu_isolated_root / "state" / "handoff.sqlite3")
    monkeypatch.setattr(handoff, "_DEFAULT_STORE", store)
    app = FastAPI()
    app.include_router(auth.router, prefix="/auth")

    async def proxy(scope, receive, send):
        await app({**scope, "client": ("127.0.0.1", 1234)}, receive, send)

    with TestClient(proxy) as client:
        yield client, account["id"], store


def start(login, **device):
    client, uid, _ = login
    token = credentials.create_token("kid", "user", uid, **device)
    response = client.post(
        HANDOFF, json={"public_origin": "https://app.example"},
        headers={"x-deeptutor-frontend-host": "private.example", "Authorization": f"Bearer {token}"},
    )
    assert response.is_success, response.text
    return response.json()["code"]


def exchange(client, code):
    return client.post(HANDOFF + "/exchange", headers=PUBLIC, json={"code": code})


def finish(client, ticket):
    return client.post(HANDOFF + "/complete", headers=PUBLIC, json={"ticket": ticket})


@pytest.mark.parametrize("stage", ["exchange", "complete"])
@pytest.mark.parametrize("mutation", ["password", "reactivate", "device", "replace"])
def test_handoff_is_bound_to_original_person_and_generation(login, stage, mutation):
    client, uid, _ = login
    device = {}
    if mutation == "device":
        _, code, pin = device_credentials.issue_device_credential(
            user_id=uid, device_name="tablet", daily_limit_minutes=60,
            expires_at=datetime.now(timezone.utc) + timedelta(days=1),
        )
        item, _, _, _, nonce = device_credentials.begin_device_session(code, pin)
        device = {"device_credential_id": item["id"], "device_session_nonce": nonce}
    code = start(login, **device)
    if stage == "complete":
        ticket = exchange(client, code).json()["ticket"]
        claims = handoff.decrypt_ticket_payload(ticket)
        assert (claims["user_id"], claims["token_version"]) == (uid, 1)
    if mutation == "password":
        assert identity.set_password("kid", "changed")
    elif mutation == "reactivate":
        assert identity.set_disabled("kid", True)
        assert identity.set_disabled("kid", False)
    elif mutation == "device":
        assert device_credentials.revoke_device_credential(device["device_credential_id"], revoked_by="root")
    else:
        assert identity.delete_user("kid")
        assert identity.save_user("kid", "changed")["id"] != uid
    response = exchange(client, code) if stage == "exchange" else finish(client, ticket)
    assert response.status_code == 400
    assert "set-cookie" not in response.headers and "ticket" not in response.json()


def test_concurrent_completion_only_issues_one_cookie(login):
    client, uid, _ = login
    ticket = exchange(client, start(login)).json()["ticket"]
    barrier = Barrier(2)

    def complete(_):
        barrier.wait(timeout=5)
        return finish(client, ticket)

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(complete, range(2)))
    assert sorted(result.status_code for result in results) == [200, 400]
    tokens = [r.cookies["dt_token"] for r in results if "dt_token" in r.cookies]
    assert len(tokens) == 1 and credentials.decode_token(tokens[0]).user_id == uid


def test_generation_change_inside_signer_never_upgrades_a_ticket(login, monkeypatch):
    client, _, _ = login
    ticket = exchange(client, start(login)).json()["ticket"]
    signer = auth.create_token

    def raced(*args, **kwargs):
        identity.set_password("kid", "rotated")
        return signer(*args, **kwargs)

    monkeypatch.setattr(auth, "create_token", raced)
    result = finish(client, ticket)
    assert result.status_code == 400 and "set-cookie" not in result.headers
    assert finish(client, ticket).status_code == 400


@pytest.mark.parametrize("stage", ["exchange", "complete"])
def test_handoff_samples_time_after_sqlite_write_lock(login, monkeypatch, stage):
    client, _, store = login
    clock = int(datetime.now(timezone.utc).timestamp())
    monkeypatch.setattr(handoff, "time", SimpleNamespace(time=lambda: clock))
    code = start(login)
    if stage == "complete":
        ticket = exchange(client, code).json()["ticket"]
    lifetime = handoff.CODE_LIFETIME_SECONDS if stage == "exchange" else handoff.TICKET_LIFETIME_SECONDS
    clock += lifetime - 1
    initialize = store._initialize

    def delayed(db):
        initialize(db)

        def tick(sql):
            nonlocal clock
            if sql == "BEGIN IMMEDIATE":
                clock += 1

        db.set_trace_callback(tick)

    monkeypatch.setattr(store, "_initialize", delayed)
    response = exchange(client, code) if stage == "exchange" else finish(client, ticket)
    assert response.status_code == 400 and "set-cookie" not in response.headers


class Socket:
    def __init__(self):
        self.closed = asyncio.Event()

    async def close(self, *, code, reason):
        assert code == 4401 and reason
        self.closed.set()


@pytest.mark.asyncio
@pytest.mark.parametrize("action", ["guardian", "disabled", "worker"])
async def test_account_revocation_disconnects_only_affected_sockets(login, monkeypatch, action):
    _, uid, _ = login
    target, other = Socket(), Socket()
    auth._register_active_websocket(uid, target)
    auth._register_active_websocket("other", other)
    if action == "guardian":
        monkeypatch.setattr(multi_user, "_require_guardian_access", lambda *_: ("kid", {}, "guardian", False))
        monkeypatch.setattr(multi_user, "_log_supervisor_action", lambda *_, **__: None)
        await multi_user.reset_learner_credentials(
            uid, multi_user.GuardianCredentialResetPayload(new_password="new-credential"), object()
        )
    elif action == "worker":
        assert await asyncio.to_thread(identity.set_disabled, "kid", True)
    else:
        assert identity.set_disabled("kid", True)
        assert identity.set_disabled("kid", False)
    await asyncio.wait_for(target.closed.wait(), timeout=2)
    assert not other.closed.is_set()
    assert await auth.revoke_user_websockets("other") == 1
