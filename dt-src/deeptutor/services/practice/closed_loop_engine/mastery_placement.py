"""Prerequisite traversal, placement generation and placement submission."""

from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path
import sqlite3
import time
from typing import Any
import uuid

from deeptutor.services.storage.sqlite_conn import open_sqlite

from .llm_helpers import (
    _call_llm_json,
    _load_topic_source_excerpts,
    _shuffle_four_options,
    _verify_mcq_with_blind_solver,
)
from .pedagogy import ensure_closed_loop_tables

logger = logging.getLogger(__name__)


# ── 4. DAG Topological Cascade Placement ("拓扑级联免修") ─────────────────────


def _compute_unmastered_prerequisite_closure(
    progress: Any,
) -> tuple[dict[str, set[str]], dict[str, str]]:
    """Build transitive unmastered prerequisite closure for each KP in a Mastery Path.

    Uses explicit `kp.prerequisite_ids` when authored; within any module that has
    zero explicit intra-module edges, conservatively treats earlier foundational
    (`memory`/`concept`) objectives in that module as prerequisites of the module's
    culminating objective so non-beginners still benefit from capstone exemption.
    """
    from deeptutor.learning import policy as learning_policy

    summary = learning_policy.map_summary(progress)
    mastered_ids: set[str] = set()
    kp_names: dict[str, str] = {}
    direct_prereqs: dict[str, set[str]] = {}

    for mod_sum in summary.get("modules") or []:
        for kp_sum in mod_sum.get("knowledge_points") or []:
            kid = str(kp_sum.get("id") or "")
            if not kid:
                continue
            kp_names[kid] = str(kp_sum.get("name") or kid)
            if kp_sum.get("mastered") or str(kp_sum.get("status") or "") == "mastered":
                mastered_ids.add(kid)

    for mod in getattr(progress, "modules", []) or []:
        pts = list(getattr(mod, "knowledge_points", []) or [])
        mod_ids = {p.id for p in pts}
        has_explicit_in_mod = any(set(p.prerequisite_ids or []) & mod_ids for p in pts)
        for idx, p in enumerate(pts):
            kp_names.setdefault(p.id, p.name)
            explicit = {req for req in (p.prerequisite_ids or []) if req and req != p.id}
            if not has_explicit_in_mod and idx == len(pts) - 1 and idx >= 1:
                # Capstone of an unlinked module: earlier KPs in the same module act as foundational rungs
                earlier = {pts[j].id for j in range(idx) if pts[j].id != p.id}
                explicit |= earlier
            direct_prereqs[p.id] = explicit

    closure: dict[str, set[str]] = {}

    def ancestors(kid: str, seen: set[str]) -> set[str]:
        if kid in closure:
            return closure[kid]
        acc: set[str] = set()
        for pre in direct_prereqs.get(kid, set()):
            if pre in seen:
                continue
            acc.add(pre)
            acc |= ancestors(pre, seen | {pre})
        closure[kid] = acc
        return acc

    unmastered_closure: dict[str, set[str]] = {}
    for kid in kp_names:
        all_anc = ancestors(kid, {kid})
        unmastered_closure[kid] = {anc for anc in all_anc if anc not in mastered_ids and anc != kid}

    return unmastered_closure, kp_names


def _prepare_mastery_placement_sync(
    path_id: str,
    max_questions: int,
) -> tuple[str, list[dict[str, Any]], set[str], str, int]:
    from deeptutor.learning import policy as learning_policy
    from deeptutor.learning.storage import LearningStore
    from deeptutor.multi_user.learning_access import assert_learning_path_access

    lstore = LearningStore()
    assert_learning_path_access(path_id, lstore=lstore)
    if not lstore.exists(path_id):
        raise LookupError("Mastery topic not found")

    progress = lstore.load(path_id)
    summary = learning_policy.map_summary(progress)
    topic_name = str(getattr(progress, "name", "") or path_id)
    unmastered_closure, kp_names = _compute_unmastered_prerequisite_closure(progress)

    modules = summary.get("modules") or []
    module_anchors: list[dict[str, Any]] = []
    overflow_candidates: list[dict[str, Any]] = []

    for mod in modules:
        mod_name = str(mod.get("name") or "")
        mod_obj_text = str(mod.get("objective") or "")
        unmastered_in_mod = [
            kp
            for kp in (mod.get("knowledge_points") or [])
            if not kp.get("mastered") and str(kp.get("status") or "") != "mastered"
        ]
        ranked_in_mod = sorted(
            unmastered_in_mod,
            key=lambda kp: len(unmastered_closure.get(str(kp.get("id") or ""), set())),
            reverse=True,
        )
        for idx, kp in enumerate(ranked_in_mod):
            kid = str(kp.get("id") or kp.get("name") or "")
            if not kid:
                continue
            cascade_ids = sorted(unmastered_closure.get(kid, set()))
            item = {
                "kp_id": kid,
                "kp_name": str(kp.get("name") or kid),
                "module_name": mod_name,
                "module_objective": mod_obj_text,
                "cascade_ids": cascade_ids,
                "cascade_names": [kp_names.get(cid, cid) for cid in cascade_ids],
            }
            if idx == 0:
                module_anchors.append(item)
            else:
                overflow_candidates.append(item)

    module_anchors.sort(key=lambda it: len(it["cascade_ids"]), reverse=True)
    overflow_candidates.sort(key=lambda it: len(it["cascade_ids"]), reverse=True)

    selected_targets: list[dict[str, Any]] = []
    covered_if_all_pass: set[str] = set()
    for candidate in module_anchors + overflow_candidates:
        if len(selected_targets) >= max_questions:
            break
        if candidate["kp_id"] in covered_if_all_pass and len(module_anchors) >= max_questions:
            continue
        selected_targets.append(candidate)
        covered_if_all_pass.add(candidate["kp_id"])
        covered_if_all_pass.update(candidate["cascade_ids"])

    source_excerpts = ""
    grounded_count = 0
    if selected_targets:
        source_excerpts, grounded_count = _load_topic_source_excerpts(
            lstore, path_id, max_chars=2400
        )

    return topic_name, selected_targets, covered_if_all_pass, source_excerpts, grounded_count


