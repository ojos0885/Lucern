"""Multivariate calculus fields, surfaces and extrema."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from ..shell import (
    _JS_SEG_HELPER,
    _defs_4layer,
    _defs_4layer_extra,
    _doc,
    _js_str,
    _parse_flag,
    _safe_float,
    _safe_int,
    _safe_str,
    _seg_group,
    _seg_group_extra,
    _slider,
)
from .u_calc_a import _bilingual_script


def _build_ucalc_grad_contour(params: dict[str, Any]) -> str:
    surface = _safe_str(params.get("surface"), "paraboloid")
    if surface not in ("paraboloid", "saddle", "tangent_circle"):
        surface = "paraboloid"
    x0 = _safe_float(params.get("x0"), 0.8, -1.5, 1.5)
    y0 = _safe_float(params.get("y0"), 0.6, -1.5, 1.5)
    alpha = _safe_int(params.get("alpha"), 35, 0, 360)
    unnormalized = _parse_flag(params.get("unnormalized"), False)
    x0_i = int(round(x0 * 10))
    y0_i = int(round(y0 * 10))
    seg_surf = _seg_group(
        "ug-surf",
        "选择二元曲面与等高线族",
        [("paraboloid", "椭圆抛物面"), ("saddle", "双曲马鞍面"), ("tangent_circle", "约束相切圆")],
        surface,
    )
    body = f"""<section class="ctrl-bar">
  <label>曲面函数: {seg_surf}</label>
  <label for="ug-x0">点 <i>x</i><sub>0</sub>: <strong id="ug-xv">{x0:.1f}</strong>
    <input class="lk-slider" id="ug-x0" type="range" min="-15" max="15" value="{x0_i}" aria-label="调整基点横坐标 x0">
  </label>
  <label for="ug-y0">点 <i>y</i><sub>0</sub>: <strong id="ug-yv">{y0:.1f}</strong>
    <input class="lk-slider" id="ug-y0" type="range" min="-15" max="15" value="{y0_i}" aria-label="调整基点纵坐标 y0">
  </label>
  <label for="ug-ang">方向角 &alpha;: <strong id="ug-av">{alpha}°</strong>
    <input class="lk-slider" id="ug-ang" type="range" min="0" max="360" value="{alpha}" aria-label="调整方向角 alpha">
  </label>
  <label for="ug-unnorm">
    <input id="ug-unnorm" type="checkbox"{" checked" if unnormalized else ""} aria-label="切换未单位化向量误区"> 未单位化 2eₗ 误区
  </label>
  <button type="button" id="ug-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <div class="lk-kpi"><span>梯度 ∇f</span><strong id="ug-k-g">(1.60, 2.40)</strong></div>
  <div class="lk-kpi"><span>夹角 φ</span><strong id="ug-k-p">0°</strong></div>
  <div class="lk-kpi"><span>方向导数 Dₑ f</span><strong id="ug-k-d">2.88</strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="等高线梯度正交与方向导数投影图">
      <title>梯度正交等高线与方向导数投影仪</title>
      <desc>旋转方向向量 eₗ 观察方向导数 Dₑ f = |∇f|cosφ 及未单位化向量导致两倍高估的错误</desc>
      {_defs_4layer("ug")}
      <rect x="0" y="0" width="640" height="400" fill="url(#ug-dots)"></rect>
      <line x1="48" y1="200" x2="364" y2="200" stroke="var(--border-bright,#8a8175)" stroke-width="1.4" marker-end="url(#ug-ah-txt)"></line>
      <line x1="206" y1="368" x2="206" y2="32" stroke="var(--border-bright,#8a8175)" stroke-width="1.4" marker-end="url(#ug-ah-txt)"></line>
      <g data-s="1">
        <g id="ug-cont"></g>
        <line id="ug-grad" class="ve-e" x1="206" y1="200" x2="278" y2="132" stroke="var(--accent,#b6572b)" stroke-width="3" marker-end="url(#ug-ah-acc)"></line>
        <text class="ve-el lk-var" id="ug-gtxt" x="48" y="382" fill="var(--accent)">∇f</text>
      </g>
      <g data-s="2">
        <line id="ug-dir" class="ve-e" x1="206" y1="200" x2="262" y2="162" stroke="var(--info,#1e4e79)" stroke-width="2.6" marker-end="url(#ug-ah-info)"></line>
        <circle id="ug-pt" cx="266" cy="144" r="6" fill="var(--text,#1e1b18)" filter="url(#ug-glow)"></circle>
        <text class="ts lk-var" id="ug-dtxt" x="243" y="382" fill="var(--info)">e<tspan dy="0.25em" font-size="0.72em">l</tspan></text>
      </g>
      <g data-s="3">
        <rect x="392" y="54" width="222" height="288" rx="10" fill="var(--surface,#fff)" stroke="var(--border-bright,#8a8175)" stroke-width="1.6"></rect>
        <text class="th" x="503" y="92" text-anchor="middle">方向导数投影条</text>
        <line x1="503" y1="118" x2="503" y2="209" stroke="var(--border-bright,#8a8175)" stroke-width="1.4"></line>
        <rect id="ug-bar" x="503" y="162" width="66" height="32" rx="4" fill="var(--ok,#1e6f43)"></rect>
        <text class="ts lk-var" id="ug-bval" x="503" y="242" text-anchor="middle">D<tspan dy="0.25em" font-size="0.72em">e</tspan><tspan dy="-0.25em"> f = |∇f|cosφ</tspan></text>
        <text class="ve-el" id="ug-warn" x="503" y="302" text-anchor="middle">已单位化: |e<tspan dy="0.25em" font-size="0.72em">l</tspan><tspan dy="-0.25em">| = 1 ✓</tspan></text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>对可微函数，<strong>非零梯度垂直于等高线</strong>并指向增长最快方向。梯度为零时各方向导数都为零，夹角无定义。图中梯度箭头只示方向；方向导数 <i>D<sub>e</sub>f</i> = &nabla;<i>f</i> &middot; <i>e<sub>l</sub></i> <strong>必须先将方向向量单位化</strong>。</figcaption>
  <ol class="ve-cap">
    <li>梯度非零时沿梯度正方向（夹角 &phi; = 0&deg;）方向导数取最大值 |&nabla;<i>f</i>|；沿等高线切向（&phi; = 90&deg;）变化率为 0。</li>
    <li>梯度非零时沿反方向（&phi; = 180&deg;）取最小方向导数 &minus;|&nabla;<i>f</i>|，即最速下降方向。</li>
    <li>常见错解：直接用非单位向量 <i>v</i> = 2<i>e<sub>l</sub></i> 点乘 &nabla;<i>f</i> 得到沿该单位方向变化率的两倍。</li>
  </ol>
</figure>
<div class="readout">
  <span class="pill" id="ug-grad-r">梯度 ∇f = (1.60, 2.40)</span>
  <span class="pill" id="ug-phi">夹角 φ = 0°</span>
  <span class="pill" id="ug-df">方向导数 Dₑ f = 2.88</span>
  <span class="pill" id="ug-dev">单位化校验: |eₗ| = 1</span>
