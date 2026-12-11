"""Junior High Physics Batch G6 Kit v2 interactive template builders (2 templates).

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

J_PHYS_G6_TEMPLATE_IDS: tuple[str, ...] = (
    "phys_j_vernier_density_v1",
    "phys_j_sound_oscilloscope_v1",
)


def _build_phys_j_vernier_density(params: dict[str, Any]) -> str:
    mode = _safe_str(params.get("mode"), "density_cyl")
    if mode not in ("density_cyl", "balance_rider", "ruler_est"):
        mode = "density_cyl"
    mass_g = _safe_float(params.get("mass_g"), 54.0, 10.0, 120.0)
    v1_ml = _safe_int(params.get("v1_ml"), 30, lo=20, hi=50)
    v2_ml = _safe_int(params.get("v2_ml"), 50, lo=30, hi=95)

    seg_mode = _seg_group(
        "jvd-mode",
        "选择测量与密度实验模块",
        [
            ("density_cyl", "量筒测密度 ρ=m/V"),
            ("balance_rider", "天平游码读数"),
            ("ruler_est", "刻度尺估读"),
        ],
        mode,
    )
    body = f"""<section class="ctrl-bar">
  {seg_mode}
  {_slider("jvd-m", "物体质量 m", "jvd-mv", f"{mass_g:.1f} g", 10.0, 120.0, mass_g, "调节物体质量 m", step=1.0)}
  {_slider("jvd-v1", "初液面 V₁", "jvd-v1v", f"{v1_ml} mL", 20, 50, v1_ml, "调节量筒初体积 V1")}
  {_slider("jvd-v2", "末液面 V₂", "jvd-v2v", f"{v2_ml} mL", 30, 95, v2_ml, "调节放入物体后体积 V2")}
  <button type="button" id="jvd-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <span class="lk-kpi" id="jvd-k1">排开体积 ΔV = 20 cm³</span>
  <span class="lk-kpi" id="jvd-k2">密度 ρ = 2.70 g/cm³</span>
  <span class="lk-kpi" id="jvd-k3">沉浮判据: 下沉 (ρ &gt; 1.0)</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="量筒排水测密度、托盘天平游码读数与刻度尺估读台">
      <title>质量密度测量与刻度尺估读仪</title>
      <desc>同步展示量筒凹液面平视与沉浮判据、天平左物右码及游码左侧读数、刻度尺估读到分度值下一位</desc>
      {_defs_4layer_extra("jvd", 640, 400, '<clipPath id="jvd-clip"><rect x="28" y="34" width="584" height="328" rx="6"/></clipPath>')}
      <g clip-path="url(#jvd-clip)">
        <g id="jvd-g-den" data-s="1">
          <rect x="52" y="64" width="246" height="254" rx="8" fill="var(--bg)" fill-opacity="0.72" stroke="var(--border-bright)" stroke-width="1.2"/>
          <rect x="108" y="96" width="54" height="194" rx="4" fill="var(--surface)" stroke="var(--text)" stroke-width="2"/>
          <rect x="198" y="96" width="54" height="194" rx="4" fill="var(--surface)" stroke="var(--text)" stroke-width="2"/>
          <rect id="jvd-liq1" x="110" y="210" width="50" height="78" rx="2" fill="url(#jvd-wash-i)"/>
          <rect id="jvd-liq2" x="200" y="170" width="50" height="118" rx="2" fill="url(#jvd-wash-i)"/>
          <rect id="jvd-obj" x="212" y="254" width="26" height="24" rx="4" fill="url(#jvd-wash-a)" stroke="var(--accent)" stroke-width="2"/>
          <line id="jvd-eye1" x1="88" y1="210" x2="170" y2="210" stroke="var(--info)" stroke-dasharray="4 3" stroke-width="1.5"/>
          <line id="jvd-eye2" x1="178" y1="170" x2="264" y2="170" stroke="var(--accent)" stroke-dasharray="4 3" stroke-width="1.5"/>
          <rect x="322" y="64" width="276" height="254" rx="8" fill="var(--bg)" fill-opacity="0.72" stroke="var(--border-bright)" stroke-width="1.2"/>
          <rect id="jvd-rho-bar" x="356" y="148" width="120" height="26" rx="4" fill="url(#jvd-wash-a)" stroke="var(--accent)" stroke-width="1.8"/>
          <line x1="356" y1="196" x2="560" y2="196" stroke="var(--border-bright)" stroke-width="1.4"/>
          <line x1="404" y1="126" x2="404" y2="206" stroke="var(--info)" stroke-dasharray="4 3" stroke-width="1.8"/>
        </g>
        <g id="jvd-g-bal" style="display:none" data-s="2">
          <rect x="52" y="64" width="536" height="254" rx="8" fill="var(--bg)" fill-opacity="0.72" stroke="var(--border-bright)" stroke-width="1.2"/>
          <polygon points="304,264 336,264 320,214" fill="var(--text)"/>
          <line id="jvd-beam" x1="120" y1="214" x2="520" y2="214" stroke="var(--text)" stroke-width="3.2"/>
          <rect x="118" y="176" width="90" height="10" rx="3" fill="var(--surface)" stroke="var(--text)" stroke-width="1.8"/>
          <rect x="432" y="176" width="90" height="10" rx="3" fill="url(#jvd-wash-i)" stroke="var(--info)" stroke-width="1.8"/>
          <rect x="144" y="144" width="38" height="32" rx="4" fill="url(#jvd-wash-a)" stroke="var(--accent)" stroke-width="1.8"/>
          <rect x="160" y="272" width="320" height="24" rx="4" fill="var(--surface)" stroke="var(--border-bright)" stroke-width="1.5"/>
          <rect id="jvd-rider" x="224" y="268" width="18" height="32" rx="3" fill="url(#jvd-wash-a)" stroke="var(--accent)" stroke-width="2"/>
        </g>
        <g id="jvd-g-rul" style="display:none" data-s="3">
          <rect x="52" y="64" width="536" height="254" rx="8" fill="var(--bg)" fill-opacity="0.72" stroke="var(--border-bright)" stroke-width="1.2"/>
          <rect x="92" y="176" width="456" height="58" rx="4" fill="var(--surface)" stroke="var(--text)" stroke-width="2"/>
          <g id="jvd-ticks"></g>
          <rect id="jvd-block" x="120" y="132" width="180" height="44" rx="4" fill="url(#jvd-wash-i)" stroke="var(--info)" stroke-width="2"/>
          <line id="jvd-rline" x1="300" y1="122" x2="300" y2="238" stroke="var(--accent)" stroke-dasharray="4 3" stroke-width="1.8"/>
        </g>
      </g>
      <text class="th lk-halo" id="jvd-tit" x="320" y="42" text-anchor="middle">量筒排水法密度 ρ=m/(V<tspan dy="0.28em" font-size="0.72em">2</tspan><tspan dy="-0.20em">-V</tspan><tspan dy="0.28em" font-size="0.72em">1</tspan><tspan dy="-0.20em">)</tspan></text>
      <text class="ts lk-halo" id="jvd-d-l1" x="135" y="306" text-anchor="middle">V<tspan dy="0.28em" font-size="0.72em">1</tspan><tspan dy="-0.20em">=30mL</tspan></text>
      <text class="ts lk-halo" id="jvd-d-l2" x="225" y="306" text-anchor="middle">V<tspan dy="0.28em" font-size="0.72em">2</tspan><tspan dy="-0.20em">=50mL</tspan></text>
      <text class="ts lk-halo" id="jvd-d-r1" x="460" y="114" text-anchor="middle">水基准线 ρ<tspan dy="0.28em" font-size="0.72em">水</tspan><tspan dy="-0.20em"> = 1.0 g/cm</tspan><tspan dy="-0.40em" font-size="0.72em">3</tspan></text>
      <text class="ve-el lk-halo" id="jvd-d-r2" x="460" y="246" text-anchor="middle">ρ = 2.70 g/cm<tspan dy="-0.40em" font-size="0.72em">3</tspan><tspan dy="0.29em"> (铝块水平)</tspan></text>
      <text class="ts lk-halo" id="jvd-d-r3" x="460" y="280" text-anchor="middle">先测质量再测体积可减小误差</text>
      <text class="ts lk-halo" id="jvd-b-l" x="163" y="132" text-anchor="middle" style="display:none">左盘: 物体 m</text>
      <text class="ts lk-halo" id="jvd-b-r" x="477" y="162" text-anchor="middle" style="display:none">右盘砝码: 50g</text>
      <text class="ve-el lk-halo" id="jvd-b-rd" x="320" y="312" text-anchor="middle" style="display:none">游码读左侧边缘: +4.0 g</text>
      <text class="ve-el lk-halo" id="jvd-r-lbl" x="320" y="268" text-anchor="middle" style="display:none">分度值 1 mm → 估读 4.00 cm</text>
      <text class="ts lk-halo" id="jvd-foot" x="320" y="366" text-anchor="middle">视液面凹处底部平视读数</text>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>密度是物质特性，与质量和体积无关；使用天平遵循<strong>“左物右码、游码读左边缘”</strong>，刻度尺必须估读到分度值下一位。</figcaption>
  <ol class="ve-cap">
    <li>测固体密度：先用天平测质量 <i>m</i>，再用排水法测体积 <i>V</i> = <i>V</i><sub>2</sub> - <i>V</i><sub>1</sub>（若先测体积再称重会沾水使 <i>m</i> 偏大）。</li>
    <li>游码示数以游码<strong>左侧边缘</strong>所对刻度为准，物体质量 = 砝码总质量 + 游码示数。</li>
    <li>刻度尺读数 = 准确值 + 1 位估计值 + 单位；量筒、天平、温度计均不强求小数估读。</li>
  </ol>
