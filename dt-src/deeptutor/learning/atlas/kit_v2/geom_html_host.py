"""Pure-stdlib self-contained HTML srcDoc host with SSR hydration for ``lucern.geom.v1`` 2D scenes.

Inlines ONLY the single matching runtime bundle (``kit_v2/runtime/euclid2d.bundle.js``
or ``analytic2d.bundle.js``) into a warm-paper dual-theme ``<html lang="zh-CN"
data-register="..." data-kit-id="...">`` document strictly under ``65,536`` UTF-8 bytes
with 0 raw ``$``, 0 ``https?://`` (except W3C SVG ``xmlns``), 0 ``eval``, 0 ``new Function``,
0 ``feTurbulence``, 0 ``three``, and 0 ``<select>``.
"""

from __future__ import annotations

from collections.abc import Mapping
import html as html_lib
import json
import math
from pathlib import Path
import re
from typing import Any, Final

from .geom_solver import normalize_analytic2d_scene_viewport, solve_scene
from .mathml_typeset import format_math_ml
from .svg_compiler import compile_scene_to_svg

_RUNTIME_DIR = Path(__file__).resolve().parent / "runtime"
_W3C_SVG_XMLNS_RE = re.compile(
    r"""(?<=\s)xmlns(?::xlink)?\s*=\s*(?:"https?://www\.w3\.org/(?:2000/svg|1999/xlink)"|'https?://www\.w3\.org/(?:2000/svg|1999/xlink)')""",
    re.IGNORECASE,
)
_UNSAFE_HTML_RE = re.compile(
    r"\beval\s*\(|\bnew\s+Function\b|<select\b|feturbulence|https?://",
    re.IGNORECASE,
)
_GREEK_WORD_RE = re.compile(r"\\?(alpha|beta|gamma|delta|theta|phi|pi|sigma|mu|lambda|omega|Delta)\b")
_GREEK_MAP: Final[dict[str, str]] = {
    "alpha": "\u03b1",
    "beta": "\u03b2",
    "gamma": "\u03b3",
    "delta": "\u03b4",
    "theta": "\u03b8",
    "phi": "\u03c6",
    "pi": "\u03c0",
    "sigma": "\u03c3",
    "mu": "\u03bc",
    "lambda": "\u03bb",
    "omega": "\u03c9",
    "Delta": "\u0394",
}
_FRAC_RE = re.compile(r"\bfrac\(([^(),]+),([^(),]+)\)")
_SQRT_RE = re.compile(r"\bsqrt\(([^()]+)\)")
_VEC_RE = re.compile(r"\bvec\(([^()]+)\)")
_SUP_BR_RE = re.compile(r"\^\{([^{}]+)\}")
_SUP_CH_RE = re.compile(r"\^([A-Za-z0-9+\-]+)")
_SUB_BR_RE = re.compile(r"_\{([^{}]+)\}")
_SUB_CH_RE = re.compile(r"(?<=[A-Za-z0-9)])_([A-Za-z0-9]+)")
_VERTEX_SUB1_RE = re.compile(r"(?<=[A-Ha-h])(1)(?=[A-Ha-h]|[^A-Za-z0-9_]|$)")

_DARK_VARS: Final[str] = (
    "--bg:#161412;--surface:#201d1a;--text:#efeae2;--text-2:#b5ada3;--text-dim:#9e968c;"
    "--border:#36312c;--border-bright:#6e665c;--accent:#e0834f;--accent-dim:#3a261c;--on-accent:#1a1410;"
    "--info:#6cb0e8;--ok:#5cc288;--warn:#e6b252;--risk:#e87066;"
)

