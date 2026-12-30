"""High School Chemistry Kit v2 interactive template builders — Part B (5 templates)."""

from __future__ import annotations

from typing import Any

from ..shell import (
    _JS_SEG_HELPER,
    _defs_4layer,
    _doc,
    _safe_float,
    _safe_str,
    _seg_group,
)
from .h_chem_kit_text import bilingual


@bilingual("chem_gas_apparatus_chain_v1")
def _build_chem_gas_apparatus_chain(params: dict[str, Any]) -> str:
    gas = _safe_str(params.get("gas"), "Cl2")
    if gas not in ("Cl2", "NH3", "SO2", "NO", "C2H4", "CO2"):
        gas = "Cl2"
    order = _safe_str(params.get("order"), "purify_first")
    if order not in ("purify_first", "dry_first"):
        order = "purify_first"
    tube = _safe_str(params.get("tube"), "long_in")
    if tube not in ("long_in", "short_in"):
        tube = "long_in"
    dryer = _safe_str(params.get("dryer"), "H2SO4")
    if dryer not in ("H2SO4", "CaCl2", "soda_lime"):
        dryer = "H2SO4"
    tail = _safe_str(params.get("tail"), "funnel")
    if tail not in ("funnel", "direct"):
        tail = "funnel"
    seg_gas = _seg_group(
        "gc-gas",
        "选择制备气体",
        [
            ("Cl2", "Cl₂"),
            ("NH3", "NH₃"),
            ("SO2", "SO₂"),
            ("NO", "NO"),
            ("C2H4", "C₂H₄"),
            ("CO2", "CO₂"),
        ],
        gas,
    )
    seg_order = _seg_group(
        "gc-order",
        "选择除杂与干燥先后顺序",
        [("purify_first", "先除杂后干燥"), ("dry_first", "先干燥后除杂")],
        order,
    )
    seg_dryer = _seg_group(
        "gc-dryer",
        "选择干燥剂种类",
        [("H2SO4", "浓硫酸"), ("CaCl2", "无水 CaCl₂"), ("soda_lime", "碱石灰")],
        dryer,
    )
    seg_tube = _seg_group(
        "gc-tube", "选择洗气瓶导管长短", [("long_in", "长进短出"), ("short_in", "短进长出")], tube
    )
    seg_tail = _seg_group(
        "gc-tail", "选择尾气处理方式", [("funnel", "防倒吸"), ("direct", "仅直接插液")], tail
    )
    body = f"""<section class="ctrl-bar">
  {seg_gas}
  <div id="gc-order-line">净化顺序 {seg_order}</div>
  <div>干燥剂 {seg_dryer}</div>
  <div id="gc-tube-line">洗气瓶 {seg_tube}</div>
  <div>尾气处理 {seg_tail}</div>
  <button type="button" id="gc-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <div class="lk-kpi"><span>目标气体</span><strong id="gc-k-g">{gas}</strong></div>
  <div class="lk-kpi"><span>收集方法</span><strong id="gc-k-c">看气体性质</strong></div>
  <div class="lk-kpi"><span>方案辨析</span><strong id="gc-k-s">检查选项</strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="气体制备除杂干燥收集尾气五步装置链">
      <title>气体净化与收集的条件辨析</title>
      <desc>模拟发生、除杂、干燥、收集与尾气防倒吸装置连接并实时定位错误操作</desc>
      {_defs_4layer("gc")}
      <rect x="0" y="0" width="640" height="400" fill="url(#gc-dots)"></rect>
      <g data-s="1">
        <rect x="20" y="126" width="96" height="114" rx="10" fill="var(--surface,#fff)" stroke="var(--text)" stroke-width="2" filter="url(#gc-glow)"></rect>
        <text class="th lk-halo" x="68" y="172" text-anchor="middle">1 待净化</text>
        <text class="ts lk-halo" id="gc-s1" x="68" y="206" text-anchor="middle">Cl<tspan dy="0.25em" font-size="0.72em">2</tspan></text>
      </g>
      <line x1="116" y1="183" x2="142" y2="183" stroke="var(--accent)" stroke-width="2.6" marker-end="url(#gc-ah-acc)"></line>
      <g data-s="2">
        <rect id="gc-b2" x="142" y="126" width="102" height="114" rx="10" fill="url(#gc-g-info)" stroke="var(--accent)" stroke-width="2"></rect>
        <text class="th lk-halo" id="gc-t2" x="193" y="172" text-anchor="middle">2 除杂洗气</text>
        <text class="ts lk-halo" id="gc-s2" x="193" y="206" text-anchor="middle">长进短出</text>
      </g>
      <line x1="244" y1="183" x2="270" y2="183" stroke="var(--accent)" stroke-width="2.6" marker-end="url(#gc-ah-acc)"></line>
      <g data-s="2">
        <rect id="gc-b3" x="270" y="126" width="102" height="114" rx="10" fill="url(#gc-g-acc)" stroke="var(--accent)" stroke-width="2"></rect>
        <text class="th lk-halo" id="gc-t3" x="321" y="172" text-anchor="middle">3 干燥装置</text>
        <text class="ts lk-halo" id="gc-s3" x="321" y="206" text-anchor="middle">浓硫酸</text>
      </g>
      <line x1="372" y1="183" x2="398" y2="183" stroke="var(--accent)" stroke-width="2.6" marker-end="url(#gc-ah-acc)"></line>
      <g data-s="3">
        <rect x="398" y="126" width="98" height="114" rx="10" fill="var(--surface,#fff)" stroke="var(--text)" stroke-width="2"></rect>
        <text class="th lk-halo" x="447" y="172" text-anchor="middle">4 收集方法</text>
        <text class="ts lk-halo" id="gc-s4" x="447" y="206" text-anchor="middle">向上排空气</text>
      </g>
      <line x1="496" y1="183" x2="522" y2="183" stroke="var(--accent)" stroke-width="2.6" marker-end="url(#gc-ah-acc)"></line>
      <g data-s="3">
        <rect id="gc-b5" x="522" y="126" width="98" height="114" rx="10" fill="var(--surface,#fff)" stroke="var(--text)" stroke-width="2"></rect>
        <text class="th lk-halo" x="571" y="172" text-anchor="middle">5 尾气处理</text>
        <text class="ts lk-halo" id="gc-s5" x="571" y="206" text-anchor="middle">防倒吸</text>
      </g>
      <g id="gc-jar">
        <rect x="255" y="36" width="130" height="72" rx="8" fill="none" stroke="var(--text)" stroke-width="2"/>
        <rect x="257" y="72" width="126" height="34" rx="6" fill="var(--info)" fill-opacity=".19"/>
        <path d="M256 72 H384" stroke="var(--info)" stroke-width="1.8"/>
        <path id="gc-entry" class="ve-e" d="M204 18 H286 V94" marker-end="url(#gc-ah-acc)"/>
        <path id="gc-exit" class="ve-e" d="M352 53 V18 H436" marker-end="url(#gc-ah-acc)"/>
        <text class="ts" x="189" y="23" text-anchor="end">气流入口</text>
        <text class="ts" x="452" y="23">出口</text>
        <text class="ts" x="235" y="78" text-anchor="end">洗气液</text>
        <text class="ts" id="gc-tube-note" x="399" y="78"></text>
      </g>
      <text class="th" id="gc-why" x="320" y="282" text-anchor="middle"></text>
      <text class="ve-el lk-halo" id="gc-diag-svg" x="320" y="326" text-anchor="middle"></text>
      <text class="ts" id="gc-tail-note" x="320" y="368" text-anchor="middle"></text>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>纸面方案辨析。水溶液洗气会带出水蒸气，干燥是否必要还取决于收集方法。考察干燥剂时，单独判断它会不会消耗目标气体。</figcaption>
  <ol class="ve-cap">
    <li>用洗气瓶除去能被洗液吸收的杂质时，气体从长管进入液面下、从短管离开。只含水蒸气杂质的氨气不经水洗。</li>
    <li>氨气会被浓硫酸或无水氯化钙吸收，可用碱石灰干燥。氯气虽非酸性氧化物，也能与碱反应。乙烯能与浓硫酸发生加成反应。</li>
    <li>有毒气体须在合规通风设施内由专业人员处理，尾气必须有效收集、净化。防倒吸装置不能代替尾气处理，切勿照图自行制气。</li>
  </ol>
</figure>
<div class="readout" aria-live="polite">
  <span class="pill" id="gc-out"></span>
  <span class="pill" id="gc-wash"></span>
  <span class="pill" id="gc-safe"></span>
</div>"""
    js = (
        "(function(){"
        + _JS_SEG_HELPER
        + f"const initial={{gas:'{gas}',order:'{order}',dryer:'{dryer}',tube:'{tube}',tail:'{tail}'}};"
        + """
        const el=id=>document.getElementById('gc-'+id);
        const controls={gas:'gc-gas',order:'gc-order',dryer:'gc-dryer',tube:'gc-tube',tail:'gc-tail'};
        const choices={
            Cl2:['Cl₂','向上排空气','比空气重，能和水反应','饱和食盐水可减少洗去氯化氢时氯气的损失。','含氯尾气需用适当碱液吸收并防倒吸。'],
            NH3:['NH₃','向下排空气','比空气轻，极易溶于水','本例氨气仅含水蒸气，跳过水洗，直接判断干燥剂。','氨气极易溶于水，吸收时尤其要防倒吸。'],
            SO2:['SO₂','向上排空气','比空气重，易溶于水','除去氯化氢时，可用饱和亚硫酸氢钠溶液减少二氧化硫的损失。','含二氧化硫的尾气需用适当碱液吸收并防倒吸。'],
            NO:['NO','排水法','易被空气中的氧气氧化','本例用水除去混入的二氧化氮，排水收集后仍有水蒸气，无需预先干燥。','一氧化氮难溶于水，须专门处理氮氧化物尾气。'],
            C2H4:['C₂H₄','排水法','难溶于水，密度接近空气','用碱液除去二氧化碳和二氧化硫。排水收集所得为湿气，可省去干燥步骤。','乙烯易燃，须远离火源并妥善回收，水洗不能消除风险。'],
            CO2:['CO₂','向上排空气','比空气重，能溶于水','用饱和碳酸氢钠溶液洗去氯化氢。若用强碱，二氧化碳也会被吸收。','若用碱液吸收二氧化碳，要考虑压强降低引起的倒吸。']
        };
        function update(){
            const get=id=>_gs(controls[id],initial[id]);
            const gas=get('gas'),dryer=get('dryer'),protect=get('tail')==='funnel';
            const [symbol,collect,reason,wash,safety]=choices[gas];
            const useWash=gas!=='NH3',wet=collect==='排水法';
            const first=get('order')==='purify_first',long=get('tube')==='long_in';
            const badTube=useWash&&!long,mistimed=useWash&&!first;
            document.getElementById('gc-order-line').style.display=document.getElementById('gc-tube-line').style.display=useWash?'block':'none';
            el('jar').style.display=useWash?'inline':'none';
            el('entry').setAttribute('d','M204 18 H286 V'+(long?94:53));
            el('exit').setAttribute('d','M352 '+(long?53:94)+' V18 H436');
            el('tube-note').textContent=long?'气体进入洗液':'洗液可能被压出';
            const faults=[];
            if(mistimed)faults.push('先干燥再用水溶液洗气会重新带入水蒸气。');
            if(badTube)faults.push('洗气短进长出会把洗液从长管压出。');
            let conflict='';
            if(gas==='NH3'&&dryer!=='soda_lime')conflict='氨气会被所选干燥剂吸收。';
            if(['Cl2','SO2','CO2'].includes(gas)&&dryer==='soda_lime')conflict=symbol+' 会和碱石灰反应。';
            if(gas==='C2H4'&&dryer==='H2SO4')conflict='乙烯能与浓硫酸加成。';
            if(conflict)faults.push(conflict);
            if(!protect)faults.push('仅直接插入液体既未防倒吸，也不能保证有效处理。');
            const stages=[
                [useWash?'水溶液洗气':'省去水洗',useWash?(long?'长进短出':'短进长出'):'易溶于水',badTube||mistimed],
                [wet?'干燥剂辨析':'干燥',{H2SO4:'浓硫酸',CaCl2:'无水 CaCl₂',soda_lime:'碱石灰'}[dryer],mistimed||conflict]
            ];
            if(mistimed)stages.reverse();
            stages.forEach(([title,value,bad],i)=>{
                el('t'+(i+2)).textContent=(i+2)+' '+title;
                el('s'+(i+2)).textContent=value;
                el('b'+(i+2)).setAttribute('stroke',bad?'var(--risk)':'var(--info)');
            });
            el('b5').setAttribute('stroke',protect?'var(--text)':'var(--risk)');
            el('s5').textContent=protect?'考虑防倒吸':'仅直接插液';
            el('s1').textContent=el('k-g').textContent=symbol;
            el('s4').textContent=el('k-c').textContent=collect;
            el('why').textContent=reason;
            el('k-s').textContent=faults.length?faults.length+' 处需修正':'所考条件相符';
            el('diag-svg').textContent=conflict?'目标气体会被消耗':badTube?'检查洗气瓶进出口':
                mistimed?'湿法除杂应在干燥之前':wet?'排水收集不能得到干燥气体':'干燥剂与目标气体相容';
            el('tail-note').textContent=protect?'还要核对尾气处理方法':'存在倒吸或尾气逸出风险';
            el('out').textContent=faults.join('')||(wet?'排水收集时可略去干燥。':'根据气体性质选择收集方式。');
            el('wash').textContent=wash;
            el('safe').textContent=safety;
        }
        Object.values(controls).forEach(id=>_bs(id,update));
        document.getElementById('gc-reset').addEventListener('click',()=>{
            Object.entries(controls).forEach(([key,id])=>_ss(id,initial[key]));update();
        });
        update();
        })();
        """
    )
    return _doc(
        register="paper",
        title="气体净化与收集",
        subtitle="判断洗气瓶中的气流方向，再检查干燥剂和收集方法是否合适。",
        body_html=body,
        script_js=js,
    )


