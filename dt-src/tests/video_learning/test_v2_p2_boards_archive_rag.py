"""Regression tests for ADR-VID-200 V2-P2:
0-Token auto-board dual-res capture & PiP skin-guard, disk_gc LRU protecting pinned/archived
frames, idempotent lecture guide archival, card_inbox LaTeX truncation guard, dual-key
image occlusion compatibility, 3-signal chaptering + deterministic Mermaid DAG, and
4-layer ACL-scoped cross-material RAG."""

from __future__ import annotations

import base64
import io
import json
from pathlib import Path
import time

import numpy as np
from PIL import Image
import pytest

from deeptutor.reading.catalog_store import ReadingCatalogStore
from deeptutor.reading.concept_map import _extract_entry_locator
from deeptutor.reading.fts_index import ReadingFtsIndex
from deeptutor.reading.store import ReadingStore
from deeptutor.reading.video_keyframes import (
    classify_board_candidate,
    ingest_auto_board_frame,
    patch_video_keyframe,
)
from deeptutor.runtime.disk_gc import gc_video_keyframes_cache
from deeptutor.services.practice.card_inbox import _condense_atomic_answer
from deeptutor.video_learning.sidecar_rag import assemble_sidecar_rag_context
from deeptutor.video_learning.workbench.digest_engine import (
    build_lecture_digest_v2,
    compile_deterministic_mermaid_dag,
)
from deeptutor.video_learning.workbench.library_archive import (
    archive_lecture_guide_idempotent,
)


def _encode_rgb_jpeg_b64(arr: np.ndarray) -> str:
    buf = io.BytesIO()
    Image.fromarray(arr.astype(np.uint8), mode="RGB").save(buf, format="JPEG", quality=90)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def _make_slide_rgb(seed: int = 0, *, pip_skin: bool = False) -> np.ndarray:
    arr = np.full((360, 640, 3), 242, dtype=np.uint8)
    # Crisp dark formula/text rows across slide
    for row in range(30, 320, 18):
        col_end = 560 if (row + seed * 7) % 36 != 0 else 420
        arr[row : row + 4, 40:col_end] = (20, 28, 45)
        for col in range(50, col_end, 16):
            arr[row - 2 : row + 6, col : col + 3] = (30, 30, 60)
    if seed % 2 == 1:
        # Distinctive vertical graph box on right
        arr[60:260, 360:580] = (24, 40, 90)
        arr[80:240, 380:560] = (240, 244, 250)
    if pip_skin:
        # Simulate lecturer PiP box with warm skin tones covering ~32% area while keeping slide text edges
        arr[180:360, 0:260] = (210, 155, 125)
    return arr


def _make_talking_head_rgb() -> np.ndarray:
    # Smooth gradient skin-colored frame with very low edge density
    arr = np.zeros((360, 640, 3), dtype=np.uint8)
    arr[:, :] = (208, 152, 122)
    # Mild smooth vignette (still sharp enough to test skin+edge dual guard if subtle border)
    arr[0:10, :] = (160, 115, 95)
    arr[350:360, :] = (160, 115, 95)
    return arr


def test_classify_board_candidate_preserves_pip_slide_and_deduplicates_revisits(tmp_path: Path) -> None:
    blank = np.full((360, 640, 3), 200, dtype=np.uint8)
    assert classify_board_candidate(blank)["reason"] == "blank_frame"

    pip_slide = _make_slide_rgb(0, pip_skin=True)
    pip_res = classify_board_candidate(pip_slide)
    assert pip_res["accepted"] is True, f"PiP slide should survive dual-AND guard: {pip_res}"

    # Verify talking-head without text edges is rejected (blur or talking_head)
    head = _make_talking_head_rgb()
    head_res = classify_board_candidate(head, min_sharpness=0.1)
    assert head_res["accepted"] is False
    assert head_res["reason"] in {"talking_head", "blank_frame", "blurry_frame"}

    # Dual-res auto-capture + revisit merging + patch pin/delete
    store = ReadingStore(tmp_path / "reading")
    store.ingest_units(
        "bili_bv1test12345_p1",
        filename="bili_bv1test12345_p1.url",
        units=["[00:10] 拉格朗日中值定理"],
        unit="segment",
        title="高数 P1",
        extractor="bilibili-sidecar",
        render_mode="video",
        source_type="bilibili",
        source_url="https://www.bilibili.com/video/BV1test12345/",
    )
    slide_a_b64 = _encode_rgb_jpeg_b64(_make_slide_rgb(0))
    first = ingest_auto_board_frame(
        store, "bili_bv1test12345_p1", seconds=12.0, base64_data=slide_a_b64
    )
    assert first["accepted"] is True
    kf = first["keyframe"]
    assert kf["image_url"].endswith("_t.jpg")
    assert kf["full_image_url"].endswith("_f.jpg")

    # Revisit of identical slide merges timestamp rather than creating a duplicate item
    revisit = ingest_auto_board_frame(
        store, "bili_bv1test12345_p1", seconds=95.0, base64_data=slide_a_b64
    )
    assert revisit["accepted"] is False
    assert revisit["reason"] == "revisited_duplicate"
    assert revisit["duplicate_of_id"] == kf["id"]

    # Pin via patch_video_keyframe
    patched = patch_video_keyframe(store, "bili_bv1test12345_p1", kf["id"], pinned=True, ocr_text="$f'(c)=\\frac{f(b)-f(a)}{b-a}$")
    assert patched["items"][0]["pinned"] is True
    assert 95.0 in patched["items"][0]["revisited_timestamps"]
    assert "$f'(c)" in patched["items"][0]["ocr_text"]


