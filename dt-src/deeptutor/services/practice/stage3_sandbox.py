"""Interactive Concept Alchemy & Causal Timeline drill builder."""

from __future__ import annotations

import re
from typing import Any


def build_alchemy_sandbox(entry: dict[str, Any]) -> dict[str, Any]:
    """Build Concept Alchemy + Causal Timeline interactive drill for a question."""
    topic = str(entry.get("section_title") or entry.get("material_title") or "核心定理").strip()
    explanation = str(entry.get("explanation") or "").strip()
    correct_answer = str(entry.get("correct_answer") or "").strip() or "目标结论"

    clauses = [
        c.strip(" -*>\t")
        for c in re.split(r"[\n。！？!?；;]+", explanation)
        if len(c.strip()) >= 6
    ]
    if len(clauses) >= 2:
        step_premise = clauses[0][:72]
        step_pivot = clauses[-1][:72]
    else:
        step_premise = f"核对「{topic}」题目约束与边界条件"
        step_pivot = f"应用关键推导规则推出结论：{correct_answer[:40]}"

    ingredients = [
        {"id": "premise", "label": f"条件基石：{topic}前提", "role": "essential"},
        {"id": "operator", "label": f"推演规则：{step_pivot[:28]}", "role": "essential"},
        {"id": "noise", "label": "干扰项：跳过定义域直接代值", "role": "distractor"},
    ]
    ordered_steps = [
        {"id": "s1", "text": f"1. 锚定已知：{step_premise}"},
        {"id": "s2", "text": f"2. 关键衔接：{step_pivot}"},
        {"id": "s3", "text": f"3. 验算收口：确认答案「{correct_answer[:40]}」与边界一致"},
    ]
    return {
        "entry_id": int(entry.get("id") or 0),
        "title": f"概念炼金与因果时间线 · {topic}",
        "ingredients": ingredients,
        "valid_pair": ["premise", "operator"],
        "synthesis_result": f"合成定理链路：{step_premise[:36]} ⇒ {correct_answer[:36]}",
        "timeline_steps": ordered_steps,
    }
