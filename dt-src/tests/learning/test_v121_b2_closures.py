"""Backend regression tests for v1.2.1 Route B2 closures:
1. TurnRequest & request snapshot metadata accept and preserve `data_saver_mode`
   (both top-level and inside `config`).
2. Scanned-PDF redirect fallback and `kb_files` tool call strictly suppress raw
   scanned page images & VLM OCR when `data_saver_mode=True` or `pedagogy_stage=feynman_invite`.
3. All 5 advanced FSRS endpoints expose `x-contract-surface: browser` in OpenAPI.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from deeptutor.agents.loop.pipeline import AgenticLoopPipeline
from deeptutor.core.context import UnifiedContext
from deeptutor.core.turn_request import TurnRequest
from deeptutor.services.session._turn_runtime_shared import _request_snapshot_metadata


def test_turn_request_and_snapshot_preserve_data_saver_mode() -> None:
    req_top = TurnRequest(content="解释条件概率", data_saver_mode=True)
    assert req_top.data_saver_mode is True
    assert req_top.to_payload()["data_saver_mode"] is True

    req_cfg = TurnRequest(content="解释条件概率", config={"data_saver_mode": True})
    assert req_cfg.config["data_saver_mode"] is True

    meta = _request_snapshot_metadata(
        payload={"data_saver_mode": True, "strict_answer_review": False},
        content="解释条件概率",
        capability="chat",
        config={},
        attachments=[],
        notebook_references=[],
        history_references=[],
        partner_group_references=[],
        question_notebook_references=[],
        book_references=[],
        reading_references=[],
        persona="",
        memory_references=[],
        llm_selection=None,
    )
    assert meta["request_snapshot"]["dataSaverMode"] is True


@pytest.mark.asyncio
async def test_scanned_redirect_and_kb_files_suppress_images_under_data_saver_and_feynman() -> None:
    pipeline = AgenticLoopPipeline.__new__(AgenticLoopPipeline)
    pipeline.language = "zh"
    pipeline.event_source = "chat"
    pipeline.event_stage = "answer"
    pipeline.binding = "siliconflow"
    pipeline.model = "deepseek-ai/DeepSeek-V4.1-Flash"
    pipeline.llm_config = SimpleNamespace(metadata={"capabilities": {"vision": True}})
    pipeline._prompts = {}

    redirect = {
        "toc_status": "matched",
        "next_tool_call": {
            "tool": "kb_files",
            "action": "read_pages",
            "kb_name": "prob_kb",
            "source_path": "book.pdf",
            "start_page": 18,
            "end_page": 20,
            "include_page_images": True,
        },
    }

    fake_rag_result = {
        "success": True,
        "metadata": {
            "evidence_status": "scanned_redirect",
            "scanned_redirect": redirect,
        },
    }

    async def fake_execute_tool(*_args, **_kwargs):
        return fake_rag_result

    pipeline._execute_tool_call = fake_execute_tool  # type: ignore[method-assign]
    stream = MagicMock()

    # 1. Under data_saver_mode=True, fallback notice MUST NOT suggest include_page_images=True
    ctx_saver = UnifiedContext(
        user_message="怎么理解全概率公式",
        session_id="s_saver",
        metadata={"data_saver_mode": True},
    )
    with patch(
        "deeptutor.agents.loop.pipeline._prefetch_scanned_redirect_pages",
        new=AsyncMock(return_value=None),
    ):
        res = await pipeline._seed_search_one_kb(
            "prob_kb",
            "怎么理解全概率公式",
            stream,
            single_kb=True,
            context=ctx_saver,
        )
    assert res is not None
    notice_saver, sources_saver = res
    assert sources_saver == []
    assert "省流模式" in notice_saver
    assert "include_page_images" not in notice_saver

    # 2. Under feynman_invite, fallback notice MUST NOT suggest include_page_images=True
    ctx_feynman = UnifiedContext(
        user_message="怎么理解条件概率",
        session_id="s_feynman",
        metadata={"pedagogy_stage": "feynman_invite"},
    )
    with patch(
        "deeptutor.agents.loop.pipeline._prefetch_scanned_redirect_pages",
        new=AsyncMock(return_value=None),
    ):
        res_f = await pipeline._seed_search_one_kb(
            "prob_kb",
            "怎么理解条件概率",
            stream,
            single_kb=True,
            context=ctx_feynman,
        )
    assert res_f is not None
    notice_f, _ = res_f
    assert "费曼热身" in notice_f
    assert "include_page_images" not in notice_f


def test_five_advanced_fsrs_routes_registered_on_browser_surface() -> None:
    from deeptutor.api.routers.practice.closed_loop_routes import router

    expected = {
        "/fsrs-profile/easy-days",
        "/fsrs-profile/schedule-break",
        "/fsrs-profile/disperse-siblings",
        "/fsrs-profile/hard-remedy",
        "/fsrs-profile/hard-remedy/undo",
    }
    found = {}
    for route in router.routes:
        path = getattr(route, "path", "")
        if path in expected:
            found[path] = (getattr(route, "openapi_extra", None) or {}).get("x-contract-surface")
    assert set(found) == expected
    assert all(surface == "browser" for surface in found.values())


def test_apkg_export_scrubs_local_paths_from_tags_deck_sfld_and_metadata(tmp_path) -> None:
    """Real-machine regression: local host paths in kc_tag / deck_name / source must never leak into collection.anki2."""
    import io
    import re
    import sqlite3
    import zipfile

    from deeptutor.services.practice.exporter import build_apkg_bytes

    rows = [
        {
            "id": 901,
            "question": r"Check path C:\Users\alice\Desktop\q.pdf",
            "question_type": "short_answer",
            "options": {},
            "correct_answer": "42",
            "explanation": "See /Users/bob/notes.md and /home/carol/hw.tex",
            "citation": r"C:\Users\alice\Documents\book.pdf · p.12",
            "kc_tag": r"C:\Users\alice\Desktop\secret_notes",
            "source": "/Users/bob/Library/secret.pdf",
            "origin_ref": "/home/carol/private/ref",
            "material_title": r"C:\Users\alice\Desktop\secret_notes.pdf",
            "deck_name": r"C:\Users\alice\Desktop\Deck",
            "lapses": 0,
        }
    ]
    apkg = build_apkg_bytes(rows, deck_name=r"C:\Users\alice\Desktop\TopDeck")
    with zipfile.ZipFile(io.BytesIO(apkg), "r") as zf:
        anki_bytes = zf.read("collection.anki2")
    raw_text = anki_bytes.decode("latin1")
    for pat in (r"C:\\Users\\", r"C:/Users/", r"/Users/", r"/home/"):
        assert not re.search(pat, raw_text, re.I), f"Path pattern {pat!r} leaked into collection.anki2"

    db_file = tmp_path / "check.anki2"
    db_file.write_bytes(anki_bytes)
    with sqlite3.connect(db_file) as conn:
        tags, flds, sfld = conn.execute("SELECT tags, flds, sfld FROM notes").fetchone()
    assert "secret_notes" in tags
    assert "Users" not in tags and "Users" not in flds and "Users" not in str(sfld)


def test_practice_question_schema_accepts_image_occlusion_options_dict() -> None:
    """Real-machine regression: accepted image-occlusion cards store a dict under options['__lucern_image_occlusion__']."""
    from deeptutor.api.routers.practice.shared import PracticeQuestion

    payload = {
        "entry": {
            "id": 1,
            "question": "Recall masked label",
            "question_type": "image_occlusion",
            "options": {
                "__lucern_image_occlusion__": {
                    "image_data_url": "data:image/png;base64,iVBORw0KGgo=",
                    "boxes": [{"id": "b1", "x0": 0.1, "y0": 0.1, "x1": 0.3, "y1": 0.3, "label": "A"}],
                    "active_box_id": "b1",
                    "mode": "hide_all_guess_one",
                }
            },
            "created_at": 1700000000.0,
            "updated_at": 1700000000.0,
        },
        "state": {"version": 1, "review_count": 0, "is_mistake": False, "due_at": 1700000000.0},
    }
    validated = PracticeQuestion.model_validate(payload)
    assert "__lucern_image_occlusion__" in validated.entry.options
    assert isinstance(validated.entry.options["__lucern_image_occlusion__"], dict)


def test_easy_days_dry_run_does_not_persist_config_while_apply_does(tmp_path) -> None:
    """Preview (dry_run=True) must never mutate persisted Easy Days preferences on disk."""
    import sqlite3

    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from deeptutor.api.routers.practice.closed_loop_routes import router
    from deeptutor.services.practice.scheduler import get_easy_days_config
    from deeptutor.services.practice.storage import initialize_practice
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore

    store = SQLiteSessionStore(tmp_path / "chat.db")
    with sqlite3.connect(store.db_path) as conn:
        initialize_practice(conn)
    target_file = tmp_path / "study_target.json"
    app = FastAPI()
    app.include_router(router, prefix="/api/question-notebook/practice")
    client = TestClient(app)

    with (
        patch(
            "deeptutor.api.routers.practice.closed_loop_routes.get_sqlite_session_store",
            return_value=store,
        ),
        patch(
            "deeptutor.services.cognition.preferences.get_sqlite_session_store",
            return_value=store,
        ),
        patch(
            "deeptutor.services.practice.scheduler._study_target_path",
            return_value=target_file,
        ),
    ):
        before = get_easy_days_config()
        assert before["active"] is False

        r_preview = client.post(
            "/api/question-notebook/practice/fsrs-profile/easy-days",
            json={
                "weekday_weights": [1.0, 1.0, 1.0, 1.0, 1.0, 0.5, 0.0],
                "apply_now": True,
                "dry_run": True,
            },
        )
        assert r_preview.status_code == 200
        assert r_preview.json()["easy_days"]["active"] is True
        # Persisted config MUST remain untouched after dry-run preview
        after_preview = get_easy_days_config()
        assert after_preview["active"] is False
        assert tuple(after_preview["weekday_weights"]) == (1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0)

        r_apply = client.post(
            "/api/question-notebook/practice/fsrs-profile/easy-days",
            json={
                "weekday_weights": [1.0, 1.0, 1.0, 1.0, 1.0, 0.5, 0.0],
                "apply_now": True,
                "dry_run": False,
            },
        )
        assert r_apply.status_code == 200
        after_apply = get_easy_days_config()
        assert after_apply["active"] is True
        assert tuple(after_apply["weekday_weights"]) == (1.0, 1.0, 1.0, 1.0, 1.0, 0.5, 0.0)


def test_fsrs_profile_exposes_latest_undoable_batch_id_across_reloads(tmp_path) -> None:
    """After applying a Hard-misuse remedy, GET /fsrs-profile must keep exposing latest_undoable_batch_id until undone."""
    import json
    import sqlite3
    import time

    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from deeptutor.api.routers.practice.closed_loop_routes import router
    from deeptutor.services.practice.storage import initialize_practice
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore

    store = SQLiteSessionStore(tmp_path / "chat.db")
    now = time.time()
    with sqlite3.connect(store.db_path) as conn:
        initialize_practice(conn)
        conn.execute(
            "INSERT INTO notebook_entries (id, origin_ref, question_id, question, question_type, options_json, correct_answer, explanation, created_at, updated_at) "
            "VALUES (1, 'ref-1', 'q-1', 'Q1', 'short_answer', '{}', 'A', '', ?, ?)",
            (now - 86400 * 20, now - 86400 * 20),
        )
        # Seed 35 reviews (>= MIN_REVIEWS_FOR_HARD_DRIFT=30) with heavy contradictory Hard ratings to trigger drift
        for i in range(20):
            ts = now - 86400 * 15 + i * 3600
            conn.execute(
                "INSERT INTO practice_review_events (entry_id, answer, rating, reviewed_at, outcome_json, hint_level_used, answer_revealed) "
                "VALUES (1, 'wrong', 'hard', ?, ?, 2, 1)",
                (ts, json.dumps({"correct": False, "rating": "hard"})),
            )
        for i in range(15):
            ts = now - 86400 * 10 + i * 3600
            conn.execute(
                "INSERT INTO practice_review_events (entry_id, answer, rating, reviewed_at, outcome_json, hint_level_used, answer_revealed) "
                "VALUES (1, 'A', 'good', ?, ?, 0, 0)",
                (ts, json.dumps({"correct": True, "rating": "good"})),
            )
        conn.commit()

    app = FastAPI()
    app.include_router(router, prefix="/api/question-notebook/practice")
    client = TestClient(app)

    with (
        patch(
            "deeptutor.api.routers.practice.closed_loop_routes.get_sqlite_session_store",
            return_value=store,
        ),
        patch(
            "deeptutor.services.cognition.preferences.get_sqlite_session_store",
            return_value=store,
        ),
        patch(
            "deeptutor.services.practice.scheduler._study_target_path",
            return_value=tmp_path / "study_target.json",
        ),
    ):
        prof1 = client.get("/api/question-notebook/practice/fsrs-profile").json()
        drift1 = prof1["hard_misuse_drift"]
        assert drift1["detected"] is True
        assert drift1["latest_undoable_batch_id"] is None
        win = drift1["recommended_window"]

        r_apply = client.post(
            "/api/question-notebook/practice/fsrs-profile/hard-remedy",
            json={"start_ts": win["start_ts"], "end_ts": win["end_ts"], "dry_run": False},
        )
        assert r_apply.status_code == 200
        batch_id = r_apply.json()["batch_id"]
        assert batch_id

        # Simulate page reload: GET /fsrs-profile now sees detected=False, but latest_undoable_batch_id persists!
        prof2 = client.get("/api/question-notebook/practice/fsrs-profile").json()
        assert prof2["hard_misuse_drift"]["detected"] is False
        assert prof2["hard_misuse_drift"]["latest_undoable_batch_id"] == batch_id

        r_undo = client.post(
            "/api/question-notebook/practice/fsrs-profile/hard-remedy/undo",
            json={"batch_id": batch_id},
        )
        assert r_undo.status_code == 200
        assert r_undo.json()["ok"] is True

        prof3 = client.get("/api/question-notebook/practice/fsrs-profile").json()
        assert prof3["hard_misuse_drift"]["latest_undoable_batch_id"] is None
        assert prof3["hard_misuse_drift"]["detected"] is True


def test_exporter_scrubs_edge_paths_and_filters_occlusion_options() -> None:
    """All exporters must scrub file:///Users, double-backslash, colon-prefixed paths and ignore occlusion option dicts."""
    import base64
    import io
    import zipfile

    from PIL import Image

    from deeptutor.services.practice.exporter import (
        _scrub_export_privacy_paths,
        build_apkg_bytes,
        build_blank_self_test_html,
        build_blank_self_test_markdown,
        build_csv_export,
        build_markdown_export,
    )

    for raw in (
        "file:///Users/secret_alice_99/secret.pdf",
        "file:///home/secret_bob_99/notes.md",
        r"C:\\Users\\secret_alice_99\\secret.pdf",
        r"path:C:\Users\secret_alice_99\secret.pdf",
    ):
        scrubbed = _scrub_export_privacy_paths(raw)
        assert "secret_alice_99" not in scrubbed.lower()
        assert "secret_bob_99" not in scrubbed.lower()
        assert "users" not in scrubbed.lower()
        assert "/home/" not in scrubbed.lower()

    buf = io.BytesIO()
    Image.new("RGB", (32, 32), (120, 160, 200)).save(buf, format="PNG")
    b64 = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()

    rows = [
        {
            "id": 1,
            "question": "Choice with unsafe image option",
            "question_type": "single_choice",
            "options": {"A": "![x](file:///C:/Users/secret_alice_99/secret_opt.png)", "B": "ok"},
            "correct_answer": "B",
            "explanation": "See file:///Users/secret_alice_99/book.pdf",
            "citation": r"path:C:\Users\secret_alice_99\book.pdf",
            "kc_tag": "t1",
            "lapses": 0,
        },
        {
            "id": 2,
            "question": "<img src='file:///C:/Users/secret_alice_99/secret_occ.png'>",
            "question_type": "image_occlusion",
            "options": {
                "__lucern_image_occlusion__": {
                    "image_data_url": b64,
                    "boxes": [{"id": "b1", "x0": 0.1, "y0": 0.1, "x1": 0.4, "y1": 0.4, "label": "Node"}],
                    "active_box_id": "b1",
                    "mode": "hide_all_guess_one",
                }
            },
            "correct_answer": "Node",
            "explanation": r"Ref C:\\Users\\secret_alice_99\\diagram.pdf",
            "citation": "file:///home/secret_bob_99/diagram.pdf",
            "kc_tag": "occ",
            "lapses": 0,
        },
    ]

    apkg = build_apkg_bytes(rows)
    with zipfile.ZipFile(io.BytesIO(apkg), "r") as zf:
        raw_anki = zf.read("collection.anki2").decode("latin1")
    for leak in ("secret_alice_99", "secret_bob_99", "users", "/home/", "file:///"):
        assert leak not in raw_anki.lower(), f"Leaked {leak!r} into collection.anki2"

    for out in (
        build_markdown_export(rows),
        build_csv_export(rows),
        build_blank_self_test_markdown(rows),
        build_blank_self_test_html(rows, include_qr=False),
    ):
        assert "__lucern_image_occlusion__" not in out
        assert "secret_alice_99" not in out.lower()
        assert "secret_bob_99" not in out.lower()


