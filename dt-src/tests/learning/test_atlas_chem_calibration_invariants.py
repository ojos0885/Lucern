"""Chemistry-only content gates for the two Mastery Path curricula.

Run the same collector with --katex-dist to include the actual offline renderer.
No registry, exemption, release manifest or shared invariant is changed here.
"""

from __future__ import annotations

import ast
from collections import Counter, defaultdict
import dataclasses
from fractions import Fraction
from functools import lru_cache
import gzip
from html import unescape
import importlib
import itertools
import json
import math
from pathlib import Path
import random
import re
import subprocess

import pytest

from deeptutor.learning import whiteboard_compiler
from deeptutor.learning.atlas import offline_tutor_store
from deeptutor.learning.atlas.choice_sanitizer import detect_option_spoiler_leak
from deeptutor.learning.atlas.diagnostic_templates import render_diagnostic_item
from deeptutor.learning.atlas.html_templates import render_visualizer_template
from deeptutor.learning.atlas.invariants import (
    _GIBBERISH_PATTERNS,
    _find_unresolved_placeholders,
    evaluate_reference_solver,
)
from deeptutor.learning.atlas.kc_templates import render_checkpoint_mcq
from deeptutor.learning.atlas.kit_v2.geom_schema import assert_valid_geom_scene
from deeptutor.learning.atlas.kit_v2.param_schemas import validate_params_strict
from deeptutor.learning.atlas.loader import AtlasRegistry, get_atlas_registry
from deeptutor.learning.atlas.quality_gate import run_quality_gate
from deeptutor.learning.atlas.validator import (
    misconception_reuse_ceiling,
    validate_misconception_metadata,
)
from deeptutor.learning.models import StepScaffoldProblemSpec
from deeptutor.services.practice.misconceptions import (
    MISCONCEPTION_TAXONOMY,
    UNIVERSAL_MISCONCEPTION_CODES,
)
from deeptutor.services.practice.quick_check_grader import grade_short_answer_pure
from deeptutor.services.practice.step_scaffold_runtime import (
    _format_step_display_text,
    _grade_step_answer,
    _materialize_variant_row_spec,
    _prepare_problem_spec,
    _render_step_visualizer,
)
from scripts.audit_mastery_all10 import _enumerate_full_variant_envs
from scripts.sync_cloud_assets import MAX_SHARD_BYTES, _validate_hydrated_rows

ATLAS = Path(__file__).resolve().parents[2] / "deeptutor" / "learning" / "atlas"


_SUBS = str.maketrans("₀₁₂₃₄₅₆₇₈₉", "0123456789")
_SUPS = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻", "0123456789+-")
_CONDITION = re.compile(r"\\xrightarrow\{\\(?:text|mathrm)\{([^{}]+)\}\}|—([^→⇌]+)(?=[→⇌])")
_COND_EN = {"ignition": "点燃", "heat": "加热", "high temperature": "高温", "MnO_2": "二氧化锰"}
_MATH_REACTION = re.compile(
    r".+\\(?:x?rightarrow|rightleftharpoons).+|\\ce\{.*(?:->|<=>)|[→⇌]|^(?:\d+)?\\(?:text|mathrm)\{[A-Z][a-zA-Z]*\}.* \+ .* = "
)
_CHEM_START = re.compile(r"^(?:[1-9][0-9]*)?(?:[A-Z]|\[|e[⁻-])")
_FORMULA_TOKEN = re.compile(r"[A-Z][a-z]?|[0-9]+|[()\[\]]")
_ELEMENTS = frozenset(
    "H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca Sc Ti V Cr Mn Fe Co Ni Cu Zn Ga Ge As Se Br Kr Rb Sr Zr Ag Cd Sn Sb I Xe Cs Ba W Pt Au Hg Pb Bi".split()
)


def _plain_reactions(text):
    for raw in re.split(r"[。；！？\n]", text):
        raw = raw.rsplit("：", 1)[-1].rsplit(": ", 1)[-1]
        raw = re.sub(r"^(?:实验[一二]|双极膜界面水解离)\s+", "", raw.strip()).split("，")[0].strip()
        if not _CHEM_START.match(raw):
            continue
        if re.search(r"→|⇌|<=>| -> ", raw) or (
            " = " in raw
            and " + " in raw
            and not any(c in raw for c in "/×")
            and not re.search(r"\s+\d+ = \d+", raw)
        ):
            yield raw


@lru_cache(maxsize=2048)
def _formula(formula):
    """Count every token. A bad token, bracket or charge must fail even if both sides contain it."""
    if formula == "e-":
        return Counter(charge=-1)
    charge = re.search(r"(?:\^(\d+))?([+-])$", formula)
    counts = Counter()
    if charge:
        counts["charge"] = int(charge[1] or 1) * (-1 if charge[2] == "-" else 1)
        formula = formula[: charge.start()]
    # The star in the ammonia hydrate notation joins two uncharged groups.
    parts = formula.split(" * ")
    for part in parts:
        part = part.replace("=", "")
        tokens = _FORMULA_TOKEN.findall(part)
        assert "".join(tokens) == part and tokens, formula
        stack = [("", Counter())]
        i = 0
        while i < len(tokens):
            sym = tokens[i]
            i += 1
            if sym in ("(", "["):
                stack.append((sym, Counter()))
                continue
            if sym in (")", "]"):
                assert len(stack) > 1, formula
                opening, atoms = stack.pop()
                assert (opening + sym in {"()", "[]"}) and atoms, formula
            else:
                assert sym in _ELEMENTS or (sym == "A" and formula in {"A", "A2"}), formula
                atoms = {sym: 1}
            mult = 1
            if i < len(tokens) and tokens[i].isdigit():
                mult = int(tokens[i])
                i += 1
                assert mult >= 1, formula
            for element, value in atoms.items():
                stack[-1][1][element] += value * mult
        assert len(stack) == 1, formula
        counts.update(stack[0][1])
    return counts


def _side(raw):
    counts = Counter()
    terms = {}
    for source in re.split(r"\s+\+\s+", raw.strip()):
        term = re.fullmatch(r"(\d*)(.+?)(\([gsl]\)|\(aq\))?([↑↓]?)", source)
        assert term, raw
        coefficient = int(term[1] or 1)
        formula = term[2]
        assert formula not in terms and coefficient > 0, raw
        terms[formula] = (coefficient, term[3], term[4])
        for key, n in _formula(formula).items():
            counts[key] += coefficient * n
    return terms, counts


@lru_cache(maxsize=2048)
def _parse_reaction(text):
    """Read arrow, conditions, charges, states and product markers before counting atoms."""
    cond = _CONDITION.search(text)
    key = (cond[1] or cond[2]) if cond else ""
    condition = _COND_EN.get(key, key)
    line = _CONDITION.sub(
        lambda m: " → " if m[1] else " ", text.split(r",\ \Delta")[0].split(r"\;(\Delta")[0]
    )
    line = line.replace(r"\rightleftharpoons", " ⇌ ").replace(r"\rightarrow", " → ")
    line = line.replace("<=>", " ⇌ ").replace("->", " → ").replace(" = ", " → ")
    line = (
        line.replace(r"\text{（胶体）}", "").replace(r"\uparrow", "↑").replace(r"\downarrow", "↓")
    )
    line = re.sub(r"\\(?:ce|text|mathrm)\{|\}|\{|\$|_|\((?:冷稀|浓|稀)\)", "", line).translate(
        _SUBS
    )
    line = re.sub(
        r"[⁰¹²³⁴⁵⁶⁷⁸⁹]*[⁺⁻]", lambda m: ("^" if len(m[0]) > 1 else "") + m[0].translate(_SUPS), line
    )
    line = re.sub(r"(?<=[A-Za-z0-9)])\+(?=[a-zA-Z0-9])", " + ", line)
    left, arrow, right = re.split("([⇌→])", re.sub(r"\s+([↓↑])", r"\1", line))
    a, ca = _side(left)
    b, cb = _side(right)
    return a, b, ca, cb, arrow, condition


def _verify_reaction(text):
    a, b, ca, cb, arrow, condition = _parse_reaction(text)
    assert ca == cb, (text, ca, cb)
    assert math.gcd(*(v[0] for side in (a, b) for v in side.values())) == 1, text
    assert not a.keys() & b.keys(), text
    assert not any(marker for _, _, marker in a.values()), text
    return a, b, ca, cb, arrow, condition


# The same reactants can support two models. E.g. an open calcination is distinct
# from a gas/solid equilibrium, and a fuel cell is not a flame.
_REVERSIBLE_LEFT = frozenset(
    """
A AgCl AgCl/I- BaSO4/CO3^2- CaF2 CH3COOH CH3COO-/H2O CO3^2-/H2O H2O/HCO3-
H2O/NH4+ H2O/S^2- Fe^3+/H2O Fe^3+/SCN- Cu^2+/NH3 Cl2/H2O H2CO3 H2/N2
H2/I2 NO2 O2/SO2 CH3COOC2H5/H2O C2H5OH/CH3COOH CH3CH2OH/CH3COOH CO/H2O C/H2O
""".split()
) | {"NH3 * H2O"}
_GASES = frozenset("H2 O2 N2 CH4 CO CO2 H2S SO2 SO3 NO NO2 Cl2 NH3 C2H4 CH2=CH2 HBr".split())
_PRECIPITATES = frozenset(
    "BaSO4 BaCO3 CaCO3 Mg(OH)2 Al(OH)3 Fe(OH)2 Fe(OH)3 Cu(OH)2 AgCl AgBr Cu2O C6H2Br3OH S".split()
)
_CONDITIONS = {
    k: condition
    for condition, keys in (
        ("高温", "FeS2/O2 C/SiO2 C/CuO Fe/H2O CO/Fe2O3 Al/Fe2O3"),
        ("通电", "CuSO4/H2O H2O/NaCl"),
        ("点燃", "Cl2/Fe Fe/O2 CH4/O2 Mg/O2 O2/S O2/P"),
        (
            "加热",
            "KMnO4 Cu/O2 Cu/S Cu(OH)2 Cu2(OH)2CO3 CO/CuO Fe/S Ag2O NH4+/OH- HCl/MnO2 Ca(OH)2/NH4Cl FeCl3/H2O Cu/H2SO4 C/H2SO4 C/HNO3 CH3CHO/Cu(OH)2/NaOH C6H12O6/Cu(OH)2/NaOH CH3CH2OH/CuO CH3CONH2/NaOH CH3COOC2H5/NaOH CH3COOC6H5/NaOH",
        ),
        ("催化剂、加热", "CH3CHO/H2 CH2=CH2/H2 NH3/O2"),
        ("二氧化锰", "H2O2"),
        ("二氧化锰、加热", "KClO3"),
        ("溴化铁", "Br2/C6H6"),
        ("水溶液、加热", "CH3Br/OH-"),
        ("光照", "CH4/Cl2"),
        ("镍、加热", "C6H6/H2"),
        ("催化剂", "CO/NO"),
        ("稀酸、加热", "C12H22O11/H2O"),
    )
    for k in keys.split()
}


def _verify_notation(text, *, fuel_cell=False):
    a, b, ca, cb, arrow, condition = _verify_reaction(text)
    lhs = "/".join(sorted(a))
    equilibrium = (
        lhs in _REVERSIBLE_LEFT
        or (lhs in {"C/CO2", "CaCO3"} and a.get("C", a.get("CaCO3"))[1] == "(s)")
        or (lhs == "H2O" and "H+" in b and "OH-" in b)
        or (lhs == "HCO3-" and set(b) == {"H+", "CO3^2-"})
    )
    assert (arrow == "⇌") == equilibrium, text
    if "H+" in a and "OH-" in a:
        assert "H2O" in b, text
    if "H+" in a and "CH3COO-" in a:
        assert "CH3COOH" in b, text
    if "CH3COOH" in a and "OH-" in a:
        assert set(b) == {"CH3COO-", "H2O"}, text
    if "Ag+" in a and "Cl-" in a:
        assert "AgCl" in b, text
    if "Na" in a and "CuSO4" in a:
        assert "H2O" in a and "Cu(OH)2" in b and "Cu" not in b, text
    if "Fe" in a and "Cl2" in a:
        assert "FeCl3" in b, text
    if lhs == "Al^3+/NH3 * H2O":
        assert "Al(OH)3" in b and "NH4+" in b, text
    gas_in = any(
        (k in _GASES and phase != "(aq)") or phase == "(g)" for k, (_, phase, _) in a.items()
    )
    for name, (_, phase, mark) in b.items():
        expect = ""
        if not equilibrium and not phase:
            if name in _GASES and not gas_in and not (name == "HBr" and lhs != "Br2/C6H6"):
                expect = "↑"
            if name in _PRECIPITATES or (name == "NaHCO3" and "NH3" in a):
                expect = "↓"
            if name == "Fe(OH)3" and ("Fe(OH)2" in a or "胶体" in text):
                expect = ""
            if name == "Cu(OH)2" and "Na" in a:
                expect = ""
        assert mark == expect, (text, name, mark, expect)
    need = _CONDITIONS.get(lhs, "")
    if lhs in {"MgCl2", "CuCl2"}:
        metal = lhs.removesuffix("Cl2")
        if "Cl-" in b:
            assert set(b) == {metal + "^2+", "Cl-"} and not condition, text
        else:
            assert set(b) == {metal, "Cl2"}, text
            if metal == "Mg":
                assert a[lhs][1] == "(l)", text
            need = "通电"
    if lhs == "NaHCO3":
        if "Na+" in b:
            assert set(b) == {"Na+", "HCO3-"} and not condition, text
        else:
            assert set(b) == {"Na2CO3", "H2O", "CO2"}, text
            need = "加热"
    if lhs in {"H2/O2", "C/O2", "CO/O2"} and not a["O2"][1] and not fuel_cell:
        need = "点燃"
    if lhs in {"C/CO2", "CaCO3"} and not equilibrium:
        need = "高温"
    if (lhs == "Fe/H2SO4" and "SO2" in b) or (lhs == "Fe/HNO3" and "NO2" in b):
        need = "加热"
    if lhs == "H2O" and "O2" in b and "H2" in b:
        need = "通电"
    if lhs == "Na/O2" and "Na2O2" in b:
        need = "点燃"
    if lhs == "Cl2/H2":
        assert condition in {"点燃", "光照"}, text
    if lhs in {"C2H5OH/O2", "CH3CH2OH/O2"}:
        need = "铜、加热" if "CH3CHO" in b else "点燃"
    if lhs == "C2H5Br/NaOH":
        need = "乙醇、加热" if "C2H4" in b else "水、加热"
    if lhs in {"C2H5OH", "CH3CH2OH"}:
        assert "浓硫酸" in condition and ("140" if "CH3CH2OCH2CH3" in b else "170") in condition, (
            text
        )
    if need:
        assert condition == need, (text, condition, need)


HIGH, JUNIOR = "h_chem", "j_chem"
BOTH = frozenset({HIGH, JUNIOR})
HS = frozenset({HIGH})
JS = frozenset({JUNIOR})

# Keep the fourth field as actionable feedback, as in atlas.invariants.
# Each row has a real failing witness. A misspelled regex cannot pass on clean data alone.
_RULE_CASES = (
    (
        "chem_oxidant",
        BOTH,
        r"氧化剂(?:在反应中|自身)?(?:失去|给出)电子",
        "氧化剂得到电子，被还原。",
        "氧化剂在反应中失去电子",
    ),
    (
        "chem_reductant",
        BOTH,
        r"还原剂(?:在反应中|自身)?(?:得到电子|化合价降低|被还原)",
        "还原剂失去电子，所含元素的化合价升高。",
        "还原剂自身被还原",
    ),
    (
        "h_chem_chlorine_iron",
        HS,
        r"铁(?:丝|粉)?在氯气中燃烧(?:主要)?生成(?:氯化亚铁|FeCl2)",
        "铁在氯气中燃烧生成氯化铁。",
        "铁丝在氯气中燃烧生成氯化亚铁",
    ),
    (
        "chem_reactive_metal",
        BOTH,
        r"(?:钠|钾|钙)(?:能|可以|可)?(?:从|在)硫酸铜溶液中直接置换出铜",
        "钾、钙、钠遇盐溶液要先考虑与水反应。",
        "钠能从硫酸铜溶液中直接置换出铜",
    ),
    (
        "j_chem_iron_acid",
        JS,
        r"铁(?:粉|片)?与(?:足量)?稀盐酸反应生成(?:氯化铁|FeCl3)",
        "铁与稀盐酸生成二价铁盐。",
        "铁粉与稀盐酸反应生成氯化铁",
    ),
    (
        "chem_cu_hcl",
        BOTH,
        r"铜(?:片|粉)?(?:能|可)?与稀盐酸反应(?:放出|产生|生成)氢气",
        "铜不能从稀盐酸中置换出氢。",
        "铜片能与稀盐酸反应放出氢气",
    ),
    (
        "h_chem_anode",
        HS,
        r"阳极(?:上|处)?(?:发生还原反应|得到电子)",
        "阳极发生氧化反应。",
        "阳极上发生还原反应",
    ),
    (
        "h_chem_cathode",
        HS,
        r"阴极(?:上|处)?(?:发生氧化反应|失去电子)",
        "阴极发生还原反应。",
        "阴极处失去电子",
    ),
    (
        "h_chem_wire",
        HS,
        r"(?:原电池|放电时)[^。？]{0,10}电子(?:经|沿)?(?:外电路|导线)?(?:由|从)正极(?:流向|移向)负极",
        "原电池放电时电子沿外电路从负极流向正极。",
        "原电池电子经外电路由正极流向负极",
    ),
    (
        "h_chem_salt_bridge",
        HS,
        r"电子(?:可|能|会)?(?:经过|通过|穿过|沿)(?:电解质溶液|盐桥)(?:从|向|传递|流动|流向)",
        "盐桥内由离子迁移维持电中性。",
        "电子通过盐桥流动",
    ),
    (
        "h_chem_salt_ions",
        HS,
        r"盐桥中(?:的)?(?:阳离子(?:移|流)向负极|阴离子(?:移|流)向正极)",
        "盐桥中阳离子向正极一侧迁移，阴离子向负极一侧迁移。",
        "盐桥中的阴离子移向正极",
    ),
    (
        "h_chem_electrolyser",
        HS,
        r"电解池(?:的)?(?:阴极接(?:电源)?正极|阳极接(?:电源)?负极)",
        "外电源正极接阳极，负极接阴极。",
        "电解池的阴极接电源正极",
    ),
    (
        "h_chem_iron_passivity",
        HS,
        r"(?:铝|铁)在冷浓(?:硝酸|硫酸)中钝化(?:属于|是)物理变化",
        "钝化形成保护膜，涉及化学变化。",
        "铁在冷浓硝酸中钝化是物理变化",
    ),
    (
        "h_chem_hno3",
        HS,
        r"铜与(?:足量)?(?:稀硝酸反应主要生成二氧化氮|浓硝酸反应主要生成一氧化氮)",
        "铜遇浓硝酸主要生成二氧化氮，遇稀硝酸主要生成一氧化氮。",
        "铜与稀硝酸反应主要生成二氧化氮",
    ),
    (
        "h_chem_stp_phase",
        HS,
        r"标准状况下(?:一摩尔|1mol)(?:水|四氯化碳|三氧化硫|H2O|CCl4|SO3)(?:的)?体积(?:约为|为|等于)22\.4L",
        "先确认是气体。标准状况下不能对水、四氯化碳或三氧化硫直接用气体摩尔体积。",
        "标准状况下1 mol水的体积约为22.4 L",
    ),
    (
        "h_chem_any_gas",
        HS,
        r"(?:常温常压|任意温度和压强)下(?:气体摩尔体积|1mol气体体积)(?:均为|约为|为)22\.4L",
        "气体摩尔体积与温度和压强有关。",
        "常温常压下气体摩尔体积约为22.4 L",
    ),
    (
        "chem_catalyst_output",
        BOTH,
        r"催化剂(?:能|可|可以|会)(?:增加|提高)(?:反应的)?(?:氧气的最终产量|最终产氧量|平衡转化率|平衡产率)",
        "催化剂改变速率，给定反应的平衡限度不变。",
        "催化剂会提高平衡转化率",
    ),
    (
        "h_chem_catalyst_enthalpy",
        HS,
        r"催化剂(?:能|可|可以|会)(?:改变|降低|增大)(?:反应的?)?(?:焓变|ΔH|平衡常数)",
        "催化剂改变历程和活化能，不改变反应焓或平衡常数。",
        "催化剂能降低反应焓变",
    ),
    (
        "h_chem_k_temperature",
        HS,
        r"恒温(?:条件)?下(?:加压|压缩|增加反应物浓度)(?:会|能|使|会使)?平衡常数(?:K)?(?:增大|减小|改变)",
        "给定反应的平衡常数由温度决定。",
        "恒温下加压使平衡常数K增大",
    ),
    (
        "h_chem_dynamic_eq",
        HS,
        r"(?:达到|处于)化学平衡时[，,]?(?:正逆反应速率都为零|反应停止|正逆反应均停止)",
        "平衡是正逆反应速率相等的动态平衡。",
        "达到化学平衡时，反应停止",
    ),
    (
        "h_chem_water_kw",
        HS,
        r"(?:任何|任意|所有)温度下(?:水的离子积|Kw)(?:总|均|恒|都)?(?:等于|为|=)10(?:\^)?[-−]14",
        "水的离子积随温度变化，须注明温度。",
        "任意温度下水的离子积均为10^-14",
    ),
    (
        "h_chem_neutral_ph",
        HS,
        r"(?:任何|任意|所有)温度下中性溶液的?pH(?:均|都|一定)?(?:等于|为|=)7",
        "中性是氢离子与氢氧根浓度相等。",
        "任何温度下中性溶液的pH都为7",
    ),
    (
        "h_chem_weak_acid",
        HS,
        r"(?:醋酸|次氯酸|一水合氨)(?:在水中)?(?:能够|能|可以|会)?完全电离",
        "弱电解质只部分电离，离子方程式保留分子形式。",
        "醋酸在水中完全电离",
    ),
    (
        "h_chem_hydrolysis",
        HS,
        r"(?:氯化铵溶液因水解呈碱性|醋酸钠溶液因水解呈酸性|碳酸钠溶液因水解呈酸性)",
        "铵根水解使溶液呈酸性，醋酸根或碳酸根水解使溶液呈碱性。",
        "氯化铵溶液因水解呈碱性",
    ),
    (
        "h_chem_solubility_product",
        HS,
        r"恒温下(?:加入|增加)同种沉淀(?:会|使|会使)?溶度积增大",
        "纯固体不写入溶度积表达式。",
        "恒温下增加同种沉淀会使溶度积增大",
    ),
    (
        "h_chem_vsepr",
        HS,
        r"(?:氨分子(?:的空间构型|构型)?(?:为|是|呈)平面三角形|水分子(?:的空间构型|构型)?(?:为|是|呈)直线形)",
        "氨分子呈三角锥形，水分子呈折线形。",
        "水分子的空间构型为直线形",
    ),
    (
        "h_chem_hybrid",
        HS,
        r"(?:乙烯中(?:的)?碳原子采用sp3|乙炔中(?:的)?碳原子采用sp[23]|甲烷中碳原子采用sp2)杂化",
        "乙烯的碳采用sp²杂化，乙炔的碳采用sp杂化，甲烷的碳采用sp³杂化。",
        "乙烯中的碳原子采用sp³杂化",
    ),
    (
        "h_chem_crystals",
        HS,
        r"(?:干冰|固态二氧化碳)(?:属于|是)(?:离子|共价)晶体|金刚石(?:属于|是)分子晶体",
        "干冰是分子晶体，金刚石是共价晶体。",
        "干冰属于离子晶体",
    ),
    (
        "h_chem_coordination",
        HS,
        r"(?:氯化钠晶体中钠离子的配位数为[8八]|氯化铯晶体中铯离子的配位数为[6六])",
        "氯化钠型离子的配位数为六，氯化铯型为八。",
        "氯化钠晶体中钠离子的配位数为8",
    ),
    (
        "h_chem_sigma_pi",
        HS,
        r"碳碳双键(?:含有|包含|由)(?:两|2)个(?:σ|π)键",
        "一个碳碳双键含一个σ键和一个π键。",
        "碳碳双键含有两个σ键",
    ),
    (
        "h_chem_benzene",
        HS,
        r"苯环(?:中)?(?:含有|具有|存在)(?:三个|3个)(?:独立|孤立)的?碳碳双键",
        "苯环的六个碳碳键等同，π电子离域。",
        "苯环中含有三个独立的碳碳双键",
    ),
    (
        "h_chem_ester",
        HS,
        r"(?:1mol|一摩尔)乙酸苯酯(?:完全)?碱性水解只消耗(?:1mol|一摩尔)氢氧化钠",
        "足量强碱时，酚酯还要计入酚羟基的反应。",
        "一摩尔乙酸苯酯完全碱性水解只消耗一摩尔氢氧化钠",
    ),
    (
        "h_chem_isomers",
        HS,
        r"正丁烷的?一氯代物(?:有|共有)(?:四|4)种|二氯甲烷(?:有|存在)两种结构",
        "按等效氢分组，正丁烷有两种一氯代物，二氯甲烷只有一种连接结构。",
        "二氯甲烷有两种结构",
    ),
    (
        "h_chem_naming",
        HS,
        r"(?:正确名称|系统命名|应命名)(?:是|为)2-乙基丁烷",
        "饱和烷烃先找最长碳链，该结构应命名为3-甲基戊烷。",
        "正确名称是2-乙基丁烷",
    ),
    (
        "chem_impurity",
        BOTH,
        r"除去氯化钠(?:溶液)?中的?(?:少量)?碳酸钠(?:可用|应加|用)稀硫酸",
        "适量稀盐酸可除碳酸钠，稀硫酸会引入硫酸钠。",
        "除去氯化钠中的碳酸钠可用稀硫酸",
    ),
    (
        "j_chem_air_volume",
        JS,
        r"氧气约占空气(?:总体积|体积)的?(?:四分之一|百分之七十八|78%)",
        "干燥空气中氧气约占体积的21%。",
        "氧气约占空气体积的78%",
    ),
    (
        "j_chem_water_poles",
        JS,
        r"电解水时?[，,]?(?:正极(?:得到|产生|生成|放出)氢气|负极(?:得到|产生|生成|放出)氧气)",
        "电解水时负极得到氢气，正极得到氧气。",
        "电解水时正极产生氢气",
    ),
    (
        "j_chem_water_ratio",
        JS,
        r"电解水时?[，,]?氢气与氧气的?(?:体积比为(?:1[:∶]2|一比二)|质量比为(?:2[:∶]1|二比一))",
        "同温同压下氢气与氧气体积约为二比一，质量约为一比八。",
        "电解水时氢气与氧气质量比为2:1",
    ),
    (
        "j_chem_mass",
        JS,
        r"化学反应前后(?:分子总数|分子数目)(?:一定|必定|总是)不变",
        "化学反应前后各类原子数目不变，分子总数可能改变。",
        "化学反应前后分子总数一定不变",
    ),
    (
        "j_chem_catalyst",
        JS,
        r"催化剂(?:在反应前后|反应前后)(?:质量和)?(?:所有|一切|全部)性质(?:都)?不变",
        "在给定反应前后催化剂的质量和化学性质保持不变。",
        "催化剂在反应前后所有性质都不变",
    ),
    (
        "j_chem_filter",
        JS,
        r"普通过滤(?:可以|能|可)除去水中(?:的)?(?:可溶性盐|溶解的食盐|所有杂质)",
        "普通过滤可除去难溶性颗粒。",
        "普通过滤可以除去水中的可溶性盐",
    ),
    (
        "j_chem_solution_mass",
        JS,
        r"溶质质量分数(?:等于|=)溶质质量(?:除以|[÷/])溶剂质量",
        "分母应为溶液质量，不能只算溶剂质量。",
        "溶质质量分数等于溶质质量除以溶剂质量",
    ),
    (
        "j_chem_saturated",
        JS,
        r"饱和溶液(?:一定|必定|都)比不饱和溶液浓",
        "比较浓度还要限定温度和溶质种类。",
        "饱和溶液一定比不饱和溶液浓",
    ),
    (
        "j_chem_indicator",
        JS,
        r"酚酞(?:溶液)?(?:不变色|呈无色|无色)[，,]?(?:就)?说明溶液一定呈中性",
        "酚酞无色也可能是酸性溶液。",
        "酚酞无色说明溶液一定呈中性",
    ),
    (
        "j_chem_extinguish",
        JS,
        r"(?:用水灭火|浇水灭火)(?:的原理)?(?:是|能|可以)降低(?:可燃物的?)?着火点",
        "水吸热使温度降到着火点以下。",
        "用水灭火能降低可燃物的着火点",
    ),
    (
        "j_chem_boiling",
        JS,
        r"水沸腾时(?:水分子分解|产生氢气和氧气)",
        "沸腾只改变水的状态。",
        "水沸腾时水分子分解",
    ),
    (
        "j_chem_oxygen",
        JS,
        r"氧气(?:本身)?(?:是可燃物|具有可燃性|可以作燃料)",
        "通常用氧气支持燃烧。",
        "氧气本身具有可燃性",
    ),
    (
        "j_chem_element",
        JS,
        r"同一种元素(?:的原子)?(?:一定|必定)具有相同的中子数",
        "元素由质子数确定，同位素中子数不同。",
        "同一种元素的原子一定具有相同的中子数",
    ),
    (
        "j_chem_rust",
        JS,
        r"铁生锈只需要(?:水|氧气)(?:就够|这一个条件|即可)",
        "铁在潮湿空气中生锈通常要同时接触氧气和水。",
        "铁生锈只需要氧气这一个条件",
    ),
    (
        "j_chem_cylinder",
        JS,
        r"量筒(?:中液体)?(?:读数时)?(?:仰视读数偏大|俯视读数偏小)",
        "量筒的刻度向上增大，仰视使读数偏小。",
        "量筒中液体仰视读数偏大",
    ),
    (
        "j_chem_co2",
        JS,
        r"能使燃着的木条熄灭的气体一定是二氧化碳",
        "木条熄灭不能单独确认二氧化碳，氮气也不支持通常的燃烧。",
        "能使燃着的木条熄灭的气体一定是二氧化碳",
    ),
    (
        "j_chem_ph_paper",
        JS,
        r"(?:用|使用)pH试纸(?:时|测定时)?应先用(?:水|蒸馏水)润湿",
        "测普通水溶液的pH时，用干燥试纸以免稀释试样。",
        "使用pH试纸时应先用蒸馏水润湿",
    ),
    (
        "j_chem_silver_chloride",
        JS,
        r"氯化银(?:沉淀)?(?:能|可以|可)溶于稀硝酸",
        "氯化银难溶于稀硝酸。",
        "氯化银沉淀能溶于稀硝酸",
    ),
    (
        "j_chem_oxide",
        JS,
        r"(?:高锰酸钾|碳酸钙|氢氧化钠|氧气)(?:属于|是一种|是)氧化物",
        "氧化物由两种元素组成且其中一种是氧。",
        "高锰酸钾属于氧化物",
    ),
    (
        "j_chem_simple_substance",
        JS,
        r"由同一种元素组成的物质一定是单质",
        "单质还必须是纯净物，氧气和臭氧可以组成混合物。",
        "由同一种元素组成的物质一定是单质",
    ),
    (
        "j_chem_organic",
        JS,
        r"(?:所有含碳化合物|含碳的化合物)(?:一定|都)是有机物",
        "二氧化碳和碳酸盐等含碳物质按无机物处理。",
        "所有含碳化合物都是有机物",
    ),
    (
        "h_chem_titration",
        HS,
        r"滴定管(?:的)?(?:零|0)刻度(?:位于|在)下(?:方|端)",
        "滴定管零刻度在上部，读数向下增大。",
        "滴定管的零刻度位于下端",
    ),
    (
        "h_chem_conservation",
        HS,
        r"电荷守恒(?:式)?中(?:各|所有)离子(?:的)?浓度(?:都)?不需要乘(?:以)?电荷数",
        "电荷守恒中各离子浓度按所带电荷数加权。",
        "电荷守恒中各离子浓度不需要乘以电荷数",
    ),
    (
        "h_chem_stereo",
        HS,
        r"乙烯分子中(?:的)?六个原子(?:不共面|不能共面)",
        "乙烯分子的六个原子共面。",
        "乙烯分子中的六个原子不共面",
    ),
    (
        "h_chem_ionic",
        HS,
        r"离子化合物中(?:只含|只有)离子键|共价化合物中(?:一定|也可以)含有离子键",
        "某些离子化合物的多原子离子内还含有共价键。",
        "离子化合物中只含离子键",
    ),
)
SUBJECT_REDLINE_RULES: tuple[tuple[str, frozenset[str], re.Pattern[str], str], ...] = tuple(
    (code, subjects, re.compile(pattern), advice)
    for code, subjects, pattern, advice, _ in _RULE_CASES
)