@bilingual("chem_industrial_flow_ksp_v1")
def _build_chem_industrial_flow_ksp(params: dict[str, Any]) -> str:
    ph = _safe_float(params.get("ph", 3.6), 3.6, lo=1.0, hi=9.0)
    oxidize = bool(params.get("oxidize_fe2", True))
    ph_x = 80.0 + ((ph - 1.0) / 8.0) * 480.0
    body = f"""<section class="ctrl-bar">
  <label for="if-ph">溶液 pH = <strong id="if-phv">{ph:.2f}</strong>
    <input class="lk-slider" id="if-ph" type="range" min="1" max="9" step="0.01" value="{ph:.2f}" aria-label="调节流程除杂 pH 值">
  </label>
  <button type="button" id="if-ox" class="tab-btn{" is-on" if oxidize else ""}" aria-pressed="{"true" if oxidize else "false"}" aria-label="切换是否先将二价铁氧化为三价铁">
    {"预先氧化亚铁离子" if oxidize else "未氧化 (保留 Fe²⁺)"}
  </button>
  <button type="button" id="if-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <div class="lk-kpi"><span>当前调控 pH</span><strong id="if-k-ph">{ph:.2f}</strong></div>
  <div class="lk-kpi"><span>氧化预处理</span><strong id="if-k-ox">{"转为 Fe³⁺" if oxidize else "保留 Fe²⁺"}</strong></div>
  <div class="lk-kpi"><span>选择性沉淀区间</span><strong id="if-k-win">比较两条曲线</strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="化工流程六步法与Ksp除杂pH窗口">
      <title>无机化工流程六步法与 Ksp 调 pH 除杂窗口</title>
      <desc>展示粉碎、酸浸、氧化、调 pH 沉淀分离、过滤与结晶六步工艺及除铁保铜的 pH 区间</desc>
      {_defs_4layer("if")}
      <rect x="0" y="0" width="640" height="400" fill="url(#if-dots)"></rect>
      <g data-s="1">
        <rect x="24" y="24" width="88" height="42" rx="6" fill="var(--surface,#fff)" stroke="var(--text)"></rect>
        <text class="ts" x="68" y="49" text-anchor="middle">1 酸浸</text>
        <rect x="124" y="24" width="88" height="42" rx="6" fill="var(--surface,#fff)" stroke="var(--accent)"></rect>
        <text class="ts" id="if-stage" x="168" y="49" text-anchor="middle">2 预处理</text>
        <rect x="224" y="24" width="88" height="42" rx="6" fill="var(--surface,#fff)" stroke="var(--accent)"></rect>
        <text class="ts" x="268" y="49" text-anchor="middle">3 调节 pH</text>
        <rect x="324" y="24" width="88" height="42" rx="6" fill="var(--surface,#fff)" stroke="var(--text)"></rect>
        <text class="ts" x="368" y="49" text-anchor="middle">4 过滤除渣</text>
        <rect x="424" y="24" width="88" height="42" rx="6" fill="var(--surface,#fff)" stroke="var(--text)"></rect>
        <text class="ts" x="468" y="49" text-anchor="middle">5 浓缩结晶</text>
        <rect x="524" y="24" width="92" height="42" rx="6" fill="var(--surface,#fff)" stroke="var(--text)"></rect>
        <text class="ts" x="570" y="49" text-anchor="middle">6 过滤洗涤</text>
      </g>
      <g data-s="2">
        <text class="ts" x="80" y="94">lg c</text>
        <line x1="160" y1="90" x2="196" y2="90" stroke-width="2.8" stroke="var(--accent)"/>
        <text class="ts" id="if-iron-label" x="205" y="94"></text>
        <line x1="281" y1="90" x2="317" y2="90" stroke-width="2.8" stroke="var(--info)" stroke-dasharray="6 3"/>
        <text class="ts" x="326" y="94">Cu²⁺</text>
        <text class="ts" x="555" y="94" text-anchor="end">浓度单位 mol/L</text>
        <rect id="if-win" x="212" y="108" width="90" height="200" fill="url(#if-g-ok)" stroke="var(--ok)" stroke-dasharray="4 3"/>
        <path d="M80 108 V308 H568" stroke="var(--text)" stroke-width="2" fill="none"/>
        <text class="ts" x="582" y="312">pH</text>
        {"".join(f'<text class="ts" x="{80 + 60 * i}" y="327" text-anchor="middle">{i + 1}</text>' for i in range(9))}
        {"".join(f'<text class="ts" x="67" y="{112 + 20 * i}" text-anchor="end">{-i}</text><line x1="80" x2="560" y1="{108 + 20 * i}" y2="{108 + 20 * i}" stroke="var(--border-bright)" stroke-dasharray="3 4"/>' for i in (0, 1, 2, 5, 8, 10))}
        <line x1="80" x2="560" y1="208" y2="208" stroke="var(--ok)" stroke-dasharray="6 4" stroke-width="1.6"/>
        <text class="ts lk-halo" x="554" y="199" text-anchor="end">除铁标准</text>
        <path id="if-fe" d="" stroke="var(--accent)" stroke-width="3" fill="none"/>
        <path id="if-cu" d="" stroke="var(--info)" stroke-dasharray="6 3" stroke-width="2.6" fill="none"/>
      </g>
      <g data-s="3">
        <line id="if-cur" x1="{ph_x:.2f}" x2="{ph_x:.2f}" y1="108" y2="310" stroke="var(--text)" stroke-width="1.4" stroke-dasharray="4 2"/>
        <circle id="if-fe-dot" cx="80" cy="148" r="5" fill="var(--accent)" stroke="var(--surface)"/>
        <circle id="if-cu-dot" cx="80" cy="128" r="5" fill="var(--info)" stroke="var(--surface)"/>
        <text class="th" x="320" y="360" id="if-win-svg" text-anchor="middle"></text>
        <text class="ts" x="320" y="384" text-anchor="middle">低于图示下限的浓度见下方读数</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>题设模型为 25 ℃，铁、铜总浓度分别为 0.010 和 0.10 mol/L。Fe(OH)₃、Fe(OH)₂、Cu(OH)₂ 的 lg K<sub>sp</sub> 分别取 −37.4、−16.4、−19.6。忽略络合、副反应和体积变化。</figcaption>
  <ol class="ve-cap">
    <li>铁离子浓度不高于 10⁻⁵ mol/L 视为除铁达标。对于 M(OH)ₙ，饱和时 lg c(Mⁿ⁺) = lg K<sub>sp</sub> + n(14 − pH)。未饱和时，金属离子浓度取初始值。</li>
    <li>酸性溶液中可用适量过氧化氢先将亚铁离子氧化。调节 pH 时可选氧化铜，避免引入钠离子等新杂质。图中只比较给定浓度下的沉淀平衡。</li>
    <li>先过滤除去氢氧化铁，再将滤液蒸发浓缩、冷却结晶，过滤并洗涤晶体。改变初始浓度或沉淀完全标准，须重新计算区间。</li>
  </ol>
</figure>
<div class="readout" aria-live="polite">
  <span class="pill" id="if-out1"></span>
  <span class="pill" id="if-out2"></span>
</div>"""
    js = (
        "(function(){"
        + f"const p0={ph:.2f},ox0={str(oxidize).lower()};"
        + """
        const el=id=>document.getElementById('if-'+id);
        const ph=document.getElementById('if-ph'),button=document.getElementById('if-ox');
        const cu={name:'Cu²⁺',n:2,lgK:-19.6,initial:-1};
        const fe3={name:'Fe³⁺',n:3,lgK:-37.4,initial:-2};
        const fe2={name:'Fe²⁺',n:2,lgK:-16.4,initial:-2};
        const x=p=>80+60*(p-1),y=c=>108-20*c;
        const threshold=(m,c)=>14+(m.lgK-c)/m.n;
        const dissolved=(m,p)=>Math.min(m.initial,m.lgK+m.n*(14-p));
        const conc=c=>Math.pow(10,c).toExponential(2).replace('e-',' × 10⁻').replace(/10⁻([0-9]+)/,
            (_,n)=>'10⁻'+n.split('').map(ch=>'⁰¹²³⁴⁵⁶⁷⁸⁹'[+ch]).join(''));
        let oxidized=ox0;
        function series(id,m,p){
            const start=threshold(m,m.initial),end=Math.min(9,threshold(m,-10));
            const pts=[1,start,end].map(t=>x(t).toFixed(2)+' '+y(dissolved(m,t)).toFixed(2));
            document.getElementById(id).setAttribute('d','M'+pts.join(' L'));
            const dot=document.getElementById(id+'-dot'),c=dissolved(m,p);
            dot.style.display=c < -10?'none':'inline';
            dot.setAttribute('cx',x(p));dot.setAttribute('cy',y(Math.max(-10,c)));
            return conc(c);
        }
        function update(){
            const p=+ph.value, fe=oxidized?fe3:fe2;
            const low=+threshold(fe,-5).toFixed(2),high=+threshold(cu,cu.initial).toFixed(2);
            const available=low<high, meets=p>=low, retain=p<high;
            el('phv').textContent=el('k-ph').textContent=p.toFixed(2);
            button.textContent=oxidized?'已预先氧化亚铁离子':'未氧化亚铁离子';
            button.setAttribute('aria-pressed',String(oxidized));
            button.classList.toggle('is-on',oxidized);
            el('stage').textContent=oxidized?'2 预氧化':'2 跳过氧化';
            el('k-ox').textContent=oxidized?'转为 Fe³⁺':'保留 Fe²⁺';
            el('iron-label').textContent=fe.name;
            el('cur').setAttribute('x1',x(p));el('cur').setAttribute('x2',x(p));
            el('win').style.display=available?'inline':'none';
            el('win').setAttribute('x',x(low));
            el('win').setAttribute('width',Math.max(0,x(high)-x(low)));
            el('k-win').textContent=available?'['+low+', '+high+')':'无可用区间';
            const status=p===high?'铜刚达饱和':retain?'铜未饱和':'铜有沉淀损失';
            el('win-svg').textContent=(meets?'除铁达标':'残铁超标')+'，'+status;
            el('out1').textContent='c('+fe.name+') = '+series('if-fe',fe,p)+' mol/L，c(Cu²⁺) = '+series('if-cu',cu,p)+' mol/L';
            el('out2').textContent='除铁需 pH ≥ '+low+'，使氢氧化铜未饱和需 pH < '+high+'。'+
                (available?'两者有交集。':'除铁达标之前，氢氧化铜已开始沉淀。');
        }
        ph.addEventListener('input',update);
        button.addEventListener('click',()=>{oxidized=!oxidized;update();});
        document.getElementById('if-reset').addEventListener('click',()=>{oxidized=ox0;ph.value=String(p0);update();});
        update();
        })();
        """
    )
    return _doc(
        register="instrument",
        title="用沉淀平衡确定除铁的 pH 区间",
        subtitle="切换铁的价态，寻找既能使残铁达标，又能保留铜离子的 pH 区间。",
        body_html=body,
        script_js=js,
    )


