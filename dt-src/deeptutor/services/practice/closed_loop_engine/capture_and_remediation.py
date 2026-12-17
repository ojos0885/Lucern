"""Annotation-to-card, sprint recall grading, Kaoyan tasks, source snippets, micro-remediation & habit ledger."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import sqlite3
import time
from typing import Any, Literal
import uuid

from deeptutor.learning.pending import (
    _STEM_SUBJECT_IDS,
    call_with_supported_kwargs,
    derive_subject_id,
    is_chem_subject,
)
from deeptutor.services.cognition.objectives import record_practice_observation
from deeptutor.services.storage.sqlite_conn import open_sqlite

from .diagnostics import (
    _build_remediation_math_lab,
    _legacy_step_fallback,
    find_prerequisite_root_cause,
    list_active_blindspots,
)
from .llm_helpers import (
    _call_llm_json,
    _clean_snippet,
    _grade_generative_async,
    _load_reading_excerpt_with_vision,
    _tokenize_keywords,
)
from .micro_checks import (
    _format_video_timestamp,
)
from .pedagogy import (
    _GENERIC_2CHAR_TOKENS,
    ensure_closed_loop_tables,
    logger,
)


async def convert_annotation_to_recall_card(
    store: Any,
    *,
    quote: str,
    note: str = "",
    material_id: str = "",
    material_title: str = "",
    locator: int = 0,
    timestamp_seconds: float = 0.0,
    source_kind: str = "reading",
    image_url: str = "",
    language: str = "zh",
) -> dict[str, Any]:
    """Turn a passive PDF/EPUB highlight or Video timestamp mark into a live spaced-repetition Cloze/Feynman card."""
    from deeptutor.services.practice.storage import initialize_practice

    raw_quote = (quote or "").strip()
    if len(raw_quote) < 4:
        raise ValueError("Highlighted quote is too short to build a recall card")

    zh = language.lower().startswith("zh")
    is_video = source_kind == "video" or timestamp_seconds > 0
    _VIDEO_CLOCK_RE = re.compile(r"\s*[\[\(【（]?\b\d{1,2}:\d{2}(?::\d{2})?\b[\]\)】）]?")
    ts_label = _format_video_timestamp(timestamp_seconds) if is_video else ""
    if is_video:
        from deeptutor.reading.video_series import sanitize_stt_transcript_text

        cleaned_video_quote = _VIDEO_CLOCK_RE.sub("", raw_quote).strip()
        sanitized_video_quote = sanitize_stt_transcript_text(cleaned_video_quote)
        front_source_quote = (
            sanitized_video_quote
            or ("该视频关键片段的核心内容" if zh else "the key concept from this video moment")
        )
    else:
        front_source_quote = raw_quote
    # Never leak mm:ss timestamps onto the video flashcard front (spoiler);
    # keep the time capsule on the back explanation and section metadata only.
    front_cite_suffix = f" [p.{locator}]" if (not is_video and locator > 0) else ""
    back_cite_suffix = f" [{ts_label}]" if ts_label else front_cite_suffix
    page_excerpt, page_img_url, _ = (
        ("", "", False)
        if is_video
        else _load_reading_excerpt_with_vision(material_id, locator, max_chars=900)
    )

    sys_p = (
        "你是主动提取记忆卡片设计师。学生刚刚在教材中划线了一段关键内容，请将其转化为 **1 张高价值填空/费曼提取微测卡**（绝不原样照抄整句让人背诵，而是挖空最关键的定理条件、公式核心项或追问因果机制；视频卡片题干中不得包含 mm:ss 时间戳以防剧透）。\n"
        "严格只输出 JSON："
        '{"blindspot_tag":"4到12字核心考点","question":"挖空题干或1句话因果追问（公式用$...$）",'
        '"expected_answer":"精炼标准答案","explanation":"结合原文的一句话解析"}'
        if zh
        else "Convert the learner's textbook highlight into ONE active-recall Cloze or causal question card (never include mm:ss timestamps in the front question stem for videos).\n"
        "Return ONLY JSON: "
        '{"blindspot_tag":"short concept tag","question":"cloze or why-stem","expected_answer":"concise target","explanation":"1-sentence note"}'
    )
    page_context = ("所在页上下文：\n" + page_excerpt) if page_excerpt else ""
    usr_p = (
        f"划线原文：{front_source_quote[:1200]}\n"
        f"{('读者批注：' + note[:400]) if note else ''}\n"
        f"{('教材：' + material_title + front_cite_suffix) if material_title else ''}\n"
        f"{page_context}"
    )

    llm_data = await _call_llm_json(sys_p, usr_p, timeout_sec=12.0, image_data_url=page_img_url)
    tag = ""
    q_text = ""
    exp_ans = ""
    exp_note = ""

    if llm_data:
        tag = str(llm_data.get("blindspot_tag") or "").strip()[:32]
        q_text = str(llm_data.get("question") or "").strip()
        exp_ans = str(llm_data.get("expected_answer") or "").strip()
        exp_note = str(llm_data.get("explanation") or "").strip()
        if is_video and ts_label and ts_label not in exp_note:
            exp_note = f"{exp_note} [{ts_label}]".strip()

    if not q_text or not exp_ans:
        snippet = _clean_snippet(front_source_quote, 76)
        # Smart Cloze fallback: mask formula or second clause if multi-clause
        clauses = [c.strip() for c in re.split(r"[，,；;：:。]", front_source_quote) if c.strip()]
        if len(clauses) >= 2:
            target_clause = clauses[-1][:64]
            lead_clause = "，".join(clauses[:-1])[:96]
            q_text = (
                f"【精读划线主动提取{front_cite_suffix}】根据《{material_title or '当前教材'}》原文：「{lead_clause}，______」，请补全关键结论或成立条件："
                if zh
                else f"[Highlight Recall{front_cite_suffix}] Complete the key conclusion from '{lead_clause}, ______':"
            )
            exp_ans = target_clause
        else:
            q_text = (
                f"【精读划线费曼提取{front_cite_suffix}】合上书页，请默写或用 1 句话复述划线命题的核心判据（提示：{snippet[:24]}…）："
                if zh
                else f"[Highlight Recall{front_cite_suffix}] Recall the core condition or formula of the highlighted passage ({snippet[:28]}…):"
            )
            exp_ans = snippet
        tag = tag or (_clean_snippet(note or front_source_quote, 14) if zh else "Highlight Recall")
        exp_note = f"源自精读划线原文：「{snippet}」{back_cite_suffix}"

    if is_video and q_text:
        # Unconditionally strip any accidental mm:ss / hh:mm:ss timestamp spoiler
        # from BOTH LLM and fallback video flashcard front stems.
        q_text = _VIDEO_CLOCK_RE.sub("", q_text).strip()

    safe_img = (image_url or "").strip()
    if safe_img and len(safe_img) <= 1_500_000 and (
        safe_img.startswith("/api/")
        or re.match(r"^data:image/(?:jpeg|jpg|png|webp);base64,[A-Za-z0-9+/=]+$", safe_img)
    ):
        q_text = f"{q_text}\n\n![board]({safe_img})"

    card_hash = hashlib.sha256(
        f"{source_kind}:{material_id}:{locator}:{int(timestamp_seconds)}:{raw_quote}".encode("utf-8")
    ).hexdigest()[:20]
    question_id = f"vidcard:{card_hash}" if is_video else f"hlcard:{card_hash}"
    origin_ref = material_id or ("video-mark" if is_video else "reading-highlight")
    entry_payload = {
        "origin_type": "document_analysis",
        "origin_ref": origin_ref,
        "question_id": question_id,
        "question": q_text,
        "question_type": "fill_in_blank",
        "options": {},
        "correct_answer": exp_ans,
        "explanation": exp_note,
        "difficulty": "medium",
        "is_correct": False,
        "source": "immersive_reading",
        "assessment_type": "focus_check",
        "material_id": material_id,
        "material_title": material_title,
        "section_id": f"ts:{int(timestamp_seconds)}" if is_video else (str(locator) if locator > 0 else ""),
        "section_title": ts_label if is_video else (f"p.{locator}" if locator > 0 else ""),
        "knowledge_point_id": tag,
        "attempt_count": 0,
    }

    from deeptutor.reading.paper_guard import enforce_paper_fsrs_guard

    entry_id = 0
    if enforce_paper_fsrs_guard(material_id, source="capture_focus_check").allowed:
        await store.upsert_notebook_entries(None, [entry_payload])
        saved = await store.find_notebook_entry_by_origin("document_analysis", origin_ref, question_id)
        entry_id = int(saved["id"]) if saved and saved.get("id") else 0

    now = time.time()
    db_path = Path(store.db_path)
    if entry_id > 0:
        with open_sqlite(db_path, timeout=10) as conn:
            initialize_practice(conn)
            ensure_closed_loop_tables(conn)
            conn.execute(
                "UPDATE notebook_entries SET resolved = 0, updated_at = ? WHERE id = ?",
                (now, entry_id),
            )
            conn.execute(
                """
                INSERT INTO practice_review_state(
                    entry_id, is_mistake, first_wrong_at, due_at, interval_days,
                    ease, streak, lapses, review_count, last_review_at, version
                ) VALUES (?, 1, ?, ?, 1.0, 2.5, 0, 0, 0, ?, 1)
                ON CONFLICT(entry_id) DO UPDATE SET
                    due_at = MIN(practice_review_state.due_at, excluded.due_at),
                    last_review_at = excluded.last_review_at
                """,
                (entry_id, now, now, now),
            )
            conn.commit()

    return {
        "entry_id": entry_id,
        "question_id": question_id,
        "blindspot_tag": tag,
        "question": q_text,
        "expected_answer": exp_ans,
        "locator": max(0, int(locator or 0)),
    }


async def grade_sprint_recall_answers(
    store: Any,
    *,
    plan_title: str = "",
    topic_title: str = "",
    material_id: str = "",
    items: list[dict[str, Any]],
    language: str = "zh",
    subject_id: str = "",
) -> dict[str, Any]:
    """AI-grade ExamSprint recall answers and auto-ingest missed items into the Mistake Queue."""
    from deeptutor.services.practice.storage import initialize_practice

    if not items:
        raise ValueError("Sprint recall items must not be empty")

    zh = language.lower().startswith("zh")
    graded_items: list[dict[str, Any]] = []
    missed_payloads: list[dict[str, Any]] = []
    passed_count = 0

    for idx, raw_it in enumerate(items[:20], 1):
        prompt = str(raw_it.get("prompt") or "").strip()
        expected = str(raw_it.get("expected_answer") or "").strip()
        user_ans = str(raw_it.get("user_answer") or "").strip()
        locator = int(raw_it.get("locator") or 0)
        if not prompt:
            continue

        item_sid = derive_subject_id(
            subject_id=str(raw_it.get("subject_id") or subject_id or ""),
            knowledge_point_id=str(
                raw_it.get("knowledge_point_id") or raw_it.get("kc_id") or ""
            ),
            atlas_kc_id=str(raw_it.get("atlas_kc_id") or ""),
            verifier_plugin=str(raw_it.get("verifier_plugin") or ""),
        )
        item_vp = str(raw_it.get("verifier_plugin") or "").strip() or (
            "chemistry" if is_chem_subject(item_sid) else ""
        )
        item_checker = str(raw_it.get("checker") or "").strip()
        key_concepts = list(_tokenize_keywords(expected) - _GENERIC_2CHAR_TOKENS)[:5]
        passed, feedback = await _grade_generative_async(
            question=prompt,
            expected_answer=expected,
            key_concepts=key_concepts,
            user_answer=user_ans,
            language=language,
            subject_id=item_sid,
            verifier_plugin=item_vp,
            checker=item_checker,
        )
        if passed:
            passed_count += 1
        else:
            q_hash = hashlib.sha256(f"{topic_title}:{prompt}".encode("utf-8")).hexdigest()[:20]
            missed_payloads.append(
                {
                    "origin_type": "document_analysis",
                    "origin_ref": material_id or plan_title or "exam-sprint",
                    "question_id": f"sprint:{q_hash}",
                    "question": prompt,
                    "question_type": "short_answer",
                    "options": {},
                    "correct_answer": expected or "见冲刺讲义核心要点",
                    "explanation": feedback,
                    "difficulty": "medium",
                    "user_answer": user_ans,
                    "is_correct": False,
                    "source": "deep_question",
                    "material_id": material_id,
                    "material_title": plan_title or topic_title,
                    "section_title": f"p.{locator}" if locator > 0 else topic_title[:60],
                    "knowledge_point_id": (topic_title or "期末冲刺盲点")[:48],
                    "attempt_count": 1,
                }
            )

        graded_items.append(
            {
                "index": idx - 1,
                "prompt": prompt,
                "passed": passed,
                "feedback": feedback,
                "expected_answer": expected,
            }
        )

    total = max(1, len(graded_items))
    accuracy = round(passed_count / total, 3)
    if accuracy >= 0.99:
        rec_rating: Literal["again", "hard", "good", "easy"] = "easy"
    elif accuracy >= 0.7:
        rec_rating = "good"
    elif accuracy >= 0.4:
        rec_rating = "hard"
    else:
        rec_rating = "again"

    from deeptutor.reading.paper_guard import enforce_paper_fsrs_guard

    mistake_entry_ids: list[int] = []
    if missed_payloads and enforce_paper_fsrs_guard(material_id, source="sprint_recall").allowed:
        await store.upsert_notebook_entries(None, missed_payloads)
        now = time.time()
        db_path = Path(store.db_path)
        for mp in missed_payloads:
            saved = await store.find_notebook_entry_by_origin(
                "document_analysis",
                mp["origin_ref"],
                mp["question_id"],
            )
            if saved and saved.get("id"):
                eid = int(saved["id"])
                mistake_entry_ids.append(eid)
            record_practice_observation(
                store.db_path,
                event_kind="micro_check",
                blindspot_tag=str(mp["knowledge_point_id"]),
                material_id=material_id,
                question_text=str(mp["question"]),
                passed=False,
                source_id=str(mp["question_id"]),
            )
        if mistake_entry_ids:
            with open_sqlite(db_path, timeout=10) as conn:
                initialize_practice(conn)
                ensure_closed_loop_tables(conn)
                for eid in mistake_entry_ids:
                    conn.execute(
                        "UPDATE notebook_entries SET resolved = 0, is_correct = 0, updated_at = ? WHERE id = ?",
                        (now, eid),
                    )
                    conn.execute(
                        """
                        INSERT INTO practice_review_state(
                            entry_id, is_mistake, first_wrong_at, due_at, interval_days,
                            ease, streak, lapses, review_count, last_review_at, version
                        ) VALUES (?, 1, ?, ?, 1.0, 2.4, 0, 1, 1, ?, 1)
                        ON CONFLICT(entry_id) DO UPDATE SET
                            is_mistake = 1,
                            due_at = excluded.due_at,
                            lapses = practice_review_state.lapses + 1,
                            last_review_at = excluded.last_review_at
                        """,
                        (eid, now, now, now),
                    )
                conn.commit()
    elif topic_title:
        record_practice_observation(
            store.db_path,
            event_kind="micro_check",
            blindspot_tag=topic_title[:48],
            material_id=material_id,
            question_text=topic_title,
            passed=True,
            source_id=f"sprint_pass_{uuid.uuid4().hex[:8]}",
        )

    missed_count = len(graded_items) - passed_count
    reflection_summary = (
        f"AI 批改完成：{passed_count}/{len(graded_items)} 题达标"
        + (f"，{missed_count} 道薄弱题已自动沉淀入错题闭环池待同构变式消杀。" if missed_count > 0 else "，核心要点已全部稳固闭环！")
        if zh
        else f"AI graded {passed_count}/{len(graded_items)} passed"
        + (f"; {missed_count} missed item(s) queued into Mistakes for transfer verification." if missed_count > 0 else ".")
    )

    return {
        "total": len(graded_items),
        "passed_count": passed_count,
        "missed_count": missed_count,
        "accuracy": accuracy,
        "recommended_rating": rec_rating,
        "reflection_summary": reflection_summary,
        "mistake_entry_ids": mistake_entry_ids,
        "items": graded_items,
    }


def generate_smart_kaoyan_tasks(
    db_path: Path,
    *,
    subjects: list[dict[str, Any]],
    week_start: str,
    language: str = "zh",
    allowed_material_ids: set[str] | None = None,
) -> dict[str, Any]:
    """Generate radar-driven weekly Kaoyan battle tasks from real active blindspots."""
    from datetime import date, timedelta

    zh = language.lower().startswith("zh")
    valid_subjects = [
        {"id": str(s.get("id") or "").strip(), "label": str(s.get("label") or s.get("id") or "").strip()}
        for s in subjects
        if isinstance(s, dict) and str(s.get("id") or "").strip()
    ]
    if not valid_subjects:
        valid_subjects = [{"id": "math", "label": "数学" if zh else "Mathematics"}]

    try:
        base_day = date.fromisoformat((week_start or "").strip()[:10])
    except ValueError:
        base_day = date.today()

    blindspots = list_active_blindspots(db_path, limit=6, allowed_material_ids=allowed_material_ids)
    tasks: list[dict[str, Any]] = []
    used_tags: list[str] = []

    def _match_subject_id(tag_text: str, idx: int) -> str:
        low = tag_text.casefold()
        for sub in valid_subjects:
            sid = sub["id"].casefold()
            slabel = sub["label"].casefold()
            if slabel and slabel in low:
                return sub["id"]
            if any(k in low for k in ("积分", "矩阵", "特征值", "概率", "导数", "极限", "级数", "math", "calc")) and (
                "math" in sid or "数" in slabel
            ):
                return sub["id"]
            if any(k in low for k in ("阅读", "长难句", "完形", "翻译", "写作", "vocab", "english")) and (
                "eng" in sid or "英" in slabel
            ):
                return sub["id"]
            if any(k in low for k in ("马原", "毛中特", "史纲", "政", "唯物")) and (
                "pol" in sid or "政" in slabel
            ):
                return sub["id"]
        return valid_subjects[idx % len(valid_subjects)]["id"]

    if blindspots:
        for idx, b in enumerate(blindspots[:5]):
            tag = str(b["tag"]).strip()
            used_tags.append(tag)
            sub_id = _match_subject_id(f"{tag} {b.get('source', '')}", idx)
            due_str = (base_day + timedelta(days=min(6, idx))).isoformat()
            lapses = int(b.get("lapses") or 1)
            minutes = min(60, 30 + lapses * 5)
            title = (
                f"🎯 错因雷达攻坚：【{tag}】同构变式验真 + 真题复盘（累计失误 {lapses} 次）"
                if zh
                else f"🎯 Blindspot Drill: [{tag}] Isomorphic Transfer + Past-Paper Review ({lapses}x)"
            )
            tasks.append(
                {
                    "subject_id": sub_id,
                    "title": title[:200],
                    "due_date": due_str,
                    "minutes": minutes,
                    "source_blindspot": tag,
                }
            )
    else:
        # Cold-start diagnostic battle plan across active subjects
        for idx, sub in enumerate(valid_subjects[:4]):
            due_str = (base_day + timedelta(days=min(6, idx * 2))).isoformat()
            title = (
                f"🧭 {sub['label']}：智能识题导入 1 套近期真题错题并跑通摸底诊断"
                if zh
                else f"🧭 {sub['label']}: Smart-import recent mistakes & complete diagnostic check"
            )
            tasks.append(
                {
                    "subject_id": sub["id"],
                    "title": title[:200],
                    "due_date": due_str,
                    "minutes": 40,
                    "source_blindspot": "",
                }
            )

    return {
        "week_start": base_day.isoformat(),
        "blindspots_used": used_tags,
        "tasks": tasks,
    }


# ── 7. Round 61: 60s Micro-Remediation, Inline Source Drawer, Cognitive Ledger & 30s Course Bootstrap ─


def get_inline_source_snippet(material_id: str, locator: int = 1) -> dict[str, Any]:
    """Return inline textbook unit text + formula-garble flag + rendered PDF page URL for in-flow study."""
    from deeptutor.multi_user.learning_access import assert_learning_material
    from deeptutor.services.practice.math_verifier import detect_pdf_formula_corruption

    mid = (material_id or "").strip()
    if not mid:
        raise LookupError("Material ID is empty")

    assert_learning_material(mid)

    title = mid
    unit_count = 0
    resolved_loc = max(1, int(locator or 1))
    render_mode = "text"
    text = ""

    try:
        from deeptutor.reading.service import render_units
        from deeptutor.reading.store import ReadingStore
        rstore = ReadingStore()
        manifest = rstore.manifest(mid)
        title = str(manifest.title or mid)
        unit_count = int(manifest.unit_count or 0)
        render_mode = str(manifest.render_mode or "text")
        if unit_count > 0:
            resolved_loc = max(1, min(unit_count, resolved_loc))
            text = render_units(rstore, mid, resolved_loc, max_chars=2400).text.strip()
    except Exception as exc:  # noqa: BLE001
        raise LookupError(f"Material {mid} not readable: {exc}") from exc

    garbled = detect_pdf_formula_corruption(text)
    page_image_url = (
        f"/api/reading/materials/{mid}/page-image/{resolved_loc}"
        if render_mode == "pdf"
        else ""
    )
    return {
        "material_id": mid,
        "title": title,
        "locator": resolved_loc,
        "unit_count": unit_count,
        "render_mode": render_mode,
        "text": text,
        "has_formula_garble": garbled,
        "page_image_url": page_image_url,
    }


async def generate_targeted_micro_remediation(
    db_path: Path,
    *,
    entry: dict[str, Any],
    wrong_answer: str = "",
    language: str = "zh",
) -> dict[str, Any]:
    """60-second personalized conceptual bridge tailored to the exact wrong answer chosen.

    Crucially, this teaches the missing bridge WITHOUT calling `record_hint(level=3, revealed=True)`,
    so the learner can genuinely learn from their mistake before attempting an isomorphic variant!
    """
    zh = language.lower().startswith("zh")
    q_text = str(entry.get("question") or "").strip()
    opts = entry.get("options") if isinstance(entry.get("options"), dict) else {}
    correct_ans = str(entry.get("correct_answer") or "").strip()
    stored_exp = str(entry.get("explanation") or "").strip()
    mat_id = str(entry.get("material_id") or "").strip()
    mat_title = str(entry.get("material_title") or "").strip()
    sec_raw = str(entry.get("section_id") or entry.get("section_title") or "")
    loc_hit = re.search(r"(\d+)", sec_raw)
    locator = int(loc_hit.group(1)) if loc_hit else 0

    kp_id = str(entry.get("knowledge_point_id") or "").strip()
    subject_id = derive_subject_id(
        subject_id=str(entry.get("subject_id") or ""),
        knowledge_point_id=kp_id,
        atlas_kc_id=str(entry.get("atlas_kc_id") or ""),
        kc_id=str(entry.get("kc_label") or entry.get("kc_id") or ""),
        verifier_plugin=str(entry.get("verifier_plugin") or ""),
    )
    v_plugin = str(entry.get("verifier_plugin") or "").strip() or (
        "chemistry" if is_chem_subject(subject_id) else ""
    )
    checker = str(entry.get("checker") or "").strip()

    chosen_clean = (wrong_answer or "").strip()
    chosen_key = chosen_clean.upper() if chosen_clean.upper() in ("A", "B", "C", "D") else ""
    if not chosen_key and opts and chosen_clean:
        # Also resolve option key when caller passes raw recall-draft expression matching a distractor (Q4 + Q17)
        from deeptutor.services.practice.grading import match_draft_to_options

        corr_set = {p.strip().upper() for p in re.split(r"[,;，；\s]+", correct_ans) if p.strip()}
        m_res = call_with_supported_kwargs(
            match_draft_to_options,
            chosen_clean,
            opts,
            corr_set,
            question=q_text,
            subject_id=subject_id,
            verifier_plugin=v_plugin,
            checker=checker,
        )
        if m_res.get("verdict") == "distractor" and m_res.get("matched_key"):
            chosen_key = str(m_res["matched_key"]).upper()

    chosen_text = (
        f"{chosen_key}: {opts.get(chosen_key, '')}"
        if opts and chosen_key
        else chosen_clean
    )
    source_excerpt, page_img_url, garbled = _load_reading_excerpt_with_vision(mat_id, locator, max_chars=1100)

    # Round 66 P2 (Q17): Look up pre-tagged or modality-aware distractor misconception FIRST!
    from deeptutor.services.practice.misconceptions import lookup_distractor_misconception
    from deeptutor.services.practice.modality import classify_assessment_modality

    profile = call_with_supported_kwargs(
        classify_assessment_modality,
        question=q_text,
        options=opts if isinstance(opts, dict) else None,
        correct_answer=correct_ans,
        explanation=stored_exp,
        question_type=str(entry.get("question_type") or ""),
        material_title=mat_title,
        section_title=str(entry.get("section_title") or ""),
        kc_label=kp_id,
        subject_id=subject_id,
    )
    correct_opt_text = str(opts.get(correct_ans.upper(), correct_ans)) if opts else correct_ans
    wrong_opt_text = str(opts.get(chosen_key, chosen_clean)) if (opts and chosen_key) else chosen_clean
    tagged_misc = (
        call_with_supported_kwargs(
            lookup_distractor_misconception,
            db_path,
            "entry",
            int(entry["id"]),
            chosen_key,
            question=q_text,
            correct_text=correct_opt_text,
            wrong_text=wrong_opt_text,
            language=language,
            explanation=stored_exp,
            options=opts if isinstance(opts, dict) else None,
            question_type=str(entry.get("question_type") or ""),
            material_title=mat_title,
            section_title=str(entry.get("section_title") or ""),
            subject_id=subject_id,
            knowledge_point_id=kp_id,
        )
        if (chosen_key or wrong_opt_text)
        else None
    )

    is_chem = is_chem_subject(subject_id, verifier_plugin=v_plugin) or profile.domain == "chemistry"
    is_stem = (
        profile.modality == "stem_symbolic"
        or subject_id in _STEM_SUBJECT_IDS
        or bool(v_plugin)
    )
    if is_stem:
        sys_p = (
            "你是一位一针见血的 60 秒私人微讲堂导师。学生刚刚做错了下面这道题。\n"
            "请不要照本宣科念冗长解析，而是**专门针对学生选错/填错的那个答案**，用 60 秒读完的三句话帮他彻底捅破窗户纸：\n"
            "1. `trap_hit`（4～12字）：点名他掉进了什么典型思维陷阱；\n"
            "2. `why_wrong`（1～2句话）：直接解释为什么他刚才填的答案看似合理实则不成立（漏了哪个条件或反例是什么）；\n"
            "3. `core_bridge`（1～2句话）：给出通往正确思路的那座关键公式/判据桥梁。\n"
            '严格只输出 JSON：{"trap_hit":"...","why_wrong":"...","core_bridge":"..."}'
            if zh
            else "You are a 60-second targeted micro-remediation tutor. Explain specifically why the learner's chosen wrong answer fails and provide the exact conceptual bridge.\n"
            'Return ONLY JSON: {"trap_hit":"short trap tag","why_wrong":"1-2 sentences","core_bridge":"1-2 sentences"}'
        )
    else:
        sys_p = (
            "你是一位一针见血的 60 秒错因微讲堂导师。学生刚刚做错了下面这道非数理题（如行测/类比/逻辑/财会/通识选择题或概念题）。严禁套用数学公式或算子术语。\n"
            "请专门针对学生选错的那个选项或作答，用 60 秒读完的三句话点破误区：\n"
            "1. `trap_hit`（4～12字）：点名他掉进了什么典型审题或辨析陷阱；\n"
            "2. `why_wrong`（1～2句话）：直接解释为什么他选的那个选项与题干关系/限定条件不符；\n"
            "3. `core_bridge`（1～2句话）：给出锁定正确答案与排除干扰项的核心判断标准。\n"
            '严格只输出 JSON：{"trap_hit":"...","why_wrong":"...","core_bridge":"..."}'
            if zh
            else "You are a 60-second targeted micro-remediation tutor for a non-STEM question (verbal reasoning, logic, exam MCQ, or concept). Do NOT use math-formula jargon.\n"
            "Explain specifically why the learner's chosen option fails against the stem and give the decisive elimination rule.\n"
            'Return ONLY JSON: {"trap_hit":"short trap tag","why_wrong":"1-2 sentences","core_bridge":"1-2 sentences"}'
        )
    opts_str = "\n".join(f"{k}. {v}" for k, v in opts.items()) if opts else ""
    misc_ctx = (
        f"已识别该干扰项对应的误区标签：【{tagged_misc['tag']}】（{tagged_misc['reason']}）\n"
        if tagged_misc and tagged_misc.get("tag")
        else ""
    )
    options_context = ("选项：\n" + opts_str + "\n") if opts_str else ""
    source_context = ("原书对应页原文：\n" + source_excerpt) if source_excerpt else ""
    usr_p = (
        f"题目：{q_text}\n"
        f"{options_context}"
        f"学生刚才的错误作答：{chosen_text or '(空白)'}\n"
        f"{misc_ctx}"
        f"内部参考标准答案与解析（供你诊断，请转化为启发式桥梁）：{correct_ans} | {stored_exp[:700]}\n"
        f"{source_context}"
    )

    # When a pre-tagged Eedi misconception is stored in SQLite, route directly to it immediately without wasting LLM latency!
    if tagged_misc and tagged_misc.get("source") == "pre_tagged" and tagged_misc.get("reason") and tagged_misc.get("bridge"):
        llm_data = None
        trap_hit = tagged_misc["tag"]
        why_wrong = tagged_misc["reason"]
        core_bridge = tagged_misc["bridge"]
    else:
        llm_data = await _call_llm_json(sys_p, usr_p, timeout_sec=12.0, image_data_url=page_img_url)
        trap_hit = ""
        why_wrong = ""
        core_bridge = ""

        if llm_data:
            trap_hit = str(llm_data.get("trap_hit") or "").strip()[:32]
            why_wrong = str(llm_data.get("why_wrong") or "").strip()
            core_bridge = str(llm_data.get("core_bridge") or "").strip()

    if not why_wrong or not core_bridge:
        if tagged_misc and tagged_misc.get("tag"):
            trap_hit = trap_hit or tagged_misc["tag"]
            why_wrong = why_wrong or tagged_misc["reason"]
            core_bridge = core_bridge or tagged_misc["bridge"]
        else:
            kp_tag = str(entry.get("knowledge_point_id") or "").strip()
            exp_brief = _clean_snippet(stored_exp or correct_ans, 110)
            if is_stem:
                if zh:
                    trap_hit = trap_hit or (kp_tag[:16] if kp_tag else "关键前提与等量关系断点")
                    why_wrong = (
                        f"你刚才的作答（{chosen_clean or '未命中'}）忽略了本题决定性的成立前提或等价变形边界。"
                    )
                    core_bridge = (
                        f"核心破局桥梁：{(exp_brief or '先列出定理要求的定义域与前置条件，再逐步代入目标表达式').rstrip('。. ')}。"
                    )
                else:
                    trap_hit = trap_hit or (kp_tag[:20] if kp_tag else "Premise & Invariant Gap")
                    why_wrong = f"Your attempt ({chosen_clean or 'missed'}) skipped a required boundary or invariant condition."
                    core_bridge = f"Key bridge: {(exp_brief or 'Verify prerequisite conditions first before applying the formula').rstrip('.。 ')}."
            else:
                if zh:
                    trap_hit = trap_hit or "题干关键条件与干扰项辨析偏差"
                    why_wrong = (
                        f"你刚才的作答（{chosen_clean or '未命中'}）与题干的核心逻辑关系或关键限定条件不完全一致。"
                    )
                    core_bridge = (
                        f"解题思路：{(exp_brief or '先提炼题干的核心对象与限定条件，再用排除法逐项比对选项差异').rstrip('。. ')}。"
                    )
                else:
                    trap_hit = trap_hit or "Stem Constraint & Distractor Mismatch"
                    why_wrong = f"Your selection ({chosen_clean or 'missed'}) does not fully align with the stem's core logic or qualifying constraints."
                    core_bridge = f"Key rule: {(exp_brief or 'Anchor on the stem subject and qualifiers, then eliminate mismatched distractors').rstrip('.。 ')}."

    # Round 64 P1.2: Upstream Prerequisite DAG Root-Cause Backtracking
    prerequisite_root_cause = find_prerequisite_root_cause(
        db_path, entry=entry, language=language
    )
    # Round 64 P2.1: Validated InteractiveMathLab counterexample canvas strictly for non-chemistry STEM traps
    math_lab = (
        _build_remediation_math_lab(
            question=q_text,
            trap_hit=trap_hit,
            llm_math_lab=(llm_data.get("math_lab") if isinstance(llm_data, dict) else None),
        )
        if (profile.modality == "stem_symbolic" and not is_chem)
        else None
    )

    return {
        "entry_id": int(entry["id"]),
        "trap_hit": trap_hit,
        "why_wrong": why_wrong,
        "core_bridge": core_bridge,
        "misconception_code": (tagged_misc or {}).get("code", ""),
        "from_distractor_tag": bool(tagged_misc and tagged_misc.get("tag")),
        "has_source": bool(mat_id),
        "material_id": mat_id,
        "material_title": mat_title,
        "locator": locator,
        "has_formula_garble": garbled,
        "page_image_url": f"/api/reading/materials/{mat_id}/page-image/{locator}" if (mat_id and locator > 0) else "",
        "prerequisite_root_cause": prerequisite_root_cause,
        "math_lab": math_lab,
    }


def get_cognitive_habit_ledger(
    db_path: Path,
    language: str = "zh",
    *,
    allowed_material_ids: set[str] | None = None,
) -> dict[str, Any]:
    """Synthesize deep cognitive root habits + verifiable Score-Lift Attribution ledger."""
    zh = language.lower().startswith("zh")
    buckets: dict[str, dict[str, Any]] = {
        "premise_boundary": {
            "id": "premise_boundary",
            "count": 0,
            "label": "前提条件与定义域边界漏判" if zh else "Premise & Boundary Oversight",
            "prescription": "动笔套公式前强制默念 2 秒定义域、可导/收敛/满秩前提" if zh else "Check domain & theorem premises before applying formulas",
            "keywords": ("前提", "边界", "定义域", "上下限", "端点", "连续", "可导", "收敛", "满秩", "domain", "boundary", "premise", "limit"),
        },
        "step_algebra_sign": {
            "id": "step_algebra_sign",
            "count": 0,
            "label": "跳步变形与符号/系数失误" if zh else "Step-Jumping & Sign/Coefficient Slip",
            "prescription": "换元、分部积分与行列式展开时不跳中间行，写完逆向代回 1 个特值验算" if zh else "Write intermediate substitution steps explicitly and plug in one test value",
            "keywords": ("步骤", "第", "步", "符号", "正负", "系数", "不等价", "平方", "计算", "step", "sign", "algebra"),
        },
        "implication_concept": {
            "id": "implication_concept",
            "count": 0,
            "label": "充分必要方向与相近概念混淆" if zh else "Sufficient/Necessary & Concept Confusion",
            "prescription": "遇到「一定/充要」命题立即尝试构造 1 个退化反例（如 0 矩阵、互斥正概率事件）" if zh else "Test 'if and only if' claims against a simple degenerate counterexample",
            "keywords": ("充要", "充分", "必要", "逆命题", "互斥", "独立", "相关", "正交", "混淆", "converse", "independent"),
        },
        "rote_illusion": {
            "id": "rote_illusion",
            "count": 0,
            "label": "熟题外壳与选项位置记忆依赖" if zh else "Surface Pattern & Rote Option Reliance",
            "prescription": "复刷熟题时优先切到「填空/费曼生成」模式独立默写判据" if zh else "Switch repeat reviews to Generative/Feynman mode to defeat option recognition",
            "keywords": ("假学会", "背答案", "同构", "选项", "illusion"),
        },
    }

    total_transfer_entries = 0
    first_pass_transfer_entries = 0
    graduated_blindspots = 0
    active_blindspots = 0
    verified_mastered_count = 0
    delayed_samples = 0
    delayed_hits = 0

    from deeptutor.multi_user.learning_access import (
        assigned_reading_material_ids,
        notebook_entry_acl_sql,
    )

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

    if db_path.exists():
        try:
            with open_sqlite(db_path, timeout=6) as conn:
                conn.row_factory = sqlite3.Row
                ensure_closed_loop_tables(conn)
                has_nb = bool(
                    conn.execute(
                        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='notebook_entries'"
                    ).fetchone()
                )
                nb_join_mc = (
                    "LEFT JOIN notebook_entries n ON n.id = mc.committed_entry_id" if has_nb else ""
                )
                nb_join_tc = "LEFT JOIN notebook_entries n ON n.id = tc.entry_id" if has_nb else ""
                nb_join_sd = "LEFT JOIN notebook_entries n ON n.id = sd.entry_id" if has_nb else ""
                nb_join_rs = "LEFT JOIN notebook_entries n ON n.id = rs.entry_id" if has_nb else ""
                nb_join_ev = "LEFT JOIN notebook_entries n ON n.id = ev.entry_id" if has_nb else ""
                if has_nb:
                    eff_n_sql = acl_n_sql
                    eff_n_params = acl_params
                elif eff_allowed is not None:
                    # Fail closed when restricted and notebook_entries table is absent.
                    eff_n_sql = " AND 1=0"
                    eff_n_params = []
                else:
                    eff_n_sql = ""
                    eff_n_params = []

                # Collect tags from failed micro-checks, transfer challenges, and step diagnoses
                tag_samples: list[str] = []
                for r in conn.execute(
                    f"SELECT mc.blindspot_tag FROM practice_micro_checks mc {nb_join_mc} WHERE mc.committed_entry_id IS NOT NULL{acl_mc_sql}{eff_n_sql}",  # nosec B608
                    (*sorted(eff_allowed or ()), *eff_n_params),
                ).fetchall():
                    if r["blindspot_tag"]:
                        tag_samples.append(str(r["blindspot_tag"]))

                for r in conn.execute(
                    f"""SELECT tc.diagnosis_tag, tc.passed, tc.was_original_correct
                        FROM practice_transfer_challenges tc
                        {nb_join_tc}
                        WHERE tc.verified = 1{eff_n_sql}""",  # nosec B608
                    eff_n_params,
                ).fetchall():
                    if r["diagnosis_tag"]:
                        tag_samples.append(str(r["diagnosis_tag"]))
                    if int(r["was_original_correct"] or 0) == 1 and int(r["passed"] or 0) == 0:
                        buckets["rote_illusion"]["count"] += 2

                for r in conn.execute(
                    f"""SELECT sd.bug_tag, sd.diagnosis
                        FROM practice_step_diagnoses sd
                        {nb_join_sd}
                        WHERE 1=1{eff_n_sql}""",  # nosec B608
                    eff_n_params,
                ).fetchall():
                    if _legacy_step_fallback(str(r["bug_tag"]), str(r["diagnosis"])):
                        continue
                    tag_samples.append(f"{r['bug_tag']} {r['diagnosis']}")
                    buckets["step_algebra_sign"]["count"] += 1

                for sample in tag_samples:
                    low = sample.casefold()
                    matched_any = False
                    for b in buckets.values():
                        if any(k in low for k in b["keywords"]):
                            b["count"] += 1
                            matched_any = True
                    if not matched_any:
                        buckets["premise_boundary"]["count"] += 1

                # Compute first-pass isomorphic transfer pass rate per entry
                first_attempts = conn.execute(
                    # The join follows the installed schema. The grant predicate binds material IDs.
                    f"""
                    SELECT entry_id,passed FROM (
                        SELECT tc.entry_id,tc.passed,ROW_NUMBER() OVER(
                            PARTITION BY tc.entry_id ORDER BY tc.created_at,tc.rowid) AS position
                        FROM practice_transfer_challenges tc {nb_join_tc}
                        WHERE tc.verified=1{eff_n_sql})
                    WHERE position=1
                    """,  # nosec B608
                    eff_n_params,
                ).fetchall()
                total_transfer_entries = len(first_attempts)
                first_pass_transfer_entries = sum(1 for r in first_attempts if int(r["passed"] or 0) == 1)

                has_rs = conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='practice_review_state'"
                ).fetchone()
                if has_rs:
                    graduated_blindspots = int(
                        conn.execute(
                            f"""
                            SELECT COUNT(DISTINCT tc.entry_id)
                            FROM practice_transfer_challenges tc
                            JOIN practice_review_state rs ON rs.entry_id = tc.entry_id
                            {nb_join_tc}
                            WHERE tc.verified = 1 AND tc.passed = 1 AND rs.is_mistake = 0{eff_n_sql}
                            """,  # nosec B608
                            eff_n_params,
                        ).fetchone()[0]
                        or 0
                    )
                    active_blindspots = int(
                        conn.execute(
                            f"""SELECT COUNT(*)
                                FROM practice_review_state rs
                                {nb_join_rs}
                                WHERE rs.is_mistake = 1{eff_n_sql}""",  # nosec B608
                            eff_n_params,
                        ).fetchone()[0]
                        or 0
                    )

                # Round 65 P0.1: Real verified metrics (replace fabricated exam-points formula)
                has_ev = conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='practice_review_events'"
                ).fetchone()
                if has_ev:
                    ev_rows = conn.execute(
                        f"""
                        SELECT ev.entry_id, ev.reviewed_at, ev.outcome_json, ev.hint_level_used, ev.answer_revealed
                        FROM practice_review_events ev
                        {nb_join_ev}
                        WHERE ev.undone_at IS NULL{eff_n_sql}
                        ORDER BY ev.entry_id ASC, ev.reviewed_at ASC, ev.rowid ASC
                        """,  # nosec B608
                        eff_n_params,
                    ).fetchall()
                    last_ts_by_entry: dict[int, float] = {}
                    latest_verified_by_entry: dict[int, bool] = {}
                    for er in ev_rows:
                        eid = int(er["entry_id"])
                        ts = float(er["reviewed_at"] or 0.0)
                        try:
                            out = json.loads(er["outcome_json"] or "{}")
                        except (TypeError, ValueError):
                            out = {}
                        is_sr = bool(out.get("self_report"))
                        corr = out.get("correct")
                        hinted = int(er["hint_level_used"] or 0) > 0
                        rev = bool(er["answer_revealed"])
                        if not is_sr and corr is True and not hinted and not rev:
                            latest_verified_by_entry[eid] = True
                        elif not is_sr:
                            latest_verified_by_entry[eid] = False
                        prev_ts = last_ts_by_entry.get(eid)
                        if (
                            prev_ts is not None
                            and (ts - prev_ts) >= 86400.0
                            and not is_sr
                            and not hinted
                            and not rev
                            and corr in (True, False)
                        ):
                            delayed_samples += 1
                            if corr is True:
                                delayed_hits += 1
                        last_ts_by_entry[eid] = ts
                    verified_mastered_count = sum(1 for v in latest_verified_by_entry.values() if v)
        except Exception as exc:  # noqa: BLE001
            logger.debug("Cognitive ledger query skipped: %s", exc)

    ranked_habits = [
        {
            "id": b["id"],
            "label": b["label"],
            "count": b["count"],
            "prescription": b["prescription"],
        }
        for b in sorted(buckets.values(), key=lambda x: x["count"], reverse=True)
        if b["count"] > 0
    ]

    first_pass_rate = (
        round((first_pass_transfer_entries / total_transfer_entries) * 100)
        if total_transfer_entries > 0
        else 0
    )
    delayed_retention_rate = (
        round((delayed_hits / delayed_samples) * 100)
        if delayed_samples >= 5
        else None
    )

    return {
        "cognitive_habits": ranked_habits[:3],
        "total_transfer_tested": total_transfer_entries,
        "first_pass_transfer_rate": first_pass_rate,
        "transfer_sufficient_samples": total_transfer_entries >= 3,
        "graduated_blindspots_count": graduated_blindspots,
        "active_blindspots_count": active_blindspots,
        "verified_mastered_count": verified_mastered_count,
        "delayed_retention_rate": delayed_retention_rate,
        "delayed_retention_samples": delayed_samples,
    }


_TOC_BOILERPLATE_RE = re.compile(
    r"^(?:封面|扉页|版权|目录|前言|序言?|致谢|附录|参考文献|索引|后记|"
    r"cover|title\s*page|copyright|table\s+of\s+contents|contents|preface|foreword|"
    r"acknowledg(?:e)?ments?|bibliography|references|index|colophon)\b",
    re.I,
)
_TOC_DOTTED_LINE_RE = re.compile(
    r"^\s*(?P<title>(?:第\s*[0-9一二三四五六七八九十百]+[章节篇讲]|Chapter\s+\d+|Part\s+\d+|\d+(?:\.\d+){0,2})[^\n]{2,72}?)"
    r"\s*(?:[.·…\-_]{2,}|\s{3,})\s*(?P<page>\d{1,4})\s*$",
    re.I,
)


