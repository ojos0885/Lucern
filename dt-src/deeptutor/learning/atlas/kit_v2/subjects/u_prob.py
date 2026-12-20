"""University Probability & Statistics Kit v2 interactive template builders (5 templates)."""

from __future__ import annotations

from typing import Any

from ..shell import (
    _defs_4layer,
    _doc,
    _js_str,
    _parse_flag,
    _safe_float,
    _safe_int,
    _safe_str,
    _seg_group,
)

def _build_prob_bayes_rect(params: dict[str, Any]) -> str:
    preset = _safe_str(params.get("preset"), "rare_disease")
    if preset not in ("rare_disease", "machine_defect", "spam_filter"):
        preset = "rare_disease"
    prior = _safe_float(params.get("prior"), 1.0, 0.1, 50.0)
    tpr = _safe_float(params.get("tpr"), 99.0, 50.0, 99.9)
    fpr = _safe_float(params.get("fpr"), 5.0, 0.1, 30.0)
    pi, ti, fi = int(round(prior * 10)), int(round(tpr * 10)), int(round(fpr * 10))
    prior, tpr, fpr = pi / 10, ti / 10, fi / 10
    p_d = prior / 100.0
    # Use the same untruncated conditional areas on first paint and on input.
    w_d, h_tp, h_fp = p_d * 280, tpr * 2.52, fpr * 2.52
    tp = p_d * (tpr / 100.0)
    fp = (1.0 - p_d) * (fpr / 100.0)
    p_pos = tp + fp
    post = (tp / p_pos * 100.0) if p_pos > 0 else 0.0
    seg_pre = _seg_group(
        "pb-preset",
        "选择贝叶斯面积块经典场景",
        [("rare_disease", "罕见病 1%"), ("machine_defect", "次品 5%"), ("spam_filter", "垃圾邮件 20%")],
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
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="贝叶斯单位正方形面积占比与逆概率图">
      <title>贝叶斯单位正方形马赛克与阳性拆条</title>
      <desc>单位正方形面积切分与右侧放大阳性面积条，直击真阳 TP 与假阳 FP 面积差距</desc>
      {_defs_4layer("pbr")}
      <rect width="640" height="400" rx="10" fill="var(--surface)" stroke="var(--border)"/>
      <rect width="640" height="400" rx="10" fill="url(#pbr-dots)"/>
      <g data-s="1">
        <path d="M44 64H324V316H44Z" fill="none" stroke="var(--text)" stroke-width="2"/>
        <rect id="pb-dcol" x="44" y="64" width="{w_d:g}" height="{252 - h_tp:g}" fill="url(#pbr-g-info)"/>
        <text class="ts lk-halo" id="pb-dlbl" x="{max(56, 44 + w_d / 2):g}" y="344" text-anchor="middle">P(D)</text>
        <text class="ts lk-halo" id="pb-ndlbl" x="220" y="344" text-anchor="middle">P(D̄) 不符合条件</text>
      </g>
      <g data-s="2">
        <rect id="pb-tp" x="44" y="{316 - h_tp:g}" width="{w_d:g}" height="{h_tp:g}" fill="var(--accent)" fill-opacity="0.82"/>
        <rect id="pb-fp" x="{44 + w_d:g}" y="{316 - h_fp:g}" width="{280 - w_d:g}" height="{h_fp:g}" fill="var(--text-dim)" fill-opacity="0.48"/>
        <line id="pb-lead-tp" x1="{44 + w_d / 2:g}" y1="64" x2="88" y2="38" stroke="var(--accent)" stroke-width="1.4"/>
        <text class="ve-el lk-halo" id="pb-tplbl" x="136" y="42" text-anchor="middle">真阳 TP</text>
        <text class="ts lk-halo" id="pb-fplbl" x="{184 + w_d / 2:g}" y="290" text-anchor="middle">假阳 FP = P(D̄)·P(+|D̄)</text>
      </g>
      <g data-s="3">
        <rect x="352" y="64" width="260" height="252" rx="8" fill="var(--bg)" fill-opacity="0.58" stroke="var(--border-bright)" stroke-width="1.4"/>
        <text class="th lk-halo" x="482" y="96" text-anchor="middle">所有阳性结果 P(+)</text>
        <rect id="pb-fpbar" x="{378 + post * 2.08:g}" y="132" width="{208 - post * 2.08:g}" height="44" fill="var(--text-dim)" fill-opacity="0.35"/>
        <rect id="pb-postbar" x="378" y="132" width="{post * 2.08:g}" height="44" fill="var(--accent)"/>
        <text class="ts lk-halo" x="412" y="198" text-anchor="middle">TP (真阳)</text>
        <text class="ts lk-halo" x="546" y="198" text-anchor="middle">FP (假阳)</text>
        <text class="ve-el lk-halo" id="pb-posttxt" x="482" y="246" text-anchor="middle">P(D|+) = {post:.1f}%</text>
        <text class="ts lk-halo" id="pb-cmptxt" x="482" y="284" text-anchor="middle">P(+|D)={tpr:.1f}% · P(D|+)={post:.1f}%</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span><span id="pb-story" aria-live="polite">只看所有阳性结果，其中真阳性占多少？</span></figcaption>
  <ol class="ve-cap">
    <li>左图的宽度表示两组各占总体的比例。每一组下方的色块表示该组中的阳性结果。</li>
    <li>把两块阳性面积放在一起，得到 P(+) = P(D) P(+|D) + P(D̄) P(+|D̄)。右图把它们放大到同一条带中。</li>
    <li>真阳性占所有阳性的比例是 P(D|+) = TP / (TP + FP)。灵敏度 P(+|D) 用的是另一组分母，即所有符合条件 D 的对象，包括漏报的。</li>
  </ol>
</figure>"""
    js = (
        "(function(){var sp=document.getElementById('pb-preset'),sr=document.getElementById('pb-prior'),st=document.getElementById('pb-tpr'),"
        "sf=document.getElementById('pb-fpr'),pv=document.getElementById('pb-pv'),tv=document.getElementById('pb-tv'),fv=document.getElementById('pb-fv'),"
        "dc=document.getElementById('pb-dcol'),tp=document.getElementById('pb-tp'),fp=document.getElementById('pb-fp'),"
        "ltp=document.getElementById('pb-lead-tp'),pb=document.getElementById('pb-postbar'),pt=document.getElementById('pb-posttxt'),ct=document.getElementById('pb-cmptxt'),"
        "o1=document.getElementById('pb-prior-r'),o2=document.getElementById('pb-pos'),o3=document.getElementById('pb-post'),"
        "o4=document.getElementById('pb-cmp'),btn=document.getElementById('pb-reset'),ps='" + preset + "';"
        "var pre={rare_disease:[10,990,50],machine_defect:[50,950,30],spam_filter:[200,920,20]};"
        "function upd(){var pr=sr?(+sr.value)/10:1.0,tpr=st?(+st.value)/10:99.0,fpr=sf?(+sf.value)/10:5.0;"
        "if(pv)pv.textContent=pr.toFixed(1)+'%';if(tv)tv.textContent=tpr.toFixed(1)+'%';if(fv)fv.textContent=fpr.toFixed(1)+'%';"
        "var pD=pr/100,tV=tpr/100,fV=fpr/100,tpA=pD*tV,fpA=(1-pD)*fV,pos=tpA+fpA,post=pos>0?tpA/pos*100:0;"
        "var wD=pD*280,wND=280-wD,hTP=tV*252,hFP=fV*252;"
        "if(dc){dc.setAttribute('width',wD);dc.setAttribute('height',252-hTP);}"
        "document.getElementById('pb-dlbl').setAttribute('x',Math.max(56,44+wD/2));"
        "document.getElementById('pb-fplbl').setAttribute('x',184+wD/2);"
        "if(tp){tp.setAttribute('width',wD);tp.setAttribute('y',316-hTP);tp.setAttribute('height',hTP);}"
        "if(ltp)ltp.setAttribute('x1',(44+wD/2).toFixed(1));"
        "if(fp){fp.setAttribute('x',44+wD);fp.setAttribute('width',wND);fp.setAttribute('y',316-hFP);fp.setAttribute('height',hFP);}"
        "var fpb=document.getElementById('pb-fpbar'),pw=post/100*208;"
        "if(pb)pb.setAttribute('width',pw);"
        "if(fpb){fpb.setAttribute('x',378+pw);fpb.setAttribute('width',208-pw);}"
        "if(pt)pt.textContent='后验 P(D|+) = '+post.toFixed(1)+'%';"
        "if(ct)ct.textContent='P(+|D)='+tpr.toFixed(1)+'% vs P(D|+)='+post.toFixed(1)+'%';"
        "if(o1)o1.textContent='先验 P(D) = '+pr.toFixed(1)+'%';if(o2)o2.textContent='全概率 P(+) = '+(pos*100).toFixed(2)+'%';"
        "if(o3)o3.textContent='后验 P(D|+) = '+post.toFixed(1)+'%';if(o4)o4.textContent='灵敏度 '+tpr.toFixed(1)+'%';"
        "var story=document.getElementById('pb-story'),cases={rare_disease:['人','患病','没有患病'],"
        "machine_defect:['件产品','有缺陷','合格'],spam_filter:['封邮件','是垃圾邮件','是正常邮件']};"
        "var labels=cases[ps]||cases.rare_disease;"
        "document.getElementById('pb-ndlbl').textContent='P(D̄) '+labels[2];"
        "if(story){var total=10000;if(Math.abs(tpA*total-Math.round(tpA*total))>1e-6||Math.abs(fpA*total-Math.round(fpA*total))>1e-6)total=1000000;"
        "var tCount=Math.round(tpA*total),fCount=Math.round(fpA*total);"
        "story.textContent='按这个比例，每 '+total+labels[0]+' 中，预计有 '+(tCount+fCount)+' 个阳性结果。'"
        "+'其中 '+tCount+' '+labels[0]+labels[1]+'，另有 '+fCount+' '+labels[0]+labels[2]+'，属于误报。'"
        "+'所以真阳性占 '+tCount+' ÷ '+(tCount+fCount)+' ≈ '+post.toFixed(1)+'%。';}}"
        "if(sp){var btns=sp.querySelectorAll('button');for(var i=0;i<btns.length;i++){(function(bt){bt.addEventListener('click',function(){ps=bt.getAttribute('data-val')||bt.value;for(var j=0;j<btns.length;j++){btns[j].setAttribute('aria-pressed',btns[j]===bt?'true':'false');}var d=pre[ps];if(d&&sr&&st&&sf){sr.value=String(d[0]);st.value=String(d[1]);sf.value=String(d[2]);}upd();});})(btns[i]);}}"
        "[sr,st,sf].forEach(function(el){if(el){el.addEventListener('input',upd);el.addEventListener('change',upd);}});"
        f"if(btn)btn.addEventListener('click',function(){{ps='{preset}';if(sr)sr.value='{pi}';if(st)st.value='{ti}';if(sf)sf.value='{fi}';"
        "if(sp){var btns=sp.querySelectorAll('button');for(var j=0;j<btns.length;j++)btns[j].setAttribute('aria-pressed',btns[j].getAttribute('data-val')===ps?'true':'false');}upd();});upd();})();"
    )
    return _doc(
        register="paper",
        title="贝叶斯公式 · 阳性结果里有多少是真阳性？",
        subtitle="保持灵敏度与假阳性率不变，调低先验概率，观察右侧真阳性占比。",
        body_html=body,
        script_js=js,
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
        [("binom", "B(n,p)"), ("pois", "P(λ)"), ("exp", "E(λ)"), ("norm", "N(μ,σ²)"), ("chi2", "χ²(n)"), ("t", "t(n)"), ("f", "F(n₁,n₂)")],
        dist,
    )
    seg_tail = _seg_group("pd-tail", "选择分位数尾部方向", [("left", "左尾"), ("two", "双尾"), ("right", "右尾 α")], tail)
    body = f"""<section class="ctrl-bar">
  <label>分布族: {seg_dist}</label>
  <label for="pd-p1">参数 1: <strong id="pd-v1">{p1:.1f}</strong>
    <input class="lk-slider" id="pd-p1" type="range" min="-30" max="200" value="{i1}" aria-label="调整分布主参数 p1">
  </label>
  <label for="pd-p2">参数 2: <strong id="pd-v2">{p2:.1f}</strong>
    <input class="lk-slider" id="pd-p2" type="range" min="1" max="200" value="{i2}" aria-label="调整分布副参数 p2">
  </label>
  <label>分位尾部: {seg_tail}</label>
  <label for="pd-alpha">显著性 &alpha;: <strong id="pd-av">{alpha:.2f}</strong>
    <input class="lk-slider" id="pd-alpha" type="range" min="1" max="25" value="{ia}" aria-label="调整尾部概率 alpha">
  </label>
  <button type="button" id="pd-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <div class="lk-kpi"><span>期望 E(X)</span><strong id="pd-k-ex">0.00</strong></div>
  <div class="lk-kpi"><span>方差 Var(X)</span><strong id="pd-k-vr">1.00</strong></div>
  <div class="lk-kpi"><span>临界分位数</span><strong id="pd-k-q">1.645</strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="七大常见概率分布曲线、密度峰值与分位数尾部图">
      <title>七大概率分布族 PMF/PDF 与临界分位数图</title>
      <desc>对比离散分布柱图与连续密度曲线，展示 f(x)&gt;1 合法性与三大抽样分布上侧 α 分位数</desc>
      {_defs_4layer("pd")}
      <rect x="0" y="0" width="640" height="400" fill="url(#pd-dots)"></rect>
      <line x1="60" y1="316" x2="588" y2="316" stroke="var(--border-bright,#8a8175)" stroke-width="1.8" marker-end="url(#pd-ah-txt)"></line>
      <line x1="60" y1="340" x2="60" y2="38" stroke="var(--border-bright,#8a8175)" stroke-width="1.8" marker-end="url(#pd-ah-txt)"></line>
      <g data-s="1">
        <path id="pd-ref" fill="none" stroke="var(--text-2,#4c463f)" stroke-dasharray="5 4" stroke-width="1.8" d="" style="display:none"></path>
        <g id="pd-bars"></g>
        <path id="pd-curve" fill="none" stroke="var(--accent,#b6572b)" stroke-width="3" d="M60 316"></path>
        <text class="ts" id="pd-gt1" x="172" y="56">连续密度 f<tspan dy="0.25em" font-size="0.72em">max</tspan><tspan dy="-0.25em"> 可大于 1!</tspan></text>
      </g>
      <g data-s="2">
        <path id="pd-shade1" fill="url(#pd-g-info)" stroke="none" d=""></path>
        <path id="pd-shade2" fill="url(#pd-g-info)" stroke="none" d=""></path>
        <line id="pd-critL" x1="320" y1="60" x2="320" y2="316" stroke="var(--info,#1e4e79)" stroke-dasharray="5 4" stroke-width="2" style="display:none"></line>
        <line id="pd-critR" x1="452" y1="60" x2="452" y2="316" stroke="var(--info,#1e4e79)" stroke-dasharray="5 4" stroke-width="2"></line>
        <text class="ve-el" id="pd-clbl" x="492" y="56" text-anchor="middle">上侧分位线</text>
      </g>
      <g data-s="3">
        <line id="pd-meanL" x1="320" y1="48" x2="320" y2="316" stroke="var(--ok,#1e6f43)" stroke-dasharray="4 3" stroke-width="1.8"></line>
        <text class="th" id="pd-mlbl" x="320" y="362" text-anchor="middle">E(X) 与分位面积守恒</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>概率密度 <i>f</i>(<i>x</i>) 是单位长度的概率密度而非概率，故<strong>完全可以大于 1</strong>（只要求全积分等于 1）；<i>t</i>(<i>n</i>) 相比 <i>N</i>(0,1) 具有更厚的尾部。</figcaption>
  <ol class="ve-cap">
    <li>离散分布（二项/泊松）柱高之和为 1；连续分布（指数/正态/卡方/<i>t</i>/<i>F</i>）曲线下总面积恒为 1。</li>
    <li>正态 <i>N</i>(&mu;, &sigma;<sup>2</sup>) 缩窄 &sigma; &lt; 0.39 或指数 E(&lambda;) 取 &lambda; &gt; 1 时，峰值 <i>f</i><sub>max</sub> &gt; 1 完全合法。</li>
    <li>统计查表常用上侧 &alpha; 分位数（右尾面积为 &alpha;），双尾检验时单侧尾部面积为 &alpha;/2。</li>
  </ol>
</figure>
<div class="readout">
  <span class="pill" id="pd-ex">E(X) = 0.00</span>
  <span class="pill" id="pd-var">Var(X) = 1.00</span>
  <span class="pill" id="pd-fmax">峰值 fₘₐₓ = 0.399</span>
  <span class="pill" id="pd-crit">临界分位数 = 1.645</span>
</div>"""
    js = (
        "(function(){var sd=document.getElementById('pd-dist'),s1=document.getElementById('pd-p1'),s2=document.getElementById('pd-p2'),"
        "st=document.getElementById('pd-tail'),sa=document.getElementById('pd-alpha'),v1=document.getElementById('pd-v1'),"
        "v2=document.getElementById('pd-v2'),av=document.getElementById('pd-av'),rf=document.getElementById('pd-ref'),"
        "kex=document.getElementById('pd-k-ex'),kvr=document.getElementById('pd-k-vr'),kq=document.getElementById('pd-k-q'),"
        "br=document.getElementById('pd-bars'),cv=document.getElementById('pd-curve'),gt=document.getElementById('pd-gt1'),"
        "sh1=document.getElementById('pd-shade1'),sh2=document.getElementById('pd-shade2'),cL=document.getElementById('pd-critL'),"
        "cR=document.getElementById('pd-critR'),cl=document.getElementById('pd-clbl'),mL=document.getElementById('pd-meanL'),"
        "ml=document.getElementById('pd-mlbl'),o1=document.getElementById('pd-ex'),o2=document.getElementById('pd-var'),"
        "o3=document.getElementById('pd-fmax'),o4=document.getElementById('pd-crit'),btn=document.getElementById('pd-reset'),ds="
        + _js_str(dist)
        + ",tl="
        + _js_str(tail)
        + ";"
        "function sync(){if(sd)sd.querySelectorAll('button').forEach(function(b){b.setAttribute('aria-pressed',b.getAttribute('data-val')===ds?'true':'false');});"
        "if(st)st.querySelectorAll('button').forEach(function(b){b.setAttribute('aria-pressed',b.getAttribute('data-val')===tl?'true':'false');});}"
        "var NS=(document.querySelector('svg')||{}).namespaceURI||'';function mk(t,at){var e=document.createElementNS(NS,t);for(var k in at)e.setAttribute(k,String(at[k]));return e;}"
        "function lgamma(z){var p=[676.5203681218851,-1259.1392167224028,771.32342877765313,-176.61502916214059,12.507343278686905,-0.13857109526572012,9.9843695780195716e-6,1.5056327351493116e-7];"
        "if(z<0.5)return Math.log(Math.PI/Math.sin(Math.PI*z))-lgamma(1-z);z-=1;var x=0.99999999999980993;for(var i=0;i<p.length;i++)x+=p[i]/(z+i+1);var t=z+p.length-0.5;return 0.5*Math.log(2*Math.PI)+(z+0.5)*Math.log(t)-t+Math.log(x);}"
        "function upd(){var p1=s1?(+s1.value)/10:0.0,p2=s2?(+s2.value)/10:1.0,al=sa?(+sa.value)/100:0.05;"
        "if(v1)v1.textContent=p1.toFixed(1);if(v2)v2.textContent=p2.toFixed(1);if(av)av.textContent=al.toFixed(2);"
        "while(br&&br.firstChild)br.removeChild(br.firstChild);"
        "var ex=0,vr=1,exUndef=false,vrUndef=false,fmax=0.4,qL=null,qR=1.64,xMin=-4,xMax=4;"
        "if(ds==='binom'||ds==='pois'){if(cv)cv.setAttribute('d','');if(rf)rf.style.display='none';if(sh1)sh1.setAttribute('d','');if(sh2)sh2.setAttribute('d','');"
        "var pmf=[],nB=Math.max(2,Math.min(20,Math.round(p1<2?10:p1))),prB=Math.max(0.05,Math.min(0.95,p2)),lamP=Math.max(0.5,p1<=0?4:p1);"
        "var kMax=ds==='binom'?nB:Math.max(24,Math.ceil(lamP+5*Math.sqrt(lamP)+12));"
        "if(ds==='binom'){for(var k=0;k<=kMax;k++){pmf.push(Math.exp(lgamma(nB+1)-lgamma(k+1)-lgamma(nB-k+1)+k*Math.log(prB)+(nB-k)*Math.log(1-prB)));}}"
        "else{var pk=Math.exp(-lamP);pmf.push(pk);for(var k=1;k<=kMax;k++){pk=pk*lamP/k;pmf.push(pk);}}"
        "ex=ds==='binom'?nB*prB:lamP;vr=ds==='binom'?nB*prB*(1-prB):lamP;fmax=Math.max.apply(null,pmf);"
        "var dx=480/(kMax+1),bw=Math.max(2,Math.min(28,dx*0.72)),cdf=0,gotL=false,gotR=false;"
        "var tL=tl==='left'?al:(tl==='two'?al/2:-1),tR=tl==='right'?(1-al):(tl==='two'?(1-al/2):2);"
        "for(var k=0;k<=kMax;k++){cdf+=pmf[k];if(!gotL&&tL>0&&cdf>=tL){qL=k;gotL=true;}if(!gotR&&tR<1&&cdf>=tR){qR=k;gotR=true;}"
        "var inTail=(tl==='left'&&cdf-pmf[k]<al)||(tl==='right'&&cdf>1-al)||(tl==='two'&&(cdf-pmf[k]<al/2||cdf>1-al/2));"
        "var bh=pmf[k]/Math.max(0.01,fmax)*226,bx=80+k*dx;"
        "if(br)br.appendChild(mk('rect',{x:bx.toFixed(1),y:(316-bh).toFixed(1),width:bw.toFixed(1),height:Math.max(2,bh).toFixed(1),rx:'2',fill:inTail?'var(--info,#1e4e79)':'var(--accent,#b6572b)','fill-opacity':inTail?'0.82':'0.62'}));}"
        "if(cL){if(tl==='two'&&qL!==null){cL.style.display='inline';var qxL=80+qL*dx+bw/2;cL.setAttribute('x1',qxL.toFixed(1));cL.setAttribute('x2',qxL.toFixed(1));}else cL.style.display='none';}"
        "if(cR){if(tl!=='left'){cR.style.display='inline';var qx=80+qR*dx+bw/2;cR.setAttribute('x1',qx.toFixed(1));cR.setAttribute('x2',qx.toFixed(1));}else{cR.style.display='inline';var qx0=80+(qL||0)*dx+bw/2;cR.setAttribute('x1',qx0.toFixed(1));cR.setAttribute('x2',qx0.toFixed(1));}}"
        "if(mL){var mx=80+ex*dx+bw/2;mL.setAttribute('x1',mx.toFixed(1));mL.setAttribute('x2',mx.toFixed(1));}"
        "if(gt)gt.textContent=ds==='binom'?'B('+nB+','+prB.toFixed(2)+') 离散柱图':'P('+lamP.toFixed(1)+') 离散柱图';"
        "if(cl)cl.textContent=tl==='two'?'双侧临界 ['+(qL||0)+', '+qR+']':'离散临界 k='+(tl==='left'?(qL||0):qR);"
        "}else{var pdf=null;if(ds==='exp'){var lm=Math.max(0.2,p1<=0?1.5:p1);xMin=0;xMax=5/lm;ex=1/lm;vr=1/(lm*lm);"
        "pdf=function(x){return x<0?0:lm*Math.exp(-lm*x);};}"
        "else if(ds==='norm'){var mu=p1,sg=Math.max(0.25,Math.min(4.0,p2));xMin=mu-3.8*sg;xMax=mu+3.8*sg;ex=mu;vr=sg*sg;"
        "pdf=function(x){var z=(x-mu)/sg;return Math.exp(-0.5*z*z)/(sg*Math.sqrt(2*Math.PI));};}"
        "else if(ds==='chi2'){var nu=Math.max(1,Math.min(20,Math.round(p1<1?4:p1)));xMin=0.001;xMax=nu+4*Math.sqrt(2*nu)+3;ex=nu;vr=2*nu;"
        "var lg=lgamma(nu/2);pdf=function(x){return x<=0?0:Math.exp((nu/2-1)*Math.log(x)-x/2-(nu/2)*Math.LN2-lg);};}"
        "else if(ds==='t'){var nu=Math.max(1,Math.min(20,Math.round(p1<1?3:p1)));xMin=-4.5;xMax=4.5;ex=0;exUndef=(nu<=1);vrUndef=(nu<=2);vr=nu>2?nu/(nu-2):0;"
        "var cT=Math.exp(lgamma((nu+1)/2)-lgamma(nu/2))/Math.sqrt(nu*Math.PI);pdf=function(x){return cT*Math.pow(1+x*x/nu,-(nu+1)/2);};}"
        "else{var d1=Math.max(1,Math.min(20,Math.round(p1<1?5:p1))),d2=Math.max(2,Math.min(20,Math.round(p2<2?10:p2)));"
        "xMin=0.001;xMax=4.8;exUndef=(d2<=2);vrUndef=(d2<=4);ex=d2>2?d2/(d2-2):2.0;vr=d2>4?2*d2*d2*(d1+d2-2)/(d1*(d2-2)*(d2-2)*(d2-4)):0;"
        "var cF=Math.exp(lgamma((d1+d2)/2)-lgamma(d1/2)-lgamma(d2/2)+0.5*d1*Math.log(d1/d2));"
        "pdf=function(x){return x<=0?0:cF*Math.pow(x,d1/2-1)*Math.pow(1+d1*x/d2,-(d1+d2)/2);};}"
        "var N=240,xs=[],ys=[],cums=[0];fmax=0;for(var i=0;i<=N;i++){var x=xMin+(xMax-xMin)*i/N,y=pdf(x);xs.push(x);ys.push(y);if(y>fmax)fmax=y;"
        "if(i>0)cums.push(cums[i-1]+0.5*(ys[i-1]+y)*(xs[i]-xs[i-1]));}"
        "var tot=cums[N]||1;for(var i=0;i<=N;i++)cums[i]/=tot;"
        "var plotW=500,plotH=230;"
        "function px(x){return 68+(x-xMin)/(xMax-xMin)*plotW;}function py(y){return 316-y/Math.max(0.05,fmax)*plotH;}"
        "var pts=[];for(var i=0;i<=N;i++)pts.push((i===0?'M':'L')+px(xs[i]).toFixed(1)+' '+py(ys[i]).toFixed(1));"
        "if(cv)cv.setAttribute('d',pts.join(' '));"
        "if(rf){if(ds==='t'){var rpts=[];for(var i=0;i<=N;i++){var rn=Math.exp(-0.5*xs[i]*xs[i])/Math.sqrt(2*Math.PI);rpts.push((i===0?'M':'L')+px(xs[i]).toFixed(1)+' '+py(rn).toFixed(1));}rf.setAttribute('d',rpts.join(' '));rf.style.display='inline';}else{rf.style.display='none';}}"
        "function qAt(p){for(var i=1;i<=N;i++)if(cums[i]>=p)return xs[i];return xs[N];}"
        "qL=tl==='left'?qAt(al):(tl==='two'?qAt(al/2):null);qR=tl==='right'?qAt(1-al):(tl==='two'?qAt(1-al/2):null);"
        "function mkShade(a,b){var sp=['M'+px(a).toFixed(1)+' 316'];for(var i=0;i<=N;i++)if(xs[i]>=a&&xs[i]<=b)sp.push('L'+px(xs[i]).toFixed(1)+' '+py(ys[i]).toFixed(1));sp.push('L'+px(b).toFixed(1)+' 316 Z');return sp.join(' ');}"
        "if(sh1)sh1.setAttribute('d',qL!==null?mkShade(xMin,qL):'');if(sh2)sh2.setAttribute('d',qR!==null?mkShade(qR,xMax):'');"
        "if(cL){if(qL!==null){cL.style.display='inline';cL.setAttribute('x1',px(qL).toFixed(1));cL.setAttribute('x2',px(qL).toFixed(1));}else cL.style.display='none';}"
        "if(cR){if(qR!==null){cR.style.display='inline';cR.setAttribute('x1',px(qR).toFixed(1));cR.setAttribute('x2',px(qR).toFixed(1));}else cR.style.display='none';}"
        "if(mL){var mx=px(Math.max(xMin,Math.min(xMax,ex)));mL.setAttribute('x1',mx.toFixed(1));mL.setAttribute('x2',mx.toFixed(1));}"
        "if(gt)gt.textContent=fmax>1?'峰值 f_max='+fmax.toFixed(2)+' > 1 (合法!)':(ds==='t'?'虚线为 N(0,1), t 尾更厚':'总面积 = 1 · f_max='+fmax.toFixed(2));"
        "var isSym=(ds==='t'||(ds==='norm'&&Math.abs(p1)<1e-6));"
        "if(cl)cl.textContent=tl==='two'?(isSym?'双侧临界 ±'+(qR||0).toFixed(2):'双侧 ['+(qL||0).toFixed(2)+', '+(qR||0).toFixed(2)+']'):(tl==='left'?'左尾临界 '+(qL||0).toFixed(2):'上侧 α 分位 '+(qR||0).toFixed(2));}"
        "var qShow=(tl==='left'?Number(qL).toFixed(3):Number(qR).toFixed(3));"
        "var exStr=exUndef?'不存在 (厚尾)':ex.toFixed(2),vrStr=vrUndef?'不存在 (厚尾)':vr.toFixed(2);"
        "if(kex)kex.textContent=exStr;if(kvr)kvr.textContent=vrStr;if(kq)kq.textContent=qShow;"
        "if(ml)ml.textContent='E(X)='+(exUndef?'不存在':ex.toFixed(2))+' | 尾部 α='+al.toFixed(2);"
        "if(o1)o1.textContent='E(X) = '+exStr;if(o2)o2.textContent='Var(X) = '+vrStr;"
        "if(o3)o3.textContent='峰值 fₘₐₓ = '+fmax.toFixed(3)+(fmax>1?' (>1合法!)':'');"
        "if(o4)o4.textContent='临界分位数 = '+qShow;}"
        "if(sd)sd.addEventListener('click',function(e){var b=e.target.closest('button');if(!b)return;ds=b.getAttribute('data-val')||'norm';sync();upd();});"
        "if(st)st.addEventListener('click',function(e){var b=e.target.closest('button');if(!b)return;tl=b.getAttribute('data-val')||'right';sync();upd();});"
        "[s1,s2,sa].forEach(function(el){if(el)el.addEventListener('input',upd);});"
        "if(btn)btn.addEventListener('click',function(){ds="
        + _js_str(dist)
        + ";tl="
        + _js_str(tail)
        + ";if(s1)s1.value='"
        + str(i1)
        + "';if(s2)s2.value='"
        + str(i2)
        + "';if(sa)sa.value='"
        + str(ia)
        + "';sync();upd();});sync();upd();})();"
    )
    return _doc(
        register="instrument",
        title="七大概率分布族 PMF/PDF 与分位数探索器",
        subtitle="切换二项/泊松/指数/正态/卡方/t/F 分布，实时计算期望方差、fₘₐₓ>1 与 α 分位线",
        body_html=body,
        script_js=js,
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
        [("triangle", "三角形 0<x<y<1"), ("trapezoid", "梯形非独立域"), ("rect_indep", "独立矩形域"), ("conv_sum", "和分布卷积")],
        mode,
    )
    seg_axis = _seg_group("p2-axis", "选择求边缘密度方向", [("fx", "求边缘 fₓ(x)"), ("fy", "求边缘 fᵧ(y)")], axis)
    body = f"""<section class="ctrl-bar">
  <label>联合分布域: {seg_mode}</label>
  <label>边缘方向: {seg_axis}</label>
  <label for="p2-pos">切片坐标: <strong id="p2-pv">{pos:.2f}</strong>
    <input class="lk-slider" id="p2-pos" type="range" min="5" max="195" value="{pos_i}" aria-label="滑动二维联合分布切片线">
  </label>
  <button type="button" id="p2-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <div class="lk-kpi"><span>切片坐标</span><strong id="p2-k-c">x = 0.50</strong></div>
  <div class="lk-kpi"><span>积分上下限</span><strong id="p2-k-l">[x, 1]</strong></div>
  <div class="lk-kpi"><span>边缘 / 卷积密度</span><strong id="p2-k-v">1.00</strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="二维联合支集切片与边缘/卷积密度联动画板">
      <title>二维联合支集切片与边缘/卷积密度图</title>
      <desc>左侧展示二维联合分布支集与动态穿线，右侧同步绘制边缘密度 fₓ/fᵧ 或卷积三角波 f(z)</desc>
      {_defs_4layer("p2")}
      <rect x="0" y="0" width="640" height="400" fill="url(#p2-dots)"></rect>
      <line x1="48" y1="316" x2="322" y2="316" stroke="var(--border-bright,#8a8175)" stroke-width="1.6" marker-end="url(#p2-ah-txt)"></line>
      <line x1="88" y1="348" x2="88" y2="48" stroke="var(--border-bright,#8a8175)" stroke-width="1.6" marker-end="url(#p2-ah-txt)"></line>
      <g data-s="1">
        <polygon id="p2-dom" points="88,316 248,156 88,156" fill="url(#p2-g-acc)" stroke="var(--text,#1e1b18)" stroke-width="2.2"></polygon>
        <text class="th" id="p2-dtitle" x="196" y="64" text-anchor="middle">支集 D (非矩形必相关!)</text>
      </g>
      <g data-s="2">
        <line id="p2-slice" x1="168" y1="156" x2="168" y2="236" stroke="var(--info,#1e4e79)" stroke-width="3"></line>
        <circle id="p2-in" cx="168" cy="236" r="6" fill="var(--ok,#1e6f43)" filter="url(#p2-glow)"></circle>
        <circle id="p2-out" cx="168" cy="156" r="6" fill="var(--accent,#b6572b)" filter="url(#p2-glow)"></circle>
        <text class="ts" id="p2-slbl" x="196" y="366" text-anchor="middle">穿入→穿出定限</text>
      </g>
      <g data-s="3">
        <rect x="352" y="54" width="262" height="278" rx="10" fill="var(--surface,#fff)" stroke="var(--border-bright,#8a8175)" stroke-width="1.6"></rect>
        <line x1="378" y1="286" x2="594" y2="286" stroke="var(--border-bright,#8a8175)" stroke-width="1.4" marker-end="url(#p2-ah-txt)"></line>
        <line x1="378" y1="286" x2="378" y2="108" stroke="var(--border-bright,#8a8175)" stroke-width="1.4" marker-end="url(#p2-ah-txt)"></line>
        <path id="p2-mcurve" fill="none" stroke="var(--accent,#b6572b)" stroke-width="3" d="M378 124 L574 286"></path>
        <circle id="p2-mdot" cx="476" cy="205" r="6.5" fill="var(--info,#1e4e79)" filter="url(#p2-glow)"></circle>
        <text class="th" id="p2-rtitle" x="483" y="90" text-anchor="middle">边缘密度曲线</text>
        <text class="ve-el lk-var" id="p2-rval" x="483" y="316" text-anchor="middle">f<tspan dy="0.25em" font-size="0.72em">X</tspan><tspan dy="-0.25em">(0.50) = 1.00</tspan></text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>求边缘密度必须在<strong>真实支集 <i>D</i> 内</strong>沿垂直方向积出穿入/穿出上下限；<strong>非矩形支集必然不独立</strong>；卷积 <i>Z</i> = <i>X</i> + <i>Y</i> 沿斜线扫描天然分段！</figcaption>
  <ol class="ve-cap">
    <li>在三角形域 0 &lt; <i>x</i> &lt; <i>y</i> &lt; 1 上均匀分布，即使联合密度为常数 2，因支集不是矩形，<i>X</i> 与 <i>Y</i> 仍不独立。</li>
    <li>切勿将边缘积分限机械写成 (&minus;&infin;, +&infin;) 而忘记支集约束，导致算出的边缘密度大于 1 或不归一。</li>
    <li>两独立 U(0,1) 之和 <i>Z</i> = <i>X</i> + <i>Y</i> 的斜线扫描在 <i>z</i> = 1 处改变穿入/穿出边界，形成经典的三角形卷积密度。</li>
  </ol>
</figure>
<div class="readout">
  <span class="pill" id="p2-coord">切片坐标 x = 0.50</span>
  <span class="pill" id="p2-lo">积分下限 = x</span>
  <span class="pill" id="p2-hi">积分上限 = 1</span>
  <span class="pill" id="p2-val">边缘密度 = 1.00</span>
</div>"""
    js = (
        "(function(){var sm=document.getElementById('p2-mode'),sa=document.getElementById('p2-axis'),sp=document.getElementById('p2-pos'),"
        "pv=document.getElementById('p2-pv'),dm=document.getElementById('p2-dom'),dt=document.getElementById('p2-dtitle'),"
        "sl=document.getElementById('p2-slice'),pin=document.getElementById('p2-in'),pout=document.getElementById('p2-out'),"
        "kc=document.getElementById('p2-k-c'),kl=document.getElementById('p2-k-l'),kv=document.getElementById('p2-k-v'),"
        "slb=document.getElementById('p2-slbl'),mc=document.getElementById('p2-mcurve'),md=document.getElementById('p2-mdot'),"
        "rt=document.getElementById('p2-rtitle'),rv=document.getElementById('p2-rval'),o1=document.getElementById('p2-coord'),"
        "o2=document.getElementById('p2-lo'),o3=document.getElementById('p2-hi'),o4=document.getElementById('p2-val'),"
        "btn=document.getElementById('p2-reset'),mod="
        + _js_str(mode)
        + ",ax="
        + _js_str(axis)
        + ";"
        "var ox=88,oy=316,sc=140;function px(x){return ox+x*sc;}function py(y){return oy-y*sc;}"
        "function sync(){if(sm)sm.querySelectorAll('button').forEach(function(b){b.setAttribute('aria-pressed',b.getAttribute('data-val')===mod?'true':'false');});"
        "if(sa)sa.querySelectorAll('button').forEach(function(b){b.setAttribute('aria-pressed',b.getAttribute('data-val')===ax?'true':'false');});}"
        "function upd(){var raw=sp?(+sp.value)/100:0.5;"
        "if(pv)pv.textContent=raw.toFixed(2);"
        "var poly='',dtxt='';if(mod==='triangle'){poly=px(0)+','+py(0)+' '+px(1)+','+py(1)+' '+px(0)+','+py(1);dtxt='三角形 0<x<y<1 (非独立)';}"
        "else if(mod==='trapezoid'){poly=px(0)+','+py(0)+' '+px(1)+','+py(0)+' '+px(1)+','+py(1.5)+' '+px(0)+','+py(0.5);dtxt='梯形 y<x+0.5 (非独立)';}"
        "else if(mod==='rect_indep'){poly=px(0)+','+py(0)+' '+px(1)+','+py(0)+' '+px(1)+','+py(1)+' '+px(0)+','+py(1);dtxt='独立矩形 [0,1]×[0,1]';}"
        "else{poly=px(0)+','+py(0)+' '+px(1)+','+py(0)+' '+px(1)+','+py(1)+' '+px(0)+','+py(1);dtxt='卷积扫描 x+y = z';}"
        "if(dm)dm.setAttribute('points',poly);if(dt)dt.textContent=dtxt;"
        "var x1=0,y1=0,x2=0,y2=0,loS='0',hiS='1',coordS='',val=0,curvePts=[];"
        "if(mod==='conv_sum'){var z=Math.max(0.05,Math.min(1.95,raw));"
        "if(z<=1){x1=0;y1=z;x2=z;y2=0;loS='0';hiS='z';val=z;}else{x1=z-1;y1=1;x2=1;y2=z-1;loS='z-1';hiS='1';val=2-z;}"
        "coordS='卷积参数 z = '+z.toFixed(2);curvePts=['M378 286','L476 124','L574 286'];"
        "var mx=378+z/2*196,my=286-val*162;if(md){md.setAttribute('cx',mx.toFixed(1));md.setAttribute('cy',my.toFixed(1));}"
        "if(rt)rt.textContent='卷积分段三角波 f_Z(z)';if(rv)rv.textContent='f_Z('+z.toFixed(2)+') = '+val.toFixed(2);"
        "}else{var u=Math.min(0.98,Math.max(0.02,raw/2*1.4));if(mod==='trapezoid'&&ax==='fy')u=Math.min(1.45,Math.max(0.05,raw*0.75));"
        "if(mod==='triangle'){if(ax==='fx'){x1=u;x2=u;y1=u;y2=1;loS='x';hiS='1';val=2*(1-u);coordS='固定 x='+u.toFixed(2);curvePts=['M378 124','L574 286'];}"
        "else{y1=u;y2=u;x1=0;x2=u;loS='0';hiS='y';val=2*u;coordS='固定 y='+u.toFixed(2);curvePts=['M378 286','L574 124'];}}"
        "else if(mod==='trapezoid'){if(ax==='fx'){x1=u;x2=u;y1=0;y2=u+0.5;loS='0';hiS='x+0.5';val=u+0.5;coordS='固定 x='+u.toFixed(2);curvePts=['M378 232','L574 124'];}"
        "else{y1=u;y2=u;x1=u<=0.5?0:u-0.5;x2=1;loS=u<=0.5?'0':'y-0.5';hiS='1';val=u<=0.5?1:(1.5-u);coordS='固定 y='+u.toFixed(2);curvePts=['M378 178','L444 178','L574 286'];}}"
        "else{if(ax==='fx'){x1=u;x2=u;y1=0;y2=1;}else{y1=u;y2=u;x1=0;x2=1;}loS='0';hiS='1';val=1.0;coordS=(ax==='fx'?'固定 x=':'固定 y=')+u.toFixed(2);curvePts=['M378 178','L574 178'];}"
        "var uMax=(mod==='trapezoid'&&ax==='fy')?1.5:1.0,mx=378+(u/uMax)*196,my=286-Math.min(2.0,val)*81;"
        "if(md){md.setAttribute('cx',mx.toFixed(1));md.setAttribute('cy',my.toFixed(1));}"
        "if(rt)rt.textContent=(ax==='fx'?'边缘密度 f_X(x)':'边缘密度 f_Y(y)');if(rv)rv.textContent=(ax==='fx'?'f_X(':'f_Y(')+u.toFixed(2)+')='+val.toFixed(2);}"
        "if(sl){sl.setAttribute('x1',px(x1).toFixed(1));sl.setAttribute('y1',py(y1).toFixed(1));sl.setAttribute('x2',px(x2).toFixed(1));sl.setAttribute('y2',py(y2).toFixed(1));}"
        "if(pin){pin.setAttribute('cx',px(x1).toFixed(1));pin.setAttribute('cy',py(y1).toFixed(1));}"
        "if(pout){pout.setAttribute('cx',px(x2).toFixed(1));pout.setAttribute('cy',py(y2).toFixed(1));}"
        "if(mc)mc.setAttribute('d',curvePts.join(' '));if(slb)slb.textContent='积分限: ['+loS+', '+hiS+']';"
        "if(kc)kc.textContent=coordS;if(kl)kl.textContent='['+loS+', '+hiS+']';if(kv)kv.textContent=val.toFixed(2);"
        "if(o1)o1.textContent=coordS;if(o2)o2.textContent='积分下限 = '+loS;if(o3)o3.textContent='积分上限 = '+hiS;if(o4)o4.textContent='密度值 = '+val.toFixed(2);}"
        "if(sm)sm.addEventListener('click',function(e){var b=e.target.closest('button');if(!b)return;mod=b.getAttribute('data-val')||'triangle';sync();upd();});"
        "if(sa)sa.addEventListener('click',function(e){var b=e.target.closest('button');if(!b)return;ax=b.getAttribute('data-val')||'fx';sync();upd();});"
        "if(sp)sp.addEventListener('input',upd);"
        "if(btn)btn.addEventListener('click',function(){mod="
        + _js_str(mode)
        + ";ax="
        + _js_str(axis)
        + ";if(sp)sp.value='"
        + str(pos_i)
        + "';sync();upd();});sync();upd();})();"
    )
    return _doc(
        register="blueprint",
        title="二维联合支集切片与边缘/卷积密度图",
        subtitle="滑动切片线追踪穿入穿出积分限，比较非矩形相关性与卷积分段点",
        body_html=body,
        script_js=js,
    )


def _build_prob_clt_sampling_sim(params: dict[str, Any]) -> str:
    pop = _safe_str(params.get("pop"), "exp_skew")
    if pop not in ("exp_skew", "uniform", "bimodal", "bernoulli"):
        pop = "exp_skew"
    n_val = _safe_int(params.get("n"), 10, 1, 50)
    seed = _safe_int(params.get("seed"), 7, 1, 99)
    show_theory = _parse_flag(params.get("show_theory"), True)
    seg_pop = _seg_group(
        "pc-pop",
        "选择母体总体分布",
        [("exp_skew", "指数E(1)"), ("uniform", "均匀U(0,1)"), ("bimodal", "双峰"), ("bernoulli", "伯努利")],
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
    <input id="pc-theory" type="checkbox"{' checked' if show_theory else ''} aria-label="叠画理论正态分布曲线"> 叠画理论 N(μ,σ²/n)
  </label>
  <button type="button" id="pc-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar">
  <span class="lk-kpi" id="pc-n-r">样本量 n = {n_val}</span>
  <span class="lk-kpi" id="pc-pop-stat">母体 (μ=1.00, σ=1.00)</span>
  <span class="lk-kpi" id="pc-emp-sd">500 组经验标准差 = 0.31</span>
  <span class="lk-kpi" id="pc-th-se">理论标准误 σ/√n = 0.316</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="中心极限定理母体与样本均值直方图模拟">
      <title>中心极限定理与样本均值抽样分布收敛图</title>
      <desc>上区母体分布密度填充，下区实时抽样直方图与理论高斯包络及 σ/√n 水平卡尺</desc>
      {_defs_4layer("pcss")}
      <rect width="640" height="400" rx="10" fill="var(--surface)" stroke="var(--border)"/>
      <rect width="640" height="400" rx="10" fill="url(#pcss-dots)"/>
      <g data-s="1">
        <line x1="66" y1="156" x2="574" y2="156" stroke="var(--border-bright)" stroke-width="1.4"/>
        <g id="pc-pop-g"></g>
        <text class="th lk-halo" id="pc-ptit" x="320" y="34" text-anchor="middle">母体分布 X (偏态/非正态)</text>
      </g>
      <g data-s="2">
        <line x1="66" y1="342" x2="574" y2="342" stroke="var(--border-bright)" stroke-width="1.5"/>
        <g id="pc-hist"></g>
        <path id="pc-norm" fill="none" stroke="var(--accent)" stroke-dasharray="5 3" stroke-width="2.4" d="M66 342"/>
      </g>
      <g data-s="3">
        <line id="pc-mu-line" x1="320" y1="168" x2="320" y2="348" stroke="var(--ok)" stroke-dasharray="4 3" stroke-width="1.6"/>
        <line id="pc-caliper" x1="280" y1="204" x2="360" y2="204" stroke="var(--accent)" stroke-width="2" marker-start="url(#pcss-ah-acc)" marker-end="url(#pcss-ah-acc)"/>
        <text class="ve-el lk-halo" id="pc-cltlbl" x="320" y="376" text-anchor="middle">X̄<tspan dy="0.25em" font-size="0.72em">n</tspan><tspan dy="-0.25em"> 随 n 趋于正态 (1/√n)</tspan></text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>中心极限定理（CLT）：只要母体方差 &sigma;<sup>2</sup> &lt; &infin;，无论原分布如何偏斜或离散，样本均值 <strong><i class="lk-var">X&#772;<sub>n</sub></i> &sim; N(&mu;, &sigma;<sup>2</sup>/<i class="lk-var">n</i>)</strong> 且标准误以 <strong>1/&radic;<i class="lk-var">n</i></strong> 速率收窄。</figcaption>
  <ol class="ve-cap">
    <li><i class="lk-var">n</i> = 1 时样本均值直方图直接复刻母体分布本身的偏态、双峰或离散形态。</li>
    <li><i class="lk-var">n</i> 增至 30 以上，样本均值直方图迅速对称钟形化，与虚线理论正态曲线严丝合缝。</li>
    <li>注意分清母体标准差 &sigma; 与均值标准误 &sigma;/&radic;<i class="lk-var">n</i>：样本量翻 4 倍，离散度才减半！</li>
  </ol>
</figure>"""
    js = (
        "(function(){var sp=document.getElementById('pc-pop'),sn=document.getElementById('pc-n'),b1=document.getElementById('pc-draw1'),"
        "b5=document.getElementById('pc-draw500'),st=document.getElementById('pc-theory'),nv=document.getElementById('pc-nv'),"
        "pg=document.getElementById('pc-pop-g'),pt=document.getElementById('pc-ptit'),hg=document.getElementById('pc-hist'),"
        "nm=document.getElementById('pc-norm'),ml=document.getElementById('pc-mu-line'),cal=document.getElementById('pc-caliper'),cl=document.getElementById('pc-cltlbl'),"
        "o1=document.getElementById('pc-n-r'),o2=document.getElementById('pc-pop-stat'),o3=document.getElementById('pc-emp-sd'),"
        "o4=document.getElementById('pc-th-se'),btn=document.getElementById('pc-reset'),pop='" + pop + "',seed=" + str(seed) + ";"
        "var NS=(document.querySelector('svg')||{}).namespaceURI||'';function mk(t,at){var e=document.createElementNS(NS,t);for(var k in at)e.setAttribute(k,String(at[k]));return e;}"
        "function lcg(s){return function(){s=(Math.imul(1664525,s)+1013904223)>>>0;return (s+0.5)/4294967296;};}"
        "function meta(p){if(p==='exp_skew')return{mu:1.0,sg:1.0,lo:0,hi:3.2,name:'右偏指数 E(1)'};"
        "if(p==='uniform')return{mu:0.5,sg:Math.sqrt(1/12),lo:0,hi:1.0,name:'均匀分布 U(0,1)'};"
        "if(p==='bimodal')return{mu:0.5,sg:0.35,lo:0,hi:1.0,name:'双峰对称分布'};"
        "return{mu:0.3,sg:Math.sqrt(0.21),lo:0,hi:1.0,name:'伯努利 B(1,0.3)'};}"
        "function drawX(p,rng){var u=rng();if(p==='exp_skew')return -Math.log(Math.max(1e-6,1-u));"
        "if(p==='uniform')return u;if(p==='bimodal')return u<0.5?0.15:0.85;return u<0.3?1.0:0.0;}"
        "function upd(cnt){var n=sn?+sn.value:10,showT=st?st.checked:true,trials=cnt||500;"
        "if(nv)nv.textContent=String(n);var m=meta(pop),rng=lcg(seed*7919+n*17);"
        "while(pg&&pg.firstChild)pg.removeChild(pg.firstChild);"
        "if(pg){if(pop==='exp_skew'){var p=['M80 156'];for(var i=0;i<=40;i++){var x=3.2*i/40;p.push('L'+(80+x/3.2*480).toFixed(1)+' '+(156-Math.exp(-x)*94).toFixed(1));}p.push('L560 156 Z');pg.appendChild(mk('path',{d:p.join(' '),fill:'url(#pcss-g-acc)',stroke:'var(--text)','stroke-width':'2'}));}"
        "else if(pop==='uniform'){pg.appendChild(mk('rect',{x:'80',y:'72',width:'480',height:'84',fill:'url(#pcss-g-acc)',stroke:'var(--text)','stroke-width':'2'}));}"
        "else if(pop==='bimodal'){pg.appendChild(mk('rect',{x:'138',y:'66',width:'40',height:'90',rx:'3',fill:'url(#pcss-g-acc)',stroke:'var(--accent)'}));pg.appendChild(mk('rect',{x:'462',y:'66',width:'40',height:'90',rx:'3',fill:'url(#pcss-g-acc)',stroke:'var(--accent)'}));}"
        "else{pg.appendChild(mk('rect',{x:'110',y:'58',width:'42',height:'98',rx:'3',fill:'url(#pcss-g-info)',stroke:'var(--info)'}));pg.appendChild(mk('rect',{x:'488',y:'108',width:'42',height:'48',rx:'3',fill:'url(#pcss-g-acc)',stroke:'var(--accent)'}));}}"
        "if(pt)pt.textContent='母体: '+m.name+' (μ='+m.mu.toFixed(2)+', σ='+m.sg.toFixed(2)+')';"
        "var means=[],sumM=0;for(var t=0;t<trials;t++){var s=0;for(var j=0;j<n;j++)s+=drawX(pop,rng);var xb=s/n;means.push(xb);sumM+=xb;}"
        "var empMean=sumM/trials,sq=0;for(var t=0;t<trials;t++){var d=means[t]-empMean;sq+=d*d;}var empSD=Math.sqrt(sq/Math.max(1,trials-1));"
        "var bins=20,cnts=new Array(bins).fill(0),lo=m.lo,hi=m.hi,bw=(hi-lo)/bins;"
        "for(var t=0;t<trials;t++){var idx=Math.floor((means[t]-lo)/bw);if(idx<0)idx=0;if(idx>=bins)idx=bins-1;cnts[idx]++;}"
        "var maxC=Math.max(1,Math.max.apply(null,cnts));"
        "while(hg&&hg.firstChild)hg.removeChild(hg.firstChild);"
        "var x0=80,W=480,colW=W/bins;"
        "for(var b=0;b<bins;b++){var bh=cnts[b]/maxC*142;if(hg)hg.appendChild(mk('rect',{x:(x0+b*colW+1).toFixed(1),y:(342-bh).toFixed(1),width:Math.max(2,colW-2).toFixed(1),height:Math.max(1,bh).toFixed(1),rx:'2',fill:'url(#pcss-g-info)',stroke:'var(--info)','stroke-width':'1'}));}"
        "var thSE=m.sg/Math.sqrt(n);if(nm){if(showT){var npts=[];for(var i=0;i<=80;i++){var xv=lo+(hi-lo)*i/80,z=(xv-m.mu)/thSE,dens=Math.exp(-0.5*z*z)/(thSE*Math.sqrt(2*Math.PI));"
        "var hNorm=Math.min(156,dens*bw*trials/maxC*142);npts.push((i===0?'M':'L')+(x0+(xv-lo)/(hi-lo)*W).toFixed(1)+' '+(342-hNorm).toFixed(1));}"
        "nm.setAttribute('d',npts.join(' '));nm.style.display='inline';}else nm.style.display='none';}"
        "var muX=x0+(m.mu-lo)/(hi-lo)*W,sePx=Math.max(8,thSE/(hi-lo)*W);"
        "if(ml){ml.setAttribute('x1',muX.toFixed(1));ml.setAttribute('x2',muX.toFixed(1));}"
        "if(cal){cal.setAttribute('x1',Math.max(80,muX-sePx).toFixed(1));cal.setAttribute('x2',Math.min(560,muX+sePx).toFixed(1));}"
        "if(cl)cl.textContent='n='+n+' 均值分布 (理论 σ/√n='+thSE.toFixed(3)+')';"
        "if(o1)o1.textContent='样本量 n = '+n;if(o2)o2.textContent='母体 (μ='+m.mu.toFixed(2)+', σ='+m.sg.toFixed(2)+')';"
        "if(o3)o3.textContent=trials+' 组经验标准差 = '+empSD.toFixed(3);if(o4)o4.textContent='理论标准误 σ/√n = '+thSE.toFixed(3);}"
        "if(sp){var btns=sp.querySelectorAll('button');for(var i=0;i<btns.length;i++){(function(bt){bt.addEventListener('click',function(){pop=bt.getAttribute('data-val')||bt.value;for(var j=0;j<btns.length;j++){btns[j].setAttribute('aria-pressed',btns[j]===bt?'true':'false');}upd(500);});})(btns[i]);}}"
        "if(b1)b1.addEventListener('click',function(){seed=(seed%97)+1;upd(30);});"
        "if(b5)b5.addEventListener('click',function(){seed=(seed%97)+1;upd(500);});"
        "[sn,st].forEach(function(el){if(el){el.addEventListener('input',function(){upd(500);});el.addEventListener('change',function(){upd(500);});}});"
        f"if(btn)btn.addEventListener('click',function(){{seed={seed};pop='{pop}';if(sn)sn.value='{n_val}';if(st)st.checked={'true' if show_theory else 'false'};"
        "if(sp){var btns=sp.querySelectorAll('button');for(var j=0;j<btns.length;j++)btns[j].setAttribute('aria-pressed',btns[j].getAttribute('data-val')===pop?'true':'false');}upd(500);});upd(500);})();"
    )
    return _doc(
        register="instrument",
        title="中心极限定理与样本均值抽样模拟器",
        subtitle="调节母体类型与样本量 n，观察样本均值直方图如何正态化并按 1/√n 收窄",
        body_html=body,
        script_js=js,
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
    ai, di = int(round(alpha * 100)), int(round(delta * 10))
    seg_tab = _seg_group("ph-tab", "切换置信区间覆盖率与假设检验功效视图", [("ci", "CI 50组覆盖"), ("ht", "α/β 与功效")], tab)
    seg_conf = _seg_group("ph-conf", "选择置信水平", [("90", "90%"), ("95", "95%"), ("99", "99%")], str(conf))
    body = f"""<section class="ctrl-bar">
  {seg_tab}
  {seg_conf}
  <label for="ph-n">样本量 <i class="lk-var">n</i>: <strong id="ph-nv">{n_val}</strong>
    <input id="ph-n" class="lk-slider" type="range" min="10" max="100" value="{n_val}" aria-label="调整样本量 n">
  </label>
  <label for="ph-alpha">一类错误 &alpha;: <strong id="ph-av">{alpha:.2f}</strong>
    <input id="ph-alpha" class="lk-slider" type="range" min="1" max="20" value="{ai}" aria-label="调整一类错误概率 alpha">
  </label>
  <label for="ph-delta">备择偏移 &delta;: <strong id="ph-dv">{delta:.1f}</strong>
    <input id="ph-delta" class="lk-slider" type="range" min="2" max="20" value="{di}" aria-label="调整备择假设真实效应量 delta">
  </label>
  <button type="button" id="ph-resample" class="tab-btn" aria-label="重新抽样 50 组置信区间">重抽 50 组</button>
  <button type="button" id="ph-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar">
  <span class="lk-kpi" id="ph-cov">50 组覆盖命中率 = 47/50 (94%)</span>
  <span class="lk-kpi" id="ph-alpha-r">一类错误 α = {alpha:.2f}</span>
  <span class="lk-kpi" id="ph-beta">二类错误 β = 0.01</span>
  <span class="lk-kpi" id="ph-power">检验功效 1-β = 0.99</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="置信区间覆盖率频率学派解释与两类错误功效跷跷板图">
      <title>置信区间覆盖率与假设检验 α/β 功效对偶图</title>
      <desc>Tab A 50 组清晰间距置信区间与覆盖率仪表；Tab B 双高斯密度曲线分色标 α、β 与功效 1-β</desc>
      {_defs_4layer("pciht")}
      <rect width="640" height="400" rx="10" fill="var(--surface)" stroke="var(--border)"/>
      <rect width="640" height="400" rx="10" fill="url(#pciht-dots)"/>
      <g data-s="1">
        <g id="ph-g-ci">
          <line x1="220" y1="42" x2="220" y2="350" stroke="var(--text)" stroke-dasharray="5 3" stroke-width="2"/>
          <text class="th lk-halo" x="220" y="30" text-anchor="middle">真值 μ = 0 (固定不变!)</text>
          <g id="ph-cis"></g>
          <rect x="424" y="64" width="188" height="260" rx="8" fill="var(--bg)" fill-opacity="0.58" stroke="var(--border-bright)"/>
          <text class="th lk-halo" x="518" y="98" text-anchor="middle">覆盖率仪表</text>
          <rect x="454" y="138" width="128" height="28" rx="6" fill="none" stroke="var(--border-bright)"/>
          <rect id="ph-cov-bar" x="454" y="138" width="120" height="28" rx="6" fill="url(#pciht-g-ok)" stroke="var(--ok)" stroke-width="1.4"/>
          <text id="ph-cov-pct" class="ve-el lk-halo" x="518" y="210" text-anchor="middle">命中 47/50 (94%)</text>
          <text class="ts lk-halo" x="518" y="256" text-anchor="middle">绿线=命中 · 红线=漏失</text>
        </g>
        <g id="ph-g-ht" style="display:none">
          <line x1="60" y1="312" x2="584" y2="312" stroke="var(--border-bright)" stroke-width="1.6"/>
          <path id="ph-sh-p" fill="url(#pciht-g-ok)" opacity="0.55" stroke="none" d=""/>
          <path id="ph-sh-a" fill="url(#pciht-g-risk)" stroke="none" d=""/>
          <path id="ph-sh-b" fill="url(#pciht-g-info)" stroke="none" d=""/>
          <path id="ph-h0" fill="none" stroke="var(--text)" stroke-width="2.2" d=""/>
          <path id="ph-h1" fill="none" stroke="var(--ok)" stroke-width="2.4" d=""/>
          <line id="ph-crit" x1="340" y1="48" x2="340" y2="312" stroke="var(--accent)" stroke-dasharray="4 3" stroke-width="2.2"/>
          <circle id="ph-crit-dot" cx="340" cy="312" r="5.5" fill="var(--accent)" stroke="var(--surface)" stroke-width="2"/>
          <text class="ts lk-halo" x="175" y="48" text-anchor="middle">原假设 H<tspan dy="0.25em" font-size="0.72em">0</tspan><tspan dy="-0.25em">: μ=0</tspan></text>
          <text class="ve-el lk-halo" id="ph-h1lbl" x="465" y="48" text-anchor="middle">备择 H<tspan dy="0.25em" font-size="0.72em">1</tspan><tspan dy="-0.25em">: μ=δ</tspan></text>
        </g>
      </g>
      <g data-s="2">
        <text class="ts lk-halo" id="ph-s2txt" x="220" y="378" text-anchor="middle">μ 固定, 随机波动的是区间 [L, U]</text>
      </g>
      <g data-s="3">
        <text class="ve-el lk-halo" id="ph-s3txt" x="518" y="378" text-anchor="middle">区间与检验对偶: 1-α</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>置信水平 95% 并非“真值有 95% 概率落在此区间”，而是<strong>重复抽样构造区间约 95% 会覆盖真值</strong>；固定 <i class="lk-var">n</i> 时降低 &alpha; 必使 &beta; 上升，唯增大 <i class="lk-var">n</i> 可双降两类错误。</figcaption>
  <ol class="ve-cap">
    <li>Tab A 中真值 &mu; = 0 竖线固定，50 条水平区间各自随机跳动，其中落空红线即为未覆盖样本。</li>
    <li>Tab B 中临界线右移减小一类错误 &alpha;（拒真）时，左侧二类错误 &beta;（纳伪）同步增大。</li>
    <li>增大样本量 <i class="lk-var">n</i> 压缩两曲线宽度 &sigma;/&radic;<i class="lk-var">n</i>，使 &alpha; 与 &beta; 同时下降，功效 1 &minus; &beta; 升高。</li>
  </ol>
</figure>"""
    js = (
        "(function(){var st=document.getElementById('ph-tab'),sc=document.getElementById('ph-conf'),sn=document.getElementById('ph-n'),"
        "sa=document.getElementById('ph-alpha'),sd=document.getElementById('ph-delta'),br=document.getElementById('ph-resample'),"
        "nv=document.getElementById('ph-nv'),av=document.getElementById('ph-av'),dv=document.getElementById('ph-dv'),"
        "gci=document.getElementById('ph-g-ci'),ght=document.getElementById('ph-g-ht'),cis=document.getElementById('ph-cis'),"
        "cb=document.getElementById('ph-cov-bar'),cp=document.getElementById('ph-cov-pct'),"
        "h0=document.getElementById('ph-h0'),h1=document.getElementById('ph-h1'),shp=document.getElementById('ph-sh-p'),sha=document.getElementById('ph-sh-a'),"
        "shb=document.getElementById('ph-sh-b'),cr=document.getElementById('ph-crit'),cd=document.getElementById('ph-crit-dot'),hl=document.getElementById('ph-h1lbl'),"
        "s2=document.getElementById('ph-s2txt'),s3=document.getElementById('ph-s3txt'),o1=document.getElementById('ph-cov'),"
        "o2=document.getElementById('ph-alpha-r'),o3=document.getElementById('ph-beta'),o4=document.getElementById('ph-power'),"
        "btn=document.getElementById('ph-reset'),tb='" + tab + "',cf=" + str(conf) + ",seed=" + str(seed) + ";"
        "var NS=(document.querySelector('svg')||{}).namespaceURI||'';function mk(t,at){var e=document.createElementNS(NS,t);for(var k in at)e.setAttribute(k,String(at[k]));return e;}"
        "function lcg(s){return function(){s=(Math.imul(1664525,s)+1013904223)>>>0;return (s+0.5)/4294967296;};}"
        "function normCdf(x){var t=1/(1+0.2316419*Math.abs(x)),d=0.3989423*Math.exp(-x*x/2);"
        "var p=d*t*(0.3193815+t*(-0.3565638+t*(1.781478+t*(-1.821256+t*1.330274))));return x>0?1-p:p;}"
        "function normInv(p){var lo=-5,hi=5;for(var i=0;i<36;i++){var mid=0.5*(lo+hi);if(normCdf(mid)<p)lo=mid;else hi=mid;}return 0.5*(lo+hi);}"
        "function upd(){var n=sn?+sn.value:25,al=sa?(+sa.value)/100:0.05,dl=sd?(+sd.value)/10:0.8;"
        "if(nv)nv.textContent=String(n);if(av)av.textContent=al.toFixed(2);if(dv)dv.textContent=dl.toFixed(1);"
        "if(gci)gci.style.display=tb==='ci'?'inline':'none';if(ght)ght.style.display=tb==='ht'?'inline':'none';"
        "var se=1/Math.sqrt(n),zConf=cf===90?1.6449:(cf===99?2.5758:1.96),halfW=zConf*se,rng=lcg(seed*65537+cf*31+n*13),hits=0;"
        "while(cis&&cis.firstChild)cis.removeChild(cis.firstChild);"
        "for(var i=0;i<50;i++){var u1=Math.max(1e-6,rng()),u2=rng(),z=Math.sqrt(-2*Math.log(u1))*Math.cos(2*Math.PI*u2),xb=z*se;"
        "var lo=xb-halfW,hi=xb+halfW,hit=(lo<=0&&hi>=0);if(hit)hits++;"
        "if(cis){var px1=Math.max(36,220+lo*190),px2=Math.min(404,220+hi*190),py=48+i*6.0;"
        "cis.appendChild(mk('line',{x1:px1.toFixed(1),y1:py.toFixed(1),x2:px2.toFixed(1),y2:py.toFixed(1),stroke:hit?'var(--ok)':'var(--risk)','stroke-width':'2.2'}));}}"
        "if(cb)cb.setAttribute('width',(hits/50*128).toFixed(1));"
        "if(cp)cp.textContent='命中 '+hits+'/50 ('+(hits*2)+'%)';"
        "var zA=normInv(1-al),cVal=zA*se,beta=normCdf((cVal-dl)/se),pwr=1-beta;"
        "var xMin=-1.0,xMax=2.6,px=function(x){return 68+(x-xMin)/(xMax-xMin)*508;};"
        "var g0=function(x){var z=x/se;return Math.exp(-0.5*z*z)/(se*Math.sqrt(2*Math.PI));};"
        "var g1=function(x){var z=(x-dl)/se;return Math.exp(-0.5*z*z)/(se*Math.sqrt(2*Math.PI));};"
        "var peak=g0(0),py=function(y){return 312-y/peak*225;},p0=[],p1=[],saP=['M'+px(cVal).toFixed(1)+' 312'],sbP=['M'+px(xMin).toFixed(1)+' 312'],spP=['M'+px(cVal).toFixed(1)+' 312'];"
        "for(var i=0;i<=120;i++){var xv=xMin+(xMax-xMin)*i/120,y0=g0(xv),y1=g1(xv);"
        "p0.push((i===0?'M':'L')+px(xv).toFixed(1)+' '+py(y0).toFixed(1));p1.push((i===0?'M':'L')+px(xv).toFixed(1)+' '+py(y1).toFixed(1));"
        "if(xv>=cVal){saP.push('L'+px(xv).toFixed(1)+' '+py(y0).toFixed(1));spP.push('L'+px(xv).toFixed(1)+' '+py(y1).toFixed(1));}"
        "if(xv<=cVal)sbP.push('L'+px(xv).toFixed(1)+' '+py(y1).toFixed(1));}"
        "saP.push('L'+px(xMax).toFixed(1)+' 312 Z');spP.push('L'+px(xMax).toFixed(1)+' 312 Z');sbP.push('L'+px(cVal).toFixed(1)+' 312 Z');"
        "if(h0)h0.setAttribute('d',p0.join(' '));if(h1)h1.setAttribute('d',p1.join(' '));"
        "if(sha)sha.setAttribute('d',saP.join(' '));if(shb)shb.setAttribute('d',sbP.join(' '));if(shp)shp.setAttribute('d',spP.join(' '));"
        "if(cr){cr.setAttribute('x1',px(cVal).toFixed(1));cr.setAttribute('x2',px(cVal).toFixed(1));}"
        "if(cd)cd.setAttribute('cx',px(cVal).toFixed(1));"
        "if(hl)hl.textContent='备择 H₁: μ='+dl.toFixed(1);"
        "if(s2)s2.textContent=tb==='ci'?'随机的是每次区间, μ=0 固定':'红区 α='+al.toFixed(2)+' · 蓝区 β='+beta.toFixed(3);"
        "if(s3)s3.textContent=tb==='ci'?'命中 '+hits+'/50 ('+(hits*2)+'%)':'功效 1-β = '+pwr.toFixed(3);"
        "if(o1)o1.textContent='50 组覆盖命中率 = '+hits+'/50 ('+(hits*2)+'%)';if(o2)o2.textContent='一类错误 α = '+al.toFixed(2);"
        "if(o3)o3.textContent='二类错误 β = '+beta.toFixed(3);if(o4)o4.textContent='检验功效 1-β = '+pwr.toFixed(3);}"
        "if(st){var btns=st.querySelectorAll('button');for(var i=0;i<btns.length;i++){(function(bt){bt.addEventListener('click',function(){tb=bt.getAttribute('data-val')||bt.value;for(var j=0;j<btns.length;j++){btns[j].setAttribute('aria-pressed',btns[j]===bt?'true':'false');}upd();});})(btns[i]);}}"
        "if(sc){var btns2=sc.querySelectorAll('button');for(var i=0;i<btns2.length;i++){(function(bt){bt.addEventListener('click',function(){cf=+(bt.getAttribute('data-val')||bt.value);for(var j=0;j<btns2.length;j++){btns2[j].setAttribute('aria-pressed',btns2[j]===bt?'true':'false');}upd();});})(btns2[i]);}}"
        "if(br)br.addEventListener('click',function(){seed=(seed%97)+1;upd();});"
        "[sn,sa,sd].forEach(function(el){if(el){el.addEventListener('input',upd);el.addEventListener('change',upd);}});"
        f"if(btn)btn.addEventListener('click',function(){{seed={seed};tb='{tab}';cf={conf};if(sn)sn.value='{n_val}';if(sa)sa.value='{ai}';if(sd)sd.value='{di}';"
        "var p1=st?st.querySelectorAll('button'):[];for(var j=0;j<p1.length;j++)p1[j].setAttribute('aria-pressed',p1[j].getAttribute('data-val')===tb?'true':'false');"
        "var p2=sc?sc.querySelectorAll('button'):[];for(var j=0;j<p2.length;j++)p2[j].setAttribute('aria-pressed',p2[j].getAttribute('data-val')===String(cf)?'true':'false');upd();});upd();})();"
    )
    return _doc(
        register="instrument",
        title="置信区间覆盖率与假设检验 α/β 功效对偶仪",
        subtitle="切换 50 组频率学派覆盖模拟与 α/β 两类错误跷跷板，体会样本量 n 的双降威力",
        body_html=body,
        script_js=js,
    )