def _insert_placement_session_sync(
    db_path: Path,
    *,
    token: str,
    path_id: str,
    stored_items: list[dict[str, Any]],
    now: float,
) -> None:
    with open_sqlite(db_path, timeout=10) as conn:
        ensure_closed_loop_tables(conn)
        conn.execute(
            "INSERT INTO practice_placement_sessions(token, path_id, items_json, created_at) VALUES (?, ?, ?, ?)",
            (token, path_id, json.dumps(stored_items, ensure_ascii=False), now),
        )
        conn.commit()


async def generate_mastery_placement(
    db_path: Path,
    *,
    path_id: str,
    max_questions: int = 5,
    language: str = "zh",
) -> dict[str, Any]:
    zh = language.lower().startswith("zh")
    (
        topic_name,
        selected_targets,
        covered_if_all_pass,
        source_excerpts,
        grounded_count,
    ) = await asyncio.to_thread(_prepare_mastery_placement_sync, path_id, max_questions)

    if not selected_targets:
        return {
            "token": "",
            "path_id": path_id,
            "topic_name": topic_name,
            "questions": [],
            "all_mastered": True,
            "potential_exempted_total": 0,
        }

    sys_prompt = (
        "你是精通式学习的【拓扑级联摸底诊断专家】。下列每个节点都是章节中高阶锚点（答对将连带免修其前置基础链）。"
        "请针对每个节点各出 1 道高区分度的综合诊断四选一题（同时检验该节点及其核心前置基础是否扎实）。\n"
        "严格只输出 JSON："
        '{"items":[{"kp_id":"原样照抄kp_id","question":"综合诊断题干","choices":["正确项","前置概念误区干扰1","边界漏判干扰2","常见套公式干扰3"],"correct_index":0,"explanation":"1句话解析"}]}'
        if zh
        else "You are a topological placement diagnostician. Each target is a high-leverage anchor objective whose prerequisites cascade-exempt if passed. Generate ONE high-discrimination 4-choice diagnostic question per target.\n"
        "Return ONLY JSON: "
        '{"items":[{"kp_id":"exact kp_id","question":"stem","choices":["correct","d1","d2","d3"],"correct_index":0,"explanation":"1-sentence rationale"}]}'
    )
    prompt_targets = [
        {
            "kp_id": t["kp_id"],
            "kp_name": t["kp_name"],
            "module_name": t["module_name"],
            "prerequisites_covered": t["cascade_names"][:4],
        }
        for t in selected_targets
    ]
    source_context = (
        (
            "该课程绑定的真实教材原文节选（请严格依据教材定义、符号体系与重点命题）：\n"
            + source_excerpts
            + "\n\n"
        )
        if source_excerpts
        else ""
    )
    usr_prompt = f"主题：{topic_name}\n{source_context}拓扑锚点列表：\n" + json.dumps(
        prompt_targets, ensure_ascii=False, indent=2
    )

    llm_data = await _call_llm_json(sys_prompt, usr_prompt, timeout_sec=18.0)
    llm_by_id: dict[str, dict[str, Any]] = {}
    if llm_data and isinstance(llm_data.get("items"), list):
        for raw_item in llm_data["items"]:
            if isinstance(raw_item, dict) and raw_item.get("kp_id"):
                llm_by_id[str(raw_item["kp_id"])] = raw_item

    token = "pl_" + uuid.uuid4().hex[:20]
    stored_items: list[dict[str, Any]] = []
    client_questions: list[dict[str, Any]] = []

    for idx, target in enumerate(selected_targets):
        kp_id = target["kp_id"]
        kp_name = target["kp_name"]
        mod_name = target["module_name"]
        mod_obj = target["module_objective"]
        cascade_ids = target["cascade_ids"]
        cascade_names = target["cascade_names"]
        candidate = llm_by_id.get(kp_id)

        q_text = ""
        c_list: list[str] = []
        c_idx = 0
        exp_text = ""

        if candidate:
            q_text = str(candidate.get("question") or "").strip()
            raw_c = candidate.get("choices")
            if isinstance(raw_c, list) and len(raw_c) >= 4:
                c_list = [str(x).strip() for x in raw_c[:4] if str(x).strip()]
            try:
                c_idx = int(candidate.get("correct_index", 0))
            except (TypeError, ValueError):
                c_idx = 0
            exp_text = str(candidate.get("explanation") or "").strip()
            if q_text and len(c_list) >= 4:
                c_idx, _ = await _verify_mcq_with_blind_solver(
                    q_text,
                    c_list,
                    c_idx,
                    language=language,
                )

        if not q_text or len(c_list) < 4:
            prereq_clause = (
                f"（关联前置：{'、'.join(cascade_names[:2])}）" if cascade_names and zh else ""
            )
            obj_clause = (
                f"（模块目标：{mod_obj}）"
                if mod_obj and zh and not prereq_clause
                else prereq_clause
            )
            if zh:
                q_text = f"【拓扑锚点诊断 · {mod_name}】综合运用「{kp_name}」{obj_clause}时，下列哪项准确把握了其核心定义与前置适用条件？"
                c_list = [
                    f"先核验前置基础与定义域约束，再调用「{kp_name}」完成等价推演",
                    f"跳过前置可导/线性无关/收敛性等基础检验，直接无条件套用「{kp_name}」",
                    f"将「{kp_name}」的充分条件直接反推为充要条件套用于退化边界",
                    f"仅记忆「{kp_name}」表面符号形式，忽略底层几何或代数不变量",
                ]
                c_idx = 0
                exp_text = f"打通高阶锚点「{kp_name}」意味着你同时具备其前置基础条件判断能力。"
            else:
                q_text = f"[Topological Anchor · {mod_name}] When applying '{kp_name}', which statement accurately reflects both its conclusion and prerequisite constraints?"
                c_list = [
                    f"Verify prerequisite domain constraints first, then apply '{kp_name}'",
                    f"Apply '{kp_name}' unconditionally while skipping prerequisite checks",
                    f"Assume the converse of '{kp_name}' holds automatically on degenerate boundaries",
                    f"Treat '{kp_name}' purely as surface notation without checking invariants",
                ]
                c_idx = 0
                exp_text = f"Passing anchor '{kp_name}' confirms command of both the target and its foundational prerequisites."

        opts_map, correct_letter = _shuffle_four_options(c_list, c_idx, f"{token}:{idx}:{kp_id}")
        item_id = f"q_{idx + 1}"
        stored_items.append(
            {
                "item_id": item_id,
                "kp_id": kp_id,
                "kp_name": kp_name,
                "module_name": mod_name,
                "cascade_ids": cascade_ids,
                "cascade_names": cascade_names,
                "question": q_text,
                "options": opts_map,
                "correct_answer": correct_letter,
                "explanation": exp_text,
            }
        )
        client_questions.append(
            {
                "item_id": item_id,
                "kp_id": kp_id,
                "kp_name": kp_name,
                "module_name": mod_name,
                "cascaded_count": len(cascade_ids),
                "cascaded_names": cascade_names,
                "question": q_text,
                "options": opts_map,
            }
        )

    await asyncio.to_thread(
        _insert_placement_session_sync,
        db_path,
        token=token,
        path_id=path_id,
        stored_items=stored_items,
        now=time.time(),
    )

    return {
        "token": token,
        "path_id": path_id,
        "topic_name": topic_name,
        "questions": client_questions,
        "all_mastered": False,
        "potential_exempted_total": len(covered_if_all_pass),
        "grounded_sources_count": grounded_count,
    }


