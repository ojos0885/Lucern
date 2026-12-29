"""Shared numerical routines, authored bilingual labels and controls for probability labs."""

from __future__ import annotations

from functools import cache
import json
from pathlib import Path
from typing import Any


def _lab(script: str) -> str:
    """Use the same control state on first draw, updates and a KC reset."""
    return (
        r"""(function(){
const el = id => document.getElementById(id);
const number = id => Number(el(id).value);
const text = (id,t) => { el(id).textContent=t; };
const set = (id,attrs) => {
  for (const key in attrs) el(id).setAttribute(key,String(attrs[key]));
};
const fmt = (v,n=2) => (Math.abs(v)*Math.pow(10,n)<.5 ? 0 : v).toFixed(n);
const selected = {};
function bind(reset,draw,change,restore){
  const inputs = Array.from(document.querySelectorAll('input'));
  const initial = inputs.map(s=>[s.value,s.checked]);
  const groups = Array.from(document.querySelectorAll('.lk-seg'));
  const buttons = g => Array.from(g.querySelectorAll('button'));
  function pick(g,v){
    selected[g.id]=v;
    for (const b of buttons(g)) b.setAttribute('aria-pressed',String(b.getAttribute('data-val')===v));
  }
  for (const g of groups){
    for (const b of buttons(g)){
      const key=b.getAttribute('data-val');
      if (b.getAttribute('aria-pressed')==='true') selected[g.id]=key;
      b.addEventListener('click',()=>{
        pick(g,key);
        if (change) change(g.id,key);
        draw();
      });
    }
  }
  const start=Object.assign({},selected);
  for (const s of inputs) for (const event of ['input','change']) s.addEventListener(event,draw);
  el(reset).addEventListener('click',()=>{
    inputs.forEach((s,i)=>{
      s.value=initial[i][0];
      if (s.getAttribute('type')==='checkbox') s.checked=initial[i][1];
    });
    for (const g of groups) pick(g,start[g.id]);
    if (restore) restore();
    draw();
  });
  draw();
}
"""
        + script
        + "\n})();"
    )


_DISTRIBUTION_JS = r"""
function logGamma(z){
  const c=[676.5203681218851,-1259.1392167224028,771.32342877765313,-176.61502916214059,
           12.507343278686905,-0.13857109526572,9.98436957801957e-6,1.50563273514931e-7];
  let s=.99999999999980993;
  for (let i=0; i<c.length; i++) s+=c[i]/(z+i);
  const t=z+6.5;
  return .5*Math.log(2*Math.PI)+(z-.5)*Math.log(t)-t+Math.log(s);
}
const safeDen=v=>Math.abs(v)<1e-90 ? 1e-90 : v;
function gammaTail(a,x){
  if (x<=0) return 1;
  const scale=Math.exp(a*Math.log(x)-x-logGamma(a));
  if (x<a+1){
    let term=1/a, sum=term;
    for (let n=1; n<160; n++){
      term*=x/(a+n);
      sum+=term;
      if (term<sum*1e-16) break;
    }
    return 1-sum*scale;
  }
  let b=x+1-a,c=1e90,d=1/b,h=d;
  for (let n=1; n<160; n++){
    const t=n*(a-n);
    b+=2;
    d=1/safeDen(b+t*d);
    c=safeDen(b+t/c);
    h*=d*c;
    if (Math.abs(d*c-1)<1e-15) break;
  }
  return h*scale;
}
function betaCDF(a,b,x){
  if (x<=0) return 0;
  if (x>=1) return 1;
  if (x>(a+1)/(a+b+2)) return 1-betaCDFdirect(b,a,1-x);
  return betaCDFdirect(a,b,x);
}
function betaCDFdirect(a,b,x){
  const scale=Math.exp(logGamma(a+b)-logGamma(a)-logGamma(b)+a*Math.log(x)+b*Math.log1p(-x));
  let d=1/safeDen(1-(a+b)*x/(a+1)), c=1,h=d;
  for (let k=1; k<160; k++){
    const r=a+2*k;
    for (const t of [k*(b-k)*x/(r*(r-1)),-(a+k)*(a+b+k)*x/(r*(r+1))]){
      d=1/safeDen(1+t*d);
      c=safeDen(1+t/c);
      h*=d*c;
    }
    if (Math.abs(d*c-1)<1e-15) break;
  }
  return scale*h/a;
}
function normal(z){return Math.exp(-z*z/2)/Math.sqrt(2*Math.PI);}
function Phi(z){
  const t=gammaTail(.5,z*z/2)/2;
  return z<0?t:1-t;
}
function inv(cdf,p){
  let lo=-1,hi=1;
  while (cdf(lo)>p) lo*=2;
  while (cdf(hi)<p) hi*=2;
  for (let i=0; i<64; i++){
    const m=(lo+hi)/2;
    if (cdf(m)<p) lo=m;
    else hi=m;
  }
  return (lo+hi)/2;
}
function tcdf(x,k){
  const p=betaCDF(k/2,.5,k/(k+x*x))/2;
  return x<0?p:1-p;
}
"""


