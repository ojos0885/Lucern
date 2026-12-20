"""High School Physics Kit v2 interactive template builders — Part A (5 templates)."""

from __future__ import annotations

import math
from typing import Any

from ..shell import (
    _defs_4layer,
    _doc,
    _js_str,
    _safe_float,
    _safe_int,
    _safe_str,
    _seg_group,
)

def _build_phys_fbd_incline(params: dict[str, Any]) -> str:
    theta = _safe_int(params.get("theta", 30), 30, lo=10, hi=60)
    mu = _safe_float(params.get("mu", 0.20), 0.20, lo=0.0, hi=0.60)
    alpha = _safe_int(params.get("alpha", 0), 0, lo=-20, hi=60)
    mode = _safe_str(params.get("mode"), "incline")
    if mode not in ("incline", "triangle"):
        mode = "incline"
    tri_disp = "inline" if mode == "triangle" else "none"
    inc_disp = "none" if mode == "triangle" else "inline"
    body = f"""<section class="ctrl-bar">
  <label for="inc-theta">倾角 &theta;: <strong id="inc-theta-v">{theta}°</strong>
    <input class="lk-slider" id="inc-theta" type="range" min="10" max="60" value="{theta}" aria-label="调整斜面倾角">
  </label>
  <label for="inc-mu">动摩擦因数 &mu;: <strong id="inc-mu-v">{mu:.2f}</strong>
    <input class="lk-slider" id="inc-mu" type="range" min="0" max="60" value="{int(round(mu * 100))}" aria-label="调整摩擦因数">
  </label>
  <label for="inc-alpha">拉力偏角 &alpha;: <strong id="inc-alpha-v">{alpha}°</strong>
    <input class="lk-slider" id="inc-alpha" type="range" min="-20" max="60" value="{alpha}" aria-label="调整动态平衡拉力偏角">
  </label>
  <button type="button" id="inc-tri-btn" class="tab-btn{' is-on' if mode == 'triangle' else ''}" aria-pressed="{'true' if mode == 'triangle' else 'false'}" aria-label="切换动态平衡三力封闭三角形">动态平衡三力封闭三角形</button>
  <button type="button" id="inc-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="斜面受力正交分解与动态平衡三力封闭三角形">
      <title>斜面受力正交分解与动态平衡三力封闭三角形</title>
      <desc>展示重力 mg 沿斜面与垂直斜面正交分解、静滑动摩擦判别及三力封闭矢量三角形</desc>
      {_defs_4layer("inc")}
      <rect x="0" y="0" width="640" height="400" fill="url(#inc-dots)"></rect>
      <g id="inc-g-incline" style="display:{inc_disp}">
        <g data-s="1">
          <polygon id="inc-wedge" points="92,320 548,320 548,120" fill="url(#inc-g-info)" stroke="var(--border-bright,#8a8175)" stroke-width="2.4"></polygon>
          <rect id="inc-blk" x="294" y="176" width="54" height="36" rx="5" fill="var(--surface,#fff)" stroke="var(--text)" stroke-width="2.2" filter="url(#inc-glow)"></rect>
          <text class="t lk-var" id="inc-blk-t" x="276" y="186" text-anchor="end">m</text>
        </g>
        <g data-s="2" data-ref="mg">
          <line id="inc-v-mg" x1="321" y1="194" x2="321" y2="302" stroke="var(--accent)" stroke-width="2.8" marker-end="url(#inc-ah-acc)"></line>
          <text class="ve-el lk-halo" id="inc-l-mg" x="321" y="338" text-anchor="middle">mg</text>
        </g>
        <g data-s="3" data-ref="decomp">
          <path id="inc-p-para" pathLength="1" class="ve-e" stroke-dasharray="5 4" d="M321 194 L250 225" marker-end="url(#inc-ah-info)"></path>
          <path id="inc-p-norm" pathLength="1" class="ve-e" stroke-dasharray="5 4" d="M321 194 L362 288" marker-end="url(#inc-ah-info)"></path>
          <path id="inc-p-n" pathLength="1" class="ve-e" stroke="var(--info)" stroke-width="2.6" d="M321 194 L280 100" marker-end="url(#inc-ah-info)"></path>
          <path id="inc-p-fric" pathLength="1" class="ve-e" stroke="var(--ok)" stroke-width="2.6" d="M321 194 L364 176" marker-end="url(#inc-ah-ok)"></path>
          <path id="inc-p-pull" pathLength="1" class="ve-e" stroke="var(--warn)" stroke-width="2.6" d="M321 194 L364 176" marker-end="url(#inc-ah-acc)" style="display:none"></path>
          <text class="ts lk-var lk-halo" id="inc-l-para" x="244" y="226" text-anchor="end">mg sinθ</text>
          <text class="ts lk-var lk-halo" id="inc-l-norm" x="372" y="294">mg cosθ</text>
          <text class="ts lk-var lk-halo" id="inc-l-n" x="258" y="106">N</text>
          <text class="ts lk-var lk-halo" id="inc-l-fric" x="370" y="168">f=0.17mg</text>
        </g>
      </g>
      <g id="inc-g-tri" style="display:{tri_disp}">
        <line x1="184" y1="68" x2="184" y2="306" stroke="var(--text)" stroke-width="3" marker-end="url(#inc-ah-txt)"></line>
        <text class="t lk-halo" x="150" y="188">mg</text>
        <line id="inc-tri-n" x1="184" y1="306" x2="308" y2="112" stroke="var(--info)" stroke-width="2.6" stroke-dasharray="5 3" marker-end="url(#inc-ah-info)"></line>
        <line id="inc-tri-f" x1="308" y1="112" x2="184" y2="68" stroke="var(--accent)" stroke-width="3" marker-end="url(#inc-ah-acc)"></line>
        <circle id="inc-tri-v" cx="308" cy="112" r="6" fill="var(--accent)" filter="url(#inc-glow)"></circle>
        <text class="ts lk-halo" id="inc-tri-nl" x="262" y="224">N (方向固定)</text>
        <text class="ve-el lk-halo" id="inc-tri-fl" x="256" y="78">F (α=0° 最小)</text>
        <rect x="378" y="138" width="218" height="96" rx="10" fill="url(#inc-g-acc)" stroke="var(--border)" stroke-width="1.2"></rect>
        <text class="th" x="487" y="176" text-anchor="middle">一恒一方向定: F⊥N 最小</text>
        <text class="ts" x="487" y="206" text-anchor="middle">改变 α 观察封闭三角边长</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span><span class="ve-ref" data-ref="decomp">沿斜面分力 <i>mg</i> sin&theta;</span> 随 &theta; &rarr; 0 趋近 0；动态平衡三力封闭三角形中 <i>F</i> &perp; <i>N</i> 时拉力最小。</figcaption>
  <ol class="ve-cap">
    <li>确定研究对象物块与倾角 &theta;，画出竖直向下真实重力 <i>mg</i>（不画下滑力）。</li>
    <li>正交分解为 <i>mg</i> sin&theta; 与 <i>mg</i> cos&theta;，对比 <i>mg</i> sin&theta; 与 &mu;<i>mg</i> cos&theta; 判静/动摩擦。</li>
    <li>动态平衡三力封闭三角形：<i>mg</i> 恒定、<i>N</i> 方向固定，旋转 <i>F</i> 至 <i>F</i> &perp; <i>N</i> 时 <i>F</i><sub>min</sub> = <i>mg</i> sin&theta;。</li>
  </ol>
</figure>
<div class="readout">
  <span class="pill" id="inc-para">沿斜分力: 0.50 mg</span>
  <span class="pill" id="inc-norm">法向支持力: 0.87 mg</span>
  <span class="pill" id="inc-state">状态: 滑动</span>
  <span class="pill" id="inc-tri-read">封闭三角: F=0.50 mg | N=0.87 mg</span>
</div>"""
    js = (
        "(function(){var t=document.getElementById('inc-theta'),m=document.getElementById('inc-mu'),"
        "al=document.getElementById('inc-alpha'),tv=document.getElementById('inc-theta-v'),"
        "mv=document.getElementById('inc-mu-v'),alv=document.getElementById('inc-alpha-v'),"
        "pa=document.getElementById('inc-para'),no=document.getElementById('inc-norm'),"
        "st=document.getElementById('inc-state'),tr=document.getElementById('inc-tri-read'),"
        "tb=document.getElementById('inc-tri-btn'),gi=document.getElementById('inc-g-incline'),"
        "gt=document.getElementById('inc-g-tri'),tn=document.getElementById('inc-tri-n'),"
        "tf=document.getElementById('inc-tri-f'),tvp=document.getElementById('inc-tri-v'),"
        "wdg=document.getElementById('inc-wedge'),blk=document.getElementById('inc-blk'),btx=document.getElementById('inc-blk-t'),"
        "vmg=document.getElementById('inc-v-mg'),lmg=document.getElementById('inc-l-mg'),"
        "ppa=document.getElementById('inc-p-para'),pno=document.getElementById('inc-p-norm'),pnn=document.getElementById('inc-p-n'),pfr=document.getElementById('inc-p-fric'),ppu=document.getElementById('inc-p-pull'),"
        "lpa=document.getElementById('inc-l-para'),lno=document.getElementById('inc-l-norm'),lnn=document.getElementById('inc-l-n'),lfr=document.getElementById('inc-l-fric'),"
        "tnl=document.getElementById('inc-tri-nl'),tfl=document.getElementById('inc-tri-fl'),btn=document.getElementById('inc-reset'),"
        "triMode="
        + ("true" if mode == "triangle" else "false")
        + ";"
        "function upd(){if(!t||!m)return;var deg=+t.value,mu=(+m.value)/100,adeg=al?+al.value:0;"
        "var rad=deg*Math.PI/180,arad=adeg*Math.PI/180;"
        "var s=Math.sin(rad),c=Math.cos(rad);if(tv)tv.textContent=deg+'°';if(mv)mv.textContent=mu.toFixed(2);"
        "if(alv)alv.textContent=adeg+'°';"
        "var maxH=230,baseW=Math.min(420,Math.round(maxH/Math.max(0.15,Math.tan(rad))));"
        "var xL=320-baseW/2,xR=320+baseW/2,yB=320,topY=yB-baseW*Math.tan(rad);"
        "if(wdg)wdg.setAttribute('points',xL.toFixed(1)+','+yB+' '+xR.toFixed(1)+','+yB+' '+xR.toFixed(1)+','+topY.toFixed(1));"
        "var mx=320,my=(yB+topY)/2,cx=mx-18*s,cy=my-18*c;"
        "if(blk){blk.setAttribute('x',(cx-27).toFixed(1));blk.setAttribute('y',(cy-18).toFixed(1));"
        "blk.setAttribute('transform','rotate('+(-deg).toFixed(1)+' '+cx.toFixed(1)+' '+cy.toFixed(1)+')');}"
        "var bhw=27*c+18*s;if(btx){btx.setAttribute('x',(cx-bhw-8).toFixed(1));btx.setAttribute('y',(cy-4).toFixed(1));btx.setAttribute('text-anchor','end');}"
        "var Lmg=92;"
        "if(vmg){vmg.setAttribute('x1',cx.toFixed(1));vmg.setAttribute('y1',cy.toFixed(1));vmg.setAttribute('x2',cx.toFixed(1));vmg.setAttribute('y2',(cy+Lmg).toFixed(1));}"
        "if(lmg){lmg.setAttribute('x',(cx+8).toFixed(1));lmg.setAttribute('y',(cy+Lmg+2).toFixed(1));lmg.setAttribute('text-anchor','start');}"
        "var px2=cx-Lmg*s*c,py2=cy+Lmg*s*s,nx2=cx+Lmg*s*c,ny2=cy+Lmg*c*c;"
        "if(ppa)ppa.setAttribute('d','M'+cx.toFixed(1)+' '+cy.toFixed(1)+' L'+px2.toFixed(1)+' '+py2.toFixed(1));"
        "if(pno)pno.setAttribute('d','M'+cx.toFixed(1)+' '+cy.toFixed(1)+' L'+nx2.toFixed(1)+' '+ny2.toFixed(1));"
        "if(lpa){lpa.setAttribute('x',(px2-10).toFixed(1));lpa.setAttribute('y',(py2+16).toFixed(1));lpa.setAttribute('text-anchor','end');}"
        "if(lno){lno.setAttribute('x',(nx2+8).toFixed(1));lno.setAttribute('y',(ny2+4).toFixed(1));}"
        "var fPull=adeg!==0?0.35:0,nInc=Math.max(0,c-fPull*Math.sin(arad)),liftInc=(c-fPull*Math.sin(arad)<0);"
        "var nTipX=cx-Lmg*nInc*s,nTipY=cy-Lmg*nInc*c;"
        "if(pnn){pnn.setAttribute('d','M'+cx.toFixed(1)+' '+cy.toFixed(1)+' L'+nTipX.toFixed(1)+' '+nTipY.toFixed(1));pnn.style.display=liftInc?'none':'inline';}"
        "if(lnn){lnn.setAttribute('x',(nTipX-16).toFixed(1));lnn.setAttribute('y',(nTipY-6).toFixed(1));lnn.textContent=liftInc?'N=0(离面!)':'N='+nInc.toFixed(2)+'mg';}"
        "if(ppu){if(fPull>0){var pAng=rad+arad,puX=cx+52*Math.cos(pAng),puY=cy-52*Math.sin(pAng);"
        "ppu.style.display='inline';ppu.setAttribute('d','M'+cx.toFixed(1)+' '+cy.toFixed(1)+' L'+puX.toFixed(1)+' '+puY.toFixed(1));}else ppu.style.display='none';}"
        "var netDown=s-fPull*Math.cos(arad),maxF=mu*nInc,sliding=(!liftInc)&&(Math.abs(netDown)>maxF);"
        "var fMag=liftInc?0:(sliding?maxF:Math.abs(netDown)),fDir=(netDown>=0?1:-1),fLen=Math.max(46,Lmg*fMag);"
        "var fx2=cx+fDir*fLen*c,fy2=cy-fDir*fLen*s;"
        "if(pfr){pfr.style.display=(liftInc||fMag<1e-3)?'none':'inline';pfr.setAttribute('d','M'+cx.toFixed(1)+' '+cy.toFixed(1)+' L'+fx2.toFixed(1)+' '+fy2.toFixed(1));pfr.setAttribute('stroke',sliding?'var(--risk)':'var(--ok)');}"
        "if(lfr){lfr.setAttribute('x',(fx2+8).toFixed(1));lfr.setAttribute('y',(fy2-6).toFixed(1));lfr.textContent=liftInc?'离面 f=0':((sliding?'f滑=':'f静=')+fMag.toFixed(2)+'mg');}"
        "if(pa)pa.textContent='沿斜分力: '+s.toFixed(2)+' mg';if(no)no.textContent='法向支持力: '+nInc.toFixed(2)+' mg';"
        "if(st)st.textContent='状态: '+(liftInc?'⚠ 离面腾空 (N=0)':(sliding?(netDown>0?'下滑 (f=μN)':'上滑 (f=μN)'):'静止 (f=合外力)'));"
        "var fVal=s/Math.max(0.18,Math.cos(arad)),nRaw=c-fVal*Math.sin(arad),liftoff=(nRaw<=0||Math.cos(arad)<=0.18),nVal=Math.max(0,nRaw);"
        "if(tr)tr.textContent=liftoff?'⚠ 离面警告: F sinα > mg cosθ (N=0)':'封闭三角: F='+fVal.toFixed(2)+' mg | N='+nVal.toFixed(2)+' mg';"
        "if(gi)gi.style.display=triMode?'none':'inline';if(gt)gt.style.display=triMode?'inline':'none';"
        "if(tb){if(triMode)tb.classList.add('is-on');else tb.classList.remove('is-on');tb.setAttribute('aria-pressed',triMode?'true':'false');}"
        "var L=238,nx=184+nVal*L*Math.sin(rad),ny=306-nVal*L*Math.cos(rad);"
        "if(tn){tn.setAttribute('x2',nx.toFixed(1));tn.setAttribute('y2',ny.toFixed(1));tn.setAttribute('stroke',liftoff?'var(--risk)':'var(--info)');}"
        "if(tf){tf.setAttribute('x1',nx.toFixed(1));tf.setAttribute('y1',ny.toFixed(1));}"
        "if(tvp){tvp.setAttribute('cx',nx.toFixed(1));tvp.setAttribute('cy',ny.toFixed(1));}"
        "if(tnl)tnl.textContent=liftoff?'⚠ 离面 (N=0)':'N (方向固定)';"
        "if(tfl){tfl.textContent=liftoff?'⚠ 拉力致离面!':(adeg===0?'F (F⊥N 最小)':'F (α='+adeg+'°)');}}"
        "[t,m,al].forEach(function(el){if(el)el.addEventListener('input',upd);});"
        "if(tb)tb.addEventListener('click',function(){triMode=!triMode;upd();});"
        "if(btn)btn.addEventListener('click',function(){triMode="
        + ("true" if mode == "triangle" else "false")
        + ";if(t)t.value='"
        + str(theta)
        + "';if(m)m.value='"
        + str(int(round(mu * 100)))
        + "';if(al)al.value='"
        + str(alpha)
        + "';upd();});upd();})();"
    )
    return _doc(
        register="blueprint",
        title="斜面受力正交分解与动态平衡三力封闭三角形",
        subtitle="拖动倾角 θ、μ 与拉力偏角 α，联动正交分解与三力封闭矢量三角形",
        body_html=body,
        script_js=js,
    )


