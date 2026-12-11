"""Junior High Physics Kit v2 interactive template builders (8 templates)."""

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

def _build_phys_measure_thermal_lab(params: dict[str, Any]) -> str:
    mode = _safe_str(params.get("mode"), "melting_boiling")
    if mode not in ("thermometer", "melting_boiling", "specific_heat"):
        mode = "melting_boiling"
    temp_c = _safe_int(params.get("temp_c", -4), -4, lo=-20, hi=110)
    seg_mode = _seg_group(
        "pm-mode",
        "切换热学测量与相变比热模式",
        [("thermometer", "温度计读数"), ("melting_boiling", "熔沸平台曲线"), ("specific_heat", "比热容 Q=cmΔt")],
        mode,
    )
    disp_init = min(100, temp_c)
    top_y_init = max(116.0, min(294.0, 260.0 - disp_init * 1.3))
    merc_h_init = max(8.0, 304.0 - top_y_init)
    merc_fill_init = "var(--info)" if disp_init < 0 else "var(--accent)"
    thermo_ticks = "".join(
        f'<line x1="112" y1="{260 - tv * 1.3:.1f}" x2="{120 if tv % 40 == 0 else 117}" y2="{260 - tv * 1.3:.1f}" stroke="var(--text-2)" stroke-width="{1.4 if tv % 40 == 0 else 1.0}"/>'
        + (
            f'<text class="ts lk-halo" x="124" y="{264 - tv * 1.3:.1f}">{tv}℃</text>'
            if tv in (-20, 0, 20, 40, 60, 80, 100)
            else ""
        )
        for tv in (-20, -10, 0, 10, 20, 30, 40, 50, 60, 70, 80, 90, 100)
    )
    body = f"""<section class="ctrl-bar">
  {seg_mode}
  <label for="pm-temp">温度状态: <strong id="pm-tv">{temp_c}℃</strong>
    <input id="pm-temp" class="lk-slider" type="range" min="-20" max="110" value="{temp_c}" aria-label="调节温度或加热阶段">
  </label>
  <button type="button" id="pm-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar">
  <span class="lk-kpi" id="pm-out">读数: {temp_c}℃</span>
  <span class="lk-kpi" id="pm-phase">物态阶段: {'固态(冰)' if temp_c < 0 else ('冰水共存(0℃熔化平台)' if temp_c == 0 else ('液态(水)' if temp_c < 100 else '汽液共存(100℃沸腾平台)'))}</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="零下温度计与晶体熔沸吸热平台">
      <title>温度计读数、物态变化熔沸平台与比热容对比</title>
      <desc>聚焦零下温度读取方向、晶体熔化与液体沸腾恒温吸热平台及比热容温升斜率</desc>
      {_defs_4layer("pmtl")}
      <rect width="640" height="400" rx="10" fill="var(--surface)" stroke="var(--border)"/>
      <rect width="640" height="400" rx="10" fill="url(#pmtl-dots)"/>
      <g data-s="1">
        <rect x="74" y="102" width="38" height="208" rx="14" fill="var(--surface)" stroke="var(--text)" stroke-width="2.2"/>
        <rect id="pm-merc" x="81" y="{top_y_init:.1f}" width="24" height="{merc_h_init:.1f}" rx="6" fill="{merc_fill_init}"/>
        {thermo_ticks}
        <line x1="66" y1="260" x2="122" y2="260" stroke="var(--info)" stroke-width="2.2"/>
        <line id="pm-mline" x1="66" y1="{top_y_init:.1f}" x2="81" y2="{top_y_init:.1f}" stroke="var(--accent)" stroke-width="1.6" stroke-dasharray="2 2"/>
        <text class="ve-el lk-halo" id="pm-t-svg" x="60" y="{top_y_init + 4:.1f}" text-anchor="end">{disp_init}℃</text>
        <text class="ts lk-halo" x="114" y="78" text-anchor="middle">零下液柱低于0℃刻度</text>
      </g>
      <g data-s="2">
        <line x1="220" y1="302" x2="588" y2="302" stroke="var(--border-bright)" stroke-width="1.6" marker-end="url(#pmtl-ah-txt)"/>
        <line x1="224" y1="310" x2="224" y2="56" stroke="var(--border-bright)" stroke-width="1.6" marker-end="url(#pmtl-ah-txt)"/>
        <path id="pm-area" d="M224 290 L292 224 L378 224 L486 98 L568 98 L568 302 L224 302 Z" fill="url(#pmtl-g-acc)" opacity="0.45"/>
        <path id="pm-curve" fill="none" stroke="var(--accent)" stroke-width="2.8" d="M224 290 L292 224 L378 224 L486 98 L568 98"/>
        <path id="pm-curve-alt" fill="none" stroke="var(--info)" stroke-width="2.4" stroke-dasharray="6 4" d="M224 290 L330 224 L468 224 L568 122" style="display:none"/>
        <circle id="pm-halo" cx="272" cy="242" r="14" fill="url(#pmtl-halo)"/>
        <circle id="pm-dot" cx="272" cy="242" r="6" fill="var(--info)" stroke="var(--surface)" stroke-width="1.8"/>
        <text class="th lk-halo" id="pm-gtitle" x="406" y="64" text-anchor="middle">晶体熔沸恒温吸热平台</text>
        <text class="ts lk-halo" x="335" y="328" text-anchor="middle">熔化吸热 t不变</text>
        <text class="ts lk-halo" x="526" y="84" text-anchor="middle">沸腾吸热 t不变</text>
      </g>
      <g data-s="3">
        <text class="ts lk-halo" id="pm-rule" x="320" y="368" text-anchor="middle">条件: 达熔/沸点 + 继续吸热</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>零下温度计液柱在 0 ℃ 下方时，绝对值向下增大；晶体熔化与液体沸腾期间继续吸热但温度维持平台不变。</figcaption>
  <ol class="ve-cap">
    <li>读温度计先找 0 ℃ 线，液面在 0 ℃ 下方即为零下，沿刻度向下读数增大。</li>
    <li>冰在 0 ℃ 熔化吸热（固液共存），水在标准大气压 100 ℃ 沸腾吸热，温度均不变。</li>
    <li>相同热源加热等质量不同液体时，比热容 <i>c</i> 越大，温度升高越慢（图线越平缓）。</li>
  </ol>
</figure>"""
    js = (
        "(function(){" + _JS_SEG_HELPER +
        "var t=document.getElementById('pm-temp'),tv=document.getElementById('pm-tv'),out=document.getElementById('pm-out'),ph=document.getElementById('pm-phase'),"
        "mrc=document.getElementById('pm-merc'),mln=document.getElementById('pm-mline'),tsvg=document.getElementById('pm-t-svg'),dot=document.getElementById('pm-dot'),hl=document.getElementById('pm-halo'),"
        "calt=document.getElementById('pm-curve-alt'),gt=document.getElementById('pm-gtitle'),rl=document.getElementById('pm-rule'),btn=document.getElementById('pm-reset');"
        "function upd(){var md=_gs('pm-mode','melting_boiling'),tc=t?+t.value:-4,dispT=tc>100?100:tc;"
        "if(tv)tv.textContent=tc>=100?'100℃ (沸腾吸热)':(tc+'℃');"
        "var phStr=tc<0?'固态 (吸热升温)':(tc===0?'0℃ 冰水共存 (熔化平台)':(tc<100?'液态 (吸热升温)':'100℃ 沸腾吸热平台'));"
        "if(ph)ph.textContent='物态阶段: '+phStr;"
        "var topY=260-(dispT*1.3);topY=Math.max(116,Math.min(294,topY));var h=Math.max(8,304-topY);"
        "if(mrc){mrc.setAttribute('y',topY.toFixed(1));mrc.setAttribute('height',h.toFixed(1));mrc.setAttribute('fill',dispT<0?'var(--info)':'var(--accent)');}"
        "if(mln){mln.setAttribute('y1',topY.toFixed(1));mln.setAttribute('y2',topY.toFixed(1));mln.setAttribute('stroke',dispT<0?'var(--info)':'var(--accent)');}"
        "if(tsvg){tsvg.setAttribute('y',(topY+4).toFixed(1));tsvg.textContent=dispT+'℃';}"
        "if(dot){var dx=224,dy=290;"
        "if(tc<0){dx=224+(tc+20)/20*68;dy=290-(tc+20)/20*66;}"
        "else if(tc===0){dx=335;dy=224;}"
        "else if(tc<100){dx=378+tc/100*108;dy=224-tc/100*126;}"
        "else{dx=486+(tc-100)/10*82;dy=98;}"
        "dot.setAttribute('cx',dx.toFixed(1));dot.setAttribute('cy',dy.toFixed(1));"
        "if(hl){hl.setAttribute('cx',dx.toFixed(1));hl.setAttribute('cy',dy.toFixed(1));}}"
        "if(calt)calt.style.display=(md==='specific_heat')?'inline':'none';"
        "if(gt)gt.textContent=md==='thermometer'?'零下/零上温度计判读':(md==='specific_heat'?'比热对比: 小c升温快 vs 水c大':'晶体熔沸恒温吸热平台');"
        "if(rl)rl.textContent=md==='specific_heat'?'Q=cmΔt: 等Q时 c越小 Δt越大':'条件: 达熔/沸点 + 继续吸热';"
        "if(out)out.textContent='读数: '+(tc>=100?'100℃ (沸腾平台)':(tc+'℃'))+' | 模式: '+(md==='thermometer'?'温度计':(md==='specific_heat'?'比热容':'相变平台'));}"
        "_bs('pm-mode',upd);"
        "if(t){t.addEventListener('input',upd);t.addEventListener('change',upd);}"
        "if(btn)btn.addEventListener('click',function(){_ss('pm-mode','" + mode + "');if(t)t.value='" + str(temp_c) + "';upd();});upd();})();"
    )
    return _doc(
        register="instrument",
        title="温度计读数、物态变化熔沸平台与比热容台",
        subtitle="专精零下温度读数、晶体熔沸恒温平台与 Q=cmΔt 升温曲线对比",
        body_html=body,
        script_js=js,
    )