@bilingual("chem_periodic_amphoteric_v1")
def _build_chem_periodic_amphoteric(params: dict[str, Any]) -> str:
    tab = _safe_str(params.get("tab"), "radius_i1")
    if tab not in ("radius_i1", "amphoteric_al"):
        tab = "radius_i1"
    ion = _safe_str(params.get("species"), "Na+")
    if ion not in ("O2-", "F-", "Na+", "Mg2+", "Al3+"):
        ion = "Na+"
    naoh = _safe_float(params.get("naoh", 2.0), 2.0, lo=0.0, hi=5.0)
    seg_tab = _seg_group(
        "pa-tab",
        "切换周期律半径电离能与两性铝沉淀曲线",
        [("radius_i1", "微粒半径与I₁"), ("amphoteric_al", "Al³⁺ 两性沉淀")],
        tab,
    )
    seg_ion = _seg_group(
        "pa-ion",
        "选择 10 电子等电子微粒",
        [("O2-", "O²⁻"), ("F-", "F⁻"), ("Na+", "Na⁺"), ("Mg2+", "Mg²⁺"), ("Al3+", "Al³⁺")],
        ion,
    )
    second_period = (
        ("Li", 520),
        ("Be", 900),
        ("B", 801),
        ("C", 1086),
        ("N", 1402),
        ("O", 1314),
        ("F", 1681),
        ("Ne", 2081),
    )
    points = " ".join(
        f"{320 + 40 * i},{295 - v / 10:.1f}" for i, (_, v) in enumerate(second_period)
    )
    labels = "".join(
        f'<circle cx="{320 + 40 * i}" cy="{295 - v / 10:.1f}" r="4" fill="var(--info)"/>'
        f'<text class="ts" x="{320 + 40 * i}" y="{283 - v / 10:.1f}" text-anchor="middle">{v}</text>'
        f'<text class="ts" x="{320 + 40 * i}" y="316" text-anchor="middle">{sym}</text>'
        for i, (sym, v) in enumerate(second_period)
    )
    body = f"""<section class="ctrl-bar">
  {seg_tab}
  {seg_ion}
  <div id="pa-dose">
    <label for="pa-naoh"><span id="pa-solute">加入 NaOH</span> <strong id="pa-nv">{naoh:.2f} mol</strong>
      <input class="lk-slider" id="pa-naoh" type="range" min="0" max="5" step="0.01" value="{naoh:.2f}" aria-label="改变加入试剂的量">
    </label>
    <button type="button" id="pa-reverse" aria-pressed="false" aria-label="交换滴加顺序">交换滴加顺序</button>
  </div>
  <button type="button" id="pa-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <span class="lk-kpi" id="pa-k-i">观察电子排布</span>
  <span class="lk-kpi" id="pa-k-n"></span>
  <span class="lk-kpi" id="pa-k-p"></span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="等电子微粒半径、第一电离能与两性氢氧化物">
      <title>元素周期律与两性氢氧化物</title>
      <desc>比较十电子离子半径与第二周期原子的第一电离能。另一个视图展示两种滴加顺序下氢氧化铝沉淀量的变化。</desc>
      {_defs_4layer("pa")}
      <rect width="640" height="400" rx="10" fill="url(#pa-dots)"/>
      <g id="pa-g-rad">
        <text class="th" x="133" y="43" text-anchor="middle">10 电子离子半径示意</text>
        <circle cx="133" cy="189" r="93" fill="none" stroke="var(--border-bright)" stroke-dasharray="4 3"/>
        <circle id="pa-ring" cx="133" cy="189" r="56" fill="url(#pa-g-acc)" stroke="var(--accent)" stroke-width="2.6"/>
        <text class="th lk-halo" id="pa-ion-t" x="133" y="194" text-anchor="middle"></text>
        <text class="ts" id="pa-ion-z" x="133" y="316" text-anchor="middle"></text>
        <text class="ts" x="133" y="360" text-anchor="middle">O²⁻&gt;F⁻&gt;Na⁺&gt;Mg²⁺&gt;Al³⁺</text>
        <text class="th" x="452" y="43" text-anchor="middle">第二周期 I₁（kJ/mol）</text>
        <path d="M296 70 V295 H618" stroke="var(--text)" fill="none" stroke-width="1.8"/>
        <polyline points="{points}" fill="none" stroke="var(--info)" stroke-width="2.4"/>
        {labels}
        <text class="th" x="452" y="360" text-anchor="middle">I₁(Be)&gt;I₁(B)，I₁(N)&gt;I₁(O)</text>
      </g>
      <g id="pa-g-al" style="display:none">
        <text class="th" id="pa-start" x="320" y="41" text-anchor="middle"></text>
        <text class="ts" x="70" y="76">n[Al(OH)₃] / mol</text>
        <path d="M80 92 V296 H567" stroke="var(--text)" stroke-width="2" fill="none"/>
        <text class="ts" x="62" y="105">1</text>
        <text class="ts" x="49" y="203">0.5</text>
        <path d="M80 100 H560 M80 198 H560" stroke="var(--border-bright)" stroke-dasharray="3 3"/>
        <path id="pa-fill" d="" fill="url(#pa-g-acc)"/>
        <path id="pa-line" d="" fill="none" stroke="var(--accent)" stroke-width="3"/>
        {"".join(f'<text class="ts" id="pa-tick{i}" x="{80 + i * 96}" y="317" text-anchor="middle">{i}</text>' for i in range(6))}
        <text id="pa-axis" x="320" y="343" class="ts" text-anchor="middle"></text>
        <line id="pa-cur" x1="272" y1="92" x2="272" y2="304" stroke="var(--text)" stroke-width="1.5" stroke-dasharray="4 3"/>
        <circle id="pa-dot" cx="272" cy="165" r="6" fill="var(--info)" stroke="var(--surface)" stroke-width="1.5"/>
        <text class="th" id="pa-al-svg" x="320" y="380" text-anchor="middle"></text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span><span id="pa-comment"></span></figcaption>
  <ol class="ve-cap">
    <li>这些离子都具有氖原子的电子排布，核电荷数越大，离子半径越小。第一电离能比较的是气态基态原子失去第一个电子所需的能量。</li>
    <li>向含 1 mol 氯化铝的溶液中加氢氧化钠，前 3 mol 氢氧化钠使其沉淀，再加 1 mol 氢氧化钠使沉淀完全溶解。</li>
    <li>向含 3 mol 氢氧化钠的溶液中改加氯化铝，前 0.75 mol 氯化铝形成四羟基合铝酸根，再加 0.25 mol 氯化铝可生成 1 mol 沉淀。忽略少量水解及沉淀溶解平衡的影响。</li>
  </ol>
</figure>
<div class="readout">
  <span class="pill" id="pa-out1"></span>
  <span class="pill" id="pa-out2"></span>
</div>"""
    js = (
        "(function(){"
        + _JS_SEG_HELPER
        + f"const tab0='{tab}',ion0='{ion}',dose0={naoh:.2f};"
        + """
        const el=id=>document.getElementById('pa-'+id);
        const slider=document.getElementById('pa-naoh'),flip=document.getElementById('pa-reverse');
        const ions={'O2-':['O²⁻',8,89],'F-':['F⁻',9,77],'Na+':['Na⁺',11,63],'Mg2+':['Mg²⁺',12,48],'Al3+':['Al³⁺',13,35]};
        let reversed=false;
        function update(){
            const atomic=_gs('pa-tab',tab0)==='radius_i1';
            el('g-rad').style.display=atomic?'inline':'none';
            el('g-al').style.display=atomic?'none':'inline';
            el('ion').style.display=atomic?'inline-flex':'none';
            document.getElementById('pa-dose').style.display=atomic?'none':'block';
            const [symbol,z,r]=ions[_gs('pa-ion',ion0)];
            el('ring').setAttribute('r',r);
            // The same slider position covers 0–5 mol NaOH or 0–1.25 mol AlCl₃.
            const s=+slider.value,dose=reversed?s/4:s, reagent=reversed?'AlCl₃':'NaOH';
            const n=reversed?Math.max(0,Math.min(s-3,1)):Math.max(0,Math.min(s/3,4-s));
            const line=reversed?'M80 296 H368 L464 100 H560':'M80 296 L368 100 L464 296 H560';
            const amount=Number(dose.toFixed(4))+' mol';
            el('nv').textContent=amount;
            slider.setAttribute('aria-valuetext',amount+' '+reagent);
            el('solute').textContent='加入 '+reagent;
            flip.setAttribute('aria-pressed',String(reversed));
            el('line').setAttribute('d',line);el('fill').setAttribute('d',line+' V296 Z');
            el('cur').setAttribute('x1',80+96*s);el('cur').setAttribute('x2',80+96*s);
            el('dot').setAttribute('cx',80+96*s);el('dot').setAttribute('cy',296-196*n);
            for(let i=0;i<=5;i++)el('tick'+i).textContent=String(reversed?i/4:i);
            if(atomic){
                el('start').textContent=el('axis').textContent=el('al-svg').textContent='';
                el('ion-t').textContent=el('k-i').textContent=symbol;
                el('ion-z').textContent=el('k-n').textContent='核电荷数 '+z;
                el('k-p').textContent='核外电子数 10';
                el('comment').textContent='左图只表示半径大小顺序。右图比较第二周期中性原子的第一电离能，数值取近似整数。';
                el('out1').textContent='Be 的 2s 亚层全满，B 首先失去的是能量较高的 2p 电子。';
                el('out2').textContent='N 的 2p 亚层半满，O 有成对的 2p 电子，电子间排斥使其中一个更易失去。';
                return;
            }
            el('ion-t').textContent=el('ion-z').textContent='';
            const phase=reversed?(s===0?'尚未滴加':s<=3?'铝以配离子形式存在':s<4?'沉淀量增加':'沉淀量达到最大值'):
                (s===0?'尚未滴加':s<3?'沉淀量增加':s===3?'沉淀量达到最大值':s<4?'沉淀逐渐溶解':'沉淀已完全溶解');
            el('axis').textContent='加入的 '+reagent+' 的物质的量 / mol';
            el('start').textContent=reversed?'向含 3 mol NaOH 的溶液中滴加':'向含 1 mol AlCl₃ 的溶液中滴加';
            el('k-i').textContent='已加 '+amount+' '+reagent;
            el('k-n').textContent='沉淀 '+Number(n.toFixed(4))+' mol';
            el('al-svg').textContent=el('k-p').textContent=phase;
            el('comment').textContent='各段按化学计量关系作图。交换滴加顺序时，横轴的物质和刻度同时改变。';
            el('out1').textContent=reversed?'Al³⁺ + 4OH⁻ → [Al(OH)₄]⁻':'Al³⁺ + 3OH⁻ → Al(OH)₃↓';
            el('out2').textContent=reversed?'Al³⁺ + 3[Al(OH)₄]⁻ → 4Al(OH)₃↓':'Al(OH)₃ + OH⁻ → [Al(OH)₄]⁻';
        }
        _bs('pa-tab',update);_bs('pa-ion',update);
        slider.addEventListener('input',update);
        flip.addEventListener('click',()=>{reversed=!reversed;update();});
        document.getElementById('pa-reset').addEventListener('click',()=>{
            _ss('pa-tab',tab0);_ss('pa-ion',ion0);slider.value=String(dose0);reversed=false;update();
        });
        update();
        })();
        """
    )
    return _doc(
        register="instrument",
        title="离子半径、第一电离能与氢氧化铝的两性",
        subtitle="比较十电子离子的半径，或交换滴加顺序观察氢氧化铝沉淀量的变化。",
        body_html=body,
        script_js=js,
    )


