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
    _js_str,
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
            ("purify", "水的四步净化"),
            ("hard_soft", "硬水软水检验"),
        ],
        mode,
    )
    body = f"""<section class="ctrl-bar">
  {seg_mode}
  {_slider("wel-q", "通电电量 Q", "wel-qv", f"{charge_q} 份", 1, 6, charge_q, "调节电解通电电量")}
  {_slider("wel-st", "净化步骤", "wel-sv", f"第 {stage} 步", 1, 4, stage, "切换净化处理阶段")}
  <button type="button" id="wel-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <span class="lk-kpi" id="wel-k1">负极(H₂) : 正极(O₂) = 2 : 1</span>
  <span class="lk-kpi" id="wel-k2">体积读数: H₂ 6 mL | O₂ 3 mL</span>
  <span class="lk-kpi" id="wel-k3">质量比: m(H₂):m(O₂) = 1:8</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="电解水霍夫曼实验、净水四步流程与硬水软水鉴别仪">
      <title>电解水 2:1、净水流程与硬水软水实验台</title>
      <desc>直观对比电解水正负两极气体体积比 1:2 与分子拆分本质、明矾过滤吸附蒸馏四步净水及肥皂水检验</desc>
      {_defs_4layer_extra("wel", 640, 400, '<clipPath id="wel-clip"><rect x="30" y="34" width="580" height="328" rx="6"/></clipPath>')}
      <g clip-path="url(#wel-clip)">
        <g id="wel-g-el" data-s="1">
          <rect x="64" y="64" width="260" height="260" rx="8" fill="var(--bg)" fill-opacity="0.72" stroke="var(--border-bright)" stroke-width="1.2"/>
          <rect x="116" y="88" width="44" height="196" rx="6" fill="var(--surface)" stroke="var(--text)" stroke-width="2"/>
          <rect x="228" y="88" width="44" height="196" rx="6" fill="var(--surface)" stroke="var(--text)" stroke-width="2"/>
          <rect id="wel-h2-liq" x="118" y="160" width="40" height="122" rx="4" fill="url(#wel-wash-i)"/>
          <rect id="wel-o2-liq" x="230" y="124" width="40" height="158" rx="4" fill="url(#wel-wash-i)"/>
          <rect id="wel-h2-gas" x="118" y="90" width="40" height="70" rx="4" fill="url(#wel-wash-a)" stroke="var(--accent)" stroke-width="1.4"/>
          <rect id="wel-o2-gas" x="230" y="90" width="40" height="34" rx="4" fill="url(#wel-wash-o)" stroke="var(--ok)" stroke-width="1.4"/>
          <line x1="138" y1="284" x2="138" y2="306" stroke="var(--info)" stroke-width="3"/>
          <line x1="250" y1="284" x2="250" y2="306" stroke="var(--risk)" stroke-width="3"/>
          <line x1="138" y1="306" x2="250" y2="306" stroke="var(--text)" stroke-width="2"/>
          <rect x="350" y="64" width="246" height="260" rx="8" fill="var(--bg)" fill-opacity="0.72" stroke="var(--border-bright)" stroke-width="1.2"/>
          <circle cx="430" cy="148" r="14" fill="url(#wel-wash-r)" stroke="var(--risk)" stroke-width="1.8"/>
          <circle cx="412" cy="164" r="8" fill="url(#wel-wash-i)" stroke="var(--info)" stroke-width="1.5"/>
          <circle cx="448" cy="164" r="8" fill="url(#wel-wash-i)" stroke="var(--info)" stroke-width="1.5"/>
          <line x1="468" y1="154" x2="500" y2="154" stroke="var(--accent)" stroke-width="2.4" marker-end="url(#wel-ah-a)"/>
          <circle cx="526" cy="134" r="8" fill="url(#wel-wash-i)" stroke="var(--info)" stroke-width="1.5"/>
          <circle cx="544" cy="134" r="8" fill="url(#wel-wash-i)" stroke="var(--info)" stroke-width="1.5"/>
          <circle cx="535" cy="176" r="13" fill="url(#wel-wash-r)" stroke="var(--risk)" stroke-width="1.8"/>
        </g>
        <g id="wel-g-pur" style="display:none" data-s="2">
          <rect x="44" y="66" width="552" height="256" rx="8" fill="var(--bg)" fill-opacity="0.72" stroke="var(--border-bright)" stroke-width="1.2"/>
          <rect x="64" y="114" width="110" height="88" rx="7" fill="url(#wel-wash-i)" stroke="var(--info)" stroke-width="1.6"/>
          <rect x="198" y="114" width="110" height="88" rx="7" fill="url(#wel-wash-a)" stroke="var(--accent)" stroke-width="1.6"/>
          <rect x="332" y="114" width="110" height="88" rx="7" fill="url(#wel-wash-o)" stroke="var(--ok)" stroke-width="1.6"/>
          <rect x="466" y="114" width="110" height="88" rx="7" fill="url(#wel-wash-i)" stroke="var(--info)" stroke-width="1.6"/>
          <rect id="wel-pur-hl" x="194" y="110" width="118" height="96" rx="9" fill="none" stroke="var(--accent)" stroke-width="2.8"/>
        </g>
        <g id="wel-g-hs" style="display:none" data-s="3">
          <rect x="64" y="66" width="240" height="256" rx="8" fill="var(--bg)" fill-opacity="0.72" stroke="var(--border-bright)" stroke-width="1.2"/>
          <rect x="336" y="66" width="240" height="256" rx="8" fill="var(--bg)" fill-opacity="0.72" stroke="var(--border-bright)" stroke-width="1.2"/>
          <rect x="134" y="138" width="100" height="140" rx="8" fill="url(#wel-wash-o)" stroke="var(--ok)" stroke-width="2"/>
          <rect id="wel-foam-soft" x="134" y="102" width="100" height="36" rx="6" fill="url(#wel-wash-i)" stroke="var(--info)" stroke-width="1.6"/>
          <rect x="406" y="138" width="100" height="140" rx="8" fill="url(#wel-wash-r)" stroke="var(--risk)" stroke-width="2"/>
          <rect id="wel-scum-hard" x="406" y="128" width="100" height="10" rx="3" fill="url(#wel-wash-a)" stroke="var(--accent)" stroke-width="1.4"/>
        </g>
      </g>
      <text class="th lk-halo" id="wel-tit" x="320" y="42" text-anchor="middle">电解水 2H<tspan dy="0.28em" font-size="0.72em">2</tspan><tspan dy="-0.20em">O→2H</tspan><tspan dy="0.28em" font-size="0.72em">2</tspan><tspan dy="-0.20em">↑+O</tspan><tspan dy="0.28em" font-size="0.72em">2</tspan><tspan dy="-0.20em">↑ (2:1)</tspan></text>
      <text class="ts lk-halo" id="wel-el-l1" x="138" y="320" text-anchor="middle">负极(-) H<tspan dy="0.28em" font-size="0.72em">2</tspan></text>
      <text class="ts lk-halo" id="wel-el-l2" x="250" y="320" text-anchor="middle">正极(+) O<tspan dy="0.28em" font-size="0.72em">2</tspan></text>
      <text class="ve-el lk-halo" id="wel-el-r1" x="473" y="232" text-anchor="middle">水分子拆分成 H 和 O 原子</text>
      <text class="ts lk-halo" id="wel-el-r2" x="473" y="264" text-anchor="middle">正氧负氢 体积 1:2</text>
      <text class="ts lk-halo" id="wel-pur-t1" x="119" y="162" text-anchor="middle" style="display:none">1.明矾吸附沉降</text>
      <text class="ts lk-halo" id="wel-pur-t2" x="253" y="162" text-anchor="middle" style="display:none">2.过滤除不溶物</text>
      <text class="ts lk-halo" id="wel-pur-t3" x="387" y="162" text-anchor="middle" style="display:none">3.活性炭除异味</text>
      <text class="ts lk-halo" id="wel-pur-t4" x="521" y="162" text-anchor="middle" style="display:none">4.蒸馏得纯水</text>
      <text class="ve-el lk-halo" id="wel-pur-note" x="320" y="268" text-anchor="middle" style="display:none">一贴二低三靠，仅除不溶性杂质</text>
      <text class="th lk-halo" id="wel-hs-t1" x="184" y="90" text-anchor="middle" style="display:none">软水 + 肥皂水</text>
      <text class="th lk-halo" id="wel-hs-t2" x="456" y="90" text-anchor="middle" style="display:none">硬水 + 肥皂水</text>
      <text class="ts lk-halo" id="wel-hs-v1" x="184" y="302" text-anchor="middle" style="display:none">泡沫丰富、浮渣少</text>
      <text class="ts lk-halo" id="wel-hs-v2" x="456" y="302" text-anchor="middle" style="display:none">泡沫少、大量浮渣</text>
      <text class="ts lk-halo" id="wel-foot" x="320" y="368" text-anchor="middle">结论: 水由氢元素与氧元素组成</text>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>电解水口诀<strong>“正氧负氢，氢二氧一”</strong>；净水按沉降&rarr;过滤&rarr;吸附&rarr;蒸馏依次提升纯度，仅蒸馏得纯水。</figcaption>
  <ol class="ve-cap">
    <li>电解水加入少量 Na<sub>2</sub>SO<sub>4</sub> 或 NaOH 仅增强导电性；正极 O<sub>2</sub> 使带火星木条复燃，负极 H<sub>2</sub> 产生淡蓝火焰。</li>
    <li>过滤操作遵守“一贴二低三靠”，仍含可溶性钙镁离子（硬水），不可直接软化硬水。</li>
    <li>生活中用煮沸降低水硬度，实验室用蒸馏制取纯水，鉴别硬水与软水用肥皂水。</li>
  </ol>
</figure>"""

    js = (
        "(function(){"
        + _JS_SEG_HELPER
        + "var sq=document.getElementById('wel-q'),sst=document.getElementById('wel-st'),"
        + "qv=document.getElementById('wel-qv'),sv=document.getElementById('wel-sv'),"
        + "k1=document.getElementById('wel-k1'),k2=document.getElementById('wel-k2'),k3=document.getElementById('wel-k3'),"
        + "gEl=document.getElementById('wel-g-el'),gPur=document.getElementById('wel-g-pur'),gHs=document.getElementById('wel-g-hs'),"
        + "h2g=document.getElementById('wel-h2-gas'),o2g=document.getElementById('wel-o2-gas'),"
        + "h2l=document.getElementById('wel-h2-liq'),o2l=document.getElementById('wel-o2-liq'),"
        + "elL1=document.getElementById('wel-el-l1'),elL2=document.getElementById('wel-el-l2'),"
        + "elR1=document.getElementById('wel-el-r1'),elR2=document.getElementById('wel-el-r2'),"
        + "purHl=document.getElementById('wel-pur-hl'),purNote=document.getElementById('wel-pur-note'),"
        + "pTs=[document.getElementById('wel-pur-t1'),document.getElementById('wel-pur-t2'),document.getElementById('wel-pur-t3'),document.getElementById('wel-pur-t4')],"
        + "hsEls=[document.getElementById('wel-hs-t1'),document.getElementById('wel-hs-t2'),document.getElementById('wel-hs-v1'),document.getElementById('wel-hs-v2')],"
        + "tit=document.getElementById('wel-tit'),ft=document.getElementById('wel-foot'),rst=document.getElementById('wel-reset');"
        + "var purMsgs=['1.明矾胶体吸附悬浮颗粒加速沉降','2.过滤一贴二低三靠除不溶性杂质','3.活性炭多孔结构物理吸附色素异味','4.蒸馏按沸点分离得纯净物(可软化)'];"
        + "function upd(){var md=_gs('wel-mode','electrolysis'),qvNum=sq?+sq.value:3,stNum=sst?+sst.value:2;"
        + "if(qv)qv.textContent=qvNum+' 份';if(sv)sv.textContent='第 '+stNum+' 步';"
        + "if(gEl)gEl.style.display=md==='electrolysis'?'inline':'none';"
        + "if(gPur)gPur.style.display=md==='purify'?'inline':'none';"
        + "if(gHs)gHs.style.display=md==='hard_soft'?'inline':'none';"
        + "var elShow=md==='electrolysis'?'inline':'none';"
        + "[elL1,elL2,elR1,elR2].forEach(function(e){if(e)e.style.display=elShow;});"
        + "var purShow=md==='purify'?'inline':'none';"
        + "pTs.concat([purNote]).forEach(function(e){if(e)e.style.display=purShow;});"
        + "var hsShow=md==='hard_soft'?'inline':'none';"
        + "hsEls.forEach(function(e){if(e)e.style.display=hsShow;});"
        + "var h2Vol=2*qvNum,o2Vol=qvNum,h2H=Math.min(168,24*h2Vol),o2H=Math.min(168,24*o2Vol);"
        + "if(h2g)h2g.setAttribute('height',String(h2H));"
        + "if(h2l){h2l.setAttribute('y',String(90+h2H));h2l.setAttribute('height',String(192-h2H));}"
        + "if(o2g)o2g.setAttribute('height',String(o2H));"
        + "if(o2l){o2l.setAttribute('y',String(90+o2H));o2l.setAttribute('height',String(192-o2H));}"
        + "if(purHl)purHl.setAttribute('x',String(60+(stNum-1)*134));"
        + "if(purNote)purNote.textContent=purMsgs[stNum-1];"
        + "var fH=Math.min(54,18+qvNum*6),sH=Math.min(34,6+qvNum*4);"
        + "var fEl=document.getElementById('wel-foam-soft'),sEl=document.getElementById('wel-scum-hard');"
        + "if(fEl){fEl.setAttribute('y',String(138-fH));fEl.setAttribute('height',String(fH));}"
        + "if(sEl){sEl.setAttribute('y',String(138-sH));sEl.setAttribute('height',String(sH));}"
        + "if(md==='electrolysis'){if(tit)tit.textContent='电解水 2H₂O → 2H₂↑ + O₂↑ (2:1)';"
        + "if(ft)ft.textContent='结论: 水由氢、氧元素组成 (正氧负氢)';"
        + "if(k1)k1.textContent='负极(H₂) : 正极(O₂) = 2 : 1';"
        + "if(k2)k2.textContent='体积读数: H₂ '+(h2Vol*2)+' mL | O₂ '+(o2Vol*2)+' mL';"
        + "if(k3)k3.textContent='质量比: m(H₂):m(O₂) = 1:8';}"
        + "else if(md==='purify'){if(tit)tit.textContent='自然界水的四步净化流程';"
        + "if(ft)ft.textContent=purMsgs[stNum-1];"
        + "if(k1)k1.textContent='当前工序: '+purMsgs[stNum-1];"
        + "if(k2)k2.textContent='变化类型: 均为物理变化 (消毒才化学)';"
        + "if(k3)k3.textContent='纯度结果: '+(stNum===4?'纯净物(蒸馏水)':'仍为混合物');}"
        + "else{if(tit)tit.textContent='硬水与软水检验及软化方法';"
        + "if(ft)ft.textContent='肥皂水区分硬软水; 煮沸/蒸馏降硬度';"
        + "if(k1)k1.textContent='检验试剂: 肥皂水 (振荡观察泡沫)';"
        + "if(k2)k2.textContent='软水泡沫多 | 硬水浮渣多';"
        + "if(k3)k3.textContent='软化方式: 生活煮沸 / 实验室蒸馏';}}"
        + "_bs('wel-mode',upd);"
        + "[sq,sst].forEach(function(el){if(el){el.addEventListener('input',upd);el.addEventListener('change',upd);}});"
        + f"if(rst)rst.addEventListener('click',function(){{_ss('wel-mode',{_js_str(mode)});"
        + f"if(sq)sq.value='{charge_q}';if(sst)sst.value='{stage}';upd();}});"
        + "upd();})();"
    )
    return _doc(
        register="paper",
        title="电解水 2:1、水的净化与硬水软水实验台",
        subtitle="定量演示正氧负氢 1:2 体积比、分子拆合本质与四步净水硬水软化",
        body_html=body,
        script_js=js,
    )


def build_j_chem_g6_builders() -> dict[str, Callable[[dict[str, Any]], str]]:
    return {
        "jchem_water_electrolysis_lab_v1": _build_jchem_water_electrolysis_lab,
    }


__all__ = ["J_CHEM_G6_TEMPLATE_IDS", "build_j_chem_g6_builders"]
