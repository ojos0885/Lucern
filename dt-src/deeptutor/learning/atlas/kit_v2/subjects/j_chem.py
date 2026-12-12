"""Junior High Chemistry Kit v2 interactive template builders (8 templates)."""

from __future__ import annotations

from collections.abc import Callable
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


def _build_jchem_micro_balance(params: dict[str, Any]) -> str:
    rxn = _safe_str(params.get("reaction_id"), "h2_o2")
    if rxn not in ("h2_o2", "ch4_o2", "kmno4"):
        rxn = "h2_o2"
    c1 = _safe_int(params.get("c1", 2), 2, lo=1, hi=6)
    c2 = _safe_int(params.get("c2", 1), 1, lo=1, hi=6)
    c3 = _safe_int(params.get("c3", 2), 2, lo=1, hi=6)
    seg_rxn = _seg_group(
        "mb-rxn",
        "选择经典化学反应",
        [
            ("h2_o2", "H2+O2→H2O"),
            ("ch4_o2", "CH4+O2→CO2+H2O"),
            ("kmno4", "KMnO4分解"),
        ],
        rxn,
    )
    body = f"""<section class="ctrl-bar">
  {seg_rxn}
  <label for="mb-c1">前系数1: <strong id="mb-v1">{c1}</strong><input id="mb-c1" class="lk-slider" type="range" min="1" max="6" value="{c1}" aria-label="系数1"></label>
  <label for="mb-c2">前系数2: <strong id="mb-v2">{c2}</strong><input id="mb-c2" class="lk-slider" type="range" min="1" max="6" value="{c2}" aria-label="系数2"></label>
  <label for="mb-c3">后系数: <strong id="mb-v3">{c3}</strong><input id="mb-c3" class="lk-slider" type="range" min="1" max="6" value="{c3}" aria-label="生成物系数"></label>
  <button type="button" id="mb-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar">
  <span class="lk-kpi" id="mb-out">H: 4 = 4 | O: 2 = 2 (原子守恒!)</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="微观粒子反应原子守恒配平天平">
      <title>微观粒子反应动态配平器</title>
      <desc>天平双盘展示反应前后双色球棍分子簇，元素守恒时点亮松翠锁定环</desc>
      {_defs_4layer("jmb")}
      <rect width="640" height="400" rx="10" fill="var(--surface)" stroke="var(--border)"/>
      <rect width="640" height="400" rx="10" fill="url(#jmb-dots)"/>
      <circle id="mb-lock-ring" cx="320" cy="285" r="34" fill="none" stroke="var(--ok)" stroke-width="2.4" opacity="0.9"/>
      <polygon points="306,320 334,320 320,285" fill="var(--text)"/>
      <g id="mb-beam">
        <line x1="75" y1="278" x2="565" y2="278" stroke="var(--text)" stroke-width="3.2"/>
        <line x1="165" y1="246" x2="165" y2="278" stroke="var(--border-bright)" stroke-width="2"/>
        <line x1="475" y1="246" x2="475" y2="278" stroke="var(--border-bright)" stroke-width="2"/>
        <rect x="55" y="238" width="220" height="10" rx="4" fill="var(--surface)" stroke="var(--text)" stroke-width="1.8"/>
        <rect x="365" y="238" width="220" height="10" rx="4" fill="var(--surface)" stroke="var(--text)" stroke-width="1.8"/>
        <g id="mb-left-atoms"></g>
        <g id="mb-right-atoms"></g>
      </g>
      <text class="th lk-halo" id="mb-svg-st" x="320" y="366" text-anchor="middle">只调前系数 严禁改动右下角标</text>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>化学反应前后原子种类与数目守恒，分子种类一定改变。</figcaption>
  <ol class="ve-cap">
    <li>先统计反应前各元素原子总个数（系数 &times; 角标）。</li>
    <li>只能调节化学式前面计量系数，绝对禁止修改右下角标。</li>
    <li>检查左右原子相等且各系数互质，再标注条件与符号。</li>
  </ol>
</figure>"""
    js = (
        "(function(){var seg=document.getElementById('mb-rxn'),s1=document.getElementById('mb-c1'),s2=document.getElementById('mb-c2'),s3=document.getElementById('mb-c3'),"
        "v1=document.getElementById('mb-v1'),v2=document.getElementById('mb-v2'),v3=document.getElementById('mb-v3'),"
        "bm=document.getElementById('mb-beam'),lr=document.getElementById('mb-lock-ring'),"
        "la=document.getElementById('mb-left-atoms'),ra=document.getElementById('mb-right-atoms'),"
        "ss=document.getElementById('mb-svg-st'),out=document.getElementById('mb-out'),btn=document.getElementById('mb-reset');"
        "var rk='" + rxn + "',curTilt=0,rafId=0,NS=(document.querySelector('svg')||{}).namespaceURI||'';"
        "function mk(t,at){var e=document.createElementNS(NS,t);for(var k in at)e.setAttribute(k,String(at[k]));return e;}"
        "function drawMol(g,x,y,kind){"
        "if(kind==='h2'){g.appendChild(mk('line',{x1:x-7,y1:y,x2:x+7,y2:y,stroke:'var(--border-bright)','stroke-width':'2'}));"
        "g.appendChild(mk('circle',{cx:x-7,cy:y,r:6,fill:'var(--info)','fill-opacity':'0.25',stroke:'var(--info)','stroke-width':'1.6'}));"
        "g.appendChild(mk('circle',{cx:x+7,cy:y,r:6,fill:'var(--info)','fill-opacity':'0.25',stroke:'var(--info)','stroke-width':'1.6'}));}"
        "else if(kind==='o2'){g.appendChild(mk('line',{x1:x-8,y1:y,x2:x+8,y2:y,stroke:'var(--border-bright)','stroke-width':'2.2'}));"
        "g.appendChild(mk('circle',{cx:x-8,cy:y,r:8,fill:'var(--risk)','fill-opacity':'0.24',stroke:'var(--risk)','stroke-width':'1.6'}));"
        "g.appendChild(mk('circle',{cx:x+8,cy:y,r:8,fill:'var(--risk)','fill-opacity':'0.24',stroke:'var(--risk)','stroke-width':'1.6'}));}"
        "else if(kind==='h2o'){g.appendChild(mk('line',{x1:x,y1:y,x2:x-10,y2:y+8,stroke:'var(--border-bright)','stroke-width':'1.8'}));"
        "g.appendChild(mk('line',{x1:x,y1:y,x2:x+10,y2:y+8,stroke:'var(--border-bright)','stroke-width':'1.8'}));"
        "g.appendChild(mk('circle',{cx:x,cy:y,r:8,fill:'var(--risk)','fill-opacity':'0.26',stroke:'var(--risk)','stroke-width':'1.6'}));"
        "g.appendChild(mk('circle',{cx:x-10,cy:y+8,r:5.5,fill:'var(--info)','fill-opacity':'0.25',stroke:'var(--info)','stroke-width':'1.5'}));"
        "g.appendChild(mk('circle',{cx:x+10,cy:y+8,r:5.5,fill:'var(--info)','fill-opacity':'0.25',stroke:'var(--info)','stroke-width':'1.5'}));}"
        "else{g.appendChild(mk('circle',{cx:x,cy:y,r:9,fill:'var(--accent)','fill-opacity':'0.25',stroke:'var(--accent)','stroke-width':'1.8'}));"
        "g.appendChild(mk('circle',{cx:x-11,cy:y+7,r:5,fill:'var(--info)','fill-opacity':'0.25',stroke:'var(--info)','stroke-width':'1.5'}));"
        "g.appendChild(mk('circle',{cx:x+11,cy:y+7,r:5,fill:'var(--info)','fill-opacity':'0.25',stroke:'var(--info)','stroke-width':'1.5'}));}}"
        "function drawTilt(tlt){if(bm)bm.setAttribute('transform','rotate('+tlt.toFixed(2)+' 320 285)');}"
        "function updateScene(){var a=s1?+s1.value:2,b=s2?+s2.value:1,c=s3?+s3.value:2;"
        "if(v1)v1.textContent=String(a);if(v2)v2.textContent=String(b);if(v3)v3.textContent=String(c);"
        "var lTot=0,rTot=0,ok=false,msg='';"
        "if(rk==='h2_o2'){var hL=2*a,oL=2*b,hR=2*c,oR=c;lTot=hL+oL;rTot=hR+oR;ok=(hL===hR&&oL===oR);msg='H: '+hL+' vs '+hR+' | O: '+oL+' vs '+oR;}"
        "else if(rk==='ch4_o2'){var cL=a,hL2=4*a,oL2=2*b,cR=a,hR2=2*c,oR2=2*a+c;lTot=cL+hL2+oL2;rTot=cR+hR2+oR2;ok=(hL2===hR2&&oL2===oR2);msg='C:'+cL+'='+cR+' H:'+hL2+'v'+hR2+' O:'+oL2+'v'+oR2;}"
        "else{var kL=a,oL3=4*a,kR=2*b,oR3=4*b+2*b+2*c;lTot=kL+oL3;rTot=kR+oR3;ok=(kL===kR&&oL3===oR3);msg='K/Mn:'+kL+'v'+kR+' O:'+oL3+'v'+oR3;}"
        "if(la){while(la.firstChild)la.removeChild(la.firstChild);"
        "for(var i=0;i<Math.min(6,a);i++)drawMol(la,90+(i%3)*46,208-Math.floor(i/3)*38,rk==='h2_o2'?'h2':'ch4');"
        "for(var j=0;j<Math.min(6,b);j++)drawMol(la,90+(j%3)*46,128-Math.floor(j/3)*36,'o2');}"
        "if(ra){while(ra.firstChild)ra.removeChild(ra.firstChild);"
        "for(var p=0;p<Math.min(8,c);p++)drawMol(ra,405+(p%4)*44,208-Math.floor(p/4)*42,'h2o');}"
        "if(lr)lr.setAttribute('opacity',ok?'0.95':'0');"
        "if(ss){ss.textContent=ok?'原子守恒 天平水平!':'左右原子不等 天平倾斜';ss.setAttribute('fill',ok?'var(--ok)':'var(--warn)');}"
        "if(out)out.textContent=msg+(ok?' (已配平!)':' (未配平)');"
        "return ok?0:(lTot>rTot?-6.5:6.5);}"
        "function animTo(targetTilt){if(rafId){cancelAnimationFrame(rafId);rafId=0;}"
        "if(typeof requestAnimationFrame!=='function'||typeof window.__lkLerp!=='function'){curTilt=targetTilt;drawTilt(curTilt);return;}"
        "function step(){curTilt=window.__lkLerp(curTilt,targetTilt,0.22);if(Math.abs(targetTilt-curTilt)<0.01){curTilt=targetTilt;drawTilt(curTilt);rafId=0;return;}drawTilt(curTilt);rafId=requestAnimationFrame(step);}step();}"
        "function upd(){animTo(updateScene());}"
        "if(seg){var btns=seg.querySelectorAll('button');for(var i=0;i<btns.length;i++){(function(bt){bt.addEventListener('click',function(){rk=bt.getAttribute('data-val')||bt.value;for(var j=0;j<btns.length;j++){btns[j].setAttribute('aria-pressed',btns[j]===bt?'true':'false');}upd();});})(btns[i]);}}"
        "[s1,s2,s3].forEach(function(el){if(el){el.addEventListener('input',upd);el.addEventListener('change',upd);}});"
        "if(btn)btn.addEventListener('click',function(){rk='" + rxn + "';if(s1)s1.value='" + str(c1) + "';if(s2)s2.value='" + str(c2) + "';if(s3)s3.value='" + str(c3) + "';"
        "if(seg){var btns=seg.querySelectorAll('button');for(var j=0;j<btns.length;j++){btns[j].setAttribute('aria-pressed',btns[j].getAttribute('data-val')===rk?'true':'false');}}upd();});"
        "curTilt=updateScene();drawTilt(curTilt);})();"
    )
    return _doc(
        register="paper",
        title="微观粒子反应动态配平器",
        subtitle="锁定分子角标，以双臂原子计数验证质量守恒微观本质",
        body_html=body,
        script_js=js,
    )


