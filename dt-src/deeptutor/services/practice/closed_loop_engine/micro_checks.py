"""Turn micro-checks, isomorphic transfer challenges, derivation diagnosis, mastery placement & stats."""

from __future__ import annotations

import asyncio
from contextlib import closing
import hashlib
import json
import logging
from pathlib import Path
import re
import sqlite3
import time
from typing import Any, Literal
import uuid

from deeptutor.learning.pending import (
    call_with_supported_kwargs,
    derive_subject_id,
    is_chem_subject,
)
from deeptutor.services.cognition.objectives import record_practice_observation
from deeptutor.services.storage.sqlite_conn import open_sqlite

from .diagnostics import (
    _build_extractive_cloze_from_text,
    _legacy_step_fallback,
    list_active_blindspots,
    record_practice_cognitive_transition,
)
from .llm_helpers import (
    _call_llm_json,
    _clean_snippet,
    _grade_generative_sync,
    _load_reading_excerpt,
    _load_reading_excerpt_with_vision,
    _load_topic_source_excerpts,
    _shuffle_four_options,
    _tokenize_keywords,
    _valid_step_report,
    _verify_mcq_with_blind_solver,
    PracticeModelError,
)
from .pedagogy import (
    _OPTION_KEYS,
    QuestionMode,
    TransferVerdict,
    ensure_closed_loop_tables,
    get_pedagogy_mode,
)

logger = logging.getLogger(__name__)

def _try_reuse_staged_micro_check_sync(
    db_path: Path,
    *,
    clean_turn: str,
    session_id: str,
    material_id: str,
    material_title: str,
    locator: int,
    zh: bool,
    eff_subject_id: str,
    eff_kp_id: str,
) -> dict[str, Any] | None:
    if not db_path.exists():
        return None
    try:
        with closing(sqlite3.connect(db_path, timeout=4)) as conn, conn:
            conn.row_factory = sqlite3.Row
            has_sc = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='practice_staged_cards'"
            ).fetchone()
            if has_sc:
                from deeptutor.multi_user.learning_access import assigned_reading_material_ids

                allowed_ids = assigned_reading_material_ids()
                sc_acl_sql = ""
                sc_params: dict[str, Any] = {
                    "turn_id": clean_turn,
                    "session_id": session_id,
                    "material_id": material_id,
                    "locator": locator,
                }
                if allowed_ids is not None:
                    if allowed_ids:
                        sorted_ids = sorted(allowed_ids)
                        sc_ph = ",".join(f":acl_{idx}" for idx in range(len(sorted_ids)))
                        for idx, aid in enumerate(sorted_ids):
                            sc_params[f"acl_{idx}"] = aid
                        sc_acl_sql = f" AND (COALESCE(card.material_id, '') = '' OR card.material_id IN ({sc_ph}))"
                    else:
                        sc_acl_sql = " AND COALESCE(card.material_id, '') = ''"
                srow = conn.execute(
                    f"""
                    SELECT card.question, card.correct_answer, card.explanation, card.knowledge_point_id,
                           card.material_id, card.material_title, card.locator, card.status, card.turn_id
                    FROM practice_staged_cards AS card
                    JOIN sessions AS session ON session.id = card.session_id AND session.deleted_at IS NULL
                    WHERE card.session_id = :session_id
                      AND card.turn_id IN (:turn_id, (
                          SELECT id FROM turns
                          WHERE session_id = :session_id AND assistant_message_id = :turn_id
                      ))
                      AND (:material_id = '' OR card.material_id = :material_id)
                      AND (:locator = 0 OR card.locator = :locator)
                      AND card.status IN ('auto_enqueued', 'accepted')
                      AND card.question_type IN ('fill_in_blank', 'fill_blank', 'short_answer')
                      {sc_acl_sql}
                    ORDER BY card.created_at DESC LIMIT 1
                    """,  # nosec B608 - fixed scope SQL; values bound
                    sc_params,
                ).fetchone()
                if srow and str(srow["question"] or "").strip() and str(srow["correct_answer"] or "").strip():
                    ensure_closed_loop_tables(conn)
                    fast_id = "mc_" + uuid.uuid4().hex[:20]
                    raw_kp = str(srow["knowledge_point_id"] or "").strip()
                    has_kcr = conn.execute(
                        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='kc_registry'"
                    ).fetchone()
                    kp_lbl = raw_kp
                    if raw_kp and has_kcr:
                        kr = conn.execute("SELECT label FROM kc_registry WHERE kc_id = ? LIMIT 1", (raw_kp,)).fetchone()
                        if kr and str(kr[0] or "").strip():
                            kp_lbl = str(kr[0]).strip()
                    q_fast = str(srow["question"]).strip()
                    a_fast = str(srow["correct_answer"]).strip()
                    exp_fast = str(srow["explanation"] or "").strip()
                    hint_fast = "15 秒主动回忆关键公式或核心结论…" if zh else "Recall the key expression or core rule…"
                    kcs_fast = list(_tokenize_keywords(a_fast))[:4] or [a_fast[:24]]
                    loc_fast = int(srow["locator"] or 0)
                    mat_fast = str(srow["material_title"] or "") or material_title
                    fast_kp_id = raw_kp or eff_kp_id
                    fast_subject_id = derive_subject_id(
                        subject_id=eff_subject_id,
                        knowledge_point_id=fast_kp_id,
                    )
                    conn.execute(
                        """
                        INSERT INTO practice_micro_checks(
                            check_id, blindspot_tag, question, options_json, correct_answer, explanation,
                            session_id, turn_id, material_id, material_title, locator,
                            question_mode, expected_answer, key_concepts_json, prompt_hint,
                            subject_id, knowledge_point_id, created_at
                        ) VALUES (?, ?, ?, '{}', ?, ?, ?, ?, ?, ?, ?, 'generative', ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            fast_id,
                            kp_lbl[:32],
                            q_fast,
                            a_fast,
                            exp_fast,
                            session_id,
                            str(srow["turn_id"]),
                            str(srow["material_id"] or ""),
                            mat_fast,
                            max(0, loc_fast),
                            a_fast,
                            json.dumps(kcs_fast, ensure_ascii=False),
                            hint_fast,
                            fast_subject_id,
                            fast_kp_id,
                            time.time(),
                        ),
                    )
                    conn.commit()
                    return {
                        "check_id": fast_id,
                        "question_mode": "generative",
                        "blindspot_tag": kp_lbl[:32],
                        "question": q_fast,
                        "options": {},
                        "prompt_hint": hint_fast,
                        "material_title": mat_fast,
                        "locator": max(0, loc_fast),
                        "solver_verified": srow["status"] == "auto_enqueued",
                        "is_offline_fallback": False,
                        "extractive_cloze": None,
                    }
    except Exception as exc:  # noqa: BLE001
        logger.debug("micro_checks:L149 fallback skipped: %s", exc)
    return None


def _insert_micro_check_sync(
    db_path: Path,
    *,
    check_id: str,
    blindspot_tag: str,
    question_text: str,
    options_map: dict[str, str],
    correct_letter: str,
    explanation_text: str,
    session_id: str,
    turn_id: str,
    material_id: str,
    material_title: str,
    locator: int,
    q_mode: QuestionMode,
    expected_answer: str,
    key_concepts: list[str],
    prompt_hint: str,
    eff_subject_id: str,
    eff_kp_id: str,
    now: float,
) -> None:
    with open_sqlite(db_path, timeout=10) as conn:
        ensure_closed_loop_tables(conn)
        conn.execute(
            """
            INSERT INTO practice_micro_checks(
                check_id, blindspot_tag, question, options_json, correct_answer, explanation,
                session_id, turn_id, material_id, material_title, locator,
                question_mode, expected_answer, key_concepts_json, prompt_hint,
                subject_id, knowledge_point_id, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                check_id,
                blindspot_tag,
                question_text,
                json.dumps(options_map, ensure_ascii=False),
                correct_letter,
                explanation_text,
                session_id,
                turn_id,
                material_id,
                material_title,
                max(0, int(locator or 0)),
                q_mode,
                expected_answer,
                json.dumps(key_concepts, ensure_ascii=False),
                prompt_hint,
                eff_subject_id,
                eff_kp_id,
                now,
            ),
        )
        conn.commit()