</figure>"""

    js = (
        "(function(){"
        + _JS_SEG_HELPER
        + "var sm=document.getElementById('jvd-m'),sv1=document.getElementById('jvd-v1'),sv2=document.getElementById('jvd-v2'),"
        + "mv=document.getElementById('jvd-mv'),v1v=document.getElementById('jvd-v1v'),v2v=document.getElementById('jvd-v2v'),"
        + "k1=document.getElementById('jvd-k1'),k2=document.getElementById('jvd-k2'),k3=document.getElementById('jvd-k3'),"
        + "gDen=document.getElementById('jvd-g-den'),gBal=document.getElementById('jvd-g-bal'),gRul=document.getElementById('jvd-g-rul'),"
        + "l1=document.getElementById('jvd-liq1'),l2=document.getElementById('jvd-liq2'),obj=document.getElementById('jvd-obj'),"
        + "e1=document.getElementById('jvd-eye1'),e2=document.getElementById('jvd-eye2'),rBar=document.getElementById('jvd-rho-bar'),"
        + "dl1=document.getElementById('jvd-d-l1'),dl2=document.getElementById('jvd-d-l2'),dr1=document.getElementById('jvd-d-r1'),dr2=document.getElementById('jvd-d-r2'),dr3=document.getElementById('jvd-d-r3'),"
        + "bl=document.getElementById('jvd-b-l'),br=document.getElementById('jvd-b-r'),brd=document.getElementById('jvd-b-rd'),rider=document.getElementById('jvd-rider'),"
        + "ticks=document.getElementById('jvd-ticks'),blk=document.getElementById('jvd-block'),rline=document.getElementById('jvd-rline'),rlbl=document.getElementById('jvd-r-lbl'),"
        + "tit=document.getElementById('jvd-tit'),ft=document.getElementById('jvd-foot'),rst=document.getElementById('jvd-reset');"
        + "var NS=(document.querySelector('svg')||{}).namespaceURI||'';"
        + "function mk(t,at){var e=document.createElementNS(NS,t);for(var k in at)e.setAttribute(k,String(at[k]));return e;}"
        + "if(ticks){for(var i=0;i<=40;i++){var tx=120+i*10,th=i%10===0?24:(i%5===0?17:11);"
        + "ticks.appendChild(mk('line',{x1:tx,y1:176,x2:tx,y2:176+th,stroke:'var(--text)','stroke-width':i%10===0?'1.6':'1'}));"
        + "if(i%10===0){var tt=mk('text',{x:tx,y:218,'text-anchor':'middle',class:'ts'});tt.textContent=String(i/10)+'cm';ticks.appendChild(tt);}}}"
        + "function upd(){var md=_gs('jvd-mode','density_cyl');"
        + "var m=sm?+sm.value:54.0,v1=sv1?+sv1.value:30,v2=sv2?+sv2.value:50;"
        + "if(v2<=v1)v2=v1+1;"
        + "if(mv)mv.textContent=m.toFixed(1)+' g';if(v1v)v1v.textContent=v1+' mL';if(v2v)v2v.textContent=v2+' mL';"
        + "var dv=v2-v1,rho=m/dv;"
        + "if(gDen)gDen.style.display=md==='density_cyl'?'inline':'none';"
        + "if(gBal)gBal.style.display=md==='balance_rider'?'inline':'none';"
        + "if(gRul)gRul.style.display=md==='ruler_est'?'inline':'none';"
        + "var dShow=md==='density_cyl'?'inline':'none';"
        + "[dl1,dl2,dr1,dr2,dr3].forEach(function(e){if(e)e.style.display=dShow;});"
        + "var bShow=md==='balance_rider'?'inline':'none';"
        + "[bl,br,brd].forEach(function(e){if(e)e.style.display=bShow;});"
        + "if(rlbl)rlbl.style.display=md==='ruler_est'?'inline':'none';"
        + "var h1=Math.max(16,Math.min(180,v1*1.85)),h2=Math.max(20,Math.min(186,v2*1.85));"
        + "var y1=288-h1,y2=288-h2;"
        + "if(l1){l1.setAttribute('y',y1.toFixed(1));l1.setAttribute('height',h1.toFixed(1));}"
        + "if(l2){l2.setAttribute('y',y2.toFixed(1));l2.setAttribute('height',h2.toFixed(1));}"
        + "if(e1){e1.setAttribute('y1',y1.toFixed(1));e1.setAttribute('y2',y1.toFixed(1));}"
        + "if(e2){e2.setAttribute('y1',y2.toFixed(1));e2.setAttribute('y2',y2.toFixed(1));}"
        + "var objY=rho<1.0?Math.max(98,y2-6):(rho===1.0?(y2+264)/2:258);"
        + "if(obj)obj.setAttribute('y',objY.toFixed(1));"
        + "var rbw=Math.max(12,Math.min(200,rho*48));"
        + "if(rBar){rBar.setAttribute('width',rbw.toFixed(1));rBar.setAttribute('fill',rho>1.0?'url(#jvd-wash-a)':'url(#jvd-wash-o)');}"
        + "var stateTxt=rho>1.0?'下沉 (ρ > 1.0)':(rho<1.0?'漂浮 (ρ < 1.0)':'悬浮 (ρ = 1.0)');"
        + "var w5=Math.floor(m/5)*5,rem=m-w5;"
        + "if(rider)rider.setAttribute('x',(164+rem*56).toFixed(1));"
        + "var lenCm=(v2-15)/20.0;if(lenCm<0.6)lenCm=0.6;if(lenCm>3.9)lenCm=3.9;"
        + "var bw=lenCm*100;"
        + "if(blk)blk.setAttribute('width',bw.toFixed(1));"
        + "if(rline){rline.setAttribute('x1',(120+bw).toFixed(1));rline.setAttribute('x2',(120+bw).toFixed(1));}"
        + "if(dl1)dl1.textContent='V₁='+v1+'mL';if(dl2)dl2.textContent='V₂='+v2+'mL';"
        + "if(dr2)dr2.textContent='ρ = '+rho.toFixed(2)+' g/cm³ ('+(rho*1000).toFixed(0)+' kg/m³)';"
        + "if(bl)bl.textContent='左盘: '+m.toFixed(1)+' g';if(br)br.textContent='右盘砝码: '+w5.toFixed(0)+' g';"
        + "if(brd)brd.textContent='游码左侧边缘: +'+rem.toFixed(1)+' g';"
        + "if(rlbl)rlbl.textContent='分度值 1 mm → 读数 '+lenCm.toFixed(2)+' cm';"
        + "if(tit)tit.textContent=md==='density_cyl'?'量筒排水测密度 ρ = m / (V₂ - V₁)':(md==='balance_rider'?'托盘天平左物右码与游码读数':'毫米刻度尺估读到下一位');"
        + "if(ft)ft.textContent=md==='density_cyl'?'视凹液面底平视 | 先质量后体积':(md==='balance_rider'?'游码以左边缘对齐零刻度读取':'末端对齐整刻度也须补0估读');"
        + "if(k1)k1.textContent='排开体积 ΔV = '+dv+' cm³';"
        + "if(k2)k2.textContent='密度 ρ = '+rho.toFixed(2)+' g/cm³';"
        + "if(k3)k3.textContent='沉浮判据: '+stateTxt;}"
        + "_bs('jvd-mode',upd);"
        + "[sm,sv1,sv2].forEach(function(el){if(el){el.addEventListener('input',upd);el.addEventListener('change',upd);}});"
        + f"if(rst)rst.addEventListener('click',function(){{_ss('jvd-mode',{_js_str(mode)});"
        + f"if(sm)sm.value='{mass_g}';if(sv1)sv1.value='{v1_ml}';if(sv2)sv2.value='{v2_ml}';upd();}});"
        + "upd();})();"
    )
    return _doc(
        register="instrument",
        title="量筒排水测密度、天平游码与刻度尺估读台",
        subtitle="定量联动 m、V₁、V₂ 计算密度与沉浮状态，规范游码左边缘与刻度尺估读",
        body_html=body,
        script_js=js,
    )


def _build_phys_j_sound_oscilloscope(params: dict[str, Any]) -> str:
    mode = _safe_str(params.get("mode"), "wave_3factors")
    if mode not in ("wave_3factors", "timbre_harmonic", "echo_sonar"):
        mode = "wave_3factors"
    amp = _safe_float(params.get("amp"), 1.5, 0.5, 3.0)
    freq = _safe_int(params.get("freq"), 400, lo=100, hi=1000)
    timbre = _safe_str(params.get("timbre"), "tuning_fork")
    if timbre not in ("tuning_fork", "flute", "violin"):
        timbre = "tuning_fork"
    dist_m = _safe_int(params.get("dist_m"), 340, lo=17, hi=680)

    seg_mode = _seg_group(
        "jso-mode",
        "选择声学示波或回声测距模式",
        [("wave_3factors", "响度音调双要素"), ("timbre_harmonic", "音色与谐波"), ("echo_sonar", "回声测距 340m/s")],
        mode,
    )
    seg_tim = _seg_group(
        "jso-tim",
        "选择发声乐器音色",
        [("tuning_fork", "音叉(纯正弦)"), ("flute", "长笛(含偶谐)"), ("violin", "小提琴(多谐波)")],
        timbre,
    )
    body = f"""<section class="ctrl-bar">
  {seg_mode}
  {seg_tim}
  {_slider("jso-amp", "振幅 A(响度)", "jso-av", f"{amp:.1f}", 0.5, 3.0, amp, "调节振幅大小", step=0.1)}
  {_slider("jso-freq", "频率 f(音调)", "jso-fv", f"{freq} Hz", 100, 1000, freq, "调节振动频率")}
  {_slider("jso-dist", "障碍距离 d", "jso-dv", f"{dist_m} m", 17, 680, dist_m, "调节回声测距距离")}
  <button type="button" id="jso-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <span class="lk-kpi" id="jso-k1">响度: 振幅 A=1.5 (中等)</span>
  <span class="lk-kpi" id="jso-k2">音调: f=400 Hz (人耳可听)</span>
  <span class="lk-kpi" id="jso-k3">回声往返: t = 2.00 s</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="声波示波器三要素波形图与声呐回声测距仪">
      <title>声波示波器三要素与回声测距实验室</title>
      <desc>实时绘制振幅决定响度、频率决定音调、波形形状决定音色，以及 340m/s 回声往返测距</desc>
      {_defs_4layer_extra("jso", 640, 400, '<clipPath id="jso-clip"><rect x="44" y="54" width="552" height="248" rx="6"/></clipPath>')}
      <g clip-path="url(#jso-clip)">
        <g id="jso-g-wave" data-s="1">
          <rect x="48" y="58" width="544" height="240" rx="8" fill="var(--bg)" fill-opacity="0.78" stroke="var(--border-bright)" stroke-width="1.4"/>
          <line x1="60" y1="178" x2="580" y2="178" stroke="var(--border-bright)" stroke-width="1.2" stroke-dasharray="4 3"/>
          <path id="jso-path" d="" fill="none" stroke="var(--accent)" stroke-width="2.8" stroke-linecap="round"/>
          <line id="jso-amp-line" x1="88" y1="120" x2="88" y2="178" stroke="var(--info)" stroke-width="2" marker-end="url(#jso-ah-i)"/>
        </g>
        <g id="jso-g-echo" style="display:none" data-s="2">
          <rect x="48" y="58" width="544" height="240" rx="8" fill="var(--bg)" fill-opacity="0.78" stroke="var(--border-bright)" stroke-width="1.4"/>
          <circle cx="110" cy="186" r="18" fill="url(#jso-wash-i)" stroke="var(--info)" stroke-width="2"/>
          <rect id="jso-wall" x="520" y="96" width="24" height="176" rx="3" fill="url(#jso-wash-a)" stroke="var(--accent)" stroke-width="2"/>
          <line id="jso-go" x1="132" y1="172" x2="516" y2="172" stroke="var(--info)" stroke-width="2.4" marker-end="url(#jso-ah-i)"/>
          <line id="jso-bk" x1="516" y1="202" x2="132" y2="202" stroke="var(--accent)" stroke-width="2.4" stroke-dasharray="6 4" marker-end="url(#jso-ah-a)"/>
        </g>
      </g>
      <text class="th lk-halo" id="jso-tit" x="320" y="38" text-anchor="middle">声波示波器: 振幅=响度 | 密疏=音调</text>
      <text class="ts lk-halo" id="jso-w-lbl" x="320" y="330" text-anchor="middle">波长密则频率高，波峰高则振幅大</text>
      <text class="ve-el lk-halo" id="jso-e-lbl" x="320" y="150" text-anchor="middle" style="display:none">d = v·t / 2 = 340 m</text>
      <text class="ts lk-halo" id="jso-foot" x="320" y="368" text-anchor="middle">听觉 20~20000 Hz | 回声 d ≥ 17 m</text>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>音调由<strong>振动频率</strong>决定，响度由<strong>振幅与距离</strong>决定，音色由<strong>波形结构（材料结构）</strong>决定；响度大不代表音调高。</figcaption>
  <ol class="ve-cap">
    <li>示波器横轴疏密反映周期 <i>T</i> 与频率 <i>f</i>（越密音调越高），纵轴高低反映振幅 <i>A</i>（越高响度越大）。</li>
    <li>不同乐器发声即使音调与响度相同，高次谐波叠加使波形各异，因而音色不同。</li>
    <li>回声测距公式：<i>s</i> = <i>vt</i> / 2（声速 340 m/s），声音传播往返需乘以 1/2。</li>
  </ol>
