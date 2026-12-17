"""University Calculus Kit v2 interactive template builders — Part A (6 templates)."""

from __future__ import annotations

import json
from typing import Any

from ..shell import (
    _defs_4layer,
    _doc,
    _js_str,
    _parse_flag,
    _safe_float,
    _safe_int,
    _safe_str,
    _seg_group,
)



def _bilingual_script(
    script: str,
    *,
    labels: list[str],
    texts: dict[str, str | list[str]],
    aria: dict[str, str],
) -> str:
    """Supply mathematical English where the shell translates after building.

    The shell sets the document language before the first script runs. Leave
    all controls in place so their values and listeners survive a mode change.
    Only constant, author-written strings are supplied here.
    """
    copy = json.dumps([labels, texts, aria], ensure_ascii=False).replace("<", "\\u003c")
    return (
        """(function(){
var inEnglish = document.documentElement && document.documentElement.lang === 'en';
if (inEnglish) {
  var copy = """
        + copy
        + """;
  document.querySelectorAll('.ctrl-bar label').forEach(function(label, i) {
    var text = copy[0][i];
    if (!text) return;
    Array.from(label.childNodes).forEach(function(child) {
      if (child.nodeType === 3 || (child.nodeType === 1 && child.matches('i,sub'))) child.remove();
    });
    if (label.querySelector('input[type=checkbox]')) label.append(' ' + text);
    else label.prepend(text + ' ');
  });
  Object.keys(copy[1]).forEach(function(selector) {
    var lines = copy[1][selector];
    document.querySelectorAll(selector).forEach(function(node, i) {
      var line = Array.isArray(lines) ? lines[i] : lines;
      if (!line) return;
      var figureNumber = node.querySelector('.fig-n');
      node.textContent = line;
      if (figureNumber) node.prepend(figureNumber);
    });
  });
  Object.keys(copy[2]).forEach(function(selector) {
    var node = document.querySelector(selector);
    if (node) node.setAttribute('aria-label', copy[2][selector]);
  });
}
"""
        + script
        + "\n})();"
    )


def _build_ucalc_eps_delta(params: dict[str, Any]) -> str:
    fn_mode = _safe_str(params.get("fn_mode"), "removable")
    if fn_mode not in ("linear", "removable", "jump"):
        fn_mode = "removable"
    eps = _safe_float(params.get("eps"), 0.35, 0.05, 1.00)
    delta = _safe_float(params.get("delta"), 0.25, 0.02, 0.80)
    eps_i = int(round(eps * 100))
    del_i = int(round(delta * 100))
    seg_fn = _seg_group("ue-fn", "选择极限函数类型", [("linear", "连续 f=x+1"), ("removable", "可去间断"), ("jump", "跳跃间断")], fn_mode)
    body = f"""<section class="ctrl-bar">
  <label>函数类型: {seg_fn}</label>
  <label for="ue-eps">误差带 &epsilon;: <strong id="ue-ev">{eps:.2f}</strong>
    <input class="lk-slider" id="ue-eps" type="range" min="5" max="100" value="{eps_i}" aria-label="调整误差半径 epsilon">
  </label>
  <label for="ue-delta">去心半径 &delta;: <strong id="ue-dv">{delta:.2f}</strong>
    <input class="lk-slider" id="ue-delta" type="range" min="2" max="80" value="{del_i}" aria-label="调整控制半径 delta">
  </label>
  <button type="button" id="ue-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <div class="lk-kpi"><span>误差带 ε</span><strong id="ue-k-e">{eps:.2f}</strong></div>
  <div class="lk-kpi"><span>去心带 δ</span><strong id="ue-k-d">{delta:.2f}</strong></div>
  <div class="lk-kpi"><span>误差带判定</span><strong id="ue-k-s">落入误差带 ✓</strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="函数极限 epsilon-delta 去心邻域交互图">
      <title>函数极限 ε-δ 去心邻域与偏差判定</title>
      <desc>先定水平误差带 L±ε 再寻竖直去心带 0&lt;|x-1|&lt;δ，展示挖洞点 f(1) 对极限无影响</desc>
      {_defs_4layer("ue")}
      <rect x="0" y="0" width="640" height="400" fill="url(#ue-dots)"></rect>
      <line x1="64" y1="336" x2="588" y2="336" stroke="var(--border-bright,#8a8175)" stroke-width="1.6" marker-end="url(#ue-ah-txt)"></line>
      <line x1="164" y1="364" x2="164" y2="32" stroke="var(--border-bright,#8a8175)" stroke-width="1.6" marker-end="url(#ue-ah-txt)"></line>
      <g data-s="1">
        <rect id="ue-eband" x="64" y="129" width="520" height="62" fill="url(#ue-g-acc)"></rect>
        <line x1="64" y1="160" x2="584" y2="160" stroke="var(--text-2,#4c463f)" stroke-dasharray="5 4" stroke-width="1.4"></line>
        <text class="ts" x="532" y="154">L=2</text>
        <text class="ts lk-var" id="ue-lp" x="72" y="123">L+ε</text>
        <text class="ts lk-var" id="ue-lm" x="72" y="207">L-ε</text>
      </g>
      <g data-s="2">
        <rect id="ue-dband" x="273.5" y="38" width="73" height="298" fill="url(#ue-g-info)" stroke="var(--info,#1e4e79)" stroke-dasharray="5 3" stroke-width="1.4"></rect>
        <line x1="310" y1="38" x2="310" y2="336" stroke="var(--border-bright,#8a8175)" stroke-dasharray="3 3" stroke-width="1.2"></line>
        <text class="ts" x="298" y="362">x<tspan dy="0.25em" font-size="0.72em">0</tspan><tspan dy="-0.25em">=1</tspan></text>
        <text class="th" id="ue-dtag" x="480" y="34" text-anchor="middle">去心带 0&lt;|x-1|&lt;δ</text>
      </g>
      <g data-s="3">
        <path id="ue-cL" fill="none" stroke="var(--text,#1e1b18)" stroke-width="2.6" d="M134.8 244.48 L310 160"></path>
        <path id="ue-cR" fill="none" stroke="var(--text,#1e1b18)" stroke-width="2.6" d="M310 160 L485.2 75.52"></path>
        <path id="ue-inL" fill="none" stroke="var(--ok,#1e6f43)" stroke-width="4" d="M273.5 177.6 L310 160"></path>
        <path id="ue-inR" fill="none" stroke="var(--ok,#1e6f43)" stroke-width="4" d="M310 160 L346.5 142.4"></path>
        <circle id="ue-hole" cx="310" cy="160" r="6" fill="var(--surface,#fff)" stroke="var(--accent,#b6572b)" stroke-width="2.6" filter="url(#ue-glow)"></circle>
        <circle id="ue-dot" cx="310" cy="54.4" r="6" fill="var(--accent,#b6572b)" filter="url(#ue-glow)"></circle>
        <text class="ve-el" id="ue-st-svg" x="493" y="369" text-anchor="middle">判定: 落入误差带 ✓</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>&epsilon;&ndash;&delta; 量词顺序是<strong>先任意给定 &epsilon; &gt; 0，再找依赖于 &epsilon; 的 &delta;(&epsilon;)</strong>；去心条件 0 &lt; |<i>x</i> &minus; <i>x</i><sub>0</sub>| &lt; &delta; 表明极限与 <i>f</i>(<i>x</i><sub>0</sub>) 值无关。</figcaption>
  <ol class="ve-cap">
    <li>水平带 <i>L</i> &plusmn; &epsilon; 由挑战者先锁定，控制半径 &delta; 必须使去心带内图像全部落入该水平带。</li>
    <li>可去间断点处 <i>f</i>(<i>x</i><sub>0</sub>) 被改到高位圆点，但空心去心邻域内函数值仍趋于 <i>L</i>，极限照常存在。</li>
    <li>跳跃间断左右差为 1.0，一旦 &epsilon; &le; 0.5 无论如何缩小 &delta; 都会冲出误差带，故极限不存在。</li>
  </ol>
</figure>
<div class="readout">
  <span class="pill" id="ue-eps-r">当前 ε = {eps:.2f}</span>
  <span class="pill" id="ue-dstar">允许的最大 δ 待计算</span>
  <span class="pill" id="ue-dev">偏差上确界待计算</span>
  <span class="pill" id="ue-status">计算误差带</span>
</div>"""
    js = (
        "(function(){var sf=document.getElementById('ue-fn'),se=document.getElementById('ue-eps'),sd=document.getElementById('ue-delta'),"
        "ev=document.getElementById('ue-ev'),dv=document.getElementById('ue-dv'),eb=document.getElementById('ue-eband'),"
        "db=document.getElementById('ue-dband'),lp=document.getElementById('ue-lp'),lm=document.getElementById('ue-lm'),"
        "ke=document.getElementById('ue-k-e'),kd=document.getElementById('ue-k-d'),ks=document.getElementById('ue-k-s'),"
        "cL=document.getElementById('ue-cL'),cR=document.getElementById('ue-cR'),inL=document.getElementById('ue-inL'),"
        "inR=document.getElementById('ue-inR'),hl=document.getElementById('ue-hole'),dt=document.getElementById('ue-dot'),"
        "ss=document.getElementById('ue-st-svg'),o1=document.getElementById('ue-eps-r'),o2=document.getElementById('ue-dstar'),"
        "o3=document.getElementById('ue-dev'),o4=document.getElementById('ue-status'),btn=document.getElementById('ue-reset'),fm="
        + _js_str(fn_mode)
        + ";"
        "function sync(){if(!sf)return;sf.querySelectorAll('button').forEach(function(b){b.setAttribute('aria-pressed',b.getAttribute('data-val')===fm?'true':'false');});}"
        "function px(x){return 310+(x-1)*146;}function py(y){return 336-y*88;}"
        "function upd(){var e=se?(+se.value)/100:0.35,d=sd?(+sd.value)/100:0.25;"
        "if(ev)ev.textContent=e.toFixed(2);if(dv)dv.textContent=d.toFixed(2);"
        "if(ke)ke.textContent=e.toFixed(2);if(kd)kd.textContent=d.toFixed(2);"
        r"""
function set(el,attrs){Object.keys(attrs).forEach(function(k){el.setAttribute(k,attrs[k]);});}
var top=py(2+e),bottom=py(2-e);
set(eb,{y:top,height:bottom-top});
set(lp,{y:top-6});set(lm,{y:bottom+19});
set(db,{x:px(1-d),width:292*d});
var jump=fm==='jump',hole=fm==='removable';
var slope=jump?0.3:(hole?0.8:1),offset=jump?0.5:0;
var supremum=offset+slope*d,limit=(e-offset)/slope;
// The endpoint is excluded, so equality at the supremum is allowed.
var ok=supremum<=e+1e-12;
var col=ok?'var(--ok,#1e6f43)':'var(--risk,#b83227)';
function segment(sign,r){
  var y=2+sign*offset;
  return 'M'+px(1)+' '+py(y)+' L'+px(1+sign*r)+' '+py(y+sign*slope*r);
}
set(cL,{d:segment(-1,1.2)});set(cR,{d:segment(1,1.2)});
set(inL,{d:segment(-1,d),stroke:col});set(inR,{d:segment(1,d),stroke:col});
var radius=Math.min(5.5,80*d);
hl.style.display=fm==='linear'?'none':'inline';
set(hl,{cy:py(2-offset),r:radius,'stroke-width':Math.min(2.3,radius*.55)});
set(dt,{cy:py(hole?3.2:2+offset),r:hole?5.5:radius});
var verdict=ok?(inEnglish?'Inside ✓':'落入误差带 ✓'):(inEnglish?'Outside ✗':'冲出误差带 ✗');
ss.textContent=(inEnglish?'Test  ':'判定 ')+verdict;ss.setAttribute('fill',col);
ks.textContent=verdict;
o1.textContent=(inEnglish?'ε =  ':'当前 ε = ')+e.toFixed(2);
o2.textContent=limit<=0?(inEnglish?'No positive δ works':'不存在可行的正 δ'):(inEnglish?'Choose 0 < δ ≤  ':'允许 0 < δ ≤ ')+Number(limit.toFixed(6))+(jump?(inEnglish?' (rounded upper limit)':'（近似上界）'):'');
o3.textContent=(inEnglish?'Error supremum =  ':'去心带内偏差上确界 = ')+supremum.toFixed(3);
o4.textContent=(jump?(inEnglish?'Left limit 1.5, right limit 2.5':'左极限 1.5，右极限 2.5'):(hole?(inEnglish?'Slope 0.8 for x ≠ 1, f(1) = 3.2':'x ≠ 1 时斜率 0.8，f(1) = 3.2'):'f(x) = x + 1'))+
  (ok?(inEnglish?'. This choice works.':'，本组满足要求'):(limit<=0?(inEnglish?'. No δ works for this ε.':'，该 ε 无解'):(inEnglish?'. Decrease δ.':'，需缩小 δ')));
}
"""
        "if(sf)sf.addEventListener('click',function(e){var b=e.target.closest('button');if(!b)return;fm=b.getAttribute('data-val')||'removable';sync();upd();});"
        "[se,sd].forEach(function(el){if(el)el.addEventListener('input',upd);});"
        "if(btn)btn.addEventListener('click',function(){fm="
        + _js_str(fn_mode)
        + ";if(se)se.value='"
        + str(eps_i)
        + "';if(sd)sd.value='"
        + str(del_i)
        + "';sync();upd();});sync();upd();})();"
    )
    return _doc(
        register="blueprint",
        title="函数极限 ε-δ 去心邻域与误差带模拟器",
        subtitle="拖动 ε 与 δ 观察可去间断、跳跃间断与量词先后顺序",
        body_html=body,
        script_js=_bilingual_script(
            js,
            labels=["Function", "Tolerance ε", "Radius δ"],
            texts={
                'head title, .kit-head h1': "Limits and ε–δ neighborhoods",
                '.kit-sub': "Choose ε, then vary δ to compare a removable discontinuity with a jump.",
                '#ue-fn [data-val="linear"]': "Continuous f=x+1",
                '#ue-fn [data-val="removable"]': "Removable",
                '#ue-fn [data-val="jump"]': "Jump",
                '#ue-reset': "Reset",
                '.lk-kpi > span': [
                    "Tolerance ε",
                    "Radius δ",
                    "Band test",
                ],
                '#ue-k-s': "Inside ✓",
                'svg title': "Testing a limit on a punctured neighborhood",
                'desc': "Fix the band L±ε, then choose 0<|x−1|<δ. The value f(1) does not affect the limit.",
                '#ue-dtag': "0<|x−1|<δ",
                '#ue-st-svg': "Test passed ✓",
                'figcaption': "For every ε > 0 we must find a δ(ε) > 0. The condition 0 < |x−x₀| < δ excludes x₀, so f(x₀) is irrelevant.",
                'summary': "Show the reasoning",
                '.ve-cap > li': [
                    "First fix L±ε. Choose δ so the whole graph in the punctured neighborhood lies strictly within the band.",
                    "The filled point at x₀ has moved up, but the values around it still approach L. The limit exists.",
                    "The two one-sided limits differ by 1. For ε ≤ 0.5 no positive δ works. There is no two-sided limit.",
                ],
                '#ue-eps-r': "ε",
                '#ue-dstar': "Largest allowable δ",
                '#ue-dev': "Supremum of the error",
                '#ue-status': "Testing the band",
            },
            aria={
                '#ue-fn': "Select a function near the limit point",
                '#ue-eps': "Adjust the tolerance ε",
                '#ue-delta': "Adjust the radius δ",
                '#ue-reset': "Reset the controls",
                'svg.ve-svg': "Explore the ε and δ bands",
            },
        ),
    )


