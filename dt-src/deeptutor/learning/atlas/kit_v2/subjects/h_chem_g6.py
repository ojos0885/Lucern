"""High School Chemistry Batch G6 Kit v2 interactive template builders (2 templates).

Uses the shared Kit shell and the science label dictionary.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from ..shell import (
    _JS_SEG_HELPER,
    _defs_4layer_extra,
    _doc,
    _safe_float,
    _safe_int,
    _safe_str,
    _seg_group,
    _slider,
)
from .h_chem_kit_text import bilingual

H_CHEM_G6_TEMPLATE_IDS: tuple[str, ...] = (
    "chem_organic_retrosyn_mech_v1",
    "chem_ionic_coexist_mole_v1",
)


@bilingual("chem_organic_retrosyn_mech_v1")
def _build_chem_organic_retrosyn_mech(params: dict[str, Any]) -> str:
    mode = _safe_str(params.get("mode"), "sn2_sn1")
    if mode not in ("sn2_sn1", "elim_add", "ester_retro"):
        mode = "sn2_sn1"
    step = _safe_int(params.get("step"), 1, lo=1, hi=4)
    temp = _safe_int(params.get("temp"), 60, lo=20, hi=180)

    seg_mode = _seg_group(
        "orm-mode",
        "选择有机反应机理或逆合成路径",
        [
            ("sn2_sn1", "亲核取代拓展"),
            ("elim_add", "乙醇脱水"),
            ("ester_retro", "酯化与逆合成"),
        ],
        mode,
    )
    body = f"""<section class="ctrl-bar">
  {seg_mode}
  {_slider("orm-step", "读图位置", "orm-sv", f"第 {step} 项", 1, 4, step, "切换四个读图位置")}
  <div id="orm-thermal">
    {_slider("orm-temp", "比较温度", "orm-tv", f"{temp} ℃", 20, 180, temp, "选择乙醇脱水的比较温度")}
    <button type="button" id="orm-low">140 ℃</button>
    <button type="button" id="orm-high">170 ℃</button>
  </div>
  <button type="button" id="orm-substrate" aria-pressed="false">改看叔丁基溴</button>
  <button type="button" id="orm-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <span class="lk-kpi" id="orm-k1">观察底物</span>
  <span class="lk-kpi" id="orm-k2">分析键的变化</span>
  <span class="lk-kpi" id="orm-k3">判断产物</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="亲核取代、乙醇脱水与乙酸乙酯合成">
      <title>有机反应中的断键与成键</title>
      <desc>上方四个位置是读图线索。下方显示取代反应势能示意、乙醇两种脱水方式或标记氧原子的去向。</desc>
      {_defs_4layer_extra("orm", 640, 400)}
      <rect width="640" height="400" rx="10" fill="var(--surface)" stroke="var(--border)"/>
      <g data-s="1">
        <path d="M86 52 H554" stroke="var(--border-bright)" stroke-width="2"/>
        {"".join(f'<rect x="{24 + 156 * i}" y="30" width="124" height="44" rx="6" fill="var(--bg)" stroke="var(--border-bright)"/><text class="th" id="orm-box{i}" x="{86 + 156 * i}" y="57" text-anchor="middle"></text>' for i in range(4))}
        <rect id="orm-hl" x="24" y="30" width="124" height="44" rx="6" fill="none" stroke="var(--accent)" stroke-width="2.4"/>
        <text class="th" id="orm-tit" x="320" y="110" text-anchor="middle"></text>
      </g>
      <g id="orm-energy-g" data-s="2">
        <path d="M62 303 V145 M62 303 H366" stroke="var(--text)" fill="none" stroke-width="1.6"/>
        <text class="ts" x="36" y="148">E</text>
        <text class="ts" x="215" y="329" text-anchor="middle">反应历程</text>
        <path id="orm-epath" d="" fill="none" stroke="var(--accent)" stroke-width="2.6"/>
        <circle id="orm-edot" cx="80" cy="245" r="6" fill="var(--info)" stroke="var(--surface)" stroke-width="1.6"/>
        <text id="orm-path" class="th" x="490" y="182" text-anchor="middle"></text>
        <text id="orm-rate" class="th" x="490" y="232" text-anchor="middle"></text>
        <text id="orm-note" class="ts" x="490" y="282" text-anchor="middle"></text>
      </g>
      <g id="orm-ethanol" data-s="2" style="display:none">
        <text class="th" x="115" y="235" text-anchor="middle">CH₃CH₂OH</text>
        <path id="orm-upper" d="M170 230 H210 V171 H370" stroke="var(--info)" fill="none" stroke-width="2" marker-end="url(#orm-ah-i)"/>
        <path id="orm-lower" d="M210 230 V289 H370" stroke="var(--accent)" fill="none" stroke-width="2" marker-end="url(#orm-ah-a)"/>
        <text class="ts" x="290" y="158" text-anchor="middle">约 140 ℃</text>
        <text class="ts" x="290" y="313" text-anchor="middle">约 170 ℃</text>
        <text class="th" x="489" y="175" text-anchor="middle">CH₃CH₂OCH₂CH₃</text>
        <text class="ts" x="489" y="204" text-anchor="middle">分子间脱水成醚</text>
        <text class="th" x="489" y="294" text-anchor="middle">CH₂=CH₂</text>
        <text class="ts" x="489" y="323" text-anchor="middle">分子内消去成烯</text>
      </g>
      <g id="orm-label" data-s="2" style="display:none">
        <text class="th" x="300" y="169" style="text-anchor:end">CH₃C(=O)</text>
        <path d="M303 164 H337" stroke="var(--text)" stroke-width="1.8"/>
        <text class="th" x="340" y="169" style="text-anchor:start">¹⁸OCH₂CH₃</text>
        <path d="M320 135 V191" stroke="var(--accent)" stroke-width="2" stroke-dasharray="4 3"/>
        <path d="M320 202 V227 M320 227 H168 V260 M320 227 H472 V260" stroke="var(--info)" fill="none" stroke-width="2"/>
        <text class="th" x="168" y="284" text-anchor="middle">CH₃COOH</text>
        <text class="ts" x="168" y="314" text-anchor="middle">提供乙酰基</text>
        <text class="th" x="472" y="284" text-anchor="middle">CH₃CH₂¹⁸OH</text>
        <text class="ts" x="472" y="314" text-anchor="middle">醇氧进入酯基</text>
      </g>
      <text id="orm-caption" class="th" data-s="3" x="320" y="371" text-anchor="middle"></text>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span><span id="orm-detail"></span></figcaption>
  <ol class="ve-cap">
    <li>取代机理为拓展内容。底物结构、亲核试剂、溶剂与温度共同影响反应。势能曲线只示意取代过程，四个读图位置不等于四步基元反应。</li>
    <li>乙醇在浓硫酸作用下脱水，约 140 ℃ 和约 170 ℃ 是比较两条反应途径的典型条件。实际产物分布还与浓度等因素有关。</li>
    <li>用乙酸与乙醇的酯化说明氧的来源。标记乙醇中的氧，忽略同位素交换时标记氧进入乙酸乙酯。酸催化能加快正、逆反应，不能改变同温平衡常数。</li>
  </ol>