def _build_jchem_solubility_curve(params: dict[str, Any]) -> str:
    solute = _safe_str(params.get("solute"), "KNO3")
    if solute not in ("KNO3", "NaCl", "Ca(OH)2"):
        solute = "KNO3"
    temp_c = _safe_int(params.get("temp_c", 40), 40, lo=0, hi=80)
    solute_g = _safe_int(round(_safe_float(params.get("solute_g", 50), 50.0, lo=5.0, hi=120.0)), 50, lo=5, hi=120)
    seg_sol = _seg_group("sc-sol", "切换溶质曲线", [("KNO3", "KNO3 (陡升)"), ("NaCl", "NaCl (平缓)"), ("Ca(OH)2", "Ca(OH)2 (升温降)")], solute)
    body = f"""<section class="ctrl-bar">
  <label>溶质: {seg_sol}</label>
  <label for="sc-t">温度: <strong id="sc-tv">{temp_c}℃</strong>
    <input class="lk-slider" id="sc-t" type="range" min="0" max="80" value="{temp_c}" aria-label="调整温度">
  </label>
  <label for="sc-m">加溶质(100g水): <strong id="sc-mv">{solute_g} g</strong>
    <input class="lk-slider" id="sc-m" type="range" min="5" max="120" value="{solute_g}" aria-label="调整溶质质量">
  </label>
  <button type="button" id="sc-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <div class="lk-kpi"><span>溶解度 S</span><strong id="sc-k-s">65.0 g</strong></div>
  <div class="lk-kpi"><span>杯底析晶</span><strong id="sc-k-c">0.0 g</strong></div>
  <div class="lk-kpi"><span>质量分数 w</span><strong id="sc-k-w">33.3%</strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="溶解度曲线与烧杯析晶同步模拟">
      <title>溶解度曲线交互析晶模拟器</title>
      <desc>对比陡升KNO3、平缓NaCl与反常Ca(OH)2溶解度随温度变化及质量分数分母</desc>
      {_defs_4layer("sc")}
      <rect x="0" y="0" width="640" height="400" fill="url(#sc-dots)"></rect>
      <line x1="68" y1="306" x2="394" y2="306" stroke="var(--text)" stroke-width="2" marker-end="url(#sc-ah-txt)"></line>
      <line x1="68" y1="306" x2="68" y2="52" stroke="var(--text)" stroke-width="2" marker-end="url(#sc-ah-txt)"></line>
      <g data-s="1">
        <path id="sc-c-kno3" fill="none" stroke="var(--accent)" stroke-width="3" d="M68 278 L368 72"></path>
        <path id="sc-c-nacl" fill="none" stroke="var(--info)" stroke-width="2.4" d="M68 232 L368 224"></path>
        <path id="sc-c-ca" fill="none" stroke="var(--border-bright)" stroke-dasharray="5 4" stroke-width="2.2" d="M68 182 L368 282"></path>
        <line id="sc-vx" x1="218" y1="306" x2="218" y2="176" stroke="var(--border-bright)" stroke-dasharray="4 3"></line>
        <line id="sc-hy" x1="68" y1="196" x2="218" y2="196" stroke="var(--border-bright)" stroke-dasharray="4 3"></line>
        <circle id="sc-sat-pt" cx="218" cy="176" r="6" fill="var(--info)" filter="url(#sc-glow)"></circle>
        <circle id="sc-pt" cx="218" cy="196" r="7.5" fill="var(--accent)" stroke="var(--surface)" stroke-width="2" filter="url(#sc-glow)"></circle>
        <text class="ve-el" x="376" y="76">KNO<tspan dy="0.28em" font-size="0.72em">3</tspan></text>
        <text class="ts" x="376" y="228">NaCl</text>
      </g>
      <g data-s="2">
        <polyline points="452,102 452,298 588,298 588,102" fill="none" stroke="var(--text)" stroke-width="2.4"></polyline>
        <rect id="sc-liq" x="456" y="164" width="128" height="130" rx="6" fill="url(#sc-g-info)"></rect>
        <rect id="sc-cryst" x="466" y="276" width="108" height="18" rx="4" fill="var(--accent)" fill-opacity="0"></rect>
        <line x1="452" y1="164" x2="588" y2="164" stroke="var(--accent)" stroke-width="2.4"></line>
        <text class="ts" id="sc-beak-t" x="520" y="246" text-anchor="middle">杯底析晶</text>
      </g>
      <g data-s="3">
        <text class="th" x="320" y="362" text-anchor="middle">饱和 w = S/(100+S) 非 S/100</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>饱和溶液质量分数分母必须为 100+<i>S</i>；Ca(OH)<sub>2</sub> 降温溶解度增大不析晶。</figcaption>
  <ol class="ve-cap">
    <li>溶解度 <i>S</i> 指 100 g 溶剂水中最多溶解的溶质克数。</li>
    <li>饱和质量分数公式为 <i>w</i> = <i>S</i> / (100 + <i>S</i>)，严禁除以 100。</li>
    <li>KNO<sub>3</sub> 用降温结晶，NaCl 用蒸发结晶；Ca(OH)<sub>2</sub> 升温才变浑浊。</li>
  </ol>
</figure>
<div class="readout"><span class="pill" id="sc-out">S = 64 g | 状态: 不饱和 | w = 33.3%</span></div>"""
    js = (
        "(function(){var sl=document.getElementById('sc-sol'),t=document.getElementById('sc-t'),m=document.getElementById('sc-m'),"
        "tv=document.getElementById('sc-tv'),mv=document.getElementById('sc-mv'),out=document.getElementById('sc-out'),"
        "ks=document.getElementById('sc-k-s'),kc=document.getElementById('sc-k-c'),kw=document.getElementById('sc-k-w'),"
        "ck=document.getElementById('sc-c-kno3'),cn=document.getElementById('sc-c-nacl'),cc=document.getElementById('sc-c-ca'),"
        "vx=document.getElementById('sc-vx'),hy=document.getElementById('sc-hy'),pt=document.getElementById('sc-pt'),spt=document.getElementById('sc-sat-pt'),"
        "cryst=document.getElementById('sc-cryst'),bt=document.getElementById('sc-beak-t'),btn=document.getElementById('sc-reset'),kind="
        + _js_str(solute)
        + ";"
        "function sync(){if(!sl)return;sl.querySelectorAll('button').forEach(function(b){b.setAttribute('aria-pressed',b.getAttribute('data-val')===kind?'true':'false');});}"
        "function upd(){var tc=t?+t.value:40,mg=m?+m.value:50;"
        "if(tv)tv.textContent=tc+'℃';if(mv)mv.textContent=mg+' g';"
        "var s=kind==='KNO3'?(13+tc*1.3):(kind==='NaCl'?(35+tc*0.05):(0.18-tc*0.001));"
        "var diss=Math.min(mg,s),crystM=Math.max(0,mg-s),w=100*diss/(100+diss);"
        "if(ks)ks.textContent=s.toFixed(1)+' g';if(kc)kc.textContent=crystM.toFixed(1)+' g';if(kw)kw.textContent=w.toFixed(1)+'%';"
        "if(ck){ck.setAttribute('stroke',kind==='KNO3'?'var(--accent)':'var(--border-bright)');ck.setAttribute('stroke-width',kind==='KNO3'?'3.5':'1.8');}"
        "if(cn){cn.setAttribute('stroke',kind==='NaCl'?'var(--accent)':'var(--border-bright)');cn.setAttribute('stroke-width',kind==='NaCl'?'3.5':'1.8');}"
        "if(cc){cc.setAttribute('stroke',kind==='Ca(OH)2'?'var(--accent)':'var(--border-bright)');cc.setAttribute('stroke-width',kind==='Ca(OH)2'?'3.5':'1.8');}"
        "var px=68+(tc/80)*300,pyM=Math.max(60,Math.min(302,306-mg*1.95)),pyS=Math.max(60,Math.min(302,306-(kind==='Ca(OH)2'?(120-(tc/80)*65)*0.7:s*1.95)));"
        "if(pt){pt.setAttribute('cx',px.toFixed(1));pt.setAttribute('cy',pyM.toFixed(1));}"
        "if(spt){spt.setAttribute('cx',px.toFixed(1));spt.setAttribute('cy',pyS.toFixed(1));}"
        "if(vx){vx.setAttribute('x1',px.toFixed(1));vx.setAttribute('x2',px.toFixed(1));vx.setAttribute('y2',Math.min(pyM,pyS).toFixed(1));}"
        "if(hy){hy.setAttribute('y1',pyM.toFixed(1));hy.setAttribute('y2',pyM.toFixed(1));hy.setAttribute('x2',px.toFixed(1));}"
        "var ch=Math.min(54,crystM*0.72);"
        "if(cryst){cryst.setAttribute('y',(294-ch).toFixed(1));cryst.setAttribute('height',ch.toFixed(1));cryst.setAttribute('fill-opacity',crystM>0?'0.78':'0');}"
        "if(bt)bt.textContent=crystM>0?('析晶 '+crystM.toFixed(1)+'g'):'完全溶解(不饱和)';"
        "if(out)out.textContent='S='+s.toFixed(1)+'g | 析晶='+crystM.toFixed(1)+'g | w='+w.toFixed(1)+'%';}"
        "if(sl)sl.addEventListener('click',function(e){var b=e.target.closest('button');if(!b)return;kind=b.getAttribute('data-val')||'KNO3';sync();upd();});"
        "[t,m].forEach(function(el){if(el)el.addEventListener('input',upd);});"
        "if(btn)btn.addEventListener('click',function(){kind="
        + _js_str(solute)
        + ";if(t)t.value="
        + _js_str(str(temp_c))
        + ";if(m)m.value="
        + _js_str(str(solute_g))
        + ";sync();upd();});sync();upd();})();"
    )
    return _doc(
        register="instrument",
        title="溶解度曲线与交互析晶模拟器",
        subtitle="同屏对比陡升、平缓与反常溶解度曲线及饱和质量分数计算",
        body_html=body,
        script_js=js,
    )


