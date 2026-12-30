"""Track Fix 10: Mastery Pre-Test & Chapter Boss Checkpoint Question Quality Tests."""

from __future__ import annotations

import ast
import json
from pathlib import Path
import random
import re
import sqlite3
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from deeptutor.learning import storage as learning_storage
from deeptutor.learning.atlas.loader import get_atlas_registry
from deeptutor.learning.models import (
    KnowledgePoint,
    KnowledgeType,
    LearningModule,
    LearningProgress,
)
from deeptutor.services.practice import card_quality, closed_loop_engine, stem_checkpoint_bank
from deeptutor.services.practice.card_quality import (
    audit_card_candidate,
    has_unbalanced_math_or_markdown,
)
from deeptutor.services.practice.chapter_checkpoint import (
    _generate_unseen_non_stem_items_llm,
    _normalize_checkpoint_answer,
    _normalize_checkpoint_options,
    start_chapter_checkpoint,
    start_chapter_checkpoint_async,
    submit_chapter_checkpoint,
)
from deeptutor.services.practice.stem_checkpoint_bank import (
    generate_module_stem_items,
    resolve_stem_subject_and_module,
)
from deeptutor.services.session.sqlite_store import SQLiteSessionStore


def _patch_learning_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    learning_dir = tmp_path / "learning"
    orig_ls = learning_storage.LearningStore
    monkeypatch.setattr(
        learning_storage,
        "LearningStore",
        lambda base_dir=learning_dir: orig_ls(base_dir),
    )


def _build_atlas_subject_progress(subj_id: str) -> LearningProgress:
    reg = get_atlas_registry()
    subj = reg.get_subject(subj_id)
    modules: list[LearningModule] = []
    for mod in subj.modules:
        kps = [
            KnowledgePoint(
                id=kid,
                module_id=mod.module_id,
                name=reg.get_kc(kid).name_zh,
                type=KnowledgeType(reg.get_kc(kid).kp_type),
                atlas_kc_id=kid,
                subject_id=subj.subject_id,
                grade_band=subj.grade_band,
            )
            for kid in mod.kc_ids
        ]
        modules.append(
            LearningModule(
                id=mod.module_id,
                name=mod.name_zh,
                objective=mod.objective_zh,
                order=mod.order,
                knowledge_points=kps,
            )
        )
    return LearningProgress(
        book_id=f"atlas_test_{subj_id}",
        name=subj.name_zh,
        atlas_subject_id=subj.subject_id,
        atlas_version="stem_atlas_v2",
        modules=modules,
    )


