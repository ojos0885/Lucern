"""Bayes, distribution families and bivariate probabilities in Kit v2."""

from __future__ import annotations

from typing import Any

from ..shell import (
    _defs_4layer,
    _doc,
    _safe_float,
    _safe_str,
    _seg_group,
)
from .u_prob_common import _DISTRIBUTION_JS, _bilingual_script, _lab


def _build_prob_bayes_rect(params: dict[str, Any]) -> str:
    preset = _safe_str(params.get("preset"), "rare_disease")
    if preset not in ("rare_disease", "machine_defect", "spam_filter"):
        preset = "rare_disease"
    defaults = {
        "rare_disease": (10, 990, 50),
        "machine_defect": (50, 950, 30),
        "spam_filter": (200, 920, 20),
    }
    prior_i, tpr_i, fpr_i = defaults[preset]
    pi = round(_safe_float(params.get("prior"), prior_i / 10, 0.1, 50.0) * 10)
    ti = round(_safe_float(params.get("tpr"), tpr_i / 10, 50.0, 99.9) * 10)
    fi = round(_safe_float(params.get("fpr"), fpr_i / 10, 0.1, 30.0) * 10)
    prior, tpr, fpr = pi / 10, ti / 10, fi / 10
    p_d = prior / 100.0
    tp = p_d * (tpr / 100.0)
    fp = (1.0 - p_d) * (fpr / 100.0)
    p_pos = tp + fp
    post = (tp / p_pos * 100.0) if p_pos > 0 else 0.0
    seg_pre = _seg_group(
        "pb-preset",
        "选择贝叶斯面积块经典场景",
        [("rare_disease", "罕见病"), ("machine_defect", "次品"), ("spam_filter", "垃圾邮件")],
        preset,
    )
    body = f"""<section class="ctrl-bar">
  {seg_pre}
  <label for="pb-prior">先验 P(D): <strong id="pb-pv">{prior:.1f}%</strong>
    <input id="pb-prior" class="lk-slider" type="range" min="1" max="500" value="{pi}" aria-label="调整先验概率百分比">
  </label>
  <label for="pb-tpr">真阳 P(+|D): <strong id="pb-tv">{tpr:.1f}%</strong>
    <input id="pb-tpr" class="lk-slider" type="range" min="500" max="999" value="{ti}" aria-label="调整灵敏度真阳性率">
  </label>
  <label for="pb-fpr">假阳 P(+|D̄): <strong id="pb-fv">{fpr:.1f}%</strong>
    <input id="pb-fpr" class="lk-slider" type="range" min="1" max="300" value="{fi}" aria-label="调整假阳性误报率">
  </label>
  <button type="button" id="pb-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar">
  <span class="lk-kpi" id="pb-prior-r">先验 P(D) = {prior:.1f}%</span>
  <span class="lk-kpi" id="pb-pos">全概率 P(+) = {p_pos * 100:.2f}%</span>
  <span class="lk-kpi" id="pb-post">后验 P(D|+) = {post:.1f}%</span>
  <span class="lk-kpi" id="pb-cmp">P(+|D)={tpr:.1f}% vs P(D|+)={post:.1f}%</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <details class="ve-notes"><summary>查看要点说明</summary>
  <ol class="ve-cap">
    <li>预设给出示例参数。D 表示患病、次品或垃圾邮件，+ 表示系统判为阳性。方形图中，宽表示先验概率，高表示条件概率。</li>
    <li>先将真阳和假阳的面积相加，得到全部阳性占总体的比例。若区域窄于一个像素，请看图上方的面积读数。</li>
    <li>条形图中，只看判为阳性的样本。真阳占比 TP / (TP + FP) 就是后验概率。两种条件概率可以碰巧相等，不能随意交换条件和事件。</li>
  </ol>
  </details>
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" data-zoom-view="0 0 368 668" role="img" aria-label="贝叶斯单位正方形面积占比与逆概率图">
      <title>贝叶斯单位正方形马赛克与阳性拆条</title>
      <desc>单位正方形面积切分与放大阳性面积条，直击真阳 TP 与假阳 FP 面积差距</desc>
      {_defs_4layer("pbr")}
      <rect data-zoom-canvas="" width="640" height="400" rx="10" fill="var(--surface)" stroke="var(--border)"/>
      <rect data-zoom-canvas="" width="640" height="400" rx="10" fill="url(#pbr-dots)"/>
      <g data-s="1">
        <path d="M58 64H310V316H58Z" fill="none" stroke="var(--text)" stroke-width="2"/>
        <path id="pb-dcol" d="M58 64h{252 * p_d}v{252 * (1 - ti / 1000)}H58Z" fill="url(#pbr-g-info)"/>
        <text class="ts lk-halo" id="pb-dlbl" x="58" y="344">P(D) = {prior:.1f}%</text>
        <text class="ts lk-halo" id="pb-ndlbl" x="310" y="344" text-anchor="end">P(D̄) = {100 - prior:.1f}%</text>
      </g>
      <g data-s="2">
        <rect id="pb-tp" x="58" y="{316 - 252 * ti / 1000}" width="{252 * p_d}" height="{252 * ti / 1000}" fill="var(--accent)"/>
        <rect id="pb-fp" x="{58 + 252 * p_d}" y="{316 - 252 * fi / 1000}" width="{252 * (1 - p_d)}" height="{252 * fi / 1000}" fill="var(--text-dim)" fill-opacity="0.65"/>
        <line id="pb-lead-tp" x1="{58 + 126 * p_d}" y1="{316 - 252 * ti / 1000}" x2="85" y2="43" stroke="var(--accent)" stroke-width="1.2"/>
        <text class="ts lk-halo" id="pb-tplbl" x="58" y="35">TP = {tp * 100:.4f}%</text>
        <text class="ts lk-halo" id="pb-fplbl" x="310" y="35" text-anchor="end">FP = {fp * 100:.4f}%</text>
      </g>
      <g data-s="3" data-zoom-shift="translate(-298 324)">
        <rect x="352" y="64" width="260" height="252" rx="8" fill="var(--bg)" fill-opacity="0.58" stroke="var(--border-bright)" stroke-width="1.4"/>
        <text class="th lk-halo" x="482" y="96" text-anchor="middle">只看阳性样本</text>
        <rect id="pb-restbar" x="{378 + 2.08 * post}" y="132" width="{208 - 2.08 * post}" height="44" fill="var(--text-dim)" fill-opacity="0.55"/>
        <rect id="pb-postbar" x="378" y="132" width="{post * 2.08}" height="44" rx="0" fill="var(--accent)"/>
        <text class="ts lk-halo" id="pb-pp" x="427" y="198" text-anchor="middle">真阳比例</text>
        <text class="ts lk-halo" id="pb-np" x="537" y="198" text-anchor="middle">假阳比例</text>
        <text class="ve-el lk-halo" id="pb-posttxt" x="482" y="246" text-anchor="middle">P(D|+) = {post:.1f}%</text>
        <text class="ts lk-halo" id="pb-cmptxt" x="482" y="284" text-anchor="middle">P(+|D)={tpr:.1f}% vs P(D|+)={post:.1f}%</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>全概率 <strong><i class="lk-var">P</i>(+) = <i class="lk-var">P</i>(<i class="lk-var">D</i>)<i class="lk-var">P</i>(+|<i class="lk-var">D</i>) + <i class="lk-var">P</i>(<i class="lk-var">D&#772;</i>)<i class="lk-var">P</i>(+|<i class="lk-var">D&#772;</i>)</strong> 是总阳性面积；<strong><i class="lk-var">P</i>(<i class="lk-var">D</i>|+) = TP / (TP + FP)</strong>，切忌把检测灵敏度 <i class="lk-var">P</i>(+|<i class="lk-var">D</i>) 直接当成阳性样本中目标事件的概率 <i class="lk-var">P</i>(<i class="lk-var">D</i>|+)。</figcaption>
</figure>"""
    js = _lab(
        r"""
const presets={rare_disease:[10,990,50],machine_defect:[50,950,30],spam_filter:[200,920,20]};
const ids=['pb-prior','pb-tpr','pb-fpr'];
// Returning to the lesson's example should agree with Reset.
const startPreset=document.querySelector('#pb-preset button[aria-pressed="true"]');
if(startPreset) presets[startPreset.getAttribute('data-val')]=ids.map(number);
const pct=(p,n=1)=>fmt(p*100,n)+'%';
function draw(){
  const [a,b,c]=ids.map(number);
  const p=a/1000,t=b/1000,f=c/1000;
  const tp=a*b,fp=(1000-a)*c,post=tp/(tp+fp);
  text('pb-pv',pct(p));
  text('pb-tv',pct(t));
  text('pb-fv',pct(f));
  const w=252*p;
  set('pb-dcol',{d:'M58 64h'+w+'v'+(252*(1-t))+'H58Z'});
  set('pb-tp',{width:w,y:316-252*t,height:252*t});
  set('pb-fp',{x:58+w,width:252-w,y:316-252*f,height:252*f});
  set('pb-lead-tp',{x1:58+w/2,y1:316-252*t});
  set('pb-postbar',{width:208*post});
  set('pb-restbar',{x:378+208*post,width:208*(1-post)});
  text('pb-dlbl','P(D) = '+pct(p));
  text('pb-ndlbl','P(D̄) = '+pct(1-p));
  text('pb-tplbl','TP = '+pct(tp/1e6,4));
  text('pb-fplbl','FP = '+pct(fp/1e6,4));
  text('pb-pp','TP '+pct(post,2));
  text('pb-np','FP '+pct(1-post,2));
  text('pb-posttxt','P(D|+) = '+pct(post,2));
  text('pb-cmptxt','P(+|D) = '+pct(t));
  text('pb-prior-r','P(D) = '+pct(p));
  text('pb-pos','P(+) = '+pct((tp+fp)/1e6,4));
  text('pb-post','P(D|+) = '+pct(post,2));
  text('pb-cmp','P(+|D) '+(a*b+(1000-a)*c===1000*a?'=':'≠')+' P(D|+)');
}
bind('pb-reset',draw,(id,v)=>{
  ids.forEach((key,i)=>{el(key).value=String(presets[v][i]);});
});
"""
    )
    return _doc(
        register="paper",
        title="贝叶斯单位正方形面积图与逆概率对比器",
        subtitle="拖动先验 P(D)、灵敏度 P(+|D) 与假阳率 P(+|D̄)，直观打破“基数谬误”",
        body_html=body,
        script_js=_bilingual_script(
            js,
            lesson=params,
            labels=["Prior P(D)", "Sensitivity P(+|D)", "False positives P(+|D̄)"],
            texts={
                "head title, .kit-head h1": "Bayes’ rule in a unit square",
                ".kit-sub": "Vary the prior, sensitivity, and false-positive rate to see how the base rate affects the posterior",
                '#pb-preset [data-val="rare_disease"]': "Rare disease",
                '#pb-preset [data-val="machine_defect"]': "Defects",
                '#pb-preset [data-val="spam_filter"]': "Spam",
                "#pb-reset": "Reset",
                "#pb-prior-r": "P(D) = 1.0%",
                "#pb-pos": "P(+) = 5.94%",
                "#pb-post": "P(D|+) = 16.7%",
                "svg title": "Unit square and positive cases",
                "desc": "The bar compares true and false positives after rescaling their combined area to one.",
                'text[x="482"][y="96"]': "Positive cases",
                "#pb-pp": "True positives",
                "#pb-np": "False positives",
                "figcaption": "Total positive area P(+) = P(D)P(+|D) + P(D̄)P(+|D̄). The posterior P(D|+) = TP / (TP + FP). Sensitivity P(+|D) alone cannot tell us how often a positive case has the target condition.",
                "summary": "How to read this",
                ".ve-cap > li": [
                    "D denotes a disease, a defect, or spam. A plus sign means the system flags the case. Widths in the square show prior probabilities. Heights show conditional probabilities.",
                    "Add the true-positive and false-positive areas to find the fraction of the whole population that tests positive. The labels give exact areas even for regions narrower than one pixel.",
                    "In the bar, TP and FP have total area one after rescaling. The TP share gives the posterior. The two conditional probabilities can agree by coincidence. Reversing them in general is invalid.",
                ],
            },
            aria={
                "#pb-preset": "Choose an example",
                "#pb-prior": "Set the prior as a percentage",
                "#pb-tpr": "Set the true-positive rate",
                "#pb-fpr": "Set the false-positive rate",
                "#pb-reset": "Reset",
                "svg.ve-svg": "Prior area and posterior probability",
            },
        ),
    )


