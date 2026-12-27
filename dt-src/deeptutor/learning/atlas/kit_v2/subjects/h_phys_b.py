"""High School Physics Kit v2 interactive template builders — Part B (4 templates)."""

from __future__ import annotations

import html
import re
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
from .h_phys_labels import _FIELDS_AND_WAVES as _LAB_TERMS

_CONTROLS = """
(function() {
  var en=document.documentElement.lang==='en';
  function say(cn,eng){return en?eng:cn;}
  function by(id){return document.getElementById(id);}
  function val(id){return Number(by(id).value);}
  function txt(id,t){by(id).textContent=t;}
  function attrs(id,data){
    var e=by(id);
    Object.keys(data).forEach(function(k){e.setAttribute(k,data[k]);});
  }
  function show(id,on){by(id).style.display=on?'':'none';}
  function move(id,x,y){attrs(id,{x:x,y:y});}
  function ln(id,x,y,X,Y){attrs(id,{x1:x,y1:y,x2:X,y2:Y});}
  function dot(id,x,y){attrs(id,{cx:x,cy:y});}
  function pt(x,y){return x.toFixed(3)+' '+y.toFixed(3);}
  function draw(id,d){by(id).setAttribute('d',d);}
  function arr(id,x,y,dx,dy){
    show(id,Math.hypot(dx,dy)>1e-7);
    draw(id,'M'+pt(x,y)+' L'+pt(x+dx,y+dy));
  }
  function toggle(id,on){
    by(id).setAttribute('aria-pressed',on?'true':'false');
    if(on)by(id).classList.add('is-on');else by(id).classList.remove('is-on');
  }
  function syncTracks(){
    document.querySelectorAll('input.lk-slider').forEach(function(e){
      if(+e.max>+e.min)e.style.setProperty('--pct',((e.value-e.min)*100/(e.max-e.min)).toFixed(1)+'%');
    });
  }
  function listen(id,fn){by(id).addEventListener('click',function(){fn();syncTracks();});}
  function num(v,n){return (Math.abs(v)<0.5*Math.pow(10,-n)?0:v).toFixed(n);}
  function segment(id,render){
    var buttons=Array.from(by(id).querySelectorAll('button'));
    var selected=buttons.find(function(b){return b.getAttribute('aria-pressed')==='true';})||
      by(id).querySelector('button[aria-pressed="true"]')||buttons[0];
    var start=selected;
    function choose(option){
      selected=option;
      buttons.forEach(function(el){el.setAttribute('aria-pressed',el===option?'true':'false');});
    }
    buttons.forEach(function(el){el.addEventListener('click',function(){choose(el);render();});});
    return {value:function(){return selected.getAttribute('data-val');},reset:function(){choose(start);}};
  }
  function controls(range,reset,render,restore){
    var keys=range.split(' '),values=keys.map(function(k){return by(k).value;});
    keys.forEach(function(k){
      by(k).addEventListener('input',render);
      by(k).addEventListener('change',render);
    });
    listen(reset,function(){
      keys.forEach(function(k,i){by(k).value=values[i];});
      if(restore)restore();
      render();
    });
    render();
  }
"""


