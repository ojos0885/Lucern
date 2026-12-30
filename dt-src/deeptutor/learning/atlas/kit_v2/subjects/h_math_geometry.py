"""Geometry experiments for senior high mathematics."""

from __future__ import annotations

import math
from typing import Any

from ..shell import (
    _JS_SEG_HELPER,
    _defs_4layer,
    _doc,
    _parse_flag,
    _safe_float,
    _safe_int,
    _safe_str,
    _seg_group,
)


def _build_hmath_conic_ecc(params: dict[str, Any]) -> str:
    ecc = _safe_float(params.get("e", 0.7), 0.7, lo=0.0, hi=2.2)
    k_val = _safe_float(params.get("k", 0.8), 0.8, lo=-2.0, hi=2.0)
    m_val = _safe_float(params.get("m", 0.4), 0.4, lo=-2.0, hi=2.0)
    axis_ticks = "".join(
        f'<line x1="{286 + t * 70}" y1="196" x2="{286 + t * 70}" y2="204" stroke="var(--border-bright)" stroke-width="1.2"/>'
        for t in (-3, -2, -1, 1, 2, 3, 4)
    ) + "".join(
        f'<line x1="282" y1="{200 - t * 70}" x2="290" y2="{200 - t * 70}" stroke="var(--border-bright)" stroke-width="1.2"/>'
        for t in (-2, -1, 1, 2)
    )
    body = f"""<section class="ctrl-bar">
  <label for="ce-e">离心率 <i>e</i>: <strong id="ce-ev">{ecc:.2f}</strong>
    <input class="lk-slider" id="ce-e" type="range" min="0" max="220" value="{int(round(ecc * 100))}" aria-label="调节离心率 e">
  </label>
  <label for="ce-k">直线斜率 <i>k</i>: <strong id="ce-kv">{k_val:.1f}</strong>
    <input class="lk-slider" id="ce-k" type="range" min="-20" max="20" value="{int(round(k_val * 10))}" aria-label="调节直线斜率 k">
  </label>
  <label for="ce-m">纵截距 <i>m</i>: <strong id="ce-mv">{m_val:.1f}</strong>
    <input class="lk-slider" id="ce-m" type="range" min="-20" max="20" value="{int(round(m_val * 10))}" aria-label="调节截距 m">
  </label>
  <button type="button" id="ce-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <div class="lk-kpi"><span>离心率 e</span><strong id="ce-k-e">{ecc:.2f}</strong></div>
  <div class="lk-kpi"><span>曲线类型</span><strong id="ce-k-t">椭圆 (0&lt;e&lt;1)</strong></div>
  <div class="lk-kpi"><span>直线联立判别</span><strong id="ce-k-d">2 交点</strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="圆锥曲线、准线与直线交点">
      <title>圆锥曲线统一离心率与直线联立判别</title>
      <desc>焦点固定为原点，调节离心率改变曲线形状，交点数包括视窗外的点</desc>
      {_defs_4layer("ce")}
      <defs><clipPath id="ce-plot-clip"><rect x="44" y="28" width="552" height="344" rx="6"/></clipPath></defs>
      <rect x="0" y="0" width="640" height="400" fill="url(#ce-dots)"></rect>
      <line x1="48" y1="200" x2="592" y2="200" stroke="var(--border-bright,#8a8175)" stroke-width="1.6" marker-end="url(#ce-ah-txt)"></line>
      <line x1="286" y1="368" x2="286" y2="32" stroke="var(--border-bright,#8a8175)" stroke-width="1.6" marker-end="url(#ce-ah-txt)"></line>
      {axis_ticks}
      <g clip-path="url(#ce-plot-clip)">
        <g data-s="1">
          <line id="ce-dir" x1="188" y1="84" x2="188" y2="340" stroke="var(--info)" stroke-dasharray="5 4" stroke-width="2"></line>
          <circle cx="286" cy="200" r="6" fill="var(--accent)" filter="url(#ce-glow)"></circle>
          <text class="ve-el lk-halo" id="ce-focus" x="296" y="218">焦点 F</text>
          <text class="ts" id="ce-dir-lbl" x="150" y="72">准线 l</text>
        </g>
        <g data-s="2" data-ref="conic">
          <path id="ce-curve1" class="ve-e" d="M220 200" fill="none" stroke-width="3"></path>
          <path id="ce-curve2" class="ve-e" d="" fill="none" stroke-width="3"></path>
          <line id="ce-asym1" x1="286" y1="200" x2="286" y2="200" stroke="var(--border-bright,#8a8175)" stroke-dasharray="4 4"></line>
          <line id="ce-asym2" x1="286" y1="200" x2="286" y2="200" stroke="var(--border-bright,#8a8175)" stroke-dasharray="4 4"></line>
        </g>
        <g data-s="3">
          <line id="ce-sec" x1="80" y1="200" x2="560" y2="200" stroke="var(--info)" stroke-width="2.2"></line>
          <circle id="ce-i1" cx="286" cy="200" r="5" fill="var(--ok)" stroke="var(--surface)" stroke-width="1.5" style="display:none"/>
          <circle id="ce-i2" cx="286" cy="200" r="5" fill="var(--ok)" stroke="var(--surface)" stroke-width="1.5" style="display:none"/>
          <text class="th lk-halo" id="ce-kind-txt" x="486" y="42" text-anchor="middle">0 &lt; e &lt; 1: 椭圆</text>
        </g>
      </g>
      <text class="ts" id="ce-delta-txt" x="320" y="388" text-anchor="middle">|PF|/d = e · 联立 Δ &gt; 0</text>
    </svg>
  </div>
  <figcaption style="padding:0 2px"><span class="fig-n"></span><span class="ve-ref" data-ref="conic">焦点与准线</span>　当 <i>e</i>&gt;0 时，曲线上任一点到焦点与到准线的距离之比为 <i>e</i>。为显示顶点，图中随 <i>e</i> 调整焦点到准线的距离。<i>e</i>=0 时单独画圆，无有限准线。</figcaption>
  <ol class="ve-cap">
    <li>椭圆的半焦距满足 <i>c</i><sup>2</sup> = <i>a</i><sup>2</sup> &minus; <i>b</i><sup>2</sup>（0 &lt; <i>e</i> = <i>c</i>/<i>a</i> &lt; 1）；双曲线 <i>c</i><sup>2</sup> = <i>a</i><sup>2</sup> + <i>b</i><sup>2</sup>（<i>e</i> &gt; 1）。</li>
    <li>双曲线渐近线斜率为 &plusmn;<i>b</i>/<i>a</i>（焦点在 <i>x</i> 轴）或 &plusmn;<i>a</i>/<i>b</i>（焦点在 <i>y</i> 轴）。</li>
    <li>将 <i>y</i>=<i>kx</i>+<i>m</i> 代入，二次项系数非零才用判别式。若消去二次项，直接解剩余方程。绿色圆点标出视窗内的交点，读数包含视窗外的交点。</li>
  </ol>
</figure>
<div class="readout">
  <span class="pill" id="ce-eqn">x² + y² = (ex + p)²</span>
  <span class="pill" id="ce-type">曲线: 椭圆 (e = 0.70)</span>
  <span class="pill" id="ce-vieta">联立 Δ &gt; 0 (2 个交点)</span>
</div>"""
    js = (
        "(function(){var se=document.getElementById('ce-e'),sk=document.getElementById('ce-k'),sm=document.getElementById('ce-m'),"
        "ev=document.getElementById('ce-ev'),kv=document.getElementById('ce-kv'),mv=document.getElementById('ce-mv'),"
        "c1=document.getElementById('ce-curve1'),c2=document.getElementById('ce-curve2'),"
        "dir=document.getElementById('ce-dir'),dlbl=document.getElementById('ce-dir-lbl'),"
        "a1=document.getElementById('ce-asym1'),a2=document.getElementById('ce-asym2'),"
        "sec=document.getElementById('ce-sec'),kt=document.getElementById('ce-kind-txt'),"
        "ke=document.getElementById('ce-k-e'),ktp=document.getElementById('ce-k-t'),kd=document.getElementById('ce-k-d'),"
        "dt=document.getElementById('ce-delta-txt'),ty=document.getElementById('ce-type'),vi=document.getElementById('ce-vieta'),"
        "btn=document.getElementById('ce-reset');"
        "function upd(){var e=se?(+se.value)/100:0.7,k=sk?(+sk.value)/10:0.8,m=sm?(+sm.value)/10:0.4;"
        "if(ev)ev.textContent=e.toFixed(2);if(kv)kv.textContent=k.toFixed(1);if(mv)mv.textContent=m.toFixed(1);"
        "var fx=286,fy=200,p=98,pEff=p,pts1=[],pts2=[];"
        # Focus at (0, 0). All plots, directrices and intersections use x² + y² = (ex + pEff)² in pixels.
        "if(e<1){pEff=Math.min(p,(1-e)*240);var a=pEff/(1-e*e),b=pEff/Math.sqrt(1-e*e);"
        "for(var i=0;i<=360;i++){var th=i*Math.PI/180,x=fx+a*(e+Math.cos(th)),y=fy-b*Math.sin(th);"
        "if(Number.isFinite(x)&&Number.isFinite(y))pts1.push((i?'L':'M')+x.toFixed(2)+' '+y.toFixed(2));}}"
        "else if(e===1){for(var i=0;i<=120;i++){var yu=-2.6+5.2*i/120,dy=yu*70,yv=fy-dy,xv=fx-p/2+(dy*dy)/(2*p);"
        "if(Number.isFinite(xv)&&Number.isFinite(yv)&&xv>=44&&xv<=596&&yv>=28&&yv<=372){"
        "pts1.push((pts1.length?'L':'M')+xv.toFixed(1)+' '+yv.toFixed(1));}}}"
        "else{pEff=Math.min(p,(e-1)*190);var q=e*e-1;"
        "for(var i=-172;i<=172;i++){var root=Math.sqrt(pEff*pEff+q*i*i),y=fy-i;"
        "var xR=fx+(root-e*pEff)/q,xL=fx-(root+e*pEff)/q;"
        "if(Number.isFinite(xR)&&xR>=44&&xR<=596)pts1.push((pts1.length?'L':'M')+xR.toFixed(2)+' '+y);"
        "if(Number.isFinite(xL)&&xL>=44&&xL<=596)pts2.push((pts2.length?'L':'M')+xL.toFixed(2)+' '+y);}}"
        "if(c1)c1.setAttribute('d',pts1.join(' ')||'M286 200');"
        "if(c2)c2.setAttribute('d',pts2.join(' '));"
        "document.getElementById('ce-focus').textContent=e===0?'圆心 O':'焦点 F';if(dir&&dlbl){if(e===0||fx-pEff/e<44){dir.style.display='none';dlbl.style.display='none';}else{"
        "var xd=fx-pEff/e;dir.style.display='inline';dlbl.style.display='inline';"
        "dir.setAttribute('x1',xd.toFixed(3));dir.setAttribute('x2',xd.toFixed(3));dlbl.setAttribute('x',Math.max(52,xd-36).toFixed(1));}}"
        "if(a1&&a2){if(e>1){var slp=Math.sqrt(e*e-1),cxH=fx-e*pEff/(e*e-1),dxA=172/Math.max(1e-4,slp),ax1=Math.max(44,cxH-dxA),ax2=Math.min(596,cxH+dxA);"
        "a1.setAttribute('x1',ax1.toFixed(1));a1.setAttribute('y1',(fy-(ax1-cxH)*slp).toFixed(1));"
        "a1.setAttribute('x2',ax2.toFixed(1));a1.setAttribute('y2',(fy-(ax2-cxH)*slp).toFixed(1));"
        "a2.setAttribute('x1',ax1.toFixed(1));a2.setAttribute('y1',(fy+(ax1-cxH)*slp).toFixed(1));"
        "a2.setAttribute('x2',ax2.toFixed(1));a2.setAttribute('y2',(fy+(ax2-cxH)*slp).toFixed(1));a1.style.display='inline';a2.style.display='inline';"
        "}else{a1.style.display='none';a2.style.display='none';}}"
        "var x1=44,x2=596,y1=fy-(k*((x1-fx)/70)+m)*70,y2=fy-(k*((x2-fx)/70)+m)*70;"
        "var yMinS=28,yMaxS=372;if(Math.abs(y2-y1)>1e-4){if(y1<yMinS){x1=x1+(x2-x1)*(yMinS-y1)/(y2-y1);y1=yMinS;}else if(y1>yMaxS){x1=x1+(x2-x1)*(yMaxS-y1)/(y2-y1);y1=yMaxS;}if(y2<yMinS){x2=x1+(x2-x1)*(yMinS-y1)/(y2-y1);y2=yMinS;}else if(y2>yMaxS){x2=x1+(x2-x1)*(yMaxS-y1)/(y2-y1);y2=yMaxS;}}"
        "if(sec){sec.setAttribute('x1',x1.toFixed(1));sec.setAttribute('y1',y1.toFixed(1));sec.setAttribute('x2',x2.toFixed(1));sec.setAttribute('y2',y2.toFixed(1));}"
        "var pu=pEff/70,A=1+k*k-e*e,B=2*(k*m-e*pu),C=m*m-pu*pu,roots=[],dstr,eps=1e-10;"
        "if(Math.abs(A)<eps){if(Math.abs(B)>eps){roots.push(-C/B);dstr='一次方程 (1 交点)';}"
        "else{dstr='常数非零 (无交点)';}}else{var disc=B*B-4*A*C;"
        "if(disc>eps){roots.push((-B-Math.sqrt(disc))/(2*A),(-B+Math.sqrt(disc))/(2*A));dstr='Δ > 0 (2 交点)';}"
        "else if(disc>=-eps){roots.push(-B/(2*A));dstr='Δ = 0 (相切)';}else{dstr='Δ < 0 (相离)';}}"
        "for(var i=0;i<2;i++){var dot=document.getElementById('ce-i'+(i+1));dot.style.display='none';"
        "if(i<roots.length){var rx=fx+70*roots[i],ry=fy-70*(k*roots[i]+m);"
        "if(rx>=44&&rx<=596&&ry>=28&&ry<=372){dot.setAttribute('cx',rx.toFixed(3));dot.setAttribute('cy',ry.toFixed(3));dot.style.display='inline';}}}"
        "var offset=Number(pu.toFixed(5));"
        "document.getElementById('ce-eqn').textContent='x²+y²=(ex+p)²，p≈'+offset+(e===0?'':'，准线 x≈'+(-pu/e).toFixed(3));"
        "var ang=Math.atan(k)*180/Math.PI;if(ang<0)ang+=180;"
        "var tp=e===0?'圆 (e = 0)':(e<1?'椭圆 (0 < e < 1)':(e===1?'抛物线 (e = 1)':'双曲线 (e > 1)'));"
        "if(kt)kt.textContent=tp;if(dt)dt.textContent='倾斜角 '+ang.toFixed(1)+'° · '+dstr;"
        "if(ke)ke.textContent=e.toFixed(2);if(ktp)ktp.textContent=tp;if(kd)kd.textContent=dstr;"
        "if(ty)ty.textContent='曲线: '+tp;if(vi)vi.textContent='联立状态: '+dstr;}"
        "[se,sk,sm].forEach(function(el){if(el)el.addEventListener('input',upd);});"
        "if(btn)btn.addEventListener('click',function(){if(se)se.value='"
        + str(int(round(ecc * 100)))
        + "';if(sk)sk.value='"
        + str(int(round(k_val * 10)))
        + "';if(sm)sm.value='"
        + str(int(round(m_val * 10)))
        + "';upd();});upd();})();"
    )
    return _doc(
        register="blueprint",
        title="圆锥曲线的离心率与直线交点",
        subtitle="拖动离心率 e 与直线斜率 k，观察椭圆、抛物线、双曲线与直线的交点",
        body_html=body,
        script_js=js,
    )