def _build_prob_dist_family_explorer(params: dict[str, Any]) -> str:
    dist = _safe_str(params.get("dist"), "norm")
    if dist not in ("binom", "pois", "exp", "norm", "chi2", "t", "f"):
        dist = "norm"
    p1 = _safe_float(params.get("p1"), 0.0, -3.0, 20.0)
    p2 = _safe_float(params.get("p2"), 1.0, 0.1, 20.0)
    tail = _safe_str(params.get("tail"), "right")
    if tail not in ("left", "two", "right"):
        tail = "right"
    alpha = _safe_float(params.get("alpha"), 0.05, 0.01, 0.25)
    i1, i2, ia = int(round(p1 * 10)), int(round(p2 * 10)), int(round(alpha * 100))
    seg_dist = _seg_group(
        "pd-dist",
        "选择经典概率分布族",
        [
            ("binom", "B(n,p)"),
            ("pois", "P(λ)"),
            ("exp", "E(λ)"),
            ("norm", "N(μ,σ²)"),
            ("chi2", "χ²(n)"),
            ("t", "t(n)"),
            ("f", "F(n₁,n₂)"),
        ],
        dist,
    )
    seg_tail = _seg_group(
        "pd-tail",
        "选择分位数尾部方向",
        [("left", "左尾"), ("two", "双尾"), ("right", "右尾 α")],
        tail,
    )
    body = f"""<section class="ctrl-bar">
  {seg_dist}
  <label for="pd-p1">参数 1: <strong id="pd-v1">{p1:.1f}</strong>
    <input class="lk-slider" id="pd-p1" type="range" min="-30" max="200" value="{i1}" aria-label="调整分布主参数 p1">
  </label>
  <label for="pd-p2">参数 2: <strong id="pd-v2">{p2:.1f}</strong>
    <input class="lk-slider" id="pd-p2" type="range" min="1" max="200" value="{i2}" aria-label="调整分布副参数 p2">
  </label>
  {seg_tail}
  <label for="pd-alpha">显著性 &alpha;: <strong id="pd-av">{alpha:.2f}</strong>
    <input class="lk-slider" id="pd-alpha" type="range" min="1" max="25" value="{ia}" aria-label="调整尾部概率 alpha">
  </label>
  <button type="button" id="pd-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <div class="lk-kpi"><span>期望 E(X)</span><strong id="pd-k-ex">—</strong></div>
  <div class="lk-kpi"><span>方差 Var(X)</span><strong id="pd-k-vr">—</strong></div>
  <div class="lk-kpi"><span>分位点</span><strong id="pd-k-q">—</strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="七大常见概率分布曲线、密度峰值与分位数尾部图">
      <title>七大概率分布族 PMF/PDF 与临界分位数图</title>
      <desc>对比离散分布柱图与连续密度曲线，展示 f(x)&gt;1 合法性与三种抽样分布的上侧 α 分位数</desc>
      {_defs_4layer("pd")}
      <rect x="0" y="0" width="640" height="400" fill="url(#pd-dots)"></rect>
      <line x1="60" y1="316" x2="588" y2="316" stroke="var(--border-bright,#8a8175)" stroke-width="1.8" marker-end="url(#pd-ah-txt)"></line>
      <line x1="60" y1="340" x2="60" y2="38" stroke="var(--border-bright,#8a8175)" stroke-width="1.8" marker-end="url(#pd-ah-txt)"></line>
      <g data-s="1">
        <path id="pd-ref" fill="none" stroke="var(--text-2,#4c463f)" stroke-dasharray="5 4" stroke-width="1.8" d="" style="display: none;"></path>
        <g id="pd-bars"></g>
        <path id="pd-curve" fill="none" stroke="var(--accent,#b6572b)" stroke-width="3" d="M60 316"></path>
        <text class="ts" id="pd-gt1" x="54" y="30">分布</text>
        <text class="ts" id="pd-ymax" x="74" y="67">纵轴</text>
      </g>
      <g data-s="2">
        <path id="pd-shade1" fill="url(#pd-g-info)" stroke="none" d=""></path>
        <path id="pd-shade2" fill="url(#pd-g-info)" stroke="none" d=""></path>
        <line id="pd-critL" x1="320" y1="60" x2="320" y2="316" stroke="var(--info,#1e4e79)" stroke-dasharray="5 4" stroke-width="2" style="display: none;"></line>
        <line id="pd-critR" x1="452" y1="60" x2="452" y2="316" stroke="var(--info,#1e4e79)" stroke-dasharray="5 4" stroke-width="2"></line>
        <text class="ve-el" id="pd-clbl" x="592" y="30" text-anchor="end">上侧分位线</text>
      </g>
      <g data-s="3">
        <line id="pd-meanL" x1="320" y1="80" x2="320" y2="316" stroke="var(--ok,#1e6f43)" stroke-dasharray="4 3" stroke-width="1.8"></line>
        <text class="ts" id="pd-xmin" x="60" y="340">0</text>
        <text class="ts" id="pd-xmax" x="580" y="340" text-anchor="end">x</text>
        <text class="ts" id="pd-mlbl" x="320" y="340" text-anchor="middle">E(X)</text>
        <rect x="60" y="354" width="520" height="8" fill="var(--border-bright)"/>
        <rect id="pd-lmass" x="60" y="354" width="0" height="8" fill="var(--info)"/>
        <rect id="pd-rmass" x="580" y="354" width="0" height="8" fill="var(--info)"/>
        <text class="ts" id="pd-mass" x="320" y="386" text-anchor="middle">左右尾概率</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>横轴取观察窗口。竖线标出窗内分位点及存在的均值，窗外分位点用箭头提示。下方概率条按完整分布计算。连续密度非负且积分为一，局部可大于一。</figcaption>
  <ol class="ve-cap">
    <li>参数栏显示生效值。自由度和试验次数就近取正整数，概率最多为一，速率至少为 0.1。正态分布第二个滑块控制标准差。t 分布图中灰色虚线为标准正态密度。</li>
    <li>分位点取累积概率首次达到或超过目标的最小横坐标。左尾取 α 分位，右尾取 1−α 分位，双尾各用 α/2。离散阴影只计严格越过界点的概率，可能小于目标。</li>
    <li>柱高表示点概率，泊松右端截去极小尾部。密度在零点右侧无界时只显示至标明的高度。自由度太小时，均值或方差可能没有有限值。</li>
  </ol>
</figure>
<div class="readout">
  <span class="pill" id="pd-ex">E(X)</span>
  <span class="pill" id="pd-var">Var(X)</span>
  <span class="pill" id="pd-fmax">峰值</span>
  <span class="pill" id="pd-crit">分位点</span>
</div>"""
    js = _lab(
        _DISTRIBUTION_JS
        + r"""
function draw(){
  const ds=selected['pd-dist'], tail=selected['pd-tail'];
  const v=number('pd-p1')/10,w=number('pd-p2')/10,alpha=number('pd-alpha')/100;
  const a=Math.max(1,Math.round(v)),b=Math.max(1,Math.round(w)),rate=Math.max(.1,v);
  const unit=tail==='two'?alpha/2:alpha;
  const qstr=q=>Math.abs(q)>0&&Math.abs(q)<.001?q.toExponential(4):fmt(q,5);
  let lo=0,hi,peak,e=null,variance=null,pdf,cdf,cap,label,p1,p2='—';
  let qL=null,qR=null,lt=0,rt=0;
  const px=x=>60+520*(x-lo)/(hi-lo);
  const py=y=>316-230*Math.min(y/cap,1);
  const bars=el('pd-bars');
  while (bars.firstChild) bars.removeChild(bars.firstChild);
  for (const name of ['pd-curve','pd-shade1','pd-shade2','pd-ref']) set(name,{d:''});
  el('pd-ref').style.display=ds==='t'?'inline':'none';
  const discrete=ds==='binom'||ds==='pois';
  if (discrete){
    const masses=[];
    if (ds==='binom'){
      const p=Math.min(w,1);
      p1='n = '+a;p2='p = '+fmt(p,1);
      label='B('+a+', '+fmt(p,1)+')';
      e=a*p;variance=e*(1-p);
      masses.push(1);
      for (let n=1;n<=a;n++){
        masses.push(0);
        for (let j=n;j>=0;j--) masses[j]=(1-p)*masses[j]+p*(j?masses[j-1]:0);
      }
    }else{
      p1='λ = '+fmt(rate,1);
      label='Poisson('+fmt(rate,1)+')';
      e=variance=rate;
      let mass=Math.exp(-rate);
      for (let j=0;j<=Math.ceil(rate+9*Math.sqrt(rate)+15);j++){
        masses.push(mass);
        mass*=rate/(j+1);
      }
    }
    const cut=p=>{
      let sum=0;
      for (let k=0;k<masses.length;k++){
        sum+=masses[k];
        if (sum>=p-3e-15) return k;
      }
      throw Error('PMF support');
    };
    if (tail!=='right') qL=cut(unit);
    if (tail!=='left') qR=cut(1-unit);
    peak=cap=Math.max(...masses);
    lo=-.5;hi=masses.length-.5;
    const bw=.8*520/masses.length;
    masses.forEach((p,k)=>{
      const left=qL!==null&&k<qL,right=qR!==null&&k>qR;
      if (left) lt+=p;
      if (right) rt+=p;
      const bar=document.createElementNS(bars.namespaceURI,'rect');
      const attrs={x:px(k)-bw/2,y:py(p),width:bw,height:230*p/cap,
                   fill:left||right?'var(--info)':'var(--accent)','fill-opacity':.82};
      for (const key in attrs) bar.setAttribute(key,String(attrs[key]));
      bars.appendChild(bar);
    });
  }else{

    if (ds==='norm'){
      p1='μ = '+fmt(v,1);p2='σ = '+fmt(w,1);
      label='N('+fmt(v,1)+', '+fmt(w*w)+')';
      e=v;variance=w*w;lo=v-4*w;hi=v+4*w;
      pdf=x=>normal((x-v)/w)/w;
      cdf=x=>Phi((x-v)/w);
      peak=cap=pdf(v);
    }else if (ds==='exp'){
      p1='λ = '+fmt(rate,1);
      label='Exp('+fmt(rate,1)+')';
      e=1/rate;variance=e*e;hi=6/rate;
      pdf=x=>rate*Math.exp(-rate*x);
      cdf=x=>x<=0?0:-Math.expm1(-rate*x);
      peak=cap=rate;
    }else if (ds==='chi2'){
      p1='ν = '+a;
      label='χ²('+a+')';
      e=a;variance=2*a;hi=a+4*Math.sqrt(2*a)+4;
      const l=a/2;
      pdf=x=>x===0?(a===1?cap:a===2?.5:0):
          Math.exp((l-1)*Math.log(x)-x/2-l*Math.LN2-logGamma(l));
      cdf=x=>1-gammaTail(l,x/2);
      peak=a===1?null:pdf(a-2);
      cap=peak===null?2:peak;
    }else if (ds==='t'){
      p1='ν = '+a;
      label='t('+a+')';
      if (a>1) e=0;
      if (a>2) variance=a/(a-2);
      const k=Math.exp(logGamma((a+1)/2)-logGamma(a/2))/Math.sqrt(a*Math.PI);
      pdf=x=>k*Math.pow(1+x*x/a,-(a+1)/2);
      cdf=x=>tcdf(x,a);
      peak=k;cap=normal(0);
      hi=a<3?9:6;lo=-hi;
    }else{
      p1='ν₁ = '+a;p2='ν₂ = '+b;
      label='F('+a+', '+b+')';
      if (b>2) e=b/(b-2);
      if (b>4) variance=2*e*e*(a+b-2)/(a*(b-4));
      const l=a/2,h=b/2;
      const logC=logGamma(l+h)-logGamma(l)-logGamma(h)+l*Math.log(a/b);
      pdf=x=>x===0?(a===1?cap:a===2?1:0):
          Math.exp(logC+(l-1)*Math.log(x)-(l+h)*Math.log1p(x*a/b));
      cdf=x=>x<=0?0:betaCDF(l,h,x*a/(b+x*a));
      peak=a===1?null:pdf((a-2)*b/(a*(b+2)));
      cap=peak===null?2:peak;
      hi=b<=4?10:7;
    }
    if (tail!=='right'){qL=inv(cdf,unit);lt=unit;}
    if (tail!=='left'){qR=inv(cdf,1-unit);rt=unit;}
    function poly(f,x0,x1,shade=false){
      if (!(x1>x0)) return '';
      const n=Math.ceil(300*(x1-x0)/(hi-lo));
      const points=Array.from({length:n+1},(_,i)=>x0+(x1-x0)*i/n);
      if (peak===null){
        for (let j=1;j<=20;j++) points.push(x0+(x1-x0)*Math.pow(.5,j));
        points.sort((a,b)=>a-b);
      }
      let d=shade?'M'+px(x0)+' 316':'';
      for (const x of points) d+=(d?'L':'M')+fmt(px(x),3)+' '+fmt(py(f(x)),3);
      return shade?d+'L'+px(x1)+' 316Z':d;
    }
    set('pd-curve',{d:poly(pdf,lo,hi)});
    if (ds==='t') set('pd-ref',{d:poly(normal,lo,hi)});
    if (qL!==null) set('pd-shade1',{d:poly(pdf,lo,Math.min(hi,qL),true)});
    if (qR!==null) set('pd-shade2',{d:poly(pdf,Math.max(lo,qR),hi,true)});
  }

  function mark(id,x){
    const show=x!==null&&x>=lo&&x<=hi;
    el(id).style.display=show?'inline':'none';
    // Clear the previous cutoff when this tail or moment is absent.
    const pos=show?px(x):60;
    set(id,{x1:pos,x2:pos,y1:78});
  }
  mark('pd-critL',qL);
  mark('pd-critR',qR);
  mark('pd-meanL',e);
  set('pd-lmass',{width:520*lt});
  set('pd-rmass',{x:580-520*rt,width:520*rt});
  const cuts=[qL,qR].filter(q=>q!==null);
  const render=q=>discrete?String(q):qstr(q);
  const show=cuts.map(render).join(', ');
  const read=x=>x===null?(inEnglish?'No finite value':'无有限值'):fmt(x,4);
  text('pd-k-ex',read(e));
  text('pd-k-vr',read(variance));
  text('pd-k-q',show);
  text('pd-ex','E(X) = '+read(e));
  text('pd-var','Var(X) = '+read(variance));
  text('pd-mlbl','E(X) = '+read(e));
  text('pd-crit','q = '+show);
  text('pd-v1',p1);
  text('pd-v2',p2);
  text('pd-av',fmt(alpha));
  el('pd-p2').disabled=p2==='—';
  text('pd-fmax',peak===null?(inEnglish?'Unbounded density':'密度无界'):(discrete?'max p = ':'max f = ')+fmt(peak,5));
  text('pd-gt1',label);
  text('pd-ymax',(peak===null?'↑ ':'')+(discrete?'p':'f')+' · '+fmt(cap,5));
  text('pd-clbl','q = '+cuts.map(q=>(q<lo?'← ':q>hi?'→ ':'')+render(q)).join(', '));
  text('pd-xmin',discrete?'k = 0':'x = '+fmt(lo,3));
  text('pd-xmax',discrete?'k = '+(hi-.5):'x = '+fmt(hi,3));
  text('pd-mass','P(L) = '+fmt(lt,5)+'     P(R) = '+fmt(rt,5)+'     α = '+fmt(alpha));
}
bind('pd-reset',draw);
"""
    )
    return _doc(
        register="instrument",
        title="七大概率分布族 PMF/PDF 与分位数探索器",
        subtitle="切换二项/泊松/指数/正态/卡方/t/F 分布，比较期望、方差和两尾概率",
        body_html=body,
        script_js=_bilingual_script(
            js,
            lesson=params,
            labels=["Parameter 1", "Parameter 2", "Level α"],
            texts={
                "head title, .kit-head h1": "Mass, density and quantiles for seven distributions",
                ".kit-sub": "Compare means, variances and tails for binomial, Poisson, exponential, normal, chi-square, t and F distributions",
                '#pd-tail [data-val="left"]': "Left",
                '#pd-tail [data-val="two"]': "Both",
                '#pd-tail [data-val="right"]': "Right α",
                "#pd-reset": "Reset",
                ".lk-kpi > span": [
                    "Mean E(X)",
                    "Variance Var(X)",
                    "Quantiles",
                ],
                "svg title": "Quantiles for discrete and continuous laws",
                "desc": "Bars show probability masses. Curves show densities which may exceed one. Markers locate the chosen quantiles.",
                "#pd-gt1": "Distribution",
                "#pd-ymax": "Scale",
                "#pd-clbl": "Upper quantile",
                "#pd-mass": "Tail probabilities",
                "figcaption": "Vertical lines locate quantiles and any finite mean within the window. Arrows indicate off-screen quantiles. The bar uses the full distribution. A density is nonnegative and integrates to one. Its height can exceed one.",
                "summary": "How to read this",
                ".ve-cap > li": [
                    "The controls show the effective parameters. Degrees of freedom and trial counts round to positive integers. Probabilities stop at one and rates start at 0.1. For a normal law, the second slider sets the standard deviation. The gray dashed reference on the t plot is the standard normal.",
                    "Use the first point whose cumulative probability reaches or exceeds the target. The targets are α on the left and 1−α on the right. For two tails use α/2 per side. Discrete shading excludes the boundary, so the shaded probability can be smaller.",
                    "Bar heights show point masses. The chart omits a small part of the Poisson tail. Densities unbounded near zero appear up to the marked height. Low degrees of freedom may preclude a finite mean or variance.",
                ],
                "#pd-fmax": "Peak",
                "#pd-crit": "Quantiles",
            },
            aria={
                "#pd-dist": "Choose a distribution",
                "#pd-p1": "Adjust the first parameter",
                "#pd-p2": "Adjust the second parameter",
                "#pd-tail": "Choose the tail",
                "#pd-alpha": "Set the tail probability",
                "#pd-reset": "Reset",
                "svg.ve-svg": "Mass, density and tail probabilities",
            },
        ),
    )


