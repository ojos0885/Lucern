from __future__ import annotations

import json
from pathlib import Path
import sqlite3
import time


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


def test_heatmap_concept_map_real_fsrs_occlusion_and_exports(tmp_path: Path) -> None:
    from types import SimpleNamespace

    from deeptutor.reading.concept_map import build_material_concept_map, export_concept_map

    class _FakeStore:
        def __init__(self, root: Path) -> None:
            self._root = root

        def _dir(self, mid: str) -> Path:
            d = self._root / mid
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
            return [
                SimpleNamespace(title="第1章 复合求导", locator=1, level=1),
                SimpleNamespace(title="1.1 链式法则", locator=2, level=2),
                SimpleNamespace(title="第2章 模型架构图", locator=4, level=1),
                SimpleNamespace(title="第3章 泰勒级数", locator=6, level=1),
            ]

        def annotations(self, mid: str) -> list[object]:
            return []

    db_path = tmp_path / "chat_history.db"
    _seed_real_production_db(db_path, "mat_calc")

    cmap = build_material_concept_map(
        _FakeStore(tmp_path / "reading"),  # type: ignore[arg-type]
        "mat_calc",
        db_path=db_path,
        language="zh",
    )
    nodes_by_loc = {n["locator"]: n for n in cmap["nodes"]}
    assert nodes_by_loc[2]["heat_tier"] == "critical"
    assert nodes_by_loc[2]["avg_retrievability"] is not None
    assert nodes_by_loc[2]["avg_retrievability"] < 0.70
    assert "漏乘内层导数系数" in nodes_by_loc[2]["misconception_tags"]

    assert nodes_by_loc[4]["occlusion_lapses"] == 3
    assert nodes_by_loc[4]["heat_tier"] == "critical"

    assert nodes_by_loc[6]["heat_tier"] == "mastered"
    assert nodes_by_loc[6]["avg_retrievability"] is not None
    assert nodes_by_loc[6]["avg_retrievability"] >= 0.85

    summary = cmap["heatmap_summary"]
    assert summary["critical_nodes"] >= 2
    assert summary["mastered_nodes"] >= 1
    assert summary["occlusion_alert_nodes"] == 1

    # Exports: Mermaid, Markdown, Obsidian Canvas JSON
    mmd = export_concept_map(cmap, fmt="mermaid")
    assert "flowchart LR" in mmd and "classDef critical" in mmd
    md = export_concept_map(cmap, fmt="markdown")
    assert "🔴" in md and "🟢" in md and "漏乘内层导数系数" in md
    canvas = json.loads(export_concept_map(cmap, fmt="obsidian_canvas"))
    assert len(canvas["nodes"]) == 4 and len(canvas["edges"]) >= 1
