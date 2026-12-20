"""Tests for 3-layer non-destructive reconciliation, 10-slot ring snapshots, /expand-branch OCC & subtree lock, stage-cards, bilinks & save-outcome."""

from __future__ import annotations

import copy
import json
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator
import pytest

from deeptutor.api.routers import reading
from deeptutor.api.routers import reading_knowledge_sheet as ks_router
from deeptutor.reading import ReadingCatalogStore, ReadingStore, SourceKind
from deeptutor.reading.bilinks import (
    query_unified_bilinks,
    sync_knowledge_sheet_bilinks,
    sync_note_outline_bilinks,
)
from deeptutor.reading.knowledge_sheet import (
    _deck_dir,
    _sanitize_node_patch,
    _validate_and_apply_branch_ops,
    apply_overrides_patch,
    apply_overrides_to_deck,
    expand_branch_with_occ,
    merge_deck_layers,
    save_deck,
)
from deeptutor.reading.models import OutlineEntry, ReadingError
from deeptutor.reading.outcomes import OutcomeStore
from deeptutor.services.path_service import PathService
from deeptutor.services.session import get_sqlite_session_store
from deeptutor.services.storage.store_registry import SQLiteStoreRegistry

ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = ROOT / "deeptutor" / "reading" / "schemas" / "knowledge_sheet.schema.json"
GOLDEN_DECK_PATH = ROOT / "tests" / "fixtures" / "knowledge_sheet" / "golden_deck_v1.json"
OPENAPI_PATH = ROOT / "web" / "contracts" / "schema" / "openapi.json"


@pytest.fixture
def ks_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "data"))
    PathService.reset_instance()
    SQLiteStoreRegistry.reset_all(runtime_home=False)
    ks_router._INFLIGHT.clear()

    app = FastAPI()
    app.include_router(reading.router, prefix="/api/reading")

    mid = "rm_a1b2c3d4e501"
    catalog = ReadingCatalogStore()
    catalog.upsert_material(
        content_id="a1b2c3d4e5010001",
        material_id=mid,
        filename="mechanics.txt",
        title="高中物理力学",
        source_kind=SourceKind.FILE,
        status="ready",
    )
    store = ReadingStore(catalog.root)
    store.ingest_units(
        mid,
        filename="mechanics.txt",
        units=[f"第 {i} 页：匀速直线运动与牛顿第二定律 F = ma。" for i in range(1, 130)],
        unit="page",
        title="高中物理力学",
        outline=[
            OutlineEntry(locator=12, title="匀速直线运动", level=1),
            OutlineEntry(locator=15, title="匀变速直线运动", level=1),
        ],
    )

    with TestClient(app) as client:
        yield {
            "client": client,
            "store": store,
            "catalog": catalog,
            "material_id": mid,
            "db_path": Path(get_sqlite_session_store().db_path),
            "tmp_path": tmp_path,
        }
    ks_router._INFLIGHT.clear()
    SQLiteStoreRegistry.reset_all(runtime_home=False)
    PathService.reset_instance()


def _golden_for_material(mid: str, deck_id: str = "ksd_w2_test_01") -> dict:
    golden = json.loads(GOLDEN_DECK_PATH.read_text(encoding="utf-8"))
    golden["deckId"] = deck_id
    golden["sources"][0]["materialId"] = mid
    for page in golden["pages"]:
        for node in page.get("nodes") or []:
            for anchor in node.get("sourceAnchors") or []:
                anchor["materialId"] = mid
    # Ensure pg_matrix also has a concept node bound to mr_inner for contrast_matrix expand-branch tests
    mat_page = golden["pages"][2]
    if not any(n["id"] == "ks_mat_c_inner" for n in mat_page["nodes"]):
        mat_page["nodes"].append(
            {
                "id": "ks_mat_c_inner",
                "parentId": "ks_mat_r_root",
                "orderIndex": 0,
                "tier": "concept",
                "zoomLevel": "L1",
                "title": "伏安法内接",
                "sourceAnchors": [{"materialId": mid, "locator": 104, "groundingType": "verbatim_source"}],
            }
        )
        mat_page["contrastMatrix"]["groups"][0]["rows"][0]["nodeId"] = "ks_mat_c_inner"
    return golden