</figure>"""
    js = (
        "(function(){"
        + _JS_SEG_HELPER
        + f"const mode0='{mode}',step0={step},temp0={temp};"
        + """
        const el=id=>document.getElementById('orm-'+id);
        const step=document.getElementById('orm-step'),temp=document.getElementById('orm-temp'),flip=document.getElementById('orm-substrate');
        let tertiary=false;
        function update(){
            const mode=_gs('orm-mode',mode0),i=+step.value-1,t=+temp.value;
            const sub=mode==='sn2_sn1',alcohol=mode==='elim_add';
            document.getElementById('orm-thermal').style.display=alcohol?'block':'none';
            flip.style.display=sub?'inline-flex':'none';
            flip.textContent=tertiary?'改看溴甲烷':'改看叔丁基溴';
            flip.setAttribute('aria-pressed',String(tertiary));
            el('energy-g').style.display=sub?'inline':'none';
            el('ethanol').style.display=alcohol?'inline':'none';
            el('label').style.display=mode==='ester_retro'?'inline':'none';
            el('hl').setAttribute('x',24+156*i);
            el('sv').textContent='第 '+(i+1)+' 项';
            el('tv').textContent=t+' ℃';
            let steps,notes,kpis,detail,title;
            // Rate profiles are schematic. Temperature does not select the substrate.
            const sn1=tertiary,ether=t===140,ene=t===170;
            el('epath').setAttribute('d',sn1?'M80 245 C120 245 126 149 164 149 S195 218 224 218 S251 186 274 186 S313 273 352 273':
                'M80 245 C110 245 121 218 140 202 S184 149 215 149 S304 273 352 273');
            const [x,y]=(sn1?[[80,245],[164,149],[274,186],[352,273]]:[[80,245],[140,202],[215,149],[352,273]])[i];
            el('edot').setAttribute('cx',x);el('edot').setAttribute('cy',y);
            el('upper').setAttribute('stroke-width',ether?4:1.8);
            el('lower').setAttribute('stroke-width',ene?4:1.8);
            if(!sub)el('path').textContent=el('rate').textContent=el('note').textContent='';
            if(sub){
                title=sn1?'叔丁基溴在水中溶剂解':'氢氧根取代溴甲烷中的溴';
                steps=sn1?['叔丁基溴','碳溴键异裂','水进攻','脱质子']:['溴甲烷','背面靠近','过渡态','甲醇'];
                notes=sn1?['叔碳连接三个甲基','异裂产生碳正离子和溴离子','水分子的氧提供孤电子对','脱去质子得到叔丁醇']:
                    ['羟基取代溴原子','氢氧根从离去基团背面进攻','碳氧键形成与碳溴键断裂协同','产物甲醇没有手性碳'];
                kpis=sn1?['SN1 取代','平面碳正离子中间体','叔丁醇']:['SN2 取代','一步协同反应','甲醇'];
                el('path').textContent=sn1?'先解离，再被水捕获':'一个过渡态';
                el('rate').textContent=sn1?'v = k c(RBr)':'v = k c(CH₃Br)c(OH⁻)';
                el('note').textContent=sn1?'末端质子转移未单独画出':'无碳正离子中间体';
                detail=sn1?'叔丁基溴的中心碳连着三个相同的甲基，不能据此声称得到外消旋体。图中只分析其取代路径。':
                    'CH₃Br + OH⁻ —水溶液、加热→ CH₃OH + Br⁻。若反应中心是手性碳，背面进攻会使其空间构型翻转。溴甲烷的三个氢相同。';
            }else if(alcohol){
                title='乙醇在浓硫酸作用下的两种脱水方式';
                steps=['识别羟基','比较条件','定位断键','核对原子'];
                notes=['乙醇有羟基和相邻碳上的氢','两个典型温度对应不同主产物',
                    ether?'两个乙基之间通过氧原子连接':ene?'相邻碳之间形成双键':'先比较分子内与分子间脱水',
                    ether?'两分子乙醇失去一分子水':ene?'一分子乙醇失去一分子水':'两种途径均生成水'];
                kpis=[t+' ℃',ene?'分子内脱水':ether?'分子间脱水':'仅凭温度不能断定主产物',
                    ene?'CH₂=CH₂（乙烯）':ether?'CH₃CH₂OCH₂CH₃（乙醚）':'选 140 ℃ 或 170 ℃ 对照'];
                detail=ene?'CH₃CH₂OH —浓硫酸、170 ℃→ CH₂=CH₂↑ + H₂O。断开碳氧键和相邻碳上的碳氢键，形成碳碳双键。':
                    ether?'2CH₃CH₂OH —浓硫酸、140 ℃→ CH₃CH₂OCH₂CH₃ + H₂O。注意乙醇的系数。':
                    '图中只对照两个典型温度。两条路径会竞争，不能按任意一条温度分界线推断产物。';
            }else{
                title='从标记的乙酸乙酯逆推原料';
                steps=['识别酯基','选断键处','还原为原料','追踪氧'];
                notes=['找出羰基碳与相邻的氧','在羰基碳与醇氧之间断开','乙酸和乙醇分别提供两个碳','标记氧仍与乙基相连'];
                kpis=['乙酸乙酯','酸催化，加热','乙醇中的氧进入酯基'];
                detail='CH₃COOH + CH₃CH₂OH —浓硫酸、加热⇌ CH₃COOCH₂CH₃ + H₂O。图中逆推的是原料，反应式按合成方向书写。';
            }
            steps.forEach((name,j)=>el('box'+j).textContent=name);
            kpis.forEach((name,j)=>el('k'+(j+1)).textContent=name);
            el('tit').textContent=title;el('caption').textContent=notes[i];el('detail').textContent=detail;
        }
        _bs('orm-mode',update);
        [step,temp].forEach(s=>s.addEventListener('input',update));
        flip.addEventListener('click',()=>{tertiary=!tertiary;update();});
        document.getElementById('orm-low').addEventListener('click',()=>{temp.value='140';update();});
        document.getElementById('orm-high').addEventListener('click',()=>{temp.value='170';update();});
        document.getElementById('orm-reset').addEventListener('click',()=>{
            _ss('orm-mode',mode0);tertiary=false;step.value=String(step0);temp.value=String(temp0);update();
        });
        update();
        })();
        """
    )
    return _doc(
        register="blueprint",
        title="有机反应中的断键与成键",
        subtitle="比较取代反应、乙醇脱水与酯化反应，追踪产物中的原子来自哪里。",
        body_html=body,
        script_js=js,
    )


@bilingual("chem_ionic_coexist_mole_v1")
def _build_chem_ionic_coexist_mole(params: dict[str, Any]) -> str:
    mode = _safe_str(params.get("mode"), "coexist")
    if mode not in ("coexist", "na_stp"):
        mode = "coexist"
    ph_env = _safe_str(params.get("ph_env"), "acid")
    if ph_env not in ("acid", "neutral", "alkali", "fe3_oxid"):
        ph_env = "acid"
    n_mol = _safe_float(params.get("n_mol"), 1.0, 0.5, 4.0)
    n_step = 10.0 ** -max(2, len(str(n_mol).partition(".")[2]))
    temp_cond = _safe_str(params.get("temp_cond"), "stp")
    if temp_cond not in ("stp", "non_stp", "liquid"):
        temp_cond = "stp"

    seg_mode = _seg_group(
        "icm-mode",
        "切换离子共存或气体摩尔体积",
        [("coexist", "离子能否大量共存"), ("na_stp", "分子数与气体体积")],
        mode,
    )
    seg_ph = _seg_group(
        "icm-ph",
        "选择溶液酸碱或氧化还原环境",
        [
            ("acid", "稀硫酸"),
            ("neutral", "中性水起始"),
            ("alkali", "强碱性"),
            ("fe3_oxid", "含 Fe³⁺"),
        ],
        ph_env,
    )
    seg_color = _seg_group(
        "icm-color",
        "选择是否要求溶液无色",
        [("any", "不限颜色"), ("clear", "要求无色")],
        "any",
    )
    seg_cond = _seg_group(
        "icm-cond",
        "选择标准状况与物质聚集态",
        [("stp", "标况 N₂"), ("non_stp", "25 ℃ 的 N₂"), ("liquid", "标况 CCl₄")],
        temp_cond,
    )
    rows = []
    for i in range(6):
        y = 103 + 43 * i
        rows.append(f"""
        <g id="icm-row{i}">
          <line x1="40" x2="600" y1="{y + 16}" y2="{y + 16}" stroke="var(--border)"/>
          <circle id="icm-status{i}" cx="193" cy="{y - 5}" r="5" fill="var(--ok)"/>
          <text id="icm-set{i}" x="105" y="{y}" text-anchor="middle" class="th"></text>
          <text id="icm-result{i}" x="250" y="{y}" text-anchor="middle" class="th"></text>
          <text id="icm-why{i}" x="455" y="{y}" text-anchor="middle" class="ts"></text>
        </g>""")
    body = f"""<section class="ctrl-bar">
  {seg_mode}
  {seg_ph}
  {seg_color}
  <div id="icm-gas">
    {_slider("icm-n", "物质的量 n", "icm-nv", f"{n_mol:g} mol", 0.5, 4.0, n_mol, "调节物质的量 n", step=n_step)}
    {seg_cond}
  </div>
  <button type="button" id="icm-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <span class="lk-kpi" id="icm-k1">判断题设条件</span>
  <span class="lk-kpi" id="icm-k2"></span>
  <span class="lk-kpi" id="icm-k3"></span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="离子大量共存与气体摩尔体积的适用条件">
      <title>离子大量共存与气体摩尔体积</title>
      <desc>每一行都是一次独立的离子共存判断。分子数视图对照同样物质的量在不同温度或物态下的体积计算。</desc>
      {_defs_4layer_extra("icm", 640, 400)}
      <rect width="640" height="400" rx="10" fill="var(--surface)" stroke="var(--border)"/>
      <text class="th" id="icm-title" x="320" y="34" text-anchor="middle"></text>
      <g id="icm-g-coex" data-s="1">
        <rect x="30" y="50" width="580" height="30" rx="5" fill="url(#icm-wash-i)"/>
        <text x="105" y="70" class="ts" text-anchor="middle">待判离子</text>
        <text x="250" y="70" class="ts" text-anchor="middle" id="icm-criterion">能否大量共存</text>
        <text x="455" y="70" class="ts" text-anchor="middle">理由</text>
        {"".join(rows)}
      </g>
      <g id="icm-g-na" style="display:none" data-s="2">
        <path d="M70 271 H279 M361 271 H570 M320 71 V309" fill="none" stroke="var(--border-bright)" stroke-width="1.5"/>
        <text class="th" x="174" y="78" text-anchor="middle">体积 / L</text>
        <text class="th" x="465" y="78" text-anchor="middle">分子数 / 10²³</text>
        <rect id="icm-vol-bar" x="127" y="130" width="94" height="141" rx="5" fill="url(#icm-wash-i)" stroke="var(--info)" stroke-width="2"/>
        <rect id="icm-na-bar" x="418" y="130" width="94" height="141" rx="5" fill="url(#icm-wash-a)" stroke="var(--accent)" stroke-width="2"/>
        <text id="icm-missing" x="174" y="189" class="th" text-anchor="middle">需要液体密度</text>
        <text class="th" id="icm-vol" x="174" y="300" text-anchor="middle"></text>
        <text class="th" id="icm-count" x="465" y="300" text-anchor="middle"></text>
        <text class="ts" id="icm-factor" x="174" y="332" text-anchor="middle"></text>
        <text class="ts" x="465" y="332" text-anchor="middle">每摩尔约有 6.022 × 10²³ 个分子</text>
      </g>
      <text class="th" id="icm-foot" x="320" y="377" text-anchor="middle"></text>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span><span id="icm-context"></span></figcaption>
  <ol class="ve-cap">
    <li>先读题设给出的介质，再逐组判断是否发生沉淀、酸碱、络合或氧化还原反应。只知道显酸性，不能自行假定含硝酸根。铝遇强碱溶液也能放出氢气。</li>
    <li>按中学近似，标准状况为 0 ℃、约 101 kPa，气体摩尔体积约为 22.4 L/mol。H₂O、CCl₄、SO₃ 在该条件下均为非气态，不能这样换算。</li>
    <li>先指定微粒种类，再用 N = nN<sub>A</sub> 求数目。这里计数的是氮分子或四氯化碳分子。每摩尔氮分子含 2 mol 氮原子。</li>
  </ol>
