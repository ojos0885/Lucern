"""High School Chemistry Batch G6 Kit v2 interactive template builders (2 templates).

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
    _safe_float,
    _safe_int,
    _safe_str,
    _seg_group,
    _slider,
)

H_CHEM_G6_TEMPLATE_IDS: tuple[str, ...] = (
    "chem_organic_retrosyn_mech_v1",
    "chem_ionic_coexist_mole_v1",
)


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
            ("sn2_sn1", "SN2 vs SN1取代"),
            ("elim_add", "消去/加成控温"),
            ("ester_retro", "酯化与逆合成"),
        ],
        mode,
    )
    body = f"""<section class="ctrl-bar">
  {seg_mode}
  {_slider("orm-step", "机理步进", "orm-sv", f"第 {step} 步", 1, 4, step, "切换反应机理步骤")}
  {_slider("orm-temp", "反应温度", "orm-tv", f"{temp} ℃", 20, 180, temp, "调节反应温度控制路径")}
  <button type="button" id="orm-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <span class="lk-kpi" id="orm-k1">机理: SN2 背面协同进攻</span>
  <span class="lk-kpi" id="orm-k2">断键/成键: C-Br 异裂与 C-O 成键</span>
  <span class="lk-kpi" id="orm-k3">主产物: CH₃CH₂OH (构型翻转)</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="有机反应机理步进、温控消去与逆合成断键图谱">
      <title>有机逆合成与反应机理步进仪</title>
      <desc>演示 SN2/SN1 过渡态与碳正离子中间体、乙醇 140℃/170℃ 消去分岔及酯化酰氧断裂</desc>
      {_defs_4layer_extra("orm", 640, 400, '<clipPath id="orm-clip"><rect x="36" y="42" width="568" height="314" rx="6"/></clipPath>')}
      <g clip-path="url(#orm-clip)">
        <rect x="40" y="54" width="330" height="236" rx="8" fill="var(--bg)" fill-opacity="0.72" stroke="var(--border-bright)" stroke-width="1.2"/>
        <rect x="386" y="54" width="214" height="236" rx="8" fill="var(--bg)" fill-opacity="0.72" stroke="var(--border-bright)" stroke-width="1.2"/>
        <g id="orm-steps-g" data-s="1">
          <rect id="orm-box1" x="56" y="88" width="90" height="58" rx="7" fill="url(#orm-wash-i)" stroke="var(--info)" stroke-width="1.8"/>
          <line x1="146" y1="117" x2="164" y2="117" stroke="var(--accent)" stroke-width="2" marker-end="url(#orm-ah-a)"/>
          <rect id="orm-box2" x="166" y="88" width="90" height="58" rx="7" fill="url(#orm-wash-a)" stroke="var(--accent)" stroke-width="1.8"/>
          <line x1="256" y1="117" x2="274" y2="117" stroke="var(--accent)" stroke-width="2" marker-end="url(#orm-ah-a)"/>
          <rect id="orm-box3" x="276" y="88" width="80" height="58" rx="7" fill="url(#orm-wash-o)" stroke="var(--ok)" stroke-width="1.8"/>
          <rect id="orm-hl" x="53" y="85" width="96" height="64" rx="9" fill="none" stroke="var(--accent)" stroke-width="2.6" stroke-dasharray="5 3"/>
          <rect x="64" y="178" width="282" height="92" rx="7" fill="var(--surface)" stroke="var(--border)" stroke-width="1.2"/>
          <line id="orm-bond-brk" x1="158" y1="224" x2="206" y2="224" stroke="var(--risk)" stroke-width="3" stroke-dasharray="6 4"/>
          <line id="orm-bond-mk" x1="216" y1="224" x2="264" y2="224" stroke="var(--ok)" stroke-width="3"/>
          <circle id="orm-nuc" cx="122" cy="224" r="22" fill="url(#orm-wash-i)" stroke="var(--info)" stroke-width="1.8"/>
          <circle cx="211" cy="224" r="16" fill="url(#orm-wash-a)" stroke="var(--accent)" stroke-width="2"/>
          <circle id="orm-lvg" cx="298" cy="224" r="22" fill="url(#orm-wash-r)" stroke="var(--risk)" stroke-width="1.8"/>
        </g>
        <g id="orm-energy-g" data-s="2">
          <line x1="406" y1="252" x2="584" y2="252" stroke="var(--border-bright)" stroke-width="1.5" marker-end="url(#orm-ah-t)"/>
          <line x1="406" y1="252" x2="406" y2="92" stroke="var(--border-bright)" stroke-width="1.5" marker-end="url(#orm-ah-t)"/>
          <path id="orm-epath" d="M412 220 Q495 110 578 232" fill="none" stroke="var(--accent)" stroke-width="2.6"/>
          <path id="orm-epath2" d="" fill="none" stroke="var(--info)" stroke-width="2" stroke-dasharray="5 3"/>
          <circle id="orm-edot" cx="412" cy="220" r="6" fill="var(--accent)" stroke="var(--surface)" stroke-width="1.8"/>
        </g>
      </g>
      <text class="th lk-halo" id="orm-tit" x="205" y="74" text-anchor="middle">SN2 一步协同背面进攻</text>
      <text class="th lk-halo" x="493" y="74" text-anchor="middle">反应势能剖面 E</text>
      <text class="ts lk-halo" id="orm-b1t" x="101" y="121" text-anchor="middle">底物+亲核</text>
      <text class="ts lk-halo" id="orm-b2t" x="211" y="121" text-anchor="middle">五配位过渡态</text>
      <text class="ts lk-halo" id="orm-b3t" x="316" y="121" text-anchor="middle">构型翻转</text>
      <text class="ts lk-halo" id="orm-bt1" x="122" y="228" text-anchor="middle">OH<tspan dy="-0.35em" font-size="0.72em">-</tspan></text>
      <text class="ts lk-halo" x="211" y="228" text-anchor="middle">C</text>
      <text class="ts lk-halo" id="orm-bt2" x="298" y="228" text-anchor="middle">Br<tspan dy="-0.35em" font-size="0.72em">-</tspan></text>
      <text class="ve-el lk-halo" id="orm-bond-lbl" x="205" y="260" text-anchor="middle">断 C-Br | 成 HO-C</text>
      <text class="ts lk-halo" id="orm-elbl" x="495" y="276" text-anchor="middle">反应坐标 (ΔE 势垒)</text>
      <text class="ts lk-halo" id="orm-foot" x="320" y="376" text-anchor="middle">第1步: 亲核试剂背面靠近</text>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>有机转化核心在于<strong>电子云偏移与断键定位</strong>；浓硫酸与乙醇在 140℃ 成醚、170℃ 消去成烯，酯化恒守<strong>酸脱羟基醇脱氢</strong>。</figcaption>
  <ol class="ve-cap">
    <li>S<sub>N</sub>2 为一步协同反应，速率正比于 [RX][Nu<sup>-</sup>]，产物构型发生瓦尔登翻转；S<sub>N</sub>1 经平面碳正离子，易外消旋化。</li>
    <li>乙醇与浓硫酸共热：140℃ 分子间脱水生成乙醚，170℃ 分子内消去生成乙烯；不对称烯烃加成遵循马氏规则。</li>
    <li>逆合成切断酯键时遵循 <sup>18</sup>O 同位素示踪结论：羧酸提供羟基（酰氧断裂），醇保留氧原子。</li>
  </ol>
