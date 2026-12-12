"""Audit 8 D07–D12. Exercise actual resolution, file publication and grant writers."""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from io import BytesIO
import json
from pathlib import Path
import threading
from types import SimpleNamespace

from fastapi import BackgroundTasks, FastAPI, HTTPException, UploadFile
from fastapi.testclient import TestClient
import pytest

from deeptutor.api.routers import multi_user as api
from deeptutor.api.routers import reading, workspace
from deeptutor.api.routers.knowledge import files
from deeptutor.core.errors import AccessError
from deeptutor.multi_user import grants
from deeptutor.multi_user import knowledge_access as access
from deeptutor.multi_user import material_copies as copies
from deeptutor.multi_user.guardians import authorize_guardian
from deeptutor.multi_user.identity import save_user
from deeptutor.multi_user.learning_access import assigned_reading_material_ids
from deeptutor.multi_user.models import CurrentUser
from deeptutor.multi_user.paths import scope_for_user, user_context
from deeptutor.reading import ReadingStore
from deeptutor.services.workspace import ContentWorkspaceService, knowledge
from deeptutor.services.workspace.context import workspace_context

FIRST, SECOND = "a" * 16, "b" * 16
SHARED = "account:kb:atlas"


@pytest.fixture
def family(mu_isolated_root):
    admin = save_user("admin", "unused")["id"]
    uid = save_user("learner", "unused", preset="learner")["id"]
    guardian = save_user("guardian", "unused")["id"]
    authorize_guardian(guardian, uid, ["assign_materials", "manage_restrictions"])
    grant = grants.learner_grant(uid)
    grant["learning_policy"]["reading"]["allow_upload"] = True
    grants.save_grant(uid, grant)
    learner = CurrentUser(uid, "learner", "user", scope_for_user(uid, is_admin=False))
    with user_context(learner):
        yield SimpleNamespace(
            uid=uid,
            guardian=SimpleNamespace(user_id=guardian, role="user"),
            admin=CurrentUser(admin, "admin", "admin", scope_for_user(admin, is_admin=True)),
            root=ReadingStore().root,
        )


def register(manager, name="atlas"):
    assert manager.register_connected_entry(name, {"type": "obsidian", "vault_path": "/unused"})


def assert_guarded(ref, status):
    for action in (
        access.assert_writable,
        files.delete_knowledge_base,
        lambda name: files.delete_knowledge_base_by_name(
            files.DeleteKnowledgeBaseRequest(name=name)
        ),
    ):
        with pytest.raises(AccessError) as error:
            action(ref)
        assert error.value.status_code == status
        if status == 409:
            assert SHARED in error.value.detail


@pytest.mark.parametrize("role", ["admin", "learner"])
def test_bare_name_after_local_delete_cannot_modify_account(family, role):
    with user_context(family.admin) if role == "admin" else workspace_context():
        account = access.current_kb_manager()
        register(account)
        service = ContentWorkspaceService()
        wid = service.create_workspace("Local")["workspace_id"]
        with workspace_context(wid):
            register(access.current_kb_manager())
            assert access.assert_writable("atlas").base_dir != account.base_dir
            files.delete_knowledge_base("atlas")
            for ref in ("atlas", "default", "当前知识库"):
                assert access.resolve_kb(ref).id == SHARED
                assert_guarded(ref, 409)
            assert access.assert_writable(SHARED).base_dir == account.base_dir
        management = knowledge.library_request.set(True)
        viewer = knowledge.library_viewer.set(wid)
        try:
            assert_guarded("atlas", 409)
            assert access.assert_writable(SHARED).name == "atlas"
        finally:
            knowledge.library_viewer.reset(viewer)
            knowledge.library_request.reset(management)
        service.update_workspace(wid, resources={"knowledge_bases": [SHARED]})
        with workspace_context(wid):
            for ref in ("atlas", "default"):
                assert access.resolve_kb(ref).id == SHARED
                assert_guarded(ref, 409)
            assert access.assert_writable(SHARED).id == SHARED
        service.update_workspace(wid, resources={"knowledge_bases": []})
        with workspace_context(wid):
            for ref in ("atlas", "default", SHARED):
                with pytest.raises(AccessError):
                    access.resolve_kb(ref)
                assert_guarded(ref, 403)
        assert "atlas" in account.list_knowledge_bases()
        service.update_workspace(wid, resources={"knowledge_bases": None})
        with workspace_context(wid):
            files.delete_knowledge_base(SHARED)
        assert "atlas" not in account.list_knowledge_bases()


def test_granted_admin_library_remains_read_only(family):
    register(access.admin_kb_manager(), "guide")
    grant = grants.load_grant(family.uid)
    grant["knowledge_bases"] = [{"resource_id": "admin:kb:guide"}]
    grants.save_grant(family.uid, grant)
    with workspace_context(ContentWorkspaceService().create_workspace("A")["workspace_id"]):
        for ref in ("guide", "admin:kb:guide"):
            assert access.resolve_kb(ref).read_only
            assert_guarded(ref, 403)