def _build_phys_optics_wave_bench(params: dict[str, Any]) -> str:
    u_cm = _safe_int(params.get("u", 25), 25, lo=5, hi=40)
    f_cm = _safe_int(params.get("f", 10), 10, lo=5, hi=15)
    half_cover = bool(params.get("cover_half", False))
    body = f"""<section class="ctrl-bar">
  <label for="ow-u">物距 <i>u</i> (<i>f</i>={f_cm}cm): <strong id="ow-uv">{u_cm} cm</strong>
    <input class="lk-slider" id="ow-u" type="range" min="5" max="40" value="{u_cm}" aria-label="调整物距 u">
  </label>
  <label for="ow-cov"><input id="ow-cov" type="checkbox" aria-label="遮挡上半透镜"{' checked' if half_cover else ''}> 遮挡上半透镜</label>
  <button type="button" id="ow-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <div class="lk-kpi"><span>物距 u / 焦距 f</span><strong id="ow-k-u">{u_cm} / {f_cm} cm</strong></div>
  <div class="lk-kpi"><span>像距 v</span><strong id="ow-k-v">{f'{(f_cm*u_cm)/(u_cm-f_cm):.1f} cm' if u_cm!=f_cm else '∞ (平行光)'}</strong></div>
  <div class="lk-kpi"><span>成像规律</span><strong id="ow-k-s">倒立缩小实像</strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="声波示波器与凸透镜动态光具座">
      <title>声波三要素与凸透镜成像光具座</title>
      <desc>展示一倍二倍焦距成像规律、遮挡半镜完整成像及声波频率振幅波形</desc>
      {_defs_4layer("ow")}
      <defs><clipPath id="ow-plot-clip"><rect x="36" y="24" width="568" height="314" rx="6"/></clipPath></defs>
      <rect x="0" y="0" width="640" height="400" fill="url(#ow-dots)"></rect>
      <line x1="42" y1="200" x2="598" y2="200" stroke="var(--border-bright)" stroke-dasharray="5 4" stroke-width="1.6"></line>
      <g data-s="1">
        <ellipse cx="320" cy="200" rx="14" ry="112" fill="url(#ow-g-info)" stroke="var(--text)" stroke-width="2.4" filter="url(#ow-glow)"></ellipse>
        <rect id="ow-mask" x="298" y="84" width="44" height="116" rx="4" fill="var(--text-2)" fill-opacity="0.58" style="display:none"></rect>
        <circle cx="{320 - f_cm * 5.5}" cy="200" r="4.5" fill="var(--text)"></circle>
        <circle cx="{320 - f_cm * 11}" cy="200" r="4.5" fill="var(--text)"></circle>
        <circle cx="{320 + f_cm * 5.5}" cy="200" r="4.5" fill="var(--text)"></circle>
        <text class="t" x="{314 - f_cm * 5.5}" y="222">F</text>
        <text class="t" x="{308 - f_cm * 11}" y="222">2F</text>
        <text class="t" x="{314 + f_cm * 5.5}" y="186">F'</text>
      </g>
      <g data-s="2" clip-path="url(#ow-plot-clip)">
        <polyline id="ow-ray1" points="182,134 320,134 464,258" fill="none" stroke="var(--accent)" stroke-width="2.2"></polyline>
        <line id="ow-ray2" x1="182" y1="134" x2="464" y2="258" stroke="var(--info)" stroke-width="2.2"></line>
        <line id="ow-ray1-ext" x1="320" y1="134" x2="265" y2="68" stroke="var(--accent)" stroke-dasharray="5 4" stroke-width="1.8" style="display:none"></line>
        <line id="ow-ray2-ext" x1="320" y1="200" x2="265" y2="68" stroke="var(--info)" stroke-dasharray="5 4" stroke-width="1.8" style="display:none"></line>
        <line id="ow-obj" x1="182" y1="200" x2="182" y2="134" stroke="var(--accent)" stroke-width="4"></line>
        <polygon id="ow-obj-tip" points="182,124 175,138 189,138" fill="var(--accent)"></polygon>
        <line id="ow-img" x1="464" y1="200" x2="464" y2="258" stroke="var(--ok)" stroke-width="4"></line>
        <polygon id="ow-img-tip" points="464,268 457,254 471,254" fill="var(--ok)"></polygon>
      </g>
      <g data-s="3">
        <text class="th" id="ow-svg-lbl" x="320" y="376" text-anchor="middle">一倍焦距分虚实 二倍焦距分大小</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>凸透镜成实像遵循“物近像远像变大”；遮挡半镜仍成完整像仅变暗。</figcaption>
  <ol class="ve-cap">
    <li>音调看频率（波形疏密），响度看振幅（峰谷高度）。</li>
    <li><i>u</i> &gt; 2<i>f</i> 成倒立缩小实像；<i>f</i> &lt; <i>u</i> &lt; 2<i>f</i> 成倒立放大实像。</li>
    <li>近视戴凹透镜推后焦点，远视戴凸透镜提前会聚。</li>
  </ol>
</figure>
<div class="readout"><span class="pill" id="ow-out">像性: 倒立缩小实像 (照相机)</span></div>"""
    js = (
        "(function(){var sl=document.getElementById('ow-u'),cb=document.getElementById('ow-cov'),"
        "uv=document.getElementById('ow-uv'),out=document.getElementById('ow-out'),"
        "ku=document.getElementById('ow-k-u'),kv=document.getElementById('ow-k-v'),ks=document.getElementById('ow-k-s'),"
        "msk=document.getElementById('ow-mask'),r1=document.getElementById('ow-ray1'),r2=document.getElementById('ow-ray2'),"
        "r1e=document.getElementById('ow-ray1-ext'),r2e=document.getElementById('ow-ray2-ext'),"
        "ob=document.getElementById('ow-obj'),obt=document.getElementById('ow-obj-tip'),"
        "im=document.getElementById('ow-img'),imt=document.getElementById('ow-img-tip'),"
        "slb=document.getElementById('ow-svg-lbl'),btn=document.getElementById('ow-reset'),f="
        + str(f_cm)
        + ";function upd(){var u=sl?+sl.value:25,cov=cb&&cb.checked;if(uv)uv.textContent=u+' cm';"
        "if(ku)ku.textContent=u+' / '+f+' cm';"
        "if(msk)msk.style.display=cov?'inline':'none';"
        "var ox=320-u*5.5;if(ob){ob.setAttribute('x1',ox.toFixed(1));ob.setAttribute('x2',ox.toFixed(1));}"
        "if(obt)obt.setAttribute('points',ox.toFixed(1)+',124 '+(ox-7).toFixed(1)+',138 '+(ox+7).toFixed(1)+',138');"
        "var img='';if(u>2*f)img='倒立缩小实像(照相机)';else if(u===2*f)img='倒立等大实像';else if(u>f)img='倒立放大实像(投影仪)';else if(u===f)img='不成像';else img='正立放大虚像(放大镜)';"
        "if(ks)ks.textContent=img;"
        "if(r1e)r1e.style.display='none';if(r2e)r2e.style.display='none';"
        "if(u===f){if(kv)kv.textContent='∞ (平行光)';if(r1)r1.setAttribute('points',ox.toFixed(1)+',134 320,134 584,'+(134+66*(584-320)/(f*5.5)).toFixed(1));"
        "if(r2){r2.setAttribute('x1',ox.toFixed(1));r2.setAttribute('y1','134');r2.setAttribute('x2','584');r2.setAttribute('y2',(200+66*(584-320)/(u*5.5)).toFixed(1));}"
        "if(im)im.style.display='none';if(imt)imt.style.display='none';}"
        "else{var v=(f*u)/(u-f),ix=320+v*5.5,iy=200+66*(v/u);"
        "if(kv)kv.textContent=v.toFixed(1)+' cm';"
        "if(v<0){var fpx=320+f*5.5,yEnd1=134+66*(584-320)/(fpx-320),yEnd2=200+66*(584-320)/(320-ox);"
        "if(r1)r1.setAttribute('points',ox.toFixed(1)+',134 320,134 584,'+yEnd1.toFixed(1));"
        "if(r2){r2.setAttribute('x1',ox.toFixed(1));r2.setAttribute('y1','134');r2.setAttribute('x2','584');r2.setAttribute('y2',yEnd2.toFixed(1));}"
        "if(r1e){r1e.style.display='inline';r1e.setAttribute('x1','320');r1e.setAttribute('y1','134');r1e.setAttribute('x2',ix.toFixed(1));r1e.setAttribute('y2',iy.toFixed(1));}"
        "if(r2e){r2e.style.display='inline';r2e.setAttribute('x1','320');r2e.setAttribute('y1','200');r2e.setAttribute('x2',ix.toFixed(1));r2e.setAttribute('y2',iy.toFixed(1));}"
        "}else{var rx=ix,ry=iy;if(rx>590){var sc=(590-320)/(rx-320);rx=590;ry=200+(ry-200)*sc;}if(ry>342){var sc2=(342-200)/(ry-200);ry=342;rx=320+(rx-320)*sc2;}"
        "if(r1)r1.setAttribute('points',ox.toFixed(1)+',134 320,134 '+rx.toFixed(1)+','+ry.toFixed(1));"
        "if(r2){r2.setAttribute('x1',ox.toFixed(1));r2.setAttribute('y1','134');r2.setAttribute('x2',rx.toFixed(1));r2.setAttribute('y2',ry.toFixed(1));}}"
        "var iyShow=Math.max(36,Math.min(324,iy)),ixShow=Math.max(48,Math.min(590,ix));"
        "if(im){im.style.display='inline';im.setAttribute('x1',ixShow.toFixed(1));im.setAttribute('x2',ixShow.toFixed(1));"
        "im.setAttribute('y2',iyShow.toFixed(1));im.setAttribute('stroke-dasharray',v<0?'5 4':'');im.setAttribute('opacity',cov?'0.45':'1');}"
        "if(imt){imt.style.display='inline';imt.setAttribute('opacity',cov?'0.45':'1');"
        "if(iyShow>=200)imt.setAttribute('points',ixShow.toFixed(1)+','+(iyShow+10).toFixed(1)+' '+(ixShow-7).toFixed(1)+','+(iyShow-4).toFixed(1)+' '+(ixShow+7).toFixed(1)+','+(iyShow-4).toFixed(1));"
        "else imt.setAttribute('points',ixShow.toFixed(1)+','+(iyShow-10).toFixed(1)+' '+(ixShow-7).toFixed(1)+','+(iyShow+4).toFixed(1)+' '+(ixShow+7).toFixed(1)+','+(iyShow+4).toFixed(1));}}"
        "if(slb)slb.textContent=img;"
        "if(out)out.textContent='像性: '+img+(cov?' [遮半镜: 像完整但变暗]':'');}"
        "[sl,cb].forEach(function(el){if(el){el.addEventListener('input',upd);el.addEventListener('change',upd);}});"
        "if(btn)btn.addEventListener('click',function(){if(sl)sl.value='"
        + str(u_cm)
        + "';if(cb)cb.checked="
        + ("true" if half_cover else "false")
        + ";upd();});upd();})();"
    )
    return _doc(
        register="blueprint",
        title="声波三要素与几何光学光具座",
        subtitle="实时验证物距区间成像与遮半镜不残缺规律",
        body_html=body,
        script_js=js,
    )


