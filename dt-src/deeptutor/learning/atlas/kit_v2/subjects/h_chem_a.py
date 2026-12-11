"""High School Chemistry Kit v2 interactive template builders — Part A (5 templates)."""

from __future__ import annotations

import html as html_lib
import json
import re
from typing import Any

from ..shell import (
    _defs_4layer,
    _doc,
    _js_str,
    _safe_float,
    _safe_str,
    _seg_group,
)

def _build_chem_equilibrium(params: dict[str, Any]) -> str:
    k_val = _safe_float(params.get("k", 4.0), 4.0, lo=0.1, hi=1000.0)
    q_init = _safe_float(params.get("q", 1.0), 1.0, lo=0.1, hi=10.0)
    delta_h = _safe_float(params.get("delta_h", -92.0), -92.0, lo=-5000.0, hi=5000.0)
    inert = _safe_str(params.get("inert"), "none")
    if inert not in ("none", "const_V", "const_P"):
        inert = "none"
    seg_inert = _seg_group(
        "eq-inert",
        "选择恒容或恒压充入惰性气体",
        [("none", "无惰气扰动"), ("const_V", "恒容充惰气"), ("const_P", "恒压充惰气")],
        inert,
    )
    body = f"""<section class="ctrl-bar">
  <label for="eq-q">当前反应商 <i class="lk-var">Q</i>: <strong id="eq-qv">{q_init:.1f}</strong>
    <input id="eq-q" class="lk-slider" type="range" min="1" max="100" value="{int(round(q_init * 10))}" aria-label="调整反应商Q">
  </label>
  {seg_inert}
  <button type="button" id="eq-heat" aria-label="升温扰动">升温扰动</button>
  <button type="button" id="eq-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar">
  <span class="lk-kpi" id="eq-k-show">K = {k_val:.1f}</span>
  <span class="lk-kpi" id="eq-dir">方向: 正向移动</span>
  <span class="lk-kpi" id="eq-inert-out">惰气: 无扰动</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="反应商Q与平衡常数K及速率时间曲线">
      <title>反应商 Q 与平衡常数 K 及 v-t 速率曲线</title>
      <desc>左侧 Q/K 对数标尺与惰气活塞，右侧 v正/v逆-t 突变速率曲线</desc>
      {_defs_4layer("ceq")}
      <rect width="640" height="400" rx="10" fill="var(--surface)" stroke="var(--border)"/>
      <rect width="640" height="400" rx="10" fill="url(#ceq-dots)"/>
      <g data-s="1">
        <rect x="28" y="28" width="278" height="145" rx="8" fill="var(--bg)" fill-opacity="0.55" stroke="var(--border)"/>
        <text class="th lk-halo" x="167" y="54" text-anchor="middle">Q / K 对数标尺 (K仅受T影响)</text>
        <line x1="48" y1="106" x2="286" y2="106" stroke="var(--text)" stroke-width="2.2"/>
        <rect id="eq-qk-zone" x="145" y="94" width="44" height="24" rx="4" fill="url(#ceq-g-ok)"/>
        <line id="eq-k-mark" x1="167" y1="82" x2="167" y2="132" stroke="var(--info)" stroke-width="2.4"/>
        <text id="eq-k-svg" class="ve-el lk-halo" x="167" y="76" text-anchor="middle">K={k_val:.1f}</text>
        <circle id="eq-q-halo" cx="120" cy="106" r="14" fill="url(#ceq-halo)"/>
        <circle id="eq-q-dot" cx="120" cy="106" r="6" fill="var(--accent)" stroke="var(--surface)" stroke-width="2"/>
        <text id="eq-q-svg" class="ts lk-halo" x="120" y="148" text-anchor="middle">Q={q_init:.1f}</text>
      </g>
      <g data-s="2" data-ref="qk">
        <rect x="28" y="192" width="278" height="176" rx="8" fill="var(--bg)" fill-opacity="0.55" stroke="var(--border)"/>
        <text class="th lk-halo" x="167" y="218" text-anchor="middle">惰气与 ΔH={delta_h:.0f} kJ/mol 气缸</text>
        <rect x="52" y="236" width="230" height="92" rx="6" fill="var(--surface)" stroke="var(--text)" stroke-width="2"/>
        <rect id="eq-gas-fill" x="54" y="238" width="150" height="88" fill="url(#ceq-g-info)"/>
        <rect id="eq-piston" x="204" y="234" width="12" height="96" rx="2" fill="var(--accent)" stroke="var(--text)" stroke-width="1.4"/>
        <text id="eq-pist-lbl" class="ts lk-halo" x="167" y="352" text-anchor="middle">活塞锁定: 体积不变</text>
      </g>
      <g data-s="3">
        <rect x="322" y="28" width="290" height="340" rx="8" fill="var(--bg)" fill-opacity="0.55" stroke="var(--border)"/>
        <text class="th lk-halo" x="467" y="54" text-anchor="middle">v<tspan dy="0.25em" font-size="0.72em">正</tspan><tspan dy="-0.25em"> / v</tspan><tspan dy="0.25em" font-size="0.72em">逆</tspan><tspan dy="-0.25em"> - t 速率突变曲线</tspan></text>
        <line x1="354" y1="305" x2="594" y2="305" stroke="var(--text)" stroke-width="1.8" marker-end="url(#ceq-ah-txt)"/>
        <line x1="354" y1="305" x2="354" y2="82" stroke="var(--text)" stroke-width="1.8" marker-end="url(#ceq-ah-txt)"/>
        <text class="ts lk-var" x="342" y="88" text-anchor="end">v</text>
        <text class="ts lk-var" x="592" y="324">t</text>
        <path id="eq-varea" d="" fill="url(#ceq-g-acc)" opacity="0.7"/>
        <path id="eq-vf" fill="none" stroke="var(--accent)" stroke-width="2.4" d="M354 190 H460 L584 190"/>
        <path id="eq-vr" fill="none" stroke="var(--info)" stroke-width="2.2" stroke-dasharray="5 3" d="M354 190 H460 L584 190"/>
        <text class="ts lk-halo" x="396" y="102" fill="var(--accent)">实线 v<tspan dy="0.25em" font-size="0.72em">正</tspan></text>
        <text class="ts lk-halo" x="515" y="102" fill="var(--info)">虚线 v<tspan dy="0.25em" font-size="0.72em">逆</tspan></text>
        <text class="ve-el lk-halo" id="eq-vtag" x="470" y="346" text-anchor="middle">速率曲线: 平衡中</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span><span class="ve-ref" data-ref="qk">只有温度改变 <i class="lk-var">K</i></span>；恒容充惰气各物质浓度不变速率不变，恒压充惰气等效减压。</figcaption>
  <ol class="ve-cap">
    <li>剔除固体和纯液体，写对表达式 <i class="lk-var">Q</i>，与同温下 <i class="lk-var">K</i> 对比判移动方向。</li>
    <li>仅温度改变 <i class="lk-var">K</i>（放热升温 <i class="lk-var">K</i> 减小、吸热升温 <i class="lk-var">K</i> 增大）。</li>
    <li>恒容充惰气 <i class="lk-var">v</i><sub>正</sub>=<i class="lk-var">v</i><sub>逆</sub> 不突变；恒压充惰气容器扩容浓度降，向气体体积增大方向移动。</li>
  </ol>
</figure>"""
    js = (
        f"(function(){{var q=document.getElementById('eq-q'),qv=document.getElementById('eq-qv'),"
        f"ks=document.getElementById('eq-k-show'),ds=document.getElementById('eq-dir'),"
        f"seg=document.getElementById('eq-inert'),io=document.getElementById('eq-inert-out'),"
        f"vf=document.getElementById('eq-vf'),vr=document.getElementById('eq-vr'),va=document.getElementById('eq-varea'),"
        f"vt=document.getElementById('eq-vtag'),km=document.getElementById('eq-k-mark'),ksvg=document.getElementById('eq-k-svg'),"
        f"qd=document.getElementById('eq-q-dot'),qh=document.getElementById('eq-q-halo'),qsvg=document.getElementById('eq-q-svg'),"
        f"qz=document.getElementById('eq-qk-zone'),gf=document.getElementById('eq-gas-fill'),ps=document.getElementById('eq-piston'),pl=document.getElementById('eq-pist-lbl'),"
        f"hb=document.getElementById('eq-heat'),btn=document.getElementById('eq-reset'),"
        f"K={k_val},dH={delta_h},iv='{inert}';"
        f"function logX(val){{var lg=Math.log10(Math.max(0.1,Math.min(100,val)));return 75+((lg+1)/3)*190;}}"
        f"function upd(){{if(!q)return;var qval=(+q.value)/10;"
        f"if(qv)qv.textContent=qval.toFixed(1);"
        f"if(ks)ks.textContent='K = '+K.toFixed(1);"
        f"var kx=logX(K),qx=logX(qval);"
        f"if(km){{km.setAttribute('x1',kx.toFixed(1));km.setAttribute('x2',kx.toFixed(1));}}"
        f"if(ksvg){{ksvg.setAttribute('x',kx.toFixed(1));ksvg.textContent='K='+K.toFixed(1);}}"
        f"if(qz)qz.setAttribute('x',(kx-22).toFixed(1));"
        f"if(qd)qd.setAttribute('cx',qx.toFixed(1));if(qh)qh.setAttribute('cx',qx.toFixed(1));"
        f"if(qsvg){{qsvg.setAttribute('x',qx.toFixed(1));qsvg.textContent='Q='+qval.toFixed(1);}}"
        f"var msg=Math.abs(qval-K) < 0.08?'平衡态 (Q=K)':(qval < K?'正向移动 (Q<K)':'逆向移动 (Q>K)');"
        f"if(ds)ds.textContent='方向: '+msg;"
        f"var itxt='惰气: 无扰动',fPath='M354 190 H460 L584 190',rPath='M354 190 H460 L584 190',aPath='M354 190 L584 190 Z',vtxt='速率曲线: 平衡中',pw=150,ptxt='活塞锁定: 体积不变';"
        f"if(iv==='const_V'){{itxt='恒容充惰气: 浓度不变, v正=v逆, 不移动';vtxt='恒容充惰气: 速率不变';ptxt='恒容锁定: 压强增但浓度不变';}}"
        f"else if(iv==='const_P'){{itxt='恒压充惰气: 等效减压, 向气体增多方向移动';fPath='M354 156 H452 L452 248 L584 218';rPath='M354 156 H452 L452 204 L584 218';aPath='M452 248 L584 218 L452 204 Z';vtxt='恒压充惰气: 速率骤降';pw=208;ptxt='恒压扩容: 活塞右移减压';}}"
        f"else if(qval < K-0.08){{fPath='M354 132 L584 190';rPath='M354 248 L584 190';aPath='M354 132 L584 190 L354 248 Z';vtxt='Q < K: v正 > v逆 (正向)';}}"
        f"else if(qval > K+0.08){{fPath='M354 248 L584 190';rPath='M354 132 L584 190';aPath='M354 248 L584 190 L354 132 Z';vtxt='Q > K: v逆 > v正 (逆向)';}}"
        f"if(gf)gf.setAttribute('width',String(pw));if(ps)ps.setAttribute('x',String(54+pw));if(pl)pl.textContent=ptxt;"
        f"if(io)io.textContent=itxt;if(vf)vf.setAttribute('d',fPath);if(vr)vr.setAttribute('d',rPath);if(va)va.setAttribute('d',aPath);if(vt)vt.textContent=vtxt;}}"
        f"if(seg){{var btns=seg.querySelectorAll('button');for(var i=0;i<btns.length;i++){{(function(bt){{bt.addEventListener('click',function(){{iv=bt.getAttribute('data-val')||bt.value;for(var j=0;j<btns.length;j++){{btns[j].setAttribute('aria-pressed',btns[j]===bt?'true':'false');}}upd();}});}})(btns[i]);}}}}"
        f"if(q){{q.addEventListener('input',upd);q.addEventListener('change',upd);}}"
        f"if(hb)hb.addEventListener('click',function(){{K=dH < 0?Math.max(0.5,K*0.6):Math.min(999,K*1.5);upd();}});"
        f"if(btn)btn.addEventListener('click',function(){{K={k_val};iv='{inert}';if(q)q.value='{int(round(q_init * 10))}';"
        f"if(seg){{var btns=seg.querySelectorAll('button');for(var j=0;j<btns.length;j++){{btns[j].setAttribute('aria-pressed',btns[j].getAttribute('data-val')===iv?'true':'false');}}}}upd();}});"
        f"upd();}})();"
    )
    return _doc(
        register="instrument",
        title="化学平衡移动与 Q/K 及速率曲线仪",
        subtitle="对比反应商 Q 与平衡常数 K，联动恒容/恒压充惰气与 v-t 速率曲线",
        body_html=body,
        script_js=js,
    )


