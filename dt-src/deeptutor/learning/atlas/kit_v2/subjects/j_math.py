"""Junior High Math Kit v2 interactive template builders (7 templates)."""

from __future__ import annotations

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

def _build_math_geom_svg(params: dict[str, Any]) -> str:
    mode = _safe_str(params.get("mode"), "projection")
    if mode not in ("pythagoras", "similarity", "projection", "trig"):
        mode = "projection"
    angle_deg = _safe_int(params.get("angle", 45), 45, lo=25, hi=65)
    scale_k = _safe_int(round(_safe_float(params.get("k", 1.5), 1.5, lo=0.5, hi=2.0) * 10), 15, lo=5, hi=20)
    seg_mode = _seg_group(
        "geom-mode",
        "切换直角与相似几何模式",
        [("pythagoras", "勾股弦图"), ("similarity", "相似放缩"), ("projection", "斜边射影"), ("trig", "锐角三角比")],
        mode,
    )
    body = f"""<section class="ctrl-bar">
  {seg_mode}
  <label for="geom-ang">锐角 &theta;: <strong id="geom-ang-v">{angle_deg}°</strong>
    <input id="geom-ang" class="lk-slider" type="range" min="25" max="65" value="{angle_deg}" aria-label="调整锐角大小">
  </label>
  <label for="geom-k">放缩 <i class="lk-var">k</i>: <strong id="geom-k-v">{scale_k / 10:.1f}</strong>
    <input id="geom-k" class="lk-slider" type="range" min="5" max="20" value="{scale_k}" aria-label="调整相似比">
  </label>
  <button type="button" id="geom-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar">
  <span class="lk-kpi" id="geom-rel">关系: h²=p·q | a²+b²=c²</span>
  <span class="lk-kpi" id="geom-trig">sin&theta;=0.71 | 面积比={(scale_k / 10) ** 2:.2f}</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="直角三角形勾股相似与三角比">
      <title>勾股、相似放缩、射影与锐角三角比几何引擎</title>
      <desc>展示直角三角形边长平方、相似面积比、斜边高线射影与三角比关系</desc>
      {_defs_4layer("mgs")}
      <defs><clipPath id="mgs-plot-clip"><rect x="16" y="16" width="608" height="332" rx="8"/></clipPath></defs>
      <rect width="640" height="400" rx="10" fill="var(--surface)" stroke="var(--border)"/>
      <rect width="640" height="400" rx="10" fill="url(#mgs-dots)"/>
      <g clip-path="url(#mgs-plot-clip)">
        <g id="geom-pyth-grp" style="display:none">
          <polygon id="geom-sq-a" points="256,206 320,142 320,206" fill="url(#mgs-g-info)" stroke="var(--info)" stroke-width="1.8"/>
          <polygon id="geom-sq-b" points="320,142 384,206 320,206" fill="url(#mgs-g-ok)" stroke="var(--ok)" stroke-width="1.8"/>
          <polygon id="geom-sq-c" points="256,206 384,206 384,334 256,334" fill="url(#mgs-g-acc)" stroke="var(--accent)" stroke-width="1.8"/>
          <text class="ts lk-halo" id="geom-sq-al" x="255" y="135" text-anchor="middle">b<tspan dy="-0.40em" font-size="0.72em">2</tspan></text>
          <text class="ts lk-halo" id="geom-sq-bl" x="385" y="135" text-anchor="middle">a<tspan dy="-0.40em" font-size="0.72em">2</tspan></text>
          <text class="ts lk-halo" id="geom-sq-cl" x="320" y="274" text-anchor="middle">c<tspan dy="-0.40em" font-size="0.72em">2</tspan><tspan dy="0.29em">=a</tspan><tspan dy="-0.40em" font-size="0.72em">2</tspan><tspan dy="0.29em">+b</tspan><tspan dy="-0.40em" font-size="0.72em">2</tspan></text>
        </g>
        <g data-s="1" class="ve-n" data-ref="tri">
          <polygon id="geom-tri" points="80,295 350,295 215,160" fill="url(#mgs-g-acc)" fill-opacity="0.22" stroke="var(--text)" stroke-width="2.4"/>
          <text class="t lk-var lk-halo" id="geom-lbl-a" x="62" y="314">A</text>
          <text class="t lk-var lk-halo" id="geom-lbl-b" x="356" y="314">B</text>
          <text class="t lk-var lk-halo" id="geom-lbl-c" x="215" y="142" text-anchor="middle">C</text>
        </g>
        <g data-s="2" data-ref="alt">
          <path id="alt-line" fill="none" stroke="var(--accent)" stroke-width="2.2" stroke-dasharray="5 4" d="M215 160 L215 295"/>
          <rect id="geom-rt-mark" x="215" y="281" width="14" height="14" fill="none" stroke="var(--accent)" stroke-width="1.6"/>
          <path id="geom-arc" fill="none" stroke="var(--info)" stroke-width="2.2" d="M120 295 A40 40 0 0 0 108 267"/>
          <line id="geom-proj-ad" x1="80" y1="295" x2="215" y2="295" stroke="var(--info)" stroke-width="4"/>
          <line id="geom-proj-db" x1="215" y1="295" x2="350" y2="295" stroke="var(--ok)" stroke-width="4"/>
          <text class="ts lk-var lk-halo" id="geom-h-lbl" x="226" y="230">h</text>
        </g>
        <g id="geom-sim-grp">
          <polygon id="geom-tri2" points="415,295 575,295 495,215" fill="url(#mgs-g-acc)" stroke="var(--accent)" stroke-width="2.2"/>
          <text class="ve-el lk-halo" id="geom-sim-t" x="495" y="324" text-anchor="middle">相似 k=1.5</text>
        </g>
      </g>
      <g data-s="3" class="ve-vals">
        <text class="th lk-halo" id="geom-step-txt" x="320" y="374">CD<tspan dy="-0.40em" font-size="0.72em">2</tspan><tspan dy="0.29em">=AD·DB 相似比 k 面积比 k</tspan><tspan dy="-0.40em" font-size="0.72em">2</tspan></text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span><span class="ve-ref" data-ref="alt">直角高线与放缩网格</span> 揭示勾股平方和与相似面积平方律。</figcaption>
  <ol class="ve-cap">
    <li>固定直角顶点 <i class="lk-var">C</i> 与斜边 <i class="lk-var">AB</i>，区分对边、邻边与斜边。</li>
    <li>对比面积比 <i class="lk-var">k</i><sup>2</sup> 与长度比 <i class="lk-var">k</i>，避免漏平方误区。</li>
    <li>由角角相似得 <i class="lk-var">CD</i><sup>2</sup> = <i class="lk-var">AD</i> &middot; <i class="lk-var">DB</i> 及锐角三角比。</li>
  </ol>
</figure>"""
    js = (
        "(function(){var m=document.getElementById('geom-mode'),r=document.getElementById('geom-ang'),"
        "kv=document.getElementById('geom-k'),av=document.getElementById('geom-ang-v'),"
        "kvt=document.getElementById('geom-k-v'),rel=document.getElementById('geom-rel'),tr=document.getElementById('geom-trig'),"
        "st=document.getElementById('geom-step-txt'),tri=document.getElementById('geom-tri'),"
        "tri2=document.getElementById('geom-tri2'),alt=document.getElementById('alt-line'),"
        "rt=document.getElementById('geom-rt-mark'),la=document.getElementById('geom-lbl-a'),lb=document.getElementById('geom-lbl-b'),lc=document.getElementById('geom-lbl-c'),"
        "hl=document.getElementById('geom-h-lbl'),arc=document.getElementById('geom-arc'),"
        "ad=document.getElementById('geom-proj-ad'),db=document.getElementById('geom-proj-db'),"
        "sg=document.getElementById('geom-sim-grp'),pg=document.getElementById('geom-pyth-grp'),"
        "sqa=document.getElementById('geom-sq-a'),sqb=document.getElementById('geom-sq-b'),sqc=document.getElementById('geom-sq-c'),"
        "sqal=document.getElementById('geom-sq-al'),sqbl=document.getElementById('geom-sq-bl'),sqcl=document.getElementById('geom-sq-cl'),"
        "smt=document.getElementById('geom-sim-t'),btn=document.getElementById('geom-reset'),mv='" + mode + "';"
        "function upd(){var a=r?+r.value:45,k=kv?(+kv.value)/10:1.5;"
        "if(av)av.textContent=a+'°';if(kvt)kvt.textContent=k.toFixed(1);"
        "var rad=a*Math.PI/180,isPyth=(mv==='pythagoras');"
        "var c=isPyth?128:220,ax=isPyth?256:90,ay=isPyth?206:290,bx=ax+c,by=ay;"
        "var cx=ax+c*Math.cos(rad)*Math.cos(rad),cy=ay-c*Math.sin(rad)*Math.cos(rad);"
        "if(tri)tri.setAttribute('points',ax+','+ay+' '+bx+','+by+' '+cx.toFixed(1)+','+cy.toFixed(1));"
        "if(la){la.setAttribute('x',String(ax-16));la.setAttribute('y',String(ay+(isPyth?16:18)));}"
        "if(lb){lb.setAttribute('x',String(bx+6));lb.setAttribute('y',String(by+(isPyth?16:18)));}"
        "if(alt){alt.setAttribute('d','M'+cx.toFixed(1)+' '+cy.toFixed(1)+' L'+cx.toFixed(1)+' '+ay);alt.style.display=isPyth?'none':'inline';}"
        "if(rt){rt.setAttribute('x',cx.toFixed(1));rt.setAttribute('y',String(ay-14));rt.style.display=isPyth?'none':'inline';}"
        "if(lc&&!isPyth){lc.setAttribute('x',cx.toFixed(1));lc.setAttribute('y',(cy-12).toFixed(1));}"
        "if(hl){hl.setAttribute('x',(cx+10).toFixed(1));hl.setAttribute('y',((cy+ay)/2).toFixed(1));hl.style.display=isPyth?'none':'inline';}"
        "if(arc){var ar=isPyth?26:40,px=ax+ar*Math.cos(rad),py=ay-ar*Math.sin(rad);"
        "arc.setAttribute('d','M'+(ax+ar)+' '+ay+' A'+ar+' '+ar+' 0 0 0 '+px.toFixed(1)+' '+py.toFixed(1));}"
        "if(ad){ad.setAttribute('x1',String(ax));ad.setAttribute('y1',String(ay));ad.setAttribute('x2',cx.toFixed(1));ad.setAttribute('y2',String(ay));ad.style.display=mv==='projection'?'inline':'none';}"
        "if(db){db.setAttribute('x1',cx.toFixed(1));db.setAttribute('y1',String(ay));db.setAttribute('x2',String(bx));db.setAttribute('y2',String(by));db.style.display=mv==='projection'?'inline':'none';}"
        "if(pg)pg.style.display=isPyth?'inline':'none';"
        "if(isPyth){var dxA=cx-ax,dyA=cy-ay,p3x=cx+dyA,p3y=cy-dxA,p4x=ax+dyA,p4y=ay-dxA;"
        "if(sqb)sqb.setAttribute('points',ax+','+ay+' '+cx.toFixed(1)+','+cy.toFixed(1)+' '+p3x.toFixed(1)+','+p3y.toFixed(1)+' '+p4x.toFixed(1)+','+p4y.toFixed(1));"
        "if(sqal){sqal.setAttribute('x',((ax+cx+p3x+p4x)/4-14).toFixed(1));sqal.setAttribute('y',((ay+cy+p3y+p4y)/4-10).toFixed(1));}"
        "var dxB=bx-cx,dyB=by-cy,q3x=bx+dyB,q3y=by-dxB,q4x=cx+dyB,q4y=cy-dxB;"
        "if(sqa)sqa.setAttribute('points',cx.toFixed(1)+','+cy.toFixed(1)+' '+bx+','+by+' '+q3x.toFixed(1)+','+q3y.toFixed(1)+' '+q4x.toFixed(1)+','+q4y.toFixed(1));"
        "if(lc){var u1x=p3x-cx,u1y=p3y-cy,l1=Math.hypot(u1x,u1y)||1,u2x=q4x-cx,u2y=q4y-cy,l2=Math.hypot(u2x,u2y)||1,mx=u1x/l1+u2x/l2,my=u1y/l1+u2y/l2,ml=Math.hypot(mx,my)||1;lc.setAttribute('x',(cx+mx/ml*32).toFixed(1));lc.setAttribute('y',(cy+my/ml*32+5).toFixed(1));}"
        "if(sqbl){sqbl.setAttribute('x',((cx+bx+q3x+q4x)/4+14).toFixed(1));sqbl.setAttribute('y',((cy+by+q3y+q4y)/4-10).toFixed(1));}"
        "if(sqc)sqc.setAttribute('points',ax+','+ay+' '+bx+','+by+' '+bx+','+(by+c)+' '+ax+','+(ay+c));"
        "if(sqcl){sqcl.setAttribute('x',String((ax+bx)/2));sqcl.setAttribute('y',String(ay+c/2+4));}}"
        "if(sg)sg.style.display=(mv==='similarity'||mv==='trig')?'inline':'none';"
        "if(tri2){var sc=0.45*k,ox=388,oy=290,b2x=ox+c*sc,c2x=ox+(cx-ax)*sc,c2y=oy-(ay-cy)*sc;"
        "tri2.setAttribute('points',ox+','+oy+' '+b2x.toFixed(1)+','+oy+' '+c2x.toFixed(1)+','+c2y.toFixed(1));"
        "if(smt){smt.setAttribute('x',((ox+b2x)/2).toFixed(1));smt.setAttribute('y',String(oy+28));"
        "smt.textContent=mv==='similarity'?'面积比 k²='+(k*k).toFixed(2):'k='+k.toFixed(1)+' 锐角='+a+'°';}}"
        "var s=Math.sin(rad),cs=Math.cos(rad),tn=Math.tan(rad);"
        "if(rel)rel.textContent=mv==='pythagoras'?'勾股定理: a²+b²=c²':(mv==='similarity'?'相似比 k='+k.toFixed(1)+' | 面积比 k²='+(k*k).toFixed(2):(mv==='trig'?'sinθ='+s.toFixed(2)+' | cosθ='+cs.toFixed(2):'射影定理: h²=AD·DB'));"
        "if(tr)tr.textContent='tanθ='+tn.toFixed(2)+' | 面积比='+(k*k).toFixed(2);"
        "if(st){st.textContent=mv==='pythagoras'?'勾股弦图 a²+b²=c²':"
        "(mv==='similarity'?'相似面积比 k²='+(k*k).toFixed(2):(mv==='trig'?'sin=对/斜 cos=邻/斜':'CD²=AD·DB 射影定理'));}}"
        "if(m){var btns=m.querySelectorAll('button');for(var i=0;i<btns.length;i++){(function(bt){bt.addEventListener('click',function(){mv=bt.getAttribute('data-val')||bt.value;for(var j=0;j<btns.length;j++){btns[j].setAttribute('aria-pressed',btns[j]===bt?'true':'false');}upd();});})(btns[i]);}}"
        "[r,kv].forEach(function(el){if(el){el.addEventListener('input',upd);el.addEventListener('change',upd);}});"
        "if(btn)btn.addEventListener('click',function(){mv='" + mode + "';if(r)r.value='" + str(angle_deg) + "';if(kv)kv.value='" + str(scale_k) + "';"
        "if(m){var btns=m.querySelectorAll('button');for(var j=0;j<btns.length;j++)btns[j].setAttribute('aria-pressed',btns[j].getAttribute('data-val')===mv?'true':'false');}upd();});upd();})();"
    )
    return _doc(
        register="blueprint",
        title="直角三角形相似、勾股与三角比引擎",
        subtitle="四模式联动勾股弦图、相似面积比、射影与锐角三角比",
        body_html=body,
        script_js=js,
    )


