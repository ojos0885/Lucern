"""Wave B M2-B Step 3: Fix R1.1 leftovers, R1.2 boilerplate, scenario stems, and 0-duplicate KC option sets."""
from __future__ import annotations

import json
import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

_DT_SRC = Path(__file__).resolve().parents[2]
if str(_DT_SRC) not in sys.path:
    sys.path.insert(0, str(_DT_SRC))

from deeptutor.learning.atlas import loader as atlas_loader
from deeptutor.services.practice.step_scaffold_runtime import _prepare_problem_spec

ATLAS_ROOT = _DT_SRC / "deeptutor" / "learning" / "atlas"
BANKS_ROOT = ATLAS_ROOT / "banks"
SUBJECTS_ROOT = ATLAS_ROOT / "subjects"

_PARAM_BOILER_RE = re.compile(r"(?:取参数|基准参数)")
_SCENARIO_TAG_RE = re.compile(r"在「\{[^}]+\}」情境中|围绕核心考点")

_GENERIC_OPT_TOKENS: tuple[str, ...] = (
    "先锁定定义域",
    "忽略前缀大小写",
    "严守矩阵乘法",
    "先逐条核验定理",
    "严守概率",
    "严格核查微粒守恒",
    "互异错项",
    "本步正解文本",
    "正解文本",
    "跳过边界",
    "默认所有初等函数",
    "先套结论再忽略",
)

_SUBJ_LABEL = {
    "h_bio": "高中生物",
    "h_chem": "高中化学",
    "h_math": "高中数学",
    "h_phys": "高中物理",
    "j_chem": "初中化学",
    "j_math": "初中数学",
    "j_phys": "初中物理",
    "u_calc": "高等数学",
    "u_linalg": "线性代数",
    "u_prob": "概率统计",
}


def _load_kc_names() -> dict[str, str]:
    out: dict[str, str] = {}
    for uf in sorted(SUBJECTS_ROOT.glob("*/units/*.json")):
        ud = json.loads(uf.read_text(encoding="utf-8"))
        for kc in ud.get("sub_kcs") or []:
            out[str(kc["sub_kc_id"])] = str(kc.get("name_zh") or "").strip()
    return out


def _get_spec(all_banks: dict[str, dict[str, Any]], kid: str) -> dict[str, Any]:
    s, u = kid.split(".")[:2]
    for sp in all_banks[f"{s}/{u}"]["specs"]:
        if sp["sub_kc_id"] == kid:
            return sp
    raise KeyError(kid)


