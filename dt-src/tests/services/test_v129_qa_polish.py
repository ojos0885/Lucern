"""Regression tests for v1.2.8 real-machine QA closure items (bundled into v1.2.9):
1. DeepSeek DSML leading-space variant `< ｜ DSML ｜ calls>` filter & extraction.
2. Wiki compiler: degenerate PDF TOC `"and"` sanitization, misaligned L'Hopital trap filter,
   localized Chinese epistemic tier, and human-readable `[[kc_id|title]]` wikilinks.
3. Offline Lab SymPy verifier tolerating MathLive `\\backslash sin` escaping.
4. Knowledge Sheet overview capsule title avoiding mid-phrase CJK truncation.
5. Local voice packs catalog stripped of deleted international courses (`intl_en.tar`).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from deeptutor.agents.loop.dsml_tool_calls import DSMLStreamFilter, extract_dsml_tool_calls
from deeptutor.reading.sheet_budgeter import _compact_capsule_title
from deeptutor.services.lab.verifier import verify_lab_equation
from deeptutor.services.wiki.compiler import (
    _clean_outline_section_title,
    _filter_relevant_kaoyan_traps,
    _render_subject_kc_body,
)


def test_dsml_leading_space_variant_filtered_and_extracted() -> None:
    payload = (
        '< ｜ DSML ｜ calls>'
        '< ｜ DSML ｜ invoke name="read_material">'
        '< ｜ DSML ｜ parameter name="pages">[61, 66]</ ｜ DSML ｜ parameter>'
        '</ ｜ DSML ｜ invoke>'
        '</ ｜ DSML ｜ calls>'
    )
    f = DSMLStreamFilter()
    visible = f.feed(payload) + f.flush()
    assert visible.strip() == ""
    assert len(f.calls) == 1
    assert f.calls[0]["name"] == "read_material"

    calls, cleaned = extract_dsml_tool_calls(f"正在查阅第 61 页。{payload}")
    assert "DSML" not in cleaned
    assert len(calls) == 1
    assert calls[0]["name"] == "read_material"


def test_wiki_compiler_cleans_degenerate_toc_traps_and_internal_ids() -> None:
    assert _clean_outline_section_title("and", 3, 42) == "Section 3 (p.42)"
    assert _clean_outline_section_title("Singular Value Decomposition", 7, 285) == "Singular Value Decomposition"

    traps = [
        {"trap_takeaway_zh": "在求极限时，确保满足洛必达法则的条件，避免直接断定极限不存在。"},
        {"trap_takeaway_zh": "判断反函数存在性时必须先确认在给定定义域上单调。"},
    ]
    kept_non_limit = _filter_relevant_kaoyan_traps("函数四性（有界/单调/奇偶/周期）与反函数存在条件", traps)
    assert len(kept_non_limit) == 1
    assert "洛必达" not in kept_non_limit[0]["trap_takeaway_zh"]

    kept_limit = _filter_relevant_kaoyan_traps("洛必达法则求未定式极限", traps)
    assert len(kept_limit) == 2

    body, _ = _render_subject_kc_body(
        workspace_id="default",
        kc_id="u_calc.u01.t01.s1",
        facts={
            "kc_info": {
                "title": "函数四性（有界/单调/奇偶/周期）与反函数存在条件",
                "prerequisites": ["h_math.u02.t02.s2"],
            },
            "honest": {"epistemic_tier": "unseen", "retrievability": 1.0, "verified_attempts": 0},
            "feynman": {},
            "slices": [],
            "kaoyan": {"traps": traps},
            "textbook_links": [],
            "outcomes": [],
            "mistakes": [],
            "ingests": [],
            "bridges": [],
            "anchors": [],
        },
    )
    assert "`unseen`" not in body
    assert "尚未练习" in body
    assert "洛必达" not in body
    assert "[[h_math.u02.t02.s2|" in body


@pytest.mark.asyncio
async def test_lab_verifier_handles_mathlive_escaped_backslash_commands() -> None:
    res = await verify_lab_equation(
        r"\backslash sin^2(x) + \backslash cos^2(x)",
        "1",
        user_key="test_v129_qa",
    )
    assert res["equivalent"] is True


def test_knowledge_sheet_compact_capsule_title_avoids_mid_phrase_cut() -> None:
    # Full 12-char title preserved when max_cjk=16.0 (Page 0 group pillar)
    assert _compact_capsule_title("特征多项式与谱的基本性质", max_cjk=16.0) == "特征多项式与谱的基本性质"
    # Even when clamped tighter, prefers clean clause boundary ("特征多项式") over mid-word cut ("特征多项式与谱的基")
    clamped = _compact_capsule_title("特征多项式与谱的基本性质", max_cjk=9.0)
    assert clamped == "特征多项式"
    assert not clamped.endswith(("的", "与", "和"))


def test_voice_local_packs_strip_deleted_international_courses() -> None:
    manifest_path = (
        Path(__file__).resolve().parents[2]
        / "deeptutor"
        / "services"
        / "voice"
        / "local_packs.json"
    )
    raw = manifest_path.read_text(encoding="utf-8")
    assert "国际课程" not in raw
    assert "intl_en.tar" not in raw

    data = json.loads(raw)
    by_id = {p["pack_id"]: p for p in data["packs"]}
    wb = by_id["whiteboard-audio-1212"]
    assert wb["summary"]["shard_count"] == 10
    assert wb["total_bytes"] == sum(f["size_bytes"] for f in wb["files"])
    assert wb["total_bytes"] == 131932160
