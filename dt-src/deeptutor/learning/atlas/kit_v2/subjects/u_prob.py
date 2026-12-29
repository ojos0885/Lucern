"""University Probability & Statistics Kit v2 interactive template builders (5 templates)."""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path
from typing import Any

from ..shell import (
    _defs_4layer,
    _doc,
    _parse_flag,
    _safe_float,
    _safe_int,
    _safe_str,
    _seg_group,
    _slider,
)


def _lab(script: str) -> str:
    """Use the same control state on first draw, updates and a KC reset."""
    return (
        r"""(function(){
const el = id => document.getElementById(id);
const number = id => Number(el(id).value);
const text = (id,t) => { el(id).textContent=t; };
const set = (id,attrs) => {
  for (const key in attrs) el(id).setAttribute(key,String(attrs[key]));
};
const fmt = (v,n=2) => (Math.abs(v)*Math.pow(10,n)<.5 ? 0 : v).toFixed(n);
const selected = {};
function bind(reset,draw,change,restore){
  const inputs = Array.from(document.querySelectorAll('input'));
  const initial = inputs.map(s=>[s.value,s.checked]);
  const groups = Array.from(document.querySelectorAll('.lk-seg'));
  const buttons = g => Array.from(g.querySelectorAll('button'));
  function pick(g,v){
    selected[g.id]=v;
    for (const b of buttons(g)) b.setAttribute('aria-pressed',String(b.getAttribute('data-val')===v));
  }
  for (const g of groups){
    for (const b of buttons(g)){
      const key=b.getAttribute('data-val');
      if (b.getAttribute('aria-pressed')==='true') selected[g.id]=key;
      b.addEventListener('click',()=>{
        pick(g,key);
        if (change) change(g.id,key);
        draw();
      });
    }
  }
  const start=Object.assign({},selected);
  for (const s of inputs) for (const event of ['input','change']) s.addEventListener(event,draw);
  el(reset).addEventListener('click',()=>{
    inputs.forEach((s,i)=>{
      s.value=initial[i][0];
      if (s.getAttribute('type')==='checkbox') s.checked=initial[i][1];
    });
    for (const g of groups) pick(g,start[g.id]);
    if (restore) restore();
    draw();
  });
  draw();
}
"""
        + script
        + "\n})();"
    )

_DISTRIBUTION_JS = r"""
function logGamma(z){
  const c=[676.5203681218851,-1259.1392167224028,771.32342877765313,-176.61502916214059,
           12.507343278686905,-0.13857109526572,9.98436957801957e-6,1.50563273514931e-7];
  let s=.99999999999980993;
  for (let i=0; i<c.length; i++) s+=c[i]/(z+i);
  const t=z+6.5;
  return .5*Math.log(2*Math.PI)+(z-.5)*Math.log(t)-t+Math.log(s);
}
const safeDen=v=>Math.abs(v)<1e-90 ? 1e-90 : v;
function gammaTail(a,x){
  if (x<=0) return 1;
  const scale=Math.exp(a*Math.log(x)-x-logGamma(a));
  if (x<a+1){
    let term=1/a, sum=term;
    for (let n=1; n<160; n++){
      term*=x/(a+n);
      sum+=term;
      if (term<sum*1e-16) break;
    }
    return 1-sum*scale;
  }
  let b=x+1-a,c=1e90,d=1/b,h=d;
  for (let n=1; n<160; n++){
    const t=n*(a-n);
    b+=2;
    d=1/safeDen(b+t*d);
    c=safeDen(b+t/c);
    h*=d*c;
    if (Math.abs(d*c-1)<1e-15) break;
  }
  return h*scale;
}
function betaCDF(a,b,x){
  if (x<=0) return 0;
  if (x>=1) return 1;
  if (x>(a+1)/(a+b+2)) return 1-betaCDFdirect(b,a,1-x);
  return betaCDFdirect(a,b,x);
}
function betaCDFdirect(a,b,x){
  const scale=Math.exp(logGamma(a+b)-logGamma(a)-logGamma(b)+a*Math.log(x)+b*Math.log1p(-x));
  let d=1/safeDen(1-(a+b)*x/(a+1)), c=1,h=d;
  for (let k=1; k<160; k++){
    const r=a+2*k;
    for (const t of [k*(b-k)*x/(r*(r-1)),-(a+k)*(a+b+k)*x/(r*(r+1))]){
      d=1/safeDen(1+t*d);
      c=safeDen(1+t/c);
      h*=d*c;
    }
    if (Math.abs(d*c-1)<1e-15) break;
  }
  return scale*h/a;
}
function normal(z){return Math.exp(-z*z/2)/Math.sqrt(2*Math.PI);}
function Phi(z){
  const t=gammaTail(.5,z*z/2)/2;
  return z<0?t:1-t;
}
function inv(cdf,p){
  let lo=-1,hi=1;
  while (cdf(lo)>p) lo*=2;
  while (cdf(hi)<p) hi*=2;
  for (let i=0; i<64; i++){
    const m=(lo+hi)/2;
    if (cdf(m)<p) lo=m;
    else hi=m;
  }
  return (lo+hi)/2;
}
function tcdf(x,k){
  const p=betaCDF(k/2,.5,k/(k+x*x))/2;
  return x<0?p:1-p;
}
"""