</div>"""
    js = (
        "(function(){var ss=document.getElementById('ug-surf'),sx=document.getElementById('ug-x0'),sy=document.getElementById('ug-y0'),"
        "sa=document.getElementById('ug-ang'),su=document.getElementById('ug-unnorm'),xv=document.getElementById('ug-xv'),"
        "yv=document.getElementById('ug-yv'),av=document.getElementById('ug-av'),ct=document.getElementById('ug-cont'),"
        "kg=document.getElementById('ug-k-g'),kp=document.getElementById('ug-k-p'),kd=document.getElementById('ug-k-d'),"
        "gr=document.getElementById('ug-grad'),gt=document.getElementById('ug-gtxt'),dr=document.getElementById('ug-dir'),"
        "dt=document.getElementById('ug-dtxt'),pt=document.getElementById('ug-pt'),bar=document.getElementById('ug-bar'),"
        "bv=document.getElementById('ug-bval'),wr=document.getElementById('ug-warn'),o1=document.getElementById('ug-grad-r'),"
        "o2=document.getElementById('ug-phi'),o3=document.getElementById('ug-df'),o4=document.getElementById('ug-dev'),"
        "btn=document.getElementById('ug-reset'),sf=" + _js_str(surface) + ";"
        "function sync(){if(!ss)return;ss.querySelectorAll('button').forEach(function(b){b.setAttribute('aria-pressed',b.getAttribute('data-val')===sf?'true':'false');});}"
        "var NS=(document.querySelector('svg')||{}).namespaceURI||'';function mk(t,a){var e=document.createElementNS(NS,t);for(var k in a)e.setAttribute(k,String(a[k]));return e;}"
        "var ox=206,oy=200,sc=53;"
        "function upd(){var x0=sx?(+sx.value)/10:0.8,y0=sy?(+sy.value)/10:0.6,"
        "ang=sa?(+sa.value):35,un=su?su.checked:false;"
        "if(xv)xv.textContent=x0.toFixed(1);if(yv)yv.textContent=y0.toFixed(1);if(av)av.textContent=ang+'°';"
        "while(ct&&ct.firstChild)ct.removeChild(ct.firstChild);"
        "if(ct){if(sf==='paraboloid'){[0.6,1.4,2.6].forEach(function(lv){ct.appendChild(mk('ellipse',{cx:ox,cy:oy,rx:(Math.sqrt(lv)*sc).toFixed(1),ry:(Math.sqrt(lv/2)*sc).toFixed(1),fill:'none',stroke:'var(--border-bright,#8a8175)','stroke-width':'1.4'}));});}"
        "else if(sf==='saddle'){[-0.6,0.6].forEach(function(lv){for(var s=-1;s<=1;s+=2){var p1=[];for(var i=-10;i<=10;i++){var u=i*0.14,a=Math.sqrt(Math.abs(lv)+u*u);"
        "if(lv>0){p1.push((i===-10?'M':'L')+(ox+s*a*sc).toFixed(1)+' '+(oy-u*sc).toFixed(1));}else{p1.push((i===-10?'M':'L')+(ox+u*sc).toFixed(1)+' '+(oy-s*a*sc).toFixed(1));}}"
        "ct.appendChild(mk('path',{d:p1.join(' '),fill:'none',stroke:'var(--border-bright,#8a8175)','stroke-width':'1.4'}));}});"
        "ct.appendChild(mk('line',{x1:ox-114,y1:oy-114,x2:ox+114,y2:oy+114,stroke:'var(--border-bright,#8a8175)','stroke-dasharray':'4 3'}));"
        "ct.appendChild(mk('line',{x1:ox-114,y1:oy+114,x2:ox+114,y2:oy-114,stroke:'var(--border-bright,#8a8175)','stroke-dasharray':'4 3'}));}"
        "else{ct.appendChild(mk('circle',{cx:ox,cy:oy,r:(1.1*sc).toFixed(1),fill:'none',stroke:'var(--info,#1e4e79)','stroke-width':'2'}));"
        r"""
  [-Math.SQRT2*1.1,0,Math.SQRT2*1.1].forEach(function(c){
    var x1=Math.max(-2.4,c-2.4),x2=Math.min(2.4,c+2.4);
    ct.appendChild(mk('line',{x1:ox+x1*sc,y1:oy-(c-x1)*sc,x2:ox+x2*sc,y2:oy-(c-x2)*sc,
      stroke:'var(--border-bright,#8a8175)','stroke-dasharray':'4 3'}));
  });
}}
"""
        "var gx=0,gy=0;if(sf==='paraboloid'){gx=2*x0;gy=4*y0;}else if(sf==='saddle'){gx=2*x0;gy=-2*y0;}else{gx=1;gy=1;}"
        "var p0x=ox+x0*sc,p0y=oy-y0*sc,gNorm=Math.hypot(gx,gy);"
        "var gLen=gNorm>1e-5?64:0,gux=gNorm>1e-5?gx/gNorm:0,guy=gNorm>1e-5?gy/gNorm:0;"
        "var gEndX=p0x+gux*gLen,gEndY=p0y-guy*gLen;"
        "if(pt){pt.setAttribute('cx',p0x.toFixed(1));pt.setAttribute('cy',p0y.toFixed(1));}"
        "if(gr){gr.setAttribute('x1',p0x.toFixed(1));gr.setAttribute('y1',p0y.toFixed(1));gr.setAttribute('x2',gEndX.toFixed(1));gr.setAttribute('y2',gEndY.toFixed(1));}"
        "gr.style.display=gNorm?'inline':'none';gt.textContent=gNorm?(inEnglish?'Gradient ∇f':'梯度方向 ∇f'):(inEnglish?'Zero gradient':'梯度为零');"
        "var rad=ang*Math.PI/180,ux=Math.cos(rad),uy=Math.sin(rad),mult=un?2:1,dLen=26*mult;"
        "var dEndX=p0x+ux*dLen,dEndY=p0y-uy*dLen;"
        "if(dr){dr.setAttribute('x1',p0x.toFixed(1));dr.setAttribute('y1',p0y.toFixed(1));dr.setAttribute('x2',dEndX.toFixed(1));dr.setAttribute('y2',dEndY.toFixed(1));"
        "dr.setAttribute('stroke',un?'var(--risk,#b83227)':'var(--info,#1e4e79)');}"
        "dt.textContent=un?(inEnglish?'Error 2e':'误用 2e'):(inEnglish?'Unit e':'单位向量 e');dt.setAttribute('fill',un?'var(--risk)':'var(--info)');"
        "var dfTrue=gx*ux+gy*uy,dfShow=dfTrue*mult,cosP=gNorm>1e-5?Math.max(-1,Math.min(1,dfTrue/gNorm)):1;"
        "var phi=gNorm?Math.round(Math.acos(cosP)*180/Math.PI)+'°':(inEnglish?'No value':'无定义');"
        "if(bar){var bw=Math.min(96,Math.abs(dfShow)*7);bar.setAttribute('x',(dfShow>=0?503:503-bw).toFixed(1));"
        "bar.setAttribute('width',bw.toFixed(1));bar.setAttribute('fill',un?'var(--risk,#b83227)':(dfTrue>=0?'var(--ok,#1e6f43)':'var(--warn,#9a5700)'));}"
        "if(bv)bv.textContent=(un?(inEnglish?'Error  ':'错值 '):'Dₑ f = ')+dfShow.toFixed(2);"
        "if(wr){wr.textContent=un?(inEnglish?'Twice the rate':'未单位化，结果乘二'):(inEnglish?'Unit |e| = 1 ✓':'已单位化: |e| = 1 ✓');wr.setAttribute('fill',un?'var(--risk,#b83227)':'var(--ok,#1e6f43)');}"
        "if(kg)kg.textContent='('+gx.toFixed(2)+', '+gy.toFixed(2)+')';if(kp)kp.textContent=phi;if(kd)kd.textContent=dfTrue.toFixed(2);"
        "if(o1)o1.textContent=(inEnglish?'Gradient ∇f = (':'梯度 ∇f = (')+gx.toFixed(2)+', '+gy.toFixed(2)+')';if(o2)o2.textContent=(inEnglish?'Angle φ =  ':'夹角 φ = ')+phi;"
        "if(o3)o3.textContent=(inEnglish?'Directional derivative =  ':'方向导数 = ')+dfTrue.toFixed(2)+(un?(inEnglish?' (using 2e gives  ':' (未单位化误算 ')+dfShow.toFixed(2)+')':'');"
        "o4.textContent=(sf==='paraboloid'?'f = x² + 2y²':sf==='saddle'?'f = x² − y²':(inEnglish?'f = x + y on a circle of radius 1.1':'f = x + y，约束圆半径 1.1'))+(inEnglish?', maximum rate =  ':'，最大方向导数 = ')+gNorm.toFixed(3);}"
        "if(ss)ss.addEventListener('click',function(e){var b=e.target.closest('button');if(!b)return;sf=b.getAttribute('data-val')||'paraboloid';sync();upd();});"
        "[sx,sy,sa,su].forEach(function(el){if(el){el.addEventListener('input',upd);el.addEventListener('change',upd);}});"
        "if(btn)btn.addEventListener('click',function(){sf="
        + _js_str(surface)
        + ";if(sx)sx.value='"
        + str(x0_i)
        + "';if(sy)sy.value='"
        + str(y0_i)
        + "';if(sa)sa.value='"
        + str(alpha)
        + "';if(su)su.checked="
        + ("true" if unnormalized else "false")
        + ";sync();upd();});sync();upd();})();"
    )
    return _doc(
        register="instrument",
        title="等高线梯度正交与方向导数投影仪",
        subtitle="旋转单位方向角 α 观察方向导数 Dₑ f = |∇f|cosφ 及未单位化倍增错误",
        body_html=body,
        script_js=_bilingual_script(
            js,
            labels=["Surface", "Point x", "Point y", "Angle α", "Try the error of using 2e"],
            texts={
                "head title, .kit-head h1": "Gradients and directional derivatives",
                ".kit-sub": "Rotate a unit vector to see how Dₑ f = |∇f|cos φ changes. Try a vector twice as long to check the effect of normalization.",
                '#ug-surf [data-val="paraboloid"]': "Elliptic paraboloid",
                '#ug-surf [data-val="saddle"]': "Saddle",
                '#ug-surf [data-val="tangent_circle"]': "Circle constraint",
                "#ug-reset": "Reset",
                ".lk-kpi > span": [
                    "Gradient ∇f",
                    "Angle φ",
                    "Derivative Dₑ f",
                ],
                "svg title": "Projecting the gradient onto a unit vector",
                "desc": "Rotate e to see Dₑ f = |∇f|cos φ. Using 2e doubles the dot product.",
                'text[x="503"][y="92"]': "Projection",
                "#ug-warn": "Unit vector ✓",
                "figcaption": "For a differentiable function, a nonzero gradient is normal to its level curve and points uphill most steeply. If ∇f = 0, every directional derivative is zero and there is no angle φ. The arrow shows direction only. Use a unit e in Dₑ f = ∇f · e.",
                "summary": "Show the reasoning",
                ".ve-cap > li": [
                    "For a nonzero gradient, φ = 0° gives the maximum |∇f|. The tangent direction at 90° gives zero.",
                    "When ∇f ≠ 0 the opposite direction, φ = 180°, gives the minimum −|∇f| and hence the steepest descent.",
                    "Using 2e directly gives twice the rate of change per unit distance.",
                ],
                "#ug-grad-r": "Gradient",
                "#ug-phi": "Angle",
                "#ug-df": "Directional derivative",
                "#ug-dev": "Normalization",
            },
            aria={
                "#ug-surf": "Select a surface and its level curves",
                "#ug-x0": "Change x₀",
                "#ug-y0": "Change y₀",
                "#ug-ang": "Change the direction angle α",
                "#ug-unnorm": "Compare the result without normalization",
                "#ug-reset": "Reset the controls",
                "svg.ve-svg": "Level curves, gradient and directional derivative",
            },
        ),
    )


def _build_ucalc_green_gauss_hole(params: dict[str, Any]) -> str:
    scene = _safe_str(params.get("scene"), "origin_hole")
    if scene not in ("simply_conn", "gap_close", "origin_hole", "gauss_cap"):
        scene = "origin_hole"
    eps = _safe_float(params.get("eps"), 0.35, 0.15, 0.80)
    show_cuts = _parse_flag(params.get("show_cuts"), True)
    eps_i = int(round(eps * 100))
    seg_scene = _seg_group(
        "uh-scene",
        "选择格林与高斯公式拓扑场景",
        [
            ("simply_conn", "单连通封闭"),
            ("gap_close", "缺口补线"),
            ("origin_hole", "奇点挖洞"),
            ("gauss_cap", "开口碗补盖"),
        ],
        scene,
    )
    body = f"""<section class="ctrl-bar">
  <label>拓扑场景: {seg_scene}</label>
  <label for="uh-eps">内洞半径 &epsilon;: <strong id="uh-ev">{eps:.2f}</strong>
    <input class="lk-slider" id="uh-eps" type="range" min="15" max="80" value="{eps_i}" aria-label="调整内洞半径 epsilon">
  </label>
  <label for="uh-cuts">
    <input id="uh-cuts" type="checkbox"{" checked" if show_cuts else ""} aria-label="切换显示正反割线抵消"> 显示正反割线抵消
  </label>
  <button type="button" id="uh-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <div class="lk-kpi"><span>外圈定向</span><strong id="uh-k-o">逆时针 CCW</strong></div>
  <div class="lk-kpi"><span>内洞 / 补边界</span><strong id="uh-k-i">顺时针 C_ε⁻</strong></div>
  <div class="lk-kpi"><span>目标环量 / 通量</span><strong id="uh-k-t">2π (≈6.28)</strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="格林与高斯公式挖洞补线定向抵消图">
      <title>格林/高斯公式挖洞、补线与定向抵消图</title>
      <desc>展示外圈逆时针、内洞顺时针使区域保持在左侧，以及正反割线抵消后环量恒等于 2π</desc>
      {_defs_4layer("uh")}
      <rect x="0" y="0" width="640" height="400" fill="url(#uh-dots)"></rect>
      <g data-s="1">
        <path id="uh-outer" fill="url(#uh-g-acc)" stroke="var(--text,#1e1b18)" stroke-width="2.6" d="M94 200 A120 120 0 1 0 334 200 A120 120 0 1 0 94 200 Z"></path>
        <path id="uh-arrow-o" class="ve-e" d="M234 81.68 A120 120 0 0 0 194 81.68" stroke="var(--text,#1e1b18)" stroke-width="2.4" marker-end="url(#uh-ah-txt)"></path>
        <text class="ve-el lk-halo" id="uh-stxt" x="214" y="356" text-anchor="middle">奇点 (0,0) (内洞)</text>
      </g>
      <g data-s="2">
        <circle id="uh-hole" cx="214" cy="200" r="42" fill="var(--surface,#fff)" stroke="var(--info,#1e4e79)" stroke-width="2.6"></circle>
        <path id="uh-arrow-i" class="ve-e" d="M190.28 165.34 A42 42 0 0 1 237.72 165.34" stroke="var(--info,#1e4e79)" stroke-width="2.4" marker-end="url(#uh-ah-info)"></path>
        <circle id="uh-sing" cx="214" cy="200" r="7" fill="var(--risk,#b83227)" filter="url(#uh-glow)"></circle>
        <line id="uh-cut1" x1="256" y1="196" x2="334" y2="196" stroke="var(--ok,#1e6f43)" stroke-width="2.4" marker-end="url(#uh-ah-txt)"></line>
        <line id="uh-cut2" x1="334" y1="204" x2="256" y2="204" stroke="var(--ok,#1e6f43)" stroke-dasharray="5 3" stroke-width="2.4" marker-end="url(#uh-ah-txt)"></line>
        <line id="uh-cap" x1="84" y1="118" x2="344" y2="118" stroke="var(--accent,#b6572b)" stroke-width="3" style="display:none"></line>
        <text class="ts lk-halo" id="uh-cuttxt" x="214" y="54" text-anchor="middle">正反割线抵消</text>
      </g>
      <g data-s="3">
        <rect x="386" y="54" width="228" height="288" rx="10" fill="var(--surface,#fff)" stroke="var(--border-bright,#8a8175)" stroke-width="1.6"></rect>
        <text class="th lk-halo" x="500" y="96" text-anchor="middle">边界定理守恒式</text>
        <text class="ts lk-halo" id="uh-eq1" x="500" y="152" text-anchor="middle">外圈环量 + 内圈环量</text>
        <text class="ve-el lk-halo" id="uh-eq2" x="500" y="212" text-anchor="middle">2π + (−2π) = 0</text>
        <text class="ts lk-halo" id="uh-eq3" x="500" y="274" text-anchor="middle">与外圈形状及 ε 无关!</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>应用格林或高斯公式前提是<strong>边界分片光滑、封闭并取正向，场在区域及边界的邻域连续可微</strong>：遇到奇点挖洞反向取界，遇到缺口先补线/补盖后再减去补出部分的积分。</figcaption>
  <ol class="ve-cap">
    <li>正向边界判定口诀：“沿线行走，区域恒在左手边”，故复连通域外圈逆时针而内洞顺时针。</li>
    <li>切开连通域的一对正反割线积分大小相等、符号相反，相加严格抵消为 0。</li>
    <li>场 F = (−y, x)/(x² + y²) 仅在原点以外有定义。它在环域上旋度为零，外圈逆时针环量为 2π，内圈顺时针环量为 −2π。</li>
  </ol>
