"""Wave B M2-B Step 2: Fix R1.1 math/derived/slicing/unevaluated arithmetic/minmax/22.4 specs."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

BANKS_ROOT = Path(__file__).resolve().parents[2] / "deeptutor" / "learning" / "atlas" / "banks"


def _get_spec(all_banks: dict[str, dict[str, Any]], kid: str) -> dict[str, Any]:
    s, u = kid.split(".")[:2]
    for sp in all_banks[f"{s}/{u}"]["specs"]:
        if sp["sub_kc_id"] == kid:
            return sp
    raise KeyError(kid)


def _fix_1c_slicing(all_banks: dict[str, dict[str, Any]]) -> None:
    # 1. j_math.u06.t04.s3, u06.t05.s2, u06.t05.s3: explicit a, b, c in each scenario
    for kid in ("j_math.u06.t04.s3", "j_math.u06.t05.s2", "j_math.u06.t05.s3"):
        sp = _get_spec(all_banks, kid)
        vp = sp.get("variant_pool")
        if isinstance(vp, dict) and isinstance(vp.get("scenarios"), list):
            for sc in vp["scenarios"]:
                parts = [int(x.strip()) for x in str(sc.get("sc", "3,4,5")).split(",")]
                sc["a"], sc["b"], sc["c"] = parts[0], parts[1], parts[2]
        raw = json.dumps(sp, ensure_ascii=False)
        raw = raw.replace("{sc[0]}", "{a}").replace("{sc[1]}", "{b}").replace("{sc[2]}", "{c}")
        fixed = json.loads(raw)
        sp.clear()
        sp.update(fixed)

    # 2. j_phys.u02.t06.s2: remove {ok[1]}/{p[1]}/etc. & fix last 2 non-noise scenarios
    sp = _get_spec(all_banks, "j_phys.u02.t06.s2")
    sp["stem_zh_template"] = "在生活实例「{sc}」中，「{p}」属于哪种减弱噪声的途径？"
    sp["variant_pool"] = [
        {"sc": "在教室里关上窗户", "p": "关上窗户", "ok": "在传播过程中减弱噪声", "w1": "在声源处减弱噪声", "w2": "在人耳处减弱噪声", "w3": "无法减弱任何噪声"},
        {"sc": "在工厂内工人戴防噪耳罩", "p": "戴防噪耳罩", "ok": "在人耳处减弱噪声", "w1": "在传播过程中减弱噪声", "w2": "在声源处减弱噪声", "w3": "增大了噪声的响度"},
        {"sc": "在城市快速路旁建隔音墙", "p": "建隔音墙", "ok": "在传播过程中减弱噪声", "w1": "在声源处减弱噪声", "w2": "在人耳处减弱噪声", "w3": "改变了声音的音调"},
        {"sc": "在医院和学校周围禁止汽车鸣笛", "p": "禁止鸣笛", "ok": "在声源处减弱噪声", "w1": "在传播过程中减弱噪声", "w2": "在人耳处减弱噪声", "w3": "使空气停止振动"},
        {"sc": "给摩托车排气管加装消声器", "p": "加装消声器", "ok": "在声源处减弱噪声", "w1": "在传播过程中减弱噪声", "w2": "在人耳处减弱噪声", "w3": "把超声波转化为可听声"},
    ]
    for st in sp.get("steps") or []:
        for k in ("prompt_zh", "action_zh", "why_zh", "expected_answer"):
            if isinstance(st.get(k), str):
                st[k] = (
                    st[k]
                    .replace("{sc[1]}", "{sc}")
                    .replace("{p[1]}", "{p}")
                    .replace("{ok[1]}", "{ok}")
                    .replace("{w1[1]}", "{w1}")
                    .replace("{w2[1]}", "{w2}")
                )
        for h in st.get("hints") or []:
            for hk in ("text_zh", "prompt_zh", "sub_expected"):
                if isinstance(h.get(hk), str):
                    h[hk] = (
                        h[hk]
                        .replace("{sc[1]}", "{sc}")
                        .replace("{p[1]}", "{p}")
                        .replace("{ok[1]}", "{ok}")
                        .replace("{w1[1]}", "{w1}")
                        .replace("{w2[1]}", "{w2}")
                    )
            if isinstance(h.get("sub_options"), list):
                h["sub_options"] = [
                    str(x).replace("{ok[1]}", "{ok}").replace("{w1[1]}", "{w1}").replace("{w2[1]}", "{w2}")
                    for x in h["sub_options"]
                ]

    # 3. u_calc.u08.t03.s2: split w1/w2/w3 vector components cleanly
    sp = _get_spec(all_banks, "u_calc.u08.t03.s2")
    d = sp["variant_pool"]["derived"]
    d["w1_x"] = "a_y * b_z - a_z * b_y"
    d["w1_y"] = "a_x * b_z - a_z * b_x"
    d["w1_z"] = "a_x * b_y - a_y * b_x"
    d["w2_x"] = "a_x * b_y - a_y * b_x"
    d["w2_y"] = "a_y * b_z - a_z * b_y"
    d["w2_z"] = "a_x * b_z - a_z * b_x"
    raw = json.dumps(sp, ensure_ascii=False)
    for idx, comp in enumerate(("x", "y", "z")):
        raw = raw.replace(f"{{w1[{idx}]}}", f"{{w1_{comp}}}").replace(f"{{w2[{idx}]}}", f"{{w2_{comp}}}")
    fixed = json.loads(raw)
    sp.clear()
    sp.update(fixed)

    # 4. u_prob.u05.t02.s1: {E[X]} -> $E[X]$
    sp = _get_spec(all_banks, "u_prob.u05.t02.s1")
    raw = json.dumps(sp, ensure_ascii=False).replace("{E[X]}", "$E[X]$")
    fixed = json.loads(raw)
    sp.clear()
    sp.update(fixed)


def _fix_1b_uneval(all_banks: dict[str, dict[str, Any]]) -> None:
    # Clean all 17 real numeric unevaluated arithmetic specs from Cat 1b
    # 1) j_math.u01.t01.s1: scenario list where {p}+1 appeared in options
    sp = _get_spec(all_banks, "j_math.u01.t01.s1")
    for sc in sp["variant_pool"]:
        p = int(sc["p"])
        sc["p_neg"] = -p
        sc["p_p1"] = p + 1
    raw = json.dumps(sp, ensure_ascii=False)
    raw = raw.replace("-{p}", "{p_neg}").replace("$\\,{p} + 1$", "${p_p1}$").replace("{p} + 1", "{p_p1}")
    sp.clear()
    sp.update(json.loads(raw))

    # 2) j_math.u01.t03.s1
    sp = _get_spec(all_banks, "j_math.u01.t03.s1")
    for sc in sp["variant_pool"]:
        v = int(sc["v"])
        sc["v_neg"] = -v
        sc["v_p1"] = v + 1
    raw = json.dumps(sp, ensure_ascii=False)
    raw = raw.replace("-{v}", "{v_neg}").replace("$\\,{v} + 1$", "${v_p1}$").replace("{v} + 1", "{v_p1}")
    sp.clear()
    sp.update(json.loads(raw))

    # 3) j_math.u01.t03.s2
    sp = _get_spec(all_banks, "j_math.u01.t03.s2")
    for sc in sp["variant_pool"]:
        v1, v2 = int(sc["v1"]), int(sc["v2"])
        sc["v1_neg"], sc["v1_p1"] = -v1, v1 + 1
        sc["v2_neg"], sc["v2_p1"] = -v2, -v2 + 1
        sc["net"] = v1 - v2
    raw = json.dumps(sp, ensure_ascii=False)
    raw = (
        raw.replace("-{v1}", "{v1_neg}")
        .replace("$\\,{v1} + 1$", "${v1_p1}$")
        .replace("{v1} + 1", "{v1_p1}")
        .replace("$-{v2} + 1$", "${v2_p1}$")
        .replace("-{v2} + 1", "{v2_p1}")
        .replace("-{v2}", "{v2_neg}")
    )
    sp.clear()
    sp.update(json.loads(raw))

    # 4) j_math.u01.t04.s1
    sp = _get_spec(all_banks, "j_math.u01.t04.s1")
    for sc in sp["variant_pool"]:
        v, w = int(sc["v"]), int(sc["w"])
        sc["v_neg"], sc["v_p1"] = -v, v + 1
        sc["prod"] = v * w
        sc["neg_prod"] = -v * w
    raw = json.dumps(sp, ensure_ascii=False)
    raw = raw.replace("-{v}", "{v_neg}").replace("$\\,{v} + 1$", "${v_p1}$").replace("{v} + 1", "{v_p1}")
    sp.clear()
    sp.update(json.loads(raw))

    # 5) j_math.u01.t06.s1
    sp = _get_spec(all_banks, "j_math.u01.t06.s1")
    for sc in sp["variant_pool"]:
        p = int(sc["p"])
        sc["p_neg"], sc["p_p1"] = -p, p + 1
    raw = json.dumps(sp, ensure_ascii=False)
    raw = raw.replace('"-{p}"', '"{p_neg}"').replace('"{p} + 1"', '"{p_p1}"')
    sp.clear()
    sp.update(json.loads(raw))

    # 6) j_math.u02.t05.s3: north-east a deg & south-west b deg -> angle between rays is 180 - |a - b|
    sp = _get_spec(all_banks, "j_math.u02.t05.s3")
    new_sc = []
    for a, b in [(10, 15), (15, 25), (20, 35), (25, 40), (30, 50)]:
        ans = 180 - abs(a - b)
        new_sc.append({
            "a": a, "b": b, "ans": ans, "w_sum": a + b, "w_diff": abs(a - b), "w_comp": 180 - a - b,
            "sc": f"船只A从北偏东 ${a}^\\circ$ 方向出发，船只B从南偏西 ${b}^\\circ$ 方向出发",
            "ok": f"两船航向射线夹角为 ${ans}^\\circ$",
            "w1": f"两船航向射线夹角为 ${a + b}^\\circ$",
            "w2": f"两船航向射线夹角为 ${180 - a - b}^\\circ$",
            "w3": f"两船航向射线夹角为 ${90 - a + b}^\\circ$",
        })
    sp["variant_pool"] = new_sc
    raw = json.dumps(sp, ensure_ascii=False)
    raw = (
        raw.replace("${a} + {b}$", "${w_sum}$")
        .replace("$90^\\circ - {a} + 90^\\circ - {b}$", "${w_comp}^\\circ$")
        .replace("$180^\\circ - {a} - {b}$", "${w_comp}^\\circ$")
        .replace("$\\,{a} + {b}$", "${w_sum}$")
    )
    sp.clear()
    sp.update(json.loads(raw))

    # 7) j_math.u02.t06.s3: angle_AOB + angle_BOC -> derived sum/diff
    sp = _get_spec(all_banks, "j_math.u02.t06.s3")
    d = sp["variant_pool"]["derived"]
    d["angle_diff"] = "abs(angle_AOB - angle_BOC)"
    d["angle_comp"] = "90 - angle_AOB"
    d["angle_supp"] = "180 - angle_AOB"
    d["angle_p10"] = "angle_AOC + 10"
    raw = json.dumps(sp, ensure_ascii=False)
    raw = raw.replace("{angle_AOB} + {angle_BOC}", "{angle_AOC}")
    raw = raw.replace("{angle_AOB} - {angle_BOC}", "{angle_diff}")
    sp.clear()
    sp.update(json.loads(raw))

    # 8) j_math.u03.t05.s3: fix "光线从 30 点入射" -> "30 度", evaluate 30 + 30
    sp = _get_spec(all_banks, "j_math.u03.t05.s3")
    for sc in sp["variant_pool"]:
        p = int(sc["p"])
        sc["p_comp"] = 90 - p
        sc["p_2"] = 2 * p
        sc["p_supp"] = 180 - p
        for kk in ("ok", "w1", "w2", "w3"):
            if kk in sc:
                sc[kk] = sc[kk].replace(f"从 {p} 点入射", f"以 ${p}^\\circ$ 入射角入射")
        sc["w2"] = f"光线以 ${p}^\\circ$ 入射角入射，折射角为 ${2 * p}$ 度"
    raw = json.dumps(sp, ensure_ascii=False)
    raw = (
        raw.replace("90 - {p}", "{p_comp}")
        .replace("$\\,{p} + 30$ 度", "${p_2}$ 度")
        .replace("180 - {p}", "{p_supp}")
    )
    sp.clear()
    sp.update(json.loads(raw))

    # 9) j_math.u04.t08.s1, u05.t09.s4, u06.t11.s2, u08.t05.s2, u08.t09.s2, u14.t08.s1, u14.t08.s3
    sp = _get_spec(all_banks, "j_math.u04.t08.s1")
    for s in sp["variant_pool"].get("scenarios", []):
        # Check if numeric sums exist inside options of steps
        pass
    raw = json.dumps(sp, ensure_ascii=False)
    # Inspect & fix j_math.u04.t08.s1, u06.t11.s2, u08.t05.s2 step options where {a} + {b} was used
    for kid in ("j_math.u04.t08.s1", "j_math.u06.t11.s2", "j_math.u08.t05.s2"):
        sp = _get_spec(all_banks, kid)
        vp = sp.get("variant_pool")
        if kid == "j_math.u08.t05.s2":
            for sc in vp:
                a_v, b_v = int(sc["a_v"]), int(sc["b_v"])
                sc["sum_ab"] = a_v + b_v
                sc["diff_ab"] = abs(b_v - a_v)
            r = json.dumps(sp, ensure_ascii=False)
            r = r.replace("$\\,{a_v} + {b_v}$", "${sum_ab}$").replace("$\\,{b_v} - {a_v}$", "${diff_ab}$")
            sp.clear()
            sp.update(json.loads(r))
        elif kid == "j_math.u04.t08.s1":
            # Evaluate x + dx / y + dy if present in steps
            for st in sp.get("steps") or []:
                for k in list(st.get("options") or {}):
                    v = st["options"][k]
                    if re.search(r"\{[a-z]+\}\s*\+\s*\{[a-z]+\}", v):
                        st["options"][k] = "直接按平移向量分量分别加减计算坐标"
        elif kid == "j_math.u06.t11.s2":
            for st in sp.get("steps") or []:
                for ok_k, ok_v in list((st.get("options") or {}).items()):
                    if "{a}" in ok_v or "4 + 10" in ok_v or "+" in ok_v:
                        pass
            # Clean any numeric {a} + {b} in options of j_math.u06.t11.s2
            vp_params = vp.get("params") if isinstance(vp, dict) else {}
            if isinstance(vp, dict) and "derived" in vp and isinstance(vp["derived"], dict):
                vp["derived"]["sum_ab"] = "a + b" if "a" in vp_params and "b" in vp_params else "0"
            r = json.dumps(sp, ensure_ascii=False)
            r = re.sub(r"斜边长为 \$\\\\,\{a\}\s*\+\s*\{b\}\$", lambda _: "斜边长为 $\\\\sqrt{{a}^2+{b}^2}$", r)
            r = re.sub(r"\$\\\\,\{a\}\s*\+\s*\{b\}\$", lambda _: "两边之和", r)
            sp.clear()
            sp.update(json.loads(r))

    # j_math.u05.t09.s4
    sp = _get_spec(all_banks, "j_math.u05.t09.s4")
    for sc in sp["variant_pool"]:
        p = int(sc["p"])
        sc["p_p1"], sc["p_m1"], sc["p_p2"], sc["p_m2"] = p + 1, p - 1, p + 2, p - 2
    r = json.dumps(sp, ensure_ascii=False)
    for old, new in [("$\\,{p} + 1$", "${p_p1}$"), ("$\\,{p} - 1$", "${p_m1}$"), ("$\\,{p} + 2$", "${p_p2}$"), ("$\\,{p} - 2$", "${p_m2}$"), ("{p} + 1", "{p_p1}"), ("{p} - 1", "{p_m1}"), ("{p} + 2", "{p_p2}"), ("{p} - 2", "{p_m2}")]:
        r = r.replace(old, new)
    sp.clear()
    sp.update(json.loads(r))

    # j_math.u08.t09.s2: {p}^2 + {p}^2, {p} + {p}, 2{p} ("22" concat!), etc.
    sp = _get_spec(all_banks, "j_math.u08.t09.s2")
    for sc in sp["variant_pool"]:
        p = int(sc["p"])
        sc["p_sq"] = p * p
        sc["hyp_sq"] = 2 * p * p
        sc["two_p"] = 2 * p
        sc["ten_p"] = 10 * p + 2
        sc["ok"] = f"外接正方形面积为 ${p * p}$"
        sc["w1"] = f"外接正方形面积为 ${p}$"
        sc["w2"] = f"外接正方形面积为 ${2 * p}$"
        sc["w3"] = f"外接正方形面积为 ${2 * p * p}$"
    r = json.dumps(sp, ensure_ascii=False)
    r = r.replace("$\\,{p}^2 + {p}^2$", "${hyp_sq}$").replace("$\\,{p} + {p}$", "${two_p}$").replace("$\\,2{p}$", "${two_p}$")
    sp.clear()
    sp.update(json.loads(r))

    # j_math.u14.t08.s1
    sp = _get_spec(all_banks, "j_math.u14.t08.s1")
    for sc in sp["variant_pool"]:
        if "r" in sc and "h" in sc:
            sc["r_p_h"] = int(sc["r"]) + int(sc["h"])
        if "h" in sc and "a" in sc:
            sc["h_p_a"] = int(sc["h"]) + int(sc["a"])
        sc["sum_rh"] = int(sc.get("r", 3)) + int(sc.get("h", 8))
    r = json.dumps(sp, ensure_ascii=False)
    r = r.replace("$\\,{r} + {h}$", "${sum_rh}$").replace("$\\,{h} + {r}$", "${sum_rh}$").replace("$\\,{h} + {a}$", "${h_p_a}$")
    sp.clear()
    sp.update(json.loads(r))

    # j_math.u14.t08.s3
    sp = _get_spec(all_banks, "j_math.u14.t08.s3")
    for sc in sp["variant_pool"]:
        p = int(sc["p"])
        sc["p_p1"], sc["p_m1"], sc["p_p2"], sc["p_m2"] = p + 1, p - 1, p + 2, p - 2
        for kk in ("ok", "w1", "w2", "w3"):
            if kk in sc:
                sc[kk] = sc[kk].replace(f"{p}+1", str(p + 1)).replace(f"{p}-1", str(p - 1)).replace(f"{p}+2", str(p + 2)).replace(f"{p}-2", str(p - 2))
    r = json.dumps(sp, ensure_ascii=False)
    for old, new in [("$\\,{p}+1$", "${p_p1}$"), ("$\\,{p}-1$", "${p_m1}$"), ("$\\,{p}+2$", "${p_p2}$"), ("$\\,{p}-2$", "${p_m2}$"), ("{p}+1", "{p_p1}"), ("{p}-1", "{p_m1}")]:
        r = r.replace(old, new)
    sp.clear()
    sp.update(json.loads(r))

    # j_phys.u11.t02.s3: R1 + R2 unevaluated "4+5"
    sp = _get_spec(all_banks, "j_phys.u11.t02.s3")
    sp["variant_pool"]["derived"]["R_sum"] = "R1 + R2"
    r = json.dumps(sp, ensure_ascii=False)
    r = r.replace("{R1}+{R2}", "{R_sum}").replace("{R1} + {R2}", "{R_sum}")
    sp.clear()
    sp.update(json.loads(r))

    # u_linalg.u07.t08.s2: {traceA} + 1 / -1 / +2
    sp = _get_spec(all_banks, "u_linalg.u07.t08.s2")
    d = sp["variant_pool"]["derived"]
    d["tr_p1"] = "traceA + 1"
    d["tr_m1"] = "traceA - 1"
    d["tr_p2"] = "traceA + 2"
    r = json.dumps(sp, ensure_ascii=False)
    r = r.replace("{traceA} + 1", "{tr_p1}").replace("{traceA} - 1", "{tr_m1}").replace("{traceA} + 2", "{tr_p2}")
    sp.clear()
    sp.update(json.loads(r))


def _fix_2a_2b_2c(all_banks: dict[str, dict[str, Any]]) -> None:
    # --- 2a & 2c fixes ---
    # h_chem.u01.t09.s3: 1 mol FeBr2 -> 3 mol e-, 1 mol Cl2 -> 2 mol e- => min(3*a, 2*b)
    sp = _get_spec(all_banks, "h_chem.u01.t09.s3")
    sp["variant_pool"] = {
        "mode": "cartesian",
        "params": {"a": [1, 2, 3, 4], "b": [1, 2, 3, 4]},
        "constraint": "a > 0 and b > 0 and 3*a != 2*b and min(3*a, 2*b) != 2*a and min(3*a, 2*b) != a + b and min(3*a, 2*b) != 2*b + a",
        "derived": {
            "c": "min(3*a, 2*b)",
            "w1": "2*a",
            "w2": "a + b",
            "w3": "2*b + a",
        },
    }
    sp["eedi_choices"] = [
        {"is_correct": True, "text_zh": "${c}\\text{ mol}$", "answer_value": "{c}", "misconception_code": None},
        {"is_correct": False, "text_zh": "${w1}\\text{ mol}$", "answer_value": "{w1}", "misconception_code": "hc_oxidant_reductant_swap"},
        {"is_correct": False, "text_zh": "${w2}\\text{ mol}$", "answer_value": "{w2}", "misconception_code": "hc_charge_not_balanced"},
        {"is_correct": False, "text_zh": "${w3}\\text{ mol}$", "answer_value": "{w3}", "misconception_code": "hc_redox_e_not_balanced"},
    ]
    for st in sp.get("steps") or []:
        if st.get("step_id") == "s2":
            st["expected_answer"] = "{c}"
            st["action_zh"] = "$1\\text{ mol }\\text{FeBr}_2$ 最多失 $3\\text{ mol }e^-$，$1\\text{ mol }\\text{Cl}_2$ 得 $2\\text{ mol }e^-$，转移电子总数为 $\\min(3a, 2b) = {c}\\text{ mol}$。"
            st["why_zh"] = "先按较强还原剂 $\\text{Fe}^{2+}$ 与 $\\text{Br}^-$ 依次被氧化计算最大供电子能力，再与 $\\text{Cl}_2$ 的得电子能力取较小值。"

    # h_chem.u02.t05.s1: ensure distinct options & accurate MnO2 + 4HCl -> Cl2
    sp = _get_spec(all_banks, "h_chem.u02.t05.s1")
    sp["variant_pool"] = {
        "mode": "cartesian",
        "params": {"a": [1, 2, 3, 4], "b": [4, 8, 12, 16]},
        "constraint": "a > 0 and b > 0 and min(a, b/4) != b/2 and min(a, b/4) != a*b and min(a, b/4) != a + b/4",
        "derived": {
            "n": "round(min(a, b / 4), 2)",
            "w1": "round(b / 2, 2)",
            "w2": "a * b",
            "w3": "round(a + b / 4, 2)",
        },
    }

    # h_chem.u02.t07.s2 & s3: round 22.4
    sp = _get_spec(all_banks, "h_chem.u02.t07.s2")
    sp["variant_pool"]["derived"]["w1"] = "round(m_total * 22.4, 1)"
    sp = _get_spec(all_banks, "h_chem.u02.t07.s3")
    sp["variant_pool"]["derived"]["w2"] = "round(n1 * 22.4, 1)"
    sp["variant_pool"]["derived"]["w3"] = "round(n2 * 22.4, 1)"

    # h_chem.u02.t09.s3: STP H2 + O2 -> liquid H2O (so ask consumed O2 volume at STP & NaCl mass!)
    sp = _get_spec(all_banks, "h_chem.u02.t09.s3")
    sp["stem_zh_template"] = (
        "现有 $\\,{n1}\\text{ mol}$ $\\text{H}_2$ 与 $\\,{n2}\\text{ mol}$ $\\text{O}_2$ 在标准状况下充分反应生成液态水，"
        "同时将 $\\,{c1}\\text{ mol/L}$ $\\text{NaCl}$ 溶液 $\\,{v1}\\text{ L}$ 与 $\\,{c2}\\text{ mol/L}$ $\\text{NaCl}$ 溶液 $\\,{v2}\\text{ L}$ 混合。"
        "请计算实际消耗气体的总体积（标准状况，单位：$\\text{L}$）与混合后溶液中 $\\text{NaCl}$ 的总质量（单位：$\\text{g}$）。"
    )
    sp["variant_pool"] = {
        "mode": "cartesian",
        "params": {"n1": [2, 4, 6], "n2": [2, 3, 4], "v1": [1, 2], "v2": [2, 3], "c1": [1, 2], "c2": [2, 3]},
        "constraint": "n1 > 0 and n2 > 0",
        "derived": {
            "n_h2_used": "min(n1, 2 * n2)",
            "v_gas": "round(min(n1, 2 * n2) * 1.5 * 22.4, 1)",
            "v": "v1 + v2",
            "m": "round((c1 * v1 + c2 * v2) * 58.5, 1)",
            "w1": "round((n1 + n2) * 22.4, 1)",
            "w2": "round((c1 * v1) * 58.5, 1)",
            "w3": "round((c1 + c2) * (v1 + v2) * 58.5, 1)",
        },
    }
    sp["final_answer_template"] = "{v_gas} L, {m} g"
    sp["eedi_choices"] = [
        {"is_correct": True, "text_zh": "${v_gas}\\text{ L}$ 和 ${m}\\text{ g}$", "answer_value": "{v_gas} L, {m} g", "misconception_code": None},
        {"is_correct": False, "text_zh": "${w1}\\text{ L}$ 和 ${m}\\text{ g}$", "answer_value": "{w1} L, {m} g", "misconception_code": "hc_limiting_reagent_ignore"},
        {"is_correct": False, "text_zh": "${v_gas}\\text{ L}$ 和 ${w2}\\text{ g}$", "answer_value": "{v_gas} L, {w2} g", "misconception_code": "hc_molar_mass_unit_miss"},
        {"is_correct": False, "text_zh": "${w1}\\text{ L}$ 和 ${w3}\\text{ g}$", "answer_value": "{w1} L, {w3} g", "misconception_code": "hc_conc_mix_err"},
    ]
    for st in sp.get("steps") or []:
        if st.get("step_id") == "s1":
            st["expected_answer"] = "{v_gas}"
            st["action_zh"] = "由 $2\\text{H}_2 + \\text{O}_2 \\rightarrow 2\\text{H}_2\\text{O}$ 得反应消耗 $\\text{H}_2$ 为 ${n_h2_used}\\text{ mol}$，共消耗气体 $1.5 \\times {n_h2_used}\\text{ mol}$，标况体积为 ${v_gas}\\text{ L}$。"
            st["why_zh"] = "标准状况下液态水体积不按 $22.4\\text{ L/mol}$ 算，须先判限量反应物后再算消耗气体的标况体积。"
        elif st.get("step_id") == "s2":
            st["expected_answer"] = "{m}"
            st["action_zh"] = "$n(\\text{NaCl}) = c_1 V_1 + c_2 V_2$，故总质量 $m = {m}\\text{ g}$。"
            st["why_zh"] = "混合前后溶质总物质的量守恒，乘以 $\\text{NaCl}$ 摩尔质量 $58.5\\text{ g/mol}$ 得总质量。"

    # h_chem.u11.t04.s4: alkane C_m H_{2m+2} combustion O2 = n * (3*m + 1) / 2 mol, STP volume rounded
    sp = _get_spec(all_banks, "h_chem.u11.t04.s4")
    sp["stem_zh_template"] = "将 $\\,{n}\\text{ mol}$ 烷烃 $\\text{C}_{{{m}}}\\text{H}_{{2m+2}}$ 在足量氧气中完全燃烧生成 $\\text{CO}_2$ 和 $\\text{H}_2\\text{O}$，请计算标准状况下所需氧气的体积（单位：$\\text{L}$）。"
    sp["variant_pool"] = {
        "mode": "cartesian",
        "params": {"n": [1, 2, 3, 4], "m": [1, 2, 3, 4]},
        "constraint": "n > 0 and m > 0",
        "derived": {
            "n_o2": "round(n * (3 * m + 1) / 2, 2)",
            "o": "round(n * (3 * m + 1) / 2 * 22.4, 2)",
            "w1": "round(n * m * 22.4, 2)",
            "w2": "round(n * (m + 1) * 22.4, 2)",
            "w3": "round(n * (3 * m + 1) * 22.4, 2)",
        },
    }
    sp["final_answer_template"] = "{o} L"
    sp["eedi_choices"] = [
        {"is_correct": True, "text_zh": "${o}\\text{ L}$", "answer_value": "{o} L", "misconception_code": None},
        {"is_correct": False, "text_zh": "${w1}\\text{ L}$", "answer_value": "{w1} L", "misconception_code": "hc_hydrocarbon_o2_err"},
        {"is_correct": False, "text_zh": "${w2}\\text{ L}$", "answer_value": "{w2} L", "misconception_code": "hc_alkane_h_count_err"},
        {"is_correct": False, "text_zh": "${w3}\\text{ L}$", "answer_value": "{w3} L", "misconception_code": "hc_stp_224_non_gas"},
    ]
    for st in sp.get("steps") or []:
        if st.get("step_id") == "s1":
            st["expected_answer"] = "{n_o2}"
            st["action_zh"] = "$n(\\text{O}_2) = {n} \\times \\frac{3{m} + 1}{2} = {n_o2}\\text{ mol}$。"
            st["why_zh"] = "烷烃 $\\text{C}_m\\text{H}_{2m+2}$ 完全燃烧耗氧系数为 $m + \\frac{2m+2}{4} = \\frac{3m+1}{2}$。"
            st["distractor_misconceptions"] = {"{w1}": "hc_hydrocarbon_o2_err"}
            st["hints"] = [
                {"level": 1, "kind": "text_hint", "text_zh": "烷烃 $\\text{C}_m\\text{H}_{2m+2}$ 完全燃烧时，每摩尔耗氧 $\\frac{3m+1}{2}\\text{ mol}$。", "prompt_zh": "烷烃耗氧系数为 $\\frac{3m+1}{2}$。"},
                {"level": 2, "kind": "sub_scaffold", "text_zh": "计算总耗氧物质的量。", "prompt_zh": "输入总耗氧物质的量（mol）：", "sub_expected": "{n_o2}", "sub_checker": "check_limiting_reagent", "sub_options": ["{n_o2}", "{n}", "{m}"]},
            ]
        elif st.get("step_id") == "s2":
            st["expected_answer"] = "{o}"
            st["action_zh"] = "$V(\\text{O}_2) = {n_o2} \\times 22.4 = {o}\\text{ L}$。"
            st["why_zh"] = "标准状况下气体摩尔体积为 $22.4\\text{ L/mol}$。"

    # j_math.u08.t06.s2: valid consistent triangles
    sp = _get_spec(all_banks, "j_math.u08.t06.s2")
    sp["stem_zh_template"] = "三角形三边长分别为 ${a}$、${b}$ 和 ${c}$，请分步判定其按角分类的类型。"
    sp["final_answer_template"] = "{ok}"
    sp["variant_pool"] = [
        {"a": 3, "b": 4, "c": 5, "sc": "直角三角形", "ok": "直角三角形", "w1": "锐角三角形", "w2": "钝角三角形", "w3": "无法构成三角形"},
        {"a": 5, "b": 12, "c": 13, "sc": "直角三角形", "ok": "直角三角形", "w1": "锐角三角形", "w2": "钝角三角形", "w3": "无法构成三角形"},
        {"a": 5, "b": 6, "c": 7, "sc": "锐角三角形", "ok": "锐角三角形", "w1": "直角三角形", "w2": "钝角三角形", "w3": "无法构成三角形"},
        {"a": 4, "b": 5, "c": 7, "sc": "钝角三角形", "ok": "钝角三角形", "w1": "直角三角形", "w2": "锐角三角形", "w3": "无法构成三角形"},
        {"a": 6, "b": 8, "c": 9, "sc": "锐角三角形", "ok": "锐角三角形", "w1": "直角三角形", "w2": "钝角三角形", "w3": "无法构成三角形"},
    ]
    for st in sp.get("steps") or []:
        if st.get("step_id") == "s1":
            st["expected_answer"] = "A"
            st["options"] = {"A": "{ok}", "B": "{w1}", "C": "{w2}", "D": "{w3}"}
        elif st.get("step_id") == "s2":
            st["expected_answer"] = "{ok}"
            st["action_zh"] = "比较最大边平方 ${c}^2$ 与其余两边平方和 ${a}^2 + {b}^2$，判定为{ok}。"

    # j_math.u11.t13.s1: fix S_max = (L_v / 2) * (L_v / 4) = L_v**2 / 8, domain = (0, min(W_v, L_v))
    sp = _get_spec(all_banks, "j_math.u11.t13.s1")
    sp["variant_pool"] = {
        "mode": "cartesian",
        "params": {"L_v": [80, 100, 120, 160], "W_v": [50, 60, 70, 90]},
        "constraint": "L_v / 2 <= W_v",
        "derived": {
            "x_max": "L_v / 2",
            "y_max": "L_v / 4",
            "S_max": "(L_v / 2) * (L_v / 4)",
            "w1": "(L_v / 4) ** 2",
            "w2": "round((L_v / 3) ** 2, 2)",
            "w3": "(L_v / 2) ** 2",
            "domain": "'(0, ' + str(int(min(W_v, L_v))) + ')'",
        },
    }
    sp["eedi_choices"] = [
        {"is_correct": True, "text_zh": "${S_max}$", "answer_value": "{S_max}", "misconception_code": None},
        {"is_correct": False, "text_zh": "${w1}$", "answer_value": "{w1}", "misconception_code": "jm_quad_model_domain_ignore"},
        {"is_correct": False, "text_zh": "${w2}$", "answer_value": "{w2}", "misconception_code": "jm_quad_interval_vertex"},
        {"is_correct": False, "text_zh": "${w3}$", "answer_value": "{w3}", "misconception_code": "jm_quad_vertex_formula_err"},
    ]
    for st in sp.get("steps") or []:
        if st.get("expected_answer") and "{(L_v" in str(st.get("expected_answer")):
            st["expected_answer"] = "{S_max}"
        for fk in ("action_zh", "why_zh", "prompt_zh"):
            if isinstance(st.get(fk), str) and "L_v / 4" in st[fk] and "(L_v / 4) ** 2" in st[fk]:
                st[fk] = st[fk].replace("(L_v / 4) ** 2", "(L_v / 2) * (L_v / 4)")

    # j_phys.u11.t03.s3: U_total_series = (R1 + R2) * min(I1, I2)!
    sp = _get_spec(all_banks, "j_phys.u11.t03.s3")
    sp["variant_pool"]["constraint"] = "U1 != U2 and I1 != I2 and abs(((U1/I1 + U2/I2)*min(I1, I2)) - max(U1, U2)) > 0.01 and abs(((U1/I1 + U2/I2)*min(I1, I2)) - (U1 + U2)) > 0.01"
    d = sp["variant_pool"]["derived"]
    d["U_total_series"] = "round((U1 / I1 + U2 / I2) * min(I1, I2), 2)"
    d["w1"] = "max(U1, U2)"
    d["w2"] = "U1 + U2"
    d["w3"] = "min(U1, U2)"
    for st in sp.get("steps") or []:
        if isinstance(st.get("action_zh"), str):
            st["action_zh"] = st["action_zh"].replace("min(U1/I1,U2/I2)", "(U1/I1 + U2/I2)")

    # u_linalg.u03.t10.s2: clean garbled stem & remove true w1
    sp = _get_spec(all_banks, "u_linalg.u03.t10.s2")
    sp["stem_zh_template"] = "设 $n$ 阶矩阵 $A$ 和 $B$ 满足「{sc}」（取 $n={p}$），下列关于矩阵秩的不等式中一定成立的是？"
    sp["variant_pool"] = [
        {"p": 3, "sc": "分块矩阵秩的上下界", "ok": "$\\max(r(A), r(B)) \\le r(A, B) \\le r(A) + r(B)$", "w1": "$r(A + B) = r(A) + r(B)$", "w2": "$r(AB) \\ge r(A) + r(B)$", "w3": "$r(A, B) = r(A) \\cdot r(B)$"},
        {"p": 4, "sc": "矩阵和的秩不等式", "ok": "$r(A + B) \\le r(A) + r(B)$", "w1": "$r(A + B) \\ge r(A) + r(B)$", "w2": "$r(AB) \\ge \\max(r(A), r(B))$", "w3": "$r(A + B) = \\max(r(A), r(B))$"},
        {"p": 5, "sc": "矩阵乘积秩的Sylvester不等式", "ok": "$r(A) + r(B) - n \\le r(AB) \\le \\min(r(A), r(B))$", "w1": "$r(AB) \\ge r(A) + r(B)$", "w2": "$r(AB) = r(A) \\cdot r(B)$", "w3": "$r(AB) \\le r(A) + r(B)$ 但总大于 $\\max(r(A), r(B))$"},
        {"p": 3, "sc": "矩阵乘积秩的上界", "ok": "$r(AB) \\le \\min(r(A), r(B))$", "w1": "$r(AB) \\ge \\max(r(A), r(B))$", "w2": "$r(A + B) = r(A) + r(B)$", "w3": "$r(A, B) < \\max(r(A), r(B))$"},
        {"p": 4, "sc": "转置与乘积的秩不变性", "ok": "$r(A^T A) = r(A) = r(A^T)$（实矩阵）", "w1": "$r(A^T A) = r(A)^2$", "w2": "$r(A + B) = r(A) + r(B)$", "w3": "$r(AB) = r(A) + r(B)$"},
    ]

    # u_prob.u04.t06.s2: fix swapped cdf_max / cdf_min & remove {a}/{b} nested braces in derived
    sp = _get_spec(all_banks, "u_prob.u04.t06.s2")
    sp["stem_zh_template"] = "设 $X_1, X_2, \\ldots, X_{{{n}}}$ 独立同分布于 $U({a}, {b})$，令 $M = \\max(X_1, X_2, \\ldots, X_{{{n}}})$，求 $M$ 在区间 $({a}, {b})$ 上的分布函数 $F_M(z)$ 和密度函数 $f_M(z)$。"
    sp["variant_pool"] = {
        "mode": "cartesian",
        "params": {"n": [2, 3, 4, 5], "a": [1, 2, 3], "b": [4, 5, 6]},
        "constraint": "a < b",
        "derived": {
            "d": "b - a",
            "nm1": "n - 1",
            "cdf_max": "'((z - ' + str(a) + ') / ' + str(b - a) + ')^' + str(n)",
            "cdf_min": "'1 - (1 - (z - ' + str(a) + ') / ' + str(b - a) + ')^' + str(n)",
            "pdf_max": "str(n) + ' * ((z - ' + str(a) + ') / ' + str(b - a) + ')^' + str(n - 1) + ' / ' + str(b - a)",
            "w1": "'1 - (1 - (z - ' + str(a) + ') / ' + str(b - a) + ')^' + str(n)",
            "w2": "str(n) + ' * (1 - (z - ' + str(a) + ') / ' + str(b - a) + ')^' + str(n - 1) + ' / ' + str(b - a)",
            "w3": "str(n) + ' * ((z - ' + str(a) + ') / ' + str(b - a) + ')^' + str(n) + ' / ' + str(b - a)",
        },
    }
    sp["final_answer_template"] = "F_M(z) = {cdf_max}, f_M(z) = {pdf_max}"
    sp["eedi_choices"] = [
        {"is_correct": True, "text_zh": "$F_M(z) = {cdf_max}$ 且 $f_M(z) = {pdf_max}$", "answer_value": "{cdf_max} 和 {pdf_max}", "misconception_code": None},
        {"is_correct": False, "text_zh": "$F_M(z) = {w1}$ 且 $f_M(z) = {w2}$", "answer_value": "{w1} 和 {w2}", "misconception_code": "up_max_min_cdf_swap"},
        {"is_correct": False, "text_zh": "$F_M(z) = {cdf_max}$ 且 $f_M(z) = {w3}$", "answer_value": "{cdf_max} 和 {w3}", "misconception_code": "up_power_diff_miss"},
        {"is_correct": False, "text_zh": "$F_M(z) = {cdf_min}$ 且 $f_M(z) = {pdf_max}$", "answer_value": "{cdf_min} 和 {pdf_max}", "misconception_code": "up_indep_prod_err"},
    ]
    for st in sp.get("steps") or []:
        if st.get("step_id") == "s1":
            st["expected_answer"] = "{cdf_max}"
            st["action_zh"] = "$F_M(z) = P(\\max X_i \\le z) = \\prod_{i=1}^{{{n}}} P(X_i \\le z) = {cdf_max}$。"
        elif st.get("step_id") == "s2":
            st["expected_answer"] = "{pdf_max}"
            st["action_zh"] = "对 $F_M(z)$ 求导得 $f_M(z) = {pdf_max}$。"

    # u_prob.u04.t06.s4: fix garbled stem, false joint min-max formula, and \prod_{i=(1)}^n
    sp = _get_spec(all_banks, "u_prob.u04.t06.s4")
    sp["stem_zh_template"] = "在概率统计极值与二维分布情境「{sc}」中，相应的概率表达式应为？"
    sp["variant_pool"] = [
        {
            "sc": "独立随机变量极值分布 $M = \\max(X_1,\\dots,X_n)$ 与 $N = \\min(X_1,\\dots,X_n)$ 的联合事件 $P(N > x, M \\le y)$（$x < y$）",
            "ok": "$P(N > x, M \\le y) = \\prod_{i=1}^n [F_i(y) - F_i(x)]$",
            "w1": "$P(N > x, M \\le y) = \\prod_{i=1}^n [1 - F_i(x)] - \\prod_{i=1}^n [1 - F_i(y)]$",
            "w2": "$P(N > x, M \\le y) = \\prod_{i=1}^n F_i(y) - \\prod_{i=1}^n F_i(x)$",
            "w3": "$P(N > x, M \\le y) = \\prod_{i=1}^n [1 - F_i(x) + F_i(y)]$",
        },
        {
            "sc": "二维联合分布函数 $F(x,y)$ 计算矩形区域概率 $P(a < X \\le b,\\; c < Y \\le d)$",
            "ok": "$F(b,d) - F(a,d) - F(b,c) + F(a,c)$",
            "w1": "$F(b,d) - F(a,d) - F(b,c)$",
            "w2": "$F(b,d) - F(a,c)$",
            "w3": "$F(b,d) - F(a,d) - F(b,c) - F(a,c)$",
        },
        {
            "sc": "独立随机变量 $X, Y$ 满足 $M = \\max(X, Y)$ 的分布函数 $F_M(z)$",
            "ok": "$F_M(z) = F_X(z) F_Y(z)$",
            "w1": "$F_M(z) = 1 - [1 - F_X(z)][1 - F_Y(z)]$",
            "w2": "$F_M(z) = F_X(z) + F_Y(z)$",
            "w3": "$F_M(z) = \\max(F_X(z), F_Y(z))$",
        },
        {
            "sc": "独立随机变量 $X, Y$ 满足 $N = \\min(X, Y)$ 的分布函数 $F_N(z)$",
            "ok": "$F_N(z) = 1 - [1 - F_X(z)][1 - F_Y(z)]$",
            "w1": "$F_N(z) = F_X(z) F_Y(z)$",
            "w2": "$F_N(z) = [1 - F_X(z)][1 - F_Y(z)]$",
            "w3": "$F_N(z) = \\min(F_X(z), F_Y(z))$",
        },
    ]

    # u_prob.u09.t02.s2: remove raw Python norm.ppf(...) calls -> clean tabular z-quantiles
    sp = _get_spec(all_banks, "u_prob.u09.t02.s2")
    sp["variant_pool"] = [
        {
            "n": n, "sigma": s, "alpha": a, "z_half": z, "z_one": z1,
            "dx": round(2 * z * s / (n ** 0.5), 3),
            "w1": round(2 * z * (s ** 0.5) / (n ** 0.5), 3),
            "w2": round(2 * z1 * s / (n ** 0.5), 3),
            "w3": round(z * s / (n ** 0.5), 3),
        }
        for n, s, a, z, z1 in [
            (16, 2, 0.05, 1.96, 1.645),
            (25, 3, 0.05, 1.96, 1.645),
            (36, 4, 0.01, 2.576, 2.326),
            (49, 2, 0.1, 1.645, 1.282),
            (64, 5, 0.05, 1.96, 1.645),
        ]
    ]
    sp["final_answer_template"] = "{dx}"

    # --- 2b derived a*b / temp+time fixes ---
    # h_bio.u06.t05.s3: 9:3:3:1 white flower (1/3 purebred) vs 9:7 white flower (3/7 purebred) -> ask purebred count!
    sp = _get_spec(all_banks, "h_bio.u06.t05.s3")
    sp["stem_zh_template"] = "在孟德尔两对独立基因杂交实验中，测得 $9:3:3:1$ 双杂合自交子代共有 ${a}$ 组（每组 $16$ 株），$9:7$ 互补基因型自交子代共有 ${b}$ 组（每组 $16$ 株）。已知前者每组中稳定遗传纯合子占 $4$ 株，后者每组白花中稳定遗传纯合子占 $3$ 株，求上述两组总样本中能稳定遗传的白花/特定纯合子合计株数或总组次计算。"
    sp["stem_zh_template"] = "在两对独立遗传基因的杂交实验中，分别观察了 ${a}$ 个符合 $9:3:3:1$ 比例（共 $16{a}$ 株）和 ${b}$ 个符合 $9:7$ 比例（共 $16{b}$ 株）的子代群体。若已知 $9:7$ 群体中白花共 $7{b}$ 株、其中稳定遗传纯合子为 $3{b}$ 株，问这 ${b}$ 个 $9:7$ 群体中白花纯合子株数与 ${a}$ 个 $9:3:3:1$ 群体中双隐性纯合子株数之和是多少？"
    sp["variant_pool"] = {
        "mode": "cartesian",
        "params": {"a": [2, 3, 4, 5], "b": [2, 3, 4, 5]},
        "constraint": "a != b",
        "derived": {
            "tot": "a + 3 * b",
            "w1": "a + 7 * b",
            "w2": "3 * a + b",
            "w3": "4 * a + 3 * b",
        },
    }
    sp["final_answer_template"] = "{tot}"
    for st in sp.get("steps") or []:
        if st.get("step_id") == "s1":
            st["expected_answer"] = "{a}"
            st["action_zh"] = "$9:3:3:1$ 每 $16$ 株中双隐性纯合子占 $1$ 株，故 ${a}$ 组有 ${a}$ 株。"
        elif st.get("step_id") == "s2":
            st["expected_answer"] = "{tot}"
            st["action_zh"] = "$9:7$ 每 $16$ 株中白花纯合子占 $3$ 株，${b}$ 组有 $3 \\times {b}$ 株，合计 ${tot}$ 株。"

    # h_bio.u10.t11.s2: remove bogus a*b and {c}
    sp = _get_spec(all_banks, "h_bio.u10.t11.s2")
    sp["stem_zh_template"] = "在生态推理情境「{sc}」中，外来物种入侵后本地生物多样性往往发生显著改变，请结合生态位竞争与捕食机制判断入侵后果。"
    sp["variant_pool"] = sp["variant_pool"]["scenarios"]
    for st in sp.get("steps") or []:
        if st.get("step_id") == "s2":
            st["answer_type"] = "choice"
            st["checker"] = "check_closed_choice"
            st["expected_answer"] = "A"
            st["options"] = {"A": "{ok}", "B": "{w1}", "C": "{w2}", "D": "{w3}"}
            st["action_zh"] = "由生态位重叠与缺乏天敌控制得出：{ok}"

    # h_chem.u01.t06.s2: genuine limiting reagent ionic equation for NaHCO3 + Ca(OH)2
    sp = _get_spec(all_banks, "h_chem.u01.t06.s2")
    sp["stem_zh_template"] = "在 $\\text{NaHCO}_3$ 与 $\\text{Ca(OH)}_2$ 溶液反应中，当 $n(\\text{NaHCO}_3) = {a}\\text{ mol}$、$n(\\text{Ca(OH)}_2) = {b}\\text{ mol}$ 时，请按「以少定多」写出对应的离子方程式。"
    sp["variant_pool"] = [
        {
            "a": 1, "b": 2,
            "ok": "$\\text{HCO}_3^- + \\text{Ca}^{2+} + \\text{OH}^- = \\text{CaCO}_3\\downarrow + \\text{H}_2\\text{O}$",
            "w1": "$2\\text{HCO}_3^- + \\text{Ca}^{2+} + 2\\text{OH}^- = \\text{CaCO}_3\\downarrow + \\text{CO}_3^{2-} + 2\\text{H}_2\\text{O}$",
            "w2": "$\\text{HCO}_3^- + \\text{OH}^- = \\text{CO}_3^{2-} + \\text{H}_2\\text{O}$",
            "w3": "$2\\text{HCO}_3^- + \\text{Ca}^{2+} + 2\\text{OH}^- = 2\\text{CaCO}_3\\downarrow + 2\\text{H}_2\\text{O}$",
        },
        {
            "a": 2, "b": 1,
            "ok": "$2\\text{HCO}_3^- + \\text{Ca}^{2+} + 2\\text{OH}^- = \\text{CaCO}_3\\downarrow + \\text{CO}_3^{2-} + 2\\text{H}_2\\text{O}$",
            "w1": "$\\text{HCO}_3^- + \\text{Ca}^{2+} + \\text{OH}^- = \\text{CaCO}_3\\downarrow + \\text{H}_2\\text{O}$",
            "w2": "$2\\text{HCO}_3^- + \\text{Ca}^{2+} + 2\\text{OH}^- = \\text{CaCO}_3\\downarrow + \\text{CO}_2\\uparrow + 2\\text{H}_2\\text{O}$",
            "w3": "$\\text{HCO}_3^- + \\text{Ca}^{2+} + 2\\text{OH}^- = \\text{CaCO}_3\\downarrow + 2\\text{H}_2\\text{O}$",
        },
        {
            "a": 1, "b": 3,
            "ok": "$\\text{HCO}_3^- + \\text{Ca}^{2+} + \\text{OH}^- = \\text{CaCO}_3\\downarrow + \\text{H}_2\\text{O}$",
            "w1": "$2\\text{HCO}_3^- + \\text{Ca}^{2+} + 2\\text{OH}^- = \\text{CaCO}_3\\downarrow + \\text{CO}_3^{2-} + 2\\text{H}_2\\text{O}$",
            "w2": "$\\text{HCO}_3^- + 2\\text{OH}^- = \\text{CO}_3^{2-} + 2\\text{H}_2\\text{O}$",
            "w3": "$\\text{Na}^+ + \\text{HCO}_3^- + \\text{Ca}^{2+} + \\text{OH}^- = \\text{CaCO}_3\\downarrow + \\text{NaOH}$",
        },
        {
            "a": 4, "b": 1,
            "ok": "$2\\text{HCO}_3^- + \\text{Ca}^{2+} + 2\\text{OH}^- = \\text{CaCO}_3\\downarrow + \\text{CO}_3^{2-} + 2\\text{H}_2\\text{O}$",
            "w1": "$\\text{HCO}_3^- + \\text{Ca}^{2+} + \\text{OH}^- = \\text{CaCO}_3\\downarrow + \\text{H}_2\\text{O}$",
            "w2": "$4\\text{HCO}_3^- + \\text{Ca}^{2+} + 2\\text{OH}^- = \\text{CaCO}_3\\downarrow + 3\\text{CO}_3^{2-} + 2\\text{H}_2\\text{O}$",
            "w3": "$\\text{Ca}^{2+} + 2\\text{OH}^- + 2\\text{HCO}_3^- = \\text{Ca(HCO}_3)_2 + 2\\text{OH}^-$",
        },
    ]
    sp["final_answer_template"] = "{ok}"
    sp["eedi_choices"] = [
        {"is_correct": True, "text_zh": "{ok}", "answer_value": "A", "misconception_code": None},
        {"is_correct": False, "text_zh": "{w1}", "answer_value": "B", "misconception_code": "hc_excess_vs_limit_swap"},
        {"is_correct": False, "text_zh": "{w2}", "answer_value": "C", "misconception_code": "hc_precipitate_omit_err"},
        {"is_correct": False, "text_zh": "{w3}", "answer_value": "D", "misconception_code": "hc_charge_not_balanced"},
    ]
    for st in sp.get("steps") or []:
        st["options"] = {"A": "{ok}", "B": "{w1}", "C": "{w2}", "D": "{w3}"}
        st["expected_answer"] = "A"

    # h_chem.u01.t08.s3: dual-line electron transfer A(+a -> 0, n_A = c mol) & B(0 -> +b, n_B = d mol)
    sp = _get_spec(all_banks, "h_chem.u01.t08.s3")
    sp["stem_zh_template"] = "在双线桥法分析中，若有 ${c}\\text{ mol}$ $\\text{A}$ 元素从 $+{a}$ 价被还原为 $0$ 价，同时有 ${d}\\text{ mol}$ $\\text{B}$ 元素从 $0$ 价被氧化为 $+{b}$ 价（恰好完全反应），求得电子数 $n_\\text{得}$、失电子数 $n_\\text{失}$ 及反应中转移电子总物质的量。"
    sp["variant_pool"] = [
        {"a": 2, "c": 3, "b": 3, "d": 2, "n": 6, "m": 6, "w1": 5, "w2": 12, "w3": 3},
        {"a": 4, "c": 1, "b": 2, "d": 2, "n": 4, "m": 4, "w1": 6, "w2": 8, "w3": 2},
        {"a": 5, "c": 2, "b": 2, "d": 5, "n": 10, "m": 10, "w1": 7, "w2": 20, "w3": 5},
        {"a": 3, "c": 4, "b": 4, "d": 3, "n": 12, "m": 12, "w1": 6, "w2": 24, "w3": 7},
    ]
    sp["final_answer_template"] = "{n}"
    sp["eedi_choices"] = [
        {"is_correct": True, "text_zh": "$n_\\text{得} = n_\\text{失} = {n}\\text{ mol}$（转移总量为 ${n}\\text{ mol}$）", "answer_value": "{n}", "misconception_code": None},
        {"is_correct": False, "text_zh": "转移总量为 ${w2}\\text{ mol}$（误将得电子与失电子相加）", "answer_value": "{w2}", "misconception_code": "hc_redox_e_add_swap"},
        {"is_correct": False, "text_zh": "转移总量为 ${w1}\\text{ mol}$", "answer_value": "{w1}", "misconception_code": "hc_redox_e_not_balanced"},
        {"is_correct": False, "text_zh": "转移总量为 ${w3}\\text{ mol}$", "answer_value": "{w3}", "misconception_code": "hc_ox_state_assign_err"},
    ]

    # h_chem.u01.t08.s4: 2MnO4- + 6H+ + 5H2O2 = 2Mn2+ + 5O2↑ + 8H2O -> a mol MnO4- transfers 5*a mol e-, produces 2.5*a mol O2
    sp = _get_spec(all_banks, "h_chem.u01.t08.s4")
    sp["stem_zh_template"] = "在酸性反应 $2\\text{MnO}_4^- + 6\\text{H}^+ + 5\\text{H}_2\\text{O}_2 = 2\\text{Mn}^{2+} + 5\\text{O}_2\\uparrow + 8\\text{H}_2\\text{O}$ 中，若有 ${a}\\text{ mol}$ $\\text{MnO}_4^-$ 完全参与反应，求转移电子的物质的量 $n(e^-)$（$\\text{mol}$）。"
    sp["variant_pool"] = {
        "mode": "cartesian",
        "params": {"a": [1, 2, 3, 4, 5]},
        "constraint": "a > 0",
        "derived": {
            "n": "5 * a",
            "w1": "2 * a",
            "w2": "7 * a",
            "w3": "10 * a",
        },
    }
    for st in sp.get("steps") or []:
        if st.get("step_id") == "s1":
            st["expected_answer"] = "{n}"
            st["action_zh"] = "$\\text{Mn}$ 从 $+7$ 降至 $+2$，每摩尔 $\\text{MnO}_4^-$ 得 $5\\text{ mol }e^-$，共转移 ${n}\\text{ mol}$。"
        elif st.get("step_id") == "s2":
            st["expected_answer"] = "{n}"
            st["action_zh"] = "$\\text{H}_2\\text{O}_2$ 中氧从 $-1$ 升至 $0$ 价，失电子总数亦为 ${n}\\text{ mol}$。"

    # h_chem.u01.t10.s1: x Fe2+ + y MnO4- + z H+ -> x Fe3+ + y Mn2+ + w H2O: Mn +7->+2 (5e), Fe +2->+3 (1e) => b mol MnO4- reacts with 5b mol Fe2+
    sp = _get_spec(all_banks, "h_chem.u01.t10.s1")
    sp["stem_zh_template"] = "用化合价升降法配平氧化还原离子方程式：$x\\text{Fe}^{2+} + y\\text{MnO}_4^- + z\\text{H}^+ = x\\text{Fe}^{3+} + y\\text{Mn}^{2+} + w\\text{H}_2\\text{O}$。当取最简整数比且有 ${b}\\text{ mol}$ $\\text{MnO}_4^-$ 参加反应时，转移电子的物质的量（$\\text{mol}$）为？"
    sp["variant_pool"] = {
        "mode": "cartesian",
        "params": {"b": [1, 2, 3, 4, 5]},
        "constraint": "b > 0",
        "derived": {
            "n": "5 * b",
            "m": "b",
            "w1": "2 * b",
            "w2": "8 * b",
            "w3": "10 * b",
        },
    }
    for st in sp.get("steps") or []:
        if st.get("step_id") == "s1":
            st["expected_answer"] = "{n}"
            st["action_zh"] = "$\\text{Mn}$ 降 $5$ 价、$\\text{Fe}$ 升 $1$ 价，故 ${b}\\text{ mol}$ $\\text{MnO}_4^-$ 转移 ${n}\\text{ mol }e^-$。"
        elif st.get("step_id") == "s2":
            st["expected_answer"] = "{n}"
            st["action_zh"] = "配平系数比 $x:y:z = 5:1:8$，转移电子数仍为 ${n}\\text{ mol}$。"

    # h_chem.u01.t10.s3: Fix redox balancing A + bB -> aC + cD (make concrete balanced stoichiometry)
    sp = _get_spec(all_banks, "h_chem.u01.t10.s3")
    sp["stem_zh_template"] = "在某氧化还原反应中，还原剂 $\\text{A}$ 的化合价由 $0$ 升至 $+{a}$，氧化剂 $\\text{B}$ 的化合价由 $+{b}$ 降至 $0$。若有 ${c}\\text{ mol}$ $\\text{A}$ 完全反应，求总共转移电子的物质的量（$\\text{mol}$）及所需 $\\text{B}$ 的物质的量。"
    sp["variant_pool"] = [
        {"a": 2, "b": 1, "c": 3, "n": 6, "m": 6, "c_m1": 5, "c_p1": 7, "w1": 3, "w2": 4, "w3": 12},
        {"a": 3, "b": 2, "c": 2, "n": 6, "m": 3, "c_m1": 2, "c_p1": 4, "w1": 4, "w2": 5, "w3": 12},
        {"a": 4, "b": 2, "c": 3, "n": 12, "m": 6, "c_m1": 5, "c_p1": 7, "w1": 6, "w2": 8, "w3": 24},
        {"a": 3, "b": 1, "c": 4, "n": 12, "m": 12, "c_m1": 11, "c_p1": 13, "w1": 4, "w2": 6, "w3": 24},
    ]
    sp["final_answer_template"] = "{n} mol, {m} mol"
    sp["eedi_choices"] = [
        {"is_correct": True, "text_zh": "转移 ${n}\\text{ mol }e^-$，需 ${m}\\text{ mol }\\text{B}$", "answer_value": "{m} mol", "misconception_code": None},
        {"is_correct": False, "text_zh": "转移 ${w1}\\text{ mol }e^-$，需 ${c_m1}\\text{ mol }\\text{B}$", "answer_value": "{w1} mol", "misconception_code": "hc_redox_e_not_balanced"},
        {"is_correct": False, "text_zh": "转移 ${w2}\\text{ mol }e^-$，需 ${c_p1}\\text{ mol }\\text{B}$", "answer_value": "{w2} mol", "misconception_code": "hc_oxidant_reductant_swap"},
        {"is_correct": False, "text_zh": "转移 ${w3}\\text{ mol }e^-$，需 ${n}\\text{ mol }\\text{B}$", "answer_value": "{w3} mol", "misconception_code": "hc_charge_not_balanced"},
    ]
    for st in sp.get("steps") or []:
        if st.get("step_id") == "s1":
            st["expected_answer"] = "{n}"
            st["action_zh"] = "$n(e^-) = {a} \\times {c} = {n}\\text{ mol}$。"
        elif st.get("step_id") == "s2":
            st["expected_answer"] = "{m}"
            st["action_zh"] = "$n(\\text{B}) = \\frac{{n}}{{b}} = {m}\\text{ mol}$。"
            for h in st.get("hints") or []:
                if h.get("kind") == "sub_scaffold":
                    h["sub_expected"] = "${m}$"
                    h["sub_options"] = ["${m}$", "${c_m1}$", "${c_p1}$"]

    # h_chem.u03.t03.s2: preparing a mol Al(OH)3 from AlCl3 + NaOH (exact molar masses M_AlCl3=133.5, M_NaOH=40, M_AlOH3=78)
    sp = _get_spec(all_banks, "h_chem.u03.t03.s2")
    sp["stem_zh_template"] = "实验室需用 $\\text{AlCl}_3$ 与 $\\text{NaOH}$ 反应恰好制备 ${n}\\text{ mol}$ $\\text{Al(OH)}_3$ 沉淀（假设不溶解），请分别计算至少需要溶质 $\\text{AlCl}_3$（$M=133.5\\text{ g/mol}$）与 $\\text{NaOH}$（$M=40\\text{ g/mol}$）的质量（单位：$\\text{g}$）。"
    sp["variant_pool"] = {
        "mode": "cartesian",
        "params": {"n": [1, 2, 3, 4]},
        "constraint": "n > 0",
        "derived": {
            "m_alcl3": "round(n * 133.5, 1)",
            "m_naoh": "round(3 * n * 40, 1)",
            "m": "round(n * 78, 1)",
            "w1": "round(n * 40, 1)",
            "w2": "round(n * 133.5 + 3 * n * 40, 1)",
            "w3": "round(4 * n * 40, 1)",
        },
    }
    sp["final_answer_template"] = "{m_alcl3} g, {m_naoh} g"
    sp["eedi_choices"] = [
        {"is_correct": True, "text_zh": "$\\text{AlCl}_3\\; {m_alcl3}\\text{ g}$，$\\text{NaOH}\\; {m_naoh}\\text{ g}$", "answer_value": "{m_alcl3} g, {m_naoh} g", "misconception_code": None},
        {"is_correct": False, "text_zh": "$\\text{AlCl}_3\\; {m_alcl3}\\text{ g}$，$\\text{NaOH}\\; {w1}\\text{ g}$", "answer_value": "{m_alcl3} g, {w1} g", "misconception_code": "hc_amphoteric_al_oh_excess"},
        {"is_correct": False, "text_zh": "$\\text{AlCl}_3\\; {m_alcl3}\\text{ g}$，$\\text{NaOH}\\; {w3}\\text{ g}$", "answer_value": "{m_alcl3} g, {w3} g", "misconception_code": "hc_stoich_coeff_miss"},
        {"is_correct": False, "text_zh": "$\\text{AlCl}_3\\; {w2}\\text{ g}$，$\\text{NaOH}\\; {m}\\text{ g}$", "answer_value": "{w2} g, {m} g", "misconception_code": "hc_molar_mass_unit_miss"},
    ]
    for st in sp.get("steps") or []:
        if st.get("step_id") == "s1":
            st["expected_answer"] = "{m_alcl3}"
            st["action_zh"] = "$n(\\text{AlCl}_3) = {n}\\text{ mol}$，故 $m(\\text{AlCl}_3) = {n} \\times 133.5 = {m_alcl3}\\text{ g}$。"
        elif st.get("step_id") == "s2":
            st["expected_answer"] = "{m_naoh}"
            st["action_zh"] = "由 $\\text{Al}^{3+} + 3\\text{OH}^- = \\text{Al(OH)}_3\\downarrow$ 得 $n(\\text{NaOH}) = 3 \\times {n}\\text{ mol}$，质量为 ${m_naoh}\\text{ g}$。"

    # h_chem.u07.t08.s3: Na2CO3(a mol/L) + HCl(b mol/L) charge/mass balance & CO2 stoichiometry
    sp = _get_spec(all_banks, "h_chem.u07.t08.s3")
    sp["stem_zh_template"] = "将 ${a}\\text{ mol/L}$ $\\text{Na}_2\\text{CO}_3$ 溶液 $1\\text{ L}$ 与 ${b}\\text{ mol/L}$ $\\text{HCl}$ 溶液 $1\\text{ L}$ 充分混合（总体积近似为 $2\\text{ L}$，忽略 $\\text{CO}_2$ 逸出影响），求混合后溶液中 $c(\\text{Na}^+)$ 与 $c(\\text{Cl}^-)$ 之和（单位：$\\text{mol/L}$）。"
    sp["variant_pool"] = [
        {"a": 1, "b": 2, "c_na": 1.0, "c_cl": 1.0, "n": 2.0, "m": 2.0, "w1": 1.5, "w2": 3.0, "w3": 4.0},
        {"a": 2, "b": 2, "c_na": 2.0, "c_cl": 1.0, "n": 3.0, "m": 3.0, "w1": 2.0, "w2": 4.0, "w3": 6.0},
        {"a": 1, "b": 4, "c_na": 1.0, "c_cl": 2.0, "n": 3.0, "m": 3.0, "w1": 2.5, "w2": 5.0, "w3": 1.5},
        {"a": 2, "b": 4, "c_na": 2.0, "c_cl": 2.0, "n": 4.0, "m": 4.0, "w1": 3.0, "w2": 6.0, "w3": 8.0},
    ]
    sp["final_answer_template"] = "{m} mol/L"
    for st in sp.get("steps") or []:
        if st.get("step_id") == "s1":
            st["expected_answer"] = "{c_na}"
            st["action_zh"] = "按钠元素守恒，$n(\\text{Na}^+) = 2 \\times {a}\\text{ mol}$，混合后体积 $2\\text{ L}$，故 $c(\\text{Na}^+) = {c_na}\\text{ mol/L}$。"
        elif st.get("step_id") == "s2":
            st["expected_answer"] = "{m}"
            st["action_zh"] = "$c(\\text{Cl}^-) = \\frac{{b}}{2} = {c_cl}\\text{ mol/L}$，故 $c(\\text{Na}^+) + c(\\text{Cl}^-) = {m}\\text{ mol/L}$。"

    # h_chem.u10.t04.s3: tetrahedral holes = 2*N, octahedral holes = N in close-packed crystal of N atoms
    sp = _get_spec(all_banks, "h_chem.u10.t04.s3")
    sp["stem_zh_template"] = "在金属最密堆积晶体结构中，若晶胞中含有的金属原子数为 $N = {a}$ 个，则该晶胞中正四面体空隙数与正八面体空隙数分别为多少？"
    sp["variant_pool"] = {
        "mode": "cartesian",
        "params": {"a": [2, 4, 6, 8, 12]},
        "constraint": "a > 0",
        "derived": {"n": "2 * a", "m": "a", "w1": "a * 3", "w2": "a // 2", "w3": "4 * a"},
    }
    for st in sp.get("steps") or []:
        if st.get("step_id") == "s1":
            st["expected_answer"] = "{n}"
            st["action_zh"] = "最密堆积中每个原子对应 $2$ 个正四面体空隙，故正四面体空隙数为 $2 \\times {a} = {n}$。"
        elif st.get("step_id") == "s2":
            st["expected_answer"] = "{m}"
            st["action_zh"] = "每个原子对应 $1$ 个正八面体空隙，故正八面体空隙数为 ${m}$。"

    # h_math.u05.t03.s2: triangle centroid (1/3, 1/3, 1/3)
    sp = _get_spec(all_banks, "h_math.u05.t03.s2")
    raw = json.dumps(sp, ensure_ascii=False)
    raw = raw.replace("(1/2, 1/3, 1/6)", "(1/3, 1/3, 1/3)").replace("(0\\overrightarrow{i} + 2\\overrightarrow{i}", "(\\overrightarrow{a} + \\overrightarrow{b} + \\overrightarrow{c})/3")
    sp.clear()
    sp.update(json.loads(raw))

    # h_math.u08.t02.s2: histogram total area = 1 -> y1*b + y2*d + a*e = 1
    sp = _get_spec(all_banks, "h_math.u08.t02.s2")
    sp["stem_zh_template"] = "已知频率分布直方图总面积为 $1$，三个相邻矩形的组距分别为 ${b}$、${d}$、${e}$，前两个矩形的高分别为 ${y1}$ 和 ${y2}$，求第三个矩形的高 $a$。"
    sp["variant_pool"] = [
        {"b": 2, "d": 2, "e": 2, "y1": 0.15, "y2": 0.25, "a_val": 0.1, "w1": 0.2, "w2": 0.3, "w3": 0.6},
        {"b": 4, "d": 4, "e": 2, "y1": 0.05, "y2": 0.1, "a_val": 0.2, "w1": 0.4, "w2": 0.1, "w3": 0.85},
        {"b": 5, "d": 5, "e": 5, "y1": 0.04, "y2": 0.08, "a_val": 0.08, "w1": 0.12, "w2": 0.4, "w3": 0.16},
        {"b": 10, "d": 10, "e": 10, "y1": 0.02, "y2": 0.03, "a_val": 0.05, "w1": 0.5, "w2": 0.03, "w3": 0.1},
    ]
    for st in sp.get("steps") or []:
        if st.get("step_id") == "s1":
            st["expected_answer"] = "{y1}"
        elif st.get("step_id") == "s2":
            st["expected_answer"] = "{a_val}"

    # h_math.u09.t04.s2: normal vector (b*c, -a*c, a*b) & fix eedi_choices {n1}
    sp = _get_spec(all_banks, "h_math.u09.t04.s2")
    sp["variant_pool"]["derived"] = {
        "nx": "b * c",
        "ny": "-a * c",
        "nz": "a * b",
        "n_vec": "'(' + str(b*c) + ', ' + str(-a*c) + ', ' + str(a*b) + ')'",
        "w1": "'(0, 0, 0)'",
        "w2": "'(' + str(b*c) + ', ' + str(a*c) + ', ' + str(a*b) + ')'",
        "w3": "'(' + str(a*c) + ', ' + str(-b*c) + ', ' + str(a*b) + ')'",
    }
    sp["final_answer_template"] = "{n_vec}"
    sp["eedi_choices"] = [
        {"is_correct": True, "text_zh": "${n_vec}$", "answer_value": "{n_vec}", "misconception_code": None},
        {"is_correct": False, "text_zh": "${w1}$", "answer_value": "{w1}", "misconception_code": "hm_normal_zero_vec_err"},
        {"is_correct": False, "text_zh": "${w2}$", "answer_value": "{w2}", "misconception_code": "hm_normal_vec_sign_err"},
        {"is_correct": False, "text_zh": "${w3}$", "answer_value": "{w3}", "misconception_code": "hm_coord_swap_err"},
    ]

    # j_chem.u01.t02.s1: remove derived.stem_zh_template
    sp = _get_spec(all_banks, "j_chem.u01.t02.s1")
    if isinstance(sp.get("variant_pool"), dict) and isinstance(sp["variant_pool"].get("derived"), dict):
        sp["variant_pool"]["derived"].pop("stem_zh_template", None)

    # j_chem.u07.t08.s1: remove unused derived d = a*b & unused a, b if stem doesn't use them nicely
    sp = _get_spec(all_banks, "j_chem.u07.t08.s1")
    sp["stem_zh_template"] = "在实验室用一氧化碳还原赤铁矿（主要成分 $\\text{Fe}_2\\text{O}_3$）实验中，请分步说明正确操作顺序与预期现象。"
    sp["variant_pool"] = sp["variant_pool"]["scenarios"]

    # j_math.u04.t02.s2: (ax + b)^2 = c with clean integer roots & no 正解文本/错项1
    sp = _get_spec(all_banks, "j_math.u04.t02.s2")
    sp["stem_zh_template"] = "求一元二次方程 $({a}x + {b})^2 = {c}$ 的全部实数根。"
    sp["variant_pool"] = [
        {"a": 1, "b": 2, "c": 9, "rt_c": 3, "x1": 1, "x2": -5, "w1": 1, "w2": 7, "w3": -1},
        {"a": 1, "b": -3, "c": 16, "rt_c": 4, "x1": 7, "x2": -1, "w1": 7, "w2": 1, "w3": -7},
        {"a": 2, "b": 2, "c": 16, "rt_c": 4, "x1": 1, "x2": -3, "w1": 1, "w2": 3, "w3": 2},
        {"a": 2, "b": -4, "c": 36, "rt_c": 6, "x1": 5, "x2": -1, "w1": 5, "w2": 1, "w3": -5},
    ]
    sp["final_answer_template"] = "x_1 = {x1}, x_2 = {x2}"
    sp["eedi_choices"] = [
        {"is_correct": True, "text_zh": "$x_1 = {x1}$ 或 $x_2 = {x2}$", "answer_value": "{x1}, {x2}", "misconception_code": None},
        {"is_correct": False, "text_zh": "仅有正根 $x = {w1}$（开方漏掉负分支）", "answer_value": "{w1}", "misconception_code": "jm_sqrt_vs_arith_sqrt"},
        {"is_correct": False, "text_zh": "$x_1 = {w2}$ 或 $x_2 = {w3}$（移项符号错误）", "answer_value": "{w2}, {w3}", "misconception_code": "jm_sign_flip_err"},
        {"is_correct": False, "text_zh": "方程无实数根（混淆判别式正负）", "answer_value": "无实数根", "misconception_code": "jm_delta_sign_err"},
    ]
    for st in sp.get("steps") or []:
        if st.get("step_id") == "s1":
            st["expected_answer"] = "${a}x + {b} = {rt_c}$ 和 ${a}x + {b} = -{rt_c}$"
        elif st.get("step_id") == "s2":
            st["expected_answer"] = "{x1}"
            st["action_zh"] = "分别解得 $x_1 = {x1}$，$x_2 = {x2}$。"

    # j_math.u09.t01.s3: parallelogram AB=CD=a, BC=DA=b with height h => area = a * h
    sp = _get_spec(all_banks, "j_math.u09.t01.s3")
    sp["stem_zh_template"] = "已知平行四边形 $ABCD$ 的底边 $AB = CD = {a}$、邻边 $BC = DA = {b}$，底边 $AB$ 上的高为 ${h}$，求证对角线 $AC$ 和 $BD$ 将其分成四个面积相等的三角形，并计算每个小三角形的面积。"
    sp["variant_pool"] = {
        "mode": "cartesian",
        "params": {"a": [4, 6, 8], "b": [5, 7, 9], "h": [2, 3, 4]},
        "constraint": "h < b",
        "derived": {
            "area": "a * h",
            "half_area": "round(a * h / 4, 2)",
            "w1": "round(a * h / 2, 2)",
            "w2": "a * b",
            "w3": "round((a + b) * h / 2, 2)",
        },
    }
    sp["final_answer_template"] = "{half_area}"

    # j_math.u09.t06.s3: square has EQUAL side lengths! (replace a,b,c with square side a)
    sp = _get_spec(all_banks, "j_math.u09.t06.s3")
    sp["stem_zh_template"] = "在边长为 ${a}$ 的正方形 $ABCD$ 中，$E$、$F$ 分别为边 $AB$、$CD$ 的中点，$G$ 是 $EF$ 上一动点。当 $G$ 在 $EF$ 上移动时，求 $AG$ 的最小值。"
    sp["variant_pool"] = {
        "mode": "cartesian",
        "params": {"a": [4, 6, 8, 10]},
        "constraint": "a > 0",
        "derived": {
            "h": "round(a / 2, 2)",
            "w1": "a",
            "w2": "round(a * 1.414, 2)",
            "w3": "2 * a",
        },
    }
    sp["final_answer_template"] = "{h}"
    sp["eedi_choices"] = [
        {"is_correct": True, "text_zh": "$AG_{\\min} = {h}$", "answer_value": "{h}", "misconception_code": None},
        {"is_correct": False, "text_zh": "$AG_{\\min} = {w1}$", "answer_value": "{w1}", "misconception_code": "jm_perp_dist_miss"},
        {"is_correct": False, "text_zh": "$AG_{\\min} = {w2}$", "answer_value": "{w2}", "misconception_code": "jm_diag_side_mix"},
        {"is_correct": False, "text_zh": "$AG_{\\min} = {w3}$", "answer_value": "{w3}", "misconception_code": "jm_perimeter_area_mix"},
    ]
    for st in sp.get("steps") or []:
        st["expected_answer"] = "{h}"

    # j_math.u11.t04.s1: x^2 - (a+b)x + ab = 0 so roots are a and b!
    sp = _get_spec(all_banks, "j_math.u11.t04.s1")
    sp["stem_zh_template"] = "解一元二次方程 $x^2 - {c}x + {p} = 0$，请分步完成因式分解并求出所有实数根。"
    sp["variant_pool"] = {
        "mode": "cartesian",
        "params": {"a": [1, 2, 3, 4], "b": [2, 3, 4, 5]},
        "constraint": "a < b",
        "derived": {
            "c": "a + b",
            "p": "a * b",
            "w1": "a + b + 1",
            "w2": "abs(a - b)",
            "w3": "2 * a + b",
        },
    }
    for st in sp.get("steps") or []:
        for fld in ("prompt_zh", "action_zh", "why_zh"):
            if isinstance(st.get(fld), str):
                st[fld] = st[fld].replace("{a} \\cdot {b}", "{p}").replace("{a} * {b}", "{p}")
        if isinstance(st.get("options"), dict):
            for ok_k in list(st["options"].keys()):
                st["options"][ok_k] = st["options"][ok_k].replace("{a} \\cdot {b}", "{p}").replace("{a} * {b}", "{p}")

    # j_math.u11.t04.s2: (ax+c)(bx+d) = ab x^2 + (ad+bc)x + cd = 0 -> roots -c/a, -d/b
    sp = _get_spec(all_banks, "j_math.u11.t04.s2")
    sp["stem_zh_template"] = "用十字相乘法解一元二次方程 ${e}x^2 + {k}x + {f} = 0$（可分解为 $({a}x + {c})({b}x + {d}) = 0$）。"
    sp["variant_pool"] = [
        {"a": 1, "b": 2, "c": 1, "d": -3, "e": 2, "k": -1, "f": -3, "r1": "-1", "r2": "3/2", "w1": "1", "w2": "-3/2"},
        {"a": 1, "b": 2, "c": -2, "d": 1, "e": 2, "k": -3, "f": -2, "r1": "2", "r2": "-1/2", "w1": "-2", "w2": "1/2"},
        {"a": 2, "b": 3, "c": 1, "d": -2, "e": 6, "k": -1, "f": -2, "r1": "-1/2", "r2": "2/3", "w1": "1/2", "w2": "-2/3"},
        {"a": 1, "b": 3, "c": 2, "d": -1, "e": 3, "k": 5, "f": -2, "r1": "-2", "r2": "1/3", "w1": "2", "w2": "-1/3"},
    ]
    sp["final_answer_template"] = "{r1}, {r2}"
    sp["eedi_choices"] = [
        {"is_correct": True, "text_zh": "$x_1 = {r1},\\; x_2 = {r2}$", "answer_value": "{r1}, {r2}", "misconception_code": None},
        {"is_correct": False, "text_zh": "$x_1 = {w1},\\; x_2 = {w2}$（解因式忘记变号）", "answer_value": "{w1}, {w2}", "misconception_code": "jm_sign_flip_err"},
        {"is_correct": False, "text_zh": "$x_1 = {c},\\; x_2 = {d}$（漏除以一次项系数）", "answer_value": "{c}, {d}", "misconception_code": "jm_leading_coeff_omit"},
        {"is_correct": False, "text_zh": "方程无实数解", "answer_value": "无实解", "misconception_code": "jm_delta_sign_err"},
    ]
    for st in sp.get("steps") or []:
        if st.get("step_id") == "s1":
            st["expected_answer"] = "$({a}x + {c})({b}x + {d}) = 0$"
        elif st.get("step_id") == "s2":
            st["expected_answer"] = "{r1}, {r2}"

    # j_math.u11.t06.s2: evaluate {a} + {c}, {b} + {d}
    sp = _get_spec(all_banks, "j_math.u11.t06.s2")
    d = sp["variant_pool"]["derived"]
    d["new_L"] = "a + c"
    d["new_W"] = "b + d"
    d["new_area"] = "(a + c) * (b + d)"
    d["new_profit"] = "(a + c) * (b + d) * e"
    for st in sp.get("steps") or []:
        if st.get("step_id") == "s1":
            st["expected_answer"] = "{new_L}, {new_W}"

    # j_math.u13.t02.s3: y = k/x on [a, b] where a < 0 < b and k < 0 => y <= k/b or y >= k/a
    sp = _get_spec(all_banks, "j_math.u13.t02.s3")
    sp["stem_zh_template"] = "已知反比例函数 $y = \\frac{{c}}{x}$，当自变量 $x$ 的取值范围为 ${a} \\le x \\le {b}$（$x \\neq 0$）时，请分步确定对应的函数值 $y$ 的取值范围。"
    sp["variant_pool"] = [
        {"a": -4, "b": 2, "c": -8, "ya": 2, "yb": -4, "ans": "y <= -4 或 y >= 2", "w1": "[-4, 2]", "w2": "y <= 2 或 y >= -4", "w3": "(-4, 2)"},
        {"a": -3, "b": 3, "c": -6, "ya": 2, "yb": -2, "ans": "y <= -2 或 y >= 2", "w1": "[-2, 2]", "w2": "y <= 2 且 y >= -2", "w3": "(-2, 2)"},
        {"a": -2, "b": 4, "c": -8, "ya": 4, "yb": -2, "ans": "y <= -2 或 y >= 4", "w1": "[-2, 4]", "w2": "y <= 4 或 y >= -2", "w3": "(-2, 4)"},
        {"a": -6, "b": 2, "c": -12, "ya": 2, "yb": -6, "ans": "y <= -6 或 y >= 2", "w1": "[-6, 2]", "w2": "y <= 2 或 y >= -6", "w3": "(-6, 2)"},
    ]
    sp["final_answer_template"] = "{ans}"
    sp["eedi_choices"] = [
        {"is_correct": True, "text_zh": "${ans}$", "answer_value": "{ans}", "misconception_code": None},
        {"is_correct": False, "text_zh": "闭区间 ${w1}$（忽略了 $x=0$ 间断点）", "answer_value": "{w1}", "misconception_code": "jm_inverse_prop_endpoint_err"},
        {"is_correct": False, "text_zh": "${w2}$（不等号方向弄反）", "answer_value": "{w2}", "misconception_code": "jm_ineq_flip_err"},
        {"is_correct": False, "text_zh": "开区间 ${w3}$", "answer_value": "{w3}", "misconception_code": "jm_domain_boundary_err"},
    ]
    for st in sp.get("steps") or []:
        if st.get("step_id") == "s2":
            st["expected_answer"] = "{yb}"

    # j_phys.u09.t03.s1: remove constant time_s / 30 across all materials; use material-appropriate ΔT
    sp = _get_spec(all_banks, "j_phys.u09.t03.s1")
    sp["stem_zh_template"] = "在探究不同物质吸热能力的实验中，用相同规格电加热器分别加热质量均为 ${mass_g}\\text{ g}$ 的不同物质，若使其升高相同温度 $\\Delta t = 10\\text{ }^\\circ\\text{C}$，发现「{obj}」与水所需{f_name}差异显著。如何评估该实验设计与结论？"
    sp["variant_pool"] = [
        {"obj": "食用油", "mass_g": 100, "f_name": "加热时间", "op_name": "吸热量"},
        {"obj": "沙石", "mass_g": 200, "f_name": "加热时间", "op_name": "吸热量"},
        {"obj": "煤油", "mass_g": 150, "f_name": "加热时间", "op_name": "吸热量"},
        {"obj": "铜块", "mass_g": 250, "f_name": "加热时间", "op_name": "吸热量"},
    ]

    # Fix bogus derived k = a*b across u_calc (28 specs) & u_linalg (6 specs) & u_prob (1 spec)
    # 1. u_calc.u01.t01.s2: linear f(x)=ax+b, g(x)=cx+d -> genuine domain of sqrt(g(x)) or 1/(g(x))!
    sp = _get_spec(all_banks, "u_calc.u01.t01.s2")
    sp["stem_zh_template"] = "设 $f(x) = \\sqrt{x - {a}}$ 与 $g(x) = {c}x + {d}$（${c} > 0$），求复合函数 $f(g(x))$ 的定义域。"
    sp["variant_pool"] = {
        "mode": "cartesian",
        "params": {"a": [1, 2, 3], "c": [2, 3], "d": [1, 3, 5]},
        "constraint": "a > 0 and c > 0",
        "derived": {
            "num": "a - d",
            "val": "'[' + str(round((a - d)/c, 2)) + ', +∞)'",
            "w1": "'(' + str(round((a - d)/c, 2)) + ', +∞)'",
            "w2": "'(-∞, ' + str(round((a - d)/c, 2)) + ']'",
            "w3": "'[' + str(round((a + d)/c, 2)) + ', +∞)'",
        },
    }
    sp["final_answer_template"] = "{val}"
    for st in sp.get("steps") or []:
        if st.get("step_id") == "s1":
            st["expected_answer"] = "${c}x + {d} \\ge {a}$"
        elif st.get("step_id") == "s2":
            st["expected_answer"] = "{val}"

    # 2. u_calc.u01.t01.s3: |ax+b| domain is (-inf, +inf), vertex at -b/a
    sp = _get_spec(all_banks, "u_calc.u01.t01.s3")
    sp["stem_zh_template"] = "设函数 $f(x) = |{a}x + {b}|$（${a} \\neq 0$），求函数取得最小值 $0$ 时的折点横坐标 $x_0$。"
    sp["variant_pool"] = {
        "mode": "cartesian",
        "params": {"a": [1, 2, 4], "b": [-4, -2, 2, 4]},
        "constraint": "a > 0",
        "derived": {"x0": "round(-b / a, 2)", "w1": "round(b / a, 2)", "w2": "-b", "w3": "round(a / b, 2)"},
    }
    sp["final_answer_template"] = "{x0}"
    sp["eedi_choices"] = [
        {"is_correct": True, "text_zh": "$x_0 = {x0}$，定义域为 $\\mathbb{R}$", "answer_value": "{x0}", "misconception_code": None},
        {"is_correct": False, "text_zh": "$x_0 = {w1}$（符号未变号）", "answer_value": "{w1}", "misconception_code": "uc_domain_endpoint_err"},
        {"is_correct": False, "text_zh": "$x_0 = {w2}$（漏除以系数 $a$）", "answer_value": "{w2}", "misconception_code": "uc_piecewise_abs_domain"},
        {"is_correct": False, "text_zh": "$x_0 = {w3}$（分子分母颠倒）", "answer_value": "{w3}", "misconception_code": "uc_sign_flip"},
    ]
    for st in sp.get("steps") or []:
        if st.get("step_id") == "s2":
            st["expected_answer"] = "{x0}"

    # 3. u_calc.u01.t10.s1: left limit = b, right limit = c (NOT a*b!)
    sp = _get_spec(all_banks, "u_calc.u01.t10.s1")
    sp["variant_pool"] = {
        "mode": "cartesian",
        "params": {"a": [-2, -1, 1, 2], "b": [1, 2, 3, 4], "c": [-3, -2, 2, 4]},
        "constraint": "b != c and b + c != 0 and b - c != 0",
        "derived": {"left": "b", "right": "c", "w1": "-b", "w2": "b + c", "w3": "b - c"},
    }

    # 4. u_calc.u01.t11.s3: (x^2 - a^2)/(x - a) -> removable discontinuity limit = 2*a
    sp = _get_spec(all_banks, "u_calc.u01.t11.s3")
    sp["stem_zh_template"] = "设函数 $f(x) = \\begin{cases} \\frac{x^2 - {c}}{x - {a}}, & x \\neq {a} \\\\ {b}, & x = {a} \\end{cases}$（其中 ${c} = {a}^2$），请补充定义 $f({a})$ 使 $f(x)$ 在 $x = {a}$ 处连续。"
    sp["variant_pool"] = [
        {"a": 2, "c": 4, "b": 1, "k": 4, "val": 4, "w1": 2, "w2": 0, "w3": -4},
        {"a": 3, "c": 9, "b": 2, "k": 6, "val": 6, "w1": 3, "w2": 0, "w3": -6},
        {"a": -2, "c": 4, "b": 1, "k": -4, "val": -4, "w1": -2, "w2": 0, "w3": 4},
        {"a": 4, "c": 16, "b": 3, "k": 8, "val": 8, "w1": 4, "w2": 0, "w3": -8},
    ]

    # 5. u_calc.u02.t03.s3: d/dx[(ax^2+bx+c)/(dx^2)] at x=1 -> (-b - 2c)/d
    sp = _get_spec(all_banks, "u_calc.u02.t03.s3")
    sp["stem_zh_template"] = "设 $u = {a}x^2 + {b}x + {c}$ 且 $v = {d}x^2$，求商式 $\\frac{u}{v}$ 在 $x = 1$ 处的导数值 $\\left(\\frac{u}{v}\\right)'\\Big|_{x=1}$。"
    sp["variant_pool"] = {
        "mode": "cartesian",
        "params": {"a": [1, 2, 3], "b": [2, 4, 6], "c": [1, 2, 3], "d": [1, 2]},
        "constraint": "a > 0 and d > 0",
        "derived": {
            "val": "round((-b - 2 * c) / d, 2)",
            "w1": "round((2 * a + b) / (2 * d), 2)",
            "w2": "round((b + 2 * c) / d, 2)",
            "w3": "round((b - 2 * c) / d, 2)",
        },
    }

    # 6. u_calc.u02.t05.s2: y = arcsin(ax/b) -> x = (b/a) sin(y), dx/dy at y = pi/3 is (b/a)*cos(pi/3) = b/(2a)
    sp = _get_spec(all_banks, "u_calc.u02.t05.s2")
    sp["stem_zh_template"] = "已知函数 $y = \\arcsin\\left(\\frac{{a}x}{{b}}\\right)$（${a}>0, {b}>0$），求其反函数 $x(y)$ 在 $y = \\frac{\\pi}{3}$ 处的一阶导数 $\\frac{dx}{dy}$。"
    sp["variant_pool"] = {
        "mode": "cartesian",
        "params": {"a": [1, 2], "b": [2, 4, 6]},
        "constraint": "a > 0 and b > 0 and b != a",
        "derived": {
            "val": "round(b / (2 * a), 2)",
            "w1": "round(2 * a / b, 2)",
            "w2": "round(-b / (2 * a), 2)",
            "w3": "round(b / a, 2)",
        },
    }

    # 7. u_calc.u02.t09.s3: dy/dx at t=1 for x(t)=at^2+bt, y(t)=at^3+bt^2+ct
    sp = _get_spec(all_banks, "u_calc.u02.t09.s3")
    sp["stem_zh_template"] = "给定参数方程 $x(t) = {a}t^2 + {b}t$ 和 $y(t) = {a}t^3 + {b}t^2 + {c}t$，求曲线在 $t = 1$ 处的切线斜率 $\\frac{dy}{dx}$。"
    sp["variant_pool"] = [
        {"a": 1, "b": 1, "c": 3, "dx": 3, "dy": 8, "val": "8/3", "w1": "3/8", "w2": "5/3", "w3": "-8/3"},
        {"a": 2, "b": 1, "c": 2, "dx": 5, "dy": 10, "val": "2", "w1": "1/2", "w2": "4", "w3": "-2"},
        {"a": 1, "b": 2, "c": 3, "dx": 4, "dy": 10, "val": "5/2", "w1": "2/5", "w2": "7/4", "w3": "-5/2"},
        {"a": 2, "b": -1, "c": 2, "dx": 3, "dy": 6, "val": "2", "w1": "1/2", "w2": "3", "w3": "-2"},
    ]

    # 8. u_calc.u03.t02.s3: F(x) = x^3 + ax^2 + bx + c -> ensure F'(x) = 3x^2 + 2ax + b > 0 (i.e. a^2 - 3b < 0) so unique real root!
    sp = _get_spec(all_banks, "u_calc.u03.t02.s3")
    sp["variant_pool"] = {
        "mode": "cartesian",
        "params": {"a": [-2, -1, 1, 2], "b": [2, 3, 4], "c": [-3, -2, 2, 3]},
        "constraint": "a**2 < 3 * b",
        "derived": {
            "val": "'\\\\text{唯一实根}'",
            "w1": "'\\\\text{至少两个实根}'",
            "w2": "'\\\\text{无实根}'",
            "w3": "'\\\\text{三个互异实根}'",
        },
    }

    # 9. u_calc.u03.t07.s3: Taylor remainder bound for e^x around b
    sp = _get_spec(all_banks, "u_calc.u03.t07.s3")
    sp["stem_zh_template"] = "对函数 $f(x) = e^x$ 在 $x = 0$ 处作 $n = 2$ 阶麦克劳林展开得 $e^x \\approx 1 + x + \\frac{x^2}{2}$，求当 $x = 0.2$ 时的二阶泰勒近似值。"
    sp["variant_pool"] = [
        {"b": 0, "c": 0.2, "val": "1.22", "w1": "1.2", "w2": "1.24", "w3": "1.202"},
        {"b": 0, "c": 0.1, "val": "1.105", "w1": "1.1", "w2": "1.11", "w3": "1.1005"},
        {"b": 0, "c": -0.2, "val": "0.82", "w1": "0.8", "w2": "0.78", "w3": "0.802"},
        {"b": 0, "c": 0.4, "val": "1.48", "w1": "1.4", "w2": "1.56", "w3": "1.416"},
    ]

    # 10. u_calc.u04.t04.s2, u05.t02.s2, u06.t03.s3, u06.t08.s3, u07.t01.s2, u07.t05.s2, u07.t06.s1
    sp = _get_spec(all_banks, "u_calc.u04.t04.s2")
    sp["stem_zh_template"] = "求不定积分 $\\int \\tan({b}x)\\sec^2({b}x)\\,dx$（${b} > 0$）。"
    sp["variant_pool"] = {
        "mode": "cartesian",
        "params": {"b": [2, 3, 4, 5]},
        "constraint": "b > 0",
        "derived": {
            "two_b": "2 * b",
            "val": "'\\\\frac{1}{' + str(2*b) + '}\\\\tan^2(' + str(b) + 'x) + C'",
            "w1": "'\\\\frac{1}{' + str(b) + '}\\\\tan^2(' + str(b) + 'x) + C'",
            "w2": "'\\\\tan^2(' + str(b) + 'x) + C'",
            "w3": "'\\\\frac{1}{' + str(2*b) + '}\\\\sec^2(' + str(b) + 'x)'",
        },
    }

    sp = _get_spec(all_banks, "u_calc.u05.t02.s2")
    sp["variant_pool"] = {
        "mode": "cartesian",
        "params": {"a": [1, 2, 3], "b": [2, 3, 4], "c": [1, 2]},
        "constraint": "a > 0 and b > 0",
        "derived": {
            "val": "round(a * (b ** 2) / 2 + c * b, 2)",
            "w1": "round(a * (b ** 2) / 2 - c * b, 2)",
            "w2": "round(a * (b ** 2) + c * b, 2)",
            "w3": "round(a * b + c, 2)",
        },
    }

    sp = _get_spec(all_banks, "u_calc.u06.t03.s3")
    sp["stem_zh_template"] = "求曲线 $y = {a}x^2$ 与 $x$ 轴、直线 $x = {b}$ 所围成封闭平面图形的面积（${a}>0, {b}>0$）。"
    sp["variant_pool"] = {
        "mode": "cartesian",
        "params": {"a": [3, 6], "b": [1, 2, 3]},
        "constraint": "a > 0 and b > 0",
        "derived": {
            "k": "a * b",
            "val": "round(a * (b ** 3) / 3, 2)",
            "w1": "round(a * (b ** 3), 2)",
            "w2": "round(a * (b ** 2) / 2, 2)",
            "w3": "round(a * (b ** 3) / 2, 2)",
        },
    }
    for st in sp.get("steps") or []:
        if st.get("step_id") == "s1":
            st["expected_answer"] = "{val}"
        elif st.get("step_id") == "s2":
            st["expected_answer"] = "{val}"

    sp = _get_spec(all_banks, "u_calc.u06.t08.s3")
    sp["stem_zh_template"] = "已知均匀矩形薄片占据区域 $0 \\le x \\le {a}$，$0 \\le y \\le {b}$，面积 $A = {A}$，求该均匀薄片的形心坐标 $(\\bar{x}, \\bar{y})$。"
    sp["variant_pool"] = {
        "mode": "cartesian",
        "params": {"a": [2, 4, 6], "b": [4, 6, 8]},
        "constraint": "a != b",
        "derived": {
            "A": "a * b",
            "x_bar": "round(a / 2, 2)",
            "y_bar": "round(b / 2, 2)",
            "w1_x": "a",
            "w1_y": "b",
        },
    }
    sp["final_answer_template"] = "({x_bar}, {y_bar})"
    sp["eedi_choices"] = [
        {"is_correct": True, "text_zh": "$({x_bar}, {y_bar})$", "answer_value": "({x_bar}, {y_bar})", "misconception_code": None},
        {"is_correct": False, "text_zh": "$({y_bar}, {x_bar})$（横纵坐标颠倒）", "answer_value": "({y_bar}, {x_bar})", "misconception_code": "uc_centroid_coord_swap"},
        {"is_correct": False, "text_zh": "$({w1_x}, {w1_y})$（未除以总面积 $A$）", "answer_value": "({w1_x}, {w1_y})", "misconception_code": "uc_mass_moment_mix"},
        {"is_correct": False, "text_zh": "$(0, 0)$（误以为形心必在原点）", "answer_value": "(0, 0)", "misconception_code": "uc_symmetry_zero_err"},
    ]
    for st in sp.get("steps") or []:
        if st.get("step_id") == "s1":
            st["expected_answer"] = "{x_bar}"
        elif st.get("step_id") == "s2":
            st["expected_answer"] = "{y_bar}"

    sp = _get_spec(all_banks, "u_calc.u07.t01.s2")
    sp["variant_pool"] = {
        "mode": "cartesian",
        "params": {"a": [1, 2, 3], "b": [2, 4, 6], "c": [3, 5, 7]},
        "constraint": "c != b / a",
        "derived": {
            "val": "round(c - b / a, 2)",
            "w1": "round(c + b / a, 2)",
            "w2": "c",
            "w3": "round(b / a, 2)",
        },
    }

    sp = _get_spec(all_banks, "u_calc.u07.t05.s2")
    sp["stem_zh_template"] = "求解一阶线性微分方程 $y' + {a}y = {b}$ 的通解。"
    sp["variant_pool"] = {
        "mode": "cartesian",
        "params": {"a": [1, 2, 3], "b": [2, 4, 6]},
        "constraint": "a > 0 and b > 0",
        "derived": {
            "ratio": "round(b / a, 2)",
            "val": "'C e^{-' + str(a) + 'x} + ' + str(round(b / a, 2))",
            "w1": "'C e^{' + str(a) + 'x} + ' + str(round(b / a, 2))",
            "w2": "'C e^{-' + str(a) + 'x} + ' + str(b)",
            "w3": "'C e^{-' + str(a) + 'x}'",
        },
    }
    for st in sp.get("steps") or []:
        if st.get("step_id") == "s1":
            st["expected_answer"] = "$e^{{{a}x}}$"
        elif st.get("step_id") == "s2":
            st["expected_answer"] = "{val}"

    sp = _get_spec(all_banks, "u_calc.u07.t06.s1")
    sp["stem_zh_template"] = "求二阶微分方程 $y'' = {a}x + {b}$ 的通解 $y(x)$。"
    sp["variant_pool"] = {
        "mode": "cartesian",
        "params": {"a": [6, 12], "b": [2, 4]},
        "constraint": "a > 0",
        "derived": {
            "c3": "a // 6",
            "c2": "b // 2",
            "val": "str(a // 6) + 'x^3 + ' + str(b // 2) + 'x^2 + C_1 x + C_2'",
            "w1": "str(a // 2) + 'x^2 + ' + str(b) + 'x + C_1'",
            "w2": "str(a // 6) + 'x^3 + ' + str(b // 2) + 'x^2 + C_1'",
            "w3": "str(a) + 'x^3 + ' + str(b) + 'x^2 + C_1 x + C_2'",
        },
    }
    for st in sp.get("steps") or []:
        if st.get("step_id") == "s1":
            st["expected_answer"] = "${a}x^2/2 + {b}x + C_1$"
        elif st.get("step_id") == "s2":
            st["expected_answer"] = "{val}"

    # 11. Remaining u_calc: u08.t05.s3, u09.t03.s2, u09.t04.s1, u09.t06.s1, u09.t08.s3, u10.t01.s2, u10.t02.s2, u10.t04.s3, u10.t08.s2, u11.t03.s3, u11.t04.s1, u11.t04.s3, u11.t09.s1, u11.t09.s3, u11.t10.s2, u12.t01.s2, u12.t05.s3
    sp = _get_spec(all_banks, "u_calc.u08.t05.s3")
    sp["stem_zh_template"] = "已知平面 $\\Pi_1: x + {a}y + {b}z = 0$ 与 $\\Pi_2: {c}x + {d}y + z = 0$，过它们交线的平面束方程为 $\\Pi_1 + \\lambda\\Pi_2 = 0$。若所得平面法向量垂直于向量 $(1, 0, 0)$，求 $\\lambda$ 的值。"
    sp["variant_pool"] = {
        "mode": "cartesian",
        "params": {"a": [1, 2], "b": [1, 3], "c": [1, 2, 4], "d": [1, 3]},
        "constraint": "c > 0",
        "derived": {
            "val": "round(-1 / c, 3)",
            "w1": "round(1 / c, 3)",
            "w2": "-c",
            "w3": "c",
        },
    }

    sp = _get_spec(all_banks, "u_calc.u09.t03.s2")
    sp["stem_zh_template"] = "设 $f(x, y) = x^{{{a}}}y^{{{b}}} + x^{{{c}}}y^{{{d}}}$，计算混合二阶偏导数 $\\frac{\\partial^2 f}{\\partial x \\partial y}$ 在点 $(1, 1)$ 处的值。"
    sp["variant_pool"] = {
        "mode": "cartesian",
        "params": {"a": [2, 3], "b": [1, 2], "c": [1, 3], "d": [2, 3]},
        "constraint": "a * b + c * d > 2",
        "derived": {
            "val": "a * b + c * d",
            "w1": "a * b * c * d",
            "w2": "a + b + c + d",
            "w3": "a * c + b * d",
        },
    }
    for st in sp.get("steps") or []:
        if st.get("step_id") == "s1":
            st["expected_answer"] = "${a}x^{{{a}-1}}y^{{{b}}} + {c}x^{{{c}-1}}y^{{{d}}}$"

    sp = _get_spec(all_banks, "u_calc.u09.t04.s1")
    sp["stem_zh_template"] = "给定函数 $z = {a}x^2 + {b}xy + {c}y^2 + {d}$，求其在点 $(1, 1)$ 处的全微分 $dz$ 中 $dx$ 和 $dy$ 的系数。"
    sp["variant_pool"] = {
        "mode": "cartesian",
        "params": {"a": [1, 2, 3], "b": [2, 4], "c": [1, 3, 5], "d": [1, 2]},
        "constraint": "2*a + b != b + 2*c",
        "derived": {
            "val": "2 * a + b",
            "k2": "b + 2 * c",
            "w1": "a + b",
            "w2": "2 * a",
            "w3": "2 * a + b + c",
        },
    }

    sp = _get_spec(all_banks, "u_calc.u09.t06.s1")
    sp["stem_zh_template"] = "设 $z = f(u, v)$，其中 $u = {a}x + {b}y$、$v = {c}x + {d}y$（均为线性变换），求 $\\frac{\\partial^2 z}{\\partial x^2}$ 展开中 $f''_{11}$ 与 $f''_{12}$ 的系数。"
    sp["variant_pool"] = {
        "mode": "cartesian",
        "params": {"a": [1, 2, 3], "b": [1, 2], "c": [2, 3, 4], "d": [1, 3]},
        "constraint": "a != c",
        "derived": {
            "f11": "a ** 2",
            "f12": "2 * a * c",
            "f22": "c ** 2",
            "w1": "a",
            "w2": "a * c",
            "w3": "a + c",
        },
    }
    for st in sp.get("steps") or []:
        if st.get("step_id") == "s1":
            st["expected_answer"] = "{f11}"
        elif st.get("step_id") == "s2":
            st["expected_answer"] = "{f12}"

    sp = _get_spec(all_banks, "u_calc.u09.t08.s3")
    sp["variant_pool"] = {
        "mode": "cartesian",
        "params": {"a": [2, 3, 4], "b": [1, 2], "c": [1, 2]},
        "constraint": "b * c != 0",
        "derived": {"val": "1", "w1": "-b * c", "w2": "round(-1 / (b * c), 3)", "w3": "0"},
    }

    sp = _get_spec(all_banks, "u_calc.u10.t01.s2")
    sp["stem_zh_template"] = "设 $f(x, y) = {a}x^2 + {b}y^2 + {c}xy$，$D$ 为单位圆域 $x^2 + y^2 \\le 1$，求二重积分 $\\iint_D f(x, y)\\,dA$（已知 $\\iint_D x^2\\,dA = \\frac{\\pi}{4}$）。"
    sp["variant_pool"] = {
        "mode": "cartesian",
        "params": {"a": [2, 4, 6], "b": [2, 4], "c": [1, 3]},
        "constraint": "a + b > 2",
        "derived": {
            "coef": "a + b",
            "val": "str(round((a + b) / 4, 2)) + 'π'",
            "w1": "str(round((a + b) / 2, 2)) + 'π'",
            "w2": "str(round((a + b + c) / 4, 2)) + 'π'",
            "w3": "str(round((a + b) / 8, 2)) + 'π'",
        },
    }

    sp = _get_spec(all_banks, "u_calc.u10.t02.s2")
    sp["stem_zh_template"] = "计算矩形域上的累次积分 $\\int_{0}^{{d}} \\int_{0}^{{c}} {a}\\,dx\\,dy$（${c}>0, {d}>0$）。"
    sp["variant_pool"] = {
        "mode": "cartesian",
        "params": {"a": [2, 3, 4], "c": [1, 2, 3], "d": [2, 4]},
        "constraint": "c > 0 and d > 0",
        "derived": {
            "val": "a * c * d",
            "w1": "a * (c + d)",
            "w2": "a * c",
            "w3": "2 * a * c * d",
        },
    }
    for st in sp.get("steps") or []:
        if st.get("step_id") == "s1":
            st["expected_answer"] = "{a} * {c}"
        elif st.get("step_id") == "s2":
            st["expected_answer"] = "{val}"

    sp = _get_spec(all_banks, "u_calc.u10.t04.s3")
    sp["stem_zh_template"] = "设 $D$ 为由 $0 \\le x \\le {b}$，$0 \\le y \\le {d}$ 围成的矩形区域，计算二重积分 $\\iint_D (x + y)\\,dx\\,dy$。"
    sp["variant_pool"] = {
        "mode": "cartesian",
        "params": {"b": [2, 4], "d": [2, 4, 6]},
        "constraint": "b > 0 and d > 0",
        "derived": {
            "val": "round(b * d * (b + d) / 2, 2)",
            "w1": "b * d * (b + d)",
            "w2": "round((b + d) / 2, 2)",
            "w3": "b ** 2 + d ** 2",
        },
    }
    for st in sp.get("steps") or []:
        if st.get("step_id") == "s1":
            st["expected_answer"] = "${d}x + {d}^2/2$"

    sp = _get_spec(all_banks, "u_calc.u10.t08.s2")
    sp["stem_zh_template"] = "在柱面坐标系中，计算圆柱体 $V = \\{(r, \\theta, z) \\mid 0 \\le r \\le {a},\\; 0 \\le \\theta \\le 2\\pi,\\; 0 \\le z \\le {b}\\}$ 上的三重积分 $\\iiint_V r\\,dz\\,dr\\,d\\theta$。"
    sp["variant_pool"] = {
        "mode": "cartesian",
        "params": {"a": [1, 2, 3], "b": [2, 3, 4]},
        "constraint": "a > 0 and b > 0",
        "derived": {
            "val": "str(a ** 2 * b) + 'π'",
            "w1": "str(2 * a ** 2 * b) + 'π'",
            "w2": "str(a * b) + 'π'",
            "w3": "str(round(a ** 2 * b / 2, 2)) + 'π'",
        },
    }
    for st in sp.get("steps") or []:
        if st.get("step_id") == "s1":
            st["expected_answer"] = "2π * {b}"
        elif st.get("step_id") == "s2":
            st["expected_answer"] = "{val}"

    sp = _get_spec(all_banks, "u_calc.u11.t03.s3")
    sp["stem_zh_template"] = "考虑非封闭曲线 $C$ 绕单位圆上上半圆弧从 $(1,0)$ 到 $(-1,0)$，添补直线段 $L$（从 $(-1,0)$ 到 $(1,0)$）构成封闭正方向边界，求 $\\int_C (-y)\\,dx + {a}x\\,dy$（利用格林公式，已知 $Q_x - P_y = {a} + 1$，补线 $L$ 上 $y=0, dy=0$ 积分为 $0$）。"
    sp["variant_pool"] = {
        "mode": "cartesian",
        "params": {"a": [1, 3, 5, 7]},
        "constraint": "a > 0",
        "derived": {
            "val": "str(round((a + 1) / 2, 2)) + 'π'",
            "w1": "str(a + 1) + 'π'",
            "w2": "str(round((a - 1) / 2, 2)) + 'π'",
            "w3": "str(a) + 'π'",
        },
    }
    for st in sp.get("steps") or []:
        if st.get("step_id") == "s1":
            st["expected_answer"] = "0"
        elif st.get("step_id") == "s2":
            st["expected_answer"] = "{val}"

    sp = _get_spec(all_banks, "u_calc.u11.t04.s1")
    sp["stem_zh_template"] = "考虑复连通域 $D$，其外边界为逆时针方向的闭合曲线 $L_1$（周长 ${c}$），内洞边界为顺时针方向的闭合曲线 $L_2$（周长 ${w2}$），请判断应用格林公式时边界正向定向。"
    sp["variant_pool"] = {
        "mode": "cartesian",
        "params": {"a": [4, 5, 6], "b": [1, 2]},
        "constraint": "a > b",
        "derived": {"c": "a + b", "w2": "a - b"},
    }

    sp = _get_spec(all_banks, "u_calc.u11.t04.s3")
    sp["stem_zh_template"] = "考虑复函数 $f(z) = \\frac{1}{(z - {a})(z - {b})}$（${a} \\neq {b}$），请判定 $f(z)$ 在有限复平面上的奇点类型。"
    sp["variant_pool"] = {
        "mode": "cartesian",
        "params": {"a": [1, 2], "b": [3, 4]},
        "constraint": "a != b",
        "derived": {"c": "a + b"},
    }

    sp = _get_spec(all_banks, "u_calc.u11.t09.s1")
    sp["variant_pool"] = {
        "mode": "cartesian",
        "params": {"a": [3, 4, 5, 6], "b": [4, 5, 6, 8]},
        "constraint": "a > 0 and b > 0",
        "derived": {"c": "a + b", "w2": "abs(a - b)", "w3": "2 * a + b"},
    }

    sp = _get_spec(all_banks, "u_calc.u11.t09.s3")
    sp["stem_zh_template"] = "给定向量场 $\\vec{F} = ({a}x, {b}y, {c}z)$，在半径为 $1$ 的上半球面 $S$（$z \\ge 0$，外侧法向）上补平面盖 $S_0$（$z=0$，下侧，该处 $\\vec{F}\\cdot d\\vec{S}_0 = 0$）构成封闭半球体 $V$（体积 $\\frac{2\\pi}{3}$）。利用高斯公式求通量 $\\iint_S \\vec{F}\\cdot d\\vec{S}$。"
    sp["variant_pool"] = {
        "mode": "cartesian",
        "params": {"a": [1, 2], "b": [1, 2], "c": [1, 4]},
        "constraint": "(a + b + c) % 3 == 0",
        "derived": {
            "divF": "a + b + c",
            "val": "str(2 * (a + b + c) // 3) + 'π'",
            "w1": "str(4 * (a + b + c) // 3) + 'π'",
            "w2": "str((a + b + c) // 3) + 'π'",
            "w3": "str(a + b + c) + 'π'",
        },
    }
    for st in sp.get("steps") or []:
        if st.get("step_id") == "s1":
            st["expected_answer"] = "{divF}"
        elif st.get("step_id") == "s2":
            st["expected_answer"] = "{val}"

    sp = _get_spec(all_banks, "u_calc.u11.t10.s2")
    sp["stem_zh_template"] = "设空间封闭圆周 $C$ 为平面 $z = {a}$ 截球面 $x^2 + y^2 + z^2 = {b}^2$（${a} < {b}$）所得圆周（逆时针方向从 $z$ 轴正向看），向量场 $\\vec{F} = (-{c}y, {c}x, z)$ 的旋度为 $(0, 0, 2\\cdot{c})$。用斯托克斯公式求环量 $\\oint_C \\vec{F}\\cdot d\\vec{r}$。"
    sp["variant_pool"] = {
        "mode": "cartesian",
        "params": {"a": [3, 4], "b": [5], "c": [1, 2, 3]},
        "constraint": "a < b",
        "derived": {
            "r_sq": "b ** 2 - a ** 2",
            "val": "str(2 * c * (b ** 2 - a ** 2)) + 'π'",
            "w1": "str(c * (b ** 2 - a ** 2)) + 'π'",
            "w2": "str(2 * c * (b ** 2)) + 'π'",
            "w3": "str(2 * c * (b ** 2 + a ** 2)) + 'π'",
        },
    }
    for st in sp.get("steps") or []:
        if st.get("step_id") == "s2":
            st["expected_answer"] = "{val}"

    sp = _get_spec(all_banks, "u_calc.u12.t01.s2")
    sp["stem_zh_template"] = "使用裂项相消法求正项级数 $\\sum_{n=1}^{\\infty} \\frac{{a}}{(n + {b})(n + {c})}$（${b} < {c}$）的精确和。"
    sp["variant_pool"] = [
        {"a": 2, "b": 0, "c": 1, "k": 2, "val": 2.0, "w1": 1.0, "w2": 4.0, "w3": 0.5},
        {"a": 3, "b": 0, "c": 1, "k": 3, "val": 3.0, "w1": 1.5, "w2": 6.0, "w3": 1.0},
        {"a": 2, "b": 1, "c": 2, "k": 1, "val": 1.0, "w1": 2.0, "w2": 0.5, "w3": 3.0},
        {"a": 4, "b": 1, "c": 3, "k": 2, "val": 1.67, "w1": 2.0, "w2": 0.83, "w3": 4.0},
    ]

    sp = _get_spec(all_banks, "u_calc.u12.t05.s3")
    sp["stem_zh_template"] = "考虑交错级数 $\\sum_{n=1}^{\\infty} (-1)^n \\left(\\frac{{a}}{{b}}n + {c}\\right)$（${a}>0, {b}>0$），判断该级数的敛散性。"
    sp["variant_pool"] = {
        "mode": "cartesian",
        "params": {"a": [2, 4], "b": [1, 3], "c": [1, 3]},
        "constraint": "a > 0 and b > 0",
        "derived": {
            "val": "'\\\\text{发散（通项不趋于0）}'",
            "w1": "'\\\\text{条件收敛}'",
            "w2": "'\\\\text{绝对收敛}'",
            "w3": "'\\\\text{仅当 c=0 时收敛}'",
        },
    }

    # 12. Remaining u_linalg & u_prob
    sp = _get_spec(all_banks, "u_linalg.u02.t11.s3")
    sp["stem_zh_template"] = "已知分块上三角阵 $M = \\begin{pmatrix} {a} & {c} \\\\ 0 & {b} \\end{pmatrix}$（${a}>0, {b}>0$），求 $M^{-1}$。"
    sp["variant_pool"] = {
        "mode": "cartesian",
        "params": {"a": [2, 3, 4], "b": [2, 3, 5], "c": [2, 4, 6]},
        "constraint": "a != b",
        "derived": {
            "a_inv": "round(1 / a, 4)",
            "b_inv": "round(1 / b, 4)",
            "off_diag": "round(-c / (a * b), 4)",
            "det": "a * b",
            "w1": "round(c / (a * b), 4)",
            "w2": "round(-1 / (a * b), 4)",
            "w3": "-c",
        },
    }
    sp["eedi_choices"] = [
        {"is_correct": True, "text_zh": "$\\begin{pmatrix} {a_inv} & {off_diag} \\\\ 0 & {b_inv} \\end{pmatrix}$", "answer_value": "{a_inv},{off_diag},{b_inv}", "misconception_code": None},
        {"is_correct": False, "text_zh": "$\\begin{pmatrix} {a_inv} & {w1} \\\\ 0 & {b_inv} \\end{pmatrix}$（右上角漏负号）", "answer_value": "{a_inv},{w1},{b_inv}", "misconception_code": "ul_block_inv_sign_err"},
        {"is_correct": False, "text_zh": "$\\begin{pmatrix} {a_inv} & {w3} \\\\ 0 & {b_inv} \\end{pmatrix}$（右上角直接取 $-C$）", "answer_value": "{a_inv},{w3},{b_inv}", "misconception_code": "ul_block_inv_order_err"},
        {"is_correct": False, "text_zh": "$\\begin{pmatrix} {b_inv} & {off_diag} \\\\ 0 & {a_inv} \\end{pmatrix}$（对角块顺序错位）", "answer_value": "{b_inv},{off_diag},{a_inv}", "misconception_code": "ul_diag_swap_err"},
    ]
    for st in sp.get("steps") or []:
        if st.get("step_id") == "s2":
            st["expected_answer"] = "{off_diag}"

    sp = _get_spec(all_banks, "u_linalg.u04.t02.s3")
    sp["variant_pool"]["derived"] = {"c": "a + b"}
    sp = _get_spec(all_banks, "u_linalg.u05.t07.s3")
    sp["variant_pool"]["derived"] = {"c": "a + b"}
    sp = _get_spec(all_banks, "u_linalg.u10.t04.s2")
    sp["variant_pool"]["derived"] = {"c": "a + b"}

    # u_linalg.u05.t01.s2: det = a*d - b*c!
    sp = _get_spec(all_banks, "u_linalg.u05.t01.s2")
    sp["variant_pool"] = [
        {"a": 2, "b": 4, "c": 1, "d": 2, "det": 0, "w1": 8},
        {"a": 3, "b": 6, "c": 2, "d": 4, "det": 0, "w1": 12},
        {"a": 1, "b": -2, "c": -3, "d": 6, "det": 0, "w1": -2},
        {"a": 4, "b": 2, "c": 6, "d": 3, "det": 0, "w1": 8},
    ]

    # u_linalg.u07.t11.s2: f(A) = A^2 - (r1+r2)A + r1*r2 E = O => eigenvalues r1, r2; |g(A)| = |g(r1)|*|g(r2)| (for 2x2)
    sp = _get_spec(all_banks, "u_linalg.u07.t11.s2")
    sp["stem_zh_template"] = "已知 $2$ 阶矩阵 $A$ 满足 $f(A) = A^2 + {a}A + {b}E = O$（其特征值互异，为方程 $\\lambda^2 + {a}\\lambda + {b} = 0$ 的两根），设 $g(A) = A + {c}E$，求行列式 $|g(A)|$。"
    sp["variant_pool"] = [
        {"a": -3, "b": 2, "c": 1, "lambda1": 1, "lambda2": 2, "det_gA": 6, "w1": 3, "w2": 2, "w3": 0},
        {"a": -5, "b": 6, "c": 1, "lambda1": 2, "lambda2": 3, "det_gA": 12, "w1": 6, "w2": 5, "w3": 0},
        {"a": -4, "b": 3, "c": 2, "lambda1": 1, "lambda2": 3, "det_gA": 15, "w1": 5, "w2": 4, "w3": 0},
        {"a": -5, "b": 4, "c": 2, "lambda1": 1, "lambda2": 4, "det_gA": 18, "w1": 7, "w2": 6, "w3": 0},
    ]

    # u_prob.u04.t07.s1: fix literal "最终标准答案（choice填A或数值填6）" / 正解文本 / 错项1
    sp = _get_spec(all_banks, "u_prob.u04.t07.s1")
    sp["stem_zh_template"] = "设随机变量 $X \\sim U({a}, {b})$ 与 $Y \\sim U(0, 1)$ 独立，求联合随机变量 $Z = X + Y$ 的期望 $E(Z)$。"
    sp["variant_pool"] = {
        "mode": "cartesian",
        "params": {"a": [1, 2, 3], "b": [3, 5, 7]},
        "constraint": "a < b",
        "derived": {
            "c": "round((a + b) / 2 + 0.5, 2)",
            "w1": "round((a + b) / 2, 2)",
            "w2": "a + b",
            "w3": "round((b - a) / 2 + 0.5, 2)",
        },
    }
    sp["final_answer_template"] = "{c}"
    sp["eedi_choices"] = [
        {"is_correct": True, "text_zh": "$E(Z) = {c}$", "answer_value": "{c}", "misconception_code": None},
        {"is_correct": False, "text_zh": "$E(Z) = {w1}$（遗漏 $E(Y) = 0.5$）", "answer_value": "{w1}", "misconception_code": "up_quotient_prod_jacobian"},
        {"is_correct": False, "text_zh": "$E(Z) = {w2}$（误将 $E(X)$ 当作 $a + b$）", "answer_value": "{w2}", "misconception_code": "up_uniform_mean_err"},
        {"is_correct": False, "text_zh": "$E(Z) = {w3}$（混淆均值与极差半宽）", "answer_value": "{w3}", "misconception_code": "up_conv_bounds_swap"},
    ]


def _fix_1a_and_broken_exprs(all_banks: dict[str, dict[str, Any]]) -> None:
    # 1. Fix remaining broken {expr} braces spotted in step2_1a_concat.txt
    # h_bio.u10.t03.s2: {count / 4}
    sp = _get_spec(all_banks, "h_bio.u10.t03.s2")
    vp = sp.get("variant_pool")
    if isinstance(vp, dict) and isinstance(vp.get("derived"), dict):
        vp["derived"]["count_q"] = "round(count / 4, 2)"
    raw = json.dumps(sp, ensure_ascii=False).replace("{count / 4}", "{count_q}")
    sp.clear()
    sp.update(json.loads(raw))

    # j_phys.u02.t05.s2 & j_phys.u04.t01.s3: {t/2}
    for kid in ("j_phys.u02.t05.s2", "j_phys.u04.t01.s3"):
        sp = _get_spec(all_banks, kid)
        vp = sp.get("variant_pool")
        if isinstance(vp, dict) and isinstance(vp.get("derived"), dict):
            vp["derived"]["half_t"] = "round(t / 2, 2)"
        raw = json.dumps(sp, ensure_ascii=False).replace("{t/2}", "{half_t}")
        sp.clear()
        sp.update(json.loads(raw))

    # j_phys.u09.t04.s2: {100-t}
    sp = _get_spec(all_banks, "j_phys.u09.t04.s2")
    vp = sp.get("variant_pool")
    if isinstance(vp, dict) and isinstance(vp.get("derived"), dict):
        vp["derived"]["dt_100"] = "100 - t"
    raw = json.dumps(sp, ensure_ascii=False).replace("{100-t}", "{dt_100}")
    sp.clear()
    sp.update(json.loads(raw))

    # u_prob.u10.t10.s2: {k-1-r}
    sp = _get_spec(all_banks, "u_prob.u10.t10.s2")
    vp = sp.get("variant_pool")
    if isinstance(vp, dict) and isinstance(vp.get("derived"), dict):
        vp["derived"]["df_val"] = "k - 1 - r"
    raw = json.dumps(sp, ensure_ascii=False).replace("{k-1-r}", "{df_val}")
    sp.clear()
    sp.update(json.loads(raw))

    # u_prob.u11.t07.s3: {n-2}
    sp = _get_spec(all_banks, "u_prob.u11.t07.s3")
    vp = sp.get("variant_pool")
    if isinstance(vp, dict) and isinstance(vp.get("derived"), dict):
        vp["derived"]["df_n2"] = "n - 2"
    raw = json.dumps(sp, ensure_ascii=False).replace("{n-2}", "{df_n2}")
    sp.clear()
    sp.update(json.loads(raw))

    # 2. Evaluate numeric {var} op num in options / eedi_choices / expected_answer across ALL numeric specs
    # Safe expressions like `{a} + 1`, `{n} - 1`, `{r}/2`, `{r}*2`, `2*{r}`, `{P}/760`, `1/{k}`, etc.
    # Only transform when variant_pool defines all referenced vars with numeric values!
    for key, bdata in all_banks.items():
        for sp in bdata["specs"]:
            vp = sp.get("variant_pool")
            if not isinstance(vp, dict) or vp.get("mode") != "cartesian":
                continue
            params = vp.get("params") or {}
            derived = vp.setdefault("derived", {})
            if not isinstance(params, dict) or not isinstance(derived, dict):
                continue
            # Check which variables are purely numeric scalars
            num_vars: set[str] = set()
            for pk, pv in params.items():
                if isinstance(pv, list) and pv and all(isinstance(x, (int, float)) for x in pv):
                    num_vars.add(pk)
            for dk, dv in derived.items():
                if isinstance(dv, (int, float)) or (
                    isinstance(dv, str)
                    and not dv.startswith("'")
                    and not dv.startswith('"')
                    and not "\\" in dv
                ):
                    num_vars.add(dk)

            if not num_vars:
                continue

            added_idx = 0

            def _eval_var_expr(expr_str: str) -> str:
                nonlocal added_idx
                # Only evaluate exact standalone arithmetic templates like "{r}/2", "{n} - 1", "2*{r}", "{P1}+1", "{b} + 1"
                m = re.fullmatch(
                    r"(?:\$)?\s*(?:(\d+(?:\.\d+)?)\s*([+\-*/])\s*)?\{([A-Za-z_]\w*)\}(?:\s*([+\-*/])\s*(\d+(?:\.\d+)?))?\s*(?:\$)?",
                    expr_str.strip(),
                )
                if not m:
                    return expr_str
                lnum, lop, var, rop, rnum = m.groups()
                if var not in num_vars or (not lop and not rop):
                    return expr_str
                if lop and rop:
                    return expr_str
                if lop:
                    py_expr = f"{lnum} {lop} {var}"
                    if lop == "/":
                        py_expr = f"round({py_expr}, 4)"
                else:
                    py_expr = f"{var} {rop} {rnum}"
                    if rop == "/":
                        py_expr = f"round({py_expr}, 4)"
                # Check if an existing derived key matches
                for ek, ev in derived.items():
                    if str(ev).replace(" ", "") == py_expr.replace(" ", ""):
                        kname = ek
                        break
                else:
                    added_idx += 1
                    kname = f"_ev_{var}_{added_idx}"
                    while kname in params or kname in derived:
                        added_idx += 1
                        kname = f"_ev_{var}_{added_idx}"
                    derived[kname] = py_expr
                has_dollar = expr_str.strip().startswith("$") and expr_str.strip().endswith("$")
                return f"${{{kname}}}$" if has_dollar else f"{{{kname}}}"

            # Apply to eedi_choices, step options, expected_answer, sub_expected, sub_options, distractor_misconceptions
            for ec in sp.get("eedi_choices") or []:
                for fld in ("text_zh", "answer_value"):
                    v = ec.get(fld)
                    if isinstance(v, str) and "{" in v:
                        nv = _eval_var_expr(v)
                        if nv != v:
                            ec[fld] = nv
            for st in sp.get("steps") or []:
                for fld in ("expected_answer",):
                    v = st.get(fld)
                    if isinstance(v, str) and "{" in v:
                        nv = _eval_var_expr(v)
                        if nv != v:
                            st[fld] = nv
                if isinstance(st.get("options"), dict):
                    for ok_k, ok_v in list(st["options"].items()):
                        if isinstance(ok_v, str) and "{" in ok_v:
                            nv = _eval_var_expr(ok_v)
                            if nv != ok_v:
                                st["options"][ok_k] = nv
                if isinstance(st.get("distractor_misconceptions"), dict):
                    new_dm = {}
                    for dk, dv in st["distractor_misconceptions"].items():
                        ndk = _eval_var_expr(dk) if isinstance(dk, str) and "{" in dk else dk
                        new_dm[ndk] = dv
                    st["distractor_misconceptions"] = new_dm
                for h in st.get("hints") or []:
                    if h.get("kind") == "sub_scaffold":
                        se = h.get("sub_expected")
                        if isinstance(se, str) and "{" in se:
                            h["sub_expected"] = _eval_var_expr(se)
                        if isinstance(h.get("sub_options"), list):
                            h["sub_options"] = [
                                _eval_var_expr(o) if isinstance(o, str) and "{" in o else o
                                for o in h["sub_options"]
                            ]


def main() -> None:
    all_banks: dict[str, dict[str, Any]] = {}
    for bf in sorted(BANKS_ROOT.glob("*/*.json")):
        key = f"{bf.parent.name}/{bf.stem}"
        all_banks[key] = json.loads(bf.read_text(encoding="utf-8"))

    _fix_1c_slicing(all_banks)
    _fix_1b_uneval(all_banks)
    _fix_2a_2b_2c(all_banks)
    _fix_1a_and_broken_exprs(all_banks)

    for key, bdata in all_banks.items():
        bf = BANKS_ROOT / f"{key}.json"
        bf.write_text(json.dumps(bdata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Step 2 completed across {len(all_banks)} bank files.")


if __name__ == "__main__":
    main()