async def generate_turn_micro_check(
    db_path: Path,
    *,
    user_prompt: str = "",
    assistant_answer: str,
    session_id: str = "",
    turn_id: str = "",
    material_id: str = "",
    material_title: str = "",
    locator: int = 0,
    mode: QuestionMode = "choice",
    language: str = "zh",
    subject_id: str = "",
    knowledge_point_id: str = "",
) -> dict[str, Any]:
    zh = language.lower().startswith("zh")
    q_mode: QuestionMode = "generative" if mode == "generative" else "choice"
    cite_suffix = f" [p.{locator}]" if locator > 0 else ""
    eff_kp_id = str(knowledge_point_id or "").strip()
    eff_subject_id = derive_subject_id(
        subject_id=subject_id,
        knowledge_point_id=eff_kp_id,
        material_title=material_title,
    )

    # Round 69 P0.2 (Q2): Fast-path `< 2ms` reuse of pre-staged micro-card when already audited post-turn!
    clean_turn = (turn_id or "").strip()
    if q_mode == "generative" and clean_turn and session_id:
        fast_result = await asyncio.to_thread(
            _try_reuse_staged_micro_check_sync,
            db_path,
            clean_turn=clean_turn,
            session_id=session_id,
            material_id=material_id,
            material_title=material_title,
            locator=locator,
            zh=zh,
            eff_subject_id=eff_subject_id,
            eff_kp_id=eff_kp_id,
        )
        if fast_result is not None:
            return fast_result

    if q_mode == "generative":
        sys_prompt = (
            "你是一位认知科学私人导师。学生刚读完一段讲解，请出一道 **30 秒生成式微测题（关键一步数值/公式填空，或 1 句话费曼因果追问）**，"
            "逼迫大脑主动提取生成（Generation Effect），杜绝靠排除法蒙选项。\n"
            "严格只输出 JSON："
            '{"blindspot_tag":"4到12字易错点标签","question":"简短精准的填空或1句话追问题干",'
            '"expected_answer":"标准数值/表达式或1句话核心结论","key_concepts":["核心词1","核心词2"],'
            '"prompt_hint":"输入提示（如：填入最终数值，或用1句话说明原因）","explanation":"2句话解析"}'
            if zh
            else "Design ONE 30-second generative recall check (a key-step numeric/formula fill-in or 1-sentence Feynman causal why-question) to trigger active generation rather than option elimination.\n"
            "Return ONLY JSON: "
            '{"blindspot_tag":"short tag","question":"stem","expected_answer":"concise target answer",'
            '"key_concepts":["concept1","concept2"],"prompt_hint":"input placeholder","explanation":"2-sentence explanation"}'
        )
    else:
        from deeptutor.services.practice.misconceptions import build_solve_first_mcq_instruction

        eedi_rule = build_solve_first_mcq_instruction(zh=zh)
        sys_prompt = (
            "你是一位极其敏锐的认知科学私人导师。学生刚刚读完一段 AI 讲解，极易产生「看懂了以为自己真会了」的流利度错觉。"
            "请从下面的问答中抓住最容易踩坑的 **1 个边界条件、隐含前提或因果方向**，出一道 30 秒可答完的高区分度四选一微测题（反事实追问或微变式应用，绝不考死记硬背原话）。\n"
            f"{eedi_rule}\n"
            "严格只输出 JSON 对象，格式："
            '{"blindspot_tag":"4到12字核心易错点标签","solved_answer":"先独立求出的正确答案","question":"题干（含清晰情境或条件变化）",'
            '"choices":["正确结论及原因","典型误区干扰项1","条件反转干扰项2","概念混淆干扰项3"],'
            '"correct_index":0,"distractor_misconceptions":{"1":{"code":"...","tag":"误区标签","reason":"为何错","bridge":"纠偏桥梁"},"2":{...},"3":{...}},'
            '"explanation":"2句话点透为何选该项及干扰项错在哪"}'
            if zh
            else "You are an expert cognitive-science tutor. Design ONE 30-second counterfactual or boundary-condition "
            "4-choice micro-check testing whether the learner truly grasped the underlying mechanism rather than feeling an illusion of fluency.\n"
            f"{eedi_rule}\n"
            "Return ONLY JSON: "
            '{"blindspot_tag":"short crux tag","solved_answer":"solved reference answer","question":"stem","choices":["correct","distractor1","distractor2","distractor3"],'
            '"correct_index":0,"distractor_misconceptions":{"1":{"code":"...","tag":"misconception","reason":"why wrong","bridge":"bridge"}},'
            '"explanation":"concise 2-sentence explanation"}'
        )

    source_excerpt, page_img_url, _ = await asyncio.to_thread(
        _load_reading_excerpt_with_vision, material_id, locator, max_chars=1200
    )
    source_context = ("教材对应页原文节选：\n" + source_excerpt) if source_excerpt else ""
    usr_prompt = (
        f"学习者提问：{(user_prompt or '').strip()[:600]}\n\n"
        f"刚才的讲解内容：{assistant_answer.strip()[:2400]}\n"
        f"{('教材来源：' + material_title + cite_suffix) if material_title else ''}\n"
        f"{source_context}"
    )

    llm_data = await _call_llm_json(sys_prompt, usr_prompt, image_data_url=page_img_url)
    check_id = "mc_" + uuid.uuid4().hex[:20]

    blindspot_tag = ""
    question_text = ""
    options_map: dict[str, str] = {}
    correct_letter = ""
    expected_answer = ""
    key_concepts: list[str] = []
    prompt_hint = ""
    explanation_text = ""
    solver_verified = False

    is_offline_fallback = False
    extractive_cloze: dict[str, Any] | None = None
    if q_mode == "generative":
        if llm_data:
            blindspot_tag = str(llm_data.get("blindspot_tag") or "").strip()[:32]
            question_text = str(llm_data.get("question") or "").strip()
            expected_answer = str(llm_data.get("expected_answer") or "").strip()
            raw_kc = llm_data.get("key_concepts")
            if isinstance(raw_kc, list):
                key_concepts = [str(k).strip() for k in raw_kc[:5] if str(k).strip()]
            prompt_hint = str(llm_data.get("prompt_hint") or "").strip()[:80]
            explanation_text = str(llm_data.get("explanation") or "").strip()

        if not question_text or not expected_answer:
            is_offline_fallback = True
            extractive_cloze = _build_extractive_cloze_from_text(
                source_excerpt or assistant_answer, language=language
            )
            topic_focus = _clean_snippet(user_prompt or material_title or assistant_answer, 32) or (
                "本段推导" if zh else "this derivation"
            )
            core_claim = _clean_snippet(assistant_answer, 72)
            if extractive_cloze is not None:
                blindspot_tag = blindspot_tag or _clean_snippet(topic_focus, 16) or (
                    "原文核心挖空" if zh else "Source Cloze"
                )
                question_text = extractive_cloze["prompt"]
                expected_answer = extractive_cloze["expected_answer"]
                key_concepts = [expected_answer]
                prompt_hint = extractive_cloze["hint"]
                explanation_text = f"{extractive_cloze['source_sentence']}{cite_suffix}"
            elif zh:
                blindspot_tag = blindspot_tag or "费曼一句话讲透前提"
                question_text = (
                    f"【费曼生成验真】不看上文原话，请用 1 句话（或关键公式条件）讲清：为什么「{topic_focus}」成立时不能漏掉其核心前提约束？"
                )
                expected_answer = core_claim or "必须先满足定理定义域与前置假设条件"
                key_concepts = list(_tokenize_keywords(expected_answer))[:4] or ["前提", "条件"]
                prompt_hint = "输入关键数值/公式，或用 1 句话写出核心依据…"
                explanation_text = f"主动用自己的话复述因果条件（生成效应）能立竿见影暴露隐性理解断点{cite_suffix}。"
            else:
                blindspot_tag = blindspot_tag or "Feynman Premise Check"
                question_text = (
                    f"[Generative Recall] In one concise sentence or formula condition, state the critical premise required for '{topic_focus}' to hold:"
                )
                expected_answer = core_claim or "Verify domain and prerequisite conditions first"
                key_concepts = list(_tokenize_keywords(expected_answer))[:4] or ["premise", "domain"]
                prompt_hint = "Enter the key expression, value, or 1-sentence reason…"
                explanation_text = f"Generating the governing condition in your own words defeats passive recognition illusions{cite_suffix}."
        correct_letter = expected_answer
    else:
        choices_list: list[str] = []
        correct_idx = 0
        if llm_data:
            blindspot_tag = str(llm_data.get("blindspot_tag") or "").strip()[:32]
            question_text = str(llm_data.get("question") or "").strip()
            raw_choices = llm_data.get("choices")
            if isinstance(raw_choices, list) and len(raw_choices) >= 4:
                choices_list = [str(c).strip() for c in raw_choices[:4] if str(c).strip()]
            try:
                correct_idx = int(llm_data.get("correct_index", 0))
            except (TypeError, ValueError):
                correct_idx = 0
            explanation_text = str(llm_data.get("explanation") or "").strip()
            if question_text and len(choices_list) >= 4:
                correct_idx, solver_verified = await _verify_mcq_with_blind_solver(
                    question_text,
                    choices_list,
                    correct_idx,
                    language=language,
                )

        if not question_text or len(choices_list) < 4:
            # Round 65 P1.2: Never synthesize giveaway throwaway distractors offline.
            # Downgrade honestly to extractive cloze / generative recall!
            is_offline_fallback = True
            q_mode = "generative"
            extractive_cloze = _build_extractive_cloze_from_text(
                source_excerpt or assistant_answer, language=language
            )
            topic_focus = _clean_snippet(user_prompt or material_title or assistant_answer, 36) or (
                "当前核心推导" if zh else "this derivation"
            )
            core_claim = _clean_snippet(
                (extractive_cloze["source_sentence"] if extractive_cloze else assistant_answer), 88
            )
            if extractive_cloze is not None:
                blindspot_tag = blindspot_tag or _clean_snippet(topic_focus, 16) or (
                    "原文核心挖空" if zh else "Source Cloze"
                )
                question_text = extractive_cloze["prompt"]
                expected_answer = extractive_cloze["expected_answer"]
                key_concepts = [expected_answer]
                prompt_hint = extractive_cloze["hint"]
                explanation_text = f"{extractive_cloze['source_sentence']}{cite_suffix}"
            elif zh:
                blindspot_tag = blindspot_tag or _clean_snippet(topic_focus, 16) or "适用前提与边界核验"
                question_text = (
                    f"【离线主动回忆】围绕「{topic_focus}」，请写出其最关键的成立前提或核心结论："
                )
                expected_answer = core_claim or "必须先满足定理定义域与前置假设条件"
                key_concepts = list(_tokenize_keywords(expected_answer))[:4] or ["前提", "条件"]
                prompt_hint = "填入关键公式/条件，或用 1 句话写出原文核心依据…"
                explanation_text = f"原文依据：{core_claim}{cite_suffix}"
            else:
                blindspot_tag = blindspot_tag or _clean_snippet(topic_focus, 20) or "Boundary & Premise Check"
                question_text = (
                    f"[Offline Active Recall] Regarding '{topic_focus}', write the governing premise or key result:"
                )
                expected_answer = core_claim or "Verify domain and prerequisite conditions first"
                key_concepts = list(_tokenize_keywords(expected_answer))[:4] or ["premise", "domain"]
                prompt_hint = "Enter the key expression, value, or 1-sentence grounded rule…"
                explanation_text = f"Grounded source: {core_claim}{cite_suffix}"
            options_map = {}
            correct_letter = expected_answer
        else:
            from deeptutor.services.practice.misconceptions import (
                remap_distractor_misconceptions_after_shuffle,
                save_distractor_misconceptions,
            )

            options_map, correct_letter = _shuffle_four_options(choices_list, correct_idx, check_id)
            remapped_misc = remap_distractor_misconceptions_after_shuffle(
                choices=choices_list,
                raw_misconceptions=(llm_data or {}).get("distractor_misconceptions"),
                correct_index=correct_idx,
                shuffled_options=options_map,
                correct_letter=correct_letter,
            )
            if remapped_misc:
                await asyncio.to_thread(
                    save_distractor_misconceptions, db_path, "micro_check", check_id, remapped_misc
                )

    if cite_suffix and cite_suffix.strip() not in explanation_text:
        explanation_text = f"{explanation_text.rstrip()} ({cite_suffix.strip()})"

    now = time.time()
    await asyncio.to_thread(
        _insert_micro_check_sync,
        db_path,
        check_id=check_id,
        blindspot_tag=blindspot_tag,
        question_text=question_text,
        options_map=options_map,
        correct_letter=correct_letter,
        explanation_text=explanation_text,
        session_id=session_id,
        turn_id=turn_id,
        material_id=material_id,
        material_title=material_title,
        locator=locator,
        q_mode=q_mode,
        expected_answer=expected_answer,
        key_concepts=key_concepts,
        prompt_hint=prompt_hint,
        eff_subject_id=eff_subject_id,
        eff_kp_id=eff_kp_id,
        now=now,
    )

    return {
        "check_id": check_id,
        "question_mode": q_mode,
        "blindspot_tag": blindspot_tag,
        "question": question_text,
        "options": options_map,
        "prompt_hint": prompt_hint,
        "material_title": material_title,
        "locator": max(0, int(locator or 0)),
        "solver_verified": solver_verified,
        "is_offline_fallback": is_offline_fallback,
        "extractive_cloze": extractive_cloze,
    }