</figure>
<div class="readout">
  <span class="pill" id="uh-outer-r">外边界定向: 逆时针 (CCW)</span>
  <span class="pill" id="uh-inner-r">内洞定向: 顺时针 C_ε⁻</span>
  <span class="pill" id="uh-int">区域内 ∬(Qx-Py) = 0</span>
  <span class="pill" id="uh-total">外圈环量 = 2π (≈6.28)</span>
</div>"""
    js = (
        "(function(){var ss=document.getElementById('uh-scene'),se=document.getElementById('uh-eps'),sc=document.getElementById('uh-cuts'),"
        "ev=document.getElementById('uh-ev'),ot=document.getElementById('uh-outer'),sg=document.getElementById('uh-sing'),"
        "st=document.getElementById('uh-stxt'),hl=document.getElementById('uh-hole'),ai=document.getElementById('uh-arrow-i'),"
        "c1=document.getElementById('uh-cut1'),c2=document.getElementById('uh-cut2'),ct=document.getElementById('uh-cuttxt'),"
        "ko=document.getElementById('uh-k-o'),ki=document.getElementById('uh-k-i'),kt=document.getElementById('uh-k-t'),"
        "cp=document.getElementById('uh-cap'),e1=document.getElementById('uh-eq1'),e2=document.getElementById('uh-eq2'),"
        "e3=document.getElementById('uh-eq3'),o1=document.getElementById('uh-outer-r'),o2=document.getElementById('uh-inner-r'),"
        "o3=document.getElementById('uh-int'),o4=document.getElementById('uh-total'),btn=document.getElementById('uh-reset'),scv="
        + _js_str(scene)
        + ";"
        "function sync(){if(!ss)return;ss.querySelectorAll('button').forEach(function(b){b.setAttribute('aria-pressed',b.getAttribute('data-val')===scv?'true':'false');});}"
        "function upd(){var eps=se?(+se.value)/100:0.35,cuts=sc?sc.checked:true;"
        r"""