_SUBSCRIPT_MAP = str.maketrans("₀₁₂₃₄₅₆₇₈₉", "0123456789")
_SVG_SUB_MAP = str.maketrans("₀₁₂₃₄₅₆₇₈₉", "0123456789")
_SVG_SUP_MAP = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻", "0123456789+-")
_SVG_CHEM_ELEMENTS = frozenset(
    {
        "H", "He", "Li", "Be", "B", "C", "N", "O", "F", "Ne",
        "Na", "Mg", "Al", "Si", "P", "S", "Cl", "Ar", "K", "Ca",
        "Sc", "Ti", "V", "Cr", "Mn", "Fe", "Co", "Ni", "Cu", "Zn",
        "Ga", "Ge", "As", "Se", "Br", "Kr", "Rb", "Sr", "Y", "Zr",
        "Nb", "Mo", "Tc", "Ru", "Rh", "Pd", "Ag", "Cd", "In", "Sn",
        "Sb", "Te", "I", "Xe", "Cs", "Ba", "La", "Ce", "Pr", "Nd",
        "Pm", "Sm", "Eu", "Gd", "Tb", "Dy", "Ho", "Er", "Tm", "Yb",
        "Lu", "Hf", "Ta", "W", "Re", "Os", "Ir", "Pt", "Au", "Hg",
        "Tl", "Pb", "Bi", "Po", "At", "Rn", "Fr", "Ra", "Ac", "Th",
        "Pa", "U",
    }
)
_SVG_CHEM_TOK_RE = re.compile(
    r"(\^[+-]?\d*[+-]?|[₀₁₂₃₄₅₆₇₈₉]+|[⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻]+|"
    r"\d*(?:[A-Z][a-z]?\d*|\([A-Za-z0-9]+\)\d+)+|[A-Za-z]\d{1,2})"
)


def _split_svg_chem_tok(tok: str) -> list[tuple[str, str]] | None:
    m0 = re.match(r"^(\d*)([\s\S]*)$", tok)
    coef = m0.group(1) if m0 else ""
    body = m0.group(2) if m0 else tok
    if not body or not re.search(r"\d", body):
        return None
    if re.fullmatch(r"[A-Za-z]\d{1,2}", tok):
        return [("n", tok[0]), ("sub", tok[1:])]
    segs: list[tuple[str, str]] = [("n", coef)] if coef else []
    pos = 0
    for m in re.finditer(r"([A-Z][a-z]?)(\d*)|([()])(\d*)", body):
        if m.start() != pos:
            return None
        pos = m.end()
        if m.group(1):
            if m.group(1) not in _SVG_CHEM_ELEMENTS:
                return None
            segs.append(("n", m.group(1)))
            if m.group(2):
                segs.append(("sub", m.group(2)))
        else:
            segs.append(("n", m.group(3)))
            if m.group(4):
                segs.append(("sub", m.group(4)))
    return segs if pos == len(body) else None


def _svg_chem_text(raw: str) -> str:
    """Render chemical formulas, ions, and e- into SVG ``<tspan dy>`` markup."""
    if not raw:
        return ""
    parts: list[tuple[str, str]] = []
    last = 0
    for m in _SVG_CHEM_TOK_RE.finditer(raw):
        all_tok = m.group(0)
        idx, end = m.start(), m.end()
        if all_tok.startswith("^"):
            if idx > last:
                parts.append(("n", raw[last:idx]))
            parts.append(("sup", all_tok[1:]))
            last = end
        elif re.fullmatch(r"[₀₁₂₃₄₅₆₇₈₉]+", all_tok):
            if idx > last:
                parts.append(("n", raw[last:idx]))
            parts.append(("sub", all_tok.translate(_SVG_SUB_MAP)))
            last = end
        elif re.fullmatch(r"[⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻]+", all_tok):
            if idx > last:
                parts.append(("n", raw[last:idx]))
            parts.append(("sup", all_tok.translate(_SVG_SUP_MAP)))
            last = end
        else:
            b_ok = idx == 0 or not raw[idx - 1].isalnum()
            a_ok = end == len(raw) or not raw[end].isalnum()
            is_id = bool(re.fullmatch(r"[A-Za-z]\d{1,2}", all_tok)) and end < len(raw) - 1 and raw[end] == "-" and raw[end + 1].isdigit()
            c_parts = _split_svg_chem_tok(all_tok) if (b_ok and a_ok and not is_id) else None
            if c_parts:
                if idx > last:
                    parts.append(("n", raw[last:idx]))
                parts.extend(c_parts)
                last = end
    if last < len(raw):
        parts.append(("n", raw[last:]))

    merged: list[tuple[str, str]] = []
    for k, v in parts:
        if not v:
            continue
        if k == "n" and merged and merged[-1][0] == "n":
            merged[-1] = ("n", merged[-1][1] + v)
        else:
            merged.append((k, v))

    out: list[str] = []
    pdy = 0.0
    for k, v in merged:
        esc = html_lib.escape(v)
        if k == "sub":
            dyv = 0.25 - pdy
            out.append(f'<tspan dy="{dyv:.2f}em" font-size="0.72em">{esc}</tspan>')
            pdy = 0.25
        elif k == "sup":
            dyv = -0.35 - pdy
            out.append(f'<tspan dy="{dyv:.2f}em" font-size="0.72em">{esc}</tspan>')
            pdy = -0.35
        else:
            if abs(pdy) > 1e-4:
                out.append(f'<tspan dy="{-pdy:.2f}em">{esc}</tspan>')
                pdy = 0.0
            else:
                out.append(esc)
    if abs(pdy) > 1e-4:
        out.append(f'<tspan dy="{-pdy:.2f}em">&#8203;</tspan>')
    return "".join(out)
_ALKALI_METALS = frozenset({"Li", "Na", "K", "Rb", "Cs"})
_ALKALINE_EARTH = frozenset({"Be", "Mg", "Ca", "Sr", "Ba", "Zn", "Cd"})
_HALOGENS = frozenset({"Cl", "Br", "I"})
_POLY_ANION_OX: tuple[tuple[str, dict[str, int]], ...] = (
    ("Cr2O7", {"Cr": 6, "O": -2}),
    ("MnO4", {"Mn": 7, "O": -2}),
    ("S2O8", {"S": 7, "O": -2}),
    ("S2O3", {"S": 2, "O": -2}),
    ("C2O4", {"C": 3, "O": -2}),
    ("ClO4", {"Cl": 7, "O": -2}),
    ("ClO3", {"Cl": 5, "O": -2}),
    ("ClO2", {"Cl": 3, "O": -2}),
    ("ClO", {"Cl": 1, "O": -2}),
    ("SO4", {"S": 6, "O": -2}),
    ("SO3", {"S": 4, "O": -2}),
    ("NO3", {"N": 5, "O": -2}),
    ("NO2", {"N": 3, "O": -2}),
    ("CO3", {"C": 4, "O": -2}),
    ("PO4", {"P": 5, "O": -2}),
    ("CrO4", {"Cr": 6, "O": -2}),
    ("NH4", {"N": -3, "H": 1}),
    ("OH", {"O": -2, "H": 1}),
)


def _expand_chem_atoms(formula: str) -> dict[str, int]:
    tokens = re.findall(r"[A-Z][a-z]?|\d+|\(|\)", formula)
    stack: list[dict[str, int]] = [{}]
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if tok == "(":
            stack.append({})
        elif tok == ")":
            grp = stack.pop() if len(stack) > 1 else {}
            mult = 1
            if i + 1 < len(tokens) and tokens[i + 1].isdigit():
                mult = int(tokens[i + 1])
                i += 1
            top = stack[-1]
            for el, cnt in grp.items():
                top[el] = top.get(el, 0) + cnt * mult
        elif re.fullmatch(r"[A-Z][a-z]?", tok):
            cnt = 1
            if i + 1 < len(tokens) and tokens[i + 1].isdigit():
                cnt = int(tokens[i + 1])
                i += 1
            top = stack[-1]
            top[tok] = top.get(tok, 0) + cnt
        i += 1
    while len(stack) > 1:
        grp = stack.pop()
        for el, cnt in grp.items():
            stack[-1][el] = stack[-1].get(el, 0) + cnt
    return stack[0]


def _parse_chem_species(raw_term: str) -> tuple[int, str, dict[str, int], dict[str, float]]:
    t = raw_term.strip().translate(_SUBSCRIPT_MAP)
    t = re.sub(r"^(浓|稀|微热|加热)\s*", "", t)
    t = t.replace("^", "").replace("{", "").replace("}", "")
    m_coef = re.match(r"^(\d+)(?=[A-Z(])", t)
    coef = int(m_coef.group(1)) if m_coef else 1
    body = t[m_coef.end() :] if m_coef else t
    charge = 0
    m_chg = re.search(r"(\d*)([+-])\Z", body)
    if m_chg:
        qn = int(m_chg.group(1)) if m_chg.group(1) else 1
        charge = qn if m_chg.group(2) == "+" else -qn
        body = body[: m_chg.start()]
    body = re.sub(r"[^A-Za-z0-9()]", "", body)
    atoms = _expand_chem_atoms(body)
    ox: dict[str, float] = {}
    if not atoms:
        return coef, body or raw_term.strip(), atoms, ox
    if len(atoms) == 1:
        el = next(iter(atoms))
        ox[el] = charge / max(1, atoms[el])
        return coef, body, atoms, ox
    if body in ("Na2O2", "K2O2", "H2O2", "BaO2"):
        for el in atoms:
            ox[el] = -1.0 if el == "O" else (1.0 if el in ("H", "Na", "K") else 2.0)
        return coef, body, atoms, ox
    if body == "FeS2":
        return coef, body, atoms, {"Fe": 2.0, "S": -1.0}
    if body in ("NaH", "KH", "CaH2", "LiH"):
        for el in atoms:
            ox[el] = -1.0 if el == "H" else (2.0 if el == "Ca" else 1.0)
        return coef, body, atoms, ox
    for pat, mapping in _POLY_ANION_OX:
        if pat in body:
            for el, val in mapping.items():
                if el in atoms:
                    ox[el] = float(val)
    for el in atoms:
        if el in ox:
            continue
        if el in _ALKALI_METALS:
            ox[el] = 1.0
        elif el in _ALKALINE_EARTH:
            ox[el] = 2.0
        elif el == "Al":
            ox[el] = 3.0
        elif el == "Ag":
            ox[el] = 1.0
        elif el == "F":
            ox[el] = -1.0
        elif el == "H":
            ox[el] = 1.0
        elif el == "O":
            ox[el] = -2.0
    unknown = [el for el in atoms if el not in ox]
    if len(unknown) == 1:
        u = unknown[0]
        known_sum = sum(ox[e] * atoms[e] for e in atoms if e != u)
        ox[u] = (charge - known_sum) / max(1, atoms[u])
    elif len(unknown) == 2:
        hal = [el for el in unknown if el in _HALOGENS or el == "S"]
        if len(hal) == 1:
            ox[hal[0]] = -2.0 if hal[0] == "S" else -1.0
            other = [el for el in unknown if el != hal[0]][0]
            known_sum = sum(ox[e] * atoms[e] for e in atoms if e != other)
            ox[other] = (charge - known_sum) / max(1, atoms[other])
    return coef, body, atoms, ox