def test_preview_uses_qualified_visibility_and_marks_archived_references(family, monkeypatch):
    service = ContentWorkspaceService()
    register(access.current_kb_manager())

    def create(name, selected=None, archived=False):
        wid = service.create_workspace(name, resources={"knowledge_bases": selected})[
            "workspace_id"
        ]
        if archived:
            service.update_workspace(wid, archived=True)
        return wid

    a, b, c = create("A"), create("B", [SHARED]), create("C", [])
    old, pinned = create("Old", archived=True), create("Pinned", [SHARED], True)
    with workspace_context(a):
        register(access.current_kb_manager())
        assert access.resolve_kb("atlas").id != SHARED
        assert SHARED in {row["id"] for row in access.list_visible_knowledge_bases()}
    local = knowledge.qualified_kb_id("atlas", a)
    with workspace_context(b):
        assert [row["id"] for row in access.list_visible_knowledge_bases()] == [SHARED]
        with pytest.raises(AccessError):
            access.resolve_kb(local)
    with workspace_context(c):
        assert access.list_visible_knowledge_bases() == []

    def usage(rid):
        rows = workspace.workspace_resource_usage("knowledge_bases", rid)["workspaces"]
        return {row["workspace_id"]: row for row in rows}

    rows = usage(SHARED)
    assert rows[a]["binding"] == "inherited" and rows[b]["binding"] == "explicit"
    assert rows[pinned]["archived"] and rows[pinned]["binding"] == "explicit"
    assert c not in rows and old not in rows
    assert set(usage(local)) == {a}
    with workspace_context(old):
        assert SHARED not in {row["id"] for row in access.list_visible_knowledge_bases()}
    previous = knowledge.qualified_kb_id("original", b)
    monkeypatch.setattr(knowledge, "move_aliases", lambda: {previous: local})
    service.update_workspace(b, resources={"knowledge_bases": None})
    assert usage(local)[b]["binding"] == "alias"
    with workspace_context(b):
        assert local in {row["id"] for row in access.list_visible_knowledge_bases()}
    service.update_workspace(b, resources={"knowledge_bases": [SHARED]})

    # A chain of historical IDs must resolve once for both previews and lists.
    moved = knowledge.qualified_kb_id("moved", a)
    monkeypatch.setattr(knowledge, "move_aliases", lambda: {SHARED: moved, moved: local})
    assert usage(SHARED) == usage(local)
    assert usage(local)[b]["binding"] == "explicit"
    with workspace_context(b):
        assert [row["id"] for row in access.list_visible_knowledge_bases()] == [local]
    monkeypatch.setattr(knowledge, "move_aliases", lambda: {moved: SHARED})
    with workspace_context(a):
        assert access.resolve_kb("moved").id == SHARED
        assert_guarded("moved", 409)


@pytest.fixture
def books(family):
    with user_context(family.admin):
        store = ReadingStore()
        for mid in (FIRST, SECOND):
            store.ingest_units(mid, filename=f"{mid}.txt", units=["one", "two", mid])
        family.source = store.root
    return family


def assign(family, *ids):
    return api.assign_guardian_materials(
        family.uid, api.GuardianMaterialsPayload(book_ids=list(ids)), family.guardian
    )


def material_ids(family):
    return grants.load_grant(family.uid)["learning_policy"]["reading"]["material_ids"]


def upload(data, *, reuse=False):
    result = asyncio.run(
        reading.upload_material(
            BackgroundTasks(),
            UploadFile(BytesIO(data), filename="mine.txt"),
            reuse=reuse,
            material_kind=None,
            material_kind_form=None,
        )
    )
    return result.material_id


def test_learner_can_remove_upload_but_not_assigned_content_or_reused_bytes(books):
    assign(books, FIRST)
    personal = upload(b"My personal upload.")
    assert assigned_reading_material_ids() == {personal, FIRST}
    assert reading.delete_material(personal)["deleted"]
    assert assigned_reading_material_ids() == {FIRST}
    reading.record_personal_upload(FIRST)
    with pytest.raises(HTTPException) as denied:
        reading.delete_material(FIRST)
    assert denied.value.status_code == 403
    assign(books)
    assert FIRST not in assigned_reading_material_ids()
    grants.assign_reading_materials(books.uid, ["*"])
    with pytest.raises(HTTPException) as revoked:
        reading.delete_material(FIRST)
    assert revoked.value.status_code == 403
    assign(books, FIRST)
    assert (books.root / FIRST / "manifest.json").is_file()
    with user_context(books.admin):
        assert reading.delete_material(FIRST)["deleted"]


