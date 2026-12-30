"""Junior High Math Kit v2 interactive templates with lazy geometry builders."""

from __future__ import annotations

from functools import cache
import json
from pathlib import Path
from typing import Any

from ..shell import (
    _defs_4layer,
    _doc,
    _parse_flag,
    _safe_float,
    _safe_int,
    _safe_str,
    _seg_group,
)


@cache
def _kit_english(subject: str) -> dict[str, Any]:
    """Use authored labels from the packaged math subjects, independent of user parameters."""
    path = Path(__file__).resolve().parents[2] / "subjects" / subject / "kit_en.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _math_script(template_id: str, script: str) -> str:
    """Localize the current figure before its first draw and retain live readout labels."""
    subject = "h_math" if template_id.startswith("hmath_") else "j_math"
    book = _kit_english(subject)
    view = book["templates"][template_id]
    payload = {**view, "texts": {**book["common"], **view["texts"]}, "zoom": book["zoom"]}
    values = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    return (
        """(function(){
var en=null;
if (document.documentElement && document.documentElement.lang === 'en') {
  var copy = """
        + values
        + """;
  en=copy.terms;
  function apply(group, update) {
    Object.keys(group).forEach(function(selector) {
      document.querySelectorAll(selector).forEach(function(node, index) {
        var values=group[selector];
        var text=Array.isArray(values)?values[index]:values;
        if (text) update(node,text);
      });
    });
  }
  apply({'.ctrl-bar label':copy.labels},function(label,text){
    Array.from(label.childNodes).forEach(function(child) {
      if (child.nodeType===3 || (child.nodeType===1 && child.matches('i,sub,sup'))) child.remove();
    });
    if (label.querySelector('input[type=checkbox]')) label.append(' '+text);
    else label.prepend(text+' ');
  });
  apply(copy.texts, function(node,text) {
    var number=node.querySelector('.fig-n');
    node.textContent=text;
    if (number) node.prepend(number);
  });
  apply(copy.aria, function(node,text) { node.setAttribute('aria-label',text); });
  document.querySelectorAll('[data-go=reset]').forEach(function(button) {
    button.setAttribute('aria-label',button.textContent);
  });
  // The shared shell attaches the zoom control after the lab starts.
  document.addEventListener('DOMContentLoaded',function() {
    document.querySelectorAll('.lk-zoom').forEach(function(button) {
      var frame=document.getElementById(button.getAttribute('aria-controls'));
      function translateZoom() {
        var open=button.getAttribute('aria-pressed')==='true';
        button.textContent=open?copy.zoom.close:copy.zoom.open;
        if(open && frame && !frame.querySelector('[data-zoom-view]')) {
          frame.setAttribute('aria-label',copy.zoom.region);
        }
      }
      translateZoom();
      new MutationObserver(translateZoom).observe(button,{attributes:true,attributeFilter:['aria-pressed']});
    });
  },{once:true});
}
"""
        + script
        + "\n})();"
    )


