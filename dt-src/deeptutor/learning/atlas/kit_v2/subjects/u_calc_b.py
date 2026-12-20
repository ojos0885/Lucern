"""University Calculus Kit v2 interactive template builders — Part B (4 extra-15 templates)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from ..shell import (
    _JS_SEG_HELPER,
    _defs_4layer_extra,
    _doc,
    _safe_float,
    _safe_int,
    _seg_group_extra,
    _slider,
)

from .u_calc_a import _bilingual_script


def _build_ucalc_deriv_tangent_mvt(
    params: dict[str, Any],
    *,
    doc_fn: Callable[..., str] = _doc,
) -> str:
    mode = str(params.get("mode", "lagrange")).strip()
    if mode not in ("deriv", "rolle", "lagrange", "cauchy"):
        mode = "lagrange"
    a_v = _safe_float(params.get("a"), -1.0, -1.6, 0.2)
    b_v = _safe_float(params.get("b"), 1.8, 0.5, 2.4)
    x0_v = _safe_float(params.get("x0"), 0.5, -1.2, 2.0)
    h_v = _safe_float(params.get("h"), 0.9, 0.15, 1.8)
    ai, bi, xi, hi = (round(v * 20, 1) for v in (a_v, b_v, x0_v, h_v))
    body = f"""<section class="ctrl-bar">
  {_seg_group_extra("udm-mode", "选择微分与中值定理模式", [("deriv", "导数割线逼近"), ("rolle", "罗尔定理"), ("lagrange", "拉格朗日中值"), ("cauchy", "柯西中值")], mode)}
  {_slider("udm-a", "左端 <i>a</i>", "udm-av", f"{a_v:.2f}", -32, 4, ai, "调整左端点 a", step=0.2)}
  {_slider("udm-b", "右端 <i>b</i>", "udm-bv", f"{b_v:.2f}", 10, 48, bi, "调整右端点 b", step=0.2)}
  {_slider("udm-x0", "动点 <i>x</i><sub>0</sub>", "udm-xv", f"{x0_v:.2f}", -24, 40, xi, "调整切点 x0", step=0.2)}
  {_slider("udm-h", "步长 <i>h</i>", "udm-hv", f"{h_v:.2f}", 3, 36, hi, "调整割线步长 h", step=0.2)}
  <button type="button" id="udm-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="readout lk-kpi-bar">
  <span class="pill lk-kpi" id="udm-k1">割线斜率 k</span>
  <span class="pill lk-kpi" id="udm-k2">切线斜率</span>
  <span class="pill lk-kpi" id="udm-k3">中值点 ξ</span>
  <span class="pill lk-kpi" id="udm-k4">线性近似误差 |Δy−dy|</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="导数切线与三大微分中值定理几何实验室">
      <title>导数极限割线与罗尔、拉格朗日、柯西中值定理几何联动</title>
      <desc>展示割线平行平移至曲线相切的中值点与微元增量线性近似误差</desc>
      {_defs_4layer_extra("udm", 640, 400, '<clipPath id="udm-plot-clip"><rect x="40" y="20" width="564" height="332"/></clipPath>')}
      <g data-s="1">
        <line x1="56" y1="336" x2="594" y2="336" stroke="var(--border-bright)" stroke-width="1.3" marker-end="url(#udm-ah-t)"/>
        <line x1="250" y1="364" x2="250" y2="30" stroke="var(--border-bright)" stroke-width="1.3" marker-end="url(#udm-ah-t)"/>
        <text class="ve-axis-t ts" fill="var(--text-2)" id="udm-ax-x" x="606" y="340">x</text>
        <text class="ve-axis-t ts" fill="var(--text-2)" id="udm-ax-y" x="238" y="34" text-anchor="end">y</text>
        <g clip-path="url(#udm-plot-clip)">
          <path id="udm-bow" d="" fill="url(#udm-wash-i)"/>
          <path id="udm-curve" d="" fill="none" stroke="var(--info)" stroke-width="2.4" stroke-linecap="round"/>
        </g>
      </g>
      <g data-s="2">
        <g clip-path="url(#udm-plot-clip)">
          <line id="udm-sec" x1="120" y1="260" x2="460" y2="120" stroke="var(--text-2)" stroke-width="1.8" stroke-dasharray="6 4"/>
          <polygon id="udm-tri" points="280,200 350,200 350,165" fill="url(#udm-wash-a)" stroke="var(--accent)" stroke-width="1.4"/>
          <circle id="udm-pa" cx="120" cy="260" r="4.5" fill="var(--surface)" stroke="var(--info)" stroke-width="2.2"/>
          <circle id="udm-pb" cx="460" cy="120" r="4.5" fill="var(--surface)" stroke="var(--info)" stroke-width="2.2"/>
        </g>
        <text class="ts lk-halo" id="udm-la" x="115" y="284" text-anchor="middle">A(a,f(a))</text>
        <text class="ts lk-halo" id="udm-lb" x="465" y="102" text-anchor="middle">B(b,f(b))</text>
      </g>
      <g data-s="3">
        <g clip-path="url(#udm-plot-clip)">
          <line id="udm-drop" x1="300" y1="180" x2="300" y2="336" stroke="var(--accent)" stroke-width="1.4" stroke-dasharray="4 3"/>
          <line id="udm-tan" x1="200" y1="220" x2="400" y2="140" stroke="var(--accent)" stroke-width="2.4"/>
          <circle id="udm-halo-c" cx="300" cy="180" r="18" fill="url(#udm-halo)"/>
          <circle id="udm-pxi" cx="300" cy="180" r="5" fill="var(--accent)" stroke="var(--surface)" stroke-width="1.8"/>
        </g>
        <text class="ve-el lk-var lk-halo" id="udm-lxi" x="300" y="356" text-anchor="middle">ξ = 0.50</text>
        <text class="th lk-halo" id="udm-tag" x="480" y="32" text-anchor="middle">拉格朗日: 切线 // 割线</text>
        <text class="ts lk-halo" id="udm-err" x="480" y="58" text-anchor="middle">Δy - dy = 0.00</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>若函数在闭区间连续、在开区间可导，将连接端点 <i>A</i>、<i>B</i> 的<strong>割线平行平移</strong>，必在开区间内至少一处 <i>&xi;</i> 与曲线相切；在可导点，当 <i>h</i> &rarr; 0 时割线极限即为导数切线。</figcaption>
  <ol class="ve-cap">
    <li>罗尔定理是拉格朗日中值定理在 <i>f</i>(<i>a</i>) = <i>f</i>(<i>b</i>) 时的水平特例，中值点处切线水平 <i>f</i>'(<i>&xi;</i>) = 0。</li>
    <li>拉格朗日中值定理将函数增量 &Delta;<i>y</i> 精确化为微分斜率乘以区间宽，弓形区展示非线性弯曲带来的误差。</li>
    <li>柯西中值定理中自变量也由参数函数 <i>g</i>(<i>t</i>) 驱动，本例有 g′(t) ≥ 0.25，斜率比变为 <i>f</i>'(<i>&xi;</i>) / <i>g</i>'(<i>&xi;</i>)。</li>
  </ol>