var hole=scv==='origin_hole',cap=scv==='gauss_cap',gap=scv==='gap_close';
var ao=document.getElementById('uh-arrow-o'),r=120*eps;
se.disabled=sc.disabled=!hole;
ev.textContent=eps.toFixed(2);
function show(node,on){node.style.display=on?'inline':'none';}
[hl,ai,sg,st].forEach(function(el){show(el,hole);});
[ct,c1,c2].forEach(function(el){show(el,hole&&cuts);});
show(cp,gap||cap);
hl.setAttribute('r',r);
var x=r*Math.sin(.65),y=200-r*Math.cos(.65);
ai.setAttribute('d','M'+(214-x)+' '+y+' A'+r+' '+r+' 0 0 1 '+(214+x)+' '+y);
var from=214+Math.sqrt(r*r-16),to=214+Math.sqrt(120*120-16);
c1.setAttribute('x1',from);c1.setAttribute('x2',to);c2.setAttribute('x1',to);c2.setAttribute('x2',from);
var arc='M84 118 A130 130 0 0 0 344 118';
ot.setAttribute('d',gap||cap?arc:'M94 200 A120 120 0 1 0 334 200 A120 120 0 1 0 94 200 Z');
ot.setAttribute('fill',gap?'none':'url(#uh-g-acc)');
ao.setAttribute('d',gap?'M188 245.37 A130 130 0 0 0 240 245.37':cap?'M214 118 L214 64':'M234 81.68 A120 120 0 0 0 194 81.68');
cp.setAttribute('x1',344);cp.setAttribute('x2',84);
cp.setAttribute('marker-end',gap?'url(#uh-ah-txt)':'none');
var status;
if(hole){
 status=[(inEnglish?'Outer CCW':'外圈逆时针'),(inEnglish?'Inner CW':'内圈顺时针'),'2π',(inEnglish?'Outer + inner':'外圈环量 + 内圈环量'),'2π + (−2π) = 0','ε = '+eps.toFixed(2)+(inEnglish?', outer fixed':'，外圈不变'),
   (inEnglish?'Unit circle CCW':'外圈逆时针，单位圆'),(inEnglish?'Radius ε, clockwise':'内圈顺时针，半径 ε'),(inEnglish?'Curl 0 on the annulus':'环域内旋度为 0'),(inEnglish?'Outer circulation 2π, total 0':'外圈环量为 2π，总环量为 0')];
}else if(gap){
 status=[(inEnglish?'Lower arc →':'沿下半圆向右'),(inEnglish?'Diameter ←':'沿直径向左'),'π',(inEnglish?'Lower semicircle':'单位下半圆，补直径'),(inEnglish?'Closed integral π':'闭路环量为 π'),(inEnglish?'Subtract 0':'减去直径上的 0'),
   (inEnglish?'Field F = (−y, x)':'场 F = (−y, x)'),(inEnglish?'On the diameter y = dy = 0':'直径上 y = dy = 0'),(inEnglish?'Curl 2, area π/2':'旋度为 2，面积为 π/2'),(inEnglish?'Circulation on the lower arc π':'下半圆弧环量为 π')];
}else if(cap){
 status=[(inEnglish?'Outward':'半球向外'),(inEnglish?'Cap up':'圆盖向上'),'2π',(inEnglish?'Lower hemisphere':'单位下半球的轴截面'),(inEnglish?'Total flux 2π':'总通量为 2π'),(inEnglish?'Cap flux 0':'减去顶盖通量 0'),
   (inEnglish?'Field F = (x, y, z)':'向量场 F = (x, y, z)'),(inEnglish?'Cap z = 0, normal up':'顶盖 z = 0，外法向向上'),(inEnglish?'Divergence 3, volume 2π/3':'散度为 3，体积为 2π/3'),(inEnglish?'Outward flux through the bowl 2π':'碗面向外通量为 2π')];
}else{
 status=[(inEnglish?'CCW':'逆时针'),(inEnglish?'No hole':'无内圈'),'2π',(inEnglish?'Unit disk':'单位圆盘'),(inEnglish?'Curl 2':'旋度为 2'),(inEnglish?'Circulation = 2 × area':'环量 = 2 × 面积'),
   (inEnglish?'Field F = (−y, x)':'场 F = (−y, x)'),(inEnglish?'Unit circle CCW':'单位圆逆时针'),(inEnglish?'Disk area π':'圆盘面积为 π'),(inEnglish?'Closed circulation 2π':'闭路环量为 2π')];
}
[ko,ki,kt,e1,e2,e3,o1,o2,o3,o4].forEach(function(el,i){el.textContent=status[i];});
}
"""
        "if(ss)ss.addEventListener('click',function(e){var b=e.target.closest('button');if(!b)return;scv=b.getAttribute('data-val')||'origin_hole';sync();upd();});"
        "[se,sc].forEach(function(el){if(el){el.addEventListener('input',upd);el.addEventListener('change',upd);}});"
        "if(btn)btn.addEventListener('click',function(){scv="
        + _js_str(scene)
        + ";if(se)se.value='"
        + str(eps_i)
        + "';if(sc)sc.checked="
        + ("true" if show_cuts else "false")
        + ";sync();upd();});sync();upd();})();"
    )
    return _doc(
        register="blueprint",
        title="格林与高斯公式挖洞/补线定向抵消图",
        subtitle="切换单连通、缺口补线、奇点挖洞与开口碗补盖，锁定定向与减补原则",
        body_html=body,
        script_js=_bilingual_script(
            js,
            labels=["Region", "Hole radius ε", "Show the two sides of the cut"],
            texts={
                "head title, .kit-head h1": "Green’s theorem and the divergence theorem",
                ".kit-sub": "Compare a disk, an open arc, an annulus and an open bowl. Track each orientation and subtract any added boundary.",
                '#uh-scene [data-val="simply_conn"]': "Disk",
                '#uh-scene [data-val="gap_close"]': "Close the gap",
                '#uh-scene [data-val="origin_hole"]': "Exclude a pole",
                '#uh-scene [data-val="gauss_cap"]': "Cap the bowl",
                "#uh-reset": "Reset",
                ".lk-kpi > span": [
                    "Outer direction",
                    "Hole or closure",
                    "Circulation or flux",
                ],
                "#uh-k-o": "CCW",
                "#uh-k-i": "CW C_ε⁻",
                "svg title": "Cuts, holes and closing surfaces",
                "desc": "Keep the region on your left. The outer curve runs counterclockwise and the inner curve clockwise. The cut cancels and the outer circulation is 2π.",
                "#uh-stxt": "Pole (0,0)",
                "#uh-cuttxt": "Cuts cancel",
                'text[x="500"][y="96"]': "Boundary identity",
                "#uh-eq1": "Outer + inner",
                "#uh-eq3": "Independent of ε",
                "figcaption": "Use a positively oriented piecewise smooth closed boundary and a field continuously differentiable on a neighborhood of the closed region. Excise a singularity and reverse the inner orientation. Subtract the contribution of any segment or cap added to close the boundary.",
                "summary": "Show the reasoning",
                ".ve-cap > li": [
                    "In the plane the positive direction keeps the region on the left. Go counterclockwise outside and clockwise around a hole.",
                    "The two sides of the cut cover the same curve in opposite directions. Their integrals sum to zero.",
                    "F = (−y, x)/(x²+y²) has no value at the origin. On the annulus its curl vanishes. The outer circulation is 2π and the clockwise inner circulation is −2π.",
                ],
                "#uh-outer-r": "Outer curve CCW",
                "#uh-inner-r": "Inner curve CW",
                "#uh-int": "Curl integral",
                "#uh-total": "Outer circulation",
            },
            aria={
                "#uh-scene": "Choose a boundary for the integral",
                "#uh-eps": "Adjust the hole radius ε",
                "#uh-cuts": "Show cancellation along the cut",
                "#uh-reset": "Reset the controls",
                "svg.ve-svg": "Oriented boundaries for Green’s theorem and the divergence theorem",
            },
        ),
    )


def _build_ucalc_space_surface_quadric(
    params: dict[str, Any],
    *,
    doc_fn: Callable[..., str] = _doc,
) -> str:
    surf = str(params.get("surface", "saddle")).strip()
    if surf not in ("ellipsoid", "hyper1", "hyper2", "saddle"):
        surf = "saddle"
    alpha_v = _safe_int(params.get("alpha"), 35, 10, 80)
    beta_v = _safe_int(params.get("beta"), 28, 10, 60)
    z0_v = _safe_float(params.get("z0"), 0.4, -1.2, 1.2)
    z0_i = int(round(z0_v * 100))
    body = f"""<section class="ctrl-bar">
  {_seg_group_extra("usq-surf", "选择二次曲面类型", [("ellipsoid", "椭球面"), ("hyper1", "单叶双曲面"), ("hyper2", "双叶双曲面"), ("saddle", "双曲抛物面")], surf)}
  {_slider("usq-alpha", "方位角 &alpha;", "usq-av", f"{alpha_v}°", 10, 80, alpha_v, "旋转方位角 alpha")}
  {_slider("usq-beta", "俯仰角 &beta;", "usq-bv", f"{beta_v}°", 10, 60, beta_v, "调整俯仰角 beta")}
  {_slider("usq-z0", "截平面 <i>z</i><sub>0</sub>", "usq-zv", f"{z0_v:.2f}", -120, 120, z0_i, "上下移动水平截平面 z0")}
  <button type="button" id="usq-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="readout lk-kpi-bar">
  <span class="pill lk-kpi" id="usq-k1">曲面: 双曲抛物面(马鞍)</span>
  <span class="pill lk-kpi" id="usq-k2">水平截平面 z = 0.40</span>
  <span class="pill lk-kpi" id="usq-k3">截痕曲线: 双曲线(两支)</span>
  <span class="pill lk-kpi" id="usq-k4">特征点: 鞍点 (0,0,0)</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 600 450" role="img" aria-label="三维二次曲面线框与水平截平面截痕图">
      <title>二次曲面 3D 线框投影与水平截平面圆锥曲线截痕</title>
      <desc>动态旋转观测椭球面、单双叶双曲面及马鞍面在不同高度截平面下的椭圆或双曲线截痕</desc>
      {_defs_4layer_extra("usq", 600, 450, '<clipPath id="usq-plot-clip"><rect x="20" y="20" width="560" height="410"/></clipPath>')}
      <g data-s="1">
        <line id="usq-ax-x" x1="300" y1="235" x2="180" y2="310" stroke="var(--border-bright)" stroke-width="1.3" marker-end="url(#usq-ah-t)"/>
        <line id="usq-ax-y" x1="300" y1="235" x2="450" y2="270" stroke="var(--border-bright)" stroke-width="1.3" marker-end="url(#usq-ah-t)"/>
        <line id="usq-ax-z" x1="300" y1="360" x2="300" y2="42" stroke="var(--border-bright)" stroke-width="1.3" marker-end="url(#usq-ah-t)"/>
        <text class="ve-axis-t ts" fill="var(--text-2)" id="usq-lx" x="165" y="322">x</text>
        <text class="ve-axis-t ts" fill="var(--text-2)" id="usq-ly" x="462" y="276">y</text>
        <text class="ve-axis-t ts" fill="var(--text-2)" x="314" y="48">z</text>
      </g>
      <g data-s="2">
        <g clip-path="url(#usq-plot-clip)">
          <g id="usq-wire"></g>
          <polygon id="usq-plane" points="140,220 300,170 460,220 300,270" fill="url(#usq-wash-i)" stroke="var(--info)" stroke-width="1.3" stroke-dasharray="5 3"/>
        </g>
      </g>
      <g data-s="3">
        <g clip-path="url(#usq-plot-clip)">
          <g id="usq-cut"></g>
          <circle id="usq-halo-c" cx="300" cy="235" r="16" fill="url(#usq-halo)"/>
          <circle id="usq-feat" cx="300" cy="235" r="4.5" fill="var(--accent)" stroke="var(--surface)" stroke-width="1.6"/>
          <circle id="usq-halo-c2" cx="300" cy="267.6" r="16" fill="url(#usq-halo)" style="display:none"/>
          <circle id="usq-feat2" cx="300" cy="267.6" r="4.5" fill="var(--accent)" stroke="var(--surface)" stroke-width="1.6" style="display:none"/>
        </g>
        <text class="th lk-halo" id="usq-tag" x="467" y="36" text-anchor="middle">截痕: 双曲线交线</text>
        <text class="ts lk-halo" id="usq-sub" x="483" y="62" text-anchor="middle">z = 0.40 截平面</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>用水平截平面 <i>z</i> = <i>z</i><sub>0</sub> 切截空间二次曲面，所得<strong>截痕曲线</strong>精确揭示标准方程符号与顶点/鞍点特征。</figcaption>
  <ol class="ve-cap">
    <li>椭球面仅在 |<i>z</i><sub>0</sub>| &lt; <i>c</i> 时切出椭圆，等号处为一个点；单叶双曲面在任意高度 <i>z</i><sub>0</sub> 均保持连通椭圆环。</li>
    <li>双叶双曲面当 |<i>z</i><sub>0</sub>| &lt; <i>c</i> 时出现“无实交线”空档，等号时为相切的一个点，更高或更低的截平面只切到一叶。</li>
    <li>双曲抛物面（马鞍面）随 <i>z</i><sub>0</sub> 由正变负，双曲线开口方向绕原点旋转 90&deg;，<i>z</i><sub>0</sub> = 0 退化为交叉直线。</li>
  </ol>