def test_all_80_atlas_modules_generate_5_verifiable_katex_mcqs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Every one of the 80 modules across all 9 Atlas subjects generates >= 5 verifiable MCQs
    with 4 A..D options, valid KaTeX, SAQUET pass, and zero offline boilerplate."""
    _patch_learning_home(tmp_path, monkeypatch)
    lstore = learning_storage.LearningStore()
    store = SQLiteSessionStore(db_path=tmp_path / "all80.db")

    reg = get_atlas_registry()
    subjects = reg.iter_subjects()
    assert len(subjects) == 10

    total_modules = 0
    for subj in subjects:
        prog = _build_atlas_subject_progress(subj.subject_id)
        lstore.save(prog)
        for mod in prog.modules:
            total_modules += 1
            # 1) Direct bank validation in both zh and en
            for zh_flag in (True, False):
                bank_items = generate_module_stem_items(
                    prog=prog,
                    target_mod=mod,
                    kps=mod.knowledge_points,
                    count=5,
                    zh=zh_flag,
                    seed_base=17,
                    subject_id=subj.subject_id,
                )
                assert len(bank_items) == 5, f"{mod.id} zh={zh_flag} generated {len(bank_items)}"
                assert any(it["is_unseen_transfer"] for it in bank_items)
                assert len({it["question"] for it in bank_items}) == 5
                for it in bank_items:
                    assert set(it["options"]) == {"A", "B", "C", "D"}
                    assert it["expected_answer"] in {"A", "B", "C", "D"}
                    assert "离线自测练习" not in it["question"]
                    assert "构成要件" not in it["question"]
                    assert not has_unbalanced_math_or_markdown(it["question"])
                    assert not has_unbalanced_math_or_markdown(it["explanation"])
                    for opt_txt in it["options"].values():
                        assert not has_unbalanced_math_or_markdown(opt_txt)
                    audit = audit_card_candidate(
                        question=it["question"],
                        correct_answer=it["expected_answer"],
                        options=it["options"],
                        unseen_transfer=it["is_unseen_transfer"],
                    )
                    assert audit["passed"] is True, f"{mod.id}: {audit}"

            # 2) Full chapter_checkpoint pipeline (offline deterministic, allow_unverifiable_practice=False)
            started = start_chapter_checkpoint(
                store.db_path,
                path_id=prog.book_id,
                module_id=mod.id,
                mode="boss",
                language="zh",
                allow_unverifiable_practice=False,
                seed=42,
            )
            assert started["verifiable"] is True
            assert started["unverifiable_reason"] == ""
            assert len(started["questions"]) == 5
            assert started["unseen_transfer_count"] >= 1
            for q in started["questions"]:
                assert q["question_type"] == "single_choice"
                assert set(q["options"]) == {"A", "B", "C", "D"}
                assert "【离线自测练习 · 暂不可验证】" not in q["question"]
                assert "构成要件" not in q["question"]
                assert not has_unbalanced_math_or_markdown(q["question"])

    assert total_modules == 121


@pytest.mark.asyncio
async def test_h_math_m7_solid_geometry_pretest_and_boss_variants_and_grading(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`h_math.m7` (立体几何与空间向量) returns genuine solid-geometry/vector MCQs in both
    pretest (3 items) and boss (5 items) across sync & async offline entrypoints and distinct seeds."""
    _patch_learning_home(tmp_path, monkeypatch)
    lstore = learning_storage.LearningStore()
    prog = _build_atlas_subject_progress("h_math")
    lstore.save(prog)
    store = SQLiteSessionStore(db_path=tmp_path / "m7.db")

    # Sync pretest (allow_unverifiable_practice=False)
    pre_sync = start_chapter_checkpoint(
        store.db_path,
        path_id=prog.book_id,
        module_id="h_math.u09",
        mode="pretest",
        language="zh",
        allow_unverifiable_practice=False,
        seed=101,
    )
    assert pre_sync["verifiable"] is True
    assert pre_sync["unverifiable_reason"] == ""
    assert len(pre_sync["questions"]) == 3
    assert all(set(q["options"]) == {"A", "B", "C", "D"} for q in pre_sync["questions"])
    assert all(
        "离线自测练习" not in q["question"] and "构成要件" not in q["question"]
        for q in pre_sync["questions"]
    )

    # Async pretest & boss (allow_llm=False)
    pre_async = await start_chapter_checkpoint_async(
        store.db_path,
        path_id=prog.book_id,
        module_id="h_math.u09",
        mode="pretest",
        language="zh",
        allow_llm=False,
        seed=202,
    )
    assert pre_async["verifiable"] is True
    assert len(pre_async["questions"]) == 3
    # Distinct variants across seeds
    assert [q["question"] for q in pre_sync["questions"]] != [
        q["question"] for q in pre_async["questions"]
    ]

    boss_1 = await start_chapter_checkpoint_async(
        store.db_path,
        path_id=prog.book_id,
        module_id="h_math.u09",
        mode="boss",
        language="zh",
        allow_llm=False,
        seed=11,
    )
    boss_2 = await start_chapter_checkpoint_async(
        store.db_path,
        path_id=prog.book_id,
        module_id="h_math.u09",
        mode="boss",
        language="zh",
        allow_llm=False,
        seed=22,
    )
    assert boss_1["verifiable"] is True
    assert boss_1["unverifiable_reason"] == ""
    assert len(boss_1["questions"]) == 5
    assert boss_1["unseen_transfer_count"] >= 1
    assert [q["question"] for q in boss_1["questions"]] != [
        q["question"] for q in boss_2["questions"]
    ]

    # Verify solid-geometry / space-vector domain relevance (never domain_guard sqrt(x-c)!)
    joined_stems = "\n".join(q["question"] for q in boss_1["questions"])
    assert r"\sqrt{x -" not in joined_stems
    assert any(
        kw in joined_stems
        for kw in (
            "球",
            "圆锥",
            "棱台",
            "长方体",
            "异面直线",
            "平面",
            "法向量",
            "线面角",
            "二面角",
            "三垂线",
        )
    )

    # Submit 5/5 correct answers and verify gold badge
    with sqlite3.connect(store.db_path) as conn:
        raw_qs = json.loads(
            conn.execute(
                "SELECT questions_json FROM practice_chapter_checkpoints WHERE checkpoint_id = ?",
                (boss_1["checkpoint_id"],),
            ).fetchone()[0]
        )
    res = await submit_chapter_checkpoint(
        store,
        boss_1["checkpoint_id"],
        answers={q["item_id"]: q["expected_answer"] for q in raw_qs},
        elapsed_sec=95,
        language="zh",
    )
    assert res["verifiable"] is True
    assert res["passed"] is True
    assert res["verified_chapter_mastery"] is True
    assert res["score_pct"] == 100.0


