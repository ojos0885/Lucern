"""3 flagship University Probability & Statistics Kit v2 labs (Batch G2, replacing X3b).

Pure headless module: imports stdlib, local probability helpers and ``..shell`` craft helpers.
Zero imports from ``fastapi``, ``deeptutor.api``, ``electron``, ``deeptutor.agents``,
``deeptutor.config``, ``jsonschema``, ``sympy``, ``html_templates``, or ``registry``.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from ..shell import (
    _defs_4layer_extra,
    _safe_float,
    _safe_int,
    _safe_str,
    _seg_group,
    _slider,
)
from .u_prob import _DISTRIBUTION_JS, _bilingual_script, _lab


def _stats_lab(script: str) -> str:
    """Keep statistical calculations separate from chart scaling."""
    return _lab(
        _DISTRIBUTION_JS
        + r"""
// Inactive modes are drawn lazily. Restore their original, translated
// layers as well, so a reset cannot retain a previous sample or path.
function bindViews(reset,draw,ids){
  const layers=ids.map(id=>el(id).cloneNode(true));
  bind(reset,draw,null,()=>{
    for (const layer of layers) el(layer.id).replaceWith(layer.cloneNode(true));
  });
}
function add(id,type,attrs){
  const g=el(id),node=document.createElementNS(g.namespaceURI,type);
  for (const key in attrs) node.setAttribute(key,String(attrs[key]));
  g.appendChild(node);
  return node;
}
function clear(id){
  const g=el(id);
  while (g.firstChild) g.removeChild(g.firstChild);
}
function show(id,on){ el(id).style.display=on?'inline':'none'; }
function bar(id,y,h){ set(id,{y:y-h,height:h}); }
function segment(id,x1,y1,x2,y2){ set(id,{x1,y1,x2,y2}); }
const sum=a=>a.reduce((x,y)=>x+y,0);
const mean=a=>sum(a)/a.length;
const seq=(n,f)=>Array.from({length:n},(_,i)=>f(i));
function plot(n,a,b,x,y){
  return seq(n+1,i=>{
    const u=a+(b-a)*i/n;
    return (i?'L':'M')+fmt(x(u),4)+' '+fmt(y(u),4);
  }).join('');
}
"""
        + script
    )


U_PROB_G2_TEMPLATE_IDS: tuple[str, ...] = (
    "prob_expectation_variance_balance_v1",
    "prob_mle_mom_estimator_v1",
    "prob_anova_regression_ols_v1",
)


# ── 1. prob_expectation_variance_balance_v1 (u_prob.u05) ─────────────────────
def _build_prob_expectation_variance_balance(
    doc_fn: Callable[..., str],
    params: dict[str, Any],
) -> str:
    mode = _safe_str(params.get("mode"), "discrete_balance")
    if mode not in ("discrete_balance", "variance_inertia", "chebyshev", "covariance", "moments"):
        mode = "discrete_balance"
    preset = _safe_str(params.get("preset"), "symmetric")
    if preset not in (
        "symmetric",
        "skew_right",
        "cauchy_diverge",
        "quadratic_uncorr",
        "portfolio_hedge",
    ):
        preset = "symmetric"
    mu_v = _safe_float(params.get("mu"), 0.0, -3.0, 3.0)
    sg_v = _safe_float(params.get("sigma"), 1.0, 0.4, 2.5)
    ks_v = _safe_float(params.get("k_sigma"), 2.0, 1.0, 3.5)
    rh_v = _safe_float(params.get("rho"), 0.60, -0.95, 0.95)
    sk_v = _safe_float(params.get("skew"), 0.0, -1.0, 1.0)

    mu_i = int(round(mu_v * 10))
    sg_i = int(round(sg_v * 10))
    ks_i = int(round(ks_v * 10))
    rh_i = int(round(rh_v * 20))
    sk_i = int(round(sk_v * 10))

    seg_mode = _seg_group(
        "pev-mode",
        "选择期望方差与数字特征模式",
        [
            ("discrete_balance", "重心力矩平衡"),
            ("variance_inertia", "方差惯量与柯西"),
            ("chebyshev", "切比雪夫尾界"),
            ("covariance", "协方差与相关"),
            ("moments", "原点矩与中心矩"),
        ],
        mode,
    )
    seg_preset = _seg_group(
        "pev-preset",
        "选择典型分布或反例预设",
        [
            ("symmetric", "对称起点"),
            ("skew_right", "右偏"),
            ("cauchy_diverge", "柯西发散"),
            ("quadratic_uncorr", "ρ=0二次"),
            ("portfolio_hedge", "负相关对冲"),
        ],
        preset,
    )
    body = f"""<section class="ctrl-bar">
  {seg_mode}
  {seg_preset}
  {_slider("pev-mu", "中心 <i>&mu;</i>", "pev-muv", f"{mu_v:.1f}", -30, 30, mu_i, "调整分布中心参数 mu")}
  {_slider("pev-sigma", "尺度 <i>&sigma;</i>", "pev-sgv", f"{sg_v:.1f}", 4, 25, sg_i, "调整离散尺度 sigma")}
  {_slider("pev-k", "倍数 <i>k</i>", "pev-kv", f"{ks_v:.1f}", 10, 35, ks_i, "调整切比雪夫倍数 k")}
  {_slider("pev-rho", "相关 <i>&rho;</i>", "pev-rhv", f"{rh_v:.2f}", -19, 19, rh_i, "调整相关系数 rho")}
  {_slider("pev-skew", "形状", "pev-skv", f"{sk_v:.1f}", -10, 10, sk_i, "调整质量偏斜度 skew")}
  <button type="button" id="pev-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <span class="lk-kpi" id="pev-k1">E(X)</span>
  <span class="lk-kpi" id="pev-k2">Var(X)</span>
  <span class="lk-kpi" id="pev-k3">P</span>
  <span class="lk-kpi" id="pev-k4">Cov</span>
  <span class="lk-kpi" id="pev-difference" style="max-width:100%;overflow-wrap:anywhere"></span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="期望重心平衡、方差惯量、切比雪夫上界与协方差矩结构交互仪">
      <title>数学期望重心、方差惯量与协方差数字特征实验室</title>
      <desc>交互演示期望力矩平衡、Var=E(X²)-[E(X)]²、柯西期望不收敛、切比雪夫不等式、零相关非独立与高阶矩</desc>
      {_defs_4layer_extra("pev", 640, 400, "")}
      <g>
        <g id="pev-g-bal" data-s="1">
          <path id="pev-kband" d="" fill="url(#pev-wash-i)" stroke="var(--info)" stroke-dasharray="4 3"/>
          <line x1="40" y1="264" x2="420" y2="264" stroke="var(--border-bright)" stroke-width="1.6" marker-end="url(#pev-ah-t)"/>
          <g id="pev-masses"></g>
          <line id="pev-beam" x1="60" y1="274" x2="400" y2="274" stroke="var(--text)" stroke-width="3" stroke-linecap="round"/>
          <polygon id="pev-fulc" points="230,275 218,298 242,298" fill="var(--accent)" stroke="var(--surface)" stroke-width="1.5"/>

          <rect id="pev-bar-ex2" x="458" y="130" width="32" height="0" rx="3" fill="url(#pev-wash-i)" stroke="var(--info)" stroke-width="1.5"/>
          <rect id="pev-bar-exsq" x="502" y="210" width="32" height="0" rx="3" fill="url(#pev-wash-o)" stroke="var(--ok)" stroke-width="1.5"/>
          <rect id="pev-bar-var" x="546" y="170" width="32" height="0" rx="3" fill="url(#pev-wash-a)" stroke="var(--accent)" stroke-width="1.5"/>
          <line x1="448" y1="250" x2="592" y2="250" stroke="var(--border-bright)" stroke-width="1.2"/>

        </g>
        <g id="pev-g-cheb" style="display:none" data-s="2">
          <line x1="40" y1="290" x2="418" y2="290" stroke="var(--border-bright)" stroke-width="1.6" marker-end="url(#pev-ah-t)"/>
          <g id="pev-cheb-masses"></g>
          <path id="pev-cheb-tl" d="" fill="url(#pev-wash-r)" stroke="none"/>
          <path id="pev-cheb-tr" d="" fill="url(#pev-wash-r)" stroke="none"/>
          <path id="pev-cheb-curve" d="" fill="none" stroke="var(--info)" stroke-width="2.5"/>
          <line id="pev-cheb-mu" x1="229" y1="68" x2="229" y2="290" stroke="var(--ok)" stroke-dasharray="4 3" stroke-width="1.8"/>
          <line id="pev-cheb-kl" x1="120" y1="78" x2="120" y2="290" stroke="var(--risk)" stroke-dasharray="5 3" stroke-width="1.8"/>
          <line id="pev-cheb-kr" x1="338" y1="78" x2="338" y2="290" stroke="var(--risk)" stroke-dasharray="5 3" stroke-width="1.8"/>

          <rect id="pev-cb-act" x="462" y="230" width="38" height="0" rx="3" fill="url(#pev-wash-o)" stroke="var(--ok)" stroke-width="1.5"/>
          <rect id="pev-cb-bnd" x="526" y="130" width="38" height="0" rx="3" fill="url(#pev-wash-r)" stroke="var(--risk)" stroke-width="1.5"/>
          <line x1="448" y1="270" x2="592" y2="270" stroke="var(--border-bright)" stroke-width="1.2"/>
        </g>
        <g id="pev-g-cov" style="display:none" data-s="2">
          <rect x="44" y="48" width="356" height="252" rx="6" fill="var(--surface)" stroke="var(--border-bright)" stroke-width="1.2"/>
          <line x1="56" y1="174" x2="388" y2="174" stroke="var(--border)" stroke-width="1.2"/>
          <line x1="222" y1="58" x2="222" y2="290" stroke="var(--border)" stroke-width="1.2"/>
          <g id="pev-pts"></g>
          <line id="pev-reg" x1="80" y1="240" x2="364" y2="108" stroke="var(--accent)" stroke-width="2.4"/>

          <rect id="pev-cv-ind" x="454" y="140" width="44" height="0" rx="3" fill="url(#pev-wash-i)" stroke="var(--info)" stroke-width="1.5"/>
          <rect id="pev-cv-sum" x="524" y="100" width="44" height="0" rx="3" fill="url(#pev-wash-a)" stroke="var(--accent)" stroke-width="1.5"/>
          <line x1="436" y1="260" x2="590" y2="260" stroke="var(--border-bright)" stroke-width="1.2"/>
        </g>
        <g id="pev-g-mom" style="display:none" data-s="3">
          <line x1="56" y1="181" x2="410" y2="181" stroke="var(--border-bright)" stroke-width="1.5"/>
          <g id="pev-mom-bars"></g>

          <path d="M460 198 A56 56 0 0 1 572 198" fill="none" stroke="var(--border-bright)" stroke-width="5" stroke-linecap="round"/>
          <line id="pev-skew-needle" x1="516" y1="198" x2="516" y2="146" stroke="var(--accent)" stroke-width="2.6" stroke-linecap="round"/>
          <circle cx="516" cy="198" r="5" fill="var(--accent)"/>
        </g>
        <g id="pev-cauchy" style="display:none">
          <line x1="45" y1="290" x2="415" y2="290" stroke="var(--border-bright)"/>
          <path id="pev-cauchy-p" d="" fill="url(#pev-wash-r)" stroke="var(--risk)" stroke-width="2"/>
          <line x1="230" y1="63" x2="230" y2="290" stroke="var(--ok)" stroke-dasharray="4 3"/>
        </g>
      </g>
      <text class="th lk-halo" id="pev-title" x="320" y="34" text-anchor="middle">离散重心平衡与力矩零和</text>
      <text class="ts lk-halo" id="pev-r1" x="519" y="72" text-anchor="middle">二阶矩分解</text>
      <text id="pev-legend" class="ts" x="519" y="292" text-anchor="middle"></text>
      <text class="ts lk-halo" id="pev-r2" x="519" y="100" text-anchor="middle">E(X²) − μ²</text>
      <text class="ts lk-halo" id="pev-foot" x="230" y="330" text-anchor="middle">支点 μ=0.00 | Σ(x-μ)p=0</text>
      <text class="ts lk-halo" id="pev-tag" x="320" y="376" text-anchor="middle">Var(X+Y)=Var(X)+Var(Y)+2Cov</text>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>有限模型先将五个支点标准化，再按位置 μ 与尺度 σ 平移伸缩。支点上的柱高是概率，底色为均值左右 k 倍标准差的范围。柯西预设单独展示矩不存在的原因。</figcaption>
  <ol class="ve-cap">
    <li>形状参数调整五点的权重。重心满足加权离差和为零，方差为加权平方离差和。方差变换以 a = 1 + ρ/2 为例。矩图各阶共用同一纵轴，指针显示偏度的方向。</li>
    <li>切比雪夫模式中，初始对称且形状为零时用正态模型。其他有限模型按五点质量求和，计入边界。柯西分布的位置和尺度不能解释成均值和标准差。</li>
    <li>相关图画标准化坐标，两变量标准差相同。以独立副本补足第二个变量的方差，圆面积表示概率。二次模式令第二坐标为第一坐标平方再标准化，平方非常量，对称性给出零协方差。</li>
  </ol>
