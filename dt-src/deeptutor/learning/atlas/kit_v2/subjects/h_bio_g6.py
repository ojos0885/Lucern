"""High School Biology Batch G6 Kit v2 interactive template builders (2 templates).

Pure headless module: imports only stdlib and ``..shell`` craft helpers.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from ..shell import (
    _JS_SEG_HELPER,
    _defs_4layer_extra,
    _doc,
    _js_str,
    _parse_flag,
    _safe_float,
    _safe_int,
    _safe_str,
    _seg_group,
    _slider,
)

H_BIO_G6_TEMPLATE_IDS: tuple[str, ...] = (
    "bio_membrane_transport_enzyme_v1",
    "bio_population_ecosystem_flow_v1",
)


def _build_bio_membrane_transport_enzyme(params: dict[str, Any]) -> str:
    mode = _safe_str(params.get("mode"), "transport")
    if mode not in ("transport", "enzyme_curve", "inhibition"):
        mode = "transport"
    conc = _safe_int(params.get("conc"), 50, lo=10, hi=100)
    temp_c = _safe_int(params.get("temp_c"), 37, lo=0, hi=80)
    ph = _safe_float(params.get("ph"), 7.0, 1.0, 11.0)
    atp_on = _parse_flag(params.get("atp_on"), True)

    seg_mode = _seg_group(
        "bte-mode",
        "选择生物膜跨膜运输或酶动力学模式",
        [
            ("transport", "跨膜运输速率"),
            ("enzyme_curve", "酶活性温度/pH"),
            ("inhibition", "酶抑制剂竞争"),
        ],
        mode,
    )
    seg_atp = _seg_group(
        "bte-atp",
        "切换呼吸供能 ATP 状态",
        [("true", "ATP 供能正常"), ("false", "抑制呼吸/无ATP")],
        "true" if atp_on else "false",
    )
    body = f"""<section class="ctrl-bar">
  {seg_mode}
  {seg_atp}
  {_slider("bte-conc", "底物/膜外浓度", "bte-cv", f"{conc}", 10, 100, conc, "调节底物或膜外溶质浓度")}
  {_slider("bte-temp", "温度 T", "bte-tv", f"{temp_c} ℃", 0, 80, temp_c, "调节反应温度")}
  {_slider("bte-ph", "酸碱度 pH", "bte-pv", f"{ph:.1f}", 1.0, 11.0, ph, "调节溶液 pH", step=0.5)}
  <button type="button" id="bte-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <span class="lk-kpi" id="bte-k1">自由/协助/主动: 2.5 / 3.8 / 4.2</span>
  <span class="lk-kpi" id="bte-k2">酶空间结构: 最适高活性</span>
  <span class="lk-kpi" id="bte-k3">动力学特征: 载体饱和受限于数量</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="磷脂双分子层跨膜运输速率与酶活性温度pH及抑制剂曲线">
      <title>生物膜跨膜运输与酶动力学曲线仪</title>
      <desc>同步展示自由扩散、协助扩散与主动运输饱和差异，以及低温可逆抑制、高温/极端pH变性失活和竞争非竞争抑制曲线</desc>
      {_defs_4layer_extra("bte", 640, 400, '<clipPath id="bte-clip"><rect x="30" y="34" width="580" height="328" rx="6"/></clipPath>')}
      <g clip-path="url(#bte-clip)">
        <rect x="44" y="58" width="234" height="252" rx="8" fill="var(--bg)" fill-opacity="0.72" stroke="var(--border-bright)" stroke-width="1.2"/>
        <rect x="296" y="58" width="300" height="252" rx="8" fill="var(--bg)" fill-opacity="0.72" stroke="var(--border-bright)" stroke-width="1.2"/>
        <g id="bte-g-mem" data-s="1">
          <rect x="64" y="156" width="194" height="56" rx="6" fill="url(#bte-wash-i)" stroke="var(--info)" stroke-width="1.4"/>
          <rect x="114" y="144" width="28" height="80" rx="6" fill="url(#bte-wash-o)" stroke="var(--ok)" stroke-width="1.8"/>
          <rect id="bte-pump" x="190" y="144" width="32" height="80" rx="6" fill="url(#bte-wash-a)" stroke="var(--accent)" stroke-width="2"/>
          <circle id="bte-sol1" cx="84" cy="116" r="7" fill="var(--info)"/>
          <circle id="bte-sol2" cx="128" cy="116" r="7" fill="var(--ok)"/>
          <circle id="bte-sol3" cx="206" cy="248" r="7" fill="var(--accent)"/>
          <line x1="84" y1="126" x2="84" y2="246" stroke="var(--info)" stroke-width="1.8" marker-end="url(#bte-ah-i)"/>
          <line x1="128" y1="126" x2="128" y2="246" stroke="var(--ok)" stroke-width="1.8" marker-end="url(#bte-ah-o)"/>
          <line id="bte-atp-arr" x1="206" y1="238" x2="206" y2="118" stroke="var(--accent)" stroke-width="2.2" marker-end="url(#bte-ah-a)"/>
        </g>
        <g id="bte-g-plot" data-s="2">
          <line x1="330" y1="276" x2="574" y2="276" stroke="var(--border-bright)" stroke-width="1.5" marker-end="url(#bte-ah-t)"/>
          <line x1="330" y1="276" x2="330" y2="86" stroke="var(--border-bright)" stroke-width="1.5" marker-end="url(#bte-ah-t)"/>
          <path id="bte-c1" d="" fill="none" stroke="var(--info)" stroke-width="2.3"/>
          <path id="bte-c2" d="" fill="none" stroke="var(--ok)" stroke-width="2.4"/>
          <path id="bte-c3" d="" fill="none" stroke="var(--accent)" stroke-width="2.5" stroke-dasharray="6 3"/>
          <circle id="bte-dot" cx="440" cy="170" r="5.5" fill="var(--accent)" stroke="var(--surface)" stroke-width="1.6"/>
        </g>
      </g>
      <text class="th lk-halo" id="bte-tit" x="320" y="42" text-anchor="middle">跨膜运输与酶促动力学仪</text>
      <text class="ts lk-halo" id="bte-l-lbl" x="161" y="294" text-anchor="middle">磷脂双分子层与载体蛋白</text>
      <text class="ts lk-halo" id="bte-r-lbl" x="452" y="294" text-anchor="middle">速率曲线 (虚线: 主动/抑制)</text>
      <text class="ve-el lk-halo" id="bte-foot" x="320" y="366" text-anchor="middle">载体饱和平台 | 缺ATP阻断主动</text>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>协助扩散与主动运输受<strong>载体数量饱和</strong>限制；低温仅可逆降低酶活性，<strong>高温/过酸/过碱</strong>破坏空间结构导致不可逆失活。</figcaption>
  <ol class="ve-cap">
    <li>自由扩散呈直线上升；协助扩散呈饱和曲线但不耗能；主动运输可逆浓度梯度且依赖 ATP，无氧或呼吸抑制时降为零。</li>
    <li>胃蛋白酶最适 pH 约为 1.8，淀粉酶约为 7.0，胰蛋白酶约为 8.5；高温变性后降温活性无法恢复。</li>
    <li>竞争性抑制剂增大表观 <i>K</i><sub>m</sub> 但不改变 <i>V</i><sub>max</sub>（高底物可解除）；非竞争性抑制剂降低 <i>V</i><sub>max</sub> 且无法靠加底物解除。</li>
  </ol>