def _build_prob_2d_slice_marginal(params: dict[str, Any]) -> str:
    mode = _safe_str(params.get("mode"), "triangle")
    if mode not in ("triangle", "trapezoid", "rect_indep", "conv_sum"):
        mode = "triangle"
    axis = _safe_str(params.get("axis"), "fx")
    if axis not in ("fx", "fy"):
        axis = "fx"
    pos = _safe_float(params.get("pos"), 0.50, 0.05, 1.95)
    pos_i = int(round(pos * 100))
    seg_mode = _seg_group(
        "p2-mode",
        "选择二维联合分布支集形状",
        [
            ("triangle", "三角形 0<x<y<1"),
            ("trapezoid", "梯形非独立域"),
            ("rect_indep", "独立矩形域"),
            ("conv_sum", "和分布卷积"),
        ],
        mode,
    )
    seg_axis = _seg_group(
        "p2-axis", "选择求边缘密度方向", [("fx", "求边缘 fₓ(x)"), ("fy", "求边缘 fᵧ(y)")], axis
    )
    body = f"""<section class="ctrl-bar">
  {seg_mode}
  {seg_axis}
  <label for="p2-pos">切片坐标: <strong id="p2-pv">{pos:.2f}</strong>
    <input class="lk-slider" id="p2-pos" type="range" min="5" max="195" value="{pos_i}" aria-label="滑动二维联合分布切片线">
  </label>
  <button type="button" id="p2-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <div class="lk-kpi"><span>切片坐标</span><strong id="p2-k-c">—</strong></div>
  <div class="lk-kpi"><span>积分上下限</span><strong id="p2-k-l">—</strong></div>
  <div class="lk-kpi"><span>边缘 / 卷积密度</span><strong id="p2-k-v">—</strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="二维联合支集切片与边缘/卷积密度联动画板">
      <title>二维联合支集切片与边缘/卷积密度图</title>
      <desc>左侧展示二维联合分布支集与动态穿线，右侧同步绘制边缘密度 fₓ/fᵧ 或卷积三角波 f(z)</desc>
      {_defs_4layer("p2")}
      <rect x="0" y="0" width="640" height="400" fill="url(#p2-dots)"></rect>
      <line x1="40" y1="316" x2="322" y2="316" stroke="var(--border-bright,#8a8175)" stroke-width="1.6" marker-end="url(#p2-ah-txt)"></line>
      <line x1="54" y1="348" x2="54" y2="48" stroke="var(--border-bright,#8a8175)" stroke-width="1.6" marker-end="url(#p2-ah-txt)"></line>
      <g data-s="1">
        <polygon id="p2-dom" points="54,316 178,192 54,192" fill="url(#p2-g-acc)" stroke="var(--text)" stroke-width="2"></polygon>
        <text class="th" id="p2-dtitle" x="179" y="35" text-anchor="middle">联合密度</text>
        <text class="ts" x="178" y="341" text-anchor="middle">1</text>
        <text class="ts" x="302" y="341" text-anchor="middle">2</text>
        <text class="ts" x="324" y="309">x</text>
        <text class="ts" x="30" y="196">1</text>
        <text class="ts" x="30" y="72">2</text>
        <text class="ts" x="35" y="45">y</text>
        <line id="p2-guide" stroke="var(--info)" stroke-dasharray="4 3" stroke-width="1.2" x1="116" y1="68" x2="116" y2="316"/>
      </g>
      <g data-s="2">
        <line id="p2-slice" x1="168" y1="156" x2="168" y2="236" stroke="var(--info,#1e4e79)" stroke-width="3"></line>
        <circle id="p2-in" cx="168" cy="236" r="6" fill="var(--ok,#1e6f43)" filter="url(#p2-glow)"></circle>
        <circle id="p2-out" cx="168" cy="156" r="6" fill="var(--accent,#b6572b)" filter="url(#p2-glow)"></circle>
        <text class="ts" id="p2-slbl" x="196" y="366" text-anchor="middle">穿入→穿出定限</text>
      </g>
      <g data-s="3">
        <rect x="352" y="54" width="262" height="318" rx="10" fill="var(--surface,#fff)" stroke="var(--border-bright,#8a8175)" stroke-width="1.6"></rect>
        <line x1="378" y1="286" x2="594" y2="286" stroke="var(--border-bright,#8a8175)" stroke-width="1.4" marker-end="url(#p2-ah-txt)"></line>
        <line x1="378" y1="286" x2="378" y2="108" stroke="var(--border-bright,#8a8175)" stroke-width="1.4" marker-end="url(#p2-ah-txt)"></line>
        <path id="p2-mcurve" fill="none" stroke="var(--accent)" stroke-width="3" d="M378 124L476 286H574"></path>
        <circle id="p2-openL" cx="378" cy="124" r="3" fill="var(--surface)" stroke="var(--accent)"/>
        <circle id="p2-openR" cx="476" cy="286" r="3" fill="var(--surface)" stroke="var(--accent)"/>
        <circle id="p2-mdot" cx="427" cy="205" r="5.5" fill="var(--info)" filter="url(#p2-glow)"></circle>
        <text class="th" id="p2-rtitle" x="483" y="90" text-anchor="middle">边缘密度</text>
        <text class="ts" id="p2-rval" x="483" y="354" text-anchor="middle">f = 1.00</text>
        <path d="M374 205h8 M374 124h8 M476 283v6 M574 283v6" stroke="var(--text-2)"/>
        <text class="ts" x="362" y="209">1</text>
        <text class="ts" x="362" y="128">2</text>
        <text class="ts" x="476" y="303" text-anchor="middle">1</text>
        <text class="ts" x="574" y="303" text-anchor="middle">2</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>四种模式都在图示区域内均匀取点。固定 x 时沿 y 积分，固定 y 时沿 x 积分。求和的密度时，沿斜线对一个坐标积分。支集外密度取零。</figcaption>
  <ol class="ve-cap">
    <li>三角形 0 &lt; x &lt; y &lt; 1 的密度为 2。两个坐标都可在 0 与 1 之间取值，但 x 大于 y 的区域没有质量，所以两者不独立。</li>
    <li>梯形满足 0 &lt; x &lt; 1 和 0 &lt; y &lt; x + 0.5，面积为 1。密度可以大于一。这里取开区域，边缘密度在投影区间的端点取零，空心点表示单侧极限。</li>
    <li>单位正方形内均匀取点给出两个独立均匀变量。求和时在 x + y = z 上积分，两个按钮分别选择对 y 或 x 积分。切片在 z = 1 处换段。</li>
  </ol>
</figure>
<div class="readout">
  <span class="pill" id="p2-coord">—</span>
  <span class="pill" id="p2-lo">—</span>
  <span class="pill" id="p2-hi">—</span>
  <span class="pill" id="p2-val">—</span>
</div>"""
    js = _lab(
        r"""
function draw(){
  const kind=selected['p2-mode'],fx=selected['p2-axis']==='fx',u=number('p2-pos')/100;
  const tri=kind==='triangle',trap=kind==='trapezoid',sum=kind==='conv_sum';
  const px=x=>54+124*x,py=y=>316-124*y;
  const xy=(x,y)=>[px(x),py(y)];
  const uv=(x,y)=>[378+98*x,286-81*y];
  const label=sum?'z':fx?'x':'y',vary=fx?'y':'x';
  const end=sum?2:trap&&!fx?1.5:1;
  const region=tri?[[0,0],[1,1],[0,1]]:[[0,0],[1,0],[1,trap?1.5:1],[0,trap?.5:1]];
  set('p2-dom',{points:region.map(v=>xy(...v).join(',')).join(' ')});
  const c=tri?2:1;
  text('p2-dtitle','f(x,y) = '+c);
  const a=sum?Math.max(0,u-1):tri&&fx?u:trap&&!fx?Math.max(0,u-.5):0;
  const b=sum?Math.min(1,u):tri&&!fx?u:trap&&fx?u+.5:1;
  const active=u>0&&u<end;
  const val=active?c*(b-a):0;
  const point=t=>fx?xy(sum?u-t:u,t):xy(t,sum?u-t:u);
  const [x1,y1]=point(a),[x2,y2]=point(b);
  const guide=sum?[...point(0),...point(u)]:[...point(0),...point(2)];
  set('p2-guide',{x1:guide[0],y1:guide[1],x2:guide[2],y2:guide[3]});
  for (const id of ['p2-slice','p2-in','p2-out']) el(id).style.display=active?'inline':'none';
  if (active){
    set('p2-slice',{x1,y1,x2,y2});
    set('p2-in',{cx:x1,cy:y1});
    set('p2-out',{cx:x2,cy:y2});
  }

  const graph=sum?[[0,0],[1,1],[2,0]]:
      tri?(fx?[[0,2],[1,0]]:[[0,0],[1,2]]):
      trap?(fx?[[0,.5],[1,1.5]]:[[0,1],[.5,1],[1.5,0]]):
      [[0,1],[1,1]];
  const poly=graph.map(p=>uv(...p).join(' ')).join('L');
  set('p2-mcurve',{d:'M'+poly+(sum?'':'M'+uv(end,0).join(' ')+'L574 286')});
  for (const [id,[x,y]] of [['p2-openL',graph[0]],['p2-openR',graph[graph.length-1]]]){
    el(id).style.display=y>0?'inline':'none';
    const [cx,cy]=uv(x,y);
    set(id,{cx,cy});
  }
  const [cx,cy]=uv(u,val);
  set('p2-mdot',{cx,cy});
  const coord=label+' = '+fmt(u),bounds=active?fmt(a)+' < '+vary+' < '+fmt(b):'∅';
  const value='f'+label.toUpperCase()+'('+fmt(u)+') = '+fmt(val);
  text('p2-pv',fmt(u));
  text('p2-slbl',bounds);
  text('p2-k-c',coord);
  text('p2-k-l',bounds);
  text('p2-k-v',fmt(val));
  text('p2-rtitle',sum?(inEnglish?'Density of the sum':'卷积密度'):(inEnglish?'Marginal density':'边缘密度'));
  text('p2-rval',value);
  text('p2-coord',coord);
  text('p2-lo',active?(inEnglish?'Lower limit ':'下限 ')+fmt(a):(inEnglish?'Empty slice':'切片为空'));
  text('p2-hi',active?(inEnglish?'Upper limit ':'上限 ')+fmt(b):'∅');
  text('p2-val',value);
}
bind('p2-reset',draw);
"""
    )
    return _doc(
        register="blueprint",
        title="二维联合支集切片与边缘/卷积密度图",
        subtitle="滑动切片线追踪穿入穿出积分限，观察零密度区域与卷积分段点",
        body_html=body,
        script_js=_bilingual_script(
            js,
            lesson=params,
            labels=["Slice coordinate"],
            texts={
                "head title, .kit-head h1": "Marginal densities and convolution",
                ".kit-sub": "Move the slice to trace the integration limits, zero density and the change of formula for a sum",
                '#p2-mode [data-val="triangle"]': "Triangle 0<x<y<1",
                '#p2-mode [data-val="trapezoid"]': "Trapezoid",
                '#p2-mode [data-val="rect_indep"]': "Independent rectangle",
                '#p2-mode [data-val="conv_sum"]': "Sum",
                '#p2-axis [data-val="fx"]': "Marginal fₓ(x)",
                '#p2-axis [data-val="fy"]': "Marginal fᵧ(y)",
                "#p2-reset": "Reset",
                ".lk-kpi > span": [
                    "Coordinate",
                    "Integration limits",
                    "Marginal or sum density",
                ],
                "svg title": "Marginal densities and convolution",
                "desc": "The moving slice at left determines the marginal or the triangular density of the sum at right.",
                "#p2-dtitle": "Joint density",
                "#p2-slbl": "Entry and exit points",
                "#p2-rtitle": "Marginal density",
                "figcaption": "Each mode samples uniformly inside the region. Fix x and integrate over y, or fix y and integrate over x. For a sum, integrate over one coordinate along the diagonal. Density is zero outside the support.",
                "summary": "How to read this",
                ".ve-cap > li": [
                    "The triangle 0 < x < y < 1 has density 2. Both coordinates range from zero to one, but the region x > y has no mass, so the coordinates are dependent.",
                    "The trapezoid 0 < x < 1, 0 < y < x + 0.5 has area one. Densities can exceed one. We use open regions and set marginal densities to zero at the projection endpoints. Open circles mark one-sided limits.",
                    "A uniform point in the unit square has independent uniform coordinates. For the sum, integrate along x + y = z. The two buttons select integration over y and x respectively. The limits change form at z = 1.",
                ],
            },
            aria={
                "#p2-mode": "Select the support",
                "#p2-axis": "Select the marginal or integration direction",
                "#p2-pos": "Move the slice",
                "#p2-reset": "Reset",
                "svg.ve-svg": "Support and density at the selected slice",
            },
        ),
    )
