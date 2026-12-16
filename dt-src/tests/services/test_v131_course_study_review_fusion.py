"""v1.3.1 M2 tests: course_study -> global review pool (/today & /today-queue),
FIRe implicit credit propagation, and past_exam (0.9) Knowledge Sheet weight fusion.
"""

from __future__ import annotations

import json
from pathlib import Path
import sqlite3
import time

from jsonschema import Draft202012Validator
import pytest

from deeptutor.api.routers.practice.core_routes import defer, pause, today
from deeptutor.api.routers.practice.shared import DeferRequest, PauseRequest
from deeptutor.reading.sheet_multisource import (
    AUTHORITY_WEIGHTS,
    fuse_multisource_deck,
)
from deeptutor.services.course_study import progress as cs_progress
from deeptutor.services.course_study import store as cs_store
from deeptutor.services.course_study.progress import summarize_due_course_study_tasks
from deeptutor.services.courses import get_course_service
from deeptutor.services.path_service import PathService
from deeptutor.services.practice.learner_model import get_unified_today_queue
from deeptutor.services.session import get_sqlite_session_store
from deeptutor.services.storage.store_registry import SQLiteStoreRegistry
from tests.api.study_fixtures import isolated_study as isolated_study  # noqa: F401
from tests.api.test_course_study_attempts import begin, change, install, ok

ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = ROOT / "deeptutor" / "reading" / "schemas" / "knowledge_sheet.schema.json"


def _bind_isolated_env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, s
) -> Path:
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "home" / "data"))
    PathService.reset_instance()
    SQLiteStoreRegistry.reset_all(runtime_home=False)
    monkeypatch.setattr("deeptutor.services.courses.get_course_service", lambda: s.service)
    monkeypatch.setattr(
        cs_progress,
        "StudyStore",
        lambda cid, **kw: cs_store.StudyStore(cid, courses=s.service, reader=s.reader),
    )
    return Path(get_sqlite_session_store().db_path)


