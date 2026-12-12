"""High School Physics Batch G6 Kit v2 interactive template builders (5 templates).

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
    _safe_float,
    _safe_int,
    _safe_str,
    _seg_group,
    _slider,
)

H_PHYS_G6_TEMPLATE_IDS: tuple[str, ...] = (
    "phys_connected_pulley_sys_v1",
    "phys_kinematics_chase_vt_v1",
    "phys_thermo_pv_ideal_gas_v1",
    "phys_modern_photoelectric_v1",
    "phys_wheatstone_halfdeflect_v1",
)


def _build_phys_connected_pulley_sys(params: dict[str, Any]) -> str:
    mode = _safe_str(params.get("mode"), "atwood")
    if mode not in ("atwood", "incline_pulley", "stacked"):
        mode = "atwood"
    m1 = _safe_float(params.get("m1"), 3.0, 1.0, 10.0)
    m2 = _safe_float(params.get("m2"), 5.0, 1.0, 10.0)
    mu = _safe_float(params.get("mu"), 0.20, 0.0, 0.60)
    theta = _safe_int(params.get("theta"), 30, lo=15, hi=60)

    seg_mode = _seg_group(
        "cps-mode",
        "选择连接体动力学模型",
        [("atwood", "阿特伍德机"), ("incline_pulley", "斜面滑轮组"), ("stacked", "板块叠加临界")],
        mode,
    )
    body = f"""<section class="ctrl-bar">
  {seg_mode}
  {_slider("cps-m1", "质量 m₁", "cps-m1v", f"{m1:.1f} kg", 1.0, 10.0, m1, "调节物块 m1 质量", step=0.5)}
  {_slider("cps-m2", "质量 m₂", "cps-m2v", f"{m2:.1f} kg", 1.0, 10.0, m2, "调节物块 m2 质量", step=0.5)}
  {_slider("cps-mu", "摩擦因数 μ", "cps-muv", f"{mu:.2f}", 0.0, 0.6, mu, "调节动摩擦因数 mu", step=0.05)}
  {_slider("cps-th", "倾角θ/拉力F", "cps-thv", f"{theta}", 15, 60, theta, "调节斜面倾角或叠加外力")}
  <button type="button" id="cps-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <span class="lk-kpi" id="cps-k1">系统加速度 a = 2.50 m/s²</span>
  <span class="lk-kpi" id="cps-k2">绳张力/内力 = 37.5 N</span>
  <span class="lk-kpi" id="cps-k3">运动判据: 整体共加速</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="连接体阿特伍德机、斜面滑轮与板块叠加整体法隔离法图谱">
      <title>连接体与滑轮动力学整体隔离分析仪</title>
      <desc>同步求解阿特伍德机、斜面定滑轮与板块临界相对滑动加速度与内力</desc>
      {_defs_4layer_extra("cps", 640, 400, '<clipPath id="cps-clip"><rect x="28" y="34" width="584" height="328" rx="6"/></clipPath>')}
      <g clip-path="url(#cps-clip)">
        <rect x="44" y="56" width="316" height="256" rx="8" fill="var(--bg)" fill-opacity="0.72" stroke="var(--border-bright)" stroke-width="1.2"/>
        <rect x="376" y="56" width="220" height="256" rx="8" fill="var(--bg)" fill-opacity="0.72" stroke="var(--border-bright)" stroke-width="1.2"/>
        <g id="cps-g-sys" data-s="1">
          <polygon id="cps-wedge" points="76,274 282,274 282,148" fill="url(#cps-wash-i)" stroke="var(--border-bright)" stroke-width="1.8" style="display:none"/>
          <line id="cps-gnd" x1="60" y1="274" x2="344" y2="274" stroke="var(--border-bright)" stroke-width="2" style="display:none"/>
          <circle id="cps-pul" cx="202" cy="94" r="22" fill="var(--surface)" stroke="var(--text)" stroke-width="2.2"/>
          <line id="cps-rp1" x1="180" y1="94" x2="180" y2="196" stroke="var(--accent)" stroke-width="2.4"/>
          <line id="cps-rp2" x1="224" y1="94" x2="224" y2="218" stroke="var(--accent)" stroke-width="2.4"/>
          <rect id="cps-b1" x="156" y="196" width="48" height="38" rx="4" fill="url(#cps-wash-i)" stroke="var(--info)" stroke-width="2"/>
          <rect id="cps-b2" x="200" y="218" width="48" height="38" rx="4" fill="url(#cps-wash-a)" stroke="var(--accent)" stroke-width="2"/>
          <line id="cps-fvec" x1="252" y1="256" x2="318" y2="256" stroke="var(--risk)" stroke-width="2.6" marker-end="url(#cps-ah-a)" style="display:none"/>
        </g>
        <g id="cps-g-iso" data-s="2">
          <rect id="cps-ba" x="412" y="128" width="42" height="136" rx="4" fill="url(#cps-wash-i)" stroke="var(--info)" stroke-width="1.6"/>
          <rect id="cps-bt" x="504" y="128" width="42" height="136" rx="4" fill="url(#cps-wash-a)" stroke="var(--accent)" stroke-width="1.6"/>
          <line x1="396" y1="264" x2="574" y2="264" stroke="var(--border-bright)" stroke-width="1.5"/>
        </g>
      </g>
      <text class="th lk-halo" id="cps-tit" x="320" y="42" text-anchor="middle">阿特伍德机 (整体求 a，隔离求 T)</text>
      <text class="ts lk-halo" id="cps-l1" x="180" y="220" text-anchor="middle">m<tspan dy="0.25em" font-size="0.72em">1</tspan></text>
      <text class="ts lk-halo" id="cps-l2" x="224" y="242" text-anchor="middle">m<tspan dy="0.25em" font-size="0.72em">2</tspan></text>
      <text class="th lk-halo" x="486" y="84" text-anchor="middle">整体法 vs 隔离法</text>
      <text class="ts lk-halo" id="cps-r1" x="433" y="286" text-anchor="middle">a (m/s<tspan dy="-0.35em" font-size="0.72em">2</tspan><tspan dy="0.35em">)</tspan></text>
      <text class="ts lk-halo" id="cps-r2" x="525" y="286" text-anchor="middle">T / f (N)</text>
      <text class="ve-el lk-halo" id="cps-r3" x="486" y="110" text-anchor="middle">a = 2.50 | T = 37.5 N</text>
      <text class="ts lk-halo" id="cps-foot" x="320" y="366" text-anchor="middle">整体求加速度 a，隔离求内力 T/f</text>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>连接体共加速度时用<strong>整体法</strong>求 <i>a</i>，用<strong>隔离法</strong>求绳张力 <i>T</i> 或静摩擦 <i>f</i>；板块叠加超出最大静摩擦即发生相对滑动。</figcaption>
  <ol class="ve-cap">
    <li>阿特伍德机中绳张力 <i>T</i> = 2<i>m</i><sub>1</sub><i>m</i><sub>2</sub><i>g</i>/(<i>m</i><sub>1</sub>+<i>m</i><sub>2</sub>) 恒介于两物体重力之间，加速下降物体处于失重状态。</li>
    <li>斜面滑轮组须比较 <i>m</i><sub>2</sub><i>g</i> 与 <i>m</i><sub>1</sub><i>g</i> sin&theta; 决定静摩擦方向与滑动临界。</li>
    <li>板块叠加拉下板 <i>m</i><sub>2</sub> 时，上板最大加速度受限于 <i>a</i><sub>max</sub> = &mu;<i>g</i>，临界拉力 <i>F</i><sub>0</sub> = &mu;<i>g</i>(<i>m</i><sub>1</sub>+<i>m</i><sub>2</sub>)。</li>
  </ol>
