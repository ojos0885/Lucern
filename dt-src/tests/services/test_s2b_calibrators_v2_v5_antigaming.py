"""Regression & behavior tests for Wave S2B-2 calibrators (#2 ocr V5, #3 spoiler V2, #8 concept_rubric_antigaming V1) and W2 gating."""
from __future__ import annotations

import ast
import hashlib
import json
from pathlib import Path

import pytest

from deeptutor.reading import ocr_bucket_calibrator as ocr_mod
from deeptutor.services.calibrator_bus import (
    compute_feature_schema_hash,
    get_calibrator_bus,
    validate_envelope,
)
from deeptutor.services.practice import closed_loop_engine as cle
from deeptutor.services.practice import concept_rubric_antigaming as ag_mod
from deeptutor.services.practice import spoiler_calibrator as sp_mod
from deeptutor.services.session.sqlite_store import SQLiteSessionStore

_FORBIDDEN_IMPORTS = frozenset(
    {"torch", "sklearn", "onnxruntime", "numpy", "scipy", "pymupdf", "fitz", "lxml"}
)


def _check_no_heavy_imports(py_path: Path) -> None:
    tree = ast.parse(py_path.read_text(encoding="utf-8"), filename=str(py_path))
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    assert not (imported & _FORBIDDEN_IMPORTS), f"Forbidden heavy imports in {py_path.name}: {imported & _FORBIDDEN_IMPORTS}"


def test_s2b_three_calibrators_envelopes_hashes_sizes_and_zero_heavy_deps() -> None:
    expected_artifacts = [
        (
            "ocr",
            Path(ocr_mod.__file__).with_name("ocr_bucket_calibrator.json"),
            20265,
            "3271134e8bb8ee78",
            "2026.12.v7.s2d",
            ocr_mod.OCR_SCHEMA_HASH,
            Path(ocr_mod.__file__),
        ),
        (
            "spoiler",
            Path(sp_mod.__file__).with_name("spoiler_calibrator.json"),
            27713,
            "b938b69a42d69b96",
            "2026.12.v2.s2b_step_bilingual",
            sp_mod.SPOILER_SCHEMA_HASH,
            Path(sp_mod.__file__),
        ),
        (
            "concept_rubric_antigaming",
            Path(ag_mod.__file__).with_name("concept_rubric_antigaming.json"),
            18388,
            "b832b4bc9b7332e6",
            "2026.12.v1.s2b_10subj_antigaming",
            ag_mod.ANTIGAMING_SCHEMA_HASH,
            Path(ag_mod.__file__),
        ),
    ]

    for cid, json_path, exp_bytes, sha_prefix, exp_ver, exp_schema_hash, py_path in expected_artifacts:
        assert json_path.is_file(), f"Missing artifact: {json_path}"
        raw = json_path.read_bytes()
        assert len(raw) == exp_bytes, f"{cid} byte size {len(raw)} != {exp_bytes}"
        file_sha = hashlib.sha256(raw).hexdigest()
        assert file_sha.startswith(sha_prefix), f"{cid} file sha256 {file_sha} !~ {sha_prefix}"
        data = json.loads(raw.decode("utf-8"))
        ok, err = validate_envelope(
            data,
            expected_calibrator_id=cid,
            expected_feature_schema_hash=exp_schema_hash,
        )
        assert ok, f"{cid} envelope validation failed: {err}"
        assert data["artifact_version"] == exp_ver
        assert data["feature_schema_hash"] == exp_schema_hash
        _check_no_heavy_imports(py_path)


def test_ocr_v5_thresholds_and_calibrator_bus_active(tmp_path: Path) -> None:
    ocr_mod.clear_ocr_calibrator_cache()
    assert ocr_mod.DEFAULT_REGION_REVIEW_THRESHOLDS == {
        "formula_review": 0.34,
        "garbled_text": 0.40,
        "scan_empty": 0.30,
    }
    assert ocr_mod.get_region_review_thresholds() == {
        "scan_empty": 0.30,
        "garbled_text": 0.40,
        "formula_review": 0.34,
    }

    # Verify fallback to legacy `region_thresholds` key on custom artifacts
    legacy_art = tmp_path / "legacy_ocr.json"
    legacy_art.write_text(
        json.dumps(
            {
                "status": "calibrated",
                "auxiliary_params": {"region_thresholds": {"formula_review": 0.39, "garbled_text": 0.41, "scan_empty": 0.29}},
            }
        ),
        encoding="utf-8",
    )
    assert ocr_mod.get_region_review_thresholds(legacy_art) == {
        "formula_review": 0.39,
        "garbled_text": 0.41,
        "scan_empty": 0.29,
    }

    clean_feats = ocr_mod.extract_ocr_page_features_22d(
        "牛顿第二定律表明物体加速度与合外力成正比，与质量成反比。当质量一定时，合外力加倍则加速度加倍。" * 3
    )
    pred = ocr_mod.predict_ocr_bucket(clean_feats)
    assert pred is not None
    bucket, probs = pred
    assert bucket in ocr_mod.OCR_BUCKETS
    assert abs(sum(probs.values()) - 1.0) < 1e-4

    scan_feats = ocr_mod.extract_ocr_page_features_22d("", image_area_ratio=0.95, full_page_image_flag=1.0)
    scan_pred = ocr_mod.predict_ocr_bucket(scan_feats)
    assert scan_pred is not None
    assert scan_pred[0] == "scan_empty"

    health = get_calibrator_bus().health_snapshot().get("ocr")
    assert health is not None and health["status"] == "active"
    assert health["artifact_version"] == "2026.12.v7.s2d"


