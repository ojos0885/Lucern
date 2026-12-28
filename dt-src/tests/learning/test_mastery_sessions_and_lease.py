"""Tests for Fix 6A (float timestamps, lease recovery), Fix 8 (subject workspace isolation & session title), and Fix 9A (learner profile & prompt snapshot)."""

from __future__ import annotations

import asyncio
import time
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from deeptutor.api.contracts.responses import learning as learning_responses
from deeptutor.api.contracts.responses import mastery as mastery_responses
from deeptutor.api.routers.mastery_path import router as mastery_router
from deeptutor.capabilities.mastery.loop import MasteryLoopCapability
from deeptutor.capabilities.mastery.tools import MasteryStatusTool
from deeptutor.core.context import UnifiedContext
from deeptutor.learning.models import (
    KnowledgePoint,
    KnowledgeType,
    LearningModule,
    LearningProgress,
    PlacementTestOut,
)
from deeptutor.learning.storage import LearningStore
from deeptutor.multi_user.models import CurrentUser, UserScope
from deeptutor.multi_user.paths import get_account_path_service, user_context
from deeptutor.runtime.coordination.memory import MemoryCoordinator
from deeptutor.runtime.coordination.recovery import TurnRecoveryService
from deeptutor.services.session.sqlite_store import SQLiteSessionStore
from deeptutor.services.session.turn_runtime import TurnRuntimeManager
from deeptutor.services.workspace.context import workspace_context
from deeptutor.services.workspace.service import get_content_workspace_service


@pytest.fixture
def isolated_user_tree(tmp_path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("DEEPTUTOR_WORKSPACE_ROOT", raising=False)
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "dt_data"))
    try:
        from deeptutor.services.workspace.service import _workspace_service

        _workspace_service.cache_clear()
    except Exception:
        pass
    user = CurrentUser("scope-test", "test", "admin", UserScope("admin", "scope-test", tmp_path))
    with user_context(user):
        get_account_path_service().ensure_all_directories()
        yield tmp_path


def test_response_contracts_accept_float_timestamps() -> None:
    ts = 1711843200.456789
    sess = mastery_responses.ListTopicSessionsResponseSessionsItem(
        active_turn_id="",
        archived=False,
        created_at=ts,
        has_pending_question=False,
        last_message="",
        message_count=2,
        pinned=False,
        session_id="sess_1",
        status="idle",
        title="大学高数 · 极限",
        updated_at=ts + 1.25,
    )
    assert sess.created_at == pytest.approx(ts)

    activity = learning_responses.GetRecentActivitiesResponseItem(
        capability="mastery_path",
        message_count=1,
        session_ref="sess_1",
        status="idle",
        summary="ok",
        timestamp=ts,
        title="Title",
    )
    assert activity.timestamp == pytest.approx(ts)


def test_list_topic_sessions_returns_200_with_float_timestamps(
    isolated_user_tree, monkeypatch: pytest.MonkeyPatch
) -> None:
    session_store = SQLiteSessionStore(isolated_user_tree / "chat_history.db")
    monkeypatch.setattr(
        "deeptutor.services.session.get_sqlite_session_store",
        lambda: session_store,
    )
    monkeypatch.setattr(
        "deeptutor.services.session.get_session_store",
        lambda: session_store,
    )
    lstore = LearningStore()
    lstore.save(LearningProgress(book_id="topic_float_ts", name="线性代数"))

    sess = asyncio.run(session_store.ensure_session("sess_float_1"))
    lstore.bind_session("topic_float_ts", sess["id"], owns_path=True)

    app = FastAPI()
    app.include_router(mastery_router, prefix="/api/mastery-paths")
    client = TestClient(app)
    resp = client.get("/api/mastery-paths/topics/topic_float_ts/sessions")
    assert resp.status_code == 200
    items = resp.json()["sessions"]
    assert len(items) == 1
    assert isinstance(items[0]["created_at"], float)
    assert isinstance(items[0]["updated_at"], float)


@pytest.mark.asyncio
async def test_turn_recovery_releases_mastery_path_lease(isolated_user_tree) -> None:
    store = SQLiteSessionStore(isolated_user_tree / "chat_history.db")
    coordinator = MemoryCoordinator()
    sess = await store.ensure_session("sess_rec_1")
    turn = await store.create_turn(sess["id"], capability="mastery_path")

    lstore = LearningStore()
    lstore.save(LearningProgress(book_id="topic_recover_lease", name="概率论"))
    lstore.acquire_path_lease("topic_recover_lease", sess["id"], turn["id"])
    assert lstore.get_path_lease("topic_recover_lease") is not None

    recovery = TurnRecoveryService(coordinator, store)
    recovered = await recovery.recover_once()
    assert recovered == 1
    assert lstore.get_path_lease("topic_recover_lease") is None


