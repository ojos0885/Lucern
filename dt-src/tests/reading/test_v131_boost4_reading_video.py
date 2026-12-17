"""v1.3.1 Boost #4 backend regression suite:
- PDF /PageLabels manifest persistence & lazy lookup
- Video flashcard zero mm:ss front spoiler + back time capsule (video_clips + capture_and_remediation)
- Bilibili ?p=1/2/3 multi-P series recognition, caching, and invalid input rejection
- High-density segment light hints & zero STT gibberish leak
"""

from __future__ import annotations

import asyncio
import json
import re
from types import SimpleNamespace

import pytest

from deeptutor.notes.doc_store import get_co_writer_storage
from deeptutor.notes.review import due_cards
from deeptutor.reading import ReadingCatalogStore, ReadingStore, UnitReference
from deeptutor.reading import video_series as series
from deeptutor.reading.models import MaterialManifest, ReadingError
from deeptutor.reading.series_models import CourseSnapshot, VideoSeriesResponse
from deeptutor.reading.video_clips import clip_destinations
from deeptutor.services.path_service import PathService

_CLOCK_RE = re.compile(r"\b\d{1,2}:\d{2}(?::\d{2})?\b")


def test_material_manifest_roundtrips_page_labels():
    manifest = MaterialManifest(
        material_id="abcd1234abcd1234",
        filename="strang.pdf",
        unit="page",
        unit_count=4,
        has_raw_view=True,
        render_mode="pdf",
        page_labels=("i", "ii", "1", "2"),
    )
    dumped = manifest.to_dict()
    assert dumped["page_labels"] == ["i", "ii", "1", "2"]
    restored = MaterialManifest.from_dict(dumped)
    assert restored.page_labels == ("i", "ii", "1", "2")

    # Legacy manifest without page_labels defaults cleanly to empty tuple
    legacy = MaterialManifest.from_dict({k: v for k, v in dumped.items() if k != "page_labels"})
    assert legacy.page_labels == ()


def test_video_clip_flashcard_front_has_zero_mmss_spoiler_and_back_has_time_capsule(tmp_path, monkeypatch):
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    PathService.reset_instance()
    try:
        store, catalog = ReadingStore(), ReadingCatalogStore()
        mid = "cafe" * 4
        manifest = store.ingest_units(
            mid,
            filename="lecture.vtt",
            title="特征值分解",
            unit="segment",
            units=["第一段导论", "实对称矩阵必可正交对角化"],
            render_mode="video",
            extractor="youtube-captions",
            unit_refs=[
                UnitReference(locator=1, title="00:05", source_href="#t=5"),
                UnitReference(locator=2, title="02:05", source_href="#t=125"),
            ],
        )
        catalog.register_manifest(manifest)
        group = catalog.create_workspace("Linear Algebra", [mid])

        res = clip_destinations(mid, manifest.revision, 2, 2, group.workspace_id, target="review")
        assert res.review is not None
        cards = due_cards(get_co_writer_storage())
        assert len(cards) == 1
        card = cards[0]
        # Front must have ZERO mm:ss / hh:mm:ss timestamps (no spoiler)
        assert not _CLOCK_RE.search(card["front"]), f"Front leaked timestamp: {card['front']}"
        # Back preserves excerpt and carries mm:ss in time_capsule
        assert card["back"] == "实对称矩阵必可正交对角化"
        assert card["time_capsule"] == "02:05"
        assert card["timestamp_seconds"] == pytest.approx(125.0)
        assert "&at=125&cue=2" in card["source_href"]
    finally:
        PathService.reset_instance()