</figure>"""
    js = (
        "(function(){" + _JS_SEG_HELPER +
        "var sa=document.getElementById('udm-a'),sb=document.getElementById('udm-b'),sx=document.getElementById('udm-x0'),sh=document.getElementById('udm-h'),"
        "av=document.getElementById('udm-av'),bv=document.getElementById('udm-bv'),xv=document.getElementById('udm-xv'),hv=document.getElementById('udm-hv'),"
        "cv=document.getElementById('udm-curve'),bw=document.getElementById('udm-bow'),sc=document.getElementById('udm-sec'),tr=document.getElementById('udm-tri'),"
        "pa=document.getElementById('udm-pa'),pb=document.getElementById('udm-pb'),pxi=document.getElementById('udm-pxi'),hl=document.getElementById('udm-halo-c'),"
        "tn=document.getElementById('udm-tan'),dp=document.getElementById('udm-drop'),la=document.getElementById('udm-la'),lb=document.getElementById('udm-lb'),"
        "axX=document.getElementById('udm-ax-x'),axY=document.getElementById('udm-ax-y'),"
        "lxi=document.getElementById('udm-lxi'),tg=document.getElementById('udm-tag'),er=document.getElementById('udm-err'),"
        "k1=document.getElementById('udm-k1'),k2=document.getElementById('udm-k2'),k3=document.getElementById('udm-k3'),k4=document.getElementById('udm-k4'),"
        "rst=document.getElementById('udm-reset');"
        "var scaleX,scaleY;function gx(x){return 250+x*scaleX;}function gy(y){return 336-y*scaleY;}"
        "function upd(){var md=_gs('udm-mode','lagrange'),a=sa?+sa.value/20:-1,b=sb?+sb.value/20:1.8,x0=sx?+sx.value/20:0.5,h=sh?+sh.value/20:0.9;"
        "sa.disabled=sb.disabled=md==='deriv';sx.disabled=sh.disabled=md!=='deriv';"
        "if(av)av.textContent=a.toFixed(2);if(bv)bv.textContent=b.toFixed(2);if(xv)xv.textContent=x0.toFixed(2);if(hv)hv.textContent=h.toFixed(2);"
        "var rDen=Math.max(1.0,(b-a)*(b-a));"
        "var f=function(x){if(md==='rolle')return 1.15+1.2*(x-a)*(b-x)/rDen;return 0.26*x*x*x-0.55*x+1.5;};"
        "var df=function(x){if(md==='rolle')return 1.2*(a+b-2*x)/rDen;return 0.78*x*x-0.55;};"
        "var gP=function(t){return 0.55*t+0.25*Math.sin(1.2*t)+0.2;};"
        "var dgP=function(t){return 0.55+0.30*Math.cos(1.2*t);};"
        "var fP=function(t){return 0.18*t*t+0.35*t+0.4*Math.cos(0.9*t)+1.1;};"
        "var dfP=function(t){return 0.36*t+0.35-0.36*Math.sin(0.9*t);};"
        "var xL=md==='deriv'?x0:a,xR=md==='deriv'?x0+h:b;"
        "var gxL=md==='cauchy'?gP(xL):xL,gxR=md==='cauchy'?gP(xR):xR;"
        "var yL=md==='cauchy'?fP(xL):f(xL),yR=md==='cauchy'?fP(xR):f(xR);"
        "var kSec=(yR-yL)/(gxR-gxL);"
        "var xi=md==='deriv'?x0:(md==='rolle'?(a+b)/2:0.5*(xL+xR));"
        "if(md==='lagrange'){xi=(a+b>=0?1:-1)*Math.sqrt((a*a+a*b+b*b)/3);}"
        "else if(md==='cauchy'){var bestC=xL,bErrC=1e9,loC=xL,hiC=xR,foundBracket=false;var prevPhi=dfP(xL)/dgP(xL)-kSec;"
        "for(var s2=1;s2<=160;s2++){var xt2=xL+(xR-xL)*s2/160,curPhi=dfP(xt2)/dgP(xt2)-kSec,d2=Math.abs(curPhi);"
        "if(d2<bErrC){bErrC=d2;bestC=xt2;}if(!foundBracket&&prevPhi*curPhi<=0){loC=xL+(xR-xL)*(s2-1)/160;hiC=xt2;foundBracket=true;}prevPhi=curPhi;}"
        "if(foundBracket){var pLo=dfP(loC)/dgP(loC)-kSec;for(var itB=0;itB<48;itB++){var midC=0.5*(loC+hiC),pMid=dfP(midC)/dgP(midC)-kSec;if(pLo*pMid<=0){hiC=midC;}else{loC=midC;pLo=pMid;}}xi=0.5*(loC+hiC);}else{xi=bestC;}}"
        "var gxXi=md==='cauchy'?gP(xi):xi,yXi=md==='cauchy'?fP(xi):f(xi);"
        "var gpXi=md==='cauchy'?dgP(xi):1.0,fpXi=md==='cauchy'?dfP(xi):df(xi),kTan=fpXi/gpXi;"
        r"""