def _build_math_numline_abs(params: dict[str, Any]) -> str:
    x_val = _safe_float(params.get("x", 1), 1.0, lo=-8.0, hi=8.0)
    a_val = _safe_int(params.get("a", -2), -2, lo=-6, hi=6)
    b_val = _safe_int(params.get("b", 3), 3, lo=-6, hi=6)
    mode = _safe_str(params.get("mode"), "abs")
    if mode not in ("abs", "ineq"):
        mode = "abs"
    lo_ab, hi_ab = min(a_val, b_val), max(a_val, b_val)
    ax = 320 + a_val * 30
    bx = 320 + b_val * 30
    px = 320 + x_val * 30
    d_init = abs(x_val - a_val) + abs(x_val - b_val)
    d_min = hi_ab - lo_ab
    seg_bar = _seg_group(
        "nl-mode",
        "切换绝对值或不等式组模式",
        [("abs", "绝对值距离和"), ("ineq", "不等式组交集")],
        mode,
    )
    ticks = "".join(
        f'<line x1="{320 + t * 30}" y1="123" x2="{320 + t * 30}" y2="133" stroke="var(--border-bright)" stroke-width="1.2"/>'
        + (
            f'<text class="ts" x="{320 + t * 30}" y="158" text-anchor="middle">{t}</text>'
            if t % 2 == 0
            else ""
        )
        for t in range(-8, 9)
    )
    body = f"""<section class="ctrl-bar">
  {seg_bar}
  <label for="nl-x">动点 <i class="lk-var">x</i>: <strong id="nl-xv">{x_val:.1f}</strong>
    <input id="nl-x" class="lk-slider" type="range" min="-8" max="8" step="0.5" value="{x_val:.1f}" aria-label="拖动数轴点">
  </label>
  <button type="button" id="nl-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar">
  <span class="lk-kpi" id="nl-out">|x-a|+|x-b| = {d_init:.1f}</span>
  <span class="lk-kpi" id="nl-kpi-seg">|x-a|={abs(x_val - a_val):.1f} · |x-b|={abs(x_val - b_val):.1f}</span>
  <span class="lk-kpi" id="nl-kpi-min">谷底最小和 = {d_min:.1f}</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="数轴绝对值距离与不等式交集">
      <title>数轴与绝对值几何意义引擎</title>
      <desc>同步展示数轴两点距离与 y=|x-a|+|x-b| V 型折线谷底平台及不等式组交集</desc>
      {_defs_4layer("mna")}
      <rect width="640" height="400" rx="10" fill="var(--surface)" stroke="var(--border)"/>
      <rect width="640" height="400" rx="10" fill="url(#mna-dots)"/>
      <text class="ts" x="30" y="28">数轴几何距离与区间交集</text>
      <rect id="nl-ineq-band" x="{min(ax, bx)}" y="114" width="{max(6, abs(bx - ax))}" height="28" rx="4" fill="url(#mna-g-ok)" stroke="var(--ok)" stroke-width="1.2" opacity="0"/>
      <line x1="60" y1="128" x2="585" y2="128" stroke="var(--text)" stroke-width="2" marker-end="url(#mna-ah-txt)"/>
      {ticks}
      <g data-s="1">
        <circle id="nl-a-dot" cx="{ax}" cy="128" r="5.5" fill="var(--surface)" stroke="var(--info)" stroke-width="2.2"/>
        <text class="t lk-var lk-halo" x="{ax}" y="176" text-anchor="middle">a={a_val}</text>
        <circle id="nl-b-dot" cx="{bx}" cy="128" r="5.5" fill="var(--info)" stroke="var(--info)" stroke-width="2.2"/>
        <text class="t lk-var lk-halo" x="{bx}" y="176" text-anchor="middle">b={b_val}</text>
      </g>
      <g data-s="2">
        <line id="nl-seg1" x1="{ax}" y1="92" x2="{px}" y2="92" stroke="var(--accent)" stroke-width="2.6" marker-end="url(#mna-ah-acc)"/>
        <line id="nl-seg2" x1="{px}" y1="68" x2="{bx}" y2="68" stroke="var(--info)" stroke-width="2.6" marker-end="url(#mna-ah-info)"/>
        <text id="nl-seg1-lbl" class="ts lk-halo" x="{(ax + px) / 2:.1f}" y="84" text-anchor="middle">|x-a|</text>
        <text id="nl-seg2-lbl" class="ts lk-halo" x="{(bx + px) / 2:.1f}" y="60" text-anchor="middle">|x-b|</text>
      </g>
      <g data-s="3">
        <rect id="mna-flat-band" x="{min(ax, bx)}" y="214" width="{max(6, abs(bx - ax))}" height="146" fill="url(#mna-g-acc)" opacity="0.75"/>
        <line x1="60" y1="350" x2="585" y2="350" stroke="var(--border-bright)" stroke-width="1.4" marker-end="url(#mna-ah-txt)"/>
        <line x1="320" y1="356" x2="320" y2="214" stroke="var(--border-bright)" stroke-width="1.2" stroke-dasharray="3 3"/>
        <polygon id="mna-varea" points="" fill="url(#mna-g-info)" opacity="0.65"/>
        <polyline id="mna-vcurve" points="" fill="none" stroke="var(--accent)" stroke-width="2.4" stroke-linejoin="round"/>
        <line id="mna-drop" x1="{px}" y1="128" x2="{px}" y2="290" stroke="var(--accent)" stroke-width="1.4" stroke-dasharray="4 3"/>
        <circle id="nl-pt-halo" cx="{px}" cy="128" r="16" fill="url(#mna-halo)"/>
        <circle id="nl-pt" cx="{px}" cy="128" r="6.5" fill="var(--surface)" stroke="var(--accent)" stroke-width="2.5"/>
        <circle id="mna-vpt" cx="{px}" cy="290" r="5.5" fill="var(--accent)" stroke="var(--surface)" stroke-width="2"/>
        <text class="th lk-halo" x="320" y="206" text-anchor="middle">y = |x-a| + |x-b| 谷底平台</text>
        <text id="mna-ineq-txt" class="ts lk-halo" x="320" y="378" text-anchor="middle">x 落入 [a,b] 时距离和恒最小</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>拖动滑块观察 <i class="lk-var">x</i> 在零点两侧移动时，上方线段和与下方 V 型折线谷底的严格同步。</figcaption>
  <ol class="ve-cap">
    <li>标出数轴零点 <i class="lk-var">a</i>={a_val} 与 <i class="lk-var">b</i>={b_val}；切换「不等式组交集」可看空心/实心端点区间。</li>
    <li>绝对值 |<i class="lk-var">x</i> - <i class="lk-var">a</i>| 表示 <i class="lk-var">x</i> 到 <i class="lk-var">a</i> 的非负距离，双线段实时随 <i class="lk-var">x</i> 伸缩。</li>
    <li>当 <i class="lk-var">x</i> 落入 [min(<i class="lk-var">a</i>,<i class="lk-var">b</i>), max(<i class="lk-var">a</i>,<i class="lk-var">b</i>)] 时，距离和恒为 |<i class="lk-var">b</i> - <i class="lk-var">a</i>| 谷底平底。</li>
  </ol>
</figure>"""
    js = (
        "(function(){var sl=document.getElementById('nl-x'),xv=document.getElementById('nl-xv'),"
        "pt=document.getElementById('nl-pt'),pth=document.getElementById('nl-pt-halo'),"
        "s1=document.getElementById('nl-seg1'),s2=document.getElementById('nl-seg2'),"
        "s1l=document.getElementById('nl-seg1-lbl'),s2l=document.getElementById('nl-seg2-lbl'),"
        "ad=document.getElementById('nl-a-dot'),bd=document.getElementById('nl-b-dot'),"
        "ib=document.getElementById('nl-ineq-band'),fb=document.getElementById('mna-flat-band'),"
        "vc=document.getElementById('mna-vcurve'),va=document.getElementById('mna-varea'),"
        "dr=document.getElementById('mna-drop'),vp=document.getElementById('mna-vpt'),"
        "it=document.getElementById('mna-ineq-txt'),out=document.getElementById('nl-out'),"
        "ks=document.getElementById('nl-kpi-seg'),km=document.getElementById('nl-kpi-min'),"
        "seg=document.getElementById('nl-mode'),btn=document.getElementById('nl-reset'),"
        "a=" + str(a_val) + ",b=" + str(b_val) + ",mode='" + mode + "';"
        "var lo=Math.min(a,b),hi=Math.max(a,b),ax=320+a*30,bx=320+b*30,curX=" + str(x_val) + ",rafId=0;"
        "function vy(x){var d=Math.abs(x-a)+Math.abs(x-b);return Math.max(222,350-d*6.8);}"
        "function buildV(){var pts=[],ap=['80,350'];"
        "for(var xv0=-8;xv0<=8;xv0+=0.5){var px0=320+xv0*30,py0=vy(xv0);pts.push(px0.toFixed(1)+','+py0.toFixed(1));ap.push(px0.toFixed(1)+','+py0.toFixed(1));}"
        "ap.push('560,350');if(vc)vc.setAttribute('points',pts.join(' '));if(va)va.setAttribute('points',ap.join(' '));}"
        "function draw(x,target){"
        "var dx=x;if(Math.abs(target-a)<0.18&&Math.abs(target-x)<0.05)dx=a;else if(Math.abs(target-b)<0.18&&Math.abs(target-x)<0.05)dx=b;"
        "if(xv)xv.textContent=target.toFixed(1);"
        "var cx=320+dx*30,py=vy(dx),d1=Math.abs(target-a),d2=Math.abs(target-b),tot=d1+d2,inBand=(target>=lo&&target<=hi);"
        "if(pt)pt.setAttribute('cx',cx.toFixed(1));"
        "if(pth){pth.setAttribute('cx',cx.toFixed(1));pth.setAttribute('opacity',inBand?'1':'0.35');}"
        "if(s1){s1.setAttribute('x1',String(ax));s1.setAttribute('x2',cx.toFixed(1));s1.setAttribute('opacity',mode==='abs'?'1':'0.22');}"
        "if(s2){s2.setAttribute('x1',cx.toFixed(1));s2.setAttribute('x2',String(bx));s2.setAttribute('opacity',mode==='abs'?'1':'0.22');}"
        "if(s1l){s1l.setAttribute('x',((ax+cx)/2).toFixed(1));s1l.textContent='|x-a|='+d1.toFixed(1);s1l.setAttribute('opacity',mode==='abs'?'1':'0.22');}"
        "if(s2l){s2l.setAttribute('x',((bx+cx)/2).toFixed(1));s2l.textContent='|x-b|='+d2.toFixed(1);s2l.setAttribute('opacity',mode==='abs'?'1':'0.22');}"
        "if(dr){dr.setAttribute('x1',cx.toFixed(1));dr.setAttribute('x2',cx.toFixed(1));dr.setAttribute('y2',py.toFixed(1));}"
        "if(vp){vp.setAttribute('cx',cx.toFixed(1));vp.setAttribute('cy',py.toFixed(1));}"
        "if(ib)ib.setAttribute('opacity',mode==='ineq'?'0.95':'0');"
        "if(fb)fb.setAttribute('opacity',inBand?'0.95':'0.45');"
        "if(ad)ad.setAttribute('fill',mode==='ineq'?'var(--surface)':'var(--info)');"
        "if(bd)bd.setAttribute('fill',mode==='ineq'?'var(--ok)':'var(--info)');"
        "if(it)it.textContent=mode==='ineq'?(target>lo&&target<=hi?'交集成立: a < x <= b (空心左/实心右)':'端点外: 不在交集 (a, b] 内'):(inBand?'磁吸谷底平台: 距离和恒等于 |b-a|':'单调斜面: 远离区间距离和线性增大');"
        "if(out)out.textContent='|x-a|+|x-b| = '+tot.toFixed(1);"
        "if(ks)ks.textContent='|x-a|='+d1.toFixed(1)+' · |x-b|='+d2.toFixed(1);"
        "if(km)km.textContent=mode==='ineq'?(target>lo&&target<=hi?'交集: 命中 (a, b]':'交集: 区间外'):'谷底最小和 = '+(hi-lo).toFixed(1);}"
        "function animTo(target){if(rafId){cancelAnimationFrame(rafId);rafId=0;}"
        "if(typeof requestAnimationFrame!=='function'||typeof window.__lkLerp!=='function'){curX=target;draw(curX,target);return;}"
        "function step(){curX=window.__lkLerp(curX,target,0.22);if(Math.abs(target-curX)<0.01){curX=target;draw(curX,target);rafId=0;return;}draw(curX,target);rafId=requestAnimationFrame(step);}step();}"
        "function upd(){if(!sl)return;animTo(+sl.value);}"
        "if(seg){var btns=seg.querySelectorAll('button');for(var i=0;i<btns.length;i++){(function(bt){bt.addEventListener('click',function(){mode=bt.getAttribute('data-val')||bt.value;for(var j=0;j<btns.length;j++){btns[j].setAttribute('aria-pressed',btns[j]===bt?'true':'false');}upd();});})(btns[i]);}}"
        "if(sl){sl.addEventListener('input',upd);sl.addEventListener('change',upd);}"
        "if(btn)btn.addEventListener('click',function(){mode='" + mode + "';if(sl)sl.value='" + f"{x_val:.1f}" + "';"
        "if(seg){var btns=seg.querySelectorAll('button');for(var j=0;j<btns.length;j++){btns[j].setAttribute('aria-pressed',btns[j].getAttribute('data-val')===mode?'true':'false');}}animTo(sl?+sl.value:" + str(x_val) + ");});"
        "buildV();curX=sl?+sl.value:" + str(x_val) + ";draw(curX,curX);})();"
    )
    return _doc(
        register="instrument",
        title="数轴距离、绝对值与不等式组交集器",
        subtitle="拖动数轴点对比双向距离、零点分段 V 谷底平台与实心空心端点",
        body_html=body,
        script_js=js,
    )


