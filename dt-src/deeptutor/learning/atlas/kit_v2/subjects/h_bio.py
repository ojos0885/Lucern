"""High School Biology Kit v2 interactive template builders (7 templates)."""

from __future__ import annotations

import html as html_lib
from typing import Any

from ..shell import (
    _defs_4layer,
    _doc,
    _js_str,
    _safe_int,
    _safe_str,
    _seg_group,
)

def _build_bio_punnett_pedigree(params: dict[str, Any]) -> str:
    mode_raw = _safe_str(params.get("mode"), "monohybrid")
    mode = "lethal" if mode_raw == "lethal" else ("xlinked" if mode_raw == "xlinked" else "mono")
    p1 = _safe_str(params.get("p1"), "Aa")
    p2 = _safe_str(params.get("p2"), "Aa")
    mate = _safe_str(params.get("mate"), "self")
    if mate not in ("self", "random"):
        mate = "self"
    epi = _safe_str(params.get("epi"), "none")
    if epi not in ("none", "9331", "97", "1231", "151"):
        epi = "none"

    def _parse_mono_alleles(gt: str) -> tuple[str, str]:
        cleaned = "".join(ch for ch in gt if ch.isalpha())
        if len(cleaned) >= 2 and cleaned[0].lower() == cleaned[1].lower():
            return cleaned[0], cleaned[1]
        if len(cleaned) == 1:
            return cleaned[0], cleaned[0]
        return "A", "a"

    def _norm_gt(a: str, b: str) -> str:
        if a.lower() == b.lower() and a != b:
            return f"{a.upper()}{b.lower()}"
        return f"{a}{b}"

    a1, a2 = _parse_mono_alleles(p1)
    b1, b2 = _parse_mono_alleles(p2)
    dom_sym = a1.upper()
    rec_sym = a1.lower()
    raw_cells = [_norm_gt(a1, b1), _norm_gt(a1, b2), _norm_gt(a2, b1), _norm_gt(a2, b2)]
    lethal_gt = f"{dom_sym}{dom_sym}"
    if mode == "xlinked":
        top_g1, top_g2 = f"♂ {dom_sym} (Xᴮ)", "♂ Y"
        left_g1, left_g2 = f"♀ Xᴮ", "♀ Xᵇ"
        init_cells = ["XᴮXᴮ (1/4)", "XᴮY (1/4)", "XᴮXᵇ (1/4)", "XᵇY (1/4)"]
        init_ratio = "患病率: 总1/4 (男孩中1/2)"
        init_stack_w = 384
        init_stack_lbl = "正常 3/4 : XᵇY 患病 1/4"
    elif mode == "lethal":
        top_g1, top_g2 = f"♂ 配子 {b1}", f"♂ 配子 {b2}"
        left_g1, left_g2 = f"♀ {a1}", f"♀ {a2}"
        surv = [c for c in raw_cells if c != lethal_gt]
        denom = max(1, len(surv))
        init_cells = [f"{c} (致死)" if c == lethal_gt else f"{c} (1/{denom})" for c in raw_cells]
        counts: dict[str, int] = {}
        for c in surv:
            counts[c] = counts.get(c, 0) + 1
        init_ratio = "存活比例: " + " : ".join(f"{cnt}/{denom} {gt}" for gt, cnt in counts.items())
        dom_cnt = sum(1 for c in surv if dom_sym in c)
        init_stack_w = int(round(512 * dom_cnt / denom))
        init_stack_lbl = f"重归一: 显性 {dom_cnt}/{denom} : 隐性 {denom - dom_cnt}/{denom}"
    else:
        top_g1, top_g2 = f"♂ 配子 {b1}", f"♂ 配子 {b2}"
        left_g1, left_g2 = f"♀ {a1}", f"♀ {a2}"
        init_cells = [f"{c} (1/4)" for c in raw_cells]
        counts = {}
        for c in raw_cells:
            counts[c] = counts.get(c, 0) + 1
        init_ratio = "存活比例: " + " : ".join(
            (f"1/2 {gt}" if cnt == 2 else (f"1/1 {gt}" if cnt == 4 else f"{cnt}/4 {gt}"))
            for gt, cnt in counts.items()
        )
        dom_cnt = sum(1 for c in raw_cells if dom_sym in c)
        init_stack_w = int(round(512 * dom_cnt / 4))
        init_stack_lbl = f"显性 {dom_cnt}/4 : 隐性 {4 - dom_cnt}/4"

    seg_mode = _seg_group(
        "pun-mode",
        "选择遗传模式",
        [("mono", f"{html_lib.escape(p1)}×{html_lib.escape(p2)}"), ("lethal", f"{lethal_gt}致死"), ("xlinked", "伴X遗传")],
        mode,
    )
    seg_mate = _seg_group(
        "pun-mate",
        "切换群体自交与自由交配",
        [("self", "自交"), ("random", "自由交配")],
        mate,
    )
    seg_epi = _seg_group(
        "pun-epi",
        "选择两对基因上位性归并预设",
        [("none", "单基因"), ("9331", "9:3:3:1"), ("97", "9:7"), ("1231", "12:3:1"), ("151", "15:1")],
        epi,
    )
    body = f"""<section class="ctrl-bar">
  {seg_mode}
  {seg_mate}
  {seg_epi}
  <button type="button" id="pun-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar">
  <span class="lk-kpi" id="pun-ratio">{html_lib.escape(init_ratio)}</span>
  <span class="lk-kpi" id="pun-mate-out">自交 {rec_sym}{rec_sym} 对比自由交配</span>
  <span class="lk-kpi" id="pun-epi-out">测交归并: 单基因模式</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 600 450" role="img" aria-label="庞氏方格精确比例与9:3:3:1变式归并">
      <title>孟德尔、自交/自由交配与 9:3:3:1 变式归并器</title>
      <desc>4×4 暖纸棋盘、配子色标、致死斜纹划除与重归一化堆叠占比条</desc>
      {_defs_4layer("bpp")}
      <defs>
        <pattern id="bpp-hatch" width="10" height="10" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
          <line x1="0" y1="0" x2="0" y2="10" stroke="var(--risk)" stroke-width="2" stroke-opacity="0.45"/>
        </pattern>
      </defs>
      <rect width="600" height="450" rx="10" fill="var(--surface)" stroke="var(--border)"/>
      <rect width="600" height="450" rx="10" fill="url(#bpp-dots)"/>
      <g data-s="1">
        <rect x="86" y="34" width="96" height="28" rx="6" fill="url(#bpp-g-info)" stroke="var(--info)" stroke-width="1.4"/>
        <text id="pun-gtop1" class="th lk-halo" x="134" y="53" text-anchor="middle">{html_lib.escape(top_g1)}</text>
        <rect x="192" y="34" width="96" height="28" rx="6" fill="url(#bpp-g-acc)" stroke="var(--accent)" stroke-width="1.4"/>
        <text id="pun-gtop2" class="th lk-halo" x="240" y="53" text-anchor="middle">{html_lib.escape(top_g2)}</text>
        <rect x="30" y="72" width="48" height="92" rx="6" fill="url(#bpp-g-info)" stroke="var(--info)" stroke-width="1.4"/>
        <text id="pun-gleft1" class="th lk-halo" x="54" y="123" text-anchor="middle">{html_lib.escape(left_g1)}</text>
        <rect x="30" y="174" width="48" height="92" rx="6" fill="url(#bpp-g-acc)" stroke="var(--accent)" stroke-width="1.4"/>
        <text id="pun-gleft2" class="th lk-halo" x="54" y="225" text-anchor="middle">{html_lib.escape(left_g2)}</text>
        <rect id="pun-r00" x="86" y="72" width="96" height="92" rx="6" fill="var(--accent-dim)" stroke="var(--accent)" stroke-width="2"/>
        <rect id="pun-r00-hatch" x="86" y="72" width="96" height="92" rx="6" fill="url(#bpp-hatch)" opacity="0"/>
        <text class="th lk-halo" x="134" y="123" text-anchor="middle" id="cell-00">{html_lib.escape(init_cells[0])}</text>
        <rect id="pun-r01" x="192" y="72" width="96" height="92" rx="6" fill="url(#bpp-g-acc)" stroke="var(--accent)" stroke-width="1.8"/>
        <text class="th lk-halo" x="240" y="123" text-anchor="middle" id="cell-01">{html_lib.escape(init_cells[1])}</text>
      </g>
      <g data-s="2">
        <rect id="pun-r10" x="86" y="174" width="96" height="92" rx="6" fill="url(#bpp-g-acc)" stroke="var(--border-bright)" stroke-width="1.6"/>
        <text class="th lk-halo" x="134" y="225" text-anchor="middle" id="cell-10">{html_lib.escape(init_cells[2])}</text>
        <rect id="pun-r11" x="192" y="174" width="96" height="92" rx="6" fill="var(--surface)" stroke="var(--border-bright)" stroke-width="1.6"/>
        <text class="th lk-halo" x="240" y="225" text-anchor="middle" id="cell-11">{html_lib.escape(init_cells[3])}</text>
      </g>
      <g data-s="3">
        <rect x="312" y="34" width="258" height="232" rx="8" fill="var(--bg)" fill-opacity="0.55" stroke="var(--border)"/>
        <text class="th lk-halo" id="pun-svg-mtitle" x="441" y="64" text-anchor="middle">自交 vs 自由交配 &amp; 归并</text>
        <rect id="pun-bar1" x="332" y="88" width="160" height="18" rx="4" fill="url(#bpp-g-acc)" stroke="var(--accent)" stroke-width="1.4"/>
        <text class="ts lk-halo" id="pun-svg-m1" x="332" y="126">自交 aa = 1/6</text>
        <rect id="pun-bar2" x="332" y="144" width="104" height="18" rx="4" fill="url(#bpp-g-info)" stroke="var(--info)" stroke-width="1.4"/>
        <text class="ts lk-halo" id="pun-svg-m2" x="332" y="182">自由 aa = 1/9</text>
        <text class="ve-el lk-halo" id="pun-svg-epi" x="441" y="232" text-anchor="middle">9:3:3:1 → 测交 1:1:1:1</text>
      </g>
      <g data-s="3" class="ve-vals">
        <text class="th lk-halo" x="300" y="314" text-anchor="middle">存活表型重归一化堆叠比例条</text>
        <rect x="44" y="330" width="512" height="28" rx="6" fill="var(--bg)" stroke="var(--border)"/>
        <rect id="pun-stack-dom" x="44" y="330" width="{init_stack_w}" height="28" rx="6" fill="url(#bpp-g-acc)" stroke="var(--accent)" stroke-width="1.5"/>
        <rect id="pun-stack-rec" x="{44 + init_stack_w}" y="330" width="{512 - init_stack_w}" height="28" rx="6" fill="url(#bpp-g-info)" stroke="var(--info)" stroke-width="1.5"/>
        <text id="pun-stack-lbl" class="ts lk-halo" x="300" y="384" text-anchor="middle">{html_lib.escape(init_stack_lbl)}</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>亲本 {html_lib.escape(p1, quote=True)} × {html_lib.escape(p2, quote=True)}；混合群体<strong>自交</strong>按个体加权，<strong>自由交配</strong>先算配子频率 (<i class="lk-var">p</i> + <i class="lk-var">q</i>)<sup>2</sup>。</figcaption>
  <ol class="ve-cap">
    <li>显性纯合致死时必须剔除致死份数，以存活总份数重新归一化分母（如 2/3 <i class="lk-var">Aa</i> : 1/3 <i class="lk-var">aa</i>）。</li>
    <li>自交：2/3 <i class="lk-var">Aa</i> 自交产生 <i class="lk-var">aa</i> = 1/6；自由交配：<i class="lk-var">q</i>(<i class="lk-var">a</i>) = 1/3，子代 <i class="lk-var">aa</i> = <i class="lk-var">q</i><sup>2</sup> = 1/9。</li>
    <li>和为 16 的 9:3:3:1 变式按 9(<i class="lk-var">A_B_</i>):3(<i class="lk-var">A_bb</i>):3(<i class="lk-var">aaB_</i>):1(<i class="lk-var">aabb</i>) 归并，测交恒按 1:1:1:1 同步归并。</li>
  </ol>
</figure>"""
    js = (
        "(function(){var sel=document.getElementById('pun-mode'),mt=document.getElementById('pun-mate'),"
        "ep=document.getElementById('pun-epi'),out=document.getElementById('pun-ratio'),"
        "mo=document.getElementById('pun-mate-out'),eo=document.getElementById('pun-epi-out'),"
        "r00=document.getElementById('pun-r00'),rh=document.getElementById('pun-r00-hatch'),"
        "r01=document.getElementById('pun-r01'),r10=document.getElementById('pun-r10'),r11=document.getElementById('pun-r11'),"
        "gt1=document.getElementById('pun-gtop1'),gt2=document.getElementById('pun-gtop2'),"
        "gl1=document.getElementById('pun-gleft1'),gl2=document.getElementById('pun-gleft2'),"
        "b1=document.getElementById('pun-bar1'),b2=document.getElementById('pun-bar2'),"
        "sd=document.getElementById('pun-stack-dom'),sr=document.getElementById('pun-stack-rec'),slb=document.getElementById('pun-stack-lbl'),"
        "c00=document.getElementById('cell-00'),c01=document.getElementById('cell-01'),"
        "c10=document.getElementById('cell-10'),c11=document.getElementById('cell-11'),"
        "sm1=document.getElementById('pun-svg-m1'),sm2=document.getElementById('pun-svg-m2'),"
        "se=document.getElementById('pun-svg-epi'),btn=document.getElementById('pun-reset');"
        "var sv='" + mode + "',mv='" + mate + "',ev='" + epi + "',p1=" + _js_str(p1) + ",p2=" + _js_str(p2) + ";"
        "function parseAl(gt){var s='';for(var i=0;i<gt.length;i++){var ch=gt.charAt(i);if((ch>='A'&&ch<='Z')||(ch>='a'&&ch<='z'))s+=ch;}if(s.length>=2&&s[0].toLowerCase()===s[1].toLowerCase())return[s[0],s[1]];if(s.length===1)return[s[0],s[0]];return['A','a'];}"
        "function normGt(x,y){return(x.toLowerCase()===y.toLowerCase()&&x!==y)?(x.toUpperCase()+y.toLowerCase()):(x+y);}"
        "var al1=parseAl(p1),al2=parseAl(p2),domC=al1[0].toUpperCase(),recC=al1[0].toLowerCase(),lethGt=domC+domC;"
        "var rawCells=[normGt(al1[0],al2[0]),normGt(al1[0],al2[1]),normGt(al1[1],al2[0]),normGt(al1[1],al2[1])];"
        "function gcd(a,b){return b===0?a:gcd(b,a%b);}"
        "function frac(num,den){if(num===0)return '0';var g=gcd(num,den);return(num/g)+'/'+(den/g);}"
        "function buildMono(isLethal){var surv=isLethal?rawCells.filter(function(c){return c!==lethGt;}):rawCells;"
        "var den=Math.max(1,surv.length),cnts={};surv.forEach(function(c){cnts[c]=(cnts[c]||0)+1;});"
        "var cTxt=rawCells.map(function(c){return(isLethal&&c===lethGt)?(c+' (致死)'):(c+' (1/'+den+')');});"
        "var rParts=Object.keys(cnts).map(function(k){return frac(cnts[k],den)+' '+k;});"
        "var domN=surv.filter(function(c){return c.indexOf(domC)>=0;}).length;"
        "var wDom=Math.round(512*domN/den);"
        "var lbl=isLethal?('重归一: 显性 '+frac(domN,den)+' : 隐性 '+frac(den-domN,den)):('显性 '+frac(domN,den)+' : 隐性 '+frac(den-domN,den));"
        "return [cTxt[0],cTxt[1],cTxt[2],cTxt[3],'存活比例: '+rParts.join(' : '),wDom,lbl,'♂ 配子 '+al2[0],'♂ 配子 '+al2[1],'♀ '+al1[0],'♀ '+al1[1]];}"
        "var map={mono:buildMono(false),lethal:buildMono(true),"
        "xlinked:['XᴮXᴮ (1/4)','XᴮY (1/4)','XᴮXᵇ (1/4)','XᵇY (1/4)','患病率: 总1/4 (男孩中1/2)',384,'正常 3/4 : XᵇY 患病 1/4','♂ Xᴮ','♂ Y','♀ Xᴮ','♀ Xᵇ']};"
        "var emap={none:['单基因庞氏方格模式','9:3:3:1 → 测交 1:1:1:1',160,104],"
        "'9331':['9(A_B_):3(A_bb):3(aaB_):1(aabb) → 测交 1:1:1:1','9:3:3:1 → 测交 1:1:1:1',135,135],"
        "'97':['9(A_B_) : 7(3+3+1) → 测交 1 : (1+1+1) = 1:3','9:7 归并 → 测交 1:3',135,105],"
        "'1231':['12(9+3):3:1 → 测交 (1+1):1:1 = 2:1:1','12:3:1 归并 → 测交 2:1:1',180,60],"
        "'151':['15(9+3+3):1(aabb) → 测交 3:1','15:1 归并 → 测交 3:1',215,24]};"
        "function upd(){var d=map[sv]||map.mono;"
        "if(c00)c00.textContent=d[0];if(c01)c01.textContent=d[1];if(c10)c10.textContent=d[2];if(c11)c11.textContent=d[3];"
        "if(gt1)gt1.textContent=d[7];if(gt2)gt2.textContent=d[8];if(gl1)gl1.textContent=d[9];if(gl2)gl2.textContent=d[10];"
        "if(out)out.textContent=d[4];"
        "if(sd){sd.setAttribute('width',String(d[5]));}if(sr){sr.setAttribute('x',String(44+d[5]));sr.setAttribute('width',String(512-d[5]));}"
        "if(slb)slb.textContent=d[6];"
        "var hasLethal=(sv==='lethal'&&rawCells[0]===lethGt);"
        "if(rh)rh.setAttribute('opacity',hasLethal?'1':'0');"
        "if(r00)r00.setAttribute('stroke',hasLethal?'var(--risk)':'var(--accent)');"
        "if(r01)r01.setAttribute('stroke',sv==='xlinked'?'var(--info)':'var(--accent)');"
        "if(r10)r10.setAttribute('stroke',sv==='xlinked'?'var(--info)':'var(--border-bright)');"
        "if(r11)r11.setAttribute('stroke',sv==='xlinked'?'var(--risk)':'var(--border-bright)');"
        "var qFreq=(al1[0]===recC&&al2[0]===recC)?'1/1':((al1[0]===domC&&al1[1]===domC)||(al2[0]===domC&&al2[1]===domC))?'0':'1/3';"
        "if(mo)mo.textContent=mv==='self'?'自交加权: '+p1+'×'+p2+' → '+recC+recC+' 按个体配子加权':'自由交配: 配子比 q('+recC+')='+qFreq+' → '+recC+recC+'=q²';"
        "if(sm1)sm1.textContent=mv==='self'?'★ 自交 '+recC+recC+' = 1/6':'自交对照 '+recC+recC+' = 1/6';"
        "if(sm2)sm2.textContent=mv==='random'?'★ 自由 '+recC+recC+' = 1/9':'自由对照 '+recC+recC+' = 1/9';"
        "var ed=emap[ev]||emap.none;if(eo)eo.textContent='测交归并: '+ed[0];if(se)se.textContent=ed[1];"
        "if(b1)b1.setAttribute('width',String(ev==='none'?(mv==='self'?175:115):ed[2]));"
        "if(b2)b2.setAttribute('width',String(ev==='none'?(mv==='random'?175:115):ed[3]));}"
        "function wireSeg(seg,setter){if(!seg)return;var btns=seg.querySelectorAll('button');for(var i=0;i<btns.length;i++){(function(bt){bt.addEventListener('click',function(){setter(bt.getAttribute('data-val')||bt.value);for(var j=0;j<btns.length;j++){btns[j].setAttribute('aria-pressed',btns[j]===bt?'true':'false');}upd();});})(btns[i]);}}"
        "wireSeg(sel,function(v){sv=v;});wireSeg(mt,function(v){mv=v;});wireSeg(ep,function(v){ev=v;});"
        "if(btn)btn.addEventListener('click',function(){sv='" + mode + "';mv='" + mate + "';ev='" + epi + "';"
        "var pairs=[[sel,sv],[mt,mv],[ep,ev]];for(var k=0;k<pairs.length;k++){var g=pairs[k][0],val=pairs[k][1];if(g){var bs=g.querySelectorAll('button');for(var j=0;j<bs.length;j++)bs[j].setAttribute('aria-pressed',bs[j].getAttribute('data-val')===val?'true':'false');}}upd();});upd();})();"
    )
    return _doc(
        register="paper",
        title="孟德尔、自交自由交配与 9:3:3:1 变式求解器",
        subtitle="切换致死/伴X/自交vs自由交配与 9:3:3:1 归并，实时输出精确分数",
        body_html=body,
        script_js=js,
    )


