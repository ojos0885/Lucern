from __future__ import annotations

from pathlib import Path
import sqlite3

import pytest

from deeptutor.learning.models import (
    KnowledgePoint,
    KnowledgeType,
    LearningModule,
    LearningProgress,
)
from deeptutor.learning.storage import LearningStore
from deeptutor.services.practice import closed_loop_engine as cle
from deeptutor.services.session.sqlite_store import SQLiteSessionStore


@pytest.fixture
def temp_store(tmp_path, monkeypatch):
    db_path = tmp_path / "sessions.db"
    store = SQLiteSessionStore(db_path)
    import deeptutor.learning.storage as learning_storage
    import deeptutor.reading.store as reading_store
    from deeptutor.services.cognition import preferences
    import deeptutor.services.path_service as path_service
    import deeptutor.services.practice.question_harvester as qh

    paths = path_service.PathService(workspace_root=tmp_path / "data")
    monkeypatch.setattr(path_service, "get_path_service", lambda: paths)
    monkeypatch.setattr(learning_storage, "get_path_service", lambda: paths)
    monkeypatch.setattr(preferences, "get_sqlite_session_store", lambda: store)
    monkeypatch.setattr(reading_store, "get_path_service", lambda: paths)

    # Force deterministic offline fallback during unit tests
    async def no_llm(*_args, **_kwargs):
        return None

    monkeypatch.setattr(cle, "_call_llm_json", no_llm)
    monkeypatch.setattr(qh, "_extract_via_llm", no_llm)
    return store


def test_pedagogy_mode_roundtrip_and_prompt_block(temp_store):
    assert cle.get_pedagogy_mode() == "auto"
    assert cle.set_pedagogy_mode("direct") == "direct"
    assert cle.get_pedagogy_mode() == "direct"
    assert cle.set_pedagogy_mode("coach") == "coach"
    assert cle.get_pedagogy_mode() == "coach"
    assert cle.set_pedagogy_mode("auto") == "auto"
    block_zh = cle.build_pedagogy_prompt_block("zh")
    assert "启发式学习教练模式" in block_zh
    assert "点破卡点" in block_zh
    block_en = cle.build_pedagogy_prompt_block("en")
    assert "Guided Learning Coach Mode" in block_en


@pytest.mark.anyio
async def test_micro_check_wrong_answer_enters_active_mistake_queue_and_feeds_blindspot_radar(temp_store):
    generated = await cle.generate_turn_micro_check(
        temp_store.db_path,
        user_prompt="为什么换元积分结果不对？",
        assistant_answer="定积分换元时，积分上下限必须随新变量同步变换，且新变量函数在区间上需单调可导 [p.142]。",
        session_id="sess_calc_1",
        turn_id="turn_9",
        material_id="mat_calc",
        material_title="高等数学同济版",
        locator=142,
        language="zh",
    )
    assert generated["check_id"].startswith("mc_")
    # Round 65 P1.2: Offline micro-check honestly downgrades to generative cloze (no giveaway distractors)
    assert generated["question_mode"] == "generative"
    assert generated["options"] == {}

    committed = await cle.commit_turn_micro_check(
        temp_store,
        check_id=generated["check_id"],
        user_answer="完全无关的错误猜测xyz",
        session_title="微积分换元答疑",
    )
    assert committed["is_correct"] is False
    assert committed["entry_id"] > 0
    assert committed["scheduled_in_days"] == 0

    entry = await temp_store.get_notebook_entry(committed["entry_id"])
    assert entry is not None
    assert entry["material_id"] == "mat_calc"
    assert entry["section_title"] == "p.142"
    assert entry["resolved"] is False

    # Verify Unified Blindspot Radar injects active mistake into tutor prompt!
    radar = cle.build_learner_blindspot_radar(
        temp_store.db_path,
        user_text="换元积分上下限怎么算",
        material_id="mat_calc",
        language="zh",
    )
    assert "个人历史错因与薄弱点雷达" in radar
    assert generated["blindspot_tag"] in radar

    stats = cle.get_closed_loop_stats(temp_store.db_path)
    assert stats["captured_micro_checks"] == 1
    assert stats["due_mistakes_count"] >= 1
    assert stats["recommended_href"] == "/learning/practice?autostart=daily"


@pytest.mark.anyio
async def test_generative_micro_check_and_numeric_equivalence_grading(temp_store):
    gen_item = await cle.generate_turn_micro_check(
        temp_store.db_path,
        user_prompt="定积分上下限变换",
        assistant_answer="必须先满足定理定义域与单调可导假设条件，同步变换上下限 [p.88]。",
        material_id="mat_calc",
        material_title="高等数学",
        locator=88,
        mode="generative",
        language="zh",
    )
    assert gen_item["question_mode"] == "generative"
    assert gen_item["options"] == {}

    # Seed an exact fraction expected_answer to verify answers.py mathematical equivalence (0.5 == 1/2)
    with sqlite3.connect(temp_store.db_path) as conn:
        conn.execute(
            "UPDATE practice_micro_checks SET expected_answer = '1/2' WHERE check_id = ?",
            (gen_item["check_id"],),
        )
        conn.commit()

    committed = await cle.commit_turn_micro_check(
        temp_store,
        check_id=gen_item["check_id"],
        user_answer="0.5",
        language="zh",
    )
    assert committed["is_correct"] is True
    assert committed["scheduled_in_days"] == 3


@pytest.fixture
def transfer_model(temp_store, monkeypatch):
    async def author(system, prompt, **kwargs):
        if "expected_answer" in system:
            return {
                "question": "两个正概率的互斥事件能否独立？请说明乘积判据。",
                "expected_answer": "交集概率为零，而概率乘积大于零，因此不独立。",
                "key_concepts": ["交集", "乘积"],
                "explanation": "P(AB) != P(A)P(B)。",
            }
        return {
            "question": "抛一次骰子，点数是 1 和点数是 2 这两个事件有什么关系？",
            "choices": ["互斥且不独立", "独立且不互斥", "都满足", "都不满足"],
            "correct_index": 0,
            "diagnosis_tag": "混淆独立和互斥",
            "explanation": "交集为空。",
        }

    async def solve(system, prompt, **kwargs):
        assert "correct_index" not in prompt
        return {"solved_index": 0, "confident": True}

    monkeypatch.setattr(cle, "_call_llm_json", author)
    monkeypatch.setattr(cle, "_call_blind_solver_json", solve)


@pytest.mark.anyio
async def test_transfer_challenge_catches_rote_memorization_illusion_and_syncs_mastery(
    temp_store, transfer_model
):
    # Seed a Mastery Path with a matching KP to verify bidirectional Mastery <-> Practice sync
    lstore = LearningStore()
    lstore.save(
        LearningProgress(
            book_id="prob_path",
            name="概率论核心",
            modules=[
                LearningModule(
                    id="m1",
                    name="事件关系",
                    order=1,
                    knowledge_points=[
                        KnowledgePoint(
                            id="kp_indep",
                            name="互斥事件与相互独立判据",
                            type=KnowledgeType.CONCEPT,
                            module_id="m1",
                        )
                    ],
                )
            ],
        )
    )

    await temp_store.upsert_notebook_entries(
        None,
        [
            {
                "origin_type": "external_import",
                "origin_ref": "test-bank",
                "question_id": "q_prob_1",
                "knowledge_point_id": "互斥事件与相互独立判据",
                "question": "已知 P(A)>0, P(B)>0，若 A 与 B 互斥，则 A 与 B 一定独立吗？",
                "question_type": "choice",
                "options": {"A": "一定独立", "B": "一定不独立", "C": "不一定", "D": "条件不足"},
                "correct_answer": "B",
                "explanation": "概率非零的互斥事件满足 P(AB)=0 != P(A)P(B)，故一定不独立。",
                "is_correct": False,
            }
        ],
    )
    entry = await temp_store.find_notebook_entry_by_origin("external_import", "test-bank", "q_prob_1")
    assert entry is not None

    challenge = await cle.create_transfer_challenge(
        temp_store.db_path,
        entry=entry,
        user_answer="B",
        was_correct=True,
        language="zh",
    )
    with sqlite3.connect(temp_store.db_path) as conn:
        right = conn.execute(
            "SELECT correct_answer FROM practice_transfer_challenges WHERE challenge_id = ?",
            (challenge["challenge_id"],),
        ).fetchone()[0]
    wrong = next(k for k in ("A", "B", "C", "D") if k != right)

    # 1) Fail isomorphic variant -> catches illusion & writes active ErrorRecord to Mastery Path!
    failed = cle.verify_transfer_challenge(
        temp_store.db_path,
        entry_id=entry["id"],
        challenge_id=challenge["challenge_id"],
        answer=wrong,
    )
    assert failed["passed"] is False
    assert failed["verdict"] == "illusion_caught"
    assert "互斥事件与相互独立判据" in failed["synced_mastery_kps"]
    prog_after_fail = lstore.load("prob_path")
    assert prog_after_fail is not None
    assert any(er.knowledge_point_id == "kp_indep" and er.status == "active" for er in prog_after_fail.error_records)

    # 2) Pass generative isomorphic variant -> graduates Mastery ErrorRecord to 'review' + records evidence!
    gen_challenge = await cle.create_transfer_challenge(
        temp_store.db_path,
        entry=entry,
        user_answer=wrong,
        was_correct=False,
        mode="generative",
        language="zh",
    )
    assert gen_challenge["question_mode"] == "generative"
    with sqlite3.connect(temp_store.db_path) as conn:
        exp_ans = conn.execute(
            "SELECT expected_answer FROM practice_transfer_challenges WHERE challenge_id = ?",
            (gen_challenge["challenge_id"],),
        ).fetchone()[0]

    passed = cle.verify_transfer_challenge(
        temp_store.db_path,
        entry_id=entry["id"],
        challenge_id=gen_challenge["challenge_id"],
        answer=exp_ans,
    )
    assert passed["passed"] is True
    assert passed["verdict"] == "transfer_mastered"
    prog_after_pass = lstore.load("prob_path")
    assert prog_after_pass is not None
    transfer_errors = [
        er.status for er in prog_after_pass.error_records if er.knowledge_point_id == "kp_indep"
    ]
    assert transfer_errors == ["review"]
    with sqlite3.connect(temp_store.db_path) as conn:
        observations = conn.execute(
            """SELECT e.is_correct FROM cognitive_evidence_log e
            JOIN kc_objective_links l ON l.kc_id=e.kc_id AND l.user_id=e.user_id AND l.workspace_id=e.workspace_id
            WHERE l.path_id=? AND l.objective_id=? AND e.event_kind='transfer_challenge' AND e.voided_at IS NULL
            ORDER BY e.observed_at""",
            ("prob_path", "kp_indep"),
        ).fetchall()
    assert observations == [(0,), (1,)]