</figure>"""
    js = (
        "(function(){"
        + _JS_SEG_HELPER
        + f"const mode0='{mode}',env0='{ph_env}',n0={n_mol},cond0='{temp_cond}';"
        + """
        const el=id=>document.getElementById('icm-'+id);
        const slider=document.getElementById('icm-n');
        // Rows are independent. No spectator ion from one row is carried to another.
        const sets={
            acid:['足量稀硫酸',[
                ['Na⁺、Cl⁻',true,'没有明显反应'],
                ['OH⁻',false,'与氢离子生成水'],
                ['HCO₃⁻',false,'酸化后放出二氧化碳'],
                ['Ba²⁺',false,'硫酸钡沉淀'],
                ['Fe²⁺、Na⁺',true,'隔绝空气，未加氧化剂','可共存，亚铁离子显浅绿色'],
                ['Fe²⁺、NO₃⁻',false,'酸性条件下硝酸根氧化亚铁离子']
            ]],
            neutral:['以 25 ℃ 的中性水为溶剂',[
                ['Ag⁺、Cl⁻',false,'氯化银沉淀'],
                ['Na⁺、NO₃⁻',true,'硝酸钠易溶'],
                ['Ba²⁺、SO₄²⁻',false,'硫酸钡沉淀'],
                ['Cu²⁺、NO₃⁻',true,'硝酸铜易溶','可共存，铜离子显蓝色'],
                ['Ca²⁺、CO₃²⁻',false,'碳酸钙沉淀'],
                ['K⁺、SO₄²⁻',true,'没有明显反应']
            ]],
            alkali:['足量氢氧化钠溶液',[
                ['K⁺、CO₃²⁻',true,'可溶性碳酸盐'],
                ['NH₄⁺',false,'与氢氧根反应，生成弱碱'],
                ['HCO₃⁻',false,'与氢氧根反应生成碳酸根'],
                ['Fe³⁺',false,'氢氧化铁沉淀'],
                ['Al³⁺',false,'碱过量，生成四羟基合铝酸根'],
                ['Cl⁻、NO₃⁻',true,'不消耗氢氧根']
            ]],
            fe3_oxid:['酸性溶液含足量 Fe³⁺',[
                ['I⁻',false,'碘离子被铁离子氧化'],
                ['SCN⁻',false,'与铁离子络合，溶液显红色'],
                ['Fe²⁺',true,'无其他氧化剂时可同时存在'],
                ['K⁺、Na⁺',true,'不与铁离子发生氧化还原反应'],
                ['OH⁻',false,'消耗氢离子，也能沉淀铁离子'],
                ['CO₃²⁻',false,'酸性条件下生成二氧化碳']
            ]]
        };
        function coexist(active){
            const env=_gs('icm-ph',env0);
            const [name,rows]=sets[env];
            const clear=_gs('icm-color','any')==='clear';
            const mediumColor=env==='fe3_oxid'?'可共存，但含铁离子的介质有色':'';
            el('criterion').textContent=clear?'是否符合题设':'能否大量共存';
            let good=0;
            rows.forEach(([candidate,compatible,why,ionColor],i)=>{
                const exclusion=clear && compatible && (mediumColor || ionColor);
                const ok=compatible && !exclusion;
                if(ok)good++;
                el('status'+i).setAttribute('fill',ok?'var(--ok)':'var(--risk)');
                el('set'+i).textContent=active?candidate:'';
                const result=clear?(ok?'符合':'不符'):(ok?'能':'不能');
                el('result'+i).textContent=active?result:'';
                el('why'+i).textContent=active?(exclusion || why):'';
            });
            if(!active)return;
            el('k1').textContent=el('title').textContent=name;
            el('k2').textContent=good+(clear?' 组符合题设':' 组能大量共存');
            el('k3').textContent=(rows.length-good)+(clear?' 组不符':' 组不能大量共存');
            el('foot').textContent=clear?'先判大量共存，再判溶液是否无色':'逐行独立判断，不能跨行合并';
            const premise=env==='neutral'?'中性只描述起始的水，溶解后 pH 可改变。':'';
            el('context').textContent=premise+'各行独立，忽略无色且不参与反应的配对离子，不额外引入氧化剂或还原剂。'+
                (clear?'按常见水溶液中大量离子的颜色判断，原有介质也须无色。':'');
        }
        function amount(active){
            const cond=_gs('icm-cond',cond0),n=+slider.value;
            const stp=cond==='stp',liquid=cond==='liquid';
            const vm=liquid?null:(stp?22.4:24.5);
            const volume=liquid?null:n*vm;
            el('nv').textContent=n+' mol';
            el('vol-bar').style.display=liquid?'none':'inline';
            el('missing').style.display=liquid?'inline':'none';
            for(const [id,h] of [['vol-bar',liquid?0:volume*1.65],['na-bar',n*40]]){
                el(id).setAttribute('height',h);el(id).setAttribute('y',271-h);
            }
            if(!active){
                el('vol').textContent=el('count').textContent=el('factor').textContent='';
                return;
            }
            const name=liquid?'液态 CCl₄':'气态 N₂';
            el('k1').textContent=(stp||liquid?'0 ℃':'25 ℃')+'，约 101 kPa';
            el('k2').textContent=n+' mol '+name;
            el('k3').textContent=el('vol').textContent=liquid?'体积不能由 22.4 换算':'约 '+volume.toFixed(1)+' L';
            el('count').textContent='约 '+(6.022*n).toFixed(3)+' × 10²³ 个';
            el('title').textContent=el('k1').textContent+'   '+name;
            el('factor').textContent=liquid?'V = m / ρ':'气体摩尔体积约 '+vm+' L/mol';
            el('foot').textContent=liquid?'标况下四氯化碳为液体':stp?'标准状况下的气体':'同压升温，同量气体体积增大';
            el('context').textContent='左图和右图分别按体积和分子数计量，纵轴单位不同。理想气体在 25 ℃、约 101 kPa 时摩尔体积约 24.5 L/mol。液体体积可由质量和密度求得。';
        }
        function update(){
            const test=_gs('icm-mode',mode0)==='coexist';
            el('ph').style.display=test?'inline-flex':'none';
            el('color').style.display=test?'inline-flex':'none';
            document.getElementById('icm-gas').style.display=test?'none':'block';
            el('g-coex').style.display=test?'inline':'none';
            el('g-na').style.display=test?'none':'inline';
            coexist(test);
            amount(!test);
        }
        _bs('icm-mode',update);_bs('icm-ph',update);_bs('icm-color',update);_bs('icm-cond',update);
        slider.addEventListener('input',update);
        document.getElementById('icm-reset').addEventListener('click',()=>{
            _ss('icm-mode',mode0);_ss('icm-ph',env0);_ss('icm-color','any');
            _ss('icm-cond',cond0);slider.value=String(n0);update();
        });
        update();
        })();
        """
    )
    return _doc(
        register="instrument",
        title="离子大量共存与气体摩尔体积",
        subtitle="先找题目中的介质、温度、压强和物态，再选择判断依据。",
        body_html=body,
        script_js=js,
    )


@bilingual("chem_salt_purify_lab_v1")
def _build_chem_salt_purify_lab(params: dict[str, Any]) -> str:
    mode = _safe_str(params.get("mode"), "brine_purify")
    if mode not in ("brine_purify", "sulfate_test", "cation_sep"):
        mode = "brine_purify"
    step = _safe_int(params.get("step", 2), 2, lo=1, hi=4)
    # Match the selected stage on first paint. Keep explicit wrong choices for practice.
    default_reagent = {
        "brine_purify": ("BaCl2", "NaOH", "Na2CO3", "HCl"),
        "sulfate_test": ("HCl", "BaCl2", "BaCl2", "HCl"),
        "cation_sep": ("NaOH", "NaOH", "NaOH", "NaOH"),
    }[mode][step - 1]
    reagent = _safe_str(params.get("reagent"), default_reagent)
    if reagent not in ("BaCl2", "NaOH", "Na2CO3", "HCl"):
        reagent = default_reagent
    seg_mode = _seg_group(
        "csp-mode",
        "切换粗盐提纯与离子除杂检验实验",
        [
            ("brine_purify", "粗盐提纯除杂"),
            ("sulfate_test", "SO₄²⁻ 检验顺序"),
            ("cation_sep", "镁离子与铵根"),
        ],
        mode,
    )
    seg_reag = _seg_group(
        "csp-reag",
        "判断当前步骤应选的试剂",
        [("NaOH", "NaOH"), ("BaCl2", "BaCl₂"), ("Na2CO3", "Na₂CO₃"), ("HCl", "稀 HCl")],
        reagent,
    )
    body = f"""<section class="ctrl-bar">
  {seg_mode}
  {seg_reag}
  {_slider("csp-step", "操作步序", "csp-step-v", f"第 {step} 步", 1, 4, step, "调整除杂步序")}
  <button type="button" id="csp-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <span class="lk-kpi" id="csp-k1">确定检验或除杂目标</span>
  <span class="lk-kpi" id="csp-k2">观察流程</span>
  <span class="lk-kpi" id="csp-k3"></span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="粗盐除杂、硫酸根检验与阳离子鉴别">
      <title>从目的和前一步产物选择试剂</title>
      <desc>左侧为四步流程，右侧标出当前步骤的目的、现象与反应依据。</desc>
      {_defs_4layer_extra("csp", 640, 400)}
      <rect width="640" height="400" rx="10" fill="var(--surface)" stroke="var(--border)"/>
      <g data-s="1">
        <path d="M68 77 V320" stroke="var(--border-bright)" stroke-width="2"/>
        <rect id="csp-current" x="30" y="46" width="222" height="64" rx="8" fill="var(--accent-dim)" fill-opacity="0.45" stroke="var(--accent)" stroke-width="2"/>
        {"".join(f'<circle cx="68" cy="{78 + 80 * i}" r="16" fill="var(--bg)" stroke="var(--info)"/><text class="th" x="68" y="{83 + 80 * i}" text-anchor="middle">{i + 1}</text><text class="th" id="csp-box{i}" x="164" text-anchor="middle" y="{83 + 80 * i}"></text>' for i in range(4))}
      </g>
      <g data-s="2">
        <rect x="272" y="46" width="338" height="304" rx="8" fill="url(#csp-wash-i)" stroke="var(--border-bright)"/>
        <text class="th" id="csp-reason" x="441" y="95" text-anchor="middle"></text>
        <path d="M301 119 H581 M301 264 H581" stroke="var(--border-bright)"/>
        <text class="th" id="csp-evidence" x="441" y="167" text-anchor="middle"></text>
        <text class="ts" id="csp-species" x="441" y="224" text-anchor="middle"></text>
        <text class="th" id="csp-conclude" x="441" y="312" text-anchor="middle"></text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span><span id="csp-comment"></span></figcaption>
  <ol class="ve-cap">
    <li>图中只列一种粗盐除杂顺序。氢氧化钠与氯化钡的次序可以交换。碳酸钠须在氯化钡之后加，才能除去过量钡离子。先过滤再加酸，以免沉淀溶解。</li>
    <li>检验硫酸根时，先处理干扰，再向酸化后的澄清液中加氯化钡。存在亚硫酸根时，硝酸可能将它氧化为硫酸根，导致误判。</li>
    <li>镁盐和铵盐与氢氧化钠作用的现象不同。浓碱加热时，铵根转化为氨气。用湿润的红色石蕊试纸检验，避免碱液飞溅接触试纸。可溶性钡盐有毒，含钡废液须单独收集。</li>
  </ol>