def _build_phys_mech_fbd_lever(params: dict[str, Any]) -> str:
    n_ropes = _safe_int(params.get("n", 3), 3, lo=2, hi=5)
    push_n = _safe_int(params.get("push", 10), 10, lo=0, hi=30)
    body = f"""<section class="ctrl-bar">
  <label for="ml-f">推力 <i class="lk-var">F</i> (<i class="lk-var">f</i><sub>max</sub>=15N): <strong id="ml-fv">{push_n} N</strong>
    <input id="ml-f" class="lk-slider" type="range" min="0" max="30" value="{push_n}" aria-label="调整水平推力">
  </label>
  <label for="ml-n">滑轮承重股数 <i class="lk-var">n</i>: <strong id="ml-nv">{n_ropes}</strong>
    <input id="ml-n" class="lk-slider" type="range" min="2" max="5" value="{n_ropes}" aria-label="调整动滑轮承重股数">
  </label>
  <button type="button" id="ml-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar"><span class="lk-kpi" id="ml-out">状态: 静止 f={push_n}N | 绳端 s={n_ropes}h</span></div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="初中无三角FBD杠杆力臂与滑轮组">
      <title>初中无三角 FBD、静动摩擦与杠杆滑轮台</title>
      <desc>展示竖直向下重力 G、垂直作用线力臂 l 与滑轮承重段数 n</desc>
      {_defs_4layer("pmfl")}
      <rect width="640" height="400" rx="10" fill="var(--surface)" stroke="var(--border)"/>
      <rect width="640" height="400" rx="10" fill="url(#pmfl-dots)"/>
      <g data-s="1">
        <line x1="36" y1="240" x2="220" y2="240" stroke="var(--border-bright)" stroke-width="2.2"/>
        <rect x="86" y="176" width="76" height="64" rx="4" fill="url(#pmfl-g-info)" stroke="var(--text)" stroke-width="2.2"/>
        <line x1="124" y1="208" x2="124" y2="296" stroke="var(--text)" stroke-width="2.2" marker-end="url(#pmfl-ah-txt)"/>
        <line id="ml-push-arr" x1="40" y1="208" x2="86" y2="208" stroke="var(--accent)" stroke-width="2.6" marker-end="url(#pmfl-ah-acc)"/>
        <line id="ml-fric-arr" x1="162" y1="234" x2="202" y2="234" stroke="var(--info)" stroke-width="2.6" marker-end="url(#pmfl-ah-info)"/>
        <text class="ts lk-var lk-halo" x="134" y="294">G</text>
        <text class="ve-el lk-halo" id="ml-f-lbl" x="80" y="186" text-anchor="end">F推</text>
      </g>
      <g data-s="2">
        <polygon points="322,196 338,196 330,172" fill="var(--text)"/>
        <g id="ml-lever-g">
          <line x1="235" y1="172" x2="425" y2="172" stroke="var(--text)" stroke-width="3.2"/>
          <line x1="265" y1="172" x2="265" y2="236" stroke="var(--info)" stroke-width="2.4" marker-end="url(#pmfl-ah-info)"/>
          <line id="ml-lev-f" x1="405" y1="172" x2="405" y2="236" stroke="var(--accent)" stroke-width="2.4" marker-end="url(#pmfl-ah-acc)"/>
          <text class="ve-el lk-halo" x="355" y="128">力臂 <tspan class="lk-var">l</tspan></text>
        </g>
      </g>
      <g id="ml-pulley" data-s="3"></g>
      <text class="th lk-halo" x="320" y="366" text-anchor="middle">惯性不是力 | 滑轮只数挂动滑轮股数</text>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>重力永远竖直向下；力臂是支点到力作用线的垂直距离，非杆长。</figcaption>
  <ol class="ve-cap">
    <li>推箱未动时静摩擦力 <i class="lk-var">f</i><sub>静</sub> = <i class="lk-var">F</i><sub>推</sub>；滑动摩擦力只看压力与粗糙度。</li>
    <li>杠杆最小动力对应连接支点与最远作用点的最大力臂。</li>
    <li>切开定滑轮与动滑轮之间绳段数 <i class="lk-var">n</i>，满足 <i class="lk-var">s</i> = <i class="lk-var">nh</i>。</li>
  </ol>
</figure>"""
    js = (
        "(function(){var f=document.getElementById('ml-f'),n=document.getElementById('ml-n'),"
        "fv=document.getElementById('ml-fv'),nv=document.getElementById('ml-nv'),out=document.getElementById('ml-out'),"
        "pa=document.getElementById('ml-push-arr'),fa=document.getElementById('ml-fric-arr'),fl=document.getElementById('ml-f-lbl'),"
        "lg=document.getElementById('ml-lever-g'),lf=document.getElementById('ml-lev-f'),pul=document.getElementById('ml-pulley'),"
        "btn=document.getElementById('ml-reset');"
        "var NS=(document.querySelector('svg')||{}).namespaceURI||'';"
        "function mk(t,at){var e=document.createElementNS(NS,t);for(var k in at)e.setAttribute(k,String(at[k]));return e;}"
        "function upd(){var pv=f?+f.value:10,rv=n?+n.value:3;if(fv)fv.textContent=pv+' N';if(nv)nv.textContent=String(rv);"
        "var pLen=Math.max(10,pv*2.0),fLen=Math.max(10,Math.min(pv,15)*2.0);"
        "if(pa){pa.setAttribute('x1',String(86-pLen));pa.setAttribute('x2','86');}"
        "if(fa){fa.setAttribute('x1','162');fa.setAttribute('x2',String(162+fLen));}"
        "if(fl)fl.textContent=pv<=15?'静摩擦':'加速';var tilt=Math.max(-14,Math.min(14,(pv-15)*0.9));"
        "if(lg)lg.setAttribute('transform','rotate('+tilt.toFixed(1)+' 330 172)');"
        "if(lf)lf.setAttribute('y2',String(186+pv*2.2));"
        "if(pul){while(pul.firstChild)pul.removeChild(pul.firstChild);"
        "pul.appendChild(mk('circle',{cx:525,cy:105,r:24,fill:'var(--surface)',stroke:'var(--text)','stroke-width':2.2}));"
        "pul.appendChild(mk('circle',{cx:525,cy:230,r:24,fill:'url(#pmfl-g-acc)',stroke:'var(--accent)','stroke-width':2.2}));"
        "for(var i=0;i<rv;i++){var rx=495+i*(60/Math.max(1,rv-1));"
        "pul.appendChild(mk('line',{x1:rx.toFixed(1),y1:105,x2:rx.toFixed(1),y2:230,stroke:'var(--accent)','stroke-width':2.2}));}"
        "var pt=mk('text',{x:525,y:288,'text-anchor':'middle','class':'ve-el lk-halo'});pt.textContent='n='+rv+' 股';pul.appendChild(pt);}"
        "var fs=pv<=15?'静止 f_静='+pv+'N':'滑动 f_滑=15N';if(out)out.textContent=fs+' | 绳端 s='+rv+'h';}"
        "[f,n].forEach(function(el){if(el){el.addEventListener('input',upd);el.addEventListener('change',upd);}});"
        "if(btn)btn.addEventListener('click',function(){if(f)f.value='" + str(push_n) + "';if(n)n.value='" + str(n_ropes) + "';upd();});upd();})();"
    )
    return _doc(
        register="blueprint",
        title="初中受力平衡、摩擦与杠杆滑轮台",
        subtitle="对比静动摩擦、杠杆垂足力臂与滑轮组承重绳股数",
        body_html=body,
        script_js=js,
    )


def _build_phys_hydro_buoyancy(params: dict[str, Any]) -> str:
    rho_raw = _safe_float(params.get("rho_obj", 0.8), 0.8, lo=0.5, hi=2.0)
    rho_obj = _safe_int(round(rho_raw * 10), 8, lo=5, hi=20)
    depth_cm = _safe_int(params.get("depth_cm", 20), 20, lo=5, hi=30)
    body = f"""<section class="ctrl-bar">
  <label for="hb-rho">物块密度 &rho;<sub>物</sub>: <strong id="hb-rv">{rho_obj / 10:.1f} g/cm³</strong>
    <input id="hb-rho" class="lk-slider" type="range" min="5" max="20" value="{rho_obj}" aria-label="调节物块密度">
  </label>
  <label for="hb-h">自由液面深度 <i class="lk-var">h</i>: <strong id="hb-hv">{depth_cm} cm</strong>
    <input id="hb-h" class="lk-slider" type="range" min="5" max="30" value="{depth_cm}" aria-label="调节深度">
  </label>
  <button type="button" id="hb-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar">
  <span class="lk-kpi" id="hb-out">状态: 漂浮 (F浮 = G) | p = 2000 Pa</span>
  <span class="lk-kpi" id="hb-kpi-v">V排占比: 80%</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="液体压强自由液面深度与浮沉水槽">
      <title>压强、浮力与液面变化互动水槽</title>
      <desc>展示液体深度压强垂直渐变、矢量力箭 F浮 与 G 及右侧溢水杯 V排 刻度</desc>
      {_defs_4layer("phb")}
      <rect width="640" height="400" rx="10" fill="var(--surface)" stroke="var(--border)"/>
      <rect width="640" height="400" rx="10" fill="url(#phb-dots)"/>
      <defs>
        <linearGradient id="phb-depth" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="var(--info)" stop-opacity="0.10"/>
          <stop offset="100%" stop-color="var(--info)" stop-opacity="0.32"/>
        </linearGradient>
      </defs>
      <g data-s="1">
        <rect x="80" y="120" width="300" height="210" fill="url(#phb-depth)"/>
        <polyline points="80,75 80,330 380,330 380,75" fill="none" stroke="var(--text)" stroke-width="2.4"/>
        <line x1="80" y1="120" x2="380" y2="120" stroke="var(--info)" stroke-dasharray="6 3" stroke-width="2"/>
        <text class="ve-el lk-halo" x="92" y="96" text-anchor="start">自由液面 (ρ<tspan dy="0.28em" font-size="0.72em">液</tspan><tspan dy="-0.20em">=1.0)</tspan></text>
      </g>
      <g data-s="2">
        <circle id="hb-halo" cx="230" cy="145" r="36" fill="url(#phb-halo)" opacity="0"/>
        <rect id="hb-blk" x="188" y="105" width="84" height="58" rx="4" fill="var(--surface)" stroke="var(--text)" stroke-width="2.2"/>
        <line id="hb-vf" x1="230" y1="134" x2="230" y2="76" stroke="var(--ok)" stroke-width="2.5" marker-end="url(#phb-ah-ok)"/>
        <line id="hb-vg" x1="230" y1="134" x2="230" y2="194" stroke="var(--accent)" stroke-width="2.5" marker-end="url(#phb-ah-acc)"/>
        <text id="hb-f-lbl" class="ts lk-halo" x="282" y="84">F<tspan dy="0.28em" font-size="0.72em">浮</tspan></text>
        <text id="hb-g-lbl" class="ts lk-halo" x="282" y="196">G<tspan dy="0.28em" font-size="0.72em">物</tspan></text>
        <line id="hb-hline" x1="115" y1="120" x2="115" y2="250" stroke="var(--info)" stroke-width="2" marker-start="url(#phb-ah-info)" marker-end="url(#phb-ah-info)"/>
        <text id="hb-hlbl" class="ve-el lk-halo" x="122" y="188">h=20cm</text>
      </g>
      <g data-s="3">
        <polyline points="435,140 435,330 570,330 570,140" fill="none" stroke="var(--text)" stroke-width="2.2"/>
        <rect id="hb-cup-fill" x="437" y="210" width="131" height="118" fill="url(#phb-g-info)"/>
        <line x1="435" y1="178" x2="452" y2="178" stroke="var(--border-bright)" stroke-width="1.4"/>
        <line x1="435" y1="254" x2="452" y2="254" stroke="var(--border-bright)" stroke-width="1.4"/>
        <text class="th lk-halo" x="502" y="122" text-anchor="middle">溢水杯 V<tspan dy="0.28em" font-size="0.72em">排</tspan><tspan dy="-0.20em"> 量筒</tspan></text>
        <text id="hb-cup-lbl" class="ts lk-halo" x="502" y="356" text-anchor="middle">V<tspan dy="0.28em" font-size="0.72em">排</tspan><tspan dy="-0.20em"> = 0.80 V</tspan><tspan dy="0.28em" font-size="0.72em">物</tspan></text>
        <text class="th lk-halo" x="230" y="370" text-anchor="middle">浮力看 V<tspan dy="0.28em" font-size="0.72em">排</tspan><tspan dy="-0.20em"> 不看浸没后深度</tspan></text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>液体深度 <i class="lk-var">h</i> 从自由液面竖直向下量；漂浮时 <i class="lk-var">F</i><sub>浮</sub> = <i class="lk-var">G</i><sub>物</sub>。</figcaption>
  <ol class="ve-cap">
    <li>固体有效面积取重叠小面；液体对非柱容器底先算 <i class="lk-var">p</i> 再算 <i class="lk-var">F</i>=<i class="lk-var">pS</i>。</li>
    <li>浮沉只比密度：&rho;<sub>物</sub> &lt; &rho;<sub>液</sub> 漂浮，&rho;<sub>物</sub> &gt; &rho;<sub>液</sub> 沉底。</li>
    <li>冰在纯水中漂浮融化时 <i class="lk-var">V</i><sub>排</sub> = <i class="lk-var">V</i><sub>化水</sub>，液面高度不变。</li>
  </ol>
</figure>"""
    js = (
        "(function(){var r=document.getElementById('hb-rho'),h=document.getElementById('hb-h'),"
        "rv=document.getElementById('hb-rv'),hv=document.getElementById('hb-hv'),"
        "blk=document.getElementById('hb-blk'),hl=document.getElementById('hb-halo'),"
        "vf=document.getElementById('hb-vf'),vg=document.getElementById('hb-vg'),"
        "fl=document.getElementById('hb-f-lbl'),gl=document.getElementById('hb-g-lbl'),"
        "hline=document.getElementById('hb-hline'),hlbl=document.getElementById('hb-hlbl'),"
        "cf=document.getElementById('hb-cup-fill'),cl=document.getElementById('hb-cup-lbl'),"
        "kv=document.getElementById('hb-kpi-v'),out=document.getElementById('hb-out'),btn=document.getElementById('hb-reset');"
        "function upd(){var ro=r?(+r.value)/10:0.8,dc=h?+h.value:20;if(Math.abs(ro-1.0)<=0.05)ro=1.0;"
        "if(rv)rv.textContent=ro.toFixed(1)+' g/cm³';if(hv)hv.textContent=dc+' cm';"
        "var vfrac=Math.min(1.0,ro),by=ro<1.0?(120-(1-ro)*58):(ro===1.0?185:270);"
        "if(blk)blk.setAttribute('y',by.toFixed(1));"
        "var cy=by+29,fLen=Math.min(72,38*vfrac),gLen=Math.min(76,38*ro);"
        "if(hl){hl.setAttribute('cy',cy.toFixed(1));hl.setAttribute('opacity',ro===1.0?'1':'0');}"
        "if(vf){vf.setAttribute('y1',cy.toFixed(1));vf.setAttribute('y2',(cy-fLen).toFixed(1));}"
        "if(vg){vg.setAttribute('y1',cy.toFixed(1));vg.setAttribute('y2',(cy+gLen).toFixed(1));}"
        "if(fl)fl.setAttribute('y',(cy-fLen+6).toFixed(1));if(gl)gl.setAttribute('y',(cy+gLen+4).toFixed(1));"
        "var hy=120+(dc/30)*200;if(hline)hline.setAttribute('y2',hy.toFixed(1));"
        "if(hlbl){hlbl.setAttribute('y',((120+hy)/2).toFixed(1));hlbl.textContent='h='+dc+'cm';}"
        "var ch=148*vfrac;if(cf){cf.setAttribute('y',(328-ch).toFixed(1));cf.setAttribute('height',ch.toFixed(1));}"
        "if(cl)cl.textContent='V排 = '+vfrac.toFixed(2)+' V物';"
        "if(kv)kv.textContent='V排占比: '+Math.round(vfrac*100)+'%';"
        "var st=ro<1.0?'漂浮 (F浮=G)':(ro===1.0?'悬浮临界 (ρ物=ρ液)':'沉底 (F浮+FN=G)');"
        "var pa=1000*10*(dc/100);if(out)out.textContent='状态: '+st+' | p_水 = '+pa.toFixed(0)+' Pa';}"
        "[r,h].forEach(function(el){if(el){el.addEventListener('input',upd);el.addEventListener('change',upd);}});"
        "if(btn)btn.addEventListener('click',function(){if(r)r.value='" + str(rho_obj) + "';if(h)h.value='" + str(depth_cm) + "';upd();});upd();})();"
    )
    return _doc(
        register="instrument",
        title="压强、浮力与液面变化互动水槽",
        subtitle="实时比较物体与液体密度决定漂浮、悬浮与沉底",
        body_html=body,
        script_js=js,
    )