@pytest.mark.anyio
async def test_step_level_derivation_diagnosis_and_dag_topological_cascade_placement(temp_store):
    # 1) Test Step-level Scratchpad Bug Slicer
    await temp_store.upsert_notebook_entries(
        None,
        [
            {
                "origin_type": "external_import",
                "origin_ref": "calc-bank",
                "question_id": "q_int_2",
                "question": "计算定积分 ∫_0^2 2x dx",
                "question_type": "calculation",
                "options": {},
                "correct_answer": "4",
                "explanation": "令 u=x^2，当 x=2 时 u=4，积分值为 4。",
                "is_correct": False,
            }
        ],
    )
    entry = await temp_store.find_notebook_entry_by_origin("external_import", "calc-bank", "q_int_2")
    assert entry is not None

    step_diag = await cle.diagnose_derivation_steps(
        temp_store.db_path,
        entry=entry,
        steps_text="令 u = x^2, du = 2x dx\n原式 = ∫_0^2 du\n= 2 - 0 = 2",
        language="zh",
    )
    assert step_diag["broken_step_number"] >= 1
    assert step_diag["bug_tag"]
    assert step_diag["fix_guide"]

    # 2) Test DAG Topological Cascade Placement: passing 1 capstone KP cascade-exempts its 2 prerequisites!
    lstore = LearningStore()
    lstore.save(
        LearningProgress(
            book_id="linalg_dag",
            name="线性代数拓扑测试",
            modules=[
                LearningModule(
                    id="mod_orth",
                    name="特征值与正交对角化",
                    order=1,
                    knowledge_points=[
                        KnowledgePoint(
                            id="kp_1_transpose",
                            name="矩阵转置与对称定义",
                            type=KnowledgeType.MEMORY,
                            module_id="mod_orth",
                        ),
                        KnowledgePoint(
                            id="kp_2_eigen",
                            name="特征值与特征向量求解",
                            type=KnowledgeType.CONCEPT,
                            module_id="mod_orth",
                            prerequisite_ids=["kp_1_transpose"],
                        ),
                        KnowledgePoint(
                            id="kp_3_orth_diag",
                            name="实对称矩阵正交对角化",
                            type=KnowledgeType.PROCEDURE,
                            module_id="mod_orth",
                            prerequisite_ids=["kp_2_eigen"],
                        ),
                    ],
                )
            ],
        )
    )

    quiz = await cle.generate_mastery_placement(
        temp_store.db_path,
        path_id="linalg_dag",
        max_questions=1,
        language="zh",
    )
    assert len(quiz["questions"]) == 1
    anchor_q = quiz["questions"][0]
    assert anchor_q["kp_id"] == "kp_3_orth_diag"
    assert anchor_q["cascaded_count"] == 2
    assert quiz["potential_exempted_total"] == 3

    with sqlite3.connect(temp_store.db_path) as conn:
        stored = cle.json.loads(
            conn.execute(
                "SELECT items_json FROM practice_placement_sessions WHERE token = ?",
                (quiz["token"],),
            ).fetchone()[0]
        )
    correct_letter = stored[0]["correct_answer"]

    submitted = cle.submit_mastery_placement(
        temp_store.db_path,
        path_id="linalg_dag",
        token=quiz["token"],
        answers={anchor_q["item_id"]: correct_letter},
        language="zh",
    )
    assert submitted["direct_passed_count"] == 1
    assert submitted["cascaded_exempted_count"] == 2
    assert submitted["exempted_count"] == 3
    assert set(submitted["exempted_objective_ids"]) == {"kp_3_orth_diag", "kp_2_eigen", "kp_1_transpose"}


@pytest.mark.anyio
async def test_r60_smart_question_harvester_pdf_text_and_screenshot_commit(temp_store, monkeypatch):
    import base64

    from deeptutor.services.practice import question_harvester as qh

    async def no_vision_llm(**_kwargs):
        return []

    monkeypatch.setattr(qh, "_extract_via_llm", no_vision_llm)

    raw_exam_paper = (
        "[p.3]\n"
        "1. 设实对称矩阵满足 $A^T = A$，则不同特征值对应的特征向量满足什么关系？\n"
        "A. 必定线性相关\n"
        "B. 必定彼此正交\n"
        "C. 模长恒等于 1\n"
        "D. 行列式必为 0\n"
        "答案：B\n"
        "解析：实对称矩阵不同特征值的特征向量必正交。\n\n"
        "2. 计算极限 $\\lim_{x \\to 0} \\frac{\\sin 3x}{x}$ 的值。\n"
        "答案：3\n"
        "解析：利用等价无穷小 $\\sin 3x \\sim 3x$ 得 3。"
    )
    preview = await qh.harvest_questions_preview(
        temp_store.db_path,
        target="mistakes",
        raw_text=raw_exam_paper,
        filename="线代高数真题卷.pdf",
        language="zh",
    )
    assert preview["total"] == 2
    assert preview["items"][0]["question_type"] == "single_choice"
    assert preview["items"][0]["correct_answer"] == "B"
    assert "$A^T = A$" in preview["items"][0]["question"]
    assert preview["items"][0]["page_locator"] == 3
    assert preview["items"][1]["correct_answer"] == "3"

    committed = await qh.commit_harvested_questions(
        temp_store,
        token=preview["token"],
    )
    assert committed["imported_count"] == 2
    assert len(committed["entry_ids"]) == 2

    # An unreadable screenshot must never create a preview token or a card.
    tiny_png = base64.b64encode(b"\x89PNG\r\n\x1a\nfake").decode("ascii")
    img_preview = await qh.harvest_questions_preview(
        temp_store.db_path,
        target="mistakes",
        file_base64=f"data:image/png;base64,{tiny_png}",
        filename="错题拍图.png",
        mime_type="image/png",
        language="zh",
    )
    assert img_preview["total"] == 0
    assert img_preview["vision_required"] and not img_preview["token"]


@pytest.mark.anyio
async def test_r60_blind_solver_override_source_grounding_precision_mastery_and_auto_zpd(
    temp_store, monkeypatch
):
    from deeptutor.learning.models import TopicMetadata, TopicSource

    lstore = LearningStore()
    lstore.save(
        LearningProgress(
            book_id="calc_r60",
            name="微积分进阶",
            modules=[
                LearningModule(
                    id="m_calc",
                    name="积分与线性性质",
                    order=1,
                    knowledge_points=[
                        KnowledgePoint(
                            id="kp_subst",
                            name="换元积分上下限同步变换",
                            type=KnowledgeType.PROCEDURE,
                            module_id="m_calc",
                        ),
                        KnowledgePoint(
                            id="kp_lin_ind",
                            name="线性相关与极大无关组",
                            type=KnowledgeType.CONCEPT,
                            module_id="m_calc",
                        ),
                    ],
                )
            ],
        )
    )
    lstore.put_topic(
        TopicMetadata(path_id="calc_r60", title="微积分进阶"),
        [
            TopicSource(
                id="src_1",
                kind="book",
                label="同济高数第五章",
                excerpt="定理2：设 f(x) 连续，x=φ(t) 单调可导，换元时积分上下限必须从 [a,b] 变换为 [α,β]。",
            )
        ],
    )

    # 1) Verify generic 2-char "线性规划" does NOT false-match "线性相关与极大无关组"
    from deeptutor.services.cognition.objectives import record_practice_observation

    false_hits = record_practice_observation(
        temp_store.db_path,
        blindspot_tag="线性规划",
        question_text="单纯形法求解线性规划最优解",
        passed=False,
        source_id="lp_1",
    )
    assert "线性相关与极大无关组" not in false_hits

    # 2) Verify matching KP recalculates true mastery_levels + repetition_states + review_queue!
    record_practice_observation(
        temp_store.db_path,
        blindspot_tag="换元积分上下限同步变换",
        question_text="换元积分没换上下限",
        passed=False,
        source_id="sub_fail",
    )
    # In `auto` ZPD mode, touching an active blindspot automatically triggers `coach`, while unrelated stays `direct`!
    cle.set_pedagogy_mode("auto")
    assert (
        cle.resolve_effective_pedagogy_mode(
            temp_store.db_path,
            user_text="换元积分上下限为什么必须同步变？",
        )
        == "coach"
    )
    assert (
        cle.resolve_effective_pedagogy_mode(
            temp_store.db_path,
            user_text="换元积分上下限直接给完整推导",
        )
        == "direct"
    )
    assert (
        cle.resolve_effective_pedagogy_mode(
            temp_store.db_path,
            user_text="Python 字典推导式怎么写？",
        )
        == "direct"
    )

    record_practice_observation(
        temp_store.db_path,
        blindspot_tag="换元积分上下限同步变换",
        question_text="换元积分上下限同步变换通过",
        passed=True,
        source_id="sub_pass",
    )
    reloaded = lstore.load("calc_r60")
    assert reloaded is not None
    assert reloaded.mastery_levels.get("kp_subst", 0.0) > 0.0
    assert "kp_subst" in reloaded.repetition_states
    assert len(reloaded.review_queue) >= 1

    # 3) Verify Textbook Source Grounding in placement (`grounded_sources_count == 1`)
    placement = await cle.generate_mastery_placement(
        temp_store.db_path,
        path_id="calc_r60",
        max_questions=2,
        language="zh",
    )
    assert placement["grounded_sources_count"] == 1

    # 4) Verify Two-Stage Blind Solver overrides a hallucinated authoring `correct_index`!
    async def hallucinating_author(*_args, **_kwargs):
        return {
            "blindspot_tag": "定积分计算",
            "question": "计算定积分 $\\int_0^2 2x dx$ 的值：",
            "choices": ["2（错当上限未平方）", "0", "4", "8"],
            "correct_index": 0,  # Authoring pass hallucinated index 0 ("2")!
            "explanation": "原函数为 x^2，代入 2 得 4。",
        }

    async def accurate_blind_solver(*_args, **_kwargs):
        return {"solved_index": 2, "confident": True, "check_note": "x^2|_0^2 = 4 -> index 2"}

    monkeypatch.setattr(cle, "_call_llm_json", hallucinating_author)
    monkeypatch.setattr(cle, "_call_blind_solver_json", accurate_blind_solver)

    mc = await cle.generate_turn_micro_check(
        temp_store.db_path,
        user_prompt="定积分怎么算",
        assistant_answer="利用牛顿-莱布尼茨公式计算原函数差值。",
        mode="choice",
        language="zh",
    )
    assert mc["solver_verified"] is True
    with sqlite3.connect(temp_store.db_path) as conn:
        stored_letter = conn.execute(
            "SELECT correct_answer FROM practice_micro_checks WHERE check_id = ?",
            (mc["check_id"],),
        ).fetchone()[0]
    assert mc["options"][stored_letter] == "4"


