"""Blocking invariants and behavior tests for multi-edition textbook chapter views."""

from __future__ import annotations

import subprocess
import sys

import pytest

from deeptutor.learning.atlas import (
    list_all_editions,
    list_editions,
    load_edition_view,
    locate_sub_kc_in_edition,
    project_curriculum_outline,
    project_sub_kc_order,
    resolve_edition_id,
    validate_all_edition_views,
)

EXPECTED_SUBJECTS = {
    "h_bio",
    "h_chem",
    "h_math",
    "h_phys",
    "j_chem",
    "j_math",
    "j_phys",
    "u_calc",
    "u_linalg",
    "u_prob",
}


def test_all_10_subjects_have_valid_bijective_edition_views() -> None:
    catalog = list_all_editions()
    assert set(catalog.keys()) == EXPECTED_SUBJECTS

    total_views = sum(len(items) for items in catalog.values())
    assert total_views == 30
    for sid, items in catalog.items():
        assert len(items) >= 2, f"{sid} must provide default + at least 1 alternate edition"
        assert items[0]["is_default"] is True, f"{sid} default edition must sort first"

    failures = validate_all_edition_views()
    assert failures == {}, f"Edition view invariant failures: {failures}"


def test_authentic_textbook_reordering_across_key_editions() -> None:
    # 1. h_math/bnu_2019 puts 统计 & 概率 in 必修第一册 before 三角函数 in 必修第二册,
    #    and 解析几何 before 空间向量 in 选必一.
    bnu_stat = locate_sub_kc_in_edition("h_math", "h_math.u08.t01.s1", "bnu_2019")
    bnu_trig = locate_sub_kc_in_edition("h_math", "h_math.u04.t01.s1", "bnu_2019")
    bnu_line = locate_sub_kc_in_edition("h_math", "h_math.u10.t01.s1", "bnu_2019")
    bnu_svec = locate_sub_kc_in_edition("h_math", "h_math.u09.t01.s1", "bnu_2019")
    assert bnu_stat and bnu_trig and bnu_line and bnu_svec
    assert bnu_stat["volume_id"] == "compulsory_1"
    assert bnu_stat["position_index"] < bnu_trig["position_index"]
    assert bnu_line["position_index"] < bnu_svec["position_index"]

    # 2. h_math/pep_b_2019 has 4 compulsory volumes + 3 selective volumes and puts
    #    排列组合概率 (selective_2) before 数列与导数 (selective_3).
    pep_b = load_edition_view("h_math", "pep_b_2019")
    assert len(pep_b["volumes"]) == 7
    pepb_comb = locate_sub_kc_in_edition("h_math", "h_math.u14.t01.s1", "pep_b_2019")
    pepb_seq = locate_sub_kc_in_edition("h_math", "h_math.u12.t01.s1", "pep_b_2019")
    assert pepb_comb and pepb_seq
    assert pepb_comb["volume_id"] == "selective_2"
    assert pepb_seq["volume_id"] == "selective_3"
    assert pepb_comb["position_index"] < pepb_seq["position_index"]

    # 3. j_math/bnu_2024 opens Grade 7A with 丰富的图形世界 and opens Grade 8A with 勾股定理.
    bnu_j_order = project_sub_kc_order("j_math", "bnu_2024")
    assert bnu_j_order[0].startswith("j_math.u02.t01.")
    bnu_pyth = locate_sub_kc_in_edition("j_math", "j_math.u08.t05.s1", "bnu_2024")
    assert bnu_pyth and bnu_pyth["volume_id"] == "grade8_a" and bnu_pyth["chapter_id"] == "ch01"

    # 4. h_phys/luke_2019 starts Compulsory 2 with 功与机械能 before 抛体运动;
    #    h_phys/huke_2019 puts 机械能 before 万有引力.
    luke_energy = locate_sub_kc_in_edition("h_phys", "h_phys.u05.t01.s1", "luke_2019")
    luke_proj = locate_sub_kc_in_edition("h_phys", "h_phys.u04.t01.s1", "luke_2019")
    assert luke_energy and luke_proj and luke_energy["position_index"] < luke_proj["position_index"]

    huke_energy = locate_sub_kc_in_edition("h_phys", "h_phys.u05.t01.s1", "huke_2019")
    huke_grav = locate_sub_kc_in_edition("h_phys", "h_phys.u04.t09.s1", "huke_2019")
    assert huke_energy and huke_grav and huke_energy["position_index"] < huke_grav["position_index"]

    # 5. j_phys/suke_2024 opens Grade 8A with 声现象 and places 机械运动 at the end of Grade 8A;
    #    j_phys/huke_2024 puts 物态变化 in Grade 9 Ch.12.
    suke_sound = locate_sub_kc_in_edition("j_phys", "j_phys.u02.t01.s1", "suke_2024")
    suke_motion = locate_sub_kc_in_edition("j_phys", "j_phys.u01.t01.s1", "suke_2024")
    assert suke_sound and suke_motion and suke_sound["position_index"] < suke_motion["position_index"]
    huke_phase = locate_sub_kc_in_edition("j_phys", "j_phys.u03.t01.s1", "huke_2024")
    assert huke_phase and huke_phase["volume_id"] == "grade9_full"

    # 6. u_calc/stewart_9e places Infinite Series BEFORE Multivariable Calculus.
    stewart_series = locate_sub_kc_in_edition("u_calc", "u_calc.u12.t01.s1", "stewart_9e")
    stewart_multi = locate_sub_kc_in_edition("u_calc", "u_calc.u09.t01.s1", "stewart_9e")
    assert stewart_series and stewart_multi
    assert stewart_series["position_index"] < stewart_multi["position_index"]

    # 7. u_linalg/strang_5e teaches Matrices/Elimination & Orthogonality BEFORE Determinants & Eigenvalues.
    strang_orth = locate_sub_kc_in_edition("u_linalg", "u_linalg.u06.t01.s1", "strang_5e")
    strang_det = locate_sub_kc_in_edition("u_linalg", "u_linalg.u01.t01.s1", "strang_5e")
    assert strang_orth and strang_det
    assert strang_orth["position_index"] < strang_det["position_index"]