@bilingual("chem_organic_func_isomer_v1")
def _build_chem_organic_func_isomer(params: dict[str, Any]) -> str:
    mode = _safe_str(params.get("mode"), "func_stoich")
    if mode not in ("func_stoich", "isomer_nmr", "retrosynth"):
        mode = "func_stoich"
    preset = _safe_str(params.get("preset"), "phenol_ester")
    if preset not in ("phenol_ester", "lipid", "aspirin", "cinnamaldehyde"):
        preset = "phenol_ester"
    seg_mode = _seg_group(
        "or-mode",
        "切换有机官能团计量、同分异构与逆合成视图",
        [("func_stoich", "官能团计量"), ("isomer_nmr", "等效氢与异构"), ("retrosynth", "逆合成")],
        mode,
    )
    seg_preset = _seg_group(
        "or-preset",
        "选择有机代表分子",
        [
            ("phenol_ester", "乙酸苯酯"),
            ("lipid", "三油酸甘油酯"),
            ("aspirin", "阿司匹林"),
            ("cinnamaldehyde", "肉桂醛"),
        ],
        preset,
    )
    body = f"""<section class="ctrl-bar">
  {seg_mode}
  {seg_preset}
  <button type="button" id="or-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <span class="lk-kpi" id="or-out1">选定分子</span>
  <span class="lk-kpi" id="or-out2">观察官能团及连接方式</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="根据结构简式推断官能团反应、等效氢和合成原料">
      <title>从结构简式到官能团性质</title>
      <desc>左侧给出结构简式，等效氢视图用字母标记等价位置。右侧据此计算试剂用量、比较异构体或推断原料。</desc>
      {_defs_4layer("cofi")}
      <rect width="640" height="400" rx="10" fill="var(--surface)" stroke="var(--border)"/>
      <rect width="309" height="396" x="2" y="2" fill="url(#cofi-dots)"/>
      <path d="M312 30 V370 M339 96 H610 M339 269 H610" stroke="var(--border-bright)"/>
      <text class="th" id="or-mol" x="156" y="42" text-anchor="middle"></text>
      <g id="or-ring" data-s="1">
        <path d="M130 144 L187 177 V243 L130 276 L73 243 V177 Z M130 144 V98" fill="none" stroke="var(--text)" stroke-width="2.4"/>
        <circle cx="130" cy="210" r="39" stroke="var(--text)" stroke-width="2" fill="none"/>
        <text class="th" id="or-group" x="125" y="94" style="text-anchor:start"></text>
        <g id="or-ortho">
          <path d="M187 177 L222 157" stroke="var(--accent)" stroke-width="2.4"/>
          <text class="th" x="225" y="159" style="text-anchor:start">COOH</text>
        </g>
        <g id="or-hydrogen" data-s="2">
          <path id="or-axis" d="M130 117 V317" fill="none" stroke="var(--accent)" stroke-width="1.5" stroke-dasharray="5 4"/>
          {"".join(f'<text class="th lk-halo" id="or-h{i}" x="{x}" y="{y}" text-anchor="middle"></text>' for i, (x, y) in enumerate(((223, 164), (223, 265), (130, 312), (39, 265), (39, 164))))}
        </g>
      </g>
      <g id="or-lipid" data-s="1">
        <path d="M80 126 V189 M80 208 V271" fill="none" stroke="var(--text)" stroke-width="2.4"/>
        {"".join(f'<text class="th" x="75" y="{y}" style="text-anchor:start">{s}</text><text class="th" x="103" y="{y}" style="text-anchor:start">— O — C(=O) — R</text><text class="ts" id="or-site{i}" x="48" y="{y}" text-anchor="end"></text>' for i, (s, y) in enumerate((("CH₂", 121), ("CH", 203), ("CH₂", 285))))}
        <text class="ts" x="157" y="319" text-anchor="middle">R 为 (CH₂)₇CH=CH(CH₂)₇CH₃</text>
      </g>
      <text class="th" id="or-formula" x="156" y="361" text-anchor="middle"></text>
      <g data-s="2">
        <text class="th" id="or-title" x="475" y="63" text-anchor="middle"></text>
        <text class="th" id="or-line1" x="475" y="137" text-anchor="middle"></text>
        <text class="th" id="or-line2" x="475" y="186" text-anchor="middle"></text>
        <text class="ts" id="or-line3" x="475" y="232" text-anchor="middle"></text>
      </g>
      <g data-s="3">
        <text class="th" id="or-key" x="475" y="307" text-anchor="middle"></text>
        <text class="ts" id="or-check" x="475" y="352" text-anchor="middle"></text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span><span id="or-case"></span></figcaption>
  <ol class="ve-cap">
    <li>计量按 1 mol 有机物分别与足量试剂反应。耗碱只计中和及充分碱性水解。加氢按适当催化条件下苯环、碳碳双键和醛基分别加成计，忽略其他还原及副反应。</li>
    <li>等效氢用相同字母标记。核磁共振氢谱中，信号积分反映相应氢原子数之比。不要把裂分出的峰数当作氢的种类数。</li>
    <li>逆合成先选断键处，再检查原料能否提供相应官能团。保护基的引入和脱除都要考虑其余基团能否耐受反应条件。</li>
  </ol>
</figure>"""
    js = (
        "(function(){"
        + _JS_SEG_HELPER
        + f"const mode0='{mode}',preset0='{preset}';"
        + """
        const el=id=>document.getElementById('or-'+id);
        const compounds={
            phenol_ester:{
                name:'乙酸苯酯',formula:'C₈H₈O₂',group:'O—C(=O)CH₃',
                func_stoich:['酚酯水解耗碱','形成乙酸盐，耗碱 1 mol','形成苯酚盐，再耗 1 mol','苯环可消耗 3 mol 氢气','NaOH 2 mol','H₂ 3 mol','比较同分异构体苯甲酸甲酯。它是醇与羧酸形成的酯，1 mol 充分碱性水解只消耗 1 mol 氢氧化钠。'],
                isomer_nmr:['单取代苯环','邻位 a 有 2 个氢','间位 b 有 2 个氢','对位 c 有 1 个氢','环氢积分比 2:2:1','另有甲基的 3 个氢','保留酯基位置，只把一个苯环氢换成氯，有邻、间、对三种位置异构体。甲基上的氢不计入这道限定题。'],
                retrosynth:['逆推酚酯','断开酰基与氧的键','酚侧对应苯酚','乙酰基可由乙酸酐提供','苯酚与乙酸酐','保留苯环与氧的键','由苯环直接连氧可知水解产生苯酚。若错断苯环与氧的键，就会把乙酸苯酯误判为苯甲酸酯。']
            },
            lipid:{
                name:'三油酸甘油酯',formula:'C₅₇H₁₀₄O₆',group:'',
                func_stoich:['三个酯基，三条油酸链','酯基与碱按 1 : 1 反应','每条链含一个碳碳双键','若只按双键加成，耗溴 3 mol','NaOH 3 mol','H₂ 3 mol','三条链都来自油酸，每条链都含一个顺式碳碳双键。皂化时生成甘油和油酸钠。饱和油脂没有相同的加氢计量。'],
                isomer_nmr:['比较甘油骨架的位点','两端 a 在结构上等价','中间 b 是另一种位置','只比较三个酰基的连接位置','替换一条链有 2 种接法','不区分立体异构体','将一条油酸链换成硬脂酸链，忽略立体异构，只需区分中间和两端。a、b 标记连接位置，不代表整个分子只有两种氢。'],
                retrosynth:['逆推甘油三酯','切开三处酯键','醇侧对应甘油','酸侧对应三分子油酸','甘油与油酸','物质的量之比 1 : 3','按完全水解的产物逆推，甘油提供三个羟基。每条油酸链中的碳碳双键都保留在目标物中。']
            },
            aspirin:{
                name:'阿司匹林',formula:'C₉H₈O₄',group:'O—C(=O)CH₃',
                func_stoich:['羧基与酚酯分别计量','游离羧基耗碱 1 mol','酚酯充分反应耗碱 2 mol','苯环可消耗 3 mol 氢气','NaOH 3 mol','H₂ 3 mol','只中和原有羧基与充分碱性水解的耗碱量不同。乙酰水杨酸中酚羟基已被酰化，不能在计算酚酯耗碱后再多计一次。'],
                isomer_nmr:['邻位的两个取代基不同','a、b、c、d 各有 1 个氢','苯环上没有等效的氢','另有甲基氢和羧基氢','环氢积分比 1:1:1:1','环上一氯取代有 4 种','只替换一个苯环氢，保留羧基与乙酰氧基的位置。羧基氢可发生交换，实际谱图的峰形和积分可能受影响。'],
                retrosynth:['逆推乙酰水杨酸','断开乙酰基与氧的键','保留邻位羧基','恢复酚羟基后得到水杨酸','水杨酸与乙酸酐','乙酰化发生在酚羟基','水杨酸是邻羟基苯甲酸。合成阿司匹林时引入的乙酰基是目标结构的一部分，无需再脱去。']
            },
            cinnamaldehyde:{
                name:'肉桂醛',formula:'C₉H₈O',group:'CH=CH—CHO',
                func_stoich:['区分三种加成位点','苯环加氢消耗 3 mol','侧链双键、醛基各耗 1 mol','无羧基和酯基','计入的耗碱量为 0','H₂ 5 mol','只计碳碳双键加成时，1 mol 肉桂醛对应 1 mol 溴。但醛基也能被溴水氧化，不能凭溴水褪色单独证明存在碳碳双键。'],
                isomer_nmr:['单取代苯环','邻、间、对各为一组','两个烯氢不等效','醛基氢另成一组','环氢积分比 2:2:1','侧链有 3 种氢','侧链双键两端的碳原子各连接两个不同基团，存在顺反异构。图中只表示原子连接关系。'],
                retrosynth:['逆推不饱和醛','断开侧链碳碳双键','苯环一侧对应苯甲醛','保留醛基的一侧对应乙醛','苯甲醛与乙醛','羟醛加成后脱水','可从苯甲醛和乙醛交叉羟醛缩合的角度分析碳骨架来源。乙醛还可能自身缩合，逆推原料不能保证反应只有一种产物。']
            }
        };
        function update(){
            const p=_gs('or-preset',preset0),mode=_gs('or-mode',mode0);
            const d=compounds[p],nmr=mode==='isomer_nmr',asp=p==='aspirin',lip=p==='lipid';
            const data=d[mode];
            el('ring').style.display=lip?'none':'inline';
            el('lipid').style.display=lip?'inline':'none';
            el('ortho').style.display=asp?'inline':'none';
            el('hydrogen').style.display=nmr?'inline':'none';
            el('axis').style.display=asp?'none':'inline';
            const groups=asp?['','a','b','c','d']:['a','b','c','b','a'];
            groups.forEach((v,i)=>el('h'+i).textContent=nmr?v:'');
            ['a','b','a'].forEach((v,i)=>el('site'+i).textContent=nmr?v:'');
            el('group').textContent=d.group;
            el('mol').textContent=d.name;
            el('formula').textContent=d.formula;
            ['title','line1','line2','line3','key','check','case'].forEach((id,i)=>el(id).textContent=data[i]);
            el('out1').textContent=d.name+'  '+d.formula;
            el('out2').textContent=data[4]+'，'+data[5];
        }
        _bs('or-mode',update);_bs('or-preset',update);
        document.getElementById('or-reset').addEventListener('click',()=>{_ss('or-mode',mode0);_ss('or-preset',preset0);update();});
        update();
        })();
        """
    )
    return _doc(
        register="blueprint",
        title="官能团计量、等效氢与逆合成",
        subtitle="先看取代基接在哪里，再判断反应位点和等价位置。",
        body_html=body,
        script_js=js,
    )