@pytest.mark.anyio
async def test_r60_p2_highlight_to_card_sprint_grader_and_kaoyan_auto_plan(temp_store):
    # 1) PDF Highlight -> Active Recall Card
    card = await cle.convert_annotation_to_recall_card(
        temp_store,
        quote="拉格朗日中值定理成立的三个条件：闭区间 [a,b] 连续，开区间 (a,b) 可导",
        note="常考开区间不可导反例",
        material_id="mat_calc",
        material_title="高等数学上册",
        locator=132,
        language="zh",
    )
    assert card["entry_id"] > 0
    assert card["locator"] == 132

    # 2) Sprint Recall AI Grading + Mistake Auto-Ingestion
    sprint_res = await cle.grade_sprint_recall_answers(
        temp_store,
        plan_title="高数期末冲刺",
        topic_title="中值定理与导数应用",
        material_id="mat_calc",
        items=[
            {
                "prompt": "计算极限 lim_{x->0} sin(2x)/x",
                "expected_answer": "2",
                "user_answer": "2",
                "locator": 45,
            },
            {
                "prompt": "罗尔定理比拉格朗日中值定理多哪一个端点条件？",
                "expected_answer": "两端点函数值相等 f(a)=f(b)",
                "user_answer": "不知道",
                "locator": 130,
            },
        ],
        language="zh",
    )
    assert sprint_res["total"] == 2
    assert sprint_res["passed_count"] == 1
    assert sprint_res["missed_count"] == 1
    assert sprint_res["recommended_rating"] == "hard"
    assert len(sprint_res["mistake_entry_ids"]) == 1

    # 3) Kaoyan Radar-Driven Weekly Auto-Planner
    kaoyan_plan = cle.generate_smart_kaoyan_tasks(
        temp_store.db_path,
        subjects=[
            {"id": "math", "label": "考研数学一"},
            {"id": "english", "label": "考研英语一"},
        ],
        week_start="2026-11-16",
        language="zh",
    )
    assert len(kaoyan_plan["tasks"]) >= 1
    assert len(kaoyan_plan["blindspots_used"]) >= 1
    assert kaoyan_plan["tasks"][0]["due_date"].startswith("2026-11-")


@pytest.mark.anyio
async def test_r61_math_verifier_pdf_garble_remediation_ledger_and_course_bootstrap(
    transfer_model, temp_store, monkeypatch
):
    from deeptutor.services.practice import math_verifier as mv
    from deeptutor.services.practice import question_harvester as qh
    from deeptutor.services.practice.storage import PracticeStore

    # 1) Deterministic Simpson integral + two-sided limit verification & auto-correction!
    ans_int, ok_int, note_int = mv.verify_question_answer_deterministically(
        "计算定积分 $\\int_0^2 2x dx$ 的值",
        options=None,
        proposed_answer="2",  # Hallucinated wrong answer!
    )
    assert ok_int is True
    assert ans_int == "4"
    assert "4" in note_int

    ans_mcq, ok_mcq, _ = mv.verify_question_answer_deterministically(
        "求极限 $\\lim_{x \\to 0} \\frac{\\sin 3x}{x}$",
        options={"A": "0", "B": "1", "C": "3", "D": "6"},
        proposed_answer="A",  # Hallucinated wrong choice!
    )
    assert ok_mcq is True
    assert ans_mcq == "C"

    # 2) Harvester never fakes `verified_by_solver=True` on unkeyed subjective items,
    #    while deterministically verifying & correcting computable calculus items!
    async def mock_unkeyed_llm(**_kwargs):
        return [
            {
                "item_id": "hv_1",
                "question": "计算 $\\int_0^{\\pi} \\sin(x) dx$ 的值",
                "question_type": "fill_blank",
                "options": {},
                "correct_answer": "0",  # LLM hallucinated 0 instead of 2!
                "explanation": "原函数 -cos(x)",
                "tags": ["定积分"],
                "page_locator": 1,
                "verified_by_solver": False,
                "has_printed_answer": False,
            },
            {
                "item_id": "hv_2",
                "question": "简述操作系统进程调度的饥饿现象及预防策略。",
                "question_type": "short_answer",
                "options": {},
                "correct_answer": "老化算法提升等待进程优先级",
                "explanation": "动态优先级老化",
                "tags": ["操作系统"],
                "page_locator": 1,
                "verified_by_solver": False,
                "has_printed_answer": False,
            },
        ]

    monkeypatch.setattr(qh, "_extract_via_llm", mock_unkeyed_llm)
    prev = await qh.harvest_questions_preview(
        temp_store.db_path,
        target="mistakes",
        raw_text="模拟无答案试卷",
        language="zh",
    )
    assert prev["items"][0]["correct_answer"] == "2"
    assert prev["items"][0]["verified_by_solver"] is True
    assert prev["items"][1]["verified_by_solver"] is False

    # 3) PDF formula corruption detector + STEM accuracy guardrail
    assert mv.detect_pdf_formula_corruption("定理 1：设函数在闭区间连续且开区间可导，则必存在内点满足导数等于斜率。") is False
    assert mv.detect_pdf_formula_corruption("设函数 \ue001(x) 满足 \ufffd = 0") is True
    assert mv.detect_pdf_formula_corruption("x\n2\n+\ny\n2\n=\n1\n∫\n0\n1") is True
    assert "零幻觉验算护栏" in mv.build_stem_accuracy_guardrail("求矩阵特征值与行列式", "zh")
    assert mv.build_stem_accuracy_guardrail("今天天气怎么样", "zh") == ""

    # 4) 30s One-Stop Course Bootstrapper -> creates DAG Mastery Path + seeds 3 practice questions!
    boot = await cle.bootstrap_course_closed_loop(
        temp_store,
        course_title="高等数学期末突击",
        raw_text="",
        language="zh",
    )
    assert boot["path_id"].startswith("course_")
    assert boot["modules_count"] >= 2
    assert boot["objectives_count"] >= 4
    assert boot["seeded_questions_count"] >= 3

    # 5) 60s Targeted Micro-Remediation teaches why wrong WITHOUT marking PracticeEvidence as `revealed`!
    with sqlite3.connect(temp_store.db_path) as conn:
        first_eid = conn.execute("SELECT id FROM notebook_entries ORDER BY id DESC LIMIT 1").fetchone()[0]
    entry = await temp_store.get_notebook_entry(first_eid)
    assert entry is not None

    remed = await cle.generate_targeted_micro_remediation(
        temp_store.db_path,
        entry=entry,
        wrong_answer="B",
        language="zh",
    )
    assert remed["trap_hit"]
    assert remed["why_wrong"]
    assert remed["core_bridge"]
    ev = PracticeStore(temp_store.db_path).evidence(first_eid)
    assert ev["answer_revealed"] is False

    # 6) Deep Cognitive Habit Ledger & Score-Lift Attribution
    ch = await cle.create_transfer_challenge(
        temp_store.db_path,
        entry=entry,
        user_answer="B",
        was_correct=True,
        language="zh",
    )
    with sqlite3.connect(temp_store.db_path) as conn:
        right = conn.execute(
            "SELECT correct_answer FROM practice_transfer_challenges WHERE challenge_id = ?",
            (ch["challenge_id"],),
        ).fetchone()[0]
    cle.verify_transfer_challenge(
        temp_store.db_path,
        entry_id=first_eid,
        challenge_id=ch["challenge_id"],
        answer=right,
    )
    ledger = cle.get_cognitive_habit_ledger(temp_store.db_path, language="zh")
    assert ledger["total_transfer_tested"] >= 1
    assert ledger["first_pass_transfer_rate"] == 100
    assert "estimated_points_recovered" not in ledger
    assert "verified_mastered_count" in ledger
    assert "delayed_retention_samples" in ledger