def _build_jchem_gas_apparatus(params: dict[str, Any]) -> str:
    gas = _safe_str(params.get("target_gas"), "CO2")
    if gas not in ("O2", "CO2", "H2", "NH3"):
        gas = "CO2"
    ub_mode = _safe_str(params.get("ub_in"), "long_in")
    if ub_mode not in ("long_in", "short_in", "water_short_in"):
        ub_mode = "long_in"
    gas_display = {"O2": "O₂", "CO2": "CO₂", "H2": "H₂", "NH3": "NH₃"}[gas]
    seg_gas = _seg_group(
        "ga-gas",
        "选择目标气体",
        [("O2", "O₂ 微溶"), ("CO2", "CO₂ 能溶"), ("H2", "H₂ 难溶"), ("NH3", "NH₃ 极易溶")],
        gas,
    )
    seg_ub = _seg_group(
        "ga-ub",
        "选择万能瓶导气管",
        [("long_in", "长进短出"), ("short_in", "短进长出"), ("water_short_in", "排水短进")],
        ub_mode,
    )
    body = f"""<section class="ctrl-bar">
  <label>目标气体: {seg_gas}</label>
  <label>万能瓶进气: {seg_ub}</label>
  <button type="button" id="ga-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <div class="lk-kpi"><span>目标气体</span><strong id="ga-k-g">{gas_display}</strong></div>
  <div class="lk-kpi"><span>相对密度(对比空气29)</span><strong id="ga-k-d">Mr = 44 (偏重/能溶)</strong></div>
  <div class="lk-kpi"><span>气密与收集判定</span><strong id="ga-k-s">匹配合法</strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="气体发生净化收集与万能瓶拼装">
      <title>常见气体制取与万能瓶拼装自检台</title>
      <desc>展示长颈漏斗液封、固固加热试管口略下倾、洗气瓶长进短出及万能瓶长短管决策</desc>
      {_defs_4layer("ga")}
      <rect x="0" y="0" width="640" height="400" fill="url(#ga-dots)"></rect>
      <g id="ga-status-badge">
        <rect id="ga-badge-bg" x="506" y="16" width="114" height="26" rx="13" fill="var(--surface)" stroke="var(--ok)" stroke-width="1.6"></rect>
        <circle id="ga-ok-dot" cx="523" cy="29" r="5" fill="var(--ok)"></circle>
        <text id="ga-badge-txt" class="ts" x="535" y="33" font-weight="600">管路合法</text>
      </g>
      <g id="ga-gen-rt" data-s="1">
        <path d="M98 118 L98 142 L56 268 Q52 280 65 280 L171 280 Q184 280 180 268 L138 142 L138 118 Z" fill="var(--surface)" stroke="var(--text)" stroke-width="2.2" stroke-linejoin="round" filter="url(#ga-glow)"></path>
        <path d="M72 220 L164 220 L177 268 Q180 277 169 277 L67 277 Q56 277 59 268 Z" fill="url(#ga-g-info)" opacity="0.88"></path>
        <line x1="72" y1="220" x2="164" y2="220" stroke="var(--info)" stroke-width="1.5" stroke-dasharray="4 3"></line>
        <circle cx="92" cy="268" r="4" fill="var(--text-dim)" opacity="0.7"></circle>
        <circle cx="112" cy="270" r="4.5" fill="var(--text-dim)" opacity="0.7"></circle>
        <circle cx="136" cy="267" r="4" fill="var(--text-dim)" opacity="0.7"></circle>
        <circle cx="128" cy="242" r="2.2" fill="var(--surface)" stroke="var(--info)" stroke-width="1.2"></circle>
        <circle cx="135" cy="229" r="2.6" fill="var(--surface)" stroke="var(--info)" stroke-width="1.2"></circle>
        <rect x="96" y="109" width="44" height="14" rx="3" fill="var(--text-dim)" opacity="0.55" stroke="var(--text)" stroke-width="1.4"></rect>
        <path d="M98 58 L120 58 L112 76 L106 76 Z" fill="var(--surface)" stroke="var(--accent)" stroke-width="2"></path>
        <line x1="109" y1="76" x2="109" y2="256" stroke="var(--accent)" stroke-width="2.6"></line>
        <text class="ts" x="64" y="213" font-size="11" fill="var(--info)">液封</text>
        <path d="M128 140 L128 96 L292 96 L292 110" fill="none" stroke="var(--accent)" stroke-width="2.4" stroke-linejoin="round"></path>
        <text class="ts" x="118" y="314" text-anchor="middle">固液常温发生（长颈漏斗液封）</text>
      </g>
      <g id="ga-gen-heat" data-s="1" style="display:none">
        <line x1="40" y1="284" x2="122" y2="284" stroke="var(--text)" stroke-width="3" stroke-linecap="round"></line>
        <line x1="56" y1="86" x2="56" y2="284" stroke="var(--text)" stroke-width="2.8" stroke-linecap="round"></line>
        <line x1="56" y1="146" x2="96" y2="146" stroke="var(--text)" stroke-width="2.4"></line>
        <rect x="92" y="137" width="10" height="19" rx="2" fill="var(--text-dim)" opacity="0.7" stroke="var(--text)" stroke-width="1.4"></rect>
        <g transform="rotate(9 124 150)">
          <path d="M62 136 L176 136 L176 164 L62 164 A14 14 0 0 1 62 136 Z" fill="var(--surface)" stroke="var(--text)" stroke-width="2.2" filter="url(#ga-glow)"></path>
          <path d="M56 150 Q62 161 98 161 L96 151 Q76 149 56 150 Z" fill="var(--text-dim)" opacity="0.65"></path>
          <rect x="172" y="138" width="12" height="24" rx="2.5" fill="var(--text-dim)" opacity="0.65" stroke="var(--text)" stroke-width="1.4"></rect>
        </g>
        <path d="M180 158 L206 162 L206 96 L292 96 L292 110" fill="none" stroke="var(--accent)" stroke-width="2.4" stroke-linejoin="round"></path>
        <path d="M72 278 L112 278 L106 238 L78 238 Z" fill="var(--surface)" stroke="var(--text)" stroke-width="2" stroke-linejoin="round"></path>
        <path d="M76 276 L108 276 L105 256 L79 256 Z" fill="url(#ga-g-info)" opacity="0.75"></path>
        <rect x="86" y="229" width="12" height="9" rx="2" fill="var(--surface)" stroke="var(--text)" stroke-width="1.6"></rect>
        <line x1="92" y1="229" x2="92" y2="217" stroke="var(--text)" stroke-width="2"></line>
        <path d="M92 184 Q103 204 92 218 Q81 204 92 184 Z" fill="var(--warn)" opacity="0.88"></path>
        <path d="M92 197 Q97 207 92 216 Q87 207 92 197 Z" fill="#fff6d6"></path>
        <text class="ts" x="118" y="314" text-anchor="middle">固固加热发生（管口略下倾）</text>
      </g>
      <g data-s="2">
        <path d="M280 116 L280 132 L264 140 L264 270 Q264 280 274 280 L342 280 Q352 280 352 270 L352 140 L336 132 L336 116 Z" fill="var(--surface)" stroke="var(--text)" stroke-width="2.2" stroke-linejoin="round"></path>
        <rect x="267" y="198" width="82" height="79" rx="5" fill="url(#ga-g-info)" opacity="0.85"></rect>
        <line x1="267" y1="198" x2="349" y2="198" stroke="var(--info)" stroke-width="1.4" stroke-dasharray="4 3"></line>
        <rect x="278" y="109" width="60" height="13" rx="3" fill="var(--text-dim)" opacity="0.55" stroke="var(--text)" stroke-width="1.4"></rect>
        <line x1="292" y1="96" x2="292" y2="254" stroke="var(--accent)" stroke-width="2.6"></line>
        <circle cx="292" cy="240" r="2.4" fill="var(--surface)" stroke="var(--info)" stroke-width="1.2"></circle>
        <circle cx="298" cy="222" r="2.8" fill="var(--surface)" stroke="var(--info)" stroke-width="1.2"></circle>
        <line x1="324" y1="96" x2="324" y2="148" stroke="var(--text)" stroke-width="2.4"></line>
        <path id="ga-flow-mid" d="M214 96 L268 96" fill="none" stroke="var(--accent)" stroke-width="2.4" marker-end="url(#ga-ah-acc)"></path>
        <text class="ts" x="308" y="314" text-anchor="middle">洗气净化（长进短出）</text>
      </g>
      <g data-s="3">
        <path id="ga-flow" d="M324 96 L324 80 L470 80 L470 112" fill="none" stroke="var(--ok)" stroke-width="2.8" stroke-linejoin="round" stroke-dasharray="6 3"></path>
        <path d="M452 116 L452 132 L434 140 L434 270 Q434 280 444 280 L548 280 Q558 280 558 270 L558 140 L540 132 L540 116 Z" fill="var(--surface)" stroke="var(--text)" stroke-width="2.3" stroke-linejoin="round" filter="url(#ga-glow)"></path>
        <rect id="ga-water" x="437" y="146" width="118" height="131" rx="6" fill="url(#ga-g-info)" opacity="0.88" style="display:none"></rect>
        <rect x="450" y="109" width="92" height="13" rx="3" fill="var(--text-dim)" opacity="0.55" stroke="var(--text)" stroke-width="1.4"></rect>
        <line id="ga-t-long" x1="470" y1="80" x2="470" y2="256" stroke="var(--ok)" stroke-width="3"></line>
        <line id="ga-t-short" x1="522" y1="80" x2="522" y2="148" stroke="var(--text)" stroke-width="3"></line>
        <text class="ts" x="458" y="103" text-anchor="end" font-size="11">a 长管</text>
        <text class="ts" x="534" y="103" text-anchor="start" font-size="11">b 短管</text>
        <g id="ga-beaker" style="display:none">
          <path d="M470 80 L470 64 L592 64 L592 226" fill="none" stroke="var(--info)" stroke-width="2.4" stroke-linejoin="round"></path>
          <path d="M572 222 L576 278 L612 278 L616 222" fill="var(--surface)" stroke="var(--text)" stroke-width="1.8" stroke-linejoin="round"></path>
          <rect x="577" y="252" width="34" height="24" rx="2" fill="url(#ga-g-info)" opacity="0.85"></rect>
          <text class="ts" x="594" y="297" text-anchor="middle" font-size="11">接水</text>
        </g>
        <text class="ts" id="ga-exhaust-lbl" x="522" y="68" text-anchor="middle" font-size="11" fill="var(--text-dim)">排空气 ↑</text>
        <text class="ts" x="496" y="314" text-anchor="middle">万能瓶收集装置</text>
        <text class="th" id="ga-svg-lbl" x="320" y="362" text-anchor="middle">CO₂ · 长进短出 匹配合法</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>多瓶串联净化须「先洗气除杂、后干燥」；排水集气必用短进长出；无水 CaCl<sub>2</sub> 严禁干燥 NH<sub>3</sub>。</figcaption>
  <ol class="ve-cap">
    <li>长颈漏斗下端必液封；固固加热试管口略向下倾斜防止冷凝水倒流炸裂试管。</li>
    <li>洗气与干燥瓶一律「长进短出」，且串联时先除杂再干燥，避免再次带入水蒸气。</li>
    <li>排水收集 O<sub>2</sub> 结束应先撤导管再熄酒精灯防倒吸。</li>
  </ol>
</figure>
<div class="readout"><span class="pill" id="ga-out">自检通过: CO₂ 密度大于空气，长进短出合法！</span></div>"""
    js = (
        "(function(){var g=document.getElementById('ga-gas'),u=document.getElementById('ga-ub'),"
        "grt=document.getElementById('ga-gen-rt'),gh=document.getElementById('ga-gen-heat'),"
        "wat=document.getElementById('ga-water'),tl=document.getElementById('ga-t-long'),ts=document.getElementById('ga-t-short'),"
        "dot=document.getElementById('ga-ok-dot'),bg=document.getElementById('ga-badge-bg'),bt=document.getElementById('ga-badge-txt'),"
        "fl=document.getElementById('ga-flow'),bk=document.getElementById('ga-beaker'),ex=document.getElementById('ga-exhaust-lbl'),"
        "slb=document.getElementById('ga-svg-lbl'),out=document.getElementById('ga-out'),"
        "kg=document.getElementById('ga-k-g'),kd=document.getElementById('ga-k-d'),ks=document.getElementById('ga-k-s'),"
        "btn=document.getElementById('ga-reset'),gv="
        + _js_str(gas)
        + ",uv="
        + _js_str(ub_mode)
        + ";"
        "var gasMap={O2:'O₂',CO2:'CO₂',H2:'H₂',NH3:'NH₃'};"
        "var modeMap={long_in:'长进短出',short_in:'短进长出',water_short_in:'排水短进'};"
        "var mrMap={O2:'Mr = 32 (略重/微溶)',CO2:'Mr = 44 (偏重/能溶)',H2:'Mr = 2 (极轻/难溶)',NH3:'Mr = 17 (偏轻/极易溶)'};"
        "var reasonMap={"
        "'O2:short_in':'O₂ 密度大于空气，短进长出会直接逸散，请改用长进短出或排水短进',"
        "'CO2:short_in':'CO₂ 密度大于空气，短进长出无法收集，请改用长进短出',"
        "'CO2:water_short_in':'CO₂ 能溶于水并与水反应，不可用排水短进，请改用长进短出',"
        "'H2:long_in':'H₂ 密度远小于空气，长进短出无法排尽空气，请改用短进长出或排水短进',"
        "'NH3:long_in':'NH₃ 密度小于空气，应采用短进长出（向下排空气法）',"
        "'NH3:water_short_in':'NH₃ 极易溶于水，排水法会剧烈倒吸，只能使用短进长出'"
        "};"
        "function sync(){if(g)g.querySelectorAll('button').forEach(function(b){b.setAttribute('aria-pressed',b.getAttribute('data-val')===gv?'true':'false');});"
        "if(u)u.querySelectorAll('button').forEach(function(b){b.setAttribute('aria-pressed',b.getAttribute('data-val')===uv?'true':'false');});}"
        "function upd(){var isHeat=(gv==='O2'||gv==='NH3');"
        "var gn=gasMap[gv]||gv,mn=modeMap[uv]||uv;"
        "if(grt)grt.style.display=isHeat?'none':'inline';if(gh)gh.style.display=isHeat?'inline':'none';"
        "if(wat)wat.style.display=(uv==='water_short_in')?'inline':'none';"
        "if(bk)bk.style.display=(uv==='water_short_in')?'inline':'none';"
        "var ok=(gv==='CO2'&&uv==='long_in')||(gv==='H2'&&(uv==='short_in'||uv==='water_short_in'))||"
        "(gv==='O2'&&(uv==='long_in'||uv==='water_short_in'))||(gv==='NH3'&&uv==='short_in');"
        "var col=ok?'var(--ok)':'var(--risk)';"
        "if(fl){fl.setAttribute('d',uv==='long_in'?'M324 96 L324 80 L470 80 L470 112':'M324 96 L324 76 L522 76 L522 112');fl.setAttribute('stroke',col);}"
        "if(tl)tl.setAttribute('stroke',uv==='long_in'?col:(uv==='water_short_in'?'var(--info)':'var(--text)'));"
        "if(ts)ts.setAttribute('stroke',uv!=='long_in'?col:'var(--text)');"
        "if(ex){if(uv==='water_short_in'){ex.style.display='none';}else{ex.style.display='inline';ex.setAttribute('x',uv==='long_in'?'522':'470');ex.textContent='排空气 ↑';}}"
        "if(dot)dot.setAttribute('fill',col);if(bg)bg.setAttribute('stroke',col);if(bt){bt.textContent=ok?'管路合法':'管路冲突';bt.setAttribute('fill',col);}"
        "if(slb)slb.textContent=ok?(gn+' · '+mn+' 收集管路匹配合法'):(gn+' 与「'+mn+'」收集冲突！');"
        "if(kg)kg.textContent=gn;if(kd)kd.textContent=mrMap[gv]||'';if(ks)ks.textContent=ok?'匹配合法':'管路/溶解冲突';"
        "var why=reasonMap[gv+':'+uv]||'存在密度倒置或溶解倒吸隐患';"
        "if(out)out.textContent=ok?('自检通过: '+gn+' 采用「'+mn+'」管路与性质匹配！'):('警告: '+why+'！');}"
        "if(g)g.addEventListener('click',function(e){var b=e.target.closest('button');if(!b)return;gv=b.getAttribute('data-val')||'CO2';sync();upd();});"
        "if(u)u.addEventListener('click',function(e){var b=e.target.closest('button');if(!b)return;uv=b.getAttribute('data-val')||'long_in';sync();upd();});"
        "if(btn)btn.addEventListener('click',function(){gv="
        + _js_str(gas)
        + ";uv="
        + _js_str(ub_mode)
        + ";sync();upd();});sync();upd();})();"
    )
    return _doc(
        register="blueprint",
        title="气体制取装置拼装与气密性自检器",
        subtitle="覆盖发生液封、洗气长进短出与万能瓶长短管决策",
        body_html=body,
        script_js=js,
    )