def _build_ucalc_taylor_approx(params: dict[str, Any]) -> str:
    fn = _safe_str(params.get("fn"), "sin")
    if fn not in ("sin", "cos", "exp", "ln1p"):
        fn = "sin"
    order = _safe_int(params.get("order"), 3, 1, 7)
    x0 = _safe_float(params.get("x0"), 0.80, -2.20, 2.20)
    zoom_cancel = _parse_flag(params.get("zoom_cancel"), False)
    x0_i = int(round(x0 * 100))
    seg_fn = _seg_group("ut-fn", "选择麦克劳林展开函数", [("sin", "sin(x)"), ("cos", "cos(x)"), ("exp", "eˣ"), ("ln1p", "ln(1+x)")], fn)
    body = f"""<section class="ctrl-bar">
  <label>展开函数: {seg_fn}</label>
  <label for="ut-n">阶数 <i>n</i>: <strong id="ut-nv">{order}</strong>
    <input class="lk-slider" id="ut-n" type="range" min="1" max="7" value="{order}" aria-label="调整泰勒展开阶数 n">
  </label>
  <label for="ut-x">评估点 <i>x</i><sub>0</sub>: <strong id="ut-xv">{x0:.2f}</strong>
    <input class="lk-slider" id="ut-x" type="range" min="-220" max="220" value="{x0_i}" aria-label="调整评估点 x0">
  </label>
  <label for="ut-zoom">
    <input id="ut-zoom" type="checkbox"{' checked' if zoom_cancel else ''} aria-label="叠加相消误差放大对比"> 对比 (x-sin x)/x³ 相消
  </label>
  <button type="button" id="ut-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <div class="lk-kpi"><span>展开阶数 n</span><strong id="ut-k-n">{order}</strong></div>
  <div class="lk-kpi"><span>残差 |Rₙ(x₀)|</span><strong id="ut-k-e">0.000</strong></div>
  <div class="lk-kpi"><span>正弦相消检验</span><strong id="ut-k-c">阶数充足</strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="泰勒多项式逼近与加减相消阶次检验图">
      <title>泰勒高阶逼近、收敛壁垒与相消阶数判定</title>
      <desc>对比原函数 f(x)、1阶切线与 n 阶泰勒多项式 Tn(x) 的残差带 |Rn(x)|</desc>
      {_defs_4layer("ut")}
      <rect x="0" y="0" width="640" height="400" fill="url(#ut-dots)"></rect>
      <line x1="56" y1="228" x2="584" y2="228" stroke="var(--border-bright,#8a8175)" stroke-width="1.6" marker-end="url(#ut-ah-txt)"></line>
      <line x1="320" y1="364" x2="320" y2="88" stroke="var(--border-bright,#8a8175)" stroke-width="1.6" marker-end="url(#ut-ah-txt)"></line>
      <g data-s="1">
        <path id="ut-fx" fill="none" stroke="var(--text,#1e1b18)" stroke-width="2.8" d="M80 228"></path>
        <path id="ut-t1" fill="none" stroke="var(--info,#1e4e79)" stroke-dasharray="6 4" stroke-width="2" d="M80 228"></path>
        <text class="t" x="56" y="34">f(x) 与切线 T<tspan dy="0.25em" font-size="0.72em">1</tspan></text>
      </g>
      <g data-s="2">
        <polygon id="ut-res" fill="url(#ut-g-acc)" points=""></polygon>
        <path id="ut-tn" fill="none" stroke="var(--accent,#b6572b)" stroke-width="3" d="M80 228"></path>
        <line id="ut-wallL" x1="216" y1="92" x2="216" y2="354" stroke="var(--risk,#b83227)" stroke-dasharray="5 4" stroke-width="1.8" style="display:none"></line>
        <line id="ut-wallR" x1="424" y1="92" x2="424" y2="354" stroke="var(--risk,#b83227)" stroke-dasharray="5 4" stroke-width="1.8" style="display:none"></line>
        <text class="ve-el" id="ut-wtxt" x="584" y="34" text-anchor="end">T<tspan dy="0.25em" font-size="0.72em">n</tspan><tspan dy="-0.25em">(x) 与 |R</tspan><tspan dy="0.25em" font-size="0.72em">n</tspan><tspan dy="-0.25em">|</tspan></text>
      </g>
      <g data-s="3">
        <line id="ut-gap" x1="398" y1="236" x2="398" y2="236" stroke="var(--ok,#1e6f43)" stroke-width="3.6"></line>
        <circle id="ut-ptf" cx="403.2" cy="198.7" r="4" fill="var(--text,#1e1b18)" filter="url(#ut-glow)"></circle>
        <path id="ut-ptn" d="M396 199 L403 192 L410 199 L403 206 Z" fill="none" stroke="var(--accent,#b6572b)" stroke-width="2.5"></path>
        <text class="th" id="ut-ztxt" x="584" y="64" style="text-anchor:end">x-sin x 需保留 x<tspan dy="-0.35em" font-size="0.72em">3</tspan><tspan dy="0.35em">/6</tspan></text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>局部多项式近似 <i>f</i>(<i>x</i>) = <i>T<sub>n</sub></i>(<i>x</i>) + <i>o</i>(<i>x<sup>n</sup></i>)：乘除时可替换等价无穷小，分母在去心邻域应非零，<strong>加减一旦抵消首项必须展到非零主部</strong>。</figcaption>
  <ol class="ve-cap">
    <li>在原点附近考察误差阶。固定评估点时，升阶不保证误差逐次减小。纵轴随函数和阶数自动缩放，圆点示函数值，菱形示多项式值。</li>
    <li>ln(1 + <i>x</i>) 的麦克劳林级数受奇点限制仅在 (&minus;1, 1] 收敛，对 <i>x</i> &gt; 1，级数发散，有限阶多项式仍可求值。</li>
    <li>算 (<i>x</i> &minus; sin <i>x</i>)/<i>x</i><sup>3</sup> 时若只代 sin <i>x</i> &sim; <i>x</i> 会算出假 0，展开到 3 阶才捕得主部 1/6。</li>
  </ol>
</figure>
<div class="readout">
  <span class="pill" id="ut-ord">阶数 n = {order}</span>
  <span class="pill" id="ut-poly">展开式: T₃(x)</span>
  <span class="pill" id="ut-err">绝对误差 |Rₙ(x₀)| = 0.000</span>
  <span class="pill" id="ut-cancel">相消判定: 阶数充足</span>
</div>"""
    js = (
        "(function(){var sf=document.getElementById('ut-fn'),sn=document.getElementById('ut-n'),sx=document.getElementById('ut-x'),"
        "sz=document.getElementById('ut-zoom'),nv=document.getElementById('ut-nv'),xv=document.getElementById('ut-xv'),"
        "kn=document.getElementById('ut-k-n'),ke=document.getElementById('ut-k-e'),kc=document.getElementById('ut-k-c'),"
        "pf=document.getElementById('ut-fx'),pt1=document.getElementById('ut-t1'),ptn=document.getElementById('ut-tn'),"
        "res=document.getElementById('ut-res'),wL=document.getElementById('ut-wallL'),wR=document.getElementById('ut-wallR'),"
        "wt=document.getElementById('ut-wtxt'),gap=document.getElementById('ut-gap'),pfp=document.getElementById('ut-ptf'),"
        "pnp=document.getElementById('ut-ptn'),zt=document.getElementById('ut-ztxt'),o1=document.getElementById('ut-ord'),"
        "o2=document.getElementById('ut-poly'),o3=document.getElementById('ut-err'),o4=document.getElementById('ut-cancel'),"
        "btn=document.getElementById('ut-reset'),fn="
        + _js_str(fn)
        + ";"
        "function sync(){if(!sf)return;sf.querySelectorAll('button').forEach(function(b){b.setAttribute('aria-pressed',b.getAttribute('data-val')===fn?'true':'false');});}"
        "function fact(k){var r=1;for(var i=2;i<=k;i++)r*=i;return r;}"
        "function trueF(f,x){if(f==='sin')return Math.sin(x);if(f==='cos')return Math.cos(x);"
        "if(f==='exp')return Math.exp(x);return Math.log1p(x);}"
        "function taylorF(f,n,x){var s=0;if(f==='sin'){for(var k=1;k<=n;k+=2){var sg=((k-1)/2)%2===0?1:-1;s+=sg*Math.pow(x,k)/fact(k);}}"
        "else if(f==='cos'){for(var k=0;k<=n;k+=2){var sg=(k/2)%2===0?1:-1;s+=sg*Math.pow(x,k)/fact(k);}}"
        "else if(f==='exp'){for(var k=0;k<=n;k++)s+=Math.pow(x,k)/fact(k);}"
        "else{for(var k=1;k<=n;k++){var sg=k%2===1?1:-1;s+=sg*Math.pow(x,k)/k;}}return s;}"
        "function polyName(f,n){var sp={1:'¹',2:'²',3:'³',4:'⁴',5:'⁵',6:'⁶',7:'⁷'};"
        "if(f==='sin')return 'x'+(n>=3?'-x³/6':'')+(n>=5?'+x⁵/120':'')+(n>=7?'-x⁷/5040':'');"
        "if(f==='cos')return '1'+(n>=2?'-x²/2':'')+(n>=4?'+x⁴/24':'')+(n>=6?'-x⁶/720':'');"
        r"""
var poly=f==='exp'?'1+x':'x';
for(var j=2;j<=n;j++){
  poly+=(f==='ln1p'&&j%2===0?'−':'+')+'x'+sp[j]+'/'+j+(f==='exp'?'!':'');
}
return poly;
}
function upd(){
  var n=+sn.value,x0=(+sx.value)/100,zm=sz.checked;
  var logarithm=fn==='ln1p',valid=!logarithm||x0>-1;
  nv.textContent=String(n);xv.textContent=x0.toFixed(2);
  var ox=320,oy=228,scX=104,yMax=1,samples=[];
  for(var i=-230;i<=230;i++){
    var x=i/100,ok=!logarithm||x>-1;
    var f=ok?trueF(fn,x):null,v=taylorF(fn,n,x),l=taylorF(fn,1,x);
    yMax=Math.max(yMax,Math.abs(v),Math.abs(l),ok?Math.abs(f):0);
    samples.push([ox+scX*x,f,v,l]);
  }
  function y(v){return oy-v*129/yMax;}
  function plot(j){
    return samples.filter(function(s){return s[j]!==null;}).map(function(s){
      return s[0].toFixed(2)+' '+y(s[j]).toFixed(2);
    });
  }
  var real=plot(1),poly=plot(2);
  pf.setAttribute('d','M'+real.join(' L'));
  pt1.setAttribute('d','M'+plot(3).join(' L'));
  ptn.setAttribute('d','M'+poly.join(' L'));
  res.setAttribute('points',real.concat(poly.slice(-real.length).reverse()).join(' '));
  [wL,wR].forEach(function(w,i){
    w.style.display=logarithm?'inline':'none';
    w.setAttribute('x1',ox+(i?1:-1)*scX);w.setAttribute('x2',ox+(i?1:-1)*scX);
  });
  wt.textContent=logarithm?(inEnglish?'Series on (−1, 1]':'级数区间 (−1, 1]'):(inEnglish?'◇ Tₙ, • f':'菱形 Tₙ，圆点 f');
  var v0=taylorF(fn,n,x0),p=ox+scX*x0,q=y(v0);
  pnp.setAttribute('d','M'+p+' '+(q-8)+' l8 8 l-8 8 l-8 -8 Z');
  pfp.style.display=gap.style.display=valid?'inline':'none';
  var error=(inEnglish?'No value':'无定义');
  if(valid){
    var exact=trueF(fn,x0),py=y(exact),err=Math.abs(exact-v0);
    error=err===0?(inEnglish?'0 (machine precision)':'0（机器精度）'):Number(err.toPrecision(5)).toString();
    pfp.setAttribute('cx',p);pfp.setAttribute('cy',py);
    gap.setAttribute('x1',p);gap.setAttribute('x2',p);
    gap.setAttribute('y1',py);gap.setAttribute('y2',q);
  }
  var why=n<3?(inEnglish?'Cubic term lost':'未保留三次项'):(inEnglish?'Retains x³/6':'已保留 x³/6');
  zt.textContent=zm?(inEnglish?'Sine test,  ':'正弦相消检验，')+why:'x₀ = '+x0.toFixed(2)+(inEnglish?', error  ':'，误差 ')+error;
  zt.setAttribute('fill',zm&&n<3?'var(--risk,#b83227)':'var(--accent,#b6572b)');
  kn.textContent=String(n);ke.textContent=error;kc.textContent=why;
  o1.textContent='n = '+n+(inEnglish?', Tₙ(x₀) ≈ ':'，Tₙ(x₀) ≈ ')+Number(v0.toPrecision(6));
  o2.textContent='Tₙ(x) = '+polyName(fn,n);
  o3.textContent=valid?(inEnglish?'Absolute error |Rₙ(x₀)| =  ':'绝对误差 |Rₙ(x₀)| = ')+error:(inEnglish?'No real logarithm for x₀ ≤ −1':'x₀ ≤ −1，对数无实数值');
  o4.textContent=zm?(inEnglish?'Sine example,  ':'正弦例题，')+why+(inEnglish?'. The quotient has no value at 0. Its limit is 1/6.':'。原商在零点无定义，极限为 1/6。'):(inEnglish?'Vertical scale  ':'纵轴每单位 ')+(129/yMax).toFixed(2)+(inEnglish?' pixels per unit':' 像素（图内坐标）');
}
"""
        "if(sf)sf.addEventListener('click',function(e){var b=e.target.closest('button');if(!b)return;fn=b.getAttribute('data-val')||'sin';sync();upd();});"
        "[sn,sx,sz].forEach(function(el){if(el){el.addEventListener('input',upd);el.addEventListener('change',upd);}});"
        "if(btn)btn.addEventListener('click',function(){fn="
        + _js_str(fn)
        + ";if(sn)sn.value='"
        + str(order)
        + "';if(sx)sx.value='"
        + str(x0_i)
        + "';if(sz)sz.checked="
        + ("true" if zoom_cancel else "false")
        + ";sync();upd();});sync();upd();})();"
    )
    return _doc(
        register="instrument",
        title="泰勒逼近、收敛壁垒与加减相消检验仪",
        subtitle="调节展开阶数 n 与评估点 x₀，对比余项缩减、ln(1+x) 收敛半径与相消伪零陷阱",
        body_html=body,
        script_js=_bilingual_script(
            js,
            labels=["Function", "Order n", "Point x₀", "Check (x−sin x)/x³"],
            texts={
                'head title, .kit-head h1': "Taylor approximation and cancellation",
                '.kit-sub': "Vary n and x₀ to see how the remainder changes, where the series for ln(1+x) converges and which term survives cancellation.",
                '#ut-reset': "Reset",
                '.lk-kpi > span': [
                    "Order n",
                    "Error |Rₙ(x₀)|",
                    "Sine test",
                ],
                '#ut-k-c': "Enough terms",
                'svg title': "Taylor error, convergence and cancellation",
                'desc': "Compare f, its tangent and Tₙ. The gap between f and Tₙ is |Rₙ|.",
                'text[x="56"][y="34"]': "f and T₁",
                '#ut-wtxt': "Tₙ and |Rₙ|",
                '#ut-ztxt': "Keep x³/6 in x−sin x",
                'figcaption': "Locally f(x) = Tₙ(x) + o(xⁿ). Equivalent infinitesimals can replace factors in products or quotients with a nonzero denominator near 0. After cancellation, expand to the first surviving term.",
                'summary': "Show the reasoning",
                '.ve-cap > li': [
                    "Check the error order near zero. Raising the order need not reduce the error at every fixed point. The vertical scale adjusts automatically. The dot marks f and the diamond marks Tₙ.",
                    "The Maclaurin series of ln(1+x) converges on (−1, 1]. For x > 1 the series diverges, although each finite polynomial has a value.",
                    "Replacing sin x by x in (x−sin x)/x³ gives a spurious zero. The cubic term gives the limit 1/6.",
                ],
                '#ut-ord': "Order n",
                '#ut-poly': "Polynomial Tₙ",
                '#ut-err': "Absolute error",
                '#ut-cancel': "Cancellation test",
            },
            aria={
                '#ut-fn': "Select a function for the Maclaurin expansion",
                '#ut-n': "Change the Taylor order n",
                '#ut-x': "Change the evaluation point x₀",
                '#ut-zoom': "Show how cancellation affects the quotient",
                '#ut-reset': "Reset the controls",
                'svg.ve-svg': "Compare the Taylor polynomial with the function",
            },
        ),
    )


