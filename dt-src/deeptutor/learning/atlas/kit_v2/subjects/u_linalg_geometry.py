"""Conic sections, volume, block inversion and projection experiments."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from ..shell import (
    _JS_SEG_HELPER,
    _defs_4layer,
    _defs_4layer_extra,
    _doc,
    _safe_float,
    _safe_int,
    _safe_str,
    _seg_group_extra,
    _slider,
)
from .u_linalg_tools import _bilingual_script, _interactive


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
  <div id="lq-tx" class="lk-seg" role="radiogroup" aria-label="变换类型">
    <button type="button" id="lq-ortho" value="ortho" data-val="ortho" aria-pressed="{"true" if tx_mode == "ortho" else "false"}" aria-label="正交旋转变换">正交旋转 x=Qy</button>
    <button type="button" id="lq-cong" value="congruence" data-val="congruence" aria-pressed="{"true" if tx_mode == "congruence" else "false"}" aria-label="一般合同变换">一般合同 x=Cy</button>
  </div>
  <button type="button" id="lq-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar">
  <span class="lk-kpi" id="lq-a12-r">矩阵元 a₁₂ (交叉项/2) = {a12:.1f}</span>
  <span class="lk-kpi" id="lq-minors">顺序主子式 Δ₁={a11:.1f}, Δ₂={a11 * a22 - a12 * a12:.2f}</span>
  <span class="lk-kpi" id="lq-lams">特征值</span>
  <span class="lk-kpi" id="lq-inertia">惯性指数</span>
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
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>实对称矩阵的非对角元是交叉项系数的一半。左图等值线取绝对值 0.6、1、2，正定、秩一半正定或不定时取正值，负定或负半定时取负值。零型的零等值集是全平面。</figcaption>
  <ol class="ve-cap">
    <li>二阶实对称矩阵正定当且仅当两个顺序主子式均为正。行列式为零时仍须区分半正定、半负定和零型。</li>
    <li>右图画绝对值为 1 的同号等值线，两幅图各自等比缩放。先按特征向量作正交旋转 Q，条长显示原特征值相对大小，向左为负。</li>
    <li>合同模式将 Q 中每个非零特征值对应的列再除以该特征值绝对值的平方根。所得 C 可逆，系数变成 1、−1 或 0，正负惯性指数不变。</li>
  </ol>
</figure>"""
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
  panel.textContent='';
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
        script_js=_bilingual_script(
            js,
            lesson=params,
            labels=["a₁₁", "a₁₂", "a₂₂"],
            texts={
                "head title, .kit-head h1": "Principal axes and inertia of quadratic forms",
                ".kit-sub": "Compare preservation of eigenvalues by orthogonal similarity with preservation of inertia by congruence.",
                "#lq-ortho": "Rotation x=Qy",
                "#lq-cong": "Congruence x=Cy",
                "#lq-reset": "Reset",
                "#lq-a12-r": "a₁₂ = 1.0",
                "#lq-minors": "Leading minors Δ₁=2.0, Δ₂=3.00",
                "#lq-lams": "Eigenvalues",
                "#lq-inertia": "Inertia",
                "svg title": "Principal axes and inertia",
                "desc": "Level sets and principal axes, with bars showing signed eigenvalues",
                "#lq-expr": "Quadratic form",
                "#lq-def": "Classification",
                "#lq-mtitle": "Rotation x = Qy",
                "#lq-c1": "Diagonal form",
                "#lq-c2": "Inertia",
                "figcaption": "For a symmetric matrix the off-diagonal entry is half the cross coefficient. The left panel shows levels of magnitude 0.6, 1 and 2. Use negative levels for negative definite or rank-one negative semidefinite forms, and positive levels otherwise. For the zero form the entire plane is the zero level set.",
                "summary": "Key ideas",
                ".ve-cap > li": [
                    "A real symmetric 2 by 2 matrix is positive definite exactly when both leading principal minors are positive. If its determinant vanishes, distinguish positive or negative semidefiniteness from the zero form.",
                    "The right panel uses a level of magnitude 1 with the same sign. Each plot has its own uniform scale. Q rotates to eigenvector coordinates. The bars show relative eigenvalue magnitudes, with negative values extending left.",
                    "For each nonzero eigenvalue, divide the corresponding column of Q by the square root of its absolute value. The resulting C is invertible. The new coefficients are 1, −1 or 0 and the inertia is unchanged.",
                ],
            },
            aria={
                "#lq-a11": "Adjust entry a₁₁",
                "#lq-a12": "Adjust entry a₁₂",
                "#lq-a22": "Adjust entry a₂₂",
                "#lq-tx": "Change of variables",
                "#lq-ortho": "Rotate the axes",
                "#lq-cong": "Use a general congruence",
                "#lq-reset": "Reset",
                "svg.ve-svg": "Level sets, orthogonal axes and inertia of a quadratic form",
            },
        ),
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
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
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
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>左侧用两列张成平行四边形。右侧是另一道三阶展开例题，行列式给出单位立方体的有向体积倍率。上方指标对应所选模式。</figcaption>
  <ol class="ve-cap">
    <li>剪切时左图两列为 (c, 0) 与 (k, 1)，顶边平移不改变高，行列式为 c。第三个模式保留这幅图作比较。</li>
    <li>体积模式把底面两列改为 (c, 0) 与 (1, k)，棱柱高为 1。行列式为 ck，负值表示反向，等于零时退化。</li>
    <li>右图逐行显示符号、代数余子式和各项乘积。展开结果与行号无关，任意异行的元素与这一行的代数余子式对应相乘再求和为零。</li>
  </ol>