def _normalize_prose(t):
    t = re.sub(r"\\(?:ce|text|mathrm|pu|circ)|[\s\$\{\}_]", "", t)
    return t.translate(_SUBS).translate(_SUPS)


@pytest.mark.parametrize(
    "rule,witness",
    [(rule, row[4]) for rule, row in zip(SUBJECT_REDLINE_RULES, _RULE_CASES)],
    ids=[r[0] for r in _RULE_CASES],
)
def test_redline_can_reject_mistake_but_accept_correction(rule, witness):
    _, subjects, pattern, advice = rule
    assert subjects and subjects <= BOTH
    assert pattern.search(_normalize_prose(witness)), witness
    assert not pattern.search(_normalize_prose(advice)), advice


_MATH = re.compile(
    r"(?<!\\)\$\$(.+?)(?<!\\)\$\$|(?<!\\)\$([^\n$]+?)(?<!\\)\$|\\\((.+?)\\\)|\\\[(.+?)\\\]", re.S
)
_RAW_MACRO = re.compile(r"\\(?:ce|pu|mathrm|frac|xrightarrow|rightarrow|text|sqrt)\{")
EXPECTED = {
    HIGH: dict(
        units=13,
        topics=127,
        kcs=424,
        templates=91,
        kits=20,
        variants=832,
        boss=110,
        typed=44,
        misconceptions=120,
        numeric=117,
        anchors=31,
    ),
    JUNIOR: dict(
        units=10,
        topics=84,
        kcs=272,
        templates=42,
        kits=11,
        variants=0,
        boss=70,
        typed=19,
        misconceptions=90,
        numeric=61,
        anchors=21,
    ),
}


def _read(file):
    return json.loads(file.read_text("utf-8"))


def _pack(subject, kind):
    folder = ATLAS / "offline_packs" / kind
    for file in sorted(folder.glob(subject + "*.jsonl.gz")):
        with gzip.open(file, mode="rt", encoding="utf-8") as stream:
            for line in stream:
                if line.strip():
                    yield json.loads(line)


def _banks(subject):
    files = sorted((ATLAS / "banks" / subject).glob("u*.json"))
    assert len(files) == EXPECTED[subject]["units"]
    for file in files:
        yield from _read(file)["specs"]


@pytest.mark.parametrize("subject", [JUNIOR, HIGH])
def test_chem_choices_target_a_chemical_decision(subject):
    # The follow-up alternatives and Cartesian option tables can be used
    # independently. Check both, even when only one is drawn for a seed.
    irrelevant = re.compile(
        r"标签字体颜色|容器颜色|玻璃器皿的颜色|仪器标签的颜色|气瓶颜色|玻璃壁的颜色|包装图案的配色"
        r"|画面的颜色深浅|甲醇的颜色|仪器颜色是否相同|催化剂颜色|包装颜色|反应器颜色|甘油的颜色"
        r"|瓶身标签大小|书写时笔画的顺序|绘制曲线所用颜色|指示剂的容器大小|试管外壁的颜色"
        r"|瓶壁各处厚度|金属内部不再有原子|容器的颜色与形状|监测站点的名称|包装袋的容积"
    )
    for layer in ("banks", "variants", "boss"):
        specs = _banks(subject) if layer == "banks" else (r["spec"] for r in _pack(subject, layer))
        for spec in specs:
            for field, value in _fields(spec):
                assert not irrelevant.search(value), (
                    layer,
                    spec["sub_kc_id"],
                    field,
                    value,
                )


@pytest.mark.parametrize("layer", ["banks", "variants", "boss"])
def test_sulfuric_acid_dilution_checks_local_heating(layer):
    """Both old options poured acid into water. Distinguish dilution from redox."""
    specs = _banks(HIGH) if layer == "banks" else (r["spec"] for r in _pack(HIGH, layer))
    count = 0
    single_errors = 0

    def verify(question, correct, distractors, explanation):
        assert "缓慢" in question and "搅拌" in question and "为什么" in question
        assert "局部过热" in correct
        assert any("二氧化硫" in wrong for wrong in distractors)
        assert all(word in explanation for word in ("放热", "飞溅", "化合价", "二氧化硫"))
        # Combining this check with another prompt must not concatenate
        # unrelated summaries of the whole sulfur and nitrogen units.
        assert "蔗糖" not in explanation or "蔗糖" in question
        if "一氧化氮易被氧化" in question:
            assert "排水" in explanation and "难溶" in explanation
        if "铜与硫加热" in question:
            assert "硫化亚铜" in explanation and "硫化亚铁" not in explanation
        if "钝化" in question:
            assert "膜" in explanation

    for spec in specs:
        if "稀释浓硫酸" not in json.dumps(spec, ensure_ascii=False):
            continue
        assert "正确的倾倒方向" not in str(spec) and "将酸一次性倒入水中" not in str(spec)
        for part in (spec, spec["unseen_transfer"]):
            for step in part["steps"]:
                if "稀释浓硫酸" in step["prompt_zh"]:
                    opts = step["options"]
                    key = step["expected_answer"]
                    verify(
                        step["prompt_zh"],
                        opts[key],
                        [v for k, v in opts.items() if k != key],
                        step["why_zh"],
                    )
                    assert step["why_zh"] in step["action_zh"]
                    assert "化合价" in step["hints"][1]["prompt_zh"]
                    assert set(step["distractor_misconceptions"].values()) == {
                        "hc_n_s_cl_redox_prod"
                    }
                    count += 1
        for data, _, ok, error in _enumerate_full_variant_envs(spec["variant_pool"])[0]:
            assert ok, error
            if "稀释浓硫酸" in data.get("sc", ""):
                verify(
                    data["sc"],
                    data["ok"],
                    [data[key] for key in ("w1", "w2", "w3")],
                    data["reason"],
                )
                assert "局部过热" not in data["clue"]
                numbers = re.findall("[①②③④]", data["sc"])
                assert numbers == re.findall("[①②③④]", data["reason"])
                parts = re.split("[①②③④]", data["reason"])
                for prompt, part in zip(re.split("[①②③④]", data["sc"]), parts, strict=True):
                    assert ("稀释浓硫酸" in prompt) == ("局部过热" in part)
                correct = data["ok"].split("　")
                for key in ("w1", "w2", "w3"):
                    parts = data[key].split("　")
                    if (
                        sum(a != b for a, b in zip(parts, correct, strict=True)) == 1
                        and "抑制硫被还原" in data[key]
                    ):
                        single_errors += 1
                        assert data["tag_" + key] == "hc_n_s_cl_redox_prod"
                count += 1
            if "稀释浓硫酸" in data.get("review", ""):
                assert "局部过热" in data["right"] and "二氧化硫" in data["alternative"]
    assert count
    if layer != "boss":
        assert single_errors


def test_standard_gas_examples_observe_phase_and_precision():
    """Recompute the numeric cases from the textbook 0 °C, 1 atm convention."""
    vm = 22.4
    expected = {
        # Prompt fragment, input that controls the precision, displayed result.
        "22.4 L 氧气": ("物质的量", f"{22.4 / vm:.2f} mol"),
        "11.2 L 氢气": ("物质的量", f"{11.2 / vm:.3f} mol"),
        "5.60 L": ("71.0 g/mol", f"{5.60 / vm * 71:.1f} g"),
        "摩尔氯原子": ("11.2 L", f"{11.2 / vm * 2:.2f} mol"),
        "2.24 L 氯化氢": ("0.500 L", f"{2.24 / vm / 0.500:.3f} mol/L"),
        "4.48 L 氯化氢": ("1.00 L", f"{4.48 / vm / 2:.3f} mol/L"),
        "1.12 L 干燥氢气": ("锌", f"{1.12 / vm * 2:.3f} mol"),
        "1.00 mol/L": ("0.100 L", f"{0.100 * 1 / 2 * vm:.2f} L"),
        "等体积的氮气和氧气": ("平均摩尔质量", f"{(28 + 32) / 2:.1f} g/mol"),
        "体积比为 3∶1": ("平均摩尔质量", f"{(3 * 28 + 32) / 4:.1f} g/mol"),
    }
    seen = set()

    def check(prompt, answer):
        for q, v in zip(re.split("[①②③④]", prompt), re.split("[①②③④]", answer), strict=True):
            if "标准状况" not in q:
                continue
            assert "0 ℃、1 atm" in q, q
            if any(name in q for name in ("纯水", "三氧化硫", "四氯化碳")):
                if "密度" in q:
                    assert v.strip().lstrip("①②③④").strip() == "能用质量除以密度"
                else:
                    assert "不能" in v, (q, v)
                seen.update(name for name in ("水", "三氧化硫", "四氯化碳") if name in q)
                continue
            (key,) = [key for key in expected if key in q]
            condition, value = expected[key]
            assert condition in q and value in v, (q, v, value)
            seen.add(key)

    for layer in ("banks", "variants", "boss"):
        specs = _banks(HIGH) if layer == "banks" else (r["spec"] for r in _pack(HIGH, layer))
        for spec in specs:
            if "标准状况" not in str(spec):
                continue
            for data, _, ok, error in _enumerate_full_variant_envs(spec["variant_pool"])[0]:
                assert ok, error
                if "标准状况" in data.get("sc", ""):
                    check(data["sc"], data["ok"])
                    for gas, amount, doubled in (
                        ("氧气", "1.00", "2.00"),
                        ("氢气", "0.500", "1.00"),
                    ):
                        correct = f"{gas}约为 {amount} mol"
                        if correct not in data["ok"]:
                            continue
                        wrong = data["ok"].replace(correct, f"{gas}约为 {doubled} mol")
                        for label in ("w1", "w2", "w3"):
                            if data[label] == wrong:
                                assert data["tag_" + label] == "hc_molar_mass_na_unit"
                if "标准状况" in data.get("review", ""):
                    check(data["review"], data["right"])
            for part in (spec, spec["unseen_transfer"]):
                for step in part["steps"]:
                    prompt = step["prompt_zh"]
                    if step["answer_type"] != "choice":
                        continue
                    if "标准状况" in prompt:
                        check(prompt, step["options"][step["expected_answer"]])
                        if "平均摩尔质量" in prompt:
                            code = "hc_avogadro_tp_cond_miss"
                            assert set(step["distractor_misconceptions"].values()) == {code}
                            assert "体积比" in step["why_zh"]
                        if "锌" in prompt:
                            assert set(step["distractor_misconceptions"].values()) == {
                                "hc_atom_not_balanced"
                            }
                        if "氯化氢" in prompt and "溶液" in prompt:
                            assert set(step["distractor_misconceptions"].values()) == {
                                "hc_conc_dilute_vol_mix"
                            }
                    sub = step["hints"][1]
                    if "标准状况" in sub["prompt_zh"]:
                        check(sub["prompt_zh"], sub["sub_options"][sub["sub_expected"]])
    assert seen == expected.keys() | {"水", "四氯化碳", "三氧化硫"}


def test_standard_gas_checkpoint_in_both_languages():
    make = importlib.import_module("deeptutor.learning.atlas.kc_templates.h_chem").TEMPLATES[
        "h_chem.m1.k3"
    ]
    for seed in range(10):
        for unseen in (True, False):
            item = make(random.Random(seed), unseen=unseen)
            for stem in (item.stem_zh, item.stem_en):
                assert "atm" in stem and "circ" in stem
                if unseen:
                    assert "0.500 mol" in stem
                else:
                    assert "22.4 L" in stem


@pytest.mark.parametrize("subject", [JUNIOR, HIGH, "h_bio"])
def test_science_svg_text_declares_ink(subject):
    """Individual SVG labels must survive embedding without their parent styles."""
    tag = re.compile(r"<text\b[^>]*>", re.I)
    ink = re.compile(r"""\s(?:class|fill)\s*=\s*["']\s*[^'"\s]+""", re.I)

    def check(source, svg):
        for label in tag.findall(svg):
            assert ink.search(label), (source, label)

    for root in ("banks", "subjects", "edition_views"):
        for path in (ATLAS / root / subject).rglob("*.json"):
            for key, value in _fields(_read(path)):
                if "<text" in value:
                    check((path.name, key), value)
    for layer in ("variants", "boss", "trees", "feynman", "diagrams_v2", "scenes_v1"):
        for row in _pack(subject, layer):
            for key, value in _fields(row):
                if "<text" in value:
                    check((layer, row.get("sub_kc_id"), key), value)
    registry = get_atlas_registry()
    defaults = set()
    for kc in registry.iter_subject_kcs(subject):
        tpl = kc.visualizer_binding["template_id"]
        if tpl not in defaults:
            check(tpl, render_visualizer_template(tpl).split("<script", 1)[0])
            defaults.add(tpl)
        doc = render_visualizer_template(tpl, kc_id=kc.atlas_kc_id)
        check(kc.atlas_kc_id, doc.split("<script", 1)[0])
    assert defaults


def test_inline_titration_curves_preserve_both_directions_at_25_c():
    item = next(s for s in _banks(JUNIOR) if s["sub_kc_id"] == "j_chem.u09.t05.s3")
    svg = item["diagram_svg"]
    assert "25 °C" in svg and "0.01 mol/L" in svg
    assert svg.count("<text ") == 12
    curves = re.findall(r'<path d="(M44,[^"]+)"', svg)
    # V = (x - 44)/14 in mL. For strong acid/base at 25 °C the exact
    # charge balance is [OH-] - [H+] = excess, [H+][OH-] = 1e-14.
    for sign, path in zip((1, -1), curves, strict=True):
        points = re.findall(r"[ML]([\d.]+),([\d.]+)", path)
        assert len(points) >= 37 and ("184", "135.00") in points
        for x, y in points:
            volume = (float(x) - 44) / 14
            excess = sign * 0.01 * (10 - volume) / (10 + volume)
            ph = 7 + math.asinh(excess / 2e-7) / math.log(10)
            assert float(y) == pytest.approx(219 - 12 * ph, abs=0.0051), (x, y, ph)


def _all_chem_questions(subject):
    yield from _banks(subject)
    for layer in ("variants", "boss"):
        yield from (row["spec"] for row in _pack(subject, layer))


@pytest.mark.parametrize("subject", [JUNIOR, HIGH])
def test_chemistry_choice_lengths_and_review_prompts(subject):
    """Cover standalone questions and subquestions in compressed scenario pools."""
    outliers = set()

    def check(k, q, answer, wrong):
        if "{" in answer or "①" in answer or len(answer) < 10:
            return
        if 5 * len(answer) > 7 * max(map(len, wrong)):
            outliers.add((k, q, answer))

    specs = _all_chem_questions(subject)
    for spec in specs:
        k = spec["sub_kc_id"]
        pool = spec["variant_pool"]
        for scenario in pool.get("scenarios", ()):
            if "w1" in scenario:
                check(k, scenario["sc"], scenario["ok"], [scenario[w] for w in ("w1", "w2", "w3")])
            if "review" in scenario:
                check(k, scenario["review"], scenario["right"], [scenario["alternative"]])
        params = pool.get("params", {})
        if "review_by_follow" in params:
            for q, right, other in zip(
                params["review_by_follow"][0],
                params["right_by_follow"][0],
                params["alternative_by_follow"][0],
                strict=True,
            ):
                check(k, q, right, [other])
        for st in spec["steps"] + spec["unseen_transfer"]["steps"]:
            if st["answer_type"] != "choice":
                continue
            hint = st["hints"][1]
            for q, opts, key in [
                (st["prompt_zh"], st["options"], st["expected_answer"]),
                (hint["prompt_zh"], hint["sub_options"], hint["sub_expected"]),
            ]:
                if key in opts:
                    check(k, q, opts[key], [w for symbol, w in opts.items() if symbol != key])
    assert not outliers, (len(outliers), sorted(outliers)[:5])


@pytest.mark.parametrize(
    "subject,kc,prompt,code,clues",
    [
        (
            JUNIOR,
            "u10.t02.s1",
            "检验氯离子",
            "jc_salt_precipitate_color_err",
            ("AgCl", "硝酸", "沉淀"),
        ),
        (
            JUNIOR,
            "u08.t05.s2",
            "食盐的溶解度",
            "jc_solubility_per_100g_solution",
            ("36.0", "136.0", "26.5%"),
        ),
        (HIGH, "u11.t03.s2", "单电荷分子离子峰", "hc_nmr_equiv_h_err", ("质荷比", "核磁共振")),
        (
            HIGH,
            "u13.t08.s2",
            "洗涤液中是否残留氯离子",
            "hc_ion_test_order_interfere",
            ("银离子", "钡离子"),
        ),
        (
            HIGH,
            "u05.t04.s1",
            "原子在反应物与生成物之间交换",
            "hc_eq_flag_const_var_err",
            ("速率相等", "交换"),
        ),
        (HIGH, "u06.t07.s1", "只充入氮气", "hc_rate_stoich_var_err", ("氨浓度", "不变")),
        (
            HIGH,
            "u06.t08.s3",
            "恒温恒容通入氩气",
            "hc_rate_inert_gas_err",
            ("总压", "分压", "速率", "转化率"),
        ),
    ],
)
def test_chemistry_specific_feedback_and_offline_question(subject, kc, prompt, code, clues):
    k = subject + "." + kc
    tree = next(row for row in _pack(subject, "trees") if row["sub_kc_id"] == k)
    found = 0
    for s in _all_chem_questions(subject):
        if s["sub_kc_id"] != k:
            continue
        for step in s["steps"] + s["unseen_transfer"]["steps"]:
            if step["answer_type"] != "choice" or prompt not in step["prompt_zh"]:
                continue
            found += 1
            assert code in step["distractor_misconceptions"].values()
            assert all(x in step["why_zh"] for x in clues), step
            assert step["why_zh"] in step["action_zh"]
            if code == "hc_rate_inert_gas_err":
                answer = step["options"][step["expected_answer"]]
                assert "速率" in answer and "转化率" in answer
            if code == "jc_solubility_per_100g_solution":
                assert "36.0 g" in step["prompt_zh"]
    assert found
    question = tree["misconception_index"][code]["socratic_zh"]
    assert question.endswith("？")
    focus = {
        "jc_salt_precipitate_color_err": "氯化银",
        "jc_solubility_per_100g_solution": "分母",
        "hc_nmr_equiv_h_err": "质荷比",
        "hc_ion_test_order_interfere": "氯离子",
        "hc_eq_flag_const_var_err": "交换",
        "hc_rate_stoich_var_err": "浓度",
        "hc_rate_inert_gas_err": "分压",
    }
    assert focus[code] in question


def test_crystal_examples_distinguish_sublimation_and_high_pressure_melting():
    unit = _read(ATLAS / "subjects" / HIGH / "units" / "u10.json")
    lesson = next(row for row in unit["sub_kcs"] if row["sub_kc_id"] == "h_chem.u10.t05.s3")
    binding = lesson["visualizer_binding"]
    raw = render_visualizer_template(binding["template_id"], binding["default_params"])
    assert "干冰在常压下升华" in raw
    assert "金刚石在适当高压下熔化" in raw
    assert "熔融氯化铯" in raw

    # Check the actual answers in both the pairs and transfers. No hint may repeat the question.
    prompt = "在适当高压下，金刚石直接熔化时主要破坏哪种作用？"
    counts = Counter()
    for layer, records in [
        ("bank", _banks(HIGH)),
        ("variants", (r["spec"] for r in _pack(HIGH, "variants"))),
    ]:
        for item in records:
            if ".u10.t03." not in item["sub_kc_id"]:
                continue
            for _, value in _fields(item):
                assert "金刚石熔化需" not in value
                counts[layer] += value.count(prompt)
            for step in item["steps"] + item["unseen_transfer"]["steps"]:
                assert all(prompt not in hint.get("prompt_zh", "") for hint in step["hints"])
            for case in [*item["variant_pool"].get("scenarios", []), item["unseen_transfer"]]:
                stem = case["sc"] if "sc" in case else case["stem_zh"]
                if prompt not in stem:
                    continue
                answer = case["ok"] if "sc" in case else case["final_answer"]
                questions = [q.strip() for q in re.split("[①②③④]", stem)[1:]]
                answers = [v.strip() for v in re.split("[①②③④]", answer)[1:]]
                assert answers[questions.index(prompt)] == "共价键"
                counts["pair" if "sc" in case else layer + "_transfer"] += 1
    assert counts == Counter(bank=1, variants=47, pair=39, bank_transfer=1, variants_transfer=4)

    trees = set()
    for tree in _pack(HIGH, "trees"):
        for field, value in _fields(tree):
            if field == "socratic_zh" and "金刚石" in value and "干冰" in value:
                assert "金刚石在适当高压下熔化" in value and "干冰在常压下升华" in value
                trees.add(tree["sub_kc_id"])
    assert len(trees) == 13


@pytest.mark.parametrize(
    ("template", "heading", "control", "reading"),
    [
        (
            "jchem_water_electrolysis_lab_v1",
            "Water composition, purification and hardness",
            "Choose a water experiment",
            "H₂ to O₂ volume ratio 2 : 1",
        ),
        (
            "jchem_combustion_carbon_cycle_v1",
            "Combustion, carbon conversions and oxygen measurements",
            "Choose a combustion or carbon model",
            "Only A reaches ignition",
        ),
        (
            "jchem_solubility_curve_v1",
            "Solubility curves and mass fraction",
            "Choose a solute",
            "Solute mass fraction",
        ),
        (
            "jchem_micro_balance_v1",
            "Balance an equation by element",
            "Choose a reaction",
            "Balanced in the lowest ratio",
        ),
        (
            "jchem_gas_apparatus_v1",
            "Gas collection in a two-port bottle",
            "Choose the gas",
            "Denser than air",
        ),
        (
            "jchem_separation_inference_flow_v1",
            "Salt purification, impurity removal and identification",
            "Choose separation, purification or identification",
            "Method works",
        ),
        (
            "jchem_atom_ion_valence_v1",
            "Atoms, ions and valency",
            "Choose an atom, ion or valency model",
            "Protons 11",
        ),
        (
            "jchem_metal_activity_rack_v1",
            "Metals in mixed salt solutions and dilute HCl",
            "Choose the metal",
            "Added Zn",
        ),
        (
            "jchem_acid_base_salt_wheel_v1",
            "Precipitation and neutralization",
            "Choose two solutions",
            "Blue Cu(OH)₂ precipitate",
        ),
        (
            "chem_salt_purify_lab_v1",
            "Purifying salt and identifying ions",
            "Select salt purification or an ion test",
            "Remove Mg²⁺",
        ),
        (
            "chem_gas_apparatus_chain_v1",
            "Gas purification and collection",
            "Select a gas",
            "Target gas",
        ),
        (
            "chem_vsepr_crystal_cell_v1",
            "Molecular shapes and unit-cell counts",
            "Choose VSEPR geometry or unit-cell counting",
            "Trigonal pyramidal",
        ),
        (
            "chem_periodic_amphoteric_v1",
            "Ionic radii, first ionization energy and amphoteric Al(OH)₃",
            "Choose periodic trends or aluminum hydroxide precipitation",
            "Atomic number 11",
        ),
        (
            "chem_ionic_coexist_mole_v1",
            "Ion compatibility and molar gas volume",
            "Choose ion compatibility or molar gas volume",
            "Excess dilute sulfuric acid",
        ),
        (
            "chem_aqueous_delta_ph_v1",
            "Weak acid fractions and three balance equations",
            "Choose a monoprotic or diprotic acid",
            "Largest fraction",
        ),
        (
            "chem_redox_stepper_v1",
            "Electron transfer in redox reactions",
            "Choose a redox arrow convention",
            "Electrons gained = electrons lost = 2",
        ),
        (
            "chem_industrial_flow_ksp_v1",
            "Selective precipitation of iron",
            "Set the pH for selective precipitation",
            "Selective precipitation",
        ),
        (
            "chem_conc_acid_lab_v1",
            "Elements in sulfuric and nitric acids",
            "Choose acid and concentration",
            "Cu oxidized",
        ),
        (
            "chem_equilibrium_v1",
            "Equilibrium, Q and K, and reaction rates",
            "Adjust the reaction quotient",
            "Forward (Q<K)",
        ),
        (
            "chem_electrochem_membrane_v1",
            "Galvanic cells, electrolysis and ion exchange",
            "Choose a galvanic cell or a membrane electrolysis cell",
            "Galvanic cell",
        ),
        (
            "chem_organic_retrosyn_mech_v1",
            "Breaking and forming bonds",
            "Choose a reaction mechanism or work back to the reactants",
            "One concerted step",
        ),
        (
            "chem_organic_func_isomer_v1",
            "Functional groups, equivalent hydrogens and retrosynthesis",
            "Switch between stoichiometry, isomers and retrosynthesis",
            "Phenyl acetate",
        ),
    ],
)
def test_chem_lab_english_controls_and_results(template, heading, control, reading):
    from tests.learning.test_v1_1_g1_kit_and_diagram_fixes import (
        _parse_html_for_node,
        _run_node_templates,
    )

    # Exercise the actual document after metadata replacement and the first
    # draw. Static headings alone miss captions rebuilt on clicks and reset.
    raw = render_visualizer_template(template, {}, lang="en")
    if template == "jchem_separation_inference_flow_v1":
        # A sample's color is a scientific observation, never an SVG paint.
        assert all("black" not in tag.lower() for tag in re.findall(r"<text\b[^>]*>", raw))
    dom, scripts, _ = _parse_html_for_node(raw)
    scripts.append(
        """
        (function(expected){
            const labels = [];
            function collect(node){
                const name=node.getAttribute('aria-label');
                if(name) labels.push(name);
                for(const child of node.childNodes)collect(child);
            }
            collect(document.body);
            if(document.querySelector("h1").textContent!==expected[0]) throw Error("Heading: "+document.querySelector("h1").textContent);
            if(!labels.includes(expected[1])) throw Error("Controls: "+JSON.stringify(labels));
        })("""
        + json.dumps([heading, control])
        + ");"
    )
    [item] = _run_node_templates(
        [dict(id=template, dom=dom, scripts=[*scripts, _CHECK_RESET_CONTROLS], exerciseAll=True)]
    )
    assert item["ok"], item.get("error")
    _assert_lab_reset(item)
    first = item["states"][0]
    assert reading in " ".join(v["text"] for v in first["kpis"])
    if template == "jchem_separation_inference_flow_v1":
        assert any(v["text"] == "Black solid" for state in item["states"] for v in state["texts"])
    for state in item["states"]:
        labels = [node["text"] for node in state["texts"] + state["kpis"]]
        labels.extend(state["byIdText"].values())
        if template == "jchem_gas_apparatus_v1":
            # The lamp leaves only 85 SVG units for its status text.
            assert state["byIdText"]["ga-badge-txt"] in {"Works", "Try again"}
        for label in labels:
            assert not re.search(
                r"[\u3400-\u9fff，。、；：！？（）]|\b(?:undefined|NaN|Infinity)\b", label
            ), (
                template,
                state["tag"],
                label,
            )


def test_english_redox_conservation_feedback_distinguishes_atoms_charge_and_parse_errors():
    cases = {
        "H2 + O2 → H2O": ("Unbalanced · O 2≠1", None),
        "Fe²⁺ → Fe³⁺": ("Unbalanced · Charge 2≠3", None),
        "invalid": ("Check the formulas and reaction arrow.", None),
        "2H₂ + O₂ → 2H₂O": ("Atoms balanced, net charge on each side 0", 4),
        "2Fe³⁺ + Fe → 3Fe²⁺": ("Atoms balanced, net charge on each side +6", 2),
        "2KClO3 → 2KCl + 3O2": ("Atoms balanced, net charge on each side 0", 12),
    }
    # Check that the public parameter schema accepts the actual question.
    # An unsupported string (including ASCII "->") selects the default example.
    template = "chem_redox_stepper_v1"
    settings = [dict(equation=eq) for eq in cases]
    assert all(not validate_params_strict(template, p) for p in settings)
    rows = _kit_states(template, settings, click="rx-check", lang="en")
    for (eq, (status, electrons)), (initial, checked) in zip(cases.items(), rows, strict=True):
        assert initial["rx-status"] == "Check atoms and charge", eq
        assert checked["rx-status"] == status, eq
        assert checked["rx-chg"] == (
            "Electron count undetermined"
            if electrons is None
            else f"Electrons gained = electrons lost = {electrons}"
        ), eq
        for value in checked.values():
            assert not re.search(r"[\u3400-\u9fff，。、；：！？（）]|[{]n[}]", value), (eq, value)


@pytest.mark.parametrize("lang", ["zh", "en"])
def test_organic_bonds_meet_the_correct_atom_and_keep_formula_labels_apart(lang):
    from xml.etree import ElementTree

    def diagram(template, params):
        raw = render_visualizer_template(template, params, lang=lang)
        return ElementTree.fromstring(re.search(r"<svg\b.*?</svg>", raw, re.S)[0])

    def anchor(node):
        # .th in the common Kit stylesheet takes precedence over an SVG
        # presentation attribute. Inline alignment must win for bond endpoints.
        style = re.search(r"text-anchor\s*:\s*(start|middle|end)", node.get("style", ""))
        if style:
            return style[1]
        if "th" in node.get("class", "").split():
            return "middle"
        return node.get("text-anchor", "start")

    mech = diagram("chem_organic_retrosyn_mech_v1", dict(mode="ester_retro"))
    ester = mech.find(".//g[@id='orm-label']")
    left, right = ester.findall("text")[:2]
    assert left.text == "CH₃C(=O)" and right.text == "¹⁸OCH₂CH₃"
    assert (anchor(left), anchor(right)) == ("end", "start")
    bond, split = ester.findall("path")[:2]
    a, _, b = map(float, re.findall(r"\d+", bond.get("d")))
    cut = float(re.search(r"M(\d+)", split.get("d"))[1])
    assert float(left.get("x")) < a < cut < b < float(right.get("x"))
    assert left.get("y") == right.get("y")

    model = diagram("chem_organic_func_isomer_v1", dict(preset="lipid", mode="isomer_nmr"))
    lipid = model.find(".//g[@id='or-lipid']")
    labels = lipid.findall("text")
    axis = float(re.search(r"M(\d+)", lipid.find("path").get("d"))[1])
    for i, group in enumerate(("CH₂", "CH", "CH₂")):
        carbon, ester, site = labels[3 * i : 3 * i + 3]
        assert carbon.text == group and ester.text == "— O — C(=O) — R"
        assert (anchor(carbon), anchor(ester), anchor(site)) == ("start", "start", "end")
        assert carbon.get("y") == ester.get("y") == site.get("y")
        assert 0 < axis - float(carbon.get("x")) < 10  # vertical bond ends at C
        assert float(ester.get("x")) - float(carbon.get("x")) >= 25
        assert float(site.get("x")) < float(carbon.get("x"))
    # In phenyl acetate and aspirin, the first O of O—C(=O)CH3 attaches
    # to the ring. Centering the entire group would imply a different bond.
    group = model.find(".//text[@id='or-group']")
    carboxyl = model.find(".//g[@id='or-ortho']/text")
    assert anchor(group) == anchor(carboxyl) == "start"
    assert 0 < 130 - float(group.get("x")) < 10
    assert float(carboxyl.get("x")) > 222


@pytest.mark.parametrize(("subject", "count"), [(JUNIOR, 272), (HIGH, 424)])
def test_english_lab_subtitles_follow_the_chemistry_binding(subject, count):
    from tests.learning.test_v1_1_g1_kit_and_diagram_fixes import (
        _parse_html_for_node,
        _run_node_templates,
    )

    root = ATLAS / "subjects" / subject
    entries = [row for f in sorted((root / "units").glob("u*.json")) for row in _read(f)["sub_kcs"]]
    captions = _read(root / "kit_en.json")["captions"]
    assert set(captions) == {
        r["visualizer_binding"]["default_params"]["subtitle_zh"] for r in entries
    }
    assert len(captions) == len(entries) == count
    cases = []
    for row in entries:
        k = row["sub_kc_id"]
        binding = row["visualizer_binding"]
        desired = captions[binding["default_params"]["subtitle_zh"]]
        assert desired.strip() == desired and re.search(r"[a-zA-Z]{4}", desired)
        assert not re.search(r"[\u3400-\u9fff]|\b(?:undefined|NaN)\b", desired)
        raw = render_visualizer_template(binding["template_id"], kc_id=k, lang="en")
        dom, scripts, _ = _parse_html_for_node(raw)
        scripts.append(
            """
            (function(sub){
                const node=document.querySelector(".kit-sub");
                if(!node||node.textContent!==sub) throw Error("Subtitle "+(node&&node.textContent));
            })("""
            + json.dumps(desired)
            + ");"
        )
        cases.append(dict(id=k, dom=dom, scripts=scripts))
        if len(cases) == 24 or row is entries[-1]:
            for result in _run_node_templates(cases):
                assert result["ok"], (result["id"], result.get("error"))
            cases = []
    if subject == JUNIOR:
        assert any("distillation" in en and "electrolysis" in en for en in captions.values())
    else:
        assert any(
            all(word in en for word in ("dry ice", "diamond", "pressure"))
            for en in captions.values()
        )