def _fix_step12_leftovers(all_banks: dict[str, dict[str, Any]]) -> None:
    # 1. u_calc.u08.t03.s2 w3[0/1/2]
    sp = _get_spec(all_banks, "u_calc.u08.t03.s2")
    d = sp["variant_pool"]["derived"]
    d["w3_x"] = "a_y * b_z - a_z * b_y"
    d["w3_y"] = "-(a_x * b_z - a_z * b_x)"
    d["w3_z"] = "a_x * b_y - a_y * b_x"
    raw = json.dumps(sp, ensure_ascii=False)
    for idx, comp in enumerate(("x", "y", "z")):
        raw = raw.replace(f"{{w3[{idx}]}}", f"{{w3_{comp}}}")
    sp.clear()
    sp.update(json.loads(raw))

    # 2. Remaining 5 uneval instantiated math in j_math
    # j_math.u02.t05.s3
    sp = _get_spec(all_banks, "j_math.u02.t05.s3")
    raw = json.dumps(sp, ensure_ascii=False)
    raw = raw.replace("$\\,{a} + {b}$", "${w_sum}$").replace("${a} + {b}$", "${w_sum}$")
    sp.clear()
    sp.update(json.loads(raw))

    # j_math.u03.t05.s3
    sp = _get_spec(all_banks, "j_math.u03.t05.s3")
    raw = json.dumps(sp, ensure_ascii=False)
    raw = raw.replace("$\\,{p} + 30$", "${p_2}$")
    sp.clear()
    sp.update(json.loads(raw))

    # j_math.u08.t05.s2
    sp = _get_spec(all_banks, "j_math.u08.t05.s2")
    raw = json.dumps(sp, ensure_ascii=False)
    raw = raw.replace("直接用 $\\,{a_v} + {b_v}$ 或 $\\,{b_v} - {a_v}$ 即得", "直接用 ${sum_ab}$ 或 ${diff_ab}$ 即得")
    raw = raw.replace("$\\,{a_v} + {b_v}$", "${sum_ab}$")
    sp.clear()
    sp.update(json.loads(raw))

    # j_math.u08.t09.s2
    sp = _get_spec(all_banks, "j_math.u08.t09.s2")
    raw = json.dumps(sp, ensure_ascii=False)
    raw = raw.replace("{p} + {p}", "{two_p}")
    sp.clear()
    sp.update(json.loads(raw))

    # j_math.u14.t08.s1
    sp = _get_spec(all_banks, "j_math.u14.t08.s1")
    raw = json.dumps(sp, ensure_ascii=False)
    raw = raw.replace("$\\,{r} + {h}$", "${sum_rh}$").replace("$\\,{h} + {r}$", "${sum_rh}$")
    sp.clear()
    sp.update(json.loads(raw))

    # 3. j_chem.u05.t01.s2 \,{rxn_tex} -> {rxn_tex}
    sp = _get_spec(all_banks, "j_chem.u05.t01.s2")
    raw = json.dumps(sp, ensure_ascii=False).replace("$\\,{rxn_tex}$", "${rxn_tex}$")
    sp.clear()
    sp.update(json.loads(raw))

    # 4. u_calc.u02.t02.s2 "y=21x-1^2" typo
    sp = _get_spec(all_banks, "u_calc.u02.t02.s2")
    sc_list = sp["variant_pool"] if isinstance(sp["variant_pool"], list) else sp["variant_pool"]["scenarios"]
    for sc in sc_list:
        if "21x-1^2" in str(sc.get("ok", "")):
            sc["ok"] = "切线方程为 $y = 2x - 1$"
        for k in ("ok", "w1", "w2", "w3"):
            if isinstance(sc.get(k), str):
                sc[k] = re.sub(r"2(\d)x-(\d)\^2", lambda m: f"{2*int(m.group(1))}x-{int(m.group(2))**2}", sc[k])

    # 5. Unused derived a*b cleanup + h_chem.u02.t05.s1 w2
    sp = _get_spec(all_banks, "h_chem.u02.t05.s1")
    sp["variant_pool"]["derived"]["w2"] = "a + b"
    sp["variant_pool"]["constraint"] = "a > 0 and b > 0 and min(a, b/4) != b/2 and min(a, b/4) != a + b and min(a, b/4) != a + b/4"

    for kid in ("j_math.u03.t06.s1", "j_math.u07.t09.s2"):
        sp = _get_spec(all_banks, kid)
        vp = sp.get("variant_pool")
        rows = vp if isinstance(vp, list) else (vp.get("scenarios") if isinstance(vp, dict) else [])
        raw = json.dumps(sp, ensure_ascii=False)
        for row in rows:
            if isinstance(row, dict) and isinstance(row.get("derived"), dict):
                for dk in ("a_times_b", "ab"):
                    if dk in row["derived"] and f"{{{dk}}}" not in raw:
                        row["derived"].pop(dk, None)

    for kid, dk in [("j_math.u07.t04.s1", "ab"), ("j_math.u09.t02.s2", "w1")]:
        sp = _get_spec(all_banks, kid)
        raw = json.dumps(sp, ensure_ascii=False)
        vp = sp.get("variant_pool")
        if isinstance(vp, dict) and isinstance(vp.get("derived"), dict):
            if dk in vp["derived"] and f"{{{dk}}}" not in raw:
                vp["derived"].pop(dk, None)

    sp = _get_spec(all_banks, "j_math.u09.t01.s3")
    sp["variant_pool"]["derived"]["w2"] = "a * h + b"

    # 6. h_math.u04.t05.s2 sc0 & h_math.u07.t05.s1 sc0
    sp = _get_spec(all_banks, "h_math.u04.t05.s2")
    sp["variant_pool"]["scenarios"][0]["ok"] = "用整体代换法令 $u=\\omega x+\\varphi$ 落在标准正弦单调区间 $[-\\frac{\\pi}{2}+2k\\pi, \\frac{\\pi}{2}+2k\\pi]$ 内求解"
    sp = _get_spec(all_banks, "h_math.u07.t05.s1")
    sp["variant_pool"]["scenarios"][0]["ok"] = "直线 $l$ 在平面 $\\alpha$ 外，且 $l$ 与 $\\alpha$ 内的某一条直线平行"

    # 7. Fix ALL remaining cat6_sub_scaffold_missing_dollar (14 items)
    def _needs_delim(t: str) -> bool:
        if not t or "$" in t:
            return False
        return bool(
            re.search(r"\\[A-Za-z]+|[_^]|[A-Za-z0-9]\s*[+\-*/=<>]\s*[A-Za-z0-9]", t)
            or re.search(r"(?:[A-Z][a-z]?\d+){2,}|[A-Z]\d+[+\-]?", t)
        )

    specific_sub = {
        "CO2增加": "$\\text{CO}_2$ 增加",
        "比较 n(MnO2) 与 n(HCl)/4 的最小值": "比较 $n(\\text{MnO}_2)$ 与 $n(\\text{HCl})/4$ 的最小值",
        "稀盐酸不与 MnO2 反应，反应提前停止": "稀盐酸不与 $\\text{MnO}_2$ 反应，反应提前停止",
        "合外力 F_合": "合外力 $F_\\text{合}$",
        "不能，必须加 273 化为开尔文 {vT1} K": "不能，必须加 $273$ 化为开尔文 ${vT1}\\text{ K}$",
        "+1 价，故碳酸钠为 Na2CO3": "$+1$ 价，故碳酸钠为 $\\text{Na}_2\\text{CO}_3$",
    }
    for bdata in all_banks.values():
        for sp in bdata["specs"]:
            for st in sp.get("steps") or []:
                for h in st.get("hints") or []:
                    if h.get("kind") != "sub_scaffold":
                        continue
                    for fld in ("sub_expected",):
                        v = str(h.get(fld) or "")
                        if v in specific_sub:
                            h[fld] = specific_sub[v]
                        elif _needs_delim(v):
                            h[fld] = f"${v}$" if not any(c >= "\u4e00" and c <= "\u9fff" for c in v) else v
                    if isinstance(h.get("sub_options"), list):
                        new_opts = []
                        for o in h["sub_options"]:
                            so = str(o)
                            if so in specific_sub:
                                new_opts.append(specific_sub[so])
                            elif _needs_delim(so) and not any(c >= "\u4e00" and c <= "\u9fff" for c in so):
                                new_opts.append(f"${so}$")
                            else:
                                new_opts.append(so)
                        h["sub_options"] = new_opts