</figure>"""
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
  g.textContent='';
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
        script_js=_bilingual_script(
            js,
            lesson=params,
            labels=["Shear k", "Scale c", "Row i"],
            texts={
                "head title, .kit-head h1": "Signed area, volume, shear and cofactors",
                ".kit-sub": "Compare area under shear and orientation reversal with a 3 by 3 row expansion.",
                '#ldv-mode [data-val="volume"]': "Signed volume",
                '#ldv-mode [data-val="shear"]': "Shear",
                '#ldv-mode [data-val="cofactor"]': "Row expansion",
                "#ldv-reset": "Reset",
                "#ldv-k2": "Volume scale |det| = —",
                "#ldv-k3": "Orientation —",
                "#ldv-k4": "Row i —",
                "svg title": "Volume under shear and Laplace expansion",
                "desc": "The left panel shows a parallelogram or a unit-height prism in projection. The right highlights a cofactor expansion along row i.",
                "#ldv-det-lbl": "Signed area",
                "#ldv-scale": "Dashed unit square",
                'text[x="474"][y="62"]': "Row expansion",
                "#ldv-exp1": "Signs",
                "#ldv-exp2": "Determinant",
                "#ldv-exp3": "Cofactors",
                "#ldv-exp4": "Three products",
                "figcaption": "Two columns span the parallelogram on the left. The independent example on the right has a determinant giving the signed volume scale of a unit cube. The top line follows the selected mode.",
                "summary": "Key ideas",
                ".ve-cap > li": [
                    "Under shear, the left columns are (c, 0) and (k, 1). The top edge slides without changing the height, so the determinant stays c. Row expansion keeps this plot for comparison.",
                    "In volume mode the base columns are (c, 0) and (1, k), and the prism height is 1. Its determinant ck reverses orientation when negative and gives zero volume when zero.",
                    "Each row shows signs, cofactors and products. Every row gives the same determinant. Pairing the cofactors with the entries of a different row gives a sum of zero.",
                ],
            },
            aria={
                "#ldv-mode": "Select a geometry or expansion mode",
                "#ldv-k": "Adjust the shear or height parameter k",
                "#ldv-c": "Change the row scale c",
                "#ldv-row": "Select a row for Laplace expansion",
                "#ldv-reset": "Reset",
                "svg.ve-svg": "Signed area, shear and row expansion",
            },
        ),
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
  <span class="pill lk-kpi" id="lbm-k1">—</span>
  <span class="pill lk-kpi" id="lbm-k2">—</span>
  <span class="pill lk-kpi" id="lbm-k3">—</span>
  <span class="pill lk-kpi" id="lbm-k4">—</span>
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
        <text class="ts" id="lbm-foot" x="320" y="346" text-anchor="middle">乘回核验</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>推导步进按行依次标出右图四个位置。乘法模式中，右图为左图矩阵右乘分块阵后的积，右因子第一行是 X、Y，第二行是 Z、W。</figcaption>
  <ol class="ve-cap">
    <li>左阵每个块列的宽度须等于右阵对应块行的高度。相乘时保留因子次序。</li>
    <li>两种求逆模式都取可逆方阵 A、B，阶数可以不同。主对角块原位取逆，副对角块取逆再交换位置。比较乘回后的对角项。</li>
    <li>伴随模式用标量组成的二阶矩阵 A，右图为经典伴随阵 A*。恒等式 AA* = det(A) E 对奇异阵也成立。一般分块阵不能直接套标量换位公式。</li>
  </ol>
</figure>"""
    js = (
        "(function(){"
        + _JS_SEG_HELPER
        + "var ss=document.getElementById('lbm-step'),sv=document.getElementById('lbm-sv'),"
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
        script_js=_bilingual_script(
            js,
            lesson=params,
            labels=["Step"],
            texts={
                "head title, .kit-head h1": "Block multiplication, inverses and the adjugate",
                ".kit-sub": "Compare the swap in an anti-diagonal inverse with the adjugate identity AA* = det(A) E.",
                '#lbm-mode [data-val="mul"]': "Multiply",
                '#lbm-mode [data-val="diag_inv"]': "Diagonal",
                '#lbm-mode [data-val="anti_inv"]': "Anti-diagonal",
                '#lbm-mode [data-val="adj"]': "Adjugate",
                "#lbm-reset": "Reset",
                "svg title": "Two by two block layouts and inverse matrices",
                "desc": "Follow each block through a product, inversion or adjugate identity.",
                "#lbm-mid": "Swap the off-diagonal blocks",
                "#lbm-foot": "Multiply to check",
                "figcaption": "The steps highlight the four positions in the right panel in row order. In multiplication mode, the right panel shows the product of the left matrix with the matrix whose rows are X, Y and Z, W.",
                "summary": "Key ideas",
                ".ve-cap > li": [
                    "Each block-column width on the left must match the corresponding block-row height on the right. Preserve factor order.",
                    "For both inverses, A and B are invertible square matrices, possibly of different sizes. Invert diagonal blocks in place. Invert and swap anti-diagonal blocks. Check the diagonal of the product.",
                    "The adjugate example uses a 2 by 2 matrix A of scalars. The right panel shows the classical adjugate A*. Even singular matrices satisfy AA* = det(A) E. The scalar swapping formula does not extend to arbitrary blocks.",
                ],
            },
            aria={
                "#lbm-mode": "Choose a block operation or the adjugate",
                "#lbm-step": "Highlight the next block",
                "#lbm-reset": "Reset",
                "svg.ve-svg": "Block multiplication, inversion and adjugates",
            },
        ),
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
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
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
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>两种模式都向 α₁ = (19/11, 0) 张成的直线投影。正交化的第二列 α₂ = 1.5(cos θ, sin θ)。最小二乘模式取 A 仅含第一列，目标 b = (1.5 cos θ, bᵧ)，此时 θ 只控制横坐标。</figcaption>
  <ol class="ve-cap">
    <li>先求投影 p = kα₁，其中 k 是目标与 α₁ 的内积除以 α₁ 的模长平方。再相减取正交分量，最后检查单位化或法方程。</li>
    <li>正交化时，β₂ = α₂ − p。只有非零的正交向量才能归一，这里的角度范围排除了共线。虚线圆的半径为 1。</li>
    <li>最小二乘解为 k，残差 e = b − p 满足 Aᵀe = 0。当 bᵧ 为零时恰有精确解，这时不画残差方向。</li>
  </ol>
</figure>"""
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
        script_js=_bilingual_script(
            js,
            lesson=params,
            labels=["Angle θ", "Step 1→3", "Target bᵧ"],
            texts={
                "head title, .kit-head h1": "Gram–Schmidt and least squares",
                ".kit-sub": "Subtract a projection, then compare orthogonal vectors with a least-squares residual.",
                '#lgs-mode [data-val="gs"]': "Gram–Schmidt",
                '#lgs-mode [data-val="lstsq"]': "Least squares",
                "#lgs-reset": "Reset",
                "svg title": "Orthogonalization and the residual e ⊥ Col(A)",
                "desc": "Remove the parallel component or project the target onto the column space.",
                "#lgs-lb2": "Normal part",
                "#lgs-lproj": "Projection",
                "#lgs-tag": "Orthogonal projection",
                "figcaption": "Both modes project onto the line spanned by α₁ = (19/11, 0). For Gram–Schmidt take α₂ = 1.5(cos θ, sin θ). For least squares, A has only the first column and b = (1.5 cos θ, bᵧ). Here θ controls only the horizontal coordinate.",
                "summary": "Key ideas",
                ".ve-cap > li": [
                    "Compute p = kα₁ by dividing the inner product of the target and α₁ by the squared norm of α₁. Subtract p, then normalize or check the normal equations.",
                    "For Gram–Schmidt, β₂ = α₂ − p. Normalize only nonzero vectors. The angle range excludes collinearity. The dashed circle has radius 1.",
                    "The least-squares solution k gives e = b − p with Aᵀe = 0. There is an exact solution when bᵧ is zero, and the zero residual then has no direction.",
                ],
            },
            aria={
                "#lgs-mode": "Choose orthogonalization or least squares",
                "#lgs-theta": "Change the angle parameter",
                "#lgs-step": "Inspect projection, subtraction and normalization",
                "#lgs-by": "Adjust the height of the target vector",
                "#lgs-reset": "Reset",
                "svg.ve-svg": "Gram–Schmidt and orthogonal projection",
            },
        ),
    )