var minT=md==='rolle'?xL:-1.6;
var maxT=md==='rolle'?xR:Math.max(2.4,xR);
scaleX=Math.min(115,296/maxT);
scaleY=md==='rolle'?140:md==='cauchy'?55:227/Math.max(3,f(maxT));
var pts=[],bPts=[],cXY=[];
for(var i=0;i<=180;i++){
  var t0=minT+(maxT-minT)*i/180,px0=md==='cauchy'?gP(t0):t0,py0=md==='cauchy'?fP(t0):f(t0);
  var cx0=gx(px0),cy0=gy(py0);cXY.push([cx0,cy0]);
  pts.push((i===0?'M':'L')+cx0.toFixed(1)+' '+cy0.toFixed(1));
}
"""
        "for(var j=0;j<=36;j++){var tb=xL+(xR-xL)*j/36,bx0=md==='cauchy'?gP(tb):tb,by0=md==='cauchy'?fP(tb):f(tb);bPts.push((j===0?'M':'L')+gx(bx0).toFixed(1)+' '+gy(by0).toFixed(1));}"
        "bPts.push('L'+gx(gxR).toFixed(1)+' '+gy(yR).toFixed(1)+' L'+gx(gxL).toFixed(1)+' '+gy(yL).toFixed(1)+' Z');"
        "if(cv)cv.setAttribute('d',pts.join(' '));if(bw)bw.setAttribute('d',bPts.join(' '));"
        "var sx1=gx(gxL)-18,sy1=gy(yL-kSec*(18/scaleX)),sx2=gx(gxR)+18,sy2=gy(yR+kSec*(18/scaleX));"
        "if(sc){sc.setAttribute('x1',sx1.toFixed(1));sc.setAttribute('y1',sy1.toFixed(1));sc.setAttribute('x2',sx2.toFixed(1));sc.setAttribute('y2',sy2.toFixed(1));}"
        "if(pa){pa.setAttribute('cx',gx(gxL).toFixed(1));pa.setAttribute('cy',gy(yL).toFixed(1));}"
        "if(pb){pb.setAttribute('cx',gx(gxR).toFixed(1));pb.setAttribute('cy',gy(yR).toFixed(1));}"
        "var span=Math.min(.48,60/(Math.abs(kTan*scaleY)||1));var tx1=gx(gxXi-span),ty1=gy(yXi-span*kTan),tx2=gx(gxXi+span),ty2=gy(yXi+span*kTan);"
        "if(tn){tn.setAttribute('x1',tx1.toFixed(1));tn.setAttribute('y1',ty1.toFixed(1));tn.setAttribute('x2',tx2.toFixed(1));tn.setAttribute('y2',ty2.toFixed(1));}"
        "if(pxi){pxi.setAttribute('cx',gx(gxXi).toFixed(1));pxi.setAttribute('cy',gy(yXi).toFixed(1));}"
        "if(hl){hl.setAttribute('cx',gx(gxXi).toFixed(1));hl.setAttribute('cy',gy(yXi).toFixed(1));}"
        "if(dp){dp.setAttribute('x1',gx(gxXi).toFixed(1));dp.setAttribute('y1',gy(yXi).toFixed(1));dp.setAttribute('x2',gx(gxXi).toFixed(1));}"
        "var triX1=gx(gxL),triY1=gy(yL),triX2=gx(gxR),triY2=gy(yR);"
        "if(tr)tr.setAttribute('points',triX1.toFixed(1)+','+triY1.toFixed(1)+' '+triX2.toFixed(1)+','+triY1.toFixed(1)+' '+triX2.toFixed(1)+','+triY2.toFixed(1));"
        "function segClr(ax,ay,bx,by,x0,y0,x1,y1){if(Math.max(ax,bx)<x0||Math.min(ax,bx)>x1||Math.max(ay,by)<y0||Math.min(ay,by)>y1)return 0;var dx=bx-ax,dy=by-ay;if(dx*dx+dy*dy<1e-4)return 1;var ts=[0,0.5,1];for(var q=0;q<4;q++){var c=q<2?(q?x1:x0):(q>2?y1:y0),t=q<2?(c-ax)/dx:(c-ay)/dy;if(t>0&&t<1)ts.push(t);}for(var q=0;q<ts.length;q++){var px=ax+ts[q]*dx,py=ay+ts[q]*dy;if(px>=x0&&px<=x1&&py>=y0&&py<=y1)return 1;}return 0;}"
        "function pickPtLbl(px0,py0,prefUp){var cands=prefUp?[[-10,-16,'end'],[12,-16,'start'],[0,-22,'middle'],[-12,24,'end'],[14,24,'start'],[0,28,'middle'],[-22,-22,'end'],[22,-22,'start'],[-22,32,'end'],[22,32,'start'],[-28,-28,'end'],[28,36,'start']]:[[12,-16,'start'],[-10,-16,'end'],[14,24,'start'],[-12,24,'end'],[0,-22,'middle'],[22,-22,'start'],[22,32,'start'],[-22,-22,'end'],[-22,32,'end'],[28,36,'start'],[-28,-28,'end']];"
        "var hx=gx(gxXi),hy=gy(yXi),axD=gx(gxL),ayD=gy(yL),bxD=gx(gxR),byD=gy(yR);"
        "var bX=Math.max(92,Math.min(548,px0+cands[0][0])),bY=Math.max(89,Math.min(316,py0+cands[0][1])),bA=cands[0][2],bS=1e9;"
        "for(var ci=0;ci<cands.length;ci++){var tx=Math.max(92,Math.min(548,px0+cands[ci][0])),ty=Math.max(89,Math.min(316,py0+cands[ci][1])),anc=cands[ci][2];"
        "var w=82,x0=(anc==='end'?tx-w:(anc==='start'?tx:tx-w/2))-4,x1=x0+w+8,y0=ty-14,y1=ty+4,bad=0;"
        "for(var si=0;si+1<cXY.length;si++){if(segClr(cXY[si][0],cXY[si][1],cXY[si+1][0],cXY[si+1][1],x0,y0,x1,y1)){bad+=20;break;}}"
        "if(segClr(sx1,sy1,sx2,sy2,x0,y0,x1,y1))bad+=15;if(segClr(tx1,ty1,tx2,ty2,x0,y0,x1,y1))bad+=15;"
        "if(x1>hx-21&&x0<hx+21&&y1>hy-21&&y0<hy+21)bad+=25;if(!prefUp&&laP&&Math.abs(tx-laP[0])<140&&Math.abs(ty-laP[1])<26)bad+=100;"
        "if(x1>axD-7&&x0<axD+7&&y1>ayD-7&&y0<ayD+7)bad+=15;if(x1>bxD-7&&x0<bxD+7&&y1>byD-7&&y0<byD+7)bad+=15;"
        "if(bad<bS){bS=bad;bX=tx;bY=ty;bA=anc;if(!bad)break;}}return [bX,bY,bA];}"
        "var laP=pickPtLbl(gx(gxL),gy(yL),true),lbP=pickPtLbl(gx(gxR),gy(yR),false);"
        "if(la){la.setAttribute('x',laP[0].toFixed(1));la.setAttribute('y',laP[1].toFixed(1));la.setAttribute('text-anchor',laP[2]);la.textContent=md==='deriv'?'P(x₀)':(md==='cauchy'?'A(g('+a.toFixed(2)+'))':'A('+xL.toFixed(2)+')');}"
        "if(lb){lb.setAttribute('x',lbP[0].toFixed(1));lb.setAttribute('y',lbP[1].toFixed(1));lb.setAttribute('text-anchor',lbP[2]);lb.textContent=md==='deriv'?'Q(x₀+h)':(md==='cauchy'?'B(g('+b.toFixed(2)+'))':'B('+xR.toFixed(2)+')');}"
        "var lxCl=Math.max(54,Math.min(585,gx(gxXi)));if(lxi){lxi.setAttribute('x',lxCl.toFixed(1));lxi.textContent=(md==='deriv'?'x₀=':md==='cauchy'?'g(ξ)≈':'ξ≈')+gxXi.toFixed(3);}"
        "if(axX)axX.textContent=md==='cauchy'?'g(t)':'x';if(axY)axY.textContent=md==='cauchy'?'f(t)':'y';"
        "var dyErr=md==='cauchy'?Math.abs(kSec-kTan):Math.abs((yR-yL)-df(xL)*(xR-xL));"
        "var mLabel={deriv:(inEnglish?'Secant → tangent as h → 0':'导数: 割线随 h→0 趋于切线'),rolle:(inEnglish?'Rolle, f(a)=f(b) ⇒ f′(ξ)=0':'罗尔: f(a)=f(b) ⇒ f′(ξ)=0'),lagrange:(inEnglish?'MVT tangent ∥ secant':'拉格朗日: 切线 // 割线'),cauchy:(inEnglish?'Cauchy, f′(ξ)/g′(ξ)=Δf/Δg':'柯西: f′(ξ)/g′(ξ)=Δf/Δg')};"
        "if(tg)tg.textContent=mLabel[md]||mLabel.lagrange;"
        "if(er)er.textContent=md==='cauchy'?(\"f'(ξ)/g'(ξ) = \"+slopeText(kTan)):('|Δy - dy| = '+dyErr.toFixed(3));"
        "function slopeText(v){return (Math.sign(v)*Math.round(Math.abs(v)*1000+1e-9)/1000).toFixed(3);}"
        "k1.textContent=(md==='cauchy'?(inEnglish?'Secant Δf/Δg ≈  ':'割线 Δf/Δg ≈ '):(inEnglish?'Secant slope k ≈  ':'割线斜率 k ≈ '))+slopeText(kSec);"
        "k2.textContent=(md==='cauchy'?(inEnglish?'Tangent f′(ξ)/g′(ξ) ≈  ':'切线 f′(ξ)/g′(ξ) ≈ '):md==='deriv'?(inEnglish?'Tangent f′(x₀) ≈  ':'切线斜率 f′(x₀) ≈ '):(inEnglish?'Tangent f′(ξ) ≈  ':'中值切线斜率 f′(ξ) ≈ '))+slopeText(kTan);"
        "if(k3)k3.textContent=(md==='deriv'?(inEnglish?'Point x₀ =  ':'切点 x₀ = '):(inEnglish?'Interior point ξ ≈  ':'中值点 ξ ≈ '))+xi.toFixed(5);"
        "if(k4)k4.textContent=md==='cauchy'?(\"g'(ξ) = \"+gpXi.toFixed(3)+', Δg = '+(gxR-gxL).toFixed(2)):((inEnglish?'Linear error |Δy−dy| =  ':'线性近似误差 |Δy-dy| = ')+dyErr.toFixed(3));}"
        "_bs('udm-mode',upd);[sa,sb,sx,sh].forEach(function(el){if(el){el.addEventListener('input',upd);el.addEventListener('change',upd);}});"
        f"if(rst)rst.addEventListener('click',function(){{_ss('udm-mode','{mode}');if(sa)sa.value='{ai}';if(sb)sb.value='{bi}';if(sx)sx.value='{xi}';if(sh)sh.value='{hi}';upd();}});upd();}})();"
    )
    return doc_fn(
        register="blueprint",
        title="导数切线与微分中值定理实验室",
        subtitle="联动割线逼近、罗尔/拉格朗日/柯西中值切线平行与线性增量误差带",
        body_html=body,
        script_js=_bilingual_script(
            js,
            labels=["Left end a", "Right end b", "Point x", "Step h"],
            texts={
                'head title, .kit-head h1': "Tangents and mean value theorems",
                '.kit-sub': "Move the secant towards the tangent, compare three mean value theorems and measure the error in a linear approximation.",
                '#udm-mode [data-val="deriv"]': "Secant limit",
                '#udm-mode [data-val="rolle"]': "Rolle",
                '#udm-mode [data-val="lagrange"]': "Lagrange",
                '#udm-mode [data-val="cauchy"]': "Cauchy",
                '#udm-reset': "Reset",
                '#udm-k1': "Secant slope k",
                '#udm-k2': "Tangent slope",
                '#udm-k3': "Interior point ξ",
                '#udm-k4': "Error |Δy−dy|",
                'svg title': "Secant limits and the theorems of Rolle, Lagrange and Cauchy",
                'desc': "Find the point where the tangent is parallel to the secant. Compare the true increment with its linear approximation.",
                '#udm-tag': "MVT tangent ∥ secant",
                'figcaption': "For a function continuous on [a,b] and differentiable on (a,b), some interior tangent is parallel to the secant AB. At a differentiable point, secant slopes tend to the derivative as h → 0.",
                'summary': "Show the reasoning",
                '.ve-cap > li': [
                    "Rolle’s theorem is the case f(a) = f(b). The tangent at some interior ξ is horizontal, with f′(ξ) = 0.",
                    "The mean value theorem gives the exact increment Δy = f′(ξ)(b−a). The shaded gap shows the effect of curvature.",
                    "In Cauchy’s theorem the horizontal coordinate is g(t). Here g′(t) ≥ 0.25, so the slope is f′(ξ)/g′(ξ).",
                ],
            },
            aria={
                '#udm-mode': "Choose a tangent or mean value experiment",
                '#udm-a': "Move the left endpoint a",
                '#udm-b': "Move the right endpoint b",
                '#udm-x0': "Move the tangent point x₀",
                '#udm-h': "Change the secant step h",
                '#udm-reset': "Reset the controls",
                'svg.ve-svg': "Derivatives and three mean value theorems",
            },
        ),
    )


def _build_ucalc_antideriv_ftc_area(
    params: dict[str, Any],
    *,
    doc_fn: Callable[..., str] = _doc,
) -> str:
    mode = str(params.get("mode", "ftc")).strip()
    if mode not in ("family", "ftc", "subst"):
        mode = "ftc"
    x_v = _safe_float(params.get("x"), 1.6, 0.2, 2.8)
    c_v = _safe_float(params.get("c"), 0.0, -1.0, 1.4)
    dx_v = _safe_float(params.get("dx"), 0.25, 0.10, 0.55)
    xi, ci, dxi = round(x_v * 20, 1), round(c_v * 20, 1), int(round(dx_v * 100))
    body = f"""<section class="ctrl-bar">
  {_seg_group_extra("uft-mode", "选择原函数与积分定理模式", [("family", "原函数族 +C"), ("ftc", "微积分基本定理"), ("subst", "换元缩放 dx→du")], mode)}
  {_slider("uft-x", "上限 <i>x</i>", "uft-xv", f"{x_v:.2f}", 4, 56, xi, "调整积分上限 x", step=0.2)}
  {_slider("uft-c", "常数 <i>C</i>", "uft-cv", f"{c_v:.2f}", -20, 28, ci, "调整原函数垂直平移常数 C", step=0.2)}
  {_slider("uft-dx", "微元 &Delta;<i>x</i>", "uft-dxv", f"{dx_v:.2f}", 10, 55, dxi, "调整末端增量微元宽度")}
  <button type="button" id="uft-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="readout lk-kpi-bar">
  <span class="pill lk-kpi" id="uft-k1">积分函数 F(x) = 0.00</span>
  <span class="pill lk-kpi" id="uft-k2">被积函数 f(x) = 0.00</span>
  <span class="pill lk-kpi" id="uft-k3">斜率 F'(x) = 0.00</span>
  <span class="pill lk-kpi" id="uft-k4">面积增量 ΔA ≈ f(x)Δx = 0.00</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="原函数族上下联动与微积分基本定理面积增量图">
      <title>原函数 F(x) 斜率与定积分累积面积 f(t) 双联坐标图</title>
      <desc>上图显示原函数曲线与垂直平移族，下图显示积分累积面积与微元增量薄条</desc>
      {_defs_4layer_extra("uft", 640, 400, '<clipPath id="uft-top-clip"><rect x="66" y="20" width="526" height="170"/></clipPath><clipPath id="uft-bot-clip"><rect x="66" y="210" width="526" height="152"/></clipPath>')}
      <g data-s="1">
        <line x1="66" y1="147" x2="588" y2="147" stroke="var(--border-bright)" stroke-width="1.2" marker-end="url(#uft-ah-t)"/>
        <line x1="90" y1="190" x2="90" y2="24" stroke="var(--border-bright)" stroke-width="1.2" marker-end="url(#uft-ah-t)"/>
        <text class="ve-axis-t ts" fill="var(--text-2)" id="uft-tx1" x="598" y="151">x</text>
        <text class="ve-axis-t ts" fill="var(--text-2)" id="uft-ty1" x="104" y="34">F(x)</text>
        <g clip-path="url(#uft-top-clip)">
          <path id="uft-g1" d="" fill="none" stroke="var(--border-bright)" stroke-width="1.3" stroke-dasharray="4 3"/>
          <path id="uft-g2" d="" fill="none" stroke="var(--border-bright)" stroke-width="1.3" stroke-dasharray="4 3"/>
          <path id="uft-F" d="" fill="none" stroke="var(--accent)" stroke-width="2.4" stroke-linecap="round"/>
          <polygon id="uft-tri" points="300,100 340,100 340,75" fill="url(#uft-wash-a)" stroke="var(--accent)" stroke-width="1.4"/>
          <circle id="uft-halo-c" cx="300" cy="100" r="16" fill="url(#uft-halo)"/>
          <circle id="uft-pF" cx="300" cy="100" r="4.8" fill="var(--accent)" stroke="var(--surface)" stroke-width="1.8"/>
        </g>
      </g>
      <g data-s="2">
        <line x1="66" y1="358" x2="588" y2="358" stroke="var(--border-bright)" stroke-width="1.2" marker-end="url(#uft-ah-t)"/>
        <line x1="90" y1="374" x2="90" y2="212" stroke="var(--border-bright)" stroke-width="1.2" marker-end="url(#uft-ah-t)"/>
        <text class="ve-axis-t ts" fill="var(--text-2)" id="uft-tx2" x="598" y="362">t</text>
        <text class="ve-axis-t ts" fill="var(--text-2)" id="uft-ty2" x="104" y="222">f(t)</text>
        <g clip-path="url(#uft-bot-clip)">
          <path id="uft-area" d="" fill="url(#uft-wash-i)"/>
          <rect id="uft-strip" x="300" y="260" width="32" height="98" fill="url(#uft-wash-a)" stroke="var(--accent)" stroke-width="1.4"/>
          <path id="uft-f" d="" fill="none" stroke="var(--info)" stroke-width="2.4" stroke-linecap="round"/>
          <circle id="uft-pf" cx="300" cy="260" r="4.5" fill="var(--info)" stroke="var(--surface)" stroke-width="1.8"/>
        </g>
      </g>
      <g data-s="3">
        <line id="uft-cur" x1="300" y1="34" x2="300" y2="358" stroke="var(--text-2)" stroke-width="1.2" stroke-dasharray="4 3"/>
        <text class="ts lk-halo" id="uft-xlbl" x="300" y="380" text-anchor="middle">x = 1.60</text>
        <text class="th lk-halo" id="uft-tag" x="398" y="32" text-anchor="middle">面积导数 F'(x) = f(x)</text>
        <text class="ve-el lk-halo" id="uft-dA" x="455" y="230" text-anchor="middle">ΔA ≈ f(x)·Δx</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>微积分基本定理将<strong>累积面积变化率</strong>与<strong>原函数切线斜率</strong>统一：<i>F</i>'(<i>x</i>) = <i>f</i>(<i>x</i>)，且 &Delta;<i>C</i> 平移不改变任意区间定积分。</figcaption>
  <ol class="ve-cap">
    <li>在同一积分区间内，任意两条原函数曲线 <i>F</i>(<i>x</i>) + <i>C</i> 仅作铅垂平移，同横坐标处的切线完全平行。</li>
    <li>积分上限右移 &Delta;<i>x</i>，下部浅色微元条面积 <i>f</i>(<i>x</i>)&Delta;<i>x</i> 等于切线增量 d<i>F</i>，一般只近似实际增量 &Delta;<i>F</i>。准确增量应在新增区间上积分。</li>
    <li>换元积分变量代换 <i>t</i> = 1.5<i>u</i> 将积分区间压缩为 <i>x</i>/1.5 并按 &phi;'(<i>u</i>) = 1.5 缩放高度，总积分面积严格守恒。</li>
  </ol>