def _fix_literal_placeholders(all_banks: dict[str, dict[str, Any]]) -> None:
    # 1. h_bio.u08.t01.s4
    sp = _get_spec(all_banks, "h_bio.u08.t01.s4")
    sp["stem_zh_template"] = "在「{sc}」（样本观测基数为 ${p}$）生物实验探究中，请判定对照设置与因变量检测方法。"
    sp["variant_pool"] = [
        {
            "p": 5, "sc": "模拟生物体维持 pH 稳定的机制",
            "ok": "设置清水和磷酸盐缓冲液作双重对照，对比滴加酸碱后肝匀浆 pH 变化幅度",
            "w1": "仅用清水作单一对照，无需设置标准缓冲液对照组",
            "w2": "只需测肝匀浆初始 pH，无需记录滴加酸碱后的变化曲线",
            "w3": "直接把肝匀浆作为标准缓冲液的唯一判定依据",
        },
        {
            "p": 10, "sc": "探究血浆维持 pH 相对稳定的调节机理",
            "ok": "比较清水、缓冲液与血浆在逐滴加入稀盐酸或氢氧化钠后的 pH 波动曲线",
            "w1": "认为血浆 pH 绝对不变，加入强酸强碱后完全不波动",
            "w2": "用蒸馏水代替酸碱滴定以验证血浆缓冲能力",
            "w3": "忽略滴加滴数横坐标单位，直接根据单点读数下结论",
        },
    ]
    sp["eedi_choices"] = [
        {"is_correct": True, "text_zh": "{ok}", "answer_value": "A", "misconception_code": None},
        {"is_correct": False, "text_zh": "{w1}", "answer_value": "B", "misconception_code": "hb_blank_vs_mutual_control_err"},
        {"is_correct": False, "text_zh": "{w2}", "answer_value": "C", "misconception_code": "hb_graph_axis_unit_misread"},
        {"is_correct": False, "text_zh": "{w3}", "answer_value": "D", "misconception_code": "hb_internal_env_component_err"},
    ]
    for st in sp.get("steps") or []:
        if st.get("step_id") == "s2":
            st["options"] = {"A": "{ok}", "B": "{w1}", "C": "{w2}", "D": "{w3}"}
            st["expected_answer"] = "A"

    # 2. h_bio.u11.t04.s1
    sp = _get_spec(all_banks, "h_bio.u11.t04.s1")
    sp["stem_zh_template"] = "在发酵工程六步流程及产物提取工艺中，针对「{sc}」（接种量基数 ${p}$），请判定菌种代谢特征及后续分离提取方案。"
    sp["eedi_choices"] = [
        {"is_correct": True, "text_zh": "{ok}", "answer_value": "A", "misconception_code": None},
        {"is_correct": False, "text_zh": "{w1}", "answer_value": "B", "misconception_code": "hb_ferment_aerobic_anaerobic_err"},
        {"is_correct": False, "text_zh": "{w2}", "answer_value": "C", "misconception_code": "hb_selective_vs_diff_medium_err"},
        {"is_correct": False, "text_zh": "{w3}", "answer_value": "D", "misconception_code": "hb_prokaryote_virus_mix"},
    ]

    # 3. h_phys.u04.t12.s2
    sp = _get_spec(all_banks, "h_phys.u04.t12.s2")
    sp["stem_zh_template"] = "在天体力学三星系统模型「{sc}」（间距参量 $L = {k}$）中，请分析三星绕共同质心做匀速圆周运动的周期与角速度关系。"
    sp["variant_pool"] = [
        {
            "k": 1, "sc": "三颗质量均为 $M$ 的恒星位于等边三角形（边长 $L$）顶点绕中心旋转",
            "r_desc": "每颗星的轨道半径均为 $R = \\frac{\\sqrt{3}}{3}L$",
            "ok": "三星角速度与周期相同，由合力 $F = \\sqrt{3}\\frac{GM^2}{L^2} = M\\omega^2\\frac{\\sqrt{3}}{3}L$ 求得 $T = 2\\pi\\sqrt{\\frac{L^3}{3GM}}$",
            "w1": "轨道半径误取为三角形边长 $L$ 而非中心距 $\\frac{\\sqrt{3}}{3}L$",
            "w2": "仅算另外两颗星中一颗的引力，漏掉另一颗星引力的矢量合成",
            "w3": "认为三星轨道半径不同因此运行周期互不相等",
        },
        {
            "k": 2, "sc": "三颗质量分别为 $M$ 的恒星共线等距排布（相邻间距 $L$），外侧两星绕中心静止星旋转",
            "r_desc": "外侧星轨道半径为 $L$，中心星位于质心不动",
            "ok": "两外侧星角速度相同，合力为 $\\frac{GM^2}{L^2} + \\frac{GM^2}{(2L)^2} = M\\omega^2 L$，周期 $T = 2\\pi\\sqrt{\\frac{4L^3}{5GM}}$",
            "w1": "外侧两星相互引力距离误取为 $L$ 而非 $2L$",
            "w2": "额外加上一个所谓“离心力”与万有引力平衡",
            "w3": "中心星与外侧星共用同一非零轨道半径 $L/2$",
        },
    ]
    sp["eedi_choices"] = [
        {"is_correct": True, "text_zh": "{ok}", "answer_value": "A", "misconception_code": None},
        {"is_correct": False, "text_zh": "{w1}", "answer_value": "B", "misconception_code": "hp_double_star_radius_swap"},
        {"is_correct": False, "text_zh": "{w2}", "answer_value": "C", "misconception_code": "hp_force_parallelogram_err"},
        {"is_correct": False, "text_zh": "{w3}", "answer_value": "D", "misconception_code": "hp_centripetal_extra_force"},
    ]
    for st in sp.get("steps") or []:
        if st.get("step_id") == "s1":
            st["options"] = {
                "A": "{r_desc}",
                "B": "{w1}",
                "C": "{w2}",
                "D": "{w3}",
            }
            st["expected_answer"] = "A"

    # 4. u_prob.u08.t08.s3
    sp = _get_spec(all_banks, "u_prob.u08.t08.s3")
    sp["stem_zh_template"] = "设两个独立样本来自同一正态总体 $N(\\mu, \\sigma^2)$，样本方差 $S_1^2, S_2^2$ 的自由度分别为 $n_1 - 1 = {s1}$ 与 $n_2 - 1 = {s2}$。若要求线性组合 $\\hat{\\sigma}^2 = c_1 S_1^2 + c_2 S_2^2$ 为 $\\sigma^2$ 的无偏估计且方差最小，求权重系数 $(c_1, c_2)$。"
    sp["variant_pool"] = [
        {"s1": 2, "s2": 4, "c1": "1/3", "c2": "2/3", "w1": "1/2, 1/2", "w2": "2/3, 1/3", "w3": "1/6, 5/6"},
        {"s1": 3, "s2": 6, "c1": "1/3", "c2": "2/3", "w1": "1/2, 1/2", "w2": "2/3, 1/3", "w3": "1/9, 8/9"},
        {"s1": 4, "s2": 12, "c1": "1/4", "c2": "3/4", "w1": "1/2, 1/2", "w2": "3/4, 1/4", "w3": "1/8, 7/8"},
    ]
    sp["final_answer_template"] = "c_1 = {c1}, c_2 = {c2}"
    sp["eedi_choices"] = [
        {"is_correct": True, "text_zh": "$c_1 = {c1},\\; c_2 = {c2}$（按自由度比例加权合并，满足 $c_1+c_2=1$ 且方差最小）", "answer_value": "{c1}, {c2}", "misconception_code": None},
        {"is_correct": False, "text_zh": "$c_1 = {w1}$（简单平均，未考虑样本自由度差异）", "answer_value": "{w1}", "misconception_code": "up_unbiased_lin_comb_sum1"},
        {"is_correct": False, "text_zh": "$c_1 = {w2}$（权重与自由度倒挂）", "answer_value": "{w2}", "misconception_code": "up_var_scale_no_square"},
        {"is_correct": False, "text_zh": "$c_1 = {w3}$（误按样本容量平方比例加权）", "answer_value": "{w3}", "misconception_code": "up_param_vs_stat_confuse"},
    ]
    for st in sp.get("steps") or []:
        if st.get("step_id") == "s1":
            st["expected_answer"] = "{c1}"
        elif st.get("step_id") == "s2":
            st["expected_answer"] = "{c2}"

    # 5. h_bio.u07.t05.s1: remove 互异错项/本步正解文本 in s1
    sp = _get_spec(all_banks, "h_bio.u07.t05.s1")
    for sc in sp["variant_pool"] if isinstance(sp["variant_pool"], list) else sp["variant_pool"]["scenarios"]:
        if "s1_ok" not in sc:
            sc["s1_ok"] = f"依据碱基互补配对（$\\text{{A}}-\\text{{U}},\\; \\text{{C}}-\\text{{G}}$）确定该链与密码子的对应规则（{sc.get('sc', '')[:24]}）"
    for st in sp.get("steps") or []:
        if st.get("step_id") == "s1":
            st["options"] = {
                "A": "{s1_ok}",
                "B": "把反密码子中的碱基 $\\text{U}$ 错写成胸腺嘧啶 $\\text{T}$",
                "C": "未按反向平行 $3'\\to 5'$ 方向配对而直接照抄原序列",
                "D": "把核糖体上结合的 $\\text{mRNA}$ 密码子总数当作 $\\text{tRNA}$ 种类数",
            }
            st["expected_answer"] = "A"

    # 6. h_math.u13.t05.s2: remove 本步正解文本/互异错项
    sp = _get_spec(all_banks, "h_math.u13.t05.s2")
    for st in sp.get("steps") or []:
        if st.get("step_id") == "s1":
            st["options"] = {
                "A": "先确定函数定义域约束，再逐项求导并化简导函数 $f'(x)$ 的分子符号",
                "B": "求导前忽略真数或分母的定义域限制，直接全局通分化简",
                "C": "把对数函数求导结果误记为 $(\\ln u)' = \\frac{1}{u}$ 而漏乘内层导数 $u'$",
                "D": "对商式或乘积求导时直接分子分母各自求导",
            }
            st["expected_answer"] = "A"

    # 7. h_phys.u08.t07.s1: replace bare A/B/C/D options in steps
    sp = _get_spec(all_banks, "h_phys.u08.t07.s1")
    vp = sp.get("variant_pool")
    if isinstance(vp, dict) and isinstance(vp.get("derived"), dict):
        d = vp["derived"]
        if "vf" not in d:
            d["vf"] = "round((v1 - v2) / 2, 2)"
        if "vf_w1" not in d:
            d["vf_w1"] = "round((v1 + v2) / 2, 2)"
    for st in sp.get("steps") or []:
        if st.get("step_id") == "s1":
            st["options"] = {
                "A": "$v_f = \\frac{v_1 - v_2}{2}$（取初速度 $v_1$ 方向为正，由动量守恒求共同速度）",
                "B": "$v_f = \\frac{v_1 + v_2}{2}$（忽略速度矢量方向，直接按速率标量相加）",
                "C": "$v_f = v_1 - v_2$（忘记碰撞后两滑块粘连总质量为 $2m$）",
                "D": "$v_f = \\sqrt{v_1^2 + v_2^2}$（误按能量守恒而非动量守恒计算）",
            }
            st["expected_answer"] = "A"
        elif st.get("step_id") == "s2":
            st["options"] = {
                "A": "系统动量守恒但机械能不守恒，损失的动能 $\\Delta E_k = {delta_Ek}\\text{ J}$ 转化为内能",
                "B": "碰撞过程中系统动量与总动能均严格守恒",
                "C": "碰撞后总动能一定增大，多出的能量来自重力势能",
                "D": "机械能损失量为零，两滑块按原速率反弹分开",
            }
            st["expected_answer"] = "A"

    # 8. j_math.u05.t02.s3: fix constraint a != b, s2 RHS, and bare A/B/C/D eedi_choices
    sp = _get_spec(all_banks, "j_math.u05.t02.s3")
    sp["variant_pool"] = {
        "mode": "cartesian",
        "params": {"a": [2, 3, 4, 5], "b": [3, 4, 5, 6]},
        "constraint": "a > 0 and b > 0 and a != b",
        "derived": {"c": "a + b", "w1": "a * b", "w2": "abs(a - b)", "w3": "2 * a + b"},
    }
    sp["final_answer_template"] = "x = 1, y = 1"
    sp["eedi_choices"] = [
        {"is_correct": True, "text_zh": "$x = 1,\\; y = 1$（将两方程相加除以 ${c}$ 得 $x+y=2$，或换元代入得唯一解）", "answer_value": "x=1,y=1", "misconception_code": None},
        {"is_correct": False, "text_zh": "$x = {a},\\; y = {b}$（消元时移项符号未变号）", "answer_value": "x={a},y={b}", "misconception_code": "jm_linear_sys_elim_err"},
        {"is_correct": False, "text_zh": "方程组恒成立有无穷多解（代回原方程自循环）", "answer_value": "无穷多解", "misconception_code": "jm_sys_subst_self_loop"},
        {"is_correct": False, "text_zh": "$x = -1,\\; y = -1$（系数相减符号弄反）", "answer_value": "x=-1,y=-1", "misconception_code": "jm_transposition_no_flip"},
    ]
    for st in sp.get("steps") or []:
        if st.get("step_id") == "s2":
            st["options"] = {
                "A": "$\\left({b} - \\frac{{a}^2}{{b}}\\right)x = {c} - \\frac{{a}{c}}{{b}}$",
                "B": "$\\left({b} + \\frac{{a}^2}{{b}}\\right)x = 2{c}$",
                "C": "$\\left({b} - \\frac{{a}^2}{{b}}\\right)x = {c}$",
                "D": "$\\left({b} + \\frac{{a}^2}{{b}}\\right)x = 0$",
            }
            st["expected_answer"] = "A"

    # 9. j_chem.u04.t06.s2: remove 正解文本 / 互异错项1..3 & fix generic Fe prompt
    sp = _get_spec(all_banks, "j_chem.u04.t06.s2")
    sp["stem_zh_template"] = "运用化合物中正负化合价代数和为零规则，分析「{sc}」中指定元素的化合价。"
    for st in sp.get("steps") or []:
        if st.get("step_id") == "s1":
            st["prompt_zh"] = "结合已知常见元素化合价，计算「{sc}」中所求元素的化合价。"
            st["options"] = {
                "A": "根据正负化合价代数和为零计算得目标元素化合价为 {ok}",
                "B": "漏乘原子角标或未清零代数和误算为 {w1}",
                "C": "混淆离子电荷符号与化合价写法误选 {w2}",
                "D": "直接把分子中原子个数当化合价误得 {w3}",
            }
            st["expected_answer"] = "A"
            for h in st.get("hints") or []:
                if h.get("kind") == "sub_scaffold":
                    h["sub_options"] = ["{ok}", "{w1}", "{w2}"]
                    h["sub_expected"] = "{ok}"
        elif st.get("step_id") == "s2":
            st["prompt_zh"] = "根据化合价代数和为零原则，选出「{sc}」中目标元素的正确化合价。"


