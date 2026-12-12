"""Offline end-to-end regressions for the KS editing protocol and storage."""

from __future__ import annotations

import copy

import pytest

from deeptutor.reading.knowledge_sheet import _deck_dir, save_deck
from deeptutor.reading.models import ReadingError
from tests.reading import test_ks_reconcile as _fixtures

ks_env = _fixtures.ks_env


@pytest.fixture
def editable_sheet(ks_env):
    mid, store = ks_env["material_id"], ks_env["store"]
    deck = _fixtures._golden_for_material(mid, "ksd_wave_a_edits")
    save_deck(store, mid, deck, workspace_id="default")
    route = f"/api/reading/materials/{mid}/knowledge-sheets/{deck['deckId']}"
    return ks_env["client"], route, _deck_dir(store, mid, deck["deckId"]), deck


def _persisted_files(folder):
    return {p.relative_to(folder): p.read_bytes() for p in folder.rglob("*.json")}


def _rollback(client, url, snapshot, version):
    return client.post(
        f"{url}/snapshots/rollback",
        json={
            "snapshot_id": snapshot["snapshot_id"],
            "expected_seq": snapshot["seq"],
            "expected_version": version,
        },
    )


def test_snapshot_occ_rejects_reused_slot_and_concurrent_edit(editable_sheet):
    client, url, folder, _ = editable_sheet
    first = None
    nid = "ks_mot_c_unif"
    for i in range(1, 12):
        resp = client.patch(f"{url}/overrides", json={"nodes": {nid: {"customNote": f"V{i}"}}})
        assert resp.status_code == 200, resp.text
        body = resp.json()
        if i == 1:
            first = body["snapshots"][0]
    latest = body["snapshots"][0]
    version = body["user_overrides"]["version"]
    assert first["snapshot_id"] == latest["snapshot_id"] == "snap_001"
    assert [s["seq"] for s in body["snapshots"]] == list(range(11, 1, -1))
    before = _persisted_files(folder)
    for stale, edit in ((first, version), (latest, version - 1)):
        conflict = _rollback(client, url, stale, edit)
        assert conflict.status_code == 409, conflict.text[:200]
        detail = str(conflict.json()["detail"]).lower()
        assert any(word in detail for word in ("刷新", "refresh", "reload"))
        assert _persisted_files(folder) == before
    assert first["baseRev"] == latest["baseRev"] == 1
    assert client.get(url).json()["deck"]["userOverrides"]["nodes"][nid]["customNote"] == "V11"
    restored = _rollback(client, url, latest, version)
    assert restored.status_code == 200, restored.text
    layer = restored.json()["user_overrides"]
    assert layer["nodes"][nid]["customNote"] == "V10"
    assert layer["version"] == version + 1


def test_cross_base_snapshot_uses_its_archived_nodes(ks_env, editable_sheet):
    client, url, _, old = editable_sheet
    changed, gone = "ks_mot_c_unif", "ks_mot_c_accel"
    moved = f"{changed}_r2"
    notes = {changed: {"customNote": "保留并迁移"}, gone: {"customNote": "待认领"}}
    first = client.patch(f"{url}/overrides", json={"nodes": notes})
    assert first.status_code == 200, first.text
    # The next edit snapshots those notes, then removes them from the live layer.
    clear = client.patch(f"{url}/overrides", json={"nodes": {changed: None, gone: None}})
    assert clear.status_code == 200, clear.text
    snap = clear.json()["snapshots"][0]
    next_deck = copy.deepcopy(old)
    page = next_deck["pages"][0]
    page["nodes"] = [
        n for n in page["nodes"]
        if n["id"] != gone and not n["id"].startswith("ks_mot_l_accel")
    ]
    next(n for n in page["nodes"] if n["id"] == changed)["id"] = moved
    for edge in page["edges"]:
        if edge["target"] == changed:
            edge["target"] = moved
    kept = {n["id"] for n in page["nodes"]}
    page["edges"] = [e for e in page["edges"] if e["source"] in kept and e["target"] in kept]
    save_deck(ks_env["store"], ks_env["material_id"], next_deck, workspace_id="default")
    current = client.get(url).json()["deck"]
    assert current["aiBaseRev"] == 2 and not current["userOverrides"]["nodes"]
    result = _rollback(client, url, snap, current["userOverrides"]["version"])
    assert result.status_code == 200, result.text
    layer = result.json()["user_overrides"]
    assert set(layer["nodes"]) == {moved}
    assert layer["nodes"][moved]["migratedFrom"] == changed
    assert layer["nodes"][moved]["customNote"] == "保留并迁移"
    assert [(d["originalNodeId"], d["patch"]["customNote"]) for d in layer["detachedOverrides"]] == [
        (gone, "待认领")
    ]
    assert result.json()["snapshots"][0]["baseRev"] == 2
    assert client.get(url).json()["deck"]["userOverrides"] == layer