def test_r62_sympy_rubric_handwritten_turn_capture_video_card_and_cheatsheet(
    temp_store: SQLiteSessionStore, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    import asyncio
    from unittest.mock import AsyncMock

    from deeptutor.services.practice.answers import check_answer
    from deeptutor.services.practice.math_verifier import check_symbolic_equivalence

    monkeypatch.setattr(cle, "_call_llm_json", AsyncMock(return_value=None))
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "data_r62"))

    # 1. SymPy algebraic equivalence + fill_blank enum fix + PrairieLearn +C constant-offset detection
    eq_ok, eq_reason = check_symbolic_equivalence(r"e^{x^2} \cdot 2x", r"2x e^{x^2}")
    assert eq_ok is True
    assert eq_reason in ("exact_symbolic", "numeric_equivalence")

    rad_ok, _ = check_symbolic_equivalence(r"\frac{\sqrt{2}}{2}", r"1/\sqrt{2}")
    assert rad_ok is True

    const_ok, const_reason = check_symbolic_equivalence(r"x^2", r"x^2 + C")
    assert const_ok is False
    assert const_reason == "constant_offset"

    fill_entry = {
        "question_type": "fill_blank",
        "options": {},
        "correct_answer": r"$2x e^{x^2}$",
    }
    assert check_answer(fill_entry, r"e^{x^2} * 2x") is True
    assert check_answer(fill_entry, r"x^2") is False

    # 2. Subjective Rubric + Constant-offset partial credit + Handwritten photo grading
    async def graded_entry(qid, **fields):
        await temp_store.ensure_notebook_session("r62_grade", "Calculus")
        await temp_store.upsert_notebook_entries(
            "r62_grade",
            [{"question_id": qid, **fields}],
        )
        saved = await temp_store.find_notebook_entry("r62_grade", qid)
        assert saved
        return {**fields, "id": saved["id"]}

    entry = asyncio.run(
        graded_entry(
            "constant",
            **{
                "question": r"求不定积分 $\int 2x\,dx$",
                "correct_answer": r"x^2 + C",
                "explanation": "原函数族必须包含任意常数 C。",
                "material_id": "",
            },
        )
    )
    partial_res = asyncio.run(
        cle.grade_subjective_submission(
            temp_store.db_path,
            entry=entry,
            user_answer="x^2",
            language="zh",
        )
    )
    assert partial_res["passed"] is False
    assert partial_res["grading_mode"] == "symbolic_partial"
    assert partial_res["score_earned"] == 6.0
    assert partial_res["error_category"] == "premise_misuse"

    # Mock multimodal vision LLM returning ProcessBench earliest broken step on handwritten photo
    monkeypatch.setattr(
        cle,
        "_call_llm_json",
        AsyncMock(
            return_value={
                "transcribed_steps": ["令 t = 2x", "原式 = \\int_0^1 e^t dt"],
                "rubric_items": [
                    {"criterion": "正确凑微分 dt = 2dx", "points": 5, "earned": 5, "hit": True, "comment": "微分凑项无误"},
                    {"criterion": "同步更换积分上下限 [0, 2]", "points": 5, "earned": 0, "hit": False, "comment": "沿用了原上限 1"},
                ],
                "earliest_error_step": 2,
                "earliest_error_text": "原式 = \\int_0^1 e^t dt",
                "error_category": "premise_misuse",
                "bug_tag": "换元上下限漏变",
                "feedback_summary": "第 2 步未将上限 x=1 同步替换为 t=2。",
            }
        ),
    )
    img_res = asyncio.run(
        cle.grade_subjective_submission(
            temp_store.db_path,
            entry=asyncio.run(
                graded_entry(
                    "limits",
                    question=r"求 $\int_0^1 2e^{2x}\,dx$",
                    correct_answer="e^2 - 1",
                    explanation="换元必换限",
                )
            ),
            image_base64="data:image/png;base64,iVBORw0KGgo=",
            language="zh",
        )
    )
    assert img_res["passed"] is False
    assert img_res["grading_mode"] == "multimodal_rubric"
    assert img_res["score_earned"] == 5.0
    assert img_res["earliest_error_step"] == 2
    assert len(img_res["transcribed_steps"]) == 2

    # 3. 1-Click Capture Chat Turn into Mistake Closed-Loop
    monkeypatch.setattr(cle, "_call_llm_json", AsyncMock(return_value=None))
    cap = asyncio.run(
        cle.capture_turn_as_mistake(
            temp_store,
            user_prompt="为什么实对称矩阵不同特征值对应的特征向量一定正交？",
            assistant_answer="利用 A^T = A 计算内积 (λ1 - λ2)(v1^T v2) = 0，因 λ1 != λ2 故 v1^T v2 = 0。",
            session_id="sess_r62",
            material_id="mat_la",
            material_title="线性代数",
            locator=118,
            language="zh",
        )
    )
    assert cap["entry_id"] > 0
    assert cap["practice_href"].startswith("/learning/practice?question=")

    # 4. Video Timestamp Mark -> Active Recall Card ([14:32] anchor!)
    vid_card = asyncio.run(
        cle.convert_annotation_to_recall_card(
            temp_store,
            quote="特征分解只适用于可对角化方阵，而奇异值分解 SVD 适用于任意 m×n 矩阵",
            note="SVD 与特征分解区别",
            material_id="vid_mit_1806",
            material_title="MIT 18.06 Linear Algebra",
            timestamp_seconds=872,
            source_kind="video",
            language="zh",
        )
    )
    assert vid_card["entry_id"] > 0
    assert vid_card["question_id"].startswith("vidcard:")
    # Timestamp assists review on the back, without cueing the answer.
    assert "14:32" not in vid_card["question"]
    stored = asyncio.run(
        temp_store.find_notebook_entry_by_origin(
            "document_analysis",
            "vid_mit_1806",
            vid_card["question_id"],
        )
    )
    assert stored["section_id"] == "ts:872"
    assert "14:32" in stored["explanation"]

    # 5. Bootstrap Course -> Physically ingests notes into ReadingStore & wires real material_id!
    boot = asyncio.run(
        cle.bootstrap_course_closed_loop(
            temp_store,
            course_title="概率论与数理统计",
            raw_text="第一章 随机事件与条件概率：贝叶斯公式要求完备事件组互斥且和为样本空间。\n第二章 随机变量及其分布：连续型随机变量单点概率恒为零。\n第三章 大数定律与中心极限定理。",
            language="zh",
        )
    )
    assert boot["material_id"] != ""
    assert boot["reading_href"].startswith("/learning/reading/")

    # 6. Personalized 1-Page Pre-Exam Pitfall & Formula Cheat-Sheet
    sheet = asyncio.run(cle.generate_exam_cheatsheet(temp_store.db_path, language="zh"))
    assert "考前 1 页防坑" in sheet["markdown"]
    assert sheet["stubborn_count"] >= 1
    assert sheet["habits_count"] >= 1