def _stats_lab(script: str) -> str:
    """Keep statistical calculations separate from chart scaling."""
    return _lab(
        _DISTRIBUTION_JS
        + r"""
// Inactive modes are drawn lazily. Restore their original, translated
// layers as well, so a reset cannot retain a previous sample or path.
function bindViews(reset,draw,ids){
  // Keep each element's identity and accessibility references. Snapshot
  // the attributes drawn by these labs, translated labels and empty groups.
  const fields=['x','y','x1','x2','y1','y2','width','height','cx','cy','points','d'];
  function snapshot(node){
    const restore=Array.from(node.children,snapshot);
    const attrs=fields.map(k=>[k,node.getAttribute(k)]);
    const display=node.style.display,content=restore.length ? null : node.textContent;
    return ()=>{
      if(node.style.display!==display) node.style.display=display;
      for(const [k,v] of attrs){
        if(v===null) node.removeAttribute(k);
        else node.setAttribute(k,v);
      }
      if(content!==null) node.textContent=content;
      for(const resetChild of restore) resetChild();
    };
  }
  const layers=ids.map(id=>snapshot(el(id)));
  bind(reset,draw,null,()=>layers.forEach(restore=>restore()));
}
function add(id,type,attrs){
  const g=el(id),node=document.createElementNS(g.namespaceURI,type);
  for (const key in attrs) node.setAttribute(key,String(attrs[key]));
  g.appendChild(node);
  return node;
}
function clear(id){
  const g=el(id);
  while (g.firstChild) g.removeChild(g.firstChild);
}
function show(id,on){ el(id).style.display=on?'inline':'none'; }
function bar(id,y,h){ set(id,{y:y-h,height:h}); }
function segment(id,x1,y1,x2,y2){ set(id,{x1,y1,x2,y2}); }
const sum=a=>a.reduce((x,y)=>x+y,0);
const mean=a=>sum(a)/a.length;
const seq=(n,f)=>Array.from({length:n},(_,i)=>f(i));
function plot(n,a,b,x,y){
  return seq(n+1,i=>{
    const u=a+(b-a)*i/n;
    return (i?'L':'M')+fmt(x(u),4)+' '+fmt(y(u),4);
  }).join('');
}
"""
        + script
    )


def _kit_english() -> dict[str, Any]:
    """Read only packaged, authored labels. The template ID is a dictionary key."""
    path = Path(__file__).resolve().parents[2] / "subjects" / "u_prob" / "kit_en.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _bilingual_script(script: str, template_id: str, lesson: dict[str, Any]) -> str:
    """Set English copy before attaching controls without altering any sibling view."""
    book = _kit_english()
    view = book["templates"][template_id]
    texts = view["texts"].copy()
    caption = lesson.get("subtitle_zh")
    if isinstance(caption, str) and caption in book["headings"]:
        texts[".kit-sub"] = book["headings"][caption]
    messages = [view["labels"], texts, view["aria"]]
    copy = json.dumps(messages, ensure_ascii=False).replace("<", "\\u003c")
    return (
        """(function(){
var inEnglish = document.documentElement && document.documentElement.lang === 'en';
if (inEnglish) {
  var copy = """
        + copy
        + """;
  document.querySelectorAll('.ctrl-bar label').forEach(function(label, i) {
    var text = copy[0][i];
    if (!text) return;
    Array.from(label.childNodes).forEach(function(child) {
      if (child.nodeType === 3 || (child.nodeType === 1 && child.matches('i,sub'))) child.remove();
    });
    if (label.querySelector('input[type=checkbox]')) label.append(' ' + text);
    else label.prepend(text + ' ');
  });
  Object.keys(copy[1]).forEach(function(selector) {
    var lines = copy[1][selector];
    document.querySelectorAll(selector).forEach(function(node, i) {
      var line = Array.isArray(lines) ? lines[i] : lines;
      if (!line) return;
      var figureNumber = node.querySelector('.fig-n');
      node.textContent = line;
      if (figureNumber) node.prepend(figureNumber);
    });
  });
  Object.keys(copy[2]).forEach(function(selector) {
    var node = document.querySelector(selector);
    if (node) node.setAttribute('aria-label', copy[2][selector]);
  });
}
"""
        + script
        + "\n})();"
    )
