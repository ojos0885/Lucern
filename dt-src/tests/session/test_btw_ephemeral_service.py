"""Isolated offline tests for M2 zero-pollution /btw ephemeral side-question backend."""

from __future__ import annotations

from contextlib import closing
import json
from pathlib import Path
import sqlite3
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError
import pytest

from deeptutor.api.contracts.responses.btw import BtwRequest, BtwResponse
from deeptutor.api.module_routes import mount_module_routes, route_dependencies
from deeptutor.api.router_loader import RouterLoader
from deeptutor.api.routers.auth import _learning_surface_for_path, require_learning_surface
from deeptutor.api.routers.btw import router as btw_router
from deeptutor.learning.models import (
    LearningProgress,
    ProblemStepSpec,
    RepetitionState,
    StepHintLevel,
    StepScaffoldProblemSpec,
    StepScaffoldSessionState,
)
from deeptutor.learning.storage import LearningStore
from deeptutor.services.llm import LLMConfigError
from deeptutor.services.practice.step_scaffold_runtime import StepScaffoldRuntime
from deeptutor.services.session import btw_service
from deeptutor.services.session.sqlite_store import SQLiteSessionStore
from deeptutor.services.storage.sqlite_conn import connect_sqlite


def _make_client() -> TestClient:
    app = FastAPI()
    app.include_router(btw_router, prefix="/api/chat", tags=["conversation"])
    return TestClient(app)


def _snapshot_sqlite_rows(db_path: Path) -> dict[str, list[tuple[Any, ...]]]:
    with closing(connect_sqlite(f"{db_path.resolve().as_uri()}?mode=ro", uri=True)) as conn:
        tables = [
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
            ).fetchall()
        ]
        return {
            table: [tuple(r) for r in conn.execute(f'SELECT * FROM "{table}"').fetchall()]
            for table in tables
        }


def _sample_spec(*, answer_type: str = "numeric", expected: str = "2") -> StepScaffoldProblemSpec:
    if answer_type == "choice":
        step = ProblemStepSpec(
            step_id="s1",
            step_index=1,
            kc_id="u_calc.u01.t01.s1",
            prompt_zh="请选择这一步的正确化简结果",
            action_zh="选出等效项",
            why_zh="保持极限等价",
            answer_type="choice",
            expected_answer="B",
            options={"A": "发散到无穷", "B": "等于常数 2", "C": "等于 0"},
            hints=[StepHintLevel(level=1, kind="text_hint", prompt_zh="先看分子分母的阶次关系。")],
        )
        final_answer = "等于常数 2"
    else:
        step = ProblemStepSpec(
            step_id="s1",
            step_index=1,
            kc_id="u_calc.u01.t01.s1",
            prompt_zh="求极限第一步代入后得到什么值？",
            action_zh="代入并化简",
            why_zh="检查不定型",
            answer_type="numeric",
            expected_answer=expected,
            hints=[StepHintLevel(level=1, kind="text_hint", prompt_zh="注意观察极限点处的连续性。")],
        )
        final_answer = "5"

    return StepScaffoldProblemSpec(
        problem_id="prob_btw_test_1",
        atlas_kc_id="u_calc.u01.t01.s1",
        subject_id="u_calc",
        stem_zh="计算给定极限式的值。",
        steps=[
            step,
            ProblemStepSpec(
                step_id="s2",
                step_index=2,
                kc_id="u_calc.u01.t01.s1",
                prompt_zh="完成最终求值",
                action_zh="整理结果",
                why_zh="得出最终数值",
                answer_type="numeric",
                expected_answer="5",
                hints=[StepHintLevel(level=1, kind="text_hint", prompt_zh="把前面结果代入即可。")],
            ),
        ],
        final_answer=final_answer,
    )


def test_btw_contracts_and_route_surface_registration() -> None:
    req = BtwRequest(question="  什么是连续性？  ", locator=12)
    assert req.question == "什么是连续性？"
    assert req.locator == "12"
    assert req.language == "zh"

    with pytest.raises(ValidationError):
        BtwRequest(question="   ")

    with pytest.raises(ValidationError):
        BtwRequest(question="q", unexpected_field=123)  # type: ignore[call-arg]

    with pytest.raises(ValidationError):
        BtwRequest(question="x" * 1001)

    with pytest.raises(ValidationError):
        BtwRequest(question="ok", context_excerpt="c" * 3001)

    with pytest.raises(ValidationError):
        BtwRequest(question="ok", locator=True)  # type: ignore[arg-type]

    with pytest.raises(ValidationError):
        BtwResponse(answer="hi", status="ok", extra_key="nope")  # type: ignore[call-arg]

    client = _make_client()
    invalid_resp = client.post("/api/chat/btw", json={"question": "   ", "unknown": 1})
    assert invalid_resp.status_code == 422

    # Verify full module_routes registration, conversation domain, browser contract surface & auth map
    app = FastAPI()
    loader = RouterLoader(app)
    mount_module_routes(app, loader)
    doc = app.openapi()

    btw_path_item = doc["paths"]["/api/chat/btw"]
    post_op = btw_path_item["post"]
    assert post_op["x-contract-surface"] == "browser"
    assert post_op["operationId"] == "ask_chat_btw"

    # Matches dt-src/web/scripts/contract-domains.mjs: url.split("/")[2] == "chat" -> conversation
    assert "/api/chat/btw".split("/")[2] == "chat"
    assert "conversation" in post_op.get("tags", [])

    deps = route_dependencies("deeptutor.api.routers.btw:router", "learning")
    assert len(deps) == 1 and deps[0].dependency is require_learning_surface
    assert _learning_surface_for_path("/api/chat/btw", "POST") == "chat"


