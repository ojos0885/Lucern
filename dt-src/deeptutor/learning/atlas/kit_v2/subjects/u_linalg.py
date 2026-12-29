"""University Linear Algebra Kit v2 interactive template builders (8 templates)."""

from __future__ import annotations

import json
from collections.abc import Callable
from functools import cache
from pathlib import Path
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


def _interactive(draw: str) -> str:
    """Bind the actual initial controls, including KC-specific defaults."""
    return (
        r"""(function(){
const el = id => document.getElementById(id);
const text = (id, value) => { el(id).textContent = value; };
const set = (id, attrs) => {
  const node = typeof id==='string' ? el(id) : id;
  for(const [k,v] of Object.entries(attrs)) node.setAttribute(k,v);
};
const numeric = id => Number(el(id).value);
const fmt = (v,n=2) => (Math.abs(v)*Math.pow(10,n)<.5 ? 0 : v).toFixed(n);
const sliders = Array.from(document.querySelector('.ctrl-bar').querySelectorAll('input'));
const initialValues = sliders.map(s=>s.value);
const group = document.querySelector('.lk-seg');
const initial = group.querySelector('button[aria-pressed="true"]').getAttribute('data-val');
let mode = initial;
function draw(){
  for (const b of group.querySelectorAll('button')) b.setAttribute('aria-pressed',String(b.getAttribute('data-val')===mode));
"""
        + draw
        + r"""
  for (const s of sliders){
    const v=el(s.id+'v') || s.parentNode.querySelector('strong');
    if(v) s.setAttribute('aria-valuetext',v.textContent);
    s.style.setProperty('--pct',100*(+s.value-s.min)/(s.max-s.min)+'%');
  }
}
group.addEventListener('click',e=>{
  const b=e.target.closest('button');
  if(b){mode=b.getAttribute('data-val');draw();}
});
sliders.forEach(s=>s.addEventListener('input',draw));
document.querySelector('[data-go="reset"]').addEventListener('click',()=>{
  mode=initial;
  sliders.forEach((s,i)=>{s.value=initialValues[i];});
  draw();
});
draw();
})();"""
    )


@cache
def _kit_english() -> dict[str, Any]:
    """Read only packaged, authored labels. The template ID is a dictionary key."""
    path = Path(__file__).resolve().parents[2] / "subjects" / "u_linalg" / "kit_en.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _bilingual_script(script: str, template_id: str, lesson: dict[str, Any]) -> str:
    """Set English copy before attaching controls without altering any sibling view."""
    book = _kit_english()
    view = book["templates"][template_id]
    texts = view["texts"].copy()
    for key, selector in (("title_zh", "head title, .kit-head h1"), ("subtitle_zh", ".kit-sub")):
        caption = lesson.get(key)
        if isinstance(caption, str) and caption in book["headings"]:
            texts[selector] = book["headings"][caption]
    messages = [view["labels"], texts, view["aria"]]
    copy = json.dumps(messages, ensure_ascii=False).replace("<", "\\u003c")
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


def _build_linalg_transform_det(params: dict[str, Any]) -> str:
    mode = _safe_str(params.get("mode"), "2d_det")
    if mode not in ("2d_det", "3d_cube", "ab_ba", "svd"):
        mode = "2d_det"
    a_v = _safe_float(params.get("a"), 1.5, -2.5, 2.5)
    b_v = _safe_float(params.get("b"), 0.5, -2.5, 2.5)
    c_v = _safe_float(params.get("c"), 0.0, -2.5, 2.5)
    d_v = _safe_float(params.get("d"), 1.2, -2.5, 2.5)
    ai, bi, ci, di = (int(round(x * 100)) for x in (a_v, b_v, c_v, d_v))
    det = (ai * di - bi * ci) / 10000
    seg_mode = _seg_group(
        "lt-mode", "选择线性变换与行列式视图",
        [("2d_det", "2D 有向面积"), ("3d_cube", "3D 体积倍率"), ("ab_ba", "AB vs BA"), ("svd", "SVD 分解")], mode,
    )
    body = f"""<section class="ctrl-bar">
  <label>变换视图: {seg_mode}</label>
  {_slider("lt-a", 'a', "lt-av", f"{a_v:.2f}", -250, 250, ai, "调整矩阵元素 a")}
  {_slider("lt-b", 'b', "lt-bv", f"{b_v:.2f}", -250, 250, bi, "调整矩阵元素 b")}
  {_slider("lt-c", 'c', "lt-cv", f"{c_v:.2f}", -250, 250, ci, "调整矩阵元素 c")}
  {_slider("lt-d", 'd', "lt-dv", f"{d_v:.2f}", -250, 250, di, "调整矩阵元素 d")}
  <button type="button" id="lt-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <div class="lk-kpi"><span>行列式 det(A)</span><strong id="lt-k-d">{det:.4f}</strong></div>
  <div class="lk-kpi"><span>矩阵秩 r(A)</span><strong id="lt-k-r">—</strong></div>
  <div class="lk-kpi"><span>几何定向</span><strong id="lt-k-o">—</strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1"><div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 408" role="img" aria-label="线性变换矩阵列空间、行列式有向面积与 SVD 分解图">
      <title>矩阵线性变换、有向面积 det(A) 与 SVD 几何图</title>
      <desc>展示单位正方形经矩阵 A 变换后的平行四边形面积与定向、AB与BA非交换性及奇异值分解椭圆</desc>
      {_defs_4layer("lt")}
      <defs><clipPath id="lt-plot-clip"><rect x="38" y="56" width="342" height="300" rx="6"/></clipPath></defs>
      <rect x="0" y="0" width="640" height="400" fill="url(#lt-dots)"></rect>
      <g data-s="1">
        <line x1="38" y1="204" x2="380" y2="204" stroke="var(--border-bright)" marker-end="url(#lt-ah-txt)"></line>
        <line x1="208" y1="354" x2="208" y2="52" stroke="var(--border-bright)" marker-end="url(#lt-ah-txt)"></line>
        <polygon id="lt-unit" points="208,204 290,204 290,122 208,122" fill="none" stroke="var(--text-2)" stroke-dasharray="5 4" stroke-width="1.6"></polygon>
        <text class="ts" x="42" y="34">虚线为单位正方形</text>
      </g>
      <g data-s="2" clip-path="url(#lt-plot-clip)">
        <g id="lt-grid"></g>
        <polygon id="lt-para" points="208,204 305.5,204 338,126 240.5,126" fill="url(#lt-g-info)" stroke="var(--info,#1e4e79)" stroke-width="2.4"></polygon>
        <line id="lt-v1" class="ve-e" x1="208" y1="204" x2="298" y2="204" stroke="var(--accent,#b6572b)" stroke-width="3" marker-end="url(#lt-ah-acc)"></line>
        <line id="lt-v2" class="ve-e" x1="208" y1="204" x2="230" y2="138" stroke="var(--ok,#1e6f43)" stroke-width="3" marker-end="url(#lt-ah-ok)"></line>
      </g>
      <text class="ve-el" id="lt-l1" x="42" y="385">第一列</text>
      <text class="ts" id="lt-l2" x="216" y="385" style="fill:var(--ok)">第二列</text>
      <g data-s="3">
        <rect x="398" y="54" width="218" height="288" rx="10" fill="var(--surface,#fff)" stroke="var(--border-bright,#8a8175)" stroke-width="1.6"></rect>
        <text class="th" id="lt-rtitle" x="507" y="92" text-anchor="middle">有向面积与放缩律</text>
        <path id="lt-subsvg" fill="none" stroke="var(--accent)" stroke-width="2.2" d=""></path>
        <path id="lt-secondary" fill="none" stroke="var(--info)" stroke-dasharray="4 3" stroke-width="1.9" d=""></path>
        <text class="ts" id="lt-s1" x="507" y="272" text-anchor="middle">det(A) = ad − bc</text>
        <text class="ve-el" id="lt-s2" x="507" y="306" text-anchor="middle">det(2A) = 4 det(A)</text>
      </g>
    </svg></div>
  <figcaption><span class="fig-n"></span>两列是标准基的像。左图同一标尺下，有向面积乘以 det(A)。零矩阵把整个平面压成一点，秩一时像是一条直线。</figcaption>
  <ol class="ve-cap">
    <li>行列式为正时保持定向，为负时反转定向。小的非零行列式仍对应可逆矩阵。</li>
    <li>右侧小图单独等比缩放。三维视图取 M = diag(A,1)。交换矩阵 B 对调两个坐标，实线连接原点与 ABe₁，虚线连接原点与 BAe₁。</li>
    <li>SVD 视图画单位圆的像。两个正交因子都可能包含反射，半轴是奇异值，允许退化成线段或一点。</li>
  </ol></figure>
<div class="readout">
  <span class="pill" id="lt-det">det(A) = {det:.4f}</span>
  <span class="pill" id="lt-det2">det(2A) = 4·det(A) = {4 * det:.4f}</span>
  <span class="pill" id="lt-rank">秩 r(A) = —</span>
  <span class="pill" id="lt-orient">定向: —</span>
</div>"""
    js = _interactive(
        r"""
  const q=['a','b','c','d'].map(k=>numeric('lt-'+k));
  const [a,b,c,d]=q.map(v=>v/100);
  q.forEach((v,i)=>text('lt-'+'abcd'[i]+'v',fmt(v/100)));
  const cross=q[0]*q[3]-q[1]*q[2], det=cross/10000;
  const rank=cross!==0 ? 2 : q.some(v=>v!==0) ? 1 : 0;
  const orient=rank===0?(inEnglish?'Image is the origin':'像为原点'):rank===1?(inEnglish?'Image is a line':'像为直线'):cross>0?(inEnglish?'Preserved':'保持定向'):(inEnglish?'Reversed':'反转定向');
  const radius=Math.max(1,Math.abs(a+b),Math.abs(c+d),Math.abs(a),Math.abs(b),Math.abs(c),Math.abs(d));
  const scale=128/radius, at=(x,y)=>[208+scale*x,204-scale*y];
  const verts=[[0,0],[a,c],[a+b,c+d],[b,d]];
  const poly=vs=>vs.map(p=>at(...p).join(',')).join(' ');
  set('lt-unit',{points:poly([[0,0],[1,0],[1,1],[0,1]])});
  const color=cross===0?'var(--risk)':cross>0?'var(--info)':'var(--warn)';
  set('lt-para',{points:poly(verts),stroke:color,fill:color,'fill-opacity':.18});
  for(const [i,x,y] of [[1,a,c],[2,b,d]]){
    const [x2,y2]=at(x,y);
    const arrow='url(#lt-ah-'+(i===1?'acc':'ok')+')';
    set('lt-v'+i,{x2,y2,'marker-end':Math.hypot(x,y)*scale>16?arrow:'none'});
    text('lt-l'+i,(i===1?'Ae₁':'Ae₂')+' = ('+fmt(x)+', '+fmt(y)+')');
  }
  const g=el('lt-grid');
  while(g.firstChild) g.removeChild(g.firstChild);
  for(let j=-2;j<=2;j++){
    for(const [x,y,h,k] of [[a,c,b,d],[b,d,a,c]]){
      const line=document.createElementNS(g.namespaceURI,'line');
      const [x1,y1]=at(j*x-2*h,j*y-2*k), [x2,y2]=at(j*x+2*h,j*y+2*k);
      set(line,{x1,y1,x2,y2,stroke:'var(--border-bright)',opacity:'.42'});
      g.appendChild(line);
    }
  }
  let shape='',other='',heading,t1,t2;
  const outline=(vs,f=52/radius)=>'M'+vs.map(([x,y])=>[507+f*x,178-f*y].join(',')).join(' L')+' Z';
  if(mode==='svd'){
    heading='SVD · Vᵀ → Σ → U';
    const sum=Math.hypot(a+d,c-b), diff=Math.hypot(a-d,c+b);
    const big=(sum+diff)/2,small=rank===2?Math.abs(det)/big:0;
    const circle=Array.from({length:181},(_,i)=>{
      const z=Math.PI*i/90;
      return [a*Math.cos(z)+b*Math.sin(z),c*Math.cos(z)+d*Math.sin(z)];
    });
    shape=rank?outline(circle,55/big):'M505 178a2 2 0 1 0 4 0a2 2 0 1 0 -4 0';
    const sig=x=>!x?'0':x<.001?x.toExponential(2):fmt(x,3);
    t1='σ₁ ≈ '+sig(big)+', σ₂ ≈ '+sig(small);
    t2='σ₁σ₂ = '+fmt(Math.abs(det),4);
  }else if(mode==='ab_ba'){
    heading=q[0]===q[3]&&q[1]===q[2]?'AB = BA':'AB ≠ BA';
    const f=55/Math.max(1,Math.abs(a),Math.abs(b),Math.abs(c),Math.abs(d));
    shape=outline([[0,0],[b,d]],f);
    other=outline([[0,0],[c,a]],f);
    t1='ABe₁ = ('+fmt(b)+', '+fmt(d)+')';
    t2='BAe₁ = ('+fmt(c)+', '+fmt(a)+')';
  }else if(mode==='3d_cube'){
    heading='M = diag(A, 1)';
    const top=verts.map(([x,y])=>[x+.45,y+.74]);
    const f=54/(radius+.74);
    shape=outline(verts,f)+outline(top,f);
    other=verts.map((p,i)=>outline([p,top[i]],f)).join(' ');
    t1='det(M) = '+fmt(det,4);
    t2='det(2M) = '+fmt(8*det,4);
  }else{
    heading=(inEnglish?'Signed area':'有向面积与放缩律');
    shape=outline(verts);
    other=outline([[0,0],[1,0],[1,1],[0,1]]);
    t1='det(A) = '+fmt(det,4);
    t2='det(2A) = '+fmt(4*det,4);
  }
  set('lt-subsvg',{d:shape});
  set('lt-secondary',{d:other});
  text('lt-rtitle',heading);text('lt-s1',t1);text('lt-s2',t2);
  text('lt-k-d',fmt(det,4));text('lt-k-r',rank);text('lt-k-o',orient);
  text('lt-det','det(A) = '+fmt(det,4));
  text('lt-det2','det(2A) = 4·det(A) = '+fmt(4*det,4));
  text('lt-rank','r(A) = '+rank);text('lt-orient',orient);
"""
    )
    return _doc(
        register="blueprint",
        title="矩阵线性变换、有向面积 det(A) 与 SVD 几何仪",
        subtitle="调节 2×2 矩阵元素观察网格变形、行列式正负定向与 kⁿ 倍率定律",
        body_html=body,
        script_js=_bilingual_script(js, "linalg_transform_det_v1", params),
    )