def test_reupload_of_identical_bytes_keeps_assigned_content_without_a_catalog_row(books, tmp_path):
    data = b"Guardian supplied content."
    source = tmp_path / "source.txt"
    source.write_bytes(data)
    with user_context(books.admin):
        mid = ReadingStore().ingest(source).material_id
    assign(books, mid)
    notes = books.root / mid / "annotations.json"
    notes.write_text("[]")
    assert upload(data, reuse=True) == mid
    with pytest.raises(HTTPException) as error:
        reading.delete_material(mid)
    assert error.value.status_code == 403
    alias = upload(data, reuse=False)
    assert alias != mid
    assert reading.delete_material(alias)["deleted"]
    assert notes.read_text() == "[]"
    assert ReadingStore().manifest(mid).material_id == mid


@pytest.mark.parametrize("after_rename", [False, True])
def test_second_rename_error_compensates_first_publication(books, monkeypatch, after_rename):
    rename = Path.rename

    def fail_second(path, dest):
        if dest == books.root / SECOND:
            assert (books.root / FIRST / copies.ASSIGNMENT).is_file()
            if after_rename:
                rename(path, dest)
            raise OSError("rename failed")
        return rename(path, dest)

    monkeypatch.setattr(Path, "rename", fail_second)
    with pytest.raises(HTTPException) as error:
        assign(books, FIRST, SECOND)
    assert error.value.status_code == 500
    assert material_ids(books) == []
    assert not any((books.root / mid).exists() for mid in (FIRST, SECOND))


def test_missing_local_media_source_refuses_first_assignment(books):
    with user_context(books.admin):
        ReadingStore().ingest_units(
            FIRST, filename="lecture.mp3", units=["text"], render_mode="audio", raw_data=b"audio"
        )
    (books.source / FIRST / "raw/lecture.mp3").unlink()
    with pytest.raises(HTTPException) as error:
        assign(books, FIRST)
    assert error.value.status_code == 400
    assert not (books.root / FIRST).exists()
    assert material_ids(books) == []


def test_second_copy_error_publishes_nothing(books, monkeypatch):
    original = copies.shutil.copytree

    def fail_second(source, destination, *args, **kwargs):
        if Path(source).name == SECOND:
            raise OSError("second copy failed")
        return original(source, destination, *args, **kwargs)

    monkeypatch.setattr(copies.shutil, "copytree", fail_second)
    with pytest.raises(HTTPException) as error:
        assign(books, FIRST, SECOND)
    assert error.value.status_code == 500
    assert not any((books.root / mid).exists() for mid in (FIRST, SECOND))
    assert not list(books.root.glob(".assign-*"))
    assert material_ids(books) == []


@pytest.mark.parametrize("after_replace", [False, True])
def test_failed_grant_write_only_removes_unadopted_new_content(books, monkeypatch, after_replace):
    assign(books, FIRST)
    notes = books.root / FIRST / "annotations.json"
    notes.write_text("learner notes")
    original = grants.atomic_write_text

    def fail(path, data):
        if after_replace:
            original(path, data)
        raise OSError("write failed")

    monkeypatch.setattr(grants, "atomic_write_text", fail)
    grant = grants.load_grant(books.uid)
    grant["learning_policy"]["reading"]["material_ids"] = [FIRST, SECOND]
    with pytest.raises(HTTPException) as error:
        api.put_user_grants(books.uid, api.GrantPayload(grant=grant))
    assert error.value.status_code == 500
    assert (books.root / SECOND).exists() is after_replace
    assert material_ids(books) == ([FIRST, SECOND] if after_replace else [FIRST])
    assert notes.read_text() == "learner notes"


@pytest.mark.parametrize("damage", ["empty", "source", "target", "changed", "both"])
def test_reassignment_validates_source_target_and_persisted_digest(books, damage):
    source, target = books.source / FIRST, books.root / FIRST
    if damage == "empty":
        target.mkdir(parents=True, exist_ok=True)
    else:
        (source / "annotations.json").write_text("private admin notes")
        assign(books, FIRST)
        assert not (target / "annotations.json").exists()
        marker = json.loads((target / copies.ASSIGNMENT).read_text())
        assert marker["source_id"] == FIRST and len(marker["sha256"]) == 64
        (target / copies.ASSIGNMENT).unlink()  # upgrade an intact legacy copy
        assign(books, FIRST)
        assert (target / copies.ASSIGNMENT).is_file()
        assign(books)
    notes = target / "annotations.json"
    notes.write_text("keep mine")
    unit = "units/0002.txt"
    if damage in ("source", "target"):
        ((source if damage == "source" else target) / unit).unlink()
    elif damage in ("changed", "both"):
        (source / unit).write_text("changed source")
        if damage == "both":
            (target / unit).write_text("changed source")
    with pytest.raises(HTTPException) as error:
        assign(books, FIRST)
    assert error.value.status_code == 400
    assert material_ids(books) == []
    assert notes.read_text() == "keep mine"


