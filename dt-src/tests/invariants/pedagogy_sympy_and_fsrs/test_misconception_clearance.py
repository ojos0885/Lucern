from __future__ import annotations

from pathlib import Path
import sqlite3
import time

import pytest


def _seed_real_production_db(db_path: Path, material_id: str) -> dict[str, int]:
    """Initialize REAL production SQLite tables via SQLiteSessionStore & PracticeStore (zero mock DDL)."""
    import asyncio

    from deeptutor.services.practice.card_inbox import (
        stage_card_to_inbox,
        stage_image_occlusion_set,
    )
    from deeptutor.services.practice.misconceptions import save_distractor_misconceptions
    from deeptutor.services.practice.storage import PracticeStore
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore

    now = time.time()
    session_store = SQLiteSessionStore(db_path=db_path)
    PracticeStore(db_path)

    # 1) Page 2 chain-rule card staged & accepted through the real Card Inbox path
    c1 = stage_card_to_inbox(
        db_path,
        question="求 sin(3x+1) 的导数",
        correct_answer="3*cos(3*x+1)",
        explanation="链式法则外层求导后补乘内层导数3",
        material_id=material_id,
        material_title="高等数学讲义",
        locator=2,
        knowledge_point_id="链式法则",
    )
    dec1 = asyncio.run(session_store.decide_staged_card(c1["draft_id"], "accept"))
    entry1_id = int(dec1["committed_entry_id"])

    # 2) Page 4 Image Occlusion card staged & accepted through the real Synergy #5 path
    occ = stage_image_occlusion_set(
        db_path,
        image_data_url="data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+ip1sAAAAASUVORK5CYII=",
        boxes=[
            {"id": "box1", "x0": 0.1, "y0": 0.2, "x1": 0.4, "y1": 0.35, "label": "Self-Attention"}
        ],
        mode="hide_all_guess_one",
        title="Transformer结构图",
        material_id=material_id,
        material_title="高等数学讲义",
        locator=4,
    )
    dec2 = asyncio.run(session_store.decide_staged_card(occ["cards"][0]["draft_id"], "accept"))
    entry2_id = int(dec2["committed_entry_id"])

    # 3) Page 6 mastered card staged & accepted through the real Card Inbox path
    c3 = stage_card_to_inbox(
        db_path,
        question="写出 e^x 在 x=0 处的泰勒展开前四项",
        correct_answer="1 + x + x^2/2 + x^3/6",
        explanation="麦克劳林展开公式",
        material_id=material_id,
        material_title="高等数学讲义",
        locator=6,
        knowledge_point_id="泰勒展开",
    )
    dec3 = asyncio.run(session_store.decide_staged_card(c3["draft_id"], "accept"))
    entry3_id = int(dec3["committed_entry_id"])

    # Populate REAL production `practice_review_state` columns (`last_review_at`, `due_at`, `stability`, `lapses`)
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """UPDATE practice_review_state
               SET stability = ?, difficulty = ?, lapses = ?, last_review_at = ?, due_at = ?, is_mistake = 1
               WHERE entry_id = ?""",
            (1.5, 6.0, 2, now - 20 * 86400, now - 3600, entry1_id),
        )
        conn.execute(
            """UPDATE practice_review_state
               SET stability = ?, difficulty = ?, lapses = ?, last_review_at = ?, due_at = ?, is_mistake = 1
               WHERE entry_id = ?""",
            (4.0, 5.5, 3, now - 2 * 86400, now + 86400, entry2_id),
        )
        conn.execute(
            """UPDATE practice_review_state
               SET stability = ?, difficulty = ?, lapses = ?, last_review_at = ?, due_at = ?, is_mistake = 0
               WHERE entry_id = ?""",
            (45.0, 3.0, 0, now - 1 * 86400, now + 30 * 86400, entry3_id),
        )
        conn.commit()

    # Record structured distractor misconception via real service helper
    save_distractor_misconceptions(
        db_path,
        "entry",
        entry1_id,
        {
            "B": {
                "code": "chain_rule_missing_inner",
                "tag": "漏乘内层导数系数",
                "reason": "忘了乘3",
                "bridge": "补乘g'(x)",
            }
        },
    )

    return {"entry1": entry1_id, "entry2": entry2_id, "entry3": entry3_id}