</figure>"""

    js = (
        "(function(){"
        + _JS_SEG_HELPER
        + "var sm1=document.getElementById('cps-m1'),sm2=document.getElementById('cps-m2'),smu=document.getElementById('cps-mu'),sth=document.getElementById('cps-th'),"
        + "m1v=document.getElementById('cps-m1v'),m2v=document.getElementById('cps-m2v'),muv=document.getElementById('cps-muv'),thv=document.getElementById('cps-thv'),"
        + "k1=document.getElementById('cps-k1'),k2=document.getElementById('cps-k2'),k3=document.getElementById('cps-k3'),"
        + "wdg=document.getElementById('cps-wedge'),gnd=document.getElementById('cps-gnd'),pul=document.getElementById('cps-pul'),"
        + "rp1=document.getElementById('cps-rp1'),rp2=document.getElementById('cps-rp2'),b1=document.getElementById('cps-b1'),b2=document.getElementById('cps-b2'),fvc=document.getElementById('cps-fvec'),"
        + "ba=document.getElementById('cps-ba'),bt=document.getElementById('cps-bt'),l1=document.getElementById('cps-l1'),l2=document.getElementById('cps-l2'),"
        + "r1=document.getElementById('cps-r1'),r2=document.getElementById('cps-r2'),r3=document.getElementById('cps-r3'),tit=document.getElementById('cps-tit'),ft=document.getElementById('cps-foot'),rst=document.getElementById('cps-reset');"
        + "function upd(){var md=_gs('cps-mode','atwood'),m1=sm1?+sm1.value:3,m2=sm2?+sm2.value:5,mu=smu?+smu.value:0.2,th=sth?+sth.value:30,g=10;"
        + "if(m1v)m1v.textContent=m1.toFixed(1)+' kg';if(m2v)m2v.textContent=m2.toFixed(1)+' kg';if(muv)muv.textContent=mu.toFixed(2);"
        + "if(thv)thv.textContent=md==='stacked'?(th+' N'):(th+'°');"
        + "var a=0,T=0,st='共加速';if(md==='atwood'){a=Math.abs(m2-m1)*g/(m1+m2);T=2*m1*m2*g/(m1+m2);st=m2>m1?'m₂下降 m₁上升':(m1>m2?'m₁下降 m₂上升':'静止平衡');"
        + "if(wdg)wdg.style.display='none';if(gnd)gnd.style.display='none';if(fvc)fvc.style.display='none';if(pul)pul.style.display='inline';if(rp1)rp1.style.display='inline';if(rp2)rp2.style.display='inline';"
        + "if(pul){pul.setAttribute('cx','202');pul.setAttribute('cy','94');}var dy=m2>=m1?24:-24;"
        + "if(rp1){rp1.setAttribute('x1','180');rp1.setAttribute('y1','94');rp1.setAttribute('x2','180');rp1.setAttribute('y2',String(196-dy));}"
        + "if(rp2){rp2.setAttribute('x1','224');rp2.setAttribute('y1','94');rp2.setAttribute('x2','224');rp2.setAttribute('y2',String(196+dy));}"
        + "if(b1){b1.setAttribute('x','156');b1.setAttribute('y',String(196-dy));b1.setAttribute('width','48');b1.setAttribute('height','38');}"
        + "if(b2){b2.setAttribute('x','200');b2.setAttribute('y',String(196+dy));b2.setAttribute('width','48');b2.setAttribute('height','38');}"
        + "if(l1){l1.setAttribute('x','180');l1.setAttribute('y',String(220-dy));}if(l2){l2.setAttribute('x','224');l2.setAttribute('y',String(220+dy));}"
        + "}else if(md==='incline_pulley'){var rd=th*Math.PI/180,sn=Math.sin(rd),cs=Math.cos(rd),fMax=mu*m1*g*cs;"
        + "if(m2*g>m1*g*sn+fMax){a=(m2*g-m1*g*sn-fMax)/(m1+m2);T=m2*(g-a);st='m₂拉动 m₁ 上滑';}"
        + "else if(m1*g*sn-fMax>m2*g){a=(m1*g*sn-fMax-m2*g)/(m1+m2);T=m2*(g+a);st='m₁下滑拉起 m₂';}"
        + "else{a=0;T=m2*g;st='静摩擦平衡 (a=0)';}"
        + "var px=282,py=274-200*Math.tan(rd);if(py<88)py=88;"
        + "if(wdg){wdg.style.display='inline';wdg.setAttribute('points','76,274 282,274 282,'+py.toFixed(1));}"
        + "if(gnd)gnd.style.display='inline';if(fvc)fvc.style.display='none';if(pul)pul.style.display='inline';if(rp1)rp1.style.display='inline';if(rp2)rp2.style.display='inline';"
        + "if(pul){pul.setAttribute('cx',px.toFixed(1));pul.setAttribute('cy',py.toFixed(1));}"
        + "var mx=(76+282)/2-18,my=(274+py)/2-18;"
        + "if(b1){b1.setAttribute('x',mx.toFixed(1));b1.setAttribute('y',my.toFixed(1));b1.setAttribute('width','40');b1.setAttribute('height','30');}"
        + "if(b2){b2.setAttribute('x','286');b2.setAttribute('y','196');b2.setAttribute('width','42');b2.setAttribute('height','36');}"
        + "if(rp1){rp1.setAttribute('x1',(mx+36).toFixed(1));rp1.setAttribute('y1',(my+8).toFixed(1));rp1.setAttribute('x2',px.toFixed(1));rp1.setAttribute('y2',py.toFixed(1));}"
        + "if(rp2){rp2.setAttribute('x1','304');rp2.setAttribute('y1',py.toFixed(1));rp2.setAttribute('x2','304');rp2.setAttribute('y2','196');}"
        + "if(l1){l1.setAttribute('x',(mx+20).toFixed(1));l1.setAttribute('y',(my+20).toFixed(1));}if(l2){l2.setAttribute('x','307');l2.setAttribute('y','218');}"
        + "}else{var F=th,fLim=mu*m1*g,fCrit=mu*g*(m1+m2);"
        + "if(F<=fCrit){a=F/(m1+m2);T=m1*a;st='共加速 (未相对滑动)';}else{a=mu*g;T=fLim;st='相对滑动! a₂='+((F-fLim)/m2).toFixed(2);}"
        + "if(wdg)wdg.style.display='none';if(gnd)gnd.style.display='inline';if(pul)pul.style.display='none';if(rp1)rp1.style.display='none';if(rp2)rp2.style.display='none';"
        + "if(fvc){fvc.style.display='inline';fvc.setAttribute('x2',String(248+Math.min(84,F*1.2)));}"
        + "if(b2){b2.setAttribute('x','124');b2.setAttribute('y','236');b2.setAttribute('width','120');b2.setAttribute('height','38');}"
        + "if(b1){b1.setAttribute('x','148');b1.setAttribute('y','200');b1.setAttribute('width','72');b1.setAttribute('height','36');}"
        + "if(l1){l1.setAttribute('x','184');l1.setAttribute('y','222');}if(l2){l2.setAttribute('x','184');l2.setAttribute('y','260');}}"
        + "var ha=Math.max(8,Math.min(136,a*14)),ht=Math.max(8,Math.min(136,T*1.6));"
        + "if(ba){ba.setAttribute('y',(264-ha).toFixed(1));ba.setAttribute('height',ha.toFixed(1));}"
        + "if(bt){bt.setAttribute('y',(264-ht).toFixed(1));bt.setAttribute('height',ht.toFixed(1));}"
        + "if(l1)l1.textContent='m₁='+m1.toFixed(0);if(l2)l2.textContent='m₂='+m2.toFixed(0);"
        + "if(r2)r2.textContent=md==='stacked'?'静摩擦 f (N)':'绳张力 T (N)';"
        + "if(r3)r3.textContent='a='+a.toFixed(2)+' | '+(md==='stacked'?'f=':'T=')+T.toFixed(1)+' N';"
        + "if(tit)tit.textContent=md==='atwood'?'阿特伍德机连接体 (整体求a 隔离求T)':(md==='incline_pulley'?'斜面-定滑轮连接体摩擦临界':'板块叠加临界 (aₘₐₓ=μg)');"
        + "if(ft)ft.textContent=st;"
        + "if(k1)k1.textContent='加速度 a = '+a.toFixed(2)+' m/s²';"
        + "if(k2)k2.textContent=(md==='stacked'?'内力 f = ':'张力 T = ')+T.toFixed(1)+' N';"
        + "if(k3)k3.textContent='状态: '+st;}"
        + "_bs('cps-mode',upd);"
        + "[sm1,sm2,smu,sth].forEach(function(el){if(el){el.addEventListener('input',upd);el.addEventListener('change',upd);}});"
        + f"if(rst)rst.addEventListener('click',function(){{_ss('cps-mode',{_js_str(mode)});"
        + f"if(sm1)sm1.value='{m1}';if(sm2)sm2.value='{m2}';if(smu)smu.value='{mu}';if(sth)sth.value='{theta}';upd();}});"
        + "upd();})();"
    )
    return _doc(register="blueprint", title="连接体、滑轮组与板块叠加整体隔离仪", subtitle="实时求解阿特伍德机、斜面滑轮摩擦临界与板块相对滑动", body_html=body, script_js=js)


def _build_phys_kinematics_chase_vt(params: dict[str, Any]) -> str:
    mode = _safe_str(params.get("mode"), "chase_const")
    if mode not in ("chase_const", "chase_accel", "brake_trap"):
        mode = "chase_const"
    v0 = _safe_float(params.get("v0"), 12.0, 4.0, 20.0)
    a = _safe_float(params.get("a"), 2.0, 1.0, 6.0)
    d0 = _safe_float(params.get("d0"), 24.0, 10.0, 60.0)

    seg_mode = _seg_group(
        "kcv-mode",
        "选择追及相遇或刹车陷阱模型",
        [("chase_const", "匀速追匀加(共速极值)"), ("chase_accel", "匀加追匀速"), ("brake_trap", "刹车停止时间陷阱")],
        mode,
    )
    body = f"""<section class="ctrl-bar">
  {seg_mode}
  {_slider("kcv-v0", "初速度 v₀", "kcv-v0v", f"{v0:.1f} m/s", 4.0, 20.0, v0, "调节初速度 v0", step=0.5)}
  {_slider("kcv-a", "加速度 a", "kcv-av", f"{a:.1f} m/s²", 1.0, 6.0, a, "调节加速度大小 a", step=0.5)}
  {_slider("kcv-d0", "初距/障碍 d₀", "kcv-d0v", f"{d0:.0f} m", 10.0, 60.0, d0, "调节初始距离 d0", step=1.0)}
  <button type="button" id="kcv-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <span class="lk-kpi" id="kcv-k1">共速/刹车时刻: t = 6.00 s</span>
  <span class="lk-kpi" id="kcv-k2">面积差 Δx = 36.0 m</span>
  <span class="lk-kpi" id="kcv-k3">判据: 可以追上 (相遇 t=2.76 s)</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="追及相遇v-t图像面积差与刹车陷阱时间截断仪">
      <title>追及相遇 v-t 面积差与刹车陷阱仪</title>
      <desc>通过 v-t 图像阴影面积差判定追及次数及共速最值，并演示刹车停止后位移不再回退</desc>
      {_defs_4layer_extra("kcv", 640, 400, '<clipPath id="kcv-clip"><rect x="44" y="48" width="552" height="206" rx="6"/></clipPath>')}
      <g clip-path="url(#kcv-clip)">
        <rect x="48" y="52" width="544" height="198" rx="8" fill="var(--bg)" fill-opacity="0.72" stroke="var(--border-bright)" stroke-width="1.2"/>
        <polygon id="kcv-shade" points="86,228 86,120 340,120" fill="url(#kcv-wash-a)" stroke="none"/>
        <line x1="86" y1="228" x2="564" y2="228" stroke="var(--border-bright)" stroke-width="1.5" marker-end="url(#kcv-ah-t)"/>
        <line x1="86" y1="228" x2="86" y2="66" stroke="var(--border-bright)" stroke-width="1.5" marker-end="url(#kcv-ah-t)"/>
        <line id="kcv-la" x1="86" y1="120" x2="540" y2="120" stroke="var(--accent)" stroke-width="2.6"/>
        <line id="kcv-lb" x1="86" y1="228" x2="540" y2="96" stroke="var(--info)" stroke-width="2.6"/>
        <line id="kcv-teq" x1="340" y1="74" x2="340" y2="228" stroke="var(--ok)" stroke-dasharray="5 3" stroke-width="1.8"/>
        <circle id="kcv-dot" cx="340" cy="120" r="5.5" fill="var(--ok)" stroke="var(--surface)" stroke-width="1.6"/>
      </g>
      <rect x="48" y="268" width="544" height="54" rx="8" fill="var(--bg)" fill-opacity="0.72" stroke="var(--border-bright)" stroke-width="1.2"/>
      <line x1="76" y1="296" x2="564" y2="296" stroke="var(--border-bright)" stroke-width="2"/>
      <rect id="kcv-ca" x="96" y="282" width="28" height="14" rx="3" fill="var(--accent)"/>
      <rect id="kcv-cb" x="220" y="282" width="28" height="14" rx="3" fill="var(--info)"/>
      <text class="th lk-halo" id="kcv-tit" x="320" y="38" text-anchor="middle">v-t 阴影面积 = 追及位移差 Δx</text>
      <text class="ts lk-halo" id="kcv-teql" x="340" y="70" text-anchor="middle">共速 t<tspan dy="0.25em" font-size="0.72em">共</tspan></text>
      <text class="ve-el lk-halo" id="kcv-rdlbl" x="320" y="316" text-anchor="middle">初距 d<tspan dy="0.25em" font-size="0.72em">0</tspan><tspan dy="-0.25em"> = 24 m | 共速极值判定</tspan></text>
      <text class="ts lk-halo" id="kcv-foot" x="320" y="366" text-anchor="middle">v-t 面积差与刹车 t<tspan dy="0.25em" font-size="0.72em">停</tspan><tspan dy="-0.25em"> 截断</tspan></text>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>两车<strong>速度相等时刻</strong>对应间距极值；求刹车位移前务必先算 <strong><i>t</i><sub>停</sub> = <i>v</i><sub>0</sub>/<i>a</i></strong>，严禁代入过长时刻导致“倒车”假象。</figcaption>
  <ol class="ve-cap">
    <li>匀速追匀加速：若共速时阴影面积差 &Delta;<i>x</i> = <i>v</i><sub>0</sub><sup>2</sup>/(2<i>a</i>) &gt; <i>d</i><sub>0</sub> 相遇两次，等于相遇一次，小于则永不相遇。</li>
    <li>匀加速追匀速：共速前间距先增大到 <i>d</i><sub>max</sub> = <i>d</i><sub>0</sub> + <i>v</i><sub>B</sub><sup>2</sup>/(2<i>a</i>)，共速后反超必相遇。</li>
    <li>刹车陷阱：当 <i>t</i> &ge; <i>v</i><sub>0</sub>/<i>a</i> 时速度归零且位移锁定在 <i>x</i><sub>max</sub> = <i>v</i><sub>0</sub><sup>2</sup>/(2<i>a</i>)。</li>
  </ol>
