"""University Linear Algebra Kit v2 interactive template builders (8 templates)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from ..shell import (
    _JS_SEG_HELPER,
    _defs_4layer,
    _defs_4layer_extra,
    _doc,
    _js_str,
    _safe_float,
    _safe_int,
    _safe_str,
    _seg_group,
    _seg_group_extra,
    _slider,
)


def _build_linalg_transform_det(params: dict[str, Any]) -> str:
    mode = _safe_str(params.get("mode"), "2d_det")
    if mode not in ("2d_det", "3d_cube", "ab_ba", "svd"):
        mode = "2d_det"
    a_v = _safe_float(params.get("a"), 1.5, -2.5, 2.5)
    b_v = _safe_float(params.get("b"), 0.5, -2.5, 2.5)
    c_v = _safe_float(params.get("c"), 0.0, -2.5, 2.5)
    d_v = _safe_float(params.get("d"), 1.2, -2.5, 2.5)
    ai, bi, ci, di = (int(round(x * 10)) for x in (a_v, b_v, c_v, d_v))
    det = a_v * d_v - b_v * c_v
    seg_mode = _seg_group(
        "lt-mode",
        "选择线性变换与行列式视图",
        [("2d_det", "2D 有向面积"), ("3d_cube", "3D 体积倍率"), ("ab_ba", "AB vs BA"), ("svd", "SVD 分解")],
        mode,
    )
    body = f"""<section class="ctrl-bar">
  <label>变换视图: {seg_mode}</label>
  <label for="lt-a">a: <strong id="lt-av">{a_v:.1f}</strong>
    <input class="lk-slider" id="lt-a" type="range" min="-25" max="25" value="{ai}" aria-label="调整矩阵元素 a">
  </label>
  <label for="lt-b">b: <strong id="lt-bv">{b_v:.1f}</strong>
    <input class="lk-slider" id="lt-b" type="range" min="-25" max="25" value="{bi}" aria-label="调整矩阵元素 b">
  </label>
  <label for="lt-c">c: <strong id="lt-cv">{c_v:.1f}</strong>
    <input class="lk-slider" id="lt-c" type="range" min="-25" max="25" value="{ci}" aria-label="调整矩阵元素 c">
  </label>
  <label for="lt-d">d: <strong id="lt-dv">{d_v:.1f}</strong>
    <input class="lk-slider" id="lt-d" type="range" min="-25" max="25" value="{di}" aria-label="调整矩阵元素 d">
  </label>
  <button type="button" id="lt-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <div class="lk-kpi"><span>行列式 det(A)</span><strong id="lt-k-d">{det:.2f}</strong></div>
  <div class="lk-kpi"><span>矩阵秩 r(A)</span><strong id="lt-k-r">2</strong></div>
  <div class="lk-kpi"><span>几何定向</span><strong id="lt-k-o">正向保定向</strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="线性变换矩阵列空间、行列式有向面积与 SVD 分解图">
      <title>矩阵线性变换、有向面积 det(A) 与 SVD 几何图</title>
      <desc>展示单位正方形经矩阵 A 变换后的平行四边形面积与定向、AB与BA非交换性及奇异值分解椭圆</desc>
      {_defs_4layer("lt")}
      <defs><clipPath id="lt-plot-clip"><rect x="38" y="34" width="342" height="330" rx="6"/></clipPath></defs>
      <rect x="0" y="0" width="640" height="400" fill="url(#lt-dots)"></rect>
      <g data-s="1">
        <line x1="38" y1="220" x2="380" y2="220" stroke="var(--border-bright,#8a8175)" stroke-width="1.4" marker-end="url(#lt-ah-txt)"></line>
        <line x1="196" y1="364" x2="196" y2="34" stroke="var(--border-bright,#8a8175)" stroke-width="1.4" marker-end="url(#lt-ah-txt)"></line>
        <polygon id="lt-unit" points="196,220 264,220 264,152 196,152" fill="none" stroke="var(--text-2,#4c463f)" stroke-dasharray="5 4" stroke-width="1.6"></polygon>
        <text class="ts" x="46" y="48">虚线: 单位方阵面积 = 1</text>
      </g>
      <g data-s="2" clip-path="url(#lt-plot-clip)">
        <g id="lt-grid"></g>
        <polygon id="lt-para" points="196,220 298,220 332,138 230,138" fill="url(#lt-g-info)" stroke="var(--info,#1e4e79)" stroke-width="2.4"></polygon>
        <line id="lt-v1" class="ve-e" x1="196" y1="220" x2="298" y2="220" stroke="var(--accent,#b6572b)" stroke-width="3" marker-end="url(#lt-ah-acc)"></line>
        <line id="lt-v2" class="ve-e" x1="196" y1="220" x2="230" y2="138" stroke="var(--ok,#1e6f43)" stroke-width="3" marker-end="url(#lt-ah-ok)"></line>
        <text class="ve-el lk-var" id="lt-l1" x="304" y="214">a<tspan dy="0.25em" font-size="0.72em">1</tspan></text>
        <text class="ts lk-var" id="lt-l2" x="234" y="132">a<tspan dy="0.25em" font-size="0.72em">2</tspan></text>
      </g>
      <g data-s="3">
        <rect x="398" y="54" width="218" height="288" rx="10" fill="var(--surface,#fff)" stroke="var(--border-bright,#8a8175)" stroke-width="1.6"></rect>
        <text class="th" id="lt-rtitle" x="507" y="92" text-anchor="middle">有向面积与放缩律</text>
        <path id="lt-subsvg" fill="none" stroke="var(--accent,#b6572b)" stroke-width="2.4" d="M452 184 A55 34 0 1 0 562 184 A55 34 0 1 0 452 184"></path>
        <text class="ts lk-var" id="lt-s1" x="507" y="264" text-anchor="middle">det(A) = ad - bc = {det:.2f}</text>
        <text class="ve-el lk-var" id="lt-s2" x="507" y="302" text-anchor="middle">det(2A) = 2<tspan dy="-0.35em" font-size="0.72em">2</tspan><tspan dy="0.35em"> det(A) = {4 * det:.2f}</tspan></text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>矩阵第 1、2 列分别是基向量 <i>e</i><sub>1</sub>, <i>e</i><sub>2</sub> 的落点；<strong>det(<i>A</i>) 是有向面积缩放倍率</strong>，det(<i>A</i>) = 0 时平面坍缩降秩为直线。</figcaption>
  <ol class="ve-cap">
    <li>det(<i>A</i>) &gt; 0 保持右手定向；det(<i>A</i>) &lt; 0 发生镜像翻转；|det(<i>A</i>)| &lt; 0.05 列线性相关坍缩。</li>
    <li><i>n</i> 阶方阵数乘满足 det(<i>kA</i>) = <i>k<sup>n</sup></i> det(<i>A</i>)，如 2 阶阵放缩 2 倍面积变为 4 倍！</li>
    <li>矩阵乘法 <i>AB</i> 一般不等于 <i>BA</i>；任何实矩阵均可分解为旋转 <i>V</i><sup>T</sup> &rarr; 拉伸 &Sigma; &rarr; 旋转 <i>U</i>。</li>
  </ol>
</figure>
<div class="readout">
  <span class="pill" id="lt-det">det(A) = {det:.2f}</span>
  <span class="pill" id="lt-det2">det(2A) = 4·det(A) = {4 * det:.2f}</span>
  <span class="pill" id="lt-rank">秩 r(A) = 2</span>
  <span class="pill" id="lt-orient">定向: 正向保定向</span>