@pytest.mark.parametrize(
    ("subject_id", "query", "expected"),
    [
        ("h_math", None, "pep_a_2019"),
        ("h_math", "北师大版", "bnu_2019"),
        ("h_math", "人教 B", "pep_b_2019"),
        ("h_math", "苏教", "sujiao_2019"),
        ("j_math", "华师大", "ecnu_2024"),
        ("j_math", "浙教版", "zhejiao_2024"),
        ("h_phys", "鲁科", "luke_2019"),
        ("j_phys", "苏科版", "suke_2024"),
        ("h_chem", "鲁科版", "luke_2019"),
        ("j_chem", "沪教", "hujiao_2024"),
        ("h_bio", "浙科", "zheke_2019"),
        ("u_calc", "Stewart", "stewart_9e"),
        ("u_calc", "考研数一", "kaoyan_math1"),
        ("u_linalg", "Strang", "strang_5e"),
        ("u_prob", "Ross", "ross_10e"),
        ("h_math", "nonexistent_publisher", "pep_a_2019"),
    ],
)
def test_alias_resolution_and_default_fallback(
    subject_id: str, query: str | None, expected: str
) -> None:
    assert resolve_edition_id(subject_id, query) == expected


def test_path_traversal_and_unknown_inputs_fail_closed() -> None:
    with pytest.raises(ValueError):
        load_edition_view("../subjects", "pep_a_2019")
    with pytest.raises(ValueError):
        load_edition_view("h_math", "../../curriculum_plan")
    with pytest.raises(KeyError):
        resolve_edition_id("h_math", "definitely_unknown", strict=True)
    with pytest.raises(KeyError):
        resolve_edition_id("unknown_subject", None)


def test_curriculum_outline_projection_and_defensive_copies() -> None:
    order = project_sub_kc_order("h_math", "bnu_2019")
    completed = set(order[:10])
    outline = project_curriculum_outline("h_math", "bnu_2019", completed_sub_kc_ids=completed)

    assert outline["subject_id"] == "h_math"
    assert outline["edition_id"] == "bnu_2019"
    assert outline["total_sub_kcs"] == len(order) == 454
    assert outline["completed_sub_kcs"] == 10
    assert outline["next_sub_kc_id"] == order[10]
    assert outline["progress_pct"] == round((10 / 454) * 100.0, 1)

    # Mutating returned copies must never corrupt cached edition views or catalog lists.
    view_copy = load_edition_view("h_math", "bnu_2019")
    view_copy["volumes"].clear()
    fresh_copy = load_edition_view("h_math", "bnu_2019")
    assert len(fresh_copy["volumes"]) == 4

    editions = list_editions("h_math")
    editions.clear()
    assert len(list_editions("h_math")) == 4


def test_edition_views_cold_start_loads_zero_heavy_modules() -> None:
    code = (
        "import sys; "
        "import deeptutor.learning.atlas.edition_views as ev; "
        "assert len(ev.list_all_editions()) == 10; "
        "heavy = [m for m in ('torch','numpy','scipy','sympy','pandas','cv2','fitz','transformers') if m in sys.modules]; "
        "assert not heavy, f'Heavy modules loaded: {heavy}'"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout
