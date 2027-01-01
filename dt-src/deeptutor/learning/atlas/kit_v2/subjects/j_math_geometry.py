"""Geometry experiments for junior high mathematics."""

from __future__ import annotations

import json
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
from .j_math import _math_script


def _build_math_angle_parallel(params: dict[str, Any]) -> str:
    angle = _safe_int(params.get("angle", 60), 60, lo=20, hi=160)
    mode = _safe_str(params.get("mode"), "fz_u")
    if mode not in ("fz_u", "bend", "bisector"):
        mode = "fz_u"
    modes = _seg_group(
        "ap-mode",
        "选择角的模型",
        [("fz_u", "三线八角"), ("bend", "拐点辅助线"), ("bisector", "角平分线")],
        mode,
    )
    pairs = _seg_group(
        "ap-pair", "选择角的位置关系", [("f", "同位角"), ("z", "内错角"), ("u", "同旁内角")], "f"
    )
    style = """<style>
#ap-panel .lk-seg{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));width:100%;border-radius:10px}
#ap-panel .lk-seg button{font-size:13px;padding:6px 2px}
#ap-panel label{display:grid;grid-template-columns:minmax(0,1fr) auto;align-items:center;gap:3px 8px;flex:1 1 190px;min-width:0}
#ap-panel input{grid-column:1/-1;width:100%;min-width:0;margin:2px 0}
#ap-panel label strong{white-space:nowrap}
#ap-a1-txt,#ap-upper{fill:var(--accent)}
#ap-a2-txt,#ap-lower{fill:var(--info)}
@media(max-width:520px){
  .frame:not(.lk-expanded) .ve-svg text{font-size:26px}
  .frame:not(.lk-expanded) #ap-sums{font-size:30px}
}
</style>"""
    body = f"""<section class="ctrl-bar" id="ap-panel">
  {modes}
  {pairs}
  <label for="ap-ang">角度 α <strong id="ap-av">{angle}°</strong>
    <input id="ap-ang" class="lk-slider" type="range" min="20" max="160" step="1" value="{angle}" aria-label="调整角度 α">
  </label>
  <label for="ap-offset" id="ap-shift">上部角与 α/2 的差 <strong id="ap-ov">+4°</strong>
    <input id="ap-offset" class="lk-slider" type="range" min="-6" max="6" step="1" value="4" aria-label="使上部角偏离折角的一半">
  </label>
  <button id="ap-reset" type="button" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite"><strong class="lk-kpi" id="ap-out">同位角相等</strong></div>
<figure id="fig-1" class="ve-steps" data-start="1">
 <div class="frame">
  <svg class="ve-svg" viewBox="0 0 640 448" role="img" aria-label="平行线角关系与邻补角平分线">
    <title>平行线与角</title>
    <desc>选择同位、内错或同旁内角。比较过拐点的平行线与邻补角的两条平分线。</desc>
    {_defs_4layer("mapar")}
    <rect width="640" height="448" rx="10" fill="url(#mapar-dots)"/>
    <g id="ap-guides" stroke="var(--text)" stroke-width="2.6">
      <line x1="40" y1="125" x2="586" y2="125"/>
      <line x1="40" y1="275" x2="586" y2="275"/>
      <path d="M65 116 L77 125 L65 134 M65 266 L77 275 L65 284" fill="none"/>
      <text class="t lk-halo" stroke="none" x="596" y="132">L₁</text>
      <text class="t lk-halo" stroke="none" x="596" y="282">L₂</text>
    </g>
    <g id="ap-g-main">
      <line id="ap-trans" x1="420" y1="28" x2="230" y2="365" stroke="var(--text)" stroke-width="2.5"/>
      <path id="ap-arc1" fill="url(#mapar-g-acc)" stroke="var(--accent)" stroke-width="2.8"/>
      <path id="ap-arc2" fill="url(#mapar-g-info)" stroke="var(--info)" stroke-width="2.8"/>
      <text class="th lk-halo" id="ap-a1-txt" x="115" y="382" text-anchor="middle">α</text>
      <text class="t lk-halo" fill="var(--info)" id="ap-a2-txt" x="400" y="382" text-anchor="middle">β</text>
    </g>
    <g id="ap-g-bend" style="display:none">
      <polyline id="ap-zig" points="190,125 550,200 190,275" fill="none" stroke="var(--text)" stroke-width="2.8"/>
      <line id="ap-aux" x1="40" y1="200" x2="585" y2="200" stroke="var(--text)" stroke-dasharray="8 6" stroke-width="2"/>
      <path id="ap-split-up" fill="url(#mapar-g-acc)" stroke="var(--accent)" stroke-width="2.8"/>
      <path id="ap-split-down" fill="url(#mapar-g-info)" stroke="var(--info)" stroke-width="2.8"/>
      <path id="ap-upper-end" fill="url(#mapar-g-acc)" stroke="var(--accent)" stroke-width="2.4"/>
      <path id="ap-lower-end" fill="url(#mapar-g-info)" stroke="var(--info)" stroke-width="2.4"/>
      <circle id="ap-bpt" cx="550" cy="200" r="4" fill="var(--text)"/>
      <text class="th lk-halo" id="ap-upper" x="320" y="82" text-anchor="middle">上部角</text>
      <text class="t lk-halo" id="ap-lower" x="320" y="321" text-anchor="middle" fill="var(--info)">下部角</text>
    </g>
    <g id="ap-g-bis" style="display:none">
      <path d="M60 270 H580" stroke="var(--text)" stroke-width="2.6"/>
      <path id="ap-sector" fill="url(#mapar-g-acc)" stroke="var(--accent)" stroke-width="2.2"/>
      <path id="ap-adjacent" fill="url(#mapar-g-info)" stroke="var(--info)" stroke-width="2.2"/>
      <path id="ap-edge" fill="none" stroke="var(--text)" stroke-width="2.6"/>
      <g stroke-width="3" stroke-dasharray="8 5" fill="none">
       <line id="ap-ray" x1="320" y1="270" x2="442" y2="148" stroke="var(--accent)"/>
       <line id="ap-ray2" x1="320" y1="270" x2="198" y2="148" stroke="var(--info)"/>
      </g>
      <path id="ap-right" fill="none" stroke="var(--text)" stroke-width="3"/>
      <text class="th lk-halo" id="ap-ray-t" x="320" y="320" text-anchor="middle">两条内角平分线互相垂直</text>
    </g>
    <text class="th lk-halo" id="ap-sums" x="320" y="375" text-anchor="middle"></text>
    <text class="t lk-halo" id="ap-foot" x="320" y="428" text-anchor="middle">先看位置，再用平行关系</text>
  </svg>
 </div>
 <figcaption><span class="fig-n"></span>改变角度，观察两处着色的角。切到拐点模式，再调节偏移量，看看上、下两部分是否相等。</figcaption>
 <ol class="ve-cap">
  <li>两条平行直线被一条直线所截，同位角相等，内错角相等，同旁内角互补。判断位置关系本身不要求两条直线平行。</li>
  <li>过拐点作平行线，利用内错角相等，可以把两端标出的角分别移到拐点。两角之和等于折角，大小不一定相同。</li>
  <li>邻补角共用一条边，另外两边是相反射线。两条内角平分线的夹角等于两个半角之和，恒为 90°。</li>
 </ol>
</figure>"""
    js = (
        "var initialMode="
        + _js_str(mode)
        + ";"
        + """
(function(){
  function el(id){return document.getElementById('ap-'+id);}
  function txt(id,v){el(id).textContent=v;}
  function visible(id,on){el(id).style.display=on?'':'none';}
  function set(id,values){
    var node=el(id);
    Object.keys(values).forEach(function(k){node.setAttribute(k,String(values[k]));});
  }
  var slider=el('ang'),tilt=el('offset'),mv=initialMode,pair='f';
  var D=Math.PI/180;
  function point(x,y,r,a){return [x+r*Math.cos(a*D),y-r*Math.sin(a*D)];}
  function sector(id,x,y,r,from,to){
    var p=point(x,y,r,from),q=point(x,y,r,to);
    set(id,{d:'M'+x+','+y+' L'+p+' A'+r+' '+r+' 0 0 0 '+q+' Z'});
  }
  function trans(a){
    var cot=1/Math.tan(a*D),x1=315+75*cot,x2=315-75*cot;
    var dy=Math.min(145,270/Math.max(0.001,Math.abs(cot)));
    set('trans',{x1:315+dy*cot,y1:200-dy,x2:315-dy*cot,y2:200+dy});
    var b=pair==='u'?180-a:a,start=pair==='f'?0:180;
    sector('arc1',x1,125,45,start,start+a);
    sector('arc2',x2,275,45,pair==='u'?a:0,pair==='u'?180:a);
    if(mv!=='fz_u'){txt('a1-txt','');txt('a2-txt','');return;}
    txt('sums','');
    var names=en?en.pairs:{f:'同位',z:'内错',u:'同旁内角'};
    txt('a1-txt','α = '+a+'°');
    txt('a2-txt',names[pair]+' β = '+b+'°');
    txt('out',pair==='u'?'α + β = 180°':'α = β = '+a+'°');
    txt('foot',pair==='u'?(en?en.sum:'两直线平行，同旁内角互补'):(en?en.same:'两直线平行，两角相等'));
  }
  function bend(a,diff){
    var up=a/2+diff,down=a-up;
    // The two arms span the same run, but their rises need not match.
    var run=150/(Math.tan(up*D)+Math.tan(down*D));
    var x=550-run,y=125+run*Math.tan(up*D);
    set('zig',{points:x+',125 550,'+y+' '+x+',275'});
    set('aux',{y1:y,y2:y});set('bpt',{cy:y});
    var r=Math.min(66,Math.hypot(run,y-125)*0.43,Math.hypot(run,275-y)*0.43);
    sector('split-up',550,y,r,180-up,180);
    sector('split-down',550,y,r,180,180+down);
    sector('upper-end',x,125,r,360-up,360);
    sector('lower-end',x,275,r,0,down);
    if(mv!=='bend'){txt('upper','');txt('lower','');return;}
    txt('upper',(en?en.upper:'上部角')+' '+up+'°');
    txt('lower',(en?en.lower:'下部角')+' '+down+'°');
    txt('out',diff===0?(en?en.equal:'两角相等'):(en?en.different:'两角不等'));
    txt('sums',up+'° + '+down+'° = '+a+'°');
    txt('foot',diff===0?(en?en.bisects:'此时辅助线恰好平分折角'):(en?en.noBisect:'平行线不一定平分折角'));
  }
  function bisect(a){
    var x=320,y=270,u=a/2,v=u+90,s=point(x,y,211,a);
    set('edge',{d:'M320,270 L'+s});
    sector('sector',x,y,102,0,a);sector('adjacent',x,y,102,a,180);
    var p=point(x,y,185,u),q=point(x,y,185,v);
    set('ray',{x2:p[0],y2:p[1]});set('ray2',{x2:q[0],y2:q[1]});
    var e=point(x,y,26,u),f=point(x,y,26,v),g=point(e[0],e[1],26,v);
    set('right',{d:'M'+e+' L'+g+' L'+f});
    if(mv!=='bisector')return;
    txt('out',a+'° + '+(180-a)+'° = 180°');
    txt('sums',u+'° + '+(90-u)+'° = 90°');
    txt('foot',en?en.half:'两半角之和恒为直角');
  }
  function draw(){
    var a=+slider.value,diff=+tilt.value;
    txt('av',a+'°');txt('ov',(diff>0?'+':'')+diff+'°');
    visible('g-main',mv==='fz_u');visible('pair',mv==='fz_u');
    visible('g-bend',mv==='bend');visible('shift',mv==='bend');
    visible('g-bis',mv==='bisector');visible('guides',mv!=='bisector');
    visible('sums',mv!=='fz_u');
    // Keep hidden geometry in sync as well, including after reset.
    trans(a);bend(a,diff);bisect(a);
  }
  function press(id,value){
    el(id).querySelectorAll('button').forEach(function(b){
      b.setAttribute('aria-pressed',b.getAttribute('data-val')===value?'true':'false');
    });
  }
  ['mode','pair'].forEach(function(id){
    el(id).querySelectorAll('button').forEach(function(b){
      b.addEventListener('click',function(){
        var val=b.getAttribute('data-val');
        if(id==='mode')mv=val;else pair=val;
        press(id,val);draw();
      });
    });
  });
  [slider,tilt].forEach(function(e){e.addEventListener('input',draw);e.addEventListener('change',draw);});
  el('reset').addEventListener('click',function(){
    slider.value=slider.defaultValue;tilt.value=tilt.defaultValue;
    mv=initialMode;pair='f';press('mode',mv);press('pair',pair);draw();
  });
  draw();
})();"""
    )
    return _doc(
        register="blueprint",
        title="平行线与角",
        subtitle="比较同位角、内错角和同旁内角，再试试拐点与角平分线",
        body_html=style + body,
        script_js=_math_script("math_angle_parallel_v1", js),
    )