_HOST_CSS: Final[str] = (
    ":root{"
    "--bg:#f7f5f0;--surface:#ffffff;--text:#1e1b18;--text-2:#575049;--text-dim:#6e665d;"
    "--border:#e3ddd1;--border-bright:#8a8175;--accent:#a84b18;--accent-dim:#f3e7dc;--on-accent:#ffffff;"
    "--info:#2c6a9e;--ok:#2a7b4f;--warn:#9a5700;--risk:#b83c32;--pct:50%;"
    '--lk-font-body:system-ui,-apple-system,"Segoe UI",sans-serif;'
    '--lk-font-serif:Georgia,"Noto Serif CJK SC",serif;'
    "--lk-font-mono:ui-monospace,Consolas,monospace;}"
    f':root[data-theme="dark"]{{{_DARK_VARS}}}'
    f'@media (prefers-color-scheme:dark){{:root:not([data-theme="light"]){{{_DARK_VARS}}}}}'
    "html,body{margin:0;overflow-x:hidden;overflow-y:auto}"
    "body{padding:12px;background:var(--bg);color:var(--text);font:400 14px/1.45 var(--lk-font-body)}"
    ".kit-card{max-width:44rem;margin:0 auto;display:grid;gap:6px}"
    ".kit-head{display:grid;gap:3px}.kit-head-row{display:flex;flex-wrap:wrap;align-items:center;gap:8px}"
    ".kit-head h1{margin:0;font-size:15px;font-weight:600}.kit-sub{margin:0;font-size:12.5px;color:var(--text-2)}"
    ".lk-badge{display:inline-flex;align-items:center;padding:2px 8px;border-radius:999px;font-size:11.5px;font-weight:600;background:var(--accent-dim);color:var(--accent);border:1px solid var(--border)}"
    ".lk-bridge{margin:0;padding:5px 9px;border-left:3px solid var(--info);background:var(--surface);border-radius:0 6px 6px 0;font-size:12px;color:var(--text-2)}"
    ".ve-steps{margin:0;display:grid;gap:6px}.ve-steps figcaption{font-size:12px;color:var(--text-2);padding:0 2px}"
    ".ve-svg{width:100%;height:auto;display:block;border-radius:8px;border:1px solid var(--border)}"
    ".ctrl-bar{display:flex;flex-wrap:wrap;gap:6px 8px;align-items:center;padding:6px 8px;border:1px solid var(--border);border-radius:8px;background:var(--surface)}"
    ".ctrl-bar label{display:flex;align-items:center;gap:6px;font-size:12.5px;color:var(--text)}"
    ".lk-slider{-webkit-appearance:none;appearance:none;width:124px;height:4px;border-radius:999px;background:linear-gradient(90deg,var(--accent) var(--pct,50%),var(--border) var(--pct,50%));outline:none;cursor:pointer}"
    ".lk-slider::-webkit-slider-thumb{-webkit-appearance:none;appearance:none;width:17px;height:17px;border-radius:50%;background:var(--surface);border:2px solid var(--accent);cursor:pointer}"
    ".lk-seg{display:inline-flex;flex-wrap:wrap;gap:3px;padding:3px;border-radius:999px;border:1px solid var(--border);background:var(--bg)}"
    ".lk-seg button,.lk-pill{padding:3px 9px;border:1px solid var(--border);border-radius:999px;background:var(--surface);color:var(--text-2);font-size:12px;font-weight:500;cursor:pointer}"
    ".lk-seg button{border:0;background:transparent}"
    '.lk-seg button[aria-pressed="true"],.lk-pill[aria-pressed="true"]{background:var(--accent-dim);color:var(--accent);font-weight:600}'
    ".lk-kpi-bar{display:flex;flex-wrap:wrap;gap:6px;font-size:12.5px;font-variant-numeric:tabular-nums}"
    ".lk-kpi{display:inline-flex;align-items:center;gap:5px;padding:3px 8px;border-radius:6px;border:1px solid var(--border);background:var(--surface);transition:background-color .15s ease,border-color .15s ease}"
    ".lk-kpi.is-lit,.lk-kpi[data-ref]:hover{border-color:var(--accent);background:var(--accent-dim)}"
    ".lk-kpi b{font-weight:600;color:var(--accent)}"
    "[data-ref]{transition:opacity .15s ease,stroke-width .15s ease}"
    ".lk-sandbox-bar{display:flex;flex-wrap:wrap;gap:6px;align-items:center;padding:6px 8px;border:1px solid var(--border);border-radius:8px;background:var(--surface)}"
    ".lk-sb-btn{display:inline-flex;align-items:center;justify-content:center;gap:4px;min-width:44px;min-height:44px;padding:4px 8px;border:1px solid var(--border);border-radius:8px;background:var(--bg);color:var(--text-2);font-size:12px;font-weight:500;cursor:pointer;transition:background-color .15s ease,border-color .15s ease,color .15s ease}"
    '.lk-sb-btn[aria-pressed="true"],.lk-sb-btn.is-lit{background:var(--accent-dim);border-color:var(--accent);color:var(--accent);font-weight:600}'
    ".lk-sb-btn:hover:not(:disabled){border-color:var(--border-bright);color:var(--text)}"
    ".lk-sb-btn:disabled{opacity:.42;cursor:not-allowed}"
    ".lk-sb-btn svg{width:18px;height:18px;stroke:currentColor;fill:none;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round;flex-shrink:0}"
    ".lk-challenge{padding:7px 10px;border:1px solid var(--border);border-radius:8px;background:var(--surface);font-size:12.5px}"
    ".lk-frac{display:inline-flex;flex-direction:column;align-items:center;vertical-align:middle;font-size:.86em;line-height:1.05;margin:0 1px}"
    ".lk-frac-den{border-top:1px solid currentColor;padding-top:1px}"
    ".lk-rad{display:inline-flex;align-items:baseline}.lk-rad-body{border-top:1px solid currentColor;padding:0 2px}"
    ".lk-vec{font-style:italic;text-decoration:overline}"
    ".lk-halo{paint-order:stroke;stroke:var(--surface);stroke-width:4px;stroke-linejoin:round;}"
    "svg text,svg tspan{font-variant-numeric:lining-nums tabular-nums;}"
    'math{font-family:"Cambria Math","STIX Two Math","Latin Modern Math",Georgia,serif;font-size:1.04em;font-variant-numeric:lining-nums tabular-nums;vertical-align:middle}'
    "h1 math{font-weight:500}"
    "mfrac{padding:0 2px}"
    "@media (prefers-reduced-motion:reduce){*{transition:none!important;animation:none!important}}"
)