</figure>"""

    js = (
        "(function(){"
        + _JS_SEG_HELPER
        + "var sv=document.getElementById('kcv-v0'),sa=document.getElementById('kcv-a'),sd=document.getElementById('kcv-d0'),"
        + "vv=document.getElementById('kcv-v0v'),av=document.getElementById('kcv-av'),dv=document.getElementById('kcv-d0v'),"
        + "k1=document.getElementById('kcv-k1'),k2=document.getElementById('kcv-k2'),k3=document.getElementById('kcv-k3'),"
        + "shd=document.getElementById('kcv-shade'),la=document.getElementById('kcv-la'),lb=document.getElementById('kcv-lb'),"
        + "teq=document.getElementById('kcv-teq'),dot=document.getElementById('kcv-dot'),ca=document.getElementById('kcv-ca'),cb=document.getElementById('kcv-cb'),"
        + "teql=document.getElementById('kcv-teql'),rdl=document.getElementById('kcv-rdlbl'),tit=document.getElementById('kcv-tit'),ft=document.getElementById('kcv-foot'),rst=document.getElementById('kcv-reset');"
        + "function upd(){var md=_gs('kcv-mode','chase_const'),v0=sv?+sv.value:12,a=sa?+sa.value:2,d0=sd?+sd.value:24;"
        + "if(vv)vv.textContent=v0.toFixed(1)+' m/s';if(av)av.textContent=a.toFixed(1)+' m/s²';if(dv)dv.textContent=d0.toFixed(0)+' m';"
        + "var tMax=Math.max(10,(v0/a)*1.6),vMax=Math.max(24,v0*1.4);"
        + "var px=function(t){return 86+Math.min(1,t/tMax)*460;},py=function(v){return 228-Math.min(1,Math.max(0,v)/vMax)*154;};"
        + "var tEq=v0/a,dx=0,msg='';"
        + "if(md==='chase_const'){dx=0.5*v0*v0/a;var xE=px(tEq),yE=py(v0),xEnd=px(tMax),yBEnd=py(a*tMax);"
        + "if(la){la.setAttribute('x1','86');la.setAttribute('y1',yE.toFixed(1));la.setAttribute('x2',xEnd.toFixed(1));la.setAttribute('y2',yE.toFixed(1));}"
        + "if(lb){lb.setAttribute('x1','86');lb.setAttribute('y1','228');lb.setAttribute('x2',xEnd.toFixed(1));lb.setAttribute('y2',yBEnd.toFixed(1));lb.style.display='inline';}"
        + "if(shd)shd.setAttribute('points','86,228 86,'+yE.toFixed(1)+' '+xE.toFixed(1)+','+yE.toFixed(1));"
        + "if(teq){teq.setAttribute('x1',xE.toFixed(1));teq.setAttribute('x2',xE.toFixed(1));}"
        + "if(dot){dot.setAttribute('cx',xE.toFixed(1));dot.setAttribute('cy',yE.toFixed(1));}"
        + "if(teql){teql.setAttribute('x',xE.toFixed(1));teql.textContent='共速 t='+tEq.toFixed(1)+'s';}"
        + "if(dx>d0){var th=(v0-Math.sqrt(v0*v0-2*a*d0))/a;msg='相遇2次 (首次 t='+th.toFixed(2)+'s)';}else if(Math.abs(dx-d0)<0.2){msg='恰好相遇1次 (t='+tEq.toFixed(2)+'s)';}else{msg='追不上 (最小间距 '+(d0-dx).toFixed(1)+'m)';}"
        + "if(ca)ca.setAttribute('x','96');if(cb)cb.setAttribute('x',String(96+Math.min(360,d0*5.2)));"
        + "if(tit)tit.textContent='匀速追匀加速 (共速前面积差决定能否追上)';"
        + "}else if(md==='chase_accel'){var vB=0.6*v0;tEq=vB/a;dx=0.5*vB*vB/a;var xE=px(tEq),yE=py(vB),xEnd=px(tMax),yAEnd=py(a*tMax);"
        + "if(la){la.setAttribute('x1','86');la.setAttribute('y1','228');la.setAttribute('x2',xEnd.toFixed(1));la.setAttribute('y2',yAEnd.toFixed(1));}"
        + "if(lb){lb.setAttribute('x1','86');lb.setAttribute('y1',yE.toFixed(1));lb.setAttribute('x2',xEnd.toFixed(1));lb.setAttribute('y2',yE.toFixed(1));lb.style.display='inline';}"
        + "if(shd)shd.setAttribute('points','86,228 86,'+yE.toFixed(1)+' '+xE.toFixed(1)+','+yE.toFixed(1));"
        + "if(teq){teq.setAttribute('x1',xE.toFixed(1));teq.setAttribute('x2',xE.toFixed(1));}"
        + "if(dot){dot.setAttribute('cx',xE.toFixed(1));dot.setAttribute('cy',yE.toFixed(1));}"
        + "if(teql){teql.setAttribute('x',xE.toFixed(1));teql.textContent='最远 t='+tEq.toFixed(1)+'s';}"
        + "var tHit=(vB+Math.sqrt(vB*vB+2*a*d0))/a;msg='必追上 t='+tHit.toFixed(2)+'s (dₘₐₓ='+(d0+dx).toFixed(1)+'m)';"
        + "if(ca)ca.setAttribute('x','96');if(cb)cb.setAttribute('x',String(96+Math.min(360,d0*5.2)));"
        + "if(tit)tit.textContent='匀加速追匀速 (共速时距离达最大)';"
        + "}else{var tStop=v0/a;tEq=tStop;dx=v0*v0/(2*a);var xS=px(tStop),y0=py(v0);"
        + "if(la){la.setAttribute('x1','86');la.setAttribute('y1',y0.toFixed(1));la.setAttribute('x2',xS.toFixed(1));la.setAttribute('y2','228');}"
        + "if(lb)lb.style.display='none';"
        + "if(shd)shd.setAttribute('points','86,228 86,'+y0.toFixed(1)+' '+xS.toFixed(1)+',228');"
        + "if(teq){teq.setAttribute('x1',xS.toFixed(1));teq.setAttribute('x2',xS.toFixed(1));}"
        + "if(dot){dot.setAttribute('cx',xS.toFixed(1));dot.setAttribute('cy','228');}"
        + "if(teql){teql.setAttribute('x',xS.toFixed(1));teql.textContent='停止 t='+tStop.toFixed(1)+'s';}"
        + "msg=dx>d0?'刹车距离 '+dx.toFixed(1)+'m > d₀ (碰撞!)':'安全停下 x='+dx.toFixed(1)+'m ≤ d₀';"
        + "if(ca)ca.setAttribute('x',String(96+Math.min(340,dx*4.5)));if(cb)cb.setAttribute('x',String(96+Math.min(380,d0*4.5)));"
        + "if(tit)tit.textContent='刹车时间陷阱 (t ≥ v₀/a 后 v=0 锁定)';}"
        + "if(rdl)rdl.textContent='d₀='+d0.toFixed(0)+'m | '+msg;"
        + "if(ft)ft.textContent=msg;"
        + "if(k1)k1.textContent=(md==='brake_trap'?'刹车时间 t停 = ':'共速时刻 t共 = ')+tEq.toFixed(2)+' s';"
        + "if(k2)k2.textContent=(md==='brake_trap'?'最大刹车位移 x = ':'面积差 Δx = ')+dx.toFixed(1)+' m';"
        + "if(k3)k3.textContent='判据: '+msg;}"
        + "_bs('kcv-mode',upd);"
        + "[sv,sa,sd].forEach(function(el){if(el){el.addEventListener('input',upd);el.addEventListener('change',upd);}});"
        + f"if(rst)rst.addEventListener('click',function(){{_ss('kcv-mode',{_js_str(mode)});"
        + f"if(sv)sv.value='{v0}';if(sa)sa.value='{a}';if(sd)sd.value='{d0}';upd();}});"
        + "upd();})();"
    )
    return _doc(register="instrument", title="追及相遇 v-t 面积差与刹车时间陷阱仪", subtitle="定量计算共速最值、追及次数判别与刹车 t停 截断位移", body_html=body, script_js=js)


def _build_phys_thermo_pv_ideal_gas(params: dict[str, Any]) -> str:
    process = _safe_str(params.get("process"), "isotherm")
    if process not in ("isotherm", "isobar", "isochore", "adiabatic", "carnot"):
        process = "isotherm"
    t_k = _safe_int(params.get("t_k"), 300, lo=200, hi=600)
    v_ratio = _safe_float(params.get("v_ratio"), 2.0, 0.5, 3.0)

    seg_proc = _seg_group(
        "tpv-proc",
        "选择理想气体热力学过程",
        [("isotherm", "等温"), ("isobar", "等压"), ("isochore", "等容"), ("adiabatic", "绝热"), ("carnot", "卡诺循环")],
        process,
    )
    body = f"""<section class="ctrl-bar">
  {seg_proc}
  {_slider("tpv-tk", "初温 T₁", "tpv-tv", f"{t_k} K", 200, 600, t_k, "调节热力学温度 T1", step=10)}
  {_slider("tpv-vr", "终初比 V₂/V₁", "tpv-vrv", f"{v_ratio:.2f}", 0.5, 3.0, v_ratio, "调节体积或压强变化比", step=0.1)}
  <button type="button" id="tpv-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <span class="lk-kpi" id="tpv-k1">内能变化 ΔU = 0 J</span>
  <span class="lk-kpi" id="tpv-k2">气体对外做功 W = 1728 J</span>
  <span class="lk-kpi" id="tpv-k3">吸放热 Q = +1728 J (吸热)</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="理想气体p-V状态图、做功面积与热力学第一定律能量柱">
      <title>理想气体 p-V 过程与热力学第一定律实验室</title>
      <desc>交互展示等温、等压、等容、绝热与卡诺循环的 p-V 曲线面积及 ΔU、W、Q 能量守恒</desc>
      {_defs_4layer_extra("tpv", 640, 400, '<clipPath id="tpv-clip"><rect x="44" y="48" width="552" height="270" rx="6"/></clipPath>')}
      <g clip-path="url(#tpv-clip)">
        <rect x="48" y="54" width="358" height="258" rx="8" fill="var(--bg)" fill-opacity="0.72" stroke="var(--border-bright)" stroke-width="1.2"/>
        <rect x="422" y="54" width="170" height="258" rx="8" fill="var(--bg)" fill-opacity="0.72" stroke="var(--border-bright)" stroke-width="1.2"/>
        <line x1="82" y1="286" x2="386" y2="286" stroke="var(--border-bright)" stroke-width="1.5" marker-end="url(#tpv-ah-t)"/>
        <line x1="82" y1="286" x2="82" y2="74" stroke="var(--border-bright)" stroke-width="1.5" marker-end="url(#tpv-ah-t)"/>
        <path id="tpv-iso" d="" fill="none" stroke="var(--info)" stroke-dasharray="4 3" stroke-width="1.4"/>
        <path id="tpv-work" d="" fill="url(#tpv-wash-a)" stroke="none"/>
        <path id="tpv-path" d="" fill="none" stroke="var(--accent)" stroke-width="2.8"/>
        <circle id="tpv-p1" cx="150" cy="180" r="5" fill="var(--info)" stroke="var(--surface)" stroke-width="1.5"/>
        <circle id="tpv-p2" cx="250" cy="210" r="5" fill="var(--accent)" stroke="var(--surface)" stroke-width="1.5"/>
        <line x1="436" y1="216" x2="578" y2="216" stroke="var(--border-bright)" stroke-width="1.4"/>
        <rect id="tpv-bu" x="448" y="176" width="30" height="40" rx="3" fill="url(#tpv-wash-i)" stroke="var(--info)" stroke-width="1.6"/>
        <rect id="tpv-bq" x="492" y="156" width="30" height="60" rx="3" fill="url(#tpv-wash-o)" stroke="var(--ok)" stroke-width="1.6"/>
        <rect id="tpv-bw" x="536" y="156" width="30" height="60" rx="3" fill="url(#tpv-wash-a)" stroke="var(--accent)" stroke-width="1.6"/>
      </g>
      <text class="th lk-halo" id="tpv-tit" x="227" y="76" text-anchor="middle">p-V 曲线与做功面积</text>
      <text class="th lk-halo" x="507" y="76" text-anchor="middle">第一定律能量柱</text>
      <text class="ts lk-halo" x="463" y="294" text-anchor="middle">ΔU</text>
      <text class="ts lk-halo" x="507" y="294" text-anchor="middle">Q</text>
      <text class="ts lk-halo" x="551" y="294" text-anchor="middle">W<tspan dy="0.25em" font-size="0.72em">外</tspan></text>
      <text class="ve-el lk-halo" id="tpv-elbl" x="507" y="106" text-anchor="middle">Q = ΔU + W<tspan dy="0.25em" font-size="0.72em">外</tspan></text>
      <text class="ts lk-halo" id="tpv-foot" x="320" y="366" text-anchor="middle">人教版 ΔU = W内 + Q (W内 = -W外)</text>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span><i>p</i>-<i>V</i> 图像下方面积代表<strong>体积功 <i>W</i><sub>外</sub></strong>；人教版教材采用 <strong>&Delta;<i>U</i> = <i>W</i><sub>内</sub> + <i>Q</i></strong>（外界对气体做功 <i>W</i><sub>内</sub> = &minus;<i>W</i><sub>外</sub> 为正），与工科 <i>Q</i> = &Delta;<i>U</i> + <i>W</i><sub>外</sub> 完全等价。</figcaption>
  <ol class="ve-cap">
    <li>理想气体内能仅是温度 <i>T</i> 的函数（<i>&Delta;U</i> = 1.5<i>nR&Delta;T</i>）；等温膨胀温度不变故 <i>&Delta;U</i> = 0，吸热全部对外做功。</li>
    <li>等容过程体积不变故 <i>W</i> = 0，压强升高伴随温度升高与吸热；绝热膨胀 <i>Q</i> = 0，内能减小。</li>
    <li>卡诺循环由两条等温线与两条绝热线闭合组成，净功等于闭合环面积，理想热效率 &eta; = 1 - <i>T</i><sub>C</sub>/<i>T</i><sub>H</sub>。</li>
  </ol>
