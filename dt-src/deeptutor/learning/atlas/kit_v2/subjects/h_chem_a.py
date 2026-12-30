"""High School Chemistry Kit v2 interactive template builders — Part A (4 templates)."""

from __future__ import annotations

from collections import Counter
import html as html_lib
import json
import re
from typing import Any

from ..shell import (
    _JS_SEG_HELPER,
    _defs_4layer,
    _doc,
    _js_str,
    _safe_float,
    _safe_str,
    _seg_group,
)
from .h_chem_b import _build_chem_vsepr_crystal_cell as _build_chem_vsepr_crystal_cell
from .h_chem_kit_text import bilingual


@bilingual("chem_equilibrium_v1")
def _build_chem_equilibrium(params: dict[str, Any]) -> str:
    k_val = _safe_float(params.get("k", 4.0), 4.0, lo=0.1, hi=1000.0)
    q_init = _safe_float(params.get("q", 1.0), 1.0, lo=0.1, hi=10.0)
    # A range input snaps off-grid values before JS runs. Keep an explicitly
    # supplied Q = K on the grid even when it has more than four decimal places.
    q_places = len(str(q_init).partition(".")[2])
    q_step = 10.0 ** -max(4, q_places)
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
  <label for="eq-q">扰动前反应商 <i class="lk-var">Q</i> = <strong id="eq-qv">{q_init}</strong>
    <input id="eq-q" class="lk-slider" type="range" min="0.1" max="10" step="{q_step}" value="{q_init}" data-param="q" aria-label="调整反应商Q">
  </label>
  {seg_inert}
  <button type="button" id="eq-heat" aria-pressed="false" aria-label="在原组成和压强下比较两种温度">升温至 510 K</button>
  <button type="button" id="eq-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <span class="lk-kpi" id="eq-k-show">K = {k_val:.1f}</span>
  <span class="lk-kpi" id="eq-dir">比较 Q 与 K</span>
  <span class="lk-kpi" id="eq-inert-out">惰气扰动</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="气相二聚平衡与相对速率">
      <title>气相二聚时的反应商与相对速率</title>
      <desc>左图比较扰动后分压商与平衡常数，右图给出随后的等温恒容过程，实线表示正反应速率。</desc>
      {_defs_4layer("ceq")}
      <rect width="640" height="400" rx="10" fill="var(--surface)" stroke="var(--border)"/>
      <rect width="640" height="400" rx="10" fill="url(#ceq-dots)"/>
      <g data-s="1">
        <rect x="28" y="28" width="278" height="145" rx="8" fill="var(--bg)" fill-opacity="0.55" stroke="var(--border)"/>
        <text class="th lk-halo" x="167" y="54" text-anchor="middle">扰动后 Q 与 K（对数轴）</text>
        <line x1="48" y1="106" x2="286" y2="106" stroke="var(--text)" stroke-width="2.2"/>
        <rect id="eq-qk-zone" x="145" y="94" width="44" height="24" rx="4" fill="url(#ceq-g-ok)"/>
        <line id="eq-k-mark" x1="167" y1="82" x2="167" y2="132" stroke="var(--info)" stroke-width="2.4"/>
        <text id="eq-k-svg" class="ve-el lk-halo" x="167" y="76" text-anchor="middle">K={k_val:.1f}</text>
        <circle id="eq-q-halo" cx="120" cy="106" r="14" fill="url(#ceq-halo)"/>
        <circle id="eq-q-dot" cx="120" cy="106" r="6" fill="var(--accent)" stroke="var(--surface)" stroke-width="2"/>
        <text id="eq-q-svg" class="ts lk-halo" x="120" y="148" text-anchor="middle">Q={q_init}</text>
      </g>
      <g data-s="2" data-ref="qk">
        <rect x="28" y="192" width="278" height="176" rx="8" fill="var(--bg)" fill-opacity="0.55" stroke="var(--border)"/>
        <text class="th lk-halo" x="167" y="218" text-anchor="middle">ΔH = {delta_h:g} kJ/mol</text>
        <rect x="52" y="236" width="230" height="92" rx="6" fill="none" stroke="var(--text)" stroke-width="2"/>
        <rect id="eq-gas-fill" x="54" y="238" width="106" height="88" fill="url(#ceq-g-info)"/>
        <rect id="eq-piston" x="160" y="234" width="12" height="96" rx="2" fill="var(--accent)" stroke="var(--text)" stroke-width="1.4"/>
        <text id="eq-pist-lbl" class="ts lk-halo" x="167" y="352" text-anchor="middle">活塞锁定，体积不变</text>
      </g>
      <g data-s="3">
        <rect x="322" y="28" width="290" height="340" rx="8" fill="var(--bg)" fill-opacity="0.55" stroke="var(--border)"/>
        <text class="th lk-halo" x="467" y="54" text-anchor="middle">v<tspan dy="0.25em" font-size="0.72em">正</tspan><tspan dy="-0.25em"> / v</tspan><tspan dy="0.25em" font-size="0.72em">逆</tspan><tspan dy="-0.25em"> 随时间变化</tspan></text>
        <line x1="354" y1="305" x2="594" y2="305" stroke="var(--text)" stroke-width="1.8" marker-end="url(#ceq-ah-txt)"/>
        <line x1="354" y1="305" x2="354" y2="82" stroke="var(--text)" stroke-width="1.8" marker-end="url(#ceq-ah-txt)"/>
        <text class="ts lk-var" x="342" y="88" text-anchor="end">v</text>
        <text class="ts lk-var" x="592" y="324">t</text>
        <path id="eq-varea" d="" fill="url(#ceq-g-acc)" opacity="0.7"/>
        <path id="eq-vf" fill="none" stroke="var(--accent)" stroke-width="2.4" d="M354 190 H460 L584 190"/>
        <path id="eq-vr" fill="none" stroke="var(--info)" stroke-width="2.2" stroke-dasharray="5 3" d="M354 190 H460 L584 190"/>
        <text class="ts lk-halo" x="396" y="102" fill="var(--accent)">实线 v<tspan dy="0.25em" font-size="0.72em">正</tspan></text>
        <text class="ts lk-halo" x="515" y="102" fill="var(--info)">虚线 v<tspan dy="0.25em" font-size="0.72em">逆</tspan></text>
        <text class="ve-el lk-halo" id="eq-vtag" x="470" y="346" text-anchor="middle">扰动后锁定体积</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span><span class="ve-ref" data-ref="qk">2A(g) ⇌ A₂(g)</span>，理想气体基元反应。用相对于标准压强的分压计算 Q = p(A₂) / p(A)²。曲线按本次初始较大速率归一化。</figcaption>
  <ol class="ve-cap">
    <li>初温 500 K，初始相对分压 p(A) = 1。拖动滑块改变 p(A₂)，比较扰动后的 Q 与同温下的 K。</li>
    <li>保持气体组成和总压不变，比较两种温度的 K。假定 ΔH 恒定，升温时放热反应的 K 减小，吸热反应的 K 增大。</li>
    <li>在选定温度下加惰气。恒容时反应气体分压不变，恒压扩容至两倍时各减半。随后固定体积，观察正逆速率趋于相等。</li>
  </ol>