def _build_phys_junior_circuit_em(params: dict[str, Any]) -> str:
    r_rh = _safe_int(params.get("r_rh", 10), 10, lo=0, hi=20)
    fault = _safe_str(params.get("fault"), "normal")
    if fault not in ("normal", "open_r0", "short_r0"):
        fault = "normal"
    seg_flt = _seg_group(
        "jc-flt",
        "注入电路故障",
        [("normal", "正常串联"), ("open_r0", "R0 断路"), ("short_r0", "R0 短路")],
        fault,
    )
    body = f"""<section class="ctrl-bar">
  <label for="jc-r">滑变接入 <i>R</i><sub>滑</sub> (<i>U</i>=6V, <i>R</i><sub>0</sub>=10&Omega;): <strong id="jc-rv">{r_rh} &Omega;</strong>
    <input class="lk-slider" id="jc-r" type="range" min="0" max="20" value="{r_rh}" aria-label="调节滑动变阻器">
  </label>
  <label>电路故障: {seg_flt}</label>
  <button type="button" id="jc-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <div class="lk-kpi"><span>干路电流 I</span><strong id="jc-k-i">0.30 A</strong></div>
  <div class="lk-kpi"><span>定值分压 U0</span><strong id="jc-k-u">3.00 V</strong></div>
  <div class="lk-kpi"><span>总电功率 P</span><strong id="jc-k-p">1.80 W</strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="初中无内阻动态电路与电磁对称">
      <title>初中无内阻动态电路与安培定则实验台</title>
      <desc>演示去表法辨串并联、滑变安全区间与故障树及右手安培定则</desc>
      {_defs_4layer("jc")}
      <rect x="0" y="0" width="640" height="400" fill="url(#jc-dots)"></rect>
      <g data-s="1">
        <rect id="jc-loop" x="58" y="76" width="320" height="210" rx="10" fill="none" stroke="var(--text)" stroke-width="2.6"></rect>
        <rect x="176" y="272" width="84" height="28" rx="6" fill="var(--surface)" stroke="var(--text)" stroke-width="2"></rect>
        <line x1="208" y1="268" x2="208" y2="304" stroke="var(--accent)" stroke-width="3"></line>
        <line x1="226" y1="276" x2="226" y2="296" stroke="var(--text)" stroke-width="2"></line>
        <rect id="jc-r0-box" x="104" y="54" width="88" height="44" rx="8" fill="var(--surface)" stroke="var(--accent)" stroke-width="2.4" filter="url(#jc-glow)"></rect>
        <circle id="jc-bulb" cx="148" cy="76" r="14" fill="var(--warn)" fill-opacity="0.35"></circle>
        <text class="t lk-var" x="148" y="44" text-anchor="middle">R<tspan dy="0.28em" font-size="0.72em">0</tspan><tspan dy="-0.20em">=10Ω</tspan></text>
        <text class="ts" x="218" y="324" text-anchor="middle">恒压电源 U=6V</text>
      </g>
      <g data-s="2">
        <rect x="248" y="54" width="100" height="44" rx="8" fill="var(--surface)" stroke="var(--text)" stroke-width="2.2"></rect>
        <polygon id="jc-wiper" points="298,53 290,38 306,38" fill="var(--accent)"></polygon>
        <text class="ve-el" x="298" y="118" text-anchor="middle">R<tspan dy="0.28em" font-size="0.72em">滑</tspan></text>
        <text class="ts" id="jc-rh-t" x="298" y="138" text-anchor="middle">接入 10 Ω</text>
      </g>
      <g data-s="3">
        <circle cx="515" cy="148" r="68" fill="var(--surface)" stroke="var(--info)" stroke-width="2.4" filter="url(#jc-glow)"></circle>
        <circle cx="515" cy="148" r="56" fill="none" stroke="var(--border)" stroke-dasharray="3 4"></circle>
        <line id="jc-needle" x1="515" y1="148" x2="515" y2="94" stroke="var(--accent)" stroke-width="3" stroke-linecap="round"></line>
        <circle cx="515" cy="148" r="5.5" fill="var(--text)"></circle>
        <text class="th" id="jc-amp-t" x="515" y="242" text-anchor="middle">电流表 A: 0.30A</text>
        <rect x="424" y="264" width="182" height="58" rx="10" fill="url(#jc-g-info)" stroke="var(--info)" stroke-width="1.5"></rect>
        <text class="ts" x="515" y="288" text-anchor="middle">通电螺线管 / 安培定则</text>
        <text class="ts" x="515" y="308" text-anchor="middle">右手四指顺电流→拇指N极</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>去表法（电压表当断路、电流表当导线）识别真实串并联拓扑。</figcaption>
  <ol class="ve-cap">
    <li><i>I</i> = <i>U</i> / <i>R</i> 严格同体同时；滑变按接入下接线柱判有效电阻丝。</li>
    <li>并联串联故障：电流表无示数多为干路断路，电压表示数近电源多为所测处断路。</li>
    <li>电磁辨识：有电源是电动机（受力），无电源仅电流计是发电机（电磁感应）。</li>
  </ol>
</figure>
<div class="readout"><span class="pill" id="jc-out">I = 0.30 A | U0 = 3.00 V</span></div>"""
    js = (
        "(function(){var r=document.getElementById('jc-r'),f=document.getElementById('jc-flt'),"
        "rv=document.getElementById('jc-rv'),out=document.getElementById('jc-out'),"
        "lp=document.getElementById('jc-loop'),blb=document.getElementById('jc-bulb'),"
        "wp=document.getElementById('jc-wiper'),ndl=document.getElementById('jc-needle'),"
        "at=document.getElementById('jc-amp-t'),r0b=document.getElementById('jc-r0-box'),"
        "rht=document.getElementById('jc-rh-t'),ki=document.getElementById('jc-k-i'),"
        "ku=document.getElementById('jc-k-u'),kp=document.getElementById('jc-k-p'),"
        "btn=document.getElementById('jc-reset'),fv="
        + _js_str(fault)
        + ",curDeg=0,rafId=0;"
        "function syncSeg(){if(!f)return;f.querySelectorAll('button').forEach(function(b){"
        "b.setAttribute('aria-pressed',b.getAttribute('data-val')===fv?'true':'false');});}"
        "function drawNeedle(deg){if(ndl)ndl.setAttribute('transform','rotate('+deg.toFixed(1)+' 515 148)');}"
        "function compute(){var rx=r?+r.value:10;if(rv)rv.textContent=rx+' Ω';if(rht)rht.textContent='接入 '+rx+' Ω';"
        "var wx=258+(rx/20)*80;if(wp)wp.setAttribute('points',wx.toFixed(1)+',53 '+(wx-8).toFixed(1)+',38 '+(wx+8).toFixed(1)+',38');"
        "var cur=0,u0=0;if(fv==='open_r0'){cur=0;u0=6;if(lp){lp.setAttribute('stroke','var(--border-bright)');lp.setAttribute('stroke-dasharray','6 4');}"
        "if(r0b)r0b.setAttribute('stroke','var(--risk)');if(out)out.textContent='I = 0 A | V_R0 = 6.0 V (R0断路)';}"
        "else if(fv==='short_r0'){cur=rx>0?6/rx:2.5;u0=0;if(lp){lp.setAttribute('stroke','var(--risk)');lp.setAttribute('stroke-dasharray','');}"
        "if(r0b)r0b.setAttribute('stroke','var(--border-bright)');if(out)out.textContent='I = '+(rx>0?cur.toFixed(2):'∞')+' A | V_R0 = 0 V (R0短路)';}"
        "else{cur=6/(10+rx);u0=cur*10;if(lp){lp.setAttribute('stroke','var(--accent)');lp.setAttribute('stroke-dasharray','');}"
        "if(r0b)r0b.setAttribute('stroke','var(--accent)');if(out)out.textContent='I = '+cur.toFixed(2)+' A | U0 = '+u0.toFixed(2)+' V';}"
        "if(blb)blb.setAttribute('fill-opacity',fv==='normal'?Math.min(0.9,cur*1.1).toFixed(2):'0');"
        "if(at)at.textContent='电流表 A: '+cur.toFixed(2)+'A';"
        "if(ki)ki.textContent=(fv==='short_r0'&&rx===0?'∞':cur.toFixed(2))+' A';"
        "if(ku)ku.textContent=u0.toFixed(2)+' V';if(kp)kp.textContent=(6*cur).toFixed(2)+' W';"
        "return -58+Math.min(116,cur*95);}"
        "function animTo(tDeg){if(rafId){cancelAnimationFrame(rafId);rafId=0;}"
        "if(typeof requestAnimationFrame!=='function'||typeof window.__lkLerp!=='function'){curDeg=tDeg;drawNeedle(curDeg);return;}"
        "function step(){curDeg=window.__lkLerp(curDeg,tDeg,0.22);if(Math.abs(tDeg-curDeg)<0.01){curDeg=tDeg;drawNeedle(curDeg);rafId=0;return;}drawNeedle(curDeg);rafId=requestAnimationFrame(step);}step();}"
        "function upd(){animTo(compute());}"
        "if(r){r.addEventListener('input',upd);r.addEventListener('change',upd);}"
        "if(f)f.addEventListener('click',function(e){var b=e.target.closest('button');if(!b)return;fv=b.getAttribute('data-val')||'normal';syncSeg();upd();});"
        "if(btn)btn.addEventListener('click',function(){if(r)r.value="
        + _js_str(str(r_rh))
        + ";fv="
        + _js_str(fault)
        + ";syncSeg();upd();});syncSeg();curDeg=compute();drawNeedle(curDeg);})();"
    )
    return _doc(
        register="instrument",
        title="初中无内阻动态电路与电磁实验台",
        subtitle="整合滑变极值、故障诊断真值表与右手安培定则",
        body_html=body,
        script_js=js,
    )