def test_101st_detached_note_rejects_rebuild_before_any_writes(ks_env, editable_sheet):
    client, url, folder, original = editable_sheet
    mid, store = ks_env["material_id"], ks_env["store"]
    populated = copy.deepcopy(original)
    page = populated["pages"][0]
    notes = {}
    for i in range(100):
        nid = f"ks_archived_{i:03d}"
        page["nodes"].append({
            "id": nid, "title": f"archive{i}", "tier": "concept", "zoomLevel": "L3",
            "parentId": "ks_mot_p_linear", "orderIndex": 10 + i,
            "sourceAnchors": [{"materialId": mid, "locator": 31, "groundingType": "verbatim_source"}],
        })
        page["edges"].append({
            "id": f"e_archived_{i:03d}", "kind": "brace_child",
            "source": "ks_mot_p_linear", "target": nid,
        })
        notes[nid] = {"customNote": f"note {i}"}
    save_deck(store, mid, populated, workspace_id="default")
    seeded = client.patch(f"{url}/overrides", json={"nodes": notes})
    assert seeded.status_code == 200, seeded.text
    save_deck(store, mid, original, workspace_id="default")
    pending = client.get(url).json()["deck"]["userOverrides"]["detachedOverrides"]
    assert {d["originalNodeId"]: d["patch"]["customNote"] for d in pending} == {
        nid: patch["customNote"] for nid, patch in notes.items()
    }
    last = "ks_mot_c_varcirc"
    resp = client.patch(f"{url}/overrides", json={"nodes": {last: {"customNote": "note 101"}}})
    assert resp.status_code == 200, resp.text
    reduced = copy.deepcopy(original)
    page = reduced["pages"][0]
    page["nodes"] = [n for n in page["nodes"] if n["id"] != last]
    page["edges"] = [e for e in page["edges"] if e["target"] != last]
    before = _persisted_files(folder)
    with pytest.raises((ValueError, ReadingError), match="100") as rejected:
        save_deck(store, mid, reduced, workspace_id="default")
    assert any(word in str(rejected.value).lower() for word in ("导出", "export"))
    assert _persisted_files(folder) == before
    saved = client.get(url).json()["deck"]["userOverrides"]
    assert saved["detachedOverrides"] == pending
    assert saved["nodes"][last]["customNote"] == "note 101"


def test_unknown_write_fields_return_422_without_side_effects(editable_sheet):
    client, url, folder, _ = editable_sheet
    box = {"locator": 12, "bboxNorm": [0.1, 0.2, 0.6, 0.7]}
    fig = {"track": "user_manual", **box}
    malformed = [
        {"titleOveride": "typo"},
        {"editedSlots": {"lawz": ["unknown"]}},
        {"figureOverride": {**fig, "captionn": "typo"}},
        {"figureOverride": {**fig, "candidateAlternatives": [{**box, "scroe": 0.8}]}},
    ]
    before = _persisted_files(folder)
    payloads = [{"nodes": {"ks_mot_c_unif": node}} for node in malformed]
    payloads += [{"page_orderr": []}, {"detached_action": {"action": "clear_all", "typo": True}}]
    for payload in payloads:
        result = client.patch(f"{url}/overrides", json=payload)
        assert result.status_code == 422, (payload, result.text[:200])
        assert _persisted_files(folder) == before