def test_resolve_stem_subject_detection_exclusions_and_m0_support() -> None:
    """Subject/module resolver detects non-Atlas STEM, excludes law/humanities & mod_svd,
    and supports cross-module Atlas m0 prerequisites."""
    # Non-Atlas solid geometry module
    geom_mod = SimpleNamespace(
        id="custom_geom",
        name="立体几何与空间向量专题",
        objective="掌握空间法向量与线面角计算",
    )
    geom_kps = [
        SimpleNamespace(id="k1", name="空间直角坐标系与法向量", atlas_kc_id="", subject_id=""),
        SimpleNamespace(id="k2", name="空间向量求线面角", atlas_kc_id="", subject_id=""),
    ]
    assert resolve_stem_subject_and_module(None, geom_mod, geom_kps) == ("h_math", "h_math.m7")

    # Law / humanities exclusion
    law_mod = SimpleNamespace(id="mod_law", name="正当防卫与善意取得", objective="掌握法定构成要件")
    law_kps = [
        SimpleNamespace(id="kp_law", name="正当防卫的成立要件", atlas_kc_id="", subject_id="")
    ]
    assert resolve_stem_subject_and_module(None, law_mod, law_kps) == (None, None)

    # Preserve mod_svd 1-KC invariant
    svd_mod = SimpleNamespace(id="mod_svd", name="奇异值分解", objective="掌握正交对角化与 SVD")
    svd_kps = [SimpleNamespace(id="kp_svd", name="奇异值几何意义", atlas_kc_id="", subject_id="")]
    assert resolve_stem_subject_and_module(None, svd_mod, svd_kps) == (None, None)

    # Atlas M0 cross-band prerequisite module
    m0_mod = SimpleNamespace(id="h_math.m0", name="M0: 地基快补", objective="补齐前置核心知识")
    m0_kps = [
        SimpleNamespace(
            id="j_math.m5.k6",
            atlas_kc_id="j_math.m5.k6",
            subject_id="j_math",
            name="相似图形面积比",
        ),
        SimpleNamespace(
            id="h_math.m1.k2", atlas_kc_id="h_math.m1.k2", subject_id="h_math", name="子集交并补"
        ),
        SimpleNamespace(
            id="h_math.m7.k5", atlas_kc_id="h_math.m7.k5", subject_id="h_math", name="法向量计算"
        ),
    ]
    m0_items = generate_module_stem_items(
        prog=SimpleNamespace(atlas_subject_id="h_math", name="高中数学"),
        target_mod=m0_mod,
        kps=m0_kps,
        count=5,
        zh=True,
        seed_base=55,
    )
    assert len(m0_items) == 5
    assert all(set(it["options"]) == {"A", "B", "C", "D"} for it in m0_items)