def _build_ucalc_riemann_rev_3d(params: dict[str, Any]) -> str:
    mode = _safe_str(params.get("mode"), "riemann")
    if mode not in ("riemann", "washer", "shell"):
        mode = "riemann"
    n_val = _safe_int(params.get("n"), 8, 4, 64)
    rule = _safe_str(params.get("rule"), "mid")
    if rule not in ("left", "mid", "right"):
        rule = "mid"
    axis_c = _safe_float(params.get("axis_c"), 0.0, -1.0, 2.0)
    axis_i = int(round(axis_c * 10))
    seg_mode = _seg_group("ur-mode", "选择黎曼和或旋转体微元模式", [("riemann", "黎曼和"), ("washer", "圆盘垫圈"), ("shell", "柱壳法")], mode)
    seg_rule = _seg_group("ur-rule", "选择子区间样本点规则", [("left", "左端点"), ("mid", "中点"), ("right", "右端点")], rule)
    body = f"""<section class="ctrl-bar">
  {seg_mode}
  <label for="ur-n">分割数 <i class="lk-var">n</i>: <strong id="ur-nv">{n_val}</strong>
    <input id="ur-n" class="lk-slider" type="range" min="4" max="64" step="1" value="{n_val}" aria-label="调整分割数 n">
  </label>
  {seg_rule}
  <label for="ur-c">旋转轴 <i class="lk-var">c</i>: <strong id="ur-cv">{axis_c:.1f}</strong>
    <input id="ur-c" class="lk-slider" type="range" min="-10" max="20" value="{axis_i}" aria-label="调整旋转轴位置 c">
  </label>
  <button type="button" id="ur-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar">
  <span class="lk-kpi" id="ur-n-r">分割数 n = {n_val}</span>
  <span class="lk-kpi" id="ur-sn">离散近似和 Sₙ = 0.000</span>
  <span class="lk-kpi" id="ur-exact">精确积分 I = 0.637</span>
  <span class="lk-kpi" id="ur-rel">相对误差 = 0.0%</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="黎曼和与旋转体微元剖视图">
      <title>定积分黎曼和代数面积与垫圈/柱壳法微元</title>
      <desc>左侧钴蓝正面积/朱砂负面积，右侧伪 3D 等轴透视抽离垫圈与展开柱壳</desc>
      {_defs_4layer("urr3")}
      <rect width="640" height="400" rx="10" fill="var(--surface)" stroke="var(--border)"/>
      <rect width="640" height="400" rx="10" fill="url(#urr3-dots)"/>
      <g data-s="1">
        <line x1="48" y1="240" x2="386" y2="240" stroke="var(--border-bright)" stroke-width="1.4" marker-end="url(#urr3-ah-txt)"/>
        <line id="ur-y-axis" x1="76" y1="352" x2="76" y2="42" stroke="var(--border-bright)" stroke-width="1.4" marker-end="url(#urr3-ah-txt)"/>
        <line id="ur-axis" x1="48" y1="240" x2="386" y2="240" stroke="var(--accent)" stroke-dasharray="5 3" stroke-width="1.8"/>
        <path id="ur-c1" fill="none" stroke="var(--text)" stroke-width="2.3" d="M76 240"/>
        <path id="ur-c2" fill="none" stroke="var(--info)" stroke-width="2" d=""/>
        <text class="ts lk-halo" id="ur-axlbl" x="218" y="378" text-anchor="middle">轴线</text>
      </g>
      <g data-s="2">
        <g id="ur-elems"></g>
        <text class="th lk-halo" id="ur-steplbl" x="208" y="26" text-anchor="middle">n=8 等分细分</text>
      </g>
      <g data-s="3">
        <rect x="406" y="36" width="210" height="328" rx="8" fill="var(--bg)" fill-opacity="0.58" stroke="var(--border-bright)" stroke-width="1.4"/>
        <text class="th lk-halo" id="ur-ztitle" x="511" y="66" text-anchor="middle">典型微元伪 3D 透视</text>
        <g id="ur-zoom"></g>
        <text class="ve-el lk-halo" id="ur-zform" x="511" y="338" text-anchor="middle">dA = f(ξ) dx</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>定积分是<strong>带符号的代数面积</strong>（<i class="lk-var">x</i> 轴下方为负）；求旋转体体积须据微元垂直/平行于轴选垫圈法或柱壳法，半径取到轴的距离。旋转区域为 0 ≤ x ≤ 1，x² ≤ y ≤ √x。</figcaption>
  <ol class="ve-cap">
    <li>黎曼和 <i class="lk-var">S<sub>n</sub></i> 中，在 <i class="lk-var">x</i> 轴下方的矩形贡献负值，故净积分小于总几何面积。</li>
    <li>垂直于旋转轴切片得圆盘/垫圈微元 d<i class="lk-var">V</i> = &pi;(<i class="lk-var">R</i><sup>2</sup> &minus; <i class="lk-var">r</i><sup>2</sup>) d<i class="lk-var">x</i>，<strong>不可错写成 &pi;(<i class="lk-var">R</i> &minus; <i class="lk-var">r</i>)<sup>2</sup></strong>。</li>
    <li>平行于旋转轴套筒得柱壳微元，展开为长 2&pi;<i class="lk-var">R</i>、高 <i class="lk-var">h</i>、厚 d<i class="lk-var">r</i> 的薄片。轴穿过区域时，同半径下两侧的高度区间先取并集，重叠部分只算一次。</li>
  </ol>
</figure>"""
    js = (
        "(function(){var sm=document.getElementById('ur-mode'),sn=document.getElementById('ur-n'),sr=document.getElementById('ur-rule'),"
        "sc=document.getElementById('ur-c'),nv=document.getElementById('ur-nv'),cv=document.getElementById('ur-cv'),"
        "ax=document.getElementById('ur-axis'),al=document.getElementById('ur-axlbl'),c1=document.getElementById('ur-c1'),"
        "c2=document.getElementById('ur-c2'),els=document.getElementById('ur-elems'),sl=document.getElementById('ur-steplbl'),"
        "zm=document.getElementById('ur-zoom'),zt=document.getElementById('ur-ztitle'),zf=document.getElementById('ur-zform'),"
        "o1=document.getElementById('ur-n-r'),o2=document.getElementById('ur-sn'),o3=document.getElementById('ur-exact'),"
        "o4=document.getElementById('ur-rel'),btn=document.getElementById('ur-reset'),md='" + mode + "',rl='" + rule + "';"
        "var NS=(document.querySelector('svg')||{}).namespaceURI||'';"
        "function mk(tag,at){var e=document.createElementNS(NS,tag);for(var k in at)e.setAttribute(k,String(at[k]));return e;}"
        "function upd(){var n=sn?(+sn.value):8,c=sc?(+sc.value)/10:0;"
        "if(nv)nv.textContent=String(n);if(cv)cv.textContent=c.toFixed(1);"
        "while(els&&els.firstChild)els.removeChild(els.firstChild);while(zm&&zm.firstChild)zm.removeChild(zm.firstChild);"
        "var pts1=[],pts2=[],sum=0,exact=0;"
        "var yAxis=document.getElementById('ur-y-axis');yAxis.setAttribute('x1',76);yAxis.setAttribute('x2',76);sc.disabled=md==='riemann';if(md==='riemann'){var ox=76,oy=240,scX=96,scY=96;"
        "for(var i=0;i<=60;i++){var x=3*i/60,y=Math.sin(Math.PI*x/2);pts1.push((i===0?'M':'L')+(ox+x*scX).toFixed(1)+' '+(oy-y*scY).toFixed(1));}"
        "if(c1)c1.setAttribute('d',pts1.join(' '));if(c2)c2.setAttribute('d','');"
        "if(ax){ax.setAttribute('x1','48');ax.setAttribute('y1','240');ax.setAttribute('x2','386');ax.setAttribute('y2','240');}"
        "if(al)al.textContent=(inEnglish?'sin(πx/2), 0 ≤ x ≤ 3':'sin(πx/2)，0 ≤ x ≤ 3');"
        "var dx=3/n,off=(rl==='left'?0:(rl==='mid'?0.5:1));"
        "for(var k=0;k<n;k++){var xi=(k+off)*dx,yv=Math.sin(Math.PI*xi/2);sum+=yv*dx;"
        "var rx=ox+k*dx*scX,rw=Math.max(1.5,dx*scX-0.8),rh=Math.abs(yv)*scY,ry=yv>=0?oy-rh:oy;"
        "if(els)els.appendChild(mk('rect',{x:rx.toFixed(1),y:ry.toFixed(1),width:rw.toFixed(1),height:rh.toFixed(1),"
        "fill:yv>=0?'var(--info)':'var(--risk)','fill-opacity':'0.38',stroke:yv>=0?'var(--info)':'var(--risk)','stroke-width':'0.9'}));}"
        "exact=2/Math.PI;if(sl)sl.textContent=(inEnglish?'Riemann sum n=':'黎曼和 n=')+n+' ('+rl+')';if(zt)zt.textContent=(inEnglish?'Signed areas cancel':'正负面积抵消');if(zf)zf.textContent='Sₙ = '+sum.toFixed(3);"
        "if(zm){zm.appendChild(mk('rect',{x:'452',y:'120',width:'46',height:'105',rx:'4',fill:'url(#urr3-g-info)',stroke:'var(--info)','stroke-width':'1.6'}));"
        "zm.appendChild(mk('rect',{x:'524',y:'190',width:'46',height:'68',rx:'4',fill:'url(#urr3-g-risk)',stroke:'var(--risk)','stroke-width':'1.6'}));}"
        r"""
}else{
 var shell=md==='shell',ovl=c>0&&c<1;
 var ox=shell?174:76,oy=240,scX=shell?99:266,scY=shell?170:94;
 function X(v){return ox+scX*v;}
 function Y(v){return oy-scY*v;}
 function mark(el,props){Object.keys(props).forEach(function(k){el.setAttribute(k,props[k]);});}
 mark(yAxis,{x1:ox,x2:ox});
 mark(ax,shell?{x1:X(c),x2:X(c),y1:44,y2:346}:{x1:56,x2:380,y1:Y(c),y2:Y(c)});
 for(var i=0;i<=120;i++){
   var v=i/120;
   pts1.push((i?'L':'M')+X(v*v)+' '+Y(v));
   pts2.push((i?'L':'M')+X(v)+' '+Y(v*v));
 }
 c1.setAttribute('d',pts1.join(' '));c2.setAttribute('d',pts2.join(' '));
 var off=rl==='left'?0:(rl==='mid'?0.5:1);
 function strip(x,dx){
    if(x<0||x>1)return;
    var width=Math.min(dx,1);
    var start=Math.max(0,Math.min(1-width,x-off*width));
    els.appendChild(mk('rect',{x:X(start),y:Y(Math.sqrt(x)),width:scX*width,
        height:scY*(Math.sqrt(x)-x*x),fill:'var(--info)','fill-opacity':.3,stroke:'var(--info)','stroke-width':.6}));
 }
 // Reflection in y=x leaves this region unchanged. Either rotation has
 // the same volume. Integrate squared distances after splitting at the
 // two crossings and at equal endpoint distances.
 function upper(t){return t*t/2-4*c*Math.pow(t,1.5)/3+c*c*t;}
 function lower(t){return Math.pow(t,5)/5-2*c*t*t*t/3+c*c*t;}
 if(!ovl){exact=Math.PI*Math.abs(upper(1)-lower(1));}
 else{
   var left=c*c,right=Math.sqrt(c),lo=left,hi=right;
   for(var j=0;j<55;j++){
     var m=(lo+hi)/2;
     if(Math.sqrt(m)+m*m<2*c)lo=m;else hi=m;
   }
   exact=Math.PI*(lower(m)-upper(left)+upper(1)-upper(m)-lower(1)+lower(right));
 }
 var rMin=Math.max(0,-c,c-1),rMax=Math.max(Math.abs(c),Math.abs(c-1));
 var step=(shell?rMax-rMin:1)/n;
 for(var j=0;j<n;j++){
   var sample=(j+off)*step;
   if(!shell){
     var u=Math.sqrt(sample),l=sample*sample;
     var outer=Math.max(Math.abs(u-c),Math.abs(l-c));
     var inner=Math.max(0,l-c,c-u);
     sum+=Math.PI*(outer*outer-inner*inner)*step;
     strip(sample,step);
   }else{
     var r=rMin+sample;
     var intervals=[];
     [c-r,c+r].forEach(function(x,side){
       if(x< -1e-12||x>1+1e-12||(r===0&&side))return;
       x=Math.min(1,Math.max(0,x));intervals.push([x*x,Math.sqrt(x)]);
       strip(x,step);
     });
     var height=0,top=-1;
     intervals.forEach(function(band){
       height+=Math.max(0,band[1]-Math.max(top,band[0]));
       top=Math.max(top,band[1]);
     });
     sum+=2*Math.PI*r*height*step;
   }
 }
 sl.textContent=(shell?(inEnglish?'Shells about x =  ':'柱壳法，绕 x = '):(inEnglish?'Washers about y =  ':'垫圈法，绕 y = '))+c.toFixed(1);
 al.textContent=ovl?(shell?(inEnglish?'Merge heights at equal radii':'穿轴，同半径高度取并集'):(inEnglish?'Inner radius 0 at crossing':'穿轴处的内半径为零')):'x² ≤ y ≤ √x';
 if(shell){
   zt.textContent=(inEnglish?'Shell thickness dr':'柱壳示意，厚度 dr');zf.textContent='dV = 2πrh dr';
   zm.appendChild(mk('rect',{x:463,y:126,width:96,height:100,fill:'url(#urr3-g-info)',stroke:'var(--info)','stroke-width':1.8}));
   [126,226].forEach(function(cy){zm.appendChild(mk('ellipse',{cx:511,cy:cy,rx:48,ry:16,fill:'var(--surface)',stroke:'var(--info)','stroke-width':1.8}));});
 }else{
   var mid=.5,u=Math.sqrt(mid),l=mid*mid;
   var ro=Math.max(Math.abs(u-c),Math.abs(l-c)),ri=Math.max(0,l-c,c-u);
   zt.textContent=(inEnglish?'Slice x = 0.5':'截面 x = 0.5');zf.textContent='dV = π(R² − r²) dx';
   zm.appendChild(mk('ellipse',{cx:518,cy:196,rx:36,ry:68,fill:'url(#urr3-g-acc)',stroke:'var(--accent)','stroke-width':2}));
   zm.appendChild(mk('ellipse',{cx:506,cy:196,rx:36,ry:68,fill:'var(--accent-dim)','fill-opacity':.65,stroke:'var(--accent)','stroke-width':2}));
   if(ri>0)zm.appendChild(mk('ellipse',{cx:506,cy:196,rx:36*ri/ro,ry:68*ri/ro,fill:'var(--surface)',stroke:'var(--text-2)','stroke-width':1.6}));
 }
}
"""
        "var rel=exact>1e-9?Math.abs(sum-exact)/exact*100:0;"
        "if(o1)o1.textContent=(inEnglish?'Intervals n =  ':'分割数 n = ')+n;if(o2)o2.textContent=(inEnglish?'Sum Sₙ =  ':'离散近似和 Sₙ = ')+sum.toFixed(4);"
        "o3.textContent=(md==='riemann'?(inEnglish?'Integral 2/π ≈  ':'积分 2/π ≈ '):(inEnglish?'Volume V ≈  ':'体积 V ≈ '))+exact.toFixed(6);"
        "o4.textContent=(inEnglish?'Relative error ≈  ':'相对误差 ≈ ')+rel.toFixed(3)+'%';}"
        "function wireSeg(seg,setter){if(!seg)return;var btns=seg.querySelectorAll('button');for(var i=0;i<btns.length;i++){(function(bt){bt.addEventListener('click',function(){setter(bt.getAttribute('data-val')||bt.value);for(var j=0;j<btns.length;j++){btns[j].setAttribute('aria-pressed',btns[j]===bt?'true':'false');}upd();});})(btns[i]);}}"
        "wireSeg(sm,function(v){md=v;});wireSeg(sr,function(v){rl=v;});"
        "[sn,sc].forEach(function(el){if(el){el.addEventListener('input',upd);el.addEventListener('change',upd);}});"
        f"if(btn)btn.addEventListener('click',function(){{md='{mode}';rl='{rule}';if(sn)sn.value='{n_val}';if(sc)sc.value='{axis_i}';"
        "var pairs=[[sm,md],[sr,rl]];for(var k=0;k<pairs.length;k++){var g=pairs[k][0],val=pairs[k][1];if(g){var bs=g.querySelectorAll('button');for(var j=0;j<bs.length;j++)bs[j].setAttribute('aria-pressed',bs[j].getAttribute('data-val')===val?'true':'false');}}upd();});upd();})();"
    )
    return _doc(
        register="blueprint",
        title="黎曼和细分与旋转体垫圈/柱壳微元视图",
        subtitle="对比有向代数面积、偏置旋转轴下圆盘垫圈法与柱壳法微元公式",
        body_html=body,
        script_js=_bilingual_script(
            js,
            labels=["Intervals n", "Axis c"],
            texts={
                'head title, .kit-head h1': "Riemann sums, washers and shells",
                '.kit-sub': "Compare signed areas and two ways to compute volumes about a shifted axis.",
                '#ur-mode [data-val="riemann"]': "Riemann sum",
                '#ur-mode [data-val="washer"]': "Washers",
                '#ur-mode [data-val="shell"]': "Shells",
                '#ur-rule [data-val="left"]': "Left",
                '#ur-rule [data-val="mid"]': "Middle",
                '#ur-rule [data-val="right"]': "Right",
                '#ur-reset': "Reset",
                '#ur-n-r': "Intervals",
                '#ur-sn': "Sum Sₙ",
                '#ur-exact': "Integral I",
                '#ur-rel': "Relative error",
                'svg title': "Riemann sums, washers and cylindrical shells",
                'desc': "The left plot colors positive and negative areas separately. The right plot shows the geometry of the volume element.",
                '#ur-axlbl': "Axis",
                '#ur-steplbl': "Partition",
                '#ur-ztitle': "Volume element",
                'figcaption': "A definite integral counts area below the axis as negative. Rotate 0 ≤ x ≤ 1, x² ≤ y ≤ √x. Use perpendicular slices for washers and parallel strips for shells. Measure each radius from the axis.",
                'summary': "Show the reasoning",
                '.ve-cap > li': [
                    "Rectangles below the x-axis contribute negative terms to Sₙ. Here the signed area is smaller than the total geometric area.",
                    "A perpendicular slice gives dV = π(R²−r²) dx. Squaring the difference of the radii would give the wrong area.",
                    "A thin shell unrolls to length 2πR, height h and thickness dr. Where the axis cuts the region, take the union of height intervals at each radius to avoid double counting.",
                ],
            },
            aria={
                '#ur-mode': "Select a Riemann sum or volume element",
                '#ur-n': "Change the number of intervals",
                '#ur-rule': "Select the sample point",
                '#ur-c': "Shift the axis of revolution",
                '#ur-reset': "Reset the controls",
                'svg.ve-svg': "Signed rectangles and slices of a solid of revolution",
            },
        ),
    )


