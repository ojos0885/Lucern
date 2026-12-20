"""High School Math Kit v2 interactive template builders (8 templates)."""

from __future__ import annotations

import math
from typing import Any

from ..shell import (
    _JS_SEG_HELPER,
    _defs_4layer,
    _doc,
    _js_str,
    _parse_flag,
    _safe_float,
    _safe_int,
    _safe_str,
    _seg_group,
)


def _build_hmath_trig_wave(params: dict[str, Any]) -> str:
    amp = _safe_float(params.get("A", 2.0), 2.0, lo=0.5, hi=3.0)
    omega = _safe_float(params.get("omega", 2.0), 2.0, lo=0.5, hi=4.0)
    phi = _safe_float(params.get("phi", 1.05), 1.05, lo=-3.14, hi=3.14)
    path_mode = _safe_str(params.get("path"), "shift_first")
    if path_mode not in ("shift_first", "scale_first"):
        path_mode = "shift_first"
    seg_path = _seg_group(
        "tw-path",
        "切换平移伸缩顺序",
        [("shift_first", "路径A: 先平移再伸缩"), ("scale_first", "路径B: 先伸缩再平移")],
        path_mode,
    )
    body = f"""<section class="ctrl-bar">
  <label for="tw-a">振幅 <i class="lk-var">A</i>: <strong id="tw-av">{amp:.1f}</strong>
    <input id="tw-a" class="lk-slider" type="range" min="5" max="30" value="{int(round(amp * 10))}" aria-label="调节振幅 A">
  </label>
  <label for="tw-w">角频率 &omega;: <strong id="tw-wv">{omega:.1f}</strong>
    <input id="tw-w" class="lk-slider" type="range" min="5" max="40" value="{int(round(omega * 10))}" aria-label="调节角频率 ω">
  </label>
  <label for="tw-p">初相 &phi;: <strong id="tw-pv">{phi:.2f}</strong>
    <input id="tw-p" class="lk-slider" type="range" min="-314" max="314" value="{int(round(phi * 100))}" aria-label="调节初相 φ">
  </label>
  {seg_path}
  <button type="button" id="tw-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar">
  <span class="lk-kpi" id="tw-eq">y = A sin(ωx + φ)</span>
  <span class="lk-kpi" id="tw-period">周期 T=2π/ω | 伸缩后平移=−φ/ω</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="正弦型函数波形与相位平移变换">
      <title>半径为 A 的圆与正弦波的相位平移</title>
      <desc>左侧虚线圆半径为 1，半径为 A 的向量在纵轴上的投影等于右图 x=0 时的函数值</desc>
      {_defs_4layer("htw")}
      <rect width="640" height="400" rx="10" fill="var(--surface)" stroke="var(--border)"/>
      <rect width="640" height="400" rx="10" fill="url(#htw-dots)"/>
      <line x1="34" y1="186" x2="216" y2="186" stroke="var(--border-bright)" stroke-width="1.3"/>
      <line x1="125" y1="78" x2="125" y2="294" stroke="var(--border-bright)" stroke-width="1.3"/>
      <circle cx="125" cy="186" r="32" fill="none" stroke="var(--border-bright)" stroke-dasharray="3 3" stroke-width="1.2"/>
      <circle id="tw-ucirc" cx="125" cy="186" r="60" fill="url(#htw-g-info)" fill-opacity="0.3" stroke="var(--info)" stroke-width="1.8"/>
      <line id="tw-uvec" x1="125" y1="186" x2="155" y2="134" stroke="var(--accent)" stroke-width="2.4" marker-end="url(#htw-ah-acc)"/>
      <line id="tw-proj" x1="155" y1="134" x2="426" y2="134" stroke="var(--accent)" stroke-width="1.4" stroke-dasharray="4 3"/>
      <circle id="tw-udot" cx="155" cy="134" r="5" fill="var(--accent)" stroke="var(--surface)" stroke-width="1.8"/>
      <text class="ts lk-halo" x="125" y="314" text-anchor="middle">实线 R=A，虚线 R=1</text>
      <line x1="242" y1="186" x2="612" y2="186" stroke="var(--border-bright)" stroke-width="1.5" marker-end="url(#htw-ah-txt)"/>
      <line x1="426" y1="54" x2="426" y2="306" stroke="var(--border-bright)" stroke-width="1.5"/>
      <g data-s="1">
        <path id="tw-base" fill="none" stroke="var(--border-bright)" stroke-dasharray="4 4" stroke-width="1.6" d="M242 186"/>
        <text class="ts lk-halo" x="250" y="42">虚线: 基波 y=sin(x)</text>
      </g>
      <g data-s="2">
        <path id="tw-mid" fill="none" stroke="var(--info)" stroke-dasharray="6 3" stroke-width="1.8" d="M242 186"/>
        <text class="ts lk-halo" id="tw-mid-lbl" x="250" y="64">中间波: y=sin(x+φ)</text>
      </g>
      <g data-s="3" data-ref="wave">
        <path id="tw-area" fill="url(#htw-g-acc)" opacity="0.55" d=""/>
        <path id="tw-tar" fill="none" stroke="var(--accent)" stroke-width="2.4" d="M242 186"/>
        <circle id="tw-zero" cx="426" cy="186" r="5.5" fill="var(--accent)" stroke="var(--surface)" stroke-width="2"/>
        <line id="tw-ruler" x1="426" y1="336" x2="411.825" y2="336" stroke="var(--accent)" stroke-width="2.4" marker-end="url(#htw-ah-acc)"/>
        <text class="ve-el lk-halo" id="tw-shift-lbl" x="456" y="42">水平位移 −φ/ω</text>
        <text class="th lk-halo" x="426" y="368" text-anchor="middle">提 ω 再平移: ωx+φ = ω(x+φ/ω)</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span><span class="ve-ref" data-ref="wave">先伸缩时的水平位移</span>：先伸缩为 sin(&omega;<i class="lk-var">x</i>) 后，沿横轴平移 &minus;&phi;/&omega;（向右为正）得到 sin(&omega;<i class="lk-var">x</i>+&phi;)。</figcaption>
  <ol class="ve-cap">
    <li>路径 A（先平移后伸缩）：sin <i class="lk-var">x</i> &rarr; sin(<i class="lk-var">x</i>+&phi;) &rarr; sin(&omega;<i class="lk-var">x</i>+&phi;)，平移量为 -&phi;。</li>
    <li>路径 B（先伸缩后平移）：sin <i class="lk-var">x</i> &rarr; sin(&omega;<i class="lk-var">x</i>) &rarr; sin(&omega;(<i class="lk-var">x</i>+&phi;/&omega;))，平移量必除以 &omega;。</li>
    <li>周期 <i class="lk-var">T</i> = 2&pi;/&omega;，最后把纵坐标乘以 <i class="lk-var">A</i>。左图向量终点的纵坐标是 <i>A</i> sin &phi;，即右图在 <i>x</i>=0 处的函数值。</li>
  </ol>
</figure>"""
    js = (
        "(function(){var sa=document.getElementById('tw-a'),sw=document.getElementById('tw-w'),"
        "sp=document.getElementById('tw-p'),av=document.getElementById('tw-av'),"
        "wv=document.getElementById('tw-wv'),pv=document.getElementById('tw-pv'),"
        "pb=document.getElementById('tw-path'),pBase=document.getElementById('tw-base'),"
        "pMid=document.getElementById('tw-mid'),pTar=document.getElementById('tw-tar'),pArea=document.getElementById('tw-area'),"
        "uc=document.getElementById('tw-ucirc'),uv=document.getElementById('tw-uvec'),ud=document.getElementById('tw-udot'),pr=document.getElementById('tw-proj'),"
        "rl=document.getElementById('tw-ruler'),zp=document.getElementById('tw-zero'),ml=document.getElementById('tw-mid-lbl'),"
        "sl=document.getElementById('tw-shift-lbl'),eq=document.getElementById('tw-eq'),"
        "pe=document.getElementById('tw-period'),btn=document.getElementById('tw-reset'),"
        "mode='" + path_mode + "';"
        "function mkPath(fn,closeArea){var pts=[];for(var i=0;i<=184;i++){var px=242+i*2,x=(px-426)/27;"
        "var y=186-fn(x)*32;pts.push((i===0?'M':'L')+px.toFixed(1)+' '+y.toFixed(1));}"
        "if(closeArea){pts.push('L610 186 L242 186 Z');}return pts.join(' ');}"
        "function upd(){var A=sa?(+sa.value)/10:2.0,w=sw?(+sw.value)/10:2.0,ph=sp?(+sp.value)/100:1.05;"
        "if(av)av.textContent=A.toFixed(1);if(wv)wv.textContent=w.toFixed(1);if(pv)pv.textContent=ph.toFixed(2);"
        "var R=A*32,ux=125+R*Math.cos(ph),uy=186-R*Math.sin(ph);"
        "if(uc)uc.setAttribute('r',R.toFixed(1));"
        "if(uv){uv.setAttribute('x2',ux.toFixed(1));uv.setAttribute('y2',uy.toFixed(1));}"
        "if(ud){ud.setAttribute('cx',ux.toFixed(1));ud.setAttribute('cy',uy.toFixed(1));}"
        "if(pr){pr.setAttribute('x1',ux.toFixed(1));pr.setAttribute('y1',uy.toFixed(1));pr.setAttribute('y2',uy.toFixed(1));}"
        "if(pBase)pBase.setAttribute('d',mkPath(function(x){return Math.sin(x);},false));"
        "if(pMid)pMid.setAttribute('d',mkPath(function(x){return mode==='shift_first'?Math.sin(x+ph):Math.sin(w*x);},false));"
        "if(pTar)pTar.setAttribute('d',mkPath(function(x){return A*Math.sin(w*x+ph);},false));"
        "if(pArea)pArea.setAttribute('d',mkPath(function(x){return A*Math.sin(w*x+ph);},true));"
        "var sh=-ph/w,zx=426+sh*27;"
        "if(zp)zp.setAttribute('cx',zx.toFixed(1));"
        "if(rl){rl.style.display=ph===0?'none':'inline';rl.setAttribute('x1','426');rl.setAttribute('x2',zx.toFixed(1));}"
        "if(ml)ml.textContent=mode==='shift_first'?'中间波: y=sin(x+φ)':'中间波: y=sin(ωx)';"
        "if(sl)sl.textContent=(sh<0?'真实左移: '+(-sh).toFixed(2):(sh>0?'真实右移: '+sh.toFixed(2):'无平移: 0.00'))+' rad';"
        "if(eq)eq.textContent='y = '+A.toFixed(1)+' sin('+w.toFixed(1)+'x'+(ph<0?' − ':' + ')+Math.abs(ph).toFixed(2)+')';"
        "if(pe)pe.textContent='周期 T='+(2*Math.PI/w).toFixed(2)+' | 伸缩后平移='+sh.toFixed(2);}"
        "if(pb){var btns=pb.querySelectorAll('button');for(var i=0;i<btns.length;i++){(function(bt){bt.addEventListener('click',function(){mode=bt.getAttribute('data-val')||bt.value;for(var j=0;j<btns.length;j++){btns[j].setAttribute('aria-pressed',btns[j]===bt?'true':'false');}upd();});})(btns[i]);}}"
        "[sa,sw,sp].forEach(function(el){if(el){el.addEventListener('input',upd);el.addEventListener('change',upd);}});"
        "if(btn)btn.addEventListener('click',function(){mode='" + path_mode + "';"
        "if(sa)sa.value='"
        + str(int(round(amp * 10)))
        + "';if(sw)sw.value='"
        + str(int(round(omega * 10)))
        + "';if(sp)sp.value='"
        + str(int(round(phi * 100)))
        + "';"
        "if(pb){var btns=pb.querySelectorAll('button');for(var j=0;j<btns.length;j++)btns[j].setAttribute('aria-pressed',btns[j].getAttribute('data-val')===mode?'true':'false');}upd();});upd();})();"
    )
    return _doc(
        register="blueprint",
        title="三角函数波形与相位平移仪",
        subtitle="比较两种变换顺序，观察振幅、周期和水平位移",
        body_html=body,
        script_js=js,
    )