@pytest.mark.anyio
@pytest.mark.parametrize("model_result", [None, {"rubric_items": [{"criterion": "Accuracy", "points": 10, "earned": "NaN"}]}])
async def test_unavailable_rubric_never_records_an_inferred_verdict(temp_store, monkeypatch, model_result):
    from unittest.mock import AsyncMock

    monkeypatch.setattr(cle, "_call_llm_json", AsyncMock(return_value=model_result))
    with pytest.raises(cle.RubricUnavailableError):
        await cle.grade_subjective_submission(
            temp_store.db_path,
            entry={"id": 77, "question": "Explain the condition", "correct_answer": "The events are independent"},
            user_answer="The events are not independent",
        )
    with sqlite3.connect(temp_store.db_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM practice_grade_tokens").fetchone()[0] == 0


def test_r63_grade_token_evidence_fsrs_interleaving_and_reading_brief(temp_store, tmp_path, monkeypatch):
    """Round 63 P0/P1/P2: server-signed grade_token, FSRS-DSR + concept interleaving, Orbit active reading brief."""
    import asyncio
    from unittest.mock import AsyncMock

    from deeptutor.services.practice.scheduler import (
        DAY,
        compute_card_retrievability,
        compute_retrievability,
        enrich_state_with_fsrs,
        schedule,
    )
    from deeptutor.services.practice.storage import PracticeStore, initialize_practice

    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "data_r63"))
    repo = PracticeStore(temp_store.db_path)

    # 1. P0 Leak 2: Server-signed grade_token bridges handwritten/rubric passes into PracticeEvidence!
    asyncio.run(temp_store.ensure_notebook_session("r63_sess", "R63 Session"))
    asyncio.run(
        temp_store.upsert_notebook_entries(
            "r63_sess",
            [
                {
                    "question_id": "r63_handwritten_1",
                    "question": r"证明：实对称矩阵不同特征值对应的特征向量正交。",
                    "question_type": "short_answer",
                    "options": {},
                    "correct_answer": r"利用 $A^T = A$ 与内积对称性得出 $(\lambda_1-\lambda_2)v_1^T v_2 = 0$",
                    "explanation": "因特征值不等故内积为零。",
                    "is_correct": False,
                    "knowledge_point_id": "实对称矩阵正交性",
                }
            ],
        )
    )
    hw_entry = asyncio.run(temp_store.find_notebook_entry("r63_sess", "r63_handwritten_1"))
    assert hw_entry is not None

    monkeypatch.setattr(
        cle,
        "_call_llm_json",
        AsyncMock(
            return_value={
                "transcribed_steps": [
                    "设 A v1 = λ1 v1, A v2 = λ2 v2",
                    "由 A^T = A 得 (λ1 - λ2)(v1^T v2) = 0",
                    "因 λ1 ≠ λ2，故 v1^T v2 = 0，正交得证",
                ],
                "rubric_items": [
                    {"criterion": "利用实对称性 A^T=A", "points": 5, "earned": 5, "hit": True, "comment": "严谨"},
                    {"criterion": "推出内积为零", "points": 5, "earned": 5, "hit": True, "comment": "完整"},
                ],
                "earliest_error_step": None,
                "earliest_error_text": "",
                "error_category": "complete",
                "bug_tag": "",
                "feedback_summary": "手写证明步骤完整严谨！",
            }
        ),
    )
    graded = asyncio.run(
        cle.grade_subjective_submission(
            temp_store.db_path,
            entry=hw_entry,
            user_answer="",
            image_base64="data:image/png;base64,iVBORw0KGgo=",
            language="zh",
        )
    )
    assert graded["passed"] is True
    assert graded["grade_token"].startswith("gt_")

    st = repo.state(hw_entry["id"])
    saved = repo.review(
        hw_entry["id"],
        "r63_handwritten_review_01",
        st["version"],
        "good",
        "",
        grade_token=graded["grade_token"],
    )
    assert saved["correct"] is True
    assert saved["grading_mode"] == "multimodal_rubric"
    assert saved["rubric_score_ratio"] == 1.0

    replayed = repo.review(
        hw_entry["id"], "r63_handwritten_review_01", st["version"], "good", "",
        grade_token=graded["grade_token"],
    )
    assert replayed == saved

    ev = repo.evidence(hw_entry["id"])
    # Round 66 Q1: First-time LLM/multimodal rubric pass is pending confirmation until delayed re-check
    assert ev["state"] == "pending"
    assert ev["correct"] is True
    with repo.connect() as conn:
        evt_row = conn.execute(
            "SELECT answer FROM practice_review_events WHERE request_id=?",
            ("r63_handwritten_review_01",),
        ).fetchone()
    assert "A^T = A" in evt_row["answer"]

    # A typed grade is bound to the learner's text, even when the model
    # reformats it for display alongside the rubric.
    typed_answer = "内积的对称性与不同特征值推出内积为零。"
    typed_grade = asyncio.run(cle.grade_subjective_submission(
        temp_store.db_path, entry=hw_entry, user_answer=typed_answer,
    ))
    typed_state = repo.state(hw_entry["id"])
    with pytest.raises(ValueError, match="answer changed after grading"):
        repo.review(
            hw_entry["id"], "r63_edited_answer", typed_state["version"], "good",
            typed_answer + "（修改）", grade_token=typed_grade["grade_token"],
        )
    assert repo.state(hw_entry["id"]) == typed_state
    typed_saved = repo.review(
        hw_entry["id"], "r63_original_answer", typed_state["version"], "good",
        typed_answer, grade_token=typed_grade["grade_token"],
    )
    assert typed_saved["correct"] is True

    # Also verify a failed grade_token cannot be forged as "good"!
    monkeypatch.setattr(cle, "_call_llm_json", AsyncMock(return_value=None))
    fail_entry = {
        "id": hw_entry["id"],
        "question": r"求 $\int 2x\,dx$",
        "correct_answer": "x^2 + C",
        "explanation": "需加常数 C",
        "material_id": "",
    }
    fail_graded = asyncio.run(
        cle.grade_subjective_submission(
            temp_store.db_path,
            entry=fail_entry,
            user_answer="x^2",
            language="zh",
        )
    )
    assert fail_graded["passed"] is False
    st2 = repo.state(hw_entry["id"])
    with pytest.raises(ValueError, match="grade is no longer current"):
        repo.review(
            hw_entry["id"],
            "r63_forge_attempt_0001",
            st2["version"],
            "good",
            "x^2",
            grade_token=fail_graded["grade_token"],
        )
    assert repo.state(hw_entry["id"]) == st2

    # 2. P1: FSRS-DSR power-law retrievability, overdue recall bonus, Ease Hell escape
    assert compute_retrievability(10.0, 10.0) == pytest.approx(0.9, abs=1e-3)
    assert compute_retrievability(0.0, 5.0) == 1.0
    now = 1_750_000_000.0
    s_base = {"interval_days": 4.0, "ease": 2.0, "streak": 1, "lapses": 0, "review_count": 2, "last_review_at": now - 4 * DAY, "version": 2}
    on_time = schedule(s_base, "good", now)
    s_overdue = {**s_base, "last_review_at": now - 16 * DAY}
    overdue = schedule(s_overdue, "good", now)
    assert overdue["interval_days"] > on_time["interval_days"]

    ease_hell = {"interval_days": 3.0, "ease": 1.3, "streak": 0, "lapses": 4, "review_count": 5, "last_review_at": now - 3 * DAY, "version": 5}
    escaped = schedule(ease_hell, "good", now)
    assert escaped["ease"] > 1.3
    enriched = enrich_state_with_fsrs(s_overdue, now)
    assert 0.5 < enriched["retrievability"] < 0.9
    assert enriched["schedule_reason"] == "rescue_cliff"

    # 3. P1: Descending Retrievability + Greedy Concept Interleaving in PracticeStore.queue()
    q_items = [
        {"question_id": "q_dead", "question": "Dead backlog", "question_type": "single_choice", "options": {"A": "1", "B": "2"}, "correct_answer": "A", "is_correct": False, "knowledge_point_id": "微积分"},
        {"question_id": "q_cliff_a1", "question": "Cliff A1", "question_type": "single_choice", "options": {"A": "1", "B": "2"}, "correct_answer": "A", "is_correct": False, "knowledge_point_id": "线性代数"},
        {"question_id": "q_cliff_a2", "question": "Cliff A2", "question_type": "single_choice", "options": {"A": "1", "B": "2"}, "correct_answer": "A", "is_correct": False, "knowledge_point_id": "线性代数"},
        {"question_id": "q_cliff_b1", "question": "Cliff B1", "question_type": "single_choice", "options": {"A": "1", "B": "2"}, "correct_answer": "A", "is_correct": False, "knowledge_point_id": "概率论"},
    ]
    asyncio.run(temp_store.upsert_notebook_entries("r63_sess", q_items))
    ids = {
        item["question_id"]: asyncio.run(temp_store.find_notebook_entry("r63_sess", item["question_id"]))["id"]
        for item in q_items
    }
    with repo.connect() as conn:
        initialize_practice(conn)
        # Mark hw_entry far in the future so it is not due
        conn.execute("UPDATE practice_review_state SET due_at=? WHERE entry_id=?", (now + 30 * DAY, hw_entry["id"]))
        # q_dead: deeply decayed (interval=1d, elapsed=60d -> R ≈ 0.25)
        conn.execute(
            "UPDATE practice_review_state SET due_at=?, interval_days=1.0, review_count=2, last_review_at=? WHERE entry_id=?",
            (now - 59 * DAY, now - 60 * DAY, ids["q_dead"]),
        )
        # q_cliff_a1 & q_cliff_a2: high salvageability (interval=5d, elapsed=6d -> R ≈ 0.88), SAME topic
        conn.execute(
            "UPDATE practice_review_state SET due_at=?, interval_days=5.0, review_count=2, last_review_at=? WHERE entry_id=?",
            (now - 1.0 * DAY, now - 6.0 * DAY, ids["q_cliff_a1"]),
        )
        conn.execute(
            "UPDATE practice_review_state SET due_at=?, interval_days=5.0, review_count=2, last_review_at=? WHERE entry_id=?",
            (now - 0.9 * DAY, now - 6.1 * DAY, ids["q_cliff_a2"]),
        )
        # q_cliff_b1: slightly lower R (interval=5d, elapsed=8d -> R ≈ 0.85), DIFFERENT topic
        conn.execute(
            "UPDATE practice_review_state SET due_at=?, interval_days=5.0, review_count=2, last_review_at=? WHERE entry_id=?",
            (now - 3.0 * DAY, now - 8.0 * DAY, ids["q_cliff_b1"]),
        )
    ordered = repo.queue("UTC", now=now)
    assert ordered[0] == ids["q_cliff_a1"]
    # Interleaving must place q_cliff_b1 (概率论) between q_cliff_a1 & q_cliff_a2 (线性代数)!
    assert ordered[1] == ids["q_cliff_b1"]
    assert ordered[2] == ids["q_cliff_a2"]
    # Deep backlog q_dead goes last!
    assert ordered[-1] == ids["q_dead"]

    ov = repo.overview("UTC", now=now)
    assert 0.5 < ov["avg_retrievability"] < 0.95
    assert ov["projected_retrievability"] >= ov["avg_retrievability"]

    # 4. P2: Orbit-inspired Active Reading Synthesis & Embedded Mastery Gate
    monkeypatch.setattr(
        cle,
        "_load_reading_excerpt_with_vision",
        lambda mid, loc, max_chars=2400: (
            "拉格朗日中值定理：若函数 f(x) 在闭区间 [a,b] 上连续，在开区间 (a,b) 内可导，则至少存在一点 ξ∈(a,b) 使得 f'(ξ) = (f(b)-f(a))/(b-a)。\n注意端点连续性与开区间可导缺一不可，例如 f(x)=|x| 在 [-1,1] 上于 x=0 不可导。",
            "",
            False,
        ),
    )
    brief = asyncio.run(
        cle.generate_reading_active_brief(
            temp_store.db_path,
            material_id="mat_calc_01",
            locator=12,
            language="zh",
        )
    )
    assert brief["material_id"] == "mat_calc_01"
    assert brief["locator"] == 12
    assert len(brief["skeleton"]) == 3
    assert brief["core_formula_and_boundary"]
    assert brief["killer_counterexample"]
    gq = brief["gate_question"]
    assert gq["question_mode"] == "cloze"
    assert gq["options"] == {}
    assert gq["expected_answer"]
    assert gq["correct_answer"] == gq["expected_answer"]
    # Reading guide (skeleton + core formula) prioritizes comprehension without `[待下方默写]` blanks
    assert "[待下方默写]" not in brief["core_formula_and_boundary"]
    assert all("[待下方默写]" not in s for s in brief["skeleton"])