def test_annotation_to_video_flashcard_uses_ts_section_id_and_zero_front_spoiler(tmp_path, monkeypatch):
    from deeptutor.services.practice.closed_loop_engine import capture_and_remediation as cap

    async def fake_llm(*_args, **_kwargs):
        return None

    monkeypatch.setattr(cap, "_call_llm_json", fake_llm)
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    PathService.reset_instance()

    from deeptutor.services.session.sqlite_store import SQLiteSessionStore

    real_store = SQLiteSessionStore(tmp_path / "chat.sqlite3")

    try:
        result = asyncio.run(
            cap.convert_annotation_to_recall_card(
                real_store,
                quote="特征值满足 det(A - lambda I) = 0，因此特征多项式的根即为特征值",
                material_id="bili_bv1xx411c7md_p2",
                material_title="线性代数 P2",
                locator=12,
                timestamp_seconds=125.0,
                source_kind="video",
                language="zh",
            )
        )
        entry = asyncio.run(
            real_store.find_notebook_entry_by_origin(
                "document_analysis", "bili_bv1xx411c7md_p2", result["question_id"]
            )
        )
        assert entry is not None
        assert entry["section_id"] == "ts:125"
        assert entry["section_title"] == "02:05"
        # Front question has zero mm:ss spoiler
        assert not _CLOCK_RE.search(entry["question"]), f"Front leaked timestamp: {entry['question']}"
        assert not _CLOCK_RE.search(result["question"])
        # Back explanation preserves [02:05]
        assert "02:05" in entry["explanation"]

        # Fallback path when quote itself contains [02:05] or STT gibberish must STILL
        # produce zero mm:ss timestamps on the flashcard front!
        fallback_result = asyncio.run(
            cap.convert_annotation_to_recall_card(
                real_store,
                quote="[02:05] 请不吝点赞 订阅 转发",
                material_id="bili_bv1xx411c7md_p2",
                material_title="线性代数 P2",
                locator=12,
                timestamp_seconds=125.0,
                source_kind="video",
                language="zh",
            )
        )
        assert not _CLOCK_RE.search(fallback_result["question"]), (
            f"Fallback front leaked timestamp: {fallback_result['question']}"
        )
        assert "点赞" not in fallback_result["question"]
    finally:
        PathService.reset_instance()


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("https://www.bilibili.com/video/BV1xx411c7mD/", ("BV1xx411c7mD", 1)),
        ("https://www.bilibili.com/video/BV1xx411c7mD/?p=1", ("BV1xx411c7mD", 1)),
        ("https://www.bilibili.com/video/BV1xx411c7mD?p=2&spm_id_from=333", ("BV1xx411c7mD", 2)),
        ("https://m.bilibili.com/video/BV1xx411c7mD/?p=3", ("BV1xx411c7mD", 3)),
        ("BV1xx411c7mD?p=2", ("BV1xx411c7mD", 2)),
        ("BV1xx411c7mD", ("BV1xx411c7mD", 1)),
    ],
)
def test_bilibili_multi_p_url_recognition(raw, expected):
    assert series.bilibili_video_parts(raw) == expected


@pytest.mark.parametrize(
    "bad",
    [
        "",
        "https://www.bilibili.com/video/BV1xx411c7mD/?p=0",
        "https://www.bilibili.com/video/BV1xx411c7mD/?p=-1",
        "https://www.bilibili.com/video/BV1xx411c7mD/?p=1000",
        "https://www.bilibili.com/video/BV1xx411c7mD/?p=abc",
        "https://user:pass@www.bilibili.com/video/BV1xx411c7mD/?p=2",
        "https://evil.example/video/BV1xx411c7mD/?p=2",
        "https://www.youtube.com/watch?v=JGeTcRfKgBo",
    ],
)
def test_bilibili_multi_p_rejects_invalid_inputs(bad):
    assert series.bilibili_video_parts(bad) is None


def test_bilibili_multi_p_catalog_p1_p2_p3_and_cache(monkeypatch, tmp_path):
    store = ReadingStore(tmp_path)
    bvid = "BV1xx411c7mD"
    fetch_calls: list[str] = []

    def fake_fetch(target_bvid: str) -> CourseSnapshot:
        fetch_calls.append(target_bvid)
        return series._bilibili_snapshot_from_pages(
            target_bvid,
            "线性代数精讲",
            [
                {"page": 1, "part": "向量空间与基底"},
                {"page": 2, "part": "矩阵秩与线性变换"},
                {"page": 3, "part": "特征值与正交对角化"},
            ],
        )

    monkeypatch.setattr(series, "_fetch_bilibili_pages", fake_fetch)

    for part in (1, 2, 3):
        url = f"https://www.bilibili.com/video/{bvid}/?p={part}"
        payload = series.catalog(store, url)
        validated = VideoSeriesResponse.model_validate(payload)
        assert validated.status == "complete"
        assert validated.id == bvid
        assert validated.received == 3
        assert validated.expected == 3
        assert validated.membership_confirmed is True
        assert [item.position for item in validated.items] == [1, 2, 3]
        assert [item.id for item in validated.items] == [
            f"{bvid}?p=1",
            f"{bvid}?p=2",
            f"{bvid}?p=3",
        ]

    # Cache reused across ?p=1 / ?p=2 / ?p=3 without refetching
    assert fetch_calls == [bvid]

    # Out-of-range part reports membership_confirmed=False without crashing
    out_of_range = VideoSeriesResponse.model_validate(
        series.catalog(store, f"https://www.bilibili.com/video/{bvid}/?p=9")
    )
    assert out_of_range.membership_confirmed is False
    assert out_of_range.received == 3