_GEOM_SVG_POLISH_JS: Final[str] = (
    "(function(){var D=document,NS='http:'+'//www.w3.org/2000/svg',CJK=/[\\u4e00-\\u9fff]/,"
    "SUB='\\u2080\\u2081\\u2082\\u2083\\u2084\\u2085\\u2086\\u2087\\u2088\\u2089\\u2099\\u2090\\u1d62\\u2c7c\\u2096\\u2098\\u209a\\u1d63\\u209c\\u2093\\u208b\\u208a',"
    "SUBV='0123456789naijkmprtx-+',"
    "SUP='\\u2070\\u00b9\\u00b2\\u00b3\\u2074\\u2075\\u2076\\u2077\\u2078\\u2079\\u207f\\u02e3\\u1d57\\u1d56\\u207b\\u207a',"
    "SUPV='0123456789nxtp-+',"
    "SUBC=new RegExp('['+SUB+']','g'),SUPC=new RegExp('['+SUP+']','g'),"
    "U=String.fromCharCode(95),K=String.fromCharCode(94),KE='\\\\'+K,"
    "FR=new RegExp('(?:'+K+'|['+K+'A-Za-z0-9])([A-Za-z]\\\\d{1,2})(?![A-Za-z0-9])'),"
    "NSR=new RegExp('['+U+KE+']'),"
    "TOK=new RegExp('('+KE+'\\\\{[\\\\s\\\\S]+?\\\\}|'+KE+'[A-Za-z0-9\\\\u0370-\\\\u03ff+\\\\-]+|'+U+'\\\\{[\\\\s\\\\S]+?\\\\}|'+U+'[A-Za-z0-9\\\\u0370-\\\\u03ff\\\\u4e00-\\\\u9fff]+|['+SUB+']+|['+SUP+']+|(?:'+K+'|['+K+'A-Za-z0-9])([A-Za-z]\\\\d{1,2})(?![A-Za-z0-9]))','g'),"
    "busy=0,mo=0;"
    "function ga(e,k){return e.getAttribute(k);}"
    "function sa(e,k,v){e.setAttribute(k,v);}"
    "function mk(ns,tag,at){var e=D.createElementNS(ns,tag);for(var k in at)sa(e,k,at[k]);return e;}"
    "function mp(s,a,b){return s.replace(/./g,function(c){var i=a.indexOf(c);return i<0?c:b[i];});}"
    "function normTxt(t){if(!t||t.tagName.toLowerCase()!=='text')return;"
    "var cs=getComputedStyle(t),hlk=t.classList&&t.classList.contains('lk-var'),isIt=hlk||cs.fontStyle==='italic'||cs.fontStyle==='oblique',"
    "full=t.textContent||'',ts=t.querySelectorAll('tspan'),hs=0,i,j;"
    "for(i=0;i<ts.length;i++){var dy=parseFloat(ga(ts[i],'dy')||'0'),bs=ga(ts[i],'baseline-shift')||'',fs=ga(ts[i],'font-size')||'';"
    "if(dy>0||bs==='sub'||(fs&&parseFloat(fs)<0.85)||(fs&&fs.indexOf('%')>0&&parseFloat(fs)<85))hs=1;}"
    "var nsub=NSR.test(full)||(!hs&&(FR.test(full)||SUBC.test(full)||SUPC.test(full)));"
    "SUBC.lastIndex=0;SUPC.lastIndex=0;var ncjk=isIt&&CJK.test(full);"
    "if(!nsub&&!ncjk){for(j=0;j<ts.length;j++){var sp=ts[j],sc=getComputedStyle(sp);"
    "if(CJK.test(sp.textContent||'')&&((sp.classList&&sp.classList.contains('lk-var'))||sc.fontStyle==='italic'||sc.fontStyle==='oblique')){sp.classList&&sp.classList.remove('lk-var');sp.style.fontStyle='normal';}}return;}"
    "if(ts.length>0&&(hs||ncjk)){if(ncjk){if(hlk)t.classList.remove('lk-var');t.style.fontStyle='normal';}"
    "for(j=0;j<ts.length;j++)if(CJK.test(ts[j].textContent||'')){ts[j].classList&&ts[j].classList.remove('lk-var');ts[j].style.fontStyle='normal';}if(hs||!nsub)return;}"
    "var ps=[],last=0,m;TOK.lastIndex=0;"
    "while((m=TOK.exec(full))!==null){var al=m[0],ix=m.index;"
    "if(m[2]){var pl=al.length-m[2].length;if(ix+pl>last)ps.push({k:0,v:full.slice(last,ix+pl)});ps.push({k:0,v:m[2][0]});ps.push({k:1,v:m[2].slice(1)});last=ix+al.length;continue;}"
    "if(ix>last)ps.push({k:0,v:full.slice(last,ix)});"
    "if(al[0]===K)ps.push({k:2,v:al[1]==='{'?al.slice(2,-1):al.slice(1)});"
    "else if(al[0]===U)ps.push({k:1,v:al[1]==='{'?al.slice(2,-1):al.slice(1)});"
    "else if(SUBC.test(al)){SUBC.lastIndex=0;ps.push({k:1,v:mp(al,SUB,SUBV)});}"
    "else if(SUPC.test(al)){SUPC.lastIndex=0;ps.push({k:2,v:mp(al,SUP,SUPV)});}"
    "last=ix+al.length;}SUBC.lastIndex=0;SUPC.lastIndex=0;"
    "if(last<full.length)ps.push({k:0,v:full.slice(last)});"
    "var spl=0;for(i=0;i<ps.length;i++)if(ps[i].k){spl=1;break;}"
    "if(!spl&&!ncjk)return;if(ncjk){if(hlk)t.classList.remove('lk-var');t.style.fontStyle='normal';}"
    "var ns=t.namespaceURI||NS;while(t.firstChild)t.removeChild(t.firstChild);var pdy=0;"
    "for(i=0;i<ps.length;i++){var p=ps[i];if(!p.v)continue;"
    "if(p.k===1||p.k===2){var dyv=(p.k===1?0.28:-0.40)-pdy,sp=mk(ns,'tspan',{dy:dyv.toFixed(2)+'em','font-size':'0.72em'});sp.textContent=p.v;if(CJK.test(p.v))sp.style.fontStyle='normal';t.appendChild(sp);pdy=p.k===1?0.20:-0.29;}"
    "else{var dya=Math.abs(pdy)>1e-4?(-pdy).toFixed(2)+'em':'';pdy=0;"
    "if(ncjk){var sg=p.v.split(/([\\u4e00-\\u9fff]+)/);for(j=0;j<sg.length;j++){if(!sg[j])continue;var at={};if(dya){at.dy=dya;dya='';}var sp=mk(ns,'tspan',at);sp.textContent=sg[j];if(CJK.test(sg[j]))sp.style.fontStyle='normal';else if(/[A-Za-z]/.test(sg[j]))sp.classList.add('lk-var');t.appendChild(sp);}}"
    "else{var at={};if(dya)at.dy=dya;var sp=mk(ns,'tspan',at);sp.textContent=p.v;t.appendChild(sp);}}}}"
    "function segHit(ax,ay,bx,by,r,pd){if(Math.max(ax,bx)<r.left-pd||Math.min(ax,bx)>r.right+pd||Math.max(ay,by)<r.top-pd||Math.min(ay,by)>r.bottom+pd)return 0;"
    "var dx=bx-ax,dy=by-ay;if(dx*dx+dy*dy<1e-4)return 1;var ts=[0,.5,1],q,c,t;"
    "for(q=0;q<4;q++){c=q<2?(q?r.right:r.left):(q>2?r.bottom:r.top);t=q<2?(c-ax)/dx:(c-ay)/dy;if(t>0&&t<1)ts.push(t);}"
    "for(q=0;q<ts.length;q++){t=ts[q];var px=ax+t*dx,py=ay+t*dy;if(px>=r.left-pd&&px<=r.right+pd&&py>=r.top-pd&&py<=r.bottom+pd)return 1;}return 0;}"
    "function avoid(svg){if(!svg||svg.hasAttribute('data-lucern-defs'))return;"
    "var sr=svg.getBoundingClientRect();if(sr.width<=0||sr.height<=0)return;"
    "var vb=svg.viewBox&&svg.viewBox.baseVal&&svg.viewBox.baseVal.width>0?svg.viewBox.baseVal:{width:sr.width,height:sr.height},"
    "sx=vb.width/sr.width,sy=vb.height/sr.height,ctm=svg.getScreenCTM(),prims=[],pels=svg.querySelectorAll('line,path,polyline,polygon,rect,circle,ellipse'),i,k;"
    "for(i=0;i<pels.length;i++){var pe=pels[i];if(pe.closest('defs,marker,symbol,clipPath,mask,pattern'))continue;"
    "var cs=getComputedStyle(pe);if(cs.display==='none'||cs.visibility==='hidden'||parseFloat(cs.opacity||'1')<=0.02)continue;"
    "var r=pe.getBoundingClientRect();if(r.width<=0&&r.height<=0)continue;"
    "var tg=pe.tagName.toLowerCase(),fl=(cs.fill||'').toLowerCase(),fo=parseFloat(cs.fillOpacity||'1'),"
    "fa=(!fl||fl==='none'||fl==='transparent')?0:(fl.indexOf('rgba(')===0?parseFloat((fl.match(/rgba\\([^)]*,\\s*([0-9.]+)\\s*\\)/)||[0,1])[1])*fo:fo),"
    "nf=fa<=0.01,sk=(cs.stroke||'').toLowerCase(),sw=parseFloat(cs.strokeWidth||'1'),"
    "hs=Boolean(sk&&sk!=='none'&&sk!=='transparent'&&(sk.indexOf('rgba(')!==0||parseFloat((sk.match(/rgba\\([^)]*,\\s*([0-9.]+)\\s*\\)/)||[0,1])[1])>0.01)&&parseFloat(cs.strokeOpacity||'1')>0.01&&isFinite(sw)&&sw>0);"
    "if(nf&&!hs)continue;var tw=(tg==='path'||tg==='polygon')&&fa>0&&fa<=0.35;if(tw&&!hs)continue;"
    "var uo=tg==='line'||(tg==='polyline'&&nf)||(tg==='path'&&nf)||(tw&&hs),pd=uo?Math.max(1,sw/2):0,"
    "it={t:tg,l:r.left-(r.width<2||uo?pd:0),r:r.right+(r.width<2||uo?pd:0),tp:r.top-(r.height<2||uo?pd:0),b:r.bottom+(r.height<2||uo?pd:0),sg:0,pd:pd+2};"
    "if(tg==='line'){var x1=parseFloat(ga(pe,'x1')||'0'),y1=parseFloat(ga(pe,'y1')||'0'),x2=parseFloat(ga(pe,'x2')||'0'),y2=parseFloat(ga(pe,'y2')||'0');"
    "if(ctm){var p1=new DOMPoint(x1,y1).matrixTransform(ctm),p2=new DOMPoint(x2,y2).matrixTransform(ctm);it.sg=[[p1.x,p1.y,p2.x,p2.y]];}}"
    "else if((tg==='polyline'||tg==='polygon')&&uo){var ptsS=ga(pe,'points')||'',nums=ptsS.match(/-?\\d*\\.?\\d+(?:e[-+]?\\d+)?/gi)||[],sps=[];"
    "for(k=0;k+3<nums.length;k+=2){var a=ctm?new DOMPoint(+nums[k],+nums[k+1]).matrixTransform(ctm):{x:+nums[k],y:+nums[k+1]},b=ctm?new DOMPoint(+nums[k+2],+nums[k+3]).matrixTransform(ctm):{x:+nums[k+2],y:+nums[k+3]};sps.push([a.x,a.y,b.x,b.y]);}"
    "if(tg==='polygon'&&nums.length>=4){var a=ctm?new DOMPoint(+nums[nums.length-2],+nums[nums.length-1]).matrixTransform(ctm):{x:+nums[nums.length-2],y:+nums[nums.length-1]},b=ctm?new DOMPoint(+nums[0],+nums[1]).matrixTransform(ctm):{x:+nums[0],y:+nums[1]};sps.push([a.x,a.y,b.x,b.y]);}"
    "if(sps.length)it.sg=sps;}"
    "else if(tg==='path'&&uo){var d=ga(pe,'d')||'';if(!/[CcQqSsTtAaHhVv]/.test(d)){var subs=d.split(/(?=[Mm])/).filter(function(x){return x.trim();}),sps=[];"
    "for(var si=0;si<subs.length;si++){var sb=subs[si],nums=sb.match(/-?\\d*\\.?\\d+(?:e[-+]?\\d+)?/gi)||[],cls=/[Zz]/.test(sb);"
    "if(nums.length>=4){for(k=0;k+3<nums.length;k+=2){var a=ctm?new DOMPoint(+nums[k],+nums[k+1]).matrixTransform(ctm):{x:+nums[k],y:+nums[k+1]},b=ctm?new DOMPoint(+nums[k+2],+nums[k+3]).matrixTransform(ctm):{x:+nums[k+2],y:+nums[k+3]};sps.push([a.x,a.y,b.x,b.y]);}"
    "if(cls){var a=ctm?new DOMPoint(+nums[nums.length-2],+nums[nums.length-1]).matrixTransform(ctm):{x:+nums[nums.length-2],y:+nums[nums.length-1]},b=ctm?new DOMPoint(+nums[0],+nums[1]).matrixTransform(ctm):{x:+nums[0],y:+nums[1]};sps.push([a.x,a.y,b.x,b.y]);}}}if(sps.length)it.sg=sps;}"
    "else if(typeof pe.getTotalLength==='function'){try{var tl=pe.getTotalLength();"
    "if(tl>0&&tl<8000){var N=Math.max(8,Math.min(80,Math.ceil(tl/8))),stp=tl/N,sps=[],pv=0,pvL=0;"
    "for(k=0;k<=N;k++){var pt=pe.getPointAtLength(k===N?tl:k*stp),sp=ctm?new DOMPoint(pt.x,pt.y).matrixTransform(ctm):pt;if(pv&&Math.hypot(pt.x-pvL.x,pt.y-pvL.y)<=stp*2.5+1.5)sps.push([pv.x,pv.y,sp.x,sp.y]);pv=sp;pvL=pt;}"
    "it.sg=sps;}}catch(e){}}}"
    "prims.push(it);}"
    "var tx=[],tl=svg.querySelectorAll('text');for(i=0;i<tl.length;i++){var te=tl[i];if(!(te.textContent||'').trim())continue;var tc=getComputedStyle(te);if(tc.display==='none'||tc.visibility==='hidden')continue;var tr=te.getBoundingClientRect();if(tr.width>0&&tr.height>0)tx.push(te);}"
    "function sc(tr,ix){var b=0;if(tr.left<sr.left-2||tr.right>sr.right+2||tr.top<sr.top-2||tr.bottom>sr.bottom+2)b+=100;"
    "for(k=0;k<prims.length;k++){var p=prims[k];if(!p.sg&&(p.t==='rect'||p.t==='polygon'||p.t==='circle'||p.t==='ellipse')&&p.l<=tr.left+1&&p.r>=tr.right-1&&p.tp<=tr.top+1&&p.b>=tr.bottom-1)continue;"
    "var ow=Math.min(tr.right,p.r)-Math.max(tr.left,p.l),oh=Math.min(tr.bottom,p.b)-Math.max(tr.top,p.tp);if(ow<=1||oh<=1)continue;"
    "if(p.sg){var ht=0;for(var s=0;s<p.sg.length;s++)if(segHit(p.sg[s][0],p.sg[s][1],p.sg[s][2],p.sg[s][3],tr,p.pd)){ht=1;break;}if(!ht)continue;}b+=10+ow*oh*.01;}"
    "for(k=0;k<tx.length;k++){if(k===ix)continue;var or=tx[k].getBoundingClientRect(),ow=Math.min(tr.right,or.right)-Math.max(tr.left,or.left),oh=Math.min(tr.bottom,or.bottom)-Math.max(tr.top,or.top);if(ow>0&&oh>0&&ow*oh>4)b+=10+ow*oh*.02;}return b;}"
    "var ds=[[1,0],[-1,0],[0,-1],[0,1],[.7,-.7],[-.7,-.7],[.7,.7],[-.7,.7],[.92,-.38],[-.92,-.38],[.38,-.92],[-.38,-.92],[.92,.38],[-.92,.38],[.38,.92],[-.38,.92]],rs=[8,14,22,32,44,60,78];"
    "for(i=0;i<tx.length;i++){var te=tx[i];if(!te.hasAttribute('data-lkx')){sa(te,'data-lkx',ga(te,'x')||'0');sa(te,'data-lky',ga(te,'y')||'0');}"
    "var bx=parseFloat(ga(te,'data-lkx')||'0'),by=parseFloat(ga(te,'data-lky')||'0');sa(te,'x',bx.toFixed(1));sa(te,'y',by.toFixed(1));"
    "var cur=sc(te.getBoundingClientRect(),i);if(cur>0){var ax=bx,ay=by,bs=cur,fd=0;"
    "for(var ri=0;ri<rs.length&&!fd;ri++)for(var di=0;di<ds.length;di++){var nx=bx+ds[di][0]*rs[ri]*sx,ny=by+ds[di][1]*rs[ri]*sy;"
    "sa(te,'x',nx.toFixed(1));sa(te,'y',ny.toFixed(1));var s=sc(te.getBoundingClientRect(),i);if(s<bs){bs=s;ax=nx;ay=ny;if(!s){fd=1;break;}}}"
    "sa(te,'x',ax.toFixed(1));sa(te,'y',ay.toFixed(1));}}}"
    "function polish(){if(busy||typeof D.createElementNS!=='function')return;busy=1;"
    "try{var ts=D.querySelectorAll('svg text'),i;for(i=0;i<ts.length;i++)normTxt(ts[i]);var ss=D.querySelectorAll('svg');for(i=0;i<ss.length;i++)avoid(ss[i]);}"
    "finally{if(mo&&mo.takeRecords)mo.takeRecords();busy=0;}}"
    "if(typeof MutationObserver!=='undefined'){mo=new MutationObserver(function(){setTimeout(polish,0);});mo.observe(D.body||D.documentElement,{childList:1,subtree:1,characterData:1});}"
    "addEventListener('load',polish);setTimeout(polish,0);})();"
)