</div>"""
    js = (
        "(function(){var sm=document.getElementById('lt-mode'),sa=document.getElementById('lt-a'),sb=document.getElementById('lt-b'),"
        "sc=document.getElementById('lt-c'),sd=document.getElementById('lt-d'),av=document.getElementById('lt-av'),"
        "bv=document.getElementById('lt-bv'),cv=document.getElementById('lt-cv'),dv=document.getElementById('lt-dv'),"
        "kd=document.getElementById('lt-k-d'),kr=document.getElementById('lt-k-r'),ko=document.getElementById('lt-k-o'),"
        "gd=document.getElementById('lt-grid'),pr=document.getElementById('lt-para'),v1=document.getElementById('lt-v1'),"
        "v2=document.getElementById('lt-v2'),l1=document.getElementById('lt-l1'),l2=document.getElementById('lt-l2'),"
        "rt=document.getElementById('lt-rtitle'),ss=document.getElementById('lt-subsvg'),s1=document.getElementById('lt-s1'),"
        "s2=document.getElementById('lt-s2'),o1=document.getElementById('lt-det'),o2=document.getElementById('lt-det2'),"
        "o3=document.getElementById('lt-rank'),o4=document.getElementById('lt-orient'),btn=document.getElementById('lt-reset'),md="
        + _js_str(mode)
        + ";"
        "function sync(){if(!sm)return;sm.querySelectorAll('button').forEach(function(b){b.setAttribute('aria-pressed',b.getAttribute('data-val')===md?'true':'false');});}"
        "var NS=(document.querySelector('svg')||{}).namespaceURI||'';function mk(t,at){var e=document.createElementNS(NS,t);for(var k in at)e.setAttribute(k,String(at[k]));return e;}"
        "function upd(){var a=sa?(+sa.value)/10:1.5,b=sb?(+sb.value)/10:0.5,"
        "c=sc?(+sc.value)/10:0,d=sd?(+sd.value)/10:1.2;"
        "if(av)av.textContent=a.toFixed(1);if(bv)bv.textContent=b.toFixed(1);if(cv)cv.textContent=c.toFixed(1);if(dv)dv.textContent=d.toFixed(1);"
        "var ox=196,oy=220,scP=62,p0=[ox,oy],p1=[ox+a*scP,oy-c*scP],p2=[ox+b*scP,oy-d*scP],p3=[ox+(a+b)*scP,oy-(c+d)*scP];"
        "var det=a*d-b*c,col=Math.abs(det)<0.05?'var(--risk,#b83227)':(det>0?'var(--info,#1e4e79)':'var(--warn,#9a5700)');"
        "while(gd&&gd.firstChild)gd.removeChild(gd.firstChild);"
        "function clipSeg(x0,y0,x1,y1){var xmin=40,xmax=378,ymin=36,ymax=362;function cd(x,y){return (x<xmin?1:(x>xmax?2:0))|(y<ymin?4:(y>ymax?8:0));}var c0=cd(x0,y0),c1=cd(x1,y1);while(true){if(!(c0|c1))return [x0,y0,x1,y1];if(c0&c1)return null;var co=c0?c0:c1,nx=0,ny=0;if(co&8){nx=x0+(x1-x0)*(ymax-y0)/(y1-y0);ny=ymax;}else if(co&4){nx=x0+(x1-x0)*(ymin-y0)/(y1-y0);ny=ymin;}else if(co&2){ny=y0+(y1-y0)*(xmax-x0)/(x1-x0);nx=xmax;}else{ny=y0+(y1-y0)*(xmin-x0)/(x1-x0);nx=xmin;}if(co===c0){x0=nx;y0=ny;c0=cd(x0,y0);}else{x1=nx;y1=ny;c1=cd(x1,y1);}}}"
        "var gSegs=[[ox,oy,p1[0],p1[1]],[ox,oy,p2[0],p2[1]]];"
        "if(gd){for(var i=-1;i<=2;i++){"
        "var sA=clipSeg(ox+i*a*scP-b*scP,oy-i*c*scP+d*scP,ox+i*a*scP+2*b*scP,oy-i*c*scP-2*d*scP);"
        "if(sA){gSegs.push(sA);gd.appendChild(mk('line',{x1:sA[0].toFixed(1),y1:sA[1].toFixed(1),x2:sA[2].toFixed(1),y2:sA[3].toFixed(1),stroke:'var(--border-bright,#8a8175)','stroke-opacity':'0.45','stroke-width':'1'}));}"
        "var sB=clipSeg(ox-a*scP+i*b*scP,oy+c*scP-i*d*scP,ox+2*a*scP+i*b*scP,oy-2*c*scP-i*d*scP);"
        "if(sB){gSegs.push(sB);gd.appendChild(mk('line',{x1:sB[0].toFixed(1),y1:sB[1].toFixed(1),x2:sB[2].toFixed(1),y2:sB[3].toFixed(1),stroke:'var(--border-bright,#8a8175)','stroke-opacity':'0.45','stroke-width':'1'}));}}}"
        "if(pr){pr.setAttribute('points',[p0,p1,p3,p2].map(function(p){return p[0].toFixed(1)+','+p[1].toFixed(1);}).join(' '));pr.setAttribute('fill',col);pr.setAttribute('fill-opacity','0.24');pr.setAttribute('stroke',col);}"
        "if(v1){v1.setAttribute('x2',p1[0].toFixed(1));v1.setAttribute('y2',p1[1].toFixed(1));}"
        "if(v2){v2.setAttribute('x2',p2[0].toFixed(1));v2.setAttribute('y2',p2[1].toFixed(1));}"
        "var pXs=[p0[0],p1[0],p2[0],p3[0]],pYs=[p0[1],p1[1],p2[1],p3[1]];"
        "var pL=Math.min.apply(null,pXs),pR=Math.max.apply(null,pXs),pT=Math.min.apply(null,pYs),pB=Math.max.apply(null,pYs);"
        "function segHitBox(ax,ay,bx,by,x0,y0,x1,y1){if(Math.max(ax,bx)<x0||Math.min(ax,bx)>x1||Math.max(ay,by)<y0||Math.min(ay,by)>y1)return 0;var dx=bx-ax,dy=by-ay;if(dx*dx+dy*dy<1e-4)return 1;var ts=[0,0.5,1];for(var q=0;q<4;q++){var c=q<2?(q?x1:x0):(q>2?y1:y0),t=q<2?(c-ax)/dx:(c-ay)/dy;if(t>0&&t<1)ts.push(t);}for(var q=0;q<ts.length;q++){var px=ax+ts[q]*dx,py=ay+ts[q]*dy;if(px>=x0&&px<=x1&&py>=y0&&py<=y1)return 1;}return 0;}"
        "function placeLbl(el,pt,isSec,otherPt){if(!el)return;"
        "var dx=pt[0]-ox,dy=pt[1]-oy,ln=Math.hypot(dx,dy)||1,ux=dx/ln,uy=dy/ln;"
        "var dirs=[[ux,uy],[ux,-uy],[1,0],[-1,0],[0,1],[0,-1],[0.7,0.7],[-0.7,0.7],[0.7,-0.7],[-0.7,-0.7]];"
        "var bestX=pt[0]+14,bestY=pt[1]+(isSec?-10:16),bestAnc='start',bestBad=1e9;"
        "for(var rs=14;rs<=54;rs+=10){for(var di=0;di<dirs.length;di++){"
        "var tx=Math.max(54,Math.min(358,pt[0]+dirs[di][0]*rs)),ty=Math.max(66,Math.min(354,pt[1]+dirs[di][1]*rs));"
        "var anc=dirs[di][0]<-0.2?'end':'start',x0=anc==='end'?tx-24:tx-2,x1=anc==='end'?tx+2:tx+24,y0=ty-15,y1=ty+5,bad=0;"
        "if(x1>pL-2&&x0<pR+2&&y1>pT-2&&y0<pB+2){if(!(x0>=pL+1&&x1<=pR-1&&y0>=pT+1&&y1<=pB-1))bad+=20;}"
        "if(x1>194&&x0<266&&y1>150&&y0<222){if(!(x0>=197&&x1<=263&&y0>=153&&y1<=219))bad+=20;}"
        "if(y0<222&&y1>218)bad+=15;if(x0<198&&x1>194)bad+=15;if(x0<180&&y0<58)bad+=15;"
        "for(var gi=0;gi<gSegs.length;gi++){if(segHitBox(gSegs[gi][0],gSegs[gi][1],gSegs[gi][2],gSegs[gi][3],x0,y0,x1,y1)){bad+=12;break;}}"
        "if(otherPt&&Math.abs(tx-otherPt[0])<28&&Math.abs(ty-otherPt[1])<18)bad+=25;"
        "if(bad<bestBad){bestBad=bad;bestX=tx;bestY=ty;bestAnc=anc;if(!bad){el.setAttribute('x',bestX.toFixed(1));el.setAttribute('y',bestY.toFixed(1));el.setAttribute('text-anchor',bestAnc);return [bestX,bestY];}}}}"
        "el.setAttribute('x',bestX.toFixed(1));el.setAttribute('y',bestY.toFixed(1));el.setAttribute('text-anchor',bestAnc);return [bestX,bestY];}"
        "var p1Pos=placeLbl(l1,p1,false,null);placeLbl(l2,p2,true,p1Pos);"
        "var tr=a*a+b*b+c*c+d*d,disc=Math.sqrt(Math.max(0,tr*tr-4*det*det));"
        "var sig1=Math.sqrt(Math.max(0,(tr+disc)/2)),sig2=Math.sqrt(Math.max(0,(tr-disc)/2));"
        "if(rt&&ss&&s1&&s2){if(md==='svd'){rt.textContent='SVD: Vᵀ → Σ → U';var rx=Math.max(14,Math.min(64,sig1*26)),ry=Math.max(6,Math.min(52,sig2*26));"
        "ss.setAttribute('d','M'+(507-rx).toFixed(1)+' 176 A'+rx.toFixed(1)+' '+ry.toFixed(1)+' 0 1 0 '+(507+rx).toFixed(1)+' 176 A'+rx.toFixed(1)+' '+ry.toFixed(1)+' 0 1 0 '+(507-rx).toFixed(1)+' 176');"
        "s1.textContent='σ₁='+sig1.toFixed(2)+', σ₂='+sig2.toFixed(2);s2.textContent='面积缩放 σ₁·σ₂ = |det| = '+Math.abs(det).toFixed(2);}"
        "else if(md==='ab_ba'){rt.textContent='复合 AB vs BA';ss.setAttribute('d','M444 146 L494 146 L494 196 L444 196 Z M524 152 L582 170 L560 212 Z');"
        "s1.textContent='A 乘 B=[[0,1],[1,0]] 对调两列';s2.textContent='一般 AB ≠ BA (非交换)';}"
        "else if(md==='3d_cube'){rt.textContent='3D 立方体 det(kA)=k³';ss.setAttribute('d','M466 156 L526 156 L552 132 L492 132 Z M466 156 L466 212 L526 212 L526 156 M526 212 L552 188 L552 132');"
        "s1.textContent='2阶 det(2A)=4det(A)';s2.textContent='3阶 det(2A)=8det(A)!';}"
        "else{rt.textContent='有向面积与放缩律';ss.setAttribute('d','M456 206 L536 206 L556 146 L476 146 Z');"
        "s1.textContent='det(A) = '+det.toFixed(2);s2.textContent='det(2A) = 4det = '+(4*det).toFixed(2);}}"
        "var rnk=(Math.abs(a)<1e-3&&Math.abs(b)<1e-3&&Math.abs(c)<1e-3&&Math.abs(d)<1e-3)?0:(Math.abs(det)<0.05?1:2);"
        "var ori=rnk<2?'共线坍缩降秩 (det≈0)':(det>0?'正向保定向 (det > 0)':'镜像翻转定向 (det < 0)');"
        "if(kd)kd.textContent=det.toFixed(2);if(kr)kr.textContent=String(rnk);if(ko)ko.textContent=ori;"
        "if(o1)o1.textContent='det(A) = '+det.toFixed(2);if(o2)o2.textContent='det(2A) = 4·det(A) = '+(4*det).toFixed(2);"
        "if(o3)o3.textContent='秩 r(A) = '+rnk;if(o4)o4.textContent='定向: '+ori;}"
        "if(sm)sm.addEventListener('click',function(e){var b=e.target.closest('button');if(!b)return;md=b.getAttribute('data-val')||'2d_det';sync();upd();});"
        "[sa,sb,sc,sd].forEach(function(el){if(el)el.addEventListener('input',upd);});"
        "if(btn)btn.addEventListener('click',function(){md="
        + _js_str(mode)
        + ";if(sa)sa.value='"
        + str(ai)
        + "';if(sb)sb.value='"
        + str(bi)
        + "';if(sc)sc.value='"
        + str(ci)
        + "';if(sd)sd.value='"
        + str(di)
        + "';sync();upd();});sync();upd();})();"
    )
    return _doc(
        register="blueprint",
        title="矩阵线性变换、有向面积 det(A) 与 SVD 几何仪",
        subtitle="调节 2×2 矩阵元素观察网格变形、行列式正负定向与 kⁿ 倍率定律",
        body_html=body,
        script_js=js,
    )


def _build_linalg_gauss_rref_stepper(params: dict[str, Any]) -> str:
    mode = _safe_str(params.get("mode"), "solve_ab")
    if mode not in ("solve_ab", "inv_ae"):
        mode = "solve_ab"
    step = _safe_int(params.get("step"), 2, 0, 5)
    seg_mode = _seg_group("lg-mode", "选择增广矩阵求解或伴随初等行求逆", [("solve_ab", "[A|b] 求解 (禁列变换)"), ("inv_ae", "[A|E]→[E|A⁻¹] 行求逆")], mode)
    body = f"""<section class="ctrl-bar">
  {seg_mode}
  <button type="button" id="lg-prev" aria-label="上一步消元">上一步</button>
  <label for="lg-step">步数: <strong id="lg-sv">{step}/5</strong>
    <input id="lg-step" class="lk-slider" type="range" min="0" max="5" value="{step}" aria-label="选择高斯消元步骤">
  </label>
  <button type="button" id="lg-next" aria-label="下一步消元">下一步</button>
  <button type="button" id="lg-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar">
  <span class="lk-kpi" id="lg-step-r">当前步数 = {step} / 5</span>
  <span class="lk-kpi" id="lg-op">初等变换: r₂ - 2r₁</span>
  <span class="lk-kpi" id="lg-cols">主元列: 第1,3列 | 自由列: 第2列</span>
  <span class="lk-kpi" id="lg-rank">秩 r(A) = 2</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="高斯消元 REF 到 RREF 步进矩阵图">
      <title>高斯消元与行最简形 RREF 步进器</title>
      <desc>括号矩阵排布、左乘初等阵连线、绿色主元列与琥珀色自由列底色标识</desc>
      {_defs_4layer("lgrs")}
      <rect width="640" height="400" rx="10" fill="var(--surface)" stroke="var(--border)"/>
      <rect width="640" height="400" rx="10" fill="url(#lgrs-dots)"/>
      <g data-s="1">
        <rect x="28" y="42" width="166" height="236" rx="8" fill="var(--bg)" fill-opacity="0.55" stroke="var(--border-bright)" stroke-width="1.4"/>
        <text class="th lk-halo" x="111" y="72" text-anchor="middle">左乘初等阵 E<tspan dy="0.25em" font-size="0.72em">k</tspan></text>
        <path d="M52,102 L42,102 L42,248 L52,248" fill="none" stroke="var(--text)" stroke-width="2"/>
        <path d="M170,102 L180,102 L180,248 L170,248" fill="none" stroke="var(--text)" stroke-width="2"/>
        <g id="lg-ek"></g>
        <rect x="28" y="294" width="166" height="38" rx="6" fill="url(#lgrs-g-risk)" stroke="var(--risk)" stroke-width="1.4"/>
        <text class="ts lk-halo" id="lg-guard" x="111" y="318" text-anchor="middle">增广阵禁止列变换!</text>
      </g>
      <line x1="196" y1="175" x2="234" y2="175" stroke="var(--accent)" stroke-width="2.4" marker-end="url(#lgrs-ah-acc)"/>
      <g data-s="2">
        <rect x="240" y="42" width="372" height="236" rx="8" fill="var(--bg)" fill-opacity="0.55" stroke="var(--accent)" stroke-width="1.6"/>
        <text class="th lk-halo" id="lg-mtitle" x="426" y="72" text-anchor="middle">当前增广矩阵 [A | b]</text>
        <path d="M276,100 L264,100 L264,250 L276,250" fill="none" stroke="var(--text)" stroke-width="2.2"/>
        <path d="M576,100 L588,100 L588,250 L576,250" fill="none" stroke="var(--text)" stroke-width="2.2"/>
        <g id="lg-mat"></g>
      </g>
      <g data-s="3">
        <text class="ve-el lk-halo" id="lg-stage" x="426" y="314" text-anchor="middle">第 2 步: 消去第 1 列下方</text>
        <text class="ts lk-halo" id="lg-pivinfo" x="426" y="346" text-anchor="middle">主元列: x<tspan dy="0.25em" font-size="0.72em">1</tspan><tspan dy="-0.25em">, x</tspan><tspan dy="0.25em" font-size="0.72em">3</tspan><tspan dy="-0.25em"> | 自由列: x</tspan><tspan dy="0.25em" font-size="0.72em">2</tspan></text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>解方程组 [<i class="lk-var">A</i> | <i class="lk-var">b</i>] 与求逆 [<i class="lk-var">A</i> | <i class="lk-var">E</i>] 只能做<strong>初等行变换</strong>（等价于左乘可逆阵 <i class="lk-var">E<sub>k</sub></i>），严禁对列作线性组合。</figcaption>
  <ol class="ve-cap">
    <li>前向消元将矩阵化为行阶梯形（REF），每个非零行首个非零元为主元，主元个数即秩 <i class="lk-var">r</i>(<i class="lk-var">A</i>)。</li>
    <li>回代并把主元化为 1 得唯一行最简形（RREF）：主元列为单位向量，其余列对应自由变量。</li>
    <li>对 [<i class="lk-var">A</i> | <i class="lk-var">E</i>] 只做行变换化至 [<i class="lk-var">E</i> | <i class="lk-var">A</i><sup>&minus;1</sup>]，左半区一旦出现全零行即说明 <i class="lk-var">A</i> 奇异不可逆。</li>
  </ol>
