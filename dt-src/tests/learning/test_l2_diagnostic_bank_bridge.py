"""Permanent blocking regressions for the L2 diagnostic -> calibrated L3 unit bank bridge."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re

from deeptutor.learning.atlas import diagnostic_templates as dt
from deeptutor.learning.atlas import get_atlas_registry, render_diagnostic_item
from deeptutor.learning.atlas.choice_sanitizer import detect_option_spoiler_leak
from deeptutor.learning.atlas.invariants import _CLEANED_SUBJECTS
from deeptutor.learning.stem_placement import select_next_kc, start_placement_session
from deeptutor.services.practice.misconceptions import MISCONCEPTION_TAXONOMY


def test_cleaned_8_subjects_zero_cross_topic_subject_fallback_and_unique_stems() -> None:
    """All 8 calibrated subjects must have 0% `_SUBJECT_GENERATORS` fallback and 100% unique stems."""
    reg = get_atlas_registry()
    fb_hits: list[tuple[str, str]] = []
    orig_gens = dict(dt._SUBJECT_GENERATORS)
    try:
        for sid, fn in list(orig_gens.items()):
            def _wrap(f=fn, s=sid):
                def _inner(*args, **kwargs):
                    fb_hits.append((s, str(args[2] if len(args) > 2 else "")))
                    return f(*args, **kwargs)
                return _inner
            dt._SUBJECT_GENERATORS[sid] = _wrap()

        for sid in sorted(_CLEANED_SUBJECTS):
            kcs = list(reg.iter_subject_kcs(sid))
            assert kcs, f"Expected non-empty KCs for {sid}"
            seen_stems: dict[str, str] = {}
            for kc in kcs:
                item = reg.render_diagnostic_item(kc.diagnostic_template_id, seed=0)
                assert item.atlas_kc_id == kc.atlas_kc_id
                assert set(item.options.keys()) == {"A", "B", "C", "D"}
                assert item.correct_answer in item.options
                assert len({v.strip().casefold() for v in item.options.values()}) == 4, kc.atlas_kc_id

                norm_stem = re.sub(r"^【[^】]+】", "", item.prompt_zh).strip()
                assert norm_stem, f"Empty stem on {kc.atlas_kc_id}"
                assert norm_stem not in seen_stems, (
                    f"Duplicate L2 diagnostic stem in {sid}: "
                    f"{seen_stems[norm_stem]} vs {kc.atlas_kc_id} -> {norm_stem!r}"
                )
                seen_stems[norm_stem] = kc.atlas_kc_id

                choices = [item.options[letter] for letter in ("A", "B", "C", "D")]
                corr_idx = "ABCD".index(item.correct_answer)
                assert not detect_option_spoiler_leak(choices, corr_idx, lang="zh"), kc.atlas_kc_id
                for mcode in item.distractor_misconceptions.values():
                    assert mcode in MISCONCEPTION_TAXONOMY
                    assert MISCONCEPTION_TAXONOMY[mcode].get("track") == "stem"
    finally:
        dt._SUBJECT_GENERATORS.update(orig_gens)

    cleaned_fb = [hit for hit in fb_hits if hit[0] in _CLEANED_SUBJECTS]
    assert not cleaned_fb, f"Unexpected cross-topic fallback in cleaned subjects: {cleaned_fb[:10]}"


def test_previously_cross_topic_kcs_now_render_topic_exact_items() -> None:
    """Spot-check KCs that previously fell back to unrelated hardcoded subject questions."""
    # h_phys.u01.t01.s1 ("质点与参考系") previously asked Faraday's Law
    phys = render_diagnostic_item("diag.h_phys.u01.t01.s1", seed=0)
    assert phys.template_quality == "dedicated"
    assert "法拉第" not in phys.prompt_zh and "磁通量" not in phys.prompt_zh
    assert "质点" in phys.prompt_zh or "参考系" in phys.prompt_zh

    # u_calc.u01.t01.s1 ("函数四性与反函数") previously asked derivative of sin(3x)
    calc = render_diagnostic_item("diag.u_calc.u01.t01.s1", seed=0)
    assert calc.template_quality == "dedicated"
    assert "sin(3x)" not in calc.prompt_zh and "求导" not in calc.prompt_zh
    assert "单调" in calc.prompt_zh or "函数" in calc.prompt_zh

    # h_math.u01.t01.s1 ("集合互异性") previously asked domain of sqrt(x-4)
    hmath = render_diagnostic_item("diag.h_math.u01.t01.s1", seed=0)
    assert hmath.template_quality == "dedicated"
    assert "定义域" not in hmath.prompt_zh
    assert "集" in hmath.prompt_zh

    # Numeric 2-distractor physics KC derives a clean same-unit 3rd distractor (no raw \Omega)
    res_item = render_diagnostic_item("diag.h_phys.u07.t01.s2", seed=0)
    assert res_item.template_quality == "dedicated"
    assert set(res_item.options.keys()) == {"A", "B", "C", "D"}
    for opt in res_item.options.values():
        assert r"\Omega" not in opt
        assert "(alt" not in opt and "-(" not in opt
        assert "Ω" in opt


def test_fail_closed_placeholder_guard_rejects_broken_template_vars() -> None:
    """Unexpanded template variables must be rejected while valid LaTeX shorthand passes."""
    assert dt._has_unexpanded_bank_placeholder(r"{coeff_a}\text{H}_2 + {coeff_b}\text{O}_2")
    assert dt._has_unexpanded_bank_placeholder("反应类型为 {type}。")
    assert dt._has_unexpanded_bank_placeholder("{w3} 点燃")
    assert dt._has_unexpanded_bank_placeholder(r"$\_text{Ca(OH)}_2$")
    assert dt._has_unexpanded_bank_placeholder(r"$_text{HCl}$")

    # Valid LaTeX shorthand must NOT be falsely rejected
    assert not dt._has_unexpanded_bank_placeholder(r"计算 $\frac1{6}$ 与 $\frac{x^2-1}{x-1}$。")
    assert not dt._has_unexpanded_bank_placeholder(r"求 $\sum_{k=1}^{2}\frac1{k(k+2)}$。")
    assert not dt._has_unexpanded_bank_placeholder(r"$\Delta H_{\text{合成}}$")


def test_standalone_and_registry_render_diagnostic_item_agree() -> None:
    """Standalone `render_diagnostic_item` and `AtlasRegistry.render_diagnostic_item` must match."""
    reg = get_atlas_registry()
    for kid in (
        "h_phys.u01.t01.s1",
        "h_phys.u01.t07.s3",
        "h_math.u01.t01.s1",
        "h_bio.u01.t01.s1",
        "u_calc.u01.t01.s1",
        "j_math.u01.t01.s1",
        "j_phys.u01.t04.s3",
    ):
        a = render_diagnostic_item(f"diag.{kid}", seed=5)
        b = reg.render_diagnostic_item(f"diag.{kid}", seed=5)
        assert a == b, f"Mismatch between standalone and registry render for {kid}"


def test_select_next_kc_strictly_prefers_dedicated_over_generic_when_available(
    tmp_path: Path,
) -> None:
    """`select_next_kc` must never pick a generic KC while dedicated KCs remain in pool."""

    @dataclass
    class _Subj:
        subject_id: str
        name_zh: str
        name_en: str = ""

    @dataclass
    class _KC:
        atlas_kc_id: str
        subject_id: str
        module_id: str
        grade_band: str
        name_zh: str
        kp_type: str = "procedure"
        prerequisite_ids: tuple[str, ...] = ()
        placement_anchor: bool = True
        diagnostic_template_id: str = ""
        verifier_plugin: str = "math_school"
        template_quality: str = "generic"

    class _Reg:
        atlas_path = Path("synthetic.json")

        def __init__(self) -> None:
            self.subjects = {"demo": _Subj("demo", "示例")}
            # Generic hub has 2 children (higher raw entropy gain if unfiltered)
            self.kcs = {
                "demo.m1.gen_hub": _KC("demo.m1.gen_hub", "demo", "demo.m1", "high_school", "泛型枢纽", template_quality="generic"),
                "demo.m1.gen_c1": _KC("demo.m1.gen_c1", "demo", "demo.m1", "high_school", "泛型子1", prerequisite_ids=("demo.m1.gen_hub",), template_quality="generic"),
                "demo.m1.gen_c2": _KC("demo.m1.gen_c2", "demo", "demo.m1", "high_school", "泛型子2", prerequisite_ids=("demo.m1.gen_hub",), template_quality="generic"),
                "demo.m2.ded_leaf": _KC("demo.m2.ded_leaf", "demo", "demo.m2", "high_school", "专属叶点", template_quality="dedicated"),
            }

        def get_subject(self, sid: str) -> _Subj:
            return self.subjects[sid]

        def get_kc(self, kid: str) -> _KC:
            return self.kcs[kid]

        def iter_subject_kcs(self, sid: str) -> list[_KC]:
            return list(self.kcs.values())

        def get_external_prereqs(self, sid: str, max_hops: int = 2) -> list[_KC]:
            return []

        def render_diagnostic_item(self, tid: str, seed: int = 0) -> dict[str, object]:
            kid = tid.removeprefix("diag.")
            kc = self.kcs[kid]
            return {
                "atlas_kc_id": kid,
                "template_id": tid,
                "template_quality": kc.template_quality,
                "question_type": "choice",
                "prompt_zh": f"Q {kc.name_zh}",
                "options": {"A": "ok", "B": "w1", "C": "w2", "D": "w3"},
                "correct_answer": "A",
                "distractor_misconceptions": {"B": "sign_inversion", "C": "formula_misapplied", "D": "converse_confusion"},
            }

    reg = _Reg()
    session, _ = start_placement_session("demo", registry=reg, store_dir=tmp_path)
    # Must pick the dedicated leaf even though gen_hub has more children!
    assert select_next_kc(session) == "demo.m2.ded_leaf"

    # Once dedicated KCs are exhausted, cleanly falls back to remaining generic pool
    session.asked_kc_ids.append("demo.m2.ded_leaf")
    nxt = select_next_kc(session)
    assert nxt in {"demo.m1.gen_hub", "demo.m1.gen_c1", "demo.m1.gen_c2"}