def _build_jchem_acid_base_salt_wheel(params: dict[str, Any]) -> str:
    pair = _safe_str(params.get("pair"), "CuSO4+NaOH")
    if pair not in ("CuSO4+NaOH", "FeCl3+NaOH", "BaCl2+H2SO4", "KNO3+NaCl"):
        pair = "CuSO4+NaOH"
    drop_v = _safe_int(params.get("drop_vol_ml", 10), 10, lo=0, hi=30)
    seg_pair = _seg_group(
        "ab-pair",
        "选择酸碱盐试剂配对",
        [
            ("CuSO4+NaOH", "CuSO4+NaOH"),
            ("FeCl3+NaOH", "FeCl3+NaOH"),
            ("BaCl2+H2SO4", "BaCl2+H2SO4"),
            ("KNO3+NaCl", "KNO3+NaCl"),
        ],
        pair,
    )
    body = f"""<section class="ctrl-bar">
  <label>复分解配对: {seg_pair}</label>
  <label for="ab-v">滴加酸体积(中和): <strong id="ab-vv">{drop_v} mL</strong>
    <input class="lk-slider" id="ab-v" type="range" min="0" max="30" value="{drop_v}" aria-label="调节滴加体积">
  </label>
  <button type="button" id="ab-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <div class="lk-kpi"><span>反应现象</span><strong id="ab-k-rxn">蓝色 Cu(OH)2↓</strong></div>
  <div class="lk-kpi"><span>滴加体积 V</span><strong id="ab-k-v">{drop_v} mL</strong></div>
  <div class="lk-kpi"><span>溶液酸碱阶段</span><strong id="ab-k-ph">OH- 过量 (pH&gt;7)</strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="酸碱盐复分解色盘与中和pH曲线">
      <title>酸碱盐复分解沉淀色盘与 pH 曲线</title>
      <desc>展示八大沉淀特征颜色、溶稀硝酸检验及酸碱中和实时 pH 与溶质微粒</desc>
      {_defs_4layer("ab")}
      <rect x="0" y="0" width="640" height="400" fill="url(#ab-dots)"></rect>
      <g data-s="1">
        <rect x="64" y="68" width="102" height="206" rx="22" fill="var(--surface)" stroke="var(--text)" stroke-width="2.4" filter="url(#ab-glow)"></rect>
        <rect id="ab-liq" x="68" y="132" width="94" height="136" rx="14" fill="var(--info)" fill-opacity="0.16"></rect>
        <rect id="ab-ppt" x="74" y="226" width="82" height="36" rx="10" fill="var(--info)" fill-opacity="0.78"></rect>
        <text class="t" id="ab-ppt-t" x="115" y="308" text-anchor="middle">蓝色 Cu(OH)<tspan dy="0.28em" font-size="0.72em">2</tspan></text>
      </g>
      <g data-s="2">
        <line x1="238" y1="274" x2="588" y2="274" stroke="var(--text)" stroke-width="2" marker-end="url(#ab-ah-txt)"></line>
        <line x1="238" y1="274" x2="238" y2="58" stroke="var(--text)" stroke-width="2" marker-end="url(#ab-ah-txt)"></line>
        <line x1="238" y1="168" x2="580" y2="168" stroke="var(--border)" stroke-dasharray="4 4"></line>
        <text class="ts" x="216" y="172">pH=7</text>
        <path d="M254 88 Q380 96 418 168 Q456 244 574 252 L574 274 L254 274 Z" fill="url(#ab-g-acc)"></path>
        <path class="ve-e" d="M254 88 Q380 96 418 168 Q456 244 574 252" stroke-width="3"></path>
        <line id="ab-vx" x1="360" y1="274" x2="360" y2="118" stroke="var(--border-bright)" stroke-dasharray="4 3"></line>
        <circle id="ab-pt" cx="360" cy="118" r="7.5" fill="var(--accent)" stroke="var(--surface)" stroke-width="2" filter="url(#ab-glow)"></circle>
        <text class="ve-el" id="ab-ph-t" x="490" y="74" text-anchor="middle">pH &gt; 7</text>
      </g>
      <g data-s="3">
        <text class="th" x="320" y="358" text-anchor="middle">BaSO<tspan dy="0.28em" font-size="0.72em">4</tspan><tspan dy="-0.20em"> 与 AgCl 不溶于稀硝酸</tspan></text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>复分解必须生成沉淀、气体或水；KNO<sub>3</sub> 与 NaCl 无驱动条件不反应。</figcaption>
  <ol class="ve-cap">
    <li>BaSO<sub>4</sub>、AgCl 白色沉淀不溶于稀硝酸，CaCO<sub>3</sub> 溶酸冒气泡。</li>
    <li>Cu(OH)<sub>2</sub> 为蓝色絮状沉淀，Fe(OH)<sub>3</sub> 为红褐色沉淀。</li>
    <li>中和至过量段须点清烧杯中剩余溶质微粒。</li>
  </ol>
</figure>
<div class="readout"><span class="pill" id="ab-out">现象: Cu(OH)2 蓝色沉淀 | pH 阶段: 恰好/微酸</span></div>"""
    js = (
        "(function(){var p=document.getElementById('ab-pair'),v=document.getElementById('ab-v'),"
        "vv=document.getElementById('ab-vv'),out=document.getElementById('ab-out'),"
        "ppt=document.getElementById('ab-ppt'),ptx=document.getElementById('ab-ppt-t'),"
        "pt=document.getElementById('ab-pt'),vx=document.getElementById('ab-vx'),pht=document.getElementById('ab-ph-t'),"
        "kr=document.getElementById('ab-k-rxn'),kv=document.getElementById('ab-k-v'),kp=document.getElementById('ab-k-ph'),"
        "btn=document.getElementById('ab-reset'),pv="
        + _js_str(pair)
        + ";"
        "function sync(){if(!p)return;p.querySelectorAll('button').forEach(function(b){b.setAttribute('aria-pressed',b.getAttribute('data-val')===pv?'true':'false');});}"
        "function upd(){var dv=v?+v.value:10;if(vv)vv.textContent=dv+' mL';if(kv)kv.textContent=dv+' mL';"
        "var pcol='var(--info)',pop='0.78',plbl='蓝色 Cu(OH)2';"
        "if(pv==='FeCl3+NaOH'){pcol='var(--accent)';pop='0.84';plbl='红褐 Fe(OH)3';}"
        "else if(pv==='BaCl2+H2SO4'){pcol='var(--border)';pop='0.95';plbl='白色 BaSO4';}"
        "else if(pv==='KNO3+NaCl'){pop='0';plbl='无沉淀(不反应)';}"
        "if(ppt){ppt.setAttribute('fill',pcol);ppt.setAttribute('fill-opacity',pop);}"
        "if(ptx)ptx.textContent=plbl;if(kr)kr.textContent=plbl;"
        "var px=254+(dv/30)*320,t=(dv-15)/15,py=168+78*(t/(0.25+Math.abs(t)));"
        "if(pt){pt.setAttribute('cx',px.toFixed(1));pt.setAttribute('cy',py.toFixed(1));}"
        "if(vx){vx.setAttribute('x1',px.toFixed(1));vx.setAttribute('x2',px.toFixed(1));vx.setAttribute('y2',py.toFixed(1));}"
        "var ph=dv<15?'OH- 过量 (pH>7)':(dv===15?'pH=7 恰好中和':'H+ 过量 (pH<7)');"
        "if(pht)pht.textContent=ph;if(kp)kp.textContent=ph;"
        "var msg=pv==='KNO3+NaCl'?'无沉淀气体水生成(不反应)':(pv==='FeCl3+NaOH'?'生成红褐色Fe(OH)3↓':(pv==='BaCl2+H2SO4'?'生成不溶酸白色BaSO4↓':'生成蓝色Cu(OH)2↓'));"
        "if(out)out.textContent='现象: '+msg+' | '+ph;}"
        "if(v){v.addEventListener('input',upd);v.addEventListener('change',upd);}"
        "if(p)p.addEventListener('click',function(e){var b=e.target.closest('button');if(!b)return;pv=b.getAttribute('data-val')||'CuSO4+NaOH';sync();upd();});"
        "if(btn)btn.addEventListener('click',function(){pv="
        + _js_str(pair)
        + ";if(v)v.value="
        + _js_str(str(drop_v))
        + ";sync();upd();});sync();upd();})();"
    )
    return _doc(
        register="instrument",
        title="酸碱盐复分解沉淀色盘与 pH 曲线",
        subtitle="实时判定沉淀颜色、稀酸溶解性及中和滴加溶质微粒变化",
        body_html=body,
        script_js=js,
    )