def _build_phys_circuit_ohm(params: dict[str, Any]) -> str:
    emf = _safe_float(params.get("emf", 12.0), 12.0, lo=1.0, hi=50.0)
    r_int = _safe_float(params.get("r_int", 1.0), 1.0, lo=0.1, hi=10.0)
    r1 = _safe_float(params.get("r1", 6.0), 6.0, lo=1.0, hi=12.0)
    r2 = _safe_float(params.get("r2", 3.0), 3.0, lo=1.0, hi=12.0)
    meter_mode = _safe_str(params.get("meter_mode"), "ideal")
    if meter_mode not in ("ideal", "outer", "inner", "er_out", "er_in"):
        meter_mode = "ideal"
    seg_meter = _seg_group(
        "cir-meter",
        "伏安法内外接与测E,r表阻开关",
        [
            ("ideal", "理想电表"),
            ("outer", "伏安外接"),
            ("inner", "伏安内接"),
            ("er_out", "测E,r外接"),
            ("er_in", "测E,r内接"),
        ],
        meter_mode,
    )
    body = f"""<section class="ctrl-bar">
  <label for="cir-r1">支路电阻 <i>R</i><sub>1</sub>: <strong id="cir-r1-v">{r1:.0f} Ω</strong>
    <input class="lk-slider" id="cir-r1" type="range" min="1" max="12" value="{int(round(r1))}" aria-label="调整电阻R1">
  </label>
  <label for="cir-r2">支路电阻 <i>R</i><sub>2</sub>: <strong id="cir-r2-v">{r2:.0f} Ω</strong>
    <input class="lk-slider" id="cir-r2" type="range" min="1" max="12" value="{int(round(r2))}" aria-label="调整电阻R2">
  </label>
  <button type="button" id="cir-mode" aria-pressed="true" aria-label="切换串并联">当前: 并联</button>
  <label>表阻误差模式: {seg_meter}</label>
  <button type="button" id="cir-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <div class="lk-kpi"><span>等效外阻 R_外</span><strong id="cir-k-r">2.00 Ω</strong></div>
  <div class="lk-kpi"><span>干路电流 I</span><strong id="cir-k-i">4.00 A</strong></div>
  <div class="lk-kpi"><span>路端电压 U</span><strong id="cir-k-u">8.00 V</strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="闭合电路串并联与伏安法测E,r表阻误差">
      <title>闭合电路欧姆定律与伏安法表阻系统误差</title>
      <desc>对比外电路串并联等效电阻、内阻分压及真实电流表电压表内阻引起的测量偏差</desc>
      {_defs_4layer("cir")}
      <rect x="0" y="0" width="640" height="400" fill="url(#cir-dots)"></rect>
      <g data-s="1">
        <rect x="44" y="96" width="128" height="122" rx="10" fill="url(#cir-g-info)" stroke="var(--info)" stroke-width="2.2" filter="url(#cir-glow)"></rect>
        <text class="th lk-halo" x="108" y="146" text-anchor="middle">电源 E, r</text>
        <text class="ts lk-halo" x="108" y="180" text-anchor="middle">E={emf:.0f}V, r={r_int:.1f}Ω</text>
      </g>
      <g data-s="2" data-ref="req">
        <line id="cir-wire" class="ve-e" x1="172" y1="124" x2="458" y2="124" stroke-width="3"></line>
        <line class="ve-e" x1="172" y1="192" x2="458" y2="192" stroke-width="3"></line>
        <line class="ve-e" x1="458" y1="124" x2="458" y2="192" stroke-width="3"></line>
        <line id="cir-vwire" x1="502" y1="124" x2="502" y2="138" stroke="var(--accent)" stroke-width="2" stroke-dasharray="4 3"></line>
        <line id="cir-vwire-bottom" x1="502" y1="178" x2="502" y2="192" stroke="var(--accent)" stroke-width="2" stroke-dasharray="4 3"></line>
        <rect id="cir-b1" x="322" y="100" width="96" height="46" rx="8" fill="var(--surface)" stroke="var(--accent)" stroke-width="2.2"></rect>
        <text class="t lk-var lk-halo" id="cir-t1" x="370" y="90" text-anchor="middle">R<tspan dy="0.25em" font-size="0.72em">1</tspan><tspan dy="-0.25em">={r1:.0f}Ω</tspan></text>
        <rect id="cir-b2" x="322" y="168" width="96" height="46" rx="8" fill="var(--surface)" stroke="var(--accent)" stroke-width="2.2"></rect>
        <text class="t lk-var lk-halo" id="cir-t2" x="370" y="232" text-anchor="middle">R<tspan dy="0.25em" font-size="0.72em">2</tspan><tspan dy="-0.25em">={r2:.0f}Ω</tspan></text>
        <circle id="cir-m-v" cx="502" cy="158" r="20" fill="var(--surface)" stroke="var(--accent)" stroke-width="2.4" filter="url(#cir-glow)"></circle>
        <text class="th lk-halo" id="cir-mv-t" x="502" y="164" text-anchor="middle">V</text>
        <circle id="cir-m-a" cx="238" cy="124" r="18" fill="var(--surface)" stroke="var(--info)" stroke-width="2.4" filter="url(#cir-glow)"></circle>
        <text class="th lk-halo" id="cir-ma-t" x="238" y="98" text-anchor="middle">A</text>
      </g>
      <g data-s="3" class="ve-vals">
        <rect x="148" y="260" width="332" height="22" rx="6" fill="none" stroke="var(--border-bright)" stroke-width="1.4"></rect>
        <rect id="cir-u-bar" x="148" y="260" width="220" height="22" rx="6" fill="var(--ok)" fill-opacity="0.78"></rect>
        <text class="ts lk-var lk-halo" id="cir-u-lbl" x="494" y="276">U/E = 67%</text>
        <text class="th lk-halo" id="cir-svg-note" x="320" y="344" text-anchor="middle">I = E/(R<tspan dy="0.25em" font-size="0.72em">外</tspan><tspan dy="-0.25em">+r) · 大内偏大 小外偏小</tspan></text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span><span class="ve-ref" data-ref="req">并联等效电阻</span> 恒小于任一支路；真实电表内阻（<i>R</i><sub>A</sub>=0.5&Omega;，<i>R</i><sub>V</sub>=200&Omega;）导致系统误差。</figcaption>
  <ol class="ve-cap">
    <li>闭合电路：<i>I</i> = <i>E</i>/(<i>R</i><sub>外</sub> + <i>r</i>)，路端电压 <i>U</i> = <i>E</i> &minus; <i>Ir</i>。</li>
    <li>伏安法测电阻：大电阻用内接（<i>R</i><sub>测</sub> = <i>R<sub>x</sub></i> + <i>R</i><sub>A</sub> 偏大），小电阻用外接（偏小）。</li>
    <li>测 <i>E</i>, <i>r</i>：电压表接电源外侧使 <i>E</i><sub>测</sub>、<i>r</i><sub>测</sub> 双偏小；电流表接电源内侧使 <i>E</i> 准、<i>r</i><sub>测</sub> = <i>r</i> + <i>R</i><sub>A</sub> 偏大。</li>
  </ol>
</figure>
<div class="readout">
  <span class="pill" id="cir-req">等效 R_外: 2.00 Ω</span>
  <span class="pill" id="cir-i">总电流 I: 4.00 A</span>
  <span class="pill" id="cir-u">路端电压 U: 8.00 V</span>
  <span class="pill" id="cir-bias">表阻误差: 理想电表 (RA=0, RV=∞)</span>
</div>"""
    js = (
        "(function(){var r1=document.getElementById('cir-r1'),r2=document.getElementById('cir-r2'),"
        "v1=document.getElementById('cir-r1-v'),v2=document.getElementById('cir-r2-v'),"
        "mb=document.getElementById('cir-mode'),mm=document.getElementById('cir-meter'),"
        "kr=document.getElementById('cir-k-r'),ki=document.getElementById('cir-k-i'),ku=document.getElementById('cir-k-u'),"
        "outR=document.getElementById('cir-req'),outI=document.getElementById('cir-i'),"
        "outU=document.getElementById('cir-u'),outB=document.getElementById('cir-bias'),"
        "wr=document.getElementById('cir-wire'),vw=document.getElementById('cir-vwire'),vwb=document.getElementById('cir-vwire-bottom'),b1=document.getElementById('cir-b1'),b2=document.getElementById('cir-b2'),"
        "t1=document.getElementById('cir-t1'),t2=document.getElementById('cir-t2'),"
        "mvC=document.getElementById('cir-m-v'),mvT=document.getElementById('cir-mv-t'),"
        "maC=document.getElementById('cir-m-a'),maT=document.getElementById('cir-ma-t'),"
        "ub=document.getElementById('cir-u-bar'),ul=document.getElementById('cir-u-lbl'),"
        "sn=document.getElementById('cir-svg-note'),btn=document.getElementById('cir-reset'),"
        "parallel=true,E="
        + str(emf)
        + ",rint="
        + str(r_int)
        + ",RA=0.5,RV=200.0,md="
        + _js_str(meter_mode)
        + ";"
        "function sync(){if(!mm)return;mm.querySelectorAll('button').forEach(function(b){b.setAttribute('aria-pressed',b.getAttribute('data-val')===md?'true':'false');});}"
        "function upd(){if(!r1||!r2)return;var a=+r1.value,b=+r2.value;"
        "if(v1)v1.textContent=a+' Ω';if(v2)v2.textContent=b+' Ω';"
        "if(t1)t1.textContent='R1='+a+'Ω';if(t2)t2.textContent='R2='+b+'Ω';"
        "if(mb)mb.setAttribute('aria-pressed',parallel?'true':'false');"
        "if(parallel){if(wr)wr.setAttribute('d','M172 124 H502 M172 192 H502 M472 124 V192');"
        "if(b1){b1.setAttribute('x','318');b1.setAttribute('y','100');b1.setAttribute('width','96');}if(t1){t1.setAttribute('x','366');t1.setAttribute('y','90');}"
        "if(b2){b2.setAttribute('x','318');b2.setAttribute('y','168');b2.setAttribute('width','96');}if(t2){t2.setAttribute('x','366');t2.setAttribute('y','232');}}"
        "else{if(wr)wr.setAttribute('d','M172 124 H502 M172 192 H502 M472 124 V192');if(b1){b1.setAttribute('x','290');b1.setAttribute('y','100');b1.setAttribute('width','80');}if(t1){t1.setAttribute('x','330');t1.setAttribute('y','90');}"
        "if(b2){b2.setAttribute('x','382');b2.setAttribute('y','100');b2.setAttribute('width','80');}if(t2){t2.setAttribute('x','422');t2.setAttribute('y','90');}}"
        "var vx=(md==='er_out'||md==='inner')?204:(md==='er_in'?252:502),ax=(md==='er_in')?204:252;"
        "[vw,vwb].forEach(function(w){if(w){w.setAttribute('x1',vx);w.setAttribute('x2',vx);}});"
        "if(mvC)mvC.setAttribute('cx',String(vx));if(mvT)mvT.setAttribute('x',String(vx));"
        "if(maC)maC.setAttribute('cx',String(ax));if(maT)maT.setAttribute('x',String(ax));"
        "var req=parallel?(a*b)/(a+b):(a+b),cur=E/(req+rint),u=E-cur*rint;"
        "var ratio=Math.max(0.05,Math.min(1,u/E));"
        "if(ub)ub.setAttribute('width',(332*ratio).toFixed(1));if(ul)ul.textContent='U/E = '+(ratio*100).toFixed(0)+'%';"
        "if(kr)kr.textContent=req.toFixed(2)+' Ω';if(ki)ki.textContent=cur.toFixed(2)+' A';if(ku)ku.textContent=u.toFixed(2)+' V';"
        "if(outR)outR.textContent='等效 R_外: '+req.toFixed(2)+' Ω';"
        "if(outI)outI.textContent='总电流 I: '+cur.toFixed(2)+' A';"
        "if(outU)outU.textContent='路端电压 U: '+u.toFixed(2)+' V';"
        "var btxt='理想电表 (RA=0, RV=∞)',ntxt='I = E/(R_外+r) · 理想无偏';"
        "if(md==='outer'){var rm=(req*RV)/(req+RV);btxt='伏安外接 R_测='+rm.toFixed(2)+'Ω < 真值 (电压表分流)';ntxt='外接: 电压表分流致 R_测 偏小';}"
        "else if(md==='inner'){var rm2=req+RA;btxt='伏安内接 R_测='+rm2.toFixed(2)+'Ω > 真值 (电流表分压)';ntxt='内接: 电流表分压致 R_测 偏大';}"
        "else if(md==='er_out'){var em=E*RV/(RV+rint),rm3=rint*RV/(RV+rint);btxt='测E,r外接: E测='+em.toFixed(2)+'V(<E), r测='+rm3.toFixed(2)+'Ω(<r)';ntxt='测E,r外接: E测与r测双偏小';}"
        "else if(md==='er_in'){var rm4=rint+RA;btxt='测E,r内接: E测='+E.toFixed(2)+'V(=E), r测='+rm4.toFixed(2)+'Ω(>r)';ntxt='测E,r内接: E测准确, r测偏大';}"
        "if(outB)outB.textContent='表阻误差: '+btxt;if(sn)sn.textContent=ntxt;}"
        "[r1,r2].forEach(function(el){if(el)el.addEventListener('input',upd);});"
        "if(mm)mm.addEventListener('click',function(e){var b=e.target.closest('button');if(!b)return;md=b.getAttribute('data-val')||'ideal';sync();upd();});"
        "if(mb)mb.addEventListener('click',function(){parallel=!parallel;"
        "mb.textContent='当前: '+(parallel?'并联':'串联');upd();});"
        "if(btn)btn.addEventListener('click',function(){parallel=true;"
        "if(mb)mb.textContent='当前: 并联';md="
        + _js_str(meter_mode)
        + ";if(r1)r1.value='"
        + str(int(round(r1)))
        + "';if(r2)r2.value='"
        + str(int(round(r2)))
        + "';sync();upd();});sync();upd();})();"
    )
    return _doc(
        register="blueprint",
        title="闭合电路欧姆定律与伏安法/测E,r表阻误差",
        subtitle="切换串并联与伏安内外接/测 E,r 表阻开关，定量观察系统误差",
        body_html=body,
        script_js=js,
    )


