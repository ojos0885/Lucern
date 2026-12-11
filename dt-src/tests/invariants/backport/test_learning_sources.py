from __future__ import annotations

import asyncio
from contextlib import closing
from pathlib import Path
import sqlite3
import time

from fastapi import HTTPException
import pytest

from deeptutor.services.practice.storage import PracticeStore
from deeptutor.services.session.sqlite_store import SQLiteSessionStore


def test_r8_redteam_autopilot_leech_diagnostics_checkpoint_mastery_dashboard_and_tools(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mu_isolated_root: Path,
    isolated_vault_paths: Path,
) -> None:
    import deeptutor.api.routers.dashboard as dash_router
    import deeptutor.api.routers.mastery_path as mp_router
    import deeptutor.api.routers.practice.closed_loop_routes as practice_cl
    import deeptutor.api.routers.practice.shared as practice_shared
    from deeptutor.learning.models import (
        KnowledgePoint,
        LearningModule,
        LearningProgress,
        TopicMetadata,
        TopicSource,
    )
    import deeptutor.learning.storage as ls_mod
    from deeptutor.learning.storage import LearningStore
    import deeptutor.multi_user.learning_access as la
    from deeptutor.services.path_service import PathService
    from deeptutor.services.practice.closed_loop_engine.diagnostics import (
        build_learner_blindspot_radar,
        list_active_blindspots,
    )
    from deeptutor.services.practice.closed_loop_engine.micro_checks import (
        ensure_closed_loop_tables,
        generate_turn_micro_check,
    )
    from deeptutor.services.practice.learner_model import retag_entry_kc
    import deeptutor.services.session as session_pkg
    from deeptutor.tools.question_bank import _bookmark, _list, _organize, _overview

    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "r8_data"))
    monkeypatch.setattr(ls_mod, "get_path_service", lambda: PathService(tmp_path / "r8_data"))

    db = tmp_path / "r8.sqlite3"
    sstore = SQLiteSessionStore(db)
    pstore = PracticeStore(db)
    now = time.time()

    # Create session + turn for micro-check fast-path test
    with pstore.connect() as conn:
        conn.execute(
            "INSERT INTO sessions(id, title, created_at, updated_at) VALUES ('sess_r8', 'R8 Sess', ?, ?)",
            (now, now),
        )
        conn.execute(
            "INSERT INTO turns(id, session_id, status, created_at, updated_at, assistant_message_id) "
            "VALUES ('turn_r8', 'sess_r8', 'completed', ?, ?, 1)",
            (now, now),
        )
        ensure_closed_loop_tables(conn)
        # Seed a revoked pre-staged card matching sess_r8 / turn_r8 (R8-BLOCKER-04)
        conn.execute(
            """INSERT INTO practice_staged_cards(
                draft_id, session_id, turn_id, material_id, material_title, locator,
                question, correct_answer, explanation, knowledge_point_id, question_type, status, created_at
            ) VALUES ('draft_rev_r8', 'sess_r8', 'turn_r8', 'mat_rev', 'Secret Book', 1,
                      'SECRET_STAGED_QUESTION_R8', 'SECRET_STAGED_ANS_R8', 'Exp', 'kc_rev', 'short_answer', 'auto_enqueued', ?)""",
            (now,),
        )

    # Seed allowed + revoked + legacy-origin_ref revoked notebook entries (all sharing kc_shared_r8)
    asyncio.run(
        sstore.upsert_notebook_entries(
            "sess_r8",
            [
                {
                    "origin_type": "external_import",
                    "origin_ref": "mat_allowed",
                    "question_id": "q_ok_r8",
                    "question": "Allowed integral question x^2",
                    "correct_answer": "x^3/3",
                    "material_id": "mat_allowed",
                    "knowledge_point_id": "kc_shared_r8",
                    "is_correct": False,
                },
                {
                    "origin_type": "external_import",
                    "origin_ref": "mat_allowed",
                    "question_id": "q_ok_cp_r8",
                    "question": "Compute the definite integral of 3x^2 from 0 to 1.",
                    "correct_answer": "1",
                    "explanation": "Antiderivative is x^3; 1^3 - 0^3 = 1.",
                    "material_id": "mat_allowed",
                    "knowledge_point_id": "kp_ok",
                    "is_correct": True,
                },
                {
                    "origin_type": "external_import",
                    "origin_ref": "mat_rev",
                    "question_id": "q_rev_r8",
                    "question": "SECRET_REVOKED_QUESTION_R8",
                    "correct_answer": "SECRET_ANS_999",
                    "material_id": "mat_rev",
                    "knowledge_point_id": "kc_shared_r8",
                    "is_correct": False,
                },
            ],
        )
    )
    e_ok = int(
        asyncio.run(
            sstore.find_notebook_entry_by_origin("external_import", "mat_allowed", "q_ok_r8")
        )["id"]
    )
    e_rev = int(
        asyncio.run(sstore.find_notebook_entry_by_origin("external_import", "mat_rev", "q_rev_r8"))[
            "id"
        ]
    )

    # Seed legacy origin_type='reading', origin_ref='mat_rev', material_id='' leech + spam rows for LIMIT starvation check
    with pstore.connect() as conn:
        cur_leg = conn.execute(
            """INSERT INTO notebook_entries(
                session_id, origin_type, origin_ref, question_id, question,
                question_type, options_json, correct_answer, explanation,
                material_id, knowledge_point_id, is_correct, result, created_at, updated_at
            ) VALUES ('sess_r8', 'reading', 'mat_rev', 'q_leg_r8', 'SECRET_LEGACY_LEECH_R8',
                      'short_answer', '{}', 'SECRET_LEG_ANS', 'Exp', '', 'kc_shared_r8', 0, 'wrong', ?, ?)""",
            (now + 10, now + 10),
        )
        e_leg = int(cur_leg.lastrowid or 0)
        # Make e_rev & e_leg stubborn leeches (lapses=6) + overdue; e_ok is normal due (lapses=1)
        conn.execute(
            "INSERT OR REPLACE INTO practice_review_state(entry_id, is_mistake, first_wrong_at, lapses, due_at, review_count) VALUES (?, 1, ?, 6, ?, 6)",
            (e_rev, now - 86400, now - 7200),
        )
        conn.execute(
            "INSERT OR REPLACE INTO practice_review_state(entry_id, is_mistake, first_wrong_at, lapses, due_at, review_count) VALUES (?, 1, ?, 7, ?, 7)",
            (e_leg, now - 86400, now - 7200),
        )
        conn.execute(
            "INSERT OR REPLACE INTO practice_review_state(entry_id, is_mistake, first_wrong_at, lapses, due_at, review_count) VALUES (?, 1, ?, 1, ?, 1)",
            (e_ok, now - 86400, now - 60),
        )
        # Seed 15 newer revoked rows to verify SQL pushdown before LIMIT in scratchpad matcher
        for idx in range(15):
            conn.execute(
                """INSERT INTO notebook_entries(
                    session_id, origin_type, origin_ref, question_id, question,
                    question_type, options_json, correct_answer, explanation,
                    material_id, is_correct, result, created_at, updated_at
                ) VALUES ('sess_r8', 'external_import', 'mat_rev', ?, ?,
                          'short_answer', '{}', '0', '', 'mat_rev', 0, 'wrong', ?, ?)""",
                (f"q_rev_spam_r8_{idx}", f"SECRET_SPAM_R8_{idx}", now + 100 + idx, now + 100 + idx),
            )
        # Seed step diagnosis blindspot on e_rev & e_leg (R8-BLOCKER-03)
        conn.execute(
            """INSERT INTO practice_step_diagnoses(
                diag_id, entry_id, broken_step_number, broken_step_text, bug_tag, diagnosis, fix_guide, created_at
            ) VALUES ('diag_rev_r8', ?, 2, 'step2', 'SECRET_ERROR_TYPE_R8', 'SECRET_DETAIL_R8', 'Fix', ?),
                     ('diag_leg_r8', ?, 1, 'step1', 'SECRET_LEG_ERR_R8', 'SECRET_LEG_DETAIL_R8', 'Fix', ?)""",
            (e_rev, now, e_leg, now),
        )

    # Seed LearningStore with revoked path, allowed mat_<mid> spine, pure learner topic, and reading records
    lstore = LearningStore()
    lstore.save(
        LearningProgress(
            book_id="mat_rev",
            name="SECRET_REV_TOPIC_R8",
            modules=[
                LearningModule(
                    id="m_rev",
                    name="Secret Mod",
                    order=1,
                    objective="Obj",
                    knowledge_points=[
                        KnowledgePoint(
                            id="kp_rev", name="SECRET_KP_R8", type="concept", module_id="m_rev"
                        )
                    ],
                )
            ],
        )
    )
    lstore.put_topic(
        TopicMetadata(path_id="mat_rev", goal="Secret"),
        [TopicSource(id="s_rev", kind="book", label="Rev", source_id="mat_rev")],
    )
    lstore.save(
        LearningProgress(
            book_id="mat_mat_allowed",
            name="Allowed Spine R8",
            modules=[
                LearningModule(
                    id="m_ok",
                    name="Allowed Mod",
                    order=1,
                    objective="Obj",
                    knowledge_points=[
                        KnowledgePoint(
                            id="kp_ok", name="Allowed KP", type="concept", module_id="m_ok"
                        )
                    ],
                )
            ],
        )
    )
    lstore.put_topic(
        TopicMetadata(path_id="mat_mat_allowed", goal="Allowed"),
        [TopicSource(id="s_ok", kind="book", label="Ok", source_id="mat_allowed")],
    )
    lstore.save(
        LearningProgress(
            book_id="topic_pure_r8",
            name="Pure Goal Topic R8",
            modules=[
                LearningModule(
                    id="m_pure",
                    name="Pure Mod",
                    order=1,
                    objective="Obj",
                    knowledge_points=[
                        KnowledgePoint(
                            id="kp_pure", name="Pure KP", type="concept", module_id="m_pure"
                        )
                    ],
                )
            ],
        )
    )
    lstore.put_topic(TopicMetadata(path_id="topic_pure_r8", goal="Pure goal"), [])
    lstore.record_reading_position("mat_rev", locator=3, percentage=0.3)
    lstore.record_reading_position("mat_allowed", locator=2, percentage=0.2)
    lstore.record_reading_activity(
        "mat_rev", extension_id="ext", action="quiz", locator=1, result_type="quiz"
    )

    allowed_set = {"mat_allowed"}
    monkeypatch.setattr(la, "assigned_reading_material_ids", lambda: set(allowed_set))
    monkeypatch.setattr(
        la,
        "assert_learning_material",
        lambda mid, **kw: (
            (_ for _ in ()).throw(PermissionError(f"Revoked: {mid}"))
            if mid not in allowed_set
            else None
        ),
    )
    monkeypatch.setattr(la, "assert_learning_surface", lambda surface: None)
    monkeypatch.setattr(session_pkg, "get_sqlite_session_store", lambda: sstore)
    for mod in (practice_cl, practice_shared):
        monkeypatch.setattr(mod, "get_sqlite_session_store", lambda: sstore)

    # --- R8-BLOCKER-03: diagnostics blindspots & radar ---
    bs = list_active_blindspots(db, allowed_material_ids=allowed_set)
    assert (
        "SECRET_REVOKED" not in str(bs)
        and "SECRET_ERROR_TYPE_R8" not in str(bs)
        and "SECRET_LEG_ERR_R8" not in str(bs)
    )
    radar = build_learner_blindspot_radar(db, language="en")
    assert (
        "SECRET_REVOKED" not in str(radar)
        and "SECRET_ERROR_TYPE_R8" not in str(radar)
        and "SECRET_LEG_ERR_R8" not in str(radar)
    )

    # --- R8-BLOCKER-04: generate_turn_micro_check fast-path ACL ---
    mc_gen = asyncio.run(
        generate_turn_micro_check(
            db,
            user_prompt="Explain derivative of x^2",
            assistant_answer="The derivative of x^2 is 2x by the power rule.",
            session_id="sess_r8",
            turn_id="turn_r8",
            mode="generative",
            language="en",
        )
    )
    assert "SECRET_STAGED_QUESTION_R8" not in str(mc_gen) and "SECRET_STAGED_ANS_R8" not in str(
        mc_gen
    )

    # --- R8-MAJOR-01: chapter checkpoint on mat_<mid> spine saves material_id='<mid>' (no mat_mat_<mid> lockout) ---
    cp_start = asyncio.run(
        practice_cl.start_chapter_boss_checkpoint_endpoint(
            practice_cl.ChapterCheckpointStartRequest(
                path_id="mat_mat_allowed", module_id="m_ok", language="en"
            )
        )
    )
    first_item_id = cp_start["questions"][0]["item_id"]
    cp_sub = asyncio.run(
        practice_cl.submit_chapter_boss_checkpoint_endpoint(
            cp_start["checkpoint_id"],
            practice_cl.ChapterCheckpointSubmitRequest(
                answers={first_item_id: "definitely_wrong_xyz"}, elapsed_sec=12, language="en"
            ),
        )
    )
    assert cp_sub["queued_entry_ids"], "Expected missed checkpoint card to be created"
    missed_eid = int(cp_sub["queued_entry_ids"][0])
    missed_row = asyncio.run(sstore.get_notebook_entry(missed_eid))
    assert missed_row is not None and missed_row["material_id"] == "mat_allowed"
    # Learner MUST be able to read their own missed checkpoint card without 403!
    assert asyncio.run(practice_shared._entry(missed_eid))["id"] == missed_eid

    # --- R8-MAJOR-02: dashboard, mastery_path router, and question_bank tool ACL ---
    dash_lib_p = asyncio.run(
        dash_router.get_learning_library("practice", limit=50, offset=0, search="")
    )
    assert "SECRET_REVOKED_QUESTION_R8" not in str(
        dash_lib_p
    ) and "SECRET_LEGACY_LEECH_R8" not in str(dash_lib_p)
    assert any(it["id"] == e_ok for it in dash_lib_p["items"])
    nav_rows = asyncio.run(sstore.list_notebook_navigation(allowed_material_ids=allowed_set))
    assert "SECRET_REVOKED_QUESTION_R8" not in str(
        nav_rows
    ) and "SECRET_LEGACY_LEECH_R8" not in str(nav_rows)
    assert any(r["id"] == e_ok for r in nav_rows)

    mp_topics = asyncio.run(mp_router.list_topics())
    mp_tids = {t["path_id"] for t in mp_topics["topics"]}
    assert "mat_rev" not in mp_tids and "mat_mat_allowed" in mp_tids and "topic_pure_r8" in mp_tids
    mp_idx = asyncio.run(mp_router.list_topic_index())
    assert "mat_rev" not in {t["path_id"] for t in mp_idx["topics"]}
    mp_prog = asyncio.run(mp_router.list_all_progress())
    assert "mat_rev" not in {s["book_id"] for s in mp_prog["summaries"]}
    mp_rec = asyncio.run(mp_router.list_reading_learning_records())
    assert {r.material_id for r in mp_rec.progress} == {"mat_allowed"}
    assert mp_rec.activities == []
    with pytest.raises(HTTPException) as exc_mp_get:
        asyncio.run(mp_router.get_topic("mat_rev"))
    assert exc_mp_get.value.status_code == 403
    with pytest.raises(HTTPException) as exc_mp_create:
        asyncio.run(
            mp_router.create_topic(
                mp_router.ConfirmTopicRequest(
                    name="Bad Topic",
                    goal="Bind revoked",
                    sources=[
                        mp_router.TopicSourceRequest(kind="book", source_id="mat_rev", label="Rev")
                    ],
                )
            )
        )
    assert exc_mp_create.value.status_code == 403
    # Pure topic & allowed spine remain accessible!
    assert asyncio.run(mp_router.get_topic("mat_mat_allowed"))["path_id"] == "mat_mat_allowed"
    assert asyncio.run(mp_router.get_topic("topic_pure_r8"))["path_id"] == "topic_pure_r8"

    tb_ov = asyncio.run(_overview(sstore))
    assert (
        "SECRET_" not in tb_ov.text and tb_ov.summary["stats"]["total"] == 3
    )  # e_ok + e_ok_cp + missed checkpoint card
    tb_list = asyncio.run(_list(sstore, filter_mode="all", category="", search="", limit=50))
    assert (
        "SECRET_REVOKED_QUESTION_R8" not in tb_list.text
        and "SECRET_LEGACY_LEECH_R8" not in tb_list.text
    )
    assert e_rev not in tb_list.summary["entry_ids"] and e_leg not in tb_list.summary["entry_ids"]
    tb_org_deny = asyncio.run(_organize(sstore, entry_ids=[e_rev], category="EvilCat", link=True))
    assert tb_org_deny.ok is False
    tb_bm_deny = asyncio.run(_bookmark(sstore, entry_ids=[e_leg], bookmarked=True))
    assert tb_bm_deny.ok is False

    # --- R8-MINOR-01: retag_entry_kc merge_old_alias must NOT mutate revoked sibling rows ---
    def card_tags():
        with pstore.connect() as conn:
            return dict(
                conn.execute(
                    "SELECT id, knowledge_point_id FROM notebook_entries WHERE id IN (?,?,?)",
                    (e_ok, e_rev, e_leg),
                )
            )

    tags_before = card_tags()
    with pytest.raises(PermissionError):
        retag_entry_kc(
            db,
            entry_id=e_ok,
            kc_label="Allowed Renamed KC",
            merge_old_alias=True,
            allowed_material_ids=allowed_set,
        )
    assert card_tags() == tags_before
    retag_res = retag_entry_kc(
        db, entry_id=e_ok, kc_label="Allowed Renamed KC", allowed_material_ids=allowed_set
    )
    tags_after = card_tags()
    assert tags_after[e_ok] == retag_res["kc_id"] != tags_before[e_ok]
    assert (tags_after[e_rev], tags_after[e_leg]) == (tags_before[e_rev], tags_before[e_leg])