def _build_jchem_metal_activity_rack(params: dict[str, Any]) -> str:
    added_metal = _safe_str(params.get("added_metal"), "Zn")
    if added_metal not in ("Zn", "Fe"):
        added_metal = "Zn"
    mass_step = _safe_int(params.get("added_mass_step", 3), 3, lo=1, hi=5)
    seg_m = _seg_group(
        "mr-m",
        "选择加入混盐的金属",
        [("Zn", "Zn (先Ag后Cu)"), ("Fe", "Fe (生成Fe2+)")],
        added_metal,
    )
    body = f"""<section class="ctrl-bar">
  <label>加入金属: {seg_m}</label>
  <label for="mr-z">加入量五区间 (1..5): <strong id="mr-zv">区 {mass_step}</strong>
    <input class="lk-slider" id="mr-z" type="range" min="1" max="5" value="{mass_step}" aria-label="拖动加入金属量区间">
  </label>
  <button type="button" id="mr-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <div class="lk-kpi"><span>投入金属</span><strong id="mr-k-m">{added_metal}</strong></div>
  <div class="lk-kpi"><span>反应区间</span><strong id="mr-k-z">区 {mass_step}</strong></div>
  <div class="lk-kpi"><span>滤液/滤渣结论</span><strong id="mr-k-s">滤渣Ag+Cu / 含Cu2+</strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="金属与酸双曲线及混合盐五区间置换">
      <title>金属活动性反应速率与五区间优先置换器</title>
      <desc>展示产氢速率与平台高度对比及远距离优先五区间滤液滤渣</desc>
      {_defs_4layer("mr")}
      <rect x="0" y="0" width="640" height="400" fill="url(#mr-dots)"></rect>
      <g data-s="1">
        <line x1="56" y1="286" x2="314" y2="286" stroke="var(--text)" stroke-width="2" marker-end="url(#mr-ah-txt)"></line>
        <line x1="56" y1="286" x2="56" y2="62" stroke="var(--text)" stroke-width="2" marker-end="url(#mr-ah-txt)"></line>
        <polygon points="56,286 118,116 292,116 292,286" fill="url(#mr-g-acc)"></polygon>
        <polyline id="mr-c-zn" points="56,286 118,116 292,116" fill="none" stroke="var(--accent)" stroke-width="3"></polyline>
        <polyline id="mr-c-fe" points="56,286 168,154 292,154" fill="none" stroke="var(--info)" stroke-width="2.2"></polyline>
        <circle id="mr-z-dot" cx="192" cy="116" r="6.5" fill="var(--accent)" filter="url(#mr-glow)"></circle>
        <text class="ve-el lk-halo" id="mr-rate-t" x="176" y="88" text-anchor="middle">Zn/Fe 产氢速率与平台</text>
        <text class="ts" x="184" y="314" text-anchor="middle">加入金属量 / 时间</text>
      </g>
      <g data-s="2">
        <polyline points="384,84 384,286 584,286 584,84" fill="none" stroke="var(--text)" stroke-width="2.4"></polyline>
        <rect id="mr-sol" x="388" y="130" width="192" height="152" rx="6" fill="var(--info)" fill-opacity="0.22"></rect>
        <rect id="mr-ag" x="392" y="266" width="184" height="14" rx="4" fill="var(--border-bright)" fill-opacity="0.88"></rect>
        <rect id="mr-cu" x="392" y="254" width="184" height="12" rx="4" fill="var(--accent)" fill-opacity="0.78"></rect>
        <circle id="mr-ex" cx="484" cy="236" r="10" fill="var(--text-2)" style="display:none" filter="url(#mr-glow)"></circle>
        <text class="ts lk-halo" id="mr-sol-t" x="484" y="182" text-anchor="middle">AgNO<tspan dy="0.28em" font-size="0.72em">3</tspan><tspan dy="-0.20em"> + Cu(NO</tspan><tspan dy="0.28em" font-size="0.72em">3</tspan><tspan dy="-0.20em">)</tspan><tspan dy="0.28em" font-size="0.72em">2</tspan></text>
        <text class="ve-el lk-halo" id="mr-dep-t" x="484" y="220" text-anchor="middle" fill="var(--text)">先析 Ag 后析 Cu</text>
      </g>
      <g data-s="3">
        <text class="th lk-halo" x="320" y="358" text-anchor="middle">远距离优先 | 铁置换只生成 Fe<tspan dy="-0.40em" font-size="0.72em">2+</tspan></text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>K/Ca/Na 先与水反应不置换金属盐；Fe 置换只生成 +2 价亚铁盐。</figcaption>
  <ol class="ve-cap">
    <li>等质金属+足量酸比化合价/相对原子质量：Al &gt; Mg &gt; Fe &gt; Zn。</li>
    <li>混合盐置换“远距离优先”：先将 Ag<sup>+</sup> 全部换出再置换 Cu<sup>2+</sup>。</li>
    <li>滤渣加稀盐酸冒泡证明金属活动性强于 H 且过量。</li>
  </ol>
</figure>
<div class="readout"><span class="pill" id="mr-out">区间 3: 滤渣=Ag,Cu(部分) | 滤液=Cu2+,Zn2+</span></div>"""
    js = (
        "(function(){var m=document.getElementById('mr-m'),z=document.getElementById('mr-z'),"
        "zv=document.getElementById('mr-zv'),out=document.getElementById('mr-out'),"
        "cz=document.getElementById('mr-c-zn'),cf=document.getElementById('mr-c-fe'),zd=document.getElementById('mr-z-dot'),"
        "sol=document.getElementById('mr-sol'),ag=document.getElementById('mr-ag'),cu=document.getElementById('mr-cu'),"
        "ex=document.getElementById('mr-ex'),st=document.getElementById('mr-sol-t'),dt=document.getElementById('mr-dep-t'),"
        "km=document.getElementById('mr-k-m'),kz=document.getElementById('mr-k-z'),ks=document.getElementById('mr-k-s'),"
        "btn=document.getElementById('mr-reset'),mv="
        + _js_str(added_metal)
        + ";"
        "function sync(){if(!m)return;m.querySelectorAll('button').forEach(function(b){b.setAttribute('aria-pressed',b.getAttribute('data-val')===mv?'true':'false');});}"
        "function upd(){var zi=z?+z.value:3;if(zv)zv.textContent='区 '+zi;if(km)km.textContent=mv;if(kz)kz.textContent='区 '+zi;"
        "if(cz)cz.setAttribute('stroke-width',mv==='Zn'?'3.4':'1.6');"
        "if(cf)cf.setAttribute('stroke-width',mv==='Fe'?'3.4':'1.6');"
        "if(zd){zd.setAttribute('cx',String(76+zi*42));zd.setAttribute('cy',mv==='Zn'?(zi<2?'196':'116'):(zi<2?'216':'154'));}"
        "if(sol){sol.setAttribute('fill',zi<=3?'var(--info)':(mv==='Fe'?'var(--ok)':'var(--accent-dim)'));"
        "sol.setAttribute('fill-opacity',zi<=3?'0.28':(mv==='Fe'?'0.22':'0.15'));}"
        "if(ag)ag.setAttribute('height',zi>=2?'16':'9');"
        "if(cu){cu.setAttribute('fill-opacity',zi>=3?'0.82':'0');cu.setAttribute('height',zi>=4?'14':'8');}"
        "if(ex)ex.style.display=zi===5?'inline':'none';"
        "if(st)st.textContent=zi<=3?'含 Cu2+ 蓝色溶液':(mv==='Fe'?'浅绿 Fe2+ 溶液':'无色 Zn2+ 溶液');"
        "if(dt)dt.textContent=zi<=2?'仅析出银白色 Ag':(zi<5?'已析出 Ag 与红 Cu':'过量 '+mv+' 留存');"
        "var desc=['滤渣:Ag | 滤液:Ag+,Cu2+,M2+','滤渣:Ag | 滤液:Cu2+,M2+','滤渣:Ag,Cu | 滤液:Cu2+,M2+','滤渣:Ag,Cu | 滤液:M2+','滤渣:Ag,Cu,'+mv+' | 滤液:M2+'];"
        "if(ks)ks.textContent=desc[zi-1];if(out)out.textContent='区间 '+zi+' ('+mv+'): '+desc[zi-1];}"
        "if(z){z.addEventListener('input',upd);z.addEventListener('change',upd);}"
        "if(m)m.addEventListener('click',function(e){var b=e.target.closest('button');if(!b)return;mv=b.getAttribute('data-val')||'Zn';sync();upd();});"
        "if(btn)btn.addEventListener('click',function(){mv="
        + _js_str(added_metal)
        + ";if(z)z.value="
        + _js_str(str(mass_step))
        + ";sync();upd();});sync();upd();})();"
    )
    return _doc(
        register="instrument",
        title="金属活动性双曲线与五区间置换器",
        subtitle="实时模拟金属产氢斜率平台与混合盐远距离优先五区间",
        body_html=body,
        script_js=js,
    )