def _build_math_func_linear_quad_inv(params: dict[str, Any]) -> str:
    fn_type = _safe_str(params.get("fn_type"), "quad")
    if fn_type not in ("coord", "linear", "quad", "inv"):
        fn_type = "quad"
    k_val = _safe_float(params.get("k", 2.0), 2.0, lo=-4.0, hi=4.0)
    b_val = _safe_float(params.get("b", 1.0), 1.0, lo=-6.0, hi=6.0)
    seg_fn = _seg_group(
        "fn-tab",
        "切换坐标系与函数图像",
        [("coord", "坐标平移"), ("linear", "一次函数"), ("quad", "二次函数"), ("inv", "反比例|k|")],
        fn_type,
    )
    body = f"""<section class="ctrl-bar">
  {seg_fn}
  <label for="fn-k">参数 <i class="lk-var">k</i>/<i class="lk-var">a</i>: <strong id="fn-kv">{k_val:.1f}</strong>
    <input id="fn-k" class="lk-slider" type="range" min="-40" max="40" value="{int(round(k_val * 10))}" aria-label="调节主系数">
  </label>
  <button type="button" id="fn-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar"><span class="lk-kpi" id="fn-out">矩形面积 |k| = {abs(k_val):.1f} | k={k_val:.1f}</span></div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="一次二次反比例数形结合坐标系">
      <title>平面直角坐标系与三大函数图像引擎</title>
      <desc>展示坐标系象限符号、一次函数斜率截距、二次函数闭区间弧段与反比例矩形面积</desc>
      {_defs_4layer("mflqi")}
      <defs><clipPath id="mflqi-plot-clip"><rect x="52" y="28" width="536" height="338" rx="6"/></clipPath></defs>
      <rect width="640" height="400" rx="10" fill="var(--surface)" stroke="var(--border)"/>
      <rect width="640" height="400" rx="10" fill="url(#mflqi-dots)"/>
      <line x1="60" y1="200" x2="580" y2="200" stroke="var(--border-bright)" stroke-width="1.6" marker-end="url(#mflqi-ah-txt)"/>
      <line x1="320" y1="368" x2="320" y2="32" stroke="var(--border-bright)" stroke-width="1.6" marker-end="url(#mflqi-ah-txt)"/>
      <g data-s="1">
        <g clip-path="url(#mflqi-plot-clip)">
          <path id="fn-curve1" fill="none" stroke="var(--accent)" stroke-width="2.4" d="M180 310 Q320 70 460 310"/>
          <path id="fn-curve2" fill="none" stroke="var(--accent)" stroke-width="2.4" d="" style="display:none"/>
          <rect id="fn-rect" x="320" y="110" width="84" height="90" fill="url(#mflqi-g-acc)" stroke="var(--accent)" stroke-dasharray="4 3" stroke-width="2"/>
        </g>
        <text class="t lk-var lk-halo" x="590" y="205">x</text>
        <text class="t lk-var lk-halo" x="320" y="22" text-anchor="middle">y</text>
      </g>
      <g data-s="2">
        <circle id="fn-halo" cx="404" cy="110" r="16" fill="url(#mflqi-halo)"/>
        <circle id="fn-pt" cx="404" cy="110" r="5.5" fill="var(--accent)" stroke="var(--surface)" stroke-width="2"/>
        <text class="ve-el lk-halo" id="fn-pt-lbl" x="576" y="22" text-anchor="end">P(x,y)</text>
      </g>
      <g data-s="3">
        <text class="th lk-halo" id="fn-svg-note" x="320" y="384" text-anchor="middle">先定象限与顶点，再核区间极值</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>数形结合对照参数 <i class="lk-var">k</i>={k_val:.1f}、<i class="lk-var">b</i>={b_val:.1f} 决定图像象限与极值位置。</figcaption>
  <ol class="ve-cap">
    <li>点坐标到 <i class="lk-var">x</i> 轴距离为 |<i class="lk-var">y</i>|，到 <i class="lk-var">y</i> 轴距离为 |<i class="lk-var">x</i>|。</li>
    <li>二次函数在闭区间 [<i class="lk-var">m</i>, <i class="lk-var">n</i>] 须同时核验顶点与两端点。</li>
    <li>反比例曲线上任一点向两轴作垂线所得矩形面积恒为 |<i class="lk-var">k</i>|。</li>
  </ol>
</figure>"""
    js = (
        "(function(){var t=document.getElementById('fn-tab'),k=document.getElementById('fn-k'),"
        "kv=document.getElementById('fn-kv'),out=document.getElementById('fn-out'),"
        "c1=document.getElementById('fn-curve1'),c2=document.getElementById('fn-curve2'),"
        "rc=document.getElementById('fn-rect'),pt=document.getElementById('fn-pt'),hl=document.getElementById('fn-halo'),"
        "pl=document.getElementById('fn-pt-lbl'),sn=document.getElementById('fn-svg-note'),"
        "btn=document.getElementById('fn-reset'),bVal=" + str(b_val) + ",md='" + fn_type + "';"
        "function px(x){return 320+x*32;}function py(y){return 200-y*32;}"
        "function clipSeg(x0,y0,x1,y1){var xmin=54,xmax=586,ymin=30,ymax=364;"
        "function code(x,y){var c=0;if(x<xmin)c|=1;else if(x>xmax)c|=2;if(y<ymin)c|=4;else if(y>ymax)c|=8;return c;}"
        "var c0=code(x0,y0),c1=code(x1,y1);while(true){if(!(c0|c1))return [x0,y0,x1,y1];if(c0&c1)return null;"
        "var co=c0?c0:c1,nx=0,ny=0;if(co&8){nx=x0+(x1-x0)*(ymax-y0)/(y1-y0);ny=ymax;}else if(co&4){nx=x0+(x1-x0)*(ymin-y0)/(y1-y0);ny=ymin;}else if(co&2){ny=y0+(y1-y0)*(xmax-x0)/(x1-x0);nx=xmax;}else{ny=y0+(y1-y0)*(xmin-x0)/(x1-x0);nx=xmin;}"
        "if(co===c0){x0=nx;y0=ny;c0=code(x0,y0);}else{x1=nx;y1=ny;c1=code(x1,y1);}}}"
        "function upd(){var v=k?(+k.value)/10:2.0;if(kv)kv.textContent=v.toFixed(1);"
        "if(c2)c2.style.display='none';if(rc)rc.style.display='none';"
        "if(md==='coord'){var cx=px(v),cy=py(2.0);if(c1)c1.setAttribute('d','M320 '+cy.toFixed(1)+' L'+cx.toFixed(1)+' '+cy.toFixed(1));"
        "if(rc){rc.style.display='inline';rc.setAttribute('x',String(Math.min(320,cx)));rc.setAttribute('y',String(Math.min(200,cy)));"
        "rc.setAttribute('width',String(Math.abs(cx-320)));rc.setAttribute('height',String(Math.abs(200-cy)));}"
        "if(pt){pt.setAttribute('cx',cx.toFixed(1));pt.setAttribute('cy',cy.toFixed(1));}"
        "if(hl){hl.setAttribute('cx',cx.toFixed(1));hl.setAttribute('cy',cy.toFixed(1));}"
        "if(pl){pl.setAttribute('x','576');pl.setAttribute('y','22');pl.textContent='P('+v.toFixed(1)+',2.0)';}"
        "if(sn)sn.textContent='点坐标距离: |x|='+Math.abs(v).toFixed(1)+' |y|=2.0';"
        "if(out)out.textContent='坐标定位: P('+v.toFixed(1)+', 2.0) | 到y轴='+Math.abs(v).toFixed(1);}"
        "else if(md==='linear'){var seg=clipSeg(px(-7),py(-7*v+bVal),px(7),py(7*v+bVal));"
        "if(c1)c1.setAttribute('d',seg?'M'+seg[0].toFixed(1)+' '+seg[1].toFixed(1)+' L'+seg[2].toFixed(1)+' '+seg[3].toFixed(1):'');"
        "var iy=Math.max(36,Math.min(360,py(bVal)));if(pt){pt.setAttribute('cx','320');pt.setAttribute('cy',iy.toFixed(1));}"
        "if(hl){hl.setAttribute('cx','320');hl.setAttribute('cy',iy.toFixed(1));}"
        "if(pl){pl.setAttribute('x','576');pl.setAttribute('y','22');pl.textContent='(0,'+bVal.toFixed(1)+')';}"
        "if(sn)sn.textContent='一次函数 y='+v.toFixed(1)+'x+'+bVal.toFixed(1);"
        "if(out)out.textContent='一次函数: 斜率 k='+v.toFixed(1)+' | 纵截距 b='+bVal.toFixed(1);}"
        "else if(md==='quad'){var a=Math.abs(v)<0.2?(v<0?-0.2:0.2):v*0.35,pts=[];"
        "for(var i=0;i<=120;i++){var x=-6.6+i*0.11,y=a*x*x-1.5,qy=py(y);if(qy>=32&&qy<=362)pts.push((pts.length===0?'M':'L')+px(x).toFixed(1)+' '+qy.toFixed(1));}"
        "if(c1)c1.setAttribute('d',pts.join(' '));var vy=py(-1.5);if(pt){pt.setAttribute('cx','320');pt.setAttribute('cy',vy.toFixed(1));}"
        "if(hl){hl.setAttribute('cx','320');hl.setAttribute('cy',vy.toFixed(1));}"
        "if(pl){pl.setAttribute('x','576');pl.setAttribute('y','22');pl.textContent='顶点(0,-1.5)';}"
        "if(sn)sn.textContent=(a>0?'开口向上':'开口向下')+' a='+a.toFixed(2);"
        "if(out)out.textContent='二次函数: 顶点 (0, -1.5) | 判别式 Δ='+(6*a).toFixed(2);}"
        "else{var kv2=Math.abs(v)<0.3?(v<0?-0.3:0.3):v,pL=[],pR=[];"
        "for(var i=0;i<=50;i++){var x1=-6.5+(6.35)*i/50,x2=0.15+(6.35)*i/50;"
        "var yL=py(kv2/x1),yR=py(kv2/x2);"
        "if(yL>=32&&yL<=362)pL.push((pL.length===0?'M':'L')+px(x1).toFixed(1)+' '+yL.toFixed(1));"
        "if(yR>=32&&yR<=362)pR.push((pR.length===0?'M':'L')+px(x2).toFixed(1)+' '+yR.toFixed(1));}"
        "if(c1)c1.setAttribute('d',pL.join(' '));if(c2){c2.style.display='inline';c2.setAttribute('d',pR.join(' '));}"
        "var pxp=2.0,pyp=kv2/pxp,cx2=px(pxp),cy2=py(pyp);"
        "if(rc){rc.style.display='inline';rc.setAttribute('x',String(Math.min(320,cx2)));rc.setAttribute('y',String(Math.min(200,cy2)));"
        "rc.setAttribute('width',String(Math.abs(cx2-320)));rc.setAttribute('height',String(Math.abs(200-cy2)));}"
        "if(pt){pt.setAttribute('cx',cx2.toFixed(1));pt.setAttribute('cy',cy2.toFixed(1));}"
        "if(hl){hl.setAttribute('cx',cx2.toFixed(1));hl.setAttribute('cy',cy2.toFixed(1));}"
        "if(pl){pl.setAttribute('x','576');pl.setAttribute('y','22');pl.textContent='|k|='+Math.abs(kv2).toFixed(1);}"
        "if(sn)sn.textContent='反比例面积 S=|k|='+Math.abs(kv2).toFixed(1);"
        "if(out)out.textContent='反比例函数: k='+kv2.toFixed(1)+' | 矩形面积 |k|='+Math.abs(kv2).toFixed(1);}}"
        "if(t){var btns=t.querySelectorAll('button');for(var i=0;i<btns.length;i++){(function(bt){bt.addEventListener('click',function(){md=bt.getAttribute('data-val')||bt.value;for(var j=0;j<btns.length;j++){btns[j].setAttribute('aria-pressed',btns[j]===bt?'true':'false');}upd();});})(btns[i]);}}"
        "if(k){k.addEventListener('input',upd);k.addEventListener('change',upd);}"
        "if(btn)btn.addEventListener('click',function(){md='" + fn_type + "';if(k)k.value='" + str(int(round(k_val * 10))) + "';"
        "if(t){var btns=t.querySelectorAll('button');for(var j=0;j<btns.length;j++)btns[j].setAttribute('aria-pressed',btns[j].getAttribute('data-val')===md?'true':'false');}upd();});upd();})();"
    )
    return _doc(
        register="blueprint",
        title="坐标系、一次/二次/反比例数形结合引擎",
        subtitle="打通点坐标、一次截距、抛物线闭区间与反比例面积不变量",
        body_html=body,
        script_js=js,
    )


