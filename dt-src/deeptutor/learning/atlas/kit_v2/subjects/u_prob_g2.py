"""3 flagship University Probability & Statistics Kit v2 labs (Batch G2, replacing X3b).

Pure headless module: imports only stdlib and ``..shell`` craft helpers.
Zero imports from ``fastapi``, ``deeptutor.api``, ``electron``, ``deeptutor.agents``,
``deeptutor.config``, ``jsonschema``, ``sympy``, ``html_templates``, or ``registry``.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from ..shell import (
    _JS_SEG_HELPER,
    _defs_4layer_extra,
    _js_str,
    _safe_float,
    _safe_int,
    _safe_str,
    _seg_group,
    _slider,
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
            ("variance_inertia", "方差与变换"),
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
            ("symmetric", "对称均衡"),
            ("skew_right", "右偏分布"),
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
  {_slider("pev-skew", "偏斜 <i>&gamma;</i>", "pev-skv", f"{sk_v:.1f}", -10, 10, sk_i, "调整质量偏斜度 skew")}
  <button type="button" id="pev-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <span class="lk-kpi" id="pev-k1">期望 E(X) = 0.00</span>
  <span class="lk-kpi" id="pev-k2">方差 Var(X) = 1.00</span>
  <span class="lk-kpi" id="pev-k3">尾界 1/k² = 0.250</span>
  <span class="lk-kpi" id="pev-k4">组合 Var(X+Y) = 3.20</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="期望重心平衡、方差惯量、切比雪夫上界与协方差矩结构交互仪">
      <title>数学期望重心、方差惯量与协方差数字特征实验室</title>
      <desc>交互演示期望力矩平衡、Var=E(X²)-[E(X)]²、柯西期望不收敛、切比雪夫不等式、零相关非独立与高阶矩</desc>
      {_defs_4layer_extra("pev", 640, 400, '<clipPath id="pev-plot-clip"><rect x="24" y="20" width="592" height="332" rx="6"/></clipPath>')}
      <g clip-path="url(#pev-plot-clip)">
        <g id="pev-g-bal" data-s="1">
          <rect id="pev-kband" x="120" y="60" width="240" height="204" fill="url(#pev-wash-i)" stroke="var(--info)" stroke-dasharray="4 3" stroke-width="1.2"/>
          <line x1="40" y1="264" x2="420" y2="264" stroke="var(--border-bright)" stroke-width="1.6" marker-end="url(#pev-ah-t)"/>
          <g id="pev-masses"></g>
          <line id="pev-beam" x1="60" y1="274" x2="400" y2="274" stroke="var(--text)" stroke-width="3" stroke-linecap="round"/>
          <polygon id="pev-fulc" points="230,275 218,298 242,298" fill="var(--accent)" stroke="var(--surface)" stroke-width="1.5"/>
          <path id="pev-cauchy-p" d="" fill="url(#pev-wash-r)" stroke="var(--risk)" stroke-width="2" style="display:none"/>
          <rect x="436" y="48" width="166" height="252" rx="8" fill="var(--bg)" fill-opacity="0.72" stroke="var(--border-bright)" stroke-width="1.2"/>
          <g id="pev-cauchy-note" style="display:none">
            <line x1="456" x2="582" y1="124" y2="124" stroke="var(--border-bright)"/>
            <text class="ts" x="519" y="158" text-anchor="middle">尾部概率</text>
            <text class="th" x="519" y="190" text-anchor="middle" id="pev-cauchy-tail"></text>
            <rect x="461" y="210" width="116" height="10" rx="5" fill="var(--border)"/>
            <rect id="pev-cauchy-meter" x="461" y="210" width="58" height="10" rx="5" fill="var(--risk)"/>
          </g>
          <rect id="pev-bar-ex2" x="458" y="130" width="32" height="120" rx="3" fill="url(#pev-wash-i)" stroke="var(--info)" stroke-width="1.5"/>
          <rect id="pev-bar-exsq" x="502" y="210" width="32" height="40" rx="3" fill="url(#pev-wash-o)" stroke="var(--ok)" stroke-width="1.5"/>
          <rect id="pev-bar-var" x="546" y="170" width="32" height="80" rx="3" fill="url(#pev-wash-a)" stroke="var(--accent)" stroke-width="1.5"/>
          <line x1="448" y1="250" x2="592" y2="250" stroke="var(--border-bright)" stroke-width="1.2"/>
          <rect id="pev-bar-port" x="458" y="270" width="120" height="14" rx="4" fill="url(#pev-wash-a)" stroke="var(--accent)" stroke-width="1.2"/>
        </g>
        <g id="pev-g-cheb" style="display:none" data-s="2">
          <line x1="40" y1="290" x2="418" y2="290" stroke="var(--border-bright)" stroke-width="1.6" marker-end="url(#pev-ah-t)"/>
          <path id="pev-cheb-tl" d="" fill="url(#pev-wash-r)" stroke="none"/>
          <path id="pev-cheb-tr" d="" fill="url(#pev-wash-r)" stroke="none"/>
          <path id="pev-cheb-curve" d="" fill="none" stroke="var(--info)" stroke-width="2.5"/>
          <line id="pev-cheb-mu" x1="229" y1="68" x2="229" y2="290" stroke="var(--ok)" stroke-dasharray="4 3" stroke-width="1.8"/>
          <line id="pev-cheb-kl" x1="120" y1="78" x2="120" y2="290" stroke="var(--risk)" stroke-dasharray="5 3" stroke-width="1.8"/>
          <line id="pev-cheb-kr" x1="338" y1="78" x2="338" y2="290" stroke="var(--risk)" stroke-dasharray="5 3" stroke-width="1.8"/>
          <rect x="436" y="64" width="166" height="226" rx="8" fill="var(--bg)" fill-opacity="0.72" stroke="var(--border-bright)" stroke-width="1.2"/>
          <rect id="pev-cb-act" x="462" y="230" width="38" height="40" rx="3" fill="url(#pev-wash-o)" stroke="var(--ok)" stroke-width="1.5"/>
          <rect id="pev-cb-bnd" x="526" y="130" width="38" height="140" rx="3" fill="url(#pev-wash-r)" stroke="var(--risk)" stroke-width="1.5"/>
          <line x1="448" y1="270" x2="592" y2="270" stroke="var(--border-bright)" stroke-width="1.2"/>
        </g>
        <g id="pev-g-cov" style="display:none" data-s="2">
          <rect x="44" y="48" width="356" height="252" rx="6" fill="var(--surface)" stroke="var(--border-bright)" stroke-width="1.2"/>
          <line id="pev-cov-axis" x1="56" y1="174" x2="388" y2="174" stroke="var(--border)" stroke-width="1.2"/>
          <line x1="222" y1="58" x2="222" y2="290" stroke="var(--border)" stroke-width="1.2"/>
          <g id="pev-pts"></g>
          <line id="pev-reg" x1="80" y1="240" x2="364" y2="108" stroke="var(--accent)" stroke-width="2.4"/>
          <rect x="424" y="54" width="178" height="246" rx="8" fill="var(--bg)" fill-opacity="0.72" stroke="var(--border-bright)" stroke-width="1.2"/>
          <rect id="pev-cv-ind" x="454" y="140" width="44" height="120" rx="3" fill="url(#pev-wash-i)" stroke="var(--info)" stroke-width="1.5"/>
          <rect id="pev-cv-sum" x="524" y="100" width="44" height="160" rx="3" fill="url(#pev-wash-a)" stroke="var(--accent)" stroke-width="1.5"/>
          <line x1="436" y1="260" x2="590" y2="260" stroke="var(--border-bright)" stroke-width="1.2"/>
        </g>
        <g id="pev-g-mom" style="display:none" data-s="3">
          <line x1="56" y1="210" x2="410" y2="210" stroke="var(--border-bright)" stroke-width="1.5"/>
          <g id="pev-mom-bars"></g>
          <rect x="432" y="58" width="170" height="236" rx="8" fill="var(--bg)" fill-opacity="0.72" stroke="var(--border-bright)" stroke-width="1.2"/>
          <path d="M460 198 A56 56 0 0 1 572 198" fill="none" stroke="var(--border-bright)" stroke-width="5" stroke-linecap="round"/>
          <line id="pev-skew-needle" x1="516" y1="198" x2="516" y2="146" stroke="var(--accent)" stroke-width="2.6" stroke-linecap="round"/>
          <circle cx="516" cy="198" r="5" fill="var(--accent)"/>
        </g>
      </g>
      <text class="th lk-halo" id="pev-title" x="320" y="34" text-anchor="middle">离散重心平衡与力矩零和</text>
      <text class="ts lk-halo" id="pev-r1" x="519" y="72" text-anchor="middle">二阶矩分解</text>
      <text class="ve-el lk-halo" id="pev-r2" x="519" y="96" text-anchor="middle">Var = E(X<tspan dy="-0.35em" font-size="0.72em">2</tspan><tspan dy="0.35em">)-[E(X)]</tspan><tspan dy="-0.35em" font-size="0.72em">2</tspan></text>
      <text class="ts lk-halo" id="pev-foot" x="230" y="330" text-anchor="middle">支点 μ=0.00 | Σ(x-μ)p=0</text>
      <text class="ts lk-halo" id="pev-tag" x="320" y="376" text-anchor="middle">Var(X+Y)=Var(X)+Var(Y)+2Cov</text>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>在有限离散分布里，期望对应重心，方差描述质量围绕重心的分散程度；有限方差是使用切比雪夫上界的前提。切换到柯西分布，看看对称中心为什么也可能不是期望。</figcaption>
  <ol class="ve-cap">
    <li>支点落在 <i class="lk-var">&mu;</i> = <i class="lk-var">E</i>(<i class="lk-var">X</i>) 处使左右力矩和严格为零；柯西分布因尾积分发散而不存在期望。</li>
    <li>切比雪夫上界 1/<i class="lk-var">k</i><sup>2</sup> 对任意有限方差分布均成立，但通常比正态分布真实尾部更宽松。</li>
    <li>取均值为零的正态变量 <i>X</i>，令 <i>Y</i> = <i>X</i><sup>2</sup>。这时  Cov(<i>X</i>, <i>Y</i>) = 0，但两变量存在完全确定的非线性函数关系！</li>
  </ol>
</figure>"""
    js = (
        "(function(){"
        + _JS_SEG_HELPER
        + "var smu=document.getElementById('pev-mu'),ssg=document.getElementById('pev-sigma'),"
        + "sk=document.getElementById('pev-k'),srh=document.getElementById('pev-rho'),ssk=document.getElementById('pev-skew'),"
        + "muv=document.getElementById('pev-muv'),sgv=document.getElementById('pev-sgv'),kv=document.getElementById('pev-kv'),"
        + "rhv=document.getElementById('pev-rhv'),skv=document.getElementById('pev-skv'),"
        + "gBal=document.getElementById('pev-g-bal'),gCheb=document.getElementById('pev-g-cheb'),"
        + "gCov=document.getElementById('pev-g-cov'),gMom=document.getElementById('pev-g-mom'),"
        + "kband=document.getElementById('pev-kband'),masses=document.getElementById('pev-masses'),"
        + "beam=document.getElementById('pev-beam'),fulc=document.getElementById('pev-fulc'),cauchyP=document.getElementById('pev-cauchy-p'),"
        + "bEx2=document.getElementById('pev-bar-ex2'),bExSq=document.getElementById('pev-bar-exsq'),"
        + "bVar=document.getElementById('pev-bar-var'),bPort=document.getElementById('pev-bar-port'),"
        + "cTl=document.getElementById('pev-cheb-tl'),cTr=document.getElementById('pev-cheb-tr'),"
        + "cCv=document.getElementById('pev-cheb-curve'),cMu=document.getElementById('pev-cheb-mu'),"
        + "cKl=document.getElementById('pev-cheb-kl'),cKr=document.getElementById('pev-cheb-kr'),"
        + "cbAct=document.getElementById('pev-cb-act'),cbBnd=document.getElementById('pev-cb-bnd'),"
        + "ptsG=document.getElementById('pev-pts'),regL=document.getElementById('pev-reg'),"
        + "cvInd=document.getElementById('pev-cv-ind'),cvSum=document.getElementById('pev-cv-sum'),"
        + "momG=document.getElementById('pev-mom-bars'),skNdl=document.getElementById('pev-skew-needle'),"
        + "tit=document.getElementById('pev-title'),r1=document.getElementById('pev-r1'),r2=document.getElementById('pev-r2'),"
        + "ft=document.getElementById('pev-foot'),tg=document.getElementById('pev-tag'),"
        + "k1=document.getElementById('pev-k1'),k2=document.getElementById('pev-k2'),"
        + "k3=document.getElementById('pev-k3'),k4=document.getElementById('pev-k4'),"
        + "rst=document.getElementById('pev-reset');"
        + "var NS=(document.querySelector('svg')||{}).namespaceURI||'';"
        + "function mk(t,at){var e=document.createElementNS(NS,t);for(var k in at)e.setAttribute(k,String(at[k]));return e;}"
        + "function clr(g){while(g&&g.firstChild)g.removeChild(g.firstChild);}"
        + "function upd(){var md=_gs('pev-mode','discrete_balance'),ps=_gs('pev-preset','symmetric');"
        + "var mu=smu?+smu.value/10:0.0,sg=ssg?+ssg.value/10:1.0,ks=sk?+sk.value/10:2.0,"
        + "rh=srh?+srh.value/20:0.6,skw=ssk?+ssk.value/10:0.0;"
        + "if(muv)muv.textContent=mu.toFixed(1);if(sgv)sgv.textContent=sg.toFixed(1);"
        + "if(kv)kv.textContent=ks.toFixed(1);if(rhv)rhv.textContent=rh.toFixed(2);if(skv)skv.textContent=skw.toFixed(1);"
        + "var cauchy=ps==='cauchy_diverge',quad=ps==='quadratic_uncorr',cov=md==='covariance';"
        + "if(cauchy && md!=='variance_inertia' && md!=='discrete_balance'){md='discrete_balance';_ss('pev-mode',md);}"
        + "if(quad||ps==='portfolio_hedge'){md='covariance';cov=true;_ss('pev-mode',md);}"
        + "if(srh)srh.disabled=cauchy||quad||md==='chebyshev'||md==='moments';"
        + "if(ssk)ssk.disabled=cauchy||md==='chebyshev'||md==='covariance';"
        + "if(smu)smu.disabled=cov&&!cauchy;if(sk)sk.disabled=md==='covariance';"
        + "if(cov&&!cauchy&&muv)muv.textContent='0.0';"
        + "if(quad&&rhv)rhv.textContent='0.00';if(ps==='portfolio_hedge'&&rhv)rhv.textContent=(-Math.max(0.35,Math.abs(rh))).toFixed(2);"
        + "var note=document.getElementById('pev-cauchy-note');if(note)note.style.display=cauchy?'inline':'none';"
        + "if(cauchy){cov=false;if(gBal)gBal.style.display='inline';"
        + "[gCheb,gCov,gMom,masses,beam,fulc,bEx2,bExSq,bVar,bPort].forEach(function(e){if(e)e.style.display='none';});"
        + "var cp=['M44 264'];for(var j=0;j<=160;j++){var xj=(j-80)/10;"
        + "var yj=1/(Math.PI*sg*(1+Math.pow((xj-mu)/sg,2)));"
        + "cp.push('L'+(44+372*j/160).toFixed(1)+' '+(264-yj*240).toFixed(1));}cp.push('L416 264 Z');"
        + "if(cauchyP){cauchyP.setAttribute('d',cp.join(' '));cauchyP.style.display='inline';}"
        + "var xl=Math.max(-8,mu-ks*sg),xr=Math.min(8,mu+ks*sg);"
        + "if(kband){kband.setAttribute('x',(230+23.25*xl).toFixed(2));kband.setAttribute('width',((xr-xl)*23.25).toFixed(2));}"
        + "var mass=1-2*Math.atan(ks)/Math.PI;"
        + "var meter=document.getElementById('pev-cauchy-meter'),ratio=document.getElementById('pev-cauchy-tail');"
        + "if(ratio)ratio.textContent=(100*mass).toFixed(1)+'%';if(meter)meter.setAttribute('width',116*mass);"
        + "if(tit)tit.textContent='柯西分布：对称中心并不保证期望存在';"
        + "if(r1)r1.textContent='中位数 = '+mu.toFixed(1);if(r2)r2.textContent='尺度 = '+sg.toFixed(1);"
        + "if(ft)ft.textContent='阴影区间 μ ± '+ks.toFixed(1)+'σ，σ 表示尺度';"
        + "if(tg)tg.textContent='两侧尾部的绝对一阶矩发散，不能使用切比雪夫上界';"
        + "if(k1)k1.textContent='期望不存在';if(k2)k2.textContent='方差不存在';"
        + "if(k3)k3.textContent='区间外概率 '+mass.toFixed(3);"
        + "if(k4)k4.textContent='1 − 2 arctan(k) / π';return;}"
        + "if(cauchyP)cauchyP.style.display='none';"
        + "[masses,beam,fulc,bEx2,bExSq,bVar,bPort].forEach(function(e){if(e)e.style.display='inline';});"
        + "var effSkew=skw+(ps==='skew_right'?0.45:0);"
        + "if(effSkew>0.95)effSkew=0.95;if(effSkew<-0.95)effSkew=-0.95;"
        + "var effRho=ps==='quadratic_uncorr'?0.0:(ps==='portfolio_hedge'?-Math.max(0.35,Math.abs(rh)):rh);"
        + "var wRaw=[0.10-0.06*effSkew,0.20-0.08*effSkew,0.40,0.20+0.08*effSkew,0.10+0.06*effSkew];"
        + "var wSum=0;for(var i=0;i<5;i++){if(wRaw[i]<0.02)wRaw[i]=0.02;wSum+=wRaw[i];}"
        + "var pArr=[],xArr=[];for(var i=0;i<5;i++){pArr.push(wRaw[i]/wSum);xArr.push(mu+(i-2)*0.75*sg);}"
        + "var ex=0,ex2=0;for(var i=0;i<5;i++){ex+=xArr[i]*pArr[i];ex2+=xArr[i]*xArr[i]*pArr[i];}"
        + "var vr=Math.max(0.01,ex2-ex*ex),sd=Math.sqrt(vr),aTr=1+0.5*effRho;"
        + "var ex3=0,ex4=0,c3=0,c4=0;for(var i=0;i<5;i++){var d=xArr[i]-ex;ex3+=Math.pow(xArr[i],3)*pArr[i];ex4+=Math.pow(xArr[i],4)*pArr[i];c3+=d*d*d*pArr[i];c4+=Math.pow(d,4)*pArr[i];}"
        + "var gma1=c3/Math.pow(sd,3),kurt=c4/(vr*vr);"
        + "var chebB=1/(ks*ks),tailMass=0;for(var i=0;i<5;i++)if(Math.abs(xArr[i]-ex)>=ks*sd)tailMass+=pArr[i];"
        + "var covXY=effRho*vr,varSum=2*vr*(1+effRho),independent=2*vr;"
        + "if(gBal)gBal.style.display=(md==='discrete_balance'||md==='variance_inertia')?'inline':'none';"
        + "if(gCheb)gCheb.style.display=md==='chebyshev'?'inline':'none';"
        + "if(gCov)gCov.style.display=md==='covariance'?'inline':'none';"
        + "if(gMom)gMom.style.display=md==='moments'?'inline':'none';"
        + "var pxX=function(x){return Math.max(48,Math.min(410,230+x*24));};"
        + "if(md==='discrete_balance'||md==='variance_inertia'){"
        + "clr(masses);"
        + "var kL=Math.max(42,pxX(ex-ks*sd)),kR=Math.min(414,pxX(ex+ks*sd));"
        + "if(kband){kband.setAttribute('x',kL.toFixed(1));kband.setAttribute('width',Math.max(8,kR-kL).toFixed(1));}"
        + "for(var i=0;i<5;i++){var bx=pxX(xArr[i]),bh=pArr[i]*310;if(masses){masses.appendChild(mk('rect',{x:(bx-11).toFixed(1),y:(264-bh).toFixed(1),width:'22',height:Math.max(4,bh).toFixed(1),rx:'3',fill:i===2?'url(#pev-wash-a)':'url(#pev-wash-i)',stroke:'var(--info)','stroke-width':'1.4'}));masses.appendChild(mk('circle',{cx:bx.toFixed(1),cy:(264-bh-6).toFixed(1),r:'4',fill:'var(--accent)'}));}}"
        + "var fx=pxX(ex),tilt=Math.max(-14,Math.min(14,(ex-mu)*6));"
        + "if(beam){beam.setAttribute('y1',(274-tilt).toFixed(1));beam.setAttribute('y2',(274+tilt).toFixed(1));}"
        + "if(fulc)fulc.setAttribute('points',fx.toFixed(1)+',275 '+(fx-11).toFixed(1)+',298 '+(fx+11).toFixed(1)+',298');"
        + "var maxM=Math.max(0.5,ex2,vr*aTr*aTr,ex*ex),scH=function(v){return Math.min(165,Math.max(6,v/maxM*145));};"
        + "var h1=scH(ex2),h2=scH(ex*ex),h3=scH(md==='variance_inertia'?vr*aTr*aTr:vr);"
        + "if(bEx2){bEx2.setAttribute('y',(250-h1).toFixed(1));bEx2.setAttribute('height',h1.toFixed(1));}"
        + "if(bExSq){bExSq.setAttribute('y',(250-h2).toFixed(1));bExSq.setAttribute('height',h2.toFixed(1));}"
        + "if(bVar){bVar.setAttribute('y',(250-h3).toFixed(1));bVar.setAttribute('height',h3.toFixed(1));}"
        + "if(bPort)bPort.setAttribute('width',Math.max(8,Math.min(120,varSum/(4*vr+0.2)*120)).toFixed(1));"
        + "if(tit)tit.textContent='期望重心平衡与方差转动惯量';"
        + "if(r1)r1.textContent=md==='variance_inertia'?'线性变换 Y=aX+b':'二阶矩拆解';if(r2)r2.textContent=md==='variance_inertia'?('a²Var='+(aTr*aTr*vr).toFixed(2)):('Var='+vr.toFixed(2));"
        + "if(ft)ft.textContent='支点 μ='+ex.toFixed(2)+' | k='+ks.toFixed(1)+'σ 带宽';"
        + "}else if(md==='chebyshev'){"
        + "var xLo=mu-3.8*sg,xHi=mu+3.8*sg,pxC=function(x){return 48+(x-xLo)/(xHi-xLo)*362;};"
        + "var pdfC=function(x){var z=(x-mu)/sg;return Math.exp(-0.5*z*z)/(sg*Math.sqrt(2*Math.PI));};"
        + "var pMax=0,pts=[],tl=['M48 290'],tr=['M'+pxC(mu+ks*sg).toFixed(1)+' 290'],xs=[],ys=[],tot=0;"
        + "for(var i=0;i<=100;i++){var xv=xLo+(xHi-xLo)*i/100,yv=pdfC(xv);xs.push(xv);ys.push(yv);if(yv>pMax)pMax=yv;if(i>0)tot+=0.5*(ys[i-1]+yv)*(xv-xs[i-1]);}"
        + "var inside=0;for(var i=0;i<=120;i++){var z=i*ks/120,weight=(i===0||i===120)?1:(i%2===1?4:2);inside+=weight*Math.exp(-0.5*z*z);}"
        + "var tailC=1-2*ks*inside/(360*Math.sqrt(2*Math.PI));"
        + "var pyC=function(y){return 290-y/Math.max(0.05,pMax)*195;};"
        + "for(var i=0;i<=100;i++){var xx=pxC(xs[i]),yy=pyC(ys[i]);pts.push((i===0?'M':'L')+xx.toFixed(1)+' '+yy.toFixed(1));if(xs[i]<=mu-ks*sg)tl.push('L'+xx.toFixed(1)+' '+yy.toFixed(1));if(xs[i]>=mu+ks*sg)tr.push('L'+xx.toFixed(1)+' '+yy.toFixed(1));}"
        + "tl.push('L'+pxC(mu-ks*sg).toFixed(1)+' 290 Z');tr.push('L'+pxC(xHi).toFixed(1)+' 290 Z');"
        + "if(cCv)cCv.setAttribute('d',pts.join(' '));if(cTl)cTl.setAttribute('d',tl.join(' '));if(cTr)cTr.setAttribute('d',tr.join(' '));"
        + "var xKl=pxC(mu-ks*sg),xKr=pxC(mu+ks*sg),xMc=pxC(mu);"
        + "if(cMu){cMu.setAttribute('x1',xMc.toFixed(1));cMu.setAttribute('x2',xMc.toFixed(1));}"
        + "if(cKl){cKl.setAttribute('x1',xKl.toFixed(1));cKl.setAttribute('x2',xKl.toFixed(1));}"
        + "if(cKr){cKr.setAttribute('x1',xKr.toFixed(1));cKr.setAttribute('x2',xKr.toFixed(1));}"
        + "var hAct=Math.max(4,tailC*170),hBnd=Math.max(8,chebB*170);"
        + "if(cbAct){cbAct.setAttribute('y',(270-hAct).toFixed(1));cbAct.setAttribute('height',hAct.toFixed(1));}"
        + "if(cbBnd){cbBnd.setAttribute('y',(270-hBnd).toFixed(1));cbBnd.setAttribute('height',hBnd.toFixed(1));}"
        + "tailMass=tailC;"
        + "if(tit)tit.textContent='正态分布与切比雪夫上界 P(|X-μ|≥kσ) ≤ 1/k²';if(r1)r1.textContent='实际尾='+tailC.toFixed(3);if(r2)r2.textContent='上界='+chebB.toFixed(3);"
        + "if(ft)ft.textContent='μ±'+ks.toFixed(1)+'σ 尾部面积对比';"
        + "}else if(md==='covariance'){"
        + "vr=sg*sg;covXY=effRho*vr;independent=quad?vr+2*vr*vr:2*vr;varSum=independent+2*covXY;"
        + "clr(ptsG);var s=1337,rng=function(){s=(Math.imul(1664525,s)+1013904223)>>>0;return (s+0.5)/4294967296;};"
        + "var sxSum=0,sySum=0,sxx=0,sxy=0,xsP=[],ysP=[];"
        + "for(var i=0;i<36;i++){var u1=Math.max(1e-5,rng()),u2=rng(),z1=Math.sqrt(-2*Math.log(u1))*Math.cos(2*Math.PI*u2),z2=Math.sqrt(-2*Math.log(u1))*Math.sin(2*Math.PI*u2);"
        + "var pxV=z1*sg,pyV=quad?pxV*pxV:sg*(effRho*z1+Math.sqrt(1-effRho*effRho)*z2);"
        + "xsP.push(pxV);ysP.push(pyV);sxSum+=pxV;sySum+=pyV;}"
        + "var mxP=sxSum/36,myP=sySum/36,rx=0.01,ry=0.01;"
        + "for(var i=0;i<36;i++){rx=Math.max(rx,Math.abs(xsP[i]));ry=Math.max(ry,Math.abs(ysP[i]));"
        + "sxx+=(xsP[i]-mxP)*(xsP[i]-mxP);sxy+=(xsP[i]-mxP)*(ysP[i]-myP);}"
        + "var axisY=quad?282:174,scaleX=154/rx,scaleY=(quad?216:106)/ry;"
        + "var axis=document.getElementById('pev-cov-axis');if(axis){axis.setAttribute('y1',axisY);axis.setAttribute('y2',axisY);}"
        + "for(var i=0;i<36;i++){"
        + "var dx=222+xsP[i]*scaleX,dy=axisY-ysP[i]*scaleY;"
        + "if(ptsG)ptsG.appendChild(mk('circle',{cx:dx.toFixed(1),cy:dy.toFixed(1),r:'3.6',fill:ps==='quadratic_uncorr'?'var(--warn)':'var(--info)','fill-opacity':'0.85'}));}"
        + "if(regL){regL.style.display=quad?'none':'inline';"
        + "var slope=sxy/Math.max(1e-5,sxx),y0=myP-mxP*slope;"
        + "var extent=Math.min(rx,(ry-Math.abs(y0))/Math.max(Math.abs(slope),1e-6));"
        + "regL.setAttribute('x1',222-extent*scaleX);regL.setAttribute('x2',222+extent*scaleX);"
        + "regL.setAttribute('y1',axisY-(y0-slope*extent)*scaleY);regL.setAttribute('y2',axisY-(y0+slope*extent)*scaleY);}"
        + "var vScale=150/Math.max(independent,varSum),hInd=independent*vScale,hSum=varSum*vScale;"
        + "if(cvInd){cvInd.setAttribute('y',(260-hInd).toFixed(1));cvInd.setAttribute('height',hInd.toFixed(1));}"
        + "if(cvSum){cvSum.setAttribute('y',(260-hSum).toFixed(1));cvSum.setAttribute('height',hSum.toFixed(1));}"
        + "if(tit)tit.textContent=ps==='quadratic_uncorr'?'ρ=0 无线性相关但 Y=X² 相依':'协方差散点与组合方差 Var(X+Y)';"
        + "if(r1)r1.textContent='Cov='+covXY.toFixed(2);if(r2)r2.textContent='Var(X+Y)='+varSum.toFixed(2);"
        + "if(ft)ft.textContent='左柱为方差和，右柱为和的方差';"
        + "}else{"
        + "clr(momG);var rawM=[ex,ex2,ex3,ex4],cenM=[0,vr,c3,c4],mxM=1;for(var i=0;i<4;i++){mxM=Math.max(mxM,Math.abs(rawM[i]),Math.abs(cenM[i]));}"
        + "for(var i=0;i<4;i++){var x0=74+i*82,hA=Math.min(130,Math.abs(rawM[i])/mxM*120),hB=Math.min(130,Math.abs(cenM[i])/mxM*120);"
        + "var yA=rawM[i]>=0?210-hA:210,yB=cenM[i]>=0?210-hB:210;"
        + "if(momG){momG.appendChild(mk('rect',{x:x0,y:yA.toFixed(1),width:'24',height:Math.max(3,hA).toFixed(1),rx:'2',fill:'url(#pev-wash-i)',stroke:'var(--info)','stroke-width':'1.4'}));"
        + "momG.appendChild(mk('rect',{x:x0+28,y:yB.toFixed(1),width:'24',height:Math.max(3,hB).toFixed(1),rx:'2',fill:'url(#pev-wash-a)',stroke:'var(--accent)','stroke-width':'1.4'}));"
        + "var tx=mk('text',{x:x0+26,y:'232','text-anchor':'middle',class:'ts'});tx.textContent='k='+(i+1);momG.appendChild(tx);}}"
        + "var ang=Math.max(-1.2,Math.min(1.2,gma1*0.7));if(skNdl){skNdl.setAttribute('x2',(516+50*Math.sin(ang)).toFixed(1));skNdl.setAttribute('y2',(198-50*Math.cos(ang)).toFixed(1));}"
        + "if(tit)tit.textContent='k阶原点矩 A_k 与中心矩 B_k 对比';if(r1)r1.textContent='偏度 γ₁='+gma1.toFixed(2);if(r2)r2.textContent='峰度 κ='+kurt.toFixed(2);"
        + "if(ft)ft.textContent='蓝柱=原点矩 A_k | 橙柱=中心矩 B_k';"
        + "}"
        + "if(md==='chebyshev'){if(tg)tg.textContent='曲线来自正态分布，上界只需要有限的正方差';"
        + "if(k1)k1.textContent='期望 '+mu.toFixed(1);if(k2)k2.textContent='方差 '+(sg*sg).toFixed(2);"
        + "if(k3)k3.textContent='区间外概率 '+tailC.toFixed(3);if(k4)k4.textContent='上界 '+chebB.toFixed(3);return;}"
        + "if(cov){if(tg)tg.textContent=quad?'X 关于 0 对称，知道 X 就能确定 Y':'两变量等方差，相关系数 ρ = '+effRho.toFixed(2);"
        + "if(k1)k1.textContent='Var(X) = '+vr.toFixed(2);if(k2)k2.textContent='Var(Y) = '+(independent-vr).toFixed(2);"
        + "if(k3)k3.textContent='Cov = '+covXY.toFixed(2);if(k4)k4.textContent='Var(X+Y) = '+varSum.toFixed(2);return;}"
        + "if(tg)tg.textContent='方差等于二阶原点矩减去期望的平方';"
        + "if(k1)k1.textContent='期望 E(X) = '+ex.toFixed(2);"
        + "if(k2)k2.textContent='方差 Var(X) = '+vr.toFixed(2);"
        + "if(k3)k3.textContent='尾概率 '+tailMass.toFixed(3)+' ≤ 1/k²='+chebB.toFixed(3);"
        + "if(k4)k4.textContent='二阶原点矩 '+ex2.toFixed(2);}"
        + "_bs('pev-mode',function(){var ps=_gs('pev-preset','symmetric'),md=_gs('pev-mode','discrete_balance');"
        + "if((ps==='cauchy_diverge'&&md!=='discrete_balance'&&md!=='variance_inertia')||"
        + "((ps==='quadratic_uncorr'||ps==='portfolio_hedge')&&md!=='covariance'))_ss('pev-preset','symmetric');upd();});"
        + "_bs('pev-preset',upd);"
        + "[smu,ssg,sk,srh,ssk].forEach(function(el){if(el){el.addEventListener('input',upd);el.addEventListener('change',upd);}});"
        + f"if(rst)rst.addEventListener('click',function(){{_ss('pev-mode',{_js_str(mode)});_ss('pev-preset',{_js_str(preset)});"
        + f"if(smu)smu.value='{mu_i}';if(ssg)ssg.value='{sg_i}';if(sk)sk.value='{ks_i}';if(srh)srh.value='{rh_i}';if(ssk)ssk.value='{sk_i}';upd();}});"
        + "upd();})();"
    )
    return doc_fn(
        register="instrument",
        title="期望重心、方差惯量与协方差数字特征实验室",
        subtitle="联动力矩平衡、Var=E(X²)-[E(X)]²、柯西发散、切比雪夫上界与 ρ=0 二次相依",
        body_html=body,
        script_js=js,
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
            ("uniform", "均匀 U(0,θ)"),
        ],
        dist,
    )
    seg_bias = _seg_group(
        "pmm-bias",
        "选择纠偏与方差分母口径",
        [("unbiased", "无偏 n-1 / 纠偏"), ("biased", "有偏 MLE n")],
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
  <span class="lk-kpi" id="pmm-k1">θ̂_MLE = 2.00</span>
  <span class="lk-kpi" id="pmm-k2">θ̂_MoM = 2.00</span>
  <span class="lk-kpi" id="pmm-k3">试探斜率 ℓ'(θ) = 0.00</span>
  <span class="lk-kpi" id="pmm-k4">样本方差 S² = 1.00</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="极大似然、矩估计边界对比、MSE靶图与相合性交互仪">
      <title>极大似然估计、矩估计与点估计评价准则实验室</title>
      <desc>展示对数似然切线斜率、均匀分布边界极大值 max(Xi) 与 2X̄ 冲突、MSE=Var+Bias² 及 n-1 贝塞尔校正</desc>
      {_defs_4layer_extra("pmm", 640, 400, '<clipPath id="pmm-plot-clip"><rect x="24" y="20" width="592" height="332" rx="6"/></clipPath>')}
      <g clip-path="url(#pmm-plot-clip)">
        <g id="pmm-g-mle" data-s="1">
          <line x1="56" y1="296" x2="584" y2="296" stroke="var(--border-bright)" stroke-width="1.6" marker-end="url(#pmm-ah-t)"/>
          <line x1="66" y1="312" x2="66" y2="54" stroke="var(--border-bright)" stroke-width="1.6" marker-end="url(#pmm-ah-t)"/>
          <rect id="pmm-forbid" x="66" y="58" width="120" height="238" fill="url(#pmm-wash-r)" style="display:none"/>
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
          <rect x="76" y="218" width="488" height="96" rx="8" fill="var(--bg)" fill-opacity="0.72" stroke="var(--border-bright)" stroke-width="1.2"/>
          <rect id="pmm-bar-mom" x="180" y="236" width="180" height="22" rx="4" fill="url(#pmm-wash-i)" stroke="var(--info)" stroke-width="1.4"/>
          <rect id="pmm-bar-mle" x="180" y="272" width="210" height="22" rx="4" fill="url(#pmm-wash-a)" stroke="var(--accent)" stroke-width="1.4"/>
        </g>
        <g id="pmm-g-crit" style="display:none" data-s="2">
          <circle cx="190" cy="186" r="108" fill="none" stroke="var(--border-bright)" stroke-width="1.2"/>
          <circle cx="190" cy="186" r="72" fill="none" stroke="var(--border-bright)" stroke-width="1.2"/>
          <circle cx="190" cy="186" r="36" fill="url(#pmm-wash-o)" stroke="var(--ok)" stroke-width="1.4"/>
          <circle cx="190" cy="186" r="4.5" fill="var(--ok)"/>
          <g id="pmm-target-pts"></g>
          <rect x="348" y="88" width="250" height="220" rx="8" fill="var(--bg)" fill-opacity="0.72" stroke="var(--border-bright)" stroke-width="1.2"/>
          <g id="pmm-mse-bars"></g>
        </g>
        <g id="pmm-g-cons" style="display:none" data-s="3">
          <line x1="66" y1="292" x2="584" y2="292" stroke="var(--border-bright)" stroke-width="1.6" marker-end="url(#pmm-ah-t)"/>
          <line x1="66" y1="306" x2="66" y2="56" stroke="var(--border-bright)" stroke-width="1.6" marker-end="url(#pmm-ah-t)"/>
          <line id="pmm-cons-true" x1="66" y1="140" x2="580" y2="140" stroke="var(--ok)" stroke-dasharray="5 3" stroke-width="1.8"/>
          <path id="pmm-cons-mle" d="" fill="none" stroke="var(--accent)" stroke-width="2.4"/>
          <path id="pmm-cons-mom" d="" fill="none" stroke="var(--info)" stroke-dasharray="5 3" stroke-width="2"/>
          <path id="pmm-cons-x1" d="" fill="none" stroke="var(--risk)" stroke-opacity="0.7" stroke-width="1.5"/>
          <line id="pmm-cons-cur" x1="200" y1="62" x2="200" y2="292" stroke="var(--warn)" stroke-dasharray="3 3" stroke-width="1.6"/>
        </g>
      </g>
      <text class="th lk-halo" id="pmm-title" x="320" y="34" text-anchor="middle">对数似然函数 ℓ(θ) 与试探切线</text>
      <text class="ve-el lk-halo" id="pmm-sub" x="456" y="56" text-anchor="middle">θ̂<tspan dy="0.25em" font-size="0.72em">MLE</tspan><tspan dy="-0.25em"> = 2.00</tspan></text>
      <text class="ts lk-halo" id="pmm-btag" x="456" y="76" text-anchor="middle">无偏口径: S<tspan dy="-0.35em" font-size="0.72em">2</tspan><tspan dy="0.35em"> (n-1)</tspan></text>
      <text class="ts lk-halo" id="pmm-foot" x="320" y="334" text-anchor="middle">真值 θ=2.0 | 试探 θ<tspan dy="0.25em" font-size="0.72em">try</tspan><tspan dy="-0.25em">=1.5</tspan></text>
      <text class="ts lk-halo" id="pmm-tag" x="320" y="376" text-anchor="middle">U(0,θ): 边界 max(Xi) vs 2X̄</text>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>极大似然估计（MLE）寻找使已观测样本<strong>出现概率最大</strong>的参数值；当支集边界依赖参数（如 <i>U</i>(0, <i>&theta;</i>)）时，极大值落在边界 <strong>max(<i>X</i><sub>i</sub>)</strong> 处而非导数为零的驻点。</figcaption>
  <ol class="ve-cap">
    <li>矩估计 2<i>X&#772;</i> 在均匀分布 <i>U</i>(0, <i>&theta;</i>) 中可能出现 2<i>X&#772;</i> &lt; max(<i>X</i><sub>i</sub>) 的不可行解，而 MLE 始终落在可行域边界 max(<i>X</i><sub>i</sub>)。</li>
    <li>均方误差分解 MSE = Var + Bias<sup>2</sup>：<i>U</i>(0, <i>&theta;</i>) 纠偏 MLE ((<i>n</i>+1)/<i>n</i>)max(<i>X</i><sub>i</sub>) 方差为 <i>O</i>(<i>n</i><sup>&minus;2</sup>)，远优于 2<i>X&#772;</i> 的 <i>O</i>(<i>n</i><sup>&minus;1</sup>)。</li>
    <li>样本均值 <i>X&#772;</i> 与 <i>S</i><sup>2</sup>（分母 <i>n</i>&minus;1）均具相合性，而单点估计 <i>X</i><sub>1</sub> 虽无偏但方差不趋于零，故不相合。</li>
  </ol>
</figure>"""
    js = (
        "(function(){"
        + _JS_SEG_HELPER
        + "var stt=document.getElementById('pmm-ttrue'),str=document.getElementById('pmm-ttry'),sn=document.getElementById('pmm-n'),"
        + "ttv=document.getElementById('pmm-ttv'),tryv=document.getElementById('pmm-tryv'),nv=document.getElementById('pmm-nv'),"
        + "gMle=document.getElementById('pmm-g-mle'),gCmp=document.getElementById('pmm-g-cmp'),"
        + "gCrit=document.getElementById('pmm-g-crit'),gCons=document.getElementById('pmm-g-cons'),"
        + "forb=document.getElementById('pmm-forbid'),llC=document.getElementById('pmm-ll-curve'),tanL=document.getElementById('pmm-tan'),"
        + "lTrue=document.getElementById('pmm-line-true'),lMle=document.getElementById('pmm-line-mle'),"
        + "dMle=document.getElementById('pmm-dot-mle'),dTry=document.getElementById('pmm-dot-try'),"
        + "dotsG=document.getElementById('pmm-dots-samp'),pTrue=document.getElementById('pmm-pin-true'),"
        + "pMom=document.getElementById('pmm-pin-mom'),pMle=document.getElementById('pmm-pin-mle'),pDeb=document.getElementById('pmm-pin-deb'),"
        + "bMom=document.getElementById('pmm-bar-mom'),bMle=document.getElementById('pmm-bar-mle'),"
        + "tgtG=document.getElementById('pmm-target-pts'),mseG=document.getElementById('pmm-mse-bars'),"
        + "cTrue=document.getElementById('pmm-cons-true'),cMle=document.getElementById('pmm-cons-mle'),"
        + "cMom=document.getElementById('pmm-cons-mom'),cX1=document.getElementById('pmm-cons-x1'),cCur=document.getElementById('pmm-cons-cur'),"
        + "tit=document.getElementById('pmm-title'),sub=document.getElementById('pmm-sub'),"
        + "btag=document.getElementById('pmm-btag'),ft=document.getElementById('pmm-foot'),tg=document.getElementById('pmm-tag'),"
        + "k1=document.getElementById('pmm-k1'),k2=document.getElementById('pmm-k2'),"
        + "k3=document.getElementById('pmm-k3'),k4=document.getElementById('pmm-k4'),"
        + "rst=document.getElementById('pmm-reset');"
        + "var NS=(document.querySelector('svg')||{}).namespaceURI||'';"
        + "function mk(t,at){var e=document.createElementNS(NS,t);for(var k in at)e.setAttribute(k,String(at[k]));return e;}"
        + "function clr(g){while(g&&g.firstChild)g.removeChild(g.firstChild);}"
        + "function genSample(ds,th,nMax){var s=202612+Math.round(th*100)*37+(ds.charCodeAt(0)*97);"
        + "var rng=function(){s=(Math.imul(1664525,s)+1013904223)>>>0;return (s+0.5)/4294967296;};"
        + "var arr=[];for(var i=0;i<nMax;i++){var u=rng();if(ds==='bernoulli'){var p=Math.max(0.1,Math.min(0.9,th/5.5));arr.push(u<p?1:0);}"
        + "else if(ds==='poisson'){var L=Math.exp(-Math.min(6,th)),k=0,pr=1;do{k++;pr*=rng();}while(pr>L&&k<24);arr.push(k-1);}"
        + "else if(ds==='normal'){var u2=rng(),z=Math.sqrt(-2*Math.log(Math.max(1e-6,u)))*Math.cos(2*Math.PI*u2);arr.push(th+0.85*z);}"
        + "else if(ds==='exponential'){arr.push(-Math.log(Math.max(1e-6,1-u))/Math.max(0.15,th));}"
        + "else{arr.push(u*th);}}return arr;}"
        + "function stats(arr,k,ds){var sum=0,mx=-1e9;for(var i=0;i<k;i++){sum+=arr[i];if(arr[i]>mx)mx=arr[i];}"
        + "var xb=sum/k,ss=0;for(var i=0;i<k;i++)ss+=(arr[i]-xb)*(arr[i]-xb);"
        + "var s2u=k>1?ss/(k-1):ss,s2b=ss/k,mle=xb,mom=xb,deb=xb;"
        + "if(ds==='exponential'){mle=1/Math.max(0.05,xb);mom=mle;deb=k>1?(k-1)/k*mle:mle;}"
        + "else if(ds==='uniform'){mle=mx;mom=2*xb;deb=(k+1)/k*mx;}"
        + "return{xb:xb,mx:mx,s2u:s2u,s2b:s2b,mle:mle,mom:mom,deb:deb};}"
        + "function upd(){var md=_gs('pmm-mode','mle_curve'),ds=_gs('pmm-dist','normal'),bs=_gs('pmm-bias','unbiased');"
        + "var thT=stt?+stt.value/10:2.0,thR=str?+str.value/10:1.5,n=sn?+sn.value:20;"
        + "if(ttv)ttv.textContent=thT.toFixed(1);if(tryv)tryv.textContent=thR.toFixed(1);if(nv)nv.textContent=String(n);"
        + "var samp=genSample(ds,thT,100),st=stats(samp,n,ds);"
        + "var trueShow=ds==='bernoulli'?Math.max(0.1,Math.min(0.9,thT/5.5)):thT;"
        + "var tryShow=ds==='bernoulli'?Math.max(0.08,Math.min(0.92,thR/5.5)):thR;"
        + "var s2Show=(bs==='unbiased'?st.s2u:st.s2b);"
        + "var estMain=(ds==='uniform'&&bs==='unbiased')?st.deb:st.mle;"
        + "var llFn=function(t){if(ds==='bernoulli'){var p=Math.max(0.02,Math.min(0.98,t));return n*st.xb*Math.log(p)+n*(1-st.xb)*Math.log(1-p);}"
        + "if(ds==='poisson'){var lm=Math.max(0.1,t);return n*st.xb*Math.log(lm)-n*lm;}"
        + "if(ds==='normal'){var s2=0;for(var i=0;i<n;i++)s2+=(samp[i]-t)*(samp[i]-t);return -0.5*s2;}"
        + "if(ds==='exponential'){var lm2=Math.max(0.1,t);return n*Math.log(lm2)-lm2*n*st.xb;}"
        + "return t<st.mx?-1e6:-n*Math.log(Math.max(0.1,t));};"
        + "var dllFn=function(t){if(ds==='bernoulli'){var p=Math.max(0.02,Math.min(0.98,t));return n*(st.xb/p-(1-st.xb)/(1-p));}"
        + "if(ds==='poisson')return n*(st.xb/Math.max(0.1,t)-1);"
        + "if(ds==='normal')return n*(st.xb-t);"
        + "if(ds==='exponential')return n*(1/Math.max(0.1,t)-st.xb);"
        + "return t<st.mx?0:(-n/Math.max(0.1,t));};"
        + "var slopeTry=dllFn(tryShow);"
        + "if(gMle)gMle.style.display=md==='mle_curve'?'inline':'none';"
        + "if(gCmp)gCmp.style.display=md==='mom_vs_mle'?'inline':'none';"
        + "if(gCrit)gCrit.style.display=md==='criteria_target'?'inline':'none';"
        + "if(gCons)gCons.style.display=md==='consistency'?'inline':'none';"
        + "var xMin=(ds==='bernoulli'?0.05:0.2),xMax=(ds==='bernoulli'?0.95:5.4);"
        + "var px=function(x){return 84+(x-xMin)/(xMax-xMin)*472;};"
        + "if(md==='mle_curve'){"
        + "var xs=[],ys=[],yMax=-1e9,yMin=1e9;for(var i=0;i<=96;i++){var xv=xMin+(xMax-xMin)*i/96;"
        + "if(ds==='uniform'&&xv<st.mx)continue;var yv=llFn(xv);xs.push(xv);ys.push(yv);if(yv>yMax)yMax=yv;if(yv<yMin)yMin=yv;}"
        + "var span=Math.max(0.5,yMax-yMin),py=function(y){return 280-(y-yMin)/span*170;};"
        + "var pts=[];for(var i=0;i<xs.length;i++)pts.push((i===0?'M':'L')+px(xs[i]).toFixed(1)+' '+py(ys[i]).toFixed(1));"
        + "if(llC)llC.setAttribute('d',pts.join(' '));"
        + "if(forb){if(ds==='uniform'){forb.style.display='inline';forb.setAttribute('width',Math.max(6,px(st.mx)-66).toFixed(1));}else forb.style.display='none';}"
        + "var mleCl=Math.max(xMin,Math.min(xMax,st.mle)),tryCl=Math.max(xMin,Math.min(xMax,tryShow));"
        + "var yMle=py(llFn(mleCl)),yTry=(ds==='uniform'&&tryCl<st.mx)?284:py(llFn(tryCl));"
        + "var dxSpan=(xMax-xMin)*0.12,dyPx=-slopeTry*dxSpan/span*190,dxPx=dxSpan/(xMax-xMin)*472;"
        + "var clampDy=Math.max(-90,Math.min(90,dyPx));"
        + "if(tanL){tanL.setAttribute('x1',Math.max(66,px(tryCl)-dxPx).toFixed(1));tanL.setAttribute('x2',Math.min(580,px(tryCl)+dxPx).toFixed(1));"
        + "tanL.setAttribute('y1',Math.max(54,Math.min(296,yTry-clampDy)).toFixed(1));tanL.setAttribute('y2',Math.max(54,Math.min(296,yTry+clampDy)).toFixed(1));}"
        + "if(lTrue){lTrue.setAttribute('x1',px(trueShow).toFixed(1));lTrue.setAttribute('x2',px(trueShow).toFixed(1));}"
        + "if(lMle){lMle.setAttribute('x1',px(mleCl).toFixed(1));lMle.setAttribute('x2',px(mleCl).toFixed(1));}"
        + "if(dMle){dMle.setAttribute('cx',px(mleCl).toFixed(1));dMle.setAttribute('cy',Math.max(58,Math.min(292,yMle)).toFixed(1));}"
        + "if(dTry){dTry.setAttribute('cx',px(tryCl).toFixed(1));dTry.setAttribute('cy',Math.max(58,Math.min(292,yTry)).toFixed(1));}"
        + "if(tit)tit.textContent=ds==='uniform'?'U(0,θ) 边界似然峰值 max(Xi)':'对数似然函数 ℓ(θ) 与试探切线';"
        + "}else if(md==='mom_vs_mle'){"
        + "clr(dotsG);var sMax=ds==='bernoulli'?1.2:Math.max(xMax,st.mx+0.4,st.mom+0.4);"
        + "var pxS=function(v){return 78+Math.max(0,Math.min(1,v/sMax))*484;};"
        + "for(var i=0;i<Math.min(n,45);i++){var cy=168-((i%5)*14);if(dotsG)dotsG.appendChild(mk('circle',{cx:pxS(samp[i]).toFixed(1),cy:cy,r:'3.6',fill:'var(--text-2)','fill-opacity':'0.75'}));}"
        + "if(pTrue){pTrue.setAttribute('x1',pxS(trueShow).toFixed(1));pTrue.setAttribute('x2',pxS(trueShow).toFixed(1));}"
        + "if(pMom){pMom.setAttribute('x1',pxS(st.mom).toFixed(1));pMom.setAttribute('x2',pxS(st.mom).toFixed(1));}"
        + "if(pMle){pMle.setAttribute('x1',pxS(st.mle).toFixed(1));pMle.setAttribute('x2',pxS(st.mle).toFixed(1));}"
        + "if(pDeb){pDeb.style.display=ds==='uniform'?'inline':'none';pDeb.setAttribute('x1',pxS(st.deb).toFixed(1));pDeb.setAttribute('x2',pxS(st.deb).toFixed(1));}"
        + "if(bMom)bMom.setAttribute('width',Math.max(10,Math.min(340,st.mom/sMax*340)).toFixed(1));"
        + "if(bMle)bMle.setAttribute('width',Math.max(10,Math.min(340,estMain/sMax*340)).toFixed(1));"
        + "if(tit)tit.textContent=(ds==='uniform'&&st.mom<st.mx)?'警告: 2X̄ < max(Xi) MoM不可行!':'矩估计 MoM 与极大似然 MLE 对比';"
        + "}else if(md==='criteria_target'){"
        + "clr(tgtG);clr(mseG);var sT=2026+n*19+Math.round(thT*10)*7,rT=function(){sT=(Math.imul(1664525,sT)+1013904223)>>>0;return (sT+0.5)/4294967296;};"
        + "var seA=(ds==='uniform'?thT/Math.sqrt(12*n):(ds==='exponential'?thT/Math.sqrt(n):0.9/Math.sqrt(n)));"
        + "var seB=(ds==='uniform'?thT/(n+1):0.9),biasB=(bs==='biased'?(ds==='uniform'?-thT/(n+1):-0.22):0.0);"
        + "var biasA=bs==='biased'&&ds==='uniform'?-thT/(n+1):0;"
        + "for(var i=0;i<14;i++){var a1=rT()*2*Math.PI,rad1=Math.min(92,rT()*seA*95),dx1=190+biasA*60+rad1*Math.cos(a1),dy1=186+rad1*Math.sin(a1);"
        + "var rad2=Math.min(92,rT()*seB*42),dx2=190+biasB*60+rad2*Math.cos(a1+1),dy2=186+rad2*Math.sin(a1+1);"
        + "if(tgtG){tgtG.appendChild(mk('circle',{cx:dx1.toFixed(1),cy:dy1.toFixed(1),r:'3.6',fill:'var(--accent)'}));tgtG.appendChild(mk('circle',{cx:dx2.toFixed(1),cy:dy2.toFixed(1),r:'3.2',fill:'var(--info)','fill-opacity':'0.75'}));}}"
        + "var mse1=seA*seA+biasA*biasA,mse2=seB*seB+biasB*biasB,mxMse=Math.max(0.05,mse1,mse2);"
        + "var bars=[{lb:'有效/纠偏',v:seA*seA,b:biasA*biasA,c:'var(--accent)'},{lb:'对比/X₁',v:seB*seB,b:biasB*biasB,c:'var(--info)'}];"
        + "for(var i=0;i<2;i++){var bx=390+i*92,hV=Math.min(150,bars[i].v/mxMse*130),hB=Math.min(60,bars[i].b/mxMse*130);"
        + "if(mseG){mseG.appendChild(mk('rect',{x:bx,y:(270-hV).toFixed(1),width:'42',height:Math.max(4,hV).toFixed(1),fill:bars[i].c,'fill-opacity':'0.8'}));"
        + "if(hB>1)mseG.appendChild(mk('rect',{x:bx,y:(270-hV-hB).toFixed(1),width:'42',height:hB.toFixed(1),fill:'var(--risk)'}));"
        + "var tx=mk('text',{x:bx+21,y:'292','text-anchor':'middle',class:'ts'});tx.textContent=bars[i].lb;mseG.appendChild(tx);}}"
        + "if(tit)tit.textContent='MSE = Var + Bias² 靶心与偏差权衡';"
        + "}else{"
        + "var ySc=Math.max(2.5,trueShow*1.7),pxK=function(k){return 66+(k-5)/95*508;},pyK=function(v){return Math.max(60,Math.min(288,292-v/ySc*210));};"
        + "if(cTrue){var yt=pyK(trueShow);cTrue.setAttribute('y1',yt.toFixed(1));cTrue.setAttribute('y2',yt.toFixed(1));}"
        + "var pM=[],pO=[],p1=[];for(var k=5;k<=100;k+=2){var stK=stats(samp,k,ds),eK=(ds==='uniform'&&bs==='unbiased')?stK.deb:stK.mle;"
        + "pM.push((k===5?'M':'L')+pxK(k).toFixed(1)+' '+pyK(eK).toFixed(1));"
        + "pO.push((k===5?'M':'L')+pxK(k).toFixed(1)+' '+pyK(stK.mom).toFixed(1));"
        + "p1.push((k===5?'M':'L')+pxK(k).toFixed(1)+' '+pyK(ds==='uniform'?2*samp[0]:samp[0]).toFixed(1));}"
        + "if(cMle)cMle.setAttribute('d',pM.join(' '));if(cMom)cMom.setAttribute('d',pO.join(' '));if(cX1)cX1.setAttribute('d',p1.join(' '));"
        + "if(cCur){cCur.setAttribute('x1',pxK(n).toFixed(1));cCur.setAttribute('x2',pxK(n).toFixed(1));}"
        + "if(tit)tit.textContent='相合性 θ̂_n→θ 与 (n-1)/n 校正';}"
        + "var bLabel=bs==='unbiased'?('无偏 S²='+s2Show.toFixed(2)+' (n-1)'):('有偏 Sn²='+s2Show.toFixed(2)+' (n)');"
        + "var bShort=bs==='unbiased'?('无偏 S²='+s2Show.toFixed(2)):('有偏 Sn²='+s2Show.toFixed(2));"
        + "if(ds==='uniform'){bLabel=bs==='unbiased'?('纠偏 (n+1)/n·max='+st.deb.toFixed(2)):('有偏 max(Xi)='+st.mle.toFixed(2));"
        + "bShort=bs==='unbiased'?('纠偏 max·(n+1)/n='+st.deb.toFixed(2)):('边界 max='+st.mle.toFixed(2));}"
        + "if(sub)sub.textContent='MLE='+estMain.toFixed(2)+' | MoM='+st.mom.toFixed(2);"
        + "if(btag)btag.textContent=bShort;"
        + "if(ft)ft.textContent='真值='+trueShow.toFixed(2)+' | 试探='+tryShow.toFixed(2)+' | n='+n;"
        + 'if(tg)tg.textContent=ds==="uniform"?((st.mom<st.mx)?"2X̄<max(Xi) MoM不可行!":"U(0,θ): max(Xi) vs 2X̄"):("斜率 ℓ\'="+slopeTry.toFixed(2)+" | n="+n);'
        + "if(k1)k1.textContent='θ̂_MLE = '+estMain.toFixed(2);"
        + "if(k2)k2.textContent='θ̂_MoM = '+st.mom.toFixed(2)+(ds==='uniform'&&st.mom<st.mx?' (不可行)':'');"
        + 'if(k3)k3.textContent="试探斜率 ℓ\'(θ) = "+slopeTry.toFixed(2);'
        + "if(k4)k4.textContent=bLabel;}"
        + "_bs('pmm-mode',upd);_bs('pmm-dist',upd);_bs('pmm-bias',upd);"
        + "[stt,str,sn].forEach(function(el){if(el){el.addEventListener('input',upd);el.addEventListener('change',upd);}});"
        + f"if(rst)rst.addEventListener('click',function(){{_ss('pmm-mode',{_js_str(mode)});_ss('pmm-dist',{_js_str(dist)});_ss('pmm-bias',{_js_str(bias)});"
        + f"if(stt)stt.value='{tt_i}';if(str)str.value='{tr_i}';if(sn)sn.value='{n_v}';upd();}});"
        + "upd();})();"
    )
    return doc_fn(
        register="instrument",
        title="极大似然估计、矩估计与点估计评价准则实验室",
        subtitle="联动对数似然斜率、U(0,θ) 边界极大值与 2X̄ 冲突、MSE 靶图及 n-1 贝塞尔校正",
        body_html=body,
        script_js=js,
    )


# ── 3. prob_anova_regression_ols_v1 (u_prob.u11) ─────────────────────────────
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

    seg_mode = _seg_group(
        "par-mode",
        "选择回归分析与单因素方差分析模式",
        [
            ("ols_residuals", "OLS 残差与正规方程"),
            ("r2_decomp", "SST=SSR+SSE 分解"),
            ("leverage", "高杠杆与预测带"),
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
            ("anova_equal_means", "H₀等均值"),
        ],
        preset,
    )
    body = f"""<section class="ctrl-bar">
  {seg_mode}
  {seg_preset}
  {_slider("par-slope", "试探斜率 <i>&beta;</i><sub>1</sub>", "par-slv", f"{slope_v:.1f}", -20, 20, sl_i, "调整试探回归斜率")}
  {_slider("par-intercept", "试探截距 <i>&beta;</i><sub>0</sub>", "par-inv", f"{inter_v:.1f}", -20, 20, in_i, "调整试探回归截距")}
  {_slider("par-noise", "误差噪声 <i>&sigma;</i>", "par-nsv", f"{noise_v:.1f}", 1, 20, ns_i, "调整随机误差尺度")}
  {_slider("par-gap", "组间差距 <i>&Delta;&mu;</i>", "par-gpv", f"{gap_v:.1f}", 0, 30, gp_i, "调整 ANOVA 组间差距")}
  {_slider("par-outy", "杠杆点 <i>y</i><sub>out</sub>", "par-oyv", f"{outy_v:.1f}", -30, 30, oy_i, "调整高杠杆异常点偏移")}
  {_slider("par-alpha", "显著性 <i>&alpha;</i>", "par-alv", f"{alpha_v}%", 1, 10, alpha_v, "调整显著性水平 alpha 百分比")}
  <button type="button" id="par-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <span class="lk-kpi" id="par-k1">OLS: ŷ = 0.50 + 0.80x</span>
  <span class="lk-kpi" id="par-k2">SST=0.0 | SSR=0.0 | SSE=0.0</span>
  <span class="lk-kpi" id="par-k3">R² = 0.900 | Σe_i = 0.000</span>
  <span class="lk-kpi" id="par-k4">ANOVA F = 0.00 (F_α=3.68)</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="最小二乘残差平方和、SST=SSR+SSE正交分解、预测带与单因素ANOVA交互仪">
      <title>一元线性回归 OLS 与单因素方差分析实验室</title>
      <desc>展示最小二乘回归线与试探线对比、SST=SSR+SSE、高杠杆点双曲线预测区间及三组 ANOVA 右尾 F 检验</desc>
      {_defs_4layer_extra("par", 640, 400, '<clipPath id="par-plot-clip"><rect x="24" y="20" width="592" height="332" rx="6"/></clipPath>')}
      <g clip-path="url(#par-plot-clip)">
        <g id="par-g-reg" data-s="1">
          <line x1="48" y1="196" x2="404" y2="196" stroke="var(--border)" stroke-width="1.2"/>
          <line x1="216" y1="54" x2="216" y2="318" stroke="var(--border)" stroke-width="1.2"/>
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
          <rect id="par-sse-try" x="444" y="274" width="132" height="12" rx="3" fill="url(#par-wash-a)" stroke="var(--warn)" stroke-width="1.2"/>
        </g>
        <g id="par-g-anova" style="display:none" data-s="2">
          <line x1="48" y1="296" x2="340" y2="296" stroke="var(--border-bright)" stroke-width="1.4"/>
          <line id="par-grand-mean" x1="56" y1="184" x2="332" y2="184" stroke="var(--text-2)" stroke-dasharray="5 3" stroke-width="1.6"/>
          <g id="par-anova-pts"></g>
          <rect x="358" y="58" width="244" height="248" rx="8" fill="var(--bg)" fill-opacity="0.72" stroke="var(--border-bright)" stroke-width="1.2"/>
          <line x1="376" y1="264" x2="586" y2="264" stroke="var(--border-bright)" stroke-width="1.4"/>
          <path id="par-f-tail" d="" fill="url(#par-wash-r)" stroke="none"/>
          <path id="par-f-curve" d="" fill="none" stroke="var(--info)" stroke-width="2.4"/>
          <line id="par-f-crit" x1="490" y1="118" x2="490" y2="264" stroke="var(--risk)" stroke-dasharray="4 3" stroke-width="1.8"/>
          <line id="par-f-obs" x1="530" y1="118" x2="530" y2="264" stroke="var(--accent)" stroke-width="2.2"/>
        </g>
      </g>
      <text class="th lk-halo" id="par-title" x="320" y="34" text-anchor="middle">最小二乘 OLS 残差与正规方程</text>
      <text class="ve-el lk-halo" id="par-r1" x="512" y="74" text-anchor="middle">SST = SSR + SSE</text>
      <text class="ts lk-halo" id="par-r2" x="512" y="96" text-anchor="middle">R<tspan dy="-0.35em" font-size="0.72em">2</tspan><tspan dy="0.35em">=0.90 | σ̂</tspan><tspan dy="-0.35em" font-size="0.72em">2</tspan><tspan dy="0.35em">=0.25</tspan></text>
      <text class="ts lk-halo" id="par-foot" x="220" y="336" text-anchor="middle">Σe<tspan dy="0.25em" font-size="0.72em">i</tspan><tspan dy="-0.25em">=0.000 | Σx</tspan><tspan dy="0.25em" font-size="0.72em">i</tspan><tspan dy="-0.25em">·e</tspan><tspan dy="0.25em" font-size="0.72em">i</tspan><tspan dy="-0.25em">=0.000</tspan></text>
      <text class="ts lk-halo" id="par-tag" x="320" y="376" text-anchor="middle">ANOVA F=0.00 vs F<tspan dy="0.25em" font-size="0.72em">α</tspan><tspan dy="-0.25em">=3.68</tspan></text>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>最小二乘直线恒过样本重心 (<i>x&#772;</i>, <i>y&#772;</i>)，且满足正交性 <strong>&Sigma;<i>e</i><sub>i</sub> = 0, &Sigma;<i>x</i><sub>i</sub><i>e</i><sub>i</sub> = 0</strong> 与 <strong>SST = SSR + SSE</strong>；单因素方差分析仅采用右尾 <i>F</i> &gt; <i>F</i><sub>&alpha;</sub> 拒绝 <i>H</i><sub>0</sub>。</figcaption>
  <ol class="ve-cap">
    <li>任意偏离 OLS 斜率/截距的试探直线（虚线）必使残差平方和 SSE 严格增大，且非线性预设提示须检查残差图而非盲信高 <i>R</i><sup>2</sup>。</li>
    <li>远离均值 <i>x&#772;</i> 的高杠杆点（最右端）对斜率具有强拉拽力，并使预测区间呈双曲线向外张开。</li>
    <li>单因素 ANOVA 中组间均方 MS<sub>B</sub> = SS<sub>B</sub>/(<i>r</i>&minus;1) 含效应与误差，仅当 MS<sub>B</sub> 显著大于 MS<sub>W</sub> 时右尾拒绝 <i>H</i><sub>0</sub>。</li>
  </ol>
</figure>"""
    js = (
        "(function(){"
        + _JS_SEG_HELPER
        + "var ssl=document.getElementById('par-slope'),sin=document.getElementById('par-intercept'),"
        + "sns=document.getElementById('par-noise'),sgp=document.getElementById('par-gap'),"
        + "soy=document.getElementById('par-outy'),sal=document.getElementById('par-alpha'),"
        + "slv=document.getElementById('par-slv'),inv=document.getElementById('par-inv'),"
        + "nsv=document.getElementById('par-nsv'),gpv=document.getElementById('par-gpv'),"
        + "oyv=document.getElementById('par-oyv'),alv=document.getElementById('par-alv'),"
        + "gReg=document.getElementById('par-g-reg'),gAnv=document.getElementById('par-g-anova'),"
        + "band=document.getElementById('par-band'),bandL=document.getElementById('par-band-lo'),bandH=document.getElementById('par-band-hi'),"
        + "resids=document.getElementById('par-resids'),tryL=document.getElementById('par-try-line'),olsL=document.getElementById('par-ols-line'),"
        + "ptsG=document.getElementById('par-pts'),mDot=document.getElementById('par-mean-dot'),"
        + "bSst=document.getElementById('par-bar-sst'),bSsr=document.getElementById('par-bar-ssr'),"
        + "bSse=document.getElementById('par-bar-sse'),bTry=document.getElementById('par-sse-try'),"
        + "gmL=document.getElementById('par-grand-mean'),anvPts=document.getElementById('par-anova-pts'),"
        + "fTail=document.getElementById('par-f-tail'),fCv=document.getElementById('par-f-curve'),"
        + "fCrit=document.getElementById('par-f-crit'),fObs=document.getElementById('par-f-obs'),"
        + "tit=document.getElementById('par-title'),r1=document.getElementById('par-r1'),r2=document.getElementById('par-r2'),"
        + "ft=document.getElementById('par-foot'),tg=document.getElementById('par-tag'),"
        + "k1=document.getElementById('par-k1'),k2=document.getElementById('par-k2'),"
        + "k3=document.getElementById('par-k3'),k4=document.getElementById('par-k4'),"
        + "rst=document.getElementById('par-reset');"
        + "var NS=(document.querySelector('svg')||{}).namespaceURI||'';"
        + "function mk(t,at){var e=document.createElementNS(NS,t);for(var k in at)e.setAttribute(k,String(at[k]));return e;}"
        + "function clr(g){while(g&&g.firstChild)g.removeChild(g.firstChild);}"
        + "function normInv(p){var a1=-39.696830,a2=220.946098,a3=-275.928510,a4=138.357751,a5=-30.664798,a6=2.506628;"
        + "var b1=-54.476098,b2=161.585836,b3=-155.698979,b4=66.801311,b5=-13.280681;"
        + "var q=p-0.5,r=q*q;return (((((a1*r+a2)*r+a3)*r+a4)*r+a5)*r+a6)*q/(((((b1*r+b2)*r+b3)*r+b4)*r+b5)*r+1);}"
        + "function tCrit(al,df){var z=normInv(1-al/2),z3=z*z*z,z5=z3*z*z;return z+(z3+z)/(4*df)+(5*z5+16*z3+3*z)/(96*df*df);}"
        + "var EPS=[-0.72,0.58,-0.41,0.85,-0.63,0.29,0.74,-0.88,0.44,-0.32,0.67,-0.51,0.36,-0.25];"
        + "var AEPS=[-0.85,0.62,-0.30,0.75,-0.52,0.30,0.70,-0.65,0.42,-0.48,0.68,-0.67,-0.55,0.82,-0.40,0.58,-0.72,0.27];"
        + "function upd(){var md=_gs('par-mode','ols_residuals'),ps=_gs('par-preset','linear_clean');"
        + "var sl=ssl?+ssl.value/10:0.8,ic=sin?+sin.value/10:0.5,ns=sns?+sns.value/10:0.5,"
        + "gp=sgp?+sgp.value/10:1.2,oy=soy?+soy.value/10:0.0,alP=sal?+sal.value:5;"
        + "if(slv)slv.textContent=sl.toFixed(1);if(inv)inv.textContent=ic.toFixed(1);"
        + "if(nsv)nsv.textContent=ns.toFixed(1);if(gpv)gpv.textContent=gp.toFixed(1);"
        + "if(oyv)oyv.textContent=oy.toFixed(1);if(alv)alv.textContent=String(alP)+'%';"
        + "var al=alP/100,n=14,xs=[],ys=[],sx=0,sy=0;"
        + "var nsMult=ps==='noisy'?1.7:(ps==='linear_clean'?0.65:1.0);"
        + "for(var i=0;i<n;i++){var xv=(i<13)?(-2.1+0.35*i):(ps==='outlier_leverage'?3.2:2.45);"
        + "var yv=0.5+0.8*xv+ns*nsMult*EPS[i];"
        + "if(ps==='nonlinear_trap')yv+=0.46*(xv*xv-1.7);"
        + "if(i===n-1)yv+=oy+(ps==='outlier_leverage'?-1.4:0);"
        + "xs.push(xv);ys.push(yv);sx+=xv;sy+=yv;}"
        + "var xb=sx/n,yb=sy/n,sxx=0,sxy=0,sst=0;"
        + "for(var i=0;i<n;i++){sxx+=(xs[i]-xb)*(xs[i]-xb);sxy+=(xs[i]-xb)*(ys[i]-yb);sst+=(ys[i]-yb)*(ys[i]-yb);}"
        + "var b1=sxy/Math.max(1e-6,sxx),b0=yb-b1*xb,ssr=0,sse=0,sseTry=0,sumE=0,sumXE=0;"
        + "for(var i=0;i<n;i++){var yh=b0+b1*xs[i],ei=ys[i]-yh,yt=ic+sl*xs[i];"
        + "ssr+=(yh-yb)*(yh-yb);sse+=ei*ei;sseTry+=(ys[i]-yt)*(ys[i]-yt);sumE+=ei;sumXE+=xs[i]*ei;}"
        + "var r2=sst>1e-6?ssr/sst:0,s2=sse/(n-2),sStd=Math.sqrt(Math.max(1e-6,s2)),tc=tCrit(al,n-2);"
        + "var hLast=1/n+(xs[n-1]-xb)*(xs[n-1]-xb)/Math.max(1e-6,sxx);"
        + "var effGap=(ps==='anova_equal_means'?0.0:gp),gMeans=[-effGap,0,effGap+0.15*oy],ng=6,N=18;"
        + "function fmt2(v){return (Math.abs(v)<1e-9?0:v).toFixed(2);}function fmt3(v){return (Math.abs(v)<1e-9?0:v).toFixed(3);}"
        + "var gVals=[],gBar=[0,0,0],gTot=0;"
        + "for(var g=0;g<3;g++){var arr=[];for(var j=0;j<ng;j++){var val=gMeans[g]+ns*nsMult*AEPS[g*ng+j];arr.push(val);gBar[g]+=val;gTot+=val;}gBar[g]/=ng;gVals.push(arr);}"
        + "var grand=gTot/N,ssb=0,ssw=0;"
        + "for(var g=0;g<3;g++){ssb+=ng*(gBar[g]-grand)*(gBar[g]-grand);for(var j=0;j<ng;j++){var dv=gVals[g][j]-gBar[g];ssw+=dv*dv;}}"
        + "var msb=ssb/2,msw=ssw/15,fStat=msb/Math.max(1e-5,msw),fCr=7.5*(Math.pow(al,-2/15)-1);"
        + "if(gReg)gReg.style.display=md==='anova_1way'?'none':'inline';"
        + "if(gAnv)gAnv.style.display=md==='anova_1way'?'inline':'none';"
        + "if(md!=='anova_1way'){"
        + "var px=function(x){return 216+x*48;},py=function(y){return 196-y*32;};"
        + "clr(resids);clr(ptsG);"
        + "for(var i=0;i<n;i++){var xPx=px(xs[i]),yPx=py(ys[i]),yhPx=py(b0+b1*xs[i]),ytPx=py(ic+sl*xs[i]);"
        + "var rTop=md==='ols_residuals'?ytPx:yhPx;"
        + "if(resids)resids.appendChild(mk('line',{x1:xPx.toFixed(1),y1:yPx.toFixed(1),x2:xPx.toFixed(1),y2:rTop.toFixed(1),stroke:md==='ols_residuals'?'var(--warn)':'var(--risk)','stroke-width':'1.6','stroke-opacity':'0.8'}));"
        + "if(ptsG)ptsG.appendChild(mk('circle',{cx:xPx.toFixed(1),cy:yPx.toFixed(1),r:(i===n-1?'5.2':'3.8'),fill:(i===n-1?'var(--risk)':'var(--info)'),stroke:'var(--surface)','stroke-width':'1.2'}));}"
        + "if(mDot){mDot.setAttribute('cx',px(xb).toFixed(1));mDot.setAttribute('cy',py(yb).toFixed(1));}"
        + "var xL=-2.4,xR=3.5;"
        + "if(olsL){olsL.setAttribute('x1',px(xL).toFixed(1));olsL.setAttribute('y1',py(b0+b1*xL).toFixed(1));olsL.setAttribute('x2',px(xR).toFixed(1));olsL.setAttribute('y2',py(b0+b1*xR).toFixed(1));}"
        + "if(tryL){tryL.style.display=md==='ols_residuals'?'inline':'none';tryL.setAttribute('x1',px(xL).toFixed(1));tryL.setAttribute('y1',py(ic+sl*xL).toFixed(1));tryL.setAttribute('x2',px(xR).toFixed(1));tryL.setAttribute('y2',py(ic+sl*xR).toFixed(1));}"
        + "var upP=[],loP=[],shP=[];for(var k=0;k<=40;k++){var xk=xL+(xR-xL)*k/40,yk=b0+b1*xk;"
        + "var rad=(md==='leverage'?1.0:0.45)*tc*sStd*Math.sqrt((md==='leverage'?1:0)+1/n+(xk-xb)*(xk-xb)/Math.max(1e-6,sxx));"
        + "upP.push((k===0?'M':'L')+px(xk).toFixed(1)+' '+py(yk+rad).toFixed(1));"
        + "loP.push((k===0?'M':'L')+px(xk).toFixed(1)+' '+py(yk-rad).toFixed(1));"
        + "shP.push((k===0?'M':'L')+px(xk).toFixed(1)+' '+py(yk+rad).toFixed(1));}"
        + "for(var k=40;k>=0;k--){var xk=xL+(xR-xL)*k/40,yk=b0+b1*xk;"
        + "var rad=(md==='leverage'?1.0:0.45)*tc*sStd*Math.sqrt((md==='leverage'?1:0)+1/n+(xk-xb)*(xk-xb)/Math.max(1e-6,sxx));"
        + "shP.push('L'+px(xk).toFixed(1)+' '+py(yk-rad).toFixed(1));}shP.push('Z');"
        + "if(band)band.setAttribute('d',shP.join(' '));if(bandH)bandH.setAttribute('d',upP.join(' '));if(bandL)bandL.setAttribute('d',loP.join(' '));"
        + "var mxSS=Math.max(1,sst,sseTry),hT=Math.min(155,Math.max(6,sst/mxSS*150)),hR=Math.min(155,Math.max(4,ssr/mxSS*150)),hE=Math.min(155,Math.max(4,sse/mxSS*150));"
        + "if(bSst){bSst.setAttribute('y',(260-hT).toFixed(1));bSst.setAttribute('height',hT.toFixed(1));}"
        + "if(bSsr){bSsr.setAttribute('y',(260-hR).toFixed(1));bSsr.setAttribute('height',hR.toFixed(1));}"
        + "if(bSse){bSse.setAttribute('y',(260-hE).toFixed(1));bSse.setAttribute('height',hE.toFixed(1));}"
        + "if(bTry)bTry.setAttribute('width',Math.max(8,Math.min(132,sse/Math.max(0.01,sseTry)*132)).toFixed(1));"
        + "if(tit)tit.textContent=md==='r2_decomp'?'正交分解 SST = SSR + SSE':(md==='leverage'?'高杠杆与双曲线预测带':'最小二乘 OLS 残差与正规方程');"
        + "if(r1)r1.textContent='SST='+(sst).toFixed(1)+' (R²='+r2.toFixed(2)+')';"
        + "if(r2)r2.textContent=md==='leverage'?('h_out='+hLast.toFixed(2)+' | t='+tc.toFixed(2)):('SSE_min='+sse.toFixed(2)+' vs '+sseTry.toFixed(2));"
        + "if(ft)ft.textContent='Σe_i='+fmt3(sumE)+' | Σx·e='+fmt3(sumXE);"
        + "}else{"
        + "clr(anvPts);var pyA=function(v){return Math.max(66,Math.min(288,184-v*28));};"
        + "if(gmL){var gy=pyA(grand);gmL.setAttribute('y1',gy.toFixed(1));gmL.setAttribute('y2',gy.toFixed(1));}"
        + "var gCols=['var(--info)','var(--ok)','var(--accent)'];"
        + "for(var g=0;g<3;g++){var cx0=104+g*92,myG=pyA(gBar[g]);"
        + "if(anvPts){anvPts.appendChild(mk('line',{x1:cx0-24,y1:myG.toFixed(1),x2:cx0+24,y2:myG.toFixed(1),stroke:gCols[g],'stroke-width':'3'}));"
        + "for(var j=0;j<ng;j++){anvPts.appendChild(mk('circle',{cx:(cx0+(j-2.5)*6).toFixed(1),cy:pyA(gVals[g][j]).toFixed(1),r:'3.8',fill:gCols[g],'fill-opacity':'0.85'}));}"
        + "var tx=mk('text',{x:cx0,y:'314','text-anchor':'middle',class:'ts'});tx.textContent='组'+(g+1)+': '+fmt2(gBar[g]);anvPts.appendChild(tx);}}"
        + "var fMax=Math.max(8.0,fCr*2.2),pxF=function(f){return 378+Math.min(1,f/fMax)*202;},pyF=function(y){return 264-y*145;};"
        + "var fPts=[],tPts=['M'+pxF(fCr).toFixed(1)+' 264'];"
        + "for(var i=0;i<=80;i++){var fv=fMax*i/80,den=Math.pow(1+2*fv/15,-8.5);fPts.push((i===0?'M':'L')+pxF(fv).toFixed(1)+' '+pyF(den).toFixed(1));if(fv>=fCr)tPts.push('L'+pxF(fv).toFixed(1)+' '+pyF(den).toFixed(1));}"
        + "tPts.push('L'+pxF(fMax).toFixed(1)+' 264 Z');"
        + "if(fCv)fCv.setAttribute('d',fPts.join(' '));if(fTail)fTail.setAttribute('d',tPts.join(' '));"
        + "if(fCrit){fCrit.setAttribute('x1',pxF(fCr).toFixed(1));fCrit.setAttribute('x2',pxF(fCr).toFixed(1));}"
        + "if(fObs){fObs.setAttribute('x1',pxF(fStat).toFixed(1));fObs.setAttribute('x2',pxF(fStat).toFixed(1));}"
        + "if(tit)tit.textContent='单因素 ANOVA 与右尾 F 检验';"
        + "if(r1)r1.textContent='SSB='+ssb.toFixed(1)+' | SSW='+ssw.toFixed(1);"
        + "if(r2)r2.textContent=fStat>fCr?'拒绝 H₀ (均值不全等)':'不拒绝 H₀ (等均值)';"
        + "if(ft)ft.textContent='MSB='+fmt2(msb)+' | MSW='+fmt2(msw);}"
        + "if(tg)tg.textContent='ANOVA F='+fmt2(fStat)+' vs F_α='+fmt2(fCr)+' (α='+alP+'%)';"
        + "if(k1)k1.textContent='OLS: ŷ = '+fmt2(b0)+' + '+fmt2(b1)+'x';"
        + "if(k2)k2.textContent='SST='+sst.toFixed(1)+' | SSR='+ssr.toFixed(1)+' | SSE='+sse.toFixed(1);"
        + "if(k3)k3.textContent='R² = '+fmt3(r2)+' | Σe_i = '+fmt3(sumE);"
        + "if(k4)k4.textContent='ANOVA F = '+fmt2(fStat)+' (F_α='+fmt2(fCr)+')';}"
        + "_bs('par-mode',upd);_bs('par-preset',upd);"
        + "[ssl,sin,sns,sgp,soy,sal].forEach(function(el){if(el){el.addEventListener('input',upd);el.addEventListener('change',upd);}});"
        + f"if(rst)rst.addEventListener('click',function(){{_ss('par-mode',{_js_str(mode)});_ss('par-preset',{_js_str(preset)});"
        + f"if(ssl)ssl.value='{sl_i}';if(sin)sin.value='{in_i}';if(sns)sns.value='{ns_i}';if(sgp)sgp.value='{gp_i}';if(soy)soy.value='{oy_i}';if(sal)sal.value='{alpha_v}';upd();}});"
        + "upd();})();"
    )
    return doc_fn(
        register="instrument",
        title="一元线性回归 OLS 与单因素方差分析实验室",
        subtitle="联动残差最小化、SST=SSR+SSE、高杠杆预测带双曲线与单因素 ANOVA 右尾 F 检验",
        body_html=body,
        script_js=js,
    )


def build_u_prob_g2_builders(doc_fn: Callable[..., str]) -> dict[str, Callable[[dict[str, Any]], str]]:
    """Return builder mapping for the 3 Batch G2 University Probability labs."""
    return {
        "prob_expectation_variance_balance_v1": lambda p: _build_prob_expectation_variance_balance(doc_fn, p),
        "prob_mle_mom_estimator_v1": lambda p: _build_prob_mle_mom_estimator(doc_fn, p),
        "prob_anova_regression_ols_v1": lambda p: _build_prob_anova_regression_ols(doc_fn, p),
    }


__all__ = ["U_PROB_G2_TEMPLATE_IDS", "build_u_prob_g2_builders"]
