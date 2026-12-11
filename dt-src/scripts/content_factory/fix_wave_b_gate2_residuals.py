"""Fix Gate 2 Challenger E2-1 (j_math.u11.t12.s2) and E2-2 (residual '基准参数' boilerplate)."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

BANKS = Path(__file__).resolve().parents[2] / "deeptutor" / "learning" / "atlas" / "banks"


def _fmt_poly_terms(terms: list[tuple[int, str]]) -> str:
    parts: list[str] = []
    for coef, var in terms:
        if coef == 0:
            continue
        sign = "-" if coef < 0 else "+"
        mag = abs(coef)
        if var:
            body = var if mag == 1 else f"{mag}{var}"
        else:
            body = str(mag)
        if not parts:
            parts.append(f"-{body}" if sign == "-" else body)
        else:
            parts.append(f" {sign} {body}")
    return "".join(parts) or "0"


def _build_j_math_u11_t12_s2_scenarios() -> list[dict[str, Any]]:
    # (a, r_min, r_max, d, e) with r_min < r_max, r_min + r_max != 0, distinct roots
    specs = [
        (-1, -1, 3, 1, 1),
        (1, -2, 1, 2, -1),
        (-1, 0, 3, 1, 2),
        (1, -1, 2, -1, 1),
        (-1, -2, 4, 2, 1),
        (1, 1, 3, 1, -2),
        (-1, -3, 1, -1, 2),
        (1, -1, 4, 2, 1),
        (-1, 1, 4, 1, -1),
        (1, -3, 2, 1, 2),
        (-1, -2, 3, -2, 1),
        (1, 0, 2, 3, -1),
        (-1, -1, 4, 2, -2),
        (1, -2, 3, -1, 2),
        (-1, -3, 2, 1, 1),
        (1, 1, 4, 2, -1),
    ]
    rows: list[dict[str, Any]] = []
    for a, r_min, r_max, d, e in specs:
        assert r_min < r_max
        assert r_min + r_max != 0
        b = d - a * (r_min + r_max)
        c = e + a * r_min * r_max
        # Verify intersection equation a*x^2 + (b-d)*x + (c-e) == 0 at r_min, r_max
        assert a * r_min * r_min + b * r_min + c == d * r_min + e
        assert a * r_max * r_max + b * r_max + c == d * r_max + e

        parabola_rhs = _fmt_poly_terms([(a, "x^2"), (b, "x"), (c, "")])
        line_rhs = _fmt_poly_terms([(d, "x"), (e, "")])
        diff_lhs = _fmt_poly_terms([(a, "x^2"), (b - d, "x"), (c - e, "")])

        wrong_r1 = -r_max
        wrong_r2 = -r_min
        assert (wrong_r1, wrong_r2) != (r_min, r_max)

        if a > 0:
            sol_set = f"x < {r_min} 或 x > {r_max}"
            sol_set_tex = f"x < {r_min} \\text{{ 或 }} x > {r_max}"
            wrong_flip_set = f"{r_min} < x < {r_max}"
            wrong_flip_set_tex = f"{r_min} < x < {r_max}"
            closed_sol_set = f"x \\le {r_min} 或 x \\ge {r_max}"
            closed_sol_set_tex = f"x \\le {r_min} \\text{{ 或 }} x \\ge {r_max}"
            wrong_neg_set = f"x < {wrong_r1} 或 x > {wrong_r2}"
            wrong_neg_set_tex = f"x < {wrong_r1} \\text{{ 或 }} x > {wrong_r2}"
            wrong_neg_closed = f"x \\le {wrong_r1} 或 x \\ge {wrong_r2}"
            wrong_neg_closed_tex = f"x \\le {wrong_r1} \\text{{ 或 }} x \\ge {wrong_r2}"
            dir_desc = "抛物线开口向上，图像在直线上方的 $x$ 范围为两交点外侧"
        else:
            sol_set = f"{r_min} < x < {r_max}"
            sol_set_tex = f"{r_min} < x < {r_max}"
            wrong_flip_set = f"x < {r_min} 或 x > {r_max}"
            wrong_flip_set_tex = f"x < {r_min} \\text{{ 或 }} x > {r_max}"
            closed_sol_set = f"{r_min} \\le x \\le {r_max}"
            closed_sol_set_tex = f"{r_min} \\le x \\le {r_max}"
            wrong_neg_set = f"{wrong_r1} < x < {wrong_r2}"
            wrong_neg_set_tex = f"{wrong_r1} < x < {wrong_r2}"
            wrong_neg_closed = f"{wrong_r1} \\le x \\le {wrong_r2}"
            wrong_neg_closed_tex = f"{wrong_r1} \\le x \\le {wrong_r2}"
            dir_desc = "抛物线开口向下，图像在直线上方的 $x$ 范围为两交点之间"

        rows.append(
            {
                "a": a,
                "b": b,
                "c": c,
                "d": d,
                "e": e,
                "r_min": r_min,
                "r_max": r_max,
                "wrong_r1": wrong_r1,
                "wrong_r2": wrong_r2,
                "parabola_rhs": parabola_rhs,
                "line_rhs": line_rhs,
                "diff_lhs": diff_lhs,
                "sol_set": sol_set,
                "sol_set_tex": sol_set_tex,
                "wrong_flip_set": wrong_flip_set,
                "wrong_flip_set_tex": wrong_flip_set_tex,
                "closed_sol_set": closed_sol_set,
                "closed_sol_set_tex": closed_sol_set_tex,
                "wrong_neg_set": wrong_neg_set,
                "wrong_neg_set_tex": wrong_neg_set_tex,
                "wrong_neg_closed": wrong_neg_closed,
                "wrong_neg_closed_tex": wrong_neg_closed_tex,
                "dir_desc": dir_desc,
            }
        )
    return rows


def fix_j_math_u11_t12_s2() -> None:
    p = BANKS / "j_math/u11.json"
    d = json.loads(p.read_text(encoding="utf-8"))
    for sp in d["specs"]:
        if sp["sub_kc_id"] != "j_math.u11.t12.s2":
            continue
        sp["recommended_variant_mode"] = "list"
        sp["variant_pool"] = _build_j_math_u11_t12_s2_scenarios()
        sp["stem_zh_template"] = (
            "给定抛物线 $y={parabola_rhs}$ 和直线 $y={line_rhs}$，请根据图像确定不等式 "
            "$\\textstyle {parabola_rhs}>{line_rhs}$ 的解集。"
        )
        sp["final_answer_template"] = "{sol_set}"
        sp["steps"] = [
            {
                "step_id": "s1",
                "kc_id": "j_math.u11.t12.s2",
                "answer_type": "symbolic",
                "prompt_zh": "求抛物线 $y={parabola_rhs}$ 与直线 $y={line_rhs}$ 交点的横坐标。",
                "action_zh": "联立方程 $\\textstyle {diff_lhs}=0$，解得 $x={r_min},{r_max}$。",
                "why_zh": "两函数图像交点的横坐标即为方程 $\\textstyle {parabola_rhs}={line_rhs}$ 的实数根。",
                "expected_answer": "x={r_min},{r_max}",
                "checker": "check_ineq_system",
                "distractor_misconceptions": {
                    "x={wrong_r1},{wrong_r2}": "jm_quad_inter_x_delta_mix"
                },
                "hints": [
                    {
                        "level": 1,
                        "kind": "text_hint",
                        "text_zh": "令 $\\textstyle {parabola_rhs}={line_rhs}$ 并移项化为 $\\textstyle {diff_lhs}=0$ 求解。",
                        "prompt_zh": "令 $\\textstyle {parabola_rhs}={line_rhs}$ 并移项化为 $\\textstyle {diff_lhs}=0$ 求解。",
                    },
                    {
                        "level": 2,
                        "kind": "sub_scaffold",
                        "text_zh": "求解交点横坐标方程 $\\textstyle {diff_lhs}=0$ 的根。",
                        "sub_answer_type": "symbolic",
                        "sub_expected": "x={r_min},{r_max}",
                        "sub_checker": "check_ineq_system",
                        "prompt_zh": "求解交点横坐标方程 $\\textstyle {diff_lhs}=0$ 的根。",
                    },
                    {
                        "level": 3,
                        "kind": "worked_step",
                        "text_zh": "联立方程 $\\textstyle {diff_lhs}=0$，解得 $x={r_min},{r_max}$。",
                        "prompt_zh": "联立方程 $\\textstyle {diff_lhs}=0$，解得 $x={r_min},{r_max}$。",
                    },
                ],
                "step_index": 1,
            },
            {
                "step_id": "s2",
                "kc_id": "j_math.u11.t12.s2",
                "answer_type": "symbolic",
                "prompt_zh": "根据抛物线 $y={parabola_rhs}$ 与直线 $y={line_rhs}$ 的图像，确定不等式 $\\textstyle {parabola_rhs}>{line_rhs}$ 的解集。",
                "action_zh": "观察图像，{dir_desc}，即 $\\textstyle {sol_set_tex}$。",
                "why_zh": "抛物线在直线上方的 $x$ 范围即为不等式 $\\textstyle {parabola_rhs}>{line_rhs}$ 的解集。",
                "expected_answer": "{sol_set}",
                "checker": "check_ineq_system",
                "distractor_misconceptions": {
                    "{wrong_flip_set}": "jm_linear_ineq_graph_region",
                    "{closed_sol_set}": "jm_ineq_endpt_open_closed",
                },
                "hints": [
                    {
                        "level": 1,
                        "kind": "text_hint",
                        "text_zh": "结合二次项系数 $a={a}$ 的开口方向，观察抛物线在直线上方的 $x$ 范围。",
                        "prompt_zh": "结合二次项系数 $a={a}$ 的开口方向，观察抛物线在直线上方的 $x$ 范围。",
                    },
                    {
                        "level": 2,
                        "kind": "sub_scaffold",
                        "text_zh": "确定抛物线在直线上方的 $x$ 范围。",
                        "sub_answer_type": "symbolic",
                        "sub_expected": "{sol_set}",
                        "sub_checker": "check_ineq_system",
                        "prompt_zh": "确定抛物线在直线上方的 $x$ 范围。",
                    },
                    {
                        "level": 3,
                        "kind": "worked_step",
                        "text_zh": "观察图像，{dir_desc}，即 $\\textstyle {sol_set_tex}$。",
                        "prompt_zh": "观察图像，{dir_desc}，即 $\\textstyle {sol_set_tex}$。",
                    },
                ],
                "step_index": 2,
            },
        ]
        sp["eedi_choices"] = [
            {
                "is_correct": True,
                "text_zh": "$\\textstyle {sol_set_tex}$",
                "answer_value": "{sol_set}",
                "misconception_code": None,
            },
            {
                "is_correct": False,
                "text_zh": "$\\textstyle {wrong_flip_set_tex}$",
                "answer_value": "{wrong_flip_set}",
                "misconception_code": "jm_linear_ineq_graph_region",
            },
            {
                "is_correct": False,
                "text_zh": "$\\textstyle {closed_sol_set_tex}$",
                "answer_value": "{closed_sol_set}",
                "misconception_code": "jm_ineq_endpt_open_closed",
            },
            {
                "is_correct": False,
                "text_zh": "$\\textstyle {wrong_neg_set_tex}$",
                "answer_value": "{wrong_neg_set}",
                "misconception_code": "jm_quad_inter_x_delta_mix",
            },
        ]
        ut = sp["unseen_transfer"]
        ut["stem_zh"] = (
            "已知抛物线 $y=-x^2+2x+3$ 与直线 $y=x+1$ 的图像，若抛物线在直线下方的 $x$ 范围为 "
            "$x < -1$ 或 $x > 2$，请确定不等式 $-x^2+2x+3 < x+1$ 的解集。"
        )
        ut["expected_answer"] = "x < -1 或 x > 2"
        ut["action_zh"] = "观察图像，确定抛物线在直线下方的 $x$ 范围为 $x < -1$ 或 $x > 2$。"
        ut["why_zh"] = "抛物线在直线下方的 $x$ 范围即为不等式 $-x^2+2x+3 < x+1$ 的解集。"
        ut["final_answer"] = "x < -1 或 x > 2"
        ut["steps"][0]["action_zh"] = ut["action_zh"]
        ut["steps"][0]["why_zh"] = ut["why_zh"]
        ut["steps"][0]["hints"][2]["prompt_zh"] = f"核心原理：{ut['why_zh']}"
        ut["steps"][0]["options"]["A"] = ut["why_zh"]
        ut["steps"][1]["action_zh"] = ut["action_zh"]
        ut["steps"][1]["why_zh"] = ut["why_zh"]
        ut["steps"][1]["expected_answer"] = "x < -1 或 x > 2"
        ut["steps"][1]["hints"][2]["prompt_zh"] = (
            "观察图像，确定抛物线在直线下方的 $x$ 范围为 $x < -1$ 或 $x > 2$。最终结果为 $x < -1$ 或 $x > 2$。"
        )
        break
    p.write_text(json.dumps(d, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("Fixed j_math.u11.t12.s2 in j_math/u11.json")


def _clean_param_boilerplate_str(s: str, kid: str) -> str:
    if "基准参数" not in s and not re.search(r"(?<![提取选])取参数", s):
        return s
    out = s
    # 1. Strip parenthetical （基准参数 ...） anywhere
    out = re.sub(r"（基准参数\s*[^）]*）", "", out)
    # 2. Specific contextual rewrites where 基准参数 was part of clause
    if kid == "h_math.u09.t08.s3":
        out = out.replace("和基准参数 $p$", "与已知几何边角条件")
    elif kid == "h_math.u04.t07.s2":
        out = out.replace("基准参数中包含哪些常见的三角函数？", "该三角恒等式中包含哪些常见的三角函数？")
        out = out.replace("确定基准参数中的三角函数类型。", "确定所给三角式中的三角函数类型。")
        out = out.replace("若基准参数为 $\\sin^2\\alpha+\\cos^2\\alpha$", "若表达式中出现 $\\sin^2\\alpha+\\cos^2\\alpha$")
    elif kid == "h_math.u11.t03.s2":
        out = out.replace("若基准参数 $p = 10$，求", "若改变双曲线离心率或焦点三角形顶角大小，求")
        out = out.replace("基准参数不影响步骤", "参数具体数值不影响解题步骤")
        out = out.replace("双曲线性质与基准参数无关", "双曲线核心推导步骤与参数具体数值无关")
    elif kid == "h_math.u07.t01.s1":
        out = out.replace(
            "若将「圆锥的定义」中的基准参数 正方形 改为 $p = \\text{椭圆形}$，定义是否仍成立？",
            "若将旋转体底面由圆改为椭圆形，所得几何体是否仍符合圆锥（或正多面体）的严格定义？",
        )
    elif kid == "h_math.u07.t01.s3":
        out = out.replace(
            "已知斜二测直观图还原平行四边形的高与面积，基准参数 正方形，",
            "已知斜二测直观图还原原正方形对应的平行四边形的高与面积，",
        )
    elif kid == "h_math.u08.t06.s1":
        out = out.replace("，基准参数 $p = \\{x \\mid x > 0\\}$，", "，以集合 $\\{x \\mid x > 0\\}$ 为条件边界，")
    elif kid == "h_math.u14.t03.s3":
        out = out.replace("若基准参数 $p = 5$，在", "若设定共有 $5$ 个名额，在")
    elif kid == "h_math.u14.t11.s1":
        out = out.replace(
            "关于「充分必要条件的判别」的基准参数 $p = 0.5$，请分步判定相关概念的规范处理方式。",
            "给定样本相关系数 $|r| = 0.5$，请分步判定线性相关性强弱与函数关系区分的规范处理方式。",
        )
    elif kid == "h_math.u02.t01.s3":
        out = out.replace("\\frac{x^2 + p}{x - 1}", "\\frac{x^2 + 3}{x - 1}")
    # Normalize any leftover double spaces or trailing space before punctuation
    out = re.sub(r"\s{2,}", " ", out)
    return out


def fix_all_param_boilerplate() -> None:
    def _walk(obj: Any, kid: str) -> tuple[Any, bool]:
        if isinstance(obj, str):
            new = _clean_param_boilerplate_str(obj, kid)
            return new, (new != obj)
        if isinstance(obj, list):
            changed = False
            res = []
            for item in obj:
                ni, c = _walk(item, kid)
                res.append(ni)
                changed = changed or c
            return res, changed
        if isinstance(obj, dict):
            changed = False
            res = {}
            for k, v in obj.items():
                nv, c = _walk(v, kid)
                res[k] = nv
                changed = changed or c
            return res, changed
        return obj, False

    changed_files = 0
    changed_specs = 0
    for p in sorted(BANKS.rglob("*.json")):
        d = json.loads(p.read_text(encoding="utf-8"))
        dirty = False
        for i, sp in enumerate(d.get("specs", [])):
            kid = sp.get("sub_kc_id", "")
            new_sp, c = _walk(sp, kid)
            if c:
                d["specs"][i] = new_sp
                changed_specs += 1
                dirty = True
        if dirty:
            p.write_text(json.dumps(d, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            changed_files += 1
    print(f"Cleaned param boilerplate: files={changed_files}, specs={changed_specs}")


if __name__ == "__main__":
    fix_j_math_u11_t12_s2()
    fix_all_param_boilerplate()