</figure>"""
    js = (
        "(function(){var sm=document.getElementById('lg-mode'),ss=document.getElementById('lg-step'),bp=document.getElementById('lg-prev'),"
        "bn=document.getElementById('lg-next'),sv=document.getElementById('lg-sv'),ek=document.getElementById('lg-ek'),"
        "mt=document.getElementById('lg-mat'),gd=document.getElementById('lg-guard'),mtt=document.getElementById('lg-mtitle'),"
        "st=document.getElementById('lg-stage'),pi=document.getElementById('lg-pivinfo'),o1=document.getElementById('lg-step-r'),"
        "o2=document.getElementById('lg-op'),o3=document.getElementById('lg-cols'),o4=document.getElementById('lg-rank'),"
        "btn=document.getElementById('lg-reset'),md='" + mode + "';"
        "var NS=(document.querySelector('svg')||{}).namespaceURI||'';function mk(t,at,tx){var e=document.createElementNS(NS,t);for(var k in at)e.setAttribute(k,String(at[k]));if(tx!==undefined)e.textContent=tx;return e;}"
        "var solveS=["
        "{op:'初始 [A|b]',ek:[[1,0,0],[0,1,0],[0,0,1]],m:[[1,2,1,4],[2,4,3,11],[-1,-2,1,2]],piv:[0,0],msg:'第0步: 选 (1,1)=1 作首主元'},"
        "{op:'r₂ ← r₂ - 2r₁',ek:[[1,0,0],[-2,1,0],[0,0,1]],m:[[1,2,1,4],[0,0,1,3],[-1,-2,1,2]],piv:[0,0],msg:'第1步: 消去第1列第2行'},"
        "{op:'r₃ ← r₃ + r₁',ek:[[1,0,0],[0,1,0],[1,0,1]],m:[[1,2,1,4],[0,0,1,3],[0,0,2,6]],piv:[1,2],msg:'第2步: 第2列全0,跳至第3列!'},"
        "{op:'r₃ ← r₃ - 2r₂ (REF)',ek:[[1,0,0],[0,1,0],[0,-2,1]],m:[[1,2,1,4],[0,0,1,3],[0,0,0,0]],piv:[1,2],msg:'第3步: 得 REF, 秩 r(A)=2'},"
        "{op:'r₁ ← r₁ - r₂',ek:[[1,-1,0],[0,1,0],[0,0,1]],m:[[1,2,0,1],[0,0,1,3],[0,0,0,0]],piv:[0,0],msg:'第4步: 回代消去主元上方'},"
        "{op:'完成 RREF (特解+齐次)',ek:[[1,0,0],[0,1,0],[0,0,1]],m:[[1,2,0,1],[0,0,1,3],[0,0,0,0]],piv:[1,2],msg:'第5步: x=(1,0,3)ᵀ+k(-2,1,0)ᵀ'}];"
        "var invS=["
        "{op:'初始 [A|E]',ek:[[1,0],[0,1]],m:[[1,2,1,0],[1,3,0,1]],piv:[0,0],msg:'第0步: 增广阵 [A | E] 准备求逆'},"
        "{op:'r₂ ← r₂ - r₁',ek:[[1,0],[-1,1]],m:[[1,2,1,0],[0,1,-1,1]],piv:[1,1],msg:'第1步: 化为上三角 REF'},"
        "{op:'主元已为 1',ek:[[1,0],[0,1]],m:[[1,2,1,0],[0,1,-1,1]],piv:[1,1],msg:'第2步: 右下主元恰为 1'},"
        "{op:'r₁ ← r₁ - 2r₂',ek:[[1,-2],[0,1]],m:[[1,0,3,-2],[0,1,-1,1]],piv:[0,0],msg:'第3步: 向上回代消去 2'},"
        "{op:'核验 A·A⁻¹ = E',ek:[[1,0],[0,1]],m:[[1,0,3,-2],[0,1,-1,1]],piv:[0,0],msg:'第4步: 左侧已变为单位阵 E'},"
        "{op:'完成 [E | A⁻¹]',ek:[[1,0],[0,1]],m:[[1,0,3,-2],[0,1,-1,1]],piv:[1,1],msg:'第5步: A⁻¹=[[3,-2],[-1,1]]'}];"
        "function upd(){var k=ss?Math.max(0,Math.min(5,+ss.value)):2;"
        "if(sv)sv.textContent=k+'/5';var cur=(md==='solve_ab'?solveS:invS)[k];"
        "if(gd)gd.textContent=md==='solve_ab'?'增广阵禁止列变换!':'[A|E] 仅用初等行变换!';"
        "if(mtt)mtt.textContent=md==='solve_ab'?'当前增广矩阵 [A | b]':'当前增广矩阵 [A | E]';"
        "while(ek&&ek.firstChild)ek.removeChild(ek.firstChild);while(mt&&mt.firstChild)mt.removeChild(mt.firstChild);"
        "if(ek){var nr=cur.ek.length;for(var r=0;r<nr;r++)for(var c=0;c<nr;c++){"
        "ek.appendChild(mk('text',{x:(nr===3?68+c*42:86+c*50).toFixed(1),y:(134+r*44).toFixed(1),'class':'ts lk-halo','text-anchor':'middle'},String(cur.ek[r][c])));}}"
        "if(mt){var nr=cur.m.length,nc=cur.m[0].length,split=md==='solve_ab'?3:2,dx=76,x0=314;"
        "if(md==='solve_ab'){mt.appendChild(mk('rect',{x:(x0-24).toFixed(1),y:'100',width:'48',height:'150',rx:'4',fill:'url(#lgrs-g-ok)',opacity:'0.45'}));"
        "mt.appendChild(mk('rect',{x:(x0+dx-24).toFixed(1),y:'100',width:'48',height:'150',rx:'4',fill:'url(#lgrs-g-acc)',opacity:'0.35'}));"
        "mt.appendChild(mk('rect',{x:(x0+2*dx-24).toFixed(1),y:'100',width:'48',height:'150',rx:'4',fill:'url(#lgrs-g-ok)',opacity:'0.45'}));}"
        "mt.appendChild(mk('line',{x1:(x0+split*dx-dx*0.48).toFixed(1),y1:'98',x2:(x0+split*dx-dx*0.48).toFixed(1),y2:'252',stroke:'var(--border-bright)','stroke-dasharray':'4 3','stroke-width':'1.6'}));"
        "for(var r=0;r<nr;r++)for(var c=0;c<nc;c++){var isPiv=(r===cur.piv[0]&&c===cur.piv[1]);"
        "if(isPiv)mt.appendChild(mk('rect',{x:(x0+c*dx-18).toFixed(1),y:(112+r*44).toFixed(1),width:'36',height:'30',rx:'5',fill:'var(--surface)',stroke:'var(--accent)','stroke-width':'2'}));"
        "mt.appendChild(mk('text',{x:(x0+c*dx).toFixed(1),y:(132+r*44).toFixed(1),'class':isPiv?'ve-el lk-halo':'t lk-halo','text-anchor':'middle'},String(cur.m[r][c])));}}"
        "if(st)st.textContent=cur.msg;"
        "var pTxt=md==='solve_ab'?'主元列: x₁, x₃ | 自由列: x₂':'全部主元列 (满秩可逆)';"
        "if(pi)pi.textContent=pTxt;if(o1)o1.textContent='当前步数 = '+k+' / 5';"
        "if(o2)o2.textContent='初等变换: '+cur.op;if(o3)o3.textContent=pTxt;if(o4)o4.textContent='秩 r(A) = 2';}"
        "if(sm){var btns=sm.querySelectorAll('button');for(var i=0;i<btns.length;i++){(function(bt){bt.addEventListener('click',function(){md=bt.getAttribute('data-val')||bt.value;for(var j=0;j<btns.length;j++){btns[j].setAttribute('aria-pressed',btns[j]===bt?'true':'false');}upd();});})(btns[i]);}}"
        "if(bp)bp.addEventListener('click',function(){if(ss){ss.value=String(Math.max(0,(+ss.value)-1));upd();}});"
        "if(bn)bn.addEventListener('click',function(){if(ss){ss.value=String(Math.min(5,(+ss.value)+1));upd();}});"
        "if(ss){ss.addEventListener('input',upd);ss.addEventListener('change',upd);}"
        f"if(btn)btn.addEventListener('click',function(){{md='{mode}';if(ss)ss.value='{step}';"
        "if(sm){var btns=sm.querySelectorAll('button');for(var j=0;j<btns.length;j++)btns[j].setAttribute('aria-pressed',btns[j].getAttribute('data-val')===md?'true':'false');}upd();});upd();})();"
    )
    return _doc(
        register="instrument",
        title="高斯消元与行最简形 RREF 步进器",
        subtitle="单步追踪初等矩阵左乘、主元列/自由列识别与 [A|E]→[E|A⁻¹] 行求逆",
        body_html=body,
        script_js=js,
    )


def _build_linalg_four_subspaces(params: dict[str, Any]) -> str:
    view = _safe_str(params.get("view"), "strang")
    if view not in ("strang", "span_3d"):
        view = "strang"
    m_v = _safe_int(params.get("m"), 3, 2, 4)
    n_v = _safe_int(params.get("n"), 3, 2, 4)
    r_v = _safe_int(params.get("r"), 2, 1, min(4, m_v, n_v))
    seg_view = _seg_group("lf-view", "选择四基本子空间或三维张成视图", [("strang", "Strang 四空间"), ("span_3d", "ℝ³ 张成基底")], view)
    body = f"""<section class="ctrl-bar">
  {seg_view}
  <label for="lf-m">行数 <i class="lk-var">m</i>: <strong id="lf-mv">{m_v}</strong>
    <input id="lf-m" class="lk-slider" type="range" min="2" max="4" value="{m_v}" aria-label="调整矩阵行数 m">
  </label>
  <label for="lf-n">列数 <i class="lk-var">n</i>: <strong id="lf-nv">{n_v}</strong>
    <input id="lf-n" class="lk-slider" type="range" min="2" max="4" value="{n_v}" aria-label="调整矩阵列数 n">
  </label>
  <label for="lf-r">秩 <i class="lk-var">r</i>: <strong id="lf-rv">{r_v}</strong>
    <input id="lf-r" class="lk-slider" type="range" min="1" max="4" value="{r_v}" aria-label="调整矩阵秩 r">
  </label>
  <button type="button" id="lf-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar">
  <span class="lk-kpi" id="lf-rowcol">dim Row(A) = dim Col(A) = {r_v}</span>
  <span class="lk-kpi" id="lf-null">dim Null(A) = {n_v - r_v}</span>
  <span class="lk-kpi" id="lf-nullt">dim Null(Aᵀ) = {m_v - r_v}</span>
  <span class="lk-kpi" id="lf-orth">正交残差 e ⊥ Col(A)</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="Strang 四大基本子空间正交补与投影图">
      <title>Gilbert Strang 四大基本子空间对称图</title>
      <desc>输入 ℝⁿ 到输出 ℝᵐ 弧形映射箭、垂直正交角标与维度比例联动</desc>
      {_defs_4layer("lfss")}
      <rect width="640" height="400" rx="10" fill="var(--surface)" stroke="var(--border)"/>
      <rect width="640" height="400" rx="10" fill="url(#lfss-dots)"/>
      <g data-s="1">
        <text class="th lk-halo" id="lf-in" x="155" y="42" text-anchor="middle">输入空间 ℝ<tspan dy="-0.35em" font-size="0.72em">3</tspan><tspan dy="0.35em"> (dim=3)</tspan></text>
        <text class="th lk-halo" id="lf-out" x="485" y="42" text-anchor="middle">输出空间 ℝ<tspan dy="-0.35em" font-size="0.72em">3</tspan><tspan dy="0.35em"> (dim=3)</tspan></text>
      </g>
      <g data-s="2">
        <g id="lf-g-strang">
          <rect id="lf-rowb" x="44" y="64" width="222" height="145" rx="8" fill="url(#lfss-g-info)" stroke="var(--info)" stroke-width="2"/>
          <text class="t lk-halo" id="lf-rowt" x="155" y="138" text-anchor="middle">Row(A) · dim = 2</text>
          <rect id="lf-nulb" x="44" y="232" width="222" height="92" rx="8" fill="url(#lfss-g-acc)" stroke="var(--accent)" stroke-width="2"/>
          <text class="t lk-halo" id="lf-nult" x="155" y="278" text-anchor="middle">Null(A) · dim = 1</text>
          <rect id="lf-colb" x="374" y="64" width="222" height="145" rx="8" fill="url(#lfss-g-ok)" stroke="var(--ok)" stroke-width="2"/>
          <text class="t lk-halo" id="lf-colt" x="485" y="138" text-anchor="middle">Col(A) · dim = 2</text>
          <rect id="lf-nltb" x="374" y="232" width="222" height="92" rx="8" fill="var(--bg)" stroke="var(--border-bright)" stroke-width="2"/>
          <text class="t lk-halo" id="lf-nltt" x="485" y="278" text-anchor="middle">Null(Aᵀ) · dim = 1</text>
          <rect id="lf-rt1" x="148" y="209" width="14" height="14" fill="none" stroke="var(--info)" stroke-width="1.6"/>
          <rect id="lf-rt2" x="478" y="209" width="14" height="14" fill="none" stroke="var(--ok)" stroke-width="1.6"/>
          <text class="ve-el lk-halo" id="lf-orth1" x="128" y="225" text-anchor="end">⊥</text>
          <text class="ve-el lk-halo" id="lf-orth2" x="458" y="225" text-anchor="end">⊥</text>
          <path id="lf-map1" fill="none" stroke="var(--info)" stroke-width="2.4" marker-end="url(#lfss-ah-info)" d="M266 132 C305 106, 335 106, 370 132"/>
          <path id="lf-map2" fill="none" stroke="var(--accent)" stroke-dasharray="5 3" stroke-width="2" marker-end="url(#lfss-ah-acc)" d="M266 278 C310 260, 335 236, 366 219"/>
          <circle cx="370" cy="132" r="14" fill="url(#lfss-halo)"/>
          <circle id="lf-zero-dot" cx="374" cy="219" r="5" fill="var(--accent)" stroke="var(--surface)" stroke-width="1.6"/>
          <text class="ts lk-halo" id="lf-zero-lbl" x="384" y="223">0</text>
          <text class="ts lk-halo" x="320" y="80" text-anchor="middle">Ax<tspan dy="0.25em" font-size="0.72em">r</tspan><tspan dy="-0.25em"> = b</tspan></text>
          <text class="ts lk-halo" x="316" y="302" text-anchor="middle">Ax<tspan dy="0.25em" font-size="0.72em">n</tspan><tspan dy="-0.25em"> = 0</tspan></text>
        </g>
        <g id="lf-g-3d" style="display:none">
          <line x1="320" y1="220" x2="495" y2="220" stroke="var(--border-bright)" stroke-width="1.6" marker-end="url(#lfss-ah-txt)"/>
          <line x1="320" y1="220" x2="320" y2="76" stroke="var(--border-bright)" stroke-width="1.6" marker-end="url(#lfss-ah-txt)"/>
          <line x1="320" y1="220" x2="215" y2="302" stroke="var(--border-bright)" stroke-width="1.6" marker-end="url(#lfss-ah-txt)"/>
          <polygon id="lf-3d-span" points="320,220 432,196 364,274 252,298" fill="url(#lfss-g-ok)" stroke="var(--ok)" stroke-width="1.8" opacity="0.72"/>
          <line id="lf-3d-v1" x1="320" y1="220" x2="432" y2="196" stroke="var(--accent)" stroke-width="2.8" marker-end="url(#lfss-ah-acc)"/>
          <line id="lf-3d-v2" x1="320" y1="220" x2="252" y2="298" stroke="var(--info)" stroke-width="2.8" marker-end="url(#lfss-ah-info)"/>
          <line id="lf-3d-v3" x1="320" y1="220" x2="320" y2="108" stroke="var(--ok)" stroke-width="2.8" marker-end="url(#lfss-ah-ok)" style="display:none"/>
          <text class="ve-el lk-halo" id="lf-3d-lbl" x="456" y="106" text-anchor="middle">Col(A) 3D 张成子空间</text>
        </g>
      </g>
      <g data-s="3">
        <text class="th lk-halo" id="lf-proj" x="320" y="366" text-anchor="middle">最小二乘: e = b - Ax̂ ⊥ Col(A)</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>秩-零化度定理：输入维数 <strong><i class="lk-var">r</i> + (<i class="lk-var">n</i> &minus; <i class="lk-var">r</i>) = <i class="lk-var">n</i></strong>，输出维数 <strong><i class="lk-var">r</i> + (<i class="lk-var">m</i> &minus; <i class="lk-var">r</i>) = <i class="lk-var">m</i></strong>；行空间与零空间严格正交。</figcaption>
  <ol class="ve-cap">
    <li>任意 <i class="lk-var">x</i> 可唯一分解为 <i class="lk-var">x<sub>r</sub></i> &isin; Row(<i class="lk-var">A</i>) 与 <i class="lk-var">x<sub>n</sub></i> &isin; Null(<i class="lk-var">A</i>)，其中 <i class="lk-var">Ax<sub>n</sub></i> = 0。</li>
    <li>方程 <i class="lk-var">Ax</i> = <i class="lk-var">b</i> 无解时，最小二乘解 <i class="lk-var">x&#770;</i> 使残差 <i class="lk-var">e</i> = <i class="lk-var">b</i> &minus; <i class="lk-var">Ax&#770;</i> 落入 Null(<i class="lk-var">A</i><sup>T</sup>)，满足正规方程 <i class="lk-var">A</i><sup>T</sup><i class="lk-var">Ax&#770;</i> = <i class="lk-var">A</i><sup>T</sup><i class="lk-var">b</i>。</li>
    <li>列满秩（<i class="lk-var">r</i> = <i class="lk-var">n</i>）时 Null(<i class="lk-var">A</i>) = {0} 解唯一；行满秩（<i class="lk-var">r</i> = <i class="lk-var">m</i>）时 Null(<i class="lk-var">A</i><sup>T</sup>) = {0} 必有解。</li>
  </ol>