def _fmt_val(v: float) -> str:
    if abs(v - round(v)) < 1e-6:
        iv = int(round(v))
        return f"+{iv}" if iv > 0 else str(iv)
    return f"{v:+.1f}" if v > 0 else f"{v:.1f}"


def _val_to_y(v: float) -> int:
    # Map valence [+6 .. -2] onto y=[76 .. 252] so boxes stay inside 400px SVG and clear top pill
    clamped = max(-3.0, min(7.0, v))
    y = int(round(190 - clamped * 18))
    return max(76, min(252, y))


def _infer_chem_redox_info(eq_raw: str) -> dict[str, Any]:
    eq_norm = re.sub(r"\s*(?:→|⟶|⇌|==|->|=)\s*", "=", eq_raw.strip())
    sides = eq_norm.split("=", 1)
    lhs_raw = sides[0] if sides else eq_raw.strip()
    rhs_raw = sides[1] if len(sides) > 1 else ""
    split_re = re.compile(r"\s+\+\s+|(?<![0-9+-])\+(?=[A-Z0-9(])")
    lhs_terms = [x.strip() for x in split_re.split(lhs_raw) if x.strip()] if lhs_raw else []
    rhs_terms = [x.strip() for x in split_re.split(rhs_raw) if x.strip()] if rhs_raw else []
    lhs_parsed = [_parse_chem_species(t) for t in lhs_terms]
    rhs_parsed = [_parse_chem_species(t) for t in rhs_terms]

    l_by_el: dict[str, list[tuple[int, str, int, float]]] = {}
    r_by_el: dict[str, list[tuple[int, str, int, float]]] = {}
    for coef, body, atoms, ox in lhs_parsed:
        for el, val in ox.items():
            l_by_el.setdefault(el, []).append((coef, body, atoms.get(el, 1), val))
    for coef, body, atoms, ox in rhs_parsed:
        for el, val in ox.items():
            r_by_el.setdefault(el, []).append((coef, body, atoms.get(el, 1), val))

    ox_changes: list[tuple[str, float, float, int, str, str]] = []
    red_changes: list[tuple[str, float, float, int, str, str]] = []
    disprop_el: tuple[str, float, float, float, str, str] | None = None
    comprop_el: tuple[str, float, float, float, str, str] | None = None

    for el, l_list in l_by_el.items():
        r_list = r_by_el.get(el, [])
        if not r_list:
            continue
        l_vals = sorted({round(x[3], 3) for x in l_list})
        r_vals = sorted({round(x[3], 3) for x in r_list})
        if len(l_vals) == 1 and len(r_vals) >= 2 and r_vals[0] < l_vals[0] < r_vals[-1]:
            disprop_el = (el, l_vals[0], r_vals[0], r_vals[-1], l_list[0][1], " + ".join(x[1] for x in r_list[:2]))
        if len(r_vals) == 1 and len(l_vals) >= 2 and l_vals[0] < r_vals[0] < l_vals[-1]:
            comprop_el = (el, r_vals[0], l_vals[0], l_vals[-1], " & ".join(x[1] for x in l_list[:2]), r_list[0][1])
        for c_l, b_l, cnt_l, vl in l_list:
            for c_r, b_r, cnt_r, vr in r_list:
                if abs(vr - vl) > 1e-4:
                    n_e = max(1, int(round(min(c_l * cnt_l, c_r * cnt_r) * abs(vr - vl))))
                    if vr > vl:
                        ox_changes.append((el, vl, vr, n_e, b_l, b_r))
                    else:
                        red_changes.append((el, vl, vr, n_e, b_l, b_r))

    # Prefer non-H/O changes unless only H/O changed
    ox_non_ho = [c for c in ox_changes if c[0] not in ("H", "O")] or ox_changes
    red_non_ho = [c for c in red_changes if c[0] not in ("H", "O")] or red_changes

    if ox_non_ho and red_non_ho:
        ox0 = ox_non_ho[0]
        red0 = red_non_ho[0]
        ne_tot = max(ox0[3], red0[3])
        if ne_tot <= 0:
            ne_tot = 1
        red_label = f"{red0[0]}({_fmt_val(red0[1])}) → {red0[0]}({_fmt_val(red0[2])})"
        ox_label = f"{ox0[0]}({_fmt_val(ox0[1])}) → {ox0[0]}({_fmt_val(ox0[2])})"
        dbl_left = f"反应物: {ox0[4]}({_fmt_val(ox0[1])}), {red0[4]}({_fmt_val(red0[1])})"
        dbl_right = f"产物: {ox0[5]}({_fmt_val(ox0[2])}), {red0[5]}({_fmt_val(red0[2])})"
        sgl_left = f"还原剂: {ox0[4]} ({ox0[0]} {_fmt_val(ox0[1])})"
        sgl_right = f"氧化剂: {red0[4]} ({red0[0]} {_fmt_val(red0[1])})"
        sgl_arc = f"单线桥: {ne_tot}e⁻ ({ox0[4]} → {red0[4]})"
        dbl_arc = f"失 {ne_tot}e⁻ ({ox0[0]}) / 得 {ne_tot}e⁻ ({red0[0]})"
        xfer = f"转移 {ne_tot}e⁻ (得失相等)"
        cap_e = f"{ne_tot}e<sup>&minus;</sup>"
        left_y = _val_to_y(red0[1])
        right_y = _val_to_y(ox0[1])
    elif disprop_el is not None:
        el, vm, vlo, vhi, lb, rb = disprop_el
        red_label = f"{el}({_fmt_val(vm)}) → {el}({_fmt_val(vlo)})"
        ox_label = f"{el}({_fmt_val(vm)}) → {el}({_fmt_val(vhi)})"
        dbl_left = f"同元素氧化还原: {lb}({_fmt_val(vm)})"
        dbl_right = f"歧化产物: {rb}"
        sgl_left = f"失电子部分: {el}({_fmt_val(vm)}→{_fmt_val(vhi)})"
        sgl_right = f"得电子部分: {el}({_fmt_val(vm)}→{_fmt_val(vlo)})"
        sgl_arc = f"单线桥: 分子内/间 {el} 电子转移"
        dbl_arc = f"{el} 既升({_fmt_val(vhi)})又降({_fmt_val(vlo)})"
        xfer = "歧化电子转移 (得失相等)"
        cap_e = "<i>n</i>e<sup>&minus;</sup>"
        left_y, right_y = _val_to_y(vlo), _val_to_y(vhi)
    else:
        l_disp = " + ".join(x[1] for x in lhs_parsed[:2]) or eq_raw[:18]
        r_disp = " + ".join(x[1] for x in rhs_parsed[:2]) or "产物"
        red_label = f"反应物: {l_disp}"
        ox_label = f"产物: {r_disp}"
        dbl_left = f"反应物: {l_disp}"
        dbl_right = f"产物: {r_disp}"
        sgl_left = f"反应物侧: {l_disp}"
        sgl_right = f"产物侧: {r_disp}"
        sgl_arc = "单线桥: 还原剂 → 氧化剂 (ne⁻)"
        dbl_arc = "双线桥: 升价失电子 / 降价得电子"
        xfer = "标定化合价核对转移 e⁻"
        cap_e = "<i>n</i>e<sup>&minus;</sup>"
        left_y, right_y = 136, 196

    if comprop_el is not None:
        el, vm, vlo, vhi, lb, rb = comprop_el
        disp_left = f"{lb} ({_fmt_val(vlo)} & {_fmt_val(vhi)})"
        disp_right = f"归中产物 {rb}({_fmt_val(vm)})"
        disp_arc = "归中仅靠拢 · 价态绝不交叉"
        disp_rule = f"归中: {el} 不同价态向 {_fmt_val(vm)} 靠拢"
    elif disprop_el is not None:
        el, vm, vlo, vhi, lb, rb = disprop_el
        disp_left = f"同元素: {lb}({_fmt_val(vm)})"
        disp_right = f"歧化: {rb} ({_fmt_val(vlo)}/{_fmt_val(vhi)})"
        disp_arc = f"歧化自 {el}({_fmt_val(vm)}) 分出: 降→{_fmt_val(vlo)} / 升→{_fmt_val(vhi)}"
        disp_rule = "歧化: 同一元素既升又降"
    else:
        disp_left = dbl_left
        disp_right = dbl_right
        disp_arc = "若同元素多价态并存: 归中不交叉 / 歧化分高低"
        disp_rule = "歧化/归中规则: 价态只靠拢不交叉"

    return {
        "left_label": red_label,
        "right_label": ox_label,
        "left_y": left_y,
        "right_y": right_y,
        "xfer": xfer,
        "cap_e": cap_e,
        "dbl_left": dbl_left,
        "dbl_right": dbl_right,
        "dbl_arc": dbl_arc,
        "sgl_left": sgl_left,
        "sgl_right": sgl_right,
        "sgl_arc": sgl_arc,
        "disp_left": disp_left,
        "disp_right": disp_right,
        "disp_arc": disp_arc,
        "disp_rule": disp_rule,
    }