def test_r9_redteam_all_blockers_majors_and_minors(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mu_isolated_root: Path,
    isolated_vault_paths: Path,
) -> None:
    """R9 certification regressions covering ALL 4 Blockers, 4 Majors, and 3 Minors."""
    import deeptutor.api.routers.dashboard as dash_router
    import deeptutor.api.routers.mastery_path as mp_router
    import deeptutor.api.routers.memory as mem_router
    import deeptutor.api.routers.practice.closed_loop_routes as practice_cl
    import deeptutor.api.routers.practice.shared as practice_shared
    from deeptutor.learning.models import (
        KnowledgePoint,
        LearningModule,
        LearningProgress,
        RepetitionState,
        ReviewTask,
        TopicMetadata,
        TopicSource,
    )
    import deeptutor.learning.storage as ls_mod
    from deeptutor.learning.storage import LearningStore
    import deeptutor.multi_user.context as mu_ctx
    import deeptutor.multi_user.learning_access as la
    from deeptutor.multi_user.models import CurrentUser, UserScope
    from deeptutor.reading.knowledge_capture import _select_workspace_material_ids
    from deeptutor.services.learning.proposal_store import _materialize_mastery_course
    from deeptutor.services.path_service import PathService
    from deeptutor.services.practice import leech_splitter_service
    from deeptutor.services.practice.closed_loop_engine.diagnostics import (
        list_active_blindspots,
        propagate_fire_implicit_credit,
    )
    from deeptutor.services.practice.closed_loop_engine.micro_checks import (
        ensure_closed_loop_tables,
    )
    from deeptutor.services.practice.daily_session import prepare_daily_learning_session
    from deeptutor.services.practice.learner_model import retag_entry_kc
    import deeptutor.services.session as session_pkg
    from deeptutor.services.session.source_inventory import _load_question_entry
    import deeptutor.services.session.sqlite_store as sqlite_store_pkg

    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "r9_data"))
    monkeypatch.setattr(ls_mod, "get_path_service", lambda: PathService(tmp_path / "r9_data"))

    db = tmp_path / "r9.sqlite3"
    sstore = SQLiteSessionStore(db)
    pstore = PracticeStore(db)
    now = time.time()

    # Seed allowed, revoked, legacy-allowed, legacy-revoked, and FIRe prereq/target entries
    asyncio.run(
        sstore.upsert_notebook_entries(
            None,
            [
                {
                    "origin_type": "external_import",
                    "origin_ref": "mat_ok",
                    "question_id": "q_ok_r9",
                    "question": "Allowed R9 question",
                    "correct_answer": "42",
                    "explanation": "Step 1 precondition; Step 2 result.",
                    "material_id": "mat_ok",
                    "knowledge_point_id": "kp_target_r9",
                    "is_correct": False,
                },
                {
                    "origin_type": "external_import",
                    "origin_ref": "mat_rev",
                    "question_id": "q_rev_r9",
                    "question": "SECRET_REV_Q_R9",
                    "correct_answer": "SECRET_REV_A_R9",
                    "explanation": "Secret explanation.",
                    "material_id": "mat_rev",
                    "knowledge_point_id": "kp_prereq_r9",
                    "is_correct": True,
                },
            ],
        )
    )
    e_ok = int(
        asyncio.run(sstore.find_notebook_entry_by_origin("external_import", "mat_ok", "q_ok_r9"))[
            "id"
        ]
    )
    e_rev = int(
        asyncio.run(sstore.find_notebook_entry_by_origin("external_import", "mat_rev", "q_rev_r9"))[
            "id"
        ]
    )
    with pstore.connect() as conn:
        ensure_closed_loop_tables(conn)
        cur_lok = conn.execute(
            """INSERT INTO notebook_entries(
                session_id, origin_type, origin_ref, question_id, question,
                question_type, options_json, correct_answer, explanation,
                material_id, knowledge_point_id, is_correct, result, created_at, updated_at
            ) VALUES (NULL, 'reading', 'mat_ok', 'q_lok_r9', 'Legacy ok leech question',
                      'short_answer', '{}', 'ANS_LOK', 'First premise; Final conclusion.', '', 'kc_lok_r9', 0, 'wrong', ?, ?)""",
            (now, now),
        )
        e_lok = int(cur_lok.lastrowid or 0)
        cur_lrev = conn.execute(
            """INSERT INTO notebook_entries(
                session_id, origin_type, origin_ref, question_id, question,
                question_type, options_json, correct_answer, explanation,
                material_id, knowledge_point_id, is_correct, result, created_at, updated_at
            ) VALUES (NULL, 'reading', 'mat_rev', 'q_lrev_r9', 'SECRET_LREV_Q_R9',
                      'short_answer', '{}', 'SECRET_LREV_A_R9', 'Secret.', '', 'kc_lrev_r9', 0, 'wrong', ?, ?)""",
            (now, now),
        )
        e_lrev = int(cur_lrev.lastrowid or 0)
        conn.execute(
            "INSERT OR REPLACE INTO practice_review_state(entry_id, is_mistake, first_wrong_at, lapses, due_at, review_count, interval_days, last_review_at, version) VALUES (?, 0, ?, 0, ?, 2, 5.0, ?, 0)",
            (e_rev, now - 86400, now + 86400, now - 3600),
        )
        conn.execute(
            "INSERT OR REPLACE INTO practice_review_state(entry_id, is_mistake, first_wrong_at, lapses, due_at, review_count) VALUES (?, 1, ?, 5, ?, 5)",
            (e_lrev, now - 86400, now - 3600),
        )
        conn.execute(
            "INSERT INTO practice_step_diagnoses(diag_id, entry_id, broken_step_number, broken_step_text, bug_tag, diagnosis, fix_guide, created_at) "
            "VALUES ('diag_lrev_r9', ?, 1, 's1', 'SECRET_MEM_BUGTAG_R9', 'Secret', 'Fix', ?)",
            (e_lrev, now),
        )

    # Seed Mastery paths:
    # 1) Pure goal topic with 0 reading sources + due ReviewTask + FIRe prereq chain (R9-MAJOR-01 + R9-MAJOR-03)
    lstore = LearningStore()
    lstore.save(
        LearningProgress(
            book_id="topic_pure_r9",
            name="Pure Goal R9",
            modules=[
                LearningModule(
                    id="m_pure",
                    name="Pure Mod",
                    order=1,
                    objective="Obj",
                    knowledge_points=[
                        KnowledgePoint(
                            id="kp_prereq_r9",
                            name="PrereqSecretR9",
                            type="concept",
                            module_id="m_pure",
                        ),
                        KnowledgePoint(
                            id="kp_target_r9",
                            name="TargetOkR9",
                            type="concept",
                            module_id="m_pure",
                            prerequisite_ids=["kp_prereq_r9"],
                        ),
                    ],
                )
            ],
            review_queue=[
                ReviewTask(
                    id="rt_pure_r9",
                    knowledge_point_id="kp_target_r9",
                    knowledge_type="concept",
                    due_at=now - 3600,
                    priority=1,
                    state=RepetitionState(next_review_at=now - 3600),
                )
            ],
        )
    )
    lstore.put_topic(TopicMetadata(path_id="topic_pure_r9", goal="Pure goal"), [])
    # 2) Topic binding a revoked question_bank entry (R9-BLOCKER-04)
    lstore.save(
        LearningProgress(
            book_id="topic_qb_rev_r9",
            name="QB Rev Topic",
            modules=[
                LearningModule(
                    id="m_qb",
                    name="QB Mod",
                    order=1,
                    objective="Obj",
                    knowledge_points=[
                        KnowledgePoint(id="kp_qb", name="QB KP", type="concept", module_id="m_qb")
                    ],
                )
            ],
        )
    )
    lstore.put_topic(
        TopicMetadata(path_id="topic_qb_rev_r9", goal="QB rev"),
        [TopicSource(id="src_qb_rev", kind="question_bank", label="QB", source_id=str(e_lrev))],
    )

    allowed_set = {"mat_ok"}
    monkeypatch.setattr(la, "assigned_reading_material_ids", lambda: set(allowed_set))
    monkeypatch.setattr(
        la,
        "assert_learning_material",
        lambda mid, **kw: (
            (_ for _ in ()).throw(PermissionError(f"Revoked: {mid}"))
            if mid not in allowed_set
            else None
        ),
    )
    monkeypatch.setattr(session_pkg, "get_sqlite_session_store", lambda: sstore)
    monkeypatch.setattr(sqlite_store_pkg, "get_sqlite_session_store", lambda: sstore)
    for mod in (practice_cl, practice_shared):
        monkeypatch.setattr(mod, "get_sqlite_session_store", lambda: sstore)

    # --- R9-BLOCKER-01: GET /api/memory/blindspots + direct list_active_blindspots without explicit kwarg ---
    mem_bs = asyncio.run(mem_router.get_memory_blindspots())
    assert "SECRET_MEM_BUGTAG_R9" not in str(mem_bs) and "kc_lrev_r9" not in str(mem_bs)
    direct_bs = list_active_blindspots(db, limit=20)
    assert "SECRET_MEM_BUGTAG_R9" not in str(direct_bs) and "kc_lrev_r9" not in str(direct_bs)

    # --- R9-BLOCKER-02 & R9-BLOCKER-03: empty material_ids=() workspace ACL filtering ---
    class _TabMat:
        def __init__(self, mid: str) -> None:
            self.material_id = mid

    class _Tab:
        def __init__(self, mid: str) -> None:
            self.material = _TabMat(mid)

    class _Ws:
        def __init__(self, mids: list[str]) -> None:
            self.tabs = [_Tab(m) for m in mids]

    assert _select_workspace_material_ids(
        _Ws(["mat_ok", "mat_rev"]), (), not_in_workspace_error="err"
    ) == ["mat_ok"]
    with pytest.raises(PermissionError):
        _select_workspace_material_ids(_Ws(["mat_rev"]), (), not_in_workspace_error="err")
    with pytest.raises(PermissionError):
        _select_workspace_material_ids(
            _Ws(["mat_ok", "mat_rev"]), ["mat_rev"], not_in_workspace_error="err"
        )

    # --- R9-BLOCKER-04: TopicSourceKind.QUESTION_BANK + source_inventory._load_question_entry ACL ---
    assert la.is_learning_path_allowed("topic_qb_rev_r9", allowed_set, lstore=lstore) is False
    with pytest.raises(HTTPException) as exc_qb_create:
        asyncio.run(
            mp_router.create_topic(
                mp_router.ConfirmTopicRequest(
                    name="Hijack QB",
                    goal="Exfil",
                    sources=[
                        mp_router.TopicSourceRequest(
                            kind="question_bank", source_id=str(e_lrev), label="H"
                        )
                    ],
                )
            )
        )
    assert exc_qb_create.value.status_code == 403
    assert asyncio.run(_load_question_entry(sstore, e_rev)) == ("", "")
    assert asyncio.run(_load_question_entry(sstore, e_lrev)) == ("", "")
    ok_block, _ = asyncio.run(_load_question_entry(sstore, e_ok))
    assert "Allowed R9 question" in ok_block

    # --- R9-MAJOR-01: pure goal topic (topic_pure_r9) MUST NOT self-lockout in chapter_checkpoint or daily_session ---
    # Seed a verifiable card on topic_pure_r9 so submit_chapter_checkpoint produces a missed card
    asyncio.run(
        sstore.upsert_notebook_entries(
            None,
            [
                {
                    "origin_type": "external_import",
                    "origin_ref": "pure_r9",
                    "question_id": "q_pure_cp_r9",
                    "question": "Pure goal checkpoint check: 2 + 2 = ?",
                    "correct_answer": "4",
                    "mastery_path_id": "topic_pure_r9",
                    "material_id": "",
                    "knowledge_point_id": "kp_target_r9",
                    "is_correct": True,
                }
            ],
        )
    )
    cp_pure = asyncio.run(
        practice_cl.start_chapter_boss_checkpoint_endpoint(
            practice_cl.ChapterCheckpointStartRequest(
                path_id="topic_pure_r9", module_id="m_pure", language="en"
            )
        )
    )
    cp_pure_sub = asyncio.run(
        practice_cl.submit_chapter_boss_checkpoint_endpoint(
            cp_pure["checkpoint_id"],
            practice_cl.ChapterCheckpointSubmitRequest(
                answers={cp_pure["questions"][0]["item_id"]: "wrong_999"},
                elapsed_sec=10,
                language="en",
            ),
        )
    )
    assert cp_pure_sub["queued_entry_ids"]
    pure_missed_id = int(cp_pure_sub["queued_entry_ids"][0])
    pure_missed = asyncio.run(sstore.get_notebook_entry(pure_missed_id))
    assert (
        pure_missed is not None
        and pure_missed["material_id"] == ""
        and pure_missed["mastery_path_id"] == "topic_pure_r9"
    )
    assert asyncio.run(practice_shared._entry(pure_missed_id))["id"] == pure_missed_id
    q_ids = set(
        pstore.queue("UTC", limit=50, now=time.time() + 60, allowed_material_ids=allowed_set)
    )
    assert pure_missed_id in q_ids
    # Also verify daily_session materialization on a pure goal topic with no reusable card sets material_id=""
    lstore.save(
        LearningProgress(
            book_id="topic_pure_ds_r9",
            name="Pure Daily R9",
            modules=[
                LearningModule(
                    id="m_ds",
                    name="DS Mod",
                    order=1,
                    objective="Obj",
                    knowledge_points=[
                        KnowledgePoint(
                            id="kp_ds_new_r9",
                            name="Brand New Pure Concept",
                            type="concept",
                            module_id="m_ds",
                        )
                    ],
                )
            ],
            review_queue=[
                ReviewTask(
                    id="rt_ds_r9",
                    knowledge_point_id="kp_ds_new_r9",
                    knowledge_type="concept",
                    due_at=now - 3600,
                    priority=1,
                    state=RepetitionState(next_review_at=now - 3600),
                )
            ],
        )
    )
    lstore.put_topic(TopicMetadata(path_id="topic_pure_ds_r9", goal="Pure DS"), [])
    ds_res = asyncio.run(prepare_daily_learning_session(sstore, timezone="UTC", now=now))
    with pstore.connect() as conn:
        ds_rows = conn.execute(
            "SELECT id, material_id FROM notebook_entries WHERE mastery_path_id = 'topic_pure_ds_r9'"
        ).fetchall()
    if ds_rows:
        assert all(str(r[1] or "") == "" for r in ds_rows)
        assert asyncio.run(practice_shared._entry(int(ds_rows[0][0])))["id"] == int(ds_rows[0][0])

    # --- R9-MAJOR-02: split_leech_into_atomic_inbox preserves legacy origin_ref & blocks revoked ---
    async def model_cards(*args, **kwargs):
        return {
            "cards": [
                {
                    "question": "What is the name of an angle measuring ninety degrees?",
                    "answer": "A right angle",
                },
                {"question": "How many degrees make up a straight angle?", "answer": "180"},
            ]
        }

    monkeypatch.setattr(leech_splitter_service, "_call_llm_json", model_cards)
    preview = asyncio.run(
        leech_splitter_service.preview_leech_split(db, e_lok, language="en", allowed=allowed_set)
    )
    assert preview["status"] == "preview"
    split_ok = leech_splitter_service.commit_leech_split(
        db,
        e_lok,
        allowed=allowed_set,
        preview_token=preview["preview_token"],
        confirmed=True,
        suspend_original=False,
    )
    child_ids = [ch["draft_id"] for ch in split_ok["staged_children"]]
    assert len(child_ids) == 2
    with pstore.connect() as conn:
        staged_mids = [
            str(r[0])
            for r in conn.execute(
                "SELECT material_id FROM practice_staged_cards WHERE draft_id IN (?, ?)",
                tuple(child_ids),
            ).fetchall()
        ]
    assert staged_mids == ["mat_ok", "mat_ok"]
    with pytest.raises(PermissionError):
        asyncio.run(
            leech_splitter_service.preview_leech_split(
                db, e_lrev, language="en", allowed=allowed_set
            )
        )

    # --- R9-MAJOR-03: propagate_fire_implicit_credit MUST NOT mutate or leak revoked prereq card ---
    with pstore.connect() as conn:
        conn.row_factory = sqlite3.Row
        before_rev = dict(
            conn.execute(
                "SELECT due_at, version FROM practice_review_state WHERE entry_id = ?", (e_rev,)
            ).fetchone()
        )
        credited = propagate_fire_implicit_credit(
            conn,
            entry={
                "id": e_ok,
                "knowledge_point_id": "kp_target_r9",
                "mastery_path_id": "topic_pure_r9",
            },
            request_id="req_fire_r9",
            now=now,
        )
        after_rev = dict(
            conn.execute(
                "SELECT due_at, version FROM practice_review_state WHERE entry_id = ?", (e_rev,)
            ).fetchone()
        )
    assert "PrereqSecretR9" not in credited
    assert after_rev == before_rev

    # --- R9-MINOR-01: direct retag_entry_kc blocks revoked primary entry ---
    with pytest.raises(PermissionError):
        retag_entry_kc(db, entry_id=e_rev, kc_label="ShouldFail", allowed_material_ids=allowed_set)

    # --- R9-MINOR-02: _proposal_owner_and_workspace reads CurrentUser.id & _materialize_mastery_course uses valid schema ---
    real_user = CurrentUser(
        id="usr_r9_real",
        username="alice",
        role="student",
        scope=UserScope(kind="user", user_id="usr_r9_real", root=tmp_path / "r9_data"),
    )
    token = mu_ctx.set_current_user(real_user)
    try:
        owner_id, _ = mp_router._proposal_owner_and_workspace()
    finally:
        mu_ctx.reset_current_user(token)
    assert owner_id == "usr_r9_real"
    mat_res = _materialize_mastery_course(
        title="R9 Course",
        summary="Valid schema check",
        payload={"modules": [{"name": "Mod 1", "knowledge_points": ["KP A", "KP B"]}]},
    )
    assert mat_res["created_id"] == mat_res["path_id"] and mat_res["kp_count"] == 2
    assert mat_res["route"] == f"/learning/mastery/{mat_res['path_id']}"
    assert lstore.load(mat_res["path_id"]) is not None

    # --- R9-MINOR-03: dashboard.get_learning_library respects learning_surface_allowed('reading') ---
    monkeypatch.setattr(la, "learning_surface_allowed", lambda surface: surface != "reading")
    lib_watch = asyncio.run(dash_router.get_learning_library("watching"))
    assert lib_watch["items"] == [] and lib_watch["can_create"] is False
    lib_read = asyncio.run(dash_router.get_learning_library("reading"))
    assert lib_read["items"] == [] and lib_read["can_create"] is False