</figure>"""
    js = (
        "(function(){" + _JS_SEG_HELPER +
        "var sx=document.getElementById('uft-x'),sc=document.getElementById('uft-c'),sd=document.getElementById('uft-dx'),"
        "xv=document.getElementById('uft-xv'),cv=document.getElementById('uft-cv'),dxv=document.getElementById('uft-dxv'),"
        "pF=document.getElementById('uft-F'),g1=document.getElementById('uft-g1'),g2=document.getElementById('uft-g2'),"
        "pf=document.getElementById('uft-f'),ar=document.getElementById('uft-area'),st=document.getElementById('uft-strip'),"
        "dotF=document.getElementById('uft-pF'),dotf=document.getElementById('uft-pf'),hl=document.getElementById('uft-halo-c'),"
        "tr=document.getElementById('uft-tri'),cu=document.getElementById('uft-cur'),xl=document.getElementById('uft-xlbl'),"
        "tx1=document.getElementById('uft-tx1'),ty1=document.getElementById('uft-ty1'),tx2=document.getElementById('uft-tx2'),ty2=document.getElementById('uft-ty2'),"
        "tg=document.getElementById('uft-tag'),dA=document.getElementById('uft-dA'),"
        "k1=document.getElementById('uft-k1'),k2=document.getElementById('uft-k2'),k3=document.getElementById('uft-k3'),k4=document.getElementById('uft-k4'),"
        "rst=document.getElementById('uft-reset');"
        "function px(t){return 90+t*142;}"
        "function pyT(y){return 147-y*17;}function pyB(y){return 358-y*49;}"
        "function upd(){var md=_gs('uft-mode','ftc'),x=sx?+sx.value/20:1.6,C=sc?+sc.value/20:0,dx=sd?+sd.value/100:0.25;"
        "if(xv)xv.textContent=x.toFixed(2);if(cv)cv.textContent=C.toFixed(2);if(dxv)dxv.textContent=dx.toFixed(2);"
        "var kSub=md==='subst'?1.5:1.0,uMax=3.4/kSub,uEnd=x/kSub,du=dx/kSub;"
        "var fn0=function(t){return 0.52*Math.sin(1.5*t)+1.02;};"
        "var Fn0=function(t){return 1.02*t-(0.52/1.5)*(Math.cos(1.5*t)-1);};"
        "var fn=function(u){return kSub*fn0(kSub*u);};"
        "var Fn=function(u){return Fn0(kSub*u);};"
        "var dF=[],dg1=[],dg2=[],df=[],da=['M'+px(0).toFixed(1)+' 358'];"
        "for(var i=0;i<=80;i++){var tt=uMax*i/80,yv=fn(tt),Yv=Fn(tt)+C;"
        "dF.push((i===0?'M':'L')+px(tt).toFixed(1)+' '+pyT(Yv).toFixed(1));"
        "dg1.push((i===0?'M':'L')+px(tt).toFixed(1)+' '+pyT(Yv+0.7).toFixed(1));"
        "dg2.push((i===0?'M':'L')+px(tt).toFixed(1)+' '+pyT(Yv-0.7).toFixed(1));"
        "df.push((i===0?'M':'L')+px(tt).toFixed(1)+' '+pyB(yv).toFixed(1));}"
        "for(var j=0;j<=40;j++){var ta=uEnd*j/40;da.push('L'+px(ta).toFixed(1)+' '+pyB(fn(ta)).toFixed(1));}"
        "da.push('L'+px(uEnd).toFixed(1)+' 358 Z');"
        "if(pF)pF.setAttribute('d',dF.join(' '));if(g1){g1.setAttribute('d',dg1.join(' '));g1.style.display=md==='family'?'inline':'none';}"
        "if(g2){g2.setAttribute('d',dg2.join(' '));g2.style.display=md==='family'?'inline':'none';}"
        "if(pf)pf.setAttribute('d',df.join(' '));if(ar)ar.setAttribute('d',da.join(' '));"
        "var Fx=Fn(uEnd)+C,fx=fn(uEnd),xpx=px(uEnd),yFpx=pyT(Fx),yfpx=pyB(fx),wpx=du*142;"
        "if(st){st.setAttribute('x',xpx.toFixed(1));st.setAttribute('y',yfpx.toFixed(1));st.setAttribute('width',wpx.toFixed(1));st.setAttribute('height',Math.max(2,358-yfpx).toFixed(1));}"
        "if(dotF){dotF.setAttribute('cx',xpx.toFixed(1));dotF.setAttribute('cy',yFpx.toFixed(1));}"
        "if(hl){hl.setAttribute('cx',xpx.toFixed(1));hl.setAttribute('cy',yFpx.toFixed(1));}"
        "if(dotf){dotf.setAttribute('cx',xpx.toFixed(1));dotf.setAttribute('cy',yfpx.toFixed(1));}"
        "if(tr){var triW=wpx,duTri=triW/142,txEnd=xpx+triW,tyEnd=pyT(Fx+fx*duTri);tr.setAttribute('points',xpx.toFixed(1)+','+yFpx.toFixed(1)+' '+txEnd.toFixed(1)+','+yFpx.toFixed(1)+' '+txEnd.toFixed(1)+','+tyEnd.toFixed(1));}"
        "if(cu){cu.setAttribute('y1',yFpx);cu.setAttribute('x1',xpx.toFixed(1));cu.setAttribute('x2',xpx.toFixed(1));}"
        "if(xl){xl.setAttribute('x',Math.max(70,Math.min(570,xpx)).toFixed(1));xl.textContent=md==='subst'?('u = '+uEnd.toFixed(2)+' (x='+x.toFixed(2)+')'):('x = '+x.toFixed(2));}"
        "if(tx1)tx1.textContent=md==='subst'?'u':'x';if(ty1)ty1.textContent=md==='subst'?'G(u)':'F(x)';"
        "if(tx2)tx2.textContent=md==='subst'?'u':'t';if(ty2)ty2.textContent=md==='subst'?'g(u)':'f(t)';"
        "var areaExact=Fn0(x),inc=fx*du;"
        "var ml={family:(inEnglish?'Vertical shift by C':'原函数族的常数平移'),ftc:(inEnglish?'Area rate F′(x) = f(x)':\"面积导数 F'(x) = f(x)\"),subst:(inEnglish?'Same integral  ':'换元积分面积守恒: ')+areaExact.toFixed(3)};"
        "if(tg)tg.textContent=ml[md]||ml.ftc;if(dA)dA.textContent=md==='subst'?('∫g(u)du = '+areaExact.toFixed(3)):('ΔA ≈ '+inc.toFixed(2));"
        "if(k1)k1.textContent=md==='subst'?((inEnglish?'Integral =  ':'面积守恒 ∫ = ')+areaExact.toFixed(3)):((inEnglish?'Antiderivative with C =  ':'原函数（含 C）= ')+Fx.toFixed(2));"
        "if(k2)k2.textContent=md==='subst'?((inEnglish?'New integrand g(u) =  ':'换元核 g(u) = ')+fx.toFixed(2)):((inEnglish?'Integrand f(x) =  ':'被积函数 f(x) = ')+fx.toFixed(2));"
        "if(k3)k3.textContent=md==='subst'?((inEnglish?'Slope G′(u) =  ':\"斜率 G'(u) = \")+fx.toFixed(2)):((inEnglish?'Slope F′(x) =  ':\"斜率 F'(x) = \")+fx.toFixed(2));"
        "if(k4)k4.textContent=(inEnglish?'Tangent increment ≈  ':'切线增量 ≈ ')+inc.toFixed(4)+(inEnglish?', actual increment ≈  ':'，实际增量 ≈ ')+(Fn0(x+dx)-Fn0(x)).toFixed(4);}"
        "_bs('uft-mode',upd);[sx,sc,sd].forEach(function(el){if(el){el.addEventListener('input',upd);el.addEventListener('change',upd);}});"
        f"if(rst)rst.addEventListener('click',function(){{_ss('uft-mode','{mode}');if(sx)sx.value='{xi}';if(sc)sc.value='{ci}';if(sd)sd.value='{dxi}';upd();}});upd();}})();"
    )
    return doc_fn(
        register="blueprint",
        title="原函数族与微积分基本定理交互仪",
        subtitle="上下双联坐标直击 F(x) 斜率与 f(t) 累积面积微元 ΔA ≈ f(x)Δx 的等价性",
        body_html=body,
        script_js=_bilingual_script(
            js,
            labels=["Upper limit x", "Constant C", "Width Δx"],
            texts={
                'head title, .kit-head h1': "Antiderivatives and the fundamental theorem of calculus",
                '.kit-sub': "Compare the slope of F with the increment in accumulated area ΔA ≈ f(x)Δx.",
                '#uft-mode [data-val="family"]': "Family +C",
                '#uft-mode [data-val="ftc"]': "Fundamental theorem",
                '#uft-mode [data-val="subst"]': "Substitution",
                '#uft-reset': "Reset",
                '#uft-k1': "Antiderivative F(x)",
                '#uft-k2': "Integrand f(x)",
                '#uft-k3': "Slope F′(x)",
                '#uft-k4': "Area increment",
                'svg title': "The slope of F and the area under f",
                'desc': "The upper plot shows vertical translates of an antiderivative. The lower plot shows accumulated area and the added strip.",
                '#uft-tag': "Area rate F′(x) = f(x)",
                'figcaption': "At points of continuity the rate of accumulation is F′(x) = f(x). Adding a constant to F leaves every difference F(b)−F(a) unchanged.",
                'summary': "Show the reasoning",
                '.ve-cap > li': [
                    "On an interval any two antiderivatives differ by a constant. Their tangents at each common abscissa are parallel.",
                    "Move the upper limit by Δx. The rectangle f(x)Δx gives the tangent increment dF. For the exact increment ΔF, integrate over the added interval.",
                    "With t = 1.5u the upper limit becomes x/1.5 and the integrand gains a factor of 1.5. The integral stays the same.",
                ],
            },
            aria={
                '#uft-mode': "Choose how to display an antiderivative",
                '#uft-x': "Change the upper integration limit",
                '#uft-c': "Shift the antiderivative vertically",
                '#uft-dx': "Change the width of the final strip",
                '#uft-reset': "Reset the controls",
                'svg.ve-svg': "Antiderivatives, accumulated area and its rate of change",
            },
        ),
    )


def _build_ucalc_ode_slope_field(
    params: dict[str, Any],
    *,
    doc_fn: Callable[..., str] = _doc,
) -> str:
    mode = str(params.get("mode", "logistic")).strip()
    if mode not in ("separable", "linear", "logistic", "damped"):
        mode = "logistic"
    y0_v = _safe_float(params.get("y0"), 0.5, -1.5, 2.5)
    k_v = _safe_float(params.get("k"), 1.0, 0.4, 2.0)
    z_v = _safe_float(params.get("zeta"), 0.35, 0.1, 1.2)
    yi, ki, zi = round(y0_v * 20, 1), round(k_v * 20, 1), round(z_v * 20, 1)
    body = f"""<section class="ctrl-bar">
  {_seg_group_extra("uos-mode", "选择常微分方程类型", [("separable", "可分离变量"), ("linear", "一阶线性"), ("logistic", "Logistic 增长"), ("damped", "二阶阻尼相图")], mode)}
  {_slider("uos-y0", "初始纵坐标", "uos-yv", f"{y0_v:.2f}", -30, 50, yi, "调整初始纵坐标 y0", step=0.2)}
  {_slider("uos-k", "参数 <i>k</i>", "uos-kv", f"{k_v:.2f}", 8, 40, ki, "调整增长率或方程系数 k", step=0.2)}
  {_slider("uos-zeta", "阻尼 &zeta;", "uos-zv", f"{z_v:.2f}", 2, 24, zi, "调整二阶阻尼比 zeta", step=0.2)}
  <button type="button" id="uos-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="readout lk-kpi-bar">
  <span class="pill lk-kpi" id="uos-k1">初值点 (x₀, y₀) = (0.0, 0.50)</span>
  <span class="pill lk-kpi" id="uos-k2">切线斜率 y'(x₀) = 0.00</span>
  <span class="pill lk-kpi" id="uos-k3">平衡稳态 y∞ = 2.00</span>
  <span class="pill lk-kpi" id="uos-k4">当前模型: Logistic 增长</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 600 450" role="img" aria-label="微分方程方向场斜率短棍与特解积分曲线">
      <title>13x9 斜率方向场、等倾线与初值特解轨线</title>
      <desc>在方向场中从给定初值出发积分绘制特解曲线并对比平衡解渐近线</desc>
      {_defs_4layer_extra("uos", 600, 450, '<clipPath id="uos-plot-clip"><rect x="52" y="28" width="516" height="392"/></clipPath>')}
      <g data-s="1">
        <g clip-path="url(#uos-plot-clip)">
          <polygon id="uos-iso" points="62,135 552,135 552,179 62,179" fill="url(#uos-wash-o)"/>
          <g id="uos-field"></g>
        </g>
        <line id="uos-axis-x" x1="56" y1="248" x2="564" y2="248" stroke="var(--border-bright)" stroke-width="1.2" marker-end="url(#uos-ah-t)"/>
        <line id="uos-axis-y" x1="175" y1="418" x2="175" y2="30" stroke="var(--border-bright)" stroke-width="1.2" marker-end="url(#uos-ah-t)"/>
        <text class="ve-axis-t ts" fill="var(--text-2)" id="uos-ax-x" x="572" y="252">x</text>
        <text class="ve-axis-t ts" fill="var(--text-2)" id="uos-ax-y" x="190" y="38">y</text>
      </g>
      <g data-s="2">
        <g clip-path="url(#uos-plot-clip)">
          <line id="uos-asym" x1="62" y1="115" x2="554" y2="115" stroke="var(--ok)" stroke-width="1.6" stroke-dasharray="6 4"/>
          <path id="uos-fam1" d="" fill="none" stroke="var(--border-bright)" stroke-width="1.3" stroke-dasharray="4 3"/>
          <path id="uos-fam2" d="" fill="none" stroke="var(--border-bright)" stroke-width="1.3" stroke-dasharray="4 3"/>
          <path id="uos-sol" d="" fill="none" stroke="var(--accent)" stroke-width="2.6" stroke-linecap="round"/>
        </g>
      </g>
      <g data-s="3">
        <g clip-path="url(#uos-plot-clip)">
          <line id="uos-tan" x1="145" y1="220" x2="205" y2="200" stroke="var(--info)" stroke-width="2.2"/>
          <circle id="uos-halo-c" cx="175" cy="210" r="18" fill="url(#uos-halo)"/>
          <circle id="uos-p0" cx="175" cy="210" r="5" fill="var(--accent)" stroke="var(--surface)" stroke-width="1.8"/>
        </g>
        <text class="th lk-halo" id="uos-tag" x="420" y="42" text-anchor="middle">切线方向与斜率场严格重合</text>
        <text class="ts lk-halo" id="uos-albl" x="412" y="428" text-anchor="middle">稳态平衡线</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>一阶微分方程 <i>y</i>' = <i>f</i>(<i>x</i>, <i>y</i>) 在平面每点指定一根斜率短棍，<strong>特解曲线处处与所在处短棍相切</strong>。</figcaption>
  <ol class="ve-cap">
    <li>可分离与一阶线性方程中通解随初值 <i>y</i><sub>0</sub> 形成一族互不相交（满足 Lipschitz 条件）的积分曲线。</li>
    <li>Logistic 模型 <i>y</i>' = <i>ky</i>(1 &minus; <i>y</i>/2) 拥有 <i>y</i> = 0 与 <i>y</i> = 2 两条平衡解。正初值的解向前趋于 2，负初值时要检查有限时间发散。</li>
    <li>二阶阻尼系统相图在 (<i>y</i>, <i>y</i>') 平面呈现欠阻尼螺旋或无振荡衰减。此处固定初始位移 1.4，滑块调初始速度。</li>
  </ol>
</figure>"""
    js = (
        "(function(){" + _JS_SEG_HELPER +
        "var sy=document.getElementById('uos-y0'),sk=document.getElementById('uos-k'),sz=document.getElementById('uos-zeta'),"
        "yv=document.getElementById('uos-yv'),kv=document.getElementById('uos-kv'),zv=document.getElementById('uos-zv'),"
        "fg=document.getElementById('uos-field'),sl=document.getElementById('uos-sol'),f1=document.getElementById('uos-fam1'),f2=document.getElementById('uos-fam2'),"
        "ay=document.getElementById('uos-asym'),iso=document.getElementById('uos-iso'),p0=document.getElementById('uos-p0'),"
        "axX=document.getElementById('uos-ax-x'),axY=document.getElementById('uos-ax-y'),"
        "hl=document.getElementById('uos-halo-c'),tn=document.getElementById('uos-tan'),tg=document.getElementById('uos-tag'),al=document.getElementById('uos-albl'),"
        "k1=document.getElementById('uos-k1'),k2=document.getElementById('uos-k2'),k3=document.getElementById('uos-k3'),k4=document.getElementById('uos-k4'),"
        "rst=document.getElementById('uos-reset');"
        "var ns=fg?fg.namespaceURI:'';"
        "var originX,originY,unit;function px(x){return originX+x*unit;}function py(y){return originY-y*unit;}"
        "function upd(){var md=_gs('uos-mode','logistic'),y0=sy?+sy.value/20:0.5,k=sk?+sk.value/20:1.0,ze=sz?+sz.value/20:0.35;"
        "if(yv)yv.textContent=y0.toFixed(2);if(kv)kv.textContent=k.toFixed(2);if(zv)zv.textContent=ze.toFixed(2);"
        r"""
var phase=md==='damped';
sz.disabled=!phase;
originX=phase?307:175;originY=phase?230:248;
unit=phase?Math.min(63,148/Math.hypot(1.4*k,Math.abs(y0)+.8),232/Math.hypot(1.4,(Math.abs(y0)+.8)/k)):61;
var axisX=document.getElementById('uos-axis-x'),axisY=document.getElementById('uos-axis-y');
axisX.setAttribute('y1',originY);axisX.setAttribute('y2',originY);
axisY.setAttribute('x1',originX);axisY.setAttribute('x2',originX);
axX.setAttribute('y',originY+5);axX.textContent=phase?'y':'x';
axY.setAttribute('x',originX+14);axY.textContent=phase?'v':'y';
"""
        "var slope=function(x,y){if(md==='separable')return 0.45*k*x*(1.8-y);if(md==='linear')return -k*y+0.7*x+0.5;return k*y*(1-y/2);};"
        "if(fg){while(fg.firstChild)fg.removeChild(fg.firstChild);"
        "for(var ix=0;ix<13;ix++){for(var iy=0;iy<9;iy++){var gx=(79+ix*38-originX)/unit,gy=(originY-78-iy*39)/unit,ang;"
        "if(md==='damped'){var dvdt=-2*ze*k*gy-k*k*gx;if(gx===0&&gy===0){continue;}else{ang=Math.atan2(dvdt,gy);}}else{ang=Math.atan(slope(gx,gy));}"
        "var dx=11*Math.cos(ang),dy=11*Math.sin(ang);"
        "var ln=document.createElementNS(ns,'line');ln.setAttribute('x1',(px(gx)-dx).toFixed(1));ln.setAttribute('y1',(py(gy)+dy).toFixed(1));"
        "ln.setAttribute('x2',(px(gx)+dx).toFixed(1));ln.setAttribute('y2',(py(gy)-dy).toFixed(1));"
        "ln.setAttribute('stroke','var(--info)');ln.setAttribute('stroke-opacity','0.55');ln.setAttribute('stroke-width','1.4');ln.setAttribute('stroke-linecap','round');fg.appendChild(ln);}}}"
        r"""
// Closed forms avoid Euler drift, including in the critically damped case.
function phasePoint(t,v){
  var a=ze*k,b=v+1.4*a,w=k*Math.sqrt(Math.abs(1-ze*ze)),c,s;
  if(ze===1){c=1;s=t;}
  else if(ze<1){c=Math.cos(w*t);s=Math.sin(w*t)/w;}
  else{c=Math.cosh(w*t);s=Math.sinh(w*t)/w;}
  var envelope=Math.exp(-a*t);
  return [envelope*(1.4*c+b*s),envelope*(v*c-(a*v+1.4*k*k)*s)];
}
function branch(t,h){
  if(md==='separable')return 1.8+(h-1.8)*Math.exp(-.225*k*t*t);
  if(md==='linear'){
    var a=.7/k,b=(.5-a)/k;
    return a*t+b+(h-b)*Math.exp(-k*t);
  }
  if(h===0||h===2)return h;
  var denom=h+(2-h)*Math.exp(-k*t);
  return denom>0?2*h/denom:null;
}
function trace(h){
  var pts=[];
  for(var i=0;i<=800;i++){
    var t=-1.95+i*8.3/800;
    var p=phase?phasePoint(i*.04/k,h):[t,branch(t,h)];
    if(p[1]===null)continue;
    var x=px(p[0]),y=py(p[1]);
    if(!phase&&Math.abs(y)>2000)continue;
    pts.push((pts.length?'L':'M')+x.toFixed(2)+' '+y.toFixed(2));
  }
  return pts.join(' ');
}
"""
        "if(sl)sl.setAttribute('d',trace(y0));if(f1)f1.setAttribute('d',trace(y0+0.8));if(f2)f2.setAttribute('d',trace(y0-0.8));"
        "var xAnchor=md==='damped'?1.4:0,yAnchor=y0;"
        "var dvdt0=md==='damped'?(-2*ze*k*y0-k*k*1.4):slope(0,y0);"
        "var ang0=md==='damped'?Math.atan2(dvdt0,y0):Math.atan(dvdt0);"
        "var m0=phase?(y0===0?null:dvdt0/y0):dvdt0;"
        "var tdx=24*Math.cos(ang0),tdy=24*Math.sin(ang0);"
        "if(p0){p0.setAttribute('cx',px(xAnchor).toFixed(1));p0.setAttribute('cy',py(yAnchor).toFixed(1));}"
        "if(hl){hl.setAttribute('cx',px(xAnchor).toFixed(1));hl.setAttribute('cy',py(yAnchor).toFixed(1));}"
        "if(tn){tn.setAttribute('x1',(px(xAnchor)-tdx).toFixed(1));tn.setAttribute('y1',(py(yAnchor)+tdy).toFixed(1));tn.setAttribute('x2',(px(xAnchor)+tdx).toFixed(1));tn.setAttribute('y2',(py(yAnchor)-tdy).toFixed(1));}"
        "var linA=0.7/k,linB=(0.5-linA)/k;"
        r"""
var label,asym,model;
var blowup=md==='logistic'&&y0<0;
ay.style.display=phase||blowup?'none':'inline';
iso.style.display=phase||blowup?'none':'inline';
if(phase){
  label=ze<1?(inEnglish?'Underdamped':'欠阻尼'):ze===1?(inEnglish?'Critically damped':'临界阻尼'):(inEnglish?'Overdamped':'过阻尼');
  asym=(inEnglish?'Equilibrium (0, 0)':'平衡点 (0, 0)');model='y″ + 2ζky′ + k²y = 0';
}else{
  var equilibrium=md==='logistic'?(y0===0?0:2):1.8;
  var linear=md==='linear';
  var left=linear?linA*(-1.95)+linB:equilibrium,right=linear?linA*6.35+linB:equilibrium;
  var a=px(-1.95),b=px(6.35),l=py(left),r=py(right);
  ay.setAttribute('x1',a);ay.setAttribute('x2',b);
  ay.setAttribute('y1',l);ay.setAttribute('y2',r);
  iso.setAttribute('points',[a,l-15,b,r-15,b,r+15,a,l+15].join(' '));
  label=(inEnglish?'Tangent to field':'特解与方向场相切');
  asym=linear?(inEnglish?'Asymptote y ≈  ':'渐近线 y ≈ ')+linA.toFixed(3)+'x'+(linB>=0?'+':'')+linB.toFixed(3):
    blowup?(inEnglish?'Blow-up at x ≈  ':'向前发散点 x ≈ ')+(Math.log1p(-2/y0)/k).toFixed(4):(inEnglish?'Forward limit  ':'向前极限 ')+equilibrium;
  model=linear?'y′ = −ky + 0.7x + 0.5':md==='separable'?'y′ = 0.45kx(1.8 − y)':'y′ = ky(1 − y/2)';
}
al.textContent=asym;tg.textContent=label;
k1.textContent=(inEnglish?'Initial point (':'初值点 (')+xAnchor.toFixed(1)+', '+y0.toFixed(2)+')';
k2.textContent=phase?(m0===null?(inEnglish?'Vertical phase tangent':'相轨线切线竖直'):'dv/dy ≈ '+m0.toFixed(3)):'y′(0) ≈ '+m0.toFixed(3);
k3.textContent=asym;k4.textContent=model;
}
"""
        "_bs('uos-mode',upd);[sy,sk,sz].forEach(function(el){if(el){el.addEventListener('input',upd);el.addEventListener('change',upd);}});"
        f"if(rst)rst.addEventListener('click',function(){{_ss('uos-mode','{mode}');if(sy)sy.value='{yi}';if(sk)sk.value='{ki}';if(sz)sz.value='{zi}';upd();}});upd();}})();"
    )
    return doc_fn(
        register="instrument",
        title="微分方程斜率场与特解轨线实验室",
        subtitle="在 13×9 方向场中积分求解特解轨线，直觉理解平衡解、渐近线与二阶阻尼相图",
        body_html=body,
        script_js=_bilingual_script(
            js,
            labels=["Initial ordinate", "Parameter k", "Damping ζ"],
            texts={
                'head title, .kit-head h1': "Slope fields and solution curves",
                '.kit-sub': "Follow an initial value through a 13×9 direction field. Explore equilibria, asymptotes and damped motion in the phase plane.",
                '#uos-mode [data-val="separable"]': "Separable",
                '#uos-mode [data-val="linear"]': "First-order linear",
                '#uos-mode [data-val="logistic"]': "Logistic growth",
                '#uos-mode [data-val="damped"]': "Damped motion",
                '#uos-reset': "Reset",
                '#uos-k1': "Initial point",
                '#uos-k2': "Tangent slope",
                '#uos-k3': "Equilibrium",
                '#uos-k4': "Model",
                'svg title': "Direction field and initial value trajectory",
                'desc': "Trace the solution from its initial value and compare it with the equilibrium lines.",
                '#uos-tag': "Tangent to field",
                '#uos-albl': "Equilibrium",
                'figcaption': "For a first-order equation y′ = f(x,y), a short segment indicates the slope at each point of the domain. Solution curves follow these slopes.",
                'summary': "Show the reasoning",
                '.ve-cap > li': [
                    "Change y₀ to select a different solution. Where the local Lipschitz condition gives uniqueness, distinct solution curves cannot cross.",
                    "The logistic equation y′ = ky(1−y/2) has equilibria 0 and 2. For k > 0, positive initial values approach 2. A negative initial value can lead to finite-time blow-up.",
                    "In the (y,y′) plane, compare a damped spiral with decay without oscillations. Initial displacement is 1.4. The slider sets the initial velocity.",
                ],
            },
            aria={
                '#uos-mode': "Select an ordinary differential equation",
                '#uos-y0': "Adjust the initial ordinate y₀",
                '#uos-k': "Adjust the growth rate or coefficient k",
                '#uos-zeta': "Change the damping ratio ζ",
                '#uos-reset': "Reset the controls",
                'svg.ve-svg': "Direction field and particular solution",
            },
        ),
    )


def _build_ucalc_series_convergence_radius(
    params: dict[str, Any],
    *,
    doc_fn: Callable[..., str] = _doc,
) -> str:
    mode = str(params.get("mode", "power")).strip()
    if mode not in ("p_series", "alternating", "power"):
        mode = "power"
    n_v = _safe_int(params.get("n"), 10, 2, 24)
    p_v = _safe_float(params.get("p"), 1.2, 0.5, 2.5)
    x_v = _safe_float(params.get("x"), 0.7, -1.3, 1.3)
    pi, xi = round(p_v * 20, 1), round(x_v * 20, 1)
    body = f"""<section class="ctrl-bar">
  {_seg_group_extra("usr-mode", "选择级数判别模型", [("p_series", "p-级数积分判别"), ("alternating", "交错级数余项"), ("power", "幂级数收敛域")], mode)}
  {_slider("usr-n", "前 <i>N</i> 项", "usr-nv", str(n_v), 2, 24, n_v, "调整部分和截断项数 N")}
  {_slider("usr-p", "指数 <i>p</i>", "usr-pv", f"{p_v:.2f}", 10, 50, pi, "调整 p-级数幂指数 p", step=0.2)}
  {_slider("usr-x", "自变量 <i>x</i>", "usr-xv", f"{x_v:.2f}", -26, 26, xi, "移动测试点 x 检验端点收敛性", step=0.2)}
  <button type="button" id="usr-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="readout lk-kpi-bar">
  <span class="pill lk-kpi" id="usr-k1">部分和 Sₙ = 0.000</span>
  <span class="pill lk-kpi" id="usr-k2">通项 aₙ = 0.000</span>
  <span class="pill lk-kpi" id="usr-k3">收敛半径 R = 1.00</span>
  <span class="pill lk-kpi" id="usr-k4">判定: 收敛</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="无穷级数部分和包络与幂级数收敛区间图">
      <title>部分和 Sₙ 轨迹、交错余项上界与收敛域端点状态</title>
      <desc>上部演示部分和序列收敛或发散趋势，下部数轴标示幂级数收敛区间与左右端点开闭性</desc>
      {_defs_4layer_extra("usr", 640, 400, '<clipPath id="usr-plot-clip"><rect x="60" y="24" width="536" height="276"/></clipPath>')}
      <g data-s="1">
        <line id="usr-zero" x1="62" y1="262" x2="594" y2="262" stroke="var(--border-bright)" stroke-width="1.2" marker-end="url(#usr-ah-t)"/>
        <line x1="62" y1="274" x2="62" y2="28" stroke="var(--border-bright)" stroke-width="1.2" marker-end="url(#usr-ah-t)"/>
        <text id="usr-index" class="ve-axis-t ts" fill="var(--text-2)" x="604" y="266">n</text>
        <text class="ve-axis-t ts" fill="var(--text-2)" x="80" y="38">S<tspan dy="0.25em" font-size="0.72em">n</tspan></text>
        <g clip-path="url(#usr-plot-clip)">
          <g id="usr-bars"></g>
          <line id="usr-lim" x1="62" y1="120" x2="588" y2="120" stroke="var(--ok)" stroke-width="1.5" stroke-dasharray="5 4"/>
          <rect id="usr-rem" x="340" y="105" width="240" height="30" fill="url(#usr-wash-a)" stroke="var(--warn)" stroke-dasharray="4 3" stroke-width="1.2"/>
          <path id="usr-sn" d="" fill="none" stroke="var(--accent)" stroke-width="2.4"/>
          <circle id="usr-halo-c" cx="300" cy="120" r="15" fill="url(#usr-halo)"/>
          <circle id="usr-pN" cx="300" cy="120" r="4.8" fill="var(--accent)" stroke="var(--surface)" stroke-width="1.6"/>
        </g>
        <text class="th lk-halo" id="usr-tag" x="356" y="42" text-anchor="middle">莱布尼茨余项 |R<tspan dy="0.25em" font-size="0.72em">N</tspan><tspan dy="-0.25em">| ≤ a</tspan><tspan dy="0.25em" font-size="0.72em">N+1</tspan></text>
      </g>
      <g id="usr-interval" data-s="2">
        <line x1="62" y1="344" x2="594" y2="344" stroke="var(--border-bright)" stroke-width="1.4" marker-end="url(#usr-ah-t)"/>
        <rect id="usr-band" x="202" y="330" width="240" height="28" rx="4" fill="url(#usr-wash-o)"/>
        <circle cx="202" cy="344" r="5.5" fill="var(--ok)" stroke="var(--surface)" stroke-width="1.5"/>
        <circle cx="442" cy="344" r="5.5" fill="var(--surface)" stroke="var(--risk)" stroke-width="2.2"/>
        <circle id="usr-px" cx="406" cy="333" r="4" fill="var(--accent)" stroke="var(--surface)" stroke-width="1.8"/>
        <text class="ts lk-halo" x="202" y="376" text-anchor="middle">-R=-1 (闭)</text>
        <text class="ts lk-halo" x="322" y="376" text-anchor="middle">0</text>
        <text class="ts lk-halo" x="442" y="376" text-anchor="middle">+R=+1 (开)</text>
        <text class="ve-el lk-halo" id="usr-xtxt" x="406" y="320" text-anchor="middle">x=0.70 收敛</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>级数是否收敛取决于<strong>部分和数列 <i>S<sub>N</sub></i> 是否存在有限极限</strong>；幂级数在 (-<i>R</i>, <i>R</i>) 内绝对收敛，但左右端点必须逐一单独代入判敛。</figcaption>
  <ol class="ve-cap">
    <li>调和级数 <i>p</i> = 1 为正项级数敛散分水岭：<i>p</i> &gt; 1 积分有上界收敛，<i>p</i> &le; 1 发散。</li>
    <li>满足单调趋零的交错级数部分和在极限线上下交替逼近，截断误差严格不超过首被舍弃项 |<i>a</i><sub><i>N</i>+1</sub>|。</li>
    <li>对于 &Sigma; <i>x<sup>n</sup>/n</i>，<i>x</i> = &minus;1 呈交错调和收敛（实心闭端），<i>x</i> = +1 退化为调和级数发散（空心开端）。</li>
  </ol>