@pytest.mark.asyncio
async def test_llm_checkpoint_generation_parses_think_fenced_latex_list_options_without_rewrite_call() -> (
    None
):
    """`_generate_unseen_non_stem_items_llm` parses `<think>` + fenced + LaTeX-escaped JSON
    via `parse_json_response()`, accepts 4-element list options & kc_name/index kc_id,
    rejects off-topic KCs and `"构成要件"` boilerplate, and makes zero calls to
    `audit_and_rewrite_question_with_llm`."""
    kps = [
        SimpleNamespace(id="kp_geo_1", name="空间向量求线面角"),
        SimpleNamespace(id="kp_geo_2", name="三垂线定理应用"),
    ]

    # Raw LLM output containing <think>, fenced JSON, unescaped LaTeX backslashes,
    # 4-element list options, name-matched kc_id, index-matched kc_id, an off-topic KC,
    # and a boilerplate "构成要件" item that must be rejected.
    raw_llm_output = r"""<think>
Let me verify the geometry angle calculation carefully: \sin\theta = \frac{1}{2}.
</think>
```json
{
  "items": [
    {
      "kc_id": "kp_planets",
      "kc_name": "天文学",
      "question": "太阳系中距离太阳最近的行星是哪一颗？",
      "options": ["水星", "金星", "地球", "火星"],
      "expected_answer": "A",
      "explanation": "水星最靠近太阳。"
    },
    {
      "kc_id": "kp_geo_1",
      "kc_name": "空间向量求线面角",
      "question": "【离线自测练习】请不看讲义阐述空间向量求线面角的构成要件及反例。",
      "options": ["A. 选项一", "B. 选项二", "C. 选项三", "D. 选项四"],
      "expected_answer": "A",
      "explanation": "自查构成要件。"
    },
    {
      "kc_id": "空间向量求线面角",
      "question": "直线方向向量 $\vec{d}=(1,1,0)$ 与平面法向量 $\vec{n}=(1,0,1)$ 所成线面角 $\theta$ 满足 $\sin\theta=\frac{1}{2}$，则 $\theta$ 为：",
      "options": ["A. $30^\circ$（锐角）", "B. $60^\circ$（锐角）", "C. $45^\circ$（锐角）", "D. $150^\circ$（钝角）"],
      "expected_answer": "A",
      "explanation": "由 $\sin\theta = \frac{|\vec{d}\cdot\vec{n}|}{|\vec{d}||\vec{n}|} = \frac{1}{2}$ 得 $\theta = 30^\circ$。"
    },
    {
      "kc_id": "2",
      "question": "已知 $PA \perp$ 平面 $ABC$ 且 $AD \perp BC$ 于 $D$，则斜线 $PD$ 与 $BC$ 的位置关系是：",
      "options": ["垂直（$PD \perp BC$）", "平行（$PD \parallel BC$）", "重合（共线）", "夹角 $45^\circ$"],
      "expected_answer": "0",
      "explanation": "由三垂线定理知 $BC \perp$ 平面 $PAD$，从而 $PD \perp BC$。"
    }
  ]
}
```"""

    mock_complete = AsyncMock(return_value=raw_llm_output)
    rewrite_spy = AsyncMock(
        side_effect=AssertionError("audit_and_rewrite_question_with_llm must not be called")
    )

    with (
        patch("deeptutor.services.llm.complete", new=mock_complete),
        patch.object(card_quality, "audit_and_rewrite_question_with_llm", new=rewrite_spy),
    ):
        items = await _generate_unseen_non_stem_items_llm(
            module_name="立体几何与空间向量",
            module_objective="掌握三垂线定理与空间向量求角",
            kps=kps,
            needed=2,
            zh=True,
            is_stem=True,
        )

    assert mock_complete.await_count == 1
    assert rewrite_spy.await_count == 0
    assert len(items) == 2

    # First accepted item matched by kc_name and parsed list options
    assert items[0]["kc_id"] == "kp_geo_1"
    assert items[0]["kc_name"] == "空间向量求线面角"
    assert items[0]["options"] == {
        "A": r"$30^\circ$（锐角）",
        "B": r"$60^\circ$（锐角）",
        "C": r"$45^\circ$（锐角）",
        "D": r"$150^\circ$（钝角）",
    }
    assert items[0]["expected_answer"] == "A"
    assert items[0]["question_type"] == "single_choice"
    assert items[0]["is_unseen_transfer"] is True

    # Second accepted item matched by 1-based index "2" -> kp_geo_2 and answer "0" -> "A"
    assert items[1]["kc_id"] == "kp_geo_2"
    assert items[1]["kc_name"] == "三垂线定理应用"
    assert items[1]["options"]["A"] == r"垂直（$PD \perp BC$）"
    assert items[1]["expected_answer"] == "A"
    assert all("天文学" not in it["kc_name"] and "构成要件" not in it["question"] for it in items)