def _build_hmath_exp_log_inv(params: dict[str, Any]) -> str:
    a_val = _safe_float(params.get("a", 2.0), 2.0, lo=0.2, hi=4.0)
    a_val = round(a_val * 10) / 10
    if a_val == 1.0:
        a_val = 1.2
    show_diag = _parse_flag(params.get("show_diag"), True)
    show_pow = _parse_flag(params.get("show_pow"))
    x_max = _safe_int(params.get("x_max", 6), 6, lo=4, hi=20)
    body = f"""<section class="ctrl-bar">
  <label for="el-a">底数 <i>a</i> (<i>a</i>&gt;0, <i>a</i>&ne;1): <strong id="el-av">{a_val:.1f}</strong>
    <input class="lk-slider" id="el-a" type="range" min="2" max="40" value="{int(round(a_val * 10))}" aria-label="调整底数 a">
  </label>
  <label for="el-xm">视窗上限 <i>x</i><sub>max</sub>: <strong id="el-xmv">{x_max}</strong>
    <input class="lk-slider" id="el-xm" type="range" min="4" max="20" value="{x_max}" aria-label="调整x轴视窗">
  </label>
  <label for="el-diag"><input id="el-diag" type="checkbox"{' checked' if show_diag else ''} aria-label="显示 y=x 对称轴"> 显示 <i>y</i>=<i>x</i></label>
  <label for="el-pow"><input id="el-pow" type="checkbox"{' checked' if show_pow else ''} aria-label="显示 x² 增长对比"> 对比 <i>x</i><sup>2</sup></label>
  <button type="button" id="el-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <div class="lk-kpi"><span>底数 a</span><strong id="el-k-a">{a_val:.1f}</strong></div>
  <div class="lk-kpi"><span>单调性</span><strong id="el-k-m">{"递增 (a&gt;1)" if a_val>1 else "递减 (0&lt;a&lt;1)"}</strong></div>
  <div class="lk-kpi"><span id="el-x-label">x={x_max} 时 aˣ</span><strong id="el-k-e">{a_val**x_max:.5g}</strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="指数与对数函数互为反函数图像">
      <title>指数函数、对数函数对称与幂增长对比</title>
      <desc>动态渲染 y=aˣ 与 y=logₐ(x) 关于 y=x 镜像及 (0,1)/(1,0) 定点与渐近线</desc>
      {_defs_4layer("el")}
      <rect x="0" y="0" width="640" height="400" fill="url(#el-dots)"></rect>
      <line x1="60" y1="230" x2="584" y2="230" stroke="var(--border-bright,#8a8175)" stroke-width="1.8" marker-end="url(#el-ah-txt)"></line>
      <line x1="230" y1="364" x2="230" y2="32" stroke="var(--border-bright,#8a8175)" stroke-width="1.8" marker-end="url(#el-ah-txt)"></line>
      <g id="el-diag-l" stroke="var(--border-bright,#8a8175)" stroke-dasharray="5 4" stroke-width="1.6">
        <line x1="96" y1="364" x2="129.2" y2="330.8"></line>
        <line x1="129.2" y1="330.8" x2="162.4" y2="297.6"></line>
        <line x1="162.4" y1="297.6" x2="195.6" y2="264.4"></line>
        <line x1="195.6" y1="264.4" x2="228.8" y2="231.2"></line>
        <line x1="228.8" y1="231.2" x2="262.0" y2="198.0"></line>
        <line x1="262.0" y1="198.0" x2="295.2" y2="164.8"></line>
        <line x1="295.2" y1="164.8" x2="328.4" y2="131.6"></line>
        <line x1="328.4" y1="131.6" x2="361.6" y2="98.4"></line>
        <line x1="361.6" y1="98.4" x2="394.8" y2="65.2"></line>
        <line x1="394.8" y1="65.2" x2="428.0" y2="32.0"></line>
      </g>
      <g data-s="1">
        <path id="el-exp" class="ve-e" d="M80 228" fill="none" stroke-width="3"></path>
        <circle id="el-e-dot" cx="230" cy="198" r="5.5" fill="var(--accent)" filter="url(#el-glow)"></circle>
        <text id="el-e-txt" class="ve-el lk-var lk-halo" x="216" y="182" text-anchor="end">(0,1)</text>
      </g>
      <g data-s="2">
        <path id="el-log" fill="none" stroke="var(--info)" stroke-width="2.6" d="M235 320"></path>
        <circle id="el-l-dot" cx="262" cy="230" r="5.5" fill="var(--info)" filter="url(#el-glow)"></circle>
        <text id="el-l-txt" class="t lk-var lk-halo" x="276" y="258">(1,0)</text>
      </g>
      <g data-s="3">
        <path id="el-pow-p" fill="none" stroke="var(--ok)" stroke-dasharray="6 3" stroke-width="2.2" d=""></path>
        <text class="th" x="514" y="64" text-anchor="middle">y=a<tspan dy="-0.35em" font-size="0.72em">x</tspan><tspan dy="0.35em"> 与 y=log</tspan><tspan dy="0.25em" font-size="0.72em">a</tspan><tspan dy="-0.25em">(x) 对称</tspan></text>
        <text class="ts" x="514" y="366" text-anchor="middle">真数 x 必须为正</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>同底 <i>y</i>=<i>a<sup>x</sup></i> 与 <i>y</i>=log<sub><i>a</i></sub><i>x</i> 互为反函数且关于 <i>y</i>=<i>x</i> 对称；底数 <i>a</i>&gt;1 递增、0&lt;<i>a</i>&lt;1 递减。</figcaption>
  <ol class="ve-cap">
    <li>指数函数过定点 (0, 1)，值域恒为 (0, +&infin;)。</li>
    <li>对数函数过定点 (1, 0)，定义域真数必满足 <i>x</i> &gt; 0。</li>
    <li>当 <i>a</i> &gt; 1 且 <i>x</i> 足够大时，指数函数 <i>a<sup>x</sup></i> 增长速度必反超幂函数 <i>x</i><sup>2</sup>。</li>
  </ol>
</figure>
<div class="readout">
  <span class="pill" id="el-mono">底数决定单调性</span>
  <span class="pill" id="el-cmp">比较 aˣ 和 x²</span>
</div>"""
    js = (
        "(function(){var sa=document.getElementById('el-a'),sx=document.getElementById('el-xm'),"
        "cd=document.getElementById('el-diag'),cp=document.getElementById('el-pow'),"
        "av=document.getElementById('el-av'),xmv=document.getElementById('el-xmv'),"
        "pe=document.getElementById('el-exp'),pl=document.getElementById('el-log'),"
        "pp=document.getElementById('el-pow-p'),dl=document.getElementById('el-diag-l'),"
        "ka=document.getElementById('el-k-a'),km=document.getElementById('el-k-m'),ke=document.getElementById('el-k-e'),"
        "mo=document.getElementById('el-mono'),cm=document.getElementById('el-cmp'),btn=document.getElementById('el-reset');"
        "var lastA=sa.value/10;function upd(){var rawA=sa?(+sa.value)/10:2.0;if(rawA===1){rawA=lastA>1?0.9:1.1;sa.value=String(10*rawA);}lastA=rawA;"
        "var xm=sx?+sx.value:6;if(av)av.textContent=rawA.toFixed(1);if(xmv)xmv.textContent=String(xm);"
        # Sample (t, a^t) and (a^t, t) at the same scale to preserve y=x symmetry.
        "var sc=310/xm,ox=230,oy=230,ePts=[],lPts=[],qPts=[];"
        "function point(path,u,v){path.push((path.length?'L':'M')+(ox+u).toFixed(2)+' '+(oy-v).toFixed(2));}"
        "for(var i=-170;i<=310;i++){var t=i/sc,h=sc*Math.pow(rawA,t);"
        "if(h<=198)point(ePts,i,h);"
        "if(i>=-134&&i<=198&&h<=310)point(lPts,h,i);"
        "if(i*t<=198)point(qPts,i,i*t);}"
        "pe.setAttribute('d',ePts.join(' '));pl.setAttribute('d',lPts.join(' '));"
        "document.getElementById('el-e-dot').setAttribute('cy',oy-sc);"
        "document.getElementById('el-l-dot').setAttribute('cx',ox+sc);"
        "document.getElementById('el-e-txt').setAttribute('y',oy-sc-12);"
        "document.getElementById('el-l-txt').setAttribute('x',ox+sc+12);"
        "document.getElementById('el-x-label').textContent='x='+xm+' 时 aˣ';"
        "dl.style.display=cd.checked?'inline':'none';"
        "pp.setAttribute('d',qPts.join(' '));pp.style.display=cp.checked?'inline':'none';"
        "if(mo)mo.textContent=rawA>1?'单调性: a > 1 严格递增':'单调性: 0 < a < 1 严格递减';"
        "var ev=Math.pow(rawA,xm),pv=xm*xm;"
        "if(ka)ka.textContent=rawA.toFixed(1);if(km)km.textContent=rawA>1?'递增 (a>1)':'递减 (0<a<1)';"
        "var evText=ev<0.1||ev>1e6?ev.toExponential(3):String(+ev.toPrecision(6));if(ke)ke.textContent=evText+' (vs x²='+pv.toFixed(1)+')';"
        "if(cm)cm.textContent='x='+xm+': aˣ='+evText+' vs x²='+pv.toFixed(1);}"
        "[sa,sx,cd,cp].forEach(function(el){if(el)el.addEventListener('input',upd);if(el)el.addEventListener('change',upd);});"
        "if(btn)btn.addEventListener('click',function(){if(sa)sa.value='"
        + str(int(round(a_val * 10)))
        + "';if(sx)sx.value='"
        + str(x_max)
        + "';if(cd)cd.checked="
        + ("true" if show_diag else "false")
        + ";if(cp)cp.checked="
        + ("true" if show_pow else "false")
        + ";upd();});upd();})();"
    )
    return _doc(
        register="paper",
        title="指对互为反函数与幂增长对比仪",
        subtitle="调节底数和视窗上限，观察反函数的对称性与函数增长速度",
        body_html=body,
        script_js=js,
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
  <button type="button" id="sv-flip" class="tab-btn{' is-on' if flip_n else ''}" aria-label="翻转法向量方向">翻转法向量 n</button>
  <button type="button" id="sv-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar">
  <span class="lk-kpi" id="sv-sin">线面角 θ = {line_ang}° | ⟨d,{'−n' if flip_n else 'n'}⟩ = {90 + line_ang if flip_n else 90 - line_ang}° | sinθ = {math.sin(math.radians(line_ang)):.2f}</span>
  <span class="lk-kpi" id="sv-dih">法向量方向: {'−n（线面角不变）' if flip_n else '+n（指向上方）'}</span>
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


def _build_hmath_deriv_param(params: dict[str, Any]) -> str:
    a_val = _safe_float(params.get("a", 0.5), 0.5, lo=-1.0, hi=3.0)
    x0_val = _safe_float(params.get("x0", 1.5), 1.5, lo=0.3, hi=3.0)
    mode = _safe_str(params.get("mode"), "param")
    if mode not in ("param", "tangent", "cubic"):
        mode = "param"
    seg_mode = _seg_group(
        "dp-mode",
        "切换导数探究模式",
        [("param", "含参分界"), ("tangent", "切线条数"), ("cubic", "驻点两侧导数同号")],
        mode,
    )
    body = f"""<section class="ctrl-bar">
  {seg_mode}
  <label for="dp-a">参数 <i class="lk-var">a</i>: <strong id="dp-av">{a_val:.1f}</strong>
    <input id="dp-a" class="lk-slider" type="range" min="-10" max="30" value="{int(round(a_val * 10))}" aria-label="调整参数 a">
  </label>
  <label for="dp-x0">动点 <i class="lk-var">x</i><sub>0</sub>: <strong id="dp-xv">{x0_val:.1f}</strong>
    <input id="dp-x0" class="lk-slider" type="range" min="3" max="30" value="{int(round(x0_val * 10))}" aria-label="调整动点 x0">
  </label>
  <button type="button" id="dp-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar">
  <span class="lk-kpi" id="dp-eqn">f(x) = ax²/2 − (a+1)x + ln x</span>
  <span class="lk-kpi" id="dp-regime">导函数的零点与符号</span>
  <span class="lk-kpi" id="dp-val">动点及切线斜率</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 600 450" role="img" aria-label="原函数与导函数双联坐标系">
      <title>导数符号变号、含参分界与切线扫描双联坐标系</title>
      <desc>上下双联同步对齐垂直游标，f′(x)&gt;0 淡绿，f′(x)&lt;0 淡红区间带与切线斜率三角</desc>
      {_defs_4layer("hdp")}
      <rect width="600" height="450" rx="10" fill="var(--surface)" stroke="var(--border)"/>
      <rect width="600" height="450" rx="10" fill="url(#hdp-dots)"/>
      <rect x="110" y="218" width="440" height="86" fill="url(#hdp-g-ok)" opacity="0.55"/>
      <rect x="110" y="304" width="440" height="86" fill="url(#hdp-g-risk)" opacity="0.45"/>
      <line x1="60" y1="128" x2="555" y2="128" stroke="var(--border-bright)" stroke-width="1.3" marker-end="url(#hdp-ah-txt)"/>
      <line x1="60" y1="304" x2="555" y2="304" stroke="var(--border-bright)" stroke-width="1.3" marker-end="url(#hdp-ah-txt)"/>
      <line id="dp-axis" x1="110" y1="24" x2="110" y2="412" stroke="var(--border-bright)" stroke-width="1.4"/>
      <g data-s="1">
        <path id="dp-fx" fill="none" stroke="var(--text)" stroke-width="2.4" d="M120 128"/>
        <text class="t lk-var lk-halo" x="76" y="44">f(x)</text>
      </g>
      <g data-s="2" data-ref="dfx">
        <path id="dp-dfx" fill="none" stroke="var(--accent)" stroke-width="2.4" d="M120 304"/>
        <text class="ve-el lk-var lk-halo" x="60" y="246">f'(x)</text>
        <line id="dp-cursor" x1="275" y1="28" x2="275" y2="394" stroke="var(--info)" stroke-width="1.3" stroke-dasharray="4 3"/>
        <defs><clipPath id="dp-top"><rect x="110" y="34" width="440" height="170"/></clipPath></defs>
        <g clip-path="url(#dp-top)">
          <line id="dp-tan2" x1="110" y1="128" x2="540" y2="128" stroke="var(--ok)" stroke-width="2" stroke-dasharray="4 2"/>
          <circle id="dp-pt2" cx="200" cy="128" r="4.5" fill="var(--ok)"/>
          <line id="dp-tan" x1="110" y1="128" x2="480" y2="128" stroke="var(--accent)" stroke-dasharray="5 3" stroke-width="2"/>
        <polygon id="dp-tri" points="275,128 315,128 315,128" fill="url(#hdp-g-acc)" stroke="var(--accent)" stroke-width="1.4"/>
        </g>
        <circle id="dp-pt" cx="275" cy="128" r="5.5" fill="var(--accent)" stroke="var(--surface)" stroke-width="2"/>
        <circle id="dp-dpt" cx="275" cy="304" r="5" fill="var(--info)" stroke="var(--surface)" stroke-width="1.8"/>
      </g>
      <g data-s="3">
        <text class="th lk-halo" id="dp-svg-note" x="314" text-anchor="middle" y="24">0 &lt; a &lt; 1: 两正根 1 &lt; 1/a</text>
        <text class="ts lk-halo" x="345" y="430" text-anchor="middle">驻点两侧导数均为正时无极值</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span><span class="ve-ref" data-ref="dfx">观察导数的符号和原函数的单调性</span>；含参求单调须比较两根大小及是否在定义域内。</figcaption>
  <ol class="ve-cap">
    <li>含参模式中，定义域为 <i>x</i>&gt;0，导数为 (<i>x</i>−1)(<i>ax</i>−1)/<i>x</i>。导数为零的点未必是极值点，注意观察两侧的导数符号。</li>
    <li>切线模式中，设切点横坐标为 <i>t</i>。将点 (<i>x</i>₀, <i>f</i>(<i>x</i>₀)) 代入切线方程，得到 (<i>x</i>₀−<i>t</i>)²(<i>x</i>₀+2<i>t</i>)=0。因 <i>x</i>₀&gt;0，过该点有两条切线，只有一条切于该点。</li>
    <li>若可导函数严格递增，区间内部的导数非负。反过来，导数非负可得函数单调不减，判断严格递增还要排除在子区间上恒为常数的情形。</li>
  </ol>
</figure>"""
    js = (
        "(function(){var sm=document.getElementById('dp-mode'),sa=document.getElementById('dp-a'),"
        "sx=document.getElementById('dp-x0'),av=document.getElementById('dp-av'),xv=document.getElementById('dp-xv'),"
        "pf=document.getElementById('dp-fx'),pd=document.getElementById('dp-dfx'),tl=document.getElementById('dp-tan'),"
        "cur=document.getElementById('dp-cursor'),tri=document.getElementById('dp-tri'),"
        "pt=document.getElementById('dp-pt'),dpt=document.getElementById('dp-dpt'),sn=document.getElementById('dp-svg-note'),"
        "rg=document.getElementById('dp-regime'),vl=document.getElementById('dp-val'),btn=document.getElementById('dp-reset'),"
        "md='" + mode + "';"
        "function upd(){var a=sa?(+sa.value)/10:0.5,x0=sx?(+sx.value)/10:1.5;"
        "if(av)av.textContent=a.toFixed(1);if(xv)xv.textContent=x0.toFixed(1);"
        "var two=md==='tangent',ox=two?260:110,scX=two?86:132,yf0=128,yd0=304,fPts=[],dPts=[];"
        "function fFn(x){if(md==='cubic')return Math.pow(x-1.5,3);if(md==='tangent')return 0.4*(x*x*x-4*x);"
        "return 0.5*a*x*x-(a+1)*x+Math.log(x);}"
        "function dFn(x){if(md==='cubic')return 3*Math.pow(x-1.5,2);if(md==='tangent')return 0.4*(3*x*x-4);"
        "return (x-1)*(a*x-1)/x;}"
        "var axis=document.getElementById('dp-axis');axis.setAttribute('x1',ox);axis.setAttribute('x2',ox);"
        "document.getElementById('dp-eqn').textContent=two?'f(x)=0.4(x³−4x)':md==='cubic'?'f(x)=(x−1.5)³':'f(x)=ax²/2−(a+1)x+ln x，x>0';"
        "var xMin=two?-1.7:0.1,scale=18;"
        "function fit(v,up,down){if(v!==0)scale=Math.min(scale,(v>0?up:down)/Math.abs(v));}"
        "for(var i=0;i<=Math.round((3.2-xMin)*100);i++){var x=xMin+i/100;fit(fFn(x),86,66);fit(dFn(x),74,74);}"
        "for(var i=0;i<=Math.round((3.2-xMin)*100);i++){var x=xMin+i/100,px=ox+x*scX,fy=yf0-fFn(x)*scale,dy=yd0-dFn(x)*scale;"
        "fPts.push((i?'L':'M')+px.toFixed(2)+' '+fy.toFixed(2));dPts.push((i?'L':'M')+px.toFixed(2)+' '+dy.toFixed(2));}"
        "if(pf)pf.setAttribute('d',fPts.join(' ')||'M120 128');if(pd)pd.setAttribute('d',dPts.join(' ')||'M120 304');"
        "var y0=fFn(x0),k0=dFn(x0),px0=ox+x0*scX,py0=yf0-y0*scale,dpy0=yd0-k0*scale;"
        "if(cur){cur.setAttribute('x1',px0.toFixed(1));cur.setAttribute('x2',px0.toFixed(1));}"
        "if(pt){pt.setAttribute('cx',px0.toFixed(1));pt.setAttribute('cy',py0.toFixed(1));}"
        "if(dpt){dpt.setAttribute('cx',px0.toFixed(1));dpt.setAttribute('cy',dpy0.toFixed(1));}"
        "if(tri){var dx=x0>1.5?-28:28,tx=px0+dx,ty=py0-k0*dx*scale/scX;"
        "tri.setAttribute('points',px0+','+py0+' '+tx+','+py0+' '+tx+','+ty);}"
        "function tangent(line,t){var left=110,right=550,slope=dFn(t),height=fFn(t);"
        "line.setAttribute('x1',left);line.setAttribute('x2',right);"
        "line.setAttribute('y1',yf0-(height+slope*((left-ox)/scX-t))*scale);"
        "line.setAttribute('y2',yf0-(height+slope*((right-ox)/scX-t))*scale);}"
        "tangent(tl,x0);var other=document.getElementById('dp-tan2'),pt2=document.getElementById('dp-pt2');"
        "other.style.display=pt2.style.display=two?'inline':'none';"
        "if(two){var t=-x0/2;tangent(other,t);pt2.setAttribute('cx',ox+t*scX);pt2.setAttribute('cy',yf0-fFn(t)*scale);}"
        "var msg='',smsg='';if(md==='cubic'){msg='驻点 x=1.5 两侧导数均为正，无极值';smsg='f′(x)=3(x−1.5)²';}"
        "else if(md==='tangent'){msg='切点横坐标为 '+x0.toFixed(1)+' 和 '+(-x0/2).toFixed(2);smsg='过动点的切线有两条';}"
        "else if(a<=0){msg='a≤0，(0,1) 递增，(1,+∞) 递减';smsg='a≤0，导函数仅有一个正根';}"
        "else if(Math.abs(a-1)<0.05){msg='a=1，(x−1)²/x≥0，正半轴上递增且无极值';smsg='a=1，导数在重根两侧同号';}"
        "else if(a<1){msg='0<a<1，递减区间 (1, 1/a)，1/a≈'+(1/a).toFixed(3);smsg='0 < a < 1: 两根 1 < 1/a';}"
        "else{msg='a>1，递减区间 (1/a, 1)，1/a≈'+(1/a).toFixed(3);smsg='a > 1: 两根反转 1/a < 1';}"
        "if(rg)rg.textContent='分支: '+msg;if(sn)sn.textContent=smsg;"
        "if(vl)vl.textContent='x0='+x0.toFixed(1)+' | f\\'(x0)≈'+Number(k0.toPrecision(5));}"
        "if(sm){var btns=sm.querySelectorAll('button');for(var i=0;i<btns.length;i++){(function(bt){bt.addEventListener('click',function(){md=bt.getAttribute('data-val')||bt.value;for(var j=0;j<btns.length;j++){btns[j].setAttribute('aria-pressed',btns[j]===bt?'true':'false');}upd();});})(btns[i]);}}"
        "[sa,sx].forEach(function(el){if(el){el.addEventListener('input',upd);el.addEventListener('change',upd);}});"
        "if(btn)btn.addEventListener('click',function(){md='"
        + mode
        + "';if(sa)sa.value='"
        + str(int(round(a_val * 10)))
        + "';if(sx)sx.value='"
        + str(int(round(x0_val * 10)))
        + "';"
        "if(sm){var btns=sm.querySelectorAll('button');for(var j=0;j<btns.length;j++)btns[j].setAttribute('aria-pressed',btns[j].getAttribute('data-val')===md?'true':'false');}upd();});upd();})();"
    )
    return _doc(
        register="instrument",
        title="导数符号、参数分界与切线",
        subtitle="比较导数的符号、驻点附近的单调性和过同一点的两条切线",
        body_html=body,
        script_js=js,
    )


def _build_hmath_normal_hist(params: dict[str, Any]) -> str:
    mode = _safe_str(params.get("mode"), "hist")
    if mode not in ("hist", "normal"):
        mode = "hist"
    mu = _safe_float(params.get("mu", 0.0), 0.0, lo=-2.0, hi=2.0)
    sigma = _safe_float(params.get("sigma", 1.0), 1.0, lo=0.5, hi=2.0)
    p_pct = _safe_int(params.get("p_pct", 50), 50, lo=20, hi=90)
    k_sig = _safe_int(params.get("k_sigma", 1), 1, lo=1, hi=3)
    hist_disp = "inline" if mode == "hist" else "none"
    norm_disp = "inline" if mode == "normal" else "none"
    seg_mode = _seg_group(
        "nh-mode",
        "切换频率直方图或正态分布模式",
        [("hist", "频率直方图"), ("normal", "正态分布 N(μ,σ²)")],
        mode,
    )
    body = f"""<section class="ctrl-bar">
  <label>统计模式: {seg_mode}</label>
  <label for="nh-p">百分位 <i>p</i>%: <strong id="nh-pv">{p_pct}%</strong>
    <input class="lk-slider" id="nh-p" type="range" min="20" max="90" value="{p_pct}" aria-label="调整百分位数 p%">
  </label>
  <label for="nh-mu">均值 &mu;: <strong id="nh-mv">{mu:.1f}</strong>
    <input class="lk-slider" id="nh-mu" type="range" min="-20" max="20" value="{int(round(mu * 10))}" aria-label="调整正态分布均值 μ">
  </label>
  <label for="nh-sig">标准差 &sigma;: <strong id="nh-sv">{sigma:.1f}</strong>
    <input class="lk-slider" id="nh-sig" type="range" min="5" max="20" value="{int(round(sigma * 10))}" aria-label="调整正态标准差 σ">
  </label>
  <label for="nh-k"><i>k</i>&sigma; 区间: <strong id="nh-kv">{k_sig}&sigma;</strong>
    <input class="lk-slider" id="nh-k" type="range" min="1" max="3" value="{k_sig}" aria-label="调整 1σ 2σ 3σ 区间">
  </label>
  <button type="button" id="nh-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <div class="lk-kpi"><span>当前模式</span><strong id="nh-k-m">{'频率直方图' if mode == 'hist' else '正态分布'}</strong></div>
  <div class="lk-kpi"><span>百分位 / 参数</span><strong id="nh-k-v">{p_pct}% / μ={mu:.1f}, σ={sigma:.1f}</strong></div>
  <div class="lk-kpi"><span>累计面积或中心概率</span><strong id="nh-k-p">—</strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="频率分布直方图面积与正态分布3σ曲线">
      <title>频率分布直方图面积与正态分布 3σ 原则</title>
      <desc>展示直方图面积等于频率与百分位累加定位，以及正态曲线对称轴和 3σ 概率区间</desc>
      {_defs_4layer("nh")}
      <defs><clipPath id="nh-plot-clip"><rect x="60" y="28" width="520" height="284" rx="4"/></clipPath></defs>
      <rect x="0" y="0" width="640" height="400" fill="url(#nh-dots)"></rect>
      <line x1="60" y1="306" x2="580" y2="306" stroke="var(--text)" stroke-width="2" marker-end="url(#nh-ah-txt)"></line>
      <g id="nh-g-hist" style="display:{hist_disp}">
        <rect x="85" y="231" width="92" height="75" fill="url(#nh-g-info)" stroke="var(--text)" stroke-width="1.8"></rect>
        <rect x="177" y="156" width="92" height="150" fill="url(#nh-g-info)" stroke="var(--text)" stroke-width="1.8"></rect>
        <rect x="269" y="96" width="92" height="210" fill="url(#nh-g-acc)" stroke="var(--accent)" stroke-width="2.2" filter="url(#nh-glow)"></rect>
        <rect x="361" y="186" width="92" height="120" fill="url(#nh-g-info)" stroke="var(--text)" stroke-width="1.8"></rect>
        <rect x="453" y="261" width="92" height="45" fill="url(#nh-g-info)" stroke="var(--text)" stroke-width="1.8"></rect>
        {"".join(f'<text class="ts" x="{85 + index * 92}" y="338" text-anchor="middle">{50 + 10 * index}</text>' for index in range(6))}
        {"".join(f'<text class="ts lk-halo" data-nh-freq="{index}" x="{131 + index * 92 + (24 if index == 2 else 0)}" y="{296 - height}" text-anchor="middle">{height / 600:.3f}</text>' for index, height in enumerate([75, 150, 210, 120, 45]))}
        <line id="nh-pline" x1="315" y1="68" x2="315" y2="322" stroke="var(--accent)" stroke-width="2.8" stroke-dasharray="6 4"></line>
        <text class="ve-el" id="nh-plbl" x="324" y="52">p=50% 分位线</text>
        <text class="th" x="320" y="362" text-anchor="middle">柱顶数字表示各组频率</text>
      </g>
      <g id="nh-g-norm" style="display:{norm_disp}">
        <g clip-path="url(#nh-plot-clip)">
          <path id="nh-shade" fill="url(#nh-g-acc)" stroke="none" d="M180 306"></path>
          <path id="nh-bell" class="ve-e" d="M80 306" stroke-width="3"></path>
          <line id="nh-muline" x1="320" y1="54" x2="320" y2="306" stroke="var(--text)" stroke-dasharray="4 3" stroke-width="1.6"></line>
        </g>
        {''.join(f'<text class="ts" x="{320 + 30 * tick}" y="326" text-anchor="middle">{tick}</text>' for tick in range(-8, 9, 2))}
        <text class="ve-el lk-var" id="nh-nprob" x="320" y="29" text-anchor="middle">P(|X−μ|≤σ) ≈ 0.6827</text>
        <text class="th" x="320" y="362" text-anchor="middle">N(μ, σ<tspan dy="-0.35em" font-size="0.72em">2</tspan><tspan dy="0.35em">) 总面积 ∫f(x)dx = 1</tspan></text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>直方图每块矩形<strong>面积</strong>等于频率（纵轴为频率/组距）；正态记号 <i>N</i>(&mu;, &sigma;<sup>2</sup>) 第二参数是方差。</figcaption>
  <ol class="ve-cap">
    <li>直方图纵轴高度 &times; 组距 = 频率，全部矩形面积之和恒为 1。</li>
    <li>直方图中按组内均匀分布估计百分位数。有原始样本时先按升序排列，令 <i>i</i>=<i>n</i>·<i>p</i>%（0&lt;<i>p</i>&lt;100）。若 <i>i</i> 为整数，取第 <i>i</i> 项与第 (<i>i</i>+1) 项的平均数，否则取第 ⌈<i>i</i>⌉ 项。</li>
    <li>正态曲线关于 <i>x</i>=&mu; 对称：1&sigma; 约 0.6827，2&sigma; 约 0.9545，3&sigma; 约 0.9973。</li>
  </ol>
</figure>
<div class="readout">
  <span class="pill" id="nh-out">从左侧累计矩形面积，估计百分位数</span>
  <span class="pill" id="nh-tail">单侧尾概率</span>
</div>"""
    js = (
        "(function(){var sm=document.getElementById('nh-mode'),sp=document.getElementById('nh-p'),smu=document.getElementById('nh-mu'),"
        "ss=document.getElementById('nh-sig'),sk=document.getElementById('nh-k'),"
        "pv=document.getElementById('nh-pv'),mvEl=document.getElementById('nh-mv'),sv=document.getElementById('nh-sv'),kv=document.getElementById('nh-kv'),"
        "gh=document.getElementById('nh-g-hist'),gn=document.getElementById('nh-g-norm'),"
        "pl=document.getElementById('nh-pline'),plb=document.getElementById('nh-plbl'),"
        "bl=document.getElementById('nh-bell'),sh=document.getElementById('nh-shade'),ml=document.getElementById('nh-muline'),np=document.getElementById('nh-nprob'),"
        "km=document.getElementById('nh-k-m'),kvl=document.getElementById('nh-k-v'),kp=document.getElementById('nh-k-p'),"
        "out=document.getElementById('nh-out'),tl=document.getElementById('nh-tail'),btn=document.getElementById('nh-reset'),md="
        + _js_str(mode)
        + ";"
        "var freqs=[0.125,0.25,0.35,0.20,0.075],probs=[0.682689492137086,0.954499736103642,0.997300203936740];"
        "function sync(){if(!sm)return;sm.querySelectorAll('button').forEach(function(b){b.setAttribute('aria-pressed',b.getAttribute('data-val')===md?'true':'false');});}"
        "function upd(){var pp=sp?+sp.value:50,muV=smu?(+smu.value)/10:0.0,sg=ss?(+ss.value)/10:1.0,ks=sk?+sk.value:1;"
        "if(pv)pv.textContent=pp+'%';if(mvEl)mvEl.textContent=muV.toFixed(1);if(sv)sv.textContent=sg.toFixed(1);if(kv)kv.textContent=ks+'σ';"
        "if(gh)gh.style.display=md==='hist'?'inline':'none';if(gn)gn.style.display=md==='normal'?'inline':'none';"
        "var target=pp/100,acc=0,px=85,val=50;"
        "for(var i=0;i<5;i++){if(acc+freqs[i]>=target){var frac=(target-acc)/freqs[i];px=85+i*92+frac*92;val=50+i*10+frac*10;break;}acc+=freqs[i];}"
        "if(pl){pl.setAttribute('x1',px.toFixed(1));pl.setAttribute('x2',px.toFixed(1));}"
        "document.querySelectorAll('[data-nh-freq]').forEach(function(label){"
        "var center=131+Number(label.dataset.nhFreq)*92,offset=px-center;"
        "label.setAttribute('x',center+(Math.abs(offset)<23?(offset>0?-24:24):0));});"
        "if(plb){plb.setAttribute('x',(Math.min(460,px+8)).toFixed(1));plb.textContent='p='+pp+'% -> '+val.toFixed(1);}"
        "var scX=30,densH=255,normC=1/(sg*Math.sqrt(2*Math.PI));"
        "function pdfY(xv){var z=(xv-muV)/sg;return 306-normC*Math.exp(-0.5*z*z)*densH;}"
        "var bPts=[],sPts=[];"
        "for(var j=0;j<=340;j++){var xv=-8.5+j/20,x=320+xv*scX,y=pdfY(xv);"
        "bPts.push((j===0?'M':'L')+x.toFixed(1)+' '+y.toFixed(1));}"
        "var xLo=muV-ks*sg,xHi=muV+ks*sg;sPts.push('M'+(320+xLo*scX).toFixed(1)+' 306');"
        "for(var k=0;k<=200;k++){var xk=xLo+(xHi-xLo)*k/200,pxk=320+xk*scX,yk=pdfY(xk);"
        "sPts.push('L'+pxk.toFixed(1)+' '+yk.toFixed(1));}sPts.push('L'+(320+xHi*scX).toFixed(1)+' 306 Z');"
        "if(bl)bl.setAttribute('d',bPts.join(' '));if(sh)sh.setAttribute('d',sPts.join(' '));"
        "var muPx=320+muV*scX;if(ml){ml.setAttribute('x1',muPx.toFixed(1));ml.setAttribute('x2',muPx.toFixed(1));}"
        "var pr=probs[ks-1],tail=(1-pr)/2;"
        "if(np)np.textContent='P(|X-μ|≤'+ks+'σ) ≈ '+pr.toFixed(4);"
        "if(km)km.textContent=md==='hist'?'频率直方图':'正态分布';if(kvl)kvl.textContent=md==='hist'?pp+'%':'μ='+muV.toFixed(1)+', σ='+sg.toFixed(1);if(kp)kp.textContent=md==='hist'?target.toFixed(2):'≈'+pr.toFixed(4);"
        "if(md==='hist'){if(out)out.textContent='直方图 '+pp+'% 分位数估计值 ≈ '+val.toFixed(1)+' (累计面积 '+target.toFixed(2)+')';"
        "if(tl)tl.textContent='总面积=1.00 | 中位数估计值≈73.6';}"
        "else{if(out)out.textContent='N('+muV.toFixed(1)+', '+sg.toFixed(1)+'²) 中心 '+ks+'σ 面积 ≈ '+pr.toFixed(4);"
        "if(tl)tl.textContent='单侧尾概率 P(X > μ+'+ks+'σ) ≈ '+tail.toFixed(5);}}"
        "[sp,smu,ss,sk].forEach(function(el){if(el)el.addEventListener('input',upd);if(el)el.addEventListener('change',upd);});"
        "if(sm)sm.addEventListener('click',function(e){var b=e.target.closest('button');if(!b)return;md=b.getAttribute('data-val')||'hist';sync();upd();});"
        "if(btn)btn.addEventListener('click',function(){md="
        + _js_str(mode)
        + ";if(sp)sp.value='"
        + str(p_pct)
        + "';if(smu)smu.value='"
        + str(int(round(mu * 10)))
        + "';if(ss)ss.value='"
        + str(int(round(sigma * 10)))
        + "';if(sk)sk.value='"
        + str(k_sig)
        + "';sync();upd();});sync();upd();})();"
    )
    return _doc(
        register="instrument",
        title="频率直方图面积与正态分布 3σ 仪",
        subtitle="切换频率直方图面积分位数与正态分布 N(μ, σ²) 三西格玛区间",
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


def _build_hmath_seq_induction(params: dict[str, Any]) -> str:
    mode = _safe_str(params.get("mode"), "telescope")
    if mode not in ("arith_geom", "telescope", "induction"):
        mode = "telescope"
    n_terms = _safe_int(params.get("n", 6), 6, lo=2, hi=10)
    ratio = _safe_float(params.get("q", 2.0), 2.0, lo=-2.0, hi=3.0)
    seg_mode = _seg_group(
        "hsq-mode",
        "切换数列递推裂项与数学归纳法",
        [
            ("arith_geom", "等差/等比与Sn"),
            ("telescope", "裂项相消步进"),
            ("induction", "数学归纳法链"),
        ],
        mode,
    )
    body = f"""<section class="ctrl-bar">
  {seg_mode}
  <label for="hsq-n">项数 n: <strong id="hsq-nv">{n_terms}</strong>
    <input class="lk-slider" id="hsq-n" type="range" min="2" max="10" value="{n_terms}" aria-label="调整数列项数 n">
  </label>
  <label for="hsq-q">公差 d 与递推倍数 q（同值）: <strong id="hsq-qv">{ratio:.1f}</strong>
    <input class="lk-slider" id="hsq-q" type="range" min="-20" max="30" value="{int(round(ratio * 10))}" aria-label="调整公差和递推倍数">
  </label>
  <button type="button" id="hsq-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <div class="lk-kpi"><span>模式</span><strong id="hsq-k1">裂项相消</strong></div>
  <div class="lk-kpi"><span>第 n 项 / 步进</span><strong id="hsq-k2">n = {n_terms}</strong></div>
  <div class="lk-kpi"><span>求和/推证结果</span><strong id="hsq-k3"><i>S</i><sub><i>n</i></sub></strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="数列通项前n项和裂项相消与数学归纳法推证图">
      <title>数列递推、裂项相消与数学归纳法实验室</title>
      <desc>分别用柱形图比较两列的正负和变化，用分式配对演示相消，用求和公式演示归纳法</desc>
      {_defs_4layer("hsq")}
      <rect width="640" height="400" rx="10" fill="var(--surface)" stroke="var(--border)"/>
      <rect width="640" height="400" rx="10" fill="url(#hsq-dots)"/>
      <g id="hsq-stage" data-s="1"></g>
      <text class="th lk-halo" id="hsq-foot" x="320" y="372" text-anchor="middle">由前 n 项和求通项时检验首项</text>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>由前 <i>n</i> 项和 <i>S</i><sub><i>n</i></sub> 反求通项 <i>a</i><sub><i>n</i></sub> 时必须分段检验 <i>n</i>=1；数学归纳法缺“奠基”或缺“利用归纳假设”均无效。</figcaption>
  <ol class="ve-cap">
    <li>两列的首项均为 1。左图每次加 <i>d</i>，右图每次乘 <i>q</i>。按等比数列定义，公比非零。<i>q</i>=1 时前 <i>n</i> 项和为 <i>n</i>，<i>q</i>≠0 且 <i>q</i>≠1 时为 (1−<i>q</i><sup>n</sup>)/(1−<i>q</i>)。两图分别按最大绝对值缩放。</li>
    <li>裂项相消 1/[<i>n</i>(<i>n</i>+1)] = 1/<i>n</i> &minus; 1/(<i>n</i>+1) 中间相邻正负抵消，仅留头尾。</li>
    <li>数学归纳法两步缺一不可：验证 <i>n</i> = <i>n</i><sub>0</sub> 成立 + 假设 <i>n</i> = <i>k</i> 成立推证 <i>n</i> = <i>k</i>+1。</li>
  </ol>
</figure>"""
    js = (
        "(function(){"
        + _JS_SEG_HELPER
        + "var sn=document.getElementById('hsq-n'),sq=document.getElementById('hsq-q'),nv=document.getElementById('hsq-nv'),qv=document.getElementById('hsq-qv'),"
        "k1=document.getElementById('hsq-k1'),k2=document.getElementById('hsq-k2'),k3=document.getElementById('hsq-k3'),"
        "stg=document.getElementById('hsq-stage'),ft=document.getElementById('hsq-foot'),btn=document.getElementById('hsq-reset');"
        "var NS=(document.querySelector('svg')||{}).namespaceURI||'';"
        "function mk(t,a){var e=document.createElementNS(NS,t);for(var k in a)e.setAttribute(k,String(a[k]));return e;}"
        "function upd(){var md=_gs('hsq-mode','telescope'),n=sn?+sn.value:6,q=sq?+sq.value/10:2.0;"
        "if(nv)nv.textContent=String(n);if(qv)qv.textContent=q.toFixed(1);"
        "if(stg){while(stg.firstChild)stg.removeChild(stg.firstChild);}"
        """
        function label(x,y,txt,cls){
          var el=mk('text',{x:x,y:y,'text-anchor':'middle','class':cls||'t'});
          el.textContent=txt;stg.appendChild(el);
        }
        function fmt(z){return String(Number(z.toPrecision(11)));}
        function bars(x,vals){
          var base=184,bw=260/n,scale=110/Math.max.apply(null,vals.map(Math.abs));
          stg.appendChild(mk('line',{x1:x,y1:base,x2:x+260,y2:base,stroke:'var(--border-bright)','stroke-width':1.5}));
          for(var j=0;j<n;j++){
            var v=vals[j],h=Math.abs(v)*scale;
            stg.appendChild(mk('rect',{x:x+j*bw+3,y:v>0?base-h:base,width:bw-6,height:h,rx:2,
              fill:v>=0?'var(--info)':'var(--accent)'}));
            label(x+(j+0.5)*bw,314,String(j+1),'ts');
          }
        }
        if(md==='arith_geom'){
          var ar=[],ge=[],sa=0,sg=0;
          for(var i=0;i<n;i++){
            ar.push(1+i*q);ge.push(i===0?1:Math.pow(q,i));sa+=ar[i];sg+=ge[i];
          }
          bars(36,ar);bars(344,ge);
          label(166,46,'等差数列 d='+q.toFixed(1),'th');
          label(474,46,q===0?'递推倍数为 0':'等比数列 q='+q.toFixed(1),'th');
          label(166,342,'前 '+n+' 项和为 '+fmt(sa));
          label(474,342,'前 '+n+' 项和为 '+fmt(sg));
          k1.textContent='首项均为 1';
          k2.textContent='左 '+fmt(ar[n-1])+'，右 '+fmt(ge[n-1]);
          k3.textContent='左 '+fmt(sa)+'，右 '+fmt(sg);
          ft.textContent=q===0?'右列含零项，不是等比数列':q===1?'公比为 1，右列各项均为 1':'右列求和 (1−qⁿ)/(1−q)';
        }else if(md==='telescope'){
          for(var i=1;i<=n;i++){
            var row=Math.floor((i-1)/5),size=Math.min(5,n-5*row);
            var x=320-size*60+((i-1)%5)*120,y=(n>5?65:130)+row*135;
            var keep=i===1||i===n;
            stg.appendChild(mk('rect',{x:x+4,y:y,width:112,height:96,rx:8,
              fill:keep?'url(#hsq-g-acc)':'var(--bg)',stroke:keep?'var(--accent)':'var(--border-bright)','stroke-width':1.6}));
            label(x+60,y+35,'1/'+i+' − 1/'+(i+1),'t');
            label(x+60,y+70,i===1?'保留 1':i===n?'保留 −1/'+(n+1):'与相邻项抵消','ts');
          }
          k1.textContent='裂项相消';k2.textContent='前 '+n+' 项';k3.textContent='1 − 1/'+(n+1)+' = '+n+'/'+(n+1);
          ft.textContent='保留首项正分数与末项负分数';
        }else{
          label(320,54,'命题  1 + 2 + … + n = n(n+1)/2','th');
          label(320,113,'起点  n=1，等式两边都为 1');
          label(320,156,'设 k≥1 时 Sₖ=k(k+1)/2');
          label(320,199,'Sₖ₊₁ = Sₖ + k + 1');
          label(320,242,'= k(k+1)/2 + k + 1');
          label(320,285,'= (k+1)(k+2)/2','ve-el');
          k1.textContent='数学归纳法';k2.textContent='由 k 推到 k+1';k3.textContent='S_'+n+' = '+(n*(n+1)/2);
          ft.textContent='对一切正整数 n 成立';
        }}
        """
        "_bs('hsq-mode',upd);"
        "[sn,sq].forEach(function(el){if(el){el.addEventListener('input',upd);el.addEventListener('change',upd);}});"
        "if(btn)btn.addEventListener('click',function(){_ss('hsq-mode','"
        + mode
        + "');if(sn)sn.value='"
        + str(n_terms)
        + "';if(sq)sq.value='"
        + str(int(round(ratio * 10)))
        + "';upd();});upd();})();"
    )
    return _doc(
        register="paper",
        title="数列递推、裂项相消与数学归纳法步进仪",
        subtitle="比较等差与等比数列，观察分式相消，再用归纳法证明前 n 个正整数之和",
        body_html=body,
        script_js=js,
    )