def _build_phys_conveyor_plank(params: dict[str, Any]) -> str:
    v0 = _safe_float(params.get("v0", 0.0), 0.0, lo=0.0, hi=10.0)
    vb = _safe_float(params.get("vb", 6.0), 6.0, lo=2.0, hi=10.0)
    mu = _safe_float(params.get("mu", 0.2), 0.2, lo=0.1, hi=0.5)
    length = _safe_float(params.get("L", 10.0), 10.0, lo=2.0, hi=15.0)
    body = f"""<section class="ctrl-bar">
  <label for="cp-v0">物块初速 <i>v</i><sub>0</sub>: <strong id="cp-v0v">{v0:.1f} m/s</strong>
    <input class="lk-slider" id="cp-v0" type="range" min="0" max="10" step="0.5" value="{v0:.1f}" aria-label="调整物块初速">
  </label>
  <label for="cp-vb">传送带速 <i>v</i><sub>带</sub>: <strong id="cp-vbv">{vb:.1f} m/s</strong>
    <input class="lk-slider" id="cp-vb" type="range" min="2" max="10" step="0.5" value="{vb:.1f}" aria-label="调整传送带速度">
  </label>
  <label for="cp-mu">摩擦因数 &mu;: <strong id="cp-muv">{mu:.2f}</strong>
    <input class="lk-slider" id="cp-mu" type="range" min="10" max="50" value="{int(round(mu * 100))}" aria-label="调整动摩擦因数">
  </label>
  <label for="cp-len">带长 <i>L</i>: <strong id="cp-lv">{length:.1f} m</strong>
    <input class="lk-slider" id="cp-len" type="range" min="2" max="15" step="0.5" value="{length:.1f}" aria-label="调整传送带长度">
  </label>
  <button type="button" id="cp-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <div class="lk-kpi"><span>共速 / 滑出时间</span><strong id="cp-k-t">3.00 s</strong></div>
  <div class="lk-kpi"><span>相对划痕 Δs</span><strong id="cp-k-ds">9.00 m</strong></div>
  <div class="lk-kpi"><span>摩擦生热 Q</span><strong id="cp-k-q">18.0 J</strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="传送带与板块模型v-t双折线划痕面积">
      <title>传送带与板块相对运动 v-t 划痕面积仪</title>
      <desc>同步展示上方滑块划痕长度与下方 v-t 图像共速拐点及相对位移三角形面积</desc>
      {_defs_4layer("cp")}
      <rect x="0" y="0" width="640" height="400" fill="url(#cp-dots)"></rect>
      <g data-s="1">
        <rect x="76" y="76" width="488" height="30" rx="15" fill="var(--surface)" stroke="var(--text)" stroke-width="2.2"></rect>
        <line id="cp-scratch" x1="108" y1="76" x2="256" y2="76" stroke="var(--accent)" stroke-width="5" stroke-linecap="round"></line>
        <rect id="cp-blk" x="108" y="42" width="44" height="32" rx="6" fill="var(--surface,#fff)" stroke="var(--accent)" stroke-width="2.4" filter="url(#cp-glow)"></rect>
        <text class="ve-el" x="320" y="34" text-anchor="middle">划痕 Δs = |x带 - x块|</text>
      </g>
      <g data-s="2" data-ref="vt">
        <line x1="76" y1="322" x2="572" y2="322" stroke="var(--text)" stroke-width="2" marker-end="url(#cp-ah-txt)"></line>
        <line x1="76" y1="322" x2="76" y2="144" stroke="var(--text)" stroke-width="2" marker-end="url(#cp-ah-txt)"></line>
        <polygon id="cp-area" points="76,220 264,220 76,322" fill="url(#cp-g-acc)"></polygon>
        <line id="cp-vb-line" x1="76" y1="220" x2="536" y2="220" stroke="var(--info)" stroke-width="2.4"></line>
        <polyline id="cp-v0-line" points="76,322 264,220 536,220" fill="none" stroke="var(--accent)" stroke-width="3"></polyline>
        <circle id="cp-eq-pt" cx="264" cy="220" r="6" fill="var(--accent)" filter="url(#cp-glow)"></circle>
        <text class="ts" x="582" y="326">t</text>
        <text class="ts" x="54" y="150">v</text>
      </g>
      <g data-s="3">
        <text class="th" id="cp-note" x="320" y="162" text-anchor="middle">共速后摩擦力突变为零</text>
        <text class="ts" x="320" y="368" text-anchor="middle">生热 Q = f·Δs (非 f·x块)</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span><span class="ve-ref" data-ref="vt">双折线 <i>v</i>-<i>t</i> 围成面积</span> 即相对位移划痕 &Delta;<i>s</i>，摩擦生热 <i>Q</i> = &mu;<i>mg</i>&middot;&Delta;<i>s</i>。</figcaption>
  <ol class="ve-cap">
    <li>判断共速拐点 <i>t</i><sub>共</sub> = |<i>v</i><sub>带</sub> &minus; <i>v</i><sub>0</sub>| / (&mu;<i>g</i>)，先核对物块加速位移是否超出带长 <i>L</i>。</li>
    <li>水平传送带达共速后摩擦力立刻消失，匀速抵达终点。</li>
    <li>生热 <i>Q</i> 乘以相对路程 &Delta;<i>s</i>，动能变化量乘以对地位移 <i>x</i><sub>块</sub>。</li>
  </ol>
</figure>
<div class="readout">
  <span class="pill" id="cp-teq">t_共 = 3.00 s | x_块 = 9.00 m</span>
  <span class="pill" id="cp-q">划痕 Δs = 9.00 m | Q = 18.0 J (m=1kg)</span>
</div>"""
    js = (
        "(function(){var sv0=document.getElementById('cp-v0'),svb=document.getElementById('cp-vb'),"
        "smu=document.getElementById('cp-mu'),sln=document.getElementById('cp-len'),"
        "v0v=document.getElementById('cp-v0v'),vbv=document.getElementById('cp-vbv'),"
        "muv=document.getElementById('cp-muv'),lv=document.getElementById('cp-lv'),"
        "ar=document.getElementById('cp-area'),vbl=document.getElementById('cp-vb-line'),"
        "v0l=document.getElementById('cp-v0-line'),ep=document.getElementById('cp-eq-pt'),"
        "blk=document.getElementById('cp-blk'),scr=document.getElementById('cp-scratch'),"
        "kt=document.getElementById('cp-k-t'),kds=document.getElementById('cp-k-ds'),kq=document.getElementById('cp-k-q'),"
        "nt=document.getElementById('cp-note'),teq=document.getElementById('cp-teq'),"
        "qo=document.getElementById('cp-q'),btn=document.getElementById('cp-reset');"
        "function upd(){var v0=sv0?+sv0.value:0,vb=svb?+svb.value:6,mu=smu?(+smu.value)/100:0.2,L=sln?+sln.value:10;"
        "if(v0v)v0v.textContent=v0.toFixed(1)+' m/s';if(vbv)vbv.textContent=vb.toFixed(1)+' m/s';"
        "if(muv)muv.textContent=mu.toFixed(2);if(lv)lv.textContent=L.toFixed(1)+' m';"
        "var g=10,a=mu*g,tNeed=Math.abs(vb-v0)/a,sgn=(vb>=v0?1:-1),xNeed=v0*tNeed+0.5*sgn*a*tNeed*tNeed;"
        "var slipOff=(xNeed>L),tAct=tNeed,xBlk=xNeed;"
        "if(slipOff){var disc=v0*v0+2*sgn*a*L;tAct=disc>=0?(-v0+Math.sqrt(disc))/(sgn*a):tNeed;xBlk=L;}"
        "var xBelt=vb*tAct,ds=Math.abs(xBelt-xBlk),q=mu*1*g*ds;"
        "var y0=322-v0*16,yb=322-vb*16,tx=Math.min(520,76+tAct*68);"
        "if(vbl){vbl.setAttribute('y1',yb.toFixed(1));vbl.setAttribute('y2',yb.toFixed(1));}"
        "var yEnd=slipOff?(322-(v0+sgn*a*tAct)*16):yb;"
        "if(v0l)v0l.setAttribute('points','76,'+y0.toFixed(1)+' '+tx.toFixed(1)+','+yEnd.toFixed(1)+' 536,'+yEnd.toFixed(1));"
        "if(ar)ar.setAttribute('points','76,'+yb.toFixed(1)+' '+tx.toFixed(1)+','+yb.toFixed(1)+' '+tx.toFixed(1)+','+yEnd.toFixed(1)+' 76,'+y0.toFixed(1));"
        "if(ep){ep.setAttribute('cx',tx.toFixed(1));ep.setAttribute('cy',yEnd.toFixed(1));}"
        "var sw=Math.min(410,Math.max(18,ds*26));"
        "if(scr){scr.setAttribute('x2',(108+sw).toFixed(1));}"
        "if(blk){blk.setAttribute('x',(108+sw*0.7).toFixed(1));}"
        "if(kt)kt.textContent=tAct.toFixed(2)+' s';if(kds)kds.textContent=ds.toFixed(2)+' m';if(kq)kq.textContent=q.toFixed(1)+' J';"
        "if(nt)nt.textContent=slipOff?'未共速已滑出末端 L!':'共速拐点 t='+tAct.toFixed(2)+'s (匀速)';"
        "if(teq)teq.textContent=(slipOff?'滑出时间 ':'t_共 = ')+tAct.toFixed(2)+' s | x_块 = '+xBlk.toFixed(2)+' m';"
        "if(qo)qo.textContent='划痕 Δs = '+ds.toFixed(2)+' m | Q = '+q.toFixed(1)+' J (m=1kg)';}"
        "[sv0,svb,smu,sln].forEach(function(el){if(el)el.addEventListener('input',upd);});"
        "if(btn)btn.addEventListener('click',function(){if(sv0)sv0.value='"
        + f"{v0:.1f}"
        + "';if(svb)svb.value='"
        + f"{vb:.1f}"
        + "';if(smu)smu.value='"
        + str(int(round(mu * 100)))
        + "';if(sln)sln.value='"
        + f"{length:.1f}"
        + "';upd();});upd();})();"
    )
    return _doc(
        register="instrument",
        title="传送带与板块相对运动 v-t 划痕仪",
        subtitle="调节初速、带速、摩擦因数与带长，实时求解共速拐点与生热面积差",
        body_html=body,
        script_js=js,
    )