</figure>"""

    js = (
        "(function(){"
        + _JS_SEG_HELPER
        + "var stk=document.getElementById('tpv-tk'),svr=document.getElementById('tpv-vr'),"
        + "tv=document.getElementById('tpv-tv'),vrv=document.getElementById('tpv-vrv'),"
        + "k1=document.getElementById('tpv-k1'),k2=document.getElementById('tpv-k2'),k3=document.getElementById('tpv-k3'),"
        + "iso=document.getElementById('tpv-iso'),wrk=document.getElementById('tpv-work'),pth=document.getElementById('tpv-path'),"
        + "p1=document.getElementById('tpv-p1'),p2=document.getElementById('tpv-p2'),"
        + "bu=document.getElementById('tpv-bu'),bq=document.getElementById('tpv-bq'),bw=document.getElementById('tpv-bw'),"
        + "tit=document.getElementById('tpv-tit'),elbl=document.getElementById('tpv-elbl'),ft=document.getElementById('tpv-foot'),rst=document.getElementById('tpv-reset');"
        + "function setB(el,val,mx){if(!el)return;var h=Math.max(4,Math.min(90,Math.abs(val)/mx*84));"
        + "el.setAttribute('y',(val>=0?(216-h):216).toFixed(1));el.setAttribute('height',h.toFixed(1));}"
        + "function upd(){var pr=_gs('tpv-proc','isotherm'),T1=stk?+stk.value:300,r=svr?+svr.value:2.0;"
        + "if(tv)tv.textContent=T1+' K';if(vrv)vrv.textContent=r.toFixed(2);"
        + "var R=8.31,V1=1.0,P1=T1/300,V2=pr==='isochore'?V1:r,P2=P1,T2=T1,dU=0,W=0,Q=0;"
        + "var px=function(v){return 88+Math.min(1,Math.max(0,(v-0.2)/3.2))*288;},py=function(p){return 286-Math.min(1,Math.max(0,p/4.2))*196;};"
        + "var isoPts=[],wPts=[],cPts=[];"
        + "for(var i=0;i<=40;i++){var vx=0.4+2.8*i/40,pxi=P1*V1/vx;isoPts.push((i===0?'M':'L')+px(vx).toFixed(1)+' '+py(pxi).toFixed(1));}"
        + "if(pr==='isotherm'){P2=P1*V1/V2;T2=T1;dU=0;W=R*T1*Math.log(V2/V1);Q=W;"
        + "wPts.push('M'+px(V1).toFixed(1)+' 286');for(var i=0;i<=24;i++){var vx=V1+(V2-V1)*i/24,pxi=P1*V1/vx;cPts.push((i===0?'M':'L')+px(vx).toFixed(1)+' '+py(pxi).toFixed(1));wPts.push('L'+px(vx).toFixed(1)+' '+py(pxi).toFixed(1));}wPts.push('L'+px(V2).toFixed(1)+' 286 Z');"
        + "}else if(pr==='isobar'){P2=P1;T2=T1*V2/V1;W=R*(T2-T1);dU=1.5*R*(T2-T1);Q=dU+W;"
        + "cPts=['M'+px(V1).toFixed(1)+' '+py(P1).toFixed(1),'L'+px(V2).toFixed(1)+' '+py(P2).toFixed(1)];"
        + "wPts=['M'+px(V1).toFixed(1)+' 286','L'+px(V1).toFixed(1)+' '+py(P1).toFixed(1),'L'+px(V2).toFixed(1)+' '+py(P2).toFixed(1),'L'+px(V2).toFixed(1)+' 286 Z'];"
        + "}else if(pr==='isochore'){P2=P1*r;T2=T1*r;W=0;dU=1.5*R*(T2-T1);Q=dU;"
        + "cPts=['M'+px(V1).toFixed(1)+' '+py(P1).toFixed(1),'L'+px(V1).toFixed(1)+' '+py(P2).toFixed(1)];"
        + "}else if(pr==='adiabatic'){P2=P1*Math.pow(V1/V2,5/3);T2=T1*Math.pow(V1/V2,2/3);Q=0;dU=1.5*R*(T2-T1);W=-dU;"
        + "wPts.push('M'+px(V1).toFixed(1)+' 286');for(var i=0;i<=24;i++){var vx=V1+(V2-V1)*i/24,pxi=P1*Math.pow(V1/vx,5/3);cPts.push((i===0?'M':'L')+px(vx).toFixed(1)+' '+py(pxi).toFixed(1));wPts.push('L'+px(vx).toFixed(1)+' '+py(pxi).toFixed(1));}wPts.push('L'+px(V2).toFixed(1)+' 286 Z');"
        + "}else{var tc=Math.max(150,T1/(1+0.45*Math.max(0.6,r))),eta=1-tc/T1,qh=R*T1*Math.log(Math.max(1.2,r));dU=0;W=eta*qh;Q=W;"
        + "var vA=0.8,vB=Math.min(2.2,vA*Math.max(1.3,r)),vC=vB*1.35,vD=vA*1.35;"
        + "cPts=['M'+px(vA).toFixed(1)+' '+py(P1/vA).toFixed(1),'L'+px(vB).toFixed(1)+' '+py(P1/vB).toFixed(1),'L'+px(vC).toFixed(1)+' '+py((P1/vB)*Math.pow(vB/vC,1.67)).toFixed(1),'L'+px(vD).toFixed(1)+' '+py((P1/vA)*Math.pow(vA/vD,1.67)).toFixed(1),'Z'];"
        + "wPts=cPts.slice();P2=P1/vB;V2=vB;V1=vA;P1=P1/vA;}"
        + "if(iso)iso.setAttribute('d',isoPts.join(' '));if(wrk)wrk.setAttribute('d',wPts.join(' '));if(pth)pth.setAttribute('d',cPts.join(' '));"
        + "if(p1){p1.setAttribute('cx',px(V1).toFixed(1));p1.setAttribute('cy',py(P1).toFixed(1));}"
        + "if(p2){p2.setAttribute('cx',px(V2).toFixed(1));p2.setAttribute('cy',py(P2).toFixed(1));}"
        + "var mxE=Math.max(1500,Math.abs(dU),Math.abs(Q),Math.abs(W));setB(bu,dU,mxE);setB(bq,Q,mxE);setB(bw,W,mxE);"
        + "var pName={isotherm:'等温',isobar:'等压',isochore:'等容',adiabatic:'绝热',carnot:'卡诺循环'}[pr]||pr;"
        + "if(tit)tit.textContent=pr==='carnot'?'卡诺循环 (闭合环面积 = 净功 W)':('p-V 曲线: '+pName+' (T₂='+T2.toFixed(0)+' K)');"
        + "if(elbl)elbl.textContent=pr==='carnot'?('效率 η = '+((W/Math.max(1,R*T1*Math.log(Math.max(1.2,r))))*100).toFixed(1)+'%'):'Q = ΔU + W外';"
        + "if(ft)ft.textContent='1 mol 单原子气体 | T₁='+T1+'K→T₂='+T2.toFixed(0)+'K | 人教版 W内='+(-W).toFixed(0)+' J';"
        + "if(k1)k1.textContent='内能 ΔU = '+dU.toFixed(0)+' J';"
        + "if(k2)k2.textContent='对外功 W外 = '+W.toFixed(0)+' J (人教 W内='+(-W).toFixed(0)+' J)';"
        + "if(k3)k3.textContent='吸放热 Q = '+Q.toFixed(0)+' J ('+(Q>1?'吸热':(Q<-1?'放热':'绝热'))+')';}"
        + "_bs('tpv-proc',upd);"
        + "[stk,svr].forEach(function(el){if(el){el.addEventListener('input',upd);el.addEventListener('change',upd);}});"
        + f"if(rst)rst.addEventListener('click',function(){{_ss('tpv-proc',{_js_str(process)});"
        + f"if(stk)stk.value='{t_k}';if(svr)svr.value='{v_ratio}';upd();}});"
        + "upd();})();"
    )
    return _doc(register="instrument", title="理想气体 p-V 过程与热力学第一定律实验室", subtitle="定量联动等温/等压/等容/绝热/卡诺循环 p-V 做功面积与 ΔU、W、Q 守恒", body_html=body, script_js=js)


def _build_phys_modern_photoelectric(params: dict[str, Any]) -> str:
    mode = _safe_str(params.get("mode"), "photoelectric")
    if mode not in ("photoelectric", "bohr", "decay"):
        mode = "photoelectric"
    freq = _safe_float(params.get("freq"), 7.5, 3.0, 12.0)
    metal = _safe_str(params.get("metal"), "Na")
    if metal not in ("Cs", "Na", "Zn", "Pt"):
        metal = "Na"
    n_upper = _safe_int(params.get("n_upper"), 4, lo=2, hi=6)

    seg_mode = _seg_group("mpe-mode", "选择近代物理模块", [("photoelectric", "光电效应 Ek-ν"), ("bohr", "玻尔氢能级跃迁"), ("decay", "半衰期指数衰变")], mode)
    seg_met = _seg_group("mpe-met", "选择金属阴极逸出功", [("Cs", "Cs (1.9eV)"), ("Na", "Na (2.3eV)"), ("Zn", "Zn (3.3eV)"), ("Pt", "Pt (5.6eV)")], metal)
    body = f"""<section class="ctrl-bar">
  {seg_mode}
  {seg_met}
  {_slider("mpe-freq", "频率 ν / 时间 t/T", "mpe-fv", f"{freq:.1f}", 3.0, 12.0, freq, "调节入射光频率或衰变时间", step=0.5)}
  {_slider("mpe-n", "高能级 n", "mpe-nv", f"n = {n_upper}", 2, 6, n_upper, "调节玻尔氢原子上能级 n")}
  <button type="button" id="mpe-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <span class="lk-kpi" id="mpe-k1">光子能量 hν = 3.10 eV</span>
  <span class="lk-kpi" id="mpe-k2">最大初动能 Ek = 0.80 eV (Uc=0.80 V)</span>
  <span class="lk-kpi" id="mpe-k3">跃迁谱线/剩余比: 6 条谱线</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="光电效应Ek-ν直线斜率h与玻尔能级及核衰变半衰期实验室">
      <title>光电效应、玻尔能级与原子核衰变仪</title>
      <desc>展示爱因斯坦光电效应方程平行直线、氢原子能级跃迁光子能量及半衰期指数衰减定律</desc>
      {_defs_4layer_extra("mpe", 640, 400, '<clipPath id="mpe-clip"><rect x="30" y="34" width="580" height="320" rx="6"/></clipPath>')}
      <g clip-path="url(#mpe-clip)">
        <rect x="44" y="54" width="248" height="260" rx="8" fill="var(--bg)" fill-opacity="0.72" stroke="var(--border-bright)" stroke-width="1.2"/>
        <rect x="308" y="54" width="288" height="260" rx="8" fill="var(--bg)" fill-opacity="0.72" stroke="var(--border-bright)" stroke-width="1.2"/>
        <g id="mpe-g-pe" data-s="1">
          <rect x="78" y="114" width="16" height="140" rx="4" fill="url(#mpe-wash-i)" stroke="var(--info)" stroke-width="2"/>
          <rect x="240" y="114" width="14" height="140" rx="4" fill="url(#mpe-wash-a)" stroke="var(--accent)" stroke-width="2"/>
          <line x1="154" y1="86" x2="96" y2="162" stroke="var(--warn)" stroke-width="2.6" marker-end="url(#mpe-ah-a)"/>
          <line id="mpe-ej" x1="100" y1="184" x2="234" y2="184" stroke="var(--ok)" stroke-width="2.2" stroke-dasharray="5 3" marker-end="url(#mpe-ah-o)"/>
          <line x1="340" y1="242" x2="574" y2="242" stroke="var(--border-bright)" stroke-width="1.5" marker-end="url(#mpe-ah-t)"/>
          <line x1="340" y1="292" x2="340" y2="86" stroke="var(--border-bright)" stroke-width="1.5" marker-end="url(#mpe-ah-t)"/>
          <line id="mpe-ekl" x1="340" y1="286" x2="554" y2="108" stroke="var(--accent)" stroke-width="2.6"/>
          <circle id="mpe-pedot" cx="460" cy="186" r="5.5" fill="var(--ok)" stroke="var(--surface)" stroke-width="1.6"/>
        </g>
        <g id="mpe-g-bohr" style="display:none" data-s="2">
          <g id="mpe-lvls"></g>
          <g id="mpe-spec"></g>
        </g>
        <g id="mpe-g-dec" style="display:none" data-s="3">
          <g id="mpe-nuc"></g>
          <line x1="340" y1="274" x2="574" y2="274" stroke="var(--border-bright)" stroke-width="1.5" marker-end="url(#mpe-ah-t)"/>
          <line x1="340" y1="274" x2="340" y2="86" stroke="var(--border-bright)" stroke-width="1.5" marker-end="url(#mpe-ah-t)"/>
          <path id="mpe-decp" d="" fill="none" stroke="var(--accent)" stroke-width="2.6"/>
          <circle id="mpe-decdot" cx="420" cy="180" r="5.5" fill="var(--info)" stroke="var(--surface)" stroke-width="1.6"/>
        </g>
      </g>
      <text class="th lk-halo" id="mpe-tit" x="320" y="42" text-anchor="middle">光电效应 E<tspan dy="0.25em" font-size="0.72em">k</tspan><tspan dy="-0.25em"> = hν - W</tspan><tspan dy="0.25em" font-size="0.72em">0</tspan><tspan dy="-0.25em"> (平行斜率 h)</tspan></text>
      <text class="ts lk-halo" id="mpe-llbl" x="168" y="302" text-anchor="middle">阴极金属 Na (W<tspan dy="0.25em" font-size="0.72em">0</tspan><tspan dy="-0.25em">=2.3 eV)</tspan></text>
      <text class="ts lk-halo" id="mpe-rlbl" x="452" y="304" text-anchor="middle">截止频率 ν<tspan dy="0.25em" font-size="0.72em">0</tspan><tspan dy="-0.25em"> 截距 -W</tspan><tspan dy="0.25em" font-size="0.72em">0</tspan></text>
      <text class="ts lk-halo" id="mpe-foot" x="320" y="366" text-anchor="middle">发生光电效应须频率 ν ≥ ν<tspan dy="0.25em" font-size="0.72em">0</tspan></text>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>爱因斯坦方程 <i>E</i><sub>k</sub> = <i>h&nu;</i> - <i>W</i><sub>0</sub> 图像斜率恒为普朗克常量 <i>h</i>；玻尔跃迁辐射光子种类数为 C(<i>n</i>, 2)；半衰期为统计规律，与温度压强无关。</figcaption>
  <ol class="ve-cap">
    <li>不同金属的 <i>E</i><sub>k</sub>-&nu; 直线互相平行，横截距为截止频率 &nu;<sub>0</sub> = <i>W</i><sub>0</sub>/<i>h</i>，遏止电压 <i>eU</i><sub>c</sub> = <i>E</i><sub>km</sub>。</li>
    <li>氢原子大量原子从第 <i>n</i> 能级向低能级跃迁最多释放 <i>n</i>(<i>n</i>-1)/2 种频率光子，最大能量为 <i>E</i><sub>n</sub> - <i>E</i><sub>1</sub>。</li>
    <li>经过时间 <i>t</i> 后未衰变原子核占比为 (1/2)<sup><i>t</i>/<i>T</i></sup>，衰变规律不受化学结合态或温度影响。</li>
  </ol>