def _build_phys_j_motion_st_vt_graph(
    params: dict[str, Any],
    *,
    doc_fn: Callable[..., str] = _doc,
) -> str:
    mode = str(params.get("mode", "accel")).strip()
    if mode not in ("uniform", "accel", "chase"):
        mode = "accel"
    t_v = _safe_float(params.get("t"), 3.6, 0.5, 6.0)
    v0_v = _safe_float(params.get("v0"), 2.0, 1.0, 6.0)
    dv_v = _safe_float(params.get("dv"), 1.5, -1.5, 3.0)
    ti, v0i, dvi = int(round(t_v * 10)), int(round(v0_v * 10)), int(round(dv_v * 10))
    body = f"""<section class="ctrl-bar">
  {_seg_group_extra("pjm-mode", "选择运动学图像模式", [("uniform", "匀速直线运动"), ("accel", "匀加速运动"), ("chase", "双车追及相遇")], mode)}
  {_slider("pjm-t", "时间 <i>t</i>", "pjm-tv", f"{t_v:.1f} s", 5, 60, ti, "滑动时间 t 观测频闪轨迹与图像")}
  {_slider("pjm-v0", "初速 <i>v</i><sub>0</sub>", "pjm-vv", f"{v0_v:.1f} m/s", 10, 60, v0i, "调整初速度 v0")}
  {_slider("pjm-dv", "车速差/加速度", "pjm-dvv", f"{dv_v:.1f}", -15, 30, dvi, "调整加速度或乙车速差")}
  <button type="button" id="pjm-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="readout lk-kpi-bar">
  <span class="pill lk-kpi" id="pjm-k1">位移 s = 0.0 m</span>
  <span class="pill lk-kpi" id="pjm-k2">瞬时速度 v = 0.0 m/s</span>
  <span class="pill lk-kpi" id="pjm-k3">平均速度 v̄ = 0.0 m/s</span>
  <span class="pill lk-kpi" id="pjm-k4">图像关系: v-t 面积 = s</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="运动小车频闪直道与 s-t v-t 双图面积斜率联动">
      <title>频闪运动小车与 s-t 斜率、v-t 面积等价实时联动</title>
      <desc>上部直道标尺显示小车频闪残影，下部并列 s-t 与 v-t 图像实时同步斜率与面积</desc>
      {_defs_4layer_extra("pjm", 640, 400, '<clipPath id="pjm-trk-clip"><rect x="44" y="24" width="552" height="72" rx="8"/></clipPath><clipPath id="pjm-st-clip"><rect x="52" y="120" width="260" height="240"/></clipPath><clipPath id="pjm-vt-clip"><rect x="360" y="120" width="250" height="240"/></clipPath>')}
      <g data-s="1">
        <rect x="44" y="24" width="552" height="72" rx="8" fill="url(#pjm-wash-i)" stroke="var(--border)"/>
        <line x1="64" y1="76" x2="576" y2="76" stroke="var(--border-bright)" stroke-width="1.6"/>
        <g clip-path="url(#pjm-trk-clip)">
          <g id="pjm-ghosts"></g>
          <rect id="pjm-carA" x="80" y="54" width="28" height="18" rx="4" fill="var(--accent)"/>
          <line id="pjm-vecA" x1="108" y1="63" x2="146" y2="63" stroke="var(--accent)" stroke-width="2" marker-end="url(#pjm-ah-a)"/>
          <rect id="pjm-carB" x="140" y="54" width="28" height="18" rx="4" fill="var(--info)"/>
        </g>
        <text class="ts lk-halo" id="pjm-clbl" x="320" y="42" text-anchor="middle">频闪间隔 1.0 s</text>
      </g>
      <g data-s="2">
        <line x1="56" y1="354" x2="306" y2="354" stroke="var(--border-bright)" stroke-width="1.2" marker-end="url(#pjm-ah-t)"/>
        <line x1="56" y1="364" x2="56" y2="122" stroke="var(--border-bright)" stroke-width="1.2" marker-end="url(#pjm-ah-t)"/>
        <text class="ve-axis-t ts" fill="var(--text-2)" x="312" y="358">t</text>
        <text class="ve-axis-t ts" fill="var(--text-2)" x="68" y="132">s(m)</text>
        <g clip-path="url(#pjm-st-clip)">
          <path id="pjm-stA" d="" fill="none" stroke="var(--accent)" stroke-width="2.4"/>
          <path id="pjm-stB" d="" fill="none" stroke="var(--info)" stroke-width="2" stroke-dasharray="5 3"/>
          <polygon id="pjm-stri" points="160,260 210,260 210,220" fill="url(#pjm-wash-a)" stroke="var(--accent)" stroke-width="1.2"/>
          <circle id="pjm-pst" cx="180" cy="240" r="4.5" fill="var(--accent)" stroke="var(--surface)" stroke-width="1.6"/>
        </g>
        <text class="ts lk-halo" x="180" y="378" text-anchor="middle">s-t 斜率 = v</text>
      </g>
      <g data-s="3">
        <line x1="364" y1="354" x2="604" y2="354" stroke="var(--border-bright)" stroke-width="1.2" marker-end="url(#pjm-ah-t)"/>
        <line x1="364" y1="364" x2="364" y2="122" stroke="var(--border-bright)" stroke-width="1.2" marker-end="url(#pjm-ah-t)"/>
        <text class="ve-axis-t ts" fill="var(--text-2)" x="610" y="358">t</text>
        <text class="ve-axis-t ts" fill="var(--text-2)" x="380" y="132">v(m/s)</text>
        <g clip-path="url(#pjm-vt-clip)">
          <path id="pjm-area" d="" fill="url(#pjm-wash-a)"/>
          <path id="pjm-vtA" d="" fill="none" stroke="var(--accent)" stroke-width="2.4"/>
          <path id="pjm-vtB" d="" fill="none" stroke="var(--info)" stroke-width="2" stroke-dasharray="5 3"/>
          <circle id="pjm-halo-c" cx="470" cy="240" r="14" fill="url(#pjm-halo)"/>
          <circle id="pjm-pvt" cx="470" cy="240" r="4.5" fill="var(--accent)" stroke="var(--surface)" stroke-width="1.6"/>
        </g>
        <text class="ve-el lk-halo" id="pjm-albl" x="486" y="138" text-anchor="middle">面积 s = 0.0 m</text>
        <text class="ts lk-halo" x="486" y="378" text-anchor="middle">v-t 面积 = 位移 s</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span><strong><i>s</i>&ndash;<i>t</i> 图像切线斜率对应瞬时速度 <i>v</i>，<i>v</i>&ndash;<i>t</i> 图像与时间轴围成的面积精确等于位移 <i>s</i></strong>；双车同速瞬间距离取极值。</figcaption>
  <ol class="ve-cap">
    <li>匀速直线运动频闪间距均匀，<i>s</i>&ndash;<i>t</i> 为过原点倾斜直线，<i>v</i>&ndash;<i>t</i> 为水平直线。</li>
    <li>匀加速运动频闪间距逐段拉开，<i>s</i>&ndash;<i>t</i> 呈开口向上抛物线，<i>v</i>&ndash;<i>t</i> 面积为梯形。</li>
    <li>追及问题中乙车从超前位置匀速出发，两车 <i>s</i>&ndash;<i>t</i> 交点即相遇时刻。</li>
  </ol>
</figure>"""
    js = (
        "(function(){" + _JS_SEG_HELPER +
        "var st=document.getElementById('pjm-t'),sv=document.getElementById('pjm-v0'),sd=document.getElementById('pjm-dv'),"
        "tv=document.getElementById('pjm-tv'),vv=document.getElementById('pjm-vv'),dvv=document.getElementById('pjm-dvv'),"
        "gg=document.getElementById('pjm-ghosts'),cA=document.getElementById('pjm-carA'),vA=document.getElementById('pjm-vecA'),cB=document.getElementById('pjm-carB'),"
        "stA=document.getElementById('pjm-stA'),stB=document.getElementById('pjm-stB'),str=document.getElementById('pjm-stri'),pst=document.getElementById('pjm-pst'),"
        "ar=document.getElementById('pjm-area'),vtA=document.getElementById('pjm-vtA'),vtB=document.getElementById('pjm-vtB'),pvt=document.getElementById('pjm-pvt'),hl=document.getElementById('pjm-halo-c'),"
        "al=document.getElementById('pjm-albl'),cl=document.getElementById('pjm-clbl'),"
        "k1=document.getElementById('pjm-k1'),k2=document.getElementById('pjm-k2'),k3=document.getElementById('pjm-k3'),k4=document.getElementById('pjm-k4'),"
        "rst=document.getElementById('pjm-reset'),ns=gg?gg.namespaceURI:'';"
        "function upd(){var md=_gs('pjm-mode','accel'),t=st?+st.value/10:3.6,v0=sv?+sv.value/10:2.0,dv=sd?+sd.value/10:1.5;"
        "if(tv)tv.textContent=t.toFixed(1)+' s';if(vv)vv.textContent=v0.toFixed(1)+' m/s';if(dvv)dvv.textContent=dv.toFixed(1);"
        "var acc=md==='uniform'?0:(md==='chase'?Math.max(0.4,dv+1.6)*0.5:Math.max(-0.4,dv));"
        "var tStop=acc<0?(v0/(-acc)):1e9;"
        "var sFn=function(tt){var te=(acc<0&&tt>tStop)?tStop:tt;return Math.max(0,v0*te+0.5*acc*te*te);};"
        "var vFn=function(tt){return (acc<0&&tt>=tStop)?0:Math.max(0,v0+acc*tt);};"
        "var sB=function(tt){return 10+Math.max(1.5,v0+0.6)*tt;};"
        "var sMax=45,vMax=14,xTrk=function(s){return 72+Math.min(440,s/sMax*435);};"
        "var xSt=function(tt){return 56+tt/6.0*238;},ySt=function(s){return 354-Math.min(220,s/sMax*215);};"
        "var xVt=function(tt){return 364+tt/6.0*226;},yVt=function(v){return 354-Math.min(220,v/vMax*215);};"
        "if(gg){while(gg.firstChild)gg.removeChild(gg.firstChild);"
        "for(var g=0;g<=Math.floor(t);g++){var gr=document.createElementNS(ns,'rect');gr.setAttribute('x',xTrk(sFn(g)).toFixed(1));gr.setAttribute('y','54');gr.setAttribute('width','26');gr.setAttribute('height','18');gr.setAttribute('rx','4');gr.setAttribute('fill','var(--accent)');gr.setAttribute('fill-opacity','0.20');gg.appendChild(gr);}}"
        "var curS=sFn(t),curV=vFn(t),cxA=xTrk(curS);"
        "if(cA)cA.setAttribute('x',cxA.toFixed(1));if(vA){vA.setAttribute('x1',(cxA+28).toFixed(1));vA.setAttribute('x2',Math.min(578,cxA+36+Math.min(72,curV*4)).toFixed(1));vA.style.display=curV>0.01?'inline':'none';}"
        "if(cB){cB.setAttribute('x',xTrk(sB(t)).toFixed(1));cB.style.display=md==='chase'?'inline':'none';}"
        "var dSA=[],dSB=[],dVA=[],dVB=[],dAr=['M364 354'];"
        "for(var i=0;i<=60;i++){var tt=6.0*i/60;dSA.push((i===0?'M':'L')+xSt(tt).toFixed(1)+' '+ySt(sFn(tt)).toFixed(1));dSB.push((i===0?'M':'L')+xSt(tt).toFixed(1)+' '+ySt(sB(tt)).toFixed(1));dVA.push((i===0?'M':'L')+xVt(tt).toFixed(1)+' '+yVt(vFn(tt)).toFixed(1));dVB.push((i===0?'M':'L')+xVt(tt).toFixed(1)+' '+yVt(Math.max(1.5,v0+0.6)).toFixed(1));}"
        "for(var j=0;j<=30;j++){var ta=t*j/30;dAr.push('L'+xVt(ta).toFixed(1)+' '+yVt(vFn(ta)).toFixed(1));}dAr.push('L'+xVt(t).toFixed(1)+' 354 Z');"
        "if(stA)stA.setAttribute('d',dSA.join(' '));if(stB){stB.setAttribute('d',dSB.join(' '));stB.style.display=md==='chase'?'inline':'none';}"
        "if(vtA)vtA.setAttribute('d',dVA.join(' '));if(vtB){vtB.setAttribute('d',dVB.join(' '));vtB.style.display=md==='chase'?'inline':'none';}"
        "if(ar)ar.setAttribute('d',dAr.join(' '));"
        "var pxS=xSt(t),pyS=ySt(curS),pxV=xVt(t),pyV=yVt(curV);"
        "if(pst){pst.setAttribute('cx',pxS.toFixed(1));pst.setAttribute('cy',pyS.toFixed(1));}"
        "if(pvt){pvt.setAttribute('cx',pxV.toFixed(1));pvt.setAttribute('cy',pyV.toFixed(1));}"
        "if(hl){hl.setAttribute('cx',pxV.toFixed(1));hl.setAttribute('cy',pyV.toFixed(1));}"
        "var t2=Math.min(6.0,t+0.8);if(str)str.setAttribute('points',pxS.toFixed(1)+','+pyS.toFixed(1)+' '+xSt(t2).toFixed(1)+','+pyS.toFixed(1)+' '+xSt(t2).toFixed(1)+','+ySt(curS+curV*(t2-t)).toFixed(1));"
        "var vBar=t>0?curS/t:v0;"
        "if(al)al.textContent='面积 s = '+curS.toFixed(2)+' m';if(cl)cl.textContent=md==='chase'?(Math.abs(curS-sB(t))<1.2?'两车此刻相遇!':'追及间距 Δs = '+Math.abs(sB(t)-curS).toFixed(1)+' m'):(acc<0&&t>=tStop?'刹车停稳: s_max = '+curS.toFixed(2)+' m':'频闪间隔 1.0 s');"
        "if(k1)k1.textContent='位移 s = '+curS.toFixed(2)+' m';if(k2)k2.textContent='瞬时速度 v = '+curV.toFixed(1)+' m/s';"
        "if(k3)k3.textContent='平均速度 v̄ = '+vBar.toFixed(2)+' m/s';if(k4)k4.textContent='面积等价: ∫vdt = '+curS.toFixed(2)+' m';}"
        "_bs('pjm-mode',upd);[st,sv,sd].forEach(function(el){if(el){el.addEventListener('input',upd);el.addEventListener('change',upd);}});"
        f"if(rst)rst.addEventListener('click',function(){{_ss('pjm-mode','{mode}');if(st)st.value='{ti}';if(sv)sv.value='{v0i}';if(sd)sd.value='{dvi}';upd();}});upd();}})();"
    )
    return doc_fn(
        register="instrument",
        title="直线运动频闪追踪与 s-t / v-t 双图联动仪",
        subtitle="以频闪残影小车同步驱动 s-t 斜率与 v-t 面积，消除运动图像混读误区",
        body_html=body,
        script_js=js,
    )