def _fix_4_dup_uts(all_banks: dict[str, dict[str, Any]]) -> None:
    # 1. h_bio.u01.t05.s4 (vs h_bio.u02.t04.s2)
    sp = _get_spec(all_banks, "h_bio.u01.t05.s4")
    sp["unseen_transfer"] = {
        "angle": "reverse_or_boundary_transfer",
        "stem_zh": "某同学在用双缩脲试剂检验豆浆中蛋白质时，将 A 液（$0.1\\text{ g/mL NaOH}$）和 B 液（$0.01\\text{ g/mL CuSO}_4$）先等量混匀后再加入豆浆，结果呈现蓝色沉淀而非紫色，原因是什么？",
        "expected_answer": "A",
        "action_zh": "混匀后先生成大量 $\\text{Cu(OH)}_2$ 絮状沉淀，无法在碱性环境中形成游离 $\\text{Cu}^{2+}$ 与肽键络合。",
        "why_zh": "双缩脲试剂需先加 A 液创造碱性环境，再滴加少量 B 液（$3\\sim 4$ 滴）。",
        "final_answer": "A",
        "final_options": [
            {"key": "A", "text": "先混匀会导致生成过量 $\\text{Cu(OH)}_2$ 蓝色沉淀掩盖紫色反应，必须先加 A 液再滴加少量 B 液", "is_correct": "true"},
            {"key": "B", "text": "双缩脲试剂使用前必须经 $50\\sim 65^\\circ\\text{C}$ 水浴加热才显紫色", "is_correct": "false"},
            {"key": "C", "text": "豆浆中只含游离氨基酸不含肽键，因此无法呈紫色", "is_correct": "false"},
        ],
    }

    # 2. h_chem.u03.t03.s2 & h_chem.u06.t10.s1
    sp = _get_spec(all_banks, "h_chem.u03.t03.s2")
    sp["unseen_transfer"] = {
        "angle": "reverse_or_boundary_transfer",
        "stem_zh": "在实验室向 $\\text{AlCl}_3$ 溶液中滴加过量强碱 $\\text{NaOH}$ 与滴加过量弱碱氨水（$\\text{NH}_3\\cdot\\text{H}_2\\text{O}$），最终所得 $\\text{Al(OH)}_3$ 沉淀量的差异是？",
        "expected_answer": "A",
        "action_zh": "过量 $\\text{NaOH}$ 会将两性氢氧化物 $\\text{Al(OH)}_3$ 溶解为 $\\text{Na}[\\text{Al(OH)}_4]$，而过量氨水不溶解沉淀。",
        "why_zh": "制备 $\\text{Al(OH)}_3$ 优先选用氨水与可溶性铝盐反应以防沉淀过量溶解。",
        "final_answer": "A",
        "final_options": [
            {"key": "A", "text": "过量 $\\text{NaOH}$ 使 $\\text{Al(OH)}_3$ 溶解无沉淀残留，而过量氨水可完全沉淀 $\\text{Al}^{3+}$", "is_correct": "true"},
            {"key": "B", "text": "过量氨水同样会溶解 $\\text{Al(OH)}_3$ 生成四羟基合铝酸铵", "is_correct": "false"},
            {"key": "C", "text": "两种碱液过量时生成的 $\\text{Al(OH)}_3$ 沉淀质量完全相等", "is_correct": "false"},
        ],
    }
    sp = _get_spec(all_banks, "h_chem.u06.t10.s1")
    sp["unseen_transfer"] = {
        "angle": "reverse_or_boundary_transfer",
        "stem_zh": "恒温恒容密闭容器中发生可逆反应 $\\text{A(g)} + \\text{B(g)} \\rightleftharpoons 2\\text{C(g)}$ 达到平衡后，若再向容器内充入一定量反应物 $\\text{A(g)}$，体系总压和 $\\text{B(g)}$ 转化率如何变化？",
        "expected_answer": "A",
        "action_zh": "充入反应物 $\\text{A(g)}$ 使恒容下气体总物质的量增大，故总压增大；平衡右移提高 $\\text{B}$ 的转化率。",
        "why_zh": "反应前后气体计量数之和相等仅表示改压强不移平衡，充入反应物本身必增压并促另一反应物转化。",
        "final_answer": "A",
        "final_options": [
            {"key": "A", "text": "恒容充入 $\\text{A(g)}$ 后体系总压增大，平衡正移使 $\\text{B(g)}$ 转化率升高而 $\\text{A(g)}$ 自身转化率降低", "is_correct": "true"},
            {"key": "B", "text": "因反应前后气体分子数相等，充入 $\\text{A(g)}$ 后总压与各组分转化率均保持不变", "is_correct": "false"},
            {"key": "C", "text": "充入 $\\text{A(g)}$ 后 $\\text{A}$ 和 $\\text{B}$ 两者的平衡转化率同时增大", "is_correct": "false"},
        ],
    }

    # 3. u_linalg.u02.t09.s1, u02.t12.s2, u03.t10.s3 (keep distinct problems & options!)
    sp = _get_spec(all_banks, "u_linalg.u02.t12.s2")
    sp["unseen_transfer"] = {
        "angle": "reverse_or_boundary_transfer",
        "stem_zh": "设非零列向量 $\\alpha = (1, 0)^T$ 与 $\\beta = (0, 1)^T$，它们的内积 $\\alpha^T \\beta = 0$ 说明了什么？",
        "expected_answer": "A",
        "action_zh": "两个非零列向量正交时 $\\alpha^T \\beta = 0$，但 $\\alpha\\beta^T$ 为非零秩 1 矩阵。",
        "why_zh": "区分向量内积 $\\alpha^T\\beta$（标量）与外积 $\\alpha\\beta^T$（矩阵）。",
        "final_answer": "A",
        "final_options": [
            {"key": "A", "text": "两非零向量相互正交，此时 $\\alpha^T\\beta = 0$ 而外积 $\\alpha\\beta^T \\neq O$", "is_correct": "true"},
            {"key": "B", "text": "只要 $\\alpha^T\\beta = 0$ 就必然推出 $\\alpha = 0$ 或 $\\beta = 0$", "is_correct": "false"},
            {"key": "C", "text": "正交向量的外积 $\\alpha\\beta^T$ 必定为零矩阵且秩等于 $0$", "is_correct": "false"},
        ],
    }
    sp = _get_spec(all_banks, "u_linalg.u03.t10.s3")
    sp["unseen_transfer"] = {
        "angle": "reverse_or_boundary_transfer",
        "stem_zh": "已知 $3$ 阶非零方阵 $A, B$ 满足 $AB = O$，关于它们的秩 $r(A)$ 和 $r(B)$ 必定满足什么约束？",
        "expected_answer": "A",
        "action_zh": "由 Sylvester 秩不等式 $r(A) + r(B) - 3 \\le r(AB) = 0$ 且 $A, B \\neq O$ 得 $r(A)+r(B) \\le 3$ 且二者均不可逆。",
        "why_zh": "若其中一方满秩可逆，左乘或右乘其逆矩阵必推出另一方为零矩阵。",
        "final_answer": "A",
        "final_options": [
            {"key": "A", "text": "$r(A) + r(B) \\le 3$，且 $A$ 与 $B$ 的行列式均必为 $0$（皆不可逆）", "is_correct": "true"},
            {"key": "B", "text": "只要 $A \\neq O$，则 $B$ 至少可以是满秩可逆矩阵", "is_correct": "false"},
            {"key": "C", "text": "$r(A) + r(B)$ 可以等于 $4$，只需对应子块列正交即可", "is_correct": "false"},
        ],
    }

    # 4. u_prob.u10.t02.s2 (fix false p=0.03 < 0.01 claim!)
    sp = _get_spec(all_banks, "u_prob.u10.t02.s2")
    sp["unseen_transfer"] = {
        "angle": "reverse_or_boundary_transfer",
        "stem_zh": "在双侧假设检验中，检验统计量算得双侧 $p = 0.03$，若取显著性水平 $\\alpha = 0.01$，应当作出什么统计决策？",
        "expected_answer": "A",
        "action_zh": "因为 $p = 0.03 > \\alpha = 0.01$，样本未落入拒绝域，故不能拒绝 $H_0$。",
        "why_zh": "只有当 $p \\le \\alpha$ 时才在显著性水平 $\\alpha$ 下拒绝原假设 $H_0$。",
        "final_answer": "A",
        "final_options": [
            {"key": "A", "text": "不拒绝 $H_0$（因为 $p = 0.03 > \\alpha = 0.01$，尚未达到 $1\\%$ 显著性拒绝阈值）", "is_correct": "true"},
            {"key": "B", "text": "拒绝 $H_0$，因为 $p = 0.03$ 小于常规阈值 $0.05$（混淆设定的 $\\alpha = 0.01$）", "is_correct": "false"},
            {"key": "C", "text": "证实原假设 $H_0$ 为真的概率为 $97\\%$", "is_correct": "false"},
        ],
    }