_FALLBACK_BRIDGE_JS: Final[str] = (
    "(function(){var r=document.documentElement;"
    "function postH(){var id=r.getAttribute('data-kit-id')||(document.body&&document.body.getAttribute('data-kit-id'))||'';"
    "var nm=document.querySelector('meta[name=\"lucern-kit-nonce\"]')||document.querySelector('meta[name=\"lucern-nonce\"]');"
    "var nc=nm?nm.getAttribute('content')||'':'';"
    "var c=document.querySelector('.kit-card');var h=c?Math.ceil(c.getBoundingClientRect().height+20):r.scrollHeight;"
    "if(window.parent&&window.parent!==window){"
    "window.parent.postMessage({type:'lucern-kit-height',id:id,height:h,nonce:nc},'*');"
    "window.parent.postMessage({v:2,type:'lk:height',id:id,height:h,nonce:nc},'*');}}"
    "window.addEventListener('message',function(e){var d=e&&e.data;if(!d)return;"
    "if((d.type==='lucern-theme'||d.type==='lk:theme')&&(d.theme==='light'||d.theme==='dark')){r.dataset.theme=d.theme;}});"
    "if(typeof ResizeObserver!=='undefined'){new ResizeObserver(postH).observe(document.querySelector('.kit-card')||r);}"
    "window.addEventListener('load',postH);setTimeout(postH,0);})();"
)