</figure>"""
    js = (
        "(function(){"
        + _JS_SEG_HELPER
        + "var sa=document.getElementById('usq-alpha'),sb=document.getElementById('usq-beta'),sz=document.getElementById('usq-z0'),"
        "av=document.getElementById('usq-av'),bv=document.getElementById('usq-bv'),zv=document.getElementById('usq-zv'),"
        "wg=document.getElementById('usq-wire'),cg=document.getElementById('usq-cut'),pl=document.getElementById('usq-plane'),"
        "ft=document.getElementById('usq-feat'),hl=document.getElementById('usq-halo-c'),ft2=document.getElementById('usq-feat2'),hl2=document.getElementById('usq-halo-c2'),ax=document.getElementById('usq-ax-x'),ay=document.getElementById('usq-ax-y'),"
        "lx=document.getElementById('usq-lx'),ly=document.getElementById('usq-ly'),tg=document.getElementById('usq-tag'),sb2=document.getElementById('usq-sub'),"
        "k1=document.getElementById('usq-k1'),k2=document.getElementById('usq-k2'),k3=document.getElementById('usq-k3'),k4=document.getElementById('usq-k4'),"
        "rst=document.getElementById('usq-reset'),ns=wg?wg.namespaceURI:'';"
        "function upd(){var sf=_gs('usq-surf','saddle'),al=(sa?+sa.value:35)*Math.PI/180,be=(sb?+sb.value:28)*Math.PI/180,z0=sz?+sz.value/100:0.4;"
        "if(av)av.textContent=Math.round(al*180/Math.PI)+'°';if(bv)bv.textContent=Math.round(be*180/Math.PI)+'°';if(zv)zv.textContent=z0.toFixed(2);"
        "var ca=Math.cos(al),sa0=Math.sin(al),cb=Math.cos(be),sb0=Math.sin(be);"
        "var pr=function(x,y,z){var xr=x*ca-y*sa0,yr=x*sa0+y*ca,sx=300+xr*71,sy=235-(z*cb-yr*sb0)*71;return[sx,sy];};"
        "var xEnd=pr(2.45,0,0),yEnd=pr(0,2.45,0);"
        "if(ax){ax.setAttribute('x2',xEnd[0].toFixed(1));ax.setAttribute('y2',xEnd[1].toFixed(1));}"
        "if(ay){ay.setAttribute('x2',yEnd[0].toFixed(1));ay.setAttribute('y2',yEnd[1].toFixed(1));}"
        "var xlPt=pr(2.62,0,0),ylPt=pr(0,2.62,0);"
        "if(lx){lx.setAttribute('x',Math.max(24,Math.min(576,xlPt[0])).toFixed(1));lx.setAttribute('y',Math.max(24,Math.min(434,xlPt[1]+4)).toFixed(1));}"
        "if(ly){ly.setAttribute('x',Math.max(24,Math.min(576,ylPt[0])).toFixed(1));ly.setAttribute('y',Math.max(24,Math.min(434,ylPt[1]+4)).toFixed(1));}"
        "var addP=function(par,d,col,w,dash){var p=document.createElementNS(ns,'path');p.setAttribute('d',d);p.setAttribute('fill','none');p.setAttribute('stroke',col);p.setAttribute('stroke-width',w);if(dash)p.setAttribute('stroke-dasharray',dash);par.appendChild(p);};"
        "if(wg){while(wg.firstChild)wg.removeChild(wg.firstChild);"
        "if(sf==='ellipsoid'){for(var i=-2;i<=2;i++){var zz=i*0.42,r=Math.sqrt(1-zz*zz/(1.15*1.15))*1.25,pts=[];for(var j=0;j<=36;j++){var t=j*2*Math.PI/36,q=pr(r*Math.cos(t),r*0.8*Math.sin(t),zz);pts.push((j===0?'M':'L')+q[0].toFixed(1)+' '+q[1].toFixed(1));}addP(wg,pts.join(' ')+' Z','var(--info)','1.5',i<0?'4 3':'');}"
        "for(var m=0;m<4;m++){var ph=m*Math.PI/4,p2=[];for(var n=0;n<=36;n++){var u=n*2*Math.PI/36,q2=pr(1.25*Math.cos(u)*Math.cos(ph),1.0*Math.cos(u)*Math.sin(ph),1.15*Math.sin(u));p2.push((n===0?'M':'L')+q2[0].toFixed(1)+' '+q2[1].toFixed(1));}addP(wg,p2.join(' ')+' Z','var(--info)','1.2','');}}"
        "else if(sf==='hyper1'){for(var i2=-2;i2<=2;i2++){var z1=i2*0.6,r1=0.68*Math.sqrt(1+z1*z1),pts1=[];for(var j1=0;j1<=36;j1++){var t1=j1*2*Math.PI/36,q1=pr(r1*Math.cos(t1),r1*Math.sin(t1),z1);pts1.push((j1===0?'M':'L')+q1[0].toFixed(1)+' '+q1[1].toFixed(1));}addP(wg,pts1.join(' ')+' Z','var(--info)','1.4','');}"
        "for(var m1=0;m1<8;m1++){var th=m1*Math.PI/4,p3=[];for(var n1=-10;n1<=10;n1++){var zz1=n1*0.12,rr=0.68*Math.sqrt(1+zz1*zz1),q3=pr(rr*Math.cos(th),rr*Math.sin(th),zz1);p3.push((n1===-10?'M':'L')+q3[0].toFixed(1)+' '+q3[1].toFixed(1));}addP(wg,p3.join(' '),'var(--info)','1.2',Math.sin(th+al)<0?'3 3':'');}}"
        "else if(sf==='hyper2'){[-1,1].forEach(function(sgn){for(var lv=1;lv<=3;lv++){var zz2=sgn*(0.52+lv*0.26),rr2=0.65*Math.sqrt(Math.max(0,zz2*zz2/(0.52*0.52)-1)),pts2=[];for(var j2=0;j2<=32;j2++){var t2=j2*2*Math.PI/32,q4=pr(rr2*Math.cos(t2),rr2*Math.sin(t2),zz2);pts2.push((j2===0?'M':'L')+q4[0].toFixed(1)+' '+q4[1].toFixed(1));}addP(wg,pts2.join(' ')+' Z','var(--info)','1.4','');}"
        "for(var m2=0;m2<8;m2++){var th2=m2*Math.PI/4,p4=[];for(var n2=0;n2<=10;n2++){var zz3=sgn*(0.52+n2*0.078),rr3=0.65*Math.sqrt(Math.max(0,zz3*zz3/(0.52*0.52)-1)),q5=pr(rr3*Math.cos(th2),rr3*Math.sin(th2),zz3);p4.push((n2===0?'M':'L')+q5[0].toFixed(1)+' '+q5[1].toFixed(1));}addP(wg,p4.join(' '),'var(--info)','1.2',Math.sin(th2+al)<0?'3 3':'');}});}"
        "else{for(var u0=-1.5;u0<=1.51;u0+=0.3){var pu=[],pv=[];for(var v0=-1.5;v0<=1.51;v0+=0.075){var qu=pr(u0,v0,0.62*(u0*u0-v0*v0)),qv=pr(v0,u0,0.62*(v0*v0-u0*u0));pu.push((pu.length===0?'M':'L')+qu[0].toFixed(1)+' '+qu[1].toFixed(1));pv.push((pv.length===0?'M':'L')+qv[0].toFixed(1)+' '+qv[1].toFixed(1));}addP(wg,pu.join(' '),'var(--info)','1.3','');addP(wg,pv.join(' '),'var(--info)','1.3','4 3');}}}"
        "var p1=pr(-1.5,-1.5,z0),p2=pr(1.5,-1.5,z0),p3=pr(1.5,1.5,z0),p4=pr(-1.5,1.5,z0);"
        "if(pl)pl.setAttribute('points',p1[0].toFixed(1)+','+p1[1].toFixed(1)+' '+p2[0].toFixed(1)+','+p2[1].toFixed(1)+' '+p3[0].toFixed(1)+','+p3[1].toFixed(1)+' '+p4[0].toFixed(1)+','+p4[1].toFixed(1));"
        "var cutDesc=(inEnglish?'Ellipse':'椭圆交线');"
        "if(cg){while(cg.firstChild)cg.removeChild(cg.firstChild);"
        "if(sf==='ellipsoid'){var rad=1-z0*z0/(1.15*1.15);if(Math.abs(z0)===1.15){var tip=pr(0,0,z0);cutDesc=(inEnglish?'Tangent point':'单点相切');addP(cg,'M'+(tip[0]-4)+' '+tip[1]+' h8','var(--accent)','7','');}else if(rad<0){cutDesc=(inEnglish?'Empty beyond vertex':'无实交线(超出顶点)');}else{var rc=Math.sqrt(rad)*1.25,pc=[];for(var c=0;c<=40;c++){var tc=c*2*Math.PI/40,qc=pr(rc*Math.cos(tc),rc*0.8*Math.sin(tc),z0);pc.push((c===0?'M':'L')+qc[0].toFixed(1)+' '+qc[1].toFixed(1));}addP(cg,pc.join(' ')+' Z','var(--accent)','2.6','');cutDesc=(inEnglish?'Closed ellipse':'封闭椭圆');}}"
        "else if(sf==='hyper1'){var rh=0.68*Math.sqrt(1+z0*z0),ph1=[];for(var c1=0;c1<=40;c1++){var tc1=c1*2*Math.PI/40,qc1=pr(rh*Math.cos(tc1),rh*Math.sin(tc1),z0);ph1.push((c1===0?'M':'L')+qc1[0].toFixed(1)+' '+qc1[1].toFixed(1));}addP(cg,ph1.join(' ')+' Z','var(--accent)','2.6','');cutDesc=(inEnglish?'Circle':'圆周');}"
        "else if(sf==='hyper2'){if(Math.abs(z0)===.52){cutDesc=(inEnglish?'Tangent point':'单点相切');}else if(Math.abs(z0)<0.52){cutDesc=(inEnglish?'Empty for |z₀| < c':'空档(|z₀|<c 无交线)');}else{var rh2=0.65*Math.sqrt(Math.max(0,z0*z0/(0.52*0.52)-1)),ph2=[];for(var c2=0;c2<=40;c2++){var tc2=c2*2*Math.PI/40,qc2=pr(rh2*Math.cos(tc2),rh2*Math.sin(tc2),z0);ph2.push((c2===0?'M':'L')+qc2[0].toFixed(1)+' '+qc2[1].toFixed(1));}addP(cg,ph2.join(' ')+' Z','var(--accent)','2.6','');cutDesc=(inEnglish?'Circle on one sheet':'一叶上的圆周');}}"
        "else{if(z0===0){var dA=pr(-1.5,-1.5,0),dB=pr(1.5,1.5,0),dC=pr(-1.5,1.5,0),dD=pr(1.5,-1.5,0);addP(cg,'M'+dA[0].toFixed(1)+' '+dA[1].toFixed(1)+' L'+dB[0].toFixed(1)+' '+dB[1].toFixed(1),'var(--accent)','2.6','');addP(cg,'M'+dC[0].toFixed(1)+' '+dC[1].toFixed(1)+' L'+dD[0].toFixed(1)+' '+dD[1].toFixed(1),'var(--accent)','2.6','');cutDesc=(inEnglish?'Intersecting lines':'退化两交叉直线');}"
        "else{var a2=Math.abs(z0)/0.62;[-1,1].forEach(function(sg){var ps=[];for(var s=-12;s<=12;s++){var t=s*Math.sqrt(2.25-a2)/12,m=Math.sqrt(a2+t*t),xx=z0>0?sg*m:t,yy=z0>0?t:sg*m;if(Math.abs(xx)<=1.500001&&Math.abs(yy)<=1.500001){var q=pr(xx,yy,z0);ps.push((ps.length===0?'M':'L')+q[0].toFixed(1)+' '+q[1].toFixed(1));}}if(ps.length>1)addP(cg,ps.join(' '),'var(--accent)','2.6','');});cutDesc=z0>0?(inEnglish?'Hyperbola along x':'双曲线(x轴方向)'):(inEnglish?'Hyperbola along y':'双曲线(y轴方向)');}}}"
        "var fz=sf==='hyper2'?0.52:0,fp=pr(0,0,fz),fp2=pr(0,0,-0.52);"
        "if(ft){ft.setAttribute('cx',fp[0].toFixed(1));ft.setAttribute('cy',fp[1].toFixed(1));}"
        "if(hl){hl.setAttribute('cx',fp[0].toFixed(1));hl.setAttribute('cy',fp[1].toFixed(1));}"
        "if(ft2){ft2.setAttribute('cx',fp2[0].toFixed(1));ft2.setAttribute('cy',fp2[1].toFixed(1));ft2.style.display=sf==='hyper2'?'inline':'none';}"
        "if(hl2){hl2.setAttribute('cx',fp2[0].toFixed(1));hl2.setAttribute('cy',fp2[1].toFixed(1));hl2.style.display=sf==='hyper2'?'inline':'none';}"
        "var sn={ellipsoid:(inEnglish?'Ellipsoid':'椭球面'),hyper1:(inEnglish?'One-sheet hyperboloid':'单叶双曲面'),hyper2:(inEnglish?'Two-sheet hyperboloid':'双叶双曲面'),saddle:(inEnglish?'Hyperbolic paraboloid (saddle)':'双曲抛物面(马鞍)')};"
        "var fn={ellipsoid:(inEnglish?'Center (0,0,0), vertical semiaxis 1.15':'中心 (0,0,0)，竖半轴 1.15'),hyper1:(inEnglish?'Waist centered at (0,0,0)':'腰圆中心 (0,0,0)'),hyper2:(inEnglish?'Vertices z = ±0.52':'上下两顶点 z=±0.52'),saddle:(inEnglish?'Saddle at (0,0,0)':'鞍点 (0,0,0)')};"
        "if(tg)tg.textContent=(inEnglish?'Section  ':'截痕: ')+cutDesc;if(sb2)sb2.textContent='z = '+z0.toFixed(2)+(inEnglish?' plane':' 截平面');"
        "if(k1)k1.textContent=(inEnglish?'Surface  ':'曲面: ')+(sn[sf]||sn.saddle);if(k2)k2.textContent=(inEnglish?'Plane z =  ':'水平截平面 z = ')+z0.toFixed(2);"
        "if(k3)k3.textContent=(inEnglish?'Section  ':'截痕曲线: ')+cutDesc;if(k4)k4.textContent=(inEnglish?'Feature  ':'特征: ')+(fn[sf]||fn.saddle);}"
        "_bs('usq-surf',upd);[sa,sb,sz].forEach(function(el){if(el){el.addEventListener('input',upd);el.addEventListener('change',upd);}});"
        f"if(rst)rst.addEventListener('click',function(){{_ss('usq-surf','{surf}');if(sa)sa.value='{alpha_v}';if(sb)sb.value='{beta_v}';if(sz)sz.value='{z0_i}';upd();}});upd();}})();"
    )
    return doc_fn(
        register="blueprint",
        title="空间二次曲面与水平截痕剖析仪",
        subtitle="旋转 3D 线框曲面并上下拖动截平面 z=z₀，观察椭圆/双曲线截痕形态跃变",
        body_html=body,
        script_js=_bilingual_script(
            js,
            labels=["Azimuth α", "Elevation β", "Plane z"],
            texts={
                "head title, .kit-head h1": "Quadric surfaces and horizontal sections",
                ".kit-sub": "Rotate the wireframe and move the plane z = z₀. Watch how the section changes with height.",
                '#usq-surf [data-val="ellipsoid"]': "Ellipsoid",
                '#usq-surf [data-val="hyper1"]': "One-sheet hyperboloid",
                '#usq-surf [data-val="hyper2"]': "Two-sheet hyperboloid",
                '#usq-surf [data-val="saddle"]': "Hyperbolic paraboloid",
                "#usq-reset": "Reset",
                "#usq-k1": "Surface",
                "#usq-k2": "Horizontal plane",
                "#usq-k3": "Section",
                "#usq-k4": "Feature",
                "svg title": "Conic sections of a quadric",
                "desc": "Compare horizontal sections of the ellipsoid, both hyperboloids and the saddle at different heights.",
                "#usq-tag": "Hyperbola",
                "#usq-sub": "Section plane",
                "figcaption": "Set z = z₀ in the standard equation. The resulting conic shows how signs in the equation determine the vertices or saddle point.",
                "summary": "Show the reasoning",
                ".ve-cap > li": [
                    "The ellipsoid has an elliptical section for |z₀| < c and a single point at equality. A one-sheet hyperboloid has a closed elliptical section at every height.",
                    "For a two-sheet hyperboloid the section is empty for |z₀| < c. Equality gives a vertex. Beyond it the plane meets just one sheet.",
                    "On the hyperbolic paraboloid, changing the sign of z₀ turns the opening direction by 90°. At z₀ = 0 the section is a pair of intersecting lines.",
                ],
            },
            aria={
                "#usq-surf": "Choose a quadric surface",
                "#usq-alpha": "Change the azimuth α",
                "#usq-beta": "Change the elevation β",
                "#usq-z0": "Move the horizontal plane z = z₀",
                "#usq-reset": "Reset the controls",
                "svg.ve-svg": "Quadric wireframe and horizontal section",
            },
        ),
    )


def _build_ucalc_multivar_tangent_extrema(
    params: dict[str, Any],
    *,
    doc_fn: Callable[..., str] = _doc,
) -> str:
    mode = str(params.get("mode", "lagrange")).strip()
    if mode not in ("tangent", "extrema", "lagrange"):
        mode = "lagrange"
    x0_v = _safe_float(params.get("x0"), 0.9, -1.6, 1.6)
    y0_v = _safe_float(params.get("y0"), 0.7, -1.6, 1.6)
    r_v = _safe_float(params.get("r"), 1.2, 0.6, 1.8)
    xi, yi, ri = round(x0_v * 20, 1), round(y0_v * 20, 1), round(r_v * 20, 1)
    body = f"""<section class="ctrl-bar">
  {_seg_group_extra("umt-mode", "选择多元微分场景", [("tangent", "偏导与切平面"), ("extrema", "Hessian 极值/鞍点"), ("lagrange", "拉格朗日乘数约束")], mode)}
  {_slider("umt-x0", "<i>x</i><sub>0</sub>", "umt-xv", f"{x0_v:.2f}", -32, 32, xi, "调整动点横坐标 x0", step=0.2)}
  {_slider("umt-y0", "<i>y</i><sub>0</sub>", "umt-yv", f"{y0_v:.2f}", -32, 32, yi, "调整动点纵坐标 y0", step=0.2)}
  {_slider("umt-r", "约束半径 <i>R</i>", "umt-rv", f"{r_v:.2f}", 12, 36, ri, "调整约束圆半径 R", step=0.2)}
  <label for="umt-project"><input id="umt-project" type="checkbox" aria-label="沿当前方向投影到圆上"> 沿当前方向移到圆上</label>
  <button type="button" id="umt-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="readout lk-kpi-bar">
  <span class="pill lk-kpi" id="umt-k1">偏导 (fx, fy) = (0.00, 0.00)</span>
  <span class="pill lk-kpi" id="umt-k2">Hessian AC-B² = 0.00</span>
  <span class="pill lk-kpi" id="umt-k3">梯度夹角 = 0.0°</span>
  <span class="pill lk-kpi" id="umt-k4">状态: 约束等高线相切检验</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="多元函数等高线、梯度共线与 Hessian 判别仪">
      <title>多元函数等高线簇、约束曲线相切与梯度共线交互图</title>
      <desc>展示目标等高线与约束圆切触时梯度向量平行，以及二阶 Hessian 判别极大极小与鞍点</desc>
      {_defs_4layer_extra("umt", 640, 400)}
      <g data-s="1">
        <rect x="34" y="28" width="336" height="336" rx="10" fill="url(#umt-wash-i)" stroke="var(--border)"/>
        <line x1="48" y1="196" x2="356" y2="196" stroke="var(--border-bright)" stroke-width="1.2" marker-end="url(#umt-ah-t)"/>
        <line x1="202" y1="350" x2="202" y2="42" stroke="var(--border-bright)" stroke-width="1.2" marker-end="url(#umt-ah-t)"/>
        <text class="ve-axis-t ts" fill="var(--text-2)" x="352" y="214" text-anchor="end">x</text>
        <text class="ve-axis-t ts" fill="var(--text-2)" x="214" y="48">y</text>
        <g id="umt-contours"></g>
        <circle id="umt-con" cx="202" cy="196" r="90" fill="none" stroke="var(--info)" stroke-width="2" stroke-dasharray="6 4"/>
      </g>
      <g data-s="2">
        <circle id="umt-halo-c" cx="270" cy="140" r="18" fill="url(#umt-halo)"/>
        <line id="umt-gf" x1="270" y1="140" x2="320" y2="100" stroke="var(--accent)" stroke-width="2.4" marker-end="url(#umt-ah-a)"/>
        <line id="umt-gg" x1="270" y1="140" x2="310" y2="115" stroke="var(--info)" stroke-width="2.2" marker-end="url(#umt-ah-i)"/>
        <circle id="umt-pt" cx="270" cy="140" r="5" fill="var(--accent)" stroke="var(--surface)" stroke-width="1.8"/>
        <text class="ve-el lk-halo" id="umt-lf" x="322" y="96">∇f</text>
        <text class="ts lk-halo" id="umt-lg" x="324" y="136">∇g</text>
      </g>
      <g data-s="3">
        <rect x="392" y="28" width="220" height="336" rx="10" fill="var(--surface)" stroke="var(--border-bright)" stroke-width="1.2"/>
        <text class="th" id="umt-rtitle" x="502" y="56" text-anchor="middle">条件极值相切判据</text>
        <text class="ts" id="umt-r1" x="502" y="96" text-anchor="middle">∇f // ∇g ⇔ ∇f = λ∇g</text>
        <path d="M420 148 H584" stroke="var(--border-bright)" stroke-width="1.5" fill="none"/>
        <rect id="umt-bar" x="420" y="128" width="110" height="18" rx="9" fill="var(--ok)"/>
        <text class="ve-el" id="umt-r2" x="502" y="176" text-anchor="middle">共线吻合度: 88%</text>
        <text class="ts" id="umt-r3" x="502" y="215" text-anchor="middle">f(x₀, y₀)</text>
        <text class="ts" id="umt-r4" x="502" y="254" text-anchor="middle">AC − B²</text>
        <rect id="umt-badge" x="424" y="284" width="156" height="34" rx="8" fill="var(--accent-dim)" stroke="var(--accent)"/>
        <text class="ve-el" id="umt-r5" x="502" y="306" text-anchor="middle">接近条件极值</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>对二阶连续可微函数，先检验内点是否为驻点，再看 Hessian 行列式。行列式为零时该判别法无结论。圆上的条件极值须同时满足约束方程和乘数条件。</figcaption>
  <ol class="ve-cap">
    <li>非零梯度 &nabla;<i>f</i> 始终垂直于过该点的等高线并指向函数值上升最快的方向。</li>
    <li>圆上 f = x² + 0.8xy + y² = R² + 0.8xy。由 2|xy| ≤ R² 知 x = y 时最大，x = −y 时最小。两梯度在这两种情况下同向。箭头示方向，长度不表示模长。</li>
    <li>在“Hessian 极值/鞍点”模式下切换双曲鞍面，观察 <i>AC</i>&minus;<i>B</i><sup>2</sup> &lt; 0 时沿不同方向凹凸相反的马鞍特征。</li>
  </ol>