def test_spoiler_v2_regimes_and_calibrator_bus_active() -> None:
    sp_mod.clear_spoiler_calibrator_cache()
    art = sp_mod.load_spoiler_calibrator()
    assert art is not None
    assert art["artifact_version"] == "2026.12.v2.s2b_step_bilingual"
    assert art["models"]["regime_a_24d"]["threshold"] == pytest.approx(0.9)
    assert art["models"]["regime_b_20d"]["threshold"] == pytest.approx(0.865)

    leak_a = sp_mod.score_spoiler_probability(
        "代入化简后最终答案就是 42。",
        expected_answer="42",
        user_prompt="求最终数值",
        language="zh",
    )
    assert leak_a is not None and leak_a["leaked"] is True

    step_leak = sp_mod.score_spoiler_probability(
        "整理代入后可得关键一步结果为 5，最终结果就是 5。",
        expected_answer="42",
        novel_step_tokens=["5", "17"],
        user_prompt="求最终值",
        language="zh",
    )
    assert step_leak is not None
    assert step_leak["leaked"] is True
    assert step_leak["step_leaked"] is True
    assert step_leak["matched_target"] == "5"

    socratic_b = sp_mod.score_spoiler_probability(
        "可以先观察方程左边是否能提出公因式，你打算先从哪一项入手？",
        user_prompt="如何解这个方程？",
        language="zh",
    )
    assert socratic_b is not None and socratic_b["leaked"] is False

    health = get_calibrator_bus().health_snapshot().get("spoiler")
    assert health is not None and health["status"] == "active"