def _has_draft_note(text: str) -> bool:
    # In linear algebra 不对称 and 不对加法封闭 describe mathematical properties.
    return re.search(r"不对(?!称|加法封闭)|等等", text) is not None


@pytest.mark.parametrize(
    ("text", "has_note"),
    [
        ("对实数乘法封闭，却不对加法封闭？", False),
        ("不可以，因为它不对称", False),
        ("不对，系数应改为 2。", True),
        ("矩阵不对称。等等，重新计算。", True),
        ("不对加法封闭？不对，重写。", True),
    ],
)
def test_draft_note_detection_preserves_linear_algebra_terms(text, has_note):
    assert _has_draft_note(text) is has_note


def test_all_363_stem_templates_50_seeds_distinct_options_exact_math_and_clean_text() -> None:
    """Exhaustively verify all 363 STEM templates across 50 seeds in zh/en have:
    - 4 distinct options (zero `（误）`/`(alt)` masking)
    - zero author draft notes (`不对`/`等等`) or `**` bold markers in explanations/options
    - zero `always` giveaways in English options
    - zero `ast.BitXor` nodes in `stem_checkpoint_bank.py`
    - exact math in `_hp_m1_k3` (no `// 2` truncation) and `_hm_m2_k7` (strict IVT endpoints).
    """
    bank_path = Path(stem_checkpoint_bank.__file__)
    bank_src = bank_path.read_text(encoding="utf-8")
    assert "（误）" not in bank_src and "(alt)" not in bank_src
    tree = ast.parse(bank_src)
    bitxors = [
        ast.unparse(node)
        for node in ast.walk(tree)
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitXor)
    ]
    assert bitxors == []

    fns = sorted(
        {fn for lst in stem_checkpoint_bank._MODULE_BANK.values() for fn in lst},
        key=lambda f: f.__name__,
    )
    assert len(fns) == 391

    for fn in fns:
        for zh_flag in (True, False):
            for seed in range(50):
                item = fn(random.Random(seed), "kc_test", "KC Test", seed % 2 == 1, zh_flag)
                opts = list(item["options"].values())
                assert len(opts) == 4
                assert len({opt.strip().casefold() for opt in opts}) == 4, (
                    fn.__name__,
                    zh_flag,
                    seed,
                    opts,
                )
                joined = "\n".join([item["question"], item["explanation"], *opts])
                assert not _has_draft_note(joined), (fn.__name__, zh_flag, seed, joined)
                assert "**" not in item["explanation"], (
                    fn.__name__,
                    zh_flag,
                    seed,
                    item["explanation"],
                )
                assert all("**" not in opt for opt in opts), (fn.__name__, zh_flag, seed, opts)
                if not zh_flag:
                    assert all("always" not in opt.casefold() for opt in opts), (
                        fn.__name__,
                        seed,
                        opts,
                    )

    # Exact kinematics check for _hp_m1_k3 (v0=4, a=3, t=3 -> 4*3 + 0.5*3*9 = 25.5 m)
    seen_half_int = False
    for seed in range(30):
        kin = stem_checkpoint_bank._hp_m1_k3(random.Random(seed), "k", "k", False, False)
        m = re.search(r"v_0=(\d+).*?a=(\d+).*?t=(\d+)", kin["question"])
        assert m is not None, kin["question"]
        v0, acc, t = int(m.group(1)), int(m.group(2)), int(m.group(3))
        expected_x = v0 * t + 0.5 * acc * t * t
        if acc * t * t % 2 == 1:
            seen_half_int = True
        assert kin["options"][kin["expected_answer"]] == rf"${expected_x:g}\text{{ m}}$"
    assert seen_half_int is True

    # Exact IVT endpoint check for _hm_m2_k7 (strictly f(lo) < 0 and f(hi) > 0, never 0)
    for seed in range(30):
        ivt = stem_checkpoint_bank._hm_m2_k7(random.Random(seed), "k", "k", False, False)
        cm = re.search(r"2\^x\s*\+\s*x\s*-\s*(\d+)", ivt["question"])
        im = re.match(r"^\$\((\d+),\s*(\d+)\)\$$", ivt["options"][ivt["expected_answer"]])
        assert cm is not None and im is not None, ivt
        c_val, lo, hi = int(cm.group(1)), int(im.group(1)), int(im.group(2))
        assert (2**lo + lo - c_val) < 0
        assert (2**hi + hi - c_val) > 0