def test_merge_deck_layers_three_tiers_and_schema_compliance() -> None:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    validator = Draft202012Validator(schema)

    prev_ai = _golden_for_material("rm_a1b2c3d4e501", "ksd_merge_01")
    new_ai = copy.deepcopy(prev_ai)

    # Simulate AI rebuild:
    # 1. ks_mot_c_unif stays exact (Tier 1)
    # 2. ks_mot_c_accel gets a new node_id and drifts +1 page (Tier 2 migration via title/formula)
    # 3. ks_mot_p_linear is removed/renamed completely (Tier 3 -> detachedOverrides)
    pg0_nodes = new_ai["pages"][0]["nodes"]
    for n in pg0_nodes:
        if n["id"] == "ks_mot_c_accel":
            n["id"] = "ks_mot_c_accel_v2"
            n["sourceAnchors"][0]["locator"] = 16
        elif n["id"] == "ks_mot_p_linear":
            n["id"] = "ks_mot_p_completely_different"
            n["title"] = "全新非相关板块"
            n["formulas"] = []

    user_overrides = {
        "version": 3,
        "pageOrder": ["pg_newton", "pg_motion"],
        "nodes": {
            "ks_mot_c_unif": {
                "titleOverride": "我的匀速笔记",
                "collapsed": True,
                "hidden": False,
                "customNote": "注意单位换算",
                "redlineOverride": "",  # empty redline must delete redline object rather than leaving text=""
            },
            "ks_mot_c_accel": {
                "titleOverride": "",  # empty titleOverride must be ignored
                "customNote": "加速度方向与合外力一致",
                "pinnedMistakeIds": [2],
            },
            "ks_mot_p_linear": {
                "customNote": "旧主干手写批注不可丢失",
            },
        },
        "detachedOverrides": [],
    }

    merged, reconciled, report = merge_deck_layers(new_ai, user_overrides, previous_ai_base=prev_ai)

    # Tier 1 exact match
    assert "ks_mot_c_unif" in report["exact"]
    assert "ks_mot_c_unif" in reconciled["nodes"]

    # Tier 2 semantic/formula migration within +-2 pages
    assert any(m["from"] == "ks_mot_c_accel" and m["to"] == "ks_mot_c_accel_v2" for m in report["migrated"])
    assert reconciled["nodes"]["ks_mot_c_accel_v2"]["migratedFrom"] == "ks_mot_c_accel"
    assert "originalTitle" not in reconciled["nodes"]["ks_mot_c_accel_v2"]

    # Tier 3 detachedOverrides
    assert "ks_mot_p_linear" in report["detached"]
    assert len(reconciled["detachedOverrides"]) == 1
    assert reconciled["detachedOverrides"][0]["originalNodeId"] == "ks_mot_p_linear"

    # PageOrder applied while preserving unlisted pages
    assert merged["pages"][0]["pageId"] == "pg_newton"
    assert merged["pages"][1]["pageId"] == "pg_motion"
    assert len(merged["pages"]) == len(new_ai["pages"])

    # SheetNode safety: redline deleted when "", title not set to "", collapsed/hidden/customNote stay in userOverrides
    motion_nodes = {n["id"]: n for n in merged["pages"][1]["nodes"]}
    assert motion_nodes["ks_mot_c_unif"]["title"] == "我的匀速笔记"
    assert "redline" not in motion_nodes["ks_mot_c_unif"]
    assert "collapsed" not in motion_nodes["ks_mot_c_unif"]
    assert motion_nodes["ks_mot_c_accel_v2"]["title"] != ""

    errors = list(validator.iter_errors(merged))
    assert not errors, f"Reconciled deck failed schema validation: {errors}"