</figure>"""
    js = (
        "(function(){" + _JS_SEG_HELPER +
        "var sn=document.getElementById('usr-n'),sp=document.getElementById('usr-p'),sx=document.getElementById('usr-x'),"
        "nv=document.getElementById('usr-nv'),pv=document.getElementById('usr-pv'),xv=document.getElementById('usr-xv'),"
        "bg=document.getElementById('usr-bars'),lm=document.getElementById('usr-lim'),rm=document.getElementById('usr-rem'),"
        "spth=document.getElementById('usr-sn'),pN=document.getElementById('usr-pN'),hl=document.getElementById('usr-halo-c'),"
        "pxd=document.getElementById('usr-px'),xt=document.getElementById('usr-xtxt'),tg=document.getElementById('usr-tag'),"
        "k1=document.getElementById('usr-k1'),k2=document.getElementById('usr-k2'),k3=document.getElementById('usr-k3'),k4=document.getElementById('usr-k4'),"
        "rst=document.getElementById('usr-reset'),ns=bg?bg.namespaceURI:'';"
        "function upd(){var md=_gs('usr-mode','power'),N=sn?+sn.value:10,p=sp?+sp.value/20:1.2,x=sx?+sx.value/20:0.7;"
        "if(nv)nv.textContent=N;if(pv)pv.textContent=p.toFixed(2);if(xv)xv.textContent=x.toFixed(2);"
        "var sums=[],terms=[],acc=0;"
        "for(var k=1;k<=N;k++){var ak=md==='p_series'?1/Math.pow(k,p):(md==='alternating'?Math.pow(-1,k-1)/Math.pow(k,p):Math.pow(x,k)/k);terms.push(ak);acc+=ak;sums.push(acc);}"
        r"""