def _esc(val: Any) -> str:
    s = ("" if val is None else str(val)).replace("$", "")
    s = re.sub(r"https?://", "", s, flags=re.IGNORECASE)
    return html_lib.escape(s, quote=True)


def _format_math_html(val: Any) -> str:
    """Format lightweight math markup (``^``, ``_``, Greek, ``frac``, ``sqrt``, ``vec``) to safe HTML."""
    s = _esc(val)
    s = _GREEK_WORD_RE.sub(lambda m: _GREEK_MAP.get(m.group(1), m.group(0)), s)
    s = _FRAC_RE.sub(r'<span class="lk-frac"><span>\1</span><span class="lk-frac-den">\2</span></span>', s)
    s = _SQRT_RE.sub(r'<span class="lk-rad">&radic;<span class="lk-rad-body">\1</span></span>', s)
    s = _VEC_RE.sub(r'<span class="lk-vec">\1</span>', s)
    s = _SUP_BR_RE.sub(r"<sup>\1</sup>", s)
    s = _SUP_CH_RE.sub(r"<sup>\1</sup>", s)
    s = _SUB_BR_RE.sub(r"<sub>\1</sub>", s)
    s = _SUB_CH_RE.sub(r"<sub>\1</sub>", s)
    s = _VERTEX_SUB1_RE.sub(r"<sub>1</sub>", s)
    return s


def _json_safe(obj: Any) -> str:
    raw = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    return (
        raw.replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
        .replace("</", "\\u003c/")
        .replace("$", "")
    )