def _grade_written_equation(subject, step, response):
    return _grade_step_answer(
        expected_answer=step["expected_answer"],
        user_answer=response,
        answer_type="equation",
        options=[],
        distractor_misconceptions=step["distractor_misconceptions"],
        step_checker=step["checker"],
        kc_default_checker=step["checker"],
        kc_default_plugin="chemistry",
        subject_id=subject,
        prompt_zh=step["prompt_zh"],
        language="zh",
    )


def _one_coefficient_error(correct, bad):
    a, b, ca, cb, direction, condition = _verify_reaction(correct)
    left, right, la, lb, arrow, setting = _parse_reaction(bad)
    assert a.keys() == left.keys() and b.keys() == right.keys()
    assert ca == cb and la != lb
    assert (direction, condition) == (arrow, setting)
    differences = 0
    for before, after in ((a, left), (b, right)):
        for term, (count, phase, marker) in before.items():
            other = after[term]
            assert other[1:] == (phase, marker)
            differences += int(count != other[0])
    assert differences == 1


def _written_equations(subject):
    for spec in _banks(subject):
        for part in (spec, spec["unseen_transfer"]):
            for st in part["steps"]:
                if st["answer_type"] == "equation":
                    yield spec["sub_kc_id"], st


@lru_cache(maxsize=512)
def _verify_written_error(key, wrong, code):
    """A negative grading example must exhibit its named defect, with other notation intact."""
    _verify_notation(key)
    reactants, products, _, _, arrow, condition = _verify_reaction(key)
    assert key != wrong
    if code in {"jc_eq_atom_unbalanced", "hc_atom_not_balanced", "hc_redox_e_not_balanced"}:
        _one_coefficient_error(key, wrong)
        a, _, ca, cb, *_ = _parse_reaction(wrong)
        if code == "hc_redox_e_not_balanced":
            assert a["e-"] != reactants["e-"] and ca["charge"] != cb["charge"]
        else:
            assert any(ca[e] != cb[e] for e in ca.keys() | cb.keys() if e != "charge")
    elif code == "hc_charge_not_balanced":
        a, b, ca, cb, direction, other = _parse_reaction(wrong)
        assert (direction, other) == (arrow, condition)
        assert "e-" not in reactants and ca["charge"] != cb["charge"]
        assert all(ca[e] == cb[e] for e in ca.keys() | cb.keys() if e != "charge")
        assert len(a.keys() - reactants.keys()) + len(b.keys() - products.keys()) == 1

        def uncharged(side):
            return {re.sub(r"(?:\^\d+)?[+-]$", "", term): value for term, value in side.items()}

        assert (uncharged(a), uncharged(b)) == (uncharged(reactants), uncharged(products))
    elif code == "hc_hydrolysis_eq_arrow_err":
        a, b, _, _, direction, other = _verify_reaction(wrong)
        assert "CH3COO-" in reactants and (a, b) == (reactants, products)
        assert (arrow, direction) == ("⇌", "→") and condition == other
    elif code == "jc_eq_missing_cond_arrow":
        # A marker-only distractor would also match the correct formula
        # in the shared normalizer. Leave those to the domain checker.
        a, b, _, _, arrow2, missing = _verify_reaction(wrong)
        assert (a, b, arrow2) == (reactants, products, arrow)
        assert condition and not missing
    else:
        _verify_notation(wrong)
        assert code == "jc_metal_fe_fe3_in_acid"
        a, b, *_ = _verify_reaction(wrong)
        assert a.keys() == reactants.keys() and "Fe" in a
        assert set(b) & {"FeCl3", "Fe2(SO4)3"} and set(products) & {"FeCl2", "FeSO4"}


def test_junior_written_equation_errors_keep_the_reaction_and_fail_for_the_right_reason():
    counts = Counter()
    trees = {x["sub_kc_id"]: x for x in _pack(JUNIOR, "trees")}
    for k, step in _written_equations(JUNIOR):
        key = step["expected_answer"]
        grade = _grade_written_equation(JUNIOR, step, key)
        assert grade.is_correct and not grade.misconception_code, (k, key, grade)
        reactants, *_ = _verify_reaction(key)
        errors = step["distractor_misconceptions"]
        assert "jc_eq_atom_unbalanced" in errors.values()
        for wrong, code in errors.items():
            _verify_written_error(key, wrong, code)
            grade = _grade_written_equation(JUNIOR, step, wrong)
            assert not grade.is_correct and grade.misconception_code == code, (k, wrong, grade)
            counts[code] += 1
        branches = trees[k]["misconception_index"]
        for code in set(errors.values()) | {"jc_eq_missing_cond_arrow"}:
            assert branches[code]["socratic_zh"].endswith("？")
        if "Fe" in reactants and "HCl" in reactants:
            assert "亚铁" in branches["jc_metal_fe_fe3_in_acid"]["socratic_zh"]
    assert counts == Counter(
        jc_eq_atom_unbalanced=38, jc_eq_missing_cond_arrow=18, jc_metal_fe_fe3_in_acid=4
    )


def test_review_checks_the_intended_error_without_treating_it_as_a_model_solution():
    correct = r"$\ce{ Zn + H2SO4 -> ZnSO4 + H2 }\uparrow$"
    bad = correct.replace(" + H2 }", " + 2H2 }")
    sample = {
        "answer_type": "equation",
        "expected_answer": correct,
        "distractor_misconceptions": {bad: "jc_eq_atom_unbalanced"},
    }
    review = _Review(JUNIOR)
    review.visit(3, "zinc", sample, claim=False)
    assert bad[1:-1] in review.math
    assert review.owned == {(correct[1:-1], False)}
    for misplaced in [correct, bad.replace("2H2", "2He"), bad.replace(r"\uparrow", "")]:
        with pytest.raises(AssertionError):
            review.visit(
                3,
                "zinc",
                dict(sample, distractor_misconceptions={misplaced: "jc_eq_atom_unbalanced"}),
                claim=False,
            )
    review.visit(3, "zinc", {"expected_answer": bad}, claim=False)
    assert (bad[1:-1], False) in review.owned
    with pytest.raises(AssertionError):
        _verify_notation(bad)


def test_high_written_equation_errors_separate_charge_electrons_and_atom_counts():
    counts = Counter()
    trees = {x["sub_kc_id"]: x for x in _pack(HIGH, "trees")}
    for k, step in _written_equations(HIGH):
        key = step["expected_answer"]
        grade = _grade_written_equation(HIGH, step, key)
        assert grade.is_correct and not grade.misconception_code, (k, key, grade)
        a, *_ = _verify_reaction(key)
        errors = step["distractor_misconceptions"]
        base = "hc_redox_e_not_balanced" if "e-" in a else "hc_atom_not_balanced"
        assert base in errors.values()
        for wrong, code in errors.items():
            _verify_written_error(key, wrong, code)
            grade = _grade_written_equation(HIGH, step, wrong)
            assert not grade.is_correct and grade.misconception_code == code, (k, wrong, grade)
            assert trees[k]["misconception_index"][code]["socratic_zh"].endswith("？")
            counts[code] += 1
    assert counts == Counter(
        hc_atom_not_balanced=82,
        hc_charge_not_balanced=28,
        hc_redox_e_not_balanced=6,
        hc_hydrolysis_eq_arrow_err=2,
    )


def test_molecular_equations_require_conditions_and_gas_in_the_live_grader():
    counts = Counter()
    for subject in (JUNIOR, HIGH):
        trees = {x["sub_kc_id"]: x for x in _pack(subject, "trees")}
        for k, step in _written_equations(subject):
            key = step["expected_answer"]
            a, b, ca, cb, arrow, condition = _verify_reaction(key)
            if arrow == "⇌":
                assert not _grade_written_equation(
                    subject, step, key.replace("<=>", "->")
                ).is_correct
                continue
            if any(_formula(term)["charge"] for term in a.keys() | b.keys()):
                continue
            probes = []
            if condition:
                counts[subject, "condition"] += 1
                for replacement in (r"\rightarrow", "="):
                    probes.append(_CONDITION.sub(lambda _: replacement, key))
                # The formula palette uses a bottom slot as well as a top slot.
                for variant in (
                    "==" + condition + "==",
                    r"\xrightarrow[]{" + condition + "}",
                    r"\xrightarrow{" + condition.replace("加热", "△") + "}",
                ):
                    equivalent = _CONDITION.sub(lambda _: variant, key)
                    assert _grade_written_equation(subject, step, equivalent).is_correct, (
                        k,
                        equivalent,
                    )
                if "、" in condition:
                    for part in condition.split("、"):
                        probes.append(key.replace(condition, part))
            for cmd, marker in ((r"\uparrow", "↑"), (r"\downarrow", "↓")):
                if cmd in key:
                    counts[subject, marker] += 1
                    probes.append(key.replace(marker, "").replace(cmd, ""))
            if probes:
                assert _grade_written_equation(subject, step, key).is_correct
                for wrong in probes:
                    result = _grade_written_equation(subject, step, wrong)
                    assert (
                        not result.is_correct
                        and result.misconception_code == "jc_eq_missing_cond_arrow"
                    ), (k, wrong, result)
                branch = trees[k]["misconception_index"]["jc_eq_missing_cond_arrow"]
                assert branch["socratic_zh"].endswith("？")
    assert counts == Counter(
        {
            (JUNIOR, "condition"): 18,
            (JUNIOR, "↑"): 12,
            (JUNIOR, "↓"): 6,
            (HIGH, "condition"): 24,
            (HIGH, "↑"): 18,
        }
    )


def _notation_checks(k):
    subject = k.split(".")[0]
    spec = next(sp for sp in _banks(subject) if sp["sub_kc_id"] == k)
    tree = next(t for t in _pack(subject, "trees") if t["sub_kc_id"] == k)
    assert list(tree["step_branch_index"]) == ["s1", "s2", "s3"]
    assert tree["step_branch_index"] == {b["step_id"]: b for b in tree["step_branches"]}
    for part in (spec, spec["unseen_transfer"]):
        eq, note, result = part["steps"]
        assert [x["answer_type"] for x in (eq, note, result)] == ["equation", "choice", "numeric"]
        assert (eq["step_id"], note["step_id"], result["step_id"]) == ("s1", "s2", "s3")
        assert result["expected_answer"] == part.get(
            "final_answer_template", part.get("final_answer")
        )
        branches = note["distractor_misconceptions"]
        key = note["expected_answer"]
        assert set(branches) == set(note["options"]) - {key} and len(set(branches.values())) == 3
        assert all(
            tree["misconception_index"][c]["socratic_zh"].endswith("？") for c in branches.values()
        )
        assert "jc_eq_missing_cond_arrow" in branches.values()
        yield note["options"][key], {c: note["options"][label] for label, c in branches.items()}


def test_both_electrolysis_products_are_checked_individually_after_equation_entry():
    # The formula checker only records a set of marker types. The next step
    # independently distinguishes a missing first or second upward arrow.
    for k in ("j_chem.u04.t03.s3", "h_chem.u08.t05.s3"):
        junior = k.startswith(JUNIOR)
        swap = "jc_electrolysis_h2_o2_pole" if junior else "hc_electrochem_pole_swap"
        count = "jc_eq_atom_unbalanced" if junior else "hc_redox_e_not_balanced"
        for i, (right, errors) in enumerate(_notation_checks(k)):
            assert right.count("↑") == 2
            missing = errors["jc_eq_missing_cond_arrow"]
            assert missing == right.replace("氢气↑" if i else "氧气↑", "氢气" if i else "氧气")
            h, o = 2 << i, 1 << i
            if junior:
                assert f"氢气↑（{h}）" in right and f"氧气↑（{o}）" in right
                assert (2 * h, 2 * o) == (2 * (2 << i), 2 << i)
            else:
                assert f"氢气↑ {h} mol" in right and f"氧气↑ {o} mol" in right
                assert 2 * h == 4 * o == 4 << i
            assert errors[swap].count("↑") == errors[count].count("↑") == 2
            if not i:
                negative, positive = ("负极", "正极") if junior else ("阴极", "阳极")
                assert negative + "氢气" in right and positive + "氧气" in right
                assert positive + "氢气" in errors[swap] and negative + "氧气" in errors[swap]
            else:
                assert right.startswith("氧气") and errors[swap].startswith("氢气")


def test_ionic_equations_grade_precipitate_and_gas_separately_from_splitting():
    for topic, (product, related) in {
        "u01.t06.s2": ("碳酸钙↓", "hc_acid_salt_ratio_err"),
        "u02.t01.s2": ("氢气↑", "hc_redox_e_not_balanced"),
        "u02.t01.s3": ("氢氧化铜↓", "hc_weak_electrolyte_split"),
        "u03.t03.s2": ("氢氧化铝↓", "hc_al_amphoteric_curve_err"),
        "u03.t03.s3": ("氢氧化铝↓", "hc_al_amphoteric_curve_err"),
    }.items():
        k = f"h_chem.{topic}"
        for right, errors in _notation_checks(k):
            assert product in right and related in errors
            assert right.translate(str.maketrans("↓↑", "↑↓")) == errors["jc_eq_missing_cond_arrow"]
            if topic in {"u02.t01.s3", "u03.t03.s2", "u03.t03.s3"}:
                assert "拆" in errors["hc_weak_electrolyte_split"]
        spec = next(s for s in _banks(HIGH) if s["sub_kc_id"] == k)
        for part in (spec, spec["unseen_transfer"]):
            checker = part["steps"][0]["checker"]
            assert checker in {"chemistry.check_ionic_splitting", "chemistry.check_charge_balance"}


def _decimal_misconceptions(canonical):
    """Numeric input accepts omitted zeros. Only the canonical keys are shown as choices."""
    assert len(canonical) == 3
    accepted = canonical.copy()
    for value, code in canonical.items():
        assert re.fullmatch(r"\d+\.\d{2}", value), value
        if value.endswith("0"):
            accepted[value[:-1]] = code
        if value.endswith(".00"):
            accepted[value[:-3]] = code
    return accepted


def test_two_decimal_answers_and_distractors_retain_trailing_zeros():
    from decimal import ROUND_HALF_UP, Decimal

    rules = {
        "j_chem.u02.t07.s1": lambda v, t: v / t,
        "j_chem.u03.t06.s3": lambda n, _: 64 * n / 24,
        "j_chem.u07.t08.s2": lambda m, p: m * p * 70 / (100 * 96),
        "j_chem.u08.t05.s2": lambda sol, _: sol * 100 / (100 + sol),
        "j_chem.u08.t08.s3": lambda m, _: 234 / (m - Decimal("4.66")),
        "h_chem.u02.t07.s2": lambda h, o: (2 * h + 32 * o) / (h + o),
        "h_chem.u04.t04.s2": lambda v, _: 1000 / v,
        "h_chem.u07.t11.s1": lambda x, y: 10 * x / y,
        "h_chem.u10.t07.s3": lambda length, _: ((length / 2) ** 2 + 200**2).sqrt(),
        "h_chem.u13.t08.s3": lambda m, total: 100 * m / total,
    }
    reached = Counter()
    for subject in (JUNIOR, HIGH):
        for sp in _banks(subject):
            k = sp["sub_kc_id"]
            if (
                sp["steps"][-1]["answer_type"] != "numeric"
                or "两位小数" not in sp["stem_zh_template"]
            ):
                continue
            sample = sp["unseen_transfer"]
            fields = {
                name: sp[name]
                for name in ("steps", "final_answer_template", "eedi_choices", "concept_rubric")
            }
            cases = _enumerate_full_variant_envs(sp["variant_pool"])[0]
            for params, env, valid, error in [
                *cases,
                (sample["instantiated_params"], None, True, None),
            ]:
                assert valid, error
                data = (
                    sample
                    if env is None
                    else AtlasRegistry._format_bank_nested(fields, params, env)
                )
                step = data["steps"][-1]
                value = rules[k](Decimal(str(params["qty"])), Decimal(str(params.get("aux", 1))))
                result = str(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
                assert (
                    data.get("final_answer_template", data.get("final_answer"))
                    == step["expected_answer"]
                    == result
                ), (k, params)
                tags = step["distractor_misconceptions"]
                visible = dict(list(tags.items())[:3])
                assert tags == _decimal_misconceptions(visible), (k, params, tags)
                shown = [result, *visible]
                for answer, code in tags.items():
                    if answer in visible:
                        continue
                    grade = _grade_step_answer(
                        expected_answer=result,
                        user_answer=answer,
                        answer_type="numeric",
                        options=[],
                        distractor_misconceptions=tags,
                        step_checker=step["checker"],
                        kc_default_checker=step["checker"],
                        kc_default_plugin="chemistry",
                        subject_id=subject,
                        prompt_zh=step["prompt_zh"],
                        language="zh",
                        unit_suffix=step.get("unit_suffix"),
                    )
                    assert not grade.is_correct and grade.misconception_code == code, (k, answer)
                assert len(set(shown)) == 4 and all(
                    re.fullmatch(r"\d+\.\d{2}", x) for x in shown
                ), (k, shown)
                assert "结果为 " + result in step["action_zh"] == step["hints"][-1]["text_zh"]
                assert any(step["action_zh"] in row["point_zh"] for row in data["concept_rubric"])
                if env is not None:
                    assert {x["text_zh"] for x in data["eedi_choices"]} == set(shown)
                reached[k] += 1
    assert reached.keys() == rules.keys()
    assert sum(reached.values()) == 1139


def test_required_equation_rubrics_match_the_assigned_reaction_and_conditions():
    checked = Counter()
    for subject in JUNIOR, HIGH:
        for spec in _banks(subject):
            k = spec["sub_kc_id"]
            for part in (spec, spec["unseen_transfer"]):
                for step in part["steps"]:
                    if step["answer_type"] != "equation":
                        continue
                    (rubric,) = [r for r in part["concept_rubric"] if r["id"] == "r1"]
                    key = step["expected_answer"]
                    reactions = [
                        r
                        for r in re.findall(r"\$[^$]+\$", rubric["point_zh"])
                        if _MATH_REACTION.search(r)
                    ]
                    assert rubric["required"] and reactions == [key], (k, key, reactions)
                    if k == "j_chem.u06.t02.s1":
                        left, right, _, _, _, condition = _verify_reaction(key)
                        assert set(left) == {"C", "O2"} and set(right) == {"CO2"}
                        assert condition == "点燃" and "完全燃烧" in rubric["point_zh"]
                    checked[subject] += 1
    assert checked == {JUNIOR: 38, HIGH: 88}


def test_shared_equation_and_matrix_branches_keep_each_reaction_in_view():
    expected = {
        "j_chem.u05.t04.s1": {"jc_eq_atom_unbalanced": ("镁", "红磷", "氢原子", "氧原子")},
        "h_chem.u01.t10.s1": {
            "hc_atom_not_balanced": ("高锰酸根", "硝酸铜", "一氧化氮", "氢原子"),
            "hc_redox_e_not_balanced": ("亚铁离子", "锰", "铜原子", "氮原子", "电子"),
        },
    }
    for k, shared in expected.items():
        subject = k.split(".")[0]
        bank = next(x for x in _banks(subject) if x["sub_kc_id"] == k)
        tree = next(x for x in _pack(subject, "trees") if x["sub_kc_id"] == k)
        matrix = bank["steps"][-1]
        assert matrix["step_id"] == "s_matrix_blank"
        for code, terms in shared.items():
            assert code in matrix["distractor_misconceptions"].values()
            branch = offline_tutor_store.get_misconception_branch(k, code)
            assert branch == tree["misconception_index"][code]
            assert branch in tree["misconception_socratic_branches"]
            question = branch["socratic_zh"]
            assert question.endswith("？") and all(term in question for term in terms), (
                k,
                code,
                question,
            )
            assert matrix["expected_answer"] not in question


def test_hydrogen_matrix_requires_balancing_before_mass_conversion():
    k = "j_chem.u05.t04.s1"
    bank = next(sp for sp in _banks(JUNIOR) if sp["sub_kc_id"] == k)
    raw = bank["steps"][-1]
    shown = get_atlas_registry().get_sub_kc_bank_spec(k, seed=17).steps[-1]
    for prompt in (raw["prompt_zh"], shown.prompt_zh):
        lead, box = prompt.split(r"\begin{bmatrix}")
        assert not _MATH_REACTION.search(lead)
        assert set(_find_unresolved_placeholders(prompt)) == {"n1", "n2", "m1", "m3"}
        assert not re.search(r"2\s*[:∶]\s*1\s*[:∶]\s*2", lead)
        assert all(t in lead for t in ("点燃", "氢气", "氧气", "水", "分子个数比", "质量比"))
        assert re.findall(r"\{\{(\w+)\}\}", box) == ["n1", "n2", "m1", "m3"]
        assert " & 2 " in box and " & 32 & " in box
    assert raw["step_id"] == shown.step_id == "s_matrix_blank"
    assert set(raw["options"]) == {"n1", "n2", "m1", "m3"}
    assert all(a in raw["hints"][0]["text_zh"] for a in ("氢原子", "氧原子"))
    assert raw["hints"][1]["sub_expected"] not in raw["hints"][0]["text_zh"]
    assert "2:1:2" in raw["action_zh"] and "4:32:36" in raw["action_zh"]


def test_numeric_feedback_before_matrix_stays_with_current_reactants():
    cases = {
        "j_chem.u05.t04.s1": (
            (2, 1, 3, 4),
            [
                ("hc_atom_not_balanced", "镁原子"),
                ("jc_quant_ratio_unit_err", "反应物总数"),
                ("formula_misapplied", "氧气的下标"),
            ],
        ),
        "h_chem.u01.t10.s1": (
            (5, 2, 7, 8),
            [
                ("hc_ox_state_assign_err", "最终价态"),
                ("formula_misapplied", "零价"),
                ("hc_material_proton_bal_err", "氢离子系数"),
            ],
        ),
    }
    for k, (factors, paths) in cases.items():
        subject = k.split(".")[0]
        sp = next(x for x in _banks(subject) if x["sub_kc_id"] == k)
        tree = next(x for x in _pack(subject, "trees") if x["sub_kc_id"] == k)
        matrix = sp["steps"][-1]
        assert matrix["step_id"] == "s_matrix_blank"
        required = {"s1", "s2", "s_matrix_blank"}
        if subject == JUNIOR:
            required.add("s3")  # The boss lesson also uses this tree.
        assert set(tree["step_branch_index"]) == required
        assert len(matrix["distractor_misconceptions"]) == 80
        assert set(matrix["distractor_misconceptions"].values()).isdisjoint(
            code for code, _ in paths
        )
        assert all(term in tree["misconception_index"][code]["socratic_zh"] for code, term in paths)
        assert {
            row["answer_value"]: row["misconception_code"]
            for row in sp["eedi_choices"]
            if not row["is_correct"]
        } == sp["steps"][1]["distractor_misconceptions"]

        def check(step, quantity):
            assert step["step_id"] == "s2" and step["answer_type"] == "numeric"
            assert float(step["expected_answer"]) == quantity * factors[0]
            assert {float(x): c for x, c in step["distractor_misconceptions"].items()} == {
                f * quantity: c for f, (c, _) in zip(factors[1:], paths, strict=True)
            }

        for params, env, valid, error in _enumerate_full_variant_envs(sp["variant_pool"])[0]:
            assert valid, error
            check(AtlasRegistry._format_bank_nested(sp["steps"][1], params, env), params["qty"])
        hold = sp["unseen_transfer"]
        check(hold["steps"][1], hold["instantiated_params"]["qty"])


def _equation_lesson_pairs(subject, selected):
    trees = {x["sub_kc_id"]: x for x in _pack(subject, "trees")}
    seen = set()
    for spec in _banks(subject):
        k = spec["sub_kc_id"]
        if not selected(k):
            continue
        main = next((st for st in spec["steps"] if st["answer_type"] == "equation"), None)
        if not main:
            continue
        transfer = next(
            st for st in spec["unseen_transfer"]["steps"] if st["answer_type"] == "equation"
        )
        assert main["expected_answer"] == transfer["expected_answer"]
        for field in ("prompt_zh", "why_zh", "action_zh"):
            assert main[field] != transfer[field], (k, field)
        assert trees[k]["step_branch_index"]["s1"]["why_this_step_zh"] == main["why_zh"]
        for part, step in ((spec, main), (spec["unseen_transfer"], transfer)):
            assert part["concept_rubric"][0]["point_zh"] == step["action_zh"], k
            first, mini, worked = step["hints"]
            key = step["expected_answer"]
            assert key not in step["prompt_zh"] + first["prompt_zh"] + mini["prompt_zh"]
            assert first["prompt_zh"] not in step["why_zh"]
            if _parse_reaction(key)[-1]:
                assert "==条件==" in first["prompt_zh"]
            assert worked["text_zh"] == step["action_zh"] and key in worked["text_zh"]
            assert mini["prompt_zh"] not in seen, (k, mini)
            seen.add(mini["prompt_zh"])
            _choice(mini["sub_options"], mini["sub_expected"], k)
            if _helper_answer(step) in first["prompt_zh"]:
                assert all(v in first["prompt_zh"] for v in mini["sub_options"].values()), (
                    k,
                    first,
                )
        yield k, main, transfer


def _helper_answer(step):
    hint = step["hints"][1]
    return hint["sub_options"][hint["sub_expected"]]


def test_junior_equation_transfer_checks_a_new_part_of_the_same_reaction():
    cases = {k: (a, b) for k, a, b in _equation_lesson_pairs(JUNIOR, lambda k: True)}
    assert len(cases) == 19
    for k, (a, b) in cases.items():
        left, right, atoms, *_ = _verify_reaction(a["expected_answer"])
        if "CaCO3" in left and len(left) == 1:
            assert _helper_answer(a) == "氧化钙" and _helper_answer(b) == "两个"
            assert "CaO" in right and atoms["O"] - _formula("CaO")["O"] == 2
        elif "Fe2O3" in left and "HCl" in left:
            assert _helper_answer(a) == "正三价" and _helper_answer(b) == "六个"
            assert left["HCl"][0] == 6 and "FeCl3" in right
        elif "Fe2O3" in left and "CO" in left:
            assert _helper_answer(b) == "三个" and left["CO"][0] == 3
        elif set(left) == {"H2O"}:
            assert _helper_answer(b) == "氢气和氧气后" and all(v[2] == "↑" for v in right.values())
        elif "NaOH" in left:
            assert _helper_answer(a) == _helper_answer(b) == "两个" and left["NaOH"][0] == 2
        elif k == "j_chem.u07.t02.s3":
            assert left["Mg"][0] == right["MgO"][0] == 2 and _helper_answer(a) == "两个"
            assert _helper_answer(b) == "固体增加的质量"
        elif k == "j_chem.u07.t04.s2":
            assert "铁粉" in a["prompt_zh"] and "铁粉" in b["prompt_zh"]
            assert _helper_answer(a) == "铜" and _helper_answer(b) == "硫酸亚铁"
        elif k == "j_chem.u05.t04.s1":
            assert _helper_answer(a) == "正二价" and _helper_answer(b) == "前面的系数"
        elif k == "j_chem.u06.t02.s1":
            assert right["CO2"][2] != "↑" and _helper_answer(b) == "不需要"
        elif k == "j_chem.u05.t08.s2":
            assert right["CO2"][2] == "↑" and _helper_answer(b) == "二氧化碳"


def _ionic_written_ids():
    ids = set()
    for k, step in _written_equations(HIGH):
        a, b, *_ = _verify_reaction(step["expected_answer"])
        if any(_formula(term)["charge"] for term in a.keys() | b.keys()):
            ids.add(k)
    return ids


def test_ionic_equation_transfer_preserves_ionic_species_and_reaction_scope():
    ionic = _ionic_written_ids()
    cases = {k: (a, b) for k, a, b in _equation_lesson_pairs(HIGH, ionic.__contains__)}
    assert len(cases) == len(ionic) == 23
    for k, (main, transfer) in cases.items():
        left, right, _, _, direction, _ = _verify_reaction(main["expected_answer"])
        prompt = transfer["prompt_zh"]
        if "HCO3-" in left:
            assert "钙离子尚充足" in prompt and "碳酸根" == _helper_answer(transfer)
        elif "MnO4-" in left:
            assert left["Fe^2+"][0] == 5 and right["H2O"][0] == 4
            assert "酸性" in prompt and "五" in main["why_zh"]
        elif "Cr2O7^2-" in left:
            assert _helper_answer(main) == "两个" and _helper_answer(transfer) == "三个"
            assert 2 * 3 == left["Fe^2+"][0]
        elif "Br-" in left:
            assert left["Br-"][0] == 4 and right["Br2"][0] == 2
            assert left["Fe^2+"][0] + left["Br-"][0] == 2 * left["Cl2"][0]
            assert "各失去一个电子形成一个溴分子" in main["why_zh"]
        elif "CH3COOH" in left:
            assert direction == "→" and _helper_answer(main) == "醋酸"
        elif "CH3COO-" in left:
            assert direction == "⇌" and _helper_answer(transfer) == "可逆箭头"
        elif "e-" in left:
            assert "正极" in main["prompt_zh"] or "阴极" in main["prompt_zh"]
            assert "电子" in transfer["why_zh"]
        elif "CuO" in left:
            assert "不参与" in prompt and _helper_answer(main) == "水"


def test_molecular_equation_transfer_separates_reactant_use_from_redox_and_yield():
    ionic = _ionic_written_ids()
    cases = {k: (a, b) for k, a, b in _equation_lesson_pairs(HIGH, lambda k: k not in ionic)}
    assert len(cases) == 21
    for k, (main, transfer) in cases.items():
        left, right, _, _, _, condition = _verify_reaction(main["expected_answer"])
        if "HNO3" in left and "Cu" in left:
            retained = right["Cu(NO3)2"][0] * 2
            reduced = right["NO"][0]
            assert retained + reduced == left["HNO3"][0] == 8
            assert "六份" in transfer["why_zh"] and "两份" in transfer["why_zh"]
            assert all("稀硝酸" in st["why_zh"] for st in (main, transfer))
        if "MnO2" in left:
            assert condition == "加热" and left["HCl"][0] == 4
            assert all("浓盐酸" in st["why_zh"] for st in (main, transfer))
        if "CH3COOC6H5" in left:
            assert _helper_answer(transfer) == "两份" and left["NaOH"][0] == 2
            assert "苯酚钠" in transfer["why_zh"] or "两种钠盐" in transfer["why_zh"]
        if "CH3CONH2" in left:
            assert _helper_answer(main) == "乙酸钠" and right["NH3"] == (1, None, "↑")
            assert condition == "加热"
        if "CuCl2" in left or set(left) == {"H2O"}:
            assert "后" in transfer["why_zh"] and condition == "通电"


def _numeric_error_cases(k):
    """Render the whole numeric family, including the fixed transfer with its own givens."""
    subject = k.split(".")[0]
    sp = next(sp for sp in _banks(subject) if sp["sub_kc_id"] == k)
    tree = next(tr for tr in _pack(subject, "trees") if tr["sub_kc_id"] == k)

    def inspect(part, params, transfer):
        for st in part["steps"]:
            for code in set(st["distractor_misconceptions"].values()):
                validate_misconception_metadata(code, context_id=k)
                assert tree["misconception_index"][code]["socratic_zh"].endswith("？")
        step = next(st for st in reversed(part["steps"]) if st["step_id"] != "s_matrix_blank")
        assert step["answer_type"] == "numeric"
        codes = step["distractor_misconceptions"]
        by_value = {}
        for value, code in codes.items():
            assert by_value.setdefault(Fraction(value), code) == code, (k, value, code)
            assert code in MISCONCEPTION_TAXONOMY
            assert tree["misconception_index"][code]["socratic_zh"].endswith("？")
        assert len(by_value) == len(set(by_value.values())) == 3, (k, by_value)
        assert Fraction(step["expected_answer"]) not in by_value
        assert part["concept_rubric"][1]["point_zh"] == step["why_zh"]
        assert (
            part["concept_rubric"][2]["point_zh"]
            == step["action_zh"]
            == step["hints"][2]["text_zh"]
        )
        if transfer:
            assert part["why_zh"] == step["why_zh"] and part["action_zh"] == step["action_zh"]
        else:
            choices = {
                Fraction(o["text_zh"]): o["misconception_code"]
                for o in part["eedi_choices"]
                if not o["is_correct"]
            }
            assert choices == by_value, (k, choices, by_value)
        return (
            params["qty"],
            params.get("aux"),
            part["stem_zh" if transfer else "stem_zh_template"],
            step,
            by_value,
        )

    fields = {
        key: sp[key] for key in ("stem_zh_template", "steps", "concept_rubric", "eedi_choices")
    }
    for params, env, valid, error in _enumerate_full_variant_envs(sp["variant_pool"])[0]:
        assert valid, error
        yield inspect(AtlasRegistry._format_bank_nested(fields, params, env), params, False)
    transfer = sp["unseen_transfer"]
    yield inspect(transfer, transfer["instantiated_params"], True)


def test_ph_distance_distractors_distinguish_reading_neutral_point_and_reflection():
    k = "j_chem.u09.t02.s1"
    readings = {}
    ranks = set()
    for q, _, stem, step, errors in _numeric_error_cases(k):
        assert "25 °C" in stem and "干燥" in stem and "约为" in stem
        answer = int(step["expected_answer"])
        assert answer == abs(q - 7)
        assert errors == {
            q: "jc_quant_ratio_unit_err",
            7: "jc_indicator_acid_alkali_swap",
            14 - q: "formula_misapplied",
        }
        readings[q] = answer
        ranks.add(sum(x < answer for x in errors))
    assert set(readings) == set(range(1, 14)) - {7} and len(ranks) > 1
    assert all(readings[q] == readings[14 - q] for q in readings)
    tree = next(tr for tr in _pack(JUNIOR, "trees") if tr["sub_kc_id"] == k)
    for code, term in [
        ("formula_misapplied", "对称"),
        ("jc_quant_ratio_unit_err", "从零点"),
        ("jc_indicator_acid_alkali_swap", "距离"),
    ]:
        assert term in tree["misconception_index"][code]["socratic_zh"]
    sp = next(sp for sp in _banks(JUNIOR) if sp["sub_kc_id"] == k)
    step = sp["unseen_transfer"]["steps"][0]
    assert "中性" in step["prompt_zh"] and "多少" in step["prompt_zh"]
    assert step["options"][step["expected_answer"]] == "7"
    assert "中性点" in step["why_zh"] and "pH约为7" in step["why_zh"]
    assert "7" not in sp["unseen_transfer"]["stem_zh"] + step["hints"][0]["text_zh"]
    assert "润湿" in step["hints"][1]["prompt_zh"] and _helper_answer(step) == "向中性点靠近"
    assert "pH升高" in step["why_zh"] and "不一定" in step["why_zh"]
    assert all(
        "小于7显酸性" not in p["steps"][0]["hints"][0]["text_zh"]
        for p in (sp, sp["unseen_transfer"])
    )


def test_decimal_distractors_round_only_once_from_the_original_measurements():
    from decimal import ROUND_HALF_UP, Decimal

    # Round the final ratio, including exact ties in the third decimal place.
    models = {
        "j_chem.u02.t07.s1": lambda q, a: (q * a, q, q / (a * 60)),
        "j_chem.u03.t06.s3": lambda q, a: (q * 24 / 64, q, q * 64),
        "h_chem.u04.t04.s2": lambda q, a: (500 / q, 2000 / q, 100 / q),
        "h_chem.u07.t11.s1": lambda q, a: (q / a, a / (10 * q), 100 * q / a),
        "h_chem.u13.t08.s3": lambda q, a: (q / a, 50 * q / a, 10 * q / a),
    }
    cases = Counter()
    ties = set()
    for k, model in models.items():
        for q, a, _, step, errors in _numeric_error_cases(k):
            raw = model(Decimal(q), Decimal(a or 1))
            if any(100 * x % 1 == Decimal("0.5") for x in raw):
                ties.add(k)
            expected = [str(x.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)) for x in raw]
            visible = list(step["distractor_misconceptions"])[:3]
            assert visible == expected, (k, q, a, visible, expected)
            assert set(errors) == set(map(Fraction, expected))
            cases[k] += 1
    assert ties == set(models)
    assert sum(cases.values()) == 571


