"""High School Chemistry Kit v2 interactive template builders — Part B (4 templates)."""

from __future__ import annotations

from typing import Any

from ..shell import (
    _defs_4layer,
    _doc,
    _js_str,
    _safe_float,
    _safe_str,
    _seg_group,
)

def _build_chem_gas_apparatus_chain(params: dict[str, Any]) -> str:
    gas = _safe_str(params.get("gas"), "Cl2")
    if gas not in ("Cl2", "NH3", "SO2", "NO", "C2H4", "CO2"):
        gas = "Cl2"
    order = _safe_str(params.get("order"), "purify_first")
    if order not in ("purify_first", "dry_first"):
        order = "purify_first"
    tube = _safe_str(params.get("tube"), "long_in")
    if tube not in ("long_in", "short_in"):
        tube = "long_in"
    dryer = _safe_str(params.get("dryer"), "H2SO4")
    if dryer not in ("H2SO4", "CaCl2", "soda_lime"):
        dryer = "H2SO4"
    tail = _safe_str(params.get("tail"), "funnel")
    if tail not in ("funnel", "direct"):
        tail = "funnel"
    seg_gas = _seg_group(
        "gc-gas",
        "选择制备气体",
        [("Cl2", "Cl₂"), ("NH3", "NH₃"), ("SO2", "SO₂"), ("NO", "NO"), ("C2H4", "C₂H₄"), ("CO2", "CO₂")],
        gas,
    )
    seg_order = _seg_group("gc-order", "选择除杂与干燥先后顺序", [("purify_first", "先除杂后干燥"), ("dry_first", "先干燥后除杂")], order)
    seg_dryer = _seg_group("gc-dryer", "选择干燥剂种类", [("H2SO4", "浓硫酸"), ("CaCl2", "CaCl₂"), ("soda_lime", "碱石灰")], dryer)
    seg_tube = _seg_group("gc-tube", "选择洗气瓶导管长短", [("long_in", "长进短出"), ("short_in", "短进长出")], tube)
    seg_tail = _seg_group("gc-tail", "选择尾气处理方式", [("funnel", "防倒吸"), ("direct", "直接插液")], tail)
    body = f"""<section class="ctrl-bar">
  <label>目标气体: {seg_gas}</label>
  <label>净化顺序: {seg_order}</label>
  <label>干燥剂: {seg_dryer}</label>
  <label>洗气导管: {seg_tube}</label>
  <label>尾气防倒吸: {seg_tail}</label>
  <button type="button" id="gc-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <div class="lk-kpi"><span>目标气体</span><strong id="gc-k-g">{gas}</strong></div>
  <div class="lk-kpi"><span>收集方法</span><strong id="gc-k-c">向上排空气</strong></div>
  <div class="lk-kpi"><span>装置链自检</span><strong id="gc-k-s">全部规范 ✓</strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="气体制备除杂干燥收集尾气五步装置链">
      <title>气体制备五步装置链与故障诊断</title>
      <desc>模拟发生、除杂、干燥、收集与尾气防倒吸装置连接并实时定位错误操作</desc>
      {_defs_4layer("gc")}
      <rect x="0" y="0" width="640" height="400" fill="url(#gc-dots)"></rect>
      <g data-s="1">
        <rect x="20" y="126" width="96" height="114" rx="10" fill="var(--surface,#fff)" stroke="var(--text)" stroke-width="2" filter="url(#gc-glow)"></rect>
        <text class="th lk-halo" x="68" y="172" text-anchor="middle">1.发生装置</text>
        <text class="ts lk-halo" id="gc-s1" x="68" y="206" text-anchor="middle">Cl<tspan dy="0.25em" font-size="0.72em">2</tspan></text>
      </g>
      <line x1="116" y1="183" x2="142" y2="183" stroke="var(--accent)" stroke-width="2.6" marker-end="url(#gc-ah-acc)"></line>
      <g data-s="2">
        <rect id="gc-b2" x="142" y="126" width="102" height="114" rx="10" fill="url(#gc-g-info)" stroke="var(--accent)" stroke-width="2"></rect>
        <text class="th lk-halo" id="gc-t2" x="193" y="172" text-anchor="middle">2.除杂洗气</text>
        <text class="ts lk-halo" id="gc-s2" x="193" y="206" text-anchor="middle">长进短出</text>
      </g>
      <line x1="244" y1="183" x2="270" y2="183" stroke="var(--accent)" stroke-width="2.6" marker-end="url(#gc-ah-acc)"></line>
      <g data-s="2">
        <rect id="gc-b3" x="270" y="126" width="102" height="114" rx="10" fill="url(#gc-g-acc)" stroke="var(--accent)" stroke-width="2"></rect>
        <text class="th lk-halo" id="gc-t3" x="321" y="172" text-anchor="middle">3.干燥装置</text>
        <text class="ts lk-halo" id="gc-s3" x="321" y="206" text-anchor="middle">浓硫酸</text>
      </g>
      <line x1="372" y1="183" x2="398" y2="183" stroke="var(--accent)" stroke-width="2.6" marker-end="url(#gc-ah-acc)"></line>
      <g data-s="3">
        <rect x="398" y="126" width="98" height="114" rx="10" fill="var(--surface,#fff)" stroke="var(--text)" stroke-width="2"></rect>
        <text class="th lk-halo" x="447" y="172" text-anchor="middle">4.收集装置</text>
        <text class="ts lk-halo" id="gc-s4" x="447" y="206" text-anchor="middle">向上排空气</text>
      </g>
      <line x1="496" y1="183" x2="522" y2="183" stroke="var(--accent)" stroke-width="2.6" marker-end="url(#gc-ah-acc)"></line>
      <g data-s="3">
        <rect id="gc-b5" x="522" y="126" width="98" height="114" rx="10" fill="var(--surface,#fff)" stroke="var(--text)" stroke-width="2"></rect>
        <text class="th lk-halo" x="571" y="172" text-anchor="middle">5.尾气处理</text>
        <text class="ts lk-halo" id="gc-s5" x="571" y="206" text-anchor="middle">防倒吸</text>
      </g>
      <text class="ve-el lk-halo" id="gc-diag-svg" x="320" y="328" text-anchor="middle">装置链自检: 全部规范 ✓</text>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>制纯净干燥气体必守<strong>“先除杂后干燥、洗气长进短出”</strong>，酸碱性试剂严禁与气体反应。</figcaption>
  <ol class="ve-cap">
    <li>水溶液洗气必先除杂再干燥，否则干燥后经过水溶液又引入水蒸气。</li>
    <li>NH<sub>3</sub> 禁用浓 H<sub>2</sub>SO<sub>4</sub> 与 CaCl<sub>2</sub>（生成 CaCl<sub>2</sub>·8NH<sub>3</sub>），须用碱石灰。</li>
    <li>易溶气体（NH<sub>3</sub>/HCl/SO<sub>2</sub>）尾气必须加防倒吸装置，NO 必用排水法不排空气。</li>
  </ol>
</figure>
<div class="readout">
  <span class="pill" id="gc-out">诊断: 装置链规范通过 ✓</span>
</div>"""
    js = (
        "(function(){var gs=document.getElementById('gc-gas'),od=document.getElementById('gc-order'),"
        "dr=document.getElementById('gc-dryer'),tb=document.getElementById('gc-tube'),tl=document.getElementById('gc-tail'),"
        "s1=document.getElementById('gc-s1'),t2=document.getElementById('gc-t2'),s2=document.getElementById('gc-s2'),"
        "t3=document.getElementById('gc-t3'),s3=document.getElementById('gc-s3'),s4=document.getElementById('gc-s4'),"
        "s5=document.getElementById('gc-s5'),ds=document.getElementById('gc-diag-svg'),out=document.getElementById('gc-out'),"
        "kg=document.getElementById('gc-k-g'),kc=document.getElementById('gc-k-c'),ks=document.getElementById('gc-k-s'),"
        "b2=document.getElementById('gc-b2'),b3=document.getElementById('gc-b3'),b5=document.getElementById('gc-b5'),"
        "btn=document.getElementById('gc-reset'),g="
        + _js_str(gas)
        + ",o="
        + _js_str(order)
        + ",d="
        + _js_str(dryer)
        + ",u="
        + _js_str(tube)
        + ",w="
        + _js_str(tail)
        + ";"
        "var colMap={Cl2:'向上排空气',NH3:'向下排空气',SO2:'向上排空气',NO:'排水法(忌空气)',C2H4:'排水法',CO2:'向上排空气'};"
        "function syncAll(){[[gs,g],[od,o],[dr,d],[tb,u],[tl,w]].forEach(function(p){if(!p[0])return;p[0].querySelectorAll('button').forEach(function(b){b.setAttribute('aria-pressed',b.getAttribute('data-val')===p[1]?'true':'false');});});}"
        "function upd(){"
        "if(s1)s1.textContent=g;if(s4)s4.textContent=colMap[g]||'排空气';"
        "if(t2)t2.textContent=o==='purify_first'?'2.除杂洗气':'2.干燥(顺序反!)';"
        "if(t3)t3.textContent=o==='purify_first'?'3.干燥装置':'3.除杂(后又沾水!)';"
        "if(s2)s2.textContent=u==='long_in'?'长进短出':'短进长出(错!)';"
        "if(s3)s3.textContent=d==='H2SO4'?'浓硫酸':(d==='CaCl2'?'无水CaCl₂':'碱石灰');"
        "if(s5)s5.textContent=w==='funnel'?'防倒吸漏斗':'直接插入(险!)';"
        "var errs=[];if(o==='dry_first')errs.push('先干后除重沾水气');"
        "if(u==='short_in')errs.push('洗气短进长出将液体压出');"
        "if(g==='NH3'&&(d==='H2SO4'||d==='CaCl2'))errs.push('NH₃不可用浓硫酸或CaCl₂干燥');"
        "if((g==='Cl2'||g==='SO2'||g==='CO2')&&d==='soda_lime')errs.push('酸性气体不可用碱石灰干燥');"
        "if((g==='NH3'||g==='SO2'||g==='Cl2')&&w==='direct')errs.push('尾气易溶直接插液面会倒吸');"
        "var msg=errs.length===0?'全部规范通过 ✓':('故障: '+errs.join(' · '));"
        "if(kg)kg.textContent=g;if(kc)kc.textContent=colMap[g]||'排空气';if(ks)ks.textContent=errs.length===0?'全部规范 ✓':errs[0];"
        "if(out)out.textContent='诊断: '+msg;if(ds)ds.textContent=errs.length===0?'装置链自检: 通过 ✓':('⚠ '+errs[0]);"
        "if(b2)b2.setAttribute('stroke',o==='dry_first'||u==='short_in'?'var(--risk)':'var(--accent)');"
        "if(b3)b3.setAttribute('stroke',errs.some(function(e){return e.indexOf('干燥')>=0;})?'var(--risk)':'var(--accent)');"
        "if(b5)b5.setAttribute('stroke',w==='direct'?'var(--risk)':'var(--text)');}"
        "if(gs)gs.addEventListener('click',function(e){var b=e.target.closest('button');if(!b)return;g=b.getAttribute('data-val')||'Cl2';syncAll();upd();});"
        "if(od)od.addEventListener('click',function(e){var b=e.target.closest('button');if(!b)return;o=b.getAttribute('data-val')||'purify_first';syncAll();upd();});"
        "if(dr)dr.addEventListener('click',function(e){var b=e.target.closest('button');if(!b)return;d=b.getAttribute('data-val')||'H2SO4';syncAll();upd();});"
        "if(tb)tb.addEventListener('click',function(e){var b=e.target.closest('button');if(!b)return;u=b.getAttribute('data-val')||'long_in';syncAll();upd();});"
        "if(tl)tl.addEventListener('click',function(e){var b=e.target.closest('button');if(!b)return;w=b.getAttribute('data-val')||'funnel';syncAll();upd();});"
        "if(btn)btn.addEventListener('click',function(){g="
        + _js_str(gas)
        + ";o="
        + _js_str(order)
        + ";d="
        + _js_str(dryer)
        + ";u="
        + _js_str(tube)
        + ";w="
        + _js_str(tail)
        + ";syncAll();upd();});syncAll();upd();})();"
    )
    return _doc(
        register="paper",
        title="气体制备—除杂—干燥—收集—尾气装置链模拟器",
        subtitle="调换净化顺序、干燥剂与导管防倒吸设置，实时拦截四大实验失误",
        body_html=body,
        script_js=js,
    )