def test_overrides_patch_10_slot_ring_rollback_and_detached_restore(ks_env) -> None:
    store: ReadingStore = ks_env["store"]
    mid: str = ks_env["material_id"]
    client: TestClient = ks_env["client"]

    deck = _golden_for_material(mid, "ksd_ring_01")
    save_deck(store, mid, deck, workspace_id="default", status="ready", scope_hash="sh1")

    # Push 12 sequential patches -> verify 10-slot ring buffer caps at 10 and wraps snap_001..010
    for i in range(1, 13):
        resp = client.patch(
            f"/api/reading/materials/{mid}/knowledge-sheets/ksd_ring_01/overrides",
            json={
                "nodes": {
                    "ks_mot_c_unif": {
                        "titleOverride": f"版本 {i}",
                        "customNote": f"批注 {i}",
                    }
                },
                "label": f"edit_{i}",
            },
        )
        assert resp.status_code == 200, resp.text

    body = resp.json()
    assert len(body["snapshots"]) == 10
    snap_ids = [s["snapshot_id"] for s in body["snapshots"]]
    assert snap_ids[0] == "snap_002"  # 12th push overwrote slot 2 (11th overwrote slot 1)
    assert body["deck"]["pages"][0]["nodes"][2]["title"] == "版本 12"

    # Rollback to snap_002 (which recorded state BEFORE edit_12 -> "版本 11")
    rb_resp = client.post(
        f"/api/reading/materials/{mid}/knowledge-sheets/ksd_ring_01/snapshots/rollback",
        json={"snapshot_id": "snap_002", "expected_seq": 12, "expected_version": body["user_overrides"]["version"]},
    )
    assert rb_resp.status_code == 200, rb_resp.text
    rb_body = rb_resp.json()
    assert rb_body["restored_snapshot_id"] == "snap_002"
    assert rb_body["deck"]["pages"][0]["nodes"][2]["title"] == "版本 11"

    # Verify detachedOverrides restore and clear via PATCH .../overrides
    # Seed a detached override by saving a v2 deck where ks_mot_c_accel subtree is removed completely
    v2 = copy.deepcopy(deck)
    v2["pages"][0]["nodes"] = [
        n
        for n in v2["pages"][0]["nodes"]
        if n["id"] != "ks_mot_c_accel" and not n["id"].startswith("ks_mot_l_accel")
    ]
    kept_ids = {n["id"] for n in v2["pages"][0]["nodes"]}
    v2["pages"][0]["edges"] = [
        e for e in v2["pages"][0]["edges"] if e["source"] in kept_ids and e["target"] in kept_ids
    ]
    client.patch(
        f"/api/reading/materials/{mid}/knowledge-sheets/ksd_ring_01/overrides",
        json={"nodes": {"ks_mot_c_accel": {"customNote": "重要错题批注"}}},
    )
    save_deck(store, mid, v2, workspace_id="default", status="ready", scope_hash="sh1")

    get_after_rebuild = client.get(f"/api/reading/materials/{mid}/knowledge-sheets/ksd_ring_01").json()
    detached = get_after_rebuild["deck"]["userOverrides"]["detachedOverrides"]
    assert any(d["originalNodeId"] == "ks_mot_c_accel" for d in detached)

    # Restore detached override onto ks_mot_c_unif
    res_restore = client.patch(
        f"/api/reading/materials/{mid}/knowledge-sheets/ksd_ring_01/overrides",
        json={
            "detached_action": {
                "action": "restore",
                "original_node_id": "ks_mot_c_accel",
                "target_node_id": "ks_mot_c_unif",
            }
        },
    )
    assert res_restore.status_code == 200, res_restore.text
    restored_ov = res_restore.json()["user_overrides"]
    assert restored_ov["detachedOverrides"] == []
    assert restored_ov["nodes"]["ks_mot_c_unif"]["customNote"] == "重要错题批注"
    assert restored_ov["nodes"]["ks_mot_c_unif"]["migratedFrom"] == "ks_mot_c_accel"