def test_disk_gc_video_keyframes_protects_pinned_and_archived_frames(tmp_path: Path) -> None:
    data_root = tmp_path / "data"
    kf_dir = data_root / "user" / "workspace" / "reading" / "lec_demo" / "keyframes"
    kf_dir.mkdir(parents=True, exist_ok=True)

    now = time.time()
    old_ts = now - 100 * 24 * 3600  # 100 days old (> 90d TTL)
    for name in ("kf_a_pinned_t.jpg", "kf_a_pinned_f.jpg", "kf_a_old_t.jpg", "kf_a_old_f.jpg"):
        (kf_dir / name).write_bytes(b"x" * 2048)

    (kf_dir / "keyframes.json").write_text(
        json.dumps(
            {
                "material_id": "lec_demo",
                "source_mode": "auto_board",
                "updated_at": now,
                "items": [
                    {
                        "id": "auto-pinned",
                        "timestamp": 10.0,
                        "kind": "auto_board",
                        "filename": "kf_a_pinned_t.jpg",
                        "full_filename": "kf_a_pinned_f.jpg",
                        "pinned": True,
                        "created_at": old_ts,
                    },
                    {
                        "id": "auto-old",
                        "timestamp": 40.0,
                        "kind": "auto_board",
                        "filename": "kf_a_old_t.jpg",
                        "full_filename": "kf_a_old_f.jpg",
                        "pinned": False,
                        "archived": False,
                        "card_linked": False,
                        "created_at": old_ts,
                    },
                ],
            }
        ),
        encoding="utf-8",
    )

    stats = gc_video_keyframes_cache(data_root, now=now)
    assert stats["evicted_ttl"] == 1
    assert (kf_dir / "kf_a_pinned_f.jpg").is_file()
    assert not (kf_dir / "kf_a_old_f.jpg").exists()


def test_idempotent_library_archive_avoids_duplicates_and_bundles_relative_assets(tmp_path: Path) -> None:
    store = ReadingStore(tmp_path / "reading")
    catalog = ReadingCatalogStore(tmp_path / "reading")
    store.ingest_units(
        "bili_bv1arch12345_p1",
        filename="bili_bv1arch12345_p1.url",
        units=["[00:10] 特征值定义"],
        unit="segment",
        title="线代 P1",
        extractor="bilibili-sidecar",
        render_mode="video",
        source_type="bilibili",
        source_url="https://www.bilibili.com/video/BV1arch12345/",
    )
    ingest_auto_board_frame(
        store,
        "bili_bv1arch12345_p1",
        seconds=15.0,
        base64_data=_encode_rgb_jpeg_b64(_make_slide_rgb(1)),
    )

    first = archive_lecture_guide_idempotent(
        title="线性代数：特征值",
        source_url="https://www.bilibili.com/video/BV1arch12345/?spm_id_from=333.999",
        provider="bilibili",
        source_material_id="bili_bv1arch12345_p1",
        segments=[{"start": 10, "end": 20, "text": "特征值满足 Av = λv"}],
        reading_store=store,
        catalog=catalog,
        language="zh",
    )
    second = archive_lecture_guide_idempotent(
        title="线性代数：特征值",
        source_url="https://www.bilibili.com/video/BV1arch12345/?vd_source=abc123",
        provider="bilibili",
        source_material_id="bili_bv1arch12345_p1",
        segments=[{"start": 10, "end": 20, "text": "特征值满足 Av = λv"}],
        reading_store=store,
        catalog=catalog,
        workspace_id=first["workspace_id"],
        language="zh",
    )

    assert first["material_id"] == second["material_id"]
    assert len(first["material_id"]) == 16
    assert first["asset_count"] >= 1
    assert (store._dir(first["material_id"]) / "assets" / "board_01.jpg").is_file()