var power=md==='power',alt=md==='alternating',conv=power?(x>=-1&&x<1):alt||p>1;
sp.disabled=power;sx.disabled=!power;
document.getElementById('usr-interval').style.display=power?'inline':'none';
var limit=power&&conv?-Math.log1p(-x):null;
var remainder=alt?(N%2===0?1:-1)/Math.pow(N+1,p):0;
var values=[0,acc+remainder].concat(terms,sums);
if(limit!==null)values.push(limit);
var maxS=Math.max.apply(null,values),minS=Math.min.apply(null,values);
var span=Math.max(.25,maxS-minS),y0=80+maxS/span*190;
function pxk(k){return 75+(k-1)/24*496;}
function pyS(v){return y0-v/span*190;}
var base=document.getElementById('usr-zero');
base.setAttribute('y1',y0);base.setAttribute('y2',y0);
document.getElementById('usr-index').setAttribute('y',y0+4);
while(bg.firstChild)bg.removeChild(bg.firstChild);
terms.forEach(function(v,i){
  var rc=document.createElementNS(ns,'rect');
  rc.setAttribute('x',pxk(i+1)-7);rc.setAttribute('y',Math.min(y0,pyS(v)));
  rc.setAttribute('width',14);rc.setAttribute('height',Math.abs(v)*190/span);
  rc.setAttribute('fill',v>=0?'var(--info)':'var(--accent)');rc.setAttribute('fill-opacity',.28);
  bg.appendChild(rc);
});
"""
        "var dp=[];for(var j=0;j<sums.length;j++)dp.push((j===0?'M':'L')+pxk(j+1).toFixed(1)+' '+pyS(sums[j]).toFixed(1));"
        "if(spth)spth.setAttribute('d',dp.join(' '));"
        "var lastS=sums[sums.length-1],lastA=terms[terms.length-1];"
        "if(pN){pN.setAttribute('cx',pxk(N).toFixed(1));pN.setAttribute('cy',pyS(lastS).toFixed(1));}"
        "if(hl){hl.setAttribute('cx',pxk(N).toFixed(1));hl.setAttribute('cy',pyS(lastS).toFixed(1));}"
        r"""