def _clamp_overrides(scene: Mapping[str, Any], overrides: Mapping[str, Any] | None) -> tuple[dict[str, Any], bool]:
    if not isinstance(overrides, Mapping) or not overrides:
        return {}, False
    clean: dict[str, Any] = {}
    scaled = False
    by_name = {str(p["name"]): p for p in (scene.get("params") or []) if isinstance(p, Mapping) and p.get("name")}
    for k, v in overrides.items():
        spec = by_name.get(str(k))
        if spec is None:
            continue
        kind = str(spec.get("kind"))
        if kind == "bool":
            if isinstance(v, bool):
                clean[k] = v
        elif kind == "enum":
            opts = {str(o["value"]) for o in (spec.get("options") or []) if isinstance(o, Mapping) and "value" in o}
            sv = str(v)
            if sv in opts:
                clean[k] = sv
        elif kind in ("int", "float"):
            if isinstance(v, bool):
                continue
            try:
                fv = float(v)
            except (TypeError, ValueError):
                continue
            if not math.isfinite(fv):
                continue
            lo = spec.get("min")
            hi = spec.get("max")
            if lo is not None and fv < float(lo):
                fv = float(lo)
                scaled = True
            if hi is not None and fv > float(hi):
                fv = float(hi)
                scaled = True
            clean[k] = int(round(fv)) if kind == "int" else fv
    return clean, scaled


def _load_runtime_bundle(engine: str) -> tuple[str, bool]:
    bundle_name = "spatial3d.bundle.js" if engine == "spatial3d" else "euclid2d.bundle.js" if engine == "euclid2d" else "analytic2d.bundle.js"
    path = _RUNTIME_DIR / bundle_name
    if not path.is_file():
        return _FALLBACK_BRIDGE_JS, False
    raw = path.read_text(encoding="utf-8").strip()
    if not raw:
        return _FALLBACK_BRIDGE_JS, False
    return re.sub(r"</script", "<\\/script", raw, flags=re.IGNORECASE), True


def _is_chemistry_scene(scene: Mapping[str, Any], kc_id: str | None = None) -> bool:
    domain = str(scene.get("domain") or "").strip().lower()
    sid = str(scene.get("scene_id") or "").strip()
    kid = str(kc_id or "").strip()
    return domain == "chemistry" or sid.startswith(("h_chem.", "j_chem.")) or kid.startswith(("h_chem.", "j_chem."))


def _build_ssr_controls_and_pills(
    scene: Mapping[str, Any],
    raw_params: Mapping[str, Any],
    lang: str,
    *,
    kc_id: str | None = None,
) -> str:
    parts: list[str] = []
    ctrl_items: list[str] = []
    for p in scene.get("params") or []:
        name = str(p["name"])
        kind = str(p["kind"])
        lbl = str(p.get("label_en") if lang == "en" and p.get("label_en") else p["label_zh"])
        val = raw_params.get(name, p["initial"])
        if kind in ("float", "int"):
            lo = float(p.get("min", 0))
            hi = float(p.get("max", 10))
            step = p.get("step", 1 if kind == "int" else 0.1)
            unit = str(p.get("unit") or "")
            fv = float(val) if not isinstance(val, bool) else lo
            pct = 50.0 if hi <= lo else max(0.0, min(100.0, ((fv - lo) / (hi - lo)) * 100.0))
            ctrl_items.append(
                f'<label><span>{_format_math_html(lbl)}:</span>'
                f'<strong>{_esc(val)}{_esc(unit)}</strong>'
                f'<input class="lk-slider" type="range" data-param="{_esc(name)}" aria-label="{_esc(lbl)}" '
                f'min="{_esc(p.get("min", 0))}" max="{_esc(p.get("max", 10))}" step="{_esc(step)}" '
                f'value="{_esc(val)}" style="--pct:{pct:.1f}%"></label>'
            )
        elif kind == "enum":
            btns: list[str] = []
            for opt in p.get("options") or []:
                ov = str(opt["value"])
                ol = str(opt.get("label_en") if lang == "en" and opt.get("label_en") else opt["label_zh"])
                pressed = "true" if str(val) == ov else "false"
                btns.append(
                    f'<button type="button" data-val="{_esc(ov)}" aria-pressed="{pressed}">{_format_math_html(ol)}</button>'
                )
            ctrl_items.append(
                f'<div class="lk-seg" role="radiogroup" data-param="{_esc(name)}" aria-label="{_esc(lbl)}">'
                f'{"".join(btns)}</div>'
            )
        elif kind == "bool":
            pressed = "true" if bool(val) else "false"
            ctrl_items.append(
                f'<button type="button" class="lk-pill" data-param="{_esc(name)}" aria-pressed="{pressed}">'
                f'{_format_math_html(lbl)}</button>'
            )
    reset_lbl = "Reset" if lang == "en" else "重置"
    ctrl_items.append(f'<button type="button" class="lk-pill" data-go="reset">{reset_lbl}</button>')
    parts.append(f'<div class="ctrl-bar" data-ctrl-bar="1">{"".join(ctrl_items)}</div>')

    if str(scene.get("engine") or "") == "spatial3d" and not _is_chemistry_scene(scene, kc_id):
        vp_lbl = "View Presets" if lang == "en" else "视角预设"
        v_presets = (
            ("cavalier", "Cavalier" if lang == "en" else "斜二测", "true"),
            ("front", "Front" if lang == "en" else "主视", "false"),
            ("top", "Top" if lang == "en" else "俯视", "false"),
            ("left", "Left" if lang == "en" else "左视", "false"),
            ("persp", "Persp/Ortho" if lang == "en" else "透视/正交", "false"),
        )
        v_btns = "".join(
            f'<button type="button" data-view-preset="{pid}" aria-pressed="{pr}">{plbl}</button>'
            for pid, plbl, pr in v_presets
        )
        parts.append(f'<div class="lk-seg" role="group" data-view-presets="1" aria-label="{vp_lbl}">{v_btns}</div>')

    for group_key in ("branches", "presets", "witness_family", "break_premise"):
        items = scene.get(group_key) or []
        if not items:
            continue
        pbtns: list[str] = []
        for item in items:
            pid = str(item.get("id") or "")
            plbl = str(item.get("label_en") if lang == "en" and item.get("label_en") else item.get("label_zh") or pid)
            pbtns.append(
                f'<button type="button" class="lk-pill" data-val="{_esc(pid)}" aria-pressed="false">'
                f'{_format_math_html(plbl)}</button>'
            )
        parts.append(f'<div class="lk-seg" data-pill-group="{group_key}">{"".join(pbtns)}</div>')

    sb_tools = scene.get("sandbox_tools")
    if isinstance(sb_tools, (list, tuple)) and len(sb_tools) > 0:
        parts.append(_build_sandbox_bar(lang))
    return "".join(parts)


