"""High School Physics Kit v2 interactive template builders — Part B (4 templates)."""

from __future__ import annotations

import math
from typing import Any

from ..shell import (
    _defs_4layer,
    _doc,
    _js_str,
    _safe_float,
    _safe_int,
    _safe_str,
    _seg_group,
)


def _build_phys_mag_boundary_circle(params: dict[str, Any]) -> str:
    bound = _safe_str(params.get("bound"), "single")
    if bound not in ("single", "parallel", "circle"):
        bound = "single"
    mode = _safe_str(params.get("mode"), "scale")
    if mode not in ("scale", "rotate"):
        mode = "scale"
    v_sc = _safe_int(params.get("v_scale", 70), 70, lo=30, hi=120)
    alpha = _safe_int(params.get("alpha", 45), 45, lo=15, hi=75)
    seg_bnd = _seg_group(
        "mb-bnd",
        "选择有界磁场边界形状",
        [("single", "单边直线"), ("parallel", "双边平行"), ("circle", "圆形磁场")],
        bound,
    )
    seg_mode = _seg_group(
        "mb-mode",
        "切换放缩圆与旋转圆",
        [("scale", "放缩圆"), ("rotate", "旋转圆")],
        mode,
    )
    crosses = "".join(
        f'<path d="M{x - 4},{y - 4} L{x + 4},{y + 4} M{x + 4},{y - 4} L{x - 4},{y + 4}" '
        f'stroke="var(--text-dim)" stroke-width="1.5" stroke-linecap="round" opacity="0.55"/>'
        for x in (225, 285, 345, 405, 465, 525)
        for y in (74, 134, 194, 254, 314)
    )
    body = f"""<section class="ctrl-bar">
  {seg_bnd}
  {seg_mode}
  <label for="mb-v">轨道半径 <i class="lk-var">R</i>: <strong id="mb-vv">{v_sc}</strong>
    <input id="mb-v" class="lk-slider" type="range" min="30" max="120" value="{v_sc}" aria-label="调整粒子速率与半径 R">
  </label>
  <label for="mb-a">入射角 &alpha;: <strong id="mb-av">{alpha}°</strong>
    <input id="mb-a" class="lk-slider" type="range" min="15" max="75" value="{alpha}" aria-label="调整入射角 α">
  </label>
  <button type="button" id="mb-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar">
  <span class="lk-kpi" id="mb-out1">R = {v_sc} | 圆心角 θ = 90° | t/T = 0.25</span>
  <span class="lk-kpi" id="mb-out2">临界判据: 未穿透右边界</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="有界磁场定圆心放缩圆与旋转圆">
      <title>有界磁场带电粒子定圆心与临界轨迹</title>
      <desc>均匀 × 磁场阵列、速度垂线辅助虚线自动锁定圆心与相切临界红光警报</desc>
      {_defs_4layer("pmbc")}
      <defs><clipPath id="pmbc-plot-clip"><rect x="24" y="24" width="592" height="324" rx="8"/></clipPath></defs>
      <rect width="640" height="400" rx="10" fill="var(--surface)" stroke="var(--border)"/>
      <rect width="640" height="400" rx="10" fill="url(#pmbc-dots)"/>
      <g clip-path="url(#pmbc-plot-clip)">
        <g data-s="1">
          <rect id="mb-reg" x="180" y="38" width="380" height="304" rx="6" fill="url(#pmbc-g-info)" stroke="var(--info)" stroke-width="1.8" stroke-dasharray="5 3"/>
          <circle id="mb-creg" cx="370" cy="190" r="120" fill="url(#pmbc-g-info)" stroke="var(--info)" stroke-width="1.8" stroke-dasharray="5 3" style="display:none"/>
          {crosses}
          <text class="ts lk-halo" x="512" y="64" text-anchor="middle" fill="var(--text)">B (× 垂直入)</text>
        </g>
        <g data-s="2" data-ref="orbit">
          <line id="mb-vvec" x1="180" y1="210" x2="230" y2="160" stroke="var(--info)" stroke-width="2.2" marker-end="url(#pmbc-ah-info)"/>
          <line id="mb-rad" x1="180" y1="210" x2="255" y2="135" stroke="var(--text-2)" stroke-dasharray="4 3" stroke-width="1.6"/>
          <circle id="mb-halo" cx="255" cy="135" r="18" fill="url(#pmbc-halo)"/>
          <circle id="mb-ctr" cx="255" cy="135" r="4.5" fill="var(--text)"/>
          <circle id="mb-arc" cx="130.5" cy="160.5" r="{v_sc}" fill="none" stroke="var(--accent)" stroke-width="1.6" stroke-dasharray="4 4" opacity="0.45"/>
          <path id="mb-traj" fill="none" stroke="var(--accent)" stroke-width="2.8" d="M180 210"/>
          <circle id="mb-in" cx="180" cy="210" r="5" fill="var(--accent)" stroke="var(--surface)" stroke-width="1.8"/>
          <circle id="mb-outpt" cx="180" cy="111" r="4.5" fill="var(--ok)" stroke="var(--surface)" stroke-width="1.6"/>
          <text class="ve-el lk-halo" id="mb-olbl" x="122" y="156" text-anchor="end">圆心 O'</text>
        </g>
      </g>
      <g data-s="3">
        <text class="th lk-halo" id="mb-th-txt" x="370" y="372">偏向角 = 圆心角 θ = 90°</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span><span class="ve-ref" data-ref="orbit">速度垂线定圆心</span>：单边进出对称，偏向角严格等于圆心角 &theta;（弦切角的 2 倍），时间 <i class="lk-var">t</i> = (&theta;/2&pi;)<i class="lk-var">T</i>。</figcaption>
  <ol class="ve-cap">
    <li>洛伦兹力永不做功，只充当向心力：<i class="lk-var">R</i> = <i class="lk-var">mv</i>/(<i class="lk-var">qB</i>)，周期 <i class="lk-var">T</i> = 2&pi;<i class="lk-var">m</i>/(<i class="lk-var">qB</i>) 与速率无关。</li>
    <li>放缩圆（同向异速）：圆心在同一直线上，半径随 <i class="lk-var">v</i> 放大直至与对边相切。</li>
    <li>旋转圆（同速异向）：圆心轨迹是以入射点为圆心、<i class="lk-var">R</i> 为半径的辅助圆。</li>
  </ol>
</figure>"""
    js = (
        "(function(){var sb=document.getElementById('mb-bnd'),mb=document.getElementById('mb-mode'),"
        "sv=document.getElementById('mb-v'),sa=document.getElementById('mb-a'),"
        "vv=document.getElementById('mb-vv'),av=document.getElementById('mb-av'),"
        "rg=document.getElementById('mb-reg'),cr=document.getElementById('mb-creg'),"
        "vvv=document.getElementById('mb-vvec'),rd=document.getElementById('mb-rad'),ct=document.getElementById('mb-ctr'),"
        "hl=document.getElementById('mb-halo'),ac=document.getElementById('mb-arc'),trj=document.getElementById('mb-traj'),ol=document.getElementById('mb-olbl'),"
        "ip=document.getElementById('mb-in'),op=document.getElementById('mb-outpt'),tt=document.getElementById('mb-th-txt'),"
        "o1=document.getElementById('mb-out1'),o2=document.getElementById('mb-out2'),btn=document.getElementById('mb-reset'),"
        "b='" + bound + "',m='" + mode + "';"
        "function upd(){var R=sv?+sv.value:70,al=sa?+sa.value:45;"
        "if(vv)vv.textContent=String(R);if(av)av.textContent=al+'°';"
        "if(rg){rg.style.display=(b==='circle')?'none':'inline';rg.setAttribute('width',b==='parallel'?'64':'380');}"
        "if(cr)cr.style.display=(b==='circle')?'inline':'none';"
        "var arad=al*Math.PI/180,ix=(b==='circle'?250:180),iy=(b==='circle'?190:210);"
        "var cx=ix-R*Math.sin(arad),cy=iy-R*Math.cos(arad);"
        "if(ip){ip.setAttribute('cx',String(ix));ip.setAttribute('cy',String(iy));}"
        "if(vvv){vvv.setAttribute('x1',String(ix));vvv.setAttribute('y1',String(iy));vvv.setAttribute('x2',(ix+55*Math.cos(arad)).toFixed(1));vvv.setAttribute('y2',(iy-55*Math.sin(arad)).toFixed(1));}"
        "if(rd){rd.setAttribute('x1',String(ix));rd.setAttribute('y1',String(iy));rd.setAttribute('x2',cx.toFixed(1));rd.setAttribute('y2',cy.toFixed(1));}"
        "if(ct){ct.setAttribute('cx',cx.toFixed(1));ct.setAttribute('cy',cy.toFixed(1));}"
        "if(hl){hl.setAttribute('cx',cx.toFixed(1));hl.setAttribute('cy',cy.toFixed(1));}"
        "if(ol){if(R>=58){ol.setAttribute('x',Math.max(76,Math.min(540,cx-20)).toFixed(1));ol.setAttribute('y',(cy<74?Math.min(340,cy+30):Math.min(340,cy-26)).toFixed(1));ol.setAttribute('text-anchor','start');}"
        "else{ol.setAttribute('x',Math.max(76,Math.min(540,cx)).toFixed(1));ol.setAttribute('y',(cy-R<54?Math.min(340,cy+R+20):Math.max(40,cy-R-10)).toFixed(1));ol.setAttribute('text-anchor','middle');}}"
        "var th=2*(90-al),pierce=(b==='parallel'&&R*(1-Math.sin(arad))>64),ex=ix,ey=iy-2*R*Math.cos(arad);"
        "if(b==='circle'){var dc=Math.hypot(cx-370,cy-190)||1,cphi=Math.max(-1,Math.min(1,(R*R+dc*dc-120*120)/(2*R*dc)));"
        "var thRad=2*Math.acos(cphi);th=Math.round(thRad*180/Math.PI);"
        "var aIn=Math.atan2(iy-cy,ix-cx),aC=Math.atan2(190-cy,370-cx),dlt=aC-aIn;"
        "while(dlt>Math.PI)dlt-=2*Math.PI;while(dlt<-Math.PI)dlt+=2*Math.PI;"
        "var aOut=aIn+2*dlt;ex=cx+R*Math.cos(aOut);ey=cy+R*Math.sin(aOut);}"
        "else if(pierce){var dxB=64+R*Math.sin(arad),phiEx=Math.acos(Math.max(-1,Math.min(1,dxB/R)));"
        "th=Math.round((90-al)-phiEx*180/Math.PI);ex=244;ey=cy+R*Math.sin(phiEx);}"
        "if(op){op.setAttribute('cx',ex.toFixed(1));op.setAttribute('cy',ey.toFixed(1));}"
        "if(trj){var lgArc=th>180?1:0;trj.setAttribute('d','M'+ix+' '+iy+' A'+R+' '+R+' 0 '+lgArc+' 0 '+ex.toFixed(1)+' '+ey.toFixed(1));"
        "trj.setAttribute('stroke',pierce?'var(--risk)':'var(--accent)');}"
        "if(ac){ac.setAttribute('cx',cx.toFixed(1));ac.setAttribute('cy',cy.toFixed(1));ac.setAttribute('r',String(R));ac.setAttribute('stroke',pierce?'var(--risk)':'var(--accent)');}"
        "if(tt)tt.textContent='偏向角 = 圆心角 θ = '+th+'°'+(m==='rotate'?' (旋转圆)':' (放缩圆)');"
        "if(o1)o1.textContent='R='+R+' | 圆心角 θ='+th+'° | t/T='+(th/360).toFixed(2);"
        "if(o2)o2.textContent=b==='circle'?(Math.abs(R-120)<=3?'R=r 磁聚焦正交射出!':'圆形边界 θ = 2 arctan(r/R)'):(pierce?'相切/穿出右界警报!':'同侧射出 (θ = 2×弦切角 = '+th+'°)');}"
        "function wireSeg(seg,setter){if(!seg)return;var btns=seg.querySelectorAll('button');for(var i=0;i<btns.length;i++){(function(bt){bt.addEventListener('click',function(){setter(bt.getAttribute('data-val')||bt.value);for(var j=0;j<btns.length;j++){btns[j].setAttribute('aria-pressed',btns[j]===bt?'true':'false');}upd();});})(btns[i]);}}"
        "wireSeg(sb,function(v){b=v;});wireSeg(mb,function(v){m=v;});"
        "[sv,sa].forEach(function(el){if(el){el.addEventListener('input',upd);el.addEventListener('change',upd);}});"
        "if(btn)btn.addEventListener('click',function(){b='" + bound + "';m='" + mode + "';if(sv)sv.value='" + str(v_sc) + "';if(sa)sa.value='" + str(alpha) + "';"
        "var pairs=[[sb,b],[mb,m]];for(var k=0;k<pairs.length;k++){var g=pairs[k][0],val=pairs[k][1];if(g){var bs=g.querySelectorAll('button');for(var j=0;j<bs.length;j++)bs[j].setAttribute('aria-pressed',bs[j].getAttribute('data-val')===val?'true':'false');}}upd();});upd();})();"
    )
    return _doc(
        register="blueprint",
        title="有界磁场带电粒子定圆心与临界轨迹仪",
        subtitle="切换单边/双边/圆形边界与放缩圆/旋转圆，攻克几何定圆心与 2 倍弦切角",
        body_html=body,
        script_js=js,
    )