def test_r64_unified_fsrs_cbm_fire_bitemporal_and_islands(temp_store, tmp_path, monkeypatch):
    """Round 64: Unified FSRS-5 + Exam Deadline + CBM + FIRe + Bi-Temporal + 3 Islands + Honest Cloze."""
    import asyncio
    from datetime import datetime, timedelta, timezone
    import time

    from deeptutor.services.memory import paths as mem_paths
    from deeptutor.services.memory import temporal_cognition as tc
    from deeptutor.services.practice.scheduler import (
        DAY,
        load_study_target,
        save_study_target,
        schedule,
    )
    from deeptutor.services.practice.storage import PracticeStore, initialize_practice

    # Isolate bi-temporal memory storage inside tmp_path
    mem_dir = tmp_path / "memory"
    mem_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(mem_paths, "memory_root", lambda: mem_dir)

    from deeptutor.services.cognition.identity import scope_keys
    from deeptutor.services.cognition.memory_claims import MemoryScope

    user, workspace = scope_keys(None, None)
    monkeypatch.setattr(
        MemoryScope,
        "current",
        classmethod(lambda cls: cls(user, workspace, temp_store.db_path, None)),
    )

    now = time.time()

    # 1. P0.2: Exam-deadline hard cutoff & retention rescaling
    near_exam = (datetime.now(timezone.utc).date() + timedelta(days=7)).isoformat()
    saved_target = save_study_target(exam_date=near_exam, daily_budget=15, timezone="UTC")
    assert saved_target["exam_date"] == near_exam
    assert saved_target["days_to_exam"] == 7
    assert saved_target["daily_budget"] == 15
    assert saved_target["desired_retention"] == 0.90  # D-21 workload cap

    uncapped = schedule(
        {"interval_days": 12.0, "ease": 2.6, "streak": 3, "lapses": 0, "review_count": 3, "last_review_at": now - 12 * DAY, "version": 3, "is_mistake": 1},
        "good",
        now,
    )
    capped = schedule(
        {"interval_days": 12.0, "ease": 2.6, "streak": 3, "lapses": 0, "review_count": 3, "last_review_at": now - 12 * DAY, "version": 3, "is_mistake": 1},
        "good",
        now,
        days_to_exam=7,
    )
    assert uncapped["interval_days"] > 12.0
    assert capped["exam_capped"] is True
    assert capped["interval_days"] <= 6.0

    # Clear exam cap for general FIRe / CBM spacing assertions
    save_study_target(exam_date="", daily_budget=20, timezone="UTC")
    assert load_study_target("UTC")["exam_date"] is None

    # 2. P1.1 + P1.2 + P0.1: Seed Mastery DAG (prereq -> advanced) + Practice cards
    lstore = LearningStore()
    lstore.save(
        LearningProgress(
            book_id="calc_dag_r64",
            name="微积分先修图谱",
            modules=[
                LearningModule(
                    id="m_int",
                    name="积分学",
                    order=1,
                    knowledge_points=[
                        KnowledgePoint(
                            id="kp_antideriv",
                            name="常见原函数与凑微分",
                            type=KnowledgeType.CONCEPT,
                            module_id="m_int",
                            prerequisite_ids=[],
                        ),
                        KnowledgePoint(
                            id="kp_ibp",
                            name="分部积分法",
                            type=KnowledgeType.PROCEDURE,
                            module_id="m_int",
                            prerequisite_ids=["kp_antideriv"],
                        ),
                    ],
                )
            ],
            mastery_levels={"kp_antideriv": 0.25, "kp_ibp": 0.2},
        )
    )

    repo = PracticeStore(temp_store.db_path)

    async def seed_r64():
        await temp_store.ensure_notebook_session("sess_r64", "R64")
        await temp_store.upsert_notebook_entries(
            "sess_r64",
            [
                {
                    "question_id": "r64_prereq",
                    "question": "求 ∫ cos(x) dx 的原函数",
                    "question_type": "single_choice",
                    "options": {"A": "sin(x)+C", "B": "-sin(x)+C", "C": "cos(x)+C", "D": "-cos(x)+C"},
                    "correct_answer": "A",
                    "is_correct": True,
                    "knowledge_point_id": "kp_antideriv",
                },
                {
                    "question_id": "r64_adv",
                    "question": "计算定积分 ∫ x e^x dx 的导数与分部积分",
                    "question_type": "single_choice",
                    "options": {"A": "(x-1)e^x+C", "B": "xe^x+C", "C": "(x+1)e^x+C", "D": "e^x+C"},
                    "correct_answer": "A",
                    "is_correct": False,
                    "knowledge_point_id": "kp_ibp",
                },
            ],
        )
        e_pre = await temp_store.find_notebook_entry("sess_r64", "r64_prereq")
        e_adv = await temp_store.find_notebook_entry("sess_r64", "r64_adv")
        return e_pre, e_adv

    e_pre, e_adv = asyncio.run(seed_r64())
    with sqlite3.connect(temp_store.db_path) as conn:
        initialize_practice(conn)
        conn.execute(
            """INSERT OR REPLACE INTO practice_review_state
            (entry_id, is_mistake, first_wrong_at, due_at, interval_days, ease, streak, lapses, review_count, last_review_at, version)
            VALUES (?, 0, ?, ?, 2.0, 2.5, 1, 0, 1, ?, 1)""",
            (e_pre["id"], now - 2 * DAY, now, now - 2 * DAY),
        )
        conn.execute(
            """INSERT OR REPLACE INTO practice_review_state
            (entry_id, is_mistake, first_wrong_at, due_at, interval_days, ease, streak, lapses, review_count, last_review_at, version)
            VALUES (?, 1, ?, ?, 1.0, 2.3, 0, 2, 2, ?, 1)""",
            (e_adv["id"], now - DAY, now, now - DAY),
        )
        conn.commit()

    # 2a. CBM High-Confidence Wrong -> Hypercorrection Trap + Bi-Temporal Misconception Write
    out_trap = repo.review(
        e_adv["id"],
        "r64_req_hyper_00001",
        1,
        "again",
        "B",
        now=now,
        confidence="certain",
    )
    assert out_trap["cbm_quadrant"] == "hypercorrection_trap"
    assert out_trap["hypercorrection_alert"] is True

    # 2b. P1.2 Root-Cause Backtracking + P2.1 InteractiveMathLab inside Micro-Remediation
    remed = asyncio.run(
        cle.generate_targeted_micro_remediation(
            temp_store.db_path,
            entry=e_adv,
            wrong_answer="B",
            language="zh",
        )
    )
    assert remed["prerequisite_root_cause"] is not None
    assert remed["prerequisite_root_cause"]["prereq_kp_id"] == "kp_antideriv"
    assert remed["math_lab"] is not None
    assert "view" in remed["math_lab"] and remed["math_lab"]["functions"]

    # 2c. CBM Lucky Guess Intercept: guess + good -> clamped <= 1.0 day & mastered=False
    out_guess = repo.review(
        e_adv["id"],
        "r64_req_guess_00002",
        out_trap["version"],
        "good",
        "A",
        now=now + 60,
        confidence="guess",
    )
    assert out_guess["cbm_quadrant"] == "lucky_guess"
    assert out_guess["lucky_guess_intercepted"] is True
    assert out_guess["lucky_guess_clamped"] is True
    assert out_guess["interval_days"] <= 1.0
    assert out_guess["mastered"] is False

    # 2d. Genuine Independent Mastery -> FIRe propagates implicit credit downward to e_pre!
    from deeptutor.services.practice.experiments import update_experiment_config

    update_experiment_config("exp_fire_credit", override="treatment")
    pre_before = repo.state(e_pre["id"])
    out_master = repo.review(
        e_adv["id"],
        "r64_req_master_0003",
        out_guess["version"],
        "good",
        "A",
        now=now + DAY,
        confidence="certain",
    )
    assert out_master["mastered"] is True
    assert out_master["fire_credited_count"] >= 1
    assert "常见原函数与凑微分" in out_master["fire_credited_labels"]
    pre_after = repo.state(e_pre["id"])
    assert pre_after["due_at"] > pre_before["due_at"]
    assert pre_after["last_review_at"] == pre_before["last_review_at"]
    assert pre_after["interval_days"] == pre_before["interval_days"]

    # 2e. Analytics reports Brier Score & CBM counts
    an = repo.analytics("UTC", days=30, now=now + DAY + 10)
    cal = an["calibration"]
    assert cal["samples"] == 3
    assert cal["hypercorrection_traps"] == 1
    assert cal["lucky_guesses_intercepted"] == 1
    assert 0.0 <= cal["brier_score"] <= 1.0
    assert 0.0 <= cal["calibration_accuracy_pct"] <= 100.0

    # 2f. P0.1 Bi-Temporal Graph recorded misconception -> fragile -> mastered & surfaces in Blindspot Radar
    edges = tc.load_temporal_edges()
    states_seen = [
        e.epistemic_state
        for e in edges
        if ("kp_ibp" in e.concept_label or "分部积分" in e.concept_label)
    ]
    assert states_seen == [
        "fragile"
    ]  # Three reviews leave mastery and sustained-lapse thresholds unmet.
    radar_txt = cle.build_learner_blindspot_radar(
        temp_store.db_path,
        user_text="分部积分法",
        language="zh",
    )
    assert "分部积分法" in radar_txt and "当前理解薄弱" in radar_txt

    # 3. P2.1 ScholarPhi Symbols + P2.2 Honest Extractive Cloze Fallback in Reading Brief
    monkeypatch.setattr(
        cle,
        "load_page_symbol_definitions",
        lambda mid, loc, excerpt="", limit=6: [
            {
                "symbol": "ξ",
                "kind": "symbol",
                "definition": "中值定理区间内部存在点",
                "first_locator": 4,
                "cross_page": True,
            }
        ],
    )
    monkeypatch.setattr(
        cle,
        "_load_reading_excerpt_with_vision",
        lambda mid, loc, max_chars=2400: (
            "拉格朗日中值定理要求函数 $f(x)$ 在闭区间 $[a,b]$ 上连续且在开区间 $(a,b)$ 内可导。",
            "",
            False,
        ),
    )
    brief = asyncio.run(
        cle.generate_reading_active_brief(
            temp_store.db_path,
            material_id="mat_r64",
            locator=18,
            language="zh",
        )
    )
    assert brief["is_offline_fallback"] is True
    assert brief["extractive_cloze"] is not None
    assert "____" in brief["extractive_cloze"]["prompt"]
    assert len(brief["page_symbols"]) == 1 and brief["page_symbols"][0]["symbol"] == "ξ"

    # 4. P2.1 VideoSlideFilmstrip -> Active Micro-Check into FSRS
    import deeptutor.multi_user.learning_access as la

    monkeypatch.setattr(la, "assert_learning_material", lambda *a, **kw: None)
    slide_mc = asyncio.run(
        cle.generate_video_slide_micro_check(
            temp_store.db_path,
            material_id="vid_r64",
            keyframe_id="kf_01",
            timestamp=125.0,
            time_label="02:05",
            caption="定理：若矩阵 $A$ 为实对称矩阵，则不同特征值对应的特征向量必相互正交。",
            language="zh",
        )
    )
    assert slide_mc["check_id"].startswith("mc_slide_")
    assert slide_mc["is_offline_fallback"] is True
    assert slide_mc["question_mode"] == "generative"
    assert slide_mc["options"] == {}
    assert slide_mc["expected_answer"]
    assert slide_mc["time_label"] == "02:05"


