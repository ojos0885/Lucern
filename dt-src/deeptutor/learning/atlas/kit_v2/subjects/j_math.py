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
    mode = _safe_str(params.get("fn_type"), "quad")
    if mode not in ("coord", "linear", "quad", "inv"):
        mode = "quad"
    k = round(100 * _safe_float(params.get("k"), 2, lo=-4, hi=4)) / 100
    b = round(100 * _safe_float(params.get("b"), 1, lo=-6, hi=6)) / 100
    modes = _seg_group(
        "fn-tab",
        "选择点或函数",
        [("coord", "坐标"), ("linear", "一次"), ("quad", "二次"), ("inv", "反比例")],
        mode,
    )
    style = """<style>
#fn-panel{column-gap:12px}
#fn-panel .lk-seg{display:flex;flex-wrap:wrap;max-width:100%;gap:3px}
#fn-panel .lk-seg button{flex:1 1 auto}
#fn-panel label{display:grid;grid-template-columns:auto auto;justify-content:space-between;
  align-items:center;min-width:0;flex:1 1 128px;gap:3px;font-variant-numeric:tabular-nums}
#fn-panel [hidden]{display:none}
#fn-panel .lk-slider{grid-column:1/-1;width:100%;margin:4px 0;min-width:0}
#fn-panel strong{color:var(--accent)}
#fn-kpi{gap:7px;align-items:baseline}
#fn-kpi .lk-kpi{max-width:100%;white-space:normal;line-height:1.45}
#fn-svg-note{font-size:14px;line-height:1.55;margin-top:6px;color:var(--text)}
#fn-scale{font-size:13px;text-align:center;color:var(--text-2);padding-top:4px}
#fn-tab button{white-space:nowrap}
@media(max-width:580px){
  #fn-panel .lk-seg{flex:1 1 100%}
  #fn-panel .lk-seg button{min-height:36px}
  .frame:not(.lk-expanded) .ve-svg text{font-size:22px}
}
@media(max-width:365px){
  #fn-panel .lk-seg{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));border-radius:14px}
}
</style>"""
    ticks = "".join(
        f'<text class="ts lk-halo" x="{268 + 20 * t}" y="455" text-anchor="middle">{t}</text>'
        f'<text class="ts lk-halo" x="35" y="{237 - 20 * t}" text-anchor="end">{t}</text>'
        for t in (-8, -4, 0, 4, 8)
    )
    body = f"""<section class="ctrl-bar" id="fn-panel">
  {modes}
  <label for="fn-k">参数 <strong id="fn-kv">{k:.2f}</strong>
    <input id="fn-k" type="range" class="lk-slider" min="-4" max="4" step="0.01" value="{k:.2f}" aria-label="调整横坐标或系数">
  </label>
  <label for="fn-b" id="fn-b-row">纵坐标 <strong id="fn-bv">{b:.2f}</strong>
    <input id="fn-b" type="range" class="lk-slider" min="-6" max="6" step="0.01" value="{b:.2f}" aria-label="调整纵坐标或常数项">
  </label>
  <label for="fn-u" id="fn-u-row" hidden>取点 x <strong id="fn-uv">2</strong>
    <input id="fn-u" type="range" class="lk-slider" min="1" max="6" step="0.25" value="2" aria-label="调整反比例曲线上的点的横坐标">
  </label>
  <button type="button" id="fn-reset" data-go="reset" aria-label="重置">重置</button>
</section>
<div id="fn-kpi" class="lk-kpi-bar">
  <span class="lk-kpi" id="fn-out">坐标和函数</span>
  <span class="lk-kpi" id="fn-pt-lbl">P(x, y)</span>
</div>
<div id="fn-svg-note" aria-live="polite"></div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 536 462" role="img" aria-label="等单位长度的平面直角坐标系">
      <title>坐标与函数图像</title>
      <desc>横纵轴单位长度相等。观察点的投影、纵截距、抛物线顶点或曲线上的面积关系。</desc>
      {_defs_4layer("mflqi")}
      <defs>
        <clipPath id="mflqi-plot-clip"><rect x="48" y="25" width="440" height="412"/></clipPath>
        <pattern id="fn-grid" x="48" y="31" width="20" height="20" patternUnits="userSpaceOnUse">
          <path d="M0 20V0H20" fill="none" stroke="var(--border-bright)" stroke-width="1.15"/>
        </pattern>
      </defs>
      <rect width="536" height="462" rx="10" fill="var(--surface)" stroke="var(--border)"/>
      <rect x="48" y="31" width="440" height="400" fill="url(#fn-grid)" opacity=".7"/>
      <g data-s="1">
        <path d="M38 231H498" fill="none" stroke="var(--text-2)" stroke-width="1.8" marker-end="url(#mflqi-ah-txt)"/>
        <path d="M268 441V21" fill="none" stroke="var(--text-2)" stroke-width="1.8" marker-end="url(#mflqi-ah-txt)"/>
        {ticks}
        <text class="th lk-var" x="514" y="237" text-anchor="middle">x</text>
        <text class="th lk-var" x="291" y="24" text-anchor="middle">y</text>
        <g clip-path="url(#mflqi-plot-clip)">
          <rect id="fn-band" x="248" y="25" width="40" height="412" fill="var(--info)" fill-opacity=".12"/>
          <rect id="fn-rect" x="268" y="171" width="40" height="60" fill="var(--accent)" fill-opacity=".14" stroke="var(--accent)" stroke-width="2" stroke-dasharray="6 4"/>
          <path id="fn-curve1" stroke="var(--accent)" stroke-width="3.4" fill="none"/>
          <path id="fn-curve2" stroke="var(--accent)" stroke-width="3.4" fill="none"/>
        </g>
      </g>
      <g data-s="2">
        <path id="fn-rise" fill="none" stroke="var(--info)" stroke-width="2.3" stroke-dasharray="5 4"/>
        <circle id="fn-end-l" r="5" fill="var(--info)" stroke="var(--surface)" stroke-width="2"/>
        <circle id="fn-end-r" r="5" fill="var(--info)" stroke="var(--surface)" stroke-width="2"/>
        <circle id="fn-halo" r="16" fill="url(#mflqi-halo)"/>
        <circle id="fn-pt" r="6" stroke-width="2.5" stroke="var(--surface)" fill="var(--accent)"/>
      </g>
    </svg>
  </div>
  <div id="fn-scale">每格 1 个单位，横纵轴等比例。</div>
  <figcaption><span class="fig-n"></span>拖动滑块，比较点到两轴的距离，或让系数经过零，看看函数类型怎样改变。</figcaption>
  <ol class="ve-cap">
    <li>点到 x 轴的距离为 |y|，到 y 轴的距离为 |x|。点在轴上时，对应的距离为零。</li>
    <li>对 y = kx + b，横坐标增加 1 时纵坐标增加 k。k = 0 时是常函数。</li>
    <li>对 y = ax² + c，在标出的区间 [−1, 1] 上比较两个端点和 x = 0 处的函数值。a = 0 时没有抛物线顶点。</li>
    <li>对 y = k/x，x 不能为零。k 非零时，点与两轴围出的矩形面积为 |k|。k = 0 时，图像是去掉原点的 x 轴。</li>
  </ol>
</figure>"""
    js = """
function get(k){return document.getElementById('fn-'+k);}
function put(k,text){get(k).textContent=text;}
function attr(k,obj){Object.keys(obj).forEach(function(a){get(k).setAttribute(a,String(obj[a]));});}
function show(k,on){get(k).style.display=on?'':'none';}
function px(x){return 268+x*20;}function py(y){return 231-y*20;}
function xy(x,y){return px(x)+' '+py(y);}
function mark(k,x,y){attr(k,{cx:px(x),cy:py(y)});}
function fmt(v){return String(+v.toFixed(4)).replace('-','−');}
function coef(v){return v===1?'':v===-1?'−':fmt(v);}
function plus(v){return v===0?'':(v>0?' + ':' − ')+fmt(Math.abs(v));}
var controls=[get('k'),get('b'),get('u')];
var choices=Array.from(get('tab').querySelectorAll('button'));
var start=choices.find(function(btn){return btn.getAttribute('aria-pressed')==='true';});
var selected=start;
function branch(k,sign){
  var d=[],near=Math.abs(k)/10.3;
  for(var j=0;j<=256;j++){
    var x=sign*near*Math.pow(11/near,j/256);
    d.push((j?'L':'M')+xy(x,k/x));
  }
  return d.join(' ');
}
function label(id,name){
  var el=get(id);
  el.parentElement.firstChild.textContent=name+' ';
  el.setAttribute('aria-label',name);
}
function draw(){
  var mode=selected.value,k=+get('k').value,b=+get('b').value,u=+get('u').value;
  var point=mode==='coord',line=mode==='linear',quad=mode==='quad',inv=mode==='inv';
  var hole=inv && k===0;
  put('kv',k.toFixed(2));put('bv',b.toFixed(2));put('uv',fmt(u));
  label('k',point?(en?en.horizontal:'横坐标 x'):line?(en?en.slope:'斜率 k'):
    quad?(en?en.leading:'系数 a'):(en?en.coefficient:'系数 k'));
  label('b',point?(en?en.vertical:'纵坐标 y'):line?(en?en.intercept:'截距 b'):(en?en.constant:'常数项')+' c');
  label('u',en?en.point:'取点 x');
  get('b-row').hidden=inv;get('u-row').hidden=!inv;
  get('u').disabled=hole;
  show('band',quad);show('end-l',quad);show('end-r',quad||line);
  show('rise',line);show('rect',point||inv&&!hole);show('halo',!hole);
  var x=0,y=b,d='',other='',eq,note,tag;
  if(point){
    x=k;eq='P('+fmt(x)+', '+fmt(y)+')';
    tag=(x===0&&y===0)?'O':x===0?'x = 0':y===0?'y = 0':(x>0?'x > 0':'x < 0')+'  ·  '+(y>0?'y > 0':'y < 0');
    note=(en?en.toX:'到 x 轴')+'  |y| = '+fmt(Math.abs(y))+'   ·   '+(en?en.toY:'到 y 轴')+'  |x| = '+fmt(Math.abs(x));
    d='M'+xy(0,y)+'H'+px(x)+'V'+py(0);
  }else if(line){
    var l=-11,r=11;
    if(k!==0){
      var s=(-10.3-b)/k,t=(10.3-b)/k;
      l=Math.max(l,Math.min(s,t));r=Math.min(r,Math.max(s,t));
    }
    d='M'+xy(l,k*l+b)+'L'+xy(r,k*r+b);
    attr('rise',{d:'M'+xy(0,b)+'H'+px(1)+'V'+py(b+k)});
    mark('end-r',1,b+k);
    eq='y = '+(k===0?fmt(b):coef(k)+'x'+plus(b));
    tag=k===0?(en?en.constant:'常函数'):'(0, '+fmt(b)+')';
    note=(en?en.rise:'当 Δx = 1 时，Δy = ')+fmt(k);
  }else if(quad){
    var h=k===0?11:Math.min(11,Math.sqrt((10.3-Math.sign(k)*b)/Math.abs(k)));
    var edge=k*h*h+b;
    d='M'+xy(-h,edge)+'Q'+xy(0,2*b-edge)+' '+xy(h,edge);
    mark('end-l',-1,b+k);mark('end-r',1,b+k);
    eq='y = '+(k===0?fmt(b):coef(k)+'x²'+plus(b));
    tag=k===0?(en?en.noQuad:'常函数，无顶点'):(en?en.vertex:'顶点')+' (0, '+fmt(b)+')';
    note=(k===0?'':(k>0?(en?en.up:'开口向上'):(en?en.down:'开口向下'))+'  ·  Δ = '+fmt(-4*k*b)+'  ·  ')+
      (en?en.bounds:'在 [−1, 1] 上')+'   min = '+fmt(Math.min(b,b+k))+'   max = '+fmt(Math.max(b,b+k));
  }else if(hole){
    y=0;d='M'+xy(-11,0)+'H262';other='M274 231H488';
    eq='y = 0,  x ≠ 0';tag=en?en.open:'不含原点';
    note=en?en.noInv:'原点用空心圆排除。此时不属于反比例函数。';
  }else{
    x=u;y=k/x;d=branch(k,-1);other=branch(k,1);
    eq='y = '+fmt(k)+'/x,  x ≠ 0';
    tag=k>0?(en?en.quadrants1:'第一、三象限'):(en?en.quadrants2:'第二、四象限');
    note='x = '+fmt(x)+'   y '+(Math.abs(+y.toFixed(4)-y)<1e-12?'= ':'≈ ')+fmt(y)+'   ·   '+
      (en?en.area:'矩形面积')+'  S = |k| = '+fmt(Math.abs(k));
  }
  mark('pt',x,y);mark('halo',x,y);
  attr('pt',{fill:hole?'var(--surface)':'var(--accent)',stroke:hole?'var(--accent)':'var(--surface)'});
  attr('curve1',{d:d});attr('curve2',{d:other});
  attr('rect',{x:px(Math.min(0,x)),y:py(Math.max(0,y)),width:20*Math.abs(x),height:20*Math.abs(y)});
  put('out',eq);put('pt-lbl',tag);put('svg-note',note);
  choices.forEach(function(btn){
    btn.setAttribute('aria-pressed',String(btn===selected));
    btn.setAttribute('role','radio');
    btn.setAttribute('aria-checked',String(btn===selected));
    btn.tabIndex=btn===selected?0:-1;
  });
}
choices.forEach(function(btn,i){
  btn.addEventListener('click',function(){selected=btn;draw();});
  btn.addEventListener('keydown',function(e){
    var delta={ArrowLeft:-1,ArrowRight:1,ArrowUp:-1,ArrowDown:1};
    if(!delta[e.key])return;
    e.preventDefault();
    selected=choices[(i+delta[e.key]+choices.length)%choices.length];
    draw();selected.focus();
  });
});
controls.forEach(function(control){
  control.addEventListener('input',draw);control.addEventListener('change',draw);
});
get('reset').addEventListener('click',function(){
  controls.forEach(function(control){control.value=control.defaultValue;});
  selected=start;draw();
});
draw();
"""
    return _doc(
        register="blueprint",
        title="坐标与函数图像",
        subtitle="选择一个点、一条直线、二次函数或反比例函数，观察图像怎样变化。",
        body_html=style + body,
        script_js=_math_script("math_func_linear_quad_inv_v1", js),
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