def _build_math_angle_parallel(params: dict[str, Any]) -> str:
    ang = _safe_int(params.get("angle", 60), 60, lo=20, hi=160)
    mode = _safe_str(params.get("mode"), "fz_u")
    if mode not in ("fz_u", "bend", "bisector"):
        mode = "fz_u"
    seg_mode = _seg_group("ap-mode", "切换 F/Z/U 与拐点模型", [("fz_u", "F/Z/U三线八角"), ("bend", "拐点辅助线"), ("bisector", "射线双解")], mode)
    body = f"""<section class="ctrl-bar">
  {seg_mode}
  <label for="ap-ang">截角 &alpha;: <strong id="ap-av">{ang}°</strong>
    <input id="ap-ang" class="lk-slider" type="range" min="20" max="160" value="{ang}" aria-label="调整截角大小">
  </label>
  <button type="button" id="ap-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar"><span class="lk-kpi" id="ap-out">同位/内错={ang}° | 同旁内补角={180 - ang}°</span></div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="平行线三线八角与拐点辅助线">
      <title>平行线三线八角与拐点辅助线模型</title>
      <desc>高亮 F 型同位角、Z 型内错角、U 型同旁内角及过拐点作平行线</desc>
      {_defs_4layer("mapar")}
      <rect width="640" height="400" rx="10" fill="var(--surface)" stroke="var(--border)"/>
      <rect width="640" height="400" rx="10" fill="url(#mapar-dots)"/>
      <line x1="75" y1="115" x2="555" y2="115" stroke="var(--text)" stroke-width="2.4"/>
      <line x1="75" y1="275" x2="555" y2="275" stroke="var(--text)" stroke-width="2.4"/>
      <text class="t lk-halo" x="590" y="120">L<tspan dy="0.28em" font-size="0.72em">1</tspan></text>
      <text class="t lk-halo" x="590" y="280">L<tspan dy="0.28em" font-size="0.72em">2</tspan></text>
      <g id="ap-g-main">
        <line id="ap-trans" x1="250" y1="36" x2="390" y2="345" stroke="var(--accent)" stroke-width="2.5"/>
        <path id="ap-arc1" fill="url(#mapar-g-acc)" stroke="var(--accent)" stroke-width="1.8" d="M300 115 L336 115 A36 36 0 0 0 318 84 Z"/>
        <path id="ap-arc2" fill="url(#mapar-g-info)" stroke="var(--info)" stroke-width="1.8" d="M300 275 L336 275 A36 36 0 0 0 318 244 Z"/>
        <text class="ve-el lk-halo" id="ap-a1-txt" x="420" y="102">60°</text>
        <text class="ts lk-halo" id="ap-a2-txt" x="420" y="262">120°</text>
      </g>
      <g id="ap-g-bend" style="display:none">
        <polyline id="ap-zig" points="210,115 360,195 220,275" fill="none" stroke="var(--accent)" stroke-width="2.6"/>
        <line id="ap-aux" x1="110" y1="195" x2="520" y2="195" stroke="var(--info)" stroke-dasharray="5 4" stroke-width="2"/>
        <circle id="ap-bpt" cx="360" cy="195" r="5.5" fill="var(--accent)" stroke="var(--surface)" stroke-width="1.8"/>
        <text class="ts lk-halo" x="128" y="182">过拐点作平行辅助线</text>
      </g>
      <g id="ap-g-bis" style="display:none">
        <line id="ap-ray" x1="286" y1="115" x2="395" y2="45" stroke="var(--ok)" stroke-width="2.4" stroke-dasharray="4 3" marker-end="url(#mapar-ah-ok)"/>
        <line id="ap-ray2" x1="286" y1="115" x2="216" y2="62" stroke="var(--info)" stroke-width="2.4" stroke-dasharray="4 3" marker-end="url(#mapar-ah-info)"/>
        <text class="ve-el lk-halo" id="ap-ray-t" x="404" y="54">角内/角外平分线垂直 (90°)</text>
      </g>
      <text class="th lk-halo" id="ap-foot" x="320" y="372">性质由平行推角，判定由角推平行</text>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>先找截线与被截平行线，再按 F/Z/U 字母骨架识别角关系。</figcaption>
  <ol class="ve-cap">
    <li>认清“三线八角”中哪两条线被第三条截线所截。</li>
    <li>遇“猪蹄/铅笔”拐点时，过拐点作已知平行线的平行线。</li>
    <li>无图条件注意射线在角内或角外的双解分类。</li>
  </ol>
</figure>"""
    js = (
        "(function(){var md=document.getElementById('ap-mode'),sl=document.getElementById('ap-ang'),av=document.getElementById('ap-av'),"
        "gm=document.getElementById('ap-g-main'),tr=document.getElementById('ap-trans'),a1=document.getElementById('ap-arc1'),a2=document.getElementById('ap-arc2'),"
        "t1=document.getElementById('ap-a1-txt'),t2=document.getElementById('ap-a2-txt'),"
        "gb=document.getElementById('ap-g-bend'),gz=document.getElementById('ap-zig'),bp=document.getElementById('ap-bpt'),"
        "gi=document.getElementById('ap-g-bis'),ry=document.getElementById('ap-ray'),ry2=document.getElementById('ap-ray2'),rt=document.getElementById('ap-ray-t'),"
        "ft=document.getElementById('ap-foot'),out=document.getElementById('ap-out'),btn=document.getElementById('ap-reset'),mv='" + mode + "';"
        "function upd(){var a=sl?+sl.value:60;if(av)av.textContent=a+'°';"
        "var rad=a*Math.PI/180,cot=(Math.abs(a-90)<0.01)?0:(1/Math.tan(rad));"
        "var p1x=320+80*cot,p2x=320-80*cot;"
        "var yT=66,yB=324,xT=320+(195-yT)*cot,xB=320+(195-yB)*cot;"
        "if(xT>490){xT=490;yT=195-(xT-320)/cot;}else if(xT<110){xT=110;yT=195-(xT-320)/cot;}"
        "if(xB>490){xB=490;yB=195-(xB-320)/cot;}else if(xB<110){xB=110;yB=195-(xB-320)/cot;}"
        "if(gm)gm.style.display=mv==='bend'?'none':'inline';"
        "if(tr){tr.setAttribute('x1',xT.toFixed(1));tr.setAttribute('y1',yT.toFixed(1));tr.setAttribute('x2',xB.toFixed(1));tr.setAttribute('y2',yB.toFixed(1));}"
        "var R=34,ux=Math.cos(rad),uy=Math.sin(rad);"
        "if(a1)a1.setAttribute('d','M'+p1x.toFixed(1)+' 115 L'+(p1x+R).toFixed(1)+' 115 A'+R+' '+R+' 0 0 0 '+(p1x+R*ux).toFixed(1)+' '+(115-R*uy).toFixed(1)+' Z');"
        "if(a2)a2.setAttribute('d','M'+p2x.toFixed(1)+' 275 L'+(p2x+R).toFixed(1)+' 275 A'+R+' '+R+' 0 0 0 '+(p2x+R*ux).toFixed(1)+' '+(275-R*uy).toFixed(1)+' Z');"
        "var txMax=Math.max(xT,xB);"
        "if(t1){t1.setAttribute('x',Math.min(548,Math.max(txMax+12,p1x+38)).toFixed(1));t1.textContent=a+'°';}"
        "if(t2){t2.setAttribute('x',Math.min(548,Math.max(txMax+12,p2x+38)).toFixed(1));t2.textContent='同位 '+a+'°';}"
        "if(gb)gb.style.display=mv==='bend'?'inline':'none';"
        "if(gi)gi.style.display=mv==='bisector'?'inline':'none';"
        "if(gz){var gx=275+(a-20)*1.15;gz.setAttribute('points','205,115 '+gx.toFixed(1)+',195 215,275');"
        "if(bp)bp.setAttribute('cx',gx.toFixed(1));}"
        "if(ry){var r2=(a/2)*Math.PI/180;ry.setAttribute('x1',p1x.toFixed(1));ry.setAttribute('x2',(p1x+86*Math.cos(r2)).toFixed(1));ry.setAttribute('y2',(115-86*Math.sin(r2)).toFixed(1));}"
        "if(ry2){var r3=(a/2+90)*Math.PI/180;ry2.setAttribute('x1',p1x.toFixed(1));ry2.setAttribute('x2',(p1x+76*Math.cos(r3)).toFixed(1));ry2.setAttribute('y2',(115-76*Math.sin(r3)).toFixed(1));}"
        "if(rt){rt.setAttribute('x',Math.max(180,Math.min(480,p1x+20)).toFixed(1));}"
        "if(ft)ft.textContent=mv==='bend'?'过拐点作平行线拆为两对内错角':(mv==='bisector'?'内外角平分线互相垂直 (90°)':'性质由平行推角，判定由角推平行');"
        "if(out)out.textContent='同位/内错='+a+'° | 同旁内补角='+(180-a)+'°';}"
        "if(md){var btns=md.querySelectorAll('button');for(var i=0;i<btns.length;i++){(function(bt){bt.addEventListener('click',function(){mv=bt.getAttribute('data-val')||bt.value;for(var j=0;j<btns.length;j++){btns[j].setAttribute('aria-pressed',btns[j]===bt?'true':'false');}upd();});})(btns[i]);}}"
        "if(sl){sl.addEventListener('input',upd);sl.addEventListener('change',upd);}"
        "if(btn)btn.addEventListener('click',function(){mv='" + mode + "';if(sl)sl.value='" + str(ang) + "';"
        "if(md){var btns=md.querySelectorAll('button');for(var j=0;j<btns.length;j++)btns[j].setAttribute('aria-pressed',btns[j].getAttribute('data-val')===mv?'true':'false');}upd();});upd();})();"
    )
    return _doc(
        register="blueprint",
        title="线角双分类与平行线三线八角模型",
        subtitle="F/Z/U 截线骨架高亮、拐点平行辅助线与余补角切换",
        body_html=body,
        script_js=js,
    )