def _build_phys_em_rod_coupled(params: dict[str, Any]) -> str:
    mode = _safe_str(params.get("mode"), "pull")
    if mode not in ("pull", "coast", "cap", "double"):
        mode = "pull"
    b_val = _safe_float(params.get("B", 1.0), 1.0, lo=0.5, hi=2.0)
    r_val = _safe_float(params.get("R", 2.0), 2.0, lo=1.0, hi=10.0)
    f_val = _safe_float(params.get("F", 4.0), 4.0, lo=2.0, hi=12.0)
    seg_mode = _seg_group(
        "em-mode",
        "切换电磁感应单双杆模型",
        [("pull", "恒力拉单杆"), ("coast", "初速减速"), ("cap", "含容导轨"), ("double", "双杆耦合")],
        mode,
    )
    body = f"""<section class="ctrl-bar">
  <label>导轨模式: {seg_mode}</label>
  <label for="em-b">磁场 <i>B</i>: <strong id="em-bv">{b_val:.1f} T</strong>
    <input class="lk-slider" id="em-b" type="range" min="5" max="20" value="{int(round(b_val * 10))}" aria-label="调整磁感应强度 B">
  </label>
  <label for="em-r">电阻 <i>R</i>: <strong id="em-rv">{r_val:.0f} Ω</strong>
    <input class="lk-slider" id="em-r" type="range" min="1" max="10" value="{int(round(r_val))}" aria-label="调整回路总电阻 R">
  </label>
  <label for="em-f">外力 <i>F</i>: <strong id="em-fv">{f_val:.0f} N</strong>
    <input class="lk-slider" id="em-f" type="range" min="2" max="12" value="{int(round(f_val))}" aria-label="调整恒定外力 F">
  </label>
  <button type="button" id="em-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <div class="lk-kpi"><span>磁感应强度 B</span><strong id="em-k-b">{b_val:.1f} T</strong></div>
  <div class="lk-kpi"><span>终速 / 特征值</span><strong id="em-k-v">8.00 m/s</strong></div>
  <div class="lk-kpi"><span>电荷量守恒量</span><strong id="em-k-q">q = ΔΦ / R</strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="电磁感应导轨模型与v-t渐近曲线">
      <title>电磁感应单双杆动力学与 v-t 曲线联动</title>
      <desc>左侧俯视导轨切割磁感线，右侧实时显示终速渐近线或双杆共速过程</desc>
      {_defs_4layer("em")}
      <rect x="0" y="0" width="640" height="400" fill="url(#em-dots)"></rect>
      <g data-s="1">
        <rect x="44" y="88" width="234" height="196" rx="10" fill="url(#em-g-info)" stroke="var(--border)" stroke-width="1"></rect>
        <line x1="48" y1="98" x2="278" y2="98" stroke="var(--text)" stroke-width="2.6"></line>
        <line x1="48" y1="274" x2="278" y2="274" stroke="var(--text)" stroke-width="2.6"></line>
        <rect x="34" y="152" width="26" height="68" rx="4" fill="var(--surface,#fff)" stroke="var(--accent)" stroke-width="2.2"></rect>
        <text class="ts" x="26" y="191" text-anchor="end">R</text>
        <line id="em-rod1" x1="162" y1="84" x2="162" y2="288" stroke="var(--accent)" stroke-width="4.5" filter="url(#em-glow)"></line>
        <line id="em-rod2" x1="228" y1="84" x2="228" y2="288" stroke="var(--info)" stroke-width="4" style="display:none"></line>
        <line id="em-fvec" x1="162" y1="186" x2="204" y2="186" stroke="var(--ok)" stroke-width="3" marker-end="url(#em-ah-ok)"></line>
        <line id="em-famp" x1="162" y1="212" x2="122" y2="212" stroke="var(--risk)" stroke-width="2.6" marker-end="url(#em-ah-risk)"></line>
        <line id="em-icur" x1="138" y1="98" x2="96" y2="98" stroke="var(--info)" stroke-width="2.6" marker-end="url(#em-ah-info)"></line>
        <text class="ts lk-halo" id="em-flbl" x="210" y="182">F=4N</text>
        <text class="ts lk-halo" id="em-falbl" x="98" y="230">F<tspan dy="0.25em" font-size="0.72em">安</tspan><tspan dy="-0.25em">(阻)</tspan></text>
        <text class="ts lk-halo" x="163" y="68" text-anchor="middle">B(×) 感应电流逆时针</text>
      </g>
      <g data-s="2" data-ref="vtcurve">
        <line x1="324" y1="310" x2="604" y2="310" stroke="var(--text)" stroke-width="2" marker-end="url(#em-ah-txt)"></line>
        <line x1="324" y1="310" x2="324" y2="74" stroke="var(--text)" stroke-width="2" marker-end="url(#em-ah-txt)"></line>
        <line id="em-vasy" x1="324" y1="112" x2="594" y2="112" stroke="var(--border-bright,#8a8175)" stroke-dasharray="5 4"></line>
        <path id="em-vt1" class="ve-e" d="M324 310" stroke-width="3"></path>
        <path id="em-vt2" fill="none" stroke="var(--info)" stroke-width="2.6" d=""></path>
        <text class="ts" x="612" y="314">t</text>
        <text class="ts" x="304" y="80">v</text>
      </g>
      <g data-s="3">
        <text class="th" id="em-svg-note" x="464" y="54" text-anchor="middle">终速 v<tspan dy="0.25em" font-size="0.72em">m</tspan><tspan dy="-0.25em"> = FR / (B</tspan><tspan dy="-0.35em" font-size="0.72em">2</tspan><tspan dy="0.35em">L</tspan><tspan dy="-0.35em" font-size="0.72em">2</tspan><tspan dy="0.35em">)</tspan></text>
        <text class="ts" x="464" y="362" text-anchor="middle">电荷量 q = NΔΦ / R<tspan dy="0.25em" font-size="0.72em">总</tspan><tspan dy="-0.25em"> (用平均值)</tspan></text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span><span class="ve-ref" data-ref="vtcurve">单双杆动力学-电路-能量联动</span>：安培力冲量 <i>BILt</i> = <i>BLq</i>，总焦耳热由能量守恒求。</figcaption>
  <ol class="ve-cap">
    <li>恒力拉单杆达终速时 <i>F</i> = <i>B</i><sup>2</sup><i>L</i><sup>2</sup><i>v<sub>m</sub></i>/<i>R</i>，加速度减至 0。</li>
    <li>含容光滑导轨充电电流 <i>i</i> = <i>CBL a</i>，棒做匀加速 <i>a</i> = <i>F</i>/(<i>m</i>+<i>CB</i><sup>2</sup><i>L</i><sup>2</sup>)。</li>
    <li>等宽光滑双杆合外力为零，动量守恒达共速后感应电流归零。</li>
  </ol>
</figure>
<div class="readout">
  <span class="pill" id="em-o1">终速 v_m = 8.00 m/s | a_0 = 4.00 m/s²</span>
  <span class="pill" id="em-o2">电荷量 q = ΔΦ/R | 焦耳热 Q = -W_安</span>
</div>"""
    js = (
        "(function(){var sm=document.getElementById('em-mode'),sb=document.getElementById('em-b'),"
        "sr=document.getElementById('em-r'),sf=document.getElementById('em-f'),"
        "bv=document.getElementById('em-bv'),rv=document.getElementById('em-rv'),fv=document.getElementById('em-fv'),"
        "r2=document.getElementById('em-rod2'),fvL=document.getElementById('em-fvec'),fvT=document.getElementById('em-flbl'),va=document.getElementById('em-vasy'),"
        "p1=document.getElementById('em-vt1'),p2=document.getElementById('em-vt2'),"
        "kb=document.getElementById('em-k-b'),kv=document.getElementById('em-k-v'),kq=document.getElementById('em-k-q'),"
        "sn=document.getElementById('em-svg-note'),o1=document.getElementById('em-o1'),o2=document.getElementById('em-o2'),"
        "btn=document.getElementById('em-reset'),md="
        + _js_str(mode)
        + ";"
        "function sync(){if(!sm)return;sm.querySelectorAll('button').forEach(function(b){b.setAttribute('aria-pressed',b.getAttribute('data-val')===md?'true':'false');});}"
        "function upd(){var B=sb?(+sb.value)/10:1.0,R=sr?+sr.value:2.0,F=sf?+sf.value:4.0;"
        "if(bv)bv.textContent=B.toFixed(1)+' T';if(rv)rv.textContent=R+' Ω';if(fv)fv.textContent=F+' N';"
        "if(kb)kb.textContent=B.toFixed(1)+' T';"
        "if(r2)r2.style.display=md==='double'?'inline':'none';"
        "var showF=(md==='pull'||md==='cap'),fx=162+22+F*4.5;"
        "if(fvL){fvL.style.display=showF?'inline':'none';fvL.setAttribute('x2',fx.toFixed(1));}"
        "if(fvT){fvT.style.display=showF?'inline':'none';fvT.setAttribute('x',(fx+6).toFixed(1));fvT.textContent='F='+F+'N';}"
        "var pts1=[],pts2=[],k=B*B/R,vm=F/k,ac=F/(1+B*B),pullH=Math.min(205,Math.max(28,vm*12));"
        "for(var i=0;i<=60;i++){var t=i/12,px=324+i*4.4,y1=310,y2=310;"
        "if(md==='pull'){var v=1-Math.exp(-k*t);y1=310-v*pullH;}"
        "else if(md==='coast'){var vc=Math.exp(-k*t);y1=310-vc*198;}"
        "else if(md==='cap'){var vl=Math.min(1,ac*t/18);y1=310-vl*198;}"
        "else{var u1=0.5+0.5*Math.exp(-2*k*t),u2=0.5-0.5*Math.exp(-2*k*t);y1=310-u1*198;y2=310-u2*198;}"
        "pts1.push((i===0?'M':'L')+px.toFixed(1)+' '+y1.toFixed(1));"
        "if(md==='double')pts2.push((i===0?'M':'L')+px.toFixed(1)+' '+y2.toFixed(1));}"
        "if(p1)p1.setAttribute('d',pts1.join(' '));"
        "if(p2){p2.setAttribute('d',pts2.join(' '));p2.style.display=md==='double'?'inline':'none';}"
        "var asyY=md==='pull'?(310-pullH):(md==='double'?211:112);"
        "if(va){va.setAttribute('y1',asyY.toFixed(1));va.setAttribute('y2',asyY.toFixed(1));}"
        "if(md==='pull'){if(sn)sn.textContent='终速 v_m = FR/(B²L²)';if(kv)kv.textContent=vm.toFixed(2)+' m/s';if(kq)kq.textContent='q = ΔΦ / R';if(o1)o1.textContent='终速 v_m='+vm.toFixed(2)+' m/s | a₀='+F.toFixed(1)+' m/s²';if(o2)o2.textContent='焦耳热 Q = F·x - 0.5·m·v_m²';}"
        "else if(md==='coast'){var qCoast=10/Math.max(0.1,B);if(sn)sn.textContent='减速终距 x_max = mv₀R/(B²L²)';if(kv)kv.textContent='x ∝ R/B²';if(kq)kq.textContent=qCoast.toFixed(2)+' C';if(o1)o1.textContent='动量定理: BLq = m·v₀ (q='+qCoast.toFixed(2)+'C, 与R无关)';if(o2)o2.textContent='全焦耳热 Q = 0.5·m·v₀²';}"
        "else if(md==='cap'){var ac=F/(1+B*B);if(sn)sn.textContent='含容匀加速 a = F/(m+CB²L²)';if(kv)kv.textContent=ac.toFixed(2)+' m/s²';if(kq)kq.textContent='q = CBLv';if(o1)o1.textContent='匀加速 a='+ac.toFixed(2)+' m/s² (C=1F)';if(o2)o2.textContent='电容电荷 q=CBLv | 回路无稳定焦耳热';}"
        "else{if(sn)sn.textContent='等宽双杆动量守恒至共速';if(kv)kv.textContent='v_共 = v₀ / 2';if(kq)kq.textContent='q = ΔΦ_net/R';if(o1)o1.textContent='共速 v_共 = v₀ / 2 (等质量)';if(o2)o2.textContent='串联双杆焦耳热分配 Qₐ:Q_b = Rₐ:R_b';}}"
        "[sb,sr,sf].forEach(function(el){if(el)el.addEventListener('input',upd);});"
        "if(sm)sm.addEventListener('click',function(e){var b=e.target.closest('button');if(!b)return;md=b.getAttribute('data-val')||'pull';sync();upd();});"
        "if(btn)btn.addEventListener('click',function(){md="
        + _js_str(mode)
        + ";if(sb)sb.value='"
        + str(int(round(b_val * 10)))
        + "';if(sr)sr.value='"
        + str(int(round(r_val)))
        + "';if(sf)sf.value='"
        + str(int(round(f_val)))
        + "';sync();upd();});sync();upd();})();"
    )
    return _doc(
        register="instrument",
        title="电磁感应单双杆动力学与能量电荷仪",
        subtitle="四模式切换恒力单杆、减速单杆、含容导轨与双杆耦合，打通 v-t 与热量电荷",
        body_html=body,
        script_js=js,
    )


