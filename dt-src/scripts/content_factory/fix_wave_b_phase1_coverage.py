"""Fix M4-A Phase 1 coverage bank leaks, derived pseudocode, and boilerplate across all 121 banks."""

from __future__ import annotations

import json
import re
from pathlib import Path

BANKS = Path(__file__).resolve().parents[2] / "deeptutor" / "learning" / "atlas" / "banks"


def load_bank(rel: str) -> tuple[Path, dict]:
    p = BANKS / rel
    return p, json.loads(p.read_text(encoding="utf-8"))


def save_bank(p: Path, d: dict) -> None:
    p.write_text(json.dumps(d, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def by_id(d: dict, kc: str) -> dict:
    for sp in d["specs"]:
        if sp.get("sub_kc_id") == kc:
            return sp
    raise KeyError(kc)


def map_strings(obj, fn):
    if isinstance(obj, str):
        return fn(obj)
    if isinstance(obj, list):
        return [map_strings(x, fn) for x in obj]
    if isinstance(obj, dict):
        return {fn(k) if isinstance(k, str) else k: map_strings(v, fn) for k, v in obj.items()}
    return obj


def update_spec_strings(sp: dict, fn) -> None:
    new_sp = map_strings(sp, fn)
    sp.clear()
    sp.update(new_sp)


def fix_targeted_kcs() -> None:
    # 1a. j_math.u05.t05.s1: put {unit} inside $...$ cleanly
    p, d = load_bank("j_math/u05.json")
    sp = by_id(d, "j_math.u05.t05.s1")
    sp["stem_zh_template"] = (
        "在记录「{ctx}」时，规定{pos_act}记为正，{neg_act}记为负。若{pos_act} ${v1}{unit}$ 记为 $+{v1}{unit}$，"
        "请分步判断{neg_act} ${v2}{unit}$ 应如何表示，并说明「不大于 ${v2}{unit}$」对应的不等式是什么。"
    )
    sp["final_answer_template"] = "记为 $-{v2}{unit}$，且「不大于 ${v2}{unit}$」对应的不等式为 $x \\le {v2}{unit}$"
    s1, s2 = sp["steps"][0], sp["steps"][1]
    s1["prompt_zh"] = "按照上述规定，{neg_act} ${v2}{unit}$ 应该用哪一个带符号的数表示？"
    s1["action_zh"] = "与正方向相反的量记为负数，因此记为 ${neg_v2}{unit}$。"
    s1["options"] = {"A": "${neg_v2}{unit}$", "B": "$+{v2}{unit}$", "C": "${v1}{unit}$"}
    s1["hints"][2]["text_zh"] = "{neg_act}与{pos_act}意义相反，故记作 ${neg_v2}{unit}$。"
    s1["hints"][2]["prompt_zh"] = s1["hints"][2]["text_zh"]
    s2["prompt_zh"] = "「不大于 ${v2}{unit}$」对应的不等式是什么？"
    s2["hints"][0]["text_zh"] = "「不大于」表示小于或等于，记为 $\\le$，右端数为 ${v2}{unit}$。"
    s2["hints"][0]["prompt_zh"] = s2["hints"][0]["text_zh"]
    s2["hints"][2]["text_zh"] = "「不大于 ${v2}{unit}$」即 $x \\le {v2}{unit}$。"
    s2["hints"][2]["prompt_zh"] = s2["hints"][2]["text_zh"]

    # 1b. j_math.u05.t10.s1: move {unit} outside $...$ & fix s1.options
    sp10 = by_id(d, "j_math.u05.t10.s1")
    sp10["stem_zh_template"] = (
        "在进行「{ctx}」时，需要确定调查方式。若总体数量为 ${n}$ {unit}，样本容量为 ${sample_size}$ {unit}，"
        "请判断应采用哪种调查方式，并说明理由。"
    )
    sp10["steps"][0]["action_zh"] = "根据调查范围与可行性判断，应采用「{opt_ok}」。"
    sp10["steps"][0]["options"] = {
        "A": "{opt_ok}",
        "B": "{opt_w1}",
        "C": "{opt_w2}",
        "D": "{opt_w3}",
    }
    update_spec_strings(sp10, lambda s: re.sub(r"\$(?:\\,)?\{sample_size\}\s+\{unit\}\$", "${sample_size}$ {unit}", s))

    # 1c. j_math.u05.t02.s3: wrap naked \frac in s1 options
    sp02 = by_id(d, "j_math.u05.t02.s3")
    for st in sp02.get("steps", []):
        if isinstance(st.get("options"), dict):
            for k, v in st["options"].items():
                if "\\frac" in v and "$" not in v:
                    st["options"][k] = "$" + v.replace("\\,", "") + "$"

    # 1d. j_math.u05.t11.s1: wrap 极差/组距 in \text{...}
    sp11 = by_id(d, "j_math.u05.t11.s1")
    update_spec_strings(sp11, lambda s: s.replace("\\frac{极差}{组距}", "\\frac{\\text{极差}}{\\text{组距}}"))
    save_bank(p, d)

    # 1e. j_math.u04.t02.s1 & j_math.u08.t02.s1
    p, d = load_bank("j_math/u04.json")
    sp = by_id(d, "j_math.u04.t02.s1")
    for sc in sp["variant_pool"]["scenarios"]:
        sc["unit"] = sc["unit"].strip("$")
    sp["stem_zh_template"] = (
        "在记录「{ctx}」时，规定{pos_value}记为正，{neg_value}记为负。若一个数的平方为 ${v1}{unit}^2$，"
        "请分步判断它的两个平方根各是多少，并说明 $0$ 属于哪一类数。"
    )
    sp["final_answer_template"] = "两个平方根分别是 ${sqrt_v1}{unit}$ 和 ${neg_sqrt_v1}{unit}$，且 0 既不是正数也不是负数，属于整数和有理数。"
    update_spec_strings(
        sp,
        lambda s: re.sub(
            r"\$(?:\\,)?\{neg_sqrt_v1\}\$\s*\{unit\}",
            "${neg_sqrt_v1}{unit}$",
            re.sub(r"\$(?:\\,)?\{sqrt_v1\}\$\s*\{unit\}", "${sqrt_v1}{unit}$", s),
        ),
    )
    save_bank(p, d)

    p, d = load_bank("j_math/u08.json")
    sp = by_id(d, "j_math.u08.t02.s1")
    for sc in sp["variant_pool"]["scenarios"]:
        sc["unit"] = sc["unit"].strip("$")
    sp["stem_zh_template"] = (
        "在记录「{ctx}」时，规定{pos_act}记为正，{neg_act}记为负。若某次变化量记为 ${a}{unit}$，"
        "请分步判断 $\\sqrt{ {a}^2 }$ 的值，并说明 $\\sqrt{a^2}$ 与 $(\\sqrt{a})^2$ 的区别。"
    )
    update_spec_strings(
        sp,
        lambda s: re.sub(
            r"\$(?:\\,)?\{sqrt_a2\}\$\s*\{unit\}",
            "${sqrt_a2}{unit}$",
            re.sub(r"\$(?:\\,)?\{a\}\$\s*\{unit\}", "${a}{unit}$", s),
        ),
    )
    save_bank(p, d)

    # 2. j_math.u06.t04.s2, j_math.u12.t01.s1, j_math.u12.t05.s1, j_math.u14.t03.s3, j_math.u13.t09.s4
    p, d = load_bank("j_math/u06.json")
    sp = by_id(d, "j_math.u06.t04.s2")
    sp["final_answer_template"] = "${angle_c}^\\circ$"
    save_bank(p, d)

    p, d = load_bank("j_math/u12.json")
    sp1 = by_id(d, "j_math.u12.t01.s1")
    sp1["stem_zh_template"] = "在「{sc}，旋转角为 ${p}$」的旋转中，请判断以下说法是否正确。"
    sp5 = by_id(d, "j_math.u12.t05.s1")
    sp5["stem_zh_template"] = "在「{ctx}」中，已知弧长为 ${arc_len}$，弦长为 ${chord_len}$，圆心角为 ${central_angle}^\\circ$。请分步判断圆周角的度数，并说明圆周角与圆心角的关系。"
    sp5["steps"][0]["options"]["A"] = "${circle_angle}^\\circ$"
    sp5["steps"][0]["options"]["B"] = "${central_angle}^\\circ$"
    save_bank(p, d)

    p, d = load_bank("j_math/u14.json")
    sp = by_id(d, "j_math.u14.t03.s3")
    sp["stem_zh_template"] = "在「{sc}」中，比较 $\\sin A$ 与 $\\cos A$ 的大小（设 $A = {p}$）。"
    sp3 = by_id(d, "j_math.u14.t03.s1")
    update_spec_strings(
        sp3,
        lambda s: s.replace("\\frac{对边}{斜边}", "\\frac{\\text{对边}}{\\text{斜边}}").replace("\\frac{邻边}{斜边}", "\\frac{\\text{邻边}}{\\text{斜边}}"),
    )
    save_bank(p, d)

    p, d = load_bank("j_math/u13.json")
    sp = by_id(d, "j_math.u13.t09.s4")
    sp["stem_zh_template"] = "在「{sc}」中，设矩形长为 $l = k \\cdot a$，宽为 $w = k \\cdot b$，请分步分析矩形面积随 $k$ 的变化并确定当 $k = \\frac{1}{2}$ 时面积取最大值。"
    sp3 = by_id(d, "j_math.u13.t03.s2")
    sp3["steps"][0]["hints"][1]["sub_expected"] = "正"
    sp3["steps"][0]["hints"][1]["sub_options"] = ["正", "负"]
    save_bank(p, d)

    p, d = load_bank("j_math/u10.json")
    sp08 = by_id(d, "j_math.u10.t08.s3")
    update_spec_strings(sp08, lambda s: s.replace("a\\times 原均值 + b", "a \\times \\text{原均值} + b").replace("{mean_y}", "{mean}"))
    save_bank(p, d)

    p, d = load_bank("j_math/u11.json")
    sp09 = by_id(d, "j_math.u11.t09.s3")
    sp09["steps"][0]["hints"][1]["sub_expected"] = "右侧，$a$ 与 $b$ 异号"
    sp09["steps"][0]["hints"][1]["sub_options"] = ["右侧，$a$ 与 $b$ 异号", "左侧，$a$ 与 $b$ 同号"]
    save_bank(p, d)

    # 3. h_bio.u11.t01.s1 (SQL derived + \text{{temp}} + distinct options), h_bio.u10.t07.s1, h_bio.u02.t09.s2
    p, d = load_bank("h_bio/u11.json")
    sp = by_id(d, "h_bio.u11.t01.s1")
    sp["variant_pool"]["derived"] = {
        "fermentation_type": "'乳酸' if organism == '乳酸菌' else ('果酒' if temp < 30 else '果醋')",
        "ferment_w1": "'果酒' if organism == '乳酸菌' else ('果醋' if temp < 30 else '果酒')",
        "ferment_w2": "'果醋' if organism == '乳酸菌' else '乳酸'",
        "ferment_w3": "'沼气'",
        "metabolism_type": "'厌氧' if organism == '乳酸菌' else ('兼性厌氧' if organism == '酵母菌' else '好氧')",
        "meta_w1": "'好氧' if organism == '乳酸菌' else ('好氧' if organism == '酵母菌' else '厌氧')",
        "meta_w2": "'兼性厌氧' if organism == '乳酸菌' else ('厌氧' if organism == '酵母菌' else '兼性厌氧')",
        "meta_w3": "'自养'",
    }
    sp["steps"][0]["options"] = {
        "A": "{fermentation_type}发酵",
        "B": "{ferment_w1}发酵",
        "C": "{ferment_w2}发酵",
        "D": "{ferment_w3}发酵",
    }
    sp["steps"][1]["options"] = {
        "A": "{metabolism_type}代谢",
        "B": "{meta_w1}代谢",
        "C": "{meta_w2}代谢",
        "D": "{meta_w3}代谢",
    }
    update_spec_strings(sp, lambda s: s.replace("\\text{{temp}}^\\circ\\text{C}", "{temp}^\\circ\\text{C}"))
    save_bank(p, d)

    p, d = load_bank("h_bio/u10.json")
    sp = by_id(d, "h_bio.u10.t07.s1")
    sp["stem_zh_template"] = "已知某动物的摄入量为 ${ingest}\\text{ kJ}$，粪便量为 ${feces}\\text{ kJ}$。根据能量流动公式，该动物的同化量是多少？"
    save_bank(p, d)

    p, d = load_bank("h_bio/u02.json")
    sp = by_id(d, "h_bio.u02.t09.s2")
    sp["stem_zh_template"] = sp["stem_zh_template"].replace("\\degree C", "^\\circ\\text{C}")
    save_bank(p, d)

    # 4. h_chem fixes
    p, d = load_bank("h_chem/u03.json")
    sp = by_id(d, "h_chem.u03.t07.s2")
    update_spec_strings(sp, lambda s: s.replace("\\text{HClO}和\\text{H}_2\\text{SO}_4", "\\text{HClO}$ 和 $\\text{H}_2\\text{SO}_4"))
    save_bank(p, d)

    p, d = load_bank("h_chem/u07.json")
    sp = by_id(d, "h_chem.u07.t10.s3")
    update_spec_strings(sp, lambda s: s.replace("\\text{Ag}_全_2\\text{CrO}_4", "\\text{Ag}_2\\text{CrO}_4"))
    sp["stem_zh_template"] = "在「{sc}」实验中，请判断沉淀溶解平衡移动方向与离子浓度变化规则。"
    save_bank(p, d)

    p, d = load_bank("h_chem/u11.json")
    sp = by_id(d, "h_chem.u11.t01.s3")
    update_spec_strings(sp, lambda s: s.replace("\\text{{p}}\\text{COOH}", "\\text{ {p}COOH }"))
    save_bank(p, d)

    p, d = load_bank("h_chem/u12.json")
    sp = by_id(d, "h_chem.u12.t05.s3")
    update_spec_strings(sp, lambda s: s.replace("\\text{KMnO}_前_4", "\\text{KMnO}_4"))
    save_bank(p, d)

    # 5. j_chem fixes
    p, d = load_bank("j_chem/u04.json")
    sp = by_id(d, "j_chem.u04.t05.s2")
    update_spec_strings(sp, lambda s: s.replace("\\text{{p}}", "\\text{ {p} }"))
    save_bank(p, d)

    p, d = load_bank("j_chem/u05.json")
    sp2 = by_id(d, "j_chem.u05.t02.s3")
    sp2["steps"][2]["hints"][1]["sub_expected"] = "一定含氧"
    sp2["steps"][2]["hints"][1]["sub_options"] = ["一定含氧", "一定不含氧", "可能含氧"]
    sp3 = by_id(d, "j_chem.u05.t03.s2")
    sp3["final_answer_template"] = "$\\text{C} + \\text{O}_2 \\xrightarrow{\\text{点燃}} \\text{CO}_2$"
    sp7 = by_id(d, "j_chem.u05.t07.s1")
    sp7["stem_zh_template"] = sp7["stem_zh_template"].replace("{mA}$和 {mB}$", "${mA}$ 和 ${mB}$")
    save_bank(p, d)

    p, d = load_bank("j_chem/u06.json")
    for kc_id in ("j_chem.u06.t02.s1", "j_chem.u06.t02.s2"):
        sp_k = by_id(d, kc_id)
        update_spec_strings(
            sp_k,
            lambda s: s.replace("\\xrightarrow{点燃}", "\\xrightarrow{\\text{点燃}}").replace("\\xrightarrow{高温}", "\\xrightarrow{\\text{高温}}"),
        )
    sp3 = by_id(d, "j_chem.u06.t02.s3")
    for sc in sp3["variant_pool"]:
        if sc.get("w3") and "\\stackrel" in sc["w3"] and "$" not in sc["w3"]:
            sc["w3"] = "化学方程式应为 $\\text{C}+\\text{CO}_2\\stackrel{\\text{高温}}{=}2\\text{CO}$，已配平"
    save_bank(p, d)

    p, d = load_bank("j_chem/u09.json")
    sp = by_id(d, "j_chem.u09.t07.s2")
    update_spec_strings(
        sp,
        lambda s: (
            s.replace("\\text{{reactant1}}", "\\text{ {reactant1} }")
            .replace("\\text{{reactant2}}", "\\text{ {reactant2} }")
            .replace("\\text{{product1}}", "\\text{ {product1} }")
            .replace("\\text{{product2}}", "\\text{ {product2} }")
        ),
    )
    save_bank(p, d)

    p, d = load_bank("j_chem/u10.json")
    sp3 = by_id(d, "j_chem.u10.t03.s2")
    update_spec_strings(
        sp3,
        lambda s: (
            s.replace("\\text{{main_substance}}", "\\text{ {main_substance} }")
            .replace("\\text{{impurity}}", "\\text{ {impurity} }")
            .replace("\\text{{wrong_reagent}}", "\\text{ {wrong_reagent} }")
            .replace("\\text{{correct_reagent}}", "\\text{ {correct_reagent} }")
        ),
    )
    sp4 = by_id(d, "j_chem.u10.t04.s1")
    sp4["final_answer_template"] = sp4["final_answer_template"].replace("\\xrightarrow{高温}", "\\xrightarrow{\\text{高温}}")
    save_bank(p, d)

    # 6. h_math fixes
    p, d = load_bank("h_math/u04.json")
    sp = by_id(d, "h_math.u04.t01.s2")
    update_spec_strings(sp, lambda s: s.replace("\\frac{具\\pi R^2}{4}", "\\frac{\\pi R^2}{4}"))
    save_bank(p, d)

    p, d = load_bank("h_math/u05.json")
    sp = by_id(d, "h_math.u05.t06.s3")
    sp["stem_zh_template"] = "在高一/高二数学中，给定「{sc}」，请分步推导 $ab$ 与 $a+b$ 的最值求法。"
    save_bank(p, d)

    p, d = load_bank("h_math/u09.json")
    sp = by_id(d, "h_math.u09.t04.s3")
    sp["steps"][1]["why_zh"] = "若 $\\vec{n} \\cdot \\vec{u} \\neq 0$，则 $\\vec{n}$ 与 $\\vec{u}$ 不正交。"
    save_bank(p, d)

    # 7. h_phys & j_phys fixes
    p, d = load_bank("h_phys/u02.json")
    sp = by_id(d, "h_phys.u02.t06.s2")
    sp["stem_zh_template"] = sp["stem_zh_template"].replace("作用力 {theta}^\\circ", "作用力夹角 ${theta}^\\circ$")
    save_bank(p, d)

    p, d = load_bank("h_phys/u04.json")
    sp3 = by_id(d, "h_phys.u04.t01.s3")
    sp3["steps"][0]["hints"][1]["sub_expected"] = "静水船速 $10\\text{ m/s}$"
    sp3["steps"][0]["hints"][1]["sub_options"] = ["静水船速 $10\\text{ m/s}$", "水速 $6\\text{ m/s}$"]
    sp8 = by_id(d, "h_phys.u04.t08.s2")
    update_spec_strings(
        sp8,
        lambda s: s.replace("\\text{{m}}", "{m}").replace("\\text{{v}}", "{v}").replace("\\text{{R}}", "{R}"),
    )
    save_bank(p, d)

    p, d = load_bank("h_phys/u07.json")
    sp3 = by_id(d, "h_phys.u07.t03.s1")
    update_spec_strings(
        sp3,
        lambda s: s.replace("R_{总}", "R_{\\text{总}}").replace("R_{并}", "R_{\\text{并}}").replace("I_{总}", "I_{\\text{总}}"),
    )
    sp11 = by_id(d, "h_phys/u07.t11.s3" if False else "h_phys.u07.t11.s3")
    sp11["stem_zh_template"] = sp11["stem_zh_template"].replace("$R$ = {R} \\Omega", "$R = {R}\\,\\Omega$")
    save_bank(p, d)

    p, d = load_bank("h_phys/u08.json")
    sp = by_id(d, "h_phys.u08.t05.s3")
    update_spec_strings(sp, lambda s: s.replace("E_{初}=E_{末}", "E_{\\text{初}} = E_{\\text{末}}"))
    save_bank(p, d)

    p, d = load_bank("h_phys/u12.json")
    sp = by_id(d, "h_phys.u12.t03.s3")
    sp["stem_zh_template"] = "在高中物理实验「{sc}」中，请结合实验操作规范与温度单位换算，判断下列描述中哪一项正确。"
    update_spec_strings(sp, lambda s: s.replace("p_相加", "p_{\\text{相加}}"))
    save_bank(p, d)

    p, d = load_bank("j_phys/u05.json")
    sp = by_id(d, "j_phys.u05.t05.s4")
    sp["steps"][1]["hints"][1]["sub_expected"] = "$\\text{kg/m}^3$ 或 $\\text{g/cm}^3$"
    sp["steps"][1]["hints"][1]["sub_options"] = ["$\\text{kg/m}^3$ 或 $\\text{g/cm}^3$", "$\\text{kg}$", "$\\text{m}^3$"]
    save_bank(p, d)

    p, d = load_bank("j_phys/u07.json")
    sp2 = by_id(d, "j_phys.u07.t02.s3")
    update_spec_strings(sp2, lambda s: s.replace("\\text{{A}}", "{A}").replace("\\text{{m}}", "{m}"))
    sp8 = by_id(d, "j_phys.u07.t08.s4")
    sp8["steps"][1]["hints"][1]["sub_expected"] = "$F_{\\text{浮}} = G - F_{\\text{示}}$"
    sp8["steps"][1]["hints"][1]["sub_options"] = ["$F_{\\text{浮}} = G - F_{\\text{示}}$", "$F_{\\text{浮}} = G + F_{\\text{示}}$", "$F_{\\text{浮}} = F_{\\text{示}} - G$"]
    sp11 = by_id(d, "j_phys.u07.t11.s3")
    update_spec_strings(sp11, lambda s: s.replace("F_{浮}", "F_{\\text{浮}}"))
    save_bank(p, d)

    p, d = load_bank("j_phys/u10.json")
    sp = by_id(d, "j_phys.u10.t04.s3")
    update_spec_strings(sp, lambda s: s.replace("I_{总}", "I_{\\text{总}}"))
    save_bank(p, d)

    p, d = load_bank("j_phys/u11.json")
    sp = by_id(d, "j_phys.u11.t01.s1")
    sp["steps"][1]["hints"][1]["sub_expected"] = "乘以 $3.6 \\times 10^6$"
    sp["steps"][1]["hints"][1]["sub_options"] = ["乘以 $3.6 \\times 10^6$", "除以 $3.6 \\times 10^6$"]
    save_bank(p, d)

    # 8. u_calc, u_linalg, u_prob fixes
    p, d = load_bank("u_calc/u01.json")
    sp = by_id(d, "u_calc.u01.t09.s3")
    update_spec_strings(sp, lambda s: s.replace("\\lim_{x \\to 源 0}", "\\lim_{x \\to 0}"))
    sp11 = by_id(d, "u_calc.u01.t11.s1")
    for sc in sp11["variant_pool"]:
        if "\\begin{cases}" in sc.get("sc", "") and "$" not in sc["sc"]:
            sc["sc"] = re.sub(r"(\\begin\{cases\}.*?\\end\{cases\})", r"$\1$", sc["sc"])
    save_bank(p, d)

    p, d = load_bank("u_calc/u02.json")
    sp = by_id(d, "u_calc.u02.t02.s1")
    sp["stem_zh_template"] = sp["stem_zh_template"].replace("参量为「{p}」", "考虑函数 $f(x) = {p}$")
    save_bank(p, d)

    p, d = load_bank("u_calc/u03.json")
    sp = by_id(d, "u_calc.u03.t10.s3")
    update_spec_strings(sp, lambda s: s.replace("Q(a)\\ge 非 0", "Q(a)\\ge 0"))
    save_bank(p, d)

    p, d = load_bank("u_calc/u07.json")
    sp = by_id(d, "u_calc.u07.t02.s2")
    update_spec_strings(sp, lambda s: s.replace("g(y) = 被积函数", "g(y) = 0"))
    save_bank(p, d)

    p, d = load_bank("u_calc/u08.json")
    sp = by_id(d, "u_calc.u08.t02.s3")
    sp["stem_zh_template"] = sp["stem_zh_template"].replace("给定 \\lvert\\lambda\\vec{a}+\\mu\\vec{b}\\rvert", "给定 $\\lvert\\lambda\\vec{a}+\\mu\\vec{b}\\rvert$")
    save_bank(p, d)

    p, d = load_bank("u_calc/u10.json")
    sp = by_id(d, "u_calc.u10.t06.s1")
    sp["stem_zh_template"] = sp["stem_zh_template"].replace("请用 {p} 具体数值", "请用 ${p}$ 具体数值")
    save_bank(p, d)

    p, d = load_bank("u_linalg/u06.json")
    sp = by_id(d, "u_linalg.u06.t04.s3")
    update_spec_strings(sp, lambda s: s.replace("$\\text{{p}}$", "${p}$"))
    save_bank(p, d)

    p, d = load_bank("u_prob/u01.json")
    sp = by_id(d, "u_prob.u01.t10.s4")
    sp["stem_zh_template"] = "在概率论中，考虑「{sc}」的独立性与互斥性关系，请分步判定下列规范结论。"
    save_bank(p, d)

    p, d = load_bank("u_prob/u02.json")
    sp = by_id(d, "u_prob.u02.t11.s3")
    sp["stem_zh_template"] = sp["stem_zh_template"].replace("分布为 {p}）", "分布为 ${p}$）")
    save_bank(p, d)

    p, d = load_bank("u_prob/u03.json")
    sp10 = by_id(d, "u_prob.u03.t10.s4")
    sp10["stem_zh_template"] = sp10["stem_zh_template"].replace("设随机变量 $X$服从 {p}，", "设随机变量 $X$ 服从 ${p}$，")
    sp7 = by_id(d, "u_prob.u03.t07.s1")
    update_spec_strings(sp7, lambda s: s.replace("f_X(x) > 全", "f_X(x) > 0"))
    sp7["stem_zh_template"] = "在概率论与数理统计核心推断（「{sc}」情境，$f(x, y)$ 为联合密度）中，请分步判定条件密度 $f_{Y \\mid X}(y \\mid x) = \\frac{f(x, y)}{f_X(x)}$ 的定义域与归一性。"
    save_bank(p, d)

    p, d = load_bank("u_prob/u05.json")
    sp1 = by_id(d, "u_prob.u05.t01.s1")
    sp1["stem_zh_template"] = sp1["stem_zh_template"].replace("分布为 {p}）", "分布为 ${p}$）")
    sp2 = by_id(d, "u_prob.u05.t02.s3")
    sp2["stem_zh_template"] = "在「{sc}」的情境中，设 $X$ 为随机需求量、$c$ 为库存容量，请分步计算 $E[\\min(X, c)]$。"
    sp6 = by_id(d, "u_prob.u05.t06.s2")
    update_spec_strings(sp6, lambda s: s.replace("= 立减至 0", "= 0"))
    save_bank(p, d)

    p, d = load_bank("u_prob/u06.json")
    sp1 = by_id(d, "u_prob.u06.t01.s3")
    sp1["stem_zh_template"] = "在概率论与数理统计核心推断的「{sc}」情境中，请分步判定关于独立事件概率与大数定律陈述的正确性。"
    sp6 = by_id(d, "u_prob.u06.t06.s2")
    update_spec_strings(sp6, lambda s: s.replace("\\hat{的平方}", "\\hat{p}"))
    save_bank(p, d)

    p, d = load_bank("u_prob/u08.json")
    sp = by_id(d, "u_prob.u08.t07.s3")
    sp["stem_zh_template"] = "在均匀分布 $U(0,\\theta)$ 下，针对「{sc}」，请辨析矩估计 $2\\bar{X}$ 与极大似然估计 $\\max X_i$ 的性质。"
    save_bank(p, d)

    p, d = load_bank("u_prob/u09.json")
    sp = by_id(d, "u_prob.u09.t03.s3")
    update_spec_strings(sp, lambda s: s.replace("S^癍2", "S^2"))
    save_bank(p, d)


def fix_remaining_phase1_residue() -> None:
    # 1. h_chem.u04.t05.s2: (浓) inside \text{(浓)}
    p, d = load_bank("h_chem/u04.json")
    sp = by_id(d, "h_chem.u04.t05.s2")
    update_spec_strings(sp, lambda s: s.replace("\\text{HNO}_3(浓)", "\\text{HNO}_3\\text{(浓)}"))
    save_bank(p, d)

    # 2. h_phys.u02.t06.s2, h_phys.u02.t10.s2, h_phys.u07.t03.s1, h_phys.u07.t11.s3
    p, d = load_bank("h_phys/u02.json")
    sp6 = by_id(d, "h_phys.u02.t06.s2")
    sp6["stem_zh_template"] = "在「{sc}」中，请判断力的平衡条件与合力分析方法。"
    sp10 = by_id(d, "h_phys.u02.t10.s2")
    update_spec_strings(sp10, lambda s: s.replace("倾角为 {p} 时", "倾角为 ${p}$ 时"))
    save_bank(p, d)

    p, d = load_bank("h_phys/u07.json")
    sp3 = by_id(d, "h_phys.u07.t03.s1")
    update_spec_strings(sp3, lambda s: s.replace("R_{串}", "R_{\\text{串}}"))
    sp11 = by_id(d, "h_phys.u07.t11.s3")
    update_spec_strings(sp11, lambda s: s.replace("$R$ = 6 \\Omega", "$R = 6\\,\\Omega$").replace("「{p}」", ""))
    sp11["stem_zh_template"] = sp11["stem_zh_template"].strip()
    save_bank(p, d)

    # 3. j_chem.u05.t07.s1, j_chem.u06.t02.s3, j_chem.u10.t04.s1
    p, d = load_bank("j_chem/u05.json")
    sp = by_id(d, "j_chem.u05.t07.s1")
    sp["stem_zh_template"] = re.sub(
        r"分别为\s*\{a_mr\}\$?\s*和\s*\{b_mr\}\$?",
        "分别为 ${a_mr}$ 和 ${b_mr}$",
        sp["stem_zh_template"],
    )
    save_bank(p, d)

    p, d = load_bank("j_chem/u06.json")
    sp = by_id(d, "j_chem.u06.t02.s3")
    update_spec_strings(
        sp,
        lambda s: s.replace("化学方程式应为C+CO2\\stackrel{\\text{高温}}{=}2CO，已配平", "化学方程式应为 $\\text{C}+\\text{CO}_2\\stackrel{\\text{高温}}{=}2\\text{CO}$，已配平"),
    )
    save_bank(p, d)

    p, d = load_bank("j_chem/u10.json")
    sp = by_id(d, "j_chem.u10.t04.s1")
    update_spec_strings(sp, lambda s: s.replace("\\xrightarrow{高温}", "\\xrightarrow{\\text{高温}}"))
    save_bank(p, d)

    # 4. j_math.u04.t02.s1, j_math.u10.t08.s3, j_math.u12.t05.s1
    p, d = load_bank("j_math/u04.json")
    sp = by_id(d, "j_math.u04.t02.s1")
    update_spec_strings(
        sp,
        lambda s: re.sub(
            r"\$(?:\\,)?\{neg_sqrt_v2\}\$\s*\{unit\}",
            "${neg_sqrt_v2}{unit}$",
            re.sub(r"\$(?:\\,)?\{sqrt_v2\}\$\s*\{unit\}", "${sqrt_v2}{unit}$", s),
        ),
    )
    save_bank(p, d)

    p, d = load_bank("j_math/u10.json")
    sp = by_id(d, "j_math.u10.t08.s3")
    update_spec_strings(sp, lambda s: s.replace("a^2 \\times 原方差", "a^2 \\times \\text{原方差}"))
    save_bank(p, d)

    p, d = load_bank("j_math/u12.json")
    sp = by_id(d, "j_math.u12.t05.s1")
    sp["steps"][0]["options"]["C"] = "${central_angle}^\\circ + 30^\\circ$"
    save_bank(p, d)

    # 5. u_calc.u01.t11.s1, u_calc.u02.t02.s1, u_calc.u08.t02.s3, plus quoted derived in u03/u04/u12
    p, d = load_bank("u_calc/u01.json")
    sp = by_id(d, "u_calc.u01.t11.s1")
    for row in sp["variant_pool"]:
        pval = str(row.get("p") or "")
        if "\\" in pval and "$" not in pval:
            row["p"] = f"${pval}$"
    save_bank(p, d)

    p, d = load_bank("u_calc/u02.json")
    sp = by_id(d, "u_calc.u02.t02.s1")
    update_spec_strings(sp, lambda s: s.replace("参量为「{p}」", "考虑函数 $f(x) = {p}$"))
    save_bank(p, d)

    p, d = load_bank("u_calc/u08.json")
    sp = by_id(d, "u_calc.u08.t02.s3")
    sp["stem_zh_template"] = sp["stem_zh_template"].replace("给定 {p} 的计算公式", "给定 ${p}$ 的计算公式")
    save_bank(p, d)

    p, d = load_bank("u_calc/u03.json")
    sp = by_id(d, "u_calc.u03.t02.s3")
    sp["variant_pool"] = [
        {"a": a, "b": b, "c": c, "val": "唯一实根", "w1": "至少两个实根", "w2": "无实根", "w3": "三个互异实根"}
        for a in (-2, -1, 1, 2)
        for b in (2, 3, 4)
        for c in (-3, -2, 2, 3)
        if a ** 2 < 3 * b
    ]
    save_bank(p, d)

    p, d = load_bank("u_calc/u04.json")
    sp = by_id(d, "u_calc.u04.t04.s2")
    sp["variant_pool"] = [
        {
            "b": b,
            "two_b": 2 * b,
            "val": f"\\frac{{1}}{{{2 * b}}}\\tan^2({b}x) + C",
            "w1": f"\\frac{{1}}{{{b}}}\\tan^2({b}x) + C",
            "w2": f"\\tan^2({b}x) + C",
            "w3": f"\\frac{{1}}{{{2 * b}}}\\sec^2({b}x)",
        }
        for b in (2, 3, 4, 5)
    ]
    sp["steps"][1]["hints"][2]["prompt_zh"] = "结果为 ${val}$。"
    save_bank(p, d)

    p, d = load_bank("u_calc/u12.json")
    sp = by_id(d, "u_calc.u12.t05.s3")
    sp["variant_pool"] = [
        {"a": a, "b": b, "c": c, "val": "发散（通项不趋于0）", "w1": "条件收敛", "w2": "绝对收敛", "w3": "仅当 c=0 时收敛"}
        for a in (2, 4)
        for b in (1, 3)
        for c in (1, 3)
    ]
    save_bank(p, d)

    # 6. u_prob.u05.t02.s1 vp[0,2,3]['w1']
    p, d = load_bank("u_prob/u05.json")
    sp = by_id(d, "u_prob.u05.t02.s1")
    sp["variant_pool"][0]["w1"] = "误以为 $E[1/X] = \\frac{1}{ E[X] }$"
    sp["variant_pool"][2]["w1"] = "误以为 $E[\\sqrt{X}] = \\sqrt{ E[X] }$"
    sp["variant_pool"][3]["w1"] = "误以为 $E[e^X] = e^{ E[X] }$"
    save_bank(p, d)

    # 7. Last 5 residue items (u_calc.u02.t02.s1, u_calc.u08.t02.s3, h_chem.u05.t08.s1, h_chem.u10.t02.s4, j_chem.u10.t04.s1)
    p, d = load_bank("u_calc/u02.json")
    sp = by_id(d, "u_calc.u02.t02.s1")
    for row in sp["variant_pool"]:
        row["p"] = str(row.get("p") or "").strip("$")
    update_spec_strings(sp, lambda s: s.replace("考虑函数 $f(x) = {p}$", "考虑典型表达式 ${p}$"))
    save_bank(p, d)

    p, d = load_bank("u_calc/u08.json")
    sp = by_id(d, "u_calc.u08.t02.s3")
    for row in sp.get("variant_pool", []):
        if isinstance(row, dict) and "p" in row:
            row["p"] = str(row["p"]).strip("$")
    update_spec_strings(sp, lambda s: s.replace("关于 {p} 的计算", "关于 ${p}$ 的计算"))
    save_bank(p, d)

    p, d = load_bank("h_chem/u05.json")
    sp = by_id(d, "h_chem.u05.t08.s1")
    sp["stem_zh_template"] = "在高中化学中，关于「{sc}」的组成及「淀粉与纤维素非同分异构体」的辨析，下列描述正确的是？"
    save_bank(p, d)

    p, d = load_bank("h_chem/u10.json")
    sp = by_id(d, "h_chem.u10.t02.s4")
    sp["stem_zh_template"] = "在高中化学核心原理情境「{sc}」中，请分步判断晶胞中原子的均摊系数与化合价守恒规则。"
    update_spec_strings(sp, lambda s: s.replace("考虑温度 $T = {p}\\text{ }^\\circ\\text{C}$ 下的晶胞结构，请判断", "请结合晶胞结构判断"))
    save_bank(p, d)

    p, d = load_bank("j_chem/u10.json")
    sp = by_id(d, "j_chem.u10.t04.s1")
    update_spec_strings(sp, lambda s: s.replace("\\xrightarrow{点燃}", "\\xrightarrow{\\text{点燃}}"))
    save_bank(p, d)


def strip_boilerplate_all_banks() -> None:
    feat_patterns = [
        re.compile(r"（特征参量取[^（）]*）"),
        re.compile(r"，特征参量取[^，。]*。?$"),
        re.compile(r"特征参量取[^，。]*[，。]\s*"),
        re.compile(r"，特征参数为「\{p\}」。?"),
        re.compile(r"考虑特征参量\s*\{p\}\s*，?"),
    ]
    bio_chem_patterns = [
        re.compile(r"（(?:概念类型|样本观测基数|样本观测对象|样本观测实例|样本比值|目标片段长度)\s*\$?[A-Za-z]\s*=\s*\{p\}\$?）"),
        re.compile(r"，\s*(?:样本观测基数|样本观测对象|样本观测实例)\s*\$?[A-Za-z]\s*=\s*\{p\}\$?"),
        re.compile(r"(?:样本观测基数|样本观测对象|样本观测实例)\s*\$?[A-Za-z]\s*=\s*\{p\}\$?\s*[，。]\s*"),
        re.compile(r"（(?:在|实验条件：)温度\s*\$T\s*=\s*\{p\}(?:\\text\{\s*\})?\^\\circ\\text\{C\}\$?(?:下)?）"),
        re.compile(r"针对温度\s*\$T\s*=\s*\{p\}(?:\\text\{\s*\})?\^\\circ\\text\{C\}\$\s*的"),
        re.compile(r"分析在温度\s*\$T\s*=\s*\{p\}(?:\\text\{\s*\})?\^\\circ\\text\{C\}\$\s*下，"),
        re.compile(r"当温度\s*\$T\s*=\s*\{p\}(?:\\text\{\s*\})?(?:\^\\circ\\text\{C\}|\\text\{\s*反应类型\})\$\s*时，"),
        re.compile(r"在温度\s*\$T\s*=\s*\{p\}(?:\\text\{\s*\})?\^\\circ\\text\{C\}\$\s*的(?:高中化学核心原理情境|条件下进行。?)?"),
        re.compile(r"考虑温度\s*\$T\s*=\s*\{p\}(?:\\text\{\s*\})?\^\\circ\\text\{C\}\$\s*下的"),
        re.compile(r"请在温度\s*\$T\s*=\s*\{p\}(?:\\text\{\s*\})?\^\\circ\\text\{C\}\$\s*的条件下进行。"),
        re.compile(r"温度\s*\$T\s*=\s*\{p\}(?:\\text\{\s*\})?\^\\circ\\text\{C\}\$\s*下，"),
        re.compile(r"在温度\s*\$T\s*=\s*\{p\}\s*(?:\\text\{\s*\})?\\text\{M\}\$\s*的条件下，"),
        re.compile(r"在温度\s*\$T\s*=\s*\{p\}\$\s*的条件下，"),
    ]

    def clean_text_bp(txt: str, patterns: list[re.Pattern]) -> str:
        new_t = txt
        for pat in patterns:
            new_t = pat.sub("", new_t)
        return (
            new_t.replace("。。", "。")
            .replace("？。", "？")
            .replace("，。", "。")
            .replace("的「", "「")
            .replace("请请", "请")
            .strip()
        )

    feat_cleaned = 0
    bc_cleaned = 0
    thin_cleaned = 0

    for p in sorted(BANKS.glob("*/*.json")):
        d = json.loads(p.read_text(encoding="utf-8"))
        changed = False
        for sp in d.get("specs", []):
            kid = sp["sub_kc_id"]
            stem = sp.get("stem_zh_template") or ""
            rest = json.dumps({"final": sp.get("final_answer_template"), "steps": sp.get("steps")}, ensure_ascii=False)

            if "特征参" in stem:
                if kid == "h_phys.u10.t13.s4":
                    stem = stem.replace(
                        "（特征参量取 {m} kg 和斜面倾角 {theta}°）",
                        "（导体棒质量 $m = {m}\\text{ kg}$，斜面倾角 $\\theta = {theta}^\\circ$）",
                    )
                    feat_cleaned += 1
                else:
                    new_stem = clean_text_bp(stem, feat_patterns)
                    if new_stem != stem:
                        stem = new_stem
                        feat_cleaned += 1
                sp["stem_zh_template"] = stem
                changed = True

            # Clean 特征参 in unseen_transfer and steps
            ut = sp.get("unseen_transfer")
            if isinstance(ut, dict) and "特征参" in json.dumps(ut, ensure_ascii=False):
                update_spec_strings(ut, lambda s: clean_text_bp(s, feat_patterns) if "特征参" in s else s)
                feat_cleaned += 1
                changed = True

            if sp.get("subject_id") in ("h_bio", "h_chem") and ("{p}" not in rest or kid == "h_chem.u10.t02.s4"):
                new_stem = sp.get("stem_zh_template") or ""
                cleaned = clean_text_bp(new_stem, bio_chem_patterns)
                if cleaned != new_stem:
                    sp["stem_zh_template"] = cleaned
                    bc_cleaned += 1
                    changed = True

            before = json.dumps(sp, ensure_ascii=False)
            update_spec_strings(sp, lambda s: re.sub(r"(?<!\$)\$(?!\$)\\,\s*", "$", s))
            after = json.dumps(sp, ensure_ascii=False)
            if after != before:
                thin_cleaned += 1
                changed = True

        if changed:
            save_bank(p, d)

    print(f"Summary: feat_cleaned={feat_cleaned}, bio_chem_cleaned={bc_cleaned}, thin_space_specs_cleaned={thin_cleaned}")


if __name__ == "__main__":
    fix_targeted_kcs()
    fix_remaining_phase1_residue()
    strip_boilerplate_all_banks()
    print("DONE_PHASE1_COVERAGE_FIXES")
