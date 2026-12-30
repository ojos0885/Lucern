"""Junior chemistry labs for water, separation, atomic structure and combustion.

Uses the shared Kit shell and the science label dictionary.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from ..shell import (
    _JS_SEG_HELPER,
    _defs_4layer_extra,
    _doc,
    _safe_int,
    _safe_str,
    _seg_group,
    _seg_group_extra,
    _slider,
)
from .h_chem_kit_text import bilingual

J_CHEM_G6_TEMPLATE_IDS: tuple[str, ...] = ("jchem_water_electrolysis_lab_v1",)


@bilingual("jchem_water_electrolysis_lab_v1")
def _build_jchem_water_electrolysis_lab(params: dict[str, Any]) -> str:
    mode = _safe_str(params.get("mode"), "electrolysis")
    if mode not in ("electrolysis", "purify", "hard_soft"):
        mode = "electrolysis"
    charge_q = _safe_int(params.get("charge_q"), 3, lo=1, hi=6)
    stage = _safe_int(params.get("stage"), 2, lo=1, hi=4)

    seg_mode = _seg_group(
        "wel-mode",
        "选择水的组成与净化实验模式",
        [
            ("electrolysis", "电解水 2:1 体积"),
            ("purify", "净水方法"),
            ("hard_soft", "硬水软水检验"),
        ],
        mode,
    )
    water = "".join(
        f'<circle data-atom="O" cx="{x}" cy="129" r="15" fill="var(--accent)"/>'
        f'<circle data-atom="H" cx="{x - 18}" cy="144" r="9" fill="var(--info)"/>'
        f'<circle data-atom="H" cx="{x + 18}" cy="144" r="9" fill="var(--info)"/>'
        for x in (419, 524)
    )
    products = "".join(
        f'<circle data-atom="H" cx="{x}" cy="249" r="9" fill="var(--info)"/>'
        for x in (383, 401, 439, 457)
    ) + "".join(
        f'<circle data-atom="O" cx="{x}" cy="249" r="15" fill="var(--accent)"/>' for x in (514, 544)
    )
    body = f"""<section class="ctrl-bar">
  {seg_mode}
  <div id="wel-charge">{_slider("wel-q", "通电量", "wel-qv", f"{charge_q} 份", 1, 6, charge_q, "按相同份数调节通过的电荷量")}</div>
  <div id="wel-stage">{_slider("wel-st", "净水环节", "wel-sv", f"第 {stage} 项", 1, 4, stage, "查看各净水环节的作用")}</div>
  <button type="button" id="wel-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <span class="lk-kpi" id="wel-k1"></span>
  <span class="lk-kpi" id="wel-k2"></span>
  <span class="lk-kpi" id="wel-k3"></span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="电解水的气体体积与分子数、净水方法和硬水鉴别">
      <title>电解水、水的净化与硬水鉴别</title>
      <desc>电解水视图中，两管截面相等，氢气体积是氧气的两倍。右图用两个水分子表示氢、氧原子如何重新组合。</desc>
      {_defs_4layer_extra("wel", 640, 400)}
      <rect width="640" height="400" rx="10" fill="var(--surface)" stroke="var(--border)"/>
      <text class="th" id="wel-title" x="320" y="35" text-anchor="middle"></text>
      <g id="wel-g-el" data-s="1">
        <path d="M320 62 V350" stroke="var(--border-bright)"/>
        <text class="th" x="102" y="75" text-anchor="middle">氢气 H₂</text>
        <text class="th" x="233" y="75" text-anchor="middle">氧气 O₂</text>
        <path d="M76 296 V96 H128 V262 H207 V96 H259 V296 Z" fill="url(#wel-wash-i)" stroke="var(--text)" stroke-width="2"/>
        <rect id="wel-h2-gas" x="78" y="98" width="48" height="72" fill="var(--surface)"/>
        <rect id="wel-o2-gas" x="209" y="98" width="48" height="36" fill="var(--surface)"/>
        <rect id="wel-h2-liq" x="78" y="170" width="48" height="90" fill="var(--info)" fill-opacity=".24"/>
        <rect id="wel-o2-liq" x="209" y="134" width="48" height="126" fill="var(--info)" fill-opacity=".24"/>
        <line id="wel-h2-mark" x1="78" x2="126" y1="170" y2="170" stroke="var(--info)" stroke-width="2"/>
        <line id="wel-o2-mark" x1="209" x2="257" y1="134" y2="134" stroke="var(--accent)" stroke-width="2"/>
        {"".join(f'<path d="M68 {98 + 6 * i} H80 M255 {98 + 6 * i} H267" stroke="var(--text)"/><text x="60" y="{102 + 6 * i}" class="ts" text-anchor="end">{i}</text><text x="275" y="{102 + 6 * i}" class="ts">{i}</text>' for i in range(0, 25, 4))}
        <text class="ts" x="168" y="86" text-anchor="middle">mL</text>
        <rect x="98" y="264" width="8" height="32" fill="var(--text)"/>
        <rect x="229" y="264" width="8" height="32" fill="var(--text)"/>
        <path d="M102 296 V330 H116 M233 296 V330 H219" fill="none" stroke="var(--text)" stroke-width="2"/>
        <rect x="116" y="314" width="103" height="32" rx="5" fill="var(--bg)" stroke="var(--text)"/>
        <text x="168" y="335" class="ts" text-anchor="middle">−  直流电源  ＋</text>
        <text class="ts" x="472" y="83" text-anchor="middle">两个水分子</text>
        <g id="wel-before">{water}</g>
        <path d="M472 171 V208" stroke="var(--text)" stroke-width="1.8" marker-end="url(#wel-ah-t)"/>
        <text class="ts" x="490" y="194">通电</text>
        <g id="wel-after">{products}</g>
        <text x="420" y="292" class="ts" text-anchor="middle">两个氢分子</text>
        <text x="529" y="292" class="ts" text-anchor="middle">一个氧分子</text>
        <text x="472" y="335" class="ts" text-anchor="middle">蓝色为氢原子，橙色为氧原子</text>
      </g>
      <g id="wel-g-pur" data-s="2" style="display:none">
        {"".join(f'<rect x="{42 + i * 142}" y="94" width="130" height="85" rx="8" fill="url(#wel-wash-i)" stroke="var(--border-bright)"/><text class="th" x="{107 + i * 142}" y="142" text-anchor="middle">{name}</text>' for i, name in enumerate(("絮凝沉降", "过滤", "活性炭吸附", "蒸馏")))}
        <rect id="wel-pur-hl" x="42" y="94" width="130" height="85" rx="8" stroke="var(--accent)" fill="none" stroke-width="2.8"/>
        <text id="wel-pur-what" x="320" y="236" text-anchor="middle" class="th"></text>
        <text id="wel-pur-how" x="320" y="285" text-anchor="middle" class="th"></text>
        <text id="wel-pur-limit" x="320" y="331" text-anchor="middle" class="ts"></text>
      </g>
      <g id="wel-g-hs" data-s="3" style="display:none">
        <path d="M113 99 V286 H257 V99 M383 99 V286 H527 V99" fill="none" stroke="var(--text)" stroke-width="2"/>
        <path d="M115 179 H255 V284 H115 Z M385 179 H525 V284 H385 Z" fill="url(#wel-wash-i)"/>
        <g id="wel-foam-soft" stroke="var(--info)" fill="var(--surface)">
          {"".join(f'<circle cx="{126 + i * 19 + (row % 2) * 5}" cy="{171 - row * 16}" r="9"/>' for row in range(3) for i in range(7))}
        </g>
        <g id="wel-scum-hard" stroke="var(--info)" fill="var(--surface)">
          <circle cx="406" cy="173" r="7"/><circle cx="426" cy="172" r="8"/><circle cx="490" cy="174" r="6"/>
          <path d="M386 185 L413 180 L422 187 L449 179 L468 189 L491 184 L523 188" stroke="var(--accent)" stroke-width="6" fill="none"/>
        </g>
        <text class="th" x="185" y="76" text-anchor="middle">软水</text>
        <text class="th" x="455" y="76" text-anchor="middle">硬水</text>
        <text class="ts" x="185" y="319" text-anchor="middle">泡沫较多，浮渣较少</text>
        <text class="ts" x="455" y="319" text-anchor="middle">泡沫较少，浮渣较多</text>
      </g>
      <text class="th" id="wel-foot" x="320" y="377" text-anchor="middle"></text>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span><span id="wel-detail"></span></figcaption>
  <ol class="ve-cap">
    <li>用惰性电极电解水，可加少量硫酸钠增强导电性。接电源负极的电极产生氢气，接电源正极的电极产生氧气。实际收集的气体体积比会受溶解、漏气等因素影响。</li>
    <li>过滤可除去不溶性杂质。活性炭能吸附部分有色、有异味的物质。蒸馏能分离水和许多难挥发的溶质，不能将各地自来水处理流程一概归为含蒸馏的四步。</li>
    <li>取等体积的水样，加入等量肥皂水，振荡后比较现象。煮沸可降低部分硬水的硬度，不能除去所有可溶性钙、镁化合物。</li>
  </ol>