def _build_linalg_gauss_rref_stepper(params: dict[str, Any]) -> str:
    mode = _safe_str(params.get("mode"), "solve_ab")
    if mode not in ("solve_ab", "inv_ae"):
        mode = "solve_ab"
    step = _safe_int(params.get("step"), 2, 0, 5)
    seg_mode = _seg_group("lg-mode", "选择增广矩阵求解或初等行变换求逆", [("solve_ab", "[A|b] 行消元"), ("inv_ae", "[A|E]→[E|A⁻¹] 行求逆")], mode)
    body = f"""<section class="ctrl-bar">
  {seg_mode}
  <button type="button" id="lg-prev" aria-label="上一步消元">上一步</button>
  {_slider("lg-step", '步数', "lg-sv", f"{step}/5", 0, 5, step, "选择高斯消元步骤")}
  <button type="button" id="lg-next" aria-label="下一步消元">下一步</button>
  <button type="button" id="lg-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar">
  <span class="lk-kpi" id="lg-step-r">当前步数 = {step} / 5</span>
  <span class="lk-kpi" id="lg-op">当前操作</span>
  <span class="lk-kpi" id="lg-cols">主元与自由列</span>
  <span class="lk-kpi" id="lg-rank">秩 r(A) = 2</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1"><div class="frame">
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
        <text class="ts lk-halo" id="lg-guard" x="111" y="318" text-anchor="middle">保持变量的顺序</text>
      </g>
      <line x1="196" y1="175" x2="234" y2="175" stroke="var(--accent)" stroke-width="2.4" marker-end="url(#lgrs-ah-acc)"/>
      <g data-s="2">
        <rect x="240" y="42" width="372" height="236" rx="8" fill="var(--bg)" fill-opacity="0.55" stroke="var(--accent)" stroke-width="1.6"/>
        <text class="th lk-halo" id="lg-mtitle" x="426" y="72" text-anchor="middle">[A | b] 消元进度</text>
        <path d="M276,100 L264,100 L264,250 L276,250" fill="none" stroke="var(--text)" stroke-width="2.2"/>
        <path d="M576,100 L588,100 L588,250 L576,250" fill="none" stroke="var(--text)" stroke-width="2.2"/>
        <g id="lg-mat"></g>
      </g>
      <g data-s="3">
        <text class="ve-el lk-halo" id="lg-stage" x="426" y="314" text-anchor="middle">当前操作</text>
        <text class="ts lk-halo" id="lg-pivinfo" x="426" y="350" text-anchor="middle">主元与自由列</text>
      </g>
    </svg></div>
  <figcaption><span class="fig-n"></span>这里把整个增广矩阵左乘同一个可逆矩阵，保持方程组的解集。若另作系数列变换，必须追踪变量替换并换回原变量。</figcaption>
  <ol class="ve-cap">
    <li>消元为行阶梯形后，左侧主元个数为 r(A)。若最后一列 b 出现主元，原方程组无解。</li>
    <li>把每个主元归一并消去该列其余数得到唯一行最简形。相容时，每个非主元系数列对应一个自由变量。</li>
    <li>对 [<i class="lk-var">A</i> | <i class="lk-var">E</i>] 只做行变换化至 [<i class="lk-var">E</i> | <i class="lk-var">A</i><sup>&minus;1</sup>]，左半区一旦出现全零行即说明 <i class="lk-var">A</i> 奇异不可逆。</li>
  </ol></figure>"""
    js = (
        "(function(){var sm=document.getElementById('lg-mode'),ss=document.getElementById('lg-step'),bp=document.getElementById('lg-prev'),"
        "bn=document.getElementById('lg-next'),sv=document.getElementById('lg-sv'),ek=document.getElementById('lg-ek'),"
        "mt=document.getElementById('lg-mat'),gd=document.getElementById('lg-guard'),mtt=document.getElementById('lg-mtitle'),"
        "st=document.getElementById('lg-stage'),pi=document.getElementById('lg-pivinfo'),o1=document.getElementById('lg-step-r'),"
        "o2=document.getElementById('lg-op'),o3=document.getElementById('lg-cols'),o4=document.getElementById('lg-rank'),"
        "btn=document.getElementById('lg-reset'),md='" + mode + "';"
        "var NS=(document.querySelector('svg')||{}).namespaceURI||'';function mk(t,at,tx){var e=document.createElementNS(NS,t);for(var k in at)e.setAttribute(k,String(at[k]));if(tx!==undefined)e.textContent=tx;return e;}"
        "var solveS=["
        "{op:(inEnglish?'Start [A | b]':'初始 [A|b]'),ek:[[1,0,0],[0,1,0],[0,0,1]],m:[[1,2,1,4],[2,4,3,11],[-1,-2,1,2]],piv:[0,0],msg:(inEnglish?'Step 0 · Pivot on entry (1, 1) = 1':'第0步: 选 (1,1)=1 作首主元')},"
        "{op:'r₂ ← r₂ - 2r₁',ek:[[1,0,0],[-2,1,0],[0,0,1]],m:[[1,2,1,4],[0,0,1,3],[-1,-2,1,2]],piv:[0,0],msg:(inEnglish?'Step 1 · Clear row 2 in column 1':'第1步: 消去第1列第2行')},"
        "{op:'r₃ ← r₃ + r₁',ek:[[1,0,0],[0,1,0],[1,0,1]],m:[[1,2,1,4],[0,0,1,3],[0,0,2,6]],piv:[1,2],msg:(inEnglish?'Step 2 · Skip the zeros below in column 2':'第2步: 第2列下方全零，转到第3列')},"
        "{op:'r₃ ← r₃ - 2r₂ (REF)',ek:[[1,0,0],[0,1,0],[0,-2,1]],m:[[1,2,1,4],[0,0,1,3],[0,0,0,0]],piv:[1,2],msg:(inEnglish?'Step 3 · REF with r(A) = 2':'第3步: 得 REF, 秩 r(A)=2')},"
        "{op:'r₁ ← r₁ - r₂',ek:[[1,-1,0],[0,1,0],[0,0,1]],m:[[1,2,0,1],[0,0,1,3],[0,0,0,0]],piv:[0,0],msg:(inEnglish?'Step 4 · Clear above the pivot':'第4步: 回代消去主元上方')},"
        "{op:(inEnglish?'RREF and solution':'完成 RREF (特解+齐次)'),ek:[[1,0,0],[0,1,0],[0,0,1]],m:[[1,2,0,1],[0,0,1,3],[0,0,0,0]],piv:[1,2],msg:(inEnglish?'Step 5 · x=(1,0,3)ᵀ+k(−2,1,0)ᵀ':'第5步: x=(1,0,3)ᵀ+k(-2,1,0)ᵀ')}];"
        "var invS=["
        "{op:(inEnglish?'Start [A | E]':'初始 [A|E]'),ek:[[1,0],[0,1]],m:[[1,2,1,0],[1,3,0,1]],piv:[0,0],msg:(inEnglish?'Step 0 · Augment A with the identity':'第0步: 增广阵 [A | E] 准备求逆')},"
        "{op:'r₂ ← r₂ - r₁',ek:[[1,0],[-1,1]],m:[[1,2,1,0],[0,1,-1,1]],piv:[1,1],msg:(inEnglish?'Step 1 · Upper triangular REF':'第1步: 化为上三角 REF')},"
        "{op:(inEnglish?'Unit pivot':'主元已为 1'),ek:[[1,0],[0,1]],m:[[1,2,1,0],[0,1,-1,1]],piv:[1,1],msg:(inEnglish?'Step 2 · Lower right pivot is already 1':'第2步: 右下主元恰为 1')},"
        "{op:'r₁ ← r₁ - 2r₂',ek:[[1,-2],[0,1]],m:[[1,0,3,-2],[0,1,-1,1]],piv:[0,0],msg:(inEnglish?'Step 3 · Clear the entry 2 above it':'第3步: 向上回代消去 2')},"
        "{op:(inEnglish?'Check A·A⁻¹ = E':'核验 A·A⁻¹ = E'),ek:[[1,0],[0,1]],m:[[1,0,3,-2],[0,1,-1,1]],piv:[0,0],msg:(inEnglish?'Step 4 · The left block is the identity':'第4步: 左侧已变为单位阵 E')},"
        "{op:(inEnglish?'Final [E | A⁻¹]':'完成 [E | A⁻¹]'),ek:[[1,0],[0,1]],m:[[1,0,3,-2],[0,1,-1,1]],piv:[1,1],msg:(inEnglish?'Step 5 · A⁻¹ = [[3,−2],[−1,1]]':'第5步: A⁻¹=[[3,-2],[-1,1]]')}];"
        "function upd(){var k=ss?Math.max(0,Math.min(5,+ss.value)):2;"
        "if(sv)sv.textContent=k+'/5';var cur=(md==='solve_ab'?solveS:invS)[k];"
        "if(gd)gd.textContent=md==='solve_ab'?(inEnglish?'Same variables':'变量顺序不变'):(inEnglish?'Both blocks':'左右同步行变换');"
        "if(mtt)mtt.textContent=md==='solve_ab'?(inEnglish?'Reducing [A | b]':'[A | b] 消元进度'):(inEnglish?'Reducing [A | E]':'[A | E] 求逆进度');"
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
        "var pTxt=md==='solve_ab'?(inEnglish?'Pivots x₁, x₃ | Free x₂':'主元列: x₁, x₃ | 自由列: x₂'):(inEnglish?'Both coefficient columns have pivots':'系数块两列均为主元列');"
        "if(pi)pi.textContent=pTxt;if(o1)o1.textContent=(inEnglish?'Step ':'当前步数 = ')+k+' / 5';"
        "if(o2)o2.textContent=(inEnglish?'Operation · ':'当前操作 · ')+cur.op;if(o3)o3.textContent=pTxt;if(o4)o4.textContent=(inEnglish?'Rank r(A) = 2':'秩 r(A) = 2');}"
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
        script_js=_bilingual_script(js, "linalg_gauss_rref_stepper_v1", params),
    )