def test_rebuild_deck_id_via_stream_preserves_user_overrides(ks_env, monkeypatch: pytest.MonkeyPatch) -> None:
    store: ReadingStore = ks_env["store"]
    mid: str = ks_env["material_id"]
    client: TestClient = ks_env["client"]

    deck = _golden_for_material(mid, "ksd_rebuild_keep_01")
    save_deck(store, mid, deck, workspace_id="default", status="ready", scope_hash="sh_keep")

    p_resp = client.patch(
        f"/api/reading/materials/{mid}/knowledge-sheets/ksd_rebuild_keep_01/overrides",
        json={"nodes": {"ks_mot_c_unif": {"titleOverride": "手工保留标题", "collapsed": True}}},
    )
    assert p_resp.status_code == 200

    async def fake_extract(store_arg, material_id_arg, *, deck_id: str, on_event=None, **kwargs):
        await on_event("skeleton", {"deck_id": deck_id, "revision": 2, "pages": [], "fsrs_heatmap": {}})
        rebuilt = _golden_for_material(material_id_arg, deck_id)
        return rebuilt, {"katex_fixed_count": 0}, {"estimated_prompt_tokens": 5, "estimated_completion_tokens": 5}, "ready"

    monkeypatch.setattr(ks_router, "extract_knowledge_sheet_deck", fake_extract)

    stream_resp = client.post(
        f"/api/reading/materials/{mid}/knowledge-sheets/stream",
        json={"force_rebuild": True, "rebuild_deck_id": "ksd_rebuild_keep_01"},
    )
    assert stream_resp.status_code == 200
    assert "ksd_rebuild_keep_01" in stream_resp.text

    loaded = client.get(f"/api/reading/materials/{mid}/knowledge-sheets/ksd_rebuild_keep_01").json()
    assert loaded["deck"]["pages"][0]["nodes"][2]["title"] == "手工保留标题"
    assert loaded["deck"]["userOverrides"]["nodes"]["ks_mot_c_unif"]["collapsed"] is True


@pytest.mark.asyncio
async def test_expand_branch_subtree_hard_lock_occ_409_and_all_archetypes(ks_env) -> None:
    store: ReadingStore = ks_env["store"]
    mid: str = ks_env["material_id"]
    db_path: Path = ks_env["db_path"]
    client: TestClient = ks_env["client"]

    deck = _golden_for_material(mid, "ksd_expand_01")
    save_deck(store, mid, deck, workspace_id="default", status="ready")

    # Put a user override on target node so protected_override_ids triggers
    client.patch(
        f"/api/reading/materials/{mid}/knowledge-sheets/ksd_expand_01/overrides",
        json={"nodes": {"ks_mot_c_unif": {"titleOverride": "用户自定义标题"}}},
    )

    # 1. Subtree hard lock rejects sibling/root mutation
    with pytest.raises(ReadingError, match="subtree hard lock"):
        await expand_branch_with_occ(
            store,
            db_path,
            mid,
            "ksd_expand_01",
            page_id="pg_motion",
            target_node_id="ks_mot_c_unif",
            instruction="越权修改兄弟节点",
            client_ai_rev=1,
            proposed_ops=[
                {
                    "op": "update_node_slots",
                    "page_id": "pg_motion",
                    "node_id": "ks_mot_c_accel",  # sibling!
                    "slot_patch": {"slots": {"features": ["非法修改"]}},
                }
            ],
            use_node_katex=False,
        )

    with pytest.raises(ReadingError, match="cannot expand root"):
        await expand_branch_with_occ(
            store,
            db_path,
            mid,
            "ksd_expand_01",
            page_id="pg_motion",
            target_node_id="ks_mot_r_root",
            instruction="扩写根节点",
            client_ai_rev=1,
            use_node_katex=False,
        )

    # 2. Valid expand across brace_taxonomy via HTTP endpoint
    exp1 = client.post(
        f"/api/reading/materials/{mid}/knowledge-sheets/ksd_expand_01/expand-branch",
        json={
            "mode": "template",
            "page_id": "pg_motion",
            "target_node_id": "ks_mot_c_unif",
            "instruction": "补充匀速直线运动的图像斜率判据",
            "depth_delta": 1,
            "include_examples": True,
            "client_ai_rev": 1,
        },
    )
    assert exp1.status_code == 200, exp1.text
    env1 = exp1.json()
    assert env1["base_ai_rev"] == 1
    assert env1["new_ai_rev"] == 2
    assert "ks_mot_c_unif" in env1["protected_override_ids"]
    assert env1["inverse_ops"]
    assert env1["budget_warning"]["suggestion"] in {"none", "split_subpage"}

    # User titleOverride MUST still win in synthesized deck!
    nodes_after = {n["id"]: n for n in env1["deck"]["pages"][0]["nodes"]}
    assert nodes_after["ks_mot_c_unif"]["title"] == "用户自定义标题"

    # 3. Stale client_ai_rev=1 -> 409 Conflict OCC
    occ_resp = client.post(
        f"/api/reading/materials/{mid}/knowledge-sheets/ksd_expand_01/expand-branch",
        json={
            "mode": "template",
            "page_id": "pg_motion",
            "target_node_id": "ks_mot_c_unif",
            "instruction": "并发旧版本请求",
            "client_ai_rev": 1,
        },
    )
    assert occ_resp.status_code == 409
    assert occ_resp.json()["detail"]["code"] == "ai_rev_conflict"
    assert occ_resp.json()["detail"]["current_ai_rev"] == 2

    # 4. Expand axiom_derivation (rev=2 -> 3) & contrast_matrix (rev=3 -> 4)
    exp_ax = client.post(
        f"/api/reading/materials/{mid}/knowledge-sheets/ksd_expand_01/expand-branch",
        json={
            "mode": "template",
            "page_id": "pg_newton",
            "target_node_id": "ks_new_l_impulse",
            "instruction": "补充动量守恒碰撞分类",
            "client_ai_rev": 2,
        },
    )
    assert exp_ax.status_code == 200, exp_ax.text
    assert exp_ax.json()["new_ai_rev"] == 3

    exp_mat = client.post(
        f"/api/reading/materials/{mid}/knowledge-sheets/ksd_expand_01/expand-branch",
        json={
            "mode": "template",
            "page_id": "pg_matrix",
            "target_node_id": "ks_mat_c_inner",
            "instruction": "补充内接法系统误差表达式",
            "client_ai_rev": 3,
        },
    )
    assert exp_mat.status_code == 200, exp_mat.text
    assert exp_mat.json()["new_ai_rev"] == 4

    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    errors = list(Draft202012Validator(schema).iter_errors(exp_mat.json()["deck"]))
    assert not errors, f"Expanded deck failed schema check: {errors}"