def _build_chem_industrial_flow_ksp(params: dict[str, Any]) -> str:
    ph = _safe_float(params.get("ph", 3.6), 3.6, lo=1.0, hi=9.0)
    oxidize = bool(params.get("oxidize_fe2", True))
    ph_x = 80.0 + ((ph - 1.0) / 8.0) * 480.0
    body = f"""<section class="ctrl-bar">
  <label for="if-ph">调控 pH: <strong id="if-phv">{ph:.1f}</strong>
    <input class="lk-slider" id="if-ph" type="range" min="10" max="90" value="{int(round(ph * 10))}" aria-label="调节流程除杂 pH 值">
  </label>
  <button type="button" id="if-ox" class="tab-btn{' is-on' if oxidize else ''}" aria-pressed="{'true' if oxidize else 'false'}" aria-label="切换是否先将二价铁氧化为三价铁">
    {'已用 H₂O₂ 氧化 Fe²⁺ → Fe³⁺' if oxidize else '未氧化 (保留 Fe²⁺)'}
  </button>
  <button type="button" id="if-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <div class="lk-kpi"><span>当前调控 pH</span><strong id="if-k-ph">{ph:.1f}</strong></div>
  <div class="lk-kpi"><span>氧化预处理</span><strong id="if-k-ox">{'Fe²⁺ → Fe³⁺' if oxidize else '保留 Fe²⁺'}</strong></div>
  <div class="lk-kpi"><span>除杂安全窗口</span><strong id="if-k-win">[3.2, 4.7) 合法</strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="化工流程六步法与Ksp除杂pH窗口">
      <title>无机化工流程六步法与 Ksp 调 pH 除杂窗口</title>
      <desc>展示粉碎、酸浸、氧化、调 pH 沉淀分离、过滤与结晶六步工艺及多金属离子 lg c-pH 沉淀窗口</desc>
      {_defs_4layer("if")}
      <rect x="0" y="0" width="640" height="400" fill="url(#if-dots)"></rect>
      <g data-s="1">
        <rect x="24" y="24" width="88" height="42" rx="6" fill="var(--surface,#fff)" stroke="var(--text)"></rect>
        <text class="ts" x="68" y="49" text-anchor="middle">1.粉碎浸出</text>
        <rect x="124" y="24" width="88" height="42" rx="6" fill="var(--surface,#fff)" stroke="var(--accent)"></rect>
        <text class="ts" x="168" y="49" text-anchor="middle">2.氧化Fe<tspan dy="-0.35em" font-size="0.72em">2+</tspan></text>
        <rect x="224" y="24" width="88" height="42" rx="6" fill="var(--surface,#fff)" stroke="var(--accent)"></rect>
        <text class="ts" x="268" y="49" text-anchor="middle">3.调pH除杂</text>
        <rect x="324" y="24" width="88" height="42" rx="6" fill="var(--surface,#fff)" stroke="var(--text)"></rect>
        <text class="ts" x="368" y="49" text-anchor="middle">4.过滤除渣</text>
        <rect x="424" y="24" width="88" height="42" rx="6" fill="var(--surface,#fff)" stroke="var(--text)"></rect>
        <text class="ts" x="468" y="49" text-anchor="middle">5.浓缩结晶</text>
        <rect x="524" y="24" width="92" height="42" rx="6" fill="var(--surface,#fff)" stroke="var(--text)"></rect>
        <text class="ts" x="570" y="49" text-anchor="middle">6.洗涤检净</text>
      </g>
      <g data-s="2">
        <rect id="if-win" x="212" y="106" width="90" height="202" rx="4" fill="url(#if-g-ok)" stroke="var(--ok)" stroke-dasharray="4 3"></rect>
        <line x1="80" y1="308" x2="574" y2="308" stroke="var(--text)" stroke-width="2" marker-end="url(#if-ah-txt)"></line>
        <line x1="80" y1="308" x2="80" y2="96" stroke="var(--text)" stroke-width="2" marker-end="url(#if-ah-txt)"></line>
        <text class="ts" x="46" y="114">lg c</text>
        <text class="ts" x="582" y="312">pH</text>
        <line x1="152" y1="128" x2="212" y2="308" stroke="var(--accent)" stroke-width="2.6"></line>
        <text class="ts" x="148" y="114" text-anchor="end">Fe<tspan dy="-0.35em" font-size="0.72em">3+</tspan><tspan dy="0.35em">(3.2全)</tspan></text>
        <line x1="228" y1="128" x2="302" y2="308" stroke="var(--text)" stroke-width="2.2"></line>
        <text class="ts" x="257" y="96" text-anchor="middle">Al<tspan dy="-0.35em" font-size="0.72em">3+</tspan><tspan dy="0.35em">(4.7全)</tspan></text>
        <line x1="302" y1="128" x2="392" y2="308" stroke="var(--info)" stroke-width="2.4" stroke-dasharray="5 3"></line>
        <text class="ts" x="348" y="96" text-anchor="middle">Cu<tspan dy="-0.35em" font-size="0.72em">2+</tspan><tspan dy="0.35em">(4.7始)</tspan></text>
        <line x1="398" y1="128" x2="504" y2="308" stroke="var(--text-2,#4c463f)" stroke-width="2.2"></line>
        <text class="ts" x="456" y="114" text-anchor="middle">Fe<tspan dy="-0.35em" font-size="0.72em">2+</tspan><tspan dy="0.35em">(6.3始)</tspan></text>
        <line x1="522" y1="128" x2="560" y2="256" stroke="var(--text-2,#4c463f)" stroke-width="1.8"></line>
        <text class="ts" x="526" y="114">Mg<tspan dy="-0.35em" font-size="0.72em">2+</tspan></text>
        <line id="if-cur" x1="{ph_x:.1f}" y1="124" x2="{ph_x:.1f}" y2="316" stroke="var(--accent)" stroke-width="2.8"></line>
      </g>
      <text class="ve-el" id="if-win-svg" x="320" y="366" text-anchor="middle">安全窗口: [3.2, 4.7) 除Fe<tspan dy="-0.35em" font-size="0.72em">3+</tspan></text>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>除 CuSO<sub>4</sub> 中 Fe<sup>2+</sup> 必先氧化为 Fe<sup>3+</sup>，使沉淀完全 pH 降至 3.2，安全窗口 [3.2, 4.7) 才能打开。</figcaption>
  <ol class="ve-cap">
    <li>调 pH 除杂必须选用不引入新杂质的试剂（如 CuO / Cu(OH)<sub>2</sub> / Cu<sub>2</sub>(OH)<sub>2</sub>CO<sub>3</sub>），严禁用 NaOH。</li>
    <li>沉淀完全标准一般取 <i>c</i> &le; 1.0&times;10<sup>&minus;5</sup> mol/L；不氧化 Fe<sup>2+</sup> 时其沉淀时 Cu<sup>2+</sup> 已大量沉淀共沉损失。</li>
    <li>含结晶水晶体用蒸发浓缩、冷却结晶；检验洗净必取最后一次洗涤液检验特征离子。</li>
  </ol>
</figure>
<div class="readout">
  <span class="pill" id="if-out1">窗口: [3.2, 4.7) · 当前 pH=3.6 在安全窗口内 ✓</span>
  <span class="pill" id="if-out2">调 pH 试剂: CuO / CuCO₃ (0 杂离子引入)</span>
</div>"""
    js = (
        "(function(){var phs=document.getElementById('if-ph'),pv=document.getElementById('if-phv'),"
        "oxb=document.getElementById('if-ox'),win=document.getElementById('if-win'),cur=document.getElementById('if-cur'),"
        "kph=document.getElementById('if-k-ph'),kox=document.getElementById('if-k-ox'),kwn=document.getElementById('if-k-win'),"
        "ws=document.getElementById('if-win-svg'),o1=document.getElementById('if-out1'),btn=document.getElementById('if-reset'),"
        "isOx="
        + ("true" if oxidize else "false")
        + ";"
        "function upd(){var p=phs?(+phs.value)/10:3.6;if(pv)pv.textContent=p.toFixed(1);if(kph)kph.textContent=p.toFixed(1);"
        "var px=80+((p-1.0)/8.0)*480;if(cur){cur.setAttribute('x1',px.toFixed(1));cur.setAttribute('x2',px.toFixed(1));}"
        "if(oxb){oxb.textContent=isOx?'已用 H₂O₂ 氧化 Fe²⁺ → Fe³⁺':'未氧化 (保留 Fe²⁺)';"
        "oxb.setAttribute('aria-pressed',isOx?'true':'false');if(isOx)oxb.classList.add('is-on');else oxb.classList.remove('is-on');}"
        "if(kox)kox.textContent=isOx?'Fe²⁺ → Fe³⁺':'保留 Fe²⁺';"
        "if(win)win.style.display=isOx?'inline':'none';"
        "if(!isOx){if(ws)ws.textContent='⚠ 未氧化 Fe²⁺: 除Fe²⁺(pH≥8.3)时 Cu²⁺早已共沉!';"
        "if(kwn)kwn.textContent='窗口消失 (会共沉)';"
        "if(o1)o1.textContent='窗口消失: pH(Cu²⁺始)=4.7 < pH(Fe²⁺全)=8.3, 无法分离!';}"
        "else{var ok=(p >= 3.2 && p < 4.7);"
        "if(ws)ws.textContent=ok?'安全窗口 [3.2, 4.7): Fe³⁺已除尽且Cu²⁺未沉 ✓':'⚠ 当前 pH 超出 [3.2, 4.7) 安全窗口!';"
        "if(kwn)kwn.textContent=ok?'[3.2, 4.7) 合法':'超出安全窗口';"
        "if(o1)o1.textContent='窗口 [3.2, 4.7) · 当前 pH='+p.toFixed(1)+(ok?' 在窗口内 ✓':(p < 3.2?' (Fe³⁺未除尽)':' (Cu²⁺共沉淀损失)'));}}"
        "if(phs)phs.addEventListener('input',upd);"
        "if(oxb)oxb.addEventListener('click',function(){isOx=!isOx;upd();});"
        "if(btn)btn.addEventListener('click',function(){isOx="
        + ("true" if oxidize else "false")
        + ";if(phs)phs.value='"
        + str(int(round(ph * 10)))
        + "';upd();});upd();})();"
    )
    return _doc(
        register="instrument",
        title="无机化工流程六步法与 Ksp 调 pH 窗口仪",
        subtitle="拖动 pH 与切换 Fe²⁺ 预氧化，定量可视化安全除杂窗口 [pH杂完全, pH目开始)",
        body_html=body,
        script_js=js,
    )