def _build_jchem_atom_ion_valence(
    params: dict[str, Any],
    *,
    doc_fn: Callable[..., str] = _doc,
) -> str:
    mode = str(params.get("mode", "atom")).strip()
    if mode not in ("atom", "ion", "cross"):
        mode = "atom"
    z_v = _safe_int(params.get("z"), 11, 1, 20)
    pair_v = _safe_int(params.get("pair"), 1, 1, 4)
    body = f"""<section class="ctrl-bar">
  {_seg_group_extra("jca-mode", "选择微观粒子与化合价模式", [("atom", "1-20 号原子结构"), ("ion", "离子形成迁移"), ("cross", "化合价十字交叉")], mode)}
  {_slider("jca-z", "核电荷数 <i>Z</i>", "jca-zv", str(z_v), 1, 20, z_v, "选择 1 到 20 号元素质子数 Z")}
  {_slider("jca-pair", "化合价组合", "jca-pv", str(pair_v), 1, 4, pair_v, "切换典型化合物十字交叉组合")}
  <button type="button" id="jca-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="readout lk-kpi-bar">
  <span class="pill lk-kpi" id="jca-k1">元素: 11 Na (钠)</span>
  <span class="pill lk-kpi" id="jca-k2">核外电子排布: 2, 8, 1</span>
  <span class="pill lk-kpi" id="jca-k3">最外层电子: 1 (易失 1e⁻)</span>
  <span class="pill lk-kpi" id="jca-k4">化合价代数和 = 0</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 600 450" role="img" aria-label="原子结构示意图、得失电子离子形成与化合价十字交叉法">
      <title>1-20 号原子核外电子层结构与离子化合价十字交叉实验室</title>
      <desc>直观呈现核电荷数与电子层排布、最外层 8 电子稳定结构及化合价交叉写化学式</desc>
      {_defs_4layer_extra("jca", 600, 450)}
      <g id="jca-atom-g" data-s="1">
        <circle id="jca-ring-ok" cx="300" cy="224" r="142" fill="none" stroke="var(--ok)" stroke-width="5" stroke-opacity="0.28"/>
        <circle id="jca-s1" cx="300" cy="224" r="56" fill="none" stroke="var(--info)" stroke-width="1.4" stroke-dasharray="4 3"/>
        <circle id="jca-s2" cx="300" cy="224" r="92" fill="none" stroke="var(--info)" stroke-width="1.4" stroke-dasharray="4 3"/>
        <circle id="jca-s3" cx="300" cy="224" r="128" fill="none" stroke="var(--accent)" stroke-width="1.6"/>
        <circle id="jca-s4" cx="300" cy="224" r="160" fill="none" stroke="var(--accent)" stroke-width="1.6"/>
        <circle cx="300" cy="224" r="24" fill="var(--accent-dim)" stroke="var(--accent)" stroke-width="2.2"/>
        <text class="ve-el lk-halo" fill="var(--text)" id="jca-nuc" x="300" y="229" text-anchor="middle">+11</text>
        <g id="jca-dots"></g>
      </g>
      <g id="jca-ion-g" data-s="2" style="display:none">
        <rect x="195" y="160" width="210" height="84" rx="14" fill="url(#jca-wash-i)"/>
        <circle cx="136" cy="202" r="68" fill="none" stroke="var(--accent)" stroke-width="2"/>
        <circle cx="136" cy="202" r="28" fill="var(--accent-dim)" stroke="var(--accent)" stroke-width="2"/>
        <text class="ve-el lk-halo" fill="var(--text)" id="jca-iL" x="136" y="207" text-anchor="middle">+11 Na</text>
        <circle cx="464" cy="202" r="76" fill="none" stroke="var(--ok)" stroke-width="2"/>
        <circle cx="464" cy="202" r="28" fill="var(--accent-dim)" stroke="var(--ok)" stroke-width="2"/>
        <text class="ve-el lk-halo" fill="var(--text)" id="jca-iR" x="464" y="207" text-anchor="middle">+17 Cl</text>
        <path d="M210 184 Q300 132 384 184" fill="none" stroke="var(--accent)" stroke-width="2.6" marker-end="url(#jca-ah-a)"/>
        <text class="th lk-halo" id="jca-imsg" x="300" y="148" text-anchor="middle">转移电子达成 8 电子稳定!</text>
        <text class="ve-el lk-halo" id="jca-ires" x="300" y="324" text-anchor="middle">Na<tspan dy="-0.40em" font-size="0.72em">+</tspan><tspan dy="0.29em"> + Cl</tspan><tspan dy="-0.40em" font-size="0.72em">-</tspan><tspan dy="0.29em"> → NaCl</tspan></text>
      </g>
      <g id="jca-cross-g" data-s="3" style="display:none">
        <rect x="86" y="88" width="428" height="270" rx="12" fill="var(--surface)" stroke="var(--border-bright)" stroke-width="1.4"/>
        <text class="t" id="jca-cL" x="200" y="176" text-anchor="middle">Al (+3)</text>
        <text class="t" id="jca-cR" x="400" y="176" text-anchor="middle">O (-2)</text>
        <line x1="216" y1="192" x2="384" y2="274" stroke="var(--accent)" stroke-width="2.4" marker-end="url(#jca-ah-a)"/>
        <line x1="384" y1="192" x2="216" y2="274" stroke="var(--info)" stroke-width="2.4" marker-end="url(#jca-ah-i)"/>
        <text class="ve-el lk-halo" id="jca-cF" x="300" y="316" text-anchor="middle">化学式: Al<tspan dy="0.28em" font-size="0.72em">2</tspan><tspan dy="-0.20em">O</tspan><tspan dy="0.28em" font-size="0.72em">3</tspan><tspan dy="-0.20em"> (代数和 = 0)</tspan></text>
      </g>
      <text class="th lk-halo" id="jca-top" x="300" y="36" text-anchor="middle">1-20 号原子核外电子排布</text>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>原子化学性质主要由<strong>最外层电子数</strong>决定；化合物中正负化合价代数和恒为零，可用十字交叉法快速写出化学式。</figcaption>
  <ol class="ve-cap">
    <li>稀有气体与离子的最外层常呈现 8 电子（氦为 2 电子）相对稳定结构。</li>
    <li>金属原子最外层一般少于 4 个电子，易失电子带正电；非金属原子多大于等于 4 个，易得电子带负电。</li>
    <li>十字交叉法将化合价绝对值约简后交叉标作角标，再反验正负价总和是否为零。</li>
  </ol>
</figure>"""
    js = (
        "(function(){" + _JS_SEG_HELPER +
        "var sz=document.getElementById('jca-z'),sp=document.getElementById('jca-pair'),zv=document.getElementById('jca-zv'),pv=document.getElementById('jca-pv'),"
        "ag=document.getElementById('jca-atom-g'),ig=document.getElementById('jca-ion-g'),cg=document.getElementById('jca-cross-g'),"
        "rok=document.getElementById('jca-ring-ok'),s1=document.getElementById('jca-s1'),s2=document.getElementById('jca-s2'),s3=document.getElementById('jca-s3'),s4=document.getElementById('jca-s4'),"
        "nuc=document.getElementById('jca-nuc'),dg=document.getElementById('jca-dots'),"
        "iL=document.getElementById('jca-iL'),iR=document.getElementById('jca-iR'),im=document.getElementById('jca-imsg'),ir=document.getElementById('jca-ires'),"
        "cL=document.getElementById('jca-cL'),cR=document.getElementById('jca-cR'),cF=document.getElementById('jca-cF'),tp=document.getElementById('jca-top'),"
        "k1=document.getElementById('jca-k1'),k2=document.getElementById('jca-k2'),k3=document.getElementById('jca-k3'),k4=document.getElementById('jca-k4'),"
        "rst=document.getElementById('jca-reset'),ns=dg?dg.namespaceURI:'';"
        "var syms=['','H 氢','He 氦','Li 锂','Be 铍','B 硼','C 碳','N 氮','O 氧','F 氟','Ne 氖','Na 钠','Mg 镁','Al 铝','Si 硅','P 磷','S 硫','Cl 氯','Ar 氩','K 钾','Ca 钙'];"
        "var pairs=[['Na (+1)','Cl (-1)','NaCl','(+1)×1 + (-1)×1 = 0','+11 Na','+17 Cl','转移 1e⁻ 形成 Na⁺Cl⁻'],['Mg (+2)','O (-2)','MgO','(+2)×1 + (-2)×1 = 0 (约简!)','+12 Mg','+8 O','转移 2e⁻ 形成 Mg²⁺O²⁻'],['Al (+3)','O (-2)','Al₂O₃','(+3)×2 + (-2)×3 = 0','+13 Al','+8 O','共转移 6e⁻ 形成 Al₂O₃'],['Ca (+2)','Cl (-1)','CaCl₂','(+2)×1 + (-1)×2 = 0','+20 Ca','+17 Cl','转移 2e⁻ 给两个 Cl⁻']];"
        "function upd(){var md=_gs('jca-mode','atom'),z=sz?+sz.value:11,pr=sp?+sp.value:1;"
        "if(zv)zv.textContent=z;if(pv)pv.textContent=pr;"
        "if(ag)ag.style.display=md==='atom'?'inline':'none';if(ig)ig.style.display=md==='ion'?'inline':'none';if(cg)cg.style.display=md==='cross'?'inline':'none';"
        "var sh=[];var rem=z;if(rem>0){var k=Math.min(2,rem);sh.push(k);rem-=k;}if(rem>0){var l=Math.min(8,rem);sh.push(l);rem-=l;}if(rem>0){var m=Math.min(8,rem);sh.push(m);rem-=m;}if(rem>0){sh.push(rem);}"
        "var rads=[56,92,128,160];[s1,s2,s3,s4].forEach(function(el,idx){if(el)el.style.display=idx<sh.length?'inline':'none';});"
        "var outE=sh[sh.length-1],stable=(z===2)||(sh.length>=2&&outE===8);"
        "if(rok){rok.setAttribute('r',String(rads[sh.length-1]+12));rok.style.display=stable?'inline':'none';}"
        "if(nuc)nuc.textContent='+'+z;"
        "if(dg){while(dg.firstChild)dg.removeChild(dg.firstChild);"
        "for(var sIdx=0;sIdx<sh.length;sIdx++){var cnt=sh[sIdx],rr=rads[sIdx],isOuter=(sIdx===sh.length-1);"
        "for(var e=0;e<cnt;e++){var ang=(e*2*Math.PI/cnt)-Math.PI/2,cx=300+rr*Math.cos(ang),cy=224+rr*Math.sin(ang);"
        "var dt=document.createElementNS(ns,'circle');dt.setAttribute('cx',cx.toFixed(1));dt.setAttribute('cy',cy.toFixed(1));dt.setAttribute('r',isOuter?'5':'4');dt.setAttribute('fill',stable?'var(--ok)':(isOuter?'var(--accent)':'var(--info)'));dg.appendChild(dt);}}}"
        "var pd=pairs[pr-1]||pairs[0];"
        "if(iL)iL.textContent=pd[4];if(iR)iR.textContent=pd[5];if(im)im.textContent=pd[6];if(ir)ir.textContent='形成 '+pd[2]+' ('+pd[3]+')';"
        "if(cL)cL.textContent=pd[0];if(cR)cR.textContent=pd[1];if(cF)cF.textContent='化学式: '+pd[2]+' ('+pd[3]+')';"
        "if(tp)tp.textContent=md==='atom'?('Z='+z+' '+syms[z]+(stable?' · 稳定结构!':'')):(md==='ion'?'阴阳离子静电吸引构成化合物':'十字交叉写化学式 (约简再验零)');"
        "var tend=stable?'稳定结构(不易得失)':(outE<4?('易失 '+outE+'e⁻ 显正价'):('易得 '+(8-outE)+'e⁻ 显负价'));"
        "if(k1)k1.textContent=md==='atom'?('元素: '+z+' '+syms[z]):('组合: '+pd[0]+' & '+pd[1]);"
        "if(k2)k2.textContent='电子排布: '+sh.join(', ');if(k3)k3.textContent='最外层: '+outE+' ('+tend+')';"
        "if(k4)k4.textContent=md==='atom'?(stable?'8/2 电子稳定态 ✓':'最外层决定化学性质'):pd[3];}"
        "_bs('jca-mode',upd);[sz,sp].forEach(function(el){if(el){el.addEventListener('input',upd);el.addEventListener('change',upd);}});"
        f"if(rst)rst.addEventListener('click',function(){{_ss('jca-mode','{mode}');if(sz)sz.value='{z_v}';if(sp)sp.value='{pair_v}';upd();}});upd();}})();"
    )
    return doc_fn(
        register="paper",
        title="原子结构(1-20号)、离子形成与化合价十字交叉",
        subtitle="手调质子数 Z 排布电子层并点亮 8 电子稳定光环，切换演示离子迁移与十字交叉法",
        body_html=body,
        script_js=js,
    )