_SANDBOX_BTN_SPECS: Final[tuple[tuple[str, str, str, str], ...]] = (
    ("select", "选择", "Select", '<path d="M5 3l10 7-4.5 1.4L8.5 16z"/>'),
    ("segment", "连线", "Segment", '<line x1="4" y1="16" x2="16" y2="4"/><circle cx="4" cy="16" r="1.5"/><circle cx="16" cy="4" r="1.5"/>'),
    ("perp", "垂线", "Perp", '<line x1="3" y1="16" x2="17" y2="16"/><line x1="10" y1="4" x2="10" y2="16"/><path d="M10 12h4v4"/>'),
    ("parallel", "平行", "Parallel", '<line x1="4" y1="14" x2="16" y2="6"/><line x1="4" y1="18" x2="16" y2="10"/>'),
    ("measure", "度量", "Measure", '<path d="M3 14L14 3l3 3L6 17z"/><line x1="7" y1="10" x2="8.5" y2="11.5"/><line x1="10" y1="7" x2="11.5" y2="8.5"/>'),
    ("undo", "撤销", "Undo", '<path d="M7 7H4v3"/><path d="M4 7a7 7 0 1 1 2 8"/>'),
    ("clear", "清空", "Clear", '<path d="M5 6h10M8 6V4h4v2M6 6l1 10h6l1-10"/>'),
)


def _build_sandbox_bar(lang: str) -> str:
    bar_lbl = "Auxiliary Construction Sandbox" if lang == "en" else "辅助线沙盒工具"
    btns: list[str] = []
    for tool_id, lbl_zh, lbl_en, icon_svg in _SANDBOX_BTN_SPECS:
        lbl = lbl_en if lang == "en" else lbl_zh
        svg = f'<svg viewBox="0 0 20 20" aria-hidden="true">{icon_svg}</svg>'
        if tool_id in ("undo", "clear"):
            btns.append(
                f'<button type="button" class="lk-sb-btn" data-tool="{tool_id}" '
                f'aria-label="{_esc(lbl)}" title="{_esc(lbl)}" disabled>{svg}<span>{_esc(lbl)}</span></button>'
            )
        else:
            pressed = "true" if tool_id == "select" else "false"
            btns.append(
                f'<button type="button" class="lk-sb-btn" data-tool="{tool_id}" '
                f'aria-pressed="{pressed}" aria-label="{_esc(lbl)}" title="{_esc(lbl)}">{svg}<span>{_esc(lbl)}</span></button>'
            )
    return f'<div class="lk-sandbox-bar" data-sandbox-bar="1" role="toolbar" aria-label="{_esc(bar_lbl)}">{"".join(btns)}</div>'