</figure>"""
    js = (
        "(function(){var sv=document.getElementById('lf-view'),sm=document.getElementById('lf-m'),sn=document.getElementById('lf-n'),"
        "sr=document.getElementById('lf-r'),mv=document.getElementById('lf-mv'),nv=document.getElementById('lf-nv'),rv=document.getElementById('lf-rv'),"
        "tin=document.getElementById('lf-in'),tout=document.getElementById('lf-out'),rt=document.getElementById('lf-rowt'),"
        "nt=document.getElementById('lf-nult'),ct=document.getElementById('lf-colt'),nlt=document.getElementById('lf-nltt'),"
        "rb=document.getElementById('lf-rowb'),nb=document.getElementById('lf-nulb'),cb=document.getElementById('lf-colb'),nlb=document.getElementById('lf-nltb'),"
        "rt1=document.getElementById('lf-rt1'),rt2=document.getElementById('lf-rt2'),"
        "o1t=document.getElementById('lf-orth1'),o2t=document.getElementById('lf-orth2'),mp1=document.getElementById('lf-map1'),mp2=document.getElementById('lf-map2'),"
        "zd=document.getElementById('lf-zero-dot'),zl=document.getElementById('lf-zero-lbl'),gs=document.getElementById('lf-g-strang'),g3=document.getElementById('lf-g-3d'),"
        "s3p=document.getElementById('lf-3d-span'),v32=document.getElementById('lf-3d-v2'),v33=document.getElementById('lf-3d-v3'),l3d=document.getElementById('lf-3d-lbl'),"
        "pj=document.getElementById('lf-proj'),o1=document.getElementById('lf-rowcol'),o2=document.getElementById('lf-null'),"
        "o3=document.getElementById('lf-nullt'),o4=document.getElementById('lf-orth'),btn=document.getElementById('lf-reset'),vw='" + view + "';"
        "function sup(d){return ({1:'¹',2:'²',3:'³',4:'⁴'})[d]||String(d);}"
        "function upd(){var m=sm?+sm.value:3,n=sn?+sn.value:3,rRaw=sr?+sr.value:2;"
        "var r=Math.max(1,Math.min(rRaw,m,n));if(sr&&r!==rRaw)sr.value=String(r);"
        "if(mv)mv.textContent=String(m);if(nv)nv.textContent=String(n);if(rv)rv.textContent=String(r);"
        "var nl=n-r,nltD=m-r,totH=260,y0=64,gap=20;"
        "var rh=Math.round((r/n)*(totH-gap)),nh=Math.max(36,(totH-gap)-rh);if(nl===0){nh=36;rh=totH-gap-36;}"
        "var ch=Math.round((r/m)*(totH-gap)),nlth=Math.max(36,(totH-gap)-ch);if(nltD===0){nlth=36;ch=totH-gap-36;}"
        "if(rb){rb.setAttribute('y',String(y0));rb.setAttribute('height',String(rh));}"
        "if(rt)rt.setAttribute('y',String(y0+rh/2+5));"
        "if(nb){nb.setAttribute('y',String(y0+rh+gap));nb.setAttribute('height',String(nh));nb.setAttribute('fill-opacity',nl===0?'0.25':'1');}"
        "if(nt)nt.setAttribute('y',String(y0+rh+gap+nh/2+5));"
        "if(rt1)rt1.setAttribute('y',String(y0+rh+3));if(o1t)o1t.setAttribute('y',String(y0+rh+16));"
        "if(cb){cb.setAttribute('y',String(y0));cb.setAttribute('height',String(ch));}"
        "if(ct)ct.setAttribute('y',String(y0+ch/2+5));"
        "if(nlb){nlb.setAttribute('y',String(y0+ch+gap));nlb.setAttribute('height',String(nlth));nlb.setAttribute('fill-opacity',nltD===0?'0.25':'1');}"
        "if(nlt)nlt.setAttribute('y',String(y0+ch+gap+nlth/2+5));"
        "if(rt2)rt2.setAttribute('y',String(y0+ch+3));if(o2t)o2t.setAttribute('y',String(y0+ch+16));"
        "var y1r=y0+rh/2,y2c=y0+ch/2,y1n=y0+rh+gap+nh/2,yZero=y0+ch+gap/2;"
        "if(zd)zd.setAttribute('cy',yZero.toFixed(1));if(zl)zl.setAttribute('y',(yZero+4).toFixed(1));"
        "if(mp1)mp1.setAttribute('d','M266 '+y1r.toFixed(1)+' C305 '+(Math.min(y1r,y2c)-24).toFixed(1)+', 335 '+(Math.min(y1r,y2c)-24).toFixed(1)+', 370 '+y2c.toFixed(1));"
        "if(mp2)mp2.setAttribute('d','M266 '+y1n.toFixed(1)+' C310 '+y1n.toFixed(1)+', 335 '+(yZero+16).toFixed(1)+', 368 '+yZero.toFixed(1));"
        "if(tin)tin.textContent='输入 ℝ'+sup(n)+' (r+'+nl+'='+n+')';"
        "if(tout)tout.textContent='输出 ℝ'+sup(m)+' (r+'+nltD+'='+m+')';"
        "if(gs)gs.style.display=vw==='span_3d'?'none':'inline';"
        "if(g3)g3.style.display=vw==='span_3d'?'inline':'none';"
        "if(vw==='span_3d'){if(v32)v32.style.display=r>=2?'inline':'none';if(v33)v33.style.display=r>=3?'inline':'none';"
        "if(s3p){s3p.style.display=r>=2?'inline':'none';s3p.setAttribute('points',r>=3?'320,220 432,196 432,102 320,108 252,186 252,298 364,274':'320,220 432,196 364,274 252,298');}"
        "if(l3d)l3d.textContent='dim Col(A) = '+r+' ('+(r===1?'1D直线':(r===2?'2D平面':'3D/高维张成'))+')';"
        "if(rt)rt.textContent='基向量数 = '+r;if(nt)nt.textContent='自由度 = '+nl;"
        "if(ct)ct.textContent='张成 dim = '+r;if(nlt)nlt.textContent='补空间 dim = '+nltD;"
        "if(pj)pj.textContent=r>=m?'基底张满输出空间 ℝ'+sup(m):'向量缺失 '+nltD+' 维无法到达';}"
        "else{if(rt)rt.textContent='Row(A) · dim='+r;if(nt)nt.textContent='Null(A) · dim='+nl;"
        "if(ct)ct.textContent='Col(A) · dim='+r;if(nlt)nlt.textContent='Null(Aᵀ) · dim='+nltD;"
        "if(pj)pj.textContent='最小二乘: e = b - Ax̂ ∈ Null(Aᵀ)';}"
        "if(o1)o1.textContent='dim Row(A) = dim Col(A) = '+r;if(o2)o2.textContent='dim Null(A) = n-r = '+nl;"
        "if(o3)o3.textContent='dim Null(Aᵀ) = m-r = '+nltD;if(o4)o4.textContent='正交检验: e ⊥ Col(A) ('+(nl===0?'唯一解':'无穷解')+')';}"
        "if(sv){var btns=sv.querySelectorAll('button');for(var i=0;i<btns.length;i++){(function(bt){bt.addEventListener('click',function(){vw=bt.getAttribute('data-val')||bt.value;for(var j=0;j<btns.length;j++){btns[j].setAttribute('aria-pressed',btns[j]===bt?'true':'false');}upd();});})(btns[i]);}}"
        "[sm,sn,sr].forEach(function(el){if(el){el.addEventListener('input',upd);el.addEventListener('change',upd);}});"
        f"if(btn)btn.addEventListener('click',function(){{vw='{view}';if(sm)sm.value='{m_v}';if(sn)sn.value='{n_v}';if(sr)sr.value='{r_v}';"
        "if(sv){var btns=sv.querySelectorAll('button');for(var j=0;j<btns.length;j++)btns[j].setAttribute('aria-pressed',btns[j].getAttribute('data-val')===vw?'true':'false');}upd();});upd();})();"
    )
    return _doc(
        register="blueprint",
        title="Strang 四大基本子空间正交补与投影图",
        subtitle="调节矩阵维度 (m, n) 与秩 r，实时联动零空间、列空间维数与最小二乘残差",
        body_html=body,
        script_js=js,
    )


def _build_linalg_eigen_power_iter(params: dict[str, Any]) -> str:
    preset = _safe_str(params.get("preset"), "sym_ortho")
    if preset not in ("sym_ortho", "oblique", "shear_defective", "complex_rot"):
        preset = "sym_ortho"
    angle = _safe_int(params.get("angle"), 45, 0, 360)
    k_iter = _safe_int(params.get("k_iter"), 1, 1, 8)
    seg_preset = _seg_group(
        "le-preset",
        "选择二维矩阵特征结构预设",
        [("sym_ortho", "实对称正交"), ("oblique", "一般斜轴"), ("shear_defective", "Jordan 缺陷"), ("complex_rot", "复特征旋转")],
        preset,
    )
    body = f"""<section class="ctrl-bar">
  <label>矩阵类型: {seg_preset}</label>
  <label for="le-ang">输入角 &theta;: <strong id="le-av">{angle}°</strong>
    <input class="lk-slider" id="le-ang" type="range" min="0" max="360" value="{angle}" aria-label="旋转输入向量角度">
  </label>
  <label for="le-k">幂迭代 <i>k</i>: <strong id="le-kv">{k_iter}</strong>
    <input class="lk-slider" id="le-k" type="range" min="1" max="8" value="{k_iter}" aria-label="调整幂迭代步数 k">
  </label>
  <button type="button" id="le-play" class="tab-btn" aria-label="幂迭代步进加一">迭代步进 +1</button>
  <button type="button" id="le-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <div class="lk-kpi"><span>矩阵特征结构</span><strong id="le-k-t">实对称正交轴</strong></div>
  <div class="lk-kpi"><span>夹角差 |∠(v, Av)|</span><strong id="le-k-d">0°</strong></div>
  <div class="lk-kpi"><span>特征值谱</span><strong id="le-k-l">λ₁=3, λ₂=1</strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="特征方向对齐与幂迭代收敛轨迹图">
      <title>特征向量共线（不变直线）搜寻与幂迭代 Aᵏx₀ 轨迹</title>
      <desc>旋转输入单位向量 v 与输出 Av 共线以锁定特征值 λ，并观察多次迭代向主特征轴收敛</desc>
      {_defs_4layer("le")}
      <rect x="0" y="0" width="640" height="400" fill="url(#le-dots)"></rect>
      <line x1="56" y1="200" x2="364" y2="200" stroke="var(--border-bright,#8a8175)" stroke-width="1.4" marker-end="url(#le-ah-txt)"></line>
      <line x1="210" y1="364" x2="210" y2="36" stroke="var(--border-bright,#8a8175)" stroke-width="1.4" marker-end="url(#le-ah-txt)"></line>
      <circle cx="210" cy="200" r="78" fill="none" stroke="var(--border-bright,#8a8175)" stroke-dasharray="5 4" stroke-width="1.5"></circle>
      <g data-s="1">
        <line id="le-v" class="ve-e" x1="210" y1="200" x2="265" y2="145" stroke="var(--text-2,#4c463f)" stroke-dasharray="5 3" stroke-width="2.6" marker-end="url(#le-ah-txt)"></line>
        <g id="le-av-vec" class="ve-e" stroke="var(--accent,#b6572b)" stroke-width="3.2">
          <line x1="210" y1="200" x2="242" y2="168"></line>
          <line x1="242" y1="168" x2="274" y2="136"></line>
          <line x1="274" y1="136" x2="306" y2="104"></line>
          <line x1="306" y1="104" x2="338" y2="72" marker-end="url(#le-ah-acc)"></line>
        </g>
        <text class="ts lk-var" id="le-vlbl" x="238" y="116" text-anchor="end">v</text>
        <text class="ve-el lk-var" id="le-avlbl" x="344" y="72">Av</text>
      </g>
      <g data-s="2">
        <g id="le-eig1" stroke="var(--ok,#1e6f43)" stroke-dasharray="6 4" stroke-width="2">
          <line x1="94" y1="316" x2="152" y2="258"></line>
          <line x1="152" y1="258" x2="210" y2="200"></line>
          <line x1="210" y1="200" x2="268" y2="142"></line>
          <line x1="268" y1="142" x2="326" y2="84"></line>
        </g>
        <g id="le-eig2" stroke="var(--info,#1e4e79)" stroke-dasharray="6 4" stroke-width="2">
          <line x1="94" y1="84" x2="152" y2="142"></line>
          <line x1="152" y1="142" x2="210" y2="200"></line>
          <line x1="210" y1="200" x2="268" y2="258"></line>
          <line x1="268" y1="258" x2="326" y2="316"></line>
        </g>
        <text class="th" id="le-snap" x="210" y="372" text-anchor="middle">对齐特征方向!</text>
      </g>
      <g data-s="3">
        <rect x="394" y="54" width="222" height="288" rx="10" fill="var(--surface,#fff)" stroke="var(--border-bright,#8a8175)" stroke-width="1.6"></rect>
        <text class="th" x="505" y="92" text-anchor="middle">幂迭代 A<tspan dy="-0.35em" font-size="0.72em">k</tspan><tspan dy="0.35em">x</tspan><tspan dy="0.25em" font-size="0.72em">0</tspan><tspan dy="-0.25em"> 收敛轨</tspan></text>
        <g id="le-traj"></g>
        <text class="ts" id="le-tmsg" x="505" y="316" text-anchor="middle">逐步趋近主特征轴 λ<tspan dy="0.25em" font-size="0.72em">1</tspan></text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>非零特征向量满足 <strong><i>Av</i> = &lambda;<i>v</i></strong>（保持共线/所在直线不变，&lambda;&gt;0 同向缩放、&lambda;&lt;0 反向伸缩、&lambda;=0 压为零向量）；实对称矩阵不同特征值对应的特征向量恒<strong>正交</strong>，而缺陷阵只有 1 根特征线不能对角化。</figcaption>
  <ol class="ve-cap">
    <li>转动输入角 &theta; 直到 <i>v</i> 与 <i>Av</i> 夹角趋近 0&deg; 或 180&deg;，即捕捉到一个实特征方向。</li>
    <li>纯旋转阵在实平面 ℝ<sup>2</sup> 上无实特征线（共轭复特征值 &plusmn;i），幂迭代只会不停旋转不收敛。</li>
    <li>只要 |&lambda;<sub>1</sub>| &gt; |&lambda;<sub>2</sub>|，反复乘 <i>A<sup>k</sup>x</i><sub>0</sub> 会自动滤除次要分量而向主特征向量对齐。</li>
  </ol>
</figure>
<div class="readout">
  <span class="pill" id="le-type">类型: 实对称正交轴</span>
  <span class="pill" id="le-ang-r">输入角 θ = {angle}°</span>
  <span class="pill" id="le-diff">夹角差 |∠(v, Av)| = 0°</span>
  <span class="pill" id="le-lams">特征值: λ₁=3, λ₂=1</span>