def _build_phys_projectile_circle(params: dict[str, Any]) -> str:
    mode = _safe_str(params.get("mode"), "proj")
    if mode not in ("proj", "rope", "rod", "orbit"):
        mode = "proj"
    v0 = _safe_float(params.get("v0", 8.0), 8.0, lo=2.0, hi=16.0)
    hr = _safe_float(params.get("h_or_r", 2.0), 2.0, lo=1.0, hi=5.0)
    seg_mode = _seg_group(
        "pc-mode",
        "切换平抛圆周与卫星变轨模型",
        [
            ("proj", "平抛 tanθ=2tanα"),
            ("rope", "轻绳 (v≥√gR)"),
            ("rod", "轻杆 (v≥0)"),
            ("orbit", "卫星变轨"),
        ],
        mode,
    )
    body = f"""<section class="ctrl-bar">
  <label>物理模型: {seg_mode}</label>
  <label for="pc-v">初速/顶速 <i>v</i>: <strong id="pc-vv">{v0:.1f} m/s</strong>
    <input class="lk-slider" id="pc-v" type="range" min="2" max="16" step="0.5" value="{v0:.1f}" aria-label="调整速度 v">
  </label>
  <label for="pc-hr">高度/半径 <i>h</i>/<i>R</i>: <strong id="pc-hrv">{hr:.1f} m</strong>
    <input class="lk-slider" id="pc-hr" type="range" min="1" max="5" step="0.5" value="{hr:.1f}" aria-label="调整高度或半径">
  </label>
  <button type="button" id="pc-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <div class="lk-kpi"><span>当前模型</span><strong id="pc-k-m">平抛运动</strong></div>
  <div class="lk-kpi"><span>速率 v</span><strong id="pc-k-v">{v0:.1f} m/s</strong></div>
  <div class="lk-kpi"><span>临界判据 √(gR)</span><strong id="pc-k-c">{math.sqrt(10.0 * hr):.2f} m/s</strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="平抛偏向角与竖直圆周绳杆及卫星变轨">
      <title>曲线运动平抛偏角、竖直圆周绳杆双模型与卫星变轨</title>
      <desc>几何验证平抛速度反向延长线交水平位移中点、轻绳脱轨与轻杆支撑及变轨点火</desc>
      {_defs_4layer("pc")}
      <defs><clipPath id="pc-plot-clip"><rect x="28" y="24" width="584" height="340" rx="6"/></clipPath></defs>
      <rect x="0" y="0" width="640" height="400" fill="url(#pc-dots)"></rect>
      <g clip-path="url(#pc-plot-clip)">
        <g id="pc-g-proj">
          <line x1="76" y1="322" x2="574" y2="322" stroke="var(--text)" stroke-width="2"></line>
          <path id="pc-parab" class="ve-e" d="M108 92 Q278 92 448 322" stroke-width="3"></path>
          <line id="pc-disp" x1="108" y1="92" x2="448" y2="322" stroke="var(--info)" stroke-dasharray="5 4" stroke-width="2"></line>
          <line id="pc-vback" x1="278" y1="92" x2="448" y2="322" stroke="var(--accent)" stroke-dasharray="6 3" stroke-width="2.2"></line>
          <circle id="pc-mid" cx="278" cy="92" r="5.5" fill="var(--accent)" filter="url(#pc-glow)"></circle>
          <text class="ve-el" x="290" y="82">x/2 中点 (tanθ=2tanα)</text>
        </g>
        <g id="pc-g-circ" style="display:none">
          <circle cx="320" cy="196" r="112" fill="none" stroke="var(--text)" stroke-width="2.4"></circle>
          <circle cx="320" cy="196" r="5" fill="var(--text)"></circle>
          <circle cx="320" cy="84" r="9" fill="var(--accent)" filter="url(#pc-glow)"></circle>
          <line id="pc-fvec" x1="320" y1="84" x2="320" y2="148" stroke="var(--accent)" stroke-width="3" marker-end="url(#pc-ah-acc)"></line>
          <text class="ve-el lk-var" id="pc-flbl" x="342" y="124">T+mg=mv<tspan dy="-0.35em" font-size="0.72em">2</tspan><tspan dy="0.35em">/R</tspan></text>
          <text class="th" id="pc-circ-st" x="320" y="352" text-anchor="middle">最高点临界: 轻绳 √gR | 轻杆 0</text>
        </g>
        <g id="pc-g-orb" style="display:none">
          <circle cx="276" cy="200" r="22" fill="var(--accent)" filter="url(#pc-glow)"></circle>
          <circle cx="276" cy="200" r="66" fill="none" stroke="var(--info)" stroke-width="2"></circle>
          <ellipse cx="322" cy="200" rx="112" ry="88" fill="none" stroke="var(--accent)" stroke-dasharray="6 4" stroke-width="2.4"></ellipse>
          <circle cx="276" cy="200" r="158" fill="none" stroke="var(--text-2,#4c463f)" stroke-width="2"></circle>
          <text class="ve-el" x="150" y="206" text-anchor="middle">低轨近地点火加速</text>
          <text class="th" x="498" y="64" text-anchor="middle">高轨低速大周期</text>
        </g>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>平抛速度反向延长线必交水平位移中点（tan&theta;=2tan&alpha;）；轻绳最高点 <i>v</i><sub>min</sub>=&radic;(<i>gR</i>)，轻杆 <i>v</i><sub>min</sub>=0。</figcaption>
  <ol class="ve-cap">
    <li>平抛只受重力：水平 <i>x</i>=<i>v</i><sub>0</sub><i>t</i>，竖直 <i>y</i>=&frac12;<i>gt</i><sup>2</sup>，切忌把 <i>v<sub>x</sub></i> 与 <i>v<sub>y</sub></i> 混用。</li>
    <li>轻杆在最高点当 <i>v</i> &lt; &radic;(<i>gR</i>) 时提供向上支持力，<i>v</i> &gt; &radic;(<i>gR</i>) 时提供向下拉力。</li>
    <li>卫星从低轨变高轨须在近/远地点点火加速（机械能增大），但高轨稳态线速度更小。</li>
  </ol>
</figure>
<div class="readout">
  <span class="pill" id="pc-out1">平抛落地: tanθ = 2tanα | t = 0.63 s</span>
  <span class="pill" id="pc-out2">临界对比: √(gR) = 4.47 m/s</span>
</div>"""
    js = (
        "(function(){var sm=document.getElementById('pc-mode'),sv=document.getElementById('pc-v'),"
        "sh=document.getElementById('pc-hr'),vv=document.getElementById('pc-vv'),hrv=document.getElementById('pc-hrv'),"
        "gp=document.getElementById('pc-g-proj'),gc=document.getElementById('pc-g-circ'),go=document.getElementById('pc-g-orb'),"
        "par=document.getElementById('pc-parab'),dsp=document.getElementById('pc-disp'),vbk=document.getElementById('pc-vback'),mid=document.getElementById('pc-mid'),"
        "fl=document.getElementById('pc-flbl'),fv=document.getElementById('pc-fvec'),cs=document.getElementById('pc-circ-st'),"
        "km=document.getElementById('pc-k-m'),kv=document.getElementById('pc-k-v'),kc=document.getElementById('pc-k-c'),"
        "o1=document.getElementById('pc-out1'),o2=document.getElementById('pc-out2'),btn=document.getElementById('pc-reset'),md="
        + _js_str(mode)
        + ";"
        "var mLbl={proj:'平抛运动',rope:'竖直圆周轻绳',rod:'竖直圆周轻杆',orbit:'卫星变轨'};"
        "function sync(){if(!sm)return;sm.querySelectorAll('button').forEach(function(b){b.setAttribute('aria-pressed',b.getAttribute('data-val')===md?'true':'false');});}"
        "function upd(){var v=sv?+sv.value:8,hr=sh?+sh.value:2,g=10;"
        "if(vv)vv.textContent=v.toFixed(1)+' m/s';if(hrv)hrv.textContent=hr.toFixed(1)+' m';"
        "if(gp)gp.style.display=md==='proj'?'inline':'none';"
        "if(gc)gc.style.display=(md==='rope'||md==='rod')?'inline':'none';"
        "if(go)go.style.display=md==='orbit'?'inline':'none';"
        "var vcrit=Math.sqrt(g*hr);"
        "if(km)km.textContent=mLbl[md]||'平抛';if(kv)kv.textContent=v.toFixed(1)+' m/s';if(kc)kc.textContent=vcrit.toFixed(2)+' m/s';"
        "if(md==='proj'){var t=Math.sqrt(2*hr/g),x=v*t,vy=g*t,tana=hr/x,tant=vy/v;"
        "var y0=322-Math.min(230,hr*44),xEnd=Math.min(556,108+x*28),xm=108+(xEnd-108)/2;"
        "if(par)par.setAttribute('d','M108 '+y0.toFixed(1)+' Q'+xm.toFixed(1)+' '+y0.toFixed(1)+' '+xEnd.toFixed(1)+' 322');"
        "if(dsp){dsp.setAttribute('y1',y0.toFixed(1));dsp.setAttribute('x2',xEnd.toFixed(1));}"
        "if(vbk){vbk.setAttribute('x1',xm.toFixed(1));vbk.setAttribute('y1',y0.toFixed(1));vbk.setAttribute('x2',xEnd.toFixed(1));vbk.setAttribute('y2','322');}"
        "if(mid){mid.setAttribute('cx',xm.toFixed(1));mid.setAttribute('cy',y0.toFixed(1));}"
        "if(o1)o1.textContent='t='+t.toFixed(2)+'s | x='+x.toFixed(2)+'m | tanθ='+tant.toFixed(2)+'=2tanα';"
        "if(o2)o2.textContent='合速度方向反向延长过 x/2 = '+(x/2).toFixed(2)+' m';}"
        "else if(md==='rope'){var ok=v>=vcrit,T=(v*v/hr-g);"
        "if(fv){fv.setAttribute('y2',ok?'148':'114');}"
        "if(fl)fl.textContent=ok?'拉力 T='+T.toFixed(1)+'m (向下)':'已脱轨 (v < √gR)!';"
        "if(cs)cs.textContent='轻绳最高点 v_min = √(gR) = '+vcrit.toFixed(2)+' m/s';"
        "if(o1)o1.textContent=ok?'轻绳通过最高点: T/m = '+T.toFixed(1)+' m/s²':'警告: v < √gR 绳松弛脱轨!';"
        "if(o2)o2.textContent='临界速度 √(gR) = '+vcrit.toFixed(2)+' m/s';}"
        "else if(md==='rod'){var Fn=g-v*v/hr;"
        "if(fv){fv.setAttribute('y2',Fn>=0?'34':'148');}"
        "if(fl)fl.textContent=Fn>=0?'支持力 N='+Fn.toFixed(1)+'m (向上)':'拉力 T='+(-Fn).toFixed(1)+'m (向下)';"
        "if(cs)cs.textContent='轻杆最高点 v_min = 0 (临界 √gR='+vcrit.toFixed(2)+')';"
        "if(o1)o1.textContent=Fn>=0?'轻杆提供向上支持力 N/m='+Fn.toFixed(1):'轻杆提供向下拉力 T/m='+(-Fn).toFixed(1);"
        "if(o2)o2.textContent='速度翻越 √(gR)='+vcrit.toFixed(2)+' m/s 时杆力反向';}"
        "else{if(o1)o1.textContent='变轨: 低轨→高轨必点火加速 (机械能增)';if(o2)o2.textContent='稳态圆轨: 高轨低速大周期 (v∝1/√r)';}}"
        "[sv,sh].forEach(function(el){if(el)el.addEventListener('input',upd);});"
        "if(sm)sm.addEventListener('click',function(e){var b=e.target.closest('button');if(!b)return;md=b.getAttribute('data-val')||'proj';sync();upd();});"
        "if(btn)btn.addEventListener('click',function(){md="
        + _js_str(mode)
        + ";if(sv)sv.value='"
        + f"{v0:.1f}"
        + "';if(sh)sh.value='"
        + f"{hr:.1f}"
        + "';sync();upd();});sync();upd();})();"
    )
    return _doc(
        register="blueprint",
        title="平抛偏向角与竖直圆周绳杆/变轨仪",
        subtitle="四模式切换平抛推论、轻绳脱轨 vs 轻杆支持力及卫星变轨点火",
        body_html=body,
        script_js=js,
    )