def _build_bio_photo_resp(params: dict[str, Any]) -> str:
    light = _safe_int(params.get("light", 60), 60, lo=0, hi=100)
    resp = _safe_int(params.get("resp", 4), 4, lo=0, hi=50)
    perturb = _safe_str(params.get("perturb"), "normal")
    if perturb not in ("normal", "mg_def", "co2_up", "light_off", "co2_off"):
        perturb = "normal"
    seg_pt = _seg_group(
        "pr-perturb",
        "选择光合作用环境扰动",
        [
            ("normal", "正常对照"),
            ("mg_def", "缺 Mg2+"),
            ("co2_up", "增 CO2"),
            ("light_off", "骤停光照"),
            ("co2_off", "断绝 CO2"),
        ],
        perturb,
    )
    body = f"""<section class="ctrl-bar">
  <label for="pr-light">光照强度: <strong id="pr-lv">{light}</strong>
    <input class="lk-slider" id="pr-light" type="range" min="0" max="100" value="{light}" aria-label="调整光照强度">
  </label>
  <label>环境扰动: {seg_pt}</label>
  <button type="button" id="pr-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <div class="lk-kpi"><span>总光合速率 P总</span><strong id="pr-k-g">10.8</strong></div>
  <div class="lk-kpi"><span>净光合速率 P净</span><strong id="pr-k-n">6.8</strong></div>
  <div class="lk-kpi"><span>呼吸速率 R</span><strong>{resp}</strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="总光合净光合曲线与C3C5瞬变柱图">
      <title>总光合 = 净光合 + 呼吸及光补偿点/饱和点移动</title>
      <desc>展示不同光照与环境扰动下光补偿点、光饱和点及 C3、C5、ATP 瞬时升降</desc>
      {_defs_4layer("pr")}
      <rect x="0" y="0" width="640" height="400" fill="url(#pr-dots)"></rect>
      <g data-s="1">
        <line x1="62" y1="242" x2="354" y2="242" stroke="var(--text)" stroke-width="2" marker-end="url(#pr-ah-txt)"></line>
        <line x1="62" y1="308" x2="62" y2="56" stroke="var(--text)" stroke-width="2" marker-end="url(#pr-ah-txt)"></line>
        <text class="ts" x="72" y="54">P<tspan dy="0.25em" font-size="0.72em">净</tspan></text>
        <text class="ts" x="342" y="264">光照</text>
        <path id="pr-area" d="M62 282 L116 242 L248 100 L338 100 L338 242 L116 242 Z" fill="url(#pr-g-ok)"></path>
        <path id="pr-curve" class="ve-e" d="M62 282 L116 242 L248 100 L338 100" stroke-width="3"></path>
        <circle id="pr-comp" cx="116" cy="242" r="6" fill="var(--accent)" filter="url(#pr-glow)"></circle>
        <circle id="pr-sat" cx="248" cy="100" r="6" fill="var(--ok)" filter="url(#pr-glow)"></circle>
        <line id="pr-cur-line" x1="227" y1="242" x2="227" y2="122" stroke="var(--info)" stroke-width="1.6" stroke-dasharray="4 3"></line>
        <circle id="pr-cur-pt" cx="227" cy="122" r="7" fill="var(--info)" stroke="var(--surface)" stroke-width="2" filter="url(#pr-glow)"></circle>
        <text class="ts lk-halo" id="pr-cur-lbl" x="227" y="80" text-anchor="middle">P<tspan dy="0.25em" font-size="0.72em">净</tspan><tspan dy="-0.25em">=6.8</tspan></text>
        <text class="ts lk-halo" id="pr-rtxt" x="132" y="294">呼吸 R = {resp}</text>
      </g>
      <g data-s="2" class="c-green" data-ref="gross">
        <rect x="382" y="58" width="224" height="224" rx="12" fill="var(--surface)" stroke="var(--border)" stroke-width="1.4"></rect>
        <text class="th lk-halo" x="494" y="88" text-anchor="middle">瞬时含量 (C<tspan dy="0.25em" font-size="0.72em">3</tspan><tspan dy="-0.25em"> / C</tspan><tspan dy="0.25em" font-size="0.72em">5</tspan><tspan dy="-0.25em"> / ATP)</tspan></text>
        <text class="ts" x="400" y="136">C<tspan dy="0.25em" font-size="0.72em">3</tspan></text>
        <rect id="pr-bar-c3" x="442" y="118" width="102" height="22" rx="6" fill="var(--accent)"></rect>
        <text class="ts" x="400" y="186">C<tspan dy="0.25em" font-size="0.72em">5</tspan></text>
        <rect id="pr-bar-c5" x="442" y="168" width="102" height="22" rx="6" fill="var(--info)"></rect>
        <text class="ts" x="400" y="236">ATP</text>
        <rect id="pr-bar-atp" x="442" y="218" width="102" height="22" rx="6" fill="var(--ok)"></rect>
      </g>
      <g data-s="3" class="ve-vals">
        <text class="th lk-halo" data-s="1" x="320" y="330" text-anchor="middle">步骤1: 黑暗测呼吸速率 R</text>
        <text class="th lk-halo" data-s="2" x="320" y="356" text-anchor="middle">步骤2: 光下实测为净光合 P<tspan dy="0.25em" font-size="0.72em">净</tspan></text>
        <text class="th lk-halo" data-s="3" x="320" y="382" text-anchor="middle">步骤3: 总光合 P<tspan dy="0.25em" font-size="0.72em">总</tspan><tspan dy="-0.25em"> = P</tspan><tspan dy="0.25em" font-size="0.72em">净</tspan><tspan dy="-0.25em"> + R</tspan></text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span><span class="ve-ref" data-ref="gross">总光合速率</span> <i>P</i><sub>总</sub> = <i>P</i><sub>净</sub> + <i>R</i>；骤停光照使 C<sub>3</sub> 升 C<sub>5</sub> 降，断 CO<sub>2</sub> 则相反。</figcaption>
  <ol class="ve-cap">
    <li>黑暗中只进行呼吸，测得呼吸速率 <i>R</i>；光下容器实测吸收量为净光合 <i>P</i><sub>净</sub>。</li>
    <li>缺 Mg<sup>2+</sup> 使叶绿素下降，需更强光照才达呼吸平衡：光补偿点右移、饱和点左下移。</li>
    <li>骤停光照→ATP/NADPH 骤减→C<sub>3</sub> 还原受阻（C<sub>3</sub>↑, C<sub>5</sub>↓）；断 CO<sub>2</sub>→C<sub>5</sub>↑, C<sub>3</sub>↓。</li>
  </ol>
</figure>
<div class="readout">
  <span class="pill" id="pr-gross">总光合 P总: 10.0</span>
  <span class="pill" id="pr-net">净光合 P净: 6.0</span>
  <span class="pill" id="pr-shift">曲线与碳五: 正常稳态 (C3/C5 平衡)</span>
</div>"""
    js = (
        "(function(){var l=document.getElementById('pr-light'),lv=document.getElementById('pr-lv'),"
        "pt=document.getElementById('pr-perturb'),gs=document.getElementById('pr-gross'),"
        "ns=document.getElementById('pr-net'),sh=document.getElementById('pr-shift'),"
        "kg=document.getElementById('pr-k-g'),kn=document.getElementById('pr-k-n'),"
        "cv=document.getElementById('pr-curve'),ar=document.getElementById('pr-area'),"
        "cp=document.getElementById('pr-comp'),st=document.getElementById('pr-sat'),"
        "cl=document.getElementById('pr-cur-line'),cpt=document.getElementById('pr-cur-pt'),clb=document.getElementById('pr-cur-lbl'),"
        "b3=document.getElementById('pr-bar-c3'),b5=document.getElementById('pr-bar-c5'),ba=document.getElementById('pr-bar-atp'),"
        "btn=document.getElementById('pr-reset'),R="
        + str(resp)
        + ",pv="
        + _js_str(perturb)
        + ";"
        "function sync(){if(!pt)return;pt.querySelectorAll('button').forEach(function(b){b.setAttribute('aria-pressed',b.getAttribute('data-val')===pv?'true':'false');});}"
        "function upd(){if(!l)return;var x=+l.value;"
        "var scale=pv==='mg_def'?0.65:(pv==='co2_up'?1.25:(pv==='light_off'||pv==='co2_off'?0.1:1.0));"
        "var gross=Math.min(18*scale,x*0.18*scale),net=gross-R;"
        "if(lv)lv.textContent=String(x);"
        "if(gs)gs.textContent='总光合 P总: '+gross.toFixed(1);"
        "if(ns)ns.textContent='净光合 P净: '+net.toFixed(1);"
        "if(kg)kg.textContent=gross.toFixed(1);if(kn)kn.textContent=net.toFixed(1);"
        "var cx=116,sx=248,sy=100,w3=102,w5=102,wa=102,msg='正常稳态: 光补偿点/饱和点标准位置';"
        "if(pv==='mg_def'){cx=152;sx=224;sy=148;w3=72;w5=130;wa=66;msg='缺Mg2+: 补偿点右移, 饱和点左下移';}"
        "else if(pv==='co2_up'){cx=96;sx=294;sy=72;w3=136;w5=76;wa=94;msg='增CO2: 补偿点左移, 饱和点右上移';}"
        "else if(pv==='light_off'){cx=204;sx=298;sy=242;w3=150;w5=36;wa=28;msg='骤停光照: ATP↓ → C3↑, C5↓';}"
        "else if(pv==='co2_off'){cx=204;sx=298;sy=242;w3=36;w5=150;wa=142;msg='断绝CO2: 固定受阻 → C3↓, C5↑, ATP↑';}"
        "if(cv)cv.setAttribute('d','M62 282 L'+cx+' 242 L'+sx+' '+sy+' L338 '+sy);"
        "if(ar)ar.setAttribute('d','M'+cx+' 242 L'+sx+' '+sy+' L338 '+sy+' L338 242 Z');"
        "if(cp)cp.setAttribute('cx',String(cx));if(st){st.setAttribute('cx',String(sx));st.setAttribute('cy',String(sy));}"
        "var lx=62+(x/100)*276,ly=sy;if(lx<=cx)ly=282-(lx-62)/Math.max(1,cx-62)*40;else if(lx<sx)ly=242-(lx-cx)/Math.max(1,sx-cx)*(242-sy);"
        "if(cl){cl.setAttribute('x1',lx.toFixed(1));cl.setAttribute('x2',lx.toFixed(1));cl.setAttribute('y2',ly.toFixed(1));}"
        "if(cpt){cpt.setAttribute('cx',lx.toFixed(1));cpt.setAttribute('cy',ly.toFixed(1));}"
        "if(clb){clb.setAttribute('x',Math.min(284,Math.max(100,lx)).toFixed(1));clb.setAttribute('y',Math.min(82,Math.max(54,sy-18)).toFixed(1));clb.textContent='P净='+net.toFixed(1);}"
        "if(b3)b3.setAttribute('width',String(w3));if(b5)b5.setAttribute('width',String(w5));if(ba)ba.setAttribute('width',String(wa));"
        "if(sh)sh.textContent=msg;}"
        "if(l)l.addEventListener('input',upd);"
        "if(pt)pt.addEventListener('click',function(e){var b=e.target.closest('button');if(!b)return;pv=b.getAttribute('data-val')||'normal';sync();upd();});"
        "if(btn)btn.addEventListener('click',function(){if(l)l.value="
        + _js_str(str(light))
        + ";pv="
        + _js_str(perturb)
        + ";sync();upd();});sync();upd();})();"
    )
    return _doc(
        register="instrument",
        title="光合作用与细胞呼吸能量账本及曲线仪",
        subtitle="拖动光照与切换环境扰动，拆解总/净光合与光补偿点/饱和点及 C₃/C₅ 瞬变",
        body_html=body,
        script_js=js,
    )


