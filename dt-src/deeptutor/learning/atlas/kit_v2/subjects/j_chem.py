"""Junior High Chemistry Kit v2 interactive template builders (8 templates)."""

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
            ("h2_o2", "氢气燃烧"),
            ("ch4_o2", "甲烷完全燃烧"),
            ("kmno4", "高锰酸钾分解"),
        ],
        rxn,
    )
    controls = "".join(
        f'<label for="mb-c{i}"><span id="mb-name{i}">系数 {i}</span> '
        f'<strong id="mb-v{i}">{v}</strong><input id="mb-c{i}" class="lk-slider" type="range" '
        f'min="1" max="6" step="1" value="{v}" aria-label="调整第 {i} 个系数"></label>'
        for i, v in enumerate((c1, c2, c3), 1)
    )
    body = f"""<section class="ctrl-bar">
  {seg_rxn}
  {controls}
  <button type="button" id="mb-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <span class="lk-kpi" id="mb-out">逐行检查原子数</span>
  <span class="lk-kpi" id="mb-status">调整化学计量数</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="按元素比较反应物和生成物中的原子数">
      <title>化学方程式中的原子守恒</title>
      <desc>每个圆点表示一个原子，反应物在左，生成物在右。同一行的点代表同一种元素，两侧数量要相等。</desc>
      {_defs_4layer("mb")}
      <rect width="640" height="400" rx="10" fill="var(--surface)" stroke="var(--border)"/>
      <g data-s="1">
        <rect x="30" y="24" width="252" height="70" rx="8" fill="url(#mb-g-info)"/>
        <rect x="358" y="24" width="252" height="70" rx="8" fill="url(#mb-g-acc)"/>
        <text x="156" y="49" class="ts" text-anchor="middle">反应物</text>
        <text x="484" y="49" class="ts" text-anchor="middle">生成物</text>
        <text id="mb-lhs" x="156" y="78" class="th" text-anchor="middle"></text>
        <text id="mb-rhs" x="484" y="78" class="th" text-anchor="middle"></text>
        <text id="mb-cond" x="320" y="65" class="ts" text-anchor="middle"></text>
        <path d="M30 109 H610 M30 188 H610 M30 267 H610 M30 346 H610" stroke="var(--border)"/>
      </g>
      <g id="mb-counts" data-s="2">
        {''.join(f'<g id="mb-row{i}"><text id="mb-el{i}" x="320" y="{y-9}" class="th" text-anchor="middle"></text><text id="mb-match{i}" x="320" y="{y+17}" class="th" text-anchor="middle"></text><text id="mb-l{i}" x="264" y="{y+5}" class="th" text-anchor="middle"></text><text id="mb-r{i}" x="376" y="{y+5}" class="th" text-anchor="middle"></text></g>' for i,y in enumerate((149,228,307)))}
        <g id="mb-dots"></g>
      </g>
      <text id="mb-svg-st" class="th" x="320" y="379" text-anchor="middle" data-s="3"></text>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span><span id="mb-help"></span> <strong id="mb-equation"></strong></figcaption>
  <ol class="ve-cap">
    <li>每个圆点代表一个原子。用化学式前的系数乘相应元素的下标，某元素分布在几种物质中时还要相加。</li>
    <li>配平时只改系数。改动下标会改变物质的组成。原子总数相同仍要逐种元素检查。</li>
    <li>各行分别相等后，将全部系数化为最简整数比。补全反应条件和必要的生成物状态符号，系数 1 省略不写。</li>
  </ol>
</figure>"""
    js = (
        "(function(){"
        + _JS_SEG_HELPER
        + f"const key0='{rxn}',initial=[{c1},{c2},{c3}];"
        + """
        const el=id=>document.getElementById('mb-'+id);
        const sliders=['mb-c1','mb-c2','mb-c3'].map(id=>document.getElementById(id));
        const atoms={
            'H₂':{H:2},'O₂':{O:2},'H₂O':{H:2,O:1},'CH₄':{C:1,H:4},'CO₂':{C:1,O:2},
            'KMnO₄':{K:1,Mn:1,O:4},'K₂MnO₄':{K:2,Mn:1,O:4},'MnO₂':{Mn:1,O:2}
        };
        // A repeated index ties two coefficients, never the formula subscripts.
        const reactions={
            h2_o2:{left:[['H₂',0],['O₂',1]],right:[['H₂O',2]],cond:'点燃',
                note:'分别清点氢、氧原子。反应物已有气体。'},
            ch4_o2:{left:[['CH₄',0],['O₂',1]],right:[['CO₂',0],['H₂O',2]],cond:'点燃',
                note:'碳原子只在甲烷和二氧化碳中出现，图中让它们的系数同步。氧气是反应物，二氧化碳后不标气体生成符号。'},
            kmno4:{left:[['KMnO₄',0]],right:[['K₂MnO₄',1],['MnO₂',1],['O₂',2]],cond:'加热',
                note:'先看钾和锰的原子数，锰酸钾和二氧化锰的系数应相同，图中已联动。反应物是固体，生成的氧气后要标 ↑。'}
        };
        const gcd=(a,b)=>b?gcd(b,a%b):a;
        const dots=el('dots'),ns=document.querySelector('svg').namespaceURI;
        function draw(n,row,left){
            for(let i=0;i<n;i++){
                const dot=document.createElementNS(ns,'circle');
                dot.setAttribute('cx',left?225-15*(i%12):415+15*(i%12));
                dot.setAttribute('cy',149+79*row+15*(Math.floor(i/12)-Math.floor((n-1)/12)/2));
                dot.setAttribute('r',5.7);
                dot.setAttribute('fill',['var(--info)','var(--accent)','var(--ok)'][row]);
                dot.setAttribute('data-side',left?'left':'right');
                dots.appendChild(dot);
            }
        }
        function update(){
            const key=_gs('mb-rxn',key0),r=reactions[key],coeff=sliders.map(s=>+s.value);
            const names=coeff.map((v,i)=>[...r.left,...r.right].filter(a=>a[1]===i).map(a=>a[0]).join('、'));
            names.forEach((name,i)=>{
                el('name'+(i+1)).textContent=name+' 系数';
                sliders[i].setAttribute('aria-label','调整 '+name+' 的系数');
                el('v'+(i+1)).textContent=String(coeff[i]);
            });
            function side(terms){
                const total={};
                const text=terms.map(([f,i])=>{
                    const n=coeff[i];
                    for(const [e,m] of Object.entries(atoms[f]))total[e]=(total[e]||0)+n*m;
                    return (n===1?'':String(n))+f;
                }).join(' + ');
                return [text,total];
            }
            const [left,a]=side(r.left),[right,b]=side(r.right);
            el('lhs').textContent=left;el('rhs').textContent=right;
            el('cond').textContent=r.cond;el('help').textContent=r.note;
            while(dots.firstChild)dots.removeChild(dots.firstChild);
            const keys=Array.from(new Set([...Object.keys(a),...Object.keys(b)]));
            el('row2').style.display=keys.length===3?'inline':'none';
            if(keys.length<3)el('el2').textContent=el('match2').textContent=el('l2').textContent=el('r2').textContent='';
            const errors=[];
            el('out').textContent=keys.map((e,i)=>{
                const l=a[e]||0,h=b[e]||0;
                draw(l,i,true);draw(h,i,false);
                el('el'+i).textContent=e;el('l'+i).textContent=l;el('r'+i).textContent=h;
                el('match'+i).textContent=l===h?'=':'≠';
                if(l!==h)errors.push(e);
                return e+'  '+l+(l===h?' = ':' ≠ ')+h;
            }).join('，');
            const div=coeff.reduce(gcd);
            const status=errors.length?errors.join('、')+' 的原子数不等':
                div>1?'原子数相等，系数还可同除以 '+div:'已配平，系数比最简';
            el('svg-st').textContent=el('status').textContent=status;
            el('equation').textContent=errors.length||div>1?'':left+' —'+r.cond+'→ '+right+(key==='kmno4'?'↑':'');
        }
        _bs('mb-rxn',update);
        sliders.forEach(s=>s.addEventListener('input',update));
        document.getElementById('mb-reset').addEventListener('click',()=>{
            _ss('mb-rxn',key0);sliders.forEach((s,i)=>s.value=String(initial[i]));update();
        });
        update();
        })();
        """
    )
    return _doc(
        register="paper",
        title="逐种元素配平化学方程式",
        subtitle="分别调整化学式前的系数，让每一行左右两侧的原子数相等。",
        body_html=body,
        script_js=js,
    )


