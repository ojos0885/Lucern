"""No matrix row, node, formula or column may vanish at an 8+1 boundary."""

from collections import Counter

from deeptutor.reading.sheet_budgeter import budget_and_split_pages, estimate_print_zoom


def test_split_contrast_preserves_all_groups_and_last_singleton_row_references():
    root = {"id": "r_matrix", "tier": "root", "parentId": None, "orderIndex": 0, "zoomLevel": "L1", "title": "比较"}
    nodes, groups, edges = [root], [], []
    for g in range(2):
        rows = []
        for i in range(9):
            nid = f"n_{g}_{i}"
            nodes.append({
                "id": nid, "tier": "concept", "parentId": root["id"], "orderIndex": len(nodes),
                "title": nid, "zoomLevel": "L1", "formulas": [{"id": f"f_{g}_{i}", "latex": f"x={i}"}],
            })
            edges.append({"id": f"e_{g}_{i}", "source": root["id"], "target": nid, "kind": "brace_child"})
            rows.append({
                "rowId": f"r_{g}_{i}", "nodeId": nid, "itemLabel": nid,
                "cells": {f"feature_{g}": f"判据 {g}.{i}", "formula": f"$x={i}$"},
            })
        groups.append({
            "groupId": f"group_{g}", "title": f"组 {g}",
            "columns": [{"key": f"feature_{g}", "label": "判据"}, {"key": "formula", "label": "公式"}],
            "rows": rows,
        })
    page = {
        "pageId": "pg_matrix_wide", "pageOrder": 0, "title": "矩阵续排",
        "primaryArchetype": "contrast_matrix", "aspectTarget": "a4_landscape",
        "nodes": nodes, "edges": edges, "contrastMatrix": {"groups": groups},
    }
    result, overview, split = budget_and_split_pages([page])
    assert split and result[0]["pageId"] == overview
    rows_seen, formulas_seen = [], []
    for part in result[1:]:
        assert estimate_print_zoom(part) >= 0.65
        local = {node["id"] for node in part["nodes"]}
        formulas_seen.extend(f["id"] for n in part["nodes"] for f in n.get("formulas", []))
        for group in part["contrastMatrix"]["groups"]:
            assert 2 <= len(group["rows"]) <= 12
            keys = {col["key"] for col in group["columns"]}
            for row in group["rows"]:
                assert row["nodeId"] in local
                assert set(row["cells"]) == keys
                rows_seen.append(row["rowId"])
    assert rows_seen == [row["rowId"] for group in groups for row in group["rows"]]
    assert Counter(formulas_seen) == Counter(f["id"] for n in nodes for f in n.get("formulas", []))

def test_no_fake_values_or_ten_row_limit():
    from deeptutor.reading.knowledge_sheet_extractor import _finalize_archetype_page_fields
    nodes = [{"id": str(i), "tier": "concept", "title": str(i),
              "slots": {"features": [str(i)]}, "conditionBadge": {"lines": ["given"]}} for i in range(13)]
    page = {"title": "A", "primaryArchetype": "contrast_matrix", "nodes": nodes}
    _finalize_archetype_page_fields(page, stage0=None)
    rows = [r for g in page["contrastMatrix"]["groups"] for r in g["rows"]]
    assert [r["nodeId"] for r in rows] == [n["id"] for n in nodes]
    assert all(set(r["cells"]) == {"features", "cond"} for r in rows)
    page = {"title": "B", "primaryArchetype": "contrast_matrix", "nodes": nodes[:1]}
    _finalize_archetype_page_fields(page, stage0=None)
    assert page["primaryArchetype"] == "brace_taxonomy" and "contrastMatrix" not in page