def _load_micro_check_for_commit_sync(
    db_path: Path, check_id: str
) -> tuple[dict[str, Any], bool]:
    with open_sqlite(db_path, timeout=10) as conn:
        conn.row_factory = sqlite3.Row
        ensure_closed_loop_tables(conn)
        row = conn.execute(
            "SELECT * FROM practice_micro_checks WHERE check_id = ?",
            (check_id,),
        ).fetchone()
        if row is None:
            raise LookupError("Micro-check not found")
        record = dict(row)
        rec_mid = str(record.get("material_id") or "").strip()
        if rec_mid:
            from deeptutor.multi_user.learning_access import assert_learning_material

            assert_learning_material(rec_mid)
        raw_sid = str(record["session_id"] or "").strip()
        session_exists = False
        if raw_sid:
            has_tbl = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='sessions'"
            ).fetchone()
            if has_tbl:
                session_exists = bool(
                    conn.execute("SELECT 1 FROM sessions WHERE id = ?", (raw_sid,)).fetchone()
                )
    return record, session_exists


def _persist_micro_check_commit_sync(
    db_path: Path,
    *,
    check_id: str,
    entry_id: int,
    is_correct: bool,
    now: float,
    due_at: float,
    scheduled_days: float,
    normalized: str,
    grade_verdict: bool | None,
    grading_tier: str,
    pending_confirmation: bool,
    q_mode: QuestionMode,
    entry_payload: dict[str, Any],
) -> None:
    from deeptutor.services.practice.storage import initialize_practice

    with open_sqlite(db_path, timeout=10) as conn:
        initialize_practice(conn)
        ensure_closed_loop_tables(conn)
        conn.execute(
            "UPDATE notebook_entries SET resolved = ?, is_correct = ?, updated_at = ? WHERE id = ?",
            (1 if is_correct else 0, 1 if is_correct else 0, now, entry_id),
        )
        conn.execute(
            """
            INSERT INTO practice_review_state(
                entry_id, is_mistake, first_wrong_at, due_at, interval_days,
                ease, streak, lapses, review_count, last_review_at, version
            ) VALUES (?, ?, ?, ?, ?, 2.5, ?, ?, 1, ?, 1)
            ON CONFLICT(entry_id) DO UPDATE SET
                is_mistake = excluded.is_mistake,
                due_at = excluded.due_at,
                interval_days = excluded.interval_days,
                streak = excluded.streak,
                lapses = excluded.lapses,
                last_review_at = excluded.last_review_at,
                version = practice_review_state.version + 1
            """,
            (
                entry_id,
                0 if is_correct else 1,
                now,
                due_at,
                scheduled_days if is_correct else 1.0,
                1 if is_correct else 0,
                0 if is_correct else 1,
                now,
            ),
        )
        conn.execute(
            "UPDATE practice_micro_checks SET committed_entry_id = ? WHERE check_id = ?",
            (entry_id, check_id),
        )
        # R66 P0.1: every micro-check attempt is evidence (pass AND fail), so the
        # learner model, North Star and FSRS training data all see it.
        conn.execute(
            """INSERT OR IGNORE INTO practice_review_events(
                request_id, entry_id, rating, answer, reviewed_at, outcome_json,
                hint_level_used, answer_revealed
            ) VALUES (?, ?, ?, ?, ?, ?, 0, 0)""",
            (
                f"mc:{check_id}",
                entry_id,
                "good" if is_correct else "again",
                normalized,
                now,
                json.dumps(
                    {
                        "entry_id": entry_id,
                        "correct": grade_verdict,
                        "rating": "good" if is_correct else "again",
                        "self_report": False,
                        "grading_tier": grading_tier,
                        "pending_confirmation": pending_confirmation,
                        "source": "micro_check",
                        "question_mode": q_mode,
                        "interval_days": 3.0 if is_correct else 1.0,
                    },
                    ensure_ascii=False,
                ),
            ),
        )
        if pending_confirmation:
            from deeptutor.services.cognition.identity import scope_keys
            from deeptutor.services.cognition.practice import record_review

            user, workspace = scope_keys(None, None)
            record_review(
                conn,
                user_id=user,
                workspace_id=workspace,
                entry={"id": entry_id, **entry_payload},
                request_id=check_id,
                rating="good",
                outcome={"correct": True},
                now=now,
                kind="qualitative_rubric",
            )
        conn.commit()


def _lookup_nb_entry_subject_kp_sync(
    db_path: Path,
    *,
    entry_id: int,
    rec_kp_id: str,
    eff_kp: str,
    eff_sid: str,
) -> tuple[str, str]:
    if (eff_sid and rec_kp_id) or entry_id <= 0 or not db_path.exists():
        return eff_kp, eff_sid
    try:
        with open_sqlite(db_path, timeout=5) as nb_conn:
            nb_conn.row_factory = sqlite3.Row
            nb_cols = {
                r[1]
                for r in nb_conn.execute("PRAGMA table_info(notebook_entries)").fetchall()
            }
            sel_cols = ["knowledge_point_id"] if "knowledge_point_id" in nb_cols else []
            if "subject_id" in nb_cols:
                sel_cols.append("subject_id")
            if sel_cols:
                nb_r = nb_conn.execute(
                    f"SELECT {', '.join(sel_cols)} FROM notebook_entries WHERE id = ?",  # nosec B608
                    (entry_id,),
                ).fetchone()
                if nb_r:
                    nb_kp = (
                        str(nb_r["knowledge_point_id"] or "").strip()
                        if "knowledge_point_id" in sel_cols
                        else ""
                    )
                    nb_sid = (
                        str(nb_r["subject_id"] or "").strip()
                        if "subject_id" in sel_cols
                        else ""
                    )
                    eff_kp = rec_kp_id or nb_kp or eff_kp
                    eff_sid = eff_sid or derive_subject_id(
                        subject_id=nb_sid,
                        knowledge_point_id=eff_kp,
                    )
    except Exception:  # noqa: BLE001
        pass
    return eff_kp, eff_sid