def _build_jchem_combustion_carbon_cycle(
    params: dict[str, Any],
    *,
    doc_fn: Callable[..., str] = _doc,
) -> str:
    mode = str(params.get("mode", "fire")).strip()
    if mode not in ("fire", "carbon", "o2"):
        mode = "fire"
    temp_v = _safe_int(params.get("temp"), 80, 20, 300)
    o2_v = _safe_int(params.get("o2"), 21, 0, 25)
    fuel_v = _safe_int(params.get("fuel"), 1, 0, 1)
    body = f"""<section class="ctrl-bar">
  {_seg_group_extra("jcc-mode", "选择燃烧与碳循环实验", [("fire", "燃烧三条件与灭火"), ("carbon", "碳家族转化闭环"), ("o2", "空气测氧误差分析")], mode)}
  {_slider("jcc-temp", "温度 <i>T</i>", "jcc-tv", f"{temp_v} °C", 20, 300, temp_v, "调节热源或铜片温度")}
  {_slider("jcc-o2", "氧含量", "jcc-ov", f"{o2_v}%", 0, 25, o2_v, "调节环境氧气浓度")}
  {_slider("jcc-fuel", "可燃物/药量", "jcc-fv", "充足" if fuel_v == 1 else "撤去/不足", 0, 1, fuel_v, "切换可燃物或红磷是否充足")}
  <button type="button" id="jcc-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="readout lk-kpi-bar">
  <span class="pill lk-kpi" id="jcc-k1">温度: 80 °C (白磷40°C / 红磷240°C)</span>
  <span class="pill lk-kpi" id="jcc-k2">氧气浓度: 21%</span>
  <span class="pill lk-kpi" id="jcc-k3">燃烧判定: 铜片白磷燃烧</span>
  <span class="pill lk-kpi" id="jcc-k4">结论: 三条件缺一不可</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="燃烧三条件铜片对比、碳家族转化网与空气测氧水位图">
      <title>燃烧三条件、C-CO-CO2-CaCO3 转化闭环与空气测 O2 实验</title>
      <desc>交互调控温度氧气与可燃物观察白磷红磷燃烧灭火，切换查看碳转化闭环与红磷测氧水位误差</desc>
      {_defs_4layer_extra("jcc", 640, 400)}
      <g id="jcc-fire-g" data-s="1">
        <rect x="64" y="198" width="512" height="148" rx="10" fill="url(#jcc-wash-i)" stroke="var(--info)" stroke-width="1.6"/>
        <rect x="78" y="182" width="484" height="18" rx="4" fill="var(--accent-dim)" stroke="var(--accent)" stroke-width="1.8"/>
        <circle id="jcc-wp-top" cx="188" cy="170" r="13" fill="var(--warn)" stroke="var(--border-bright)"/>
        <polygon id="jcc-fl-w" points="188,108 206,158 170,158" fill="url(#jcc-wash-a)" stroke="var(--accent)" stroke-width="2"/>
        <circle id="jcc-rp-top" cx="452" cy="170" r="13" fill="var(--risk)" stroke="var(--border-bright)"/>
        <polygon id="jcc-fl-r" points="452,108 470,158 434,158" fill="url(#jcc-wash-a)" stroke="var(--accent)" stroke-width="2" style="display:none"/>
        <circle cx="320" cy="292" r="13" fill="var(--warn)" stroke="var(--border-bright)"/>
        <text class="ts lk-halo" x="188" y="224" text-anchor="middle">铜片白磷 (着火点40°C)</text>
        <text class="ts lk-halo" x="452" y="224" text-anchor="middle">铜片红磷 (着火点240°C)</text>
        <text class="ts lk-halo" x="320" y="330" text-anchor="middle">水下白磷 (无氧气不燃)</text>
        <text class="ve-el lk-halo" id="jcc-fmsg" x="320" y="76" text-anchor="middle">白磷燃烧 · 红磷温度未达着火点</text>
      </g>
      <g id="jcc-carb-g" data-s="2" style="display:none">
        <rect x="96" y="78" width="110" height="54" rx="8" fill="url(#jcc-wash-i)" stroke="var(--info)" stroke-width="1.8"/>
        <text class="t lk-halo" fill="var(--text)" x="151" y="111" text-anchor="middle">C (单质)</text>
        <rect x="434" y="78" width="110" height="54" rx="8" fill="url(#jcc-wash-a)" stroke="var(--accent)" stroke-width="1.8"/>
        <text class="t lk-halo" fill="var(--text)" x="489" y="111" text-anchor="middle">CO (还原性)</text>
        <rect x="434" y="266" width="110" height="54" rx="8" fill="url(#jcc-wash-o)" stroke="var(--ok)" stroke-width="1.8"/>
        <text class="t lk-halo" fill="var(--text)" x="489" y="299" text-anchor="middle">CO<tspan dy="0.28em" font-size="0.72em">2</tspan><tspan dy="-0.20em"> (灭火/温室)</tspan></text>
        <rect x="96" y="266" width="110" height="54" rx="8" fill="var(--surface)" stroke="var(--border-bright)" stroke-width="1.8"/>
        <text class="t" x="151" y="299" text-anchor="middle">CaCO<tspan dy="0.28em" font-size="0.72em">3</tspan><tspan dy="-0.20em"> (石灰石)</tspan></text>
        <line x1="212" y1="105" x2="426" y2="105" stroke="var(--accent)" stroke-width="2" marker-end="url(#jcc-ah-a)"/>
        <line x1="489" y1="138" x2="489" y2="258" stroke="var(--ok)" stroke-width="2" marker-end="url(#jcc-ah-o)"/>
        <line x1="428" y1="293" x2="214" y2="293" stroke="var(--info)" stroke-width="2" marker-end="url(#jcc-ah-i)"/>
        <line x1="210" y1="134" x2="430" y2="264" stroke="var(--ok)" stroke-width="2" stroke-dasharray="5 3" marker-end="url(#jcc-ah-o)"/>
        <text class="ts lk-halo" x="320" y="92" text-anchor="middle">不充分燃烧 (+O<tspan dy="0.28em" font-size="0.72em">2</tspan><tspan dy="-0.20em">)</tspan></text>
        <text class="ts lk-halo" x="352" y="128" text-anchor="middle">充分燃烧 (+O<tspan dy="0.28em" font-size="0.72em">2</tspan><tspan dy="-0.20em">)</tspan></text>
        <text class="ts lk-halo" x="320" y="318" text-anchor="middle">使澄清石灰水变浑浊</text>
      </g>
      <g id="jcc-o2-g" data-s="3" style="display:none">
        <rect x="130" y="76" width="170" height="240" rx="10" fill="var(--surface)" stroke="var(--border-bright)" stroke-width="2"/>
        <rect id="jcc-water" x="132" y="266" width="166" height="48" fill="url(#jcc-wash-i)"/>
        <line x1="130" y1="266" x2="300" y2="266" stroke="var(--info)" stroke-width="1.8" stroke-dasharray="4 3"/>
        <text class="ts lk-halo" x="215" y="256" text-anchor="middle">理论 1/5 刻度线</text>
        <rect x="352" y="94" width="218" height="202" rx="10" fill="var(--surface)" stroke="var(--border)"/>
        <text class="th" x="461" y="130" text-anchor="middle">误差诊断仪表</text>
        <text class="ve-el" id="jcc-o2-res" x="461" y="186" text-anchor="middle">倒吸体积 = 20% (≈1/5)</text>
        <text class="ts" id="jcc-o2-note" x="461" y="236" text-anchor="middle">红磷足量 · 冷却后打开止水夹</text>
      </g>
      <text class="th lk-halo" id="jcc-top" x="320" y="38" text-anchor="middle">燃烧三条件与碳转化实验室</text>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>燃烧必须同时满足<strong>可燃物、氧气与温度达到着火点</strong>，灭火只需撤除任一条件（注意着火点是物质固有属性，不能“降低着火点”）。</figcaption>
  <ol class="ve-cap">
    <li>铜片白磷对比水下白磷说明燃烧需要氧气；对比铜片红磷说明温度必须达到着火点。</li>
    <li>CO 具有可燃性与还原性（有毒），CO<sub>2</sub> 一般不燃烧不支持燃烧且可使澄清石灰水变浑浊。</li>
    <li>测空气 O<sub>2</sub> 含量若红磷不足或未冷却读数会偏小；止水夹未夹紧或伸入过慢会使结果偏大。</li>
  </ol>
</figure>"""
    js = (
        "(function(){" + _JS_SEG_HELPER +
        "var st=document.getElementById('jcc-temp'),so=document.getElementById('jcc-o2'),sf=document.getElementById('jcc-fuel'),"
        "tv=document.getElementById('jcc-tv'),ov=document.getElementById('jcc-ov'),fv=document.getElementById('jcc-fv'),"
        "fg=document.getElementById('jcc-fire-g'),cg=document.getElementById('jcc-carb-g'),og=document.getElementById('jcc-o2-g'),"
        "flW=document.getElementById('jcc-fl-w'),flR=document.getElementById('jcc-fl-r'),fm=document.getElementById('jcc-fmsg'),"
        "wt=document.getElementById('jcc-water'),or2=document.getElementById('jcc-o2-res'),on2=document.getElementById('jcc-o2-note'),tp=document.getElementById('jcc-top'),"
        "k1=document.getElementById('jcc-k1'),k2=document.getElementById('jcc-k2'),k3=document.getElementById('jcc-k3'),k4=document.getElementById('jcc-k4'),"
        "rst=document.getElementById('jcc-reset');"
        "function upd(){var md=_gs('jcc-mode','fire'),T=st?+st.value:80,O2=so?+so.value:21,fl=sf?+sf.value:1;"
        "if(tv)tv.textContent=T+' °C';if(ov)ov.textContent=O2+'%';if(fv)fv.textContent=fl===1?'充足':'撤去/不足';"
        "if(fg)fg.style.display=md==='fire'?'inline':'none';if(cg)cg.style.display=md==='carbon'?'inline':'none';if(og)og.style.display=md==='o2'?'inline':'none';"
        "var wBurn=(fl===1&&O2>=12&&T>=40),rBurn=(fl===1&&O2>=12&&T>=240);"
        "if(flW)flW.style.display=wBurn?'inline':'none';if(flR)flR.style.display=rBurn?'inline':'none';"
        "var fStatus=fl===0?'撤去可燃物 → 全部熄灭':(O2<12?'隔绝氧气 → 熄灭':(rBurn?'温度≥240°C: 白磷与红磷均燃烧!':(wBurn?'40≤T<240°C: 仅铜片白磷燃烧':'T<40°C: 未达着火点不燃')));"
        "if(fm)fm.textContent=fStatus;"
        "var pct=fl===0?Math.min(18,Math.round(O2*0.6)):(T>120?Math.max(4,Math.round(O2*0.65)):O2),wH=Math.max(8,pct*2.4);"
        "if(wt){wt.setAttribute('y',(314-wH).toFixed(1));wt.setAttribute('height',wH.toFixed(1));}"
        "if(or2)or2.textContent='倒吸体积 = '+pct+'% ('+(pct<19?'偏小 ✗':(pct>23?'偏大 ✗':'≈1/5 准确 ✓'))+')';"
        "if(on2)on2.textContent=fl===0?'红磷不足 → O₂ 未耗尽结果偏小':(T>120?'未冷却即打开止水夹 → 结果偏小':'红磷足量且气密性良好');"
        "if(tp)tp.textContent=md==='fire'?'燃烧三条件控制实验':(md==='carbon'?'碳单质、氧化物与碳酸盐转化':'红磷测定空气中氧气含量');"
        "if(k1)k1.textContent='温度: '+T+' °C';if(k2)k2.textContent='氧气浓度: '+O2+'%';"
        "if(k3)k3.textContent=md==='fire'?fStatus:(md==='o2'?('倒吸占 '+pct+'%'):'C→CO→CO₂→CaCO₃ 闭环');"
        "if(k4)k4.textContent=md==='fire'?'灭火本质: 破坏三条件之一':(md==='o2'?(pct<19?'误差: 气体未耗尽/未冷却偏小':(pct>23?'误差: 偏大':'误差可控')):'注意 CO₂ 与 CO 性质差异');}"
        "_bs('jcc-mode',upd);[st,so,sf].forEach(function(el){if(el){el.addEventListener('input',upd);el.addEventListener('change',upd);}});"
        f"if(rst)rst.addEventListener('click',function(){{_ss('jcc-mode','{mode}');if(st)st.value='{temp_v}';if(so)so.value='{o2_v}';if(sf)sf.value='{fuel_v}';upd();}});upd();}})();"
    )
    return doc_fn(
        register="paper",
        title="燃烧三条件、碳家族转化闭环与测氧误差分析",
        subtitle="实时撤除温度/氧气/可燃物验证熄火条件，切换查看碳转化网与红磷测氧误差分析",
        body_html=body,
        script_js=js,
    )