def test_stage_cards_bilinks_and_save_outcome_closure(ks_env) -> None:
    store: ReadingStore = ks_env["store"]
    mid: str = ks_env["material_id"]
    db_path: Path = ks_env["db_path"]
    client: TestClient = ks_env["client"]

    deck = _golden_for_material(mid, "ksd_closure_01")
    save_deck(store, mid, deck, workspace_id="default", status="ready")

    # 1. Stage cards with source_kind="knowledge_sheet" + deduplication
    stage_payload = {
        "items": [
            {
                "node_id": "ks_mot_c_unif",
                "item_kind": "formula",
                "question": "匀速直线运动的核心位移公式是什么？",
                "correct_answer": "$s = v_0 t$",
                "explanation": "速度恒定不变时的位移规律",
                "source_excerpt": "匀速直线运动",
                "locator": 12,
            },
            {
                "node_id": "ks_mot_c_accel",
                "item_kind": "redline",
                "question": "刹车类问题应用匀变速公式的前提红线是什么？",
                "correct_answer": "必须先判停下时间 t_stop = v0 / |a|",
                "locator": 15,
            },
        ],
        "language": "zh",
    }
    st1 = client.post(
        f"/api/reading/materials/{mid}/knowledge-sheets/ksd_closure_01/stage-cards",
        json=stage_payload,
    )
    assert st1.status_code == 200, st1.text
    b1 = st1.json()
    assert b1["created_count"] == 2
    assert b1["deduplicated_count"] == 0
    assert all(c["source_kind"] == "knowledge_sheet" for c in b1["cards"])

    # Repeat -> deduplicated
    st2 = client.post(
        f"/api/reading/materials/{mid}/knowledge-sheets/ksd_closure_01/stage-cards",
        json=stage_payload,
    )
    assert st2.status_code == 200
    assert st2.json()["deduplicated_count"] == 2

    # 2. Save to Learning Outcomes + automatic bilinks sync
    out_resp = client.post(
        f"/api/reading/materials/{mid}/knowledge-sheets/ksd_closure_01/save-outcome",
        json={"title": "高中物理力学全景挂图沉淀", "include_clozes": True},
    )
    assert out_resp.status_code == 200, out_resp.text
    out_body = out_resp.json()
    assert out_body["metadata"]["artifact_kind"] == "knowledge_sheet"
    assert out_body["metadata"]["deck_id"] == "ksd_closure_01"
    assert out_body["links_indexed"] >= 2

    saved_outcome = OutcomeStore(store).get(out_body["outcome_id"])
    assert saved_outcome["metadata"]["artifact_kind"] == "knowledge_sheet"

    # Query unified bilinks at locator=12 -> returns knowledge sheet backlink with /sheet-print/... href
    bl = query_unified_bilinks(
        db_path,
        material_id=mid,
        material_title="高中物理力学",
        locator=12,
    )
    assert any(n["doc_id"] == "ksd_closure_01" and "/sheet-print/ksd_closure_01" in n["href"] for n in bl["incoming_notes"])

    # Verify note fallback scan still triggers if only knowledge_sheet rows exist (synced_rows_exist scoped to 'note')
    sync_note_outline_bilinks(db_path, doc_id="doc_n1", title="力学笔记", content="参考 [[高中物理力学#p.12]]")
    bl2 = query_unified_bilinks(db_path, material_id=mid, material_title="高中物理力学", locator=12)
    doc_ids = {n["doc_id"] for n in bl2["incoming_notes"]}
    assert {"ksd_closure_01", "doc_n1"}.issubset(doc_ids)

    # Scanned/empty unit text tolerance in save-outcome
    (store._dir(mid) / "units" / "0012.txt").write_text("", encoding="utf-8")
    (store._dir(mid) / "units" / "0015.txt").write_text("", encoding="utf-8")
    out_scanned = client.post(
        f"/api/reading/materials/{mid}/knowledge-sheets/ksd_closure_01/save-outcome",
        json={"title": "纯扫描无文本图集沉淀"},
    )
    assert out_scanned.status_code == 200, out_scanned.text