def _build_phys_wave_optics_shift(params: dict[str, Any]) -> str:
    tab = _safe_str(params.get("tab"), "wave")
    if tab not in ("wave", "optics", "thermo"):
        tab = "wave"
    wdir = _safe_str(params.get("dir"), "right")
    if wdir not in ("right", "left"):
        wdir = "right"
    dt = _safe_float(params.get("dt", 0.25), 0.25, lo=0.0, hi=1.5)
    inc_deg = _safe_int(params.get("inc_deg", 40), 40, lo=15, hi=75)
    n_idx = _safe_float(params.get("n_idx", 1.5), 1.5, lo=1.2, hi=2.0)
    seg_tab = _seg_group("wo-tab", "切换波动光学热学面板", [("wave", "振动-波多解"), ("optics", "全反射干涉"), ("thermo", "p-V 等温线")], tab)
    body = f"""<section class="ctrl-bar">
  <label>专题标签: {seg_tab}</label>
  <button type="button" id="wo-dir" class="tab-btn{' is-on' if wdir == 'left' else ''}" aria-pressed="{'true' if wdir == 'left' else 'false'}" aria-label="切换波传播方向">波向: {'向左' if wdir == 'left' else '向右'}</button>
  <label for="wo-dt">时间 &Delta;<i>t</i>: <strong id="wo-dtv">{dt:.2f} s</strong>
    <input class="lk-slider" id="wo-dt" type="range" min="0" max="150" value="{int(round(dt * 100))}" aria-label="调整时间差 Δt">
  </label>
  <label for="wo-inc">入射角 <i>i</i>: <strong id="wo-iv">{inc_deg}°</strong>
    <input class="lk-slider" id="wo-inc" type="range" min="15" max="75" value="{inc_deg}" aria-label="调整入射角 i">
  </label>
  <label for="wo-n">折射率 <i>n</i>: <strong id="wo-nv">{n_idx:.2f}</strong>
    <input class="lk-slider" id="wo-n" type="range" min="120" max="200" value="{int(round(n_idx * 100))}" aria-label="调整折射率 n">
  </label>
  <button type="button" id="wo-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <div class="lk-kpi"><span>传播方向</span><strong id="wo-k-d">{'向左' if wdir == 'left' else '向右'}</strong></div>
  <div class="lk-kpi"><span>临界角 C</span><strong id="wo-k-c">{math.degrees(math.asin(1.0 / n_idx)):.1f}°</strong></div>
  <div class="lk-kpi"><span>波动 / 光学结论</span><strong id="wo-k-s">多解 Δx=nλ+x0</strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="机械波双向平移全反射临界与p-V功">
      <title>机械波双向多解、全反射光学与气体 p-V 图</title>
      <desc>覆盖波形微平移同侧法与多解波速、全反射临界角及热学 p-V 图像面积</desc>
      {_defs_4layer("wo")}
      <rect x="0" y="0" width="640" height="400" fill="url(#wo-dots)"></rect>
      <g id="wo-g-wave">
        <line x1="48" y1="200" x2="592" y2="200" stroke="var(--text)" stroke-width="1.8" marker-end="url(#wo-ah-txt)"></line>
        <path id="wo-w0" fill="none" stroke="var(--text)" stroke-width="2.6" d="M64 200"></path>
        <path id="wo-w1" class="ve-e" stroke-dasharray="6 4" stroke-width="2.6" d="M64 200"></path>
        <circle cx="224" cy="200" r="6.5" fill="var(--accent)" filter="url(#wo-glow)"></circle>
        <text class="ve-el" id="wo-pdir" x="236" y="76">P 向上振动 (同侧法)</text>
        <text class="th" x="320" y="362" text-anchor="middle">通解: Δx = nλ + x<tspan dy="0.25em" font-size="0.72em">0</tspan><tspan dy="-0.25em"> (n=0,1,2...)</tspan></text>
      </g>
      <g id="wo-g-opt" style="display:none">
        <rect x="56" y="200" width="528" height="142" rx="8" fill="url(#wo-g-acc)"></rect>
        <line x1="56" y1="200" x2="584" y2="200" stroke="var(--text)" stroke-width="2.4"></line>
        <line x1="320" y1="48" x2="320" y2="348" stroke="var(--border-bright,#8a8175)" stroke-dasharray="5 4"></line>
        <line id="wo-ri" x1="204" y1="316" x2="320" y2="200" stroke="var(--text)" stroke-width="2.8" marker-end="url(#wo-ah-txt)"></line>
        <line id="wo-rr" x1="320" y1="200" x2="472" y2="88" stroke="var(--accent)" stroke-width="3" marker-end="url(#wo-ah-acc)"></line>
        <text class="ve-el" id="wo-opt-lbl" x="348" y="74">光密 → 光疏 (折射)</text>
        <text class="th" x="320" y="372" text-anchor="middle">全反射两条件: 光密→光疏 且 i≥C</text>
      </g>
      <g id="wo-g-thm" style="display:none">
        <line x1="88" y1="318" x2="560" y2="318" stroke="var(--text)" stroke-width="2" marker-end="url(#wo-ah-txt)"></line>
        <line x1="88" y1="318" x2="88" y2="54" stroke="var(--text)" stroke-width="2" marker-end="url(#wo-ah-txt)"></line>
        <path id="wo-thm-c1" fill="none" stroke="var(--info)" stroke-dasharray="5 4" stroke-width="2.2" d="M126 116"></path>
        <path id="wo-thm-c2" class="ve-e" d="M160 72" stroke-width="3"></path>
        <polygon id="wo-thm-poly" points="204,318 204,162 362,216 362,318" fill="url(#wo-g-acc)" stroke="var(--accent)" stroke-width="1.8"></polygon>
        <text class="ve-el" id="wo-thm-lbl" x="378" y="114">T<tspan dy="0.25em" font-size="0.72em">2</tspan><tspan dy="-0.25em"> &gt; T</tspan><tspan dy="0.25em" font-size="0.72em">1</tspan><tspan dy="-0.25em"> (离原点越远 T 越高)</tspan></text>
        <text class="th" x="320" y="366" text-anchor="middle">压缩W正 · 膨胀W负 · T=t+273.15K</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>波的传播具有双向与空间周期多解；全反射必由光密射向光疏且 <i>i</i> &ge; arcsin(1/<i>n</i>)；气体方程必用开尔文温度 <i>T</i>。</figcaption>
  <ol class="ve-cap">
    <li>机械波双向通解：右传 &Delta;<i>x</i> = <i>n</i>&lambda; + <i>x</i><sub>右</sub>，左传 &Delta;<i>x</i> = <i>n</i>&lambda; + <i>x</i><sub>左</sub>（<i>n</i>=0,1,2...）。</li>
    <li>双缝干涉第 1 到第 <i>n</i> 条亮纹共 <i>n</i>&minus;1 个间距，&Delta;<i>x</i> = (<i>x<sub>n</sub></i>&minus;<i>x</i><sub>1</sub>)/(<i>n</i>&minus;1) = <i>l</i>&lambda;/<i>d</i>。</li>
    <li>热一律 &Delta;<i>U</i>=<i>W</i>+<i>Q</i> 中压缩做功 <i>W</i>&gt;0，理想气体温标必换算 <i>T</i>=<i>t</i>+273.15 K。</li>
  </ol>
</figure>
<div class="readout">
  <span class="pill" id="wo-o1">波速通解 (λ=4m): v = 4.0, 20.0, 36.0 m/s</span>
  <span class="pill" id="wo-o2">临界角 C = 41.8° (sin C = 1/n)</span>
</div>"""
    js = (
        "(function(){var st=document.getElementById('wo-tab'),db=document.getElementById('wo-dir'),"
        "sdt=document.getElementById('wo-dt'),si=document.getElementById('wo-inc'),sn=document.getElementById('wo-n'),"
        "dtv=document.getElementById('wo-dtv'),iv=document.getElementById('wo-iv'),nv=document.getElementById('wo-nv'),"
        "kd=document.getElementById('wo-k-d'),kc=document.getElementById('wo-k-c'),ks=document.getElementById('wo-k-s'),"
        "gw=document.getElementById('wo-g-wave'),go=document.getElementById('wo-g-opt'),gt=document.getElementById('wo-g-thm'),"
        "w0=document.getElementById('wo-w0'),w1=document.getElementById('wo-w1'),pd=document.getElementById('wo-pdir'),"
        "ri=document.getElementById('wo-ri'),rr=document.getElementById('wo-rr'),ol=document.getElementById('wo-opt-lbl'),"
        "tc1=document.getElementById('wo-thm-c1'),tc2=document.getElementById('wo-thm-c2'),tp=document.getElementById('wo-thm-poly'),tlb=document.getElementById('wo-thm-lbl'),"
        "o1=document.getElementById('wo-o1'),o2=document.getElementById('wo-o2'),btn=document.getElementById('wo-reset'),"
        "tb="
        + _js_str(tab)
        + ",dir="
        + _js_str(wdir)
        + ";"
        "function sync(){if(!st)return;st.querySelectorAll('button').forEach(function(b){b.setAttribute('aria-pressed',b.getAttribute('data-val')===tb?'true':'false');});}"
        "function upd(){var dt=sdt?(+sdt.value)/100:0.25,inc=si?+si.value:40,n=sn?(+sn.value)/100:1.5;"
        "if(dtv)dtv.textContent=dt.toFixed(2)+' s';if(iv)iv.textContent=inc+'°';if(nv)nv.textContent=n.toFixed(2);"
        "if(db){db.textContent='波向: '+(dir==='left'?'向左':'向右');db.setAttribute('aria-pressed',dir==='left'?'true':'false');if(dir==='left')db.classList.add('is-on');else db.classList.remove('is-on');}"
        "if(kd)kd.textContent=dir==='left'?'向左':'向右';"
        "if(gw)gw.style.display=tb==='wave'?'inline':'none';"
        "if(go)go.style.display=tb==='optics'?'inline':'none';"
        "if(gt)gt.style.display=tb==='thermo'?'inline':'none';"
        "var lam=4,vBase=4.0,sgn=(dir==='right'?1:-1),dxVis=vBase*dt,shift=sgn*(2*Math.PI/lam)*dxVis;"
        "var p0=[],p1=[];for(var i=0;i<=80;i++){var x=64+i*6.4,kx=(x-224)/40;"
        "p0.push((i===0?'M':'L')+x.toFixed(1)+' '+(200-82*Math.sin(kx)).toFixed(1));"
        "p1.push((i===0?'M':'L')+x.toFixed(1)+' '+(200-82*Math.sin(kx-shift)).toFixed(1));}"
        "if(w0)w0.setAttribute('d',p0.join(' '));if(w1)w1.setAttribute('d',p1.join(' '));"
        "if(pd)pd.textContent=dir==='right'?'P 向下振动 (同侧法)':'P 向上振动 (同侧法)';"
        "var irad=inc*Math.PI/180,sinr=n*Math.sin(irad),cDeg=Math.asin(1/n)*180/Math.PI;"
        "if(kc)kc.textContent=cDeg.toFixed(1)+'°';"
        "if(ri){ri.setAttribute('x1',(320-140*Math.sin(irad)).toFixed(1));ri.setAttribute('y1',(200+140*Math.cos(irad)).toFixed(1));}"
        "if(rr){if(sinr>=1.0){rr.setAttribute('x2',(320+140*Math.sin(irad)).toFixed(1));rr.setAttribute('y2',(200+140*Math.cos(irad)).toFixed(1));"
        "if(ol)ol.textContent='发生全反射! (i >= C)';}else{var rrad=Math.asin(sinr);"
        "rr.setAttribute('x2',(320+140*Math.sin(rrad)).toFixed(1));rr.setAttribute('y2',(200-140*Math.cos(rrad)).toFixed(1));"
        "if(ol)ol.textContent='折射角 r = '+(rrad*180/Math.PI).toFixed(1)+'°';}}"
        "var T1=300,T2=300+Math.round((n-1.2)*360),C1=3.0,C2=C1*(T2/T1),V1=1.4,V2=1.6+(inc-15)/60*2.6;"
        "function pxV(V){return 88+(V-0.8)/4.4*460;}function pyP(P){return 318-Math.min(5.8,P)/6.0*250;}"
        "var c1d=[],c2d=[];for(var j=0;j<=44;j++){var vj=0.95+4.1*j/44;"
        "c1d.push((j===0?'M':'L')+pxV(vj).toFixed(1)+' '+pyP(C1/vj).toFixed(1));"
        "c2d.push((j===0?'M':'L')+pxV(vj).toFixed(1)+' '+pyP(C2/vj).toFixed(1));}"
        "if(tc1)tc1.setAttribute('d',c1d.join(' '));if(tc2)tc2.setAttribute('d',c2d.join(' '));"
        "var polyPts=[pxV(V1).toFixed(1)+',318'];"
        "for(var q=0;q<=20;q++){var vq=V1+(V2-V1)*q/20;polyPts.push(pxV(vq).toFixed(1)+','+pyP(C2/vq).toFixed(1));}"
        "polyPts.push(pxV(V2).toFixed(1)+',318');if(tp)tp.setAttribute('points',polyPts.join(' '));"
        "var wJ=C2*Math.log(V2/V1);"
        "if(tlb)tlb.textContent='T₂='+T2+'K > T₁='+T1+'K | |W|='+wJ.toFixed(2);"
        "var dtSafe=Math.max(0.05,dt),baseDx=dxVis%lam;if(baseDx<0.05)baseDx=lam;"
        "var v0=(baseDx)/dtSafe,v1=(baseDx+lam)/dtSafe,v2=(baseDx+2*lam)/dtSafe;"
        "if(tb==='wave'){if(ks)ks.textContent='Δx='+baseDx.toFixed(1)+'m | v='+v0.toFixed(1)+','+v1.toFixed(1)+' m/s';if(o1)o1.textContent=(dir==='right'?'右传':'左传')+'多解: v='+v0.toFixed(1)+', '+v1.toFixed(1)+', '+v2.toFixed(1)+' m/s';if(o2)o2.textContent='λ=4m · Δx₀='+baseDx.toFixed(2)+'m · Δt='+dtSafe.toFixed(2)+'s';}"
        "else if(tb==='optics'){if(ks)ks.textContent=sinr>=1?'发生全反射!':'发生折射';if(o1)o1.textContent='临界角 C = '+cDeg.toFixed(1)+'° | '+(sinr>=1?'全反射!':'折射 r='+(Math.asin(sinr)*180/Math.PI).toFixed(1)+'°');if(o2)o2.textContent='双缝 Δx=(x_n-x_1)/(n-1)';}"
        "else{if(ks)ks.textContent='T₂='+T2+'K · V₂='+V2.toFixed(2)+'L';if(o1)o1.textContent='等温 pV=nRT (T='+T2+'K, 膨胀 W=-'+wJ.toFixed(2)+')';if(o2)o2.textContent='p₁='+ (C2/V1).toFixed(2)+' → p₂='+(C2/V2).toFixed(2)+' (贴合曲线)';}}"
        "if(st)st.addEventListener('click',function(e){var b=e.target.closest('button');if(!b)return;tb=b.getAttribute('data-val')||'wave';sync();upd();});"
        "[sdt,si,sn].forEach(function(el){if(el)el.addEventListener('input',upd);});"
        "if(db)db.addEventListener('click',function(){dir=(dir==='right'?'left':'right');upd();});"
        "if(btn)btn.addEventListener('click',function(){dir="
        + _js_str(wdir)
        + ";tb="
        + _js_str(tab)
        + ";if(sdt)sdt.value='"
        + str(int(round(dt * 100)))
        + "';if(si)si.value='"
        + str(inc_deg)
        + "';if(sn)sn.value='"
        + str(int(round(n_idx * 100)))
        + "';sync();upd();});sync();upd();})();"
    )
    return _doc(
        register="paper",
        title="机械波双向多解、全反射与热学 p-V 仪",
        subtitle="三标签联动波动双向通解、光密到光疏全反射临界与气体 p-V 图像",
        body_html=body,
        script_js=js,
    )