def _build_bio_action_potential(params: dict[str, Any]) -> str:
    stim = _safe_int(params.get("stim", 55), 55, lo=10, hi=90)
    na_ext = _safe_int(params.get("na_ext", 140), 140, lo=60, hi=200)
    k_ext = _safe_int(params.get("k_ext", 4), 4, lo=2, hi=12)
    galv = _safe_str(params.get("galv_pos"), "axon_mid")
    if galv not in ("axon_mid", "axon_off", "syn_pre", "syn_post"):
        galv = "axon_mid"
    seg_galv = _seg_group(
        "ap-galv",
        "选择电流表与突触刺激位置",
        [
            ("axon_mid", "纤维中点"),
            ("axon_off", "纤维偏左"),
            ("syn_pre", "突触前"),
            ("syn_post", "突触后"),
        ],
        galv,
    )
    body = f"""<section class="ctrl-bar">
  <label for="ap-stim">刺激强度: <strong id="ap-sv">{stim}</strong>
    <input id="ap-stim" class="lk-slider" type="range" min="10" max="90" value="{stim}" aria-label="调整电刺激强度">
  </label>
  <label for="ap-na">[Na⁺]<sub>外</sub>: <strong id="ap-nav">{na_ext} mM</strong>
    <input id="ap-na" class="lk-slider" type="range" min="60" max="200" value="{na_ext}" aria-label="调整胞外钠离子浓度">
  </label>
  <label for="ap-k">[K⁺]<sub>外</sub>: <strong id="ap-kv">{k_ext} mM</strong>
    <input id="ap-k" class="lk-slider" type="range" min="2" max="12" value="{k_ext}" aria-label="调整胞外钾离子浓度">
  </label>
  {seg_galv}
  <button type="button" id="ap-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar">
  <span class="lk-kpi" id="ap-out">状态: 达到阈电位，产生动作电位 (+30 mV)</span>
  <span class="lk-kpi" id="ap-galv-out">电流表偏转: 0 次 (同时到达两极抵消)</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="神经动作电位波形与电流表偏转步进">
      <title>神经纤维静息/动作电位与跨突触电流表偏转</title>
      <desc>平滑生理动作电位波形（静息/去极化/复极化/超极化）与轴突极性波和电流表指针</desc>
      {_defs_4layer("bap")}
      <rect width="640" height="400" rx="10" fill="var(--surface)" stroke="var(--border)"/>
      <rect width="640" height="400" rx="10" fill="url(#bap-dots)"/>
      <rect x="64" y="34" width="110" height="196" fill="url(#bap-g-info)" opacity="0.45"/>
      <rect x="174" y="34" width="82" height="196" fill="url(#bap-g-acc)" opacity="0.5"/>
      <rect x="256" y="34" width="90" height="196" fill="url(#bap-g-ok)" opacity="0.45"/>
      <line x1="64" y1="186" x2="584" y2="186" stroke="var(--border-bright)" stroke-dasharray="4 4"/>
      <line x1="64" y1="158" x2="584" y2="158" stroke="var(--risk)" stroke-dasharray="3 3" stroke-width="1.3"/>
      <text class="ts lk-halo" x="168" y="148" text-anchor="end">阈电位 -55mV</text>
      <text class="ts lk-halo" id="ap-rest-lbl" x="58" y="190" text-anchor="end">-70mV</text>
      <path id="ap-w1" data-s="1" class="ve-e" d="M64 186 H174"/>
      <path id="ap-w2" data-s="2" class="ve-e" d="M174 186 C204 184, 224 58, 256 58"/>
      <path id="ap-w3" data-s="3" class="ve-e" d="M256 58 C288 58, 310 212, 346 212 C372 212, 396 186, 460 186 H584"/>
      <text class="ts lk-halo" data-s="1" x="118" y="54" text-anchor="middle">静息 K<tspan dy="-0.35em" font-size="0.72em">+</tspan><tspan dy="0.35em">外流</tspan></text>
      <text class="th lk-halo" id="ap-peak-lbl" data-s="2" x="230" y="24" text-anchor="middle">Na<tspan dy="-0.35em" font-size="0.72em">+</tspan><tspan dy="0.35em">内流 (+30 mV)</tspan></text>
      <text class="ts lk-halo" data-s="3" x="418" y="54" text-anchor="middle">K<tspan dy="-0.35em" font-size="0.72em">+</tspan><tspan dy="0.35em">外流复极/超极化</tspan></text>
      <g data-s="3">
        <rect x="44" y="256" width="340" height="106" rx="8" fill="var(--bg)" fill-opacity="0.6" stroke="var(--border)"/>
        <rect x="64" y="294" width="210" height="32" rx="6" fill="var(--surface)" stroke="var(--text)" stroke-width="1.8"/>
        <rect id="ap-exc-zone" x="144" y="294" width="54" height="32" fill="url(#bap-g-acc)" stroke="var(--accent)" stroke-width="1.6"/>
        <text id="ap-pol-txt" class="ts lk-halo" x="171" y="314" text-anchor="middle">外负内正</text>
        <path d="M286 290 L306 310 L286 330" fill="none" stroke="var(--info)" stroke-width="2.2"/>
        <rect x="312" y="294" width="56" height="32" rx="6" fill="var(--surface)" stroke="var(--text)" stroke-width="1.8"/>
        <text class="ts lk-halo" x="214" y="280" text-anchor="middle">膜电位极性波与单向突触</text>
        <text class="ve-el lk-halo" id="ap-galv-svg" x="214" y="348" text-anchor="middle">电流表: 偏转 0 次</text>
      </g>
      <g data-s="3">
        <circle cx="504" cy="310" r="48" fill="var(--surface)" stroke="var(--info)" stroke-width="2"/>
        <line id="ap-needle" x1="504" y1="310" x2="504" y2="270" stroke="var(--accent)" stroke-width="2.6" marker-end="url(#bap-ah-acc)"/>
        <circle cx="504" cy="310" r="4.5" fill="var(--text)"/>
        <text class="ts lk-halo" x="504" y="376" text-anchor="middle">双向电流表指针</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>静息靠 K<sup>+</sup> 协助扩散外流（[K<sup>+</sup>]<sub>外</sub> 升高则静息电位绝对值减小）；去极化靠 Na<sup>+</sup> 协助扩散内流（[Na<sup>+</sup>]<sub>外</sub> 降低则峰值下降）。</figcaption>
  <ol class="ve-cap">
    <li>静息（外正内负）：K<sup>+</sup> 通道开放协助扩散外流；阈上刺激触发 Na<sup>+</sup> 大量内流（全或无）。</li>
    <li>突触仅由前膜释放递质作用于后膜受体，实现电→化学→电单向传递。</li>
    <li>膜外双极电流表：纤维中点刺激同时抵消（0 次）；偏侧或刺激突触前→2 次相反；刺激突触后→仅 1 次。</li>
  </ol>
</figure>"""
    js = (
        f"(function(){{var s=document.getElementById('ap-stim'),sv=document.getElementById('ap-sv'),"
        f"na=document.getElementById('ap-na'),nav=document.getElementById('ap-nav'),"
        f"kv=document.getElementById('ap-k'),kvv=document.getElementById('ap-kv'),"
        f"gv=document.getElementById('ap-galv'),out=document.getElementById('ap-out'),"
        f"go=document.getElementById('ap-galv-out'),gs=document.getElementById('ap-galv-svg'),"
        f"rl=document.getElementById('ap-rest-lbl'),pl=document.getElementById('ap-peak-lbl'),"
        f"ndl=document.getElementById('ap-needle'),ez=document.getElementById('ap-exc-zone'),ptxt=document.getElementById('ap-pol-txt'),"
        f"w1=document.getElementById('ap-w1'),w2=document.getElementById('ap-w2'),w3=document.getElementById('ap-w3'),"
        f"btn=document.getElementById('ap-reset'),gm='{galv}';"
        f"function upd(){{if(!s)return;var v=+s.value,naC=na?+na.value:140,kC=kv?+kv.value:4;"
        f"if(sv)sv.textContent=String(v);if(nav)nav.textContent=naC+' mM';if(kvv)kvv.textContent=kC+' mM';"
        f"var rest=Math.round(-70+(kC-4)*4),peak=Math.round(30+(naC-140)*0.25);"
        f"var ry=186-(rest+70)*0.7,py=58-(peak-30)*0.55;"
        f"if(rl){{rl.textContent=rest+'mV';rl.setAttribute('y',(ry+4).toFixed(0));}}"
        f"if(pl){{pl.textContent='Na⁺内流 (+'+peak+' mV)';pl.setAttribute('y',Math.min(24,py-18).toFixed(0));}}"
        f"if(w1)w1.setAttribute('d','M64 '+ry.toFixed(0)+' H174');"
        f"if(w2)w2.setAttribute('d',v>=45?('M174 '+ry.toFixed(0)+' C204 '+ry.toFixed(0)+', 224 '+py.toFixed(0)+', 256 '+py.toFixed(0)):('M174 '+ry.toFixed(0)+' Q210 '+(ry-16).toFixed(0)+' 256 '+ry.toFixed(0)));"
        f"if(w3)w3.setAttribute('d',v>=45?('M256 '+py.toFixed(0)+' C288 '+py.toFixed(0)+', 310 212, 346 212 C372 212, 396 '+ry.toFixed(0)+', 460 '+ry.toFixed(0)+' H584'):('M256 '+ry.toFixed(0)+' H584'));"
        f"if(out)out.textContent=v>=45?'状态: 达阈电位, 动作峰值 +'+peak+' mV (静息 '+rest+' mV)':'状态: 阈下刺激, 仅局部去极化 (静息 '+rest+' mV)';"
        f"var gtxt='电流表偏转: 0 次 (同时到达两极抵消)',stxt='电流表: 偏转 0 次 (同时到达)',deg=0,zx=144;"
        f"if(gm==='axon_off'){{gtxt='电流表偏转: 2 次方向相反 (先后到达两极)';stxt='电流表: 2 次相反偏转';deg=v>=45?-38:0;zx=90;}}"
        f"else if(gm==='syn_pre'){{gtxt='电流表偏转: 2 次方向相反 (可顺向过突触)';stxt='突触前刺激: 2 次相反偏转';deg=v>=45?38:0;zx=180;}}"
        f"else if(gm==='syn_post'){{gtxt='电流表偏转: 仅 1 次 (突触单向阻断反传)';stxt='突触后刺激: 仅偏转 1 次';deg=v>=45?28:0;zx=314;}}"
        f"if(ez)ez.setAttribute('x',String(zx));if(ptxt)ptxt.setAttribute('x',String(zx+27));"
        f"if(ndl)ndl.setAttribute('transform','rotate('+deg+' 504 310)');"
        f"if(go)go.textContent=gtxt;if(gs)gs.textContent=stxt;}}"
        f"if(gv){{var btns=gv.querySelectorAll('button');for(var i=0;i<btns.length;i++){{(function(bt){{bt.addEventListener('click',function(){{gm=bt.getAttribute('data-val')||bt.value;for(var j=0;j<btns.length;j++){{btns[j].setAttribute('aria-pressed',btns[j]===bt?'true':'false');}}upd();}});}})(btns[i]);}}}}"
        f"[s,na,kv].forEach(function(el){{if(el){{el.addEventListener('input',upd);el.addEventListener('change',upd);}}}});"
        f"if(btn)btn.addEventListener('click',function(){{gm='{galv}';if(s)s.value='{stim}';if(na)na.value='{na_ext}';if(kv)kv.value='{k_ext}';"
        f"if(gv){{var btns=gv.querySelectorAll('button');for(var j=0;j<btns.length;j++)btns[j].setAttribute('aria-pressed',btns[j].getAttribute('data-val')===gm?'true':'false');}}upd();}});upd();}})();"
    )
    return _doc(
        register="instrument",
        title="神经动作电位、离子梯度与电流表偏转仪",
        subtitle="调节刺激强度与胞外 Na⁺/K⁺ 浓度，联动波形电位与跨突触电流表偏转",
        body_html=body,
        script_js=js,
    )