def test_resolve_stem_subject_ascii_word_boundaries() -> None:
    """Non-STEM English titles containing substrings like `ode`/`mle` must NOT hijack to STEM."""
    for title in (
        "Modern Art Appreciation",
        "Business Model Design",
        "Urban Governance Mode",
        "Hamlet Tragic Structure",
    ):
        mod = SimpleNamespace(id="mod_non_stem", name=title, objective="Analyze themes and context")
        kps = [SimpleNamespace(id="kp_1", name=title, atlas_kc_id="", subject_id="")]
        assert resolve_stem_subject_and_module(None, mod, kps) == (None, None), title

    # Actual whole-word STEM tokens still resolve accurately
    ode_mod = SimpleNamespace(
        id="mod_ode", name="Ordinary Differential Equation (ODE)", objective="Solve ODE"
    )
    assert resolve_stem_subject_and_module(None, ode_mod, []) == ("u_calc", "u_calc.m7")
    mle_mod = SimpleNamespace(
        id="mod_mle", name="Maximum Likelihood Estimation (MLE)", objective="Estimate via MLE"
    )
    assert resolve_stem_subject_and_module(None, mle_mod, []) == ("u_prob", "u_prob.m8")


def test_resolve_stem_subject_hb_b4_vs_clinical_medicine_disambiguation() -> None:
    """Clinical medicine/pharmacology/antibiotic prompts resolve to `(None, None)` while
    genuine HS-Bio HB-B4 prompts resolve to their exact `(\"h_bio\", \"h_bio.uXX\")` units."""
    clinical_medicine_prompts = (
        "临床内科：社区获得性肺炎的抗生素经验性治疗指南",
        "临床医学：重症感染抗生素降阶梯治疗方案",
        "临床药学：氨基糖苷类抗生素的耳肾毒性监测",
        "肾功能不全患者使用氨基糖苷类抗生素须调整剂量并监测血药浓度",
        "临床外科学：急性阑尾炎围手术期抗生素预防性应用",
        "外科学总论：术后切口感染细菌培养与抗生素治疗方案",
        "临床内科学：2型糖尿病病理生理学与降糖药物治疗指南",
        "临床免疫学：系统性红斑狼疮的体液免疫异常与免疫抑制治疗方案",
        "临床肿瘤学：细胞凋亡逃逸与化疗耐药治疗指南",
        "临床神经内科：突触后膜重症肌无力的免疫治疗方案",
        "临床医学：心肌缺血时ATP代谢与细胞凋亡机制",
        "临床医学：支链氨基酸在肝性脑病治疗方案中的应用",
        "临床医学：单克隆抗体在类风湿关节炎治疗中的应用",
        "临床检验：实时荧光定量PCR检测细菌耐药基因与抗生素选择",
        "临床微生物检验：血培养阳性培养基与药敏结果判读",
        "临床医学内科学：心绞痛的药理机制与禁忌证",
        "Clinical Pharmacology: Angina Treatment",
        "Internal Medicine: Empirical Antibiotic Therapy for Community-Acquired Pneumonia",
        "Clinical Pharmacy: Therapeutic Drug Monitoring for Renal Insufficiency",
    )
    for title in clinical_medicine_prompts:
        mod = SimpleNamespace(id="mod_med", name=title, objective="")
        kps = [SimpleNamespace(id="kp_med", name=title, atlas_kc_id="", subject_id="")]
        assert resolve_stem_subject_and_module(None, mod, kps) == (None, None), title

    hs_bio_prompts = (
        ("抗生素抑菌圈测定与微生物培养", ("h_bio", "h_bio.u11")),
        ("基因工程双抗筛选与临床抗生素检测", ("h_bio", "h_bio.u12")),
        ("临床糖尿病病理与血糖调节", ("h_bio", "h_bio.u08")),
        ("高中生物：单克隆抗体与肿瘤靶向治疗", ("h_bio", "h_bio.u11")),
        ("高中生物：抗生素对细菌抗药性的定向选择作用", ("h_bio", "h_bio.u07")),
        ("肺炎链球菌转化与T2噬菌体侵染实验", ("h_bio", "h_bio.u07")),
        ("性激素分级调节轴与临床化验单病变定位诊断", ("h_bio", "h_bio.u08")),
        ("高中生物：细胞凋亡与细胞坏死（病理性死亡）的区别", ("h_bio", "h_bio.u04")),
        ("高中生物：抗生素在微生物培养基中的筛选作用", ("h_bio", "h_bio.u11")),
    )
    for title, expected in hs_bio_prompts:
        mod = SimpleNamespace(id="mod_bio", name=title, objective="")
        kps = [SimpleNamespace(id="kp_bio", name=title, atlas_kc_id="", subject_id="")]
        assert resolve_stem_subject_and_module(None, mod, kps) == expected, title