def _build_ucalc_double_int_polar(params: dict[str, Any]) -> str:
    region = _safe_str(params.get("region"), "ecc_circle")
    if region not in ("triangle", "parabola", "ecc_circle", "annulus"):
        region = "ecc_circle"
    scan = _safe_str(params.get("scan"), "polar")
    if scan not in ("x_type", "y_type", "polar"):
        scan = "polar"
    pos = _safe_float(params.get("pos"), 0.5, 0.0, 1.0)
    pos_i = int(round(pos * 100))
    seg_reg = _seg_group(
        "ud-reg",
        "选择二重积分区域形状",
        [("triangle", "三角形域"), ("parabola", "抛物线-直线"), ("ecc_circle", "偏心圆 2a·cosθ"), ("annulus", "第一象限圆环")],
        region,
    )
    seg_scan = _seg_group(
        "ud-scan",
        "选择积分次序或极坐标",
        [("x_type", "X-型竖条"), ("y_type", "Y-型横条"), ("polar", "极坐标射线")],
        scan,
    )
    body = f"""<section class="ctrl-bar">
  <label>积分域 <i>D</i>: {seg_reg}</label>
  <label>扫描次序: {seg_scan}</label>
  <label for="ud-pos">外层扫掠进度: <strong id="ud-pv">{pos:.2f}</strong>
    <input class="lk-slider" id="ud-pos" type="range" min="0" max="100" value="{pos_i}" aria-label="调整外层扫描坐标位置">
  </label>
  <button type="button" id="ud-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <div class="lk-kpi"><span>外层坐标</span><strong id="ud-k-out">θ = 0.00</strong></div>
  <div class="lk-kpi"><span>穿入 / 穿出</span><strong id="ud-k-lim">0 → 2a·cosθ</strong></div>
  <div class="lk-kpi"><span>雅可比因子</span><strong id="ud-k-jac">r (极坐标)</strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="二重积分换序穿入穿出与极坐标雅可比微元图">
      <title>二重积分穿线定限与极坐标雅可比因子</title>
      <desc>演示 X型/Y型/极坐标射线穿入与穿出边界，偏心圆 θ∈[-π/2,π/2] 与面积微元 r dr dθ</desc>
      {_defs_4layer("ud")}
      <rect x="0" y="0" width="640" height="400" fill="url(#ud-dots)"></rect>
      <line x1="56" y1="226" x2="366" y2="226" stroke="var(--border-bright,#8a8175)" stroke-width="1.6" marker-end="url(#ud-ah-txt)"></line>
      <line x1="176" y1="344" x2="176" y2="34" stroke="var(--border-bright,#8a8175)" stroke-width="1.6" marker-end="url(#ud-ah-txt)"></line>
      <g data-s="1">
        <path id="ud-dom" fill="url(#ud-g-acc)" stroke="var(--text,#1e1b18)" stroke-width="2.4" d="M176 226"></path>
        <text class="ts" id="ud-dnote" x="215" y="22" text-anchor="middle">积分域 D</text>
      </g>
      <g data-s="2">
        <line id="ud-ray" x1="176" y1="226" x2="334" y2="226" stroke="var(--info,#1e4e79)" stroke-width="2.8" marker-end="url(#ud-ah-info)"></line>
        <circle id="ud-in" cx="176" cy="226" r="6" fill="var(--ok,#1e6f43)" filter="url(#ud-glow)"></circle>
        <circle id="ud-out" cx="312" cy="226" r="6" fill="var(--accent,#b6572b)" filter="url(#ud-glow)"></circle>
        <text class="ve-el" id="ud-bnd" x="218" y="380" text-anchor="middle">穿入 → 穿出边界</text>
      </g>
      <g data-s="3">
        <rect x="394" y="54" width="222" height="278" rx="10" fill="var(--surface,#fff)" stroke="var(--border-bright,#8a8175)" stroke-width="1.6"></rect>
        <path id="ud-elem" fill="url(#ud-g-info)" stroke="var(--info,#1e4e79)" stroke-width="2.4" d="M460 156 L550 156 L550 228 L460 228 Z"></path>
        <text class="th" x="505" y="92" text-anchor="middle">面积微元放大</text>
        <text class="ts" id="ud-elbl1" x="505" y="272" text-anchor="middle">弧长 r·dθ × 径厚 dr</text>
        <text class="ve-el lk-var" id="ud-elbl2" x="505" y="304" text-anchor="middle">dσ = r dr dθ</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>二重积分定限口诀：<strong>后积先定限，限内画穿线，先交为下限，后交为上限</strong>；偏心圆 (<i>x</i> &minus; <i>a</i>)<sup>2</sup> + <i>y</i><sup>2</sup> &le; <i>a</i><sup>2</sup> 当 a &gt; 0 时位于右半平面 <i>&theta;</i> &isin; [&minus;&pi;/2, &pi;/2]。</figcaption>
  <ol class="ve-cap">
    <li>X-型区域沿竖直方向穿入下边界、穿出上边界；上下边界公式发生切换时，可在切换处分段。</li>
    <li>极坐标从原点射出射线，面积微元是曲边扇环，弧长带乘子 <i>r</i>，故必乘雅可比因子 <i>r</i> d<i>r</i> d&theta;。</li>
    <li>偏心圆 <i>r</i> = 2<i>a</i> cos&theta; 的 <i>&theta;</i> 范围切不可错写成 [0, 2&pi;] 或 [0, &pi;]，否则算出负半径。</li>
  </ol>
</figure>
<div class="readout">
  <span class="pill" id="ud-outer">外层坐标: θ = 0.00 rad</span>
  <span class="pill" id="ud-lo">穿入下限 = 0</span>
  <span class="pill" id="ud-hi">穿出上限 = 2a·cosθ</span>
  <span class="pill" id="ud-jac">雅可比因子 = r</span>
</div>"""
    js = (
        "(function(){var sr=document.getElementById('ud-reg'),ss=document.getElementById('ud-scan'),sp=document.getElementById('ud-pos'),"
        "pv=document.getElementById('ud-pv'),dom=document.getElementById('ud-dom'),dn=document.getElementById('ud-dnote'),"
        "ray=document.getElementById('ud-ray'),pin=document.getElementById('ud-in'),pout=document.getElementById('ud-out'),"
        "kout=document.getElementById('ud-k-out'),klim=document.getElementById('ud-k-lim'),kjac=document.getElementById('ud-k-jac'),"
        "bnd=document.getElementById('ud-bnd'),el=document.getElementById('ud-elem'),el1=document.getElementById('ud-elbl1'),"
        "el2=document.getElementById('ud-elbl2'),o1=document.getElementById('ud-outer'),o2=document.getElementById('ud-lo'),"
        "o3=document.getElementById('ud-hi'),o4=document.getElementById('ud-jac'),btn=document.getElementById('ud-reset'),rg="
        + _js_str(region)
        + ",scn="
        + _js_str(scan)
        + ";"
        "var ox=176,oy=226,sc=84;function px(x){return ox+x*sc;}function py(y){return oy-y*sc;}"
        "function sync(){if(sr)sr.querySelectorAll('button').forEach(function(b){b.setAttribute('aria-pressed',b.getAttribute('data-val')===rg?'true':'false');});"
        "if(ss)ss.querySelectorAll('button').forEach(function(b){b.setAttribute('aria-pressed',b.getAttribute('data-val')===scn?'true':'false');});}"
        "function upd(){var t=sp?(+sp.value)/100:0.5;"
        "if(pv)pv.textContent=t.toFixed(2);"
        r"""
var disk=rg==='ecc_circle',ring=rg==='annulus',triangle=rg==='triangle';
var vertical=scn==='x_type',polar=scn==='polar';
var pts=[];
function pt(x,y){pts.push((pts.length?'L':'M')+px(x).toFixed(2)+' '+py(y).toFixed(2));}
function arc(cx,r,a,b){
  for(var i=0;i<=160;i++){
    var theta=a+(b-a)*i/160;pt(cx+r*Math.cos(theta),r*Math.sin(theta));
  }
}
if(disk){
  arc(1,1,0,2*Math.PI);dn.textContent=(inEnglish?'Offset disk, a = 1, −π/2 ≤ θ ≤ π/2':'偏心圆，a = 1，极角从 −π/2 到 π/2');
}else if(ring){
  arc(0,2,0,Math.PI/2);arc(0,1,Math.PI/2,0);dn.textContent=(inEnglish?'Quarter annulus, 1 ≤ r ≤ 2':'第一象限扇环，1 ≤ r ≤ 2');
}else if(triangle){
  pt(0,0);pt(1,0);pt(1,1);dn.textContent=(inEnglish?'Triangle, 0 ≤ y ≤ x ≤ 1':'三角形，0 ≤ y ≤ x ≤ 1');
}else{
  for(var i=0;i<=100;i++){pt(i/100,i*i/10000);}
  dn.textContent=(inEnglish?'Line and parabola, x² ≤ y ≤ x':'直线与抛物线，x² ≤ y ≤ x');
}
dom.setAttribute('d',pts.join(' ')+' Z');
var x1,y1,x2,y2,outTxt,loTxt,hiTxt,lo=0,hi=0;
function root(z){return Math.sqrt(Math.max(z,0));}
if(polar){
  var th=disk?Math.PI*(t-.5):Math.PI*t/(ring?2:4);
  var cos=Math.cos(th),sin=Math.sin(th);
  lo=ring?1:0;loTxt='r = '+lo;
  hi=disk?2*cos:(ring?2:(triangle?1/cos:sin/(cos*cos)));
  hiTxt=disk?'2 cos θ':(ring?'2':(triangle?'sec θ':'tan θ sec θ'));
  x1=lo*cos;y1=lo*sin;x2=hi*cos;y2=hi*sin;
  outTxt='θ = '+th.toFixed(4)+' rad';
}else{
  var v=(disk||ring)?2*t:t;
  if(disk){
    if(!vertical)v-=1;
    var r=root(1-Math.pow(vertical?v-1:v,2));
    lo=vertical?-r:1-r;hi=vertical?r:1+r;
    loTxt=vertical?'−√(2x−x²)':'1−√(1−y²)';
    hiTxt=vertical?'√(2x−x²)':'1+√(1−y²)';
  }else if(ring){
    lo=root(1-v*v);hi=root(4-v*v);
    loTxt=v<1?(vertical?'√(1−x²)':'√(1−y²)'):'0';
    hiTxt=vertical?'√(4−x²)':'√(4−y²)';
  }else if(triangle){
    lo=vertical?0:v;hi=vertical?v:1;
    loTxt=vertical?'0':'y';hiTxt=vertical?'x':'1';
  }else{
    lo=vertical?v*v:v;hi=vertical?v:root(v);
    loTxt=vertical?'x²':'y';hiTxt=vertical?'x':'√y';
  }
  x1=vertical?v:lo;x2=vertical?v:hi;y1=vertical?lo:v;y2=vertical?hi:v;
  outTxt=(vertical?'x = ':'y = ')+v.toFixed(2);
}
var point=Math.abs(hi-lo)<1e-10;
ray.setAttribute('x1',px(x1));ray.setAttribute('y1',py(y1));
ray.setAttribute('x2',px(x2));ray.setAttribute('y2',py(y2));
pin.setAttribute('cx',px(x1));pin.setAttribute('cy',py(y1));
pout.setAttribute('cx',px(x2));pout.setAttribute('cy',py(y2));
pout.style.display=ray.style.display=point?'none':'inline';
bnd.textContent=point?(inEnglish?'Endpoints coincide, length 0':'边界相切或重合，此截段长度为零'):lo.toFixed(3)+' → '+hi.toFixed(3);
"""
        "if(el&&el1&&el2){if(scn==='polar'){el.setAttribute('d','M465 185.718 A80 80 0 0 1 545 185.718 L570 142.417 A130 130 0 0 0 440 142.417 Z');el1.textContent=(inEnglish?'Arc r dθ, width dr':'弧长 r·dθ × 径厚 dr');el2.textContent=(inEnglish?'dσ = r dr dθ':'dσ = r dr dθ (别漏 r!)');}"
        "else{el.setAttribute('d','M462 152 L546 152 L546 232 L462 232 Z');el1.textContent=(inEnglish?'Area dx × dy':'直角微元 dx × dy');el2.textContent='dσ = 1 · dx dy';}}"
        "if(kout)kout.textContent=outTxt;if(klim)klim.textContent=loTxt+' → '+hiTxt;if(kjac)kjac.textContent=scn==='polar'?(inEnglish?'r (polar)':'r (极坐标)'):(inEnglish?'1 (Cartesian)':'1 (直角)');"
        "if(o1)o1.textContent=outTxt;if(o2)o2.textContent=(inEnglish?'Lower bound =  ':'穿入下限: ')+loTxt;if(o3)o3.textContent=(inEnglish?'Upper bound =  ':'穿出上限: ')+hiTxt;"
        "if(o4)o4.textContent=(inEnglish?'Jacobian =  ':'雅可比因子 = ')+(scn==='polar'?(inEnglish?'r (polar)':'r (极坐标必乘)'):(inEnglish?'1 (Cartesian)':'1 (直角)'));}"
        "if(sr)sr.addEventListener('click',function(e){var b=e.target.closest('button');if(!b)return;rg=b.getAttribute('data-val')||'ecc_circle';sync();upd();});"
        "if(ss)ss.addEventListener('click',function(e){var b=e.target.closest('button');if(!b)return;scn=b.getAttribute('data-val')||'polar';sync();upd();});"
        "if(sp)sp.addEventListener('input',upd);"
        "if(btn)btn.addEventListener('click',function(){rg="
        + _js_str(region)
        + ";scn="
        + _js_str(scan)
        + ";if(sp)sp.value='"
        + str(pos_i)
        + "';sync();upd();});sync();upd();})();"
    )
    return _doc(
        register="blueprint",
        title="二重积分穿线定限与极坐标雅可比微元仪",
        subtitle="切换区域与 X型/Y型/极坐标扫描次序，实时定位穿入穿出上下限",
        body_html=body,
        script_js=_bilingual_script(
            js,
            labels=["Region D", "Sweep", "Outer variable"],
            texts={
                'head title, .kit-head h1': "Double integrals and the polar Jacobian",
                '.kit-sub': "Choose a region, then sweep a vertical line, horizontal line or polar ray to find the bounds.",
                '#ud-reg [data-val="triangle"]': "Triangle",
                '#ud-reg [data-val="parabola"]': "Parabola and line",
                '#ud-reg [data-val="ecc_circle"]': "Offset disk",
                '#ud-reg [data-val="annulus"]': "Quarter annulus",
                '#ud-scan [data-val="x_type"]': "Vertical",
                '#ud-scan [data-val="y_type"]': "Horizontal",
                '#ud-scan [data-val="polar"]': "Polar rays",
                '#ud-reset': "Reset",
                '.lk-kpi > span': [
                    "Outer variable",
                    "Entry / exit",
                    "Jacobian",
                ],
                '#ud-k-jac': "r (polar)",
                'svg title': "Bounds for double integrals",
                'desc': "Trace the entry and exit of each slice. The offset disk uses −π/2 ≤ θ ≤ π/2. The area element is r dr dθ.",
                '#ud-dnote': "Region D",
                '#ud-bnd': "Entry → exit",
                'text[x="505"][y="92"]': "Area element",
                '#ud-elbl1': "Arc r dθ, width dr",
                'figcaption': "Choose the outer bounds first. The first and last intersections of each slice give the inner bounds here. For a > 0 the disk (x−a)²+y² ≤ a² lies in the right half-plane, with −π/2 ≤ θ ≤ π/2.",
                'summary': "Show the reasoning",
                '.ve-cap > li': [
                    "A vertical slice enters at the lower boundary and leaves at the upper one. Split the integral where a boundary formula changes.",
                    "A polar ray starts at the origin. A thin sector has arc length r dθ and width dr, giving area r dr dθ.",
                    "For r = 2a cos θ with a > 0, use −π/2 ≤ θ ≤ π/2. Both [0, 2π] and [0, π] would include negative radii.",
                ],
                '#ud-outer': "Outer angle",
                '#ud-lo': "Lower bound",
                '#ud-hi': "Upper bound",
                '#ud-jac': "Jacobian",
            },
            aria={
                '#ud-reg': "Choose an integration region",
                '#ud-scan': "Choose the order or use polar coordinates",
                '#ud-pos': "Move the outer coordinate",
                '#ud-reset': "Reset the controls",
                'svg.ve-svg': "Switching the order of a double integral and finding the polar Jacobian",
            },
        ),
    )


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
    seg_surf = _seg_group("ug-surf", "选择二元曲面与等高线族", [("paraboloid", "椭圆抛物面"), ("saddle", "双曲马鞍面"), ("tangent_circle", "约束相切圆")], surface)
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
    <input id="ug-unnorm" type="checkbox"{' checked' if unnormalized else ''} aria-label="切换未单位化向量误区"> 未单位化 2eₗ 误区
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
        "btn=document.getElementById('ug-reset'),sf="
        + _js_str(surface)
        + ";"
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
                'head title, .kit-head h1': "Gradients and directional derivatives",
                '.kit-sub': "Rotate a unit vector to see how Dₑ f = |∇f|cos φ changes. Try a vector twice as long to check the effect of normalization.",
                '#ug-surf [data-val="paraboloid"]': "Elliptic paraboloid",
                '#ug-surf [data-val="saddle"]': "Saddle",
                '#ug-surf [data-val="tangent_circle"]': "Circle constraint",
                '#ug-reset': "Reset",
                '.lk-kpi > span': [
                    "Gradient ∇f",
                    "Angle φ",
                    "Derivative Dₑ f",
                ],
                'svg title': "Projecting the gradient onto a unit vector",
                'desc': "Rotate e to see Dₑ f = |∇f|cos φ. Using 2e doubles the dot product.",
                'text[x="503"][y="92"]': "Projection",
                '#ug-warn': "Unit vector ✓",
                'figcaption': "For a differentiable function, a nonzero gradient is normal to its level curve and points uphill most steeply. If ∇f = 0, every directional derivative is zero and there is no angle φ. The arrow shows direction only. Use a unit e in Dₑ f = ∇f · e.",
                'summary': "Show the reasoning",
                '.ve-cap > li': [
                    "For a nonzero gradient, φ = 0° gives the maximum |∇f|. The tangent direction at 90° gives zero.",
                    "When ∇f ≠ 0 the opposite direction, φ = 180°, gives the minimum −|∇f| and hence the steepest descent.",
                    "Using 2e directly gives twice the rate of change per unit distance.",
                ],
                '#ug-grad-r': "Gradient",
                '#ug-phi': "Angle",
                '#ug-df': "Directional derivative",
                '#ug-dev': "Normalization",
            },
            aria={
                '#ug-surf': "Select a surface and its level curves",
                '#ug-x0': "Change x₀",
                '#ug-y0': "Change y₀",
                '#ug-ang': "Change the direction angle α",
                '#ug-unnorm': "Compare the result without normalization",
                '#ug-reset': "Reset the controls",
                'svg.ve-svg': "Level curves, gradient and directional derivative",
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
        [("simply_conn", "单连通封闭"), ("gap_close", "缺口补线"), ("origin_hole", "奇点挖洞"), ("gauss_cap", "开口碗补盖")],
        scene,
    )
    body = f"""<section class="ctrl-bar">
  <label>拓扑场景: {seg_scene}</label>
  <label for="uh-eps">内洞半径 &epsilon;: <strong id="uh-ev">{eps:.2f}</strong>
    <input class="lk-slider" id="uh-eps" type="range" min="15" max="80" value="{eps_i}" aria-label="调整内洞半径 epsilon">
  </label>
  <label for="uh-cuts">
    <input id="uh-cuts" type="checkbox"{' checked' if show_cuts else ''} aria-label="切换显示正反割线抵消"> 显示正反割线抵消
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
                'head title, .kit-head h1': "Green’s theorem and the divergence theorem",
                '.kit-sub': "Compare a disk, an open arc, an annulus and an open bowl. Track each orientation and subtract any added boundary.",
                '#uh-scene [data-val="simply_conn"]': "Disk",
                '#uh-scene [data-val="gap_close"]': "Close the gap",
                '#uh-scene [data-val="origin_hole"]': "Exclude a pole",
                '#uh-scene [data-val="gauss_cap"]': "Cap the bowl",
                '#uh-reset': "Reset",
                '.lk-kpi > span': [
                    "Outer direction",
                    "Hole or closure",
                    "Circulation or flux",
                ],
                '#uh-k-o': "CCW",
                '#uh-k-i': "CW C_ε⁻",
                'svg title': "Cuts, holes and closing surfaces",
                'desc': "Keep the region on your left. The outer curve runs counterclockwise and the inner curve clockwise. The cut cancels and the outer circulation is 2π.",
                '#uh-stxt': "Pole (0,0)",
                '#uh-cuttxt': "Cuts cancel",
                'text[x="500"][y="96"]': "Boundary identity",
                '#uh-eq1': "Outer + inner",
                '#uh-eq3': "Independent of ε",
                'figcaption': "Use a positively oriented piecewise smooth closed boundary and a field continuously differentiable on a neighborhood of the closed region. Excise a singularity and reverse the inner orientation. Subtract the contribution of any segment or cap added to close the boundary.",
                'summary': "Show the reasoning",
                '.ve-cap > li': [
                    "In the plane the positive direction keeps the region on the left. Go counterclockwise outside and clockwise around a hole.",
                    "The two sides of the cut cover the same curve in opposite directions. Their integrals sum to zero.",
                    "F = (−y, x)/(x²+y²) has no value at the origin. On the annulus its curl vanishes. The outer circulation is 2π and the clockwise inner circulation is −2π.",
                ],
                '#uh-outer-r': "Outer curve CCW",
                '#uh-inner-r': "Inner curve CW",
                '#uh-int': "Curl integral",
                '#uh-total': "Outer circulation",
            },
            aria={
                '#uh-scene': "Choose a boundary for the integral",
                '#uh-eps': "Adjust the hole radius ε",
                '#uh-cuts': "Show cancellation along the cut",
                '#uh-reset': "Reset the controls",
                'svg.ve-svg': "Oriented boundaries for Green’s theorem and the divergence theorem",
            },
        ),
    )