def _build_jchem_solubility_curve(params: dict[str, Any]) -> str:
    solute = _safe_str(params.get("solute"), "KNO3")
    if solute not in ("KNO3", "NaCl", "Ca(OH)2"):
        solute = "KNO3"
    temp_c = _safe_int(params.get("temp_c", 40), 40, lo=0, hi=80)
    solute_g = _safe_float(params.get("solute_g", 50.0), 50.0, lo=5.0, hi=120.0)
    seg_sol = _seg_group(
        "sc-sol",
        "选择溶质",
        [("KNO3", "硝酸钾"), ("NaCl", "氯化钠"), ("Ca(OH)2", "氢氧化钙")],
        solute,
    )
    body = f"""<section class="ctrl-bar">
  {seg_sol}
  {_slider("sc-t","温度","sc-tv",f"{temp_c} ℃",0,80,temp_c,"调节水温")}
  {_slider("sc-m","向 100 g 水中加固体","sc-mv",f"{solute_g:g} g",0,170,solute_g,"调节加入的固体质量",step=0.00001)}
  <button type="button" id="sc-sat">取当前温度的饱和量</button>
  <button type="button" id="sc-small">取 0.10 g</button>
  <button type="button" id="sc-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <div class="lk-kpi"><span>溶解度 S</span><strong id="sc-k-s"></strong></div>
  <div class="lk-kpi"><span>剩余固体</span><strong id="sc-k-c"></strong></div>
  <div class="lk-kpi"><span>溶质质量分数</span><strong id="sc-k-w"></strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="溶解度随温度变化和固体质量分配">
      <title>同一温度下的溶解度和已溶质量</title>
      <desc>蓝线表示溶解度随温度的变化，橙点表示已溶的质量。右图把加入的固体分成已溶和剩余两部分。</desc>
      {_defs_4layer("sc")}
      <rect width="640" height="400" rx="10" fill="var(--surface)" stroke="var(--border)"/>
      <g data-s="1">
        <text class="th" x="54" y="42">S / g</text>
        <text class="th" id="sc-title" x="221" y="42" text-anchor="middle"></text>
        <path d="M65 65 V297 H375" fill="none" stroke="var(--text)" stroke-width="1.8"/>
        {''.join(f'<text class="ts" id="sc-y{i}" x="54" y="{301-i*54}" text-anchor="end"></text><path d="M65 {297-i*54} H365" stroke="var(--border)" stroke-dasharray="3 3"/>' for i in range(5))}
        {''.join(f'<text class="ts" x="{65+75*i}" y="316" text-anchor="middle">{20*i}</text>' for i in range(5))}
        <text class="ts" x="215" y="345" text-anchor="middle">温度 / ℃</text>
        <path id="sc-curve" fill="none" stroke="var(--info)" stroke-width="2.6" d=""/>
        <line id="sc-vx" x1="215" y1="297" x2="215" y2="90" stroke="var(--text)" stroke-width="1.4" stroke-dasharray="4 3"/>
        <circle id="sc-sat-pt" cx="215" cy="176" r="8" fill="var(--surface)" stroke="var(--info)" stroke-width="2.5"/>
        <circle id="sc-pt" cx="215" cy="196" r="4.5" fill="var(--accent)"/>
      </g>
      <g data-s="2">
        <path d="M399 33 V350" stroke="var(--border-bright)"/>
        <text class="th" x="513" y="43" text-anchor="middle">加入的固体</text>
        <rect id="sc-diss" x="467" y="81" width="92" height="216" fill="url(#sc-g-acc)" stroke="var(--accent)"/>
        <rect id="sc-cryst" x="467" y="297" width="92" height="0" fill="url(#sc-g-info)" stroke="var(--info)"/>
        <text class="ts" id="sc-diss-t" x="513" y="321" text-anchor="middle"></text>
        <text class="ts" id="sc-cryst-t" x="513" y="344" text-anchor="middle"></text>
      </g>
      <text class="th" id="sc-beak-t" x="320" y="380" text-anchor="middle" data-s="3"></text>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>用 100 g 水，忽略蒸发和其他反应。蓝圈为溶解度，橙点为已溶质量。切换溶质时请看纵轴刻度。右图表示加入量中已溶和剩余的比例。</figcaption>
  <ol class="ve-cap">
    <li>溶解度指一定温度下，某固态物质在 100 g 溶剂中达到饱和状态时所溶解的质量。图中用表列近似值，两个数据点间按直线估算。</li>
    <li>先点“取当前温度的饱和量”，再改变温度。水量和加入的固体总量保持不变。分清原先未溶的固体与降温或升温后新析出的晶体。</li>
    <li>溶液质量只包含水和已溶的溶质。充分溶解后，已溶质量恰好等于溶解度时，即使没有剩余固体，溶液也已饱和。</li>
  </ol>
</figure>
<div class="readout"><span class="pill" id="sc-out"></span></div>"""
    js = (
        "(function(){"
        + _JS_SEG_HELPER
        + f"const kind0='{solute}',temp0={temp_c},mass0={solute_g};"
        + """
        const el=id=>document.getElementById('sc-'+id);
        const smallMass=document.getElementById('sc-small');
        const temp=document.getElementById('sc-t'),mass=document.getElementById('sc-m');
        const table={
            KNO3:['KNO₃',180,[13.3,20.9,31.6,45.8,63.9,85.5,110,138,169]],
            NaCl:['NaCl',40,[35.7,35.8,36.0,36.3,36.6,37.0,37.3,37.8,38.4]],
            'Ca(OH)2':['Ca(OH)₂',.20,[.185,.176,.165,.153,.141,.1285,.116,.105,.094]]
        };
        const fmt=v=>String(+v.toFixed(5));
        const x=t=>65+3.75*t;
        function update(saturate=false){
            const kind=_gs('sc-sol',kind0),[name,limit,data]=table[kind];
            const t=+temp.value,i=Math.min(7,Math.floor(t/10));
            const s=+fmt(data[i]+(t/10-i)*(data[i+1]-data[i]));
            if(saturate)mass.value=fmt(s);
            const m=+mass.value,d=Math.min(m,s),rem=m-d;
            const y=v=>297-216*v/limit;
            const state=m===0?'未加入溶质':m<s?'不饱和，全部溶解':m===s?'恰好饱和，无剩余固体':'已饱和，有剩余固体';
            el('tv').textContent=t+' ℃';el('mv').textContent=fmt(m)+' g';
            smallMass.style.display=kind==='Ca(OH)2'?'inline-flex':'none';
            el('k-s').textContent=fmt(s)+' g';
            el('k-c').textContent=fmt(rem)+' g';
            const percent=100*d/(100+d);
            el('k-w').textContent=percent.toFixed(d<1?4:2)+'%';
            el('title').textContent=name+' 溶解度曲线';
            for(let k=0;k<=4;k++)el('y'+k).textContent=fmt(limit*k/4);
            document.getElementById('sc-curve').setAttribute('d','M'+data.map((v,k)=>x(k*10)+' '+y(v).toFixed(3)).join(' L'));
            el('vx').setAttribute('x1',x(t));el('vx').setAttribute('x2',x(t));el('vx').setAttribute('y2',y(s));
            el('sat-pt').setAttribute('cx',x(t));el('sat-pt').setAttribute('cy',y(s));
            el('pt').setAttribute('cx',x(t));el('pt').setAttribute('cy',y(d));
            const h=m?216*rem/m:0;
            el('diss').setAttribute('height',m?216-h:0);
            el('cryst').setAttribute('height',h);el('cryst').setAttribute('y',297-h);
            el('diss-t').textContent='已溶 '+fmt(d)+' g';el('cryst-t').textContent='剩余 '+fmt(rem)+' g';
            el('beak-t').textContent=state;
            el('out').textContent='溶质质量分数 = '+fmt(d)+' g ÷ '+fmt(100+d)+' g，约为 '+el('k-w').textContent;
        }
        _bs('sc-sol',()=>update());
        [temp,mass].forEach(s=>s.addEventListener('input',()=>update()));
        document.getElementById('sc-sat').addEventListener('click',()=>update(true));
        smallMass.addEventListener('click',()=>{mass.value='0.10';update();});
        document.getElementById('sc-reset').addEventListener('click',()=>{
            _ss('sc-sol',kind0);temp.value=String(temp0);mass.value=String(mass0);update();
        });
        update();
        })();
        """
    )
    return _doc(
        register="instrument",
        title="溶解度曲线与溶质质量分数",
        subtitle="在 100 g 水中加入固体，改变温度，比较溶解度、已溶质量和剩余固体。",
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
        [("O2", "O₂ 不易溶"), ("CO2", "CO₂ 能溶"), ("H2", "H₂ 难溶"), ("NH3", "NH₃ 极易溶")],
        gas,
    )
    seg_ub = _seg_group(
        "ga-ub",
        "选择万能瓶导气管",
        [("long_in", "长进短出"), ("short_in", "短进长出"), ("water_short_in", "装满水，短进长出")],
        ub_mode,
    )
    body = f"""<section class="ctrl-bar">
  {seg_gas}
  {seg_ub}
  <button type="button" id="ga-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <div class="lk-kpi"><span>目标气体</span><strong id="ga-k-g">{gas_display}</strong></div>
  <div class="lk-kpi"><span>相对分子质量与密度</span><strong id="ga-k-d">与同温同压的空气比较</strong></div>
  <div class="lk-kpi"><span>收集方式</span><strong id="ga-k-s">判断依据</strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="发生装置实例和直立双口瓶收集气体">
      <title>常见气体制取与万能瓶拼装自检台</title>
      <desc>展示发生装置实例，以及密度和水溶性如何影响直立双口瓶的进气方向</desc>
      {_defs_4layer("ga")}
      <rect x="0" y="0" width="640" height="400" fill="url(#ga-dots)"></rect>
      <g id="ga-status-badge">
        <rect id="ga-badge-bg" x="506" y="16" width="114" height="26" rx="13" fill="var(--surface)" stroke="var(--ok)" stroke-width="1.6"></rect>
        <circle id="ga-ok-dot" cx="523" cy="29" r="5" fill="var(--ok)"></circle>
        <text id="ga-badge-txt" class="ts" x="535" y="33" font-weight="600">判断收集法</text>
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
        <path d="M128 140 V96 H212" fill="none" stroke="var(--accent)" stroke-width="2.4" stroke-linejoin="round"></path>
        <text class="ts" x="118" y="314" text-anchor="middle">固液常温，长颈漏斗液封</text>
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
        <path d="M166 157 L206 163 V96 H212" fill="none" stroke="var(--accent)" stroke-width="2.4" stroke-linejoin="round"></path>
        <path d="M72 278 L112 278 L106 238 L78 238 Z" fill="var(--surface)" stroke="var(--text)" stroke-width="2" stroke-linejoin="round"></path>
        <path d="M76 276 L108 276 L105 256 L79 256 Z" fill="url(#ga-g-info)" opacity="0.75"></path>
        <rect x="86" y="229" width="12" height="9" rx="2" fill="var(--surface)" stroke="var(--text)" stroke-width="1.6"></rect>
        <line x1="92" y1="229" x2="92" y2="217" stroke="var(--text)" stroke-width="2"></line>
        <path d="M92 184 Q103 204 92 218 Q81 204 92 184 Z" fill="var(--warn)" opacity="0.88"></path>
        <path d="M92 197 Q97 207 92 216 Q87 207 92 197 Z" fill="#fff6d6"></path>
        <text class="ts" x="118" y="314" text-anchor="middle">固体加热，管口略向下倾斜</text>
      </g>
      <g data-s="2">
        <text class="th" x="118" y="34" text-anchor="middle">发生装置举例</text>
        <text class="ts" x="314" y="76" text-anchor="middle">净化环节省略</text>
        <path d="M208 96 H363" fill="none" stroke="var(--accent)" stroke-width="2.4" marker-end="url(#ga-ah-acc)"/>
        <rect x="230" y="144" width="174" height="135" rx="7" fill="var(--surface)" stroke="var(--border-bright)"/>
        <text class="th" x="317" y="177" text-anchor="middle" id="ga-compare"></text>
        <text class="ts" x="317" y="216" text-anchor="middle" id="ga-water-sol"></text>
        <text class="ts" x="317" y="253" text-anchor="middle" id="ga-collect"></text>
      </g>
      <g data-s="3">
        <path d="M452 116 L452 132 L434 140 L434 270 Q434 280 444 280 L548 280 Q558 280 558 270 L558 140 L540 132 L540 116 Z" fill="var(--surface)" stroke="var(--text)" stroke-width="2.3" stroke-linejoin="round" filter="url(#ga-glow)"></path>
        <rect id="ga-water" x="437" y="193" width="118" height="84" rx="6" fill="url(#ga-g-info)" opacity="0.88" style="display:none"></rect>
        <rect x="450" y="109" width="92" height="13" rx="3" fill="var(--text-dim)" opacity="0.55" stroke="var(--text)" stroke-width="1.4"></rect>
        <line id="ga-t-long" x1="470" y1="96" x2="470" y2="256" stroke="var(--ok)" stroke-width="3"></line>
        <line id="ga-t-short" x1="522" y1="96" x2="522" y2="148" stroke="var(--text)" stroke-width="3"></line>
        <text class="ts" x="459" y="176" text-anchor="end">长</text>
        <text class="ts" x="534" y="158">短</text>
        <path id="ga-exit" d="M522 96 V61" stroke="var(--text)" stroke-width="2.4" fill="none" marker-end="url(#ga-ah-txt)"/>
        <g id="ga-beaker" style="display:none">
          <path d="M470 96 V59 H592 V226" fill="none" stroke="var(--info)" stroke-width="2.4" stroke-linejoin="round"></path>
          <path d="M572 222 L576 278 L612 278 L616 222" fill="var(--surface)" stroke="var(--text)" stroke-width="1.8" stroke-linejoin="round"></path>
          <rect x="577" y="252" width="34" height="24" rx="2" fill="url(#ga-g-info)" opacity="0.85"></rect>
          <text class="ts" x="594" y="297" text-anchor="middle" font-size="11">接水</text>
        </g>
        <path id="ga-hop" d="" fill="none" stroke="var(--surface)" stroke-width="9"/>
        <path id="ga-flow" d="" fill="none" stroke="var(--ok)" stroke-width="2.8" stroke-linejoin="round"/>
        <text class="ts" id="ga-exhaust-lbl" x="522" y="56" text-anchor="middle">空气</text>
        <text class="ts" id="ga-jar" x="496" y="314" text-anchor="middle">直立双口瓶</text>
        <text class="th" id="ga-svg-lbl" x="320" y="364" text-anchor="middle"></text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>图中双口瓶直立放置。进气管伸到哪里，气体就先进入瓶内哪个区域。图中只判断收集原理，不能代替装置气密性检查。</figcaption>
  <ol class="ve-cap">
    <li>先检查装置气密性再装药品。使用长颈漏斗加液时，漏斗下端要浸入液面下。给试管里的固体加热时，管口略向下倾斜。</li>
    <li>用双口瓶排空气时，比空气密度大的气体从长管进入，较小的从短管进入。装满水后用短管进气，水从长管排出。排水法适合不易溶于水且不与水反应的气体。</li>
    <li>洗气时气体通常从长管进入洗液。用加热法制氧气并排水收集，结束时先把导管移出水面，再熄灭酒精灯。氢气易燃，氨气有刺激性，图中省略尾气处理。</li>
  </ol>
</figure>
<div class="readout"><span class="pill" id="ga-out"></span></div>"""
    js = (
        "(function(){"
        + _JS_SEG_HELPER
        + f"const g0='{gas}',u0='{ub_mode}';"
        + """
        const el=id=>document.getElementById('ga-'+id);
        const connection=document.getElementById('ga-flow');
        const info={
            O2:['O₂',32,'不易溶于水','向上排空气或排水','氧气略重于空气。排水收集时较纯，排空气收集时较干燥。'],
            CO2:['CO₂',44,'能溶于水并与水反应','通常向上排空气','二氧化碳从瓶底进入，空气从上部排出。通常不采用排水法。'],
            H2:['H₂',2,'难溶于水','向下排空气或排水','氢气密度比空气小，排空气时让氢气进入瓶的上部，空气从长管排出。'],
            NH3:['NH₃',17,'极易溶于水','向下排空气','氨气从短管进入。不能用水洗气，也不能用排水法收集氨气。']
        };
        function update(){
            const gas=_gs('ga-gas',g0),mode=_gs('ga-ub',u0);
            const [name,mr,sol,method,why]=info[gas];
            const heat=gas==='O2'||gas==='NH3',water=mode==='water_short_in',long=mode==='long_in';
            const dense=mr>29,ok=water?gas==='H2'||gas==='O2':dense===long;
            const color=ok?'var(--ok)':'var(--risk)';
            el('gen-rt').style.display=heat?'none':'inline';
            el('gen-heat').style.display=heat?'inline':'none';
            el('water').style.display=el('beaker').style.display=water?'inline':'none';
            el('exit').style.display=water?'none':'inline';
            el('exit').setAttribute('d',long?'M522 96 V63':'M470 96 V63');
            const path=long?'M363 96 H470':'M363 96 H460 Q470 78 480 96 H522';
            document.getElementById('ga-hop').setAttribute('d',long?'':'M460 96 Q470 78 480 96');
            connection.setAttribute('d',path);connection.setAttribute('stroke',color);
            el('t-long').setAttribute('stroke',long?color:water?'var(--info)':'var(--text)');
            el('t-short').setAttribute('stroke',long?'var(--text)':color);
            el('exhaust-lbl').setAttribute('x',long?'522':'470');
            el('exhaust-lbl').textContent=water?'排水':'排出空气';
            el('jar').textContent=water?'排水过程示意':'瓶中原有空气';
            el('badge-bg').setAttribute('stroke',color);el('ok-dot').setAttribute('fill',color);
            el('badge-txt').textContent=el('k-s').textContent=ok?'收集法合适':'需重新选择';
            el('k-g').textContent=name;
            const density=dense?'比空气重':'比空气轻';
            el('k-d').textContent='Mr ≈ '+mr+'，'+density;
            el('compare').textContent=name+' '+density;
            el('water-sol').textContent=sol;el('collect').textContent=method;
            el('svg-lbl').textContent=water?(ok?'短管进气，水从长管排出':'气体易损失，通常不选排水法'):
                ok?(long?'长管进气，向上排空气':'短管进气，向下排空气'):'进气位置与气体密度不匹配';
            el('out').textContent=why;
        }
        _bs('ga-gas',update);_bs('ga-ub',update);
        document.getElementById('ga-reset').addEventListener('click',()=>{_ss('ga-gas',g0);_ss('ga-ub',u0);update();});
        update();
        })();
        """
    )
    return _doc(
        register="blueprint",
        title="气体发生装置与双口瓶收集",
        subtitle="切换气体，先看它与水的关系，再看它和空气的密度大小。",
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
            ("CuSO4+NaOH", "CuSO₄ 和 NaOH"),
            ("FeCl3+NaOH", "FeCl₃ 和 NaOH"),
            ("BaCl2+H2SO4", "BaCl₂ 和 H₂SO₄"),
            ("KNO3+NaCl", "KNO₃ 和 NaCl"),
        ],
        pair,
    )
    body = f"""<section class="ctrl-bar">
  <div>左图混合的溶液 {seg_pair}</div>
  {_slider("ab-v","右图滴加稀盐酸","ab-vv",f"{drop_v} mL",0,30,drop_v,"向氢氧化钠溶液滴加稀盐酸的体积",step=0.1)}
  <button type="button" id="ab-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <div class="lk-kpi"><span>左图现象</span><strong id="ab-k-rxn"></strong></div>
  <div class="lk-kpi"><span>右图加酸量</span><strong id="ab-k-v"></strong></div>
  <div class="lk-kpi"><span>右图酸碱性</span><strong id="ab-k-ph"></strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="两个独立实验，左图观察沉淀，右图研究酸碱中和">
      <title>沉淀反应与酸碱中和</title>
      <desc>左侧根据所选试剂显示沉淀的颜色。右侧始终为 25 ℃ 下稀盐酸滴入氢氧化钠溶液的 pH 曲线。</desc>
      {_defs_4layer("ab")}
      <rect width="640" height="400" rx="10" fill="var(--surface)" stroke="var(--border)"/>
      <path d="M284 28 V372" stroke="var(--border-bright)"/>
      <g data-s="1">
        <text class="th" x="142" y="40" text-anchor="middle">实验一  混合两种溶液</text>
        <text class="ts" id="ab-pair-t" x="142" y="76" text-anchor="middle"></text>
        <path d="M65 112 V270 Q65 282 77 282 H207 Q219 282 219 270 V112" stroke="var(--text)" stroke-width="2.4" fill="none"/>
        <path d="M67 164 H217 V270 Q217 280 207 280 H77 Q67 280 67 270 Z" fill="url(#ab-g-info)" fill-opacity="0.32"/>
        <path id="ab-precip" d="M67 239 Q82 223 100 238 T138 236 T174 235 T217 239 V270 Q217 280 207 280 H77 Q67 280 67 270 Z" stroke="var(--border-bright)" fill="var(--info)"/>
        <text class="th" id="ab-color" x="142" y="318" text-anchor="middle"></text>
        <text class="ts" id="ab-test" x="142" y="355" text-anchor="middle"></text>
      </g>
      <g data-s="2">
        <text class="th" x="460" y="40" text-anchor="middle">实验二  盐酸滴入氢氧化钠溶液</text>
        <text class="ts" x="460" y="71" text-anchor="middle">25 ℃，碱液初始体积 15 mL</text>
        <path d="M346 100 V282 H611" stroke="var(--text)" fill="none" stroke-width="1.8"/>
        <text class="ts" x="310" y="98">pH</text>
        {''.join(f'<text x="332" y="{286-13*i}" class="ts" text-anchor="end">{i}</text>' for i in (0,7,14))}
        {''.join(f'<text x="{346+8.5*i}" y="302" text-anchor="middle" class="ts">{i}</text>' for i in (0,5,10,15,20,25,30))}
        <path d="M346 191 H601 M473.5 191 V282" fill="none" stroke="var(--ok)" stroke-dasharray="4 3"/>
        <path d="" id="ab-curve" stroke="var(--accent)" stroke-width="2.8" fill="none"/>
        <line id="ab-cur" x1="346" x2="346" y1="100" y2="282" stroke="var(--text)" stroke-dasharray="4 3"/>
        <circle id="ab-dot" cx="346" cy="126" r="6" fill="var(--info)" stroke-width="2" stroke="var(--surface)"/>
        <text class="ts" x="473" y="327" text-anchor="middle">滴加稀盐酸的体积 / mL</text>
        <text class="th" id="ab-solutes" x="460" y="364" text-anchor="middle"></text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>两图是独立实验。左图用常见浓度的溶液，按反应比例混合。右图始终在 25 ℃，盐酸和氢氧化钠溶液浓度均为 0.010 mol/L，假设体积可加。</figcaption>
  <ol class="ve-cap">
    <li>氢氧化铜呈蓝色，氢氧化铁呈红褐色，硫酸钡呈白色。仅凭白色不能确定沉淀的成分，还要结合反应物和检验结果。</li>
    <li>硝酸钾与氯化钠溶液混合时，不能生成沉淀、气体或水等，不发生复分解反应。无明显现象并不能普遍证明没有发生化学反应。</li>
    <li>右图中酸碱恰好中和时溶质为氯化钠，pH 为 7。此前有氢氧化钠剩余，此后盐酸过量。其他酸和碱反应时的 pH 需结合生成的盐判断。</li>
  </ol>
</figure>
<div class="readout" aria-live="polite">
  <span id="ab-out" class="pill"></span>
  <span class="pill">实验二  HCl + NaOH → NaCl + H₂O</span>
</div>"""
    js = (
        "(function(){"
        + _JS_SEG_HELPER
        + f"const pair0='{pair}',v0={drop_v};"
        + """
        const el=id=>document.getElementById('ab-'+id);
        const slider=document.getElementById('ab-v');
        const cases={
            'CuSO4+NaOH':['CuSO₄ 和 NaOH','#247abc','蓝色氢氧化铜沉淀','能溶于稀盐酸','CuSO₄ + 2NaOH → Cu(OH)₂↓ + Na₂SO₄'],
            'FeCl3+NaOH':['FeCl₃ 和 NaOH','#994525','红褐色氢氧化铁沉淀','能溶于稀盐酸','FeCl₃ + 3NaOH → Fe(OH)₃↓ + 3NaCl'],
            'BaCl2+H2SO4':['BaCl₂ 和 H₂SO₄','#fdfdfd','白色硫酸钡沉淀','不溶于稀硝酸','BaCl₂ + H₂SO₄ → BaSO₄↓ + 2HCl'],
            'KNO3+NaCl':['KNO₃ 和 NaCl','','无沉淀','溶液仍澄清','不发生复分解反应']
        };
        const x=v=>346+8.5*v,y=p=>282-13*p;
        // Solve [H+] − Kw/[H+] = (nHCl − nNaOH) / V, including at equivalence.
        const pH=v=>7-Math.asinh(.01*(v-15)/(v+15)/2e-7)/Math.LN10;
        const samples=Array.from({length:301},(_,i)=>i/10);
        for(const d of [.01,.001,.0001,.00001])samples.push(15-d,15+d);
        samples.sort((a,b)=>a-b);
        el('curve').setAttribute('d','M'+samples.map(v=>x(v).toFixed(4)+' '+y(pH(v)).toFixed(3)).join(' L'));
        function update(){
            const [name,color,obs,extra,equation]=cases[_gs('ab-pair',pair0)];
            el('color').textContent=el('k-rxn').textContent=obs;
            el('precip').setAttribute('fill',color||'none');
            el('precip').style.display=color?'inline':'none';
            el('pair-t').textContent=name;el('test').textContent=extra;
            el('out').textContent='实验一  '+equation;
            const v=+slider.value,p=pH(v);
            el('vv').textContent=el('k-v').textContent=v+' mL';
            el('k-ph').textContent='pH ≈ '+p.toFixed(2)+(v<15?'，碱性':v===15?'，中性':'，酸性');
            el('solutes').textContent='溶质  '+(v===0?'NaOH':v<15?'NaCl、NaOH':v===15?'NaCl':'NaCl、HCl');
            el('cur').setAttribute('x1',x(v));el('cur').setAttribute('x2',x(v));
            el('dot').setAttribute('cx',x(v));el('dot').setAttribute('cy',y(p));
        }
        _bs('ab-pair',update);
        slider.addEventListener('input',update);
        document.getElementById('ab-reset').addEventListener('click',()=>{_ss('ab-pair',pair0);slider.value=String(v0);update();});
        update();
        })();
        """
    )
    return _doc(
        register="instrument",
        title="沉淀反应与酸碱中和",
        subtitle="左侧选择混合的两种溶液，右侧单独调节中和实验的加酸量。",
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
        [("Zn", "锌 Zn"), ("Fe", "铁 Fe")],
        added_metal,
    )
    body = f"""<section class="ctrl-bar">
  {seg_m}
  {_slider("mr-z","加入金属的质量","mr-zv",f"第 {mass_step} 档",1,5,mass_step,"改变加入混合盐溶液的金属质量")}
  <button type="button" id="mr-acid" aria-pressed="false">换成足量稀盐酸</button>
  <button type="button" id="mr-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <span class="lk-kpi" id="mr-k-m"></span>
  <span class="lk-kpi" id="mr-k-z"></span>
  <span class="lk-kpi" id="mr-k-s"></span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="金属加入混合盐溶液或足量稀盐酸时的产物质量">
      <title>置换出的银、铜或氢气的质量</title>
      <desc>横轴是投入金属质量，纵轴是产物质量。选择混合盐时，实线表示银，虚线表示铜。右侧列出过滤后的物质。</desc>
      {_defs_4layer("mr")}
      <rect width="640" height="400" rx="10" fill="var(--surface)" stroke="var(--border)"/>
      <g data-s="1">
        <text class="th" x="320" y="38" text-anchor="middle" id="mr-heading"></text>
        <text class="ts" x="35" y="78">产物质量 / g</text>
        <path d="M72 92 V299 H369" fill="none" stroke="var(--text)" stroke-width="2"/>
        <text class="ts" x="65" y="317" text-anchor="end">0</text>
        <text class="ts" x="210" y="345" text-anchor="middle">投入金属质量 / g</text>
        {''.join(f'<text class="ts" x="{72+56*i}" y="317" text-anchor="middle" id="mr-x{i}"></text>' for i in range(1,6))}
        <line id="mr-grid1" x1="72" y1="111" x2="352" y2="111" stroke="var(--border-bright)" stroke-dasharray="3 3"/>
        <line id="mr-grid2" x1="72" y1="243" x2="352" y2="243" stroke="var(--border-bright)" stroke-dasharray="3 3"/>
        <text class="ts" x="61" y="115" text-anchor="end" id="mr-y1"></text>
        <text class="ts" x="61" y="247" text-anchor="end" id="mr-y2"></text>
        <path id="mr-first" stroke="var(--info)" stroke-width="3" fill="none" d=""/>
        <path id="mr-cu" stroke="var(--accent)" stroke-width="3" stroke-dasharray="6 3" fill="none" d=""/>
        <line id="mr-cur" x1="240" x2="240" y1="92" y2="299" stroke="var(--text)" stroke-dasharray="3 3"/>
        <circle id="mr-dot1" cx="240" cy="111" r="5" stroke="var(--surface)" fill="var(--info)"/>
        <circle id="mr-dot2" cx="240" cy="299" r="5" stroke="var(--surface)" fill="var(--accent)"/>
      </g>
      <g data-s="2">
        <rect x="392" y="78" width="218" height="260" rx="7" fill="url(#mr-g-info)" stroke="var(--border)"/>
        <text class="th" id="mr-status" x="501" y="115" text-anchor="middle"></text>
        <path d="M412 134 H590 M412 234 H590" stroke="var(--border-bright)"/>
        <text class="ts" id="mr-first-lbl" x="501" y="170" text-anchor="middle"></text>
        <text class="th" id="mr-first-val" x="501" y="209" text-anchor="middle"></text>
        <text class="ts" id="mr-next-lbl" x="501" y="268" text-anchor="middle"></text>
        <text class="th" id="mr-next-val" x="501" y="307" text-anchor="middle"></text>
      </g>
      <text class="ts" id="mr-note" x="320" y="380" text-anchor="middle" data-s="3"></text>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span><span id="mr-problem"></span> 相对原子质量取 H 1、N 14、O 16、Fe 56、Cu 64、Zn 65、Ag 108。</figcaption>
  <ol class="ve-cap">
    <li>按初中置换反应模型，锌和铁均生成二价盐，忽略副反应和亚铁离子的进一步氧化。先算银离子消耗的金属量，再算铜离子消耗的金属量。</li>
    <li>银离子尚有剩余时，即使生成了铜，铜也能与硝酸银溶液继续反应。两种盐恰好都反应完时，滤渣中还没有过量的锌或铁。</li>
    <li>钾、钙、钠等活泼金属加入常见盐的水溶液时先与水反应，不能机械套用置换顺序。等质量的锌和铁分别与足量稀盐酸反应，要按方程式比较产氢量。</li>
  </ol>
</figure>
<div class="readout"><span class="pill" id="mr-out"></span></div>"""
    js = (
        "(function(){"
        + _JS_SEG_HELPER
        + f"const m0='{added_metal}',s0={mass_step};"
        + """
        const el=id=>document.getElementById('mr-'+id);
        const copperPath=document.getElementById('mr-cu');
        const slider=document.getElementById('mr-z'),toggle=document.getElementById('mr-acid');
        let acid=false;
        const fmt=m=>String(+m.toFixed(4));
        function update(){
            const metal=_gs('mr-m',m0),z=+slider.value,ar=metal==='Zn'?65:56;
            const unit=(acid?56:ar)/200,m=unit*z,h=2*m/ar,ion=metal+'²⁺',x=72+56*z;
            const ag=1.08*Math.min(z,2),cu=.32*Math.min(2,Math.max(z-2,0));
            const residue=z<3?'Ag':z<5?'Ag、Cu':'Ag、Cu、'+metal;
            const solution=[ion,...(z===1?['Ag⁺']:[]),...(z<=3?['Cu²⁺']:[])].join('、');
            const status=['银离子仍有剩余','银离子恰好耗尽','已析出部分铜','铜离子恰好耗尽','投入金属有剩余'][z-1];
            const y=v=>299-188*v/(acid ? .05:2.16);
            el('zv').textContent=fmt(m)+' g';
            slider.setAttribute('aria-valuetext',fmt(m)+' g');
            toggle.textContent=acid?'换成混合盐溶液':'换成足量稀盐酸';
            toggle.setAttribute('aria-pressed',String(acid));
            el('heading').textContent=acid?'金属与足量稀盐酸反应':'硝酸银与硝酸铜的混合溶液';
            el('k-m').textContent='投入 '+metal+' '+fmt(m)+' g';
            el('k-z').textContent=acid?'生成 H₂ '+fmt(h)+' g':'析出 Ag '+fmt(ag)+' g，Cu '+fmt(cu)+' g';
            el('k-s').textContent=acid?'稀盐酸足量':status;
            el('problem').textContent=acid?'金属完全反应。每档对应 0.28 g 金属，保持档位不变即可比较相同质量的锌和铁。':
                '溶液中原有 3.40 g 硝酸银和 1.88 g 硝酸铜。投入金属，充分反应后过滤。';
            for(let i=1;i<=5;i++)el('x'+i).textContent=fmt(unit*i);
            el('y1').textContent=acid?'0.05':'2.16';
            el('y2').textContent=acid?'0.02':'0.64';
            const lower=y(acid ? .02:.64);
            el('grid2').setAttribute('y1',lower);el('grid2').setAttribute('y2',lower);el('y2').setAttribute('y',lower+4);
            document.getElementById('mr-first').setAttribute('d',acid?'M72 299 L352 '+y(10*unit/ar):'M72 299 L184 111 H352');
            copperPath.setAttribute('d','M72 299 H184 L296 '+y(.64)+' H352');
            copperPath.style.display=el('dot2').style.display=acid?'none':'inline';
            el('cur').setAttribute('x1',x);el('cur').setAttribute('x2',x);
            el('dot1').setAttribute('cx',x);el('dot1').setAttribute('cy',y(acid?h:ag));
            el('dot2').setAttribute('cx',x);el('dot2').setAttribute('cy',acid?299:y(cu));
            el('status').textContent=acid?'金属完全消耗':status;
            el('first-lbl').textContent=acid?'剩余溶液的溶质':'滤液中的金属离子';
            el('first-val').textContent=acid?metal+'Cl₂、HCl':solution;
            el('next-lbl').textContent=acid?'每 1 g 金属产生氢气':'滤渣中的金属';
            el('next-val').textContent=acid?'约 '+fmt(2/ar)+' g':residue;
            el('note').textContent=acid?'斜率表示单位质量金属的产氢量':'实线为银，虚线为铜';
            el('out').textContent=acid?metal+' + 2HCl → '+metal+'Cl₂ + H₂↑':
                '剩余投入金属 '+fmt(Math.max(0,m-ar/50))+' g，滤渣总质量 '+fmt(ag+cu+Math.max(0,m-ar/50))+' g。';
        }
        _bs('mr-m',update);
        slider.addEventListener('input',update);
        toggle.addEventListener('click',()=>{acid=!acid;update();});
        document.getElementById('mr-reset').addEventListener('click',()=>{_ss('mr-m',m0);slider.value=String(s0);acid=false;update();});
        update();
        })();
        """
    )
    return _doc(
        register="instrument",
        title="金属与混合盐溶液、稀盐酸的反应",
        subtitle="改变锌或铁的投入量，查明反应后留在溶液里和滤渣中的物质。",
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
  {_seg_group_extra("jca-mode", "选择微观粒子与化合价模式", [("atom", "1-20 号原子结构"), ("ion", "离子形成"), ("cross", "化合价十字交叉")], mode)}
  <div id="jca-atom-tool">{_slider("jca-z", "核电荷数 <i>Z</i>", "jca-zv", str(z_v), 1, 20, z_v, "选择 1 到 20 号元素质子数 Z")}</div>
  <div id="jca-pair-tool">{_slider("jca-pair", "元素组合", "jca-pv", str(pair_v), 1, 4, pair_v, "切换典型化合物十字交叉组合")}</div>
  <button type="button" id="jca-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="readout lk-kpi-bar" aria-live="polite">
  <span class="pill lk-kpi" id="jca-k1"></span>
  <span class="pill lk-kpi" id="jca-k2"></span>
  <span class="pill lk-kpi" id="jca-k3"></span>
  <span class="pill lk-kpi" id="jca-k4"></span>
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
        <rect x="30" y="94" width="220" height="198" rx="8" fill="url(#jca-wash-a)" stroke="var(--accent)"/>
        <rect x="350" y="94" width="220" height="198" rx="8" fill="url(#jca-wash-i)" stroke="var(--info)"/>
        <path d="M258 197 H342" stroke="var(--accent)" stroke-width="2.6" marker-end="url(#jca-ah-a)"/>
        <text id="jca-transfer" class="th" x="300" y="181" text-anchor="middle"></text>
        {''.join(f'<text class="th" id="jca-{side}{i}" x="{x}" y="{132+43*i}" text-anchor="middle"></text>' for x,side in ((140,'donor'),(460,'accept')) for i in range(4))}
        <text class="th" id="jca-ires" x="300" y="350" text-anchor="middle"></text>
        <text class="ts" x="300" y="398" text-anchor="middle">按一个化学式单位计数</text>
      </g>
      <g id="jca-cross-g" data-s="3" style="display:none">
        <rect x="86" y="88" width="428" height="270" rx="12" fill="var(--surface)" stroke="var(--border-bright)" stroke-width="1.4"/>
        <text class="t" id="jca-cL" x="200" y="176" text-anchor="middle">Al (+3)</text>
        <text class="t" id="jca-cR" x="400" y="176" text-anchor="middle">O (-2)</text>
        <line x1="216" y1="192" x2="384" y2="274" stroke="var(--accent)" stroke-width="2.4" marker-end="url(#jca-ah-a)"/>
        <line x1="384" y1="192" x2="216" y2="274" stroke="var(--info)" stroke-width="2.4" marker-end="url(#jca-ah-i)"/>
        <text class="th" id="jca-index1" x="200" y="289" text-anchor="middle"></text>
        <text class="th" id="jca-index2" x="400" y="289" text-anchor="middle"></text>
        <text class="th" id="jca-cF" x="300" y="334" text-anchor="middle"></text>
        <text class="ts" id="jca-sum" x="300" y="395" text-anchor="middle"></text>
      </g>
      <text class="th lk-halo" id="jca-top" x="300" y="36" text-anchor="middle">1-20 号原子核外电子排布</text>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>原子的化学性质与最外层电子数关系密切。形成离子时质子数不变，失去电子带正电，得到电子带负电。</figcaption>
  <ol class="ve-cap">
    <li>这里画的是前 20 号元素的基态原子。圆点用于数电子，圆圈只示意电子层。氦的第一层有 2 个电子，氖、氩的最外层有 8 个电子，结构相对稳定。</li>
    <li>离子形成图只按原子得失电子数记账。阴、阳离子间的静电作用形成离子键，晶体中各离子的个数比由电荷守恒确定。</li>
    <li>写这些离子化合物的化学式时，将正负化合价的绝对值约简后交叉作下标，1 省略不写。最后用各元素化合价的代数和为零来检查。</li>
  </ol>
</figure>"""
    js = (
        "(function(){"
        + _JS_SEG_HELPER
        + f"const m0='{mode}',z0={z_v},p0={pair_v};"
        + """
        const el=id=>document.getElementById('jca-'+id);
        const sz=document.getElementById('jca-z'),sp=document.getElementById('jca-pair'),dots=el('dots');
        const elements=['','H 氢','He 氦','Li 锂','Be 铍','B 硼','C 碳','N 氮','O 氧','F 氟','Ne 氖','Na 钠','Mg 镁','Al 铝','Si 硅','P 磷','S 硫','Cl 氯','Ar 氩','K 钾','Ca 钙'];
        const pairs=[
            ['Na','Cl',1,1,'Na⁺','Cl⁻','NaCl'],
            ['Mg','O',2,2,'Mg²⁺','O²⁻','MgO'],
            ['Al','O',3,2,'Al³⁺','O²⁻','Al₂O₃'],
            ['Ca','Cl',2,1,'Ca²⁺','Cl⁻','CaCl₂']
        ];
        const radii=[56,92,128,160];
        const gcd=(a,b)=>b?gcd(b,a%b):a;
        function atom(z){
            let rest=z;
            const layers=[];
            for(const capacity of [2,8,8,2]){
                if(!rest)break;
                const count=Math.min(capacity,rest);layers.push(count);rest-=count;
            }
            const outer=layers.length-1,stable=[2,10,18].includes(z);
            el('nuc').textContent='+'+z;
            el('ring-ok').setAttribute('r',radii[outer]+12);
            el('ring-ok').style.display=stable?'inline':'none';
            radii.forEach((r,i)=>el('s'+(i+1)).style.display=i<=outer?'inline':'none');
            while(dots.firstChild)dots.removeChild(dots.firstChild);
            layers.forEach((n,i)=>{
                for(let e=0;e<n;e++){
                    const a=2*Math.PI*e/n-Math.PI/2;
                    const d=document.createElementNS(dots.namespaceURI,'circle');
                    d.setAttribute('cx',300+radii[i]*Math.cos(a));
                    d.setAttribute('cy',224+radii[i]*Math.sin(a));
                    d.setAttribute('r',i===outer?5:4);
                    d.setAttribute('fill',stable?'var(--ok)':i===outer?'var(--accent)':'var(--info)');
                    d.setAttribute('data-layer',i+1);
                    dots.appendChild(d);
                }
            });
            let note='常以共用电子对的方式成键';
            if(stable)note='稀有气体，结构相对稳定';
            else if([3,11,12,13,19,20].includes(z))note='在常见离子化合物中失去 '+layers[outer]+' 个电子';
            else if([8,9,16,17].includes(z))note='形成常见单原子阴离子时得到 '+(8-layers[outer])+' 个电子';
            else if(z===1)note='第一层最多容纳 2 个电子';
            else if(z===4)note='最外层是第二电子层';
            el('top').textContent='中性原子  '+elements[z]+'，核电荷数 '+z;
            return ['质子数 '+z,'各层电子数 '+layers.join('，'),'最外层 '+layers[outer]+' 个电子',note];
        }
        function compound(p,ion){
            const [a,b,va,vb,cat,an,formula]=pairs[p-1];
            const divisor=gcd(va,vb),na=vb/divisor,nb=va/divisor,total=na*va;
            const check='(+'+va+') × '+na+' + (−'+vb+') × '+nb+' = 0';
            const ratio=a+' 与 '+b+' 的个数比为 '+na+' : '+nb;
            el('top').textContent=ion?'原子得失电子示意':'由常见化合价写化学式';
            if(ion){
                const left=[na+' 个 '+a+' 原子','每个失去 '+va+' 个电子','形成 '+na+' 个 '+cat,'正电荷数共 '+total];
                const right=[nb+' 个 '+b+' 原子','每个得到 '+vb+' 个电子','形成 '+nb+' 个 '+an,'负电荷数共 '+total];
                left.forEach((text,i)=>{el('donor'+i).textContent=text;el('accept'+i).textContent=right[i];});
                el('transfer').textContent=total+'e⁻';
                el('ires').textContent=cat+' 与 '+an+' 的个数比为 '+na+' : '+nb;
                return [formula,'失电子数 '+total,'得电子数 '+total,'总电荷为零'];
            }
            el('cL').textContent=a+' (+'+va+')';el('cR').textContent=b+' (−'+vb+')';
            el('index1').textContent=na;el('index2').textContent=nb;
            el('cF').textContent=formula;el('sum').textContent=check;
            return [formula,ratio,divisor===1?'两数互质':'先同除以 '+divisor,check];
        }
        function update(){
            const mode=_gs('jca-mode',m0),z=+sz.value,p=+sp.value;
            if(mode!=='ion'){
                el('transfer').textContent=el('ires').textContent='';
                for(let i=0;i<4;i++)el('donor'+i).textContent=el('accept'+i).textContent='';
            }
            if(mode!=='cross')for(const id of ['cL','cR','index1','index2','cF','sum'])el(id).textContent='';
            if(mode!=='atom')el('nuc').textContent='';
            document.getElementById('jca-atom-tool').style.display=mode==='atom'?'block':'none';
            document.getElementById('jca-pair-tool').style.display=mode==='atom'?'none':'block';
            el('zv').textContent=z;el('pv').textContent=pairs[p-1].slice(0,2).join('、');
            ['atom','ion','cross'].forEach(k=>el(k+'-g').style.display=mode===k?'inline':'none');
            const values=mode==='atom'?atom(z):compound(p,mode==='ion');
            values.forEach((s,i)=>el('k'+(i+1)).textContent=s);
        }
        _bs('jca-mode',update);
        [sz,sp].forEach(s=>s.addEventListener('input',update));
        document.getElementById('jca-reset').addEventListener('click',()=>{
            _ss('jca-mode',m0);sz.value=String(z0);sp.value=String(p0);update();
        });
        update();
        })();
        """
    )
    return doc_fn(
        register="paper",
        title="原子结构、离子形成与化合价",
        subtitle="选择一种元素看原子结构，再比较四组离子得失电子和化学式下标的关系。",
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
  {_seg_group_extra("jcc-mode", "选择燃烧与碳转化主题", [("fire", "燃烧条件"), ("carbon", "碳的转化"), ("o2", "测氧与误差")], mode)}
  <div id="jcc-thermal">{_slider("jcc-temp","样品温度","jcc-tv",f"{temp_v} ℃",20,300,temp_v,"调节模型中样品的温度")}</div>
  <div id="jcc-atmosphere">{_slider("jcc-o2","氧气体积分数","jcc-ov",f"{o2_v}%",0,25,o2_v,"选择气体样本的氧气体积分数")}</div>
  <div id="jcc-material">{_slider("jcc-fuel","<span id='jcc-mat'>可燃物</span>","jcc-fv","有" if fuel_v else "无",0,1,fuel_v,"改变可燃物有无或耗氧剂用量")}</div>
  <button type="button" id="jcc-cool" aria-pressed="true">已冷却到初温</button>
  <button type="button" id="jcc-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="readout lk-kpi-bar" aria-live="polite">
  <span class="pill lk-kpi" id="jcc-k1"></span>
  <span class="pill lk-kpi" id="jcc-k2"></span>
  <span class="pill lk-kpi" id="jcc-k3"></span>
  <span class="pill lk-kpi" id="jcc-k4"></span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="燃烧条件对照、碳元素转化和耗氧法测氧">
      <title>燃烧条件、含碳物质转化和氧气含量测定</title>
      <desc>三个视图分别比较燃烧条件、追踪含碳物质的变化以及分析气体体积的减少量。</desc>
      {_defs_4layer_extra("jcc",640,400)}
      <rect width="640" height="400" rx="10" fill="var(--surface)" stroke="var(--border)"/>
      <text class="th" id="jcc-top" x="320" y="37" text-anchor="middle"></text>
      <g id="jcc-fire-g" data-s="1">
        <rect x="50" y="74" width="540" height="224" rx="10" fill="url(#jcc-wash-i)"/>
        <path d="M84 214 H556" stroke="var(--text)" stroke-width="5"/>
        <g id="jcc-samples">
          <circle cx="188" cy="198" r="13" fill="var(--surface)" stroke="var(--border-bright)" stroke-width="2"/>
          <circle cx="452" cy="198" r="13" fill="var(--accent)" stroke="var(--border-bright)"/>
          <path id="jcc-fl-w" d="M188 102 Q156 157 188 180 Q220 157 188 102 Z" fill="url(#jcc-wash-a)" stroke="var(--accent)" stroke-width="2"/>
          <path id="jcc-fl-r" d="M452 102 Q420 157 452 180 Q484 157 452 102 Z" fill="url(#jcc-wash-a)" stroke="var(--accent)" stroke-width="2"/>
        </g>
        <text x="188" y="249" class="th" text-anchor="middle">样品甲</text>
        <text x="452" y="249" class="th" text-anchor="middle">样品乙</text>
        <text x="188" y="279" class="ts" text-anchor="middle">题设空气中着火点 40 ℃</text>
        <text x="452" y="279" class="ts" text-anchor="middle">题设空气中着火点 240 ℃</text>
        <text id="jcc-fmsg" class="th" x="320" y="349" text-anchor="middle"></text>
      </g>
      <g id="jcc-carb-g" data-s="2" style="display:none">
        <rect x="68" y="79" width="118" height="62" rx="8" fill="url(#jcc-wash-i)" stroke="var(--info)"/>
        <rect x="442" y="79" width="130" height="62" rx="8" fill="url(#jcc-wash-a)" stroke="var(--accent)"/>
        <rect x="442" y="266" width="130" height="62" rx="8" fill="url(#jcc-wash-o)" stroke="var(--ok)"/>
        <rect x="68" y="266" width="118" height="62" rx="8" fill="var(--bg)" stroke="var(--border-bright)"/>
        <text class="th" x="127" y="115" text-anchor="middle">碳 C</text>
        <text class="th" x="507" y="115" text-anchor="middle">一氧化碳 CO</text>
        <text class="th" x="507" y="302" text-anchor="middle">二氧化碳 CO₂</text>
        <text class="th" x="127" y="302" text-anchor="middle">碳酸钙 CaCO₃</text>
        <path d="M190 110 H436" stroke="var(--accent)" stroke-width="2" marker-end="url(#jcc-ah-a)"/>
        <path d="M507 146 V260" stroke="var(--ok)" stroke-width="2" marker-end="url(#jcc-ah-o)"/>
        <path d="M437 279 H192" stroke="var(--info)" stroke-width="2" marker-end="url(#jcc-ah-i)"/>
        <path d="M192 316 H437" stroke="var(--accent)" stroke-width="2" marker-end="url(#jcc-ah-a)"/>
        <path d="M188 145 L437 255" stroke="var(--ok)" stroke-width="2" stroke-dasharray="5 3" marker-end="url(#jcc-ah-o)"/>
        <text class="ts" x="314" y="96" text-anchor="middle">氧气不足时燃烧</text>
        <text class="ts lk-halo" x="314" y="204" text-anchor="middle">在氧气中充分燃烧</text>
        <text class="ts" x="520" y="202">在氧气中燃烧</text>
        <text class="ts" x="314" y="266" text-anchor="middle">通入足量澄清石灰水</text>
        <text class="ts" x="314" y="341" text-anchor="middle">高温分解</text>
      </g>
      <g id="jcc-o2-g" data-s="3" style="display:none">
        <rect x="93" y="72" width="190" height="251" fill="url(#jcc-wash-i)" stroke="var(--text)" stroke-width="2"/>
        <rect id="jcc-water" x="94" y="271" width="188" height="51" fill="var(--info)" fill-opacity="0.53"/>
        <path d="M83 72 H294 M83 272 H294 M83 322 H294" fill="none" stroke="var(--text)" stroke-dasharray="4 3"/>
        <text class="ts" x="75" y="76" text-anchor="end">100</text>
        <text class="ts" x="75" y="276" text-anchor="end">20</text>
        <text class="ts" x="75" y="326" text-anchor="end">0</text>
        <text class="ts" x="188" y="351" text-anchor="middle">体积 / mL</text>
        <text class="th" x="188" y="170" text-anchor="middle">剩余气体</text>
        <text class="th" x="451" y="107" text-anchor="middle">初始总体积 100 mL</text>
        <text class="th" id="jcc-o2-theory" x="451" y="166" text-anchor="middle"></text>
        <text class="th" id="jcc-o2-res" x="451" y="227" text-anchor="middle"></text>
        <text class="ts" id="jcc-o2-note" x="451" y="287" text-anchor="middle"></text>
        <text class="ts" x="451" y="343" text-anchor="middle">蓝色为同温同压下的进水量</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span><span id="jcc-detail"></span></figcaption>
  <ol class="ve-cap">
    <li>讨论通常在空气中的燃烧，需要可燃物、与氧气接触、温度达到着火点。用水冷却可使温度降到着火点以下。教材中对比水下和铜片上的白磷，是为考察接触氧气的条件。</li>
    <li>箭头只追踪碳元素的去向。二氧化碳通入足量澄清石灰水会产生白色沉淀。若继续通入过量二氧化碳，沉淀还可能溶解。</li>
    <li>测氧的前提是装置气密性良好，耗氧剂足量，产物不占气体体积，恢复初温和初压后读数。若其他条件不变，耗氧不完全或未充分冷却均可能使结果偏小。</li>
  </ol>
</figure>"""
    js = (
        "(function(){"
        + _JS_SEG_HELPER
        + f"const m0='{mode}',t0={temp_v},o0={o2_v},f0={fuel_v};"
        + """
        const el=id=>document.getElementById('jcc-'+id);
        const t=document.getElementById('jcc-temp'),o=document.getElementById('jcc-o2'),f=document.getElementById('jcc-fuel'),cool=document.getElementById('jcc-cool');
        let cooled=true;
        function update(){
            const mode=_gs('jcc-mode',m0),temp=+t.value,oxygen=+o.value,material=+f.value===1;
            const fire=mode==='fire',carbon=mode==='carbon';
            document.getElementById('jcc-thermal').style.display=fire?'block':'none';
            document.getElementById('jcc-atmosphere').style.display=document.getElementById('jcc-material').style.display=carbon?'none':'block';
            cool.style.display=mode==='o2'?'inline-flex':'none';
            cool.setAttribute('aria-pressed',String(cooled));
            cool.textContent=cooled?'已冷却到初温':'尚未冷却';
            el('tv').textContent=temp+' ℃';el('ov').textContent=oxygen+'%';
            el('mat').textContent=fire?'可燃物':'耗氧剂';
            el('fv').textContent=fire?(material?'有':'无'):(material?'足量':'限量');
            for(const [id,name] of [['fire','fire'],['carb','carbon'],['o2','o2']])
                el(id+'-g').style.display=mode===name?'inline':'none';
            let kpis;
            if(!fire)el('fmsg').textContent='';
            if(mode!=='o2')el('o2-theory').textContent=el('o2-res').textContent=el('o2-note').textContent='';
            if(fire){
                el('top').textContent='同样条件下比较两种假想可燃物';
                const air=oxygen===21,burn=material&&air;
                el('samples').style.display=material?'inline':'none';
                el('fl-w').style.display=burn&&temp>=40?'inline':'none';
                el('fl-r').style.display=burn&&temp>=240?'inline':'none';
                const status=!material?'无可燃物':oxygen===0?'无氧气，不能燃烧':
                    !air?'非空气组成，条件不足以判定':temp<40?'两者均未达到着火点':
                    temp<240?'只有甲达到着火点':'两者均达到着火点';
                el('fmsg').textContent=status;
                kpis=[temp+' ℃','氧气占 '+oxygen+'%',material?'有可燃物':'无可燃物',status];
                el('detail').textContent='本题仅给出氧气体积分数为 21% 时的着火点。其他非零含氧量下不推定通用燃烧门槛，可调回 21% 作对照。';
            }else if(carbon){
                el('top').textContent='碳、两种氧化物和碳酸钙之间的转化';
                kpis=['碳是单质','CO 有毒','CO₂ 一般不支持燃烧','碳酸钙是盐'];
                el('detail').textContent='CO₂ + Ca(OH)₂ → CaCO₃↓ + H₂O。石灰石的主要成分是碳酸钙。CaCO₃ —高温→ CaO + CO₂↑。';
            }else{
                const removed=Math.min(oxygen,material?100:10),residual=oxygen-removed;
                el('top').textContent='用体积减少量测定样品中的氧气';
                const h=removed*2.5;
                el('water').setAttribute('height',h);el('water').setAttribute('y',322-h);
                el('o2-theory').textContent='样品含氧气 '+oxygen+' mL';
                el('o2-res').textContent='冷却后进水 '+removed+' mL';
                const note=!cooled?'恢复初温后再读数':residual?'仍有氧气，测定结果偏小':'耗氧完全，结果等于给定值';
                el('o2-note').textContent=note;
                kpis=['样品氧含量 '+oxygen+'%',material?'耗氧剂足量':'最多消耗 10 mL 氧气',
                    cooled?'测得 '+removed+'%':'暂不读数',note];
                el('detail').textContent='按 100 mL 气体样本计算。限量档最多消耗 10 mL 氧气。蓝色只画恢复初温和初压后的进水量。图中的 20 mL 刻度供空气样本作近似比较。';
            }
            kpis.forEach((text,i)=>el('k'+(i+1)).textContent=text);
        }
        _bs('jcc-mode',update);
        [t,o,f].forEach(s=>s.addEventListener('input',update));
        cool.addEventListener('click',()=>{cooled=!cooled;update();});
        document.getElementById('jcc-reset').addEventListener('click',()=>{
            _ss('jcc-mode',m0);t.value=String(t0);o.value=String(o0);f.value=String(f0);cooled=true;update();
        });
        update();
        })();
        """
    )
    return doc_fn(
        register="paper",
        title="燃烧条件、碳的转化与测氧误差",
        subtitle="改变一个条件，观察燃烧判断或测氧读数怎样变化。",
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
  {_seg_group_extra("jcs-mode", "选择分离除杂与推断模式", [("filter", "粗盐去泥沙"), ("purify", "选择除杂试剂"), ("infer", "转化推断")], mode)}
  <div id="jcs-step-control">{_slider("jcs-step", "流程步骤", "jcs-sv", str(step_v), 1, 4, step_v, "分步推进分离或框图推断流程")}</div>
  <div id="jcs-plan-control">{_slider("jcs-reag", "除杂试剂方案", "jcs-rv", f"方案 {reagent_v}", 1, 3, reagent_v, "切换待检验除杂试剂组合")}</div>
  <button type="button" id="jcs-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="readout lk-kpi-bar" aria-live="polite">
  <span class="pill lk-kpi" id="jcs-k1"></span>
  <span class="pill lk-kpi" id="jcs-k2"></span>
  <span class="pill lk-kpi" id="jcs-k3"></span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="过滤蒸发装置、除杂三原则校验灯与框图特征沉淀推断">
      <title>粗盐提纯过滤蒸发、除杂三原则实时校验与框图推断流程</title>
      <desc>演示过滤一贴二低三靠、除杂试剂不增不减易分校验及特征沉淀颜色突破口推断</desc>
      {_defs_4layer_extra("jcs", 640, 400)}
      <g id="jcs-flt-g" data-s="1" style="display:none">
        <g id="jcs-funnel">
          <path d="M78 94 L147 207 V271 L161 265 V207 L230 94" fill="none" stroke="var(--text)" stroke-width="2.2"/>
          <path d="M94 114 L154 209 L214 114 Z" fill="var(--surface)" stroke="var(--info)" stroke-width="1.6"/>
          <path d="M107 135 H201 L154 207 Z" fill="url(#jcs-wash-i)"/>
          <path d="M169 182 L154 208 L141 184 Z" fill="var(--accent)" opacity=".72"/>
          <path d="M58 69 L126 164" stroke="var(--accent)" stroke-width="3" stroke-linecap="round"/>
          <path d="M18 83 L47 57 L62 72 L57 96 L27 106" fill="none" stroke="var(--text)" stroke-width="2"/>
          <path d="M146 235 V313 H263 V235" fill="none" stroke="var(--text)" stroke-width="2.4"/>
          <path d="M148 286 H261 V311 H148 Z" fill="url(#jcs-wash-i)"/>
          <text class="ts" x="204" y="340" text-anchor="middle">漏斗下端紧靠烧杯内壁</text>
        </g>
        <g id="jcs-dish">
          <path d="M352 186 Q461 284 570 186 Z" fill="url(#jcs-wash-a)" stroke="var(--text)" stroke-width="2"/>
          <path d="M378 205 H544" stroke="var(--accent)" stroke-width="2" stroke-dasharray="4 3"/>
          <path d="M405 114 L478 227" stroke="var(--accent)" stroke-width="3" stroke-linecap="round"/>
          <path d="M395 169 Q382 159 395 142 M466 169 Q453 159 466 142 M528 169 Q515 159 528 142" fill="none" stroke="var(--info)" stroke-width="2"/>
          <text class="ts" x="461" y="267" text-anchor="middle">蒸发时用玻璃棒搅拌</text>
          <text class="ts" id="jcs-flttxt" x="461" y="313" text-anchor="middle"></text>
        </g>
      </g>
      <g id="jcs-pur-g" data-s="2">
        <rect x="34" y="86" width="172" height="82" rx="9" fill="url(#jcs-wash-i)" stroke="var(--info)"/>
        <text class="th" id="jcs-mix" x="120" y="132" text-anchor="middle"></text>
        <line x1="214" y1="127" x2="389" y2="127" stroke="var(--accent)" stroke-width="2.2" marker-end="url(#jcs-ah-a)"/>
        <text class="ts" id="jcs-rgt" x="302" y="108" text-anchor="middle"></text>
        <rect x="396" y="86" width="212" height="82" rx="9" fill="var(--surface)" stroke="var(--border-bright)"/>
        <text class="th" id="jcs-out" x="502" y="132" text-anchor="middle"></text>
        <rect id="jcs-p1" x="62" y="218" width="152" height="96" rx="10" fill="url(#jcs-wash-o)" stroke="var(--ok)" stroke-width="1.8"/>
        <rect id="jcs-p2" x="244" y="218" width="152" height="96" rx="10" fill="url(#jcs-wash-o)" stroke="var(--ok)" stroke-width="1.8"/>
        <rect id="jcs-p3" x="426" y="218" width="152" height="96" rx="10" fill="url(#jcs-wash-o)" stroke="var(--ok)" stroke-width="1.8"/>
        <text class="th lk-halo" x="138" y="254" text-anchor="middle">有无新杂质</text>
        <text class="ts lk-halo" fill="var(--text)" id="jcs-p1t" x="138" y="286" text-anchor="middle">合乎要求 ✓</text>
        <text class="th lk-halo" x="320" y="254" text-anchor="middle">目标物损失</text>
        <text class="ts lk-halo" fill="var(--text)" id="jcs-p2t" x="320" y="286" text-anchor="middle">合乎要求 ✓</text>
        <text class="th lk-halo" x="502" y="254" text-anchor="middle">能否分离</text>
        <text class="ts lk-halo" fill="var(--text)" id="jcs-p3t" x="502" y="286" text-anchor="middle">气体逸出 ✓</text>
      </g>
      <g id="jcs-infer-g" data-s="3" style="display:none">
        <rect id="jcs-n1" x="54" y="148" width="126" height="72" rx="10" fill="url(#jcs-wash-i)" stroke="var(--info)" stroke-width="2"/>
        <rect id="jcs-n2" x="256" y="148" width="126" height="72" rx="10" fill="url(#jcs-wash-a)" stroke="var(--accent)" stroke-width="2"/>
        <rect id="jcs-n3" x="458" y="148" width="126" height="72" rx="10" fill="url(#jcs-wash-o)" stroke="var(--ok)" stroke-width="2"/>
        <line x1="184" y1="184" x2="250" y2="184" stroke="var(--accent)" stroke-width="2.2" marker-end="url(#jcs-ah-a)"/>
        <line x1="386" y1="184" x2="452" y2="184" stroke="var(--ok)" stroke-width="2.2" marker-end="url(#jcs-ah-o)"/>
        <text class="ts" x="320" y="87" text-anchor="middle">候选溶液为硫酸铜、氯化铁和氯化钠</text>
        <text class="th" x="117" y="190" text-anchor="middle">蓝色溶液</text>
        <text class="ts" x="217" y="168" text-anchor="middle">加碱</text>
        <text class="th" x="319" y="190" text-anchor="middle">蓝色沉淀</text>
        <text class="ts" x="419" y="168" text-anchor="middle">加热</text>
        <text class="th" x="521" y="190" text-anchor="middle">黑色固体</text>
        <text class="th" id="jcs-itip" x="320" y="288" text-anchor="middle"></text>
        <text class="ts" x="320" y="346" text-anchor="middle">把推断结果代回每一步</text>
      </g>
      <text class="th" id="jcs-top" x="320" y="38" text-anchor="middle"></text>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span><span id="jcs-detail"></span></figcaption>
  <ol class="ve-cap">
    <li>过滤时滤纸紧贴漏斗内壁，滤纸边缘低于漏斗边缘，液面低于滤纸边缘。烧杯口靠玻璃棒，玻璃棒下端靠三层滤纸，漏斗下端靠接收烧杯内壁。</li>
    <li>除杂要检查目标物是否损失，原杂质能否去除，以及新生成的物质和过量试剂能否除去。只过滤不能除去溶液中的可溶性杂质。</li>
    <li>推断物质时，先用题目给出的候选范围筛选，再用反应物、生成物和全部实验现象检查。蓝色溶液未必是硫酸铜溶液。</li>
  </ol>
</figure>"""
    js = (
        "(function(){"
        + _JS_SEG_HELPER
        + f"const m0='{mode}',s0={step_v},r0={reagent_v};"
        + """
        const el=id=>document.getElementById('jcs-'+id);
        const step=document.getElementById('jcs-step'),plan=document.getElementById('jcs-reag');
        const filter=[
            ['称量、溶解','搅拌加快溶解','称量粗盐，加入适量水并搅拌。若食盐未完全溶解就过滤，未溶食盐会被当作滤渣除去，产率偏低。'],
            ['过滤','沿玻璃棒引流','过滤除去泥沙等难溶物。若滤液浑浊，检查滤纸是否破损、液面是否高过了滤纸边缘，并重新过滤。'],
            ['蒸发','出现较多固体时停止加热','用玻璃棒不断搅拌，避免局部温度过高造成液滴飞溅。出现较多固体时停止加热，利用余热蒸干。'],
            ['转移、称量','先冷却再称量','精盐产率为所得干燥精盐质量与实际使用的粗盐质量之比，通常用百分数表示。转移损失使结果偏低，混入泥沙或未干燥使结果偏高。']
        ];
        const inference=[
            ['先看候选范围','蓝色溶液对应硫酸铜','候选中只有硫酸铜溶液呈蓝色。若还允许氯化铜等其他铜盐，单凭颜色不能确定阴离子。'],
            ['加入氢氧化钠','蓝色沉淀是氢氧化铜','CuSO₄ + 2NaOH → Cu(OH)₂↓ + Na₂SO₄。可用沉淀的颜色与候选盐相互印证。'],
            ['加热蓝色沉淀','生成黑色氧化铜','Cu(OH)₂ —加热→ CuO + H₂O。加热时氢氧化铜分解，观察到固体颜色改变。'],
            ['检验推断','黑色氧化铜能与稀硫酸反应','CuO + H₂SO₄ → CuSO₄ + H₂O。黑色固体溶解，溶液变蓝，与起点一致。']
        ];
        const plans=[
            ['NaCl 中有 Na₂CO₃','恰好足量的稀盐酸','溶质为 NaCl',[true,true,true],['无新杂质','无损失','气体逸出'],
                'Na₂CO₃ + 2HCl → 2NaCl + CO₂↑ + H₂O。目标是得到氯化钠溶液，控制酸的用量以免多余的酸留在溶液中。'],
            ['NaCl 中有 Na₂CO₃','过量硝酸钡溶液','滤液仍含其他盐',[false,true,false],['引入硝酸盐','无损失','过滤只除沉淀'],
                'Na₂CO₃ + Ba(NO₃)₂ → BaCO₃↓ + 2NaNO₃。滤去碳酸钡后，硝酸钠和过量硝酸钡仍留在滤液中。'],
            ['CO₂ 中有 HCl','足量氢氧化钠溶液','二氧化碳也被吸收',[true,false,false],['未引入新气体','目标物被吸收','不能保留 CO₂'],
                '两种气体都会与氢氧化钠反应。若只需除去氯化氢，可用饱和碳酸氢钠溶液洗气。需要干燥气体时另行干燥。']
        ];
        function update(){
            const mode=_gs('jcs-mode',m0),i=+step.value-1,j=+plan.value-1;
            const pur=mode==='purify',flt=mode==='filter';
            document.getElementById('jcs-step-control').style.display=pur?'none':'block';
            document.getElementById('jcs-plan-control').style.display=pur?'block':'none';
            el('sv').textContent='第 '+(i+1)+' 步';el('rv').textContent='方案 '+(j+1);
            el('flt-g').style.display=flt?'inline':'none';
            el('pur-g').style.display=pur?'inline':'none';
            el('infer-g').style.display=mode==='infer'?'inline':'none';
            el('top').textContent=pur?'除杂方案比较':flt?'除去粗盐中的难溶性杂质':'根据连续现象推断物质';
            if(!pur)for(const id of ['mix','rgt','out','p1t','p2t','p3t'])el(id).textContent='';
            if(!flt)el('flttxt').textContent='';
            if(mode!=='infer')el('itip').textContent='';
            if(pur){
                const [mix,reagent,result,ok,notes,reason]=plans[j];
                el('mix').textContent=el('k1').textContent=mix;
                el('rgt').textContent=el('k2').textContent=reagent;
                el('out').textContent=result;el('detail').textContent=reason;
                el('k3').textContent=ok.every(v=>v)?'方案可行':'需要更换试剂';
                notes.forEach((note,k)=>{
                    const id='p'+(k+1);
                    el(id).setAttribute('fill',ok[k]?'url(#jcs-wash-o)':'url(#jcs-wash-r)');
                    el(id).setAttribute('stroke',ok[k]?'var(--ok)':'var(--risk)');
                    el(id+'t').textContent=note;
                });
            }else{
                const [action,summary,reason]=(flt?filter:inference)[i];
                el('k1').textContent='第 '+(i+1)+' 步';el('k2').textContent=action;el('k3').textContent=summary;
                el('detail').textContent=reason;
                if(flt){
                    el('flttxt').textContent=i<2?'':summary;
                    el('funnel').setAttribute('opacity',i<2?1:.52);
                    el('dish').setAttribute('opacity',i<2 ? .52:1);
                }else{
                    el('itip').textContent=summary;
                    for(let k=0;k<3;k++)el('n'+(k+1)).setAttribute('stroke-width',i===3||i===k?3:1.5);
                }
            }
        }
        _bs('jcs-mode',update);
        [step,plan].forEach(s=>s.addEventListener('input',update));
        document.getElementById('jcs-reset').addEventListener('click',()=>{
            _ss('jcs-mode',m0);step.value=String(s0);plan.value=String(r0);update();
        });
        update();
        })();
        """
    )
    return doc_fn(
        register="instrument",
        title="粗盐提纯、物质除杂与转化推断",
        subtitle="根据实验现象推断物质，检查除杂后哪些物质仍留在混合物中。",
        body_html=body,
        script_js=js,
    )