def test_card_inbox_latex_truncation_guard_and_dual_key_occlusion() -> None:
    formula = "拉格朗日中值定理断言存在一点使切线平行于割线，公式写成 $\\frac{f(b)-f(a)}{b-a} = f'(\\xi), \\xi \\in (a,b)$，其中函数在闭区间连续且在开区间可导，该结论广泛应用于单调性与不等式证明。"
    condensed = _condense_atomic_answer(formula)
    # Count unescaped single $ delimiters — must be even (never sliced mid-formula!)
    assert condensed.count("$") % 2 == 0

    loc_new = _extract_entry_locator(
        None, options_json=json.dumps({"__lucern_image_occlusion__": {"locator": 17}})
    )
    loc_old = _extract_entry_locator(
        None, options_json=json.dumps({"__tarn_image_occlusion__": {"locator": 23}})
    )
    assert loc_new == 17
    assert loc_old == 23


@pytest.mark.asyncio
async def test_digest_v2_three_signal_and_deterministic_mermaid_dag() -> None:
    segs = [
        {"start": 0, "end": 12, "text": "今天我们先介绍向量空间的基本公理"},
        {"start": 14, "end": 30, "text": "线性无关的定义是零组合仅有零解"},
        {"start": 80, "end": 95, "text": "接下来我们证明基与维数的唯一性定理"},
        {"start": 150, "end": 170, "text": "例题：求矩阵的秩与零空间维数"},
    ]
    digest = await build_lecture_digest_v2(
        title="线性代数精讲",
        provider="bilibili",
        segments=segs,
        board_timestamps=[75.0, 145.0],
        enhance_with_llm=False,
        language="zh",
    )
    assert digest["generation_mode"] == "deterministic_fallback"
    assert len(digest["chapters"]) >= 2
    assert digest["concept_map"]["mermaid"].startswith("flowchart LR")

    # Cycle rejection & timestamp clamping in deterministic DAG compiler
    dag = compile_deterministic_mermaid_dag(
        "Test DAG",
        [
            {"id": "a-1", "label": "Node A", "timestamp_seconds": 99999},
            {"id": "b 2", "label": "Node B", "timestamp_seconds": 20},
        ],
        [
            {"source": "a-1", "target": "b 2", "relation": "derives"},
            {"source": "b 2", "target": "a-1", "relation": "requires"},  # cycle -> dropped!
        ],
        max_timestamp_seconds=300,
    )
    assert len(dag["edges"]) == 1
    assert dag["nodes"][0]["timestamp_seconds"] == 300


@pytest.mark.asyncio
async def test_sidecar_four_layer_rag_enforces_acl_isolation(tmp_path: Path) -> None:
    store = ReadingStore(tmp_path / "reading")
    catalog = ReadingCatalogStore(tmp_path / "reading")

    m_allowed = store.ingest_units(
        "1111222233334444",
        filename="calc_textbook.md",
        units=["拉格朗日中值定理：若函数在 [a,b] 连续并在 (a,b) 可导，则存在 ξ 满足 f'(ξ)=(f(b)-f(a))/(b-a)。"],
        title="高等数学教材",
    )
    m_forbidden = store.ingest_units(
        "9999888877776666",
        filename="secret_exam.md",
        units=["拉格朗日中值定理绝密内部押题 SECRET_LEAK_TOKEN_999"],
        title="未授权机密资料",
    )
    catalog.register_manifest(m_allowed)
    catalog.register_manifest(m_forbidden)
    ws = catalog.create_workspace("高数空间", [m_allowed.material_id, m_forbidden.material_id])

    from deeptutor.services.rag.doc_fts import FTS_DB_FILENAME

    fts = ReadingFtsIndex(store.root / FTS_DB_FILENAME)
    fts.sync_from_reading_store(store)

    res = await assemble_sidecar_rag_context(
        question="拉格朗日中值定理的条件是什么？",
        timestamp_seconds=120,
        recent_subtitles="[02:00] 老师讲拉格朗日中值定理",
        workspace_id=ws.workspace_id,
        material_id="bili_demo_p1",
        rag_mode="workspace",
        include_cognition=False,
        reading_store=store,
        catalog=catalog,
        acl_allowed_ids={m_allowed.material_id},
    )
    assert "SECRET_LEAK_TOKEN_999" not in res["context_block"]
    assert any(c["material_id"] == m_allowed.material_id for c in res["citations"])
    assert all(c["material_id"] != m_forbidden.material_id for c in res["citations"])