def _build_phys_j_energy_work_pulley(
    params: dict[str, Any],
    *,
    doc_fn: Callable[..., str] = _doc,
) -> str:
    mode = str(params.get("mode", "pulley")).strip()
    if mode not in ("pulley", "incline", "pendulum"):
        mode = "pulley"
    n_v = _safe_int(params.get("n"), 3, 2, 4)
    g_obj = _safe_int(params.get("g_obj"), 60, 20, 120)
    g_pul = _safe_int(params.get("g_pul"), 15, 5, 30)
    h_v = _safe_float(params.get("h"), 2.5, 0.5, 4.5)
    hi = int(round(h_v * 10))
    body = f"""<section class="ctrl-bar">
  {_seg_group_extra("pjp-mode", "选择功与机械能装置模式", [("pulley", "滑轮组绕线 n=2..4"), ("incline", "斜面省力与效率"), ("pendulum", "滚摆动能势能转化")], mode)}
  {_slider("pjp-n", "绳段数 <i>n</i>", "pjp-nv", str(n_v), 2, 4, n_v, "切换承担物重的有效绳段数 n")}
  {_slider("pjp-go", "物重 <i>G</i><sub>物</sub>", "pjp-gov", f"{g_obj} N", 20, 120, g_obj, "调整重物重力大小")}
  {_slider("pjp-gp", "动滑轮重 <i>G</i><sub>动</sub>", "pjp-gpv", f"{g_pul} N", 5, 30, g_pul, "调整额外功来源动滑轮重或摩擦")}
  {_slider("pjp-h", "高度 <i>h</i>", "pjp-hv", f"{h_v:.1f} m", 5, 45, hi, "调整提升高度或下落高度 h")}
  <button type="button" id="pjp-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="readout lk-kpi-bar">
  <span class="pill lk-kpi" id="pjp-k1">拉力 F = 25.0 N</span>
  <span class="pill lk-kpi" id="pjp-k2">绳端移动 s = nh = 7.5 m</span>
  <span class="pill lk-kpi" id="pjp-k3">有用功 W_有 = 150 J</span>
  <span class="pill lk-kpi" id="pjp-k4">机械效率 η = 80.0%</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="滑轮组有效绳段计数、斜面效率与滚摆机械能条图">
      <title>机械功、滑轮组绕线绳段数 n 与动能势能实时转化条形图</title>
      <desc>左侧展示滑轮绕线/斜面/滚摆装置受力与运动，右侧展示有用功、额外功与机械能实时柱状分布</desc>
      {_defs_4layer_extra("pjp", 640, 400)}
      <g data-s="1">
        <rect x="28" y="24" width="356" height="350" rx="10" fill="url(#pjp-wash-i)" stroke="var(--border)"/>
        <line x1="70" y1="54" x2="340" y2="54" stroke="var(--border-bright)" stroke-width="3"/>
        <g id="pjp-rig"></g>
        <text class="ve-el lk-halo" id="pjp-rig-lbl" x="206" y="358" text-anchor="middle">有效承重绳段 n = 3</text>
      </g>
      <g data-s="2">
        <rect x="404" y="24" width="208" height="350" rx="10" fill="var(--surface)" stroke="var(--border-bright)" stroke-width="1.2"/>
        <text class="th" x="508" y="54" text-anchor="middle">机械能与效率分布</text>
        <line x1="430" y1="296" x2="590" y2="296" stroke="var(--border-bright)" stroke-width="1.2"/>
        <rect id="pjp-bar1" x="438" y="130" width="36" height="166" rx="4" fill="var(--info)"/>
        <rect id="pjp-bar2" x="490" y="110" width="36" height="186" rx="4" fill="var(--accent)"/>
        <rect id="pjp-bar3" x="542" y="236" width="36" height="60" rx="4" fill="var(--border-bright)"/>
        <text class="ts" id="pjp-bl1" x="456" y="318" text-anchor="middle">有用</text>
        <text class="ts" id="pjp-bl2" x="508" y="318" text-anchor="middle">总功</text>
        <text class="ts" id="pjp-bl3" x="560" y="318" text-anchor="middle">额外</text>
        <text class="ve-el" id="pjp-eta" x="508" y="354" text-anchor="middle">机械效率 η = 80.0%</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>任何机械都<strong>省力必费距离</strong>，<i>W</i><sub>总</sub> = <i>W</i><sub>有用</sub> + <i>W</i><sub>额外</sub> 恒成立，故机械效率 <i>&eta;</i> 永远小于 100%。</figcaption>
  <ol class="ve-cap">
    <li>数清直接连接在<strong>动滑轮</strong>上的绳子段数 <i>n</i>，即可得 <i>s</i> = <i>nh</i> 与理想拉力 <i>F</i> = (<i>G</i><sub>物</sub> + <i>G</i><sub>动</sub>) / <i>n</i>。</li>
    <li>增大物重 <i>G</i><sub>物</sub> 而不改变动滑轮重，额外功不变而有用功增大，机械效率 <i>&eta;</i> 随之提高。</li>
    <li>滚摆下降过程重力势能转化为动能并伴随少许空气阻力热耗散，总机械能缓慢微降。</li>
  </ol>
</figure>"""
    js = (
        "(function(){" + _JS_SEG_HELPER +
        "var sn=document.getElementById('pjp-n'),sgo=document.getElementById('pjp-go'),sgp=document.getElementById('pjp-gp'),sh=document.getElementById('pjp-h'),"
        "nv=document.getElementById('pjp-nv'),gov=document.getElementById('pjp-gov'),gpv=document.getElementById('pjp-gpv'),hv=document.getElementById('pjp-hv'),"
        "rg=document.getElementById('pjp-rig'),rl=document.getElementById('pjp-rig-lbl'),"
        "b1=document.getElementById('pjp-bar1'),b2=document.getElementById('pjp-bar2'),b3=document.getElementById('pjp-bar3'),"
        "bl1=document.getElementById('pjp-bl1'),bl2=document.getElementById('pjp-bl2'),bl3=document.getElementById('pjp-bl3'),et=document.getElementById('pjp-eta'),"
        "k1=document.getElementById('pjp-k1'),k2=document.getElementById('pjp-k2'),k3=document.getElementById('pjp-k3'),k4=document.getElementById('pjp-k4'),"
        "rst=document.getElementById('pjp-reset'),ns=rg?rg.namespaceURI:'';"
        "function mk(tag,at){var e=document.createElementNS(ns,tag);for(var k in at)e.setAttribute(k,String(at[k]));return e;}"
        "function upd(){var mode=_gs('pjp-mode','pulley'),n=sn?+sn.value:3,go=sgo?+sgo.value:60,gp=sgp?+sgp.value:15,h=sh?+sh.value/10:2.5;"
        "if(nv)nv.textContent=n;if(gov)gov.textContent=go+' N';if(gpv)gpv.textContent=gp+' N';if(hv)hv.textContent=h.toFixed(1)+' m';"
        "var F,sDist,wU,wE,wT,eta;"
        "if(mode==='pulley'){F=(go+gp)/n;sDist=n*h;wU=go*h;wE=gp*h;wT=wU+wE;eta=(wU/wT)*100;}"
        "else if(mode==='incline'){var L=h*2.0,fFric=gp*0.5;wU=go*h;wE=fFric*L;wT=wU+wE;F=wT/L;sDist=L;eta=(wU/wT)*100;}"
        "else{var eTot=go*4.5,ep=go*(4.5-h),ek=Math.max(0,(eTot-ep)*(1-gp*0.008)),loss=Math.max(0,eTot-ep-ek);F=go;sDist=h;wU=ek;wT=ep;wE=loss;eta=(ek+ep)/eTot*100;}"
        "if(rg){while(rg.firstChild)rg.removeChild(rg.firstChild);"
        "if(mode==='pulley'){var topY=96,botY=242-h*14;"
        "rg.appendChild(mk('circle',{cx:190,cy:topY,r:24,fill:'var(--surface)',stroke:'var(--border-bright)','stroke-width':2}));"
        "rg.appendChild(mk('circle',{cx:190,cy:botY,r:24,fill:'var(--surface)',stroke:'var(--accent)','stroke-width':2.2}));"
        "rg.appendChild(mk('line',{x1:190,y1:54,x2:190,y2:topY,stroke:'var(--border-bright)','stroke-width':2.5}));"
        "rg.appendChild(mk('rect',{x:164,y:botY+34,width:52,height:38,rx:6,fill:'var(--accent-dim)',stroke:'var(--accent)','stroke-width':1.8}));"
        "var bt=mk('text',{x:190,y:botY+58,'text-anchor':'middle',class:'t lk-halo',fill:'var(--text)'});bt.textContent=go+'N';rg.appendChild(bt);"
        "var xs=[166,184,202,216];for(var i=0;i<n;i++){rg.appendChild(mk('line',{x1:xs[i],y1:topY,x2:xs[i],y2:botY,stroke:'var(--info)','stroke-width':2}));"
        "rg.appendChild(mk('circle',{cx:xs[i],cy:(topY+botY)/2,r:9,fill:'var(--surface)',stroke:'var(--info)'}));"
        "var nt=mk('text',{x:xs[i],y:(topY+botY)/2+4,'text-anchor':'middle',class:'ts',fill:'var(--text-2)'});nt.textContent=String(i+1);rg.appendChild(nt);}"
        "rg.appendChild(mk('line',{x1:238,y1:topY,x2:278,y2:topY-32+h*8,stroke:'var(--accent)','stroke-width':2.4,'marker-end':'url(#pjp-ah-a)'}));}"
        "else if(mode==='incline'){rg.appendChild(mk('polygon',{points:'64,300 330,300 330,150',fill:'var(--surface)',stroke:'var(--border-bright)','stroke-width':2}));"
        "var pos=0.25+h/6.0,bx=64+(330-64)*pos,by=300-(300-150)*pos;"
        "rg.appendChild(mk('rect',{x:bx-18,y:by-22,width:36,height:24,rx:4,fill:'var(--accent-dim)',stroke:'var(--accent)','stroke-width':2,transform:'rotate(-29 '+bx.toFixed(1)+' '+by.toFixed(1)+')'}));"
        "rg.appendChild(mk('line',{x1:bx,y1:by-10,x2:bx+52,y2:by-38,stroke:'var(--accent)','stroke-width':2.4,'marker-end':'url(#pjp-ah-a)'}));}"
        "else{var pyR=90+h*38;rg.appendChild(mk('line',{x1:168,y1:54,x2:168,y2:pyR,stroke:'var(--text-2)','stroke-width':1.8}));"
        "rg.appendChild(mk('line',{x1:212,y1:54,x2:212,y2:pyR,stroke:'var(--text-2)','stroke-width':1.8}));"
        "rg.appendChild(mk('circle',{cx:190,cy:pyR,r:26,fill:'var(--accent-dim)',stroke:'var(--accent)','stroke-width':2.4}));"
        "var pt=mk('text',{x:190,y:pyR+5,'text-anchor':'middle',class:'ve-el lk-halo',fill:'var(--text)'});pt.textContent='滚摆';rg.appendChild(pt);}}"
        "var mRef=Math.max(100,wT,wU+wE,540),h1=Math.min(200,wU/mRef*190),h2=Math.min(200,wT/mRef*190),h3=Math.min(200,wE/mRef*190);"
        "if(b1){b1.setAttribute('y',(296-h1).toFixed(1));b1.setAttribute('height',Math.max(4,h1).toFixed(1));}"
        "if(b2){b2.setAttribute('y',(296-h2).toFixed(1));b2.setAttribute('height',Math.max(4,h2).toFixed(1));}"
        "if(b3){b3.setAttribute('y',(296-h3).toFixed(1));b3.setAttribute('height',Math.max(4,h3).toFixed(1));}"
        "if(bl1)bl1.textContent=mode==='pendulum'?'动能Ek':'有用功';if(bl2)bl2.textContent=mode==='pendulum'?'势能Ep':'总功';if(bl3)bl3.textContent=mode==='pendulum'?'热损耗':'额外功';"
        "if(rl)rl.textContent=mode==='pulley'?('有效承重绳段 n = '+n):(mode==='incline'?'斜面长 L = 2h 省力推升':'滚摆下降 h = '+h.toFixed(1)+' m');"
        "if(et)et.textContent=(mode==='pendulum'?'机械能守恒度 ':'机械效率 η = ')+eta.toFixed(1)+'%';"
        "if(k1)k1.textContent=mode==='pendulum'?('动能 Ek = '+wU.toFixed(0)+' J'):('拉力 F = '+F.toFixed(1)+' N');"
        "if(k2)k2.textContent='绳端/位移 s = '+sDist.toFixed(1)+' m';if(k3)k3.textContent=mode==='pendulum'?('势能 Ep = '+wT.toFixed(0)+' J'):('有用功 W_有 = '+wU.toFixed(0)+' J');"
        "if(k4)k4.textContent='机械效率 η = '+eta.toFixed(1)+'%';}"
        "_bs('pjp-mode',upd);[sn,sgo,sgp,sh].forEach(function(el){if(el){el.addEventListener('input',upd);el.addEventListener('change',upd);}});"
        f"if(rst)rst.addEventListener('click',function(){{_ss('pjp-mode','{mode}');if(sn)sn.value='{n_v}';if(sgo)sgo.value='{g_obj}';if(sgp)sgp.value='{g_pul}';if(sh)sh.value='{hi}';upd();}});upd();}})();"
    )
    return doc_fn(
        register="blueprint",
        title="滑轮组省力规律、机械效率与能量转化实验室",
        subtitle="手数动滑轮有效承重绳段 n，实时对比拉力 F、绳端距离 s=nh 与机械效率 η",
        body_html=body,
        script_js=js,
    )