def restrict(books, revision=None):
    payload = api.GuardianRestrictionsPayload(
        age_band="13-15",
        allowed_surfaces=["reading"],
        allow_upload=False,
        extensions=[],
        expected_revision=revision,
    )
    return asyncio.run(api.put_guardian_restrictions(books.uid, payload, books.guardian))


def test_revision_survives_http_response_models_and_legacy_client(family):
    app = FastAPI()
    app.include_router(api.router)
    app.dependency_overrides[api.require_admin] = lambda: family.admin
    app.dependency_overrides[api.require_auth] = lambda: family.guardian
    with TestClient(app) as client:
        url = f"/users/{family.uid}/grants"
        restrictions = f"/learners/{family.uid}/restrictions"
        snapshot = client.get(url).json()
        assert client.get(restrictions).json()["revision"] == snapshot["revision"]
        snapshot["grant"]["skills"] = [{"id": "updated"}]
        saved = client.put(url, json={"grant": snapshot["grant"]})
        assert saved.status_code == 200 and saved.json()["revision"] != snapshot["revision"]
        stale = {"grant": snapshot["grant"], "expected_revision": snapshot["revision"]}
        assert client.put(url, json=stale).status_code == 409
        assert client.get(url).json()["revision"] == saved.json()["revision"]


def test_same_revision_allows_exactly_one_concurrent_admin_save(family):
    ready = threading.Barrier(2)

    def save(skill):
        snapshot = api.get_user_grants(family.uid)
        snapshot["grant"]["skills"] = [{"id": skill}]
        payload = api.GrantPayload(grant=snapshot["grant"], expected_revision=snapshot["revision"])
        ready.wait(timeout=10)
        try:
            api.put_user_grants(family.uid, payload)
            return 200
        except HTTPException as exc:
            return exc.status_code

    with ThreadPoolExecutor(2) as pool:
        outcomes = list(pool.map(save, ("a", "b")))
    assert sorted(outcomes) == [200, 409]
    assert grants.load_grant(family.uid)["skills"] == [{"id": ("a", "b")[outcomes.index(200)]}]


def test_stale_restrictions_and_full_editor_conflict_before_publishing(books):
    snapshot = api.get_user_grants(books.uid)
    view = api.get_guardian_restrictions(books.uid, books.guardian)
    assert snapshot["revision"] == view["revision"]
    assign(books, FIRST)
    snapshot["grant"]["learning_policy"]["reading"]["material_ids"] = [SECOND]
    stale = api.GrantPayload(grant=snapshot["grant"], expected_revision=snapshot["revision"])
    for submit in (
        lambda: restrict(books, view["revision"]),
        lambda: api.put_user_grants(books.uid, stale),
    ):
        with pytest.raises(HTTPException) as error:
            submit()
        assert error.value.status_code == 409
        assert material_ids(books) == [FIRST]
        assert not (books.root / SECOND).exists()
    latest = api.get_user_grants(books.uid)
    latest["grant"]["skills"] = [{"id": "drawing"}]
    saved = api.put_user_grants(
        books.uid, api.GrantPayload(grant=latest["grant"], expected_revision=latest["revision"])
    )
    assert saved["revision"] != latest["revision"]
    assert material_ids(books) == [FIRST]


@pytest.mark.parametrize("narrow", ["assign", "restrictions"])
def test_interleaved_narrow_updates_read_after_lock_acquisition(books, monkeypatch, narrow):
    # Pause the first request on its way into the writer lock. Another writer
    # commits before it enters. A pre-lock read/modify/write loses that commit.
    original = grants._grant_write_lock
    entered, proceed = threading.Event(), threading.Event()

    @contextmanager
    def delayed(path):
        if not entered.is_set():
            entered.set()
            assert proceed.wait(10)
        with original(path):
            yield

    monkeypatch.setattr(grants, "_grant_write_lock", delayed)
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = (
            pool.submit(assign, books, FIRST)
            if narrow == "assign"
            else pool.submit(restrict, books)
        )
        try:
            assert entered.wait(10)
            grant = api.get_user_grants(books.uid)["grant"]
            grant["skills"] = [{"id": "admin"}]
            if narrow == "assign":
                grant["learning_policy"]["age_band"] = "13-15"
            else:
                grant["learning_policy"]["reading"]["material_ids"] = [FIRST]
            api.put_user_grants(books.uid, api.GrantPayload(grant=grant))  # legacy client
        finally:
            proceed.set()
        pending.result(timeout=10)
    current = grants.load_grant(books.uid)
    assert current["skills"] == [{"id": "admin"}]
    assert current["learning_policy"]["age_band"] == "13-15"
    assert material_ids(books) == [FIRST]
