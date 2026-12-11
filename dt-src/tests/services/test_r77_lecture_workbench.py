"""Tests for R77 Phase 4 — BibiGPT-Class Multi-Platform Lecture Workbench."""

from __future__ import annotations

import base64
from pathlib import Path
import sqlite3
from unittest.mock import AsyncMock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from deeptutor.reading import ReadingCatalogStore, ReadingStore
from deeptutor.services.voice.base import TranscriptCue
from deeptutor.video_learning.lecture_workbench import (
    build_lecture_concept_map,
    build_lecture_digest,
    capture_blackboard_to_card,
    chunk_transcript_chapters,
    format_clock,
    generate_lecture_fsrs_cards,
    parse_subtitle_text,
    save_lecture_transcript_to_reading,
    transcribe_lecture_audio_chunk,
)


def test_parse_subtitle_formats_srt_vtt_lines_json_and_plain() -> None:
    srt = """1
00:00:05,200 --> 00:00:09,500
<b>拉格朗日中值定理</b>要求函数在闭区间连续

2
00:00:10,000 --> 00:00:15,000
在开区间可导，则存在至少一点 c 满足 f'(c) = (f(b)-f(a))/(b-a)
"""
    srt_segs = parse_subtitle_text(srt)
    assert len(srt_segs) == 2
    assert srt_segs[0]["start"] == 5
    assert srt_segs[0]["clock"] == "00:05"
    assert "<b>" not in srt_segs[0]["text"]
    assert "拉格朗日中值定理" in srt_segs[0]["text"]

    vtt = """WEBVTT

00:01:02.100 --> 00:01:08.500
Bayes rule updates prior belief with likelihood
"""
    vtt_segs = parse_subtitle_text(vtt)
    assert len(vtt_segs) == 1
    assert vtt_segs[0]["start"] == 62
    assert vtt_segs[0]["clock"] == "01:02"

    lines = "[02:15] 特征值分解 A = Q Lambda Q^-1\n[05:40] 奇异值分解 SVD 适用于任意矩阵"
    line_segs = parse_subtitle_text(lines)
    assert [s["start"] for s in line_segs] == [135, 340]

    js = '[{"start": 12, "end": 18, "text": "Gradient descent minimizes loss"}]'
    json_segs = parse_subtitle_text(js)
    assert len(json_segs) == 1
    assert json_segs[0]["start"] == 12

    plain = "First paragraph about entropy.\nSecond paragraph about cross-entropy."
    plain_segs = parse_subtitle_text(plain)
    assert len(plain_segs) == 2
    assert plain_segs[1]["start"] == 20
    assert format_clock(3665) == "1:01:05"


def test_chunk_chapters_and_build_concept_map() -> None:
    segments = [
        {"start": 0, "end": 15, "text": "今天学习矩阵的特征值与特征向量核心定义 Ax = lambda x"},
        {"start": 40, "end": 75, "text": "计算特征多项式 det(A - lambda I) = 0 求解特征值"},
        {"start": 210, "end": 250, "text": "接下来推导实对称矩阵的正交对角化定理"},
        {"start": 260, "end": 300, "text": "不同特征值对应的特征向量必然正交"},
    ]
    chapters = chunk_transcript_chapters(segments, window_seconds=180, language="zh")
    assert len(chapters) == 2
    assert chapters[0]["clock"] == "00:00"
    assert chapters[1]["start_seconds"] == 210
    assert chapters[1]["clock"] == "03:30"

    cmap = build_lecture_concept_map(
        "线性代数：特征值与对角化",
        chapters,
        blackboard_notes=[{"timestamp_seconds": 225, "ocr_text": "$A = Q\\Lambda Q^T$"}],
        language="zh",
    )
    assert cmap["mermaid"].startswith("flowchart LR")
    assert any(n["kind"] == "root" for n in cmap["nodes"])
    assert any(n["kind"] == "chapter" for n in cmap["nodes"])
    assert any(n["kind"] == "blackboard" and n["timestamp_seconds"] == 225 for n in cmap["nodes"])