</figure>"""
    js = _stats_lab(
        r"""
function draw(){
  const mode=selected['pev-mode'],p=selected['pev-preset'];
  const mu=number('pev-mu')/10,s=number('pev-sigma')/10,k=number('pev-k')/10;
  const raw=number('pev-rho')/20,sk=number('pev-skew')/10;
  const quadratic=p==='quadratic_uncorr',cauchy=p==='cauchy_diverge';
  const r=quadratic?0:p==='portfolio_hedge'?-Math.max(.05,Math.abs(raw)):raw;
  const shape=quadratic?0:p==='skew_right'?.55+.4*sk:sk;
  const axis=mode==='discrete_balance'||mode==='variance_inertia';
  const cheb=mode==='chebyshev',cov=mode==='covariance';
  const gaussian=cheb&&p==='symmetric'&&sk===0;
  for (const [id,v] of [['pev-g-bal',axis],['pev-g-cheb',cheb],['pev-g-cov',cov],['pev-g-mom',mode==='moments']]){
    show(id,v&&!cauchy);
  }
  show('pev-cauchy',cauchy);
  for (const id of ['pev-masses','pev-mom-bars','pev-pts']) clear(id);
  text('pev-muv',fmt(mu,1));
  text('pev-sgv',fmt(s,1));
  text('pev-kv',cauchy?'—':fmt(k,1));
  text('pev-rhv',cauchy?'—':fmt(r));
  text('pev-skv',cauchy?'—':fmt(shape,2));
  el('pev-k').disabled=cauchy;
  el('pev-rho').disabled=cauchy||quadratic;
  el('pev-skew').disabled=cauchy||quadratic;
  text('pev-legend',cauchy?'':axis?'E(X²)    μ²    Var':cov?'ΣVar    Var(X+Y)':cheb?'P         1/k²':'');
  if (cauchy){
    const pdf=plot(280,-6,6,z=>230+30*z,z=>290-200/(1+z*z));
    set('pev-cauchy-p',{d:'M50 290'+pdf.replace('M','L')+'L410 290Z'});
    text('pev-title',(inEnglish?'The Cauchy law and finite moments':'柯西分布与矩的存在性'));
    text('pev-r1',(inEnglish?'Location ':'位置 ')+fmt(mu,1));
    text('pev-r2',(inEnglish?'Scale ':'尺度 ')+fmt(s,1));
    text('pev-foot','x ∈ ['+fmt(mu-6*s)+', '+fmt(mu+6*s)+']');
    text('pev-tag','E(|X|) = ∞   E(X²) = ∞');
    text('pev-k1',(inEnglish?'No mean':'E(X) 不存在'));
    text('pev-k2',(inEnglish?'No variance':'方差不存在'));
    text('pev-k3',(inEnglish?'Variance bound inapplicable':'切比雪夫方差界不适用'));
    text('pev-difference',inEnglish?'No finite second moment':'二阶矩不有限');
    text('pev-k4',(inEnglish?'No correlation coefficient':'相关系数无定义'));
    return;
  }
  const w=[.1,.2,.4,.2,.1].map((v,i)=>v*(1-.4*shape*(i-2)));
  const avg=f=>sum(w.map((p,i)=>p*f(i)));
  const center=avg(i=>i),scale=Math.sqrt(avg(i=>(i-center)**2));
  const z=seq(5,i=>(i-center)/scale);
  const x=z.map(u=>mu+s*u),v=s*s;
  const bound=1/(k*k);
  const tail=gaussian?2*Phi(-k):avg(i=>Number(Math.abs(z[i])+1e-12>=k));
  const varSum=2*v*(1+r);
  text('pev-k1','E(X) = '+fmt(mu));
  text('pev-k2','Var(X) = '+fmt(v));
  text('pev-k3','P(|X−μ|≥kσ) ≈ '+fmt(tail,5)+' ≤ '+fmt(bound,5));
  text('pev-k4','Cov = '+fmt(r*v,4)+'   Var(X+Y) = '+fmt(varSum,4));
  text('pev-difference','Var(X−Y) = '+fmt(2*v*(1-r),4));
  text('pev-tag','ρ = '+fmt(r)+'    Var(X+Y) = 2σ²(1+ρ)');
  clear('pev-cheb-masses');
  const addMass=(i,x0,y0,h,tail)=>{
    add(cheb?'pev-cheb-masses':'pev-masses','rect',{x:x0-8,y:y0-h,width:16,height:h,
        'data-x':x[i],'data-p':w[i],fill:tail?'var(--risk)':'var(--info)'});
  };
  if (axis){
    const px=t=>225+42*t,l=px(-k),h=px(k);
    set('pev-kband',{d:'M'+l+' 63H'+h+'V264H'+l+'Z'});
    z.forEach((t,i)=>{
      addMass(i,px(t),264,w[i]*375,Math.abs(t)+1e-12>=k);
      const label=add('pev-masses','text',{x:px(t),y:256-w[i]*375,'text-anchor':'middle',class:'ts'});
      label.textContent=fmt(x[i]);
    });
    set('pev-fulc',{points:'225,275 213,298 237,298'});
    const second=v+mu*mu;
    bar('pev-bar-ex2',250,125);
    bar('pev-bar-exsq',250,125*mu*mu/second);
    bar('pev-bar-var',250,125*v/second);
    text('pev-title',mode==='discrete_balance'?(inEnglish?'Probability masses and balance':'概率质量与重心'):(inEnglish?'Second moment and rescaling':'二阶矩与方差变换'));
    text('pev-r1','E(X²) = '+fmt(second));
    text('pev-r2','Var(X) = '+fmt(v));
    text('pev-foot',(inEnglish?'Pivot μ=':'支点 μ=')+fmt(mu)+'    Σ(x−μ)p = 0');
    if (mode==='variance_inertia'){
      const a=1+.5*r;
      text('pev-tag','a = '+fmt(a,3)+'    Var(aX+b) = a²σ² = '+fmt(a*a*v,4));
    }
  }else if (cheb){
    const px=t=>229+47*t,py=t=>290-185*Math.exp(-t*t/2);
    for (const [id,value] of [['mu',0],['kl',-k],['kr',k]]){
      segment('pev-cheb-'+id,px(value),68,px(value),290);
    }
    for (const id of ['curve','tl','tr']) show('pev-cheb-'+id,gaussian);
    if (gaussian){
      const shade=(l,h)=>'M'+px(l)+' 290'+plot(120,l,h,px,py).replace('M','L')+'L'+px(h)+' 290Z';
      set('pev-cheb-curve',{d:plot(200,-3.8,3.8,px,py)});
      set('pev-cheb-tl',{d:shade(-3.8,-k)});
      set('pev-cheb-tr',{d:shade(k,3.8)});
    }else{
      z.forEach((t,i)=>addMass(i,px(t),290,460*w[i],Math.abs(t)+1e-12>=k));
    }
    bar('pev-cb-act',270,150*tail);
    bar('pev-cb-bnd',270,150*bound);
    text('pev-title',gaussian?(inEnglish?'Normal tails and the Chebyshev bound':'正态尾概率与切比雪夫上界'):(inEnglish?'Five-point tails and the Chebyshev bound':'五点分布的尾概率与切比雪夫上界'));
    text('pev-r1','P ≈ '+fmt(tail,5));
    text('pev-r2','1/k² ≈ '+fmt(bound,5));
    text('pev-foot','|X−'+(mu<0?'('+fmt(mu)+')':fmt(mu))+'| ≥ '+fmt(k*s));
    if (gaussian) text('pev-tag',(inEnglish?'Window μ ± 3.8σ. Probabilities include both full tails.':'显示 μ ± 3.8σ，尾概率计至无穷远'));
  }else if (cov){
    const denom=Math.sqrt(avg(i=>(z[i]*z[i]-1)**2));
    const joint=[];
    for (let i=0;i<5;i++){
      if (quadratic) joint.push([z[i],(z[i]**2-1)/denom,w[i]]);
      else z.forEach((t,j)=>joint.push([z[i],r*z[i]+Math.sqrt(1-r*r)*t,w[i]*w[j]]));
    }
    const span=Math.max(...joint.flatMap(([u,v])=>[Math.abs(u),Math.abs(v)]));
    const sc=94/span;
    for (const [u,v,p] of joint){
      add('pev-pts','circle',{cx:222+sc*u,cy:174-sc*v,r:16*Math.sqrt(p),
                             'data-p':p,fill:'var(--info)'});
    }
    segment('pev-reg',128,174+94*r,316,174-94*r);
    bar('pev-cv-ind',260,72);
    bar('pev-cv-sum',260,72*(1+r));
    text('pev-title',quadratic?(inEnglish?'Quadratic dependence at zero correlation':'对称五点模型与平方相依'):(inEnglish?'Standardized points and covariance':'标准化坐标与协方差'));
    text('pev-r1','Cov = '+fmt(r*v,4));
    text('pev-r2','Var(X+Y) = '+fmt(varSum,4));
    text('pev-foot','ρ = '+fmt(r)+'    1 unit ≈ '+fmt(sc,1)+' px');
    text('pev-tag',quadratic?'V = (U²−1)/sd(U²)':'V = ρU + √(1−ρ²)W');
  }else{
    const moments=seq(4,j=>[avg(i=>x[i]**(j+1)),avg(i=>(s*z[i])**(j+1))]);
    const max=Math.max(...moments.flat().map(Math.abs));
    moments.forEach(([a,b],i)=>{
      const l=74+82*i;
      [a,b].forEach((value,j)=>{
        const h=value*104/max;
        add('pev-mom-bars','rect',{x:l+28*j,y:181-Math.max(0,h),width:24,height:Math.abs(h),
             fill:j?'var(--accent)':'var(--info)'});
      });
      const label=add('pev-mom-bars','text',{x:l+26,y:308,'text-anchor':'middle',class:'ts'});
      label.textContent='k = '+(i+1);
    });
    const skew=avg(i=>z[i]**3),kurt=avg(i=>z[i]**4),ang=Math.atan(skew);
    segment('pev-skew-needle',516,198,516+50*Math.sin(ang),198-50*Math.cos(ang));
    text('pev-title',(inEnglish?'First four raw and central moments':'一至四阶原点矩与中心矩'));
    text('pev-r1','γ₁ = '+fmt(skew,4));
    text('pev-r2','κ = '+fmt(kurt,4));
    text('pev-foot',(inEnglish?'Blue for raw, orange for central':'蓝色为原点矩，橙色为中心矩'));
    text('pev-tag','max |M| = '+fmt(max,5));
  }
}
bindViews('pev-reset',draw,['pev-g-bal', 'pev-g-cheb', 'pev-g-cov', 'pev-g-mom', 'pev-cauchy']);
"""
    )
    return doc_fn(
        register="instrument",
        title="期望重心、方差惯量与协方差数字特征实验室",
        subtitle="联动力矩平衡、Var=E(X²)-[E(X)]²、柯西发散、切比雪夫上界与 ρ=0 二次相依",
        body_html=body,
        script_js=_bilingual_script(
            js,
            lesson=params,
            labels=["Location μ", "Scale σ", "Multiple k", "Correlation ρ", "Shape"],
            texts={
                "head title, .kit-head h1": "Expectation, variance and covariance",
                ".kit-sub": "Explore balance, variance decomposition, the Cauchy law, tail bounds and quadratic dependence at zero correlation",
                '#pev-mode [data-val="discrete_balance"]': "Balance",
                '#pev-mode [data-val="variance_inertia"]': "Variance",
                '#pev-mode [data-val="chebyshev"]': "Tail bound",
                '#pev-mode [data-val="covariance"]': "Covariance",
                '#pev-mode [data-val="moments"]': "Moments",
                '#pev-preset [data-val="symmetric"]': "Symmetric start",
                '#pev-preset [data-val="skew_right"]': "Right skew",
                '#pev-preset [data-val="cauchy_diverge"]': "Cauchy",
                '#pev-preset [data-val="quadratic_uncorr"]': "Quadratic",
                '#pev-preset [data-val="portfolio_hedge"]': "Hedge",
                "#pev-reset": "Reset",
                "svg title": "Moments and covariance",
                "desc": "Explore the balance point, E(X²) minus the squared mean, the absence of a Cauchy mean, tail bounds, higher moments and dependence without correlation",
                "#pev-title": "Balance and zero net moment",
                "#pev-r1": "Second moment",
                "#pev-foot": "Pivot μ=0.00 | Σ(x-μ)p=0",
                "figcaption": "The finite model standardizes five points before shifting by μ and scaling by σ. Heights give probabilities. The band extends k standard deviations on either side. The Cauchy preset shows why finite moments matter.",
                "summary": "How to read this",
                ".ve-cap > li": [
                    "Shape controls the five weights. Weighted deviations from the mean sum to zero. Their weighted squares sum to the variance. For scaling we set a = 1 + ρ/2. The moment bars share a scale. The needle shows the direction of skew.",
                    "For the symmetric preset with shape zero, the tail view uses a normal law. Other finite models sum the five masses, including the boundary. For a Cauchy law, location and scale cannot be interpreted as mean and standard deviation.",
                    "The scatterplot uses standardized coordinates. The variables have equal standard deviations. W is an independent copy of U. Area gives probability. In quadratic mode, V is the standardized square of U. The square varies, yet symmetry makes covariance zero.",
                ],
            },
            aria={
                "#pev-mode": "Choose a moment or relationship",
                "#pev-preset": "Choose a model or counterexample",
                "#pev-mu": "Set the location",
                "#pev-sigma": "Set the scale",
                "#pev-k": "Set the Chebyshev multiplier",
                "#pev-rho": "Set correlation",
                "#pev-skew": "Adjust the weights",
                "#pev-reset": "Reset",
                "svg.ve-svg": "Mean, variance, tail bounds and covariance",
            },
        ),
    )


# ── 2. prob_mle_mom_estimator_v1 (u_prob.u08) ────────────────────────────────
def _build_prob_mle_mom_estimator(
    doc_fn: Callable[..., str],
    params: dict[str, Any],
) -> str:
    mode = _safe_str(params.get("mode"), "mle_curve")
    if mode not in ("mle_curve", "mom_vs_mle", "criteria_target", "consistency"):
        mode = "mle_curve"
    dist = _safe_str(params.get("dist"), "normal")
    if dist not in ("bernoulli", "poisson", "normal", "exponential", "uniform"):
        dist = "normal"
    ttrue_v = _safe_float(params.get("theta_true"), 2.0, 0.2, 5.0)
    ttry_v = _safe_float(params.get("theta_try"), 1.5, 0.2, 5.0)
    n_v = _safe_int(params.get("n_sample"), 20, 5, 100)
    bias = _safe_str(params.get("bias"), "unbiased")
    if bias not in ("unbiased", "biased"):
        bias = "unbiased"

    tt_i = int(round(ttrue_v * 10))
    tr_i = int(round(ttry_v * 10))

    seg_mode = _seg_group(
        "pmm-mode",
        "选择点估计与评价准则模式",
        [
            ("mle_curve", "似然曲线 ℓ(θ)"),
            ("mom_vs_mle", "MoM vs MLE"),
            ("criteria_target", "无偏/有效靶图"),
            ("consistency", "相合性与 n-1"),
        ],
        mode,
    )
    seg_dist = _seg_group(
        "pmm-dist",
        "选择总体分布模型",
        [
            ("bernoulli", "伯努利"),
            ("poisson", "泊松"),
            ("normal", "正态"),
            ("exponential", "指数"),
            ("uniform", "均匀 U[0,θ]"),
        ],
        dist,
    )
    seg_bias = _seg_group(
        "pmm-bias",
        "选择纠偏与方差分母口径",
        [("unbiased", "校正"), ("biased", "原始")],
        bias,
    )
    body = f"""<section class="ctrl-bar">
  {seg_mode}
  {seg_dist}
  {_slider("pmm-ttrue", "真值 <i>&theta;</i>", "pmm-ttv", f"{ttrue_v:.1f}", 2, 50, tt_i, "调整总体真参数 theta_true")}
  {_slider("pmm-ttry", "试探 <i>&theta;</i><sub>try</sub>", "pmm-tryv", f"{ttry_v:.1f}", 2, 50, tr_i, "调整试探参数 theta_try")}
  {_slider("pmm-n", "样本量 <i>n</i>", "pmm-nv", str(n_v), 5, 100, n_v, "调整样本容量 n")}
  {seg_bias}
  <button type="button" id="pmm-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <span class="lk-kpi" id="pmm-k1">MLE</span>
  <span class="lk-kpi" id="pmm-k2">MoM</span>
  <span class="lk-kpi" id="pmm-k3">ℓ′</span>
  <span class="lk-kpi" id="pmm-k4">S²</span>
  <span class="lk-kpi" id="pmm-sample" style="max-width:100%;overflow-wrap:anywhere"></span>
  <span class="lk-kpi" id="pmm-compare" style="max-width:100%;overflow-wrap:anywhere"></span>
  <span class="lk-kpi" id="pmm-rates">A, B</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="极大似然、矩估计边界对比、MSE靶图与相合性交互仪">
      <title>极大似然估计、矩估计与点估计评价准则实验室</title>
      <desc>展示对数似然切线斜率、均匀分布边界极大值 max(Xi) 与 2X̄ 冲突、MSE=Var+Bias² 及 n-1 贝塞尔校正</desc>
      {_defs_4layer_extra("pmm", 640, 400, "")}
      <g>
        <g id="pmm-g-mle" data-s="1">
          <line x1="56" y1="296" x2="584" y2="296" stroke="var(--border-bright)" stroke-width="1.6" marker-end="url(#pmm-ah-t)"/>
          <line x1="66" y1="312" x2="66" y2="82" stroke="var(--border-bright)" stroke-width="1.6" marker-end="url(#pmm-ah-t)"/>
          <rect id="pmm-forbid" x="66" y="92" width="0" height="204" fill="url(#pmm-wash-r)" style="display:none"/>
          <path id="pmm-ll-curve" d="" fill="none" stroke="var(--info)" stroke-width="2.6" stroke-linecap="round"/>
          <line id="pmm-tan" x1="160" y1="160" x2="320" y2="120" stroke="var(--warn)" stroke-width="2.2" stroke-dasharray="5 3"/>
          <line id="pmm-line-true" x1="260" y1="62" x2="260" y2="296" stroke="var(--ok)" stroke-dasharray="4 3" stroke-width="1.6"/>
          <line id="pmm-line-mle" x1="280" y1="62" x2="280" y2="296" stroke="var(--accent)" stroke-width="2"/>
          <circle id="pmm-dot-mle" cx="280" cy="100" r="5" fill="var(--accent)" stroke="var(--surface)" stroke-width="1.8"/>
          <circle id="pmm-dot-try" cx="220" cy="145" r="5" fill="var(--warn)" stroke="var(--surface)" stroke-width="1.8"/>
        </g>
        <g id="pmm-g-cmp" style="display:none" data-s="2">
          <line x1="56" y1="186" x2="584" y2="186" stroke="var(--border-bright)" stroke-width="1.6" marker-end="url(#pmm-ah-t)"/>
          <g id="pmm-dots-samp"></g>
          <line id="pmm-pin-true" x1="240" y1="70" x2="240" y2="186" stroke="var(--ok)" stroke-dasharray="4 3" stroke-width="2"/>
          <line id="pmm-pin-mom" x1="220" y1="78" x2="220" y2="186" stroke="var(--info)" stroke-width="2.4"/>
          <line id="pmm-pin-mle" x1="265" y1="78" x2="265" y2="186" stroke="var(--accent)" stroke-width="2.4"/>
          <line id="pmm-pin-deb" x1="278" y1="90" x2="278" y2="186" stroke="var(--warn)" stroke-dasharray="3 2" stroke-width="2"/>
          <line id="pmm-bar-mom" x1="66" y1="240" x2="270" y2="240" stroke="var(--info)" stroke-width="12"/>
          <line id="pmm-bar-mle" x1="66" y1="272" x2="280" y2="272" stroke="var(--accent)" stroke-width="12"/>
          <line id="pmm-zero" x1="66" x2="66" y1="216" y2="296" stroke="var(--text)" stroke-width="1.2"/>
        </g>
        <g id="pmm-g-crit" style="display:none" data-s="2">
          <circle cx="190" cy="186" r="108" fill="none" stroke="var(--border-bright)" stroke-width="1.2"/>
          <circle cx="190" cy="186" r="72" fill="none" stroke="var(--border-bright)" stroke-width="1.2"/>
          <circle cx="190" cy="186" r="36" fill="url(#pmm-wash-o)" stroke="var(--ok)" stroke-width="1.4"/>
          <circle cx="190" cy="186" r="4.5" fill="var(--ok)"/>
          <g id="pmm-target-pts"></g>

          <g id="pmm-mse-bars"></g>
        </g>
        <g id="pmm-g-cons" style="display:none" data-s="3">
          <line x1="66" y1="292" x2="584" y2="292" stroke="var(--border-bright)" stroke-width="1.6" marker-end="url(#pmm-ah-t)"/>
          <line x1="66" y1="306" x2="66" y2="76" stroke="var(--border-bright)" stroke-width="1.6" marker-end="url(#pmm-ah-t)"/>
          <line id="pmm-cons-true" x1="66" y1="140" x2="580" y2="140" stroke="var(--ok)" stroke-dasharray="5 3" stroke-width="1.8"/>
          <path id="pmm-cons-mle" d="" fill="none" stroke="var(--accent)" stroke-width="2.4"/>
          <path id="pmm-cons-mom" d="" fill="none" stroke="var(--info)" stroke-dasharray="5 3" stroke-width="2"/>
          <path id="pmm-cons-x1" d="" fill="none" stroke="var(--risk)" stroke-opacity="0.7" stroke-width="1.5"/>
          <line id="pmm-cons-cur" x1="200" y1="62" x2="200" y2="292" stroke="var(--warn)" stroke-dasharray="3 3" stroke-width="1.6"/>
        </g>
      </g>
      <text class="th lk-halo" id="pmm-title" x="320" y="34" text-anchor="middle">对数似然函数 ℓ(θ) 与试探切线</text>
      <text class="ts" id="pmm-sub" x="320" y="61" text-anchor="middle">MLE, MoM</text>
      <text class="ts" id="pmm-btag" x="320" y="325" text-anchor="middle">A, B</text>
      <text class="ts" id="pmm-foot" x="320" y="353" text-anchor="middle">真值与试探值</text>
      <text class="ts" id="pmm-tag" x="320" y="380" text-anchor="middle">观测与估计</text>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>在同一组观测上比较联合概率或联合密度。正态模型的参数是均值，已知标准差为 0.85。指数参数是速率，泊松参数允许为零。伯努利滑块以内部刻度除以 55 得到成功概率。</figcaption>
  <ol class="ve-cap">
    <li>均匀模型密度在端点也取 1/θ。低于样本最大值的试探参数使似然为零，最大值本身是边界解。矩估计 2X̄ 可能落在不可行区。斜率只对可导点给出。</li>
    <li>校正选项调整均匀上界和指数速率的估计，保留原始极大似然读数。其余模型的样本均值已无偏，选项切换样本方差的分母。靶图用两次独立模拟的估计误差作坐标，右侧显示理论方差加偏差平方。</li>
    <li>相合性图对同一序列逐步增加样本量，红线只用固定数目的观测。均匀模型红线为两倍首项，指数模型为三除以前四项之和，其他为首项。单条样本路径不能证明依概率收敛。</li>
  </ol>