</figure>"""
    js = (
        "(function(){"
        + _JS_SEG_HELPER
        + f"const m0='{mode}',r0='{reagent}',s0={step};"
        + """
        const el=id=>document.getElementById('csp-'+id);
        const slider=document.getElementById('csp-step');
        const flows={
            brine_purify:['除去可溶性杂质',[
                ['先除硫酸根','BaCl2','过量氯化钡','产生白色沉淀','Ba²⁺ + SO₄²⁻ → BaSO₄↓','还要除去多余的钡离子','粗盐先溶解并过滤。取少量澄清上层液，继续加氯化钡溶液，不再产生沉淀说明硫酸根已基本除尽。'],
                ['除去镁离子','NaOH','过量氢氧化钠','产生白色沉淀','Mg²⁺ + 2OH⁻ → Mg(OH)₂↓','滤液中仍可能有碱','这里先加了氯化钡。也可以把前两步交换，但要保证后续还能除去过量试剂。'],
                ['除去钙和钡','Na2CO3','过量碳酸钠','两种碳酸盐均为白色','Ca²⁺ + CO₃²⁻ → CaCO₃↓','滤去全部沉淀','过量的钡离子也被除去。Ba²⁺ + CO₃²⁻ → BaCO₃↓。检查沉淀是否完全时，取少量上层清液另行检验。'],
                ['处理滤液','HCl','向滤液加适量稀盐酸','中和碱并除去碳酸根','CO₃²⁻ + 2H⁺ → CO₂↑ + H₂O','再蒸发结晶','酸也会消耗过量氢氧根。H⁺ + OH⁻ → H₂O。先过滤可防止碳酸盐和氢氧化镁再次溶解。']
            ]],
            sulfate_test:['检验硫酸根',[
                ['另取样品','HCl','先加足量稀盐酸','观察有无气体和沉淀','盐酸不引入硫酸根','先排查干扰','碳酸根、亚硫酸根可能遇酸放出气体。若样品含银离子，盐酸还会引入氯离子使其沉淀。'],
                ['排除干扰','','取酸化后的澄清液','若有沉淀应先滤去','Ag⁺ + Cl⁻ → AgCl↓','不能把氯化银当硫酸钡','若酸化后有气体产生，应使干扰反应充分完成。此时出现白色沉淀，不能据此判断有硫酸根。'],
                ['检验硫酸根','BaCl2','向澄清液滴加氯化钡','观察是否产生白色沉淀','Ba²⁺ + SO₄²⁻ → BaSO₄↓','钡离子是检验试剂','在常见干扰已排除的前提下，若生成不溶于稀盐酸的白色沉淀，说明样品中有硫酸根。'],
                ['判断结果','','核对阳性证据','白色沉淀在酸化后新生成','硫酸钡难溶于稀盐酸','检查对照和加药顺序','不能用硫酸酸化待测液，否则试剂本身引入了待检离子。未见沉淀也可能是浓度过低。']
            ]],
            cation_sep:['辨认镁离子与铵根',[
                ['分取样品','','限定待测离子','样品分成两份','只考虑镁盐、铵盐及二者混合物','两份样品分别检验','所给样品为氯化物溶液，排除其他能与碱生成白色沉淀或释放碱性气体的物质。'],
                ['第一份检镁','NaOH','滴加氢氧化钠溶液','有镁离子则出现白色沉淀','Mg²⁺ + 2OH⁻ → Mg(OH)₂↓','过量碱中沉淀不溶','在限定的样品范围内，若生成不溶于过量氢氧化钠的白色沉淀，说明有镁离子。'],
                ['第二份检铵','NaOH','加浓氢氧化钠溶液并加热','有铵根则放出氨气','NH₄⁺ + OH⁻ —加热→ NH₃↑ + H₂O','用湿润红色石蕊试纸检验','氨气使湿润的红色石蕊试纸变蓝。试纸应接触逸出的气体，不能接触碱性液滴。'],
                ['汇总证据','','对照两份样品','白色沉淀对应镁离子','氨气对应铵根','两项均阳性说明二者都有','判断离子的证据来自两个独立观察。不要通过直接嗅闻来确认气体。']
            ]]
        };
        const names={NaOH:'NaOH',BaCl2:'BaCl₂',Na2CO3:'Na₂CO₃',HCl:'稀盐酸'};
        function update(){
            const [target,rows]=flows[_gs('csp-mode',m0)], i=+slider.value-1;
            const [stage,expected,reason,evidence,species,conclusion,explanation]=rows[i];
            const choice=_gs('csp-reag',r0);
            el('step-v').textContent='第 '+(i+1)+' 步';
            el('current').setAttribute('y',46+80*i);
            el('reag').style.display=expected?'inline-flex':'none';
            el('k1').textContent=target;
            el('k2').textContent=stage;
            el('k3').textContent=!expected?'本步无需加试剂':names[choice]+(choice===expected?' 符合本步目的':' 与图示步骤不符');
            rows.forEach((r,j)=>el('box'+j).textContent=r[0]);
            el('reason').textContent=reason;el('evidence').textContent=evidence;
            el('species').textContent=species;el('conclude').textContent=conclusion;
            el('comment').textContent=explanation;
        }
        _bs('csp-mode',update);_bs('csp-reag',update);
        slider.addEventListener('input',update);
        document.getElementById('csp-reset').addEventListener('click',()=>{_ss('csp-mode',m0);_ss('csp-reag',r0);slider.value=String(s0);update();});
        update();
        })();
        """
    )
    return _doc(
        register="paper",
        title="粗盐除杂与离子检验",
        subtitle="按图示目的选择试剂，解释上一种试剂过量时应如何处理。",
        body_html=body,
        script_js=js,
    )


@bilingual("chem_conc_acid_lab_v1")
def _build_chem_conc_acid_lab(params: dict[str, Any]) -> str:
    acid = _safe_str(params.get("acid"), "conc_H2SO4")
    if acid not in ("conc_H2SO4", "conc_HNO3", "dilute_HNO3", "dilute_H2SO4"):
        acid = "conc_H2SO4"
    metal = _safe_str(params.get("metal"), "Cu")
    if metal not in ("Cu", "Fe", "C"):
        metal = "Cu"
    heated = bool(params.get("heated", True))
    seg_acid = _seg_group(
        "cca-acid",
        "选择浓稀硫酸或硝酸",
        [
            ("conc_H2SO4", "浓 H₂SO₄"),
            ("conc_HNO3", "浓 HNO₃"),
            ("dilute_HNO3", "稀 HNO₃"),
            ("dilute_H2SO4", "稀 H₂SO₄"),
        ],
        acid,
    )
    seg_metal = _seg_group(
        "cca-metal",
        "选择反应单质 (Cu/Fe/C)",
        [("Cu", "铜 Cu"), ("Fe", "铁 Fe"), ("C", "碳 C")],
        metal,
    )
    body = f"""<section class="ctrl-bar">
  {seg_acid}
  {seg_metal}
  <button type="button" id="cca-heat" aria-label="切换加热或常温" aria-pressed="{"true" if heated else "false"}">{"加热" if heated else "常温"}</button>
  <button type="button" id="cca-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <span class="lk-kpi" id="cca-k1">观察反应条件</span>
  <span class="lk-kpi" id="cca-k2"></span>
  <span class="lk-kpi" id="cca-k3"></span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="定量比较铜、铁和碳在不同酸中的反应">
      <title>硫酸和硝酸的浓度与还原产物</title>
      <desc>上方比较哪些元素的价态升降，下方按方程式系数区分酸中硫或氮的去向。无明显反应时不作计量。</desc>
      {_defs_4layer_extra("cca", 640, 400)}
      <rect width="640" height="400" rx="10" fill="var(--surface)" stroke="var(--border)"/>
      <rect width="640" height="400" rx="10" fill="url(#cca-dots)"/>
      <g data-s="1">
        <text class="th" id="cca-tube-t" x="320" y="44" text-anchor="middle"></text>
        <rect x="38" y="71" width="258" height="105" fill="url(#cca-wash-a)" stroke="var(--accent)" rx="8"/>
        <rect x="344" y="71" width="258" height="105" fill="url(#cca-wash-i)" stroke="var(--info)" rx="8"/>
        <text class="ts" id="cca-oxidation" x="167" y="104" text-anchor="middle"></text>
        <text class="th" id="cca-before" x="167" y="147" text-anchor="middle"></text>
        <text class="ts" id="cca-reduction" x="473" y="104" text-anchor="middle"></text>
        <text class="th" id="cca-after" x="473" y="147" text-anchor="middle"></text>
      </g>
      <g id="cca-roles" data-s="2">
        <text class="th" id="cca-source" x="320" y="221" text-anchor="middle"></text>
        <rect id="cca-retained" x="320" y="248" width="262" height="24" fill="var(--info)"/>
        <rect id="cca-reduced" x="58" y="248" width="262" height="24" fill="var(--accent)"/>
        <circle cx="80" cy="305" r="5" fill="var(--accent)"/>
        <text class="ts" id="cca-gas-t" x="96" y="310"></text>
        <circle cx="353" cy="305" r="5" fill="var(--info)"/>
        <text class="ts" id="cca-salt" x="369" y="310"></text>
      </g>
      <text class="th" id="cca-pass" x="320" y="254" text-anchor="middle"></text>
      <text class="th" id="cca-foot" x="320" y="368" text-anchor="middle"></text>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span><span class="pill" id="cca-eq"></span> <span id="cca-stop"></span></figcaption>
  <ol class="ve-cap">
    <li>本图按中学典型反应，假设酸足量且反应时维持给定浓度，只列主要产物。浓硝酸和浓硫酸在常温下可使铁、铝钝化，表面生成致密保护膜。</li>
    <li>铁过量时，剩余铁可继续把三价铁还原成二价铁。铜与热浓硫酸反应使酸变稀，反应可能在酸耗尽前停止。硫、氮的去向按方程式中已消耗的酸计算。</li>
    <li>本图仅作读题分析。二氧化硫和氮氧化物有毒，严禁直接闻气体。浓硫酸稀释放出大量热，应将酸缓慢加入水中并不断搅拌，严禁向浓硫酸中加水。</li>
  </ol>