def _build_linalg_four_subspaces(params: dict[str, Any]) -> str:
    view = _safe_str(params.get("view"), "strang")
    if view not in ("strang", "span_3d"):
        view = "strang"
    m_v = _safe_int(params.get("m"), 3, 2, 4)
    n_v = _safe_int(params.get("n"), 3, 2, 4)
    r_v = _safe_int(params.get("r"), 2, 1, min(4, m_v, n_v))
    seg_view = _seg_group("lf-view", "选择四基本子空间或三维张成视图", [("strang", "Strang 四空间"), ("span_3d", "三维坐标投影")], view)
    body = f"""<section class="ctrl-bar">
  {seg_view}
  {_slider("lf-m", '行数 <i class="lk-var">m</i>', "lf-mv", f"{m_v}", 2, 4, m_v, "调整矩阵行数 m")}
  {_slider("lf-n", '列数 <i class="lk-var">n</i>', "lf-nv", f"{n_v}", 2, 4, n_v, "调整矩阵列数 n")}
  {_slider("lf-r", '目标秩 <i class="lk-var">r</i>', "lf-rv", f"{r_v}", 1, 4, r_v, "调整矩阵秩 r")}
  <button type="button" id="lf-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar">
  <span class="lk-kpi" id="lf-rowcol">dim Row(A) = dim Col(A) = {r_v}</span>
  <span class="lk-kpi" id="lf-null">dim Null(A) = {n_v - r_v}</span>
  <span class="lk-kpi" id="lf-nullt">dim Null(Aᵀ) = {m_v - r_v}</span>
  <span class="lk-kpi" id="lf-orth">正交残差 e ⊥ Col(A)</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1"><div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="Strang 四大基本子空间正交补与投影图">
      <title>Gilbert Strang 四大基本子空间对称图</title>
      <desc>输入 ℝⁿ 到输出 ℝᵐ 分解示意，色块中的数字表示维数，虚框表示零空间只有零向量</desc>
      {_defs_4layer("lfss")}
      <rect width="640" height="400" rx="10" fill="var(--surface)" stroke="var(--border)"/>
      <rect width="640" height="400" rx="10" fill="url(#lfss-dots)"/>
      <g data-s="1">
        <text class="th lk-halo" id="lf-in" x="155" y="42">输入空间</text>
        <text class="th lk-halo" id="lf-out" x="485" y="42">输出空间</text>
      </g>
      <g data-s="2">
        <g id="lf-g-strang">
          <rect id="lf-rowb" x="44" y="64" width="222" height="145" rx="8" fill="url(#lfss-g-info)" stroke="var(--info)" stroke-width="2"/>
          <text class="t lk-halo" id="lf-rowt" x="155" y="138" text-anchor="middle">Row(A)</text>
          <rect id="lf-nulb" x="44" y="232" width="222" height="92" rx="8" fill="url(#lfss-g-acc)" stroke="var(--accent)" stroke-width="2"/>
          <text class="t lk-halo" id="lf-nult" x="155" y="278" text-anchor="middle">Null(A)</text>
          <rect id="lf-colb" x="374" y="64" width="222" height="145" rx="8" fill="url(#lfss-g-ok)" stroke="var(--ok)" stroke-width="2"/>
          <text class="t lk-halo" id="lf-colt" x="485" y="138" text-anchor="middle">Col(A)</text>
          <rect id="lf-nltb" x="374" y="232" width="222" height="92" rx="8" fill="var(--bg)" stroke="var(--border-bright)" stroke-width="2"/>
          <text class="t lk-halo" id="lf-nltt" x="485" y="278" text-anchor="middle">Null(Aᵀ)</text>
          <rect id="lf-rt1" x="148" y="209" width="14" height="14" fill="none" stroke="var(--info)" stroke-width="1.6"/>
          <rect id="lf-rt2" x="478" y="209" width="14" height="14" fill="none" stroke="var(--ok)" stroke-width="1.6"/>
          <text class="ve-el lk-halo" id="lf-orth1" x="128" y="225" text-anchor="end">⊥</text>
          <text class="ve-el lk-halo" id="lf-orth2" x="458" y="225" text-anchor="end">⊥</text>
          <path id="lf-map1" fill="none" stroke="var(--info)" stroke-width="2.4" marker-end="url(#lfss-ah-info)" d="M266 134 H370"/>
          <path id="lf-map2" fill="none" stroke="var(--accent)" stroke-dasharray="5 3" stroke-width="2" marker-end="url(#lfss-ah-acc)" d="M266 278 L370 219"/>
          <circle id="lf-zero-dot" cx="374" cy="219" r="5" fill="var(--accent)" stroke="var(--surface)" stroke-width="1.6"/>
          <text class="ts lk-halo" id="lf-zero-lbl" x="384" y="226">0</text>
          <text class="ts lk-halo" x="320" y="65" text-anchor="middle">A · xᵣ</text>
          <text class="ts lk-halo" x="320" y="326" text-anchor="middle">A · xₙ = 0</text>
        </g>
        <g id="lf-g-3d" style="display:none">
          <line x1="320" y1="220" x2="495" y2="182.5" stroke="var(--border-bright)" stroke-width="1.6" marker-end="url(#lfss-ah-txt)"/>
          <line x1="320" y1="220" x2="320" y2="102" stroke="var(--border-bright)" stroke-width="1.6" marker-end="url(#lfss-ah-txt)"/>
          <line x1="320" y1="220" x2="215" y2="302" stroke="var(--border-bright)" stroke-width="1.6" marker-end="url(#lfss-ah-txt)"/>
          <polygon id="lf-3d-span" points="320,220 432,196 364,274 252,298" fill="url(#lfss-g-ok)" stroke="var(--ok)" stroke-width="1.8" opacity="0.72"/>
          <line id="lf-3d-v1" x1="320" y1="220" x2="432" y2="196" stroke="var(--accent)" stroke-width="2.8" marker-end="url(#lfss-ah-acc)"/>
          <line id="lf-3d-v2" x1="320" y1="220" x2="252" y2="298" stroke="var(--info)" stroke-width="2.8" marker-end="url(#lfss-ah-info)"/>
          <line id="lf-3d-v3" x1="320" y1="220" x2="320" y2="108" stroke="var(--ok)" stroke-width="2.8" marker-end="url(#lfss-ah-ok)" style="display:none"/>
          <text class="ve-el lk-halo" id="lf-3d-lbl" x="476" y="318" text-anchor="middle">列空间示例</text>
        </g>
      </g>
      <g data-s="3">
        <text class="th lk-halo" id="lf-proj" x="320" y="366" text-anchor="middle">最小二乘: e = b - Ax̂ ⊥ Col(A)</text>
      </g>
    </svg></div>
  <figcaption><span class="fig-n"></span>行空间与核在输入空间互为正交补，列空间与左核在输出空间互为正交补。目标秩若超过行数或列数，则取二者的较小值。图框只作分组，维数请读标数。</figcaption>
  <ol class="ve-cap">
    <li>任意 <i class="lk-var">x</i> 可唯一分解为 <i class="lk-var">x<sub>r</sub></i> &isin; Row(<i class="lk-var">A</i>) 与 <i class="lk-var">x<sub>n</sub></i> &isin; Null(<i class="lk-var">A</i>)，其中 <i class="lk-var">Ax<sub>n</sub></i> = 0。</li>
    <li>方程 <i class="lk-var">Ax</i> = <i class="lk-var">b</i> 无解时，最小二乘解 <i class="lk-var">x&#770;</i> 使残差 <i class="lk-var">e</i> = <i class="lk-var">b</i> &minus; <i class="lk-var">Ax&#770;</i> 落入 Null(<i class="lk-var">A</i><sup>T</sup>)，满足正规方程 <i class="lk-var">A</i><sup>T</sup><i class="lk-var">Ax&#770;</i> = <i class="lk-var">A</i><sup>T</sup><i class="lk-var">b</i>。</li>
    <li>列满秩保证相容时解唯一，行满秩保证任意右端都有解。投影视图取前 r 个标准向量为列空间的基，取前三个坐标作斜投影图，少于三维时补零。</li>
  </ol></figure>"""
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
        "var r=Math.max(1,Math.min(rRaw,m,n));"
        "if(mv)mv.textContent=String(m);if(nv)nv.textContent=String(n);if(rv)rv.textContent=String(rRaw)+(r===rRaw?'':' → '+r);"
        "var nl=n-r,nltD=m-r;"
        "for(const pair of [[nb,nl],[nlb,nltD]]){"
        "pair[0].setAttribute('stroke-dasharray',pair[1]?'none':'5 4');"
        "pair[0].setAttribute('fill-opacity',pair[1]?'1':'0');}"
        "if(tin)tin.textContent=(inEnglish?'Domain ℝ':'输入 ℝ')+sup(n)+' ('+r+'+'+nl+'='+n+')';"
        "if(tout)tout.textContent=(inEnglish?'Codomain ℝ':'输出 ℝ')+sup(m)+' ('+r+'+'+nltD+'='+m+')';"
        "if(gs)gs.style.display=vw==='span_3d'?'none':'inline';"
        "if(g3)g3.style.display=vw==='span_3d'?'inline':'none';"
        "if(vw==='span_3d'){if(v32)v32.style.display=r>=2?'inline':'none';if(v33)v33.style.display=r>=3?'inline':'none';"
        "if(s3p){s3p.style.display=r>=2?'inline':'none';s3p.setAttribute('points',r>=3?'320,108 432,84 432,196 364,274 252,298 252,186':'320,220 432,196 364,274 252,298');}"
        "if(l3d)l3d.textContent=r===4?(inEnglish?'Fourth vector projects to zero':'第四基向量投影为零'):'dim Col(A) = '+r;"
        "if(rt)rt.textContent=(inEnglish?'Basis size =  ':'基向量数 = ')+r;if(nt)nt.textContent=(inEnglish?'Nullity =  ':'自由度 = ')+nl;"
        "if(ct)ct.textContent=(inEnglish?'Span dim =  ':'张成 dim = ')+r;if(nlt)nlt.textContent=(inEnglish?'Complement dim =  ':'补空间 dim = ')+nltD;"
        "if(pj)pj.textContent=r===m?(inEnglish?'Columns span the codomain':'列空间等于整个输出空间'):'dim Null(Aᵀ) = '+nltD;}"
        "else{if(rt)rt.textContent='Row(A) · dim='+r;if(nt)nt.textContent='Null(A) · dim='+nl;"
        "if(ct)ct.textContent='Col(A) · dim='+r;if(nlt)nlt.textContent='Null(Aᵀ) · dim='+nltD;"
        "if(pj)pj.textContent=(inEnglish?'Least squares · e = b − Ax̂ ∈ Null(Aᵀ)':'最小二乘: e = b - Ax̂ ∈ Null(Aᵀ)');}"
        "if(o1)o1.textContent='dim Row(A) = dim Col(A) = '+r;if(o2)o2.textContent='dim Null(A) = n-r = '+nl;"
        "if(o3)o3.textContent='dim Null(Aᵀ) = m-r = '+nltD;if(o4)o4.textContent=(inEnglish?'Least squares (':'最小二乘 (')+(nl===0?(inEnglish?'unique':'唯一解'):(inEnglish?'infinitely many':'无穷多解'))+')';}"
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
        script_js=_bilingual_script(js, "linalg_four_subspaces_v1", params),
    )