def _build_math_cong_transform(params: dict[str, Any]) -> str:
    mode = _safe_str(params.get("mode"), "ssa_counter")
    if mode not in ("ssa_counter", "general_path", "rotation"):
        mode = "ssa_counter"
    rot_deg = _safe_int(params.get("rot", 60), 60, lo=0, hi=90)
    seg_mode = _seg_group(
        "cg-mode",
        "切换全等与对称旋转模式",
        [("ssa_counter", "SSA摆动反例"), ("general_path", "将军饮马"), ("rotation", "手拉手旋转")],
        mode,
    )
    body = f"""<section class="ctrl-bar">
  <label>模型: {seg_mode}</label>
  <label for="cg-rot">旋转/参数角: <strong id="cg-rv">{rot_deg}°</strong>
    <input class="lk-slider" id="cg-rot" type="range" min="0" max="90" value="{rot_deg}" aria-label="调整旋转角度">
  </label>
  <button type="button" id="cg-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <div class="lk-kpi"><span>当前构造模型</span><strong id="cg-k-m">SSA摆动反例</strong></div>
  <div class="lk-kpi"><span>参数角 θ</span><strong id="cg-k-a">{rot_deg}°</strong></div>
  <div class="lk-kpi"><span>几何不变性结论</span><strong id="cg-k-r">AC1=AC2 形状不等</strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="全等反例对称与旋转变换">
      <title>全等构造与对称旋转变换演示</title>
      <desc>展示 SSA 双解反例、对称拉直最短路径与手拉手旋转全等</desc>
      {_defs_4layer("cg")}
      <rect x="0" y="0" width="640" height="400" fill="url(#cg-dots)"></rect>
      <g id="cg-g-ssa">
        <line x1="72" y1="296" x2="564" y2="296" stroke="var(--border-bright)" stroke-width="1.8"></line>
        <polygon id="cg-ssa-tri" points="104,296 352,296 244,156" fill="url(#cg-g-info)" stroke="var(--text)" stroke-width="2.4"></polygon>
        <path id="cg-ssa-arc" fill="none" stroke="var(--accent)" stroke-dasharray="5 4" stroke-width="2.2" d="M124 276 A177 177 0 0 0 364 276"></path>
        <line id="cg-ssa-arm2" x1="244" y1="156" x2="136" y2="296" stroke="var(--accent)" stroke-dasharray="6 4" stroke-width="2.4"></line>
        <circle id="cg-ssa-c1" cx="352" cy="296" r="6" fill="var(--info)" filter="url(#cg-glow)"></circle>
        <circle id="cg-ssa-c2" cx="136" cy="296" r="6" fill="var(--accent)" filter="url(#cg-glow)"></circle>
        <text class="t" x="72" y="320">B</text>
        <text class="t" x="238" y="138">A</text>
        <text class="t lk-var" id="cg-ssa-l1" x="358" y="286">C<tspan dy="0.28em" font-size="0.72em">1</tspan></text>
        <text class="ve-el lk-var" id="cg-ssa-l2" x="122" y="286" text-anchor="end">C<tspan dy="0.28em" font-size="0.72em">2</tspan></text>
        <text class="th" x="320" y="366" text-anchor="middle">AC<tspan dy="0.28em" font-size="0.72em">1</tspan><tspan dy="-0.20em">=AC</tspan><tspan dy="0.28em" font-size="0.72em">2</tspan><tspan dy="-0.20em"> 满足SSA但形状不等</tspan></text>
      </g>
      <g id="cg-g-path" style="display:none">
        <line x1="68" y1="214" x2="572" y2="214" stroke="var(--info)" stroke-width="2.4"></line>
        <text class="ts" x="580" y="218">L</text>
        <line x1="156" y1="88" x2="156" y2="338" stroke="var(--border-bright)" stroke-dasharray="5 4" stroke-width="1.8"></line>
        <line id="cg-gp-opt" x1="156" y1="338" x2="496" y2="120" stroke="var(--ok)" stroke-width="2.4"></line>
        <polyline id="cg-gp-fold" points="156,88 326,214 496,120" fill="none" stroke="var(--accent)" stroke-width="2.8"></polyline>
        <line id="cg-gp-sym" x1="156" y1="338" x2="326" y2="214" stroke="var(--accent)" stroke-dasharray="5 3" stroke-width="2"></line>
        <circle cx="156" cy="88" r="6.5" fill="var(--text)"></circle>
        <circle cx="496" cy="120" r="6.5" fill="var(--text)"></circle>
        <circle cx="156" cy="338" r="6.5" fill="var(--ok)"></circle>
        <circle id="cg-gp-p" cx="326" cy="214" r="7" fill="var(--accent)" filter="url(#cg-glow)"></circle>
        <text class="t" x="136" y="80">A</text>
        <text class="t" x="506" y="120">B</text>
        <text class="t" x="128" y="344">A'</text>
        <text class="ve-el lk-var" id="cg-gp-pt" x="326" y="236" text-anchor="middle">P</text>
        <text class="th" x="356" y="364" text-anchor="middle">作对称点 A' 得 PA+PB >= A'B</text>
      </g>
      <g id="cg-g-rot" style="display:none">
        <circle cx="320" cy="200" r="5" fill="var(--text)"></circle>
        <polygon points="320,200 205.3,119.7 193.1,259.2" fill="url(#cg-g-info)" stroke="var(--text)" stroke-width="2.4"></polygon>
        <polygon points="320,200 390.7,129.3 294.1,103.4" fill="none" stroke="var(--border-bright)" stroke-dasharray="4 3" stroke-width="1.8"></polygon>
        <g id="cg-rot-grp" transform="rotate(60 320 200)">
          <polygon points="320,200 390.7,129.3 294.1,103.4" fill="url(#cg-g-acc)" stroke="var(--accent)" stroke-width="2.6"></polygon>
          <text class="ve-el" x="412" y="122">C'</text>
          <text class="ve-el" x="286" y="74" text-anchor="middle">D'</text>
        </g>
        <line id="cg-rot-ac" x1="205.3" y1="119.7" x2="390.7" y2="129.3" stroke="var(--ok)" stroke-width="2.2" stroke-dasharray="5 3"></line>
        <line id="cg-rot-bd" x1="193.1" y1="259.2" x2="294.1" y2="103.4" stroke="var(--info)" stroke-width="2.2" stroke-dasharray="5 3"></line>
        <text class="t" x="332" y="220">O</text>
        <text class="t" x="182" y="108">A</text>
        <text class="t" x="174" y="268">B</text>
        <text class="th" id="cg-rot-txt" x="320" y="362" text-anchor="middle">手拉手旋转 △OAC' ≌ △OBD'</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>边边角（SSA）可能交出两个不同点 <i>C</i><sub>1</sub>、<i>C</i><sub>2</sub>，不可用于判定全等。</figcaption>
  <ol class="ve-cap">
    <li>对应顶点顺序决定全等式 <i>ABC</i> 与 <i>DEF</i> 一一对应。</li>
    <li>将军饮马作对称点将折线 <i>PA</i>+<i>PB</i> 拉直为线段 <i>A</i>'<i>B</i>。</li>
    <li>手拉手模型绕公共顶点旋转可得 △<i>OAC</i>' ≌ △<i>OBD</i>'。</li>
  </ol>
</figure>
<div class="readout"><span class="pill" id="cg-out">合法判定: SSS/SAS/ASA/AAS/HL | 禁用 SSA</span></div>"""
    js = (
        "(function(){var m=document.getElementById('cg-mode'),r=document.getElementById('cg-rot'),"
        "rv=document.getElementById('cg-rv'),out=document.getElementById('cg-out'),btn=document.getElementById('cg-reset'),"
        "km=document.getElementById('cg-k-m'),ka=document.getElementById('cg-k-a'),kr=document.getElementById('cg-k-r'),"
        "gs=document.getElementById('cg-g-ssa'),gp=document.getElementById('cg-g-path'),"
        "gr=document.getElementById('cg-g-rot'),"
        "stri=document.getElementById('cg-ssa-tri'),sarc=document.getElementById('cg-ssa-arc'),"
        "sarm=document.getElementById('cg-ssa-arm2'),sc1=document.getElementById('cg-ssa-c1'),"
        "sc2=document.getElementById('cg-ssa-c2'),sl1=document.getElementById('cg-ssa-l1'),sl2=document.getElementById('cg-ssa-l2'),"
        "gpf=document.getElementById('cg-gp-fold'),gps=document.getElementById('cg-gp-sym'),"
        "gpp=document.getElementById('cg-gp-p'),gppt=document.getElementById('cg-gp-pt'),"
        "rgrp=document.getElementById('cg-rot-grp'),rac=document.getElementById('cg-rot-ac'),rbd=document.getElementById('cg-rot-bd'),"
        "mv="
        + _js_str(mode)
        + ";"
        "var mLbl={ssa_counter:'SSA摆动反例',general_path:'将军饮马对称',rotation:'手拉手旋转全等'};"
        "function sync(){if(!m)return;m.querySelectorAll('button').forEach(function(b){b.setAttribute('aria-pressed',b.getAttribute('data-val')===mv?'true':'false');});}"
        "function rotPt(x,y,deg){var rad=deg*Math.PI/180,c=Math.cos(rad),s=Math.sin(rad),dx=x-320,dy=y-200;"
        "return [320+dx*c-dy*s,200+dx*s+dy*c];}"
        "function upd(){var deg=r?+r.value:60;if(rv)rv.textContent=deg+'°';"
        "if(km)km.textContent=mLbl[mv]||'';if(ka)ka.textContent=deg+'°';"
        "if(gs)gs.style.display=mv==='ssa_counter'?'inline':'none';"
        "if(gp)gp.style.display=mv==='general_path'?'inline':'none';"
        "if(gr)gr.style.display=mv==='rotation'?'inline':'none';"
        "if(mv==='ssa_counter'){var R=150+deg*40/90,dx=Math.sqrt(Math.max(100,R*R-140*140));"
        "var ax=244,ay=156,x1=ax+dx,x2=ax-dx;if(stri)stri.setAttribute('points','104,296 '+x1.toFixed(1)+',296 '+ax+','+ay);"
        "if(sarm){sarm.setAttribute('x1',String(ax));sarm.setAttribute('y1',String(ay));sarm.setAttribute('x2',x2.toFixed(1));sarm.setAttribute('y2','296');}"
        "if(sarc){var ta=Math.acos(dx/R),d0=Math.max(0.12,ta-0.16),sx0=ax-R*Math.cos(d0),sy0=ay+R*Math.sin(d0),ex0=ax+R*Math.cos(d0),ey0=ay+R*Math.sin(d0);"
        "sarc.setAttribute('d','M'+sx0.toFixed(1)+' '+sy0.toFixed(1)+' A'+R.toFixed(1)+' '+R.toFixed(1)+' 0 0 0 '+ex0.toFixed(1)+' '+ey0.toFixed(1));"
        "if(sl1){sl1.setAttribute('x',Math.max(x1+14,ex0+8).toFixed(1));sl1.setAttribute('y','320');sl1.setAttribute('text-anchor','start');}"
        "if(sl2){sl2.setAttribute('x',Math.min(x2-10,sx0-6).toFixed(1));sl2.setAttribute('y','320');sl2.setAttribute('text-anchor','end');}}"
        "if(sc1)sc1.setAttribute('cx',x1.toFixed(1));if(sc2)sc2.setAttribute('cx',x2.toFixed(1));"
        "if(kr)kr.textContent='AC1=AC2 形状不等';}"
        "else if(mv==='general_path'){var px=156+deg*3.8,optY=338+(120-338)*(px-156)/340;"
        "if(gpf)gpf.setAttribute('points','156,88 '+px.toFixed(1)+',214 496,120');"
        "if(gps){gps.setAttribute('x2',px.toFixed(1));}"
        "if(gpp)gpp.setAttribute('cx',px.toFixed(1));if(gppt){gppt.setAttribute('x',(px+(px<330?14:-14)).toFixed(1));gppt.setAttribute('y',optY>214?'194':'236');}"
        "if(kr)kr.textContent=\"PA+PB ≥ A'B\";}"
        "else{if(rgrp)rgrp.setAttribute('transform','rotate('+deg+' 320 200)');"
        "var pC=rotPt(390.7,129.3,deg),pD=rotPt(294.1,103.4,deg);"
        "if(rac){rac.setAttribute('x2',pC[0].toFixed(1));rac.setAttribute('y2',pC[1].toFixed(1));}"
        "if(rbd){rbd.setAttribute('x2',pD[0].toFixed(1));rbd.setAttribute('y2',pD[1].toFixed(1));}"
        "if(kr)kr.textContent='△OAC′ ≌ △OBD′';}"
        "if(out)out.textContent=mv==='general_path'?'对称展开: PA+PB >= A\\'B':'旋转角='+deg+'° | 合法全等: SSS/SAS/ASA/AAS/HL';}"
        "if(m)m.addEventListener('click',function(e){var b=e.target.closest('button');if(!b)return;mv=b.getAttribute('data-val')||'ssa_counter';sync();upd();});"
        "if(r)r.addEventListener('input',upd);"
        "if(btn)btn.addEventListener('click',function(){mv="
        + _js_str(mode)
        + ";if(r)r.value='"
        + str(rot_deg)
        + "';sync();upd();});sync();upd();})();"
    )
    return _doc(
        register="blueprint",
        title="全等构造与对称旋转变换演示",
        subtitle="三模式覆盖 SSA 摆动反例、将军饮马对称路径与手拉手旋转全等",
        body_html=body,
        script_js=js,
    )