</figure>"""
    js = (
        "(function(){"
        + _JS_SEG_HELPER
        + f"const mode0='{mode}',q0={charge_q},stage0={stage};"
        + """
        const el=id=>document.getElementById('wel-'+id);
        const charge=document.getElementById('wel-q'),stage=document.getElementById('wel-st');
        const methods=[
            ['絮凝沉降','明矾入水形成絮状物','吸附悬浮颗粒并促使其沉降','其中有化学变化','明矾在水中形成的絮状物可吸附悬浮在水中的细小杂质，使其聚集沉降。'],
            ['过滤','固体颗粒被滤材截留','可溶性钙、镁盐可随滤液通过','仍可能是硬水','滤液澄清只说明较大的悬浮颗粒已被去除，不能据此断定水中没有溶质。'],
            ['活性炭吸附','吸附部分色素和异味物质','利用活性炭的多孔结构','仍可能含可溶性盐','吸附和过滤作用不同。活性炭去除异味后，水中仍可能存在无色无味的杂质。'],
            ['蒸馏','水汽化后再冷凝','分离水与难挥发的盐','可降低水的硬度','在只含不挥发杂质的理想实验中，可通过蒸馏得到纯水。水的汽化和液化是物理变化。']
        ];
        function update(){
            const mode=_gs('wel-mode',mode0),q=+charge.value,s=+stage.value;
            const electro=mode==='electrolysis',pur=mode==='purify';
            document.getElementById('wel-charge').style.display=electro?'block':'none';
            document.getElementById('wel-stage').style.display=pur?'block':'none';
            el('g-el').style.display=electro?'inline':'none';
            el('g-pur').style.display=pur?'inline':'none';
            el('g-hs').style.display=mode==='hard_soft'?'inline':'none';
            el('qv').textContent=q+' 份';el('sv').textContent='第 '+s+' 项';
            el('pur-hl').setAttribute('x',42+(s-1)*142);
            for(const [id,v] of [['h2',4*q],['o2',2*q]]){
                const h=v*6,water=98+h;
                el(id+'-gas').setAttribute('height',h);
                el(id+'-liq').setAttribute('height',162-h);
                el(id+'-liq').setAttribute('y',water);
                el(id+'-mark').setAttribute('y1',water);el(id+'-mark').setAttribute('y2',water);
            }
            let kpis;
            if(!pur)el('pur-what').textContent=el('pur-how').textContent=el('pur-limit').textContent='';
            if(electro){
                el('title').textContent='2H₂O —通电→ 2H₂↑ + O₂↑';
                kpis=['氢气与氧气的体积比 2 : 1','H₂ '+4*q+' mL | O₂ '+2*q+' mL','氢气与氧气的质量比 1 : 8'];
                el('foot').textContent='水由氢元素和氧元素组成';
                el('detail').textContent='左图示意同温同压下的理论读数，每份电量对应 4 mL 氢气和 2 mL 氧气。右图按最简分子数比画出反应前后各 4 个氢原子、2 个氧原子。';
            }else if(pur){
                const [name,what,how,limit,detail]=methods[s-1];
                el('title').textContent='比较四种净水方法的作用';
                el('pur-what').textContent=what;el('pur-how').textContent=how;el('pur-limit').textContent=limit;
                el('foot').textContent='根据杂质的性质选择净水方法';
                el('detail').textContent=detail;kpis=[name,what,limit];
            }else{
                el('title').textContent='用肥皂水鉴别硬水和软水';
                kpis=['等体积水样','等量肥皂水','振荡条件相同'];
                el('foot').textContent='比较泡沫和浮渣的相对多少';
                el('detail').textContent='硬水中含有较多可溶性钙、镁化合物。肥皂中的某些成分与钙、镁离子结合形成难溶物，故硬水中浮渣较多、泡沫较少。';
            }
            kpis.forEach((v,i)=>el('k'+(i+1)).textContent=v);
        }
        _bs('wel-mode',update);
        [charge,stage].forEach(s=>s.addEventListener('input',update));
        document.getElementById('wel-reset').addEventListener('click',()=>{
            _ss('wel-mode',mode0);charge.value=String(q0);stage.value=String(stage0);update();
        });
        update();
        })();
        """
    )
    return _doc(
        register="paper",
        title="水的组成、净化与硬水鉴别",
        subtitle="对照两极气体体积，追踪原子怎样重新组合，比较不同净水方法的作用。",
        body_html=body,
        script_js=js,
    )


@bilingual("jchem_separation_inference_flow_v1")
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
            el('funnel').setAttribute('opacity',i<2?1:.52);
            el('dish').setAttribute('opacity',i<2 ? .52:1);
            for(let k=0;k<3;k++)el('n'+(k+1)).setAttribute('stroke-width',i===3||i===k?3:1.5);
            const [mix,reagent,result,ok,notes,planReason]=plans[j];
            notes.forEach((note,k)=>{
                const id='p'+(k+1);
                el(id).setAttribute('fill',ok[k]?'url(#jcs-wash-o)':'url(#jcs-wash-r)');
                el(id).setAttribute('stroke',ok[k]?'var(--ok)':'var(--risk)');
                el(id+'t').textContent=pur?note:'';
            });
            if(!pur)for(const id of ['mix','rgt','out'])el(id).textContent='';
            if(!flt)el('flttxt').textContent='';
            if(mode!=='infer')el('itip').textContent='';
            if(pur){
                el('mix').textContent=el('k1').textContent=mix;
                el('rgt').textContent=el('k2').textContent=reagent;
                el('out').textContent=result;el('detail').textContent=planReason;
                el('k3').textContent=ok.every(v=>v)?'方案可行':'需要更换试剂';
            }else{
                const [action,summary,reason]=(flt?filter:inference)[i];
                el('k1').textContent='第 '+(i+1)+' 步';el('k2').textContent=action;el('k3').textContent=summary;
                el('detail').textContent=reason;
                if(flt){
                    el('flttxt').textContent=i<2?'':summary;
                }else{
                    el('itip').textContent=summary;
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


@bilingual("jchem_atom_ion_valence_v1")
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
        {"".join(f'<text class="th" id="jca-{side}{i}" x="{x}" y="{132 + 43 * i}" text-anchor="middle"></text>' for x, side in ((140, "donor"), (460, "accept")) for i in range(4))}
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
        function atom(z,active){
            let rest=z;
            const layers=[];
            for(const capacity of [2,8,8,2]){
                if(!rest)break;
                const count=Math.min(capacity,rest);layers.push(count);rest-=count;
            }
            const outer=layers.length-1,stable=[2,10,18].includes(z);
            el('nuc').textContent=active?'+'+z:'';
            el('ring-ok').setAttribute('r',radii[outer]+12);
            el('ring-ok').style.display=stable?'inline':'none';
            radii.forEach((r,i)=>el('s'+(i+1)).style.display=i<=outer?'inline':'none');
            while(dots.firstChild)dots.removeChild(dots.firstChild);
            if(!active)return;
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
            document.getElementById('jca-atom-tool').style.display=mode==='atom'?'block':'none';
            document.getElementById('jca-pair-tool').style.display=mode==='atom'?'none':'block';
            el('zv').textContent=z;el('pv').textContent=pairs[p-1].slice(0,2).join('、');
            ['atom','ion','cross'].forEach(k=>el(k+'-g').style.display=mode===k?'inline':'none');
            const atomValues=atom(z,mode==='atom');
            const values=mode==='atom'?atomValues:compound(p,mode==='ion');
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


@bilingual("jchem_combustion_carbon_cycle_v1")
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
  <div id="jcc-thermal">{_slider("jcc-temp", "样品温度", "jcc-tv", f"{temp_v} ℃", 20, 300, temp_v, "调节模型中样品的温度")}</div>
  <div id="jcc-atmosphere">{_slider("jcc-o2", "氧气体积分数", "jcc-ov", f"{o2_v}%", 0, 25, o2_v, "选择气体样本的氧气体积分数")}</div>
  <div id="jcc-material">{_slider("jcc-fuel", "<span id='jcc-mat'>可燃物</span>", "jcc-fv", "有" if fuel_v else "无", 0, 1, fuel_v, "改变可燃物有无或耗氧剂用量")}</div>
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
      {_defs_4layer_extra("jcc", 640, 400)}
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
            const air=oxygen===21,burn=material&&air;
            el('samples').style.display=material?'inline':'none';
            el('fl-w').style.display=burn&&temp>=40?'inline':'none';
            el('fl-r').style.display=burn&&temp>=240?'inline':'none';
            const removed=Math.min(oxygen,material?100:10),h=removed*2.5;
            el('water').setAttribute('height',h);el('water').setAttribute('y',322-h);
            if(fire){
                el('top').textContent='同样条件下比较两种假想可燃物';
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
                const residual=oxygen-removed;
                el('top').textContent='用体积减少量测定样品中的氧气';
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


def build_j_chem_g6_builders() -> dict[str, Callable[[dict[str, Any]], str]]:
    return {
        "jchem_water_electrolysis_lab_v1": _build_jchem_water_electrolysis_lab,
    }


__all__ = ["J_CHEM_G6_TEMPLATE_IDS", "build_j_chem_g6_builders"]