def _build_math_geom_svg(params: dict[str, Any]) -> str:
    mode = _safe_str(params.get("mode"), "projection")
    if mode not in ("pythagoras", "similarity", "projection", "trig"):
        mode = "projection"
    angle_deg = _safe_int(params.get("angle", 45), 45, lo=25, hi=65)
    scale_k = _safe_int(
        round(_safe_float(params.get("k", 1.5), 1.5, lo=0.5, hi=2.0) * 10), 15, lo=5, hi=20
    )
    seg_mode = _seg_group(
        "geom-mode",
        "切换直角与相似几何模式",
        [
            ("pythagoras", "勾股弦图"),
            ("similarity", "相似放缩"),
            ("projection", "斜边射影"),
            ("trig", "锐角三角比"),
        ],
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
  <span class="lk-kpi" id="geom-trig">∠A={angle_deg}°</span>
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
          <text class="t lk-var lk-halo" id="geom-lbl-d" x="215" y="308" text-anchor="middle">D</text>
        <text class="ts lk-var lk-halo" id="geom-h-lbl" x="226" y="230">h</text>
        </g>
        <g id="geom-sim-grp">
          <polygon id="geom-tri2" points="415,295 575,295 495,215" fill="url(#mgs-g-acc)" stroke="var(--accent)" stroke-width="2.2"/>
          <text class="ve-el lk-halo" id="geom-sim-t" x="495" y="324" text-anchor="middle">相似 k=1.5</text>
        </g>
      </g>
      <g data-s="3" class="ve-vals">
        <text class="th lk-halo" id="geom-step-txt" x="320" y="374" text-anchor="middle">CD<tspan dy="-0.40em" font-size="0.72em">2</tspan><tspan dy="0.29em">=AD·DB 相似比 k 面积比 k</tspan><tspan dy="-0.40em" font-size="0.72em">2</tspan></text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span><span class="ve-ref" data-ref="alt">直角三角形斜边上的高</span>把原三角形分为两个相似的直角三角形。</figcaption>
  <ol class="ve-cap">
    <li>∠<i>C</i> 为直角，∠<i>A</i>=&theta;。对边 <i>BC</i>=<i>a</i>，邻边 <i>AC</i>=<i>b</i>，斜边 <i>AB</i>=<i>c</i>。从 <i>C</i> 向斜边作垂线，垂足为 <i>D</i>。</li>
    <li>相似放缩时，右图与左图的对应边长之比为 <i>k</i>，面积之比为 <i>k</i><sup>2</sup>。</li>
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
        "smt=document.getElementById('geom-sim-t'),btn=document.getElementById('geom-reset'),mv='"
        + mode
        + "';"
        "function upd(){var a=r?+r.value:45,k=kv?(+kv.value)/10:1.5;"
        "if(av)av.textContent=a+'°';if(kvt)kvt.textContent=k.toFixed(1);"
        "var rad=a*Math.PI/180,isPyth=(mv==='pythagoras');"
        "var c=isPyth?128:(mv==='projection'?360:160),ax=isPyth?256:(mv==='projection'?140:66),ay=isPyth?206:290,bx=ax+c,by=ay;"
        "var cx=ax+c*Math.cos(rad)*Math.cos(rad),cy=ay-c*Math.sin(rad)*Math.cos(rad);"
        "if(tri)tri.setAttribute('points',ax+','+ay+' '+bx+','+by+' '+cx.toFixed(1)+','+cy.toFixed(1));"
        "if(la){la.setAttribute('x',String(ax-16));la.setAttribute('y',String(ay+(isPyth?16:18)));}"
        "if(lb){lb.setAttribute('x',String(bx+6));lb.setAttribute('y',String(by+(isPyth?16:18)));}"
        "if(alt){alt.setAttribute('d','M'+cx.toFixed(1)+' '+cy.toFixed(1)+' L'+cx.toFixed(1)+' '+ay);alt.style.display=isPyth?'none':'inline';}"
        "if(rt){rt.setAttribute('x',cx.toFixed(1));rt.setAttribute('y',String(ay-14));rt.style.display=isPyth?'none':'inline';}"
        "var foot=document.getElementById('geom-lbl-d');foot.style.display=isPyth?'none':'inline';foot.setAttribute('x',cx.toFixed(1));if(lc&&!isPyth){lc.setAttribute('x',cx.toFixed(1));lc.setAttribute('y',(cy-12).toFixed(1));}"
        "if(hl){hl.setAttribute('x',(cx+10).toFixed(1));hl.setAttribute('y',((cy+ay)/2).toFixed(1));hl.style.display=isPyth?'none':'inline';}"
        "if(arc){var ar=isPyth?23:26,px=ax+ar*Math.cos(rad),py=ay-ar*Math.sin(rad);"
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
        "if(tri2){var sc=k,ox=276,oy=290,b2x=ox+c*sc,c2x=ox+(cx-ax)*sc,c2y=oy-(ay-cy)*sc;"
        "tri2.setAttribute('points',ox+','+oy+' '+b2x.toFixed(1)+','+oy+' '+c2x.toFixed(1)+','+c2y.toFixed(1));"
        "if(smt){smt.setAttribute('x',((ox+b2x)/2).toFixed(1));smt.setAttribute('y',String(oy+28));"
        "smt.textContent=mv==='similarity'?'面积比 k²='+(k*k).toFixed(2):'k='+k.toFixed(1)+' 锐角='+a+'°';}}"
        "var s=Math.sin(rad),cs=Math.cos(rad),tn=Math.tan(rad);"
        "if(rel)rel.textContent=mv==='pythagoras'?'勾股定理: a²+b²=c²':(mv==='similarity'?'相似比 k='+k.toFixed(1)+' | 面积比 k²='+(k*k).toFixed(2):(mv==='trig'?'sinθ≈'+s.toFixed(2)+' | cosθ≈'+cs.toFixed(2):'射影定理: h²=AD·DB'));"
        "if(tr)tr.textContent='∠A='+a+'° | tanθ≈'+tn.toFixed(3);"
        "if(st){st.textContent=mv==='pythagoras'?'勾股弦图 a²+b²=c²':"
        "(mv==='similarity'?'相似面积比 k²='+(k*k).toFixed(2):(mv==='trig'?'sin=对/斜 cos=邻/斜':'CD²=AD·DB 射影定理'));}}"
        "if(m){var btns=m.querySelectorAll('button');for(var i=0;i<btns.length;i++){(function(bt){bt.addEventListener('click',function(){mv=bt.getAttribute('data-val')||bt.value;for(var j=0;j<btns.length;j++){btns[j].setAttribute('aria-pressed',btns[j]===bt?'true':'false');}upd();});})(btns[i]);}}"
        "[r,kv].forEach(function(el){if(el){el.addEventListener('input',upd);el.addEventListener('change',upd);}});"
        "if(btn)btn.addEventListener('click',function(){mv='"
        + mode
        + "';if(r)r.value='"
        + str(angle_deg)
        + "';if(kv)kv.value='"
        + str(scale_k)
        + "';"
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
    x_val = round(_safe_float(params.get("x", 1), 1.0, lo=-8.0, hi=8.0), 1) or 0.0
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
    py = 350 - 4.5 * d_init
    # Separate coincident and neighbouring labels even when the plot scales down.
    inset = (6 if ax <= bx else -6) if abs(ax - bx) < 72 else 0
    anchor_a = ("end" if inset > 0 else "start") if inset else "middle"
    anchor_b = ("start" if inset > 0 else "end") if inset else "middle"
    narrow = """<style>
@media(max-width:520px){
  .frame:not(.lk-expanded) .ve-svg text{font-size:22px}
  .frame:not(.lk-expanded) .ve-svg .nl-tick{font-size:20px}
}
</style>"""
    seg_bar = _seg_group(
        "nl-mode",
        "切换绝对值或不等式组模式",
        [("abs", "绝对值距离和"), ("ineq", "不等式组交集")],
        mode,
    )
    ticks = "".join(
        f'<line x1="{320 + t * 30}" y1="123" x2="{320 + t * 30}" y2="133" stroke="var(--border-bright)" stroke-width="1.2"/>'
        + (
            f'<text class="ts nl-tick" x="{320 + t * 30}" y="158" text-anchor="middle">{t}</text>'
            if t % 2 == 0
            else ""
        )
        for t in range(-8, 9)
    )
    body = f"""<section class="ctrl-bar">
  {seg_bar}
  <label for="nl-x">动点 <i class="lk-var">x</i>: <strong id="nl-xv">{x_val:.1f}</strong>
    <input id="nl-x" class="lk-slider" type="range" min="-8" max="8" step="0.1" value="{x_val:.1f}" aria-label="拖动数轴点">
  </label>
  <button type="button" id="nl-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar">
  <span class="lk-kpi" id="nl-out">|x-a|+|x-b| = {d_init:.1f}</span>
  <span class="lk-kpi" id="nl-kpi-seg">|x-a|={abs(x_val - a_val):.1f} · |x-b|={abs(x_val - b_val):.1f}</span>
  <span class="lk-kpi" id="nl-kpi-min">最小距离和 = {d_min:.1f}</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="数轴绝对值距离与不等式交集">
      <title>数轴上的距离与区间</title>
      <desc>同步展示数轴两点距离与 y=|x-a|+|x-b| 折线的最低处及不等式组交集</desc>
      {_defs_4layer("mna")}
      <rect width="640" height="400" rx="10" fill="var(--surface)" stroke="var(--border)"/>
      <rect width="640" height="400" rx="10" fill="url(#mna-dots)"/>
      <text class="ts" id="nl-head" x="30" y="28">距离和与区间交集</text>
      <rect id="nl-ineq-band" x="{min(ax, bx)}" y="114" width="{abs(bx - ax)}" height="28" rx="4" fill="url(#mna-g-ok)" stroke="var(--ok)" stroke-width="1.2" opacity="0"/>
      <line x1="60" y1="128" x2="585" y2="128" stroke="var(--text)" stroke-width="2" marker-end="url(#mna-ah-txt)"/>
      {ticks}
      <g data-s="1">
        <circle id="nl-a-dot" cx="{ax}" cy="128" r="5.5" fill="var(--surface)" stroke="var(--info)" stroke-width="2.2"/>
        <text class="t lk-var lk-halo" id="nl-a-lbl" x="{ax - inset}" y="188" text-anchor="{anchor_a}">a={a_val}</text>
        <circle id="nl-b-dot" cx="{bx}" cy="128" r="5.5" fill="var(--info)" stroke="var(--info)" stroke-width="2.2"/>
        <text class="t lk-var lk-halo" id="nl-b-lbl" x="{bx + inset}" y="188" text-anchor="{anchor_b}">b={b_val}</text>
      </g>
      <g data-s="2">
        <line id="nl-seg1" x1="{ax}" y1="100" x2="{px}" y2="100" stroke="var(--accent)" stroke-width="2.6" marker-end="url(#mna-ah-acc)"/>
        <line id="nl-seg2" x1="{bx}" y1="68" x2="{px}" y2="68" stroke="var(--info)" stroke-width="2.6" marker-end="url(#mna-ah-info)"/>
        <circle id="nl-end1" cx="{ax}" cy="100" r="5" fill="var(--surface)" stroke="var(--accent)" stroke-width="2.5" opacity="0"/>
        <circle id="nl-end2" cx="{bx}" cy="68" r="5" fill="var(--info)" stroke="var(--info)" stroke-width="2.5" opacity="0"/>
        <text id="nl-seg1-lbl" class="ts lk-halo" x="{(ax + px) / 2:.1f}" y="92" text-anchor="middle">|x-a|</text>
        <text id="nl-seg2-lbl" class="ts lk-halo" x="{(bx + px) / 2:.1f}" y="60" text-anchor="middle">|x-b|</text>
      </g>
      <g data-s="3">
        <rect id="mna-flat-band" x="{min(ax, bx)}" y="214" width="{abs(bx - ax)}" height="146" fill="url(#mna-g-acc)" opacity="0.75"/>
        <line x1="60" y1="350" x2="585" y2="350" stroke="var(--border-bright)" stroke-width="1.4" marker-end="url(#mna-ah-txt)"/>
        <line x1="320" y1="356" x2="320" y2="214" stroke="var(--border-bright)" stroke-width="1.2" stroke-dasharray="3 3"/>
        <polygon id="mna-varea" points="" fill="url(#mna-g-info)" opacity="0.65"/>
        <polyline id="mna-vcurve" points="" fill="none" stroke="var(--accent)" stroke-width="2.4" stroke-linejoin="round"/>
        <line id="mna-drop" x1="{px}" y1="128" x2="{px}" y2="{py}" stroke="var(--accent)" stroke-width="1.4" stroke-dasharray="4 3"/>
        <circle id="nl-pt-halo" cx="{px}" cy="128" r="16" fill="url(#mna-halo)"/>
        <circle id="nl-pt" cx="{px}" cy="128" r="6.5" fill="var(--surface)" stroke="var(--accent)" stroke-width="2.5"/>
        <circle id="mna-vpt" cx="{px}" cy="{py}" r="5.5" fill="var(--accent)" stroke="var(--surface)" stroke-width="2"/>
        <text class="th lk-halo" id="mna-formula" x="484" y="28" text-anchor="middle">y = |x-a| + |x-b|</text>
        <text id="mna-ineq-txt" class="ts lk-halo" x="320" y="378" text-anchor="middle">距离和的最小值为 |b−a|</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>移动 <i class="lk-var">x</i>，从折线上读出距离和。切换到不等式，观察两条射线在哪一段重叠。</figcaption>
  <ol class="ve-cap">
    <li>标出两个定点 <i class="lk-var">a</i>={a_val} 与 <i class="lk-var">b</i>={b_val}；不等式组为 <i>x</i>&gt;<i>a</i> 且 <i>x</i>≤<i>b</i>。当 <i>a</i>≥<i>b</i> 时无解。</li>
    <li>绝对值 |<i class="lk-var">x</i> - <i class="lk-var">a</i>| 表示 <i class="lk-var">x</i> 到 <i class="lk-var">a</i> 的非负距离，两段的长度随 <i class="lk-var">x</i> 变化。切换到不等式时，空心点表示不含端点，实心点表示包含端点。</li>
    <li>当 <i class="lk-var">x</i> 落入 [min(<i class="lk-var">a</i>,<i class="lk-var">b</i>), max(<i class="lk-var">a</i>,<i class="lk-var">b</i>)] 时，距离和恒为 |<i class="lk-var">b</i> - <i class="lk-var">a</i>|。当两定点重合时，只在该点取到最小值。</li>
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
        "var lo=Math.min(a,b),hi=Math.max(a,b),ax=320+a*30,bx=320+b*30,curX=" + str(x_val) + ";"
        "function vy(x){var d=Math.abs(x-a)+Math.abs(x-b);return 350-4.5*d;}"
        "function buildV(){var pts=[],ap=['80,350'];"
        "for(var xv0=-8;xv0<=8;xv0+=0.5){var px0=320+xv0*30,py0=vy(xv0);pts.push(px0.toFixed(1)+','+py0.toFixed(1));ap.push(px0.toFixed(1)+','+py0.toFixed(1));}"
        "ap.push('560,350');if(vc)vc.setAttribute('points',pts.join(' '));if(va)va.setAttribute('points',ap.join(' '));}"
        "function draw(x,target){"
        "var dx=x,ineq=mode==='ineq',inside=target>a&&target<=b;"
        "if(xv)xv.textContent=target.toFixed(1);"
        "var cx=320+dx*30,py=vy(dx),d1=Math.abs(target-a),d2=Math.abs(target-b),tot=d1+d2,inBand=(target>=lo&&target<=hi);"
        "pt.setAttribute('cy',ineq?'114':'128');pth.setAttribute('cy',ineq?'114':'128');dr.setAttribute('y1',ineq?'114':'128');if(pt)pt.setAttribute('cx',cx.toFixed(1));"
        "if(pth){pth.setAttribute('cx',cx.toFixed(1));pth.setAttribute('opacity',(ineq?inside:inBand)?'1':'0.35');}"
        "var right=ineq?572:cx,left=ineq?68:cx;"
        "s1.setAttribute('x2',right.toFixed(1));s2.setAttribute('x2',left.toFixed(1));"
        "s1.setAttribute('marker-end',ineq?'url(#mna-ah-acc)':'none');"
        "s2.setAttribute('marker-end',ineq?'url(#mna-ah-info)':'none');"
        "document.getElementById('nl-end1').setAttribute('opacity',ineq?'1':'0');"
        "document.getElementById('nl-end2').setAttribute('opacity',ineq?'1':'0');"
        "s1l.setAttribute('x',((ax+right)/2).toFixed(1));s1l.textContent=ineq?'x > '+a:'|x-a|='+d1.toFixed(1);"
        "s2l.setAttribute('x',((bx+left)/2).toFixed(1));s2l.textContent=ineq?'x ≤ '+b:'|x-b|='+d2.toFixed(1);"
        "if(dr){dr.setAttribute('x1',cx.toFixed(1));dr.setAttribute('x2',cx.toFixed(1));dr.setAttribute('y2',py.toFixed(1));}"
        "if(vp){vp.setAttribute('cx',cx.toFixed(1));vp.setAttribute('cy',py.toFixed(1));}"
        "if(ib)ib.setAttribute('opacity',ineq&&a<b?'0.95':'0');"
        "if(fb)fb.setAttribute('opacity',ineq?'0':(inBand?'0.95':'0.45'));ad.style.display=bd.style.display=ineq&&a>=b?'none':'inline';"
        "if(ad)ad.setAttribute('fill',mode==='ineq'?'var(--surface)':'var(--info)');"
        "if(bd)bd.setAttribute('fill',mode==='ineq'?'var(--ok)':'var(--info)');"
        "if(it)it.textContent=ineq?(a>=b?(en?en.empty:'a≥b，没有公共解'):(inside?(en?en.inside:'满足 a < x ≤ b'):(en?en.outside:'不满足 a < x ≤ b'))):"
        "(inBand?(en?en.minimum:'距离和达到最小值 |b−a|'):(en?en.approach:'点移向最近的端点时，距离和减小'));"
        "if(out)out.textContent='|x-a|+|x-b| = '+tot.toFixed(1);"
        "if(ks)ks.textContent='|x-a|='+d1.toFixed(1)+' · |x-b|='+d2.toFixed(1);"
        "if(km)km.textContent=ineq?(a>=b?(en?en.none:'交集为空集'):(en?en.solution:'解集为')+' ('+a+', '+b+']'):(en?en.sum:'最小距离和')+' = '+(hi-lo).toFixed(1);}"
        "function upd(){if(sl)draw(+sl.value,+sl.value);}"
        "if(seg){var btns=seg.querySelectorAll('button');for(var i=0;i<btns.length;i++){(function(bt){bt.addEventListener('click',function(){mode=bt.getAttribute('data-val')||bt.value;for(var j=0;j<btns.length;j++){btns[j].setAttribute('aria-pressed',btns[j]===bt?'true':'false');}upd();});})(btns[i]);}}"
        "if(sl){sl.addEventListener('input',upd);sl.addEventListener('change',upd);}"
        "if(btn)btn.addEventListener('click',function(){mode='"
        + mode
        + "';if(sl)sl.value=sl.defaultValue;"
        "if(seg){var btns=seg.querySelectorAll('button');for(var j=0;j<btns.length;j++){btns[j].setAttribute('aria-pressed',btns[j].getAttribute('data-val')===mode?'true':'false');}}upd();});"
        "buildV();curX=sl?+sl.value:" + str(x_val) + ";draw(curX,curX);})();"
    )
    return _doc(
        register="instrument",
        title="数轴上的距离与区间",
        subtitle="在数轴上比较距离和与不等式组的解集",
        body_html=narrow + body,
        script_js=_math_script("math_numline_abs_v1", js),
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
<div class="lk-kpi-bar"><span class="lk-kpi" id="fn-out">参数 {k_val:.1f}</span></div>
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
  <figcaption><span class="fig-n"></span>改变首项系数，观察直线的斜率、抛物线的开口或反比例函数所在的象限。系数为零时要重新判断函数类型。</figcaption>
  <ol class="ve-cap">
    <li>点坐标到 <i class="lk-var">x</i> 轴距离为 |<i class="lk-var">y</i>|，到 <i class="lk-var">y</i> 轴距离为 |<i class="lk-var">x</i>|。</li>
    <li>二次函数在闭区间 [<i class="lk-var">m</i>, <i class="lk-var">n</i>] 上求最值时比较两端点的函数值。若顶点的横坐标在区间内，还要比较顶点的函数值。</li>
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
        "function px(x){return 320+x*25;}function py(y){return 200-y*25;}"
        "function clipSeg(x0,y0,x1,y1){var xmin=54,xmax=586,ymin=30,ymax=364;"
        "function code(x,y){var c=0;if(x<xmin)c|=1;else if(x>xmax)c|=2;if(y<ymin)c|=4;else if(y>ymax)c|=8;return c;}"
        "var c0=code(x0,y0),c1=code(x1,y1);while(true){if(!(c0|c1))return [x0,y0,x1,y1];if(c0&c1)return null;"
        "var co=c0?c0:c1,nx=0,ny=0;if(co&8){nx=x0+(x1-x0)*(ymax-y0)/(y1-y0);ny=ymax;}else if(co&4){nx=x0+(x1-x0)*(ymin-y0)/(y1-y0);ny=ymin;}else if(co&2){ny=y0+(y1-y0)*(xmax-x0)/(x1-x0);nx=xmax;}else{ny=y0+(y1-y0)*(xmin-x0)/(x1-x0);nx=xmin;}"
        "if(co===c0){x0=nx;y0=ny;c0=code(x0,y0);}else{x1=nx;y1=ny;c1=code(x1,y1);}}}"
        "function upd(){var v=k?(+k.value)/10:2.0;if(kv)kv.textContent=v.toFixed(1);"
        "pt.setAttribute('fill','var(--accent)');pt.setAttribute('stroke','var(--surface)');hl.style.display='inline';if(c2)c2.style.display='none';if(rc)rc.style.display='none';"
        "if(md==='coord'){var cx=px(v),cy=py(2.0);if(c1)c1.setAttribute('d','M320 '+cy.toFixed(1)+' L'+cx.toFixed(1)+' '+cy.toFixed(1));"
        "if(rc){rc.style.display='inline';rc.setAttribute('x',String(Math.min(320,cx)));rc.setAttribute('y',String(Math.min(200,cy)));"
        "rc.setAttribute('width',String(Math.abs(cx-320)));rc.setAttribute('height',String(Math.abs(200-cy)));}"
        "if(pt){pt.setAttribute('cx',cx.toFixed(1));pt.setAttribute('cy',cy.toFixed(1));}"
        "if(hl){hl.setAttribute('cx',cx.toFixed(1));hl.setAttribute('cy',cy.toFixed(1));}"
        "if(pl){pl.setAttribute('x','576');pl.setAttribute('y','22');pl.textContent='P('+v.toFixed(1)+',2.0)';}"
        "if(sn)sn.textContent='点坐标距离: |x|='+Math.abs(v).toFixed(1)+' |y|=2.0';"
        "if(out)out.textContent='坐标定位: P('+v.toFixed(1)+', 2.0) | 到y轴='+Math.abs(v).toFixed(1);}"
        "else if(md==='linear'){var seg=clipSeg(px(-11),py(-11*v+bVal),px(11),py(11*v+bVal));"
        "if(c1)c1.setAttribute('d',seg?'M'+seg[0].toFixed(1)+' '+seg[1].toFixed(1)+' L'+seg[2].toFixed(1)+' '+seg[3].toFixed(1):'');"
        "var iy=py(bVal);if(pt){pt.setAttribute('cx','320');pt.setAttribute('cy',iy.toFixed(1));}"
        "if(hl){hl.setAttribute('cx','320');hl.setAttribute('cy',iy.toFixed(1));}"
        "if(pl){pl.setAttribute('x','576');pl.setAttribute('y','22');pl.textContent='(0,'+bVal.toFixed(1)+')';}"
        "if(sn)sn.textContent=v===0?'常函数 y='+bVal:'y='+v.toFixed(1)+'x'+(bVal>=0?' + ':' − ')+Math.abs(bVal);"
        "if(out)out.textContent=v===0?'k=0，此时为常函数':'一次函数: 斜率 k='+v.toFixed(1)+' | 纵截距 b='+bVal.toFixed(1);}"
        "else if(md==='quad'){var a=v,pts=[];"
        "for(var i=0;i<=800;i++){var x=(i-400)/40,y=a*x*x-1.5,qy=py(y);if(qy>=32&&qy<=362)pts.push((pts.length===0?'M':'L')+px(x).toFixed(1)+' '+qy.toFixed(1));}"
        "if(c1)c1.setAttribute('d',pts.join(' '));var vy=py(-1.5);if(pt){pt.setAttribute('cx','320');pt.setAttribute('cy',vy.toFixed(1));}"
        "if(hl){hl.setAttribute('cx','320');hl.setAttribute('cy',vy.toFixed(1));}"
        "if(pl){pl.setAttribute('x','576');pl.setAttribute('y','22');pl.textContent=a===0?'(0,-1.5)':'顶点(0,-1.5)';}"
        "if(sn)sn.textContent=a===0?'a=0，图像是水平直线':(a>0?'开口向上':'开口向下')+' y='+a.toFixed(1)+'x²−1.5';"
        "if(out)out.textContent=a===0?'常函数 y=−1.5，无抛物线顶点':'二次函数: 顶点 (0, -1.5) | 判别式 Δ='+(6*a).toFixed(2);}"
        "else if(v===0){c1.setAttribute('d','M60 200 L580 200');pt.setAttribute('cx',320);pt.setAttribute('cy',200);"
        "pt.setAttribute('fill','var(--surface)');pt.setAttribute('stroke','var(--accent)');hl.style.display='none';"
        "pl.textContent='原点除外';sn.textContent='y=0，x≠0';out.textContent='k=0，y=0/x 不属于反比例函数';}"
        "else{var kv2=v,pL=[],pR=[];"
        "for(var i=0;i<=300;i++){var x2=Math.abs(kv2)/6.4+(10-Math.abs(kv2)/6.4)*Math.pow(i/300,2),x1=-x2;"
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
        "if(btn)btn.addEventListener('click',function(){md='"
        + fn_type
        + "';if(k)k.value='"
        + str(int(round(k_val * 10)))
        + "';"
        "if(t){var btns=t.querySelectorAll('button');for(var j=0;j<btns.length;j++)btns[j].setAttribute('aria-pressed',btns[j].getAttribute('data-val')===md?'true':'false');}upd();});upd();})();"
    )
    return _doc(
        register="blueprint",
        title="坐标系、一次/二次/反比例数形结合引擎",
        subtitle="观察点到坐标轴的距离、直线截距、抛物线顶点与反比例函数的矩形面积",
        body_html=body,
        script_js=js,
    )


def _build_math_angle_parallel(params: dict[str, Any]) -> str:
    from .j_math_geometry import _build_math_angle_parallel as build

    return build(params)


def _build_math_cong_transform(params: dict[str, Any]) -> str:
    from .j_math_geometry import _build_math_cong_transform as build

    return build(params)


def _build_math_circle_tangent(params: dict[str, Any]) -> str:
    from .j_math_geometry import _build_math_circle_tangent as build

    return build(params)


def _build_math_stat_prob_tree(params: dict[str, Any]) -> str:
    replace_flag = _parse_flag(params.get("with_replacement"))
    n_balls = _safe_int(params.get("n", 4), 4, lo=3, hi=6)
    tot_init = n_balls * n_balls if replace_flag else n_balls * (n_balls - 1)
    body = f"""<section class="ctrl-bar">
  <label for="sp-rep"><input id="sp-rep" type="checkbox"{" checked" if replace_flag else ""} aria-label="切换放回抽样"> 放回抽样（勾选=放回，取消=不放回）</label>
  <label for="sp-n">总数 <i class="lk-var">n</i>: <strong id="sp-nv">{n_balls}</strong>
    <input id="sp-n" class="lk-slider" type="range" min="3" max="6" value="{n_balls}" aria-label="调整总球数">
  </label>
  <button type="button" id="sp-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar">
  <span class="lk-kpi" id="sp-out">等可能的有序结果数 {"n²" if replace_flag else "n(n-1)"} = {tot_init}</span>
  <span class="lk-kpi" id="sp-kpi-iqr">四分位距为上、下四分位数之差</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="统计箱线图与概率列表格树状图">
      <title>统计四分位箱线图与放回/不放回概率矩阵</title>
      <desc>左图按球号计算中位数和四分位距，右图的行、列分别表示第一次和第二次的球号</desc>
      {_defs_4layer("mspt")}
      <rect width="640" height="400" rx="10" fill="var(--surface)" stroke="var(--border)"/>
      <rect width="640" height="400" rx="10" fill="url(#mspt-dots)"/>
      <rect x="24" y="34" width="282" height="310" rx="8" fill="var(--bg)" fill-opacity="0.55" stroke="var(--border)"/>
      <rect x="322" y="34" width="294" height="310" rx="8" fill="var(--bg)" fill-opacity="0.55" stroke="var(--border)"/>
      <text class="th lk-halo" x="165" y="60" text-anchor="middle">球号数据与箱线图</text>
      <text class="th lk-halo" x="469" y="60" text-anchor="middle">n×n 抽样结果矩阵</text>
      <g data-s="1">
        <line x1="52" y1="158" x2="278" y2="158" stroke="var(--text)" stroke-width="2"/>
        <line x1="52" y1="142" x2="52" y2="174" stroke="var(--text-2)" stroke-width="1.8"/>
        <line x1="278" y1="142" x2="278" y2="174" stroke="var(--text-2)" stroke-width="1.8"/>
        <rect id="sp-box" x="108" y="122" width="110" height="72" rx="4" fill="url(#mspt-g-acc)" stroke="var(--accent)" stroke-width="2.2"/>
        <line id="sp-med" x1="160" y1="122" x2="160" y2="194" stroke="var(--accent)" stroke-width="2.8"/>
        <g id="sp-pts"></g>
        {"".join(f'<text class="ts lk-halo" id="sp-q{j}" x="{55 * j + 55}" y="214" text-anchor="middle">Q{j}</text>' for j in range(1, 4))}
        <text class="ve-el lk-halo" id="sp-tot-svg" x="165" y="316" text-anchor="middle">计算球号的方差</text>
      </g>
      <g id="sp-grid" data-s="2"></g>
      <g data-s="3">
        <text class="th lk-halo" x="320" y="376" text-anchor="middle">不放回时划去主对角线</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>把 <i>n</i> 个球依次编号为 1 至 <i>n</i>。连续随机摸两次，每次等可能地摸出一个球。右图的行、列分别表示两次的球号，绿色格子代表球号和为 <i>n</i>+1。</figcaption>
  <ol class="ve-cap">
    <li>将所有球号从小到大排好。中间一项或中间两项的平均数为中位数。这里取前、后两半各自的中位数为下、上四分位数，项数为奇数时两半都不含中间项。</li>
    <li>方差是各个数据与平均数之差的平方的平均数。箱体的长度表示四分位距。</li>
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
        """
        var tot=rep?n*n:n*(n-1),sample=[],hits=0;
        function pos(v){return 52+226*(v-1)/(n-1);}
        function median(values){
          var mid=Math.floor(values.length/2);
          return values.length%2?values[mid]:(values[mid-1]+values[mid])/2;
        }
        while(pts.firstChild)pts.removeChild(pts.firstChild);
        for(var j=1;j<=n;j++){
          sample.push(j);
          pts.appendChild(mk('circle',{cx:pos(j),cy:244,r:4,fill:'var(--info)'}));
          var tag=mk('text',{x:pos(j),y:268,'text-anchor':'middle','class':'ts'});
          tag.textContent=String(j);pts.appendChild(tag);
        }
        var h=Math.floor(n/2),q1=median(sample.slice(0,h)),q2=median(sample),q3=median(sample.slice(-h));
        var avg=sample.reduce(function(s,x){return s+x;},0)/n;
        var variance=sample.reduce(function(s,x){return s+(x-avg)*(x-avg);},0)/n;
        box.setAttribute('x',pos(q1));box.setAttribute('width',pos(q3)-pos(q1));
        med.setAttribute('x1',pos(q2));med.setAttribute('x2',pos(q2));
        [q1,q2,q3].forEach(function(v,j){
          var tag=document.getElementById('sp-q'+(j+1));
          tag.setAttribute('x',pos(v));tag.textContent='Q'+(j+1)+'='+v;
        });
        ts.textContent='球号方差 ≈ '+Number(variance.toFixed(4));
        iqr.textContent='中位数 '+q2+'，四分位距 '+(q3-q1);
        """
        "if(grd){while(grd.firstChild)grd.removeChild(grd.firstChild);"
        "var sz=Math.min(34,Math.floor(196/n)),ox=469-(n*sz)/2,oy=86;"
        "for(var r=0;r<n;r++){for(var c=0;c<n;c++){var diag=(r===c&&!rep),hit=!diag&&r+c===n-1;if(hit)hits++;"
        "grd.appendChild(mk('rect',{x:ox+c*sz,y:oy+r*sz,width:sz-4,height:sz-4,rx:4,"
        "fill:diag?'var(--risk)':hit?'var(--ok)':'var(--info)','fill-opacity':hit?'0.68':'0.20',"
        "stroke:diag?'var(--risk)':hit?'var(--ok)':'var(--info)','stroke-width':'1.4'}));"
        "if(diag){grd.appendChild(mk('line',{x1:ox+c*sz+4,y1:oy+r*sz+4,x2:ox+c*sz+sz-8,y2:oy+r*sz+sz-8,stroke:'var(--risk)','stroke-width':'1.6'}));}}}"
        "var lbl=mk('text',{x:469,y:316,'text-anchor':'middle','class':'ve-el lk-halo'});"
        "lbl.textContent=(rep?'放回 n² = ':'不放回 n(n-1) = ')+tot;grd.appendChild(lbl);}"
        "if(out)out.textContent='两次球号之和为 '+(n+1)+' 的概率为 '+hits+'/'+tot;}"
        "[cb,sl].forEach(function(el){if(el){el.addEventListener('input',upd);el.addEventListener('change',upd);}});"
        "if(btn)btn.addEventListener('click',function(){if(cb)cb.checked="
        + ("true" if replace_flag else "false")
        + ";if(sl)sl.value='"
        + str(n_balls)
        + "';upd();});upd();})();"
    )
    return _doc(
        register="instrument",
        title="球号的箱线图与两次摸球的结果",
        subtitle="比较放回与不放回的有序结果，求两次球号之和为 n+1 的概率",
        body_html=body,
        script_js=js,
    )


def _build_math_solid_net_view(params: dict[str, Any]) -> str:
    from .j_math_geometry import _build_math_solid_net_view as build

    return build(params)
