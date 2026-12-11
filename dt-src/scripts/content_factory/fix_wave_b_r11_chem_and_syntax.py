"""Wave B M2-B Step 1: Fix R1.1 internal IDs in banks, CJK \\,{var}, chemistry typos, Cat3/4 facts, and sub_scaffold LaTeX."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

ATLAS_ROOT = Path(__file__).resolve().parents[2] / "deeptutor" / "learning" / "atlas"
BANKS_ROOT = ATLAS_ROOT / "banks"

_INTERNAL_ID_RE = re.compile(
    r"[（(]\s*(?:\*\*)?\s*(?:"
    r"科内并行起点(?:\s*#\d+)?"
    r"|[MI]\d+[a-z]?"
    r"|L[0-2]"
    r"|Tier\s*[A-C]"
    r"|(?:0|零)\s*依赖[^（）()]*"
    r"|无前置[^（）()]*"
    r"|必做(?:实验)?[^（）()]*"
    r"|(?:必修|选必|选择性必修)[一二三四五1-5][^（）()]*"
    r")\s*(?:\*\*)?\s*[）)]"
)
_INTERNAL_EXTRA_RE = re.compile(r"(?:【缺口[①-⑩\d]+】|\[补缺\]|【补缺】|\[整章补齐\]|\bpep_2012\b)")
_THIN_SPACE_VAR_RE = re.compile(r"\\,\s*\{([A-Za-z_]\w*)\}")


def _has_cjk(text: str) -> bool:
    return bool(re.search(r"[\u4e00-\u9fff]", text))


def _strip_internal_ids(val: Any) -> Any:
    if isinstance(val, str):
        s = _INTERNAL_ID_RE.sub("", val)
        s = _INTERNAL_EXTRA_RE.sub("", s)
        s = re.sub(r"  +", " ", s)
        return s.strip() if val.strip() and not s.startswith(" ") else s
    if isinstance(val, list):
        return [_strip_internal_ids(x) for x in val]
    if isinstance(val, dict):
        return {k: _strip_internal_ids(v) for k, v in val.items()}
    return val


def _unwrap_cjk_thin_vars(spec: dict[str, Any]) -> None:
    vp = spec.get("variant_pool")
    param_dict: dict[str, Any] = {}
    scenario_list: list[dict[str, Any]] = []
    if isinstance(vp, dict):
        if isinstance(vp.get("params"), dict):
            param_dict = vp["params"]
        if isinstance(vp.get("scenarios"), list):
            scenario_list = [x for x in vp["scenarios"] if isinstance(x, dict)]
    elif isinstance(vp, list):
        scenario_list = [x for x in vp if isinstance(x, dict)]

    raw_s = json.dumps(spec, ensure_ascii=False)
    thin_vars = sorted(set(_THIN_SPACE_VAR_RE.findall(raw_s)))
    cjk_vars: set[str] = set()
    for tv in thin_vars:
        pvals = param_dict.get(tv) or [s.get(tv) for s in scenario_list if tv in s]
        if any(_has_cjk(str(v)) for v in pvals if v is not None):
            cjk_vars.add(tv)
    if not cjk_vars:
        return

    def _clean_str(text: str) -> str:
        for tv in cjk_vars:
            # Handle $\,{num}\,{unit}^2$ -> ${num}$ {unit}$^2$
            text = re.sub(
                r"\$\s*(?:\\,\s*)?(\{[A-Za-z_]\w*\})\s*\\,\s*\{" + re.escape(tv) + r"\}\^2\s*\$",
                r"$\1$ {" + tv + r"}$^2$",
                text,
            )
            # Handle $\,{num}\,{unit}$ or $+{num}\,{unit}$ -> ${num}$ {unit}
            text = re.sub(
                r"\$\s*([+\-]?)\s*(?:\\,\s*)?(\{[A-Za-z_]\w*\})\s*\\,\s*\{" + re.escape(tv) + r"\}\s*\$",
                r"$\1\2$ {" + tv + r"}",
                text,
            )
            # Handle $\,{circle_angle}^\circ$ -> {circle_angle}
            text = re.sub(
                r"\$\s*\\,\s*\{" + re.escape(tv) + r"\}(?:\^\\circ)?\s*\$",
                "{" + tv + "}",
                text,
            )
            # Handle $\,{p}\text{ 样品}$ -> {p} 样品
            text = re.sub(
                r"\$\s*\\,\s*\{" + re.escape(tv) + r"\}\s*\\text\{([^}]*)\}\s*\$",
                "{" + tv + r"}\1",
                text,
            )
            # Handle generic \,{tv} inside $...$ if standalone
            text = re.sub(r"\\,\s*\{" + re.escape(tv) + r"\}", "{" + tv + "}", text)
            text = re.sub(r"\$\s*\{" + re.escape(tv) + r"\}\s*\$", "{" + tv + "}", text)
        return text

    def _walk(obj: Any) -> Any:
        if isinstance(obj, str):
            return _clean_str(obj)
        if isinstance(obj, list):
            return [_walk(x) for x in obj]
        if isinstance(obj, dict):
            return {k: _walk(v) for k, v in obj.items()}
        return obj

    for k in list(spec.keys()):
        if k != "sub_kc_id":
            spec[k] = _walk(spec[k])


def _get_spec(all_banks: dict[str, dict[str, Any]], kid: str) -> dict[str, Any]:
    s, u = kid.split(".")[:2]
    for sp in all_banks[f"{s}/{u}"]["specs"]:
        if sp["sub_kc_id"] == kid:
            return sp
    raise KeyError(kid)


def _fix_chem_content(all_banks: dict[str, dict[str, Any]]) -> None:
    # 1. h_chem.u03.t08.s2: Lewis dot structures (fix Na2O2 O=O, HClO H-O-C=Cl, NH4Cl, CO2, N2)
    sp = _get_spec(all_banks, "h_chem.u03.t08.s2")
    sp["stem_zh_template"] = "请在给定温度 $T = 25\\text{ }^\\circ\\text{C}$ 下，正确判断「{sc}」的电子式与化学键书写规范。"
    sp["variant_pool"] = [
        {
            "sc": "书写 $\\text{Na}_2\\text{O}_2$ 的电子式",
            "ok": "$[\\text{Na}]^+[:\\ddot{\\text{O}}:\\ddot{\\text{O}}:]^{2-}[\\text{Na}]^+$（含离子键与非极性共价单键）",
            "w1": "$\\text{Na}:\\ddot{\\text{O}}:\\ddot{\\text{O}}:\\text{Na}$（漏写中括号与离子电荷）",
            "w2": "$[\\text{Na}]^+[:\\ddot{\\text{O}}=\\ddot{\\text{O}}:]^{2-}[\\text{Na}]^+$（误将过氧根写为氧氧双键）",
            "w3": "$2[\\text{Na}]^+[:\\ddot{\\text{O}}:]^{2-}$（误将 $\\text{O}_2^{2-}$ 拆成两个独立的 $\\text{O}^{2-}$）",
        },
        {
            "sc": "书写 $\\text{NH}_4\\text{Cl}$ 的电子式",
            "ok": "$[\\text{H}:\\underset{\\cdot\\cdot}{\\overset{\\cdot\\cdot}{\\text{N}}}:\\text{H}]^+[:\\ddot{\\text{Cl}}:]^-$（注意 $\\text{N}$ 上下也各有一对共用电子对与 $\\text{H}$ 结合）",
            "w1": "$\\text{NH}_4:\\text{Cl}$（共价写法，未标阴、阳离子括号与电荷）",
            "w2": "$[\\text{NH}_4]^+\\text{Cl}^-$（阴离子 $\\text{Cl}^-$ 漏画最外层 8 电子与中括号）",
            "w3": "$[\\text{NH}_4]^+[\\ddot{\\text{Cl}}]^- $（$\\text{Cl}^-$ 仅画一对电子，未满足 8 电子稳定结构）",
        },
        {
            "sc": "书写 $\\text{CO}_2$ 的电子式",
            "ok": "$:\\ddot{\\text{O}}::\\text{C}::\\ddot{\\text{O}}:$（碳氧双键，各原子均达 8 电子结构）",
            "w1": "$[\\text{O}]^{2-}[\\text{C}]^{4+}[\\text{O}]^{2-}$（误将共价化合物写成离子式）",
            "w2": "$:\\ddot{\\text{O}}:\\text{C}:\\ddot{\\text{O}}:$（误将碳氧双键写成单键，碳未达 8 电子）",
            "w3": "$\\text{O}::\\text{C}::\\text{O}$（漏画两侧氧原子的孤对电子）",
        },
        {
            "sc": "书写 $\\text{HClO}$ 的电子式",
            "ok": "$\\text{H}:\\ddot{\\text{O}}:\\ddot{\\text{Cl}}:$（氧原子为中心原子，分别与 $\\text{H}$、$\\text{Cl}$ 形成单键）",
            "w1": "$\\text{H}:\\ddot{\\text{Cl}}:\\ddot{\\text{O}}:$（误将 $\\text{Cl}$ 置于中心连接 $\\text{H}$ 和 $\\text{O}$）",
            "w2": "$\\text{H}:\\text{O}=\\text{Cl}$（误画成氧氯双键且漏画孤对电子）",
            "w3": "$[\\text{H}]^+[:\\ddot{\\text{O}}:\\ddot{\\text{Cl}}:]^-$（误将共价酸 $\\text{HClO}$ 写成离子化合物）",
        },
        {
            "sc": "书写 $\\text{N}_2$ 的电子式",
            "ok": "$:\\text{N}\\vdots\\vdots\\text{N}:$（氮氮三键，每个氮原子各带一对孤对电子）",
            "w1": "$[\\text{N}]^{3-}[\\text{N}]^{3+}$（误将氮气分子写成离子形式）",
            "w2": "$:\\ddot{\\text{N}}::\\ddot{\\text{N}}:$（误将三键写成双键）",
            "w3": "$\\text{N}\\vdots\\vdots\\text{N}$（漏画两个氮原子外侧的孤对电子）",
        },
    ]

    # 2. h_chem.u13.t07.s1: remove NaOH/NaCl from oxidizer list & decouple cross-sampling
    sp = _get_spec(all_banks, "h_chem.u13.t07.s1")
    sp["stem_zh_template"] = "在将 $\\text{Fe}^{2+}$ 氧化为 $\\text{Fe}^{3+}$ 的化工除杂情境「{sc}」中，如何正确选择氧化剂以避免引入新杂质？"
    sp["variant_pool"] = [
        {
            "sc": "选择氧化剂将溶液中 $\\text{Fe}^{2+}$ 氧化为 $\\text{Fe}^{3+}$ 且不引入新杂质离子",
            "ok": "优先选择 $\\text{H}_2\\text{O}_2$ 或通入 $\\text{O}_2$，还原产物为水，不引入新杂质",
            "w1": "选择 $\\text{NaClO}$ 作氧化剂，虽能氧化但会引入 $\\text{Na}^+$ 和 $\\text{Cl}^-$ 杂质",
            "w2": "选择稀 $\\text{HNO}_3$ 作氧化剂，虽能氧化但会引入 $\\text{NO}_3^-$ 并污染空气",
            "w3": "直接加入 $\\text{NaOH}$ 溶液作氧化剂将 $\\text{Fe}^{2+}$ 氧化为 $\\text{Fe}^{3+}$",
        },
        {
            "sc": "在酸性 $\\text{CuCl}_2$ 溶液中氧化除杂 $\\text{Fe}^{2+}$（氯化物体系）",
            "ok": "可选用 $\\text{H}_2\\text{O}_2$ 或 $\\text{Cl}_2$ 作氧化剂，均不引入新的金属阳离子或异种阴离子",
            "w1": "选用 $\\text{KMnO}_4(\\text{H}^+)$ 作氧化剂，会引入 $\\text{K}^+$ 和 $\\text{Mn}^{2+}$ 杂质",
            "w2": "选用 $\\text{Na}_2\\text{O}_2$ 作氧化剂，会引入新的 $\\text{Na}^+$ 杂质离子",
            "w3": "选用 $\\text{NaCl}$ 溶液作氧化剂直接氧化 $\\text{Fe}^{2+}$",
        },
        {
            "sc": "在酸性 $\\text{ZnSO}_4$ 浸出液中氧化 $\\text{Fe}^{2+}$ 以便调 pH 沉铁",
            "ok": "选用 $\\text{H}_2\\text{O}_2$（或空气/氧气）氧化 $\\text{Fe}^{2+}$，避免引入 $\\text{Cl}^-$、$\\text{Na}^+$ 等杂质",
            "w1": "选用新制氯水氧化 $\\text{Fe}^{2+}$，引入 $\\text{Cl}^-$ 难以除去",
            "w2": "选用酸性 $\\text{KMnO}_4$ 氧化 $\\text{Fe}^{2+}$，引入 $\\text{K}^+$ 与 $\\text{Mn}^{2+}$",
            "w3": "直接加入 $\\text{NaOH}$ 调高 pH，不氧化即可将 $\\text{Fe}^{2+}$ 沉淀完全且不混杂 $\\text{Zn}^{2+}$",
        },
        {
            "sc": "绿色氧化剂 $\\text{H}_2\\text{O}_2$ 氧化 $\\text{Fe}^{2+}$ 的离子方程式书写",
            "ok": "$2\\text{Fe}^{2+} + \\text{H}_2\\text{O}_2 + 2\\text{H}^+ = 2\\text{Fe}^{3+} + 2\\text{H}_2\\text{O}$",
            "w1": "$\\text{Fe}^{2+} + \\text{H}_2\\text{O}_2 + 2\\text{H}^+ = \\text{Fe}^{3+} + 2\\text{H}_2\\text{O}$",
            "w2": "$2\\text{Fe}^{2+} + \\text{H}_2\\text{O}_2 = 2\\text{Fe}^{3+} + 2\\text{OH}^-$（在酸性条件下写出了 $\\text{OH}^-$）",
            "w3": "$2\\text{Fe}^{2+} + \\text{H}_2\\text{O}_2 + 2\\text{H}^+ = 2\\text{Fe}^{3+} + \\text{O}_2\\uparrow + 2\\text{H}_2\\text{O}$",
        },
        {
            "sc": "工业上用氯气氧化 $\\text{FeCl}_2$ 溶液制备 $\\text{FeCl}_3$ 净水剂",
            "ok": "通入适量 $\\text{Cl}_2$，发生反应 $2\\text{Fe}^{2+} + \\text{Cl}_2 = 2\\text{Fe}^{3+} + 2\\text{Cl}^-$，无杂质引入",
            "w1": "加入过量 $\\text{KMnO}_4$ 溶液，引入 $\\text{K}^+$ 和 $\\text{Mn}^{2+}$",
            "w2": "加入过量 $\\text{NaClO}$ 溶液，不引入任何新离子",
            "w3": "通入 $\\text{CO}_2$ 气体将 $\\text{Fe}^{2+}$ 氧化为 $\\text{Fe}^{3+}$",
        },
    ]

    # 3. h_chem.u01.t01.s3: Fe(OH)3 colloid prep
    sp = _get_spec(all_banks, "h_chem.u01.t01.s3")
    sp["variant_pool"]["scenarios"][0] = {
        "sc": "$\\text{Fe(OH)}_3$ 胶体制备条件",
        "ok": "向沸水中逐滴加入饱和 $\\text{FeCl}_3$ 溶液，继续煮沸至液体呈红褐色即停止加热",
        "w1": "向 $\\text{FeCl}_3$ 溶液中逐滴加入 $\\text{NaOH}$ 溶液至生成沉淀",
        "w2": "向 $\\text{FeCl}_3$ 溶液中加入过量氨水使沉淀恰好溶解",
        "w3": "将 $\\text{FeCl}_3$ 溶液直接加热蒸干后加水搅拌",
    }
    sp["variant_pool"]["scenarios"][4]["w3"] = "金属氧化物不一定是碱性氧化物，非金属氧化物一定是酸性氧化物"

    # 4. h_chem.u01.t02.s2: S + O2 -> SO2 (NOT SO3)
    sp = _get_spec(all_banks, "h_chem.u01.t02.s2")
    sp["variant_pool"]["scenarios"][2] = {
        "sc": "单质硫与氧气点燃生成氧化物",
        "ok": "$\\text{S} + \\text{O}_2 \\xrightarrow{\\text{点燃}} \\text{SO}_2$",
        "w1": "$2\\text{S} + 3\\text{O}_2 \\xrightarrow{\\text{点燃}} 2\\text{SO}_3$",
        "w2": "$\\text{S} + \\text{O}_2 = \\text{SO}_3$",
        "w3": "$2\\text{S} + \\text{O}_2 \\xrightarrow{\\text{点燃}} 2\\text{SO}$",
    }

    # 5. h_chem.u01.t02.s3: Al2O3, MnO2, Na2O2 classification
    sp = _get_spec(all_banks, "h_chem.u01.t02.s3")
    sp["stem_zh_template"] = "在高中化学物质分类情境「{sc}」中，请准确判断物质类别与性质。"
    sp["variant_pool"] = [
        {"sc": "金属铝的氧化物 $\\text{Al}_2\\text{O}_3$", "ok": "$\\text{Al}_2\\text{O}_3$ 是两性氧化物", "w1": "$\\text{Al}_2\\text{O}_3$ 是碱性氧化物", "w2": "$\\text{Al}_2\\text{O}_3$ 是酸性氧化物", "w3": "$\\text{Al}_2\\text{O}_3$ 是非金属氧化物"},
        {"sc": "二氧化锰 $\\text{MnO}_2$", "ok": "$\\text{MnO}_2$ 是金属氧化物，但既非酸性氧化物也非碱性氧化物", "w1": "$\\text{MnO}_2$ 是典型的酸性氧化物", "w2": "$\\text{MnO}_2$ 是典型的碱性氧化物", "w3": "$\\text{MnO}_2$ 是非金属氧化物"},
        {"sc": "过氧化钠 $\\text{Na}_2\\text{O}_2$", "ok": "$\\text{Na}_2\\text{O}_2$ 是过氧化物，不属于碱性氧化物", "w1": "$\\text{Na}_2\\text{O}_2$ 是碱性氧化物，与水只生成 $\\text{NaOH}$", "w2": "$\\text{Na}_2\\text{O}_2$ 是酸性氧化物", "w3": "$\\text{Na}_2\\text{O}_2$ 是两性氧化物"},
        {"sc": "氧气和臭氧的混合气体", "ok": "$\\text{O}_2$ 和 $\\text{O}_3$ 的混合气体是混合物", "w1": "$\\text{O}_2$ 和 $\\text{O}_3$ 的混合气体是纯净物", "w2": "$\\text{O}_2$ 和 $\\text{O}_3$ 混合后属于同一种单质", "w3": "$\\text{O}_2$ 和 $\\text{O}_3$ 的互相转化属于物理变化"},
        {"sc": "五水合硫酸铜 $\\text{CuSO}_4\\cdot 5\\text{H}_2\\text{O}$", "ok": "$\\text{CuSO}_4\\cdot 5\\text{H}_2\\text{O}$ 是纯净物", "w1": "$\\text{CuSO}_4\\cdot 5\\text{H}_2\\text{O}$ 是混合物", "w2": "$\\text{CuSO}_4\\cdot 5\\text{H}_2\\text{O}$ 溶于水属于物理与化学双重的纯净物变化", "w3": "$\\text{CuSO}_4\\cdot 5\\text{H}_2\\text{O}$ 属于氧化物"},
    ]

    # 6. h_chem.u01.t06.s1 typo "大致 1"
    sp = _get_spec(all_banks, "h_chem.u01.t06.s1")
    sp["variant_pool"]["scenarios"][2]["ok"] = "酸式盐与强碱反应遵循「以少定多」原则，将少量酸式盐系数定为 $1$"

    # 7. h_chem.u01.t07.s3: HSO3- + HNO3 & HS- + H2SO4
    sp = _get_spec(all_banks, "h_chem.u01.t07.s3")
    sp["variant_pool"]["scenarios"][2] = {
        "sc": "酸式盐 $\\text{HSO}_3^-$ 与强酸 $\\text{HNO}_3$ 混合",
        "ok": "$\\text{HSO}_3^-$ 被强氧化性酸 $\\text{HNO}_3$ 氧化为 $\\text{SO}_4^{2-}$，不能共存",
        "w1": "$\\text{HSO}_3^-$ 与 $\\text{HNO}_3$ 可以大量共存",
        "w2": "$\\text{HSO}_3^-$ 与 $\\text{HNO}_3$ 只发生复分解生成 $\\text{SO}_2$ 而无氧化还原",
        "w3": "$\\text{HSO}_3^-$ 与 $\\text{HNO}_3$ 反应生成 $\\text{SO}_3^{2-}$",
    }
    sp["variant_pool"]["scenarios"][3] = {
        "sc": "酸式盐 $\\text{HS}^-$ 与稀硫酸 $\\text{H}_2\\text{SO}_4$ 混合",
        "ok": "$\\text{HS}^-$ 与 $\\text{H}^+$ 互斥，结合生成 $\\text{H}_2\\text{S}$ 气体",
        "w1": "$\\text{HS}^-$ 与 $\\text{H}_2\\text{SO}_4$ 可以大量共存",
        "w2": "$\\text{HS}^-$ 与 $\\text{H}_2\\text{SO}_4$ 反应生成 $\\text{S}^{2-}$ 和 $\\text{H}_2\\text{O}$",
        "w3": "$\\text{HS}^-$ 与 $\\text{H}_2\\text{SO}_4$ 反应生成 $\\text{SO}_2$ 沉淀",
    }

    # 8. h_chem.u01.t08.s1: Na2S2O8 oxygen states
    sp = _get_spec(all_banks, "h_chem.u01.t08.s1")
    sp["variant_pool"]["scenarios"][2] = {
        "sc": "过二硫酸钠（$\\text{Na}_2\\text{S}_2\\text{O}_8$）的化合价标定",
        "ok": "$\\text{Na}^{+1}$、$\\text{S}^{+6}$，含一个过氧键（两个 $\\text{O}^{-1}$、六个 $\\text{O}^{-2}$）",
        "w1": "$\\text{Na}^{+1}$、$\\text{S}^{+7}$、所有氧均为 $\\text{O}^{-2}$",
        "w2": "$\\text{Na}^{+1}$、$\\text{S}^{+4}$、所有氧均为 $\\text{O}^{-2}$",
        "w3": "$\\text{Na}^{+1}$、$\\text{S}^{+6}$、所有氧均为 $\\text{O}^{-1}$",
    }

    # 9. h_chem.u01.t08.s2: redox equations & oxidation/reduction products
    sp = _get_spec(all_banks, "h_chem.u01.t08.s2")
    sp["stem_zh_template"] = "在温度 $T = 25\\text{ }^\\circ\\text{C}$ 的氧化还原反应情境「{sc}」中，请准确判断其氧化产物或还原产物。"
    sp["variant_pool"] = [
        {"sc": "反应 $\\text{H}_2\\text{O}_2 + 2\\text{Fe}^{2+} + 2\\text{H}^+ = 2\\text{Fe}^{3+} + 2\\text{H}_2\\text{O}$ 中，$\\text{H}_2\\text{O}_2$ 作氧化剂，其还原产物是什么？", "ok": "$\\text{H}_2\\text{O}$", "w1": "$\\text{Fe}^{3+}$", "w2": "$\\text{O}_2$", "w3": "$\\text{Fe}^{2+}$"},
        {"sc": "反应 $2\\text{Fe}^{2+} + \\text{Cl}_2 = 2\\text{Fe}^{3+} + 2\\text{Cl}^-$ 中，$\\text{Fe}^{2+}$ 作还原剂，其氧化产物是什么？", "ok": "$\\text{Fe}^{3+}$", "w1": "$\\text{Cl}^-$", "w2": "$\\text{Cl}_2$", "w3": "$\\text{Fe}^{2+}$"},
        {"sc": "反应 $2\\text{Na}_2\\text{O}_2 + 2\\text{H}_2\\text{O} = 4\\text{NaOH} + \\text{O}_2\\uparrow$ 中，$\\text{Na}_2\\text{O}_2$ 既是氧化剂又是还原剂，其氧化产物和还原产物分别是？", "ok": "氧化产物为 $\\text{O}_2$，还原产物为 $\\text{NaOH}$", "w1": "氧化产物为 $\\text{NaOH}$，还原产物为 $\\text{O}_2$", "w2": "氧化产物和还原产物均为 $\\text{O}_2$", "w3": "只有氧化产物 $\\text{NaOH}$，无还原产物"},
        {"sc": "反应 $2\\text{H}_2 + \\text{O}_2 \\xrightarrow{\\text{点燃}} 2\\text{H}_2\\text{O}$ 中，$\\text{H}_2$ 作还原剂，其氧化产物是什么？", "ok": "$\\text{H}_2\\text{O}$", "w1": "$\\text{O}_2$", "w2": "$\\text{H}_2$", "w3": "$\\text{H}_2\\text{O}_2$"},
        {"sc": "反应 $\\text{NaH} + \\text{H}_2\\text{O} = \\text{NaOH} + \\text{H}_2\\uparrow$ 中，$\\text{NaH}$ 中 $-1$ 价氢作还原剂，其氧化产物（同时也是还原产物）是什么？", "ok": "$\\text{H}_2$", "w1": "$\\text{NaOH}$", "w2": "$\\text{NaH}$", "w3": "$\\text{H}_2\\text{O}$"},
    ]

    # 10. h_chem.u01.t11.s1: Cu2+/Fe3+ coexistence & Fe3+/MnO4-
    sp = _get_spec(all_banks, "h_chem.u01.t11.s1")
    sp["variant_pool"]["scenarios"][3] = {
        "sc": "无色透明溶液中欲加入 $\\text{Cu}^{2+}$ 和 $\\text{Fe}^{3+}$ 离子",
        "ok": "因要求溶液无色透明，而 $\\text{Cu}^{2+}$（蓝色）和 $\\text{Fe}^{3+}$（黄色）均为有色离子，不符合条件",
        "w1": "二者会发生复分解沉淀反应而不能共存",
        "w2": "二者会发生氧化还原反应而不能共存",
        "w3": "两种离子均为无色透明，可以存在于无色溶液中",
    }
    sp["variant_pool"]["scenarios"][4] = {
        "sc": "酸性溶液中同时存在 $\\text{Fe}^{2+}$ 和 $\\text{MnO}_4^-$ 离子",
        "ok": "由于酸性条件下 $\\text{MnO}_4^-$ 可氧化 $\\text{Fe}^{2+}$，二者不能大量共存",
        "w1": "忽略 $\\text{MnO}_4^-$ 的氧化性，认为二者可以共存",
        "w2": "认为 $\\text{Fe}^{2+}$ 作氧化剂、$\\text{MnO}_4^-$ 作还原剂",
        "w3": "认为二者只是沉淀反应而不能共存",
    }

    # 11. h_chem.u01.t11.s3: KSCN + Fe2+ + Cl2/H2O2
    sp = _get_spec(all_banks, "h_chem.u01.t11.s3")
    sp["variant_pool"]["scenarios"][0] = {
        "sc": "未知溶液中先加入 $\\text{KSCN}$ 无明显现象，再加入 $\\text{H}_2\\text{O}_2$ 后溶液变血红色",
        "ok": "溶液中含 $\\text{Fe}^{2+}$，$\\text{H}_2\\text{O}_2$ 作氧化剂将 $\\text{Fe}^{2+}$ 氧化为 $\\text{Fe}^{3+}$",
        "w1": "溶液中含 $\\text{Fe}^{3+}$，$\\text{H}_2\\text{O}_2$ 作还原剂还原 $\\text{Fe}^{3+}$",
        "w2": "溶液中含 $\\text{Cu}^{2+}$，与 $\\text{KSCN}$ 反应显血红色",
        "w3": "溶液中原含 $\\text{Fe}^{3+}$，遇到 $\\text{KSCN}$ 不会变色",
    }

    # 12. h_chem.u05.t07.s2: Ethanol + Na -> CH3CH2ONa + H2 (NOT NaOH!)
    sp = _get_spec(all_banks, "h_chem.u05.t07.s2")
    sp["variant_pool"]["scenarios"][0] = {
        "sc": "乙醇与 $\\text{Na}$ 反应生成氢气",
        "ok": "乙醇羟基中的 $\\text{O}-\\text{H}$ 键断裂，与 $\\text{Na}$ 反应生成 $\\text{CH}_3\\text{CH}_2\\text{ONa}$ 和 $\\text{H}_2$",
        "w1": "乙醇羟基中的 $\\text{C}-\\text{O}$ 键断裂，与 $\\text{Na}$ 反应生成 $\\text{NaOH}$ 和 $\\text{H}_2$",
        "w2": "乙醇中甲基上的 $\\text{C}-\\text{H}$ 键断裂与 $\\text{Na}$ 反应生成 $\\text{H}_2$",
        "w3": "乙醇与 $\\text{Na}$ 反应比水与 $\\text{Na}$ 反应更剧烈",
    }

    # 13. h_chem.u03.t02.s1: Fe2+ + ferricyanide
    sp = _get_spec(all_banks, "h_chem.u03.t02.s1")
    sp["variant_pool"]["scenarios"][1]["sc"] = "亚铁离子（$\\text{Fe}^{2+}$）与铁氰化钾反应生成蓝色沉淀"
    sp["variant_pool"]["scenarios"][1]["w1"] = "向溶液中加入 $\\text{KSCN}$ 和 $\\text{Cl}_2$，若直接变红就说明原有 $\\text{Fe}^{2+}$"
    sp["variant_pool"]["scenarios"][2]["sc"] = "亚铁离子（$\\text{Fe}^{2+}$）与酸性 $\\text{KMnO}_4$ 反应"

    # 14. h_chem.u04.t02.s4: SO2 removal uses sat. NaHSO3, NOT sat. NaCl
    sp = _get_spec(all_banks, "h_chem.u04.t02.s4")
    sp["variant_pool"]["scenarios"][2] = {
        "sc": "$\\text{SO}_2$ 气体除杂（除 $\\text{HCl}$）与干燥方案设计",
        "ok": "先通过饱和 $\\text{NaHSO}_3$ 溶液洗气除 $\\text{HCl}$，再通过浓硫酸干燥",
        "w1": "先通过浓硫酸干燥，再通过饱和 $\\text{NaHSO}_3$ 溶液洗气",
        "w2": "使用碱石灰干燥 $\\text{SO}_2$",
        "w3": "先通过饱和 $\\text{Na}_2\\text{CO}_3$ 溶液洗气，再干燥 $\\text{SO}_2$",
    }

    # 15. h_chem.u04.t03.s1: NO2 collected by upward air displacement, NOT water
    sp = _get_spec(all_banks, "h_chem.u04.t03.s1")
    sp["variant_pool"]["scenarios"][3] = {
        "sc": "二氧化氮（$\\text{NO}_2$）的性质及收集方式",
        "ok": "二氧化氮溶于水并反应生成硝酸和一氧化氮，应采用向上排空气法收集（注意尾气吸收）",
        "w1": "二氧化氮不溶于水，可用排水法收集",
        "w2": "二氧化氮密度小于空气，应采用向下排空气法收集",
        "w3": "先用浓硫酸干燥后再通过饱和食盐水洗气",
    }

    # 16. h_chem.u04.t04.s3: NH3 dried with soda lime, NOT H2SO4
    sp = _get_spec(all_banks, "h_chem.u04.t04.s3")
    sp["stem_zh_template"] = "在高中化学「{sc}」的实验中，下列检验与干燥操作完全正确的是？"
    sp["variant_pool"] = [
        {
            "sc": "铵盐与浓 $\\text{NaOH}$ 溶液共热产生的刺激性气体检验",
            "ok": "将湿润的红色石蕊试纸置于试管口，试纸变蓝则证明产生 $\\text{NH}_3$",
            "w1": "用浓硫酸干燥产生的 $\\text{NH}_3$ 后再进行检验",
            "w2": "用干燥的红色石蕊试纸置于试管口检验 $\\text{NH}_3$",
            "w3": "将气体通入溴水看是否褪色以检验 $\\text{NH}_3$",
        },
        {
            "sc": "实验室制取并干燥氨气（$\\text{NH}_3$）",
            "ok": "使用碱石灰干燥 $\\text{NH}_3$，并用湿润的红色石蕊试纸验满",
            "w1": "使用浓硫酸干燥 $\\text{NH}_3$",
            "w2": "使用无水 $\\text{CaCl}_2$ 干燥 $\\text{NH}_3$（会形成 $\\text{CaCl}_2\\cdot 8\\text{NH}_3$）",
            "w3": "采用向上排空气法收集 $\\text{NH}_3$",
        },
        {
            "sc": "未知溶液中 $\\text{NH}_4^+$ 的定性检验",
            "ok": "加入浓 $\\text{NaOH}$ 溶液并加热，用湿润的红色石蕊试纸检验逸出的气体",
            "w1": "加入稀 $\\text{NaOH}$ 溶液不加热，直接闻气味即可完全判定",
            "w2": "加入浓 $\\text{H}_2\\text{SO}_4$ 加热后用湿润蓝色石蕊试纸检验",
            "w3": "直接加入 $\\text{BaCl}_2$ 溶液观察是否生成白色沉淀",
        },
        {
            "sc": "用浓氨水与生石灰快速制备并干燥 $\\text{NH}_3$",
            "ok": "反应产生的 $\\text{NH}_3$ 通过盛有碱石灰的干燥管干燥，向下排空气法收集",
            "w1": "反应产生的 $\\text{NH}_3$ 通过浓硫酸洗气瓶干燥",
            "w2": "用排水法收集干燥纯净的 $\\text{NH}_3$",
            "w3": "用 $\\text{P}_2\\text{O}_5$ 固体干燥 $\\text{NH}_3$",
        },
        {
            "sc": "氨气喷泉实验与尾气防倒吸处理",
            "ok": "干燥 $\\text{NH}_3$ 需用碱石灰；吸收多余 $\\text{NH}_3$ 需用倒扣漏斗等防倒吸装置",
            "w1": "将导气管直接深入水底吸收多余 $\\text{NH}_3$",
            "w2": "用浓硫酸干燥 $\\text{NH}_3$ 后进行喷泉实验",
            "w3": "向瓶中通入 $\\text{Cl}_2$ 再用水吸收 $\\text{NH}_3$",
        },
    ]

    # 17. h_chem.u04.t07.s1: crude salt purification reagent roles
    sp = _get_spec(all_banks, "h_chem.u04.t07.s1")
    sp["stem_zh_template"] = "在粗盐提纯除杂实验中，围绕「{sc}」的试剂选择与顺序，下列判断正确的是？"
    sp["variant_pool"] = [
        {"sc": "粗盐提纯除杂（含 $\\text{Ca}^{2+}$、$\\text{Mg}^{2+}$、$\\text{SO}_4^{2-}$）试剂顺序", "ok": "先加 $\\text{NaOH}$ 除 $\\text{Mg}^{2+}$、$\\text{BaCl}_2$ 除 $\\text{SO}_4^{2-}$，再加 $\\text{Na}_2\\text{CO}_3$ 除 $\\text{Ca}^{2+}$ 和过量 $\\text{Ba}^{2+}$，过滤后加稀盐酸除过量 $\\text{OH}^-$ 与 $\\text{CO}_3^{2-}$", "w1": "先加 $\\text{Na}_2\\text{CO}_3$ 再加 $\\text{BaCl}_2$，过滤后不加盐酸", "w2": "不过滤沉淀就直接加入过量稀盐酸再过滤", "w3": "用稀硫酸代替稀盐酸中和过量的碱与碳酸钠"},
        {"sc": "粗盐提纯中碳酸钠（$\\text{Na}_2\\text{CO}_3$）必须加在氯化钡（$\\text{BaCl}_2$）之后的原因", "ok": "$\\text{Na}_2\\text{CO}_3$ 既要除去原 $\\text{Ca}^{2+}$，又要除去过量的 $\\text{Ba}^{2+}$", "w1": "$\\text{Na}_2\\text{CO}_3$ 用于除去 $\\text{SO}_4^{2-}$ 离子", "w2": "$\\text{BaCl}_2$ 能溶解 $\\text{CaCO}_3$ 沉淀", "w3": "$\\text{Na}_2\\text{CO}_3$ 与 $\\text{Mg}^{2+}$ 反应速率最慢"},
        {"sc": "粗盐提纯中最后加入适量稀盐酸的作用", "ok": "过滤除去所有沉淀后，加稀盐酸除去滤液中过量的 $\\text{OH}^-$ 和 $\\text{CO}_3^{2-}$，蒸发得纯净 $\\text{NaCl}$", "w1": "加稀盐酸直接溶解未过滤的 $\\text{Mg(OH)}_2$ 沉淀", "w2": "加稀盐酸除去滤液中的 $\\text{SO}_4^{2-}$ 离子", "w3": "加稀盐酸防止 $\\text{NaCl}$ 蒸发时分解"},
        {"sc": "检验粗盐滤液中 $\\text{SO}_4^{2-}$ 是否除尽的方法", "ok": "静置后取上层清液少许，继续滴加 $\\text{BaCl}_2$ 溶液，若无白色沉淀生成则已除尽", "w1": "直接向浑浊混合液中加入 $\\text{AgNO}_3$ 溶液观察是否浑浊", "w2": "向原溶液中加入过量 $\\text{Na}_2\\text{CO}_3$ 观察是否有气泡", "w3": "加稀硝酸酸化后再滴加酚酞观察是否变红"},
        {"sc": "粗盐提纯中的过滤与蒸发结晶操作要点", "ok": "过滤遵循“一贴二低三靠”；蒸发至出现大量晶体时停止加热，利用余热蒸干", "w1": "过滤时用玻璃棒搅拌漏斗内液体以加快过滤", "w2": "蒸发时一直强火加热至完全蒸干飞溅后再熄火", "w3": "不经溶解与过滤，直接加热粗盐即可除去所有可溶性杂质"},
    ]

    # 18. h_chem.u05.t07.s4: ethanol / acetic acid / ethyl acetate distinction
    sp = _get_spec(all_banks, "h_chem.u05.t07.s4")
    sp["variant_pool"] = [
        {"sc": "鉴别乙醇、乙酸与乙酸乙酯时，分别加入金属 $\\text{Na}$", "ok": "乙醇和乙酸均产生气泡（乙酸更剧烈），乙酸乙酯不产生气泡", "w1": "三种液体加入金属 $\\text{Na}$ 后均会产生大量氢气", "w2": "只有乙酸会产生气体，乙醇和乙酸乙酯均无明显现象", "w3": "只有乙酸乙酯会与 $\\text{Na}$ 反应产生气体"},
        {"sc": "鉴别乙醇、乙酸与乙酸乙酯时，分别加入饱和 $\\text{Na}_2\\text{CO}_3$ 溶液", "ok": "乙酸产生无色气体（$\\text{CO}_2$），乙醇与溶液互溶无分层，乙酸乙酯分层浮在上层", "w1": "乙酸和乙酸乙酯均产生气体，乙醇无明显变化", "w2": "三种液体加入饱和 $\\text{Na}_2\\text{CO}_3$ 溶液后均完全互溶无现象", "w3": "乙酸乙酯溶解在饱和 $\\text{Na}_2\\text{CO}_3$ 溶液中并放出氢气"},
        {"sc": "鉴别乙醇、乙酸与乙酸乙酯时，分别加入 $\\text{NaHCO}_3$ 溶液", "ok": "只有乙酸产生 $\\text{CO}_2$ 气泡；乙醇互溶无气泡；乙酸乙酯分层且无气泡", "w1": "乙醇和乙酸都会与 $\\text{NaHCO}_3$ 反应放出 $\\text{CO}_2$ 气体", "w2": "乙酸与乙酸乙酯均放出气体，乙醇无现象", "w3": "三种物质与 $\\text{NaHCO}_3$ 反应现象完全相同"},
        {"sc": "鉴别乙醇、乙酸与乙酸乙酯时，分别加入紫色石蕊试液", "ok": "乙酸使石蕊变红，乙醇互溶不变红，乙酸乙酯分层且水层呈紫色", "w1": "乙醇和乙酸均使石蕊变红", "w2": "乙酸乙酯呈酸性使石蕊变红，乙醇不变色", "w3": "加入石蕊试液后三种物质均放出气体"},
        {"sc": "在乙酸乙酯制备实验中，用饱和 $\\text{Na}_2\\text{CO}_3$ 溶液收集产物的作用", "ok": "中和挥发出的乙酸、溶解乙醇，并降低乙酸乙酯在水中的溶解度利于分层", "w1": "作催化剂加快乙酸与乙醇的酯化反应速率", "w2": "直接将乙酸乙酯水解成乙酸钠和乙醇", "w3": "用 $\\text{NaOH}$ 溶液替代效果更好且不会促使酯水解"},
    ]

    # 19. h_chem.u11.t03.s1: condenser bottom-in top-out!
    sp = _get_spec(all_banks, "h_chem.u11.t03.s1")
    sp["variant_pool"]["scenarios"][1] = {
        "sc": "蒸馏提纯操作",
        "ok": "温度计水银球位于蒸馏烧瓶支管口处，冷凝水下进上出，并加沸石防暴沸",
        "w1": "温度计水银球插入液面下，冷凝水上进下出",
        "w2": "温度计水银球位于支管口处，冷凝水上进下出",
        "w3": "蒸馏过程中高温再补加沸石或忘记加沸石",
    }

    # 20. h_chem.u11.t04.s3: acetylene + H2O -> CH3CHO; acetylene + Br2 -> CHBr=CHBr / CHBr2CHBr2
    sp = _get_spec(all_banks, "h_chem.u11.t04.s3")
    sp["variant_pool"]["scenarios"][3] = {
        "sc": "乙炔与 $\\text{H}_2\\text{O}$ 在催化下加成反应",
        "ok": "乙炔与 $\\text{H}_2\\text{O}$ 发生加成并重排，主要生成乙醛 $\\text{CH}_3\\text{CHO}$",
        "w1": "乙炔与 $\\text{H}_2\\text{O}$ 加成直接生成乙醇 $\\text{CH}_3\\text{CH}_2\\text{OH}$",
        "w2": "误以甲烷为平面结构而判 $\\text{CH}_2\\text{Cl}_2$ 存在同分异构体",
        "w3": "碳原子成键数写成 3 键或 5 键，或算分子式不饱和度未除以 2",
    }
    sp["variant_pool"]["scenarios"][4] = {
        "sc": "乙炔与足量 $\\text{Br}_2$ 加成反应",
        "ok": "乙炔与足量 $\\text{Br}_2$ 完全加成，生成 $1,1,2,2$-四溴乙烷 $\\text{CHBr}_2\\text{CHBr}_2$",
        "w1": "乙炔与足量 $\\text{Br}_2$ 加成生成 $1,2$-二溴乙烷 $\\text{CH}_2\\text{BrCH}_2\\text{Br}$",
        "w2": "用纸面二维十字画法直觉判断 $\\text{CH}_2\\text{Cl}_2$ 有“邻/对”两种结构",
        "w3": "碳原子成键数写成 3 键或 5 键，或算分子式不饱和度未除以 2",
    }

    # 21. h_chem.u11.t05.s2: C-H single covalent bonds, not hydrogen bonds
    sp = _get_spec(all_banks, "h_chem.u11.t05.s2")
    sp["variant_pool"]["scenarios"][2] = {
        "sc": "苯在催化剂存在下与氢气催化加氢反应",
        "ok": "生成环己烷 $\\text{C}_6\\text{H}_{12}$，反应为加成反应，苯环上每个碳各再形成一个 $\\text{C}-\\text{H}$ 共价单键",
        "w1": "生成环己烷，反应属于取代反应",
        "w2": "生成环己烷，反应属于氧化反应",
        "w3": "苯与氢气 $1:1$ 加成即可完全生成环己烷",
    }

    # 22. h_chem.u11.t10.s3: match each scenario properly
    sp = _get_spec(all_banks, "h_chem.u11.t10.s3")
    sp["stem_zh_template"] = "针对有机综合情境「{sc}」，下列试剂选择与反应机理判断完全正确的是？"
    sp["variant_pool"] = [
        {"sc": "检验卤代烃中卤素原子（以溴乙烷为例）的实验步骤", "ok": "先加 $\\text{NaOH}$ 水溶液加热水解，冷却后先加过量稀 $\\text{HNO}_3$ 酸化，再滴加 $\\text{AgNO}_3$ 溶液", "w1": "水解后未加稀 $\\text{HNO}_3$ 酸化直接加 $\\text{AgNO}_3$，生成干扰沉淀 $\\text{Ag}_2\\text{O}$", "w2": "用稀盐酸代替稀 $\\text{HNO}_3$ 酸化后再加 $\\text{AgNO}_3$", "w3": "直接将溴乙烷与 $\\text{AgNO}_3$ 水溶液混合加热即出白色沉淀"},
        {"sc": "鉴别苯酚、乙醇与乙酸（或检验分子中的酚羟基与羧基）", "ok": "向待测液滴加 $\\text{FeCl}_3$ 溶液变紫检验酚羟基；加 $\\text{NaHCO}_3$ 溶液产生气泡检验羧基", "w1": "向苯酚钠溶液中通入少量 $\\text{CO}_2$ 错写产物为 $\\text{Na}_2\\text{CO}_3$", "w2": "认为酚羟基酸性强于碳酸，能与 $\\text{NaHCO}_3$ 反应放出 $\\text{CO}_2$", "w3": "加入 $\\text{NaOH}$ 溶液即可通过产生气泡鉴别酚羟基与醇羟基"},
        {"sc": "向苯酚钠（$\\text{C}_6\\text{H}_5\\text{ONa}$）溶液中通入 $\\text{CO}_2$ 气体", "ok": "无论 $\\text{CO}_2$ 少量或过量，均生成苯酚浑浊和 $\\text{NaHCO}_3$（因酸性 $\\text{H}_2\\text{CO}_3 > \\text{C}_6\\text{H}_5\\text{OH} > \\text{HCO}_3^-$）", "w1": "通入少量 $\\text{CO}_2$ 生成 $\\text{Na}_2\\text{CO}_3$，过量才生成 $\\text{NaHCO}_3$", "w2": "苯酚钠与 $\\text{CO}_2$ 不发生反应，溶液始终保持澄清", "w3": "产物中生成苯甲酸与碳酸钠"},
        {"sc": "含酚羟基与羧基共存的有机物分别与 $\\text{Na}$、$\\text{NaOH}$、$\\text{NaHCO}_3$ 的定量反应", "ok": "酚羟基与羧基均能与 $\\text{Na}$、$\\text{NaOH}$ 反应，但只有羧基能与 $\\text{NaHCO}_3$ 反应", "w1": "酚羟基也能与 $\\text{NaHCO}_3$ 定量放出 $\\text{CO}_2$", "w2": "醇羟基能与 $\\text{NaOH}$ 水溶液发生中和反应", "w3": "羧基只能与 $\\text{NaHCO}_3$ 反应而不能与 $\\text{Na}$ 反应"},
        {"sc": "除去苯中混有的少量苯酚杂质", "ok": "加入足量 $\\text{NaOH}$ 溶液充分振荡后分液，取上层有机层即得纯净苯", "w1": "加入浓溴水生成三溴苯酚沉淀后过滤即可（三溴苯酚溶于苯）", "w2": "直接加水萃取分液即可彻底除去苯酚", "w3": "加入稀 $\\text{HNO}_3$ 酸化后直接分液"},
    ]

    # 23. h_chem.u12.t02.s2: esterification 18O tracer (acid loses -OH, alcohol loses -H -> 18O enters H2O!)
    sp = _get_spec(all_banks, "h_chem.u12.t02.s2")
    sp["variant_pool"]["scenarios"][0] = {
        "sc": "乙酸乙酯制备机理（$^{18}\\text{O}$ 示踪实验）",
        "ok": "遵循“酸脱羟基醇脱氢”，$\\text{CH}_3\\text{CO}^{18}\\text{OH}$ 酯化时 $^{18}\\text{O}$ 进入产物 $\\text{H}_2^{18}\\text{O}$ 中",
        "w1": "$^{18}\\text{O}$ 示踪实验中，$\\text{CH}_3\\text{CO}^{18}\\text{OH}$ 酯化时 $^{18}\\text{O}$ 保留在乙酸乙酯中",
        "w2": "乙酸脱氢原子、乙醇脱羟基生成水",
        "w3": "酯化反应为不可逆反应，反应物能 100% 转化为乙酸乙酯",
    }
    sp["variant_pool"]["scenarios"][1]["w3"] = "制备乙酸乙酯时用饱和 $\\text{NaOH}$ 溶液收集以除去乙酸"
    sp["variant_pool"]["scenarios"][2] = {
        "sc": "乙酸乙酯水解（酸性与碱性条件对比）",
        "ok": "碱性条件（$\\text{NaOH}$）下乙酸乙酯水解更彻底，因生成的乙酸被中和促使平衡右移",
        "w1": "酸性条件下乙酸乙酯水解程度比碱性条件下更彻底",
        "w2": "乙酸乙酯在饱和 $\\text{Na}_2\\text{CO}_3$ 溶液中常温下迅速完全水解",
        "w3": "酯化反应不需要浓硫酸作催化剂和吸水剂",
    }
    sp["variant_pool"]["scenarios"][3] = {
        "sc": "乙酸乙酯制备中的防倒吸与冷凝分离",
        "ok": "导气管末端应置于饱和 $\\text{Na}_2\\text{CO}_3$ 溶液液面上方以防倒吸，反应后分液分离上层油状液体",
        "w1": "导气管末端需直接插入饱和 $\\text{Na}_2\\text{CO}_3$ 溶液液面以下",
        "w2": "乙酸乙酯密度大于水，应从分液漏斗下口放出",
        "w3": "先通过浓硫酸干燥再通过饱和食盐水洗气收集乙酸乙酯",
    }

    # 24. h_chem.u12.t07.s3: Cu(OH)2 gives brick-red Cu2O ppt, NOT silver mirror
    sp = _get_spec(all_banks, "h_chem.u12.t07.s3")
    sp["variant_pool"]["scenarios"][3] = {
        "sc": "用新制 $\\text{Cu(OH)}_2$ 悬浊液（加热）鉴别乙醇、乙醛、乙酸",
        "ok": "加热后乙醛生成砖红色 $\\text{Cu}_2\\text{O}$ 沉淀，乙酸使悬浊液溶解变澄清蓝色溶液，乙醇无明显变化",
        "w1": "加热后乙醛生成银镜，乙酸无明显变化，乙醇生成砖红色沉淀",
        "w2": "常温下无需加热乙醛即迅速产生砖红色沉淀",
        "w3": "丙酮也能与新制 $\\text{Cu(OH)}_2$ 加热产生砖红色 $\\text{Cu}_2\\text{O}$ 沉淀",
    }

    # 25. h_chem.u13.t01.s1: fix condenser stopcock nonsense
    sp = _get_spec(all_banks, "h_chem.u13.t01.s1")
    sp["variant_pool"]["scenarios"][3] = {
        "sc": "长颈漏斗与试管组成的气体发生装置检漏",
        "ok": "关闭止水夹，向长颈漏斗中加水使下端形成液封并出现一段水柱，静置后液面不下降则气密性良好",
        "w1": "直接向长颈漏斗加水至刻度线附近，未关闭止水夹",
        "w2": "直接手握试管而不使长颈漏斗下端液封",
        "w3": "先用浓硫酸干燥后再通过饱和食盐水洗气",
    }

    # 26. h_chem.u13.t01.s2: typo 气密_性
    sp = _get_spec(all_banks, "h_chem.u13.t01.s2")
    sp["variant_pool"]["scenarios"][2]["w3"] = sp["variant_pool"]["scenarios"][2]["w3"].replace("气密_性", "气密性")

    # 27. h_chem.u13.t02.s2 & s4: fix wash-before-dry & compatible drying agents
    sp = _get_spec(all_banks, "h_chem.u13.t02.s2")
    sp["stem_zh_template"] = "在高中化学实验「{sc}」中，如何正确选择除杂洗气与干燥顺序？"
    sp["variant_pool"] = [
        {"sc": "制备并净化干燥 $\\text{Cl}_2$（含 $\\text{HCl}$ 和水蒸气）", "ok": "先通过饱和食盐水洗气除去 $\\text{HCl}$，再通过浓硫酸干燥", "w1": "先通过浓硫酸干燥，再通过饱和食盐水洗气", "w2": "使用碱石灰干燥 $\\text{Cl}_2$", "w3": "直接通过饱和 $\\text{NaOH}$ 溶液洗气除杂"},
        {"sc": "制备并干燥 $\\text{NH}_3$（含水蒸气）", "ok": "通过装有碱石灰的干燥管进行干燥", "w1": "通过浓硫酸洗气瓶干燥 $\\text{NH}_3$", "w2": "先通过碱石灰干燥，再通过浓硫酸洗气", "w3": "使用无水 $\\text{CaCl}_2$ 固体干燥 $\\text{NH}_3$"},
        {"sc": "制备并干燥 $\\text{CO}_2$（含 $\\text{HCl}$ 和水蒸气）", "ok": "先通过饱和 $\\text{NaHCO}_3$ 溶液洗气除 $\\text{HCl}$，再通过浓硫酸（或无水 $\\text{CaCl}_2$）干燥", "w1": "先通过浓硫酸干燥，再通过饱和 $\\text{NaHCO}_3$ 溶液洗气", "w2": "用碱石灰干燥 $\\text{CO}_2$", "w3": "用饱和 $\\text{Na}_2\\text{CO}_3$ 溶液洗气除 $\\text{HCl}$"},
        {"sc": "制备并干燥 $\\text{SO}_2$（含 $\\text{HCl}$ 和水蒸气）", "ok": "先通过饱和 $\\text{NaHSO}_3$ 溶液洗气除 $\\text{HCl}$，再通过浓硫酸干燥", "w1": "先通过浓硫酸干燥，再通过饱和 $\\text{NaHSO}_3$ 溶液洗气", "w2": "用碱石灰干燥 $\\text{SO}_2$", "w3": "用饱和 $\\text{NaOH}$ 溶液除 $\\text{HCl}$"},
        {"sc": "制备并干燥 $\\text{H}_2$（含 $\\text{HCl}$ 和水蒸气）", "ok": "先通过水（或 $\\text{NaOH}$ 溶液）洗气除 $\\text{HCl}$，再通过浓硫酸或碱石灰干燥", "w1": "先通过浓硫酸干燥，再通过 $\\text{NaOH}$ 溶液洗气", "w2": "先通过碱石灰干燥，再通过水洗气", "w3": "直接点燃除去 $\\text{HCl}$ 杂质"},
    ]
    sp = _get_spec(all_banks, "h_chem.u13.t02.s4")
    sp["stem_zh_template"] = "在实验室制备并获得干燥纯净的「{p}」时，请判断下列除杂与干燥串联顺序完全正确的是？"
    sp["variant_pool"] = [
        {"p": "氯气", "sc": "制备并干燥纯净的氯气", "ok": "先通过饱和食盐水洗气除 $\\text{HCl}$，再用浓硫酸干燥", "w1": "先通过浓硫酸干燥，再用饱和食盐水洗气", "w2": "用碱石灰干燥氯气", "w3": "直接加水看液面且不关闭止水夹"},
        {"p": "氨气", "sc": "制备并干燥纯净的氨气", "ok": "用碱石灰干燥氨气，采用向下排空气法收集", "w1": "先通过浓硫酸洗气，再用碱石灰干燥", "w2": "用无水 $\\text{CaCl}_2$ 干燥氨气", "w3": "用浓硫酸干燥氨气"},
        {"p": "二氧化硫", "sc": "制备并干燥纯净的二氧化硫", "ok": "先通过饱和 $\\text{NaHSO}_3$ 溶液除 $\\text{HCl}$，再用浓硫酸干燥", "w1": "先通过浓硫酸干燥，再用饱和食盐水洗气", "w2": "用碱石灰干燥二氧化硫", "w3": "用饱和碳酸钠溶液洗气除 $\\text{HCl}$"},
        {"p": "氢气", "sc": "制备并干燥纯净的氢气", "ok": "先通过 $\\text{NaOH}$ 溶液洗气除 $\\text{HCl}$，再用浓硫酸（或碱石灰）干燥", "w1": "先通过浓硫酸干燥，再用 $\\text{NaOH}$ 溶液洗气", "w2": "用排水法收集后再直接作为干燥氢气使用", "w3": "未检查气密性及纯度即直接加热还原反应"},
        {"p": "二氧化碳", "sc": "制备并干燥纯净的二氧化碳", "ok": "先通过饱和碳酸氢钠溶液洗气除 $\\text{HCl}$，再用浓硫酸干燥", "w1": "先通过浓硫酸干燥，再用饱和碳酸氢钠溶液洗气", "w2": "用碱石灰干燥二氧化碳", "w3": "用饱和碳酸钠溶液洗气除 $\\text{HCl}$"},
    ]

    # 28. h_chem.u13.t04.s1 (SO3^2- test), s2 (Fe_2^+ typo), s3 (backwards ion exclusion)
    sp = _get_spec(all_banks, "h_chem.u13.t04.s1")
    sp["variant_pool"]["scenarios"][3] = {
        "sc": "检验溶液中是否存在 $\\text{SO}_3^{2-}$ 离子",
        "ok": "加入稀 $\\text{HCl}$ 溶液产生无色刺激性气味气体（$\\text{SO}_2$），该气体能使品红溶液褪色且加热复红",
        "w1": "先加稀 $\\text{HNO}_3$ 酸化，再加 $\\text{BaCl}_2$ 观察白色沉淀（$\\text{HNO}_3$ 会把 $\\text{SO}_3^{2-}$ 氧化成 $\\text{SO}_4^{2-}$）",
        "w2": "直接加 $\\text{BaCl}_2$ 产生白色沉淀即断定一定为 $\\text{SO}_3^{2-}$",
        "w3": "加稀 $\\text{HCl}$ 产生气体使澄清石灰水变浑浊即断定必含 $\\text{CO}_3^{2-}$",
    }
    sp = _get_spec(all_banks, "h_chem.u13.t04.s2")
    for s in sp["variant_pool"]["scenarios"]:
        for kk, vv in list(s.items()):
            if isinstance(vv, str):
                s[kk] = vv.replace("\\text{Fe}_2^+", "\\text{Fe}^{2+}")

    sp = _get_spec(all_banks, "h_chem.u13.t04.s3")
    sp["stem_zh_template"] = "在未知试样的步进检验情境「{sc}」中，请根据实验现象推导离子存在与排除结论。"
    sp["variant_pool"] = [
        {"sc": "未知白色固体溶于水后，先加足量稀盐酸产生无色无味气体，再加 $\\text{BaCl}_2$ 溶液产生白色沉淀", "ok": "该现象说明原固体含 $\\text{CO}_3^{2-}$ 与 $\\text{SO}_4^{2-}$（因加过量稀盐酸已排除 $\\text{Ag}^+$ 与 $\\text{CO}_3^{2-}$ 对后续 $\\text{BaCl}_2$ 的干扰）", "w1": "可排除 $\\text{SO}_4^{2-}$ 存在", "w2": "直接加 $\\text{BaCl}_2$ 即可无需先加稀盐酸酸化", "w3": "该无色无味气体一定是 $\\text{SO}_2$"},
        {"sc": "无色混合溶液，先加足量稀硝酸无现象，再加 $\\text{AgNO}_3$ 溶液产生白色沉淀", "ok": "溶液中一定不含 $\\text{Cu}^{2+}$、$\\text{Fe}^{3+}$ 等有色离子，且必定含有 $\\text{Cl}^-$", "w1": "白色沉淀可能是 $\\text{Ag}_2\\text{CO}_3$，因此无法确定含 $\\text{Cl}^-$", "w2": "加稀盐酸酸化后再加 $\\text{AgNO}_3$ 检验 $\\text{Cl}^-$", "w3": "该无色溶液中可能含有 $\\text{Fe}^{2+}$ 或 $\\text{MnO}_4^-$"},
        {"sc": "某无色溶液先加过量稀盐酸无明显变化，再滴加 $\\text{BaCl}_2$ 溶液有白色沉淀生成", "ok": "加稀盐酸排除了 $\\text{Ag}^+$、$\\text{CO}_3^{2-}$、$\\text{SO}_3^{2-}$ 干扰，后续白色沉淀证明原溶液含 $\\text{SO}_4^{2-}$", "w1": "加稀硫酸酸化后再滴加 $\\text{BaCl}_2$ 检验 $\\text{SO}_4^{2-}$", "w2": "直接加 $\\text{Ba(NO}_3)_2$ 与稀硝酸时不需要排除 $\\text{SO}_3^{2-}$", "w3": "该结果说明原溶液不含 $\\text{SO}_4^{2-}$"},
        {"sc": "某无色溶液加入 $\\text{AgNO}_3$ 溶液产生白色沉淀，再加足量稀硝酸沉淀全部溶解并放出无色无味气体", "ok": "沉淀溶解说明不是 $\\text{AgCl}$，而是 $\\text{Ag}_2\\text{CO}_3$ 等溶于酸的盐，可排除 $\\text{Cl}^-$ 存在", "w1": "加入 $\\text{AgNO}_3$ 生成白色沉淀即说明必含 $\\text{Cl}^-$", "w2": "沉淀溶解说明原溶液一定含有 $\\text{SO}_4^{2-}$", "w3": "说明原溶液同时含有 $\\text{Cl}^-$ 和 $\\text{Cu}^{2+}$"},
        {"sc": "向未知钠盐固体中加入足量稀盐酸产生无色无味气体，气体使澄清石灰水变浑浊", "ok": "原固体可能含有 $\\text{CO}_3^{2-}$ 或 $\\text{HCO}_3^-$", "w1": "加稀盐酸未见沉淀即可证明含 $\\text{SO}_4^{2-}$", "w2": "用溴水验证二氧化碳气体使溴水褪色", "w3": "直接用 $\\text{NaOH}$ 溶液代替澄清石灰水，变浑浊即含 $\\text{CO}_2$"},
    ]

    # 29. h_chem.u13.t09.s1 (replace SOCl2 with FeCl2) & s2 (non-airtight scenarios) & s3
    sp = _get_spec(all_banks, "h_chem.u13.t09.s1")
    sp["variant_pool"]["params"]["p"][3] = "$\\text{ZnCl}_2$"
    sp["variant_pool"]["scenarios"][3] = {
        "sc": "无水氯化锌（$\\text{ZnCl}_2$）在$\\text{HCl}$气流中加热防潮防尾气设计",
        "ok": "加热时使用$\\text{HCl}$气流抑制水解，尾端接干燥管防空气水汽倒灌",
        "w1": "直接加热蒸干$\\text{ZnCl}_2$溶液想得无水盐，或尾端漏接干燥管导致空气水汽倒灌",
        "w2": "先用浓硫酸干燥再通过饱和食盐水洗气导致重新带水，或用碱石灰干$\\text{Cl}_2$",
        "w3": "描述液差法/微热法直接说“加水看液面”而漏写关闭止水夹/导管浸水及液面差恒定现象",
    }

    sp = _get_spec(all_banks, "h_chem.u13.t09.s2")
    sp["stem_zh_template"] = "在定量与综合实验「{sc}」中，下列操作或数据处理规范完全正确的是？"
    sp["variant_pool"] = [
        {"sc": "对易水解、易氧化无水盐制备装置先通 $\\text{N}_2$ 排空气、后通 $\\text{N}_2$ 赶尽、尾端接干燥管", "ok": "反应前通 $\\text{N}_2$ 排尽空气防止氧化/水汽干扰，尾端接碱石灰干燥管防空气水汽倒灌并吸收尾气", "w1": "不检查气密性直接加热反应", "w2": "尾端不接干燥管直接敞口排向空气", "w3": "实验结束立即停止通气并打开装置"},
        {"sc": "气体吸收装置反应前的液差法气密性检验", "ok": "先关闭止水夹，向长颈漏斗加水形成密闭体系与液面差，静置观察液面差恒定不变则气密性良好", "w1": "直接加水观察液面变化，未关闭止水夹", "w2": "热液未冷却即直接进行气密性判定", "w3": "液面不断下降仍判定气密性良好"},
        {"sc": "重量法测定混合物组成实验中的沉淀洗涤与恒重判断", "ok": "过滤后洗涤沉淀至最后一次洗涤液无杂质离子，烘干冷却至恒重（两次称量差 $\\le 0.1\\text{ g}$ 或 $0.001\\text{ g}$）", "w1": "沉淀未洗涤即直接称量计算质量分数", "w2": "只烘干称量一次即认为已恒重", "w3": "计算产率时按过量反应物计算理论产量"},
        {"sc": "热重（TG）失重曲线分析晶体脱水或分解阶段", "ok": "以样品初始总质量为分母计算各阶段累计失重百分率，结合摩尔质量比确定中间产物", "w1": "以上一段剩余质量为分母计算本段失重对应初始样品的质量分数", "w2": "忽略结晶水只按无水物质量作为初始分母", "w3": "把高温放热峰等同于失重分解反应"},
        {"sc": "容量瓶配制一定物质的量浓度溶液的定容与误差判断", "ok": "溶液冷却至室温后转移定容，摇匀后若液面略低于刻度线不可再补加水", "w1": "摇匀后见液面略低于刻度线再补水至刻度线", "w2": "热溶液未冷却即定容导致冷却后浓度偏低", "w3": "定容时仰视刻度线导致所配溶液浓度偏高"},
    ]

    sp = _get_spec(all_banks, "h_chem.u13.t09.s3")
    for idx in (0, 1, 2):
        salt = ["\\text{FeCl}_3", "\\text{MgCl}_2", "\\text{AlCl}_3"][idx]
        sp["variant_pool"]["scenarios"][idx]["ok"] = f"在干燥 $\\text{{HCl}}$ 气流中加热蒸干 ${salt}$ 溶液以抑制水解，尾端接干燥管防潮"

    # 30. j_chem.u01.t05.s1: block solid -> tweezers; powder -> spatula
    sp = _get_spec(all_banks, "j_chem.u01.t05.s1")
    sp["stem_zh_template"] = "实验室需取用少量「{reagent}」放入试管中，正确的取用仪器与规范操作是？"
    sp["variant_pool"]["params"] = {}
    sp["variant_pool"]["scenarios"] = [
        {"reagent": "块状大理石", "opt_ok": "将试管横放，用镊子把大理石块放在试管口，再慢慢竖立试管使其滑入底部", "opt_w1": "将试管竖直，直接把大理石块丢入试管底部", "opt_w2": "用药匙将块状大理石直接倒入竖直试管中", "opt_w3": "用手直接拿取大理石块放入试管口"},
        {"reagent": "粉末状硫酸铜", "opt_ok": "将试管横放，用药匙（或纸槽）把硫酸铜粉末送入试管底部，再竖立试管", "opt_w1": "用镊子夹取硫酸铜粉末放入试管口", "opt_w2": "将粉末状硫酸铜直接从瓶口倒入竖直试管中", "opt_w3": "用药匙把粉末撒在试管内壁上"},
        {"reagent": "块状锌粒", "opt_ok": "将试管横放，用镊子夹取锌粒放在试管口，再慢慢竖立使其滑到底部", "opt_w1": "直接把锌粒丢入竖直试管底部", "opt_w2": "用胶头滴管吸取锌粒放入试管", "opt_w3": "用药匙将块状锌粒舀起丢入竖直试管"},
        {"reagent": "粉末状氧化铜", "opt_ok": "将试管横放，用药匙（或纸槽）把氧化铜粉末送至试管底部，再竖立试管", "opt_w1": "用镊子夹取氧化铜粉末放入试管底部", "opt_w2": "将氧化铜粉末直接向竖直试管倾倒", "opt_w3": "直接将玻璃棒蘸取氧化铜粉末放入试管"},
        {"reagent": "块状铁片", "opt_ok": "将试管横放，用镊子夹取铁片放在试管口，再慢慢竖立使其滑入底部", "opt_w1": "直接将铁片丢入竖直试管底部", "opt_w2": "用药匙将块状铁片强行塞入试管", "opt_w3": "用烧杯直接将铁片倒入竖直试管"},
    ]

    # 31. j_chem.u01.t05.s2: pouring vs dropper
    sp = _get_spec(all_banks, "j_chem.u01.t05.s2")
    sp["variant_pool"]["scenarios"][0]["opt_ok"] = "瓶塞倒放，标签向手心，试剂瓶口紧挨试管口缓缓倾倒"
    sp["variant_pool"]["scenarios"][0]["opt_w1"] = "瓶塞正放，标签背对手心，直接快速倾倒"
    sp["variant_pool"]["scenarios"][4]["opt_ok"] = "瓶塞倒放，标签向手心，试剂瓶口紧挨试管口缓缓倾倒"
    sp["variant_pool"]["scenarios"][4]["opt_w1"] = "瓶塞正放，标签背对手心，胶头滴管伸入试管"

    # 32. j_chem.u01.t07.s2 & s3 airtightness
    sp = _get_spec(all_banks, "j_chem.u01.t07.s2")
    sp["variant_pool"]["scenarios"][0] = {
        "sc": "将导管一端浸入水中，用手握紧试管，观察导管口现象",
        "ok": "导管一端浸入水中，用手握紧试管，若导管口有气泡冒出（松手后导管内形成一段水柱），则气密性良好",
        "w1": "导管未浸入水中就直接手握试管观察",
        "w2": "未液封长颈漏斗下端就手握试管检查气密性",
        "w3": "手握试管后产生气泡说明生成了二氧化碳气体",
    }
    sp["variant_pool"]["scenarios"][2] = {
        "sc": "用长颈漏斗加水至液封下端，夹紧止水夹并继续注水",
        "ok": "液封长颈漏斗下端并夹紧导管止水夹，继续加水后漏斗内形成一段稳定的水柱不下降，则气密性良好",
        "w1": "未先加水液封下端就夹紧止水夹手握试管",
        "w2": "长颈漏斗内水柱持续快速下降仍判断气密性良好",
        "w3": "认为水柱上升是因为反应生成了气体",
    }
    sp = _get_spec(all_banks, "j_chem.u01.t07.s3")
    sp["variant_pool"]["scenarios"][0] = {
        "sc": "使用带长颈漏斗的双孔塞装置检查气密性",
        "ok": "先向长颈漏斗加水液封下端并夹紧止水夹（或堵住导气管），再继续加水看漏斗内是否形成稳定液面差",
        "w1": "未液封长颈漏斗下端直接手握试管看导管口是否冒泡",
        "w2": "先手握试管，再将导管一端浸入水中",
        "w3": "认为冒泡是因为生成了二氧化碳气体",
    }
    sp["variant_pool"]["scenarios"][3] = {
        "sc": "检查带长颈漏斗的单孔/双孔发生装置气密性（微热法）",
        "ok": "先向长颈漏斗注水使下端形成液封，再将导管浸入水中，用手握住容器看导管口是否冒泡",
        "w1": "不液封长颈漏斗直接手握容器看导管口",
        "w2": "先手握容器，再将导管一端浸入水中",
        "w3": "把长颈漏斗当成反应容器直接加热",
    }

    # 33. j_chem.u02.t01.s3 (iron in air doesn't measure O2 like Hg/Cu/P), u02.t02.s1 (typo & P2O5 is solid!), u02.t02.s3 (Fe doesn't burn in air!)
    sp = _get_spec(all_banks, "j_chem.u02.t01.s3")
    sp["variant_pool"]["params"]["p"][4] = "磷"
    sp["variant_pool"]["scenarios"][4] = {
        "sc": "用镁条或磷与氧气反应认识氧气含量测定原理（对比红磷实验）",
        "ok": "化学变化，红磷燃烧生成固体 $\\text{P}_2\\text{O}_5$，消耗空气中氧气约占总体积 $1/5$",
        "w1": "物理变化，红磷只是受热升华混合",
        "w2": "红磷燃烧生成二氧化硫气体",
        "w3": "空气中氧气约占总质量的 $1/5$",
    }
    sp = _get_spec(all_banks, "j_chem.u02.t02.s1")
    sp["variant_pool"]["scenarios"][1]["w3"] = sp["variant_pool"]["scenarios"][1]["w3"].replace("红禁止燃烧", "红磷燃烧")
    sp["variant_pool"]["scenarios"][3] = {
        "sc": "红磷燃烧测定空气中氧气体积分数，实验结果偏大（超过 1/5）",
        "ok": "化学变化，红磷燃烧消耗氧气生成固体 $\\text{P}_2\\text{O}_5$；结果偏大可能是未夹紧止水夹或伸入燃匙过慢导致气体受热逸出",
        "w1": "结果偏大是因为红磷用量不足",
        "w2": "结果偏大是因为未冷却至室温就打开止水夹",
        "w3": "结果偏大是因为生成的 $\\text{P}_2\\text{O}_5$ 气体未冷凝",
    }
    sp = _get_spec(all_banks, "j_chem.u02.t02.s3")
    sp["stem_zh_template"] = "在测定空气中氧气含量实验中，围绕情境「{sc}」进行试剂替代评估，下列结论正确的是？"
    sp["variant_pool"] = [
        sp["variant_pool"]["scenarios"][0],
        sp["variant_pool"]["scenarios"][1],
        {"sc": "能否用铁丝替代红磷在空气中测定氧气含量", "ok": "不能，铁丝在空气中不能燃烧，无法充分消耗集气瓶中的氧气", "w1": "铁丝在空气中剧烈燃烧生成四氧化三铁，可以准确测定", "w2": "铁丝燃烧生成二氧化碳气体，可用来测定", "w3": "铁丝与氧气发生物理变化，不影响压强"},
        sp["variant_pool"]["scenarios"][3],
        {"sc": "用木炭替代红磷测定氧气含量时，瓶底预先加入足量氢氧化钠溶液", "ok": "木炭燃烧生成的 $\\text{CO}_2$ 被 $\\text{NaOH}$ 溶液吸收，瓶内压强差仍反映氧气体积", "w1": "氢氧化钠溶液会与空气中氮气反应", "w2": "木炭燃烧生成固体，无需氢氧化钠吸收", "w3": "加入氢氧化钠溶液后测量结果为氮气体积"},
    ]

    # 34. j_chem.u02.t06.s1: 2KMnO4 -> K2MnO4 + MnO2 + O2 (NOT 2K2O!)
    sp = _get_spec(all_banks, "j_chem.u02.t06.s1")
    for idx in (0, 4):
        sp["variant_pool"]["scenarios"][idx]["rxn_tex"] = "2\\text{KMnO}_4 \\xrightarrow{\\Delta} \\text{K}_2\\text{MnO}_4 + \\text{MnO}_2 + \\text{O}_2\\uparrow"

    # 35. j_chem.u02.t08.s1 & s2 typos
    sp = _get_spec(all_banks, "j_chem.u02.t08.s1")
    sp["variant_pool"]["scenarios"][4]["w3"] = "氧气占空气总质量的 $21\\%$"
    sp = _get_spec(all_banks, "j_chem.u02.t08.s2")
    sp["variant_pool"]["scenarios"][4]["sc"] = sp["variant_pool"]["scenarios"][4]["sc"].replace("过碳酸1钠", "过碳酸钠")

    # 36. j_chem.u03.t02.s1: Fe atoms & diamond covalent network, typo 物理的
    sp = _get_spec(all_banks, "j_chem.u03.t02.s1")
    sp["variant_pool"]["scenarios"][1]["ok"] = "化学变化，铁原子与氧原子重新组合生成新的四氧化三铁"
    sp["variant_pool"]["scenarios"][4]["ok"] = "化学变化，石墨变为金刚石过程中碳原子排列方式改变并形成新物质"
    sp["variant_pool"]["scenarios"][4]["w3"] = "物理变化，因为石墨变成金刚石形态变化缓慢"

    # 37. j_chem.u04.t01.s1 sc[2] & u04.t02.s2 sc[0/2/4]
    sp = _get_spec(all_banks, "j_chem.u04.t01.s1")
    sp["variant_pool"]["scenarios"][2]["ok"] = "化学变化，投药消毒时消毒剂与微生物发生化学反应达到杀菌目的"
    sp = _get_spec(all_banks, "j_chem.u04.t02.s2")
    for idx in (0, 2, 4):
        sp["variant_pool"]["scenarios"][idx]["opt_w3"] = "蒸馏得到的纯水属于硬水"

    # 38. j_chem.u05.t01.s2, u07.t02.s2, u08.t01.s1 (phys_proc vs rxn_zh)
    sp = _get_spec(all_banks, "j_chem.u05.t01.s2")
    sp["stem_zh_template"] = "某同学称“将 $\\,{m1}\\text{ g}$ 物质与 $\\,{m2}\\text{ g}$ 另一物质进行「{phys_proc}」（物理变化）后总质量为 $\\,{m_sum}\\text{ g}$，且密闭容器中「{rxn_zh}」反应前后总体积也一定相等，这两件事都体现质量守恒定律。”请分步诊断两处漏洞。"
    sp["variant_pool"]["scenarios"] = [
        {"phys_proc": "食盐溶解于水形成盐水", "rxn_zh": "铜粉与氧气加热反应生成氧化铜", "rxn_tex": "2\\text{Cu} + \\text{O}_2 \\xrightarrow{\\Delta} 2\\text{CuO}"},
        {"phys_proc": "酒精与水互溶形成混合液", "rxn_zh": "硫酸铜溶液与铁粉反应生成硫酸亚铁和铜", "rxn_tex": "\\text{CuSO}_4 + \\text{Fe} = \\text{FeSO}_4 + \\text{Cu}"},
        {"phys_proc": "蔗糖溶于温水形成糖水", "rxn_zh": "稀盐酸与碳酸钠反应生成氯化钠、水和二氧化碳", "rxn_tex": "2\\text{HCl} + \\text{Na}_2\\text{CO}_3 = 2\\text{NaCl} + \\text{H}_2\\text{O} + \\text{CO}_2\\uparrow"},
        {"phys_proc": "冰水混合后冰完全熔化", "rxn_zh": "镁条在氧气中燃烧生成氧化镁", "rxn_tex": "2\\text{Mg} + \\text{O}_2 \\xrightarrow{\\text{点燃}} 2\\text{MgO}"},
    ]
    sp = _get_spec(all_banks, "j_chem.u07.t02.s2")
    sp["stem_zh_template"] = "某同学称“将 $\\,{m1}\\text{ g}$ 铝块进行「{phys_proc}」（物理变化）后总质量不变，且 $\\,{m1}\\text{ g}$ 铝与 $\\,{m2}\\text{ g}$ 氧气发生「{rxn_zh}」前后总体积也一定相等。”请分步诊断两处漏洞。"
    sp["variant_pool"]["scenarios"] = [
        {"phys_proc": "铝块被压延成铝箔", "rxn_zh": "铝与氧气反应生成氧化铝保护膜", "rxn_tex": "4\\text{Al} + 3\\text{O}_2 = 2\\text{Al}_2\\text{O}_3"},
        {"phys_proc": "铝材经机械拉伸制成铝线", "rxn_zh": "铝与氧气反应生成致密氧化铝", "rxn_tex": "4\\text{Al} + 3\\text{O}_2 = 2\\text{Al}_2\\text{O}_3"},
        {"phys_proc": "铝锭在惰性保护下熔化后铸成铝锅", "rxn_zh": "铝表面氧化生成氧化铝薄膜", "rxn_tex": "4\\text{Al} + 3\\text{O}_2 = 2\\text{Al}_2\\text{O}_3"},
        {"phys_proc": "铝制水壶经表面打磨抛光", "rxn_zh": "铝与空气中氧气反应生成氧化铝", "rxn_tex": "4\\text{Al} + 3\\text{O}_2 = 2\\text{Al}_2\\text{O}_3"},
        {"phys_proc": "铝片裁剪制作易拉罐", "rxn_zh": "铝与氧气反应形成氧化铝保护层", "rxn_tex": "4\\text{Al} + 3\\text{O}_2 = 2\\text{Al}_2\\text{O}_3"},
    ]
    sp = _get_spec(all_banks, "j_chem.u08.t01.s1")
    sp["stem_zh_template"] = "某同学称“将 $\\,{m1}\\text{ g}$ 物质与 $\\,{m2}\\text{ g}$ 水进行「{phys_proc}」后形成均一稳定的溶液，且蒸馏水也均一稳定所以也是溶液。”请分步诊断两处漏洞。"
    sp["variant_pool"]["scenarios"] = [
        {"phys_proc": "少量硫酸铜晶体溶解于水中形成蓝色溶液", "rxn_zh": "硫酸铜溶解形成蓝色硫酸铜溶液", "rxn_tex": "\\text{CuSO}_4 + 5\\text{H}_2\\text{O} = \\text{CuSO}_4\\cdot 5\\text{H}_2\\text{O}"},
        {"phys_proc": "少量高锰酸钾晶体溶解于水中形成紫红色溶液", "rxn_zh": "高锰酸钾溶解形成紫红色溶液", "rxn_tex": "\\text{KMnO}_4(\\text{s}) \\xrightarrow{\\text{H}_2\\text{O}} \\text{K}^+ + \\text{MnO}_4^-"},
        {"phys_proc": "少量氯化钠固体溶解于水中形成无色溶液", "rxn_zh": "氯化钠溶解形成无色氯化钠溶液", "rxn_tex": "\\text{NaCl}(\\text{s}) \\xrightarrow{\\text{H}_2\\text{O}} \\text{Na}^+ + \\text{Cl}^-"},
        {"phys_proc": "少量七水硫酸亚铁晶体溶解于水中形成浅绿色溶液", "rxn_zh": "七水硫酸亚铁溶解形成浅绿色溶液", "rxn_tex": "\\text{FeSO}_4\\cdot 7\\text{H}_2\\text{O}(\\text{s}) \\xrightarrow{\\text{H}_2\\text{O}} \\text{Fe}^{2+} + \\text{SO}_4^{2-}"},
        {"phys_proc": "少量氯化铁晶体溶解于水中形成黄色溶液", "rxn_zh": "氯化铁溶解形成黄色溶液", "rxn_tex": "\\text{FeCl}_3(\\text{s}) \\xrightarrow{\\text{H}_2\\text{O}} \\text{Fe}^{3+} + 3\\text{Cl}^-"},
    ]

    # 39. j_chem.u06.t03.s3: fix ALL stoichiometry (M_CO2=44, M_CaCO3=100, M_H2O=18)!
    sp = _get_spec(all_banks, "j_chem.u06.t03.s3")
    sp["variant_pool"] = [
        {"sc": "将 $22\\text{ g}$ 二氧化碳通入足量澄清石灰水中，充分反应后生成的沉淀质量是多少？", "ok": "$50\\text{ g}$", "w1": "$22\\text{ g}$", "w2": "$10\\text{ g}$", "w3": "$25\\text{ g}$"},
        {"sc": "澄清石灰水检验二氧化碳时发生反应的化学方程式是？", "ok": "$\\text{CO}_2 + \\text{Ca(OH)}_2 = \\text{CaCO}_3\\downarrow + \\text{H}_2\\text{O}$", "w1": "$\\text{CO}_2 + \\text{Ca(OH)}_2 = \\text{CaCO}_3 + \\text{H}_2\\text{O}$", "w2": "$\\text{CO}_2 + \\text{Ca(OH)}_2 = \\text{CaCO}_3 + 2\\text{H}_2\\text{O}$", "w3": "$\\text{CO}_2 + 2\\text{Ca(OH)}_2 = \\text{CaCO}_3\\downarrow + \\text{H}_2\\text{O}$"},
        {"sc": "将 $44\\text{ g}$ 二氧化碳通入足量澄清石灰水中，充分反应后生成的碳酸钙沉淀质量是多少？", "ok": "$100\\text{ g}$", "w1": "$50\\text{ g}$", "w2": "$44\\text{ g}$", "w3": "$88\\text{ g}$"},
        {"sc": "将 $22\\text{ g}$ 二氧化碳通入足量澄清石灰水中，充分反应后生成的水的质量是多少？", "ok": "$9\\text{ g}$", "w1": "$18\\text{ g}$", "w2": "$4.5\\text{ g}$", "w3": "$11\\text{ g}$"},
        {"sc": "将 $11\\text{ g}$ 二氧化碳通入足量澄清石灰水中，充分反应后生成的碳酸钙沉淀质量是多少？", "ok": "$25\\text{ g}$", "w1": "$50\\text{ g}$", "w2": "$11\\text{ g}$", "w3": "$12.5\\text{ g}$"},
        {"sc": "将 $4.4\\text{ g}$ 二氧化碳通入足量澄清石灰水中，充分反应后生成的水的质量是多少？", "ok": "$1.8\\text{ g}$", "w1": "$3.6\\text{ g}$", "w2": "$0.9\\text{ g}$", "w3": "$4.4\\text{ g}$"},
        {"sc": "将 $8.8\\text{ g}$ 二氧化碳通入足量澄清石灰水中，充分反应后生成的沉淀质量是多少？", "ok": "$20\\text{ g}$", "w1": "$10\\text{ g}$", "w2": "$40\\text{ g}$", "w3": "$8.8\\text{ g}$"},
        {"sc": "将二氧化碳通入澄清石灰水中，生成的白色沉淀是什么？", "ok": "$\\text{CaCO}_3\\downarrow$", "w1": "$\\text{Ca(OH)}_2$", "w2": "$\\text{CaO}$", "w3": "$\\text{Na}_2\\text{CO}_3$"},
    ]

    # 40. j_chem.u06.t05.s2 (sc[0] & typo) and u06.t05.s3 (methane short-in long-out!)
    sp = _get_spec(all_banks, "j_chem.u06.t05.s2")
    sp["variant_pool"]["scenarios"][0] = {
        "sc": "收集一种易溶于水且密度比空气大的气体（如 $\\text{HCl}$）",
        "ok": "采用向上排空气法",
        "w1": "采用排水法",
        "w2": "采用向下排空气法",
        "w3": "采用排水法并用燃木条验满",
    }
    sp["variant_pool"]["scenarios"][2]["w3"] = "采用排水法并用燃着的木条验满"
    sp = _get_spec(all_banks, "j_chem.u06.t05.s3")
    sp["variant_pool"]["scenarios"][4] = {
        "sc": "使用多功能瓶收集甲烷（$\\text{CH}_4$，密度小于空气），采用排空气法",
        "ok": "短进长出，甲烷密度小于空气，聚集在集气瓶上方将空气从长管排出",
        "w1": "长进短出，认为甲烷直接沉在瓶底",
        "w2": "长进短出，认为气体都会从短管排出",
        "w3": "短进长出，但认为甲烷密度大于空气",
    }

    # 41. j_chem.u06.t09.s2 & s3
    sp = _get_spec(all_banks, "j_chem.u06.t09.s2")
    sp["variant_pool"]["scenarios"][2] = {
        "sc": "二氧化硫溶于水形成酸雨的初期反应",
        "ok": "化学变化，生成亚硫酸并逐步被氧化，初期反应方程式为 $\\text{SO}_2 + \\text{H}_2\\text{O} = \\text{H}_2\\text{SO}_3$",
        "w1": "物理变化，二氧化硫仅溶于水不发生化学反应",
        "w2": "直接一步生成硫酸 $\\text{SO}_2 + \\text{H}_2\\text{O} = \\text{H}_2\\text{SO}_4$",
        "w3": "生成碳酸和氧气 $\\text{SO}_2 + \\text{H}_2\\text{O} = \\text{H}_2\\text{CO}_3$",
    }
    sp["variant_pool"]["scenarios"][3] = {
        "sc": "氢气在氧气中燃烧制备清洁能源水",
        "ok": "化学变化，反应方程式为 $2\\text{H}_2 + \\text{O}_2 \\xrightarrow{\\text{点燃}} 2\\text{H}_2\\text{O}$，点燃前需验纯",
        "w1": "发生装置漏液封，反应生成过氧化氢",
        "w2": "混淆反应条件，错写为 $2\\text{H}_2 + \\text{O}_2 \\xrightarrow{\\text{加热}} 2\\text{H}_2\\text{O}$",
        "w3": "认为点燃任何纯度的氢气与空气混合气都不会爆炸",
    }
    sp["variant_pool"]["scenarios"][4] = {
        "sc": "石墨在高温高压和催化剂条件下转化为金刚石",
        "ok": "化学变化，两种不同碳单质发生转化，反应前后碳原子总数守恒",
        "w1": "物理变化，因为金刚石和石墨都只含碳元素",
        "w2": "认为石墨与金刚石的物理性质差异源于碳原子本身大小不同",
        "w3": "碳原子在转化过程中改变成了其他元素原子",
    }
    sp = _get_spec(all_banks, "j_chem.u06.t09.s3")
    sp["variant_pool"]["scenarios"][4] = {
        "sc": "烧碱（$\\text{NaOH}$）露置空气中吸收 $\\text{CO}_2$ 变质",
        "ok": "化学变化，生成了新物质 $\\text{Na}_2\\text{CO}_3$",
        "w1": "物理变化，因为只是表面潮解吸水",
        "w2": "物理变化，因为固体未发生剧烈现象",
        "w3": "化学变化，烧碱吸水潮解即生成了新物质",
    }

    # 42. j_chem.u07.t09.s1 & s3
    sp = _get_spec(all_banks, "j_chem.u07.t09.s1")
    sp["variant_pool"]["scenarios"][3] = {
        "sc": "铁钉放入未煮沸的普通自来水中且上半部分暴露于空气中",
        "ok": "铁钉会生锈（水线处最严重），因同时接触水和氧气",
        "w1": "铁钉不会生锈，因为铁钉大半浸泡在水中",
        "w2": "铁钉只会生锈在水底，因为水下氧气最多",
        "w3": "铁钉不会生锈，因缺少对照组",
    }
    sp["variant_pool"]["scenarios"][4] = {
        "sc": "铁钉表面涂油漆并放入潮湿空气中",
        "ok": "铁钉不易生锈，因为油漆隔绝了氧气和水",
        "w1": "铁钉仍会迅速生锈，因为油漆加速了氧化",
        "w2": "铁钉不会生锈，因为油漆与铁发生置换反应",
        "w3": "铁钉在没有水和氧气时也会快速生锈",
    }
    sp = _get_spec(all_banks, "j_chem.u07.t09.s3")
    sp["variant_pool"]["params"]["p"][3] = "稀氯化钠溶液"
    sp["variant_pool"]["scenarios"][3] = {
        "sc": "铁丝在稀氯化钠溶液中与空气接触生锈",
        "ok": "铁丝与氧气、水反应生锈，氯化钠电解质溶液加快锈蚀速率",
        "w1": "铁丝在干燥空气中也会迅速生锈",
        "w2": "氯化钠溶液能隔绝氧气防止生锈",
        "w3": "铁生锈不需要水或氧气参与",
    }
    sp["variant_pool"]["scenarios"][4] = {
        "sc": "铁粉与活性炭、氯化钠溶液混合制作暖宝宝发热",
        "ok": "铁粉发生缓慢氧化吸氧放热，氯化钠和活性炭加速吸氧腐蚀速率",
        "w1": "铁粉在不含氧气的密封蒸馏水中也能剧烈吸氧放热",
        "w2": "铁粉只发生物理状态变化而放热",
        "w3": "氯化钠降低了铁的熔点导致发热",
    }

    # 43. j_chem.u08.t01.s3 sc[1] duplicate ok/w3
    sp = _get_spec(all_banks, "j_chem.u08.t01.s3")
    sp["variant_pool"]["scenarios"][1]["w3"] = "物理变化，因为汽油乳化使油污分散成微小液滴"

    # 44. j_chem.u09.t01.s1 (dry CO2 does NOT turn dry litmus red!) & u09.t01.s2 sc[2] (脱水性)
    sp = _get_spec(all_banks, "j_chem.u09.t01.s1")
    sp["variant_pool"][0] = {
        "m": "干燥的紫色石蕊纸花",
        "n": "干燥的二氧化碳气体",
        "sc": "干燥的紫色石蕊纸花放入干燥的二氧化碳气体中",
        "ok": "纸花不变色，因 $\\text{CO}_2$ 本身不显酸性，遇水生成碳酸才使石蕊变红",
        "w1": "纸花立即变红，因二氧化碳直接使石蕊纸花变红",
        "w2": "纸花变成蓝色，生成了五氧化二磷",
        "w3": "石蕊纸花把二氧化碳染成红色",
    }
    sp["variant_pool"][3] = {
        "m": "喷水湿润的紫色石蕊纸花",
        "n": "二氧化碳气体",
        "sc": "喷水湿润的紫色石蕊纸花放入二氧化碳气体中",
        "ok": "纸花变红，因为二氧化碳与水反应生成碳酸使石蕊变红",
        "w1": "二氧化碳直接使干燥石蕊纸花变红",
        "w2": "二氧化碳与石蕊反应生成氯化亚铁",
        "w3": "纸花保持紫色不变",
    }
    sp = _get_spec(all_banks, "j_chem.u09.t01.s2")
    sp["variant_pool"]["scenarios"][2]["ok"] = "浓硫酸具有脱水性，能将木条纤维素中的氢、氧元素按水的组成比脱去而炭化变黑"

    # 45. j_chem.u09.t03.s3 sc[3]/sc[4] leak in ok
    sp = _get_spec(all_banks, "j_chem.u09.t03.s3")
    sp["variant_pool"]["scenarios"][3] = {
        "sc": "向生锈铁钉中加入足量稀盐酸，观察到铁锈先溶解、随后产生气泡",
        "ok": "铁锈（$\\text{Fe}_2\\text{O}_3$）与稀盐酸反应生成黄色 $\\text{FeCl}_3$ 溶液，过量盐酸继续与 $\\text{Fe}$ 反应生成 $\\text{H}_2$ 气体",
        "w1": "铁单质直接与稀盐酸反应生成黄色的 $\\text{FeCl}_3$ 和 $\\text{H}_2$",
        "w2": "只发生物理变化溶解，反应前后未产生新物质",
        "w3": "书写反应方程式 $\\text{Fe} + 2\\text{HCl} = \\text{FeCl}_2 + \\text{H}_2$ 时漏标气体符号 $\\uparrow$",
    }
    sp["variant_pool"]["scenarios"][4] = {
        "sc": "将铁锈（$\\text{Fe}_2\\text{O}_3$）加入过量稀硫酸中",
        "ok": "$\\text{Fe}_2\\text{O}_3 + 3\\text{H}_2\\text{SO}_4 = \\text{Fe}_2(\\text{SO}_4)_3 + 3\\text{H}_2\\text{O}$，溶液由无色变为黄色",
        "w1": "铁锈与稀硫酸反应生成浅绿色 $\\text{FeSO}_4$ 溶液并立即冒气泡",
        "w2": "铁锈不溶于稀硫酸，无明显现象",
        "w3": "硫酸亚铁溶液呈黄色，硫酸铁溶液呈浅绿色",
    }

    # 46. j_chem.u09.t04.s4 (CO2 + NaOH NO turbidity!) & u09.t05.s1 sc[4] & u09.t06.s3 (Na2CO3 doesn't decompose on heating!)
    sp = _get_spec(all_banks, "j_chem.u09.t04.s4")
    sp["stem_zh_template"] = "在证明「{sc}」的探究实验中，如何检验是否生成了新物质碳酸钠？"
    sp["variant_pool"] = [
        {"sc": "将二氧化碳通入氢氧化钠溶液中，溶液无明显现象", "ok": "反应生成 $\\text{Na}_2\\text{CO}_3$，取反应后溶液加足量稀酸冒泡或加 $\\text{CaCl}_2$ 产生白色沉淀即可证明", "w1": "将二氧化碳通入氢氧化钠溶液会直接变浑浊", "w2": "仅凭软塑料瓶变瘪就断定一定发生化学反应", "w3": "滴加酚酞溶液变红即证明生成了碳酸钠"},
        {"sc": "向氢氧化钠溶液中通入过量二氧化碳气体并验证产物", "ok": "反应无明显外观变化，滴加稀盐酸产生气泡（且对比通气前后）可验证碳酸盐生成", "w1": "观察到产生大量白色沉淀", "w2": "只加入少量稀盐酸未产生气泡就断定完全未反应", "w3": "向瓶中继续通入空气即可证明生成新物质"},
        {"sc": "用盛有氢氧化钠溶液的塑料瓶收集二氧化碳验证反应发生", "ok": "须增设等体积水作对比实验，并检验反应后溶液含 $\\text{CO}_3^{2-}$，排除溶于水引起的瓶瘪", "w1": "无需水的对比实验，仅瓶子变瘪就能证明化学反应", "w2": "直接加热溶液看是否析出纯碱沉淀", "w3": "用 $\\text{CuSO}_4$ 溶液看是否生成气泡检验 $\\text{CO}_3^{2-}$"},
        {"sc": "检验长期露置的氢氧化钠溶液是否因吸收二氧化碳而变质", "ok": "取样滴加足量稀盐酸有气泡生成，或滴加 $\\text{CaCl}_2$ 溶液产生白色沉淀", "w1": "直接滴加无色酚酞试液看是否变红", "w2": "通入二氧化碳观察是否出现白色浑浊", "w3": "加入 $\\text{NaCl}$ 溶液看是否分层"},
        {"sc": "设计实验证明二氧化碳与氢氧化钠反应生成了 $\\text{Na}_2\\text{CO}_3$", "ok": "向反应后溶液中加入足量稀盐酸（或氯化钡溶液），观察到产生气泡（或白色沉淀）", "w1": "观察到反应液直接浑浊即证明生成 $\\text{Na}_2\\text{CO}_3$", "w2": "加入 $\\text{Ca(OH)}_2$ 后测定 $\\text{OH}^-$ 仍存在即可证明未变质", "w3": "对比实验同时改变温度和溶质浓度"},
    ]
    sp = _get_spec(all_banks, "j_chem.u09.t05.s1")
    sp["variant_pool"]["scenarios"][4] = {
        "sc": "将稀硫酸滴入氢氧化钾溶液中",
        "ok": "观察到中和反应放热，生成 $\\text{K}_2\\text{SO}_4$ 和 $\\text{H}_2\\text{O}$",
        "w1": "无气泡或沉淀生成，认为未发生反应",
        "w2": "误认为溶解过程吸热",
        "w3": "化学方程式未配平",
    }
    sp = _get_spec(all_banks, "j_chem.u09.t06.s3")
    new_sc = []
    for item in sp["variant_pool"]:
        if "纯碱 $\\text{Na}_2\\text{CO}_3$ 加热" in item["sc"]:
            p_val = item["p"]
            new_sc.append({
                "p": p_val,
                "sc": f"将 ${p_val}\\text{{ g}}$ 纯碱 $\\text{{Na}}_2\\text{{CO}}_3$ 固体与 $\\text{{Ba(OH)}}_2$ 溶液混合，观察到有白色沉淀生成",
                "ok": "化学变化，生成 $\\text{BaCO}_3$ 沉淀，符合 $\\text{Na}_2\\text{CO}_3 + \\text{Ba(OH)}_2 = \\text{BaCO}_3\\downarrow + 2\\text{NaOH}$",
                "w1": "物理变化，因为 $\\text{Na}_2\\text{CO}_3$ 是碱，混合只是溶解",
                "w2": "纯碱 $\\text{Na}_2\\text{CO}_3$ 用酒精灯加热也会迅速分解产生 $\\text{CO}_2$ 气体",
                "w3": "化学变化，生成沉淀但未标沉淀符号 $\\text{Na}_2\\text{CO}_3 + \\text{Ba(OH)}_2 = \\text{BaCO}_3 + 2\\text{NaOH}$",
            })
        else:
            new_sc.append(item)
    sp["variant_pool"] = new_sc

    # 47. j_chem.u09.t09.s1 & s3
    sp = _get_spec(all_banks, "j_chem.u09.t09.s1")
    sp["variant_pool"]["scenarios"][2] = {
        "sc": "$\\text{NaOH}$ 暴露于空气中未变质（检验是否含 $\\text{Na}_2\\text{CO}_3$）",
        "ok": "加入足量稀盐酸无气泡产生（或加入 $\\text{CaCl}_2$ 溶液无白色沉淀），证明未变质",
        "w1": "直接滴加酚酞变红即说明一定未变质",
        "w2": "加入 $\\text{Ca(OH)}_2$ 检验后滴加酚酞可同时确定 $\\text{NaOH}$ 是否存在",
        "w3": "加入足量稀盐酸有大量气泡说明未变质",
    }
    sp = _get_spec(all_banks, "j_chem.u09.t09.s3")
    sp["variant_pool"]["scenarios"][4] = {
        "sc": "取少量生石灰干燥剂样品，加水后不放热，再滴加酚酞不变红，最后加稀盐酸有大量气泡",
        "ok": "生石灰样品已完全变质为碳酸钙（$\\text{CaCO}_3$）",
        "w1": "生石灰样品未变质，全是 $\\text{CaO}$",
        "w2": "生石灰样品部分变质为氢氧化钙，但加入稀盐酸无气泡",
        "w3": "只要含有 $\\text{CaO}$ 加水后酚酞依然不变红",
    }
    sp["variant_pool"]["scenarios"][2]["w3"] = "生石灰样品部分变质为氢氧化钙，但加入稀盐酸无气泡产生"

    # 48. j_chem.u10.t01.s3 (anhydrous CuSO4 tests water, NOT bulk drying!), u10.t02.s1, u10.t02.s3
    sp = _get_spec(all_banks, "j_chem.u10.t01.s3")
    sp["stem_zh_template"] = "在气体综合检验与除杂实验「{sc}」中，如何正确安排试剂的先后顺序？"
    sp["variant_pool"] = [
        {"sc": "先检验并再干燥含 $\\text{H}_2\\text{O}$ 蒸气的混合气体", "ok": "先通过无水 $\\text{CuSO}_4$（变蓝）检验水蒸气，再通过浓硫酸干燥除水", "w1": "先通过浓硫酸干燥，再通过无水 $\\text{CuSO}_4$ 检验原气体中的水", "w2": "用无水 $\\text{CuSO}_4$ 替代浓硫酸作为主要大量干燥剂，不检验直接通入 $\\text{NaOH}$", "w3": "先通过 $\\text{NaOH}$ 溶液再检验水蒸气"},
        {"sc": "检验并除去混合气体中的 $\\text{H}_2\\text{O}$ 和 $\\text{CO}_2$", "ok": "先用无水 $\\text{CuSO}_4$ 检验 $\\text{H}_2\\text{O}$，再用澄清石灰水检验 $\\text{CO}_2$、$\\text{NaOH}$ 溶液吸收 $\\text{CO}_2$，最后用浓硫酸干燥", "w1": "先通过 $\\text{NaOH}$ 溶液除 $\\text{CO}_2$，再用无水 $\\text{CuSO}_4$ 检验原水蒸气", "w2": "先通过浓硫酸，再通过 $\\text{NaOH}$ 后直接收集干燥气体", "w3": "用澄清石灰水既作 $\\text{CO}_2$ 检验又作主要大量吸收剂后不再干燥"},
        {"sc": "检验混合气体中的 $\\text{CO}$ 并验证反应产物", "ok": "先除尽原 $\\text{CO}_2$ 并复检、干燥后，再通过灼热 $\\text{CuO}$，最后通入澄清石灰水检验生成的 $\\text{CO}_2$", "w1": "不先除去原混合气中 $\\text{CO}_2$ 就直接通过灼热 $\\text{CuO}$ 后检验澄清石灰水", "w2": "先通过灼热 $\\text{CuO}$，再用无水 $\\text{CuSO}_4$ 证明原气含 $\\text{CO}$", "w3": "尾气中的 $\\text{CO}$ 直接排入空气不处理"},
        {"sc": "检验混合气体中的 $\\text{H}_2$（含少量 $\\text{H}_2\\text{O}$）", "ok": "先通过浓硫酸彻底干燥除水，再通过灼热 $\\text{CuO}$，最后用无水 $\\text{CuSO}_4$ 检验生成的水", "w1": "不预先干燥直接通过灼热 $\\text{CuO}$ 后用无水 $\\text{CuSO}_4$ 判定", "w2": "通过灼热 $\\text{CuO}$ 后直接通入澄清石灰水检验是否变浑浊", "w3": "用 $\\text{NaOH}$ 溶液作为无水检验水的试剂"},
        {"sc": "除去 $\\text{CO}$ 中的 $\\text{CO}_2$ 杂质并得到干燥 $\\text{CO}$", "ok": "先通过浓 $\\text{NaOH}$ 溶液充分吸收 $\\text{CO}_2$（可用澄清石灰水复检），再通过浓硫酸干燥", "w1": "通过点燃混杂气体以除去其中的 $\\text{CO}_2$", "w2": "先通过浓硫酸干燥，再通过浓 $\\text{NaOH}$ 溶液除 $\\text{CO}_2$", "w3": "只通过无水 $\\text{CuSO}_4$ 即可同时除尽 $\\text{CO}_2$ 和水蒸气"},
    ]

    sp = _get_spec(all_banks, "j_chem.u10.t02.s1")
    sp["variant_pool"]["scenarios"][0]["ok"] = "溶液中不含 $\\text{CO}_3^{2-}$ 和 $\\text{Ag}^+$，仍可能含有 $\\text{Cl}^-$ 或 $\\text{SO}_4^{2-}$"
    sp = _get_spec(all_banks, "j_chem.u10.t02.s3")
    sp["variant_pool"]["scenarios"][1] = {
        "sc": "四种无标签溶液两两混合，发现既有白色沉淀又有蓝色沉淀生成，部分沉淀溶于稀盐酸",
        "ok": "溶液包含 $\\text{Na}_2\\text{CO}_3$、$\\text{CuCl}_2$、$\\text{BaCl}_2$、$\\text{HCl}$（或 $\\text{NaOH}$、$\\text{CuSO}_4$ 等碱与铜盐配合）",
        "w1": "溶液包含 $\\text{Na}_2\\text{SO}_4$、$\\text{CuCl}_2$、$\\text{HCl}$、$\\text{NaCl}$（$\\text{Na}_2\\text{SO}_4$ 与 $\\text{CuCl}_2$ 不产生沉淀）",
        "w2": "溶液包含 $\\text{Na}_2\\text{CO}_3$、$\\text{AgNO}_3$、$\\text{HCl}$、$\\text{NaCl}$",
        "w3": "溶液包含 $\\text{Na}_2\\text{SO}_4$、$\\text{NaCl}$、$\\text{HCl}$、$\\text{KNO}_3$",
    }
    sp["variant_pool"]["scenarios"][4] = {
        "sc": "四种无标签溶液两两混合，同时生成蓝色沉淀与不溶于稀硝酸的白色沉淀",
        "ok": "溶液包含 $\\text{NaOH}$、$\\text{CuSO}_4$、$\\text{BaCl}_2$、$\\text{NaCl}$",
        "w1": "溶液包含 $\\text{Na}_2\\text{SO}_4$、$\\text{CuCl}_2$、$\\text{HCl}$、$\\text{NaCl}$",
        "w2": "溶液包含 $\\text{Na}_2\\text{CO}_3$、$\\text{AgNO}_3$、$\\text{HCl}$、$\\text{NaCl}$",
        "w3": "溶液包含 $\\text{Na}_2\\text{CO}_3$、$\\text{CuSO}_4$、$\\text{HCl}$、$\\text{NaCl}$",
    }

    # 49. j_chem.u10.t04.s1, s2, s3 & u10.t05.s3
    sp = _get_spec(all_banks, "j_chem.u10.t04.s1")
    sp["variant_pool"]["scenarios"][0] = {
        "sc": "在高温下煅烧某绿色固体，得到黑色固体和使澄清石灰水变浑浊的气体",
        "ok": "该物质是碱式碳酸铜，反应式为 $\\text{Cu}_2(\\text{OH})_2\\text{CO}_3 \\xrightarrow{\\Delta} 2\\text{CuO} + \\text{H}_2\\text{O} + \\text{CO}_2\\uparrow$",
        "w1": "该物质是碳酸钙，反应式为 $\\text{CaCO}_3 \\xrightarrow{\\text{高温}} \\text{CaO} + \\text{CO}_2\\uparrow$（$\\text{CaO}$ 为白色固体）",
        "w2": "该物质是氧化钙，反应式为 $\\text{CaO} + \\text{CO}_2 \\rightarrow \\text{CaCO}_3$",
        "w3": "该物质是木炭，反应式为 $\\text{C} + \\text{O}_2 \\xrightarrow{\\text{点燃}} \\text{CO}_2$",
    }
    sp["variant_pool"]["scenarios"][2]["ok"] = "该气体是一氧化碳，反应式为 $2\\text{CO} + \\text{O}_2 \\xrightarrow{\\text{点燃}} 2\\text{CO}_2$"
    sp["variant_pool"]["scenarios"][3] = {
        "sc": "将某无色气体通入氢氧化钠溶液中，无明显外观变化但加稀盐酸后有气泡产生",
        "ok": "该气体是二氧化碳，反应式为 $\\text{CO}_2 + 2\\text{NaOH} = \\text{Na}_2\\text{CO}_3 + \\text{H}_2\\text{O}$",
        "w1": "该气体是一氧化碳，反应式为 $\\text{CO} + 2\\text{NaOH} = \\text{Na}_2\\text{CO}_3 + \\text{H}_2\\text{O}$",
        "w2": "该气体是氧气，与氢氧化钠反应生成碳酸钠",
        "w3": "该气体是氢气，直接使氢氧化钠溶液变浑浊",
    }
    sp = _get_spec(all_banks, "j_chem.u10.t04.s2")
    sp["variant_pool"]["scenarios"][2] = {
        "sc": "将敞口放置一段时间的 $\\text{NaOH}$ 固体溶于水并滴加稀盐酸，产生气泡",
        "ok": "化学变化，$\\text{NaOH}$ 吸收 $\\text{CO}_2$ 变质生成 $\\text{Na}_2\\text{CO}_3$，加酸放出 $\\text{CO}_2$",
        "w1": "物理变化，$\\text{NaOH}$ 只是潮解吸水未产生新物质",
        "w2": "化学变化，气泡是 $\\text{NaOH}$ 与盐酸反应生成的 $\\text{H}_2$",
        "w3": "物理变化，因固体溶解时吸收或放出热量",
    }
    sp["variant_pool"]["scenarios"][3] = {
        "sc": "将 $\\text{Cu}$ 粉加入稀硫酸中，观察到无明显变化",
        "ok": "未发生化学反应，因为金属活动性顺序中 $\\text{Cu}$ 排在 $\\text{H}$ 后不与稀硫酸反应",
        "w1": "化学变化，生成 $\\text{CuSO}_4$ 和 $\\text{H}_2$",
        "w2": "化学变化，生成 $\\text{Cu}_2(\\text{SO}_4)_3$ 和 $\\text{H}_2$",
        "w3": "化学变化，生成 $\\text{CuCl}_3$ 和 $\\text{H}_2$",
    }
    sp["variant_pool"]["scenarios"][4] = {
        "sc": "将红棕色 $\\text{Fe}_2\\text{O}_3$ 固体加入稀盐酸中，观察到固体溶解、溶液变为黄色",
        "ok": "化学变化，生成 $\\text{FeCl}_3$ 和 $\\text{H}_2\\text{O}$，无气体产生",
        "w1": "物理变化，因为 $\\text{Fe}_2\\text{O}_3$ 只是溶解分散",
        "w2": "化学变化，生成 $\\text{FeCl}_2$ 和 $\\text{H}_2$ 气泡",
        "w3": "化学变化，反应时放出大量 $\\text{O}_2$ 气泡",
    }
    sp = _get_spec(all_banks, "j_chem.u10.t04.s3")
    sp["variant_pool"]["scenarios"][0] = {
        "sc": "将黑色粉末与木炭粉混合高温加热后得红色固体和使澄清石灰水变浑浊的气体",
        "ok": "黑色粉末为 $\\text{CuO}$，高温下被木炭还原生成红色金属 $\\text{Cu}$",
        "w1": "黑色粉末为 $\\text{Fe}_2\\text{O}_3$，高温还原生成红色固体 $\\text{Fe}$",
        "w2": "黑色粉末为 $\\text{CuO}$，仅单纯加热不加还原剂即可分解出 $\\text{Cu}$",
        "w3": "黑色粉末为 $\\text{MnO}_2$，被还原生成红色 $\\text{Cu}$",
    }
    sp["variant_pool"]["scenarios"][1] = {
        "sc": "向某蓝色溶液中滴加 $\\text{NaOH}$ 溶液，产生蓝色絮状沉淀",
        "ok": "原蓝色溶液可能为 $\\text{CuSO}_4$ 溶液（含 $\\text{Cu}^{2+}$）",
        "w1": "原溶液为无色的 $\\text{Fe}_2(\\text{SO}_4)_3$ 溶液",
        "w2": "生成的蓝色沉淀是 $\\text{Fe(OH)}_3$",
        "w3": "原溶液为 $\\text{NaCl}$ 溶液，生成白色沉淀",
    }
    sp = _get_spec(all_banks, "j_chem.u10.t05.s3")
    sp["variant_pool"]["scenarios"][1] = {
        "sc": "某溶液与氢氧化钠溶液反应生成蓝色沉淀，再加入稀硝酸沉淀溶解且无气泡",
        "ok": "该溶液可能含有铜离子，沉淀为 $\\text{Cu(OH)}_2\\downarrow$",
        "w1": "该溶液可能含有铁离子，生成红褐色 $\\text{Fe(OH)}_3\\downarrow$",
        "w2": "蓝色沉淀加稀硝酸溶解并剧烈放出氢气",
        "w3": "蓝色沉淀不溶于稀硝酸",
    }

    # 50. j_chem.u10.t08.s1, s2, u10.t09.s2
    sp = _get_spec(all_banks, "j_chem.u10.t08.s1")
    sp["variant_pool"]["scenarios"][0]["ok"] = "牛奶是钙元素的良好来源，钙是人体必需的常量元素"
    sp["variant_pool"]["scenarios"][3]["ok"] = "鸡蛋富含蛋白质，蛋白质是构成细胞的基本物质（机体生长与修补主要原料）"
    sp = _get_spec(all_banks, "j_chem.u10.t08.s2")
    sp["variant_pool"]["scenarios"][2] = {"sc": "缺锌", "ok": "影响生长发育，易引起食欲不振、生长迟缓、发育不良", "w1": "影响视力，易患夜盲症", "w2": "影响血红蛋白合成，易患贫血", "w3": "影响骨骼发育，易患佝偻病"}
    sp["variant_pool"]["scenarios"][3]["w3"] = "影响骨骼发育，易患佝偻病"
    sp = _get_spec(all_banks, "j_chem.u10.t09.s2")
    sp["variant_pool"]["scenarios"][3] = {"sc": "取一小块玻璃钢灼烧，无明显纤维烧纸味，质硬强度高", "ok": "复合材料，为玻璃钢（玻璃纤维与合成树脂复合）", "w1": "天然纤维，为棉", "w2": "天然纤维，为羊毛或蚕丝", "w3": "单一合成纤维，为涤纶"}

    # 51. Fix CJK p-with-unit mismatches in j_chem & j_phys
    sp = _get_spec(all_banks, "j_chem.u03.t01.s3")
    sp["stem_zh_template"] = "在「{sc}」探究实验中，请分步设计对比实验并判断变化类型及分子运动规律。"
    sp["variant_pool"].pop("params", None)
    sp = _get_spec(all_banks, "j_chem.u03.t02.s3")
    sp["stem_zh_template"] = "观察到「{sc}」，请判断该过程属于物理变化还是化学变化，并说明理由。"
    sp["variant_pool"].pop("params", None)
    sp = _get_spec(all_banks, "j_chem.u06.t01.s3")
    sp["stem_zh_template"] = "围绕「{sc}」的实验现象，请分步判断变化类型及物质分类。"
    sp["variant_pool"].pop("params", None)
    sp = _get_spec(all_banks, "j_phys.u08.t08.s3")
    sp["stem_zh_template"] = "杆秤秤砣状态为「{sc}」，请分析杆秤示数变化及最大称量是否改变。"
    sp["variant_pool"].pop("params", None)
    sp = _get_spec(all_banks, "j_phys.u12.t06.s2")
    sp["stem_zh_template"] = "在「{sc}」的电磁波传播分析中，请分步判断真空中波速与波长的关系。"
    sp["variant_pool"].pop("params", None)

    # 52. Decouple ALL remaining scenario_cartesian string-param cross-sampling in h_chem & j_chem
    for key, bdata in all_banks.items():
        if not (key.startswith("h_chem/") or key.startswith("j_chem/")):
            continue
        for sp in bdata["specs"]:
            vp = sp.get("variant_pool")
            if not isinstance(vp, dict) or vp.get("mode") != "scenario_cartesian":
                continue
            params = vp.get("params") or {}
            scenarios = vp.get("scenarios") or []
            if not params or not scenarios:
                continue
            # Any string-list parameter in params (e.g., p, m, proc, phenom) that isn't purely numeric
            # risks cross-sampling with scenarios!
            str_keys = [
                pk for pk, pvals in params.items()
                if isinstance(pvals, list) and any(isinstance(x, str) and not re.fullmatch(r"-?\d+(?:\.\d+)?", x.strip()) for x in pvals)
            ]
            if not str_keys:
                continue
            stem_all = json.dumps(
                [sp.get("stem_zh_template") or sp.get("stem_template") or "", sp.get("steps") or [], sp.get("eedi_choices") or [], sp.get("expected_answer_template") or ""],
                ensure_ascii=False,
            )
            for sk in str_keys:
                pvals = params.pop(sk)
                for i, sc_obj in enumerate(scenarios):
                    if isinstance(sc_obj, dict) and sk not in sc_obj:
                        sc_obj[sk] = pvals[i % len(pvals)]
            # If no numeric params remain, convert vp to plain list of scenarios
            if not params:
                sp["variant_pool"] = scenarios


def _fix_sub_scaffold(all_banks: dict[str, dict[str, Any]]) -> None:
    # A. Fix specific broken sub_scaffold expressions / ^2 / missing params
    sp = _get_spec(all_banks, "h_bio.u06.t04.s3")
    sp["variant_pool"]["params"] = {"a": [1, 3], "b": [1]}
    sp["variant_pool"]["derived"] = {
        "tot": "a * b",
        "w1": "a + b",
        "w2": "2 * (a + b)",
        "w3": "a + b + 4",
    }
    sp["stem_zh_template"] = "已知一对杂合子亲本杂交后，子代出现 ${a} : {b} : {a} : {b}$ 的表型比例（独立遗传），请推断亲本的基因型组合。"
    for st in sp.get("steps") or []:
        for h in st.get("hints") or []:
            if h.get("kind") == "sub_scaffold":
                if st["step_id"] == "s1":
                    h["sub_expected"] = "$\\text{AaBb} \\times \\text{aabb}$ 或 $\\text{AaBb} \\times \\text{Aabb}$"
                    h["sub_options"] = [
                        "$\\text{AaBb} \\times \\text{aabb}$ 或 $\\text{AaBb} \\times \\text{Aabb}$",
                        "$\\text{AABB} \\times \\text{aabb}$",
                        "$\\text{AaBb} \\times \\text{AaBb}$",
                    ]
                else:
                    h["sub_expected"] = "A、$\\text{AaBb} \\times \\text{Aabb}$ 型测交或单杂合自交组合"
                    h["sub_options"] = [
                        "A、$\\text{AaBb} \\times \\text{Aabb}$ 型测交或单杂合自交组合",
                        "B、$\\text{AaBb} \\times \\text{AaBb}$ 双杂合自交",
                        "C、$\\text{AABB} \\times \\text{aabb}$ 纯合亲本杂交",
                    ]

    # Specs needing derived keys for {c-1}, {h+1}, {dx**2 + dy**2}, etc.
    derived_additions: list[tuple[str, dict[str, str], dict[tuple[str, int], tuple[str, list[str] | None]]]] = [
        ("h_chem.u01.t10.s3", {"c_m1": "c - 1", "c_p1": "c + 1"}, {
            ("s2", 0): ("${c}$", ["${c}$", "${c_m1}$", "${c_p1}$"]),
        }),
        ("j_chem.u05.t02.s2", {"h_p1": "h + 1", "h_m1": "h - 1", "c_p1": "c + 1", "c_m1": "c - 1"}, {
            ("s1", 0): ("${h}$", ["${h}$", "${h_p1}$", "${h_m1}$"]),
            ("s2", 0): ("${c}$", ["${c}$", "${c_p1}$", "${c_m1}$"]),
        }),
        ("j_math.u05.t09.s2", {"grid_cnt": "(max_x - min_x + 1) * (max_y - min_y + 1)"}, {
            ("s2", 0): ("${grid_cnt}$", None),
        }),
        ("j_math.u08.t08.s2", {"sq_sum": "dx**2 + dy**2"}, {
            ("s1", 0): ("${sq_sum}$", None),
        }),
        ("j_math.u10.t05.s3", {"b_val": "x0 - y0 / k"}, {
            ("s1", 0): ("${b_val}$", None),
        }),
        ("j_math.u12.t04.s3", {"h2_sq": "r2 - d2sq / 4"}, {
            ("s1", 0): ("${h2_sq}$", None),
        }),
        ("j_math.u12.t12.s2", {"n_m1": "n - 1", "m_m1": "m - 1"}, {
            ("s1", 0): ("${n_m1}$", None),
            ("s2", 0): ("${m_m1}$", None),
        }),
        ("j_phys.u04.t01.s3", {"half_t": "t / 2"}, {
            ("s1", 0): ("${half_t}$", None),
        }),
        ("j_phys.u05.t07.s2", {"m_dv": "d * v"}, {
            ("s1", 0): ("${m_dv}$", ["${m_dv}$", "${d}$", "${v}$"]),
        }),
        ("j_phys.u08.t09.s3", {"G_tot": "G_obj + G_pulley"}, {
            ("s1", 0): ("${G_tot}$", None),
        }),
        ("j_phys.u09.t04.s3", {"q_eff": "round(Q * t2 / (t1 + t2), 4)"}, {
            ("s1", 0): ("${q_eff}$", None),
            ("s2", 0): ("$c_1 = \\frac{Q_1}{m \\times \\Delta T}$", ["$c_1 = \\frac{Q_1}{m \\times \\Delta T}$", "$c_1 = \\frac{Q}{m \\times \\Delta T}$"]),
        }),
        ("j_phys.u11.t08.s2", {"P_calc": "I_A**2 * R_ohm"}, {
            ("s2", 0): ("${P_calc}$", None),
        }),
    ]
    for kid, d_add, replacements in derived_additions:
        sp = _get_spec(all_banks, kid)
        vp = sp.get("variant_pool")
        if isinstance(vp, dict):
            vp.setdefault("derived", {}).update(d_add)
        for st in sp.get("steps") or []:
            sid = str(st.get("step_id") or "")
            sc_idx = 0
            for h in st.get("hints") or []:
                if h.get("kind") == "sub_scaffold":
                    key = (sid, sc_idx)
                    if key in replacements:
                        exp, opts = replacements[key]
                        h["sub_expected"] = exp
                        if opts is not None:
                            h["sub_options"] = opts
                    sc_idx += 1

    # Symbolic sub_scaffolds (no numeric params)
    for kid, mapping in [
        ("j_math.u13.t04.s3", {
            "s2": ("$100/p$", None),
        }),
        ("j_math.u13.t06.s3", {
            "s1": ("$BC/AB$", None),
            "s2": ("$CD/DE$", None),
        }),
        ("u_prob.u02.t06.s3", {
            "s1": ("$M/N$", ["$M/N$", "$M/(N-1)$", "$M/(N+1)$"]),
            "s2": ("$N-1$", ["$N-1$", "$N+1$", "$N$"]),
        }),
    ]:
        sp = _get_spec(all_banks, kid)
        for st in sp.get("steps") or []:
            if st.get("step_id") in mapping:
                exp, opts = mapping[st["step_id"]]
                for h in st.get("hints") or []:
                    if h.get("kind") == "sub_scaffold":
                        h["sub_expected"] = exp
                        if opts is not None:
                            h["sub_options"] = opts

    # Also fix j_math.u13.t04.s3 missing params / u_prob.u02.t06.s3 missing params if stem has {N} {M} {n}
    sp = _get_spec(all_banks, "u_prob.u02.t06.s3")
    if not sp.get("variant_pool"):
        sp["stem_zh_template"] = "设随机变量 $X \\sim H(N, M, n)$，即从总体 $N$ 件产品中不放回抽取 $n$ 件（其中次品有 $M$ 件），求 $X$ 的方差 $D(X)$。"

    sp = _get_spec(all_banks, "u_prob.u02.t03.s3")
    vp = sp.get("variant_pool")
    if isinstance(vp, dict):
        vp.setdefault("derived", {}).update({
            "pa_tex": "'-' + str(p) + ' \\cdot ' + str(a)",
            "pb_tex": "'-' + str(p) + ' \\cdot ' + str(b)",
        })
        for st in sp.get("steps") or []:
            for h in st.get("hints") or []:
                if h.get("kind") == "sub_scaffold":
                    if st["step_id"] == "s1":
                        h["sub_expected"] = "$1 - e^{{pa_tex}}$".replace("{{pa_tex}}", "{pa_tex}")
                        h["sub_options"] = ["$1 - e^{{pa_tex}}$".replace("{{pa_tex}}", "{pa_tex}"), "$e^{{pa_tex}}$".replace("{{pa_tex}}", "{pa_tex}")]
                    elif st["step_id"] == "s2":
                        h["sub_expected"] = "$(1 - e^{{pb_tex}}) - (1 - e^{{pa_tex}})$".replace("{{pb_tex}}", "{pb_tex}").replace("{{pa_tex}}", "{pa_tex}")
                        h["sub_options"] = [
                            "$(1 - e^{{pb_tex}}) - (1 - e^{{pa_tex}})$".replace("{{pb_tex}}", "{pb_tex}").replace("{{pa_tex}}", "{pa_tex}"),
                            "$(1 - e^{{pb_tex}}) + e^{{pa_tex}}$".replace("{{pb_tex}}", "{pb_tex}").replace("{{pa_tex}}", "{pa_tex}"),
                        ]

    # B. Wrap ALL remaining cat6_sub_scaffold_missing_dollar items cleanly in $...$
    def _needs_delim(t: str) -> bool:
        if not t or "$" in t:
            return False
        return bool(
            re.search(r"\\[A-Za-z]+|[_^]|[A-Za-z0-9]\s*[+\-*/=<>]\s*[A-Za-z0-9]", t)
            or re.search(r"(?:[A-Z][a-z]?\d+){2,}|[A-Z]\d+[+\-]?", t)
        )

    def _wrap_sub_val(val: str) -> str:
        s = val.strip()
        if not s or "$" in s:
            return val
        # Clean stray unicode arrows in chemical equations inside math
        # Case 1: Pure math / latex / variable expression (no CJK characters)
        if not _has_cjk(s):
            # Convert literal unicode arrows/symbols in pure formulas
            s_clean = s.replace("→", "\\rightarrow ").replace("×", "\\times ").replace("÷", "\\div ")
            # Wrap pure math/chem tokens or entire non-CJK string if it triggers _needs_delim
            if _needs_delim(s) or re.fullmatch(r"\{[A-Za-z_]\w*\}", s):
                # If chemical formula without \text (like C6H12O6 -> ... or H2, O2)
                if re.fullmatch(r"(?:[A-Z][a-z]?\d*)+(?:[+\-])?", s):
                    s_clean = re.sub(r"([A-Za-z]+)(\d+)", r"\\text{\1}_{\2}", s_clean)
                    if not "\\" in s_clean:
                        s_clean = f"\\text{{{s_clean}}}"
                    return f"${s_clean}$"
                if "g/mol" in s_clean or "m/s" in s_clean or "mol/L" in s_clean or "kg/m" in s_clean:
                    s_clean = re.sub(r"([A-Za-z]+/[A-Za-z]+)", r"\\text{\1}", s_clean)
                return f"${s_clean}$"
            return val

        # Case 2: Mixed Chinese + math/chem/units
        # Replace C6H12O6 → 2C2H5OH + 2CO2 or chemical formulas & math fragments selectively
        def _chem_tok(m: re.Match[str]) -> str:
            tok = m.group(0)
            tok_t = re.sub(r"([A-Za-z]+)", r"\\text{\1}", tok)
            tok_t = re.sub(r"(\d+)", r"_{\1}", tok_t)
            return f"${tok_t}$"

        out = s
        # Replace unicode arrows inside mixed chem equations first if sentence is an equation
        # Wrap units like (m/s), g/mol, m/s
        out = re.sub(r"\b(m/s\^2|m/s|km/h|g/mol|mol/L|kg/m\^3|J/kg|N/m)\b", lambda m: f"$\\text{{{m.group(1)}}}$", out)
        # Wrap expressions like F1 + F2 = {w1}, H = 5t^2 = {vh}, a <= x <= b
        out = re.sub(
            r"([A-Za-z0-9\\_{}]+(?:\s*[+\-*/=<>^]\s*[A-Za-z0-9\\_{}.]+)+)",
            lambda m: m.group(0) if "$" in m.group(0) else f"${m.group(1).strip()}$",
            out,
        )
        # Wrap standalone chemical formulas like O2, CO2, C6H12O6, H2O, CaCO3
        out = re.sub(r"(?<![A-Za-z$\\])(?:[A-Z][a-z]?\d+)+(?:[+\-])?(?![A-Za-z0-9_])", _chem_tok, out)
        # Wrap single formula like O2, H2, G1, G2, E2O, C/H
        out = re.sub(r"(?<![A-Za-z$\\])([A-Z]\d+[+\-]?)(?![A-Za-z0-9_])", _chem_tok, out)
        # If still triggers _needs_delim (e.g., C/H比例差异, 1/12, 8.2-10.0, (100+S), n(MnO2), \text{...}), wrap remaining patterns
        if _needs_delim(out):
            out = re.sub(r"([A-Za-z0-9.]+(?:\s*[+\-*/=<>^_]\s*[A-Za-z0-9.]+)+)", lambda m: f"${m.group(1)}$", out)
        if _needs_delim(out):
            out = re.sub(r"(\\[A-Za-z]+(?:\{[^}]*\})*)", lambda m: f"${m.group(1)}$", out)
        # Remove inner leading/trailing spaces inside $...$ while preserving outer spaces
        out = re.sub(r"\$([^$]+)\$", lambda m: "$" + m.group(1).strip() + "$", out)
        # Re-insert single space between CJK and $...$? Actually audit_bank_structural_quality checks `$ ... $` (inner spaces), outer spaces are fine!
        if _needs_delim(out):
            # Final fallback: replace ascii hyphen/slash between word/digit if purely prose like 碳-12 or 8.2-10.0
            out = re.sub(r"([A-Za-z0-9]+(?:\.[0-9]+)?)\s*([/\-])\s*([A-Za-z0-9]+(?:\.[0-9]+)?)", lambda m: f"${m.group(1)}{m.group(2)}{m.group(3)}$", out)
        return out

    # Better: normalize outer spaces around $...$ cleanly if CJK precedes/follows, keeping inner $...$ tight
    def _clean_sub_val(val: str) -> str:
        res = _wrap_sub_val(val)
        # Avoid `$a$$b$` -> `$a$ $b$`
        res = res.replace("$$", "$ $")
        return res

    for bdata in all_banks.values():
        for sp in bdata["specs"]:
            for st in sp.get("steps") or []:
                for h in st.get("hints") or []:
                    if h.get("kind") != "sub_scaffold":
                        continue
                    se = str(h.get("sub_expected") or "")
                    if se and _needs_delim(se):
                        h["sub_expected"] = _clean_sub_val(se)
                    opts = h.get("sub_options")
                    if isinstance(opts, list):
                        new_opts = []
                        for o in opts:
                            so = str(o)
                            new_opts.append(_clean_sub_val(so) if _needs_delim(so) else o)
                        h["sub_options"] = new_opts


def main() -> None:
    all_banks: dict[str, dict[str, Any]] = {}
    for bf in sorted(BANKS_ROOT.glob("*/*.json")):
        key = f"{bf.parent.name}/{bf.stem}"
        all_banks[key] = json.loads(bf.read_text(encoding="utf-8"))

    # 1. Strip internal IDs & unwrap CJK \,{var} across all specs
    for bdata in all_banks.values():
        for i, sp in enumerate(bdata["specs"]):
            sp = _strip_internal_ids(sp)
            _unwrap_cjk_thin_vars(sp)
            bdata["specs"][i] = sp

    # 2. Chemistry content & Cat3/Cat4/scenario-cartesian fixes
    _fix_chem_content(all_banks)

    # 3. sub_scaffold missing $ & broken {expr} fixes
    _fix_sub_scaffold(all_banks)

    # Write back preserving clean UTF-8 formatting
    for key, bdata in all_banks.items():
        bf = BANKS_ROOT / f"{key}.json"
        bf.write_text(json.dumps(bdata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Updated {len(all_banks)} bank files cleanly.")


if __name__ == "__main__":
    main()
