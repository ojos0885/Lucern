"""Zero-pollution & full-corpus tests for Whiteboard 3-source compiler & Quick Check grader."""

from __future__ import annotations

import ast
from contextlib import closing
import gzip
import json
from pathlib import Path
import re
import sqlite3
import tempfile
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from deeptutor.api.contracts.responses.mastery import (
    QuickCheckGradeResponse,
    WhiteboardLessonDeckResponse,
)
from deeptutor.api.routers import mastery_path as mastery_router
from deeptutor.api.routers import reading_outcomes as outcomes_router
from deeptutor.learning import whiteboard_compiler
from deeptutor.learning.atlas import offline_tutor_store as store
from deeptutor.learning.models import (
    KnowledgePoint,
    KnowledgeType,
    LearningModule,
    LearningProgress,
    RepetitionState,
    SourceSliceRef,
)
from deeptutor.learning.storage import LearningStore
from deeptutor.learning.whiteboard_compiler import (
    MicroChartDataNormalizer,
    compile_whiteboard_deck,
    deck_to_sse_events,
)
from deeptutor.reading import ReadingStore
from deeptutor.reading.outcomes import OutcomeStore
from deeptutor.services.practice import quick_check_grader
from deeptutor.services.practice.quick_check_grader import grade_quick_check
from deeptutor.services.practice.storage import initialize_practice
from deeptutor.services.session.sqlite_store import SQLiteSessionStore
from deeptutor.services.storage.sqlite_conn import connect_sqlite

_PACKS_ROOT = Path(store.__file__).resolve().parent / "offline_packs"
_RAW_LATEX_SPOKEN_RE = re.compile(r"\$|\\[A-Za-z]+")


def _snapshot_sqlite(db_path: Path) -> dict[str, list[tuple[Any, ...]]]:
    with closing(connect_sqlite(f"{db_path.resolve().as_uri()}?mode=ro", uri=True)) as conn:
        tables = [
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
            ).fetchall()
        ]
        return {
            t: [tuple(r) for r in conn.execute(f'SELECT * FROM "{t}"').fetchall()]
            for t in tables
        }