def _build_phys_electrostatic_cap(params: dict[str, Any]) -> str:
    mode = _safe_str(params.get("mode"), "cap")
    if mode not in ("cap", "field"):
        mode = "cap"
    conn = _safe_str(params.get("conn"), "Q_const")
    if conn not in ("Q_const", "U_const"):
        conn = "Q_const"
    d_mm = _safe_int(params.get("d_mm", 4), 4, lo=2, hi=10)
    eps_r = _safe_int(params.get("eps_r", 1), 1, lo=1, hi=5)
    q_sign = -1 if _safe_int(params.get("q_sign", -1), -1, lo=-10, hi=10) < 0 else 1
    seg_mode = _seg_group("ec-mode", "切换电容器与静电场模式", [("cap", "电容器动态"), ("field", "点电荷等势面")], mode)
    body = f"""<section class="ctrl-bar">
  <label>模式: {seg_mode}</label>
  <button type="button" id="ec-conn" class="tab-btn{' is-on' if conn == 'U_const' else ''}" aria-pressed="{'true' if conn == 'U_const' else 'false'}" aria-label="切换接电源或断开电源">{'接通电源 (恒U)' if conn == 'U_const' else '断开开关 (恒Q)'}</button>
  <label for="ec-d">板距 <i>d</i>: <strong id="ec-dv">{d_mm} mm</strong>
    <input class="lk-slider" id="ec-d" type="range" min="2" max="10" value="{d_mm}" aria-label="调整电容器板间距 d">
  </label>
  <label for="ec-eps">介电常数 &epsilon;<sub>r</sub>: <strong id="ec-ev">{eps_r}</strong>
    <input class="lk-slider" id="ec-eps" type="range" min="1" max="5" value="{eps_r}" aria-label="调整介电常数 εr">
  </label>
  <button type="button" id="ec-qsign" class="tab-btn{' is-on' if q_sign < 0 else ''}" aria-pressed="{'true' if q_sign < 0 else 'false'}" aria-label="切换试探电荷正负">试探电荷: {'-q (负)' if q_sign < 0 else '+q (正)'}</button>
  <button type="button" id="ec-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <div class="lk-kpi"><span>约束条件</span><strong id="ec-k-c">{'恒U' if conn == 'U_const' else '恒Q'}</strong></div>
  <div class="lk-kpi"><span>电容 C</span><strong id="ec-k-cap">{4*eps_r/d_mm:.2f}</strong></div>
  <div class="lk-kpi"><span>场强 E</span><strong id="ec-k-e">4.00</strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="平行板电容器动态沙箱与点电荷等势面">
      <title>静电场等势面与平行板电容器恒 Q / 恒 U 沙箱</title>
      <desc>对比断开电源恒 Q 时改变 d 场强 E 不变与接通电源恒 U 规律，以及负电荷在低电势处电势能更高</desc>
      {_defs_4layer("ec")}
      <rect x="0" y="0" width="640" height="400" fill="url(#ec-dots)"></rect>
      <g id="ec-g-cap">
        <line x1="76" y1="72" x2="76" y2="288" stroke="var(--text)" stroke-width="5" stroke-linecap="round"></line>
        <line id="ec-p2" x1="176" y1="72" x2="176" y2="288" stroke="var(--accent)" stroke-width="5" stroke-linecap="round"></line>
        <rect id="ec-diel" x="92" y="88" width="68" height="184" rx="6" fill="url(#ec-g-acc)" stroke="var(--border-bright,#8a8175)" stroke-dasharray="4 3"></rect>
        <text class="ts" x="60" y="318">+极板</text>
        <text class="ts" id="ec-p2l" x="158" y="318">-极板</text>
        <text class="ts" x="308" y="102">C</text><rect id="ec-bc" x="338" y="84" width="144" height="22" rx="6" fill="var(--info)"></rect>
        <text class="ts" x="308" y="154">Q</text><rect id="ec-bq" x="338" y="136" width="144" height="22" rx="6" fill="var(--accent)"></rect>
        <text class="ts" x="308" y="206">U</text><rect id="ec-bu" x="338" y="188" width="144" height="22" rx="6" fill="var(--text-2,#4c463f)"></rect>
        <text class="ts" x="308" y="258">E</text><rect id="ec-be" x="338" y="240" width="144" height="22" rx="6" fill="var(--ok)"></rect>
        <text class="th" id="ec-cap-note" x="320" y="360" text-anchor="middle">恒Q改d: E=4πkQ/(ε<tspan dy="0.25em" font-size="0.72em">r</tspan><tspan dy="-0.25em">S) 不变</tspan></text>
      </g>
      <g id="ec-g-fld" style="display:none">
        <circle cx="176" cy="194" r="20" fill="var(--accent)" filter="url(#ec-glow)"></circle>
        <text class="th" x="176" y="200" text-anchor="middle">+Q</text>
        <circle cx="176" cy="194" r="76" fill="none" stroke="var(--border-bright,#8a8175)" stroke-dasharray="5 4"></circle>
        <circle cx="176" cy="194" r="142" fill="none" stroke="var(--border-bright,#8a8175)" stroke-dasharray="5 4"></circle>
        <line x1="196" y1="194" x2="540" y2="194" stroke="var(--text)" stroke-width="2" marker-end="url(#ec-ah-txt)"></line>
        <circle id="ec-tq" cx="352" cy="194" r="10" fill="var(--info)" filter="url(#ec-glow)"></circle>
        <text class="ve-el" id="ec-tql" x="334" y="164" text-anchor="start">-q (越低电势 Ep 越高)</text>
        <text class="th" x="320" y="360" text-anchor="middle">沿电场线电势降: 负电荷 Ep 升高</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>断开开关时 <i>Q</i> 恒定，由 <i>E</i> = 4&pi;<i>kQ</i>/(<i>&epsilon;<sub>r</sub>S</i>) 知仅改板距 <i>d</i> 场强 <i>E</i> 不变；负电荷电势能 <i>E<sub>p</sub></i> = <i>q&phi;</i> 与电势变化反向。</figcaption>
  <ol class="ve-cap">
    <li>电容决定式 <i>C</i> = &epsilon;<sub><i>r</i></sub><i>S</i>/(4&pi;<i>kd</i>)，定义式 <i>C</i> = <i>Q</i>/<i>U</i>。</li>
    <li>恒 <i>U</i> 改 <i>d</i> 时 <i>E</i> = <i>U</i>/<i>d</i> 随 <i>d</i> 增大而减小；恒 <i>Q</i> 改 <i>d</i> 时 <i>E</i> 与 <i>d</i> 无关。</li>
    <li>电场线必垂直等势面指向低电势；正电荷顺电场线电势能降，负电荷顺电场线电势能升。</li>
  </ol>
</figure>
<div class="readout">
  <span class="pill" id="ec-o1">恒Q: C=1.00 | Q=4.00 | U=4.00 | E=1.00</span>
  <span class="pill" id="ec-o2">试探电荷 -q: 沿电场线移向低电势时 Ep 增大 (电场力做负功)</span>
</div>"""
    js = (
        "(function(){var sm=document.getElementById('ec-mode'),cb=document.getElementById('ec-conn'),"
        "sd=document.getElementById('ec-d'),se=document.getElementById('ec-eps'),qb=document.getElementById('ec-qsign'),"
        "dv=document.getElementById('ec-dv'),ev=document.getElementById('ec-ev'),"
        "kc=document.getElementById('ec-k-c'),kcp=document.getElementById('ec-k-cap'),ke=document.getElementById('ec-k-e'),"
        "gc=document.getElementById('ec-g-cap'),gf=document.getElementById('ec-g-fld'),"
        "p2=document.getElementById('ec-p2'),p2l=document.getElementById('ec-p2l'),dl=document.getElementById('ec-diel'),"
        "bc=document.getElementById('ec-bc'),bq=document.getElementById('ec-bq'),bu=document.getElementById('ec-bu'),be=document.getElementById('ec-be'),"
        "cn=document.getElementById('ec-cap-note'),tql=document.getElementById('ec-tql'),"
        "o1=document.getElementById('ec-o1'),o2=document.getElementById('ec-o2'),btn=document.getElementById('ec-reset'),"
        "md="
        + _js_str(mode)
        + ",isU="
        + ("true" if conn == "U_const" else "false")
        + ",qNeg="
        + ("true" if q_sign < 0 else "false")
        + ";"
        "function sync(){if(!sm)return;sm.querySelectorAll('button').forEach(function(b){b.setAttribute('aria-pressed',b.getAttribute('data-val')===md?'true':'false');});}"
        "function upd(){var d=sd?+sd.value:4,ep=se?+se.value:1;"
        "if(dv)dv.textContent=d+' mm';if(ev)ev.textContent=String(ep);"
        "if(cb){cb.textContent=isU?'接通电源 (恒U)':'断开开关 (恒Q)';cb.setAttribute('aria-pressed',isU?'true':'false');if(isU)cb.classList.add('is-on');else cb.classList.remove('is-on');}"
        "if(qb){qb.textContent='试探电荷: '+(qNeg?'-q (负)':'+q (正)');qb.setAttribute('aria-pressed',qNeg?'true':'false');if(qNeg)qb.classList.add('is-on');else qb.classList.remove('is-on');}"
        "if(gc)gc.style.display=md==='cap'?'inline':'none';if(gf)gf.style.display=md==='field'?'inline':'none';"
        "var px=76+d*18;if(p2){p2.setAttribute('x1',String(px));p2.setAttribute('x2',String(px));}"
        "if(p2l)p2l.setAttribute('x',String(px-18));"
        "if(dl){dl.setAttribute('width',String(Math.max(16,px-100)));dl.style.opacity=(0.15+0.15*ep).toFixed(2);}"
        "var C=4*ep/d,Q=isU?(4*C):4,U=isU?4:(Q/C),E=U/d*4;"
        "if(kc)kc.textContent=isU?'恒U (接电源)':'恒Q (断开)';if(kcp)kcp.textContent=C.toFixed(2);if(ke)ke.textContent=E.toFixed(2);"
        "if(bc)bc.setAttribute('width',Math.min(240,C*48).toFixed(1));"
        "if(bq)bq.setAttribute('width',Math.min(240,Q*22).toFixed(1));"
        "if(bu)bu.setAttribute('width',Math.min(240,U*22).toFixed(1));"
        "if(be)be.setAttribute('width',Math.min(240,E*54).toFixed(1));"
        "if(cn)cn.textContent=isU?'恒U改d: E=U/d 反比变化':'恒Q改d: E=4πkQ/(εrS) 不随d变';"
        "if(tql)tql.textContent=qNeg?'-q (低电势 Ep 更高)':'+q (低电势 Ep 更低)';"
        "if(o1)o1.textContent=(isU?'恒U':'恒Q')+': C='+C.toFixed(2)+' | Q='+Q.toFixed(2)+' | U='+U.toFixed(2)+' | E='+E.toFixed(2);"
        "if(o2)o2.textContent=qNeg?'试探电荷 -q: 沿电场线移向低电势 Ep 增大 (W<0)':'试探电荷 +q: 沿电场线移向低电势 Ep 减小 (W>0)';}"
        "if(sm)sm.addEventListener('click',function(e){var b=e.target.closest('button');if(!b)return;md=b.getAttribute('data-val')||'cap';sync();upd();});"
        "[sd,se].forEach(function(el){if(el)el.addEventListener('input',upd);});"
        "if(cb)cb.addEventListener('click',function(){isU=!isU;upd();});"
        "if(qb)qb.addEventListener('click',function(){qNeg=!qNeg;upd();});"
        "if(btn)btn.addEventListener('click',function(){isU="
        + ("true" if conn == "U_const" else "false")
        + ";qNeg="
        + ("true" if q_sign < 0 else "false")
        + ";md="
        + _js_str(mode)
        + ";if(sd)sd.value='"
        + str(d_mm)
        + "';if(se)se.value='"
        + str(eps_r)
        + "';sync();upd();});sync();upd();})();"
    )
    return _doc(
        register="blueprint",
        title="静电场等势面与平行板电容器动态沙箱",
        subtitle="切换恒 Q / 恒 U 实时联动 C, Q, U, E 四量柱图及正负试探电荷电势能变化",
        body_html=body,
        script_js=js,
    )