def _build_math_cong_transform(params: dict[str, Any]) -> str:
    from math import sqrt

    mode = _safe_str(params.get("mode"), "ssa_counter")
    if mode not in ("ssa_counter", "general_path", "rotation"):
        mode = "ssa_counter"
    t = _safe_int(params.get("rot", 60), 60, lo=0, hi=90)
    selection = _seg_group(
        "cg-mode",
        "选择几何模型",
        [("ssa_counter", "边边角"), ("general_path", "最短路"), ("rotation", "旋转")],
        mode,
    )

    # C must be on the open ray from B. H is its perpendicular foot, with BH=144.
    # At radius 108 the roots coincide. At radius 180 the left root equals B.
    hits = []
    for radius in range(100, 191):
        if radius < 108:
            hits.append([])
            continue
        offset = sqrt(radius**2 - 108**2)
        hits.append([286 + offset, 286 - offset] if 108 < radius < 180 else [286 + offset])
    state = json.dumps({"mode": mode, "t": t}, separators=(",", ":"))
    style = """<style>
#cg-panel{flex-wrap:wrap;align-items:center;gap:10px}
#cg-mode{display:flex;flex:1 0 100%;width:100%;min-width:0;box-sizing:border-box}
#cg-mode button{flex:1 1 auto;min-width:0;padding:7px 4px;line-height:1.35;white-space:normal}
#cg-panel label{display:grid;grid-template-columns:1fr auto;align-items:center;gap:4px;
  width:auto;min-width:0;flex:1 1 125px;font-variant-numeric:tabular-nums}
#cg-rot{grid-column:1/-1;max-width:100%;width:100%;margin:3px 0}
#cg-kpi{display:flex;align-items:center;flex-wrap:wrap;gap:6px 14px;justify-content:center;
  font-size:15px;font-variant-numeric:tabular-nums;line-height:1.4}
#cg-kpi strong{color:var(--accent)}
#cg-out{font-size:14px;line-height:1.6;overflow-wrap:anywhere;max-width:48em;margin:8px auto}
#cg-scene text{font-size:27px;font-weight:550;fill:var(--text)}
#cg-scene text.highlight{fill:var(--accent)}
#cg-scene text.fact{font-size:25px;fill:var(--text-2);font-variant-numeric:tabular-nums}
#cg-scene line,#cg-scene polyline,#cg-scene path{stroke-linecap:round;stroke-linejoin:round}
</style>"""
    body = f"""<section id="cg-panel" class="ctrl-bar">
  {selection}
  <label for="cg-rot">参数 t <strong id="cg-rv">{t}{"°" if mode == "rotation" else ""}</strong>
    <input id="cg-rot" class="lk-slider" type="range" min="0" max="90" step="1" value="{t}" aria-label="几何模型参数 t">
  </label>
  <button type="button" data-go="reset" id="cg-reset" aria-label="重置">重置</button>
</section>
<div id="cg-kpi" aria-live="polite"><span id="cg-k-a"></span><strong id="cg-k-r"></strong></div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg id="cg-scene" class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="边边角、最短路与旋转">
      <title>全等与几何变换</title>
      <desc>比较圆与射线的交点、反射前后的路径及旋转对应线段。</desc>
      {_defs_4layer("cg")}
      <rect width="640" height="400" fill="url(#cg-dots)"/>
      <g id="cg-g-ssa" style="display:{"inline" if mode == "ssa_counter" else "none"}">
        <text class="fact" x="320" y="60" text-anchor="middle">AB = 180　AH = 108</text>
        <polygon id="cg-ssa-tri" fill="url(#cg-g-info)" stroke="var(--info)" stroke-width="3"/>
        <path d="M142 251H562 M548 243L562 251L548 259 M142 251L286 143" fill="none" stroke="var(--text)" stroke-width="3"/>
        <path d="M286 143V251 M286 235H302V251" stroke="var(--text-2)" stroke-width="2.5" stroke-dasharray="5 4" fill="none"/>
        <path id="cg-ssa-arc" fill="none" stroke="var(--accent)" stroke-width="3"/>
        <line id="cg-ssa-arm2" x1="286" y1="143" y2="251" stroke="var(--accent)" stroke-width="3" stroke-dasharray="7 5"/>
        <circle cx="142" cy="251" r="5" fill="var(--text)"/>
        <circle cx="286" cy="143" r="5" fill="var(--text)"/>
        <circle id="cg-ssa-c1" cy="251" r="6.5" fill="var(--info)"/>
        <circle id="cg-ssa-c2" cy="251" r="6.5" fill="var(--accent)"/>
        <text class="t" x="126" y="242" text-anchor="end">B</text>
        <text class="t" x="286" y="123" text-anchor="middle">A</text>
        <text id="cg-foot" class="t" x="308" y="235">H</text>
        <text id="cg-ssa-l1" class="t" y="289"></text>
        <text id="cg-ssa-l2" class="highlight" y="289" text-anchor="end">C₂</text>
        <text id="cg-ineq" class="fact" x="320" y="378" text-anchor="middle"></text>
      </g>
      <g id="cg-g-path" style="display:{"inline" if mode == "general_path" else "none"}">
        <line x1="60" y1="204" x2="568" y2="204" stroke="var(--info)" stroke-width="3"/>
        <text class="t" x="576" y="211">L</text>
        <path d="M144 84V324 M144 187H161V204" stroke="var(--text-2)" stroke-width="2.5" stroke-dasharray="5 4" fill="none"/>
        <line id="cg-gp-opt" x1="144" y1="324" x2="464" y2="84" stroke="var(--ok)" stroke-width="3"/>
        <polyline id="cg-gp-fold" fill="none" stroke="var(--accent)" stroke-width="4"/>
        <line id="cg-gp-sym" x1="144" y1="324" y2="204" stroke="var(--accent)" stroke-dasharray="7 5" stroke-width="3"/>
        <circle cx="144" cy="84" r="6" fill="var(--text)"/>
        <circle cx="464" cy="84" r="6" fill="var(--text)"/>
        <circle cx="144" cy="324" r="6" fill="var(--ok)"/>
        <circle id="cg-gp-p" cy="204" r="7" fill="var(--accent)"/>
        <text class="t" x="112" y="76">A</text><text class="t" x="480" y="76">B</text>
        <text class="t" x="100" y="340">A′</text>
        <text id="cg-gp-pt" class="highlight" y="243" text-anchor="middle">P</text>
        <text class="fact" x="357" y="368" text-anchor="middle">PA = PA′　A′B = 400</text>
      </g>
      <g id="cg-g-rot" style="display:{"inline" if mode == "rotation" else "none"}">
        <polygon points="320,200 210,110 230,310" fill="url(#cg-g-info)" stroke="var(--text)" stroke-width="3"/>
        <g id="cg-rot-grp" transform="rotate({t} 320 200)">
          <polygon points="320,200 350,104 224,170" fill="url(#cg-g-acc)" stroke="var(--accent)" stroke-width="3"/>
        </g>
        <line id="cg-rot-ac" x1="210" y1="110" stroke="var(--ok)" stroke-width="3" stroke-dasharray="7 4"/>
        <line id="cg-rot-bd" x1="230" y1="310" stroke="var(--info)" stroke-width="3" stroke-dasharray="7 4"/>
        <circle cx="320" cy="200" r="5" fill="var(--text)"/>
        <text class="t" x="334" y="235">O</text>
        <text class="t" x="162" y="94">A</text><text class="t" x="191" y="333">B</text>
        <text id="cg-rot-c" class="highlight" text-anchor="middle">C′</text>
        <text id="cg-rot-d" class="highlight" text-anchor="middle">D′</text>
        <text class="fact" x="320" y="378" text-anchor="middle">△OAC′ ≅ △OBD′</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>切换模型，改变参数 t，观察可行点的位置和线段的长度。</figcaption>
  <div id="cg-out" aria-live="polite"></div>
  <ol class="ve-cap">
    <li>固定 AB 与从 B 向右的射线，要求 C 不等于 B。以 A 为圆心，取半径 R = 100 + t。试试 t 为 8、45、80 时有几个三角形。</li>
    <li>若有两个交点，两三角形的 AB、AC 和非夹角 B 分别相等，但第三边不同。因此一般的边边角不能判定全等。</li>
    <li>把 A 关于直线 L 反射到 A′。当 P 在 A′ 与 B 之间时，折线拉直。让 t 从两侧靠近 45，观察路径长度。</li>
    <li>含 C′、D′ 的三角形随 t 顺时针转动。任取一个位置，绕 O 逆时针转 90° 都能将 A、C′ 分别送到 B、D′，所以 AC′ 与 BD′ 等长。</li>
  </ol>
</figure>"""
    js = (
        "var start="
        + state
        + ",hits="
        + json.dumps(hits, separators=(",", ":"))
        + ";\n"
        + """
function el(id){return document.getElementById('cg-'+id);}
function attr(id,key,v){el(id).setAttribute(key,String(v));}
function put(id,text){el(id).textContent=text;}
function show(id,on){el(id).style.display=on?'inline':'none';}
var mode=start.mode,slider=el('rot'),menu=el('mode');
function ssa(t){
  var r=100+t,points=hits[t],n=points.length;
  var sx=r*0.96,cy=143+r*0.28;
  attr('ssa-arc','d','M'+(286-sx)+' '+cy+' A'+r+' '+r+' 0 0 0 '+(286+sx)+' '+cy);
  show('ssa-tri',n>0);
  show('ssa-arm2',n===2);
  show('foot',r!==108);
  for(var i=1;i<=2;i++){
    show('ssa-c'+i,n>=i);
    show('ssa-l'+i,n>=i);
    var x=n>=i?points[i-1]:286;
    attr('ssa-c'+i,'cx',x);
    attr('ssa-l'+i,'x',x+(i===1?9:-9));
  }
  attr('ssa-tri','points',n?'142,251 '+points[0]+',251 286,143':'');
  attr('ssa-arm2','x2',n===2?points[1]:286);
  put('ssa-l1',r===108?'C = H':(n===2?'C₁':'C'));
  var k=r<108?0:r===108?1:r<180?2:r===180?3:4;
  put('ineq',['R < AH','R = AH','AH < R < AB','R = AB','R > AB'][k]);
  if(mode!=='ssa_counter')return;
  put('k-a','R = '+r);
  put('k-r',(en?en.triangles:'可行三角形数')+' '+n);
  put('out',(en?en.ssa:[
    '半径小于垂距，圆碰不到射线。',
    '圆在垂足 H 处与射线相切，只有一个三角形。',
    'AC₁ = AC₂，但 BC₁ ≠ BC₂。共有两种不全等的三角形。',
    '左交点恰为 B，会使三角形退化，只保留右交点。',
    '左交点在射线的反向延长线上，只有右交点可取。'
  ])[k]);
}
function path(t){
  var px=304+4*(t-45);
  attr('gp-fold','points','144,84 '+px+',204 464,84');
  attr('gp-sym','x2',px);
  attr('gp-p','cx',px);
  attr('gp-pt','x',px+(px<200?23:16));
  if(mode!=='general_path')return;
  var sum=Math.hypot(px-144,120)+Math.hypot(464-px,120);
  put('k-a','PA + PB = '+sum.toFixed(3));
  put('k-r',t===45?'PA + PB = A′B':'PA + PB > A′B');
  put('out',t===45?(en?en.best:'P 是线段 A′B 与直线 L 的交点，此时总长最短。'):
    (en?en.extra:'与最短路线的长度差约为 ')+(sum-400).toFixed(3));
}
function turn(t){
  var rad=t*Math.PI/180,c=Math.cos(rad),s=Math.sin(rad);
  attr('rot-grp','transform','rotate('+t+' 320 200)');
  function move(line,label,u,v){
    var x=u*c-v*s,y=u*s+v*c;
    attr(line,'x2',320+x);attr(line,'y2',200+y);
    attr(label,'x',320+1.26*x);attr(label,'y',208+1.26*y);
    return Math.hypot(320+x-Number(el(line).getAttribute('x1')),200+y-Number(el(line).getAttribute('y1')));
  }
  var ac=move('rot-ac','rot-c',30,-96),bd=move('rot-bd','rot-d',-96,-30);
  if(mode!=='rotation')return;
  put('k-a','AC′ ≈ '+ac.toFixed(2));
  put('k-r','BD′ ≈ '+bd.toFixed(2));
  put('out',en?en.turn:'转动角度变了，OA 与 OB、OC′ 与 OD′ 仍分别等长，两组夹角仍相等。');
}
function draw(){
  var t=+slider.value,rot=mode==='rotation',arc=mode==='ssa_counter';
  put('rv',rot?t+'°':String(t));
  menu.querySelectorAll('button').forEach(function(b){
    b.setAttribute('aria-pressed',b.getAttribute('data-val')===mode?'true':'false');
  });
  show('g-ssa',arc);show('g-path',mode==='general_path');show('g-rot',rot);
  ssa(t);path(t);turn(t);
}
menu.addEventListener('click',function(event){
  var b=event.target.closest('button');if(!b)return;
  mode=b.getAttribute('data-val');draw();
});
slider.addEventListener('input',draw);
el('reset').addEventListener('click',function(){
  mode=start.mode;slider.value=String(start.t);draw();
});
draw();
"""
    )
    return _doc(
        register="blueprint",
        title="全等与几何变换",
        subtitle="比较两组边角条件、折线路径和旋转后的对应边。",
        body_html=style + body,
        script_js=_math_script("math_cong_transform_v1", js),
    )


