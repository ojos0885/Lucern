"""Exercise the real parameter bindings and student-facing V8 readouts."""

from __future__ import annotations

import json
from pathlib import Path
import re

import pytest

from deeptutor.learning.atlas.html_templates import render_visualizer_template
from deeptutor.learning.atlas.kit_v2.param_schemas import validate_params_strict
from tests.learning.test_v1_1_g1_kit_and_diagram_fixes import _exec_single_template

_UNITS = Path(__file__).resolve().parents[2] / "deeptutor/learning/atlas/subjects/h_phys/units"
_METERS = "phys_wheatstone_halfdeflect_v1"
_CIRCUITS = "phys_circuit_ohm_v1"


def test_course_opens_the_requested_instrument_and_preserves_the_default_dc_panel():
    panels = {}
    for unit in ("u07", "u11"):
        for item in json.loads((_UNITS / f"{unit}.json").read_text(encoding="utf-8"))["sub_kcs"]:
            vb = item["visualizer_binding"]
            topic = item["topic_id"].split(".")[-1]
            params = vb["default_params"]
            key = item["sub_kc_id"]
            if unit == "u07" and topic in {"t03", "t04", "t10"}:
                assert vb["template_id"] == _METERS, key
                assert validate_params_strict(_METERS, params) == []
                prefix = {"t03": "range_", "t04": "va_", "t10": "emf_"}[topic]
                assert params["mode"].startswith(prefix)
                group, value = "met-connection", params["mode"]
            elif unit == "u11" and topic in {"t01", "t02", "t03", "t04", "t05", "t06"}:
                group, value = "cir-study", "ac"
            elif unit == "u07" and topic == "t02":
                group, value = "cir-study", "gauge"
            else:
                continue
            panels[key] = value
            html = render_visualizer_template(vb["template_id"], params)
            assert _pressed(html, group) == value, key
            if group == "cir-study":
                assert validate_params_strict(_CIRCUITS, params) == []
            if key == "h_phys.u07.t02.s3":
                assert _pressed(html, "g-rule") == "screw"
            if key == "h_phys.u11.t03.s2":
                assert _pressed(html, "ac-load") == "half"
            if unit == "u11" and topic == "t04":
                assert _pressed(html, "ac-load") == "open"
    assert len(panels) == 35
    assert _pressed(render_visualizer_template(_CIRCUITS), "cir-study") == "dc"


def _pressed(html, group):
    buttons = html.split(f'id="{group}"', 1)[1].split("</div>", 1)[0]
    selected = re.findall(r'data-val="([^"]+)"[^>]*aria-pressed="true"', buttons)
    assert len(selected) == 1
    return selected[0]


def test_intro_meter_uses_the_same_coil_as_the_whiteboard_and_resets_after_switching():
    from deeptutor.learning.atlas.kit_v2.subjects.h_phys_meters import meter_lesson

    kid = "h_phys.u07.t03.s1"
    params = meter_lesson(kid)
    assert params is not None
    html = render_visualizer_template(_METERS, params)
    assert "表头满偏电流为 1 mA" in html
    assert 'x="481" y="33">0.5</text>' in html
    assert 'x="597" y="197">1</text>' in html
    assert 'id="met-scale" x="481" y="234"' in html
    assert "Full scale is 1 mA" in render_visualizer_template(_METERS, params, lang="en")
    states = _exec_single_template(_METERS, params, exercise_all=True)["states"]
    # 100 ohm coil and 100 ohm series resistor, supplied with 0.15 V.
    assert [v["text"] for v in states[0]["kpis"]] == [
        "满偏电压 0.10 V",
        "改装量程 0.20 V",
        "满偏比例 75.0%",
    ]
    assert states[-1]["kpis"] == states[0]["kpis"]
    assert all("NaN" not in str(s["kpis"]) and "Infinity" not in str(s["kpis"]) for s in states)
    for other in ("s2", "s3"):
        other_params = meter_lesson(f"h_phys.u07.t03.{other}")
        assert "表头满偏电流为 10 mA" in render_visualizer_template(_METERS, other_params)


def _experiment(mode):
    result = _exec_single_template(
        _METERS,
        {"mode": mode, "r_var": 50, "r_x": 100, "e_volt": 1.5},
        exercise_all=True,
    )
    states = result["states"]
    assert all("NaN" not in str(s["kpis"]) and "Infinity" not in str(s["kpis"]) for s in states)
    assert states[-1]["kpis"] == states[0]["kpis"]
    return [kpi["text"] for kpi in states[0]["kpis"]]


@pytest.mark.parametrize(("mode", "scale"), [("range_a", "30.00 mA"), ("range_v", "1.50 V")])
def test_range_is_set_by_the_coil_limit_and_the_added_resistance(mode, scale):
    readings = _experiment(mode)
    assert "1.00 V" in readings[0] and scale in readings[1]
    if mode == "range_v":
        assert "100.0%" in readings[2]