</figure>"""
    js = (
        "(function(){"
        + _JS_SEG_HELPER
        + "var sx=document.getElementById('umt-x0'),sy=document.getElementById('umt-y0'),sr=document.getElementById('umt-r'),"
        "xv=document.getElementById('umt-xv'),yv=document.getElementById('umt-yv'),rv=document.getElementById('umt-rv'),"
        "cg=document.getElementById('umt-contours'),cn=document.getElementById('umt-con'),pt=document.getElementById('umt-pt'),hl=document.getElementById('umt-halo-c'),"
        "gf=document.getElementById('umt-gf'),gg=document.getElementById('umt-gg'),lf=document.getElementById('umt-lf'),lg=document.getElementById('umt-lg'),"
        "rt=document.getElementById('umt-rtitle'),r1=document.getElementById('umt-r1'),r2=document.getElementById('umt-r2'),r3=document.getElementById('umt-r3'),r4=document.getElementById('umt-r4'),r5=document.getElementById('umt-r5'),"
        "br=document.getElementById('umt-bar'),bd=document.getElementById('umt-badge'),"
        "k1=document.getElementById('umt-k1'),k2=document.getElementById('umt-k2'),k3=document.getElementById('umt-k3'),k4=document.getElementById('umt-k4'),"
        "rst=document.getElementById('umt-reset'),project=document.getElementById('umt-project'),ns=cg?cg.namespaceURI:'';"
        "function px(x){return 202+x*54;}function py(y){return 196-y*54;}"
        "function upd(){var md=_gs('umt-mode','lagrange'),x=sx?+sx.value/20:0.9,y=sy?+sy.value/20:0.7,R=sr?+sr.value/20:1.2;"
        "if(xv)xv.textContent=x.toFixed(2);if(yv)yv.textContent=y.toFixed(2);if(rv)rv.textContent=R.toFixed(2);"
        r"""
