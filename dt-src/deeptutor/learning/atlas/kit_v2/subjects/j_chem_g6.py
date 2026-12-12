"""Junior High Chemistry Batch G6 Kit v2 interactive template builder (1 template).

Pure headless module: imports only stdlib and ``..shell`` craft helpers.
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
    _slider,
)

J_CHEM_G6_TEMPLATE_IDS: tuple[str, ...] = ("jchem_water_electrolysis_lab_v1",)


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
        f'<circle data-atom="H" cx="{x-18}" cy="144" r="9" fill="var(--info)"/>'
        f'<circle data-atom="H" cx="{x+18}" cy="144" r="9" fill="var(--info)"/>'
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
  <div id="wel-charge">{_slider("wel-q","通电量","wel-qv",f"{charge_q} 份",1,6,charge_q,"按相同份数调节通过的电荷量")}</div>
  <div id="wel-stage">{_slider("wel-st","净水环节","wel-sv",f"第 {stage} 项",1,4,stage,"查看各净水环节的作用")}</div>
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
      {_defs_4layer_extra("wel",640,400)}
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
        {''.join(f'<path d="M68 {98+6*i} H80 M255 {98+6*i} H267" stroke="var(--text)"/><text x="60" y="{102+6*i}" class="ts" text-anchor="end">{i}</text><text x="275" y="{102+6*i}" class="ts">{i}</text>' for i in range(0,25,4))}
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
        {''.join(f'<rect x="{42+i*142}" y="94" width="130" height="85" rx="8" fill="url(#wel-wash-i)" stroke="var(--border-bright)"/><text class="th" x="{107+i*142}" y="142" text-anchor="middle">{name}</text>' for i,name in enumerate(('絮凝沉降','过滤','活性炭吸附','蒸馏')))}
        <rect id="wel-pur-hl" x="42" y="94" width="130" height="85" rx="8" stroke="var(--accent)" fill="none" stroke-width="2.8"/>
        <text id="wel-pur-what" x="320" y="236" text-anchor="middle" class="th"></text>
        <text id="wel-pur-how" x="320" y="285" text-anchor="middle" class="th"></text>
        <text id="wel-pur-limit" x="320" y="331" text-anchor="middle" class="ts"></text>
      </g>
      <g id="wel-g-hs" data-s="3" style="display:none">
        <path d="M113 99 V286 H257 V99 M383 99 V286 H527 V99" fill="none" stroke="var(--text)" stroke-width="2"/>
        <path d="M115 179 H255 V284 H115 Z M385 179 H525 V284 H385 Z" fill="url(#wel-wash-i)"/>
        <g id="wel-foam-soft" stroke="var(--info)" fill="var(--surface)">
          {''.join(f'<circle cx="{126+i*19+(row%2)*5}" cy="{171-row*16}" r="9"/>' for row in range(3) for i in range(7))}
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
            let kpis;
            if(!pur)el('pur-what').textContent=el('pur-how').textContent=el('pur-limit').textContent='';
            if(electro){
                el('title').textContent='2H₂O —通电→ 2H₂↑ + O₂↑';
                for(const [id,v] of [['h2',4*q],['o2',2*q]]){
                    const h=v*6,water=98+h;
                    el(id+'-gas').setAttribute('height',h);
                    el(id+'-liq').setAttribute('height',162-h);
                    el(id+'-liq').setAttribute('y',water);
                    el(id+'-mark').setAttribute('y1',water);el(id+'-mark').setAttribute('y2',water);
                }
                kpis=['氢气与氧气的体积比 2 : 1','H₂ '+4*q+' mL | O₂ '+2*q+' mL','氢气与氧气的质量比 1 : 8'];
                el('foot').textContent='水由氢元素和氧元素组成';
                el('detail').textContent='左图示意同温同压下的理论读数，每份电量对应 4 mL 氢气和 2 mL 氧气。右图按最简分子数比画出反应前后各 4 个氢原子、2 个氧原子。';
            }else if(pur){
                const [name,what,how,limit,detail]=methods[s-1];
                el('title').textContent='比较四种净水方法的作用';
                el('pur-hl').setAttribute('x',42+(s-1)*142);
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


def build_j_chem_g6_builders() -> dict[str, Callable[[dict[str, Any]], str]]:
    return {
        "jchem_water_electrolysis_lab_v1": _build_jchem_water_electrolysis_lab,
    }


__all__ = ["J_CHEM_G6_TEMPLATE_IDS", "build_j_chem_g6_builders"]