</figure>"""
    js = _stats_lab(
        r"""
function draw(){
  const mode=selected['pmm-mode'],ds=selected['pmm-dist'],adj=selected['pmm-bias']==='unbiased';
  const b=ds==='bernoulli',p=ds==='poisson',normalModel=ds==='normal';
  const exp=ds==='exponential',u=ds==='uniform',n=number('pmm-n');
  const theta=id=>number(id)/(b?55:10);
  const truth=theta('pmm-ttrue'),trial=theta('pmm-ttry'),sd=.85;
  text('pmm-ttv',fmt(truth,b?4:1));
  text('pmm-tryv',fmt(trial,b?4:1));
  text('pmm-nv',String(n));
  for (const [name,m] of [['mle','mle_curve'],['cmp','mom_vs_mle'],['crit','criteria_target'],['cons','consistency']]){
    show('pmm-g-'+name,m===mode);
  }
  let state=202612+Math.round(truth*100)*37+ds.charCodeAt(0)*97;
  function rng(){
    state=(Math.imul(1664525,state)+1013904223)>>>0;
    return (state+.5)/4294967296;
  }
  function sample(){
    const v=rng();
    if (u) return truth*v;
    if (exp) return -Math.log1p(-v)/truth;
    if (b) return Number(v<truth);
    if (normalModel) return truth+sd*Math.sqrt(-2*Math.log(v))*Math.cos(2*Math.PI*rng());
    let q=v,j=0;
    while (q>Math.exp(-truth)){ j++;q*=rng(); }
    return j;
  }
  function estimates(xs){
    const m=xs.length,xb=mean(xs);
    const mle=u?Math.max(...xs):exp?1/xb:xb;
    const corrected=u?(m+1)/m*mle:exp?(m-1)/m*mle:mle;
    return {xb,mle,corrected,mom:u?2*xb:mle,choice:adj?corrected:mle};
  }
  const data=seq(100,sample),xs=data.slice(0,n);
  const {xb,mle,corrected,mom,choice}=estimates(xs);
  const ss=sum(xs.map(x=>(x-xb)**2));
  const ok=!u||trial>=mle;
  const score=!ok||u&&trial===mle?null:
    u?-n/trial:b?n*(xb-trial)/(trial*(1-trial)):
    normalModel?n*(xb-trial)/sd**2:exp?n*(1/trial-xb):n*(xb/trial-1);
  const label=u?(adj?(inEnglish?'Corrected (n+1)/n·max=':'纠偏 (n+1)/n·max=')+fmt(corrected,5):'max(Xᵢ)='+fmt(mle,5)):
              exp?(adj?'(n−1)/ΣXᵢ='+fmt(corrected,5):'n/ΣXᵢ='+fmt(mle,5)):
              adj?'S²='+fmt(ss/(n-1),5)+' (n-1)':'Sn²='+fmt(ss/n,5)+' (n)';
  text('pmm-k1','θ̂ (MLE) = '+fmt(mle,5));
  text('pmm-k2','θ̂ (MoM) = '+fmt(mom,5)+(u&&mom<mle?(inEnglish?' infeasible':' 不可行'):''));
  text('pmm-k3',!ok?(inEnglish?'L = 0, no slope':'L = 0，斜率无定义'):score===null?(inEnglish?'No two-sided derivative':'边界无双侧导数'):'ℓ′ = '+fmt(score,5));
  text('pmm-k4',label);
  text('pmm-sample','S² = '+fmt(ss/(n-1),5)+(inEnglish?'    df = ':'    自由度 ')+(n-1));
  let supplement;
  if (normalModel){
    const known=sum(xs.map(x=>(x-truth)**2))/n;
    supplement=(inEnglish?'Variance MLE, mean known / fitted ':'方差另作未知量，均值已知与估计时的方差 MLE ')+fmt(known,5)+' / '+fmt(ss/n,5);
  }else if (exp){
    const exposure=sum(xs.map(x=>Math.min(x,1))),failures=xs.filter(x=>x<=1).length;
    const result=failures?fmt(failures/exposure,5):(inEnglish?'no positive MLE':'无正的极大似然估计');
    supplement=(inEnglish?'If censored at 1, rate MLE ':'若在时刻 1 右删失，率估计 ')+failures+' / '+fmt(exposure,5)+' → '+result;
  }else if (u){
    supplement=(inEnglish?'If both endpoints are unknown ':'若两端均未知 ')+'['+fmt(Math.min(...xs),5)+', '+fmt(mle,5)+']';
  }else{
    supplement=(inEnglish?'Count sum ':'计数和 ')+sum(xs);
  }
  text('pmm-compare',supplement);
  text('pmm-sub','θ = '+fmt(truth,4)+'    n = '+n+'    X̄ = '+fmt(xb,5));
  text('pmm-btag',label);
  text('pmm-foot','MLE = '+fmt(mle,5)+'    MoM = '+fmt(mom,5));
  if (mode==='mle_curve'){
    const logTerm=(c,v)=>c===0?0:c*Math.log(v);
    function ll(t){
      if (b) return n*(logTerm(xb,t)+logTerm(1-xb,1-t));
      if (p) return n*(logTerm(xb,t)-t);
      if (u) return -n*Math.log(t);
      if (exp) return n*(Math.log(t)-xb*t);
      return -n*(t-xb)**2/(2*sd**2);
    }
    const low=Math.min(truth,mle,trial),high=Math.max(truth,mle,trial);
    const x0=normalModel?low-1:u?0:low/2;
    const x1=normalModel?high+1:b?(1+high)/2:high*1.3;
    const start=u?mle:x0;
    const max=ll(mle),min=Math.min(ll(start),ll(x1)),range=max-min;
    const lossLabel=inEnglish?'Log likelihood (peak minus trial) ':'对数似然差（峰值减试探值）';
    text('pmm-rates',lossLabel+(ok?fmt(max-ll(trial),5):(inEnglish?'+∞ (zero likelihood)':'+∞（试探值的似然为零）')));
    const px=x=>66+514*(x-x0)/(x1-x0),py=x=>96+187*(max-ll(x))/range;
    const points=seq(280,i=>start+(x1-start)*(i/279));
    points[279]=x1;
    points.push(mle);
    if (ok) points.push(trial);
    points.sort((a,b)=>a-b);
    const path=points.map((x,i)=>(i?'L':'M')+px(x)+' '+py(x)).join('');
    set('pmm-ll-curve',{d:path});
    show('pmm-forbid',u);
    if (u) set('pmm-forbid',{width:px(mle)-66});
    segment('pmm-line-true',px(truth),84,px(truth),296);
    segment('pmm-line-mle',px(mle),96,px(mle),296);
    set('pmm-dot-mle',{cx:px(mle),cy:96});
    show('pmm-dot-try',ok);
    show('pmm-tan',score!==null);
    if (ok) set('pmm-dot-try',{cx:px(trial),cy:py(trial)});
    if (score!==null){
      const slope=-187*score*(x1-x0)/(514*range);
      const y=py(trial),x=px(trial);
      const dx=85/Math.sqrt(1+slope*slope);
      const dy=1/Math.max(Math.abs(slope),1e-20);
      const left=Math.min(dx,x-px(start),dy*(slope>0?y-82:290-y));
      const right=Math.min(dx,580-x,dy*(slope>0?290-y:y-82));
      segment('pmm-tan',x-left,y-left*slope,x+right,y+right*slope);
    }
    text('pmm-title',(inEnglish?'Log likelihood and tangent':'对数似然曲线与试探切线'));
    text('pmm-btag','θ ∈ ['+fmt(x0,4)+', '+fmt(x1,4)+']');
    text('pmm-tag',u?(inEnglish?'Zero likelihood in shade. Peak at the left feasible endpoint.':'阴影区似然为零，峰值在可行域左端'):(inEnglish?'Green dashes show truth. Orange marks the estimate.':'绿色虚线为真值，橙线为估计值'));
  }else if (mode==='mom_vs_mle'){
    const lo=Math.min(0,...xs,mle,truth);
    const hi=Math.max(...xs,mle,mom,corrected,truth);
    const px=x=>70+505*(x-lo)/(hi-lo);
    clear('pmm-dots-samp');
    xs.forEach((v,i)=>add('pmm-dots-samp','circle',{cx:px(v),cy:101+(i%7)*10,r:3.6,fill:'var(--text-2)'}));
    for (const [key,x,top] of [['true',truth,82],['mom',mom,96],['mle',mle,118],['deb',corrected,134]]){
      segment('pmm-pin-'+key,px(x),top,px(x),186);
    }
    show('pmm-pin-deb',adj&&(u||exp));
    segment('pmm-zero',px(0),216,px(0),296);
    segment('pmm-bar-mom',px(0),240,px(mom),240);
    segment('pmm-bar-mle',px(0),272,px(mle),272);
    text('pmm-title',u&&mom<mle?(inEnglish?'Moment estimate below the sample maximum':'矩估计小于样本最大值'):(inEnglish?'Sample and estimates':'样本点与估计值'));
    text('pmm-tag',(inEnglish?'Top bar for moments, bottom for maximum likelihood':'上条为矩估计，下条为极大似然估计'));
    text('pmm-rates','x ∈ ['+fmt(lo,5)+', '+fmt(hi,5)+']');
  }else if (mode==='criteria_target'){
    const variance=b?truth*(1-truth):p?truth:sd*sd;
    const vA=u?n*truth**2/((n+1)**2*(n+2))*(adj?((n+1)/n)**2:1):
             exp?truth**2/(n-2)*(adj?1:(n/(n-1))**2):variance/n;
    const vB=u?truth**2/(3*n):exp?truth**2/(n-2)*(adj?(n/(n-1))**2:1):variance;
    const aBias=adj?0:u?-truth/(n+1):exp?truth/(n-1):0;
    const bBias=exp&&adj?truth/(n-1):0;
    const pairs=seq(30,()=>{
      const set=seq(n,sample),t=estimates(set);
      return [t.choice-truth,(u?t.mom:exp?(adj?t.mle:t.corrected):set[0])-truth];
    });
    const scale=102/Math.max(.000001,...pairs.flat().map(Math.abs));
    clear('pmm-target-pts');
    clear('pmm-mse-bars');
    const peak=Math.max(vA+aBias*aBias,vB+bBias*bBias);
    for (const [j,[v,bias]] of [[vA,aBias],[vB,bBias]].entries()){
      const color=j?'var(--info)':'var(--accent)';
      for (let i=0;i<pairs.length;i+=2){
        add('pmm-target-pts','circle',{cx:190+pairs[i][j]*scale,cy:186-pairs[i+1][j]*scale,
                                      r:3.6,fill:color,'fill-opacity':.72});
      }
      const x=421+92*j,h=160*v/peak,d=160*bias*bias/peak;
      add('pmm-mse-bars','rect',{x,y:258-h,height:h,width:39,fill:color});
      add('pmm-mse-bars','rect',{x,y:258-h-d,height:d,width:39,fill:'var(--risk)'});
      const caption=add('pmm-mse-bars','text',{x:x+19.5,y:282,'text-anchor':'middle',class:'ts'});
      caption.textContent=(j?'B ':'A ')+(v+bias*bias).toPrecision(4);
    }
    text('pmm-title',(inEnglish?'Estimation errors and theoretical MSE':'估计误差与理论均方误差'));
    text('pmm-foot',u?(adj?(inEnglish?'A corrected endpoint    B moments':'A 纠偏上界    B 矩估计'):(inEnglish?'A maximum    B moments':'A 样本最大值    B 矩估计')):
        exp?(adj?(inEnglish?'A corrected rate    B raw rate':'A 纠偏速率    B 原始速率'):(inEnglish?'A raw rate    B corrected rate':'A 原始速率    B 纠偏速率')):(inEnglish?'A sample mean    B first observation':'A 样本均值    B 首项'));
    text('pmm-tag',(inEnglish?'A in orange, B in blue, squared bias in red':'橙色为 A，蓝色为 B，红色为偏差平方'));
    text('pmm-rates','MSE(A) = '+(vA+aBias**2).toPrecision(6)+'    MSE(B) = '+(vB+bBias**2).toPrecision(6));
  }else{
    const prefix=seq(96,k=>estimates(data.slice(0,k+5)));
    const early=u?2*xs[0]:exp?3/sum(xs.slice(0,4)):xs[0];
    const vals=[early,truth,...prefix.flatMap(o=>[o.choice,o.mom])];
    const lo=Math.min(...vals),hi=Math.max(...vals);
    const px=i=>66+514*i/95,py=x=>274-176*(x-lo)/(hi-lo||1);
    for (const [key,field] of [['mle','choice'],['mom','mom']]){
      set('pmm-cons-'+key,{d:prefix.map((o,i)=>(i?'L':'M')+px(i)+' '+py(o[field])).join('')});
    }
    set('pmm-cons-x1',{d:'M66 '+py(early)+'L580 '+py(early)});
    segment('pmm-cons-true',66,py(truth),580,py(truth));
    segment('pmm-cons-cur',px(n-5),84,px(n-5),292);
    text('pmm-title',(inEnglish?'One sequence with n from 5 to 100':'同一样本序列，n 从 5 到 100'));
    text('pmm-tag',(inEnglish?'Orange for selected, blue for moments, green for truth':'橙色为所选估计，蓝色为矩估计，绿色为真值'));
    text('pmm-rates','θ̂ = '+fmt(choice,5)+'    y ∈ ['+fmt(lo,5)+', '+fmt(hi,5)+']');
  }
}
bindViews('pmm-reset',draw,['pmm-g-mle', 'pmm-g-cmp', 'pmm-g-crit', 'pmm-g-cons']);
"""
    )
    return doc_fn(
        register="instrument",
        title="极大似然估计、矩估计与点估计评价准则实验室",
        subtitle="联动对数似然斜率、U[0,θ] 边界极大值与 2X̄ 冲突、MSE 靶图及 n-1 贝塞尔校正",
        body_html=body,
        script_js=_bilingual_script(
            js,
            lesson=params,
            labels=["True θ", "Trial θ", "Sample size n"],
            texts={
                "head title, .kit-head h1": "Maximum likelihood, moments and estimation error",
                ".kit-sub": "Compare log-likelihood slopes, boundary solutions for U[0,θ], MSE and the n−1 correction",
                '#pmm-mode [data-val="mle_curve"]': "Log likelihood",
                '#pmm-mode [data-val="criteria_target"]': "MSE and bias",
                '#pmm-mode [data-val="consistency"]': "Consistency",
                '#pmm-dist [data-val="bernoulli"]': "Bernoulli",
                '#pmm-dist [data-val="poisson"]': "Poisson",
                '#pmm-dist [data-val="normal"]': "Normal",
                '#pmm-dist [data-val="exponential"]': "Exponential",
                '#pmm-dist [data-val="uniform"]': "Uniform U[0,θ]",
                '#pmm-bias [data-val="unbiased"]': "Corrected",
                '#pmm-bias [data-val="biased"]': "Raw",
                "#pmm-reset": "Reset",
                "svg title": "Maximum likelihood, moments and estimation error",
                "desc": "Log-likelihood slopes, the uniform boundary versus twice the sample mean, variance plus squared bias and the n−1 correction",
                "#pmm-title": "Log likelihood and tangent",
                "#pmm-foot": "True and trial values",
                "#pmm-tag": "Observations and estimates",
                "figcaption": "Compare joint probabilities or joint densities for the same sample. The normal parameter is its mean and the known standard deviation is 0.85. The exponential parameter is a rate. Poisson means can be zero. For Bernoulli probabilities, divide slider ticks by 55.",
                "summary": "How to read this",
                ".ve-cap > li": [
                    "The uniform density equals 1/θ at the endpoints too. A trial below the sample maximum has zero likelihood. The maximum is the boundary solution. Twice the sample mean can be infeasible. Slopes appear only at differentiable points.",
                    "Correction adjusts the uniform endpoint and exponential rate estimates while preserving the raw MLE. For the other models, the sample mean is unbiased and the switch controls the sample variance divisor. Each target point pairs errors from two independent samples. Bars show theoretical variance plus squared bias.",
                    "The consistency view extends one sequence. The red line uses a fixed number of observations. It equals twice the first observation for the uniform law, three divided by the sum of the first four for the exponential, or the first observation otherwise. One path cannot prove convergence in probability.",
                ],
            },
            aria={
                "#pmm-mode": "Choose an estimation view",
                "#pmm-dist": "Choose a probability model",
                "#pmm-ttrue": "Set the true parameter",
                "#pmm-ttry": "Set the trial parameter",
                "#pmm-n": "Choose the sample size",
                "#pmm-bias": "Select bias correction or variance divisor",
                "#pmm-reset": "Reset",
                "svg.ve-svg": "Likelihood, method of moments, MSE and consistency",
            },
        ),
    )


# ── 3. prob_anova_regression_ols_v1 (u_prob.u11) ─────────────────────────────
_PROPORTION_EXAMPLE = "两独立组分别成功 36/100、50/100 次。先用合并比例 0.43 计算双侧 Z 检验，调节显著性水平核对决策。下图另示三组均值 F 检验，不能用来代替比例检验。"


def _build_prob_anova_regression_ols(
    doc_fn: Callable[..., str],
    params: dict[str, Any],
) -> str:
    mode = _safe_str(params.get("mode"), "ols_residuals")
    if mode not in ("ols_residuals", "r2_decomp", "leverage", "anova_1way"):
        mode = "ols_residuals"
    preset = _safe_str(params.get("preset"), "linear_clean")
    if preset not in (
        "linear_clean",
        "noisy",
        "nonlinear_trap",
        "outlier_leverage",
        "anova_equal_means",
    ):
        preset = "linear_clean"
    slope_v = _safe_float(params.get("slope"), 0.8, -2.0, 2.0)
    inter_v = _safe_float(params.get("intercept"), 0.5, -2.0, 2.0)
    noise_v = _safe_float(params.get("noise"), 0.5, 0.1, 2.0)
    gap_v = _safe_float(params.get("group_gap"), 1.2, 0.0, 3.0)
    outy_v = _safe_float(params.get("outlier_y"), 0.0, -3.0, 3.0)
    alpha_v = _safe_int(params.get("alpha_pct"), 5, 1, 10)

    sl_i = int(round(slope_v * 10))
    in_i = int(round(inter_v * 10))
    ns_i = int(round(noise_v * 10))
    gp_i = int(round(gap_v * 10))
    oy_i = int(round(outy_v * 10))

    score_example = ""
    if params.get("subtitle_zh") == _PROPORTION_EXAMPLE:
        score_example = '<span class="lk-kpi" id="par-proportions" style="max-width:100%;overflow-wrap:anywhere"></span>'
    seg_mode = _seg_group(
        "par-mode",
        "选择回归分析与单因素方差分析模式",
        [
            ("ols_residuals", "OLS 残差与正规方程"),
            ("r2_decomp", "SST=SSR+SSE 分解"),
            ("leverage", "杠杆与预测区间"),
            ("anova_1way", "单因素 ANOVA"),
        ],
        mode,
    )
    seg_preset = _seg_group(
        "par-preset",
        "选择散点结构与均值实验预设",
        [
            ("linear_clean", "线性纯净"),
            ("noisy", "高噪声"),
            ("nonlinear_trap", "非线性陷阱"),
            ("outlier_leverage", "高杠杆异常"),
            ("anova_equal_means", "相同均值"),
        ],
        preset,
    )
    body = f"""<section class="ctrl-bar">
  {seg_mode}
  {seg_preset}
  {_slider("par-slope", "试探斜率 <i>&beta;</i><sub>1</sub>", "par-slv", f"{slope_v:.1f}", -20, 20, sl_i, "调整试探回归斜率")}
  {_slider("par-intercept", "试探截距 <i>&beta;</i><sub>0</sub>", "par-inv", f"{inter_v:.1f}", -20, 20, in_i, "调整试探回归截距")}
  {_slider("par-noise", "噪声尺度", "par-nsv", f"{noise_v:.1f}", 1, 20, ns_i, "调整固定误差样本的尺度")}
  {_slider("par-gap", "组间差距 <i>&Delta;&mu;</i>", "par-gpv", f"{gap_v:.1f}", 0, 30, gp_i, "调整 ANOVA 组间差距")}
  {_slider("par-outy", "末点纵向偏移", "par-oyv", f"{outy_v:.1f}", -30, 30, oy_i, "调整高杠杆异常点偏移")}
  {_slider("par-alpha", "显著性 <i>&alpha;</i>", "par-alv", f"{alpha_v}%", 1, 10, alpha_v, "调整显著性水平 alpha 百分比")}
  <button type="button" id="par-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <span class="lk-kpi" id="par-k1">OLS</span>
  <span class="lk-kpi" id="par-k2">SST, SSR, SSE</span>
  <span class="lk-kpi" id="par-k3">R²</span>
  <span class="lk-kpi" id="par-k4">F(2, 15)</span>
  {score_example}
  <span class="lk-kpi" id="par-scope">α</span>
  <span class="lk-kpi" id="par-pair" style="max-width:100%;overflow-wrap:anywhere"></span>
  <span class="lk-kpi" id="par-slope-ci" style="max-width:100%;overflow-wrap:anywhere"></span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="最小二乘残差平方和、SST=SSR+SSE正交分解、预测带与单因素ANOVA交互仪">
      <title>一元线性回归 OLS 与单因素方差分析实验室</title>
      <desc>展示最小二乘回归线与试探线对比、SST=SSR+SSE、高杠杆点双曲线预测区间及三组 ANOVA 右尾 F 检验</desc>
      {_defs_4layer_extra("par", 640, 400, "")}
      <g>
        <g id="par-g-reg" data-s="1">
          <line id="par-horizontal" x1="48" y1="196" x2="404" y2="196" stroke="var(--border)" stroke-width="1.2"/>
          <line id="par-vertical" x1="216" y1="54" x2="216" y2="318" stroke="var(--border)" stroke-width="1.2"/>
          <path id="par-band" d="" fill="url(#par-wash-i)" stroke="none"/>
          <path id="par-band-lo" d="" fill="none" stroke="var(--info)" stroke-dasharray="3 3" stroke-width="1.3"/>
          <path id="par-band-hi" d="" fill="none" stroke="var(--info)" stroke-dasharray="3 3" stroke-width="1.3"/>
          <g id="par-resids"></g>
          <line id="par-try-line" x1="60" y1="240" x2="388" y2="120" stroke="var(--warn)" stroke-dasharray="5 3" stroke-width="2"/>
          <line id="par-ols-line" x1="60" y1="250" x2="388" y2="110" stroke="var(--accent)" stroke-width="2.6"/>
          <g id="par-pts"></g>
          <circle id="par-mean-dot" cx="216" cy="196" r="5" fill="var(--ok)" stroke="var(--surface)" stroke-width="1.6"/>
          <rect x="422" y="54" width="180" height="252" rx="8" fill="var(--bg)" fill-opacity="0.72" stroke="var(--border-bright)" stroke-width="1.2"/>
          <rect id="par-bar-sst" x="444" y="100" width="32" height="160" rx="3" fill="url(#par-wash-i)" stroke="var(--info)" stroke-width="1.4"/>
          <rect id="par-bar-ssr" x="494" y="130" width="32" height="130" rx="3" fill="url(#par-wash-o)" stroke="var(--ok)" stroke-width="1.4"/>
          <rect id="par-bar-sse" x="544" y="220" width="32" height="40" rx="3" fill="url(#par-wash-r)" stroke="var(--risk)" stroke-width="1.4"/>
          <line x1="434" y1="260" x2="590" y2="260" stroke="var(--border-bright)" stroke-width="1.2"/>
          <rect id="par-sse-try" x="444" y="287" width="132" height="8" rx="3" fill="url(#par-wash-a)" stroke="var(--warn)" stroke-width="1.2"/>
        </g>
        <g id="par-g-anova" style="display:none" data-s="2">
          <line x1="48" y1="296" x2="340" y2="296" stroke="var(--border-bright)" stroke-width="1.4"/>
          <line id="par-grand-mean" x1="56" y1="184" x2="332" y2="184" stroke="var(--text-2)" stroke-dasharray="5 3" stroke-width="1.6"/>
          <g id="par-anova-pts"></g>

          <line x1="376" y1="264" x2="586" y2="264" stroke="var(--border-bright)" stroke-width="1.4"/>
          <path id="par-f-tail" d="" fill="url(#par-wash-r)" stroke="none"/>
          <path id="par-f-curve" d="" fill="none" stroke="var(--info)" stroke-width="2.4"/>
          <line id="par-f-crit" x1="490" y1="118" x2="490" y2="264" stroke="var(--risk)" stroke-dasharray="4 3" stroke-width="1.8"/>
          <line id="par-f-obs" x1="530" y1="118" x2="530" y2="264" stroke="var(--accent)" stroke-width="2.2"/>
        </g>
      </g>
      <text class="th lk-halo" id="par-title" x="320" y="34" text-anchor="middle">最小二乘 OLS 残差与正规方程</text>
      <text class="ts" id="par-r1" x="512" y="74" text-anchor="middle">SST = SSR + SSE</text>
      <text class="ts" id="par-r2" x="512" y="93" text-anchor="middle">R²</text>
      <text class="ts" id="par-foot" x="320" y="341" text-anchor="middle">观测与拟合</text>
      <text class="ts" id="par-tag" x="320" y="375" text-anchor="middle">检验与区间</text>
      <text class="ts" id="par-legend" x="512" y="280" text-anchor="middle"></text>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>回归与三组实验用两套固定示例数据。含截距且自变量非常量时，最小二乘直线经过样本重心，残差和及残差与自变量的内积均为零，SST = SSR + SSE。</figcaption>
  <ol class="ve-cap">
    <li>实线为拟合，试探线用虚线。竖段在试探模式下表示相对试探线的偏差。右图三柱依次为总、回归、残差平方和，横条为最小平方和与试探残差平方和之比。</li>
    <li>在线性、独立同方差正态误差假设下，阴影是逐点均值置信区间。杠杆模式改为新观测的预测区间，置信水平为 1−α。非线性或异常预设用来检查模型局限。</li>
    <li>三组各六项。独立正态且等方差时，在总体均值相等的原假设下，组间与组内均方之比服从 F(2,15)。右尾拒绝只表明有均值差异，未拒绝也不能证明相等。</li>
  </ol>
