"""High School Math Kit v2 interactive templates with lazy geometry builders."""

from __future__ import annotations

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
    from .j_math import _math_script

    amp = round(100 * _safe_float(params.get("A"), 2, lo=0.5, hi=3)) / 100
    omega = round(10 * _safe_float(params.get("omega"), 2, lo=0.5, hi=4)) / 10
    phi = round(100 * _safe_float(params.get("phi"), 1.05, lo=-3.14, hi=3.14)) / 100
    mode = "scale_first" if params.get("path") == "scale_first" else "shift_first"
    paths = _seg_group(
        "tw-path",
        "选择变换顺序",
        [("shift_first", "先平移"), ("scale_first", "先伸缩")],
        mode,
    )
    style = """<style>
#tw-panel label{display:grid;grid-template-columns:auto auto;align-items:center;justify-content:space-between;
  flex:1 1 128px;gap:4px;min-width:0;font-variant-numeric:tabular-nums}
#tw-panel .lk-slider{grid-column:1/-1;width:100%;margin:4px 0;min-width:0}
#tw-panel .lk-seg{flex-wrap:wrap;gap:2px}
#tw-kpi .lk-kpi{white-space:normal;max-width:100%;flex-wrap:wrap}
#tw-key{display:flex;flex-wrap:wrap;justify-content:center;gap:6px 18px;margin:8px 0;font-size:13px}
#tw-key span{display:inline-flex;align-items:center;gap:6px}
#tw-key span::before{content:"";width:22px;border-top:2px dashed}
#tw-base-lbl{color:var(--text-2)}
#tw-mid-lbl{color:var(--info)}
#tw-key #tw-target-lbl{color:var(--accent)}
#tw-key #tw-target-lbl::before{border-top:3px solid}
#tw-readout{display:flex;flex-wrap:wrap;gap:6px 18px;justify-content:center;margin-top:6px;font-variant-numeric:tabular-nums}
#tw-readout span{white-space:nowrap}
#tw-readout strong{color:var(--accent)}
#tw-order{margin:6px 0;font-size:14px;line-height:1.55}
@media(max-width:520px){.frame:not(.lk-expanded) .ve-svg text{font-size:25px}}
</style>"""
    body = f"""<section class="ctrl-bar" id="tw-panel">
  <label for="tw-a">振幅 A <strong id="tw-av">{amp:.2f}</strong>
    <input id="tw-a" class="lk-slider" type="range" min="0.5" max="3" step="0.01" value="{amp:.2f}" aria-label="调整振幅">
  </label>
  <label for="tw-w">角频率 ω <strong id="tw-wv">{omega:.1f}</strong>
    <input id="tw-w" class="lk-slider" type="range" min="0.5" max="4" step="0.1" value="{omega:.1f}" aria-label="调整角频率">
  </label>
  <label for="tw-p">初相 φ <strong id="tw-pv">{phi:.2f}</strong>
    <input id="tw-p" class="lk-slider" type="range" min="-3.14" max="3.14" step="0.01" value="{phi:.2f}" aria-label="调整初相，单位为弧度">
  </label>
  {paths}
  <button type="button" id="tw-reset" data-go="reset" aria-label="重置参数和变换顺序">重置</button>
</section>
<div class="lk-kpi-bar" id="tw-kpi">
  <span id="tw-eq" class="lk-kpi">y = A sin(ωx + φ)</span>
  <span id="tw-period" class="lk-kpi">T = 2π/ω</span>
</div>
<div id="tw-order" aria-live="polite">比较两种变换得到的中间曲线。</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div id="tw-key">
    <span id="tw-base-lbl">sin x</span><span id="tw-mid-lbl">sin(x+φ)</span>
    <span id="tw-target-lbl">A sin(ωx+φ)</span>
  </div>
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 636 337" role="img" aria-label="旋转向量和正弦波的纵坐标">
      <title>初相和水平位移</title>
      <desc>左侧半径为 A 的圆上，向量终点和曲线在 x=0 处的点等高。空心点是相位为零的点。</desc>
      {_defs_4layer("htw")}
      <rect width="636" height="337" rx="10" fill="var(--surface)" stroke="var(--border)"/>
      <rect width="636" height="337" rx="10" fill="url(#htw-dots)"/>
      <path d="M14 157H216M115 53V261 M236 157H612M420 53V261" stroke="var(--border-bright)" stroke-width="1.8"/>
      <path d="M248 53V261M334 53V261M506 53V261M592 53V261" stroke="var(--border-bright)" stroke-dasharray="3 6" opacity=".65"/>
      <text class="th" x="115" y="34" text-anchor="middle">R = A</text>
      <text class="th" x="420" y="34" text-anchor="middle">y(0) = A sin φ</text>
      <circle id="tw-ucirc" cx="115" cy="157" r="60" fill="url(#htw-g-info)" fill-opacity=".26" stroke="var(--info)" stroke-width="2.3"/>
      <path id="tw-arc" fill="none" stroke="var(--accent)" stroke-width="2.7"/>
      <line id="tw-uvec" x1="115" y1="157" x2="175" y2="157" stroke="var(--accent)" stroke-width="3"/>
      <line id="tw-proj" x1="175" y1="157" x2="420" y2="157" stroke="var(--accent)" stroke-width="1.8" stroke-dasharray="5 5"/>
      <circle id="tw-udot" cx="175" cy="157" r="6" fill="var(--accent)" stroke="var(--surface)" stroke-width="2"/>
      <g data-s="1">
        <path id="tw-base" fill="none" stroke="var(--text-2)" stroke-dasharray="3 6" stroke-width="2.2"/>
      </g>
      <g data-s="2">
        <path id="tw-mid" fill="none" stroke="var(--info)" stroke-dasharray="9 4" stroke-width="2.8"/>
      </g>
      <g data-s="3" data-ref="wave">
        <path id="tw-tar" fill="none" stroke="var(--accent)" stroke-width="3.8"/>
        <circle id="tw-value" cx="420" cy="157" r="6" fill="var(--accent)" stroke="var(--surface)" stroke-width="1.8"/>
        <circle id="tw-zero" cx="420" cy="157" r="8" fill="none" stroke="var(--ok)" stroke-width="3.6"/>
        <line id="tw-ruler" x1="420" y1="309" x2="420" y2="309" stroke="var(--ok)" stroke-width="3"/>
        <path id="tw-arrow" fill="var(--ok)"/>
      </g>
      <g text-anchor="middle">
        <text class="th" x="248" y="285">−2π</text>
        <text class="th" x="334" y="285">−π</text>
        <text class="th" x="420" y="285">0</text>
        <text class="th" x="506" y="285">π</text>
        <text class="th" x="592" y="285">2π</text>
        <text class="th" x="115" y="313" fill="var(--ok)">x₀ = −φ/ω</text>
      </g>
    </svg>
  </div>
  <div id="tw-readout"><span id="tw-value-lbl">y(0)</span><span id="tw-shift-lbl">x₀</span></div>
  <figcaption><span class="fig-n"></span>实心点等高。空心点标出相位为零的位置，箭头从零指向这个横坐标。</figcaption>
  <ol class="ve-cap">
    <li>先平移时，水平位移为 −φ。接着将横坐标乘以 1/ω，得到 sin(ωx+φ)。</li>
    <li>先伸缩时，先得到 sin(ωx)，再沿横轴平移 −φ/ω。向右为正，向左为负。</li>
    <li>最后把所有纵坐标乘以 A。两种顺序的中间图像可能不同，最终图像相同。</li>
    <li>周期为 2π/ω。水平位移相差整周期会得到同一条曲线。图中标出相位为零的那个零点。</li>
  </ol>
</figure>"""
    js = """
function get(k){return document.getElementById('tw-'+k);}
function put(k,t){get(k).textContent=t;}
function set(k,o){Object.keys(o).forEach(function(a){get(k).setAttribute(a,o[a]);});}
var inputs=[get('a'),get('w'),get('p')];
var choices=Array.from(get('path').querySelectorAll('button'));
var start=choices.find(function(bt){return bt.getAttribute('aria-pressed')==='true';});
var choice=start,unit=86/Math.PI;
function trace(k,fn){
  var d=[];
  for(var j=0;j<=512;j++){
    var x=(j-256)*Math.PI/128;
    d.push((j?'L':'M')+(420+x*unit).toFixed(4)+' '+(157-30*fn(x)).toFixed(5));
  }
  set(k,{d:d.join(' ')});
}
function fmt(n){return Number(n.toFixed(4)).toString().replace('-','−');}
function draw(){
  var A=+inputs[0].value,w=+inputs[1].value,p=+inputs[2].value;
  var first=choice.value==='shift_first';
  var h=-p/w,zx=420+unit*h,r=30*A,y0=A*Math.sin(p);
  put('av',A.toFixed(2));put('wv',w.toFixed(1));put('pv',p.toFixed(2));
  put('eq','y = '+fmt(A)+' sin('+fmt(w)+'x'+(p<0?' − ':' + ')+fmt(Math.abs(p))+')');
  put('period','T = 2π/ω ≈ '+fmt(2*Math.PI/w));
  put('mid-lbl',first?'sin(x+φ)':'sin(ωx)');
  var code=first?'−φ = '+fmt(-p):'−φ/ω ≈ '+fmt(h);
  var scale='1/ω ≈ '+fmt(1/w);
  var prefix=en?en.move:'水平位移 ';
  var factor=en?en.factor:'横坐标乘 ';
  put('order',first?prefix+code+' → '+factor+scale:factor+scale+' → '+prefix+code);
  var dx=r*Math.cos(p),dy=-30*y0,ux=115+dx,uy=157+dy;
  var m=Math.min(24,r*0.68);
  var endX=115+m*Math.cos(p),endY=157-m*Math.sin(p);
  set('arc',{d:p===0?'':'M'+(115+m)+' 157 A'+m+' '+m+' 0 0 '+(p>0?0:1)+' '+endX+' '+endY});
  set('ucirc',{r:r});
  set('uvec',{x2:ux,y2:uy});set('udot',{cx:ux,cy:uy});
  set('proj',{x1:ux,y1:uy,y2:uy});set('value',{cy:uy});
  trace('base',Math.sin);
  trace('mid',function(x){return first?Math.sin(x+p):Math.sin(w*x);});
  trace('tar',function(x){return A*Math.sin(w*x+p);});
  set('zero',{cx:zx});set('ruler',{x2:zx});
  get('ruler').style.display=p===0?'none':'inline';
  var side=zx>420?1:-1,back=zx-side*Math.min(12,Math.abs(zx-420));
  set('arrow',{d:p===0?'':'M'+zx+' 309 L'+back+' 303 L'+back+' 315 Z'});
  put('value-lbl','y(0) ≈ '+fmt(y0));
  var sense=h===0?(en?en.same:'无平移'):h>0?(en?en.right:'真实右移'):(en?en.left:'真实左移');
  put('shift-lbl','x₀ ≈ '+fmt(h)+'  ·  '+sense);
  choices.forEach(function(b){
    b.setAttribute('aria-pressed',String(b===choice));
    b.setAttribute('role','radio');
    b.setAttribute('aria-checked',String(b===choice));
    b.tabIndex=b===choice?0:-1;
  });
}
choices.forEach(function(b){
  b.addEventListener('click',function(){choice=b;draw();});
  b.addEventListener('keydown',function(e){
    if(['ArrowLeft','ArrowRight','ArrowUp','ArrowDown'].includes(e.key)){
      e.preventDefault();choice=choices[1-choices.indexOf(b)];draw();choice.focus();
    }
  });
});
inputs.forEach(function(control){
  control.addEventListener('input',draw);control.addEventListener('change',draw);
});
get('reset').addEventListener('click',function(){
  inputs.forEach(function(control){control.value=control.defaultValue;});
  choice=start;draw();
});
draw();
"""
    return _doc(
        register="blueprint",
        title="正弦波的平移与伸缩",
        subtitle="切换变换顺序，对比中间曲线，再看哪一个零点对应相位零。",
        body_html=style + body,
        script_js=_math_script("hmath_trig_wave_v1", js),
    )