</div>"""
    js = (
        "(function(){var sp=document.getElementById('le-preset'),sa=document.getElementById('le-ang'),sk=document.getElementById('le-k'),"
        "bp=document.getElementById('le-play'),av=document.getElementById('le-av'),kv=document.getElementById('le-kv'),"
        "kt=document.getElementById('le-k-t'),kd=document.getElementById('le-k-d'),kl=document.getElementById('le-k-l'),"
        "lv=document.getElementById('le-v'),lav=document.getElementById('le-av-vec'),vl=document.getElementById('le-vlbl'),"
        "avl=document.getElementById('le-avlbl'),e1=document.getElementById('le-eig1'),e2=document.getElementById('le-eig2'),"
        "sn=document.getElementById('le-snap'),tj=document.getElementById('le-traj'),tm=document.getElementById('le-tmsg'),"
        "o1=document.getElementById('le-type'),o2=document.getElementById('le-ang-r'),o3=document.getElementById('le-diff'),"
        "o4=document.getElementById('le-lams'),btn=document.getElementById('le-reset'),pr="
        + _js_str(preset)
        + ";"
        "function sync(){if(!sp)return;sp.querySelectorAll('button').forEach(function(b){b.setAttribute('aria-pressed',b.getAttribute('data-val')===pr?'true':'false');});}"
        "var NS=(document.querySelector('svg')||{}).namespaceURI||'';function mk(t,at){var e=document.createElementNS(NS,t);for(var k in at)e.setAttribute(k,String(at[k]));return e;}"
        "var M={"
        "sym_ortho:{m:[[2,1],[1,2]],name:'实对称正交轴',lam:'λ₁=3, λ₂=1 (正交)',l1:[1,1],l2:[1,-1]},"
        "oblique:{m:[[2,1],[0,1]],name:'一般斜特征轴',lam:'λ₁=2, λ₂=1 (斜交)',l1:[1,0],l2:[1,-1]},"
        "shear_defective:{m:[[2,1],[0,2]],name:'缺陷 Jordan 块',lam:'λ=2 (二重,仅1根轴)',l1:[1,0],l2:null},"
        "complex_rot:{m:[[0,-1],[1,0]],name:'复特征值旋转',lam:'λ=±i (无实特征轴)',l1:null,l2:null}};"
        "function drawLine(el,vec,col){if(!el)return;while(el.firstChild)el.removeChild(el.firstChild);if(!vec){el.style.display='none';return;}el.style.display='inline';"
        "var n=Math.hypot(vec[0],vec[1]),ux=vec[0]/n,uy=vec[1]/n,R=136;"
        "for(var s=0;s<4;s++){var t1=-R+(2*R)*s/4,t2=-R+(2*R)*(s+1)/4;"
        "el.appendChild(mk('line',{x1:(210+ux*t1).toFixed(1),y1:(200-uy*t1).toFixed(1),x2:(210+ux*t2).toFixed(1),y2:(200-uy*t2).toFixed(1),stroke:col,'stroke-dasharray':'6 4','stroke-width':'2'}));}}"
        "function upd(){var ang=sa?+sa.value:45,k=sk?+sk.value:1;"
        "if(av)av.textContent=ang+'°';if(kv)kv.textContent=String(k);"
        "var cfg=M[pr]||M.sym_ortho,mat=cfg.m,rad=ang*Math.PI/180,vx=Math.cos(rad),vy=Math.sin(rad);"
        "var ax=mat[0][0]*vx+mat[0][1]*vy,ay=mat[1][0]*vx+mat[1][1]*vy;"
        "var ox=210,oy=200,sc=78,an=Math.hypot(ax,ay);"
        "var vxE=ox+vx*sc,vyE=oy-vy*sc,axE=ox+ax*50,ayE=oy-ay*50;"
        "if(lv){lv.setAttribute('x2',vxE.toFixed(1));lv.setAttribute('y2',vyE.toFixed(1));}"
        "var cV=Math.max(Math.abs(vx),Math.abs(vy))||1,vRad=92/cV,vlX=ox+vx*vRad-vy*12,vlY=oy-vy*vRad-vx*12+4;"
        "if(Math.abs(vlX-ox)<82&&Math.abs(vlY-oy)<82){if(Math.abs(vx)>=Math.abs(vy))vlX=ox+(vx>=0?94:-94);else vlY=oy-(vy>=0?94:-94);}"
        "if(Math.abs(vlY-200)<14)vlY=vy>=0?220:182;"
        "if(vl){vl.setAttribute('x',Math.max(42,Math.min(366,vlX)).toFixed(1));vl.setAttribute('y',Math.max(36,Math.min(350,vlY)).toFixed(1));vl.setAttribute('text-anchor',vx<-0.2?'end':(vx>0.2?'start':'middle'));}"
        "if(lav){while(lav.firstChild)lav.removeChild(lav.firstChild);for(var q=0;q<4;q++){var xA=ox+(axE-ox)*q/4,yA=oy+(ayE-oy)*q/4,xB=ox+(axE-ox)*(q+1)/4,yB=oy+(ayE-oy)*(q+1)/4;var ln=mk('line',{x1:xA.toFixed(1),y1:yA.toFixed(1),x2:xB.toFixed(1),y2:yB.toFixed(1),stroke:'var(--accent,#b6572b)','stroke-width':'3.2'});if(q===3)ln.setAttribute('marker-end','url(#le-ah-acc)');lav.appendChild(ln);}}"
        "var uxA=ax/(an||1),uyA=ay/(an||1),cA=Math.max(Math.abs(uxA),Math.abs(uyA))||1,aRad=Math.max(96/cA,an*50+18),avlX=ox+uxA*aRad+uyA*14,avlY=oy-uyA*aRad+uxA*14+4;"
        "if(Math.abs(avlX-ox)<82&&Math.abs(avlY-oy)<82){if(Math.abs(uxA)>=Math.abs(uyA))avlX=ox+(uxA>=0?96:-96);else avlY=oy-(uyA>=0?96:-96);}"
        "if(Math.abs(avlY-200)<14)avlY=uyA>=0?182:220;"
        "if(Math.hypot(avlX-vlX,avlY-vlY)<34){avlX=ox+uxA*(aRad+22)-uyA*16;avlY=oy-uyA*(aRad+22)-uxA*16+4;}"
        "if(avl){avl.setAttribute('x',Math.max(42,Math.min(372,avlX)).toFixed(1));avl.setAttribute('y',Math.max(36,Math.min(350,avlY)).toFixed(1));avl.setAttribute('text-anchor',uxA<-0.2?'end':(uxA>0.2?'start':'middle'));}"
        "drawLine(e1,cfg.l1,'var(--ok,#1e6f43)');drawLine(e2,cfg.l2,'var(--info,#1e4e79)');"
        "var dot=(vx*ax+vy*ay)/Math.max(1e-6,an),diff=Math.round(Math.acos(Math.max(-1,Math.min(1,dot)))*180/Math.PI);"
        "var aligned=(pr!=='complex_rot')&&(diff<=6||diff>=174);"
        "if(sn){sn.textContent=pr==='complex_rot'?'无实特征轴 (旋转90°)':(aligned?'✓ 对齐特征方向!':'转动 θ 对齐特征线');sn.setAttribute('fill',aligned?'var(--ok,#1e6f43)':'var(--accent,#b6572b)');}"
        "while(tj&&tj.firstChild)tj.removeChild(tj.firstChild);"
        "if(tj){var cx=505,cy=200,tx=vx,ty=vy;tj.appendChild(mk('circle',{cx:cx,cy:cy,r:'66',fill:'none',stroke:'var(--border-bright,#8a8175)','stroke-dasharray':'4 4'}));"
        "for(var s=0;s<=k;s++){var px=cx+tx*62,py=cy-ty*62;"
        "tj.appendChild(mk('line',{x1:cx,y1:cy,x2:px.toFixed(1),y2:py.toFixed(1),stroke:s===k?'var(--accent,#b6572b)':'var(--info,#1e4e79)','stroke-opacity':s===k?'1':'0.4','stroke-width':s===k?'3':'1.5'}));"
        "var nx=mat[0][0]*tx+mat[0][1]*ty,ny=mat[1][0]*tx+mat[1][1]*ty,nn=Math.hypot(nx,ny)||1;tx=nx/nn;ty=ny/nn;}}"
        "if(tm)tm.textContent=pr==='complex_rot'?'旋转不收敛':'第 '+k+' 步趋近主特征方向';"
        "if(kt)kt.textContent=cfg.name;if(kd)kd.textContent=diff+'°';if(kl)kl.textContent=cfg.lam;"
        "if(o1)o1.textContent='类型: '+cfg.name;if(o2)o2.textContent='输入角 θ = '+ang+'°';"
        "if(o3)o3.textContent='夹角差 |∠(v, Av)| = '+diff+'°';if(o4)o4.textContent='特征值: '+cfg.lam;}"
        "if(sp)sp.addEventListener('click',function(e){var b=e.target.closest('button');if(!b)return;pr=b.getAttribute('data-val')||'sym_ortho';sync();upd();});"
        "if(bp)bp.addEventListener('click',function(){if(sk){var nxt=(+sk.value)%8+1;sk.value=String(nxt);upd();}});"
        "[sa,sk].forEach(function(el){if(el)el.addEventListener('input',upd);});"
        "if(btn)btn.addEventListener('click',function(){pr="
        + _js_str(preset)
        + ";if(sa)sa.value='"
        + str(angle)
        + "';if(sk)sk.value='"
        + str(k_iter)
        + "';sync();upd();});sync();upd();})();"
    )
    return _doc(
        register="instrument",
        title="特征方向对齐与幂迭代收敛轨迹仪",
        subtitle="旋转输入向量寻找 Av=λv 共线特征轴，对比正交、斜交、Jordan 缺陷与复旋转",
        body_html=body,
        script_js=js,
    )


def _build_linalg_quad_conic_axes(params: dict[str, Any]) -> str:
    a11 = _safe_float(params.get("a11"), 2.0, -3.0, 3.0)
    a12 = _safe_float(params.get("a12"), 1.0, -2.5, 2.5)
    a22 = _safe_float(params.get("a22"), 2.0, -3.0, 3.0)
    tx_mode = _safe_str(params.get("tx_mode"), "ortho")
    if tx_mode not in ("ortho", "congruence"):
        tx_mode = "ortho"
    i11, i12, i22 = (int(round(v * 10)) for v in (a11, a12, a22))
    body = f"""<section class="ctrl-bar">
  <label for="lq-a11"><i class="lk-var">a</i><sub>11</sub>: <strong id="lq-v11">{a11:.1f}</strong>
    <input id="lq-a11" class="lk-slider" type="range" min="-30" max="30" value="{i11}" aria-label="调整二次型系数 a11">
  </label>
  <label for="lq-a12"><i class="lk-var">a</i><sub>12</sub> (交叉项半值): <strong id="lq-v12">{a12:.1f}</strong>
    <input id="lq-a12" class="lk-slider" type="range" min="-25" max="25" value="{i12}" aria-label="调整矩阵非对角元 a12">
  </label>
  <label for="lq-a22"><i class="lk-var">a</i><sub>22</sub>: <strong id="lq-v22">{a22:.1f}</strong>
    <input id="lq-a22" class="lk-slider" type="range" min="-30" max="30" value="{i22}" aria-label="调整二次型系数 a22">
  </label>
  <div class="lk-seg" role="radiogroup" aria-label="变换类型">
    <button type="button" id="lq-ortho" value="ortho" data-val="ortho" aria-pressed="{'true' if tx_mode == 'ortho' else 'false'}" aria-label="正交旋转变换">正交旋转 x=Qy</button>
    <button type="button" id="lq-cong" value="congruence" data-val="congruence" aria-pressed="{'true' if tx_mode == 'congruence' else 'false'}" aria-label="一般合同变换">一般合同 x=Cy</button>
  </div>
  <button type="button" id="lq-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar">
  <span class="lk-kpi" id="lq-a12-r">矩阵元 a₁₂ (交叉项/2) = {a12:.1f}</span>
  <span class="lk-kpi" id="lq-minors">顺序主子式 Δ₁={a11:.1f}, Δ₂={a11*a22-a12*a12:.2f}</span>
  <span class="lk-kpi" id="lq-lams">特征值 λ₁=3.00, λ₂=1.00</span>
  <span class="lk-kpi" id="lq-inertia">惯性指数 (p=2, q=0)</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 600 450" role="img" aria-label="二次型等值曲线、主轴正交旋转与惯性指数图">
      <title>二次型主轴正交化与惯性指数分类</title>
      <desc>光滑二次型等高线族、旋转正交主轴与 (λ1, λ2) 惯性指数双色标尺</desc>
      {_defs_4layer("lqca")}
      <rect width="600" height="450" rx="10" fill="var(--surface)" stroke="var(--border)"/>
      <rect width="600" height="450" rx="10" fill="url(#lqca-dots)"/>
      <line x1="36" y1="215" x2="344" y2="215" stroke="var(--border-bright)" stroke-width="1.3" marker-end="url(#lqca-ah-txt)"/>
      <line x1="190" y1="380" x2="190" y2="48" stroke="var(--border-bright)" stroke-width="1.3" marker-end="url(#lqca-ah-txt)"/>
      <g data-s="1">
        <g id="lq-curves"></g>
        <text class="ts lk-halo" id="lq-expr" x="190" y="418" text-anchor="middle">2.0x<tspan dy="0.25em" font-size="0.72em">1</tspan><tspan dy="-0.60em" font-size="0.72em">2</tspan><tspan dy="0.35em"> + 2.0x</tspan><tspan dy="0.25em" font-size="0.72em">1</tspan><tspan dy="-0.25em">x</tspan><tspan dy="0.25em" font-size="0.72em">2</tspan><tspan dy="-0.25em"> + 2.0x</tspan><tspan dy="0.25em" font-size="0.72em">2</tspan><tspan dy="-0.60em" font-size="0.72em">2</tspan><tspan dy="0.35em"> = 1</tspan></text>
      </g>
      <g data-s="2">
        <line id="lq-ax1" x1="95" y1="310" x2="285" y2="120" stroke="var(--accent)" stroke-dasharray="5 3" stroke-width="2"/>
        <line id="lq-ax2" x1="95" y1="120" x2="285" y2="310" stroke="var(--info)" stroke-dasharray="5 3" stroke-width="2"/>
        <text class="ve-el lk-halo" id="lq-def" x="190" y="34" text-anchor="middle">正定椭圆 (Δ<tspan dy="0.25em" font-size="0.72em">1</tspan><tspan dy="-0.25em">&gt;0, Δ</tspan><tspan dy="0.25em" font-size="0.72em">2</tspan><tspan dy="-0.25em">&gt;0)</tspan></text>
      </g>
      <g data-s="3">
        <rect x="364" y="42" width="212" height="366" rx="8" fill="var(--bg)" fill-opacity="0.58" stroke="var(--border-bright)" stroke-width="1.4"/>
        <text class="th lk-halo" id="lq-mtitle" x="470" y="74" text-anchor="middle">正交旋转 x = Qy</text>
        <path id="lq-canon" fill="url(#lqca-g-acc)" stroke="var(--accent)" stroke-width="2.2" d="M430 165"/>
        <text class="ts lk-halo" id="lq-c1" x="470" y="254" text-anchor="middle">标准形: 3.0y<tspan dy="0.25em" font-size="0.72em">1</tspan><tspan dy="-0.60em" font-size="0.72em">2</tspan><tspan dy="0.35em"> + 1.0y</tspan><tspan dy="0.25em" font-size="0.72em">2</tspan><tspan dy="-0.60em" font-size="0.72em">2</tspan><tspan dy="0.35em"> </tspan></text>
        <text class="ve-el lk-halo" id="lq-c2" x="470" y="288" text-anchor="middle">惯性指数 (p=2, q=0)</text>
        <line x1="470" y1="314" x2="470" y2="380" stroke="var(--border-bright)" stroke-dasharray="3 3"/>
        <rect id="lq-lam1-b" x="470" y="324" width="60" height="16" rx="3" fill="var(--ok)" fill-opacity="0.65"/>
        <rect id="lq-lam2-b" x="470" y="352" width="25" height="16" rx="3" fill="var(--info)" fill-opacity="0.65"/>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>构造对称矩阵 <i class="lk-var">A</i> 时交叉项系数 2<i class="lk-var">a</i><sub>12</sub><i class="lk-var">x</i><sub>1</sub><i class="lk-var">x</i><sub>2</sub> <strong>必须对半拆成 <i class="lk-var">a</i><sub>12</sub></strong>；正交旋转保留特征值，一般合同只保正负惯性指数 (<i class="lk-var">p</i>, <i class="lk-var">q</i>)。</figcaption>
  <ol class="ve-cap">
    <li>赫尔维茨正定判据：实对称阵正定当且仅当各阶顺序主子式全大于零（&Delta;<sub>1</sub> &gt; 0, &Delta;<sub>2</sub> &gt; 0）。</li>
    <li>正交变换 <i class="lk-var">x</i> = <i class="lk-var">Qy</i> 是刚体旋转，把倾斜椭圆/双曲线的对称轴旋正而不改变几何形状与特征值。</li>
    <li>配方法一般合同 <i class="lk-var">x</i> = <i class="lk-var">Cy</i> 会改变特征值大小，但绝对不改变正特征值个数 <i class="lk-var">p</i> 与负特征值个数 <i class="lk-var">q</i>（惯性定理）。</li>
  </ol>