def _build_bio_cell_division_sync(params: dict[str, Any]) -> str:
    div_type = _safe_str(params.get("div_type"), "meiosis")
    if div_type not in ("meiosis", "mitosis"):
        div_type = "meiosis"
    stage = _safe_int(params.get("stage", 4), 4, lo=0, hi=8)
    seg_type = _seg_group(
        "cd-type",
        "切换有丝分裂与减数分裂",
        [("meiosis", "减数分裂 (2n=4)"), ("mitosis", "有丝分裂 (2n=4)")],
        div_type,
    )
    body = f"""<section class="ctrl-bar">
  <label>分裂方式: {seg_type}</label>
  <label for="cd-stage">分裂时期: <strong id="cd-sv">减 I 后期</strong>
    <input class="lk-slider" id="cd-stage" type="range" min="0" max="8" value="{stage}" aria-label="拖动分裂时期滑块">
  </label>
  <button type="button" id="cd-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <div class="lk-kpi"><span>当前时期</span><strong id="cd-k-st">减 I 后期</strong></div>
  <div class="lk-kpi"><span>染色体 / 核DNA</span><strong id="cd-k-cnt">4 / 8</strong></div>
  <div class="lk-kpi"><span>单条染色体 DNA</span><strong id="cd-k-per">2 (含单体)</strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="有丝减数细胞分裂与三量同步曲线">
      <title>有丝/减数分裂染色体行为与三量同步曲线</title>
      <desc>同步展示 2n=4 同源染色体行为及核 DNA、染色体数、每条染色体 DNA 数三条折线跃变</desc>
      {_defs_4layer("cd")}
      <rect x="0" y="0" width="640" height="400" fill="url(#cd-dots)"></rect>
      <g data-s="1">
        <ellipse cx="156" cy="116" rx="100" ry="68" fill="url(#cd-g-info)" stroke="var(--text)" stroke-width="2.2" filter="url(#cd-glow)"></ellipse>
        <line id="cd-ch1" x1="132" y1="84" x2="132" y2="148" stroke="var(--accent)" stroke-width="4" stroke-linecap="round"></line>
        <line id="cd-ch2" x1="180" y1="84" x2="180" y2="148" stroke="var(--info)" stroke-width="4" stroke-linecap="round"></line>
        <text class="th" id="cd-stage-svg" x="436" y="76" text-anchor="middle">当前: 减数第一次分裂后期</text>
        <text class="ts" id="cd-behav" x="436" y="114" text-anchor="middle">同源染色体分离 · 着丝粒不分裂</text>
        <text class="ve-el" id="cd-cnt-svg" x="436" y="152" text-anchor="middle">染色体=4 | 单体=8 | 核DNA=8</text>
      </g>
      <g data-s="2">
        <line x1="76" y1="322" x2="574" y2="322" stroke="var(--text)" stroke-width="2" marker-end="url(#cd-ah-txt)"></line>
        <line x1="76" y1="322" x2="76" y2="206" stroke="var(--text)" stroke-width="2" marker-end="url(#cd-ah-txt)"></line>
        <text class="ts" x="34" y="226">4C/8</text>
        <text class="ts" x="34" y="274">2C/4</text>
        <polyline id="cd-l-dna" points="76,274 136,224 326,224 326,274 516,274 516,300 568,300" fill="none" stroke="var(--accent)" stroke-width="2.8"></polyline>
        <polyline id="cd-l-chr" points="76,274 326,274 326,300 456,300 456,274 516,274 516,300 568,300" fill="none" stroke="var(--info)" stroke-width="2.4"></polyline>
        <polyline id="cd-l-per" points="76,296 136,258 456,258 456,296 568,296" fill="none" stroke="var(--ok)" stroke-width="2.2" stroke-dasharray="5 3"></polyline>
        <line id="cd-cur" x1="322" y1="210" x2="322" y2="328" stroke="var(--accent)" stroke-width="2.6" stroke-dasharray="4 3"></line>
        <text class="ts" x="320" y="366" text-anchor="middle">橙:核DNA | 蓝:染色体 | 绿:单条DNA</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>铁律：<strong>染色体数永远等于着丝粒数</strong>；“每条染色体 DNA 数 2&rarr;1 骤降”必是着丝粒分裂（有丝后期或减 II 后期）。</figcaption>
  <ol class="ve-cap">
    <li>减 I 后期同源染色体分离、非同源自由组合（基因重组），着丝粒不分裂仍有染色单体。</li>
    <li>减 II 后期着丝粒分裂，姐妹染色单体分开成为独立染色体，染色体数暂恢复 2<i>n</i> 且单体归 0。</li>
    <li>显微判期三步走：一看奇偶（奇数→减 II）→二看同源→三看行为（联会/同源分离/着丝粒分裂）。</li>
  </ol>
</figure>
<div class="readout">
  <span class="pill" id="cd-out1">时期: 减 I 后期 | 染色体: 4 | 核DNA: 8 | 单体: 8</span>
  <span class="pill" id="cd-out2">每条染色体 DNA 数: 2 (着丝粒未分裂)</span>
</div>"""
    js = (
        "(function(){var tp=document.getElementById('cd-type'),sg=document.getElementById('cd-stage'),"
        "sv=document.getElementById('cd-sv'),ss=document.getElementById('cd-stage-svg'),bh=document.getElementById('cd-behav'),"
        "cs=document.getElementById('cd-cnt-svg'),cur=document.getElementById('cd-cur'),"
        "ld=document.getElementById('cd-l-dna'),lc=document.getElementById('cd-l-chr'),lp=document.getElementById('cd-l-per'),"
        "ch1=document.getElementById('cd-ch1'),ch2=document.getElementById('cd-ch2'),"
        "kst=document.getElementById('cd-k-st'),kcnt=document.getElementById('cd-k-cnt'),kper=document.getElementById('cd-k-per'),"
        "o1=document.getElementById('cd-out1'),o2=document.getElementById('cd-out2'),btn=document.getElementById('cd-reset'),tv="
        + _js_str(div_type)
        + ";"
        "var mSt=[['间期(G1)','DNA未复制',4,4,0,1],['间期(S复制)','核DNA加倍, 单体出现',4,8,8,2],"
        "['减 I 前期(四分体)','同源联会 · 非姐妹互换',4,8,8,2],['减 I 中期','四分体排赤道板',4,8,8,2],"
        "['减 I 后期','同源分离 · 自由组合',4,8,8,2],['减 I 末期','形成2个次级性母(n=2)',2,4,4,2],"
        "['减 II 中期','n=2排赤道板(无同源)',2,4,4,2],['减 II 后期','着丝粒分裂! 单体归0',4,4,0,1],"
        "['减 II 末期(配子)','子细胞 n=2, DNA减半',2,2,0,1]];"
        "var tSt=[['间期(G1)','DNA未复制',4,4,0,1],['间期(S复制)','DNA复制完成',4,8,8,2],"
        "['有丝前期','散乱分布, 纺锤体出现',4,8,8,2],['有丝中期','着丝粒排赤道板(最佳)',4,8,8,2],"
        "['有丝后期','着丝粒分裂! 染色体加倍',8,8,0,1],['有丝后期(4n)','两极各4条染色体',8,8,0,1],"
        "['有丝末期','形成2个二倍体子细胞',4,4,0,1],['子细胞(G1)','恢复 2n=4 稳态',4,4,0,1],['子细胞(G1)','恢复 2n=4 稳态',4,4,0,1]];"
        "function sync(){if(!tp)return;tp.querySelectorAll('button').forEach(function(b){b.setAttribute('aria-pressed',b.getAttribute('data-val')===tv?'true':'false');});}"
        "function upd(){var idx=sg?+sg.value:4,arr=(tv==='meiosis'?mSt:tSt)[idx];"
        "if(sv)sv.textContent=arr[0];if(ss)ss.textContent='当前: '+arr[0];if(bh)bh.textContent=arr[1];"
        "if(cs)cs.textContent='染色体='+arr[2]+' | 单体='+arr[4]+' | 核DNA='+arr[3];"
        "if(kst)kst.textContent=arr[0];if(kcnt)kcnt.textContent=arr[2]+' / '+arr[3];if(kper)kper.textContent=arr[5]+(arr[5]===1?' (无单体)':' (含单体)');"
        "var px=76+(idx/8)*492;if(cur){cur.setAttribute('x1',px.toFixed(1));cur.setAttribute('x2',px.toFixed(1));}"
        "if(tv==='meiosis'){if(ld)ld.setAttribute('points','76,274 136,224 352,224 352,274 516,274 516,300 568,300');"
        "if(lc)lc.setAttribute('points','76,274 352,274 352,300 462,300 462,274 516,274 516,300 568,300');"
        "if(lp)lp.setAttribute('points','76,296 136,258 462,258 462,296 568,296');}"
        "else{if(ld)ld.setAttribute('points','76,274 136,224 410,224 410,274 568,274');"
        "if(lc)lc.setAttribute('points','76,274 322,274 322,224 410,224 410,274 568,274');"
        "if(lp)lp.setAttribute('points','76,296 136,258 322,258 322,296 568,296');}"
        "var sep=(tv==='meiosis'?(idx===4||idx===7):(idx===4||idx===5));"
        "if(ch1){ch1.setAttribute('x1',sep?'104':'132');ch1.setAttribute('x2',sep?'104':'132');}"
        "if(ch2){ch2.setAttribute('x1',sep?'208':'180');ch2.setAttribute('x2',sep?'208':'180');}"
        "if(o1)o1.textContent='时期: '+arr[0]+' | 染色体='+arr[2]+' | 核DNA='+arr[3]+' | 单体='+arr[4];"
        "if(o2)o2.textContent='每条染色体 DNA 数: '+arr[5]+(arr[5]===1?' (无单体)':' (含姐妹单体)');}"
        "if(tp)tp.addEventListener('click',function(e){var b=e.target.closest('button');if(!b)return;tv=b.getAttribute('data-val')||'meiosis';sync();upd();});"
        "if(sg)sg.addEventListener('input',upd);"
        "if(btn)btn.addEventListener('click',function(){tv="
        + _js_str(div_type)
        + ";if(sg)sg.value='"
        + str(stage)
        + "';sync();upd();});sync();upd();})();"
    )
    return _doc(
        register="instrument",
        title="有丝/减数细胞分裂与三量同步曲线仪",
        subtitle="拖动时期滑块，同步观察 2n=4 染色体行为与核DNA/染色体/每条DNA三折线跃变",
        body_html=body,
        script_js=js,
    )