@pytest.mark.parametrize("review_prerequisite_after_credit", [False, True])
def test_r65_p01_evidence_deinflation_and_clean_fire(
    temp_store: SQLiteSessionStore,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    review_prerequisite_after_credit: bool,
):
    """Round 65 P0.1: Verify self-report never inflates mastery/FIRe/CBM,
    FIRe requires exact KC id (no substring false positives), never mutates
    last_review_at/interval_days, logs audit rows, and enforces a 1/day cap.
    """
    import asyncio

    from deeptutor.learning.models import (
        KnowledgePoint,
        KnowledgeType,
        LearningModule,
        LearningProgress,
    )
    from deeptutor.learning.storage import LearningStore
    from deeptutor.services.practice.scheduler import DAY
    from deeptutor.services.practice.storage import PracticeStore, initialize_practice

    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "data_r65_p01"))
    from deeptutor.services.practice.experiments import update_experiment_config

    update_experiment_config("exp_fire_credit", override="treatment")
    lstore = LearningStore()
    lstore.save(
        LearningProgress(
            book_id="path_p01",
            name="高数 P0.1",
            modules=[
                LearningModule(
                    id="m1",
                    name="极限模块",
                    order=1,
                    knowledge_points=[
                        KnowledgePoint(
                            id="kp_p01_base",
                            name="极限定义",
                            type=KnowledgeType.CONCEPT,
                            module_id="m1",
                            prerequisite_ids=[],
                        ),
                        KnowledgePoint(
                            id="kp_p01_adv",
                            name="洛必达法则应用",
                            type=KnowledgeType.PROCEDURE,
                            module_id="m1",
                            prerequisite_ids=["kp_p01_base"],
                        ),
                    ],
                )
            ],
            mastery_levels={"kp_p01_base": 0.45, "kp_p01_adv": 0.30},
        )
    )

    repo = PracticeStore(temp_store.db_path)
    now = 1_760_000_000.0

    async def seed_p01():
        await temp_store.ensure_notebook_session("sess_p01", "P0.1")
        await temp_store.upsert_notebook_entries(
            "sess_p01",
            [
                {
                    "question_id": "p01_base",
                    "question": "写出 $\\lim_{x\\to 0}\\frac{\\sin x}{x}$ 的值",
                    "correct_answer": "A",
                    "question_type": "single_choice",
                    "options": {"A": "1", "B": "0", "C": "∞", "D": "-1"},
                    "knowledge_point_id": "kp_p01_base",
                },
                {
                    "question_id": "p01_decoy",
                    "question": "干扰卡：极限定义拓展变体",
                    "correct_answer": "A",
                    "question_type": "single_choice",
                    "options": {"A": "1", "B": "2", "C": "3", "D": "4"},
                    "knowledge_point_id": "kp_p01_base_unrelated_suffix",
                },
                {
                    "question_id": "p01_adv1",
                    "question": "用洛必达法则求 $\\lim_{x\\to 0}\\frac{e^x-1}{x}$",
                    "correct_answer": "A",
                    "question_type": "single_choice",
                    "options": {"A": "1", "B": "0", "C": "e", "D": "-1"},
                    "knowledge_point_id": "kp_p01_adv",
                },
                {
                    "question_id": "p01_adv2",
                    "question": "用洛必达法则求 $\\lim_{x\\to 0}\\frac{\\ln(1+x)}{x}$",
                    "correct_answer": "A",
                    "question_type": "single_choice",
                    "options": {"A": "1", "B": "0", "C": "e", "D": "2"},
                    "knowledge_point_id": "kp_p01_adv",
                },
            ],
        )
        return (
            await temp_store.find_notebook_entry("sess_p01", "p01_base"),
            await temp_store.find_notebook_entry("sess_p01", "p01_decoy"),
            await temp_store.find_notebook_entry("sess_p01", "p01_adv1"),
            await temp_store.find_notebook_entry("sess_p01", "p01_adv2"),
        )

    e_base, e_decoy, e_adv1, e_adv2 = asyncio.run(seed_p01())
    with sqlite3.connect(temp_store.db_path) as conn:
        initialize_practice(conn)
        for eid in (e_base["id"], e_decoy["id"]):
            conn.execute(
                """INSERT OR REPLACE INTO practice_review_state
                (entry_id, is_mistake, first_wrong_at, due_at, interval_days, ease, streak, lapses, review_count, last_review_at, version)
                VALUES (?, 0, ?, ?, 5.0, 2.5, 2, 0, 2, ?, 1)""",
                (eid, now - 10 * DAY, now + 1 * DAY, now - 4 * DAY),
            )
        conn.commit()

    # 1. Pre-answer "Skip & mark familiar" (`self_report=True`) must NEVER:
    #    - count as independent mastery,
    #    - trigger FIRe credit,
    #    - enter CBM calibration stats,
    #    - exceed 4-day spot-check interval cap.
    base_before = repo.state(e_base["id"])
    skip_out = repo.review(
        e_adv1["id"],
        "p01_skip_familiar_001",
        0,
        "good",
        "",
        now=now,
        self_report=True,
        confidence="certain",
    )
    assert skip_out["familiar_skip"] is True
    assert skip_out["mastered"] is False
    assert skip_out["interval_days"] <= 4.0
    assert skip_out["streak"] == 0
    assert "fire_credited_count" not in skip_out
    assert "confidence" not in skip_out
    assert repo.evidence(e_adv1["id"])["state"] == "self_marked"
    assert repo.evidence_summary()["counts"]["independent"] == 0
    assert repo.state(e_base["id"])["due_at"] == base_before["due_at"]
    an_after_skip = repo.analytics("UTC", days=30, now=now + 60)
    assert an_after_skip["calibration"]["samples"] == 0

    # 2. Machine-verified independent mastery on e_adv1 triggers FIRe ONLY on exact KC id
    #    (`e_base`), NOT on substring decoy (`e_decoy`), preserves `last_review_at` and
    #    `interval_days`, and writes an audit row to `practice_implicit_credit_events`.
    decoy_before = repo.state(e_decoy["id"])
    ok1 = repo.review(
        e_adv1["id"],
        "p01_real_master_0001",
        skip_out["version"],
        "good",
        "A",
        now=now + 100,
        confidence="certain",
    )
    assert ok1["mastered"] is True
    assert ok1["fire_credited_count"] == 1
    assert ok1["fire_credited_labels"] == ["极限定义"]
    base_after_1 = repo.state(e_base["id"])
    decoy_after_1 = repo.state(e_decoy["id"])
    assert base_after_1["due_at"] > base_before["due_at"]
    assert base_after_1["last_review_at"] == base_before["last_review_at"]
    assert base_after_1["interval_days"] == base_before["interval_days"]
    assert decoy_after_1["due_at"] == decoy_before["due_at"]
    with sqlite3.connect(temp_store.db_path) as conn:
        audit_rows = conn.execute(
            "SELECT source_entry_id, target_entry_id, prereq_kp_id FROM practice_implicit_credit_events"
        ).fetchall()
    assert len(audit_rows) == 1
    assert audit_rows[0] == (e_adv1["id"], e_base["id"], "kp_p01_base")

    # 3. Same-day daily cap: solving a second advanced card on the same day must NOT
    #    double-credit `e_base`!
    ok2 = repo.review(
        e_adv2["id"],
        "p01_real_master_0002",
        0,
        "good",
        "A",
        now=now + 200,
        confidence="certain",
    )
    assert ok2["mastered"] is True
    assert "fire_credited_count" not in ok2
    assert repo.state(e_base["id"])["due_at"] == base_after_1["due_at"]

    if review_prerequisite_after_credit:
        repo.review(
            e_base["id"], "p01_prerequisite_review", base_after_1["version"], "good", "A",
            now=now + 210, confidence="certain",
        )
    base_before_undo = repo.state(e_base["id"])
    undone = repo.undo(e_adv1["id"], "p01_real_master_0001", now=now + 220)
    assert undone["undone"] is True
    base_after_undo = repo.state(e_base["id"])
    if review_prerequisite_after_credit:
        assert base_after_undo == base_before_undo
    else:
        assert base_after_undo["due_at"] == base_before["due_at"]
        assert base_after_undo["version"] > base_after_1["version"]

    # A revoked credit does not use up the daily cap, and replaying the undo
    # after a new credit must not undo, or revoke, that newer credit.
    # When the prerequisite was just explicitly reviewed (`now + 210`), FIRe's
    # high-R zombie guard (`r_now > 0.996`) suppresses credit 20s later; 0.5d
    # later is still inside the 24h daily-cap window while allowing fresh credit.
    ok3_now = now + (0.5 * DAY if review_prerequisite_after_credit else 230)
    ok3 = repo.review(
        e_adv2["id"], "p01_real_master_0003", ok2["version"], "good", "A",
        now=ok3_now, confidence="certain",
    )
    assert ok3["fire_credited_count"] == 1
    base_after_3 = repo.state(e_base["id"])
    assert repo.undo(e_adv1["id"], "p01_real_master_0001", now=ok3_now + 10)["already_undone"] is True
    assert repo.state(e_base["id"]) == base_after_3
    with sqlite3.connect(temp_store.db_path) as conn:
        credit_history = conn.execute(
            "SELECT source_request_id, revoked_at FROM practice_implicit_credit_events ORDER BY id"
        ).fetchall()
    assert credit_history == [("p01_real_master_0001", now + 220), ("p01_real_master_0003", None)]