var onCircle=md==='lagrange',length=Math.hypot(x,y);
sr.disabled=project.disabled=!onCircle;
if(onCircle&&project.checked&&length>0){x*=R/length;y*=R/length;}
var fVal,fx,fy,hess;
"""
        "if(md==='extrema'){fVal=0.7*x*x-0.9*y*y;fx=1.4*x;fy=-1.8*y;hess=1.4*(-1.8);}"
        "else{fVal=x*x+0.8*x*y+y*y;fx=2*x+0.8*y;fy=0.8*x+2*y;hess=4-0.64;}"
        "var gx=2*x,gy=2*y;"
        "if(cg){while(cg.firstChild)cg.removeChild(cg.firstChild);"
        "if(md==='extrema'){[-1.2,-0.6,-0.2,0.2,0.6,1.2].forEach(function(lv){var a2=Math.abs(lv)/0.7,b2=Math.abs(lv)/0.9;[-1,1].forEach(function(sg){var p=[];for(var s=-10;s<=10;s++){var t=s*0.14,xx=lv>0?sg*Math.sqrt(a2+.9*t*t/.7):t,yy=lv>0?t:sg*Math.sqrt(b2+.7*t*t/.9);if(Math.abs(xx)<=1.9&&Math.abs(yy)<=1.9){p.push((p.length===0?'M':'L')+px(xx).toFixed(1)+' '+py(yy).toFixed(1));}}if(p.length>1){var el=document.createElementNS(ns,'path');el.setAttribute('d',p.join(' '));el.setAttribute('fill','none');el.setAttribute('stroke',lv>0?'var(--ok)':'var(--risk)');el.setAttribute('stroke-width','1.4');el.setAttribute('stroke-opacity','0.75');cg.appendChild(el);}});});}"
        "else{[.3,.7,1.2,1.8].concat(onCircle&&fVal>0&&Math.abs(x*x+y*y-R*R)<1e-11?[fVal]:[]).forEach(function(lv){var p=[];for(var j=0;j<=48;j++){var th=j*2*Math.PI/48,denom=1+0.4*Math.sin(2*th),rr=Math.sqrt(lv/denom),xx=rr*Math.cos(th),yy=rr*Math.sin(th);p.push((p.length===0?'M':'L')+px(xx).toFixed(1)+' '+py(yy).toFixed(1));}if(p.length>2){var el=document.createElementNS(ns,'path');el.setAttribute('d',p.join(' ')+' Z');el.setAttribute('fill','none');el.setAttribute('stroke','var(--border-bright)');el.setAttribute('stroke-width','1.3');cg.appendChild(el);}});}}"
        "if(cn){cn.setAttribute('r',(R*54).toFixed(1));cn.style.display=md==='lagrange'?'inline':'none';}"
        "var xpx=px(x),ypx=py(y);"
        "if(pt){pt.setAttribute('cx',xpx.toFixed(1));pt.setAttribute('cy',ypx.toFixed(1));}"
        "if(hl){hl.setAttribute('cx',xpx.toFixed(1));hl.setAttribute('cy',ypx.toFixed(1));}"
        "var nF=Math.hypot(fx,fy),nG=Math.hypot(gx,gy);"
        "var sF=45/(nF||1),sG=28/(nG||1);"
        "var fx2=xpx+fx*sF,fy2=ypx-fy*sF,gx2=xpx+gx*sG,gy2=ypx-gy*sG;"
        "if(gf){gf.setAttribute('x1',xpx.toFixed(1));gf.setAttribute('y1',ypx.toFixed(1));gf.setAttribute('x2',fx2.toFixed(1));gf.setAttribute('y2',fy2.toFixed(1));}"
        "if(gg){gg.setAttribute('x1',xpx.toFixed(1));gg.setAttribute('y1',ypx.toFixed(1));gg.setAttribute('x2',gx2.toFixed(1));gg.setAttribute('y2',gy2.toFixed(1));gg.style.display=md==='lagrange'?'inline':'none';}"
        r"""
