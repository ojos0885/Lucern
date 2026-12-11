"""Regression tests for TARN Round 73 Phase 1 (P1-1 -> P1-4)."""

from __future__ import annotations

import asyncio
import hashlib
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from deeptutor.reading import media_assets
from deeptutor.services.browser_connection import resolve_browser_connection
from deeptutor.services.learning.proposal_store import (
    LearningProposalStore,
    ProposalNotFoundError,
)
from deeptutor.services.practice.closed_loop_engine import (
    bootstrap_course_closed_loop,
    build_learner_blindspot_radar,
)
from deeptutor.services.practice.question_harvester import (
    commit_annotations_batch_cards,
    preview_annotations_batch_cards,
)
from deeptutor.services.session.turns.executor import _detect_vague_study_goal


def test_proposal_store_idempotent_apply_and_tenant_isolation(tmp_path: Path):
    store = LearningProposalStore(tmp_path / "proposals.db")
    created = store.create_proposal(
        kind="study_plan",
        title="考研数学一 12 周冲刺计划",
        summary="高数+线代+概率分阶段推进",
        payload={
            "goal": "考研数学一",
            "weeks": 12,
            "milestones": [{"title": "极限与连续", "hours": 6}],
        },
        owner_id="alice",
        workspace_id="ws_math",
    )
    pid = created["proposal_id"]

    # Another tenant / workspace cannot read or apply Alice's proposal
    with pytest.raises(ProposalNotFoundError):
        store.get_proposal(pid, owner_id="bob", workspace_id="ws_math")
    with pytest.raises(ProposalNotFoundError):
        store.apply_proposal(pid, owner_id="bob", workspace_id="ws_math")

    materialize_calls: list[str] = []

    def fake_materialize_plan(*, title: str, summary: str, payload: dict):
        materialize_calls.append(title)
        return {"journal_entry_id": "je_001", "href": "/learning/mastery", "title": title}

    with patch(
        "deeptutor.services.learning.proposal_store._materialize_study_plan",
        side_effect=fake_materialize_plan,
    ):
        first = store.apply_proposal(pid, owner_id="alice", workspace_id="ws_math")
        second = store.apply_proposal(pid, owner_id="alice", workspace_id="ws_math")

    assert first["ok"] is True
    assert first["already_applied"] is False
    assert second["ok"] is True
    assert second["already_applied"] is True
    assert second["journal_entry_id"] == "je_001"
    # Double click must materialize strictly ONCE
    assert len(materialize_calls) == 1


def test_vague_study_goal_five_gates():
    # Passes all 5 gates: broad exam goal on fresh plain chat turn
    assert _detect_vague_study_goal(
        raw_user_content="我要考考研数学一",
        history=[],
        has_image=False,
        extracted_text="",
        turn_intent="general_chat",
        is_chat_capability=True,
        is_mastery_cap=False,
        side_chat_context=False,
        is_regenerate=False,
    ) is True

    # Gate 2: Must NOT re-trigger once learner has already replied (>1 prior turn)
    assert _detect_vague_study_goal(
        raw_user_content="我要考考研数学一",
        history=[{"role": "user", "content": "hi"}, {"role": "assistant", "content": "q"}],
        has_image=False,
        extracted_text="",
        turn_intent="general_chat",
        is_chat_capability=True,
        is_mastery_cap=False,
        side_chat_context=False,
        is_regenerate=False,
    ) is False

    # Gate 3: Must NOT intercept concrete math problem solving
    assert _detect_vague_study_goal(
        raw_user_content="求解方程 x^2 - 5x + 6 = 0",
        history=[],
        has_image=False,
        extracted_text="",
        turn_intent="problem_solving",
        is_chat_capability=True,
        is_mastery_cap=False,
        side_chat_context=False,
        is_regenerate=False,
    ) is False

    # Gate 4: Must NOT intercept specific chapter/timeline request
    assert _detect_vague_study_goal(
        raw_user_content="我要在3个月内复习高数第3章中值定理",
        history=[],
        has_image=False,
        extracted_text="",
        turn_intent="general_chat",
        is_chat_capability=True,
        is_mastery_cap=False,
        side_chat_context=False,
        is_regenerate=False,
    ) is False


@pytest.mark.asyncio
async def test_bootstrap_course_refuses_scanned_pdf_without_vision(tmp_path: Path):
    import base64
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore

    store = SQLiteSessionStore(tmp_path / "sessions.db")
    fake_pdf_b64 = base64.b64encode(b"%PDF-1.4\n%%EOF\n").decode("ascii")

    with (
        patch(
            "deeptutor.services.practice.closed_loop_engine._extract_pdf_toc_spine",
            return_value=None,
        ),
        patch(
            "deeptutor.services.practice.question_harvester._extract_pdf_text",
            return_value="",
        ),
        patch(
            "deeptutor.services.llm.vision_bridge.transcribe_image_with_vision_bridge",
            new=AsyncMock(return_value={"ok": False, "vision_required": True, "text": ""}),
        ),
    ):
        result = await bootstrap_course_closed_loop(
            store,
            course_title="线性代数扫描版",
            file_base64=fake_pdf_b64,
            filename="scanned_linear_algebra.pdf",
            mime_type="application/pdf",
            language="zh",
        )

    assert result["ok"] is False
    assert result["status"] == "needs_vision_ocr"
    assert result["vision_required"] is True


@pytest.mark.asyncio
async def test_blindspot_radar_dual_term_gate_and_token_cap(tmp_path: Path):
    from deeptutor.services.practice.storage import PracticeStore
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore

    db_path = tmp_path / "sessions.db"
    store = SQLiteSessionStore(db_path)
    items = [
        {
            "question_id": f"q_lagrange_{idx}",
            "origin_type": "external_import",
            "origin_ref": "calc_bank",
            "question": f"拉格朗日中值定理在微分证明题 {idx} 中的边界条件是什么？" + ("推导细节" * 20),
            "correct_answer": "在闭区间连续、开区间可导。",
            "knowledge_point_id": f"拉格朗日中值定理 微分证明 {idx}",
            "result": "incorrect",
            "is_correct": False,
        }
        for idx in range(8)
    ]
    await store.upsert_notebook_entries(None, items)
    pstore = PracticeStore(db_path)
    with pstore.connect() as conn:
        rows = conn.execute("SELECT id FROM notebook_entries").fetchall()
    for idx, (eid,) in enumerate(rows):
        pstore.review(
            eid,
            request_id=f"req_lagrange_{idx}",
            version=0,
            rating="again",
            answer="wrong",
        )

    # Unrelated question should be gated out (0 overlap -> empty radar)
    unrelated = build_learner_blindspot_radar(
        db_path,
        user_text="请帮我润色一封英语求职邮件",
        language="zh",
    )
    assert unrelated == ""

    # Dual-term matching question produces bounded compact radar (<= 520 chars)
    matched = build_learner_blindspot_radar(
        db_path,
        user_text="拉格朗日 中值定理 微分证明 怎么用？",
        language="zh",
    )
    assert matched
    assert len(matched) <= 520


@pytest.mark.asyncio
async def test_annotations_batch_preview_and_idempotent_commit(tmp_path: Path):
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore

    db_path = tmp_path / "sessions.db"
    store = SQLiteSessionStore(db_path)

    annotations = [
        {"annotation_id": "a1", "kind": "citation", "quote": "This citation must be excluded from FSRS batch.", "locator": 1},
        {"annotation_id": "a2", "kind": "highlight", "quote": "太短", "locator": 2},
        {
            "annotation_id": "a3",
            "kind": "highlight",
            "quote": "若函数 f(x) 在闭区间 [a,b] 上连续，在开区间 (a,b) 内可导，则存在 ξ 使得 f'(ξ) = (f(b)-f(a))/(b-a)。",
            "note": "拉格朗日中值定理核心条件",
            "locator": 3,
        },
        {
            "annotation_id": "a4",
            "kind": "highlight",
            "quote": "矩阵可逆的充分必要条件是其行列式不为零，且秩等于阶数 n。",
            "note": "线代高频考点",
            "locator": 4,
        },
    ]

    with patch(
        "deeptutor.services.practice.closed_loop_engine._call_llm_json",
        new=AsyncMock(return_value=None),
    ):
        preview = await preview_annotations_batch_cards(
            db_path,
            material_id="mat_calc_1",
            material_title="高等数学讲义",
            annotations=annotations,
            language="zh",
        )

    assert preview["skipped_citations"] == 1
    assert preview["skipped_short"] == 1
    assert len(preview["items"]) == 2
    assert all(it["item_id"].startswith("ann_") for it in preview["items"])

    first_commit = await commit_annotations_batch_cards(
        store,
        db_path,
        token=preview["token"],
    )
    assert first_commit["imported_count"] == 2
    assert first_commit["skipped_duplicates"] == 0

    # Re-committing same batch must skip all duplicates deterministically
    second_commit = await commit_annotations_batch_cards(
        store,
        db_path,
        token=preview["token"],
    )
    assert second_commit["imported_count"] == 0
    assert second_commit["skipped_duplicates"] == 2


@pytest.mark.asyncio
async def test_browser_connection_domestic_bilibili_fast_path():
    with patch("deeptutor.services.browser_connection.get_network_gateway") as gw_mock:
        result = await resolve_browser_connection(
            target_url="https://www.bilibili.com/video/BV1xx411c7mD/?p=2",
        )
    assert result["mode"] == "direct"
    assert result["active_route"] == "direct"
    # Fast-path must never even touch network gateway or overseas probe
    gw_mock.assert_not_called()


def test_media_assets_hf_mirror_failover_with_sha256_verify(tmp_path: Path, monkeypatch):
    payload = b"whisper-verified-weights-bytes"
    digest = hashlib.sha256(payload).hexdigest()
    monkeypatch.setattr(
        media_assets,
        "MODEL_FILES",
        (("model.bin", len(payload), "sha256", digest),),
    )
    monkeypatch.setattr(media_assets, "MODEL_BYTES", len(payload))
    monkeypatch.delenv("HF_ENDPOINT", raising=False)

    requested_urls: list[str] = []

    class _FakeStreamCtx:
        def __init__(self, url: str):
            self.url = url
            self.status_code = 200
            self.headers: dict[str, str] = {}

        def __enter__(self):
            requested_urls.append(self.url)
            if "huggingface.co" in self.url:
                import httpx

                raise httpx.ConnectTimeout("HF unreachable from domestic network")
            return self

        def __exit__(self, *_args):
            return False

        def raise_for_status(self):
            return None

        def iter_bytes(self, _chunk_size: int):
            yield payload

    class _FakeClient:
        def __init__(self, **_kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def stream(self, _method: str, url: str, headers=None):
            return _FakeStreamCtx(url)

    import httpx

    monkeypatch.setattr(httpx, "Client", _FakeClient)
    progress_calls: list[tuple] = []
    root = media_assets.ensure_model(
        tmp_path,
        lambda *args: progress_calls.append(args),
        lambda: None,
    )
    assert (root / "model.bin").read_bytes() == payload
    assert any("huggingface.co" in u for u in requested_urls)
    assert any("hf-mirror.com" in u for u in requested_urls)
    assert media_assets.model_ready(tmp_path) is True


@pytest.mark.asyncio
async def test_video_blackboard_data_url_card_accepted_and_svg_rejected(tmp_path: Path):
    """Real-machine desktop catch: captured Bilibili blackboard JPEG data URLs (>600 bytes)
    must pass AnnotationToCardPayload validation, while SVG data URLs stay stripped."""
    from deeptutor.api.routers.practice import AnnotationToCardPayload
    from deeptutor.services.practice.closed_loop_engine import convert_annotation_to_recall_card
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore

    big_jpeg = "data:image/jpeg;base64," + ("A" * 4096)
    payload = AnnotationToCardPayload(
        quote="线性变换的本质：矩阵每一列是基向量变换后的落点坐标。",
        material_id="rw_bili_BV1ys411472E",
        material_title="线性代数的本质",
        timestamp_seconds=12.0,
        source_kind="video",
        image_url=big_jpeg,
        language="zh",
    )
    assert payload.image_url == big_jpeg

    store = SQLiteSessionStore(tmp_path / "bili_cards.db")
    with patch(
        "deeptutor.services.practice.closed_loop_engine._call_llm_json",
        new=AsyncMock(return_value=None),
    ):
        saved = await convert_annotation_to_recall_card(
            store,
            quote=payload.quote,
            material_id=payload.material_id,
            material_title=payload.material_title,
            timestamp_seconds=payload.timestamp_seconds,
            source_kind="video",
            image_url=big_jpeg,
            language="zh",
        )
        assert saved["entry_id"] > 0
        assert "![board](data:image/jpeg;base64," in saved["question"]

        svg_saved = await convert_annotation_to_recall_card(
            store,
            quote="测试 SVG 数据 URI 必须被安全剥离而不是写入题目。",
            material_id=payload.material_id,
            material_title=payload.material_title,
            timestamp_seconds=15.0,
            source_kind="video",
            image_url="data:image/svg+xml;base64,PHN2Zz48c2NyaXB0PmFsZXJ0KDEpPC9zY3JpcHQ+PC9zdmc+",
            language="zh",
        )
        assert "![board]" not in svg_saved["question"]
