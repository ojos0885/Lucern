"""Sampling distributions, confidence intervals and power in Kit v2."""

from __future__ import annotations

from typing import Any

from ..shell import (
    _defs_4layer,
    _doc,
    _parse_flag,
    _safe_float,
    _safe_int,
    _safe_str,
    _seg_group,
)
from .u_prob_common import _DISTRIBUTION_JS, _bilingual_script, _lab


def _build_prob_clt_sampling_sim(params: dict[str, Any]) -> str:
    pop = _safe_str(params.get("pop"), "exp_skew")
    if pop not in ("exp_skew", "uniform", "bimodal", "bernoulli"):
        pop = "exp_skew"
    n_val = _safe_int(params.get("n"), 10, 1, 50)
    seed = _safe_int(params.get("seed"), 7, 1, 99)
    show_theory = _parse_flag(params.get("show_theory"), True)
    seg_pop = _seg_group(
        "pc-pop",
        "选择总体分布",
        [
            ("exp_skew", "指数E(1)"),
            ("uniform", "均匀U(0,1)"),
            ("bimodal", "两点等概率"),
            ("bernoulli", "伯努利 p=0.3"),
        ],
        pop,
    )
    body = f"""<section class="ctrl-bar">
  {seg_pop}
  <label for="pc-n">样本量 <i class="lk-var">n</i>: <strong id="pc-nv">{n_val}</strong>
    <input id="pc-n" class="lk-slider" type="range" min="1" max="50" value="{n_val}" aria-label="调整每组样本量 n">
  </label>
  <button type="button" id="pc-draw1" class="tab-btn" aria-label="抽取 1 组样本">抽 1 次</button>
  <button type="button" id="pc-draw500" class="tab-btn" aria-label="连抽 500 组样本均值">连抽 500 组</button>
  <label for="pc-theory">
    <input id="pc-theory" type="checkbox"{" checked" if show_theory else ""} aria-label="叠画正态近似曲线"> 正态近似 N(μ,σ²/n)
  </label>
  <button type="button" id="pc-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar">
  <span class="lk-kpi" id="pc-n-r">样本量 n = {n_val}</span>
  <span class="lk-kpi" id="pc-pop-stat">μ, σ</span>
  <span class="lk-kpi" id="pc-emp-sd">样本标准差</span>
  <span class="lk-kpi" id="pc-th-se">σ/√n</span>
  <span class="lk-kpi" id="pc-sample">均值</span>
  <span class="lk-kpi" id="pc-first" style="max-width:100%;overflow-wrap:anywhere"></span>
  <span class="lk-kpi" id="pc-five" style="max-width:100%;overflow-wrap:anywhere"></span>
  <span class="lk-kpi" id="pc-iqr" style="max-width:100%;overflow-wrap:anywhere"></span>
  <span class="lk-kpi" id="pc-empirical" style="max-width:100%;overflow-wrap:anywhere"></span>
  <span class="lk-kpi" id="pc-tail" style="max-width:100%;overflow-wrap:anywhere"></span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="中心极限定理母体与样本均值直方图模拟">
      <title>中心极限定理与样本均值抽样分布收敛图</title>
      <desc>上区为密度或点概率，下区实时抽样直方图与正态近似及 σ/√n 水平卡尺</desc>
      {_defs_4layer("pcss")}
      <rect width="640" height="400" rx="10" fill="var(--surface)" stroke="var(--border)"/>
      <rect width="640" height="400" rx="10" fill="url(#pcss-dots)"/>
      <g data-s="1">
        <line x1="66" y1="156" x2="574" y2="156" stroke="var(--border-bright)" stroke-width="1.4"/>
        <g id="pc-pop-g"></g>
        <text class="th lk-halo" id="pc-ptit" x="320" y="32" text-anchor="middle">总体分布</text>
        <text class="ts" x="80" y="176" text-anchor="middle">0</text>
        <text class="ts" x="560" y="176" id="pc-end" text-anchor="middle">1</text>
        <text class="ts" x="320" y="176" id="pc-py" text-anchor="middle">X</text>
      </g>
      <g data-s="2">
        <line x1="66" y1="342" x2="574" y2="342" stroke="var(--border-bright)" stroke-width="1.5"/>
        <g id="pc-hist"></g>
        <path id="pc-norm" fill="none" stroke="var(--accent)" stroke-dasharray="5 3" stroke-width="2.4" d="M66 342"/>
      </g>
      <g data-s="3">
        <line id="pc-mu-line" x1="320" y1="204" x2="320" y2="342" stroke="var(--ok)" stroke-dasharray="4 3" stroke-width="1.6"/>
        <line id="pc-caliper" x1="280" y1="204" x2="360" y2="204" stroke="var(--accent)" stroke-width="2" marker-start="url(#pcss-ah-acc)" marker-end="url(#pcss-ah-acc)"/>
        <text class="ts" id="pc-lo" x="75" y="372" text-anchor="middle">0</text>
        <text class="ts" id="pc-hi" x="565" y="372" text-anchor="middle">1</text>
        <text class="ts" id="pc-cltlbl" x="320" y="372" text-anchor="middle">样本均值</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>独立同分布且方差有限、为正时，标准化样本均值 √n(X̄ − μ)/σ 依分布趋于标准正态，样本均值本身依概率趋于 μ。下图虚线是有限样本的正态近似。</figcaption>
  <ol class="ve-cap">
    <li>上图显示总体密度或点概率。下图用等宽直方图估计均值的分布，柱面积之和为一，竖线为 μ，横向标尺为 μ 左右各一个标准误。</li>
    <li>样本量翻四倍，标准误减半。没有统一的样本量门槛保证正态近似足够好。两点分布下均值仍离散，下图每个可能值对应一个组距。</li>
    <li>初始模拟五百组。单次抽样只画一组，无法从一组均值计算组间样本标准差。切换虚线保留样本。指数分布上图只画到 5，下图包含全部观测。</li>
  </ol>
</figure>"""
    js = _lab(
        f"const firstSeed={seed};"
        + r"""
let seed=firstSeed,trials=500;
function draw(){
  const n=number('pc-n'),pop=selected['pc-pop'];
  const exp=pop==='exp_skew',two=pop==='bimodal',bin=pop==='bernoulli';
  const mu=exp?1:bin?.3:.5,sd=exp?1:bin?Math.sqrt(.21):two?.35:Math.sqrt(1/12);
  const se=sd/Math.sqrt(n),discrete=two||bin;
  text('pc-nv',String(n));
  let state=seed*7919+n*17;
  function sample(){
    state=(Math.imul(1664525,state)+1013904223)>>>0;
    const u=(state+.5)/4294967296;
    if (exp) return -Math.log1p(-u);
    if (two) return u<.5?.15:.85;
    if (bin) return u<.3?1:0;
    return u;
  }
  function add(id,type,attrs){
    const g=el(id),node=document.createElementNS(g.namespaceURI,type);
    for (const key in attrs) node.setAttribute(key,String(attrs[key]));
    g.appendChild(node);
  }
  for (const id of ['pc-pop-g','pc-hist']){
    const g=el(id);
    while (g.firstChild) g.removeChild(g.firstChild);
  }
  if (discrete){
    for (const [x,p] of (two?[[.15,.5],[.85,.5]]:[[0,.7],[1,.3]])){
      add('pc-pop-g','rect',{x:80+x*480-10,y:156-142*p,width:20,height:142*p,fill:'var(--accent)'});
    }
  }else{
    let d='M80 156';
    for (let i=0;i<=100;i++){
      d+='L'+(80+4.8*i)+' '+(156-96*(exp?Math.exp(-i/20):1));
    }
    add('pc-pop-g','path',{d:d+'L560 156Z',fill:'url(#pcss-g-acc)',stroke:'var(--text)'});
  }
  text('pc-ptit',exp?'Exp(1)':bin?'P(X = 1) = 0.3':two?'P(X = 0.15) = P(X = 0.85) = 0.5':'U(0,1)');
  text('pc-py',discrete?(inEnglish?'Point mass':'点概率'):(inEnglish?'Density':'概率密度'));
  text('pc-end',exp?'5':'1');
  const means=[],first=[];
  for (let i=0;i<trials;i++){
    let sum=0;
    for (let k=0;k<n;k++){
      const x=sample();
      if (i===0) first.push(x);
      sum+=x;
    }
    means.push(sum/n);
  }
  // Statistics within the first group, separate from the histogram of means.
  const ordered=first.slice().sort((a,b)=>a-b);
  function quantile(q){
    const pos=q*(n-1),j=Math.floor(pos);
    return ordered[j]+(pos-j)*(ordered[Math.ceil(pos)]-ordered[j]);
  }
  const five=[0,.25,.5,.75,1].map(quantile);
  const iqr=five[3]-five[1],low=five[1]-1.5*iqr,high=five[3]+1.5*iqr;
  const outside=first.filter(x=>x<low||x>high).length;
  const css=first.reduce((s,x)=>s+(x-means[0])**2,0);
  const variance=n===1?(inEnglish?'no S² for n=1':'n=1 无样本方差'):'S² = '+fmt(css/(n-1),5);
  text('pc-first',(inEnglish?'First group ':'首组 ')+ 'M = '+fmt(means[0],5)+'    '+variance);
  text('pc-five',(inEnglish?'First five-number summary ':'首组五数 ')+five.map(x=>fmt(x,4)).join(' · '));
  text('pc-iqr','IQR = '+fmt(iqr,4)+(inEnglish?'    Beyond 1.5 IQR fences ':'    1.5 倍四分位距围栏外 ')+outside);
  text('pc-empirical',(inEnglish?'First group ':'首组 ')+'Fn(μ) = '+first.filter(x=>x<=mu).length+'/'+n);
  function chance(t){return t<.0001?t.toExponential(4):fmt(t,5);}
  text('pc-tail',bin?(inEnglish?'First success ':'首次成功 ')+'P(T>n) = '+chance(.7**n)+'    P(T=n) = '+chance(.3*.7**(n-1)):
       (inEnglish?'Population variance ':'总体方差 ')+fmt(sd*sd,5));
  const avg=means.reduce((a,b)=>a+b,0)/trials;
  const ss=means.reduce((a,b)=>a+(b-avg)*(b-avg),0);
  const bins=discrete?n+1:30;
  const bw=discrete?(two?.7:1)/n:(exp?Math.max(4,Math.ceil(Math.max(...means))):1)/bins;
  const edge=discrete?(two?.15:0)-bw/2:0;
  const lo=Math.min(edge,mu-2*se),hi=Math.max(edge+bins*bw,mu+2*se);
  const counts=Array(bins).fill(0);
  for (const x of means){
    const i=Math.floor((x-edge)/bw);
    counts[i===bins?bins-1:i]++;
  }
  const scale=480/(hi-lo),px=x=>80+(x-lo)*scale;
  const maxY=Math.max(Math.max(...counts)/(trials*bw),1/(Math.sqrt(2*Math.PI)*se));
  const height=y=>122*y/maxY;
  counts.forEach((count,i)=>{
    const h=height(count/(trials*bw));
    add('pc-hist','rect',{x:px(edge+i*bw),y:342-h,width:scale*bw,height:h,
        'data-count':count,fill:'var(--info)','fill-opacity':i%2?.64:.48});
  });
  const show=el('pc-theory').checked;
  el('pc-norm').style.display=show?'inline':'none';
  let curve='';
  for (let i=0;i<=240;i++){
    const x=lo+(hi-lo)*i/240,z=(x-mu)/se;
    curve+=(i?'L':'M')+px(x)+' '+(342-height(Math.exp(-z*z/2)/(se*Math.sqrt(2*Math.PI))));
  }
  set('pc-norm',{d:curve});
  set('pc-mu-line',{x1:px(mu),x2:px(mu)});
  set('pc-caliper',{x1:px(mu-se),x2:px(mu+se)});
  text('pc-lo',fmt(lo,3));
  text('pc-hi',fmt(hi,3));
  text('pc-cltlbl','n = '+n+'    μ ± '+fmt(se,4));
  text('pc-n-r','n = '+n+'   rng = '+seed);
  text('pc-pop-stat','μ = '+fmt(mu,2)+'   σ = '+fmt(sd,4));
  text('pc-emp-sd',trials>1?(inEnglish?'SD across samples = ':'组间样本标准差 = ')+fmt(Math.sqrt(ss/(trials-1)),4):(inEnglish?'One sample cannot estimate between-sample SD':'单组无法估计组间标准差'));
  text('pc-sample',trials+(inEnglish?' samples, mean =   ':' 组的均值 = ')+fmt(avg,4));
  text('pc-th-se','σ/√n = '+fmt(se,4));
}
function again(size){
  seed=seed%99+1;
  trials=size;
  draw();
}
el('pc-draw1').addEventListener('click',()=>again(1));
el('pc-draw500').addEventListener('click',()=>again(500));
bind('pc-reset',draw,null,()=>{seed=firstSeed;trials=500;});
"""
    )
    return _doc(
        register="instrument",
        title="中心极限定理与样本均值抽样模拟器",
        subtitle="比较总体与样本均值分布。首组五数按 (n−1)q 在排序值之间线性插值，从第 0 项起算。",
        body_html=body,
        script_js=_bilingual_script(
            js,
            lesson=params,
            labels=["Sample size n", "Normal approximation N(μ,σ²/n)"],
            texts={
                "head title, .kit-head h1": "Sampling means and the central limit theorem",
                ".kit-sub": "Compare the population and sample means. The first group uses linear interpolation at zero-based rank (n−1)q for its five-number summary.",
                '#pc-pop [data-val="exp_skew"]': "Exp(1)",
                '#pc-pop [data-val="uniform"]': "U(0,1)",
                '#pc-pop [data-val="bimodal"]': "Two equal masses",
                '#pc-pop [data-val="bernoulli"]': "Bernoulli p=0.3",
                "#pc-draw1": "Draw once",
                "#pc-draw500": "Draw 500",
                "#pc-reset": "Reset",
                "#pc-n-r": "Sample size n = 10",
                "#pc-emp-sd": "Sample standard deviation",
                "#pc-sample": "Mean",
                "svg title": "Sampling distribution of the mean",
                "desc": "Population density or mass above. A histogram, normal approximation and one standard error on either side of the mean below.",
                "#pc-ptit": "Population",
                "#pc-cltlbl": "Sample mean",
                "figcaption": "For independent identically distributed observations with positive finite variance, √n(X̄ − μ)/σ converges in distribution to the standard normal, while X̄ converges in probability to μ. The dashed curve is a finite-sample approximation.",
                "summary": "How to read this",
                ".ve-cap > li": [
                    "The upper plot shows a density or point masses. Below, the equal-width histogram has total area one. The vertical line marks μ and the horizontal span extends one standard error each way.",
                    "Quadrupling sample size halves the standard error. No universal cutoff guarantees a good normal approximation. With a two-point population, the mean remains discrete. Each possible mean gets its own bin.",
                    "The initial simulation uses 500 samples. One draw cannot yield a sample standard deviation across groups. Toggling the curve keeps the same draws. The exponential plot stops at 5. The histogram includes all observed means.",
                ],
            },
            aria={
                "#pc-pop": "Choose the population",
                "#pc-n": "Set observations per sample",
                "#pc-draw1": "Draw one sample",
                "#pc-draw500": "Draw 500 sample means",
                "#pc-theory": "Show the normal approximation",
                "#pc-reset": "Reset",
                "svg.ve-svg": "Population and sample means",
            },
        ),
    )


