"""Linear maps, elimination, subspaces, eigenvectors and the public builder imports."""

from __future__ import annotations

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
from .u_linalg_geometry import (
    _build_linalg_block_matrix_inverse as _build_linalg_block_matrix_inverse,
)
from .u_linalg_geometry import (
    _build_linalg_det_cofactor_volume as _build_linalg_det_cofactor_volume,
)
from .u_linalg_geometry import _build_linalg_gram_schmidt_proj as _build_linalg_gram_schmidt_proj
from .u_linalg_geometry import _build_linalg_quad_conic_axes as _build_linalg_quad_conic_axes
from .u_linalg_tools import _bilingual_script, _interactive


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
        "lt-mode",
        "选择线性变换与行列式视图",
        [
            ("2d_det", "2D 有向面积"),
            ("3d_cube", "3D 体积倍率"),
            ("ab_ba", "AB vs BA"),
            ("svd", "SVD 分解"),
        ],
        mode,
    )
    body = f"""<section class="ctrl-bar">
  <label>变换视图: {seg_mode}</label>
  <label for="lt-a">a: <strong id="lt-av">{a_v:.2f}</strong>
    <input class="lk-slider" id="lt-a" type="range" min="-250" max="250" value="{ai}" aria-label="调整矩阵元素 a">
  </label>
  <label for="lt-b">b: <strong id="lt-bv">{b_v:.2f}</strong>
    <input class="lk-slider" id="lt-b" type="range" min="-250" max="250" value="{bi}" aria-label="调整矩阵元素 b">
  </label>
  <label for="lt-c">c: <strong id="lt-cv">{c_v:.2f}</strong>
    <input class="lk-slider" id="lt-c" type="range" min="-250" max="250" value="{ci}" aria-label="调整矩阵元素 c">
  </label>
  <label for="lt-d">d: <strong id="lt-dv">{d_v:.2f}</strong>
    <input class="lk-slider" id="lt-d" type="range" min="-250" max="250" value="{di}" aria-label="调整矩阵元素 d">
  </label>
  <button type="button" id="lt-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <div class="lk-kpi"><span>行列式 det(A)</span><strong id="lt-k-d">{det:.4f}</strong></div>
  <div class="lk-kpi"><span>矩阵秩 r(A)</span><strong id="lt-k-r">—</strong></div>
  <div class="lk-kpi"><span>几何定向</span><strong id="lt-k-o">—</strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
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
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>两列是标准基的像。左图同一标尺下，有向面积乘以 det(A)。零矩阵把整个平面压成一点，秩一时像是一条直线。</figcaption>
  <ol class="ve-cap">
    <li>行列式为正时保持定向，为负时反转定向。小的非零行列式仍对应可逆矩阵。</li>
    <li>右侧小图单独等比缩放。三维视图取 M = diag(A,1)。交换矩阵 B 对调两个坐标，实线连接原点与 ABe₁，虚线连接原点与 BAe₁。</li>
    <li>SVD 视图画单位圆的像。两个正交因子都可能包含反射，半轴是奇异值，允许退化成线段或一点。</li>
  </ol>
</figure>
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
  g.textContent='';
  for(let j=-2;j<=2;j++){
    for(const [x,y,h,k] of [[a,c,b,d],[b,d,a,c]]){
      const line=document.createElementNS(g.namespaceURI,'line');
      line.setAttribute('x1',at(j*x-2*h,j*y-2*k)[0]);
      line.setAttribute('y1',at(j*x-2*h,j*y-2*k)[1]);
      line.setAttribute('x2',at(j*x+2*h,j*y+2*k)[0]);
      line.setAttribute('y2',at(j*x+2*h,j*y+2*k)[1]);
      line.setAttribute('stroke','var(--border-bright)');
      line.setAttribute('opacity','.42');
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
        script_js=_bilingual_script(
            js,
            lesson=params,
            labels=["View", "a", "b", "c", "d"],
            texts={
                "head title, .kit-head h1": "Linear maps, oriented area and the SVD",
                ".kit-sub": "Change the entries of A and compare orientation, grid deformation and scaling by a scalar.",
                '#lt-mode [data-val="2d_det"]': "Signed area",
                '#lt-mode [data-val="3d_cube"]': "Volume scale",
                '#lt-mode [data-val="svd"]': "SVD",
                "#lt-reset": "Reset",
                ".lk-kpi > span": [
                    "Determinant det(A)",
                    "Rank r(A)",
                    "Orientation",
                ],
                "svg title": "A linear map, its determinant and the SVD",
                "desc": "The image of the unit square shows area and orientation. Compare AB with BA or inspect the ellipse obtained from the unit circle.",
                'text[x="42"][y="34"]': "Dashed unit square",
                "#lt-l1": "Column 1",
                "#lt-l2": "Column 2",
                "#lt-rtitle": "Signed area",
                "figcaption": "The columns are images of the standard basis vectors. On the common scale at left, signed area is multiplied by det(A). The zero matrix maps the plane to one point. A rank-one matrix maps it to a line.",
                "summary": "Key ideas",
                ".ve-cap > li": [
                    "Positive determinant preserves orientation and negative determinant reverses it. Any nonzero determinant, however small, implies invertibility.",
                    "The inset uses its own uniform scale. In 3D take M = diag(A, 1). Let B swap the two coordinates. Compare the solid image of the first basis vector under AB with the dashed image under BA.",
                    "The SVD view maps the unit circle. Both orthogonal factors may include a reflection. The semiaxes are the singular values. The ellipse can collapse to a segment or a point.",
                ],
                "#lt-rank": "Rank r(A) = —",
                "#lt-orient": "Orientation —",
            },
            aria={
                "#lt-mode": "Choose a transformation or determinant view",
                "#lt-a": "Change entry a",
                "#lt-b": "Change entry b",
                "#lt-c": "Change entry c",
                "#lt-d": "Change entry d",
                "#lt-reset": "Reset",
                "svg.ve-svg": "Column space, oriented area and the singular value decomposition",
            },
        ),
    )


def _build_linalg_gauss_rref_stepper(params: dict[str, Any]) -> str:
    mode = _safe_str(params.get("mode"), "solve_ab")
    if mode not in ("solve_ab", "inv_ae"):
        mode = "solve_ab"
    step = _safe_int(params.get("step"), 2, 0, 5)
    seg_mode = _seg_group(
        "lg-mode",
        "选择增广矩阵求解或初等行变换求逆",
        [("solve_ab", "[A|b] 行消元"), ("inv_ae", "[A|E]→[E|A⁻¹] 行求逆")],
        mode,
    )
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
  <span class="lk-kpi" id="lg-op">当前操作</span>
  <span class="lk-kpi" id="lg-cols">主元与自由列</span>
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
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>这里把整个增广矩阵左乘同一个可逆矩阵，保持方程组的解集。若另作系数列变换，必须追踪变量替换并换回原变量。</figcaption>
  <ol class="ve-cap">
    <li>消元为行阶梯形后，左侧主元个数为 r(A)。若最后一列 b 出现主元，原方程组无解。</li>
    <li>把每个主元归一并消去该列其余数得到唯一行最简形。相容时，每个非主元系数列对应一个自由变量。</li>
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
        script_js=_bilingual_script(
            js,
            lesson=params,
            labels=["Step"],
            texts={
                "head title, .kit-head h1": "Gaussian elimination to reduced row echelon form",
                ".kit-sub": "Track left multiplication by elementary matrices, pivot and free columns and row reduction of [A | E] to [E | A⁻¹].",
                '#lg-mode [data-val="solve_ab"]': "Solve [A | b]",
                '#lg-mode [data-val="inv_ae"]': "Invert [A | E]",
                "#lg-prev": "Previous",
                "#lg-next": "Next",
                "#lg-reset": "Reset",
                "#lg-step-r": "Step 2 / 5",
                "#lg-op": "Operation",
                "#lg-cols": "Pivot and free columns",
                "#lg-rank": "Rank r(A) = 2",
                "svg title": "Gaussian elimination to reduced row echelon form",
                "desc": "Elementary matrices multiply on the left. In the linear system, green marks pivot columns and amber marks free columns.",
                'text[x="111"][y="72"]': "Left factor Eₖ",
                "#lg-guard": "Keep variable order",
                "#lg-mtitle": "Reducing [A | b]",
                "#lg-stage": "Operation",
                "#lg-pivinfo": "Pivot and free columns",
                "figcaption": "Multiplying the entire augmented matrix on the left by an invertible matrix preserves the solution set. Column operations on the coefficient block require tracking and undoing the change of variables.",
                "summary": "Key ideas",
                ".ve-cap > li": [
                    "In echelon form, the number of pivots in the coefficient block equals r(A). A pivot in the last column b makes the system inconsistent.",
                    "Scale pivots to one and clear the other entries in their columns to obtain the unique reduced echelon form. In a consistent system, every nonpivot coefficient column corresponds to a free variable.",
                    "Use row operations on [A | E] to obtain [E | A⁻¹]. A zero row on the left means A is singular.",
                ],
            },
            aria={
                "#lg-mode": "Choose row reduction to solve a system or find an inverse",
                "#lg-prev": "Previous operation",
                "#lg-step": "Choose an elimination step",
                "#lg-next": "Next operation",
                "#lg-reset": "Reset",
                "svg.ve-svg": "Row reduction from REF to RREF",
            },
        ),
    )


def _build_linalg_four_subspaces(params: dict[str, Any]) -> str:
    view = _safe_str(params.get("view"), "strang")
    if view not in ("strang", "span_3d"):
        view = "strang"
    m_v = _safe_int(params.get("m"), 3, 2, 4)
    n_v = _safe_int(params.get("n"), 3, 2, 4)
    r_v = _safe_int(params.get("r"), 2, 1, min(4, m_v, n_v))
    seg_view = _seg_group(
        "lf-view",
        "选择四基本子空间或三维张成视图",
        [("strang", "Strang 四空间"), ("span_3d", "三维坐标投影")],
        view,
    )
    body = f"""<section class="ctrl-bar">
  {seg_view}
  <label for="lf-m">行数 <i class="lk-var">m</i>: <strong id="lf-mv">{m_v}</strong>
    <input id="lf-m" class="lk-slider" type="range" min="2" max="4" value="{m_v}" aria-label="调整矩阵行数 m">
  </label>
  <label for="lf-n">列数 <i class="lk-var">n</i>: <strong id="lf-nv">{n_v}</strong>
    <input id="lf-n" class="lk-slider" type="range" min="2" max="4" value="{n_v}" aria-label="调整矩阵列数 n">
  </label>
  <label for="lf-r">目标秩 <i class="lk-var">r</i>: <strong id="lf-rv">{r_v}</strong>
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
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>行空间与核在输入空间互为正交补，列空间与左核在输出空间互为正交补。目标秩若超过行数或列数，则取二者的较小值。图框只作分组，维数请读标数。</figcaption>
  <ol class="ve-cap">
    <li>任意 <i class="lk-var">x</i> 可唯一分解为 <i class="lk-var">x<sub>r</sub></i> &isin; Row(<i class="lk-var">A</i>) 与 <i class="lk-var">x<sub>n</sub></i> &isin; Null(<i class="lk-var">A</i>)，其中 <i class="lk-var">Ax<sub>n</sub></i> = 0。</li>
    <li>方程 <i class="lk-var">Ax</i> = <i class="lk-var">b</i> 无解时，最小二乘解 <i class="lk-var">x&#770;</i> 使残差 <i class="lk-var">e</i> = <i class="lk-var">b</i> &minus; <i class="lk-var">Ax&#770;</i> 落入 Null(<i class="lk-var">A</i><sup>T</sup>)，满足正规方程 <i class="lk-var">A</i><sup>T</sup><i class="lk-var">Ax&#770;</i> = <i class="lk-var">A</i><sup>T</sup><i class="lk-var">b</i>。</li>
    <li>列满秩保证相容时解唯一，行满秩保证任意右端都有解。投影视图取前 r 个标准向量为列空间的基，取前三个坐标作斜投影图，少于三维时补零。</li>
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
        "o3=document.getElementById('lf-nullt'),o4=document.getElementById('lf-orth'),btn=document.getElementById('lf-reset'),vw='"
        + view
        + "';"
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
        script_js=_bilingual_script(
            js,
            lesson=params,
            labels=["Rows m", "Columns n", "Target rank r"],
            texts={
                "head title, .kit-head h1": "The four fundamental subspaces and orthogonal projection",
                ".kit-sub": "Change the dimensions and rank to see how the column space, null space and least-squares residual are related.",
                '#lf-view [data-val="strang"]': "Four spaces",
                '#lf-view [data-val="span_3d"]': "3D projection",
                "#lf-reset": "Reset",
                "#lf-orth": "Residual e ⊥ Col(A)",
                "svg title": "Four fundamental subspaces of a matrix",
                "desc": "The boxes show the decompositions of the domain and codomain. Read the numerical dimensions. A dashed box denotes a trivial kernel.",
                "#lf-in": "Domain",
                "#lf-out": "Codomain",
                "#lf-3d-lbl": "Column space example",
                "#lf-proj": "Least squares · e = b − Ax̂ ⊥ Col(A)",
                "figcaption": "The row space and kernel are orthogonal complements in the domain, as are the column space and left kernel in the codomain. Rank is capped at the smaller matrix dimension. Use the numbers to read dimensions, since the boxes only group the spaces.",
                "summary": "Key ideas",
                ".ve-cap > li": [
                    "Every x splits uniquely as xᵣ + xₙ with xᵣ in Row(A) and xₙ in Null(A), so Axₙ = 0.",
                    "Even in an inconsistent system, the least-squares residual b − Ax̂ lies in Null(Aᵀ), giving the normal equations AᵀAx̂ = Aᵀb.",
                    "Full column rank gives uniqueness for consistent systems. Full row rank gives existence for every right side. The example spans the first r standard vectors and plots the first three coordinates in oblique projection, padding with zeros as needed.",
                ],
            },
            aria={
                "#lf-view": "Choose four spaces or a projection into three coordinates",
                "#lf-m": "Change the row count",
                "#lf-n": "Change the column count",
                "#lf-r": "Change the target rank",
                "#lf-reset": "Reset",
                "svg.ve-svg": "The four fundamental subspaces and orthogonal projection",
            },
        ),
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
        [
            ("sym_ortho", "对称阵正交轴"),
            ("oblique", "一般斜轴"),
            ("shear_defective", "Jordan 缺陷"),
            ("complex_rot", "复特征旋转"),
        ],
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
  <div class="lk-kpi"><span>矩阵特征结构</span><strong id="le-k-t">—</strong></div>
  <div class="lk-kpi"><span>夹角差 |∠(v, Av)|</span><strong id="le-k-d">—</strong></div>
  <div class="lk-kpi"><span>特征值谱</span><strong id="le-k-l">—</strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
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
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>特征向量 v 必须非零且 Av = λv。正、负特征值分别对应同向与反向，零特征值对应零像。实对称矩阵不同特征值的特征向量正交。</figcaption>
  <ol class="ve-cap">
    <li>左图以同一比例画 v 与 Av。夹角很小只代表接近共线，零像要另判。此处四个矩阵都可逆。</li>
    <li>这里的二阶 Jordan 块只有一条特征线。逆时针旋转 90° 的特征值为 ±i，实平面上没有特征线，旋转 180° 则每条过原点的直线都不变。</li>
    <li>右图每步归一化。对角化后若存在唯一的最大模特征值且初值在其特征子空间的分量非零，迭代方向才有相应保证。负主特征值会使朝向交替。</li>
  </ol>