</figure>"""
    js = _stats_lab(
        r"""
function draw(){
  const mode=selected['par-mode'],ps=selected['par-preset'];
  const trialSlope=number('par-slope')/10,trialInt=number('par-intercept')/10;
  const noise=number('par-noise')/10,offset=number('par-outy')/10;
  const alpha=number('par-alpha')/100,equal=ps==='anova_equal_means';
  const gap=equal?0:number('par-gap')/10;
  const anova=mode==='anova_1way',trialMode=mode==='ols_residuals',pred=mode==='leverage';
  const scale=noise*(ps==='noisy'?1.7:ps==='linear_clean'?.65:1);
  text('par-slv',fmt(trialSlope,1));
  text('par-inv',fmt(trialInt,1));
  text('par-nsv',fmt(noise,1));
  text('par-gpv',fmt(gap,1));
  text('par-oyv',fmt(offset,1));
  text('par-alv',number('par-alpha')+'%');
  el('par-gap').disabled=equal;
  const eps=[-.72,.58,-.41,.85,-.63,.29,.74,-.88,.44,-.32,.67,-.51,.36,-.25];
  const groupEps=[-.85,.62,-.30,.75,-.52,.30,.70,-.65,.42,-.48,.68,-.67,-.55,.82,-.40,.58,-.72,.27];
  const high=ps==='outlier_leverage',n=eps.length;
  const xs=seq(n,i=>i===n-1&&high?3.2:-2.1+.35*i);
  const ys=xs.map((x,i)=>.5+.8*x+scale*eps[i]
                +(ps==='nonlinear_trap'?.46*(x*x-1.7):0)
                +(i===n-1?offset-(high?1.4:0):0));
  const xb=mean(xs),yb=mean(ys),sxx=sum(xs.map(x=>(x-xb)**2));
  const b1=sum(xs.map((x,i)=>(x-xb)*(ys[i]-yb)))/sxx,b0=yb-b1*xb;
  const fit=x=>b0+b1*x,trial=x=>trialInt+trialSlope*x;
  const err=xs.map((x,i)=>ys[i]-fit(x)),sse=sum(err.map(t=>t*t));
  const ssr=sum(xs.map(x=>(fit(x)-yb)**2)),sst=sum(ys.map(y=>(y-yb)**2));
  const resid=sum(xs.map((x,i)=>(trial(x)-ys[i])**2));
  const se=Math.sqrt(sse/(n-2)),h=x=>1/n+(x-xb)**2/sxx;
  const tc=inv(z=>tcdf(z,n-2),1-alpha/2);
  const radius=x=>tc*se*Math.sqrt(h(x)+(pred?1:0));
  const groups=seq(3,j=>seq(6,k=>(j-1)*gap+scale*groupEps[6*j+k]));
  const gm=groups.map(mean),grand=mean(gm);
  const ssb=6*sum(gm.map(a=>(a-grand)**2));
  const ssw=sum(groups.map((a,j)=>sum(a.map(x=>(x-gm[j])**2))));
  const msb=ssb/2,msw=ssw/15,f=msb/msw,crit=7.5*Math.expm1(-2*Math.log(alpha)/15);
  const pv=Math.pow(1+2*f/15,-7.5);
  show('par-g-reg',!anova);
  show('par-g-anova',anova);
  text('par-k1','ŷ = '+fmt(b0,4)+(b1<0?' − ':' + ')+fmt(Math.abs(b1),4)+'x');
  text('par-k2','SST='+fmt(sst,4)+' | SSR='+fmt(ssr,4)+' | SSE='+fmt(sse,4));
  text('par-k3','R² = '+fmt(ssr/sst,5)+' | Σe_i = '+fmt(sum(err),5));
  text('par-k4','ANOVA F = '+fmt(f,5)+'    q = '+fmt(crit,5));
  // Separate the two-group pooled comparison from the three-group F above.
  const w12=sum(groups.slice(0,2).map((g,j)=>sum(g.map(x=>(x-gm[j])**2))));
  const twoT=(gm[0]-gm[1])/Math.sqrt(w12/30);
  const regT=b1*Math.sqrt(sxx)/se;
  const half=tc*se/Math.sqrt(sxx);
  text('par-pair',anova?(inEnglish?'First two groups ':'前两组 ')+'t = '+fmt(twoT,5)+'    F = '+fmt(twoT**2,5):
       (inEnglish?'Slope test ':'零斜率检验 ')+'t = '+fmt(regT,5)+'    F = '+fmt(regT**2,5));
  text('par-slope-ci',anova?(inEnglish?'First two groups, pooled variance ':'前两组合并方差 ')+fmt(w12/10,6):
       (inEnglish?'Slope interval ':'斜率区间 ')+'['+fmt(b1-half,6)+', '+fmt(b1+half,6)+']');
  if (el('par-proportions')){
    const pooled=(36+50)/200;
    const score=(.36-.50)/Math.sqrt(pooled*(1-pooled)*.02);
    const pVal=2*Phi(-Math.abs(score));
    text('par-proportions',(inEnglish?'Separate proportions ':'另例双比例 ')+'Z = '+fmt(score,5)+'    p = '+fmt(pVal,6)+
         (pVal<=alpha?(inEnglish?'    reject':'    拒绝'):(inEnglish?'    do not reject':'    不拒绝')));
  }
  if (!anova){
    const x0=-2.4,x1=3.5,grid=seq(81,j=>x0+(x1-x0)*j/80);
    const bounds=[0,...ys,...grid.flatMap(x=>[fit(x)+radius(x),fit(x)-radius(x)])];
    if (trialMode) bounds.push(trial(x0),trial(x1));
    const lo=Math.min(...bounds),hi=Math.max(...bounds);
    const px=x=>58+334*(x-x0)/(x1-x0),py=y=>298-224*(y-lo)/(hi-lo);
    segment('par-horizontal',50,py(0),403,py(0));
    segment('par-vertical',px(0),60,px(0),310);
    clear('par-pts');clear('par-resids');
    xs.forEach((x,i)=>{
      add('par-resids','line',{x1:px(x),x2:px(x),y1:py(ys[i]),y2:py(trialMode?trial(x):fit(x)),
                                stroke:trialMode?'var(--warn)':'var(--risk)','stroke-width':1.7});
      add('par-pts','circle',{cx:px(x),cy:py(ys[i]),r:i===n-1?5:3.7,
                            fill:i===n-1?'var(--risk)':'var(--info)'});
    });
    set('par-mean-dot',{cx:px(xb),cy:py(yb)});
    segment('par-ols-line',px(x0),py(fit(x0)),px(x1),py(fit(x1)));
    show('par-try-line',trialMode);
    if (trialMode) segment('par-try-line',px(x0),py(trial(x0)),px(x1),py(trial(x1)));
    const curve=sign=>grid.map(x=>px(x)+' '+py(fit(x)+sign*radius(x)));
    const upper=curve(1),lower=curve(-1);
    set('par-band-hi',{d:'M'+upper.join('L')});
    set('par-band-lo',{d:'M'+lower.join('L')});
    set('par-band',{d:'M'+upper.concat(lower.reverse()).join('L')+'Z'});
    for (const [name,value] of [['sst',sst],['ssr',ssr],['sse',sse]]) bar('par-bar-'+name,260,147*value/sst);
    set('par-sse-try',{width:132*sse/resid});
    text('par-title',pred?(inEnglish?'Pointwise intervals for a new observation':'新观测的逐点预测区间'):trialMode?(inEnglish?'Trial and least-squares lines':'比较试探线与最小二乘直线'):(inEnglish?'Sums of squares and mean intervals':'正交分解与均值置信区间'));
    text('par-r1',pred?'h = '+fmt(h(xs[n-1]),4):'R² = '+fmt(ssr/sst,4));
    text('par-r2',pred?'t = '+fmt(tc,4):'s² = '+fmt(se**2,4));
    text('par-foot','Σeᵢ = '+fmt(sum(err),4)+'    Σxᵢeᵢ = '+fmt(sum(xs.map((x,i)=>x*err[i])),4));
    text('par-legend','SST     SSR     SSE');
    text('par-tag',pred?'1−α = '+fmt(1-alpha)+'    x = '+fmt(xs[n-1])+'    ± '+fmt(radius(xs[n-1]),4):
         'SSE = '+fmt(sse,4)+'    SSE* = '+fmt(resid,4));
    text('par-scope','x ∈ [−2.4, 3.5]    y ∈ ['+fmt(lo,5)+', '+fmt(hi,5)+']');
  }else{
    const all=groups.flat(),top=Math.max(...all),bottom=Math.min(...all);
    const py=y=>280-200*(y-bottom)/(top-bottom);
    clear('par-anova-pts');
    segment('par-grand-mean',48,py(grand),340,py(grand));
    groups.forEach((row,i)=>{
      const center=99+95*i,color=['var(--info)','var(--ok)','var(--accent)'][i];
      add('par-anova-pts','line',{x1:center-28,x2:center+28,y1:py(gm[i]),y2:py(gm[i]),stroke:color,'stroke-width':2.6});
      row.forEach((v,j)=>add('par-anova-pts','circle',{cx:center+(j-2.5)*9,cy:py(v),r:3.8,fill:color}));
      const label=add('par-anova-pts','text',{x:center,y:314,'text-anchor':'middle',class:'ts'});
      label.textContent=fmt(gm[i],3);
    });
    const end=Math.max(8,2.2*crit),px=x=>378+x*202/end;
    const pyF=x=>264-139*Math.pow(1+2*x/15,-8.5);
    set('par-f-curve',{d:plot(170,0,end,px,pyF)});
    const tail=plot(88,crit,end,px,pyF);
    set('par-f-tail',{d:'M'+px(crit)+' 264'+tail.replace('M','L')+'L580 264Z'});
    segment('par-f-crit',px(crit),114,px(crit),264);
    show('par-f-obs',f<=end);
    if (f<=end) segment('par-f-obs',px(f),114,px(f),264);
    text('par-title',(inEnglish?'Three samples and the right tail of F(2,15)':'三个样本与 F(2,15) 的右尾'));
    text('par-r1',f>crit?(inEnglish?'Reject H₀':'拒绝 H₀'):(inEnglish?'Do not reject H₀':'不拒绝 H₀'));
    text('par-r2','p ≈ '+pv.toPrecision(4));
    text('par-legend','[0, '+fmt(end)+']'+(f>end?'    F →':''));
    text('par-foot','MSB='+fmt(msb,5)+' | MSW='+fmt(msw,5));
    text('par-tag','SSB = '+fmt(ssb,5)+'    SSW = '+fmt(ssw,5)+'    α = '+fmt(alpha));
    text('par-scope','y ∈ ['+fmt(bottom,5)+', '+fmt(top,5)+']');
  }
}
bindViews('par-reset',draw,['par-g-reg', 'par-g-anova']);
"""
    )
    return doc_fn(
        register="instrument",
        title="一元线性回归 OLS 与单因素方差分析实验室",
        subtitle="比较残差平方和、杠杆与逐点预测区间，观察单因素方差分析的右尾 F 检验",
        body_html=body,
        script_js=_bilingual_script(
            js,
            lesson=params,
            labels=[
                "Trial slope β₁",
                "Trial intercept β₀",
                "Noise scale",
                "Group gap Δμ",
                "Last point shift",
                "Level α",
            ],
            texts={
                "head title, .kit-head h1": "Simple linear regression and one-way ANOVA",
                ".kit-sub": "Compare squared residuals, leverage, prediction intervals and the upper-tail F test",
                '#par-mode [data-val="ols_residuals"]': "OLS residuals",
                '#par-mode [data-val="r2_decomp"]': "SST breakdown",
                '#par-mode [data-val="leverage"]': "Leverage",
                '#par-mode [data-val="anova_1way"]': "ANOVA",
                '#par-preset [data-val="linear_clean"]': "Linear",
                '#par-preset [data-val="noisy"]': "Noisy",
                '#par-preset [data-val="nonlinear_trap"]': "Nonlinear",
                '#par-preset [data-val="outlier_leverage"]': "High leverage",
                '#par-preset [data-val="anova_equal_means"]': "Equal means",
                "#par-reset": "Reset",
                "svg title": "Simple linear regression and one-way ANOVA",
                "desc": "Compare fitted and trial lines, sums of squares, prediction intervals and the F test for three groups",
                "#par-title": "Residuals and normal equations",
                "#par-foot": "Data and fit",
                "#par-tag": "Tests and intervals",
                "figcaption": "The regression and three-group experiment use separate example data. With an intercept and a nonconstant predictor, the fitted line passes through the centroid. Residuals sum to zero and are orthogonal to the predictor. SST = SSR + SSE.",
                "summary": "How to read this",
                ".ve-cap > li": [
                    "The fitted line is solid. The trial line is dashed. Vertical segments measure trial deviations in trial mode. Bars show total, regression and error sums of squares. The horizontal bar shows minimum SSE divided by trial SSE.",
                    "With a linear mean and independent normal errors of equal variance, shading gives pointwise intervals for the mean. Leverage mode shows prediction intervals for new observations at level 1−α. Nonlinearity and outliers illustrate model limitations.",
                    "Each group contains six observations. With independent normal observations of common variance and equal population means, the between-to-within mean square ratio has law F(2,15). A rejection indicates some difference. Nonrejection cannot establish equality.",
                ],
            },
            aria={
                "#par-mode": "Choose a regression or ANOVA view",
                "#par-preset": "Choose a data pattern or group means",
                "#par-slope": "Set trial slope",
                "#par-intercept": "Set trial intercept",
                "#par-noise": "Scale the fixed error sample",
                "#par-gap": "Set the ANOVA group spacing",
                "#par-outy": "Adjust the vertical shift of the last point",
                "#par-alpha": "Set the level as a percentage",
                "#par-reset": "Reset",
                "svg.ve-svg": "Squared residuals, orthogonal decomposition, prediction intervals and one-way ANOVA",
            },
        ),
    )


def build_u_prob_g2_builders(
    doc_fn: Callable[..., str],
) -> dict[str, Callable[[dict[str, Any]], str]]:
    """Return builder mapping for the 3 Batch G2 University Probability labs."""
    return {
        "prob_expectation_variance_balance_v1": lambda p: _build_prob_expectation_variance_balance(
            doc_fn, p
        ),
        "prob_mle_mom_estimator_v1": lambda p: _build_prob_mle_mom_estimator(doc_fn, p),
        "prob_anova_regression_ols_v1": lambda p: _build_prob_anova_regression_ols(doc_fn, p),
    }


__all__ = ["U_PROB_G2_TEMPLATE_IDS", "build_u_prob_g2_builders"]