def test_openapi_browser_op_budget_and_figure_crop_surface() -> None:
    openapi = json.loads(OPENAPI_PATH.read_text(encoding="utf-8"))
    # The course pilot has a separate exact method/path allowlist in CI.
    contract = (ROOT / "web/scripts/contract-domains.mjs").read_text(encoding="utf-8")
    block = contract.split("const studyOperations = new Set(", 1)[1].split("]);", 1)[0]
    pilot = {line.strip().strip('",') for line in block.splitlines() if '"' in line}
    assert len(pilot) == 22
    published, seen = set(), set()
    for path, item in openapi["paths"].items():
        for method, op in item.items():
            if not isinstance(op, dict) or op.get("x-contract-surface") not in {"browser", "admin"}:
                continue
            key = f"{method.upper()} {path}"
            if path.startswith("/api/courses/{course_id}/study"):
                assert key in pilot and op["x-contract-surface"] == "browser"
                seen.add(key)
            else:
                published.add(key)
    assert seen == pilot
    assert 0 < len(published) <= 678
    fig_op = openapi["paths"]["/api/reading/materials/{material_id}/knowledge-sheets/figure-crop"]["get"]
    assert fig_op["x-contract-surface"] == "internal"


@pytest.mark.asyncio
async def test_expand_branch_cross_page_reparent_and_gate_scoping(ks_env) -> None:
    store: ReadingStore = ks_env["store"]
    mid: str = ks_env["material_id"]
    db_path: Path = ks_env["db_path"]

    deck = _golden_for_material(mid, "ksd_scope_lock_01")
    # Seed an untouched sibling node with un-normalized formulas/sourceAnchors that Gate 1/2 would mutate if run page-wide
    pg0 = deck["pages"][0]
    sibling_node = next(n for n in pg0["nodes"] if n["id"] == "ks_mot_c_accel")
    sibling_node["formulas"] = [
        {"id": "f_sib_raw", "latex": "v = v_0 + a t", "katexVerified": False},
    ]
    sibling_node["sourceAnchors"] = [
        {
            "materialId": mid,
            "locator": 15,
            "quote": "与文本完全不匹配的虚构引用句",
            "groundingType": "verbatim_source",
        }
    ]
    save_deck(store, mid, deck, workspace_id="default", status="ready")
    disk_v1 = json.loads(
        (_deck_dir(store, mid, "ksd_scope_lock_01") / "ai_base.v1.json").read_text(encoding="utf-8")
    )
    orig_sibling_v1 = next(n for n in disk_v1["pages"][0]["nodes"] if n["id"] == "ks_mot_c_accel")
    orig_sibling_json = json.dumps(orig_sibling_v1, sort_keys=True, ensure_ascii=False)

    # (a) Cross-page page_id op rejected in _validate_and_apply_branch_ops
    with pytest.raises(ReadingError, match="page_id"):
        _validate_and_apply_branch_ops(
            copy.deepcopy(pg0),
            "ks_mot_c_unif",
            [
                {
                    "op": "update_node_slots",
                    "page_id": "pg_newton",
                    "node_id": "ks_mot_c_unif",
                    "slot_patch": {"slots": {"features": ["跨页注入"]}},
                }
            ],
        )

    # (b) Reparenting upsert_node outside subtree rejected
    # b1: reparent target_node_id onto root/other parent
    with pytest.raises(ReadingError, match="reparent"):
        _validate_and_apply_branch_ops(
            copy.deepcopy(pg0),
            "ks_mot_c_unif",
            [
                {
                    "op": "upsert_node",
                    "page_id": "pg_motion",
                    "node": {
                        "id": "ks_mot_c_unif",
                        "parentId": "ks_mot_r_root",
                        "tier": "concept",
                        "zoomLevel": "L1",
                        "title": "篡改父节点",
                    },
                }
            ],
        )

    # b2: reparent an existing descendant outside target subtree onto sibling
    descendant_id = next(
        (n["id"] for n in pg0["nodes"] if n.get("parentId") == "ks_mot_c_unif"),
        None,
    )
    if descendant_id is None:
        pg0_with_child = copy.deepcopy(pg0)
        descendant_id = "ks_mot_l_unif_child"
        pg0_with_child["nodes"].append(
            {
                "id": descendant_id,
                "parentId": "ks_mot_c_unif",
                "orderIndex": 0,
                "tier": "law",
                "zoomLevel": "L2",
                "title": "子规律",
            }
        )
    else:
        pg0_with_child = copy.deepcopy(pg0)

    with pytest.raises(ReadingError, match="reparent"):
        _validate_and_apply_branch_ops(
            copy.deepcopy(pg0_with_child),
            "ks_mot_c_unif",
            [
                {
                    "op": "upsert_node",
                    "page_id": "pg_motion",
                    "node": {
                        "id": descendant_id,
                        "parentId": "ks_mot_c_accel",
                        "tier": "law",
                        "zoomLevel": "L2",
                        "title": "逃逸子节点",
                    },
                }
            ],
        )

    # b3: hijack existing external sibling node into target subtree
    with pytest.raises(ReadingError, match="external node"):
        _validate_and_apply_branch_ops(
            copy.deepcopy(pg0),
            "ks_mot_c_unif",
            [
                {
                    "op": "upsert_node",
                    "page_id": "pg_motion",
                    "node": {
                        "id": "ks_mot_c_accel",
                        "parentId": "ks_mot_c_unif",
                        "tier": "concept",
                        "zoomLevel": "L1",
                        "title": "劫持兄弟节点",
                    },
                }
            ],
        )

    # (c) Untouched sibling sourceAnchors & formulas remain byte-for-byte identical after expand_branch_with_occ
    env = await expand_branch_with_occ(
        store,
        db_path,
        mid,
        "ksd_scope_lock_01",
        page_id="pg_motion",
        target_node_id="ks_mot_c_unif",
        instruction="补充匀速直线运动规律",
        depth_delta=1,
        include_examples=True,
        client_ai_rev=1,
        use_node_katex=False,
    )
    assert env["new_ai_rev"] == 2
    disk_v2 = json.loads(
        (_deck_dir(store, mid, "ksd_scope_lock_01") / "ai_base.v2.json").read_text(encoding="utf-8")
    )
    after_sibling = next(n for n in disk_v2["pages"][0]["nodes"] if n["id"] == "ks_mot_c_accel")
    assert json.dumps(after_sibling, sort_keys=True, ensure_ascii=False) == orig_sibling_json