@pytest.mark.asyncio
async def test_request_preparer_explicit_false_data_saver_override_clears_config() -> None:
    """Explicit data_saver_mode=False override on regenerate must clear True inherited in config."""
    from deeptutor.services.session.turns.request_preparer import TurnRequestPreparer

    captured: dict = {}

    async def fake_start_turn(payload, **_kwargs):
        captured["payload"] = payload
        return {"turn_id": "t2"}, {"session_id": "s1"}

    preparer = TurnRequestPreparer.__new__(TurnRequestPreparer)
    preparer.store = SimpleNamespace(
        get_session=AsyncMock(return_value={"session_id": "s1", "preferences": {"language": "zh"}}),
        get_active_turn=AsyncMock(return_value=None),
        get_last_message=AsyncMock(
            return_value={
                "id": 10,
                "role": "user",
                "content": "hello",
                "metadata": {
                    "request_snapshot": {
                        "capability": "chat",
                        "dataSaverMode": True,
                        "config": {"data_saver_mode": True},
                    }
                },
            }
        ),
    )
    preparer.start_turn = fake_start_turn  # type: ignore[method-assign]

    await preparer.regenerate_last_turn(
        "s1",
        overrides={
            "replay_snapshot": True,
            "data_saver_mode": False,
            "config": {"data_saver_mode": True},
        },
    )
    assert captured["payload"]["config"]["data_saver_mode"] is False