def test_stt_gibberish_zero_leak_and_high_density_segment_hints():
    gibberish_samples = [
        "",
        "   ",
        "请不吝点赞 订阅 转发",
        "Thanks for watching!",
        "Subtitles by Amara.org",
        "啊啊啊啊啊啊啊啊",
        "the the the the the the",
        "乱码测试\ufffd损坏字符",
        "### ??? /// @@@ !!!",
        "谢谢观看 谢谢观看 谢谢观看",
    ]
    for sample in gibberish_samples:
        assert series.is_stt_gibberish(sample) is True, f"Failed to detect gibberish: {sample!r}"
        assert series.sanitize_stt_transcript_text(sample) == ""

    segments = [
        {"locator": 1, "timestamp_seconds": 5, "text": "请不吝点赞 订阅 转发"},
        {"locator": 2, "timestamp_seconds": 20, "text": "啊啊啊啊啊啊啊啊"},
        {
            "locator": 3,
            "timestamp_seconds": 65,
            "text": "定理 2.1：如果矩阵 $A$ 是实对称矩阵，则存在正交矩阵 $Q$ 使得 $Q^T A Q = \\Lambda$。",
        },
        {"locator": 4, "timestamp_seconds": 100, "text": "谢谢观看 谢谢观看 谢谢观看"},
        {
            "locator": 5,
            "timestamp_seconds": 140,
            "text": "注意这个边界条件：当特征值重根时，仍需检验几何重数是否等于代数重数，否则不可对角化。",
        },
    ]
    hints = series.detect_high_density_segments(segments, max_hints=5)
    assert len(hints) == 2
    assert [h["locator"] for h in hints] == [3, 5]
    assert hints[0]["time_label"] == "01:05"
    assert hints[1]["time_label"] == "02:20"
    for hint in hints:
        assert not series.is_stt_gibberish(str(hint["label"]))
        assert "点赞" not in str(hint["label"])
        assert "啊啊" not in str(hint["label"])


def test_bilibili_multi_p_open_video_collection_preserves_distinct_parts(tmp_path):
    from deeptutor.reading.catalog_store import ReadingCatalogStore

    catalog = ReadingCatalogStore(tmp_path / "catalog.sqlite3")
    bvid = "BV1xx411c7mD"
    ep1_id = series.bilibili_episode_id(bvid, 1)
    ep2_id = series.bilibili_episode_id(bvid, 2)
    m1, w1, r1 = catalog.open_video_collection(
        ep1_id,
        "mat_bili_p1",
        "P1 极限定义",
        source_kind="bilibili",
        source_url=series.bilibili_episode_url(bvid, 1),
    )
    m2, w2, r2 = catalog.open_video_collection(
        ep2_id,
        "mat_bili_p2",
        "P2 洛必达法则",
        source_kind="bilibili",
        source_url=series.bilibili_episode_url(bvid, 2),
    )
    assert r1 is False and r2 is False
    assert m1.material_id != m2.material_id
    assert m1.source_kind == "bilibili"
    assert m1.source_url == f"https://www.bilibili.com/video/{bvid}/"
    assert m2.source_url == f"https://www.bilibili.com/video/{bvid}/?p=2"
    # Re-opening P2 resumes cleanly instead of creating a duplicate
    m2_again, w2_again, resumed = catalog.open_video_collection(
        ep2_id,
        "mat_bili_p2_dup",
        "P2 洛必达法则",
        source_kind="bilibili",
        source_url=series.bilibili_episode_url(bvid, 2),
    )
    assert resumed is True
    assert m2_again.material_id == m2.material_id
    assert w2_again.workspace_id == w2.workspace_id