def test_r10_redteam_all_blockers_majors_and_minors(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mu_isolated_root: Path,
    isolated_vault_paths: Path,
) -> None:
    """R10 certification regressions covering ALL 2 Blockers, 3 Majors, and 1 Minor:
    - R10-BLOCKER-01: _build_question_bank_context enforces ACL on non-chat turns
    - R10-BLOCKER-02: tarn_core/cognition.py build_learner_cognition_snapshot enforces ACL across all 6 collectors
    - R10-MAJOR-01: is_learning_path_allowed & _assert_topic_sources_allowed fail closed when question_bank entry is missing/unreadable
    - R10-MAJOR-02: tools/learning_proposals.py uses CurrentUser.id for end-to-end tool->API proposal roundtrip
    - R10-MAJOR-03: list_active_blindspots checks eff_allowed (not raw allowed_material_ids) when notebook_entries is absent
    - R10-MINOR-01: get_cognitive_habit_ledger fails closed without notebook_entries; propagate_fire_implicit_credit forwards explicit allowed_material_ids
    """
    import deeptutor.api.routers.mastery_path as mp_router
    from deeptutor.learning.models import (
        ErrorRecord,
        ErrorType,
        KnowledgePoint,
        LearningModule,
        LearningProgress,
        TopicMetadata,
        TopicSource,
    )
    import deeptutor.learning.storage as ls_mod
    from deeptutor.learning.storage import LearningStore
    import deeptutor.multi_user.context as mu_ctx
    import deeptutor.multi_user.learning_access as la
    from deeptutor.multi_user.models import CurrentUser, UserScope
    from deeptutor.reading.fts_index import ReadingFtsIndex
    from deeptutor.services.path_service import PathService
    from deeptutor.services.practice.closed_loop_engine.capture_and_remediation import (
        get_cognitive_habit_ledger,
    )
    from deeptutor.services.practice.closed_loop_engine.diagnostics import (
        list_active_blindspots,
        propagate_fire_implicit_credit,
    )
    from deeptutor.services.practice.closed_loop_engine.micro_checks import (
        ensure_closed_loop_tables,
    )
    from deeptutor.services.practice.misconceptions import ensure_misconception_tables
    import deeptutor.services.session as session_pkg
    from deeptutor.services.session._turn_runtime_shared import _build_question_bank_context
    import deeptutor.services.session.sqlite_store as sqlite_store_pkg
    from deeptutor.tarn_core.cognition import build_learner_cognition_snapshot
    from deeptutor.tools.learning_proposals import proposal_owner_and_workspace

    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "r10_data"))
    monkeypatch.setattr(ls_mod, "get_path_service", lambda: PathService(tmp_path / "r10_data"))

    db = tmp_path / "r10.sqlite3"
    sstore = SQLiteSessionStore(db)
    pstore = PracticeStore(db)
    now = time.time()

    asyncio.run(
        sstore.upsert_notebook_entries(
            None,
            [
                {
                    "origin_type": "external_import",
                    "origin_ref": "mat_ok",
                    "question_id": "q_ok_r10",
                    "question": "Allowed R10 eigenvalue card",
                    "correct_answer": "OK_ANS_10",
                    "material_id": "mat_ok",
                    "knowledge_point_id": "kc_ok_r10",
                    "is_correct": False,
                },
                {
                    "origin_type": "external_import",
                    "origin_ref": "mat_rev",
                    "question_id": "q_rev_r10",
                    "question": "SECRET_REV_QUANTUM_R10",
                    "correct_answer": "SECRET_42_R10",
                    "material_id": "mat_rev",
                    "knowledge_point_id": "kc_rev_r10",
                    "is_correct": False,
                },
            ],
        )
    )
    e_ok = int(
        asyncio.run(sstore.find_notebook_entry_by_origin("external_import", "mat_ok", "q_ok_r10"))[
            "id"
        ]
    )
    e_rev = int(
        asyncio.run(
            sstore.find_notebook_entry_by_origin("external_import", "mat_rev", "q_rev_r10")
        )["id"]
    )
    with pstore.connect() as conn:
        ensure_closed_loop_tables(conn)
        ensure_misconception_tables(conn)
        cur_lrev = conn.execute(
            """INSERT INTO notebook_entries(
                session_id, origin_type, origin_ref, question_id, question,
                question_type, options_json, correct_answer, explanation,
                material_id, knowledge_point_id, is_correct, result, created_at, updated_at
            ) VALUES (NULL, 'reading', 'mat_rev', 'q_lrev_r10', 'SECRET_LREV_QUANTUM_R10',
                      'short_answer', '{}', 'SECRET_99_R10', '', '', 'kc_lrev_r10', 0, 'wrong', ?, ?)""",
            (now, now),
        )
        e_lrev = int(cur_lrev.lastrowid or 0)
        for eid in (e_ok, e_rev, e_lrev):
            conn.execute(
                "INSERT OR REPLACE INTO practice_review_state(entry_id, is_mistake, first_wrong_at, lapses, due_at, review_count) VALUES (?, 1, ?, 3, ?, 3)",
                (eid, now - 86400, now - 3600),
            )
        from deeptutor.services.cognition.identity import scope_keys
        from deeptutor.services.cognition.store import append_cognitive_evidence

        owner, workspace = scope_keys(None, None)
        tags = dict(conn.execute("SELECT id,knowledge_point_id FROM notebook_entries"))
        for eid, material, attempts in ((e_ok, "mat_ok", 2), (e_rev, "mat_rev", 3)):
            for attempt in range(attempts):
                append_cognitive_evidence(
                    conn,
                    user_id=owner,
                    workspace_id=workspace,
                    event={
                        "event_id": f"r10-{eid}-{attempt}",
                        "kc_id": tags[eid],
                        "material_id": material,
                        "event_kind": "quiz_attempt",
                        "source_brain": "practice",
                        "observed_at": now - 10 + attempt,
                        "is_correct": 0,
                        "grading_tier": "deterministic",
                    },
                )
        conn.execute(
            """INSERT INTO practice_distractor_misconceptions(
                owner_kind, owner_id, option_key, code, tag, reason, bridge, updated_at
            ) VALUES ('entry', ?, 'A', 'c_rev', 'SECRET_MISC_REV_R10', 'r', 'b', ?),
                     ('entry', ?, 'A', 'c_lrev', 'SECRET_MISC_LREV_R10', 'r', 'b', ?),
                     ('entry', ?, 'A', 'c_ok', 'OK_MISC_R10', 'r', 'b', ?)""",
            (str(e_rev), now, str(e_lrev), now, str(e_ok), now),
        )

    # Seed FTS margin notes for both mat_ok and mat_rev
    fts_db = tmp_path / "r10_fts.sqlite3"
    fts = ReadingFtsIndex(db_path=fts_db)
    fts.upsert_annotation_entry(
        entry_id="ann_rev_r10",
        material_id="mat_rev",
        locator=1,
        quote="eigenvalue quote",
        text="SECRET_MARGIN_NOTE_R10 eigenvalue",
    )
    fts.upsert_annotation_entry(
        entry_id="ann_ok_r10",
        material_id="mat_ok",
        locator=1,
        quote="eigenvalue ok",
        text="OK_MARGIN_NOTE_R10 eigenvalue",
    )

    # Seed LearningStore with revoked path + mixed book_ok + missing question_bank topic (R10-MAJOR-01)
    lstore = LearningStore()
    lstore.save(
        LearningProgress(
            book_id="mat_rev",
            name="SECRET_REV_PATH_R10",
            modules=[
                LearningModule(
                    id="m_rev",
                    name="Rev Mod",
                    order=1,
                    objective="Obj",
                    knowledge_points=[
                        KnowledgePoint(
                            id="kp_rev_r10",
                            name="SECRET_BKT_KP_R10",
                            type="concept",
                            module_id="m_rev",
                        )
                    ],
                )
            ],
            error_records=[
                ErrorRecord(
                    id="er_rev_r10",
                    question_id="q1",
                    knowledge_point_id="kp_rev_r10",
                    module_id="m_rev",
                    error_type=ErrorType.UNDERSTANDING_DEVIATION,
                    status="active",
                    created_at=now - 100,
                )
            ],
        )
    )
    lstore.put_topic(
        TopicMetadata(path_id="mat_rev", goal="Secret"),
        [TopicSource(id="s_rev", kind="book", label="Rev", source_id="mat_rev")],
    )
    lstore.save(
        LearningProgress(
            book_id="topic_qb_missing_r10",
            name="Missing QB",
            modules=[],
        )
    )
    lstore.put_topic(
        TopicMetadata(path_id="topic_qb_missing_r10", goal="Missing QB"),
        [
            TopicSource(id="s_ok_b", kind="book", label="Ok", source_id="mat_ok"),
            TopicSource(id="s_miss_qb", kind="question_bank", label="Miss", source_id="999999"),
        ],
    )

    allowed_set = {"mat_ok"}
    monkeypatch.setattr(la, "assigned_reading_material_ids", lambda: set(allowed_set))
    monkeypatch.setattr(
        la,
        "assert_learning_material",
        lambda mid, **kw: (
            (_ for _ in ()).throw(PermissionError(f"Revoked: {mid}"))
            if mid not in allowed_set
            else None
        ),
    )
    monkeypatch.setattr(session_pkg, "get_sqlite_session_store", lambda: sstore)
    monkeypatch.setattr(sqlite_store_pkg, "get_sqlite_session_store", lambda: sstore)

    # --- R10-BLOCKER-01: _build_question_bank_context enforces ACL on non-chat turns ---
    qb_ctx = asyncio.run(_build_question_bank_context(sstore, [e_rev, e_lrev, e_ok]))
    assert "SECRET_REV_QUANTUM_R10" not in qb_ctx and "SECRET_LREV_QUANTUM_R10" not in qb_ctx
    assert "Allowed R10 eigenvalue card" in qb_ctx

    # --- R10-BLOCKER-02: build_learner_cognition_snapshot enforces ACL across all collectors ---
    snap = build_learner_cognition_snapshot(
        db_path=db,
        query="eigenvalue",
        material_id="",
        fts_db_path=fts_db,
        l3_preferences="",
    )
    snap_str = str(snap)
    assert "SECRET_BKT_KP_R10" not in snap_str
    assert "kc_rev_r10" not in snap_str and "kc_lrev_r10" not in snap_str
    assert "SECRET_MISC_REV_R10" not in snap_str and "SECRET_MISC_LREV_R10" not in snap_str
    assert "SECRET_MARGIN_NOTE_R10" not in snap_str
    assert (
        "kc_ok_r10" in snap_str and "OK_MISC_R10" in snap_str and "OK_MARGIN_NOTE_R10" in snap_str
    )

    # --- R10-MAJOR-01: missing/unreadable question_bank source MUST fail closed (even alongside valid book source) ---
    assert la.is_learning_path_allowed("topic_qb_missing_r10", allowed_set, lstore=lstore) is False
    with pytest.raises(HTTPException) as exc_miss:
        asyncio.run(
            mp_router.create_topic(
                mp_router.ConfirmTopicRequest(
                    name="Bad Missing QB",
                    goal="Fail closed",
                    sources=[
                        mp_router.TopicSourceRequest(
                            kind="question_bank", source_id="999999", label="Miss"
                        )
                    ],
                )
            )
        )
    assert exc_miss.value.status_code == 403

    # --- R10-MAJOR-02: tools/learning_proposals.proposal_owner_and_workspace matches mastery_path.py ---
    real_user = CurrentUser(
        id="usr_r10_tool_api",
        username="alice",
        role="student",
        scope=UserScope(kind="user", user_id="usr_r10_tool_api", root=tmp_path / "r10_data"),
    )
    token = mu_ctx.set_current_user(real_user)
    try:
        assert proposal_owner_and_workspace()[0] == "usr_r10_tool_api"
        assert mp_router._proposal_owner_and_workspace() == proposal_owner_and_workspace()
    finally:
        mu_ctx.reset_current_user(token)

    # --- R10-MAJOR-03 & R10-MINOR-01: missing notebook_entries table MUST fail closed in blindspots & habit ledger ---
    db_nonb = tmp_path / "r10_nonb.sqlite3"
    with closing(sqlite3.connect(db_nonb)) as conn:
        ensure_closed_loop_tables(conn)
        conn.execute(
            "INSERT INTO practice_step_diagnoses(diag_id, entry_id, broken_step_number, broken_step_text, bug_tag, diagnosis, fix_guide, created_at) "
            "VALUES ('sd_nonb', 99, 1, 'x', 'SECRET_NONB_BUG_R10', 'sign error', 'fix', ?)",
            (now,),
        )
        conn.commit()
    assert "SECRET_NONB_BUG_R10" not in str(list_active_blindspots(db_nonb, limit=10))
    ledger_nonb = get_cognitive_habit_ledger(db_nonb, language="en")
    assert ledger_nonb["cognitive_habits"] == []

    # --- R10-MINOR-01: propagate_fire_implicit_credit forwards explicit allowed_material_ids outside active user ---
    monkeypatch.setattr(la, "assigned_reading_material_ids", lambda: None)
    with pstore.connect() as conn:
        conn.row_factory = sqlite3.Row
        assert (
            propagate_fire_implicit_credit(
                conn,
                entry={"id": e_ok, "knowledge_point_id": "kp_rev_r10"},
                request_id="req_r10_explicit",
                now=now,
                allowed_material_ids=allowed_set,
            )
            == []
        )