</figure>"""

    js = (
        "(function(){"
        + _JS_SEG_HELPER
        + "var sst=document.getElementById('orm-step'),stmp=document.getElementById('orm-temp'),"
        + "sv=document.getElementById('orm-sv'),tv=document.getElementById('orm-tv'),"
        + "k1=document.getElementById('orm-k1'),k2=document.getElementById('orm-k2'),k3=document.getElementById('orm-k3'),"
        + "hl=document.getElementById('orm-hl'),b1t=document.getElementById('orm-b1t'),b2t=document.getElementById('orm-b2t'),b3t=document.getElementById('orm-b3t'),"
        + "bt1=document.getElementById('orm-bt1'),bt2=document.getElementById('orm-bt2'),blbl=document.getElementById('orm-bond-lbl'),"
        + "nuc=document.getElementById('orm-nuc'),lvg=document.getElementById('orm-lvg'),brk=document.getElementById('orm-bond-brk'),mkb=document.getElementById('orm-bond-mk'),"
        + "ep=document.getElementById('orm-epath'),ep2=document.getElementById('orm-epath2'),ed=document.getElementById('orm-edot'),"
        + "tit=document.getElementById('orm-tit'),elbl=document.getElementById('orm-elbl'),ft=document.getElementById('orm-foot'),"
        + "rst=document.getElementById('orm-reset');"
        + "function upd(){var md=_gs('orm-mode','sn2_sn1'),sp=sst?+sst.value:1,tp=stmp?+stmp.value:60;"
        + "if(sv)sv.textContent='第 '+sp+' 步';if(tv)tv.textContent=tp+' ℃';"
        + "var hx=sp===1?53:(sp===2?163:(sp===3?273:163));"
        + "if(hl){hl.setAttribute('x',String(hx));hl.setAttribute('width',sp===3?'86':'96');}"
        + "var shift=(sp-1)*18,nx=112+shift*0.65,lx=278+shift*0.75;"
        + "if(nuc)nuc.setAttribute('cx',nx.toFixed(1));if(bt1)bt1.setAttribute('x',nx.toFixed(1));"
        + "if(lvg)lvg.setAttribute('cx',lx.toFixed(1));if(bt2)bt2.setAttribute('x',lx.toFixed(1));"
        + "if(mkb){mkb.setAttribute('x1',(nx+22).toFixed(1));mkb.setAttribute('x2','195');}"
        + "if(brk){brk.setAttribute('x1','227');brk.setAttribute('x2',(lx-22).toFixed(1));}"
        + "var pts=[];"
        + "if(md==='sn2_sn1'){var isSn1=tp>=100;"
        + "if(tit)tit.textContent=isSn1?'SN1 两步碳正离子路径':'SN2 一步协同背面进攻';"
        + "if(b1t)b1t.textContent=isSn1?'叔丁基溴':'溴乙烷+OH⁻';if(b2t)b2t.textContent=isSn1?'C⁺ 中间体':'五配位TS';if(b3t)b3t.textContent=isSn1?'外消旋产物':'构型翻转';"
        + "if(bt1)bt1.textContent='OH⁻';if(bt2)bt2.textContent='Br⁻';"
        + "if(blbl)blbl.textContent=isSn1?'先断C-Br得C⁺再进攻':'断 C-Br | 成 HO-C';"
        + "if(k1)k1.textContent='机理: '+(isSn1?'SN1 两步单分子 (高温/叔碳)':'SN2 一步协同背面进攻');"
        + "if(k2)k2.textContent='速率方程: '+(isSn1?'v = k[RX]':'v = k[RX][OH⁻]');"
        + "if(k3)k3.textContent='立体化学: '+(isSn1?'外消旋化':'100% 构型翻转');"
        + "var dStr=isSn1?'M412 224 Q455 112 495 168 Q535 128 578 230':'M412 224 Q495 102 578 232';"
        + "if(ep)ep.setAttribute('d',dStr);if(ep2)ep2.setAttribute('d','M412 224 Q495 142 578 232');"
        + "var ex=[412,468,495,578][sp-1],ey=isSn1?[224,132,168,230][sp-1]:[224,136,118,232][sp-1];"
        + "if(ed){ed.setAttribute('cx',String(ex));ed.setAttribute('cy',String(ey));}"
        + "if(elbl)elbl.textContent=isSn1?'双峰势能 (碳正离子谷)':'单峰势能 (协同过渡态)';"
        + "if(ft)ft.textContent='步骤 '+sp+'/4 | T='+tp+'℃ '+(isSn1?'利SN1':'控SN2');"
        + "}else if(md==='elim_add'){var isElim=tp>=155;"
        + "if(tit)tit.textContent=isElim?'170℃ 分子内消去 → 乙烯':'140℃ 分子间成醚 / 马氏加成';"
        + "if(b1t)b1t.textContent='CH₃CH₂OH';if(b2t)b2t.textContent=isElim?'C-H/C-OH断':'两分子缩合';if(b3t)b3t.textContent=isElim?'CH₂=CH₂↑':'C₂H₅OC₂H₅';"
        + "if(bt1)bt1.textContent=isElim?'H⁺':'EtOH';if(bt2)bt2.textContent='OH⁻';"
        + "if(blbl)blbl.textContent=isElim?'β-H消除生成 C=C 双键':'醇羟基脱水成醚键 C-O-C';"
        + "if(k1)k1.textContent='温控分岔: '+(tp>=155?'≥170℃ 消去主路':'140℃ 取代成醚主路');"
        + "if(k2)k2.textContent='副产物/规则: '+(isElim?'水蒸气 + 少量SO₂':'遵循马氏规则(H加多H碳)');"
        + "if(k3)k3.textContent='主产物: '+(isElim?'CH₂=CH₂↑ + H₂O':'C₂H₅OC₂H₅ + H₂O');"
        + "var barrier=Math.max(92,168-(tp-20)*0.35);"
        + "if(ep)ep.setAttribute('d','M412 228 Q495 '+barrier.toFixed(1)+' 578 214');"
        + "if(ep2)ep2.setAttribute('d','M412 228 Q495 162 578 228');"
        + "var ex=[412,465,518,578][sp-1],ey=[228,(228+barrier)/2,barrier+28,214][sp-1];"
        + "if(ed){ed.setAttribute('cx',ex.toFixed(1));ed.setAttribute('cy',ey.toFixed(1));}"
        + "if(elbl)elbl.textContent='消去吸热需高温 (≥170℃)';"
        + "if(ft)ft.textContent='步骤 '+sp+'/4 | 当前温度 '+tp+'℃';"
        + "}else{"
        + "if(tit)tit.textContent='乙酸乙酯逆合成与 ¹⁸O 示踪';"
        + "if(b1t)b1t.textContent='目标酯';if(b2t)b2t.textContent='切断酰氧键';if(b3t)b3t.textContent='酸+醇原料';"
        + "if(bt1)bt1.textContent='Ac-OH';if(bt2)bt2.textContent='¹⁸O-Et';"
        + "if(blbl)blbl.textContent='酸脱羟基(-OH) 醇脱氢(-H)';"
        + "if(k1)k1.textContent='逆合成切断: RCO-OR 酰氧键断裂';"
        + "if(k2)k2.textContent='条件试剂: 浓H₂SO₄ 催化脱水 | 加热';"
        + "if(k3)k3.textContent='接收液: 饱和 Na₂CO₃ (中和酸/降溶解)';"
        + "var bar=Math.max(104,154-(tp-20)*0.22);"
        + "if(ep)ep.setAttribute('d','M412 226 Q495 '+bar.toFixed(1)+' 578 222');"
        + "if(ep2)ep2.setAttribute('d','');"
        + "var ex=[412,468,512,578][sp-1],ey=[226,(226+bar)/2,bar+20,222][sp-1];"
        + "if(ed){ed.setAttribute('cx',ex.toFixed(1));ed.setAttribute('cy',ey.toFixed(1));}"
        + "if(elbl)elbl.textContent='可逆平衡 ΔH≈0 (加浓硫酸促正向)';"
        + "if(ft)ft.textContent='步骤 '+sp+'/4 | ¹⁸O留在酯中证明酰氧断裂';}}"
        + "_bs('orm-mode',upd);"
        + "[sst,stmp].forEach(function(el){if(el){el.addEventListener('input',upd);el.addEventListener('change',upd);}});"
        + f"if(rst)rst.addEventListener('click',function(){{_ss('orm-mode',{_js_str(mode)});"
        + f"if(sst)sst.value='{step}';if(stmp)stmp.value='{temp}';upd();}});"
        + "upd();})();"
    )
    return _doc(
        register="blueprint",
        title="有机逆合成切断与反应机理步进仪",
        subtitle="联动 SN2/SN1 势能双峰、乙醇 140℃/170℃ 温控分岔及酯化 ¹⁸O 酰氧断裂",
        body_html=body,
        script_js=js,
    )


def _build_chem_ionic_coexist_mole(params: dict[str, Any]) -> str:
    mode = _safe_str(params.get("mode"), "coexist")
    if mode not in ("coexist", "na_stp"):
        mode = "coexist"
    ph_env = _safe_str(params.get("ph_env"), "acid")
    if ph_env not in ("acid", "neutral", "alkali", "fe3_oxid"):
        ph_env = "acid"
    n_mol = _safe_float(params.get("n_mol"), 1.0, 0.5, 4.0)
    temp_cond = _safe_str(params.get("temp_cond"), "stp")
    if temp_cond not in ("stp", "non_stp", "liquid"):
        temp_cond = "stp"

    seg_mode = _seg_group(
        "icm-mode",
        "切换离子共存矩阵或阿伏加德罗气体摩尔体积",
        [("coexist", "离子共存冲突矩阵"), ("na_stp", "Nₐ 与 22.4 L/mol 陷阱")],
        mode,
    )
    seg_ph = _seg_group(
        "icm-ph",
        "选择溶液酸碱或氧化还原环境",
        [("acid", "强酸性 H⁺"), ("neutral", "中性含Fe³⁺/Ag⁺"), ("alkali", "强碱性 OH⁻"), ("fe3_oxid", "强氧化性环境")],
        ph_env,
    )
    seg_cond = _seg_group(
        "icm-cond",
        "选择标准状况与物质聚集态",
        [("stp", "标况气体(0℃,101kPa)"), ("non_stp", "常温常压(25℃)"), ("liquid", "标况液态/弱电解质")],
        temp_cond,
    )
    body = f"""<section class="ctrl-bar">
  {seg_mode}
  {seg_ph}
  {_slider("icm-n", "物质的量 n", "icm-nv", f"{n_mol:.1f} mol", 0.5, 4.0, n_mol, "调节物质的量 n", step=0.5)}
  {seg_cond}
  <button type="button" id="icm-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <span class="lk-kpi" id="icm-k1">环境判据: 强酸性含大量 H⁺</span>
  <span class="lk-kpi" id="icm-k2">冲突数: 5 组不可共存</span>
  <span class="lk-kpi" id="icm-k3">气体/微粒: 22.4 L | 1.0 N<sub>A</sub></span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="离子共存冲突矩阵与标准状况22.4L/mol微粒数陷阱仪">
      <title>离子共存冲突矩阵与 Nₐ / 22.4 L/mol 陷阱探针</title>
      <desc>动态标红酸碱沉淀络合及氧化还原不共存离子，并同步对比标况与非标况液态下的 Vₘ 与微粒数</desc>
      {_defs_4layer_extra("icm", 640, 400, '<clipPath id="icm-clip"><rect x="28" y="34" width="584" height="328" rx="6"/></clipPath>')}
      <g clip-path="url(#icm-clip)">
        <g id="icm-g-coex" data-s="1">
          <rect x="34" y="54" width="572" height="270" rx="8" fill="var(--bg)" fill-opacity="0.72" stroke="var(--border-bright)" stroke-width="1.2"/>
          <g id="icm-cells"></g>
        </g>
        <g id="icm-g-na" style="display:none" data-s="2">
          <rect x="44" y="64" width="256" height="248" rx="8" fill="var(--bg)" fill-opacity="0.72" stroke="var(--border-bright)" stroke-width="1.2"/>
          <rect x="320" y="64" width="276" height="248" rx="8" fill="var(--bg)" fill-opacity="0.72" stroke="var(--border-bright)" stroke-width="1.2"/>
          <rect id="icm-vol-bar" x="116" y="130" width="96" height="148" rx="6" fill="url(#icm-wash-i)" stroke="var(--info)" stroke-width="2"/>
          <line x1="86" y1="278" x2="256" y2="278" stroke="var(--border-bright)" stroke-width="1.6"/>
          <rect id="icm-na-bar" x="394" y="130" width="110" height="148" rx="6" fill="url(#icm-wash-a)" stroke="var(--accent)" stroke-width="2"/>
          <line x1="354" y1="278" x2="562" y2="278" stroke="var(--border-bright)" stroke-width="1.6"/>
        </g>
      </g>
      <text class="th lk-halo" id="icm-tit" x="320" y="42" text-anchor="middle">强酸性 (H<tspan dy="-0.35em" font-size="0.72em">+</tspan><tspan dy="0.35em">) 离子共存矩阵</tspan></text>
      <text class="ts lk-halo" id="icm-na-t1" x="172" y="92" text-anchor="middle" style="display:none">体积换算 V = n·V<tspan dy="0.25em" font-size="0.72em">m</tspan></text>
      <text class="ts lk-halo" id="icm-na-t2" x="458" y="92" text-anchor="middle" style="display:none">微粒数 N = n·N<tspan dy="0.25em" font-size="0.72em">A</tspan></text>
      <text class="ve-el lk-halo" id="icm-na-v1" x="164" y="302" text-anchor="middle" style="display:none">V = 22.4 L (适用)</text>
      <text class="ve-el lk-halo" id="icm-na-v2" x="449" y="302" text-anchor="middle" style="display:none">N = 1.0 N<tspan dy="0.25em" font-size="0.72em">A</tspan></text>
      <text class="ts lk-halo" id="icm-foot" x="320" y="366" text-anchor="middle">绿框共存 | 红框反应不共存</text>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>离子共存须同时过<strong>“酸碱、沉淀、络合、氧化还原”</strong>四关；用 22.4 L/mol 必查<strong>标况 + 气态</strong>双条件。</figcaption>
  <ol class="ve-cap">
    <li>隐藏条件：pH=1 或加铝放氢的强酸环境与 OH<sup>-</sup>、CO<sub>3</sub><sup>2-</sup>、HCO<sub>3</sub><sup>-</sup>、AlO<sub>2</sub><sup>-</sup> 冲突；NO<sub>3</sub><sup>-</sup> 在酸性下氧化 Fe<sup>2+</sup>。</li>
    <li>Fe<sup>3+</sup> 与 I<sup>-</sup>/S<sup>2-</sup> 氧化还原不共存，与 SCN<sup>-</sup> 络合显血红色，在碱性中立即生成红褐色沉淀。</li>
    <li>22.4 L/mol 仅适用于标况（0℃, 101 kPa）下的气体；H<sub>2</sub>O、CCl<sub>4</sub>、SO<sub>3</sub> 在标况下均为非气态。</li>
  </ol>
