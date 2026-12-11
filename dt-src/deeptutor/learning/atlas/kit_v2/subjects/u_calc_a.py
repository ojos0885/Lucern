"""University Calculus Kit v2 interactive template builders — Part A (6 templates)."""

from __future__ import annotations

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
      <line x1="222" y1="364" x2="222" y2="32" stroke="var(--border-bright,#8a8175)" stroke-width="1.6" marker-end="url(#ue-ah-txt)"></line>
      <g data-s="1">
        <rect id="ue-eband" x="64" y="129" width="520" height="62" fill="url(#ue-g-acc)"></rect>
        <line x1="64" y1="160" x2="584" y2="160" stroke="var(--text-2,#4c463f)" stroke-dasharray="5 4" stroke-width="1.4"></line>
        <text class="ts" x="72" y="154">L=2</text>
        <text class="ts lk-var" id="ue-lp" x="72" y="156">L+ε</text>
        <text class="ts lk-var" id="ue-lm" x="72" y="232">L-ε</text>
      </g>
      <g data-s="2">
        <rect id="ue-dband" x="266" y="38" width="88" height="298" fill="url(#ue-g-info)" stroke="var(--info,#1e4e79)" stroke-dasharray="5 3" stroke-width="1.4"></rect>
        <line x1="310" y1="38" x2="310" y2="336" stroke="var(--border-bright,#8a8175)" stroke-dasharray="3 3" stroke-width="1.2"></line>
        <text class="ts" x="298" y="362">x<tspan dy="0.25em" font-size="0.72em">0</tspan><tspan dy="-0.25em">=1</tspan></text>
        <text class="th" id="ue-dtag" x="134" y="54" text-anchor="middle">去心带 0&lt;|x-1|&lt;δ</text>
      </g>
      <g data-s="3">
        <path id="ue-cL" fill="none" stroke="var(--text,#1e1b18)" stroke-width="2.6" d="M132 276 L306 188"></path>
        <path id="ue-cR" fill="none" stroke="var(--text,#1e1b18)" stroke-width="2.6" d="M314 188 L522 86"></path>
        <path id="ue-inL" fill="none" stroke="var(--ok,#1e6f43)" stroke-width="4" d="M266 210 L306 188"></path>
        <path id="ue-inR" fill="none" stroke="var(--ok,#1e6f43)" stroke-width="4" d="M314 188 L354 166"></path>
        <circle id="ue-hole" cx="310" cy="188" r="6" fill="var(--surface,#fff)" stroke="var(--accent,#b6572b)" stroke-width="2.6" filter="url(#ue-glow)"></circle>
        <circle id="ue-dot" cx="310" cy="100" r="6" fill="var(--accent,#b6572b)" filter="url(#ue-glow)"></circle>
        <text class="ve-el" id="ue-st-svg" x="134" y="82" text-anchor="middle">判定: 落入误差带 ✓</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>&epsilon;&ndash;&delta; 量词顺序是<strong>先任意给定 &epsilon; &gt; 0，再找依赖于 &epsilon; 的 &delta;(&epsilon;)</strong>；去心条件 0 &lt; |<i>x</i> &minus; <i>x</i><sub>0</sub>| &lt; &delta; 表明极限与 <i>f</i>(<i>x</i><sub>0</sub>) 值无关。</figcaption>
  <ol class="ve-cap">
    <li>水平带 <i>L</i> &plusmn; &epsilon; 由挑战者先锁定，控制半径 &delta; 必须使去心带内图像全部落入该水平带。</li>
    <li>可去间断点处 <i>f</i>(<i>x</i><sub>0</sub>) 被改到高位圆点，但空心去心邻域内函数值仍趋于 <i>L</i>，极限照常存在。</li>
    <li>跳跃间断左右差为 1.0，一旦 &epsilon; &lt; 0.5 无论如何缩小 &delta; 都会冲出误差带，故极限不存在。</li>
  </ol>