def render_geom_scene_html(
    scene: Mapping[str, Any],
    overrides: Mapping[str, Any] | None = None,
    kc_id: str | None = None,
    lang: str = "zh",
) -> str:
    """Render a self-contained HTML document (< 65,536 UTF-8 B) for a ``lucern.geom.v1`` scene."""
    engine = str(scene.get("engine") or "").strip()
    if engine not in ("euclid2d", "analytic2d", "spatial3d"):
        raise ValueError(f"Unsupported host engine {engine!r}; expected 'euclid2d', 'analytic2d', or 'spatial3d'")

    lang_norm = "en" if str(lang or "").strip().lower().startswith("en") else "zh"
    html_lang = "en" if lang_norm == "en" else "zh-CN"
    if lang_norm == "en":
        try:
            from .i18n_en import localize_geom_scene

            scene = localize_geom_scene(scene)
        except ImportError:
            pass
    reg = str(scene.get("register") or "blueprint")
    if reg not in ("blueprint", "paper", "instrument", "editorial"):
        reg = "blueprint"

    scene = normalize_analytic2d_scene_viewport(scene)
    if _is_chemistry_scene(scene, kc_id) and str(scene.get("engine") or "") == "spatial3d":
        vp_copy = dict(scene.get("viewport") or {})
        if str(vp_copy.get("projection") or "") in ("", "oblique_cavalier"):
            vp_copy["projection"] = "perspective"
            scene["viewport"] = vp_copy
    if isinstance(overrides, Mapping):
        for meta_key in ("title_zh", "title_en", "subtitle_zh", "subtitle_en"):
            meta_val = overrides.get(meta_key)
            if isinstance(meta_val, str) and meta_val.strip():
                scene[meta_key] = meta_val.strip()

    scene_id = str(scene.get("scene_id") or "geom-v1")
    kit_id = str(kc_id or scene_id)
    clean_overrides, was_scaled = _clamp_overrides(scene, overrides)

    # witness_init drives initial param values when not overridden (matches core.ts)
    witness_defaults = {
        str(p["name"]): p["witness_init"]
        for p in (scene.get("params") or [])
        if isinstance(p, Mapping) and p.get("name") and p.get("witness_init") is not None
    }
    effective_overrides = {**witness_defaults, **clean_overrides}

    sol = solve_scene(scene, overrides=effective_overrides)
    ssr_svg = compile_scene_to_svg(scene, theme="light", overrides=effective_overrides)

    title_raw = scene.get("title_en") if lang_norm == "en" and scene.get("title_en") else scene.get("title_zh")
    sub_raw = scene.get("subtitle_en") if lang_norm == "en" and scene.get("subtitle_en") else scene.get("subtitle_zh")
    safe_title = _esc(title_raw)
    fmt_title = format_math_ml(title_raw)
    fmt_sub = format_math_ml(sub_raw)

    display = scene.get("display") or {}
    badge_html = ""
    if display.get("is_intuition_diagram"):
        badge_txt = "Intuition Diagram (Not a Proof)" if lang_norm == "en" else "直觉图示（非证明）"
        badge_html += f'<span class="lk-badge" data-intuition-badge="1">{_esc(badge_txt)}</span>'
    if was_scaled:
        scaled_txt = "Scaled for Display" if lang_norm == "en" else "按比例示意"
        badge_html += f'<span class="lk-badge" data-scaled-for-display="true">{scaled_txt}</span>'

    bridge_html = ""
    bridge_txt = display.get("proof_bridge_en") if lang_norm == "en" and display.get("proof_bridge_en") else display.get("proof_bridge_zh")
    if bridge_txt:
        bridge_html = f'<p class="lk-bridge" data-proof-bridge="1">{_format_math_html(bridge_txt)}</p>'

    ro_specs = {str(r.get("id")): r for r in (scene.get("readouts") or []) if isinstance(r, Mapping)}
    readout_html = ""
    if sol.readouts:
        r_items: list[str] = []
        for ro in sol.readouts:
            rid = str(ro["id"])
            spec = ro_specs.get(rid, {})
            lbl = str(spec.get("label_en") if lang_norm == "en" and spec.get("label_en") else ro["label_zh"])
            ref = spec.get("byrne_ref")
            ref_attr = f' data-ref="{_esc(ref)}"' if ref else ""
            r_items.append(
                f'<span class="lk-kpi" data-readout-id="{_esc(rid)}"{ref_attr}>'
                f'<span>{format_math_ml(lbl)}:</span><b>{_esc(ro["text"])}</b></span>'
            )
        readout_html = f'<div class="lk-kpi-bar">{"".join(r_items)}</div>'

    aux_html = ""
    aux_steps = scene.get("auxiliary_steps") or []
    if aux_steps:
        n_aux = len(aux_steps)
        last_st = aux_steps[-1]
        last_reason = last_st.get("reason_en") if lang_norm == "en" and last_st.get("reason_en") else last_st.get("reason_zh")
        prev_lbl, next_lbl = ("Prev", "Next") if lang_norm == "en" else ("上一步", "下一步")
        aux_html = (
            f'<div class="ctrl-bar" data-aux-stepper="1">'
            f'<button type="button" class="lk-pill" data-aux="prev" data-aux-step="-1">{prev_lbl}</button>'
            f'<button type="button" class="lk-pill" data-aux="next" data-aux-step="1">{next_lbl}</button>'
            f'<span class="kit-sub" data-aux="count" data-aux-count="1">{n_aux}/{n_aux}</span>'
            f'<span class="kit-sub" data-aux="reason" data-aux-reason="1">{_format_math_html(last_reason)}</span>'
            f"</div>"
        )

    challenge_html = ""
    ch = scene.get("challenge")
    if isinstance(ch, Mapping):
        ch_prompt = ch.get("prompt_en") if lang_norm == "en" and ch.get("prompt_en") else ch.get("prompt_zh")
        v_lbl, h_lbl = ("Verify", "Hint") if lang_norm == "en" else ("验证", "提示")
        challenge_html = (
            f'<div class="ctrl-bar lk-challenge" data-challenge-box="1" data-mutates-mastery="false">'
            f'<span>{_format_math_html(ch_prompt)}</span>'
            f'<button type="button" class="lk-pill" data-ch="verify" data-ch-verify="1">{v_lbl}</button>'
            f'<button type="button" class="lk-pill" data-ch="hint" data-ch-hint="1">{h_lbl}</button>'
            f'<span data-ch="status" data-ch-status="1"></span></div>'
        )

    controls_html = _build_ssr_controls_and_pills(scene, sol.raw_params, lang_norm, kc_id=kc_id)
    payload_json = _json_safe(
        {
            "scene": scene,
            "overrides": clean_overrides or None,
            "kc_id": kc_id,
            "lang": lang_norm,
        }
    )
    bundle_js, is_live_bundle = _load_runtime_bundle(engine)
    vp = scene.get("viewport") or {}
    vw_int, vh_int = int(vp.get("width", 640)), int(vp.get("height", 400))
    ssr_ui = f"{readout_html}{controls_html}{aux_html}{challenge_html}"

    base_est = (
        len(bundle_js.encode("utf-8"))
        + len(_GEOM_SVG_POLISH_JS.encode("utf-8"))
        + len(payload_json.encode("utf-8"))
        + len(_HOST_CSS.encode("utf-8"))
        + len(ssr_ui.encode("utf-8"))
        + len(fmt_title.encode("utf-8"))
        + len(fmt_sub.encode("utf-8"))
        + 1024
    )
    svg_slot = (
        ssr_svg
        if (base_est + len(ssr_svg.encode("utf-8"))) < 61_000
        else f'<svg class="ve-svg" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {vw_int} {vh_int}"></svg>'
    )

    figure_html = (
        f'<figure class="ve-steps" data-start="1">'
        f'<div data-lk-stage="1" style="position:relative;overflow:hidden">{svg_slot}</div>'
        f'<div class="lk-bridge" data-lk-note="1" hidden></div>'
        f"{ssr_ui}"
        f"</figure>"
    )

    sub_p = f'<p class="kit-sub">{fmt_sub}</p>' if sub_raw else ""
    scaled_attr = ' data-scaled-for-display="true"' if was_scaled else ""
    doc = (
        f"<!doctype html>\n"
        f'<html lang="{html_lang}" data-register="{_esc(reg)}" data-kit-id="{_esc(kit_id)}" '
        f'data-lucern-geom="v1"{scaled_attr}>\n'
        f"<head>\n"
        f'<meta charset="UTF-8">\n'
        f'<meta name="viewport" content="width=device-width, initial-scale=1.0">\n'
        f"<title>{safe_title}</title>\n"
        f"<style>{_HOST_CSS}</style>\n"
        f"</head>\n"
        f'<body data-kit-id="{_esc(kit_id)}">\n'
        f'<main class="kit-card">\n'
        f'<header class="kit-head"><div class="kit-head-row"><h1>{fmt_title}</h1>{badge_html}</div>'
        f"{sub_p}{bridge_html}</header>\n"
        f'<div id="lucern-geom-root" data-lucern-geom-root="1" data-lucern-ssr="1">\n'
        f"{figure_html}\n"
        f"</div>\n"
        f"</main>\n"
        f'<script id="lucern-geom-scene" type="application/json">{payload_json}</script>\n'
        f"<script>{bundle_js}</script>\n"
        f"<script>{_GEOM_SVG_POLISH_JS}</script>\n"
        f"</body>\n"
        f"</html>"
    )

    if "$" in doc:
        raise ValueError("Rendered geom HTML violates zero-'$' invariant")
    if re.search(r"\bthree\b", bundle_js, re.IGNORECASE):
        raise ValueError("Runtime bundle violates zero-'three' invariant")
    url_probe = _W3C_SVG_XMLNS_RE.sub("", doc)
    if _UNSAFE_HTML_RE.search(url_probe):
        raise ValueError("Rendered geom HTML violates security/content hygiene invariant")
    if len(doc.encode("utf-8")) >= 65_536:
        raise ValueError(f"Rendered geom HTML exceeds 65,536 UTF-8 bytes ({len(doc.encode('utf-8'))})")
    return doc


__all__ = ["render_geom_scene_html"]