</figure>"""

    js = (
        "(function(){"
        + _JS_SEG_HELPER
        + "var sn=document.getElementById('icm-n'),nv=document.getElementById('icm-nv'),"
        + "k1=document.getElementById('icm-k1'),k2=document.getElementById('icm-k2'),k3=document.getElementById('icm-k3'),"
        + "gCo=document.getElementById('icm-g-coex'),gNa=document.getElementById('icm-g-na'),cells=document.getElementById('icm-cells'),"
        + "vBar=document.getElementById('icm-vol-bar'),nBar=document.getElementById('icm-na-bar'),"
        + "nt1=document.getElementById('icm-na-t1'),nt2=document.getElementById('icm-na-t2'),"
        + "nv1=document.getElementById('icm-na-v1'),nv2=document.getElementById('icm-na-v2'),"
        + "tit=document.getElementById('icm-tit'),ft=document.getElementById('icm-foot'),rst=document.getElementById('icm-reset');"
        + "var NS=(document.querySelector('svg')||{}).namespaceURI||'';"
        + "function mk(t,at){var e=document.createElementNS(NS,t);for(var k in at)e.setAttribute(k,String(at[k]));return e;}"
        + "function clr(g){while(g&&g.firstChild)g.removeChild(g.firstChild);}"
        + "var ions=['OH⁻','CO₃²⁻','HCO₃⁻','AlO₂⁻','NH₄⁺','Fe³⁺','Fe²⁺','I⁻','MnO₄⁻','Ag⁺','Cl⁻','Ba²⁺'];"
        + "var rules={"
        + "acid:{bad:{'OH⁻':'生成H₂O','CO₃²⁻':'放CO₂↑','HCO₃⁻':'放CO₂↑','AlO₂⁻':'沉淀/Al³⁺','Fe²⁺':'NO₃⁻/H⁺氧化'},lbl:'强酸性 (H⁺大量)'},"
        + "neutral:{bad:{'Fe³⁺':'遇I⁻/SCN⁻反应','I⁻':'被Fe³⁺氧化','Ag⁺':'遇Cl⁻白沉','Cl⁻':'遇Ag⁺白沉'},lbl:'中性含 Fe³⁺/Ag⁺'},"
        + "alkali:{bad:{'HCO₃⁻':'生成CO₃²⁻','NH₄⁺':'放NH₃·H₂O','Fe³⁺':'Fe(OH)₃红褐沉','Fe²⁺':'Fe(OH)₂白沉','Ag⁺':'Ag₂O沉淀'},lbl:'强碱性 (OH⁻大量)'},"
        + "fe3_oxid:{bad:{'Fe²⁺':'被MnO₄⁻氧化','I⁻':'氧化成I₂','Cl⁻':'浓酸MnO₄⁻氧化','HCO₃⁻':'双水解/酸化'},lbl:'强氧化性 (MnO₄⁻/Fe³⁺)'}"
        + "};"
        + "function upd(){var md=_gs('icm-mode','coexist'),ph=_gs('icm-ph','acid'),tc=_gs('icm-cond','stp');"
        + "var nm=sn?+sn.value:1.0;if(nv)nv.textContent=nm.toFixed(1)+' mol';"
        + "if(gCo)gCo.style.display=md==='coexist'?'inline':'none';"
        + "if(gNa)gNa.style.display=md==='na_stp'?'inline':'none';"
        + "var naShow=md==='na_stp'?'inline':'none';"
        + "[nt1,nt2,nv1,nv2].forEach(function(el){if(el)el.style.display=naShow;});"
        + "var rObj=rules[ph]||rules.acid,badMap=rObj.bad,badCnt=Object.keys(badMap).length;"
        + "if(md==='coexist'){"
        + "clr(cells);"
        + "for(var i=0;i<ions.length;i++){var col=i%4,row=Math.floor(i/4),x=52+col*136,y=72+row*80;"
        + "var ion=ions[i],reason=badMap[ion];"
        + "cells.appendChild(mk('rect',{x:x,y:y,width:124,height:66,rx:6,fill:reason?'url(#icm-wash-r)':'url(#icm-wash-o)',stroke:reason?'var(--risk)':'var(--ok)','stroke-width':'1.6'}));"
        + "var t1=mk('text',{x:x+62,y:y+28,'text-anchor':'middle',class:'th'});t1.style.fill='var(--text)';t1.textContent=ion;cells.appendChild(t1);"
        + "var t2=mk('text',{x:x+62,y:y+50,'text-anchor':'middle',class:'ts'});t2.textContent=reason?('✗ '+reason):'✓ 可共存';cells.appendChild(t2);}"
        + "if(tit)tit.textContent=rObj.lbl+' 离子共存冲突矩阵';"
        + "if(ft)ft.textContent='绿框 '+((12-badCnt))+' 种共存 | 红框 '+badCnt+' 种反应不可共存';"
        + "}else{"
        + "var vOk=(tc==='stp'),vm=tc==='stp'?22.4:(tc==='non_stp'?24.5:0.018);"
        + "var vol=nm*vm,vh=vOk?Math.min(176,Math.max(24,vol*1.8)):28;"
        + "var nh=Math.min(176,Math.max(24,nm*42));"
        + "if(vBar){vBar.setAttribute('y',(278-vh).toFixed(1));vBar.setAttribute('height',vh.toFixed(1));vBar.setAttribute('fill',vOk?'url(#icm-wash-i)':'url(#icm-wash-r)');vBar.setAttribute('stroke',vOk?'var(--info)':'var(--risk)');}"
        + "if(nBar){nBar.setAttribute('y',(278-nh).toFixed(1));nBar.setAttribute('height',nh.toFixed(1));}"
        + "var vTxt=tc==='stp'?('V = '+vol.toFixed(1)+' L (可用22.4)'):(tc==='non_stp'?'非标况 V≠22.4n':'液态/弱酸 禁22.4');"
        + "var nTxt=tc==='liquid'?('电离 H⁺ < '+nm.toFixed(1)+' Nₐ'):('分子数 = '+nm.toFixed(1)+' Nₐ');"
        + "if(nv1)nv1.textContent=vTxt;if(nv2)nv2.textContent=nTxt;"
        + "if(tit)tit.textContent='Nₐ 与 22.4 L/mol 双条件校验 (n='+nm.toFixed(1)+' mol)';"
        + "if(ft)ft.textContent=vOk?'标况气态成立: V=n·22.4L 且 N=n·Nₐ':'陷阱警示: 缺标况或非气态时禁用 22.4 L/mol';}"
        + "if(k1)k1.textContent='环境判据: '+rObj.lbl;"
        + "if(k2)k2.textContent='冲突数: '+badCnt+' 组不可共存';"
        + "var vStr=tc==='stp'?(nm*22.4).toFixed(1)+' L':(tc==='non_stp'?'非标况禁用22.4':'非气体禁用22.4');"
        + "if(k3)k3.textContent='V=' + vStr + ' | N=' + nm.toFixed(1) + ' Nₐ';}"
        + "_bs('icm-mode',upd);_bs('icm-ph',upd);_bs('icm-cond',upd);"
        + "if(sn){sn.addEventListener('input',upd);sn.addEventListener('change',upd);}"
        + f"if(rst)rst.addEventListener('click',function(){{_ss('icm-mode',{_js_str(mode)});_ss('icm-ph',{_js_str(ph_env)});_ss('icm-cond',{_js_str(temp_cond)});"
        + f"if(sn)sn.value='{n_mol}';upd();}});"
        + "upd();})();"
    )
    return _doc(
        register="instrument",
        title="离子共存冲突矩阵与 Nₐ / 22.4 L/mol 陷阱仪",
        subtitle="实时标定强酸、强碱、氧化还原与沉淀冲突，并核验标况气态双条件",
        body_html=body,
        script_js=js,
    )


def _build_chem_salt_purify_lab(params: dict[str, Any]) -> str:
    mode = _safe_str(params.get("mode"), "brine_purify")
    if mode not in ("brine_purify", "sulfate_test", "cation_sep"):
        mode = "brine_purify"
    step = _safe_int(params.get("step", 2), 2, lo=1, hi=4)
    reagent = _safe_str(params.get("reagent"), "Na2CO3")
    if reagent not in ("BaCl2", "NaOH", "Na2CO3", "HCl"):
        reagent = "Na2CO3"
    seg_mode = _seg_group(
        "csp-mode",
        "切换粗盐提纯与离子除杂检验实验",
        [("brine_purify", "粗盐提纯除杂"), ("sulfate_test", "SO₄²⁻ 检验顺序"), ("cation_sep", "沉淀溶解分离")],
        mode,
    )
    seg_reag = _seg_group(
        "csp-reag",
        "选择当前加入过量试剂",
        [("NaOH", "过量 NaOH"), ("BaCl2", "过量 BaCl₂"), ("Na2CO3", "过量 Na₂CO₃"), ("HCl", "最后加稀 HCl")],
        reagent,
    )
    body = f"""<section class="ctrl-bar">
  {seg_mode}
  {seg_reag}
  {_slider("csp-step", "操作步序", "csp-step-v", f"第 {step} 步", 1, 4, step, "调整除杂步序")}
  <button type="button" id="csp-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <div class="lk-kpi"><span>目标离子/杂质</span><strong id="csp-k1">Ca²⁺, Mg²⁺, SO₄²⁻</strong></div>
  <div class="lk-kpi"><span>核心试剂顺序</span><strong id="csp-k2">Na₂CO₃ 必须在 BaCl₂ 之后</strong></div>
  <div class="lk-kpi"><span>滤液终态</span><strong id="csp-k3">纯净 NaCl 溶液</strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="粗盐提纯除杂试剂顺序与硫酸根检验流程图">
      <title>盐类提纯、除杂试剂顺序与硫酸根离子检验台</title>
      <desc>演示粗盐中 Mg2+ Ca2+ SO₄²⁻ 除杂顺序与过滤后加盐酸，以及先酸化再加 BaCl2 排干扰</desc>
      {_defs_4layer_extra("csp", 640, 400)}
      <rect width="640" height="400" rx="10" fill="var(--surface)" stroke="var(--border)"/>
      <rect width="640" height="400" rx="10" fill="url(#csp-dots)"/>
      <g data-s="1">
        <rect x="44" y="64" width="124" height="72" rx="8" fill="url(#csp-wash-i)" stroke="var(--info)" stroke-width="2"/>
        <text class="th" x="106" y="96" text-anchor="middle">Step 1 溶解/除杂</text>
        <text class="ts" id="csp-b1" x="106" y="120" text-anchor="middle">Mg<tspan dy="-0.35em" font-size="0.72em">2+</tspan><tspan dy="0.35em"> → Mg(OH)</tspan><tspan dy="0.25em" font-size="0.72em">2</tspan><tspan dy="-0.25em">↓</tspan></text>
        <line x1="168" y1="100" x2="202" y2="100" stroke="var(--accent)" stroke-width="2" marker-end="url(#csp-ah-a)"/>
        <rect x="204" y="64" width="124" height="72" rx="8" fill="url(#csp-wash-a)" stroke="var(--accent)" stroke-width="2"/>
        <text class="th" x="266" y="96" text-anchor="middle">Step 2 除 SO<tspan dy="0.25em" font-size="0.72em">4</tspan><tspan dy="-0.25em">&#8203;</tspan><tspan dy="-0.35em" font-size="0.72em">2-</tspan></text>
        <text class="ts" id="csp-b2" x="266" y="120" text-anchor="middle">BaCl<tspan dy="0.25em" font-size="0.72em">2</tspan><tspan dy="-0.25em"> → BaSO</tspan><tspan dy="0.25em" font-size="0.72em">4</tspan><tspan dy="-0.25em">↓</tspan></text>
        <line x1="328" y1="100" x2="362" y2="100" stroke="var(--accent)" stroke-width="2" marker-end="url(#csp-ah-a)"/>
        <rect x="364" y="64" width="124" height="72" rx="8" fill="url(#csp-wash-o)" stroke="var(--ok)" stroke-width="2"/>
        <text class="th" x="426" y="96" text-anchor="middle">Step 3 除Ca/Ba<tspan dy="-0.35em" font-size="0.72em">2+</tspan></text>
        <text class="ts" id="csp-b3" x="426" y="120" text-anchor="middle">Na<tspan dy="0.25em" font-size="0.72em">2</tspan><tspan dy="-0.25em">CO</tspan><tspan dy="0.25em" font-size="0.72em">3</tspan><tspan dy="-0.25em">(必须在Ba后)</tspan></text>
        <line x1="488" y1="100" x2="516" y2="100" stroke="var(--accent)" stroke-width="2" marker-end="url(#csp-ah-a)"/>
        <rect x="518" y="64" width="84" height="72" rx="8" fill="var(--surface)" stroke="var(--text)" stroke-width="2"/>
        <text class="th" x="560" y="96" text-anchor="middle">Step 4</text>
        <text class="ts" id="csp-b4" x="560" y="120" text-anchor="middle">过滤+HCl</text>
      </g>
      <g data-s="2">
        <rect x="76" y="176" width="488" height="128" rx="10" fill="var(--surface)" stroke="var(--border-bright)" stroke-width="1.6"/>
        <circle id="csp-hi" cx="266" cy="152" r="9" fill="url(#csp-halo)" stroke="var(--accent)" stroke-width="1.5"/>
        <text class="th lk-halo" id="csp-mid-t" x="320" y="210" text-anchor="middle">先过滤除沉淀, 再加稀 HCl 除杂</text>
        <text class="ts lk-halo" id="csp-mid-s" x="320" y="244" text-anchor="middle">未过滤先加酸会溶解 CaCO<tspan dy="0.25em" font-size="0.72em">3</tspan><tspan dy="-0.25em"> 等沉淀!</tspan></text>
        <text class="ve-el lk-halo" id="csp-mid-r" x="320" y="280" text-anchor="middle">蒸发结晶: 出现较多固体靠余热蒸干</text>
      </g>
      <text class="ts lk-halo" id="csp-foot" x="320" y="366" text-anchor="middle">过量试剂不增杂, 后试剂能除前杂</text>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>粗盐提纯的核心是<strong>不增杂、能除尽</strong>：BaCl<sub>2</sub> 必须在 Na<sub>2</sub>CO<sub>3</sub> 之前加入，且必须先过滤全部沉淀再向滤液滴加稀盐酸调中性。</figcaption>
  <ol class="ve-cap">
    <li>NaOH 位置灵活（BaCl<sub>2</sub> 前后均可），但 Na<sub>2</sub>CO<sub>3</sub> 必须位于 BaCl<sub>2</sub> 之后以除去过量 Ba<sup>2+</sup>。</li>
    <li>检验 SO<sub>4</sub><sup>2&minus;</sup> 须先加稀盐酸酸化（排除 Ag<sup>+</sup>、CO<sub>3</sub><sup>2&minus;</sup>、SO<sub>3</sub><sup>2&minus;</sup> 干扰）且无现象后，再滴加 BaCl<sub>2</sub>。</li>
    <li>离子分离提纯遵循“先溶解过滤除不溶物，再控 pH 或沉淀转化分离目标离子”。</li>
  </ol>