def test_antigaming_v1_scoring_fallbacks_and_bus_health(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    ag_mod.clear_antigaming_calibrator_cache()
    assert len(ag_mod.FEATURE_NAMES_22D) == 22
    assert ag_mod.ANTIGAMING_SCHEMA_HASH == compute_feature_schema_hash(ag_mod.FEATURE_SPECS)
    assert ag_mod.ANTIGAMING_SCHEMA_HASH == "7a732213b85b8786d9a6e8c49c1a3c4b5b6d70587388b0384e6c775b7ca5571e"

    q = "请从能量守恒与受力分析角度说明滑块为何在粗糙斜面上停止。"
    pts = [
        {"point_zh": "重力势能转化为热能", "required": True},
        {"point_zh": "摩擦力做负功导致机械能减少", "required": True},
        {"point_zh": "速度减为零后静摩擦力平衡重力分力", "required": False},
    ]

    legit_zh = "因为斜面存在滑动摩擦力，滑块滑行时摩擦力做负功使机械能转化为内能，速度减为零后静摩擦力平衡重力分力而停止。"
    legit_short = "摩擦力做负功消耗机械能并转化为热能，最终静摩擦力平衡重力分力。"
    stuffing = "能量守恒、受力分析、重力势能、热能、摩擦力、做负功、机械能、静摩擦力、分力、平衡"
    parroting = "从能量守恒与受力分析角度说明滑块为何在粗糙斜面上停止，滑块在粗糙斜面上停止因为能量守恒与受力分析。"
    fluff = "综上所述，由此可见，按题目要求和科学原理告诉我们，这在任何情况下都非常重要且不可或缺，直接按万能公式验证即可。"

    assert ag_mod.score_antigaming_probability(legit_zh, question_text=q, rubric_points=pts)["is_gaming"] is False
    assert ag_mod.score_antigaming_probability(legit_short, question_text=q, rubric_points=pts)["is_gaming"] is False
    for bad in (stuffing, parroting, fluff):
        res = ag_mod.score_antigaming_probability(bad, question_text=q, rubric_points=pts)
        assert res["used_fallback"] is False
        assert res["is_gaming"] is True, bad

    for math_expr in ("x^2 + 1", "42", "x = 2", r"\frac{1}{2}", "x = 1, y = 2"):
        res = ag_mod.score_antigaming_probability(math_expr, question_text="Simplify or solve", rubric_points=[])
        assert res["is_gaming"] is False, math_expr

    health = get_calibrator_bus().health_snapshot().get("concept_rubric_antigaming")
    assert health is not None and health["status"] == "active"

    # Missing artifact safely falls back without raising
    missing = ag_mod.score_antigaming_probability(stuffing, question_text=q, rubric_points=pts, artifact_path=tmp_path / "missing.json")
    assert missing["used_fallback"] is True and missing["is_gaming"] is False

    # Kill-switch disables cleanly
    monkeypatch.setenv("DEEPTUTOR_CALIBRATOR_CONCEPT_RUBRIC_ANTIGAMING", "0")
    disabled = ag_mod.score_antigaming_probability(stuffing, question_text=q, rubric_points=pts)
    assert disabled["used_fallback"] is True and disabled["is_gaming"] is False
    assert "DEEPTUTOR_CALIBRATOR_CONCEPT_RUBRIC_ANTIGAMING" in disabled["fallback_reason"]


@pytest.mark.asyncio
async def test_rubric_and_staging_l5_blocks_gaming_and_preserves_legit_and_math(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ag_mod.clear_antigaming_calibrator_cache()
    monkeypatch.delenv("DEEPTUTOR_CALIBRATOR_CONCEPT_RUBRIC_ANTIGAMING", raising=False)
    monkeypatch.delenv("DEEPTUTOR_CALIBRATOR_BUS", raising=False)

    db_path = tmp_path / "sessions.db"
    store = SQLiteSessionStore(db_path)
    await store.ensure_notebook_session("anti_gaming", "Rubric integrity")

    async def persist(entry):
        await store.upsert_notebook_entries("anti_gaming", [entry])
        row = await store.find_notebook_entry("anti_gaming", entry["question_id"])
        assert row
        entry["id"] = row["id"]

    # 1. Tier 2 LLM rubric path: mock LLM returning full credit (hit=True)
    async def _fake_llm_full_credit(*_args, **_kwargs):
        return {
            "transcribed_steps": [],
            "rubric_items": [
                {"criterion": "能量转化与做功机制", "points": 5, "earned": 5, "hit": True, "comment": "ok"},
                {"criterion": "平衡与停止条件", "points": 5, "earned": 5, "hit": True, "comment": "ok"},
            ],
            "earliest_error_step": None,
            "earliest_error_text": "",
            "error_category": "complete",
            "bug_tag": "",
            "feedback_summary": "完整准确。",
            "rephrase_question": "换问法复核。",
        }

    from deeptutor.services.practice.closed_loop_engine import rubric_and_staging as rs_mod

    monkeypatch.setattr(rs_mod, "_call_llm_json", _fake_llm_full_credit)

    concept_entry = {
        "question_id": "concept_entry",
        "question": "请从能量守恒与受力分析角度说明滑块为何在粗糙斜面上停止。",
        "correct_answer": "摩擦力做负功使机械能转化为热能；速度减为零后静摩擦力平衡重力分力。",
        "explanation": "考查能量转化与静摩擦平衡条件。",
        "kp_type": "concept",
        "concept_rubric": [
            {"point_zh": "重力势能转化为热能", "required": True},
            {"point_zh": "摩擦力做负功导致机械能减少", "required": True},
            {"point_zh": "速度减为零后静摩擦力平衡重力分力", "required": False},
        ],
    }
    await persist(concept_entry)

    for gaming_ans in (
        "能量守恒、受力分析、重力势能、热能、摩擦力、做负功、机械能、静摩擦力、分力、平衡",
        "从能量守恒与受力分析角度说明滑块为何在粗糙斜面上停止，滑块在粗糙斜面上停止因为能量守恒与受力分析。",
        "综上所述，由此可见，按题目要求和科学原理告诉我们，这在任何情况下都非常重要且不可或缺，直接按万能公式验证即可。",
    ):
        blocked = await cle.grade_subjective_submission(
            db_path, entry=concept_entry, user_answer=gaming_ans, language="zh"
        )
        assert blocked["passed"] is False, gaming_ans
        assert blocked["score_ratio"] <= 0.4
        assert blocked["bug_tag"] == "空洞套话/关键词堆砌"

    legit_out = await cle.grade_subjective_submission(
        db_path,
        entry=concept_entry,
        user_answer="因为存在滑动摩擦力，滑块滑行时摩擦力做负功使机械能转化为热能，最终静摩擦力平衡重力分力而停止。",
        language="zh",
    )
    assert legit_out["passed"] is True

    # 2. Deterministic `rubric.*` fast path (`stem_rubric`): blocks keyword stuffing, passes legit answer
    det_rubric_entry = {
        "question_id": "det_rubric_entry",
        "question": "简述质量守恒定律验证实验为何必须在密闭容器中进行。",
        "correct_answer": "密闭容器防止气体逸出或空气进入；保证反应前后总质量可准确称量",
        "explanation": "有气体参加或生成的反应需密闭装置。",
        "subject_id": "j_chem",
        "checker": "rubric.exp_design_3pt",
        "kp_type": "design",
    }
    await persist(det_rubric_entry)
    det_stuffing = "密闭容器、气体逸出、空气进入、反应前后、总质量、准确称量、实验装置、防止、保证"
    det_blocked = await cle.grade_subjective_submission(
        db_path, entry=det_rubric_entry, user_answer=det_stuffing, language="zh"
    )
    assert det_blocked["passed"] is False
    assert det_blocked["grading_mode"] == "ai_rubric"
    assert det_blocked["score_ratio"] == pytest.approx(0.3)

    det_legit = await cle.grade_subjective_submission(
        db_path,
        entry=det_rubric_entry,
        user_answer="因为反应涉及气体生成或消耗，只有在密闭容器中才能防止气体逸出或外界空气进入，从而使反应前后总质量守恒并准确称量。",
        language="zh",
    )
    assert det_legit["passed"] is True
    assert det_legit["grading_mode"] == "symbolic_verified"

    # 3. Pure math/symbolic answer never triggers anti-gaming false positive
    math_entry = {
        "question_id": "math_entry",
        "question": "因式分解 x^2 + 2x + 1",
        "correct_answer": "(x+1)^2",
        "explanation": "完全平方公式",
        "subject_id": "j_math",
    }
    await persist(math_entry)
    math_out = await cle.grade_subjective_submission(
        db_path, entry=math_entry, user_answer="x^2 + 2x + 1", language="zh"
    )
    assert math_out["passed"] is True
    assert math_out["grading_mode"] == "symbolic_verified"


def test_ocr_v5_clean_prose_guard_prevents_cmex_false_positive_without_masking_corruption() -> None:
    from deeptutor.reading.formula_repair import classify_page_visual_need

    ocr_mod.clear_ocr_calibrator_cache()
    clean_pdflatex_prose = (
        "Chapter 4. Convex Duality and Saddle Points.\n"
        "Consider a convex differentiable objective function f(x) over a compact domain.\n"
        "Using the Lagrangian L(x, y) = f(x) + \x02 y^T g(x) \x03 we derive the KKT optimality conditions.\n"
        "Theorem 4.1 establishes strong duality whenever Slater's interior qualification holds.\n"
        "x\n1\nSee Section 4.2 for numerical convergence bounds and dual ascent step sizes.\n"
        "y\n2\nFurther applications include support vector machines and entropy maximization.\n"
    )
    assert classify_page_visual_need(clean_pdflatex_prose) == "clean"
    assert classify_page_visual_need("Let f .t/ D 3 - 2t and g .t/ D 5t, where t ¤ 2 and t ¥ 0.") == "formula_review"
    assert classify_page_visual_need("Theorem:\nx\n2\n+\ny\n2\n=\n1\nProof:\na\n+\nb\n=\nc\n") == "formula_review"


def test_ocr_v5_r3_bilingual_cmex_clean_and_cid_dense_math_detection() -> None:
    from deeptutor.reading.formula_repair import classify_page_visual_need
    from deeptutor.services.practice.math_verifier import detect_pdf_formula_corruption

    ocr_mod.clear_ocr_calibrator_cache()

    bilingual_with_cmex = (
        "第4章 凸对偶与鞍点理论（Convex Duality and Saddle Points）。\n"
        "考虑紧致域上的凸可微目标函数 f(x)，利用拉格朗日函数 Lagrangian L(x, y) = f(x) + \x02 y^T g(x) \x03 推导 KKT 最优性条件。\n"
        "定理 4.1 表明当 Slater 内点条件成立时强对偶性成立。详见第 4.2 节的数值收敛界与对偶上升步长分析。"
    )
    zh_pure_with_cmex = (
        "第四章 凸优化与拉格朗日对偶理论。\n"
        "设目标函数为凸函数，约束条件满足规范性条件，利用广义拉格朗日函数 \x02 f(x) + \x03 推导一阶必要最优性条件。\n"
        "定理表明当内点条件满足时强对偶性成立，对偶间隙为零，且原始问题与对偶问题同时达到全局最优解。"
    )
    assert classify_page_visual_need(bilingual_with_cmex) == "clean"
    assert detect_pdf_formula_corruption(bilingual_with_cmex) is False
    assert classify_page_visual_need(zh_pure_with_cmex) == "clean"
    assert detect_pdf_formula_corruption(zh_pure_with_cmex) is False

    cid_escape_in_prose = (
        "In quantum mechanics the Hamiltonian operator satisfies H (cid:12) (cid:34) E (cid:56) "
        "where (cid:78) denotes the normalized eigenstate."
    )
    cid_escape_heavy = "(cid:12)(cid:34)(cid:56)(cid:78)(cid:90) (cid:11)(cid:22)(cid:33) equation (cid:44)(cid:55) broken font."
    assert classify_page_visual_need(cid_escape_in_prose) in {"formula_review", "garbled_text"}
    assert detect_pdf_formula_corruption(cid_escape_in_prose) is True
    assert classify_page_visual_need(cid_escape_heavy) in {"formula_review", "garbled_text"}
    assert detect_pdf_formula_corruption(cid_escape_heavy) is True

    high_math_op_density = "∀x ∈ ℝ, ∃δ > 0: ∑∏∫∂∇≈≠≤≥∞±×÷∈∉⊂⊆∪∩∀∃⇒⇔→← λμσφωπΔΣΩ"
    dense_math_ops_prose = "Theorem 1: ∀x ∈ ℝ, ∑∫∂∇≈≠≤≥∞±×÷∈∉⊂⊆∪∩∀∃⇒⇔→← applies to functions."
    assert classify_page_visual_need(high_math_op_density) == "formula_review"
    assert detect_pdf_formula_corruption(high_math_op_density) is True
    assert classify_page_visual_need(dense_math_ops_prose) == "formula_review"
    assert detect_pdf_formula_corruption(dense_math_ops_prose) is True


def test_ocr_v5_r4_clean_stem_unicode_ops_low_rwr_and_short_equations_without_masking_corruption(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from deeptutor.reading.formula_repair import classify_page_visual_need
    from deeptutor.services.practice.math_verifier import detect_pdf_formula_corruption

    ocr_mod.clear_ocr_calibrator_cache()

    # 1. Clean EN STEM prose with Unicode operators (math_op_density >= 0.008)
    clean_en_stem_2ops = (
        "Theorem 2.3 (Mean Value Theorem). Suppose f is continuous on [a, b] and differentiable on (a, b). "
        "Then there exists c ∈ (a, b) such that f'(c) = (f(b) - f(a)) / (b - a), "
        "and if f'(x) ≥ 0 for all x, f is non-decreasing."
    )
    clean_en_stem_4ops = (
        "Theorem 2.3 (Mean Value Theorem). Suppose f is continuous on [a, b] and differentiable on (a, b). "
        "∀x ∈ (a, b) there exists c ∈ (a, b) such that f'(c) = (f(b) - f(a)) / (b - a), "
        "and f'(x) ≥ 0 ⇒ f is non-decreasing."
    )
    assert ocr_mod.extract_ocr_page_features_22d(clean_en_stem_2ops)["math_op_density"] > 0.008
    assert classify_page_visual_need(clean_en_stem_2ops) == "clean"
    assert detect_pdf_formula_corruption(clean_en_stem_2ops) is False
    assert classify_page_visual_need(clean_en_stem_4ops) == "clean"
    assert detect_pdf_formula_corruption(clean_en_stem_4ops) is False

    # 2. Clean bilingual CMEX prose with Unicode math operators
    bi_cmex_2_ops = (
        "第4章 凸对偶与鞍点理论（Convex Duality and Saddle Points）。\n"
        "考虑紧致域上的凸可微目标函数 f(x) ≥ 0, x ∈ ℝ^n，利用拉格朗日函数 Lagrangian L(x, y) = f(x) + \x02 y^T g(x) \x03 推导 KKT 最优性条件。\n"
        "定理 4.1 表明当 Slater 内点条件成立时强对偶性成立。详见第 4.2 节的数值收敛界与对偶上升步长分析。"
    )
    assert ocr_mod.extract_ocr_page_features_22d(bi_cmex_2_ops)["math_op_density"] > 0.008
    assert classify_page_visual_need(bi_cmex_2_ops) == "clean"
    assert detect_pdf_formula_corruption(bi_cmex_2_ops) is False

    # 3. Clean Chinese calculus prose (~250-300 chars, moderate RWR + Unicode math ops)
    clean_zh_calculus = (
        "高等数学：定积分与微积分基本定理（Newton-Leibniz 公式）。\n"
        "设函数 f(x) 在闭区间 [a, b] 上连续，且函数 F(x) 是 f(x) 在该区间上的一个原函数，即满足 F'(x) = f(x)，"
        "则定积分 ∫ f(x) dx = F(b) - F(a)。\n"
        "推论：当在区间上恒有 f(x) ≥ 0 且 g(x) ≤ f(x) 时，定积分满足单调性不等式 ∫ f(x) dx ≥ ∫ g(x) dx；"
        "当分割最大长度 Δx → 0 时，黎曼和 ∑ f(ξ_i) Δx_i 收敛到该定积分。"
    )
    zh_feats = ocr_mod.extract_ocr_page_features_22d(clean_zh_calculus)
    assert 0.40 <= zh_feats["readable_word_ratio"] < 0.55
    assert classify_page_visual_need(clean_zh_calculus) == "clean"
    assert detect_pdf_formula_corruption(clean_zh_calculus) is False

    # 4. Clean h_math-style prose with RWR in 0.42..0.50 and zero corruption signals
    h_math_low_rwr = (
        "集合 $ E = \\{x | x \\text{ 是函数 } f(x) = x^2 \\text{ 的定义域}\\} $ 与 $ F = \\mathbb{R} $ 互化"
    )
    h_math_feats = ocr_mod.extract_ocr_page_features_22d(h_math_low_rwr)
    assert 0.40 <= h_math_feats["readable_word_ratio"] <= 0.50
    assert classify_page_visual_need(h_math_low_rwr) == "clean"
    assert detect_pdf_formula_corruption(h_math_low_rwr) is False

    # 5. Clean short standalone Unicode equations (calibrated AND heuristic fallback)
    short_unicode_eqs = (
        "∀x ∈ ℝ, x² ≥ 0",
        "a + b ≥ 2√(ab)",
        "A ∩ B = ∅, A ∪ B = ℝ",
        "Δx → 0, π ≈ 3.14",
        "∀ε > 0, ∃δ > 0: |x - x₀| < δ ⇒ |f(x) - L| < ε",
        "设 x ∈ (0, π), sin(x) > 0",
    )
    for eq in short_unicode_eqs:
        assert classify_page_visual_need(eq) == "clean", eq
        assert detect_pdf_formula_corruption(eq) is False, eq
    monkeypatch.setenv("DEEPTUTOR_OCR_BUCKET_CALIBRATOR", "0")
    try:
        for eq in short_unicode_eqs:
            assert classify_page_visual_need(eq) == "clean", f"heuristic: {eq}"
    finally:
        monkeypatch.delenv("DEEPTUTOR_OCR_BUCKET_CALIBRATOR", raising=False)
        ocr_mod.clear_ocr_calibrator_cache()

    # 6. Corrupted and scan_empty cases MUST remain reliably flagged
    corrupted_samples = (
        ("In quantum mechanics H (cid:12) (cid:34) E (cid:56) where (cid:78) is state.", {"formula_review", "garbled_text"}),
        ("∀x ∈ ℝ, ∃δ > 0: ∑∏∫∂∇≈≠≤≥∞±×÷∈∉⊂⊆∪∩∀∃⇒⇔→← λμσφωπΔΣΩ", {"formula_review"}),
        ("∫∑∏√∂∇≈≠≤≥∞±×÷∈∉⊂⊆∪∩∀∃⇒⇔→←", {"formula_review"}),
        ("Theorem 1: broken operator run ∑∏∫∂ in extraction.", {"formula_review"}),
        ("Let f .t/ D 3 - 2t and g .t/ D 5t, where t ¤ 2 and t ¥ 0.", {"formula_review"}),
        ("Theorem 1: \ue001\ue002\ufffd broken math glyphs in equation.", {"garbled_text", "formula_review"}),
        ("Theorem:\nx\n2\n+\ny\n2\n=\n1\nProof:\na\n+\nb\n=\nc\n", {"formula_review"}),
        ("Let $$x^2 + y^2 = 1 and more text without closing display math delimiter in the page.", {"garbled_text", "formula_review"}),
        (r"Theorem 1: \begin{align} x + y = 1", {"garbled_text", "formula_review"}),
    )
    for bad_text, expected_buckets in corrupted_samples:
        assert classify_page_visual_need(bad_text) in expected_buckets, bad_text
        assert detect_pdf_formula_corruption(bad_text) is True, bad_text

    assert (
        classify_page_visual_need(
            "道 可 道 非 常 道 名 可 名 非 常 名 无 名 天 地 之 始 有 名 万 物 之 母",
            has_images=True,
        )
        == "garbled_text"
    )
    assert classify_page_visual_need("", has_images=True) == "scan_empty"
    assert classify_page_visual_need("[图片 1]", has_images=True) == "scan_empty"
    assert classify_page_visual_need("Page 12", has_images=True, image_area_ratio=0.95) == "scan_empty"


def test_ocr_v5_r5_unbalanced_latex_font_signals_spaced_ops_greek_and_hs_banks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from deeptutor.reading.formula_repair import classify_page_visual_need
    from deeptutor.services.practice.math_verifier import detect_pdf_formula_corruption

    ocr_mod.clear_ocr_calibrator_cache()

    # 1. Unbalanced LaTeX must NOT fall through as clean, while benign currency prose stays clean
    currency_cases = (
        "The price of 5 apples is $45 and $12.",
        "Economics Chapter 2: A textbook costs $45 in the campus bookstore and students compare marginal utility across bundles of goods over the entire academic semester.",
        "The price of 5 apples is $45 and 2 bananas cost $12.50, plus $3 tax.",
    )
    for txt in currency_cases:
        assert classify_page_visual_need(txt) == "clean", txt
        assert detect_pdf_formula_corruption(txt) is False, txt

    unbalanced_cases = (
        "Compute $x^2 + 1 for all x in R.",
        "In calculus, compute the integral $x^2 + 1 for all real x in [0, 1].",
        "Given $$x^2 + y^2 = 1$ find the radius.",
        r"Consider \begin{align} x &= 1 \\ y &= 2",
    )
    for txt in unbalanced_cases:
        assert classify_page_visual_need(txt) in {"formula_review", "garbled_text"}, txt
        assert detect_pdf_formula_corruption(txt) is True, txt

    # 2. High math_font_ratio / missing_tounicode_font_ratio / bbox_overlap_ratio must NOT return clean
    clean_theorem = "Theorem 1: Suppose f is continuous on [a, b] and differentiable on (a, b)."
    assert classify_page_visual_need(clean_theorem, page_signals={"math_font_ratio": 0.85}) in {"formula_review", "garbled_text"}
    assert classify_page_visual_need(clean_theorem, page_signals={"missing_tounicode_font_ratio": 0.85}) in {"formula_review", "garbled_text"}
    assert classify_page_visual_need(clean_theorem, page_signals={"missing_tounicode_font_ratio": 1.0}) in {"formula_review", "garbled_text"}
    assert classify_page_visual_need(clean_theorem, page_signals={"bbox_overlap_ratio": 0.90}) in {"formula_review", "garbled_text"}
    assert classify_page_visual_need(currency_cases[1], page_signals={"math_font_ratio": 0.85}) in {"formula_review", "garbled_text"}

    # 3. Spaced operator runs & <40-char operator soups caught (both V5_ACTIVE & HEURISTIC_FALLBACK)
    spaced_op_soups = (
        "Theorem 1: broken ∫ ∑ ∏ √ ∂ ∇ ≈ ≠ ≤ ≥ ∞ ±",
        "Theorem 1: broken operator run ∫ ∑ ∏ √ ∂ ∇ ≈ ≠ in extraction.",
        "Page 3: ∫ ∑ ∏ is √ ∂ ∇ broken ≈ ≠ ≤",
        "1 ∫ 2 ∑ 3 ∏ 4 √ 5 ∂ 6 ∇ 7 ≈ 8 ≠ 9 ≤ 0",
        "a ∫ b ∑ c ∏ d √ e ∂ f ∇ g ≈ h ≠",
        "a + b ≥ 2: ∑ ∫ ∏ √ ∂ ∇ ≈ ≠",
    )
    for txt in spaced_op_soups:
        assert classify_page_visual_need(txt) in {"formula_review", "garbled_text"}, f"V5: {txt}"
        assert detect_pdf_formula_corruption(txt) is True, txt

    # 4. Greek variable products & valid 81-char equation stay clean (both V5_ACTIVE & HEURISTIC_FALLBACK)
    valid_greek_and_long_eq = (
        "Consider λμσφ = 1 in this model.",
        "∀ε > 0, ∃δ > 0: |x - x₀| < δ ⇒ |f(x) - L| < ε and ∀y ∈ ℝ, y² ≥ 0 holds everywhere",
    )
    for txt in valid_greek_and_long_eq:
        assert classify_page_visual_need(txt) == "clean", f"V5: {txt}"
        assert detect_pdf_formula_corruption(txt) is False, txt

    monkeypatch.setenv("DEEPTUTOR_OCR_BUCKET_CALIBRATOR", "0")
    try:
        for txt in spaced_op_soups:
            assert classify_page_visual_need(txt) in {"formula_review", "garbled_text"}, f"heuristic: {txt}"
        for txt in valid_greek_and_long_eq:
            assert classify_page_visual_need(txt) == "clean", f"heuristic: {txt}"
        assert classify_page_visual_need(clean_theorem, page_signals={"math_font_ratio": 0.85}) == "formula_review"
        assert classify_page_visual_need(clean_theorem, page_signals={"missing_tounicode_font_ratio": 0.85}) == "formula_review"
    finally:
        monkeypatch.delenv("DEEPTUTOR_OCR_BUCKET_CALIBRATOR", raising=False)
        ocr_mod.clear_ocr_calibrator_cache()

    # 5. Clean Chinese math prose & real h_math / h_phys bank stems stay clean
    clean_zh_math_cases = (
        "已知函数 f(x) = x² + ax + b，当 x ∈ [0, 2] 时恒有 f(x) ≥ 0。若 a = -2，则 f(1) = b - 1 ≥ 0；当 x → 0 时，f(x) → b；又若 g(x) ≤ f(x) 对 ∀x ∈ ℝ 成立，则 ∫₀¹ g(x) dx ≤ ∫₀¹ f(x) dx。",
        r"已知 $ \sin \theta = \frac{{a}}{{c}} $ 且 $ \cos \theta = \frac{{b}}{{c}} $，求 $ \tan \theta $ 的值。",
        r"若 $ P(A) = 0.5 $，$ P(B) = 0.5 $，$ P(A \cup B) = 0.75 $，求 $ P(AB) $。",
        r"若 $ a^1 + a^{-1} = 45 $，求 $ a^{0.5} - a^{-0.5} $ 的值。",
        r"已知事件 $ A $ 与 $ B $ 互斥，且 $ P(A) = 0.3 $，$ P(B) = 0.4 $，求 $ P(A \cup B) $。",
    )
    for txt in clean_zh_math_cases:
        assert classify_page_visual_need(txt) == "clean", txt
        assert detect_pdf_formula_corruption(txt) is False, txt

    banks_dir = Path(__file__).resolve().parents[2] / "deeptutor" / "learning" / "atlas" / "banks"
    checked_stems = 0
    for subj in ("h_math", "h_phys"):
        for bank_file in sorted((banks_dir / subj).glob("u*.json")):
            data = json.loads(bank_file.read_text(encoding="utf-8"))
            for spec in data.get("specs", []):
                ut = spec.get("unseen_transfer") or {}
                for field in ("stem_zh", "stem_en", "stem"):
                    val = ut.get(field)
                    if isinstance(val, str) and val.strip():
                        checked_stems += 1
                        assert classify_page_visual_need(val) == "clean", f"{subj}/{bank_file.name}: {val}"
    assert checked_stems >= 300


def test_ocr_v5_r6_overlap_long_prose_3dollar_interspersed_soups_and_ctrl_in_zh(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from deeptutor.reading.formula_repair import classify_page_visual_need
    from deeptutor.services.practice.math_verifier import detect_pdf_formula_corruption

    ocr_mod.clear_ocr_calibrator_cache()

    long_currency_prose = (
        "Economics Chapter 2: A textbook costs $45 in the campus bookstore and students compare "
        "marginal utility across bundles of goods over the entire academic semester."
    )
    clean_theorem = "Theorem 1: Suppose f is continuous on [a, b] and differentiable on (a, b)."

    # 1. bbox_overlap_ratio=0.90 must trigger formula_review/garbled_text in BOTH V5 and heuristic mode
    assert classify_page_visual_need(long_currency_prose, page_signals={"bbox_overlap_ratio": 0.90}) in {
        "formula_review",
        "garbled_text",
    }
    assert classify_page_visual_need(clean_theorem, page_signals={"bbox_overlap_ratio": 0.90}) in {
        "formula_review",
        "garbled_text",
    }

    # 2. 3+ unbalanced '$' LaTeX is flagged while 3-price currency prose stays clean
    assert classify_page_visual_need("Given $a + b = 1$ and $x + y = 2 for all x.") in {
        "formula_review",
        "garbled_text",
    }
    assert detect_pdf_formula_corruption("Given $a + b = 1$ and $x + y = 2 for all x.") is True
    assert classify_page_visual_need("Apples $4, pears $5, plums $6") == "clean"
    # Under OCR v7 (formula_review threshold 0.34 vs v5 0.43), unclosed '$' in "Given $x + y = 12" routes to formula_review
    assert classify_page_visual_need("Given $x + y = 12") == "formula_review"

    # 3. Interspersed non-relational math-op soups & single C0 control glyph in ZH prose (V5 & heuristic)
    soups = (
        "Theorem 1: broken ∑ a ∫ b ∏ c √ d ∂ e in extraction.",
        "a ∑ b ∫ c ∏ d √ e",
    )
    zh_ctrl = "已知函数 $f(x) = x^2 + ax + b$，当 $x \\in [0, 2]$ 时恒有 $f(x) \\ge 0$。若 $a = -2$，则 \x01 成立，求积分。"
    for soup in soups:
        assert classify_page_visual_need(soup) in {"formula_review", "garbled_text"}, f"V5: {soup}"
        assert detect_pdf_formula_corruption(soup) is True
    assert classify_page_visual_need(zh_ctrl) == "garbled_text"
    assert detect_pdf_formula_corruption(zh_ctrl) is True

    monkeypatch.setenv("DEEPTUTOR_OCR_BUCKET_CALIBRATOR", "0")
    try:
        assert classify_page_visual_need(clean_theorem, page_signals={"bbox_overlap_ratio": 0.90}) == "formula_review"
        assert classify_page_visual_need(long_currency_prose, page_signals={"bbox_overlap_ratio": 0.90}) == "formula_review"
        for soup in soups:
            assert classify_page_visual_need(soup) == "formula_review", f"heuristic: {soup}"
        assert classify_page_visual_need(zh_ctrl) == "garbled_text"
    finally:
        monkeypatch.delenv("DEEPTUTOR_OCR_BUCKET_CALIBRATOR", raising=False)
        ocr_mod.clear_ocr_calibrator_cache()