@pytest.mark.parametrize(
    "start",
    ["va_outer", "va_inner", "va_divider", "emf_source", "emf_load", "emf_ideal"],
)
def test_meter_lead_taps_the_drawn_wire_on_the_correct_side_of_the_ammeter(start):
    """A correct readout alone cannot tell if the student sees the opposite circuit."""
    before_ammeter = {"va_inner", "va_divider", "emf_source"}
    result = _exec_single_template(_METERS, {"mode": start}, exercise_all=True)
    mode = start
    visited = set()
    for frame in result["states"]:
        if frame["tag"].startswith("seg:met-connection="):
            mode = frame["tag"].split("=", 1)[1]
        elif frame["tag"] == "reset":
            mode = start
        visited.add(mode)
        marks = frame["elements"]
        tap = marks["met-vtap"]["attrs"]
        x, y = int(tap["cx"]), int(tap["cy"])
        lead = marks["met-vlead"]["attrs"]["d"]
        assert lead.startswith(f"M{x} {y} ") and lead.endswith("V136")
        (ammeter,) = [
            shape["attrs"]
            for shape in frame["allSvgGeom"]
            if shape["tag"] == "circle"
            and not shape["hidden"]
            and float(shape["attrs"]["cy"]) == y
            and float(shape["attrs"]["r"]) >= 15
        ]
        center = int(ammeter["cx"])
        radius = int(ammeter["r"])
        if mode in before_ammeter:
            assert 146 < x < center - radius, (mode, lead)
            assert lead == "M158 66 V136"
        else:
            assert center + radius < x < 285, (mode, lead)
            assert lead == "M238 66 V100 H158 V136"
        assert (marks["met-lower"]["display"] != "none") == (mode == "va_divider")
    assert len(visited) == 3 and mode == start


@pytest.mark.parametrize("mode", ["va_outer", "va_inner", "va_divider"])
def test_voltmeter_leads_measure_the_correct_branch(mode):
    voltage, current, computed = _experiment(mode)
    if mode == "va_divider":
        parallel = 1 / (1 / 160 + 1 / 100)
        u = 1.5 * parallel / (50 + parallel)
        assert f"{u:.3f} V" in voltage
        assert f"{1000 * u / 100:.3f} mA" in current
    else:
        apparent = 100 + 2 if mode == "va_inner" else 100 * 1000 / (100 + 1000)
        assert f"{apparent:.2f} Ω" in computed


@pytest.mark.parametrize("mode", ["emf_ideal", "emf_source", "emf_load"])
def test_meter_loading_agrees_with_the_two_branch_circuit(mode):
    voltage, current, fitted = _experiment(mode)
    if mode == "emf_source":
        equivalent = 1 / (1 / 52 + 1 / 1000)
        u = 1.5 * equivalent / (100 + equivalent)
        i = u / 52
        assert "1.364 V" in fitted
    elif mode == "emf_load":
        equivalent = 1 / (1 / 50 + 1 / 1000)
        i = 1.5 / (102 + equivalent)
        u = i * equivalent
        assert "1.500 V" in fitted
    else:
        i = 1.5 / (100 + 50)
        u = 50 * i
        assert "100.00" in fitted
    assert f"{u:.3f} V" in voltage
    assert f"{i * 1000:.3f} mA" in current


def test_all_measurement_sessions_pass_delivery_checks_with_the_real_lesson_context():
    from deeptutor.agents.visualize.utils import validate_and_audit_visualization
    from deeptutor.learning.atlas import get_atlas_registry
    from deeptutor.services.practice.step_scaffold_runtime import _render_step_visualizer

    registry = get_atlas_registry()
    delivered = set()
    for item in json.loads((_UNITS / "u07.json").read_text(encoding="utf-8"))["sub_kcs"]:
        if item["topic_id"].split(".")[-1] not in {"t03", "t04", "t10"}:
            continue
        kid = item["sub_kc_id"]
        kc = registry.get_kc_or_none(kid)
        lesson = registry.get_sub_kc_bank_spec(kid, seed=4)
        assert kc is not None and lesson is not None
        html, meta = _render_step_visualizer(kc, lesson, kc_id=kid)
        params = item["visualizer_binding"]["default_params"]
        assert html and _pressed(html, "met-connection") == params["mode"], kid
        assert not meta["scaled_for_display"]
        assert params["subtitle_zh"] in html
        audit = validate_and_audit_visualization("html", html, attempt=1)
        assert audit.ok and not audit.soft_warnings, (kid, audit.hard_errors, audit.soft_warnings)
        delivered.add(kid)
    assert len(delivered) == 11


def test_legacy_pack_reads_the_right_instrument_and_respects_explicit_overrides():
    from types import SimpleNamespace

    from deeptutor.learning.atlas.kit_v2.subjects.h_phys_labels import _MECHANICS_CIRCUITS
    from deeptutor.services.practice.step_scaffold_runtime import _render_step_visualizer

    def old_render(kid, start, *, overrides=None, **changes):
        params = {
            "meter_mode": "ideal",
            "emf": 3,
            "r_int": 1,
            "r1": 4,
            "r2": 3,
            "subtitle_zh": next(x for x in _MECHANICS_CIRCUITS if x.startswith(start)),
            **changes,
        }
        before = dict(params)
        row = SimpleNamespace(
            atlas_kc_id=kid,
            visualizer_binding={
                "engine": "html_kit_v2",
                "template_id": _CIRCUITS,
                "default_params": params,
            },
        )
        html, _ = _render_step_visualizer(row, SimpleNamespace(lab_param_overrides=overrides))
        assert params == before
        return html

    def voltmeter(**options):
        return old_render(
            "h_phys.u07.t04.s1", "把两电阻合看作待测负载", meter_mode="outer", **options
        )

    assert _pressed(voltmeter(), "met-connection") == "va_outer"
    assert _pressed(voltmeter(overrides={"meter_mode": "inner"}), "cir-meter") == "inner"
    assert _pressed(voltmeter(r1=8), "cir-meter") == "outer"
    assert _pressed(voltmeter(study="gauge"), "cir-study") == "gauge"
    gauge = old_render("h_phys.u07.t02.s3", "选择量具")
    assert _pressed(gauge, "cir-study") == "gauge"
    assert _pressed(gauge, "g-rule") == "screw"
    ac = old_render("h_phys.u11.t03.s2", "选交流实验，比较")
    assert _pressed(ac, "cir-study") == "ac" and _pressed(ac, "ac-load") == "half"
    assert _pressed(old_render("h_phys.u07.t08.s2", "选择量具"), "cir-study") == "dc"