def test_ensure_subject_workspace_idempotent_and_commit_placement_isolates_workspace(
    isolated_user_tree, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LUCERN_LEGACY_SUBJECT_WORKSPACES", "1")
    svc = get_content_workspace_service()
    w1 = svc.ensure_subject_workspace("u_math_calc", "大学高等数学")
    w2 = svc.ensure_subject_workspace("u_math_calc", "大学高等数学")
    assert w1["workspace_id"] == w2["workspace_id"]
    assert w1["subject_id"] == "u_math_calc"

    # Non-subject regular workspace must NOT leak into /topics at root dt_workspace=""
    reg = svc.create_workspace("Regular Notebook")
    with workspace_context(reg["workspace_id"]):
        LearningStore().save(LearningProgress(book_id="reg_only_topic", name="Regular Topic"))

    app = FastAPI()
    app.include_router(mastery_router, prefix="/api/mastery-paths")
    with TestClient(app) as client:
        commit_resp = client.post(
            "/api/mastery-paths/stem-atlas/placement/commit",
            json={"subject_id": "j_math", "zero_base_fast_start": True, "language": "zh"},
        )
        assert commit_resp.status_code == 200
        commit_data = commit_resp.json()
        subj_ws_id = commit_data.get("content_workspace_id")
        assert subj_ws_id
        assert subj_ws_id != reg["workspace_id"]

        # Root /topics lists the subject topic with its dedicated content_workspace_id,
        # and excludes non-subject regular workspace topics.
        list_resp = client.get("/api/mastery-paths/topics")
        assert list_resp.status_code == 200
        topics = list_resp.json()["topics"]
        path_ids = {t["path_id"] for t in topics}
        assert commit_data["path_id"] in path_ids
        assert "reg_only_topic" not in path_ids
        matched = next(t for t in topics if t["path_id"] == commit_data["path_id"])
        assert matched["content_workspace_id"] == subj_ws_id
        assert matched["atlas_subject_id"] == "j_math"
        assert matched["grade_band"] == "junior_high"
        assert matched["placement_completed"] is True


@pytest.mark.asyncio
async def test_mastery_session_gets_identifiable_default_title_at_turn_start(
    isolated_user_tree, monkeypatch: pytest.MonkeyPatch
) -> None:
    session_store = SQLiteSessionStore(isolated_user_tree / "chat_history.db")
    lstore = LearningStore()
    progress = LearningProgress(
        book_id="topic_title_test",
        name="大学高等数学",
        modules=[
            LearningModule(
                id="m1",
                name="极限与连续",
                order=1,
                knowledge_points=[
                    KnowledgePoint(
                        id="kp_limit",
                        name="数列极限与收敛",
                        type=KnowledgeType.CONCEPT,
                        module_id="m1",
                    )
                ],
            )
        ],
    )
    lstore.save(progress)
    sess = await session_store.ensure_session("sess_untitled")
    lstore.bind_session("topic_title_test", sess["id"], owns_path=True)

    runtime = TurnRuntimeManager(session_store)
    gate = asyncio.Event()

    async def _quick_run(_execution):
        await gate.wait()

    monkeypatch.setattr(runtime, "_run_turn", _quick_run)
    started_session, turn = await runtime.start_turn(
        {
            "session_id": sess["id"],
            "content": "开始学习",
            "capability": "mastery_path",
            "mastery_path_id": "topic_title_test",
            "tools": [],
        }
    )
    assert started_session["title"] == "大学高等数学 · 数列极限与收敛"
    persisted = await session_store.get_session(sess["id"])
    assert persisted is not None
    assert persisted["title"] == "大学高等数学 · 数列极限与收敛"
    gate.set()
    await runtime.cancel_turn(turn["id"])
    lstore.release_path_lease("topic_title_test", turn_id=turn["id"])


def test_put_learner_profile_persists_and_injects_into_mastery_snapshot(
    isolated_user_tree,
) -> None:
    lstore = LearningStore()
    progress = LearningProgress(
        book_id="topic_profile_test",
        name="初中数学",
        atlas_subject_id="j_math",
        placement_completed=True,
        mastery_levels={"kp_exempt": 0.9},
        placement_test_outs={
            "kp_exempt": PlacementTestOut(
                atlas_kc_id="kp_exempt",
                mode="probed_direct",
                posterior=0.9,
                probed_at=time.time(),
            )
        },
        modules=[
            LearningModule(
                id="M0",
                name="前置强化",
                order=0,
                knowledge_points=[
                    KnowledgePoint(
                        id="kp_weak",
                        name="有理数运算",
                        type=KnowledgeType.PROCEDURE,
                        module_id="M0",
                    )
                ],
            ),
            LearningModule(
                id="M1",
                name="核心方程",
                order=1,
                knowledge_points=[
                    KnowledgePoint(
                        id="kp_exempt",
                        name="一元一次方程",
                        type=KnowledgeType.PROCEDURE,
                        module_id="M1",
                    ),
                    KnowledgePoint(
                        id="kp_next",
                        name="二元一次方程组",
                        type=KnowledgeType.CONCEPT,
                        module_id="M1",
                    ),
                ],
            ),
        ],
    )
    lstore.save(progress)

    app = FastAPI()
    app.include_router(mastery_router, prefix="/api/mastery-paths")
    client = TestClient(app)

    put_resp = client.put(
        "/api/mastery-paths/topics/topic_profile_test/learner-profile",
        json={
            "prior_knowledge": "考前提分",
            "target_level": "稳拿核心题型",
            "preferences": "直觉生活举例",
            "teaching_strategy": "teach_first",
        },
    )
    assert put_resp.status_code == 200
    body = put_resp.json()
    assert body["atlas_subject_id"] == "j_math"
    assert body["grade_band"] == "junior_high"
    assert body["placement_completed"] is True
    assert body["placement_exempted_count"] == 1
    assert body["weak_prereq_count"] == 1
    assert body["learner_profile"]["prior_knowledge"] == "考前提分"
    assert body["learner_profile"]["preferences"] == "直觉生活举例"

    # Runtime snapshot injection (outside Zone A) surfaces learner_profile + subject_context
    cap = MasteryLoopCapability()
    ctx = UnifiedContext(
        session_id="s_prof",
        user_message="讲一下二元一次方程组",
        metadata={
            "mastery_mode": True,
            "mastery_path_id": "topic_profile_test",
            "mastery_session_mode": "study",
        },
    )
    block = asyncio.run(cap.pre_loop(ctx, SimpleNamespace(run=lambda *a, **kw: None)))
    assert block is not None
    assert "考前提分" in block.content
    assert "直觉生活举例" in block.content
    assert "junior_high" in block.content
    assert "有理数运算" in block.content
    assert "一元一次方程" in block.content

    tool_res = asyncio.run(MasteryStatusTool().execute(_mastery_path_id="topic_profile_test"))
    assert "考前提分" in tool_res.content
    assert "subject_context" in tool_res.content


@pytest.mark.asyncio
async def test_mastery_title_tracks_confirmed_course_points_but_not_manual_titles(
    isolated_user_tree,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    session_store = SQLiteSessionStore(isolated_user_tree / "chat_history.db")
    learning = LearningStore()
    path = "calculus-title"
    learning.save(
        LearningProgress(
            book_id=path,
            name="高数",
            modules=[
                LearningModule(
                    id="limits",
                    name="极限",
                    order=1,
                    knowledge_points=[
                        KnowledgePoint(
                            id=key, name=name, type=KnowledgeType.CONCEPT, module_id="limits"
                        )
                        for key, name in [
                            ("seq", "数列极限"),
                            ("der", "洛必达法则"),
                            ("int", "变上限积分"),
                        ]
                    ],
                )
            ],
        )
    )
    session_id = (await session_store.create_session())["id"]
    learning.bind_session(path, session_id, owns_path=True)
    runtime = TurnRuntimeManager(session_store)
    gate = asyncio.Event()

    async def finish_without_model(execution):
        await runtime._flush_buffered_events(execution)
        await session_store.update_turn_status(execution.turn_id, "completed")
        gate.set()

    monkeypatch.setattr(runtime, "_run_turn", finish_without_model)

    async def send(*, config=None, followup=None):
        started, turn = await runtime.start_turn(
            {
                "session_id": session_id,
                "content": "这一步为什么可行？",
                "capability": "mastery_path",
                "mastery_path_id": path,
                "tools": [],
                "config": config or {},
                "followup_question_context": followup,
            }
        )
        await asyncio.wait_for(gate.wait(), timeout=5)
        learning.release_path_lease(path, turn_id=turn["id"])
        gate.clear()
        persisted = await session_store.get_session(session_id)
        assert persisted["title"] == started["title"]
        return persisted["title"]

    # Old clients already send the active exercise, even if policy recommends chapter 1.
    assert (
        await send(
            followup={
                "question_type": "step_scaffold",
                "atlas_kc_id": "der",
                "question": "未定式",
                "title": "untrusted",
            }
        )
        == "高数 · 洛必达法则"
    )
    # No active exercise card. A navigation hint may select only an existing objective.
    assert await send(config={"mastery_view_kc_id": "int"}) == "高数 · 变上限积分"
    assert await send(config={"mastery_view_kc_id": "not-in-course"}) == "高数 · 变上限积分"
    assert await send() == "高数 · 变上限积分"
    await session_store.update_session_title(session_id, "我的复习课")
    assert await send(config={"mastery_view_kc_id": "der"}) == "我的复习课"