async def commit_turn_micro_check(
    store: Any,
    *,
    check_id: str,
    user_answer: str,
    session_title: str = "",
    language: str = "zh",
) -> dict[str, Any]:
    db_path = Path(store.db_path)
    raw_ans = (user_answer or "").strip()
    if not raw_ans:
        raise ValueError("Answer must not be empty")

    record, session_exists = await asyncio.to_thread(
        _load_micro_check_for_commit_sync, db_path, check_id
    )
    raw_sid = str(record["session_id"] or "").strip()

    q_mode: QuestionMode = (
        "generative" if str(record.get("question_mode") or "choice") == "generative" else "choice"
    )
    options_map = json.loads(record["options_json"] or "{}")
    blindspot_tag = str(record["blindspot_tag"] or "")
    rec_kp_id = str(record.get("knowledge_point_id") or "").strip()
    rec_subject_id = derive_subject_id(
        subject_id=str(record.get("subject_id") or ""),
        knowledge_point_id=rec_kp_id or blindspot_tag,
    )
    locator = int(record["locator"] or 0)
    section_title = f"p.{locator}" if locator > 0 else ""

    if q_mode == "choice":
        normalized = raw_ans.upper()
        if normalized not in _OPTION_KEYS:
            raise ValueError("Answer must be A, B, C, or D")
        correct_ans = str(record["correct_answer"]).strip().upper()
        is_correct = normalized == correct_ans
        grade_verdict: bool | None = is_correct
        grading_tier = "option_match"
        feedback_note = str(record["explanation"])
        entry_q_type = "choice"
    else:
        from deeptutor.services.practice.grading import grade_recall

        normalized = raw_ans
        expected = str(record.get("expected_answer") or record.get("correct_answer") or "").strip()
        key_concepts = json.loads(record.get("key_concepts_json") or "[]")
        grade = await grade_recall(
            expected=expected,
            answer=raw_ans,
            question=str(record["question"]),
            key_concepts=key_concepts if isinstance(key_concepts, list) else [],
            language=language,
            subject_id=rec_subject_id,
            verifier_plugin="chemistry" if is_chem_subject(rec_subject_id) else "",
        )
        grade_verdict = grade.correct
        is_correct = grade.correct is True
        grading_tier = grade.tier
        if grade.correct is True:
            grade_note = grade.feedback or (
                "与标准答案等价！" if language.lower().startswith("zh") else "Equivalent to the reference."
            )
        elif grade.correct is False:
            grade_note = grade.feedback or (
                f"暂未与标准答案等价，参考答案：{expected}"
                if language.lower().startswith("zh")
                else f"Not equivalent to the reference: {expected}"
            )
        else:
            grade_note = (
                f"暂时无法自动判分，请对照参考答案：{expected}"
                if language.lower().startswith("zh")
                else f"Could not auto-grade; compare with the reference: {expected}"
            )
        correct_ans = expected
        feedback_note = f"{grade_note}\n{record['explanation']}".strip()
        entry_q_type = "fill_in_blank"
    # R66 Q1: an LLM-only pass is pending confirmation, never independent mastery.
    pending_confirmation = bool(is_correct and grading_tier in {"llm", "llm_strict"})

    tagged_explanation = (
        f"【盲点切片：{blindspot_tag}】\n{feedback_note}"
        if blindspot_tag
        else feedback_note
    )

    valid_session_id = raw_sid if session_exists else ""
    origin_type = "conversation" if valid_session_id else "document_analysis"
    origin_ref = valid_session_id if valid_session_id else str(record["material_id"] or raw_sid or "closed-loop")
    entry_payload = {
        "session_id": valid_session_id,
        "session_title": session_title,
        "origin_type": origin_type,
        "origin_ref": origin_ref,
        "turn_id": str(record["turn_id"] or ""),
        "question_id": check_id,
        "question": str(record["question"]),
        "question_type": entry_q_type,
        "options": options_map,
        "correct_answer": correct_ans,
        "explanation": tagged_explanation,
        "difficulty": "medium",
        "user_answer": normalized,
        "is_correct": is_correct,
        "source": "immersive_reading" if record["material_id"] else "deep_question",
        "assessment_type": "focus_check",
        "result": "correct" if is_correct else "incorrect",
        "material_id": str(record["material_id"] or ""),
        "material_title": str(record["material_title"] or ""),
        "section_id": str(locator) if locator > 0 else "",
        "section_title": section_title,
        "knowledge_point_id": blindspot_tag,
        "attempt_count": 1,
    }

    from deeptutor.reading.paper_guard import enforce_paper_fsrs_guard

    guard = await asyncio.to_thread(
        enforce_paper_fsrs_guard,
        str(record["material_id"] or ""),
        source="micro_check",
    )
    entry_id = 0
    if guard.allowed:
        await store.upsert_notebook_entries(valid_session_id or None, [entry_payload])
        saved = await store.find_notebook_entry_by_origin(
            entry_payload["origin_type"],
            origin_ref,
            check_id,
            turn_id=entry_payload["turn_id"],
        )
        entry_id = int(saved["id"]) if saved and saved.get("id") else 0

    now = time.time()
    scheduled_days = 1.0 if pending_confirmation else (3.0 if is_correct else 0.0)
    due_at = now + scheduled_days * 86400

    if entry_id > 0:
        await asyncio.to_thread(
            _persist_micro_check_commit_sync,
            db_path,
            check_id=check_id,
            entry_id=entry_id,
            is_correct=is_correct,
            now=now,
            due_at=due_at,
            scheduled_days=scheduled_days,
            normalized=normalized,
            grade_verdict=grade_verdict,
            grading_tier=grading_tier,
            pending_confirmation=pending_confirmation,
            q_mode=q_mode,
            entry_payload=entry_payload,
        )

    synced_kps: list[str] = []
    if not pending_confirmation:
        synced_kps = await asyncio.to_thread(
            record_practice_observation,
            store.db_path,
            event_kind="micro_check",
            blindspot_tag=blindspot_tag,
            material_id=str(record["material_id"] or ""),
            question_text=str(record["question"] or ""),
            passed=is_correct,
            source_id=check_id,
        )
    await asyncio.to_thread(
        record_practice_cognitive_transition,
        concept_label=blindspot_tag or _clean_snippet(str(record["question"] or ""), 40),
        epistemic_state=(
            "fragile" if pending_confirmation else ("mastered" if is_correct else "misconception")
        ),
        summary=(
            f"微测 AI 判分通过（待延迟复核）：{blindspot_tag}"
            if pending_confirmation
            else (
                f"微测当堂验真通过：{blindspot_tag}"
                if is_correct
                else f"微测暴露流利度错觉并入错题闭环：{blindspot_tag}"
            )
        ),
        surface="reading" if str(record["material_id"] or "").strip() else "chat",
        evidence_ref=f"micro_check:{check_id}",
    )

    distractor_misc: dict[str, str] | None = None
    if q_mode == "choice" and not is_correct:
        from deeptutor.services.practice.misconceptions import (
            copy_distractor_misconceptions,
            lookup_distractor_misconception,
        )

        # 3-tier subject/KC fallback: record -> synced_kps -> notebook_entries
        eff_kp = rec_kp_id or (str(synced_kps[0]) if synced_kps else "") or blindspot_tag
        eff_sid = rec_subject_id or derive_subject_id(knowledge_point_id=eff_kp)
        eff_kp, eff_sid = await asyncio.to_thread(
            _lookup_nb_entry_subject_kp_sync,
            db_path,
            entry_id=entry_id,
            rec_kp_id=rec_kp_id,
            eff_kp=eff_kp,
            eff_sid=eff_sid,
        )

        if entry_id > 0:
            await asyncio.to_thread(
                copy_distractor_misconceptions, db_path, "micro_check", check_id, "entry", entry_id
            )
        distractor_misc = await asyncio.to_thread(
            call_with_supported_kwargs,
            lookup_distractor_misconception,
            db_path,
            "micro_check",
            check_id,
            normalized,
            question=str(record["question"] or ""),
            correct_text=str(options_map.get(correct_ans) or ""),
            wrong_text=str(options_map.get(normalized) or ""),
            language=language,
            explanation=str(record["explanation"] or ""),
            options=options_map if isinstance(options_map, dict) else None,
            question_type=q_mode,
            material_title=str(record["material_title"] or ""),
            subject_id=eff_sid,
            knowledge_point_id=eff_kp,
        )

    return {
        "check_id": check_id,
        "question_mode": q_mode,
        "is_correct": is_correct,
        "correct_answer": correct_ans,
        "explanation": feedback_note,
        "blindspot_tag": blindspot_tag,
        "entry_id": entry_id,
        "scheduled_in_days": int(scheduled_days),
        "synced_mastery_kps": synced_kps,
        "grading_tier": grading_tier,
        "pending_confirmation": pending_confirmation,
        "misconception_code": (distractor_misc or {}).get("code", ""),
        "misconception_tag": (distractor_misc or {}).get("tag", ""),
        "misconception_reason": (distractor_misc or {}).get("reason", ""),
        "misconception_bridge": (distractor_misc or {}).get("bridge", ""),
    }