def _build_jchem_separation_inference_flow(
    params: dict[str, Any],
    *,
    doc_fn: Callable[..., str] = _doc,
) -> str:
    mode = str(params.get("mode", "purify")).strip()
    if mode not in ("filter", "purify", "infer"):
        mode = "purify"
    step_v = _safe_int(params.get("step"), 2, 1, 4)
    reagent_v = _safe_int(params.get("reagent"), 1, 1, 3)
    body = f"""<section class="ctrl-bar">
  {_seg_group_extra("jcs-mode", "选择分离除杂与推断模式", [("filter", "过滤与蒸发操作"), ("purify", "物质除杂三原则"), ("infer", "框图特征推断")], mode)}
  {_slider("jcs-step", "流程步骤", "jcs-sv", str(step_v), 1, 4, step_v, "分步推进分离或框图推断流程")}
  {_slider("jcs-reag", "除杂试剂方案", "jcs-rv", f"方案 {reagent_v}", 1, 3, reagent_v, "切换待检验除杂试剂组合")}
  <button type="button" id="jcs-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="readout lk-kpi-bar">
  <span class="pill lk-kpi" id="jcs-k1">任务: NaCl(混有 Na₂CO₃)</span>
  <span class="pill lk-kpi" id="jcs-k2">原则校验: 3/3 合规 ✓</span>
  <span class="pill lk-kpi" id="jcs-k3">滤液/产物: 纯净 NaCl</span>
  <span class="pill lk-kpi" id="jcs-k4">特征现象: 产生气泡无新杂</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="过滤蒸发装置、除杂三原则校验灯与框图特征沉淀推断">
      <title>粗盐提纯过滤蒸发、除杂三原则实时校验与框图推断流程</title>
      <desc>演示过滤一贴二低三靠、除杂试剂不增不减易分校验及特征沉淀颜色突破口推断</desc>
      {_defs_4layer_extra("jcs", 640, 400)}
      <g id="jcs-flt-g" data-s="1" style="display:none">
        <polygon points="130,90 250,90 202,190 178,190" fill="url(#jcs-wash-i)" stroke="var(--info)" stroke-width="2"/>
        <line x1="168" y1="68" x2="195" y2="152" stroke="var(--accent)" stroke-width="2.6"/>
        <rect x="136" y="216" width="108" height="106" rx="8" fill="url(#jcs-wash-i)" stroke="var(--border-bright)" stroke-width="1.8"/>
        <path d="M366 150 Q460 218 554 150 Z" fill="url(#jcs-wash-a)" stroke="var(--accent)" stroke-width="2"/>
        <text class="ts lk-halo" x="190" y="346" text-anchor="middle">一贴二低三靠 · 玻璃棒引流</text>
        <text class="ts lk-halo" id="jcs-flttxt" x="460" y="256" text-anchor="middle">出现较多固体时停止加热</text>
      </g>
      <g id="jcs-pur-g" data-s="2">
        <rect x="44" y="84" width="160" height="84" rx="10" fill="url(#jcs-wash-i)" stroke="var(--info)" stroke-width="1.8"/>
        <text class="t lk-halo" fill="var(--text)" id="jcs-mix" x="124" y="132" text-anchor="middle">NaCl (Na<tspan dy="0.28em" font-size="0.72em">2</tspan><tspan dy="-0.20em">CO</tspan><tspan dy="0.28em" font-size="0.72em">3</tspan><tspan dy="-0.20em">)</tspan></text>
        <line x1="210" y1="126" x2="310" y2="126" stroke="var(--accent)" stroke-width="2.4" marker-end="url(#jcs-ah-a)"/>
        <text class="ve-el lk-halo" id="jcs-rgt" x="260" y="106" text-anchor="middle">+ 适量稀盐酸</text>
        <rect x="318" y="84" width="276" height="84" rx="10" fill="var(--surface)" stroke="var(--border-bright)" stroke-width="1.8"/>
        <text class="t" id="jcs-out" x="456" y="132" text-anchor="middle">纯净 NaCl + CO<tspan dy="0.28em" font-size="0.72em">2</tspan><tspan dy="-0.20em">↑ + H</tspan><tspan dy="0.28em" font-size="0.72em">2</tspan><tspan dy="-0.20em">O</tspan></text>
        <rect id="jcs-p1" x="62" y="218" width="152" height="96" rx="10" fill="url(#jcs-wash-o)" stroke="var(--ok)" stroke-width="1.8"/>
        <rect id="jcs-p2" x="244" y="218" width="152" height="96" rx="10" fill="url(#jcs-wash-o)" stroke="var(--ok)" stroke-width="1.8"/>
        <rect id="jcs-p3" x="426" y="218" width="152" height="96" rx="10" fill="url(#jcs-wash-o)" stroke="var(--ok)" stroke-width="1.8"/>
        <text class="th lk-halo" x="138" y="254" text-anchor="middle">1. 不增新杂</text>
        <text class="ts lk-halo" fill="var(--text)" id="jcs-p1t" x="138" y="286" text-anchor="middle">合乎要求 ✓</text>
        <text class="th lk-halo" x="320" y="254" text-anchor="middle">2. 不减主质</text>
        <text class="ts lk-halo" fill="var(--text)" id="jcs-p2t" x="320" y="286" text-anchor="middle">合乎要求 ✓</text>
        <text class="th lk-halo" x="502" y="254" text-anchor="middle">3. 易分离</text>
        <text class="ts lk-halo" fill="var(--text)" id="jcs-p3t" x="502" y="286" text-anchor="middle">气体逸出 ✓</text>
      </g>
      <g id="jcs-infer-g" data-s="3" style="display:none">
        <rect id="jcs-n1" x="54" y="148" width="126" height="72" rx="10" fill="url(#jcs-wash-i)" stroke="var(--info)" stroke-width="2"/>
        <rect id="jcs-n2" x="256" y="148" width="126" height="72" rx="10" fill="url(#jcs-wash-a)" stroke="var(--accent)" stroke-width="2"/>
        <rect id="jcs-n3" x="458" y="148" width="126" height="72" rx="10" fill="url(#jcs-wash-o)" stroke="var(--ok)" stroke-width="2"/>
        <line x1="184" y1="184" x2="250" y2="184" stroke="var(--accent)" stroke-width="2.2" marker-end="url(#jcs-ah-a)"/>
        <line x1="386" y1="184" x2="452" y2="184" stroke="var(--ok)" stroke-width="2.2" marker-end="url(#jcs-ah-o)"/>
        <text class="t lk-halo" fill="var(--text)" x="117" y="190" text-anchor="middle">蓝色 CuSO<tspan dy="0.28em" font-size="0.72em">4</tspan><tspan dy="-0.20em"> 液</tspan></text>
        <text class="t lk-halo" fill="var(--text)" x="319" y="190" text-anchor="middle">Cu(OH)<tspan dy="0.28em" font-size="0.72em">2</tspan><tspan dy="-0.20em"> 蓝沉</tspan></text>
        <text class="t lk-halo" fill="var(--text)" x="521" y="190" text-anchor="middle">黑色 CuO 固体</text>
        <text class="ve-el lk-halo" id="jcs-itip" x="320" y="288" text-anchor="middle">突破口: 蓝色沉淀确定为 Cu(OH)<tspan dy="0.28em" font-size="0.72em">2</tspan></text>
      </g>
      <text class="th lk-halo" id="jcs-top" x="320" y="38" text-anchor="middle">物质除杂三原则校验仪</text>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>除杂须严守<strong>“不增、不减、易分”三原则</strong>（加入过量反应物后还需蒸发或补加试剂除去余量）；框图推断先抓特征颜色与沉淀。</figcaption>
  <ol class="ve-cap">
    <li>过滤遵守“一贴二低三靠”，蒸发结晶待出现较多固体时停止加热，利用余热蒸干防飞溅。</li>
    <li>除去 NaCl 中 Na<sub>2</sub>CO<sub>3</sub> 若错用 Ba(NO<sub>3</sub>)<sub>2</sub> 会引入新杂质 NO<sub>3</sub><sup>&minus;</sup> 违背“不增”原则。</li>
    <li>框图常见题眼：蓝色沉淀 Cu(OH)<sub>2</sub>、红褐色沉淀 Fe(OH)<sub>3</sub>、不溶于稀硝酸的白色沉淀 BaSO<sub>4</sub>/AgCl。</li>
  </ol>
</figure>"""
    js = (
        "(function(){" + _JS_SEG_HELPER +
        "var ss=document.getElementById('jcs-step'),sr=document.getElementById('jcs-reag'),sv=document.getElementById('jcs-sv'),rv=document.getElementById('jcs-rv'),"
        "fg=document.getElementById('jcs-flt-g'),pg=document.getElementById('jcs-pur-g'),ig=document.getElementById('jcs-infer-g'),"
        "mx=document.getElementById('jcs-mix'),rg=document.getElementById('jcs-rgt'),ot=document.getElementById('jcs-out'),"
        "p1=document.getElementById('jcs-p1'),p2=document.getElementById('jcs-p2'),p3=document.getElementById('jcs-p3'),"
        "p1t=document.getElementById('jcs-p1t'),p2t=document.getElementById('jcs-p2t'),p3t=document.getElementById('jcs-p3t'),"
        "n1=document.getElementById('jcs-n1'),n2=document.getElementById('jcs-n2'),n3=document.getElementById('jcs-n3'),"
        "ft=document.getElementById('jcs-flttxt'),it=document.getElementById('jcs-itip'),tp=document.getElementById('jcs-top'),"
        "k1=document.getElementById('jcs-k1'),k2=document.getElementById('jcs-k2'),k3=document.getElementById('jcs-k3'),k4=document.getElementById('jcs-k4'),"
        "rst=document.getElementById('jcs-reset');"
        "var plans=[{mix:'NaCl (Na₂CO₃)',rgt:'+ 适量稀盐酸',out:'纯净 NaCl + CO₂↑ + H₂O',ok:[1,1,1],msg:['无新杂质 ✓','NaCl 不减 ✓','气体逸出 ✓'],phen:'气泡逸出且多余HCl可挥发'},"
        "{mix:'NaCl (Na₂CO₃)',rgt:'+ 过量 Ba(NO₃)₂',out:'引入新杂 NaNO₃ ✗',ok:[0,1,1],msg:['引入 NO₃⁻ ✗','NaCl 未减 ✓','过滤可除 ✓'],phen:'严重违规: 引入新杂质'},"
        "{mix:'CO₂ (混有 HCl)',rgt:'+ 饱和 NaOH 溶液',out:'主质 CO₂ 也被吸收 ✗',ok:[1,0,1],msg:['无新杂 ✓','CO₂ 被消耗 ✗','易分 ✓'],phen:'应改用饱和 NaHCO₃ 溶液!'}];"
        "function upd(){var md=_gs('jcs-mode','purify'),st=ss?+ss.value:2,ri=sr?+sr.value:1;"
        "if(sv)sv.textContent=st;if(rv)rv.textContent='方案 '+ri;"
        "if(fg)fg.style.display=md==='filter'?'inline':'none';if(pg)pg.style.display=md==='purify'?'inline':'none';if(ig)ig.style.display=md==='infer'?'inline':'none';"
        "var pl=plans[ri-1]||plans[0];"
        "if(mx)mx.textContent=pl.mix;if(rg)rg.textContent=pl.rgt;if(ot)ot.textContent=pl.out;"
        "[[p1,p1t,0],[p2,p2t,1],[p3,p3t,2]].forEach(function(item){var box=item[0],tx=item[1],idx=item[2],good=pl.ok[idx]===1;"
        "if(box){box.setAttribute('fill',good?'url(#jcs-wash-o)':'url(#jcs-wash-r)');box.setAttribute('stroke',good?'var(--ok)':'var(--risk)');}"
        "if(tx)tx.textContent=pl.msg[idx];});"
        "var fSteps=['1. 溶解: 玻璃棒搅拌加速','2. 过滤: 一贴二低三靠','3. 蒸发: 较多固体停火余热蒸干','4. 称量转移计算产率'];"
        "var iSteps=['1. 抓特征色: 蓝色溶液含 Cu²⁺','2. 加碱沉淀: 蓝色 Cu(OH)₂↓','3. 加热分解: 生成黑色 CuO','4. 顺推逆推代入全网验证'];"
        "if(ft)ft.textContent=fSteps[st-1]||fSteps[0];if(it)it.textContent=iSteps[st-1]||iSteps[0];"
        "[n1,n2,n3].forEach(function(nd,idx){if(nd)nd.setAttribute('stroke-width',(st===4||st===idx+1)?'3':'1.6');});"
        "if(tp)tp.textContent=md==='filter'?'粗盐分离提纯四步仪':(md==='purify'?'物质除杂三原则校验仪':'框图题眼特征沉淀推断网');"
        "var score=pl.ok[0]+pl.ok[1]+pl.ok[2];"
        "if(k1)k1.textContent=md==='purify'?('任务: '+pl.mix):(md==='filter'?'操作: 过滤与蒸发结晶':'框图: Cu²⁺ 蓝沉家族');"
        "if(k2)k2.textContent=md==='purify'?('原则校验: '+score+'/3 '+(score===3?'合规 ✓':'违规 ✗')):('当前步骤: '+st+' / 4');"
        "if(k3)k3.textContent=md==='purify'?('结果: '+pl.out):(md==='filter'?fSteps[st-1]:iSteps[st-1]);"
        "if(k4)k4.textContent=md==='purify'?pl.phen:(md==='filter'?'严禁玻璃棒戳破滤纸':'特征色是最快突破口');}"
        "_bs('jcs-mode',upd);[ss,sr].forEach(function(el){if(el){el.addEventListener('input',upd);el.addEventListener('change',upd);}});"
        f"if(rst)rst.addEventListener('click',function(){{_ss('jcs-mode','{mode}');if(ss)ss.value='{step_v}';if(sr)sr.value='{reagent_v}';upd();}});upd();}})();"
    )
    return doc_fn(
        register="instrument",
        title="物质分离提纯、除杂三原则与框图推断流程",
        subtitle="实时检验除杂试剂是否违背“不增、不减、易分”三原则，分步推演特征沉淀推断网",
        body_html=body,
        script_js=js,
    )