def test_cognition_blindspot_radar_and_persistent_isomorphic_clearance(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from types import SimpleNamespace

    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from deeptutor.api.routers.practice import router as practice_router
    from deeptutor.reading.concept_map import build_material_concept_map
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore
    from deeptutor.tarn_core.cognition import build_learner_cognition_snapshot

    db_path = tmp_path / "chat_history.db"
    ids = _seed_real_production_db(db_path, "mat_calc")
    entry1_id = ids["entry1"]

    # Before clearance: Blindspot Radar surfaces recurring misconception
    snap_before = build_learner_cognition_snapshot(
        db_path=db_path,
        material_id="mat_calc",
        query="求复合函数导数",
        l3_preferences="",
    )
    assert len(snap_before.recurring_misconceptions) >= 1
    block = snap_before.to_prompt_block(language="zh")
    assert "盲区雷达" in block and "漏乘内层导数系数" in block

    # Call the REAL FastAPI endpoint (no double /practice/practice/ prefix!)
    store = SQLiteSessionStore(db_path=db_path)
    monkeypatch.setattr(
        "deeptutor.api.routers.practice.closed_loop_routes.get_sqlite_session_store",
        lambda: store,
    )
    monkeypatch.setattr(
        "deeptutor.api.routers.practice.worksheet_routes.get_sqlite_session_store",
        lambda: store,
    )
    monkeypatch.setattr(
        "deeptutor.api.routers.practice.shared.get_sqlite_session_store", lambda: store
    )
    app = FastAPI()
    app.include_router(practice_router, prefix="/api/question-notebook/practice")
    client = TestClient(app)

    from unittest.mock import AsyncMock

    from deeptutor.services.practice import isomorphic_variant_service

    candidate = {
        "original_solution": "Use the chain rule to solve the original problem.",
        "question": "Find the derivative of the polynomial 7*x^3 with respect to x.",
        "expression": "7*x^3",
        "operation": "derivative",
        "variable": "x",
        "answer": "21*x^2",
        "explanation": "Apply the power rule.",
    }
    monkeypatch.setattr(
        isomorphic_variant_service, "_call_llm_json", AsyncMock(side_effect=[None, candidate])
    )

    unavailable = client.post(
        f"/api/question-notebook/practice/entries/{entry1_id}/isomorphic-variant",
        json={"language": "zh"},
    )
    assert unavailable.status_code == 200
    assert unavailable.json() == {"entry_id": entry1_id, "status": "model_required"}

    gen_res = client.post(
        f"/api/question-notebook/practice/entries/{entry1_id}/isomorphic-variant",
        json={"language": "zh"},
    )
    assert gen_res.status_code == 200
    variant = gen_res.json()
    assert variant.get("status") == "ready", variant
    assert variant["verification_badge"] == "sympy"
    assert {"correct_answer", "expected_trap_answer", "explanation", "graded"}.isdisjoint(variant)
    assert variant["misconception_code"] == "chain_rule_missing_inner"

    # Submit the exact SymPy-verified answer -> must persist clearance in SQLite!
    grade_res = client.post(
        f"/api/question-notebook/practice/entries/{entry1_id}/isomorphic-variant",
        json={"language": "zh", "variant_id": variant["variant_id"], "student_answer": "21*x^2"},
    )
    assert grade_res.status_code == 200
    assert {"correct_answer", "expected_trap_answer"}.isdisjoint(grade_res.json())
    assert "explanation" in grade_res.json()
    graded = grade_res.json()["graded"]
    assert graded["correct"] is True
    assert graded["clears_misconception_alert"] is True
    assert graded["persisted"] is True
    assert graded["cleared_rows"] >= 1

    # After clearance: Blindspot Radar & Concept Map no longer flag the cleared misconception!
    snap_after = build_learner_cognition_snapshot(
        db_path=db_path,
        material_id="mat_calc",
        query="求复合函数导数",
        l3_preferences="",
    )
    assert not any(
        m["code"] == "chain_rule_missing_inner" for m in snap_after.recurring_misconceptions
    )

    class _FakeStore:
        def _dir(self, mid: str) -> Path:
            d = tmp_path / "reading" / mid
            d.mkdir(parents=True, exist_ok=True)
            return d

        def manifest(self, mid: str):
            return SimpleNamespace(
                material_id=mid,
                title="高等数学讲义",
                filename="calculus.pdf",
                render_mode="pdf",
                unit="page",
                unit_count=8,
                revision=1,
            )

        def outline(self, mid: str):
            return [SimpleNamespace(title="1.1 链式法则", locator=2, level=1)]

        def annotations(self, mid: str) -> list[object]:
            return []

    cmap_after = build_material_concept_map(
        _FakeStore(),  # type: ignore[arg-type]
        "mat_calc",
        db_path=db_path,
        language="zh",
    )
    assert "漏乘内层导数系数" not in cmap_after["nodes"][0]["misconception_tags"]