def _build_linalg_eigen_power_iter(params: dict[str, Any]) -> str:
    preset = _safe_str(params.get("preset"), "sym_ortho")
    if preset not in ("sym_ortho", "oblique", "shear_defective", "complex_rot"):
        preset = "sym_ortho"
    angle = _safe_int(params.get("angle"), 45, 0, 360)
    k_iter = _safe_int(params.get("k_iter"), 1, 1, 8)
    seg_preset = _seg_group(
        "le-preset", "选择二维矩阵特征结构预设",
        [("sym_ortho", "对称阵正交轴"), ("oblique", "一般斜轴"), ("shear_defective", "Jordan 缺陷"), ("complex_rot", "复特征旋转")], preset,
    )
    body = f"""<section class="ctrl-bar">
  <label>矩阵类型: {seg_preset}</label>
  {_slider("le-ang", '输入角 &theta;', "le-av", f"{angle}°", 0, 360, angle, "旋转输入向量角度")}
  {_slider("le-k", '幂迭代 <i>k</i>', "le-kv", f"{k_iter}", 1, 8, k_iter, "调整幂迭代步数 k")}
  <button type="button" id="le-play" class="tab-btn" aria-label="幂迭代步进加一">迭代步进 +1</button>
  <button type="button" id="le-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <div class="lk-kpi"><span>矩阵特征结构</span><strong id="le-k-t">—</strong></div>
  <div class="lk-kpi"><span>夹角差 |∠(v, Av)|</span><strong id="le-k-d">—</strong></div>
  <div class="lk-kpi"><span>特征值谱</span><strong id="le-k-l">—</strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1"><div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="特征方向对齐与幂迭代收敛轨迹图">
      <title>特征向量共线（不变直线）搜寻与幂迭代 Aᵏx₀ 轨迹</title>
      <desc>旋转输入单位向量 v 与输出 Av 共线以锁定特征值 λ，并观察归一化迭代可能收敛或旋转</desc>
      {_defs_4layer("le")}
      <rect x="0" y="0" width="640" height="400" fill="url(#le-dots)"></rect>
      <line x1="56" y1="200" x2="364" y2="200" stroke="var(--border-bright,#8a8175)" stroke-width="1.4" marker-end="url(#le-ah-txt)"></line>
      <line x1="210" y1="348" x2="210" y2="36" stroke="var(--border-bright,#8a8175)" stroke-width="1.4" marker-end="url(#le-ah-txt)"></line>
      <circle cx="210" cy="200" r="46" fill="none" stroke="var(--border-bright,#8a8175)" stroke-dasharray="5 4" stroke-width="1.5"></circle>
      <g data-s="1">
        <line id="le-v" class="ve-e" x1="210" y1="200" x2="265" y2="145" stroke="var(--text-2,#4c463f)" stroke-dasharray="5 3" stroke-width="2.6" marker-end="url(#le-ah-txt)"></line>
        <g id="le-av-vec" class="ve-e" stroke="var(--accent,#b6572b)" stroke-width="3.2">
          <line x1="210" y1="200" x2="242" y2="168"></line>
          <line x1="242" y1="168" x2="274" y2="136"></line>
          <line x1="274" y1="136" x2="306" y2="104"></line>
          <line x1="306" y1="104" x2="338" y2="72" marker-end="url(#le-ah-acc)"></line>
        </g>
        <text class="ts lk-var" id="le-vlbl" x="58" y="24">v</text>
        <text class="ve-el lk-var" id="le-avlbl" x="228" y="24">Av</text>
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
        <text class="th" id="le-snap" x="210" y="381" text-anchor="middle">特征方向检验</text>
      </g>
      <g data-s="3">
        <rect x="394" y="54" width="222" height="288" rx="10" fill="var(--surface,#fff)" stroke="var(--border-bright,#8a8175)" stroke-width="1.6"></rect>
        <text class="th" x="505" y="92">归一化幂迭代</text>
        <g id="le-traj"></g>
        <text class="ts" id="le-tmsg" x="505" y="316" text-anchor="middle">当前方向</text>
      </g>
    </svg></div>
  <figcaption><span class="fig-n"></span>特征向量 v 必须非零且 Av = λv。正、负特征值分别对应同向与反向，零特征值对应零像。实对称矩阵不同特征值的特征向量正交。</figcaption>
  <ol class="ve-cap">
    <li>左图以同一比例画 v 与 Av。夹角很小只代表接近共线，零像要另判。此处四个矩阵都可逆。</li>
    <li>这里的二阶 Jordan 块只有一条特征线。逆时针旋转 90° 的特征值为 ±i，实平面上没有特征线，旋转 180° 则每条过原点的直线都不变。</li>
    <li>右图每步归一化。对角化后若存在唯一的最大模特征值且初值在其特征子空间的分量非零，迭代方向才有相应保证。负主特征值会使朝向交替。</li>
  </ol></figure>
<div class="readout">
  <span class="pill" id="le-type">类型: —</span>
  <span class="pill" id="le-ang-r">输入角 θ = {angle}°</span>
  <span class="pill" id="le-diff">夹角差 |∠(v, Av)| = —</span>
  <span class="pill" id="le-lams">特征值: —</span>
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
        "sym_ortho:{m:[[2,1],[1,2]],name:(inEnglish?'Orthogonal axes':'实对称正交轴'),lam:(inEnglish?'λ₁=3, λ₂=1 (orthogonal)':'λ₁=3, λ₂=1 (正交)'),l1:[1,1],l2:[1,-1]},"
        "oblique:{m:[[2,1],[0,1]],name:(inEnglish?'Oblique axes':'一般斜特征轴'),lam:(inEnglish?'λ₁=2, λ₂=1 (oblique)':'λ₁=2, λ₂=1 (斜交)'),l1:[1,0],l2:[1,-1]},"
        "shear_defective:{m:[[2,1],[0,2]],name:(inEnglish?'Defective Jordan block':'缺陷 Jordan 块'),lam:(inEnglish?'λ=2 (double, one axis)':'λ=2 (二重,仅1根轴)'),l1:[1,0],l2:null},"
        "complex_rot:{m:[[0,-1],[1,0]],name:(inEnglish?'Quarter-turn':'复特征值旋转'),lam:(inEnglish?'λ=±i (no real axis)':'λ=±i (无实特征轴)'),l1:null,l2:null}};"
        "function drawLine(el,vec,col){if(!el)return;while(el.firstChild)el.removeChild(el.firstChild);if(!vec){el.style.display='none';return;}el.style.display='inline';"
        "var n=Math.hypot(vec[0],vec[1]),ux=vec[0]/n,uy=vec[1]/n,R=136;"
        "for(var s=0;s<4;s++){var t1=-R+(2*R)*s/4,t2=-R+(2*R)*(s+1)/4;"
        "el.appendChild(mk('line',{x1:(210+ux*t1).toFixed(1),y1:(200-uy*t1).toFixed(1),x2:(210+ux*t2).toFixed(1),y2:(200-uy*t2).toFixed(1),stroke:col,'stroke-dasharray':'6 4','stroke-width':'2'}));}}"
        "function upd(){var ang=sa?+sa.value:45,k=sk?+sk.value:1;"
        "if(av)av.textContent=ang+'°';if(kv)kv.textContent=String(k);"
        "var cfg=M[pr]||M.sym_ortho,mat=cfg.m,rad=ang*Math.PI/180,vx=Math.cos(rad),vy=Math.sin(rad);"
        "var ax=mat[0][0]*vx+mat[0][1]*vy,ay=mat[1][0]*vx+mat[1][1]*vy;"
        "var ox=210,oy=200,sc=46,an=Math.hypot(ax,ay);"
        "var vxE=ox+vx*sc,vyE=oy-vy*sc,axE=ox+ax*sc,ayE=oy-ay*sc;"
        "if(lv){lv.setAttribute('x2',vxE.toFixed(1));lv.setAttribute('y2',vyE.toFixed(1));}"
        "vl.textContent='v = ('+vx.toFixed(2)+', '+vy.toFixed(2)+')';"
        "if(lav){while(lav.firstChild)lav.removeChild(lav.firstChild);for(var q=0;q<4;q++){var xA=ox+(axE-ox)*q/4,yA=oy+(ayE-oy)*q/4,xB=ox+(axE-ox)*(q+1)/4,yB=oy+(ayE-oy)*(q+1)/4;var ln=mk('line',{x1:xA.toFixed(1),y1:yA.toFixed(1),x2:xB.toFixed(1),y2:yB.toFixed(1),stroke:'var(--accent,#b6572b)','stroke-width':'3.2'});if(q===3)ln.setAttribute('marker-end','url(#le-ah-acc)');lav.appendChild(ln);}}"
        "avl.textContent='Av = ('+ax.toFixed(2)+', '+ay.toFixed(2)+')';"
        "drawLine(e1,cfg.l1,'var(--ok,#1e6f43)');drawLine(e2,cfg.l2,'var(--info,#1e4e79)');"
        "var wedge=vx*ay-vy*ax,diff=(Math.atan2(Math.abs(wedge),vx*ax+vy*ay)*180/Math.PI).toFixed(3);"
        "var aligned=Math.abs(wedge)<1e-12;"
        "if(sn){sn.textContent=pr==='complex_rot'?(inEnglish?'No real eigenline':'无实特征轴 (旋转90°)'):(aligned?(inEnglish?'Input on an eigenline':'输入沿特征方向'):(inEnglish?'Image off the input line':'此方向与像不共线'));sn.setAttribute('fill',aligned?'var(--ok,#1e6f43)':'var(--accent,#b6572b)');}"
        "while(tj&&tj.firstChild)tj.removeChild(tj.firstChild);"
        "if(tj){var cx=505,cy=200,tx=vx,ty=vy;tj.appendChild(mk('circle',{cx:cx,cy:cy,r:'62',fill:'none',stroke:'var(--border-bright,#8a8175)','stroke-dasharray':'4 4'}));"
        "for(var s=0;s<=k;s++){var px=cx+tx*62,py=cy-ty*62;"
        "tj.appendChild(mk('line',{x1:cx,y1:cy,x2:px.toFixed(1),y2:py.toFixed(1),stroke:s===k?'var(--accent,#b6572b)':'var(--info,#1e4e79)','stroke-opacity':s===k?'1':'0.4','stroke-width':s===k?'3':'1.5'}));"
        "var nx=mat[0][0]*tx+mat[0][1]*ty,ny=mat[1][0]*tx+mat[1][1]*ty,nn=Math.hypot(nx,ny)||1;tx=nx/nn;ty=ny/nn;}}"
        "if(tm)tm.textContent=pr==='complex_rot'?(inEnglish?'Period four':'四步回到初始方向'):aligned?(inEnglish?'Same eigenline':'沿初始特征方向'):pr==='shear_defective'?(inEnglish?'Toward the sole eigenline':'向唯一特征线靠近'):(inEnglish?'Toward the leading line':'向主特征线靠近');"
        "if(kt)kt.textContent=cfg.name;if(kd)kd.textContent=diff+'°';if(kl)kl.textContent=cfg.lam;"
        "if(o1)o1.textContent='A = [['+mat[0].join(', ')+'], ['+mat[1].join(', ')+']]';if(o2)o2.textContent=(inEnglish?'Input θ =  ':'输入角 θ = ')+ang+'°';"
        "if(o3)o3.textContent=(inEnglish?'Angle ∠(v, Av) =  ':'夹角差 |∠(v, Av)| = ')+diff+'°';if(o4)o4.textContent=(inEnglish?'Spectrum  ':'特征值: ')+cfg.lam;}"
        "if(sp)sp.addEventListener('click',function(e){var b=e.target.closest('button');if(!b)return;pr=b.getAttribute('data-val')||'sym_ortho';sync();upd();});"
        "if(bp)bp.addEventListener('click',function(){if(sk){var nxt=Math.min(8,(+sk.value)+1);sk.value=String(nxt);upd();}});"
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
        title="特征方向对齐与幂迭代方向轨迹仪",
        subtitle="旋转输入向量寻找 Av=λv 共线特征轴，对比正交、斜交、Jordan 缺陷与复旋转",
        body_html=body,
        script_js=_bilingual_script(js, "linalg_eigen_power_iter_v1", params),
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
  {_slider("lq-a11", '<i class="lk-var">a</i><sub>11</sub>', "lq-v11", f"{a11:.1f}", -30, 30, i11, "调整二次型系数 a11")}
  {_slider("lq-a12", '<i class="lk-var">a</i><sub>12</sub> (交叉项半值)', "lq-v12", f"{a12:.1f}", -25, 25, i12, "调整矩阵非对角元 a12")}
  {_slider("lq-a22", '<i class="lk-var">a</i><sub>22</sub>', "lq-v22", f"{a22:.1f}", -30, 30, i22, "调整二次型系数 a22")}
  <div id="lq-tx" class="lk-seg" role="radiogroup" aria-label="变换类型">
    <button type="button" id="lq-ortho" value="ortho" data-val="ortho" aria-pressed="{'true' if tx_mode == 'ortho' else 'false'}" aria-label="正交旋转变换">正交旋转 x=Qy</button>
    <button type="button" id="lq-cong" value="congruence" data-val="congruence" aria-pressed="{'true' if tx_mode == 'congruence' else 'false'}" aria-label="一般合同变换">一般合同 x=Cy</button>
  </div>
  <button type="button" id="lq-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar">
  <span class="lk-kpi" id="lq-a12-r">矩阵元 a₁₂ (交叉项/2) = {a12:.1f}</span>
  <span class="lk-kpi" id="lq-minors">顺序主子式 Δ₁={a11:.1f}, Δ₂={a11*a22-a12*a12:.2f}</span>
  <span class="lk-kpi" id="lq-lams">特征值</span>
  <span class="lk-kpi" id="lq-inertia">惯性指数</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1"><div class="frame">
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
        <text class="ts lk-halo" id="lq-expr" x="190" y="418" text-anchor="middle">二次型</text>
      </g>
      <g data-s="2">
        <line id="lq-ax1" x1="95" y1="310" x2="285" y2="120" stroke="var(--accent)" stroke-dasharray="5 3" stroke-width="2"/>
        <line id="lq-ax2" x1="95" y1="120" x2="285" y2="310" stroke="var(--info)" stroke-dasharray="5 3" stroke-width="2"/>
        <text class="ve-el lk-halo" id="lq-def" x="190" y="26" text-anchor="middle">定性判别</text>
      </g>
      <g data-s="3">
        <rect x="364" y="42" width="212" height="366" rx="8" fill="var(--bg)" fill-opacity="0.58" stroke="var(--border-bright)" stroke-width="1.4"/>
        <text class="th lk-halo" id="lq-mtitle" x="470" y="74" text-anchor="middle">正交旋转 x = Qy</text>
        <path id="lq-canon" fill="none" stroke="var(--accent)" stroke-width="2.2" d="M430 165"/>
        <text class="ts lk-halo" id="lq-c1" x="470" y="253" text-anchor="middle">对角形</text>
        <text class="ve-el lk-halo" id="lq-c2" x="470" y="288" text-anchor="middle">惯性指数</text>
        <line x1="470" y1="314" x2="470" y2="380" stroke="var(--border-bright)" stroke-dasharray="3 3"/>
        <rect id="lq-lam1-b" x="470" y="324" width="60" height="16" rx="3" fill="var(--ok)" fill-opacity="0.65"/>
        <rect id="lq-lam2-b" x="470" y="352" width="25" height="16" rx="3" fill="var(--info)" fill-opacity="0.65"/>
      </g>
    </svg></div>
  <figcaption><span class="fig-n"></span>实对称矩阵的非对角元是交叉项系数的一半。左图等值线取绝对值 0.6、1、2，正定、秩一半正定或不定时取正值，负定或负半定时取负值。零型的零等值集是全平面。</figcaption>
  <ol class="ve-cap">
    <li>二阶实对称矩阵正定当且仅当两个顺序主子式均为正。行列式为零时仍须区分半正定、半负定和零型。</li>
    <li>右图画绝对值为 1 的同号等值线，两幅图各自等比缩放。先按特征向量作正交旋转 Q，条长显示原特征值相对大小，向左为负。</li>
    <li>合同模式将 Q 中每个非零特征值对应的列再除以该特征值绝对值的平方根。所得 C 可逆，系数变成 1、−1 或 0，正负惯性指数不变。</li>
  </ol></figure>"""
    js = _interactive(
        r"""
  const [aa,bb,dd]=['11','12','22'].map(k=>numeric('lq-a'+k));
  const a=aa/10,b=bb/10,d=dd/10;
  text('lq-v11',fmt(a,1));text('lq-v12',fmt(b,1));text('lq-v22',fmt(d,1));
  const det=(aa*dd-bb*bb)/100,trace=(aa+dd)/10,delta=Math.hypot(a-d,2*b);
  const l1=det===0?Math.max(trace,0):(trace+delta)/2;
  const l2=det===0?Math.min(trace,0):(trace-delta)/2;
  const p=Number(l1>0)+Number(l2>0),q=Number(l1<0)+Number(l2<0);
  const kind=p===2?(inEnglish?'Positive definite':'正定'):q===2?(inEnglish?'Negative definite':'负定'):p*q?(inEnglish?'Indefinite':'不定'):p?(inEnglish?'Positive semidefinite, rank 1':'半正定（秩一）'):q?(inEnglish?'Negative semidefinite, rank 1':'半负定（秩一）'):(inEnglish?'Zero form':'零型');
  const angle=.5*Math.atan2(2*b,a-d),c=Math.cos(angle),s=Math.sin(angle);
  set('lq-ax1',{x1:190-130*c,y1:215+130*s,x2:190+130*c,y2:215-130*s});
  set('lq-ax2',{x1:190+130*s,y1:215+130*c,x2:190-130*s,y2:215-130*c});
  function curves(u,v,c,s,X,Y,R,levels){
    if(!u && !v) return '';
    const nz=[u,v].filter(t=>t!==0).map(Math.abs);
    const smallest=Math.min(...nz);
    const scale=R*Math.sqrt(smallest/Math.max(...levels));
    const point=(x,y)=>[X+scale*(c*x-s*y),Y-scale*(s*x+c*y)].join(',');
    let path='';
    for(const level of levels){
      const rx=u?Math.sqrt(level/Math.abs(u)):0,ry=v?Math.sqrt(level/Math.abs(v)):0;
      if(u*v>0){
        for(let i=0;i<=128;i++){
          const t=i*Math.PI/64;
          path+=(i?'L':'M')+point(rx*Math.cos(t),ry*Math.sin(t));
        }
        path+='Z';
      }else if(u*v<0){
        for(const sign of [-1,1]){
          for(let i=-48;i<=48;i++){
            const t=i/54;
            path+=(i===-48?'M':'L')+point(sign*rx*Math.cosh(t),ry*Math.sinh(t));
          }
        }
      }else{
        for(const sign of [-1,1]){
          const h=R/scale;
          path+='M'+(u?point(sign*rx,-h):point(-h,sign*ry));
          path+='L'+(u?point(sign*rx,h):point(h,sign*ry));
        }
      }
    }
    return path;
  }
  const degenerate=p+q===0, panel=el('lq-curves');
  while(panel.firstChild) panel.removeChild(panel.firstChild);
  if(!degenerate){
    const path=document.createElementNS(panel.namespaceURI,'path');
    path.setAttribute('d',curves(l1,l2,c,s,190,215,p*q?77:p+q===1?96:141,[.6,1,2]));
    path.setAttribute('stroke',p?'var(--accent)':'var(--info)');
    path.setAttribute('stroke-width','1.8');
    path.setAttribute('fill','none');panel.appendChild(path);
  }
  const orth=mode==='ortho',k1=orth?l1:Math.sign(l1),k2=orth?l2:Math.sign(l2);
  set('lq-canon',{d:curves(k1,k2,1,0,470,156,p*q?35:p+q===1?42:60,[1])});
  const term=(n,power,places)=>(n<0?' − ':' + ')+fmt(Math.abs(n),places)+power;
  text('lq-def',kind);text('lq-expr',fmt(a,1)+'x₁²'+term(2*b,'x₁x₂',1)+term(d,'x₂²',1));
  text('lq-mtitle',orth?(inEnglish?'Rotation x = Qy':'正交旋转 x = Qy'):(inEnglish?'Congruence x = Cy':'一般合同 x = Cy'));
  text('lq-c1',fmt(k1,4)+'y₁²'+term(k2,'y₂²',4));
  text('lq-c2','p = '+p+', q = '+q+', z = '+(2-p-q));
  const norm=Math.max(Math.abs(l1),Math.abs(l2))||1;
  for(const [i,t] of [[1,l1],[2,l2]]){
    const width=80*Math.abs(t)/norm;
    set('lq-lam'+i+'-b',{width,x:t>=0?470:470-width,fill:t>=0?'var(--ok)':'var(--risk)'});
  }
  text('lq-a12-r','a₁₂ = '+fmt(b,1));
  text('lq-minors','Δ₁ = '+fmt(a,1)+', Δ₂ = '+fmt(det));
  text('lq-lams','λ₁ ≈ '+fmt(l1,4)+', λ₂ ≈ '+fmt(l2,4));
  text('lq-inertia','(p, q) = ('+p+', '+q+') · '+kind);
"""
    )
    return _doc(
        register="paper",
        title="二次型主轴正交化与惯性指数分类器",
        subtitle="调节二次型矩阵元与非对角元 a₁₂，对比正交旋转保特征值与合同变换保惯性指数",
        body_html=body,
        script_js=_bilingual_script(js, "linalg_quad_conic_axes_v1", params),
    )