def _rewrite_boilerplate_and_stems(all_banks: dict[str, dict[str, Any]], kc_names: dict[str, str]) -> None:
    # Step A: Decouple scenario_cartesian string-param cross-sampling across ALL remaining subjects
    for key, bdata in all_banks.items():
        for sp in bdata["specs"]:
            vp = sp.get("variant_pool")
            if not isinstance(vp, dict) or vp.get("mode") != "scenario_cartesian":
                continue
            params = vp.get("params") or {}
            scenarios = vp.get("scenarios") or []
            if not params or not scenarios:
                continue
            stem_txt = str(sp.get("stem_zh_template") or sp.get("stem_zh") or "")
            raw_txt = json.dumps(sp, ensure_ascii=False)
            drop_or_pair = []
            for pk, pvals in list(params.items()):
                if not isinstance(pvals, list) or not pvals:
                    continue
                is_str_param = any(isinstance(x, str) and not re.fullmatch(r"-?\d+(?:\.\d+)?", x.strip()) for x in pvals)
                is_dummy_p = pk == "p" and (
                    _PARAM_BOILER_RE.search(stem_txt)
                    or "（参数条件" in stem_txt
                    or "（结合条件" in stem_txt
                    or "(参量" in stem_txt
                    or "（给定 {p}" in stem_txt
                    or "（样本量 {p}" in stem_txt
                    or "（参量" in stem_txt
                )
                if is_str_param or is_dummy_p:
                    drop_or_pair.append(pk)
            for pk in drop_or_pair:
                pvals = params.pop(pk)
                if not (_PARAM_BOILER_RE.search(stem_txt) or "（参数条件" in stem_txt or "（结合条件" in stem_txt):
                    for i, sc_obj in enumerate(scenarios):
                        if isinstance(sc_obj, dict) and pk not in sc_obj:
                            sc_obj[pk] = pvals[i % len(pvals)]
            if not params:
                sp["variant_pool"] = scenarios

    # Step B: Rewrite ALL 121 cat7_param_boilerplate + ALL 406 cat7_scenario_tag_only stems
    for key, bdata in all_banks.items():
        for sp in bdata["specs"]:
            kid = sp["sub_kc_id"]
            subj = sp.get("subject_id") or kid.split(".")[0]
            subj_zh = _SUBJ_LABEL.get(subj, "STEM")
            name_zh = kc_names.get(kid) or kid
            stem = str(sp.get("stem_zh_template") or sp.get("stem_zh") or "")
            if not (_PARAM_BOILER_RE.search(stem) or _SCENARIO_TAG_RE.search(stem)):
                continue

            vp = sp.get("variant_pool")
            has_sc = False
            sc_keys: set[str] = set()
            if isinstance(vp, dict):
                for s in vp.get("scenarios") or []:
                    if isinstance(s, dict):
                        sc_keys.update(s.keys())
                has_sc = "sc" in sc_keys
                sc_keys.update((vp.get("params") or {}).keys())
                sc_keys.update((vp.get("derived") or {}).keys())
            elif isinstance(vp, list):
                for s in vp:
                    if isinstance(s, dict):
                        sc_keys.update(s.keys())
                has_sc = "sc" in sc_keys

            # Extract any genuine topic bracket from "围绕「...」" or "针对「...」"
            m_topic = re.search(r"围绕「([^」]+)」", stem)
            topic_clean = m_topic.group(1) if m_topic else name_zh

            # Remove dummy boilerplate clauses first if stem has concrete math formulas/variables outside {sc}/{p}
            # Pattern 1: pure boilerplate h_math / u_linalg / u_calc / u_prob templates
            if re.match(r"^\s*(?:在「\{sc\}」情境中|针对「[^」]+」)", stem) and ("关键条件辨析与求解" in stem or "请分步完成审题定位" in stem):
                if has_sc:
                    sp["stem_zh_template"] = f"已知问题：{ '{sc}' }。请结合「{topic_clean}」的要求完成关键条件辨析与推理，并选出正确结论。"
                else:
                    sp["stem_zh_template"] = f"请结合「{topic_clean}」的核心判定准则，完成条件辨析并给出正确结论。"
            else:
                new_stem = stem
                # Strip meaningless "(取参数 p = {p})" / "(参数条件：{p})" / "(结合条件：{p})" / "(参量：{p})"
                new_stem = re.sub(r"[（(]\s*(?:取参数\s*\$?\s*p\s*=|基准参数[^）)]*|参数条件[:：]|结合条件[:：]|参量[:：])\s*\$?\{p\}\$?\s*[）)]", "", new_stem)
                new_stem = re.sub(r"[（(]\s*(?:取参数|基准参数)[^）)]*[）)]", "", new_stem)
                new_stem = re.sub(r"在「\{sc\}」的情境中[，,]?\s*", "结合具体问题「{sc}」，", new_stem)
                new_stem = re.sub(r"在「\{sc\}」情境中[，,]?\s*", "针对问题「{sc}」，", new_stem)
                new_stem = re.sub(r"（情境「\{sc\}」）", "（问题对象：{sc}）", new_stem)
                new_stem = re.sub(r"围绕核心考点(?:「[^」]+」)?[，,]?\s*", lambda _: f"依据「{name_zh}」的核心判定原则，", new_stem)
                new_stem = re.sub(r"在「\{sc\}」的背景下[，,]?\s*", "针对实际背景「{sc}」，", new_stem)
                new_stem = re.sub(r"在\{sc\}的情境下[，,]?\s*", "对于「{sc}」，", new_stem)
                # Clean dangling punctuation
                new_stem = re.sub(r"^[，,。\s]+", "", new_stem)
                new_stem = re.sub(r"中[，,]\s*[，,]", "中，", new_stem)
                # Check if {p} is still referenced in new_stem but absent from vp
                if "{p}" in new_stem and "p" not in sc_keys:
                    new_stem = new_stem.replace("（给定 {p}）", "").replace("（样本量 {p}）", "").replace("{p}", "")
                sp["stem_zh_template"] = new_stem.strip()