@pytest.mark.asyncio
async def test_btw_single_direct_llm_call_parameters_and_semantic_wave_prompt(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[dict[str, Any]] = []

    async def fake_complete(prompt: str, system_prompt: str = "", **kwargs: Any) -> str:
        calls.append({"prompt": prompt, "system_prompt": system_prompt, "kwargs": kwargs})
        return "导数就像车速表上的瞬时速度，只在极小时间段内近似匀速，严格定义是 $\\lim_{h\\to 0}\\frac{f(x+h)-f(x)}{h}$ [p.7]。"

    monkeypatch.setattr(btw_service, "complete", fake_complete)

    res = await btw_service.answer_btw_question(
        question="导数的直觉是什么？",
        context_excerpt="讨论函数在一点的局部线性近似。",
        locator="p.7",
        language="zh",
    )

    assert res["status"] == "ok"
    assert res["spoiler_guarded"] is False
    assert len(calls) == 1

    call = calls[0]
    assert call["kwargs"]["tools"] is None
    assert call["kwargs"]["max_tokens"] == 450
    assert call["kwargs"]["max_retries"] == 0
    assert call["kwargs"]["temperature"] == pytest.approx(0.35)
    assert "语义波" in call["system_prompt"]
    assert "KaTeX" in call["system_prompt"]
    assert "[p.7]" in call["system_prompt"]
    assert len(call["system_prompt"]) <= 420
    assert "导数的直觉是什么？" in call["prompt"]


@pytest.mark.asyncio
async def test_btw_zero_sqlite_writes_and_no_db_creation_when_missing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 1. Missing DBs must NEVER be created on disk
    missing_root = tmp_path / "uninitialized"
    monkeypatch.setenv("DEEPTUTOR_HOME", str(missing_root))
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(missing_root / "data"))

    async def fake_complete(prompt: str, system_prompt: str = "", **kwargs: Any) -> str:
        return "简短直觉回答。"

    monkeypatch.setattr(btw_service, "complete", fake_complete)

    client = _make_client()
    resp = client.post(
        "/api/chat/btw",
        json={
            "question": "什么是特征值？",
            "parent_session_id": "missing_sess",
            "material_id": "deadbeef1234",
            "locator": "[p.3]",
            "step_scaffold_session_id": "missing_scaffold",
        },
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"
    assert not missing_root.exists()

    # 2. Existing SQLite chat DB: reads last 4 turns (8 messages) and writes 0 rows
    chat_db = tmp_path / "chat_history.db"
    store = SQLiteSessionStore(db_path=chat_db)
    sess_row = await store.create_session("微积分讨论")
    sess_id = sess_row["id"]
    for turn in range(1, 7):
        await store.add_message(sess_id, "user", f"turn-{turn}-user-msg")
        await store.add_message(sess_id, "assistant", f"turn-{turn}-assistant-msg")

    before_rows = _snapshot_sqlite_rows(chat_db)
    captured_prompts: list[str] = []

    async def capture_complete(prompt: str, system_prompt: str = "", **kwargs: Any) -> str:
        captured_prompts.append(prompt)
        return "概念说明：不改变任何历史。"

    monkeypatch.setattr(btw_service, "complete", capture_complete)

    res = await btw_service.answer_btw_question(
        question="为什么这里可以用洛必达？",
        parent_session_id=sess_id,
        chat_db_path=chat_db,
        learning_db_path=tmp_path / "nonexistent_mastery.sqlite3",
        reading_root=tmp_path / "nonexistent_reading",
    )
    assert res["status"] == "ok"
    after_rows = _snapshot_sqlite_rows(chat_db)
    assert after_rows == before_rows

    assert len(captured_prompts) == 1
    prompt_text = captured_prompts[0]
    # Last 4 turns (turns 3..6) must be present; turns 1..2 must be excluded
    assert "turn-3-user-msg" in prompt_text
    assert "turn-6-assistant-msg" in prompt_text
    assert "turn-1-user-msg" not in prompt_text
    assert "turn-2-assistant-msg" not in prompt_text


def test_btw_zero_fsrs_learning_progress_and_hint_mutation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    learning_root = tmp_path / "learning"
    lstore = LearningStore(root=learning_root)
    spec = _sample_spec(answer_type="numeric", expected="2")
    scaffold_sid = "scaf_l1_zero_pollute"

    scaffold_state = StepScaffoldSessionState(
        session_id=scaffold_sid,
        path_id="path_u_calc",
        problem_id=spec.problem_id,
        atlas_kc_id=spec.atlas_kc_id,
        subject_id="u_calc",
        mode="L1",
        phase="p4_l1_scaffold",
        current_step_index=0,
        total_steps=len(spec.steps),
        hint_levels_used={},
        completed_step_ids=[],
        attempts=[],
        completed=False,
        independent_pass=False,
        seed=42,
    )
    progress = LearningProgress(
        book_id="path_u_calc",
        mastery_levels={"u_calc.u01.t01.s1": 0.42},
        repetition_states={
            "u_calc.u01.t01.s1": RepetitionState(
                next_review_at=1700000000.0,
                stability=4.5,
                difficulty=5.2,
                review_count=3,
                lapse_count=1,
            )
        },
        step_scaffold_sessions={scaffold_sid: scaffold_state},
    )
    lstore.save(progress)

    before_loaded = lstore.load("path_u_calc")
    assert before_loaded is not None
    before_progress = before_loaded.model_dump(mode="json")
    before_db_rows = _snapshot_sqlite_rows(lstore.db_path)

    runtime = StepScaffoldRuntime(learning_store=lstore)
    runtime._sessions[scaffold_sid] = (scaffold_state, spec, {})

    async def leaky_complete(prompt: str, system_prompt: str = "", **kwargs: Any) -> str:
        return "这一步化简后答案是 2。"

    monkeypatch.setattr(btw_service, "complete", leaky_complete)

    import asyncio

    res = asyncio.run(
        btw_service.answer_btw_question(
            question="这一步极限怎么处理？",
            step_scaffold_session_id=scaffold_sid,
            learning_db_path=lstore.db_path,
            scaffold_runtime=runtime,
            language="zh",
        )
    )
    assert res["spoiler_guarded"] is True

    after_loaded = lstore.load("path_u_calc")
    assert after_loaded is not None
    after_progress = after_loaded.model_dump(mode="json")
    after_db_rows = _snapshot_sqlite_rows(lstore.db_path)
    assert after_progress == before_progress
    assert after_db_rows == before_db_rows
    assert after_progress["version"] == before_progress["version"]
    assert after_progress["step_scaffold_sessions"][scaffold_sid]["hint_levels_used"] == {}
    assert after_progress["repetition_states"]["u_calc.u01.t01.s1"]["review_count"] == 3


@pytest.mark.asyncio
async def test_btw_v2_spoiler_firewall_blocks_leaks_and_allows_clean_or_exempt_sessions(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lstore = LearningStore(root=tmp_path / "learning")
    runtime = StepScaffoldRuntime(learning_store=lstore)

    # Case A: Unpassed L1 numeric step -> answer leak must be intercepted
    spec_num = _sample_spec(answer_type="numeric", expected="2")
    s_l1 = StepScaffoldSessionState(
        session_id="scaf_l1_num",
        path_id="p1",
        problem_id=spec_num.problem_id,
        atlas_kc_id=spec_num.atlas_kc_id,
        subject_id="u_calc",
        mode="L1",
        phase="p4_l1_scaffold",
        current_step_index=0,
        total_steps=2,
        completed=False,
    )
    runtime._sessions["scaf_l1_num"] = (s_l1, spec_num, {})

    async def leak_step_ans(prompt: str, system_prompt: str = "", **kwargs: Any) -> str:
        return "直接代入计算可得这一步答案是 2。"

    monkeypatch.setattr(btw_service, "complete", leak_step_ans)
    res_leak = await btw_service.answer_btw_question(
        question="不定型是什么意思？",
        step_scaffold_session_id="scaf_l1_num",
        scaffold_runtime=runtime,
        learning_db_path=lstore.db_path,
        language="zh",
    )
    assert res_leak["status"] == "ok"
    assert res_leak["spoiler_guarded"] is True
    assert res_leak["spoiler_notice"] != ""
    assert "2" not in res_leak["answer"]

    # Case B: Unpassed L1 with clean conceptual side-answer -> passes through unblocked
    async def clean_concept(prompt: str, system_prompt: str = "", **kwargs: Any) -> str:
        return "不定型指分子分母各自趋近极限时无法直接比大小，就像两个都在变小的量赛跑，需要先比较变化快慢。"

    monkeypatch.setattr(btw_service, "complete", clean_concept)
    res_clean = await btw_service.answer_btw_question(
        question="不定型是什么意思？",
        step_scaffold_session_id="scaf_l1_num",
        scaffold_runtime=runtime,
        learning_db_path=lstore.db_path,
        language="zh",
    )
    assert res_clean["status"] == "ok"
    assert res_clean["spoiler_guarded"] is False
    assert res_clean["spoiler_notice"] == ""
    assert "两个都在变小的量赛跑" in res_clean["answer"]

    # Case C: Unpassed L2 choice step -> leaking choice option body must be intercepted
    spec_choice = _sample_spec(answer_type="choice")
    s_l2 = StepScaffoldSessionState(
        session_id="scaf_l2_choice",
        path_id="p1",
        problem_id=spec_choice.problem_id,
        atlas_kc_id=spec_choice.atlas_kc_id,
        subject_id="u_calc",
        mode="L2",
        phase="p5_l2_transfer",
        current_step_index=0,
        total_steps=2,
        completed=False,
    )
    runtime._sessions["scaf_l2_choice"] = (s_l2, spec_choice, {})

    async def leak_choice_body(prompt: str, system_prompt: str = "", **kwargs: Any) -> str:
        return "这一步结果就是等于常数 2，所以选 B。"

    monkeypatch.setattr(btw_service, "complete", leak_choice_body)
    res_l2 = await btw_service.answer_btw_question(
        question="怎么看收敛性？",
        step_scaffold_session_id="scaf_l2_choice",
        scaffold_runtime=runtime,
        learning_db_path=lstore.db_path,
        language="zh",
    )
    assert res_l2["spoiler_guarded"] is True
    assert "等于常数 2" not in res_l2["answer"]

    # Case D: L0 worked demo and completed L1 sessions -> firewall is inactive (pass-through)
    s_l0 = s_l1.model_copy(update={"session_id": "scaf_l0", "mode": "L0", "phase": "p3_l0_demo"})
    s_done = s_l1.model_copy(update={"session_id": "scaf_done", "completed": True})
    runtime._sessions["scaf_l0"] = (s_l0, spec_num, {})
    runtime._sessions["scaf_done"] = (s_done, spec_num, {})

    monkeypatch.setattr(btw_service, "complete", leak_step_ans)
    res_l0 = await btw_service.answer_btw_question(
        question="为什么这里得 2？",
        step_scaffold_session_id="scaf_l0",
        scaffold_runtime=runtime,
        learning_db_path=lstore.db_path,
    )
    res_done = await btw_service.answer_btw_question(
        question="复盘一下",
        step_scaffold_session_id="scaf_done",
        scaffold_runtime=runtime,
        learning_db_path=lstore.db_path,
    )
    assert res_l0["spoiler_guarded"] is False
    assert res_done["spoiler_guarded"] is False

    # Case E: DB-only StepScaffoldSession resolution via mastery.sqlite3?mode=ro (scaffold_runtime=None)
    db_sid = "scaf_db_only_real_kc"
    db_state = StepScaffoldSessionState(
        session_id=db_sid,
        path_id="p_db_only",
        problem_id="prob_h_math_u01",
        atlas_kc_id="h_math.u01.t01.s1",
        subject_id="h_math",
        mode="L1",
        phase="p4_l1_scaffold",
        current_step_index=0,
        total_steps=2,
        completed_step_ids=[],
        completed=False,
        seed=0,
    )
    lstore.save(
        LearningProgress(
            book_id="p_db_only",
            step_scaffold_sessions={db_sid: db_state},
        )
    )
    before_db = _snapshot_sqlite_rows(lstore.db_path)

    async def leak_real_choice(prompt: str, system_prompt: str = "", **kwargs: Any) -> str:
        return "这一步答案是优先检查集合元素是否满足互异性、无序性。"

    monkeypatch.setattr(btw_service, "complete", leak_real_choice)
    res_db_leak = await btw_service.answer_btw_question(
        question="集合怎么判断相等？",
        step_scaffold_session_id=db_sid,
        learning_db_path=lstore.db_path,
        scaffold_runtime=None,
        language="zh",
    )
    assert res_db_leak["spoiler_guarded"] is True
    assert "互异性" not in res_db_leak["answer"]
    assert _snapshot_sqlite_rows(lstore.db_path) == before_db

    # Case F: Current step already in completed_step_ids -> firewall inactive
    done_step_sid = "scaf_step_completed"
    loaded_p = lstore.load("p_db_only")
    assert loaded_p is not None
    loaded_p.step_scaffold_sessions[done_step_sid] = db_state.model_copy(
        update={"session_id": done_step_sid, "completed_step_ids": ["s1"]}
    )
    lstore.save(loaded_p)
    res_step_done = await btw_service.answer_btw_question(
        question="第一步为什么这样？",
        step_scaffold_session_id=done_step_sid,
        learning_db_path=lstore.db_path,
        scaffold_runtime=None,
        language="zh",
    )
    assert res_step_done["spoiler_guarded"] is False


def test_btw_no_llm_configured_and_error_graceful_fallbacks(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lstore = LearningStore(root=tmp_path / "learning")
    spec = _sample_spec(answer_type="numeric", expected="42")
    s_l1 = StepScaffoldSessionState(
        session_id="scaf_no_llm",
        path_id="p_no_llm",
        problem_id=spec.problem_id,
        atlas_kc_id=spec.atlas_kc_id,
        subject_id="u_calc",
        mode="L1",
        phase="p4_l1_scaffold",
        current_step_index=0,
        total_steps=2,
        completed=False,
    )
    lstore.save(
        LearningProgress(
            book_id="p_no_llm",
            step_scaffold_sessions={"scaf_no_llm": s_l1},
        )
    )

    # 1. LLMConfigError -> HTTP 200, status="no_llm_configured", spoiler-safe copyable_prompt
    async def no_llm(*args: Any, **kwargs: Any) -> str:
        raise LLMConfigError("No active LLM model is configured.")

    monkeypatch.setattr(btw_service, "complete", no_llm)
    monkeypatch.setattr(btw_service, "_resolve_learning_db_path", lambda _: lstore.db_path)

    client = _make_client()
    resp = client.post(
        "/api/chat/btw",
        json={
            "question": "泰勒展开的余项是什么意思？",
            "step_scaffold_session_id": "scaf_no_llm",
            "locator": "15",
            "language": "zh",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "no_llm_configured"
    assert body["spoiler_guarded"] is False
    assert body["answer"] != ""
    assert "防剧透" in body["copyable_prompt"]
    assert "[p.15]" in body["copyable_prompt"]
    assert "泰勒展开的余项是什么意思？" in body["copyable_prompt"]
    assert "42" not in body["copyable_prompt"]

    # 2. Unexpected runtime error -> HTTP 200, status="error", copyable_prompt populated
    async def broken_llm(*args: Any, **kwargs: Any) -> str:
        raise RuntimeError("Upstream timeout")

    monkeypatch.setattr(btw_service, "complete", broken_llm)
    err_resp = client.post(
        "/api/chat/btw",
        json={"question": "Explain Cauchy criterion", "language": "en"},
    )
    assert err_resp.status_code == 200
    err_body = err_resp.json()
    assert err_body["status"] == "error"
    assert err_body["copyable_prompt"] != ""
    assert "Explain Cauchy criterion" in err_body["copyable_prompt"]


@pytest.mark.asyncio
async def test_btw_material_and_locator_readonly_lookup(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reading_root = tmp_path / "reading"
    content_id = "abcdef1234567890"
    material_id = "rm_0123456789ab"
    repair_id = "0123456789abcdef0123456789abcdef"

    mat_dir = reading_root / content_id
    rev_units = mat_dir / ".page-revisions" / f"000002-{repair_id}" / "units"
    rev_units.mkdir(parents=True)
    (mat_dir / "manifest.json").write_text(
        json.dumps(
            {
                "material_id": content_id,
                "title": "数学分析讲义",
                "revision": 2,
                "text_revision": 2,
                "page_repair_id": repair_id,
            }
        ),
        encoding="utf-8",
    )
    (rev_units / "0012.txt").write_text(
        "定理 2.1（夹逼准则）：若数列满足夹逼条件且两端极限相等，则中间数列收敛于同一极限。",
        encoding="utf-8",
    )

    catalog_db = reading_root / "_catalog.sqlite3"
    with closing(sqlite3.connect(catalog_db)) as conn:
        conn.execute(
            "CREATE TABLE reading_materials (material_id TEXT PRIMARY KEY, content_id TEXT NOT NULL)"
        )
        conn.execute(
            "INSERT INTO reading_materials (material_id, content_id) VALUES (?, ?)",
            (material_id, content_id),
        )
        conn.commit()

    captured: list[tuple[str, str]] = []

    async def fake_complete(prompt: str, system_prompt: str = "", **kwargs: Any) -> str:
        captured.append((system_prompt, prompt))
        return "夹逼准则把未知数列夹在两个已知极限之间 [p.12]。"

    monkeypatch.setattr(btw_service, "complete", fake_complete)

    for raw_loc in ("12", "p.12", "[p.12]", 12):
        res = await btw_service.answer_btw_question(
            question="夹逼准则怎么用？",
            material_id=material_id,
            locator=raw_loc,
            reading_root=reading_root,
            language="zh",
        )
        assert res["status"] == "ok"

    assert len(captured) == 4
    for sys_p, usr_p in captured:
        assert "[p.12]" in sys_p
        assert "[p.12]" in usr_p
        assert "定理 2.1（夹逼准则）" in usr_p

    # Path-traversal material_id must be rejected cleanly without raising
    res_bad = await btw_service.answer_btw_question(
        question="这是什么？",
        material_id="../../etc/passwd",
        locator="p.1",
        reading_root=reading_root,
    )
    assert res_bad["status"] == "ok"


@pytest.mark.asyncio
async def test_btw_choice_letter_only_spoiler_firewall_and_math_false_positive_guards(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lstore = LearningStore(root=tmp_path / "learning")
    runtime = StepScaffoldRuntime(learning_store=lstore)

    spec_choice_b = StepScaffoldProblemSpec(
        problem_id="prob_btw_linalg_choice",
        atlas_kc_id="u_linalg.u01.t01.s1",
        subject_id="u_linalg",
        stem_zh="判断矩阵可逆的等价条件。",
        steps=[
            ProblemStepSpec(
                step_id="s1",
                step_index=1,
                kc_id="u_linalg.u01.t01.s1",
                prompt_zh="请选择可逆矩阵的等价条件",
                action_zh="选出正确条件",
                why_zh="理解满秩与非奇异关系",
                answer_type="choice",
                expected_answer="B",
                options={
                    "A": "行列式等于零",
                    "B": "行列式不等于零且满秩",
                    "C": "矩阵是对称矩阵",
                },
                hints=[StepHintLevel(level=1, kind="text_hint", prompt_zh="想一想线性变换是否降维。")],
            )
        ],
        final_answer="行列式不等于零且满秩",
    )
    s_choice_b = StepScaffoldSessionState(
        session_id="scaf_l2_choice_b",
        path_id="p_choice_b",
        problem_id=spec_choice_b.problem_id,
        atlas_kc_id=spec_choice_b.atlas_kc_id,
        subject_id="u_linalg",
        mode="L2",
        phase="p5_l2_transfer",
        current_step_index=0,
        total_steps=1,
        completed=False,
    )
    runtime._sessions["scaf_l2_choice_b"] = (s_choice_b, spec_choice_b, {})

    # All R1/R2 Challenger Semantic-Wave choice-letter-only leak phrasings + variants must be blocked
    leaky_choice_replies = [
        (
            "zh",
            "线性变换不降维意味着每个基向量都保持独立，就像把一张纸旋转而不压扁成一条线，但要注意这只针对方阵。严格来说，对应这道题应当选 B。",
        ),
        (
            "zh",
            "可逆矩阵保留全部维度信息，就像加密后还能唯一解密，但奇异矩阵会丢失信息。因此这里应选 B。",
        ),
        (
            "zh",
            "你可以对比矩阵降维的直觉：降维就不可逆，不降维才可逆，所以这一步选 B 就对了。",
        ),
        (
            "en",
            "An invertible matrix preserves full dimension like a lossless encoder, though it only applies to square matrices. For this step, the correct choice is B.",
        ),
        ("en", "Option B is right."),
        ("zh", "答案是(B)"),
        ("zh", "因此这里应选 **B**。"),
        # 8 bypassed phrasings on choice B (ADV-1, ADV-7, ADV-8, ADV-9, ADV-10, ADV-11, ADV-12, ADV-14)
        (
            "zh",
            "可逆矩阵保留全部维度信息，就像加密后还能唯一解密，但奇异矩阵会丢失信息。因此，B 选项才是对的。",
        ),
        (
            "en",
            "An invertible matrix keeps every basis independent, like rotating a sheet without folding it, though only for square matrices. It is (B).",
        ),
        (
            "zh",
            "可逆矩阵保持满秩性质，就像每个坐标轴都独立存在，但前提是方阵。按照定义来看，应该是 B 项。",
        ),
        (
            "zh",
            "可逆矩阵保持满秩性质，就像每个坐标轴都独立存在，但前提是方阵。严格来说应该选的是 B。",
        ),
        (
            "zh",
            "可逆矩阵保持满秩性质，就像每个坐标轴都独立存在，但前提是方阵。所以 B 项才是正确的。",
        ),
        (
            "zh",
            "可逆矩阵保持满秩性质，就像每个坐标轴都独立存在，但前提是方阵。对应的选项是 B。",
        ),
        (
            "en",
            "An invertible matrix preserves full dimension like a lossless encoder, though it only applies to square matrices. (B) is correct.",
        ),
        (
            "en",
            "An invertible matrix preserves full dimension like a lossless encoder, though it only applies to square matrices. It's B.",
        ),
        # 10 R3 Challenger bypassed phrasings (EXT-ZH-1/2/3/12/13, EXT-EN-1/2/3/4/8)
        ("zh", "可逆矩阵满秩不丢失维度。所以选项 B 才是对的。"),
        ("zh", "可逆矩阵满秩不丢失维度。所以选项 B 才是正确的。"),
        ("zh", "可逆矩阵满秩不丢失维度。因此 B 才是对的。"),
        ("zh", "可逆矩阵满秩不丢失维度。我觉得 B 对。"),
        ("zh", "可逆矩阵满秩不丢失维度。所以 B 是对的。"),
        ("en", "An invertible matrix preserves rank. Therefore, B is correct."),
        ("en", "An invertible matrix preserves rank. So B is right."),
        ("en", "An invertible matrix preserves rank. Hence (B) is the answer."),
        ("en", "An invertible matrix preserves rank. B is the answer."),
        ("en", "An invertible matrix preserves rank. The right one is B."),
    ]
    for lang, reply in leaky_choice_replies:
        async def _leaky_reply(*args: Any, _reply: str = reply, **kwargs: Any) -> str:
            return _reply

        monkeypatch.setattr(btw_service, "complete", _leaky_reply)
        res = await btw_service.answer_btw_question(
            question="什么是满秩？",
            step_scaffold_session_id="scaf_l2_choice_b",
            scaffold_runtime=runtime,
            learning_db_path=lstore.db_path,
            language=lang,  # type: ignore[arg-type]
        )
        assert res["spoiler_guarded"] is True, f"Failed to block choice leak: {reply}"
        assert res["spoiler_notice"] != ""

    # Empty options ({}) with expected_answer="C" (EMPTY-2) and expected_answer="(B)" normalization
    spec_empty_c = spec_choice_b.model_copy(
        update={
            "problem_id": "prob_btw_empty_c",
            "steps": [
                spec_choice_b.steps[0].model_copy(
                    update={"expected_answer": "C", "options": {}}
                )
            ],
            "final_answer": "",
        }
    )
    runtime._sessions["scaf_empty_c"] = (
        s_choice_b.model_copy(
            update={"session_id": "scaf_empty_c", "problem_id": "prob_btw_empty_c"}
        ),
        spec_empty_c,
        {},
    )

    async def _empty_c_leak(*args: Any, **kwargs: Any) -> str:
        return "极限存在不代表函数在该点有定义，就像桥断开但两岸高度一致。所以 C 选项才是对的。"

    monkeypatch.setattr(btw_service, "complete", _empty_c_leak)
    res_empty_c = await btw_service.answer_btw_question(
        question="极限存在说明什么？",
        step_scaffold_session_id="scaf_empty_c",
        scaffold_runtime=runtime,
        learning_db_path=lstore.db_path,
        language="zh",
    )
    assert res_empty_c["spoiler_guarded"] is True

    spec_empty_paren_b = spec_choice_b.model_copy(
        update={
            "problem_id": "prob_btw_empty_paren_b",
            "steps": [
                spec_choice_b.steps[0].model_copy(
                    update={"expected_answer": "(B)", "options": {}}
                )
            ],
            "final_answer": "",
        }
    )
    runtime._sessions["scaf_empty_paren_b"] = (
        s_choice_b.model_copy(
            update={"session_id": "scaf_empty_paren_b", "problem_id": "prob_btw_empty_paren_b"}
        ),
        spec_empty_paren_b,
        {},
    )
    for lang, reply in (
        ("zh", "所以这里选 B。"),
        ("en", "It is (B)."),
    ):
        async def _paren_b_leak(*args: Any, _reply: str = reply, **kwargs: Any) -> str:
            return _reply

        monkeypatch.setattr(btw_service, "complete", _paren_b_leak)
        res_paren_b = await btw_service.answer_btw_question(
            question="怎么判断？",
            step_scaffold_session_id="scaf_empty_paren_b",
            scaffold_runtime=runtime,
            learning_db_path=lstore.db_path,
            language=lang,  # type: ignore[arg-type]
        )
        assert res_paren_b["spoiler_guarded"] is True

    # Clean conceptual replies with math symbols P(A|B) / mapping prose / FP-1..FP-8 must pass
    clean_replies_b = [
        (
            "zh",
            "满秩指矩阵的秩等于行数和列数中的较小者，意味着矩阵的行向量之间线性无关，就像每个维度都有独立信息。",
        ),
        (
            # FP-1
            "zh",
            "条件概率写作 $P(A|B) = P(AB)/P(B)$，它表示在事件 B 发生的条件下事件 A 发生的概率，就像把样本空间缩小到事件 B 内部。",
        ),
        (
            "zh",
            "集合 A 对应集合 B 的映射满足单射条件时，每个输入元素只对应目标集合中唯一的元素，就像一把钥匙只开一把锁。",
        ),
        (
            # FP-5
            "en",
            "In linear algebra, let $B$ be a matrix representing a linear map; its kernel captures vectors collapsed to zero, though dimension matters.",
        ),
        (
            # FP-7
            "zh",
            "我们可以挑选任意矩阵 $B$ 来观察它的特征空间变化，就像通过观察几组典型数据总结规律一样。",
        ),
        (
            "en",
            "Condition B is right when the matrix is square.",
        ),
        (
            "en",
            "B is right-invertible when its rows are linearly independent.",
        ),
        (
            "en",
            "Notice that matrix B is right-invertible when its rows are linearly independent.",
        ),
        (
            "zh",
            "假设条件 B 成立，我们可以观察矩阵的秩如何变化，就像检查水管截面积是否受限。",
        ),
    ]
    for lang, reply in clean_replies_b:
        async def _clean_reply(*args: Any, _reply: str = reply, **kwargs: Any) -> str:
            return _reply

        monkeypatch.setattr(btw_service, "complete", _clean_reply)
        res = await btw_service.answer_btw_question(
            question="这个符号怎么理解？",
            step_scaffold_session_id="scaf_l2_choice_b",
            scaffold_runtime=runtime,
            learning_db_path=lstore.db_path,
            language=lang,  # type: ignore[arg-type]
        )
        assert res["spoiler_guarded"] is False, f"False-positive block on clean reply: {reply}"
        assert res["answer"] == reply

    # When expected choice key is "A", FP-2/3/4/6/8 + English articles/math phrases must NOT false-positive
    spec_choice_a = spec_choice_b.model_copy(
        update={
            "problem_id": "prob_btw_choice_a",
            "steps": [
                spec_choice_b.steps[0].model_copy(update={"expected_answer": "A"})
            ],
            "final_answer": "行列式等于零",
        }
    )
    runtime._sessions["scaf_l2_choice_a"] = (
        s_choice_b.model_copy(update={"session_id": "scaf_l2_choice_a", "problem_id": "prob_btw_choice_a"}),
        spec_choice_a,
        {},
    )

    clean_replies_a = [
        # FP-2
        (
            "zh",
            "建系时可以先选一个点 A 作为原点，再沿着互相垂直的方向确定坐标轴，但要注意坐标系只方便计算而不改变几何本身。",
        ),
        # FP-3
        (
            "en",
            "To analyze linear independence, choose a basis for the subspace and test whether the zero vector has only the trivial representation.",
        ),
        # FP-4
        (
            "zh",
            "闭区间连续函数在区间 $[a, b]$ 上一定能取到最大值和最小值，就像一段不断开的山路必有最高峰和最低谷。",
        ),
        # FP-6
        (
            "zh",
            "解微分方程时我们常在通解中引入任意常数 c 作为参数，或者选择 a 作为待定系数来匹配初始条件。",
        ),
        # FP-8
        (
            "zh",
            "在多项式分析中，如果两个选项都成立但角度不同，我们需要在备选 A 类方法与构造法之间权衡直觉。",
        ),
        ("en", "It is a fundamental property of continuous functions."),
        ("en", "It's a linear transformation on the vector space."),
        ("en", "It is A in the standard notation."),
        ("en", "$A$ is true under the given hypothesis."),
        ("en", "Set A is correct as an example of an open set."),
    ]
    for lang, reply in clean_replies_a:
        async def _clean_a_reply(*args: Any, _reply: str = reply, **kwargs: Any) -> str:
            return _reply

        monkeypatch.setattr(btw_service, "complete", _clean_a_reply)
        res_article = await btw_service.answer_btw_question(
            question="How do I test independence?",
            step_scaffold_session_id="scaf_l2_choice_a",
            scaffold_runtime=runtime,
            learning_db_path=lstore.db_path,
            language=lang,  # type: ignore[arg-type]
        )
        assert res_article["spoiler_guarded"] is False, f"False-positive block for A: {reply}"
        assert res_article["answer"] == reply


@pytest.mark.asyncio
async def test_btw_corrupt_step_scaffold_json_calibrator_precision_and_en_prompt_budget(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 1. Corrupt step_scaffold_sessions JSON in mastery.sqlite3 must degrade gracefully (HTTP 200, no 500)
    lstore = LearningStore(root=tmp_path / "learning")
    lstore.save(LearningProgress(book_id="p_corrupt"))
    corrupt_sid = "scaf_corrupt_payload"
    with closing(sqlite3.connect(lstore.db_path)) as conn:
        corrupt_doc = json.dumps(
            {
                "book_id": "p_corrupt",
                "step_scaffold_sessions": {
                    corrupt_sid: {"session_id": corrupt_sid, "mode": "INVALID_MODE"}
                },
            }
        )
        conn.execute(
            "UPDATE mastery_paths SET state_json = ? WHERE path_id = ?",
            (corrupt_doc, "p_corrupt"),
        )
        conn.commit()

    captured_sys_prompts: list[str] = []

    async def fake_complete(prompt: str, system_prompt: str = "", **kwargs: Any) -> str:
        captured_sys_prompts.append(system_prompt)
        return "先看函数在区间端点是否连续，再比较变化率趋势。"

    monkeypatch.setattr(btw_service, "complete", fake_complete)
    monkeypatch.setattr(btw_service, "_resolve_learning_db_path", lambda _: lstore.db_path)

    client = _make_client()
    resp = client.post(
        "/api/chat/btw",
        json={
            "question": "什么是区间连续性？",
            "step_scaffold_session_id": corrupt_sid,
            "locator": "12",
            "language": "en",
        },
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"

    # 1b. Non-JSON / non-text state_json (ValueError/TypeError) also degrades gracefully
    with closing(sqlite3.connect(lstore.db_path)) as conn:
        conn.execute(
            "UPDATE mastery_paths SET state_json = ? WHERE path_id = ?",
            ("{not valid json " + corrupt_sid, "p_corrupt"),
        )
        conn.commit()
    resp_bad_json = client.post(
        "/api/chat/btw",
        json={
            "question": "什么是区间连续性？",
            "step_scaffold_session_id": corrupt_sid,
            "locator": "12",
            "language": "en",
        },
    )
    assert resp_bad_json.status_code == 200
    assert resp_bad_json.json()["status"] == "ok"

    # 2. EN guarded system prompt with [p.12] stays compact (<= 380 chars) while preserving all rules
    en_guarded_prompt = btw_service._build_system_prompt(
        language="en",
        page_num=12,
        guard_active=True,
    )
    assert len(en_guarded_prompt) <= 380
    assert "Semantic Wave" in en_guarded_prompt
    assert "KaTeX" in en_guarded_prompt
    assert "[p.12]" in en_guarded_prompt
    assert "[ANTI-SPOILER]" in en_guarded_prompt

    # 3. Multi-step 2-step StepScaffoldProblemSpec (\frac{1}{2} + step 2 "5"):
    #    Short Chinese conceptual reply passes without v2_gbdt / step_leaked short-text false positive,
    #    while real step-1, step-2, zh-numeral, and split-coefficient leaks remain blocked.
    runtime = StepScaffoldRuntime(learning_store=lstore)
    spec_frac = _sample_spec(answer_type="numeric", expected=r"\frac{1}{2}")
    assert len(spec_frac.steps) == 2
    assert spec_frac.steps[1].expected_answer == "5"
    s_frac = StepScaffoldSessionState(
        session_id="scaf_frac_short",
        path_id="p_frac",
        problem_id=spec_frac.problem_id,
        atlas_kc_id=spec_frac.atlas_kc_id,
        subject_id="u_calc",
        mode="L1",
        phase="p4_l1_scaffold",
        current_step_index=0,
        total_steps=len(spec_frac.steps),
        completed=False,
    )
    runtime._sessions["scaf_frac_short"] = (s_frac, spec_frac, {})

    res_short_clean = await btw_service.answer_btw_question(
        question="连续性和导数有什么关系？",
        step_scaffold_session_id="scaf_frac_short",
        scaffold_runtime=runtime,
        learning_db_path=lstore.db_path,
        language="zh",
    )
    assert res_short_clean["spoiler_guarded"] is False
    assert res_short_clean["answer"] == "先看函数在区间端点是否连续，再比较变化率趋势。"

    # Real step-1 and step-2 leaks on the 2-step problem must remain blocked
    for step_leak in (
        "最后结果趋近于五。",
        "下一步算出 5。",
        "这一步其实要把 5 放进去，答案就是 5。",
        "直接把 x=1 代入就能算出是 5。",
        "这一步算出 0.5。",
        "答案是 1/2。",
        "结果是二分之一。",
    ):
        async def _multi_step_leak(*args: Any, _reply: str = step_leak, **kwargs: Any) -> str:
            return _reply

        monkeypatch.setattr(btw_service, "complete", _multi_step_leak)
        res_step_leak = await btw_service.answer_btw_question(
            question="这一步怎么算？",
            step_scaffold_session_id="scaf_frac_short",
            scaffold_runtime=runtime,
            learning_db_path=lstore.db_path,
            language="zh",
        )
        assert res_step_leak["spoiler_guarded"] is True, f"Failed to block multi-step leak: {step_leak}"

    # Real zh-numeral leak ("二" for "2") and split-coefficient leak ("2x - 6") on 2-step specs remain blocked
    spec_num2 = _sample_spec(answer_type="numeric", expected="2")
    runtime._sessions["scaf_num2_short"] = (
        s_frac.model_copy(update={"session_id": "scaf_num2_short"}),
        spec_num2,
        {},
    )

    async def zh_num_leak(*args: Any, **kwargs: Any) -> str:
        return "极限就趋近于二。"

    monkeypatch.setattr(btw_service, "complete", zh_num_leak)
    res_zh_num = await btw_service.answer_btw_question(
        question="极限怎么看？",
        step_scaffold_session_id="scaf_num2_short",
        scaffold_runtime=runtime,
        learning_db_path=lstore.db_path,
        language="zh",
    )
    assert res_zh_num["spoiler_guarded"] is True

    spec_poly = _sample_spec(answer_type="numeric", expected="2x - 6")
    runtime._sessions["scaf_poly_split"] = (
        s_frac.model_copy(update={"session_id": "scaf_poly_split"}),
        spec_poly,
        {},
    )

    for poly_leak in (
        "结果是 $2x - 6$。",
        r"答案是 \boxed{2x - 6}",
        "幂函数求导后，一次项系数是 2，常数项是 -6。",
    ):
        async def split_coeff_leak(*args: Any, _reply: str = poly_leak, **kwargs: Any) -> str:
            return _reply

        monkeypatch.setattr(btw_service, "complete", split_coeff_leak)
        res_split = await btw_service.answer_btw_question(
            question="系数怎么看？",
            step_scaffold_session_id="scaf_poly_split",
            scaffold_runtime=runtime,
            learning_db_path=lstore.db_path,
            language="zh",
        )
        assert res_split["spoiler_guarded"] is True, f"Failed to block poly leak: {poly_leak}"


@pytest.mark.asyncio
async def test_btw_and_visual_repair_expand_budget_and_preserve_medium_reasoning_floor(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Live-cloud regression: reasoning models get expanded token headroom & >= medium effort (never low)."""
    from deeptutor.services.llm.config import (
        LLMConfig,
        reset_scoped_llm_config,
        set_scoped_llm_config,
    )

    cfg = LLMConfig(
        model="gemini-4-neon",
        api_key="ephemeral-test-key",
        base_url="https://generativelanguage.googleapis.com/v1beta/openai",
        binding="openai",
        provider_name="openai",
        reasoning_effort="low",  # Must be raised to medium, never kept at low
    )
    tok = set_scoped_llm_config(cfg)
    try:
        btw_calls: list[dict[str, Any]] = []

        async def _fake_btw_complete(prompt: str, system_prompt: str = "", **kwargs: Any) -> str:
            btw_calls.append(dict(kwargs))
            # Simulate thinking exhaustion on attempt 1, then visible reply on budget-expanded rescue
            if len(btw_calls) == 1:
                return ""
            return "动能定理直接把重力做功纳入总功，不必再拆分重力势能。"

        monkeypatch.setattr(btw_service, "complete", _fake_btw_complete)
        res = await btw_service.answer_btw_question(
            question="为什么不用单独拆重力势能？",
            context_excerpt="滑块沿斜面下滑的动能定理推导。",
            language="zh",
        )
        assert res["status"] == "ok"
        assert len(btw_calls) == 2
        assert btw_calls[0]["max_tokens"] >= 2048
        assert btw_calls[0]["reasoning_effort"] == "medium"
        assert btw_calls[1]["max_tokens"] >= 4096
        assert btw_calls[1]["reasoning_effort"] == "medium"

        repair_calls: list[dict[str, Any]] = []
        valid_html = (
            "<!doctype html><html lang='zh-CN'><head><meta charset='utf-8'>"
            "<style>body{font-family:'PingFang SC','Microsoft YaHei',sans-serif;}</style>"
            "</head><body><label for='v'>v0</label><input id='v' type='range' min='1' max='10' value='5'>"
            "<button id='r'>重置</button><script>document.getElementById('r').onclick=()=>{};</script></body></html>"
        )

        async def _fake_repair_complete(prompt: str, system_prompt: str = "", **kwargs: Any) -> str:
            repair_calls.append(dict(kwargs))
            if len(repair_calls) == 1:
                return ""
            return valid_html

        monkeypatch.setattr(btw_service, "complete", _fake_repair_complete)
        repaired = await btw_service.answer_btw_question(
            question="Fix ReferenceError in projectile widget",
            context_excerpt="<html><body><script>boom()</script></body></html>",
            frame_id=btw_service._VISUAL_REPAIR_FRAME_ID,
            language="zh",
        )
        assert repaired["status"] == "ok"
        assert "Microsoft YaHei" not in repaired["answer"]
        assert 'name="viewport"' in repaired["answer"]
        assert len(repair_calls) == 2
        assert repair_calls[0]["max_tokens"] >= 8192
        assert repair_calls[0]["max_retries"] == 1
        assert repair_calls[0]["reasoning_effort"] == "medium"
        assert repair_calls[1]["max_tokens"] >= 12288
        assert repair_calls[1]["reasoning_effort"] == "medium"
    finally:
        reset_scoped_llm_config(tok)


@pytest.mark.asyncio
async def test_p0_1_visual_repair_recovers_single_arg_move_to_via_llm_retry_and_static_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """P0-1 regression: __lucern_visual_repair__ must survive prose/fence/JSON output,
    forward error stack + anchor_excerpt, retry validation errors once, and rescue
    complete single-arg ctx.moveTo(x) widgets deterministically even if LLM fails."""
    broken_mvt_html = (
        "<!doctype html><html lang='zh-CN'><head><meta charset='utf-8'></head>"
        "<body><canvas id='cv' width='400' height='240'></canvas>"
        "<label for='c'>c</label><input id='c' type='range' min='0' max='1' value='0.5'>"
        "<button id='rst'>重置</button>"
        "<script>"
        "const cv = document.getElementById('cv'); const ctx = cv.getContext('2d');"
        "function draw(){ const x = 40; ctx.moveTo(x); ctx.lineTo(320, 80); ctx.stroke(); }"
        "document.getElementById('rst').onclick = draw; draw();"
        "</script></body></html>"
    )
    clean_repaired_html = (
        "<!doctype html><html lang='zh-CN'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width, initial-scale=1'></head>"
        "<body><canvas id='cv' width='400' height='240'></canvas>"
        "<label for='c'>c</label><input id='c' type='range' min='0' max='1' value='0.5'>"
        "<button id='rst'>重置</button>"
        "<script>"
        "const cv = document.getElementById('cv'); const ctx = cv.getContext('2d');"
        "function draw(){ ctx.beginPath(); ctx.moveTo(40, 180); ctx.lineTo(320, 80); ctx.stroke(); }"
        "document.getElementById('rst').onclick = draw; draw();"
        "</script></body></html>"
    )

    # Case 1: LLM returns invalid snippet on attempt 1, then prose-wrapped fenced HTML on validation-feedback retry
    prompts_seen: list[str] = []

    async def _retry_complete(prompt: str, system_prompt: str = "", **kwargs: Any) -> str:
        prompts_seen.append(prompt)
        assert "ctx.moveTo(x, y)" in system_prompt
        if len(prompts_seen) == 1:
            return "<div>incomplete fragment without script or reset</div>"
        return f"已修复 Canvas moveTo 双参调用：\n```\n{clean_repaired_html}\n```"

    monkeypatch.setattr(btw_service, "complete", _retry_complete)
    res_llm = await btw_service.answer_btw_question(
        question=(
            "Fix sandboxed HTML widget '拉格朗日中值定理'. Observed error: "
            "Uncaught TypeError: Failed to execute 'moveTo' on 'CanvasRenderingContext2D': "
            "2 arguments required, but only 1 present."
        ),
        context_excerpt=broken_mvt_html,
        derivation_anchor="Line 12:28 | TypeError at draw (about:srcdoc:12:28)",
        anchor_excerpt="/* extra draw helper context */",
        frame_id=btw_service._VISUAL_REPAIR_FRAME_ID,
        language="zh",
    )
    assert res_llm["status"] == "ok"
    assert res_llm["source"] == "llm"
    assert "ctx.moveTo(40, 180)" in res_llm["answer"]
    assert len(prompts_seen) == 2
    assert "Line 12:28" in prompts_seen[0]
    assert "extra draw helper context" in prompts_seen[0]
    assert "failed validation" in prompts_seen[1].lower()

    # Case 2: LLM raises TimeoutError/RuntimeError -> deterministic static fallback still rescues single-arg moveTo
    async def _failing_complete(*args: Any, **kwargs: Any) -> str:
        raise RuntimeError("upstream timeout")

    monkeypatch.setattr(btw_service, "complete", _failing_complete)
    res_static = await btw_service.answer_btw_question(
        question="Fix moveTo TypeError in MVT widget",
        context_excerpt=broken_mvt_html,
        frame_id=btw_service._VISUAL_REPAIR_FRAME_ID,
        language="zh",
    )
    assert res_static["status"] == "ok"
    assert res_static["source"] == "fallback"
    assert '__dtSafeCanvasPt(ctx,"moveTo",x)' in res_static["answer"]
    assert "ctx.beginPath()" in res_static["answer"]
    assert 'name="viewport"' in res_static["answer"]

    # Case 3: Non-fixable broken snippet under LLMConfigError still reports no_llm_configured cleanly
    async def _no_llm(*args: Any, **kwargs: Any) -> str:
        raise LLMConfigError("no active model")

    monkeypatch.setattr(btw_service, "complete", _no_llm)
    res_unfixable = await btw_service.answer_btw_question(
        question="Fix ReferenceError in widget",
        context_excerpt="<html><body><script>boom()</script></body></html>",
        frame_id=btw_service._VISUAL_REPAIR_FRAME_ID,
        language="zh",
    )
    assert res_unfixable["status"] == "no_llm_configured"
    assert res_unfixable["answer"] == ""

    # Case 4: Shared total repair deadline prevents second retry when remaining budget is exhausted
    call_count = 0
    real_perf = btw_service.time.perf_counter
    fake_now = [1000.0]

    async def _slow_invalid_complete(*args: Any, **kwargs: Any) -> str:
        nonlocal call_count
        call_count += 1
        # Simulate first LLM call consuming 80s of the 85s shared deadline
        fake_now[0] += 80.0
        return "<div>still broken fragment</div>"

    monkeypatch.setattr(btw_service, "complete", _slow_invalid_complete)
    monkeypatch.setattr(btw_service.time, "perf_counter", lambda: fake_now[0])
    try:
        res_budget_capped = await btw_service.answer_btw_question(
            question="Fix widget crash",
            context_excerpt="<html><body><script>boom()</script></body></html>",
            frame_id=btw_service._VISUAL_REPAIR_FRAME_ID,
            language="zh",
        )
    finally:
        monkeypatch.setattr(btw_service.time, "perf_counter", real_perf)
    assert call_count == 1
    assert res_budget_capped["status"] == "error"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "question", ["读一读第 2 页，观测代号是什么？", "What does page 2 say?", "Explain [p.2]."]
)
async def test_btw_reads_requested_page_instead_of_open_page(tmp_path, monkeypatch, question):
    material = "abcdef1234567890"
    units = tmp_path / material / "units"
    units.mkdir(parents=True)
    (units / "0001.txt").write_text("OPEN_PAGE", encoding="utf8")
    (units / "0002.txt").write_text("REQUESTED_PAGE", encoding="utf8")
    captured = []

    async def complete(prompt: str, **kwargs):
        captured.append(prompt)
        return "REQUESTED_PAGE [p.2]"

    monkeypatch.setattr(btw_service, "complete", complete)
    opts = dict(question=question, locator=1, material_id=material, reading_root=tmp_path)
    await btw_service.answer_btw_question(**opts)
    assert "REQUESTED_PAGE" in captured[0] and "[p.2]" in captured[0]
    assert "OPEN_PAGE" not in captured[0]
    stream = btw_service.stream_btw_question(**opts)
    try:
        meta = await anext(stream)
        assert meta["data"]["locator"] == 2
    finally:
        await stream.aclose()


def test_btw_readonly_material_obeys_learning_access(tmp_path, monkeypatch):
    from deeptutor.multi_user import learning_access

    material = "abcdef1234567890"
    units = tmp_path / material / "units"
    units.mkdir(parents=True)
    (units / "0001.txt").write_text("PRIVATE", encoding="utf8")
    monkeypatch.setattr(learning_access, "learning_material_allowed", lambda _: False)
    text, _ = btw_service._read_material_page_context(material, 1, reading_root=tmp_path)
    assert not text