</figure>"""
    js = (
        "(function(){"
        + _JS_SEG_HELPER
        + f"const K0={k_val}, Q0={q_init}, dH={delta_h}, mode0='{inert}';"
        + """
        const el = id => document.getElementById('eq-' + id);
        const q = document.getElementById('eq-q'), heat = document.getElementById('eq-heat');
        let heated = false;
        // For 2A ⇌ A₂ at fixed T and V, a + 2b = total.
        // Integrate da/dt = total - a - 2 K a² using elapsed relaxation times.
        function rates(a, b, K) {
            const total = a + 2*b;
            const root = Math.sqrt(1 + 8*K*total);
            const steady = 2*total/(1 + root);
            const other = -(1 + root)/(4*K);
            const initial = (a - steady)/(a - other);
            const scale = Math.max(K*a*a, b);
            const f = [], r = [];
            for (let i=0; i<=100; ++i) {
                const u = initial * Math.exp(-7*i/100);
                const p = i===0 ? a : steady + (steady-other)*u/(1-u);
                const x = (354 + 2.32*i).toFixed(2);
                f.push(x + ' ' + (305 - 180*K*p*p/scale).toFixed(3));
                r.push(x + ' ' + (305 - 90*(total-p)/scale).toFixed(3));
            }
            el('vf').setAttribute('d', 'M'+f.join(' L'));
            el('vr').setAttribute('d', 'M'+r.join(' L'));
            document.getElementById('eq-varea').setAttribute('d', 'M'+f.join(' L')+' L'+r.reverse().join(' L')+' Z');
        }
        function update() {
            const mode = _gs('eq-inert',mode0);
            const factor = mode === 'const_P' ? 2 : 1;
            const original = +q.value;
            const Q = factor*original;
            const K = K0*Math.exp(heated ? dH*1000/8.314*(1/500-1/510) : 0);
            const equal = Math.abs(Q-K) <= Number.EPSILON*Math.max(Q,K);
            let digits = 6;
            const fmt = x => String(+x.toPrecision(digits));
            // A nonzero direction must be legible in the displayed numbers.
            while(digits < 17 && (Number(fmt(original)) !== original ||
                  (!equal && fmt(Q) === fmt(K)))) digits++;
            const dir = equal ? '平衡态 (Q=K)' : Q<K ? '正向反应 (Q<K)' : '逆向反应 (Q>K)';
            const low = Math.min(-1,Math.log10(K)), high = Math.max(1.35,Math.log10(K));
            const x = v => 75 + 184*(Math.log10(v)-low)/(high-low);
            el('qv').textContent = fmt(original);
            el('k-show').textContent = (heated?'510':'500')+' K，K = '+fmt(K);
            el('dir').textContent = 'Q = '+fmt(Q)+'，'+dir;
            el('k-mark').setAttribute('x1', x(K));
            el('k-mark').setAttribute('x2', x(K));
            el('qk-zone').setAttribute('x', x(K)-22);
            for (const id of ['q-dot','q-halo']) el(id).setAttribute('cx', x(Q));
            for (const [id,val] of [['k',K],['q',Q]]) {
                const label = el(id+'-svg');
                label.setAttribute('x', x(val));
                label.textContent = id.toUpperCase()+'='+fmt(val);
            }
            el('gas-fill').setAttribute('width',106*factor);
            el('piston').setAttribute('x',54+106*factor);
            el('pist-lbl').textContent = factor===2 ? '恒压扩容至 2V' : '体积 V';
            el('inert-out').textContent = factor===2 ? '恒压充惰气，Q 变为原来的 2 倍' :
                mode==='const_V' ? '恒容充惰气，Q 和两速率瞬时不变' : '未加惰气';
            el('vtag').textContent = '起点  '+ (equal?'正逆速率相等':Q<K?'正速率大于逆速率':'逆速率大于正速率');
            heat.textContent = heated?'恢复到 500 K':'升温至 510 K';
            heat.setAttribute('aria-pressed', String(heated));
            rates(1/factor, original/factor, K);
        }
        _bs('eq-inert', update);
        q.addEventListener('input',update);
        q.addEventListener('change',update);
        heat.addEventListener('click',function(){heated=!heated;update();});
        document.getElementById('eq-reset').addEventListener('click',function(){
            q.value=String(Q0);heated=false;_ss('eq-inert',mode0);update();
        });
        update();
        })();
        """
    )
    return _doc(
        register="instrument",
        title="化学平衡移动与 Q/K 及速率曲线仪",
        subtitle="以气相二聚为例，先判断扰动瞬间的方向，再观察正逆反应速率的变化。",
        body_html=body,
        script_js=js,
    )


# The equation service returns counts and net charge including coefficients.
# Keep oxidation numbers separate: e.g. oxygen in a peroxide is not oxide oxygen.
_RX_OXIDATION = {
    "FeS2": {"Fe": 2, "S": -1},
    "Cu2S": {"Cu": 1, "S": -2},
    "FeCl2": {"Fe": 2, "Cl": -1},
    "FeCl3": {"Fe": 3, "Cl": -1},
    "FeBr2": {"Fe": 2, "Br": -1},
    "FeI2": {"Fe": 2, "I": -1},
    "CuCl2": {"Cu": 2, "Cl": -1},
    "ZnCl2": {"Zn": 2, "Cl": -1},
    "MnCl2": {"Mn": 2, "Cl": -1},
    "HCl": {"H": 1, "Cl": -1},
    "HBr": {"H": 1, "Br": -1},
    "NaCl": {"Na": 1, "Cl": -1},
    "KCl": {"K": 1, "Cl": -1},
    "KBr": {"K": 1, "Br": -1},
    "HClO": {"H": 1, "Cl": 1, "O": -2},
    "ClO^1-": {"Cl": 1, "O": -2},
    "NaClO": {"Na": 1, "Cl": 1, "O": -2},
    "KClO3": {"K": 1, "Cl": 5, "O": -2},
    "H2O2": {"H": 1, "O": -1},
    "Na2O2": {"Na": 1, "O": -1},
    "H2O": {"H": 1, "O": -2},
    "OH^1-": {"H": 1, "O": -2},
    "NaOH": {"Na": 1, "O": -2, "H": 1},
    "Cu(OH)2": {"Cu": 2, "O": -2, "H": 1},
    "Fe2O3": {"Fe": 3, "O": -2},
    "Fe(OH)2": {"Fe": 2, "O": -2, "H": 1},
    "Fe(OH)3": {"Fe": 3, "O": -2, "H": 1},
    "Na2O": {"Na": 1, "O": -2},
    "CuO": {"Cu": 2, "O": -2},
    "Al2O3": {"Al": 3, "O": -2},
    "SiO2": {"Si": 4, "O": -2},
    "MnO2": {"Mn": 4, "O": -2},
    "MnO4^1-": {"Mn": 7, "O": -2},
    "KMnO4": {"K": 1, "Mn": 7, "O": -2},
    "CO": {"C": 2, "O": -2},
    "CO2": {"C": 4, "O": -2},
    "Na2CO3": {"Na": 1, "C": 4, "O": -2},
    "SO2": {"S": 4, "O": -2},
    "SO3": {"S": 6, "O": -2},
    "H2SO4": {"H": 1, "S": 6, "O": -2},
    "CuSO4": {"Cu": 2, "S": 6, "O": -2},
    "ZnSO4": {"Zn": 2, "S": 6, "O": -2},
    "FeSO4": {"Fe": 2, "S": 6, "O": -2},
    "Na2SO4": {"Na": 1, "S": 6, "O": -2},
    "NH3": {"N": -3, "H": 1},
    "NO": {"N": 2, "O": -2},
    "NO2": {"N": 4, "O": -2},
    "NO3^1-": {"N": 5, "O": -2},
    "HNO3": {"N": 5, "O": -2, "H": 1},
    "Cu(NO3)2": {"Cu": 2, "N": 5, "O": -2},
    "NaNO2": {"Na": 1, "N": 3, "O": -2},
}
_RX_SUPER = str.maketrans("0123456789+-", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻")
_RX_SUB = str.maketrans("0123456789", "₀₁₂₃₄₅₆₇₈₉")
_RxSide = list[tuple[int, str, dict[str, int], int]]
_RxCounts = dict[str, Counter[tuple[int, str]]]


def _rx_counts(side: _RxSide) -> _RxCounts | None:
    """Count atoms by species and state. Do not infer an unknown mixed valence."""
    counts: _RxCounts = {}
    for coeff, formula, atoms, charge in side:
        if formula == "Fe3O4":
            for element, val, n in (("Fe", 2, 1), ("Fe", 3, 2), ("O", -2, 4)):
                counts.setdefault(element, Counter())[val, formula] += n * coeff
            continue
        states = _RX_OXIDATION.get(formula)
        if len(atoms) == 1:
            ((element, amount),) = atoms.items()
            if amount and charge % amount == 0:
                states = {element: charge // amount}
        if not states or states.keys() != atoms.keys():
            return None
        if sum(states[e] * n for e, n in atoms.items()) != charge:
            return None
        for element, n in atoms.items():
            counts.setdefault(element, Counter())[states[element], formula] += n
    return counts


def _rx_name(species: str) -> str:
    formula, _, ion = species.partition("^")
    return formula.translate(_RX_SUB) + ion.removeprefix("1").translate(_RX_SUPER)


def _infer_chem_redox_info(eq_raw: str) -> dict[str, Any]:
    # Share the verifier's treatment of parentheses, superscript charges and
    # subscripts. In particular MnO4- contains four O atoms and one minus sign.
    from deeptutor.services.practice.stem_verifiers.chemistry import parse_chemical_equation

    text = re.sub(r"—[一-龥、]+(?=[→⇌])", "", eq_raw)
    text = re.sub(r"\((?:冷稀|浓|稀|aq|g|s|l)\)", "", text)
    sides = parse_chemical_equation(text)
    report: dict[str, Any] = {
        "ok": False,
        "check": "未能识别反应式，请检查化学式与反应符号",
        "count": None,
        "rows": [],
        "kind": "先核对反应式",
    }
    if not sides:
        return report
    totals = []
    for side in sides:
        tally: Counter[str] = Counter()
        for _, _, atoms, charge in side:
            tally.update(atoms)
            tally["电荷"] += charge
        totals.append(tally)
    left, right = totals
    errors = [
        f"{key} {left[key]}≠{right[key]}"
        for key in sorted(left.keys() | right.keys())
        if left[key] != right[key]
    ]
    if errors:
        report["check"] = "不守恒，" + "，".join(errors)
        return report
    report.update(
        ok=True,
        check=f"原子守恒，两侧净电荷均为 {left['电荷'] if left['电荷'] <= 0 else '+' + str(left['电荷'])}",
        kind="需另查各元素价态",
    )
    lhs, rhs = map(_rx_counts, sides)
    if not lhs or not rhs:
        return report
    raised, lowered = set(), set()
    lost = gained = 0
    rows = []
    for el, reactants in lhs.items():
        products = rhs[el]
        # Cancel unchanged atoms first. A nitrate counterion, for example, must
        # not count as a second source of oxidising power.
        for before in sorted(reactants):
            for after in sorted(products):
                if before[0] == after[0]:
                    n = min(reactants[before], products[after])
                    reactants[before] -= n
                    products[after] -= n
        for before in sorted(reactants):
            for after in sorted(products):
                n = min(reactants[before], products[after])
                if not n:
                    continue
                reactants[before] -= n
                products[after] -= n
                v0, src = before
                v1, dest = after
                delta = n * (v1 - v0)
                if delta > 0:
                    raised.add(el)
                    lost += delta
                else:
                    lowered.add(el)
                    gained -= delta
                rows.append(
                    {
                        "el": el,
                        "a": f"{v0:+d}" if v0 else "0",
                        "b": f"{v1:+d}" if v1 else "0",
                        "n": n,
                        "delta": delta,
                        "src": _rx_name(src),
                        "dest": _rx_name(dest),
                    }
                )
    if lost != gained:
        return report
    kind = "价态未变" if not lost else "不同元素间的氧化还原"
    for el in sorted(raised & lowered):
        changes = [row for row in rows if row["el"] == el]
        if len({row["a"] for row in changes}) == 1:
            kind = f"{el} 元素发生歧化"
        elif len({row["b"] for row in changes}) == 1:
            kind = f"{el} 元素发生归中"
        else:
            kind = f"{el} 有多组价态变化"
    rows.sort(key=lambda row: row["delta"] < 0)
    report.update(count=lost, kind=kind, rows=rows)
    return report


@bilingual("chem_redox_stepper_v1")
def _build_chem_redox_stepper(params: dict[str, Any]) -> str:
    equation = _safe_str(params.get("equation"), "2FeCl3 + Cu = 2FeCl2 + CuCl2")
    bridge = _safe_str(params.get("bridge"), "double")
    if bridge not in ("double", "single", "disprop"):
        bridge = "double"
    medium = _safe_str(params.get("medium"), "neutral")
    if medium not in ("neutral", "acid", "base"):
        medium = "neutral"
    seg_bridge = _seg_group(
        "rx-bridge",
        "选择氧化还原线桥标法",
        [("double", "双线桥"), ("single", "单线桥"), ("disprop", "歧化与归中")],
        bridge,
    )
    seg_medium = _seg_group(
        "rx-medium",
        "复习不同介质的半反应配平方法",
        [("neutral", "原式核对"), ("acid", "酸性介质"), ("base", "碱性介质")],
        medium,
    )
    info = _infer_chem_redox_info(equation)
    count = info["count"]
    summary = (
        f"按所写系数转移 {count} 个电子。得、失电子数相等，计算转移总数时只计一侧。"
        if count is not None
        else "先核实化学式、原子数和净电荷。价态资料不足时不推断转移电子数。"
    )
    from deeptutor.services.practice.stem_verifiers.chemistry import parse_species

    def display_species(match: re.Match[str]) -> str:
        species = parse_species(match[0])
        if not species:
            return match[0]
        coeff, formula, _, _ = species
        return (str(coeff) if coeff > 1 else "") + _rx_name(formula)

    # Preserve condition labels, arrows and the plus signs between terms.
    shown = re.sub(
        r"\d*(?:[A-Z][a-z]?[\d₀-₉]*|\([A-Z][A-Za-z\d]*\)\d*)+(?:[⁺⁻⁰¹²³⁴⁵⁶⁷⁸⁹]+|[+-](?!\S))?",
        display_species,
        equation,
    )
    rows = []
    for i in range(max(1, len(info["rows"]))):
        y = 100 + (i + 0.5) * 180 / max(1, len(info["rows"]))
        rows.append(f"""
        <g id="rx-row-{i}" data-s="2" data-ref="ebridge">
          <text id="rx-src-{i}" class="th lk-halo" x="139" y="{y + 5:g}" text-anchor="middle"></text>
          <path id="rx-arc{i + 1}" d="M244 {y + 8:g} H396" stroke="var(--accent)" stroke-width="2" marker-end="url(#crx-ah-acc)"/>
          <text id="rx-delta-{i}" class="ts lk-halo" x="320" y="{y - 6:g}" text-anchor="middle"></text>
          <text id="rx-dest-{i}" class="th lk-halo" x="501" y="{y + 5:g}" text-anchor="middle"></text>
        </g>""")
    body = f"""<section class="ctrl-bar">
  <span class="pill" id="rx-eq-pill" aria-label="{html_lib.escape(equation, quote=True)}">{html_lib.escape(shown)}</span>
  {seg_bridge}
  {seg_medium}
  <button type="button" id="rx-check" aria-label="核对守恒">核对原子与电荷</button>
  <button type="button" id="rx-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <span class="lk-kpi" id="rx-status">请核对原子与电荷</span>
  <span class="lk-kpi" id="rx-pad">{info["kind"]}</span>
  <span class="lk-kpi" id="rx-chg">两侧净电荷应相等</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="核对各元素的化合价和电子去向">
      <title>氧化还原反应的电子收支</title>
      <desc>双线桥按相同元素逐行比较反应前后，单线桥从失电子的还原剂指向得电子的氧化剂。</desc>
      {_defs_4layer("crx")}
      <rect width="640" height="400" rx="10" fill="var(--surface)" stroke="var(--border)"/>
      <g data-s="1">
        <rect x="32" y="60" width="214" height="230" rx="8" fill="url(#crx-g-acc)" stroke="var(--accent)"/>
        <rect x="394" y="60" width="214" height="230" rx="8" fill="url(#crx-g-info)" stroke="var(--info)"/>
        <text class="th lk-halo" id="rx-arc-t" x="320" y="35" text-anchor="middle">{info["kind"]}</text>
        <text class="ts lk-halo" id="rx-left" x="139" y="88" text-anchor="middle">反应物</text>
        <text class="ts lk-halo" id="rx-right" x="501" y="88" text-anchor="middle">生成物</text>
        <path d="M55 102 H223 M417 102 H585" fill="none" stroke="var(--border-bright)"/>
      </g>
      {"".join(rows)}
      <g id="rx-single" data-s="2" style="display:none">
        <text id="rx-donor" class="th lk-halo" x="139" y="190" text-anchor="middle"></text>
        <path d="M246 187 H394" stroke="var(--accent)" stroke-width="2.8" marker-end="url(#crx-ah-acc)"/>
        <text id="rx-total" class="th lk-halo" x="320" y="168" text-anchor="middle"></text>
        <text id="rx-acceptor" class="th lk-halo" x="501" y="190" text-anchor="middle"></text>
      </g>
      <g data-s="3">
        <text class="th lk-halo" id="rx-rule-svg" x="320" y="325" text-anchor="middle">沿电子转移方向读图</text>
        <rect id="rx-med-box" x="62" y="346" width="516" height="36" rx="8" fill="var(--accent-dim)" stroke="var(--border-bright)"/>
        <text class="ts lk-halo" id="rx-med-svg" x="320" y="369" text-anchor="middle">逐个元素核对原子数</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span><span class="ve-ref" data-ref="ebridge">{summary}</span> 介质按钮只切换配平提示，不改变题设的介质和产物。</figcaption>
  <ol class="ve-cap">
    <li>比较同一元素的价态，抵消价态不变的原子。还原剂失电子被氧化，氧化剂得电子被还原。</li>
    <li>双线桥分列各元素的变化，单线桥从还原剂指向氧化剂，只标电子数。歧化时同一种物质既作氧化剂又作还原剂。</li>
    <li>离子方程式还要核对净电荷。半反应中按介质补齐氢和氧，再加电子配平电荷。</li>
  </ol>