</figure>"""
    js = (
        "(function(){var s11=document.getElementById('lq-a11'),s12=document.getElementById('lq-a12'),s22=document.getElementById('lq-a22'),"
        "bo=document.getElementById('lq-ortho'),bc=document.getElementById('lq-cong'),v11=document.getElementById('lq-v11'),"
        "v12=document.getElementById('lq-v12'),v22=document.getElementById('lq-v22'),cv=document.getElementById('lq-curves'),"
        "ex=document.getElementById('lq-expr'),ax1=document.getElementById('lq-ax1'),ax2=document.getElementById('lq-ax2'),"
        "df=document.getElementById('lq-def'),mt=document.getElementById('lq-mtitle'),cn=document.getElementById('lq-canon'),"
        "lb1=document.getElementById('lq-lam1-b'),lb2=document.getElementById('lq-lam2-b'),"
        "c1=document.getElementById('lq-c1'),c2=document.getElementById('lq-c2'),o1=document.getElementById('lq-a12-r'),"
        "o2=document.getElementById('lq-minors'),o3=document.getElementById('lq-lams'),o4=document.getElementById('lq-inertia'),"
        "btn=document.getElementById('lq-reset'),tx='" + tx_mode + "';"
        "var NS=(document.querySelector('svg')||{}).namespaceURI||'';function mk(t,at){var e=document.createElementNS(NS,t);for(var k in at)e.setAttribute(k,String(at[k]));return e;}"
        "function upd(){var a11=s11?(+s11.value)/10:2.0,a12=s12?(+s12.value)/10:1.0,a22=s22?(+s22.value)/10:2.0;"
        "if(v11)v11.textContent=a11.toFixed(1);if(v12)v12.textContent=a12.toFixed(1);if(v22)v22.textContent=a22.toFixed(1);"
        "if(bo)bo.setAttribute('aria-pressed',tx==='ortho'?'true':'false');if(bc)bc.setAttribute('aria-pressed',tx==='congruence'?'true':'false');"
        "var tr=a11+a22,det=a11*a22-a12*a12,disc=Math.sqrt(Math.max(0,tr*tr-4*det)),l1=(tr+disc)/2,l2=(tr-disc)/2;"
        "var p=(l1>1e-3?1:0)+(l2>1e-3?1:0),q=(l1<-1e-3?1:0)+(l2<-1e-3?1:0);"
        "var ang=0.5*Math.atan2(2*a12,a11-a22),ca=Math.cos(ang),sa=Math.sin(ang);"
        "if(ax1){ax1.setAttribute('x1',(190-125*ca).toFixed(1));ax1.setAttribute('y1',(215+125*sa).toFixed(1));ax1.setAttribute('x2',(190+125*ca).toFixed(1));ax1.setAttribute('y2',(215-125*sa).toFixed(1));}"
        "if(ax2){ax2.setAttribute('x1',(190+125*sa).toFixed(1));ax2.setAttribute('y1',(215+125*ca).toFixed(1));ax2.setAttribute('x2',(190-125*sa).toFixed(1));ax2.setAttribute('y2',(215-125*ca).toFixed(1));}"
        "while(cv&&cv.firstChild)cv.removeChild(cv.firstChild);"
        "var sc=56;if(cv){[0.6,1.2,2.1].forEach(function(lv){"
        "if(l1>1e-3&&l2>1e-3){var rx=Math.min(138,Math.sqrt(lv/l1)*sc),ry=Math.min(138,Math.sqrt(lv/l2)*sc),pts=[];"
        "for(var i=0;i<=64;i++){var t=2*Math.PI*i/64,u=rx*Math.cos(t),v=ry*Math.sin(t),x=190+u*ca-v*sa,y=215-(u*sa+v*ca);pts.push((i===0?'M':'L')+x.toFixed(1)+' '+y.toFixed(1));}"
        "cv.appendChild(mk('path',{d:pts.join(' ')+' Z',fill:lv===1.2?'url(#lqca-g-acc)':'none',stroke:'var(--accent)','stroke-width':'1.9'}));}"
        "else if(l1<-1e-3&&l2<-1e-3){var rx=Math.min(138,Math.sqrt(lv/(-l1))*sc),ry=Math.min(138,Math.sqrt(lv/(-l2))*sc),pts=[];"
        "for(var i=0;i<=64;i++){var t=2*Math.PI*i/64,u=rx*Math.cos(t),v=ry*Math.sin(t),x=190+u*ca-v*sa,y=215-(u*sa+v*ca);pts.push((i===0?'M':'L')+x.toFixed(1)+' '+y.toFixed(1));}"
        "cv.appendChild(mk('path',{d:pts.join(' ')+' Z',fill:lv===1.2?'url(#lqca-g-info)':'none',stroke:'var(--info)','stroke-width':'1.9'}));}"
        "else if(l1*l2<-1e-3){var aa=Math.sqrt(lv/Math.abs(l1))*sc*0.75,bb=Math.sqrt(lv/Math.abs(l2))*sc*0.75;"
        "[-1,1].forEach(function(sg){var pts=[];for(var i=-14;i<=14;i++){var s=i*0.12,u=sg*aa*Math.cosh(s),v=bb*Math.sinh(s),x=190+u*ca-v*sa,y=215-(u*sa+v*ca);"
        "if(x>40&&x<340&&y>48&&y<380)pts.push((pts.length===0?'M':'L')+x.toFixed(1)+' '+y.toFixed(1));}"
        "if(pts.length>1)cv.appendChild(mk('path',{d:pts.join(' '),fill:'none',stroke:'var(--warn)','stroke-width':'2'}));});}"
        "else{var nz=Math.abs(l1)>Math.abs(l2)?l1:l2,d=Math.abs(nz)>1e-3?Math.sqrt(lv/Math.abs(nz))*sc:38;"
        "[-1,1].forEach(function(sg){var x1=190+sg*d*ca-105*sa,y1=215-(sg*d*sa+105*ca),x2=190+sg*d*ca+105*sa,y2=215-(sg*d*sa-105*ca);"
        "cv.appendChild(mk('line',{x1:x1.toFixed(1),y1:y1.toFixed(1),x2:x2.toFixed(1),y2:y2.toFixed(1),stroke:'var(--text-2)','stroke-width':'1.8'}));});}});}"
        "var cls=(p===2?'正定椭圆 (Δ₁>0, Δ₂>0)':(q===2?'负定椭圆 (Δ₁<0, Δ₂>0)':(p===1&&q===1?'不定双曲线 (Δ₂<0)':'退化半定/零阵')));"
        "if(df)df.textContent=cls;if(ex)ex.textContent=a11.toFixed(1)+'x₁²+'+(2*a12).toFixed(1)+'x₁x₂+'+a22.toFixed(1)+'x₂²=c';"
        "if(mt)mt.textContent=tx==='ortho'?'正交旋转 x = Qy':'一般合同 x = Cy';"
        "var k1=tx==='ortho'?l1:(l1>1e-3?1:(l1<-1e-3?-1:0)),k2=tx==='ortho'?l2:(l2>1e-3?1:(l2<-1e-3?-1:0));"
        "if(c1)c1.textContent='标准形: '+k1.toFixed(2)+'y₁² + '+k2.toFixed(2)+'y₂²';"
        "if(c2)c2.textContent='惯性指数 (p='+p+', q='+q+')';"
        "if(lb1){var w1=Math.min(82,Math.abs(l1)*20);lb1.setAttribute('x',l1>=0?'470':(470-w1).toFixed(1));lb1.setAttribute('width',w1.toFixed(1));lb1.setAttribute('fill',l1>=0?'var(--ok)':'var(--risk)');}"
        "if(lb2){var w2=Math.min(82,Math.abs(l2)*20);lb2.setAttribute('x',l2>=0?'470':(470-w2).toFixed(1));lb2.setAttribute('width',w2.toFixed(1));lb2.setAttribute('fill',l2>=0?'var(--ok)':'var(--risk)');}"
        "if(cn){if(p===2||q===2){var rxC=Math.min(54,32/Math.sqrt(Math.max(0.25,Math.abs(k1)))),ryC=Math.min(44,32/Math.sqrt(Math.max(0.25,Math.abs(k2))));"
        "cn.setAttribute('d','M'+(470-rxC).toFixed(1)+' 160 A'+rxC.toFixed(1)+' '+ryC.toFixed(1)+' 0 1 0 '+(470+rxC).toFixed(1)+' 160 A'+rxC.toFixed(1)+' '+ryC.toFixed(1)+' 0 1 0 '+(470-rxC).toFixed(1)+' 160');}"
        "else if(p===1&&q===1){cn.setAttribute('d','M432 132 Q458 160 432 188 M508 132 Q482 160 508 188');}"
        "else{cn.setAttribute('d','M430 144 L510 144 M430 176 L510 176');}}"
        "if(o1)o1.textContent='矩阵元 a₁₂ (交叉项/2) = '+a12.toFixed(1);"
        "if(o2)o2.textContent='顺序主子式 Δ₁='+a11.toFixed(1)+', Δ₂='+det.toFixed(2);"
        "if(o3)o3.textContent='特征值 λ₁='+l1.toFixed(2)+', λ₂='+l2.toFixed(2);"
        "if(o4)o4.textContent='惯性指数 (p='+p+', q='+q+') · '+cls;}"
        "[s11,s12,s22].forEach(function(el){if(el){el.addEventListener('input',upd);el.addEventListener('change',upd);}});"
        "if(bo)bo.addEventListener('click',function(){tx='ortho';upd();});if(bc)bc.addEventListener('click',function(){tx='congruence';upd();});"
        f"if(btn)btn.addEventListener('click',function(){{tx='{tx_mode}';if(s11)s11.value='{i11}';if(s12)s12.value='{i12}';if(s22)s22.value='{i22}';upd();}});upd();}})();"
    )
    return _doc(
        register="paper",
        title="二次型主轴正交化与惯性指数分类器",
        subtitle="调节二次型矩阵元与非对角半值 a₁₂，对比正交旋转保特征值与合同变换保惯性指数",
        body_html=body,
        script_js=js,
    )


def _build_linalg_det_cofactor_volume(
    params: dict[str, Any],
    *,
    doc_fn: Callable[..., str] = _doc,
) -> str:
    mode = str(params.get("mode", "shear")).strip()
    if mode not in ("volume", "shear", "cofactor"):
        mode = "shear"
    k_v = _safe_float(params.get("k"), 1.2, -2.0, 2.0)
    c_v = _safe_float(params.get("c"), 1.0, 0.2, 2.0)
    row_v = _safe_int(params.get("row"), 1, 1, 3)
    ki, ci = int(round(k_v * 10)), int(round(c_v * 10))
    body = f"""<section class="ctrl-bar">
  {_seg_group_extra("ldv-mode", "选择行列式几何与展开模式", [("volume", "有向面积/体积"), ("shear", "剪切保体积"), ("cofactor", "按行余子式展开")], mode)}
  {_slider("ldv-k", "剪切 <i>k</i>", "ldv-kv", f"{k_v:.1f}", -20, 20, ki, "调整剪切或行分量系数 k")}
  {_slider("ldv-c", "缩放 <i>c</i>", "ldv-cv", f"{c_v:.1f}", 2, 20, ci, "调整行倍乘系数 c")}
  {_slider("ldv-row", "展开行 <i>i</i>", "ldv-rv", str(row_v), 1, 3, row_v, "选择拉普拉斯按行展开行号")}
  <button type="button" id="ldv-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="readout lk-kpi-bar">
  <span class="pill lk-kpi" id="ldv-k1">det(A) = 2.00</span>
  <span class="pill lk-kpi" id="ldv-k2">体积缩放 |det| = 2.00</span>
  <span class="pill lk-kpi" id="ldv-k3">定向: 正向保定向</span>
  <span class="pill lk-kpi" id="ldv-k4">展开行 i = 1</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 600 450" role="img" aria-label="行列式有向面积、剪切不变性与按行余子式展开图">
      <title>行列式剪切等积变形与 3x3 拉普拉斯按行余子式展开</title>
      <desc>左侧展示剪切与缩放下平行四边形/六面体的有向面积与符号翻转，右侧高亮 3x3 行列式按第 i 行展开余子式</desc>
      {_defs_4layer_extra("ldv", 600, 450)}
      <g data-s="1">
        <line x1="36" y1="278" x2="352" y2="278" stroke="var(--border-bright)" stroke-width="1.2" marker-end="url(#ldv-ah-t)"/>
        <line x1="170" y1="398" x2="170" y2="42" stroke="var(--border-bright)" stroke-width="1.2" marker-end="url(#ldv-ah-t)"/>
        <polygon points="170,278 250,278 250,198 170,198" fill="none" stroke="var(--border-bright)" stroke-dasharray="4 3" stroke-width="1.3"/>
        <line id="ldv-shear-g" x1="60" y1="198" x2="340" y2="198" stroke="var(--ok)" stroke-width="1.2" stroke-dasharray="4 3"/>
        <polygon id="ldv-para" points="170,278 250,278 330,198 250,198" fill="url(#ldv-wash-i)" stroke="var(--info)" stroke-width="2"/>
        <line id="ldv-v1" x1="170" y1="278" x2="250" y2="278" stroke="var(--accent)" stroke-width="2.4" marker-end="url(#ldv-ah-a)"/>
        <line id="ldv-v2" x1="170" y1="278" x2="250" y2="198" stroke="var(--info)" stroke-width="2.4" marker-end="url(#ldv-ah-i)"/>
        <text class="ve-el lk-halo" id="ldv-det-lbl" x="195" y="42" text-anchor="middle">det = +1.00 (面积不变)</text>
      </g>
      <g data-s="2">
        <rect x="372" y="34" width="204" height="366" rx="10" fill="var(--surface)" stroke="var(--border-bright)" stroke-width="1.2"/>
        <text class="th" x="474" y="62" text-anchor="middle">3×3 按行余子式展开</text>
        <rect id="ldv-rband" x="394" y="84" width="160" height="32" rx="6" fill="url(#ldv-wash-a)" stroke="var(--accent)" stroke-width="1.3"/>
        <g id="ldv-mat"></g>
        <text class="ts" id="ldv-exp1" x="474" y="232" text-anchor="middle">+a<tspan dy="0.25em" font-size="0.72em">11</tspan><tspan dy="-0.25em">M</tspan><tspan dy="0.25em" font-size="0.72em">11</tspan><tspan dy="-0.25em"> - a</tspan><tspan dy="0.25em" font-size="0.72em">12</tspan><tspan dy="-0.25em">M</tspan><tspan dy="0.25em" font-size="0.72em">12</tspan><tspan dy="-0.25em"> + a</tspan><tspan dy="0.25em" font-size="0.72em">13</tspan><tspan dy="-0.25em">M</tspan><tspan dy="0.25em" font-size="0.72em">13</tspan></text>
        <text class="ve-el" id="ldv-exp2" x="474" y="272" text-anchor="middle">= 2.00</text>
        <text class="ts" id="ldv-exp3" x="474" y="316" text-anchor="middle">异行元素配代数余子式 = 0</text>
        <text class="ts" id="ldv-exp4" x="474" y="352" text-anchor="middle">剪切 r<tspan dy="0.25em" font-size="0.72em">2</tspan><tspan dy="-0.25em">+k·r</tspan><tspan dy="0.25em" font-size="0.72em">1</tspan><tspan dy="-0.25em"> 保持 det 恒定</tspan></text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>行列式 <strong>det(<i>A</i>) 是线性变换下的有向面积/体积缩放倍数</strong>：剪切变换保持底高与体积绝对不变，某行乘 <i>c</i> 则整体缩放 <i>c</i> 倍。</figcaption>
  <ol class="ve-cap">
    <li>剪切变换使顶边沿平行虚线滑移，底与高均未改变，因此 det 保持不变。</li>
    <li>当行列发生翻转或负倍乘时，det 变为负值且图形切为朱砂色（反定向）。</li>
    <li>按零元最多的第 <i>i</i> 行作拉普拉斯展开，可最大限度消减 2&times;2 余子式计算量。</li>
  </ol>
