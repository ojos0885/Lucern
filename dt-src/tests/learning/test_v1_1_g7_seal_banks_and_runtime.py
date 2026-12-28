"""Track T4 G7-Seal tests: clean h_math stems, 2 fixed bank options, A/B/C/D choice normalization, and diagram_svg suppression/priority."""

from __future__ import annotations

import json
from pathlib import Path
import random
import subprocess
import sys

import pytest

from deeptutor.learning.atlas import offline_tutor_store
from deeptutor.learning.atlas.loader import get_atlas_registry
from deeptutor.learning.storage import LearningStore
from deeptutor.services.practice import step_scaffold_runtime as rt_mod
from deeptutor.services.practice.step_scaffold_runtime import (
    StepScaffoldRuntime,
    _sanitize_choice_option_text,
    _shuffle_choice_dict,
)

_TESTS_DIR = Path(__file__).resolve().parents[1]
_DT_SRC = _TESTS_DIR.parent
_BANKS_DIR = _DT_SRC / "deeptutor" / "learning" / "atlas" / "banks"
_HMATH_BANKS_DIR = _BANKS_DIR / "h_math"
_HPHYS_BANKS_DIR = _BANKS_DIR / "h_phys"
_CLEAN_SCRIPT = _DT_SRC / "scripts" / "clean_hmath_boilerplate_stems.py"


def _make_runtime(tmp_path: Path) -> StepScaffoldRuntime:
    return StepScaffoldRuntime(
        learning_store=LearningStore(root=tmp_path / "learn"),
        cognition_db_path=tmp_path / "cog.db",
    )