def test_implicit_credit_schema_upgrade_preserves_legacy_audit_rows():
    from deeptutor.services.practice.storage import ensure_implicit_credit_schema

    conn = sqlite3.connect(":memory:")
    try:
        conn.executescript("""
            CREATE TABLE practice_implicit_credit_events (
                id INTEGER PRIMARY KEY, source_entry_id INTEGER NOT NULL,
                target_entry_id INTEGER NOT NULL, prereq_kp_id TEXT NOT NULL,
                gamma REAL NOT NULL, prev_due_at REAL NOT NULL,
                new_due_at REAL NOT NULL, credited_at REAL NOT NULL
            );
            INSERT INTO practice_implicit_credit_events VALUES(1, 2, 3, 'base', 0.35, 500, 600, 400);
        """)
        ensure_implicit_credit_schema(conn)
        ensure_implicit_credit_schema(conn)
        assert conn.execute("SELECT * FROM practice_implicit_credit_events").fetchall() == [
            (1, 2, 3, "base", 0.35, 500., 600., 400., None, None, None, 1, None, None, None, None, 0, 0)
        ]
    finally:
        conn.close()


def test_r65_p02_north_star_metrics_and_local_ab(
    temp_store: SQLiteSessionStore, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    """Round 65 P0.2: Verify North Star metrics (delayed retention 3 buckets,
    unseen transfer first-attempt pass rate, FSRS Log-Loss + calibration bins)
    and local per-KC A/B experiment gating & telemetry.
    """
    import asyncio

    from deeptutor.learning.models import (
        KnowledgePoint,
        KnowledgeType,
        LearningModule,
        LearningProgress,
    )
    from deeptutor.learning.storage import LearningStore
    from deeptutor.services.practice.experiments import (
        assign_kc_arm,
        list_experiment_configs,
        update_experiment_config,
    )
    from deeptutor.services.practice.scheduler import DAY
    from deeptutor.services.practice.storage import PracticeStore, initialize_practice

    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(tmp_path / "data_r65_p02"))
    repo = PracticeStore(temp_store.db_path)
    base_now = 1_765_000_000.0

    # Seed 6 cards across 2 KCs
    async def seed_p02():
        await temp_store.ensure_notebook_session("sess_p02", "P0.2 North Star")
        await temp_store.upsert_notebook_entries(
            "sess_p02",
            [
                {
                    "question_id": f"p02_q{i}",
                    "question": f"题目 {i}",
                    "correct_answer": "A",
                    "question_type": "single_choice",
                    "options": {"A": "1", "B": "2", "C": "3", "D": "4"},
                    "knowledge_point_id": "kp_ns_alpha" if i < 3 else "kp_ns_beta",
                }
                for i in range(6)
            ],
        )
        return [await temp_store.find_notebook_entry("sess_p02", f"p02_q{i}") for i in range(6)]

    entries = asyncio.run(seed_p02())
    with sqlite3.connect(temp_store.db_path) as conn:
        initialize_practice(conn)
        cle.ensure_closed_loop_tables(conn)

    # First baseline reviews on day 0
    versions = []
    for idx, ent in enumerate(entries):
        r0 = repo.review(ent["id"], f"p02_init_000000{idx}", 0, "good", "A", now=base_now)
        versions.append(r0["version"])

    # Same-day retry (elapsed = 2h < 1d) & familiar skip -> MUST be excluded from delayed retention!
    r_same = repo.review(entries[0]["id"], "p02_sameday_0001", versions[0], "good", "A", now=base_now + 7200)
    versions[0] = r_same["version"]
    r_skip = repo.review(
        entries[1]["id"], "p02_fam_skip_001", versions[1], "good", "", now=base_now + 2 * DAY, self_report=True
    )
    versions[1] = r_skip["version"]

    # Delayed machine-graded unhinted reviews across all 3 buckets:
    # 1-3d: entries[0] hit (+2d), entries[2] miss (+3d)
    # 4-14d: entries[3] hit (+6d), entries[4] hit (+10d)
    # >14d: entries[5] hit (+18d), entries[1] hit (+19d after skip -> elapsed 17d!)
    end_now = base_now + 20 * DAY
    repo.review(entries[0]["id"], "p02_del_1_3d_hit", versions[0], "good", "A", now=base_now + 2 * DAY + 7200)
    repo.review(entries[2]["id"], "p02_del_1_3d_mis", versions[2], "again", "B", now=base_now + 3 * DAY)
    repo.review(entries[3]["id"], "p02_del_4_14_ht1", versions[3], "good", "A", now=base_now + 6 * DAY)
    repo.review(entries[4]["id"], "p02_del_4_14_ht2", versions[4], "good", "A", now=base_now + 10 * DAY)
    repo.review(entries[5]["id"], "p02_del_gt14_ht1", versions[5], "good", "A", now=base_now + 18 * DAY)
    repo.review(entries[1]["id"], "p02_del_gt14_ht2", versions[1], "good", "A", now=base_now + 19 * DAY)

    # Seed 3 unseen transfer verifications (2 pass, 1 fail; plus a 2nd retry on entry 2 that must NOT double-count!)
    with sqlite3.connect(temp_store.db_path) as conn:
        for cid, eid, passed, ts in (
            ("tc_ns_1", entries[0]["id"], 1, base_now + 5 * DAY),
            ("tc_ns_2", entries[2]["id"], 0, base_now + 5 * DAY),
            ("tc_ns_2_retry", entries[2]["id"], 1, base_now + 6 * DAY),
            ("tc_ns_3", entries[3]["id"], 1, base_now + 7 * DAY),
        ):
            conn.execute(
                """INSERT INTO practice_transfer_challenges
                (challenge_id, entry_id, question, options_json, correct_answer, explanation,
                 was_original_correct, verified, passed, diagnosis_tag, diagnosis_detail, created_at)
                VALUES (?, ?, 'q', '{}', 'A', 'e', 1, 1, ?, 'tag', 'det', ?)""",
                (cid, eid, passed, ts),
            )
        conn.commit()

    an = repo.analytics("UTC", days=30, now=end_now)
    ns = an["north_star"]

    # 1. Delayed retention: exactly 6 valid delayed attempts (5 hits, 1 miss = 83.3%)
    dr = ns["delayed_retention"]
    assert dr["samples"] == 6
    assert dr["hits"] == 5
    assert dr["sufficient_samples"] is True
    assert dr["rate_pct"] == 83.3
    b_by_key = {b["key"]: b for b in dr["buckets"]}
    assert b_by_key["1_3d"]["samples"] == 2 and b_by_key["1_3d"]["hits"] == 1
    assert b_by_key["4_14d"]["samples"] == 2 and b_by_key["4_14d"]["hits"] == 2
    assert b_by_key["gt_14d"]["samples"] == 2 and b_by_key["gt_14d"]["hits"] == 2

    # 2. Transfer mastery: only first verified attempt per entry_id (2/3 = 66.7%)
    tm = ns["transfer_mastery"]
    assert tm["samples"] == 3
    assert tm["passed"] == 2
    assert tm["sufficient_samples"] is True
    assert tm["rate_pct"] == 66.7

    # 3. Scheduler calibration: Log-Loss & ECE finite and bins populated
    sc = ns["scheduler_calibration"]
    assert sc["samples"] == 6
    assert sc["sufficient_samples"] is True
    assert sc["log_loss"] is not None and sc["log_loss"] > 0.0
    assert sc["expected_calibration_error"] is not None and 0.0 <= sc["expected_calibration_error"] <= 1.0
    assert sum(b["samples"] for b in sc["bins"]) == 6

    # 4. Local A/B determinism & control-arm gating on FIRe
    assert assign_kc_arm("exp_fire_credit", "kp_ns_alpha") == assign_kc_arm("exp_fire_credit", "kp_ns_alpha")
    assert len(list_experiment_configs()) == 2
    assert len(ns["experiments"]) == 2

    # Control override MUST suppress FIRe credit on prerequisite cards
    lstore = LearningStore()
    lstore.save(
        LearningProgress(
            book_id="path_p02_ab",
            name="AB Test Path",
            modules=[
                LearningModule(
                    id="m_ab",
                    name="Mod",
                    order=1,
                    knowledge_points=[
                        KnowledgePoint(id="kp_ns_alpha", name="Alpha", type=KnowledgeType.CONCEPT, module_id="m_ab"),
                        KnowledgePoint(
                            id="kp_ns_beta",
                            name="Beta",
                            type=KnowledgeType.PROCEDURE,
                            module_id="m_ab",
                            prerequisite_ids=["kp_ns_alpha"],
                        ),
                    ],
                )
            ],
        )
    )
    update_experiment_config("exp_fire_credit", override="control")
    alpha_before = repo.state(entries[0]["id"])
    beta_state = repo.state(entries[3]["id"])
    out_ctrl = repo.review(
        entries[3]["id"], "p02_fire_ctrl_001", beta_state["version"], "good", "A", now=end_now + 60
    )
    assert "fire_credited_count" not in out_ctrl
    assert repo.state(entries[0]["id"])["due_at"] == alpha_before["due_at"]