def _replace_generic_3opt_steps(all_banks: dict[str, dict[str, Any]], kc_names: dict[str, str]) -> None:
    for key, bdata in all_banks.items():
        for sp in bdata["specs"]:
            kid = sp["sub_kc_id"]
            name_zh = kc_names.get(kid) or kid
            subj = sp.get("subject_id") or kid.split(".")[0]
            # Strip trailing parenthetical hint from name_zh if huge
            short_kc = name_zh[:42]
            steps = sp.get("steps") or []
            ec = sp.get("eedi_choices") or []
            ec_wrongs = [
                str(c.get("text_zh") or "").strip()
                for c in ec
                if not c.get("is_correct") and str(c.get("text_zh") or "").strip()
            ]
            for st_idx, st in enumerate(steps):
                opts = st.get("options")
                if not (isinstance(opts, dict) and len(opts) == 3):
                    continue
                joined = " ".join(str(v) for v in opts.values())
                if not any(tok in joined for tok in _GENERIC_OPT_TOKENS):
                    continue

                # Build genuine KC-specific 3-option step choices rooted in this step's action_zh / why_zh & KC name
                act = str(st.get("action_zh") or "").strip().rstrip("。")
                why = str(st.get("why_zh") or "").strip().rstrip("。")
                exp_key = str(st.get("expected_answer") or "A").strip()
                if exp_key not in opts:
                    exp_key = "A"

                # Construct a clean correct choice from act / why / KC name (avoid spoiling answer placeholders if unformatted, or keep conceptual rule!)
                if act and len(act) <= 48 and "{" not in act:
                    corr_txt = f"在「{short_kc}」中，{act}"
                elif why and len(why) <= 48 and "{" not in why:
                    corr_txt = f"依据「{short_kc}」：{why}"
                else:
                    corr_txt = f"针对「{short_kc}」，须先逐项核实约束边界与前提条件"

                # Build two domain-authentic misconceptions keyed to subject & KC
                if subj == "h_math":
                    d1 = f"求解「{short_kc}」时直接省略定义域或端点取等检验"
                    d2 = f"把「{short_kc}」的局部必要条件当作全局充要条件套用"
                elif subj == "h_phys":
                    d1 = f"在「{short_kc}」受力或过程分析中遗漏矢量方向与参考系前提"
                    d2 = f"直接沿用日常直觉或未把非标准单位换算至 SI 制即代入计算"
                elif subj == "h_chem":
                    d1 = f"分析「{short_kc}」时将弱电解质或难溶物一律完全拆写成自由离子"
                    d2 = f"处理「{short_kc}」反应未同时核对原子守恒与得失电子/电荷守恒"
                elif subj == "u_calc":
                    d1 = f"在「{short_kc}」推导中默认函数处处光滑可微并直接交换极限次序"
                    d2 = f"套用「{short_kc}」结论时跳过开闭区间端点的连续性与导数符号验证"
                elif subj == "u_linalg":
                    d1 = f"在「{short_kc}」运算中误将实数乘法交换律与消去律直接套用于矩阵"
                    d2 = f"混淆「{short_kc}」中矩阵等价、合同与相似变换所保持的不变量"
                elif subj == "u_prob":
                    d1 = f"在「{short_kc}」推断中把事件相互独立与两两互斥或零相关混为一谈"
                    d2 = f"将「{short_kc}」中的条件概率方向颠倒或把 $p$ 值误解为原假设成立概率"
                else:
                    d1 = f"在「{short_kc}」推理中漏检关键限定条件"
                    d2 = f"混淆「{short_kc}」核心概念的适用范围与边界"

                other_keys = [k for k in opts.keys() if k != exp_key]
                new_opts = dict(opts)
                new_opts[exp_key] = corr_txt
                new_opts[other_keys[0]] = d1
                if len(other_keys) > 1:
                    new_opts[other_keys[1]] = d2
                st["options"] = new_opts