def _build_chem_periodic_amphoteric(params: dict[str, Any]) -> str:
    tab = _safe_str(params.get("tab"), "radius_i1")
    if tab not in ("radius_i1", "amphoteric_al"):
        tab = "radius_i1"
    ion = _safe_str(params.get("species"), "Na+")
    if ion not in ("O2-", "F-", "Na+", "Mg2+", "Al3+"):
        ion = "Na+"
    naoh = _safe_float(params.get("naoh", 2.0), 2.0, lo=0.0, hi=5.0)
    seg_tab = _seg_group("pa-tab", "切换周期律半径电离能与两性铝沉淀曲线", [("radius_i1", "微粒半径与I₁"), ("amphoteric_al", "Al³⁺ 两性沉淀")], tab)
    seg_ion = _seg_group("pa-ion", "选择 10 电子等电子微粒", [("O2-", "O²⁻"), ("F-", "F⁻"), ("Na+", "Na⁺"), ("Mg2+", "Mg²⁺"), ("Al3+", "Al³⁺")], ion)
    body = f"""<section class="ctrl-bar">
  <label>专题视图: {seg_tab}</label>
  <label>10e⁻微粒: {seg_ion}</label>
  <label for="pa-naoh">加入 NaOH: <strong id="pa-nv">{naoh:.1f} mol</strong>
    <input class="lk-slider" id="pa-naoh" type="range" min="0" max="50" value="{int(round(naoh * 10))}" aria-label="调整加入氢氧化钠物质的量">
  </label>
  <button type="button" id="pa-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <div class="lk-kpi"><span>10e⁻微粒</span><strong id="pa-k-i">{ion}</strong></div>
  <div class="lk-kpi"><span>加入 NaOH</span><strong id="pa-k-n">{naoh:.1f} mol</strong></div>
  <div class="lk-kpi"><span>Al(OH)₃ 沉淀</span><strong id="pa-k-p">0.67 mol</strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="等电子微粒半径与第一电离能及两性铝图像">
      <title>元素周期律半径/I₁ 反常与两性铝沉淀溶解曲线</title>
      <desc>展示 10e⁻ 等电子微粒“序大径小”与 II A/V A 第一电离能反常，以及 AlCl3 与 NaOH 互滴 3:1 拐点曲线</desc>
      {_defs_4layer("pa")}
      <rect x="0" y="0" width="640" height="400" fill="url(#pa-dots)"></rect>
      <g id="pa-g-rad">
        <circle id="pa-ring" cx="156" cy="186" r="56" fill="url(#pa-g-acc)" stroke="var(--accent)" stroke-width="2.6" filter="url(#pa-glow)"></circle>
        <text class="th lk-halo" id="pa-ion-t" x="156" y="192" text-anchor="middle">Na<tspan dy="-0.35em" font-size="0.72em">+</tspan><tspan dy="0.35em"> (Z=11)</tspan></text>
        <text class="ts lk-halo" x="156" y="316" text-anchor="middle">10e<tspan dy="-0.35em" font-size="0.72em">-</tspan><tspan dy="0.35em">半径序: O</tspan><tspan dy="-0.35em" font-size="0.72em">2-</tspan><tspan dy="0.35em">至Al</tspan><tspan dy="-0.35em" font-size="0.72em">3+</tspan><tspan dy="0.35em"> 递减</tspan></text>
        <line x1="316" y1="278" x2="594" y2="278" stroke="var(--text)" stroke-width="2" marker-end="url(#pa-ah-txt)"></line>
        <line x1="316" y1="278" x2="316" y2="66" stroke="var(--text)" stroke-width="2" marker-end="url(#pa-ah-txt)"></line>
        <polyline points="334,248 368,200 402,214 436,168 470,124 504,142 538,98 572,72" fill="none" stroke="var(--accent)" stroke-width="2.8"></polyline>
        <text class="ve-el lk-halo" x="368" y="184" text-anchor="middle">Be&gt;B</text>
        <text class="ve-el lk-halo" x="470" y="108" text-anchor="middle">N&gt;O</text>
        <text class="th lk-halo" x="456" y="316" text-anchor="middle">第二周期 I<tspan dy="0.25em" font-size="0.72em">1</tspan><tspan dy="-0.25em"> 驼峰反常 (IIA/VA)</tspan></text>
      </g>
      <g id="pa-g-al" style="display:none">
        <line x1="80" y1="296" x2="574" y2="296" stroke="var(--text)" stroke-width="2" marker-end="url(#pa-ah-txt)"></line>
        <line x1="80" y1="296" x2="80" y2="56" stroke="var(--text)" stroke-width="2" marker-end="url(#pa-ah-txt)"></line>
        <text class="ts" x="42" y="68">n(沉)</text>
        <text class="ts" x="580" y="300">n</text>
        <polygon points="80,296 368,100 464,296" fill="url(#pa-g-acc)"></polygon>
        <polyline points="80,296 368,100 464,296" fill="none" stroke="var(--accent)" stroke-width="3"></polyline>
        <polyline points="80,296 368,296 464,100 546,100" fill="none" stroke="var(--info)" stroke-width="2.4" stroke-dasharray="6 4"></polyline>
        <text class="ve-el lk-halo" x="210" y="76" text-anchor="middle">NaOH→AlCl<tspan dy="0.25em" font-size="0.72em">3</tspan><tspan dy="-0.25em"> (3:1)</tspan></text>
        <text class="ts lk-halo" x="490" y="76" text-anchor="middle">AlCl<tspan dy="0.25em" font-size="0.72em">3</tspan><tspan dy="-0.25em">→NaOH (无→有)</tspan></text>
        <line id="pa-cur" x1="272" y1="92" x2="272" y2="304" stroke="var(--accent)" stroke-width="2.4" stroke-dasharray="4 3"></line>
        <text class="th lk-halo" id="pa-al-svg" x="320" y="358" text-anchor="middle">Al<tspan dy="-0.35em" font-size="0.72em">3+</tspan><tspan dy="0.35em"> + 2.0 mol OH</tspan><tspan dy="-0.35em" font-size="0.72em">-</tspan><tspan dy="0.35em"> → 沉淀中</tspan></text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>半径“三看”：电子层数→核电荷数（等电子<strong>序大径小</strong>）→同核比电子数；Al(OH)<sub>3</sub> 溶于强碱成 [Al(OH)<sub>4</sub>]<sup>&minus;</sup>。</figcaption>
  <ol class="ve-cap">
    <li>第一电离能 <i>I</i><sub>1</sub> 反常：全满 ns<sup>2</sup>（Be/Mg）与半满 np<sup>3</sup>（N/P）分别大于相邻第 IIIA/VIA 族元素。</li>
    <li>向 1 mol AlCl<sub>3</sub> 滴加 NaOH：0&ndash;3 mol 生成沉淀，3&ndash;4 mol 沉淀溶解（耗量比 3:1）。</li>
    <li>反滴（向 NaOH 滴加 AlCl<sub>3</sub>）：先生成 [Al(OH)<sub>4</sub>]<sup>&minus;</sup> 无沉淀，后产生沉淀（耗 Al<sup>3+</sup> 比 3:1）。</li>
  </ol>
</figure>
<div class="readout">
  <span class="pill" id="pa-out1">等电子微粒 Na⁺ (Z=11): 半径居中 (小于 F⁻/O²⁻, 大于 Mg²⁺/Al³⁺)</span>
  <span class="pill" id="pa-out2">Al³⁺ 沉淀量: 0.67 mol Al(OH)₃</span>
</div>"""
    js = (
        "(function(){var tb=document.getElementById('pa-tab'),io=document.getElementById('pa-ion'),"
        "na=document.getElementById('pa-naoh'),nv=document.getElementById('pa-nv'),"
        "gr=document.getElementById('pa-g-rad'),ga=document.getElementById('pa-g-al'),"
        "rg=document.getElementById('pa-ring'),it=document.getElementById('pa-ion-t'),"
        "ki=document.getElementById('pa-k-i'),kn=document.getElementById('pa-k-n'),kp=document.getElementById('pa-k-p'),"
        "cur=document.getElementById('pa-cur'),asg=document.getElementById('pa-al-svg'),"
        "o1=document.getElementById('pa-out1'),o2=document.getElementById('pa-out2'),btn=document.getElementById('pa-reset'),tv="
        + _js_str(tab)
        + ",iv="
        + _js_str(ion)
        + ";"
        "var rmap={'O2-':[78,'O²⁻ (Z=8, 半径最大)'],'F-':[68,'F⁻ (Z=9)'],'Na+':[56,'Na⁺ (Z=11)'],"
        "'Mg2+':[46,'Mg²⁺ (Z=12)'],'Al3+':[36,'Al³⁺ (Z=13, 半径最小)']};"
        "function sync(){if(tb)tb.querySelectorAll('button').forEach(function(b){b.setAttribute('aria-pressed',b.getAttribute('data-val')===tv?'true':'false');});"
        "if(io)io.querySelectorAll('button').forEach(function(b){b.setAttribute('aria-pressed',b.getAttribute('data-val')===iv?'true':'false');});}"
        "function upd(){var x=na?(+na.value)/10:2.0;"
        "if(nv)nv.textContent=x.toFixed(1)+' mol';if(ki)ki.textContent=iv;if(kn)kn.textContent=x.toFixed(1)+' mol';"
        "if(gr)gr.style.display=tv==='radius_i1'?'inline':'none';if(ga)ga.style.display=tv==='amphoteric_al'?'inline':'none';"
        "var rd=rmap[iv]||rmap['Na+'];if(rg)rg.setAttribute('r',String(rd[0]));if(it)it.textContent=rd[1].split(',')[0];"
        "var px=80+(x/5.0)*480;if(cur){cur.setAttribute('x1',px.toFixed(1));cur.setAttribute('x2',px.toFixed(1));}"
        "var ppt=x<=3.0?(x/3.0):(x<4.0?(4.0-x):0.0);"
        "var phase=x<=3.0?'生成 Al(OH)₃ 沉淀中':(x<4.0?'沉淀溶解为 [Al(OH)₄]⁻ 中':'已完全溶解清亮');"
        "if(kp)kp.textContent=ppt.toFixed(2)+' mol';"
        "if(asg)asg.textContent='1 mol Al³⁺ + '+x.toFixed(1)+' mol OH⁻: '+phase;"
        "if(o1)o1.textContent='10e⁻微粒 '+rd[1]+' · 核电荷数越大半径越小';"
        "if(o2)o2.textContent='Al³⁺ 沉淀量: '+ppt.toFixed(2)+' mol ('+phase+')';}"
        "if(tb)tb.addEventListener('click',function(e){var b=e.target.closest('button');if(!b)return;tv=b.getAttribute('data-val')||'radius_i1';sync();upd();});"
        "if(io)io.addEventListener('click',function(e){var b=e.target.closest('button');if(!b)return;iv=b.getAttribute('data-val')||'Na+';sync();upd();});"
        "if(na)na.addEventListener('input',upd);"
        "if(btn)btn.addEventListener('click',function(){tv="
        + _js_str(tab)
        + ";iv="
        + _js_str(ion)
        + ";if(na)na.value='"
        + str(int(round(naoh * 10)))
        + "';sync();upd();});sync();upd();})();"
    )
    return _doc(
        register="instrument",
        title="元素周期律微粒半径与两性铝沉淀曲线仪",
        subtitle="可视化 10e⁻ 等电子“序大径小”、I₁ 驼峰反常及 Al³⁺/NaOH 互滴拐点曲线",
        body_html=body,
        script_js=js,
    )