def _build_math_circle_tangent(params: dict[str, Any]) -> str:
    r_val = _safe_int(params.get("radius", 8), 8, lo=4, hi=10)
    d_val = _safe_float(params.get("d", params.get("distance", 6)), 6.0, lo=2.0, hi=14.0)
    body = f"""<section class="ctrl-bar">
  <label for="cir-d">圆心距 <i class="lk-var">d</i> (<i class="lk-var">r</i>={r_val}): <strong id="cir-dv">{d_val:.1f}</strong>
    <input id="cir-d" class="lk-slider" type="range" min="2" max="14" step="0.5" value="{d_val:.1f}" aria-label="调整圆心距 d">
  </label>
  <button type="button" id="cir-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar">
  <span class="lk-kpi" id="cir-out">状态: d &lt; r 相交</span>
  <span class="lk-kpi" id="cir-kpi-chord">弦长 L = 10.6 · R²=d²+(L/2)²</span>
  <span class="lk-kpi">优劣弧互补: &alpha; + (180°-&alpha;) = 180°</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 600 450" role="img" aria-label="垂径定理圆周角与切线位置关系">
      <title>圆的垂径定理、圆周角与切线判定画布</title>
      <desc>展示垂径直角三角形、优弧劣弧圆周角互补及圆心距 d 与半径 r 比较</desc>
      {_defs_4layer("mct")}
      <rect width="600" height="450" rx="10" fill="var(--surface)" stroke="var(--border)"/>
      <rect width="600" height="450" rx="10" fill="url(#mct-dots)"/>
      <circle cx="230" cy="225" r="95" fill="url(#mct-g-acc)" opacity="0.28"/>
      <path d="M154,282 A95,95 0 0,0 306,282 Z" fill="url(#mct-g-info)" opacity="0.65"/>
      <polygon points="230,225 154,282 306,282" fill="url(#mct-g-info)" opacity="0.65"/>
      <circle cx="230" cy="225" r="95" fill="none" stroke="var(--text)" stroke-width="2.2"/>
      <g data-s="1">
        <circle cx="230" cy="225" r="4" fill="var(--text)"/>
        <text class="t lk-var lk-halo" x="214" y="220">O</text>
        <line x1="154" y1="282" x2="306" y2="282" stroke="var(--text)" stroke-width="2.2"/>
        <circle cx="154" cy="282" r="3.5" fill="var(--info)"/>
        <circle cx="306" cy="282" r="3.5" fill="var(--info)"/>
        <text class="t lk-var lk-halo" x="128" y="294" text-anchor="end">A</text>
        <text class="t lk-var lk-halo" x="332" y="298">B</text>
        <polygon points="154,282 230,130 306,282" fill="none" stroke="var(--info)" stroke-width="1.5" stroke-dasharray="4 3"/>
        <circle cx="230" cy="130" r="4" fill="var(--info)"/>
        <text class="ts lk-halo" x="230" y="118" text-anchor="middle">优弧角 α</text>
        <polygon points="154,282 230,320 306,282" fill="none" stroke="var(--accent)" stroke-width="1.5" stroke-dasharray="4 3"/>
        <circle cx="230" cy="320" r="4" fill="var(--accent)"/>
        <text class="ts lk-halo" x="230" y="340" text-anchor="middle">劣弧角 180°-α</text>
      </g>
      <g data-s="2">
        <line x1="230" y1="225" x2="230" y2="282" stroke="var(--accent)" stroke-dasharray="4 3" stroke-width="2"/>
        <rect x="230" y="272" width="10" height="10" fill="none" stroke="var(--accent)" stroke-width="1.4"/>
        <line x1="230" y1="225" x2="306" y2="282" stroke="var(--accent)" stroke-width="2" marker-end="url(#mct-ah-acc)"/>
        <text class="ve-el lk-var lk-halo" x="222" y="258" text-anchor="end">d<tspan dy="0.28em" font-size="0.72em">0</tspan></text>
        <text class="ve-el lk-var lk-halo" x="274" y="246">R</text>
      </g>
      <g data-s="3">
        <line id="cir-dline" x1="230" y1="225" x2="301" y2="225" stroke="var(--ok)" stroke-width="2" stroke-dasharray="4 3"/>
        <rect id="cir-rt" x="291" y="215" width="10" height="10" fill="none" stroke="var(--ok)" stroke-width="1.5" opacity="0"/>
        <circle id="cir-halo" cx="325" cy="225" r="18" fill="url(#mct-halo)" opacity="0"/>
        <line id="cir-tan" x1="301" y1="75" x2="301" y2="375" stroke="var(--accent)" stroke-width="2.4"/>
        <circle id="cir-p1" cx="301" cy="161" r="4.5" fill="var(--surface)" stroke="var(--accent)" stroke-width="2"/>
        <circle id="cir-p2" cx="301" cy="289" r="4.5" fill="var(--surface)" stroke="var(--accent)" stroke-width="2"/>
        <text id="cir-dlbl" class="ve-el lk-halo" x="265" y="204" text-anchor="middle">d=6.0</text>
        <text class="th lk-halo" x="455" y="54">d 与 r 比较判相切</text>
        <text class="ts lk-halo" x="455" y="404" text-anchor="middle">滑至 d=r 触发垂径直角锁</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>垂径定理构造 <i class="lk-var">R</i><sup>2</sup> = <i class="lk-var">d</i><sup>2</sup> + (<i class="lk-var">L</i>/2)<sup>2</sup>；同弦所对优劣弧圆周角互补。</figcaption>
  <ol class="ve-cap">
    <li>过圆心作弦的垂线平分弦与弧，构造直角三角形。</li>
    <li>已知圆上点证切线“连半径、证垂直”；未知点“作垂直、证等于 <i class="lk-var">r</i>”。</li>
    <li>同一条弦对两个圆周角 &alpha; 与 180° - &alpha;（优劣弧双解）。</li>
  </ol>
</figure>"""
    js = (
        "(function(){var sl=document.getElementById('cir-d'),dv=document.getElementById('cir-dv'),"
        "tan=document.getElementById('cir-tan'),dl=document.getElementById('cir-dline'),"
        "rt=document.getElementById('cir-rt'),hl=document.getElementById('cir-halo'),"
        "p1=document.getElementById('cir-p1'),p2=document.getElementById('cir-p2'),"
        "dlbl=document.getElementById('cir-dlbl'),kc=document.getElementById('cir-kpi-chord'),"
        "out=document.getElementById('cir-out'),btn=document.getElementById('cir-reset'),r=" + str(r_val) + ";"
        "function upd(){if(!sl)return;var raw=+sl.value;var d=Math.abs(raw-r)<=0.35?r:raw;"
        "if(dv)dv.textContent=d.toFixed(1);"
        "var pxPer=95/r,x=230+d*pxPer;"
        "if(tan){tan.setAttribute('x1',x.toFixed(1));tan.setAttribute('x2',x.toFixed(1));tan.setAttribute('stroke',d===r?'var(--ok)':(d<r?'var(--accent)':'var(--info)'));}"
        "if(dl){dl.setAttribute('x2',x.toFixed(1));}"
        "if(dlbl){dlbl.setAttribute('x',Math.min(282,(230+x)/2).toFixed(1));dlbl.setAttribute('y','204');dlbl.textContent='d='+d.toFixed(1);}"
        "if(rt){rt.setAttribute('x',(x-10).toFixed(1));rt.setAttribute('opacity',d===r?'1':'0.25');}"
        "if(hl){hl.setAttribute('cx',x.toFixed(1));hl.setAttribute('opacity',d===r?'1':'0');}"
        "if(d<=r){var dy=Math.sqrt(Math.max(0,95*95-(d*pxPer)*(d*pxPer)));"
        "if(p1){p1.setAttribute('cx',x.toFixed(1));p1.setAttribute('cy',(225-dy).toFixed(1));p1.setAttribute('opacity','1');}"
        "if(p2){p2.setAttribute('cx',x.toFixed(1));p2.setAttribute('cy',(225+dy).toFixed(1));p2.setAttribute('opacity',d===r?'0':'1');}"
        "var L=2*Math.sqrt(Math.max(0,r*r-d*d));"
        "if(kc)kc.textContent=d===r?'单切点 T (垂直半径 r)':'动弦长 L = '+L.toFixed(1);}"
        "else{if(p1)p1.setAttribute('opacity','0');if(p2)p2.setAttribute('opacity','0');"
        "if(kc)kc.textContent='无交点 · 外离距离 '+(d-r).toFixed(1);}"
        "var st=d<r?'d < r 相交':(d===r?'d = r 相切 (垂径直角锁)':'d > r 相离');"
        "if(out)out.textContent='状态: '+st;}"
        "if(sl){sl.addEventListener('input',upd);sl.addEventListener('change',upd);}"
        "if(btn)btn.addEventListener('click',function(){if(sl)sl.value='" + f"{d_val:.1f}" + "';upd();});upd();})();"
    )
    return _doc(
        register="blueprint",
        title="圆的垂径定理、圆周角双解与切线判定",
        subtitle="实时切换圆心距 d 与半径 r 关系，锁定垂径直角与优劣弧互补角",
        body_html=body,
        script_js=js,
    )