@pytest.mark.asyncio
async def test_build_lecture_digest_deterministic_fallback() -> None:
    raw = "[00:10] 定义样本方差 s^2 除以 n-1\n[03:30] 例题：贝叶斯公式后验概率计算"
    digest = await build_lecture_digest(
        title="概率论强化班 第3讲",
        provider="mooc",
        raw_transcript=raw,
        language="zh",
        enhance_with_llm=False,
    )
    assert digest["provider"] == "mooc"
    assert digest["segment_count"] == 2
    assert len(digest["chapters"]) >= 2
    assert digest["llm_enhanced"] is False
    assert "flowchart LR" in digest["concept_map"]["mermaid"]


@pytest.mark.asyncio
async def test_transcribe_audio_chunk_configured_and_graceful_fallback() -> None:
    sample_b64 = base64.b64encode(b"OggS" + b"\x00" * 200).decode("ascii")

    # 1. Configured STT succeeds and offsets timestamps by start_seconds
    fake_cues = [TranscriptCue(start_seconds=1.2, end_seconds=4.8, text="高斯消元法求解线性方程组")]
    with patch("deeptutor.services.voice.transcribe_audio_cues", new=AsyncMock(return_value=fake_cues)):
        res = await transcribe_lecture_audio_chunk(
            f"data:audio/webm;base64,{sample_b64}",
            mime_type="audio/webm;codecs=opus",
            start_seconds=120,
            language="zh",
        )
    assert res["ok"] is True
    assert res["engine"] == "configured_stt"
    assert res["segments"][0]["start"] == 121
    assert res["segments"][0]["clock"] == "02:01"

    # 2. Unconfigured STT + no faster_whisper -> graceful structured message (no exception)
    with (
        patch("deeptutor.services.voice.transcribe_audio_cues", new=AsyncMock(side_effect=RuntimeError("no stt"))),
        patch("importlib.util.find_spec", return_value=None),
    ):
        fallback = await transcribe_lecture_audio_chunk(
            sample_b64,
            start_seconds=30,
            language="zh",
        )
    assert fallback["ok"] is False
    assert fallback["engine"] == "unconfigured"
    assert "STT" in fallback["message"] or "语音转写" in fallback["message"]