</figure>"""
    # Only the parsed result goes to the client. The immutable equation does not
    # need a second charge parser in JavaScript.
    js = (
        "(function(){"
        + _JS_SEG_HELPER
        + f"const result=JSON.parse({_js_str(json.dumps(info, ensure_ascii=False))});"
        + f"const b0='{bridge}',m0='{medium}';"
        + """
        const el = id => document.getElementById('rx-'+id);
        const rows = result.rows;
        function update(){
            const mode = _gs('rx-bridge',b0), medium = _gs('rx-medium',m0);
            const single = mode==='single' && rows.length>0;
            const byElement = mode==='disprop';
            el('left').textContent = single ? '还原剂' : '反应物中的价态';
            el('right').textContent = single ? '氧化剂' : '生成物中的价态';
            el('single').style.display=single?'inline':'none';
            if(!rows.length){
                el('row-0').style.display='none';
                el('rule-svg').textContent=result.kind;
            } else {
                const sources = sign => Array.from(new Set(rows.filter(r=>r.delta*sign>0).map(r=>r.src))).join('、');
                el('donor').textContent=sources(1);
                el('acceptor').textContent=sources(-1);
                el('total').textContent=result.count+'e⁻';
                rows.forEach((row,i)=>{
                    el('row-'+i).style.display=single?'none':'inline';
                    el('src-'+i).textContent=byElement ? row.n+' × '+row.el+' ('+row.a+')' : row.src+' 中 '+row.el+' ('+row.a+')';
                    el('dest-'+i).textContent=byElement ? row.n+' × '+row.el+' ('+row.b+')' : row.dest+' 中 '+row.el+' ('+row.b+')';
                    const gain=row.delta<0, arrow=el('arc'+(i+1));
                    el('delta-'+i).textContent=(gain?'得 ':'失 ')+Math.abs(row.delta)+'e⁻';
                    arrow.setAttribute('stroke',gain?'var(--info)':'var(--accent)');
                    arrow.setAttribute('marker-end',gain?'url(#crx-ah-info)':'url(#crx-ah-acc)');
                });
                el('rule-svg').textContent=single?'电子由还原剂转给氧化剂':byElement?
                    '同一元素的价态是分开还是靠拢？':'化合价变化量乘发生变化的原子数';
            }
            el('arc-t').textContent=result.count===null?result.kind:result.kind+'，转移 '+result.count+'e⁻';
            el('pad').textContent=medium==='acid'?'先用水补氧，再用氢离子补氢':medium==='base'?
                '将酸性配平式两侧加等量氢氧根，合并水并约简':'按原式核对原子数与净电荷';
            el('med-svg').textContent=medium==='acid'?'酸性半反应用 H⁺ 和 H₂O':medium==='base'?
                '碱性半反应用 OH⁻ 和 H₂O':'总反应中不保留转移的电子';
            el('chg').textContent=result.count===null?'暂不推断电子数':'得电子数与失电子数均为 '+result.count;
        }
        _bs('rx-bridge',update);_bs('rx-medium',update);
        document.getElementById('rx-check').addEventListener('click',()=>{el('status').textContent=result.check;});
        document.getElementById('rx-reset').addEventListener('click',()=>{
            _ss('rx-bridge',b0);_ss('rx-medium',m0);
            el('status').textContent='请核对原子与电荷';update();
        });
        update();
        })();
        """
    )
    return _doc(
        register="paper",
        title="氧化还原反应中的电子转移",
        subtitle="先标明价态，再看每种物质在反应中得到或失去多少电子。",
        body_html=body,
        script_js=js,
    )


@bilingual("chem_aqueous_delta_ph_v1")
def _build_chem_aqueous_delta_ph(params: dict[str, Any]) -> str:
    acid = _safe_str(params.get("acid"), "H2CO3")
    if acid not in ("CH3COOH", "H2C2O4", "H2CO3"):
        acid = "H2CO3"
    ph = _safe_float(params.get("ph", 7.0), 7.0, lo=0.0, hi=14.0)
    ph_x = 80.0 + (ph / 14.0) * 480.0
    seg_acid = _seg_group(
        "dp-acid",
        "选择一元或二元弱酸体系",
        [("CH3COOH", "CH₃COOH (一元)"), ("H2C2O4", "H₂C₂O₄ (二元)"), ("H2CO3", "碳酸体系 (二元)")],
        acid,
    )
    body = f"""<section class="ctrl-bar">
  {seg_acid}
  <label for="dp-ph">溶液 pH = <strong id="dp-phv">{ph:.2f}</strong>
    <input class="lk-slider" id="dp-ph" type="range" min="0" max="14" step="0.01" value="{ph:.2f}" aria-label="调节溶液 pH 值">
  </label>
  <button type="button" id="dp-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <div class="lk-kpi"><span>当前 pH</span><strong id="dp-k-ph">{ph:.2f}</strong></div>
  <div class="lk-kpi"><span>占比最大</span><strong id="dp-k-dom">HCO₃⁻</strong></div>
  <div class="lk-kpi"><span>按电离级数列出分数</span><strong id="dp-k-fr">计算中</strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="弱酸分布分数δ-pH与指示剂变色带">
      <title>弱酸分布分数与 pH 的关系</title>
      <desc>展示 δ0、δ1、δ2 分布曲线随 pH 变化、相邻两种微粒等浓度时的 pH 及甲基橙酚酞变色区间</desc>
      {_defs_4layer("dp")}
      <rect x="0" y="0" width="640" height="400" fill="url(#dp-dots)"></rect>
      <rect x="186" y="294" width="45" height="14" rx="4" fill="var(--warn)" fill-opacity="0.3" stroke="var(--warn)"></rect>
      <text class="ts" x="152" y="328">甲基橙 3.1～4.4</text>
      <rect x="361" y="294" width="62" height="14" rx="4" fill="url(#dp-g-acc)" stroke="var(--accent)"></rect>
      <text class="ts" x="352" y="328">酚酞 8.2～10.0</text>
      {"".join(f'<text class="ts" x="{80 + i * 480 / 14:.1f}" y="292" text-anchor="middle">{i}</text>' for i in range(0, 15, 2))}
      <line x1="80" y1="278" x2="572" y2="278" stroke="var(--text)" stroke-width="2" marker-end="url(#dp-ah-txt)"></line>
      <line x1="80" y1="278" x2="80" y2="48" stroke="var(--text)" stroke-width="2" marker-end="url(#dp-ah-txt)"></line>
      <text class="ts" x="42" y="65">δ=1</text>
      <text class="ts" x="48" y="170">0.5</text>
      <text class="ts" x="580" y="282">pH</text>
      <path id="dp-c0" class="ve-e" d="M80 62 C220 64, 280 272, 560 276" stroke-width="3"></path>
      <path id="dp-c1" fill="none" stroke="var(--info)" stroke-width="2.6" d="M80 276 C220 272, 265 72, 365 72 C455 72, 495 272, 560 276"></path>
      <path id="dp-c2" fill="none" stroke="var(--ok)" stroke-width="2.4" stroke-dasharray="6 3" d="M80 276 L355 276 C435 272, 490 64, 560 62"></path>
      <line id="dp-cur" x1="{ph_x:.1f}" y1="54" x2="{ph_x:.1f}" y2="278" stroke="var(--accent)" stroke-width="2.6" stroke-dasharray="4 3"></line>
      <text class="ve-el" id="dp-pka-lbl" x="320" y="33" text-anchor="middle">相邻两种微粒等浓度</text>
      <g id="dp-series0">
        <line x1="58" y1="357" x2="88" y2="357" stroke-width="3" stroke="var(--accent)"/>
        <text class="th" id="dp-label0" x="96" y="361"></text>
      </g>
      <g id="dp-series1">
        <line x1="253" y1="357" x2="283" y2="357" stroke-width="2.6" stroke="var(--info)"/>
        <text class="th" id="dp-label1" x="291" y="361"></text>
      </g>
      <g id="dp-series2">
        <line x1="435" y1="357" x2="465" y2="357" stroke-width="2.4" stroke-dasharray="6 3" stroke="var(--ok)"/>
        <text class="th" id="dp-label2" x="473" y="361"></text>
      </g>
      <text class="ts" id="dp-dom-svg" x="320" y="389" text-anchor="middle"></text>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>25 ℃，理想稀溶液近似。曲线给出每种微粒在不同 pH 下所占的分数。碳酸体系中 H₂CO₃* 合计溶解的 CO₂ 和 H₂CO₃。</figcaption>
  <ol class="ve-cap">
    <li>沿曲线读数。δ₀ 表示未电离形态所占的分数，δ₁ 和 δ₂ 分别对应失去一个和两个质子的形态，各分数之和为 1。</li>
    <li>只有相邻两级对应的共轭酸碱对等浓度时，才可从交点直接读这一电离步骤的 p<i>K</i>ₐ。指示剂变色范围用横条标出。</li>
    <li>下方另举只溶入一种钠盐、无气体逸出的例子。电荷守恒按离子电荷数的绝对值加权，结合物料守恒消去钠离子浓度可得质子守恒式。</li>
  </ol>