def test_open_video_study_endpoint_handles_bilibili_multi_p_and_resumes_sidecar(tmp_path, monkeypatch):
    from fastapi import BackgroundTasks

    from deeptutor.api.routers import reading as reading_router
    from deeptutor.reading import ReadingCatalogStore, ReadingStore
    from deeptutor.reading.catalog_models import IngestionStatus, SourceKind

    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    PathService.reset_instance()
    try:
        bvid = "BV1xx411c7mD"

        def fake_fetch(target_bvid: str) -> CourseSnapshot:
            return series._bilibili_snapshot_from_pages(
                target_bvid,
                "线性代数精讲",
                [
                    {"page": 1, "part": "向量空间与基底"},
                    {"page": 2, "part": "矩阵秩与线性变换"},
                    {"page": 3, "part": "特征值与正交对角化"},
                ],
            )

        monkeypatch.setattr(series, "_fetch_bilibili_pages", fake_fetch)

        # Pre-seed an existing sidecar P2 record WITHOUT youtube_id to confirm
        # open_video_study resumes it by material_id without PK collision.
        catalog = ReadingCatalogStore()
        store = ReadingStore()
        sidecar_p2_id = f"bili_{bvid.lower()}_p2"
        catalog.upsert_material(
            content_id=sidecar_p2_id,
            material_id=sidecar_p2_id,
            filename=f"{bvid}_p2.url",
            title="矩阵秩与线性变换 (Sidecar)",
            source_kind=SourceKind.BILIBILI,
            source_url=f"https://www.bilibili.com/video/{bvid}/?p=2",
            render_mode="video",
            status=IngestionStatus.READY,
        )
        store.ingest_units(
            sidecar_p2_id,
            filename=f"{bvid}_p2.url",
            title="矩阵秩与线性变换 (Sidecar)",
            unit="segment",
            units=["侧栏已采集的 P2 字幕"],
            render_mode="video",
            extractor="bilibili-sidecar",
            source_type="url",
            source_url=f"https://www.bilibili.com/video/{bvid}/?p=2",
        )

        # Opening P1, P2, P3 through the actual open_video_study endpoint must
        # succeed without triggering normalize_url/process_url RETIRED_VIDEO_MESSAGE.
        bg1 = BackgroundTasks()
        res1 = asyncio.run(
            reading_router.open_video_study(
                reading_router.VideoStudyRequest(
                    url=f"https://www.bilibili.com/video/{bvid}/?p=1",
                    title="向量空间与基底",
                ),
                bg1,
            )
        )
        assert res1["material_id"] == f"bili_{bvid.lower()}_p1"
        assert bg1.tasks == []

        bg2 = BackgroundTasks()
        res2 = asyncio.run(
            reading_router.open_video_study(
                reading_router.VideoStudyRequest(
                    url=f"https://www.bilibili.com/video/{bvid}/?p=2",
                    title="矩阵秩与线性变换",
                ),
                bg2,
            )
        )
        assert res2["material_id"] == sidecar_p2_id
        assert bg2.tasks == []

        bg3 = BackgroundTasks()
        res3 = asyncio.run(
            reading_router.open_video_study(
                reading_router.VideoStudyRequest(
                    url=f"https://www.bilibili.com/video/{bvid}/?p=3",
                    title="特征值与正交对角化",
                ),
                bg3,
            )
        )
        assert res3["material_id"] == f"bili_{bvid.lower()}_p3"
        assert bg3.tasks == []
        assert len({res1["material_id"], res2["material_id"], res3["material_id"]}) == 3

        # Newly created P1 & P3 manifests are readable via get_material immediately
        detail1 = asyncio.run(reading_router.get_material(res1["material_id"]))
        assert detail1.render_mode == "video"
        assert detail1.extractor == "bilibili-no-subtitles"

        # Existing sidecar P2 transcript was preserved untouched
        assert store.unit_text(sidecar_p2_id, 1) == "侧栏已采集的 P2 字幕"

        # video_series endpoint returns all 3 episodes for the opened Bilibili material
        ep_catalog = asyncio.run(reading_router.video_series(res3["material_id"]))
        validated = VideoSeriesResponse.model_validate(ep_catalog)
        assert validated.status == "complete"
        assert validated.membership_confirmed is True
        assert [item.position for item in validated.items] == [1, 2, 3]
    finally:
        PathService.reset_instance()