</figure>"""

    js = (
        "(function(){"
        + _JS_SEG_HELPER
        + "var sa=document.getElementById('jso-amp'),sf=document.getElementById('jso-freq'),sd=document.getElementById('jso-dist'),"
        + "av=document.getElementById('jso-av'),fv=document.getElementById('jso-fv'),dv=document.getElementById('jso-dv'),"
        + "k1=document.getElementById('jso-k1'),k2=document.getElementById('jso-k2'),k3=document.getElementById('jso-k3'),"
        + "gW=document.getElementById('jso-g-wave'),gE=document.getElementById('jso-g-echo'),"
        + "pth=document.getElementById('jso-path'),ampL=document.getElementById('jso-amp-line'),"
        + "wall=document.getElementById('jso-wall'),goL=document.getElementById('jso-go'),bkL=document.getElementById('jso-bk'),"
        + "wLbl=document.getElementById('jso-w-lbl'),eLbl=document.getElementById('jso-e-lbl'),"
        + "tit=document.getElementById('jso-tit'),ft=document.getElementById('jso-foot'),rst=document.getElementById('jso-reset');"
        + "function upd(){var md=_gs('jso-mode','wave_3factors'),tb=_gs('jso-tim','tuning_fork');"
        + "var a=sa?+sa.value:1.5,f=sf?+sf.value:400,d=sd?+sd.value:340;"
        + "if(av)av.textContent=a.toFixed(1);if(fv)fv.textContent=f+' Hz';if(dv)dv.textContent=d+' m';"
        + "if(gW)gW.style.display=md!=='echo_sonar'?'inline':'none';"
        + "if(gE)gE.style.display=md==='echo_sonar'?'inline':'none';"
        + "if(wLbl)wLbl.style.display=md!=='echo_sonar'?'inline':'none';"
        + "if(eLbl)eLbl.style.display=md==='echo_sonar'?'inline':'none';"
        + "var cycles=1.5+(f/100)*0.75,pts=[];"
        + "for(var i=0;i<=180;i++){var u=i/180,x=68+u*504,ph=2*Math.PI*cycles*u;"
        + "var yVal=Math.sin(ph);"
        + "if(tb==='flute')yVal=0.82*Math.sin(ph)+0.32*Math.sin(2*ph);"
        + "else if(tb==='violin')yVal=0.72*Math.sin(ph)+0.38*Math.sin(2*ph)+0.22*Math.sin(3*ph);"
        + "var py=178-yVal*(a*32);pts.push((i===0?'M':'L')+x.toFixed(1)+' '+py.toFixed(1));}"
        + "if(pth)pth.setAttribute('d',pts.join(' '));"
        + "if(ampL)ampL.setAttribute('y1',(178-a*32).toFixed(1));"
        + "var wx=160+(d/680)*370;"
        + "if(wall)wall.setAttribute('x',wx.toFixed(1));"
        + "if(goL)goL.setAttribute('x2',(wx-4).toFixed(1));"
        + "if(bkL)bkL.setAttribute('x1',(wx-4).toFixed(1));"
        + "var tEcho=(2*d)/340;"
        + "if(eLbl)eLbl.textContent='d = 340 × '+tEcho.toFixed(2)+' / 2 = '+d+' m';"
        + "if(wLbl)wLbl.textContent=(tb==='tuning_fork'?'纯正弦波':(tb==='flute'?'长笛谐波':'小提琴多谐波'))+' | T='+(1000/f).toFixed(2)+' ms';"
        + "if(tit)tit.textContent=md==='echo_sonar'?'声呐与悬崖回声测距 (340 m/s)':(md==='timbre_harmonic'?'音色由波形与谐波结构决定':'声波示波器: 振幅=响度 | 密疏=音调');"
        + "if(ft)ft.textContent=tEcho>=0.1?'t='+tEcho.toFixed(2)+'s ≥ 0.1s，可清晰分辨回声':'t<0.1s 回声与原声混叠 (加强响度)';"
        + "if(k1)k1.textContent='响度: 振幅 A='+a.toFixed(1)+' ('+(a>=2.2?'强':(a>=1.2?'中':'弱'))+')';"
        + "if(k2)k2.textContent='音调: f='+f+' Hz | '+(tb==='tuning_fork'?'音叉':(tb==='flute'?'长笛':'小提琴'));"
        + "if(k3)k3.textContent='回声往返: t = '+tEcho.toFixed(2)+' s';}"
        + "_bs('jso-mode',upd);_bs('jso-tim',upd);"
        + "[sa,sf,sd].forEach(function(el){if(el){el.addEventListener('input',upd);el.addEventListener('change',upd);}});"
        + f"if(rst)rst.addEventListener('click',function(){{_ss('jso-mode',{_js_str(mode)});_ss('jso-tim',{_js_str(timbre)});"
        + f"if(sa)sa.value='{amp}';if(sf)sf.value='{freq}';if(sd)sd.value='{dist_m}';upd();}});"
        + "upd();})();"
    )
    return _doc(
        register="instrument",
        title="声波示波器三要素与回声测距仪",
        subtitle="联动振幅(响度)、频率(音调)、谐波波形(音色)与 340 m/s 声呐回声测距",
        body_html=body,
        script_js=js,
    )


def build_j_phys_g6_builders() -> dict[str, Callable[[dict[str, Any]], str]]:
    return {
        "phys_j_vernier_density_v1": _build_phys_j_vernier_density,
        "phys_j_sound_oscilloscope_v1": _build_phys_j_sound_oscilloscope,
    }


__all__ = ["J_PHYS_G6_TEMPLATE_IDS", "build_j_phys_g6_builders"]