</figure>
<div class="readout" aria-live="polite">
  <span class="pill" id="dp-dom"></span>
  <span class="pill" id="dp-fracs"></span>
  <span class="pill" id="dp-cons"></span>
  <span class="pill" id="dp-proton"></span>
</div>"""
    js = (
        "(function(){"
        + _JS_SEG_HELPER
        + f"const a0='{acid}',p0={ph:.2f};"
        + """
        const el = id => document.getElementById('dp-'+id);
        const ph = document.getElementById('dp-ph');
        const cfg = {
            CH3COOH: {pK:[4.75],names:['CH₃COOH','CH₃COO⁻'],salt:'CH₃COONa'},
            H2C2O4: {pK:[1.25,4.27],names:['H₂C₂O₄','HC₂O₄⁻','C₂O₄²⁻'],salt:'NaHC₂O₄'},
            H2CO3: {pK:[6.35,10.33],names:['H₂CO₃*','HCO₃⁻','CO₃²⁻'],salt:'NaHCO₃'}
        };
        const x = p => 80+p*480/14;
        function fractions(pK,p){
            const weights=[1];
            pK.forEach((k,i)=>weights.push(weights[i]*Math.pow(10,p-k)));
            const total=weights.reduce((a,b)=>a+b);
            return weights.map(w=>w/total);
        }
        function plot({pK,names,salt}){
            const labels=['δ₀','δ₁','δ₂'];
            const points=names.map(()=>[]);
            for(let i=0;i<=280;i++){
                const p=i/20;
                fractions(pK,p).forEach((v,j)=>points[j].push(
                    (i===0?'M':'L')+x(p).toFixed(2)+' '+(278-216*v).toFixed(2)));
            }
            for(let j=0;j<3;j++){
                const path=el('c'+j);
                const show=j<names.length;
                path.style.display=el('series'+j).style.display=show?'inline':'none';
                path.setAttribute('d',show?points[j].join(' '):'');
                el('label'+j).textContent=show?labels[j]+'  '+names[j]:'';
            }
            const diprotic=names.length===3;
            el('pka-lbl').textContent=diprotic ? 'pKa₁ = '+pK[0]+'     pKa₂ = '+pK[1] : 'pKa = '+pK[0];
            el('dom').textContent='单盐示例  '+salt+' 水溶液';
            const c=names.map(n=>'c('+n+')');
            el('fracs').textContent='物料守恒  c(Na⁺) = '+c.join(' + ');
            el('cons').textContent='电荷守恒  c(Na⁺) + c(H⁺) = '+c[1]+(diprotic?' + 2'+c[2]:'')+' + c(OH⁻)';
            el('proton').textContent='质子守恒  c(H⁺) + '+c[0]+' = c(OH⁻)'+(diprotic?' + '+c[2]:'');
        }
        let last;
        function update(){
            const a=_gs('dp-acid',a0), p=+ph.value;
            if(last!==a){plot(cfg[a]);last=a;}
            const {names,pK}=cfg[a];
            const f=fractions(pK,p), max=Math.max(...f);
            const top=names.filter((_,i)=>max-f[i]<1e-10);
            el('phv').textContent=el('k-ph').textContent=p.toFixed(2);
            el('k-dom').textContent=top.join('、');
            el('k-fr').textContent=f.map(v=>v.toFixed(3)).join(' / ');
            el('dom-svg').textContent=(top.length>1?'等浓度  ':'占比最大  ')+top.join(' 和 ');
            el('cur').setAttribute('x1',x(p));
            el('cur').setAttribute('x2',x(p));
        }
        _bs('dp-acid',update);
        ph.addEventListener('input',update);
        document.getElementById('dp-reset').addEventListener('click',()=>{_ss('dp-acid',a0);ph.value=String(p0);update();});
        update();
        })();
        """
    )
    return _doc(
        register="instrument",
        title="弱酸的分布分数与三大守恒",
        subtitle="沿 pH 轴移动虚线，找出一对共轭酸碱浓度相等的位置。",
        body_html=body,
        script_js=js,
    )


@bilingual("chem_electrochem_membrane_v1")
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
        [
            ("salt_bridge", "盐桥原电池"),
            ("fuel_cell", "燃料电池"),
            ("chlor_alkali", "氯碱阳膜"),
            ("bipolar", "双极膜电渗析"),
        ],
        mode,
    )
    seg_med = _seg_group(
        "em-med",
        "选择燃料电池介质",
        [("base", "碱性 OH⁻"), ("acid", "酸性 H⁺")],
        medium,
    )
    body = f"""<section class="ctrl-bar">
  {seg_mode}
  <div id="em-choice">燃料电池介质 {seg_med}</div>
  <button type="button" id="em-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <div class="lk-kpi"><span>装置性质</span><strong id="em-k-kind">判断能量转化</strong></div>
  <div class="lk-kpi"><span>外电路电子流</span><strong id="em-k-e">沿导线观察</strong></div>
  <div class="lk-kpi"><span>内电路离子迁移</span><strong id="em-k-ion">观察膜或盐桥</strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="外电路电子流与内电路离子穿膜迁移">
      <title>电极反应与离子迁移</title>
      <desc>左边为阳极，右边为阴极。橙色箭头标出导线中电子的方向，蓝色和绿色箭头分别标出阴、阳离子的迁移方向。</desc>
      {_defs_4layer("ecm")}
      <rect width="640" height="400" rx="10" fill="var(--surface)" stroke="var(--border)"/>
      <rect width="640" height="400" rx="10" fill="url(#ecm-dots)"/>
      <g data-s="1">
        <text class="th" id="em-wire-t" x="320" y="34" text-anchor="middle"></text>
        <path class="ve-e" id="em-wire" d="M54 130 V80 H249 M391 80 H586 V130"/>
        <line x1="105" y1="80" x2="195" y2="80" stroke="var(--accent)" stroke-width="2.5" marker-end="url(#ecm-ah-acc)"/>
        <line x1="441" y1="80" x2="531" y2="80" stroke="var(--accent)" stroke-width="2.5" marker-end="url(#ecm-ah-acc)"/>
        <text class="ts" x="154" y="69" text-anchor="middle">e⁻</text>
        <text class="ts" x="486" y="69" text-anchor="middle">e⁻</text>
        <rect id="em-psu" x="249" y="61" width="142" height="38" rx="6" fill="var(--surface)" stroke="var(--text)" stroke-width="1.8"/>
        <text id="em-supply" class="th" x="320" y="85" text-anchor="middle"></text>
      </g>
      <g data-s="2">
        <rect x="26" y="131" width="218" height="185" rx="8" fill="url(#ecm-g-info)" stroke="var(--info)" stroke-width="1.5"/>
        <rect x="396" y="131" width="218" height="185" rx="8" fill="url(#ecm-g-acc)" stroke="var(--accent)" stroke-width="1.5"/>
        <rect id="em-dep-l" x="48" y="121" width="12" height="163" rx="3" fill="var(--info)"/>
        <rect id="em-dep-r" x="580" y="121" width="12" height="163" rx="3" fill="var(--accent)"/>
        <g id="em-outer" style="display:none">
          <path d="M76 132 V315 M564 132 V315" stroke="var(--text)" stroke-width="3" stroke-dasharray="3 4"/>
        </g>
        <text class="th lk-halo" id="em-l-lbl" x="155" y="166" text-anchor="middle"></text>
        <text class="ts lk-halo" id="em-l-spec" x="155" y="201" text-anchor="middle"></text>
        <text class="ts lk-halo" id="em-l-rxn" x="155" y="243" text-anchor="middle"></text>
        <text class="th lk-halo" id="em-r-lbl" x="485" y="166" text-anchor="middle"></text>
        <text class="ts lk-halo" id="em-r-spec" x="485" y="201" text-anchor="middle"></text>
        <text class="ts lk-halo" id="em-r-rxn" x="485" y="243" text-anchor="middle"></text>
        <text class="ts lk-halo" id="em-l-note" x="155" y="288" text-anchor="middle"></text>
        <text class="ts lk-halo" id="em-r-note" x="485" y="288" text-anchor="middle"></text>
      </g>
      <g data-s="3" data-ref="membrane">
        <rect id="em-mem" x="244" y="131" width="152" height="185" fill="var(--accent-dim)" stroke="var(--border-bright)" stroke-dasharray="4 4"/>
        <text class="th" id="em-mem-t" x="320" y="164" text-anchor="middle"></text>
        <g id="em-left-arrow">
          <line id="em-ion-l" x1="370" y1="216" x2="249" y2="216" stroke="var(--info)" stroke-width="2.6" marker-end="url(#ecm-ah-info)"/>
          <text class="th" id="em-left-ion" x="320" y="204" text-anchor="middle"></text>
        </g>
        <g id="em-right-arrow">
          <line id="em-ion-r" x1="270" y1="275" x2="391" y2="275" stroke="var(--ok)" stroke-width="2.6" marker-end="url(#ecm-ah-ok)"/>
          <text class="th" id="em-right-ion" x="320" y="263" text-anchor="middle"></text>
        </g>
        <text class="th" id="em-ion-t" x="320" y="351" text-anchor="middle"></text>
        <text class="ts" id="em-foot-svg" x="320" y="379" text-anchor="middle"></text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>左侧阳极发生氧化，右侧阴极发生还原。电子在金属导线中定向移动，溶液内靠<span class="ve-ref" data-ref="membrane">离子迁移</span>导电。</figcaption>
  <ol class="ve-cap">
    <li>原电池放电时，电子经过负载从负极流向正极。电解时，阳极接直流电源正极，阴极接电源负极，要分两段导线看电子流向。</li>
    <li>盐桥离子不能妨碍电极反应。例如含银离子的半电池通常用硝酸钾盐桥，避免生成氯化银沉淀。</li>
    <li>根据膜的选择透过性判断哪些离子能通过。计算极室溶液质量变化时，逐项统计溶入、析出和跨膜的物质。</li>
  </ol>