</figure>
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
        script_js=_bilingual_script(
            js,
            lesson=params,
            labels=["Matrix", "Input θ", "Power k"],
            texts={
                "head title, .kit-head h1": "Eigenvectors and power iteration",
                ".kit-sub": "Rotate a unit vector to find Av = λv. Compare orthogonal and oblique eigenlines, a Jordan block and a quarter-turn.",
                '#le-preset [data-val="sym_ortho"]': "Symmetric",
                '#le-preset [data-val="oblique"]': "Oblique",
                '#le-preset [data-val="shear_defective"]': "Jordan block",
                '#le-preset [data-val="complex_rot"]': "Quarter-turn",
                "#le-play": "Advance +1",
                "#le-reset": "Reset",
                ".lk-kpi > span": [
                    "Structure",
                    "Angle ∠(v, Av)",
                    "Spectrum",
                ],
                "svg title": "Invariant lines and the directions of successive powers",
                "desc": "Compare v with its image Av. Repeated normalization may yield alignment or continued rotation.",
                "#le-snap": "Test for an eigenline",
                'text[x="505"][y="92"]': "Normalized iterates",
                "#le-tmsg": "Current direction",
                "figcaption": "An eigenvector v is nonzero and satisfies Av = λv. Positive and negative eigenvalues preserve and reverse direction, respectively. A zero eigenvalue gives the zero image. Eigenvectors of a real symmetric matrix with distinct eigenvalues are orthogonal.",
                "summary": "Key ideas",
                ".ve-cap > li": [
                    "The two vectors on the left share a scale. A small angle need not mean exact alignment. A zero image needs a separate test. All four matrices here are invertible.",
                    "The Jordan block has a single eigenline. A quarter-turn has eigenvalues ±i and no real eigenline. A half-turn preserves every line through the origin.",
                    "The right panel normalizes at each step. For a diagonalizable matrix, convergence to a dominant eigenline is guaranteed if the leading eigenvalue is unique in modulus and the starting vector has a nonzero component there. A negative leading eigenvalue alternates the orientation.",
                ],
                "#le-type": "Type —",
                "#le-ang-r": "Input θ = 45°",
                "#le-diff": "Angle ∠(v, Av) = —",
                "#le-lams": "Spectrum —",
            },
            aria={
                "#le-preset": "Choose a matrix with a particular eigenstructure",
                "#le-ang": "Rotate the input vector",
                "#le-k": "Change the iteration count",
                "#le-play": "Advance by one iteration",
                "#le-reset": "Reset",
                "svg.ve-svg": "Eigenvector alignment and power iteration",
            },
        ),
    )