def _build_chem_redox_stepper(params: dict[str, Any]) -> str:
    title_eq = _safe_str(params.get("equation"), "2FeCl3 + Cu = 2FeCl2 + CuCl2")
    info = _infer_chem_redox_info(title_eq)
    bridge = _safe_str(params.get("bridge"), "double")
    if bridge not in ("double", "single", "disprop"):
        bridge = "double"
    medium = _safe_str(params.get("medium"), "neutral")
    if medium not in ("neutral", "acid", "base"):
        medium = "neutral"
    seg_bridge = _seg_group(
        "rx-bridge",
        "选择氧化还原线桥标法",
        [("double", "双线桥"), ("single", "单线桥"), ("disprop", "歧化/归中")],
        bridge,
    )
    seg_medium = _seg_group(
        "rx-medium",
        "选择酸碱中性介质补项",
        [("neutral", "中性 H₂O"), ("acid", "酸性 H⁺/H₂O"), ("base", "碱性 OH⁻/H₂O")],
        medium,
    )
    rungs = "".join(
        f'<line x1="76" y1="{y}" x2="604" y2="{y}" stroke="var(--border)" stroke-width="1" stroke-dasharray="3 4"/>'
        f'<text class="ts" x="64" y="{y + 4}" text-anchor="end">{lbl}</text>'
        for y, lbl in ((78, "+6"), (114, "+4"), (148, "+3"), (182, "+2"), (236, "0"), (286, "-2"))
    )
    ly = int(info["left_y"])
    ry = int(info["right_y"])
    med_badge = "中性 (直接 H₂O 配平)"
    med_svg = "步骤3: 原子与电荷守恒复核"
    med_chg = "电荷天平: 左净电荷 = 右净电荷"
    if medium == "acid":
        med_badge = "酸性补项: 缺O侧补H₂O, 对侧补2H⁺"
        med_svg = "步骤3: 酸性介质补 H⁺/H₂O"
        med_chg = "电荷天平: 禁止出现 OH⁻"
    elif medium == "base":
        med_badge = "碱性补项: 缺O侧补2OH⁻, 对侧补H₂O"
        med_svg = "步骤3: 碱性介质补 OH⁻/H₂O"
        med_chg = "电荷天平: 禁止出现 H⁺"
    init_left = info["sgl_left"] if bridge == "single" else (info["disp_left"] if bridge == "disprop" else info["left_label"])
    init_right = info["sgl_right"] if bridge == "single" else (info["disp_right"] if bridge == "disprop" else info["right_label"])
    init_arc = info["sgl_arc"] if bridge == "single" else (info["disp_arc"] if bridge == "disprop" else info["xfer"])
    info_json = json.dumps(
        {
            "dl": info["dbl_left"],
            "dr": info["dbl_right"],
            "da": info["dbl_arc"],
            "sl": info["sgl_left"],
            "sr": info["sgl_right"],
            "sa": info["sgl_arc"],
            "pl": info["disp_left"],
            "pr": info["disp_right"],
            "pa": info["disp_arc"],
            "pru": info["disp_rule"],
        },
        ensure_ascii=False,
    )
    body = f"""<section class="ctrl-bar">
  <span class="pill" id="rx-eq-pill">反应式: {html_lib.escape(title_eq, quote=True)}</span>
  {seg_bridge}
  {seg_medium}
  <button type="button" id="rx-check" aria-label="核对守恒">核对原子与电荷</button>
  <button type="button" id="rx-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar">
  <span class="lk-kpi" id="rx-status">守恒核验: 待检</span>
  <span class="lk-kpi" id="rx-pad">介质规则: {med_badge}</span>
  <span class="lk-kpi" id="rx-chg">{med_chg}</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="双线桥单线桥与介质电荷平衡步进">
      <title>氧化还原价态阶梯与线桥步进</title>
      <desc>按化合价阶梯排布元素节点，绘制贝塞尔单双线桥弧线与归中不交叉高亮</desc>
      {_defs_4layer("crx")}
      <rect width="640" height="400" rx="10" fill="var(--surface)" stroke="var(--border)"/>
      <rect width="640" height="400" rx="10" fill="url(#crx-dots)"/>
      <text class="ts lk-halo" x="34" y="42">化合价</text>
      <line x1="74" y1="54" x2="74" y2="306" stroke="var(--border-bright)" stroke-width="1.5"/>
      {rungs}
      <g data-s="1">
        <rect id="rx-lbox" x="96" y="{ly}" width="198" height="52" rx="8" fill="url(#crx-g-info)" stroke="var(--info)" stroke-width="2"/>
        <text class="th lk-halo" id="rx-left" x="195" y="{ly + 31}" text-anchor="middle">{_svg_chem_text(init_left)}</text>
      </g>
      <g data-s="1">
        <rect id="rx-rbox" x="372" y="{ry}" width="198" height="52" rx="8" fill="url(#crx-g-acc)" stroke="var(--accent)" stroke-width="2"/>
        <text class="th lk-halo" id="rx-right" x="471" y="{ry + 31}" text-anchor="middle">{_svg_chem_text(init_right)}</text>
      </g>
      <g data-s="2" data-ref="ebridge">
        <circle id="rx-halo" cx="335" cy="110" r="24" fill="url(#crx-halo)" opacity="0.7"/>
        <path id="rx-arc1" fill="none" stroke="var(--accent)" stroke-width="2.4" marker-end="url(#crx-ah-acc)" d="M372 {ry + 10} C350 98, 316 98, 294 {ly + 10}"/>
        <path id="rx-arc2" fill="none" stroke="var(--info)" stroke-width="2.2" stroke-dasharray="5 3" marker-end="url(#crx-ah-info)" d="M294 {ly + 42} C316 288, 350 288, 372 {ry + 42}"/>
        <rect x="218" y="24" width="234" height="28" rx="14" fill="var(--surface)" stroke="var(--accent)" stroke-width="1.5"/>
        <text class="ve-el lk-halo" id="rx-arc-t" x="335" y="43" text-anchor="middle">{_svg_chem_text(init_arc)}</text>
      </g>
      <g data-s="3" class="ve-vals">
        <rect id="rx-med-box" x="120" y="324" width="400" height="32" rx="8" fill="var(--accent-dim)" stroke="var(--border-bright)" stroke-width="1.6"/>
        <text class="th lk-halo" id="rx-med-svg" x="320" y="345" text-anchor="middle">{_svg_chem_text(med_svg)}</text>
        <text class="ts lk-halo" id="rx-rule-svg" x="320" y="382" text-anchor="middle">双线桥: 同种元素由反应物指向产物</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span><span class="ve-ref" data-ref="ebridge">电子守恒与介质补项</span>（{html_lib.escape(title_eq)}）：得电子总数 = 失电子总数 = {info["cap_e"]}；先平电子，再按介质补 H<sup>+</sup>/OH<sup>&minus;</sup>/H<sub>2</sub>O 平电荷。</figcaption>
  <ol class="ve-cap">
    <li>标价态找还原剂（升失氧）与氧化剂（降得还）；归中反应价态只靠拢不交叉。</li>
    <li>单线桥仅从失电子的还原剂指向得电子的氧化剂，只标 <i class="lk-var">n</i>e<sup>&minus;</sup> 不写“得/失”。</li>
    <li>缺氧补项：酸性环境用 H<sup>+</sup> 与 H<sub>2</sub>O 平衡电荷与 H/O；碱性环境用 OH<sup>&minus;</sup> 与 H<sub>2</sub>O。</li>
  </ol>
</figure>"""
    js = (
        "(function(){var chk=document.getElementById('rx-check'),st=document.getElementById('rx-status'),"
        "bm=document.getElementById('rx-bridge'),mm=document.getElementById('rx-medium'),"
        "pad=document.getElementById('rx-pad'),chg=document.getElementById('rx-chg'),"
        "lb=document.getElementById('rx-lbox'),rb=document.getElementById('rx-rbox'),"
        "a1=document.getElementById('rx-arc1'),a2=document.getElementById('rx-arc2'),hl=document.getElementById('rx-halo'),"
        "mbox=document.getElementById('rx-med-box'),"
        "rl=document.getElementById('rx-left'),rr=document.getElementById('rx-right'),"
        "at=document.getElementById('rx-arc-t'),rs=document.getElementById('rx-rule-svg'),"
        "ms=document.getElementById('rx-med-svg'),btn=document.getElementById('rx-reset');"
        "var bv='" + bridge + "',mv='" + medium + "',eqStr=" + _js_str(title_eq) + ",ri=" + info_json + ";"
        "function normEq(s){var sub='₀₁₂₃₄₅₆₇₈₉';for(var k=0;k<10;k++)s=s.split(sub.charAt(k)).join(''+k);"
        "return s.replace(/⟶|→|⇌|==|->|=/g,'=');}"
        "function parseAtoms(body){var st=[{}],re=/[A-Z][a-z]?|\\d+|\\(|\\)/g,toks=[],m;"
        "while((m=re.exec(body))!==null)toks.push(m[0]);"
        "for(var i=0;i<toks.length;i++){var tk=toks[i];if(tk==='(')st.push({});"
        "else if(tk===')'){var g=st.length>1?st.pop():{};var mu=1;if(i+1<toks.length&&toks[i+1].length>0&&!/\\D/.test(toks[i+1])){mu=parseInt(toks[++i],10);}"
        "var top=st[st.length-1];for(var e in g)top[e]=(top[e]||0)+g[e]*mu;}"
        "else if(tk.charAt(0)>='A'&&tk.charAt(0)<='Z'){var cnt=1;if(i+1<toks.length&&toks[i+1].length>0&&!/\\D/.test(toks[i+1])){cnt=parseInt(toks[++i],10);}"
        "var top2=st[st.length-1];top2[tk]=(top2[tk]||0)+cnt;}}return st[0];}"
        "function parseSide(str){var atoms={},chg=0;var terms=str.split(/\\s+\\+\\s+/);"
        "for(var i=0;i<terms.length;i++){var t=terms[i].trim().replace(/[↑↓\\x5e\\{\\}]/g,'');if(!t)continue;"
        "var k=0;while(k<t.length&&t.charAt(k)>='0'&&t.charAt(k)<='9')k++;var coef=k>0?parseInt(t.slice(0,k),10):1,body=t.slice(k);"
        "var lc=body.charAt(body.length-1);if(lc==='+'||lc==='-'){var sgn=(lc==='+'?1:-1),j=body.length-2;"
        "while(j>=0&&body.charAt(j)>='0'&&body.charAt(j)<='9')j--;var qn=(j<body.length-2)?parseInt(body.slice(j+1,body.length-1),10):1;"
        "chg+=sgn*qn*coef;body=body.slice(0,j+1);}"
        "var am=parseAtoms(body);for(var el in am)atoms[el]=(atoms[el]||0)+am[el]*coef;}"
        "return {atoms:atoms,chg:chg};}"
        "function checkEq(raw){var s=normEq(raw).split('=');if(s.length!==2)return {ok:false,msg:'格式须含等号'};"
        "var L=parseSide(s[0]),R=parseSide(s[1]),keys={},diffs=[];"
        "for(var k in L.atoms)keys[k]=1;for(var k in R.atoms)keys[k]=1;"
        "for(var k in keys){var lv=L.atoms[k]||0,rv=R.atoms[k]||0;if(lv!==rv)diffs.push(k+'('+lv+'≠'+rv+')');}"
        "if(L.chg!==R.chg)diffs.push('电荷('+L.chg+'≠'+R.chg+')');"
        "return diffs.length===0?{ok:true,msg:'原子守恒 ✓ · 净电荷'+L.chg+'='+R.chg+' ✓'}:{ok:false,msg:'不守恒: '+diffs.join(', ')};}"
        "function upd(){if(bv==='double'){"
        "if(lb)lb.setAttribute('y','140');if(rl){rl.setAttribute('y','171');rl.textContent=ri.dl;}"
        "if(rb)rb.setAttribute('y','140');if(rr){rr.setAttribute('y','171');rr.textContent=ri.dr;}"
        "if(a1){a1.setAttribute('d','M294 150 C316 92, 350 92, 372 150');a1.setAttribute('marker-end','url(#crx-ah-acc)');}"
        "if(a2){a2.style.display='inline';a2.setAttribute('d','M294 182 C316 268, 350 268, 372 182');a2.setAttribute('marker-end','url(#crx-ah-info)');}"
        "if(hl){hl.setAttribute('cx','335');hl.setAttribute('cy','92');}"
        "if(at)at.textContent=ri.da;if(rs)rs.textContent='双线桥: 同种元素由反应物指向产物';}"
        "else if(bv==='single'){"
        "if(lb)lb.setAttribute('y','172');if(rl){rl.setAttribute('y','203');rl.textContent=ri.sl;}"
        "if(rb)rb.setAttribute('y','130');if(rr){rr.setAttribute('y','161');rr.textContent=ri.sr;}"
        "if(a1){a1.setAttribute('d','M294 182 C316 100, 350 100, 372 140');a1.setAttribute('marker-end','url(#crx-ah-acc)');}"
        "if(a2)a2.style.display='none';if(hl){hl.setAttribute('cx','335');hl.setAttribute('cy','108');}"
        "if(at)at.textContent=ri.sa;if(rs)rs.textContent='单线桥: 还原剂指向氧化剂';}"
        "else{"
        "if(lb)lb.setAttribute('y','148');if(rl){rl.setAttribute('y','179');rl.textContent=ri.pl;}"
        "if(rb)rb.setAttribute('y','148');if(rr){rr.setAttribute('y','179');rr.textContent=ri.pr;}"
        "if(a1){a1.setAttribute('d','M294 158 C316 96, 350 96, 372 158');a1.setAttribute('marker-end','url(#crx-ah-acc)');}"
        "if(a2){a2.style.display='inline';a2.setAttribute('d','M294 190 C316 264, 350 264, 372 190');a2.setAttribute('marker-end','url(#crx-ah-info)');}"
        "if(at)at.textContent=ri.pa;if(rs)rs.textContent=ri.pru;"
        "if(hl){hl.setAttribute('cx','335');hl.setAttribute('cy','148');}}"
        "var ptxt='介质规则: 中性 (直接 H₂O 配平)',mtxt='步骤3: 中性 H2O 配平',ctxt='电荷天平: 左净电荷 = 右净电荷',mcol='var(--border-bright)';"
        "if(mv==='acid'){ptxt='酸性补项: 缺O侧补H₂O, 对侧补2H⁺';mtxt='步骤3: 酸性介质补 H⁺/H2O';ctxt='电荷天平: 禁止出现 OH⁻';mcol='var(--risk)';}"
        "else if(mv==='base'){ptxt='碱性补项: 缺O侧补2OH⁻, 对侧补H₂O';mtxt='步骤3: 碱性介质补 OH⁻/H2O';ctxt='电荷天平: 禁止出现 H⁺';mcol='var(--info)';}"
        "if(mbox)mbox.setAttribute('stroke',mcol);if(pad)pad.textContent=ptxt;if(ms)ms.textContent=mtxt;if(chg)chg.textContent=ctxt;"
        "if(window.__lkNormSvg)window.__lkNormSvg();}"
        "function wireSeg(seg,getSet){if(!seg)return;var btns=seg.querySelectorAll('button');for(var i=0;i<btns.length;i++){(function(bt){bt.addEventListener('click',function(){getSet(bt.getAttribute('data-val')||bt.value);for(var j=0;j<btns.length;j++){btns[j].setAttribute('aria-pressed',btns[j]===bt?'true':'false');}upd();});})(btns[i]);}}"
        "wireSeg(bm,function(v){bv=v;});wireSeg(mm,function(v){mv=v;});"
        "if(chk)chk.addEventListener('click',function(){var res=checkEq(eqStr);"
        "if(a1)a1.setAttribute('stroke',res.ok?'var(--ok)':'var(--risk)');"
        "if(st)st.textContent='守恒核验: '+res.msg;});"
        "if(btn)btn.addEventListener('click',function(){bv='" + bridge + "';mv='" + medium + "';"
        "if(a1)a1.setAttribute('stroke','var(--accent)');if(st)st.textContent='守恒核验: 待检';"
        "if(bm){var b1=bm.querySelectorAll('button');for(var j=0;j<b1.length;j++)b1[j].setAttribute('aria-pressed',b1[j].getAttribute('data-val')===bv?'true':'false');}"
        "if(mm){var b2=mm.querySelectorAll('button');for(var j=0;j<b2.length;j++)b2[j].setAttribute('aria-pressed',b2[j].getAttribute('data-val')===mv?'true':'false');}"
        "upd();});upd();})();"
    )
    return _doc(
        register="paper",
        title="氧化还原线桥与介质电荷守恒步进",
        subtitle=f"{title_eq} — 切换双线桥/单线桥/歧化归中与酸碱介质补项规则",
        body_html=body,
        script_js=js,
    )