</figure>
<div class="readout">
  <span class="pill" id="ue-eps-r">当前 ε = {eps:.2f}</span>
  <span class="pill" id="ue-dstar">理论最大 δ*(ε) = {min(0.80, eps / 0.8):.2f}</span>
  <span class="pill" id="ue-dev">去心带内最大偏差 = {0.8 * delta:.2f}</span>
  <span class="pill" id="ue-status">状态: 满足极限误差带</span>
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
        "function px(x){return 310+(x-1)*88;}function py(y){return 336-y*88;}"
        "function upd(){var e=se?(+se.value)/100:0.35,d=sd?(+sd.value)/100:0.25;"
        "if(ev)ev.textContent=e.toFixed(2);if(dv)dv.textContent=d.toFixed(2);"
        "if(ke)ke.textContent=e.toFixed(2);if(kd)kd.textContent=d.toFixed(2);"
        "var yTop=py(2+e),yBot=py(2-e);if(eb){eb.setAttribute('y',yTop.toFixed(1));eb.setAttribute('height',Math.max(4,yBot-yTop).toFixed(1));}"
        "if(lp)lp.setAttribute('y',(yTop-6).toFixed(1));if(lm)lm.setAttribute('y',(yBot+16).toFixed(1));"
        "var xL=px(1-d),xR=px(1+d);if(db){db.setAttribute('x',xL.toFixed(1));db.setAttribute('width',Math.max(6,xR-xL).toFixed(1));}"
        "var fL,fR,dStarTxt,maxDev;if(fm==='linear'){fL=function(x){return x+1;};fR=fL;maxDev=d;dStarTxt=Math.min(0.8,e).toFixed(2);"
        "}else if(fm==='removable'){fL=function(x){return 2+0.8*(x-1);};fR=fL;maxDev=0.8*d;dStarTxt=Math.min(0.8,e/0.8).toFixed(2);"
        "}else{fL=function(x){return 1.5+0.3*(x-1);};fR=function(x){return 2.5+0.3*(x-1);};maxDev=0.5+0.3*d;dStarTxt=e>0.5?'可选':'无解';}"
        "var ok=maxDev<=e+1e-9;var col=ok?'var(--ok,#1e6f43)':'var(--risk,#b83227)';"
        "if(cL)cL.setAttribute('d','M'+px(-0.2).toFixed(1)+' '+py(fL(-0.2)).toFixed(1)+' L'+px(0.98).toFixed(1)+' '+py(fL(0.98)).toFixed(1));"
        "if(cR)cR.setAttribute('d','M'+px(1.02).toFixed(1)+' '+py(fR(1.02)).toFixed(1)+' L'+px(2.2).toFixed(1)+' '+py(fR(2.2)).toFixed(1));"
        "if(inL){inL.setAttribute('d','M'+px(1-d).toFixed(1)+' '+py(fL(1-d)).toFixed(1)+' L'+px(0.98).toFixed(1)+' '+py(fL(0.98)).toFixed(1));inL.setAttribute('stroke',col);}"
        "if(inR){inR.setAttribute('d','M'+px(1.02).toFixed(1)+' '+py(fR(1.02)).toFixed(1)+' L'+px(1+d).toFixed(1)+' '+py(fR(1+d)).toFixed(1));inR.setAttribute('stroke',col);}"
        "if(hl&&dt){if(fm==='linear'){hl.style.display='none';dt.setAttribute('cy',py(2).toFixed(1));}"
        "else if(fm==='removable'){hl.style.display='inline';hl.setAttribute('cy',py(2).toFixed(1));dt.setAttribute('cy',py(3.2).toFixed(1));}"
        "else{hl.style.display='inline';hl.setAttribute('cy',py(1.5).toFixed(1));dt.setAttribute('cy',py(2.5).toFixed(1));}}"
        "if(ss){ss.textContent=ok?'判定: 落入误差带 ✓':'判定: 冲出误差带 ✗';ss.setAttribute('fill',col);}"
        "if(ks)ks.textContent=ok?'落入误差带 ✓':'冲出误差带 ✗';"
        "if(o1)o1.textContent='当前 ε = '+e.toFixed(2);if(o2)o2.textContent='理论最大 δ*(ε) = '+dStarTxt;"
        "if(o3)o3.textContent='去心带内最大偏差 = '+maxDev.toFixed(2);"
        "if(o4)o4.textContent=ok?'状态: 满足误差带':'状态: 冲出误差带 ('+(fm==='jump'&&e<0.5?'跳跃无解':'需缩小 δ')+')';}"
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
        script_js=js,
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
  <div class="lk-kpi"><span>相消阶数判定</span><strong id="ut-k-c">阶数充足</strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="泰勒多项式逼近与加减相消阶次检验图">
      <title>泰勒高阶逼近、收敛壁垒与相消阶数判定</title>
      <desc>对比原函数 f(x)、1阶切线与 n 阶泰勒多项式 Tn(x) 的残差带 |Rn(x)|</desc>
      {_defs_4layer("ut")}
      <rect x="0" y="0" width="640" height="400" fill="url(#ut-dots)"></rect>
      <line x1="56" y1="236" x2="584" y2="236" stroke="var(--border-bright,#8a8175)" stroke-width="1.6" marker-end="url(#ut-ah-txt)"></line>
      <line x1="320" y1="364" x2="320" y2="88" stroke="var(--border-bright,#8a8175)" stroke-width="1.6" marker-end="url(#ut-ah-txt)"></line>
      <g data-s="1">
        <path id="ut-fx" fill="none" stroke="var(--text,#1e1b18)" stroke-width="2.8" d="M80 236"></path>
        <path id="ut-t1" fill="none" stroke="var(--info,#1e4e79)" stroke-dasharray="6 4" stroke-width="2" d="M80 236"></path>
        <text class="t" x="56" y="34">f(x) 与切线 T<tspan dy="0.25em" font-size="0.72em">1</tspan></text>
      </g>
      <g data-s="2">
        <polygon id="ut-res" fill="url(#ut-g-acc)" points=""></polygon>
        <path id="ut-tn" fill="none" stroke="var(--accent,#b6572b)" stroke-width="3" d="M80 236"></path>
        <line id="ut-wallL" x1="250" y1="92" x2="250" y2="354" stroke="var(--risk,#b83227)" stroke-dasharray="5 4" stroke-width="1.8" style="display:none"></line>
        <line id="ut-wallR" x1="390" y1="92" x2="390" y2="354" stroke="var(--risk,#b83227)" stroke-dasharray="5 4" stroke-width="1.8" style="display:none"></line>
        <text class="ve-el" id="ut-wtxt" x="584" y="34" text-anchor="end">T<tspan dy="0.25em" font-size="0.72em">n</tspan><tspan dy="-0.25em">(x) 与 |R</tspan><tspan dy="0.25em" font-size="0.72em">n</tspan><tspan dy="-0.25em">|</tspan></text>
      </g>
      <g data-s="3">
        <line id="ut-gap" x1="398" y1="236" x2="398" y2="236" stroke="var(--ok,#1e6f43)" stroke-width="3.6"></line>
        <circle id="ut-ptf" cx="398" cy="236" r="6" fill="var(--text,#1e1b18)" filter="url(#ut-glow)"></circle>
        <circle id="ut-ptn" cx="398" cy="236" r="6" fill="var(--accent,#b6572b)" filter="url(#ut-glow)"></circle>
        <text class="th" id="ut-ztxt" x="584" y="64" style="text-anchor:end">x-sin x 需保留 x<tspan dy="-0.35em" font-size="0.72em">3</tspan><tspan dy="0.35em">/6</tspan></text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>局部多项式近似 <i>f</i>(<i>x</i>) = <i>T<sub>n</sub></i>(<i>x</i>) + <i>o</i>(<i>x<sup>n</sup></i>)：乘除可用 1 阶等价，<strong>加减一旦抵消首项必须展到非零主部</strong>。</figcaption>
  <ol class="ve-cap">
    <li>一阶切线仅在 <i>x</i> = 0 极小邻域贴合，阶数 <i>n</i> 升高显著拓宽逼近区间并压低残差带。</li>
    <li>ln(1 + <i>x</i>) 的麦克劳林级数受奇点限制仅在 (&minus;1, 1] 收敛，超出右墙 <i>x</i> = 1 后多项式发散。</li>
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
        "if(f==='exp')return Math.exp(x);return Math.log(1+Math.max(-0.92,x));}"
        "function taylorF(f,n,x){var s=0;if(f==='sin'){for(var k=1;k<=n;k+=2){var sg=((k-1)/2)%2===0?1:-1;s+=sg*Math.pow(x,k)/fact(k);}}"
        "else if(f==='cos'){for(var k=0;k<=n;k+=2){var sg=(k/2)%2===0?1:-1;s+=sg*Math.pow(x,k)/fact(k);}}"
        "else if(f==='exp'){for(var k=0;k<=n;k++)s+=Math.pow(x,k)/fact(k);}"
        "else{for(var k=1;k<=n;k++){var sg=k%2===1?1:-1;s+=sg*Math.pow(x,k)/k;}}return s;}"
        "function polyName(f,n){var sp={1:'¹',2:'²',3:'³',4:'⁴',5:'⁵',6:'⁶',7:'⁷'};"
        "if(f==='sin')return 'x'+(n>=3?'-x³/6':'')+(n>=5?'+x⁵/120':'')+(n>=7?'-x⁷/5040':'');"
        "if(f==='cos')return '1'+(n>=2?'-x²/2':'')+(n>=4?'+x⁴/24':'')+(n>=6?'-x⁶/720':'');"
        "if(f==='exp')return '1+x'+(n>=2?'+x²/2':'')+(n>=3?'+...+x'+(sp[n]||String(n))+'/'+n+'!':'');"
        "return 'x'+(n>=2?'-x²/2':'')+(n>=3?'+x³/3':'')+(n>=4?'-...':'');}"
        "function upd(){var n=sn?(+sn.value):3,x0=sx?(+sx.value)/100:0.8,zm=sz?sz.checked:false;"
        "if(fn==='ln1p'&&x0<-0.88)x0=-0.88;"
        "if(nv)nv.textContent=String(n);if(xv)xv.textContent=x0.toFixed(2);"
        "var ox=320,oy=236,scX=66,scY=66,fPts=[],t1Pts=[],tnPts=[],topP=[],botP=[];"
        "for(var i=0;i<=80;i++){var x=-2.4+4.8*i/80,px=ox+x*scX;"
        "var skip=(fn==='ln1p'&&x<=-0.92);if(!skip){var fv=trueF(fn,x),fy=Math.max(92,Math.min(372,oy-fv*scY));"
        "fPts.push((fPts.length===0?'M':'L')+px.toFixed(1)+' '+fy.toFixed(1));"
        "var v1=taylorF(fn,1,x),y1=Math.max(92,Math.min(372,oy-v1*scY));"
        "t1Pts.push((t1Pts.length===0?'M':'L')+px.toFixed(1)+' '+y1.toFixed(1));}"
        "var vn=taylorF(fn,n,x),yn=Math.max(92,Math.min(372,oy-vn*scY));"
        "tnPts.push((tnPts.length===0?'M':'L')+px.toFixed(1)+' '+yn.toFixed(1));"
        "if(!skip){topP.push(px.toFixed(1)+','+Math.max(92,Math.min(372,oy-trueF(fn,x)*scY)).toFixed(1));"
        "botP.unshift(px.toFixed(1)+','+yn.toFixed(1));}}"
        "if(pf)pf.setAttribute('d',fPts.join(' '));if(pt1)pt1.setAttribute('d',t1Pts.join(' '));"
        "if(ptn)ptn.setAttribute('d',tnPts.join(' '));if(res)res.setAttribute('points',topP.concat(botP).join(' '));"
        "if(wL&&wR){var showW=(fn==='ln1p');wL.style.display=showW?'inline':'none';wR.style.display=showW?'inline':'none';}"
        "if(wt)wt.textContent=fn==='ln1p'?'收敛壁垒 x = ±1':'T_'+n+'(x) 与 |R_'+n+'|';"
        "var fv0=trueF(fn,x0),tv0=taylorF(fn,n,x0),err=Math.abs(fv0-tv0),px0=ox+x0*scX,"
        "pyF=Math.max(92,Math.min(368,oy-fv0*scY)),pyT=Math.max(92,Math.min(368,oy-tv0*scY));"
        "if(pfp){pfp.setAttribute('cx',px0.toFixed(1));pfp.setAttribute('cy',pyF.toFixed(1));}"
        "if(pnp){pnp.setAttribute('cx',px0.toFixed(1));pnp.setAttribute('cy',pyT.toFixed(1));}"
        "if(gap){gap.setAttribute('x1',px0.toFixed(1));gap.setAttribute('x2',px0.toFixed(1));gap.setAttribute('y1',pyF.toFixed(1));gap.setAttribute('y2',pyT.toFixed(1));}"
        "if(zt){if(zm){zt.textContent=n<3?'n='+n+': 相消漏主部 → 假0!':'n='+n+': 捕得 x³/6 → 1/6 ✓';"
        "zt.setAttribute('fill',n<3?'var(--risk,#b83227)':'var(--ok,#1e6f43)');}else{zt.textContent='x0='+x0.toFixed(2)+' 误差='+err.toFixed(3);zt.setAttribute('fill','var(--accent,#b6572b)');}}"
        "if(kn)kn.textContent=String(n);if(ke)ke.textContent=err.toFixed(4);if(kc)kc.textContent=n<3&&fn==='sin'?'不足 (漏x³/6)':'充足 (留主部)';"
        "if(o1)o1.textContent='阶数 n = '+n;if(o2)o2.textContent='展开: '+polyName(fn,n);"
        "if(o3)o3.textContent='绝对误差 |Rₙ(x₀)| = '+err.toFixed(4);"
        "if(o4)o4.textContent='相消判定: '+(n<3&&fn==='sin'?'阶数不足 (会漏 x³/6)':'安全 (保留主部)');}"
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
        script_js=js,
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
    <input id="ur-n" class="lk-slider" type="range" min="4" max="64" step="4" value="{n_val}" aria-label="调整分割数 n">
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
        <line x1="76" y1="352" x2="76" y2="42" stroke="var(--border-bright)" stroke-width="1.4" marker-end="url(#urr3-ah-txt)"/>
        <line id="ur-axis" x1="48" y1="240" x2="386" y2="240" stroke="var(--accent)" stroke-dasharray="5 3" stroke-width="1.8"/>
        <path id="ur-c1" fill="none" stroke="var(--text)" stroke-width="2.3" d="M76 240"/>
        <path id="ur-c2" fill="none" stroke="var(--info)" stroke-width="2" d=""/>
        <text class="ts lk-halo" id="ur-axlbl" x="218" y="378" text-anchor="middle">轴线</text>
      </g>
      <g data-s="2">
        <g id="ur-elems"></g>
        <text class="th lk-halo" id="ur-steplbl" x="220" y="34">n=8 等分细分</text>
      </g>
      <g data-s="3">
        <rect x="406" y="36" width="210" height="328" rx="8" fill="var(--bg)" fill-opacity="0.58" stroke="var(--border-bright)" stroke-width="1.4"/>
        <text class="th lk-halo" id="ur-ztitle" x="511" y="66" text-anchor="middle">典型微元伪 3D 透视</text>
        <g id="ur-zoom"></g>
        <text class="ve-el lk-halo" id="ur-zform" x="511" y="338" text-anchor="middle">dA = f(ξ) dx</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>定积分是<strong>带符号的代数面积</strong>（<i class="lk-var">x</i> 轴下方为负）；求旋转体体积须据微元垂直/平行于轴选垫圈法或柱壳法，偏置轴需加距离 |<i class="lk-var">x</i> &minus; <i class="lk-var">c</i>|。</figcaption>
  <ol class="ve-cap">
    <li>黎曼和 <i class="lk-var">S<sub>n</sub></i> 中，在 <i class="lk-var">x</i> 轴下方的矩形贡献负值，故净积分小于总几何面积。</li>
    <li>垂直于旋转轴切片得圆盘/垫圈微元 d<i class="lk-var">V</i> = &pi;(<i class="lk-var">R</i><sup>2</sup> &minus; <i class="lk-var">r</i><sup>2</sup>) d<i class="lk-var">x</i>，<strong>不可错写成 &pi;(<i class="lk-var">R</i> &minus; <i class="lk-var">r</i>)<sup>2</sup></strong>。</li>
    <li>平行于旋转轴套筒得柱壳微元，展开为长 2&pi;<i class="lk-var">R</i>、高 <i class="lk-var">h</i>、厚 d<i class="lk-var">x</i> 的薄矩形。</li>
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
        "if(md==='riemann'){var ox=76,oy=240,scX=96,scY=96;"
        "for(var i=0;i<=60;i++){var x=3*i/60,y=Math.sin(Math.PI*x/2);pts1.push((i===0?'M':'L')+(ox+x*scX).toFixed(1)+' '+(oy-y*scY).toFixed(1));}"
        "if(c1)c1.setAttribute('d',pts1.join(' '));if(c2)c2.setAttribute('d','');"
        "if(ax){ax.setAttribute('x1','48');ax.setAttribute('y1','240');ax.setAttribute('x2','386');ax.setAttribute('y2','240');}"
        "if(al)al.textContent='x 轴上方钴蓝(+), 下方朱砂(-)';"
        "var dx=3/n,off=(rl==='left'?0:(rl==='mid'?0.5:1));"
        "for(var k=0;k<n;k++){var xi=(k+off)*dx,yv=Math.sin(Math.PI*xi/2);sum+=yv*dx;"
        "var rx=ox+k*dx*scX,rw=Math.max(1.5,dx*scX-0.8),rh=Math.abs(yv)*scY,ry=yv>=0?oy-rh:oy;"
        "if(els)els.appendChild(mk('rect',{x:rx.toFixed(1),y:ry.toFixed(1),width:rw.toFixed(1),height:rh.toFixed(1),"
        "fill:yv>=0?'var(--info)':'var(--risk)','fill-opacity':'0.38',stroke:yv>=0?'var(--info)':'var(--risk)','stroke-width':'0.9'}));}"
        "exact=2/Math.PI;if(sl)sl.textContent='黎曼和 n='+n+' ('+rl+')';if(zt)zt.textContent='正负面积抵消';if(zf)zf.textContent='S_n = '+sum.toFixed(3);"
        "if(zm){zm.appendChild(mk('rect',{x:'452',y:'120',width:'46',height:'105',rx:'4',fill:'url(#urr3-g-info)',stroke:'var(--info)','stroke-width':'1.6'}));"
        "zm.appendChild(mk('rect',{x:'524',y:'190',width:'46',height:'68',rx:'4',fill:'url(#urr3-g-risk)',stroke:'var(--risk)','stroke-width':'1.6'}));}"
        "}else{var ox=76,oy=240,scX=96,scY=96;"
        "for(var i=0;i<=50;i++){var x=i/50,yT=Math.sqrt(x),yB=x*x;"
        "pts1.push((i===0?'M':'L')+(ox+x*scX).toFixed(1)+' '+(oy-yT*scY).toFixed(1));"
        "pts2.push((i===0?'M':'L')+(ox+x*scX).toFixed(1)+' '+(oy-yB*scY).toFixed(1));}"
        "if(c1)c1.setAttribute('d',pts1.join(' '));if(c2)c2.setAttribute('d',pts2.join(' '));"
        "if(md==='washer'){var ay=Math.max(48,Math.min(346,oy-c*scY));"
        "if(ax){ax.setAttribute('x1','56');ax.setAttribute('y1',ay.toFixed(1));ax.setAttribute('x2','380');ax.setAttribute('y2',ay.toFixed(1));}"
        "if(al)al.textContent='水平轴 y = '+c.toFixed(1)+(c>0&&c<1?' (穿过区域!)':'');"
        "var dx=1/n,off=(rl==='left'?0:(rl==='mid'?0.5:1));"
        "for(var k=0;k<n;k++){var xi=(k+off)*dx,rOut=Math.max(Math.abs(Math.sqrt(xi)-c),Math.abs(xi*xi-c)),rIn=Math.min(Math.abs(Math.sqrt(xi)-c),Math.abs(xi*xi-c));"
        "if(c>xi*xi&&c<Math.sqrt(xi))rIn=0;sum+=Math.PI*(rOut*rOut-rIn*rIn)*dx;"
        "var px=ox+xi*scX,py1=oy-Math.sqrt(xi)*scY,py2=oy-(xi*xi)*scY;"
        "if(els)els.appendChild(mk('rect',{x:(px-dx*scX*0.35).toFixed(1),y:py1.toFixed(1),width:Math.max(1.5,dx*scX*0.7).toFixed(1),height:Math.max(1,py2-py1).toFixed(1),"
        "fill:'var(--accent)','fill-opacity':'0.36',stroke:'var(--accent)','stroke-width':'0.9'}));}"
        "var sumEx=0;for(var j=0;j<400;j++){var xj=(j+0.5)/400,ro=Math.max(Math.abs(Math.sqrt(xj)-c),Math.abs(xj*xj-c)),ri=(c>xj*xj&&c<Math.sqrt(xj))?0:Math.min(Math.abs(Math.sqrt(xj)-c),Math.abs(xj*xj-c));sumEx+=Math.PI*(ro*ro-ri*ri)/400;}exact=sumEx;"
        "if(sl)sl.textContent='垫圈法 n='+n+' 绕 y='+c.toFixed(1);if(zt)zt.textContent='等轴透视垫圈 dx';if(zf)zf.textContent='dV = π(R² - r²) dx';"
        "if(zm){zm.appendChild(mk('ellipse',{cx:'518',cy:'196',rx:'36',ry:'68',fill:'url(#urr3-g-acc)',stroke:'var(--accent)','stroke-width':'2'}));"
        "zm.appendChild(mk('ellipse',{cx:'506',cy:'196',rx:'36',ry:'68',fill:'var(--accent-dim)','fill-opacity':'0.65',stroke:'var(--accent)','stroke-width':'2'}));"
        "zm.appendChild(mk('ellipse',{cx:'506',cy:'196',rx:'17',ry:'32',fill:'var(--surface)',stroke:'var(--text-2)','stroke-width':'1.6'}));}"
        "}else{var axX=Math.max(48,Math.min(380,ox+c*scX)),ovl=(c>0&&c<1);"
        "if(ax){ax.setAttribute('x1',axX.toFixed(1));ax.setAttribute('y1','44');ax.setAttribute('x2',axX.toFixed(1));ax.setAttribute('y2','346');}"
        "if(al)al.textContent='竖直轴 x = '+c.toFixed(1)+(ovl?' (自重叠! 柱壳重复计体)':(ox+c*scX<48?' (左界外)':''));"
        "var dx=1/n,off=(rl==='left'?0:(rl==='mid'?0.5:1));"
        "for(var k=0;k<n;k++){var xi=(k+off)*dx,h=Math.sqrt(xi)-xi*xi,rad=Math.abs(xi-c);sum+=2*Math.PI*rad*h*dx;"
        "var px=ox+xi*scX,py1=oy-Math.sqrt(xi)*scY,py2=oy-(xi*xi)*scY;"
        "if(els)els.appendChild(mk('rect',{x:(px-dx*scX*0.35).toFixed(1),y:py1.toFixed(1),width:Math.max(1.5,dx*scX*0.7).toFixed(1),height:Math.max(1,py2-py1).toFixed(1),"
        "fill:ovl?'var(--warn)':'var(--info)','fill-opacity':'0.36',stroke:ovl?'var(--warn)':'var(--info)','stroke-width':'0.9'}));}"
        "var sumEx=0;for(var j=0;j<400;j++){var yj=(j+0.5)/400,xL=yj*yj,xR=Math.sqrt(yj);"
        "var ro=Math.max(Math.abs(xL-c),Math.abs(xR-c)),ri=(c>=xL&&c<=xR)?0:Math.min(Math.abs(xL-c),Math.abs(xR-c));"
        "sumEx+=Math.PI*(ro*ro-ri*ri)/400;}exact=sumEx;"
        "if(sl)sl.textContent='柱壳法 n='+n+' 绕 x='+c.toFixed(1);if(zt)zt.textContent=ovl?'⚠ 柱壳自重叠 (并集真值)':'展开柱壳 2πRh·dx';if(zf)zf.textContent=ovl?'真实并集 V='+exact.toFixed(3):'dV = 2π|x-c|·h·dx';"
        "if(zm){zm.appendChild(mk('ellipse',{cx:'511',cy:'126',rx:'48',ry:'16',fill:'none',stroke:'var(--info)','stroke-width':'1.8'}));"
        "zm.appendChild(mk('rect',{x:'463',y:'126',width:'96',height:'100',fill:'url(#urr3-g-info)',stroke:'var(--info)','stroke-width':'1.8'}));"
        "zm.appendChild(mk('ellipse',{cx:'511',cy:'226',rx:'48',ry:'16',fill:'url(#urr3-g-info)',stroke:'var(--info)','stroke-width':'1.8'}));}}}"
        "var rel=exact>1e-9?Math.abs(sum-exact)/exact*100:0;"
        "if(o1)o1.textContent='分割数 n = '+n;if(o2)o2.textContent='离散近似和 Sₙ = '+sum.toFixed(4);"
        "if(o3)o3.textContent=(md==='shell'&&c>0&&c<1?'真实并集体积 V = ':'精确积分 I = ')+exact.toFixed(4);"
        "if(o4)o4.textContent=(md==='shell'&&c>0&&c<1?'⚠ 自重叠多计 +':'相对误差 = ')+rel.toFixed(2)+'%';}"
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
        script_js=js,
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
      <line x1="176" y1="364" x2="176" y2="34" stroke="var(--border-bright,#8a8175)" stroke-width="1.6" marker-end="url(#ud-ah-txt)"></line>
      <g data-s="1">
        <path id="ud-dom" fill="url(#ud-g-acc)" stroke="var(--text,#1e1b18)" stroke-width="2.4" d="M176 226"></path>
        <text class="ts" id="ud-dnote" x="224" y="54">积分域 D</text>
      </g>
      <g data-s="2">
        <line id="ud-ray" x1="176" y1="226" x2="334" y2="226" stroke="var(--info,#1e4e79)" stroke-width="2.8" marker-end="url(#ud-ah-info)"></line>
        <circle id="ud-in" cx="176" cy="226" r="6" fill="var(--ok,#1e6f43)" filter="url(#ud-glow)"></circle>
        <circle id="ud-out" cx="312" cy="226" r="6" fill="var(--accent,#b6572b)" filter="url(#ud-glow)"></circle>
        <text class="ve-el" id="ud-bnd" x="218" y="372" text-anchor="middle">穿入 → 穿出边界</text>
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
  <figcaption><span class="fig-n"></span>二重积分定限口诀：<strong>后积先定限，限内画穿线，先交为下限，后交为上限</strong>；偏心圆 (<i>x</i> &minus; <i>a</i>)<sup>2</sup> + <i>y</i><sup>2</sup> &le; <i>a</i><sup>2</sup> 仅占右半平面 <i>&theta;</i> &isin; [&minus;&pi;/2, &pi;/2]。</figcaption>
  <ol class="ve-cap">
    <li>X-型区域沿竖直方向穿入下边界、穿出上边界；一旦上下边界公式切换则必须分域为 <i>D</i><sub>1</sub> + <i>D</i><sub>2</sub>。</li>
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
        "var ox=176,oy=226,sc=96;function px(x){return ox+x*sc;}function py(y){return oy-y*sc;}"
        "function sync(){if(sr)sr.querySelectorAll('button').forEach(function(b){b.setAttribute('aria-pressed',b.getAttribute('data-val')===rg?'true':'false');});"
        "if(ss)ss.querySelectorAll('button').forEach(function(b){b.setAttribute('aria-pressed',b.getAttribute('data-val')===scn?'true':'false');});}"
        "function upd(){var t=sp?(+sp.value)/100:0.5;"
        "if(pv)pv.textContent=t.toFixed(2);"
        "var dPath='';if(rg==='triangle'){dPath='M'+px(0)+' '+py(0)+' L'+px(1.2)+' '+py(0)+' L'+px(1.2)+' '+py(1.2)+' Z';if(dn)dn.textContent='三角形 0≤y≤x≤1';}"
        "else if(rg==='parabola'){var pts=['M'+px(0)+' '+py(0)];for(var i=1;i<=30;i++){var x=i/30;pts.push('L'+px(x*1.2).toFixed(1)+' '+py(x*x*1.2).toFixed(1));}pts.push('Z');dPath=pts.join(' ');if(dn)dn.textContent='抛物线 x²≤y≤x';}"
        "else if(rg==='ecc_circle'){var pts=[];for(var i=0;i<=60;i++){var th=-Math.PI/2+Math.PI*i/60,r=1.8*Math.cos(th);pts.push((i===0?'M':'L')+px(r*Math.cos(th)).toFixed(1)+' '+py(r*Math.sin(th)).toFixed(1));}pts.push('Z');dPath=pts.join(' ');if(dn)dn.textContent='偏心圆 θ∈[-π/2,π/2]';}"
        "else{var pts=[];for(var i=0;i<=30;i++){var th=Math.PI/2*i/30;pts.push((i===0?'M':'L')+px(1.6*Math.cos(th)).toFixed(1)+' '+py(1.6*Math.sin(th)).toFixed(1));}"
        "for(var i=30;i>=0;i--){var th=Math.PI/2*i/30;pts.push('L'+px(0.8*Math.cos(th)).toFixed(1)+' '+py(0.8*Math.sin(th)).toFixed(1));}pts.push('Z');dPath=pts.join(' ');if(dn)dn.textContent='第一象限圆环 1≤r≤2';}"
        "if(dom)dom.setAttribute('d',dPath);"
        "var x1=0,y1=0,x2=0,y2=0,outTxt='',loTxt='',hiTxt='';"
        "if(scn==='polar'){var th=(rg==='ecc_circle')?(-Math.PI/2+0.12+(Math.PI-0.24)*t):(0.08+(Math.PI/2-0.16)*t);"
        "var r1=0,r2=1;if(rg==='ecc_circle'){r1=0;r2=1.8*Math.cos(th);loTxt='r=0';hiTxt='r=2a·cosθ';}"
        "else if(rg==='annulus'){r1=0.8;r2=1.6;loTxt='r=1';hiTxt='r=2';}"
        "else if(rg==='triangle'){th=Math.min(Math.PI/4-0.03,0.05+(Math.PI/4-0.1)*t);r1=0;r2=1.2/Math.cos(th);loTxt='r=0';hiTxt='r=secθ';}"
        "else{th=0.08+(Math.PI/4-0.12)*t;r1=0;r2=1.2*Math.sin(th)/(Math.cos(th)*Math.cos(th));if(r2>1.7)r2=1.7;loTxt='r=0';hiTxt='r=tanθ·secθ';}"
        "x1=r1*Math.cos(th);y1=r1*Math.sin(th);x2=r2*Math.cos(th);y2=r2*Math.sin(th);outTxt='极角 θ = '+th.toFixed(2)+' rad';"
        "}else if(scn==='x_type'){var xv=0.1+1.0*t;if(rg==='ecc_circle'){xv=0.15+1.5*t;var rad=Math.sqrt(Math.max(0,0.81-(xv-0.9)*(xv-0.9)));x1=xv;y1=-rad;x2=xv;y2=rad;loTxt='-√(2ax-x²)';hiTxt='+√(2ax-x²)';}"
        "else if(rg==='triangle'){x1=1.2*xv;y1=0;x2=1.2*xv;y2=1.2*xv;loTxt='y=0';hiTxt='y=x';}"
        "else if(rg==='parabola'){x1=1.2*xv;y1=1.2*xv*xv;x2=1.2*xv;y2=1.2*xv;loTxt='y=x²';hiTxt='y=x';}"
        "else{var xm=0.1+1.4*t;x1=xm;x2=xm;y1=xm<0.8?Math.sqrt(Math.max(0,0.64-xm*xm)):0;y2=Math.sqrt(Math.max(0,2.56-xm*xm));loTxt=xm<0.8?'√(1-x²)':'0 (分两域!)';hiTxt='√(4-x²)';}"
        "outTxt='外层 x = '+xv.toFixed(2);"
        "}else{var yv=0.1+1.0*t;if(rg==='ecc_circle'){var yy=-0.75+1.5*t,dx=Math.sqrt(Math.max(0,0.81-yy*yy));y1=yy;y2=yy;x1=0.9-dx;x2=0.9+dx;loTxt='a-√(a²-y²)';hiTxt='a+√(a²-y²)';}"
        "else if(rg==='triangle'){y1=1.2*yv;y2=1.2*yv;x1=1.2*yv;x2=1.2;loTxt='x=y';hiTxt='x=1';}"
        "else if(rg==='parabola'){y1=1.2*yv;y2=1.2*yv;x1=1.2*yv;x2=1.2*Math.sqrt(yv);loTxt='x=y';hiTxt='x=√y';}"
        "else{var ym=0.1+1.4*t;y1=ym;y2=ym;x1=ym<0.8?Math.sqrt(Math.max(0,0.64-ym*ym)):0;x2=Math.sqrt(Math.max(0,2.56-ym*ym));loTxt=ym<0.8?'√(1-y²)':'0 (分两域!)';hiTxt='√(4-y²)';}"
        "outTxt='外层 y = '+yv.toFixed(2);}"
        "if(ray){ray.setAttribute('x1',px(x1).toFixed(1));ray.setAttribute('y1',py(y1).toFixed(1));ray.setAttribute('x2',px(x2).toFixed(1));ray.setAttribute('y2',py(y2).toFixed(1));}"
        "if(pin){pin.setAttribute('cx',px(x1).toFixed(1));pin.setAttribute('cy',py(y1).toFixed(1));}"
        "if(pout){pout.setAttribute('cx',px(x2).toFixed(1));pout.setAttribute('cy',py(y2).toFixed(1));}"
        "if(bnd)bnd.textContent='下限 '+loTxt+' → 上限 '+hiTxt;"
        "if(el&&el1&&el2){if(scn==='polar'){el.setAttribute('d','M456 208 A82 82 0 0 1 540 160 L566 192 A118 118 0 0 0 444 242 Z');el1.textContent='弧长 r·dθ × 径厚 dr';el2.textContent='dσ = r dr dθ (别漏 r!)';}"
        "else{el.setAttribute('d','M462 152 L546 152 L546 232 L462 232 Z');el1.textContent='直角微元 dx × dy';el2.textContent='dσ = 1 · dx dy';}}"
        "if(kout)kout.textContent=outTxt;if(klim)klim.textContent=loTxt+' → '+hiTxt;if(kjac)kjac.textContent=scn==='polar'?'r (极坐标)':'1 (直角)';"
        "if(o1)o1.textContent=outTxt;if(o2)o2.textContent='穿入下限: '+loTxt;if(o3)o3.textContent='穿出上限: '+hiTxt;"
        "if(o4)o4.textContent='雅可比因子 = '+(scn==='polar'?'r (极坐标必乘)':'1 (直角)');}"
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
        script_js=js,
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
        <text class="ve-el lk-var" id="ug-gtxt" x="284" y="128">∇f</text>
      </g>
      <g data-s="2">
        <line id="ug-dir" class="ve-e" x1="206" y1="200" x2="262" y2="162" stroke="var(--info,#1e4e79)" stroke-width="2.6" marker-end="url(#ug-ah-info)"></line>
        <circle id="ug-pt" cx="266" cy="144" r="6" fill="var(--text,#1e1b18)" filter="url(#ug-glow)"></circle>
        <text class="ts lk-var" id="ug-dtxt" x="284" y="168">e<tspan dy="0.25em" font-size="0.72em">l</tspan></text>
      </g>
      <g data-s="3">
        <rect x="392" y="54" width="222" height="288" rx="10" fill="var(--surface,#fff)" stroke="var(--border-bright,#8a8175)" stroke-width="1.6"></rect>
        <text class="th" x="503" y="92" text-anchor="middle">方向导数投影条</text>
        <line x1="503" y1="118" x2="503" y2="272" stroke="var(--border-bright,#8a8175)" stroke-width="1.4"></line>
        <rect id="ug-bar" x="503" y="162" width="66" height="32" rx="4" fill="var(--ok,#1e6f43)"></rect>
        <text class="ts lk-var" id="ug-bval" x="503" y="242" text-anchor="middle">D<tspan dy="0.25em" font-size="0.72em">e</tspan><tspan dy="-0.25em"> f = |∇f|cosφ</tspan></text>
        <text class="ve-el" id="ug-warn" x="503" y="302" text-anchor="middle">已单位化: |e<tspan dy="0.25em" font-size="0.72em">l</tspan><tspan dy="-0.25em">| = 1 ✓</tspan></text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>梯度 <strong>&nabla;<i>f</i> 恒垂直于等高线</strong>并指向增长最快方向；方向导数 <i>D<sub>e</sub>f</i> = &nabla;<i>f</i> &middot; <i>e<sub>l</sub></i> <strong>必须先将方向向量单位化</strong>。</figcaption>
  <ol class="ve-cap">
    <li>沿梯度正方向（夹角 &phi; = 0&deg;）方向导数取最大值 |&nabla;<i>f</i>|；沿等高线切向（&phi; = 90&deg;）变化率为 0。</li>
    <li>反方向（&phi; = 180&deg;）取最小方向导数 &minus;|&nabla;<i>f</i>|，即最速下降方向。</li>
    <li>常见错解：直接用非单位向量 <i>v</i> = 2<i>e<sub>l</sub></i> 点乘 &nabla;<i>f</i> 会把结果凭空放大 2 倍！</li>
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
        "var ox=206,oy=200,sc=76;"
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
        "[-1.2,0,1.2,2.2].forEach(function(c){ct.appendChild(mk('line',{x1:ox-120,y1:oy-(c+1.6)*sc*0.5,x2:ox+120,y2:oy-(c-1.6)*sc*0.5,stroke:'var(--border-bright,#8a8175)','stroke-dasharray':'4 3'}));});}}"
        "var gx=0,gy=0;if(sf==='paraboloid'){gx=2*x0;gy=4*y0;}else if(sf==='saddle'){gx=2*x0;gy=-2*y0;}else{gx=1;gy=1;}"
        "var p0x=ox+x0*sc,p0y=oy-y0*sc,gNorm=Math.hypot(gx,gy);"
        "var gLen=gNorm>1e-5?Math.min(76,28+gNorm*12):0,gux=gNorm>1e-5?gx/gNorm:0,guy=gNorm>1e-5?gy/gNorm:0;"
        "var gEndX=p0x+gux*gLen,gEndY=p0y-guy*gLen;"
        "if(pt){pt.setAttribute('cx',p0x.toFixed(1));pt.setAttribute('cy',p0y.toFixed(1));}"
        "if(gr){gr.setAttribute('x1',p0x.toFixed(1));gr.setAttribute('y1',p0y.toFixed(1));gr.setAttribute('x2',gEndX.toFixed(1));gr.setAttribute('y2',gEndY.toFixed(1));}"
        "if(gt){gt.setAttribute('x',(gEndX+6).toFixed(1));gt.setAttribute('y',(gEndY-6).toFixed(1));}"
        "var rad=ang*Math.PI/180,ux=Math.cos(rad),uy=Math.sin(rad),mult=un?2:1,dLen=52*mult;"
        "var dEndX=p0x+ux*dLen,dEndY=p0y-uy*dLen;"
        "if(dr){dr.setAttribute('x1',p0x.toFixed(1));dr.setAttribute('y1',p0y.toFixed(1));dr.setAttribute('x2',dEndX.toFixed(1));dr.setAttribute('y2',dEndY.toFixed(1));"
        "dr.setAttribute('stroke',un?'var(--risk,#b83227)':'var(--info,#1e4e79)');}"
        "if(dt){dt.setAttribute('x',(dEndX+6).toFixed(1));dt.setAttribute('y',(dEndY+6).toFixed(1));dt.textContent=un?'2e_l(错!)':'e_l';}"
        "var dfTrue=gx*ux+gy*uy,dfShow=dfTrue*mult,cosP=gNorm>1e-5?Math.max(-1,Math.min(1,dfTrue/gNorm)):1;"
        "var phi=Math.round(Math.acos(cosP)*180/Math.PI);"
        "if(bar){var bw=Math.min(96,Math.abs(dfShow)*18);bar.setAttribute('x',(dfShow>=0?503:503-bw).toFixed(1));"
        "bar.setAttribute('width',Math.max(4,bw).toFixed(1));bar.setAttribute('fill',un?'var(--risk,#b83227)':(dfTrue>=0?'var(--ok,#1e6f43)':'var(--warn,#9a5700)'));}"
        "if(bv)bv.textContent=(un?'错值 ':'D_e f = ')+dfShow.toFixed(2);"
        "if(wr){wr.textContent=un?'⚠ 未单位化虚高 2 倍!':'已单位化: |e_l| = 1 ✓';wr.setAttribute('fill',un?'var(--risk,#b83227)':'var(--ok,#1e6f43)');}"
        "if(kg)kg.textContent='('+gx.toFixed(2)+', '+gy.toFixed(2)+')';if(kp)kp.textContent=phi+'°';if(kd)kd.textContent=dfTrue.toFixed(2);"
        "if(o1)o1.textContent='梯度 ∇f = ('+gx.toFixed(2)+', '+gy.toFixed(2)+')';if(o2)o2.textContent='夹角 φ = '+phi+'°';"
        "if(o3)o3.textContent='方向导数 = '+dfTrue.toFixed(2)+(un?' (未单位化误算 '+dfShow.toFixed(2)+')':'');"
        "if(o4)o4.textContent='与最速上升偏差 = '+(gNorm-dfTrue).toFixed(2);}"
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
        script_js=js,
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
  <div class="lk-kpi"><span>总环量 / 通量</span><strong id="uh-k-t">2π (≈6.28)</strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="格林与高斯公式挖洞补线定向抵消图">
      <title>格林/高斯公式挖洞、补线与定向抵消图</title>
      <desc>展示外圈逆时针、内洞顺时针使区域保持在左侧，以及正反割线抵消后环量恒等于 2π</desc>
      {_defs_4layer("uh")}
      <rect x="0" y="0" width="640" height="400" fill="url(#uh-dots)"></rect>
      <g data-s="1">
        <path id="uh-outer" fill="url(#uh-g-acc)" stroke="var(--text,#1e1b18)" stroke-width="2.6" d="M84 200 C84 80, 344 68, 344 200 C344 332, 84 320, 84 200 Z"></path>
        <path id="uh-arrow-o" class="ve-e" d="M196 90 L234 90" stroke="var(--text,#1e1b18)" stroke-width="2.4" marker-end="url(#uh-ah-txt)"></path>
        <circle id="uh-sing" cx="214" cy="200" r="7" fill="var(--risk,#b83227)" filter="url(#uh-glow)"></circle>
        <text class="ve-el lk-halo" id="uh-stxt" x="214" y="356" text-anchor="middle">奇点 (0,0) (内洞)</text>
      </g>
      <g data-s="2">
        <circle id="uh-hole" cx="214" cy="200" r="34" fill="var(--surface,#fff)" stroke="var(--info,#1e4e79)" stroke-width="2.6"></circle>
        <path id="uh-arrow-i" class="ve-e" d="M214 166 L192 170" stroke="var(--info,#1e4e79)" stroke-width="2.4" marker-end="url(#uh-ah-info)"></path>
        <line id="uh-cut1" x1="248" y1="196" x2="344" y2="196" stroke="var(--ok,#1e6f43)" stroke-width="2.4"></line>
        <line id="uh-cut2" x1="344" y1="204" x2="248" y2="204" stroke="var(--ok,#1e6f43)" stroke-dasharray="5 3" stroke-width="2.4"></line>
        <line id="uh-cap" x1="84" y1="118" x2="344" y2="118" stroke="var(--accent,#b6572b)" stroke-width="3" style="display:none"></line>
        <text class="ts lk-halo" id="uh-cuttxt" x="214" y="54" text-anchor="middle">正反割线抵消</text>
      </g>
      <g data-s="3">
        <rect x="386" y="54" width="228" height="288" rx="10" fill="var(--surface,#fff)" stroke="var(--border-bright,#8a8175)" stroke-width="1.6"></rect>
        <text class="th lk-halo" x="500" y="96" text-anchor="middle">边界定理守恒式</text>
        <text class="ts lk-var lk-halo" id="uh-eq1" x="500" y="152" text-anchor="middle">∮<tspan dy="0.25em" font-size="0.72em">L</tspan><tspan dy="-0.25em"> + ∮</tspan><tspan dy="0.25em" font-size="0.72em">Cε</tspan><tspan dy="-0.25em">&#8203;</tspan><tspan dy="-0.35em" font-size="0.72em">-</tspan><tspan dy="0.35em"> = ∬ 0 dσ</tspan></text>
        <text class="ve-el lk-var lk-halo" id="uh-eq2" x="500" y="212" text-anchor="middle">⇒ ∮<tspan dy="0.25em" font-size="0.72em">L</tspan><tspan dy="-0.25em"> ≡ ∮</tspan><tspan dy="0.25em" font-size="0.72em">Cε</tspan><tspan dy="-0.25em">&#8203;</tspan><tspan dy="-0.35em" font-size="0.72em">+</tspan><tspan dy="0.35em"> = 2π</tspan></text>
        <text class="ts lk-halo" id="uh-eq3" x="500" y="274" text-anchor="middle">与外圈形状及 ε 无关!</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>应用格林或高斯公式前提是<strong>区域内无奇点且边界封闭</strong>：遇到奇点挖洞反向取界，遇到缺口先补线/补盖后再减去补出部分的积分。</figcaption>
  <ol class="ve-cap">
    <li>正向边界判定口诀：“沿线行走，区域恒在左手边”，故复连通域外圈逆时针而内洞顺时针。</li>
    <li>切开连通域的一对正反割线积分大小相等、符号相反，相加严格抵消为 0。</li>
    <li>即使奇点处 <i>Q<sub>x</sub></i> &minus; <i>P<sub>y</sub></i> = 0 也不能直接令 ∮<sub><i>L</i></sub> = 0，挖小圆 <i>C<sub>&epsilon;</sub></i> 后恰算得环量 2&pi;。</li>
  </ol>