@pytest.mark.asyncio
async def test_generate_lecture_fsrs_cards_idempotent(tmp_path: Path) -> None:
    db_path = tmp_path / "study.sqlite3"
    raw = "[00:15] 傅里叶变换将时域信号映射到频域\n[04:10] 卷积定理：时域卷积对应频域相乘"

    from deeptutor.services.practice.closed_loop_engine import batch_decide_staged_cards
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore

    store = SQLiteSessionStore(db_path)
    args = dict(title="信号与系统", raw_transcript=raw, provider="mooc", material_id="lecture1")
    unavailable = await generate_lecture_fsrs_cards(db_path, **args, use_llm=False)
    assert unavailable["staged_count"] == unavailable["created_count"] == 0
    completion = AsyncMock(
        return_value='[{"question":"傅里叶变换的输入域和输出域分别是什么？","correct_answer":"时域和频域","timestamp_seconds":15}]'
    )
    with patch("deeptutor.services.llm.complete", completion):
        first = await generate_lecture_fsrs_cards(db_path, **args)
        second = await generate_lecture_fsrs_cards(db_path, **args)
    assert first["created_count"] == 0 and first["staged_count"] == 1
    assert first["cards"] == second["cards"] and first["practice_href"] == "/learning/practice"
    with sqlite3.connect(db_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM notebook_entries").fetchone()[0] == 0
    decision = await batch_decide_staged_cards(store, [first["cards"][0]["draft_id"]], "accept")
    assert decision["count"] == 1
    with sqlite3.connect(db_path) as conn:
        assert conn.execute("SELECT is_correct, result FROM notebook_entries").fetchall() == [
            (None, "ungraded")
        ]
        assert conn.execute("SELECT is_mistake FROM practice_review_state").fetchall() == [(0,)]


@pytest.mark.asyncio
async def test_capture_blackboard_to_card_ocr_and_fallback(tmp_path: Path) -> None:
    db_path = tmp_path / "bb.sqlite3"
    fake_img = base64.b64encode(b"\xff\xd8\xff\xe0" + b"\x00" * 64).decode("ascii")

    # 1. Vision bridge returns extracted LaTeX + merges 30s spoken context -> saved to FSRS
    with patch(
        "deeptutor.services.llm.vision_bridge.transcribe_image_with_vision_bridge",
        new=AsyncMock(return_value={"ok": True, "text": "$\\nabla \\cdot E = \\frac{\\rho}{\\varepsilon_0}$ 高斯定律微分形式"}),
    ):
        res = await capture_blackboard_to_card(
            db_path,
            title="大学物理：电磁学",
            source_url="https://pan.baidu.com/s/demo123",
            provider="baidu_pan",
            timestamp_seconds=485,
            image_base64=fake_img,
            context_transcript="这里散度刻画的是电场的源头，也就是电荷密度。",
            save_to_fsrs=True,
            language="zh",
        )
    assert res["ok"] is True
    assert res["saved"] is True
    assert res["staged"] is True
    assert res["draft_id"]
    assert res["vision_used"] is True
    assert res["clock"] == "08:05"
    assert "高斯定律" in res["extracted_ocr"]
    assert "电荷密度" in res["card"]["correct_answer"]

    with sqlite3.connect(db_path) as conn:
        count = conn.execute(
            "SELECT COUNT(*) FROM practice_staged_cards WHERE draft_id = ? AND source_kind = 'video'",
            (res["draft_id"],),
        ).fetchone()[0]
    assert count == 1

    # 2. Unconfigured VLM + empty context -> clean vision_required=True without error
    with (
        patch(
            "deeptutor.services.llm.vision_bridge.transcribe_image_with_vision_bridge",
            new=AsyncMock(return_value={"ok": False, "text": ""}),
        ),
        patch("deeptutor.services.llm.vision_bridge.primary_llm_supports_vision", return_value=False),
    ):
        miss = await capture_blackboard_to_card(
            db_path,
            title="大学物理",
            provider="quark_pan",
            timestamp_seconds=60,
            image_base64=fake_img,
            context_transcript="字幕可以单独作为笔记保存。",
            save_to_fsrs=True,
            language="zh",
        )
    assert miss["ok"] is False
    assert miss["vision_required"] is True
    assert miss["saved"] is False


def test_save_lecture_transcript_to_reading_library(tmp_path: Path) -> None:
    reading_root = tmp_path / "reading"
    store = ReadingStore(reading_root)
    catalog = ReadingCatalogStore(reading_root)

    res = save_lecture_transcript_to_reading(
        title="数据结构：红黑树旋转精讲",
        source_url="https://www.xuetangx.com/learn/THU-DSA",
        provider="xuetangx",
        raw_transcript="[00:20] 红黑树五条性质保证最长路径不超过最短路径两倍\n[03:45] 插入修复分叔叔红与叔叔黑两种情况",
        blackboard_notes=[{"timestamp_seconds": 225, "ocr_text": "左旋 + 变色恢复黑高平衡"}],
        reading_store=store,
        catalog=catalog,
        language="zh",
    )
    assert res["ok"] is True
    assert res["material_id"]
    assert res["workspace_id"]
    assert res["segment_count"] == 2
    assert catalog.get_material(res["material_id"]) is not None
    assert catalog.get_workspace(res["workspace_id"]) is not None
    manifest = store.manifest(res["material_id"])
    full_text = "\n".join(store.unit_text(res["material_id"], u) for u in range(1, manifest.unit_count + 1))
    assert "红黑树" in full_text
    assert "flowchart LR" in full_text


def test_browser_sidecar_open_supports_domestic_lecture_platforms(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from deeptutor.api.routers import reading as reading_router
    from deeptutor.reading.ingestion import ReadingIngestionService

    reading_root = tmp_path / "reading"
    store = ReadingStore(reading_root)
    catalog = ReadingCatalogStore(reading_root)
    ingestion = ReadingIngestionService(reading_store=store, catalog=catalog)

    monkeypatch.setattr(reading_router, "_ingestion", lambda: ingestion)
    monkeypatch.setattr(reading_router, "assert_learning_material", lambda *args, **kwargs: None)

    app = FastAPI()
    app.include_router(reading_router.router, prefix="/api/reading")
    client = TestClient(app)

    for provider, url in (
        ("mooc", "https://www.icourse163.org/learn/PKU-1002536002"),
        ("baidu_pan", "https://pan.baidu.com/disk/main#/index?category=video"),
        ("quark_pan", "https://pan.quark.cn/list#/list/all"),
        ("xuetangx", "https://www.xuetangx.com/learn/thu08091000384"),
        ("chaoxing", "https://mooc1.chaoxing.com/mycourse/studentstudy?chapterId=123"),
    ):
        resp = client.post(
            "/api/reading/browser-sidecar/open",
            json={"url": url, "title": f"{provider} 课程测试", "provider": provider, "episode": 1},
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["provider"] == provider
        assert data["workspace_id"].startswith(f"rw_lec_{provider}_")
        # Ensure catalog_store can hydrate the created material cleanly (SourceKind.VIDEO)
        mat = catalog.get_material(data["material_id"])
        assert mat is not None
        assert mat.source_kind.value == "video"


def test_lecture_sidecar_state_sqlite_persistence_roundtrip(tmp_path: Path) -> None:
    from deeptutor.video_learning.lecture_workbench import (
        load_lecture_sidecar_state,
        save_lecture_sidecar_state,
    )

    db_path = tmp_path / "sidecar_state.sqlite3"
    missing = load_lecture_sidecar_state(db_path, workspace_id="rw_lec_mooc_1", material_id="lec_1")
    assert missing["found"] is False
    assert missing["notes"] == []

    saved = save_lecture_sidecar_state(
        db_path,
        workspace_id="rw_lec_mooc_1",
        material_id="lec_1",
        state={
            "notes": [{"id": "n1", "seconds": 95, "text": "特征向量线性无关"}],
            "subtitles": [{"id": "s1", "seconds": 90, "text": "不同特征值对应的特征向量线性无关"}],
            "messages": [{"id": "m1", "role": "user", "content": "请解释证明步骤"}],
            "digest": {"title": "线代", "chapters": [{"index": 1, "clock": "01:30"}]},
            "raw_transcript": "[01:30] 特征值",
        },
    )
    assert saved["ok"] is True
    assert saved["note_count"] == 1

    loaded = load_lecture_sidecar_state(db_path, workspace_id="rw_lec_mooc_1", material_id="lec_1")
    assert loaded["found"] is True
    assert loaded["notes"][0]["text"] == "特征向量线性无关"
    assert loaded["subtitles"][0]["seconds"] == 90
    assert loaded["digest"]["title"] == "线代"
    assert loaded["raw_transcript"] == "[01:30] 特征值"


def test_v2_p0_bilibili_multi_p_no_sql_crash_and_canonical_url_and_keyframes_preserved(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """V2-P0 regressions: T-01 (Bilibili P2+ tab_order SQL), T-02 (keyframes preserved + manifest.json),
    T-03 (canonicalize_lecture_url strips volatile sign/timestamp), T-06 (SSO/Bilibili redaction)."""
    from deeptutor.api.routers import reading as reading_router
    from deeptutor.logging.redaction import redact_text
    from deeptutor.reading.ingestion import ReadingIngestionService
    from deeptutor.video_learning.canonical_url import (
        canonicalize_lecture_url,
        list_lecture_checkpoints,
        upsert_lecture_checkpoint,
    )

    reading_root = tmp_path / "reading"
    store = ReadingStore(reading_root)
    catalog = ReadingCatalogStore(reading_root)
    ingestion = ReadingIngestionService(reading_store=store, catalog=catalog)

    monkeypatch.setattr(reading_router, "_ingestion", lambda: ingestion)
    monkeypatch.setattr(reading_router, "assert_learning_material", lambda *args, **kwargs: None)

    app = FastAPI()
    app.include_router(reading_router.router, prefix="/api/reading")
    client = TestClient(app)

    # T-01: Opening P1, P2, and P3 in the same Bilibili workspace must NEVER raise OperationalError(position)
    for ep in (1, 2, 3):
        resp = client.post(
            "/api/reading/browser-sidecar/open",
            json={
                "url": f"https://www.bilibili.com/video/BV12U4y1V7xH/?p={ep}",
                "title": f"高等数学 P{ep}",
                "provider": "bilibili",
                "bvid": "BV12U4y1V7xH",
                "episode": ep,
            },
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["episode"] == ep
        assert store.has_manifest(data["material_id"])

    # T-02: Re-ingesting units preserves keyframes/ and media/
    mat_id = "bili_bv12u4y1v7xh_p1"
    kf_dir = store._dir(mat_id) / "keyframes"
    kf_dir.mkdir(parents=True, exist_ok=True)
    (kf_dir / "kf_001.jpg").write_bytes(b"\xff\xd8\xff\xe0fake-board")
    store.ingest_units(
        mat_id,
        filename="bili.url",
        units=["Updated transcript segment 1"],
        unit="segment",
        render_mode="video",
        extractor="bilibili-sidecar",
        source_type="bilibili",
        source_url="https://www.bilibili.com/video/BV12U4y1V7xH/",
        carry_source=True,
    )
    assert (store._dir(mat_id) / "keyframes" / "kf_001.jpg").read_bytes() == b"\xff\xd8\xff\xe0fake-board"

    # T-03: Volatile sign/token/timestamp params produce the exact same workspace & material_id
    u1 = "https://www.icourse163.org/learn/BIT-268001?tid=1450316449&sign=AAA&timestamp=1700001&token=sec1"
    u2 = "https://www.icourse163.org/learn/BIT-268001?tid=1450316449&sign=BBB&timestamp=1799999&token=sec2"
    assert canonicalize_lecture_url("mooc", u1) == canonicalize_lecture_url("mooc", u2)
    r1 = client.post("/api/reading/browser-sidecar/open", json={"url": u1, "provider": "mooc", "episode": 1}).json()
    r2 = client.post("/api/reading/browser-sidecar/open", json={"url": u2, "provider": "mooc", "episode": 1}).json()
    assert r1["workspace_id"] == r2["workspace_id"]
    assert r1["material_id"] == r2["material_id"]

    # T-09: Newly added providers (coursera, yuketang, trusted) succeed without 422
    for prov, url in (
        ("coursera", "https://www.coursera.org/learn/ml/lecture/1?token=hide"),
        ("yuketang", "https://www.yuketang.cn/v2/web/studentCards/99?ticket=t1"),
        ("trusted", "https://lectures.tsinghua.edu.cn/course/1?st=cas123"),
    ):
        resp = client.post("/api/reading/browser-sidecar/open", json={"url": url, "provider": prov, "episode": 1})
        assert resp.status_code == 200, resp.text
        assert resp.json()["provider"] == prov

    # T-06: SSO / netdisk / Bilibili query secrets are redacted
    redacted = redact_text(
        "GET https://cas.edu.cn/login?ticket=ST-9999&SESSDATA=bili_cookie&bduss=pan_secret&sign=xyz&id_token=tok123"
    )
    for leaked in ("ST-9999", "bili_cookie", "pan_secret", "xyz", "tok123"):
        assert leaked not in redacted

    # C5: Checkpoints ring keeps at most 6 recent sessions
    ckpt_db = tmp_path / "checkpoints.sqlite3"
    for i in range(8):
        upsert_lecture_checkpoint(
            ckpt_db,
            canonical_url=f"https://www.bilibili.com/video/BV12U4y1V7xH/?p={i + 1}",
            title=f"Lecture {i + 1}",
            provider="bilibili",
            episode=i + 1,
            current_seconds=30.0 * i,
        )
    rows = list_lecture_checkpoints(ckpt_db, limit=10)
    assert len(rows) == 6
    assert rows[0]["episode"] == 8

    # Deleting a single checkpoint removes only that tab cleanly
    from deeptutor.video_learning.canonical_url import delete_lecture_checkpoint

    target_tab_id = rows[0]["tab_id"]
    assert delete_lecture_checkpoint(ckpt_db, target_tab_id) is True
    assert delete_lecture_checkpoint(ckpt_db, target_tab_id) is False
    remaining = list_lecture_checkpoints(ckpt_db, limit=10)
    assert len(remaining) == 5
    assert all(r["tab_id"] != target_tab_id for r in remaining)