def test_prepare_problem_spec_preserves_embedded_blank_slot_keys_and_grades_l2_roundtrip() -> None:
    """Embedded matrix & formula blank dict options must preserve slot keys across _prepare_problem_spec
    and grade end-to-end through StepScaffoldRuntime (sympy_matrix + formula prefix + L2 exam_variants)."""
    from deeptutor.learning.models import (
        KnowledgePoint,
        LearningModule,
        LearningProgress,
        ProblemStepSpec,
        StepHintLevel,
        StepScaffoldProblemSpec,
    )
    from deeptutor.services.practice.step_scaffold_runtime import (
        StepScaffoldRuntime,
        _prepare_problem_spec,
    )

    spec = StepScaffoldProblemSpec(
        problem_id="prob_embedded_b2",
        atlas_kc_id="u_linalg.u02.t03.s2",
        subject_id="u_linalg",
        stem_zh="已知对角矩阵特征值为 1 与 2，且条件概率为 1/3。",
        final_answer="1/3",
        steps=[
            ProblemStepSpec(
                step_id="s1",
                step_index=1,
                kc_id="u_linalg.u02.t03.s2",
                prompt_zh=r"填写对角矩阵：$A = \begin{bmatrix} {{m11}} & 0 \\ 0 & {{m22}} \end{bmatrix}$。",
                action_zh="主对角线依次填 1 与 2",
                why_zh="特征值位于主对角线上",
                answer_type="symbolic",
                expected_answer=r"$\begin{pmatrix} 1 & 0 \\ 0 & 2 \end{pmatrix}$",
                options={"m11": "1 | 2 | 0", "m22": "2 | -1 | 3"},
                hints=[StepHintLevel(level=1, kind="text_hint", prompt_zh="对角元为 1 和 2")],
            ),
            ProblemStepSpec(
                step_id="s2",
                step_index=2,
                kc_id="u_linalg.u02.t03.s2",
                prompt_zh=r"求条件概率：$P(B|A) = {{ans}}$",
                action_zh="约分得 1/3",
                why_zh="条件概率定义",
                answer_type="symbolic",
                expected_answer="1/3",
                options={"ans": "1/3 | 1/2 | 2/3"},
                hints=[StepHintLevel(level=1, kind="text_hint", prompt_zh="0.2 / 0.6 = 1/3")],
            ),
            ProblemStepSpec(
                step_id="s3_choice",
                step_index=3,
                kc_id="u_linalg.u02.t03.s2",
                prompt_zh="选择正确结论",
                action_zh="选 A",
                why_zh="常规选择题仍应按 A/B 映射",
                answer_type="choice",
                expected_answer="A",
                options={"A": "正确结论", "B": "干扰项"},
                hints=[StepHintLevel(level=1, kind="text_hint", prompt_zh="核对定义")],
            ),
        ],
    )

    prepared, kmaps = _prepare_problem_spec(spec, seed=7)
    # Embedded blank steps keep exact slot keys (NEVER overwritten to A/B) and all pipe choices
    assert isinstance(prepared.steps[0].options, dict)
    assert set(prepared.steps[0].options.keys()) == {"m11", "m22"}
    assert {c.strip() for c in prepared.steps[0].options["m11"].split("|")} == {"1", "2", "0"}
    assert {c.strip() for c in prepared.steps[0].options["m22"].split("|")} == {"2", "-1", "3"}
    assert isinstance(prepared.steps[1].options, dict)
    assert set(prepared.steps[1].options.keys()) == {"ans"}
    assert {c.strip() for c in prepared.steps[1].options["ans"].split("|")} == {"1/3", "1/2", "2/3"}
    # Regular choice step still uses standard A/B shuffling
    assert isinstance(prepared.steps[2].options, dict)
    assert set(prepared.steps[2].options.keys()) == {"A", "B"}
    assert "s3_choice" in kmaps
    assert "s1" not in kmaps and "s2" not in kmaps

    # Full L2 runtime round-trip with matrix + formula blank steps -> real exam_variants
    l2_spec = spec.model_copy(update={"steps": spec.steps[:2]})
    progress = LearningProgress(
        book_id="path_b2_embedded",
        name="B2 Embedded Test",
        atlas_subject_id="u_linalg",
        modules=[
            LearningModule(
                id="u02",
                name="Unit 2",
                order=1,
                knowledge_points=[
                    KnowledgePoint(
                        id="u_linalg.u02.t03.s2",
                        name="Matrix",
                        type="procedure",
                        module_id="u02",
                        atlas_kc_id="u_linalg.u02.t03.s2",
                        subject_id="u_linalg",
                    )
                ],
            )
        ],
    )
    runtime = StepScaffoldRuntime()
    started_l1 = runtime.start_session(
        path_id="path_b2_embedded",
        atlas_kc_id="u_linalg.u02.t03.s2",
        mode="L1",
        seed=0,
        language="zh",
        progress=progress,
        problem_spec=l2_spec,
    )
    sid_l1 = started_l1["session_id"]
    assert set(started_l1["steps"][0]["options"].keys()) == {"m11", "m22"}
    assert set(started_l1["steps"][1]["options"].keys()) == {"ans"}

    # Wrong matrix rejected on L1
    bad_mat = runtime.submit_step(
        session_id=sid_l1,
        step_id="s1",
        answer=r"A = \begin{bmatrix}2 & 0 \\ 0 & 2\end{bmatrix}",
        language="zh",
        progress=progress,
    )
    assert bad_mat["is_correct"] is False
    assert bad_mat["grading_tier"] == "sympy_matrix"

    # Clean L2 session passes independently and attaches 3 exam variants
    started_l2 = runtime.start_session(
        path_id="path_b2_embedded",
        atlas_kc_id="u_linalg.u02.t03.s2",
        mode="L2",
        seed=1,
        language="zh",
        progress=progress,
        problem_spec=l2_spec,
    )
    sid = started_l2["session_id"]

    # Correct matrix accepted
    ok_mat = runtime.submit_step(
        session_id=sid,
        step_id="s1",
        answer=r"A = \begin{bmatrix}1 & 0 \\ 0 & 2\end{bmatrix}",
        confidence="certain",
        language="zh",
        progress=progress,
    )
    assert ok_mat["is_correct"] is True
    assert ok_mat["grading_tier"] == "sympy_matrix"

    # Correct formula blank completes L2 and attaches 3 exam variants
    ok_form = runtime.submit_step(
        session_id=sid,
        step_id="s2",
        answer="P(B|A) = 1/3",
        confidence="certain",
        language="zh",
        progress=progress,
    )
    assert ok_form["is_correct"] is True
    assert ok_form["session_completed"] is True
    assert ok_form["independent_pass"] is True
    assert len((ok_form.get("exam_variants") or {}).get("variants") or []) == 3


def test_embedded_blank_pipe_math_lhs_grading_and_matrix_row_spacing():
    """Pipe-delimited options preserve P(B|A)/|x|/\\{...\\}, matching formula LHS unwraps cleanly, and \\\\[4pt] parses."""
    import random

    from deeptutor.services.practice.step_scaffold_runtime import (
        _grade_step_answer,
        _prepare_embedded_blank_options,
        _split_embedded_blank_choices,
    )

    # 1. Pipe splitting never shatters conditional probability, absolute values, or set-builder braces
    assert _split_embedded_blank_choices("P(B|A) | P(A|B) | P(B)") == ["P(B|A)", "P(A|B)", "P(B)"]
    assert _split_embedded_blank_choices("P(B|A)|P(A|B)|P(B)") == ["P(B|A)", "P(A|B)", "P(B)"]
    assert _split_embedded_blank_choices("|x| | -|x| | x") == ["|x|", "-|x|", "x"]
    assert _split_embedded_blank_choices(r"\{x | x > 0\} | \{x | x < 0\}") == [
        r"\{x | x > 0\}",
        r"\{x | x < 0\}",
    ]
    shuffled = _prepare_embedded_blank_options(
        {"expr": "P(B|A) | P(A|B) | P(B)", "abs": "|x| | -|x| | x"},
        random.Random(7),
    )
    assert set(_split_embedded_blank_choices(shuffled["expr"])) == {"P(B|A)", "P(A|B)", "P(B)"}
    assert set(_split_embedded_blank_choices(shuffled["abs"])) == {"|x|", "-|x|", "x"}

    # 2. Matching safe LHS labels unwrap for symbolic equivalence (and reject mismatched LHS)
    for exp, ans, atype, want in (
        ("P(B|A) = 1/3", r"P(B|A) = \frac{1}{3}", "symbolic", True),
        ("P(B|A) = 1/3", "P(B|A) = 2/6", "symbolic", True),
        ("P(B|A) = 1/3", r"P(B|A) = \frac{1}{3}", "equation", True),
        ("x = 1/3", r"x = \frac{1}{3}", "equation", True),
        ("P(B|A) = 1/3", "P(A|B) = 1/3", "symbolic", False),
        (r"\begin{bmatrix}1 & 0 \\ 0 & 2\end{bmatrix}", r"\begin{bmatrix}1 & 0 \\[4pt] 0 & 2\end{bmatrix}", "symbolic", True),
    ):
        res = _grade_step_answer(
            expected_answer=exp,
            user_answer=ans,
            answer_type=atype,
            options={},
            distractor_misconceptions={"P(B|A) = 1/2": "up_cond_vs_joint_swap"},
            step_checker="",
            kc_default_checker="",
            kc_default_plugin="",
            subject_id="u_prob",
            prompt_zh="",
            language="zh",
        )
        assert res.is_correct is want, f"exp={exp!r} ans={ans!r} type={atype} -> {res}"

    # 3. Distractor mapping still triggers when LHS matches after unwrap
    wrong_distractor = _grade_step_answer(
        expected_answer="P(B|A) = 1/3",
        user_answer="P(B|A) = 1/2",
        answer_type="symbolic",
        options={},
        distractor_misconceptions={"P(B|A) = 1/2": "up_cond_vs_joint_swap"},
        step_checker="",
        kc_default_checker="",
        kc_default_plugin="",
        subject_id="u_prob",
        prompt_zh="",
        language="zh",
    )
    assert wrong_distractor.is_correct is False
    assert wrong_distractor.grading_tier == "stem_distractor"
    assert wrong_distractor.misconception_code == "up_cond_vs_joint_swap"


def test_fsrs_reset_and_refit_preserve_easy_days_and_hard_misuse_drift(tmp_path, monkeypatch):
    """POST /fsrs-profile/reset and /refit must return enriched easy_days & hard_misuse_drift."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from deeptutor.api.routers.practice import closed_loop_routes
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore

    data_dir = tmp_path / "data"
    user_dir = data_dir / "user"
    user_dir.mkdir(parents=True, exist_ok=True)
    db_path = user_dir / "chat_history.db"
    store = SQLiteSessionStore(db_path=db_path)

    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(data_dir))
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    monkeypatch.setattr(closed_loop_routes, "get_sqlite_session_store", lambda: store)

    app = FastAPI()
    app.include_router(closed_loop_routes.router, prefix="/api/question-notebook/practice")
    client = TestClient(app)

    r_ed = client.post(
        "/api/question-notebook/practice/fsrs-profile/easy-days",
        json={"weekday_weights": [1, 1, 1, 1, 1, 0.5, 0], "apply_now": False, "dry_run": False},
    )
    assert r_ed.status_code == 200
    assert r_ed.json()["easy_days"]["weekday_weights"] == [1.0, 1.0, 1.0, 1.0, 1.0, 0.5, 0.0]

    for route in ("/api/question-notebook/practice/fsrs-profile/reset", "/api/question-notebook/practice/fsrs-profile/refit"):
        resp = client.post(route)
        assert resp.status_code == 200
        body = resp.json()
        assert body["easy_days"]["weekday_weights"] == [1.0, 1.0, 1.0, 1.0, 1.0, 0.5, 0.0]
        assert isinstance(body["hard_misuse_drift"], dict)
        assert "latest_undoable_batch_id" in body["hard_misuse_drift"]


def test_exporter_scrubs_windows_extended_length_device_paths():
    """Windows extended-length paths (\\\\?\\C:\\Users\\...) must never leak in exports."""
    from deeptutor.services.practice.exporter import _scrub_export_privacy_paths

    for raw in (
        r"See \\?\C:\Users\alice\docs\prob.pdf p.12",
        r'JSON: {"path":"\\\\?\\C:\\Users\\alice\\AppData\\Local\\Lucern\\x.png"}',
        r"See //?/C:/Users/alice/docs/prob.pdf",
    ):
        cleaned = _scrub_export_privacy_paths(raw)
        low = cleaned.lower()
        assert "c:\\users" not in low
        assert "c:/users" not in low
        assert "alice" not in low