</figure>"""

    js = (
        "(function(){"
        + _JS_SEG_HELPER
        + "var sc=document.getElementById('bte-conc'),st=document.getElementById('bte-temp'),sp=document.getElementById('bte-ph'),"
        + "cv=document.getElementById('bte-cv'),tv=document.getElementById('bte-tv'),pv=document.getElementById('bte-pv'),"
        + "k1=document.getElementById('bte-k1'),k2=document.getElementById('bte-k2'),k3=document.getElementById('bte-k3'),"
        + "c1=document.getElementById('bte-c1'),c2=document.getElementById('bte-c2'),c3=document.getElementById('bte-c3'),"
        + "dot=document.getElementById('bte-dot'),atpArr=document.getElementById('bte-atp-arr'),pump=document.getElementById('bte-pump'),"
        + "tit=document.getElementById('bte-tit'),ll=document.getElementById('bte-l-lbl'),rl=document.getElementById('bte-r-lbl'),"
        + "ft=document.getElementById('bte-foot'),rst=document.getElementById('bte-reset');"
        + "function px(u){return 348+u*172;}function py(v){return 274-Math.max(0,Math.min(1,v))*172;}"
        + "function upd(){var md=_gs('bte-mode','transport'),atp=_gs('bte-atp','true')==='true';"
        + "var cc=sc?+sc.value:50,tp=st?+st.value:37,phv=sp?+sp.value:7.0;"
        + "if(cv)cv.textContent=String(cc);if(tv)tv.textContent=tp+' ℃';if(pv)pv.textContent=phv.toFixed(1);"
        + "var tempF=tp>55?Math.max(0,1-(tp-55)/22):Math.exp(-Math.pow((tp-37)/18,2));"
        + "var phF=Math.exp(-Math.pow((phv-7.0)/2.1,2));"
        + "var actF=tempF*phF;"
        + "if(atpArr)atpArr.style.display=atp?'inline':'none';"
        + "if(pump)pump.setAttribute('stroke',atp?'var(--accent)':'var(--risk)');"
        + "var p1=[],p2=[],p3=[],dx=0,dy=0;"
        + "if(md==='transport'){var u0=cc/100;"
        + "for(var i=0;i<=40;i++){var u=i/40,vFree=0.75*u,vFac=0.82*u/(0.22+u),vAct=atp?(0.96*u/(0.18+u)):0;"
        + "p1.push((i===0?'M':'L')+px(u).toFixed(1)+' '+py(vFree).toFixed(1));"
        + "p2.push((i===0?'M':'L')+px(u).toFixed(1)+' '+py(vFac).toFixed(1));"
        + "p3.push((i===0?'M':'L')+px(u).toFixed(1)+' '+py(vAct).toFixed(1));}"
        + "dx=px(u0);dy=py(atp?(0.96*u0/(0.18+u0)):(0.82*u0/(0.22+u0)));"
        + "var rFree=(0.75*u0*5).toFixed(2),rFac=(0.82*u0/(0.22+u0)*5).toFixed(2),rAct=(atp?(0.96*u0/(0.18+u0)*5):0).toFixed(2);"
        + "if(tit)tit.textContent='跨膜运输速率: 自由 vs 协助 vs 主动';"
        + "if(ll)ll.textContent=atp?'主动泵消耗 ATP 逆梯度运输':'缺ATP: 主动运输停滞 (协助不受影响)';"
        + "if(rl)rl.textContent='蓝:自由 | 绿:协助 | 橙虚:主动';"
        + "if(ft)ft.textContent='浓度='+cc+' | ATP='+(atp?'有':'无')+' → 主动速率='+rAct;"
        + "if(k1)k1.textContent='自由/协助/主动: '+rFree+' / '+rFac+' / '+rAct;"
        + "if(k2)k2.textContent='ATP 供给: '+(atp?'正常供能':'受阻(主动归零)');"
        + "if(k3)k3.textContent='饱和限制: 载体蛋白数量有限';"
        + "}else if(md==='enzyme_curve'){var uT=tp/80;"
        + "for(var i=0;i<=40;i++){var u=i/40,tc=u*80,tf=tc>55?Math.max(0,1-(tc-55)/22):Math.exp(-Math.pow((tc-37)/18,2));"
        + "var phx=1+u*10,pfPep=Math.exp(-Math.pow((phx-1.8)/1.4,2)),pfAmy=Math.exp(-Math.pow((phx-7.0)/1.8,2));"
        + "p1.push((i===0?'M':'L')+px(u).toFixed(1)+' '+py(tf*phF).toFixed(1));"
        + "p2.push((i===0?'M':'L')+px(u).toFixed(1)+' '+py(pfAmy).toFixed(1));"
        + "p3.push((i===0?'M':'L')+px(u).toFixed(1)+' '+py(pfPep).toFixed(1));}"
        + "dx=px(uT);dy=py(actF);"
        + "var stMsg=tp>55?'高温不可逆变性失活':(tp<15?'低温可逆抑制(结构完整)':(Math.abs(phv-7)>3?'极端pH变性':'最适高活性区'));"
        + "if(tit)tit.textContent='酶活性受温度与 pH 影响钟形曲线';"
        + "if(ll)ll.textContent='温度 '+tp+'℃ | pH '+phv.toFixed(1);"
        + "if(rl)rl.textContent='蓝:温度效应 | 绿:淀粉酶 | 橙:胃蛋白酶';"
        + "if(ft)ft.textContent='当前状态: '+stMsg+' (相对活性 '+(actF*100).toFixed(0)+'%)';"
        + "if(k1)k1.textContent='相对活性: '+(actF*100).toFixed(0)+'%';"
        + "if(k2)k2.textContent='酶空间结构: '+stMsg;"
        + "if(k3)k3.textContent='胃/唾液/胰酶最适pH: 1.8 / 7.0 / 8.5';"
        + "}else{var u0=cc/100;"
        + "for(var i=0;i<=40;i++){var u=i/40,v0=0.92*u/(0.16+u),vComp=0.92*u/(0.45+u),vNon=0.50*u/(0.16+u);"
        + "p1.push((i===0?'M':'L')+px(u).toFixed(1)+' '+py(v0).toFixed(1));"
        + "p2.push((i===0?'M':'L')+px(u).toFixed(1)+' '+py(vComp).toFixed(1));"
        + "p3.push((i===0?'M':'L')+px(u).toFixed(1)+' '+py(vNon).toFixed(1));}"
        + "dx=px(u0);dy=py(0.92*u0/(0.45+u0));"
        + "if(tit)tit.textContent='酶动力学: 竞争性 vs 非竞争性抑制';"
        + "if(ll)ll.textContent='竞争性抢活性中心 | 非竞争改变构象';"
        + "if(rl)rl.textContent='蓝:无抑制 | 绿:竞争(Km↑) | 橙:非竞争(Vmax↓)';"
        + "if(ft)ft.textContent='高底物 [S]='+cc+' 可缓解竞争抑制，但无法缓解非竞争';"
        + "if(k1)k1.textContent='无抑制/竞争/非竞争: '+(0.92*u0/(0.16+u0)*5).toFixed(2)+' / '+(0.92*u0/(0.45+u0)*5).toFixed(2)+' / '+(0.50*u0/(0.16+u0)*5).toFixed(2);"
        + "if(k2)k2.textContent='竞争性: Vmax不变, Km增大';"
        + "if(k3)k3.textContent='非竞争性: Vmax下降, Km不变';}"
        + "if(c1)c1.setAttribute('d',p1.join(' '));if(c2)c2.setAttribute('d',p2.join(' '));if(c3)c3.setAttribute('d',p3.join(' '));"
        + "if(dot){dot.setAttribute('cx',dx.toFixed(1));dot.setAttribute('cy',dy.toFixed(1));}}"
        + "_bs('bte-mode',upd);_bs('bte-atp',upd);"
        + "[sc,st,sp].forEach(function(el){if(el){el.addEventListener('input',upd);el.addEventListener('change',upd);}});"
        + f"if(rst)rst.addEventListener('click',function(){{_ss('bte-mode',{_js_str(mode)});_ss('bte-atp',{'true' if atp_on else 'false'!r});"
        + f"if(sc)sc.value='{conc}';if(st)st.value='{temp_c}';if(sp)sp.value='{ph}';upd();}});"
        + "upd();})();"
    )
    return _doc(
        register="instrument",
        title="生物膜跨膜运输与酶动力学曲线仪",
        subtitle="定量联动底物浓度、ATP 供能、温度/pH 变性失活及竞争/非竞争抑制曲线",
        body_html=body,
        script_js=js,
    )


def _build_bio_population_ecosystem_flow(params: dict[str, Any]) -> str:
    mode = _safe_str(params.get("mode"), "growth_js")
    if mode not in ("growth_js", "predator_prey", "energy_pyramid", "carbon_cycle"):
        mode = "growth_js"
    r_rate = _safe_float(params.get("r_rate"), 0.6, 0.2, 1.0)
    k_cap = _safe_int(params.get("k_cap"), 600, lo=200, hi=1000)
    eff_pct = _safe_int(params.get("eff_pct"), 15, lo=10, hi=20)

    seg_mode = _seg_group(
        "pef-mode",
        "选择种群增长或生态系统功能模块",
        [
            ("growth_js", "J形 vs S形增长"),
            ("predator_prey", "捕食者-猎物波动"),
            ("energy_pyramid", "10%-20%能量金字塔"),
            ("carbon_cycle", "生态碳循环"),
        ],
        mode,
    )
    body = f"""<section class="ctrl-bar">
  {seg_mode}
  {_slider("pef-r", "增长率 r", "pef-rv", f"{r_rate:.1f}", 0.2, 1.0, r_rate, "调节种群内禀增长率 r", step=0.1)}
  {_slider("pef-k", "环境容纳量 K", "pef-kv", f"{k_cap}", 200, 1000, k_cap, "调节环境容纳量 K", step=50)}
  {_slider("pef-eff", "能量传递效率", "pef-ev", f"{eff_pct}%", 10, 20, eff_pct, "调节营养级间能量传递效率")}
  <button type="button" id="pef-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <span class="lk-kpi" id="pef-k1">最大增长速率点: K/2 = 300</span>
  <span class="lk-kpi" id="pef-k2">峰值 dN/dt = 90.0 /单位时间</span>
  <span class="lk-kpi" id="pef-k3">三级消费者能量: 20.3 kJ</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="种群J/S型增长与K/2峰值、捕食波动、10%-20%能量金字塔与碳循环">
      <title>种群 J/S 增长与生态系统能量碳循环图谱</title>
      <desc>演示种群逻辑斯蒂 S 形曲线及 K/2 最大增长速率点、捕食波动、能量逐级递减金字塔及温室碳循环</desc>
      {_defs_4layer_extra("pef", 640, 400, '<clipPath id="pef-clip"><rect x="30" y="34" width="580" height="328" rx="6"/></clipPath>')}
      <g clip-path="url(#pef-clip)">
        <g id="pef-g-plot" data-s="1">
          <rect x="44" y="56" width="552" height="252" rx="8" fill="var(--bg)" fill-opacity="0.72" stroke="var(--border-bright)" stroke-width="1.2"/>
          <line x1="80" y1="278" x2="564" y2="278" stroke="var(--border-bright)" stroke-width="1.5" marker-end="url(#pef-ah-t)"/>
          <line x1="80" y1="278" x2="80" y2="76" stroke="var(--border-bright)" stroke-width="1.5" marker-end="url(#pef-ah-t)"/>
          <line id="pef-kline" x1="80" y1="104" x2="564" y2="104" stroke="var(--info)" stroke-dasharray="5 4" stroke-width="1.4"/>
          <line id="pef-k2line" x1="80" y1="191" x2="564" y2="191" stroke="var(--ok)" stroke-dasharray="4 3" stroke-width="1.4"/>
          <path id="pef-c1" d="" fill="none" stroke="var(--info)" stroke-width="2.2" stroke-dasharray="5 3"/>
          <path id="pef-c2" d="" fill="none" stroke="var(--accent)" stroke-width="2.8"/>
          <path id="pef-c3" d="" fill="none" stroke="var(--ok)" stroke-width="2.2"/>
          <circle id="pef-k2dot" cx="280" cy="191" r="6" fill="var(--ok)" stroke="var(--surface)" stroke-width="1.8"/>
        </g>
        <g id="pef-g-pyr" style="display:none" data-s="2">
          <rect x="44" y="56" width="552" height="252" rx="8" fill="var(--bg)" fill-opacity="0.72" stroke="var(--border-bright)" stroke-width="1.2"/>
          <rect id="pef-p1" x="120" y="246" width="400" height="44" rx="5" fill="url(#pef-wash-o)" stroke="var(--ok)" stroke-width="1.8"/>
          <rect id="pef-p2" x="180" y="194" width="280" height="44" rx="5" fill="url(#pef-wash-i)" stroke="var(--info)" stroke-width="1.8"/>
          <rect id="pef-p3" x="230" y="142" width="180" height="44" rx="5" fill="url(#pef-wash-a)" stroke="var(--accent)" stroke-width="1.8"/>
          <rect id="pef-p4" x="270" y="90" width="100" height="44" rx="5" fill="url(#pef-wash-r)" stroke="var(--risk)" stroke-width="1.8"/>
        </g>
        <g id="pef-g-carb" style="display:none" data-s="3">
          <rect x="44" y="56" width="552" height="252" rx="8" fill="var(--bg)" fill-opacity="0.72" stroke="var(--border-bright)" stroke-width="1.2"/>
          <rect x="230" y="76" width="180" height="46" rx="8" fill="url(#pef-wash-i)" stroke="var(--info)" stroke-width="2"/>
          <rect x="78" y="218" width="130" height="54" rx="8" fill="url(#pef-wash-o)" stroke="var(--ok)" stroke-width="2"/>
          <rect x="255" y="218" width="130" height="54" rx="8" fill="url(#pef-wash-a)" stroke="var(--accent)" stroke-width="2"/>
          <rect x="432" y="218" width="130" height="54" rx="8" fill="url(#pef-wash-r)" stroke="var(--risk)" stroke-width="2"/>
          <line x1="260" y1="122" x2="152" y2="216" stroke="var(--ok)" stroke-width="2.2" marker-end="url(#pef-ah-o)"/>
          <line x1="176" y1="216" x2="284" y2="122" stroke="var(--info)" stroke-width="2" stroke-dasharray="4 3" marker-end="url(#pef-ah-i)"/>
          <line x1="208" y1="245" x2="252" y2="245" stroke="var(--accent)" stroke-width="2.2" marker-end="url(#pef-ah-a)"/>
          <line x1="385" y1="245" x2="428" y2="245" stroke="var(--accent)" stroke-width="2.2" marker-end="url(#pef-ah-a)"/>
          <line x1="320" y1="218" x2="320" y2="126" stroke="var(--info)" stroke-width="2" stroke-dasharray="4 3" marker-end="url(#pef-ah-i)"/>
          <line x1="497" y1="218" x2="386" y2="122" stroke="var(--risk)" stroke-width="2" stroke-dasharray="4 3" marker-end="url(#pef-ah-a)"/>
        </g>
      </g>
      <text class="th lk-halo" id="pef-tit" x="320" y="42" text-anchor="middle">种群 J 形与 S 形逻辑斯蒂增长曲线</text>
      <text class="ts lk-halo" id="pef-klbl" x="88" y="96" text-anchor="start">K 线</text>
      <text class="ve-el lk-halo" id="pef-k2lbl" x="88" y="183" text-anchor="start">K/2 最大速率点</text>
      <text class="ts lk-halo" id="pef-pl1" x="320" y="272" text-anchor="middle" style="display:none">生产者 6000 kJ</text>
      <text class="ts lk-halo" id="pef-pl2" x="320" y="220" text-anchor="middle" style="display:none">初级消费者 900 kJ</text>
      <text class="ts lk-halo" id="pef-pl3" x="320" y="168" text-anchor="middle" style="display:none">次级消费者 135 kJ</text>
      <text class="ts lk-halo" id="pef-pl4" x="320" y="116" text-anchor="middle" style="display:none">三级 20.3 kJ</text>
      <text class="th lk-halo" id="pef-cb0" x="320" y="104" text-anchor="middle" style="display:none">大气 CO<tspan dy="0.25em" font-size="0.72em">2</tspan><tspan dy="-0.25em"> 库</tspan></text>
      <text class="ts lk-halo" id="pef-cb1" x="143" y="249" text-anchor="middle" style="display:none">生产者 (光合固定)</text>
      <text class="ts lk-halo" id="pef-cb2" x="320" y="249" text-anchor="middle" style="display:none">消费者 (有机物)</text>
      <text class="ts lk-halo" id="pef-cb3" x="497" y="249" text-anchor="middle" style="display:none">分解者 (分解归还)</text>
      <text class="ts lk-halo" id="pef-foot" x="320" y="366" text-anchor="middle">K/2 渔业收益最高 | 鼠害控在 K/2 下</text>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>S 形增长在 <strong><i>N</i> = <i>K</i>/2</strong> 时增长速率最大；生态系统能量<strong>单向流动、逐级递减（10%~20%）</strong>，而碳等物质可循环利用。</figcaption>
  <ol class="ve-cap">
    <li>“J”形增长假设资源无限且 <i>&lambda;</i> 恒定；“S”形增长因环境阻力，增长速率先增后减至 0，在 <i>K</i>/2 达峰值 <i>rK</i>/4。</li>
    <li>能量传递效率 = 下一营养级同化量 / 上一营养级同化量（注意同化量 = 摄入量 - 粪便量，粪便属上一营养级）。</li>
    <li>碳在生物群落与无机环境间主要以 CO<sub>2</sub> 循环，在群落内部以含碳有机物沿食物链传递。</li>
  </ol>