@pytest.mark.asyncio
async def test_course_study_due_tasks_merge_into_global_today_and_unified_queue(
    study_exam, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    s = study_exam
    db_path = _bind_isolated_env(tmp_path, monkeypatch, s)
    try:
        source = install(s)

        # Confirm a 1-item review plan so the item is scheduled into today's course plan
        prog = ok(s.client.get(s.url + "/progress"))
        ok(
            s.client.post(
                s.url + "/plan/confirm",
                json={
                    "catalog_key": prog["catalog_key"],
                    "base_version": prog["plan"]["version"],
                    "request_id": "plan-today-1",
                    "order": [source],
                },
            )
        )

        # 1. Read-only aggregation & /api/question-notebook/practice/today
        cs_sum = summarize_due_course_study_tasks(courses=s.service, reader=s.reader)
        assert cs_sum["due"] == 1
        assert cs_sum["estimate_minutes"] >= 4
        assert cs_sum["items"][0]["href"] == f"/courses/{s.course.id}"

        res = await today(timezone="UTC")
        groups_by_key = {g.key: g for g in res.groups}
        assert "course_study" in groups_by_key
        assert groups_by_key["course_study"].due == 1
        assert groups_by_key["course_study"].paused is False
        assert res.total_due >= 1

        # 2. Unified today-queue includes course_study breakdown & item
        uq = get_unified_today_queue(db_path, timezone="UTC")
        assert uq["breakdown"]["course_study"] == 1
        assert any(item["kind"] == "course_study" for item in uq["items"])

        # 3. Pausing course_study zeroes its due count without touching mistakes
        pause_res = await pause(PauseRequest(group="course_study"))
        assert pause_res["paused"] == "course_study"
        paused_today = await today(timezone="UTC")
        paused_cs = {g.key: g for g in paused_today.groups}["course_study"]
        assert paused_cs.paused is True
        assert paused_cs.due == 0

        defer_res = await defer(DeferRequest(group="course_study", days=2))
        assert defer_res["group"] == "course_study" and defer_res["days"] == 2

        # 4. Strict lock hides course_study tasks completely (fail-closed)
        monkeypatch.setattr(cs_store, "get_guidance_policy", lambda: {"strict_lock_enabled": True})
        locked_sum = summarize_due_course_study_tasks(courses=s.service, reader=s.reader)
        assert locked_sum["due"] == 0 and locked_sum["items"] == []
    finally:
        SQLiteStoreRegistry.reset_all(runtime_home=False)
        PathService.reset_instance()


def test_course_study_independent_verified_pass_propagates_fire_implicit_credit(
    study_exam, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    s = study_exam
    db_path = _bind_isolated_env(tmp_path, monkeypatch, s)
    try:
        source = install(s, text="求 x[n] = sin(πn/4 + π/6) 的最小正周期。")
        now = time.time()

        # Seed two prerequisite cards in notebook_entries + practice_review_state:
        # - id=101: eligible prerequisite with clean stability
        # - id=102: high-lapse card (lapses=3) that MUST be skipped by speed<1 circuit breaker
        with sqlite3.connect(db_path) as conn:
            paper_view = ok(s.client.get(s.url + "/papers/" + source["material_id"]))
            method_name = paper_view["items"][0]["method"] or "最小正周期"
            for eid, lapses in ((101, 0), (102, 3)):
                conn.execute(
                    """
                    INSERT INTO notebook_entries (
                        id, origin_type, origin_ref, question_id, material_id, section_id,
                        section_title, knowledge_point_id, question, correct_answer, explanation,
                        is_correct, question_type, created_at, updated_at
                    ) VALUES (
                        ?, 'reading', ?, ?, ?, 'p.1',
                        ?, ?, '检验离散正弦序列最小正周期', '8', '2π / (π/4) = 8',
                        1, 'short_answer', ?, ?
                    )
                    """,
                    (
                        eid,
                        f"ref_{eid}",
                        f"q_{eid}",
                        source["material_id"],
                        method_name,
                        method_name,
                        now - 7200,
                        now - 7200,
                    ),
                )
                conn.execute(
                    """
                    INSERT OR REPLACE INTO practice_review_state (
                        entry_id, stability, interval_days, difficulty,
                        last_review_at, first_wrong_at, due_at, lapses, is_mistake, suspended,
                        consecutive_implicit_count, version
                    ) VALUES (?, 4.0, 4.0, 4.5, ?, ?, ?, ?, 0, 0, 0, 1)
                    """,
                    (eid, now - 86400, now - 86400, now - 60, lapses),
                )
            conn.commit()

        # Guided attempt must NOT emit FIRe credit
        guided = ok(begin(s, source, "guided", key="guided-1"))
        ok(change(s, guided, "submit", work={"reasoning": "ratio=1/8", "final": "8"}, key="g-sub"))
        with sqlite3.connect(db_path) as conn:
            has_tbl = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='practice_implicit_credit_events'"
            ).fetchone()
            if has_tbl:
                assert (
                    conn.execute("SELECT COUNT(*) FROM practice_implicit_credit_events").fetchone()[0]
                    == 0
                )

        # Independent unhinted verified pass MUST emit FIRe credit for id=101 only
        indep = ok(begin(s, source, "independent", key="indep-1"))
        sub = ok(
            change(s, indep, "submit", work={"reasoning": "ratio=1/8", "final": "8"}, key="i-sub")
        )
        assert sub["result"]["status"] == "verified"

        with sqlite3.connect(db_path) as conn:
            conn.row_factory = sqlite3.Row
            events = conn.execute(
                "SELECT * FROM practice_implicit_credit_events ORDER BY id ASC"
            ).fetchall()
            assert len(events) == 1
            assert int(events[0]["target_entry_id"]) == 101
            assert events[0]["source_request_id"].startswith(
                f"course_study:{indep['attempt_id']}:"
            )
            assert float(events[0]["new_due_at"]) > float(events[0]["prev_due_at"])

            st_101 = conn.execute(
                "SELECT stability, consecutive_implicit_count FROM practice_review_state WHERE entry_id=101"
            ).fetchone()
            st_102 = conn.execute(
                "SELECT stability, consecutive_implicit_count FROM practice_review_state WHERE entry_id=102"
            ).fetchone()
            assert float(st_101["stability"]) > 4.0
            assert int(st_101["consecutive_implicit_count"]) == 1
            assert float(st_102["stability"]) == 4.0
            assert int(st_102["consecutive_implicit_count"]) == 0
    finally:
        SQLiteStoreRegistry.reset_all(runtime_home=False)
        PathService.reset_instance()


def test_past_exam_authority_weight_and_course_study_sheet_fusion(
    study_exam, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert (
        AUTHORITY_WEIGHTS["textbook"]
        > AUTHORITY_WEIGHTS["past_exam"]
        > AUTHORITY_WEIGHTS["slides"]
        > AUTHORITY_WEIGHTS["mistakes"]
        > AUTHORITY_WEIGHTS["notes"]
    )
    s = study_exam
    _bind_isolated_env(tmp_path, monkeypatch, s)
    try:
        # Confirm exam papers in the course so playbook chapter_weights are populated
        s.confirm(0)
        s.confirm(1)
        primary_mid = s.sources[6]["material_id"]  # linked lecture/textbook material in study_exam

        deck = {
            "schemaVersion": "1.0.0",
            "deckId": "ksd_exam_wt_01",
            "title": "信号与系统教材",
            "subjectId": "general",
            "language": "zh",
            "aiBaseRev": 1,
            "materialRevision": 1,
            "sources": [{"materialId": primary_mid, "role": "textbook", "unitCount": 1}],
            "atlasOverviewPageId": None,
            "pages": [
                {
                    "pageId": "pg_sig",
                    "pageOrder": 0,
                    "title": "信号变换与能量分析",
                    "primaryArchetype": "brace_taxonomy",
                    "aspectTarget": "a4_landscape",
                    "pageSpan": [1, 1],
                    "nodes": [
                        {
                            "id": "ks_r_0",
                            "parentId": None,
                            "orderIndex": 0,
                            "tier": "root",
                            "zoomLevel": "L1",
                            "title": "信号变换与能量分析",
                        },
                        {
                            "id": "ks_c_trans",
                            "parentId": "ks_r_0",
                            "orderIndex": 0,
                            "tier": "concept",
                            "zoomLevel": "L1",
                            "title": "时域变换与信号能量",
                            "subtitle": "Signals fundamental period, filter, energy, g(t)=f(1-2t)",
                            "formulas": [{"id": "f1", "latex": "y(t)=x(1-2t)", "isCoreLaw": True}],
                            "sourceAnchors": [
                                {
                                    "materialId": primary_mid,
                                    "locator": 1,
                                    "quote": "Sampling and aliasing",
                                    "groundingType": "verbatim_source",
                                }
                            ],
                        },
                    ],
                    "edges": [
                        {"id": "e1", "source": "ks_r_0", "target": "ks_c_trans", "kind": "brace_child"},
                    ],
                }
            ],
            "userOverrides": {"version": 1, "nodes": {}, "detachedOverrides": []},
        }

        fused = fuse_multisource_deck(
            s.reader,
            primary_mid,
            deck,
            course_id=s.course.id,
            courses=s.service,
            language="zh",
        )

        # Textbook titles & core formulas are strictly preserved
        node = next(n for n in fused["pages"][0]["nodes"] if n["id"] == "ks_c_trans")
        assert node["title"] == "时域变换与信号能量"
        assert node["formulas"][0]["latex"] == "y(t)=x(1-2t)"

        # Past-exam weight badge and high_freq tag injected + past_exam source recorded at 0.9
        corollaries = (node.get("slots") or {}).get("corollaries") or []
        assert any("真题考情" in c for c in corollaries)
        assert "high_freq" in (node.get("examTags") or [])
        past_exam_sources = [src for src in fused["sources"] if src.get("role") == "past_exam"]
        assert past_exam_sources
        assert past_exam_sources[0]["authorityWeight"] == 0.9

        # Must strictly satisfy Draft 2020-12 knowledge_sheet.schema.json
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        errors = list(Draft202012Validator(schema).iter_errors(fused))
        assert not errors, f"Past-exam fused deck failed schema validation: {errors}"
    finally:
        SQLiteStoreRegistry.reset_all(runtime_home=False)
        PathService.reset_instance()