def _build_hmath_exp_log_inv(params: dict[str, Any]) -> str:
    from .j_math import _math_script

    a = round(_safe_float(params.get("a"), 2.0, lo=0.2, hi=4.0) * 10) / 10
    xm = _safe_int(params.get("x_max"), 6, lo=4, hi=20)
    diag = " checked" if _parse_flag(params.get("show_diag"), True) else ""
    power = " checked" if _parse_flag(params.get("show_pow")) else ""
    direction = "常函数" if a == 1 else ("严格递增" if a > 1 else "严格递减")
    style = """<style>
#el-panel label[for=el-a],#el-panel label[for=el-xm],#el-panel label[for=el-t]{
  display:grid;grid-template-columns:minmax(0,1fr) auto;gap:3px 8px;align-items:center;flex:1 1 155px;min-width:0
}
#el-panel .lk-slider{grid-column:1/-1;min-width:0;width:100%;margin:3px 0}
#el-pair{display:flex;flex-wrap:wrap;gap:5px 16px;justify-content:center;font-variant-numeric:tabular-nums}
#el-pair strong{white-space:nowrap;font-size:14px}
#el-e-txt{color:var(--accent)}
#el-exp-key{fill:var(--accent)}
#el-log-key{fill:var(--info)}
#el-pow-key{fill:var(--ok)}
#el-l-txt{color:var(--info)}
#el-kpis .lk-kpi{white-space:normal;max-width:100%;flex-wrap:wrap}
#el-mono,#el-cmp{display:block;line-height:1.5;margin:4px 0}
#el-cmp[hidden]{display:none}
@media(max-width:520px){.frame:not(.lk-expanded) .ve-svg text{font-size:24px}}
</style>"""
    body = f"""<section class="ctrl-bar" id="el-panel">
  <label for="el-a">底数 a <strong id="el-av">{a:.1f}</strong>
    <input class="lk-slider" id="el-a" type="range" min="0.2" max="4" step="0.1" value="{a:.1f}" aria-label="调整底数 a">
  </label>
  <label for="el-t">取点 t <strong id="el-tv">0.5</strong>
    <input class="lk-slider" id="el-t" type="range" min="0" max="1" step="0.1" value="0.5" aria-label="调整指数曲线上点 A 的横坐标">
  </label>
  <label for="el-xm">坐标上限 <strong id="el-xmv">{xm}</strong>
    <input class="lk-slider" id="el-xm" type="range" min="4" max="20" step="1" value="{xm}" aria-label="同时调整两轴上限">
  </label>
  <label for="el-diag"><input id="el-diag" type="checkbox"{diag} aria-label="显示对称轴及连线"> 显示 y=x</label>
  <label for="el-pow"><input id="el-pow" type="checkbox"{power} aria-label="加入二次函数对比"> 对比 x²</label>
  <button type="button" id="el-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" id="el-kpis" aria-live="polite">
  <div class="lk-kpi"><span id="el-k-a">a={a:.1f}</span><strong id="el-k-m">{direction}</strong></div>
  <div class="lk-kpi"><span id="el-x-label">x={xm}</span><strong id="el-k-e">aˣ ≈ {a**xm:.5g}</strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div id="el-pair" aria-live="polite"><strong id="el-e-txt">A(t, aᵗ)</strong><strong id="el-l-txt">B(aᵗ, t)</strong></div>
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 550 558" role="img" aria-label="指数与对数图像的对称关系">
      <title>交换横纵坐标</title>
      <desc>两轴等比例。底数为一时保留常函数，不画对数曲线。</desc>
      {_defs_4layer("el")}
      <rect x="40" y="48" width="448" height="448" fill="url(#el-dots)"/>
      <path d="M40 48H488V496H40Z" stroke="var(--border-bright)" stroke-dasharray="3 6" fill="none"/>
      <g stroke="var(--text)" stroke-width="1.7" marker-end="url(#el-ah-txt)">
        <path d="M30 368H510"/><path d="M168 502V24"/>
      </g>
      <text class="t lk-halo" x="519" y="375">x</text>
      <text class="t lk-halo" x="185" y="30">y</text>
      <text class="t lk-halo" x="155" y="395" text-anchor="end">O</text>
      <text class="t lk-halo" id="el-max-x" x="488" y="398" text-anchor="middle">{xm}</text>
      <text class="t lk-halo" id="el-max-y" x="149" y="56" text-anchor="end">{xm}</text>
      <g id="el-diag-l" stroke="var(--text)" stroke-width="2" opacity="0.72">
        <path d="M40 496L488 48" stroke-dasharray="8 6"/>
        <line id="el-join" stroke-dasharray="4 4"/>
      </g>
      <path id="el-pow-p" fill="none" stroke="var(--ok)" stroke-dasharray="8 5" stroke-width="3"/>
      <g data-s="1" fill="var(--accent)">
        <path id="el-exp" d="M168 315" fill="none" stroke="var(--accent)" stroke-width="3.8"/>
        <circle id="el-e-dot" cx="168" cy="{368 - 320 / xm:.4f}" r="4.5"/>
        <circle id="el-a-dot" r="7" stroke="var(--text)" stroke-width="1.6"/>
      </g>
      <g data-s="2" id="el-log-curve" fill="var(--info)">
        <path id="el-log" d="M221 368" fill="none" stroke="var(--info)" stroke-width="3.8"/>
        <circle id="el-l-dot" cx="{168 + 320 / xm:.4f}" cy="368" r="4.5"/>
        <circle id="el-b-dot" r="7" stroke="var(--text)" stroke-width="1.6"/>
      </g>
      <g data-s="3">
        <text class="th lk-halo" id="el-exp-key" x="47" y="536" fill="var(--accent)">y=aˣ</text>
        <text class="th lk-halo" id="el-pow-key" x="260" y="536" text-anchor="middle" fill="var(--ok)">y=x²</text>
        <text class="th lk-halo" id="el-log-key" x="480" y="536" text-anchor="end" fill="var(--info)">y=logₐ x</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>图中的小圆点标出 (0, 1) 和反函数存在时的 (1, 0)。</figcaption>
  <span id="el-mono" aria-live="polite">改变取点位置，观察 A、B 的坐标。</span>
  <span id="el-cmp" hidden></span>
  <ol class="ve-cap">
    <li>底数 a&gt;0 且 a≠1 时，指数函数过 (0, 1)，值域是全体正数。对数函数过 (1, 0)，真数必须为正。</li>
    <li>底数大于一时，两函数都严格递增。底数介于零与一之间时，两函数都严格递减。</li>
    <li>底数为一时，y=1 是常函数，没有反函数。对数以一为底无定义。</li>
    <li>对于给定的 a&gt;1，x 足够大时 aˣ 会超过 x²。一次比较只能说明当前取值处的大小关系。</li>
  </ol>
</figure>"""
    js = """
var get=function(id){return document.getElementById('el-'+id);};
var sliders=[get('a'),get('t'),get('xm')], checks=[get('diag'),get('pow')];
function show(id,flag){get(id).style.display=flag?'':'none';}
function put(id,text){get(id).textContent=text;}
function coord(id,x,y){
  var p=get(id);p.setAttribute('cx',x);p.setAttribute('cy',y);
}
function draw(){
  var a=+sliders[0].value,t=+sliders[1].value,xm=+sliders[2].value;
  var valid=a!==1,scale=320/xm,ox=168,oy=368;
  var exp=[],log=[],square=[];
  function point(u,v){return (ox+u)+' '+(oy-v);}
  // Exchange each sampled point's coordinates. Both axes have the same scale and bounds.
  for(var u=-128;u<=320;u++){
    var x=u/scale,v=scale*Math.pow(a,x),q=scale*x*x;
    if(v<=320){
      exp.push(point(u,v));
      if(valid)log.push(point(v,u));
    }
    if(q<=320)square.push(point(u,q));
  }
  function curve(id,points){get(id).setAttribute('d',points.length?'M'+points.join('L'):'');}
  curve('exp',exp);curve('log',log);curve('pow-p',square);
  coord('e-dot',ox,oy-scale);coord('l-dot',ox+scale,oy);
  var y=Math.pow(a,t),ax=ox+scale*t,ay=oy-scale*y,bx=ox+scale*y,by=oy-scale*t;
  coord('a-dot',ax,ay);coord('b-dot',bx,by);
  var link=get('join');
  link.setAttribute('x1',ax);link.setAttribute('y1',ay);
  link.setAttribute('x2',bx);link.setAttribute('y2',by);
  show('log-curve',valid);show('log-key',valid);show('join',valid);
  show('diag-l',checks[0].checked);show('pow-p',checks[1].checked);
  show('pow-key',checks[1].checked);
  put('av',a.toFixed(1));put('tv',t.toFixed(1));put('xmv',xm);
  put('max-x',xm);put('max-y',xm);put('k-a','a='+a.toFixed(1));
  var yt=String(+y.toFixed(3)),xt=String(t);
  put('e-txt','A ('+xt+', '+yt+')');
  put('l-txt',valid?'B ('+yt+', '+xt+')':(en?en.noLog:'对数无定义'));
  var inc=en?en.inc:'严格递增',dec=en?en.dec:'严格递减',flat=en?en.flat:'常函数';
  put('k-m',valid?(a>1?inc:dec):flat);
  var note=en?en.swap:'交换 A 的横、纵坐标得到 B。两条曲线关于 y=x 对称。坐标最多保留三位小数。';
  var invalid=en?en.invalid:'a=1 时所有输入的输出都是 1。交换坐标得到直线 x=1，常函数没有反函数。';
  put('mono',valid?note:invalid);
  var value=Math.pow(a,xm),other=xm*xm;
  var shown=value<0.001||value>=1e6?value.toExponential(4):String(+value.toPrecision(6));
  put('x-label','x='+xm);put('k-e','aˣ '+(+shown===value?'= ':'≈ ')+shown);
  get('cmp').hidden=!checks[1].checked;
  var cmp=value===other?' = ':value>other?' > ':' < ';
  put('cmp','x='+xm+' · aˣ'+cmp+'x² · x²='+other);
}
sliders.concat(checks).forEach(function(control){
  control.addEventListener('input',draw);
  control.addEventListener('change',draw);
});
get('reset').addEventListener('click',function(){
  sliders.forEach(function(control){control.value=control.defaultValue;});
  checks.forEach(function(control){control.checked=control.defaultChecked;});
  draw();
});
draw();
"""
    return _doc(
        register="paper",
        title="指数与对数的镜像",
        subtitle="调整底数，移动点 A，再观察交换坐标后的点 B。",
        body_html=style + body,
        script_js=_math_script("hmath_exp_log_inv_v1", js),
    )


def _build_hmath_conic_ecc(params: dict[str, Any]) -> str:
    from .h_math_geometry import _build_hmath_conic_ecc as build

    return build(params)


def _build_hmath_space_vec_3d(params: dict[str, Any]) -> str:
    from .h_math_geometry import _build_hmath_space_vec_3d as build

    return build(params)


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
  <div class="lk-kpi"><span>当前模式</span><strong id="nh-k-m">{"频率直方图" if mode == "hist" else "正态分布"}</strong></div>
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
        {"".join(f'<text class="ts" x="{320 + 30 * tick}" y="326" text-anchor="middle">{tick}</text>' for tick in range(-8, 9, 2))}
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
    from .h_math_geometry import _build_hmath_line_circle as build

    return build(params)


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