def _build_math_circle_tangent(params: dict[str, Any]) -> str:
    r_val = _safe_int(params.get("radius", 8), 8, lo=4, hi=10)
    d_val = _safe_float(params.get("d", params.get("distance", 6)), 6.0, lo=2.0, hi=14.0)
    body = f"""<section class="ctrl-bar">
  <label for="cir-d">圆心到竖直线的距离 <i class="lk-var">d</i> (<i class="lk-var">r</i>={r_val}): <strong id="cir-dv">{d_val:.1f}</strong>
    <input id="cir-d" class="lk-slider" type="range" min="2" max="14" step="0.1" value="{d_val:.1f}" aria-label="调整圆心到直线的距离 d">
  </label>
  <button type="button" id="cir-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar">
  <span class="lk-kpi" id="cir-out">比较 d 与 r</span>
  <span class="lk-kpi" id="cir-kpi-chord">相交时 r²=d²+(L/2)²</span>
  <span class="lk-kpi">同弦异侧的圆周角之和为 180°</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 600 450" role="img" aria-label="垂径定理圆周角与切线位置关系">
      <title>圆的垂径定理、圆周角与切线判定画布</title>
      <desc>横弦 AB 上下两侧的圆周角互补。移动竖直线，比较圆心到直线的距离 d 与半径 r</desc>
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
        <text class="ts lk-halo" x="180" y="54" text-anchor="middle">顶点在优弧上，圆周角 α</text>
        <polygon points="154,282 230,320 306,282" fill="none" stroke="var(--accent)" stroke-width="1.5" stroke-dasharray="4 3"/>
        <circle cx="230" cy="320" r="4" fill="var(--accent)"/>
        <text class="ts lk-halo" x="180" y="402" text-anchor="middle">顶点在劣弧上，圆周角 180°−α</text>
      </g>
      <g data-s="2">
        <line x1="230" y1="225" x2="230" y2="282" stroke="var(--accent)" stroke-dasharray="4 3" stroke-width="2"/>
        <rect x="230" y="272" width="10" height="10" fill="none" stroke="var(--accent)" stroke-width="1.4"/>
        <line x1="230" y1="225" x2="306" y2="282" stroke="var(--accent)" stroke-width="2" marker-end="url(#mct-ah-acc)"/>
        <text class="ve-el lk-var lk-halo" x="222" y="258" text-anchor="end">d<tspan dy="0.28em" font-size="0.72em">0</tspan></text>
        <text class="ve-el lk-var lk-halo" x="274" y="246">r</text>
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
        <text class="ts lk-halo" x="455" y="404" text-anchor="middle">d=r 时半径垂直于切线</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>当竖直线与圆相交时，动弦长为 <i>L</i>，由垂径定理和勾股定理得 <i class="lk-var">r</i><sup>2</sup> = <i class="lk-var">d</i><sup>2</sup> + (<i class="lk-var">L</i>/2)<sup>2</sup>；固定弦 <i>AB</i> 的弦心距为 <i>d</i>₀，图中 <i>d</i>₀=0.6<i>r</i>。</figcaption>
  <ol class="ve-cap">
    <li>过圆心作弦的垂线平分弦与弧，构造直角三角形。</li>
    <li>证明直线是切线，若已知公共点，连接圆心与该点，证明半径垂直于直线。若未给出公共点，证明圆心到直线的距离等于半径。</li>
    <li>同一条弦所对的圆周角，顶点在弦的同侧时相等，顶点在弦的两侧时互补。</li>
  </ol>
</figure>"""
    js = (
        "(function(){var sl=document.getElementById('cir-d'),dv=document.getElementById('cir-dv'),"
        "tan=document.getElementById('cir-tan'),dl=document.getElementById('cir-dline'),"
        "rt=document.getElementById('cir-rt'),hl=document.getElementById('cir-halo'),"
        "p1=document.getElementById('cir-p1'),p2=document.getElementById('cir-p2'),"
        "dlbl=document.getElementById('cir-dlbl'),kc=document.getElementById('cir-kpi-chord'),"
        "out=document.getElementById('cir-out'),btn=document.getElementById('cir-reset'),r="
        + str(r_val)
        + ";"
        "function upd(){if(!sl)return;var d=+sl.value;"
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
        "if(kc)kc.textContent=d===r?'一个切点，切线垂直于过切点的半径':'动弦长 L ≈ '+L.toFixed(2);}"
        "else{if(p1)p1.setAttribute('opacity','0');if(p2)p2.setAttribute('opacity','0');"
        "if(kc)kc.textContent='无交点 · 外离距离 '+(d-r).toFixed(1);}"
        "var st=d<r?'d < r 相交':(d===r?'d = r 相切':'d > r 相离');"
        "if(out)out.textContent='状态: '+st;}"
        "if(sl){sl.addEventListener('input',upd);sl.addEventListener('change',upd);}"
        "if(btn)btn.addEventListener('click',function(){if(sl)sl.value='"
        + f"{d_val:.1f}"
        + "';upd();});upd();})();"
    )
    return _doc(
        register="blueprint",
        title="圆的垂径定理、圆周角双解与切线判定",
        subtitle="比较 d 与 r，观察动弦的长度和固定弦两侧的圆周角",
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
        [("all", "全部"), ("front", "主视"), ("left", "左视"), ("top", "俯视")],
        view_focus,
    )
    # Leading spaces align the rows. Fold adjacent squares through 90° to read opposite faces.
    nets = {
        "141": [
            [" 上", "左前右后", " 下"],
            ["上", "前右后左", "下"],
            ["上", "左前右后", " 下"],
            ["上", "后左前右", "  下"],
            ["上", "右后左前", "   下"],
            [" 上", "后左前右", "  下"],
        ],
        "231": [
            ["右上", " 后左前", "   下"],
            ["后上", " 左前右", "  下"],
            ["左上", " 前右后", " 下"],
        ],
        "222": [["后上", " 左前", "  下右"]],
        "33": [["后左前", "  下右上"]],
    }
    compact = """<style>
#snv-panel .lk-seg{border-radius:10px}
@media(max-width:520px){
  #snv-panel .lk-seg{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));width:100%}
  #snv-panel #snv-mode{grid-template-columns:1fr 1fr}
  #snv-panel .lk-seg button{padding:6px 2px}
  .frame:not(.lk-expanded) .ve-svg text{font-size:26px}
  .frame:not(.lk-expanded) #snv-cells text{font-size:30px}
}
</style>"""
    body = f"""<section class="ctrl-bar" id="snv-panel">
  {seg_mode}
  {seg_pat}
  <button type="button" id="snv-next" aria-label="切换到下一张正方体展开图">下一张展开图</button>
  <label for="snv-show" id="snv-show-label"><input type="checkbox" id="snv-show" checked> 显示相对面</label>
  {seg_view}
  <button type="button" id="snv-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <div class="lk-kpi" id="snv-set"><span>构型</span><strong id="snv-k-p">{pattern} 型</strong></div>
  <div class="lk-kpi" id="snv-key"><span>编号</span><strong id="snv-k-r">折叠后同色面相对</strong></div>
  <div class="lk-kpi" id="snv-view-key"><span>投影</span><strong id="snv-k-v">长对正 · 高平齐 · 宽相等</strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 426" role="img" aria-label="正方体展开图相对面与立体图形三视图">
      <title>立体展开图与三视图投影实验室</title>
      <desc>交互切换 1-4-1/2-3-1/2-2-2/3-3 展开图相对面配对与主视左视俯视投影</desc>
      {_defs_4layer("snv")}
      <rect x="0" y="0" width="640" height="426" fill="url(#snv-dots)"></rect>
      <g id="snv-g-net" data-s="1">
        <text class="th" id="snv-net-title" x="180" y="58" text-anchor="middle">正方体展开图</text>
        <g id="snv-cells"></g>
        <rect x="346" y="88" width="288" height="210" rx="10" fill="var(--surface)" stroke="var(--border-bright)" stroke-width="1.6"/>
        <text class="th" id="snv-pair-title" x="490" y="121" text-anchor="middle">相对面</text>
        <text class="ts lk-halo" id="snv-pair1" x="490" y="159" text-anchor="middle">上 ↔ 下</text>
        <text class="ts lk-halo" id="snv-pair2" x="490" y="195" text-anchor="middle">前 ↔ 后</text>
        <text class="ts lk-halo" id="snv-pair3" x="490" y="231" text-anchor="middle">左 ↔ 右</text>
        <text class="ve-el lk-halo" id="snv-rule" x="490" y="274" text-anchor="middle">沿公共边折起 90°</text>
      </g>
      <g id="snv-g-views" style="display:none" data-s="2">
        <g id="snv-v-front">
          <rect x="92" y="76" width="128" height="112" rx="0" fill="var(--surface)" stroke="var(--text)" stroke-width="2"></rect>
          <path d="M92 132 H220 M156 76 V188" stroke="var(--info)" stroke-width="1.8"></path>
          <text class="th" x="156" y="218" text-anchor="middle">主视 长×高</text>
        </g>
        <g id="snv-v-left">
          <rect x="278" y="76" width="100" height="112" rx="0" fill="var(--surface)" stroke="var(--text)" stroke-width="2"></rect>
          <path d="M278 132 H378" stroke="var(--accent)" stroke-width="1.8"></path>
          <text class="th" x="328" y="218" text-anchor="middle">左视 宽×高</text>
        </g>
        <g id="snv-v-top">
          <rect x="92" y="236" width="128" height="100" rx="0" fill="var(--surface)" stroke="var(--text)" stroke-width="2"></rect>
          <path d="M156 236 V336" stroke="var(--ok)" stroke-width="1.8"></path>
          <text class="th" x="156" y="366" text-anchor="middle">俯视 长×宽</text>
        </g>
        <line x1="220" y1="132" x2="278" y2="132" stroke="var(--border-bright)" stroke-dasharray="4 3" stroke-width="1.4"/>
        <line x1="92" y1="188" x2="92" y2="236" stroke="var(--border-bright)" stroke-dasharray="4 3" stroke-width="1.4"/>
        <rect x="404" y="96" width="216" height="196" rx="10" fill="var(--surface)" stroke="var(--border-bright)" stroke-width="1.6"/>
        <text class="th" x="512" y="128" text-anchor="middle">尺寸对应</text>
        <text class="ts" x="512" y="166" text-anchor="middle">主俯 长对正</text>
        <text class="ts" x="512" y="200" text-anchor="middle">主左 高平齐</text>
        <text class="ts" x="512" y="234" text-anchor="middle">俯左 宽相等</text>
        <text class="ve-el" x="512" y="270" text-anchor="middle">对应尺寸相同</text>
      </g>
      <text class="th" id="snv-foot" x="320" y="408" text-anchor="middle">折叠后同色面相对</text>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>取消勾选“显示相对面”，先猜哪两格相对，再勾选核验。切到三视图，比较每两幅图共有的尺寸。</figcaption>
  <ol class="ve-cap">
    <li>旋转、翻转后能重合的图算同一种。正方体有 11 种展开图，1-4-1 型有 6 种，2-3-1 型有 3 种，另两型各 1 种。</li>
    <li>在有效展开图中，连续排成直线的三格，首尾两格折起后相对。若不在同一直线上，可沿公共边逐格折起找与它平行的另一面。</li>
    <li>图中四个相同的长方体紧靠在一起，沿长度方向排成两列，沿高度方向叠成两层。主视图和俯视图的长对正，主视图和左视图的高平齐，左视图和俯视图的宽相等。</li>
  </ol>
</figure>"""
    js = (
        "(function(){var sm=document.getElementById('snv-mode'),sp=document.getElementById('snv-pat'),sv=document.getElementById('snv-view'),"
        "gn=document.getElementById('snv-g-net'),gv=document.getElementById('snv-g-views'),cells=document.getElementById('snv-cells'),"
        "kp=document.getElementById('snv-k-p'),kr=document.getElementById('snv-k-r'),kv=document.getElementById('snv-k-v'),"
        "next=document.getElementById('snv-next'),index=0,"
        "vf=document.getElementById('snv-v-front'),vl=document.getElementById('snv-v-left'),vt=document.getElementById('snv-v-top'),"
        "ft=document.getElementById('snv-foot'),btn=document.getElementById('snv-reset');"
        "var md=" + _js_str(mode) + ",pt=" + _js_str(pattern) + ",vw=" + _js_str(view_focus) + ";"
        # These letters are structural face IDs. Protect them from text localization.
        "var nets=" + json.dumps(nets, ensure_ascii=True) + ";"
        "var sides=" + json.dumps("上下前后左右", ensure_ascii=True) + ";"
        "var show=document.getElementById('snv-show');"
        "function visible(id,on){var el=document.getElementById(id);if(el&&el.style)el.style.display=on?'':'none';}"
        "var NS=(document.querySelector('svg')||{}).namespaceURI||'';"
        "function syncGrp(el,val){if(!el)return;el.querySelectorAll('button').forEach(function(b){b.setAttribute('aria-pressed',b.getAttribute('data-val')===val?'true':'false');});}"
        "function upd(){if(gn)gn.style.display=md==='cube_net'?'inline':'none';if(gv)gv.style.display=md==='three_view'?'inline':'none';"
        "var net=md==='cube_net',reveal=show.checked,families={'141':'1-4-1','231':'2-3-1','222':'2-2-2','33':'3-3'};"
        "['snv-pat','snv-next','snv-show-label','snv-set','snv-key'].forEach(function(id){visible(id,net);});"
        "visible('snv-view',!net);visible('snv-view-key',!net);next.disabled=!net;"
        "kp.textContent=families[pt]+' · '+(index+1)+'/'+nets[pt].length;"
        "kr.textContent=reveal?(en?en.revealed:'同色面相对'):(en?en.predict:'试找三对相对面');"
        "var labels=en?en.views:{front:'主视图',left:'左视图',top:'俯视图',all:'长对正 · 高平齐 · 宽相等'};"
        "kv.textContent=labels[vw];"
        "if(cells){while(cells.firstChild)cells.removeChild(cells.firstChild);"
        "var rows=nets[pt][index],arr=[],numbers=[],sz=62,width=Math.max.apply(null,rows.map(function(row){return row.length;}));"
        "var ox=178-width*sz/2,oy=195-rows.length*sz/2;"
        "rows.forEach(function(row,y){row.split('').forEach(function(face,x){if(face!==' '){"
        "var code=sides.indexOf(face);numbers[code]=arr.length+1;"
        "arr.push([x,y,arr.length+1,reveal?['acc','info','ok'][Math.floor(code/2)]:'']);}});});"
        "var hidden=en?en.clues:['选一个面','沿边折起邻面','哪一格与它相对？'];"
        "function faceName(k){return (en?en.faces[k]:sides[k])+' '+numbers[k];}"
        "for(var pair=0;pair<3;pair++){var id='snv-pair'+(pair+1);"
        "document.getElementById(id).textContent=reveal?faceName(2*pair)+' ↔ '+faceName(2*pair+1):hidden[pair];}"
        "document.getElementById('snv-pair-title').textContent=reveal?(en?en.pairs:'相对面'):(en?en.tryIt:'折一折');"
        "var cols={'acc':'url(#snv-g-acc)','info':'url(#snv-g-info)','ok':'url(#snv-g-ok)'};"
        "var strk={'acc':'var(--accent)','info':'var(--info)','ok':'var(--ok)'};"
        "for(var i=0;i<arr.length;i++){var item=arr[i],rx=ox+item[0]*sz,ry=oy+item[1]*sz;"
        "var r=document.createElementNS(NS,'rect');r.setAttribute('x',String(rx));r.setAttribute('y',String(ry));"
        "r.setAttribute('width',String(sz));r.setAttribute('height',String(sz));r.setAttribute('rx','1');"
        "r.setAttribute('fill',cols[item[3]]||'var(--surface)');r.setAttribute('stroke',strk[item[3]]||'var(--text)');r.setAttribute('stroke-width','2');"
        "var tx=document.createElementNS(NS,'text');tx.setAttribute('x',String(rx+sz/2));tx.setAttribute('y',String(ry+sz/2+9));"
        "tx.setAttribute('text-anchor','middle');tx.setAttribute('class','th');tx.style.fill='var(--text)';tx.textContent=item[2];"
        "cells.appendChild(r);cells.appendChild(tx);}}"
        "var vmap={front:vf,left:vl,top:vt};"
        "for(var k in vmap){var g=vmap[k];if(g){var rc=g.querySelector('rect');var on=(vw==='all'||vw===k);"
        "if(rc){rc.setAttribute('stroke',on&&vw!=='all'?'var(--accent)':'var(--text)');rc.setAttribute('stroke-width',on&&vw!=='all'?'3':'2');rc.setAttribute('opacity',on?'1':'0.35');}}}"
        "if(ft)ft.textContent=net?(en?en.foot:'相对面没有公共棱，也没有公共顶点'):labels.all;}"
        "show.addEventListener('change',upd);"
        "function wire(el,setFn){if(!el)return;el.addEventListener('click',function(e){var b=e.target.closest('button');if(!b)return;setFn(b.getAttribute('data-val')||'');syncGrp(sm,md);syncGrp(sp,pt);syncGrp(sv,vw);upd();});}"
        "wire(sm,function(v){if(v)md=v;});wire(sp,function(v){if(v){pt=v;index=0;}});wire(sv,function(v){if(v)vw=v;});"
        "next.addEventListener('click',function(){var order=['141','231','222','33'];index++;"
        "if(index>=nets[pt].length){index=0;pt=order[(order.indexOf(pt)+1)%order.length];}syncGrp(sp,pt);upd();});"
        "if(btn)btn.addEventListener('click',function(){index=0;show.checked=show.defaultChecked;md="
        + _js_str(mode)
        + ";pt="
        + _js_str(pattern)
        + ";vw="
        + _js_str(view_focus)
        + ";syncGrp(sm,md);syncGrp(sp,pt);syncGrp(sv,vw);upd();});"
        "syncGrp(sm,md);syncGrp(sp,pt);syncGrp(sv,vw);upd();})();"
    )
    return _doc(
        register="blueprint",
        title="正方体展开图与三视图",
        subtitle="从 11 种展开图中找相对面，再核对三视图中的长、宽、高",
        body_html=compact + body,
        script_js=_math_script("math_solid_net_view_v1", js),
    )