</figure>"""
    js = (
        "(function(){" + _JS_SEG_HELPER +
        "var sst=document.getElementById('csp-step'),sv=document.getElementById('csp-step-v'),"
        "k1=document.getElementById('csp-k1'),k2=document.getElementById('csp-k2'),k3=document.getElementById('csp-k3'),"
        "b1=document.getElementById('csp-b1'),b2=document.getElementById('csp-b2'),b3=document.getElementById('csp-b3'),b4=document.getElementById('csp-b4'),"
        "hi=document.getElementById('csp-hi'),mt=document.getElementById('csp-mid-t'),ms=document.getElementById('csp-mid-s'),mr=document.getElementById('csp-mid-r'),"
        "ft=document.getElementById('csp-foot'),rst=document.getElementById('csp-reset');"
        "function upd(){var md=_gs('csp-mode','brine_purify'),rg=_gs('csp-reag','Na2CO3'),sp=sst?+sst.value:2;"
        "if(sv)sv.textContent='第 '+sp+' 步';var hx=[106,266,426,560][sp-1];if(hi)hi.setAttribute('cx',String(hx));"
        "if(md==='brine_purify'){"
        "if(b1)b1.textContent='Mg²⁺ → Mg(OH)₂↓';if(b2)b2.textContent='BaCl₂ → BaSO₄↓';if(b3)b3.textContent='Na₂CO₃除Ca²⁺/Ba²⁺';if(b4)b4.textContent='过滤+HCl';"
        "if(k1)k1.textContent='杂质: Ca²⁺, Mg²⁺, SO₄²⁻';if(k2)k2.textContent='Na₂CO₃ 必须在 BaCl₂ 之后';if(k3)k3.textContent=rg==='HCl'?'过量 OH⁻/CO₃²⁻ → H₂O/CO₂↑':'当前试剂: '+rg;"
        "if(mt)mt.textContent='先过滤除沉淀, 再加稀 HCl 除杂';if(ms)ms.textContent='未过滤先加酸会溶解 Mg(OH)₂/BaCO₃!';}"
        "else if(md==='sulfate_test'){"
        "if(b1)b1.textContent='① 先加足量稀HCl';if(b2)b2.textContent='无气体无沉淀';if(b3)b3.textContent='② 再滴加 BaCl₂';if(b4)b4.textContent='白沉 BaSO₄';"
        "if(k1)k1.textContent='待检: SO₄²⁻ (排CO₃²⁻/Ag⁺)';if(k2)k2.textContent='严禁混加或用 HNO₃酸化';if(k3)k3.textContent='生成不溶于酸的白色 BaSO₄↓';"
        "if(mt)mt.textContent='检验: 先稀 HCl 酸化 → 再 BaCl₂';if(ms)ms.textContent='若改用稀 HNO₃ 会氧化 SO₃²⁻!';}"
        "else{if(b1)b1.textContent='加氧化剂/调pH';if(b2)b2.textContent='生成目标氢氧化物';if(b3)b3.textContent='洗涤+灼烧/结晶';if(b4)b4.textContent='收率校验';"
        "if(k1)k1.textContent='阳离子沉淀转化';if(k2)k2.textContent='小 Ksp 沉淀更易先析出';if(k3)k3.textContent='不溶物溶解→过滤→提纯';"
        "if(mt)mt.textContent='控制 pH 使杂质沉淀主离子保留';if(ms)ms.textContent='洗涤终点: 检最后洗涤液无干扰离子';}"
        "if(mr)mr.textContent='第 '+sp+'/4 步 · 试剂: '+rg;"
        "if(ft)ft.textContent='除杂原则: 不增 · 不减 · 易分离';}"
        "_bs('csp-mode',upd);_bs('csp-reag',upd);if(sst){sst.addEventListener('input',upd);sst.addEventListener('change',upd);}"
        "if(rst)rst.addEventListener('click',function(){_ss('csp-mode','" + mode + "');_ss('csp-reag','" + reagent + "');if(sst)sst.value='" + str(step) + "';upd();});upd();})();"
    )
    return _doc(
        register="paper",
        title="粗盐提纯试剂顺序与硫酸根检验台",
        subtitle="专项演练粗盐除杂试剂前后顺序、过滤与加酸时机及 SO₄²⁻ 排干扰检验",
        body_html=body,
        script_js=js,
    )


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
        [("conc_H2SO4", "浓 H₂SO₄"), ("conc_HNO3", "浓 HNO₃"), ("dilute_HNO3", "稀 HNO₃"), ("dilute_H2SO4", "稀 H₂SO₄")],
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
  <label for="cca-heat"><input id="cca-heat" type="checkbox" aria-label="是否加热"{' checked' if heated else ''}> 加热 (Δ)</label>
  <button type="button" id="cca-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <div class="lk-kpi"><span>反应状态</span><strong id="cca-k1">氧化生成 SO₂↑</strong></div>
  <div class="lk-kpi"><span>气体产物</span><strong id="cca-k2">SO₂ (刺激性气味)</strong></div>
  <div class="lk-kpi"><span>酸的核心作用</span><strong id="cca-k3">既作氧化剂又作酸</strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="浓硫酸与浓稀硝酸特性对比实验台">
      <title>浓硫酸、浓稀硝酸与单质反应特性实验室</title>
      <desc>对比常温钝化、浓硫酸氧化性与酸性双体现、硝酸还原产物浓度规律及浓硫酸稀释操作</desc>
      {_defs_4layer_extra("cca", 640, 400)}
      <rect width="640" height="400" rx="10" fill="var(--surface)" stroke="var(--border)"/>
      <rect width="640" height="400" rx="10" fill="url(#cca-dots)"/>
      <g data-s="1">
        <rect x="52" y="76" width="196" height="196" rx="12" fill="var(--surface)" stroke="var(--text)" stroke-width="2.2"/>
        <rect id="cca-liq" x="62" y="170" width="176" height="94" rx="6" fill="url(#cca-wash-i)" opacity="0.72"/>
        <rect id="cca-sol" x="122" y="226" width="56" height="28" rx="4" fill="var(--accent)" stroke="var(--surface)" stroke-width="1.4"/>
        <circle id="cca-bub1" cx="136" cy="202" r="5" fill="var(--surface)" stroke="var(--accent)" stroke-width="1.6"/>
        <circle id="cca-bub2" cx="164" cy="184" r="6" fill="var(--surface)" stroke="var(--accent)" stroke-width="1.6"/>
        <text class="th" id="cca-tube-t" x="150" y="114" text-anchor="middle">加热浓酸反应管</text>
        <text class="ve-el lk-halo" id="cca-gas-t" x="150" y="148" text-anchor="middle">放出 SO<tspan dy="0.25em" font-size="0.72em">2</tspan><tspan dy="-0.25em">↑</tspan></text>
      </g>
      <g data-s="2">
        <rect x="278" y="64" width="318" height="224" rx="10" fill="var(--surface)" stroke="var(--border-bright)" stroke-width="1.6"/>
        <text class="th lk-halo" id="cca-eq" x="437" y="102" text-anchor="middle">Cu+2H<tspan dy="0.25em" font-size="0.72em">2</tspan><tspan dy="-0.25em">SO</tspan><tspan dy="0.25em" font-size="0.72em">4</tspan><tspan dy="-0.25em">(浓)=CuSO</tspan><tspan dy="0.25em" font-size="0.72em">4</tspan><tspan dy="-0.25em">+SO</tspan><tspan dy="0.25em" font-size="0.72em">2</tspan><tspan dy="-0.25em">↑+2H</tspan><tspan dy="0.25em" font-size="0.72em">2</tspan><tspan dy="-0.25em">O</tspan></text>
        <text class="ts lk-halo" id="cca-mech" x="437" y="142" text-anchor="middle">实质: 强氧化性(S +6→+4)+酸性</text>
        <text class="ts lk-halo" id="cca-pass" x="437" y="178" text-anchor="middle">冷浓 H<tspan dy="0.25em" font-size="0.72em">2</tspan><tspan dy="-0.25em">SO</tspan><tspan dy="0.25em" font-size="0.72em">4</tspan><tspan dy="-0.25em">/HNO</tspan><tspan dy="0.25em" font-size="0.72em">3</tspan><tspan dy="-0.25em"> 使 Fe/Al 钝化</tspan></text>
        <text class="ts lk-halo" id="cca-stop" x="437" y="214" text-anchor="middle">浓 H<tspan dy="0.25em" font-size="0.72em">2</tspan><tspan dy="-0.25em">SO</tspan><tspan dy="0.25em" font-size="0.72em">4</tspan><tspan dy="-0.25em"> 变稀后与 Cu 停止反应!</tspan></text>
        <text class="ve-el lk-halo" id="cca-dil" x="437" y="258" text-anchor="middle">稀释: 浓硫酸沿壁入水不断搅拌</text>
      </g>
      <text class="th lk-halo" id="cca-foot" x="320" y="366" text-anchor="middle">硝酸不产 H<tspan dy="0.25em" font-size="0.72em">2</tspan><tspan dy="-0.25em"> · 浓酸稀释严禁水入酸</tspan></text>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>浓硫酸与铜反应需<strong>加热</strong>，既体现氧化性又体现酸性；随反应进行酸变稀反应即停止。冷浓 H<sub>2</sub>SO<sub>4</sub> 与浓 HNO<sub>3</sub> 可使 Fe、Al 发生<strong>钝化</strong>（化学变化生成致密氧化膜）。</figcaption>
  <ol class="ve-cap">
    <li>吸水性（物理干燥剂，不能干燥 NH<sub>3</sub>、H<sub>2</sub>S）vs 脱水性（化学变化，按 H:O=2:1 脱去有机物氢氧使蔗糖炭化）。</li>
    <li>浓硝酸还原主要产物为红棕色 NO<sub>2</sub>，稀硝酸还原主要产物为无色 NO（遇空气变红棕色），均不放出 H<sub>2</sub>。</li>
    <li>稀释浓硫酸切忌“水入酸”，必须“酸入水、沿内壁、慢倾倒、勤搅拌”。</li>
  </ol>
</figure>"""
    js = (
        "(function(){" + _JS_SEG_HELPER +
        "var sh=document.getElementById('cca-heat'),k1=document.getElementById('cca-k1'),k2=document.getElementById('cca-k2'),k3=document.getElementById('cca-k3'),"
        "b1=document.getElementById('cca-bub1'),b2=document.getElementById('cca-bub2'),gt=document.getElementById('cca-gas-t'),tt=document.getElementById('cca-tube-t'),"
        "eq=document.getElementById('cca-eq'),mc=document.getElementById('cca-mech'),ps=document.getElementById('cca-pass'),sp=document.getElementById('cca-stop'),"
        "ft=document.getElementById('cca-foot'),rst=document.getElementById('cca-reset');"
        "function upd(){var ac=_gs('cca-acid','conc_H2SO4'),mt=_gs('cca-metal','Cu'),ht=sh?sh.checked:true;"
        "var eqs='待组合',gas='无明显气体',st='常温无反应',act='强酸性',pas='注意浓度与加热条件',stp='浓酸变稀时氧化性降低';"
        "if(ac==='conc_H2SO4'){"
        "if(mt==='Fe'&&!ht){st='钝化(致密氧化膜)';gas='无明显气泡';eqs='冷浓H₂SO₄ + Fe → 表面钝化(化学变化)';act='强氧化性使表面致密氧化';pas='Fe、Al 常温遇冷浓 H₂SO₄ 钝化!';}"
        "else if(mt==='Fe'&&ht){st='剧烈氧化反应';gas='SO₂↑ (无H₂)';eqs='2Fe + 6H₂SO₄(浓) = Fe₂(SO₄)₃ + 3SO₂↑ + 6H₂O';act='强氧化性+酸性';}"
        "else if(mt==='Cu'){if(ht){st='加热反应';gas='SO₂↑ (刺激性)';eqs='Cu + 2H₂SO₄(浓) = CuSO₄ + SO₂↑ + 2H₂O';act='既作氧化剂(1:1)又作酸';stp='变稀后 Cu 与稀 H₂SO₄ 不反应, 酸有剩余';}else{st='常温不反应(需Δ)';gas='无气泡';eqs='Cu + 浓H₂SO₄ (常温不反应)';act='需加热触发反应';}}"
        "else{if(ht){st='碳被氧化';gas='CO₂↑ + SO₂↑';eqs='C + 2H₂SO₄(浓) = CO₂↑ + 2SO₂↑ + 2H₂O';act='仅体现强氧化性 (无盐生成)';stp='仅表现强氧化性, 检验需先验水后品红再澄清石灰水';}else{st='常温不反应(需Δ)';gas='无气泡';eqs='C + 浓H₂SO₄ (需加热)';act='强氧化性需加热';}}}"
        "else if(ac==='conc_HNO3'){"
        "if(mt==='Fe'&&!ht){st='钝化(致密氧化膜)';gas='无明显气泡';eqs='冷浓HNO₃ + Fe → 表面钝化';act='强氧化性致密氧化膜';pas='Fe/Al 冷浓硝酸钝化, 可用铝铁槽车储运';}"
        "else if(mt==='Cu'){st='剧烈反应';gas='红棕色 NO₂↑';eqs='Cu + 4HNO₃(浓) = Cu(NO₃)₂ + 2NO₂↑ + 2H₂O';act='氧化性(1/2) + 酸性(1/2)';stp='变稀后产物逐渐变为 NO↑';}"
        "else if(mt==='C'){st=ht?'剧烈氧化':'需加热';gas=ht?'CO₂↑ + NO₂↑':'无明显气体';eqs='C + 4HNO₃(浓) = CO₂↑ + 4NO₂↑ + 2H₂O';act='仅体现强氧化性';}"
        "else{st='剧烈生成 Fe³⁺';gas='红棕色 NO₂↑';eqs='Fe + 6HNO₃(浓) = Fe(NO₃)₃ + 3NO₂↑ + 3H₂O';act='强氧化性+酸性';}}"
        "else if(ac==='dilute_HNO3'){"
        "if(mt==='Cu'){st='反应放出NO';gas='无色 NO↑ (遇空气变红棕)';eqs='3Cu + 8HNO₃(稀) = 3Cu(NO₃)₂ + 2NO↑ + 4H₂O';act='氧化性(1/4) + 酸性(3/4)';}"
        "else if(mt==='Fe'){st='注意 Fe 过量→Fe²⁺';gas='无色 NO↑';eqs='Fe + 4HNO₃(稀) = Fe(NO₃)₃ + NO↑ + 2H₂O';act='过量Fe会将Fe³⁺还原为Fe²⁺';}"
        "else{st='几乎不反应';gas='无气体';eqs='C 与稀 HNO₃ 不反应';act='需浓硝酸加热';}}"
        "else{"
        "if(mt==='Fe'){st='置换反应';gas='无色 H₂↑';eqs='Fe + H₂SO₄(稀) = FeSO₄ + H₂↑';act='非氧化性酸 (H⁺得电子生成H₂)';}"
        "else{st='不反应(Cu在H后)';gas='无气体';eqs=mt+' + H₂SO₄(稀) 不反应';act='稀硫酸不与Cu/C反应';}}"
        "var hasGas=(gas.indexOf('↑')>=0);"
        "if(b1)b1.style.display=hasGas?'inline':'none';if(b2)b2.style.display=hasGas?'inline':'none';"
        "if(tt)tt.textContent=(ht?'加热(Δ) ':'常温 ')+ac+' + '+mt;"
        "if(gt)gt.textContent=gas;if(k1)k1.textContent=st;if(k2)k2.textContent=gas;if(k3)k3.textContent=act;"
        "eqs=eqs.replace(/ \\+ /g,'+').replace(/ = /g,'=');"
        "if(eq)eq.textContent=eqs.length>31?eqs.slice(0,31):eqs;if(mc)mc.textContent='酸的作用: '+act;if(ps)ps.textContent=pas.length>30?pas.slice(0,30):pas;if(sp)sp.textContent=stp.length>30?stp.slice(0,30):stp;"
        "if(ft)ft.textContent='硝酸不产 H₂ · 浓酸稀释严禁水入酸';}"
        "_bs('cca-acid',upd);_bs('cca-metal',upd);if(sh)sh.addEventListener('change',upd);"
        "if(rst)rst.addEventListener('click',function(){_ss('cca-acid','" + acid + "');_ss('cca-metal','" + metal + "');if(sh)sh.checked=" + ("true" if heated else "false") + ";upd();});upd();})();"
    )
    return _doc(
        register="instrument",
        title="浓硫酸与浓稀硝酸特性反应实验室",
        subtitle="对比常温钝化、Cu/C/Fe 与浓稀酸产物差异及酸入水稀释安全规范",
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