def _build_phys_collision_mom_energy(params: dict[str, Any]) -> str:
    m1 = _safe_float(params.get("m1", 4.0), 4.0, lo=1.0, hi=8.0)
    m2 = _safe_float(params.get("m2", 2.0), 2.0, lo=1.0, hi=8.0)
    v1 = _safe_float(params.get("v1", 6.0), 6.0, lo=1.0, hi=8.0)
    v2 = _safe_float(params.get("v2", 0.0), 0.0, lo=-6.0, hi=4.0)
    e_rest = _safe_float(params.get("e", 1.0), 1.0, lo=0.0, hi=1.0)
    body = f"""<section class="ctrl-bar">
  <label for="cm-m1">质量 <i class="lk-var">m</i><sub>1</sub>: <strong id="cm-m1v">{m1:.0f} kg</strong>
    <input id="cm-m1" class="lk-slider" type="range" min="1" max="8" value="{int(round(m1))}" aria-label="调整质量 m1">
  </label>
  <label for="cm-m2">质量 <i class="lk-var">m</i><sub>2</sub>: <strong id="cm-m2v">{m2:.0f} kg</strong>
    <input id="cm-m2" class="lk-slider" type="range" min="1" max="8" value="{int(round(m2))}" aria-label="调整质量 m2">
  </label>
  <label for="cm-v1">初速 <i class="lk-var">v</i><sub>1</sub>: <strong id="cm-v1v">{v1:.0f} m/s</strong>
    <input id="cm-v1" class="lk-slider" type="range" min="1" max="8" value="{int(round(v1))}" aria-label="调整初速 v1">
  </label>
  <label for="cm-v2">初速 <i class="lk-var">v</i><sub>2</sub>: <strong id="cm-v2v">{v2:.0f} m/s</strong>
    <input id="cm-v2" class="lk-slider" type="range" min="-6" max="4" value="{int(round(v2))}" aria-label="调整初速 v2">
  </label>
  <label for="cm-e">恢复系数 <i class="lk-var">e</i>: <strong id="cm-ev">{e_rest:.2f}</strong>
    <input id="cm-e" class="lk-slider" type="range" min="0" max="100" value="{int(round(e_rest * 100))}" aria-label="调整碰撞恢复系数 e">
  </label>
  <button type="button" id="cm-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar">
  <span class="lk-kpi" id="cm-vout">碰后: v1' = 2.00 m/s | v2' = 8.00 m/s</span>
  <span class="lk-kpi" id="cm-eout">p总 = 24.0 kg·m/s | 动能损失 Q损 = 0.0 J</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="一维碰撞动量矢量条与动能损失堆叠图">
      <title>一维碰撞气垫导轨滑块与动量能量柱图</title>
      <desc>上区气垫导轨双滑块碰前碰后矢量速度箭，下区带符号动量矢量条与动能损失 ΔEk 条</desc>
      {_defs_4layer("pcme")}
      <rect width="640" height="400" rx="10" fill="var(--surface)" stroke="var(--border)"/>
      <rect width="640" height="400" rx="10" fill="url(#pcme-dots)"/>
      <rect x="28" y="24" width="584" height="156" rx="8" fill="var(--bg)" fill-opacity="0.55" stroke="var(--border)"/>
      <text class="th lk-halo" x="320" y="48" text-anchor="middle">气垫导轨双滑块碰前 / 碰后速度矢量</text>
      <line x1="56" y1="96" x2="584" y2="96" stroke="var(--border-bright)" stroke-width="2"/>
      <rect id="cm-c1" x="150" y="64" width="60" height="32" rx="4" fill="url(#pcme-g-info)" stroke="var(--info)" stroke-width="2"/>
      <text class="ts lk-halo" id="cm-c1-t" x="180" y="84" text-anchor="middle">m<tspan dy="0.25em" font-size="0.72em">1</tspan></text>
      <line id="cm-va1" x1="180" y1="64" x2="250" y2="64" stroke="var(--info)" stroke-width="2.4" marker-end="url(#pcme-ah-info)"/>
      <rect id="cm-c2" x="400" y="64" width="46" height="32" rx="4" fill="url(#pcme-g-acc)" stroke="var(--accent)" stroke-width="2"/>
      <text class="ts lk-halo" id="cm-c2-t" x="423" y="84" text-anchor="middle">m<tspan dy="0.25em" font-size="0.72em">2</tspan></text>
      <line id="cm-va2" x1="423" y1="64" x2="423" y2="64" stroke="var(--accent)" stroke-width="2.4" marker-end="url(#pcme-ah-acc)"/>
      <line x1="56" y1="156" x2="584" y2="156" stroke="var(--border-bright)" stroke-width="2"/>
      <rect id="cm-c1p" x="165" y="124" width="60" height="32" rx="4" fill="url(#pcme-g-info)" stroke="var(--info)" stroke-width="2"/>
      <text class="ts lk-halo" id="cm-c1p-t" x="195" y="144" text-anchor="middle">m<tspan dy="0.25em" font-size="0.72em">1</tspan></text>
      <line id="cm-vp1" x1="195" y1="124" x2="230" y2="124" stroke="var(--info)" stroke-width="2.4" marker-end="url(#pcme-ah-info)"/>
      <rect id="cm-c2p" x="415" y="124" width="46" height="32" rx="4" fill="url(#pcme-g-acc)" stroke="var(--accent)" stroke-width="2"/>
      <text class="ts lk-halo" id="cm-c2p-t" x="438" y="144" text-anchor="middle">m<tspan dy="0.25em" font-size="0.72em">2</tspan></text>
      <line id="cm-vp2" x1="438" y1="124" x2="520" y2="124" stroke="var(--accent)" stroke-width="2.4" marker-end="url(#pcme-ah-acc)"/>
      <text class="ts lk-halo" x="62" y="84">碰前</text>
      <text class="ts lk-halo" x="62" y="144">碰后</text>
      <g data-s="1">
        <line x1="186" y1="196" x2="186" y2="274" stroke="var(--border-bright)" stroke-dasharray="3 3"/>
        <text class="ts lk-halo" x="48" y="222">碰前总动量 p</text>
        <rect id="cm-pbar1" x="186" y="206" width="140" height="20" rx="3" fill="url(#pcme-g-acc)" stroke="var(--accent)" stroke-width="1.6"/>
        <text class="ts lk-halo" x="48" y="260">碰后总动量 p'</text>
        <rect id="cm-pbar2" x="186" y="244" width="140" height="20" rx="3" fill="url(#pcme-g-info)" stroke="var(--info)" stroke-width="1.6"/>
        <text class="ve-el lk-halo" id="cm-ptot-lbl" x="616" y="240" text-anchor="end">p<tspan dy="0.25em" font-size="0.72em">总</tspan><tspan dy="-0.25em"> = 24.0</tspan></text>
      </g>
      <g data-s="2" data-ref="energy">
        <text class="ts lk-halo" x="52" y="308">碰前总动能 E<tspan dy="0.25em" font-size="0.72em">k</tspan></text>
        <rect id="cm-ek0" x="190" y="292" width="320" height="22" rx="4" fill="url(#pcme-g-info)" stroke="var(--info)" stroke-width="1.5"/>
        <text class="ts lk-halo" x="52" y="344">碰后 E<tspan dy="0.25em" font-size="0.72em">k</tspan><tspan dy="-0.25em">'+Q</tspan><tspan dy="0.25em" font-size="0.72em">损</tspan></text>
        <rect id="cm-ek1" x="190" y="328" width="320" height="22" rx="4" fill="url(#pcme-g-ok)" stroke="var(--ok)" stroke-width="1.5"/>
        <rect id="cm-qloss" x="510" y="328" width="0" height="22" rx="3" fill="url(#pcme-g-risk)" stroke="var(--risk)" stroke-width="1.4"/>
      </g>
      <g data-s="3">
        <text class="th lk-halo" id="cm-svg-st" x="320" y="382" text-anchor="middle">e=1 弹性碰撞 · e=0 损失最大</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span><span class="ve-ref" data-ref="energy">矢量动量守恒</span> 始终成立（反向取负号）；总动能随恢复系数 <i class="lk-var">e</i> 减小单调损失，在完全非弹性 <i class="lk-var">e</i>=0 达最大。</figcaption>
  <ol class="ve-cap">
    <li>选定正方向，反向速度（包括轻撞重反弹）必带负号代入动量守恒。</li>
    <li>弹性碰撞（<i class="lk-var">e</i>=1）：<i class="lk-var">v</i><sub>1</sub>'=(<i class="lk-var">m</i><sub>1</sub>&minus;<i class="lk-var">m</i><sub>2</sub>)<i class="lk-var">v</i><sub>1</sub>/(<i class="lk-var">m</i><sub>1</sub>+<i class="lk-var">m</i><sub>2</sub>)（设 <i class="lk-var">v</i><sub>2</sub>=0），轻撞重必反弹。</li>
    <li>完全非弹性（<i class="lk-var">e</i>=0）两体共速，动能损失 &Delta;<i class="lk-var">E<sub>k</sub></i> 最大。</li>
  </ol>
</figure>"""
    js = (
        "(function(){var sm1=document.getElementById('cm-m1'),sm2=document.getElementById('cm-m2'),"
        "sv1=document.getElementById('cm-v1'),sv2=document.getElementById('cm-v2'),se=document.getElementById('cm-e'),"
        "m1v=document.getElementById('cm-m1v'),m2v=document.getElementById('cm-m2v'),"
        "v1v=document.getElementById('cm-v1v'),v2v=document.getElementById('cm-v2v'),ev=document.getElementById('cm-ev'),"
        "c1=document.getElementById('cm-c1'),c2=document.getElementById('cm-c2'),va1=document.getElementById('cm-va1'),va2=document.getElementById('cm-va2'),"
        "c1p=document.getElementById('cm-c1p'),c2p=document.getElementById('cm-c2p'),vp1=document.getElementById('cm-vp1'),vp2=document.getElementById('cm-vp2'),"
        "pb1=document.getElementById('cm-pbar1'),pb2=document.getElementById('cm-pbar2'),ptl=document.getElementById('cm-ptot-lbl'),"
        "ek0=document.getElementById('cm-ek0'),ek1=document.getElementById('cm-ek1'),ql=document.getElementById('cm-qloss'),"
        "st=document.getElementById('cm-svg-st'),vo=document.getElementById('cm-vout'),eo=document.getElementById('cm-eout'),"
        "btn=document.getElementById('cm-reset');"
        "function upd(){var m1=sm1?+sm1.value:4,m2=sm2?+sm2.value:2,v1=sv1?+sv1.value:6,v2=sv2?+sv2.value:0,e=se?(+se.value)/100:1;"
        "if(m1v)m1v.textContent=m1+' kg';if(m2v)m2v.textContent=m2+' kg';"
        "if(v1v)v1v.textContent=v1+' m/s';if(v2v)v2v.textContent=v2+' m/s';if(ev)ev.textContent=e.toFixed(2);"
        "var p=m1*v1+m2*v2,v1p=(m1*v1+m2*v2-m2*e*(v1-v2))/(m1+m2),v2p=(m1*v1+m2*v2+m1*e*(v1-v2))/(m1+m2),pAfter=m1*v1p+m2*v2p;"
        "var k0=0.5*m1*v1*v1+0.5*m2*v2*v2,k1=0.5*m1*v1p*v1p+0.5*m2*v2p*v2p,loss=Math.max(0,k0-k1);"
        "var w1c=34+m1*4,w2c=34+m2*4;"
        "if(c1)c1.setAttribute('width',String(w1c));if(c2)c2.setAttribute('width',String(w2c));"
        "if(c1p)c1p.setAttribute('width',String(w1c));if(c2p)c2p.setAttribute('width',String(w2c));"
        "if(va1)va1.setAttribute('x2',String(180+v1*10));if(va2)va2.setAttribute('x2',String(423+v2*10));"
        "if(vp1)vp1.setAttribute('x2',String(195+Math.max(-90,Math.min(120,v1p*10))));"
        "if(vp2)vp2.setAttribute('x2',String(438+Math.max(-90,Math.min(120,v2p*10))));"
        "var pw1=Math.min(160,Math.abs(p)*2.0),px1=p>=0?186:(186-pw1);"
        "var pw2=Math.min(160,Math.abs(pAfter)*2.0),px2=pAfter>=0?186:(186-pw2);"
        "if(pb1){pb1.setAttribute('x',px1.toFixed(1));pb1.setAttribute('width',pw1.toFixed(1));}"
        "if(pb2){pb2.setAttribute('x',px2.toFixed(1));pb2.setAttribute('width',pw2.toFixed(1));}"
        "if(ptl)ptl.textContent='p总(前)=p总(后) = '+p.toFixed(1)+' kg·m/s';"
        "var maxW=320,w0=k0>0?maxW:12,w1=k0>0?(maxW*k1/k0):12,wq=Math.max(0,w0-w1);"
        "if(ek0)ek0.setAttribute('width',w0.toFixed(1));if(ek1)ek1.setAttribute('width',w1.toFixed(1));"
        "if(ql){ql.setAttribute('x',(190+w1).toFixed(1));ql.setAttribute('width',wq.toFixed(1));}"
        "if(st)st.textContent=e===1?'弹性碰撞 (ΔEk = 0)':(e===0?'完全非弹性 (共速且损失最大)':'非弹性碰撞 (e = '+e.toFixed(2)+')');"
        "if(vo)vo.textContent='碰后: v1\\' = '+v1p.toFixed(2)+' m/s | v2\\' = '+v2p.toFixed(2)+' m/s';"
        "if(eo)eo.textContent='p总 = '+p.toFixed(1)+' kg·m/s | Q损 = '+loss.toFixed(1)+' J';}"
        "[sm1,sm2,sv1,sv2,se].forEach(function(el){if(el){el.addEventListener('input',upd);el.addEventListener('change',upd);}});"
        "if(btn)btn.addEventListener('click',function(){if(sm1)sm1.value='" + str(int(round(m1))) + "';if(sm2)sm2.value='" + str(int(round(m2))) + "';if(sv1)sv1.value='" + str(int(round(v1))) + "';if(sv2)sv2.value='" + str(int(round(v2))) + "';if(se)se.value='" + str(int(round(e_rest * 100))) + "';upd();});upd();})();"
    )
    return _doc(
        register="instrument",
        title="一维碰撞动量矢量与动能损失仪",
        subtitle="调节质量、带符号速度与恢复系数 e，验证矢量动量守恒与动能损失极值",
        body_html=body,
        script_js=js,
    )