def _build_linalg_det_cofactor_volume(
    params: dict[str, Any], *, doc_fn: Callable[..., str] = _doc,
) -> str:
    mode = str(params.get("mode", "shear")).strip()
    if mode not in ("volume", "shear", "cofactor"):
        mode = "shear"
    k_v = _safe_float(params.get("k"), 1.2, -2.0, 2.0)
    c_v = _safe_float(params.get("c"), 1.0, 0.2, 2.0)
    row_v = _safe_int(params.get("row"), 1, 1, 3)
    ki, ci = int(round(k_v * 100)), int(round(c_v * 100))
    body = f"""<section class="ctrl-bar">
  {_seg_group_extra("ldv-mode", "选择行列式几何与展开模式", [("volume", "有向面积/体积"), ("shear", "剪切保体积"), ("cofactor", "按行余子式展开")], mode)}
  {_slider("ldv-k", "剪切 <i>k</i>", "ldv-kv", f"{k_v:.2f}", -200, 200, ki, "调整剪切或底面纵坐标 k")}
  {_slider("ldv-c", "缩放 <i>c</i>", "ldv-cv", f"{c_v:.2f}", 20, 200, ci, "调整横向尺度 c")}
  {_slider("ldv-row", "展开行 <i>i</i>", "ldv-rv", str(row_v), 1, 3, row_v, "选择拉普拉斯按行展开行号")}
  <button type="button" id="ldv-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="readout lk-kpi-bar">
  <span class="pill lk-kpi" id="ldv-k1">det(A) = —</span>
  <span class="pill lk-kpi" id="ldv-k2">体积缩放 |det| = —</span>
  <span class="pill lk-kpi" id="ldv-k3">定向: —</span>
  <span class="pill lk-kpi" id="ldv-k4">展开行 i —</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1"><div class="frame">
    <svg class="ve-svg" viewBox="0 0 600 450" role="img" aria-label="行列式有向面积、剪切不变性与按行余子式展开图">
      <title>行列式剪切等积变形与 3x3 拉普拉斯按行余子式展开</title>
      <desc>左侧展示剪切与缩放下平行四边形与单位高度棱柱投影的有向面积与符号翻转，右侧高亮 3x3 行列式按第 i 行展开余子式</desc>
      {_defs_4layer_extra("ldv", 600, 450)}
      <g data-s="1">
        <line x1="34" y1="235" x2="344" y2="235" stroke="var(--border-bright)" marker-end="url(#ldv-ah-t)"/>
        <line x1="147" y1="392" x2="147" y2="73" stroke="var(--border-bright)" marker-end="url(#ldv-ah-t)"/>
        <polygon id="ldv-unit" points="147,235 192,235 192,190 147,190" fill="none" stroke="var(--border-bright)" stroke-dasharray="4 3"/>
        <line id="ldv-shear-g" x1="38" y1="190" x2="340" y2="190" stroke="var(--ok)" stroke-width="1.2" stroke-dasharray="4 3"/>
        <polygon id="ldv-para" points="147,235 192,235 246,190 201,190" fill="url(#ldv-wash-i)" stroke="var(--info)" stroke-width="2"/>
        <path id="ldv-top" fill="none" d="" stroke="var(--accent)" stroke-dasharray="4 2" stroke-width="1.6"/>
        <line id="ldv-v1" x1="147" y1="235" x2="192" y2="235" stroke="var(--accent)" stroke-width="2.4" marker-end="url(#ldv-ah-a)"/>
        <line id="ldv-v2" x1="147" y1="235" x2="201" y2="190" stroke="var(--info)" stroke-width="2.4" marker-end="url(#ldv-ah-i)"/>
        <text class="ve-el lk-halo" id="ldv-det-lbl" x="188" y="44" text-anchor="middle">有向面积</text>
        <text class="ts" id="ldv-scale" x="188" y="422" text-anchor="middle">虚线为单位正方形</text>
      </g>
      <g data-s="2">
        <rect x="372" y="34" width="204" height="366" rx="10" fill="var(--surface)" stroke="var(--border-bright)" stroke-width="1.2"/>
        <text class="th" x="474" y="62" text-anchor="middle">3×3 按行余子式展开</text>
        <rect id="ldv-rband" x="394" y="84" width="160" height="32" rx="6" fill="url(#ldv-wash-a)" stroke="var(--accent)" stroke-width="1.3"/>
        <g id="ldv-mat"></g>
        <text class="ts" id="ldv-exp1" x="474" y="226" text-anchor="middle">展开符号</text>
        <text class="ve-el" id="ldv-exp2" x="474" y="353" text-anchor="middle">三阶行列式</text>
        <text class="ts" id="ldv-exp3" x="474" y="266" text-anchor="middle">代数余子式</text>
        <text class="ts" id="ldv-exp4" x="474" y="308" text-anchor="middle">三项贡献</text>
      </g>
    </svg></div>
  <figcaption><span class="fig-n"></span>左侧用两列张成平行四边形。右侧是另一道三阶展开例题，行列式给出单位立方体的有向体积倍率。上方指标对应所选模式。</figcaption>
  <ol class="ve-cap">
    <li>剪切时左图两列为 (c, 0) 与 (k, 1)，顶边平移不改变高，行列式为 c。第三个模式保留这幅图作比较。</li>
    <li>体积模式把底面两列改为 (c, 0) 与 (1, k)，棱柱高为 1。行列式为 ck，负值表示反向，等于零时退化。</li>
    <li>右图逐行显示符号、代数余子式和各项乘积。展开结果与行号无关，任意异行的元素与这一行的代数余子式对应相乘再求和为零。</li>
  </ol></figure>"""
    js = _interactive(
        r"""
  const k=numeric('ldv-k')/100,c=numeric('ldv-c')/100,i=numeric('ldv-row')-1;
  text('ldv-kv',fmt(k));text('ldv-cv',fmt(c));text('ldv-rv',i+1);
  const volume=mode==='volume',x=volume?1:k,y=volume?k:1;
  const pos=(x,y)=>[147+45*x,235-45*y];
  const box=[pos(0,0),pos(c,0),pos(c+x,y),pos(x,y)],top=box.map(([u,v])=>[u+31,v-34]);
  const area=c*y;
  set('ldv-para',{points:box.join(' '),fill:area<0?'url(#ldv-wash-r)':'url(#ldv-wash-i)',stroke:area<0?'var(--risk)':'var(--info)'});
  set('ldv-v1',{x2:box[1][0],y2:box[1][1],'marker-end':c<.4?'none':'url(#ldv-ah-a)'});
  set('ldv-v2',{x2:box[3][0],y2:box[3][1]});
  set('ldv-top',{d:volume?'M'+top.join(' L')+' Z'+box.map((p,j)=>'M'+p+' L'+top[j]).join(' '):''});
  el('ldv-shear-g').style.display=volume?'none':'inline';
  text('ldv-det-lbl',(volume?(inEnglish?'Signed volume ck =  ':'有向体积 ck = '):(inEnglish?'Signed area c =  ':'有向面积 c = '))+fmt(area,4));
  const M=[[2,k,0],[1,c,1],[0,1,2]],g=el('ldv-mat');
  while(g.firstChild) g.removeChild(g.firstChild);
  set('ldv-rband',{y:84+34*i});
  M.forEach((row,h)=>row.forEach((v,j)=>{
    const t=document.createElementNS(g.namespaceURI,'text');
    t.setAttribute('class',h===i?'ve-el':'t');
    t.setAttribute('x',422+j*52);t.setAttribute('y',105+h*34);
    t.setAttribute('text-anchor','middle');t.textContent=Number(v.toFixed(2));g.appendChild(t);
  }));
  const cof=M[i].map((v,j)=>{
    const [t,u]=M.filter((r,h)=>h!==i).map(row=>row.filter((x,k)=>k!==j));
    return ((i+j)%2?-1:1)*(t[0]*u[1]-t[1]*u[0]);
  });
  const terms=cof.map((v,j)=>v*M[i][j]);
  const sum=Math.round(terms.reduce((a,b)=>a+b,0)*100)/100;
  text('ldv-exp1','i = '+(i+1)+(i===1?'   −   +   −':'   +   −   +'));
  text('ldv-exp2','det(M) = '+fmt(sum));
  text('ldv-exp3','Cᵢⱼ   '+cof.map(t=>fmt(t)).join('  '));
  text('ldv-exp4','mᵢⱼ Cᵢⱼ   '+terms.map(t=>fmt(t)).join('  '));
  const det=mode==='cofactor'?sum:area;
  text('ldv-k1',(mode==='cofactor'?'det(M) = ':'det = ')+fmt(det,4));
  text('ldv-k2','|det| = '+fmt(Math.abs(det),4));
  text('ldv-k3',det>0?(inEnglish?'Preserved':'保持定向'):det<0?(inEnglish?'Reversed':'反转定向'):(inEnglish?'Degenerate':'退化'));
  text('ldv-k4','i = '+(i+1));
"""
    )
    return doc_fn(
        register="blueprint",
        title="行列式有向面积/体积、剪切不变性与余子式展开",
        subtitle="直观感受剪切等积不变性、负行列式定向翻转与 3×3 拉普拉斯按行展开",
        body_html=body,
        script_js=_bilingual_script(js, "linalg_det_cofactor_volume_v1", params),
    )