@pytest.mark.asyncio
async def test_checkpoint_normalization_integer_zero_parens_and_facade_monkeypatch() -> None:
    """Verify:
    - `_normalize_checkpoint_answer` matches option values BEFORE `0..3` index fallback
    - `_normalize_checkpoint_options` strips `(A) ` / `（B） ` / `(C)` prefixes
    - integer `expected_answer: 0` is preserved (not dropped by truthiness `or`)
    - `patch.object(closed_loop_engine, "_call_llm_json", ...)` intercepts checkpoint LLM calls
    """
    assert _normalize_checkpoint_answer("1", {"A": "$3$", "B": "$2$", "C": "1", "D": "$0$"}) == "C"
    assert _normalize_checkpoint_options(["(A) $1$", "（B） $2$", "(C)$3$", "D、$4$"]) == {
        "A": "$1$",
        "B": "$2$",
        "C": "$3$",
        "D": "$4$",
    }

    kps = [SimpleNamespace(id="kp_1", name="极限计算")]
    facade_mock = AsyncMock(
        return_value=json.dumps(
            {
                "items": [
                    {
                        "kc_id": "kp_1",
                        "question": r"计算 $\lim_{x\to 0} \frac{\sin(2x)}{x}$ 的值：",
                        "options": ["(A) $2$", "（B） $1$", "(C)$0$", "D、$4$"],
                        "expected_answer": 0,
                        "explanation": r"由重要极限 $\lim_{t\to 0}\frac{\sin t}{t}=1$ 得 $2$。",
                    }
                ]
            },
            ensure_ascii=False,
        )
    )
    complete_spy = AsyncMock(
        side_effect=AssertionError("complete() must not run when _call_llm_json is patched")
    )

    with (
        patch.object(closed_loop_engine, "_call_llm_json", new=facade_mock),
        patch("deeptutor.services.llm.complete", new=complete_spy),
    ):
        items = await _generate_unseen_non_stem_items_llm(
            module_name="函数与极限",
            module_objective="掌握重要极限计算",
            kps=kps,
            needed=1,
            zh=True,
            is_stem=True,
        )

    assert facade_mock.await_count == 1
    assert complete_spy.await_count == 0
    assert len(items) == 1
    assert items[0]["expected_answer"] == "A"
    assert items[0]["options"] == {"A": "$2$", "B": "$1$", "C": "$0$", "D": "$4$"}