</figure>
<div class="readout" aria-live="polite">
  <span class="pill" id="em-half"></span>
  <span class="pill" id="em-ph"></span>
</div>"""
    js = (
        "(function(){"
        + _JS_SEG_HELPER
        + f"const m0='{mode}',s0='{medium}';"
        + """
        const el=id=>document.getElementById('em-'+id);
        const cases={
            salt_bridge:{
                left:['负极 Zn','硫酸锌溶液','Zn → Zn²⁺ + 2e⁻','锌片变轻'],
                right:['正极 Cu','硫酸铜溶液','Cu²⁺ + 2e⁻ → Cu','铜片变重'],
                membrane:'硝酸钾盐桥',an:'NO₃⁻',cat:'K⁺',
                ions:'阴离子移向负极，阳离子移向正极',
                note:'锌溶解产生阳离子，铜沉积消耗阳离子',
                equation:'Zn + Cu²⁺ → Zn²⁺ + Cu',
                accounting:'每转移 1 mol 电子，溶解 0.5 mol 锌，析出 0.5 mol 铜。'
            },
            acid:{
                left:['负极','送入氢气','H₂ → 2H⁺ + 2e⁻','生成氢离子'],
                right:['正极','送入氧气','O₂ + 4H⁺ + 4e⁻ → 2H₂O','消耗氢离子'],
                membrane:'质子交换膜',an:'',cat:'H⁺',ions:'氢离子由负极移向正极',
                note:'负极反应乘 2，再与正极反应相加',
                equation:'2H₂ + O₂ → 2H₂O',
                accounting:'理想质子交换膜每通过 1 mol 氢离子，外电路转移 1 mol 电子。'
            },
            base:{
                left:['负极','送入氢气','H₂ + 2OH⁻ → 2H₂O + 2e⁻','消耗氢氧根'],
                right:['正极','送入氧气','O₂ + 2H₂O + 4e⁻ → 4OH⁻','生成氢氧根'],
                membrane:'阴离子交换膜',an:'OH⁻',cat:'',ions:'氢氧根由正极移向负极',
                note:'两极的氢氧根相消，水有部分抵消',
                equation:'2H₂ + O₂ → 2H₂O',
                accounting:'理想情况下，每消耗 1 mol 氧气，正极生成的 4 mol 氢氧根移向负极。'
            },
            chlor_alkali:{
                left:['阳极','精制饱和食盐水','2Cl⁻ → Cl₂↑ + 2e⁻','放出氯气'],
                right:['阴极','稀氢氧化钠溶液','2H₂O + 2e⁻ → H₂↑ + 2OH⁻','放出氢气'],
                membrane:'阳离子交换膜',an:'',cat:'Na⁺',ions:'钠离子从阳极室进入阴极室',
                note:'膜限制氢氧根回迁，使氯气与碱液分开',
                equation:'2NaCl + 2H₂O —通电→ 2NaOH + H₂↑ + Cl₂↑',
                accounting:'按惰性电极、100% 电流效率，仅计钠离子迁移和氢气逸出。每转移 1 mol 电子，阴极室溶液净增约 23 g − 1 g = 22 g。'
            },
            bipolar:{
                left:['靠阳极的碱室','接收氢氧根','阳离子从左侧补入','生成碱'],
                right:['靠阴极的酸室','接收氢离子','阴离子从右侧补入','生成酸'],
                membrane:'双极膜',an:'OH⁻',cat:'H⁺',ions:'氢氧根向阳极，氢离子向阴极',
                note:'仅示意一组制酸碱单元',
                equation:'双极膜界面水解离  H₂O ⇌ H⁺ + OH⁻',
                accounting:'反向偏压促使水解离。理想条件下，每个膜单元每通过 1 mol 电子对应的电荷，向碱室提供 1 mol 氢氧根，向酸室提供 1 mol 氢离子。'
            }
        };
        function update(){
            const mode=_gs('em-mode',m0), fuel=mode==='fuel_cell';
            const electro=mode==='chlor_alkali'||mode==='bipolar';
            const d=cases[fuel?_gs('em-med',s0):mode];
            document.getElementById('em-choice').style.display=fuel?'block':'none';
            el('outer').style.display=mode==='bipolar'?'inline':'none';
            el('k-kind').textContent=electro?'电解装置':'原电池放电';
            el('k-e').textContent=electro?'阳极 → 电源正极，电源负极 → 阴极':'负极 → 负载 → 正极';
            el('supply').textContent=electro?'＋ 直流电源 −':'外接负载';
            el('wire-t').textContent=electro?'阳极接正极，阴极接负极':'电子经负载流向正极';
            ['lbl','spec','rxn','note'].forEach((key,i)=>{
                el('l-'+key).textContent=d.left[i];
                el('r-'+key).textContent=d.right[i];
            });
            el('mem-t').textContent=d.membrane;
            el('left-arrow').style.display=d.an?'inline':'none';
            el('right-arrow').style.display=d.cat?'inline':'none';
            el('left-ion').textContent=d.an;
            el('right-ion').textContent=d.cat;
            el('k-ion').textContent=el('ion-t').textContent=d.ions;
            el('foot-svg').textContent=d.note;
            el('half').textContent=d.equation;
            el('ph').textContent=d.accounting;
        }
        _bs('em-mode',update);_bs('em-med',update);
        document.getElementById('em-reset').addEventListener('click',()=>{_ss('em-mode',m0);_ss('em-med',s0);update();});
        update();
        })();
        """
    )
    return _doc(
        register="blueprint",
        title="原电池、电解池与离子交换膜",
        subtitle="从外电路的电子流向出发，判断各极反应，再追踪溶液中哪些离子在迁移。",
        body_html=body,
        script_js=js,
    )