@bilingual("chem_vsepr_crystal_cell_v1")
def _build_chem_vsepr_crystal_cell(params: dict[str, Any]) -> str:
    tab = _safe_str(params.get("tab"), "vsepr")
    if tab not in ("vsepr", "crystal"):
        tab = "vsepr"
    mol = _safe_str(params.get("mol"), "NH3")
    if mol not in ("CH4", "NH3", "H2O", "BF3", "SO2", "CO2"):
        mol = "NH3"
    cell = _safe_str(params.get("cell"), "NaCl")
    if cell not in ("NaCl", "CsCl", "CaF2", "diamond", "dry_ice", "hex"):
        cell = "NaCl"
    seg_tab = _seg_group(
        "vc-tab",
        "切换 VSEPR 构型与晶胞均摊视图",
        [("vsepr", "分子构型"), ("crystal", "晶胞均摊")],
        tab,
    )
    seg_mol = _seg_group(
        "vc-mol",
        "选择 VSEPR 典型分子",
        [
            ("CH4", "CH₄"),
            ("NH3", "NH₃"),
            ("H2O", "H₂O"),
            ("BF3", "BF₃"),
            ("SO2", "SO₂"),
            ("CO2", "CO₂"),
        ],
        mol,
    )
    seg_cell = _seg_group(
        "vc-cell",
        "选择典型晶胞原型",
        [
            ("NaCl", "NaCl"),
            ("CsCl", "CsCl"),
            ("CaF2", "CaF₂"),
            ("diamond", "金刚石"),
            ("dry_ice", "干冰"),
            ("hex", "六方密堆积"),
        ],
        cell,
    )
    body = f"""<section class="ctrl-bar">
  {seg_tab}
  {seg_mol}
  <button type="button" id="vc-lp" aria-pressed="false" aria-label="显示中心原子上的孤电子对">标出孤电子对</button>
  {seg_cell}
  <button type="button" id="vc-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <span class="lk-kpi" id="vc-out1">观察分子或晶胞</span>
  <span class="lk-kpi" id="vc-out2">按空间位置计数</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="分子空间构型与晶胞均摊">
      <title>分子空间构型与晶胞均摊</title>
      <desc>左图表示分子中成键方向和孤电子对，或晶胞中各粒子中心的空间投影。右栏列出计数过程。</desc>
      {_defs_4layer("cvcc")}
      <rect width="640" height="400" rx="10" fill="var(--surface)" stroke="var(--border)"/>
      <rect width="324" height="396" x="2" y="2" fill="url(#cvcc-dots)"/>
      <path d="M327 28 V372 M350 93 H610 M350 287 H610" stroke="var(--border-bright)"/>
      <text id="vc-mast" x="164" y="39" text-anchor="middle" class="th"></text>
      <g id="vc-geom" data-s="1" data-ref="count"></g>
      <text id="vc-key" x="164" y="365" text-anchor="middle" class="ts"></text>
      <g data-s="2">
        <text id="vc-title" x="480" y="62" text-anchor="middle" class="th"></text>
        <text id="vc-first" x="480" y="136" text-anchor="middle" class="th"></text>
        <text id="vc-second" x="480" y="178" text-anchor="middle" class="th"></text>
        <text id="vc-third" x="480" y="222" text-anchor="middle" class="ts"></text>
        <text id="vc-fourth" x="480" y="260" text-anchor="middle" class="ts"></text>
      </g>
      <g data-s="3">
        <text id="vc-result" x="480" y="323" text-anchor="middle" class="th"></text>
        <text id="vc-unit" x="480" y="356" text-anchor="middle" class="ts"></text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span><span class="ve-ref" data-ref="count" id="vc-caption"></span></figcaption>
  <ol class="ve-cap">
    <li>中心原子的每个成键方向算一个电子域，每对孤电子也算一个。多重键只占一个方向。描述分子空间结构时只看原子的位置。</li>
    <li>数晶胞时先分类。立方晶胞的顶点、棱上、面内和体内粒子依次按 1/8、1/4、1/2 和 1 计。晶胞边界的点还和相邻晶胞共享。</li>
    <li>晶胞质量除以体积得到密度。Nₐ 表示阿伏伽德罗常数，M 用 g/mol 表示。若长度用 pm 表示，体积由 pm³ 换成 cm³ 时乘 10⁻³⁰。金刚石按碳原子计，干冰按二氧化碳分子计。</li>
  </ol>
</figure>"""
    js = (
        "(function(){"
        + _JS_SEG_HELPER
        + f"const tab0='{tab}',mol0='{mol}',cell0='{cell}';"
        + """
        const el=id=>document.getElementById('vc-'+id);
        const loneButton=document.getElementById('vc-lp');
        const g=el('geom'), ns=document.querySelector('svg').namespaceURI;
        let lone=false;
        const mols={
            CH4:['CH₄','C','H','sp³','正四面体','正四面体','109.5°',
                [[164,91],[65,236],[180,310,1],[264,249,-1]],[]],
            NH3:['NH₃','N','H','sp³','四面体','三角锥形','107°',
                [[67,235],[177,300,1],[261,246,-1]],[[164,111]]],
            H2O:['H₂O','O','H','sp³','四面体','V 形','104.5°',
                [[79,267],[249,267]],[[97,128],[231,128]]],
            BF3:['BF₃','B','F','sp²','平面三角形','平面三角形','120°',
                [[164,90],[69,255],[259,255]],[]],
            SO2:['SO₂','S','O','sp²','平面三角形','V 形','119°',
                [[69,256],[259,256]],[[164,109]]],
            CO2:['CO₂','C','O','sp','直线形','直线形','180°',
                [[56,200],[272,200]],[]]
        };
        function draw(tag,attrs,text){
            const node=document.createElementNS(ns,tag);
            Object.entries(attrs).forEach(([k,v])=>node.setAttribute(k,String(v)));
            if(text)node.textContent=text;
            g.appendChild(node);
        }
        function line(a,b,dashed=false,color='text',w=1.8){
            draw('line',{x1:a[0],y1:a[1],x2:b[0],y2:b[1],stroke:'var(--'+color+')',
                'stroke-width':w,'stroke-dasharray':dashed?'4 4':'none'});
        }
        function symbol(x,y,s,primary){
            draw('circle',{cx:x,cy:y,r:primary?24:17,fill:'var(--surface)',
                stroke:primary?'var(--accent)':'var(--info)','stroke-width':2.4});
            draw('text',{x:x,y:y+5,'text-anchor':'middle',class:'th'},s);
        }
        function right(...lines){
            ['title','first','second','third','fourth','result','unit'].forEach((id,i)=>el(id).textContent=lines[i]);
        }
        function molecule(key){
            const [name,center,atom,hyb,vsepr,shape,angle,bonds,pairs]=mols[key];
            for(const [x,y,depth] of bonds){
                const a=[164,200], b=[x,y], dx=x-a[0],dy=y-a[1],r=Math.hypot(dx,dy);
                if(depth===1){
                    const nx=-dy*10/r,ny=dx*10/r;
                    draw('polygon',{points:'164,200 '+(x+nx)+','+(y+ny)+' '+(x-nx)+','+(y-ny),fill:'var(--text)'});
                }else line(a,b,depth===-1);
                symbol(x,y,atom,false);
            }
            if(lone)for(const [x,y] of pairs){
                line([164,200],[x,y],true,'accent');
                draw('ellipse',{cx:x,cy:y,rx:25,ry:30,stroke:'var(--accent)',fill:'url(#cvcc-g-acc)'});
                for(const d of [-6,6]) draw('circle',{cx:x+d,cy:y,r:3.4,fill:'var(--accent)'});
            }
            symbol(164,200,center,true);
            const total=bonds.length+pairs.length;
            el('mast').textContent=name+'  中心原子 '+center;
            el('key').textContent=pairs.length===0?'中心原子没有孤电子对':lone?'橙色点对表示孤电子对':'孤电子对已隐藏';
            el('out1').textContent=name+'  '+shape+'，键角约 '+angle;
            el('out2').textContent=center+' 采用 '+hyb+' 杂化模型';
            right('价层电子对互斥模型','成键方向  '+bonds.length+' 个','孤电子对  '+pairs.length+' 对',
                '电子域数  '+bonds.length+' + '+pairs.length+' = '+total,'电子域排布  '+vsepr,'空间结构  '+shape,'键角约 '+angle);
            el('caption').textContent='线段仅表示成键方向，不表示键级。实楔指向纸面前方，虚线键指向后方。键角读标注值，不能量取投影图。';
        }
        const cellInfo={
            NaCl:['NaCl','离子晶体','Cl⁻  8/8 + 6/2 = 4','Na⁺  12/4 + 1 = 4','每个晶胞含 4 个 NaCl 化学式单位','两种离子的配位数均为 6','4M / (Nₐ · V)','橙色 Cl⁻    蓝色 Na⁺'],
            CsCl:['CsCl','离子晶体','Cl⁻  8/8 = 1','Cs⁺  1 × 1 = 1','角上和体心为不同离子','两种离子的配位数均为 8','M / (Nₐ · V)','橙色 Cl⁻    蓝色 Cs⁺'],
            CaF2:['CaF₂','离子晶体','Ca²⁺  8/8 + 6/2 = 4','F⁻  8 × 1 = 8','氟离子占满四面体空隙','配位数  Ca²⁺ 为 8，F⁻ 为 4','4M / (Nₐ · V)','橙色 Ca²⁺    蓝色 F⁻'],
            diamond:['金刚石','共价晶体','角和面  8/8 + 6/2 = 4','体内  4 × 1 = 4','每个晶胞含 8 个碳原子','每个碳原子与 4 个碳原子相连','8M / (Nₐ · V)','橙色边界碳    蓝色内部碳'],
            dry_ice:['干冰 CO₂','分子晶体','顶点  8/8 = 1','面心  6/2 = 3','每个晶胞含 4 个分子','最近邻分子中心有 12 个','4M / (Nₐ · V)','每个点代表一个分子中心'],
            hex:['六方密堆积','正六棱柱单元','顶点  12/6 = 2','上下底面  2/2 = 1','体内还有 3 个原子','合计 6 个原子，配位数 12','6M / (Nₐ · V)','橙色边界原子    蓝色内部原子']
        };
        function crystal(key){
            const [name,kind,a,b,c,d,rho,legend]=cellInfo[key];
            const dot=([cx,cy],second=false)=>draw('circle',{cx:cx,cy:cy,r:second?7:6,
                'data-site':second?'second':'first',fill:second?'var(--info)':'var(--accent)',
                stroke:'var(--surface)','stroke-width':1.3});
            if(key==='hex'){
                const ring=y=>Array.from({length:6},(_,i)=>[164+112*Math.cos(i*Math.PI/3),y+48*Math.sin(i*Math.PI/3)]);
                const top=ring(122),bottom=ring(274),mid=ring(198);
                top.forEach((p,i)=>{
                    line(p,top[(i+1)%6]);line(bottom[i],bottom[(i+1)%6],i>=3);
                    line(p,bottom[i],i>3);
                });
                [...top,...bottom,[164,122],[164,274]].forEach(p=>dot(p));
                for(const i of [0,2,4])dot([(164+mid[i][0]+mid[i+1][0])/3,(198+mid[i][1]+mid[i+1][1])/3],true);
            }else{
                // Fractional coordinates in the conventional cubic cell.
                const project=([x,y,z])=>[48+164*x+68*z,143+164*y-56*z];
                const sites=[],inner=[];
                for(const x of [0,.5,1])for(const y of [0,.5,1])for(const z of [0,.5,1]){
                    const pt=[x,y,z],h=pt.filter(t=>t===.5).length;
                    if(h===0){
                        for(let k=0;k<3;k++)if(pt[k]===0){
                            const end=pt.slice();end[k]=1;
                            line(project(pt),project(end),pt.every((v,i)=>k===i||v===[0,1,1][i]));
                        }
                    }
                    if(h===0||(h===2&&key!=='CsCl'))sites.push(pt);
                    if((key==='NaCl'&&h===1)||((key==='NaCl'||key==='CsCl')&&h===3))inner.push(pt);
                }
                if(key==='CaF2'||key==='diamond'){
                    for(const x of [.25,.75])for(const y of [.25,.75])for(const z of [.25,.75]){
                        if(key==='CaF2'||(x+y+z)%1===.75)inner.push([x,y,z]);
                    }
                }
                if(key==='diamond')for(const u of inner)for(const v of sites){
                    const dist2=u.reduce((s,f,i)=>s+(f-v[i])*(f-v[i]),0);
                    if(dist2===3/16)line(project(u),project(v),false,'info',1.3);
                }
                sites.forEach(pt=>dot(project(pt)));
                inner.forEach(pt=>dot(project(pt),true));
            }
            el('mast').textContent=name;
            el('key').textContent=legend;
            el('out1').textContent=name+'  '+kind;
            el('out2').textContent=d;
            right(kind,a,b,c,d,'ρ = '+rho,key==='hex'?'V = (3√3/2) a²h × 10⁻³⁰':'V = a³ × 10⁻³⁰');
            el('caption').textContent=(key==='hex'?'六棱柱以底面边长 a 和高 h 计。每个顶点由六个这样的单元共享。':
                '用常规立方晶胞计数，棱长为 a。外框表示晶胞边界。')+'长度以 pm 计，V 以 cm³ 计，M 为按化学式计算的摩尔质量。';
        }
        function update(){
            while(g.firstChild)g.removeChild(g.firstChild);
            const isMol=_gs('vc-tab',tab0)==='vsepr';
            loneButton.style.display=isMol?'inline-flex':'none';
            loneButton.setAttribute('aria-pressed',String(lone));
            loneButton.textContent=lone?'隐藏孤电子对':'标出孤电子对';
            el('cell').style.display=isMol?'none':'inline-flex';
            el('mol').style.display=isMol?'inline-flex':'none';
            if(isMol)molecule(_gs('vc-mol',mol0));else crystal(_gs('vc-cell',cell0));
        }
        _bs('vc-tab',update);_bs('vc-mol',update);_bs('vc-cell',update);
        loneButton.addEventListener('click',()=>{lone=!lone;update();});
        document.getElementById('vc-reset').addEventListener('click',()=>{
            _ss('vc-tab',tab0);_ss('vc-mol',mol0);_ss('vc-cell',cell0);lone=false;update();
        });
        update();
        })();
        """
    )
    return _doc(
        register="blueprint",
        title="分子空间结构与晶胞均摊",
        subtitle="分子中数成键方向和孤电子对，晶胞中数不同位置的粒子。",
        body_html=body,
        script_js=js,
    )