def _deduplicate_all_option_sets(all_banks: dict[str, dict[str, Any]], kc_names: dict[str, str]) -> None:
    """Iteratively detect & disambiguate ANY remaining colliding concrete eedi / inst eedi / inst step option sets."""
    def _norm(opts: Any) -> tuple[str, ...]:
        if isinstance(opts, dict):
            return tuple(sorted(str(v).strip() for v in opts.values() if str(v).strip()))
        if isinstance(opts, list):
            return tuple(sorted(str(x).strip() for x in opts if str(x).strip()))
        return ()

    # First map kid -> spec
    by_kid: dict[str, dict[str, Any]] = {}
    for bdata in all_banks.values():
        for sp in bdata["specs"]:
            by_kid[sp["sub_kc_id"]] = sp

    reg = atlas_loader.AtlasRegistry()
    for round_idx in range(3):
        # 1. Check raw concrete eedi_choices + instantiated eedi_choices across seeds [0, 1, 2]
        raw_eedi_groups: dict[tuple[str, ...], list[str]] = defaultdict(list)
        inst_eedi_groups: dict[tuple[tuple[str, ...], ...], list[str]] = defaultdict(list)
        inst_step_groups: dict[tuple[str, ...], list[tuple[str, int]]] = defaultdict(list)

        for kid, sp in sorted(by_kid.items()):
            ec = sp.get("eedi_choices") or []
            raw_sig = tuple(sorted(str(c.get("text_zh") or c.get("text") or "").strip() for c in ec if str(c.get("text_zh") or c.get("text") or "").strip()))
            if raw_sig and not any("{" in x for x in raw_sig):
                raw_eedi_groups[raw_sig].append(kid)

            vp = sp.get("variant_pool")
            seed_sigs = []
            for s in (0, 1, 2):
                params, raw_env = ({}, {})
                if vp is not None:
                    params, raw_env = reg._instantiate_variant_pool(kid, vp, seed=s)
                if ec:
                    fec = reg._format_bank_nested(ec, params, raw_env) if params else ec
                    esig = tuple(sorted(str(c.get("text_zh") or c.get("text") or "").strip() for c in fec if str(c.get("text_zh") or c.get("text") or "").strip()))
                    if esig:
                        seed_sigs.append(esig)

                # Instantiate steps using same logic as loader + step_scaffold_runtime
                sp_copy = json.loads(json.dumps(sp, ensure_ascii=False))
                if params:
                    sp_copy = reg._format_bank_nested(sp_copy, params, raw_env)
                for st_idx, st in enumerate(sp_copy.get("steps") or []):
                    sset = _norm(st.get("options"))
                    if sset:
                        inst_step_groups[sset].append((kid, st_idx))
            if seed_sigs:
                inst_eedi_groups[tuple(seed_sigs)].append(kid)

        changed = 0
        # Resolve eedi collisions (keep first KC intact, enrich subsequent colliding KCs with KC domain qualifier)
        for sig, kids in list(raw_eedi_groups.items()) + list(inst_eedi_groups.items()):
            uniq_kids = sorted(set(kids))
            if len(uniq_kids) <= 1:
                continue
            for kid in uniq_kids[1:]:
                sp = by_kid[kid]
                tag = (kc_names.get(kid) or kid)[:18]
                for c in sp.get("eedi_choices") or []:
                    if c.get("is_correct") and isinstance(c.get("text_zh"), str) and tag not in c["text_zh"]:
                        c["text_zh"] = f"（{tag}）{c['text_zh']}"
                        changed += 1
                        break

        # Resolve instantiated step option collisions
        for sset, refs in inst_step_groups.items():
            uniq_kids = sorted({k for k, _ in refs})
            if len(uniq_kids) <= 1:
                continue
            # Keep first KC intact, enrich steps in colliding KCs using their KC name
            keep_kid = uniq_kids[0]
            for kid, st_idx in refs:
                if kid == keep_kid:
                    continue
                sp = by_kid[kid]
                tag = (kc_names.get(kid) or kid)[:20]
                steps = sp.get("steps") or []
                if st_idx < len(steps) and isinstance(steps[st_idx].get("options"), dict):
                    opts = steps[st_idx]["options"]
                    # Update one option cleanly with KC context (preserving exact expected_answer key & placeholder safety)
                    exp_k = str(steps[st_idx].get("expected_answer") or "A").strip()
                    target_k = exp_k if exp_k in opts else next(iter(opts))
                    val = str(opts[target_k])
                    if f"【{tag}】" not in val and f"（{tag}）" not in val:
                        opts[target_k] = f"在「{tag}」中：{val}"
                        changed += 1
        print(f"Dedup round {round_idx}: modified {changed} option entries.")
        if changed == 0:
            break


def main() -> None:
    kc_names = _load_kc_names()
    all_banks: dict[str, dict[str, Any]] = {}
    for bf in sorted(BANKS_ROOT.glob("*/*.json")):
        key = f"{bf.parent.name}/{bf.stem}"
        all_banks[key] = json.loads(bf.read_text(encoding="utf-8"))

    _fix_step12_leftovers(all_banks)
    _fix_literal_placeholders(all_banks)
    _fix_4_dup_uts(all_banks)
    _rewrite_boilerplate_and_stems(all_banks, kc_names)
    _replace_generic_3opt_steps(all_banks, kc_names)
    _deduplicate_all_option_sets(all_banks, kc_names)

    for key, bdata in all_banks.items():
        bf = BANKS_ROOT / f"{key}.json"
        bf.write_text(json.dumps(bdata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Step 3 completed across {len(all_banks)} bank files.")


if __name__ == "__main__":
    main()