def test_overrides_schema_sanitization_edited_slots_and_figure_override(ks_env) -> None:
    store: ReadingStore = ks_env["store"]
    mid: str = ks_env["material_id"]
    db_path: Path = ks_env["db_path"]
    client: TestClient = ks_env["client"]

    deck = _golden_for_material(mid, "ksd_sanitize_01")
    save_deck(store, mid, deck, workspace_id="default", status="ready")

    # (d1) Invalid figureOverride rejected with ReadingError / 422 (never silently dropped or persisted)
    invalid_figs = [
        {"track": "zero_vlm", "locator": 12},  # missing bboxNorm
        {"track": "user_manual", "locator": 12, "bboxNorm": [0.8, 0.2, 0.2, 0.5]},  # x0 >= x1
        {"track": "visual_asset", "assetId": "not_64_hex"},  # bad assetId
        {"track": "unknown_track", "locator": 1, "bboxNorm": [0.1, 0.1, 0.5, 0.5]},
    ]
    for bad_fig in invalid_figs:
        with pytest.raises(ReadingError):
            apply_overrides_patch(
                store,
                db_path,
                mid,
                "ksd_sanitize_01",
                nodes={"ks_mot_c_unif": {"figureOverride": bad_fig}},
            )
        resp = client.patch(
            f"/api/reading/materials/{mid}/knowledge-sheets/ksd_sanitize_01/overrides",
            json={"nodes": {"ks_mot_c_unif": {"figureOverride": bad_fig}}},
        )
        assert resp.status_code == 422

    # (d2) Undeclared editedSlots keys and extra figureOverride keys stripped cleanly, schema passes
    sanitized_patch = _sanitize_node_patch(
        {
            "editedSlots": {
                "features": ["  关键特征  ", "   "],
                "laws": ["L" * 400] * 10,
                "undeclaredSlotKey": ["must_be_stripped"],
            },
            "figureOverride": {
                "track": "user_manual",
                "locator": 12,
                "bboxNorm": [0.1, 0.2, 0.6, 0.7],
                "caption": "C" * 240,
                "figureLabel": "F" * 50,
                "extraBogusKey": "strip_me",
                "candidateAlternatives": [
                    {"locator": 12, "bboxNorm": [0.1, 0.2, 0.5, 0.5], "caption": "A" * 150, "bogusAlt": 1}
                ],
            },
        }
    )
    assert "undeclaredSlotKey" not in sanitized_patch["editedSlots"]
    assert sanitized_patch["editedSlots"]["features"] == ["关键特征"]
    assert len(sanitized_patch["editedSlots"]["laws"]) == 8
    assert all(len(x) <= 320 for x in sanitized_patch["editedSlots"]["laws"])
    assert "extraBogusKey" not in sanitized_patch["figureOverride"]
    assert len(sanitized_patch["figureOverride"]["caption"]) == 180
    assert len(sanitized_patch["figureOverride"]["figureLabel"]) == 32
    assert "bogusAlt" not in sanitized_patch["figureOverride"]["candidateAlternatives"][0]

    ok_resp = client.patch(
        f"/api/reading/materials/{mid}/knowledge-sheets/ksd_sanitize_01/overrides",
        json={
            "nodes": {
                "ks_mot_c_unif": {
                    "editedSlots": {
                        "features": ["  位移与时间成正比  "],
                        "undeclaredKey": ["drop_me"],
                    },
                    "figureOverride": {
                        "track": "user_manual",
                        "locator": 12,
                        "bboxNorm": [0.12, 0.22, 0.52, 0.62],
                        "caption": "手工框选",
                        "extraKey": "drop_me",
                    },
                }
            }
        },
    )
    assert ok_resp.status_code == 422
    ok_resp = client.patch(
        f"/api/reading/materials/{mid}/knowledge-sheets/ksd_sanitize_01/overrides",
        json={"nodes": {"ks_mot_c_unif": {
            "editedSlots": {"features": ["位移与时间成正比"]},
            "figureOverride": {"track": "user_manual", "locator": 12, "bboxNorm": [0.12, 0.22, 0.52, 0.62]},
        }}},
    )
    assert ok_resp.status_code == 200, ok_resp.text
    ok_body = ok_resp.json()
    node_ov = ok_body["user_overrides"]["nodes"]["ks_mot_c_unif"]
    assert "undeclaredKey" not in node_ov["editedSlots"]
    assert "extraKey" not in node_ov["figureOverride"]
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    errors = list(Draft202012Validator(schema).iter_errors(ok_body["deck"]))
    assert not errors, f"Deck with sanitized overrides failed schema validation: {errors}"