</figure>"""
    js = (
        "(function(){" + _JS_SEG_HELPER +
        "var sk=document.getElementById('ldv-k'),sc=document.getElementById('ldv-c'),sr=document.getElementById('ldv-row'),"
        "kv=document.getElementById('ldv-kv'),cv=document.getElementById('ldv-cv'),rv=document.getElementById('ldv-rv'),"
        "pr=document.getElementById('ldv-para'),v1=document.getElementById('ldv-v1'),v2=document.getElementById('ldv-v2'),"
        "sg=document.getElementById('ldv-shear-g'),dl=document.getElementById('ldv-det-lbl'),rb=document.getElementById('ldv-rband'),"
        "mg=document.getElementById('ldv-mat'),e1=document.getElementById('ldv-exp1'),e2=document.getElementById('ldv-exp2'),"
        "k1=document.getElementById('ldv-k1'),k2=document.getElementById('ldv-k2'),k3=document.getElementById('ldv-k3'),k4=document.getElementById('ldv-k4'),"
        "rst=document.getElementById('ldv-reset'),ns=mg?mg.namespaceURI:'';"
        "function upd(){var md=_gs('ldv-mode','shear'),k=sk?+sk.value/10:1.2,c=sc?+sc.value/10:1.0,rw=sr?+sr.value:1;"
        "if(kv)kv.textContent=k.toFixed(1);if(cv)cv.textContent=c.toFixed(1);if(rv)rv.textContent=rw;"
        "var ax=c,ay=0,bx=md==='shear'?k:k*0.6,by=md==='shear'?1.0:(md==='volume'?(k<0?-c*0.8:c*0.9):1.0);"
        "var det2=ax*by-ay*bx,ox=170,oy=278,scP=72;"
        "var p1x=ox+ax*scP,p1y=oy-ay*scP,p2x=ox+bx*scP,p2y=oy-by*scP,p3x=ox+(ax+bx)*scP,p3y=oy-(ay+by)*scP;"
        "if(pr){pr.setAttribute('points',ox+','+oy+' '+p1x.toFixed(1)+','+p1y.toFixed(1)+' '+p3x.toFixed(1)+','+p3y.toFixed(1)+' '+p2x.toFixed(1)+','+p2y.toFixed(1));"
        "pr.setAttribute('fill',det2>=0?'url(#ldv-wash-i)':'url(#ldv-wash-r)');pr.setAttribute('stroke',det2>=0?'var(--info)':'var(--risk)');}"
        "if(v1){v1.setAttribute('x2',p1x.toFixed(1));v1.setAttribute('y2',p1y.toFixed(1));}"
        "if(v2){v2.setAttribute('x2',p2x.toFixed(1));v2.setAttribute('y2',p2y.toFixed(1));}"
        "if(sg){sg.setAttribute('y1',p2y.toFixed(1));sg.setAttribute('y2',p2y.toFixed(1));sg.style.display=md==='shear'?'inline':'none';}"
        "if(dl)dl.textContent='det = '+det2.toFixed(2)+(det2>=0?' (正向)':' (反定向)');"
        "var M=[[2,k,0],[1,c,1],[0,1,2]];"
        "if(rb)rb.setAttribute('y',(84+(rw-1)*34).toFixed(1));"
        "if(mg){while(mg.firstChild)mg.removeChild(mg.firstChild);"
        "for(var r=0;r<3;r++){for(var col=0;col<3;col++){var tx=document.createElementNS(ns,'text');"
        "tx.setAttribute('x',String(422+col*52));tx.setAttribute('y',String(105+r*34));tx.setAttribute('text-anchor','middle');"
        "tx.setAttribute('class',r===rw-1?'ve-el':'t');tx.textContent=Number.isInteger(M[r][col])?String(M[r][col]):M[r][col].toFixed(1);mg.appendChild(tx);}}}"
        "var d3=M[0][0]*(M[1][1]*M[2][2]-M[1][2]*M[2][1])-M[0][1]*(M[1][0]*M[2][2]-M[1][2]*M[2][0])+M[0][2]*(M[1][0]*M[2][1]-M[1][1]*M[2][0]);"
        "var rSgn=rw===1?['+','-','+']:(rw===2?['-','+','-']:['+','-','+']);"
        "if(e1)e1.textContent=rSgn[0]+'a'+rw+'1M'+rw+'1 '+rSgn[1]+' a'+rw+'2M'+rw+'2 '+rSgn[2]+' a'+rw+'3M'+rw+'3';"
        "if(e2)e2.textContent='3×3 det(A) = '+d3.toFixed(2);"
        "if(k1)k1.textContent='det = '+(md==='cofactor'?d3:det2).toFixed(2);"
        "if(k2)k2.textContent='体积缩放 |det| = '+Math.abs(md==='cofactor'?d3:det2).toFixed(2);"
        "if(k3)k3.textContent='定向: '+(det2>=0?'正向保定向':'镜像翻转(-)');"
        "if(k4)k4.textContent='展开行 i = '+rw;}"
        "_bs('ldv-mode',upd);[sk,sc,sr].forEach(function(el){if(el){el.addEventListener('input',upd);el.addEventListener('change',upd);}});"
        f"if(rst)rst.addEventListener('click',function(){{_ss('ldv-mode','{mode}');if(sk)sk.value='{ki}';if(sc)sc.value='{ci}';if(sr)sr.value='{row_v}';upd();}});upd();}})();"
    )
    return doc_fn(
        register="blueprint",
        title="行列式有向面积/体积、剪切不变性与余子式展开",
        subtitle="直观感受剪切等积不变性、负行列式定向翻转与 3×3 拉普拉斯按行展开",
        body_html=body,
        script_js=js,
    )


def _build_linalg_block_matrix_inverse(
    params: dict[str, Any],
    *,
    doc_fn: Callable[..., str] = _doc,
) -> str:
    mode = str(params.get("mode", "anti_inv")).strip()
    if mode not in ("mul", "diag_inv", "anti_inv", "adj"):
        mode = "anti_inv"
    step_v = _safe_int(params.get("step"), 2, 1, 4)
    body = f"""<section class="ctrl-bar">
  {_seg_group_extra("lbm-mode", "选择分块矩阵与伴随模式", [("mul", "分块乘法"), ("diag_inv", "准对角求逆"), ("anti_inv", "副对角换位求逆"), ("adj", "伴随矩阵 AA*=|A|E")], mode)}
  {_slider("lbm-step", "推导步进", "lbm-sv", str(step_v), 1, 4, step_v, "分步高亮块映射关系")}
  <button type="button" id="lbm-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="readout lk-kpi-bar">
  <span class="pill lk-kpi" id="lbm-k1">块维度匹配: 合格 (p+q)×(p+q)</span>
  <span class="pill lk-kpi" id="lbm-k2">可逆条件: |A|≠0 且 |B|≠0</span>
  <span class="pill lk-kpi" id="lbm-k3">关键动作: 副对角左右换位求逆</span>
  <span class="pill lk-kpi" id="lbm-k4">阶段: 2 / 4</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="分块矩阵乘法、准对角求逆、副对角换位与伴随矩阵图解">
      <title>2×2 分块矩阵结构映射与副对角换位求逆可视化</title>
      <desc>展示分块矩阵子块 A,B,C,D 在乘法、求逆换位与伴随缩放下的结构对应线</desc>
      {_defs_4layer_extra("lbm", 640, 400)}
      <g data-s="1">
        <rect x="44" y="74" width="204" height="204" rx="8" fill="var(--surface)" stroke="var(--border-bright)" stroke-width="1.5"/>
        <line x1="146" y1="74" x2="146" y2="278" stroke="var(--border-bright)" stroke-dasharray="4 3" stroke-width="1.2"/>
        <line x1="44" y1="176" x2="248" y2="176" stroke="var(--border-bright)" stroke-dasharray="4 3" stroke-width="1.2"/>
        <rect id="lbm-L1" x="50" y="80" width="90" height="90" rx="6" fill="url(#lbm-wash-i)" stroke="var(--info)"/>
        <rect id="lbm-L2" x="152" y="80" width="90" height="90" rx="6" fill="url(#lbm-wash-a)" stroke="var(--accent)"/>
        <rect id="lbm-L3" x="50" y="182" width="90" height="90" rx="6" fill="url(#lbm-wash-o)" stroke="var(--ok)"/>
        <rect id="lbm-L4" x="152" y="182" width="90" height="90" rx="6" fill="url(#lbm-wash-i)" stroke="var(--border)"/>
        <text class="t lk-halo" fill="var(--text)" id="lbm-lt1" x="95" y="132" text-anchor="middle">0</text>
        <text class="ve-el lk-halo" fill="var(--accent)" id="lbm-lt2" x="197" y="132" text-anchor="middle">A</text>
        <text class="ve-el lk-halo" fill="var(--accent)" id="lbm-lt3" x="95" y="234" text-anchor="middle">B</text>
        <text class="t lk-halo" fill="var(--text)" id="lbm-lt4" x="197" y="234" text-anchor="middle">0</text>
      </g>
      <g data-s="2">
        <path id="lbm-arc1" d="M248 125 C310 125, 325 234, 386 234" fill="none" stroke="var(--accent)" stroke-width="2.2" marker-end="url(#lbm-ah-a)"/>
        <path id="lbm-arc2" d="M248 234 C310 234, 325 125, 386 125" fill="none" stroke="var(--ok)" stroke-width="2.2" marker-end="url(#lbm-ah-o)"/>
        <text class="th lk-halo" id="lbm-mid" x="318" y="48" text-anchor="middle">副对角求逆必换位!</text>
      </g>
      <g data-s="3">
        <rect x="392" y="74" width="204" height="204" rx="8" fill="var(--surface)" stroke="var(--border-bright)" stroke-width="1.5"/>
        <line x1="494" y1="74" x2="494" y2="278" stroke="var(--border-bright)" stroke-dasharray="4 3" stroke-width="1.2"/>
        <line x1="392" y1="176" x2="596" y2="176" stroke="var(--border-bright)" stroke-dasharray="4 3" stroke-width="1.2"/>
        <rect id="lbm-R1" x="398" y="80" width="90" height="90" rx="6" fill="url(#lbm-wash-i)" stroke="var(--border)"/>
        <rect id="lbm-R2" x="500" y="80" width="90" height="90" rx="6" fill="url(#lbm-wash-o)" stroke="var(--ok)"/>
        <rect id="lbm-R3" x="398" y="182" width="90" height="90" rx="6" fill="url(#lbm-wash-a)" stroke="var(--accent)"/>
        <rect id="lbm-R4" x="500" y="182" width="90" height="90" rx="6" fill="url(#lbm-wash-i)" stroke="var(--border)"/>
        <text class="t lk-halo" fill="var(--text)" id="lbm-rt1" x="443" y="132" text-anchor="middle">0</text>
        <text class="ve-el lk-halo" fill="var(--accent)" id="lbm-rt2" x="545" y="132" text-anchor="middle">B<tspan dy="-0.35em" font-size="0.72em">-1</tspan></text>
        <text class="ve-el lk-halo" fill="var(--accent)" id="lbm-rt3" x="443" y="234" text-anchor="middle">A<tspan dy="-0.35em" font-size="0.72em">-1</tspan></text>
        <text class="t lk-halo" fill="var(--text)" id="lbm-rt4" x="545" y="234" text-anchor="middle">0</text>
        <text class="ts" id="lbm-foot" x="320" y="346" text-anchor="middle">左乘校验: AA<tspan dy="-0.35em" font-size="0.72em">-1</tspan><tspan dy="0.35em">=E, BB</tspan><tspan dy="-0.35em" font-size="0.72em">-1</tspan><tspan dy="0.35em">=E</tspan></text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>分块矩阵运算与普通标量类似但严守<strong>乘法次序与维度相容</strong>；副对角分块阵求逆时，<i>A</i><sup>&minus;1</sup> 与 <i>B</i><sup>&minus;1</sup> 必须交叉换位。</figcaption>
  <ol class="ve-cap">
    <li>分块乘法要求左阵纵分块列数严格等于右阵横分块行数。</li>
    <li>准对角阵 diag(<i>A</i>, <i>B</i>) 求逆原位取逆；副对角阵求逆因左乘右乘错位，必须互换 <i>A</i><sup>&minus;1</sup> 与 <i>B</i><sup>&minus;1</sup> 位置。</li>
    <li>伴随阵恒等式 <i>AA</i>* = |<i>A</i>|<i>E</i> 揭示伴随阵求逆与行列式放缩之间的本质联系。</li>
  </ol>