def _build_chem_aqueous_delta_ph(params: dict[str, Any]) -> str:
    acid = _safe_str(params.get("acid"), "H2CO3")
    if acid not in ("CH3COOH", "H2C2O4", "H2CO3"):
        acid = "H2CO3"
    ph = _safe_float(params.get("ph", 7.0), 7.0, lo=0.0, hi=14.0)
    ph_x = 80.0 + (ph / 14.0) * 480.0
    seg_acid = _seg_group(
        "dp-acid",
        "选择一元或二元弱酸体系",
        [("CH3COOH", "CH₃COOH (一元)"), ("H2C2O4", "H₂C₂O₄ (二元)"), ("H2CO3", "H₂CO₃ (二元)")],
        acid,
    )
    body = f"""<section class="ctrl-bar">
  <label>弱酸体系: {seg_acid}</label>
  <label for="dp-ph">溶液 pH: <strong id="dp-phv">{ph:.1f}</strong>
    <input class="lk-slider" id="dp-ph" type="range" min="0" max="140" value="{int(round(ph * 10))}" aria-label="调节溶液 pH 值">
  </label>
  <button type="button" id="dp-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <div class="lk-kpi"><span>当前 pH</span><strong id="dp-k-ph">{ph:.1f}</strong></div>
  <div class="lk-kpi"><span>主控型体</span><strong id="dp-k-dom">HCO₃⁻</strong></div>
  <div class="lk-kpi"><span>分布分数 δ0/δ1/δ2</span><strong id="dp-k-fr">0.20 / 0.80 / 0.00</strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="弱酸分布分数δ-pH与指示剂变色带">
      <title>弱酸分布分数 δ-pH 曲线与三大守恒核对仪</title>
      <desc>展示 δ0、δ1、δ2 分布曲线随 pH 变化、等浓度交点 pKa 及甲基橙酚酞变色区间</desc>
      {_defs_4layer("dp")}
      <rect x="0" y="0" width="640" height="400" fill="url(#dp-dots)"></rect>
      <rect x="186" y="294" width="45" height="14" rx="4" fill="var(--warn)" fill-opacity="0.3" stroke="var(--warn)"></rect>
      <text class="ts" x="152" y="328">甲基橙(3.1-4.4)</text>
      <rect x="361" y="294" width="62" height="14" rx="4" fill="url(#dp-g-acc)" stroke="var(--accent)"></rect>
      <text class="ts" x="352" y="328">酚酞(8.2-10.0)</text>
      <line x1="80" y1="278" x2="572" y2="278" stroke="var(--text)" stroke-width="2" marker-end="url(#dp-ah-txt)"></line>
      <line x1="80" y1="278" x2="80" y2="48" stroke="var(--text)" stroke-width="2" marker-end="url(#dp-ah-txt)"></line>
      <text class="ts" x="48" y="64">δ=1</text>
      <text class="ts" x="48" y="170">0.5</text>
      <text class="ts" x="580" y="282">pH</text>
      <path id="dp-c0" class="ve-e" d="M80 62 C220 64, 280 272, 560 276" stroke-width="3"></path>
      <path id="dp-c1" fill="none" stroke="var(--info)" stroke-width="2.6" d="M80 276 C220 272, 265 72, 365 72 C455 72, 495 272, 560 276"></path>
      <path id="dp-c2" fill="none" stroke="var(--ok)" stroke-width="2.4" stroke-dasharray="6 3" d="M80 276 L355 276 C435 272, 490 64, 560 62"></path>
      <line id="dp-cur" x1="{ph_x:.1f}" y1="54" x2="{ph_x:.1f}" y2="286" stroke="var(--accent)" stroke-width="2.6" stroke-dasharray="4 3"></line>
      <text class="ve-el" id="dp-pka-lbl" x="320" y="38" text-anchor="middle">交点 δ<tspan dy="0.25em" font-size="0.72em">0</tspan><tspan dy="-0.25em">=δ</tspan><tspan dy="0.25em" font-size="0.72em">1</tspan><tspan dy="-0.25em"> → pH=pK</tspan><tspan dy="0.25em" font-size="0.72em">a1</tspan></text>
      <text class="th" id="dp-dom-svg" x="320" y="368" text-anchor="middle">主控微粒: HCO<tspan dy="0.25em" font-size="0.72em">3</tspan><tspan dy="-0.25em">&#8203;</tspan><tspan dy="-0.35em" font-size="0.72em">-</tspan><tspan dy="0.35em"> (δ</tspan><tspan dy="0.25em" font-size="0.72em">1</tspan><tspan dy="-0.25em"> 主导)</tspan></text>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>交叉点处相邻型体浓度相等，故 <strong>pH = p<i>K<sub>a</sub></i></strong>；碳酸氢钠中因 <i>K<sub>h</sub></i> &gt; <i>K<sub>a2</sub></i> 显碱性。</figcaption>
  <ol class="ve-cap">
    <li>分布分数 <i>&delta;</i><sub>0</sub> + <i>&delta;</i><sub>1</sub> + <i>&delta;</i><sub>2</sub> = 1，曲线交点必对应 <i>c</i>(共轭酸)=<i>c</i>(共轭碱)，直读 p<i>K<sub>a</sub></i>。</li>
    <li>双对数直线斜率为 +1，纵坐标为 0 时横截距直接等于 p<i>K<sub>a1</sub></i> 或 p<i>K<sub>a2</sub></i>。</li>
    <li>三大守恒：电荷守恒乘化合价绝对值，物料守恒核原子总数比，两者相减即得质子守恒。</li>
  </ol>
</figure>
<div class="readout">
  <span class="pill" id="dp-fracs">δ0=0.20 | δ1=0.80 | δ2=0.00</span>
  <span class="pill" id="dp-dom">主控微粒: HCO₃⁻</span>
  <span class="pill" id="dp-cons">守恒: c(Na⁺)+c(H⁺)=c(HA⁻)+2c(A²⁻)+c(OH⁻)</span>
</div>"""
    js = (
        "(function(){var ac=document.getElementById('dp-acid'),ph=document.getElementById('dp-ph'),"
        "pv=document.getElementById('dp-phv'),fr=document.getElementById('dp-fracs'),"
        "dm=document.getElementById('dp-dom'),cs=document.getElementById('dp-cons'),"
        "cur=document.getElementById('dp-cur'),pl=document.getElementById('dp-pka-lbl'),"
        "kph=document.getElementById('dp-k-ph'),kdm=document.getElementById('dp-k-dom'),kfr=document.getElementById('dp-k-fr'),"
        "ds=document.getElementById('dp-dom-svg'),c0=document.getElementById('dp-c0'),"
        "c1=document.getElementById('dp-c1'),c2=document.getElementById('dp-c2'),btn=document.getElementById('dp-reset'),av="
        + _js_str(acid)
        + ";"
        "var cfg={CH3COOH:[4.75,99,'CH₃COOH','CH₃COO⁻',''],H2C2O4:[1.2,4.2,'H₂C₂O₄','HC₂O₄⁻','C₂O₄²⁻'],H2CO3:[6.4,10.3,'H₂CO₃','HCO₃⁻','CO₃²⁻']};"
        "function sync(){if(!ac)return;ac.querySelectorAll('button').forEach(function(b){b.setAttribute('aria-pressed',b.getAttribute('data-val')===av?'true':'false');});}"
        "function mkPath(fn){var pts=[];for(var i=0;i<=28;i++){var p=i*0.5,x=80+(p/14)*480,y=278-fn(p)*216;pts.push((i===0?'M':'L')+x.toFixed(1)+' '+y.toFixed(1));}return pts.join(' ');}"
        "function calc(a,p){var g=cfg[a]||cfg.H2CO3,k1=Math.pow(10,-g[0]),k2=g[1]>50?0:Math.pow(10,-g[1]),h=Math.pow(10,-p);"
        "var den=h*h+k1*h+k1*k2;return [h*h/den,k1*h/den,(k1*k2)/den,g];}"
        "function upd(){var p=ph?(+ph.value)/10:7.0;if(pv)pv.textContent=p.toFixed(1);if(kph)kph.textContent=p.toFixed(1);"
        "var res=calc(av,p),d0=res[0],d1=res[1],d2=res[2],g=res[3],px=80+(p/14)*480;"
        "if(cur){cur.setAttribute('x1',px.toFixed(1));cur.setAttribute('x2',px.toFixed(1));}"
        "if(c0)c0.setAttribute('d',mkPath(function(x){return calc(av,x)[0];}));"
        "if(c1)c1.setAttribute('d',mkPath(function(x){return calc(av,x)[1];}));"
        "if(c2)c2.setAttribute('d',g[1]>50?'M80 278 H560':mkPath(function(x){return calc(av,x)[2];}));"
        "if(fr)fr.textContent='δ0='+d0.toFixed(2)+' | δ1='+d1.toFixed(2)+(g[1]>50?'':' | δ2='+d2.toFixed(2));"
        "if(kfr)kfr.textContent=d0.toFixed(2)+' / '+d1.toFixed(2)+(g[1]>50?'':' / '+d2.toFixed(2));"
        "var domName=d0>=d1&&d0>=d2?g[2]:(d1>=d2?g[3]:g[4]);"
        "if(dm)dm.textContent='主控微粒: '+domName;if(ds)ds.textContent='主控微粒: '+domName;if(kdm)kdm.textContent=domName;"
        "if(pl)pl.textContent=g[1]>50?'交点 δ0=δ1 → pKa='+g[0]:'交点 pKa1='+g[0]+', pKa2='+g[1];"
        "if(cs)cs.textContent=g[1]>50?'电荷守恒: c(Na⁺)+c(H⁺)=c(CH₃COO⁻)+c(OH⁻)':'电荷守恒: c(Na⁺)+c(H⁺)=c('+g[3]+')+2c('+g[4]+')+c(OH⁻)';}"
        "if(ph)ph.addEventListener('input',upd);"
        "if(ac)ac.addEventListener('click',function(e){var b=e.target.closest('button');if(!b)return;av=b.getAttribute('data-val')||'H2CO3';sync();upd();});"
        "if(btn)btn.addEventListener('click',function(){av="
        + _js_str(acid)
        + ";if(ph)ph.value='"
        + str(int(round(ph * 10)))
        + "';sync();upd();});sync();upd();})();"
    )
    return _doc(
        register="instrument",
        title="水溶液分布分数 δ-pH 与三大守恒动态仪",
        subtitle="拖动 pH 滑块实时观察 δ₀/δ₁/δ₂ 曲线、交点 pKa 与指示剂变色带",
        body_html=body,
        script_js=js,
    )