</figure>"""

    js = (
        "(function(){"
        + _JS_SEG_HELPER
        + "var sfr=document.getElementById('mpe-freq'),sn=document.getElementById('mpe-n'),"
        + "fv=document.getElementById('mpe-fv'),nv=document.getElementById('mpe-nv'),"
        + "k1=document.getElementById('mpe-k1'),k2=document.getElementById('mpe-k2'),k3=document.getElementById('mpe-k3'),"
        + "gPe=document.getElementById('mpe-g-pe'),gBo=document.getElementById('mpe-g-bohr'),gDc=document.getElementById('mpe-g-dec'),"
        + "ej=document.getElementById('mpe-ej'),ekl=document.getElementById('mpe-ekl'),ped=document.getElementById('mpe-pedot'),"
        + "lvls=document.getElementById('mpe-lvls'),spec=document.getElementById('mpe-spec'),nuc=document.getElementById('mpe-nuc'),"
        + "decp=document.getElementById('mpe-decp'),decd=document.getElementById('mpe-decdot'),"
        + "tit=document.getElementById('mpe-tit'),ll=document.getElementById('mpe-llbl'),rl=document.getElementById('mpe-rlbl'),ft=document.getElementById('mpe-foot'),rst=document.getElementById('mpe-reset');"
        + "var NS=(document.querySelector('svg')||{}).namespaceURI||'';"
        + "function mk(t,at){var e=document.createElementNS(NS,t);for(var k in at)e.setAttribute(k,String(at[k]));return e;}"
        + "function clr(g){while(g&&g.firstChild)g.removeChild(g.firstChild);}"
        + "var WMAP={Cs:1.9,Na:2.3,Zn:3.3,Pt:5.6};"
        + "function upd(){var md=_gs('mpe-mode','photoelectric'),met=_gs('mpe-met','Na'),fr=sfr?+sfr.value:7.5,nu=sn?+sn.value:4;"
        + "if(fv)fv.textContent=md==='decay'?((fr/3).toFixed(1)+' T'):(fr.toFixed(1)+'×10¹⁴Hz');if(nv)nv.textContent='n = '+nu;"
        + "if(gPe)gPe.style.display=md==='photoelectric'?'inline':'none';if(gBo)gBo.style.display=md==='bohr'?'inline':'none';if(gDc)gDc.style.display=md==='decay'?'inline':'none';"
        + "var w0=WMAP[met]||2.3,hv=0.4136*fr,ek=Math.max(0,hv-w0),nu0=w0/0.4136;"
        + "if(md==='photoelectric'){var ok=hv>=w0;"
        + "if(ej)ej.style.display=ok?'inline':'none';"
        + "var pxF=function(f){return 340+(f/14)*224;},pyE=function(e){return 242-e*28;};"
        + "if(ekl){ekl.setAttribute('x1',pxF(nu0).toFixed(1));ekl.setAttribute('y1','242');ekl.setAttribute('x2',pxF(13.5).toFixed(1));ekl.setAttribute('y2',pyE(0.4136*13.5-w0).toFixed(1));}"
        + "if(ped){ped.setAttribute('cx',pxF(fr).toFixed(1));ped.setAttribute('cy',pyE(ek).toFixed(1));ped.setAttribute('fill',ok?'var(--ok)':'var(--risk)');}"
        + "if(tit)tit.textContent='光电效应 Ek = hν - W₀ (平行斜率 h)';if(ll)ll.textContent=met+' 阴极 (W₀='+w0.toFixed(1)+'eV, ν₀='+nu0.toFixed(1)+')';"
        + "if(rl)rl.textContent=ok?('出射! Uc='+ek.toFixed(2)+' V'):'未达截止频率 ν < ν₀';if(ft)ft.textContent='增加光强仅增光电流，不改最大初动能 Ek';"
        + "if(k1)k1.textContent='光子能量 hν = '+hv.toFixed(2)+' eV';if(k2)k2.textContent='Ek = '+ek.toFixed(2)+' eV (Uc='+ek.toFixed(2)+' V)';if(k3)k3.textContent=ok?'发生光电效应':'未发生光电效应';"
        + "}else if(md==='bohr'){clr(lvls);clr(spec);"
        + "var bohrY=[0,284,222,182,148,118,90];"
        + "for(var k=1;k<=6;k++){var ekv=-13.6/(k*k),yy=bohrY[k];"
        + "lvls.appendChild(mk('line',{x1:64,y1:yy.toFixed(1),x2:266,y2:yy.toFixed(1),stroke:k===nu?'var(--accent)':'var(--border-bright)','stroke-width':k===nu?'2.6':'1.4'}));"
        + "var lb=mk('text',{x:70,y:(yy-4).toFixed(1),class:'ts'});lb.textContent='n='+k+' ('+ekv.toFixed(2)+'eV)';lvls.appendChild(lb);}"
        + "var lines=nu*(nu-1)/2,dE=-13.6/(nu*nu)+13.6;"
        + "var yTop=bohrY[nu]||90;"
        + "lvls.appendChild(mk('line',{x1:220,y1:yTop.toFixed(1),x2:220,y2:'284',stroke:'var(--accent)','stroke-width':'2.2','marker-end':'url(#mpe-ah-a)'}));"
        + "for(var a=2;a<=nu;a++){for(var b=1;b<a;b++){var ePh=-13.6/(a*a)+13.6/(b*b),sx=326+(ePh/13.6)*248;"
        + "spec.appendChild(mk('line',{x1:sx.toFixed(1),y1:92,x2:sx.toFixed(1),y2:250,stroke:b===1?'var(--info)':'var(--accent)','stroke-width':'2'}));}}"
        + "if(tit)tit.textContent='玻尔氢原子能级跃迁 (n='+nu+' → 低能级)';if(ll)ll.textContent='最大跃迁光子 ΔE='+dE.toFixed(2)+' eV';if(rl)rl.textContent='发射谱线数 C(n,2) = '+lines+' 条';if(ft)ft.textContent='高能级向低能级跃迁辐射光子 hν = Eₘ - Eₙ';"
        + "if(k1)k1.textContent='上能级 E'+nu+' = '+(-13.6/(nu*nu)).toFixed(2)+' eV';if(k2)k2.textContent='最大光子 ΔE = '+dE.toFixed(2)+' eV';if(k3)k3.textContent='最多产生 '+lines+' 种频率光子';"
        + "}else{clr(nuc);var kHalf=fr/3,rem=Math.pow(0.5,kHalf),alive=Math.round(16*rem);"
        + "for(var i=0;i<16;i++){var cx=88+(i%4)*46,cy=108+Math.floor(i/4)*42;"
        + "nuc.appendChild(mk('circle',{cx:cx,cy:cy,r:'11',fill:i<alive?'url(#mpe-wash-a)':'var(--surface)',stroke:i<alive?'var(--accent)':'var(--border-bright)','stroke-width':'1.6'}));}"
        + "var dp=[];for(var j=0;j<=40;j++){var tj=4*j/40,rj=Math.pow(0.5,tj);dp.push((j===0?'M':'L')+(344+tj/4*220).toFixed(1)+' '+(274-rj*170).toFixed(1));}"
        + "if(decp)decp.setAttribute('d',dp.join(' '));if(decd){decd.setAttribute('cx',(344+kHalf/4*220).toFixed(1));decd.setAttribute('cy',(274-rem*170).toFixed(1));}"
        + "if(tit)tit.textContent='原子核半衰期指数衰变 N = N₀(1/2)ᵏ';if(ll)ll.textContent='剩余未衰变核 '+alive+'/16 ('+(rem*100).toFixed(1)+'%)';if(rl)rl.textContent='t = '+kHalf.toFixed(1)+' T 半衰期';if(ft)ft.textContent='半衰期仅由核内部因素决定，与温度压强无关';"
        + "if(k1)k1.textContent='经历时间 t = '+kHalf.toFixed(2)+' T';if(k2)k2.textContent='剩余比例 = '+(rem*100).toFixed(1)+'%';if(k3)k3.textContent='已衰变比例 = '+((1-rem)*100).toFixed(1)+'%';}}"
        + "_bs('mpe-mode',upd);_bs('mpe-met',upd);"
        + "[sfr,sn].forEach(function(el){if(el){el.addEventListener('input',upd);el.addEventListener('change',upd);}});"
        + f"if(rst)rst.addEventListener('click',function(){{_ss('mpe-mode',{_js_str(mode)});_ss('mpe-met',{_js_str(metal)});"
        + f"if(sfr)sfr.value='{freq}';if(sn)sn.value='{n_upper}';upd();}});"
        + "upd();})();"
    )
    return _doc(register="blueprint", title="光电效应、玻尔能级与原子核半衰期实验室", subtitle="联动截止频率与平行斜率 h、氢能级跃迁谱线数 C(n,2) 及指数衰变规律", body_html=body, script_js=js)


def _build_phys_wheatstone_halfdeflect(params: dict[str, Any]) -> str:
    mode = _safe_str(params.get("mode"), "half_deflect")
    if mode not in ("half_deflect", "wheatstone", "ohmmeter"):
        mode = "half_deflect"
    r_var = _safe_float(params.get("r_var"), 100.0, 10.0, 200.0)
    r_x = _safe_float(params.get("r_x"), 100.0, 10.0, 200.0)
    e_volt = _safe_float(params.get("e_volt"), 3.0, 1.5, 6.0)

    seg_mode = _seg_group("whd-mode", "选择电学实验测电阻模式", [("half_deflect", "半偏法误差分析"), ("wheatstone", "惠斯通电桥平衡"), ("ohmmeter", "欧姆表与中值电阻")], mode)
    body = f"""<section class="ctrl-bar">
  {seg_mode}
  {_slider("whd-rv", "电阻箱 R'/RΩ", "whd-rvv", f"{r_var:.0f} Ω", 10.0, 200.0, r_var, "调节电阻箱或欧姆表中值电阻", step=5.0)}
  {_slider("whd-rx", "待测/真值 Rₓ", "whd-rxv", f"{r_x:.0f} Ω", 10.0, 200.0, r_x, "调节待测电阻 Rₓ 或表头真值", step=5.0)}
  {_slider("whd-ev", "电源电动势 E", "whd-evv", f"{e_volt:.1f} V", 1.5, 6.0, e_volt, "调节电源电动势 E", step=0.5)}
  <button type="button" id="whd-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <span class="lk-kpi" id="whd-k1">测量值 R<sub>测</sub> = 96.7 Ω</span>
  <span class="lk-kpi" id="whd-k2">系统误差: 偏小 -3.33%</span>
  <span class="lk-kpi" id="whd-k3">表针偏角: 50.0% 满偏</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="半偏法系统误差、惠斯通电桥平衡与多用电表欧姆档中值刻度仪">
      <title>半偏法、惠斯通电桥与欧姆表中值电阻仪</title>
      <desc>定量解析半偏法总电阻减小导致 R测 偏小、电桥 R₁·Rₓ=R₂·R₃ 平衡条件及欧姆表非线性中值刻度</desc>
      {_defs_4layer_extra("whd", 640, 400, '<clipPath id="whd-clip"><rect x="30" y="34" width="580" height="320" rx="6"/></clipPath>')}
      <g clip-path="url(#whd-clip)">
        <rect x="44" y="54" width="292" height="260" rx="8" fill="var(--bg)" fill-opacity="0.72" stroke="var(--border-bright)" stroke-width="1.2"/>
        <rect x="354" y="54" width="242" height="260" rx="8" fill="var(--bg)" fill-opacity="0.72" stroke="var(--border-bright)" stroke-width="1.2"/>
        <g id="whd-g-ckt" data-s="1">
          <rect x="76" y="106" width="228" height="150" rx="6" fill="none" stroke="var(--text)" stroke-width="2"/>
          <line id="whd-diag" x1="190" y1="106" x2="190" y2="161" stroke="var(--accent)" stroke-width="2.2"/>
          <line x1="190" y1="201" x2="190" y2="256" stroke="var(--accent)" stroke-width="2.2"/>
          <rect x="110" y="94" width="48" height="24" rx="4" fill="var(--surface)" stroke="var(--info)" stroke-width="1.8"/>
          <rect x="222" y="94" width="48" height="24" rx="4" fill="var(--surface)" stroke="var(--accent)" stroke-width="1.8"/>
          <circle cx="190" cy="181" r="20" fill="var(--surface)" stroke="var(--ok)" stroke-width="2"/>
        </g>
        <g id="whd-g-dial" data-s="2">
          <path d="M394 214 A80 80 0 0 1 554 214" fill="none" stroke="var(--border-bright)" stroke-width="6" stroke-linecap="round"/>
          <line id="whd-needle" x1="474" y1="214" x2="474" y2="142" stroke="var(--accent)" stroke-width="3" stroke-linecap="round"/>
          <circle cx="474" cy="214" r="6" fill="var(--accent)"/>
          <rect id="whd-bar" x="394" y="254" width="100" height="18" rx="4" fill="url(#whd-wash-i)" stroke="var(--info)" stroke-width="1.5"/>
        </g>
      </g>
      <text class="th lk-halo" id="whd-tit" x="320" y="42" text-anchor="middle">半偏法测表头内阻 (R<tspan dy="0.25em" font-size="0.72em">测</tspan><tspan dy="-0.25em"> &lt; R</tspan><tspan dy="0.25em" font-size="0.72em">真</tspan><tspan dy="-0.25em">)</tspan></text>
      <text class="ts lk-halo" id="whd-c1" x="134" y="84" text-anchor="middle">R<tspan dy="0.25em" font-size="0.72em">1</tspan></text>
      <text class="ts lk-halo" id="whd-c2" x="246" y="84" text-anchor="middle">R'/Rx</text>
      <text class="th lk-halo" id="whd-cg" x="190" y="186" text-anchor="middle">G</text>
      <text class="ve-el lk-halo" id="whd-dlbl" x="474" y="112" text-anchor="middle">偏转角 θ = 50%</text>
      <text class="ts lk-halo" id="whd-blbl" x="474" y="292" text-anchor="middle">误差/失衡度量</text>
      <text class="ts lk-halo" id="whd-foot" x="320" y="366" text-anchor="middle">增大 E 与 R<tspan dy="0.25em" font-size="0.72em">1</tspan><tspan dy="-0.25em"> 可减小半偏系统误差</tspan></text>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>半偏法闭合 S<sub>2</sub> 后总电阻减小、干路电流增大，故流过 <i>R</i>' 电流大于半偏值，<strong><i>R</i><sub>测</sub> 恒偏小</strong>；电桥平衡时 <i>I</i><sub>G</sub> = 0 与表头内阻无关。</figcaption>
  <ol class="ve-cap">
    <li>半偏法测电流表内阻应使 <i>R</i><sub>1</sub> 远大于 <i>R</i><sub>g</sub>（选用高电动势 <i>E</i>）。</li>
    <li>惠斯通电桥平衡条件：对臂乘积相等 <i>R</i><sub>1</sub>&middot;<i>R</i><sub>x</sub> = <i>R</i><sub>2</sub>&middot;<i>R</i><sub>3</sub>，灵敏电流计示零可消除电表内阻误差。</li>
    <li>欧姆表满偏电流 <i>I</i><sub>g</sub> = <i>E</i>/<i>R</i><sub>内</sub>，当待测电阻 <i>R</i><sub>x</sub> = <i>R</i><sub>内</sub> 时指针恰好指在表盘正中央（中值电阻）。</li>
  </ol>