def _build_math_stat_prob_tree(params: dict[str, Any]) -> str:
    replace_flag = bool(params.get("with_replacement", False))
    n_balls = _safe_int(params.get("n", 4), 4, lo=3, hi=6)
    tot_init = n_balls * n_balls if replace_flag else n_balls * (n_balls - 1)
    body = f"""<section class="ctrl-bar">
  <label for="sp-rep"><input id="sp-rep" type="checkbox"{' checked' if replace_flag else ''} aria-label="切换放回抽样"> 放回抽样（勾选=放回，取消=不放回）</label>
  <label for="sp-n">总数 <i class="lk-var">n</i>: <strong id="sp-nv">{n_balls}</strong>
    <input id="sp-n" class="lk-slider" type="range" min="3" max="6" value="{n_balls}" aria-label="调整总球数">
  </label>
  <button type="button" id="sp-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar">
  <span class="lk-kpi" id="sp-out">等可能总数: {'n²' if replace_flag else 'n(n-1)'} = {tot_init}</span>
  <span class="lk-kpi" id="sp-kpi-iqr">IQR 稳定性随样本分布收窄</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="统计箱线图与概率列表格树状图">
      <title>统计四分位箱线图与放回/不放回概率矩阵</title>
      <desc>左联带抖动散点与四分位距 IQR 渐变箱线图，右联 n×n 矩阵网格动态灰化对角线</desc>
      {_defs_4layer("mspt")}
      <rect width="640" height="400" rx="10" fill="var(--surface)" stroke="var(--border)"/>
      <rect width="640" height="400" rx="10" fill="url(#mspt-dots)"/>
      <rect x="24" y="34" width="282" height="310" rx="8" fill="var(--bg)" fill-opacity="0.55" stroke="var(--border)"/>
      <rect x="322" y="34" width="294" height="310" rx="8" fill="var(--bg)" fill-opacity="0.55" stroke="var(--border)"/>
      <text class="th lk-halo" x="165" y="60" text-anchor="middle">有序样本散点与 IQR 箱线图</text>
      <text class="th lk-halo" x="469" y="60" text-anchor="middle">n×n 抽样结果矩阵</text>
      <g data-s="1">
        <line x1="52" y1="158" x2="278" y2="158" stroke="var(--text)" stroke-width="2"/>
        <line x1="52" y1="142" x2="52" y2="174" stroke="var(--text-2)" stroke-width="1.8"/>
        <line x1="278" y1="142" x2="278" y2="174" stroke="var(--text-2)" stroke-width="1.8"/>
        <rect id="sp-box" x="108" y="122" width="110" height="72" rx="4" fill="url(#mspt-g-acc)" stroke="var(--accent)" stroke-width="2.2"/>
        <line id="sp-med" x1="160" y1="122" x2="160" y2="194" stroke="var(--accent)" stroke-width="2.8"/>
        <g id="sp-pts"></g>
        <text class="ts lk-halo" x="108" y="214" text-anchor="middle">Q<tspan dy="0.28em" font-size="0.72em">1</tspan></text>
        <text class="ts lk-halo" x="160" y="214" text-anchor="middle">Q<tspan dy="0.28em" font-size="0.72em">2</tspan></text>
        <text class="ts lk-halo" x="218" y="214" text-anchor="middle">Q<tspan dy="0.28em" font-size="0.72em">3</tspan></text>
        <text class="ve-el lk-halo" id="sp-tot-svg" x="165" y="316" text-anchor="middle">样本总组合 = {tot_init}</text>
      </g>
      <g id="sp-grid" data-s="2"></g>
      <g data-s="3">
        <text class="th lk-halo" x="320" y="376" text-anchor="middle">方差越小越稳定 | 不放回删对角线</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>中位数与四分位数必须先排序；不放回抽样分母为 <i class="lk-var">n</i>(<i class="lk-var">n</i>-1)。</figcaption>
  <ol class="ve-cap">
    <li>求中位数、下四分位 <i class="lk-var">Q</i><sub>1</sub> 与上四分位 <i class="lk-var">Q</i><sub>3</sub> 须先从小到大排序。</li>
    <li>方差衡量波动大小：方差越小，数据散点越向箱体集中。</li>
    <li>放回抽样共 <i class="lk-var">n</i><sup>2</sup> 种等可能结果，不放回删去对角线共 <i class="lk-var">n</i>(<i class="lk-var">n</i>-1) 种。</li>
  </ol>
</figure>"""
    js = (
        "(function(){var cb=document.getElementById('sp-rep'),sl=document.getElementById('sp-n'),"
        "nv=document.getElementById('sp-nv'),out=document.getElementById('sp-out'),"
        "iqr=document.getElementById('sp-kpi-iqr'),grd=document.getElementById('sp-grid'),"
        "pts=document.getElementById('sp-pts'),box=document.getElementById('sp-box'),"
        "med=document.getElementById('sp-med'),ts=document.getElementById('sp-tot-svg'),"
        "btn=document.getElementById('sp-reset');"
        "var NS=(document.querySelector('svg')||{}).namespaceURI||'';"
        "function mk(t,at){var e=document.createElementNS(NS,t);for(var k in at)e.setAttribute(k,String(at[k]));return e;}"
        "function upd(){var n=sl?+sl.value:4,rep=cb&&cb.checked;if(nv)nv.textContent=String(n);"
        "var tot=rep?n*n:n*(n-1),bx=108-(n-3)*5,bw=72+n*14;"
        "if(box){box.setAttribute('x',String(bx));box.setAttribute('width',String(bw));"
        "if(med){med.setAttribute('x1',String(bx+bw*0.48));med.setAttribute('x2',String(bx+bw*0.48));}}"
        "if(pts){while(pts.firstChild)pts.removeChild(pts.firstChild);"
        "var cnt=n*3;for(var k=0;k<cnt;k++){var sx=62+(k/(cnt-1))*206,sy=246+((k*7)%5-2)*9;"
        "pts.appendChild(mk('circle',{cx:sx.toFixed(1),cy:sy.toFixed(1),r:3.2,fill:'var(--info)','fill-opacity':'0.72'}));}}"
        "if(ts)ts.textContent='样本总组合 = '+tot;"
        "if(iqr)iqr.textContent='IQR 跨度='+(bw/22).toFixed(1)+' · 离散度可控';"
        "if(grd){while(grd.firstChild)grd.removeChild(grd.firstChild);"
        "var sz=Math.min(34,Math.floor(196/n)),ox=469-(n*sz)/2,oy=86;"
        "for(var r=0;r<n;r++){for(var c=0;c<n;c++){var diag=(r===c&&!rep);"
        "grd.appendChild(mk('rect',{x:ox+c*sz,y:oy+r*sz,width:sz-4,height:sz-4,rx:4,"
        "fill:diag?'var(--risk)':'var(--info)','fill-opacity':diag?'0.16':'0.22',"
        "stroke:diag?'var(--risk)':'var(--info)','stroke-width':'1.4'}));"
        "if(diag){grd.appendChild(mk('line',{x1:ox+c*sz+4,y1:oy+r*sz+4,x2:ox+c*sz+sz-8,y2:oy+r*sz+sz-8,stroke:'var(--risk)','stroke-width':'1.6'}));}}}"
        "var lbl=mk('text',{x:469,y:316,'text-anchor':'middle','class':'ve-el lk-halo'});"
        "lbl.textContent=(rep?'放回 n² = ':'不放回 n(n-1) = ')+tot;grd.appendChild(lbl);}"
        "if(out)out.textContent='等可能总数: '+(rep?'n²':'n(n-1)')+' = '+tot;}"
        "[cb,sl].forEach(function(el){if(el){el.addEventListener('input',upd);el.addEventListener('change',upd);}});"
        "if(btn)btn.addEventListener('click',function(){if(cb)cb.checked="
        + ("true" if replace_flag else "false")
        + ";if(sl)sl.value='" + str(n_balls) + "';upd();});upd();})();"
    )
    return _doc(
        register="instrument",
        title="统计箱线图与放回/不放回概率树",
        subtitle="切换放回与不放回总结果数，理解中位数排序与方差稳定性",
        body_html=body,
        script_js=js,
    )