def _build_chem_electrochem_membrane(params: dict[str, Any]) -> str:
    mode = _safe_str(params.get("mode"), "salt_bridge")
    if mode not in ("salt_bridge", "fuel_cell", "chlor_alkali", "bipolar"):
        mode = "salt_bridge"
    medium = _safe_str(params.get("medium"), "base")
    if medium not in ("acid", "base"):
        medium = "base"
    seg_mode = _seg_group(
        "em-mode",
        "切换原电池与离子交换膜电解池模式",
        [("salt_bridge", "盐桥原电池"), ("fuel_cell", "燃料电池"), ("chlor_alkali", "氯碱阳膜"), ("bipolar", "双极膜电渗析")],
        mode,
    )
    seg_med = _seg_group(
        "em-med",
        "选择酸性或碱性介质",
        [("base", "碱性 OH⁻"), ("acid", "酸性 H⁺")],
        medium,
    )
    body = f"""<section class="ctrl-bar">
  <label>装置类型: {seg_mode}</label>
  <label>电解质介质: {seg_med}</label>
  <button type="button" id="em-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <div class="lk-kpi"><span>装置性质</span><strong id="em-k-kind">原电池 (自发)</strong></div>
  <div class="lk-kpi"><span>外电路电子流</span><strong id="em-k-e">负极 → 正极</strong></div>
  <div class="lk-kpi"><span>内电路离子迁移</span><strong id="em-k-ion">阳向正 · 阴向负</strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="外电路电子流与内电路离子穿膜迁移">
      <title>原电池/电解池外电路电子与内电路离子迁移</title>
      <desc>严格区分外电路导线电子定向移动（不进溶液）与内电路阴阳离子穿膜迁移方向</desc>
      {_defs_4layer("ecm")}
      <rect x="0" y="0" width="640" height="400" fill="url(#ecm-dots)"></rect>
      <path id="em-wire" class="ve-e" d="M126 116 V58 H514 V116" stroke-width="3" marker-end="url(#ecm-ah-acc)"></path>
      <polygon id="em-e-arr" points="514,114 506,98 522,98" fill="var(--accent)"></polygon>
      <rect id="em-psu" x="282" y="42" width="76" height="30" rx="6" fill="var(--surface)" stroke="var(--info)" stroke-width="2" style="display:none" filter="url(#ecm-glow)"></rect>
      <text class="ve-el lk-halo" id="em-wire-t" x="320" y="34" text-anchor="middle">外电路 e<tspan dy="-0.35em" font-size="0.72em">-</tspan><tspan dy="0.35em"> (绝不进入溶液!)</tspan></text>
      <rect x="52" y="116" width="204" height="196" rx="10" fill="url(#ecm-g-info)" stroke="var(--border-bright)" stroke-width="2"></rect>
      <rect x="384" y="116" width="204" height="196" rx="10" fill="url(#ecm-g-acc)" stroke="var(--border-bright)" stroke-width="2"></rect>
      <rect id="em-dep-l" x="72" y="142" width="16" height="148" rx="4" fill="var(--info)" fill-opacity="0.78"></rect>
      <rect id="em-dep-r" x="552" y="142" width="16" height="148" rx="4" fill="var(--accent)" fill-opacity="0.82"></rect>
      <rect id="em-mem" x="256" y="116" width="128" height="196" fill="var(--accent-dim)" stroke="var(--accent)" stroke-width="1.8" stroke-dasharray="5 4"></rect>
      <line id="em-ion-l" x1="312" y1="168" x2="264" y2="168" stroke="var(--info)" stroke-width="2.6" marker-end="url(#ecm-ah-info)"></line>
      <line id="em-ion-r" x1="328" y1="168" x2="376" y2="168" stroke="var(--ok)" stroke-width="2.6" marker-end="url(#ecm-ah-ok)"></line>
      <text class="th lk-halo" id="em-l-lbl" x="154" y="162" text-anchor="middle">左室: 负极 Zn</text>
      <text class="ts lk-halo" id="em-l-rxn" x="154" y="202" text-anchor="middle">Zn - 2e<tspan dy="-0.35em" font-size="0.72em">-</tspan><tspan dy="0.35em"> = Zn</tspan><tspan dy="-0.35em" font-size="0.72em">2+</tspan></text>
      <text class="th lk-halo" id="em-r-lbl" x="486" y="162" text-anchor="middle">右室: 正极 Cu</text>
      <text class="ts lk-halo" id="em-r-rxn" x="486" y="202" text-anchor="middle">Cu<tspan dy="-0.35em" font-size="0.72em">2+</tspan><tspan dy="0.35em"> + 2e</tspan><tspan dy="-0.35em" font-size="0.72em">-</tspan><tspan dy="0.35em"> = Cu</tspan></text>
      <text class="ve-el lk-halo" id="em-ion-t" x="320" y="218" text-anchor="middle">K<tspan dy="-0.35em" font-size="0.72em">+</tspan><tspan dy="0.35em">→正极 | Cl</tspan><tspan dy="-0.35em" font-size="0.72em">-</tspan><tspan dy="0.35em">→负极</tspan></text>
      <text class="ts lk-halo" id="em-mem-t" x="320" y="260" text-anchor="middle">盐桥维持电中性</text>
      <text class="th lk-halo" id="em-foot-svg" x="320" y="362" text-anchor="middle">外电路电子流 · 内电路离子流</text>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>铁律：<strong>电子不下水，离子不上岸</strong>；原电池内部阳向正、阴向负，电解池内部阳向阴、阴向阳。</figcaption>
  <ol class="ve-cap">
    <li>外电路：自由电子由负极（或电解阳极）经导线流向正极（或电解阴极）。</li>
    <li>盐桥需防沉淀堵塞：含 Ag<sup>+</sup> 半电池禁用 KCl 盐桥，应改用 KNO<sub>3</sub> 盐桥。</li>
    <li>算极室溶液质量变化 &Delta;<i>m</i>：必须同时计入析出气体/固体与穿膜迁入/迁出离子质量。</li>
  </ol>
</figure>
<div class="readout">
  <span class="pill" id="em-half">半反应: 负极 Zn-2e⁻=Zn²⁺ | 正极 Cu²⁺+2e⁻=Cu</span>
  <span class="pill" id="em-ph">极室变化 (1 mol e⁻): 右室析Cu +32g, 左室pH近中性</span>
</div>"""
    js = (
        "(function(){var md=document.getElementById('em-mode'),med=document.getElementById('em-med'),"
        "wt=document.getElementById('em-wire-t'),ll=document.getElementById('em-l-lbl'),lr=document.getElementById('em-l-rxn'),"
        "rl=document.getElementById('em-r-lbl'),rr=document.getElementById('em-r-rxn'),"
        "it=document.getElementById('em-ion-t'),mt=document.getElementById('em-mem-t'),"
        "ea=document.getElementById('em-e-arr'),psu=document.getElementById('em-psu'),"
        "dl=document.getElementById('em-dep-l'),dr=document.getElementById('em-dep-r'),"
        "mem=document.getElementById('em-mem'),il=document.getElementById('em-ion-l'),ir=document.getElementById('em-ion-r'),"
        "kk=document.getElementById('em-k-kind'),ke=document.getElementById('em-k-e'),ki=document.getElementById('em-k-ion'),"
        "ft=document.getElementById('em-foot-svg'),hf=document.getElementById('em-half'),"
        "po=document.getElementById('em-ph'),btn=document.getElementById('em-reset'),v="
        + _js_str(mode)
        + ",mv="
        + _js_str(medium)
        + ";"
        "function sync(){if(md)md.querySelectorAll('button').forEach(function(b){b.setAttribute('aria-pressed',b.getAttribute('data-val')===v?'true':'false');});"
        "if(med)med.querySelectorAll('button').forEach(function(b){b.setAttribute('aria-pressed',b.getAttribute('data-val')===mv?'true':'false');});}"
        "function upd(){"
        "var isElec=(v==='chlor_alkali'||v==='bipolar');"
        "if(psu)psu.style.display=isElec?'inline':'none';"
        "if(ea)ea.setAttribute('points','514,114 506,98 522,98');"
        "if(dl)dl.setAttribute('width',v==='salt_bridge'?'10':'16');"
        "if(dr)dr.setAttribute('width',v==='salt_bridge'?'22':'16');"
        "if(mem)mem.setAttribute('stroke',isElec?'var(--info)':'var(--accent)');"
        "if(il)il.setAttribute('stroke-width',v==='bipolar'?'3.4':'2.4');if(ir)ir.setAttribute('stroke-width',v==='chlor_alkali'?'3.6':'2.4');"
        "if(kk)kk.textContent=isElec?'电解池 (外加电源)':'原电池 (化学能→电能)';"
        "if(ke)ke.textContent=isElec?'外电源: 阳极→阴极':'外导线: 负极→正极';"
        "if(ki)ki.textContent=isElec?'阳向阴 · 阴向阳':'阳向正 · 阴向负';"
        "if(v==='salt_bridge'){if(wt)wt.textContent='外电路 e⁻: 负极 Zn → 正极 Cu';if(ll)ll.textContent='左室: 负极 Zn';if(lr)lr.textContent='Zn - 2e⁻ = Zn²⁺';"
        "if(rl)rl.textContent='右室: 正极 Cu';if(rr)rr.textContent='Cu²⁺ + 2e⁻ = Cu';if(it)it.textContent='K⁺→正极 | Cl⁻→负极';if(mt)mt.textContent='盐桥隔离避免直接置换';"
        "if(ft)ft.textContent='双液原电池: 阳向正, 阴向负';if(hf)hf.textContent='半反应: 负极 Zn-2e⁻=Zn²⁺ | 正极 Cu²⁺+2e⁻=Cu';"
        "if(po)po.textContent='1 mol e⁻: 负极溶 32.5g Zn, 正极析 32g Cu';}"
        "else if(v==='fuel_cell'){var isB=(mv==='base');"
        "if(wt)wt.textContent='外电路 e⁻: 负极(H₂) → 正极(O₂)';if(ll)ll.textContent=isB?'负极(碱): H₂+OH⁻':'负极(酸): H₂';"
        "if(lr)lr.textContent=isB?'H₂+2OH⁻-2e⁻=2H₂O':'H₂ - 2e⁻ = 2H⁺';"
        "if(rl)rl.textContent=isB?'正极(碱): O₂+H₂O':'正极(酸): O₂+H⁺';"
        "if(rr)rr.textContent=isB?'O₂+2H₂O+4e⁻=4OH⁻':'O₂+4H⁺+4e⁻=2H₂O';"
        "if(it)it.textContent=isB?'OH⁻ 移向负极':'H⁺ 移向正极';if(mt)mt.textContent=isB?'阴离子交换膜':'质子交换膜';"
        "if(ft)ft.textContent='燃料电池总式: 2H₂ + O₂ = 2H₂O';if(hf)hf.textContent=isB?'碱: 正极O₂+2H₂O+4e⁻=4OH⁻':'酸: 正极O₂+4H⁺+4e⁻=2H₂O';"
        "if(po)po.textContent=isB?'1 mol e⁻: 正极区生成1 mol OH⁻ (pH↑)':'1 mol e⁻: 负极生H⁺移向正极 (正极pH↑)';}"
        "else if(v==='chlor_alkali'){if(wt)wt.textContent='外电源驱动 e⁻: 阳极 → 阴极';if(ll)ll.textContent='阳极室 (粗盐水)';if(lr)lr.textContent='2Cl⁻ - 2e⁻ = Cl₂↑';"
        "if(rl)rl.textContent='阴极室 (NaOH)';if(rr)rr.textContent='2H₂O+2e⁻=H₂↑+2OH⁻';if(it)it.textContent='Na⁺ 穿阳膜 → 阴极';if(mt)mt.textContent='阳离子膜阻挡 OH⁻';"
        "if(ft)ft.textContent='电解池: 阳离子移向阴极';if(hf)hf.textContent='总式: 2NaCl+2H₂O = 2NaOH+H₂↑+Cl₂↑';"
        "if(po)po.textContent='1 mol e⁻: 阴极室入1 mol Na⁺(+23g)出0.5 mol H₂(-1g), 净增 +22g';}"
        "else{if(wt)wt.textContent='外电源驱动 e⁻: 阳极 → 阴极';if(ll)ll.textContent='双极膜产酸侧';if(lr)lr.textContent='膜解离 H₂O → H⁺ + OH⁻';"
        "if(rl)rl.textContent='产品碱室 (MOH)';if(rr)rr.textContent='OH⁻ 移向阳极侧';if(it)it.textContent='← OH⁻ | H⁺ →';if(mt)mt.textContent='双极膜水解离供 H⁺/OH⁻';"
        "if(ft)ft.textContent='双极膜: OH⁻朝阳极, H⁺朝阴极';if(hf)hf.textContent='双极膜内 H₂O ⇌ H⁺ + OH⁻ 定向迁移';"
        "if(po)po.textContent='1 mol e⁻: 无电极析气干扰时纯增 1 mol 酸与 1 mol 碱';}}"
        "if(md)md.addEventListener('click',function(e){var b=e.target.closest('button');if(!b)return;v=b.getAttribute('data-val')||'salt_bridge';sync();upd();});"
        "if(med)med.addEventListener('click',function(e){var b=e.target.closest('button');if(!b)return;mv=b.getAttribute('data-val')||'base';sync();upd();});"
        "if(btn)btn.addEventListener('click',function(){v="
        + _js_str(mode)
        + ";mv="
        + _js_str(medium)
        + ";sync();upd();});sync();upd();})();"
    )
    return _doc(
        register="blueprint",
        title="原电池/电解池与离子交换膜迁移模拟器",
        subtitle="严格区分外电路电子流与内电路盐桥/离子膜/双极膜迁移方向及极室质量变化",
        body_html=body,
        script_js=js,
    )