def _build_bio_dna_pcr_sim(params: dict[str, Any]) -> str:
    mode = _safe_str(params.get("mode"), "pcr")
    if mode not in ("dna_rep", "pcr"):
        mode = "pcr"
    cycles = _safe_int(params.get("cycles", 3), 3, lo=1, hi=5)
    base_m = _safe_int(params.get("base_m", 100), 100, lo=50, hi=300)
    seg_mode = _seg_group(
        "dpcr-mode",
        "切换 DNA 半保留复制与 PCR 扩增模式",
        [("dna_rep", "DNA 半保留复制"), ("pcr", "PCR 扩增与引物")],
        mode,
    )
    body = f"""<section class="ctrl-bar">
  <label>模式: {seg_mode}</label>
  <label for="dpcr-n">轮次 <i>n</i>: <strong id="dpcr-nv">{cycles}</strong>
    <input class="lk-slider" id="dpcr-n" type="range" min="1" max="5" value="{cycles}" aria-label="调节复制或 PCR 循环轮次 n">
  </label>
  <label for="dpcr-m">亲代该碱基数 <i>m</i>: <strong id="dpcr-mv">{base_m}</strong>
    <input class="lk-slider" id="dpcr-m" type="range" min="50" max="300" step="50" value="{base_m}" aria-label="调节亲代DNA中某碱基个数 m">
  </label>
  <button type="button" id="dpcr-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <div class="lk-kpi"><span>总分子数 2ⁿ</span><strong id="dpcr-k-tot">8</strong></div>
  <div class="lk-kpi"><span>PCR 等长片段</span><strong id="dpcr-k-tgt">2 条</strong></div>
  <div class="lk-kpi"><span>累计引物 / dNTP</span><strong id="dpcr-k-cnt">14 / 700</strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="半保留复制离心带与PCR引物延伸计数">
      <title>DNA 半保留复制与 PCR 扩增定量模拟器</title>
      <desc>对比 15N/14N 离心带占比 2/2ⁿ、游离 dNTP (2ⁿ-1)m 与 PCR 等长片段 2ⁿ-2n 及引物 2ⁿ⁺¹-2</desc>
      {_defs_4layer("dpcr")}
      <rect x="0" y="0" width="640" height="400" fill="url(#dpcr-dots)"></rect>
      <g id="dpcr-g-rep">
        <rect x="56" y="64" width="102" height="232" rx="28" fill="url(#dpcr-g-info)" stroke="var(--text)" stroke-width="2.2" filter="url(#dpcr-glow)"></rect>
        <line id="dpcr-b-light" x1="72" y1="128" x2="142" y2="128" stroke="var(--text)" stroke-width="6" stroke-linecap="round"></line>
        <text class="ts" x="172" y="134">轻带 (<tspan dy="-0.35em" font-size="0.72em">14</tspan><tspan dy="0.35em">N/</tspan><tspan dy="-0.35em" font-size="0.72em">14</tspan><tspan dy="0.35em">N)</tspan></text>
        <line id="dpcr-b-mid" x1="72" y1="192" x2="142" y2="192" stroke="var(--accent)" stroke-width="6" stroke-linecap="round"></line>
        <text class="ve-el lk-halo" x="172" y="198">中带 (<tspan dy="-0.35em" font-size="0.72em">15</tspan><tspan dy="0.35em">N/</tspan><tspan dy="-0.35em" font-size="0.72em">14</tspan><tspan dy="0.35em">N)</tspan></text>
        <line id="dpcr-b-heavy" x1="72" y1="256" x2="142" y2="256" stroke="var(--text-2,#4c463f)" stroke-width="6" stroke-linecap="round" opacity="0.2"></line>
        <text class="ts" x="172" y="262">重带 (<tspan dy="-0.35em" font-size="0.72em">15</tspan><tspan dy="0.35em">N/</tspan><tspan dy="-0.35em" font-size="0.72em">15</tspan><tspan dy="0.35em">N: 0)</tspan></text>
        <rect x="306" y="68" width="296" height="222" rx="10" fill="var(--surface,#fff)" stroke="var(--border-bright,#8a8175)" stroke-width="1.6"></rect>
        <text class="th lk-halo" id="dpcr-r1" x="454" y="116" text-anchor="middle">总分子数 2<tspan dy="-0.35em" font-size="0.72em">n</tspan><tspan dy="0.35em"> = 8 (16条单链)</tspan></text>
        <text class="ve-el lk-halo" id="dpcr-r2" x="454" y="166" text-anchor="middle">含<tspan dy="-0.35em" font-size="0.72em">15</tspan><tspan dy="0.35em">N分子占比 = 2/8 = 1/4</tspan></text>
        <text class="ts lk-halo" id="dpcr-r3" x="454" y="214" text-anchor="middle">含<tspan dy="-0.35em" font-size="0.72em">15</tspan><tspan dy="0.35em">N单链占比 = 2/16 = 1/8</tspan></text>
        <text class="ts lk-halo" id="dpcr-r4" x="454" y="258" text-anchor="middle">累计耗游离 dNTP = 700</text>
      </g>
      <g id="dpcr-g-pcr" style="display:none">
        <line x1="62" y1="112" x2="292" y2="112" stroke="var(--text)" stroke-width="3"></line>
        <text class="ts" x="34" y="116">5′</text><text class="ts" x="300" y="116">3′</text>
        <line x1="62" y1="184" x2="292" y2="184" stroke="var(--text)" stroke-width="3"></line>
        <text class="ts" x="34" y="188">3′</text><text class="ts" x="300" y="188">5′</text>
        <path class="ve-e is-hot" d="M78 134 H196" stroke-width="3" marker-end="url(#dpcr-ah-acc)"></path>
        <path class="ve-e" d="M276 164 H158" stroke="var(--info)" stroke-width="3" marker-end="url(#dpcr-ah-info)"></path>
        <text class="ve-el lk-halo" x="176" y="232" text-anchor="middle">引物 5′→3′ 贴模板 3′ 端</text>
        <rect x="332" y="68" width="272" height="222" rx="10" fill="url(#dpcr-g-acc)" stroke="var(--accent)" stroke-width="1.8"></rect>
        <text class="th lk-halo" id="dpcr-p1" x="468" y="116" text-anchor="middle">第 3 轮 PCR (总DNA = 8)</text>
        <text class="ve-el lk-halo" id="dpcr-p2" x="468" y="166" text-anchor="middle">等长目标片段 2<tspan dy="-0.35em" font-size="0.72em">n</tspan><tspan dy="0.35em">-2n = 2 条</tspan></text>
        <text class="ts lk-halo" id="dpcr-p3" x="468" y="214" text-anchor="middle">累计耗引物 2<tspan dy="-0.35em" font-size="0.72em">n+1</tspan><tspan dy="0.35em">-2 = 14 条</tspan></text>
        <text class="ts lk-halo" id="dpcr-p4" x="468" y="258" text-anchor="middle">第n轮单轮耗引物 = 8 条</text>
      </g>
      <text class="th lk-halo" id="dpcr-foot" x="320" y="358" text-anchor="middle">PCR 第3轮首次出现2条等长目的片段!</text>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>聚合酶只能从引物 <strong>3&prime; 端沿 5&prime;&rarr;3&prime; 延伸</strong>；限制酶切位点与保护碱基必须加在引物 5&prime; 端。</figcaption>
  <ol class="ve-cap">
    <li>半保留复制 <i>n</i> 代：母链永远占 2 个分子，故含母链分子占 2/2<sup><i>n</i></sup>、单链占 1/2<sup><i>n</i></sup>，游离 dNTP 扣减亲代为 (2<sup><i>n</i></sup>&minus;1)<i>m</i>。</li>
    <li>长基因组模板 PCR 第 <i>n</i> 轮：总双链 2<sup><i>n</i></sup>，等长目标片段 2<sup><i>n</i></sup>&minus;2<i>n</i>（第 3 轮首现 2 条），累计耗引物 2<sup><i>n</i>+1</sup>&minus;2。</li>
    <li>延伸温度约 72&deg;C（耐热 <i>Taq</i> 酶），退火温度通常 55&ndash;60&deg;C，变性解链温度 90&deg;C 以上。</li>
  </ol>
</figure>
<div class="readout">
  <span class="pill" id="dpcr-out1">第 3 轮: 总DNA=8 | 等长片段=2 | 累计引物=14</span>
  <span class="pill" id="dpcr-out2">半保留复制: 含母链分子 2/8 | 累计游离 dNTP = 700</span>
</div>"""
    js = (
        "(function(){var md=document.getElementById('dpcr-mode'),ns=document.getElementById('dpcr-n'),ms=document.getElementById('dpcr-m'),"
        "nv=document.getElementById('dpcr-nv'),mv=document.getElementById('dpcr-mv'),"
        "gr=document.getElementById('dpcr-g-rep'),gp=document.getElementById('dpcr-g-pcr'),"
        "ktot=document.getElementById('dpcr-k-tot'),ktgt=document.getElementById('dpcr-k-tgt'),kcnt=document.getElementById('dpcr-k-cnt'),"
        "r1=document.getElementById('dpcr-r1'),r2=document.getElementById('dpcr-r2'),r3=document.getElementById('dpcr-r3'),r4=document.getElementById('dpcr-r4'),"
        "p1=document.getElementById('dpcr-p1'),p2=document.getElementById('dpcr-p2'),p3=document.getElementById('dpcr-p3'),p4=document.getElementById('dpcr-p4'),"
        "bl=document.getElementById('dpcr-b-light'),ft=document.getElementById('dpcr-foot'),"
        "o1=document.getElementById('dpcr-out1'),o2=document.getElementById('dpcr-out2'),btn=document.getElementById('dpcr-reset'),v="
        + _js_str(mode)
        + ";"
        "function sync(){if(!md)return;md.querySelectorAll('button').forEach(function(b){b.setAttribute('aria-pressed',b.getAttribute('data-val')===v?'true':'false');});}"
        "function upd(){var n=ns?+ns.value:3,m=ms?+ms.value:100;"
        "if(nv)nv.textContent=String(n);if(mv)mv.textContent=String(m);"
        "if(gr)gr.style.display=v==='dna_rep'?'inline':'none';if(gp)gp.style.display=v==='pcr'?'inline':'none';"
        "var tot=Math.pow(2,n),tgt=Math.max(0,tot-2*n),cump=Math.pow(2,n+1)-2,dntp=(tot-1)*m;"
        "if(ktot)ktot.textContent=String(tot);if(ktgt)ktgt.textContent=tgt+' 条';if(kcnt)kcnt.textContent=cump+' / '+dntp;"
        "if(r1)r1.textContent='总分子数 2ⁿ = '+tot+' ('+(tot*2)+'条单链)';"
        "if(r2)r2.textContent='含¹⁵N分子占比 = 2/'+tot+' (1/'+(tot/2)+')';"
        "if(r3)r3.textContent='含¹⁵N单链占比 = 1/'+tot;"
        "if(r4)r4.textContent='累计耗游离 dNTP = (2ⁿ-1)m = '+dntp;"
        "if(bl)bl.setAttribute('opacity',n===1?'0.15':'1.0');"
        "if(p1)p1.textContent='第 '+n+' 轮 PCR (总DNA = '+tot+')';"
        "if(p2)p2.textContent='等长目标片段 2ⁿ-2n = '+tgt+' 条';"
        "if(p3)p3.textContent='累计耗引物 2ⁿ⁺¹-2 = '+cump+' 条';"
        "if(p4)p4.textContent='第'+n+'轮单轮耗引物 = '+tot+' 条';"
        "if(ft)ft.textContent=v==='pcr'?(n<3?'前2轮尚无等长目标片段 (tgt=0)':(n===3?'第3轮首次出现 2 条等长目的片段!':'第'+n+'轮等长片段='+tgt+'条')):'半保留复制: 2条母链永远在2个分子中';"
        "if(o1)o1.textContent='PCR第'+n+'轮: 总DNA='+tot+' | 等长='+tgt+' | 累计引物='+cump;"
        "if(o2)o2.textContent='半保留: 含母链分子 2/'+tot+' | 累计游离 dNTP='+dntp;}"
        "if(md)md.addEventListener('click',function(e){var b=e.target.closest('button');if(!b)return;v=b.getAttribute('data-val')||'pcr';sync();upd();});"
        "[ns,ms].forEach(function(el){if(el)el.addEventListener('input',upd);});"
        "if(btn)btn.addEventListener('click',function(){v="
        + _js_str(mode)
        + ";if(ns)ns.value='"
        + str(cycles)
        + "';if(ms)ms.value='"
        + str(base_m)
        + "';sync();upd();});sync();upd();})();"
    )
    return _doc(
        register="blueprint",
        title="DNA 半保留复制与 PCR 引物延伸模拟器",
        subtitle="切换离心带与 PCR 扩增，联动计算 2ⁿ、2ⁿ−2n、2ⁿ⁺¹−2 与 (2ⁿ−1)m",
        body_html=body,
        script_js=js,
    )