def _load_placement_session_sync(db_path: Path, *, token: str, path_id: str) -> dict[str, Any]:
    with open_sqlite(db_path, timeout=10) as conn:
        conn.row_factory = sqlite3.Row
        ensure_closed_loop_tables(conn)
        row = conn.execute(
            "SELECT * FROM practice_placement_sessions WHERE token = ? AND path_id = ?",
            (token, path_id),
        ).fetchone()
        if row is None:
            raise LookupError("Placement session not found")
        return dict(row)


def _mark_placement_submitted_sync(db_path: Path, *, token: str, exempted_count: int) -> None:
    with open_sqlite(db_path, timeout=10) as conn:
        ensure_closed_loop_tables(conn)
        conn.execute(
            "UPDATE practice_placement_sessions SET submitted = 1, cascaded_saved = ? WHERE token = ?",
            (exempted_count, token),
        )
        conn.commit()


def submit_mastery_placement(
    db_path: Path,
    *,
    path_id: str,
    token: str,
    answers: dict[str, str],
    language: str = "zh",
) -> dict[str, Any]:
    from deeptutor.learning import policy as learning_policy
    from deeptutor.learning.service import LearningService
    from deeptutor.learning.storage import LearningStore
    from deeptutor.multi_user.learning_access import assert_learning_path_access

    zh = language.lower().startswith("zh")
    lstore = LearningStore()
    assert_learning_path_access(path_id, lstore=lstore)
    record = _load_placement_session_sync(db_path, token=token, path_id=path_id)

    items: list[dict[str, Any]] = json.loads(record["items_json"])
    lstore = LearningStore()
    service = LearningService(lstore)
    _, kp_names = _compute_unmastered_prerequisite_closure(lstore.load(path_id))

    direct_ids: list[str] = []
    cascaded_ids: list[str] = []
    exempted_set: set[str] = set()
    weak_names: list[str] = []
    graded_rows: list[dict[str, Any]] = []

    direct_note = "摸底快测锚点免修通过" if zh else "Exempted via Fast-Track Anchor"
    cascade_note = "拓扑前置链级联免修通过" if zh else "Cascade-exempted via Prerequisite Graph"

    # First collect failed anchors so we never cascade-exempt a prerequisite of a failed item if shared
    passed_by_item: dict[str, bool] = {}
    for item in items:
        item_id = item["item_id"]
        kp_id = item["kp_id"]
        user_ans = str(answers.get(item_id) or answers.get(kp_id) or "").strip().upper()
        passed_by_item[item_id] = user_ans == str(item["correct_answer"]).strip().upper()

    failed_anchor_ids = {item["kp_id"] for item in items if not passed_by_item[item["item_id"]]}

    for item in items:
        item_id = item["item_id"]
        kp_id = item["kp_id"]
        user_ans = str(answers.get(item_id) or answers.get(kp_id) or "").strip().upper()
        correct_ans = str(item["correct_answer"]).strip().upper()
        passed = passed_by_item[item_id]
        item_cascaded_names: list[str] = []

        if passed:
            try:
                if kp_id not in exempted_set:
                    service.set_learner_mastery_override(
                        path_id, kp_id, mastered=True, note=direct_note
                    )
                    exempted_set.add(kp_id)
                direct_ids.append(kp_id)
                for pre_id in item.get("cascade_ids") or []:
                    if pre_id not in exempted_set and pre_id not in failed_anchor_ids:
                        service.set_learner_mastery_override(
                            path_id,
                            pre_id,
                            mastered=True,
                            note=cascade_note,
                        )
                        exempted_set.add(pre_id)
                        cascaded_ids.append(pre_id)
                        item_cascaded_names.append(kp_names.get(pre_id, pre_id))
            except Exception as exc:  # noqa: BLE001
                logger.warning("Placement override skipped for %s: %s", kp_id, exc)
        else:
            # Pinpoint foundational bottleneck first if the anchor has unmastered prerequisites!
            pre_names = item.get("cascade_names") or []
            if pre_names:
                bottleneck = f"{pre_names[0]} → {item['kp_name']}"
                if bottleneck not in weak_names:
                    weak_names.append(bottleneck)
            elif str(item["kp_name"]) not in weak_names:
                weak_names.append(str(item["kp_name"]))

        graded_rows.append(
            {
                "item_id": item_id,
                "kp_id": kp_id,
                "kp_name": item["kp_name"],
                "module_name": item["module_name"],
                "passed": passed,
                "user_answer": user_ans,
                "correct_answer": correct_ans,
                "explanation": item["explanation"],
                "cascaded_names": item_cascaded_names,
            }
        )

    _mark_placement_submitted_sync(db_path, token=token, exempted_count=len(exempted_set))

    updated_progress = lstore.load(path_id)
    ordered_exempted = direct_ids + [cid for cid in cascaded_ids if cid not in direct_ids]
    return {
        "path_id": path_id,
        "total_tested": len(items),
        "direct_passed_count": len(direct_ids),
        "cascaded_exempted_count": len(cascaded_ids),
        "cascaded_objective_names": [kp_names.get(cid, cid) for cid in cascaded_ids],
        "exempted_count": len(ordered_exempted),
        "exempted_objective_ids": ordered_exempted,
        "remaining_weak_objectives": weak_names,
        "results": graded_rows,
        "map": learning_policy.map_summary(updated_progress),
    }