def _build_linalg_block_matrix_inverse(
    params: dict[str, Any], *, doc_fn: Callable[..., str] = _doc,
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
  <span class="pill lk-kpi" id="lbm-k1">—</span>
  <span class="pill lk-kpi" id="lbm-k2">—</span>
  <span class="pill lk-kpi" id="lbm-k3">—</span>
  <span class="pill lk-kpi" id="lbm-k4">—</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1"><div class="frame">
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
        <text class="ts" id="lbm-foot" x="320" y="346" text-anchor="middle">乘回核验</text>
      </g>
    </svg></div>
  <figcaption><span class="fig-n"></span>推导步进按行依次标出右图四个位置。乘法模式中，右图为左图矩阵右乘分块阵后的积，右因子第一行是 X、Y，第二行是 Z、W。</figcaption>
  <ol class="ve-cap">
    <li>左阵每个块列的宽度须等于右阵对应块行的高度。相乘时保留因子次序。</li>
    <li>两种求逆模式都取可逆方阵 A、B，阶数可以不同。主对角块原位取逆，副对角块取逆再交换位置。比较乘回后的对角项。</li>
    <li>伴随模式用标量组成的二阶矩阵 A，右图为经典伴随阵 A*。恒等式 AA* = det(A) E 对奇异阵也成立。一般分块阵不能直接套标量换位公式。</li>
  </ol></figure>"""
    js = (
        "(function(){" + _JS_SEG_HELPER +
        "var ss=document.getElementById('lbm-step'),sv=document.getElementById('lbm-sv'),"
        "lt1=document.getElementById('lbm-lt1'),lt2=document.getElementById('lbm-lt2'),lt3=document.getElementById('lbm-lt3'),lt4=document.getElementById('lbm-lt4'),"
        "rt1=document.getElementById('lbm-rt1'),rt2=document.getElementById('lbm-rt2'),rt3=document.getElementById('lbm-rt3'),rt4=document.getElementById('lbm-rt4'),"
        "a1=document.getElementById('lbm-arc1'),a2=document.getElementById('lbm-arc2'),mdTxt=document.getElementById('lbm-mid'),ft=document.getElementById('lbm-foot'),"
        "k1=document.getElementById('lbm-k1'),k2=document.getElementById('lbm-k2'),k3=document.getElementById('lbm-k3'),k4=document.getElementById('lbm-k4'),"
        "rst=document.getElementById('lbm-reset');"
        "function upd(){var md=_gs('lbm-mode','anti_inv'),st=ss?+ss.value:2;if(sv)sv.textContent=st;"
        "var cfg={mul:{L:['A','B','C','D'],R:['AX+BZ','AY+BW','CX+DZ','CY+DW'],arc1:'M248 125 L386 125',arc2:'M248 234 L386 234',mid:(inEnglish?'Block row times block column':'分块左行 × 右列维度相容'),f:'× [[X, Y], [Z, W]]',k2:(inEnglish?'Match inner dimensions':'按对应宽高分块'),k3:(inEnglish?'Multiply in order':'动作: 按行乘列')},"
        "diag_inv:{L:['A','0','0','B'],R:['A⁻¹','0','0','B⁻¹'],arc1:'M248 125 L386 125',arc2:'M248 234 L386 234',mid:(inEnglish?'Invert diagonal blocks in place':'准对角阵原位直接取逆'),f:'diag(A,B)⁻¹ = diag(A⁻¹, B⁻¹)',k2:(inEnglish?'det(A) ≠ 0 and det(B) ≠ 0':'可逆条件: |A|≠0 且 |B|≠0'),k3:(inEnglish?'Invert each diagonal block':'动作: 主对角子块原位取逆')},"
        "anti_inv:{L:['0','A','B','0'],R:['0','B⁻¹','A⁻¹','0'],arc1:'M248 125 C310 125,325 234,386 234',arc2:'M248 234 C310 234,325 125,386 125',mid:(inEnglish?'Invert and swap the off-diagonal blocks':'副对角求逆必交叉换位!'),f:(inEnglish?'Check AA⁻¹=E, BB⁻¹=E':'左乘校验: AA⁻¹=E, BB⁻¹=E'),k2:(inEnglish?'det(A) ≠ 0 and det(B) ≠ 0':'可逆条件: |A|≠0 且 |B|≠0'),k3:(inEnglish?'Exchange A⁻¹ and B⁻¹':'动作: A⁻¹ 与 B⁻¹ 交叉换位')},"
        "adj:{L:['a','b','c','d'],R:['d','−b','−c','a'],arc1:'M248 125 C310 100,325 100,386 125',arc2:'M248 234 C310 260,325 260,386 234',mid:'A → A*',f:'AA* = (ad − bc) E',k2:(inEnglish?'2 by 2, singular allowed':'二阶例子，允许奇异'),k3:(inEnglish?'Swap diagonal and negate off-diagonal':'交换对角元，其余取相反数')}};"
        "var c=cfg[md]||cfg.anti_inv;"
        "for(var i=1;i<=4;i++){var box=document.getElementById('lbm-R'+i);"
        "box.setAttribute('stroke-width',i===st?'3':'1');box.setAttribute('stroke',i===st?'var(--accent)':'var(--border-bright)');}"
        "k1.textContent=md==='mul'?(inEnglish?'Product at right':'右图为积'):md==='adj'?(inEnglish?'Adjugate at right':'右图为伴随阵'):(inEnglish?'Inverse at right':'右图为逆阵');"
        "[lt1,lt2,lt3,lt4].forEach(function(el,idx){if(el)el.textContent=c.L[idx];});"
        "[rt1,rt2,rt3,rt4].forEach(function(el,idx){if(el)el.textContent=c.R[idx];});"
        "if(a1){a1.setAttribute('d',c.arc1);a1.setAttribute('stroke-width',st>=2?'2.6':'1.5');}"
        "if(a2){a2.setAttribute('d',c.arc2);a2.setAttribute('stroke-width',st>=3?'2.6':'1.5');}"
        "if(mdTxt)mdTxt.textContent=c.mid;if(ft)ft.textContent=c.f+'     ('+(st>2?2:1)+', '+(st%2?1:2)+') → '+c.R[st-1];"
        "if(k2)k2.textContent=c.k2;if(k3)k3.textContent=c.k3;if(k4)k4.textContent=(inEnglish?'Step  ':'阶段: ')+st+' / 4';}"
        "_bs('lbm-mode',upd);if(ss){ss.addEventListener('input',upd);ss.addEventListener('change',upd);}"
        f"if(rst)rst.addEventListener('click',function(){{_ss('lbm-mode','{mode}');if(ss)ss.value='{step_v}';upd();}});upd();}})();"
    )
    return doc_fn(
        register="paper",
        title="分块矩阵乘法、准对角/副对角求逆与伴随矩阵",
        subtitle="以连线箭头高亮副对角分块阵求逆换位法则与 AA*=|A|E 伴随恒等式",
        body_html=body,
        script_js=_bilingual_script(js, "linalg_block_matrix_inverse_v1", params),
    )


def _build_linalg_gram_schmidt_proj(
    params: dict[str, Any], *, doc_fn: Callable[..., str] = _doc,
) -> str:
    mode = str(params.get("mode", "gs")).strip()
    if mode not in ("gs", "lstsq"):
        mode = "gs"
    theta_v = _safe_int(params.get("theta"), 52, 20, 150)
    step_v = _safe_int(params.get("step"), 3, 1, 3)
    by_v = _safe_float(params.get("by"), 1.2, -1.2, 2.0)
    by_i = int(round(by_v * 100))
    body = f"""<section class="ctrl-bar">
  {_seg_group_extra("lgs-mode", "选择正交化与最小二乘模式", [("gs", "Gram-Schmidt 正交化"), ("lstsq", "最小二乘正交投影")], mode)}
  {_slider("lgs-theta", "参数角 &theta;", "lgs-tv", f"{theta_v}°", 20, 150, theta_v, "调整角度参数 theta")}
  {_slider("lgs-step", "步进 1→3", "lgs-sv", str(step_v), 1, 3, step_v, "分步显示投影减法与单位化")}
  {_slider("lgs-by", "目标高 <i>b</i><sub>y</sub>", "lgs-bv", f"{by_v:.2f}", -120, 200, by_i, "调整最小二乘目标向量高度")}
  <button type="button" id="lgs-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="readout lk-kpi-bar">
  <span class="pill lk-kpi" id="lgs-k1">—</span>
  <span class="pill lk-kpi" id="lgs-k2">—</span>
  <span class="pill lk-kpi" id="lgs-k3">—</span>
  <span class="pill lk-kpi" id="lgs-k4">—</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1"><div class="frame">
    <svg class="ve-svg" viewBox="0 0 600 450" role="img" aria-label="施密特正交化逐步减投影与最小二乘垂直投影图">
      <title>Gram-Schmidt 正交化直角锁定与最小二乘残差向量 e⊥Col(A)</title>
      <desc>展示从斜向量减去投影分量得到精确正交基及目标向量向列空间正交投影</desc>
      {_defs_4layer_extra("lgs", 600, 450)}
      <g data-s="1">
        <line id="lgs-sub" x1="32" y1="250" x2="370" y2="250" stroke="var(--info)" opacity="0.26" stroke-width="6"/>
        <line x1="32" y1="250" x2="370" y2="250" stroke="var(--border-bright)" marker-end="url(#lgs-ah-t)"/>
        <line x1="190" y1="391" x2="190" y2="42" stroke="var(--border-bright)" marker-end="url(#lgs-ah-t)"/>
        <circle id="lgs-uc" cx="190" cy="250" r="90" fill="none" stroke="var(--border-bright)" stroke-dasharray="3 3"/>
      </g>
      <g data-s="2">
        <line id="lgs-a1" x1="190" y1="250" x2="360" y2="250" stroke="var(--info)" stroke-width="2.4" marker-end="url(#lgs-ah-i)"/>
        <line id="lgs-a2" x1="190" y1="250" x2="290" y2="155" stroke="var(--text-2)" stroke-width="2" stroke-dasharray="5 3" marker-end="url(#lgs-ah-t)"/>
        <line id="lgs-proj" x1="190" y1="250" x2="290" y2="250" stroke="var(--warn)" stroke-width="2.2" marker-end="url(#lgs-ah-t)"/>
        <line id="lgs-drop" x1="290" y1="155" x2="290" y2="250" stroke="var(--accent)" stroke-width="1.6" stroke-dasharray="4 3"/>
        <line id="lgs-b2" x1="190" y1="250" x2="190" y2="155" stroke="var(--accent)" stroke-width="2.6" marker-end="url(#lgs-ah-a)"/>
        <polyline id="lgs-rt" points="184,250 184,286 190,286" fill="none" stroke="var(--ok)" stroke-width="2"/>
        <circle id="lgs-halo-c" cx="190" cy="250" r="16" fill="url(#lgs-halo)"/>
      </g>
      <g data-s="3">
        <rect x="381" y="84" width="200" height="260" rx="10" fill="var(--surface)" stroke="var(--border)"/>
        <text class="ve-el lk-halo" id="lgs-la1" x="481" y="139" text-anchor="middle" style="fill:var(--info)">α₁</text>
        <text class="ts lk-halo" id="lgs-la2" x="481" y="190" text-anchor="middle">α₂</text>
        <text class="ve-el lk-halo" id="lgs-lb2" x="481" y="292" text-anchor="middle">正交分量</text>
        <text class="ts lk-halo" id="lgs-lproj" x="481" y="241" text-anchor="middle" style="fill:var(--warn)">投影</text>
        <text class="th lk-halo" id="lgs-tag" x="300" y="426" text-anchor="middle">正交投影</text>
      </g>
    </svg></div>
  <figcaption><span class="fig-n"></span>两种模式都向 α₁ = (19/11, 0) 张成的直线投影。正交化的第二列 α₂ = 1.5(cos θ, sin θ)。最小二乘模式取 A 仅含第一列，目标 b = (1.5 cos θ, bᵧ)，此时 θ 只控制横坐标。</figcaption>
  <ol class="ve-cap">
    <li>先求投影 p = kα₁，其中 k 是目标与 α₁ 的内积除以 α₁ 的模长平方。再相减取正交分量，最后检查单位化或法方程。</li>
    <li>正交化时，β₂ = α₂ − p。只有非零的正交向量才能归一，这里的角度范围排除了共线。虚线圆的半径为 1。</li>
    <li>最小二乘解为 k，残差 e = b − p 满足 Aᵀe = 0。当 bᵧ 为零时恰有精确解，这时不画残差方向。</li>
  </ol></figure>"""
    js = _interactive(
        r"""
  const th=numeric('lgs-theta'),st=numeric('lgs-step'),by=numeric('lgs-by')/100;
  const rad=th*Math.PI/180,gs=mode==='gs',norm=gs&&st===3;
  const x=th===90?0:1.5*Math.cos(rad),y=gs?1.5*Math.sin(rad):by;
  const k=11*x/19,u=190+90*x,v=250-90*y;
  text('lgs-tv',th+'°');text('lgs-sv',st);text('lgs-bv',fmt(by));
  set('lgs-a1',{x2:190+90*(norm?1:19/11)});
  set('lgs-a2',{x2:u,y2:v,'marker-end':Math.hypot(x,y)>.16?'url(#lgs-ah-t)':'none'});
  set('lgs-proj',{x2:u,'marker-end':Math.abs(x)>.16?'url(#lgs-ah-t)':'none'});
  set('lgs-drop',{x1:u,y1:v,x2:u,y2:250});
  const o=gs?190:u,t=norm?160:v;
  set('lgs-b2',{x1:o,y1:250,x2:o,y2:t,'marker-end':Math.abs(t-250)>14?'url(#lgs-ah-a)':'none'});
  const h=Math.min(13,Math.abs(250-t)/2),sgn=y<0?1:-1;
  set('lgs-rt',{points:[[o+h,250],[o+h,250+sgn*h],[o,250+sgn*h]].join(' ')});
  set('lgs-halo-c',{cx:o,cy:250});
  for(const [id,show] of [['b2',st>=2&&y!==0],['rt',st>=2&&y!==0],['uc',norm],['sub',!gs],['halo-c',st===3]]){
    el('lgs-'+id).style.display=show?'inline':'none';
  }
  text('lgs-la1',norm?'q₁ = (1, 0)':'α₁ = (19/11, 0)');
  text('lgs-la2',(gs?'α₂':'b')+' ≈ ('+fmt(x,3)+', '+fmt(y,3)+')');
  text('lgs-lproj','p ≈ ('+fmt(x,3)+', 0)');
  text('lgs-lb2',norm?'q₂ = (0, 1)':(gs?'β₂':'e')+' ≈ (0, '+fmt(y,3)+')');
  text('lgs-tag',st===1?(inEnglish?'Project onto the first column':'向第一列投影'):st===2?(inEnglish?'Subtract the projection':'减去投影分量'):gs?(inEnglish?'Orthonormal basis':'标准正交基'):y===0?(inEnglish?'Exact solution':'精确解'):'Aᵀe = 0');
  text('lgs-k1',gs?'β₁ · β₂ = 0':'Aᵀe = 0');
  text('lgs-k2',(gs?'k ≈ ':'x̂ ≈ ')+fmt(k,4));
  text('lgs-k3',(gs?'‖β₂‖ ≈ ':'‖e‖ = ')+fmt(Math.abs(y),4));
  text('lgs-k4',st+' / 3');
"""
    )
    return doc_fn(
        register="blueprint",
        title="施密特正交化过程与最小二乘正交投影",
        subtitle="分步呈现减去投影分量后内积归零的直角锁定，以及最小二乘残差 e ⊥ Col(A)",
        body_html=body,
        script_js=_bilingual_script(js, "linalg_gram_schmidt_proj_v1", params),
    )