def test_stp_hydrogen_volume_distinguishes_solution_gas_and_report_precision():
    k = "h_chem.u02.t09.s3"
    sp = next(raw for raw in _banks(HIGH) if raw["sub_kc_id"] == k)
    stems = {get_atlas_registry().get_sub_kc_bank_spec(k, seed=seed).stem_zh for seed in range(50)}
    assert len(stems) == sp["unique_stems"]
    ranks = set()
    seen = set()
    for v, c, stem, st, errors in _numeric_error_cases(k):
        assert all(s in stem for s in ("0 °C", "1 atm", "22.4 L/mol", "干燥", "稀盐酸", "修约前"))
        assert f"{v:.2f} mL" in stem
        printed = f"{c:.4f}" if c < 0.1 else f"{c:.3f}"
        assert f"{printed} mol/L" in stem and "修约前" in st["prompt_zh"]
        mmol = Fraction(v) * Fraction(str(c)) / 2
        answer = mmol * Fraction("22.4")
        assert Fraction(st["expected_answer"]) == answer
        assert errors == {
            2 * answer: "hc_atom_not_balanced",
            Fraction(v, 2): "hc_stp_224_non_gas",
            answer / 1000: "hc_conc_dilute_vol_mix",
        }
        ranks.add(sum(err < answer for err in errors))
        report = f"{float(answer / 1000):#.3g}"
        assert "三位有效数字" in st["why_zh"] and f"{report} L" in st["why_zh"]
        assert "盐酸溶液不能" in st["why_zh"]
        seen.add((v, c))
    assert len(seen) == 221 and (105, 2) in seen and (5, 0.025) in seen and len(ranks) > 1
    tree = next(tr for tr in _pack(HIGH, "trees") if tr["sub_kc_id"] == k)
    for tag, term in [
        ("hc_atom_not_balanced", "氢分子"),
        ("hc_conc_dilute_vol_mix", "毫升"),
        ("hc_stp_224_non_gas", "盐酸溶液"),
    ]:
        assert term in tree["misconception_index"][tag]["socratic_zh"]


def _signed_energy_mistakes(shown):
    aliases = shown.copy()
    for value, code in shown.items():
        assert re.fullmatch(r"[+-]\d+", value)
        if value.startswith("+"):
            aliases[value[1:]] = code
    return aliases


def test_bond_energies_cover_both_signs_and_diagnose_which_term_was_reversed():
    k = "h_chem.u05.t01.s2"
    wrong_sign = "hc_bond_energy_sign_swap"
    sign_counts = Counter()
    stems = {get_atlas_registry().get_sub_kc_bank_spec(k, seed=seed).stem_zh for seed in range(50)}
    assert len(stems) == next(sp for sp in _banks(HIGH) if sp["sub_kc_id"] == k)["unique_stems"]
    for absorbed, released, _, step, errors in _numeric_error_cases(k):
        delta = absorbed - released
        assert step["expected_answer"] == f"{delta:+d}" and delta != 0
        labels = {
            -delta: "hc_hess_law_rev_sign",
            absorbed + released: "formula_misapplied",
            -absorbed - released: wrong_sign,
        }
        assert errors == labels
        assert step["distractor_misconceptions"] == _signed_energy_mistakes(
            {f"{w:+d}": code for w, code in labels.items()}
        )
        sign_counts[delta > 0] += 1
    assert sign_counts == Counter({True: 132, False: 133})  # Transfer has a net release.
    sp = next(s for s in _banks(HIGH) if s["sub_kc_id"] == k)
    for params, env, valid, error in _enumerate_full_variant_envs(sp["variant_pool"])[0]:
        assert valid, error
        term = AtlasRegistry._format_bank_nested(sp["steps"][0], params, env)
        assert int(term["expected_answer"]) == -params["aux"]
        assert term["distractor_misconceptions"] == {
            f"{params['aux']:+d}": wrong_sign,
            str(params["aux"]): wrong_sign,
        }
    tree = next(t for t in _pack(HIGH, "trees") if t["sub_kc_id"] == k)
    for code, word in [
        ("hc_hess_law_rev_sign", "反过来"),
        ("formula_misapplied", "成键也"),
        (wrong_sign, "断键也"),
    ]:
        assert word in tree["misconception_index"][code]["socratic_zh"]


def test_cation_counts_offer_distinct_shell_neutral_and_sign_errors():
    k = "h_chem.u03.t05.s2"
    shells = {
        3: (2, 1),
        4: (2, 2),
        11: (2, 8, 1),
        12: (2, 8, 2),
        13: (2, 8, 3),
        19: (2, 8, 8, 1),
        20: (2, 8, 8, 2),
    }
    seen = set()
    for z, _, stem, step, errors in _numeric_error_cases(k):
        lost = shells[z][-1]
        remaining = sum(shells[z][:-1])
        assert z == sum(shells[z]) and int(step["expected_answer"]) == remaining
        assert errors == {
            z: "jc_ion_diagram_neutral_mix",
            z - (2 if lost == 1 else 1): "jc_electron_shell_rule_err",
            z + lost: "hc_nuclide_mass_num_err",
        }
        assert "基态" in stem and "全部最外层" in stem
        assert sum(0 < n < z for n in errors) == 1
        seen.add(z)
    assert seen == shells.keys()
    tree = next(t for t in _pack(HIGH, "trees") if t["sub_kc_id"] == k)
    for code, fragment in [
        ("jc_ion_diagram_neutral_mix", "相等"),
        ("jc_electron_shell_rule_err", "内层"),
        ("hc_nuclide_mass_num_err", "加上正电荷数"),
        ("jc_electron_shell_rule_err", "最外层"),
    ]:
        assert fragment in tree["misconception_index"][code]["socratic_zh"]
    sp = next(s for s in _banks(HIGH) if s["sub_kc_id"] == k)
    for p in (sp, sp["unseen_transfer"]):
        assert set(p["steps"][0]["distractor_misconceptions"].values()) == {
            "jc_electron_shell_rule_err"
        }