def test_ast_layering_and_zero_pollution_imports() -> None:
    wb_src = Path(whiteboard_compiler.__file__).read_text(encoding="utf-8")
    wb_tree = ast.parse(wb_src)
    for node in ast.walk(wb_tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert not alias.name.startswith(("deeptutor.api", "fastapi", "electron"))
        elif isinstance(node, ast.ImportFrom) and node.module:
            assert not node.module.startswith(("deeptutor.api", "fastapi", "electron"))
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            # Exclude module docstring
            if node.lineno > 10:
                assert "default_symbol_bridges" not in node.value

    qc_src = Path(quick_check_grader.__file__).read_text(encoding="utf-8")
    qc_tree = ast.parse(qc_src)
    for node in ast.walk(qc_tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert "PracticeStore" not in alias.name
        elif isinstance(node, ast.ImportFrom) and node.module:
            assert "scheduler" not in node.module
            assert "learner_model" not in node.module
            assert not any("PracticeStore" in a.name for a in node.names)


def test_all_1209_real_2d_a3_rows_and_872_diagrams_v2_compile_zero_errors(tmp_path: Path) -> None:
    wb_shards = sorted((_PACKS_ROOT / "whiteboard_frames").glob("*.jsonl.gz"))
    assert len(wb_shards) == 10

    total_wb = 0
    for shard in wb_shards:
        with gzip.open(shard, "rt", encoding="utf-8") as fh:
            for line in fh:
                if not line.strip():
                    continue
                row = json.loads(line)
                total_wb += 1
                spec = MicroChartDataNormalizer.normalize(row.get("declarative_micro_chart"))
                assert spec.kind in {
                    "formula_anatomy_card",
                    "kpi_comparison_bar",
                    "causal_dependency_tree",
                    "function_micro_element",
                    "vector_force_diagram",
                    "matrix_grid_transform",
                    "contrast_pair_card",
                }
                kid = (row.get("sub_kc_ids") or [row.get("topic_id")])[0]
                deck = compile_whiteboard_deck(kid, path_id="sweep_path")
                validated = WhiteboardLessonDeckResponse.model_validate(deck.model_dump(by_alias=True))
                assert validated.source_mode == "offline_s2d_a3"
                assert validated.total_frames == len(validated.frames) >= 1
                for fr in validated.frames:
                    assert not _RAW_LATEX_SPOKEN_RE.search(fr.narration.spoken_narration_zh)

    assert total_wb == 1212

    diag_shards = sorted((_PACKS_ROOT / "diagrams_v2").glob("*.jsonl.gz"))
    assert len(diag_shards) == 10
    total_diag = 0
    seen_kcs: set[str] = set()
    fail_closed_kcs: set[str] = set()
    strict_pass_kcs: set[str] = set()
    strict_pass_rows = 0
    for shard in diag_shards:
        subject_id = shard.name[: -len(".jsonl.gz")]
        with gzip.open(shard, "rt", encoding="utf-8") as fh:
            for line in fh:
                if not line.strip():
                    continue
                row = json.loads(line)
                total_diag += 1
                kid = str(row.get("sub_kc_id") or row.get("atlas_kc_id") or "")
                seen_kcs.add(kid)
                try:
                    rendered = store.instantiate_diagram_v2_svg(row)
                except ValueError:
                    rendered = ""
                ok, _ = store.validate_diagram_v2_visual_quality(rendered) if rendered else (False, ["empty"])
                if ok:
                    strict_pass_rows += 1
                rec = store.get_diagram_v2(kid, require_visual_quality=False)
                if rec is not None:
                    assert "<svg" in rec["rendered_svg"].lower()
                else:
                    fail_closed_kcs.add(kid)
                strict_rec = store.get_diagram_v2(kid, require_visual_quality=True)
                if strict_rec is not None:
                    assert "<svg" in strict_rec["rendered_svg"].lower()
                    strict_pass_kcs.add(kid)
    assert total_diag >= 1137
    assert len(fail_closed_kcs) == 0
    assert strict_pass_rows == total_diag
    assert len(strict_pass_kcs) == len(seen_kcs) >= 1014

    # j_math.u08.t09.s1 now passes strict L1 visual quality while KitLab still wins priority
    zhao_rec = store.get_diagram_v2("j_math.u08.t09.s1", require_visual_quality=True)
    assert zhao_rec is not None and "<svg" in zhao_rec["rendered_svg"].lower()
    zhao_deck = compile_whiteboard_deck("j_math.u08.t09.s1", path_id="sweep_path")
    zhao_kinds = [b.kind for f in zhao_deck.frames for b in f.blocks]
    assert "kit_lab" in zhao_kinds and "diagram_svg" not in zhao_kinds

    # Synthetic invalid row still fails closed when registered ahead of real packs
    syn_diag = tmp_path / "syn_diag" / "diagrams_v2"
    syn_diag.mkdir(parents=True)
    bad_row = {
        "target_id": "syn_bad",
        "sub_kc_id": "h_math.u01.t01.s1",
        "diagram_svg": '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><text x="10" y="20">{unresolved}</text></svg>',
    }
    (syn_diag / "h_math.jsonl.gz").write_bytes(
        gzip.compress((json.dumps(bad_row) + "\n").encode("utf-8"), mtime=0)
    )
    store.register_pack_root(tmp_path / "syn_diag", prepend=True)
    try:
        assert store.get_diagram_v2("h_math.u01.t01.s1", require_visual_quality=False) is None
        assert store.get_diagram_v2("h_math.u01.t01.s1", require_visual_quality=True) is None
    finally:
        store.clear_registered_pack_roots()


def test_source_b_and_source_c_whiteboard_compilation(tmp_path: Path) -> None:
    # Source B: Atlas KC without 2D-A3 prebaked frames (monkeypatched miss)
    orig_get = store.get_whiteboard_frames
    store.get_whiteboard_frames = lambda kc_id: None  # type: ignore[assignment]
    try:
        deck_b = compile_whiteboard_deck("j_math.u01.t01.s1", path_id="p_b")
        assert deck_b.source_mode == "offline_compiled"
        assert 4 <= deck_b.total_frames <= 5
        for fr in deck_b.frames:
            assert not _RAW_LATEX_SPOKEN_RE.search(fr.narration.spoken_narration_zh)
    finally:
        store.get_whiteboard_frames = orig_get  # type: ignore[assignment]

    # Source C: custom PDF path
    pdf_prog = LearningProgress(
        book_id="pdf_custom_1",
        atlas_subject_id="general",
        path_kind="curriculum",
        modules=[
            LearningModule(
                id="m1",
                name="第一章 概率空间",
                order=1,
                objective="理解样本空间与事件域。",
                source_slices=[
                    SourceSliceRef(
                        material_id="mat_prob_1",
                        locator_from=14,
                        locator_to=18,
                        label="p.14",
                    )
                ],
                knowledge_points=[
                    KnowledgePoint(
                        id="pdf_custom_1.m1.kp1",
                        name="条件概率与乘法公式",
                        type=KnowledgeType.CONCEPT,
                        module_id="m1",
                    )
                ],
            )
        ],
    )
    deck_c = compile_whiteboard_deck("pdf_custom_1.m1.kp1", path_id="pdf_custom_1", progress=pdf_prog)
    assert deck_c.source_mode == "local_tutor_stream"
    assert deck_c.frames[0].blocks[0].kind == "concept_heading"
    assert deck_c.frames[0].blocks[0].citation is not None
    assert deck_c.frames[0].blocks[0].citation.page == 14
    events = deck_to_sse_events(deck_c)
    assert events[-1]["event"] == "frame_commit"
    assert sum(1 for e in events if e["event"] == "frame_delta") == deck_c.total_frames


@pytest.mark.asyncio
async def test_100_quick_checks_notes_and_daily_toggles_zero_sqlite_pollution(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lstore = LearningStore(tmp_path / "learning")
    practice_db = tmp_path / "practice.sqlite3"
    SQLiteSessionStore(practice_db)
    with sqlite3.connect(str(practice_db)) as conn:
        initialize_practice(conn)
        conn.execute(
            """
            INSERT INTO notebook_entries (
                origin_type, origin_ref, question_id, question,
                mastery_path_id, knowledge_point_id, is_correct, suppress_fsrs,
                created_at, updated_at
            ) VALUES ('quiz', 'r0', 'q0', '1+1=?', 'path_zero', 'h_math.u01.t01.s1', 0, 0, 100.0, 100.0)
            """
        )
        eid = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        conn.execute(
            """
            INSERT OR REPLACE INTO practice_review_state (
                entry_id, is_mistake, first_wrong_at, due_at, interval_days,
                stability, review_count, last_review_at, suspended
            ) VALUES (?, 1, 100.0, 200.0, 1.0, 2.0, 1, 100.0, 0)
            """,
            (eid,),
        )
        conn.commit()

    before_sqlite = _snapshot_sqlite(practice_db)

    prog = LearningProgress(
        book_id="path_zero",
        atlas_subject_id="h_math",
        mastery_levels={"h_math.u01.t01.s1": 0.25},
        repetition_states={
            "h_math.u01.t01.s1": RepetitionState(
                next_review_at=200.0, stability=2.0, difficulty=5.0, review_count=1, lapse_count=0
            )
        },
        delayed_recall_verified_kps=[],
    )
    lstore.save(prog)

    # Collect real quick checks from hydrated 2D-A3
    qc_samples: list[tuple[str, str, str, str]] = []
    for shard in sorted((_PACKS_ROOT / "whiteboard_frames").glob("*.jsonl.gz")):
        with gzip.open(shard, "rt", encoding="utf-8") as fh:
            for line in fh:
                if not line.strip():
                    continue
                row = json.loads(line)
                kid = (row.get("sub_kc_ids") or [row.get("topic_id")])[0]
                deck = compile_whiteboard_deck(kid, path_id="path_zero")
                quick_check_grader.remember_whiteboard_deck(lstore, deck)
                for fr in deck.frames:
                    if fr.quick_check is not None:
                        qc_samples.append(
                            (
                                kid,
                                fr.quick_check.check_id,
                                fr.frame_id,
                                fr.quick_check.expected_answer_canonical,
                            )
                        )
                        if len(qc_samples) >= 100:
                            break
                if len(qc_samples) >= 100:
                    break
        if len(qc_samples) >= 100:
            break

    assert len(qc_samples) == 100
    for idx, (kid, cid, fid, expected) in enumerate(qc_samples):
        ans = f"DTL: {expected}" if idx % 2 == 0 else expected
        res = await grade_quick_check(
            path_id="path_zero",
            kp_id=kid,
            check_id=cid,
            frame_id=fid,
            learner_answer=ans,
            learning_store=lstore,
        )
        dto = QuickCheckGradeResponse.model_validate(res.model_dump())
        assert dto.mutates_verified_mastered is False
        assert dto.mutates_fsrs is False

    # Also run API routes: whiteboard-frames, quick-check/grade, outcomes kind="note", daily-tasks/toggle
    monkeypatch.setattr(mastery_router, "LearningStore", lambda: lstore)
    monkeypatch.setattr(mastery_router, "_DEFAULT_LEARNING_STORE_CLS", lambda: lstore)
    sess_store = SQLiteSessionStore(practice_db)
    monkeypatch.setattr("deeptutor.services.session.get_sqlite_session_store", lambda: sess_store)
    monkeypatch.setattr("deeptutor.services.session.get_session_store", lambda: sess_store)
    reading = ReadingStore(tmp_path / "reading")
    ostore = OutcomeStore(reading)
    monkeypatch.setattr(outcomes_router, "_store", lambda: ostore)
    monkeypatch.setattr(outcomes_router, "assert_learning_material", lambda mid: None)

    app = FastAPI()
    app.include_router(mastery_router.router, prefix="/api/mastery-paths")
    app.include_router(outcomes_router.router, prefix="/api/reading")
    client = TestClient(app)

    deck_resp = client.get("/api/mastery-paths/topics/path_zero/whiteboard-frames/h_math.u01.t01.s1")
    assert deck_resp.status_code == 200
    assert deck_resp.json()["source_mode"] == "offline_s2d_a3"

    # Submit the actual issued math check instead of borrowing a different subject's ids.
    deck = deck_resp.json()
    frame = next(f for f in deck["frames"] if f["quick_check"])
    check = frame["quick_check"]
    request = {
        "deck_id": deck["deck_id"], "kp_id": deck["kp_id"],
        "check_id": check["check_id"], "frame_id": frame["frame_id"],
        "guidance_policy": "strict_lock", "learner_answer": "不知道",
    }
    grade_url = "/api/mastery-paths/topics/path_zero/quick-check/grade"
    strict_res = QuickCheckGradeResponse.model_validate(client.post(grade_url, json=request).json())
    assert strict_res.verdict == "uncertain"
    assert "自律锁" in strict_res.feedback_zh
    assert check["expected_answer_canonical"] not in strict_res.feedback_zh
    assert strict_res.familiar_progress == 0.0
    request["learner_answer"] = check["expected_answer_canonical"]
    assert client.post(grade_url, json=request).json()["verdict"] == "correct"

    assert client.get("/api/mastery-paths/topics/../bad/whiteboard-frames/h_math.u01.t01.s1").status_code in {400, 404}

    note_resp = client.post(
        "/api/reading/outcomes",
        json={
            "kind": "note",
            "title": "集合核心公式",
            "body": "$A \\subseteq B$",
            "confirmed": True,
            "metadata": {"path_id": "path_zero", "kp_id": "h_math.u01.t01.s1", "frame_id": "f1"},
        },
    )
    assert note_resp.status_code == 200
    assert "fsrs_synced" not in note_resp.json()

    toggle_resp = client.post(
        "/api/mastery-paths/topics/path_zero/daily-tasks/2026-12-05:new_lesson:h_math.u01.t01.s1/toggle",
        json={"iso_date": "2026-12-05"},
    )
    assert toggle_resp.status_code == 200
    t_data = toggle_resp.json()
    assert t_data["completed"] is True
    assert t_data["mutates_fsrs"] is False
    assert t_data["mutates_verified_mastered"] is False

    # Verify zero pollution on SQLite practice_review_state / practice_implicit_credit_events & LearningProgress FSRS fields
    after_sqlite = _snapshot_sqlite(practice_db)
    assert after_sqlite["practice_review_state"] == before_sqlite["practice_review_state"]
    assert after_sqlite.get("practice_implicit_credit_events", []) == before_sqlite.get(
        "practice_implicit_credit_events", []
    )

    final_prog = lstore.load("path_zero")
    assert final_prog is not None
    assert final_prog.mastery_levels == {"h_math.u01.t01.s1": 0.25}
    assert final_prog.delayed_recall_verified_kps == []
    assert final_prog.repetition_states["h_math.u01.t01.s1"].review_count == 1
    assert final_prog.daily_plan_checkins["2026-12-05"]["2026-12-05:new_lesson:h_math.u01.t01.s1"] is True
    assert final_prog.familiar_progress["h_math.u01.t01.s1"] > 0.0