def _build_chem_organic_func_isomer(params: dict[str, Any]) -> str:
    mode = _safe_str(params.get("mode"), "func_stoich")
    if mode not in ("func_stoich", "isomer_nmr", "retrosynth"):
        mode = "func_stoich"
    preset = _safe_str(params.get("preset"), "phenol_ester")
    if preset not in ("phenol_ester", "lipid", "aspirin", "cinnamaldehyde"):
        preset = "phenol_ester"
    seg_mode = _seg_group(
        "or-mode",
        "切换有机官能团计量、同分异构与逆合成视图",
        [("func_stoich", "官能团计量"), ("isomer_nmr", "等效氢异构"), ("retrosynth", "保护逆合成")],
        mode,
    )
    seg_preset = _seg_group(
        "or-preset",
        "选择有机代表分子",
        [("phenol_ester", "苯酚乙酸酯"), ("lipid", "油脂三酯"), ("aspirin", "阿司匹林"), ("cinnamaldehyde", "肉桂醛")],
        preset,
    )
    body = f"""<section class="ctrl-bar">
  {seg_mode}
  {seg_preset}
  <button type="button" id="or-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar">
  <span class="lk-kpi" id="or-out1">苯酚乙酸酯 (C₈H₈O₂, Ω=5): 耗 NaOH 2 mol · 耗 H₂ 3 mol</span>
  <span class="lk-kpi" id="or-out2">技巧: 醇酯 1 eq vs 酚酯 2 eq vs 油脂 3 eq</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="有机官能团计量同分异构与逆合成图谱">
      <title>有机键线式分子结构、反应位点与同分异构引擎</title>
      <desc>键线式分子结构高亮酚羟基/酯键/双键反应位点、等效氢对称轴与 NaOH/H2/Br2 计量徽章</desc>
      {_defs_4layer("cofi")}
      <rect width="640" height="400" rx="10" fill="var(--surface)" stroke="var(--border)"/>
      <rect width="640" height="400" rx="10" fill="url(#cofi-dots)"/>
      <g id="or-struct" data-s="1"></g>
      <g data-s="2">
        <rect x="360" y="34" width="252" height="296" rx="8" fill="var(--bg)" fill-opacity="0.58" stroke="var(--border-bright)" stroke-width="1.5"/>
        <text class="th lk-halo" id="or-box2-t" x="486" y="70" text-anchor="middle">官能团计量规则</text>
        <text class="ts lk-halo" id="or-box2-l1" x="486" y="128" text-anchor="middle">酚酯水解生成酚羟基+羧酸</text>
        <text class="ts lk-halo" id="or-box2-l2" x="486" y="176" text-anchor="middle">两者均中和 NaOH → 共 2 eq</text>
        <text class="ve-el lk-halo" id="or-box2-l3" x="486" y="232" text-anchor="middle">1 mol HCHO → 4 mol Ag</text>
        <rect x="386" y="264" width="200" height="42" rx="6" fill="url(#cofi-g-acc)" stroke="var(--accent)" stroke-width="1.3"/>
        <text class="ts lk-halo" id="or-stoich-badge" x="486" y="290" text-anchor="middle">NaOH:2 | H<tspan dy="0.25em" font-size="0.72em">2</tspan><tspan dy="-0.25em">:3 | Br</tspan><tspan dy="0.25em" font-size="0.72em">2</tspan><tspan dy="-0.25em">:0</tspan></text>
      </g>
      <text class="th lk-halo" id="or-foot" x="320" y="372" text-anchor="middle">严守碳四价 · 酚酯 2 eq · 油脂 3 eq</text>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>醛基与碳碳双键共存时，先用银氨/新制 Cu(OH)<sub>2</sub> 检醛，<strong>酸化后再用溴水检双键</strong>；卤代烃守“水取醇消”。</figcaption>
  <ol class="ve-cap">
    <li>1 mol 官能团耗 NaOH：酚羟基(1)、羧基(1)、醇酯(1)、<strong>酚酯(2)</strong>、<strong>油脂(3)</strong>。</li>
    <li>限定异构计数：“定一移二”法先固定主链/苯环首取代基，再依据对称等效氢数移位第二个取代基。</li>
    <li>逆合成保护：氧化侧链甲基或醛基前，先将酚羟基成醚/成酯保护、氨基酰化保护，氧化后再水解脱保护。</li>
  </ol>
</figure>"""
    js = (
        "(function(){var md=document.getElementById('or-mode'),pr=document.getElementById('or-preset'),"
        "st=document.getElementById('or-struct'),sb=document.getElementById('or-stoich-badge'),"
        "b2t=document.getElementById('or-box2-t'),b21=document.getElementById('or-box2-l1'),b22=document.getElementById('or-box2-l2'),b23=document.getElementById('or-box2-l3'),"
        "ft=document.getElementById('or-foot'),o1=document.getElementById('or-out1'),o2=document.getElementById('or-out2'),btn=document.getElementById('or-reset'),"
        "mv='" + mode + "',pv='" + preset + "';"
        "var NS=(document.querySelector('svg')||{}).namespaceURI||'';"
        "function mk(t,at){var e=document.createElementNS(NS,t);for(var k in at)e.setAttribute(k,String(at[k]));return e;}"
        "function addT(x,y,txt,cls){var t=mk('text',{x:x,y:y,'text-anchor':'middle','class':cls||'ts lk-halo'});t.textContent=txt;st.appendChild(t);}"
        "var pmap={phenol_ester:['苯酚乙酸酯 (Ω=5)','耗 NaOH: 2 mol (酚酯!)','耗 H₂: 3 mol | Br₂: 0','酚酯水解生酚羟基+羧酸','二者均耗碱 → 2 mol NaOH','NaOH:2 | H₂:3 | Br₂:0','单取代苯环等效氢 2:2:1 (+CH₃ 3)','酚-OH成酯保护 → 氧化后水解'],"
        "lipid:['油酸甘油酯 (3双键+3酯基)','耗 NaOH: 3 mol (油脂!)','耗 H₂: 3 mol | Br₂: 3 mol','三酯基皂化均耗碱','不饱和双键加成 H₂/Br₂','NaOH:3 | H₂:3 | Br₂:3','甘油三酯对称链等效氢分组','三酯皂化得高级脂肪酸盐+甘油'],"
        "aspirin:['阿司匹林 (1羧基+1酚酯)','耗 NaOH: 3 mol (1+2)','耗 H₂: 3 mol (苯环)','游离-COOH耗1 + 酚酯耗2','共耗 3 mol NaOH (勿算成2!)','NaOH:3 | H₂:3 | Br₂:0','邻二取代苯环 4组(1:1:1:1)+2组','水杨酸乙酰化保护酚羟基'],"
        "cinnamaldehyde:['肉桂醛 (苯环+C=C+CHO)','耗 NaOH: 0 mol','耗 H₂: 5 mol (3+1+1)','先银氨/新制Cu(OH)₂检醛','酸化后再加溴水检 C=C','NaOH:0 | H₂:5 | Br₂:1','单取代苯环(2:2:1)+烯氢+醛基','先银氨检-CHO再酸化溴水检C=C']};"
        "function drawBenzene(cx,cy,r){var pts=[];for(var k=0;k<6;k++){var ang=k*Math.PI/3-Math.PI/6;pts.push((cx+r*Math.cos(ang)).toFixed(1)+','+(cy+r*Math.sin(ang)).toFixed(1));}"
        "st.appendChild(mk('polygon',{points:pts.join(' '),fill:'none',stroke:'var(--text)','stroke-width':'2.2'}));"
        "st.appendChild(mk('circle',{cx:cx,cy:cy,r:r*0.56,fill:'none',stroke:'var(--border-bright)','stroke-dasharray':'4 3','stroke-width':'1.6'}));}"
        "function drawStruct(d){if(!st)return;while(st.firstChild)st.removeChild(st.firstChild);"
        "st.appendChild(mk('rect',{x:28,y:34,width:312,height:296,rx:8,fill:'var(--bg)','fill-opacity':'0.52',stroke:'var(--accent)','stroke-width':'1.6'}));"
        "if(mv==='func_stoich'){if(pv==='lipid'){st.appendChild(mk('line',{x1:68,y1:108,x2:68,y2:232,stroke:'var(--text)','stroke-width':'2.6'}));"
        "addT(48,112,'CH₂','ts');addT(48,174,'CH','ts');addT(48,236,'CH₂','ts');"
        "for(var i=0;i<3;i++){var yy=108+i*62;"
        "st.appendChild(mk('polyline',{points:'68,'+yy+' 108,'+yy+' 125,'+yy,fill:'none',stroke:'var(--text)','stroke-width':'2.2'}));"
        "st.appendChild(mk('line',{x1:136,y1:yy-12,x2:136,y2:yy-25,stroke:'var(--accent)','stroke-width':'1.8'}));"
        "st.appendChild(mk('line',{x1:140,y1:yy-12,x2:140,y2:yy-25,stroke:'var(--accent)','stroke-width':'1.8'}));addT(138,yy-29,'O','ts');"
        "st.appendChild(mk('circle',{cx:138,cy:yy,r:12,fill:'url(#cofi-g-acc)',stroke:'var(--accent)','stroke-width':'1.6'}));addT(138,yy+4,'酯','ts');addT(94,yy+15,'O','ts');"
        "st.appendChild(mk('line',{x1:152,y1:yy-4,x2:234,y2:yy-4,stroke:'var(--info)','stroke-width':'2.2'}));"
        "st.appendChild(mk('line',{x1:152,y1:yy+4,x2:234,y2:yy+4,stroke:'var(--info)','stroke-width':'2.2'}));"
        "st.appendChild(mk('polyline',{points:'234,'+yy+' 268,'+(yy-12)+' 302,'+yy,fill:'none',stroke:'var(--text)','stroke-width':'2'}));}"
        "addT(184,306,d[1],'ve-el lk-halo');}"
        "else{drawBenzene(114,174,46);"
        "var bx=154,by=151;"
        "if(pv==='cinnamaldehyde'){st.appendChild(mk('polyline',{points:bx+','+by+' 196,'+(by-18)+' 238,'+by+' 268,'+(by-11),fill:'none',stroke:'var(--text)','stroke-width':'2.2'}));"
        "st.appendChild(mk('line',{x1:196,y1:by-12,x2:238,y2:by+6,stroke:'var(--info)','stroke-width':'2.2'}));"
        "st.appendChild(mk('circle',{cx:217,cy:by-8,r:16,fill:'url(#cofi-g-info)',stroke:'var(--info)','stroke-width':'1.4'}));addT(217,by-26,'C=C (加成)','ts');"
        "st.appendChild(mk('circle',{cx:286,cy:by-18,r:18,fill:'url(#cofi-g-acc)',stroke:'var(--accent)','stroke-width':'1.8'}));addT(286,by-14,'CHO','ts');}"
        "else{st.appendChild(mk('line',{x1:bx,y1:by,x2:177,y2:by-11,stroke:'var(--accent)','stroke-width':'2.3'}));"
        "st.appendChild(mk('polyline',{points:'207,'+(by-11)+' 234,'+by+' 272,'+(by-14),fill:'none',stroke:'var(--accent)','stroke-width':'2.3'}));"
        "st.appendChild(mk('line',{x1:232,y1:by,x2:232,y2:by-26,stroke:'var(--accent)','stroke-width':'2'}));"
        "st.appendChild(mk('line',{x1:237,y1:by,x2:237,y2:by-26,stroke:'var(--accent)','stroke-width':'2'}));addT(234,by-32,'O','ts');"
        "st.appendChild(mk('circle',{cx:192,cy:by-18,r:16,fill:'url(#cofi-g-acc)',stroke:'var(--accent)','stroke-width':'1.8'}));addT(192,by-14,'酚O','ts');"
        "addT(292,by-14,'CH₃','ts');"
        "if(pv==='aspirin'){st.appendChild(mk('line',{x1:154,y1:197,x2:212,y2:226,stroke:'var(--info)','stroke-width':'2.4'}));"
        "st.appendChild(mk('circle',{cx:230,cy:232,r:20,fill:'url(#cofi-g-info)',stroke:'var(--info)','stroke-width':'1.8'}));addT(230,236,'COOH','ts');}}"
        "addT(184,306,d[1],'ve-el lk-halo');}}"
        "else if(mv==='isomer_nmr'){drawBenzene(165,172,56);"
        "st.appendChild(mk('line',{x1:165,y1:108,x2:165,y2:236,stroke:'var(--accent)','stroke-width':'1.6','stroke-dasharray':'5 3'}));"
        "st.appendChild(mk('circle',{cx:165,cy:116,r:8,fill:'var(--accent)'}));addT(165,98,'取代基①','ts');"
        "if(pv==='aspirin'){st.appendChild(mk('circle',{cx:213,cy:144,r:8,fill:'var(--info)'}));var txA=mk('text',{x:226,y:148,'text-anchor':'start','class':'ts lk-halo'});txA.textContent='邻位②(无对称)';st.appendChild(txA);}"
        "else{[[213,144,'邻(2H)'],[213,200,'间(2H)'],[165,228,'对(1H)']].forEach(function(p,idx){st.appendChild(mk('circle',{cx:p[0],cy:p[1],r:7,fill:'var(--info)'}));var txI=mk('text',{x:idx===2?p[0]:p[0]+14,y:idx===2?p[1]+24:p[1]+4,'text-anchor':idx===2?'middle':'start','class':'ts lk-halo'});txI.textContent=p[2];st.appendChild(txI);});}"
        "addT(184,306,d[6],'ve-el lk-halo');}"
        "else{st.appendChild(mk('rect',{x:48,y:146,width:84,height:48,rx:8,fill:'url(#cofi-g-info)',stroke:'var(--info)','stroke-width':'1.8'}));"
        "st.appendChild(mk('line',{x1:134,y1:170,x2:192,y2:170,stroke:'var(--accent)','stroke-width':'2.4','marker-end':'url(#cofi-ah-acc)'}));"
        "st.appendChild(mk('rect',{x:198,y:146,width:124,height:48,rx:8,fill:'url(#cofi-g-acc)',stroke:'var(--accent)','stroke-width':'1.8'}));"
        "addT(90,175,d[0].split(' ')[0],'ts');addT(260,175,pv==='cinnamaldehyde'?'先检CHO再C=C':'保护/脱保护','ts');addT(184,306,d[7],'ve-el lk-halo');}}"
        "function upd(){var d=pmap[pv]||pmap.phenol_ester;drawStruct(d);"
        "if(sb)sb.textContent=d[5];"
        "if(mv==='func_stoich'){if(b2t)b2t.textContent='官能团计量规则';if(b21)b21.textContent=d[3];if(b22)b22.textContent=d[4];if(b23)b23.textContent='1 mol HCHO → 4 mol Ag';"
        "if(ft)ft.textContent='严守碳四价 · 酚酯 2 eq · 油脂 3 eq';if(o1)o1.textContent=d[0]+': '+d[1]+' · '+d[2];if(o2)o2.textContent='规律: 醇酯 1 eq | 酚酯 2 eq | 油脂 3 eq';}"
        "else if(mv==='isomer_nmr'){if(b2t)b2t.textContent='等效氢与 ¹H-NMR 面积比';if(b21)b21.textContent=d[6];if(b22)b22.textContent='单取代苯环峰面积比 = 2 : 2 : 1';if(b23)b23.textContent='二取代3种; 三取代相同两基6/不同10';"
        "if(ft)ft.textContent='单取代苯环等效氢 2:2:1 · 定一移二';if(o1)o1.textContent=d[0]+' · '+d[6];if(o2)o2.textContent='波谱: MS定M, IR定官能团, ¹H-NMR定氢比';}"
        "else{if(b2t)b2t.textContent='敏感基团保护与脱保护';if(b21)b21.textContent=d[7];if(b22)b22.textContent='氧化后水解恢复酚OH/氨基';if(b23)b23.textContent='糖水解液必先加NaOH碱化再银镜';"
        "if(ft)ft.textContent='水取醇消 · 保护敏感基 · 酸化再检';if(o1)o1.textContent=d[0]+' · '+d[7];if(o2)o2.textContent='口诀: 水取代(得醇) · 醇消去(得烯)';}}"
        "function wireSeg(seg,setter){if(!seg)return;var btns=seg.querySelectorAll('button');for(var i=0;i<btns.length;i++){(function(bt){bt.addEventListener('click',function(){setter(bt.getAttribute('data-val')||bt.value);for(var j=0;j<btns.length;j++){btns[j].setAttribute('aria-pressed',btns[j]===bt?'true':'false');}upd();});})(btns[i]);}}"
        "wireSeg(md,function(v){mv=v;});wireSeg(pr,function(v){pv=v;});"
        "if(btn)btn.addEventListener('click',function(){mv='" + mode + "';pv='" + preset + "';"
        "var pairs=[[md,mv],[pr,pv]];for(var k=0;k<pairs.length;k++){var g=pairs[k][0],val=pairs[k][1];if(g){var bs=g.querySelectorAll('button');for(var j=0;j<bs.length;j++)bs[j].setAttribute('aria-pressed',bs[j].getAttribute('data-val')===val?'true':'false');}}upd();});upd();})();"
    )
    return _doc(
        register="blueprint",
        title="有机官能团计量、限定异构与逆合成步进器",
        subtitle="切换官能团计量、苯环定一移二与水取醇消保护基逆合成路线",
        body_html=body,
        script_js=js,
    )