</figure>"""
    js = (
        "(function(){" + _JS_SEG_HELPER +
        "var ss=document.getElementById('lbm-step'),sv=document.getElementById('lbm-sv'),"
        "lt1=document.getElementById('lbm-lt1'),lt2=document.getElementById('lbm-lt2'),lt3=document.getElementById('lbm-lt3'),lt4=document.getElementById('lbm-lt4'),"
        "rt1=document.getElementById('lbm-rt1'),rt2=document.getElementById('lbm-rt2'),rt3=document.getElementById('lbm-rt3'),rt4=document.getElementById('lbm-rt4'),"
        "a1=document.getElementById('lbm-arc1'),a2=document.getElementById('lbm-arc2'),mdTxt=document.getElementById('lbm-mid'),ft=document.getElementById('lbm-foot'),"
        "k1=document.getElementById('lbm-k1'),k2=document.getElementById('lbm-k2'),k3=document.getElementById('lbm-k3'),k4=document.getElementById('lbm-k4'),"
        "rst=document.getElementById('lbm-reset');"
        "function upd(){var md=_gs('lbm-mode','anti_inv'),st=ss?+ss.value:2;if(sv)sv.textContent=st;"
        "var cfg={mul:{L:['A','B','C','D'],R:['AX+BZ','AY+BW','CX+DZ','CY+DW'],arc1:'M248 125 L386 125',arc2:'M248 234 L386 234',mid:'分块左行 × 右列维度相容',f:'步进 '+st+': 展开第 '+st+' 块乘积项',k2:'要求左列分块 = 右行分块',k3:'动作: 子块按矩阵乘法展开'},"
        "diag_inv:{L:['A','0','0','B'],R:['A⁻¹','0','0','B⁻¹'],arc1:'M248 125 L386 125',arc2:'M248 234 L386 234',mid:'准对角阵原位直接取逆',f:'diag(A,B)⁻¹ = diag(A⁻¹, B⁻¹)',k2:'可逆条件: |A|≠0 且 |B|≠0',k3:'动作: 主对角子块原位取逆'},"
        "anti_inv:{L:['0','A','B','0'],R:['0','B⁻¹','A⁻¹','0'],arc1:'M248 125 C310 125,325 234,386 234',arc2:'M248 234 C310 234,325 125,386 125',mid:'副对角求逆必交叉换位!',f:'左乘校验: AA⁻¹=E, BB⁻¹=E',k2:'可逆条件: |A|≠0 且 |B|≠0',k3:'动作: A⁻¹ 与 B⁻¹ 交叉换位'},"
        "adj:{L:['A','*','A*','→'],R:['|A|E_p','0','0','|A|E_q'],arc1:'M248 125 C310 100,325 100,386 125',arc2:'M248 234 C310 260,325 260,386 234',mid:'AA* = A*A = |A|E 恒等式',f:'|A*|=|A|ⁿ⁻¹, A*A=|A|E',k2:'任意方阵恒成立 (含不可逆)',k3:'动作: 伴随矩阵正交消元'}};"
        "var c=cfg[md]||cfg.anti_inv;"
        "[lt1,lt2,lt3,lt4].forEach(function(el,idx){if(el)el.textContent=c.L[idx];});"
        "[rt1,rt2,rt3,rt4].forEach(function(el,idx){if(el)el.textContent=c.R[idx];});"
        "if(a1){a1.setAttribute('d',c.arc1);a1.setAttribute('stroke-width',st>=2?'2.6':'1.5');}"
        "if(a2){a2.setAttribute('d',c.arc2);a2.setAttribute('stroke-width',st>=3?'2.6':'1.5');}"
        "if(mdTxt)mdTxt.textContent=c.mid;if(ft)ft.textContent=c.f;"
        "if(k2)k2.textContent=c.k2;if(k3)k3.textContent=c.k3;if(k4)k4.textContent='阶段: '+st+' / 4';}"
        "_bs('lbm-mode',upd);if(ss){ss.addEventListener('input',upd);ss.addEventListener('change',upd);}"
        f"if(rst)rst.addEventListener('click',function(){{_ss('lbm-mode','{mode}');if(ss)ss.value='{step_v}';upd();}});upd();}})();"
    )
    return doc_fn(
        register="paper",
        title="分块矩阵乘法、准对角/副对角求逆与伴随矩阵",
        subtitle="以连线箭头高亮副对角分块阵求逆换位法则与 AA*=|A|E 伴随恒等式",
        body_html=body,
        script_js=js,
    )


def _build_linalg_gram_schmidt_proj(
    params: dict[str, Any],
    *,
    doc_fn: Callable[..., str] = _doc,
) -> str:
    mode = str(params.get("mode", "gs")).strip()
    if mode not in ("gs", "lstsq"):
        mode = "gs"
    theta_v = _safe_int(params.get("theta"), 52, 20, 150)
    step_v = _safe_int(params.get("step"), 3, 1, 3)
    by_v = _safe_float(params.get("by"), 1.2, -1.2, 2.0)
    by_i = int(round(by_v * 20))
    body = f"""<section class="ctrl-bar">
  {_seg_group_extra("lgs-mode", "选择正交化与最小二乘模式", [("gs", "Gram-Schmidt 正交化"), ("lstsq", "最小二乘正交投影")], mode)}
  {_slider("lgs-theta", "向量夹角 &theta;", "lgs-tv", f"{theta_v}°", 20, 150, theta_v, "调整原始斜向量夹角 theta")}
  {_slider("lgs-step", "步进 1→3", "lgs-sv", str(step_v), 1, 3, step_v, "分步显示投影减法与单位化")}
  {_slider("lgs-by", "目标高 <i>b</i><sub>y</sub>", "lgs-bv", f"{by_v:.2f}", -24, 40, by_i, "调整最小二乘目标向量高度")}
  <button type="button" id="lgs-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="readout lk-kpi-bar">
  <span class="pill lk-kpi" id="lgs-k1">内积 &lt;β₁, β₂&gt; = 0.000</span>
  <span class="pill lk-kpi" id="lgs-k2">投影系数 k = 0.00</span>
  <span class="pill lk-kpi" id="lgs-k3">残差 ||e||₂ = 0.00</span>
  <span class="pill lk-kpi" id="lgs-k4">阶段: 3 / 3</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 600 450" role="img" aria-label="施密特正交化逐步减投影与最小二乘垂直投影图">
      <title>Gram-Schmidt 正交化直角锁定与最小二乘残差向量 e⊥Col(A)</title>
      <desc>展示从斜向量减去投影分量得到精确正交基及目标向量向列空间正交投影</desc>
      {_defs_4layer_extra("lgs", 600, 450)}
      <g data-s="1">
        <polygon id="lgs-sub" points="70,340 520,340 550,250 100,250" fill="url(#lgs-wash-i)" stroke="var(--border-bright)" stroke-dasharray="4 3"/>
        <line x1="80" y1="300" x2="520" y2="300" stroke="var(--border-bright)" stroke-width="1.2" marker-end="url(#lgs-ah-t)"/>
        <line x1="170" y1="395" x2="170" y2="48" stroke="var(--border-bright)" stroke-width="1.2" marker-end="url(#lgs-ah-t)"/>
        <circle id="lgs-uc" cx="170" cy="300" r="110" fill="none" stroke="var(--border)" stroke-dasharray="3 3" stroke-width="1.1"/>
      </g>
      <g data-s="2">
        <line id="lgs-a1" x1="170" y1="300" x2="360" y2="300" stroke="var(--info)" stroke-width="2.4" marker-end="url(#lgs-ah-i)"/>
        <line id="lgs-a2" x1="170" y1="300" x2="290" y2="155" stroke="var(--text-2)" stroke-width="2" stroke-dasharray="5 3" marker-end="url(#lgs-ah-t)"/>
        <line id="lgs-proj" x1="170" y1="300" x2="290" y2="300" stroke="var(--warn)" stroke-width="2.2" marker-end="url(#lgs-ah-t)"/>
        <line id="lgs-drop" x1="290" y1="155" x2="290" y2="300" stroke="var(--accent)" stroke-width="1.6" stroke-dasharray="4 3"/>
        <line id="lgs-b2" x1="170" y1="300" x2="170" y2="155" stroke="var(--accent)" stroke-width="2.6" marker-end="url(#lgs-ah-a)"/>
        <polyline id="lgs-rt" points="184,300 184,286 170,286" fill="none" stroke="var(--ok)" stroke-width="2"/>
        <circle id="lgs-halo-c" cx="170" cy="300" r="16" fill="url(#lgs-halo)"/>
      </g>
      <g data-s="3">
        <text class="ve-el lk-halo" id="lgs-la1" x="364" y="324" text-anchor="middle">β<tspan dy="0.25em" font-size="0.72em">1</tspan><tspan dy="-0.25em"> = α</tspan><tspan dy="0.25em" font-size="0.72em">1</tspan></text>
        <text class="ts lk-halo" id="lgs-la2" x="292" y="138" text-anchor="middle">α<tspan dy="0.25em" font-size="0.72em">2</tspan><tspan dy="-0.25em"> (斜向量)</tspan></text>
        <text class="ve-el lk-halo" id="lgs-lb2" x="148" y="155" text-anchor="end">β<tspan dy="0.25em" font-size="0.72em">2</tspan></text>
        <text class="ts lk-halo" id="lgs-lproj" x="235" y="324" text-anchor="middle">proj(α<tspan dy="0.25em" font-size="0.72em">2</tspan><tspan dy="-0.25em">)</tspan></text>
        <text class="th lk-halo" id="lgs-tag" x="430" y="46" text-anchor="middle">减去投影后 &lt;β<tspan dy="0.25em" font-size="0.72em">1</tspan><tspan dy="-0.25em">,β</tspan><tspan dy="0.25em" font-size="0.72em">2</tspan><tspan dy="-0.25em">&gt; = 0</tspan></text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>施密特正交化核心思想是<strong>从 <i>&alpha;</i><sub>2</sub> 中减掉沿 <i>&beta;</i><sub>1</sub> 方向的平行投影分量</strong>；最小二乘解 <i>x&#770;</i> 使残差向量 <i>e</i> = <i>b</i> &minus; <i>Ax&#770;</i> 严格垂直于列空间。</figcaption>
  <ol class="ve-cap">
    <li>投影向量 <i>p</i> = (&lt;<i>&alpha;</i><sub>2</sub>, <i>&beta;</i><sub>1</sub>&gt; / &lt;<i>&beta;</i><sub>1</sub>, <i>&beta;</i><sub>1</sub>&gt;) <i>&beta;</i><sub>1</sub> 吸收全部平行分量，余项 <i>&beta;</i><sub>2</sub> 必与之正交。</li>
    <li>最后将各正交向量除以自身模长即得标准正交基 <i>q<sub>k</sub></i>，构成 QR 分解矩阵 <i>Q</i>。</li>
    <li>在超定方程 <i>Ax</i> = <i>b</i> 无解时，法方程 <i>A</i><sup>T</sup><i>Ax&#770;</i> = <i>A</i><sup>T</sup><i>b</i> 等价于要求残差向量正交于列空间。</li>
  </ol>
</figure>"""
    js = (
        "(function(){" + _JS_SEG_HELPER +
        "var sth=document.getElementById('lgs-theta'),sst=document.getElementById('lgs-step'),sby=document.getElementById('lgs-by'),"
        "tv=document.getElementById('lgs-tv'),sv=document.getElementById('lgs-sv'),bv=document.getElementById('lgs-bv'),"
        "a1=document.getElementById('lgs-a1'),a2=document.getElementById('lgs-a2'),pj=document.getElementById('lgs-proj'),"
        "dp=document.getElementById('lgs-drop'),b2=document.getElementById('lgs-b2'),rt=document.getElementById('lgs-rt'),"
        "hl=document.getElementById('lgs-halo-c'),uc=document.getElementById('lgs-uc'),sub=document.getElementById('lgs-sub'),"
        "la1=document.getElementById('lgs-la1'),la2=document.getElementById('lgs-la2'),lb2=document.getElementById('lgs-lb2'),lpj=document.getElementById('lgs-lproj'),tg=document.getElementById('lgs-tag'),"
        "k1=document.getElementById('lgs-k1'),k2=document.getElementById('lgs-k2'),k3=document.getElementById('lgs-k3'),k4=document.getElementById('lgs-k4'),"
        "rst=document.getElementById('lgs-reset');"
        "function upd(){var md=_gs('lgs-mode','gs'),th=(sth?+sth.value:52)*Math.PI/180,st=sst?+sst.value:3,by=sby?+sby.value/20:1.2;"
        "if(tv)tv.textContent=Math.round(th*180/Math.PI)+'°';if(sv)sv.textContent=st;if(bv)bv.textContent=by.toFixed(2);"
        "var ox=170,oy=300,L1=190,L2=165;"
        "var x2=ox+L2*Math.cos(th),y2=oy-(md==='lstsq'?by*115:L2*Math.sin(th));"
        "var pxp=x2,pyp=oy;"
        "if(a1){a1.setAttribute('x2',String(ox+(st===3&&md==='gs'?110:L1)));a1.setAttribute('y2',String(oy));}"
        "if(a2){a2.setAttribute('x2',x2.toFixed(1));a2.setAttribute('y2',y2.toFixed(1));}"
        "if(pj){pj.setAttribute('x2',pxp.toFixed(1));pj.setAttribute('y2',pyp.toFixed(1));pj.style.display=st>=1?'inline':'none';}"
        "if(dp){dp.setAttribute('x1',x2.toFixed(1));dp.setAttribute('y1',y2.toFixed(1));dp.setAttribute('x2',pxp.toFixed(1));dp.setAttribute('y2',pyp.toFixed(1));}"
        "var b2Y=st===3&&md==='gs'?(y2<oy?oy-110:oy+110):y2;"
        "if(b2){if(md==='gs'){b2.setAttribute('x1',String(ox));b2.setAttribute('y1',String(oy));b2.setAttribute('x2',String(ox));b2.setAttribute('y2',b2Y.toFixed(1));b2.style.display=st>=2?'inline':'none';}"
        "else{b2.setAttribute('x1',pxp.toFixed(1));b2.setAttribute('y1',pyp.toFixed(1));b2.setAttribute('x2',x2.toFixed(1));b2.setAttribute('y2',y2.toFixed(1));b2.style.display='inline';}}"
        "var rtx=md==='gs'?ox:pxp,rty=oy,sgnY=y2<=oy?-14:14,sgnX=(pxp>=ox?14:-14);"
        "if(rt){rt.setAttribute('points',(rtx+sgnX).toFixed(1)+','+rty+' '+(rtx+sgnX).toFixed(1)+','+(rty+sgnY)+' '+rtx.toFixed(1)+','+(rty+sgnY));rt.style.display=(md==='lstsq'||st>=2)?'inline':'none';}"
        "if(hl){hl.setAttribute('cx',rtx.toFixed(1));hl.setAttribute('cy',rty.toFixed(1));}"
        "if(uc)uc.style.display=md==='gs'&&st===3?'inline':'none';if(sub)sub.style.display=md==='lstsq'?'inline':'none';"
        "if(la1){la1.setAttribute('x',String(ox+(st===3&&md==='gs'?120:L1)));la1.setAttribute('text-anchor',st===3&&md==='gs'?'start':'middle');la1.textContent=md==='lstsq'?'Col(A)':(st===3?'q₁ (单位化)':'β₁ = α₁');}"
        "if(la2){la2.setAttribute('x',Math.max(85,Math.min(520,x2)).toFixed(1));la2.setAttribute('y',Math.max(54,Math.min(390,y2+(y2<=oy?-14:18))).toFixed(1));la2.textContent=md==='lstsq'?'目标 b':'α₂ (斜向量)';}"
        "if(lb2){lb2.setAttribute('x',md==='lstsq'?Math.max(90,Math.min(510,pxp+12)).toFixed(1):'150');lb2.setAttribute('y',md==='lstsq'?((oy+y2)/2).toFixed(1):(b2Y-10).toFixed(1));lb2.setAttribute('text-anchor',md==='lstsq'?'start':'end');lb2.textContent=md==='lstsq'?'残差 e⊥Col(A)':(st===3?'q₂ (单位化)':'β₂');lb2.style.display=(md==='lstsq'||st>=2)?'inline':'none';}"
        "if(lpj){lpj.setAttribute('x',Math.max(95,Math.min(500,(ox+pxp)/2)).toFixed(1));lpj.textContent=md==='lstsq'?'投影 b̂=Ax̂':'proj(α₂)';}"
        "var kProj=(L2*Math.cos(th))/L1,resNorm=md==='lstsq'?Math.abs(by):Math.sin(th)*(L2/110);"
        "if(tg)tg.textContent=md==='lstsq'?'最小二乘残差 e ⊥ 列空间 Col(A)':'减去投影后 <β₁,β₂> = 0';"
        "if(k1)k1.textContent='内积 <β₁, β₂> = 0.000';if(k2)k2.textContent='投影系数 k = '+kProj.toFixed(2);"
        "if(k3)k3.textContent='正交余量 ||e||₂ = '+resNorm.toFixed(2);if(k4)k4.textContent='阶段: '+st+' / 3';}"
        "_bs('lgs-mode',upd);[sth,sst,sby].forEach(function(el){if(el){el.addEventListener('input',upd);el.addEventListener('change',upd);}});"
        f"if(rst)rst.addEventListener('click',function(){{_ss('lgs-mode','{mode}');if(sth)sth.value='{theta_v}';if(sst)sst.value='{step_v}';if(sby)sby.value='{by_i}';upd();}});upd();}})();"
    )
    return doc_fn(
        register="blueprint",
        title="施密特正交化过程与最小二乘正交投影",
        subtitle="分步呈现减去投影分量后内积归零的直角锁定，以及最小二乘残差 e ⊥ Col(A)",
        body_html=body,
        script_js=js,
    )