def _build_phys_j_em_motor_generator(
    params: dict[str, Any],
    *,
    doc_fn: Callable[..., str] = _doc,
) -> str:
    mode = str(params.get("mode", "motor")).strip()
    if mode not in ("motor", "generator", "joule"):
        mode = "motor"
    theta_v = _safe_int(params.get("theta"), 45, 0, 360)
    rev_v = _safe_int(params.get("rev"), 0, 0, 1)
    r_v = _safe_int(params.get("r_ohm"), 6, 2, 12)
    body = f"""<section class="ctrl-bar">
  {_seg_group_extra("pje-mode", "选择电磁转换与焦耳定律实验", [("motor", "电动机·通电受力"), ("generator", "发电机·电磁感应"), ("joule", "焦耳定律双瓶对比")], mode)}
  {_slider("pje-theta", "线圈转角 &theta;", "pje-tv", f"{theta_v}°", 0, 360, theta_v, "旋转矩形线圈角度 theta")}
  {_slider("pje-rev", "极性反转", "pje-rv", "正向" if rev_v == 0 else "反向", 0, 1, rev_v, "切换磁场或电流方向")}
  {_slider("pje-r", "电阻 <i>R</i><sub>2</sub>", "pje-r2v", f"{r_v} Ω", 2, 12, r_v, "调整右侧焦耳热瓶电阻 R2")}
  <button type="button" id="pje-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="readout lk-kpi-bar">
  <span class="pill lk-kpi" id="pje-k1">模式: 电动机 (电能→机械能)</span>
  <span class="pill lk-kpi" id="pje-k2">外电路: 直流电源供电</span>
  <span class="pill lk-kpi" id="pje-k3">转角/切割角 θ = 45°</span>
  <span class="pill lk-kpi" id="pje-k4">力/感应方向: ab 边向上</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="电动机通电转动、发电机电磁感应与焦耳定律实验台">
      <title>电动机与发电机结构对比及焦耳定律产热实验台</title>
      <desc>对比有电源电动机与无电源发电机外电路差异，转动线圈观察受力与电流方向周期变化</desc>
      {_defs_4layer_extra("pje", 640, 400)}
      <g id="pje-em-grp" data-s="1">
        <rect x="40" y="92" width="76" height="176" rx="8" fill="url(#pje-wash-a)" stroke="var(--accent)" stroke-width="2"/>
        <text class="t lk-halo" fill="var(--text)" x="78" y="186" text-anchor="middle">N</text>
        <rect x="334" y="92" width="76" height="176" rx="8" fill="url(#pje-wash-i)" stroke="var(--info)" stroke-width="2"/>
        <text class="t lk-halo" fill="var(--text)" x="372" y="186" text-anchor="middle">S</text>
        <line x1="122" y1="130" x2="328" y2="130" stroke="var(--border-bright)" stroke-dasharray="4 3" marker-end="url(#pje-ah-t)"/>
        <line x1="122" y1="180" x2="328" y2="180" stroke="var(--border-bright)" stroke-dasharray="4 3" marker-end="url(#pje-ah-t)"/>
        <line x1="122" y1="230" x2="328" y2="230" stroke="var(--border-bright)" stroke-dasharray="4 3" marker-end="url(#pje-ah-t)"/>
        <polygon id="pje-coil" points="180,120 270,145 270,225 180,200" fill="url(#pje-wash-o)" stroke="var(--text)" stroke-width="2.4"/>
        <line id="pje-f1" x1="180" y1="160" x2="180" y2="108" stroke="var(--accent)" stroke-width="2.4" marker-end="url(#pje-ah-a)"/>
        <line id="pje-f2" x1="270" y1="185" x2="270" y2="237" stroke="var(--info)" stroke-width="2.4" marker-end="url(#pje-ah-i)"/>
        <circle id="pje-ring" cx="225" cy="296" r="14" fill="var(--surface)" stroke="var(--accent)" stroke-width="2.4"/>
        <rect x="444" y="92" width="166" height="220" rx="10" fill="var(--surface)" stroke="var(--border-bright)" stroke-width="1.4"/>
        <text class="th" id="pje-ext-t" x="527" y="124" text-anchor="middle">外电路: 电源驱动</text>
        <circle id="pje-halo-c" cx="527" cy="212" r="26" fill="url(#pje-halo)"/>
        <circle cx="527" cy="212" r="24" fill="var(--bg)" stroke="var(--border-bright)" stroke-width="1.8"/>
        <line id="pje-needle" x1="527" y1="212" x2="542" y2="196" stroke="var(--accent)" stroke-width="2.4" stroke-linecap="round"/>
        <text class="ve-el" id="pje-ext-b" x="527" y="274" text-anchor="middle">电能 → 机械能</text>
      </g>
      <g id="pje-j-grp" data-s="2" style="display:none">
        <rect x="86" y="110" width="150" height="210" rx="12" fill="url(#pje-wash-i)" stroke="var(--info)" stroke-width="2"/>
        <rect x="404" y="110" width="150" height="210" rx="12" fill="url(#pje-wash-a)" stroke="var(--accent)" stroke-width="2"/>
        <rect id="pje-t1" x="150" y="240" width="22" height="60" rx="6" fill="var(--info)"/>
        <rect id="pje-t2" x="468" y="210" width="22" height="90" rx="6" fill="var(--accent)"/>
        <text class="t" x="161" y="346" text-anchor="middle">左瓶 R<tspan dy="0.28em" font-size="0.72em">1</tspan><tspan dy="-0.20em"> = 4 Ω</tspan></text>
        <text class="t" id="pje-jr2" x="479" y="346" text-anchor="middle">右瓶 R<tspan dy="0.28em" font-size="0.72em">2</tspan><tspan dy="-0.20em"> = 6 Ω</tspan></text>
        <text class="ve-el lk-halo" id="pje-jq" x="320" y="76" text-anchor="middle">串联电流相等: Q ∝ R</text>
      </g>
      <text class="th lk-halo" id="pje-top" x="225" y="42" text-anchor="middle">换向器每转半周自动换流</text>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>区分<strong>电动机与发电机</strong>只需看外电路是否有电源：有电源为磁场对电流作用（电动机），无电源接检流计为电磁感应（发电机）。</figcaption>
  <ol class="ve-cap">
    <li>电动机利用换向器在刚越过平衡位置时自动改变线圈电流方向，保证线圈持续朝同一方向转动。</li>
    <li>发电机线圈在垂直磁感线（中性面）时切割速度平行磁场，感应电流瞬间为零。</li>
    <li>焦耳定律 <i>Q</i> = <i>I</i><sup>2</sup><i>Rt</i> 表明：串联电热丝在相同时间下电阻越大产热越多。</li>
  </ol>
</figure>"""
    js = (
        "(function(){" + _JS_SEG_HELPER +
        "var sth=document.getElementById('pje-theta'),srv=document.getElementById('pje-rev'),sr=document.getElementById('pje-r'),"
        "tv=document.getElementById('pje-tv'),rv=document.getElementById('pje-rv'),r2v=document.getElementById('pje-r2v'),"
        "emG=document.getElementById('pje-em-grp'),jG=document.getElementById('pje-j-grp'),"
        "cl=document.getElementById('pje-coil'),f1=document.getElementById('pje-f1'),f2=document.getElementById('pje-f2'),rg=document.getElementById('pje-ring'),"
        "et=document.getElementById('pje-ext-t'),eb=document.getElementById('pje-ext-b'),nd=document.getElementById('pje-needle'),"
        "t1=document.getElementById('pje-t1'),t2=document.getElementById('pje-t2'),jr2=document.getElementById('pje-jr2'),jq=document.getElementById('pje-jq'),tp=document.getElementById('pje-top'),"
        "k1=document.getElementById('pje-k1'),k2=document.getElementById('pje-k2'),k3=document.getElementById('pje-k3'),k4=document.getElementById('pje-k4'),"
        "rst=document.getElementById('pje-reset');"
        "function upd(){var md=_gs('pje-mode','motor'),th=sth?+sth.value:45,rev=srv?+srv.value:0,r2=sr?+sr.value:6;"
        "if(tv)tv.textContent=th+'°';if(rv)rv.textContent=rev===0?'正向':'反向';if(r2v)r2v.textContent=r2+' Ω';"
        "var isJ=md==='joule';"
        "if(emG)emG.style.display=isJ?'none':'inline';if(jG)jG.style.display=isJ?'inline':'none';"
        "var rad=th*Math.PI/180,dx=46*Math.cos(rad),dy=16*Math.sin(rad),sgn=(rev===0?1:-1)*(Math.cos(rad)>=0?1:-1);"
        "var x1=225-dx,x2=225+dx,yT1=132-dy,yT2=132+dy,yB1=228-dy,yB2=228+dy;"
        "if(cl)cl.setAttribute('points',x1.toFixed(1)+','+yT1.toFixed(1)+' '+x2.toFixed(1)+','+yT2.toFixed(1)+' '+x2.toFixed(1)+','+yB2.toFixed(1)+' '+x1.toFixed(1)+','+yB1.toFixed(1));"
        "var mid1=(yT1+yB1)/2,mid2=(yT2+yB2)/2,mag=md==='motor'?44:(44*Math.abs(Math.cos(rad)));"
        "if(f1){f1.setAttribute('x1',x1.toFixed(1));f1.setAttribute('x2',x1.toFixed(1));f1.setAttribute('y1',mid1.toFixed(1));f1.setAttribute('y2',(mid1-sgn*mag).toFixed(1));}"
        "if(f2){f2.setAttribute('x1',x2.toFixed(1));f2.setAttribute('x2',x2.toFixed(1));f2.setAttribute('y1',mid2.toFixed(1));f2.setAttribute('y2',(mid2+sgn*mag).toFixed(1));}"
        "if(rg)rg.setAttribute('stroke-dasharray',md==='motor'?'18 4':'none');"
        "var ndAng=(md==='motor'?(rev===0?0.7:-0.7):Math.cos(rad)*(rev===0?1.1:-1.1))-Math.PI/2;"
        "if(nd){nd.setAttribute('x2',(527+20*Math.cos(ndAng)).toFixed(1));nd.setAttribute('y2',(212+20*Math.sin(ndAng)).toFixed(1));}"
        "if(et)et.textContent=md==='motor'?'外电路: 直流电源供电':'外电路: 灵敏电流计 G';"
        "if(eb)eb.textContent=md==='motor'?'电能 → 机械能':'机械能 → 电能';"
        "var h2=Math.min(180,r2*15);if(t2){t2.setAttribute('y',(300-h2).toFixed(1));t2.setAttribute('height',h2.toFixed(1));}"
        "if(jr2)jr2.textContent='右瓶 R₂ = '+r2+' Ω';if(jq)jq.textContent='Q₂ / Q₁ = R₂ / R₁ = '+(r2/4).toFixed(2);"
        "if(tp)tp.textContent=isJ?'焦耳定律: Q = I²Rt':(md==='motor'?'换向器保证单向持续转动':'磁通变化与切割方向决定感应电流');"
        "if(k1)k1.textContent='模式: '+(isJ?'焦耳热对比':(md==='motor'?'电动机 (电→机)':'发电机 (机→电)'));"
        "if(k2)k2.textContent=isJ?'串联电流 I 相等':(md==='motor'?'外电路: 有电源':'外电路: 检流计');"
        "if(k3)k3.textContent=isJ?('R₂ / R₁ = '+(r2/4).toFixed(2)):('转角 θ = '+th+'°');"
        "if(k4)k4.textContent=isJ?('产热比 Q₂:Q₁ = '+r2+':4'):(Math.abs(Math.cos(rad))<0.12?(md==='motor'?'平衡位置(换向): 力矩为零':'中性面: 切割平行, 电流为零'):(sgn>0?'ab 边受向上作用':'ab 边受向下作用'));}"
        "_bs('pje-mode',upd);[sth,srv,sr].forEach(function(el){if(el){el.addEventListener('input',upd);el.addEventListener('change',upd);}});"
        f"if(rst)rst.addEventListener('click',function(){{_ss('pje-mode','{mode}');if(sth)sth.value='{theta_v}';if(srv)srv.value='{rev_v}';if(sr)sr.value='{r_v}';upd();}});upd();}})();"
    )
    return doc_fn(
        register="instrument",
        title="电动机、发电机原理对比与焦耳定律实验台",
        subtitle="一眼分清有电源电动机 vs 无电源发电机，并实时旋转线圈与对比焦耳热双瓶",
        body_html=body,
        script_js=js,
    )