def _build_bio_homeostasis_loop(params: dict[str, Any]) -> str:
    tab = _safe_str(params.get("tab"), "thyroid")
    if tab not in ("thyroid", "glucose", "water_salt"):
        tab = "thyroid"
    perturb = _safe_str(params.get("perturb"), "normal")
    if perturb not in ("normal", "no_pituitary", "no_iodine", "excess_th", "high_sugar", "dehydrate"):
        perturb = "normal"
    seg_tab = _seg_group(
        "hl-tab",
        "选择稳态调节轴标签页",
        [("thyroid", "甲状腺分级轴"), ("glucose", "血糖与产热"), ("water_salt", "水盐 ADH 轴")],
        tab,
    )
    seg_pt = _seg_group(
        "hl-perturb",
        "选择生理或病理扰动条件",
        [
            ("normal", "正常对照"),
            ("no_pituitary", "切垂体"),
            ("no_iodine", "缺碘"),
            ("excess_th", "过量TH"),
            ("high_sugar", "进食高糖"),
            ("dehydrate", "失水渗透压↑"),
        ],
        perturb,
    )
    body = f"""<section class="ctrl-bar">
  <label>调节轴: {seg_tab}</label>
  <label>生理扰动: {seg_pt}</label>
  <button type="button" id="hl-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <div class="lk-kpi"><span>当前调节轴</span><strong id="hl-k-ax">甲状腺分级轴</strong></div>
  <div class="lk-kpi"><span>负反馈强度</span><strong id="hl-k-fb">正常闭环</strong></div>
  <div class="lk-kpi"><span>核心调节结论</span><strong id="hl-k-rs">稳态平衡</strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="分级促进与负反馈抑制稳态回路">
      <title>下丘脑-垂体-靶腺分级负反馈与血糖水盐稳态图</title>
      <desc>展示分级调节促进箭线、负反馈抑制箭线及病理扰动后各激素指标升降方向</desc>
      {_defs_4layer("hl")}
      <rect x="0" y="0" width="640" height="400" fill="url(#hl-dots)"></rect>
      <g data-s="1">
        <rect x="34" y="64" width="154" height="104" rx="10" fill="url(#hl-g-info)" stroke="var(--text)" stroke-width="2" filter="url(#hl-glow)"></rect>
        <text class="th lk-halo" id="hl-b1" x="111" y="100" text-anchor="middle">下丘脑</text>
        <text class="ts lk-halo" id="hl-b1s" x="111" y="128" text-anchor="middle">TRH: 正常</text>
        <rect id="hl-bar1" x="48" y="144" width="66" height="10" rx="5" fill="var(--info)"></rect>
      </g>
      <line id="hl-arr1" x1="188" y1="116" x2="244" y2="116" stroke="var(--text)" stroke-width="2.4" marker-end="url(#hl-ah-txt)"></line>
      <text class="ts lk-halo" x="216" y="102" text-anchor="middle">+促进</text>
      <g data-s="2">
        <rect x="244" y="64" width="154" height="104" rx="10" fill="url(#hl-g-info)" stroke="var(--text)" stroke-width="2"></rect>
        <text class="th lk-halo" id="hl-b2" x="321" y="100" text-anchor="middle">垂体</text>
        <text class="ts lk-halo" id="hl-b2s" x="321" y="128" text-anchor="middle">TSH: 正常</text>
        <rect id="hl-bar2" x="258" y="144" width="66" height="10" rx="5" fill="var(--info)"></rect>
      </g>
      <line id="hl-arr2" x1="398" y1="116" x2="454" y2="116" stroke="var(--text)" stroke-width="2.4" marker-end="url(#hl-ah-txt)"></line>
      <text class="ts lk-halo" x="426" y="102" text-anchor="middle">+促进</text>
      <g data-s="2">
        <rect x="454" y="64" width="154" height="104" rx="10" fill="url(#hl-g-acc)" stroke="var(--accent)" stroke-width="2.2" filter="url(#hl-glow)"></rect>
        <text class="th lk-halo" id="hl-b3" x="531" y="100" text-anchor="middle">甲状腺</text>
        <text class="ts lk-halo" id="hl-b3s" x="531" y="128" text-anchor="middle">TH: 正常</text>
        <rect id="hl-bar3" x="468" y="144" width="66" height="10" rx="5" fill="var(--accent)"></rect>
      </g>
      <g data-s="3">
        <path id="hl-fb-path" fill="none" stroke="var(--accent)" stroke-dasharray="6 4" stroke-width="2.8" d="M531 168 V264 H111 V172" marker-end="url(#hl-ah-acc)"></path>
        <text class="ve-el lk-halo" id="hl-fb" x="320" y="292" text-anchor="middle">− 负反馈抑制下丘脑与垂体</text>
        <text class="th lk-halo" id="hl-foot" x="320" y="346" text-anchor="middle">正常稳态: 分级放大 + 负反馈调节</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>分级调节实现精细放大调控；负反馈使靶激素维持相对稳定（缺碘致 TH 降→负反馈减弱→TRH/TSH↑）。</figcaption>
  <ol class="ve-cap">
    <li>激素既不供能、不催化也不组成结构，只传递调节信号且一经靶细胞接受作用后即被灭活。</li>
    <li>血糖偏高→胰岛素↑（促氧化分解、合成肝/肌糖原、转非糖）；饥饿低血糖→仅<strong>肝糖原</strong>分解补血糖。</li>
    <li>抗利尿激素（ADH）由<strong>下丘脑合成、垂体释放</strong>，渗透压升高时 ADH↑ 促肾小管集合管重吸收水。</li>
  </ol>
</figure>
<div class="readout">
  <span class="pill" id="hl-out1">指标: TRH 正常 | TSH 正常 | TH 正常</span>
  <span class="pill" id="hl-out2">机理: 下丘脑→垂体→靶腺分级调节与负反馈闭环</span>
</div>"""
    js = (
        "(function(){var tb=document.getElementById('hl-tab'),pt=document.getElementById('hl-perturb'),"
        "b1=document.getElementById('hl-b1'),b1s=document.getElementById('hl-b1s'),"
        "b2=document.getElementById('hl-b2'),b2s=document.getElementById('hl-b2s'),"
        "b3=document.getElementById('hl-b3'),b3s=document.getElementById('hl-b3s'),"
        "bar1=document.getElementById('hl-bar1'),bar2=document.getElementById('hl-bar2'),bar3=document.getElementById('hl-bar3'),"
        "kax=document.getElementById('hl-k-ax'),kfb=document.getElementById('hl-k-fb'),krs=document.getElementById('hl-k-rs'),"
        "fbp=document.getElementById('hl-fb-path'),"
        "fb=document.getElementById('hl-fb'),ft=document.getElementById('hl-foot'),"
        "o1=document.getElementById('hl-out1'),o2=document.getElementById('hl-out2'),btn=document.getElementById('hl-reset'),tv="
        + _js_str(tab)
        + ",pv="
        + _js_str(perturb)
        + ";"
        "function sync(){if(tb)tb.querySelectorAll('button').forEach(function(b){b.setAttribute('aria-pressed',b.getAttribute('data-val')===tv?'true':'false');});"
        "if(pt)pt.querySelectorAll('button').forEach(function(b){b.setAttribute('aria-pressed',b.getAttribute('data-val')===pv?'true':'false');});}"
        "function setBars(w1,w2,w3,fw,fc){if(bar1)bar1.setAttribute('width',String(w1));if(bar2)bar2.setAttribute('width',String(w2));"
        "if(bar3)bar3.setAttribute('width',String(w3));if(fbp){fbp.setAttribute('stroke-width',String(fw));fbp.setAttribute('stroke',fc);}}"
        "function upd(){"
        "if(tv==='thyroid'){if(kax)kax.textContent='甲状腺分级轴';if(b1)b1.textContent='下丘脑';if(b2)b2.textContent='垂体';if(b3)b3.textContent='甲状腺';"
        "var tr='正常',ts='正常',th='正常',f='− 负反馈抑制下丘脑与垂体',msg='正常稳态: 激素动态平衡',w1=66,w2=66,w3=66,fw=2.8,fc='var(--accent)';"
        "if(pv==='no_pituitary'){tr='↑ 升高';ts='↓ 归零';th='↓ 降低';f='TH减少→负反馈弱→TRH↑';msg='切垂体: TSH与TH均降, TRH代偿升';w1=122;w2=8;w3=20;fw=1.5;fc='var(--warn)';}"
        "else if(pv==='no_iodine'){tr='↑ 升高';ts='↑ 升高';th='↓ 降低';f='缺碘TH低→负反馈减弱';msg='缺碘: TRH/TSH↑ 致甲状腺代偿肿大';w1=120;w2=120;w3=22;fw=1.5;fc='var(--warn)';}"
        "else if(pv==='excess_th'){tr='↓ 降低';ts='↓ 降低';th='↑ 升高';f='过量TH强负反馈抑制';msg='注射过量TH: 负反馈抑TRH与TSH↓';w1=24;w2=24;w3=124;fw=4.2;fc='var(--risk)';}"
        "setBars(w1,w2,w3,fw,fc);if(kfb)kfb.textContent=f;if(krs)krs.textContent=msg;"
        "if(b1s)b1s.textContent='TRH: '+tr;if(b2s)b2s.textContent='TSH: '+ts;if(b3s)b3s.textContent='TH: '+th;"
        "if(fb)fb.textContent=f;if(ft)ft.textContent=msg;if(o1)o1.textContent='指标: TRH '+tr+' | TSH '+ts+' | TH '+th;"
        "if(o2)o2.textContent='轴向: '+msg;}"
        "else if(tv==='glucose'){if(kax)kax.textContent='血糖与产热';if(b1)b1.textContent='下丘脑/感受器';if(b2)b2.textContent='胰岛 B/A 细胞';if(b3)b3.textContent='肝/肌/组织细胞';"
        "var hi=(pv==='high_sugar');setBars(hi?122:66,hi?120:66,hi?110:66,hi?3.6:2.8,hi?'var(--ok)':'var(--accent)');"
        "if(kfb)kfb.textContent=hi?'胰岛素强降糖':'稳态收支平衡';if(krs)krs.textContent=hi?'胰岛素↑ 胰高↓':'产热=散热';"
        "if(b1s)b1s.textContent=hi?'血糖: ↑ 升高':'血糖: 0.8-1.2g/L';"
        "if(b2s)b2s.textContent=hi?'胰岛素↑ / 胰高↓':'胰岛素/胰高平衡';if(b3s)b3s.textContent=hi?'促摄取糖原合成':'肝糖原动态收支';"
        "if(fb)fb.textContent='血糖降后负反馈减弱胰岛素分泌';if(ft)ft.textContent=hi?'高糖: 胰岛素促降糖 (肌糖原不直接入血)':'恒温: 寒冷环境产热↑散热也↑ (产=散)';"
        "if(o1)o1.textContent=hi?'指标: 胰岛素↑ | 胰高血糖素↓':'指标: 血糖稳态 (仅肝糖原补血糖)';"
        "if(o2)o2.textContent='寒冷误区纠偏: 严寒时散热量反而增大, 故产热同步增大以维持体温';}"
        "else{if(kax)kax.textContent='水盐 ADH 轴';if(b1)b1.textContent='下丘脑(合成ADH)';if(b2)b2.textContent='垂体(释放ADH)';if(b3)b3.textContent='肾小管与集合管';"
        "var dh=(pv==='dehydrate');setBars(dh?122:66,dh?122:66,dh?116:66,dh?3.6:2.8,dh?'var(--info)':'var(--accent)');"
        "if(kfb)kfb.textContent=dh?'ADH↑ 重吸收水':'渗透压稳态';if(krs)krs.textContent=dh?'尿量↓ 产生渴觉':'水盐平衡';"
        "if(b1s)b1s.textContent=dh?'渗透压↑→合成ADH↑':'渗透压正常';"
        "if(b2s)b2s.textContent=dh?'释放 ADH ↑↑':'释放 ADH 正常';if(b3s)b3s.textContent=dh?'重吸收水↑ · 尿量↓':'水盐平衡';"
        "if(fb)fb.textContent='渗透压回落后负反馈降ADH · 大脑皮层产生渴觉';if(ft)ft.textContent=dh?'失水: ADH↑ + 醛固酮保Na⁺排K⁺':'ADH 由下丘脑合成、垂体后叶释放';"
        "if(o1)o1.textContent=dh?'指标: 细胞外液渗透压↑ → ADH↑ → 尿量↓':'指标: 水盐渗透压稳态';"
        "if(o2)o2.textContent='注意: 渴觉在大脑皮层产生(非下丘脑); 血Na⁺低→肾上腺皮质分泌醛固酮↑';}}"
        "if(tb)tb.addEventListener('click',function(e){var b=e.target.closest('button');if(!b)return;tv=b.getAttribute('data-val')||'thyroid';sync();upd();});"
        "if(pt)pt.addEventListener('click',function(e){var b=e.target.closest('button');if(!b)return;pv=b.getAttribute('data-val')||'normal';sync();upd();});"
        "if(btn)btn.addEventListener('click',function(){tv="
        + _js_str(tab)
        + ";pv="
        + _js_str(perturb)
        + ";sync();upd();});sync();upd();})();"
    )
    return _doc(
        register="paper",
        title="分级负反馈与血糖/水盐稳态闭环模拟器",
        subtitle="切换甲状腺轴、血糖调节与水盐调节，模拟病理扰动下的激素升降方向",
        body_html=body,
        script_js=js,
    )