@cache
def _kit_english() -> dict[str, Any]:
    """Read only packaged, authored labels. The template ID is a dictionary key."""
    path = Path(__file__).resolve().parents[2] / "subjects" / "u_prob" / "kit_en.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _bilingual_script(script: str, template_id: str, lesson: dict[str, Any]) -> str:
    """Set English copy before attaching controls without altering any sibling view."""
    book = _kit_english()
    view = book["templates"][template_id]
    texts = view["texts"].copy()
    caption = lesson.get("subtitle_zh")
    if isinstance(caption, str) and caption in book["headings"]:
        texts[".kit-sub"] = book["headings"][caption]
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
        "pb-preset", "选择贝叶斯面积块经典场景",
        [("rare_disease", "罕见病"), ("machine_defect", "次品"), ("spam_filter", "垃圾邮件")], preset,
    )
    body = f"""<section class="ctrl-bar">
  {seg_pre}
  {_slider("pb-prior", '先验 P(D)', "pb-pv", f"{prior:.1f}%", 1, 500, pi, "调整先验概率百分比")}
  {_slider("pb-tpr", '真阳 P(+|D)', "pb-tv", f"{tpr:.1f}%", 500, 999, ti, "调整灵敏度真阳性率")}
  {_slider("pb-fpr", '假阳 P(+|D̄)', "pb-fv", f"{fpr:.1f}%", 1, 300, fi, "调整假阳性误报率")}
  <button type="button" id="pb-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar">
  <span class="lk-kpi" id="pb-prior-r">先验 P(D) = {prior:.1f}%</span>
  <span class="lk-kpi" id="pb-pos">全概率 P(+) = {p_pos * 100:.2f}%</span>
  <span class="lk-kpi" id="pb-post">后验 P(D|+) = {post:.1f}%</span>
  <span class="lk-kpi" id="pb-cmp">P(+|D)={tpr:.1f}% vs P(D|+)={post:.1f}%</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1"><div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="贝叶斯单位正方形面积占比与逆概率图">
      <title>贝叶斯单位正方形马赛克与阳性拆条</title>
      <desc>单位正方形面积切分与右侧放大阳性面积条，直击真阳 TP 与假阳 FP 面积差距</desc>
      {_defs_4layer("pbr")}
      <rect width="640" height="400" rx="10" fill="var(--surface)" stroke="var(--border)"/>
      <rect width="640" height="400" rx="10" fill="url(#pbr-dots)"/>
      <g data-s="1">
        <path d="M58 64H310V316H58Z" fill="none" stroke="var(--text)" stroke-width="2"/>
        <path id="pb-dcol" d="M58 64h{252*p_d}v{252*(1-ti/1000)}H58Z" fill="url(#pbr-g-info)"/>
        <text class="ts lk-halo" id="pb-dlbl" x="58" y="344">P(D) = {prior:.1f}%</text>
        <text class="ts lk-halo" id="pb-ndlbl" x="310" y="344" text-anchor="end">P(D̄) = {100-prior:.1f}%</text>
      </g>
      <g data-s="2">
        <rect id="pb-tp" x="58" y="{316-252*ti/1000}" width="{252*p_d}" height="{252*ti/1000}" fill="var(--accent)"/>
        <rect id="pb-fp" x="{58+252*p_d}" y="{316-252*fi/1000}" width="{252*(1-p_d)}" height="{252*fi/1000}" fill="var(--text-dim)" fill-opacity="0.65"/>
        <line id="pb-lead-tp" x1="{58+126*p_d}" y1="{316-252*ti/1000}" x2="85" y2="43" stroke="var(--accent)" stroke-width="1.2"/>
        <text class="ts lk-halo" id="pb-tplbl" x="58" y="35">TP = {tp*100:.4f}%</text>
        <text class="ts lk-halo" id="pb-fplbl" x="310" y="35" text-anchor="end">FP = {fp*100:.4f}%</text>
      </g>
      <g data-s="3">
        <rect x="352" y="64" width="260" height="252" rx="8" fill="var(--bg)" fill-opacity="0.58" stroke="var(--border-bright)" stroke-width="1.4"/>
        <text class="th lk-halo" x="482" y="96" text-anchor="middle">只看阳性样本</text>
        <rect id="pb-restbar" x="{378+2.08*post}" y="132" width="{208-2.08*post}" height="44" fill="var(--text-dim)" fill-opacity="0.55"/>
        <rect id="pb-postbar" x="378" y="132" width="{post*2.08}" height="44" rx="0" fill="var(--accent)"/>
        <text class="ts lk-halo" id="pb-pp" x="427" y="198" text-anchor="middle">真阳比例</text>
        <text class="ts lk-halo" id="pb-np" x="537" y="198" text-anchor="middle">假阳比例</text>
        <text class="ve-el lk-halo" id="pb-posttxt" x="482" y="246" text-anchor="middle">P(D|+) = {post:.1f}%</text>
        <text class="ts lk-halo" id="pb-cmptxt" x="482" y="284" text-anchor="middle">P(+|D)={tpr:.1f}% vs P(D|+)={post:.1f}%</text>
      </g>
    </svg></div>
  <figcaption><span class="fig-n"></span>全概率 <strong><i class="lk-var">P</i>(+) = <i class="lk-var">P</i>(<i class="lk-var">D</i>)<i class="lk-var">P</i>(+|<i class="lk-var">D</i>) + <i class="lk-var">P</i>(<i class="lk-var">D&#772;</i>)<i class="lk-var">P</i>(+|<i class="lk-var">D&#772;</i>)</strong> 是总阳性面积；<strong><i class="lk-var">P</i>(<i class="lk-var">D</i>|+) = TP / (TP + FP)</strong>，切忌把检测灵敏度 <i class="lk-var">P</i>(+|<i class="lk-var">D</i>) 直接当成阳性样本中目标事件的概率 <i class="lk-var">P</i>(<i class="lk-var">D</i>|+)。</figcaption>
  <ol class="ve-cap">
    <li>预设给出示例参数。D 表示患病、次品或垃圾邮件，+ 表示系统判为阳性。左图的宽表示先验，高表示各自的条件概率。</li>
    <li>以先验 1%、真阳率 99%、假阳率 5% 为例，真阳占总体的 0.99%，假阳占 4.95%。若区域窄于一个像素，请看图上方的面积读数。</li>
    <li>右图将 TP 与 FP 的面积之和定为一，真阳所占比例才是后验。两种条件概率可以碰巧相等，不能随意交换条件和事件。</li>
  </ol></figure>"""
    js = _lab(
        r"""
const presets={rare_disease:[10,990,50],machine_defect:[50,950,30],spam_filter:[200,920,20]};
const ids=['pb-prior','pb-tpr','pb-fpr'];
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
        script_js=_bilingual_script(js, "prob_bayes_rect_v1", params),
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
        "pd-dist", "选择经典概率分布族",
        [("binom", "B(n,p)"), ("pois", "P(λ)"), ("exp", "E(λ)"), ("norm", "N(μ,σ²)"), ("chi2", "χ²(n)"), ("t", "t(n)"), ("f", "F(n₁,n₂)")], dist,
    )
    seg_tail = _seg_group("pd-tail", "选择分位数尾部方向", [("left", "左尾"), ("two", "双尾"), ("right", "右尾 α")], tail)
    body = f"""<section class="ctrl-bar">
  {seg_dist}
  {_slider("pd-p1", '参数 1', "pd-v1", f"{p1:.1f}", -30, 200, i1, "调整分布主参数 p1")}
  {_slider("pd-p2", '参数 2', "pd-v2", f"{p2:.1f}", 1, 200, i2, "调整分布副参数 p2")}
  {seg_tail}
  {_slider("pd-alpha", '显著性 &alpha;', "pd-av", f"{alpha:.2f}", 1, 25, ia, "调整尾部概率 alpha")}
  <button type="button" id="pd-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <div class="lk-kpi"><span>期望 E(X)</span><strong id="pd-k-ex">—</strong></div>
  <div class="lk-kpi"><span>方差 Var(X)</span><strong id="pd-k-vr">—</strong></div>
  <div class="lk-kpi"><span>分位点</span><strong id="pd-k-q">—</strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1"><div class="frame">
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
    </svg></div>
  <figcaption><span class="fig-n"></span>横轴取观察窗口。竖线标出窗内分位点及存在的均值，窗外分位点用箭头提示。下方概率条按完整分布计算。连续密度非负且积分为一，局部可大于一。</figcaption>
  <ol class="ve-cap">
    <li>参数栏显示生效值。自由度和试验次数就近取正整数，概率最多为一，速率至少为 0.1。正态分布第二个滑块控制标准差。t 分布图中灰色虚线为标准正态密度。</li>
    <li>分位点取累积概率首次达到或超过目标的最小横坐标。左尾取 α 分位，右尾取 1−α 分位，双尾各用 α/2。离散阴影只计严格越过界点的概率，可能小于目标。</li>
    <li>柱高表示点概率，泊松右端截去极小尾部。密度在零点右侧无界时只显示至标明的高度。自由度太小时，均值或方差可能没有有限值。</li>
  </ol></figure>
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
        script_js=_bilingual_script(js, "prob_dist_family_explorer_v1", params),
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
        "p2-mode", "选择二维联合分布支集形状",
        [("triangle", "三角形 0<x<y<1"), ("trapezoid", "梯形非独立域"), ("rect_indep", "独立矩形域"), ("conv_sum", "和分布卷积")], mode,
    )
    seg_axis = _seg_group("p2-axis", "选择求边缘密度方向", [("fx", "求边缘 fₓ(x)"), ("fy", "求边缘 fᵧ(y)")], axis)
    body = f"""<section class="ctrl-bar">
  {seg_mode}
  {seg_axis}
  {_slider("p2-pos", '切片坐标', "p2-pv", f"{pos:.2f}", 5, 195, pos_i, "滑动二维联合分布切片线")}
  <button type="button" id="p2-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <div class="lk-kpi"><span>切片坐标</span><strong id="p2-k-c">—</strong></div>
  <div class="lk-kpi"><span>积分上下限</span><strong id="p2-k-l">—</strong></div>
  <div class="lk-kpi"><span>边缘 / 卷积密度</span><strong id="p2-k-v">—</strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1"><div class="frame">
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
    </svg></div>
  <figcaption><span class="fig-n"></span>四种模式都在图示区域内均匀取点。固定 x 时沿 y 积分，固定 y 时沿 x 积分。求和的密度时，沿斜线对一个坐标积分。支集外密度取零。</figcaption>
  <ol class="ve-cap">
    <li>三角形 0 &lt; x &lt; y &lt; 1 的密度为 2。两个坐标都可在 0 与 1 之间取值，但 x 大于 y 的区域没有质量，所以两者不独立。</li>
    <li>梯形满足 0 &lt; x &lt; 1 和 0 &lt; y &lt; x + 0.5，面积为 1。密度可以大于一。这里取开区域，边缘密度在投影区间的端点取零，空心点表示单侧极限。</li>
    <li>单位正方形内均匀取点给出两个独立均匀变量。求和时在 x + y = z 上积分，两个按钮分别选择对 y 或 x 积分。切片在 z = 1 处换段。</li>
  </ol></figure>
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
        script_js=_bilingual_script(js, "prob_2d_slice_marginal_v1", params),
    )


def _build_prob_clt_sampling_sim(params: dict[str, Any]) -> str:
    pop = _safe_str(params.get("pop"), "exp_skew")
    if pop not in ("exp_skew", "uniform", "bimodal", "bernoulli"):
        pop = "exp_skew"
    n_val = _safe_int(params.get("n"), 10, 1, 50)
    seed = _safe_int(params.get("seed"), 7, 1, 99)
    show_theory = _parse_flag(params.get("show_theory"), True)
    seg_pop = _seg_group(
        "pc-pop", "选择总体分布",
        [("exp_skew", "指数E(1)"), ("uniform", "均匀U(0,1)"), ("bimodal", "两点等概率"), ("bernoulli", "伯努利 p=0.3")], pop,
    )
    body = f"""<section class="ctrl-bar">
  {seg_pop}
  {_slider("pc-n", '样本量 <i class="lk-var">n</i>', "pc-nv", f"{n_val}", 1, 50, n_val, "调整每组样本量 n")}
  <button type="button" id="pc-draw1" class="tab-btn" aria-label="抽取 1 组样本">抽 1 次</button>
  <button type="button" id="pc-draw500" class="tab-btn" aria-label="连抽 500 组样本均值">连抽 500 组</button>
  <label for="pc-theory">
    <input id="pc-theory" type="checkbox"{' checked' if show_theory else ''} aria-label="叠画正态近似曲线"> 正态近似 N(μ,σ²/n)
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
<figure id="fig-1" class="ve-steps" data-start="1"><div class="frame">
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
    </svg></div>
  <figcaption><span class="fig-n"></span>独立同分布且方差有限、为正时，标准化样本均值 √n(X̄ − μ)/σ 依分布趋于标准正态，样本均值本身依概率趋于 μ。下图虚线是有限样本的正态近似。</figcaption>
  <ol class="ve-cap">
    <li>上图显示总体密度或点概率。下图用等宽直方图估计均值的分布，柱面积之和为一，竖线为 μ，横向标尺为 μ 左右各一个标准误。</li>
    <li>样本量翻四倍，标准误减半。没有统一的样本量门槛保证正态近似足够好。两点分布下均值仍离散，下图每个可能值对应一个组距。</li>
    <li>初始模拟五百组。单次抽样只画一组，无法从一组均值计算组间样本标准差。切换虚线保留样本。指数分布上图只画到 5，下图包含全部观测。</li>
  </ol></figure>"""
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
        script_js=_bilingual_script(js, "prob_clt_sampling_sim_v1", params),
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
    seg_tab = _seg_group("ph-tab", "切换置信区间覆盖率与假设检验功效视图", [("ci", "CI 50组覆盖"), ("ht", "α/β 与功效")], tab)
    seg_conf = _seg_group("ph-conf", "选择置信水平", [("90", "90%"), ("95", "95%"), ("99", "99%")], str(conf))
    body = f"""<section class="ctrl-bar">
  {seg_tab}
  {seg_conf}
  {_slider("ph-n", '样本量 <i class="lk-var">n</i>', "ph-nv", f"{n_val}", 10, 100, n_val, "调整样本量 n")}
  {_slider("ph-alpha", '一类错误 &alpha;', "ph-av", f"{alpha:.2f}", 1, 20, ai, "调整一类错误概率 alpha")}
  {_slider("ph-delta", '备择偏移 &delta;', "ph-dv", f"{delta:.2f}", 20, 200, di, "调整备择假设真实效应量 delta")}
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
<figure id="fig-1" class="ve-steps" data-start="1"><div class="frame">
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
    </svg></div>
  <figcaption><span class="fig-n"></span>正态总体，已知标准差为一，独立同分布抽样。百分比按钮控制双侧区间的置信水平，α 滑块控制右尾检验。右尾拒绝零假设等价于单侧 1−α 置信下限大于零。</figcaption>
  <ol class="ve-cap">
    <li>在 μ = 0 时模拟 50 个样本均值。改变置信水平保留这些均值。置信水平是反复抽样的覆盖概率，一批区间的实际覆盖频率会波动。</li>
    <li>右侧检验 H₀ 为 μ = 0，备择为 μ &gt; 0。用偏移 δ 指定计算功效的真值。红色为零假设下右尾，蓝色为该真值下未拒绝区域，绿色为拒绝区域。</li>
    <li>固定样本量与偏移，收紧右尾水平会降低功效。固定水平与正偏移，增大样本量会减小 β，α 保持原值。等尾双侧检验每尾分配一半水平。</li>
  </ol></figure>"""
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
        script_js=_bilingual_script(js, "prob_ci_ht_duality_power_v1", params),
    )