</figure>"""

    js = (
        "(function(){"
        + _JS_SEG_HELPER
        + "var srv=document.getElementById('whd-rv'),srx=document.getElementById('whd-rx'),sev=document.getElementById('whd-ev'),"
        + "rvv=document.getElementById('whd-rvv'),rxv=document.getElementById('whd-rxv'),evv=document.getElementById('whd-evv'),"
        + "k1=document.getElementById('whd-k1'),k2=document.getElementById('whd-k2'),k3=document.getElementById('whd-k3'),"
        + "ndl=document.getElementById('whd-needle'),bar=document.getElementById('whd-bar'),"
        + "c1=document.getElementById('whd-c1'),c2=document.getElementById('whd-c2'),cg=document.getElementById('whd-cg'),"
        + "dlbl=document.getElementById('whd-dlbl'),blbl=document.getElementById('whd-blbl'),tit=document.getElementById('whd-tit'),ft=document.getElementById('whd-foot'),rst=document.getElementById('whd-reset');"
        + "function upd(){var md=_gs('whd-mode','half_deflect'),rv=srv?+srv.value:100,rx=srx?+srx.value:100,ev=sev?+sev.value:3.0;"
        + "if(rvv)rvv.textContent=rv.toFixed(0)+' Ω';if(rxv)rxv.textContent=rx.toFixed(0)+' Ω';if(evv)evv.textContent=ev.toFixed(1)+' V';"
        + "var frac=0.5,errPct=0;"
        # Exact Kirchhoff solution for parallel half-deflection (Ig = E / (R1 + Rg), here Ig = 1 mA => R1 = 1000*E - Rg):
        # Closing S2 puts R2 in parallel with Rg: I_galv = [E / (R1 + R2*Rg/(R2+Rg))] * [R2/(R2+Rg)] = 0.5 * E/(R1+Rg)
        # => 2*R2*(R1+Rg) = R1*R2 + R1*Rg + R2*Rg => R2*(R1+Rg) = R1*Rg => R_meas = (R1 * Rg) / (R1 + Rg).
        + "if(md==='half_deflect'){var r1=ev*1000-rx,rMeas=(r1*rx)/(r1+rx);errPct=(rMeas-rx)/rx*100;frac=((r1+rx)*rv)/(r1*(rv+rx)+rv*rx);frac=Math.max(0.05,Math.min(0.95,frac));"
        + "if(c1)c1.textContent='R₁='+r1.toFixed(0)+'Ω';if(c2)c2.textContent='R′='+rv.toFixed(0)+'Ω';if(cg)cg.textContent='G';"
        + "if(tit)tit.textContent='半偏法测电流表内阻 (R测 < R真)';if(dlbl)dlbl.textContent='表针偏转 '+(frac*100).toFixed(1)+'%';"
        + "if(blbl)blbl.textContent='系统误差 '+errPct.toFixed(2)+'% (偏小)';if(ft)ft.textContent='电动势 E 越大 → R₁ 越大 → 偏小误差越小';"
        + "if(k1)k1.textContent='半偏实测 R测 = '+rMeas.toFixed(1)+' Ω (真 '+rx.toFixed(0)+' Ω)';if(k2)k2.textContent='系统误差: '+errPct.toFixed(2)+'% (恒偏小)';if(k3)k3.textContent='表针偏角: '+(frac*100).toFixed(1)+'% 满偏';"
        + "}else if(md==='wheatstone'){var diff=(rx-rv)/(rx+rv+1);frac=0.5+0.45*diff;frac=Math.max(0.05,Math.min(0.95,frac));"
        + "var bal=Math.abs(rx-rv)<1e-3;"
        + "if(c1)c1.textContent='R₃='+rv.toFixed(0)+'Ω';if(c2)c2.textContent='Rx='+rx.toFixed(0)+'Ω';if(cg)cg.textContent=bal?'0':'G';"
        + "if(tit)tit.textContent='惠斯通电桥 (R₁·Rx = R₂·R₃ 时平衡)';if(dlbl)dlbl.textContent=bal?'电桥平衡 IG = 0!':('桥臂偏差 Δ='+(rx-rv).toFixed(0)+' Ω');"
        + "if(blbl)blbl.textContent=bal?'精准平衡 (零误差)':'灵敏计偏转 (需调 R₃=Rx)';if(ft)ft.textContent='对臂乘积相等 R₁·Rx = R₂·R₃ 时电流计示数为零';"
        + "if(k1)k1.textContent='比对臂 R₃='+rv.toFixed(0)+' Ω vs Rx='+rx.toFixed(0)+' Ω';if(k2)k2.textContent=bal?'电桥状态: 精准平衡':'电桥状态: 失衡 ΔR='+(rx-rv).toFixed(0)+' Ω';if(k3)k3.textContent='电流计偏角: '+((frac-0.5)*180).toFixed(1)+'°';"
        + "}else{frac=rv/(rv+rx);var curI=ev/(rv+rx)*1000;"
        + "if(c1)c1.textContent='R内='+rv.toFixed(0)+'Ω';if(c2)c2.textContent='Rx='+rx.toFixed(0)+'Ω';if(cg)cg.textContent='Ω';"
        + "if(tit)tit.textContent='多用电表欧姆档 (Rx = R内 时居中偏转)';if(dlbl)dlbl.textContent='指针偏角 '+(frac*100).toFixed(1)+'% (右密左疏)';"
        + "if(blbl)blbl.textContent='电流 I = '+curI.toFixed(1)+' mA';if(ft)ft.textContent='中值电阻 R中 = R内 = '+rv.toFixed(0)+' Ω (左∞右0)';"
        + "if(k1)k1.textContent='中值电阻 R中 = '+rv.toFixed(0)+' Ω';if(k2)k2.textContent='待测电阻 Rx = '+rx.toFixed(0)+' Ω';if(k3)k3.textContent='表针偏角: '+(frac*100).toFixed(1)+'% 满偏';}"
        + "var ang=Math.PI*(1-frac),nx=474+72*Math.cos(ang),ny=214-72*Math.sin(ang);"
        + "if(ndl){ndl.setAttribute('x2',nx.toFixed(1));ndl.setAttribute('y2',ny.toFixed(1));}"
        + "if(bar)bar.setAttribute('width',Math.max(10,Math.min(160,frac*160)).toFixed(1));}"
        + "_bs('whd-mode',upd);"
        + "[srv,srx,sev].forEach(function(el){if(el){el.addEventListener('input',upd);el.addEventListener('change',upd);}});"
        + f"if(rst)rst.addEventListener('click',function(){{_ss('whd-mode',{_js_str(mode)});"
        + f"if(srv)srv.value='{r_var}';if(srx)srx.value='{r_x}';if(sev)sev.value='{e_volt}';upd();}});"
        + "upd();})();"
    )
    return _doc(register="instrument", title="半偏法、惠斯通电桥与欧姆表中值电阻仪", subtitle="定量解析半偏法系统误差、电桥平衡条件 R₁·Rₓ=R₂·R₃ 与欧姆档中值刻度", body_html=body, script_js=js)


def build_h_phys_g6_builders() -> dict[str, Callable[[dict[str, Any]], str]]:
    return {
        "phys_connected_pulley_sys_v1": _build_phys_connected_pulley_sys,
        "phys_kinematics_chase_vt_v1": _build_phys_kinematics_chase_vt,
        "phys_thermo_pv_ideal_gas_v1": _build_phys_thermo_pv_ideal_gas,
        "phys_modern_photoelectric_v1": _build_phys_modern_photoelectric,
        "phys_wheatstone_halfdeflect_v1": _build_phys_wheatstone_halfdeflect,
    }


__all__ = ["H_PHYS_G6_TEMPLATE_IDS", "build_h_phys_g6_builders"]