def _build_bio_plasmid_digest_gel(params: dict[str, Any]) -> str:
    enz = _safe_str(params.get("enzymes"), "EcoRI+BamHI")
    if enz not in ("EcoRI+BamHI", "EcoRI+HindIII", "BamHI+SmaI", "EcoRI_single"):
        enz = "EcoRI+BamHI"
    seg_enz = _seg_group(
        "pg-enz",
        "选择质粒限制酶切割组合",
        [
            ("EcoRI+BamHI", "EcoRI+BamHI"),
            ("EcoRI+HindIII", "EcoRI+HindIII (错)"),
            ("BamHI+SmaI", "BamHI+SmaI (黏+平)"),
            ("EcoRI_single", "EcoRI 单酶切"),
        ],
        enz,
    )
    body = f"""<section class="ctrl-bar">
  <label>酶切方案: {seg_enz}</label>
  <button type="button" id="pg-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <div class="lk-kpi"><span>酶切方案</span><strong id="pg-k-e">{enz}</strong></div>
  <div class="lk-kpi"><span>重组子筛查</span><strong id="pg-k-p">抗Amp · 敏Tet</strong></div>
  <div class="lk-kpi"><span>电泳条带</span><strong id="pg-k-b">3600 + 1200 bp</strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="质粒双酶切抗性筛选与琼脂糖凝胶电泳">
      <title>质粒双酶切重组、双抗影印筛选与电泳条带模拟</title>
      <desc>展示质粒 Ampʳ/Tetʳ 抗性失活影印平板与 4 泳道琼脂糖凝胶电泳按 log10(bp) 迁移规律</desc>
      {_defs_4layer("pg")}
      <rect x="0" y="0" width="640" height="400" fill="url(#pg-dots)"></rect>
      <g data-s="1">
        <circle cx="144" cy="176" r="80" fill="none" stroke="var(--text)" stroke-width="3"></circle>
        <path class="ve-e" d="M70 148 A80 80 0 0 1 144 96" stroke-width="5"></path>
        <text class="ts" x="46" y="84">Amp<tspan dy="-0.35em" font-size="0.72em">r</tspan><tspan dy="0.35em">(留)</tspan></text>
        <path fill="none" stroke="var(--info)" stroke-width="6" d="M144 256 A80 80 0 0 0 224 176"></path>
        <text class="ts" x="184" y="274">Tet<tspan dy="-0.35em" font-size="0.72em">r</tspan><tspan dy="0.35em">(插失活)</tspan></text>
        <text class="th" x="144" y="166" text-anchor="middle">质粒 4000bp</text>
        <text class="ts" x="144" y="294" text-anchor="middle">插入 1200bp</text>
        <text class="ve-el" id="pg-plate-svg" x="144" y="324" text-anchor="middle">菌落: 抗Amp · 敏Tet (重组子!)</text>
      </g>
      <g data-s="2">
        <rect x="278" y="54" width="332" height="252" rx="10" fill="url(#pg-g-info)" stroke="var(--border-bright,#8a8175)" stroke-width="1.8"></rect>
        <text class="ts" x="338" y="80" text-anchor="middle">Marker</text>
        <text class="ts" x="412" y="80" text-anchor="middle">空质粒</text>
        <text class="ts" x="488" y="80" text-anchor="middle">单酶切</text>
        <text class="ts" x="564" y="80" text-anchor="middle">双酶切</text>
        <line x1="316" y1="112" x2="360" y2="112" stroke="var(--text)" stroke-width="4" stroke-linecap="round"></line>
        <line x1="316" y1="158" x2="360" y2="158" stroke="var(--text)" stroke-width="4" stroke-linecap="round"></line>
        <line x1="316" y1="210" x2="360" y2="210" stroke="var(--text)" stroke-width="4" stroke-linecap="round"></line>
        <line x1="316" y1="258" x2="360" y2="258" stroke="var(--text)" stroke-width="4" stroke-linecap="round"></line>
        <text class="ts" x="312" y="116" text-anchor="end">5k</text><text class="ts" x="312" y="214" text-anchor="end">1.2k</text>
        <line x1="392" y1="132" x2="432" y2="132" stroke="var(--text-2,#4c463f)" stroke-width="4" stroke-linecap="round"></line>
        <line x1="468" y1="110" x2="508" y2="110" stroke="var(--text)" stroke-width="4" stroke-linecap="round"></line>
        <line id="pg-band1" x1="542" y1="132" x2="586" y2="132" stroke="var(--accent)" stroke-width="5" stroke-linecap="round" filter="url(#pg-glow)"></line>
        <line id="pg-band2" x1="542" y1="214" x2="586" y2="214" stroke="var(--accent)" stroke-width="5" stroke-linecap="round" filter="url(#pg-glow)"></line>
        <text class="ts" x="452" y="290" text-anchor="middle">迁移距离与 lg(bp) 反比 (短跑得快)</text>
      </g>
      <text class="th" id="pg-foot" x="320" y="362" text-anchor="middle">双酶切防自环反接 · 抗Amp敏Tet</text>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>电泳时<strong>片段越短迁移越快（离加样孔越远）</strong>；目的基因插入破坏 Tet<sup>r</sup> 使其在四环素平板不生长（插入失活）。</figcaption>
  <ol class="ve-cap">
    <li>防质粒自身环化与目的基因反向连接，须选两种产生不同黏性末端的限制酶（忌用单酶或同尾酶）。</li>
    <li>含重组质粒菌落在 Amp 平板上存活，影印到 Tet 平板后死亡不长（抗 A 敏 B）。</li>
    <li>重组质粒经原双酶再次切开，电泳出现载体骨架（3600 bp）与目的基因（1200 bp）两条带。</li>
  </ol>
</figure>
<div class="readout">
  <span class="pill" id="pg-out1">评价: 双黏端定向正向插入 ✓ · 重组子抗Amp敏Tet</span>
  <span class="pill" id="pg-out2">电泳条带: 3600 bp (慢) + 1200 bp (快)</span>
</div>"""
    js = (
        "(function(){var ez=document.getElementById('pg-enz'),ps=document.getElementById('pg-plate-svg'),"
        "b1=document.getElementById('pg-band1'),b2=document.getElementById('pg-band2'),"
        "ke=document.getElementById('pg-k-e'),kp=document.getElementById('pg-k-p'),kb=document.getElementById('pg-k-b'),"
        "ft=document.getElementById('pg-foot'),o1=document.getElementById('pg-out1'),o2=document.getElementById('pg-out2'),"
        "btn=document.getElementById('pg-reset'),ev="
        + _js_str(enz)
        + ";"
        "var map={'EcoRI+BamHI':['菌落: 抗Amp · 敏Tet (重组子!)','132','214','双酶切防自环与反接 · 重组子抗Amp敏Tet','评价: 不同黏性末端定向连接 ✓ · 抗Amp敏Tet','电泳条带: 3600 bp (慢) + 1200 bp (快)'],"
        "'EcoRI+HindIII':['⚠ 启动子被破坏 (不转录)','140','222','⚠ 错误: 破坏启动子无法表达目的基因','评价: 切坏启动子/标记基因 ✗','电泳条带: 3200 bp + 1200 bp'],"
        "'BamHI+SmaI':['菌落: 抗Amp · 敏Tet (连接效率低)','132','214','平端连接效率较低但可防自环与反接','评价: 黏端+平端可防反接 · 抗Amp敏Tet','电泳条带: 3600 bp + 1200 bp'],"
        "'EcoRI_single':['⚠ 易出现空质粒自环与基因反接','110','110','⚠ 单酶切产生相同末端, 易自环与反接!','评价: 单酶切高自环率且50%反接 ✗','电泳条带: 5200 bp (含自环与反接混带)']};"
        "function sync(){if(!ez)return;ez.querySelectorAll('button').forEach(function(b){b.setAttribute('aria-pressed',b.getAttribute('data-val')===ev?'true':'false');});}"
        "function upd(){var d=map[ev]||map['EcoRI+BamHI'];"
        "if(ps)ps.textContent=d[0];if(b1){b1.setAttribute('y1',d[1]);b1.setAttribute('y2',d[1]);}"
        "if(b2){b2.setAttribute('y1',d[2]);b2.setAttribute('y2',d[2]);}"
        "if(ke)ke.textContent=ev;if(kp)kp.textContent=d[0];if(kb)kb.textContent=d[5].replace('电泳条带: ','');"
        "if(ft)ft.textContent=d[3];if(o1)o1.textContent=d[4];if(o2)o2.textContent=d[5];}"
        "if(ez)ez.addEventListener('click',function(e){var b=e.target.closest('button');if(!b)return;ev=b.getAttribute('data-val')||'EcoRI+BamHI';sync();upd();});"
        "if(btn)btn.addEventListener('click',function(){ev="
        + _js_str(enz)
        + ";sync();upd();});sync();upd();})();"
    )
    return _doc(
        register="instrument",
        title="质粒双酶切重组与琼脂糖凝胶电泳模拟器",
        subtitle="比较单双酶切防自环/反接、双抗影印插入失活与电泳条带迁移规律",
        body_html=body,
        script_js=js,
    )