def _build_phys_j_thermal_engine(params: dict[str, Any]) -> str:
    mode = _safe_str(params.get("mode"), "4stroke")
    if mode not in ("4stroke", "efficiency"):
        mode = "4stroke"
    stroke = _safe_int(params.get("stroke", 3), 3, lo=1, hi=4)
    eff_pct = _safe_int(params.get("eff_pct", 35), 35, lo=15, hi=55)
    stroke_names = ("1-吸气冲程", "2-压缩(机→内)", "3-做功(内→机)", "4-排气冲程")
    seg_mode = _seg_group(
        "pte-mode",
        "切换四冲程循环与热机效率分析",
        [("4stroke", "四冲程气缸"), ("efficiency", "热机效率 η")],
        mode,
    )
    body = f"""<section class="ctrl-bar">
  {seg_mode}
  <label for="pte-st">冲程步进: <strong id="pte-sv">{stroke_names[stroke - 1]}</strong>
    <input id="pte-st" class="lk-slider" type="range" min="1" max="4" value="{stroke}" aria-label="切换四冲程">
  </label>
  <label for="pte-eff">热机效率 η: <strong id="pte-ev">{eff_pct}%</strong>
    <input id="pte-eff" class="lk-slider" type="range" min="15" max="55" value="{eff_pct}" aria-label="调节热机效率百分比">
  </label>
  <button type="button" id="pte-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <div class="lk-kpi"><span>当前冲程</span><strong id="pte-k1">{stroke_names[stroke - 1]}</strong></div>
  <div class="lk-kpi"><span>能量转换</span><strong id="pte-k2">内能 → 机械能</strong></div>
  <div class="lk-kpi"><span>循环换算</span><strong id="pte-k3">4冲程 = 飞轮2转 = 做功1次</strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="内燃机四冲程与热机效率能流图">
      <title>内燃机四冲程原理与热机效率实验台</title>
      <desc>动态演示吸气压缩做功排气四冲程活塞气门动作、飞轮转动与热机能流损耗</desc>
      {_defs_4layer("pte")}
      <rect width="640" height="400" rx="10" fill="var(--surface)" stroke="var(--border)"/>
      <rect width="640" height="400" rx="10" fill="url(#pte-dots)"/>
      <g data-s="1">
        <rect x="92" y="72" width="136" height="196" rx="8" fill="var(--surface)" stroke="var(--text)" stroke-width="2.4"/>
        <rect id="pte-v1" x="116" y="56" width="24" height="16" rx="2" fill="var(--info)"/>
        <rect id="pte-v2" x="180" y="56" width="24" height="16" rx="2" fill="var(--risk)"/>
        <text class="ts lk-halo" x="128" y="46" text-anchor="middle">进气门</text>
        <text class="ts lk-halo" x="192" y="46" text-anchor="middle">排气门</text>
        <circle id="pte-spark" cx="160" cy="96" r="16" fill="var(--warn)" fill-opacity="0"/>
        <rect id="pte-piston" x="98" y="156" width="124" height="34" rx="4" fill="url(#pte-g-acc)" stroke="var(--accent)" stroke-width="2.2"/>
        <line id="pte-rod" x1="160" y1="190" x2="160" y2="294" stroke="var(--text)" stroke-width="4"/>
        <circle cx="160" cy="306" r="32" fill="var(--bg)" stroke="var(--text)" stroke-width="2.2"/>
        <line id="pte-crank" x1="160" y1="306" x2="160" y2="278" stroke="var(--accent)" stroke-width="3.2" stroke-linecap="round"/>
        <text class="th lk-halo" id="pte-st-svg" x="160" y="366" text-anchor="middle">3-做功 (内能→机械能)</text>
      </g>
      <g data-s="2">
        <rect x="296" y="68" width="298" height="248" rx="10" fill="var(--surface)" stroke="var(--border-bright)" stroke-width="1.6"/>
        <text class="th lk-halo" x="445" y="96" text-anchor="middle">热机总燃料放热 Q<tspan dy="0.28em" font-size="0.72em">放</tspan><tspan dy="-0.20em"> = mq (100%)</tspan></text>
        <rect x="322" y="118" width="246" height="28" rx="5" fill="var(--text-2)" fill-opacity="0.16" stroke="var(--text-2)"/>
        <rect id="pte-bar-w" x="322" y="170" width="86" height="26" rx="5" fill="url(#pte-g-ok)" stroke="var(--ok)" stroke-width="1.8"/>
        <text class="ts lk-halo" id="pte-lbl-w" x="322" y="164">有用机械功 W={eff_pct}%</text>
        <rect id="pte-bar-loss" x="322" y="222" width="160" height="26" rx="5" fill="url(#pte-g-acc)" stroke="var(--accent)" stroke-width="1.6"/>
        <text class="ts lk-halo" id="pte-lbl-loss" x="322" y="216">散热+废气损耗={100 - eff_pct}%</text>
        <text class="ve-el lk-halo" id="pte-eff-svg" x="445" y="286" text-anchor="middle">η = W<tspan dy="0.28em" font-size="0.72em">有用</tspan><tspan dy="-0.20em">/Q</tspan><tspan dy="0.28em" font-size="0.72em">放</tspan><tspan dy="-0.20em"> = {eff_pct}%</tspan></text>
      </g>
      <text class="ts lk-halo" x="445" y="366" text-anchor="middle">仅做功冲程对外输出机械能</text>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>四冲程内燃机 1 个工作循环包含 4 个冲程，曲轴飞轮转 2 圈，对外做功 1 次；燃料热值 <i>q</i> 与热机效率 <i>&eta;</i> 恒满足 <i>&eta;</i> = <i>W</i><sub>有用</sub> / <i>Q</i><sub>放</sub> &lt; 1。</figcaption>
  <ol class="ve-cap">
    <li>吸气冲程进气门开活塞下行；压缩冲程双门关活塞上行（机械能→内能）。</li>
    <li>做功冲程火花塞点火燃气膨胀推活塞下行（内能→机械能）；排气冲程排气门开活塞上行。</li>
    <li>若飞轮转速为 1200 r/min = 20 r/s，则每秒完成 10 个工作循环、对外做功 10 次。</li>
  </ol>
</figure>"""
    js = (
        "(function(){" + _JS_SEG_HELPER +
        "var sst=document.getElementById('pte-st'),se=document.getElementById('pte-eff'),"
        "sv=document.getElementById('pte-sv'),ev=document.getElementById('pte-ev'),"
        "k1=document.getElementById('pte-k1'),k2=document.getElementById('pte-k2'),k3=document.getElementById('pte-k3'),"
        "v1=document.getElementById('pte-v1'),v2=document.getElementById('pte-v2'),spk=document.getElementById('pte-spark'),"
        "pst=document.getElementById('pte-piston'),rod=document.getElementById('pte-rod'),crk=document.getElementById('pte-crank'),"
        "ss=document.getElementById('pte-st-svg'),bw=document.getElementById('pte-bar-w'),bl=document.getElementById('pte-bar-loss'),"
        "lw=document.getElementById('pte-lbl-w'),ll=document.getElementById('pte-lbl-loss'),es=document.getElementById('pte-eff-svg'),"
        "btn=document.getElementById('pte-reset');"
        "var names=['1-吸气冲程','2-压缩冲程','3-做功冲程','4-排气冲程'];"
        "var eng=['吸入汽油空气','机械能 → 内能','内能 → 机械能','排出高温废气'];"
        "function upd(){var md=_gs('pte-mode','4stroke'),si=sst?(+sst.value)-1:2,ef=se?+se.value:35;"
        "if(sv)sv.textContent=names[si];if(ev)ev.textContent=ef+'%';"
        "if(k1)k1.textContent=names[si];if(k2)k2.textContent=eng[si];if(k3)k3.textContent='η = '+ef+'% | 2转/1功';"
        "var pY=[202,130,146,130][si],ang=[180,0,165,350][si]*Math.PI/180;"
        "if(pst)pst.setAttribute('y',String(pY));if(rod)rod.setAttribute('y1',String(pY+34));"
        "if(crk){crk.setAttribute('x2',(160+28*Math.sin(ang)).toFixed(1));crk.setAttribute('y2',(306-28*Math.cos(ang)).toFixed(1));}"
        "if(v1)v1.setAttribute('y',si===0?'72':'56');if(v2)v2.setAttribute('y',si===3?'72':'56');"
        "if(spk)spk.setAttribute('fill-opacity',si===2?'0.85':'0');"
        "if(ss)ss.textContent=names[si]+' ('+eng[si]+')';"
        "var wpx=Math.round(246*ef/100),lpx=246-wpx;"
        "if(bw)bw.setAttribute('width',String(wpx));if(bl)bl.setAttribute('width',String(lpx));"
        "if(lw)lw.textContent='有用机械功 W='+ef+'%';if(ll)ll.textContent='废气+散热损耗='+(100-ef)+'%';"
        "if(es)es.textContent=(md==='efficiency'?'效率焦点: ':'')+'η = W有用/Q放 = '+ef+'%';}"
        "_bs('pte-mode',upd);"
        "[sst,se].forEach(function(el){if(el){el.addEventListener('input',upd);el.addEventListener('change',upd);}});"
        "if(btn)btn.addEventListener('click',function(){_ss('pte-mode','" + mode + "');if(sst)sst.value='" + str(stroke) + "';if(se)se.value='" + str(eff_pct) + "';upd();});upd();})();"
    )
    return _doc(
        register="instrument",
        title="内燃机四冲程与热机效率实验台",
        subtitle="专精四冲程气门活塞循环、飞轮转数换算与热机能流效率 η=W/Q",
        body_html=body,
        script_js=js,
    )