def _build_prob_ci_ht_duality_power(params: dict[str, Any]) -> str:
    tab = _safe_str(params.get("tab"), "ci")
    if tab not in ("ci", "ht"):
        tab = "ci"
    conf = _safe_int(params.get("conf"), 95, 90, 99)
    if conf not in (90, 95, 99):
        conf = 95
    n_val = _safe_int(params.get("n"), 25, 10, 100)
    alpha = _safe_float(params.get("alpha"), 0.05, 0.01, 0.20)
    delta = _safe_float(params.get("delta"), 0.8, 0.2, 2.0)
    seed = _safe_int(params.get("seed"), 11, 1, 99)
    ai, di = int(round(alpha * 100)), int(round(delta * 100))
    seg_tab = _seg_group(
        "ph-tab",
        "切换置信区间覆盖率与假设检验功效视图",
        [("ci", "CI 50组覆盖"), ("ht", "α/β 与功效")],
        tab,
    )
    seg_conf = _seg_group(
        "ph-conf", "选择置信水平", [("90", "90%"), ("95", "95%"), ("99", "99%")], str(conf)
    )
    body = f"""<section class="ctrl-bar">
  {seg_tab}
  {seg_conf}
  <label for="ph-n">样本量 <i class="lk-var">n</i>: <strong id="ph-nv">{n_val}</strong>
    <input id="ph-n" class="lk-slider" type="range" min="10" max="100" value="{n_val}" aria-label="调整样本量 n">
  </label>
  <label for="ph-alpha">一类错误 &alpha;: <strong id="ph-av">{alpha:.2f}</strong>
    <input id="ph-alpha" class="lk-slider" type="range" min="1" max="20" value="{ai}" aria-label="调整一类错误概率 alpha">
  </label>
  <label for="ph-delta">备择偏移 &delta;: <strong id="ph-dv">{delta:.2f}</strong>
    <input id="ph-delta" class="lk-slider" type="range" min="20" max="200" value="{di}" aria-label="调整备择假设真实效应量 delta">
  </label>
  <button type="button" id="ph-resample" class="tab-btn" aria-label="重新抽样 50 组置信区间">重抽 50 组</button>
  <button type="button" id="ph-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar">
  <span class="lk-kpi" id="ph-cov">覆盖频率</span>
  <span class="lk-kpi" id="ph-alpha-r">α</span>
  <span class="lk-kpi" id="ph-beta">β</span>
  <span class="lk-kpi" id="ph-power">1−β</span>
  <span class="lk-kpi" id="ph-pair">临界值</span>
  <span class="lk-kpi" id="ph-dual">单侧置信下限</span>
  <span class="lk-kpi" id="ph-sample">样本均值</span>
  <span class="lk-kpi" id="ph-pvals" style="max-width:100%;overflow-wrap:anywhere"></span>
  <span class="lk-kpi" id="ph-othermean" style="max-width:100%;overflow-wrap:anywhere"></span>
  <span class="lk-kpi" id="ph-othervar" style="max-width:100%;overflow-wrap:anywhere"></span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="置信区间的覆盖频率与右侧检验的功效">
      <title>置信区间覆盖率与假设检验 α/β 功效对偶图</title>
      <desc>50 组区间的覆盖频率与两个正态分布下的尾部面积</desc>
      {_defs_4layer("pciht")}
      <rect width="640" height="400" rx="10" fill="var(--surface)" stroke="var(--border)"/>
      <rect width="640" height="400" rx="10" fill="url(#pciht-dots)"/>
      <g data-s="1">
        <g id="ph-g-ci">
          <line x1="220" y1="42" x2="220" y2="350" stroke="var(--text)" stroke-dasharray="5 3" stroke-width="2"/>
          <text class="th lk-halo" x="220" y="30" text-anchor="middle">总体均值 μ = 0</text>
          <g id="ph-cis"></g>
          <rect x="424" y="64" width="188" height="260" rx="8" fill="var(--bg)" fill-opacity="0.58" stroke="var(--border-bright)"/>
          <text class="th lk-halo" x="518" y="98" text-anchor="middle">覆盖率仪表</text>
          <path d="M454 138h128v28H454Z" fill="var(--surface)" stroke="var(--border-bright)"/>
          <rect id="ph-cov-bar" x="454" y="138" width="0" height="28" fill="var(--ok)"/>
          <text id="ph-cov-pct" class="ve-el lk-halo" x="518" y="210" text-anchor="middle">覆盖频率</text>
          <text id="ph-length" class="ts" x="518" y="297" text-anchor="middle">区间半宽</text>
          <text class="ts lk-halo" x="518" y="256" text-anchor="middle">绿线=命中 · 红线=漏失</text>
        </g>
        <g id="ph-g-ht" style="display: none;">
          <line x1="60" y1="312" x2="584" y2="312" stroke="var(--border-bright)" stroke-width="1.6"/>
          <path id="ph-sh-p" fill="url(#pciht-g-ok)" opacity="0.55" stroke="none" d=""/>
          <path id="ph-sh-a" fill="url(#pciht-g-risk)" stroke="none" d=""/>
          <path id="ph-sh-b" fill="url(#pciht-g-info)" stroke="none" d=""/>
          <path id="ph-h0" fill="none" stroke="var(--text)" stroke-width="2.2" d=""/>
          <path id="ph-h1" fill="none" stroke="var(--ok)" stroke-width="2.4" d=""/>
          <line id="ph-crit" x1="340" y1="74" x2="340" y2="312" stroke="var(--accent)" stroke-dasharray="4 3" stroke-width="2.2"/>
          <circle id="ph-crit-dot" cx="340" cy="312" r="5.5" fill="var(--accent)" stroke="var(--surface)" stroke-width="2"/>
          <text class="ts" x="175" y="44" text-anchor="middle">H₀    μ = 0</text>
          <text class="ts" id="ph-h1lbl" x="465" y="44" text-anchor="middle">H₁    μ = δ</text>
          <text class="ts" id="ph-cut" x="320" y="341" text-anchor="middle">拒绝域</text>
        </g>
      </g>
      <g data-s="2">
        <text class="ts lk-halo" id="ph-s2txt" x="190" y="378" text-anchor="middle">μ 固定, 随机波动的是区间 [L, U]</text>
      </g>
      <g data-s="3">
        <text class="ts lk-halo" id="ph-s3txt" x="518" y="378" text-anchor="middle">覆盖频率</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>正态总体，已知标准差为一，独立同分布抽样。百分比按钮控制双侧区间的置信水平，α 滑块控制右尾检验。右尾拒绝零假设等价于单侧 1−α 置信下限大于零。</figcaption>
  <ol class="ve-cap">
    <li>在 μ = 0 时模拟 50 个样本均值。改变置信水平保留这些均值。置信水平是反复抽样的覆盖概率，一批区间的实际覆盖频率会波动。</li>
    <li>右侧检验 H₀ 为 μ = 0，备择为 μ &gt; 0。用偏移 δ 指定计算功效的真值。红色为零假设下右尾，蓝色为该真值下未拒绝区域，绿色为拒绝区域。</li>
    <li>固定样本量与偏移，收紧右尾水平会降低功效。固定水平与正偏移，增大样本量会减小 β，α 保持原值。等尾双侧检验每尾分配一半水平。</li>
  </ol>
</figure>"""
    js = _lab(
        _DISTRIBUTION_JS
        + f"const firstSeed={seed};"
        + r"""
let seed=firstSeed;
function draw(){
  const n=number('ph-n'),s=1/Math.sqrt(n),alpha=number('ph-alpha')/100,delta=number('ph-delta')/100;
  const mode=selected['ph-tab'],conf=Number(selected['ph-conf'])/100;
  const margin=s*inv(Phi,(1+conf)/2);
  let state=seed*65537+n*13;
  function uniform(){
    state=(Math.imul(1664525,state)+1013904223)>>>0;
    return (state+.5)/4294967296;
  }
  const means=Array.from({length:50},()=>s*Math.sqrt(-2*Math.log(uniform()))*Math.cos(2*Math.PI*uniform()));
  const span=Math.max(1,Math.ceil((Math.max(...means.map(Math.abs))+s*inv(Phi,.995))*10)/10);
  const intervals=el('ph-cis');
  while (intervals.firstChild) intervals.removeChild(intervals.firstChild);
  let hits=0;
  means.forEach((x,i)=>{
    const hit=Math.abs(x)<=margin;
    if (hit) hits++;
    const line=document.createElementNS(intervals.namespaceURI,'line');
    const attrs={x1:220+(x-margin)*180/span,x2:220+(x+margin)*180/span,y1:48+6*i,y2:48+6*i,
                  stroke:hit?'var(--ok)':'var(--risk)','stroke-width':2.4};
    for (const key in attrs) line.setAttribute(key,String(attrs[key]));
    intervals.appendChild(line);
  });
  text('ph-length','± '+fmt(margin,5));
  set('ph-cov-bar',{width:128*hits/50});
  const rate=hits+'/50 ('+hits*2+'%)';
  text('ph-cov-pct',rate);
  text('ph-cov',(inEnglish?'Coverage ':'覆盖频率 ')+rate);
  const ci=mode==='ci';
  el('ph-g-ci').style.display=ci?'inline':'none';
  el('ph-g-ht').style.display=ci?'none':'inline';
  text('ph-nv',String(n));
  text('ph-av',fmt(alpha));
  text('ph-dv',fmt(delta,2));
  const z=inv(Phi,1-alpha),cut=s*z,zt=inv(Phi,1-alpha/2);
  const beta=Phi(z-delta/s);
  const lo=-5*s,hi=delta+5*s,px=x=>68+(x-lo)*508/(hi-lo);
  function graph(m,x1,x2,fill=false){
    const n=Math.max(90,Math.ceil((x2-x1)/s*20));
    let d=fill?'M'+px(x1)+' 312':'';
    for (let j=0;j<=n;j++){
      const x=x1+(x2-x1)*j/n,y=312-222*Math.exp(-.5*((x-m)/s)**2);
      d+=(d?'L':'M')+px(x)+' '+y;
    }
    return fill?d+'L'+px(x2)+' 312Z':d;
  }
  set('ph-h0',{d:graph(0,lo,hi)});
  set('ph-h1',{d:graph(delta,lo,hi)});
  set('ph-sh-a',{d:graph(0,cut,hi,true)});
  set('ph-sh-b',{d:graph(delta,lo,cut,true)});
  set('ph-sh-p',{d:graph(delta,cut,hi,true)});
  set('ph-crit',{x1:px(cut),x2:px(cut)});
  set('ph-crit-dot',{cx:px(cut)});
  text('ph-h1lbl',(inEnglish?'Alternative μ = ':'备择均值 μ = ')+fmt(delta,2));
  text('ph-cut','X̄ > '+fmt(cut,6));
  const betaText=beta<.0001?beta.toExponential(4):fmt(beta,6);
  const powerText=beta<.000001?'> 0.999999':'≈ '+fmt(1-beta,6);
  text('ph-s2txt',ci?'x ∈ [−'+fmt(span,1)+', '+fmt(span,1)+']':'α = '+fmt(alpha)+'    β ≈ '+betaText);
  text('ph-s3txt',ci?rate:'1−β '+powerText);
  const testZ=means[0]/s;
  const right=Phi(-testZ),both=2*Phi(-Math.abs(testZ));
  text('ph-pvals',(inEnglish?'First sample, right / two-sided p ':'首组右尾与双侧 p 值 ')+fmt(right,6)+' / '+fmt(both,6));
  // A separate example at S=1. The 50 plotted intervals still use known σ=1.
  const df=n-1,low=(1-conf)/2;
  const q=t=>inv(x=>x<=0?0:1-gammaTail(df/2,x/2),t);
  const half=inv(x=>tcdf(x,df),1-low)*s;
  text('ph-othermean',(inEnglish?'Separate normal example, S=1, t half-width ':'另例 正态样本 S=1，t 区间半宽 ')+fmt(half,6));
  text('ph-othervar',(inEnglish?'Same example, variance interval ':'同例方差区间 ')+'['+fmt(df/q(1-low),5)+', '+fmt(df/q(low),5)+']');
  text('ph-alpha-r','α = '+fmt(alpha));
  text('ph-beta','β ≈ '+betaText);
  text('ph-power','1−β '+powerText);
  text('ph-pair',(inEnglish?'Z one-sided ':'Z 单侧 ')+fmt(z,5)+(inEnglish?'   two-sided ±':'   双侧 ±')+fmt(zt,5));
  text('ph-sample','rng = '+seed+'    X̄₁ = '+fmt(means[0],6));
  text('ph-dual',(inEnglish?'First lower limit ':'首组单侧下限 ')+fmt(means[0]-cut,6)+(means[0]>cut?(inEnglish?'   reject':'   拒绝'):(inEnglish?'   do not reject':'   不拒绝')));
}
el('ph-resample').addEventListener('click',()=>{seed=seed%99+1;draw();});
bind('ph-reset',draw,null,()=>{seed=firstSeed;});
"""
    )
    return _doc(
        register="instrument",
        title="置信区间、检验与功效",
        subtitle="从 50 组双侧区间看覆盖频率，再比较右尾检验的两类错误",
        body_html=body,
        script_js=_bilingual_script(
            js,
            lesson=params,
            labels=["Sample size n", "Type I error α", "Shift δ"],
            texts={
                "head title, .kit-head h1": "Confidence intervals, tests and power",
                ".kit-sub": "Check coverage for 50 two-sided intervals and compare the two errors of a right-tailed test",
                '#ph-tab [data-val="ci"]': "50 intervals",
                '#ph-tab [data-val="ht"]': "Errors and power",
                "#ph-resample": "Resample 50",
                "#ph-reset": "Reset",
                "#ph-cov": "Coverage",
                "#ph-pair": "Critical value",
                "#ph-dual": "Lower confidence limit",
                "#ph-sample": "Sample mean",
                "svg title": "Intervals and tests",
                "desc": "Coverage in 50 samples and tail areas of two normal curves",
                'text[x="220"][y="30"]': "Population mean μ = 0",
                'text[x="518"][y="98"]': "Coverage",
                "#ph-cov-pct": "Coverage",
                "#ph-length": "Half-width",
                'text[x="518"][y="256"]': "Green hits, red misses",
                "#ph-cut": "Rejection region",
                "#ph-s2txt": "The interval varies, μ stays fixed",
                "#ph-s3txt": "Coverage",
                "figcaption": "Independent observations from a normal population with known standard deviation one. The buttons set confidence for two-sided intervals. The α slider sets the right-tailed test level. Rejecting zero is equivalent to a positive one-sided lower confidence limit at level 1−α.",
                "summary": "How to read this",
                ".ve-cap > li": [
                    "We simulate 50 sample means with μ = 0. Changing confidence keeps these means. The confidence level gives the long-run coverage probability. Observed coverage varies between batches.",
                    "The right-tailed test uses H₀ with μ = 0 against μ > 0. Set the true mean δ to evaluate power. Red shows the null right tail. Under the selected alternative, blue is nonrejection and green is rejection.",
                    "For fixed sample size and shift, lowering the level reduces power. For fixed level and positive shift, increasing sample size reduces β and preserves α. A two-sided equal-tail test assigns half the level to each tail.",
                ],
            },
            aria={
                "#ph-tab": "Switch between coverage and power",
                "#ph-conf": "Set confidence level",
                "#ph-n": "Set sample size",
                "#ph-alpha": "Set the probability of a type I error",
                "#ph-delta": "Set the true shift under the alternative",
                "#ph-resample": "Draw 50 new intervals",
                "#ph-reset": "Reset",
                "svg.ve-svg": "Coverage and power of a right-tailed test",
            },
        ),
    )