# ── 3. Root-Cause Diagnosis + Isomorphic Transfer + Step-Level Bug Slicer ───


def _insert_transfer_challenge_sync(
    db_path: Path,
    *,
    challenge_id: str,
    entry_id: int,
    diagnosis_tag: str,
    diagnosis_detail: str,
    variant_q: str,
    options_map: dict[str, str],
    correct_letter: str,
    variant_exp: str,
    was_correct: bool,
    q_mode: QuestionMode,
    expected_answer: str,
    key_concepts: list[str],
    prompt_hint: str,
    now: float,
) -> None:
    with open_sqlite(db_path, timeout=10) as conn:
        ensure_closed_loop_tables(conn)
        conn.execute(
            """
            INSERT INTO practice_transfer_challenges(
                challenge_id, entry_id, diagnosis_tag, diagnosis_detail,
                question, options_json, correct_answer, explanation,
                was_original_correct, question_mode, expected_answer,
                key_concepts_json, prompt_hint, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                challenge_id,
                entry_id,
                diagnosis_tag,
                diagnosis_detail,
                variant_q,
                json.dumps(options_map, ensure_ascii=False),
                correct_letter,
                variant_exp,
                1 if was_correct else 0,
                q_mode,
                expected_answer,
                json.dumps(key_concepts, ensure_ascii=False),
                prompt_hint,
                now,
            ),
        )
        conn.commit()


async def create_transfer_challenge(
    db_path: Path,
    *,
    entry: dict[str, Any],
    user_answer: str = "",
    was_correct: bool = False,
    mode: QuestionMode = "choice",
    focus_bug: str = "",
    language: str = "zh",
) -> dict[str, Any]:
    zh = language.lower().startswith("zh")
    q_mode: QuestionMode = "generative" if mode == "generative" else "choice"
    entry_id = int(entry["id"])
    orig_q = str(entry.get("question") or "").strip()
    orig_opts = entry.get("options") or {}
    orig_ans = str(entry.get("correct_answer") or "").strip()
    orig_exp = str(entry.get("explanation") or "").strip()
    kp_hint = str(focus_bug or entry.get("knowledge_point_id") or entry.get("section_title") or "").strip()

    opts_formatted = "\n".join(f"{k}. {v}" for k, v in orig_opts.items()) if isinstance(orig_opts, dict) else ""

    if q_mode == "generative":
        sys_prompt = (
            "你是专治「背答案与排除法假学会」的同构变式导师。\n"
            "1. 提炼「错因病灶标签」（4～12字）与 1～2 句卡点剖析；\n"
            "2. 构造一道 **生成式同构变式题（数值/关键表达式填空，或 1 句话费曼讲清因果）**：考查同一底层规律但换全新情境或数值，不给选择题选项！\n"
            "严格只输出 JSON："
            '{"diagnosis_tag":"错因病灶标签","diagnosis_detail":"卡点剖析",'
            '"question":"全新的生成式同构变式题干","expected_answer":"标准数值/公式或1句话关键判据",'
            '"key_concepts":["核心词1","核心词2"],"prompt_hint":"输入提示","explanation":"完整推导"}'
            if zh
            else "Author a generative isomorphic transfer challenge (numeric/formula fill-in or 1-sentence Feynman causal explanation, NO multiple choice).\n"
            "Return ONLY JSON: "
            '{"diagnosis_tag":"tag","diagnosis_detail":"detail","question":"new stem",'
            '"expected_answer":"concise target","key_concepts":["c1","c2"],"prompt_hint":"placeholder","explanation":"derivation"}'
        )
    else:
        sys_prompt = (
            "你是专治「背原题假学会」的同构变式出题导师。\n"
            "任务：\n"
            "1. 根据原题、标准答案与学生刚才的作答，提炼 1 个精准的「错因病灶标签」（4～12字）和 1～2 句「卡点诊断」；\n"
            "2. 立即构造一道 **同构变式题（Isomorphic Transfer Question）**：必须考查**完全相同的底层定理、逻辑结构与易错陷阱**，"
            "但**彻底更换表面情境、符号名称或具体数值**，使得靠记忆原题答案字母或数字完全失效！\n"
            "严格只输出 JSON："
            '{"diagnosis_tag":"错因病灶标签","diagnosis_detail":"针对学生作答的卡点剖析",'
            '"question":"全新的同构变式题干（不能照抄原题句子）",'
            '"choices":["变式正确项","同陷阱干扰项1","常见偏误项2","边界混淆项3"],'
            '"correct_index":0,"explanation":"变式题完整推导与防坑总结"}'
            if zh
            else "You are an expert tutor specializing in isomorphic transfer verification.\n"
            "1. Diagnose the root-cause misconception in `diagnosis_tag` (short phrase) and `diagnosis_detail` (1–2 sentences).\n"
            "2. Author an **Isomorphic Variant Question** that tests the EXACT SAME underlying principle and cognitive trap, "
            "while changing surface context, variables, and numbers so memorizing the old option letter fails.\n"
            "Return ONLY JSON: "
            '{"diagnosis_tag":"tag","diagnosis_detail":"detail","question":"new isomorphic stem",'
            '"choices":["correct","trap1","trap2","trap3"],"correct_index":0,"explanation":"derivation"}'
        )

    entry_mat_id = str(entry.get("material_id") or "")
    sec_raw = str(entry.get("section_id") or entry.get("section_title") or "")
    loc_digits = re.search(r"(\d+)", sec_raw)
    entry_loc = int(loc_digits.group(1)) if loc_digits else 0
    source_excerpt = await asyncio.to_thread(
        _load_reading_excerpt, entry_mat_id, entry_loc, max_chars=1100
    )

    options_context = ("原选项：\n" + opts_formatted) if opts_formatted else ""
    source_context = ("教材对应页原文依据：\n" + source_excerpt) if source_excerpt else ""
    usr_prompt = (
        f"原题：{orig_q}\n"
        f"{options_context}\n"
        f"原题标准答案：{orig_ans}\n"
        f"原题解析：{orig_exp[:800]}\n"
        f"{source_context}\n"
        f"{('已定位演算病灶：' + focus_bug) if focus_bug else ''}\n"
        f"学生刚才作答：{user_answer or '(未填)'}（原题判定：{'答对，需防背答案验真' if was_correct else '答错，需靶向消杀'}）"
    )

    llm_data = await _call_llm_json(sys_prompt, usr_prompt, timeout_sec=15.0)
    challenge_id = "tr_" + uuid.uuid4().hex[:20]

    diagnosis_tag = ""
    diagnosis_detail = ""
    variant_q = ""
    options_map: dict[str, str] = {}
    correct_letter = ""
    expected_answer = ""
    key_concepts: list[str] = []
    prompt_hint = ""
    variant_exp = ""
    solver_verified = False

    if q_mode == "generative":
        if llm_data:
            diagnosis_tag = str(llm_data.get("diagnosis_tag") or "").strip()[:32]
            diagnosis_detail = str(llm_data.get("diagnosis_detail") or "").strip()
            variant_q = str(llm_data.get("question") or "").strip()
            expected_answer = str(llm_data.get("expected_answer") or "").strip()
            raw_kc = llm_data.get("key_concepts")
            if isinstance(raw_kc, list):
                key_concepts = [str(k).strip() for k in raw_kc[:5] if str(k).strip()]
            prompt_hint = str(llm_data.get("prompt_hint") or "").strip()[:80]
            variant_exp = str(llm_data.get("explanation") or "").strip()

        if not variant_q or not expected_answer:
            return {"status": "model_required" if not llm_data else "verification_failed"}
        correct_letter = expected_answer
    else:
        choices_list: list[str] = []
        correct_idx = 0
        if llm_data:
            diagnosis_tag = str(llm_data.get("diagnosis_tag") or "").strip()[:32]
            diagnosis_detail = str(llm_data.get("diagnosis_detail") or "").strip()
            variant_q = str(llm_data.get("question") or "").strip()
            raw_choices = llm_data.get("choices")
            if isinstance(raw_choices, list) and len(raw_choices) >= 4:
                choices_list = [str(c).strip() for c in raw_choices[:4] if str(c).strip()]
            try:
                correct_idx = int(llm_data.get("correct_index", 0))
            except (TypeError, ValueError):
                correct_idx = 0
            variant_exp = str(llm_data.get("explanation") or "").strip()
            if variant_q and len(choices_list) >= 4:
                correct_idx, solver_verified = await _verify_mcq_with_blind_solver(
                    variant_q,
                    choices_list,
                    correct_idx,
                    language=language,
                    verify_all_topics=True,
                )

        if not variant_q or len(choices_list) < 4 or not solver_verified:
            return {"status": "model_required" if not llm_data else "verification_failed"}
        options_map, correct_letter = _shuffle_four_options(choices_list, correct_idx, challenge_id)

    now = time.time()
    await asyncio.to_thread(
        _insert_transfer_challenge_sync,
        db_path,
        challenge_id=challenge_id,
        entry_id=entry_id,
        diagnosis_tag=diagnosis_tag,
        diagnosis_detail=diagnosis_detail,
        variant_q=variant_q,
        options_map=options_map,
        correct_letter=correct_letter,
        variant_exp=variant_exp,
        was_correct=was_correct,
        q_mode=q_mode,
        expected_answer=expected_answer,
        key_concepts=key_concepts,
        prompt_hint=prompt_hint,
        now=now,
    )

    return {
        "challenge_id": challenge_id,
        "entry_id": entry_id,
        "question_mode": q_mode,
        "diagnosis_tag": diagnosis_tag,
        "diagnosis_detail": diagnosis_detail,
        "question": variant_q,
        "options": options_map,
        "prompt_hint": prompt_hint,
        "was_original_correct": was_correct,
        "solver_verified": solver_verified,
    }


def _verify_transfer_challenge_db_sync(
    db_path: Path,
    *,
    entry_id: int,
    challenge_id: str,
    raw_ans: str,
    now: float,
) -> tuple[dict[str, Any], QuestionMode, bool, TransferVerdict, str, str, float, str, str, str]:
    from deeptutor.services.practice.storage import initialize_practice

    entry_question = ""
    entry_material = ""
    entry_kc = ""
    with open_sqlite(db_path, timeout=10) as conn:
        conn.row_factory = sqlite3.Row
        initialize_practice(conn)
        ensure_closed_loop_tables(conn)
        row = conn.execute(
            "SELECT * FROM practice_transfer_challenges WHERE challenge_id = ? AND entry_id = ?",
            (challenge_id, entry_id),
        ).fetchone()
        if row is None:
            raise LookupError("Transfer challenge not found")

        record = dict(row)
        nb_cols = {
            r[1] for r in conn.execute("PRAGMA table_info(notebook_entries)").fetchall()
        }
        nb_select = ["question", "material_id", "knowledge_point_id"]
        if "subject_id" in nb_cols:
            nb_select.append("subject_id")
        if "verifier_plugin" in nb_cols:
            nb_select.append("verifier_plugin")
        nb_row = conn.execute(
            f"SELECT {', '.join(nb_select)} FROM notebook_entries WHERE id = ?",  # nosec B608
            (entry_id,),
        ).fetchone()
        entry_subject_raw = ""
        entry_vp_raw = ""
        if nb_row:
            entry_question = str(nb_row["question"] or "")
            entry_material = str(nb_row["material_id"] or "")
            entry_kc = str(nb_row["knowledge_point_id"] or "")
            if "subject_id" in nb_cols:
                entry_subject_raw = str(nb_row["subject_id"] or "")
            if "verifier_plugin" in nb_cols:
                entry_vp_raw = str(nb_row["verifier_plugin"] or "")
        entry_subject_id = derive_subject_id(
            subject_id=entry_subject_raw,
            knowledge_point_id=entry_kc,
            verifier_plugin=entry_vp_raw,
        )
        if not entry_subject_id and entry_kc:
            try:
                has_ckc = conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='cognitive_kcs'"
                ).fetchone()
                if has_ckc:
                    krow = conn.execute(
                        "SELECT label FROM cognitive_kcs WHERE kc_id = ? LIMIT 1",
                        (entry_kc,),
                    ).fetchone()
                    if krow and str(krow[0] or "").strip():
                        entry_subject_id = derive_subject_id(kc_id=str(krow[0]).strip())
            except Exception:  # noqa: BLE001
                pass
        entry_vplugin = entry_vp_raw or ("chemistry" if is_chem_subject(entry_subject_id) else "")

        q_mode: QuestionMode = (
            "generative" if str(record.get("question_mode") or "choice") == "generative" else "choice"
        )
        was_orig_correct = bool(record["was_original_correct"])

        if q_mode == "choice":
            normalized = raw_ans.upper()
            if normalized not in _OPTION_KEYS:
                raise ValueError("Answer must be A, B, C, or D")
            correct_ans = str(record["correct_answer"]).strip().upper()
            passed = normalized == correct_ans
            explanation_out = str(record["explanation"])
        else:
            normalized = raw_ans
            expected = str(record.get("expected_answer") or record.get("correct_answer") or "").strip()
            key_concepts = json.loads(record.get("key_concepts_json") or "[]")
            passed, grade_note = _grade_generative_sync(
                expected_answer=expected,
                key_concepts=key_concepts if isinstance(key_concepts, list) else [],
                user_answer=raw_ans,
                question=str(record.get("question") or ""),
                subject_id=entry_subject_id,
                verifier_plugin=entry_vplugin,
            )
            correct_ans = expected
            explanation_out = f"{grade_note}\n{record['explanation']}".strip()

        verdict: TransferVerdict
        if passed:
            verdict = "transfer_mastered"
            scheduled_days = 4.0
        elif was_orig_correct:
            verdict = "illusion_caught"
            scheduled_days = 0.0
        else:
            verdict = "still_blocked"
            scheduled_days = 0.0

        conn.execute(
            """
            UPDATE practice_transfer_challenges
            SET verified = 1, passed = ?, user_answer = ?, verified_at = ?
            WHERE challenge_id = ?
            """,
            (1 if passed else 0, normalized, now, challenge_id),
        )

        from deeptutor.reading.paper_guard import enforce_paper_fsrs_guard

        if enforce_paper_fsrs_guard(entry_material, source="transfer_challenge").allowed:
            if passed:
                conn.execute(
                    "UPDATE notebook_entries SET resolved = 1, updated_at = ? WHERE id = ?",
                    (now, entry_id),
                )
                conn.execute(
                    """
                    INSERT INTO practice_review_state(
                        entry_id, is_mistake, first_wrong_at, due_at, interval_days,
                        ease, streak, lapses, review_count, last_review_at, version
                    ) VALUES (?, 0, ?, ?, 4.0, 2.6, 1, 0, 1, ?, 1)
                    ON CONFLICT(entry_id) DO UPDATE SET
                        is_mistake = 0,
                        due_at = MAX(practice_review_state.due_at, ?),
                        interval_days = MAX(practice_review_state.interval_days, 4.0),
                        last_review_at = ?
                    """,
                    (entry_id, now, now + 4.0 * 86400, now, now + 4.0 * 86400, now),
                )
            else:
                conn.execute(
                    "UPDATE notebook_entries SET resolved = 0, is_correct = 0, updated_at = ? WHERE id = ?",
                    (now, entry_id),
                )
                conn.execute(
                    """
                    INSERT INTO practice_review_state(
                        entry_id, is_mistake, first_wrong_at, due_at, interval_days,
                        ease, streak, lapses, review_count, last_review_at, version
                    ) VALUES (?, 1, ?, ?, 1.0, 2.3, 0, 1, 1, ?, 1)
                    ON CONFLICT(entry_id) DO UPDATE SET
                        is_mistake = 1,
                        due_at = ?,
                        interval_days = 1.0,
                        streak = 0,
                        lapses = practice_review_state.lapses + 1,
                        last_review_at = ?
                    """,
                    (entry_id, now, now, now, now, now),
                )
        conn.commit()
    return (
        record,
        q_mode,
        passed,
        verdict,
        correct_ans,
        explanation_out,
        scheduled_days,
        entry_question,
        entry_material,
        entry_kc,
    )


def verify_transfer_challenge(
    db_path: Path,
    *,
    entry_id: int,
    challenge_id: str,
    answer: str,
) -> dict[str, Any]:
    raw_ans = (answer or "").strip()
    if not raw_ans:
        raise ValueError("Answer must not be empty")

    now = time.time()
    (
        record,
        q_mode,
        passed,
        verdict,
        correct_ans,
        explanation_out,
        scheduled_days,
        entry_question,
        entry_material,
        entry_kc,
    ) = _verify_transfer_challenge_db_sync(
        db_path,
        entry_id=entry_id,
        challenge_id=challenge_id,
        raw_ans=raw_ans,
        now=now,
    )

    synced_kps = record_practice_observation(
        db_path,
        event_kind="transfer_challenge",
        blindspot_tag=entry_kc or str(record["diagnosis_tag"] or ""),
        material_id=entry_material,
        question_text=f"{entry_question} {record['question']}",
        passed=passed,
        source_id=challenge_id,
    )
    record_practice_cognitive_transition(
        concept_label=str(record["diagnosis_tag"] or _clean_snippet(entry_question, 40)),
        epistemic_state="mastered" if passed else "misconception",
        summary=(
            f"同构迁移验真通过（彻底攻克旧盲点）：{record['diagnosis_tag']}"
            if passed
            else (
                f"原题答对但同构变式拦截出「假会」：{record['diagnosis_tag']}"
                if verdict == "illusion_caught"
                else f"同构变式仍受阻，需强化补根：{record['diagnosis_tag']}"
            )
        ),
        surface="quiz",
        evidence_ref=f"transfer:{challenge_id}",
    )

    return {
        "challenge_id": challenge_id,
        "entry_id": entry_id,
        "question_mode": q_mode,
        "passed": passed,
        "verdict": verdict,
        "correct_answer": correct_ans,
        "explanation": explanation_out,
        "diagnosis_tag": str(record["diagnosis_tag"]),
        "scheduled_in_days": int(scheduled_days),
        "synced_mastery_kps": synced_kps,
    }


def _insert_step_diagnosis_sync(
    db_path: Path,
    *,
    diag_id: str,
    entry_id: int,
    step_num: int,
    step_quote: str,
    bug_tag: str,
    diagnosis: str,
    fix_guide: str,
    now: float,
) -> tuple[int, str, str, str, str] | None:
    """Claim this draft or return the original report on a concurrent replay."""
    with open_sqlite(db_path, timeout=10) as conn:
        ensure_closed_loop_tables(conn)
        inserted = conn.execute(
            """
            INSERT INTO practice_step_diagnoses(
                diag_id, entry_id, broken_step_number, broken_step_text,
                bug_tag, diagnosis, fix_guide, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(diag_id) DO NOTHING
            """,
            (diag_id, entry_id, step_num, step_quote, bug_tag, diagnosis, fix_guide, now),
        )
        conn.commit()
        if inserted.rowcount == 1:
            return None
        row = conn.execute(
            """SELECT broken_step_number, broken_step_text, bug_tag, diagnosis, fix_guide
               FROM practice_step_diagnoses WHERE diag_id = ?""",
            (diag_id,),
        ).fetchone()
        if row is None:
            raise LookupError("The saved diagnosis is no longer available.")
        return tuple(row)


async def diagnose_derivation_steps(
    db_path: Path,
    *,
    entry: dict[str, Any],
    steps_text: str,
    language: str = "zh",
) -> dict[str, Any]:
    """Pinpoint the exact first broken line in a learner's multi-step scratchpad derivation."""
    zh = language.lower().startswith("zh")
    from ..step_verifier import (
        _scrub_spoiler,
        check_step_limit,
        classify_step_k_misconception,
        has_substitution_bounds_error,
        split_derivation_steps,
    )

    draft = (steps_text or "").strip()
    if "\n" not in draft and "\r" not in draft:
        draft = re.sub(r"(?<!\\);", "\n", draft)
    raw_lines = split_derivation_steps(draft)
    if not raw_lines:
        raise ValueError("Derivation steps must not be empty")
    check_step_limit(raw_lines, zh=zh)
    numbered = "\n".join(f"Step {idx + 1}: {ln}" for idx, ln in enumerate(raw_lines))
    orig_q = str(entry.get("question") or "")
    orig_ans = str(entry.get("correct_answer") or "")
    orig_exp = str(entry.get("explanation") or "")

    sys_p = (
        "你是专精步骤级排错的理工科/逻辑导师。请逐行审阅学生的演算草稿，精准找出 **第一个出现逻辑/代数/前提失误的步骤行号**，不要笼统批评。\n"
        "没有明确错误或无法核实时返回 {}。不得透露标准答案。严格只输出 JSON："
        '{"broken_step_number":行号整数,"broken_step_text":"原样摘录出错那一步",'
        '"bug_tag":"4到14字步骤病灶标签","diagnosis":"一针见血指出这步为什么不等价或漏了什么条件",'
        '"fix_guide":"给出修正这一步的最小提示"}'
        if zh
        else "Inspect the learner's step-by-step work and locate the FIRST step where an algebraic, domain, or logical error occurs.\n"
        "Return {} if no error is established. Do not reveal the reference answer. Return ONLY JSON: "
        '{"broken_step_number":1,"broken_step_text":"exact step text","bug_tag":"short bug tag",'
        '"diagnosis":"why that step fails","fix_guide":"minimal correction hint"}'
    )
    usr_p = (
        f"题目：{orig_q}\n标准答案：{orig_ans}\n参考解析：{orig_exp[:700]}\n\n"
        f"学生提交的演算步骤：\n{numbered}"
    )

    entry_id = int(entry["id"])
    if await asyncio.to_thread(has_substitution_bounds_error, orig_q, raw_lines):
        step_num = 2
        bug_tag = "换元积分上下限" if zh else "Substitution bounds"
        diagnosis = (
            "换元后积分区间的长度与原端点代入换元式所得的差值不符。"
            if zh else "The new interval does not match the difference of the transformed endpoints."
        )
        fix_guide = (
            "把原积分的两个端点分别代入换元式，新上下限应如何确定？"
            if zh else "What bounds do you get by applying the substitution to each original endpoint?"
        )
    else:
        try:
            llm_res = await _call_llm_json(sys_p, usr_p, timeout_sec=14.0)
        except (TimeoutError, PracticeModelError):
            llm_res = None
        if not _valid_step_report(llm_res, raw_lines) or _legacy_step_fallback(
            llm_res["bug_tag"], llm_res["diagnosis"]
        ):
            return {
                "status": "unverified",
                "retryable": True,
                "confidence": 0.0,
                "entry_id": entry_id,
                "total_steps": len(raw_lines),
                "broken_step_number": None,
                "broken_step_text": "",
                "bug_tag": "",
                "diagnosis": (
                    "暂时无法定位错步，请保留草稿，补充依据或稍后重试。"
                    if zh else "No error could be verified. Keep your draft, add reasoning or try again."
                ),
                "fix_guide": "",
                "diag_id": "",
                "detected_misconception": None,
                "misconception_persisted": False,
                "recommended_isomorphic_variant": None,
            }
        step_num = llm_res["broken_step_number"]
        bug_tag = _scrub_spoiler(llm_res["bug_tag"], orig_ans, zh=zh)[:32]
        diagnosis = _scrub_spoiler(llm_res["diagnosis"], orig_ans, zh=zh)
        fix_guide = _scrub_spoiler(llm_res["fix_guide"], orig_ans, zh=zh)

    step_quote = raw_lines[step_num - 1]
    # The existing primary key claims a submitted diagnosis once, even on concurrent retries.
    evidence = json.dumps([entry_id, orig_q, orig_ans, raw_lines], ensure_ascii=False)
    diag_id = "sd_" + hashlib.sha256(evidence.encode()).hexdigest()[:32]
    previous = await asyncio.to_thread(
        _insert_step_diagnosis_sync,
        db_path,
        diag_id=diag_id,
        entry_id=entry_id,
        step_num=step_num,
        step_quote=step_quote,
        bug_tag=bug_tag,
        diagnosis=diagnosis,
        fix_guide=fix_guide,
        now=time.time(),
    )

    from deeptutor.services.practice.misconceptions import record_step_k_misconception

    if previous is not None:
        step_num, step_quote, bug_tag, diagnosis, fix_guide = previous
    detected_misc = classify_step_k_misconception(
        orig_q,
        step_quote,
        "algebra_slip",
        hint_text=diagnosis,
        language=language,
    )
    persisted_misc = False
    if previous is None:
        await asyncio.to_thread(
            record_practice_observation,
            db_path,
            event_kind="step_diagnosis",
            blindspot_tag=bug_tag,
            material_id=str(entry.get("material_id") or ""),
            question_text=orig_q,
            passed=False,
            source_id=diag_id,
        )
        await asyncio.to_thread(
            record_practice_cognitive_transition,
            concept_label=bug_tag,
            epistemic_state="misconception",
            summary=f"推导第 {step_num} 步定位病灶（{bug_tag}）：{diagnosis[:120]}",
            surface="quiz",
            evidence_ref=f"step_diag:{diag_id}",
        )
        persisted_misc = await asyncio.to_thread(record_step_k_misconception, db_path, entry_id, detected_misc)
    return {
        "diag_id": diag_id,
        "entry_id": entry_id,
        "total_steps": len(raw_lines),
        "broken_step_number": step_num,
        "broken_step_text": step_quote,
        "bug_tag": bug_tag,
        "diagnosis": diagnosis,
        "fix_guide": fix_guide,
        "detected_misconception": detected_misc,
        "misconception_persisted": persisted_misc,
        "recommended_isomorphic_variant": None,
    }


# ── 4. DAG Topological Cascade Placement ("拓扑级联免修") ─────────────────────


def _compute_unmastered_prerequisite_closure(progress: Any) -> tuple[dict[str, set[str]], dict[str, str]]:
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
        source_excerpts, grounded_count = _load_topic_source_excerpts(lstore, path_id, max_chars=2400)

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
    topic_name, selected_targets, covered_if_all_pass, source_excerpts, grounded_count = (
        await asyncio.to_thread(_prepare_mastery_placement_sync, path_id, max_questions)
    )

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
            prereq_clause = f"（关联前置：{'、'.join(cascade_names[:2])}）" if cascade_names and zh else ""
            obj_clause = f"（模块目标：{mod_obj}）" if mod_obj and zh and not prereq_clause else prereq_clause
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
                    service.set_learner_mastery_override(path_id, kp_id, mastered=True, note=direct_note)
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


# ── 5. Cockpit Closed-Loop Stats & One-Click Daily Targeted Study Plan ──────


def get_closed_loop_stats(
    db_path: Path,
    *,
    allowed_material_ids: set[str] | None = None,
) -> dict[str, Any]:
    """Return honest closed-loop learning efficacy metrics + daily focus target."""
    pedagogy = get_pedagogy_mode()
    captured = 0
    transfer_passed = 0
    illusions_caught = 0
    due_mistakes = 0
    cascaded_saved = 0

    from contextlib import closing

    from deeptutor.multi_user.learning_access import (
        assigned_reading_material_ids,
        notebook_entry_acl_sql,
    )

    from ..chapter_checkpoint import compute_top_roi_weaknesses

    eff_allowed = (
        set(allowed_material_ids)
        if allowed_material_ids is not None
        else assigned_reading_material_ids()
    )
    acl_n_sql, acl_params = notebook_entry_acl_sql(eff_allowed, alias="n")
    acl_mc_sql = ""
    if eff_allowed is not None:
        if eff_allowed:
            ph = ",".join("?" for _ in eff_allowed)
            acl_mc_sql = f" AND (COALESCE(mc.material_id, '') = '' OR mc.material_id IN ({ph}))"
        else:
            acl_mc_sql = " AND COALESCE(mc.material_id, '') = ''"

    now = time.time()
    if db_path.exists():
        with closing(sqlite3.connect(db_path, timeout=10)) as conn, conn:
            ensure_closed_loop_tables(conn)
            has_nb = bool(
                conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='notebook_entries'"
                ).fetchone()
            )
            captured = int(
                conn.execute(
                    f"SELECT COUNT(*) FROM practice_micro_checks mc WHERE mc.committed_entry_id IS NOT NULL{acl_mc_sql}",  # nosec B608
                    acl_params,
                ).fetchone()[0]
                or 0
            )
            if has_nb:
                transfer_passed = int(
                    conn.execute(
                        f"""SELECT COUNT(DISTINCT tc.entry_id)
                            FROM practice_transfer_challenges tc
                            LEFT JOIN notebook_entries n ON n.id = tc.entry_id
                            WHERE tc.verified = 1 AND tc.passed = 1{acl_n_sql}""",  # nosec B608
                        acl_params,
                    ).fetchone()[0]
                    or 0
                )
                illusions_caught = int(
                    conn.execute(
                        f"""SELECT COUNT(*)
                            FROM practice_transfer_challenges tc
                            LEFT JOIN notebook_entries n ON n.id = tc.entry_id
                            WHERE tc.verified = 1 AND tc.passed = 0 AND tc.was_original_correct = 1{acl_n_sql}""",  # nosec B608
                        acl_params,
                    ).fetchone()[0]
                    or 0
                )
            elif eff_allowed is None:
                transfer_passed = int(
                    conn.execute(
                        "SELECT COUNT(DISTINCT entry_id) FROM practice_transfer_challenges WHERE verified = 1 AND passed = 1"
                    ).fetchone()[0]
                    or 0
                )
                illusions_caught = int(
                    conn.execute(
                        "SELECT COUNT(*) FROM practice_transfer_challenges WHERE verified = 1 AND passed = 0 AND was_original_correct = 1"
                    ).fetchone()[0]
                    or 0
                )
            if eff_allowed is not None:
                from deeptutor.multi_user.learning_access import is_learning_path_allowed

                cascaded_saved = sum(
                    int(r[1] or 0)
                    for r in conn.execute(
                        "SELECT path_id, COALESCE(cascaded_saved, 0) FROM practice_placement_sessions WHERE submitted = 1"
                    ).fetchall()
                    if is_learning_path_allowed(str(r[0] or ""), eff_allowed)
                )
            else:
                cascaded_saved = int(
                    conn.execute(
                        "SELECT COALESCE(SUM(cascaded_saved), 0) FROM practice_placement_sessions WHERE submitted = 1"
                    ).fetchone()[0]
                    or 0
                )
            has_rs = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='practice_review_state'"
            ).fetchone()
            if has_rs:
                if has_nb:
                    due_mistakes = int(
                        conn.execute(
                            f"""SELECT COUNT(*)
                                FROM practice_review_state r
                                JOIN notebook_entries n ON n.id = r.entry_id
                                WHERE (r.is_mistake = 1 OR r.due_at <= ?){acl_n_sql}""",  # nosec B608
                            (now, *acl_params),
                        ).fetchone()[0]
                        or 0
                    )
                elif eff_allowed is None:
                    due_mistakes = int(
                        conn.execute(
                            "SELECT COUNT(*) FROM practice_review_state WHERE is_mistake = 1 OR due_at <= ?",
                            (now,),
                        ).fetchone()[0]
                        or 0
                    )

    blindspots = list_active_blindspots(
        db_path,
        limit=3,
        allowed_material_ids=eff_allowed,
    )
    top_tags = [b["tag"] for b in blindspots]

    # Round 67 P0.3 (Q6): Route into the single unified Two-Phase Daily Session spine!
    due_mastery_or_sprint = 0
    try:
        from deeptutor.learning import policy as learning_policy
        from deeptutor.learning.storage import LearningStore
        from deeptutor.multi_user.learning_access import is_learning_path_allowed

        policy_is_folded = getattr(learning_policy, "is_kp_folded", None)

        def _is_task_folded(progress_obj: Any, kp_id: str) -> bool:
            if not kp_id:
                return False
            if callable(policy_is_folded):
                return bool(policy_is_folded(progress_obj, kp_id))
            folded_ids = set(getattr(progress_obj, "folded_kc_ids", None) or ())
            if kp_id in folded_ids:
                return True
            unfolded = {
                str(t).upper()
                for t in (getattr(progress_obj, "active_unfolded_tiers", None) or ("A", "B", "C"))
            }
            for mod in getattr(progress_obj, "modules", None) or ():
                for kp in getattr(mod, "knowledge_points", None) or ():
                    if getattr(kp, "id", "") == kp_id or getattr(kp, "atlas_kc_id", "") == kp_id:
                        tier = str(getattr(kp, "tier", "A") or "A").upper()
                        return tier not in unfolded
            return False

        lstore = LearningStore()
        for tid in lstore.list_all()[:15]:
            if not tid or not lstore.exists(tid):
                continue
            if not is_learning_path_allowed(tid, eff_allowed, lstore=lstore):
                continue
            prog = lstore.load(tid)
            if prog is None:
                continue
            due_mastery_or_sprint += sum(
                1
                for t in (prog.review_queue or [])
                if float(getattr(t, "due_at", now + 1)) <= now
                and not _is_task_folded(prog, str(getattr(t, "knowledge_point_id", "") or ""))
            )
    except Exception as exc:  # noqa: BLE001
        logger.debug("micro_checks:L1663 fallback skipped: %s", exc)

    total_unified_due = due_mistakes + due_mastery_or_sprint
    primary_href = (
        "/learning/practice?autostart=daily" if total_unified_due > 0 else "/learning/mastery"
    )
    primary_kind: Literal["practice_transfer", "mastery_focus", "reading_check"] = (
        "practice_transfer" if total_unified_due > 0 else "mastery_focus"
    )
    est_minutes = min(45, max(12, total_unified_due * 3 + 12))

    if total_unified_due == 0:
        try:
            from deeptutor.learning.storage import LearningStore
            from deeptutor.multi_user.learning_access import is_learning_path_allowed

            from ..daily_session import find_next_phase2_lesson

            phase2 = find_next_phase2_lesson(allowed_material_ids=eff_allowed)
            if phase2 and phase2.get("path_id"):
                primary_href = f"/learning/mastery/{phase2['path_id']}"
            else:
                lstore_fb = LearningStore()
                path_ids = [
                    pid
                    for pid in lstore_fb.list_all()
                    if is_learning_path_allowed(pid, eff_allowed, lstore=lstore_fb)
                ]
                if path_ids:
                    primary_href = f"/learning/mastery/{path_ids[0]}"
                else:
                    primary_href = "/learning/reading"
                    primary_kind = "reading_check"
        except Exception:  # noqa: BLE001
            primary_href = "/learning/reading"
            primary_kind = "reading_check"

    top_roi = compute_top_roi_weaknesses(
        db_path,
        limit=3,
        now=now,
        allowed_material_ids=eff_allowed,
    )

    return {
        "pedagogy_mode": pedagogy,
        "captured_micro_checks": captured,
        "transfer_verified_count": transfer_passed,
        "illusions_caught_count": illusions_caught,
        "due_mistakes_count": total_unified_due,
        "cascaded_saved_count": cascaded_saved,
        "active_blindspot_tags": top_tags,
        "top_roi_weaknesses": top_roi,
        "recommended_href": primary_href,
        "recommended_kind": primary_kind,
        "recommended_minutes": est_minutes,
    }


# ── 6. P2 Connectors: Reading Highlight-to-Card, Sprint AI Grader & Kaoyan Auto-Plan ─


def _format_video_timestamp(seconds: float) -> str:
    total = max(0, int(round(seconds or 0)))
    hrs, rem = divmod(total, 3600)
    mins, secs = divmod(rem, 60)
    if hrs > 0:
        return f"{hrs}:{mins:02d}:{secs:02d}"
    return f"{mins:02d}:{secs:02d}"