def test_mean_molar_mass_errors_are_interior_weightings_not_pure_gases():
    k = "h_chem.u02.t07.s2"
    ranks = set()
    count = 0

    def hundredths(n, d):
        return Fraction((200 * n + d) // (2 * d), 100)

    for h, o, stem, step, errors in _numeric_error_cases(k):
        assert "未发生反应" in stem and "保留两位小数" in stem
        correct = hundredths(2 * h + 32 * o, h + o)
        assert Fraction(step["expected_answer"]) == correct
        wrong_weights = Fraction(17) if h != o else hundredths(2 * 2 + 32 * 32, 2 + 32)
        moles_from_grams = Fraction(h, 2) + Fraction(o, 32)
        wrong_units = hundredths((h + o) * moles_from_grams.denominator, moles_from_grams.numerator)
        assert errors == {
            wrong_weights: "formula_misapplied",
            wrong_units: "jc_quant_ratio_unit_err",
            hundredths(2 * h + 16 * o, h + o): "hc_molar_mass_na_unit",
        }
        assert all(2 < x < 32 for x in errors)
        ranks.add(sum(x < correct for x in errors))
        count += 1
    assert count == 91 and len(ranks) > 1
    tree = next(tr for tr in _pack(HIGH, "trees") if tr["sub_kc_id"] == k)
    for code, term in [
        ("formula_misapplied", "算术平均数"),
        ("jc_quant_ratio_unit_err", "克数"),
        ("hc_molar_mass_na_unit", "氧分子"),
    ]:
        assert term in tree["misconception_index"][code]["socratic_zh"]


def test_gas_scaling_checks_given_volume_instead_of_assuming_one_mole():
    k = "h_chem.u02.t07.s3"
    count = 0
    ranks = set()
    for volume, n, stem, st, errors in _numeric_error_cases(k):
        assert ("相同温度和压强" in stem or "同温同压" in stem) and "理想气体" in stem
        answer = Fraction(st["expected_answer"])
        assert answer * Fraction(str(n)) == 12 * volume
        assert all(value.denominator == 1 for value in errors)
        assert "标准状况" in st["why_zh"] and "22.4 L/mol" in st["why_zh"]
        assert all(re.fullmatch(r"\d+", label) for label in st["distractor_misconceptions"])
        assert errors == {
            12 * volume: "jc_quant_ratio_unit_err",
            volume * (12 - Fraction(str(n))): "formula_misapplied",
            volume: "hc_avogadro_tp_cond_miss",
        }
        ranks.add(sum(x < answer for x in errors))
        count += 1
    assert count == 136 and len(ranks) > 1
    sp = next(sp for sp in _banks(HIGH) if sp["sub_kc_id"] == k)
    for params, env, valid, error in _enumerate_full_variant_envs(sp["variant_pool"])[0]:
        assert valid, error
        st = AtlasRegistry._format_bank_nested(sp["steps"][0], params, env)
        n = Fraction(str(params["aux"]))
        assert Fraction(st["expected_answer"]) * n == 12
        assert {Fraction(x): tag for x, tag in st["distractor_misconceptions"].items()} == {
            12 - n: "formula_misapplied"
        }
    tree = next(t for t in _pack(HIGH, "trees") if t["sub_kc_id"] == k)
    for code, word in [
        ("jc_quant_ratio_unit_err", "全部气体"),
        ("formula_misapplied", "差值"),
        ("hc_avogadro_tp_cond_miss", "总体积"),
    ]:
        assert word in tree["misconception_index"][code]["socratic_zh"]


def _check_chemistry_combination_clues(subject):
    """Check the first hint before the learner sees the worked comparison."""
    seen = Counter()

    def exposed(k, clue, answer):
        parts = re.split("[①②③④]", answer)[1:]
        assert 2 <= len(parts) <= 4 and len(clue.strip()) >= 6
        for raw in parts:
            label = raw.strip()
            if len(label) >= 2:
                assert label not in clue, (k, label, clue)

    for layer in ("banks", "variants", "boss"):
        items = (
            _banks(subject) if layer == "banks" else (row["spec"] for row in _pack(subject, layer))
        )
        for sp in items:
            pool = sp["variant_pool"]
            if not pool.get("scenarios"):
                continue
            k = sp["sub_kc_id"]
            first = sp["steps"][-1]["hints"][0]
            assert first["text_zh"] == first["prompt_zh"] == "{clue}"
            if layer == "variants":
                assert pool["derived"]["clue"] == "clue_by_note[note]"
                (by_note,) = pool["params"]["clue_by_note"]
            for case in pool["scenarios"]:
                clue = by_note[case["note"]] if layer == "variants" else case["clue"]
                exposed(k, clue, case["ok"])
                seen[layer] += 1
            hold = sp["unseen_transfer"]
            hint = hold["steps"][-1]["hints"][0]
            assert hint["text_zh"] == hint["prompt_zh"]
            exposed(k, hint["prompt_zh"], hold["final_answer"])
            seen[layer] += 1
    return seen


def test_junior_combination_clues_do_not_repeat_an_answer_component():
    assert _check_chemistry_combination_clues(JUNIOR) == Counter(banks=5486, boss=1820)


def test_senior_combination_clues_do_not_repeat_an_answer_component():
    assert _check_chemistry_combination_clues(HIGH) == Counter(
        banks=7982, variants=25792, boss=2860
    )


def test_dilute_water_product_separates_total_hydrogen_from_water_contribution():
    counts = Counter()
    for acid, k in [(True, "h_chem.u07.t02.s3"), (False, "h_chem.u07.t03.s1")]:
        sp = next(item for item in _banks(HIGH) if item["sub_kc_id"] == k)
        for part in (sp, sp["unseen_transfer"]):
            first = part["steps"][0]
            assert first["why_zh"] == part["concept_rubric"][0]["point_zh"]
            assert set(first["distractor_misconceptions"].values()) == {"hc_kw_temp_neutral_ph7"}
        for ph, _, stem, step, errors in _numeric_error_cases(k):
            assert "25 °C" in stem and "10⁻¹⁴" in stem and "浓度近似" in stem
            oh = Fraction(1, 10**14) / Fraction(1, 10**ph)
            answer = int(step["expected_answer"])
            assert Fraction(1, 10**answer) == oh
            assert (answer > 7) == acid
            assert errors == {
                ph: "hc_water_ion_suppress_err" if acid else "hc_ph_mix_no_neutralize",
                7: "hc_kw_temp_neutral_ph7",
                (ph + 14 if acid else ph - 7): "formula_misapplied",
            }
            if acid:
                assert "氢离子总浓度" in step["why_zh"] and "等于氢氧根浓度" in step["why_zh"]
            else:
                assert "小于7" in step["why_zh"]
            counts[acid] += 1
        tree = next(t for t in _pack(HIGH, "trees") if t["sub_kc_id"] == k)
        assert ("相除" if acid else "距离") in tree["misconception_index"]["formula_misapplied"][
            "socratic_zh"
        ]
        assert "pH 为" not in tree["step_branch_index"]["s1"]["everyday_analogy_zh"]
    assert counts == Counter({True: 5, False: 6})


def test_nonstandard_neutral_ph_uses_ion_product_then_titrant_volume():
    k = "h_chem.u07.t03.s4"
    sp = next(sp for sp in _banks(HIGH) if sp["sub_kc_id"] == k)
    tree = next(t for t in _pack(HIGH, "trees") if t["sub_kc_id"] == k)
    for part in (sp, sp["unseen_transfer"]):
        st = part["steps"][0]
        assert set(st["distractor_misconceptions"].values()) == {"jc_quant_ratio_unit_err"}
        assert "毫" in st["hints"][1]["prompt_zh"]
        assert st["why_zh"] == part["concept_rubric"][0]["point_zh"]
    assert "小数点" in tree["misconception_index"]["jc_quant_ratio_unit_err"]["socratic_zh"]
    assert "20 毫升" not in tree["step_branch_index"]["s1"]["everyday_analogy_zh"]
    volumes = set()
    for q, _, stem, st, errors in _numeric_error_cases(k):
        assert "保持该温度" in stem and "10⁻¹²" in stem and "pH为6" in stem
        assert "0.020 mol/L" in stem and "0.010 mol/L" in stem
        pkw = int(
            re.search(r"离子积为10⁻([⁰¹²³⁴⁵⁶⁷⁸⁹]+)", stem)[1].translate(
                str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹", "0123456789")
            )
        )
        endpoint = int(re.search(r"pH为(\d+)", stem)[1])
        assert 2 * endpoint == pkw
        assert Fraction(20, 1000) * q == Fraction(10, 1000) * Fraction(st["expected_answer"])
        assert errors == {
            q: "hc_ph_mix_no_neutralize",
            Fraction(q, 2): "formula_misapplied",
            3 * q: "hc_conc_dilute_vol_mix",
        }
        for value, term in [(q, "等体积"), (Fraction(q, 2), "颠倒"), (3 * q, "总体积")]:
            assert term in tree["misconception_index"][errors[value]]["socratic_zh"]
        assert "为12" in st["why_zh"] and "中性" in st["why_zh"] and "1∶1" in st["why_zh"]
        volumes.add(q)
    assert volumes == set(range(1, 13))


def _check_independent_chemistry_scaffolds(subject):
    """Neither a preparatory hint nor the comparison may recycle a component verbatim."""
    total = Counter()
    examples = set()
    assessed = set()
    all_probes = set()

    def pieces(text):
        return {item.strip() for item in re.split("[①②③④]", text)[1:]}

    def check(k, part, q, a, mini):
        questions = pieces(q)
        answers = pieces(a)
        assert questions and answers
        seen = set()
        for step in part["steps"][:-1]:
            questions.add(step["prompt_zh"])
        assessed.update(questions)
        answers.update(st["options"][st["expected_answer"]] for st in part["steps"][:-1])
        for step in part["steps"]:
            h = mini if step is part["steps"][-1] else step["hints"][1]
            prompt = h["prompt_zh"]
            expected = h["sub_options"][h["sub_expected"]]
            all_probes.add(prompt)
            assert answers.isdisjoint(h["sub_options"].values()), (k, h, answers)
            assert prompt == h["text_zh"] and prompt not in questions | seen, (k, prompt, q)
            assert prompt != step["prompt_zh"], (k, prompt)
            assert "{" not in prompt + expected and "}" not in prompt + expected, (
                k,
                prompt,
                expected,
            )
            seen.add(prompt)
        examples.add(mini["prompt_zh"])

    for layer in ("banks", "variants", "boss"):
        specs = _banks(subject) if layer == "banks" else (r["spec"] for r in _pack(subject, layer))
        for sp in specs:
            pool = sp["variant_pool"]
            if not pool.get("scenarios"):
                continue
            k = sp["sub_kc_id"]
            template = sp["steps"][-1]["hints"][1]
            for case in pool["scenarios"]:
                mini = AtlasRegistry._format_bank_nested(template, case, {})
                check(k, sp, case["sc"], case["ok"], mini)
                total[layer] += 1
            transfer = sp["unseen_transfer"]
            check(
                k,
                transfer,
                transfer["stem_zh"],
                transfer["final_answer"],
                transfer["steps"][-1]["hints"][1],
            )
            total[layer] += 1
    assert all_probes.isdisjoint(assessed), sorted(all_probes & assessed)[:4]
    return total, len(examples)


def test_junior_scaffolds_use_separate_examples_at_every_step():
    total, examples = _check_independent_chemistry_scaffolds(JUNIOR)
    assert total == Counter(banks=5486, boss=1820)
    assert examples >= 300


def test_senior_scaffolds_use_separate_examples_at_every_step():
    total, examples = _check_independent_chemistry_scaffolds(HIGH)
    assert total == Counter(banks=7982, variants=25792, boss=2860)
    assert examples >= 1200


def _chemistry_component_records(subject, topic):
    """Yield each question with its keyed answer, including dormant lookup rows."""
    for layer in ("banks", "variants", "boss"):
        specs = _banks(subject) if layer == "banks" else (r["spec"] for r in _pack(subject, layer))
        for sp in specs:
            if not sp["sub_kc_id"].startswith(topic + "."):
                continue
            pool = sp["variant_pool"]
            if not pool.get("scenarios"):
                continue
            params = pool.get("params", {})
            if "review_by_follow" in params:
                for prompt, answer in zip(
                    params["review_by_follow"][0], params["right_by_follow"][0], strict=True
                ):
                    yield layer, "lookup", prompt, answer
            for item in (sp, sp["unseen_transfer"]):
                for step in item["steps"][:-1]:
                    yield layer, "step", step["prompt_zh"], step["options"][step["expected_answer"]]
            for item in [*pool["scenarios"], sp["unseen_transfer"]]:
                if "sc" in item:
                    group, prompt, answer = "case", item["sc"], item["ok"]
                else:
                    group, prompt, answer = "transfer", item["stem_zh"], item["final_answer"]
                questions = re.split("[①②③④]", prompt)[1:]
                answers = re.split("[①②③④]", answer)[1:]
                for q, label in zip(questions, answers, strict=True):
                    yield layer, group, q.strip(), label.strip()


def test_diamond_neighbor_projection_specifies_a_conventional_cell_and_a_pair():
    topic = "h_chem.u10.t06"
    k = topic + ".s4"
    counts = Counter()
    for layer, group, q, answer in _chemistry_component_records(HIGH, topic):
        if "投影长度各占" in q or "以顶点为原点，最近邻" in q:
            assert "金刚石的常规立方晶胞" in q and "顶点" in q and "体对角线" in q
            assert answer == "四分之一"
            counts[layer, group] += 1
        if "616 pm" in q:
            assert "常规立方晶胞" in q and answer == f"{616 // 2 // 2} pm"
        if "金刚石" in q and "最近邻" in q and "体对角线" in q and "几分之一" in q:
            assert "常规立方晶胞" in q and "体对角线的四分之一" in answer
    assert counts == Counter(
        {
            ("banks", "transfer"): 1,
            ("variants", "case"): 38,
            ("variants", "lookup"): 5,
            ("variants", "transfer"): 4,
        }
    )
    bank = next(sp for sp in _banks(HIGH) if sp["sub_kc_id"] == k)
    for sp in [bank, *(v["spec"] for v in _pack(HIGH, "variants") if v["sub_kc_id"] == k)]:
        for part in (sp, sp["unseen_transfer"]):
            st = part["steps"][0]
            hint = st["hints"][0]["text_zh"]
            assert "四分之一" not in hint and "154" not in hint
            assert st["why_zh"] == part["concept_rubric"][0]["point_zh"]
            if "空隙" in st["prompt_zh"]:
                assert "四面体空隙" in st["why_zh"] and "金刚石" not in st["why_zh"]
    tree = next(t for t in _pack(HIGH, "trees") if t["sub_kc_id"] == k)
    assert tree["step_branch_index"]["s1"]["why_this_step_zh"] == bank["steps"][0]["why_zh"]
    last = bank["unseen_transfer"]["steps"][-1]
    assert "616 ÷ 2 ÷ 2" in last["why_zh"]
    for letter, code in last["distractor_misconceptions"].items():
        s = tree["misconception_index"][code]["socratic_zh"]
        assert ("体心" if "308 pm" in last["options"][letter] else "均摊权重") in s


def test_starch_glucose_evidence_distinguishes_conversion_from_non_detection():
    topic = "h_chem.u12.t08"
    k = topic + ".s3"
    checks = Counter()
    for layer, group, q, answer in _chemistry_component_records(HIGH, topic):
        if "原淀粉水解到" in q or "按教材检验可判断到" in q:
            assert "数据无误" in q and "定量" in q
            start, mass, percent = map(Fraction, re.findall(r"[0-9]+\.[0-9]+", q))
            assert start == mass * percent / 100 and answer == "充分水解"
            checks["carbon", group] += 1
        if answer == "已生成还原糖":
            assert "原样对照" in q and "砖红色" in q and "检出还原糖" not in q
            checks["copper", group] += 1
    assert checks == Counter(
        {
            ("carbon", "case"): 41,
            ("carbon", "lookup"): 4,
            ("carbon", "transfer"): 3,
            ("copper", "case"): 32,
            ("copper", "lookup"): 4,
            ("copper", "transfer"): 1,
            ("copper", "step"): 1,
        }
    )
    for layer in ("banks", "variants", "trees", "feynman"):
        entries = (
            _banks(HIGH) if layer == "banks" else (r.get("spec", r) for r in _pack(HIGH, layer))
        )
        for row in entries:
            if not row["sub_kc_id"].startswith(topic + "."):
                continue
            assert all(
                "就能区分未水解" not in text and "尚未开始水解" not in text
                for _, text in _fields(row)
            )
            if layer in ("trees", "feynman"):
                if row["sub_kc_id"] == k:
                    note = (
                        row["why_invent_zh"]
                        if layer == "feynman"
                        else row["step_branch_index"]["s2"]["why_this_step_zh"]
                    )
                    assert "较短糖链" in note
                continue
            pool = row["variant_pool"]
            for sc in pool.get("scenarios", []):
                if "原淀粉水解到" in sc["sc"]:
                    assert "7.20 g" in pool["params"]["reason_by_note"][0][sc["note"]]
            if row["sub_kc_id"] == k and layer == "banks":
                st = row["unseen_transfer"]["steps"][-1]
                assert "碳守恒" in st["why_zh"] and "碱性" in st["why_zh"]
                assert len(set(st["distractor_misconceptions"].values())) == 3
                for a, tag in st["distractor_misconceptions"].items():
                    question = offline_tutor_store.get_misconception_branch(k, tag)["socratic_zh"]
                    assert {"A": "水当成干扰", "B": "残酸", "D": "碳"}[a] in question


def test_carbonate_titration_endpoints_compare_incremental_volumes():
    topic = "h_chem.u07.t05"
    k = topic + ".s3"
    counts = Counter()
    for _, _, q, answer in _chemistry_component_records(HIGH, topic):
        if answer == "碳酸氢根":
            assert "酚酞终点" in q and "碳酸钠" in q
            counts["ion"] += 1
        if answer not in ("第一段", "第二段", "碳酸钠分段耗酸比为1∶1"):
            continue
        assert "同一浓度" in q and "单独" in q
        assert q.index("酚酞") < q.index("甲基橙") and "忽略终点误差" in q
        for carbonate, extra in ((1, 1), (2, 3), (5, 1)):
            early = carbonate + (extra if "氢氧化钠" in q else 0)
            late = carbonate + (extra if "碳酸氢钠" in q else 0)
            if early == late:
                assert "纯碳酸钠" in q and "1∶1" in answer
            else:
                assert answer == ("第一段" if early > late else "第二段")
        counts[answer] += 1
    assert counts == Counter({"第一段": 28, "第二段": 39, "碳酸钠分段耗酸比为1∶1": 35, "ion": 44})
    s = next(sp for sp in _banks(HIGH) if sp["sub_kc_id"] == k)
    for sp in [s, *(v["spec"] for v in _pack(HIGH, "variants") if v["sub_kc_id"] == k)]:
        part = sp["unseen_transfer"]
        st = part["steps"][0]
        assert "碳酸氢根" not in st["hints"][0]["text_zh"]
        assert "酚酞终点" in st["why_zh"] == part["concept_rubric"][0]["point_zh"]
        assert set(st["distractor_misconceptions"].values()) == {"hc_titration_indicator_err"}
        assert "①" in part["why_zh"] and "②" in part["why_zh"]
    tree = next(t for t in _pack(HIGH, "trees") if t["sub_kc_id"] == k)
    assert tree["step_branch_index"]["s1"]["why_this_step_zh"] == s["steps"][0]["why_zh"]
    assert "累计" in tree["step_branch_index"]["s2"]["why_this_step_zh"]


def test_charge_balance_counts_valence_and_separates_hydrolysis_from_neutral_titration():
    charge = "hc_charge_not_balanced"
    units = "jc_quant_ratio_unit_err"
    omitted = "hc_conc_dilute_vol_mix"
    counts = Counter()
    for i in (1, 2, 3):
        k = f"h_chem.u07.t08.s{i}"
        for q, a, stem, st, errors in _numeric_error_cases(k):
            assert "25 °C" in stem
            result = Fraction(st["expected_answer"])
            if i == 1:
                assert "中性" in stem and result - a == 2 * q
                assert errors == {
                    q + a: charge,
                    2 * (q + a): "formula_misapplied",
                    a: "hc_hydrolysis_ion_order",
                }
            elif i == 2:
                assert "仅由醋酸钠和水" in stem and "500 mL" in stem
                assert result * Fraction(500, 1000) == q
                assert errors == {
                    q: omitted,
                    4 * q: "hc_material_proton_bal_err",
                    Fraction(q, 500): units,
                }
                assert "物料守恒" in st["why_zh"] and "电荷守恒" in st["why_zh"]
            else:
                assert "中性" in stem and "100 mL" in stem
                assert result * Fraction(100, 1000) == q
                assert errors == {q: omitted, Fraction(q, 100): units, 20 * q: charge}
                assert (
                    "总体积" in st["hints"][1]["prompt_zh"] or "体积" in st["hints"][0]["text_zh"]
                )
            assert min(errors) < result < max(errors)
            counts[i] += 1
        tree = next(r for r in _pack(HIGH, "trees") if r["sub_kc_id"] == k)
        if i == 3:
            assert "化学计量点" in tree["step_branch_index"]["s1"]["why_this_step_zh"]
        if i in (2, 3):
            assert "毫升" in tree["misconception_index"][units]["socratic_zh"]
        sp = next(r for r in _banks(HIGH) if r["sub_kc_id"] == k)
        for part in (sp, sp["unseen_transfer"]):
            first = part["steps"][0]
            if i == 2:
                assert "<=>" in first["expected_answer"]
            else:
                assert set(first["distractor_misconceptions"].values()) == {charge}
    assert counts == Counter({1: 109, 2: 12, 3: 13})


def test_piston_expansion_requires_a_moving_boundary_and_water_column_pressure_drop():
    k = "j_chem.u01.t07.s2"
    tr = next(sp for sp in _banks(JUNIOR) if sp["sub_kc_id"] == k)["unseen_transfer"]
    stem = tr["stem_zh"]
    first, second = stem.split("②")
    assert all(term in first for term in ("一定量", "活塞可自由滑动", "外界压强不变", "升温"))
    assert "松手冷却" in second and "水沿导管上升" in second
    step = tr["steps"][-1]
    assert (
        step["options"][step["expected_answer"]] == tr["final_answer"] == "① 膨胀　② 管内压强减小"
    )
    assert "体积不变" in tr["why_zh"] and "刚性" in tr["why_zh"] and "大气压" in tr["why_zh"]
    assert tr["why_zh"] == tr["concept_rubric"][1]["point_zh"] == step["why_zh"]
    tree = next(row for row in _pack(JUNIOR, "trees") if row["sub_kc_id"] == k)
    assert "活塞" in tree["step_branch_index"]["s2"]["why_this_step_zh"]
    texts = {row["key"]: row["text"] for row in tr["final_options"]}
    assert texts == step["options"]
    errors = step["distractor_misconceptions"]
    assert len(set(errors.values())) == 3
    for key, code in errors.items():
        option = texts[key]
        bridge = validate_misconception_metadata(code, context_id=k)["bridge_zh"]
        if "体积不变" in option and "压强增大" in option:
            assert "变量" in bridge
        elif "体积不变" in option:
            assert "热胀冷缩" in bridge
        else:
            assert "气密性" in bridge and "液面差" in bridge
        clue = tree["misconception_index"][code]["socratic_zh"]
        if "体积不变" in option:
            assert "活塞" in clue
        if "压强增大" in option:
            assert "水柱" in clue
        assert code == next(r["misconception_code"] for r in tr["final_options"] if r["key"] == key)


def _chemistry_explanations(subject, unit):
    """Pair each component with the same explanation across combinations and transfers."""
    notes = {}
    early = []

    def record(k, stem, answer, reason):
        def split(text):
            return tuple(v.strip() for v in re.split("[①②③④]", text)[1:])

        questions = split(stem)
        labels = split(answer)
        points = split(reason)
        assert len(questions) == len(labels) == len(points) >= 2, (k, stem, reason)
        for q, label, point in zip(questions, labels, points, strict=True):
            assert point and point != label and point.endswith("。"), (k, q, point)
            assert notes.setdefault(q, (label, point)) == (label, point), (k, q, point)

    for sp in _all_chem_questions(subject):
        k = sp["sub_kc_id"]
        pool = sp["variant_pool"]
        if not k.startswith(subject + "." + unit + ".") or not pool.get("scenarios"):
            continue
        step = sp["steps"][-1]
        assert step["why_zh"] == sp["concept_rubric"][1]["point_zh"] == "{reason}"
        assert "{reason}" in step["action_zh"] == step["hints"][2]["text_zh"]
        for scenario in pool["scenarios"]:
            if "reason" in scenario:
                reason = scenario["reason"]
            else:
                assert pool["derived"]["reason"] == "reason_by_note[note]"
                reason = pool["params"]["reason_by_note"][0][scenario["note"]]
            record(k, scenario["sc"], scenario["ok"], reason)
        transfer = sp["unseen_transfer"]
        step = transfer["steps"][-1]
        assert step["why_zh"] == transfer["concept_rubric"][1]["point_zh"] == transfer["why_zh"]
        assert step["why_zh"] in step["action_zh"] == step["hints"][2]["text_zh"]
        record(k, transfer["stem_zh"], transfer["final_answer"], step["why_zh"])
        for part in (sp, transfer):
            early.extend((k, st) for st in part["steps"][:-1])
    for k, step in early:
        q = step["prompt_zh"]
        if q in notes:
            label, point = notes[q]
            assert step["options"][step["expected_answer"]] == label, (k, q, label)
            assert (
                point == step["why_zh"]
                and label in step["action_zh"]
                and point in step["action_zh"] == step["hints"][2]["text_zh"]
            ), (k, q, step)
    return {q: point for q, (_, point) in notes.items()}


def test_junior_intro_observations_explain_each_component():
    notes = _chemistry_explanations(JUNIOR, "u01")
    assert len(notes) == 128
    for q, terms in (
        ("用铜制作导线主要利用什么性质？", ("电流", "发热")),
        ("只观察到两种有色液体混合后颜色改变，能否直接确认发生化学变化？", ("叠加", "新物质")),
        ("用烧杯检验蜡烛燃烧产物时，烧杯原先潮湿会干扰对哪种产物的判断？", ("水珠", "原来")),
        (
            "量筒先仰视读数，倒出液体后俯视读数，实际倒出量比读数之差怎样？",
            ("初读数偏小", "终读数偏大", "偏小"),
        ),
        ("物码放反，砝码20 g、游码1 g，物体实际质量是多少？", ("右盘", "19 g")),
        (
            "一定量空气封在水平放置的活塞筒内，活塞可自由滑动，外界压强不变。用手捂暖筒身使空气升温，重新平衡后空气的体积怎样变化？",
            ("膨胀", "体积不变", "压强"),
        ),
    ):
        assert all(term in notes[q] for term in terms), (q, notes[q])


def test_catalyst_direction_questions_state_the_naming_convention():
    found = Counter()
    for layer, kind, q, answer in _chemistry_component_records(JUNIOR, "j_chem.u02.t06"):
        assert "催化剂是否只能加快" not in q
        if "广义" in q:
            assert "改变反应速率" in q and answer == "广义用法也包括减慢"
            found[layer, kind] += 1
    assert found == Counter({("banks", "case"): 15, ("boss", "step"): 1})
    k = "j_chem.u02.t06.s2"
    boss = next(r["spec"] for r in _pack(JUNIOR, "boss") if r["spec"]["sub_kc_id"] == k)
    st = next(
        step
        for part in (boss, boss["unseen_transfer"])
        for step in part["steps"]
        if "广义" in step["prompt_zh"]
    )
    assert "抑制剂" in st["why_zh"] and "催化剂加快" in st["why_zh"]
    assert not any(word in st["hints"][0]["text_zh"] for word in ("加快", "减慢"))
    for sp in _banks(JUNIOR):
        for sc in sp["variant_pool"].get("scenarios", ()):
            if "广义" in sc["sc"]:
                assert "抑制剂" in sc["reason"] and "催化剂也可能减慢" not in sc["ok"]


def test_air_volume_loss_controls_gas_balance_pressure_and_temperature():
    variants = Counter()
    for _, _, q, a in _chemistry_component_records(JUNIOR, "j_chem.u02.t02"):
        if "250 mL" in q:
            assert "五分之一" in q and "原温和原压" in q
            assert a == f"{250 // 5} mL"
            variants["estimate"] += 1
        if a == "五分之一":
            assert "氧气完全消耗" in q and "其他气体" in q and "气压" in q
            variants["fraction"] += 1
        if a == "21 mL":
            assert "同温同压" in q and 100 - 79 == int(a.split()[0])
            variants["measured"] += 1
        if "逸出一部分" in q:
            assert "没有空气漏入" in q and "偏大" in a
            variants["escape"] += 1
        if "冷却时外界空气漏入" in q:
            assert "反应结束" in q and "偏小" in a
            variants["entry"] += 1
        if a == "反应前":
            assert "相同压强" in q and "温度" in q
            variants["read"] += 1
    assert set(variants) == {
        "estimate",
        "fraction",
        "measured",
        "escape",
        "entry",
        "read",
    }, variants
    for tree in _pack(JUNIOR, "trees"):
        k = tree["sub_kc_id"]
        if k.startswith("j_chem.u02.t02.") and not k.endswith("s4"):
            assert (
                "进水量" in tree["misconception_index"]["jc_red_p_water_level_err"]["socratic_zh"]
            )


def test_oxygen_comparisons_do_not_give_away_the_property_or_the_method():
    checks = Counter()
    for _, _, q, a in _chemistry_component_records(JUNIOR, "j_chem.u02"):
        if a == "燃烧":
            assert "火星四射" in q and "哪一种进行得快" not in q
            checks["rate"] += 1
        if a == "氢气燃烧有1种产物":
            assert "水" not in q and "点燃" in q
            checks["product"] += 1
        if a == "高锰酸钾法":
            assert "常温" not in q and "二氧化锰" in q
            checks["method"] += 1
        if a == "先移导管":
            assert "排水法" in q
            checks["collection"] += 1
        if a == "最终氧气体积":
            assert "同温同压" in q and "充分反应" in q
            checks["yield"] += 1
        if a == "二氧化硫":
            assert "产物" in q
            checks["sulfur"] += 1
    assert len(checks) == 6, checks
    for sp in _all_chem_questions(JUNIOR):
        if not sp["sub_kc_id"].startswith("j_chem.u02."):
            continue
        for case in sp["variant_pool"].get("scenarios", []):
            for key in ("w1", "w2", "w3"):
                assert not any(
                    bait in case[key]
                    for bait in (
                        "过氧化氢常温法",
                        "使氧气变成液体",
                        "空气中没有水蒸气",
                        "铁的元素种类",
                    )
                )


def test_air_and_oxygen_items_match_physical_conditions_to_each_explanation():
    notes = _chemistry_explanations(JUNIOR, "u02")
    assert len(notes) == 157
    for term, words in (
        ("250 mL", ("五分之一", "50 mL", "200 mL")),
        ("外界空气漏入", ("进水体积减小", "偏小")),
        ("广义的催化剂", ("抑制剂", "加快")),
        ("100 mL干燥空气", ("21 mL", "79 mL")),
        ("液态空气分离制氧", ("氧分子", "物理变化")),
        ("主要改变什么", ("过氧化氢", "理论产氧量")),
        ("每克制氧剂", ("分母", "投入")),
    ):
        assert any(term in q and all(w in t for w in words) for q, t in notes.items()), term
    for name, condition in (("KClO3", "加热"), ("H2O2", "二氧化锰"), ("KMnO4", "加热")):
        assert any(
            name in value and condition in value and r"\uparrow" in value
            for value in notes.values()
        )


def _check_first_chemistry_clues(subject, unit):
    """An L1 prompt follows the specific question even when neighboring prompts change."""
    hints = {}

    def add(k, stem, clue):
        qs = [v.strip() for v in re.split("[①②③④]", stem)[1:]]
        tips = [v.strip() for v in re.split("[①②③④]", clue)[1:]]
        assert len(qs) == len(tips) >= 2, (k, stem, clue)
        assert len(tips) == len(set(tips)), (k, tips)
        for q, tip in zip(qs, tips, strict=True):
            assert tip.endswith(("。", "？")) and len(tip) >= 8 and q != tip, (k, q, tip)
            assert hints.setdefault(q, tip) == tip, (k, q, tip)

    for sp in _all_chem_questions(subject):
        k = sp["sub_kc_id"]
        pool = sp["variant_pool"]
        if not k.startswith(subject + "." + unit + ".") or not pool.get("scenarios"):
            continue
        for sc in pool["scenarios"]:
            c = sc["clue"] if "clue" in sc else pool["params"]["clue_by_note"][0][sc["note"]]
            add(k, sc["sc"], c)
        tr = sp["unseen_transfer"]
        add(k, tr["stem_zh"], tr["steps"][-1]["hints"][0]["prompt_zh"])
    return hints


def test_intro_laboratory_first_clues_follow_the_shuffled_pairings():
    hints = _check_first_chemistry_clues(JUNIOR, "u01")
    assert len(hints) == 128
    for key, terms in (
        ("用铜制作导线", ("导线", "热量")),
        ("用金刚石划玻璃", ("划痕",)),
        ("倒出液体后俯视读数", ("初读数", "终读数", "相减")),
        ("物码放反，砝码", ("物体", "砝码", "游码")),
        ("活塞可自由滑动", ("内外", "静止")),
        ("另用带导管", ("运动方向", "水面")),
    ):
        assert any(key in q and all(term in tip for term in terms) for q, tip in hints.items()), key


def test_air_reaction_hints_separate_rates_volumes_and_observations():
    hints = _check_first_chemistry_clues(JUNIOR, "u02")
    assert len(hints) == 157
    for q, terms in (
        ("气体温度仍高", ("空间", "水")),
        ("每秒通过的气泡数", ("气泡", "体积")),
        ("液态空气分离制氧", ("微粒", "新物质")),
        ("观察仓内", ("每秒", "大小")),
        ("回收固体后未干燥", ("称到", "湿")),
        ("起初气泡多", ("最初", "累计")),
    ):
        assert any(
            q in prompt and all(term in tip for term in terms) for prompt, tip in hints.items()
        ), q


def test_intro_property_distractors_compare_physical_explanations_without_revealing_evidence():
    cases = {
        "用金刚石划玻璃": ("韧性大", "断裂"),
        "用铜制作导线": ("导热性", "热量"),
        "铁能被加工成铁丝": ("硬度大", "刻划"),
        "一缕白色的痕迹": ("蒸气", "散射"),
        "白烟中悬浮的细小固体颗粒": ("炭黑", "黑色"),
    }
    seen = set()
    for sp in _all_chem_questions(JUNIOR):
        if not sp["sub_kc_id"].startswith(("j_chem.u01.", "j_chem.u02.")):
            continue
        if not sp["variant_pool"].get("scenarios"):
            continue
        tr = sp["unseen_transfer"]
        step = tr["steps"][-1]
        alternatives = [
            text for key, text in step["options"].items() if key != step["expected_answer"]
        ]
        transfer = {
            "sc": tr["stem_zh"],
            "ok": tr["final_answer"],
            "reason": tr["why_zh"],
            "w1": alternatives[0],
            "w2": alternatives[1],
            "w3": alternatives[2],
        }
        for sc in [*sp["variant_pool"]["scenarios"], transfer]:
            qs = re.split("[①②③④]", sc["sc"])[1:]
            reasons = re.split("[①②③④]", sc["reason"])[1:]
            for i, q in enumerate(qs):
                if "灯丝" in q:
                    assert "未生成新物质" not in q and "组成不变" not in q
                for term, (negative, point) in cases.items():
                    if term not in q:
                        continue
                    right = re.split("[①②③④]", sc["ok"])[i + 1].strip()
                    offered = {re.split("[①②③④]", sc[f"w{n}"])[i + 1].strip() for n in range(1, 4)}
                    assert offered - {right} == {negative}, (q, offered, right, negative)
                    assert point in reasons[i], (q, reasons[i], point)
                    seen.add(term)
    assert seen == cases.keys(), (seen, cases.keys() - seen)


def test_dispersion_classification_uses_particle_sizes_and_selective_permeability():
    seen = set()
    for _, _, q, a in _chemistry_component_records(HIGH, "h_chem.u01.t01"):
        if "淀粉胶体" in q and a == "淀粉胶体":
            assert "侧面" in q and "光" in q
            seen.add("light")
        elif "液氧" in q:
            assert "共存" in q and "只含" not in q and a == "汽化后有一种单质"
            seen.add("phases")
        elif "0.5 nm" in q:
            assert "均" in q and "分散系" in q and a == "溶液"
            seen.add("size")
        elif "红褐色" in q and a == "停止加热":
            assert "无沉淀" in q
            seen.add("heating")
        elif "氯化钾" in q and "半透膜" in q:
            # Both K+ and Cl- can pass. Restrict the comparison to the options.
            assert "所列" in q and "蒸馏水" in q and a == "氯离子"
            seen.add("ions")
    assert seen == {"light", "phases", "size", "heating", "ions"}


def test_oxide_classification_and_conversion_conditions_exclude_competing_readings():
    seen = set()
    for _, _, q, a in _chemistry_component_records(HIGH, "h_chem.u01"):
        if "七氧化二锰" in q and a.startswith("七氧化二锰"):
            assert "高锰酸" not in q and "酸性氧化物" in a
            seen.add("Mn")
        elif "二氧化硅" in q and a == "酸性氧化物":
            assert "硅酸钠和水" in q
            seen.add("Si")
        elif "二氧化锰" in q and "碱性氧化物" in q:
            assert "加热" in q and "浓盐酸" in q and "不能" in a
            seen.add("Cl")
        elif "三氧化硫" in q and "二氧化硫" in q and a in {"由+4升至+6", "硫的化合价升高"}:
            assert all(t in q for t in ("加热", "催化剂", "氧气"))
            assert "部分" in q or "可逆" in q
            seen.add(a)
        elif "碳酸钙" in q and "化合价" in q and a == "保持+4":
            assert "高温" in q and "氧化钙" in q
            seen.add("C")
        elif "煅烧" in q and a == "不可":
            assert "实际" in q and "生石灰" in q and "用一个反应表示" not in q
            seen.add("Ca")
        elif "硫酸锌" in q and a == "一步":
            assert "直接" not in q and "稀硫酸" in q
            seen.add("Zn")
    assert seen == {"Mn", "Si", "Cl", "由+4升至+6", "硫的化合价升高", "C", "Ca", "Zn"}


def test_bisulfate_dissociation_distinguishes_the_melt_from_the_aqueous_approximation():
    topic = "h_chem.u01.t03"
    k = topic + ".s3"
    seen = set()
    for _, _, q, a in _chemistry_component_records(HIGH, topic):
        if "硫酸氢钠" in q:
            if "熔融" in q:
                assert "忽略受热分解" in q and "模型" in q
                assert a == ("熔融时保留该氢原子" if "是否" in q else "硫酸氢根")
            else:
                assert "稀水溶液" in q and "完全电离近似" in q and a == "硫酸根"
            seen.add(a)
        if "碳酸氢根" in q and "进一步电离" in q:
            assert "水中" in q and a == "继续电离用可逆符号"
            seen.add(a)
    assert seen == {"硫酸根", "硫酸氢根", "熔融时保留该氢原子", "继续电离用可逆符号"}
    for row in _pack(HIGH, "variants"):
        s = row["spec"]
        if not s["sub_kc_id"].startswith(topic + "."):
            continue
        p = s["variant_pool"].get("params", {})
        if "review_by_follow" in p:
            for q, wrong in zip(
                p["review_by_follow"][0], p["alternative_by_follow"][0], strict=True
            ):
                if "硫酸氢钠" in q and "稀水溶液" in q:
                    assert wrong == "硫酸氢根"
    note = next(row for row in _pack(HIGH, "feynman") if row["sub_kc_id"] == k)
    assert "受热分解" in note["intuition_30s_zh"] and "平衡" in note["boundary_counterexample_zh"]
    cue = offline_tutor_store.get_misconception_branch(k, "hc_electrolyte_self_ion")["socratic_zh"]
    assert "熔融" in cue and "稀水溶液" in cue


def test_hydrosulfide_conjugate_base_is_not_a_claim_of_complete_aqueous_conversion():
    k = "h_chem.u01.t07.s3"
    unit = _read(ATLAS / "subjects" / HIGH / "units" / "u01.json")
    entry = next(v for v in unit["sub_kcs"] if v["sub_kc_id"] == k)
    assert "均互斥" not in entry["name_zh"]
    note = next(row for row in _pack(HIGH, "feynman") if row["sub_kc_id"] == k)
    assert entry["name_zh"] == note["name_zh"]
    assert "很弱" in note["intuition_30s_zh"]
    found = set()
    for _, _, q, a in _chemistry_component_records(HIGH, "h_chem.u01.t07"):
        if "硫氢根" in q:
            if a == "硫化氢":
                assert "稀盐酸" in q and "氧化还原" in q
            else:
                assert "形式上" in q and "失去一个质子" in q and "容易" not in q
                assert a == "硫氢根转化为硫离子"
            found.add(a)
        if a == "二氧化硫":
            assert "稀盐酸" in q
            found.add(a)
            if "+4价" in q:
                found.add("valence")
    assert found == {"硫化氢", "硫氢根转化为硫离子", "二氧化硫", "valence"}
    cue = offline_tutor_store.get_misconception_branch(k, "hc_acid_salt_ratio_err")["socratic_zh"]
    assert "化合价" in cue and "大量转化" in cue


def test_gold_foil_deflection_separates_the_diffuse_and_nuclear_models():
    seen = set()
    for _, _, q, answer in _chemistry_component_records(JUNIOR, "j_chem.u03"):
        assert "原子内部处处密实" not in q and "方向不变" not in q, q
        if "金原子的正电荷" in q:
            assert all(v in q for v in ("均匀分散", "大角度偏转", "实测值"))
            assert answer == "小得多"
            seen.add("diffuse")
        elif "α粒子" in q and "弹回" in q:
            assert "多数" in q and "极少数" in q
            seen.add(answer)
        elif "α粒子" in q and "排斥" in q:
            assert "带正电" in q and answer == "原子核带正电"
            seen.add("charge")
    assert seen == {"diffuse", "charge", "很小", "很小的区域"}


@pytest.mark.parametrize("subject", [JUNIOR, HIGH])
def test_numeric_feedback_bridges_refer_to_science_or_arithmetic(subject):
    """Inspect the learner's immediate feedback as well as the offline question."""
    expected = {
        "j_chem.u05.t04.s1": {"hc_atom_not_balanced": "原子总数"},
        "h_chem.u02.t07.s3": {"jc_quant_ratio_unit_err": "基准"},
        "h_chem.u03.t05.s2": {
            "hc_nuclide_mass_num_err": "阳离子",
            "jc_electron_shell_rule_err": "最外层",
        },
        "h_chem.u05.t01.s2": {
            "hc_bond_energy_sign_swap": "断键",
            "hc_hess_law_rev_sign": "目标方程",
        },
        "h_chem.u07.t03.s1": {"hc_ph_mix_no_neutralize": "OH"},
        "h_chem.u07.t03.s4": {"hc_ph_mix_no_neutralize": "酸碱混合"},
        "h_chem.u07.t08.s1": {"hc_hydrolysis_ion_order": "多价离子"},
        "h_chem.u07.t08.s2": {"hc_conc_dilute_vol_mix": "体积"},
        "h_chem.u07.t08.s3": {"hc_conc_dilute_vol_mix": "体积"},
    }
    off_topic = re.compile(r"求导|导数|(?<!体)积分|换元|定义域|端点开闭|根号非负|\\varphi|du=")
    checked = Counter()
    for sp in _banks(subject):
        k = sp["sub_kc_id"]
        routes = expected.get(k, {})
        for part in (sp, sp["unseen_transfer"]):
            labels = set()
            for st in part["steps"]:
                if st["answer_type"] != "numeric":
                    continue
                for code in set(st["distractor_misconceptions"].values()):
                    meta = validate_misconception_metadata(code, context_id=k)
                    bridge = meta["bridge_zh"]
                    assert bridge and not off_topic.search(bridge), (k, code, bridge)
                    if code in routes:
                        assert routes[code] in bridge, (k, code, bridge)
                        labels.add(code)
            assert labels == routes.keys(), (k, labels, routes)
            if routes:
                checked[k] += 1
    assert checked == Counter({k: 2 for k in expected if k.startswith(subject + ".")})


def _visible_labels(raw):
    # Source-A whiteboards embed complete kit documents. Their script tables also
    # contain arrows. Read the actual output of those scripts separately in V8.
    assert "$" not in raw and not _RAW_MACRO.search(raw), raw[:120]
    body = raw.split("<script", 1)[0].split("<body", 1)[-1]
    return [unescape(text).strip() for text in re.split(r"<[^>]*>", body) if text.strip()]


def _fields(obj, key=""):
    if isinstance(obj, dict):
        for name, v in obj.items():
            if name == "distractor_misconceptions" and obj.get("answer_type") == "equation":
                for response, code in v.items():
                    _verify_written_error(obj["expected_answer"], response, code)
                    yield "verified_wrong_equation", response
                    yield "misconception_code", code
                continue
            if isinstance(name, str) and ("$" in name or "\\" in name):
                yield "key", name
            yield from _fields(v, name)
    elif isinstance(obj, (tuple, list)):
        for item in obj:
            yield from _fields(item, key)
    elif isinstance(obj, str) and obj:
        if key == "html" and obj.startswith("<!doctype html>"):
            yield from _fields(_visible_labels(obj), key)
        else:
            yield key, obj


@lru_cache(maxsize=24000)
def _spans(text, latex):
    if latex and "$" not in text:
        return (text.strip(),)
    spans = tuple(match[match.lastindex].strip() for match in _MATH.finditer(text))
    rest = _MATH.sub("", text)
    assert not re.search(r"(?<!\\)\$", rest), text
    assert not _RAW_MACRO.search(rest), text
    return spans


@lru_cache(maxsize=65536)
def _display(value):
    """The learner sees a second pass that can introduce TeX even in plain text."""
    text = _format_step_display_text(value, is_chem=True)
    assert "@@" not in text and "\ufffd" not in text, (value, text)
    assert not re.search(r"\$\.?[₀-₉₊₋ₙ⁺⁻]|\$\$[①-④]", text), (value, text)
    return text


def _choice(options, key, where, lang="zh"):
    assert key in options and len(options) >= 2, (where, options, key)
    labels = list(options.values())
    assert all(labels) and len(set(labels)) == len(labels), (where, labels)
    assert not detect_option_spoiler_leak(labels, list(options).index(key), lang), (
        where,
        labels,
        key,
    )
    return options[key]


class _Review:
    def __init__(self, subject):
        self.subject = subject
        self.counts = Counter()
        self.math = Counter()
        self.displayed = Counter()
        self.owned = set()
        self.shared = set()
        self.sources = {}
        self.claims = set()
        self.codes = defaultdict(set)
        self.steps = defaultdict(set)

    def show(self, *values):
        for value in values:
            if not value:
                continue
            text = _display(value)
            if "$" in text or "\\" in text:
                self.displayed.update(_spans(text, False))

    def check_options(self, options, key, k):
        answer = _choice(options, key, k)
        self.show(*options.values())
        visible = {a: _display(t) for a, t in options.items()}
        if visible != options:
            _choice(visible, key, k)
        return answer

    def visit(self, layer, where, values, *, claim=True, fallback=False):
        """Check *all* choices for syntax, but apply scientific assertions to the answer key."""
        for field, t in _fields(values):
            self.counts[layer] += 1
            if t not in self.sources:
                self.sources[t] = where
                for rule, pattern in _GIBBERISH_PATTERNS:
                    assert not pattern.search(t), (where, rule, t)
                assert "\ufffd" not in t, (where, t)
                if "{" in t:
                    assert not _find_unresolved_placeholders(t), (where, field, t)
            if claim and field != "trap_zh":
                self.claims.add(t)
            latex = field.endswith("_latex")
            if "$" in t or "\\" in t or latex:
                for tex in _spans(t, latex):
                    assert tex, (where, field, t)
                    self.math[tex] += 1
                    if _MATH_REACTION.search(tex) and field != "verified_wrong_equation":
                        # A, B and C here are arbitrary substances, not element symbols.
                        if fallback and tex.startswith(r"\text{A}") and r"\text{B}" in tex:
                            continue
                        if not fallback or claim:
                            (self.shared if fallback else self.owned).add((tex, False))
            if not latex and ("→" in t or "⇌" in t or " -> " in t or " = " in t or "<=>" in t):
                for eq in _plain_reactions(_MATH.sub("", t)):
                    if not fallback or claim:
                        fuel = (
                            where.startswith("chem_electrochem_membrane_v1") and field == "em-half"
                        )
                        (self.shared if fallback else self.owned).add((eq, fuel))

    def verify(self):
        layers = set(range(1, 12))
        if not EXPECTED[self.subject]["variants"]:
            layers.remove(4)
        assert set(self.counts) == layers, self.counts
        # Sorting makes failures reproducible, including when a phrase occurs in multiple layers.
        rules = [row for row in SUBJECT_REDLINE_RULES if self.subject in row[1]]
        for t in sorted(self.claims):
            line = _normalize_prose(t)
            for code, _, pattern, advice in rules:
                assert not pattern.search(line), (self.sources[t], code, t, advice)
        for eq, fuel in sorted(self.owned):
            _verify_notation(eq, fuel_cell=fuel)
        # Shared legacy coefficient quizzes can intentionally omit reaction conditions.
        # Their expected answers must still conserve charge and atoms in the least ratio.
        for eq, _ in sorted(self.shared):
            _verify_reaction(eq)
        assert len(self.owned) >= 50, (self.subject, len(self.owned))
        print(
            self.subject,
            "expressions",
            sum(self.math.values()),
            "distinct",
            len(self.math),
            "display",
            sum(self.displayed.values()),
            len(self.displayed),
            "equations",
            len(self.owned),
            "legacy",
            len(self.shared),
            "fields",
            dict(self.counts),
        )


def _check_lesson_plan(subject, plan, catalog):
    """Verify the book-specific activity numbers and their links to the lessons."""
    activities = []
    for u in plan["units"]:
        assert [(t["topic_id"], t["title_zh"]) for t in u["topics"]] == [
            (s["topic_id"], s["title_zh"]) for s in u["lesson_splits"]
        ], u["unit_id"]
        activities.extend(u["mandatory_experiments"])
    names = [v["name_zh"] for v in catalog.values()]
    assert len(names) == len(set(names)) and not any("#" in n for n in names + activities)
    if subject == JUNIOR:
        for prefix, count in (("教材实验活动 ", 8), ("跨学科实践活动 ", 10)):
            assert [a.split("　", 1)[0] for a in activities if a.startswith(prefix)] == [
                prefix + str(i) for i in range(1, count + 1)
            ]
        return
    # The two compulsory volumes continue the sequence. Each elective has its own.
    expected = [
        *(f"必修第一册实验活动 {i}" for i in range(1, 4)),
        *(f"必修第二册实验活动 {i}" for i in range(4, 10)),
        *(f"化学反应原理实验活动 {i}" for i in range(1, 6)),
        "物质结构与性质实验活动",
        *(f"有机化学基础实验活动 {i}" for i in range(1, 4)),
    ]
    assert [a.split("　", 1)[0] for a in activities] == expected
    linked = Counter(n.split("　", 1)[0] for n in names if "实验活动" in n)
    assert set(linked) == set(expected) and sum(linked.values()) == 40
    for k, label in {
        "u03.t06.s1": "必修第一册实验活动 3",
        "u04.t07.s1": "必修第二册实验活动 4",
        "u04.t02.s2": "必修第二册实验活动 5",
        "u05.t02.s1": "必修第二册实验活动 6",
        "u05.t03.s2": "必修第二册实验活动 7",
        "u08.t06.s2": "化学反应原理实验活动 4",
        "u08.t03.s2": "化学反应原理实验活动 5",
        "u10.t08.s2": "物质结构与性质实验活动",
        "u12.t07.s1": "有机化学基础实验活动 2",
    }.items():
        assert catalog[subject + "." + k]["name_zh"].startswith(label + "　"), k


def _catalog(review):
    subject = review.subject
    folder = ATLAS / "subjects" / subject
    plan = _read(folder / "curriculum_plan.json")
    units = [_read(f) for f in sorted((folder / "units").glob("u*.json"))]
    review.visit(1, subject, (plan, units))
    assert len(units) == len(plan["units"]) == EXPECTED[subject]["units"]
    topics = {t["topic_id"]: t for u in plan["units"] for t in u["topics"]}
    assert len(topics) == EXPECTED[subject]["topics"]
    result = {}
    reuse = Counter()
    for unit in units:
        for kc in unit["sub_kcs"]:
            k = kc["sub_kc_id"]
            assert k not in result and k in topics[kc["topic_id"]]["sub_kc_ids"], k
            result[k] = kc
            review.show(kc["name_zh"])
            codes = kc["misconception_codes"]
            assert len(set(codes)) == len(codes) == 3 and all(
                mc in MISCONCEPTION_TAXONOMY for mc in codes
            ), k
            for code in codes:
                # A correction must be reachable in the learner's current syllabus.
                prereq = MISCONCEPTION_TAXONOMY[code]["prerequisite_atlas_id"]
                assert prereq in result, (k, code, prereq)
                reuse[code] += 1
            review.codes[k].update(codes)
    assert len(reuse) == EXPECTED[subject]["misconceptions"]
    ceiling = misconception_reuse_ceiling(len(result), is_v2=True)
    assert all(
        count <= ceiling
        for code, count in reuse.items()
        if code not in UNIVERSAL_MISCONCEPTION_CODES
    )
    assert len(result) == EXPECTED[subject]["kcs"]
    _check_lesson_plan(subject, plan, result)
    return result, topics


def _templates(review, catalog):
    templates = importlib.import_module(
        "deeptutor.learning.atlas.kc_templates." + review.subject
    ).TEMPLATES
    assert len(templates) == EXPECTED[review.subject]["templates"]
    for k, make in templates.items():
        for unseen in (False, True):
            seen = set()
            for seed in range(100):
                spec = make(random.Random(seed), unseen=unseen)
                if repr(spec) in seen:
                    continue
                seen.add(repr(spec))
                review.visit(2, k, dataclasses.asdict(spec), claim=False)
                review.claims.update([spec.correct_zh, spec.explanation_zh, *spec.steps_zh])
                if k in catalog:
                    review.codes[k].update(code for zh, en, code in spec.distractors)
                for i, language in enumerate(("zh", "en")):
                    items = [
                        spec.correct_zh if not i else spec.correct_en,
                        *(d[i] for d in spec.distractors),
                    ]
                    _choice(dict(enumerate(items)), 0, k, language)
                    question = render_checkpoint_mcq(
                        random.Random(seed),
                        kc_id=k,
                        kc_name="",
                        spec=spec,
                        unseen_transfer=unseen,
                        zh=i == 0,
                    )
                    review.visit(2, k, question, claim=False)
                    _choice(question["options"], question["expected_answer"], k, language)
    for k in catalog:
        for seed in range(20):
            diag = render_diagnostic_item("diag." + k, seed)
            answer = _choice(diag.options, diag.correct_answer, k)
            review.codes[k].update(diag.distractor_misconceptions.values())
            review.visit(
                2,
                k,
                (
                    diag.prompt_zh,
                    diag.prompt_en,
                    [v for name, v in diag.options.items() if name != diag.correct_answer],
                ),
                claim=False,
                fallback=k not in templates,
            )
            review.visit(
                2,
                k,
                (answer, diag.explanation_zh, diag.explanation_en, diag.steps_zh),
                fallback=k not in templates,
            )


# Use the balanced equations, independent of the stored solver and its derived parameters.
# Each proportional problem names the species measured and the species asked for.
_PROPORTIONS = {
    "h_chem.u01.t04.s3": ("Ca(OH)2 + 2HCl → CaCl2 + 2H2O", "Ca(OH)2", "HCl", "mmol"),
    "h_chem.u01.t05.s2": ("Fe + 2Fe³⁺ → 3Fe²⁺", "Fe^3+", "Fe^2+", "mmol"),
    "h_chem.u01.t08.s3": ("Cu²⁺ + 2e⁻ → Cu", "Cu", "e-", "mmol"),
    "h_chem.u01.t08.s4": ("3Cu + 8HNO3 → 3Cu(NO3)2 + 2NO↑ + 4H2O", "Cu", "NO", "mmol"),
    "h_chem.u01.t09.s3": ("2FeBr2 + 3Cl2 → 2FeCl3 + 2Br2", "FeBr2", "Cl2", "mmol"),
    "h_chem.u01.t10.s1": ("MnO₄⁻ + 5Fe²⁺ + 8H⁺ → Mn²⁺ + 5Fe³⁺ + 4H₂O", "MnO4-", "Fe^2+", "mmol"),
    "h_chem.u01.t11.s2": (
        "Cr₂O₇²⁻ + 14H⁺ + 6Fe²⁺ → 2Cr³⁺ + 7H₂O + 6Fe³⁺",
        "Cr2O7^2-",
        "Fe^2+",
        "mmol",
    ),
    "h_chem.u02.t01.s2": ("2Na + 2H2O → 2NaOH + H2↑", "Na", "H2", "mmol"),
    "h_chem.u02.t04.s3": ("Cl2 + 2NaOH → NaCl + NaClO + H2O", "NaOH", "NaClO", "mmol"),
    "h_chem.u02.t05.s1": ("MnO2 + 4HCl(浓) —加热→ MnCl2 + Cl2↑ + 2H2O", "HCl", "Cl2", "mmol"),
    "h_chem.u02.t09.s1": ("2Mg + O2 —点燃→ 2MgO", "MgO", "O2", "mmol"),
    "h_chem.u03.t04.s2": ("Fe2O3 + 2Al —高温→ 2Fe + Al2O3", "Fe2O3", "Fe", "g"),
    "h_chem.u04.t03.s2": ("4NO2 + O2 + 2H2O → 4HNO3", "NO2", "O2", "mmol"),
    "h_chem.u04.t05.s2": ("3Cu + 8HNO3 → 3Cu(NO3)2 + 2NO↑ + 4H2O", "Cu", "HNO3", "mmol"),
    "h_chem.u05.t06.s2": ("CH2=CH2 + H2 —催化剂、加热→ C2H6", "CH2=CH2", "H2", "mmol"),
    "h_chem.u06.t03.s1": ("3H2 + N2 ⇌ 2NH3", "NH3", "H2", "mmol/(L·s)"),
    "h_chem.u08.t01.s2": ("Zn + 2Ag⁺ → Zn²⁺ + 2Ag", "Zn^2+", "Ag", "mmol"),
    "j_chem.u04.t03.s3": ("2H2O —通电→ 2H2↑ + O2↑", "O2", "H2", "mL"),
    "j_chem.u05.t04.s1": ("2Mg + O2 —点燃→ 2MgO", "O2", "Mg", "个"),
    "j_chem.u05.t05.s2": ("2CO + O2 —点燃→ 2CO2", "O2", "CO2", "个"),
    "j_chem.u05.t07.s1": ("2H2 + O2 —点燃→ 2H2O", "H2", "H2O", "g"),
    "j_chem.u05.t07.s2": ("CaCO3 —高温→ CaO + CO2↑", "CaCO3", "CO2", "g"),
    "j_chem.u06.t02.s1": ("C + O2 —点燃→ CO2", "C", "CO2", "g"),
    "j_chem.u06.t04.s2": ("CaCO3 + 2HCl → CaCl2 + CO2↑ + H2O", "CaCO3", "CO2", "g"),
    "j_chem.u07.t03.s2": ("Fe + 2HCl → FeCl2 + H2↑", "Fe", "H2", "g"),
    "j_chem.u07.t04.s2": ("Fe + CuSO4 → FeSO4 + Cu", "Fe", "Cu", "g"),
    "j_chem.u07.t06.s2": ("Zn + 2HCl → ZnCl2 + H2↑", "HCl", "H2", "g"),
    "j_chem.u07.t06.s3": ("Mg + 2HCl → MgCl2 + H2↑", "H2", "Mg", "g"),
    "j_chem.u07.t08.s1": ("Fe2O3 + 3CO —高温→ 2Fe + 3CO2", "Fe2O3", "Fe", "g"),
    "j_chem.u09.t03.s2": ("Fe2O3 + 6HCl → 2FeCl3 + 3H2O", "Fe2O3", "HCl", "g"),
    "j_chem.u09.t04.s2": ("CuSO4 + 2NaOH → Cu(OH)2↓ + Na2SO4", "CuSO4", "NaOH", "g"),
    "j_chem.u09.t07.s2": ("AgNO3 + NaCl → AgCl↓ + NaNO3", "NaCl", "AgCl", "g"),
    "j_chem.u10.t03.s2": ("Na2CO3 + Ca(OH)2 → CaCO3↓ + 2NaOH", "Na2CO3", "Ca(OH)2", "g"),
}


@lru_cache(maxsize=64)
def _mass(species):
    # School relative atomic masses as given in the exercises.
    weights = dict(
        H=1,
        C=12,
        O=16,
        Na=23,
        Mg=24,
        Al=27,
        S=32,
        Cl=Fraction("35.5"),
        Ca=40,
        Fe=56,
        Cu=64,
        Zn=65,
        Ag=108,
    )
    return sum(weights[k] * n for k, n in _formula(species).items())


@lru_cache(maxsize=64)
def _scale(eq, src, dest, unit):
    _verify_notation(eq)
    lhs, rhs, *_ = _parse_reaction(eq)
    terms = lhs | rhs
    amount = Fraction(terms[dest][0], terms[src][0])
    return amount * _mass(dest) / _mass(src) if unit == "g" else amount


def _check_stoichiometry_from_question(data, args, *, holdout):
    k = data["sub_kc_id"]
    steps = [s for s in data["steps"] if s.get("step_id") != "s_matrix_blank"]
    result = Fraction(steps[-1]["expected_answer"])
    unit = steps[-1].get("unit_suffix", "")
    q = Fraction(str(args["qty"]))
    t = data["stem_zh" if holdout else "stem_zh_template"]
    if k in _PROPORTIONS:
        eq, src, dest, expected_unit = _PROPORTIONS[k]
        assert unit == expected_unit and result == q * _scale(eq, src, dest, unit), (
            k,
            t,
            unit,
            result,
            eq,
        )
    elif k == "h_chem.u02.t09.s3":
        assert "0 °C" in t and "101 kPa" in t and unit == "mL"
        assert 2 * result == q * Fraction(str(args["aux"])) * Fraction("22.4"), (k, t)
    elif k in {"h_chem.u07.t02.s3", "h_chem.u07.t03.s1"}:
        assert "25 °C" in t and "10⁻¹⁴" in t and result + q == 14, (k, t)
    elif k == "h_chem.u07.t03.s4":
        assert "10⁻¹²" in t and "pH为6" in t and result * 10 == 20 * q and unit == "mL", (k, t)
    elif k == "h_chem.u07.t10.s2":
        assert result * (2 * result) ** 2 == q, (k, t)
    elif k == "h_chem.u08.t05.s3":
        # The lost mass is cathodic copper + hydrogen + anodic oxygen.
        gas = Fraction(str(args["aux"]))
        assert (
            unit == "mg"
            and result == q * _mass("Cu") + gas * _mass("H2") + (q + gas) * _mass("O2") / 2
        ), (k, t)
    elif k == "j_chem.u05.t07.s3":
        oxygen = Fraction(str(args["aux"]))
        assert unit == "g" and result == min(q / _mass("H2"), 2 * oxygen / _mass("O2")) * _mass(
            "H2O"
        ), (k, t)
    elif k == "j_chem.u07.t07.s3":
        # Both masses are derived. Recover them from the actual prompt, not hidden variables.
        x, y = map(Fraction, re.search(r"质量分别为 ([\d.]+) g和 ([\d.]+) g", t).groups())
        assert unit == "g" and result == (x / _mass("Zn") + y / _mass("Fe")) * _mass("Cu"), (k, t)
    elif k == "j_chem.u10.t01.s2":
        assert "两支干燥管" in steps[0]["prompt_zh"] and "100 g" not in steps[0]["prompt_zh"]
        assert Fraction(steps[0]["expected_answer"]) == q == result + Fraction(str(args["aux"])), (
            k,
            t,
        )


def _check_exercise(review, layer, k, data, holdout):
    """Match text, not just the answer letter, to the last step and every answer surface."""
    regular_steps = [s for s in data["steps"] if s.get("step_id") != "s_matrix_blank"]
    matrix_steps = [s for s in data["steps"] if s.get("step_id") == "s_matrix_blank"]
    review.visit(layer, k, {**data, "steps": regular_steps}, claim=False)
    for mstep in matrix_steps:
        review.steps[k].add(mstep["step_id"])
        review.codes[k].update(mstep["distractor_misconceptions"].values())
        assert mstep["answer_type"] == "short" and mstep.get("expected_answer"), (k, mstep)
        declared_slots = set((mstep.get("options") or {}).keys())
        unresolved = set(_find_unresolved_placeholders(mstep.get("prompt_zh") or ""))
        assert unresolved and unresolved <= declared_slots, (k, unresolved, declared_slots)
    final = data["final_answer" if holdout else "final_answer_template"]
    stem = data["stem_zh" if holdout else "stem_zh_template"]
    review.show(
        stem,
        final,
        data.get("why_zh"),
        data.get("action_zh"),
        *(row["point_zh"] for row in data["concept_rubric"]),
    )
    assert stem and not _find_unresolved_placeholders(stem), (k, stem)
    assert final and not re.fullmatch(r"[A-Da-d]", final.strip()), (k, final)
    if holdout:
        assert final == data["expected_answer"], k
        review.claims.update([data["why_zh"], data["action_zh"]])
    review.claims.update(row["point_zh"] for row in data["concept_rubric"])
    for i, step in enumerate(regular_steps, 1):
        assert i == step["step_index"] and step["step_id"] == "s" + str(i), k
        review.steps[k].add(step["step_id"])
        options = step["options"]
        key = step["expected_answer"]
        codes = step["distractor_misconceptions"]
        if step["answer_type"] == "choice":
            correct = review.check_options(options, key, k)
            assert set(codes) == set(options) - {key}, (k, codes)
        else:
            assert step["answer_type"] in {"numeric", "equation"} and not options, k
            correct = key
            if step["answer_type"] == "equation":
                _verify_notation(correct)
            else:
                value = Fraction(correct)
                unit = step.get("unit_suffix", "")
                if unit in {"个", "种", "对"}:
                    assert value.denominator == 1 and value >= 0, (k, value)
                if unit == "%":
                    assert 0 <= value <= 100, (k, value)
                assert all(abs(Fraction(err) - value) > 1e-7 for err in codes), (k, value, codes)
                assert step["action_zh"].endswith(
                    " " + correct + (" " + unit if unit else "") + "。"
                ), (k, step["action_zh"])
        assert codes and all(code in MISCONCEPTION_TAXONOMY for code in codes.values()), (k, codes)
        review.codes[k].update(codes.values())
        hints = step["hints"]
        assert [h["kind"] for h in hints] == ["text_hint", "sub_scaffold", "worked_step"], k
        assert [h["level"] for h in hints] == [1, 2, 3], k
        assert all(h["prompt_zh"] == h["text_zh"] for h in hints), k
        review.show(
            step["prompt_zh"],
            step["why_zh"],
            step["action_zh"],
            key,
            *(h["prompt_zh"] for h in hints),
        )
        helper = review.check_options(hints[1]["sub_options"], hints[1]["sub_expected"], k)
        worked = hints[2]["prompt_zh"]
        assert correct in worked and worked == step["action_zh"], (k, correct, worked)
        review.claims.update(
            [correct, helper, worked, hints[0]["prompt_zh"], step["action_zh"], step["why_zh"]]
        )
    assert correct == final, (k, correct, final)
    answers = data.get("final_options", [])
    if options:
        assert {v["key"]: v["text"] for v in answers} == options and len(answers) == 4, k
        assert [v["text"] for v in answers if str(v.get("is_correct")).lower() == "true"] == [
            final
        ], k
        assert {v["key"]: v["misconception_code"] for v in answers if v["key"] != key} == codes, k
        _choice({v["key"]: v["text"] for v in answers}, key, k)
    else:
        assert not answers, k
    if not holdout:
        eedi = data["eedi_choices"]
        assert len(eedi) == 4, k
        assert [e["text_zh"] for e in eedi if e["is_correct"]] == [final], k
        expected_codes = {
            e["answer_value"]: e["misconception_code"] for e in eedi if not e["is_correct"]
        }
        if step["answer_type"] == "numeric" and "保留两位小数" in stem:
            assert set(expected_codes) == set(list(codes)[:3]), k
            expected_codes = _decimal_misconceptions(expected_codes)
        elif k == "h_chem.u05.t01.s2" and step["answer_type"] == "numeric":
            expected_codes = _signed_energy_mistakes(expected_codes)
        assert expected_codes == codes, k
        if options:
            assert {e["answer_value"]: e["text_zh"] for e in eedi} == options, k
        _choice({e["answer_value"]: e["text_zh"] for e in eedi}, key, k)
    return stem


def _check_numeric(data, env, *, holdout=False):
    # Only supply the problem inputs to the independent solver. No derived
    # value, including a correct/distractor value, can be read as an input.
    args = {key: env[key] for key in ("qty", "aux") if key in env}
    reference = evaluate_reference_solver(data["reference_solver"], args)
    expected = float(Fraction(str(reference)))
    actual = data["final_answer" if holdout else "final_answer_template"]
    assert math.isclose(float(actual), expected, abs_tol=1e-7, rel_tol=0), (
        data["sub_kc_id"],
        args,
        expected,
        actual,
    )
    _check_stoichiometry_from_question(data, args, holdout=holdout)


def _practice(review, catalog):
    subject = review.subject
    counts = Counter()
    registry = get_atlas_registry()
    typed = set()
    numeric = set()
    anchor_concepts = set()
    templates = importlib.import_module(
        "deeptutor.learning.atlas.kc_templates." + subject
    ).TEMPLATES
    totals = Counter()
    for layer, kind in enumerate(("banks", "variants", "boss"), 3):
        iterable = _banks(subject) if layer == 3 else _pack(subject, kind)
        for index, item in enumerate(iterable):
            spec = item if layer == 3 else item["spec"]
            k = spec["sub_kc_id"]
            assert k in catalog and spec["subject_id"] == subject, k
            assert spec["name_zh"] == catalog[k]["name_zh"], (k, kind)
            if layer == 5:
                assert (
                    len(item["fused_sub_kc_ids"]) >= 3
                    and set(item["fused_sub_kc_ids"]) <= catalog.keys()
                ), k
                assert (
                    spec["steps"][1]["prompt_zh"]
                    != spec["unseen_transfer"]["steps"][1]["prompt_zh"]
                )
            if layer == 3:
                if any(step["answer_type"] == "equation" for step in spec["steps"]):
                    typed.add(k)
                transfer = spec["unseen_transfer"]
                if spec["symbolic_proof_mode"] in {"sympy_proved", "plugin_proved"}:
                    numeric.add(k)
                    _check_numeric(transfer, transfer["instantiated_params"], holdout=True)
                elif k in templates:
                    anchor_concepts.add(k)
                    for part in (spec, transfer):
                        assert (
                            len(set(part["steps"][0]["distractor_misconceptions"].values())) == 3
                        ), k
            # Check both live visual projections, including per-problem overrides,
            # rather than relying solely on the catalog's default parameters.
            live = (
                registry.get_sub_kc_bank_spec(k, seed=0)
                if layer == 3
                else _materialize_variant_row_spec(k, item, seed=0, variant_index=index)
            )
            assert live is not None, k
            for exercise in (live, StepScaffoldProblemSpec.model_validate(spec["unseen_transfer"])):
                _check_grading(exercise, catalog[k]["verifier_binding"], seed=index)
                raw, meta = _render_step_visualizer(registry.get_kc(k), exercise, kc_id=k)
                assert raw and not meta["scaled_for_display"], (k, meta)
                assert "$" not in raw and not _RAW_MACRO.search(raw), k
            counts[layer] += 1
            pool = spec["variant_pool"]
            review.visit(layer, k, pool, claim=False)
            holdout = _check_exercise(review, layer, k, spec["unseen_transfer"], True)
            fields = {
                name: v
                for name, v in spec.items()
                if name not in {"variant_pool", "unseen_transfer", "instantiated_params"}
            }
            envs = _enumerate_full_variant_envs(pool)[0]
            assert envs and len(envs) == spec["variants_count"], (k, layer, len(envs))
            assert spec["verified_50_seeds"] and 1 < spec["unique_stems"] <= min(50, len(envs)), k
            if layer == 4:
                # Reused option fragments must still produce distinct cases and balanced keys.
                assert len({p["sc"] for p, *_ in envs}) == len(envs) == 30, k
                keys = Counter(p["correct_key"] for p, *_ in envs)
                assert set(keys) == set("ABCD") and sorted(keys.values()) == [7, 7, 8, 8], k
            for params, env, ok, error in envs:
                assert ok, (k, error)
                data = AtlasRegistry._format_bank_nested(fields, params, env)
                stem = _check_exercise(review, layer, k, data, False)
                if layer == 4:
                    # Compare the resolved options against the common answer and error labels.
                    last = data["steps"][-1]
                    assert last["options"][params["correct_key"]] == params["ok"], k
                    for label in ("w1", "w2", "w3"):
                        letter = params["letter_" + label]
                        assert last["options"][letter] == params[label], (k, label)
                        assert last["distractor_misconceptions"][letter] == params["tag_" + label]
                if layer == 3 and k in numeric:
                    _check_numeric(data, env)
                assert stem != holdout, (k, stem)
                totals[layer] += 1
    n = EXPECTED[subject]
    assert len(typed) == n["typed"], typed
    assert len(numeric) == n["numeric"]
    assert {k for k in _PROPORTIONS if k.startswith(subject + ".")} <= numeric
    assert len(anchor_concepts) == n["anchors"]
    assert (counts[3], counts[4], counts[5]) == (n["kcs"], n["variants"], n["boss"])
    assert set(review.steps) == set(catalog)
    print(subject, "exercises", dict(counts), "cartesian", dict(totals))


def _check_frame(topic, k, source, frame, negative):
    narration = frame.narration
    speech = source["spoken_narration_zh"]
    assert narration.spoken_narration_zh == speech and 60 <= len(speech) <= 120, (topic, speech)
    assert not re.search(r"[$\\]|？[^。？]{1,10}。$", speech), (topic, speech)
    cursor = 0
    for cue in narration.captions:
        assert cue.start_ms == cursor < cue.end_ms and cue.text, topic
        cursor = cue.end_ms
    assert (
        cursor == narration.duration_ms and "".join(c.text for c in narration.captions) == speech
    ), topic
    if not frame.quick_check:
        return
    question = frame.quick_check
    raw = source["quick_check"]
    target = question.expected_answer_canonical
    valid = question.accepted_variants
    assert raw["question_zh"] == question.question_zh and question.question_zh.endswith("？"), topic
    assert target == raw["expected_answer_canonical"] and target in valid, (topic, question)
    assert list(valid) == raw["accepted_variants"] and len(set(valid)) == len(valid), (topic, valid)
    assert negative and negative not in valid, (topic, negative)
    for answer in [*valid, negative]:
        # Use the same prefix stripping, structured grader and polarity checks as the app.
        result = grade_short_answer_pure(
            answer,
            expected_answer=target,
            accepted_variants=valid,
            sympy_expr=question.sympy_expr,
            must_include_any=question.must_include_any,
            trap_patterns=question.trap_patterns,
            kp_id=k,
            question_zh=question.question_zh,
        )
        assert (result["verdict"] == "correct") == (answer != negative), (topic, answer, result)


def _tutoring(review, catalog, topics):
    subject = review.subject
    cards = list(_pack(subject, "feynman"))
    trees = list(_pack(subject, "trees"))
    assert len(cards) == len(trees) == len(catalog)
    assert {r["sub_kc_id"] for r in cards} == {r["sub_kc_id"] for r in trees} == set(catalog)
    assert len({r["boundary_counterexample_zh"] for r in cards}) == len(cards)
    for r in cards:
        k = r["sub_kc_id"]
        assert r["name_zh"] == catalog[k]["name_zh"] and len(r["top3_pitfalls_zh"]) == 3, k
        assert [t["code"] for t in r["top3_pitfalls_zh"]] == catalog[k]["misconception_codes"], k
        assert len({t["tip_zh"] for t in r["top3_pitfalls_zh"] if t["tip_zh"]}) == 3, k
        assert (
            len(r["boundary_counterexample_zh"]) >= 24
            and r["boundary_counterexample_zh"] != r["intuition_30s_zh"]
        ), k
        assert offline_tutor_store.get_feynman_card(k) == r, k
        review.visit(6, k, r)
    for r in trees:
        k = r["sub_kc_id"]
        for index, branches, key, required, lookup in (
            (
                "step_branch_index",
                "step_branches",
                "step_id",
                review.steps[k],
                offline_tutor_store.get_step_branch,
            ),
            (
                "misconception_index",
                "misconception_socratic_branches",
                "code",
                review.codes[k],
                offline_tutor_store.get_misconception_branch,
            ),
        ):
            assert r[index] == {b[key]: b for b in r[branches]} and len(r[index]) == len(
                r[branches]
            ), k
            assert required <= r[index].keys(), (k, required - r[index].keys())
            for ref, branch in r[index].items():
                assert lookup(k, ref) == branch, (k, ref)
        review.visit(7, k, r)
    # These are ranked references. They do not contain textbook prose.
    refs = defaultdict(list)
    for r in _pack(subject, "source_slices"):
        k = r["sub_kc_id"]
        assert k in catalog and r["subject_id"] == subject, r
        assert r["book_id"] in {"wiki_h_chem_06", "wiki_j_chem_03"}
        assert r["chunk_id"].startswith(r["book_id"] + "_c") and r["page_num"] >= 1, r
        assert 0 <= r["cosine_bge_m3"] <= 1, r
        refs[k].append(r)
        review.visit(8, k, r)
    for k in catalog:
        ranked = refs[k]
        assert ranked == offline_tutor_store.get_source_slice_refs(k), k
        assert [r["rank"] for r in ranked] == list(range(1, len(ranked) + 1)), k
        assert len({r["chunk_id"] for r in ranked}) == len(ranked), k
        assert all(a["cosine_bge_m3"] >= b["cosine_bge_m3"] for a, b in zip(ranked, ranked[1:])), k
    decks = list(_pack(subject, "whiteboard_frames"))
    assert len(decks) == len(topics) and {r["topic_id"] for r in decks} == set(topics)
    spoken = set()
    for r in decks:
        topic = r["topic_id"]
        ids = r["sub_kc_ids"]
        assert (
            ids == topics[topic]["sub_kc_ids"] and r["topic_name_zh"] == topics[topic]["title_zh"]
        ), topic
        assert offline_tutor_store.get_whiteboard_frames(ids[0]) == r, topic
        card = r["formula_anatomy_card"]
        assert card["top_trap"]["counterexample_zh"] and card["symbol_breakdowns"], topic
        code = card["top_trap"]["misconception_code"]
        assert MISCONCEPTION_TAXONOMY[code]["subject_id"] == subject, (topic, code)
        for k in ids:
            branch = offline_tutor_store.get_misconception_branch(k, code)
            assert branch and branch["code"] == code and branch["socratic_zh"].endswith("？"), (
                topic,
                k,
                code,
            )
        frames = r["frames"]
        assert all(type(f["frame_index"]) is int for f in frames), topic
        assert [f["frame_index"] for f in frames] == list(range(1, len(frames) + 1)), topic
        assert all(f["spoken_narration_zh"] and f["board_markdown_zh"] for f in frames), topic
        assert sum("quick_check" in f for f in frames) >= 2, topic
        deck = whiteboard_compiler._compile_source_a(
            r, kp_id=ids[0], topic_id=topic, path_id=subject, subject_id=subject
        )
        assert len(deck.frames) == len(frames)
        assert [bool(f.quick_check) for f in deck.frames] == ["quick_check" in f for f in frames]
        unit, number = topic.rsplit(".t", 1)
        negatives = _QUICK_CHECK_NEGATIVES[unit][int(number) - 1]
        assert len(negatives) == sum(bool(f.quick_check) for f in deck.frames), topic
        errors = iter(negatives)
        for source, frame in zip(frames, deck.frames, strict=True):
            _check_frame(topic, ids[0], source, frame, next(errors) if frame.quick_check else None)
            assert source["spoken_narration_zh"] not in spoken, topic
            spoken.add(source["spoken_narration_zh"])
        rendered = deck.model_dump(mode="json")
        _check_compiled_charts(r, rendered)
        review.visit(9, topic, (r, rendered))
    for r in _pack(subject, "diagrams_v2"):
        review.visit(10, r["target_id"], r)
    scenes = {r["scene_id"]: r for r in _pack(subject, "scenes_v1")}
    for key, scene in scenes.items():
        assert_valid_geom_scene(scene)
        review.visit(10, key, scene)
    for kc in catalog.values():
        binding = kc["visualizer_binding"]
        if binding.get("scene_id"):
            assert binding["scene_id"] in scenes, binding


def _ask(k, kind, expected, query="", *, step="", code=""):
    answer = offline_tutor_store.match_prebaked_reply(
        k, step_id=step, user_query=query, misconception_code=code
    )
    assert answer and answer["kind"] == kind and answer["kc_id"] == k, (
        k,
        query,
        step,
        code,
        answer,
    )
    assert (answer["step_id"], answer["misconception_code"]) == (step, code), (k, answer)
    assert (
        answer["text"] == expected
        and expected.strip()
        and not _find_unresolved_placeholders(expected)
    ), (k, kind, expected)


@pytest.mark.parametrize("subject", [HIGH, JUNIOR])
def test_offline_coaching_replies_are_keyed_and_not_worked_transfer_answers(subject):
    """Route all indexed queries, including codes used only by a fused or legacy exercise."""
    cards = {r["sub_kc_id"]: r for r in _pack(subject, "feynman")}
    used = set()
    steps = codes = 0
    for tree in _pack(subject, "trees"):
        k = tree["sub_kc_id"]
        card = cards.pop(k)
        tips = card["top3_pitfalls_zh"]
        for query, kind, field in (
            ("30秒看懂", "feynman_intuition", "intuition_30s_zh"),
            ("为什么引入", "why_invent", "why_invent_zh"),
            ("反例", "boundary", "boundary_counterexample_zh"),
        ):
            _ask(k, kind, card[field], query)
        _ask(k, "top3_pitfalls", "\n".join("- " + tip["tip_zh"] for tip in tips), "易错")
        primary = {tip["code"] for tip in tips}
        assert len(primary) == 3 and primary <= tree["misconception_index"].keys(), k
        explanations = [tip["tip_zh"] for tip in tips]
        for step, branch in tree["step_branch_index"].items():
            example = branch["everyday_analogy_zh"]
            reason = branch["why_this_step_zh"]
            _ask(k, "everyday_analogy", example, "举个例子", step=step)
            _ask(k, "why_this_step", reason, "为什么这一步", step=step)
            assert example != reason and example != card["boundary_counterexample_zh"], (k, step)
            explanations.append(example)
            steps += 1
        # A worked transfer prompt followed by its answer used to be returned as an example.
        for text in explanations:
            assert (
                text.endswith("。") and "？" not in text and "?" not in text and text not in used
            ), (k, text)
            used.add(text)
        for code, branch in tree["misconception_index"].items():
            question = branch["socratic_zh"]
            validate_misconception_metadata(code, context_id=k)
            _ask(k, "misconception", question, code=code)
            assert question.endswith("？"), (k, code, question)
            if code in primary:
                assert question not in used, (k, code, question)
                used.add(question)
            codes += 1
    assert not cards and len(used) == 6 * EXPECTED[subject]["kcs"] + steps
    print(
        subject,
        "tutor queries",
        4 * EXPECTED[subject]["kcs"] + 2 * steps + codes,
        "step branches",
        steps,
        "misconception branches",
        codes,
    )


def _check_compiled_charts(raw, rendered):
    """Catch normalization damage, such as turning the second enthalpy term into hydrogen."""
    topic = raw["topic_id"]
    card, chart = [
        b["normalized_spec"]
        for f in rendered["frames"]
        for b in f["blocks"]
        if b["kind"] == "micro_chart"
    ]
    formula = raw["formula_anatomy_card"]
    assert card["kind"] == "formula_anatomy_card" and card["top_trap"] == formula["top_trap"], topic
    assert card["hero_formula_latex"] == formula["hero_formula_latex"], topic
    for item, out in zip(formula["symbol_breakdowns"], card["symbol_breakdowns"], strict=True):
        assert item.items() <= out.items(), (topic, item, out)
    source = raw["declarative_micro_chart"]
    data = source["data"]
    kind = chart["kind"]
    assert kind == source["chart_type"], topic
    if kind == "contrast_pair_card":
        for side in ("left", "right"):
            assert data[side].items() <= chart[side].items() and chart[side]["bullets"], (
                topic,
                side,
            )
    elif kind == "causal_dependency_tree":
        for node, out in zip(data["nodes"], chart["nodes"], strict=True):
            assert node["label"] == out["label_zh"], topic
            assert all(out[k] == node[k] for k in ("id", "level", "role", "symbol_latex")), topic
        assert [(e["from"], e["to"]) for e in data["edges"]] == [
            (e["from_id"], e["to"]) for e in chart["edges"]
        ], topic
    elif kind == "kpi_comparison_bar":
        assert chart["unit"] == data["unit"], topic
        for item, out in zip(data["bars"], chart["bars"], strict=True):
            assert item.items() <= out.items() and math.isfinite(out["value"]), (topic, item)
    else:
        assert kind == "function_micro_element" and chart["curves"] == data["curves"], topic
        for axis in ("x_label", "y_label"):
            assert re.sub(r"\$\\mathrm\{([^{}]+)\}\$", r"\1", chart[axis]) == data[axis], topic


def _charts_by_topic(subject, kind):
    return {
        row["topic_id"].split(".", 1)[1]: row["declarative_micro_chart"]["data"]
        for row in _pack(subject, "whiteboard_frames")
        if row["declarative_micro_chart"]["chart_type"] == kind
    }


def _titration_ph(millilitres):
    # 10 mL 0.01 M NaOH, titrated with 0.01 M HCl at 25 °C. Solve
    # [H+] - Kw/[H+] = excess acid without cancellation near equivalence.
    excess = 0.01 * (millilitres - 10) / (millilitres + 10)
    return 7 - math.asinh(excess / (2e-7)) / math.log(10)


@pytest.mark.parametrize("subject", [HIGH, JUNIOR])
def test_whiteboard_curves_match_reagent_limits_and_equilibria(subject):
    data = _charts_by_topic(subject, "function_micro_element")
    if subject == HIGH:
        models = {
            "u01.t06": {
                "碳酸钙": lambda x: min(1, x),
                "剩余碳酸根": lambda x: max(0, min(1, x - 1)),
            },
            "u02.t03": {"二氧化碳": lambda x: max(0, min(1, x - 1))},
            "u02.t07": {"理想气体近似": lambda x: 22.4 * x},
            "u03.t03": {"沉淀": lambda x: max(0, min(x / 3, 4 - x))},
            "u05.t03": {"反应物": lambda x: 0.8 - 0.1 * x},
            "u07.t09": {
                "弱酸": lambda x: 1 / (1 + 10**x),
                "共轭碱": lambda x: 1 / (1 + 10 ** (-x)),
            },
        }
        paths = data.pop("u06.t04")["curves"]
        assert [c["label"] for c in paths] == ["无催化剂", "有催化剂"]
        for path, barrier in zip(paths, (60, 25), strict=True):
            levels = [v for _, v in path["points"]]
            assert (
                levels[0] == 40
                and levels[-1] - levels[0] == -30
                and max(levels) - levels[0] == barrier
            )
        rates = data.pop("u06.t09")["curves"]
        labels = ["催化", "未催化"]
        plateau = 60
    else:
        models = {
            "u05.t08": {"纯碳酸钙": lambda x: 25 * x / 100},
            "u08.t04": {"已溶固体": lambda x: min(x, 20)},
            "u09.t05": {
                "盐酸滴入碱液": _titration_ph,
                "碱液滴入盐酸": lambda x: 14 - _titration_ph(x),
            },
        }
        rates = data.pop("u07.t06")["curves"]
        labels = ["镁", "锌"]
        # Same limiting HCl for both metals. Convert hydrogen from g to mg.
        plateau = 50 * 0.073 / 36.5 / 2 * 2 * 1000
    assert [c["label"] for c in rates] == labels
    fast, slow = (c["points"] for c in rates)
    for series in (fast, slow):
        assert series[0] == [0, 0] and series[-1][1] == pytest.approx(plateau)
        assert all(x1 < x2 and y1 <= y2 for (x1, y1), (x2, y2) in zip(series, series[1:]))
    assert all(t == u and a >= b for (t, a), (u, b) in zip(fast, slow, strict=True))
    assert any(
        a == pytest.approx(plateau) and b < a for (_, a), (_, b) in zip(fast, slow, strict=True)
    )
    assert models.keys() == data.keys()
    for topic, functions in models.items():
        curves = data[topic]["curves"]
        assert [c["label"] for c in curves] == list(functions), topic
        for curve in curves:
            points = curve["points"]
            if topic == "u09.t05":
                assert [10, 7] in points and len(points) >= 37
            assert len(points) >= 2 and all(a[0] < b[0] for a, b in zip(points, points[1:])), topic
            for x, y in points:
                expected = functions[curve["label"]](x)
                tolerance = 5.1e-5 if topic == "u07.t09" else 5.1e-6
                assert y == pytest.approx(expected, abs=tolerance), (topic, x, y)


@pytest.mark.parametrize("subject", [HIGH, JUNIOR])
def test_whiteboard_bar_labels_keep_their_units_and_chemical_amounts(subject):
    """Keep a value tied to its species, even when the underlying chart is reordered."""
    if subject == HIGH:
        expected = {
            "u01.t08": ("mol", {"消耗铜": 1, "消耗银离子": 2, "生成银": 2, "转移电子": 2}),
            "u01.t10": ("mol", {"二氧化硫": 1, "硫化氢": 2, "硫原子": 1 + 2, "转移电子": 2 * 2}),
            "u02.t02": ("mol", {"过氧化钠": 2, "氢氧化钠": 4, "氧气": 1, "转移电子": 2}),
            "u02.t06": ("mol", {"水分子": 1, "氢原子": 2, "氧原子": 1, "全部原子": 3}),
            "u02.t09": (
                "mol",
                {"氢气消耗量": 3, "氧气消耗量": 3 / 2, "生成水": 3, "剩余氧气": 2 - 3 / 2},
            ),
            "u02.t10": ("mol", {"钙离子": 1, "氯离子": 2, "离子总量": 3}),
            "u03.t04": ("mol", {"消耗铝": 2, "生成氧化铝": 1, "生成铁": 2, "转移电子": 2 * 3}),
            "u03.t05": ("个", {"碳十二": 12 - 6, "碳十三": 13 - 6, "碳十四": 14 - 6}),
            "u03.t10": ("个", {"氟离子": 10 - 1, "氖原子": 10, "钠离子": 10 + 1}),
            "u04.t02": (
                "mol",
                {"消耗硫酸": 2, "生成硫酸铜": 1, "生成二氧化硫": 1, "转移电子": 6 - 4},
            ),
            "u04.t03": ("mol", {"一氧化氮": 4 * (5 - 2) / 4, "二氧化氮": 4 * (5 - 4) / 4}),
            "u05.t05": ("mol", {"一氯甲烷": 1, "二氯甲烷": 2, "三氯甲烷": 3, "四氯化碳": 4}),
            "u06.t03": ("份", {"氮气": 1, "氢气": 3, "氨": 2}),
            "u06.t07": (
                "mol",
                {"剩余二氧化氮": 2 - 1, "生成四氧化二氮": 1 / 2, "气体总量": 2 - 1 + 1 / 2},
            ),
            "u06.t10": ("mol", {"投料": 10, "发生反应": 8, "用于目标途径": 6, "用于副反应": 8 - 6}),
            "u08.t07": ("mol", {"银": 4, "铜": 4 / 2, "氢气": 4 / 2, "氧气": 4 / 4}),
            "u09.t01": (
                "个",
                {
                    key: 2 * n * n
                    for n, key in enumerate(("第一层", "第二层", "第三层", "第四层"), 1)
                },
            ),
            "u09.t02": ("个", {"铬": 5 + 1, "铁": 5 - 1, "铜": 1}),
            "u09.t05": ("个", {"碳氢σ键": 4, "碳碳σ键": 1, "碳碳π键": 1}),
            "u09.t08": (
                "度",
                {"甲烷": round(math.degrees(math.acos(-1 / 3)), 2), "氨": 107, "水": 104.5},
            ),
            "u10.t02": (
                "个",
                {"顶点贡献": 8 / 8, "面心贡献": 6 / 2, "体内贡献": 0, "晶胞合计": 8 / 8 + 6 / 2},
            ),
            "u10.t04": ("个", {"简单立方": 6, "体心立方": 8, "面心立方": 12}),
            "u10.t05": ("个", {"氯化钠": 6, "氯化铯": 8, "闪锌矿型硫化锌": 4}),
            "u10.t07": ("倍", {"胞内直连": 0.9 - 0.1, "跨边界最近距离": 1 - (0.9 - 0.1)}),
            "u11.t01": ("份", {"一个环": 1, "一个双键": 1, "一个三键": 2, "一个苯环": 1 + 3}),
            "u11.t09": ("mol", {"乙烯": 1, "乙炔": 2, "一双键一三键的链烃": 1 + 2}),
            "u12.t03": ("mol", {"乙酸乙酯": 1, "乙酸苯酯": 1 + 1, "三硬脂酸甘油酯": 3}),
            "u12.t09": ("个", {"一条线性四肽": 4 - 1, "一个环状四肽": 4, "两条线性二肽": 4 - 2}),
            "u13.t05": ("mmol", {"碘": 1, "硫代硫酸根": 2, "碘离子": 2, "四硫代硫酸根": 1}),
            "u13.t06": ("g", {"原有铜": 20, "已浸出铜": 18, "残渣中的铜": 20 - 18}),
            "u13.t09": ("g", {"理论产量": 10, "带水质量": 11, "夹带水": 2, "纯品": 11 - 2}),
        }
    else:
        expected = {
            "u01.t06": ("g", {"左盘砝码": 10, "游码示值": 0.6, "右盘物品": 10 - 0.6}),
            "u02.t01": ("%", {"氮气": 78, "氧气": 21, "其他气体合计": 100 - 78 - 21}),
            "u03.t04": ("个", {"第一层": 2, "第二层": 8, "第三层": 8, "第四层": 20 - 2 - 8 - 8}),
            "u04.t03": ("份", {"负极氢气": 2, "正极氧气": 1}),
            "u04.t05": ("个", {"氢原子": 2 * 2, "氧原子": 2, "原子总数": 2 * 3}),
            "u04.t07": ("个", {"钙": 1, "氧": 2, "氢": 2}),
            "u04.t08": ("相对质量", {"氢": 2, "氧": 16, "总计": 2 + 16}),
            "u05.t02": (
                "个",
                {
                    "反应前分子": 2 + 1,
                    "反应后分子": 2,
                    "反应前原子": 2 * 2 + 2,
                    "反应后原子": 2 * 3,
                },
            ),
            "u05.t05": (
                "个",
                {
                    "原有一氧化碳": 3,
                    "剩余一氧化碳": 1,
                    "消耗一氧化碳": 3 - 1,
                    "消耗氧气": (3 - 1) / 2,
                },
            ),
            "u05.t07": ("g", {"氢气": 1, "氧气": 16 / 2, "水": 18 / 2}),
            "u08.t05": ("g", {"水": 100, "溶质": 25, "溶液": 100 + 25}),
            "u08.t08": ("g", {"起初已溶": 60, "降温后仍溶": 35, "析出": 60 - 35}),
        }
    charts = _charts_by_topic(subject, "kpi_comparison_bar")
    assert charts.keys() == expected.keys()
    for topic, (unit, values) in expected.items():
        data = charts[topic]
        bars = {b["label"]: b["value"] for b in data["bars"]}
        assert unit == data["unit"] and len(bars) == len(data["bars"]), topic
        assert bars == pytest.approx(values, abs=1e-8), topic


@pytest.mark.parametrize("k", ["j_chem.u05.t04.s1", "h_chem.u01.t10.s1"])
def test_chem_matrix_grading_after_shuffle(k):
    """Route every submitted matrix to its first failed conservation or mass check."""
    registry = get_atlas_registry()
    binding = registry.get_kc(k).verifier_binding
    shown, _ = _prepare_problem_spec(registry.get_sub_kc_bank_spec(k, seed=0), seed=5)
    step = shown.steps[-1]
    assert step.step_id == "s_matrix_blank" and step.answer_type == "short"
    assert step.expected_answer in step.hints[-1].prompt_zh
    tree = offline_tutor_store.get_tutor_tree(k)
    (branch,) = [b for b in tree["step_branches"] if b["step_id"] == step.step_id]
    assert (
        branch
        == tree["step_branch_index"][step.step_id]
        == offline_tutor_store.get_step_branch(k, step.step_id)
    )
    errors = {}
    junior = k.startswith("j_")
    if junior:
        assert "分子个数比" in step.prompt_zh and "相对原子质量" in step.prompt_zh
    else:
        assert "稀" in step.prompt_zh and "水中的氮" not in step.hints[1].sub_options
        assert "硝酸铜" in step.hints[1].sub_expected
    slots = ("n1", "n2", "m1", "m3") if junior else ("c1", "c2", "c3", "c4")
    choices = [list(map(int, step.options[key].split("|"))) for key in slots]
    for values in itertools.product(*choices):
        code = ""
        if junior:
            h2, o2, hydrogen_mass, water_mass = values
            answer = r"\begin{bmatrix}%d & %d & 2 \\ %d & 32 & %d\end{bmatrix}" % values
            if h2 != 2 or o2 != 1:
                code = (
                    "jc_formula_subscript_mix"
                    if h2 == 4 or (h2 == 2 and o2 == 2)
                    else "jc_eq_atom_unbalanced"
                )
            elif hydrogen_mass != h2 * 2 or water_mass != 2 * 18:
                code = (
                    "jc_eq_stoich_ratio_coef_miss"
                    if hydrogen_mass == 2 or (hydrogen_mass == 4 and water_mass == 18)
                    else "jc_formula_mr_add_mul_err"
                )
        else:
            cu, acid, no, water = values
            answer = r"\begin{bmatrix}%d & %d \\ %d & %d\end{bmatrix}" % values
            if 2 * cu != 3 * no:
                code = "hc_redox_e_not_balanced"
            elif cu != 3 or acid != 3 * 2 + no or acid != 2 * water:
                code = "hc_atom_not_balanced"
        result = _grade_step_answer(
            expected_answer=step.expected_answer,
            user_answer=answer,
            answer_type=step.answer_type,
            options=step.options,
            distractor_misconceptions=step.distractor_misconceptions,
            step_checker=step.checker,
            kc_default_checker=binding["checker"],
            kc_default_plugin=binding["plugin"],
            subject_id=shown.subject_id,
            prompt_zh=step.prompt_zh,
            language="zh",
        )
        assert result.is_correct == (not code), (k, answer, result)
        assert result.misconception_code == code, (k, answer, result)
        if code:
            assert result.grading_tier == "stem_distractor"
            errors[answer] = code
        else:
            assert answer == step.expected_answer
    assert len(errors) == 80 and errors == step.distractor_misconceptions
    for code in set(errors.values()):
        assert code in MISCONCEPTION_TAXONOMY
        question = offline_tutor_store.get_misconception_branch(k, code)["socratic_zh"]
        assert question.endswith("？") and step.expected_answer not in question


def _check_grading(exercise, binding, *, seed):
    """Use the learner's shuffled letters and text. Final options keep their source keys."""
    shown, maps = _prepare_problem_spec(exercise, seed=seed)
    k = exercise.atlas_kc_id
    for before, step in zip(exercise.steps, shown.steps, strict=True):
        if step.step_id == "s_matrix_blank" and step.answer_type == "short":
            res = _grade_step_answer(
                expected_answer=step.expected_answer,
                user_answer=step.expected_answer,
                answer_type=step.answer_type,
                options=step.options,
                distractor_misconceptions=step.distractor_misconceptions,
                step_checker=step.checker,
                kc_default_checker=binding["checker"],
                kc_default_plugin=binding["plugin"],
                subject_id=shown.subject_id,
                prompt_zh=step.prompt_zh,
                language="zh",
                quantity_kind=step.quantity_kind,
                enforce_target_unit=step.enforce_target_unit,
            )
            assert res.is_correct, (k, step.step_id)
            continue
        options = step.options
        key = step.expected_answer
        errors = step.distractor_misconceptions
        if options:
            assert {maps[step.step_id][i]: text for i, text in options.items()} == before.options, k
            assert maps[step.step_id][key] == before.expected_answer, k
            assert {
                maps[step.step_id][i]: v for i, v in errors.items()
            } == before.distractor_misconceptions, k
            correct = options[key]
            candidates = options.items()
        else:
            correct = key
            candidates = [(v, v) for v in (key, *errors)]
        assert correct in step.hints[-1].prompt_zh and step.hints[-1].prompt_zh == step.action_zh, k
        hint, previous = step.hints[1], before.hints[1]
        assert hint.sub_options[hint.sub_expected] == previous.sub_options[previous.sub_expected], k
        for letter, text in candidates:
            for answer in {letter, text}:
                result = _grade_step_answer(
                    expected_answer=key,
                    user_answer=answer,
                    answer_type=step.answer_type,
                    options=options,
                    distractor_misconceptions=errors,
                    step_checker=step.checker,
                    kc_default_checker=binding["checker"],
                    kc_default_plugin=binding["plugin"],
                    subject_id=shown.subject_id,
                    prompt_zh=step.prompt_zh,
                    language="zh",
                    quantity_kind=step.quantity_kind,
                    enforce_target_unit=step.enforce_target_unit,
                    unit_suffix=step.unit_suffix,
                )
                assert result.is_correct == (letter == key), (k, step.step_id, answer, key, result)
                if options or step.answer_type == "numeric":
                    assert result.misconception_code == errors.get(letter, ""), (k, letter, result)
    assert shown.final_answer == correct, k
    if options:
        marked = [o["text"] for o in shown.final_options if o.get("is_correct") == "true"]
        assert marked == [correct] and {o["text"] for o in shown.final_options} == set(
            options.values()
        ), k


# A plausible incorrect answer per quick check, in topic and presentation order.
# Include polarity, denominator, endpoint, multiplicity, and ion-direction traps.
_QUICK_CHECK_NEGATIVES = {
    "h_chem.u01": (
        ("电泳", "袋外"),
        ("硫酸亚铁", "碱性氧化物"),
        ("2", "弱电解质"),
        ("弱电解质", "醋酸根"),
        ("2", "3"),
        ("碳酸钠", "2"),
        ("红色", "碳酸氢根"),
        ("被氧化", "铜"),
        ("铁离子", "溴"),
        ("歧化反应", "二氧化硫"),
        ("3", "亚铁离子"),
    ),
    "h_chem.u02": (
        ("无色", "氧气"),
        ("钠", "2"),
        ("碳酸钠", "碳酸氢钠"),
        ("增强", "盐酸"),
        ("氢氧化钠溶液", "稀盐酸"),
        ("8", "2"),
        ("相对分子质量", "22.4"),
        ("量筒", "偏低"),
        ("3", "氧气"),
        ("9", "1"),
    ),
    "h_chem.u03": (
        ("白色", "氮气"),
        ("3", "亚铜离子"),
        ("能", "4"),
        ("2", "铝"),
        ("11", "同素异形体"),
        ("氟离子", "钠离子"),
        ("还原", "碘"),
        ("4", "极性共价键"),
        ("会", "极性键"),
        ("11", "8"),
    ),
    "h_chem.u04": (
        ("无色", "氧化性"),
        ("正四价", "正六价"),
        ("2", "二氧化氮"),
        ("升高", "红色"),
        ("2", "2"),
        ("硫酸钠", "硅"),
        ("沉淀", "加盐酸"),
    ),
    "h_chem.u05": (
        ("放出能量", "放热"),
        ("还原", "负极", "锌片"),
        ("不同", "1"),
        ("增加", "是"),
        ("2", "2"),
        ("2", "碳碳双键"),
        ("乙酸", "氢氧化钠"),
        ("氧化铜", "红色"),
        ("盐析", "酯化反应"),
        ("被氧化", "阳极"),
        ("纯净物", "分馏"),
        ("硫化氢", "0%"),
    ),
    "h_chem.u06": (
        ("0.5", "不变"),
        ("-60", "是"),
        ("1∶2", "0.2"),
        ("反应热", "增大"),
        ("增大", "增加"),
        ("逆向", "负数"),
        ("80", "2"),
        ("变浅", "正向移动"),
        ("40%", "不同"),
        ("不会", "75%"),
        ("1", "逆向"),
    ),
    "h_chem.u07": (
        ("较弱", "减小"),
        ("碱性", "7"),
        ("酸性", "3"),
        ("酸性", "甲基橙"),
        ("偏小", "偏小"),
        ("单向", "碳酸根"),
        ("氢氧化铁胶体", "硫酸"),
        ("氢氧根", "醋酸根"),
        ("0.5", "1"),
        ("1", "溶解沉淀"),
        ("氧气", "碳酸根"),
    ),
    "h_chem.u08": (
        ("2", "负极"),
        ("硝酸铅", "正极"),
        ("1", "正极"),
        ("硫酸铜", "阳极"),
        ("盐酸", "氧化亚铜"),
        ("阳极", "氯离子"),
        ("2", "1∶2"),
        ("铁离子", "氧离子"),
        ("阳极", "正极"),
    ),
    "h_chem.u09": (
        ("越小", "3"),
        ("4", "3d"),
        ("d区", "吸收光谱"),
        ("3", "铝"),
        ("1", "4"),
        ("垂直", "3"),
        ("2", "正四面体"),
        ("sp3", "甲烷"),
        ("降低", "极性"),
    ),
    "h_chem.u10": (
        ("需要", "测密度"),
        ("8", "1/8"),
        ("2", "4"),
        ("面对角线", "8"),
        ("减小", "8"),
        ("-12", "1/2"),
        ("横向", "0.9"),
        ("浅绿色", "单齿"),
    ),
    "h_chem.u11": (
        ("2", "1"),
        ("3", "不是", "4"),
        ("3", "红外光谱"),
        ("第一和第四", "1"),
        ("2", "加成"),
        ("取代反应", "盐酸"),
        ("1", "丙醛"),
        ("碳酸钠", "蓝色"),
        ("计入", "2"),
        ("醇溶液", "苯甲醇"),
    ),
    "h_chem.u12": (
        ("1", "氧化铜"),
        ("水", "乙醇钠"),
        ("1", "1"),
        ("氢气", "硝酸根"),
        ("氢", "甲醇"),
        ("五元环", "低"),
        ("不能", "碳碳双键"),
        ("麦芽糖", "完全水解"),
        ("一定", "5"),
        ("肽键", "4"),
    ),
    "h_chem.u13": (
        ("沉淀", "纯度"),
        ("浓硫酸", "短管"),
        ("互溶", "下口"),
        ("蓝色", "硫酸"),
        ("1", "1"),
        ("亚铜离子", "10%"),
        ("增大", "氧化铁"),
        ("大量热水", "第一次"),
        ("偏小", "90%"),
    ),
    "j_chem.u01": (
        ("物理变化", "化学变化"),
        ("物理性质", "导热性"),
        ("变红", "水"),
        ("滤纸", "烧杯"),
        ("应该", "偏小"),
        ("4.8", "21.2"),
        ("收缩", "水珠"),
    ),
    "j_chem.u02": (
        ("氧气", "390"),
        ("沸点", "偏大"),
        ("混合物", "混合物"),
        ("淡蓝色", "白色"),
        ("分解反应", "是"),
        ("颜色", "会"),
        ("氧气已经纯净", "瓶内"),
        ("减慢", "氧"),
    ),
    "j_chem.u03": (
        ("分子体积", "水分子"),
        ("改变", "分子"),
        ("电子", "26"),
        ("中子数", "8"),
        ("4", "1"),
        ("11", "12"),
        ("大写", "铁"),
        ("4", "28"),
    ),
    "j_chem.u04": (
        ("能", "消毒", "石英砂"),
        ("过滤", "食盐水"),
        ("负极", "5"),
        ("属于", "不是"),
        ("3", "4"),
        ("负四价", "正三价"),
        ("1", "4"),
        ("8", "2"),
    ),
    "j_chem.u05": (
        ("氢气", "减少"),
        ("2", "一定"),
        ("点燃", "1"),
        ("3", "1∶2"),
        ("分解反应", "2"),
        ("3", "16"),
        ("56", "16"),
        ("4.4", "1"),
    ),
    "j_chem.u06": (
        ("致密", "物理变化"),
        ("黑色", "碳"),
        ("盐酸", "氢氧化钙"),
        ("瓶底", "稀硫酸"),
        ("不能", "向上排空气法"),
        ("氧化铜", "氧气"),
        ("空气", "可燃物"),
        ("二氧化碳", "着火点"),
        ("过氧化氢", "氢气"),
    ),
    "j_chem.u07": (
        ("钢", "铁"),
        ("铁锈", "氧化铜"),
        ("铜", "硫酸铁"),
        ("铜离子", "铁"),
        ("硫酸铜溶液", "银"),
        ("不同", "反应速率"),
        ("铜", "铜"),
        ("供热", "氧气"),
        ("改变铁的性质", "氢气"),
    ),
    "j_chem.u08": (
        ("黄色", "溶解"),
        ("氢氧化钠", "升高"),
        ("饱和溶液", "饱和溶液"),
        ("30", "20"),
        ("50", "20%"),
        ("偏高", "100"),
        ("氧化", "继续加热至干"),
        ("不饱和", "35"),
    ),
    "j_chem.u09": (
        ("增大", "吸水性"),
        ("润湿", "酸性"),
        ("浅绿色", "二氧化碳"),
        ("白色", "盐酸"),
        ("从低往高", "氢氧化钠"),
        ("氧气", "碳酸钠"),
        ("硫酸钡", "不能"),
        ("能", "持久沉淀"),
        ("完全变质", "氧气"),
        ("氮气", "单一氮肥"),
    ),
    "j_chem.u10": (
        ("盐酸", "洗气"),
        ("氯化钠", "硫酸钡"),
        ("蒸发", "硫酸钠"),
        ("氢气", "氧化钙"),
        ("稀硫酸", "四氧化三铁"),
        ("温度传感器", "压强"),
        ("氧气", "锌"),
        ("钙", "蛋白质"),
        ("棉", "棉"),
    ),
}


@pytest.mark.parametrize("subject", [JUNIOR, HIGH])
def test_chem_kit_modules_stay_below_950_lines(subject):
    sources = sorted((ATLAS / "kit_v2" / "subjects").glob(subject + "*.py"))
    assert sources
    for file in sources:
        lines = len(file.read_text("utf-8").splitlines())
        assert lines < 950, (file.name, lines)


# The shared DOM recorder captures SVG and readouts but omits form values.
# Compare range values numerically, including defaults authored as "5.00".
_CHECK_RESET_CONTROLS = """
(function () {
  function controls() {
    return ['input','button','select'].flatMap(function(tag){
      return Array.from(document.querySelectorAll(tag)).map(function(el) {
        return [el.id, el.getAttribute('type')==='range'?Number(el.value):el.value, el.checked, el.disabled, el.getAttribute('aria-pressed'),
          el.getAttribute('aria-valuetext'), el.getAttribute('aria-selected')];
      });
    });
  }
  const start=controls();
  document.querySelectorAll('button').forEach(function(button){
    if(button.getAttribute('data-go')==='reset'){
      button.addEventListener('click', function(){
        const end=controls();
        start.forEach(function(before,i){
          if (JSON.stringify(before)!==JSON.stringify(end[i])) {
            throw new Error('Reset mismatch '+JSON.stringify([before,end[i]]));
          }
        });
      });
    }
  });
})();
"""


def _assert_lab_reset(item):
    name = item["id"]
    assert item["ok"], (name, item.get("error"))
    first, *rest = item["states"]
    reset = [s for s in rest if s["tag"] == "reset"]
    assert reset, name
    for state in reset:
        for field in ("kpis", "texts", "byIdText", "elements", "allSvgGeom"):
            assert first[field] == state[field], (name, field)


@pytest.mark.parametrize(
    "template,params,buttons",
    [
        ("jchem_water_electrolysis_lab_v1", dict(mode="electrolysis", charge_q=5), ()),
        ("jchem_separation_inference_flow_v1", dict(mode="filter", step=2), ()),
        ("jchem_atom_ion_valence_v1", dict(mode="ion", z=11, pair=1), ()),
        ("jchem_combustion_carbon_cycle_v1", dict(mode="carbon"), ("jcc-cool", "jcc-reset")),
        ("chem_aqueous_delta_ph_v1", dict(acid="CH3COOH", ph=4.75), ()),
        (
            "chem_periodic_amphoteric_v1",
            dict(tab="amphoteric_al", naoh=4),
            ("pa-reverse", "pa-reset"),
        ),
        ("chem_periodic_amphoteric_v1", dict(tab="radius_i1", naoh=2), ()),
        (
            "chem_organic_retrosyn_mech_v1",
            dict(mode="elim_add", step=3, temp=170),
            ("orm-substrate", "orm-low", "orm-reset"),
        ),
        ("chem_ionic_coexist_mole_v1", dict(mode="coexist", ph_env="alkali"), ()),
        (
            "chem_conc_acid_lab_v1",
            dict(acid="conc_H2SO4", metal="Fe", heated=False),
            ("cca-heat", "cca-reset"),
        ),
    ],
)
def test_chem_lab_reset_after_mode_changes(template, params, buttons):
    from tests.learning.test_v1_1_g1_kit_and_diagram_fixes import (
        _parse_html_for_node,
        _run_node_templates,
    )

    raw = render_visualizer_template(template, params)
    dom, scripts, _ = _parse_html_for_node(raw)
    actions = []
    for button in buttons:
        if button == "jcc-cool":
            actions.append(dict(type="setSeg", segId="jcc-mode", value="o2"))
        if button == "orm-substrate":
            actions.append(dict(type="setSeg", segId="orm-mode", value="sn2_sn1"))
        if button == "orm-low":
            actions.append(dict(type="setSeg", segId="orm-mode", value="elim_add"))
        actions.append(dict(type="click", id=button))
    if actions:
        assert all(f'id="{button}"' in raw for button in buttons)
        actions.append(dict(type="snapshot", tag="reset"))
    (result,) = _run_node_templates(
        [
            dict(
                id=template,
                dom=dom,
                scripts=[*scripts, _CHECK_RESET_CONTROLS],
                exerciseAll=True,
                customActions=actions,
            )
        ]
    )
    _assert_lab_reset(result)


@pytest.mark.parametrize(
    "medium,coexisting,colorless",
    [
        ("acid", {0, 4}, {0}),
        ("neutral", {1, 3, 5}, {1, 5}),
        ("alkali", {0, 5}, {0, 5}),
        ("fe3_oxid", {2, 3}, set()),
    ],
)
def test_colorless_is_an_extra_constraint_not_a_reaction(medium, coexisting, colorless):
    from tests.learning.test_v1_1_g1_kit_and_diagram_fixes import _exec_single_template

    run = _exec_single_template(
        "chem_ionic_coexist_mole_v1",
        dict(mode="coexist", ph_env=medium),
        [
            dict(type="setSeg", segId="icm-color", value="clear"),
            dict(type="snapshot", tag="color"),
            dict(type="setSeg", segId="icm-mode", value="na_stp"),
            dict(type="snapshot", tag="gas"),
            dict(type="setSeg", segId="icm-mode", value="coexist"),
            dict(type="snapshot", tag="back"),
            dict(type="click", id="icm-reset"),
            dict(type="snapshot", tag="reset"),
        ],
    )
    first, clear, gas, back, _ = run["states"]
    a, b = first["byIdText"], clear["byIdText"]
    assert a["icm-criterion"] == "能否大量共存"
    assert b["icm-criterion"] == "是否符合题设" and "无色" in b["icm-foot"]
    assert gas["elements"]["icm-g-coex"]["display"] == "none"
    assert back["byIdText"] == b
    for i in range(6):
        result, why = f"icm-result{i}", f"icm-why{i}"
        assert a[result] == ("能" if i in coexisting else "不能")
        assert b[result] == ("符合" if i in colorless else "不符")
        if i not in coexisting - colorless:
            assert a[why] == b[why]
        else:
            assert "共存" in b[why]
            assert {"acid": "浅绿", "neutral": "蓝色", "fe3_oxid": "介质有色"}[medium] in b[why]
    if medium == "acid":
        assert "硝酸根" in b["icm-why5"] and "氧化" in b["icm-why5"]
    elif medium == "neutral":
        assert "Cu²⁺" in b["icm-set3"] and "起始" in b["icm-context"]
    elif medium == "alkali":
        assert "碱过量" in b["icm-why4"]
    else:
        assert "络合" in b["icm-why1"]
    _assert_lab_reset(run)


def test_liquid_volume_stays_unset_without_density():
    from tests.learning.test_v1_1_g1_kit_and_diagram_fixes import _exec_single_template

    item = _exec_single_template(
        "chem_ionic_coexist_mole_v1",
        dict(mode="na_stp", n_mol=2, temp_cond="liquid"),
    )
    elements = item["states"][0]["elements"]
    volume = elements["icm-vol-bar"]
    assert volume["display"] == "none" and float(volume["attrs"]["height"]) == 0
    assert float(elements["icm-na-bar"]["attrs"]["height"]) > 0
    assert elements["icm-factor"]["text"] == "V = m / ρ"


def _visuals(review, catalog, *, exhaustive=False):
    """Use the project's existing DOM harness, including content generated after a click."""
    from tests.learning.test_v1_1_g1_kit_and_diagram_fixes import (
        _parse_html_for_node,
        _run_node_templates,
    )

    subject = review.subject
    sources = sorted((ATLAS / "kit_v2" / "subjects").glob(subject + "*.py"))
    expected_sources = (
        {"h_chem_a", "h_chem_b", "h_chem_g6", "h_chem_kit_text"}
        if subject == HIGH
        else {"j_chem", "j_chem_g6"}
    )
    assert {path.stem for path in sources} == expected_sources
    for file in sources:
        tree = ast.parse(file.read_text("utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                t = node.value
                assert "$" not in t and not _RAW_MACRO.search(t), (file, node.lineno)
                for code, pattern in _GIBBERISH_PATTERNS:
                    assert not pattern.search(t), (file, node.lineno, code)
    cases = []
    bindings = [v["visualizer_binding"] for v in catalog.values()]
    template_ids = {b["template_id"] for b in bindings}
    assert len(template_ids) == EXPECTED[subject]["kits"], template_ids
    initial = [(template, {}) for template in sorted(template_ids)]
    for binding in bindings:
        template = binding["template_id"]
        params = binding["default_params"]
        assert not validate_params_strict(template, params), (template, params)
        initial.append((template, params))
    # Include all acid / material / heating combinations and the primitive balance cases.
    if subject == HIGH:
        initial.append(("chem_periodic_amphoteric_v1", dict(tab="amphoteric_al", naoh=3.5)))
        initial.extend(
            ("chem_conc_acid_lab_v1", dict(acid=a, metal=m, heated=h))
            for a in ("conc_HNO3", "dilute_HNO3", "conc_H2SO4", "dilute_H2SO4")
            for m in ("Fe", "Cu", "C")
            for h in (True, False)
        )
    else:
        initial.append(("jchem_metal_activity_rack_v1", dict(added_metal="Fe", added_mass_step=3)))
        initial.extend(
            ("jchem_micro_balance_v1", dict(reaction_id=r, c1=x, c2=y, c3=z))
            for r, x, y, z in (("h2_o2", 2, 1, 2), ("kmno4", 2, 1, 1), ("ch4_o2", 1, 2, 2))
        )
    exercised = set()
    for i, (template, params) in enumerate(initial):
        controls = {k: v for k, v in params.items() if k not in ("title_zh", "subtitle_zh")}
        signature = (template, json.dumps(controls, sort_keys=True))
        exercise_all = exhaustive or signature not in exercised
        exercised.add(signature)
        raw = render_visualizer_template(template, params)
        # Do not treat the regex anchors in the shared JS shell as TeX.
        review.visit(11, template, _visible_labels(raw))
        dom, scripts, _ = _parse_html_for_node(raw)
        # Two second-level branches are only reachable after choosing a mode
        # or a particular metal. Inspect them even in the fast pytest run.
        extra_click = None
        if template == "chem_periodic_amphoteric_v1" and params.get("tab") == "amphoteric_al":
            extra_click = "pa-reverse"
        if template == "jchem_metal_activity_rack_v1" and params.get("added_metal") == "Fe":
            extra_click = "mr-acid"
        cases.append(
            dict(
                id=f"{template}:{i}",
                dom=dom,
                scripts=[*scripts, _CHECK_RESET_CONTROLS] if exercise_all else scripts,
                exerciseAll=exercise_all,
                customActions=_click_actions(extra_click),
            )
        )
        if len(cases) == 16 or i + 1 == len(initial):
            results = _run_node_templates(cases)
            assert len(results) == len(cases)
            for case, item in zip(cases, results, strict=True):
                name = item["id"]
                assert item["ok"] and item["states"], (name, item.get("error"))
                if case["exerciseAll"]:
                    _assert_lab_reset(item)
                for state in item["states"]:
                    texts = {
                        key: v
                        for key, v in state["byIdText"].items()
                        if key != "fig-1" and v and "\n" not in v
                    }
                    for group in ("texts", "kpis"):
                        for j, node in enumerate(state[group]):
                            if node["text"]:
                                texts[node["id"] or f"{group}{j}"] = node["text"]
                    for key, t in texts.items():
                        assert not re.search(r"\b(?:NaN|undefined|Infinity)\b|\^", t), (
                            name,
                            key,
                            t,
                        )
                    review.visit(11, name, texts)
            cases.clear()


def _audit_subject(subject, *, exhaustive=False):
    review = _Review(subject)
    catalog, topics = _catalog(review)
    _templates(review, catalog)
    _practice(review, catalog)
    _tutoring(review, catalog, topics)
    _visuals(review, catalog, exhaustive=exhaustive)
    review.verify()
    return review


def test_chemistry_shards_fit_sync_budget_and_validate_before_manifest_merge():
    """The shared digest is refreshed separately after the subject branches merge."""
    packs = ATLAS / "offline_packs"
    for subject in (HIGH, JUNIOR):
        for kind in ("variants", "whiteboard_frames", "source_slices", "diagrams_v2"):
            if kind == "variants" and subject == JUNIOR:
                continue
            files = sorted((packs / kind).glob(subject + "*.jsonl.gz"))
            assert files, (subject, kind)
            for file in files:
                assert 0 < file.stat().st_size <= MAX_SHARD_BYTES, file
            entries = list(_pack(subject, kind))
            assert entries, (subject, kind)
            _validate_hydrated_rows(entries, asset_id=f"{subject}/{kind}", kind=kind)


@pytest.mark.parametrize("subject", [HIGH, JUNIOR])
def test_all_layers_no_spoilers_garble_or_redline_violations(subject):
    _audit_subject(subject)


@pytest.mark.parametrize("subject", [HIGH, JUNIOR])
def test_twenty_seed_full_symbolic_no_exemptions(subject):
    specs = list(_banks(subject))
    registry = get_atlas_registry()

    def load(k, seed):
        instance = registry.get_sub_kc_bank_spec(k, seed=seed)
        assert instance is not None, (k, seed)
        return instance

    result = run_quality_gate(
        [lambda seed, k=s["sub_kc_id"]: load(k, seed) for s in specs],
        registry=registry,
        raw_bank_specs=specs,
        seed_count=20,
        full_symbolic=True,
        require_independent_solver=True,
        respect_baseline_exemptions=False,
    )
    assert result.seed_count == 20 and result.passed
    assert set(result.stages) == {"QG-1", "QG-2", "QG-3", "QG-3b", "QG-4", "QG-5", "QG-6", "QG-7"}
    for name, stage in result.stages.items():
        assert stage.checked > 0 and not stage.errors and not stage.warnings, (
            name,
            stage.errors[:3],
            stage.warnings[:3],
        )
    assert result.stages["QG-1"].checked == 20 * len(specs)


@pytest.mark.parametrize(
    "error",
    [
        r"\ce{H2 + O2 -> H2O}",
        r"\ce{Fe^2+ -> Fe^3+}",
        r"\ce{4H2 + 2O2 -> 4H2O}",
        "Ag⁺ + Cl⁻ → AgCl",
        "CH₃COOH → H⁺ + CH₃COO⁻",
        "2H₂ + O₂ → 2H₂O",
        "2CO + O₂ —点燃→ 2CO₂↑",
        "Zn + 2H⁺ → Zn²⁺ + H₂",
        "Al³⁺ + 3OH⁻ → Al(OH₂↓",
        "H₂O ⇌ H⁺ + OH⁻↑",
        "2KMnO₄ —点燃→ K₂MnO₄ + MnO₂ + O₂↑",
        "2Na + CuSO₄ → Na₂SO₄ + Cu",
        "Na⁺ + Cl⁻ + Ag⁺ → Na⁺ + AgCl↓",
        "2Fe + 2Cl₂ —点燃→ 2FeCl₂",
        r"\ce{ Fe^3+ + SCN- -> [Fe(SCN)]^2+ }",
        r"\ce{ Xx + O2 -> XxO2 }",
    ],
)
def test_reaction_verifier_rejects_bad_atoms_charge_conditions_and_notation(error):
    with pytest.raises(AssertionError):
        _verify_notation(error)


def test_chloride_notation_distinguishes_ions_from_electrode_products():
    for metal in ("Mg", "Cu"):
        salt = metal + "Cl2"
        ions = metal + "^2+ + 2Cl-"
        products = metal + " + Cl2↑"
        _verify_notation(salt + " → " + ions)
        _verify_notation(salt + "(aq) → " + ions)
        _verify_notation(salt + "(l) —通电→ " + products)
        for invalid in (
            salt + " ⇌ " + ions,
            salt + " —通电→ " + ions,
            salt + "(l) → " + products,
            salt + "(l) —加热→ " + products,
            salt + "(l) —通电→ " + metal + " + Cl2",
        ):
            with pytest.raises(AssertionError):
                _verify_notation(invalid)
    _verify_notation(r"\ce{ MgCl2 -> Mg^2+ + 2Cl- }")
    _verify_notation(r"\ce{ MgCl2(l) } \xrightarrow{\text{通电}} \ce{ Mg + Cl2 }\uparrow")
    with pytest.raises(AssertionError):
        _verify_notation("MgCl₂(aq) —通电→ Mg + Cl₂↑")


def test_bicarbonate_notation_separates_dissociation_equilibrium_and_decomposition():
    for good in (
        r"\ce{ NaHCO3 -> Na+ + HCO3- }",
        r"\ce{ HCO3- <=> H+ + CO3^2- }",
        r"\ce{ HCO3- + H2O <=> H2CO3 + OH- }",
        r"\ce{ 2NaHCO3 } \xrightarrow{\text{加热}} \ce{ Na2CO3 + H2O + CO2 }\uparrow",
    ):
        _verify_notation(good)
    for bad in (
        "NaHCO₃ —加热→ Na⁺ + HCO₃⁻",
        "NaHCO₃ ⇌ Na⁺ + HCO₃⁻",
        "NaHCO₃ → Na⁺ + H⁺ + CO₃²⁻",
        "HCO₃⁻ → H⁺ + CO₃²⁻",
        "2NaHCO₃ → Na₂CO₃ + H₂O + CO₂↑",
        "2NaHCO₃ —加热→ Na₂CO₃ + H₂O + CO₂",
    ):
        with pytest.raises(AssertionError):
            _verify_notation(bad)


def test_reaction_parser_counts_groups_hydrates_and_electrons():
    assert _formula("[Al(OH)4]-") == Counter(Al=1, O=4, H=4, charge=-1)
    assert _formula("NH3 * H2O") == Counter(N=1, H=5, O=1)
    assert _formula("Al2(SO4)3") == Counter(Al=2, S=3, O=12)
    for good in (
        r"\ce{ 2H2O } \xrightarrow{\text{通电}} \ce{ 2H2↑ + O2 }\uparrow",
        "MnO₄⁻ + 5Fe²⁺ + 8H⁺ → Mn²⁺ + 5Fe³⁺ + 4H₂O",
        "H₂ + 2OH⁻ → 2H₂O + 2e⁻",
        r"\ce{ HCO3- + H2O <=> H2CO3 + OH- }",
    ):
        _verify_notation(good)


def _click_actions(button):
    return [dict(type="click", id=button), dict(type="snapshot", tag=button)] if button else []


def _kit_states(template, params, *, click=None, lang="zh"):
    from tests.learning.test_v1_1_g1_kit_and_diagram_fixes import (
        _parse_html_for_node,
        _run_node_templates,
    )

    batch = []
    for i, p in enumerate(params):
        dom, scripts, _ = _parse_html_for_node(render_visualizer_template(template, p, lang=lang))
        batch.append(
            dict(
                id=str(i),
                dom=dom,
                scripts=scripts,
                exerciseAll=False,
                customActions=_click_actions(click),
            )
        )
    results = _run_node_templates(batch)
    assert len(results) == len(batch)
    for i, row in enumerate(results):
        assert row["id"] == str(i) and row["ok"], (template, params[i], row.get("error"))
        assert len(row["states"]) == 1 + int(bool(click))
        yield tuple(state["byIdText"] for state in row["states"])


@pytest.mark.parametrize(
    "template,parameter,slider,initial",
    [
        ("chem_equilibrium_v1", "q", "eq-q", "3.24523"),
        ("chem_equilibrium_v1", "q", "eq-q", "2.34525"),
        ("chem_equilibrium_v1", "q", "eq-q", "0.1000012"),
        ("chem_equilibrium_v1", "q", "eq-q", "1.00000001"),
        ("chem_ionic_coexist_mole_v1", "n_mol", "icm-n", "0.505"),
        ("bio_population_ecosystem_flow_v1", "r_rate", "pef-r", "0.205"),
    ],
)
def test_science_slider_default_is_on_its_own_grid(template, parameter, slider, initial):
    # Browsers snap range.value to min + n * step before the first draw.
    # The project's Node DOM accepts invalid defaults without snapping.
    params = {parameter: float(initial)}
    if parameter == "q":
        params["k"] = float(initial)
    html = render_visualizer_template(template, params)
    (tag,) = re.findall(rf'<input\b[^>]*\bid="{slider}"[^>]*>', html)
    fields = dict(re.findall(r'(\w+)="([^"]*)"', tag))
    value = Fraction(fields["value"])
    assert value == Fraction(initial)
    assert (value - Fraction(fields["min"])) % Fraction(fields["step"]) == 0
    if parameter == "q":
        ((state,),) = _kit_states(template, [params])
        assert "Q=K" in state["eq-dir"]
        assert float(state["eq-qv"]) == float(initial)
        assert float(state["eq-k-show"].split("=")[1]) == float(initial)


@pytest.mark.parametrize(
    "quotient,constant", [(1.0, 1.000001), (1.00000001, 1.0), (1.0000000008, 1.0000000007)]
)
def test_near_equilibrium_displays_resolvable_quotient_and_constant(quotient, constant):
    params = dict(q=quotient, k=constant)
    ((state,),) = _kit_states("chem_equilibrium_v1", [params])
    direction = state["eq-dir"]
    displayed_q = float(direction.split("，")[0].split("=")[1])
    displayed_k = float(state["eq-k-show"].split("=")[1])
    assert ("Q<K" if quotient < constant else "Q>K") in direction
    assert displayed_q != displayed_k
    assert displayed_q < constant if quotient < constant else displayed_q > constant
    assert (displayed_q < displayed_k) == (quotient < constant)
    assert state["eq-q-svg"] == "Q=" + direction.split("，")[0].split("=")[1].strip()
    assert state["eq-k-svg"] == "K=" + state["eq-k-show"].split("=")[1].strip()


def test_equilibrium_constant_and_reaction_quotient_respond_to_different_controls():
    params = [dict(k=4, q=4, delta_h=-92, inert=mode) for mode in ("const_V", "const_P")]
    # For 2 A(g) ⇌ A₂(g) both partial pressures halve on the constant-P path.
    # On heating at fixed imposed pressures, Q is unchanged and K falls.
    expected = 4 * math.exp(-92000 / 8.314 * (1 / 500 - 1 / 510))
    for (initial, heated), q in zip(
        _kit_states("chem_equilibrium_v1", params, click="eq-heat"), (4, 8)
    ):
        assert initial["eq-dir"].startswith(f"Q = {q}，")
        assert ("平衡态" if q == 4 else "逆向") in initial["eq-dir"]
        assert heated["eq-dir"].startswith(f"Q = {q}，逆向")
        assert float(heated["eq-k-show"].split("=")[1]) == pytest.approx(expected, abs=0.0001)


def test_electrons_counted_once_in_sulfides_mixed_valence_and_peroxides():
    examples = {
        "4FeS2 + 11O2 —高温→ 2Fe2O3 + 8SO2": 4 * (1 + 2 * 5),
        "3Fe + 2O2 —点燃→ Fe3O4": 2 + 2 * 3,
        "2MnO4⁻ + 5H2O2 + 6H⁺ → 2Mn²⁺ + 5O2↑ + 8H2O": 2 * (7 - 2),
        "MnO4⁻ + 5Fe²⁺ + 8H⁺ → Mn²⁺ + 5Fe³⁺ + 4H2O": 5,
    }
    for eq in examples:
        _verify_notation(eq)
    for (_, checked), count in zip(
        _kit_states(
            "chem_redox_stepper_v1", [dict(equation=eq) for eq in examples], click="rx-check"
        ),
        examples.values(),
    ):
        assert "原子守恒" in checked["rx-status"]
        assert checked["rx-chg"].endswith(f"均为 {count}")


def test_sulfuric_acid_lesson_opens_the_correct_reactant_and_sulfur_balance():
    """Check the lesson's actual defaults, including passivation at room temperature."""
    unit = _read(ATLAS / "subjects/h_chem/units/u04.json")
    bindings = {row["sub_kc_id"]: row["visualizer_binding"] for row in unit["sub_kcs"]}
    template = "chem_conc_acid_lab_v1"
    initial = []
    for number, metal in enumerate(("C", "Cu", "Fe"), 1):
        binding = bindings[f"h_chem.u04.t02.s{number}"]
        assert binding["template_id"] == template
        params = binding["default_params"]
        assert params["acid"] == "conc_H2SO4" and params["metal"] == metal
        assert params["heated"] == (metal != "Fe")
        initial.append(params)
    (carbon,), (copper,), (iron,) = _kit_states(template, initial)
    for state, reduced in ((carbon, 2), (copper, 1)):
        _verify_notation(state["cca-eq"])
        assert state["cca-after"] == "S (+6) 降至 +4"
        assert state["cca-gas-t"].endswith(f"{reduced} / 2")
        assert state["cca-salt"].endswith(f"{2 - reduced} / 2")
    assert "CO₂" in carbon["cca-eq"] and "CuSO₄" in copper["cca-eq"]
    assert "钝化" in iron["cca-eq"] and not iron["cca-gas-t"]


def test_membrane_and_salt_bridge_transport_ions():
    cases = [
        ("salt_bridge", "acid", "阴离子移向负极，阳离子移向正极"),
        ("fuel_cell", "acid", "氢离子由负极移向正极"),
        ("fuel_cell", "base", "氢氧根由正极移向负极"),
        ("chlor_alkali", "base", "钠离子从阳极室进入阴极室"),
        ("bipolar", "acid", "氢氧根向阳极，氢离子向阴极"),
    ]
    for (s,), (mode, _, ions) in zip(
        _kit_states("chem_electrochem_membrane_v1", [dict(mode=m, medium=c) for m, c, _ in cases]),
        cases,
    ):
        assert s["em-k-ion"] == ions
        assert s["em-k-e"] == (
            "负极 → 负载 → 正极"
            if mode in ("salt_bridge", "fuel_cell")
            else "阳极 → 电源正极，电源负极 → 阴极"
        )


def test_acid_fractions_and_single_salt_conservation():
    acids = {"H2CO3": (6.35, 10.33), "H2C2O4": (1.25, 4.27), "CH3COOH": (4.75,)}
    params = [dict(acid=a, ph=p) for a, values in acids.items() for p in values]
    for (s,), p in zip(_kit_states("chem_aqueous_delta_ph_v1", params), params):
        weights = [1.0]
        for pk in acids[p["acid"]]:
            weights.append(weights[-1] * 10 ** (p["ph"] - pk))
        assert [float(v) for v in s["dp-k-fr"].split("/")] == pytest.approx(
            [w / sum(weights) for w in weights], abs=0.000501
        )
        assert (
            "物料守恒" in s["dp-fracs"]
            and "电荷守恒" in s["dp-cons"]
            and "质子守恒" in s["dp-proton"]
        )
        if p["acid"] == "H2CO3":
            assert "2c(CO₃²⁻)" in s["dp-cons"]
            assert "c(H⁺) + c(H₂CO₃*) = c(OH⁻) + c(CO₃²⁻)" in s["dp-proton"]


def test_precipitation_thresholds_and_reverse_addition():
    ph_values = (3.19, 3.2, 4.69, 4.7, 4.71)
    for (s,), ph in zip(
        _kit_states(
            "chem_industrial_flow_ksp_v1", [dict(ph=v, oxidize_fe2=True) for v in ph_values]
        ),
        ph_values,
    ):
        # Compare Ksp/[OH⁻]^n with residual iron (10^-5 M) and initial copper (0.1 M).
        assert ("除铁达标" in s["if-win-svg"]) == (3 * (14 - ph) - 37.4 <= -5 + 1e-8)
        log_cu = 2 * (14 - ph) - 19.6
        assert (
            "铜刚达饱和"
            if math.isclose(log_cu, -1)
            else "铜未饱和"
            if log_cu > -1
            else "铜有沉淀损失"
        ) in s["if-win-svg"]
    xs = [1.5, 3.0, 3.5, 4.0, 5.0]
    for (direct, reverse), x in zip(
        _kit_states(
            "chem_periodic_amphoteric_v1",
            [dict(tab="amphoteric_al", naoh=x) for x in xs],
            click="pa-reverse",
        ),
        xs,
    ):
        for state, n in ((direct, max(0, min(x / 3, 4 - x))), (reverse, min(1, max(0, x - 3)))):
            assert float(re.search(r"\d+(?:\.\d+)?", state["pa-k-n"])[0]) == pytest.approx(n)


def test_organic_functional_groups_and_stp_exclusions():
    params = [
        dict(mode="func_stoich", preset=m)
        for m in ("phenol_ester", "aspirin", "lipid", "cinnamaldehyde")
    ]
    for (s,), expected in zip(
        _kit_states("chem_organic_func_isomer_v1", params), [(2, 3), (3, 3), (3, 3), (0, 5)]
    ):
        assert tuple(map(int, re.findall(r"\d+", s["or-out2"]))) == expected
    params = [dict(mode="na_stp", n_mol=2, temp_cond=cond) for cond in ("stp", "liquid")]
    (nitrogen,), (liquid,) = _kit_states("chem_ionic_coexist_mole_v1", params)
    assert "44.8" in nitrogen["icm-k3"] and "不能由 22.4 换算" in liquid["icm-k3"]


def test_display_balanced_equation_only_for_smallest_whole_coefficients():
    params = [
        dict(reaction_id="h2_o2", c1=x, c2=y, c3=z) for x, y, z in ((1, 1, 1), (4, 2, 4), (2, 1, 2))
    ]
    (wrong,), (multiple,), (minimal,) = _kit_states("jchem_micro_balance_v1", params)
    assert "原子数不等" in wrong["mb-status"] and not wrong["mb-equation"]
    assert "同除以 2" in multiple["mb-status"] and not multiple["mb-equation"]
    assert minimal["mb-equation"] == "2H₂ + O₂ —点燃→ 2H₂O"


def test_solubility_limits_solution_mass_and_concentration():
    params = [dict(solute=m, temp_c=20, solute_g=50) for m in ("KNO3", "NaCl", "Ca(OH)2")]
    for (initial, saturated), limit in zip(
        _kit_states("jchem_solubility_curve_v1", params, click="sc-sat"), (31.6, 36, 0.165)
    ):
        assert float(initial["sc-k-c"].split()[0]) == pytest.approx(50 - limit)
        assert initial["sc-k-w"] == saturated["sc-k-w"]
        assert float(initial["sc-k-w"].rstrip("%")) == pytest.approx(
            100 * limit / (100 + limit), abs=0.0051
        )
        assert "恰好饱和" in saturated["sc-beak-t"]


def test_neutralization_and_the_separate_precipitation_experiment():
    volumes = (0, 14, 15, 16, 30)
    for (s,), v in zip(
        _kit_states(
            "jchem_acid_base_salt_wheel_v1",
            [dict(pair="CuSO4+NaOH", drop_vol_ml=v) for v in volumes],
        ),
        volumes,
    ):
        h = (v - 15) * 0.01 / (15 + v)
        ph = -math.log10(h) if h > 0 else 14 + math.log10(-h) if h < 0 else 7
        assert float(re.search(r"\d+\.\d+", s["ab-k-ph"])[0]) == pytest.approx(ph, abs=0.0051)
        assert ("NaOH" in s["ab-solutes"]) == (v < 15)
        assert ("HCl" in s["ab-solutes"]) == (v > 15)
        assert "蓝色" in s["ab-k-rxn"]


def test_sequential_silver_copper_displacement_and_water_electrolysis():
    params = [dict(added_metal="Fe", added_mass_step=i) for i in range(1, 6)]
    for i, (s, acid) in enumerate(
        _kit_states("jchem_metal_activity_rack_v1", params, click="mr-acid"), 1
    ):
        ag, cu = map(float, re.findall(r"\d+(?:\.\d+)?", s["mr-k-z"]))
        assert ag == pytest.approx(min(i / 100, 0.02) * 108)
        assert cu == pytest.approx(max(0, min((i - 2) / 200, 0.01)) * 64)
        assert ("Fe" in s["mr-next-val"]) == (i == 5)
        assert float(re.search(r"\d+\.\d+", acid["mr-k-z"])[0]) == pytest.approx(
            0.28 * i * 2 / 56, abs=0.000051
        )
    for q, (s,) in enumerate(
        _kit_states(
            "jchem_water_electrolysis_lab_v1",
            [dict(mode="electrolysis", charge_q=q) for q in range(1, 6)],
        ),
        1,
    ):
        assert s["wel-k2"] == f"H₂ {4 * q} mL | O₂ {2 * q} mL"
        assert "1 : 8" in s["wel-k3"]


def _geometry_cases():
    from deeptutor.learning.atlas.kit_v2.geom_spatial3d import (
        solve_spatial3d_scene,
        verify_spatial3d_invariants,
    )

    for scene in _pack(HIGH, "scenes_v1"):
        name = scene["scene_id"].rsplit(".", 1)[1]
        report = verify_spatial3d_invariants(scene)
        assert report.ok and report.checked_grid_count, (name, report)
        model = solve_spatial3d_scene(scene)
        assert all(n.state == "ok" for n in model.nodes.values()), name
        assert all(r["state"] == "ok" and not r["masked"] for r in model.readouts), name
        yield name, model, {r["id"]: r["value"] for r in model.readouts}


def test_crystal_population_and_coordination_from_periodic_images():
    """Compute occupancies from positions. Coordination needs neighbours in adjacent cells."""
    cases = {
        "nacl_cell": ({"Cl-": 4, "Na+": 4}, 6, 1 / 2),
        "cscl_cell": ({"Cl-": 1, "Cs+": 1}, 8, math.sqrt(3) / 2),
        "bcc_cell": ({"M": 2}, 8, math.sqrt(3) / 2),
        "fcc_cell": ({"M": 4}, 12, math.sqrt(2) / 2),
        "diamond_cell": ({"C": 8}, 4, math.sqrt(3) / 4),
    }
    for name, model, values in _geometry_cases():
        if "cell" not in model.nodes or name == "frac_coords_cell":
            continue
        mesh = model.nodes["cell"].extra["mesh"]
        populations, coordination, distance = cases.pop(mesh.preset)
        edge = math.dist(mesh.verts[0], mesh.verts[1])
        basis = {}
        counts = Counter()
        for atom in mesh.atoms:
            point = tuple(x / edge for x in atom["pos"])
            assert all(0 <= x <= 1 for x in point)
            counts[atom["label"]] += 1 / 2 ** sum(x in (0, 1) for x in point)
            reduced = tuple(x % 1 for x in point)
            assert basis.setdefault(reduced, atom["label"]) == atom["label"]
        assert counts == Counter(basis.values()) == populations, name
        for origin, element in basis.items():
            neighbours = []
            for delta in itertools.product((-1, 0, 1), repeat=3):
                for site, other in basis.items():
                    shifted = tuple(x + d for x, d in zip(site, delta, strict=True))
                    if origin != shifted:
                        neighbours.append((math.dist(origin, shifted), other))
            assert min(neighbours)[0] == pytest.approx(distance), name
            nearest = [symbol for d, symbol in neighbours if math.isclose(d, distance)]
            assert len(nearest) == coordination == values["r_cn"], (name, origin)
            if len(populations) > 1:
                assert element not in nearest, name
        if mesh.preset == "nacl_cell":
            assert values["r_z"] == counts["Cl-"] and values["r_na"] == counts["Na+"]
        elif mesh.preset == "cscl_cell":
            assert values["r_d"] == pytest.approx(distance * model.raw_params["a"])
        else:
            assert values["r_count"] == sum(counts.values())
            if mesh.preset == "diamond_cell":
                assert values["r_bond"] == pytest.approx(distance)
            else:
                occupied = sum(counts.values()) * 4 * math.pi * (distance / 2) ** 3 / 3
                assert values["r_pack"] == pytest.approx(occupied)
    assert not cases


def test_positions_agree_with_bond_angles_and_structure_readouts():
    def angle(u, v):
        cosine = sum(x * y for x, y in zip(u, v, strict=True)) / (math.hypot(*u) * math.hypot(*v))
        return math.degrees(math.acos(max(-1, min(1, cosine))))

    seen = set()
    for name, model, values in _geometry_cases():
        if "cell" in model.nodes:
            continue
        seen.add(name)
        if name == "orbital_s_p_3d":
            endpoints = [model.nodes["P" + axis].extra["pos3"] for axis in "xyz"]
            assert len(endpoints) == values["r_orb"]
            for a, b in itertools.combinations(endpoints, 2):
                assert angle(a, b) == pytest.approx(90)
            continue
        mesh = next(n.extra["mesh"] for n in model.nodes.values() if n.op == "polyhedron")
        positions = [a["pos"] for a in mesh.atoms]
        labels = [a["label"] for a in mesh.atoms]
        if "r_ang" in values:
            expected = {"C": math.degrees(math.acos(-1 / 3)), "N": 107, "O": 104.5, "B": 120}[
                labels[0]
            ]
            assert values["r_ang"] == pytest.approx(expected)
            assert positions[0] == (0, 0, 0) and len(positions) == len(mesh.bonds) + 1
            for a, b in itertools.combinations(positions[1:], 2):
                assert angle(a, b) == pytest.approx(expected, abs=0.01), name
        elif name == "sigma_pi_bonds":
            assert Counter(labels) == {"C": 2, "H": 4} and len({p[2] for p in positions}) == 1
            assert len(mesh.bonds) == values["r_sig"] == 5 and values["r_pi"] == 1
        elif name == "chiral_carbon_tetra":
            assert set(labels[1:]) == {"H", "OH", "COOH", "CH3"} and values["r_grp"] == 4
            for a, b in itertools.combinations(positions[1:], 2):
                assert angle(a, b) == pytest.approx(109.47, abs=0.5)
        else:
            assert name == "coordination_complex" and values["r_cn"] == len(mesh.bonds) == 6
            assert Counter(labels[1:]) == {"NH3": 4, "H2O": 2}
            radii = defaultdict(list)
            for pos, ligand in zip(positions[1:], labels[1:], strict=True):
                radii[ligand].append(math.dist(positions[0], pos))
            assert min(radii["H2O"]) > max(radii["NH3"])
    assert len(seen) == 8


def test_crystal_fractional_coordinates_and_scaled_edge_lengths():
    from deeptutor.learning.atlas.kit_v2.geom_spatial3d import solve_spatial3d_scene

    items = {r["scene_id"].rsplit(".", 1)[1]: r for r in _pack(HIGH, "scenes_v1")}
    assert len(items) == 14
    for point in itertools.product((0, 0.25, 0.5, 0.75, 1), repeat=3):
        model = solve_spatial3d_scene(
            items["frac_coords_cell"], dict(zip(("fx", "fy", "fz"), point, strict=True))
        )
        pos = model.nodes["P"].extra["pos3"]
        assert pos == pytest.approx(tuple(4 * x for x in point))
        assert model.readouts[0]["value"] == pytest.approx(math.hypot(*pos))
    for a in (1, 1.5, 2):
        model = solve_spatial3d_scene(items["cscl_crystal_cell"], {"a": a})
        assert model.readouts[1]["value"] == pytest.approx(math.sqrt(3) * a / 2)


_NODE_CHECK = r"""
import fs from "node:fs";
import {join} from "node:path";
import {pathToFileURL} from "node:url";
const path = name => pathToFileURL(join(process.argv[1], name)).href;
const {default: katex} = await import(path("katex.mjs"));
await import(path("contrib/mhchem.mjs"));
const expressions = JSON.parse(fs.readFileSync(0, "utf8"));
const hard = [], strict = [];
let count = 0, ceOrPu = 0;
for (const [tex, frequency] of expressions) {
    count += frequency;
    if (/\\(?:ce|pu)\{/.test(tex)) ceOrPu += frequency;
    try {
        katex.renderToString(tex, {throwOnError:true, strict:"error", trust:false});
    } catch (error) {
        // The retry only classifies the failure. Both lists must remain empty.
        try {
            katex.renderToString(tex, {throwOnError:true, strict:"ignore", trust:false});
            strict.push([tex, String(error)]);
        } catch {
            hard.push([tex, String(error)]);
        }
    }
}
console.log(JSON.stringify({katex:katex.version, count, unique:expressions.length, ceOrPu,
    hardCount:hard.length, strictCount:strict.length, failures:[...hard,...strict].slice(0,8)}));
if (hard.length || strict.length || !ceOrPu) process.exitCode=1;
"""


def _katex_cli():
    import argparse

    parser = argparse.ArgumentParser(
        description="Render the full chemistry corpus with a read-only KaTeX distribution."
    )
    parser.add_argument("--katex-dist", required=True, type=Path)
    args = parser.parse_args()
    tex = Counter()
    displayed = Counter()
    equations = set()
    shared = set()
    for subject in (HIGH, JUNIOR):
        review = _audit_subject(subject, exhaustive=True)
        tex.update(review.math)
        displayed.update(review.displayed)
        equations.update(review.owned)
        shared.update(review.shared)
    print(
        "reaction forms",
        len(equations),
        "additional shared answers",
        len(shared - equations),
        flush=True,
    )
    print(
        "raw",
        sum(tex.values()),
        len(tex),
        "display",
        sum(displayed.values()),
        len(displayed),
        "new display expressions",
        len(displayed.keys() - tex.keys()),
        flush=True,
    )
    tex.update(displayed)
    subprocess.run(
        [
            "node",
            "--input-type=module",
            "-e",
            _NODE_CHECK,
            str(args.katex_dist.resolve(strict=True)),
        ],
        input=json.dumps(list(tex.items()), ensure_ascii=False),
        text=True,
        encoding="utf-8",
        check=True,
    )


if __name__ == "__main__":
    _katex_cli()