def _build_chem_vsepr_crystal_cell(params: dict[str, Any]) -> str:
    tab = _safe_str(params.get("tab"), "vsepr")
    if tab not in ("vsepr", "crystal"):
        tab = "vsepr"
    mol = _safe_str(params.get("mol"), "NH3")
    if mol not in ("CH4", "NH3", "H2O", "BF3", "SO2", "CO2"):
        mol = "NH3"
    cell = _safe_str(params.get("cell"), "NaCl")
    if cell not in ("NaCl", "CsCl", "CaF2", "diamond", "dry_ice", "hex"):
        cell = "NaCl"
    seg_tab = _seg_group("vc-tab", "切换 VSEPR 构型与晶胞均摊视图", [("vsepr", "VSEPR构型"), ("crystal", "晶胞均摊")], tab)
    seg_mol = _seg_group(
        "vc-mol",
        "选择 VSEPR 典型分子",
        [("CH4", "CH₄"), ("NH3", "NH₃"), ("H2O", "H₂O"), ("BF3", "BF₃"), ("SO2", "SO₂"), ("CO2", "CO₂")],
        mol,
    )
    seg_cell = _seg_group(
        "vc-cell",
        "选择典型晶胞原型",
        [("NaCl", "NaCl"), ("CsCl", "CsCl"), ("CaF2", "CaF₂"), ("diamond", "金刚石"), ("dry_ice", "干冰"), ("hex", "六棱柱")],
        cell,
    )
    body = f"""<section class="ctrl-bar">
  {seg_tab}
  {seg_mol}
  <button type="button" id="vc-lp" class="tab-btn" aria-label="切换 VSEPR 模型与真实空间构型">显示: 真实构型 (隐藏孤对)</button>
  {seg_cell}
  <button type="button" id="vc-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar">
  <span class="lk-kpi" id="vc-out1">NH₃: sp³杂化 | VP=3+1=4 | 真实构型: 三角锥形</span>
  <span class="lk-kpi" id="vc-out2">晶胞: NaCl (Z=4) · 配位数 6</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 600 450" role="img" aria-label="VSEPR 空间构型与晶胞均摊密度">
      <title>VSEPR 模型/真实构型与晶胞均摊计算</title>
      <desc>VSEPR 3D 楔形键与半透明孤对电子瓣、晶胞顶点 1/8 与面心 1/2 切片均摊</desc>
      {_defs_4layer("cvcc")}
      <rect width="600" height="450" rx="10" fill="var(--surface)" stroke="var(--border)"/>
      <rect width="600" height="450" rx="10" fill="url(#cvcc-dots)"/>
      <g id="vc-g-vsepr">
        <g id="vc-mol-geom"></g>
        <circle cx="190" cy="215" r="34" fill="url(#cvcc-g-acc)" stroke="var(--accent)" stroke-width="2.2"/>
        <text class="th lk-halo" id="vc-center" x="190" y="220" text-anchor="middle">N (sp<tspan dy="-0.35em" font-size="0.72em">3</tspan><tspan dy="0.35em">)</tspan></text>
        <text class="ve-el lk-halo" id="vc-lobe-t" x="190" y="42" text-anchor="middle">孤对 LP=1 (斥力压迫)</text>
        <text class="ts lk-halo" x="190" y="396" text-anchor="middle" id="vc-ang-t">键角: 107° (LP&gt;BP 斥力)</text>
        <rect x="335" y="96" width="236" height="236" rx="8" fill="var(--bg)" fill-opacity="0.6" stroke="var(--border-bright)" stroke-width="1.6"/>
        <text class="th lk-halo" id="vc-v-m" x="453" y="148" text-anchor="middle">VSEPR 模型: 四面体</text>
        <text class="ve-el lk-halo" id="vc-v-r" x="453" y="206" text-anchor="middle">真实构型: 三角锥形</text>
        <text class="ts lk-halo" id="vc-v-vp" x="453" y="264" text-anchor="middle">VP = BP(3) + LP(1) = 4</text>
      </g>
      <g id="vc-g-crys" style="display:none">
        <g id="vc-crys-geom"></g>
        <rect x="320" y="96" width="252" height="236" rx="8" fill="var(--bg)" fill-opacity="0.6" stroke="var(--border-bright)" stroke-width="1.6"/>
        <text class="th lk-halo" id="vc-c-title" x="446" y="142" text-anchor="middle">NaCl (Z = 4, 配位数 6)</text>
        <text class="ts lk-halo" id="vc-c-share" x="446" y="196" text-anchor="middle">8×1/8 + 6×1/2 = 4</text>
        <text class="ve-el lk-halo" id="vc-c-rho" x="446" y="248" text-anchor="middle">ρ = ZM / (N<tspan dy="0.25em" font-size="0.72em">A</tspan><tspan dy="-0.25em">·a</tspan><tspan dy="-0.35em" font-size="0.72em">3</tspan><tspan dy="0.35em">·10</tspan><tspan dy="-0.35em" font-size="0.72em">-30</tspan><tspan dy="0.35em">)</tspan></text>
        <text class="ts lk-halo" x="446" y="294" text-anchor="middle">1 pm = 10<tspan dy="-0.35em" font-size="0.72em">-10</tspan><tspan dy="0.35em"> cm → V×10</tspan><tspan dy="-0.35em" font-size="0.72em">-30</tspan></text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>VSEPR 模型包含孤电子对，真实空间构型隐藏孤对；立方晶胞均摊 (1/8, 1/4, 1/2, 1)，正六棱柱均摊 (1/6, 1/3, 1/4, 1/2)。</figcaption>
  <ol class="ve-cap">
    <li>键角序：杂化 <i class="lk-var">sp</i> &gt; <i class="lk-var">sp</i><sup>2</sup> &gt; <i class="lk-var">sp</i><sup>3</sup>；同杂化孤对越多斥力越强键角越小（CH<sub>4</sub> 109.5° &gt; NH<sub>3</sub> 107° &gt; H<sub>2</sub>O 104.5°）。</li>
    <li>晶胞密度单位 g/cm<sup>3</sup> 要求将棱长 <i class="lk-var">a</i>(pm) 立方后乘 10<sup>&minus;30</sup>，且分子必乘化学式个数 <i class="lk-var">Z</i>。</li>
    <li>金刚石体内 8 个小立方体中心（1/4, 1/4, 1/4 等）占一半四面体空隙，1 个晶胞含 8 个 C 原子。</li>
  </ol>
</figure>"""
    js = (
        f"(function(){{var tb=document.getElementById('vc-tab'),ml=document.getElementById('vc-mol'),"
        f"lp=document.getElementById('vc-lp'),cl=document.getElementById('vc-cell'),"
        f"gv=document.getElementById('vc-g-vsepr'),gc=document.getElementById('vc-g-crys'),"
        f"mg=document.getElementById('vc-mol-geom'),cg=document.getElementById('vc-crys-geom'),"
        f"ct=document.getElementById('vc-center'),lt=document.getElementById('vc-lobe-t'),"
        f"at=document.getElementById('vc-ang-t'),vm=document.getElementById('vc-v-m'),vr=document.getElementById('vc-v-r'),vvp=document.getElementById('vc-v-vp'),"
        f"cti=document.getElementById('vc-c-title'),csh=document.getElementById('vc-c-share'),crh=document.getElementById('vc-c-rho'),"
        f"o1=document.getElementById('vc-out1'),o2=document.getElementById('vc-out2'),btn=document.getElementById('vc-reset'),"
        f"tv='{tab}',mv='{mol}',cv='{cell}',showModel=false;"
        f"var NS=(document.querySelector('svg')||{{}}).namespaceURI||'';"
        f"function mk(t,at2){{var e=document.createElementNS(NS,t);for(var k in at2)e.setAttribute(k,String(at2[k]));return e;}}"
        f"var mdata={{CH4:['C (sp³)',4,0,'正四面体','正四面体','109.5°',[[190,104,'dash'],[104,284,'wedge'],[190,322,'plain'],[276,284,'wedge']],[]],"
        f"NH3:['N (sp³)',3,1,'四面体','三角锥形','107°',[[110,290,'wedge'],[190,320,'plain'],[270,290,'wedge']],[[190,115]]],"
        f"H2O:['O (sp³)',2,2,'四面体','V形 (角形)','104.5°',[[112,292,'wedge'],[268,292,'wedge']],[[148,125],[232,125]]],"
        f"BF3:['B (sp²)',3,0,'平面三角形','平面三角形','120°',[[190,104,'plain'],[102,282,'plain'],[278,282,'plain']],[]],"
        f"SO2:['S (sp²)',2,1,'平面三角形','V形 (约119°)','119°',[[106,278,'plain'],[274,278,'plain']],[[190,115]]],"
        f"CO2:['C (sp)',2,0,'直线形','直线形','180°',[[94,215,'plain'],[286,215,'plain']],[]]}};"
        f"var cdata={{NaCl:['NaCl (Z=4, 配位数 6)','Cl⁻: 8×1/8 + 6×1/2 = 4','ρ = 4M / (Nₐ·a³·10⁻³⁰)'],"
        f"CsCl:['CsCl (Z=1, 配位数 8)','8×1/8=1, 体心1=1','ρ = M / (Nₐ·a³·10⁻³⁰)'],"
        f"CaF2:['CaF₂ (Z=4, 配位8:4)','Ca²⁺=4, F⁻体内=8','ρ = 4M / (Nₐ·a³·10⁻³⁰)'],"
        f"diamond:['金刚石 (Z=8, 配位数 4)','8×1/8+6×1/2+4=8','ρ = 8×12 / (Nₐ·a³·10⁻³⁰)'],"
        f"dry_ice:['干冰 CO₂ (Z=4, 配位数 12)','8×1/8+6×1/2=4','ρ = 4×44 / (Nₐ·a³·10⁻³⁰)'],"
        f"hex:['正六棱柱 (底角120°)','顶点1/6·侧棱1/3·底面1/2','V = (3√3/2)·a²·h·10⁻³⁰']}};"
        f"function upd(){{if(gv)gv.style.display=tv==='vsepr'?'inline':'none';if(gc)gc.style.display=tv==='crystal'?'inline':'none';"
        f"var m=mdata[mv]||mdata.NH3,cd=cdata[cv]||cdata.NaCl;"
        f"if(mg){{while(mg.firstChild)mg.removeChild(mg.firstChild);"
        f"if(m[6].length>=2){{var pA=m[6][0],pB=m[6][1];mg.appendChild(mk('path',{{d:'M '+(190+(pA[0]-190)*0.32)+' '+(215+(pA[1]-215)*0.32)+' Q 190 260 '+(190+(pB[0]-190)*0.32)+' '+(215+(pB[1]-215)*0.32),fill:'none',stroke:'var(--ok)','stroke-width':'1.6','stroke-dasharray':'3 2'}}));}}"
        f"m[6].forEach(function(p){{var dx=p[0]-190,dy=p[1]-215,L=Math.hypot(dx,dy)||1,ux=dx/L,uy=dy/L,sx=190+ux*34,sy=215+uy*34;"
        f"if(p[2]==='wedge'){{var nx=-uy*7,ny=ux*7;"
        f"mg.appendChild(mk('polygon',{{points:sx.toFixed(1)+','+sy.toFixed(1)+' '+(p[0]+nx).toFixed(1)+','+(p[1]+ny).toFixed(1)+' '+(p[0]-nx).toFixed(1)+','+(p[1]-ny).toFixed(1),fill:'var(--text)','fill-opacity':'0.82'}}));}}"
        f"else{{mg.appendChild(mk('line',{{x1:sx.toFixed(1),y1:sy.toFixed(1),x2:p[0],y2:p[1],stroke:'var(--text)','stroke-width':'2.4','stroke-dasharray':p[2]==='dash'?'4 3':''}}));}}"
        f"mg.appendChild(mk('circle',{{cx:p[0],cy:p[1],r:13,fill:'var(--surface)',stroke:'var(--info)','stroke-width':'2.2'}}));}});"
        f"if(showModel)m[7].forEach(function(lpPt){{mg.appendChild(mk('ellipse',{{cx:lpPt[0],cy:lpPt[1],rx:20,ry:32,fill:'url(#cvcc-g-acc)',stroke:'var(--accent)','stroke-dasharray':'4 3'}}));}});}}"
        f"if(cg){{while(cg.firstChild)cg.removeChild(cg.firstChild);"
        f"if(cv==='hex'){{var tH=[[125,88],[215,88],[252,124],[215,160],[125,160],[88,124]],bH=[[125,228],[215,228],[252,264],[215,300],[125,300],[88,264]];"
        f"cg.appendChild(mk('polygon',{{points:bH.map(function(p){{return p.join(',');}}).join(' '),fill:'none',stroke:'var(--border-bright)','stroke-dasharray':'4 3'}}));"
        f"for(var hi=0;hi<6;hi++){{var isBk=(hi===0||hi===1);cg.appendChild(mk('line',{{x1:tH[hi][0],y1:tH[hi][1],x2:bH[hi][0],y2:bH[hi][1],stroke:isBk?'var(--border-bright)':'var(--text)','stroke-width':isBk?'1.5':'2','stroke-dasharray':isBk?'4 3':''}}));}}"
        f"cg.appendChild(mk('polygon',{{points:tH.map(function(p){{return p.join(',');}}).join(' '),fill:'url(#cvcc-g-info)','fill-opacity':'0.55',stroke:'var(--text)','stroke-width':'2'}}));"
        f"tH.concat(bH).forEach(function(pt){{cg.appendChild(mk('circle',{{cx:pt[0],cy:pt[1],r:5.5,fill:'var(--accent)'}}));}});}}"
        f"else{{var fC=[[65,145],[225,145],[225,305],[65,305]],bC=[[115,105],[275,105],[275,265],[115,265]];"
        f"[[bC[3],bC[2],1],[bC[0],bC[3],1],[fC[3],bC[3],1],[bC[0],bC[1],0],[bC[1],bC[2],0],[fC[0],bC[0],0],[fC[1],bC[1],0],[fC[2],bC[2],0]].forEach(function(ed){{"
        f"cg.appendChild(mk('line',{{x1:ed[0][0],y1:ed[0][1],x2:ed[1][0],y2:ed[1][1],stroke:ed[2]?'var(--border-bright)':'var(--text)','stroke-width':ed[2]?'1.5':'1.9','stroke-dasharray':ed[2]?'4 3':''}}));}});"
        f"cg.appendChild(mk('rect',{{x:65,y:145,width:160,height:160,fill:'url(#cvcc-g-info)','fill-opacity':'0.28',stroke:'var(--text)','stroke-width':'2'}}));"
        f"fC.concat(bC).forEach(function(pt){{cg.appendChild(mk('circle',{{cx:pt[0],cy:pt[1],r:6,fill:'var(--accent)'}}));}});"
        f"var fcs=[[145,225],[195,185],[170,125],[170,285],[90,205],[250,205]];"
        f"if(cv==='CsCl'){{cg.appendChild(mk('circle',{{cx:170,cy:205,r:13,fill:'var(--info)'}}));}}"
        f"else if(cv==='diamond'||cv==='CaF2'){{fcs.forEach(function(pt){{cg.appendChild(mk('circle',{{cx:pt[0],cy:pt[1],r:5.5,fill:'var(--accent)'}}));}});"
        f"[[130,175],[205,175],[130,245],[205,245]].forEach(function(pt){{cg.appendChild(mk('circle',{{cx:pt[0],cy:pt[1],r:7,fill:'var(--ok)'}}));}});}}"
        f"else if(cv==='dry_ice'){{fcs.forEach(function(pt){{cg.appendChild(mk('circle',{{cx:pt[0],cy:pt[1],r:6,fill:'var(--info)'}}));}});}}"
        f"else{{fcs.forEach(function(pt){{cg.appendChild(mk('circle',{{cx:pt[0],cy:pt[1],r:5.5,fill:'var(--accent)'}}));}});"
        f"[[170,205],[145,145],[225,225],[145,305],[65,225],[90,125],[250,125]].forEach(function(pt){{cg.appendChild(mk('circle',{{cx:pt[0],cy:pt[1],r:5,fill:'var(--info)'}}));}});}}}}}}"
        f"if(ct)ct.textContent=m[0];if(vm)vm.textContent='VSEPR 模型: '+m[3];if(vr)vr.textContent='真实构型: '+m[4];"
        f"if(vvp)vvp.textContent='VP = BP('+m[1]+') + LP('+m[2]+') = '+(m[1]+m[2]);"
        f"if(at)at.textContent='键角: '+m[5];"
        f"if(lt)lt.textContent=m[2]>0?('孤对 LP='+m[2]+(showModel?' (模型计入)':' (真实隐藏)')):'无孤对电子 (LP=0)';"
        f"if(lp){{lp.textContent=showModel?'显示: VSEPR模型 (含孤对)':'显示: 真实构型 (隐藏孤对)';if(showModel)lp.classList.add('is-on');else lp.classList.remove('is-on');}}"
        f"if(cti)cti.textContent=cd[0];if(csh)csh.textContent=cd[1];if(crh)crh.textContent=cd[2];"
        f"if(o1)o1.textContent=mv+': '+m[0]+' | 模型:'+m[3]+' | 真实:'+m[4];if(o2)o2.textContent='晶胞: '+cd[0]+' · '+cd[1];}}"
        f"function wireSeg(seg,setter){{if(!seg)return;var btns=seg.querySelectorAll('button');for(var i=0;i<btns.length;i++){{(function(bt){{bt.addEventListener('click',function(){{setter(bt.getAttribute('data-val')||bt.value);for(var j=0;j<btns.length;j++){{btns[j].setAttribute('aria-pressed',btns[j]===bt?'true':'false');}}upd();}});}})(btns[i]);}}}}"
        f"wireSeg(tb,function(v){{tv=v;}});wireSeg(ml,function(v){{mv=v;}});wireSeg(cl,function(v){{cv=v;}});"
        f"if(lp)lp.addEventListener('click',function(){{showModel=!showModel;upd();}});"
        f"if(btn)btn.addEventListener('click',function(){{showModel=false;tv='{tab}';mv='{mol}';cv='{cell}';"
        f"var pairs=[[tb,tv],[ml,mv],[cl,cv]];for(var k=0;k<pairs.length;k++){{var g=pairs[k][0],val=pairs[k][1];if(g){{var bs=g.querySelectorAll('button');for(var j=0;j<bs.length;j++)bs[j].setAttribute('aria-pressed',bs[j].getAttribute('data-val')===val?'true':'false');}}}}upd();}});upd();}})();"
    )
    return _doc(
        register="blueprint",
        title="VSEPR 空间构型与晶胞切面均摊器",
        subtitle="切换分子与晶胞原型，直观对比 VSEPR 模型/真实构型与均摊密度公式",
        body_html=body,
        script_js=js,
    )