def _build_hmath_space_vec_3d(params: dict[str, Any]) -> str:
    yaw = _safe_int(params.get("yaw", 35), 35, lo=-180, hi=180)
    pitch = _safe_int(params.get("pitch", 25), 25, lo=-80, hi=80)
    line_ang = _safe_int(params.get("line_ang", 30), 30, lo=10, hi=80)
    flip_n = _parse_flag(params.get("flip_n"))
    body = f"""<section class="ctrl-bar">
  <label for="sv-yaw">方位角 &alpha;: <strong id="sv-yv">{yaw}°</strong>
    <input id="sv-yaw" class="lk-slider" type="range" min="-180" max="180" value="{yaw}" aria-label="调整三维视角方位角">
  </label>
  <label for="sv-pit">俯仰角 &beta;: <strong id="sv-pv">{pitch}°</strong>
    <input id="sv-pit" class="lk-slider" type="range" min="-80" max="80" value="{pitch}" aria-label="调整三维俯仰角">
  </label>
  <label for="sv-ang">线面角 &theta;: <strong id="sv-av">{line_ang}°</strong>
    <input id="sv-ang" class="lk-slider" type="range" min="10" max="80" value="{line_ang}" aria-label="调整线面角 θ">
  </label>
  <button type="button" id="sv-flip" class="tab-btn{" is-on" if flip_n else ""}" aria-label="翻转法向量方向">翻转法向量 n</button>
  <button type="button" id="sv-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar">
  <span class="lk-kpi" id="sv-sin">线面角 θ = {line_ang}° | ⟨d,{"−n" if flip_n else "n"}⟩ = {90 + line_ang if flip_n else 90 - line_ang}° | sinθ = {math.sin(math.radians(line_ang)):.2f}</span>
  <span class="lk-kpi" id="sv-dih">法向量方向: {"−n（线面角不变）" if flip_n else "+n（指向上方）"}</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 600 450" role="img" aria-label="三维空间坐标系法向量与线面角投影">
      <title>空间直角坐标系、法向量与线面角三维线框</title>
      <desc>长方体部分棱用虚线表示，底面上显示方向向量的正射影和垂足</desc>
      {_defs_4layer("hsv3")}
      <rect width="600" height="450" rx="10" fill="var(--surface)" stroke="var(--border)"/>
      <rect width="600" height="450" rx="10" fill="url(#hsv3-dots)"/>
      <g data-s="1">
        <path id="sv-box-back" fill="none" stroke="var(--border-bright)" stroke-width="1.4" stroke-dasharray="4 4" d=""/>
        <polygon id="sv-plane" fill="url(#hsv3-g-info)" stroke="var(--info)" stroke-width="1.8" points="160,260 360,260 400,200 200,200"/>
        <path id="sv-box" fill="none" stroke="var(--text-2)" stroke-width="1.7" d=""/>
        <text class="ts lk-halo" x="148" y="424">建系先证三轴两两垂直</text>
      </g>
      <g data-s="2" data-ref="normal">
        <line id="sv-proj" x1="290" y1="240" x2="390" y2="240" stroke="var(--border-bright)" stroke-width="1.5" stroke-dasharray="3 3"/>
        <line id="sv-drop" x1="390" y1="140" x2="390" y2="240" stroke="var(--border-bright)" stroke-width="1.5" stroke-dasharray="3 3"/>
        <polyline id="sv-rtfoot" points="380,240 380,230 390,230" fill="none" stroke="var(--ok)" stroke-width="1.6"/>
        <line id="sv-n" x1="290" y1="240" x2="290" y2="95" stroke="var(--accent)" stroke-width="2.6" marker-end="url(#hsv3-ah-acc)"/>
        <text class="ve-el lk-halo" id="sv-nl" x="298" y="98">法向量 n</text>
        <line id="sv-d" x1="290" y1="240" x2="390" y2="140" stroke="var(--info)" stroke-width="2.5" marker-end="url(#hsv3-ah-info)"/>
        <text class="t lk-halo" id="sv-dl" x="398" y="140">方向 d</text>
      </g>
      <g data-s="3">
        <text class="th lk-halo" id="sv-top-note" x="455" y="44">θ = |90° − ⟨d,n⟩|</text>
        <text class="ts lk-halo" x="435" y="424" text-anchor="middle">sinθ = |cos⟨d,n⟩| (非 cosθ)</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span><span class="ve-ref" data-ref="normal">线面角 &theta; 等于 90° 与方向向量、法向量夹角之差的绝对值</span>，故 sin&theta; = |cos&langle;<i class="lk-var">d</i>, <i class="lk-var">n</i>&rangle;|；二面角须结合图形判锐钝。</figcaption>
  <ol class="ve-cap">
    <li>让法向量与平面内两个不共线的方向向量都垂直，解方程组并取非零解。</li>
    <li>线面角公式用 sin&theta; = |<i class="lk-var">d</i> &middot; <i class="lk-var">n</i>| / (|<i class="lk-var">d</i>||<i class="lk-var">n</i>|)，切忌漏掉正余弦互换。</li>
    <li>取平面内一点 <i>A</i>，点 <i>P</i> 到平面的距离 <i class="lk-var">d</i> = |<i class="lk-var">AP</i> &middot; <i class="lk-var">n</i>| / |<i class="lk-var">n</i>|，分母不可忘除以法向量模长 |<i class="lk-var">n</i>|。</li>
  </ol>
</figure>"""
    js = (
        "(function(){var sy=document.getElementById('sv-yaw'),sp=document.getElementById('sv-pit'),"
        "sa=document.getElementById('sv-ang'),yv=document.getElementById('sv-yv'),pv=document.getElementById('sv-pv'),"
        "av=document.getElementById('sv-av'),fb=document.getElementById('sv-flip'),"
        "bx=document.getElementById('sv-box'),bxb=document.getElementById('sv-box-back'),"
        "pl=document.getElementById('sv-plane'),ln=document.getElementById('sv-n'),ld=document.getElementById('sv-d'),"
        "pj=document.getElementById('sv-proj'),dr=document.getElementById('sv-drop'),rf=document.getElementById('sv-rtfoot'),"
        "nl=document.getElementById('sv-nl'),dl=document.getElementById('sv-dl'),tn=document.getElementById('sv-top-note'),"
        "os=document.getElementById('sv-sin'),od=document.getElementById('sv-dih'),btn=document.getElementById('sv-reset'),"
        "flipped=" + ("true" if flip_n else "false") + ";"
        "function proj(x,y,z,cy,syv,cp,spv){var rx=x*cy-y*syv,ry=x*syv+y*cy;"
        "var px=295+rx*105,py=258-(z*cp-ry*spv)*105;return [px,py];}"
        "function segStr(p1,p2){return 'M'+p1[0].toFixed(1)+' '+p1[1].toFixed(1)+' L'+p2[0].toFixed(1)+' '+p2[1].toFixed(1);}"
        "function upd(){var ydeg=sy?+sy.value:35,pdeg=sp?+sp.value:25,adeg=sa?+sa.value:30;"
        "if(yv)yv.textContent=ydeg+'°';if(pv)pv.textContent=pdeg+'°';if(av)av.textContent=adeg+'°';"
        "var cy=Math.cos(ydeg*Math.PI/180),syv=Math.sin(ydeg*Math.PI/180),cp=Math.cos(pdeg*Math.PI/180),spv=Math.sin(pdeg*Math.PI/180);"
        "function P(x,y,z){return proj(x,y,z,cy,syv,cp,spv);}"
        "var V=[P(-1,-1,0),P(1,-1,0),P(1,1,0),P(-1,1,0),P(-1,-1,1.35),P(1,-1,1.35),P(1,1,1.35),P(-1,1,1.35)];"
        "var vd=[syv*cp,cy*cp,spv],fN=[[0,0,-1],[0,0,1],[0,-1,0],[0,1,0],[-1,0,0],[1,0,0]],vis=[];"
        "for(var i=0;i<6;i++){vis.push(fN[i][0]*vd[0]+fN[i][1]*vd[1]+fN[i][2]*vd[2]>1e-6);}"
        "var edges=[[0,1,0,2],[1,2,0,5],[2,3,0,3],[3,0,0,4],[4,5,1,2],[5,6,1,5],[6,7,1,3],[7,4,1,4],[0,4,2,4],[1,5,2,5],[2,6,3,5],[3,7,3,4]];"
        "var backArr=[],frontArr=[];"
        "for(var j=0;j<edges.length;j++){var e=edges[j],sStr=segStr(V[e[0]],V[e[1]]);"
        "if(vis[e[2]]||vis[e[3]])frontArr.push(sStr);else backArr.push(sStr);}"
        "if(bxb)bxb.setAttribute('d',backArr.join(' '));if(bx)bx.setAttribute('d',frontArr.join(' '));"
        "if(pl)pl.setAttribute('points',[V[0],V[1],V[2],V[3]].map(function(pt){return pt[0].toFixed(1)+','+pt[1].toFixed(1);}).join(' '));"
        "var o=P(0,0,0),nz=flipped?-1.25:1.25,np=P(0,0,nz);"
        "var thR=adeg*Math.PI/180,dx=1.15*Math.cos(thR),dz=1.15*Math.sin(thR),dp=P(dx,0,dz),fp=P(dx,0,0);"
        "if(ln){ln.setAttribute('x1',o[0].toFixed(1));ln.setAttribute('y1',o[1].toFixed(1));ln.setAttribute('x2',np[0].toFixed(1));ln.setAttribute('y2',np[1].toFixed(1));}"
        "var nvx=np[0]-o[0],nvy=np[1]-o[1],nvl=Math.hypot(nvx,nvy)||1;"
        "if(nl){nl.setAttribute('x',(np[0]+nvx/nvl*14).toFixed(1));nl.setAttribute('y',(np[1]+nvy/nvl*14+(nvy>2?12:-4)).toFixed(1));nl.setAttribute('text-anchor',nvx<-3?'end':(nvx>3?'start':'middle'));nl.textContent=flipped?'翻转 -n':'法向量 n';}"
        "if(ld){ld.setAttribute('x1',o[0].toFixed(1));ld.setAttribute('y1',o[1].toFixed(1));ld.setAttribute('x2',dp[0].toFixed(1));ld.setAttribute('y2',dp[1].toFixed(1));}"
        "var dvx=dp[0]-o[0],dvy=dp[1]-o[1],dvl=Math.hypot(dvx,dvy)||1;"
        "if(dl){dl.setAttribute('x',(dp[0]+dvx/dvl*14).toFixed(1));dl.setAttribute('y',(dp[1]+dvy/dvl*14+(dvy>2?12:2)).toFixed(1));dl.setAttribute('text-anchor',dvx<-3?'end':'start');}"
        "if(pj){pj.setAttribute('x1',o[0].toFixed(1));pj.setAttribute('y1',o[1].toFixed(1));pj.setAttribute('x2',fp[0].toFixed(1));pj.setAttribute('y2',fp[1].toFixed(1));}"
        "if(dr){dr.setAttribute('x1',dp[0].toFixed(1));dr.setAttribute('y1',dp[1].toFixed(1));dr.setAttribute('x2',fp[0].toFixed(1));dr.setAttribute('y2',fp[1].toFixed(1));}"
        "if(rf){var rs=0.14,ra1=P(dx-rs,0,0),ra2=P(dx-rs,0,rs),ra3=P(dx,0,rs);"
        "rf.setAttribute('points',ra1[0].toFixed(1)+','+ra1[1].toFixed(1)+' '+ra2[0].toFixed(1)+','+ra2[1].toFixed(1)+' '+ra3[0].toFixed(1)+','+ra3[1].toFixed(1));}"
        "if(fb){if(flipped)fb.classList.add('is-on');else fb.classList.remove('is-on');}"
        "var normal=flipped?'−n':'n',dn=flipped?(90+adeg):(90-adeg),sval=Math.sin(thR);"
        "if(tn)tn.textContent='θ='+adeg+'° | ⟨d,'+normal+'⟩='+dn+'°';"
        "if(os)os.textContent='线面角 θ='+adeg+'° | ⟨d,'+normal+'⟩='+dn+'° | sinθ=|cos⟨d,'+normal+'⟩|≈'+sval.toFixed(2);"
        "if(od)od.textContent='法向量: '+(flipped?'−n（线面角不变）':'+n（指向上方）');}"
        "[sy,sp,sa].forEach(function(el){if(el){el.addEventListener('input',upd);el.addEventListener('change',upd);}});"
        "if(fb)fb.addEventListener('click',function(){flipped=!flipped;upd();});"
        "if(btn)btn.addEventListener('click',function(){flipped="
        + ("true" if flip_n else "false")
        + ";if(sy)sy.value='"
        + str(yaw)
        + "';if(sp)sp.value='"
        + str(pitch)
        + "';if(sa)sa.value='"
        + str(line_ang)
        + "';upd();});upd();})();"
    )
    return _doc(
        register="blueprint",
        title="空间向量法向量与线面角三维投影",
        subtitle="转动视角，比较法向量翻转前后的向量夹角和线面角",
        body_html=body,
        script_js=js,
    )