lm.style.display=limit===null?'none':'inline';
if(limit!==null){lm.setAttribute('y1',pyS(limit));lm.setAttribute('y2',pyS(limit));}
rm.style.display=alt?'inline':'none';
if(alt){
  rm.setAttribute('x',pxk(N));rm.setAttribute('y',Math.min(pyS(acc),pyS(acc+remainder)));
  rm.setAttribute('width',588-pxk(N));rm.setAttribute('height',Math.abs(remainder)*190/span);
}
var xPos=322+x*120;
pxd.setAttribute('cx',xPos);xt.setAttribute('x',xPos);
xt.textContent='x = '+x.toFixed(2)+(x===-1?(inEnglish?' conditional':' 条件收敛'):conv?(inEnglish?' absolute':' 绝对收敛'):(inEnglish?' divergent':' 发散'));
tg.textContent=alt?(inEnglish?'(−1)ⁿ⁻¹/nᵖ, shaded error bound':'交错项 (−1)ⁿ⁻¹/nᵖ，阴影为余项范围'):
  power?(inEnglish?'Σ xⁿ/n converges on [−1, 1)':'幂级数 Σ xⁿ/n，收敛区间 [−1, 1)'):(inEnglish?'Σ 1/nᵖ converges iff p > 1':'正项级数 Σ 1/nᵖ，收敛当且仅当 p > 1');