def test_clean_hmath_boilerplate_stems_verify_only_and_u05_clean_stems() -> None:
    for unit_path in sorted(_HMATH_BANKS_DIR.glob("u*.json")):
        data = json.loads(unit_path.read_text(encoding="utf-8"))
        for spec in data.get("specs") or []:
            stem = str(spec.get("stem_zh_template") or "")
            assert "基准参数" not in stem, f"{spec.get('sub_kc_id')} still has 基准参数"
            assert "规范处理方式" not in stem, f"{spec.get('sub_kc_id')} still has 规范处理方式"

    proc = subprocess.run(
        [sys.executable, str(_CLEAN_SCRIPT), "--verify-only"],
        cwd=str(_DT_SRC.parent),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert proc.returncode == 0, f"stdout={proc.stdout}\nstderr={proc.stderr}"
    assert "boilerplate_stem_hits=0" in proc.stdout

    reg = get_atlas_registry()
    for seed in range(8):
        spec = reg.get_sub_kc_bank_spec("h_math.u05.t06.s1", seed=seed)
        assert spec is not None
        assert "基准参数" not in spec.stem_zh
        assert "规范处理方式" not in spec.stem_zh
        assert "错" not in spec.stem_zh
        assert "漏" not in spec.stem_zh
        assert "余弦定理" in spec.stem_zh


def test_two_broken_options_fixed_and_end_to_end_grading(tmp_path: Path) -> None:
    u07 = json.loads((_HMATH_BANKS_DIR / "u07.json").read_text(encoding="utf-8"))
    math_spec = next(sp for sp in u07["specs"] if sp.get("sub_kc_id") == "h_math.u07.t01.s2")
    math_s1 = math_spec["steps"][0]
    assert "S = (√2/4) · S'" in math_s1["options"]
    assert "S = · S'" not in math_s1["options"]
    assert math_s1["distractor_misconceptions"]["S = (√2/4) · S'"] == "hm_oblique_draw_area_ratio"
    assert "S = · S'" not in math_s1["distractor_misconceptions"]
    assert "更小，S = (√2/4)·S'" in math_s1["hints"][1]["sub_options"]
    assert "更小，S =·S'" not in math_s1["hints"][1]["sub_options"]

    u12 = json.loads((_HPHYS_BANKS_DIR / "u12.json").read_text(encoding="utf-8"))
    phys_spec = next(sp for sp in u12["specs"] if sp.get("sub_kc_id") == "h_phys.u12.t01.s2")
    phys_s1 = phys_spec["steps"][0]
    expected_phys_opt = "V_mol = M/ρ，单个分子体积 V0 = M/(ρ·N_A)"
    # Current packs store the complete formula behind a choice key. Keep the
    # old plain-text sanitizer assertion below for already-installed packs.
    expected_formula = r"$V_m=M/\rho$，$V_0=M/(\rho N_A)$"
    wrong_formula = r"$V_m=M\rho$，$V_0=M\rho/N_A$"
    assert phys_s1["options"][phys_s1["expected_answer"]] == expected_formula
    assert len(set(phys_s1["options"].values())) == 4
    assert "V_mol = M/ρ，单个分子体积 V0 = M/" not in phys_s1["options"].values()

    assert _sanitize_choice_option_text("S = (√2/4) · S'") == "S = (√2/4) · S'"
    assert (
        _sanitize_choice_option_text("V_mol = M/ρ，单个分子体积 V0 = M/(ρ·N_A)")
        == expected_phys_opt
    )
    assert _sanitize_choice_option_text("答案（正确答案）") == "答案"
    assert _sanitize_choice_option_text("答案 (wrong sign)") == "答案"
    assert _sanitize_choice_option_text("S = 2 · S' [误区: 错因]") == "S = 2 · S'"

    runtime = _make_runtime(tmp_path)

    sess_math = runtime.start_session(
        path_id="p_math", atlas_kc_id="h_math.u07.t01.s2", mode="L1", seed=0
    )
    assert "S = (√2/4) · S'" in sess_math["steps"][0]["options"]
    runtime.request_hint(
        session_id=sess_math["session_id"],
        step_id=sess_math["steps"][0]["step_id"],
        level=1,
    )
    hint2 = runtime.request_hint(
        session_id=sess_math["session_id"],
        step_id=sess_math["steps"][0]["step_id"],
        level=2,
    )
    assert "更小，S = (√2/4)·S'" in hint2["sub_options"]
    res_math_wrong = runtime.submit_step(
        session_id=sess_math["session_id"],
        step_id=sess_math["steps"][0]["step_id"],
        answer="S = (√2/4) · S'",
    )
    assert res_math_wrong["is_correct"] is False
    assert res_math_wrong["misconception_code"] == "hm_oblique_draw_area_ratio"
    res_math_ok = runtime.submit_step(
        session_id=sess_math["session_id"],
        step_id=sess_math["steps"][0]["step_id"],
        answer="S = 2√2 · S'",
    )
    assert res_math_ok["is_correct"] is True

    sess_phys = runtime.start_session(
        path_id="p_phys", atlas_kc_id="h_phys.u12.t01.s2", mode="L1", seed=0
    )
    choices = sess_phys["steps"][0]["options"]
    assert set(choices) == set("ABCD")
    assert set(choices.values()) == set(phys_s1["options"].values())
    keys = {text: key for key, text in choices.items()}
    res_phys_wrong = runtime.submit_step(
        session_id=sess_phys["session_id"],
        step_id=sess_phys["steps"][0]["step_id"],
        answer=keys[wrong_formula],
    )
    assert res_phys_wrong["is_correct"] is False
    assert res_phys_wrong["misconception_code"] == "hp_si_base_unit_mix"
    res_phys_ok = runtime.submit_step(
        session_id=sess_phys["session_id"],
        step_id=sess_phys["steps"][0]["step_id"],
        answer=keys[expected_formula],
    )
    assert res_phys_ok["is_correct"] is True


def test_shuffle_choice_dict_normalizes_non_letter_keys_and_j_chem_u09(tmp_path: Path) -> None:
    opts = {
        "opt_ok": "软塑料瓶",
        "opt_w1": "气球",
        "opt_w2": "喷泉",
        "opt_w3": "传感器",
    }
    dms = {
        "opt_w1": "jc_exp_control_var_missing",
        "opt_w2": "jc_co2_alkali_pressure_proof",
        "opt_w3": "jc_other_err",
    }
    new_opts, new_exp, new_dm, kmap = _shuffle_choice_dict(opts, "opt_ok", dms, random.Random(42))
    assert list(new_opts.keys()) == ["A", "B", "C", "D"]
    assert new_exp in {"A", "B", "C", "D"}
    assert new_opts[new_exp] == "软塑料瓶"
    assert set(new_dm.keys()) == {"A", "B", "C", "D"} - {new_exp}
    assert kmap[new_exp] == "opt_ok"

    runtime = _make_runtime(tmp_path)
    sess = runtime.start_session(
        path_id="p_jchem", atlas_kc_id="j_chem.u09.t04.s3", mode="L1", seed=0
    )
    # A two-choice prerequisite now precedes the four paired observations.
    _state, prepared_spec, _extra = runtime._sessions[sess["session_id"]]
    assert len(sess["steps"]) == len(prepared_spec.steps) == 2
    for rendered, step, letters in zip(
        sess["steps"], prepared_spec.steps, ("AB", "ABCD"), strict=True
    ):
        assert list(rendered["options"]) == list(letters)
        expected = step.expected_answer
        assert expected in letters and rendered["options"][expected] == step.options[expected]
        assert set(step.distractor_misconceptions) == set(letters) - {expected}
        for letter in letters:
            if letter == expected:
                continue
            result = runtime.submit_step(
                session_id=sess["session_id"],
                step_id=step.step_id,
                answer=letter,
            )
            assert result["is_correct"] is False
            assert result["misconception_code"] == step.distractor_misconceptions[letter]
        result = runtime.submit_step(
            session_id=sess["session_id"],
            step_id=step.step_id,
            answer=expected,
        )
        assert result["is_correct"] is True


def test_runtime_suppresses_diagram_svg_with_visualizer_html_and_prioritizes_diagram_v2(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runtime = _make_runtime(tmp_path)
    base_spec = runtime.registry.get_sub_kc_bank_spec("h_math.u05.t06.s1", seed=0)
    assert base_spec is not None

    warm_v2_svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 420 260" data-g7="v2">'
        '<rect x="0" y="0" width="420" height="260" fill="#FAF8F5"/>'
        '<polygon points="80,200 320,200 200,80" fill="none" stroke="#2A2622" stroke-width="2"/>'
        '<circle cx="200" cy="80" r="4" fill="#C05A2B"/>'
        '<line x1="200" y1="80" x2="200" y2="200" stroke="#2E6B5E" stroke-width="1.5"/>'
        '<text x="24" y="32" fill="#2A2622" font-size="14">V2 Warm Paper</text>'
        "</svg>"
    )
    inline_bank_svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 420 260" data-legacy="inline">'
        '<rect x="0" y="0" width="420" height="260" fill="#FAF8F5"/>'
        '<polygon points="70,210 340,210 210,70" fill="none" stroke="#2A2622" stroke-width="2"/>'
        '<circle cx="210" cy="70" r="4" fill="#2A2622"/>'
        '<line x1="70" y1="210" x2="210" y2="140" stroke="#2A2622" stroke-width="1.5"/>'
        '<line x1="340" y1="210" x2="210" y2="140" stroke="#2A2622" stroke-width="1.5"/>'
        '<text x="24" y="32" fill="#2A2622" font-size="14">Inline Spec</text>'
        "</svg>"
    )
    assert offline_tutor_store.validate_diagram_v2_visual_quality(warm_v2_svg)[0]
    assert offline_tutor_store.validate_diagram_v2_visual_quality(inline_bank_svg)[0]
    spec_with_inline = base_spec.model_copy(update={"diagram_svg": inline_bank_svg})
    monkeypatch.setattr(runtime.registry, "get_sub_kc_bank_spec", lambda *a, **kw: spec_with_inline)
    monkeypatch.setattr(offline_tutor_store, "get_variant_specs", lambda *a, **kw: [])

    # 1) When visualizer_html is non-empty, diagram_svg MUST be ""
    monkeypatch.setattr(
        rt_mod,
        "_render_step_visualizer",
        lambda *a, **kw: (
            "<html><head><title>Demo</title></head><body><div>OK</div></body></html>",
            {},
        ),
    )
    monkeypatch.setattr(
        offline_tutor_store,
        "get_diagram_v2",
        lambda *a, **kw: {"rendered_svg": warm_v2_svg},
    )
    sess_vis = runtime.start_session(
        path_id="p_vis", atlas_kc_id="h_math.u05.t06.s1", mode="L1", seed=0
    )
    assert sess_vis["visualizer_html"].strip() != ""
    assert sess_vis["diagram_svg"] == ""

    # 2) When visualizer_html is empty, get_diagram_v2 takes precedence over inline spec.diagram_svg
    monkeypatch.setattr(rt_mod, "_render_step_visualizer", lambda *a, **kw: ("", {}))
    sess_v2 = runtime.start_session(
        path_id="p_v2", atlas_kc_id="h_math.u05.t06.s1", mode="L1", seed=0
    )
    assert sess_v2["visualizer_html"] == ""
    assert "V2 Warm Paper" in sess_v2["diagram_svg"]
    assert "Inline Spec" not in sess_v2["diagram_svg"]

    # 3) Only if get_diagram_v2 is absent does valid inline spec.diagram_svg act as fallback
    monkeypatch.setattr(offline_tutor_store, "get_diagram_v2", lambda *a, **kw: None)
    sess_fb = runtime.start_session(
        path_id="p_fb", atlas_kc_id="h_math.u05.t06.s1", mode="L1", seed=0
    )
    assert "Inline Spec" in sess_fb["diagram_svg"]

    # 4) Low-primitive / legacy inline spec.diagram_svg is blocked when get_diagram_v2 is absent
    low_prim_svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 360 220">'
        '<rect x="0" y="0" width="360" height="220" fill="#FAF8F5"/>'
        '<line x1="40" y1="180" x2="300" y2="60" stroke="currentColor" stroke-width="2"/>'
        "</svg>"
    )
    spec_low = base_spec.model_copy(update={"diagram_svg": low_prim_svg})
    monkeypatch.setattr(runtime.registry, "get_sub_kc_bank_spec", lambda *a, **kw: spec_low)
    sess_blocked = runtime.start_session(
        path_id="p_blk", atlas_kc_id="h_math.u05.t06.s1", mode="L1", seed=0
    )
    assert sess_blocked["diagram_svg"] == ""