def _experiment(
    labels: dict[str, str],
    params: dict[str, Any],
    *,
    register: str,
    title: str,
    subtitle: str,
    body_html: str,
    script_js: str,
) -> str:
    """Keep physics controls and readouts usable in a narrow study panel."""

    def tag(match: re.Match[str]) -> str:
        head, content = match.groups()
        label = labels.get(html.unescape(content.strip()))
        if not label:
            return match[0]
        attr = ' data-en-label="' + html.escape(label) + '"'
        if head.startswith("<input"):
            return head + "><span" + attr + ">" + content + "</span>"
        return head + attr + ">" + content

    def aria(match: re.Match[str]) -> str:
        label = labels.get(html.unescape(match[1]))
        return match[0] + (' data-en-aria="' + html.escape(label) + '"' if label else "")

    if params.get("subtitle_zh") and params.get("subtitle_zh") != subtitle:
        # The host replaces the subtitle with a lesson prompt. Keep the model assumptions.
        body_html = f'<p class="lab-conditions">{html.escape(subtitle)}</p>' + body_html
    body_html = re.sub(
        r'(<span class="fig-n"></span>)([^<>]+)(?=</figcaption>)',
        r"\1<span>\2</span>",
        body_html,
    )
    body_html = re.sub(r"(<[a-zA-Z][^<>]*)>([^<>]+)(?=<)", tag, body_html)
    body_html = re.sub(r' aria-label="([^"]+)"', aria, body_html)
    caption = labels.get(str(params.get("subtitle_zh") or ""), labels.get(subtitle))
    heading = labels.get(str(params.get("title_zh") or title))
    terms = """var labEnglish = !!(document.documentElement && document.documentElement.lang === 'en');
document.querySelectorAll('.frame').forEach(function(frame, i) {
  if (!document.createElement || !frame.parentNode || !frame.querySelector('.ve-svg')) return;
  var button = document.createElement('button');
  button.type = 'button';
  button.className = 'lab-zoom';
  button.id = 'lab-zoom-' + i;
  frame.parentNode.insertBefore(button, frame);
  function size(large) {
    frame.classList.toggle('lab-large', large);
    button.setAttribute('aria-pressed', large ? 'true' : 'false');
    button.textContent = large ? (labEnglish ? 'Fit to width' : '适应宽度') :
      (labEnglish ? 'Enlarge and scroll' : '放大图，左右滑动查看');
    if (large) frame.setAttribute('tabindex', '0');
    else { frame.removeAttribute('tabindex'); frame.scrollLeft = 0; }
  }
  button.addEventListener('click', function(){size(!frame.classList.contains('lab-large'));});
  document.querySelectorAll('[data-go="reset"]').forEach(function(b){b.addEventListener('click', function(){size(false);});});
  size(false);
});
if (labEnglish) {
  document.querySelectorAll('[data-en-label]').forEach(function(node) {
    if (!node.firstChild || node.firstChild.nodeType !== 3) {
      node.insertBefore(document.createTextNode(''), node.firstChild);
    }
    node.firstChild.nodeValue = node.getAttribute('data-en-label') + (node.children.length ? ' ' : '');
  });
  document.querySelectorAll('[data-en-aria]').forEach(function(node) {
    node.setAttribute('aria-label', node.getAttribute('data-en-aria'));
  });
"""
    if heading:
        terms += (
            "  document.title = document.querySelector('.kit-head h1').textContent = "
            + _js_str(heading)
            + ";\n"
        )
    if caption:
        terms += "  document.querySelector('.kit-sub').textContent = " + _js_str(caption) + ";\n"
    responsive = """<style>
.ve-steps {min-width:0;grid-template-columns:minmax(0,1fr)}
.lab-zoom {justify-self:start;background:var(--surface);color:var(--text);border:1px solid var(--border);
  font:inherit;font-size:13px;min-height:36px;padding:6px 12px;border-radius:9px;cursor:pointer}
.lab-zoom[aria-pressed=true] {color:var(--accent);border-color:currentColor}
.frame.lab-large {overflow-x:auto;min-width:0;max-width:100%;overscroll-behavior-x:contain}
.frame.lab-large .ve-svg {min-width:640px;width:135%;max-width:none}
.lab-conditions {font-size:13px;line-height:1.55;margin:0 0 8px;overflow-wrap:anywhere}
.ctrl-bar .lk-slider:focus-visible {outline:2px solid var(--info);outline-offset:6px}
.ctrl-bar button[aria-pressed="true"] {outline:1px solid var(--accent);color:var(--accent);background:var(--accent-dim)}
.ctrl-bar .lk-seg {border-radius:12px}
@media(max-width:480px) {
  .kit-card, .ve-steps {grid-template-columns:minmax(0,1fr)}
  .ctrl-bar label, .lk-kpi {max-width:100%;box-sizing:border-box;flex-wrap:wrap;gap:4px}
  .ctrl-bar .lk-slider {max-width:100%;margin-block:8px}
  .ctrl-bar button {min-height:32px}
  .readout .pill {max-width:100%;overflow-wrap:anywhere}
}
</style>"""
    return _doc(
        register=register,
        title=title,
        subtitle=subtitle,
        body_html=responsive + body_html,
        script_js=terms + "}\n" + _CONTROLS + script_js + "\n})();",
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
    body = f"""<section class="ctrl-bar">
  {seg_bnd}
  {seg_mode}
  <label for="mb-v">轨道半径 R <strong id="mb-vv">{v_sc} mm</strong>
    <input id="mb-v" class="lk-slider" type="range" min="30" max="120" value="{v_sc}" aria-label="调整速率对应的半径"></label>
  <label for="mb-a">入射角 α <strong id="mb-av">{alpha}°</strong>
    <input id="mb-a" class="lk-slider" type="range" min="0" max="75" value="{alpha}" aria-label="改变入射角"></label>
  <label id="mb-dctrl" for="mb-d">条带宽度 <strong id="mb-dv">64 mm</strong>
    <input id="mb-d" class="lk-slider" type="range" min="1" max="240" step="any" value="64" aria-label="改变平行线间距"></label>
  <button id="mb-tangent" type="button">调至相切</button>
  <button id="mb-negative" type="button" aria-pressed="false">负电荷</button>
  <button id="mb-outward" type="button" aria-pressed="false">磁场向外</button>
  <button type="button" id="mb-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <span class="lk-kpi" id="mb-out1">圆心角与飞行时间</span>
  <span class="lk-kpi" id="mb-out2">出射边界</span>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 474" role="img" aria-label="有界匀强磁场中带电粒子圆弧与速度方向">
      <title>用速度的垂线确定圆心</title>
      <desc>蓝箭头为入射速度，绿箭头为出射速度。磁场只画在指定区域内。</desc>
      {_defs_4layer("pmbc")}
      <defs>
        <clipPath id="pmbc-plot-clip"><rect x="6" y="6" width="628" height="432"/></clipPath>
        <pattern id="mb-cross" patternUnits="userSpaceOnUse" width="27" height="27">
          <rect width="27" height="27" fill="var(--info)" opacity="0.13"/>
          <path d="M10 10 L17 17 M10 17 L17 10" stroke="var(--info)" stroke-width="1.8"/>
        </pattern>
        <pattern id="mb-dot" patternUnits="userSpaceOnUse" width="27" height="27">
          <rect width="27" height="27" fill="var(--info)" opacity="0.13"/>
          <circle cx="13.5" cy="13.5" r="2.5" fill="var(--info)"/>
        </pattern>
      </defs>
      <rect width="640" height="474" fill="url(#pmbc-dots)"/>
      <g clip-path="url(#pmbc-plot-clip)">
        <g data-s="1" stroke="var(--info)" stroke-width="2" fill="url(#mb-cross)">
          <rect id="mb-reg" x="280" y="0" width="360" height="444" opacity="0.65"/>
          <circle id="mb-creg" cx="376" cy="222" r="96" opacity="0.65" style="display:none"/>
        </g>
        <g data-s="2" data-ref="orbit">
          <path id="mb-scale" stroke="var(--text)" stroke-dasharray="7 4" stroke-width="1.5"/>
          <circle id="mb-rotate" cx="280" cy="222" r="56" fill="none" stroke="var(--text)" stroke-dasharray="7 4" stroke-width="1.5"/>
          <line id="mb-rad" x1="280" y1="222" x2="240" y2="182" stroke="var(--text)" stroke-width="1.6"/>
          <circle id="mb-halo" cx="240" cy="182" r="18" fill="url(#pmbc-halo)"/>
          <circle id="mb-ctr" cx="240" cy="182" r="4" fill="var(--text)"/>
          <circle id="mb-arc" cx="240" cy="182" r="56" fill="none" stroke="var(--accent)" stroke-width="1.8" stroke-dasharray="3 5"/>
          <path id="mb-traj" fill="none" stroke="var(--accent)" stroke-width="3.6" d="M280 222"/>
          <circle id="mb-tpt" cx="331.2" cy="182" r="5" fill="var(--risk)"/>
          <line id="mb-vvec" x1="280" y1="222" x2="298" y2="204" stroke="var(--info)" stroke-width="2.2" marker-end="url(#pmbc-ah-info)"/>
          <line id="mb-exit" x1="280" y1="143" x2="262" y2="125" stroke="var(--ok)" stroke-width="2.2" marker-end="url(#pmbc-ah-ok)"/>
          <circle id="mb-in" cx="280" cy="222" r="3.5" fill="var(--info)"/>
          <circle id="mb-outpt" cx="280" cy="143" r="3.5" fill="var(--ok)"/>
        </g>
      </g>
      <g data-s="3">
        <text class="th" id="mb-olbl" x="34" y="54">B ×</text>
        <text class="th" id="mb-q" x="34" y="88">q &gt; 0</text>
        <text class="th" id="mb-th-txt" x="320" y="462" text-anchor="middle">轨迹圆心角</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>蓝箭头从左边界入射，方向与水平向右的夹角为 α，0° 表示正入射。绿色为出射速度。橙色实线为轨迹，虚线补全圆。× 向里，点向外。</figcaption>
  <ol class="ve-cap">
    <li>粒子垂直磁场入射，只受磁场力，R = mv/(|q|B)，T = 2πm/(|q|B)。θ 取实际扫过的圆心角，大于半圈时也按走过的弧长计时。</li>
    <li>放缩圆时固定入射方向，观察圆心怎样沿黑色虚线移动。旋转圆时固定速率，改变入射角，黑色辅助圆给出圆心所在的位置。</li>
    <li id="mb-size">圆形磁场半径 120 mm</li>
    <li>相切时若边界仍有磁场，粒子沿弧线返回。圆形磁场中，可从两圆的第二个交点作切线找到出射方向。</li>
    <li>速度转过的角度等于半径转过的角度。取与所经弧对应的弦切角时，圆心角是该角的两倍。</li>
  </ol>
</figure>
<div class="readout"><span class="pill" id="mb-geom">几何关系</span></div>"""
    js = """
  var edges=segment('mb-bnd',render),family=segment('mb-mode',render),neg=false,out=false;
  var unit=Math.PI/180,metres=false;
  function lengthLabel(v){return metres?Number(num(v*0.04,6))+' m':Number(num(v,4))+' mm';}
  function sense(){return neg===out?1:-1;}
  function widthLimit(){return val('mb-v')*(1-sense()*Math.sin(val('mb-a')*unit));}
  function render(){
    var circle=edges.value()==='circle',strip=edges.value()==='parallel',rot=family.value()==='rotate';
    var R=val('mb-v'),alpha=val('mb-a')*unit,w=val('mb-d'),sig=sense(),a=sig*alpha;
    var c=Math.cos(a),s=Math.sin(a),reach=widthLimit(),hit=strip&&reach>w+1e-9;
    var touch=strip&&Math.abs(reach-w)<=1e-9;
    var th=circle?2*Math.atan2(120*c,R+120*s):hit?Math.asin(s+w/R)-a:Math.PI-2*a;
    var r=0.8*R,x=280,y=222,cx=x-r*s,cy=y-sig*r*c,b=a+th;
    var ex=cx+r*Math.sin(b),ey=cy+sig*r*Math.cos(b),theta=String(+num(th/unit,4))+'°';
    var ink=out?'url(#mb-dot)':'url(#mb-cross)';
    toggle('mb-negative',neg);toggle('mb-outward',out);
    show('mb-dctrl',strip);show('mb-tangent',strip);
    txt('mb-vv',lengthLabel(R));txt('mb-av',val('mb-a')+'°');txt('mb-dv',lengthLabel(w));
    txt('mb-size',say('圆形磁场半径 ','Field radius ')+lengthLabel(120));
    txt('mb-olbl',out?'B •':'B ×');txt('mb-q',neg?'q < 0':'q > 0');
    show('mb-reg',!circle);show('mb-creg',circle);attrs('mb-creg',{fill:ink});
    attrs('mb-reg',{width:strip?0.8*w:360,fill:ink});
    show('mb-rotate',rot);show('mb-scale',!rot);
    draw('mb-scale','M280 222 L'+pt(x-96*s,y-sig*96*c));attrs('mb-rotate',{r:r});
    ln('mb-rad',x,y,cx,cy);dot('mb-ctr',cx,cy);dot('mb-halo',cx,cy);
    attrs('mb-arc',{cx:cx,cy:cy,r:r});
    draw('mb-traj','M280 222 A'+pt(r,r)+' 0 '+(th>Math.PI?1:0)+' '+(sig<0?1:0)+' '+pt(ex,ey));
    dot('mb-outpt',ex,ey);show('mb-tpt',touch);dot('mb-tpt',cx+r,cy);
    ln('mb-vvec',x,y,x+24*c,y-sig*24*s);
    ln('mb-exit',ex,ey,ex+24*Math.cos(b),ey-sig*24*Math.sin(b));
    txt('mb-th-txt',(sig>0?say('逆时针','CCW'):say('顺时针','CW'))+'   θ = '+theta);
    txt('mb-out1','θ = '+theta+' | t/T = '+num(th/(2*Math.PI),5));
    var msg=circle?say('圆周出射','Circular exit'):hit?say('穿过右界','Crosses right'):
      touch?say('相切后返回左界','Grazes then returns'):say('返回左界','Returns to left');
    txt('mb-out2',msg+' · '+theta+' | R = '+lengthLabel(R));
    txt('mb-geom',circle?(R===120?say('等半径，出射速度竖直','Equal radii, vertical exit'):
      say('圆形边界，两圆半径不同','Two circles with unequal radii')):strip?
      say('完整圆最远可深入 ','Full-circle reach ')+lengthLabel(reach):
      (sig>0?'θ = 180° − 2α':'θ = 180° + 2α'));
  }
  listen('mb-negative',function(){neg=!neg;render();});
  listen('mb-outward',function(){out=!out;render();});
  listen('mb-tangent',function(){by('mb-d').value=widthLimit();render();});
  // Counterexample values are in metres. Rescale every length, preserving geometric similarity.
  window.__lkSetParams=function(p){
    if(!p||!Number.isFinite(p.R_m)||p.R_m<1.8||p.R_m>3.2||Math.abs(p.R_m*5-Math.round(p.R_m*5))>1e-8)return;
    metres=true;
    by('mb-v').value=Number((p.R_m/0.04).toFixed(6));
    by('mb-a').value=45;
    neg=out=false;
    by('mb-bnd').querySelector('[data-val="single"]').click();
    render();
  };
  window.addEventListener('load',function(){
    var tag=document.querySelector('meta[name="lucern-kit-nonce"]');
    if(tag&&window.parent!==window)window.parent.postMessage({
      type:'lk:ready',v:2,nonce:tag.content,kit_id:'phys_mag_boundary_circle_v1',
      engine:'html_kit_v2',capabilities:['set-params']
    },'*');
  });
  controls('mb-a mb-v mb-d','mb-reset',render,function(){metres=neg=out=false;edges.reset();family.reset();});
"""
    return _experiment(
        _LAB_TERMS,
        params,
        register="blueprint",
        title="有界磁场中的圆弧与出口",
        subtitle="固定电荷量大小与磁感应强度。改变半径、入射角或方向，观察转向和飞行时间。",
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
        [
            ("pull", "恒力拉单杆"),
            ("coast", "初速减速"),
            ("cap", "含容导轨"),
            ("double", "双杆耦合"),
        ],
        mode,
    )
    body = f"""<section class="ctrl-bar">
  {seg_mode}
  <label for="em-b">磁感应强度 <strong id="em-bv">{b_val:g} T</strong>
    <input class="lk-slider" id="em-b" type="range" min="5" max="20" step="any" value="{b_val * 10}" aria-label="调整磁感应强度"></label>
  <label id="em-r-lbl" for="em-r">总电阻 <strong id="em-rv">{r_val:g} Ω</strong>
    <input class="lk-slider" id="em-r" type="range" min="1" max="10" step="any" value="{r_val}" aria-label="调整总电阻"></label>
  <label id="em-f-lbl" for="em-f">外力 <strong id="em-fv">{f_val:g} N</strong>
    <input class="lk-slider" id="em-f" type="range" min="2" max="12" step="any" value="{f_val}" aria-label="调整恒定外力"></label>
  <label for="em-time">时刻 <strong id="em-timev">t</strong>
    <input class="lk-slider" id="em-time" type="range" min="0" max="100" value="25" aria-label="从初态移动到图示末时刻"></label>
  <button id="em-rev" type="button" aria-pressed="false">磁场向外</button>
  <button type="button" id="em-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <div class="lk-kpi"><span>磁感应强度</span><strong id="em-k-b">{b_val:g} T</strong></div>
  <div class="lk-kpi"><span>右杆速度</span><strong id="em-k-v">m/s</strong></div>
  <div class="lk-kpi"><span>累计通过电荷</span><strong id="em-k-q">C</strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 408" role="img" aria-label="俯视导轨和速度时间曲线">
      <title>从切割运动到电路和安培力反馈</title>
      <desc>左边是导轨连接和电流方向，右边是杆的速度曲线和当前时刻点。</desc>
      {_defs_4layer("em")}
      <rect width="640" height="408" fill="url(#em-dots)"></rect>
      <g data-s="1">
        <path d="M56 96 H279 M56 288 H279" stroke="var(--text)" stroke-width="3"></path>
        <g id="em-res">
          <path d="M56 96 V161 M56 223 V288" stroke="var(--text)" stroke-width="3"></path>
          <rect x="44" y="161" width="24" height="62" fill="var(--surface)" stroke="var(--text)" stroke-width="2.4"/>
          <text class="th" x="21" y="198">R</text>
        </g>
        <g id="em-cap" style="display:none">
          <path d="M56 96 V183 H30 H82 M56 288 V201 H30 H82" stroke="var(--text)" stroke-width="3" fill="none"></path>
          <text class="th" x="11" y="198">C</text>
        </g>
        <line id="em-rod1" x1="207" y1="87" x2="207" y2="297" stroke="var(--accent)" stroke-width="5"></line>
        <line id="em-rod2" x1="56" y1="87" x2="56" y2="297" stroke="var(--info)" stroke-width="5"></line>
        <line id="em-fvec" x1="207" y1="165" x2="268" y2="165" stroke="var(--ok)" stroke-width="3" marker-end="url(#em-ah-ok)"></line>
        <line id="em-famp" x1="207" y1="221" x2="153" y2="221" stroke="var(--risk)" stroke-width="2.6" marker-end="url(#em-ah-risk)"></line>
        <line id="em-famp2" x1="56" y1="221" x2="110" y2="221" stroke="var(--risk)" stroke-width="2.6" marker-end="url(#em-ah-risk)"></line>
        <line id="em-icur" x1="167" y1="96" x2="99" y2="96" stroke="var(--info)" stroke-width="3" marker-end="url(#em-ah-info)"></line>
        <text class="ve-el" id="em-dir" x="135" y="52" text-anchor="middle">B ×</text>
        <text class="ts" id="em-flbl" x="242" y="146" text-anchor="middle">F</text>
        <text class="th" id="em-falbl" x="134" y="253" text-anchor="middle">Fₘ</text>
        <text class="ts" id="em-load" x="142" y="340" text-anchor="middle">回路</text>
      </g>
      <g data-s="2" data-ref="vtcurve">
        <path d="M340 320 H600" stroke="var(--text)" stroke-width="2" marker-end="url(#em-ah-txt)"></path>
        <path d="M340 320 V76" stroke="var(--text)" stroke-width="2" marker-end="url(#em-ah-txt)"></path>
        <line id="em-vasy" x1="340" y1="118" x2="584" y2="118" stroke="var(--text-dim)" stroke-width="2" stroke-dasharray="5 4"></line>
        <path id="em-vt1" d="M340 320" fill="none" stroke="var(--accent)" stroke-width="3"></path>
        <path id="em-vt2" d="M340 320" fill="none" stroke="var(--info)" stroke-width="3"></path>
        <circle id="em-now1" r="5" cx="340" cy="320" fill="var(--accent)"/>
        <circle id="em-now2" r="5" cx="340" cy="320" fill="var(--info)"/>
        <text class="ts" x="611" y="325">t</text>
        <text class="ts" x="320" y="82">v</text>
        <text class="ts" x="325" y="326">0</text>
        <text class="ts" id="em-y" x="360" y="93">速度标尺</text>
        <text class="ts" id="em-x" x="583" y="349" text-anchor="end">时间标尺</text>
        <path d="M332 118 H340 M584 320 V328" stroke="var(--text)" stroke-width="2"></path>
      </g>
      <g data-s="3">
        <text class="th" id="em-svg-note" x="320" y="390" text-anchor="middle">稳态或过程特征</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span>俯视图只示连接和方向。绿色为外力，红色为安培力，蓝色为电流，逆时针计正。橙线表示右杆速度，蓝线表示左杆速度。切换参数后注意标尺。</figcaption>
  <ol class="ve-cap">
    <li>水平光滑平行导轨足够长，间距 1 m。每杆质量 1 kg。匀强磁场垂直导轨平面。忽略自感，电阻模式只计总电阻 R。</li>
    <li>恒力从静止拉杆，速度趋近 FR/(B²L²)。只给定初速时，杆逐渐减速，焦耳热来自动能。等质量双杆回路总动量守恒，速度逐渐相同。</li>
    <li>含容模式用初始不带电的理想电容代替电阻。全回路电阻为零，电流为 CBLa，恒力做功转为杆的动能和电场能。</li>
  </ol>
</figure>
<div class="readout">
  <span class="pill" id="em-o1">电流和运动</span>
  <span class="pill" id="em-o2">外力功和能量</span>
  <span class="pill" id="em-o3">初始条件</span>
</div>"""
    js = """
  var modes=segment('em-mode',render),reverse=false;
  function coastMagnitude(B){return 10/Math.max(0.1,B);}
  function render(){
    var mode=modes.value(),cap=mode==='cap',pair=mode==='double',pull=mode==='pull',forced=pull||cap;
    var B=(reverse?-1:1)*val('em-b')/10,R=val('em-r'),F=forced?val('em-f'):0;
    var k=(pair?2:1)*B*B/R,a=F/(1+B*B),limit=cap?5:5/k,t=limit*val('em-time')/100;
    var top=cap?5*a:pull?F/k:10;
    function speed(time,right){
      var decay=Math.exp(-k*time);
      if(pair)return 5*(1+(right?decay:-decay));
      if(cap)return a*time;
      return pull?-top*Math.expm1(-k*time):10*decay;
    }
    var v=speed(t,true),u=pair?speed(t,false):0;
    var x=cap?0.5*a*t*t:pull?(F*t-v)/k:(10-v)/k*(pair?2:1);
    var I=cap?B*a:B*(v-u)/R,q=cap?B*v:B*x/R,W=F*x,energy=cap?0.5*q*q:0;
    var K=0.5*(u*u+v*v),heat=cap?0:Math.max(0,W+(forced?0:50)-K);
    txt('em-bv',num(Math.abs(B),3)+' T');txt('em-k-b',num(Math.abs(B),3)+' T');
    txt('em-rv',num(R,3)+' Ω');txt('em-fv',num(val('em-f'),3)+' N');txt('em-timev',num(t,4)+' s');
    txt('em-k-v',num(v,4)+' m/s');txt('em-k-q',num(q,5)+' C');
    txt('em-o1','I = '+num(I,5)+' A | '+say('右杆安培力 ','Right rod force ')+num(-B*I,5)+' N');
    txt('em-o2','W = '+num(W,4)+' J | K = '+num(K,4)+' J | Q = '+num(heat,4)+' J | '+
      say('电场能 ','Stored ')+num(energy,4)+' J');
    txt('em-o3',pair?say('右杆初速 10 m/s，左杆从静止到 ','Initially 10 and 0 m/s. Left rod now ')+num(u,4)+' m/s':
      cap?say('初速为零，电容 1 F。加速度 ','From rest, 1 F. Acceleration ')+num(a,4)+' m/s²':
      pull?say('由静止起动，极限速度 ','From rest, limiting speed ')+num(top,4)+' m/s':
      say('初速 10 m/s，极限位移 ','Initially 10 m/s, limiting distance ')+num(10/k,4)+' m | '+say('最终通过电荷量大小 ','Limiting |q| ')+num(coastMagnitude(Math.abs(B)),4)+' C');
    toggle('em-rev',reverse);txt('em-dir',reverse?'B •':'B ×');
    show('em-r-lbl',!cap);show('em-f-lbl',forced);show('em-fvec',forced);show('em-flbl',forced);
    show('em-res',!cap&&!pair);show('em-cap',cap);show('em-rod2',pair);
    txt('em-load',cap?'C = 1 F, R = 0':pair?say('两杆电阻各占一半','R/2 per rod'):say('左接电阻','Left resistor'));
    var live=Math.abs(I)>1e-12;
    show('em-famp',live);show('em-falbl',live);show('em-famp2',pair&&live);show('em-icur',live);
    ln('em-icur',I>0?167:99,96,I>0?99:167,96);
    txt('em-y',num(top,3)+' m/s');txt('em-x',num(limit,3)+' s');
    txt('em-svg-note',cap?say('含容杆匀加速','Uniform acceleration'):
      pair?say('两杆都趋近 5 m/s','Both approach 5 m/s'):
      pull?say('恒力拉杆，速度趋于稳定','Approaches terminal speed'):say('无外拉力，速度趋近零','Coasts toward rest'));
    show('em-vasy',!cap);var ly=pull?118:pair?219:320;
    ln('em-vasy',340,ly,584,ly);
    function graph(right,index){
      var p=[],id='em-vt'+index,now='em-now'+index;
      show(id,right||pair);show(now,right||pair);
      if(!right&&!pair)return;
      for(var i=0;i<=100;i++){
        p.push((i?'L':'M')+pt(340+2.44*i,320-202*speed(limit*i/100,right)/top));
      }
      draw(id,p.join(' '));dot(now,340+244*t/limit,320-202*speed(t,right)/top);
    }
    graph(true,1);graph(false,2);
  }
  listen('em-rev',function(){reverse=!reverse;render();});
  controls('em-b em-r em-f em-time','em-reset',render,function(){reverse=false;modes.reset();});
"""
    return _experiment(
        _LAB_TERMS,
        params,
        register="instrument",
        title="电磁感应导轨的动力学与能量",
        subtitle="水平向右为正。切换电路或反转磁场，拖动时刻观察杆的运动和能量转化。",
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
    seg_tab = _seg_group(
        "wo-tab",
        "切换波动光学热学面板",
        [("wave", "横波"), ("optics", "折射与全反射"), ("slit", "双缝"), ("thermo", "等温线")],
        tab,
    )
    body = f"""<section class="ctrl-bar">
  {seg_tab}
  <button type="button" id="wo-dir" aria-pressed="{"true" if wdir == "left" else "false"}">向左传播</button>
  <label id="wo-dt-lbl" for="wo-dt">时间差 <strong id="wo-dtv">{dt:g} s</strong>
    <input class="lk-slider" id="wo-dt" type="range" min="0" max="150" step="any" value="{dt * 100}" aria-label="调整时间差"></label>
  <label id="wo-inc-lbl" for="wo-inc">入射角 <strong id="wo-iv">{inc_deg}°</strong>
    <input class="lk-slider" id="wo-inc" type="range" min="0" max="89" step="any" value="{inc_deg}" aria-label="改变与法线的夹角"></label>
  <label id="wo-n-lbl" for="wo-n">介质折射率 <strong id="wo-nv">{n_idx:g}</strong>
    <input class="lk-slider" id="wo-n" type="range" min="120" max="200" step="any" value="{n_idx * 100}" aria-label="调整下方介质折射率"></label>
  <button type="button" id="wo-swap" aria-pressed="false">从上方入射</button>
  <button type="button" id="wo-critical">取临界角</button>
  <label id="wo-lam-lbl" for="wo-lam">波长 <strong id="wo-lamv">600 nm</strong>
    <input class="lk-slider" id="wo-lam" type="range" min="400" max="700" value="600" aria-label="调整光的波长"></label>
  <label id="wo-gap-lbl" for="wo-gap">缝距 <strong id="wo-gapv">0.30 mm</strong>
    <input class="lk-slider" id="wo-gap" type="range" min="20" max="50" value="30" aria-label="调整双缝间距"></label>
  <label id="wo-t-lbl" for="wo-t">温度 <strong id="wo-tv">400 K</strong>
    <input class="lk-slider" id="wo-t" type="range" min="200" max="600" value="400" aria-label="调整过程温度"></label>
  <label id="wo-vol-lbl" for="wo-vol">末体积 <strong id="wo-volv">4 L</strong>
    <input class="lk-slider" id="wo-vol" type="range" min="100" max="500" value="400" aria-label="调整末体积"></label>
  <button type="button" id="wo-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <div class="lk-kpi"><span id="wo-d-label">传播方向</span><strong id="wo-k-d">方向</strong></div>
  <div class="lk-kpi"><span id="wo-c-label">位移</span><strong id="wo-k-c">cm</strong></div>
  <div class="lk-kpi"><span id="wo-s-label">振动速度</span><strong id="wo-k-s">cm/s</strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="横波传播、界面光路、双缝亮纹和等温过程">
      <title>对照时刻、方向和坐标轴</title>
      <desc>横波图固定质点的横坐标。光路以法线为角度基准。双缝标出亮纹中心。等温线下的面积给出功的大小。</desc>
      {_defs_4layer("wo")}
      <rect width="640" height="400" fill="url(#wo-dots)"></rect>
      <g id="wo-g-wave" data-s="1">
        <path d="M64 200 H588 M64 307 V93" fill="none" stroke="var(--text)" stroke-width="2" marker-end="url(#wo-ah-txt)"/>
        <path d="M320 93 V307 M576 196 V206" fill="none" stroke="var(--text)" stroke-dasharray="4 4"/>
        <path id="wo-w0" fill="none" stroke="var(--text)" stroke-width="2.6" d="M64 200"/>
        <path id="wo-w1" fill="none" stroke="var(--accent)" stroke-dasharray="6 4" stroke-width="3" d="M64 200"/>
        <circle id="wo-p" cx="320" cy="200" r="6" fill="var(--accent)"/>
        <path id="wo-pv" d="M320 200 V228" stroke="var(--info)" stroke-width="3" marker-end="url(#wo-ah-info)"/>
        <text id="wo-pdir" class="th" x="320" y="74" text-anchor="middle">P 的振动方向</text>
        <text class="ts" x="45" y="78">y/cm</text>
        <text class="ts" x="593" y="206">x/m</text>
        <text class="ts" x="39" y="127">2</text>
        <text class="ts" x="32" y="285">−2</text>
        <text class="ts" x="320" y="341" text-anchor="middle">P · x = 4 m</text>
        <text class="ts" x="64" y="341" text-anchor="middle">0</text>
        <text class="ts" x="576" y="341" text-anchor="middle">8</text>
      </g>
      <g id="wo-g-opt" data-s="2" style="display:none">
        <rect x="53" y="200" width="534" height="162" fill="url(#wo-g-acc)"/>
        <path d="M53 200 H587 M320 50 V350" stroke="var(--text)" stroke-dasharray="6 3" stroke-width="1.6"/>
        <line id="wo-ri" x1="204" y1="316" x2="320" y2="200" stroke="var(--text)" stroke-width="2.8" marker-end="url(#wo-ah-txt)"/>
        <line id="wo-rb" x1="320" y1="200" x2="436" y2="316" stroke="var(--info)" stroke-width="2.8" marker-end="url(#wo-ah-info)"/>
        <line id="wo-rr" x1="320" y1="200" x2="472" y2="88" stroke="var(--accent)" stroke-width="3" marker-end="url(#wo-ah-acc)"/>
        <text class="ve-el" x="95" y="154">1</text>
        <text class="ve-el" x="95" y="240">n</text>
        <text class="th" id="wo-opt-lbl" x="320" y="30" text-anchor="middle">折射情况</text>
      </g>
      <g id="wo-g-slit" data-s="3" style="display:none">
        <path d="M48 205 H590 M48 205 V85" fill="none" stroke="var(--text)" stroke-width="1.8"/>
        <path id="wo-light" d="M56 205 H584" stroke="var(--accent)" fill="none" stroke-width="2.5"/>
        <path id="wo-fringes" d="M320 230 V278" stroke="var(--info)" stroke-width="5"/>
        <path id="wo-span" d="M120 304 H520" stroke="var(--text)" stroke-width="2" fill="none"/>
        <text class="ts" x="50" y="60">I / Iₘ</text>
        <text class="ts" x="610" y="178">x</text>
        <text class="th" id="wo-slit-lbl" x="320" y="366" text-anchor="middle">横跨六个间隔</text>
      </g>
      <g id="wo-g-thm" data-s="4" style="display:none">
        <path d="M88 320 H555 M88 320 V44" stroke="var(--text)" stroke-width="2" marker-end="url(#wo-ah-txt)"/>
        <polygon id="wo-thm-poly" points="268,320 268,248 448,284 448,320" fill="url(#wo-g-acc)" stroke="var(--accent)" stroke-width="1.6"/>
        <path id="wo-thm-c1" fill="none" stroke="var(--info)" stroke-dasharray="5 4" stroke-width="2.4" d="M178 212"/>
        <path id="wo-thm-c2" fill="none" stroke="var(--accent)" d="M178 176" stroke-width="3"/>
        <circle id="wo-begin" cx="268" cy="248" r="5" fill="var(--text)"/>
        <circle id="wo-end" cx="448" cy="284" r="5" fill="var(--accent)"/>
        <text class="ts" x="24" y="101">p/kPa</text>
        <text class="ts" x="575" y="325">V/L</text>
        <text class="ts" x="400" y="87">pV = nRT</text>
        <text class="th" id="wo-thm-lbl" x="320" y="390" text-anchor="middle">等温过程</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span><span id="wo-caption">橙色虚线表示当前波形。</span></figcaption>
  <ol class="ve-cap">
    <li>波长 4 m，周期 1 s，向上为正。由两张波形图反推波速时，若不知道周期，还要考虑沿传播方向多走整数个波长。</li>
    <li>从折射率大的介质射向折射率小的介质才有全反射临界角。临界时折射角极限为直角，超过临界角后没有传播到另一侧的折射光。</li>
    <li>双缝等强同相，忽略单缝包络。屏距 2 m。小角度近似下，亮纹间距约为屏距乘波长除以缝距。</li>
    <li>固定量理想气体准静态等温变化。阴影面积为体积功大小。按外界对气体做功为正记 W，内能不变，吸热量 Q = −W。</li>
  </ol>
</figure>
<div class="readout">
  <span id="wo-o1" class="pill">过程和条件</span>
  <span id="wo-o2" class="pill">读图结果</span>
</div>"""
    js = """
  var modes=segment('wo-tab',render),start=by('wo-dir').getAttribute('aria-pressed')==='true',left=start,swap=false;
  var pi=Math.PI,deg=pi/180;
  function readouts(a,b,c,x,y,z,desc,r1,r2){
    txt('wo-d-label',a);txt('wo-c-label',b);txt('wo-s-label',c);
    txt('wo-k-d',x);txt('wo-k-c',y);txt('wo-k-s',z);
    txt('wo-caption',desc);txt('wo-o1',r1);txt('wo-o2',r2);
  }
  function wave(){
    var t=val('wo-dt')/100,s=left?-1:1,phase=-s*2*pi*t;
    var y=2*Math.sin(phase),v=-s*4*pi*Math.cos(phase),stop=Math.abs(v)<1e-10;
    var d=4*(t%1),old=[],now=[];
    for(var j=0;j<=160;j++){
      var x=64+3.2*j,k=pi*j/40;
      old.push((j?'L':'M')+pt(x,200-80*Math.sin(k)));
      now.push((j?'L':'M')+pt(x,200-80*Math.sin(k+phase)));
    }
    draw('wo-w0',old.join(' '));draw('wo-w1',now.join(' '));
    dot('wo-p',320,200-40*y);arr('wo-pv',320,200-40*y,0,stop?0:-28*Math.sign(v));
    txt('wo-dtv',num(t,5)+' s');
    txt('wo-pdir',stop?say('P 到达极端位置','P at a turning point'):v>0?say('P 向上','P moving up'):say('P 向下','P moving down'));
    var first=d===0?4:d;
    var speeds=t===0?say('时间差为零，无法从两图求波速','Zero time gap, speed undetermined'):
      say('已知波向时的前三个可能速率 ','First three possible speeds ')+[first,first+4,first+8].map(
        function(dx){return Number((dx/t).toPrecision(6));}).join(', ')+' m/s';
    readouts(say('波向','Travel'),say('P 位移','P offset'),say('P 速度','P velocity'),
      left?say('向左','Left'):say('向右','Right'),num(y,4)+' cm',num(v,4)+' cm/s',
      say('深色实线为初始波形，橙色虚线为当前波形。蓝箭头只标振动方向。','Dark solid is the initial profile, dashed orange is the current one. Blue shows only the direction of vibration.'),
      say('本例波速 4 m/s，波形沿传播方向移动 ','Speed 4 m/s. Profile shifted ')+num(4*t,5)+' m',speeds);
  }
  function optics(){
    var i=val('wo-inc')*deg,n=val('wo-n')/100,C=Math.asin(1/n),k=swap?-1:1;
    var crit=!swap&&Math.abs(i-C)<1e-11,total=!swap&&i>C+1e-11;
    var r=crit?pi/2:Math.asin(Math.min(1,Math.sin(i)*(swap?1/n:n)));
    ln('wo-ri',320-148*Math.sin(i),200+k*148*Math.cos(i),320,200);
    ln('wo-rb',320,200,320+138*Math.sin(i),200+k*138*Math.cos(i));
    show('wo-rr',!total);ln('wo-rr',320,200,320+144*Math.sin(r),200-k*144*Math.cos(r));
    txt('wo-iv',num(i/deg,5)+'°');txt('wo-nv',num(n,5));
    txt('wo-opt-lbl',crit?say('临界，折射极限沿界面','Critical, grazing limit'):
      total?say('全反射','Total internal reflection'):say('存在折射','Refraction'));
    readouts(say('入射方向','From'),say('临界角','Critical'),say('折射角','Refraction'),
      swap?'1 → n':'n → 1',swap?say('无','None'):num(C/deg,5)+'°',total?say('无','None'):num(r/deg,5)+'°',
      say('入射角由法线量起。蓝色为反射线，橙色为折射线或临界时的极限方向。正入射时反射光原路返回。','Measure angles from the normal. Blue is reflection and orange is refraction or its grazing limit. At normal incidence light reflects straight back.'),
      'n₁ sin i = '+num((swap?1:n)*Math.sin(i),6),crit?say('恰达全反射临界角','At the critical angle'):
      total?say('折射定律无实数角解','No real refraction angle'):say('反射角等于入射角','Reflection angle equals incidence'));
  }
  function slit(){
    var lam=val('wo-lam'),gap=val('wo-gap')/100,h=0.002*lam/gap,w=11*h,a=320-3*w,b=320+3*w;
    var p=[],q=[];
    for(var i=0;i<=360;i++){
      var r=i/60-3,c=Math.cos(pi*r);
      p.push((i?'L':'M')+pt(320+r*w,205-100*c*c));
      if(i%60===0)q.push('M'+pt(320+r*w,230)+' V278');
    }
    draw('wo-light',p.join(' '));draw('wo-fringes',q.join(' '));
    draw('wo-span','M'+pt(a,298)+' V308 H'+b+' V298');
    txt('wo-lamv',lam+' nm');txt('wo-gapv',num(gap,2)+' mm');txt('wo-slit-lbl','6 Δx ≈ '+num(6*h,4)+' mm');
    readouts(say('亮纹','Bright fringes'),say('间隔','Gaps'),say('间距','Spacing'),7,6,num(h,4)+' mm',
      say('曲线为相对光强，蓝线标出中央亮纹及两侧各三条亮纹的中心。','Relative intensity above. Blue marks the central maximum and three bright fringes on each side.'),
      'L = 2 m | Δx ≈ Lλ/d',say('从第一条量到第七条再除以六。','Divide the distance from the first to the seventh by six.'));
  }
  function thermal(){
    var T=val('wo-t'),V=val('wo-vol')/100,c=0.4*T,W=-c*Math.log(V/2);
    var d=[pt(268,320)],p=[],q=[];
    function Y(K,v){return 320-0.9*K/v;}
    for(var i=0;i<=120;i++){
      var r=i/120,v=1+4*r,u=2+(V-2)*r;
      p.push((i?'L':'M')+pt(88+90*v,Y(120,v)));
      q.push((i?'L':'M')+pt(88+90*v,Y(c,v)));
      d.push(pt(88+90*u,Y(c,u)));
    }
    d.push(pt(88+90*V,320));
    draw('wo-thm-c1',p.join(' '));draw('wo-thm-c2',q.join(' '));
    attrs('wo-thm-poly',{points:d.join(' ')});dot('wo-begin',268,Y(c,2));dot('wo-end',88+90*V,Y(c,V));
    txt('wo-tv',T+' K');txt('wo-volv',num(V,2)+' L');
    txt('wo-thm-lbl','T = '+T+' K '+(T===300?'=':T<300?'<':'>')+' 300 K');
    readouts(say('等温','Isothermal'),say('外界功','Work on gas'),say('吸热','Heat in'),
      V===2?say('无变化','No change'):V<2?say('压缩','Compression'):say('膨胀','Expansion'),
      num(W,4)+' J',num(-W,4)+' J',
      say('初体积 2 L，橙线为当前温度下的等温线，蓝色虚线为 300 K 等温线。比较同一体积下的压强。','Start at 2 L. Orange is the chosen isotherm and dashed blue is for 300 K. Compare pressures at fixed volume.'),
      'nR = 0.4 J/K | p₁ = '+num(c/2,4)+' kPa | p₂ = '+num(c/V,4)+' kPa','W = −nRT ln(V₂/V₁) | ΔU = 0');
  }
  function render(){
    var id=modes.value(),w=id==='wave',o=id==='optics',s=id==='slit',h=id==='thermo';
    show('wo-g-wave',w);show('wo-g-opt',o);show('wo-g-slit',s);show('wo-g-thm',h);
    show('wo-dir',w);show('wo-dt-lbl',w);show('wo-n-lbl',o);show('wo-inc-lbl',o);
    show('wo-swap',o);show('wo-critical',o&&!swap);show('wo-t-lbl',h);show('wo-vol-lbl',h);
    show('wo-lam-lbl',s);show('wo-gap-lbl',s);
    toggle('wo-dir',left);toggle('wo-swap',swap);
    if(w)wave();else if(o)optics();else if(s)slit();else thermal();
  }
  listen('wo-dir',function(){left=!left;render();});
  listen('wo-swap',function(){swap=!swap;render();});
  listen('wo-critical',function(){by('wo-inc').value=Math.asin(100/val('wo-n'))/deg;render();});
  controls('wo-dt wo-inc wo-n wo-lam wo-gap wo-t wo-vol','wo-reset',render,function(){
    modes.reset();left=start;swap=false;
  });
"""
    return _experiment(
        _LAB_TERMS,
        params,
        register="paper",
        title="横波、界面光路、双缝干涉与等温线",
        subtitle="切换实验，先辨认横纵坐标的物理意义，再读图判断方向、间距或面积。",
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
    q_sign = _safe_int(params.get("q_sign", -1), -1, lo=-10, hi=10)
    seg_mode = _seg_group(
        "ec-mode",
        "切换电容器与静电场模式",
        [("cap", "电容器动态"), ("field", "点电荷等势面")],
        mode,
    )
    body = f"""<section class="ctrl-bar">
  {seg_mode}
  <button type="button" id="ec-conn" aria-pressed="{"true" if conn == "U_const" else "false"}">接通 4 V 电源</button>
  <label id="ec-dctl" for="ec-d">板距 <strong id="ec-dv">{d_mm} mm</strong>
    <input class="lk-slider" id="ec-d" type="range" min="2" max="10" value="{d_mm}" aria-label="调整电容器板间距"></label>
  <label id="ec-ectl" for="ec-eps">相对介电常数 <strong id="ec-ev">{eps_r}</strong>
    <input class="lk-slider" id="ec-eps" type="range" min="1" max="5" value="{eps_r}" aria-label="调节相对介电常数"></label>
  <label id="ec-rctl" for="ec-r">到场源距离 <strong id="ec-rv">2 m</strong>
    <input class="lk-slider" id="ec-r" type="range" min="100" max="400" value="200" aria-label="调整到场源的距离"></label>
  <button type="button" id="ec-source" aria-pressed="false">负场源</button>
  <button type="button" id="ec-qsign" aria-pressed="{"true" if q_sign < 0 else "false"}">负试探电荷</button>
  <button type="button" id="ec-zero" aria-pressed="{"true" if q_sign == 0 else "false"}">试探电荷取零</button>
  <button type="button" id="ec-reset" data-go="reset" aria-label="重置 Reset">重置</button>
</section>
<div class="lk-kpi-bar" aria-live="polite">
  <div class="lk-kpi"><span id="ec-k-cl">约束条件</span><strong id="ec-k-c">恒量</strong></div>
  <div class="lk-kpi"><span id="ec-k-capl">电容</span><strong id="ec-k-cap">C</strong></div>
  <div class="lk-kpi"><span>场强</span><strong id="ec-k-e">E</strong></div>
</div>
<figure id="fig-1" class="ve-steps" data-start="1">
  <div class="frame">
    <svg class="ve-svg" viewBox="0 0 640 400" role="img" aria-label="平行板电容器和点电荷的等势面">
      <title>区分电场、电势和试探电荷的受力</title>
      <desc>电容器的四条柱形图各自有固定标尺。点电荷图圆环为等势面截线，比较场强和受力方向。</desc>
      {_defs_4layer("ec")}
      <rect width="640" height="400" fill="url(#ec-dots)"></rect>
      <g id="ec-g-cap" data-s="1">
        <rect id="ec-diel" x="72" y="75" width="80" height="204" fill="var(--info)" opacity="0.2"/>
        <line x1="72" y1="75" x2="72" y2="279" stroke="var(--accent)" stroke-width="5"></line>
        <line id="ec-p2" x1="152" y1="75" x2="152" y2="279" stroke="var(--info)" stroke-width="5"></line>
        <line id="ec-ar0" x1="79" y1="108" x2="145" y2="108" stroke="var(--text)" stroke-width="2" marker-end="url(#ec-ah-txt)"/>
        <line id="ec-ar1" x1="79" y1="177" x2="145" y2="177" stroke="var(--text)" stroke-width="2" marker-end="url(#ec-ah-txt)"/>
        <line id="ec-ar2" x1="79" y1="246" x2="145" y2="246" stroke="var(--text)" stroke-width="2" marker-end="url(#ec-ah-txt)"/>
        <text class="th" x="72" y="307" text-anchor="middle">+</text>
        <text class="th" id="ec-p2l" x="152" y="307" text-anchor="middle">−</text>
        <g data-s="2">
          <text class="th" x="313" y="100">C</text>
          <rect id="ec-bc" x="340" y="83" width="100" height="20" fill="var(--info)"/>
          <text class="th" x="313" y="150">Q</text>
          <rect id="ec-bq" x="340" y="133" width="100" height="20" fill="var(--accent)"/>
          <text class="th" x="313" y="200">U</text>
          <rect id="ec-bu" x="340" y="183" width="100" height="20" fill="var(--text)"/>
          <text class="th" x="313" y="250">E</text>
          <rect id="ec-be" x="340" y="233" width="100" height="20" fill="var(--ok)"/>
        </g>
        <text class="th" id="ec-cap-note" x="320" y="374" text-anchor="middle">恒量与变量</text>
      </g>
      <g id="ec-g-fld" data-s="3" style="display:none">
        <g stroke="var(--text-dim)" fill="none" stroke-dasharray="5 4" stroke-width="1.6">
          <path id="ec-shells" d="M232 185 a40 40 0 1 1 -80 0 a40 40 0 1 1 80 0
            M272 185 a80 80 0 1 1 -160 0 a80 80 0 1 1 160 0
            M312 185 a120 120 0 1 1 -240 0 a120 120 0 1 1 240 0
            M352 185 a160 160 0 1 1 -320 0 a160 160 0 1 1 320 0"/>
        </g>
        <circle cx="192" cy="185" r="15" fill="url(#ec-g-acc)" stroke="var(--accent)" stroke-width="2.4"/>
        <text id="ec-sign" class="th" x="192" y="191" text-anchor="middle">+</text>
        <circle id="ec-tq" cx="272" cy="185" r="10" fill="var(--info)"/>
        <path id="ec-E" d="M272 165 H310" stroke="var(--ok)" stroke-width="3" marker-end="url(#ec-ah-ok)"/>
        <path id="ec-F" d="M272 205 H234" stroke="var(--accent)" stroke-width="3" marker-end="url(#ec-ah-acc)"/>
        <text class="ve-el" id="ec-tql" x="510" y="118" text-anchor="middle">q</text>
        <text class="ve-el" id="ec-El" x="510" y="169" text-anchor="middle">场强方向</text>
        <text class="ve-el" id="ec-Fl" x="510" y="220" text-anchor="middle">受力方向</text>
      </g>
    </svg>
  </div>
  <figcaption><span class="fig-n"></span><span id="ec-caption">比较同一物理量在不同状态的读数。</span></figcaption>
  <ol class="ve-cap">
    <li>正对面积 0.04 m²，板间均匀填满介质，忽略边缘效应。取真空介电常数 8.85 pF/m，C = ε₀εᵣS/d。若初始断开，预置电荷量为 354 pC。</li>
    <li>接通后电压恒为 4 V。断开时保留当时的电荷量。若只改板距，断开时板间场强不变。改变介质则应重新计算。</li>
    <li>真空中点电荷场取无穷远电势为零，k 取 9 × 10⁹ N·m²/C²。试探电荷足够小，忽略它对场源的影响。负电荷电势能随电势降低而增大。</li>
  </ol>
</figure>
<div class="readout">
  <span class="pill" id="ec-o1">电荷与能量</span>
  <span class="pill" id="ec-o2">做功与条件</span>
</div>"""
    js = """
  function pressed(id){return by(id).getAttribute('aria-pressed')==='true';}
  var modes=segment('ec-mode',render),startU=pressed('ec-conn'),startQ=pressed('ec-qsign'),startZ=pressed('ec-zero');
  var connected=startU,negative=startQ,zero=startZ,inward=false,charge=354;
  function cap(){
    var d=val('ec-d'),e=val('ec-eps'),x=72+d*20,C=354*e/d;
    if(connected)charge=4*C;
    var U=charge/C,E=U/d;
    txt('ec-dv',d+' mm');txt('ec-ev',e);
    ln('ec-p2',x,75,x,279);move('ec-p2l',x,307);
    attrs('ec-diel',{width:x-72,opacity:0.07*e});
    for(var j=0;j<3;j++)attrs('ec-ar'+j,{x2:x-7});
    attrs('ec-bc',{width:260*C/885});attrs('ec-bq',{width:260*charge/3540});
    attrs('ec-bu',{width:260*U/100});attrs('ec-be',{width:260*E/10});
    txt('ec-k-cl',say('约束','Constraint'));txt('ec-k-c',connected?say('接通，恒 U','Fixed U'):say('断开，恒 Q','Fixed Q'));
    txt('ec-k-capl',say('电容','Capacitance'));txt('ec-k-cap',num(C,4)+' pF');txt('ec-k-e',num(E,5)+' V/mm');
    txt('ec-cap-note',connected?'U = 4 V, E = U/d':'Q = '+num(charge,3)+' pC');
    txt('ec-o1','Q = '+num(charge,5)+' pC | U = '+num(U,5)+' V | '+say('储能 ','Energy ')+num(U*charge/2,4)+' pJ');
    txt('ec-o2',say('各条满标尺依次为 ','Full scales ')+ '885 pF, 3540 pC, 100 V, 10 V/mm');
    txt('ec-caption',say('各柱只比较同一个量的变化。箭头表示电场方向。改变板距或介质后再断开，观察此后哪个量不变。','Compare each bar with its own earlier length. Arrows show field direction. Change spacing or dielectric, disconnect and watch what stays constant.'));
  }
  function field(){
    var r=val('ec-r')/100,s=inward?-1:1,q=zero?0:negative?-1:1,p=9*s/r,E=p/r,f=q*E,x=192+40*r;
    txt('ec-rv',num(r,2)+' m');txt('ec-sign',inward?'−':'+');
    txt('ec-k-cl',say('场源','Source'));txt('ec-k-c',s+' nC');
    txt('ec-k-capl',say('电势','Potential'));txt('ec-k-cap',num(p,5)+' V');txt('ec-k-e',num(E,5)+' V/m');
    dot('ec-tq',x,185);arr('ec-E',x,165,30*s,0);arr('ec-F',x,205,30*q*s,0);
    txt('ec-tql','q = '+q+' pC');txt('ec-El',s>0?'E →':'E ←');txt('ec-Fl',q===0?'F = 0':f>0?'F →':'F ←');
    txt('ec-o1','F = '+num(f,5)+' pN | '+say('电势能 ','Potential energy ')+num(q*p,5)+' pJ');
    txt('ec-o2',say('由 2 m 移到此处，电场力的功 ','Work by field from 2 m to here ')+num(q*(4.5*s-p),5)+' pJ');
    txt('ec-caption',say('向右为正。等势面截线半径从 1 m 到 4 m。绿色标场强方向，橙色标电场力方向，蓝点为试探位置。','Right is positive. Equipotential rings have radii 1 to 4 m. Green shows field direction and orange force direction at the blue test position.'));
  }
  function render(){
    var c=modes.value()==='cap';
    show('ec-g-cap',c);show('ec-conn',c);show('ec-dctl',c);show('ec-ectl',c);
    show('ec-g-fld',!c);show('ec-rctl',!c);show('ec-source',!c);show('ec-zero',!c);show('ec-qsign',!c&&!zero);
    toggle('ec-conn',connected);toggle('ec-qsign',negative);toggle('ec-source',inward);toggle('ec-zero',zero);
    if(c)cap();else field();
  }
  listen('ec-conn',function(){connected=!connected;render();});
  listen('ec-qsign',function(){negative=!negative;render();});
  listen('ec-source',function(){inward=!inward;render();});
  listen('ec-zero',function(){zero=!zero;render();});
  controls('ec-d ec-eps ec-r','ec-reset',render,function(){
    modes.reset();connected=startU;negative=startQ;zero=startZ;inward=false;charge=354;
  });
"""
    return _experiment(
        _LAB_TERMS,
        params,
        register="blueprint",
        title="平行板电容器与点电荷电场",
        subtitle="对照接通和断开时的电学量，再比较场源、试探电荷换号时的场强和受力。",
        body_html=body,
        script_js=js,
    )