def _build_math_solid_net_view(params: dict[str, Any]) -> str:
    mode = _safe_str(params.get("mode"), "cube_net")
    if mode not in ("cube_net", "three_view"):
        mode = "cube_net"
    pattern = _safe_str(params.get("pattern"), "141")
    if pattern not in ("141", "231", "222", "33"):
        pattern = "141"
    view_focus = _safe_str(params.get("view"), "all")
    if view_focus not in ("all", "front", "left", "top"):
        view_focus = "all"
    seg_mode = _seg_group(
        "snv-mode",
        "切换展开图与三视图模式",
        [("cube_net", "正方体展开图"), ("three_view", "三视图对齐")],
        mode,
    )
    seg_pat = _seg_group(
        "snv-pat",
        "选择正方体展开型",
        [("141", "1-4-1型"), ("231", "2-3-1型"), ("222", "2-2-2型"), ("33", "3-3型")],
        pattern,
    )
    seg_view = _seg_group(
        "snv-view",
        "高亮观察视图方向",
        [("all", "三视图联立"), ("front", "主视"), ("left", "左视"), ("top", "俯视")],
        view_focus,
    )
    body = f"""<section class="ctrl-bar">
  {seg_mode}
  {seg_pat}
  {seg_view}
  <button type="button" id="snv-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <div class="lk-kpi"><span>展开构型</span><strong id="snv-k-p">{pattern} 型</strong></div>
  <div class="lk-kpi"><span>相对面判据</span><strong id="snv-k-r">隔一相对 · Z字两端</strong></div>
  <div class="lk-kpi"><span>投影规则</span><strong id="snv-k-v">长对正 · 高平齐 · 宽相等</strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="正方体展开图相对面与立体图形三视图">
      <title>立体展开图与三视图投影实验室</title>
      <desc>交互切换 1-4-1/2-3-1/2-2-2/3-3 展开图相对面配对与主视左视俯视投影</desc>
      {_defs_4layer("snv")}
      <rect x="0" y="0" width="640" height="400" fill="url(#snv-dots)"></rect>
      <g id="snv-g-net" data-s="1">
        <text class="th" x="180" y="42" text-anchor="middle">正方体平面展开图 (同色相对)</text>
        <g id="snv-cells"></g>
        <rect x="372" y="88" width="212" height="196" rx="10" fill="var(--surface)" stroke="var(--border-bright)" stroke-width="1.6"/>
        <text class="th" x="478" y="116" text-anchor="middle">相对面配对核验</text>
        <text class="ts lk-halo" id="snv-pair1" x="478" y="156" text-anchor="middle">上 ↔ 下 (隔一相对)</text>
        <text class="ts lk-halo" id="snv-pair2" x="478" y="192" text-anchor="middle">前 ↔ 后 (隔一相对)</text>
        <text class="ts lk-halo" id="snv-pair3" x="478" y="228" text-anchor="middle">左 ↔ 右 (Z字两端)</text>
        <text class="ve-el lk-halo" id="snv-rule" x="478" y="264" text-anchor="middle">禁止出现“田/凹/7”字型</text>
      </g>
      <g id="snv-g-views" style="display:none" data-s="2">
        <g id="snv-v-front">
          <rect x="92" y="76" width="128" height="112" rx="4" fill="var(--surface)" stroke="var(--text)" stroke-width="2"></rect>
          <path d="M92 132 H220 M156 76 V188" stroke="var(--info)" stroke-width="1.8"></path>
          <text class="th" x="156" y="212" text-anchor="middle">主视图 (长×高)</text>
        </g>
        <g id="snv-v-left">
          <rect x="278" y="76" width="112" height="112" rx="4" fill="var(--surface)" stroke="var(--text)" stroke-width="2"></rect>
          <path d="M278 132 H390" stroke="var(--accent)" stroke-width="1.8"></path>
          <text class="th" x="334" y="212" text-anchor="middle">左视图 (宽×高)</text>
        </g>
        <g id="snv-v-top">
          <rect x="92" y="236" width="128" height="100" rx="4" fill="var(--surface)" stroke="var(--text)" stroke-width="2"></rect>
          <path d="M156 236 V336" stroke="var(--ok)" stroke-width="1.8"></path>
          <text class="th" x="156" y="362" text-anchor="middle">俯视图 (长×宽)</text>
        </g>
        <line x1="220" y1="132" x2="278" y2="132" stroke="var(--border-bright)" stroke-dasharray="4 3" stroke-width="1.4"/>
        <line x1="156" y1="188" x2="156" y2="236" stroke="var(--border-bright)" stroke-dasharray="4 3" stroke-width="1.4"/>
        <rect x="424" y="96" width="176" height="196" rx="10" fill="var(--surface)" stroke="var(--border-bright)" stroke-width="1.6"/>
        <text class="th" x="512" y="128" text-anchor="middle">三视图口诀</text>
        <text class="ts" x="512" y="166" text-anchor="middle">主俯 长对正</text>
        <text class="ts" x="512" y="200" text-anchor="middle">主左 高平齐</text>
        <text class="ts" x="512" y="234" text-anchor="middle">俯左 宽相等</text>
        <text class="ve-el" x="512" y="270" text-anchor="middle">可见实线 / 遮挡虚线</text>
      </g>
      <text class="th" id="snv-foot" x="320" y="384" text-anchor="middle">隔一相对 · Z字两端</text>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>正方体共有 11 种有效展开图（1-4-1 六种、2-3-1 三种、2-2-2 一种、3-3 一种），任一对相对面在展开图中隔一格或位于 Z 字两端。</figcaption>
  <ol class="ve-cap">
    <li>“隔一相对”指同一直线上的三格中，第 1 格与第 3 格折叠后必定相对。</li>
    <li>“Z 字两端”指跨行拐弯呈 Z 形分布的两端面折叠后互为对面。</li>
    <li>三视图遵循“长对正、高平齐、宽相等”，被遮挡的棱线须画虚线。</li>
  </ol>
</figure>"""
    js = (
        "(function(){var sm=document.getElementById('snv-mode'),sp=document.getElementById('snv-pat'),sv=document.getElementById('snv-view'),"
        "gn=document.getElementById('snv-g-net'),gv=document.getElementById('snv-g-views'),cells=document.getElementById('snv-cells'),"
        "kp=document.getElementById('snv-k-p'),kr=document.getElementById('snv-k-r'),kv=document.getElementById('snv-k-v'),"
        "p1=document.getElementById('snv-pair1'),p2=document.getElementById('snv-pair2'),p3=document.getElementById('snv-pair3'),"
        "vf=document.getElementById('snv-v-front'),vl=document.getElementById('snv-v-left'),vt=document.getElementById('snv-v-top'),"
        "ft=document.getElementById('snv-foot'),btn=document.getElementById('snv-reset');"
        "var md=" + _js_str(mode) + ",pt=" + _js_str(pattern) + ",vw=" + _js_str(view_focus) + ";"
        "var PATS={"
        "'141':[[1,0,'上','acc'],[0,1,'左','ok'],[1,1,'前','info'],[2,1,'右','ok'],[3,1,'后','info'],[1,2,'下','acc']],"
        "'231':[[0,0,'左','ok'],[1,0,'上','acc'],[1,1,'前','info'],[2,1,'右','ok'],[3,1,'后','info'],[2,2,'下','acc']],"
        "'222':[[0,0,'左','ok'],[1,0,'上','acc'],[1,1,'前','info'],[2,1,'右','ok'],[2,2,'后','info'],[3,2,'下','acc']],"
        "'33':[[0,0,'左','ok'],[1,0,'上','acc'],[2,0,'前','info'],[2,1,'下','acc'],[3,1,'右','ok'],[4,1,'后','info']]};"
        "var NS=(document.querySelector('svg')||{}).namespaceURI||'';"
        "function syncGrp(el,val){if(!el)return;el.querySelectorAll('button').forEach(function(b){b.setAttribute('aria-pressed',b.getAttribute('data-val')===val?'true':'false');});}"
        "function upd(){if(gn)gn.style.display=md==='cube_net'?'inline':'none';if(gv)gv.style.display=md==='three_view'?'inline':'none';"
        "if(kp)kp.textContent=pt+' 型';if(kr)kr.textContent=md==='cube_net'?'隔一相对 · Z字两端':'主视×左视×俯视';"
        "if(kv)kv.textContent=vw==='all'?'长对正 · 高平齐 · 宽相等':('聚焦: '+vw);"
        "if(cells){while(cells.firstChild)cells.removeChild(cells.firstChild);var arr=PATS[pt]||PATS['141'];var sz=48,ox=64,oy=102;"
        "var cols={'acc':'url(#snv-g-acc)','info':'url(#snv-g-info)','ok':'url(#snv-g-ok)'};"
        "var strk={'acc':'var(--accent)','info':'var(--info)','ok':'var(--ok)'};"
        "for(var i=0;i<arr.length;i++){var item=arr[i],rx=ox+item[0]*sz,ry=oy+item[1]*sz;"
        "var r=document.createElementNS(NS,'rect');r.setAttribute('x',String(rx));r.setAttribute('y',String(ry));"
        "r.setAttribute('width',String(sz));r.setAttribute('height',String(sz));r.setAttribute('rx','4');"
        "r.setAttribute('fill',cols[item[3]]||'var(--surface)');r.setAttribute('stroke',strk[item[3]]||'var(--text)');r.setAttribute('stroke-width','2');"
        "var tx=document.createElementNS(NS,'text');tx.setAttribute('x',String(rx+sz/2));tx.setAttribute('y',String(ry+sz/2+5));"
        "tx.setAttribute('text-anchor','middle');tx.setAttribute('class','th');tx.style.fill='var(--text)';tx.textContent=item[2];"
        "cells.appendChild(r);cells.appendChild(tx);}}"
        "var vmap={front:vf,left:vl,top:vt};"
        "for(var k in vmap){var g=vmap[k];if(g){var rc=g.querySelector('rect');var on=(vw==='all'||vw===k);"
        "if(rc){rc.setAttribute('stroke',on&&vw!=='all'?'var(--accent)':'var(--text)');rc.setAttribute('stroke-width',on&&vw!=='all'?'3':'2');rc.setAttribute('opacity',on?'1':'0.35');}}}"
        "if(p1)p1.textContent='上 ↔ 下 (同色隔一/Z字两端)';if(p2)p2.textContent='前 ↔ 后 (隔一相对)';if(p3)p3.textContent='左 ↔ 右 ('+pt+' 相对)';"
        "if(ft)ft.textContent=md==='cube_net'?(pt+' 型: 同色面折叠相对'):'长对正 · 高平齐 · 宽相等';}"
        "function wire(el,setFn){if(!el)return;el.addEventListener('click',function(e){var b=e.target.closest('button');if(!b)return;setFn(b.getAttribute('data-val')||'');syncGrp(sm,md);syncGrp(sp,pt);syncGrp(sv,vw);upd();});}"
        "wire(sm,function(v){if(v)md=v;});wire(sp,function(v){if(v)pt=v;});wire(sv,function(v){if(v)vw=v;});"
        "if(btn)btn.addEventListener('click',function(){md=" + _js_str(mode) + ";pt=" + _js_str(pattern) + ";vw=" + _js_str(view_focus) + ";syncGrp(sm,md);syncGrp(sp,pt);syncGrp(sv,vw);upd();});"
        "syncGrp(sm,md);syncGrp(sp,pt);syncGrp(sv,vw);upd();})();"
    )
    return _doc(
        register="blueprint",
        title="正方体平面展开图与三视图对齐实验室",
        subtitle="专项拆解 1-4-1/2-3-1/2-2-2/3-3 展开相对面与长对正高平齐宽相等投影",
        body_html=body,
        script_js=js,
    )