def _build_hmath_line_circle(params: dict[str, Any]) -> str:
    mode = _safe_str(params.get("mode"), "line_circle")
    if mode not in ("slope_angle", "line_circle", "circle_circle"):
        mode = "line_circle"
    alpha_deg = _safe_int(params.get("alpha", 60), 60, lo=0, hi=175)
    d_val = _safe_float(params.get("d", 1.8), 1.8, lo=0.0, hi=5.0)
    r_val = _safe_float(params.get("r", 2.5), 2.5, lo=1.0, hi=4.0)
    seg_mode = _seg_group(
        "hlc-mode",
        "切换直线斜率与圆的位置关系",
        [
            ("slope_angle", "倾斜角与斜率"),
            ("line_circle", "直线与圆位置"),
            ("circle_circle", "圆与圆位置"),
        ],
        mode,
    )
    body = f"""<section class="ctrl-bar">
  {seg_mode}
  <label for="hlc-ang">倾斜角 α: <strong id="hlc-av">{alpha_deg}°</strong>
    <input class="lk-slider" id="hlc-ang" type="range" min="0" max="175" value="{alpha_deg}" aria-label="调整直线倾斜角">
  </label>
  <label for="hlc-d">距离 d: <strong id="hlc-dv">{d_val:.1f}</strong>
    <input class="lk-slider" id="hlc-d" type="range" min="0" max="50" value="{int(round(d_val * 10))}" aria-label="调整圆心到直线的距离或两圆圆心距 d">
  </label>
  <label for="hlc-r">半径 r: <strong id="hlc-rv">{r_val:.1f}</strong>
    <input class="lk-slider" id="hlc-r" type="range" min="10" max="40" value="{int(round(r_val * 10))}" aria-label="调整半径 r">
  </label>
  <button type="button" id="hlc-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <div class="lk-kpi"><span>斜率或两圆半径</span><strong id="hlc-k1">1.73</strong></div>
  <div class="lk-kpi"><span>几何判定</span><strong id="hlc-k2">d &lt; r 相交</strong></div>
  <div class="lk-kpi"><span>计算结果</span><strong id="hlc-k3">L = 3.47</strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="直线倾斜角斜率与直线圆位置关系等比例坐标系">
      <title>直线倾斜角、斜率与圆的弦长几何实验室</title>
      <desc>1:1 等比例坐标系演示倾斜角α与斜率k映射，以及点到直线距离d与半径r构成的垂径直角三角形</desc>
      {_defs_4layer("hlc")}
      <rect width="640" height="400" rx="10" fill="var(--surface)" stroke="var(--border)"/>
      <rect width="640" height="400" rx="10" fill="url(#hlc-dots)"/>
      <line x1="60" y1="210" x2="580" y2="210" stroke="var(--border-bright)" stroke-width="1.5" marker-end="url(#hlc-ah-txt)"/>
      <line x1="300" y1="364" x2="300" y2="36" stroke="var(--border-bright)" stroke-width="1.5" marker-end="url(#hlc-ah-txt)"/>
      <g data-s="1">
        <circle id="hlc-c1" cx="300" cy="210" r="{r_val * 36:.1f}" fill="url(#hlc-g-info)" stroke="var(--info)" stroke-width="2.4"/>
        <circle id="hlc-c2" cx="440" cy="210" r="54" fill="url(#hlc-g-acc)" stroke="var(--accent)" stroke-width="2.2" style="display:none"/>
        <defs><clipPath id="hlc-plot"><rect x="30" y="24" width="580" height="334"/></clipPath></defs>
        <line clip-path="url(#hlc-plot)" id="hlc-line" x1="120" y1="280" x2="500" y2="110" stroke="var(--accent)" stroke-width="2.6"/>
        <path id="hlc-arc" fill="none" stroke="var(--ok)" stroke-width="2.2" d="M336 210 A36 36 0 0 0 318 179"/>
      </g>
      <g data-s="2">
        <line id="hlc-perp" x1="300" y1="210" x2="354" y2="174" stroke="var(--ok)" stroke-width="2.2" stroke-dasharray="5 3"/>
        <line id="hlc-rad" x1="300" y1="210" x2="390" y2="210" stroke="var(--text-2)" stroke-width="1.6" stroke-dasharray="3 3"/>
        <circle id="hlc-p1" cx="390" cy="210" r="4.5" fill="var(--accent)"/>
        <circle id="hlc-p2" cx="270" cy="140" r="4.5" fill="var(--accent)"/>
        <text class="ve-el lk-halo" id="hlc-dlbl" x="490" y="64" text-anchor="middle">d</text>
      </g>
      <g data-s="3">
        <text class="th lk-halo" id="hlc-foot" x="320" y="380" text-anchor="middle">d &lt; r 相交 | 半弦 = √(r<tspan dy="-0.35em" font-size="0.72em">2</tspan><tspan dy="0.35em">-d</tspan><tspan dy="-0.35em" font-size="0.72em">2</tspan><tspan dy="0.35em">)</tspan></text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>直线倾斜角 <i>&alpha;</i> &isin; [0&deg;, 180&deg;) 时，<i>&alpha;</i> = 90&deg; 斜率不存在；判断直线与圆的位置关系优先用几何法比较圆心到直线的距离 <i>d</i> 与半径 <i>r</i>。</figcaption>
  <ol class="ve-cap">
    <li>钝角倾斜角（90&deg; &lt; <i>&alpha;</i> &lt; 180&deg;）对应负斜率 <i>k</i> = tan <i>&alpha;</i> &lt; 0，随 <i>&alpha;</i> 增大而增大。</li>
    <li>直线与圆相交时，弦长 <i>L</i> 满足 <i>r</i><sup>2</sup> = <i>d</i><sup>2</sup> + (<i>L</i>/2)<sup>2</sup>。</li>
    <li>两圆外离 <i>d</i> &gt; <i>R</i> + <i>r</i>；外切 <i>d</i> = <i>R</i> + <i>r</i>；相交 |<i>R</i> &minus; <i>r</i>| &lt; <i>d</i> &lt; <i>R</i> + <i>r</i>。若两圆半径相等且圆心重合，两圆重合。内切时 <i>d</i>=|<i>R</i>−<i>r</i>|&gt;0，内含时 <i>d</i>&lt;|<i>R</i>−<i>r</i>|。</li>
  </ol>
</figure>"""
    js = (
        "(function(){"
        + _JS_SEG_HELPER
        + "var sa=document.getElementById('hlc-ang'),sd=document.getElementById('hlc-d'),sr=document.getElementById('hlc-r'),"
        "av=document.getElementById('hlc-av'),dv=document.getElementById('hlc-dv'),rv=document.getElementById('hlc-rv'),"
        "k1=document.getElementById('hlc-k1'),k2=document.getElementById('hlc-k2'),k3=document.getElementById('hlc-k3'),"
        "c1=document.getElementById('hlc-c1'),c2=document.getElementById('hlc-c2'),ln=document.getElementById('hlc-line'),"
        "arc=document.getElementById('hlc-arc'),prp=document.getElementById('hlc-perp'),rad=document.getElementById('hlc-rad'),"
        "p1=document.getElementById('hlc-p1'),p2=document.getElementById('hlc-p2'),dl=document.getElementById('hlc-dlbl'),"
        "ft=document.getElementById('hlc-foot'),btn=document.getElementById('hlc-reset');"
        "var scX=36,scY=36,ox=300,oy=210;"
        "function px(x){return ox+x*scX;}function py(y){return oy-y*scY;}"
        "function upd(){var md=_gs('hlc-mode','line_circle'),ag=sa?+sa.value:60,dv0=sd?+sd.value/10:1.8,rv0=sr?+sr.value/10:2.5;"
        "if(av)av.textContent=ag+'°';if(dv)dv.textContent=dv0.toFixed(1);if(rv)rv.textContent=rv0.toFixed(1);"
        "var is90=(Math.abs(ag-90)<1),aRad=ag*Math.PI/180;"
        "var kTxt=is90?'不存在 (⊥x轴)':Math.tan(aRad).toFixed(2);"
        "if(k1)k1.textContent=md==='circle_circle'?'R=1.5, r='+rv0.toFixed(1):kTxt;"
        "if(c1){c1.style.display=md==='slope_angle'?'none':'inline';c1.setAttribute('cx',String(ox));c1.setAttribute('cy',String(oy));c1.setAttribute('r',(rv0*scX).toFixed(1));}"
        "if(c2){c2.style.display=md==='circle_circle'?'inline':'none';c2.setAttribute('cx',px(dv0).toFixed(1));c2.setAttribute('cy',String(oy));c2.setAttribute('r',(1.5*scX).toFixed(1));}"
        "var showLine=(md!=='circle_circle');"
        "if(ln)ln.style.display=showLine?'inline':'none';if(arc)arc.style.display=md==='slope_angle'?'inline':'none';"
        "if(prp)prp.style.display=md==='line_circle'?'inline':'none';if(rad)rad.style.display=md==='line_circle'?'inline':'none';"
        "if(md==='slope_angle'){var tx=Math.cos(aRad),ty=Math.sin(aRad);if(ln){ln.setAttribute('x1',px(-4*tx).toFixed(1));ln.setAttribute('y1',py(-4*ty).toFixed(1));ln.setAttribute('x2',px(4*tx).toFixed(1));ln.setAttribute('y2',py(4*ty).toFixed(1));}"
        "if(arc){arc.setAttribute('d','M'+(ox+36)+' '+oy+' A36 36 0 0 0 '+(ox+36*tx).toFixed(1)+' '+(oy-36*ty).toFixed(1));}"
        "if(p1)p1.style.display='none';if(p2)p2.style.display='none';if(dl){dl.setAttribute('x','490');dl.setAttribute('y','64');dl.textContent='α='+ag+'°';}"
        "if(k2)k2.textContent=is90?'垂直 x 轴':(ag===0?'与 x 轴重合，k=0':(ag<90?'锐角 k>0':'钝角 k<0'));"
        "if(k3)k3.textContent='k = '+kTxt;if(ft)ft.textContent='倾斜角 α='+ag+'° · 斜率 k = '+kTxt;}"
        "else if(md==='line_circle'){var nx=-Math.sin(aRad),ny=Math.cos(aRad),tx=Math.cos(aRad),ty=Math.sin(aRad);"
        "var fx=dv0*nx,fy=dv0*ny;"
        "if(ln){ln.setAttribute('x1',px(fx-4.5*tx).toFixed(1));ln.setAttribute('y1',py(fy-4.5*ty).toFixed(1));ln.setAttribute('x2',px(fx+4.5*tx).toFixed(1));ln.setAttribute('y2',py(fy+4.5*ty).toFixed(1));}"
        "if(prp){prp.setAttribute('x1',String(ox));prp.setAttribute('y1',String(oy));prp.setAttribute('x2',px(fx).toFixed(1));prp.setAttribute('y2',py(fy).toFixed(1));}"
        "if(dl){dl.setAttribute('x',px(fx*0.5-tx*0.95).toFixed(1));dl.setAttribute('y',py(fy*0.5-ty*0.95).toFixed(1));dl.textContent='d='+dv0.toFixed(1);}"
        "var diff=rv0*rv0-dv0*dv0;"
        "if(rad)rad.style.display=diff>0?'inline':'none';if(diff>0){var half=Math.sqrt(diff);if(p1){p1.style.display='inline';p1.setAttribute('cx',px(fx+half*tx).toFixed(1));p1.setAttribute('cy',py(fy+half*ty).toFixed(1));}"
        "if(p2){p2.style.display='inline';p2.setAttribute('cx',px(fx-half*tx).toFixed(1));p2.setAttribute('cy',py(fy-half*ty).toFixed(1));}"
        "if(rad){rad.setAttribute('x2',px(fx+half*tx).toFixed(1));rad.setAttribute('y2',py(fy+half*ty).toFixed(1));}"
        "if(k2)k2.textContent='d < r 相交 (2交点)';if(k3)k3.textContent='弦长 L ≈ '+(2*half).toFixed(2);if(ft)ft.textContent='垂径: L = 2√(r²-d²) ≈ '+(2*half).toFixed(2);}"
        "else if(rv0===dv0){if(p1){p1.style.display='inline';p1.setAttribute('cx',px(fx).toFixed(1));p1.setAttribute('cy',py(fy).toFixed(1));}"
        "if(p2)p2.style.display='none';if(k2)k2.textContent='d = r 相切 (1切点)';if(k3)k3.textContent='只有切点，无弦';if(ft)ft.textContent='临界相切: d=r='+rv0.toFixed(1);}"
        "else{if(p1)p1.style.display='none';if(p2)p2.style.display='none';if(k2)k2.textContent='d > r 相离 (0交点)';if(k3)k3.textContent='最近距离 = '+(dv0-rv0).toFixed(2);if(ft)ft.textContent='相离: 最小距 d-r = '+(dv0-rv0).toFixed(2);}"
        "}else{if(p1)p1.style.display='none';if(p2)p2.style.display='none';var R2=1.5,sumR=rv0+R2,difR=Math.abs(rv0-R2);"
        "var rel=dv0===0&&rv0===R2?'重合 (无穷多条公切线)':dv0>sumR+1e-9?'外离 (4条公切线)':(Math.abs(dv0-sumR)<1e-9?'外切 (3条公切线)':(dv0>difR+1e-9?'相交 (2条公切线)':(Math.abs(dv0-difR)<1e-9?'内切 (1条公切线)':'内含 (0条公切线)')));"
        "if(dl){dl.setAttribute('x',px(dv0*0.5).toFixed(1));dl.setAttribute('y',String(oy-22));dl.textContent='d='+dv0.toFixed(1);}"
        "if(k2)k2.textContent=rel;if(k3)k3.textContent='|R-r|='+difR.toFixed(1)+', R+r='+sumR.toFixed(1);if(ft)ft.textContent='两圆判定: '+rel;}}"
        "_bs('hlc-mode',upd);"
        "[sa,sd,sr].forEach(function(el){if(el){el.addEventListener('input',upd);el.addEventListener('change',upd);}});"
        "if(btn)btn.addEventListener('click',function(){_ss('hlc-mode','"
        + mode
        + "');if(sa)sa.value='"
        + str(alpha_deg)
        + "';if(sd)sd.value='"
        + str(int(round(d_val * 10)))
        + "';if(sr)sr.value='"
        + str(int(round(r_val * 10)))
        + "';upd();});upd();})();"
    )
    return _doc(
        register="blueprint",
        title="直线倾斜角斜率与直线圆位置关系仪",
        subtitle="1:1 等比例坐标系动态联动倾斜角斜率、垂径弦长公式及两圆公切线判定",
        body_html=body,
        script_js=js,
    )