gf.style.display=nF?'inline':'none';
gg.style.display=onCircle&&nG?'inline':'none';
lf.setAttribute('x',64);lf.setAttribute('y',63);lf.setAttribute('fill','var(--accent)');
lg.setAttribute('x',309);lg.setAttribute('y',63);lg.setAttribute('fill','var(--info)');
lg.style.display=onCircle?'inline':'none';
var angle=nF&&nG?Math.acos(Math.max(-1,Math.min(1,(fx*gx+fy*gy)/(nF*nG))))*180/Math.PI:null;
var feasible=Math.abs(x*x+y*y-R*R)<1e-11;
var tangent=feasible&&Math.abs(fx*gy-fy*gx)<1e-11;
var saddle=md==='extrema',stationary=nF===0;
var msg=onCircle?(!feasible?(length===0?(inEnglish?'No radial ray at 0':'原点无径向投影'):(inEnglish?'Off the circle':'不在约束圆上')):!tangent?(inEnglish?'No extremum':'圆上非极值点'):x*y>0?(inEnglish?'Circle maximum':'圆上最大值'):(inEnglish?'Circle minimum':'圆上最小值')):
  saddle?(stationary?(inEnglish?'Saddle at origin':'原点是鞍点'):(inEnglish?'Nonstationary':'非驻点')):(stationary?(inEnglish?'Horizontal tangent':'水平切平面'):(inEnglish?'Slopes from partials':'切平面斜率见偏导'));
var good=onCircle?tangent:stationary;
br.setAttribute('width',(164*Math.min(1,nF/7)).toFixed(2));
br.setAttribute('fill','var(--info)');
rt.textContent=onCircle?(inEnglish?'Circle extrema':'圆上条件极值'):saddle?(inEnglish?'Hessian test':'驻点与二阶判别'):(inEnglish?'Tangent plane':'全微分与切平面');
r1.textContent=saddle?'f = 0.7x² − 0.9y²':'f = x² + 0.8xy + y²';
r2.textContent=(inEnglish?'Gradient norm  ':'梯度模长 ')+nF.toFixed(3);
r3.textContent='f(x₀,y₀) ≈ '+fVal.toFixed(3);
r4.textContent=onCircle?'x²+y²−R² ≈ '+(x*x+y*y-R*R).toFixed(3):
  saddle?'AC − B² = '+hess.toFixed(2):'dz = fₓ dx + fᵧ dy';
r5.textContent=msg;bd.setAttribute('stroke',good?'var(--ok)':'var(--accent)');
k1.textContent=(inEnglish?'Partials ≈ (':'偏导 ≈ (')+fx.toFixed(3)+', '+fy.toFixed(3)+')';
k2.textContent=(inEnglish?'Point ≈ (':'计算点 ≈ (')+x.toFixed(3)+', '+y.toFixed(3)+')';
k3.textContent=onCircle?(inEnglish?'Gradient angle  ':'梯度夹角 ')+(angle===null?(inEnglish?'No value':'无定义'):angle.toFixed(2)+'°'):(inEnglish?'Hessian determinant  ':'Hessian 行列式 ')+hess.toFixed(2);
k4.textContent=msg;
}
"""
        "_bs('umt-mode',upd);[sx,sy,sr,project].forEach(function(el){if(el){el.addEventListener('input',upd);el.addEventListener('change',upd);}});"
        f"if(rst)rst.addEventListener('click',function(){{project.checked=false;_ss('umt-mode','{mode}');if(sx)sx.value='{xi}';if(sy)sy.value='{yi}';if(sr)sr.value='{ri}';upd();}});upd();}})();"
    )
    return doc_fn(
        register="instrument",
        title="多元微积分切平面、极值与拉格朗日乘数仪",
        subtitle="观测等高线法向梯度 ∇f、约束相切共线瞬间与 Hessian 二阶极值/鞍点判别",
        body_html=body,
        script_js=_bilingual_script(
            js,
            labels=["x", "y", "Radius R", "Project radially onto the circle"],
            texts={
                "head title, .kit-head h1": "Tangent planes, extrema and Lagrange multipliers",
                ".kit-sub": "Follow the gradient, check tangency on a circle and use the Hessian to classify stationary points.",
                '#umt-mode [data-val="tangent"]': "Tangent plane",
                '#umt-mode [data-val="extrema"]': "Hessian test",
                '#umt-mode [data-val="lagrange"]': "Lagrange multipliers",
                "#umt-reset": "Reset",
                "#umt-k1": "Partial derivatives",
                "#umt-k3": "Angle between gradients",
                "#umt-k4": "Tangency test",
                "svg title": "Constrained tangency and parallel gradients",
                "desc": "Compare the gradients when a level curve touches the circle. Use the Hessian to distinguish local extrema from saddles.",
                "#umt-rtitle": "Circle test",
                "#umt-r2": "Alignment",
                "#umt-r5": "Near an extremum",
                "figcaption": "For a C² function, check that an interior point is stationary before testing the Hessian determinant. A zero determinant is inconclusive. An extremum on the circle must satisfy both the constraint and the multiplier condition.",
                "summary": "Show the reasoning",
                ".ve-cap > li": [
                    "A nonzero gradient is normal to the level curve through the point and points in the direction of steepest ascent.",
                    "On the circle, f = x²+0.8xy+y² = R²+0.8xy. Since 2|xy| ≤ R², the maximum occurs at x = y and the minimum at x = −y. Both gradients point the same way at each extremum. Arrows indicate direction only.",
                    "In the Hessian example, AC−B² < 0 at the saddle. Look for the change of curvature between directions.",
                ],
            },
            aria={
                "#umt-mode": "Select a multivariable calculus experiment",
                "#umt-x0": "Change x₀",
                "#umt-y0": "Change y₀",
                "#umt-r": "Change the radius R",
                "#umt-project": "Move to the circle along this radius",
                "#umt-reset": "Reset the controls",
                "svg.ve-svg": "Level curves, gradient alignment and the Hessian",
            },
        ),
    )