k1.textContent=(inEnglish?'Partial sum Sₙ ≈  ':'部分和 Sₙ ≈ ')+Number(lastS.toPrecision(6));
k2.textContent=(inEnglish?'Term aₙ ≈  ':'通项 aₙ ≈ ')+Number(lastA.toPrecision(6));
k3.textContent=alt?(inEnglish?'Error bound ≈  ':'余项上界 ≈ ')+Number(Math.abs(remainder).toPrecision(5)):
  power?(conv?(inEnglish?'Sum ≈  ':'和 ≈ ')+Number(limit.toPrecision(6)):(inEnglish?'Radius 1':'收敛半径 1')):(inEnglish?'Exponent p =  ':'指数 p = ')+p.toFixed(2);
k4.textContent=conv?((alt&&p<=1)||(power&&x===-1)?(inEnglish?'Conditionally convergent':'条件收敛'):(inEnglish?'Absolutely convergent':'绝对收敛')):(inEnglish?'Divergent':'发散');
}
"""
        "_bs('usr-mode',upd);[sn,sp,sx].forEach(function(el){if(el){el.addEventListener('input',upd);el.addEventListener('change',upd);}});"
        f"if(rst)rst.addEventListener('click',function(){{_ss('usr-mode','{mode}');if(sn)sn.value='{n_v}';if(sp)sp.value='{pi}';if(sx)sx.value='{xi}';upd();}});upd();}})();"
    )
    return doc_fn(
        register="instrument",
        title="无穷级数收敛判别与幂级数收敛域实验室",
        subtitle="实时追踪部分和 Sₙ 收敛/发散轨迹、交错余项边界与幂级数端点 [-1, 1) 闭开态",
        body_html=body,
        script_js=_bilingual_script(
            js,
            labels=["First N terms", "Exponent p", "Point x"],
            texts={
                'head title, .kit-head h1': "Series convergence and endpoints",
                '.kit-sub': "Track partial sums Sₙ and the alternating-series error bound. Test both endpoints of [−1, 1).",
                '#usr-mode [data-val="p_series"]': "p-series",
                '#usr-mode [data-val="alternating"]': "Alternating error",
                '#usr-mode [data-val="power"]': "Power series",
                '#usr-reset': "Reset",
                '#usr-k1': "Partial sum",
                '#usr-k2': "Term",
                '#usr-k3': "Radius",
                '#usr-k4': "Convergence",
                'svg title': "Partial sums, error bound and endpoints",
                'desc': "The upper graph plots partial sums. The number line shows which endpoints are included for the power series.",
                '#usr-tag': "|Rₙ| ≤ |aₙ₊₁|",
                'text[x="202"][y="376"]': "−1 included",
                'text[x="442"][y="376"]': "1 excluded",
                '#usr-xtxt': "Converges",
                'figcaption': "A series converges if its partial sums approach a finite limit. This power series converges absolutely for |x| < R. Test −R and R separately.",
                'summary': "Show the reasoning",
                '.ve-cap > li': [
                    "For the p-series the integral test gives convergence for p > 1 and divergence for p ≤ 1. The harmonic series is the boundary case p = 1.",
                    "When the magnitudes of alternating terms decrease to zero, partial sums bracket the limit. The error is at most the magnitude of the first omitted term.",
                    "For Σ xⁿ/n, x = −1 gives the convergent alternating harmonic series and a filled endpoint. At x = 1 the harmonic series diverges, so the endpoint is open.",
                ],
            },
            aria={
                '#usr-mode': "Choose a series",
                '#usr-n': "Change the truncation index N",
                '#usr-p': "Change the exponent p",
                '#usr-x': "Move x to test endpoint convergence",
                '#usr-reset': "Reset the controls",
                'svg.ve-svg': "Partial sums and interval of convergence",
            },
        ),
    )