</figure>
<div class="readout">
  <span class="pill" id="uh-outer-r">外边界定向: 逆时针 (CCW)</span>
  <span class="pill" id="uh-inner-r">内洞定向: 顺时针 C_ε⁻</span>
  <span class="pill" id="uh-int">区域内 ∬(Qx-Py) = 0</span>
  <span class="pill" id="uh-total">总环量 = 2π (≈6.28)</span>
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
        "if(ev)ev.textContent=eps.toFixed(2);var r=18+eps*64;"
        "if(hl){hl.setAttribute('r',r.toFixed(1));hl.style.display=scv==='origin_hole'?'inline':'none';}"
        "if(ai)ai.style.display=scv==='origin_hole'?'inline':'none';"
        "if(sg)sg.style.display=(scv==='origin_hole')?'inline':'none';"
        "if(st)st.style.display=(scv==='origin_hole')?'inline':'none';"
        "if(cp)cp.style.display=(scv==='gap_close'||scv==='gauss_cap')?'inline':'none';"
        "var showCut=(scv==='origin_hole'&&cuts);"
        "if(c1)c1.style.display=showCut?'inline':'none';if(c2)c2.style.display=showCut?'inline':'none';if(ct)ct.style.display=showCut?'inline':'none';"
        "if(ot){if(scv==='gap_close'){ot.setAttribute('d','M84 118 C84 316, 344 316, 344 118');ot.setAttribute('fill','none');}"
        "else if(scv==='gauss_cap'){ot.setAttribute('d','M84 118 C108 316, 320 316, 344 118');ot.setAttribute('fill','url(#uh-g-acc)');}"
        "else{ot.setAttribute('d','M84 200 C84 80, 344 68, 344 200 C344 332, 84 320, 84 200 Z');ot.setAttribute('fill','url(#uh-g-acc)');}}"
        "if(scv==='simply_conn'){if(e1)e1.textContent='无奇点: 直接用格林公式';if(e2)e2.textContent='∮_L = ∬_D (Qx-Py) dσ';"
        "if(e3)e3.textContent='例: ∮ xdy-ydx = 2·面积';if(o1)o1.textContent='外边界: 逆时针 (CCW)';if(o2)o2.textContent='内洞: 无 (单连通)';"
        "if(o3)o3.textContent='∬(Qx-Py) = 2·Area(D)';if(o4)o4.textContent='总环量 = 2·Area(D)';"
        "if(ko)ko.textContent='逆时针 CCW';if(ki)ki.textContent='无内洞';if(kt)kt.textContent='2·Area(D)';}"
        "else if(scv==='gap_close'){if(e1)e1.textContent='L 不封闭 → 先补弦段 Γ';if(e2)e2.textContent='∫_L = ∬_D - ∫_Γ';"
        "if(e3)e3.textContent='切记减去补线积分 ∫_Γ!';if(o1)o1.textContent='原弧线: 逆时针不封闭';if(o2)o2.textContent='补线 Γ: 封闭构成边界';"
        "if(o3)o3.textContent='封闭后套用格林公式';if(o4)o4.textContent='目标积分 = ∬_D - ∫_Γ';"
        "if(ko)ko.textContent='逆时针弧 L';if(ki)ki.textContent='补弦段 Γ';if(kt)kt.textContent='∬_D - ∫_Γ';}"
        "else if(scv==='gauss_cap'){if(e1)e1.textContent='碗面 Σ 不封闭 → 补顶盖 Σ₁';if(e2)e2.textContent='∬_Σ = ∭_Ω div F dV - ∬_Σ₁';"
        "if(e3)e3.textContent='注意顶盖外法向量朝上!';if(o1)o1.textContent='碗面 Σ: 取外侧法向量';if(o2)o2.textContent='补顶盖 Σ₁: 法向 +k 封闭';"
        "if(o3)o3.textContent='体积分 ∭ div F dV';if(o4)o4.textContent='总通量 = ∭div F - ∬_Σ₁';"
        "if(ko)ko.textContent='碗面 Σ (外法向)';if(ki)ki.textContent='补盖 Σ₁ (+k)';if(kt)kt.textContent='∭div F - ∬_Σ₁';}"
        "else{if(e1)e1.textContent='∮_L + ∮_Cε⁻ = ∬ 0 dσ';if(e2)e2.textContent='⇒ ∮_L ≡ ∮_Cε⁺ = 2π';"
        "if(e3)e3.textContent='ε='+eps.toFixed(2)+' 缩放不改变 2π';if(o1)o1.textContent='外边界定向: 逆时针 (CCW)';"
        "if(o2)o2.textContent='内洞定向: 顺时针 C_ε⁻';if(o3)o3.textContent='挖洞后区域内 ∬ = 0';if(o4)o4.textContent='总环量 = 2π (与 ε 无关)';"
        "if(ko)ko.textContent='逆时针 CCW';if(ki)ki.textContent='顺时针 C_ε⁻';if(kt)kt.textContent='2π (≈6.28)';}}"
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
        script_js=js,
    )