</figure>"""

    js = (
        "(function(){"
        + _JS_SEG_HELPER
        + "var sr=document.getElementById('pef-r'),sk=document.getElementById('pef-k'),se=document.getElementById('pef-eff'),"
        + "rv=document.getElementById('pef-rv'),kv=document.getElementById('pef-kv'),ev=document.getElementById('pef-ev'),"
        + "k1=document.getElementById('pef-k1'),k2=document.getElementById('pef-k2'),k3=document.getElementById('pef-k3'),"
        + "gPl=document.getElementById('pef-g-plot'),gPy=document.getElementById('pef-g-pyr'),gCb=document.getElementById('pef-g-carb'),"
        + "kl=document.getElementById('pef-kline'),k2l=document.getElementById('pef-k2line'),k2d=document.getElementById('pef-k2dot'),"
        + "klb=document.getElementById('pef-klbl'),k2lb=document.getElementById('pef-k2lbl'),"
        + "c1=document.getElementById('pef-c1'),c2=document.getElementById('pef-c2'),c3=document.getElementById('pef-c3'),"
        + "p1=document.getElementById('pef-p1'),p2=document.getElementById('pef-p2'),p3=document.getElementById('pef-p3'),p4=document.getElementById('pef-p4'),"
        + "pl1=document.getElementById('pef-pl1'),pl2=document.getElementById('pef-pl2'),pl3=document.getElementById('pef-pl3'),pl4=document.getElementById('pef-pl4'),"
        + "cbs=[document.getElementById('pef-cb0'),document.getElementById('pef-cb1'),document.getElementById('pef-cb2'),document.getElementById('pef-cb3')],"
        + "tit=document.getElementById('pef-tit'),ft=document.getElementById('pef-foot'),rst=document.getElementById('pef-reset');"
        + "function upd(){var md=_gs('pef-mode','growth_js');"
        + "var r=sr?+sr.value:0.6,K=sk?+sk.value:600,eff=se?+se.value:15;"
        + "if(rv)rv.textContent=r.toFixed(1);if(kv)kv.textContent=String(K);if(ev)ev.textContent=eff+'%';"
        + "if(gPl)gPl.style.display=(md==='growth_js'||md==='predator_prey')?'inline':'none';"
        + "if(gPy)gPy.style.display=md==='energy_pyramid'?'inline':'none';"
        + "if(gCb)gCb.style.display=md==='carbon_cycle'?'inline':'none';"
        + "var plShow=(md==='growth_js'||md==='predator_prey')?'inline':'none';"
        + "[klb,k2lb].forEach(function(e){if(e)e.style.display=plShow;});"
        + "var pyShow=md==='energy_pyramid'?'inline':'none';"
        + "[pl1,pl2,pl3,pl4].forEach(function(e){if(e)e.style.display=pyShow;});"
        + "var cbShow=md==='carbon_cycle'?'inline':'none';"
        + "cbs.forEach(function(e){if(e)e.style.display=cbShow;});"
        + "var e1=K*10,e2=e1*(eff/100),e3=e2*(eff/100),e4=e3*(eff/100);"
        + "var maxR=r*K/4;"
        + "if(md==='growth_js'){var n0=Math.max(20,K*0.06),tMax=12,tInf=Math.log((K-n0)/n0)/r;"
        + "var yK=278-(K/1050)*185,yK2=278-((K/2)/1050)*185,xK2=90+Math.min(1,Math.max(0.1,tInf/tMax))*450;"
        + "if(kl){kl.setAttribute('y1',yK.toFixed(1));kl.setAttribute('y2',yK.toFixed(1));kl.style.display='inline';}"
        + "if(k2l){k2l.setAttribute('y1',yK2.toFixed(1));k2l.setAttribute('y2',yK2.toFixed(1));k2l.style.display='inline';}"
        + "if(k2d){k2d.setAttribute('cx',xK2.toFixed(1));k2d.setAttribute('cy',yK2.toFixed(1));k2d.style.display='inline';}"
        + "if(klb){klb.setAttribute('y',(yK-6).toFixed(1));klb.textContent='K='+K;}"
        + "if(k2lb){k2lb.setAttribute('y',(yK2-6).toFixed(1));k2lb.textContent='K/2='+(K/2);}"
        + "var pJ=[],pS=[],pRate=[];"
        + "for(var i=0;i<=50;i++){var t=tMax*i/50,xx=90+(t/tMax)*450;"
        + "var nj=n0*Math.exp(r*t),ns=K/(1+((K-n0)/n0)*Math.exp(-r*t)),gr=r*ns*(1-ns/K);"
        + "var yj=Math.max(66,278-(nj/1050)*185),ys=278-(ns/1050)*185,yr=278-(gr/Math.max(50,maxR*1.25))*140;"
        + "pJ.push((i===0?'M':'L')+xx.toFixed(1)+' '+yj.toFixed(1));"
        + "pS.push((i===0?'M':'L')+xx.toFixed(1)+' '+ys.toFixed(1));"
        + "pRate.push((i===0?'M':'L')+xx.toFixed(1)+' '+yr.toFixed(1));}"
        + "if(c1)c1.setAttribute('d',pJ.join(' '));if(c2)c2.setAttribute('d',pS.join(' '));if(c3)c3.setAttribute('d',pRate.join(' '));"
        + "if(tit)tit.textContent='种群 J 形 vs S 形增长与 K/2 最大增长速率';"
        + "if(ft)ft.textContent='在 N = K/2 = '+(K/2)+' 时 dN/dt 达到峰值 '+maxR.toFixed(1);"
        + "}else if(md==='predator_prey'){var pPrey=[],pPred=[];"
        + "if(kl)kl.style.display='none';if(k2l)k2l.style.display='none';if(k2d)k2d.style.display='none';"
        + "if(klb)klb.textContent='猎物先增先减';if(k2lb)k2lb.textContent='捕食者后增后减';"
        + "for(var i=0;i<=60;i++){var u=i/60,xx=90+u*450,ph=2*Math.PI*(1.5+r)*u;"
        + "var nPrey=0.52*K+0.26*K*Math.sin(ph),nPred=0.35*K+0.18*K*Math.sin(ph-1.15);"
        + "pPrey.push((i===0?'M':'L')+xx.toFixed(1)+' '+(278-(nPrey/1050)*185).toFixed(1));"
        + "pPred.push((i===0?'M':'L')+xx.toFixed(1)+' '+(278-(nPred/1050)*185).toFixed(1));}"
        + "if(c1)c1.setAttribute('d','');if(c2)c2.setAttribute('d',pPrey.join(' '));if(c3)c3.setAttribute('d',pPred.join(' '));"
        + "if(tit)tit.textContent='捕食者与猎物种群负反馈周期波动';"
        + "if(ft)ft.textContent='同增同减错位振荡 (捕食者相位滞后)';"
        + "}else if(md==='energy_pyramid'){var sc=eff/15;"
        + "var w1=360*(K/1000+0.35);if(w1>440)w1=440;var w2=w1*(0.45+0.25*sc),w3=w2*(0.45+0.25*sc),w4=w3*(0.45+0.25*sc);"
        + "if(p1){p1.setAttribute('x',(320-w1/2).toFixed(1));p1.setAttribute('width',w1.toFixed(1));}"
        + "if(p2){p2.setAttribute('x',(320-w2/2).toFixed(1));p2.setAttribute('width',w2.toFixed(1));}"
        + "if(p3){p3.setAttribute('x',(320-w3/2).toFixed(1));p3.setAttribute('width',w3.toFixed(1));}"
        + "if(p4){p4.setAttribute('x',(320-w4/2).toFixed(1));p4.setAttribute('width',w4.toFixed(1));}"
        + "if(pl1)pl1.textContent='生产者 '+e1.toFixed(0)+' kJ';"
        + "if(pl2)pl2.textContent='初级消费者 '+e2.toFixed(0)+' kJ';"
        + "if(pl3)pl3.textContent='次级消费者 '+e3.toFixed(1)+' kJ';"
        + "if(pl4)pl4.textContent='三级 '+e4.toFixed(1)+' kJ';"
        + "if(tit)tit.textContent='10%-20% 能量金字塔 (逐级递减)';"
        + "if(ft)ft.textContent='传递效率 '+eff+'% | 营养级通常不超过 4-5 级';"
        + "}else{if(tit)tit.textContent='生态系统碳循环 (大气 CO₂ ↔ 生物群落)';"
        + "if(ft)ft.textContent='能量单向递减 | 物质碳可反复循环 | K='+K+' | eff='+eff+'%';}"
        + "if(k1)k1.textContent='最大增长速率点: K/2 = '+(K/2);"
        + "if(k2)k2.textContent='峰值 dN/dt = '+maxR.toFixed(1)+' /单位时间';"
        + "if(k3)k3.textContent='三级消费者能量: '+e4.toFixed(1)+' kJ';}"
        + "_bs('pef-mode',upd);"
        + "[sr,sk,se].forEach(function(el){if(el){el.addEventListener('input',upd);el.addEventListener('change',upd);}});"
        + f"if(rst)rst.addEventListener('click',function(){{_ss('pef-mode',{_js_str(mode)});"
        + f"if(sr)sr.value='{r_rate}';if(sk)sk.value='{k_cap}';if(se)se.value='{eff_pct}';upd();}});"
        + "upd();})();"
    )
    return _doc(
        register="paper",
        title="种群 J/S 增长与生态系统能量碳循环图谱",
        subtitle="定量联动增长率 r、容纳量 K 与传递效率，剖析 K/2 峰值、捕食周期与能量金字塔",
        body_html=body,
        script_js=js,
    )


def build_h_bio_g6_builders() -> dict[str, Callable[[dict[str, Any]], str]]:
    return {
        "bio_membrane_transport_enzyme_v1": _build_bio_membrane_transport_enzyme,
        "bio_population_ecosystem_flow_v1": _build_bio_population_ecosystem_flow,
    }


__all__ = ["H_BIO_G6_TEMPLATE_IDS", "build_h_bio_g6_builders"]