</figure>"""
    js = (
        "(function(){"
        + _JS_SEG_HELPER
        + f"const a0='{acid}',m0='{metal}',h0={str(heated).lower()};"
        + """
        const el=id=>document.getElementById('cca-'+id);
        const heatButton=document.getElementById('cca-heat');
        const acids={conc_H2SO4:'浓硫酸',dilute_H2SO4:'稀硫酸',conc_HNO3:'浓硝酸',dilute_HNO3:'稀硝酸'};
        // Equation, oxidation state reached, gas, reduced element, number
        // of acid anions reduced and total acid consumed, transferred electrons.
        const cases={
            conc_H2SO4:{
                Cu:['Cu + 2H₂SO₄(浓) —加热→ CuSO₄ + SO₂↑ + 2H₂O',2,'SO₂','S (+6) 降至 +4',1,2,2],
                Fe:['2Fe + 6H₂SO₄(浓) —加热→ Fe₂(SO₄)₃ + 3SO₂↑ + 6H₂O',3,'SO₂','S (+6) 降至 +4',3,6,6],
                C:['C + 2H₂SO₄(浓) —加热→ CO₂↑ + 2SO₂↑ + 2H₂O',4,'CO₂、SO₂','S (+6) 降至 +4',2,2,4]
            },
            conc_HNO3:{
                Cu:['Cu + 4HNO₃(浓) → Cu(NO₃)₂ + 2NO₂↑ + 2H₂O',2,'NO₂','N (+5) 降至 +4',2,4,2],
                Fe:['Fe + 6HNO₃(浓) —加热→ Fe(NO₃)₃ + 3NO₂↑ + 3H₂O',3,'NO₂','N (+5) 降至 +4',3,6,3],
                C:['C + 4HNO₃(浓) —加热→ CO₂↑ + 4NO₂↑ + 2H₂O',4,'CO₂、NO₂','N (+5) 降至 +4',4,4,4]
            },
            dilute_HNO3:{
                Cu:['3Cu + 8HNO₃(稀) → 3Cu(NO₃)₂ + 2NO↑ + 4H₂O',2,'NO','N (+5) 降至 +2',2,8,6],
                Fe:['Fe + 4HNO₃(稀) → Fe(NO₃)₃ + NO↑ + 2H₂O',3,'NO','N (+5) 降至 +2',1,4,3]
            },
            dilute_H2SO4:{
                Fe:['Fe + H₂SO₄(稀) → FeSO₄ + H₂↑',2,'H₂','H (+1) 降至 0',0,1,2]
            }
        };
        let heated=h0;
        function update(){
            const acid=_gs('cca-acid',a0),m=_gs('cca-metal',m0);
            const conc=acid.startsWith('conc'),sulfur=acid.endsWith('H2SO4');
            const passive=m==='Fe'&&conc&&!heated;
            const needsHeat=conc&&(sulfur||m!=='Cu');
            const row=needsHeat&&!heated?null:cases[acid][m];
            heatButton.setAttribute('aria-pressed',String(heated));
            heatButton.textContent=heated?'加热':'常温';
            el('tube-t').textContent=m+' 与足量'+acids[acid]+'  '+(heated?'加热':'常温');
            el('roles').style.display=row?'inline':'none';
            if(!row){
                el('source').textContent=el('gas-t').textContent=el('salt').textContent='';
                el('reduced').setAttribute('width',0);
                el('retained').setAttribute('x',58);
                el('retained').setAttribute('width',0);
                const label=passive?'铁表面钝化':needsHeat?'典型反应需加热':'通常无明显反应';
                el('oxidation').textContent='反应现象';el('before').textContent=label;
                el('reduction').textContent='气体';el('after').textContent='无明显气泡';
                el('pass').textContent=passive?'钝化是化学变化':'不套用其他浓度下的反应式';
                el('k1').textContent=label;el('k2').textContent='无明显气体逸出';
                el('k3').textContent=passive?'浓酸有强氧化性':'核对酸的浓度';
                el('eq').textContent=label;el('foot').textContent='此时不按持续产气反应计算';
                el('stop').textContent=passive?'致密保护膜阻碍反应进一步进行。':
                    needsHeat?'常温下观察不到典型产气反应。':'所列条件下不按放出气体的反应计算。';
                return;
            }
            const [eq,state,gas,reduction,reduced,total,e]=row;
            el('eq').textContent=eq;
            el('k1').textContent=m+' 被氧化';el('k2').textContent='气体产物  '+gas;
            el('k3').textContent=m==='C'?'浓酸表现强氧化性':gas==='H₂'?'氢离子被还原':'体现酸性和强氧化性';
            el('oxidation').textContent='失电子，被氧化';el('before').textContent=m+' 从 0 升至 +'+state;
            el('reduction').textContent='得电子，被还原';el('after').textContent=reduction;
            el('source').textContent='已反应的酸中'+(sulfur?'硫':'氮')+'元素的去向';
            const reducedWidth=524*reduced/total;
            el('reduced').setAttribute('width',reducedWidth);
            el('retained').setAttribute('x',58+reducedWidth);
            el('retained').setAttribute('width',524-reducedWidth);
            el('gas-t').textContent='被还原  '+reduced+' / '+total;
            el('salt').textContent='保留在盐中  '+(total-reduced)+' / '+total;
            el('pass').textContent='';
            el('foot').textContent='按式中系数转移 '+e+' 个电子';
            el('stop').textContent=gas==='NO'?'无色的一氧化氮遇空气会生成红棕色的二氧化氮。':
                gas==='H₂'?'硫元素的价态不变。':m==='C'?'没有相应的盐生成。':'一部分酸中的中心元素被还原，另一部分保持原价态。';
        }
        _bs('cca-acid',update);_bs('cca-metal',update);
        heatButton.addEventListener('click',()=>{heated=!heated;update();});
        document.getElementById('cca-reset').addEventListener('click',()=>{_ss('cca-acid',a0);_ss('cca-metal',m0);heated=h0;update();});
        update();
        })();
        """
    )
    return _doc(
        register="instrument",
        title="单质与不同浓度的硫酸、硝酸",
        subtitle="选择酸、单质与温度条件，对照还原产物，计算转移的电子数。",
        body_html=body,
        script_js=js,
    )


def build_h_chem_g6_builders() -> dict[str, Callable[[dict[str, Any]], str]]:
    return {
        "chem_organic_retrosyn_mech_v1": _build_chem_organic_retrosyn_mech,
        "chem_ionic_coexist_mole_v1": _build_chem_ionic_coexist_mole,
        "chem_salt_purify_lab_v1": _build_chem_salt_purify_lab,
        "chem_conc_acid_lab_v1": _build_chem_conc_acid_lab,
    }


__all__ = ["H_CHEM_G6_TEMPLATE_IDS", "build_h_chem_g6_builders"]
